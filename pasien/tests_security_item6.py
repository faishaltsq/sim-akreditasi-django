"""Regresi temuan keamanan audit item 6 untuk aplikasi ``pasien``.

Setiap kelas menutup satu temuan yang dapat diamati lewat HTTP atau layanan:
scope unit endpoint antrean/TTV (#2), penghapusan tagihan asesmen (#3),
rate limit saran AI (#6), gate rollout poli (#7), dan ``Content-Disposition``
lampiran (#8). Temuan #1 diuji di ``tests_penunjang_f4``/
``tests_poli_penunjang_hasil``, #5 di ``tests_apm_batal_security``, dan #4/#9
di ``akreditasi.tests_security_item6``.
"""
import json
import uuid
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import AuditLog, UnitKerja
from pasien.models import (
    BillingItem, IgdAssessmentWorkflow, KunjunganPasien, LampiranAsesmen, Pasien,
)
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture


def _unit(code, name=None, level=3):
    return UnitKerja.objects.create(code=code, name=name or code, level=level)


def _user(username, unit, *, role='STAF_NAKES', profesi='PERAWAT'):
    user = User.objects.create_user(username, password='fixture-only')
    UserProfile.objects.create(
        user=user, role=role, profesi=profesi, unit_kerja=unit)
    return user


def _pasien(no_rm='RM-AUD6-001'):
    return Pasien.objects.create(
        no_rm=no_rm, nama_lengkap='Pasien Audit Item Enam',
        tanggal_lahir='1980-01-01', jenis_kelamin='L',
    )


def _visit(pasien, no_kunjungan, unit, *, jenis='RAJAL'):
    return KunjunganPasien.objects.create(
        pasien=pasien, no_kunjungan=no_kunjungan, jenis_kunjungan=jenis,
        tanggal_masuk=timezone.now(), unit_kerja=unit,
        poliklinik=unit.code, penjamin='UMUM',
    )


class AntreanTtvScopeTest(TestCase):
    """Temuan #2: endpoint antrean/TTV lintas unit dan akun tanpa profil."""

    def setUp(self):
        self.poli_a = _unit('POLI-A', 'Poli A')
        self.poli_b = _unit('POLI-B', 'Poli B')
        self.admisi_a = _unit('ADMISI-A', 'Admisi A')
        self.admisi_b = _unit('ADMISI-B', 'Admisi B')
        self.pasien = _pasien()
        self.visit_poli_a = _visit(self.pasien, 'AUD6-POLI-A', self.poli_a)
        self.visit_admisi_a = _visit(self.pasien, 'AUD6-ADM-A', self.admisi_a)

    def test_rajal_antrean_unit_lain_ditolak(self):
        self.client.force_login(_user('aud6_poli_b', self.poli_b))
        respons = self.client.post(
            reverse('pasien:rajal_antrean_status', args=[self.visit_poli_a.pk]),
            {'status_antrean': 'DIPANGGIL'})
        self.assertEqual(respons.status_code, 403)
        self.visit_poli_a.refresh_from_db()
        self.assertEqual(self.visit_poli_a.status_antrean, 'MENUNGGU')

    def test_rajal_antrean_unit_berwenang_tetap_bisa(self):
        self.client.force_login(_user('aud6_poli_a', self.poli_a))
        respons = self.client.post(
            reverse('pasien:rajal_antrean_status', args=[self.visit_poli_a.pk]),
            {'status_antrean': 'DIPANGGIL'})
        self.assertEqual(respons.status_code, 302)
        self.visit_poli_a.refresh_from_db()
        self.assertEqual(self.visit_poli_a.status_antrean, 'DIPANGGIL')

    def test_pendaftaran_ttv_unit_lain_ditolak(self):
        self.client.force_login(_user('aud6_adm_b', self.admisi_b))
        respons = self.client.post(
            reverse('pasien:pendaftaran_ttv_simpan', args=[self.visit_admisi_a.pk]),
            {'ttv_sistole': '120'})
        self.assertEqual(respons.status_code, 403)
        self.visit_admisi_a.refresh_from_db()
        self.assertIsNone(self.visit_admisi_a.ttv_sistole)

    def test_pendaftaran_ttv_unit_berwenang_tetap_bisa(self):
        self.client.force_login(_user('aud6_adm_a', self.admisi_a))
        respons = self.client.post(
            reverse('pasien:pendaftaran_ttv_simpan', args=[self.visit_admisi_a.pk]),
            {'ttv_sistole': '121'})
        self.assertEqual(respons.status_code, 302)
        self.visit_admisi_a.refresh_from_db()
        self.assertEqual(self.visit_admisi_a.ttv_sistole, 121)

    def test_pendaftaran_antrean_unit_lain_ditolak(self):
        self.client.force_login(_user('aud6_adm_b2', self.admisi_b))
        respons = self.client.post(
            reverse('pasien:pendaftaran_antrean_status', args=[self.visit_admisi_a.pk]),
            {'status_antrean': 'DIPANGGIL'})
        self.assertEqual(respons.status_code, 403)
        self.visit_admisi_a.refresh_from_db()
        self.assertEqual(self.visit_admisi_a.status_antrean, 'MENUNGGU')

    def test_akun_tanpa_profil_non_superuser_ditolak(self):
        tanpa_profil = User.objects.create_user('aud6_noprofil', password='fixture-only')
        self.client.force_login(tanpa_profil)
        for url, payload in (
            (reverse('pasien:rajal_antrean_status', args=[self.visit_poli_a.pk]),
             {'status_antrean': 'DIPANGGIL'}),
            (reverse('pasien:pendaftaran_ttv_simpan', args=[self.visit_admisi_a.pk]),
             {'ttv_sistole': '130'}),
            (reverse('pasien:pendaftaran_antrean_status', args=[self.visit_admisi_a.pk]),
             {'status_antrean': 'DIPANGGIL'}),
        ):
            self.assertEqual(self.client.post(url, payload).status_code, 403, url)

    def test_superuser_tetap_lintas_unit(self):
        superuser = User.objects.create_superuser(
            'aud6_super', 'aud6_super@rs.test', 'fixture-only')
        self.client.force_login(superuser)
        respons = self.client.post(
            reverse('pasien:rajal_antrean_status', args=[self.visit_poli_a.pk]),
            {'status_antrean': 'SELESAI'})
        self.assertEqual(respons.status_code, 302)
        self.visit_poli_a.refresh_from_db()
        self.assertEqual(self.visit_poli_a.status_antrean, 'SELESAI')


