"""Tes layanan survei kepuasan (Task 9.2): simpan, batas, rekap, umpan indikator, kandidat."""
import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone as tz
from io import StringIO
from unittest import mock

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import DataError, IntegrityError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    ButirSurvei, InstrumenSurvei, JawabanSurvei, PenugasanPMKP, ProgramIndikator, ProgramKerja,
    ResponSurvei, TautanSurvei, ValidasiDataIndikator,
)
from akreditasi.proker_services import survei
from akreditasi.proker_services.kandidat import kandidat_masalah
from akreditasi.risiko_models import (
    CatatanIndikator, IndikatorMutu, InmUnitMapping, RisikoUnit,
)
from akreditasi.tests_utils import login, make_unit, make_user

TAHUN, BULAN = 2025, 3


class SurveiDasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_proker_master', stdout=StringIO())

    def setUp(self):
        self.instrumen = InstrumenSurvei.objects.get(kode='SURVEI-RANAP-1')
        self.unit = make_unit('SV-A', 'Bangsal A', level=4, jenjang_proker=4)
        self.lain = make_unit('SV-B', 'Bangsal B', level=4, jenjang_proker=4)
        self.kepala = make_user('kepala_sv', 'KEPALA_UNIT', unit=self.unit)
        self.kepala_lain = make_user('kepala_b', 'KEPALA_UNIT', unit=self.lain)
        self.tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        self.kode = list(self.instrumen.butir.order_by('urutan').values_list('kode', flat=True))

    def jawaban(self, nilai=4, **ubah):
        return {**{k: nilai for k in self.kode}, **ubah}

    def publik(self, jawaban=None, tautan=None, **isi):
        isi.setdefault('ip_hash', 'a' * 64)
        return survei.simpan_respons(
            tautan or self.tautan, jawaban or self.jawaban(), mode='PUBLIK', **isi)

    def petugas(self, jawaban=None, **isi):
        isi.setdefault('user', self.kepala)
        isi.setdefault('instrumen', self.instrumen)
        return survei.simpan_respons(
            isi.pop('unit', self.unit), jawaban or self.jawaban(), mode='PETUGAS', **isi)

    def pada(self, respons, waktu):
        ResponSurvei.objects.filter(pk=respons.pk).update(
            dibuat_at=waktu, tanggal_periode=timezone.localtime(waktu).date())

    def lampau(self, jawaban=None, hari=10, bulan=BULAN):
        """Respons petugas yang dikirim pada bulan uji."""
        r = self.petugas(jawaban)
        self.pada(r, datetime(TAHUN, bulan, hari, 3, tzinfo=tz.utc))
        return r


