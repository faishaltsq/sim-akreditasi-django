"""Task 6.5: kunci blokir SOAP/langkah Bedah tanpa DPJP aktif (ADR-11 butir 4, dengan pengecualian Lapis 1 S13) dan tombol Cek rujukan."""
import json
import uuid
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import CPPT, IgdAssessmentWorkflow, KunjunganPasien, PenugasanDpjpEpisode
from pasien.models import Pasien, RujukanBpjs
from pasien.services import throttle
from pasien.services.bpjs_vclaim import BridgingError
from pasien.tests_poli_langkah9_f6 import SOAP, Langkah9Fixture
from pasien.tests_poli_workflow import TEST_STORAGES

BEDAH = 'RAJAL_BEDAH'


class BedahSoapFixture(Langkah9Fixture):
    """Tumpukan kredensial Langkah9Fixture dipindahkan ke unit POLI-BEDAH; kunjungan Bedah tanpa DPJP."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from sdm.models import PenugasanKlinis, PengajuanKredensial, PrivilegeSnapshot

        cls.unit_b = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3},
        )[0]
        PengajuanKredensial.objects.filter(unit_kerja=cls.unit).update(unit_kerja=cls.unit_b)
        PenugasanKlinis.objects.filter(unit_kerja=cls.unit).update(unit_kerja=cls.unit_b)
        PrivilegeSnapshot.objects.filter(unit_kerja=cls.unit).update(unit_kerja=cls.unit_b)
        for akun in (cls.doctor, cls.other_doctor, cls.nurse):
            UserProfile.objects.filter(user=akun).update(unit_kerja=cls.unit_b)
        cls.nurse_jantung = cls._account('qa65-perawat-jantung', 'PERAWAT')
        cls.kasir = cls._account('qa65-rekam-medis', 'PEREKAM_MEDIS')
        UserProfile.objects.filter(user=cls.kasir).update(unit_kerja=cls.unit_b)
        cls.patient_b = Pasien.objects.create(
            no_rm='QA-65', nama_lengkap='Pasien Uji Bedah 65',
            tanggal_lahir='1980-02-02', jenis_kelamin='L',
        )

    @classmethod
    def visit_bedah(cls, nomor, *, dpjp=0):
        visit = KunjunganPasien.objects.create(
            pasien=cls.patient_b, no_kunjungan=nomor, jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=cls.unit_b, poliklinik='POLI_BEDAH',
            penjamin='BPJS', no_sep=f'SEP-{nomor}',
        )
        today = timezone.localdate()
        for dokter in [cls.doctor, cls.other_doctor][:dpjp]:
            PenugasanDpjpEpisode.objects.create(
                visit=visit, doctor=dokter, unit=cls.unit_b, assignment_type='PRIMARY',
                valid_from=today, valid_until=today + timedelta(days=30), is_active=True,
                source_version='QA-65', assigned_by=cls.admin,
            )
        return visit

    def post_aksi(self, visit, **ubah):
        body = {'operation': 'cppt_create',
                'fields': {'service_id': self.service.pk, 'format_code': 'SOAP', 'payload': dict(SOAP)},
                'version': 0, 'request_id': str(uuid.uuid4())}
        body.update(ubah)
        return self.client.post(reverse('pasien:poli_workflow_action', args=[visit.pk]),
                                data=json.dumps(body), content_type='application/json')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class KunciDpjpBedahTest(BedahSoapFixture):
    """Tes pengunci: SOAP tetap diblokir tanpa DPJP; Lapis 1 Bedah terbuka untuk perawat (S13)."""

    def test_soap_bedah_ditolak_tanpa_dpjp_aktif(self):
        visit = self.visit_bedah('QA65-SOAP-1')
        self.client.force_login(self.doctor)
        res = self.post_aksi(visit)
        self.assertEqual(res.status_code, 403)
        self.assertIn('Episode belum memiliki DPJP aktif', res.json()['error'])
        self.assertFalse(CPPT.objects.filter(kunjungan=visit).exists())
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=visit).exists())

    def test_soap_bedah_ditolak_bila_dpjp_ambigu(self):
        visit = self.visit_bedah('QA65-SOAP-2', dpjp=2)
        self.client.force_login(self.doctor)
        res = self.post_aksi(visit)
        self.assertEqual(res.status_code, 403)
        self.assertIn('Penugasan DPJP ambigu', res.json()['error'])
        self.assertFalse(CPPT.objects.filter(kunjungan=visit).exists())
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=visit).exists())

    def test_soap_bedah_tersimpan_setelah_dpjp_ditetapkan(self):
        # CPPT profesional (cppt_create) hanya untuk Jantung (F6.1); catatan SOAP Bedah
        # disimpan di Langkah 9 (cppt_ringkas). Tanpa DPJP ditolak, dengan DPJP tersimpan.
        tanpa = self.visit_bedah('QA65-SOAP-3')
        dengan = self.visit_bedah('QA65-SOAP-4', dpjp=1)
        self.client.force_login(self.nurse)
        isi = {'cppt_ringkas': 'S: nyeri luka. O: luka kering. A: membaik. P: kontrol.'}
        tolak = self.client.post(reverse('pasien:poli_workflow_draft', args=[tanpa.pk, 9]),
                                 data=json.dumps({'fields': isi, 'version': 0}),
                                 content_type='application/json')
        self.assertEqual(tolak.status_code, 403)
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=tanpa).exists())
        ok = self.client.post(reverse('pasien:poli_workflow_draft', args=[dengan.pk, 9]),
                              data=json.dumps({'fields': isi, 'version': 0}),
                              content_type='application/json')
        self.assertEqual(ok.status_code, 200, ok.content[:400])
        workflow = IgdAssessmentWorkflow.objects.get(kunjungan=dengan)
        self.assertEqual(workflow.service_line, BEDAH)
        self.assertEqual(workflow.draft_payload['9']['cppt_ringkas'], isi['cppt_ringkas'])

    def test_perawat_boleh_isi_lapis1_bedah_tanpa_dpjp_aktif(self):
        """S13: perawat Poli Bedah mengisi Langkah 1-6 sebelum DPJP ditetapkan."""
        visit = self.visit_bedah('QA65-STEP-1')
        self.client.force_login(self.nurse)
        res = self.client.post(
            reverse('pasien:poli_workflow_draft', args=[visit.pk, 1]),
            data=json.dumps({'fields': {'penjamin_bedah': 'UMUM'}, 'version': 0}),
            content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content[:400])
        workflow = IgdAssessmentWorkflow.objects.get(kunjungan=visit)
        self.assertEqual(workflow.draft_payload['1']['penjamin_bedah'], 'UMUM')

    def test_lapis1_tanpa_dpjp_hanya_bedah_dan_hanya_perawat(self):
        from pasien.services.poli_rbac import (
            LAPIS1_TANPA_DPJP, READONLY_TANPA_DPJP, alasan_hanya_baca, boleh_tanpa_dpjp,
        )
        visit = self.visit_bedah('QA65-STEP-S13')
        for step in range(1, 11):
            harapan = step in LAPIS1_TANPA_DPJP
            self.assertEqual(boleh_tanpa_dpjp(visit, step, user=self.nurse), harapan, f'langkah {step}')
            self.assertFalse(boleh_tanpa_dpjp(visit, step, user=self.doctor), f'langkah {step}')
        self.assertEqual(alasan_hanya_baca(self.nurse, visit, 1, None), '')
        self.assertEqual(alasan_hanya_baca(self.nurse, visit, 7, None), READONLY_TANPA_DPJP)
        self.assertEqual(alasan_hanya_baca(self.doctor, visit, 1, None), READONLY_TANPA_DPJP)
        jantung = KunjunganPasien.objects.create(
            pasien=self.patient_b, no_kunjungan='QA65-JTG-1', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit, poliklinik='POLI_JANTUNG',
            penjamin='BPJS',
        )
        self.assertFalse(boleh_tanpa_dpjp(jantung, 1, user=self.nurse))
        self.assertEqual(alasan_hanya_baca(self.nurse, jantung, 1, None), READONLY_TANPA_DPJP)

    def test_perawat_ditolak_di_langkah_7_tanpa_dpjp_aktif(self):
        visit = self.visit_bedah('QA65-STEP-7')
        self.client.force_login(self.nurse)
        res = self.client.post(
            reverse('pasien:poli_workflow_draft', args=[visit.pk, 7]),
            data=json.dumps({'fields': {'status_radiologi_bedah': 'BELUM_DIORDER'}, 'version': 0}),
            content_type='application/json')
        self.assertEqual(res.status_code, 403)
        self.assertIn('Episode belum memiliki DPJP aktif', res.json()['error'])
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=visit).exists())

    def test_perawat_ditolak_tanpa_dpjp_bila_penugasan_ambigu(self):
        visit = self.visit_bedah('QA65-STEP-AMB', dpjp=2)
        self.client.force_login(self.nurse)
        res = self.client.post(
            reverse('pasien:poli_workflow_draft', args=[visit.pk, 1]),
            data=json.dumps({'fields': {'penjamin_bedah': 'UMUM'}, 'version': 0}),
            content_type='application/json')
        self.assertEqual(res.status_code, 403)
        self.assertIn('Penugasan DPJP ambigu', res.json()['error'])
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=visit).exists())


NOMOR = 'RJ0123456789'
NO_KARTU = '0001234567890'
HASIL = {'mode': 'LIVE', 'ditemukan': True, 'no_rujukan': NOMOR, 'nama_peserta': 'PESERTA UJI',
         'no_kartu': NO_KARTU}
PATCH_VALIDASI = 'pasien.services.bpjs_vclaim.validasi_rujukan'


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class CekRujukanTest(BedahSoapFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.visit_r = cls.visit_bedah('QA65-RUJ-1', dpjp=1)
        Pasien.objects.filter(pk=cls.visit_r.pasien_id).update(no_bpjs=NO_KARTU)

    def url(self, visit=None):
        return reverse('pasien:poli_cek_rujukan', args=[(visit or self.visit_r).pk])

    def kirim(self, nomor=NOMOR, user=None):
        self.client.force_login(user or self.nurse)
        return self.client.post(self.url(), {'no_rujukan': nomor})

    def assertTidakMenyimpan(self):
        self.visit_r.refresh_from_db()
        self.assertIsNone(self.visit_r.rujukan_id)
        self.assertEqual(self.visit_r.no_sep, 'SEP-QA65-RUJ-1')
        self.assertFalse(RujukanBpjs.objects.exists())

    def test_cek_rujukan_tombol_tampil_hanya_saat_mode_aktif(self):
        self.client.force_login(self.nurse)
        halaman = reverse('pasien:poli_workflow', args=[self.visit_r.pk])
        with mock.patch('pasien.services.bpjs_vclaim._is_live_mode', return_value=False), \
                mock.patch('pasien.services.bpjs_vclaim.simulation_allowed', return_value=False):
            res = self.client.get(halaman, {'step': 1})
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, 'data-poli-cek-rujukan')
        with mock.patch('pasien.services.bpjs_vclaim._is_live_mode', return_value=False), \
                mock.patch('pasien.services.bpjs_vclaim.simulation_allowed', return_value=True):
            res = self.client.get(halaman, {'step': 1})
        self.assertContains(res, 'data-poli-cek-rujukan')
        self.assertContains(res, 'data-poli-cek-rujukan-input')
        self.assertContains(res, 'data-poli-cek-rujukan-hasil')
        self.assertContains(res, self.url())
        with mock.patch('pasien.services.bpjs_vclaim._is_live_mode', return_value=True), \
                mock.patch('pasien.services.bpjs_vclaim.simulation_allowed', return_value=False):
            res = self.client.get(halaman, {'step': 1})
        self.assertContains(res, 'data-poli-cek-rujukan')

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
    def test_tombol_tidak_tampil_di_poli_jantung(self):
        self.client.force_login(self.nurse_jantung)
        with mock.patch('pasien.services.bpjs_vclaim.simulation_allowed', return_value=True):
            res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 1})
        self.assertNotContains(res, 'data-poli-cek-rujukan')

    def test_cek_rujukan_memakai_validasi_rujukan_dan_tidak_menyimpan(self):
        with mock.patch(PATCH_VALIDASI, return_value=dict(HASIL)) as validasi:
            res = self.kirim()
        self.assertEqual(res.status_code, 200)
        validasi.assert_called_once()
        self.assertEqual(validasi.call_args.args[0], NOMOR)
        corpus = res.json()
        self.assertTrue(corpus['ok'])
        self.assertEqual(corpus['data']['nama_peserta'], 'PESERTA UJI')
        self.assertTrue(corpus['pesan'])
        self.assertTidakMenyimpan()

    def test_cek_rujukan_kartu_cocok_dengan_spasi_dinormalisasi(self):
        hasil = dict(HASIL, no_kartu=' 000 1234567890 ')
        with mock.patch(PATCH_VALIDASI, return_value=hasil):
            res = self.kirim()
        self.assertTrue(res.json()['ok'])
        self.assertEqual(res.json()['data']['nama_peserta'], 'PESERTA UJI')

    def test_cek_rujukan_kartu_tidak_cocok_tanpa_identitas_dan_diagnosis(self):
        hasil = dict(HASIL, no_kartu='9999999999999', nama_diagnosa_awal='DIAGNOSIS RAHASIA',
                     nama_poli_tujuan='POLI X')
        with mock.patch(PATCH_VALIDASI, return_value=hasil):
            res = self.kirim()
        self.assertEqual(res.status_code, 200)
        corpus = res.json()
        self.assertFalse(corpus['ok'])
        self.assertIn('bukan milik pasien ini', corpus['pesan'])
        mentah = res.content.decode()
        for rahasia in ('PESERTA UJI', 'DIAGNOSIS RAHASIA', '9999999999999', 'POLI X', NO_KARTU):
            self.assertNotIn(rahasia, mentah)
        for kunci in ('nama_peserta', 'no_kartu', 'nama_diagnosa_awal', 'nama_poli_tujuan',
                      'nama_ppk_rujukan', 'nama_ppk_tujuan'):
            self.assertNotIn(kunci, corpus['data'] or {})

    def test_cek_rujukan_pasien_tanpa_bpjs_tanpa_identitas(self):
        Pasien.objects.filter(pk=self.visit_r.pasien_id).update(no_bpjs='')
        with mock.patch(PATCH_VALIDASI, return_value=dict(HASIL, nama_diagnosa_awal='DIAGNOSIS RAHASIA')):
            res = self.kirim()
        corpus = res.json()
        self.assertFalse(corpus['ok'])
        self.assertIn('belum tercatat', corpus['pesan'])
        mentah = res.content.decode()
        for rahasia in ('PESERTA UJI', 'DIAGNOSIS RAHASIA', NO_KARTU):
            self.assertNotIn(rahasia, mentah)

    def test_cek_rujukan_data_hanya_kunci_whitelist(self):
        hasil = dict(HASIL, raw={'x': 1}, catatan='privat', ppk_rujukan='123', no_rujukan=NOMOR,
                     diagnosa_awal='A01', poli_tujuan_bpjs='BED', jenis_rujukan='FKTP')
        with mock.patch(PATCH_VALIDASI, return_value=hasil):
            data = self.kirim().json()['data']
        boleh = {'nama_peserta', 'no_kartu', 'jenis_rujukan', 'tgl_rujukan', 'nama_ppk_rujukan',
                 'nama_ppk_tujuan', 'nama_poli_tujuan', 'nama_diagnosa_awal', 'mode'}
        self.assertLessEqual(set(data), boleh)
        for kunci in ('raw', 'catatan', 'no_rujukan', 'ppk_rujukan', 'diagnosa_awal', 'poli_tujuan_bpjs'):
            self.assertNotIn(kunci, data)

    def test_cek_rujukan_tercatat_di_audit_tanpa_nomor_rujukan_dan_kartu(self):
        from akreditasi.models import AuditLog
        antara = {'cocok': HASIL,
                  'tidak_cocok': dict(HASIL, no_kartu='9999999999999'),
                  'tidak_ditemukan': {'mode': 'LIVE', 'ditemukan': False, 'no_rujukan': NOMOR, 'alasan': 'x'}}
        for hasil, isi in antara.items():
            with self.subTest(hasil), mock.patch(PATCH_VALIDASI, return_value=dict(isi)):
                sebelum = AuditLog.objects.count()
                self.kirim()
                self.assertEqual(AuditLog.objects.count(), sebelum + 1)
                baris = AuditLog.objects.order_by('-pk').first()
                teks = f'{baris.object_repr} {baris.detail}'
                self.assertEqual(baris.user, self.nurse)
                self.assertIn(str(self.visit_r.pk), teks)
                self.assertIn(hasil, baris.detail)
                self.assertNotIn(NOMOR, teks)
                self.assertNotIn(NO_KARTU, teks)
                self.assertNotIn('9999999999999', teks)
        with mock.patch(PATCH_VALIDASI, side_effect=RuntimeError('boom')), \
                self.assertLogs('pasien.poli_workflow_views', level='WARNING'):
            sebelum = AuditLog.objects.count()
            self.kirim()
        self.assertEqual(AuditLog.objects.count(), sebelum + 1)
        self.assertIn('galat', AuditLog.objects.order_by('-pk').first().detail)

    def test_cek_rujukan_tidak_ditemukan_ok_false(self):
        with mock.patch(PATCH_VALIDASI, return_value={'mode': 'LIVE', 'ditemukan': False,
                                                       'no_rujukan': NOMOR, 'alasan': 'Tidak ada'}):
            res = self.kirim()
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()['ok'])
        self.assertIn('Tidak ada', res.json()['pesan'])

    def test_cek_rujukan_dibatasi_sepuluh_per_menit(self):
        with mock.patch(PATCH_VALIDASI, return_value=dict(HASIL)) as validasi:
            kode = [self.kirim().status_code for _ in range(11)]
        self.assertEqual(kode, [200] * 10 + [429])
        self.assertEqual(validasi.call_count, 10)

    def test_throttle_memakai_scope_dan_batas_ruling(self):
        with mock.patch(PATCH_VALIDASI, return_value=dict(HASIL)), \
                mock.patch.object(throttle, 'cek', return_value=True) as cek:
            self.kirim()
        cek.assert_called_once_with('cek-rujukan', str(self.nurse.pk), limit=10, window_detik=60)

    def test_cek_rujukan_nomor_kosong_atau_tidak_valid_400(self):
        for nomor in ('', '   ', 'abc', 'A' * 31, 'RJ 0123456789', 'RJ-0123456789', '0123456789\n/x'):
            with self.subTest(nomor=nomor), mock.patch(PATCH_VALIDASI) as validasi:
                res = self.kirim(nomor)
                self.assertEqual(res.status_code, 400)
                self.assertFalse(res.json()['ok'])
                self.assertTrue(res.json()['pesan'])
                validasi.assert_not_called()

    def test_nomor_mirip_path_tidak_pernah_sampai_ke_vclaim(self):
        for nomor in ('../Peserta/1', '1234567/../../x', 'abcdefgh?x=1', 'abcdefgh%2f1'):
            with self.subTest(nomor=nomor), mock.patch(PATCH_VALIDASI) as validasi:
                res = self.kirim(nomor)
                self.assertEqual(res.status_code, 400)
                validasi.assert_not_called()

    def test_nomor_dipangkas_spasinya(self):
        with mock.patch(PATCH_VALIDASI, return_value=dict(HASIL)) as validasi:
            res = self.kirim('  ' + NOMOR + ' ')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(validasi.call_args.args[0], NOMOR)

    def test_cek_rujukan_tamu_dan_peran_non_klinis_ditolak(self):
        with mock.patch(PATCH_VALIDASI) as validasi:
            tamu = self.client.post(self.url(), {'no_rujukan': NOMOR})
            self.assertEqual(tamu.status_code, 302)
            self.assertIn('login', tamu['Location'])
            for akun in (self.kasir, self.admin):
                with self.subTest(akun=akun.username):
                    self.assertEqual(self.kirim(NOMOR, akun).status_code, 403)
            validasi.assert_not_called()

    def test_hanya_post(self):
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(self.url()).status_code, 405)

    def test_csrf_ditegakkan(self):
        from django.test import Client
        klien = Client(enforce_csrf_checks=True)
        klien.force_login(self.nurse)
        with mock.patch(PATCH_VALIDASI) as validasi:
            res = klien.post(self.url(), {'no_rujukan': NOMOR})
        self.assertEqual(res.status_code, 403)
        validasi.assert_not_called()

    def test_poli_jantung_tidak_dilayani(self):
        self.client.force_login(self.nurse)
        res = self.client.post(reverse('pasien:poli_cek_rujukan', args=[self.visit.pk]),
                               {'no_rujukan': NOMOR})
        self.assertEqual(res.status_code, 404)

    def test_cek_rujukan_galat_bpjs_memberi_pesan_ramah_bukan_500(self):
        for galat in (BridgingError('TIMEOUT', 'detail internal rahasia'), RuntimeError('boom internal')):
            with self.subTest(galat=type(galat).__name__), \
                    mock.patch(PATCH_VALIDASI, side_effect=galat), \
                    self.assertLogs('pasien.poli_workflow_views', level='WARNING') as log:
                res = self.kirim()
            self.assertEqual(res.status_code, 200)
            corpus = res.json()
            self.assertFalse(corpus['ok'])
            self.assertTrue(corpus['pesan'])
            self.assertNotIn('rahasia', corpus['pesan'])
            self.assertNotIn('boom', corpus['pesan'])
            self.assertIsNone(corpus['data'])
            self.assertNotIn(NOMOR, ' '.join(log.output))
        self.assertTidakMenyimpan()
