"""Tes evaluasi Tahap 9: lampu per periode, Merah dua bulan, RTL, penghalang, dan roll-up."""
import datetime as dt
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.db.models.query import QuerySet
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    MasalahUnit, ProgramIndikator, ProgramKerja, RencanaTindakLanjut, TargetIndikator,
    ValidasiDataIndikator,
)
from akreditasi.proker_services import alur, evaluasi
from akreditasi.proker_services.alur import AlurDitolak, jalankan_aksi
from akreditasi.proker_services.lampu import lampu, persen_pencapaian
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan
from akreditasi.tests_utils import make_unit, make_user

TAHUN_PROGRAM = 2027
TAHUN_DATA = 2026
HARI_INI = dt.date(TAHUN_PROGRAM, 10, 15)  # bulan yang belum selesai tidak menimbulkan kewajiban


class Dasar(TestCase):
    def setUp(self):
        patcher = mock.patch('django.utils.timezone.localdate', return_value=HARI_INI)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.l1 = make_unit('E62-DIR', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('E62-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('E62-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('E62-BANGSAL', 'Bangsal', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.l4b = make_unit('E62-BANGSAL2', 'Bangsal Dua', level=4, jenjang_proker=4,
                             induk_proker=self.l3)
        self.kepala = make_user('k4_e62', 'KEPALA_UNIT', unit=self.l4)
        self.admin = make_user('adm_e62', 'ADMIN_RS')
        self.program = self.buat(self.l4)

    def buat(self, unit, tahun=TAHUN_PROGRAM):
        program = buat_program(unit, tahun, self.admin)
        if program.jenis == 'RK_UNIT':
            MasalahUnit.objects.create(program=program, judul='Masalah uji evaluasi')
        return program

    def indikator(self, kode, program=None, *, target=100, arah='MIN', status='DISETUJUI', **kw):
        program = program or self.program
        data = dict(nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=program.unit,
                    jenis='IMU', target_nilai=target, arah_target=arah)
        data.update(kw)
        ind = IndikatorMutu.objects.create(**data)
        ProgramIndikator.objects.create(program=program, indikator=ind, status_penetapan=status)
        return ind

    def catat(self, ind, bulan, n, d=100, tahun=TAHUN_DATA):
        return CatatanIndikator.objects.create(
            indikator=ind, tahun=tahun, bulan=bulan, nilai_numerator=n, nilai_denominator=d)

    def kunci(self, ind, bulan, tahun=TAHUN_DATA):
        ValidasiDataIndikator.objects.create(
            indikator=ind, tahun=tahun, bulan=bulan, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')

    def insiden(self, grading, unit=None, tanggal=dt.date(TAHUN_DATA, 5, 2)):
        return InsidenKeselamatan.objects.create(
            unit=unit or self.l4, tanggal_kejadian=tanggal, jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='x', deskripsi_kejadian='x',
            grading=grading)

    def lengkapi(self, rtl):
        rtl.akar_masalah, rtl.rtl_capa = ['Belum ada pengingat'], 'Pasang pengingat harian'
        rtl.save()


class AmbangTests(Dasar):
    """Nilai P8 dijalankan terhadap fungsi lampu yang sudah ada (F6-R20)."""

    def test_ambang_lampu(self):
        self.assertEqual(
            [lampu(100), lampu(99.99), lampu(85), lampu(84.99), lampu(None)],
            ['HIJAU', 'KUNING', 'KUNING', 'MERAH', None])

    def test_pencapaian_arah_min_dan_max(self):
        self.assertEqual(persen_pencapaian(90, 100, 'MIN'), 90.0)
        self.assertEqual(persen_pencapaian(3, 4, 'MAX'), 100.0)
        self.assertEqual(persen_pencapaian(5, 4, 'MAX'), 80.0)

    def test_target_nol(self):
        maks = self.indikator('E-MAX0', target=0, arah='MAX')
        mini = self.indikator('E-MIN0', target=0, arah='MIN')
        positif = self.indikator('E-MAXP', target=5, arah='MAX')
        self.catat(maks, 1, 0)
        self.catat(maks, 2, 2)
        self.catat(mini, 1, 50)
        self.catat(positif, 1, 0)
        hasil = lambda i, b: evaluasi.evaluasi_periode(i, TAHUN_DATA, 'bulanan', b)
        self.assertEqual(hasil(maks, 1)['lampu'], 'HIJAU')
        self.assertEqual(hasil(maks, 2)['lampu'], 'MERAH')
        self.assertEqual(hasil(mini, 1)['lampu'], 'HIJAU')
        self.assertEqual(hasil(positif, 1)['persen'], 100.0)


class EvaluasiPeriodeTests(Dasar):
    def test_agregat_n_per_d_bukan_rerata_persen(self):
        ind = self.indikator('E-AGR', target=80)
        self.catat(ind, 1, 1, 1)        # 100%
        self.catat(ind, 2, 49, 99)      # 49,49%
        hasil = evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'triwulan', 1)
        self.assertEqual(hasil['capaian'], 50.0)
        self.assertEqual(hasil['target'], Decimal('80'))
        self.assertEqual((hasil['persen'], hasil['lampu'], hasil['dikunci']), (62.5, 'MERAH', False))

    def test_rate_absolut_memakai_faktor_pengali(self):
        ind = self.indikator('E-RATE', target=5, arah='MAX', tipe_pengukuran='rate_absolut',
                             faktor_pengali=1000)
        self.catat(ind, 7, 2, 500)
        self.catat(ind, 8, 1, 500)
        hasil = evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'semester', 2)
        self.assertEqual((hasil['capaian'], hasil['lampu']), (3.0, 'HIJAU'))

    def test_target_bertahap_per_periode(self):
        ind = self.indikator('E-TGT', target=100)
        TargetIndikator.objects.create(indikator=ind, tahun=TAHUN_DATA, triwulan=0, nilai=90)
        TargetIndikator.objects.create(indikator=ind, tahun=TAHUN_DATA, triwulan=2, nilai=50)
        self.catat(ind, 4, 60)
        self.assertEqual(evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'bulanan', 4)['target'], 50)
        self.assertEqual(evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'tahunan')['target'], 90)

    def test_periode_dikunci_tidak_ikut_lampu(self):
        ind = self.indikator('E-KUNCI')
        self.catat(ind, 1, 10)
        self.catat(ind, 2, 100)
        self.kunci(ind, 1)
        bulan = evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'bulanan', 1)
        self.assertEqual((bulan['lampu'], bulan['capaian'], bulan['dikunci']), (None, None, True))
        tw = evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'triwulan', 1)
        self.assertEqual((tw['capaian'], tw['lampu'], tw['dikunci']), (100.0, 'HIJAU', False))
        self.assertEqual(tw['bulan_dikunci'], [1])

    def test_periode_yang_semua_bulannya_dikunci_atau_kosong_tanpa_lampu(self):
        ind = self.indikator('E-KUNCI2')
        self.catat(ind, 1, 10)
        self.kunci(ind, 1)
        for periode, nomor in (('triwulan', 1), ('tahunan', None)):
            hasil = evaluasi.evaluasi_periode(ind, TAHUN_DATA, periode, nomor)
            self.assertEqual((hasil['capaian'], hasil['lampu'], hasil['dikunci']), (None, None, True))
        kosong = evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'triwulan', 3)
        self.assertEqual((kosong['lampu'], kosong['dikunci']), (None, False))

    def test_denominator_nol_tanpa_lampu(self):
        ind = self.indikator('E-D0')
        self.catat(ind, 3, 0, 0)
        hasil = evaluasi.evaluasi_periode(ind, TAHUN_DATA, 'bulanan', 3)
        self.assertEqual((hasil['capaian'], hasil['persen'], hasil['lampu']), (None, None, None))

    def test_periode_atau_nomor_tidak_sah_ditolak(self):
        ind = self.indikator('E-SALAH')
        for periode, nomor in (('mingguan', 1), ('bulanan', 13), ('bulanan', None),
                               ('triwulan', 5), ('semester', 3)):
            with self.assertRaises(evaluasi.ValidationError):
                evaluasi.evaluasi_periode(ind, TAHUN_DATA, periode, nomor)