class TautanDanBatasTests(SurveiDasar):
    def test_buat_tautan_token_acak_tidak_masuk_audit(self):
        kedua = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        self.assertEqual(len(self.tautan.token), 32)
        self.assertNotEqual(self.tautan.token, kedua.token)
        self.assertEqual(kedua.dibuat_oleh, self.kepala)
        for log in AuditLog.objects.filter(model_name='TautanSurvei'):
            self.assertNotIn(kedua.token, log.object_repr + log.detail)
        self.assertEqual(AuditLog.objects.filter(model_name='TautanSurvei').count(), 2)

    def test_buat_tautan_unit_lain_ditolak(self):
        for user in (self.kepala_lain, None):
            with self.subTest(user=user), self.assertRaises(PermissionDenied):
                survei.buat_tautan(self.unit, self.instrumen, user)
        self.assertEqual(TautanSurvei.objects.count(), 1)

    def test_tautan_unit_nonaktif_ditolak(self):
        type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'tidak aktif'):
            self.publik()
        self.assertFalse(ResponSurvei.objects.exists())

    def test_tautan_ditolak_untuk_instrumen_nonaktif(self):
        InstrumenSurvei.objects.update(aktif=False)  # objek di tangan masih aktif
        with self.assertRaises(survei.SurveiTidakValid):
            survei.buat_tautan(self.unit, self.instrumen, self.kepala)

    def test_hash_ip_hmac_tanpa_ip_dan_berbeda_per_unit(self):
        h = survei.hash_ip('203.0.113.7', self.unit.pk)
        self.assertEqual(h, hmac.new(
            settings.SECRET_KEY.encode(), f'{self.unit.pk}:203.0.113.7'.encode(),
            hashlib.sha256).hexdigest())
        self.assertNotIn('203.0.113.7', h)
        self.assertNotEqual(h, survei.hash_ip('203.0.113.7', self.lain.pk))

    def test_batas_5_per_ip_hash_per_unit_per_jam(self):
        respons = [self.publik() for _ in range(4)]
        self.assertFalse(survei.batas_terlampaui(self.unit, 'a' * 64))
        respons.append(self.publik())
        self.assertTrue(survei.batas_terlampaui(self.unit, 'a' * 64))
        self.assertFalse(survei.batas_terlampaui(self.unit, 'b' * 64))
        self.assertFalse(survei.batas_terlampaui(self.lain, 'a' * 64))
        self.pada(respons[4], timezone.now() - timedelta(minutes=61))
        self.assertFalse(survei.batas_terlampaui(self.unit, 'a' * 64))

    def test_kiriman_ke_6_ditolak_juga_lewat_tautan_lain_unit_yang_sama(self):
        for _ in range(5):
            self.publik()
        kedua = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        with self.assertRaisesMessage(survei.BatasTerlampaui, 'petugas'):
            self.publik(tautan=kedua)
        self.assertEqual(ResponSurvei.objects.count(), 5)
        self.publik(ip_hash='b' * 64)
        self.petugas()  # mode petugas tidak dibatasi
        self.assertEqual(ResponSurvei.objects.count(), 7)

    def test_publik_tanpa_ip_hash_adalah_galat_pemrograman(self):
        with self.assertRaises(ValueError):
            self.publik(ip_hash='')
        self.assertFalse(ResponSurvei.objects.exists())

    def test_hash_lama_dikosongkan_saat_menyimpan(self):
        tua, muda, unit_lain = self.publik(), self.publik(), self.publik(
            tautan=survei.buat_tautan(self.lain, self.instrumen, self.kepala_lain))
        for r, menit in ((tua, 61), (muda, 59), (unit_lain, 61)):
            self.pada(r, timezone.now() - timedelta(minutes=menit))
        baru = self.petugas(ip_hash='c' * 64)
        self.assertEqual(
            [ResponSurvei.objects.get(pk=r.pk).ip_hash for r in (tua, muda, unit_lain, baru)],
            ['', 'a' * 64, 'a' * 64, ''])


