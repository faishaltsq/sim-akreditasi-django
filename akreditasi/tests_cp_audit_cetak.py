"""Tes ringkas formulir audit kepatuhan clinical pathway."""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from urllib.parse import urlparse

from akreditasi.cp_audit_services import KOMPONEN_FORMULIR, ringkas_formulir
from akreditasi.cp_audit_models import SubKriteria
from akreditasi.tests_cp_audit_helpers import (
    buat_jalur,
    buat_sampel,
    buat_sub_kriteria,
    buat_user,
    jawab,
    jawab_peta,
)


class CpAuditRingkasFormulirTest(TestCase):
    """Ringkasan enam baris formulir K1 sampai K6."""

    def setUp(self):
        buat_sub_kriteria()
        self.jalur = buat_jalur(kode='CP-CTK', target_los=5)
        self.manajer = buat_user('manajer-ctk', role='ADMIN_RS')
        self.sampel = buat_sampel(self.jalur, self.manajer, kode='CPA-CTK-1')

    def _baris(self, sampel=None):
        sampel = self.sampel if sampel is None else sampel
        return {baris['kode']: baris for baris in ringkas_formulir(sampel)}

    def test_ringkas_formulir_enam_baris_dan_teks_instrumen(self):
        baris = ringkas_formulir(self.sampel)
        self.assertEqual(len(baris), 6)
        self.assertEqual([b['kode'] for b in baris], [kode for kode, _ in KOMPONEN_FORMULIR])
        self.assertEqual([b['kode'] for b in baris], ['K1', 'K2', 'K3', 'K4', 'K5', 'K6'])
        self.assertEqual([b['no'] for b in baris], [1, 2, 3, 4, 5, 6])
        self.assertEqual([b['teks'] for b in baris], [teks for _, teks in KOMPONEN_FORMULIR])
        self.assertIn('Length of Stay', baris[4]['teks'])
        self.assertIn('Cost Variance', baris[5]['teks'])

    def test_sampel_tanpa_jawaban_barisnya_kosong(self):
        baris = self._baris()
        for kode in ('K1', 'K2', 'K3', 'K4'):
            self.assertEqual(baris[kode]['nilai'], '')

    def test_semua_sesuai_baris_sesuai(self):
        jawab(self.sampel, self.manajer)
        baris = self._baris()
        for kode in ('K1', 'K2', 'K3', 'K4'):
            self.assertEqual(baris[kode]['nilai'], 'SESUAI')

    def test_satu_tidak_menurunkan_baris_dan_mengisi_catatan(self):
        jawab(self.sampel, self.manajer, hanya=['K1.1', 'K3.1', 'K4.1'])
        jawab_peta(self.sampel, self.manajer, {'K2.1': ('TIDAK', 'SISTEM', 'CT-scan terlambat')})
        baris = self._baris()
        self.assertEqual(baris['K2']['nilai'], 'TIDAK')
        self.assertIn('K2.1', baris['K2']['catatan'])
        self.assertIn('Sistem atau fasilitas RS', baris['K2']['catatan'])
        self.assertIn('CT-scan terlambat', baris['K2']['catatan'])
        self.assertEqual(baris['K1']['nilai'], 'SESUAI')

    def test_tidak_berkategori_pasien_tidak_menurunkan_baris(self):
        jawab(self.sampel, self.manajer, hanya=['K1.1', 'K2.1', 'K4.1'])
        jawab_peta(self.sampel, self.manajer, {'K3.1': ('TIDAK', 'PASIEN')})
        baris = self._baris()
        self.assertNotEqual(baris['K3']['nilai'], 'TIDAK')
        self.assertIn(baris['K3']['nilai'], ('SESUAI', 'NA'))
        self.assertIn('K3.1', baris['K3']['catatan'])

    def test_k5_k6_dari_los_dan_biaya(self):
        baris = self._baris()
        self.assertEqual(baris['K5']['nilai'], 'SESUAI')
        self.assertEqual(baris['K6']['nilai'], 'SESUAI')

        mahal = buat_sampel(
            self.jalur, self.manajer, kode='CPA-CTK-2', biaya=Decimal('2000000'))
        baris_mahal = self._baris(mahal)
        self.assertEqual(baris_mahal['K6']['nilai'], 'TIDAK')

        lama = buat_sampel(
            self.jalur, self.manajer, kode='CPA-CTK-3', keluar=date(2026, 3, 10))
        baris_lama = self._baris(lama)
        self.assertEqual(baris_lama['K5']['nilai'], 'TIDAK')




