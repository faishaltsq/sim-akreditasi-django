import datetime as dt
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from akreditasi.proker_services.kapasitas import (
    PITA_DEPKES, di_luar_pita, kapasitas_bulanan, kapasitas_unit,
)
from akreditasi.tests_utils import make_kunjungan, make_pasien, make_unit
from pasien.models import Bed, DischargeRecord, Ruangan


def _dt(tahun, bulan, hari, jam=10):
    return timezone.make_aware(dt.datetime(tahun, bulan, hari, jam, 0))


class KapasitasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('BANGSAL-A', 'Bangsal A', level=4)
        cls.igd = make_unit('IGD-T', 'IGD Tes', level=4)
        cls.ruang = Ruangan.objects.create(
            kode='R-A', nama='Ruang A', kelas='1', jenis='RANAP', unit_kerja=cls.unit)
        cls.beds = [Bed.objects.create(ruangan=cls.ruang, kode_bed=f'B{i}') for i in range(10)]
        for i in range(2):
            Bed.objects.create(ruangan=cls.ruang, kode_bed=f'X{i}', status='TIDAK_AKTIF')
        cls.pasien = make_pasien('RM-K1', 'Pasien K')
        cls.n = 0

    def setUp(self):
        # Periode uji (2027) di masa depan; tetapkan 'hari ini' setelah periode selesai.
        patcher = mock.patch(
            'akreditasi.proker_services.kapasitas.timezone.localdate',
            return_value=dt.date(2027, 12, 31))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _ranap(self, masuk, keluar=None, *, bed=True, unit=None, discharge=True,
               status=None, **kw):
        self.n += 1
        kunj = make_kunjungan(
            self.pasien, f'KJ-{self.n}', jenis='RANAP', tanggal_masuk=masuk,
            tanggal_keluar=keluar, bed=self.beds[self.n % 10] if bed else None,
            unit_kerja=unit, status=status or ('PULANG' if keluar else 'RANAP'), **kw)
        if keluar and discharge:
            DischargeRecord.objects.create(
                kunjungan=kunj, tanggal_discharge=keluar, kondisi_pulang='SEMBUH', resume_medis='x')
        return kunj

    def _tiga_pasien(self):
        for _ in range(3):
            self._ranap(_dt(2027, 1, 5), _dt(2027, 1, 15))

    def test_tt_tidak_menghitung_bed_tidak_aktif(self):
        self.assertEqual(kapasitas_unit(self.unit, 2027, 1)['tt'], 10)

    def test_bor(self):
        self._tiga_pasien()
        h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual((h['hari'], h['hp']), (31, 30))
        self.assertAlmostEqual(h['bor']['nilai'], 9.68, delta=0.01)

    def test_masuk_keluar_hari_sama_dihitung_1(self):
        self._ranap(_dt(2027, 1, 5, 8), _dt(2027, 1, 5, 20))
        h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual((h['hp'], h['d'], h['ld']), (1, 1, 1))

    def test_avlos_toi_bto(self):
        self._tiga_pasien()
        h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual((h['d'], h['ld']), (3, 30))
        self.assertAlmostEqual(h['avlos']['nilai'], 10.0, delta=0.01)
        self.assertAlmostEqual(h['toi']['nilai'], 93.33, delta=0.01)
        self.assertAlmostEqual(h['bto']['nilai'], 0.3, delta=0.01)

    def test_d_nol_tidak_tersedia(self):
        self._ranap(_dt(2027, 1, 20))  # masih dirawat
        h = kapasitas_unit(self.unit, 2027, 1)
        for k in ('avlos', 'toi', 'bto'):
            self.assertIsNone(h[k]['nilai'])
            self.assertEqual(h[k]['alasan'], 'Tidak ada pasien keluar pada periode ini')
        self.assertEqual(h['hp'], 12)  # malam 20..31
        self.assertIsNotNone(h['bor']['nilai'])

    def test_tt_nol_tidak_tersedia(self):
        kosong = make_unit('BANGSAL-KOSONG', 'Kosong', level=4)
        h = kapasitas_unit(kosong, 2027, 1)
        self.assertEqual(h['tt'], 0)
        for k in ('bor', 'avlos', 'toi', 'bto'):
            self.assertIsNone(h[k]['nilai'])
            self.assertEqual(h[k]['alasan'], 'Tidak ada tempat tidur aktif')

    def test_ruangan_tanpa_unit_dilaporkan(self):
        Ruangan.objects.create(kode='R-ORF', nama='Yatim', kelas='3', jenis='RANAP')
        Ruangan.objects.create(kode='R-ORF2', nama='Yatim ICU', kelas='ICU', jenis='ICU')
        Ruangan.objects.create(kode='R-RJ', nama='Rajal', kelas='1', jenis='RAJAL')
        h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual(sorted(h['ruangan_belum_dipetakan']),
                         ['Ruangan belum dipetakan: R-ORF', 'Ruangan belum dipetakan: R-ORF2'])

    def test_di_luar_pita(self):
        self.assertEqual(PITA_DEPKES['bor'], (60, 85))
        self.assertIs(di_luar_pita('bor', 50), True)
        self.assertIs(di_luar_pita('bor', 70), False)
        self.assertIsNone(di_luar_pita('bto', 10, bulanan=True))
        self.assertIsNone(di_luar_pita('bor', None))
        self.assertIs(di_luar_pita('bto', 10), True)

    def test_volume_kunjungan_per_bulan(self):
        self._ranap(_dt(2027, 1, 5), _dt(2027, 1, 6))
        self._ranap(_dt(2027, 2, 5), _dt(2027, 2, 6))
        self._ranap(_dt(2027, 1, 7), None, status='BATAL')
        make_kunjungan(self.pasien, 'KJ-RJ', jenis='RAJAL', tanggal_masuk=_dt(2027, 1, 8),
                       unit_kerja=self.unit)
        self.assertEqual(kapasitas_unit(self.unit, 2027, 1)['volume_kunjungan'], 2)
        bulanan = kapasitas_bulanan(self.unit, 2027)
        self.assertEqual(len(bulanan), 12)
        self.assertEqual([b['volume_kunjungan'] for b in bulanan[:3]], [2, 1, 0])
        self.assertEqual(kapasitas_unit(self.unit, 2027)['volume_kunjungan'], 3)
        self.assertEqual(kapasitas_unit(self.unit, 2027)['hari'], 365)

    def test_pasien_pulang_tanpa_bed_tetap_terhitung(self):
        self._ranap(_dt(2027, 1, 5), _dt(2027, 1, 15), bed=False, unit=self.unit)
        h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual((h['hp'], h['d'], h['ld']), (10, 1, 10))

    def test_pasien_dirawat_dihitung_menurut_ruangan_bed(self):
        self._ranap(_dt(2027, 1, 5), None, unit=self.igd)
        self.assertEqual(kapasitas_unit(self.unit, 2027, 1)['hp'], 27)
        self.assertEqual(kapasitas_unit(self.igd, 2027, 1)['hp'], 0)

    def test_ruangan_igd_tidak_menambah_tt(self):
        r = Ruangan.objects.create(kode='R-IGD', nama='IGD', kelas='IGD', jenis='IGD',
                                   unit_kerja=self.unit)
        Bed.objects.create(ruangan=r, kode_bed='I1')
        self.assertEqual(kapasitas_unit(self.unit, 2027, 1)['tt'], 10)

    def test_cakupan_anak_organisasi_dan_atribusi_tunggal(self):
        induk = make_unit('INSTALASI-KAP', 'Instalasi', level=3)
        anak = make_unit('BANGSAL-KAP-ANAK', 'Anak', level=4, parent=induk)
        r = Ruangan.objects.create(kode='R-ANAK', nama='Anak', kelas='2', jenis='ICU', unit_kerja=anak)
        Bed.objects.create(ruangan=r, kode_bed='1')
        self.assertEqual(kapasitas_unit(induk, 2027, 1)['tt'], 1)
        self._ranap(_dt(2027, 1, 5), _dt(2027, 1, 8))
        self.assertEqual(kapasitas_unit(self.unit, 2027, 1)['d'], 1)
        self.assertEqual(kapasitas_unit(induk, 2027, 1)['d'], 0)

    def test_pasien_dirawat_dihitung_sampai_hari_ini_bila_periode_berjalan(self):
        self._ranap(_dt(2027, 1, 5), None)
        with mock.patch('akreditasi.proker_services.kapasitas.timezone.localdate',
                        return_value=dt.date(2027, 1, 10)):
            self.assertEqual(kapasitas_unit(self.unit, 2027, 1)['hp'], 6)  # malam 5..10

    def test_bulan_berjalan_memakai_hari_terlewat(self):
        for _ in range(2):
            self._ranap(_dt(2027, 1, 1), None)
        with mock.patch('akreditasi.proker_services.kapasitas.timezone.localdate',
                        return_value=dt.date(2027, 1, 10)):
            h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual((h['hari'], h['hp'], h['sampai']), (10, 20, '2027-01-10'))
        self.assertAlmostEqual(h['bor']['nilai'], 20 / (10 * 10) * 100, delta=0.01)

    def test_periode_belum_mulai_tidak_tersedia(self):
        with mock.patch('akreditasi.proker_services.kapasitas.timezone.localdate',
                        return_value=dt.date(2027, 1, 10)):
            h = kapasitas_unit(self.unit, 2027, 3)
            bulanan = kapasitas_bulanan(self.unit, 2027)
        for k in ('bor', 'avlos', 'toi', 'bto'):
            self.assertEqual(h[k], {'nilai': None, 'alasan': 'Periode belum berjalan'})
        self.assertEqual((h['hari'], h['hp'], h['d'], h['ld'], h['sampai']), (0, 0, 0, 0, None))
        self.assertIsNone(bulanan[5]['bor']['nilai'])
        self.assertIsNotNone(bulanan[0]['bor']['nilai'])

    def test_rujuk_tanpa_tanggal_keluar_tidak_dihitung(self):
        self._ranap(_dt(2027, 1, 5), None, bed=False, unit=self.unit, status='RUJUK')
        h = kapasitas_unit(self.unit, 2027, 1)
        self.assertEqual(h['hp'], 0)
        self.assertEqual(h['tanpa_tanggal_keluar'], 1)