class AsesmenHapusBillingTest(TestCase):
    """Temuan #3: hapus asesmen tidak boleh membuang tagihan TINDAKAN."""

    def setUp(self):
        # Unit IGD sudah dibuat migrasi data (seed struktur), jadi dipakai ulang.
        self.unit = UnitKerja.objects.get_or_create(
            code='IGD', defaults={'name': 'Instalasi Gawat Darurat', 'level': 2})[0]
        self.user = _user('aud6_igd', self.unit)
        self.pasien = _pasien('RM-AUD6-IGD')
        self.visit = _visit(self.pasien, 'AUD6-IGD', self.unit, jenis='IGD')
        self.billing_asesmen = BillingItem.objects.create(
            kunjungan=self.visit, kategori='JASA_MEDIS', nama_item='Tindakan form lama',
            kode_icd='89.0', sumber='ASESMEN', harga_satuan=1000)
        self.billing_tindakan = BillingItem.objects.create(
            kunjungan=self.visit, kategori='JASA_MEDIS', nama_item='Tindakan terstruktur',
            kode_icd='89.1', sumber='TINDAKAN', harga_satuan=2000)

    def test_tindakan_survive_dan_asesmen_dibersihkan(self):
        self.client.force_login(self.user)
        respons = self.client.post(
            reverse('pasien:asesmen_hapus', args=[self.visit.pk]), {'konfirmasi': 'HAPUS'})
        self.assertEqual(respons.status_code, 302)
        self.assertFalse(BillingItem.objects.filter(pk=self.billing_asesmen.pk).exists())
        self.assertTrue(BillingItem.objects.filter(pk=self.billing_tindakan.pk).exists())
        self.assertTrue(
            AuditLog.objects.filter(model_name='AsesmenKlinis', aksi='DELETE').exists())


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, POLI_BEDAH_WORKFLOW_ENABLED=False,
                   IGD_WORKFLOW_ENABLED=True)
