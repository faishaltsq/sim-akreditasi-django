"""Tampilan modul Program Kerja Unit: struktur perencanaan dan endpoint cascading."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from akreditasi import proker_akses as akses
from akreditasi import pusat_berkas
from akreditasi.models import AuditLog, EvidenceFile, UnitKerja
from akreditasi.proker_models import JENIS_PER_JENJANG, ProgramKerja
from akreditasi.proker_services.alur import AlurDitolak, aksi_tersedia, jalankan_aksi, peringatan_ajukan
from akreditasi.proker_services.program import (
    BAB_FIELD, BAB_TAHAP_4, TAHAP_STEPPER, TAHAP_TEMPLATE, buat_program, perbarui_sumber, warisan,
)
from akreditasi.proker_services.struktur import JENJANG_NAMA, jalur_unit, ubah_struktur

JENJANG_SEMUA = tuple(JENJANG_NAMA)


def _int_atau_none(nilai):
    try:
        return int(nilai)
    except (TypeError, ValueError):
        return None


def _unit_terlihat(user, **filter_):
    """Unit aktif berjenjang dalam lingkup baca pengguna, urut kode."""
    qs = UnitKerja.objects.filter(is_active=True, **filter_).order_by('code')
    lingkup = akses.unit_lingkup_baca(user)
    if lingkup is not None:
        qs = qs.filter(pk__in=lingkup)
    return qs


def _pohon(user):
    """Daftar datar (unit, kedalaman) menurut induk_proker, terbatas pada lingkup baca."""
    units = list(_unit_terlihat(user, jenjang_proker__isnull=False))
    ids = {u.pk for u in units}
    anak = {}
    for u in units:
        anak.setdefault(u.induk_proker_id if u.induk_proker_id in ids else None, []).append(u)
    hasil, terlihat = [], set()

    def telusuri(unit, kedalaman):
        if unit.pk in terlihat:
            return
        terlihat.add(unit.pk)
        hasil.append({'unit': unit, 'kedalaman': kedalaman})
        for turunan in anak.get(unit.pk, []):
            telusuri(turunan, kedalaman + 1)

    for akar in anak.get(None, []):
        telusuri(akar, 0)
    return hasil


def jalur_awal_pengguna(user):
    """Unit L1..L4 bawaan dari unit profil pengguna (kosong bila tidak ada)."""
    profil = akses._profil(user)
    if profil is None or profil.unit_kerja is None:
        return []
    return [u for u in jalur_unit(profil.unit_kerja) if u.jenjang_proker in JENJANG_SEMUA]


def konteks_cascading(user):
    """Konteks partial _cascading.html: empat daftar pilihan beserta nilai terpilih."""
    jalur = {u.jenjang_proker: u for u in jalur_awal_pengguna(user)}
    ids_jalur = {u.pk for u in jalur.values()}
    lingkup = akses.unit_lingkup_baca(user)
    tingkat = []
    for n in JENJANG_SEMUA:
        qs = UnitKerja.objects.filter(is_active=True, jenjang_proker=n).order_by('code')
        if n == 1:
            pass
        elif (n - 1) in jalur:
            qs = qs.filter(induk_proker=jalur[n - 1])
        else:
            qs = qs.none()
        opsi = [u for u in qs if lingkup is None or u.pk in lingkup or u.pk in ids_jalur]
        tingkat.append({
            'n': n, 'nama': JENJANG_NAMA[n], 'opsi': opsi,
            'terpilih': jalur[n].pk if n in jalur else None,
        })
    kelompok = [
        {'nama': JENJANG_NAMA[n], 'opsi': list(_unit_terlihat(user, jenjang_proker=n))}
        for n in JENJANG_SEMUA
    ]
    return {'tingkat': tingkat, 'kelompok': kelompok}


@login_required
@require_GET
def struktur(request):
    bisa_ubah = akses.bisa_kelola_struktur(request.user)
    konteks = {
        'pohon': _pohon(request.user),
        'bisa_ubah': bisa_ubah,
        'jenjang_nama': JENJANG_NAMA,
        'cascading': konteks_cascading(request.user),
    }
    if bisa_ubah:
        konteks['semua_unit'] = UnitKerja.objects.filter(is_active=True).order_by('code')
        konteks['calon_induk'] = UnitKerja.objects.filter(
            is_active=True, jenjang_proker__isnull=False).order_by('code')
    return render(request, 'akreditasi/proker/struktur.html', konteks)


def _ringkas(jenjang, induk):
    nama_induk = induk.code if induk else 'tanpa induk'
    return f'jenjang {jenjang if jenjang is not None else "-"}, induk {nama_induk}'


@login_required
@require_POST
def struktur_ubah(request):
    akses.wajib(akses.bisa_kelola_struktur(request.user))
    unit_id = _int_atau_none(request.POST.get('unit'))
    jenjang = _int_atau_none(request.POST.get('jenjang'))
    induk_mentah = (request.POST.get('induk') or '').strip()
    induk_id = _int_atau_none(induk_mentah) if induk_mentah else None
    unit = UnitKerja.objects.filter(pk=unit_id).first() if unit_id is not None else None
    induk = UnitKerja.objects.filter(pk=induk_id).first() if induk_id is not None else None
    if unit is None or jenjang is None or (induk_mentah and induk is None):
        messages.error(request, 'Isian tidak lengkap atau tidak valid; struktur tidak diubah.')
        return redirect('akreditasi:proker_struktur')
    lama = _ringkas(unit.jenjang_proker, unit.induk_proker)
    try:
        with transaction.atomic():
            ubah_struktur(unit, jenjang, induk)
            AuditLog.objects.create(
                user=request.user, aksi='UPDATE', model_name='UnitKerja',
                object_repr=f'{unit.code} - {unit.name}'[:250],
                detail=f'Struktur perencanaan diubah dari {lama} ke {_ringkas(jenjang, induk)}.',
            )
    except ValidationError as exc:
        for pesan in exc.messages:
            messages.error(request, pesan)
    else:
        messages.success(request, f'Struktur {unit.name} berhasil diubah.')
    return redirect('akreditasi:proker_struktur')


@login_required
@require_GET
def struktur_anak(request):
    jenjang = _int_atau_none(request.GET.get('jenjang'))
    if jenjang not in JENJANG_SEMUA:
        return JsonResponse({'error': 'Jenjang harus bernilai 1 sampai 4.'}, status=400)
    induk_mentah = (request.GET.get('induk') or '').strip()
    induk_id = _int_atau_none(induk_mentah) if induk_mentah else None
    if (induk_mentah or jenjang > 1) and induk_id is None:
        return JsonResponse({'error': 'Induk wajib berupa angka.'}, status=400)
    filter_ = {'jenjang_proker': jenjang}
    if jenjang > 1:
        filter_['induk_proker_id'] = induk_id
    unit = _unit_terlihat(request.user, **filter_).values('id', 'code', 'name')
    return JsonResponse({'unit': [{'id': u['id'], 'kode': u['code'], 'nama': u['name']} for u in unit]})


# ---------------------------------------------------------------- program kerja

LABEL_AKSI = {
    'AJUKAN': 'Ajukan', 'SETUJUI': 'Setujui', 'TERUSKAN': 'Teruskan',
    'TETAPKAN': 'Tetapkan', 'KEMBALIKAN': 'Kembalikan', 'BUKA_REVISI': 'Buka revisi',
}
BATAS_BERKAS_PANEL = 50
FILTER_BERKAS = {'semua': None, 'regulasi': 'REGULASI', 'spo': 'SOP'}


def _program_atau_403(request, pk, tulis=False):
    """Satu pintu akses program: 404 bila tidak ada, 403 di luar lingkup atau tak boleh sunting."""
    program = get_object_or_404(ProgramKerja.objects.select_related('unit', 'induk'), pk=pk)
    akses.wajib(akses.bisa_baca(request.user, program.unit))
    if tulis:
        akses.wajib(akses.bisa_sunting(request.user, program.unit, program.status))
    return program


def _url_layar(program, **params):
    url = reverse('akreditasi:proker_program_layar', args=[program.pk])
    if params:
        url += '?' + '&'.join(f'{k}={v}' for k, v in params.items())
    return url


def _konteks_zona1(user):
    tahun = timezone.localdate().year
    return {
        'cascading': konteks_cascading(user),
        'jenis_per_jenjang': {
            n: dict(ProgramKerja.JENIS_CHOICES)[kode] for n, kode in JENIS_PER_JENJANG.items()},
        'tahun_pilihan': [tahun, tahun + 1],
    }


@login_required
@require_GET
def program_daftar(request):
    qs = ProgramKerja.objects.select_related('unit')
    lingkup = akses.unit_lingkup_baca(request.user)
    if lingkup is not None:
        qs = qs.filter(unit_id__in=lingkup)
    tahun_ada = sorted(set(qs.values_list('tahun', flat=True)), reverse=True)
    tahun = _int_atau_none(request.GET.get('tahun'))
    if tahun is not None:
        qs = qs.filter(tahun=tahun)
    konteks = {'program': qs, 'tahun_ada': tahun_ada, 'tahun_dipilih': tahun}
    konteks.update(_konteks_zona1(request.user))
    return render(request, 'akreditasi/proker/program_daftar.html', konteks)


@login_required
@require_POST
def program_buat(request):
    unit_id = _int_atau_none(request.POST.get('unit') or request.POST.get('proker_unit'))
    tahun = _int_atau_none(request.POST.get('tahun'))
    unit = (UnitKerja.objects.filter(pk=unit_id, is_active=True, jenjang_proker__isnull=False).first()
            if unit_id is not None else None)
    if unit is None:
        return HttpResponseBadRequest('Pilih unit aktif yang sudah berjenjang perencanaan.')
    if tahun is None or not 2000 <= tahun <= 2100:
        return HttpResponseBadRequest('Tahun tidak valid.')
    akses.wajib(akses.bisa_sunting(request.user, unit, 'DRAF'))
    try:
        program = buat_program(unit, tahun, request.user)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    except ValidationError as exc:
        pk = (getattr(exc, 'params', None) or {}).get('pk')
        if exc.code == 'ganda' and pk:
            messages.info(request, 'Program kerja untuk unit dan tahun ini sudah ada; dibuka yang ada.')
            return redirect('akreditasi:proker_program_layar', pk=pk)
        for pesan in exc.messages:
            messages.error(request, pesan)
        return redirect('akreditasi:proker_program_daftar')
    messages.success(request, f'Program kerja {program.nomor} berhasil dibuat.')
    return redirect(_url_layar(program, tahap=4))


def _berkas_panel(program, kode_filter, cari=''):
    """Berkas Pusat Berkas untuk panel kiri: yang sudah dipilih lebih dulu, lalu hasil filter.

    Mengembalikan (terpilih, lainnya, total_kandidat); lainnya dipotong BATAS_BERKAS_PANEL.
    """
    terpilih = list(program.regulasi_acuan.order_by('file_name'))
    ids = {f.pk for f in terpilih}
    qs = pusat_berkas.dokumen_tampil().order_by('file_name').exclude(pk__in=ids)
    kelompok = FILTER_BERKAS.get(kode_filter)
    if kelompok:
        qs = qs.filter(kelompok=kelompok)
    if cari:
        qs = qs.filter(file_name__icontains=cari)
    return terpilih, list(qs[:BATAS_BERKAS_PANEL]), qs.count()


@login_required
@require_GET
def program_layar(request, pk):
    program = _program_atau_403(request, pk)
    tahap = _int_atau_none(request.GET.get('tahap'))
    if tahap not in dict(TAHAP_STEPPER):
        tahap = 1
    bisa_tulis = akses.bisa_sunting(request.user, program.unit, program.status)
    aksi = aksi_tersedia(program, request.user)
    kode_filter = request.GET.get('berkas') if request.GET.get('berkas') in FILTER_BERKAS else 'semua'
    cari = (request.GET.get('cari') or '').strip()[:100]
    terpilih, lainnya, total_kandidat = _berkas_panel(program, kode_filter, cari)
    konteks = {
        'program': program,
        'tahap': tahap,
        'langkah': [
            {'nomor': n, 'nama': nama, 'aktif': n == tahap, 'url': _url_layar(program, tahap=n)}
            for n, nama in TAHAP_STEPPER
        ],
        'templat_tahap': TAHAP_TEMPLATE.get(tahap),
        'bab': [(f, program._meta.get_field(f).verbose_name, getattr(program, f))
                for f in BAB_TAHAP_4],
        'bisa_tulis': bisa_tulis,
        'aksi': [(a, LABEL_AKSI[a]) for a in aksi],
        'peringatan': peringatan_ajukan(program) if 'AJUKAN' in aksi else [],
        'warisan': warisan(program),
        'berkas_terpilih': terpilih,
        'berkas_lain': lainnya,
        'filter_berkas': kode_filter,
        'cari': cari,
        'total_kandidat': total_kandidat,
        'batas_berkas': BATAS_BERKAS_PANEL,
        'filter_pilihan': [('semua', 'Semua'), ('regulasi', 'Regulasi'), ('spo', 'SPO')],
    }
    konteks.update(_konteks_zona1(request.user))
    return render(request, 'akreditasi/proker/program_layar.html', konteks)


@login_required
@require_POST
def program_isian(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    data = {k: v for k, v in request.POST.items() if k not in ('csrfmiddlewaretoken', 'tahap')}
    asing = [k for k in data if k not in BAB_FIELD]
    if asing or not data:
        return HttpResponseBadRequest('Isian tidak dikenal atau kosong.')
    bidang = ['diubah_at']
    for field, nilai in data.items():
        # Peramban mengirim baris baru textarea sebagai CRLF; simpan sebagai LF.
        nilai = nilai.replace('\r\n', '\n').replace('\r', '\n')
        if perbarui_sumber(program, field, nilai):
            bidang.append('sumber_isian')
        setattr(program, field, nilai)
        bidang.append(field)
    program.save(update_fields=list(dict.fromkeys(bidang)))
    messages.success(request, 'Isian berhasil disimpan.')
    return redirect(_url_layar(program, tahap=_int_atau_none(request.POST.get('tahap')) or 4))


@login_required
@require_POST
def program_regulasi(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    mentah = request.POST.getlist('dokumen')
    ids = [_int_atau_none(x) for x in mentah]
    if any(i is None for i in ids):
        return HttpResponseBadRequest('Id dokumen tidak valid.')
    # Lampiran lama yang kini tak tampil di Pusat Berkas tetap boleh dipertahankan;
    # hanya id BARU di luar Pusat Berkas yang ditolak.
    sudah = Q(pk__in=program.regulasi_acuan.values('pk'))
    ditemukan = list(EvidenceFile.objects.filter(pk__in=ids).filter(
        sudah | Q(pk__in=pusat_berkas.dokumen_tampil().values('pk'))))
    if len(ditemukan) != len(set(ids)):
        return HttpResponseBadRequest('Ada dokumen yang tidak tersedia di Pusat Berkas.')
    program.regulasi_acuan.set(ditemukan)
    messages.success(request, 'Regulasi acuan berhasil disimpan.')
    return redirect(_url_layar(program, tahap=_int_atau_none(request.POST.get('tahap')) or 1))


@login_required
@require_POST
def program_aksi(request, pk):
    program = _program_atau_403(request, pk)
    aksi = request.POST.get('aksi', '')
    try:
        jalankan_aksi(program, aksi, request.user, request.POST.get('catatan', ''))
    except AlurDitolak as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'Aksi {LABEL_AKSI.get(aksi, aksi)} berhasil dijalankan.')
    return redirect(_url_layar(program))