class MerahDuaBulanTests(Dasar):
    def test_merah_2_bulan_berturut_dan_bulan_kosong_memutus(self):
        berturut = self.indikator('E-M1')
        putus = self.indikator('E-M2')
        tiga = self.indikator('E-M3')
        for b in (3, 4):
            self.catat(berturut, b, 10)
        for b in (3, 5):
            self.catat(putus, b, 10)
        for b in (3, 4, 5):
            self.catat(tiga, b, 10)
        self.assertEqual(evaluasi.merah_dua_bulan(berturut, TAHUN_DATA), [4])
        self.assertEqual(evaluasi.merah_dua_bulan(putus, TAHUN_DATA), [])
        self.assertEqual(evaluasi.merah_dua_bulan(tiga, TAHUN_DATA), [4, 5])

    def test_bulan_dikunci_memutus(self):
        ind = self.indikator('E-M4')
        for b in (3, 4):
            self.catat(ind, b, 10)
        self.kunci(ind, 4)
        self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_DATA), [])


class RtlTests(Dasar):
    def merah(self, kode='E-R', bulan=(3, 4), tahun=TAHUN_DATA, **kw):
        ind = self.indikator(kode, **kw)
        for b in bulan:
            self.catat(ind, b, 10, tahun=tahun)
        return ind

    def buat_rtl(self, ind, bulan=4, tahun=TAHUN_DATA, **kw):
        return evaluasi.buat_rtl(
            self.program, 'MERAH_2_BULAN', indikator=ind, bulan=bulan, tahun=tahun,
            user=self.kepala, **kw)

    def test_daftar_wajib_rtl_tahun_data_dan_tahun_program(self):
        ind = self.merah()
        self.merah('E-R2', bulan=(6, 7), tahun=TAHUN_PROGRAM)
        self.merah('E-TOLAK', status='DITOLAK')
        daftar = evaluasi.daftar_wajib_rtl(self.program)
        self.assertEqual(
            [(w['indikator'].kode_indikator, w['tahun'], w['bulan'], w['sudah_ada']) for w in daftar],
            [('E-R', TAHUN_DATA, 4, False), ('E-R2', TAHUN_PROGRAM, 7, False)])
        self.assertEqual(daftar[0]['nama'], f'{ind.kode_indikator} - {ind.nama_indikator}')
        self.assertEqual(daftar[0]['alasan'], 'Merah pada Maret dan April 2026.')
        self.assertFalse(RencanaTindakLanjut.objects.exists())  # hanya membaca

    def test_buat_rtl_idempoten_per_indikator_bulan_kedua(self):
        ind = self.merah(bulan=(3, 4, 5))
        rtl, dibuat = self.buat_rtl(ind)
        lagi, dibuat_lagi = self.buat_rtl(ind)
        lain, dibuat_lain = self.buat_rtl(ind, bulan=5)
        self.assertEqual((dibuat, dibuat_lagi, dibuat_lain), (True, False, True))
        self.assertEqual(rtl.pk, lagi.pk)
        self.assertNotEqual(rtl.pk, lain.pk)
        self.assertEqual((rtl.tahun, rtl.bulan, rtl.capaian, rtl.target),
                         (TAHUN_DATA, 4, Decimal('10'), Decimal('100')))
        self.assertEqual(
            AuditLog.objects.filter(model_name='RencanaTindakLanjut', aksi='CREATE').count(), 2)
        self.assertEqual(
            [w['sudah_ada'] for w in evaluasi.daftar_wajib_rtl(self.program)], [True, True])

    def test_buat_rtl_mengunci_baris_program(self):
        ind = self.merah()
        asli = QuerySet.select_for_update
        terkunci = []

        def intai(qs, *a, **kw):
            terkunci.append(qs.model)
            return asli(qs, *a, **kw)

        with mock.patch.object(QuerySet, 'select_for_update', autospec=True, side_effect=intai):
            self.buat_rtl(ind)
        self.assertEqual(terkunci[0], ProgramKerja)

    def test_buat_rtl_menolak_pemicu_yang_tidak_ada(self):
        ind = self.merah()
        program_lain = self.buat(self.l4b)
        asing = self.indikator('E-ASING', program_lain)
        self.catat(asing, 3, 10)
        self.catat(asing, 4, 10)
        insiden_lain = self.insiden('MERAH', unit=self.l4b)
        for isi in (
                dict(pemicu='MERAH_2_BULAN', indikator=ind, bulan=3, tahun=TAHUN_DATA),
                dict(pemicu='MERAH_2_BULAN', indikator=ind, bulan=4, tahun=TAHUN_DATA - 1),
                dict(pemicu='MERAH_2_BULAN', indikator=asing, bulan=4, tahun=TAHUN_DATA),
                dict(pemicu='MERAH_2_BULAN', indikator=ind, bulan=4),
                dict(pemicu='INSIDEN_KUNING_MERAH', insiden=insiden_lain),
                dict(pemicu='INSIDEN_KUNING_MERAH', insiden=self.insiden('BIRU')),
                dict(pemicu='MANUAL', indikator=asing),
                dict(pemicu='LAIN'),
                dict(pemicu='MERAH_2_BULAN', indikator=ind, bulan=4, tahun=99999),
                *(dict(pemicu='MANUAL', tahun=t) for t in (-1, 0, 1999, 2101, 99999, 'x')),
        ):
            with self.subTest(isi=isi), self.assertRaises(evaluasi.RtlDitolak):
                evaluasi.buat_rtl(self.program, user=self.kepala, **isi)
        self.assertFalse(RencanaTindakLanjut.objects.exists())

    def test_insiden_kuning_merah_memicu_rtl_biru_tidak(self):
        kuning = self.insiden('KUNING')
        merah = self.insiden('MERAH', tanggal=dt.date(TAHUN_PROGRAM, 2, 1))
        self.insiden('BIRU')
        self.insiden('HIJAU')
        daftar = evaluasi.daftar_wajib_rtl(self.program)
        self.assertEqual(
            [(w['insiden'].pk, w['tahun'], w['bulan'], w['indikator']) for w in daftar],
            [(kuning.pk, TAHUN_DATA, 5, None), (merah.pk, TAHUN_PROGRAM, 2, None)])
        self.assertEqual(daftar[0]['alasan'], 'Insiden grading Kuning pada 2 Mei 2026.')
        rtl, dibuat = evaluasi.buat_rtl(
            self.program, 'INSIDEN_KUNING_MERAH', insiden=kuning, user=self.kepala)
        _, dibuat_lagi = evaluasi.buat_rtl(
            self.program, 'INSIDEN_KUNING_MERAH', insiden=kuning, user=self.kepala)
        self.assertEqual((dibuat, dibuat_lagi, rtl.tahun, rtl.bulan), (True, False, TAHUN_DATA, 5))
        self.assertEqual(evaluasi.pemeriksa_merah_tanpa_rtl(self.program), [])

    def test_pemeriksa_merah_tanpa_rtl_menghalangi_ajukan_sampai_rtl_dibuat(self):
        ind = self.merah()
        with self.assertRaisesMessage(AlurDitolak, 'E-R'):
            jalankan_aksi(self.program, 'AJUKAN', self.kepala)
        self.program.refresh_from_db()
        self.assertEqual(self.program.status, 'DRAF')
        rtl, _ = self.buat_rtl(ind)
        with self.assertRaisesMessage(
                AlurDitolak, 'RTL E-R April 2026 belum diisi akar masalah dan rencana tindak lanjutnya'):
            jalankan_aksi(self.program, 'AJUKAN', self.kepala)
        self.lengkapi(rtl)
        jalankan_aksi(self.program, 'AJUKAN', self.kepala)
        self.assertEqual(self.program.status, 'DIAJUKAN')

    def test_ajukan_dengan_rtl_selesai_untuk_tiap_pasangan_merah(self):
        pertama = self.merah(bulan=(3, 4, 5))
        kedua = self.merah('E-R2', bulan=(8, 9), tahun=TAHUN_PROGRAM)
        for ind, bulan, tahun in (
                (pertama, 4, TAHUN_DATA), (pertama, 5, TAHUN_DATA), (kedua, 9, TAHUN_PROGRAM)):
            self.assertTrue(evaluasi.pemeriksa_merah_tanpa_rtl(self.program))
            rtl, _ = self.buat_rtl(ind, bulan=bulan, tahun=tahun)
            rtl.status = 'SELESAI'
            self.lengkapi(rtl)
        jalankan_aksi(self.program, 'AJUKAN', self.kepala)
        self.assertEqual(self.program.status, 'DIAJUKAN')

    def test_tanpa_data_tidak_menghalangi_dan_hanya_rk_unit(self):
        self.indikator('E-KOSONG')
        self.assertEqual(evaluasi.pemeriksa_merah_tanpa_rtl(self.program), [])
        inst = self.buat(self.l3)
        ind = self.indikator('E-INST', inst)
        self.catat(ind, 3, 10)
        self.catat(ind, 4, 10)
        self.assertEqual(evaluasi.pemeriksa_merah_tanpa_rtl(inst), [])
        self.assertIn(evaluasi.pemeriksa_merah_tanpa_rtl, alur.PEMERIKSA_AJUKAN)

    def test_kueri_daftar_wajib_tetap(self):
        self.merah()
        with CaptureQueriesContext(connection) as satu:
            evaluasi.daftar_wajib_rtl(self.program)
        self.merah('E-R2')
        self.merah('E-R3', tahun=TAHUN_PROGRAM)
        with CaptureQueriesContext(connection) as tiga:
            self.assertEqual(len(evaluasi.daftar_wajib_rtl(self.program)), 3)
        self.assertEqual(len(satu), len(tiga))


