"""Tes Tahap 3: benchmarking empat metode dan analisis efisiensi kegiatan."""
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.http import Http404
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    BenchmarkIndikator, ItemRAB, KegiatanProker, PelaksanaanKegiatan, ProgramIndikator,
    ProgramKerja, ValidasiDataIndikator,
)
from akreditasi.proker_services import benchmark as layanan
from akreditasi.proker_services.evaluasi import evaluasi_periode
from akreditasi.proker_services.perubahan import IsiDiubah, sidik_isi
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import make_unit, make_user


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('BM-A', 'Unit A', jenjang_proker=4)
        cls.lain = make_unit('BM-B', 'Unit B', jenjang_proker=4)
        cls.program = cls.buat_program(cls.unit, 'BM/001')
        cls.program_lain = cls.buat_program(cls.lain, 'BM/002')
        cls.kepala = make_user('bm_kepala', 'KEPALA_UNIT', unit=cls.unit)
        cls.kepala_lain = make_user('bm_kepala_b', 'KEPALA_UNIT', unit=cls.lain)
        cls.ind = cls.indikator('BM-1', cls.program, cls.program_lain)

    @staticmethod
    def buat_program(unit, nomor, status='DRAF', tahun=2027):
        return ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=unit, tahun=tahun, nomor=nomor, status=status)

    @classmethod
    def indikator(cls, kode, *program, jenis='IMU', target=80, **kw):
        ind = IndikatorMutu.objects.create(
            kode_indikator=kode, nama_indikator=f'Indikator {kode}', jenis=jenis,
            target_nilai=target, unit=cls.unit, **kw)
        for p in program:
            ProgramIndikator.objects.create(program=p, indikator=ind)
        return ind

    def catat(self, bulan, n, d=100, tahun=2027, ind=None):
        return CatatanIndikator.objects.create(
            indikator=ind or self.ind, tahun=tahun, bulan=bulan,
            nilai_numerator=n, nilai_denominator=d)

    def kunci_bulan(self, bulan):
        ValidasiDataIndikator.objects.create(
            indikator=self.ind, tahun=2027, bulan=bulan, pemicu='RUTIN', metode='REABSTRAKSI',
            nilai_numerator=50, nilai_denominator=100, populasi=10, sampel=10, sesuai=1,
            status='PERLU_KOREKSI')

    def segar(self):
        """Objek indikator tanpa cache agregat."""
        return IndikatorMutu.objects.get(pk=self.ind.pk)

    def simpan(self, metode='NASIONAL', program=None, user=None, tahun=2026, ind=None, **isi):
        return layanan.simpan_benchmark(
            program or self.program, (ind or self.ind).pk, tahun, metode,
            user or self.kepala, **isi)

    def baris(self, metode, tahun=2026, **isi):
        return BenchmarkIndikator.objects.create(
            indikator=self.ind, tahun=tahun, metode=metode, **isi)


