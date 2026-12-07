"""Metrik bukti EP tidak menghitung berkas Pusat Berkas (requirement null)."""
from django.core.cache import cache
from django.urls import reverse

from akreditasi import kontrol_data
from akreditasi.models import EvidenceFile
from akreditasi.tests_pusat_berkas import PusatBerkasBase


class MetrikBuktiEPTest(PusatBerkasBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        EvidenceFile.objects.create(
            requirement=None, kelompok='REGULASI', file_name='induk.pdf', status='REVIEW')

    def test_evidence_total_cakupan_rs_tanpa_berkas_induk(self):
        blok = kontrol_data._ep_block(None)
        self.assertEqual(blok['evidence_total'], 0)
        self.assertEqual(blok['evidence_review'], 0)

    def test_evidence_total_tetap_menghitung_bukti_ep(self):
        EvidenceFile.objects.create(requirement=self.req, file_name='bukti.pdf', status='REVIEW')
        blok = kontrol_data._ep_block(None)
        self.assertEqual(blok['evidence_total'], 1)
        self.assertEqual(blok['evidence_review'], 1)

    def test_dasbor_global_dokumen_terunggah_tanpa_berkas_induk(self):
        res = self.masuk(self.admin).get(reverse('akreditasi:dashboard'))
        self.assertEqual(res.context['total_uploaded_dokumen'], 0)
        cache.clear()
        EvidenceFile.objects.create(requirement=self.req, file_name='bukti.pdf')
        res = self.masuk(self.admin).get(reverse('akreditasi:dashboard'))
        self.assertEqual(res.context['total_uploaded_dokumen'], 1)


class LepasTautanBerkasIndukTest(PusatBerkasBase):
    def test_lepas_tautan_berkas_induk_ditolak_bukan_500(self):
        induk = EvidenceFile.objects.create(
            requirement=None, kelompok='REGULASI', file_name='induk.pdf')
        c = self.masuk(self.admin)
        c.raise_request_exception = False
        res = c.post(reverse('akreditasi:unlink_doc', args=[induk.pk]))
        self.assertEqual(res.status_code, 404)
        self.assertTrue(EvidenceFile.objects.filter(pk=induk.pk).exists())
