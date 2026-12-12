"""Pemilihan nilai rujukan laboratorium dan bendera H/L."""
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.utils import timezone

from .nilai_kritis import _desimal


def pilih_rujukan(item, parameter, pasien, pada: date):
    """Pilih baris rujukan resmi yang cocok; ``None`` bila tidak ada.

    Urutan menang: jenis kelamin spesifik atas SEMUA, rentang usia lebih sempit,
    lalu ``disahkan_at`` terbaru. Tanpa tanggal lahir hanya baris tanpa batas usia
    (``usia_min_hari == 0`` dan ``usia_maks_hari`` kosong) yang dipakai.
    """
    baris = item.nilai_rujukan.filter(
        parameter__iexact=parameter, disahkan_at__isnull=False, disahkan_oleh__isnull=False)
    if pasien.tanggal_lahir is None:
        calon = [r for r in baris if r.usia_min_hari == 0 and r.usia_maks_hari is None]
    else:
        usia = (pada - pasien.tanggal_lahir).days
        calon = [r for r in baris
                 if r.usia_min_hari <= usia and (r.usia_maks_hari is None or usia <= r.usia_maks_hari)]
    calon = [r for r in calon if r.jenis_kelamin in ('SEMUA', pasien.jenis_kelamin)]
    if not calon:
        return None
    # key terkecil menang: spesifik (0) < SEMUA (1); rentang sempit; disahkan terbaru.
    lebar_maks = float('inf')
    return min(calon, key=lambda r: (
        1 if r.jenis_kelamin == 'SEMUA' else 0,
        lebar_maks if r.usia_maks_hari is None else r.usia_maks_hari - r.usia_min_hari,
        -r.disahkan_at.timestamp(),
    ))


def bendera(nilai: Decimal, rujukan):
    """``'L'``, ``'H'``, atau ``None``. Sama dengan batas berarti tanpa bendera.

    Baris yang belum resmi (belum disahkan) tidak pernah memberi bendera.
    """
    if rujukan is None or not rujukan.resmi:
        return None
    if rujukan.batas_bawah is not None and nilai < rujukan.batas_bawah:
        return 'L'
    if rujukan.batas_atas is not None and nilai > rujukan.batas_atas:
        return 'H'
    return None


def boleh_mengesahkan(user) -> bool:
    """Superuser, atau KEPALA_UNIT yang rantai unit kerjanya memuat kode berisi ``LAB``."""
    if not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, 'profile', None)
    if profile is None or profile.role != 'KEPALA_UNIT':
        return False
    unit = profile.unit_kerja
    while unit:
        if unit.code and 'LAB' in unit.code.upper():
            return True
        unit = unit.parent
    return False


def sahkan(rujukan, user):
    """Sahkan satu baris rujukan. ``PermissionDenied`` bila bukan peran berwenang."""
    if not boleh_mengesahkan(user):
        raise PermissionDenied('Hanya kepala unit laboratorium yang dapat mengesahkan nilai rujukan.')
    if rujukan.resmi:
        return rujukan
    rujukan.disahkan_oleh = user
    rujukan.disahkan_at = timezone.now()
    rujukan.save()
    return rujukan


ARAH_PANAH = {'NAIK': '\u2191', 'TURUN': '\u2193', 'TETAP': '\u2192'}
RUJUKAN_BELUM_ADA = 'Nilai rujukan belum ditetapkan lab'


def _baca(nilai):
    """Decimal dari nilai tersimpan, atau ``None`` bila tidak terbaca."""
    try:
        return _desimal(nilai)[0]
    except ValueError:
        return None


def tren(pasien, item_kode: str, parameter: str, sampai, n: int = 5) -> dict:
    """Hingga ``n`` hasil SELESAI terbaru (s.d. ``sampai``) satu pasien untuk satu parameter.

    ``titik`` urut dari terlama ke terbaru; ``arah`` dari dua titik terakhir,
    ``None`` bila titik kurang dari dua.
    """
    from pasien.models import OrderPenunjang
    kode = str(parameter or '').strip().upper()
    order = (OrderPenunjang.objects
             .filter(kunjungan__pasien=pasien, catalogue_item__kode=item_kode, status='SELESAI',
                     result_recorded_at__isnull=False, result_recorded_at__lte=sampai)
             .order_by('-result_recorded_at', '-pk'))
    titik = []
    for o in order:
        for baris in o.parameter_list or ():
            if str(baris.get('parameter') or '').strip().upper() != kode:
                continue
            angka = _baca(baris.get('nilai'))
            if angka is not None:
                titik.append({'tanggal': o.result_recorded_at, 'nilai': angka})
                break
        if len(titik) >= n:
            break
    titik.reverse()
    arah = None
    if len(titik) >= 2:
        a, b = titik[-2]['nilai'], titik[-1]['nilai']
        arah = 'NAIK' if b > a else 'TURUN' if b < a else 'TETAP'
    return {'titik': titik, 'arah': arah}


def _batas_teks(angka):
    teks = format(angka.normalize(), 'f')
    return teks if '.' in teks else teks + '.0'


def rujukan_teks(rujukan, satuan=''):
    if rujukan is None:
        return RUJUKAN_BELUM_ADA
    bawah, atas = rujukan.batas_bawah, rujukan.batas_atas
    if bawah is not None and atas is not None:
        rentang = f'{_batas_teks(bawah)} sampai {_batas_teks(atas)}'
    elif bawah is not None:
        rentang = f'minimal {_batas_teks(bawah)}'
    else:
        rentang = f'maksimal {_batas_teks(atas)}'
    return f'{rentang} {rujukan.satuan or satuan}'.rstrip()


def tren_teks(hasil_tren):
    """Teks tren untuk tampilan, mis. ``11, 12, 9 \u2193``; kosong bila belum ada titik."""
    if not hasil_tren['titik']:
        return ''
    nilai = ', '.join(format(t['nilai'].normalize(), 'f') for t in hasil_tren['titik'])
    panah = ARAH_PANAH.get(hasil_tren['arah'])
    return f'{nilai} {panah}' if panah else nilai


def tampilan_hasil(order) -> list:
    """Baris hasil terstruktur satu order beserta rujukan, bendera, dan tren.

    Rujukan hanya diperoleh lewat ``pilih_rujukan`` (baris resmi); tanpa
    rujukan resmi tidak ada bendera.
    """
    pasien = order.kunjungan.pasien
    waktu = order.result_recorded_at or timezone.now()
    hasil = []
    for baris in order.parameter_list or ():
        kode = str(baris.get('parameter') or '').strip().upper()
        nilai = str(baris.get('nilai') or '').strip()
        satuan = str(baris.get('satuan') or '').strip()
        item = order.catalogue_item
        rujukan = pilih_rujukan(item, kode, pasien, timezone.localtime(waktu).date()) if item else None
        angka = _baca(nilai)
        hasil.append({
            'nama': kode,
            'nilai': nilai,
            'satuan': satuan,
            'rujukan_teks': rujukan_teks(rujukan, satuan),
            'bendera': bendera(angka, rujukan) if angka is not None else None,
            'tren': tren(pasien, item.kode, kode, waktu) if item else {'titik': [], 'arah': None},
        })
    return hasil
