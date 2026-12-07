"""Task 7.3 (G7): Triase Red Flags dan SOP Cito dibuka dari Langkah 2 Poli Bedah sebagai acuan."""
import io
import tempfile

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import EvidenceFile
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES, MEDIA_ROOT=tempfile.mkdtemp())
class AcuanLangkah2BedahTest(BedahFixture):
    def buka(self, user, visit, step=2):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})

    def url(self, awalan):
        f = EvidenceFile.objects.get(file_name__startswith=awalan)
        return reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]) + '?inline=1'

    def test_tanpa_seed_tidak_ada_tautan_mati(self):
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'data-bedah-acuan')

    def test_langkah_2_menautkan_triase_dan_sop_cito(self):
        call_command('seed_draf_regulasi_bedah', stdout=io.StringIO())
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertContains(resp, 'data-bedah-acuan')
        self.assertContains(resp, self.url('Triase Red Flags'))
        self.assertContains(resp, self.url('SOP Alur Rujukan Cito'))
        self.assertNotContains(resp, self.url('Kebijakan Pelayanan'))

    def test_tidak_tampil_di_langkah_lain(self):
        call_command('seed_draf_regulasi_bedah', stdout=io.StringIO())
        self.assertNotContains(self.buka(self.nurse_b, self.visit_b, step=3), 'data-bedah-acuan')

    def test_poli_jantung_tidak_berubah(self):
        call_command('seed_draf_regulasi_bedah', stdout=io.StringIO())
        self.assertNotContains(self.buka(self.nurse, self.visit), 'data-bedah-acuan')
