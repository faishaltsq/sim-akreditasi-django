"""Task 1.2: Poli Bedah Langkah 1 dan 2 (identitas, red flags, alur Cito)."""
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, Pasien
from pasien.services.igd_assessment_workflow import (
    WorkflowValidation, get_visit, poli_for_pk, save_step,
)
from pasien.services.poli_transfer import transfer_to_igd
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture

BEDAH = 'RAJAL_BEDAH'


class BedahFixture(PoliFixture):
    """Fixture Jantung ditambah unit POLI-BEDAH, perawat, dan DPJP bedah."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.unit_b = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3},
        )[0]
        cls.dpjp_b = cls._account('dpjp_bedah', 'DOKTER_SPESIALIS', cls.unit_b)
        cls.nurse_b = cls._account('perawat_bedah', 'PERAWAT', cls.unit_b)
        cls.patient_b = Pasien.objects.create(
            no_rm='QA-POLI-BEDAH', nama_lengkap='Pasien Uji Bedah',
            tanggal_lahir='1980-02-02', jenis_kelamin='L',
        )
        cls.visit_b = cls.visit_bedah('QA-BDH-1')

    @classmethod
    def visit_bedah(cls, nomor, *, dpjp=True):
        visit = KunjunganPasien.objects.create(
            pasien=cls.patient_b, no_kunjungan=nomor, jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=cls.unit_b, poliklinik='POLI_BEDAH',
        )
        if dpjp:
            cls._assign_dpjp(visit, cls.dpjp_b)
        return visit


class PoliUntukKunjunganTest(BedahFixture):
    def test_kunjungan_bedah_menurunkan_spec_bedah(self):
        self.assertEqual(poli_for_pk(self.visit_b.pk).service_line, BEDAH)

    def test_kunjungan_jantung_tetap_spec_jantung(self):
        self.assertEqual(poli_for_pk(self.visit.pk).service_line, 'RAJAL_JANTUNG')

    def test_unit_lain_ditolak_bukan_jatuh_ke_jantung(self):
        lain = self.make_visit('QA-PD-1', unit=self.other_unit)
        with self.assertRaises(PermissionDenied):
            poli_for_pk(lain.pk)

    def test_kunjungan_igd_ditolak(self):
        igd = KunjunganPasien.objects.create(
            pasien=self.patient_b, no_kunjungan='QA-IGD-1', jenis_kunjungan='IGD',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b)
        with self.assertRaises(PermissionDenied):
            poli_for_pk(igd.pk)

    def test_kunjungan_tak_ada_404(self):
        with self.assertRaises(Http404):
            poli_for_pk(999999)


@override_settings(STORAGES=TEST_STORAGES)
class BedahViewTest(BedahFixture):
    def buka(self, user, visit, step=2):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})

    def test_langkah_2_bedah_memakai_skema_bedah(self):
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Skrining red flags bedah')
        self.assertNotContains(resp, 'Red flag kardiovaskular')
        self.assertEqual(resp.context['step_total'], 10)

    def test_perawat_jantung_tidak_membaca_kunjungan_bedah(self):
        self.assertEqual(self.buka(self.nurse, self.visit_b).status_code, 403)

    def test_perawat_bedah_tidak_membaca_kunjungan_jantung(self):
        self.assertEqual(self.buka(self.nurse_b, self.visit).status_code, 403)

    def test_flag_bedah_mati_menjawab_404_dan_jantung_tetap_hidup(self):
        with override_settings(POLI_BEDAH_WORKFLOW_ENABLED=False):
            self.assertEqual(self.buka(self.nurse_b, self.visit_b).status_code, 404)
            self.assertEqual(self.buka(self.nurse, self.visit).status_code, 200)

    def test_langkah_di_luar_sepuluh_ditolak(self):
        self.assertEqual(self.buka(self.nurse_b, self.visit_b, step=11).status_code, 400)


class BedahRedFlagTest(BedahFixture):
    def simpan(self, visit, payload, version=0, user=None):
        return save_step(visit.pk, user or self.nurse_b, 2, payload, version, service_line=BEDAH)

    def test_red_flag_menyimpan_kode_dan_stempel_waktu(self):
        self.simpan(self.visit_b, {'red_flag_bedah': 'PERITONITIS'})
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.red_flag_kardio, 'PERITONITIS')
        self.assertIsNotNone(self.visit_b.red_flag_at)

    def test_mengganti_red_flag_tidak_menggeser_jam_skrining_pertama(self):
        self.simpan(self.visit_b, {'red_flag_bedah': 'PERITONITIS'})
        self.visit_b.refresh_from_db()
        pertama = self.visit_b.red_flag_at
        self.simpan(self.visit_b, {'red_flag_bedah': 'HERNIA_INKARSERATA'}, version=1)
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.red_flag_kardio, 'HERNIA_INKARSERATA')
        self.assertEqual(self.visit_b.red_flag_at, pertama)

    def test_mengosongkan_red_flag_menghapus_kolom_dan_stempel(self):
        self.simpan(self.visit_b, {'red_flag_bedah': 'PERDARAHAN_AKTIF'})
        self.simpan(self.visit_b, {'red_flag_bedah': ''}, version=1)
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.red_flag_kardio, '')
        self.assertIsNone(self.visit_b.red_flag_at)

    def test_kode_kardio_ditolak_pada_bedah(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(self.visit_b, {'red_flag_bedah': 'ANGINA'})
        self.assertIn('red_flag_bedah', ctx.exception.errors)

    def test_field_jantung_ditolak_pada_skema_bedah(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(self.visit_b, {'red_flag_kardio': 'ANGINA'})
        self.assertIn('__all__', ctx.exception.errors)

    def test_dpjp_wajib_sebelum_langkah_klinis(self):
        """S13: Lapis 1 (Langkah 1-6) boleh diisi perawat tanpa DPJP; Langkah 7 ke atas tetap ditolak."""
        tanpa = self.visit_bedah('QA-BDH-TANPA', dpjp=False)
        save_step(tanpa.pk, self.nurse_b, 2, {'red_flag_bedah': 'PERITONITIS'}, 0,
                  service_line=BEDAH)
        with self.assertRaises(PermissionDenied):
            save_step(tanpa.pk, self.nurse_b, 7, {'status_radiologi_bedah': 'BELUM_DIORDER'},
                      1, service_line=BEDAH)
        with self.assertRaises(PermissionDenied):
            get_visit(tanpa.pk, self.nurse_b, write=True, service_line=BEDAH)


class BedahCitoTest(BedahFixture):
    def test_cito_memindahkan_kunjungan_dengan_penanda_bedah(self):
        save_step(self.visit_b.pk, self.nurse_b, 2,
                  {'red_flag_bedah': 'ABSES_SEPSIS', 'alur_awal_bedah': 'RUJUK_IGD_CITO'},
                  0, service_line=BEDAH)
        igd, baru = transfer_to_igd(self.visit_b.pk, self.nurse_b)
        self.assertTrue(baru)
        self.assertEqual(igd.jenis_kunjungan, 'IGD')
        self.assertEqual(igd.triage, 'MERAH')
        self.assertIn('Transfer cito dari Poli Bedah', igd.catatan_admisi)
        self.assertIn('Abses Luas', igd.catatan_admisi)
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.status, 'DISPOSISI')
        self.assertEqual(self.visit_b.status_antrean, 'SELESAI')

    def test_cito_kedua_kali_mengembalikan_episode_yang_sama(self):
        save_step(self.visit_b.pk, self.nurse_b, 2, {'red_flag_bedah': 'HERNIA_INKARSERATA'},
                  0, service_line=BEDAH)
        pertama, _ = transfer_to_igd(self.visit_b.pk, self.nurse_b)
        kedua, baru = transfer_to_igd(self.visit_b.pk, self.nurse_b)
        self.assertFalse(baru)
        self.assertEqual(pertama.pk, kedua.pk)

    def test_cito_tanpa_red_flag_ditolak_dengan_pesan_bedah(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            transfer_to_igd(self.visit_b.pk, self.nurse_b)
        self.assertIn('red flag bedah', ctx.exception.errors['__all__'][0])

    def test_perawat_jantung_tidak_dapat_memindahkan_kunjungan_bedah(self):
        save_step(self.visit_b.pk, self.nurse_b, 2, {'red_flag_bedah': 'PERITONITIS'},
                  0, service_line=BEDAH)
        with self.assertRaises(PermissionDenied):
            transfer_to_igd(self.visit_b.pk, self.nurse)
