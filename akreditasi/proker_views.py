"""Tampilan modul Program Kerja Unit: struktur perencanaan dan endpoint cascading."""
import calendar
import datetime as dt
import re
from itertools import zip_longest

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.core.exceptions import PermissionDenied
from django.http import (
    Http404, HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from akreditasi import proker_akses as akses
from akreditasi import pusat_berkas, unggah_langsung
from akreditasi.models import AuditLog, EvidenceFile, StandardItem, UnitKerja
from akreditasi.proker_forms import (
    CapaianForm, IndikatorBaruForm, ItemRABForm, KatalogEP, KegiatanForm, MasalahForm,
    PelaksanaanForm, PenugasanForm, PilihanKegiatan, ProfilIndikatorForm, RapatForm, RtlForm,
    RtlManualForm, TargetForm, TorForm,
)
from akreditasi.proker_models import (
    JENIS_PER_JENJANG, SUMBER_DATA_CHOICES, BuktiProker, CapaianTahunanManual, DataUnitTahunan,
    ItemRAB, KegiatanProker, MasalahUnit, PelaksanaanKegiatan, PenugasanPMKP, ProgramIndikator,
    ProgramKerja, RapatMonev, RencanaTindakLanjut, TargetIndikator, TorKegiatan,
    ValidasiDataIndikator,
)
from akreditasi.proker_services import ai as layanan_ai
from akreditasi.proker_services import bukti as layanan_bukti
from akreditasi.proker_services import data_unit as layanan_data
from akreditasi.proker_services import dokumen_wajib as layanan_dokumen_wajib
from akreditasi.proker_services import evaluasi as layanan_evaluasi
from akreditasi.proker_services import indikator as layanan_indikator
from akreditasi.proker_services import kandidat as layanan_kandidat
from akreditasi.proker_services import kegiatan as layanan_kegiatan
from akreditasi.proker_services import pelaksanaan as layanan_pelaksanaan
from akreditasi.proker_services import prioritas as layanan_prioritas
from akreditasi.proker_services import rtl as layanan_rtl
from akreditasi.proker_services.perubahan import IsiDiubah, hash_ai_kiriman, sidik_isi, sidik_teks
from akreditasi.proker_services import insiden as layanan_insiden
from akreditasi.proker_services import validasi as layanan_validasi
from akreditasi.proker_services.bav_pdf import bav_pdf
from akreditasi.proker_services.laporan_kegiatan_pdf import laporan_kegiatan_pdf
from akreditasi.proker_services.alur import AlurDitolak, aksi_tersedia, jalankan_aksi, peringatan_ajukan
from akreditasi.proker_services.insiden import JENIS_BAKU
from akreditasi.proker_services.kapasitas import PITA_DEPKES, di_luar_pita
from akreditasi.proker_services.kesiapan import kekurangan_unit, kesiapan_alur, nama_tampil
from akreditasi.proker_services.prioritas import LABEL_TINGKAT
from akreditasi.proker_services.program import (
    BAB_FIELD, BAB_TAHAP_4, BAB_TAHAP_7, TAHAP_STEPPER, TAHAP_TEMPLATE, buat_program, perbarui_sumber,
    simpan_isian, warisan,
    tahun_data as _tahun_data,
    PESAN_BELUM_DISETUJUI, STATUS_BISA_DILANJUTKAN, program_tahun_berikut_ada, rencana_siklus,
    siapkan_tahun_berikut,
)
from akreditasi.proker_services.struktur import (
    JENJANG_NAMA, ada_rawat_inap_di_cakupan, cakupan_ids, jalur_unit, ubah_struktur,
)
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.risiko_models import (
    _LABEL_JENIS_PROFIL, CatatanIndikator, IndikatorMutu, InsidenKeselamatan,
)
from akreditasi.proker_teks import KETERANGAN_KELOMPOK, LABEL_MANUAL, RUBRIK_USG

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


def konteks_cascading(user, unit=None):
    """Konteks partial _cascading.html: empat daftar pilihan beserta nilai terpilih.

    Nilai terpilih adalah jalur ``unit``; tanpa ``unit``, jalur unit profil pengguna.
    """
    dipilih = jalur_awal_pengguna(user) if unit is None else jalur_unit(unit)
    jalur = {u.jenjang_proker: u for u in dipilih if u.jenjang_proker in JENJANG_SEMUA}
    lingkup = akses.unit_lingkup_baca(user)
    ids_jalur = {u.pk for u in jalur.values()}
    if lingkup is not None:
        ids_jalur |= akses.ids_jalur_unit(user)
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
        konteks['kesiapan'] = kesiapan_alur()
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
    unit = UnitKerja.objects.filter(is_active=True, **filter_).order_by('code')
    lingkup = akses.unit_lingkup_baca(request.user)
    if lingkup is not None:
        # Sama dengan konteks_cascading: leluhur unit sendiri dan unit tugas tampil sebagai jalur.
        unit = unit.filter(pk__in=lingkup | akses.ids_jalur_unit(request.user))
    unit = unit.values('id', 'code', 'name')
    return JsonResponse({'unit': [{'id': u['id'], 'kode': u['code'], 'nama': u['name']} for u in unit]})


# ---------------------------------------------------------------- penugasan PMKP

def _status_penugasan(p, hari_ini):
    """Cermin `proker_akses._penugasan_aktif`; akun nonaktif tidak dapat memakai penugasannya."""
    if not p.aktif or (p.selesai and p.selesai < hari_ini):
        return 'Berakhir'
    if not p.user.is_active:
        return 'Akun nonaktif'
    if p.mulai > hari_ini:
        return 'Belum mulai'
    return 'Aktif'


def _catat_penugasan(user, aksi, penugasan, detail):
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name='PenugasanPMKP',
        object_repr=(f'{penugasan.unit.code} - {penugasan.get_peran_display()} - '
                     f'{penugasan.user.username}')[:250],
        detail=detail,
    )


def _layar_penugasan(request, form):
    hari_ini = timezone.localdate()
    daftar = list(PenugasanPMKP.objects.select_related('unit', 'user__profile'))
    for p in daftar:
        p.status_tampil = _status_penugasan(p, hari_ini)
        p.nama_pengguna = nama_tampil(p.user)
    urutan = {'Akun nonaktif': 1, 'Berakhir': 2}
    daftar.sort(key=lambda p: urutan.get(p.status_tampil, 0))  # stabil: urutan model tetap
    return render(request, 'akreditasi/proker/penugasan.html', {
        'form': form,
        'daftar': daftar,
        'ada_unit': form.fields['unit'].queryset.exists(),
    })


@login_required
@require_GET
def penugasan(request):
    akses.wajib(akses.bisa_kelola_struktur(request.user))
    return _layar_penugasan(request, PenugasanForm())


@login_required
@require_POST
def penugasan_simpan(request):
    akses.wajib(akses.bisa_kelola_struktur(request.user))
    form = PenugasanForm(request.POST)
    if not form.is_valid():
        return _layar_penugasan(request, form)
    data = form.cleaned_data
    with transaction.atomic():
        tugas, dibuat = PenugasanPMKP.objects.update_or_create(
            user=data['user'], unit=data['unit'], peran=data['peran'],
            defaults={'aktif': True, 'mulai': data['mulai'], 'selesai': data['selesai']},
        )
        sampai = f'{data["selesai"]:%d/%m/%Y}' if data['selesai'] else 'tanpa batas'
        _catat_penugasan(
            request.user, 'CREATE' if dibuat else 'UPDATE', tugas,
            f'Penugasan PMKP disimpan aktif, mulai {data["mulai"]:%d/%m/%Y}, selesai {sampai}.',
        )
    messages.success(request, 'Penugasan PMKP disimpan.')
    return redirect('akreditasi:proker_penugasan')


@login_required
@require_POST
def penugasan_akhiri(request, pid):
    akses.wajib(akses.bisa_kelola_struktur(request.user))
    hari_ini = timezone.localdate()
    with transaction.atomic():
        tugas = get_object_or_404(PenugasanPMKP.objects.select_for_update(), pk=pid)
        berakhir = _status_penugasan(tugas, hari_ini) == 'Berakhir'
        if not berakhir:
            tugas.aktif = False
            tugas.selesai = hari_ini
            tugas.save(update_fields=['aktif', 'selesai'])
            _catat_penugasan(request.user, 'UPDATE', tugas,
                             f'Penugasan PMKP diakhiri pada {hari_ini:%d/%m/%Y}.')
    if berakhir:
        messages.info(request, 'Penugasan sudah berakhir; tidak ada perubahan.')
    else:
        messages.success(request, 'Penugasan PMKP diakhiri.')
    return redirect('akreditasi:proker_penugasan')


# ---------------------------------------------------------------- program kerja

LABEL_AKSI = {
    'AJUKAN': 'Ajukan program', 'SETUJUI': 'Setujui program', 'TERUSKAN': 'Teruskan program',
    'TETAPKAN': 'Tetapkan program', 'KEMBALIKAN': 'Kembalikan program',
    'BUKA_REVISI': 'Buka revisi program',
}
BATAS_BERKAS_PANEL = 50
FILTER_BERKAS = {'semua': None, 'regulasi': 'REGULASI', 'panduan': 'PEDOMAN', 'spo': 'SOP'}
FILTER_PILIHAN = (
    ('semua', 'Semua'), ('regulasi', 'Regulasi (SK)'), ('panduan', 'Panduan'), ('spo', 'SPO'))
#: Dokumen yang boleh diunggah unit dari panel: kelompok -> (label, sumber_regulasi).
DOKUMEN_UNIT = {
    'REGULASI': ('Regulasi (SK)', 'INTERNAL'), 'PEDOMAN': ('Panduan', ''), 'SOP': ('SPO', ''),
}
MAKS_BERKAS_UNGGAH = 10


def _program_atau_403(request, pk, tulis=False):
    """Satu pintu akses program: 404 bila tidak ada, 403 di luar lingkup atau tak boleh sunting."""
    program = get_object_or_404(ProgramKerja.objects.select_related('unit', 'induk'), pk=pk)
    akses.wajib(akses.bisa_baca(request.user, program.unit))
    if tulis:
        akses.wajib(akses.bisa_sunting(request.user, program.unit, program.status))
    return program


def _url_kembali(program, post, tahap_bawaan):
    """Layar asal formulir panel kiri: tahap kiriman, dan di Tahap 2 juga tahunnya."""
    tahap = _int_atau_none(post.get('tahap')) or tahap_bawaan
    if tahap == 2:
        return _url_tahap_2(program, _tahun_tahap_2(program, post.get('tahun')))
    return _url_layar(program, tahap=tahap)


def _url_layar(program, **params):
    url = reverse('akreditasi:proker_program_layar', args=[program.pk])
    if params:
        url += '?' + '&'.join(f'{k}={v}' for k, v in params.items())
    return url