class SimpanTests(SurveiDasar):
    def test_publik_mengambil_unit_dari_tautan_dan_mengosongkan_no_rm_dan_user(self):
        r = self.publik(no_rm='00-12-34', user=self.kepala,
                        identitas={'kelas': 'II', 'nama': 'Budi'})
        r.refresh_from_db()
        self.assertEqual(
            (r.unit, r.instrumen, r.tautan, r.mode, r.no_rm, r.dibuat_oleh),
            (self.unit, self.instrumen, self.tautan, 'PUBLIK', '', None))
        self.assertEqual(r.identitas, {'kelas': 'II'})
        self.assertEqual(r.jawaban.count(), 16)

    def test_petugas_menyimpan_no_rm_dan_audit_tanpa_data_pasien(self):
        r = self.petugas(no_rm='00-12-34', saran_1='Suster Ani baik',
                         identitas={'kelas': 'III'}, ip_hash='c' * 64)
        self.assertEqual(
            (r.unit, r.tautan, r.no_rm, r.dibuat_oleh, r.ip_hash),
            (self.unit, None, '00-12-34', self.kepala, ''))
        log = AuditLog.objects.get(model_name='ResponSurvei')
        self.assertEqual(log.user, self.kepala)
        for rahasia in ('00-12-34', 'Ani', 'III'):
            self.assertNotIn(rahasia, log.object_repr + log.detail)

    def test_petugas_tanpa_hak_unit_ditolak(self):
        for user in (self.kepala_lain, None):
            with self.subTest(user=user), self.assertRaises(PermissionDenied):
                self.petugas(user=user)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_tautan_atau_instrumen_nonaktif_ditolak(self):
        TautanSurvei.objects.filter(pk=self.tautan.pk).update(aktif=False)
        with self.assertRaises(survei.SurveiTidakValid):
            self.publik()  # objek di tangan masih aktif; yang dibaca keadaan di database
        TautanSurvei.objects.filter(pk=self.tautan.pk).update(aktif=True)
        InstrumenSurvei.objects.update(aktif=False)
        for kirim in (self.publik, self.petugas):
            with self.assertRaises(survei.SurveiTidakValid):
                kirim()
        self.assertFalse(ResponSurvei.objects.exists())

    def test_mode_dan_sasaran_tidak_cocok_ditolak(self):
        for sasaran, mode in ((self.unit, 'PUBLIK'), (self.tautan, 'PETUGAS'),
                              (self.tautan, 'LAIN')):
            with self.subTest(mode=mode), self.assertRaises(survei.SurveiTidakValid):
                survei.simpan_respons(
                    sasaran, self.jawaban(), mode=mode, ip_hash='a' * 64,
                    instrumen=self.instrumen, user=self.kepala)

    def test_semua_butir_wajib_dan_kode_asing_ditolak(self):
        kurang = self.jawaban()
        del kurang['T4']
        for jawaban in (kurang, self.jawaban(Z9=4), {}):
            with self.subTest(n=len(jawaban)), self.assertRaises(survei.SurveiTidakValid):
                survei.simpan_respons(self.tautan, jawaban, mode='PUBLIK', ip_hash='a' * 64)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_nilai_6_dan_bukan_bilangan_bulat_ditolak(self):
        for nilai in (6, 0, 4.0, '4', True, None):
            with self.subTest(nilai=nilai), self.assertRaises(survei.SurveiTidakValid):
                self.publik(self.jawaban(D1=nilai))
        self.assertFalse(ResponSurvei.objects.exists())

    def test_saran_dipotong_1000_dan_nul_dibuang(self):
        r = self.publik(saran_1='x' * 1500, saran_2='  a\x00b  ')
        self.assertEqual((r.saran_1, r.saran_2), ('x' * 1000, 'ab'))

    def test_no_rm_terlalu_panjang_ditolak_bukan_dipotong(self):
        with self.assertRaises(survei.SurveiTidakValid):
            self.petugas(no_rm='9' * 31)

    def test_kunci_kirim_mengembalikan_respons_lama_tanpa_menghitung_batas(self):
        kunci = str(uuid.uuid4())
        pertama = self.publik(kunci_kirim=kunci)
        for _ in range(4):
            self.publik()
        self.assertEqual(self.publik(kunci_kirim=kunci).pk, pertama.pk)
        self.assertEqual(ResponSurvei.objects.count(), 5)
        self.assertEqual(JawabanSurvei.objects.count(), 80)

    def test_kunci_kirim_bentrok_saat_simpan_ditangkap(self):
        """Lomba: pemeriksaan awal tidak melihat kunci, database yang menolak."""
        kunci = uuid.uuid4()
        pertama = self.publik(kunci_kirim=kunci)
        asli = survei._respons_terkirim
        with mock.patch.object(
                survei, '_respons_terkirim', side_effect=[None, asli(self.unit, kunci)]):
            self.assertEqual(self.publik(kunci_kirim=kunci).pk, pertama.pk)
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_kunci_kirim_milik_unit_lain_atau_rusak_ditolak(self):
        kunci = uuid.uuid4()
        self.publik(kunci_kirim=kunci)
        lain = survei.buat_tautan(self.lain, self.instrumen, self.kepala_lain)
        for tautan, nilai in ((lain, kunci), (self.tautan, 'bukan-uuid')):
            with self.assertRaises(survei.SurveiTidakValid):
                self.publik(tautan=tautan, kunci_kirim=nilai)

    def test_galat_database_jadi_galat_layanan_tanpa_isi_formulir(self):
        rusak = IntegrityError('Failing row contains (Suster Ani)')
        sebab = Exception('isi Suster Ani')
        sebab.diag = mock.Mock(constraint_name='batas_contoh')
        rusak.__cause__ = sebab
        for kunci, galat_db in ((None, rusak), (uuid.uuid4(), DataError('isi Suster Ani'))):
            with self.subTest(kunci=kunci), \
                    mock.patch.object(JawabanSurvei.objects, 'bulk_create', side_effect=galat_db), \
                    self.assertLogs('akreditasi.proker_services.survei', 'ERROR') as log, \
                    self.assertRaises(survei.SimpanGagal) as ditangkap:
                self.publik(kunci_kirim=kunci, saran_1='Suster Ani')
            catatan = ''.join(log.output)
            self.assertNotIn('Ani', str(ditangkap.exception) + catatan)
            self.assertTrue(ditangkap.exception.__suppress_context__)
            self.assertIsNone(ditangkap.exception.__cause__)
            self.assertIn(f'unit {self.unit.pk}', catatan)
            self.assertIn(type(galat_db).__name__, catatan)
            self.assertEqual('batas_contoh' in catatan, galat_db is rusak)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_bentrok_kunci_unit_lain_tidak_membawa_konteks_database(self):
        kunci = uuid.uuid4()
        self.publik(kunci_kirim=kunci)
        tautan = survei.buat_tautan(self.lain, self.instrumen, self.kepala_lain)
        with self.assertRaises(survei.SurveiTidakValid) as ditangkap:
            self.publik(tautan=tautan, kunci_kirim=kunci)
        self.assertTrue(ditangkap.exception.__suppress_context__)

    def test_kunci_rusak_tidak_membawa_konteks(self):
        with self.assertRaises(survei.SurveiTidakValid) as ditangkap:
            self.publik(kunci_kirim='rusak')
        self.assertTrue(ditangkap.exception.__suppress_context__)

    def test_tautan_unit_nonaktif_tidak_bisa_dibuat_atau_diaktifkan(self):
        survei.ubah_aktif(self.tautan, False, self.kepala)
        type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False)
        with self.assertRaises(survei.SurveiTidakValid):
            survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        with self.assertRaises(survei.SurveiTidakValid):
            survei.ubah_aktif(self.tautan, True, self.kepala)
        with self.assertRaises(PermissionDenied):
            survei.ubah_aktif(self.tautan, True, self.kepala_lain)
        self.tautan.refresh_from_db()
        self.assertFalse(self.tautan.aktif)

    def test_respons_dan_jawaban_atomik(self):
        with mock.patch.object(
                JawabanSurvei.objects, 'bulk_create', side_effect=RuntimeError('putus')):
            with self.assertRaises(RuntimeError):
                self.publik()
        self.assertFalse(ResponSurvei.objects.exists())


