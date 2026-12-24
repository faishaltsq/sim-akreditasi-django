"""Tes statistik Tahap 3: run chart, p-chart, histogram, Pareto, dan data komparasi."""
import json
from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from akreditasi.proker_models import DataUnitTahunan, ValidasiDataIndikator
from akreditasi.proker_services.statistik import (
    data_indikator_komparasi_histogram, disparitas_shift, histogram, p_chart, pareto, run_chart,
)
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import make_unit, make_user


class RunChartTest(SimpleTestCase):
    def test_run_chart_shift_6_titik(self):
        # Enam di bawah dan enam di atas: median (4 + 6) / 2 = 5.
        hasil = run_chart([-1, 0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 11])
        self.assertEqual(hasil['median'], 5.0)
        self.assertEqual(hasil['shift'], list(range(12)))

    def test_shift_5_titik_kosong(self):
        hasil = run_chart([6, 6, 6, 6, 6, 4, 4, 4, 4, 4])
        self.assertEqual(hasil['median'], 5.0)
        self.assertEqual(hasil['shift'], [])

    def test_titik_pada_median_tidak_memutus_dan_tidak_dihitung(self):
        hasil = run_chart([6, 6, 6, 5, 6, 6, 6, 4, 4, 4, 4, 4, 4])
        self.assertEqual(hasil['median'], 5.0)
        self.assertEqual(hasil['shift'], [0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12])
        # Lima titik di atas ditambah satu titik pada median tidak menjadi enam.
        self.assertEqual(run_chart([6, 6, 5, 6, 6, 6, 4, 4, 4, 4, 4])['shift'], [])

    def test_run_chart_trend_5_titik(self):
        self.assertEqual(run_chart([1, 2, 3, 4, 5])['trend'], [0, 1, 2, 3, 4])
        self.assertEqual(run_chart([5, 4, 3, 2, 1])['trend'], [0, 1, 2, 3, 4])
        self.assertEqual(run_chart([1, 2, 3, 4, 4])['trend'], [])
        # Titik balik dipakai bersama oleh deret naik dan turun.
        self.assertEqual(run_chart([1, 2, 3, 4, 5, 4, 3, 2, 1])['trend'], list(range(9)))

    def test_trend_mengabaikan_nilai_berulang(self):
        trend = lambda nilai: run_chart(nilai)['trend']
        self.assertEqual(trend([1, 2, 3, 4, 4, 5]), [0, 1, 2, 3, 4, 5])
        self.assertEqual(trend([5, 4, 4, 4, 3, 2, 1]), list(range(7)))
        self.assertEqual(trend([1, 2, 3, 4, 4]), [])
        # Titik kembar di ujung deretan tidak ikut.
        self.assertEqual(trend([1, 1, 2, 3, 4, 5, 5]), [1, 2, 3, 4, 5])
        self.assertEqual(trend([1, 2, 3, 4, None, 4, 5]), [])

    def test_median_masukan_sangat_besar_terhingga(self):
        self.assertEqual(run_chart([1e308, 1.5e308])['median'], 1.25e308)
        self.assertEqual(run_chart([-1.5e308, -1e308])['median'], -1.25e308)

    def test_bulan_kosong_memutus_rantai(self):
        self.assertEqual(run_chart([1, 2, 3, None, 4, 5, 6])['trend'], [])
        hasil = run_chart([6, 6, 6, None, 6, 6, 6, 4, 4, 4, 4, 4, 4])
        self.assertEqual(hasil['median'], 5.0)
        self.assertEqual(hasil['shift'], [7, 8, 9, 10, 11, 12])

    def test_satu_bulan_dan_semua_kosong(self):
        self.assertEqual(run_chart([None, 7, None]), {'median': 7.0, 'shift': [], 'trend': []})
        kosong = {'median': None, 'shift': [], 'trend': []}
        self.assertEqual(run_chart([None] * 12), kosong)
        self.assertEqual(run_chart([]), kosong)

    def test_decimal_dan_bukan_angka_aman_untuk_json(self):
        hasil = run_chart([Decimal('1.5'), Decimal('2.5'), float('nan'), Decimal('Infinity')])
        self.assertEqual(hasil['median'], 2.0)
        self.assertIsInstance(hasil['median'], float)
        json.dumps(hasil, allow_nan=False)


