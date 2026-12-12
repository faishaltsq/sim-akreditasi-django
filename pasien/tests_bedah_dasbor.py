"""Task 0.3: dasbor antrean dan menu membuka alur poli terdaftar (Bedah) tanpa mengubah Jantung."""
from django.test import override_settings
from django.urls import reverse

from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class DasborBedahTest(BedahFixture):
    def dasbor(self, user, poli):
        self.client.force_login(user)
        resp = self.client.get(reverse('pasien:rajal_dashboard'), {'poli': poli})
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_baris_bedah_membuka_langkah_poli_bedah(self):
        resp = self.dasbor(self.nurse_b, 'POLI_BEDAH')
        self.assertContains(resp, reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=1')
        baris = [k for k in resp.context['kunjungan_list'] if k.pk == self.visit_b.pk] \
            if 'kunjungan_list' in resp.context else []
        if baris:
            self.assertTrue(baris[0].poli_deep_link)

    def test_flag_bedah_mati_mengembalikan_tombol_lama(self):
        with override_settings(POLI_BEDAH_WORKFLOW_ENABLED=False):
            resp = self.dasbor(self.nurse_b, 'POLI_BEDAH')
        self.assertNotContains(
            resp, reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=1')

    def test_jantung_tetap_memakai_tautan_jantung(self):
        resp = self.dasbor(self.nurse, 'POLI_JANTUNG')
        self.assertContains(resp, reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=1')
        self.assertNotContains(
            resp, reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=1')

    def test_label_menu_poli_spesialis_bedah(self):
        resp = self.dasbor(self.nurse_b, 'POLI_BEDAH')
        self.assertContains(resp, '>Poli Spesialis Bedah</a>')
        self.assertNotContains(resp, '>Poli Bedah Umum</a>')

    def test_modal_konsul_memakai_label_poli_spesialis_bedah(self):
        resp = self.dasbor(self.nurse_b, 'POLI_BEDAH')
        self.assertContains(resp, '<option value="Poli Bedah">Poli Spesialis Bedah</option>', html=False)
        self.assertNotContains(resp, '>Poli Bedah</option>')
        self.assertContains(resp, '<option value="Poli Orthopedi">Poli Orthopedi</option>', html=False)


class LabelPoliBedahTest(BedahFixture):
    """Keputusan G4: label "Poli Spesialis Bedah"; kode dan poli bedah lain tidak berubah."""

    def test_pilihan_poli_bedah_berlabel_spesialis(self):
        from pasien.models import POLIKLINIK_CHOICES
        pilihan = dict(POLIKLINIK_CHOICES)
        self.assertEqual(pilihan['POLI_BEDAH'], 'Poli Spesialis Bedah')
        self.assertEqual(pilihan['POLI_BSARAF'], 'Poli Bedah Saraf')
        self.assertEqual(pilihan['POLI_ORTHO'], 'Poli Orthopedi & Traumatologi')

    def test_tab_dan_judul_antrean_memakai_label_baru(self):
        self.client.force_login(self.nurse_b)
        resp = self.client.get(reverse('pasien:rajal_dashboard'), {'poli': 'POLI_BEDAH'})
        self.assertContains(resp, 'Antrean pasien Poli Spesialis Bedah')
        self.assertNotContains(resp, 'Poli Bedah Umum')