class KewajibanRtlTests(Dasar):
    def merah(self, kode='E-W', bulan=(3, 4), tahun=TAHUN_DATA, **kw):
        ind = self.indikator(kode, **kw)
        for b in bulan:
            self.catat(ind, b, 10, tahun=tahun)
        return ind

    def buat_rtl(self, ind, bulan=4, tahun=TAHUN_DATA, program=None, user=None):
        return evaluasi.buat_rtl(
            program or self.program, 'MERAH_2_BULAN', indikator=ind, bulan=bulan, tahun=tahun,
            user=user or self.kepala)

    def status(self):
        return [w['status'] for w in evaluasi.daftar_wajib_rtl(self.program)]

    def test_rtl_manual_kosong_dipakai_ulang_yang_terisi_tidak(self):
        def manual():
            return evaluasi.buat_rtl(self.program, 'MANUAL', bulan=3, user=self.kepala)
        pertama, dibuat = manual()
        ganda, dibuat_ganda = manual()
        self.assertEqual((dibuat, dibuat_ganda, ganda.pk), (True, False, pertama.pk))
        self.lengkapi(pertama)
        kedua, dibuat_kedua = manual()
        klik_lagi, dibuat_lagi = manual()
        self.assertEqual((dibuat_kedua, dibuat_lagi, klik_lagi.pk), (True, False, kedua.pk))
        self.assertNotEqual(kedua.pk, pertama.pk)

    def test_buat_rtl_menolak_pengguna_tanpa_hak_catat(self):
        ind = self.merah()
        asing = make_user('k_lain_e62', 'KEPALA_UNIT', unit=self.l4b)
        staf = make_user('staf_e62', 'STAF', unit=self.l4)
        pesan = 'Anda tidak berwenang mencatat RTL program kerja ini.'
        for user in (asing, staf, None):
            with self.assertRaisesMessage(evaluasi.RtlDitolak, pesan):
                evaluasi.buat_rtl(
                    self.program, 'MERAH_2_BULAN', indikator=ind, bulan=4, tahun=TAHUN_DATA,
                    user=user)
        self.assertFalse(RencanaTindakLanjut.objects.exists())
        self.buat_rtl(ind)
        with self.assertRaisesMessage(evaluasi.RtlDitolak, pesan):
            self.buat_rtl(ind, user=asing)  # baris yang sudah ada pun tidak diberikan

    def test_indikator_usulan_menghalangi_ditolak_tidak(self):
        usul = self.merah('E-USUL', status='USULAN')
        self.merah('E-TOLAK', status='DITOLAK')
        pesan = ' '.join(evaluasi.pemeriksa_merah_tanpa_rtl(self.program))
        self.assertIn('E-USUL', pesan)
        self.assertNotIn('E-TOLAK', pesan)
        self.assertTrue(self.buat_rtl(usul)[1])

    def test_indikator_disetujui_yang_kembali_usulan_tetap_menghalangi(self):
        ind = self.merah()
        ProgramIndikator.objects.filter(indikator=ind).update(status_penetapan='USULAN')
        with self.assertRaisesMessage(AlurDitolak, 'E-W'):
            jalankan_aksi(self.program, 'AJUKAN', self.kepala)

    def test_rtl_belum_lengkap_tetap_menghalangi(self):
        ind = self.merah()
        self.assertEqual(self.status(), ['BELUM_DIBUAT'])
        rtl, _ = self.buat_rtl(ind)
        for akar, capa in (([], ''), (['Sebab'], ''), ([], 'Rencana'), (['  '], 'Rencana'),
                           (['Sebab'], '   ')):
            rtl.akar_masalah, rtl.rtl_capa = akar, capa
            rtl.save()
            with self.subTest(akar=akar, capa=capa):
                self.assertEqual(self.status(), ['BELUM_LENGKAP'])
                self.assertEqual(
                    evaluasi.pemeriksa_merah_tanpa_rtl(self.program),
                    ['RTL E-W April 2026 belum diisi akar masalah dan rencana tindak lanjutnya.'])
        rtl.akar_masalah, rtl.rtl_capa = ['', 'Sebab'], 'Rencana'
        rtl.save()
        self.assertEqual(self.status(), ['LENGKAP'])
        self.assertEqual(evaluasi.pemeriksa_merah_tanpa_rtl(self.program), [])

    def test_desember_dan_januari_adalah_pasangan(self):
        ind = self.merah(bulan=(12,), tahun=TAHUN_DATA - 1)
        self.catat(ind, 1, 10)
        lintas = self.merah('E-X', bulan=(12,))
        self.catat(lintas, 1, 10, tahun=TAHUN_PROGRAM)
        self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_DATA), [1])
        self.assertEqual(
            [(w['indikator'].kode_indikator, w['tahun'], w['bulan'], w['alasan'])
             for w in evaluasi.daftar_wajib_rtl(self.program)],
            [('E-W', TAHUN_DATA, 1, 'Merah pada Desember 2025 dan Januari 2026.'),
             ('E-X', TAHUN_PROGRAM, 1, 'Merah pada Desember 2026 dan Januari 2027.')])
        self.assertTrue(self.buat_rtl(ind, bulan=1)[1])

    def test_desember_memakai_kunci_dan_target_tahunnya(self):
        ind = self.merah(bulan=(12,), tahun=TAHUN_DATA - 1)
        self.catat(ind, 1, 10)
        TargetIndikator.objects.create(indikator=ind, tahun=TAHUN_DATA - 1, triwulan=0, nilai=10)
        self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_DATA), [])  # Desember mencapai 10
        TargetIndikator.objects.all().delete()
        self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_DATA), [1])
        self.kunci(ind, 12, tahun=TAHUN_DATA - 1)
        self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_DATA), [])

    def test_bulan_yang_belum_selesai_tidak_dihitung(self):
        ind = self.merah(bulan=(9, 10), tahun=TAHUN_PROGRAM)  # hari ini 15 Oktober 2027
        self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_PROGRAM), [])
        self.assertEqual(evaluasi.daftar_wajib_rtl(self.program), [])
        with self.assertRaises(evaluasi.RtlDitolak):
            self.buat_rtl(ind, bulan=10, tahun=TAHUN_PROGRAM)
        self.assertEqual(evaluasi.evaluasi_periode(
            ind, TAHUN_PROGRAM, 'bulanan', 10)['lampu'], 'MERAH')  # layar tetap menampilkan
        with mock.patch('django.utils.timezone.localdate', return_value=dt.date(2027, 10, 31)):
            self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_PROGRAM), [])
        with mock.patch('django.utils.timezone.localdate', return_value=dt.date(2027, 11, 1)):
            self.assertEqual(evaluasi.merah_dua_bulan(ind, TAHUN_PROGRAM), [10])

    def program_lama(self, ind):
        lama = self.buat(self.l4, tahun=TAHUN_DATA)
        ProgramIndikator.objects.create(program=lama, indikator=ind)
        return lama

    def test_rtl_lengkap_program_lain_unit_sama_memenuhi(self):
        ind = self.merah()
        lama = self.program_lama(ind)
        rtl, _ = self.buat_rtl(ind, program=lama)
        self.assertEqual(self.status(), ['BELUM_DIBUAT'])  # belum terisi: tidak ikut dihitung
        self.lengkapi(rtl)
        [wajib] = evaluasi.daftar_wajib_rtl(self.program)
        self.assertEqual(
            (wajib['status'], wajib['sudah_ada'], wajib['program_asal']),
            ('LENGKAP', True, lama.nomor))
        self.assertEqual(evaluasi.pemeriksa_merah_tanpa_rtl(self.program), [])

    def test_rtl_insiden_program_lain_unit_sama_memenuhi(self):
        kejadian = self.insiden('MERAH')
        lama = self.buat(self.l4, tahun=TAHUN_DATA)
        rtl, _ = evaluasi.buat_rtl(
            lama, 'INSIDEN_KUNING_MERAH', insiden=kejadian, user=self.kepala)
        self.lengkapi(rtl)
        [wajib] = evaluasi.daftar_wajib_rtl(self.program)
        self.assertEqual((wajib['status'], wajib['program_asal']), ('LENGKAP', lama.nomor))

    def test_rtl_unit_lain_tidak_memenuhi(self):
        ind = self.merah()
        lain = self.buat(self.l4b)
        RencanaTindakLanjut.objects.create(
            program=lain, pemicu='MERAH_2_BULAN', indikator=ind, tahun=TAHUN_DATA, bulan=4,
            akar_masalah=['Sebab'], rtl_capa='Rencana')
        self.assertEqual(self.status(), ['BELUM_DIBUAT'])

    def test_penghalang_program_dikembalikan(self):
        jalankan_aksi(self.program, 'AJUKAN', self.kepala)
        atasan = make_user('k3_e62', 'KEPALA_UNIT', unit=self.l3)
        jalankan_aksi(self.program, 'KEMBALIKAN', atasan, 'Lengkapi data capaian.')
        self.merah()
        with self.assertRaisesMessage(AlurDitolak, 'E-W'):
            jalankan_aksi(self.program, 'AJUKAN', self.kepala)

    def test_penghalang_revisi_tengah_tahun(self):
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DITETAPKAN')
        direktur = make_user('k1_e62', 'KEPALA_UNIT', unit=self.l1)
        jalankan_aksi(self.program, 'BUKA_REVISI', direktur, 'Revisi tengah tahun berjalan.')
        self.merah(bulan=(6, 7), tahun=TAHUN_PROGRAM)
        with self.assertRaisesMessage(AlurDitolak, 'Juli'):
            jalankan_aksi(self.program, 'AJUKAN', self.kepala)

    def test_kueri_tetap_saat_bulan_merah_bertambah(self):
        ind = self.merah()
        with CaptureQueriesContext(connection) as sedikit:
            evaluasi.daftar_wajib_rtl(self.program)
        for b in range(5, 10):
            self.catat(ind, b, 10)
        with CaptureQueriesContext(connection) as banyak:
            self.assertEqual(len(evaluasi.daftar_wajib_rtl(self.program)), 6)
        self.assertEqual(len(sedikit), len(banyak))


