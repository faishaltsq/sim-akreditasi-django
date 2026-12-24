"""Statistik Tahap 3: run chart, p-chart, histogram, Pareto, dan data komparasi.

Fungsi grafik murni tanpa kueri; bulan tanpa angka atau yang dikunci validasi dikirim pemanggil
sebagai None. Nilai Decimal diterima. Semua hasil siap dijadikan JSON (tanpa NaN atau infinity).
Lingkup baca diputuskan pemanggil.
"""
import math
from bisect import bisect_right
from collections import Counter
from fractions import Fraction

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


def _median(ada):
    """Median yang tidak meluap untuk angka sangat besar."""
    urut = sorted(ada)
    n = len(urut)
    return urut[n // 2] if n % 2 else urut[n // 2 - 1] / 2 + urut[n // 2] / 2


def _trend(nilai):
    """Indeks anggota trend: aturan run chart Perla, Provost, dan Murray (2011).

    Nilai yang sama dengan titik sebelumnya tidak menambah dan tidak memutus; None memutus.
    Titik kembar di dalam deretan ikut dalam indeks, di ujung deretan tidak.
    """
    hasil = set()
    dataran, deret, naik = None, [], 0  # dataran = [indeks awal, indeks akhir, nilai]

    def tutup():
        if len(deret) >= PANJANG_TREND:
            hasil.update(range(deret[0][1], deret[-1][0] + 1))

    for i, v in enumerate(nilai):
        if v is None:
            tutup()
            dataran, deret, naik = None, [], 0
        elif dataran is not None and v == dataran[2]:
            dataran[1] = i
        else:
            arah = 0 if dataran is None else _tanda(v - dataran[2])
            baru = [i, i, v]
            if arah and arah == naik:
                deret.append(baru)
            else:
                tutup()
                deret = [dataran, baru] if arah else [baru]
            dataran, naik = baru, arah
    tutup()
    return sorted(hasil)


def run_chart(nilai):
    """{'median', 'shift', 'trend'}; shift dan trend berisi indeks bulan."""
    nilai = [_angka(v) for v in nilai]
    ada = [v for v in nilai if v is not None]
    if not ada:
        return {'median': None, 'shift': [], 'trend': []}
    tengah = _median(ada)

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

    return {'median': tengah, 'shift': sorted(shift), 'trend': _trend(nilai)}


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
    # Tepi dihitung eksak dari bentuk desimal angkanya, baru dibulatkan ke float: pembulatan
    # biner tidak menggeser nilai yang tepat di batas, dan rentang sangat besar tidak meluap.
    awal = Fraction(repr(bawah))
    lebar = (Fraction(repr(atas)) - awal) / kelas
    batas = [float(awal + lebar * i) for i in range(kelas + 1)]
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


def _skala(indikator):
    """Indikator dengan skala sama dihitung dengan rumus sama; persen selalu dikali 100."""
    if indikator.tipe_pengukuran == 'persen':
        return ('persen', 100)
    return (indikator.tipe_pengukuran, indikator.faktor_pengali or 100)


def data_indikator_komparasi_histogram(indikator_nama, tahun, *, unit_ids=None, acuan=None):
    """{'nilai', 'jumlah_unit', 'jumlah_dikunci', 'jumlah_dikeluarkan'} capaian bulanan senama.

    ``unit_ids`` adalah unit yang boleh dibaca; tanpa itu tidak ada yang dibaca. Hanya satu
    skala (tipe pengukuran dan faktor pengali) yang digabung: skala indikator ``acuan``, atau
    skala dengan indikator terbanyak. ``jumlah_dikeluarkan`` = indikator berskala lain. Bulan
    yang dikunci validasi dan bulan tanpa denominator tidak ikut. ``jumlah_unit`` = unit yang
    angkanya ikut.
    """
    senama = list(IndikatorMutu.objects.filter(
        nama_indikator__iexact=indikator_nama, unit_id__in=unit_ids or ()).order_by('pk'))
    skala = Counter(map(_skala, senama))
    pakai = _skala(acuan) if acuan is not None else max(skala, key=skala.get, default=None)
    indikator = [i for i in senama if _skala(i) == pakai]
    peta = peta_catatan(indikator, tahun)
    kunci = matriks_validasi(indikator, tahun, peta)
    nilai, unit, dikunci = [], set(), 0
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
                unit.add(i.unit_id)
    return {'nilai': nilai, 'jumlah_unit': len(unit), 'jumlah_dikunci': dikunci,
            'jumlah_dikeluarkan': len(senama) - len(indikator)}


def disparitas_shift(unit, tahun):
    """Isian pasien per shift unit (teks bebas Tahap 1); tidak membuat baris."""
    data = ambil_data_unit(unit, tahun)
    isi = str((data.manual or {}).get('pasien_per_shift') or '').strip() if data else ''
    if not isi:
        return {'tersedia': False, 'pesan': PESAN_SHIFT_KOSONG}
    return {'tersedia': True, 'pasien_per_shift': isi}