class CpAuditCetakViewsTest(TestCase):
    """Uji halaman cetak lembar audit CP dan formulir kosong."""

    def setUp(self):
        buat_sub_kriteria()
        self.jalur = buat_jalur(kode='CP-CTK', target_los=5)
        self.manajer = buat_user('manajer-cv', role='ADMIN_RS')
        self.staf = buat_user('staf-cv', role='STAF_NAKES')
        self.asesor = buat_user('asesor-cv', role='ASESOR')
        self.sampel = buat_sampel(
            self.jalur, self.manajer,
            kode='CPA-CV-1', no_rm='RM-CETAK-1', dpjp='dr. Cetak',
        )
        self.url_cetak = reverse('akreditasi:cp_audit_cetak', args=[self.sampel.pk])
        self.url_kosong = reverse('akreditasi:cp_audit_cetak_kosong')

    def test_cetak_manajer_200_memuat_header_dan_enam_baris_dan_tanpa_sidebar(self):
        jawab(self.sampel, self.manajer)
        self.client.force_login(self.manajer)
        resp = self.client.get(self.url_cetak)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'RM-CETAK-1')
        self.assertContains(resp, 'Kode Sampel Audit')
        self.assertContains(resp, 'Catatan Variansi')
        for potongan in (
            'Kriteria Masuk',
            'Pemeriksaan Penunjang',
            'formularium',
            'Sasaran Keselamatan Pasien',
            'Length of Stay',
            'Cost Variance',
        ):
            self.assertContains(resp, potongan)
        self.assertNotContains(resp, 'sidebar')

    def test_cetak_meng_escape_penjelasan_berisi_script(self):
        jawab(self.sampel, self.manajer, hanya=['K2.1', 'K3.1', 'K4.1'])
        jawab_peta(
            self.sampel, self.manajer,
            {'K1.1': ('TIDAK', 'LAIN', '<script>alert(1)</script>')},
        )
        self.client.force_login(self.manajer)
        resp = self.client.get(self.url_cetak)
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, '<script>alert(1)</script>')
        self.assertContains(resp, '&lt;script&gt;')

    def test_cetak_staf_tanpa_penugasan_403_tanpa_no_rm(self):
        self.client.force_login(self.staf)
        resp = self.client.get(self.url_cetak)
        self.assertEqual(resp.status_code, 403)
        self.assertNotContains(resp, 'RM-CETAK-1', status_code=403)

    def test_cetak_auditor_kedua_staf_200(self):
        sampel2 = buat_sampel(
            self.jalur, self.manajer,
            kode='CPA-CV-2', auditor_kedua=self.staf,
        )
        self.client.force_login(self.staf)
        resp = self.client.get(
            reverse('akreditasi:cp_audit_cetak', args=[sampel2.pk])
        )
        self.assertEqual(resp.status_code, 200)

    def test_cetak_asesor_200(self):
        self.client.force_login(self.asesor)
        resp = self.client.get(self.url_cetak)
        self.assertEqual(resp.status_code, 200)

    def test_cetak_anonim_302(self):
        resp = self.client.get(self.url_cetak)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            urlparse(resp['Location']).path.startswith(reverse('accounts:login'))
        )

    def test_formulir_kosong_login_saja_memuat_kotak_kosong(self):
        self.client.force_login(self.staf)
        resp = self.client.get(self.url_kosong)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Kode Sampel Audit')
        for kode, teks in KOMPONEN_FORMULIR:
            self.assertContains(resp, teks)
        self.assertContains(resp, '&#9744;')
        self.assertNotContains(resp, 'RM-CETAK-1')

    def test_formulir_kosong_dengan_jalur_memuat_butir_generik_dan_khusus_saja(self):
        SubKriteria.objects.create(
            kode='K1.CTK', komponen='K1', jalur=self.jalur,
            uraian='Butir khusus CTK', acuan='uji', urutan=9,
        )
        lain = buat_jalur(kode='CP-LAIN')
        SubKriteria.objects.create(
            kode='K1.LAIN', komponen='K1', jalur=lain,
            uraian='Butir khusus jalur lain', acuan='uji', urutan=9,
        )
        self.client.force_login(self.staf)
        resp = self.client.get(self.url_kosong + '?jalur=CP-CTK')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Jalur uji CP-CTK')
        self.assertContains(resp, 'Butir K1.1')
        self.assertContains(resp, 'Butir khusus CTK')
        self.assertNotContains(resp, 'Butir khusus jalur lain')

    def test_formulir_kosong_jalur_tidak_ada_404(self):
        self.client.force_login(self.staf)
        resp = self.client.get(self.url_kosong + '?jalur=tidak-ada')
        self.assertEqual(resp.status_code, 404)

    def test_formulir_kosong_tanpa_jalur_meminta_pilih_jalur(self):
        self.client.force_login(self.staf)
        resp = self.client.get(self.url_kosong)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Pilih jalur untuk memuat butir khusus')

    def test_formulir_kosong_anonim_302(self):
        resp = self.client.get(self.url_kosong)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            urlparse(resp['Location']).path.startswith(reverse('accounts:login'))
        )