class RekapTests(SurveiDasar):
    def test_semua_4(self):
        self.lampau()
        rekap = survei.rekap_survei(self.unit, TAHUN, BULAN)
        self.assertEqual(rekap['jumlah_respons'], 1)
        self.assertEqual(rekap['total'], {'indeks': 80.0, 'puas_persen': 100.0})
        self.assertEqual(rekap['per_butir']['D1'], {'rerata': 4.0, 'puas_persen': 100.0})
        self.assertEqual(sorted(rekap['per_variabel']), ['D', 'F', 'G', 'P', 'T'])
        self.assertEqual(rekap['per_variabel']['T']['indeks'], 80.0)

    def test_5_dan_3_bergantian(self):
        self.lampau({k: 5 if i % 2 else 3 for i, k in enumerate(self.kode)})
        self.assertEqual(
            survei.rekap_survei(self.unit, TAHUN)['total'],
            {'indeks': 80.0, 'puas_persen': 50.0})

    def test_tanpa_respons_indeks_none(self):
        rekap = survei.rekap_survei(self.unit, TAHUN, BULAN)
        self.assertEqual(rekap, {
            'per_butir': {}, 'per_variabel': {},
            'total': {'indeks': None, 'puas_persen': None}, 'jumlah_respons': 0})

    def test_bulan_menurut_wib_dan_hanya_unit_itu(self):
        r = self.petugas()
        self.pada(r, datetime(TAHUN, 3, 31, 17, 30, tzinfo=tz.utc))  # 1 April 00.30 WIB
        self.assertEqual(survei.rekap_survei(self.unit, TAHUN, 3)['jumlah_respons'], 0)
        self.assertEqual(survei.rekap_survei(self.unit, TAHUN, 4)['jumlah_respons'], 1)
        self.pada(r, datetime(TAHUN - 1, 12, 31, 17, tzinfo=tz.utc))  # 1 Januari 00.00 WIB
        self.assertEqual(survei.rekap_survei(self.unit, TAHUN)['jumlah_respons'], 1)
        self.assertEqual(survei.rekap_survei(self.unit, TAHUN - 1, 12)['jumlah_respons'], 0)
        self.assertEqual(survei.rekap_survei(self.lain, TAHUN)['jumlah_respons'], 0)

    def test_periode_di_luar_batas_ditolak(self):
        for tahun, bulan in ((TAHUN, 0), (TAHUN, 13), (1999, 1), (2101, None), (10000, 1)):
            with self.subTest(tahun=tahun, bulan=bulan), \
                    self.assertRaises(survei.SurveiTidakValid):
                survei.rekap_survei(self.unit, tahun, bulan)
        for tahun, bulan in ((2000, 1), (2100, 12)):
            survei.rekap_survei(self.unit, tahun, bulan)

    def test_jumlah_kueri_tetap(self):
        self.lampau()
        with CaptureQueriesContext(connection) as sedikit:
            survei.rekap_survei(self.unit, TAHUN)
        for _ in range(5):
            self.lampau()
        with CaptureQueriesContext(connection) as banyak:
            survei.rekap_survei(self.unit, TAHUN)
        self.assertEqual(len(sedikit), len(banyak))


