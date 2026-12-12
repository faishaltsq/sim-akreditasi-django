"""Pemilihan nilai rujukan laboratorium dan bendera H/L."""
from datetime import date
from decimal import Decimal


def pilih_rujukan(item, parameter, pasien, pada: date):
    """Pilih baris rujukan resmi yang cocok; ``None`` bila tidak ada.

    Urutan menang: jenis kelamin spesifik atas SEMUA, rentang usia lebih sempit,
    lalu ``disahkan_at`` terbaru. Tanpa tanggal lahir hanya baris tanpa batas usia
    (``usia_min_hari == 0`` dan ``usia_maks_hari`` kosong) yang dipakai.
    """
    baris = item.nilai_rujukan.filter(
        parameter=parameter, disahkan_at__isnull=False, disahkan_oleh__isnull=False)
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
    """``'L'``, ``'H'``, atau ``None``. Sama dengan batas berarti tanpa bendera."""
    if rujukan is None:
        return None
    if rujukan.batas_bawah is not None and nilai < rujukan.batas_bawah:
        return 'L'
    if rujukan.batas_atas is not None and nilai > rujukan.batas_atas:
        return 'H'
    return None