class BacaTests(Dasar):
    def test_empat_metode_tersedia(self):
        self.assertEqual(
            [k for k, _ in BenchmarkIndikator.METODE_CHOICES],
            ['INTERNAL', 'RS_SETARA', 'NASIONAL', 'PRAKTIK_TERBAIK'])
        self.assertEqual(
            list(layanan.benchmark_indikator(self.ind, 2027)),
            ['tren_internal', 'rs_setara', 'standar', 'praktik_terbaik'])

    def test_tren_internal_tahun_lalu_kosong_none(self):
        self.catat(1, 90)
        tren = layanan.benchmark_indikator(self.segar(), 2027)['tren_internal']
        self.assertEqual(
            tren, {'rerata_ini': 90.0, 'rerata_lalu': None, 'selisih': None, 'baris': None})

    def test_tren_internal_dihitung_dan_baris_hanya_catatan(self):
        self.catat(1, 70, tahun=2026)
        self.catat(1, 90)
        baris = self.baris('INTERNAL', tahun=2027, catatan='Membaik')
        tren = layanan.benchmark_indikator(self.segar(), 2027)['tren_internal']
        self.assertEqual(
            tren, {'rerata_ini': 90.0, 'rerata_lalu': 70.0, 'selisih': 20.0, 'baris': baris})

    def test_standar_otomatis_hanya_inm(self):
        inm = self.indikator('BM-INM', jenis='NASIONAL', target=85)
        self.assertEqual(
            layanan.benchmark_indikator(inm, 2027)['standar'],
            {'nilai': Decimal('85'), 'sumber': '', 'catatan': '', 'otomatis': True,
             'baris': None})
        self.assertIsNone(layanan.benchmark_indikator(self.ind, 2027)['standar'])

    def test_standar_baris_nasional_mengalahkan_target_inm(self):
        inm = self.indikator('BM-INM', self.program, jenis='INM', target=85)
        baris, _ = self.simpan(ind=inm, nilai='90', sumber='Profil Mutu Nasional')
        self.assertEqual(
            layanan.benchmark_indikator(inm, 2026)['standar'],
            {'nilai': Decimal('90'), 'sumber': 'Profil Mutu Nasional', 'catatan': '',
             'otomatis': False, 'baris': baris})

    def test_baris_nasional_tanpa_nilai(self):
        inm = self.indikator('BM-INM', self.program, jenis='INM', target=85)
        for ind, nilai, otomatis in ((inm, Decimal('85'), True), (self.ind, None, False)):
            with self.subTest(ind=ind.kode_indikator):
                baris, _ = self.simpan(ind=ind, sumber='Profil', catatan='Belum terbit')
                self.assertEqual(
                    layanan.benchmark_indikator(ind, 2026)['standar'],
                    {'nilai': nilai, 'sumber': 'Profil', 'catatan': 'Belum terbit',
                     'otomatis': otomatis, 'baris': baris})

    def test_tren_internal_sama_dengan_lampu_tanpa_bulan_dikunci(self):
        self.catat(1, 50)
        self.catat(2, 90)
        self.kunci_bulan(1)
        tren = layanan.benchmark_indikator(self.segar(), 2027)['tren_internal']
        self.assertEqual(tren['rerata_ini'], 90.0)
        self.assertEqual(
            tren['rerata_ini'], evaluasi_periode(self.segar(), 2027, 'tahunan')['capaian'])

    def test_rs_setara_dan_praktik_terbaik_hanya_tahun_itu(self):
        b = self.baris('RS_SETARA', label_anonim='RS Pembanding B', nilai=70)
        a = self.baris('RS_SETARA', label_anonim='RS Pembanding A', nilai=75)
        self.baris('RS_SETARA', tahun=2027, label_anonim='RS Pembanding A', nilai=60)
        praktik = self.baris('PRAKTIK_TERBAIK', catatan='Visite pagi', sumber='Jurnal')
        hasil = layanan.benchmark_indikator(self.ind, 2026)
        self.assertEqual(hasil['rs_setara'], [a, b])
        self.assertEqual(hasil['praktik_terbaik'], praktik)
        self.assertIsNone(layanan.benchmark_indikator(self.ind, 2027)['praktik_terbaik'])

    def test_benchmark_per_indikator_tahun_tanpa_program(self):
        self.simpan('RS_SETARA', label_anonim='RS Pembanding A', nilai='75')
        self.assertNotIn('program', [f.name for f in BenchmarkIndikator._meta.fields])
        dari = [
            layanan.benchmark_indikator(p.indikator.get().indikator, 2026)['rs_setara']
            for p in (self.program, self.program_lain)]
        self.assertEqual(dari[0], dari[1])
        self.assertEqual(len(dari[0]), 1)