class CatatKeIndikatorTests(SurveiDasar):
    def setUp(self):
        super().setUp()
        self.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=TAHUN, nomor='RK-SV-A-2025-01')
        self.indikator = self.buat_indikator('SV-KEPUASAN')

    def buat_indikator(self, kode, setuju=True, **isi):
        isi = {'unit': self.unit, 'jenis': 'IMU', 'target_nilai': 75, **isi}
        ind = IndikatorMutu.objects.create(
            nama_indikator=f'Ind {kode}', kode_indikator=kode, **isi)
        ProgramIndikator.objects.create(
            program=self.program, indikator=ind,
            status_penetapan='DISETUJUI' if setuju else 'USULAN')
        return ind

    def catat(self, indikator=None, user=None, bulan=BULAN, tahun=TAHUN):
        return survei.catat_ke_indikator(
            self.unit, tahun, bulan, indikator or self.indikator, user or self.kepala)

    def lima(self, jawaban=None):
        for _ in range(5):
            self.lampau(jawaban)

    def manual(self, num, den, **isi):
        return CatatanIndikator.objects.create(
            indikator=self.indikator, tahun=TAHUN, bulan=BULAN, nilai_numerator=num,
            nilai_denominator=den, **isi)

    def test_numerator_denominator_lalu_memperbarui(self):
        self.lima()
        c = self.catat()
        c.refresh_from_db()
        self.assertEqual((c.nilai_numerator, c.nilai_denominator, c.nilai_capaian), (4, 5, 80))
        self.assertEqual(c.jejak_survei, '4.00/5.00')
        log = AuditLog.objects.get(model_name='CatatanIndikator')
        self.assertEqual((log.aksi, log.user), ('CREATE', self.kepala))
        self.assertIn('survei', log.detail)

        CatatanIndikator.objects.filter(pk=c.pk).update(catatan='Dibahas di rapat')
        self.lampau(self.jawaban(5))
        d = self.catat()
        d.refresh_from_db()
        self.assertEqual(d.pk, c.pk)
        self.assertEqual(
            (d.nilai_numerator, d.nilai_denominator, d.catatan), (5, 6, 'Dibahas di rapat'))
        self.assertEqual(d.jejak_survei, '5.00/6.00')
        self.assertEqual(CatatanIndikator.objects.count(), 1)

    def test_capaian_manual_tidak_ditimpa(self):
        self.lima()
        self.manual(9, 10)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'Maret 2025') as ctx:
            self.catat()
        self.assertIn('9/10', str(ctx.exception))
        c = CatatanIndikator.objects.get()
        self.assertEqual((c.nilai_numerator, c.nilai_denominator, c.jejak_survei), (9, 10, ''))

    def test_hasil_survei_yang_disunting_manual_tidak_ditimpa(self):
        self.lima()
        c = self.catat()
        CatatanIndikator.objects.filter(pk=c.pk).update(nilai_numerator=70)
        with self.assertRaises(survei.SurveiTidakValid):
            self.catat()
        self.assertEqual(CatatanIndikator.objects.get().nilai_numerator, 70)

    def test_bulan_tervalidasi_ditolak(self):
        self.lima()
        self.catat()
        ValidasiDataIndikator.objects.create(
            indikator=self.indikator, tahun=TAHUN, bulan=BULAN, pemicu='RUTIN',
            metode='REABSTRAKSI', populasi=16, sampel=16, sesuai=16, status='TERVALIDASI',
            nilai_numerator=4, nilai_denominator=5)
        self.lampau(self.jawaban(5))
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'divalidasi'):
            self.catat()
        self.assertEqual(CatatanIndikator.objects.get().nilai_numerator, 4)

    def test_bulan_belum_selesai_atau_tidak_sah_ditolak(self):
        hari_ini = timezone.localdate()
        self.petugas()
        for tahun, bulan in ((hari_ini.year, hari_ini.month), (hari_ini.year + 1, 1),
                             (TAHUN, 13), (TAHUN, 0),
                             (9999, 12), (TAHUN, None)):
            with self.subTest(bulan=bulan, tahun=tahun), \
                    self.assertRaises(survei.SurveiTidakValid):
                self.catat(tahun=tahun, bulan=bulan)
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_tanpa_respons_ditolak(self):
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'respons'):
            self.catat()
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_hanya_indikator_persen_unit_sendiri_aktif_disetujui(self):
        self.lampau()
        calon = [
            self.buat_indikator('SV-RATE', tipe_pengukuran='rate_absolut'),
            self.buat_indikator('SV-LAIN', unit=self.lain),
            self.buat_indikator('SV-MATI', aktif=False),
            self.buat_indikator('SV-USUL', setuju=False),
        ]
        for ind in calon:
            with self.subTest(kode=ind.kode_indikator), \
                    self.assertRaises(survei.SurveiTidakValid):
                self.catat(ind)
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_hak_sama_dengan_pencatatan_capaian(self):
        self.lampau()
        staf = make_user('staf_sv', 'STAF', unit=self.unit)
        with self.assertRaises(PermissionDenied):
            self.catat(user=staf)
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_kepala_unit_lain_ditolak_walau_peta_inm_kosong(self):
        self.assertFalse(InmUnitMapping.objects.exists())
        self.lampau()
        with self.assertRaises(PermissionDenied):
            self.catat(user=self.kepala_lain)
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_catatan_yang_baru_dibuat_orang_lain_menjadi_pesan_sudah_terisi(self):
        """Lomba: pemeriksaan awal belum melihat catatan manual, database yang menolak."""
        self.lima()
        ada = self.manual(9, 10)
        with mock.patch.object(survei, '_catatan_bulan', side_effect=[None, ada]), \
                self.assertRaisesMessage(survei.SurveiTidakValid, 'sudah terisi 9/10'):
            self.catat()
        self.assertEqual(CatatanIndikator.objects.get().nilai_numerator, 9)

    def test_di_bawah_target_membuat_satu_draf_risiko(self):
        self.lima(self.jawaban(2))
        self.catat()
        self.catat()
        self.assertEqual(
            RisikoUnit.objects.filter(indikator_mutu_terkait=self.indikator).count(), 1)