class PChartTest(SimpleTestCase):
    def test_p_chart_rumus(self):
        hasil = p_chart([8, 9, 10], [10, 10, 10])
        self.assertAlmostEqual(hasil['pbar'], 0.9)
        self.assertEqual(hasil['p'], [0.8, 0.9, 1.0])
        self.assertEqual(hasil['ucl'][0], 1.0)
        self.assertAlmostEqual(hasil['lcl'][0], 0.6154, delta=0.001)
        self.assertEqual(hasil['di_luar'], [])
        self.assertIsNone(hasil['pesan'])

    def test_penyebut_tidak_sama(self):
        # pbar = (5 + 75) / (25 + 100) = 0,64; sigma = sqrt(0,2304 / D) = 0,096 dan 0,048.
        hasil = p_chart([Decimal('5'), Decimal('75')], [Decimal('25'), Decimal('100')])
        self.assertAlmostEqual(hasil['pbar'], 0.64)
        for dapat, harus in zip(hasil['ucl'] + hasil['lcl'], [0.928, 0.784, 0.352, 0.496]):
            self.assertAlmostEqual(dapat, harus)
        self.assertEqual(hasil['di_luar'], [0])
        json.dumps(hasil, allow_nan=False)

    def test_titik_di_luar_batas_ditandai(self):
        # pbar = 0,5 dan sigma = 0,05: batas 0,35 sampai 0,65.
        hasil = p_chart([30, 70, 50, 50], [100, 100, 100, 100])
        self.assertEqual(hasil['di_luar'], [0, 1])

    def test_titik_tepat_pada_batas_tidak_di_luar(self):
        # pbar = 0,5 dan D = 36: 3 sigma = 0,25 sehingga 0,75 dan 0,25 tepat di batas.
        hasil = p_chart([27, 9], [36, 36])
        self.assertEqual((hasil['ucl'][0], hasil['lcl'][1]), (0.75, 0.25))
        self.assertEqual(hasil['di_luar'], [])

    def test_p_chart_d_nol(self):
        hasil = p_chart([8, 0, 9], [10, 0, 10])
        for kunci in ('p', 'ucl', 'lcl'):
            self.assertIsNone(hasil[kunci][1])
        self.assertAlmostEqual(hasil['pbar'], 0.85)
        self.assertEqual(hasil['di_luar'], [])
        nol = p_chart([0, 0], [0, 0])
        self.assertIsNone(nol['pbar'])
        self.assertEqual((nol['p'], nol['ucl'], nol['lcl']), ([None, None],) * 3)

    def test_bulan_kosong_tidak_ikut_dijumlah(self):
        hasil = p_chart([8, None, 7, 6], [10, 10, None, 10])
        self.assertAlmostEqual(hasil['pbar'], 0.7)
        self.assertEqual(hasil['p'], [0.8, None, None, 0.6])
        self.assertIsNone(p_chart([None] * 12, [None] * 12)['pbar'])

    def test_satu_bulan(self):
        hasil = p_chart([5], [10])
        self.assertEqual((hasil['pbar'], hasil['p'], hasil['di_luar']), (0.5, [0.5], []))

    def test_p_chart_pbar_0_dan_1(self):
        for n, nilai in (([0, 0], 0.0), ([10, 10], 1.0)):
            hasil = p_chart(n, [10, 10])
            self.assertEqual((hasil['pbar'], hasil['ucl'], hasil['lcl'], hasil['di_luar']),
                             (nilai, [nilai] * 2, [nilai] * 2, []))

    def test_bukan_proporsi_tanpa_angka_palsu(self):
        hasil = p_chart([12, 3], [10, 10])
        self.assertEqual(hasil['pesan'], 'p-chart hanya untuk indikator proporsi')
        self.assertIsNone(hasil['pbar'])
        self.assertEqual((hasil['p'], hasil['ucl'], hasil['lcl'], hasil['di_luar']),
                         ([None, None], [None, None], [None, None], []))