class SimpanTests(Dasar):
    def log(self):
        return AuditLog.objects.filter(model_name='BenchmarkIndikator').order_by('pk')

    def test_label_anonim_tidak_memuat_nama_rs(self):
        for label in ('RS Harapan Kita', 'RS Pembanding AA', 'rs pembanding a', ''):
            with self.subTest(label=label), self.assertRaises(layanan.BenchmarkDitolak):
                self.simpan('RS_SETARA', label_anonim=label, nilai='70')
        with self.assertRaises(layanan.BenchmarkDitolak):
            self.simpan('NASIONAL', label_anonim='RS Pembanding A', nilai='70')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.baris('RS_SETARA', label_anonim='RS Harapan Kita')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.baris('NASIONAL', label_anonim='RS Harapan Kita')
        self.assertFalse(BenchmarkIndikator.objects.exists())

    def test_unik_per_metode_kecuali_rs_setara_beda_label(self):
        self.baris('NASIONAL', nilai=1)
        self.baris('RS_SETARA', label_anonim='RS Pembanding A')
        self.baris('RS_SETARA', label_anonim='RS Pembanding B')
        for metode, label in (('NASIONAL', ''), ('RS_SETARA', 'RS Pembanding A')):
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.baris(metode, label_anonim=label)

    def test_kirim_ulang_identik_tidak_menggandakan(self):
        pertama, berubah = self.simpan(nilai='90', sumber=' Profil ')
        kedua, berubah_lagi = self.simpan(nilai='90.00', sumber='Profil', sidik='')
        self.assertEqual((berubah, berubah_lagi), (True, False))
        self.assertEqual(kedua.pk, pertama.pk)
        self.assertEqual(BenchmarkIndikator.objects.count(), 1)
        self.assertEqual(self.log().count(), 1)

    def test_audit_mencatat_nilai_lama_dan_baru(self):
        self.simpan(nilai='90')
        baris, _ = self.simpan(nilai='95')
        log = self.log().last()
        self.assertEqual((log.aksi, log.user), ('UPDATE', self.kepala))
        self.assertIn('Nilai: 90.00 -> 95', log.detail)
        self.assertTrue(log.object_repr.endswith(f'(#{baris.pk})'))
        self.assertLessEqual(len(log.object_repr), 250)

    def test_dua_orang_menyimpan_tidak_saling_timpa(self):
        baris, _ = self.simpan(nilai='90')
        dimuat = sidik_isi(BenchmarkIndikator.objects.get(pk=baris.pk), layanan.KOLOM_ISIAN)
        self.simpan(nilai='95', program=self.program_lain, user=self.kepala_lain, sidik=dimuat)
        with self.assertRaisesMessage(IsiDiubah, 'bm_kepala_b'):
            self.simpan(nilai='70', sidik=dimuat)
        # Formulir kosong yang dimuat sebelum barisnya ada juga ditolak.
        with self.assertRaises(IsiDiubah):
            self.simpan(nilai='70', sidik='')
        baris.refresh_from_db()
        self.assertEqual(baris.nilai, Decimal('95'))

    def test_nilai_tidak_sah_ditolak_dengan_kalimat(self):
        besar = self.indikator('BM-R', self.program, tipe_pengukuran='rate_absolut')
        for ind, nilai, pesan in (
                (besar, '10000000000', 'terlalu besar'), (besar, '1e30', 'terlalu besar'),
                (besar, '-1', 'negatif'), (besar, 'NaN', 'berupa angka'),
                (besar, 'abc', 'berupa angka'), (besar, '1.234', 'dua angka'),
                (self.ind, '101', 'antara 0 dan 100')):
            with self.subTest(nilai=nilai), self.assertRaisesMessage(
                    layanan.BenchmarkDitolak, pesan):
                self.simpan(ind=ind, nilai=nilai)
        self.assertFalse(BenchmarkIndikator.objects.exists())
        self.assertEqual(self.simpan(ind=besar, nilai='9999999999.99')[0].nilai,
                         Decimal('9999999999.99'))

    def test_isian_kosong(self):
        with self.assertRaisesMessage(layanan.BenchmarkDitolak, 'minimal salah satu'):
            self.simpan(nilai='', sumber='  ', catatan=None)
        baris, _ = self.simpan(nilai='', sumber='Jurnal', metode='PRAKTIK_TERBAIK')
        baris.refresh_from_db()
        self.assertIsNone(baris.nilai)

    def test_tahun_harus_tahun_data_program(self):
        baris, _ = self.simpan(nilai='90')
        baru = self.buat_program(self.unit, 'BM/003', tahun=2028)
        ProgramIndikator.objects.create(program=baru, indikator=self.ind)
        with self.assertRaisesMessage(layanan.BenchmarkDitolak, '2027'):
            self.simpan(program=baru, nilai='10')
        with self.assertRaisesMessage(layanan.BenchmarkDitolak, '2026'):
            self.simpan(tahun=2027, nilai='10')
        with self.assertRaises(layanan.BenchmarkDitolak):
            layanan.hapus_benchmark(baru, baris, self.kepala)
        baris.refresh_from_db()
        self.assertEqual(baris.nilai, Decimal('90'))

    def test_dua_orang_menambah_baris_yang_sama(self):
        self.simpan('RS_SETARA', label_anonim='RS Pembanding A', nilai='70',
                    program=self.program_lain, user=self.kepala_lain)
        with self.assertRaisesMessage(IsiDiubah, 'sudah ditambahkan oleh bm_kepala_b') as galat:
            self.simpan('RS_SETARA', label_anonim='RS Pembanding A', nilai='60', sidik='')
        self.assertIn('huruf lain', str(galat.exception))
        self.simpan(nilai='70', program=self.program_lain, user=self.kepala_lain)
        with self.assertRaisesMessage(IsiDiubah, 'sudah ditambahkan oleh bm_kepala_b') as galat:
            self.simpan(nilai='60', sidik='')
        self.assertNotIn('huruf lain', str(galat.exception))

    def test_internal_hanya_catatan(self):
        with self.assertRaisesMessage(layanan.BenchmarkDitolak, 'catatan'):
            self.simpan('INTERNAL', nilai='5', catatan='Membaik')
        self.assertIsNone(self.simpan('INTERNAL', nilai='', catatan='Membaik')[0].nilai)

    def test_metode_dan_tahun_tidak_dikenal(self):
        for isi in ({'metode': 'LAIN'}, {'tahun': 'x'}, {'tahun': 99999}, {'tahun': ''}):
            with self.subTest(**isi), self.assertRaises(layanan.BenchmarkDitolak):
                self.simpan(nilai='1', **isi)

    def test_indikator_program_lain_404(self):
        asing = self.indikator('BM-X', self.program_lain)
        ditolak = self.indikator('BM-T', self.program)
        ProgramIndikator.objects.filter(indikator=ditolak).update(status_penetapan='DITOLAK')
        for pk in (asing.pk, ditolak.pk, 999999, 'abc', ''):
            with self.subTest(pk=pk), self.assertRaises(Http404):
                layanan.simpan_benchmark(
                    self.program, pk, 2026, 'NASIONAL', self.kepala, nilai='1')
        self.assertFalse(BenchmarkIndikator.objects.exists())

    def test_hanya_penyunting_program_yang_masih_bisa_disunting(self):
        with self.assertRaises(layanan.BenchmarkDitolak):
            self.simpan(user=self.kepala_lain, nilai='1')
        # Status dibaca ulang di bawah kunci, bukan dari objek yang dipegang pemanggil.
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DITETAPKAN')
        with self.assertRaises(layanan.BenchmarkDitolak):
            self.simpan(nilai='1')
        self.assertFalse(BenchmarkIndikator.objects.exists())