class KandidatSurveiTests(SurveiDasar):
    def setUp(self):
        super().setUp()
        self.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=TAHUN + 1, nomor='RK-SV-A-2026-01')

    def survei_kandidat(self, kurang=None):
        return [k for k in kandidat_masalah(self.program, survei_kurang=kurang)
                if k['jenis'] == 'SURVEI_KEPUASAN']

    def test_butir_di_bawah_3_5_dengan_5_respons(self):
        # D1 rerata 3,0 (kandidat); P1 rerata 3,6 (bukan).
        for i in range(5):
            self.lampau(self.jawaban(D1=3, P1=3 if i < 2 else 4))
        kurang = []
        hasil = self.survei_kandidat(kurang)
        self.assertEqual(kurang, [])
        self.assertEqual(len(hasil), 1)
        k = hasil[0]
        self.assertEqual(k['sumber_data'], '9')
        self.assertIn('D1', k['judul'])
        self.assertEqual(k['uraian'], ButirSurvei.objects.get(kode='D1').teks)
        self.assertIn('5 respons', k['data_pendukung'])

    def test_rerata_tepat_3_5_bukan_kandidat(self):
        for i in range(6):
            self.lampau(self.jawaban(G1=3 if i < 3 else 4))
        self.assertEqual(self.survei_kandidat(), [])

    def test_kurang_dari_5_respons(self):
        for _ in range(4):
            self.lampau(self.jawaban(1))
        kurang = []
        self.assertEqual(self.survei_kandidat(kurang), [])
        self.assertEqual(kurang, [4])

    def test_rerata_2_3_tampil_utuh(self):
        for i in range(10):
            self.lampau(self.jawaban(D1=3 if i < 3 else 2))  # 23 dari 10 jawaban
        k = [k for k in self.survei_kandidat() if 'D1' in k['judul']][0]
        self.assertIn('Rerata 2,3 dari 5 (batas 3,5), 10 respons', k['data_pendukung'])

    def test_batas_5_berlaku_per_butir(self):
        for _ in range(5):
            self.lampau(self.jawaban(2))
        JawabanSurvei.objects.filter(
            butir__kode='D1', respons=ResponSurvei.objects.first()).delete()
        judul = [k['judul'] for k in self.survei_kandidat()]
        self.assertEqual(len(judul), 15)
        self.assertFalse([j for j in judul if 'D1' in j])

    def test_keterangan_belum_cukup_hanya_bila_ada_tautan_aktif_atau_respons(self):
        def kurang():
            hasil = []
            self.survei_kandidat(hasil)
            return hasil
        self.assertEqual(kurang(), [])  # tautan aktif, tetapi tahun data sudah lewat
        TautanSurvei.objects.update(aktif=False)
        self.lampau()
        self.assertEqual(kurang(), [1])
        ResponSurvei.objects.all().delete()
        TautanSurvei.objects.update(aktif=True)
        type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False)
        self.program.unit.refresh_from_db()
        self.assertEqual(kurang(), [])

    def test_tahun_data_dan_unit_cakupan(self):
        anak = make_unit('SV-A1', 'Sub Bangsal A', level=5, parent=self.unit)
        for unit in (self.unit, self.unit, self.unit, anak, anak):
            user = make_user(f'kp{ResponSurvei.objects.count()}', 'ADMIN_RS')
            PenugasanPMKP.objects.create(user=user, unit=unit, peran='PENGUMPUL_DATA')
            r = self.petugas(self.jawaban(2), unit=unit, user=user)
            self.pada(r, datetime(TAHUN, 6, 1, tzinfo=tz.utc))
        self.assertEqual(len(self.survei_kandidat()), 16)
        ResponSurvei.objects.update(tanggal_periode=datetime(TAHUN + 1, 6, 1).date())
        self.assertEqual(self.survei_kandidat(), [])

    def test_layar_menulis_respons_belum_cukup(self):
        self.lampau()
        login(self.client, self.kepala)
        url = reverse('akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=5'
        isi = self.client.get(url).content.decode()
        self.assertIn('respons belum cukup', isi)
        for _ in range(4):
            self.lampau()
        self.assertNotIn('respons belum cukup', self.client.get(url).content.decode())


class KunciTerpakaiTests(SurveiDasar):
    def isi(self, **ubah):
        return {'saran_1': 'Ramah', 'saran_2': 'Kipas', 'kunci_kirim': self.kunci,
                'identitas': {'hubungan': 'Pasien'}, **ubah}

    def setUp(self):
        super().setUp()
        self.kunci = uuid.uuid4()

    def test_isi_sama_setelah_dinormalkan_adalah_kiriman_ganda(self):
        pertama = self.publik(**self.isi(saran_1='x' * 1000))
        kedua = self.publik(**self.isi(
            saran_1=' ' + 'x' * 1000 + 'lebih', saran_2='Ki\x00pas ',
            identitas={'hubungan': 'Pasien', 'tanggal_pengisian': '2001-01-01', 'lain': 'y'}))
        self.assertEqual(kedua.pk, pertama.pk)
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_isi_berbeda_tidak_disimpan_dan_tidak_dianggap_berhasil(self):
        self.publik(**self.isi())
        for nama, jawaban, ubah in (
                ('jawaban', self.jawaban(D1=5), {}),
                ('saran_1', None, {'saran_1': 'Lain'}),
                ('saran_2', None, {'saran_2': ''}),
                ('identitas', None, {'identitas': {'hubungan': 'Keluarga'}})):
            with self.subTest(nama=nama), self.assertRaises(survei.IsianBerbeda) as ditangkap:
                self.publik(jawaban, **self.isi(**ubah))
            self.assertNotIn('Ramah', str(ditangkap.exception))
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_petugas_no_rm_atau_tanggal_berbeda(self):
        isi = {'kunci_kirim': self.kunci, 'no_rm': '001',
               'identitas': {'tanggal_pengisian': '2025-03-01'}}
        pertama = self.petugas(**isi)
        self.assertEqual(self.petugas(**{**isi, 'no_rm': ' 001 '}).pk, pertama.pk)
        for ubah in ({'no_rm': '002'}, {'identitas': {'tanggal_pengisian': '2025-03-02'}}):
            with self.subTest(ubah=ubah), self.assertRaises(survei.IsianBerbeda):
                self.petugas(**{**isi, **ubah})
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_isi_berbeda_pada_jalur_integrity_error(self):
        pertama = self.publik(**self.isi())
        for ubah, sama in (({}, True), ({'saran_1': 'Lain'}, False)):
            with self.subTest(sama=sama), mock.patch.object(
                    survei, '_respons_terkirim', side_effect=[None, pertama]):
                if sama:
                    self.assertEqual(self.publik(**self.isi(**ubah)).pk, pertama.pk)
                    continue
                with self.assertRaises(survei.IsianBerbeda) as ditangkap:
                    self.publik(**self.isi(**ubah))
                self.assertTrue(ditangkap.exception.__suppress_context__)

    def test_petugas_menolak_unit_nonaktif(self):
        type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'Unit ini tidak aktif'):
            self.petugas()
        self.assertFalse(ResponSurvei.objects.exists())
