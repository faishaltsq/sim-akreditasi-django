"""Tampilan modul Program Kerja Unit: struktur perencanaan dan endpoint cascading."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from akreditasi import proker_akses as akses
from akreditasi.models import AuditLog, UnitKerja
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