class RollupTests(Dasar):
    def test_rollup_lampu_l3(self):
        l3 = self.buat(self.l3)
        kedua = self.buat(self.l4b)
        nilai = {}
        for kode, program, n in (('E-H', self.program, 100), ('E-K', self.program, 90),
                                 ('E-M', kedua, 10), ('E-0', kedua, None)):
            nilai[kode] = ind = self.indikator(kode, program)
            if n is not None:
                self.catat(ind, 1, n, tahun=TAHUN_PROGRAM)
        # Indikator yang sama diadopsi program instalasi dan program L3 sendiri: dihitung sekali.
        ProgramIndikator.objects.create(
            program=l3, indikator=nilai['E-H'], status_penetapan='DISETUJUI')
        self.catat(self.indikator('E-SENDIRI', l3), 1, 10, tahun=TAHUN_PROGRAM)
        self.assertEqual(evaluasi.rollup_lampu(l3), {
            'HIJAU': 1, 'KUNING': 1, 'MERAH': 1, 'TANPA_DATA': 1, 'program_tanpa_data': 0})

    def test_rollup_mencakup_anak_organisasi(self):
        l3 = self.buat(self.l3)
        anak = make_unit('E62-ORG', 'Ruang Organisasi', level=4, jenjang_proker=4, parent=self.l3)
        self.catat(self.indikator('E-ORG', self.buat(anak)), 1, 100, tahun=TAHUN_PROGRAM)
        self.assertEqual(evaluasi.rollup_lampu(l3)['HIJAU'], 1)

    def test_rollup_tanpa_unit_nonaktif(self):
        l3 = self.buat(self.l3)
        self.catat(self.indikator('E-AKTIF'), 1, 100, tahun=TAHUN_PROGRAM)
        mati = make_unit('E62-MATI', 'Unit Ditutup', level=4, jenjang_proker=4,
                         induk_proker=self.l3, is_active=False)
        self.catat(self.indikator('E-MATI', self.buat(mati)), 1, 10, tahun=TAHUN_PROGRAM)
        self.assertEqual(evaluasi.rollup_lampu(l3), {
            'HIJAU': 1, 'KUNING': 0, 'MERAH': 0, 'TANPA_DATA': 0, 'program_tanpa_data': 0})

    def test_rollup_kueri_tetap_saat_unit_dan_bulan_bertambah(self):
        l3 = self.buat(self.l3)
        ind = self.indikator('E-H')
        self.catat(ind, 1, 100, tahun=TAHUN_PROGRAM)
        with CaptureQueriesContext(connection) as sedikit:
            evaluasi.rollup_lampu(l3)
        for b in range(2, 8):
            self.catat(ind, b, 100, tahun=TAHUN_PROGRAM)
        for n in range(3):
            unit = make_unit(f'E62-U{n}', f'Unit {n}', level=4, jenjang_proker=4,
                             induk_proker=self.l3)
            self.catat(self.indikator(f'E-U{n}', self.buat(unit)), 1, 100, tahun=TAHUN_PROGRAM)
        with CaptureQueriesContext(connection) as banyak:
            self.assertEqual(evaluasi.rollup_lampu(l3)['HIJAU'], 4)
        self.assertEqual(len(sedikit), len(banyak))

    def test_rollup_berjenjang_dan_program_tanpa_data(self):
        l2 = self.buat(self.l2)
        self.buat(self.l3)          # tanpa indikator
        self.buat(self.l4b)
        self.catat(self.indikator('E-H'), 1, 100, tahun=TAHUN_PROGRAM)
        self.buat(self.l4, tahun=TAHUN_PROGRAM + 1)  # tahun lain tidak ikut
        self.assertEqual(evaluasi.rollup_lampu(l2), {
            'HIJAU': 1, 'KUNING': 0, 'MERAH': 0, 'TANPA_DATA': 0, 'program_tanpa_data': 2})
        with CaptureQueriesContext(connection) as sedikit:
            evaluasi.rollup_lampu(l2)
        for n in range(3):
            self.catat(self.indikator(f'E-Q{n}'), 1, 100, tahun=TAHUN_PROGRAM)
        with CaptureQueriesContext(connection) as banyak:
            evaluasi.rollup_lampu(l2)
        self.assertEqual(len(sedikit), len(banyak))