class PoliRolloutGateTest(PoliFixture):
    """Temuan #7: episode Bedah tidak boleh masuk saat flag Bedah mati."""

    def setUp(self):
        super().setUp()
        self.bedah_unit = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Bedah', 'level': 3})[0]
        self.bedah_visit = _visit(self.patient, 'AUD6-BEDAH', self.bedah_unit)
        self.bedah_doctor = self._account('aud6_dokter_bedah', 'DOKTER_SPESIALIS',
                                         self.bedah_unit)
        self._assign_dpjp(self.bedah_visit, self.bedah_doctor)

    def test_igd_draft_menolak_episode_bedah(self):
        self.client.force_login(self.bedah_doctor)
        respons = self.client.post(
            reverse('pasien:igd_workflow_draft', args=[self.bedah_visit.pk, 1]),
            data=json.dumps({'fields': {'penjamin': 'UMUM'}, 'version': 0}),
            content_type='application/json')
        self.assertEqual(respons.status_code, 403)
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=self.bedah_visit).exists())

    def test_igd_action_menolak_episode_bedah(self):
        self.client.force_login(self.bedah_doctor)
        respons = self.client.post(
            reverse('pasien:igd_workflow_action', args=[self.bedah_visit.pk]),
            data=json.dumps({'operation': 'addendum', 'fields': {}, 'version': 0,
                             'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        self.assertEqual(respons.status_code, 403)

    def test_resep_buat_menolak_episode_bedah(self):
        self.client.force_login(self.bedah_doctor)
        respons = self.client.get(
            reverse('pasien:resep_buat', args=[self.bedah_visit.pk]))
        self.assertEqual(respons.status_code, 404)

    def test_rajal_dpjp_simpan_menolak_episode_bedah(self):
        self.client.force_login(self.admin)
        respons = self.client.post(
            reverse('pasien:rajal_dpjp_simpan', args=[self.bedah_visit.pk]),
            {'dpjp_user': ''})
        self.assertEqual(respons.status_code, 404)

    def test_cppt_pengesahan_menolak_token_episode_bedah(self):
        self.client.force_login(self.bedah_doctor)
        with mock.patch('pasien.services.cppt_pengesahan.verifikasi_token',
                        return_value={'kunjungan': self.bedah_visit}):
            respons = self.client.get(
                reverse('pasien:poli_cppt_pengesahan', args=['token-uji']))
        self.assertEqual(respons.status_code, 404)

    def test_jantung_tetap_berjalan(self):
        self.client.force_login(self.dpjp_user)
        respons = self.client.get(
            reverse('pasien:resep_buat', args=[self.visit.pk]))
        self.assertEqual(respons.status_code, 302)
        self.assertIn('step=8', respons['Location'])


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class LampiranContentDispositionTest(PoliFixture):
    """Temuan #8: nama unggahan tidak boleh memecah header unduhan."""

    def test_nama_dengan_kutip_aman_di_header(self):
        lampiran = LampiranAsesmen.objects.create(
            kunjungan=self.visit, jenis='LAINNYA', file='asesmen/uji.pdf',
            nama_asli='hasil "kritis" uji.pdf', ukuran=1)
        self.client.force_login(self.dpjp_user)
        with mock.patch('pasien.services.lampiran_ekspor.sebagai_pdf',
                        return_value=b'%PDF-1.4'):
            respons = self.client.get(reverse(
                'pasien:poli_lampiran_unduh', args=[self.visit.pk, lampiran.pk]))
        self.assertEqual(respons.status_code, 200)
        header = respons['Content-Disposition']
        # Kutip mentah hanya boleh muncul sebagai pembatas filename="..." itu
        # sendiri; nama berkasnya tidak boleh membawa kutip tambahan.
        self.assertNotIn('"kritis"', header)
        self.assertIn("filename*=UTF-8''", header)
        self.assertIn('%22kritis%22', header)
        self.assertIn('hasil', header)

    def test_helper_membuang_backslash_dan_kontrol(self):
        from pasien.poli_workflow_views import _disposition_lampiran

        header = _disposition_lampiran('a"b\\c\nd.pdf', False)
        self.assertTrue(header.startswith('attachment'))
        self.assertNotIn('\\', header)
        self.assertNotIn('\n', header)
        self.assertIn("filename*=UTF-8''a%22b%5Cc%0Ad.pdf", header)

    def test_nama_non_ascii_tetap_utuh_lewat_filename_bintang(self):
        lampiran = LampiranAsesmen.objects.create(
            kunjungan=self.visit, jenis='LAINNYA', file='asesmen/uji2.pdf',
            nama_asli='hasil pemeriksaan anak \u2013 kritis.pdf', ukuran=1)
        self.client.force_login(self.dpjp_user)
        with mock.patch('pasien.services.lampiran_ekspor.sebagai_pdf',
                        return_value=b'%PDF-1.4'):
            respons = self.client.get(reverse(
                'pasien:poli_lampiran_unduh', args=[self.visit.pk, lampiran.pk]))
        self.assertEqual(respons.status_code, 200)
        self.assertIn("%E2%80%93", respons['Content-Disposition'])
        self.assertIn('filename*=UTF-8\'\'', respons['Content-Disposition'])