class HapusTests(Dasar):
    def hapus(self, baris, user=None, program=None, **kw):
        return layanan.hapus_benchmark(
            program or self.program, baris, user or self.kepala, **kw)

    def test_hapus_mencatat_nilai_lama(self):
        baris, _ = self.simpan(nilai='90', sumber='Profil')
        pk = baris.pk
        baris.refresh_from_db()
        self.hapus(baris, sidik=sidik_isi(baris, layanan.KOLOM_ISIAN))
        self.assertFalse(BenchmarkIndikator.objects.exists())
        log = AuditLog.objects.filter(model_name='BenchmarkIndikator').order_by('pk').last()
        self.assertEqual((log.aksi, log.user), ('DELETE', self.kepala))
        self.assertIn('Nilai: 90.00 -> -', log.detail)
        self.assertIn('Sumber: Profil -> -', log.detail)
        self.assertTrue(log.object_repr.endswith(f'(#{pk})'))

    def test_hapus_ditolak(self):
        baris, _ = self.simpan(nilai='90')
        dimuat = sidik_isi(BenchmarkIndikator.objects.get(pk=baris.pk), layanan.KOLOM_ISIAN)
        self.simpan(nilai='95')
        with self.assertRaises(IsiDiubah):
            self.hapus(baris, sidik=dimuat)
        with self.assertRaises(layanan.BenchmarkDitolak):
            self.hapus(baris, user=self.kepala_lain)
        asing = self.indikator('BM-X', self.program_lain)
        milik_lain = BenchmarkIndikator.objects.create(
            indikator=asing, tahun=2026, metode='NASIONAL', nilai=1)
        with self.assertRaises(Http404):
            self.hapus(milik_lain)
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DITETAPKAN')
        with self.assertRaises(layanan.BenchmarkDitolak):
            self.hapus(baris)
        self.assertEqual(BenchmarkIndikator.objects.count(), 2)

    def test_formulir_basi_atas_baris_terhapus_ditolak(self):
        baris, _ = self.simpan(nilai='90')
        dimuat = sidik_isi(BenchmarkIndikator.objects.get(pk=baris.pk), layanan.KOLOM_ISIAN)
        salinan = BenchmarkIndikator.objects.get(pk=baris.pk)
        self.hapus(baris)
        with self.assertRaisesMessage(IsiDiubah, 'sudah dihapus'):
            self.simpan(nilai='95', sidik=dimuat)
        with self.assertRaisesMessage(layanan.BenchmarkDitolak, 'sudah dihapus'):
            self.hapus(salinan)
        self.assertFalse(BenchmarkIndikator.objects.exists())


