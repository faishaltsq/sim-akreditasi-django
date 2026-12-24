"""Statistik Tahap 3: run chart, p-chart, histogram, Pareto, dan data komparasi.

Fungsi grafik murni tanpa kueri; bulan tanpa angka atau yang dikunci validasi dikirim pemanggil
sebagai None. Nilai Decimal diterima. Semua hasil siap dijadikan JSON (tanpa NaN atau infinity).
Lingkup baca diputuskan pemanggil.
"""
import math
from bisect import bisect_right
from statistics import median

from akreditasi.proker_services.data_unit import ambil_data_unit
from akreditasi.proker_services.validasi import catatan_periode, matriks_validasi, peta_catatan
from akreditasi.risiko_models import IndikatorMutu

PANJANG_SHIFT = 6
PANJANG_TREND = 5
PESAN_BUKAN_PROPORSI = 'p-chart hanya untuk indikator proporsi'
PESAN_SHIFT_KOSONG = 'data shift tidak tersedia'
_TOLERANSI = 1e-9  # titik tepat pada batas tidak boleh terhitung di luar karena pembulatan float


def _angka(nilai):
    """float terhingga, atau None."""
    if nilai is None:
        return None
    nilai = float(nilai)
    return nilai if math.isfinite(nilai) else None


def _tanda(selisih):
    return (selisih > 0) - (selisih < 0)


def run_chart(nilai):
    """{'median', 'shift', 'trend'} menurut aturan IHI; shift dan trend berisi indeks bulan."""
    nilai = [_angka(v) for v in nilai]
    ada = [v for v in nilai if v is not None]
    if not ada:
        return {'median': None, 'shift': [], 'trend': []}
    tengah = median(ada)

    # Shift: titik tepat pada median dilewati; bulan kosong memutus.
    shift, rantai, sisi = set(), [], 0
    for i, v in enumerate(nilai + [None]):
        arah = None if v is None else _tanda(v - tengah)
        if arah == 0:
            continue
        if arah != sisi:
            if len(rantai) >= PANJANG_SHIFT:
                shift.update(rantai)
            rantai, sisi = [], arah
        if arah:
            rantai.append(i)

    # Trend: nilai sama dan bulan kosong memutus; titik balik dipakai dua deret.
    trend, rantai, naik = set(), [], 0
    for i, v in enumerate(nilai + [None]):
        sebelum = nilai[i - 1] if i else None
        arah = 0 if v is None or sebelum is None else _tanda(v - sebelum)
        if arah and arah == naik:
            rantai.append(i)
            continue
        if len(rantai) >= PANJANG_TREND:
            trend.update(rantai)
        rantai, naik = ([i - 1, i] if arah else []), arah
    return {'median': tengah, 'shift': sorted(shift), 'trend': sorted(trend)}


def p_chart(n, d):
    """{'pbar', 'p', 'ucl', 'lcl', 'di_luar', 'pesan'} sebagai proporsi 0 sampai 1.

    Bulan tanpa numerator atau dengan denominator kosong atau 0 bernilai None dan tidak ikut
    dijumlah. Bila ada bulan yang bukan proporsi (N < 0 atau N > D), tidak ada angka yang
    dihitung dan ``pesan`` terisi.
    """
    pasangan = []
    for num, den in zip(n, d, strict=True):
        num, den = _angka(num), _angka(den)
        pasangan.append(None if num is None or den is None or den <= 0 else (num, den))
    ada = [x for x in pasangan if x is not None]
    pesan = PESAN_BUKAN_PROPORSI if any(not 0 <= num <= den for num, den in ada) else None
    if pesan or not ada:
        pasangan, pbar = [None] * len(pasangan), None
    else:
        pbar = sum(num for num, _ in ada) / sum(den for _, den in ada)

    p, ucl, lcl, di_luar = [], [], [], []
    for i, isi in enumerate(pasangan):
        if isi is None:
            titik = atas = bawah = None
        else:
            num, den = isi
            titik = num / den
            lebar = 3 * math.sqrt(pbar * (1 - pbar) / den)
            atas, bawah = min(1.0, pbar + lebar), max(0.0, pbar - lebar)
            if titik > atas + _TOLERANSI or titik < bawah - _TOLERANSI:
                di_luar.append(i)
        p.append(titik)
        ucl.append(atas)
        lcl.append(bawah)
    return {'pbar': pbar, 'p': p, 'ucl': ucl, 'lcl': lcl, 'di_luar': di_luar, 'pesan': pesan}


def histogram(nilai, kelas=10):
    """{'batas', 'jumlah'}: rentang min-max dibagi sama lebar; ``batas`` berisi tepi kelas.

    Tiap kelas memuat tepi bawahnya; nilai maksimum masuk kelas terakhir.
    """
    ada = [v for v in map(_angka, nilai) if v is not None]
    if not ada:
        return {'batas': [], 'jumlah': []}
    bawah, atas = min(ada), max(ada)
    if bawah == atas:
        return {'batas': [bawah, atas], 'jumlah': [len(ada)]}
    batas = [bawah + (atas - bawah) * i / kelas for i in range(kelas)] + [atas]
    jumlah = [0] * kelas
    for v in ada:
        jumlah[min(bisect_right(batas, v), kelas) - 1] += 1
    return {'batas': batas, 'jumlah': jumlah}


def pareto(pasangan):
    """[{label, jumlah, kumulatif_persen}] urut jumlah turun (seri: label); total 0 = []."""
    urut = sorted(((str(label), int(n)) for label, n in pasangan), key=lambda x: (-x[1], x[0]))
    total = sum(n for _, n in urut)
    if not total:
        return []
    hasil, berjalan = [], 0
    for label, n in urut:
        berjalan += n
        hasil.append({'label': label, 'jumlah': n, 'kumulatif_persen': berjalan * 100 / total})
    return hasil


def data_indikator_komparasi_histogram(indikator_nama, tahun, *, unit_ids=None):
    """{'nilai', 'jumlah_dikunci'}: capaian bulanan indikator bernama sama pada ``unit_ids``.

    ``unit_ids`` adalah unit yang boleh dibaca; tanpa itu tidak ada yang dibaca. Bulan yang
    dikunci validasi dan bulan tanpa denominator tidak ikut.
    """
    indikator = list(IndikatorMutu.objects.filter(
        nama_indikator__iexact=indikator_nama, unit_id__in=unit_ids or ()).order_by('pk'))
    peta = peta_catatan(indikator, tahun)
    kunci = matriks_validasi(indikator, tahun, peta)
    nilai, dikunci = [], 0
    for i in indikator:
        for bulan in range(1, 13):
            if kunci[(i.pk, bulan)] == 'PERLU_KOREKSI':
                dikunci += 1
                continue
            catatan = catatan_periode(peta, i.pk, tahun, bulan)
            if catatan is None:
                continue
            capaian = i.capaian_dari(catatan.nilai_numerator, catatan.nilai_denominator)
            if capaian is not None:
                nilai.append(capaian)
    return {'nilai': nilai, 'jumlah_dikunci': dikunci}


def disparitas_shift(unit, tahun):
    """Isian pasien per shift unit (teks bebas Tahap 1); tidak membuat baris."""
    data = ambil_data_unit(unit, tahun)
    isi = str((data.manual or {}).get('pasien_per_shift') or '').strip() if data else ''
    if not isi:
        return {'tersedia': False, 'pesan': PESAN_SHIFT_KOSONG}
    return {'tersedia': True, 'pasien_per_shift': isi}