class HistogramParetoTest(SimpleTestCase):
    def test_histogram_10_kelas_dan_nilai_sama(self):
        hasil = histogram([0, 1, 3, 5, 10])
        self.assertEqual(hasil['batas'], [float(i) for i in range(11)])
        # Nilai pada batas masuk kelas di atasnya; maksimum masuk kelas terakhir.
        self.assertEqual(hasil['jumlah'], [1, 1, 0, 1, 0, 1, 0, 0, 0, 1])
        self.assertEqual(histogram([Decimal('0'), Decimal('0.3'), Decimal('1')])['jumlah'][3], 1)
        self.assertEqual(histogram([7, 7, 7]), {'batas': [7.0, 7.0], 'jumlah': [3]})
        self.assertEqual(histogram([None, float('inf')]), {'batas': [], 'jumlah': []})

    def test_histogram_nilai_tepat_di_batas_kelas(self):
        self.assertEqual(histogram([0.1, 0.3, 1.1])['jumlah'], [1, 0, 1, 0, 0, 0, 0, 0, 0, 1])
        for awal in range(0, 300, 7):
            for lebar in range(1, 60):
                nilai = [float(Decimal(awal + lebar * i) / 100) for i in range(11)]
                self.assertEqual(
                    histogram(nilai), {'batas': nilai, 'jumlah': [1] * 9 + [2]}, (awal, lebar))

    def test_histogram_masukan_sangat_besar_terhingga(self):
        hasil = histogram([-1.5e308, 0, 1.5e308])
        self.assertEqual(sum(hasil['jumlah']), 3)
        json.dumps(hasil, allow_nan=False)

    def test_pareto_kumulatif_100(self):
        hasil = pareto([('B', 1), ('A', 6), ('C', 1)])
        self.assertEqual(hasil, [
            {'label': 'A', 'jumlah': 6, 'kumulatif_persen': 75.0},
            {'label': 'B', 'jumlah': 1, 'kumulatif_persen': 87.5},
            {'label': 'C', 'jumlah': 1, 'kumulatif_persen': 100.0},
        ])

    def test_pareto_kosong(self):
        self.assertEqual(pareto([]), [])
        self.assertEqual(pareto([('A', 0)]), [])