def _konteks_zona1(user, program=None):
    """Zona 1. Pada layar program, unit dan tahun terpilih milik program yang dibuka."""
    tahun = timezone.localdate().year
    pilihan = {tahun, tahun + 1}
    if program is not None:
        pilihan.add(program.tahun)
    return {
        'cascading': konteks_cascading(user, program and program.unit),
        'jenis_per_jenjang': {
            n: dict(ProgramKerja.JENIS_CHOICES)[kode] for n, kode in JENIS_PER_JENJANG.items()},
        'tahun_pilihan': sorted(pilihan),
        'tahun_buat': program and program.tahun,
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


def _konteks_siklus(user, program):
    """Bilah aksi: tautan program tahun berikutnya, atau tombol untuk menyiapkannya."""
    unit = program.unit
    if program.status not in STATUS_BISA_DILANJUTKAN:
        return {}
    berikut = program_tahun_berikut_ada(program)
    return {
        'program_berikut': berikut,
        'bisa_siapkan': berikut is None and unit.is_active and unit.jenjang_proker is not None
        and akses.bisa_sunting(user, unit, 'DRAF'),
    }


def _pesan_berikut_ada(request, pk):
    messages.info(request, format_html(
        'Program kerja tahun berikutnya untuk unit ini sudah ada. <a href="{}">Buka program itu</a>.',
        reverse('akreditasi:proker_program_layar', args=[pk])))


def _pesan_dibawa(program):
    dibawa = program.dibawa
    pesan = [f'Draf {program.nomor} dibuat: {len(dibawa["masalah"])} masalah dan '
             f'{len(dibawa["indikator"])} indikator dibawa.']
    if dibawa['belum_disetujui']:
        pesan.append(f'{dibawa["belum_disetujui"]} indikator belum disetujui (usulan atau '
                     'ditolak) tidak dibawa.')
    if dibawa['masalah_tanpa_rtl']:
        pesan.append(f'{dibawa["masalah_tanpa_rtl"]} masalah tanpa rencana tindak lanjut yang '
                     'belum selesai tidak dibawa.')
    if dibawa['nonaktif']:
        pesan.append(f'{dibawa["nonaktif"]} indikator nonaktif dilewati.')
    if dibawa['luar_cakupan']:
        pesan.append(f'{dibawa["luar_cakupan"]} indikator di luar cakupan unit dilewati.')
    if dibawa['rtl_lepas']:
        pesan.append(
            f'{dibawa["rtl_lepas"]} rencana tindak lanjut yang belum selesai tidak terhubung ke '
            'masalah dan tidak dibawa; periksa kandidat masalah di Tahap 5 atau tambahkan '
            'sendiri sebagai masalah.')
    return ' '.join(pesan)


@login_required
@require_http_methods(['GET', 'POST'])
def program_tahun_berikut(request, pk):
    """Konfirmasi (GET, tanpa menulis) lalu pembuatan draf tahun berikutnya (POST)."""
    program = _program_atau_403(request, pk)
    unit = program.unit
    akses.wajib(akses.bisa_sunting(request.user, unit, 'DRAF'))
    if not unit.is_active or unit.jenjang_proker is None:
        return HttpResponseBadRequest('Pilih unit aktif yang sudah berjenjang perencanaan.')
    if program.status not in STATUS_BISA_DILANJUTKAN:
        messages.error(request, PESAN_BELUM_DISETUJUI)
        return redirect(_url_layar(program))
    ada = program_tahun_berikut_ada(program)
    if ada is not None:
        _pesan_berikut_ada(request, ada.pk)
        return redirect(_url_layar(program))
    if request.method == 'GET':
        return render(request, 'akreditasi/proker/siklus_konfirmasi.html', {
            'program': program, 'tahun_baru': program.tahun + 1,
            'rencana': rencana_siklus(program)})
    try:
        baru = siapkan_tahun_berikut(program, request.user)
    except ValidationError as exc:
        ada_pk = (getattr(exc, 'params', None) or {}).get('pk')
        if exc.code == 'ganda' and ada_pk:
            _pesan_berikut_ada(request, ada_pk)
        else:
            for pesan in exc.messages:
                messages.error(request, pesan)
        return redirect(_url_layar(program))
    except ValueError as exc:  # unit berubah sesudah pemeriksaan di atas
        return HttpResponseBadRequest(str(exc))
    messages.success(request, _pesan_dibawa(baru))
    return redirect(_url_layar(baru, tahap=4))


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


#: Tahap yang menampilkan daftar bukti di layar program.
TAHAP_BERBUKTI = (1, 2, 5, 8)


def _konteks_bukti_ep(user, program, katalog):
    """Isian EP pada daftar dan formulir bukti, hanya bagi yang berhak mencatat."""
    if not akses.bisa_catat(user, program.unit):
        return {}
    daftar = layanan_bukti.pilihan_ep(user, katalog.framework)
    return {'bisa_cermin': True, 'ep_bisa_diubah': {ep.pk for ep in daftar},
            'pilihan_ep_bukti': [(ep.code, ep.description[:80]) for ep in daftar]}


def _isian_bab(program, daftar, kiriman=None):
    """Baris ``_isian_bab.html``: (field, label, nilai, kalimat bantuan, sidik, hash usulan AI).

    ``kiriman`` (isian, sidik, hash) formulir yang ditolak: teks yang diubah pengguna dipertahankan
    bersama sidik lamanya; bab yang tidak disentuh menampilkan isi terkini.
    """
    isian, sidik, hash_ai = kiriman or ({}, {}, {})
    hasil = []
    for f, bantuan in daftar:
        nilai = getattr(program, f)
        tanda = sidik_teks(nilai)
        if f in isian and sidik_teks(isian[f]) != sidik.get(f):
            nilai, tanda = isian[f], sidik.get(f, tanda)
        hasil.append((
            f, program._meta.get_field(f).verbose_name, nilai, bantuan, tanda, hash_ai.get(f, '')))
    return hasil


@login_required
@require_GET
def program_layar(request, pk):
    program = _program_atau_403(request, pk)
    tahap = _int_atau_none(request.GET.get('tahap'))
    if tahap not in dict(TAHAP_STEPPER):
        tahap = 1
    return _render_layar(request, program, tahap)


def _render_layar(request, program, tahap, url_layar=None, isian_validasi=None, tahun_tahap_2=None,
                  **isian_tahap_5):
    """Layar program; ``isian_tahap_5`` membawa form masalah yang ditolak beserta isiannya,
    ``isian_validasi`` data POST formulir validasi yang ditolak, ``tahun_tahap_2`` tahunnya.
    Formulir Tahap 7, 8, dan 9 yang ditolak dibawa lewat argumen yang sama."""
    isian_bab = isian_tahap_5.pop('isian_bab', None)
    bisa_tulis = akses.bisa_sunting(request.user, program.unit, program.status)
    aksi = aksi_tersedia(program, request.user)
    kode_filter = request.GET.get('berkas') if request.GET.get('berkas') in FILTER_BERKAS else 'semua'
    cari = (request.GET.get('cari') or '').strip()[:100]
    terpilih, lainnya, total_kandidat = _berkas_panel(program, kode_filter, cari)
    if tahap == 2:
        tahun_tahap_2 = tahun_tahap_2 or _tahun_tahap_2(program, request.GET.get('tahun'))
        # Sebelum peringatan_ajukan, agar data catatan hanya dibaca sekali untuk layar ini.
        layanan_validasi.baca_data_program(program, tahun_tahap_2)
    # Satu objek katalog per permintaan: panel warisan dan Tahap 5 memakainya bersama.
    katalog = isian_tahap_5.pop('katalog', None) or KatalogEP()
    konteks = {
        'program': program,
        'tahap': tahap,
        'url_layar': url_layar,
        'url_program': _url_layar(program),
        'langkah': [
            {'nomor': n, 'nama': nama, 'aktif': n == tahap, 'url': _url_layar(program, tahap=n)}
            for n, nama in TAHAP_STEPPER
        ],
        'templat_tahap': TAHAP_TEMPLATE.get(tahap),
        # Tahun selain bawaan (hanya Tahap 2) ikut di tautan dan formulir panel kiri.
        'tahun_bawa': tahun_tahap_2 if tahap == 2 and tahun_tahap_2 != _tahun_data(program) else None,
        'bab': _isian_bab(program, [(f, '') for f in BAB_TAHAP_4], isian_bab),
        # Bab yang diketik pada kiriman yang ditolak.
        'bab_diketik': {f for f, v in isian_bab[0].items()
                        if sidik_teks(v) != isian_bab[1].get(f)} if isian_bab else (),
        'bisa_tulis': bisa_tulis,
        'aksi': [(a, LABEL_AKSI[a]) for a in aksi],
        # Tampil bagi pengaju dan bagi penyetuju pada langkahnya.
        'peringatan': peringatan_ajukan(program) if set(aksi) - {'BUKA_REVISI'} else [],
        'warisan': warisan(program, katalog),
        'kekurangan': kekurangan_unit(program.unit),
        'ada_dokumen_wajib': layanan_dokumen_wajib.ada_dokumen_wajib(program.unit),
        'berkas_terpilih': terpilih,
        'berkas_lain': lainnya,
        'filter_berkas': kode_filter,
        'cari': cari,
        'total_kandidat': total_kandidat,
        'batas_berkas': BATAS_BERKAS_PANEL,
        'filter_pilihan': FILTER_PILIHAN,
        'kelompok_unggah': [(kode, label) for kode, (label, _) in DOKUMEN_UNIT.items()],
        'batas_dokumen': unggah_langsung.BATAS_DOKUMEN,
        'batas_video': unggah_langsung.BATAS_VIDEO,
        'maks_berkas': MAKS_BERKAS_UNGGAH,
    }
    konteks.update(_konteks_zona1(request.user, program))
    konteks.update(_konteks_siklus(request.user, program))
    if tahap in TAHAP_BERBUKTI:
        konteks.update(_konteks_bukti_ep(request.user, program, katalog))
    if tahap == 1:
        konteks.update(_konteks_tahap_1(program, request.user))
    elif tahap == 2:
        konteks.update(_konteks_tahap_2(program, request, tahun_tahap_2, isian_validasi))
    elif tahap in (3, 10):
        # Diimpor di sini: modul itu memakai pembantu layar dari modul ini.
        from akreditasi import proker_views_analisis as analisis
        if tahap == 10:
            konteks.update(analisis.konteks_tahap_10(program))
        else:
            dipilih = isian_tahap_5.get('indikator_dipilih', request.GET.get('indikator'))
            konteks.update(analisis.konteks_tahap_3(
                program, request.user, bisa_tulis, dipilih,
                isian_tahap_5.get('isian_benchmark')))
    elif tahap == 5:
        konteks.update(_konteks_tahap_5(program, bisa_tulis, katalog, **isian_tahap_5))
    elif tahap == 6:
        konteks.update(_konteks_tahap_6(program, request.user, bisa_tulis))
    elif tahap == 7:
        if program.jenis != 'RK_UNIT':  # lembar RK-UNIT tidak memuat bab-bab ini
            konteks['bab_dokumen'] = _isian_bab(program, BAB_TAHAP_7, isian_bab)
        konteks.update(_konteks_tahap_7(
            program, request.user, bisa_tulis, katalog, **isian_tahap_5))
    elif tahap == 8:
        dipilih = (_int_atau_none(request.GET.get('kegiatan')),
                   _int_atau_none(request.GET.get('bulan')))
        konteks.update(_konteks_tahap_8(program, request.user, dipilih, **isian_tahap_5))
    elif tahap == 9:
        konteks.update(_konteks_tahap_9(
            program, request.user, _int_atau_none(request.GET.get('rtl')), **isian_tahap_5))
    return render(request, 'akreditasi/proker/program_layar.html', konteks)


@login_required
@require_POST
def program_isian(request, pk):
    program = _program_atau_403(request, pk)
    # Status tidak diperiksa di sini: ``simpan_isian`` memeriksanya pada baris terkunci dan
    # menolak dengan pesan, sehingga ketikan tidak hilang bila rekan sudah mengajukan program.
    akses.wajib(akses.bisa_sunting(request.user, program.unit, 'DRAF'))
    data = {k: v for k, v in request.POST.items() if k not in ('csrfmiddlewaretoken', 'tahap')}
    sidik = {f: data.pop(f'sidik_{f}') for f in BAB_FIELD if f'sidik_{f}' in data}
    hash_ai = hash_ai_kiriman(data)
    data = {k: v for k, v in data.items() if not k.startswith('ai_hash_')}
    asing = [k for k in data if k not in BAB_FIELD]
    if asing or not data:
        return HttpResponseBadRequest('Isian tidak dikenal atau kosong.')
    # Peramban mengirim baris baru textarea sebagai CRLF; simpan sebagai LF.
    data = {k: v.replace('\r\n', '\n').replace('\r', '\n') for k, v in data.items()}
    tahap = _int_atau_none(request.POST.get('tahap')) or 4
    try:
        berubah = simpan_isian(program, data, sidik, request.user, hash_ai)
    except IsiDiubah as exc:
        messages.error(request, str(exc))
        tahap = tahap if tahap == 7 else 4
        return _render_layar(
            request, program, tahap, url_layar=_url_layar(program, tahap=tahap),
            isian_bab=(data, sidik, hash_ai))
    if berubah:
        messages.success(request, 'Isian berhasil disimpan.')
    else:
        messages.info(request, 'Tidak ada perubahan yang disimpan.')
    return redirect(_url_layar(program, tahap=tahap))


@login_required
@require_POST
def program_regulasi(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    ids = [_int_atau_none(x) for x in request.POST.getlist('dokumen')]
    ids_awal = [_int_atau_none(x) for x in request.POST.getlist('terpilih_awal')]
    if None in ids or None in ids_awal:
        return HttpResponseBadRequest('Id dokumen tidak valid.')
    # Hanya perubahan dari halaman itu yang diterapkan, agar halaman lama tidak melepas
    # dokumen yang ditambahkan sesudahnya. Tanpa ``terpilih_awal`` tidak ada yang dilepas.
    tambah, lepas = set(ids) - set(ids_awal), set(ids_awal) - set(ids)
    # Lampiran lama yang kini tak tampil di Pusat Berkas tetap boleh dipertahankan;
    # hanya id BARU di luar Pusat Berkas yang ditolak.
    sudah = Q(pk__in=program.regulasi_acuan.values('pk'))
    ditemukan = list(EvidenceFile.objects.filter(pk__in=tambah).filter(
        sudah | Q(pk__in=pusat_berkas.dokumen_tampil().values('pk'))))
    if len(ditemukan) != len(tambah):
        return HttpResponseBadRequest('Ada dokumen yang tidak tersedia di Pusat Berkas.')
    with transaction.atomic():
        program.regulasi_acuan.remove(*lepas)
        program.regulasi_acuan.add(*ditemukan)
    messages.success(request, 'Regulasi acuan berhasil disimpan.')
    return redirect(_url_kembali(program, request.POST, 1))


@login_required
@require_POST
def program_aksi(request, pk):
    program = _program_atau_403(request, pk)
    aksi = request.POST.get('aksi', '')
    try:
        jalankan_aksi(program, aksi, request.user, request.POST.get('catatan', ''))
    except AlurDitolak as exc:
        if aksi == 'AJUKAN' and layanan_evaluasi.pemeriksa_merah_tanpa_rtl(program):
            # Jalan pendek dari penolakan ke isiannya (F6-R25).
            messages.error(request, format_html(
                '{} <a href="{}#wajib-rtl">Isi RTL di Tahap 9</a>',
                str(exc), _url_layar(program, tahap=9)))
        else:
            messages.error(request, str(exc))
    else:
        messages.success(request, f'Aksi {LABEL_AKSI.get(aksi, aksi)} berhasil dijalankan.')
    return redirect(_url_layar(program))


# ------------------------------------------------------- Tahap 1 dan 5: data, masalah, prioritas

METRIK_KAPASITAS = (
    ('tt', 'Tempat tidur (TT)', ''), ('bor', 'BOR', '%'), ('avlos', 'AvLOS', 'hari'),
    ('toi', 'TOI', 'hari'), ('bto', 'BTO', 'kali'),
    ('volume_kunjungan', 'Volume kunjungan', ''),
)
JENIS_BUKTI_DATA = [(k, n) for k, n in BuktiProker.JENIS_CHOICES]


def _tanggal_iso(nilai):
    try:
        return dt.date.fromisoformat(nilai)
    except (TypeError, ValueError):
        return None


def _urut_baku(isi, urutan):
    """Pasangan (kunci, nilai) menurut ``urutan``; kunci lain di akhir. jsonb mengacak urutan kunci."""
    isi = isi or {}
    kunci = [k for k in urutan if k in isi] + sorted(k for k in isi if k not in urutan)
    return [(k, isi[k]) for k in kunci]


def _terbanyak_dulu(isi):
    pasangan = [('Belum diisi' if k == '-' else k, v) for k, v in (isi or {}).items()]
    return sorted(pasangan, key=lambda p: (-p[1], p[0].casefold()))


def _ringkasan_tahap_1(otomatis, tahunan):
    """Rincian data otomatis dengan urutan dan label tampil yang tetap."""
    sdm = otomatis.get('sdm') or {}
    return {
        'periode_sampai': _tanggal_iso(tahunan.get('sampai')),
        'risiko_tingkat': [
            (LABEL_TINGKAT.get(k, k), v)
            for k, v in _urut_baku(otomatis.get('risiko_per_level'), layanan_data.TINGKAT)],
        'insiden_rekap': [
            ('Sentinel' if k == 'SENTINEL' else k, v)
            for k, v in _urut_baku(otomatis.get('insiden'), (*JENIS_BAKU, 'K3'))],
        'sdm_profesi': _terbanyak_dulu(sdm.get('per_profesi')),
        'sdm_jenjang': _terbanyak_dulu(sdm.get('per_jenjang')),
    }


def _baris_kapasitas(tahunan):
    """Baris tampil metrik kapasitas; nilai None tampil "Tidak tersedia" beserta alasannya."""
    baris = []
    for kunci, label, satuan in METRIK_KAPASITAS:
        mentah = tahunan.get(kunci)
        alasan = ''
        if isinstance(mentah, dict):
            nilai, alasan = mentah.get('nilai'), mentah.get('alasan', '')
        else:
            nilai = mentah
        pita = PITA_DEPKES.get(kunci)
        baris.append({
            'kunci': kunci, 'label': label, 'satuan': satuan, 'nilai': nilai, 'alasan': alasan,
            'pita': f'{pita[0]}-{pita[1]}' if pita else '',
            'luar_pita': di_luar_pita(kunci, nilai) if pita and nilai is not None else None,
        })
    return baris


def _konteks_tahap_1(program, user):
    tahun_data = _tahun_data(program)
    data = layanan_data.ambil_data_unit(program.unit, tahun_data)
    konteks = {
        'tahun_data': tahun_data,
        'data_unit': data,
        'bisa_catat_data': akses.bisa_catat(user, program.unit),
        'kelompok_data': [
            {'kunci': k, 'judul': j, 'keterangan': KETERANGAN_KELOMPOK[k]}
            for k, j in layanan_data.KELOMPOK_DATA],
        'sumber_data_pilihan': SUMBER_DATA_CHOICES,
        'jenis_bukti_pilihan': JENIS_BUKTI_DATA,
        'baris_kapasitas': [],
        'bukti_data': [],
    }
    if data is not None:
        otomatis = data.otomatis or {}
        tahunan = (otomatis.get('kapasitas') or {}).get('tahunan') or {}
        konteks['otomatis'] = otomatis
        konteks['tahunan'] = tahunan
        konteks['baris_kapasitas'] = _baris_kapasitas(tahunan)
        konteks.update(_ringkasan_tahap_1(otomatis, tahunan))
        konteks['bukti_data'] = list(layanan_bukti.dengan_ep(data.bukti.all()))
        konteks['hapus_data'] = layanan_bukti.boleh_hapus_data(user, data)
    manual = (data.manual if data else None) or {}
    konteks['kelompok_manual'] = [
        {'kunci': kunci, 'judul': judul, 'isian': [
            {'kunci': k, 'label': LABEL_MANUAL[k], 'nilai': manual.get(k, '')}
            for k in layanan_data.MANUAL_PER_KELOMPOK[kunci]]}
        for kunci, judul in layanan_data.KELOMPOK_DATA]
    return konteks


def _baris_usg(baris):
    for b in baris:
        b['persen'] = round(b['usg'] / 15 * 100)
    return baris


def _konteks_tahap_5(program, bisa_tulis, katalog=None, form_tambah=None, form_ubah=None):
    """``form_tambah``/``form_ubah`` = form yang ditolak; form masalah lain tetap dari DB."""
    katalog = katalog or KatalogEP()
    masalah = list(program.masalah.prefetch_related(
        Prefetch('bukti', queryset=layanan_bukti.dengan_ep(BuktiProker.objects.all())),
        Prefetch('ep_terkait', queryset=StandardItem.objects.order_by('code', 'pk')),
    ).order_by('pk'))
    ditolak = {form_ubah.instance.pk: form_ubah} if form_ubah else {}
    tidak_dinilai, survei_kurang = [], []
    kandidat = layanan_kandidat.kandidat_masalah(program, katalog, tidak_dinilai, survei_kurang)
    for k in kandidat:
        k['kunci'] = f"{k['jenis']}|{k['judul']}"
    register = layanan_prioritas.semua_prioritas(program)
    tabel = layanan_prioritas.tabel_masalah_indikator(program)
    for b in tabel:
        b['pasangan'] = list(zip(b['indikator'], b['target']))
    return {
        'tahun_data': _tahun_data(program),
        'daftar_masalah': [
            {'masalah': m,
             'form': ditolak.get(m.pk) or MasalahForm(
                 instance=m, auto_id=f'm{m.pk}_%s', katalog=katalog),
             'usg': layanan_prioritas.skor_usg(m), 'bukti': list(m.bukti.all())}
            for m in masalah],
        'form_masalah': form_tambah or MasalahForm(auto_id='baru_%s', katalog=katalog),
        'daftar_kode_ep': katalog.pilihan() if bisa_tulis else [],
        'kandidat': kandidat,
        'tidak_dinilai': tidak_dinilai,
        'survei_kurang': survei_kurang,
        'baris_prioritas': _baris_usg(register[:10]),
        'risk_register': register,
        'tabel_masalah': tabel,
        'rollup': program.jenis != 'RK_UNIT',
        'rubrik_usg': RUBRIK_USG,
        'sumber_data_pilihan': SUMBER_DATA_CHOICES,
        'jenis_bukti_pilihan': JENIS_BUKTI_DATA,
    }


def _ke_tahap(program, tahap):
    return redirect(_url_layar(program, tahap=tahap))


def _masalah_program(program, mid):
    return get_object_or_404(MasalahUnit, pk=mid, program=program)


def _data_unit_program(program):
    return DataUnitTahunan.objects.get_or_create(unit=program.unit, tahun=_tahun_data(program))[0]


@login_required
@require_POST
def data_segarkan(request, pk):
    program = _program_atau_403(request, pk)
    akses.wajib(akses.bisa_catat(request.user, program.unit))
    layanan_data.segarkan_data_unit(program.unit, _tahun_data(program))
    messages.success(request, f'Data tahun {_tahun_data(program)} berhasil disegarkan.')
    return _ke_tahap(program, 1)


def _isian_manual_berubah(post):
    """Isian yang berbeda dari nilai tampil (``awal-<kunci>``), agar halaman lama tidak menimpa.

    Tanpa ``awal-<kunci>`` isian dianggap diubah. Akhiran baris dan spasi tepi diabaikan.
    """
    def rapi(teks):
        return teks.replace('\r\n', '\n').strip()

    hasil = {}
    for k in layanan_data.SKEMA_MANUAL:
        nilai, awal = post.get(k), post.get(f'awal-{k}')
        if nilai is not None and (awal is None or rapi(nilai) != rapi(awal)):
            hasil[k] = nilai
    return hasil


@login_required
@require_POST
def data_manual(request, pk):
    program = _program_atau_403(request, pk)
    akses.wajib(akses.bisa_catat(request.user, program.unit))
    isian = _isian_manual_berubah(request.POST)
    if isian:
        layanan_data.simpan_manual(_data_unit_program(program), isian)
    messages.success(request, 'Data manual berhasil disimpan.')
    return _ke_tahap(program, 1)


def _pesan_form(request, form):
    for kolom, galat in form.errors.items():
        label = form.fields[kolom].label if kolom in form.fields else kolom
        for pesan in galat:
            messages.error(request, pesan if kolom == '__all__' else f'{label}: {pesan}')


def _tolak_masalah(request, program, form, **isian_tahap_5):
    """Tampilkan lagi layar Tahap 5 (200) agar isian yang ditolak tidak hilang."""
    _pesan_form(request, form)
    return _render_layar(request, program, 5, url_layar=_url_layar(program, tahap=5),
                         **isian_tahap_5)


@login_required
@require_POST
def masalah_tambah(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    katalog = KatalogEP()
    form = MasalahForm(request.POST, auto_id='baru_%s', katalog=katalog)
    if not form.is_valid():
        return _tolak_masalah(request, program, form, katalog=katalog, form_tambah=form)
    with transaction.atomic():
        masalah = form.save(commit=False)
        masalah.program = program
        perbarui_sumber(
            masalah, 'uraian', masalah.uraian, request.POST.get('ai_hash_uraian'), lama='')
        masalah.save()
        form.save_m2m()
    messages.success(request, 'Masalah berhasil ditambahkan.')
    return _ke_tahap(program, 5)


@login_required
@require_POST
def masalah_ubah(request, pk, mid):
    program = _program_atau_403(request, pk, tulis=True)
    masalah = _masalah_program(program, mid)
    katalog = KatalogEP()
    form = MasalahForm(request.POST, instance=masalah, auto_id=f'm{masalah.pk}_%s', katalog=katalog)
    if not form.is_valid():
        return _tolak_masalah(request, program, form, katalog=katalog, form_ubah=form)
    sumber = dict(masalah.sumber_isian or {})
    for kolom in form.changed_data:
        if kolom != 'uraian' and sumber.get(kolom) == 'AI':
            sumber[kolom] = 'MANUAL'
    with transaction.atomic():
        masalah = form.save(commit=False)
        masalah.sumber_isian = sumber
        perbarui_sumber(
            masalah, 'uraian', masalah.uraian, request.POST.get('ai_hash_uraian'),
            lama=form.initial.get('uraian') or '')
        masalah.save()
        form.save_m2m()
    messages.success(request, 'Masalah berhasil diubah.')
    return _ke_tahap(program, 5)


def _jadikan_usulan_dokumen(request, pk):
    def jawab(sukses, pesan, status=200):
        return JsonResponse({'success': sukses, 'pesan': pesan}, status=status)

    try:
        program = _program_atau_403(request, pk, tulis=True)
    except PermissionDenied:
        return jawab(False, layanan_ai.PESAN_HAK, 403)
    if not layanan_ai.ai_proker_aktif():
        return jawab(False, layanan_ai.PESAN_MATI, 404)
    cocok, galat = layanan_kandidat.kandidat_dokumen(_tanpa_nul(request.POST))
    if galat:
        return jawab(False, galat)
    _, dibuat = layanan_kandidat.jadikan_masalah(program, cocok, request.user)
    return jawab(True, 'Disimpan sebagai masalah.' if dibuat else 'Usulan ini sudah menjadi masalah.')


@login_required
@require_POST
def masalah_jadikan(request, pk):
    if request.POST.get('usulan') == 'dokumen':  # Task 9.5: dijawab JSON, daftar usulan tetap ada
        return _jadikan_usulan_dokumen(request, pk)
    program = _program_atau_403(request, pk, tulis=True)
    kunci = request.POST.get('kunci', '')
    # Kandidat dihitung ulang di server; isian dari klien tidak dipercaya.
    cocok = next((k for k in layanan_kandidat.kandidat_masalah(program)
                  if f"{k['jenis']}|{k['judul']}" == kunci), None)
    if cocok is None:
        messages.warning(request, 'Kandidat sudah tidak berlaku.')
    else:
        _, dibuat = layanan_kandidat.jadikan_masalah(program, cocok, request.user)
        if dibuat:
            messages.success(request, 'Kandidat dijadikan masalah.')
        else:
            messages.info(request, 'Kandidat ini sudah menjadi masalah.')
    return _ke_tahap(program, 5)


@login_required
@require_POST
def masalah_hapus(request, pk, mid):
    program = _program_atau_403(request, pk, tulis=True)
    masalah = _masalah_program(program, mid)
    with transaction.atomic():
        # Kunci yang sama dengan pencatatan bukti, agar bukti baru tidak lolos pemeriksaan.
        ProgramKerja.objects.select_for_update().get(pk=program.pk)
        judul = masalah.judul
        # Menghapus masalah akan menghapus baris bukti (CASCADE) dan menyisakan objeknya.
        if masalah.bukti.exists():
            messages.error(request, 'Masalah tidak dapat dihapus karena sudah memiliki bukti. '
                                    'Hapus buktinya terlebih dahulu.')
            return _ke_tahap(program, 5)
        masalah.delete()
        AuditLog.objects.create(
            user=request.user, aksi='DELETE', model_name='MasalahUnit', object_repr=judul[:250],
            detail=f'Masalah dihapus dari program {program.nomor}.')
    messages.success(request, 'Masalah dihapus.')
    return _ke_tahap(program, 5)


@login_required
@require_POST
def masalah_analisis(request, pk, mid):
    program = _program_atau_403(request, pk, tulis=True)
    masalah = _masalah_program(program, mid)
    try:
        risiko = layanan_kandidat.tautkan_analisis(masalah, request.POST.get('metode', ''), request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
        return _ke_tahap(program, 5)
    messages.success(request, 'Analisis risiko ditautkan; lanjutkan di layar RCA/FMEA.')
    return redirect(reverse('akreditasi:risiko_detail', kwargs={'risiko_id': risiko.pk}))


#: Pemilik bukti yang mengikuti aturan pencatatan: (model, jalur ke program, tahap).
PEMILIK_TAHAP_8_9 = {
    'pelaksanaan': (PelaksanaanKegiatan, 'kegiatan__program', 8),
    'rapat': (RapatMonev, 'program', 8),
}


def _sasaran_bukti(request, pk):
    """Program, jenis pemilik, tahap, dan sasaran unggahan, setelah hak akses diperiksa.

    Sasaran: masalah, kegiatan (untuk "tor"), pelaksanaan, rapat, atau kelompok dokumen; None
    untuk "program" dan "data_unit".
    Tidak membuat baris apa pun; DataUnitTahunan baru dibuat oleh ``_pemilik_bukti``.
    """
    jenis = request.POST.get('pemilik', '')
    if jenis == 'data_unit':
        program = _program_atau_403(request, pk)
        akses.wajib(akses.bisa_catat(request.user, program.unit))
        return program, jenis, 1, None
    if jenis in PEMILIK_TAHAP_8_9:
        program = _program_atau_403(request, pk)
        akses.wajib(layanan_pelaksanaan.boleh_catat(request.user, program))
        sasaran_id = _int_atau_none(request.POST.get('pemilik_id'))
        if sasaran_id is None:
            raise layanan_bukti.BuktiDitolak('Pemilik bukti tidak valid.')
        model, jalur, tahap = PEMILIK_TAHAP_8_9[jenis]
        return program, jenis, tahap, get_object_or_404(model, pk=sasaran_id, **{jalur: program})
    if jenis not in ('program', 'masalah', 'dokumen', 'tor'):
        raise layanan_bukti.BuktiDitolak('Pemilik bukti tidak dikenal.')
    program = _program_atau_403(request, pk, tulis=True)
    if jenis == 'dokumen':
        kelompok = request.POST.get('kelompok', '')
        if kelompok not in DOKUMEN_UNIT:
            raise layanan_bukti.BuktiDitolak('Kelompok dokumen tidak dikenal.')
        return program, jenis, 1, kelompok
    if jenis == 'tor':
        kid = _int_atau_none(request.POST.get('pemilik_id'))
        if kid is None:
            raise layanan_bukti.BuktiDitolak('Kegiatan pemilik bukti tidak valid.')
        return program, jenis, 7, _kegiatan_program(program, kid)
    masalah = None
    if jenis == 'masalah':
        mid = _int_atau_none(request.POST.get('pemilik_id'))
        if mid is None:
            raise layanan_bukti.BuktiDitolak('Masalah pemilik bukti tidak valid.')
        masalah = _masalah_program(program, mid)
    return program, jenis, 5, masalah


def _pemilik_bukti(program, jenis, sasaran):
    if jenis == 'data_unit':
        return _data_unit_program(program)
    return sasaran or program  # untuk TOR, sasarannya kegiatan


def _tujuan_tiket(program, jenis, sasaran):
    if jenis == 'dokumen':
        return f'dokumen:{program.pk}:{sasaran}'
    return f'{jenis}:{sasaran.pk if sasaran else program.pk}'


def _periksa_unggahan(request, jenis_pemilik, sasaran):
    """Periksa isian sebelum berkas disimpan; kembalikan EP pilihan (atau None)."""
    if jenis_pemilik == 'dokumen':
        return None
    layanan_bukti.periksa_isian(
        request.POST.get('jenis', ''), request.POST.get('sumber_data', ''))
    layanan_bukti.periksa_pelaksanaan(sasaran)
    return layanan_bukti.ep_untuk_unggahan(request.user, request.POST.get('ep', ''))


def _cerminkan_unggahan(request, bukti, ep):
    """Buktinya sudah tersimpan: kegagalan mencerminkan diberitahukan, bukan membatalkan."""
    try:
        layanan_bukti.cerminkan_bukti(bukti, ep, request.user)
    except layanan_bukti.PilihRequirement:
        messages.warning(
            request, f'Bukti "{bukti.nama}" tersimpan. EP {ep.code} memiliki lebih dari satu '
                     'kebutuhan bukti: pilih kebutuhan bukti lewat daftar bukti.')
    except layanan_bukti.BuktiDitolak as exc:
        messages.warning(
            request, f'Bukti "{bukti.nama}" tersimpan, tetapi belum tampil pada EP {ep.code}. {exc}')


def _dari_skrip(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def _unggah_banyak(request, program, url_kembali, simpan, ditolak, satuan, periksa=None):
    """Simpan tiap berkas sendiri-sendiri; yang gagal disebut nama dan alasannya.

    Jawaban untuk skrip berupa JSON; formulir biasa dialihkan dengan satu pesan per hasil.
    """
    berkas = request.FILES.getlist('berkas')
    galat, berhasil, gagal = '', [], []
    if not berkas:
        galat = 'Pilih berkas yang akan diunggah.'
    elif len(berkas) > MAKS_BERKAS_UNGGAH:
        galat = (f'Paling banyak {MAKS_BERKAS_UNGGAH} berkas sekali unggah. '
                 'Tidak ada berkas yang disimpan.')
    else:
        try:
            if periksa:
                periksa()  # isian formulir: satu pesan, bukan per berkas
        except ditolak as exc:
            galat = str(exc)
        else:
            for f in berkas:
                try:
                    simpan(f)
                except ditolak as exc:
                    gagal.append({'nama': f.name, 'alasan': str(exc)})
                else:
                    berhasil.append(f.name)

    if _dari_skrip(request):
        if galat or not berhasil:
            galat = galat or ' '.join(g['alasan'] for g in gagal)
            return JsonResponse({'error': galat}, status=400)
        return JsonResponse({'berhasil': berhasil, 'gagal': gagal})

    if galat:
        messages.error(request, galat)
    if len(berhasil) == 1:
        messages.success(request, f'{satuan.capitalize()} berhasil diunggah.')
    elif berhasil:
        messages.success(
            request, f'{len(berhasil)} {satuan} berhasil diunggah: {", ".join(berhasil)}.')
    if gagal:
        rincian = '; '.join(f"{g['nama']}: {g['alasan'].rstrip('.')}" for g in gagal)
        messages.error(request, f'Berkas tidak diunggah. {rincian}.')
    return redirect(url_kembali)


@login_required
@require_POST
def bukti_unggah(request, pk):
    if request.POST.get('pemilik') in PEMILIK_TAHAP_8_9:
        program = _program_atau_403(request, pk)
        tolak = _tolak_bila_berhenti(request, program, _url_layar(program, tahap=8))
        if tolak:
            return tolak
    try:
        program, jenis_pemilik, tahap, masalah = _sasaran_bukti(request, pk)
    except layanan_bukti.BuktiDitolak as exc:
        return HttpResponseBadRequest(str(exc))
    if jenis_pemilik == 'dokumen':
        return HttpResponseBadRequest('Pemilik bukti tidak dikenal.')
    url = _url_layar(program, tahap=tahap)
    if jenis_pemilik == 'pelaksanaan':
        url = _url_sel(program, masalah.kegiatan_id, masalah.bulan)
    return _simpan_bukti(request, program, jenis_pemilik, masalah, url)


def _simpan_bukti(request, program, jenis_pemilik, sasaran, url_kembali):
    """Rute formulir biasa untuk bukti; dokumen punya rute sendiri."""
    jenis, sumber_data = request.POST.get('jenis', ''), request.POST.get('sumber_data', '')
    pilihan = {'ep': None}

    def periksa():
        pilihan['ep'] = _periksa_unggahan(request, jenis_pemilik, sasaran)

    def simpan(berkas):
        ep = pilihan['ep']
        bukti = layanan_bukti.unggah_bukti(
            berkas, jenis, _pemilik_bukti(program, jenis_pemilik, sasaran), request.user,
            ep=ep, sumber_data=sumber_data)
        if ep:
            _cerminkan_unggahan(request, bukti, ep)

    return _unggah_banyak(
        request, program, url_kembali, simpan, layanan_bukti.BuktiDitolak, 'bukti',
        periksa=periksa)


@login_required
@require_POST
def dokumen_unggah(request, pk):
    """SK, panduan, dan SPO diunggah unit sendiri: masuk draf Pusat Berkas dan acuan program."""
    program = _program_atau_403(request, pk, tulis=True)
    kelompok = request.POST.get('kelompok', '')
    if kelompok not in DOKUMEN_UNIT:
        return HttpResponseBadRequest('Kelompok dokumen tidak dikenal.')

    def simpan(berkas):
        program.regulasi_acuan.add(pusat_berkas.unggah_berkas(
            berkas, kelompok, request.user, DOKUMEN_UNIT[kelompok][1], periksa_isi=True))

    return _unggah_banyak(
        request, program, _url_kembali(program, request.POST, 1), simpan,
        pusat_berkas.BerkasDitolak, 'dokumen')


def _tolak_unggah_berhenti(request, pk):
    """Unggah langsung bukti pelaksanaan atau rapat saat pencatatan berhenti."""
    if request.POST.get('pemilik') not in PEMILIK_TAHAP_8_9:
        return None
    return _tolak_bila_berhenti(request, _program_atau_403(request, pk), None)


@login_required
@require_POST
def unggah_tiket(request, pk):
    """Tiket unggah langsung; tidak membuat baris apa pun."""
    tolak = _tolak_unggah_berhenti(request, pk)
    if tolak:
        return tolak
    try:
        program, jenis_pemilik, _, sasaran = _sasaran_bukti(request, pk)
        _periksa_unggahan(request, jenis_pemilik, sasaran)
        dokumen = jenis_pemilik == 'dokumen'
        hasil = unggah_langsung.buat_tiket(
            request.user, request.POST.get('nama', ''),
            _int_atau_none(request.POST.get('ukuran')),
            _tujuan_tiket(program, jenis_pemilik, sasaran),
            pusat_berkas.FOLDER if dokumen else layanan_bukti.FOLDER,
            video=jenis_pemilik not in ('dokumen', 'tor', 'rapat'))
    except (layanan_bukti.BuktiDitolak, unggah_langsung.UnggahDitolak) as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse(hasil)


@login_required
@require_POST
def unggah_selesai(request, pk):
    """Periksa berkas yang sudah diunggah langsung lalu catat sebagai bukti atau dokumen."""
    tolak = _tolak_unggah_berhenti(request, pk)
    if tolak:
        return tolak
    jenis, sumber_data = request.POST.get('jenis', ''), request.POST.get('sumber_data', '')
    try:
        program, jenis_pemilik, _, sasaran = _sasaran_bukti(request, pk)
        ep = _periksa_unggahan(request, jenis_pemilik, sasaran)
        tersimpan = unggah_langsung.selesaikan(
            request.POST.get('tiket', ''), request.user,
            _tujuan_tiket(program, jenis_pemilik, sasaran))
        if jenis_pemilik == 'dokumen':
            with transaction.atomic():
                # Kunci dulu, agar dua penyelesaian serentak menghasilkan satu dokumen.
                ProgramKerja.objects.select_for_update().get(pk=program.pk)
                obj = pusat_berkas.daftarkan_berkas(
                    tersimpan, sasaran, request.user, DOKUMEN_UNIT[sasaran][1])
                program.regulasi_acuan.add(obj)
            nama = obj.file_name
        else:
            obj = layanan_bukti.catat_bukti(
                tersimpan, jenis, _pemilik_bukti(program, jenis_pemilik, sasaran), request.user,
                ep=ep, sumber_data=sumber_data)
            if ep:
                _cerminkan_unggahan(request, obj, ep)
            nama = obj.nama
    except (layanan_bukti.BuktiDitolak, unggah_langsung.UnggahDitolak) as exc:
        jawab = {'error': str(exc)}
        if isinstance(exc, unggah_langsung.TiketMati):
            jawab['tiket_mati'] = True
        return JsonResponse(jawab, status=400)
    return JsonResponse({'id': obj.pk, 'nama': nama, 'ukuran': tersimpan.ukuran})


@login_required
@require_GET
def bukti_unduh(request, bid):
    """Satu-satunya jalan ke berkas bukti dari aplikasi; tautan berkas tidak pernah dirender."""
    bukti = get_object_or_404(BuktiProker, pk=bid)
    akses.wajib(layanan_bukti.bisa_akses_bukti(request.user, bukti))
    if not bukti.file_url:
        raise Http404('Berkas tidak tersedia.')
    return HttpResponseRedirect(bukti.file_url)


def _bukti_atau_403(request, bid):
    bukti = get_object_or_404(BuktiProker, pk=bid)
    akses.wajib(layanan_bukti.bisa_akses_bukti(request.user, bukti))
    return bukti


def _url_asal(bukti, program):
    """Layar tempat daftar bukti itu berada."""
    if program is None:
        return reverse('akreditasi:proker_program_daftar')
    if bukti.pelaksanaan_id:
        return _url_sel(program, bukti.pelaksanaan.kegiatan_id, bukti.pelaksanaan.bulan)
    if bukti.rapat_id:
        return f'{_url_layar(program, tahap=8)}#rapat'
    if bukti.tor_id:
        return reverse('akreditasi:proker_tor', args=[program.pk, bukti.tor.kegiatan_id])
    return _url_layar(program, tahap=5 if bukti.masalah_id else 1)


@login_required
@require_POST
def bukti_ep(request, bid):
    """Tampilkan bukti pada halaman EP, atau minta pilihan kebutuhan buktinya."""
    bukti = _bukti_atau_403(request, bid)
    akses.wajib(layanan_bukti.bisa_cerminkan(request.user, bukti))
    program = layanan_bukti.program_pemilik(bukti)
    url = _url_asal(bukti, program)
    try:
        ep = layanan_bukti.ep_dari_isian(request.POST.get('ep', ''))
        requirement = None
        pilihan = request.POST.get('requirement', '')
        if pilihan:
            requirement = ep.evidence_reqs.filter(pk=_int_atau_none(pilihan)).first()
            if requirement is None:
                raise layanan_bukti.BuktiDitolak(
                    'Kebutuhan bukti itu bukan milik EP yang dipilih.')
        layanan_bukti.cerminkan_bukti(bukti, ep, request.user, requirement)
    except layanan_bukti.PilihRequirement as exc:
        return render(request, 'akreditasi/proker/bukti_pilih_requirement.html', {
            'bukti': bukti, 'ep': ep, 'pilihan': exc.pilihan, 'url_asal': url,
            'program': program,
        })
    except layanan_bukti.BuktiDitolak as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'Bukti ditampilkan pada halaman EP {ep.code}.')
    return redirect(url)


@login_required
@require_POST
def bukti_hapus(request, bid):
    bukti = _bukti_atau_403(request, bid)
    program = layanan_bukti.program_pemilik(bukti)
    url = _url_asal(bukti, program)
    if bukti.pelaksanaan_id or bukti.rapat_id:
        tolak = _tolak_bila_berhenti(request, program, url)
        if tolak:
            return tolak
    try:
        layanan_bukti.hapus_bukti(bukti, request.user)
    except layanan_bukti.BuktiDitolak as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Bukti dihapus.')
    return redirect(url)


# ------------------------------------------------- Tahap 2: validasi data dan grading insiden

#: Status sel matriks -> (teks pendek, keterangan). Status dibaca dari teks, bukan hanya warna.
STATUS_VALIDASI = {
    'TERVALIDASI': ('Valid', 'Tervalidasi'),
    'PERLU_KOREKSI': ('Koreksi', 'Perlu koreksi dan validasi ulang'),
    'MENUNGGU_PENGESAHAN': ('Menunggu', 'Menunggu pengesahan kepala unit induk'),
    'BELUM_DIVALIDASI': ('Belum', 'Wajib divalidasi dan belum divalidasi'),
    'TIDAK_PERLU': ('Tak wajib', 'Ada data, tidak ada pemicu validasi wajib'),
    'BELUM_ADA_DATA': ('Kosong', 'Belum ada data'),
}
BULAN_PENDEK = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des')
KOLOM_KASUS = ('kasus', 'jumlah', 'bukti', 'penyebab')
BARIS_KASUS_MINIMAL = 5
LABEL_PEMICU = dict(ValidasiDataIndikator.PEMICU_CHOICES)


def _tanpa_nul(data):
    """Salinan QueryDict tanpa karakter NUL, yang ditolak PostgreSQL."""
    bersih = data.copy()
    for kunci, nilai in data.lists():
        bersih.setlist(kunci, [v.replace('\x00', '') for v in nilai])
    return bersih


def _pemicu_bawaan(per_pemicu):
    """Pemicu pertama yang belum lulus; lalu yang menunggu pengesahan; lalu pemicu pertama."""
    urut = [p for p in layanan_validasi.URUTAN_PEMICU if p in (per_pemicu or {})]
    for dicari in (('PERLU_KOREKSI', 'BELUM_DIVALIDASI'), ('MENUNGGU_PENGESAHAN',)):
        for pemicu in urut:
            if per_pemicu[pemicu] in dicari:
                return pemicu
    return urut[0] if urut else 'RUTIN'


def _label_pemicu(pemicu):
    return ', '.join(LABEL_PEMICU[p] for p in layanan_validasi.URUTAN_PEMICU if p in pemicu)


def _baris_kasus(data):
    """Baris kasus dari POST (empat daftar sejajar), termasuk baris kosong."""
    kolom = [data.getlist(k) for k in KOLOM_KASUS]
    return [dict(zip(KOLOM_KASUS, isi)) for isi in zip_longest(*kolom, fillvalue='')]


def _tahun_tahap_2(program, nilai):
    """Tahun yang ditampilkan Tahap 2: tahun program bila diminta, selain itu tahun data (T-1)."""
    return program.tahun if _int_atau_none(nilai) == program.tahun else _tahun_data(program)


def _url_tahap_2(program, tahun):
    if tahun == _tahun_data(program):
        return _url_layar(program, tahap=2)
    return _url_layar(program, tahap=2, tahun=tahun)


def _konteks_insiden(program, user, tahun):
    daftar = list(InsidenKeselamatan.objects.filter(
        unit_id__in=cakupan_ids(program.unit), tanggal_kejadian__year=tahun,
        jenis_insiden__in=JENIS_BAKU,
    ).select_related('unit', 'unit__induk_proker').order_by('tanggal_kejadian', 'pk'))
    wewenang = layanan_insiden.unit_berwenang_grading(user, [i.unit for i in daftar])
    hasil = []
    for i in daftar:
        tenggat = layanan_insiden.status_investigasi_tenggat(i)
        if not tenggat['batas']:
            keterangan = 'Belum di-grading'
        elif i.investigasi_selesai_at:
            keterangan = 'Selesai terlambat' if tenggat['terlambat'] else 'Selesai tepat waktu'
        elif i.status_investigasi == 'SELESAI':
            keterangan = 'Waktu selesai tidak tercatat'
        else:
            keterangan = 'Lewat tenggat' if tenggat['terlambat'] else 'Dalam tenggat'
        # Lokasi, deskripsi, dan pelapor sengaja tidak dibawa ke layar (F4-R6).
        hasil.append({
            'pk': i.pk, 'tanggal': i.tanggal_kejadian, 'unit': i.unit.name,
            'jenis': i.jenis_insiden, 'keparahan': i.get_tingkat_keparahan_display(),
            'lapor': layanan_insiden.ketepatan_lapor(i), 'grading': i.grading,
            'grading_label': i.get_grading_display(), 'tenggat': tenggat,
            'keterangan': keterangan, 'status': i.get_status_investigasi_display(),
            'bisa_grading': i.unit_id in wewenang,
        })
    return hasil


def _konteks_tahap_2(program, request, tahun, isian=None):
    """``isian`` = data POST formulir validasi yang ditolak. Tidak menulis apa pun."""
    user, hari_ini = request.user, timezone.localdate()
    indikator, peta = program.validasi_terbaca
    per_pemicu = layanan_validasi.status_pemicu(indikator, tahun, peta)
    matriks = {k: layanan_validasi.status_periode(v) for k, v in per_pemicu.items()}

    baris_matriks, tindak_lanjut = [], []
    for i in indikator:
        sel = []
        for bulan in range(1, 13):
            status = matriks[(i.pk, bulan)]
            teks, keterangan = STATUS_VALIDASI[status]
            sel.append({'bulan': bulan, 'nama_bulan': BULAN_PENDEK[bulan - 1], 'status': status,
                        'teks': teks, 'keterangan': keterangan,
                        'selesai': (tahun, bulan) < (hari_ini.year, hari_ini.month)})
            if status in layanan_validasi.URUTAN_STATUS[:3]:
                tindak_lanjut.append({
                    'indikator': i, 'bulan': bulan, 'nama_bulan': BULAN_NAMA[bulan - 1],
                    'keterangan': keterangan,
                    'pemicu': _label_pemicu([
                        p for p, s in per_pemicu[(i.pk, bulan)].items() if s != 'TERVALIDASI'])})
        baris_matriks.append({'indikator': i, 'sel': sel})

    riwayat = []
    baris_validasi = layanan_validasi.riwayat_validasi(indikator, tahun, peta)
    pengesah = akses.unit_disetujui(
        user, [v.indikator.unit for v in baris_validasi if v.indikator.unit is not None])
    lingkup = akses.unit_lingkup_baca(user)
    for v in baris_validasi:
        unit = v.indikator.unit
        menunggu = (v.status == 'MENUNGGU_PENGESAHAN' and v.terbaru and not v.data_berubah
                    and unit is not None and unit.pk in pengesah)
        terlibat = user.pk in (v.validator_id, v.pengumpul_id)
        riwayat.append({
            'v': v, 'nama_bulan': BULAN_NAMA[v.bulan - 1],
            'status_periode': matriks[(v.indikator_id, v.bulan)],
            'status_periode_teks': STATUS_VALIDASI[matriks[(v.indikator_id, v.bulan)]][1],
            'validator': v.validator and nama_tampil(v.validator),
            'pengumpul': v.pengumpul and nama_tampil(v.pengumpul),
            'pengesah': v.disahkan_oleh and nama_tampil(v.disahkan_oleh),
            'bisa_sahkan': menunggu and not terlibat,
            'terhalang_sahkan': menunggu and terlibat,
            'terhalang_pengumpul': menunggu and user.pk == v.pengumpul_id,
            # Sama dengan pemeriksaan ``validasi_bav``.
            'bisa_unduh': unit is not None and (lingkup is None or unit.pk in lingkup),
        })

    unit_ids = {i.unit_id for i in indikator if i.unit_id is not None}
    boleh = akses.unit_divalidasi(user, unit_ids)
    pilihan = [i for i in indikator if i.unit_id in boleh]
    data_unit = DataUnitTahunan.objects.filter(unit=program.unit, tahun=tahun).first()
    konteks = {
        'tahun_data': tahun,
        'tahun_data_pilihan': [
            (t, _url_layar(program, tahap=2, tahun=t))
            for t in (_tahun_data(program), program.tahun)],
        'bulan_pendek': BULAN_PENDEK,
        'baris_matriks': baris_matriks,
        'legenda': list(STATUS_VALIDASI.items()),
        'tindak_lanjut': tindak_lanjut,
        'riwayat': riwayat,
        'daftar_insiden': _konteks_insiden(program, user, tahun),
        'grading_pilihan': [
            (kode, label, *layanan_insiden.TENGGAT_INVESTIGASI[kode])
            for kode, label in InsidenKeselamatan.GRADING_CHOICES],
        'bukti_daftar': list(layanan_bukti.dengan_ep(data_unit.bukti.all())) if data_unit else [],
        'indikator_divalidasi': pilihan,
        'pk_divalidasi': {i.pk for i in pilihan},
    }
    if not pilihan:
        return konteks

    parameter = _tanpa_nul(request.GET)
    sumber = isian if isian is not None else parameter
    iid, bulan = _int_atau_none(sumber.get('indikator')), _int_atau_none(sumber.get('bulan'))
    terpilih = next((i for i in pilihan if i.pk == iid), None)
    nilai = {k: isian.get(k, '') if isian is not None else '' for k in (
        'pemicu', 'populasi', 'sesuai', 'periode_mulai', 'periode_selesai', 'catatan', 'seed_acak')}
    nilai['pengumpul'] = _int_atau_none(sumber.get('pengumpul'))
    if terpilih and bulan in range(1, 13):
        pemicu = per_pemicu[(terpilih.pk, bulan)] or {}
        konteks['periode_terpilih'] = {
            'indikator': terpilih, 'nama_bulan': BULAN_NAMA[bulan - 1],
            'catatan': layanan_validasi.catatan_periode(peta, terpilih.pk, tahun, bulan),
            # RUTIN bukan pemicu wajib.
            'pemicu': _label_pemicu([p for p in pemicu if p != 'RUTIN'])}
        if isian is None:
            nilai['pemicu'] = _pemicu_bawaan(pemicu)
        if request.method == 'GET' and parameter.get('acak'):
            sampel = layanan_validasi.sampel_acak_rme(
                terpilih, tahun, bulan, seed=parameter.get('seed') or None)
            konteks['sampel_acak'] = sampel
            nilai['seed_acak'] = sampel['seed']

    unit_pilihan = {i.unit_id: i.unit for i in pilihan}
    sebut_unit = len({i.unit_id for i in indikator if i.unit_id is not None}) > 1
    pengumpul = []
    for u, unit_u in akses.calon_pengumpul(unit_pilihan):
        if u.pk != user.pk:
            label = nama_tampil(u)
            if sebut_unit:
                label += f" ({', '.join(sorted(unit_pilihan[pk].name for pk in unit_u))})"
            pengumpul.append((u.pk, label))
    baris = _baris_kasus(isian) if isian is not None else []
    baris += [dict.fromkeys(KOLOM_KASUS, '') for _ in range(BARIS_KASUS_MINIMAL - len(baris))]
    konteks.update({
        'indikator_terpilih': iid,
        'bulan_terpilih': bulan,
        'bulan_pilihan': list(enumerate(BULAN_NAMA, 1)),
        'pemicu_pilihan': ValidasiDataIndikator.PEMICU_CHOICES,
        'pengumpul_pilihan': sorted(pengumpul, key=lambda p: (p[1].casefold(), p[0])),
        'nilai': nilai,
        'baris_kasus': baris,
        'baris_kasus_maks': layanan_validasi.BARIS_KASUS_MAKS,
    })
    return konteks


def _angka_formulir(teks):
    """None bila kosong atau bukan bilangan bulat; layanan yang menyebutkan kesalahannya."""
    return _int_atau_none((teks or '').strip())


def _isian_validasi(post):
    """Argumen ``catat_validasi`` dari POST; ValidasiDitolak untuk isian yang tidak terbaca.

    Hanya isian yang dipakai metode pemicu itu yang dibaca.
    """
    pemicu = post.get('pemicu', '')
    metode = layanan_validasi.METODE_PEMICU.get(pemicu)
    pengumpul_id = _int_atau_none(post.get('pengumpul'))
    data = {
        'pemicu': pemicu,
        'pengumpul': User.objects.filter(pk=pengumpul_id).first() if pengumpul_id else None,
        'catatan': post.get('catatan', ''),
        'seed_acak': post.get('seed_acak', '').strip(),
    }
    if metode == 'VERIFIKASI_KASUS':
        kasus = _baris_kasus(post)
        for baris in kasus:
            teks = baris['jumlah'].strip()
            baris['jumlah'] = _int_atau_none(teks)
            if teks and baris['jumlah'] is None:
                raise layanan_validasi.ValidasiDitolak(
                    'Jumlah kasus harus berupa bilangan bulat minimal 1.')
        data['penjelasan_kasus'] = kasus
        return data
    data['populasi'] = _angka_formulir(post.get('populasi'))
    data['sesuai'] = _angka_formulir(post.get('sesuai'))
    if metode == 'AUDIT_SILANG':
        for kunci in ('periode_mulai', 'periode_selesai'):
            teks = post.get(kunci, '').strip()
            data[kunci] = _tanggal_iso(teks)
            if teks and data[kunci] is None:
                raise layanan_validasi.ValidasiDitolak('Tanggal periode audit tidak terbaca.')
    return data


@login_required
@require_GET
def validasi_daftar(request, pk):
    return _ke_tahap(_program_atau_403(request, pk), 2)


@login_required
@require_POST
def validasi_catat(request, pk):
    program = _program_atau_403(request, pk)
    isian = _tanpa_nul(request.POST)
    tahun = _tahun_tahap_2(program, isian.get('tahun'))
    iid = _int_atau_none(isian.get('indikator'))
    indikator = None
    if iid is not None:
        indikator = get_object_or_404(layanan_validasi.indikator_program(program), pk=iid)
        if indikator.unit is not None:
            akses.wajib(akses.bisa_validasi(request.user, indikator.unit))
    else:
        akses.wajib(akses.unit_divalidasi(request.user, cakupan_ids(program.unit)))
    try:
        if indikator is None:
            raise layanan_validasi.ValidasiDitolak('Pilih indikator yang divalidasi.')
        hasil = layanan_validasi.catat_validasi(
            indikator, tahun, _int_atau_none(isian.get('bulan')),
            validator=request.user, **_isian_validasi(isian))
    except layanan_validasi.ValidasiDitolak as exc:
        messages.error(request, str(exc))
        return _render_layar(request, program, 2, url_layar=_url_tahap_2(program, tahun),
                             isian_validasi=isian, tahun_tahap_2=tahun)
    messages.success(
        request, f'Validasi {hasil.nomor_berita_acara} dicatat dengan status '
                 f'{hasil.get_status_display()}.')
    return redirect(_url_tahap_2(program, tahun))


def _validasi_atau_403(request, vid):
    validasi = get_object_or_404(
        ValidasiDataIndikator.objects.select_related('indikator', 'indikator__unit'), pk=vid)
    unit = validasi.indikator.unit
    akses.wajib(unit is not None and akses.bisa_baca(request.user, unit))
    return validasi


def _kembali_ke_tahap_2(request, tahun_rekaman):
    """Layar program asal (isian ``program``) bila masih boleh dibaca, selain itu daftar program.

    Tahunnya mengikuti rekaman yang baru ditindaklanjuti.
    """
    pk = _int_atau_none(request.POST.get('program'))
    program = ProgramKerja.objects.select_related('unit').filter(pk=pk).first() if pk else None
    if program is not None and akses.bisa_baca(request.user, program.unit):
        return redirect(_url_tahap_2(program, _tahun_tahap_2(program, tahun_rekaman)))
    return redirect('akreditasi:proker_program_daftar')


@login_required
@require_POST
def validasi_sahkan(request, vid):
    validasi = _validasi_atau_403(request, vid)
    try:
        layanan_validasi.sahkan_validasi(validasi, request.user)
    except layanan_validasi.ValidasiDitolak as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'Validasi {validasi.nomor_berita_acara} disahkan.')
    return _kembali_ke_tahap_2(request, validasi.tahun)


@login_required
@require_GET
def validasi_bav(request, vid):
    validasi = _validasi_atau_403(request, vid)
    respons = HttpResponse(bav_pdf(validasi), content_type='application/pdf')
    nama = re.sub(r'[^A-Za-z0-9._-]+', '-', validasi.nomor_berita_acara) or f'BAV-{validasi.pk}'
    respons['Content-Disposition'] = f'attachment; filename="{nama}.pdf"'
    return respons


@login_required
@require_POST
def insiden_grading(request, iid):
    insiden = get_object_or_404(InsidenKeselamatan, pk=iid)
    try:
        layanan_insiden.beri_grading(
            insiden, _tanpa_nul(request.POST).get('grading', ''), request.user)
    except layanan_insiden.GradingTidakBerwenang:
        raise  # PermissionDenied: menjadi 403
    except layanan_insiden.GradingDitolak as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'Grading insiden #{insiden.pk} disimpan.')
    return _kembali_ke_tahap_2(request, insiden.tanggal_kejadian.year)


# ------------------------------------------------------------ Tahap 6: indikator mutu

LABEL_TW = (1, 2, 3, 4)

# Himpunan indikator yang boleh diusulkan pada Tahap 6: INM, IMP-RS, dan IMP-Unit (termasuk kode lama).
JENIS_IMUT = ('INM', 'NASIONAL', 'IMRS', 'IMP_RS', 'IMU', 'IMP_UNIT')


def _indikator_dapat_diusulkan(program):
    """Indikator aktif dalam lingkup unit program dengan jenis INM, IMP-RS, atau IMP-Unit."""
    return IndikatorMutu.objects.filter(
        unit_id__in=cakupan_ids(program.unit), aktif=True, jenis__in=JENIS_IMUT)


def _konteks_tahap_6(program, user, bisa_tulis):
    tahun_capaian = program.tahun - 1
    daftar = list(program.indikator.select_related('indikator', 'masalah').order_by('pk'))
    target = {}
    for t in TargetIndikator.objects.filter(
            indikator_id__in=[pi.indikator_id for pi in daftar], tahun=program.tahun):
        target.setdefault(t.indikator_id, {})[t.triwulan] = t.nilai
    bisa_putus = program.status != 'DITETAPKAN' and akses.bisa_setujui(user, program.unit)
    ids = [pi.indikator_id for pi in daftar]
    ada_bulanan = set(CatatanIndikator.objects.filter(
        indikator_id__in=ids, tahun=tahun_capaian).values_list('indikator_id', flat=True))
    manual = {c.indikator_id: c for c in CapaianTahunanManual.objects.filter(
        indikator_id__in=ids, tahun=tahun_capaian)}
    capaian_semua = layanan_evaluasi.capaian_tahunan_massal(
        [pi.indikator for pi in daftar], tahun_capaian)
    baris = []
    for pi in daftar:
        nilai = target.get(pi.indikator_id, {})
        capaian, sumber, dikunci = capaian_semua[pi.indikator_id]
        terisi, total = pi.indikator.kelengkapan_profil()
        baris.append({
            'pi': pi, 'indikator': pi.indikator, 'terisi': terisi, 'total': total,
            'tahunan': nilai.get(0), 'tw': [(n, nilai.get(n)) for n in LABEL_TW],
            'capaian': capaian, 'sumber_capaian': sumber,
            'tanpa_bulan': ', '.join(BULAN_NAMA[b - 1] for b in dikunci),
            'jenis_label': _LABEL_JENIS_PROFIL.get(
                pi.indikator.jenis_standar, pi.indikator.get_jenis_display()),
            'manual': manual.get(pi.indikator_id),
            'bisa_isi_capaian': bisa_tulis and pi.indikator_id not in ada_bulanan,
            'bisa_putus': bisa_putus and pi.status_penetapan == 'USULAN',
        })
    ada_survei = (ada_rawat_inap_di_cakupan(program.unit)
                  or program.unit.tautan_survei.exists())
    bisa_survei = ada_survei and akses.bisa_catat(user, program.unit)
    konteks = {'baris_indikator': baris, 'tahun_capaian': tahun_capaian,
               'bisa_survei': bisa_survei,
               # Validator tidak mengelola tautan tetapi memeriksa hasil dan daftar respons.
               'bisa_rekap_survei': (ada_survei and not bisa_survei
                                     and akses.bisa_validasi(user, program.unit)),
               'ada_disetujui': any(pi.status_penetapan == 'DISETUJUI' for pi in daftar),
               'bisa_putus_indikator': bisa_putus,
               'imut_unit_dipilih': sum(
                   pi.status_penetapan != 'DITOLAK' and pi.indikator.jenis_standar == 'IMU'
                   for pi in daftar),
               'jumlah_imut_unit': layanan_indikator.JUMLAH_IMUT_UNIT}
    if bisa_tulis:
        terpakai = set(program.indikator.exclude(status_penetapan='DITOLAK').values_list(
            'indikator_id', flat=True))
        konteks['calon_indikator'] = [
            (i, _LABEL_JENIS_PROFIL.get(i.jenis_standar, ''))
            for i in _indikator_dapat_diusulkan(program).exclude(pk__in=terpakai)
            .order_by('kode_indikator')]
        konteks['masalah_pilihan'] = list(program.masalah.order_by('pk'))
    return konteks


def _indikator_dalam_lingkup_atau_403(request, program, iid):
    indikator = get_object_or_404(IndikatorMutu, pk=iid)
    akses.wajib(akses.indikator_dalam_lingkup(request.user, program, indikator))
    return indikator


def _audit_indikator(request, aksi, indikator, detail):
    AuditLog.objects.create(
        user=request.user, aksi=aksi, model_name='IndikatorMutu',
        object_repr=f'{indikator.kode_indikator} - {indikator.nama_indikator}'[:250], detail=detail)


def _usulkan(request, program, indikator, masalah=None):
    """Usulkan indikator dan beri tahu bila sudah disetujui (layanan tidak mengubahnya)."""
    sudah = ProgramIndikator.objects.filter(
        program=program, indikator=indikator, status_penetapan='DISETUJUI').exists()
    layanan_indikator.usulkan_indikator(program, indikator, masalah=masalah, user=request.user)
    if sudah:
        messages.info(request, 'Indikator ini sudah disetujui.')
    else:
        messages.success(request, f'Indikator {indikator.kode_indikator} diusulkan.')


@login_required
@require_POST
def indikator_usul(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    iid = _int_atau_none(request.POST.get('indikator'))
    if iid is None:
        return HttpResponseBadRequest('Pilih indikator yang akan diusulkan.')
    indikator = _indikator_dalam_lingkup_atau_403(request, program, iid)
    if not _indikator_dapat_diusulkan(program).filter(pk=indikator.pk).exists():
        messages.error(request, 'Indikator ini tidak dapat diusulkan untuk program ini.')
        return _ke_tahap(program, 6)
    mid = _int_atau_none(request.POST.get('masalah'))
    masalah = _masalah_program(program, mid) if mid is not None else None
    _usulkan(request, program, indikator, masalah)
    return _ke_tahap(program, 6)


def _baris_usulan_atau_404(program, indikator):
    return get_object_or_404(ProgramIndikator, program=program, indikator=indikator)


def _simpan_bila_berubah(request, pi, program, indikator, simpan, alasan, pesan_sukses,
                         semua_tahun=False):
    """Jalankan `simpan` dalam transaksi; indikator disetujui kembali ke usulan bila ada perubahan."""
    with transaction.atomic():
        simpan()
        _audit_indikator(request, 'UPDATE', indikator, alasan)
        kembali = layanan_indikator.kembalikan_ke_usulan(pi, request.user, alasan)
        lain = ', '.join(
            layanan_indikator.program_ditetapkan_lain(program, indikator, semua_tahun))
        if lain:
            _audit_indikator(
                request, 'UPDATE', indikator,
                f'Indikator juga dipakai program yang sudah disetujui atau ditetapkan: {lain}. '
                f'Diubah lewat program {program.nomor}.')
    if lain:
        messages.warning(
            request, 'Indikator ini juga dipakai program yang sudah disetujui atau '
                     f'ditetapkan: {lain}. '
                     'Dokumen program itu ikut memakai isi yang baru.')
    if kembali:
        messages.info(request, 'Perubahan disimpan. Indikator kembali menjadi usulan dan perlu '
                               'disetujui ulang oleh atasan.')
    else:
        messages.success(request, pesan_sukses)


@login_required
def indikator_profil(request, pk, iid):
    if request.method not in ('GET', 'HEAD', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    program = _program_atau_403(request, pk, tulis=request.method == 'POST')
    indikator = _indikator_dalam_lingkup_atau_403(request, program, iid)
    pi = _baris_usulan_atau_404(program, indikator)
    bisa_tulis = akses.bisa_sunting(request.user, program.unit, program.status)
    if request.method == 'POST':
        form = ProfilIndikatorForm(request.POST, instance=indikator)
        if form.is_valid():
            # form.initial dibuat sebelum instance diubah oleh validasi form
            berubah = any((form.initial.get(k) or '') != (v or '') for k, v in form.cleaned_data.items())
            if berubah:
                _simpan_bila_berubah(
                    request, pi, program, indikator, form.save,
                    f'Profil indikator diubah lewat program {program.nomor}.',
                    'Profil indikator berhasil disimpan.', semua_tahun=True)
            else:
                messages.info(request, 'Tidak ada perubahan yang disimpan.')
            return _ke_tahap(program, 6)
    else:
        form = ProfilIndikatorForm(instance=indikator)
    return render(request, 'akreditasi/proker/form_indikator.html', {
        'program': program, 'indikator': indikator, 'form': form, 'mode': 'profil',
        'bisa_tulis': bisa_tulis, 'profil': indikator.profil_20_elemen(program.tahun),
        'ai_boleh': pi.status_penetapan != 'DITOLAK',
        'url_kembali': _url_layar(program, tahap=6)})


@login_required
@require_POST
def indikator_target(request, pk, iid):
    program = _program_atau_403(request, pk, tulis=True)
    indikator = _indikator_dalam_lingkup_atau_403(request, program, iid)
    pi = _baris_usulan_atau_404(program, indikator)
    form = TargetForm(request.POST)
    if not form.is_valid():
        _pesan_form(request, form)
        return _ke_tahap(program, 6)
    data = form.cleaned_data
    tw = {n: data[f'tw{n}'] for n in LABEL_TW}
    if not layanan_indikator.target_berubah(indikator, program.tahun, data['tahunan'], tw):
        messages.info(request, 'Tidak ada perubahan yang disimpan.')
        return _ke_tahap(program, 6)
    try:
        _simpan_bila_berubah(
            request, pi, program, indikator,
            lambda: layanan_indikator.atur_target(indikator, program.tahun, data['tahunan'], tw),
            f'Target {program.tahun} diatur lewat program {program.nomor}.',
            'Target indikator berhasil disimpan.')
    except ValidationError as exc:
        for pesan in exc.messages:
            messages.error(request, pesan)
    return _ke_tahap(program, 6)


@login_required
@require_POST
def indikator_capaian(request, pk, iid):
    program = _program_atau_403(request, pk, tulis=True)
    indikator = _indikator_dalam_lingkup_atau_403(request, program, iid)
    _baris_usulan_atau_404(program, indikator)
    form = CapaianForm(request.POST)
    if not form.is_valid():
        _pesan_form(request, form)
        return _ke_tahap(program, 6)
    try:
        # Tahun selalu dihitung di server; isian tahun dari klien diabaikan.
        layanan_indikator.simpan_capaian_manual(
            indikator, program.tahun - 1, form.cleaned_data['nilai'], form.cleaned_data['sumber'],
            request.user)
    except ValidationError as exc:
        for pesan in exc.messages:
            messages.error(request, pesan)
    else:
        messages.success(request, f'Capaian {program.tahun - 1} berhasil disimpan.')
    return _ke_tahap(program, 6)


@login_required
@require_POST
def indikator_putus(request, pk, piid):
    program = _program_atau_403(request, pk)
    pi = get_object_or_404(
        ProgramIndikator.objects.select_related('indikator'), pk=piid, program=program)
    akses.wajib(akses.indikator_dalam_lingkup(request.user, program, pi.indikator))
    try:
        layanan_indikator.putuskan_indikator(
            pi, request.POST.get('keputusan', ''), request.user, request.POST.get('catatan', ''))
    except AlurDitolak:
        raise PermissionDenied
    except ValidationError as exc:
        for pesan in exc.messages:
            messages.error(request, pesan)
    else:
        messages.success(request, 'Keputusan indikator berhasil disimpan.')
    return _ke_tahap(program, 6)


def _simpan_indikator_baru(form, unit):
    """Simpan indikator dengan kode IMU-{KODE_UNIT}-{NNN} berikutnya; ulangi bila bertabrakan."""
    awalan = f'IMU-{unit.code}-'
    for _ in range(5):
        nomor = 0
        for kode in IndikatorMutu.objects.filter(kode_indikator__startswith=awalan).values_list(
                'kode_indikator', flat=True):
            akhir = kode[len(awalan):]
            if akhir.isdigit():
                nomor = max(nomor, int(akhir))
        indikator = form.save(commit=False)
        indikator.kode_indikator = f'{awalan}{nomor + 1:03d}'
        indikator.jenis = 'IMU'
        indikator.unit = unit
        indikator.aktif = True
        try:
            with transaction.atomic():
                indikator.save()
        except IntegrityError:
            indikator.pk = None
            indikator._state.adding = True
            continue
        return indikator
    raise ValidationError('Kode indikator belum dapat dibangkitkan; coba lagi.')


@login_required
def indikator_dari_masalah(request, pk, mid):
    if request.method not in ('GET', 'HEAD', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    program = _program_atau_403(request, pk, tulis=True)
    masalah = _masalah_program(program, mid)
    if request.method == 'POST':
        form = IndikatorBaruForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    indikator = _simpan_indikator_baru(form, program.unit)
                    _audit_indikator(request, 'CREATE', indikator,
                                     f'Indikator dibuat dari masalah program {program.nomor}.')
                    layanan_indikator.usulkan_indikator(
                        program, indikator, masalah=masalah, user=request.user)
            except ValidationError as exc:
                for pesan in exc.messages:
                    messages.error(request, pesan)
            else:
                messages.success(request, f'Indikator {indikator.kode_indikator} dibuat dan diusulkan.')
                return _ke_tahap(program, 6)
    else:
        awal = layanan_kandidat.rancang_indikator(masalah)
        form = IndikatorBaruForm(initial={
            k: awal[k] for k in ('nama_indikator', 'arah_target') if k in awal})
    return render(request, 'akreditasi/proker/form_indikator.html', {
        'program': program, 'masalah': masalah, 'form': form, 'mode': 'baru', 'bisa_tulis': True,
        'url_kembali': _url_layar(program, tahap=5)})


# ---------------------------------------------------------------- dasbor kapasitas

TAHUN_KAPASITAS_AWAL = 2020
NAMA_BULAN = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des')
METRIK_BERNILAI_ALASAN = ('bor', 'avlos', 'toi', 'bto')


def _tahun_kapasitas(teks):
    """Tahun yang sah (2020 sampai tahun berjalan) atau None."""
    if re.fullmatch(r'[0-9]{4}', teks or ''):
        tahun = int(teks)
        if TAHUN_KAPASITAS_AWAL <= tahun <= timezone.localdate().year:
            return tahun
    return None


def _unit_kapasitas(request):
    """Unit dari ``?unit=``, atau unit profil bila tidak disebut; None bila tidak ada keduanya."""
    teks = request.GET.get('unit', '')
    if not teks:
        profil = getattr(request.user, 'profile', None)
        return profil.unit_kerja if profil else None
    if not re.fullmatch(r'[0-9]{1,9}', teks):
        raise Http404
    return get_object_or_404(UnitKerja, pk=int(teks))


def _bulanan_sah(bulanan):
    """Data bulanan tersimpan lengkap 12 baris; bentuk lama dianggap tidak tersedia."""
    def angka(nilai):
        return nilai is None or isinstance(nilai, (int, float))

    def sah(baris):
        if not isinstance(baris, dict) or 'sampai' not in baris:
            return False
        for kunci, _, _ in METRIK_KAPASITAS:
            if kunci not in baris:
                return False
            nilai = baris[kunci]
            if kunci in METRIK_BERNILAI_ALASAN:
                if not isinstance(nilai, dict) or 'nilai' not in nilai:
                    return False
                nilai = nilai['nilai']
            if not angka(nilai):
                return False
        if baris['sampai'] is None:
            return True
        try:
            dt.date.fromisoformat(baris['sampai'])
        except (TypeError, ValueError):
            return False
        return True

    return isinstance(bulanan, list) and len(bulanan) == 12 and all(map(sah, bulanan))


def _grafik_kapasitas(bulanan, tahun):
    """Enam metrik, masing-masing 12 baris tabel; nilai None = celah pada grafik."""
    grafik = []
    for kunci, label, satuan in METRIK_KAPASITAS:
        baris = []
        for bulan, data in enumerate(bulanan, start=1):
            sampai = data['sampai'] and dt.date.fromisoformat(data['sampai'])
            nilai, alasan = data[kunci], ''
            if isinstance(nilai, dict):
                nilai, alasan = nilai['nilai'], nilai.get('alasan', '')
            if sampai is None:
                nilai = None
            berjalan = sampai is not None and sampai.day < calendar.monthrange(tahun, bulan)[1]
            baris.append({
                'bulan': bulan, 'nama': NAMA_BULAN[bulan - 1], 'belum': sampai is None,
                'sampai': f's.d. {sampai:%d/%m/%Y}' if berjalan else '',
                'nilai': nilai, 'alasan': alasan,
                'luar_pita': kunci in PITA_DEPKES and di_luar_pita(kunci, nilai, bulanan=True),
            })
        pita = PITA_DEPKES.get(kunci) if kunci != 'bto' else None
        grafik.append({
            'kunci': kunci, 'label': label, 'satuan': satuan, 'baris': baris,
            'pita': list(pita) if pita else None,
            'ada_nilai': any(b['nilai'] is not None for b in baris),
        })
    return grafik


def _sampai_sebelum_akhir_tahun(tahunan, tahun):
    """Tanggal akhir ringkasan tahunan bila tahunnya belum penuh, selain itu None."""
    sampai = _tanggal_iso(tahunan.get('sampai')) if isinstance(tahunan, dict) else None
    return sampai if sampai and sampai < dt.date(tahun, 12, 31) else None


@login_required
@require_GET
def kapasitas_dasbor(request):
    """Membaca data tersimpan saja: GET tidak menghitung dan tidak membuat baris."""
    tahun_ini = timezone.localdate().year
    tahun = _tahun_kapasitas(request.GET.get('tahun')) or tahun_ini
    unit = _unit_kapasitas(request)
    if unit is not None:
        akses.wajib(akses.bisa_baca(request.user, unit))
    daftar_unit = list(_unit_terlihat(request.user))
    if unit is not None and unit not in daftar_unit:
        daftar_unit.append(unit)  # unit nonaktif yang dibuka langsung tetap terpilih
    konteks = {
        'unit': unit, 'tahun': tahun, 'daftar_unit': daftar_unit,
        'daftar_tahun': range(tahun_ini, TAHUN_KAPASITAS_AWAL - 1, -1),
    }
    if unit is not None:
        data = layanan_data.ambil_data_unit(unit, tahun)
        otomatis = data.otomatis if data and data.disegarkan_at else None
        kapasitas = otomatis.get('kapasitas') if isinstance(otomatis, dict) else None
        if not isinstance(kapasitas, dict):
            kapasitas = {}
        tahunan, bulanan = kapasitas.get('tahunan'), kapasitas.get('bulanan')
        konteks.update({
            'data_unit': data,
            'ringkasan_sampai': _sampai_sebelum_akhir_tahun(tahunan, tahun),
            'bisa_catat_data': akses.bisa_catat(request.user, unit),
            'ringkasan': _baris_kapasitas(tahunan) if isinstance(tahunan, dict) and tahunan else [],
        })
        if _bulanan_sah(bulanan):
            grafik = _grafik_kapasitas(bulanan, tahun)
            konteks['grafik'] = grafik
            konteks['data_grafik'] = {
                'label': list(NAMA_BULAN),
                'catatan': [b['sampai'] for b in grafik[0]['baris']],
                'grafik': [
                    {'kunci': g['kunci'], 'satuan': g['satuan'], 'pita': g['pita'],
                     'nilai': [b['nilai'] for b in g['baris']]}
                    for g in grafik],
            }
    return render(request, 'akreditasi/proker/kapasitas_dasbor.html', konteks)


@login_required
@require_POST
def kapasitas_segarkan(request, uid):
    unit = get_object_or_404(UnitKerja, pk=uid)
    akses.wajib(akses.bisa_catat(request.user, unit))
    tahun = _tahun_kapasitas(request.POST.get('tahun'))
    if tahun is None:
        return HttpResponseBadRequest('Tahun tidak sah.')
    layanan_data.segarkan_data_unit(unit, tahun)
    messages.success(request, f'Data tahun {tahun} berhasil disegarkan.')
    return redirect(f"{reverse('akreditasi:proker_kapasitas')}?unit={unit.pk}&tahun={tahun}")


# ----------------------------------------------- Tahap 7: kegiatan, RAB, Gantt, dan TOR

def _kegiatan_program(program, kid):
    return get_object_or_404(KegiatanProker, pk=kid, program=program)


def _nama_bulan_jadwal(jadwal):
    if not isinstance(jadwal, list):
        return ''
    return ', '.join(BULAN_PENDEK[b - 1] for b in range(1, 13) if b in jadwal)


def _usulan_tampil(program):
    kelompok, metode = dict(KegiatanProker.KELOMPOK_CHOICES), dict(KegiatanProker.METODE_CHOICES)
    return [
        {**u, 'kelompok_teks': kelompok[u['kelompok']], 'metode_teks': metode[u['metode']],
         'jadwal_teks': _nama_bulan_jadwal(u['jadwal_bulan'])}
        for u in layanan_kegiatan.rancang_kegiatan(program)]


def _konteks_tahap_7(program, user, bisa_tulis, katalog=None, form_tambah=None, form_ubah=None,
                     form_rab=None, rab_untuk=None):
    """Kegiatan beserta RAB, Gantt, usulan, dan konsolidasi; jumlah kueri tidak bergantung pada
    banyaknya kegiatan, item, atau unit turunan. Tidak menulis apa pun."""
    katalog = katalog or KatalogEP()
    pilihan = PilihanKegiatan(program)
    total = layanan_kegiatan.total_rab_per_kegiatan(program)
    daftar = []
    kegiatan = program.kegiatan.select_related(
        'sasaran_bsc', 'program_indikator__indikator', 'masalah', 'tor',
    ).prefetch_related('rab', 'ep_terkait')
    for k in kegiatan:
        item = {'kegiatan': k, 'jadwal': _nama_bulan_jadwal(k.jadwal_bulan),
                'total': total.get(k.pk, 0), 'rab': k.rab.all(),
                'usulan': 'USULAN' in (k.sumber_isian or {}).values()}
        if bisa_tulis:
            item['form'] = (
                form_ubah if form_ubah is not None and form_ubah.instance.pk == k.pk
                else KegiatanForm(instance=k, pilihan=pilihan, katalog=katalog,
                                  auto_id=f'k{k.pk}_%s'))
            item['form_rab'] = (
                form_rab if form_rab is not None and rab_untuk == k.pk
                else ItemRABForm(auto_id=f'r{k.pk}_%s'))
        daftar.append(item)
    konteks = {
        'daftar_kegiatan': daftar,
        'gantt': layanan_kegiatan.matriks_gantt(program),
        'bulan_pendek': BULAN_PENDEK,
        'total_rab': layanan_kegiatan.total_rab_program(program),
        'mode_anggaran_pilihan': ProgramKerja.MODE_ANGGARAN_CHOICES,
    }
    if program.unit.jenjang_proker in (1, 2, 3):
        baris = layanan_kegiatan.rab_konsolidasi(program)
        # Penjumlahan mencakup unit organisasi yang tidak selalu boleh dibaca pengguna.
        lingkup = akses.unit_lingkup_baca(user)
        for b in baris:
            b['bisa_buka'] = lingkup is None or b['unit'].pk in lingkup
        konteks['konsolidasi'] = baris
        konteks['jumlah_konsolidasi'] = layanan_kegiatan.jumlah_konsolidasi(baris)
        konteks['ada_konsolidasi'] = True
    if bisa_tulis:
        konteks.update({
            'usulan': _usulan_tampil(program),
            'form_tambah': form_tambah or KegiatanForm(
                instance=KegiatanProker(program=program), pilihan=pilihan, katalog=katalog,
                auto_id='baru_%s'),
            'daftar_kode_ep': katalog.pilihan(),
        })
    return konteks


def _tulis_kegiatan(request, program, fungsi, pesan_sukses, form=None, **isian):
    """Jalankan satu perubahan Tahap 7; penolakan menjadi pesan, lalu kembali ke layar.

    Bila ``form`` diberikan, penolakan validasi menampilkan ulang layar dengan isiannya."""
    try:
        fungsi()
    except layanan_kegiatan.KegiatanDitolak as exc:
        messages.error(request, str(exc))
    except ValidationError as exc:
        if form is None:
            for pesan in exc.messages:
                messages.error(request, pesan)
        else:
            galat = getattr(exc, 'error_dict', None) or {None: exc.error_list}
            for kolom, daftar in galat.items():
                form.add_error(kolom if kolom in form.fields else None,
                               [pesan for e in daftar for pesan in e.messages])
            return _tolak_kegiatan(request, program, form, **isian)
    else:
        messages.success(request, pesan_sukses)
    return _ke_tahap(program, 7)


def _tolak_kegiatan(request, program, form, **isian):
    """Tampilkan lagi layar Tahap 7 (200) agar isian yang ditolak tidak hilang."""
    _pesan_form(request, form)
    return _render_layar(request, program, 7, url_layar=_url_layar(program, tahap=7), **isian)


@login_required
@require_POST
def kegiatan_tambah(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    katalog = KatalogEP()
    form = KegiatanForm(
        _tanpa_nul(request.POST), instance=KegiatanProker(program=program),
        pilihan=PilihanKegiatan(program), katalog=katalog, auto_id='baru_%s')
    if not form.is_valid():
        return _tolak_kegiatan(request, program, form, katalog=katalog, form_tambah=form)
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.buat_kegiatan(
            program, form.data_layanan(), request.user, hash_ai_kiriman(request.POST)),
        'Kegiatan berhasil ditambahkan.', form, katalog=katalog, form_tambah=form)


@login_required
@require_POST
def kegiatan_usulan(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    iid = _tanpa_nul(request.POST).get('program_indikator_id', '')
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.pakai_usulan(program, iid, request.user),
        'Kegiatan dari usulan ada di daftar; periksa dan sesuaikan.')


@login_required
@require_POST
def kegiatan_ubah(request, pk, kid):
    program = _program_atau_403(request, pk, tulis=True)
    kegiatan = _kegiatan_program(program, kid)
    katalog = KatalogEP()
    form = KegiatanForm(
        _tanpa_nul(request.POST), instance=kegiatan, pilihan=PilihanKegiatan(program),
        katalog=katalog, auto_id=f'k{kegiatan.pk}_%s')
    if not form.is_valid():
        return _tolak_kegiatan(request, program, form, katalog=katalog, form_ubah=form)
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.ubah_kegiatan(
            program, kegiatan.pk, form.data_layanan(), request.user,
            hash_ai_kiriman(request.POST)),
        'Kegiatan berhasil diubah.', form, katalog=katalog, form_ubah=form)


@login_required
@require_POST
def kegiatan_hapus(request, pk, kid):
    program = _program_atau_403(request, pk, tulis=True)
    kegiatan = _kegiatan_program(program, kid)
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.hapus_kegiatan(program, kegiatan.pk, request.user),
        'Kegiatan dihapus.')


@login_required
@require_POST
def rab_item(request, pk, kid):
    program = _program_atau_403(request, pk, tulis=True)
    kegiatan = _kegiatan_program(program, kid)
    form = ItemRABForm(_tanpa_nul(request.POST), auto_id=f'r{kegiatan.pk}_%s')
    if not form.is_valid():
        return _tolak_kegiatan(request, program, form, form_rab=form, rab_untuk=kegiatan.pk)
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.tambah_item_rab(
            program, kegiatan.pk, form.cleaned_data, request.user),
        'Item RAB ditambahkan.', form, form_rab=form, rab_untuk=kegiatan.pk)


@login_required
@require_POST
def rab_hapus(request, pk, rid):
    program = _program_atau_403(request, pk, tulis=True)
    item = get_object_or_404(ItemRAB, pk=rid, kegiatan__program=program)
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.hapus_item_rab(program, item.pk, request.user),
        'Item RAB dihapus.')


@login_required
@require_POST
def mode_anggaran(request, pk):
    program = _program_atau_403(request, pk, tulis=True)
    mode = request.POST.get('mode_anggaran', '')
    return _tulis_kegiatan(
        request, program,
        lambda: layanan_kegiatan.atur_mode_anggaran(program, mode, request.user),
        'Mode anggaran disimpan.')


@login_required
def tor(request, pk, kid):
    if request.method not in ('GET', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    program = _program_atau_403(request, pk, tulis=request.method == 'POST')
    kegiatan = _kegiatan_program(program, kid)
    rekaman = TorKegiatan.objects.filter(kegiatan=kegiatan).first()
    isian = _tanpa_nul(request.POST) if request.method == 'POST' else None
    form = TorForm(isian, instance=rekaman or TorKegiatan(kegiatan=kegiatan))
    url = reverse('akreditasi:proker_tor', args=[program.pk, kegiatan.pk])
    if request.method == 'POST':
        if form.is_valid():
            try:
                layanan_kegiatan.simpan_tor(
                    program, kegiatan.pk, form.cleaned_data, request.user,
                    hash_ai_kiriman(isian))
            except layanan_kegiatan.KegiatanDitolak as exc:
                messages.error(request, str(exc))
                return _ke_tahap(program, 7)
            messages.success(request, 'TOR disimpan.')
            return redirect(url)
        _pesan_form(request, form)
        # Isian yang ditolak tidak disalin ke rekaman yang ditampilkan.
        rekaman = TorKegiatan.objects.filter(kegiatan=kegiatan).first()
    return render(request, 'akreditasi/proker/tor_form.html', {
        'program': program,
        'kegiatan': kegiatan,
        'jadwal': _nama_bulan_jadwal(kegiatan.jadwal_bulan),
        'biaya': layanan_kegiatan.biaya_tor(kegiatan),
        'form': form,
        'isian': [(form.fields[n].label, getattr(rekaman, n, '')) for n in form.Meta.fields],
        'bisa_tulis': akses.bisa_sunting(request.user, program.unit, program.status),
        'bukti_daftar': list(layanan_bukti.dengan_ep(rekaman.bukti.all())) if rekaman else [],
        **_konteks_bukti_ep(request.user, program, KatalogEP()),
        'url_tor': url,
        'url_layar': url if request.method == 'POST' else None,
        'url_tahap': _url_layar(program, tahap=7),
        'jenis_bukti_pilihan': BuktiProker.JENIS_CHOICES,
        'sumber_data_pilihan': SUMBER_DATA_CHOICES,
        'batas_dokumen': unggah_langsung.BATAS_DOKUMEN,
        'maks_berkas': MAKS_BERKAS_UNGGAH,
    })


@login_required
@require_POST
def tor_unggah(request, pk, kid):
    program = _program_atau_403(request, pk, tulis=True)
    kegiatan = _kegiatan_program(program, kid)
    return _simpan_bukti(
        request, program, 'tor', kegiatan,
        reverse('akreditasi:proker_tor', args=[program.pk, kegiatan.pk]))


# ----------------------------------------------- Tahap 8: pelaksanaan kegiatan dan rapat monev

#: Jenis bukti yang ditawarkan pada pelaksanaan dan rapat.
JENIS_BUKTI_PELAKSANAAN = [
    (k, n) for k, n in BuktiProker.JENIS_CHOICES
    if k in (*layanan_pelaksanaan.UANG, 'LAPORAN', 'LAINNYA')]


def _rupiah_isian(nilai):
    """Angka tersimpan dalam format yang diterima kembali oleh isian (titik ribuan)."""
    if nilai is None:
        return ''
    teks = f'{nilai:,.2f}'.replace(',', ' ').replace('.', ',').replace(' ', '.')
    return teks.removesuffix(',00')


def _isian_uang(bukti):
    ada = {b.jenis for b in bukti}
    return [(sebutan, jenis in ada) for jenis, sebutan in layanan_pelaksanaan.UANG.items()]


def _jenis_bawaan(bukti):
    """Jenis UANG pertama yang belum ada, agar unggahan berurutan tanpa memilih ulang."""
    ada = {b.jenis for b in bukti}
    return next((j for j in layanan_pelaksanaan.UANG if j not in ada), 'LAINNYA')


def _url_sel(program, kegiatan_id, bulan):
    """Alamat satu sel matriks Tahap 8 beserta rinciannya."""
    return f'{_url_layar(program, tahap=8, kegiatan=kegiatan_id, bulan=bulan)}#catat'


PESAN_PENCATATAN_BERHENTI = (
    'Pencatatan berhenti selama program dibuka untuk revisi atau belum disetujui. Catat lagi '
    'setelah program disetujui; catatan yang sudah ada tetap tampil.')


def _tolak_bila_berhenti(request, program, tujuan):
    """Kiriman saat program sedang tidak bisa dicatat dijelaskan (F6-R30).

    None bila boleh diteruskan. Tanpa hak catat tetap 403. Kiriman skrip (``tujuan`` None atau
    XHR) mendapat 403 berisi penjelasan; formulir biasa dialihkan ke ``tujuan``.
    """
    akses.wajib(akses.bisa_catat(request.user, program.unit))
    if program.status in layanan_pelaksanaan.STATUS_BISA_DICATAT:
        return None
    if tujuan is None or _dari_skrip(request):
        return JsonResponse({'error': PESAN_PENCATATAN_BERHENTI}, status=403)
    messages.error(request, PESAN_PENCATATAN_BERHENTI)
    return redirect(tujuan)


def _rincian_sel(program, kegiatan, bulan, p, boleh, hari_ini, form_catat):
    """Isi sel terpilih: catatan, bukti, dan formulirnya."""
    dimulai = (program.tahun, bulan) <= (hari_ini.year, hari_ini.month)
    rinci = {'kegiatan': kegiatan, 'bulan': bulan, 'nama': BULAN_NAMA[bulan - 1], 'p': p,
             'dimulai': dimulai,
             'lewat_tenggat': p is None and layanan_pelaksanaan.terlambat(
                 program.tahun, bulan, hari_ini)}
    if p is not None:
        bukti = list(p.bukti.all())
        rinci.update({
            'bukti': bukti, 'uang': _isian_uang(bukti), 'jenis_bawaan': _jenis_bawaan(bukti),
            'terlambat': layanan_pelaksanaan.pelaksanaan_terlambat(p)})
    if boleh and form_catat is not None:
        rinci['form'] = form_catat  # isian yang ditolak tetap ada walau bulannya belum mulai
    elif boleh and dimulai:
        awal = {'status': 'DILAKUKAN'} if p is None else {
            'status': p.status, 'tanggal': p.tanggal, 'alasan': p.alasan,
            'realisasi_biaya': _rupiah_isian(p.realisasi_biaya), 'catatan': p.catatan}
        awal['sidik'] = sidik_isi(p, layanan_pelaksanaan.KOLOM_PELAKSANAAN)
        rinci['form'] = PelaksanaanForm(initial=awal, auto_id=f'p{kegiatan.pk}_{bulan}_%s')
    return rinci


def _konteks_rapat(program, boleh, hari_ini, form_rapat, rapat_untuk):
    """Dua jenis rapat beserta yang sudah dicatat dan formulirnya."""
    semua = list(program.rapat_monev.filter(tahun=program.tahun).prefetch_related(
        Prefetch('bukti', queryset=layanan_bukti.dengan_ep(BuktiProker.objects.all()))))
    bagian = []
    for jenis, judul, ajakan, nama_periode, periode in (
            ('BULANAN', 'Rapat bulanan', 'Catat rapat bulanan', lambda n: BULAN_NAMA[n - 1],
             range(1, 13)),
            ('RTM_TRIWULAN', 'RTM triwulanan', 'Catat RTM triwulanan', lambda n: f'Triwulan {n}',
             range(1, 5))):
        lebar = 1 if jenis == 'BULANAN' else 3
        dimulai = [n for n in periode
                   if (program.tahun, (n - 1) * lebar + 1) <= (hari_ini.year, hari_ini.month)]
        catatan = []
        for r in semua:
            if r.jenis != jenis:
                continue
            nomor = r.bulan if jenis == 'BULANAN' else r.triwulan
            bukti = list(r.bukti.all())
            item = {'rapat': r, 'periode': nomor, 'nama': nama_periode(nomor), 'bukti': bukti,
                    'uang': _isian_uang(bukti), 'jenis_bawaan': _jenis_bawaan(bukti)}
            if boleh:
                pilihan = [(nomor, item['nama'])]
                if form_rapat is not None and rapat_untuk == (jenis, str(r.pk)):
                    form_rapat.fields['periode'].widget.choices = pilihan
                    item['form'], item['terbuka'] = form_rapat, True
                else:
                    item['form'] = RapatForm(
                        pilihan=pilihan, auto_id=f'rp{r.pk}_%s', initial={
                            'periode': nomor, 'tanggal': r.tanggal, 'ringkasan': r.ringkasan,
                            'keputusan': r.keputusan,
                            'sidik': sidik_isi(r, layanan_pelaksanaan.KOLOM_RAPAT)})
            catatan.append(item)
        isi = {'jenis': jenis, 'judul': judul, 'ajakan': ajakan, 'daftar': catatan}
        if boleh:
            sudah = {c['periode'] for c in catatan}
            # Periode yang sudah dicatat dikoreksi lewat barisnya, agar tidak tertimpa kosong.
            pilihan = [(n, nama_periode(n)) for n in dimulai if n not in sudah]
            if form_rapat is not None and rapat_untuk == (jenis, ''):
                # Periode kiriman tetap ada di daftar walau belum boleh, agar isiannya bertahan.
                kiriman = _int_atau_none(form_rapat['periode'].value())
                if kiriman in periode and kiriman not in dict(pilihan):
                    pilihan.append((kiriman, nama_periode(kiriman)))
                form_rapat.fields['periode'].widget.choices = pilihan
                isi['form'], isi['terbuka'] = form_rapat, True
            elif pilihan:
                isi['form'] = RapatForm(
                    pilihan=pilihan, auto_id=f'{jenis.lower()}_%s',
                    initial={'periode': pilihan[-1][0]})
        bagian.append(isi)
    return bagian


def _konteks_tahap_8(program, user, dipilih=(None, None), form_catat=None, catat_untuk=None,
                     form_rapat=None, rapat_untuk=None):
    """Matriks kegiatan x bulan, rincian SATU sel, dan rapat; jumlah kueri tetap.

    Hanya sel terpilih yang membawa formulir dan bukti, agar respons tetap kecil (batas 4,5 MB).
    ``dipilih`` yang tidak sah atau milik program lain kembali ke bulan terlewat paling awal.
    """
    boleh = layanan_pelaksanaan.boleh_catat(user, program)
    hari_ini = timezone.localdate()
    dipilih = catat_untuk or dipilih
    baris, bisa_dibuka, terlewat = [], {}, []
    for k in program.kegiatan.prefetch_related(Prefetch(
            'pelaksanaan', queryset=PelaksanaanKegiatan.objects.prefetch_related(Prefetch(
                'bukti', queryset=layanan_bukti.dengan_ep(BuktiProker.objects.all()))))):
        per_bulan = {p.bulan: p for p in k.pelaksanaan.all()}
        jadwal = k.jadwal_bulan if isinstance(k.jadwal_bulan, list) else []
        sel = []
        for bulan in range(1, 13):
            p, terjadwal = per_bulan.get(bulan), bulan in jadwal
            dimulai = (program.tahun, bulan) <= (hari_ini.year, hari_ini.month)
            teks, uang = layanan_pelaksanaan.teks_sel(p, terjadwal, dimulai)
            if p is not None or terjadwal:
                bisa_dibuka[(k.pk, bulan)] = (k, p)
            if terjadwal and dimulai and p is None:
                terlewat.append((bulan, k.urutan, k.pk))
            sel.append({'bulan': bulan, 'teks': teks, 'uang': uang,
                        'tautan': p is not None or (terjadwal and dimulai)})
        baris.append({'kegiatan': k, 'sel': sel})

    if dipilih not in bisa_dibuka:
        dipilih, form_catat = None, None
        if terlewat:
            bulan, _, kid = min(terlewat)
            dipilih = (kid, bulan)
    rinci = None
    if dipilih:
        for b in baris:
            if b['kegiatan'].pk == dipilih[0]:
                b['sel'][dipilih[1] - 1]['terpilih'] = True
        kegiatan, p = bisa_dibuka[dipilih]
        rinci = _rincian_sel(program, kegiatan, dipilih[1], p, boleh, hari_ini, form_catat)
    return {
        'matriks_pelaksanaan': baris,
        'bulan_pendek': BULAN_PENDEK,
        'rinci': rinci,
        'boleh_catat': boleh,
        'bisa_dicatat_status': program.status in layanan_pelaksanaan.STATUS_BISA_DICATAT,
        'perlu_rapat': layanan_pelaksanaan.perlu_rapat_bulanan(program, hari_ini),
        'bagian_rapat': _konteks_rapat(program, boleh, hari_ini, form_rapat, rapat_untuk),
        'jenis_bukti_pelaksanaan': JENIS_BUKTI_PELAKSANAAN,
        'hapus_catatan': layanan_bukti.boleh_hapus_catatan(user, program),
    }


def _tolak_pelaksanaan(request, program, tahap, **isian):
    """Tampilkan lagi layar tahap (200) agar isian yang ditolak tidak hilang."""
    return _render_layar(
        request, program, tahap, url_layar=_url_layar(program, tahap=tahap), **isian)


def _galat_ke_form(form, exc):
    galat = getattr(exc, 'error_dict', None) or {None: exc.error_list}
    for kolom, daftar in galat.items():
        form.add_error(kolom if kolom in form.fields else None,
                       [pesan for e in daftar for pesan in e.messages])


@login_required
@require_POST
def pelaksanaan_catat(request, pk):
    program = _program_atau_403(request, pk)
    isian = _tanpa_nul(request.POST)
    kid = _int_atau_none(isian.get('kegiatan'))
    if kid is None:
        raise Http404
    kegiatan = _kegiatan_program(program, kid)
    bulan = _int_atau_none(isian.get('bulan'))
    tolak = _tolak_bila_berhenti(request, program, _url_sel(program, kegiatan.pk, bulan))
    if tolak:
        return tolak
    form = PelaksanaanForm(isian, auto_id=f'p{kegiatan.pk}_{bulan}_%s')
    if form.is_valid():
        try:
            layanan_pelaksanaan.catat_pelaksanaan(
                kegiatan, bulan, user=request.user, **form.cleaned_data)
        except ValidationError as exc:
            _galat_ke_form(form, exc)
        except IsiDiubah as exc:
            messages.error(request, str(exc))  # sekali saja, tidak juga di formulir
        except layanan_pelaksanaan.PencatatanDitolak as exc:
            messages.error(request, str(exc))
            return _ke_tahap(program, 8)
        else:
            messages.success(request, 'Pelaksanaan kegiatan disimpan.')
            return redirect(_url_sel(program, kegiatan.pk, bulan))
    _pesan_form(request, form)
    return _render_layar(
        request, program, 8,
        url_layar=_url_layar(program, tahap=8, kegiatan=kegiatan.pk, bulan=bulan),
        form_catat=form, catat_untuk=(kegiatan.pk, bulan))


@login_required
@require_POST
def pelaksanaan_bukti(request, pk, plid):
    """Rute formulir biasa bukti pelaksanaan; unggah langsung memakai tiket."""
    program = _program_atau_403(request, pk)
    akses.wajib(akses.bisa_catat(request.user, program.unit))
    obj = get_object_or_404(PelaksanaanKegiatan, pk=plid, kegiatan__program=program)
    url = _url_sel(program, obj.kegiatan_id, obj.bulan)
    tolak = _tolak_bila_berhenti(request, program, url)
    if tolak:
        return tolak
    akses.wajib(layanan_pelaksanaan.boleh_catat(request.user, program))
    return _simpan_bukti(request, program, 'pelaksanaan', obj, url)


@login_required
@require_GET
@never_cache
def pelaksanaan_pdf(request, plid):
    """Laporan kegiatan satu pelaksanaan; cukup hak baca."""
    obj = get_object_or_404(
        PelaksanaanKegiatan.objects.select_related('kegiatan__program__unit'), pk=plid)
    program = obj.kegiatan.program
    akses.wajib(akses.bisa_baca(request.user, program.unit))
    respons = HttpResponse(laporan_kegiatan_pdf(obj), content_type='application/pdf')
    nomor = re.sub(r'[^A-Za-z0-9._-]+', '-', program.nomor)
    nama = f'Laporan-Kegiatan-{nomor}-keg{obj.kegiatan.urutan}-bulan{obj.bulan:02d}.pdf'
    respons['Content-Disposition'] = f'inline; filename="{nama}"'
    return respons


@login_required
@require_POST
def rapat_catat(request, pk):
    program = _program_atau_403(request, pk)
    tolak = _tolak_bila_berhenti(request, program, f'{_url_layar(program, tahap=8)}#rapat')
    if tolak:
        return tolak
    isian = _tanpa_nul(request.POST)
    jenis = isian.get('jenis', '')
    if jenis not in dict(RapatMonev.JENIS_CHOICES):
        messages.error(request, 'Jenis rapat tidak dikenal.')
        return _ke_tahap(program, 8)
    asal = isian.get('asal', '')  # pk rapat yang dikoreksi; kosong untuk formulir rapat baru
    pilihan = [(n, BULAN_NAMA[n - 1] if jenis == 'BULANAN' else f'Triwulan {n}')
               for n in range(1, 13 if jenis == 'BULANAN' else 5)]
    form = RapatForm(isian, pilihan=pilihan, auto_id=f'rp{_int_atau_none(asal) or jenis}_%s')
    if form.is_valid():
        data = form.cleaned_data
        try:
            layanan_pelaksanaan.catat_rapat(
                program, jenis, program.tahun, data['periode'], data['tanggal'],
                data['ringkasan'], data['keputusan'], request.user, sidik=data['sidik'])
        except ValidationError as exc:
            _galat_ke_form(form, exc)
        except IsiDiubah as exc:
            messages.error(request, str(exc))  # sekali saja, tidak juga di formulir
        except layanan_pelaksanaan.PencatatanDitolak as exc:
            messages.error(request, str(exc))
            return _ke_tahap(program, 8)
        else:
            messages.success(request, 'Rapat disimpan.')
            return redirect(f'{_url_layar(program, tahap=8)}#rapat')
    _pesan_form(request, form)
    return _tolak_pelaksanaan(request, program, 8, form_rapat=form, rapat_untuk=(jenis, asal))


# ------------------------------------------- Tahap 9: lampu capaian, RTL, dan roll-up

#: (kunci, judul kolom, periode, nomor, bulan pertama, bulan terakhir)
KOLOM_LAMPU = (
    *((f'B{n}', BULAN_PENDEK[n - 1], 'bulanan', n, n, n) for n in range(1, 13)),
    *((f'TW{n}', f'TW{n}', 'triwulan', n, 3 * n - 2, 3 * n) for n in range(1, 5)),
    *((f'S{n}', f'Semester {n}', 'semester', n, 6 * n - 5, 6 * n) for n in (1, 2)),
    ('TAHUN', 'Tahun', 'tahunan', None, 1, 12),
)


def _tabel_lampu(program, indikator, hari_ini):
    if not indikator:
        return []
    data = layanan_evaluasi.DataEvaluasi(indikator, (program.tahun,))
    baris = []
    for i in indikator:
        sel = []
        for kunci, _, periode, nomor, awal, akhir in KOLOM_LAMPU:
            hasil = layanan_evaluasi.evaluasi_periode(
                i, program.tahun, periode, nomor, data=data)
            sel.append({'kunci': f'{i.pk}-{kunci}',
                        **layanan_evaluasi.sel_lampu(hasil, program.tahun, awal, akhir, hari_ini)})
        baris.append({'indikator': i, 'target': hasil['target'], 'sel': sel})
    return baris


def _konteks_tahap_9(program, user, rtl_dibuka=None, form_rtl=None, rtl_untuk=None,
                     form_manual=None):
    """Lampu, kewajiban dan isian RTL, serta roll-up; jumlah kueri tetap. Tidak menulis apa pun."""
    bisa = akses.bisa_catat(user, program.unit)
    hari_ini = timezone.localdate()
    indikator = layanan_evaluasi.indikator_dinilai(program)

    # Hanya satu RTL dibuka lengkap dengan formulirnya, agar ukuran respons tidak tumbuh.
    dipilih = rtl_untuk if form_rtl is not None else rtl_dibuka
    daftar_rtl = []
    for r in program.rtl.select_related('indikator', 'insiden__unit').order_by(
            'tahun', 'bulan', 'pk'):
        akar = r.akar_masalah if isinstance(r.akar_masalah, list) else []
        item = {'rtl': r, 'akar': akar, 'terbuka': r.pk == dipilih,
                'bulan': BULAN_NAMA[r.bulan - 1] if r.bulan else '',
                'insiden': layanan_insiden.sebutan_insiden(r.insiden) if r.insiden else ''}
        if bisa and item['terbuka']:
            if form_rtl is not None:
                item['form'] = form_rtl
            else:
                awal = {'rtl_capa': r.rtl_capa, 'waktu_selesai': r.waktu_selesai, 'pj': r.pj,
                        'status': r.status,
                        'sidik': sidik_isi(r, layanan_rtl.KOLOM_ISIAN),
                        **{f'akar{n}': a for n, a in enumerate(akar[:5], 1)}}
                item['form'] = RtlForm(initial=awal, auto_id=f'r{r.pk}_%s')
        daftar_rtl.append(item)

    wajib = layanan_evaluasi.daftar_wajib_rtl(program)
    for w in wajib:
        w['status_teks'] = layanan_evaluasi.STATUS_WAJIB_RTL[w['status']]
        w['nama_bulan'] = BULAN_NAMA[w['bulan'] - 1]

    rollup = layanan_evaluasi.rollup_lampu(program)
    konteks = {
        'bisa_rtl': bisa,
        'kolom_lampu': [judul for _, judul, *_ in KOLOM_LAMPU],
        'tabel_lampu': _tabel_lampu(program, indikator, hari_ini),
        'wajib_rtl': wajib,
        'daftar_rtl': daftar_rtl,
        # Hanya program yang punya program turunan.
        'rollup': rollup if any(rollup.values()) else None,
        'perlu_rapat': layanan_pelaksanaan.perlu_rapat_bulanan(program, hari_ini),
    }
    if bisa:
        konteks['form_manual'] = form_manual or RtlManualForm(
            indikator=indikator, auto_id='manual_%s')
    return konteks


def _ke_rtl(program, rtl):
    return redirect(f'{_url_layar(program, tahap=9, rtl=rtl.pk)}#rtl-{rtl.pk}')


@login_required
@require_GET
def monev(request, pk):
    """Alamat layar monev: Tahap 9 layar program."""
    return _ke_tahap(_program_atau_403(request, pk), 9)


@login_required
@require_POST
def rtl_buat(request, pk):
    program = _program_atau_403(request, pk)
    akses.wajib(akses.bisa_catat(request.user, program.unit))
    isian = _tanpa_nul(request.POST)
    pemicu = isian.get('pemicu', '')

    def milik_program(nama, cari):
        """Objek pemicu dari id kiriman; None bila kosong, 404 bila bukan milik program."""
        if not isian.get(nama):
            return None
        pk_objek = _int_atau_none(isian[nama])
        objek = None if pk_objek is None else cari(pk_objek)
        if objek is None:
            raise Http404
        return objek

    indikator = milik_program('indikator', lambda i: IndikatorMutu.objects.filter(
        pk=i, program_indikator__program=program).first())
    try:
        if pemicu == 'MANUAL':
            form = RtlManualForm(
                isian, indikator=layanan_evaluasi.indikator_dinilai(program), auto_id='manual_%s')
            if not form.is_valid():
                _pesan_form(request, form)
                return _tolak_pelaksanaan(request, program, 9, form_manual=form)
            rtl, dibuat = layanan_rtl.buat_rtl_manual(
                program, form.cleaned_data, request.user,
                indikator=form.cleaned_data['indikator'], bulan=form.cleaned_data['bulan'])
        else:
            insiden = milik_program('insiden', lambda i: InsidenKeselamatan.objects.filter(
                pk=i, unit_id__in=cakupan_ids(program.unit)).first())
            rtl, dibuat = layanan_evaluasi.buat_rtl(
                program, pemicu, indikator=indikator, insiden=insiden,
                tahun=_int_atau_none(isian.get('tahun')),
                bulan=_int_atau_none(isian.get('bulan')), user=request.user)
    except layanan_evaluasi.RtlDitolak as exc:
        messages.error(request, str(exc))
        return _ke_tahap(program, 9)
    if pemicu == 'MANUAL' and dibuat:
        messages.success(request, 'RTL disimpan.')
    elif dibuat:
        messages.success(request, 'RTL dibuat; isi akar masalah dan rencana tindak lanjutnya.')
    else:
        messages.info(request, 'RTL ini sudah ada.')
    return _ke_rtl(program, rtl)


@login_required
@require_POST
def rtl_ubah(request, pk, rid):
    program = _program_atau_403(request, pk)
    akses.wajib(akses.bisa_catat(request.user, program.unit))
    rtl = get_object_or_404(RencanaTindakLanjut, pk=rid, program=program)
    form = RtlForm(_tanpa_nul(request.POST), auto_id=f'r{rtl.pk}_%s')
    if form.is_valid():
        try:
            layanan_rtl.ubah_rtl(
                program, rtl.pk, form.cleaned_data, request.user,
                sidik=form.cleaned_data['sidik'])
        except IsiDiubah as exc:
            messages.error(request, str(exc))  # sekali saja, tidak juga di formulir
        except layanan_evaluasi.RtlDitolak as exc:
            messages.error(request, str(exc))
            return _ke_tahap(program, 9)
        else:
            messages.success(request, 'RTL disimpan.')
            return _ke_rtl(program, rtl)
    _pesan_form(request, form)
    return _render_layar(
        request, program, 9, url_layar=_url_layar(program, tahap=9, rtl=rtl.pk),
        form_rtl=form, rtl_untuk=rtl.pk)
