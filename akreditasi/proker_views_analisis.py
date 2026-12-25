"""Layar Tahap 3 (analisis dan benchmarking) dan Tahap 10 (penilaian kinerja) Program Kerja.

Kedua tahap tampil lewat ``proker_views.program_layar``; di sini konteksnya, rute POST
benchmark, dan API JSON grafik. GET hanya membaca.
"""
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST

from akreditasi import proker_akses as akses
from akreditasi import proker_views as inti
from akreditasi.models import UnitKerja
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import BenchmarkIndikator
from akreditasi.proker_services import benchmark as layanan_benchmark
from akreditasi.proker_services import kinerja as layanan_kinerja
from akreditasi.proker_services import statistik
from akreditasi.proker_services.evaluasi import DataEvaluasi, indikator_dinilai
from akreditasi.proker_services.insiden import JENIS_BAKU
from akreditasi.proker_services.pelaksanaan import STATUS_BISA_DICATAT
from akreditasi.proker_services.perubahan import IsiDiubah, sidik_isi
from akreditasi.proker_services.program import tahun_data
from akreditasi.proker_services.struktur import cakupan_ids, peta_cakupan
from akreditasi.proker_services.validasi import catatan_periode
from akreditasi.risiko_models import InsidenKeselamatan

JENIS_GRAFIK = ('run', 'p', 'hist', 'pareto')
MIN_BULAN_P = 8  # kurang dari ini batas kendali belum layak disimpulkan
NAMA_INSIDEN = {
    'KNC': 'KNC (nyaris cedera)', 'KTD': 'KTD (tidak diharapkan)', 'KTC': 'KTC (tidak cedera)',
    'KPC': 'KPC (potensi cedera)', 'SENTINEL': 'Sentinel',
}
HURUF_PEMBANDING = [f'RS Pembanding {huruf}' for huruf in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ']
NAMA_KATEGORI = {'BURUK': 'Buruk', 'BAIK': 'Baik', 'SANGAT_BAIK': 'Sangat Baik'}
LAMPU_KATEGORI = {'BURUK': 'merah', 'BAIK': 'hijau', 'SANGAT_BAIK': 'biru'}
NAMA_KOMPONEN = {
    'indikator': 'Capaian indikator mutu', 'kegiatan': 'Kegiatan yang terlaksana',
    'insiden': 'Ketepatan penanganan insiden', 'uang': 'Kelengkapan bukti UANG',
}


def _teks_angka(nilai):
    """Angka dua desimal tanpa nol di belakang, berkoma."""
    teks = f'{nilai:.2f}'
    return teks.rstrip('0').rstrip('.').replace('.', ',')


def _satuan(indikator):
    return '%' if indikator.tipe_pengukuran == 'persen' else (indikator.satuan or '')


def _dengan_satuan(nilai, satuan):
    if satuan in ('', '%'):
        return f'{nilai}{satuan}'
    return f'{nilai} {satuan}'


def _daftar_bulan(indeks):
    return ', '.join(inti.BULAN_PENDEK[i] for i in indeks)


def _gabungkan(isi):
    """'a', 'a dan b', atau 'a, b, dan c'."""
    if len(isi) < 3:
        return ' dan '.join(isi)
    return f'{", ".join(isi[:-1])}, dan {isi[-1]}'


def _membaik(indikator, naik):
    return naik != (indikator.arah_target == 'MAX')


def _arah(baik):
    return 'membaik' if baik else 'memburuk'


def _deret_tren(nilai, indeks):
    """[(indeks, naik)] tiap deret searah di dalam indeks tren (lihat ``statistik.run_chart``)."""
    hasil, deret, arah = [], [], 0

    def tutup():
        if arah and len({nilai[i] for i in deret}) >= statistik.PANJANG_TREND:
            hasil.append((deret, arah > 0))

    for i in indeks:
        if not deret or i != deret[-1] + 1:
            tutup()
            deret, arah = [i], 0
            continue
        selisih = nilai[i] - nilai[deret[-1]]
        baru = (selisih > 0) - (selisih < 0)
        if arah and baru and baru != arah:
            tutup()
            deret = [deret[-1], i]
        else:
            deret = deret + [i]
        arah = baru or arah
    tutup()
    return hasil


def _kalimat_pergeseran(indikator, nilai, median, shift):
    kalimat, sisi_ada = [], []
    for sisi, atas in (('di atas', True), ('di bawah', False)):
        isi = [i for i in shift if nilai[i] != median and (nilai[i] > median) == atas]
        if isi:
            baik = _membaik(indikator, atas)
            sisi_ada.append((isi[-1], isi[0], baik))
            kalimat.append(
                f'{_daftar_bulan(isi)}: 6 bulan atau lebih berturut-turut {sisi} median, ada '
                f'pergeseran: bulan-bulan itu lebih {"baik" if baik else "buruk"} daripada nilai '
                'tengahnya.')
    if sisi_ada:
        akhir, awal, baik = max(sisi_ada)
        # "Dibandingkan sebelumnya" hanya bila pergeserannya masih berlangsung dan ada sebelumnya.
        berdata = [i for i, v in enumerate(nilai) if v is not None]
        if akhir == berdata[-1] and awal != berdata[0]:
            kalimat.append(f'Dibandingkan sebelumnya, capaian {_arah(baik)}.')
    return kalimat


# ------------------------------------------------------------------ Tahap 3: data grafik

def _bulanan(indikator, tahun):
    """12 bulan: numerator, denominator, capaian; bulan dikunci validasi tanpa angka."""
    data = DataEvaluasi([indikator], (tahun,))
    hasil = []
    for bulan in range(1, 13):
        dikunci = data.kunci[tahun][(indikator.pk, bulan)] == 'PERLU_KOREKSI'
        catatan = None if dikunci else catatan_periode(data.peta, indikator.pk, tahun, bulan)
        num = den = capaian = None
        if catatan is not None:
            num, den = float(catatan.nilai_numerator), float(catatan.nilai_denominator)
            capaian = indikator.capaian_dari(catatan.nilai_numerator, catatan.nilai_denominator)
        hasil.append({
            'nama': inti.BULAN_PENDEK[bulan - 1], 'n': num, 'd': den, 'capaian': capaian,
            'dikunci': dikunci,
            'kosong': 'Dikunci untuk koreksi' if dikunci else 'Tidak tersedia',
        })
    return hasil


def _catatan_grafik(bulan, kunci):
    return [f'({b["kosong"]})' if b[kunci] is None else '' for b in bulan]


def _tanpa_capaian(tahun):
    return f'Belum ada capaian bulanan yang dapat dinilai pada tahun {tahun}.'


def _run_chart(indikator, bulan, tahun):
    hasil = statistik.run_chart([b['capaian'] for b in bulan])
    median = hasil['median']
    baris = []
    for i, b in enumerate(bulan):
        tanda = [nama for nama, isi in (('Pergeseran', hasil['shift']), ('Tren', hasil['trend']))
                 if i in isi]
        baris.append({**b, 'tanda': ' dan '.join(tanda)})

    ada = sum(b['capaian'] is not None for b in bulan)
    kalimat = []
    if not ada:
        kalimat.append(_tanpa_capaian(tahun))
    else:
        nilai = [b['capaian'] for b in bulan]
        kalimat = _kalimat_pergeseran(indikator, nilai, median, hasil['shift'])
        kalimat += [
            f'{_daftar_bulan(deret)}: 5 titik atau lebih terus {"naik" if naik else "turun"}, '
            f'ada tren {_arah(_membaik(indikator, naik))}.'
            for deret, naik in _deret_tren(nilai, hasil['trend'])]
        if not kalimat:
            kalimat.append(
                'Belum terlihat pergeseran maupun tren; naik turunnya masih wajar.'
                if ada >= statistik.PANJANG_SHIFT else
                f'Data baru {ada} bulan; pergeseran baru dapat dinilai bila ada 6 bulan atau '
                'lebih.')

    grafik = None
    if ada:
        titik = sorted(set(hasil['shift']) | set(hasil['trend']))
        grafik = {
            'kunci': 'run', 'label': [b['nama'] for b in bulan], 'satuan': _satuan(indikator),
            'catatan': _catatan_grafik(bulan, 'capaian'),
            'seri': [
                {'nama': 'Capaian (segitiga: pergeseran atau tren)',
                 'data': [b['capaian'] for b in bulan], 'tanda': titik},
                {'nama': 'Median', 'data': [median] * 12, 'gaya': 'tengah'},
            ],
        }
    return {
        'baris': baris, 'median': None if median is None else round(median, 2),
        'shift': hasil['shift'], 'trend': hasil['trend'], 'kalimat': kalimat, 'grafik': grafik,
    }


def _p_chart(indikator, bulan, tahun):
    kosong = {'baris': [], 'pbar': None, 'grafik': None, 'kalimat': []}
    if indikator.tipe_pengukuran != 'persen':
        return {**kosong, 'pesan': statistik.PESAN_BUKAN_PROPORSI}
    hasil = statistik.p_chart([b['n'] for b in bulan], [b['d'] for b in bulan])
    if hasil['pesan']:
        berdata = [i for i, b in enumerate(bulan) if b['n'] is not None and b['d'] > 0]
        lebih = [i for i in berdata if not 0 <= bulan[i]['n'] <= bulan[i]['d']]
        pesan = hasil['pesan']
        # Sebagian bulan saja, atau satu-satunya bulan: kemungkinan salah catat.
        if len(lebih) < len(berdata) or len(berdata) == 1:
            pesan += (f'; pada bulan {_gabungkan([BULAN_NAMA[i] for i in lebih])} numerator '
                      'lebih besar daripada denominator, periksa datanya')
        return {**kosong, 'pesan': pesan}

    def persen(nilai):
        return None if nilai is None else round(nilai * 100, 2)

    baris = []
    for i, b in enumerate(bulan):
        p = persen(hasil['p'][i])
        status = ''
        if p is not None:
            status = 'Di luar batas' if i in hasil['di_luar'] else 'Di dalam batas'
        baris.append({
            'nama': b['nama'], 'n': b['n'], 'd': b['d'], 'p': p, 'ucl': persen(hasil['ucl'][i]),
            'lcl': persen(hasil['lcl'][i]), 'status': status, 'kosong': b['kosong'],
        })

    pbar = persen(hasil['pbar'])
    berdata = sum(b['p'] is not None for b in baris)
    if pbar is None:
        kalimat = [_tanpa_capaian(tahun)]
    elif berdata < MIN_BULAN_P:
        kalimat = [f'Baru {berdata} bulan berdata; batas kendali belum cukup kuat untuk '
                   'disimpulkan.']
    elif hasil['di_luar']:
        kalimat = [f'{_daftar_bulan(hasil["di_luar"])} di luar batas kendali: cari penyebab '
                   'khusus pada bulan itu.']
    else:
        kalimat = ['Semua bulan berada di dalam batas kendali: naik turunnya masih wajar.']

    grafik = None
    if pbar is not None:
        grafik = {
            'kunci': 'p', 'label': [b['nama'] for b in bulan], 'satuan': '%',
            'catatan': _catatan_grafik(baris, 'p'),
            'seri': [
                {'nama': 'Proporsi (segitiga: di luar batas)', 'data': [b['p'] for b in baris],
                 'tanda': hasil['di_luar']},
                {'nama': 'Rata-rata', 'data': [pbar] * 12, 'gaya': 'tengah'},
                {'nama': 'Batas atas', 'data': [b['ucl'] for b in baris], 'gaya': 'batas'},
                {'nama': 'Batas bawah', 'data': [b['lcl'] for b in baris], 'gaya': 'batas'},
            ],
        }
    return {'pesan': None, 'baris': baris, 'pbar': pbar, 'kalimat': kalimat, 'grafik': grafik}


def _unit_sebaran(user):
    """Lingkup baca, ditambah ruangan tanpa induk perencanaan di bawahnya (seperti run chart)."""
    lingkup = akses.unit_lingkup_baca(user)
    if lingkup is None:
        return set(UnitKerja.objects.values_list('pk', flat=True))
    return set().union(*peta_cakupan(lingkup).values())


def _label_kelas(batas):
    """Tiap kelas memuat tepi bawahnya; hanya kelas terakhir memuat tepi atasnya."""
    if len(batas) == 2 and batas[0] == batas[1]:
        return [_teks_angka(batas[0])]
    akhir = len(batas) - 2
    return [f'{_teks_angka(a)} sampai {"" if i == akhir else "<"}{_teks_angka(b)}'
            for i, (a, b) in enumerate(zip(batas, batas[1:]))]


def _kalimat_histogram(nilai, baris, satuan, hitungan):
    total = len(nilai)
    if total == 1:
        return f'Baru satu capaian bulanan: {_dengan_satuan(_teks_angka(nilai[0]), satuan)}.'
    if len(set(nilai)) == 1:
        sama = _dengan_satuan(_teks_angka(nilai[0]), satuan)
        return f'Semua {total} capaian bulanan bernilai {sama}.'
    puncak = max(b['jumlah'] for b in baris)
    terisi = [b['jumlah'] for b in baris if b['jumlah']]
    if len(terisi) > 1 and len(set(terisi)) == 1:
        return (f'Tidak ada rentang yang paling sering: {total} capaian bulanan tersebar merata '
                f'pada {len(terisi)} rentang, masing-masing {puncak}.')
    teratas = [b['label'] for b in baris if b['jumlah'] == puncak]
    rentang = _dengan_satuan(_gabungkan(teratas), satuan)
    masing = 'masing-masing ' if len(teratas) > 1 else ''
    return (f'Capaian bulanan paling sering berada pada {rentang} '
            f'({masing}{puncak} dari {total} {hitungan}).')


def _histogram(user, indikator, tahun):
    data = statistik.data_indikator_komparasi_histogram(
        # Unit indikator terpilih selalu ikut, agar tidak bertentangan dengan run chart.
        indikator.nama_indikator, tahun,
        unit_ids=_unit_sebaran(user) | {indikator.unit_id}, acuan=indikator)
    hasil = statistik.histogram(data['nilai'])
    satuan = _satuan(indikator)
    baris = [{'label': label, 'jumlah': n}
             for label, n in zip(_label_kelas(hasil['batas']) if hasil['batas'] else [],
                                 hasil['jumlah'])]
    hitungan = 'bulan-unit' if data['jumlah_unit'] > 1 else 'bulan'
    grafik = None
    if baris:
        kalimat = [_kalimat_histogram(data['nilai'], baris, satuan, hitungan)]
        grafik = {
            'kunci': 'hist', 'jenis': 'batang', 'label': [b['label'] for b in baris], 'satuan': '',
            'seri': [{'nama': f'Jumlah {hitungan}', 'data': hasil['jumlah']}],
        }
    else:
        kalimat = [_tanpa_capaian(tahun)]
    return {
        'baris': baris, 'satuan': satuan, 'kalimat': kalimat, 'grafik': grafik,
        'jumlah_unit': data['jumlah_unit'], 'hitungan': hitungan,
        'jumlah_dikunci': data['jumlah_dikunci'],
        'jumlah_dikeluarkan': data['jumlah_dikeluarkan'],
    }


def _blok_pareto(kunci, pasangan, apa, kelompok, berkelompok, kosong):
    baris = statistik.pareto(pasangan)
    if not baris:
        return {'baris': [], 'kalimat': [kosong], 'grafik': None}
    total = sum(b['jumlah'] for b in baris)
    berjalan, kumulatif = 0, []
    for b in baris:
        berjalan += b['jumlah']
        kumulatif.append(berjalan)
        b['persen'] = round(b['jumlah'] * 100 / total, 1)
        b['kumulatif_persen'] = round(b['kumulatif_persen'], 1)
    puncak, persen = baris[0]['jumlah'], _teks_angka(baris[0]['persen'])
    teratas = [b['label'] for b in baris if b['jumlah'] == puncak]
    if total == 1 and apa == 'insiden':
        kalimat = [f'Baru satu insiden: {teratas[0]}.']
    elif len(baris) == 1:
        kalimat = [f'Semua {total} {apa} {berkelompok} {teratas[0]}.']
    elif len(teratas) == len(baris):
        kalimat = [f'Tidak ada yang paling banyak: {len(baris)} {kelompok} masing-masing '
                   f'{puncak} {apa}.']
    elif len(teratas) > 1:
        kalimat = [f'Terbanyak: {_gabungkan(teratas)}, masing-masing {puncak} dari {total} {apa} '
                   f'({persen}%).']
    else:
        kalimat = [f'Terbanyak: {teratas[0]}, {puncak} dari {total} {apa} ({persen}%).']
    grafik = {
        'kunci': kunci, 'jenis': 'pareto', 'label': [b['label'] for b in baris], 'satuan': '',
        'total': total,
        'seri': [
            {'nama': f'Jumlah {apa}', 'data': [b['jumlah'] for b in baris], 'tipe': 'bar'},
            {'nama': 'Kumulatif', 'data': kumulatif, 'tipe': 'line'},
        ],
    }
    return {'baris': baris, 'kalimat': kalimat, 'grafik': grafik}


def _pareto(program, tahun):
    """Insiden unit dan turunannya per jenis (hanya jumlah) dan masalah program per sumber data.

    Cakupannya sama dengan rekap insiden Tahap 2, yang tampil bagi setiap pembaca program.
    """
    insiden = InsidenKeselamatan.objects.filter(
        unit_id__in=cakupan_ids(program.unit), tanggal_kejadian__year=tahun, jenis_insiden__in=JENIS_BAKU,
    ).order_by().values_list('jenis_insiden').annotate(n=Count('pk'))
    masalah = program.masalah.order_by().values_list('sumber_data').annotate(n=Count('pk'))
    nama_sumber = dict(program.masalah.model._meta.get_field('sumber_data').choices)
    return {
        'insiden': _blok_pareto(
            'pareto-insiden', [(NAMA_INSIDEN[jenis], n) for jenis, n in insiden], 'insiden',
            'jenis', 'berjenis',
            f'Tidak ada insiden tercatat pada tahun {tahun}.'),
        'masalah': _blok_pareto(
            'pareto-masalah',
            [(nama_sumber.get(sumber, 'Sumber belum diisi'), n) for sumber, n in masalah],
            'masalah', 'sumber data', 'dari sumber data',
            'Belum ada masalah yang dicatat pada program ini.'),
    }


def _data_grafik(jenis, program, user, indikator):
    tahun = tahun_data(program)
    if jenis == 'pareto':
        return _pareto(program, tahun)
    if jenis == 'hist':
        return _histogram(user, indikator, tahun)
    return (_run_chart if jenis == 'run' else _p_chart)(
        indikator, _bulanan(indikator, tahun), tahun)


# ------------------------------------------------------------------ Tahap 3: benchmarking

def _nilai_isian(nilai):
    return '' if nilai is None else f'{nilai:f}'.removesuffix('.00').replace('.', ',')


def _banding(indikator, capaian, nilai):
    """Kalimat posisi unit terhadap satu pembanding, menurut arah target indikator."""
    if capaian is None or nilai is None:
        return 'Belum dapat dibandingkan'
    nilai = float(nilai)
    memenuhi = capaian <= nilai if indikator.arah_target == 'MAX' else capaian >= nilai
    return 'Unit sudah memenuhi' if memenuhi else 'Unit belum memenuhi'


def _formulir(baris, sumber=None):
    """Nilai isian satu formulir benchmark dari baris tersimpan atau dari POST yang ditolak."""
    if sumber is not None:
        return {k: sumber.get(k, '') for k in (
            'metode', 'label_anonim', 'nilai', 'sumber', 'catatan', 'sidik', 'ai_hash_catatan')}
    if baris is None:
        return dict.fromkeys(('metode', 'label_anonim', 'nilai', 'sumber', 'catatan', 'sidik'), '')
    return {
        'metode': baris.metode, 'label_anonim': baris.label_anonim,
        'nilai': _nilai_isian(baris.nilai), 'sumber': baris.sumber, 'catatan': baris.catatan,
        'sidik': sidik_isi(baris, layanan_benchmark.KOLOM_ISIAN),
    }


def _benchmark(indikator, tahun, bisa_tulis, isian):
    hasil = layanan_benchmark.benchmark_indikator(indikator, tahun)
    tren, standar = hasil['tren_internal'], hasil['standar']
    praktik, capaian = hasil['praktik_terbaik'], tren['rerata_ini']

    if tren['selisih'] is None:
        arah = 'Belum dapat dibandingkan'
    elif tren['selisih'] == 0:
        arah = 'Tetap'
    else:
        membaik = (tren['selisih'] > 0) != (indikator.arah_target == 'MAX')
        arah = 'Membaik' if membaik else 'Memburuk'

    pembanding = [(b.label_anonim, b.nilai, b) for b in hasil['rs_setara']]
    if not pembanding:
        pembanding = [('', None, None)]
    baris = [{
        'kunci': 'INTERNAL', 'metode': 'Tren internal', 'nama': f'Rata-rata tahun {tahun - 1}',
        'nilai': tren['rerata_lalu'], 'banding': arah, 'baris': tren['baris'],
    }]
    baris += [{
        'kunci': 'RS_SETARA', 'metode': 'Rumah sakit setara', 'nama': label, 'nilai': nilai,
        'banding': _banding(indikator, capaian, nilai), 'baris': b,
    } for label, nilai, b in pembanding]
    baris += [{
        'kunci': 'NASIONAL', 'metode': 'Standar nasional',
        'nama': 'Otomatis dari target INM' if standar and standar['otomatis'] else '',
        'nilai': standar and standar['nilai'],
        'banding': _banding(indikator, capaian, standar and standar['nilai']),
        'baris': standar and standar['baris'],
    }, {
        'kunci': 'PRAKTIK_TERBAIK', 'metode': 'Praktik terbaik', 'nama': '',
        'nilai': praktik and praktik.nilai,
        'banding': _banding(indikator, capaian, praktik and praktik.nilai), 'baris': praktik,
    }]

    angka = [b for b in baris[1:] if b['banding'].startswith('Unit')]
    if capaian is None:
        kalimat = _tanpa_capaian(tahun)
    else:
        rerata = _dengan_satuan(_teks_angka(capaian), _satuan(indikator))
        kalimat = f'Rata-rata unit tahun {tahun}: {rerata}. '
        if angka:
            sudah = sum(b['banding'] == 'Unit sudah memenuhi' for b in angka)
            kalimat += f'Sudah memenuhi {sudah} dari {len(angka)} pembanding yang berangka.'
        else:
            kalimat += 'Belum ada pembanding berangka.'

    konteks = {'baris': baris, 'kalimat': kalimat, 'satuan': _satuan(indikator)}
    if not bisa_tulis:
        return konteks

    ditolak = str((isian or {}).get('baris', ''))
    ubah = []
    for b in baris:
        obj = b['baris']
        if obj is None:
            continue
        cocok = isian is not None and ditolak == str(obj.pk)
        ubah.append({
            'obj': obj, 'terbuka': cocok,
            'nama': f'{b["metode"]} {obj.label_anonim}'.strip(),
            'isi': _formulir(obj, isian if cocok else None),
            'sidik': sidik_isi(obj, layanan_benchmark.KOLOM_ISIAN),
        })
    # Isian yang ditolak atas baris yang sudah tidak ada dipindah ke formulir tambah.
    tambah_ditolak = isian is not None and not any(u['terbuka'] for u in ubah)
    tambah = _formulir(None, isian if tambah_ditolak else None)
    if tambah_ditolak:
        tambah['sidik'] = ''
    konteks.update({
        'ubah': ubah, 'tambah': tambah, 'tambah_ditolak': tambah_ditolak,
        'metode_pilihan': BenchmarkIndikator.METODE_CHOICES, 'huruf': HURUF_PEMBANDING,
    })
    return konteks


def _efisiensi(program):
    hasil = []
    for kegiatan, angka in layanan_benchmark.efisiensi_program(program):
        indikator = (kegiatan.program_indikator.indikator
                     if kegiatan.program_indikator_id else None)
        hasil.append({
            **angka, 'kegiatan': kegiatan, 'indikator': indikator,
            'satuan': _satuan(indikator) if indikator else '',
            'persen_serapan': None if angka['rasio'] is None else round(angka['rasio'] * 100, 1),
        })
    return hasil


def konteks_tahap_3(program, user, bisa_tulis, dipilih=None, isian_benchmark=None):
    """Analisis SATU indikator terpilih; jumlah kueri tidak bergantung pada banyaknya indikator.

    ``dipilih`` yang tidak sah atau milik program lain kembali ke indikator pertama.
    """
    tahun = tahun_data(program)
    daftar = indikator_dinilai(program)
    indikator = next(
        (i for i in daftar if str(i.pk) == str(dipilih)), daftar[0] if daftar else None)
    pareto = _pareto(program, tahun)
    konteks = {
        'tahun_data': tahun,
        'daftar_indikator': daftar,
        'indikator': indikator,
        'pareto': pareto,
        'efisiensi': _efisiensi(program),
        'shift_pasien': statistik.disparitas_shift(program.unit, tahun),
    }
    grafik = [pareto['insiden']['grafik'], pareto['masalah']['grafik']]
    if indikator is not None:
        bulan = _bulanan(indikator, tahun)
        run, p = _run_chart(indikator, bulan, tahun), _p_chart(indikator, bulan, tahun)
        hist = _histogram(user, indikator, tahun)
        grafik += [run['grafik'], p['grafik'], hist['grafik']]
        konteks.update({
            'satuan': _satuan(indikator),
            'bulan_dikunci': [BULAN_NAMA[n] for n, b in enumerate(bulan) if b['dikunci']],
            'run': run, 'p_chart': p, 'hist': hist,
            'benchmark': _benchmark(indikator, tahun, bisa_tulis, isian_benchmark),
        })
    konteks['data_grafik'] = {'grafik': [g for g in grafik if g]}
    return konteks


# ------------------------------------------------------------------ Tahap 10: kinerja

def _keterangan_komponen(kunci, angka):
    if kunci == 'indikator':
        return (f'{angka["dinilai"]} dari {angka["total"]} indikator dapat dinilai; nilainya rata-rata '
                'pencapaian target indikator itu, tiap indikator paling tinggi 100.')
    if kunci == 'kegiatan':
        return (f'{angka["dilakukan"]} dari {angka["terjadwal"]} jadwal kegiatan pada bulan yang '
                'sudah lewat dilakukan.')
    if kunci == 'insiden':
        return (f'{angka["total"]} insiden. Lapor tepat waktu {angka["lapor_tepat"]} dari '
                f'{angka["lapor_dinilai"]}; investigasi tepat waktu '
                f'{angka["investigasi_tepat"]} dari {angka["investigasi_dinilai"]}.')
    return (f'{angka["lengkap"]} dari {angka["total"]} kegiatan yang dilakukan punya bukti UANG '
            '(undangan, absensi, materi, notulensi) lengkap.')


def _kategori(skor_kategori):
    return {'kategori_teks': NAMA_KATEGORI.get(skor_kategori, ''),
            'lampu': LAMPU_KATEGORI.get(skor_kategori, '')}


def konteks_tahap_10(program):
    """Skor unit beserta komponennya dan rerata unit di bawahnya; jumlah kueri tetap."""
    hasil = layanan_kinerja.skor_kinerja(program)
    komponen = []
    for kunci, bobot in layanan_kinerja.BOBOT.items():
        isi = hasil['komponen'][kunci]
        komponen.append({
            'kunci': kunci, 'nama': NAMA_KOMPONEN[kunci], 'bobot': bobot,
            'terpakai': hasil['bobot_terpakai'].get(kunci), 'nilai': isi['nilai'],
            'alasan': isi['alasan'], 'keterangan': _keterangan_komponen(kunci, isi),
        })
    konteks = {
        'kinerja': {**hasil, **_kategori(hasil['kategori'])},
        'komponen': komponen,
        'jumlah_tanpa_data': sum(k['nilai'] is None for k in komponen),
        'sedang_direvisi': program.revisi > 0 and program.status not in STATUS_BISA_DICATAT,
    }
    if program.unit.jenjang_proker in (1, 2, 3):
        rollup = layanan_kinerja.skor_rollup(program)
        if rollup['jumlah_unit']:
            rollup.update(_kategori(rollup['kategori']))
            for u in rollup['per_unit']:
                u.update(_kategori(u['kategori']))
            konteks['rollup_kinerja'] = rollup
    return konteks


# ------------------------------------------------------------------ rute

def _url_analisis(program, indikator_id):
    params = {'tahap': 3}
    if indikator_id is not None:
        params['indikator'] = indikator_id
    return inti._url_layar(program, **params)


def _tolak_benchmark(request, program, indikator_id, isian, pesan):
    """Layar Tahap 3 lagi (200) beserta isian yang ditolak."""
    messages.error(request, pesan)
    return inti._render_layar(
        request, program, 3, url_layar=_url_analisis(program, indikator_id),
        indikator_dipilih=indikator_id, isian_benchmark=isian)


@login_required
@require_POST
def benchmark_simpan(request, pk):
    program = inti._program_atau_403(request, pk, tulis=True)
    isian = inti._tanpa_nul(request.POST)
    indikator_id = inti._int_atau_none(isian.get('indikator'))
    if indikator_id is None:
        raise Http404
    metode = isian.get('metode', '')
    nilai = isian.get('nilai', '').strip()
    if ',' not in nilai and re.search(r'\.\d{3}$', nilai):
        if indikator_id not in {i.pk for i in indikator_dinilai(program)}:
            raise Http404
        return _tolak_benchmark(
            request, program, indikator_id, isian,
            f'Angka "{nilai}" rancu: titik diikuti tiga angka bisa berarti ribuan atau desimal. '
            'Tulis ribuan tanpa titik (contoh 1250) dan desimal dengan koma (contoh 1,25).')
    if ',' in nilai:  # "1.250,5" dan "90,5"
        nilai = nilai.replace('.', '').replace(',', '.')
    try:
        _, berubah = layanan_benchmark.simpan_benchmark(
            program, indikator_id, isian.get('tahun', ''), metode, request.user, nilai=nilai,
            sumber=isian.get('sumber', '').replace('\r\n', '\n'),
            catatan=isian.get('catatan', '').replace('\r\n', '\n'),
            label_anonim=isian.get('label_anonim', '') if metode == 'RS_SETARA' else '',
            sidik=isian.get('sidik', ''), hash_ai=isian.get('ai_hash_catatan'))
    except (layanan_benchmark.BenchmarkDitolak, IsiDiubah) as exc:
        return _tolak_benchmark(request, program, indikator_id, isian, str(exc))
    if berubah:
        messages.success(request, 'Pembanding disimpan.')
    else:
        messages.info(request, 'Tidak ada perubahan pada pembanding.')
    return redirect(f'{_url_analisis(program, indikator_id)}#benchmarking')


@login_required
@require_POST
def benchmark_hapus(request, pk, bid):
    program = inti._program_atau_403(request, pk, tulis=True)
    baris = get_object_or_404(
        BenchmarkIndikator, pk=bid, indikator__in=indikator_dinilai(program))
    try:
        layanan_benchmark.hapus_benchmark(
            program, baris, request.user, sidik=request.POST.get('sidik', ''))
    except (layanan_benchmark.BenchmarkDitolak, IsiDiubah) as exc:
        return _tolak_benchmark(request, program, baris.indikator_id, None, str(exc))
    messages.success(request, 'Pembanding dihapus.')
    return redirect(f'{_url_analisis(program, baris.indikator_id)}#benchmarking')


@login_required
@require_GET
def api_grafik(request, pk):
    """Angka satu grafik sebagai JSON, sama dengan yang tampil di Tahap 3."""
    program = inti._program_atau_403(request, pk)
    jenis = request.GET.get('jenis', '')
    if jenis not in JENIS_GRAFIK:
        return JsonResponse({'error': 'Jenis grafik tidak dikenal.'}, status=400)
    indikator = None
    if jenis != 'pareto':
        dipilih = request.GET.get('indikator', '')
        indikator = next((i for i in indikator_dinilai(program) if str(i.pk) == dipilih), None)
        if indikator is None:
            raise Http404
    return JsonResponse({
        'jenis': jenis, 'tahun': tahun_data(program),
        **_data_grafik(jenis, program, request.user, indikator),
    })
