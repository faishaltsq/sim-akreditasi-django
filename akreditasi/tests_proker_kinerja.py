"""Tes penilaian kinerja unit dan bidang (Tahap 10)."""
import datetime as dt
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from akreditasi.models import UnitKerja
from akreditasi.proker_models import (
    BuktiProker, CapaianTahunanManual, KegiatanProker, PelaksanaanKegiatan, ProgramIndikator,
    ProgramKerja, ValidasiDataIndikator,
)
from akreditasi.proker_services import kinerja
from akreditasi.proker_services.program import buat_program
from akreditasi.proker_services.struktur import cakupan_ids, peta_cakupan
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan
from akreditasi.tests_utils import make_unit, make_user

TAHUN = 2027
HARI_INI = dt.date(TAHUN, 4, 15)  # Januari sampai Maret sudah lewat; April belum


def waktu(bulan, hari, jam=8):
    return timezone.make_aware(dt.datetime(TAHUN, bulan, hari, jam))


class Dasar(TestCase):
    def setUp(self):
        patcher = mock.patch('django.utils.timezone.localdate', return_value=HARI_INI)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.l1 = make_unit('K73-DIR', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('K73-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('K73-IRIN', 'Instalasi', level=3, jenjang_proker=3,
                            induk_proker=self.l2)
        self.l4 = self.unit_bangsal('K73-B1')
        self.admin = make_user('adm_k73', 'ADMIN_RS')
        self.program = self.buat(self.l4)

    def unit_bangsal(self, kode, **kwargs):
        return make_unit(kode, f'Bangsal {kode}', level=4, jenjang_proker=4,
                         induk_proker=self.l3, **kwargs)

    def buat(self, unit, status='DISETUJUI'):
        program = buat_program(unit, TAHUN, self.admin)
        ProgramKerja.objects.filter(pk=program.pk).update(status=status)
        program.status = status
        return program

    def indikator(self, kode, n=None, d=100, *, program=None, target=100,
                  status='DISETUJUI', bulan=1):
        program = program or self.program
        ind = IndikatorMutu.objects.create(
            nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=program.unit,
            jenis='IMU', target_nilai=target)
        ProgramIndikator.objects.create(program=program, indikator=ind, status_penetapan=status)
        if n is not None:
            CatatanIndikator.objects.create(
                indikator=ind, tahun=TAHUN, bulan=bulan, nilai_numerator=n, nilai_denominator=d)
        return ind

    def kegiatan(self, jadwal, *, program=None, dilakukan=(), tidak=(), lengkap=()):
        program = program or self.program
        kegiatan = KegiatanProker.objects.create(
            program=program, rincian='Kegiatan uji', jadwal_bulan=list(jadwal))
        for bulan in (*dilakukan, *tidak):
            p = PelaksanaanKegiatan.objects.create(
                kegiatan=kegiatan, bulan=bulan,
                status='DILAKUKAN' if bulan in dilakukan else 'TIDAK_DILAKUKAN',
                alasan='' if bulan in dilakukan else 'Alasan uji tidak dilakukan')
            if bulan in lengkap:
                for jenis in ('UNDANGAN', 'ABSENSI', 'MATERI', 'NOTULEN'):
                    BuktiProker.objects.create(jenis=jenis, nama=jenis, pelaksanaan=p)
        return kegiatan

    def insiden(self, *, unit=None, jam_lapor=1, grading='', selesai=None, jenis='KTD',
                diketahui=True, tahun=TAHUN, grading_at=None, status='DILAPORKAN'):
        diketahui_at = waktu(1, 5)
        return InsidenKeselamatan.objects.create(
            unit=unit or self.l4, tanggal_kejadian=dt.date(tahun, 1, 5), jenis_insiden=jenis,
            tingkat_keparahan='MINOR', lokasi_kejadian='x', deskripsi_kejadian='x',
            diketahui_at=diketahui_at if diketahui else None,
            dilaporkan_at=diketahui_at + dt.timedelta(hours=jam_lapor), grading=grading,
            grading_at=grading_at or (waktu(1, 6) if grading else None),
            investigasi_selesai_at=selesai, status_investigasi=status)

    def skor(self, program=None):
        return kinerja.skor_kinerja(program or self.program)


class AturanTests(Dasar):
    def test_bobot_40_30_15_15_jumlah_100(self):
        self.assertEqual(
            kinerja.BOBOT, {'indikator': 40, 'kegiatan': 30, 'insiden': 15, 'uang': 15})
        self.assertEqual(sum(kinerja.BOBOT.values()), 100)

    def test_batas_kategori(self):
        nilai = (0, 50, 50.5, 51, 85, 85.5, 86, 100)
        self.assertEqual([kinerja.kategori(n) for n in nilai], [
            'BURUK', 'BURUK', 'BAIK', 'BAIK', 'BAIK', 'SANGAT_BAIK', 'SANGAT_BAIK',
            'SANGAT_BAIK'])

    def test_kategori_dinilai_dari_skor_yang_dibulatkan(self):
        self.indikator('K-BULAT', 2126, 2500)  # 85,04 tampil 85,0
        hasil = self.skor()
        self.assertEqual((hasil['skor'], hasil['kategori']), (85.0, 'BAIK'))


class SkorTests(Dasar):
    def test_skor_semua_komponen(self):
        self.indikator('K-80', 80)
        self.kegiatan([1, 2], dilakukan=(1, 2), lengkap=(1,))
        self.insiden()
        hasil = self.skor()
        self.assertEqual(
            {k: v['nilai'] for k, v in hasil['komponen'].items()},
            {'indikator': 80.0, 'kegiatan': 100.0, 'insiden': 100.0, 'uang': 50.0})
        self.assertEqual((hasil['skor'], hasil['kategori']), (84.5, 'BAIK'))
        self.assertEqual(hasil['bobot_terpakai'], kinerja.BOBOT)

    def test_komponen_tanpa_data_dikeluarkan_dan_dinormalkan(self):
        self.kegiatan([1], dilakukan=(1,), lengkap=(1,))
        self.insiden()
        hasil = self.skor()
        self.assertIsNone(hasil['komponen']['indikator']['nilai'])
        self.assertTrue(hasil['komponen']['indikator']['alasan'])
        self.assertEqual((hasil['skor'], hasil['kategori']), (100.0, 'SANGAT_BAIK'))
        self.assertEqual(
            hasil['bobot_terpakai'], {'kegiatan': 50.0, 'insiden': 25.0, 'uang': 25.0})

    def test_semua_komponen_kosong(self):
        hasil = self.skor()
        self.assertEqual(
            (hasil['skor'], hasil['kategori'], hasil['bobot_terpakai']), (None, None, {}))
        for komponen in hasil['komponen'].values():
            self.assertIsNone(komponen['nilai'])
            self.assertTrue(komponen['alasan'])

    def test_nol_bukan_tanpa_data(self):
        self.kegiatan([1, 2])
        hasil = self.skor()
        self.assertEqual(hasil['komponen']['kegiatan']['nilai'], 0.0)
        self.assertEqual(hasil['komponen']['kegiatan']['alasan'], '')
        self.assertEqual(hasil['komponen']['uang']['nilai'], 0.0)  # sudah jatuh tempo (C2)
        self.assertEqual((hasil['skor'], hasil['kategori']), (0.0, 'BURUK'))


class PersetujuanTests(Dasar):
    def status(self, status, revisi=0):
        ProgramKerja.objects.filter(pk=self.program.pk).update(status=status, revisi=revisi)
        self.program.refresh_from_db()

    def test_draf_tidak_punya_skor_tetapi_komponennya_tampil(self):
        self.indikator('K-80', 80)
        self.kegiatan([1, 2])
        for status in ('DRAF', 'DIAJUKAN', 'DIREVIEW'):
            self.status(status)
            hasil = self.skor()
            self.assertEqual(
                (hasil['skor'], hasil['kategori'], hasil['bobot_terpakai']), (None, None, {}))
            self.assertEqual(
                hasil['alasan'], 'Program belum disetujui, jadi kinerja belum dinilai.')
            self.assertEqual(
                [hasil['komponen'][k]['nilai'] for k in ('indikator', 'kegiatan', 'uang')],
                [80.0, 0.0, 0.0])

    def test_membuka_revisi_tidak_mengubah_skor(self):
        self.indikator('K-80', 80)
        self.kegiatan([1, 2])
        self.status('DITETAPKAN')
        sebelum = self.skor()
        self.assertEqual(sebelum['alasan'], '')
        self.assertIsNotNone(sebelum['skor'])
        self.status('DRAF', revisi=1)
        self.assertEqual(self.skor(), sebelum)

    def test_alasan_bila_semua_komponen_kosong(self):
        self.assertEqual(
            self.skor()['alasan'], 'Skor belum dapat dihitung dari data yang ada.')

    def test_uang_nol_bila_kegiatan_jatuh_tempo_belum_dilakukan(self):
        self.indikator('K-100', 100)
        kegiatan = self.kegiatan([1, 2, 3])
        self.kegiatan([1, 2, 3])
        nol = self.skor()
        uang = nol['komponen']['uang']
        self.assertEqual((uang['nilai'], uang['total']), (0.0, 0))
        self.assertIn('0 dari 0 dilakukan', uang['alasan'])
        PelaksanaanKegiatan.objects.create(kegiatan=kegiatan, bulan=1, status='DILAKUKAN')
        self.assertLess(nol['skor'], self.skor()['skor'])

    def test_uang_kosong_bila_belum_ada_yang_jatuh_tempo(self):
        self.kegiatan([5, 6])
        self.assertIsNone(kinerja.komp_uang(self.program))


class PembulatanTests(Dasar):
    def test_setengah_dibulatkan_ke_atas(self):
        ind = self.indikator('K-SETENGAH', 1001, 2000)
        hasil = self.skor()
        self.assertEqual(
            (hasil['skor'], hasil['kategori'], hasil['komponen']['indikator']['nilai']),
            (50.1, 'BAIK', 50.1))
        CatatanIndikator.objects.filter(indikator=ind).update(nilai_numerator=1701)
        hasil = self.skor()
        self.assertEqual((hasil['skor'], hasil['kategori']), (85.1, 'SANGAT_BAIK'))

    def test_rerata_turunan_dibulatkan_sama(self):
        induk = self.buat(self.l3)
        self.indikator('K-A', 50)
        lain = self.buat(self.unit_bangsal('K73-B2'))
        self.indikator('K-B', 501, 1000, program=lain)  # rerata 50,05
        hasil = kinerja.skor_rollup(induk)
        self.assertEqual((hasil['skor'], hasil['kategori']), (50.1, 'BAIK'))


class TenggatTests(Dasar):
    def test_investigasi_memakai_waktu_sekarang_atau_akhir_hari_ini(self):
        self.insiden(grading='BIRU')  # tenggat 13 Januari pukul 08.00

        def dinilai(hari_ini=None):
            hasil = kinerja.skor_kinerja(self.program, hari_ini)
            return hasil['komponen']['insiden']['investigasi_dinilai']

        for jam, harapan in ((7, 0), (9, 1)):
            with mock.patch('django.utils.timezone.now', return_value=waktu(1, 13, jam)):
                self.assertEqual(dinilai(), harapan)
        self.assertEqual(dinilai(dt.date(TAHUN, 1, 12)), 0)
        self.assertEqual(dinilai(dt.date(TAHUN, 1, 13)), 1)


class KomponenTests(Dasar):
    def test_indikator_dibatasi_100(self):
        self.indikator('K-120', 96, target=80)  # pencapaian 120
        self.indikator('K-60', 60)
        self.assertEqual(kinerja.komp_indikator(self.program), 80.0)

    def test_indikator_sama_dengan_tahap_9(self):
        """Usulan ikut; ditolak, bulan terkunci, dan angka manual tidak."""
        self.indikator('K-USUL', 60, status='USULAN')
        self.indikator('K-TOLAK', 0, status='DITOLAK')
        kunci = self.indikator('K-KUNCI', 10)
        ValidasiDataIndikator.objects.create(
            indikator=kunci, tahun=TAHUN, bulan=1, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')
        manual = self.indikator('K-MANUAL')
        CapaianTahunanManual.objects.create(
            indikator=manual, tahun=TAHUN, nilai=10, sumber='Laporan lama')
        komponen = self.skor()['komponen']['indikator']
        self.assertEqual(
            (komponen['nilai'], komponen['dinilai'], komponen['total']), (60.0, 1, 3))

    def test_kegiatan_hanya_bulan_yang_sudah_lewat(self):
        self.kegiatan([1, 2, 3, 4, 5], dilakukan=(1, 4), tidak=(2,))
        PelaksanaanKegiatan.objects.filter(bulan=1).update(waktu=waktu(4, 1))  # dicatat terlambat
        komponen = self.skor()['komponen']['kegiatan']
        self.assertEqual((komponen['dilakukan'], komponen['terjadwal']), (1, 3))
        self.assertEqual(komponen['nilai'], 33.3)
        self.assertAlmostEqual(kinerja.komp_kegiatan(self.program, HARI_INI), 100 / 3)
        self.assertEqual(kinerja.komp_kegiatan(self.program, dt.date(TAHUN, 5, 1)), 50.0)
        self.assertIsNone(kinerja.komp_kegiatan(self.program, dt.date(TAHUN, 1, 31)))

    def test_uang_dari_kegiatan_yang_dilakukan(self):
        self.kegiatan([1, 2, 3], dilakukan=(1, 2), tidak=(3,), lengkap=(2,))
        self.assertEqual(kinerja.komp_uang(self.program), 50.0)
        komponen = self.skor()['komponen']['uang']
        self.assertEqual((komponen['lengkap'], komponen['total']), (1, 2))

    def test_insiden_rerata_ketepatan_lapor_dan_investigasi(self):
        self.insiden(jam_lapor=48, grading='BIRU', selesai=waktu(1, 8), status='SELESAI')
        self.insiden(jam_lapor=49, grading='BIRU')  # investigasi lewat tenggat
        self.insiden(diketahui=False, grading='BIRU', selesai=waktu(3, 1), status='SELESAI')
        # Tidak dapat dinilai investigasinya: belum jatuh tempo, data lama, belum di-grading.
        self.insiden(grading='MERAH', grading_at=waktu(4, 1))
        self.insiden(grading='BIRU', status='SELESAI')
        self.insiden(unit=self.unit_bangsal('K73-LAIN'))  # di luar cakupan
        self.insiden(jenis='KEJADIAN_LAIN', jam_lapor=99)
        self.insiden(tahun=TAHUN - 1, jam_lapor=99)
        komponen = kinerja.skor_kinerja(self.program, HARI_INI)['komponen']['insiden']
        self.assertEqual(komponen['total'], 5)
        self.assertEqual((komponen['lapor_tepat'], komponen['lapor_dinilai']), (3, 4))
        self.assertEqual(
            (komponen['investigasi_tepat'], komponen['investigasi_dinilai']), (1, 3))
        self.assertEqual(komponen['nilai'], 54.2)  # (75 + 33,33) / 2
        self.assertAlmostEqual(
            kinerja.komp_insiden(self.l4, TAHUN, HARI_INI), (75 + 100 / 3) / 2)

    def test_insiden_satu_sisi_saja_dan_unit_induk(self):
        self.insiden(jam_lapor=72)
        self.assertEqual(kinerja.komp_insiden(self.l4, TAHUN), 0.0)
        self.assertEqual(kinerja.komp_insiden(self.l3, TAHUN), 0.0)
        self.assertIsNone(kinerja.komp_insiden(self.l4, TAHUN - 1))


class RollupTests(Dasar):
    def setUp(self):
        super().setUp()
        self.induk = self.buat(self.l3)

    def anak(self, kode, capaian=None, **kwargs):
        program = self.buat(self.unit_bangsal(kode, **kwargs))
        if capaian is not None:
            self.indikator(f'I-{kode}', capaian, program=program)
        return program

    def test_rollup_rerata_turunan(self):
        self.indikator('K-90', 90)
        self.anak('K73-B2', 60)
        self.anak('K73-KOSONG')
        self.anak('K73-MATI', 0, is_active=False)
        self.unit_bangsal('K73-TANPA')
        draf = self.buat(self.unit_bangsal('K73-DRAF'), status='DRAF')
        self.indikator('I-DRAF', 0, program=draf)
        self.indikator('K-INDUK', 10, program=self.induk)  # skor sendiri tidak ikut
        hasil = kinerja.skor_rollup(self.induk)
        self.assertEqual((hasil['skor'], hasil['kategori']), (75.0, 'BAIK'))
        self.assertEqual(
            (hasil['jumlah_unit'], hasil['berskor'], hasil['tanpa_skor'],
             hasil['tanpa_program']), (5, 2, 2, 1))
        self.assertEqual(
            {(u['unit'].code, u['skor']) for u in hasil['per_unit']},
            {('K73-B1', 90.0), ('K73-B2', 60.0), ('K73-KOSONG', None), ('K73-TANPA', None),
             ('K73-DRAF', None)})

    def test_insiden_unit_nonaktif_tidak_ikut(self):
        self.insiden(unit=self.unit_bangsal('K73-MATI', is_active=False), jam_lapor=72)
        self.assertIsNone(kinerja.komp_insiden(self.l3, TAHUN, HARI_INI))
        self.assertEqual(self.skor(self.induk)['komponen']['insiden']['total'], 0)

    def test_rollup_tanpa_turunan_berskor(self):
        hasil = kinerja.skor_rollup(self.induk)
        self.assertEqual((hasil['skor'], hasil['kategori'], hasil['berskor']), (None, None, 0))
        self.assertIsNone(kinerja.skor_rollup(self.program)['skor'])

    def test_unit_dengan_dua_program_dihitung_sekali(self):
        self.indikator('K-90', 90)
        kedua = ProgramKerja.objects.create(
            jenis='PRG_INST', unit=self.l4, tahun=TAHUN, nomor='K73-KEDUA', status='DISETUJUI')
        self.indikator('K-70', 70, program=kedua)
        self.anak('K73-B2', 60)
        self.assertEqual(kinerja.skor_rollup(self.induk)['skor'], 70.0)  # (80 + 60) / 2

    def test_skor_massal_sama_dengan_satu_per_satu(self):
        self.indikator('K-90', 90)
        self.kegiatan([1], dilakukan=(1,))
        self.insiden(jam_lapor=72)
        lain = self.anak('K73-B2', 60)
        semua = kinerja.skor_massal([self.program, lain, self.induk])
        for program in (self.program, lain, self.induk):
            self.assertEqual(semua[program.pk], kinerja.skor_kinerja(program))

    def test_program_seunit_tidak_berbagi_pembulatan_insiden(self):
        # Insiden 33,333 (tampil 33,3): skor 80,0509 menjadi 80,0418 bila yang dipakai bulat.
        kedua = ProgramKerja.objects.create(
            jenis='PRG_INST', unit=self.l4, tahun=TAHUN, nomor='K73-KEDUA', status='DISETUJUI')
        self.indikator('K-A', 9757, 10000)
        self.indikator('K-B', 9757, 10000, program=kedua)
        for jam in (1, 72, 72):
            self.insiden(jam_lapor=jam)
        semua = kinerja.skor_massal([self.program, kedua])
        self.assertEqual(
            [semua[self.program.pk]['skor'], semua[kedua.pk]['skor']], [80.1, 80.1])

    def test_jumlah_kueri_rollup_tetap(self):
        def isi(kode):
            program = self.anak(kode, 60)
            self.kegiatan([1, 2], program=program, dilakukan=(1,), lengkap=(1,))
            self.insiden(unit=program.unit)

        def hitung():
            with CaptureQueriesContext(connection) as kueri:
                hasil = kinerja.skor_rollup(self.induk)
            return hasil['berskor'], len(kueri)

        isi('K73-Q1')
        satu = hitung()
        for n in range(2, 13):
            isi(f'K73-Q{n}')
        banyak = hitung()
        self.assertEqual((satu[0], banyak[0]), (1, 12))
        self.assertEqual(satu[1], banyak[1])
        self.assertLessEqual(banyak[1], 12)


class CakupanTests(Dasar):
    def test_turunan_lewat_induk_perencanaan_dan_organisasi(self):
        anak = make_unit('K73-ORG', 'Ruang', level=5, parent=self.l4)
        peta = peta_cakupan([self.l3.pk, self.l4.pk])
        self.assertEqual(peta[self.l4.pk], {self.l4.pk, anak.pk})
        self.assertEqual(peta[self.l3.pk], {self.l3.pk, self.l4.pk, anak.pk})

    def test_siklus_berhenti(self):
        # Tanpa induk perencanaan, instalasi mengikuti parent-nya: bersama bangsal jadi siklus.
        UnitKerja.objects.filter(pk=self.l3.pk).update(parent=self.l4, induk_proker=None)
        self.assertEqual(peta_cakupan([self.l3.pk])[self.l3.pk], {self.l3.pk, self.l4.pk})
        self.assertEqual(cakupan_ids(self.l4), {self.l3.pk, self.l4.pk})

    def test_unit_nonaktif(self):
        mati = self.unit_bangsal('K73-MATI', is_active=False)
        cucu = make_unit('K73-CUCU', 'Ruang', level=5, parent=mati)
        semua = {self.l3.pk, self.l4.pk, mati.pk, cucu.pk}
        self.assertEqual(peta_cakupan([self.l3.pk])[self.l3.pk], semua)
        self.assertEqual(
            peta_cakupan([self.l3.pk], aktif_saja=True)[self.l3.pk], semua - {mati.pk})
        # Unit yang ditanyakan sendiri selalu ikut.
        self.assertEqual(
            peta_cakupan([mati.pk], aktif_saja=True)[mati.pk], {mati.pk, cucu.pk})