class EfisiensiTests(Dasar):
    def kegiatan(self, jadwal=(3, 5), rab=500000, ind=True):
        kegiatan = KegiatanProker.objects.create(
            program=self.program, rincian='Pelatihan', jadwal_bulan=list(jadwal),
            program_indikator=self.program.indikator.get(indikator=self.ind) if ind else None)
        if rab is not None:
            ItemRAB.objects.create(
                kegiatan=kegiatan, uraian='Konsumsi', volume=1, satuan='paket', harga_satuan=rab)
        return kegiatan

    def realisasi(self, kegiatan, bulan, biaya):
        PelaksanaanKegiatan.objects.create(
            kegiatan=kegiatan, bulan=bulan, status='DILAKUKAN', tanggal=date(2027, bulan, 1),
            realisasi_biaya=biaya)

    def test_efisiensi_rasio(self):
        kegiatan = self.kegiatan()
        self.realisasi(kegiatan, 3, 200000)
        self.realisasi(kegiatan, 5, 250000)
        hasil = layanan.efisiensi_kegiatan(kegiatan)
        self.assertEqual(
            (hasil['rab'], hasil['realisasi'], hasil['rasio']),
            (Decimal('500000'), Decimal('450000'), 0.9))

    def test_rasio_rab_nol_none(self):
        for rab in (None, 0):
            kegiatan = self.kegiatan(rab=rab)
            self.realisasi(kegiatan, 3, 1000)
            hasil = layanan.efisiensi_kegiatan(kegiatan)
            self.assertEqual((hasil['rab'], hasil['rasio']), (Decimal('0'), None))

    def test_capaian_sebelum_dan_sesudah_jadwal(self):
        for bulan, n, d in ((1, 10, 20), (2, 60, 80), (3, 1, 100), (5, 1, 100), (6, 90, 100)):
            self.catat(bulan, n, d)
        self.catat(1, 1, tahun=2026)
        kegiatan = self.kegiatan(jadwal=[5, 3])
        self.realisasi(kegiatan, 3, 1000)
        hasil = layanan.efisiensi_kegiatan(kegiatan)
        self.assertEqual((hasil['capaian_sebelum'], hasil['capaian_sesudah']), (70.0, 90.0))

    def test_bulan_dikunci_validasi_tidak_dihitung(self):
        self.catat(1, 50)
        self.catat(2, 90)
        self.kunci_bulan(1)
        kegiatan = self.kegiatan(jadwal=[3])
        self.realisasi(kegiatan, 3, 1000)
        hasil = layanan.efisiensi_kegiatan(kegiatan)
        self.assertEqual(hasil['capaian_sebelum'], 90.0)

    def test_tanpa_realisasi_capaian_none(self):
        self.catat(1, 50)
        self.catat(12, 90)
        hasil = layanan.efisiensi_kegiatan(self.kegiatan(jadwal=[3]))
        self.assertEqual(
            (hasil['bulan_dilakukan'], hasil['capaian_sebelum'], hasil['capaian_sesudah']),
            (0, None, None))

    def test_tepi_jadwal_januari_dan_desember(self):
        self.catat(1, 50)
        self.catat(12, 90)
        for bulan, harapan in ((1, (None, 90.0)), (12, (50.0, None))):
            with self.subTest(bulan=bulan):
                kegiatan = self.kegiatan(jadwal=[bulan])
                self.realisasi(kegiatan, bulan, 1000)
                hasil = layanan.efisiensi_kegiatan(kegiatan)
                self.assertEqual(
                    (hasil['capaian_sebelum'], hasil['capaian_sesudah']), harapan)

    def test_efisiensi_program_sama_dan_kueri_tetap(self):
        self.catat(1, 50)
        self.catat(6, 90)

        def ukur():
            with CaptureQueriesContext(connection) as kueri:
                hasil = layanan.efisiensi_program(
                    ProgramKerja.objects.get(pk=self.program.pk))
            return hasil, len(kueri)

        pertama = self.kegiatan(jadwal=[3])
        self.realisasi(pertama, 3, 1000)
        satu, kueri_satu = ukur()
        self.assertEqual(satu, [(pertama, layanan.efisiensi_kegiatan(pertama))])
        for n in range(5):
            ind = self.indikator(f'BM-E{n}', self.program)
            self.catat(1, 40, ind=ind)
            lain = KegiatanProker.objects.create(
                program=self.program, jadwal_bulan=[3],
                program_indikator=self.program.indikator.get(indikator=ind))
            self.realisasi(lain, 3, 1000)
        tanpa = self.kegiatan(ind=False, rab=None)
        banyak, kueri_banyak = ukur()
        self.assertEqual(len(banyak), 7)
        self.assertEqual(kueri_banyak, kueri_satu)
        for kegiatan, hasil in banyak:
            self.assertEqual(hasil, layanan.efisiensi_kegiatan(kegiatan))
        self.assertEqual(banyak[-1][0], tanpa)

    def test_tanpa_data_tanpa_indikator_tanpa_jadwal_none(self):
        self.catat(3, 50)
        for kegiatan in (self.kegiatan(jadwal=[3]), self.kegiatan(ind=False),
                         self.kegiatan(jadwal=[])):
            hasil = layanan.efisiensi_kegiatan(kegiatan)
            self.assertEqual(
                (hasil['capaian_sebelum'], hasil['capaian_sesudah'], hasil['rasio']),
                (None, None, 0.0))