class DataStatistikTest(TestCase):
    def setUp(self):
        self.a = make_unit('ST-A', 'Unit A')
        self.b = make_unit('ST-B', 'Unit B')

    def indikator(self, kode, unit, nama='Kepatuhan Uji', **kw):
        return IndikatorMutu.objects.create(
            nama_indikator=nama, kode_indikator=kode, unit=unit, jenis='IMU', target_nilai=80,
            **kw)

    def catat(self, ind, bulan, n, d=10, tahun=2026):
        CatatanIndikator.objects.create(
            indikator=ind, tahun=tahun, bulan=bulan, nilai_numerator=n, nilai_denominator=d)

    def test_komparasi_hanya_unit_yang_diberikan(self):
        ia, ib = self.indikator('ST-1', self.a), self.indikator('ST-2', self.b)
        lain = self.indikator('ST-3', self.a, nama='Indikator Lain')
        self.catat(ia, 1, 9)
        self.catat(ia, 2, 0, d=0)
        self.catat(ia, 1, 1, tahun=2025)
        self.catat(ib, 1, 5)
        self.catat(lain, 1, 2)
        ambil = lambda **kw: data_indikator_komparasi_histogram('Kepatuhan Uji', 2026, **kw)
        self.assertEqual(ambil(unit_ids={self.a.pk}), {'nilai': [90.0], 'jumlah_unit': 1, 'jumlah_dikunci': 0, 'jumlah_dikeluarkan': 0})
        self.assertEqual(sorted(ambil(unit_ids={self.a.pk, self.b.pk})['nilai']), [50.0, 90.0])
        # Tanpa lingkup tidak membaca seluruh rumah sakit.
        self.assertEqual(ambil()['nilai'], [])

    def test_komparasi_melewati_bulan_dikunci(self):
        ind = self.indikator('ST-1', self.a)
        self.catat(ind, 1, 9)
        self.catat(ind, 2, 8)
        orang = make_user('val_st', 'ADMIN_RS')
        ValidasiDataIndikator.objects.create(
            indikator=ind, tahun=2026, bulan=1, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI', validator=orang,
            pengumpul=orang, nilai_numerator=9, nilai_denominator=10,
            nomor_berita_acara='BAV-ST-2026-001')
        self.assertEqual(
            data_indikator_komparasi_histogram('Kepatuhan Uji', 2026, unit_ids={self.a.pk}),
            {'nilai': [80.0], 'jumlah_unit': 1, 'jumlah_dikunci': 1, 'jumlah_dikeluarkan': 0})

    def test_komparasi_tidak_mencampur_skala(self):
        persen = self.indikator('ST-1', self.a)
        persen_lain = self.indikator('ST-2', self.b, faktor_pengali=1000)  # persen: faktor diabaikan
        mil = self.indikator('ST-3', self.a, tipe_pengukuran='rate_absolut', faktor_pengali=1000)
        for ind in (persen, persen_lain, mil):
            self.catat(ind, 1, 5)
        ambil = lambda **kw: data_indikator_komparasi_histogram(
            'Kepatuhan Uji', 2026, unit_ids={self.a.pk, self.b.pk}, **kw)
        # Tanpa acuan: skala dengan indikator terbanyak.
        self.assertEqual(ambil(), {'nilai': [50.0, 50.0], 'jumlah_unit': 2, 'jumlah_dikunci': 0,
                                   'jumlah_dikeluarkan': 1})
        self.assertEqual(ambil(acuan=mil), {'nilai': [500.0], 'jumlah_unit': 1, 'jumlah_dikunci': 0,
                                            'jumlah_dikeluarkan': 2})

    def test_jumlah_kueri_tetap(self):
        unit_ids, dibuat = {self.a.pk}, []
        for jumlah in (1, 6):
            for n in range(len(dibuat), jumlah):
                dibuat.append(n)
                self.catat(self.indikator(f'ST-{n}', self.a), 1, 9)
            with self.assertNumQueries(3):
                hasil = data_indikator_komparasi_histogram(
                    'Kepatuhan Uji', 2026, unit_ids=unit_ids)
            self.assertEqual(len(hasil['nilai']), jumlah)
            with self.assertNumQueries(1):
                disparitas_shift(self.a, 2026)

    def test_disparitas_shift_tidak_tersedia(self):
        kosong = {'tersedia': False, 'pesan': 'data shift tidak tersedia'}
        self.assertEqual(disparitas_shift(self.a, 2026), kosong)
        self.assertFalse(DataUnitTahunan.objects.exists())
        DataUnitTahunan.objects.create(unit=self.a, tahun=2026, manual={'pasien_per_shift': ' '})
        self.assertEqual(disparitas_shift(self.a, 2026), kosong)

    def test_disparitas_shift_tersedia(self):
        DataUnitTahunan.objects.create(
            unit=self.a, tahun=2026, manual={'pasien_per_shift': 'pagi 12, siang 9, malam 7'})
        self.assertEqual(disparitas_shift(self.a, 2026),
                         {'tersedia': True, 'pasien_per_shift': 'pagi 12, siang 9, malam 7'})
        self.assertFalse(disparitas_shift(self.b, 2026)['tersedia'])
