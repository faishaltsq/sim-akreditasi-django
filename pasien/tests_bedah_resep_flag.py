"""Task 4.4: lencana High Alert dan LASA di e-resep Poli Bedah (daftar milik RS lewat admin)."""
from pathlib import Path

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from klinis.models import ProdukFarmasi
from pasien.models import ResepDetail, ResepElektronik
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

BADGE_HA = 'data-flag="HIGH_ALERT"'
BADGE_LASA = 'data-flag="LASA"'


@override_settings(STORAGES=TEST_STORAGES)
class LencanaResepBase(BedahFixture):
    def draf(self, visit, dokter, nama, flags):
        resep = ResepElektronik.objects.create(
            no_resep=f'RX-FLAG-{nama}', kunjungan=visit, dokter_peresep=dokter,
            status='DRAFT', jenis_resep='RAWAT_JALAN')
        ResepDetail.objects.create(
            resep=resep, nama_obat=nama, dosis='1', aturan_pakai='3x1',
            product_snapshot={'flags': flags, 'unit': 'tablet'})
        return resep

    def buka9(self, user, visit):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]),
                               {'step': 9}).content.decode()


class LencanaBedahTest(LencanaResepBase):
    def test_item_resep_high_alert_menampilkan_lencana(self):
        self.draf(self.visit_b, self.dpjp_b, 'OBATHA', ['HIGH_ALERT'])
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertEqual(isi.count(BADGE_HA), 1)
        self.assertIn('<span class="pj-flag pj-flag--high-alert" data-flag="HIGH_ALERT">High Alert</span>', isi)
        self.assertNotIn(BADGE_LASA, isi)

    def test_item_lasa_menampilkan_lencana_lasa(self):
        self.draf(self.visit_b, self.dpjp_b, 'OBATLASA', ['LASA'])
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertEqual(isi.count(BADGE_LASA), 1)
        self.assertIn('<span class="pj-flag pj-flag--lasa" data-flag="LASA">LASA</span>', isi)
        self.assertNotIn(BADGE_HA, isi)

    def test_produk_tanpa_flag_tanpa_lencana(self):
        self.draf(self.visit_b, self.dpjp_b, 'OBATBIASA', [])
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertIn('OBATBIASA', isi)
        self.assertNotIn('data-flag=', isi)

    def test_flag_lain_tidak_mendapat_lencana(self):
        self.draf(self.visit_b, self.dpjp_b, 'OBATNARK', ['NARKOTIKA', 'PPRA'])
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertNotIn('data-flag=', isi)

    def test_wadah_resep_bedah_membawa_penanda_untuk_js(self):
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertRegex(isi, r'<section[^>]*data-poli-rx[^>]*data-poli-rx-flags')

    def test_js_hasil_pencarian_membuat_lencana_hanya_dengan_penanda(self):
        js = (Path(settings.BASE_DIR) / 'static/js/poli-prescription.js').read_text(encoding='utf-8')
        self.assertIn("hasAttribute('data-poli-rx-flags')", js)
        self.assertIn('pj-flag--high-alert', js)
        self.assertIn('pj-flag--lasa', js)


class LencanaJantungTest(LencanaResepBase):
    def test_tes_resep_jantung_tidak_regresi(self):
        self.draf(self.visit, self.dpjp_user, 'OBATJ', ['HIGH_ALERT', 'LASA'])
        isi = self.buka9(self.dpjp_user, self.visit)
        self.assertIn('OBATJ', isi)
        self.assertNotIn('data-flag=', isi)
        self.assertNotIn('pj-flag', isi)
        self.assertNotIn('data-poli-rx-flags', isi)


class TanpaDaftarBawaanTest(LencanaResepBase):
    def test_tidak_ada_daftar_obat_bawaan_di_kode(self):
        # Migrasi dan seed tidak boleh menandai produk bernama tertentu: daftar milik RS lewat admin.
        self.assertEqual(ProdukFarmasi.objects.count(), 0)
        akar = Path(settings.BASE_DIR)
        js = (akar / 'static/js/poli-prescription.js').read_text(encoding='utf-8').lower()
        for nama in ('warfarin', 'heparin', 'insulin', 'kcl', 'morfin'):
            self.assertNotIn(nama, js)
