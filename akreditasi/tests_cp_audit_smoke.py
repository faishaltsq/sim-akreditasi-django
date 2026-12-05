"""Uji render dan menu audit kepatuhan clinical pathway."""
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from akreditasi.tests_cp_audit_helpers import (
    buat_jalur, buat_sampel, buat_sub_kriteria, buat_user,
)

TEMPLATE_CP = (
    'cp_audit_daftar.html', 'cp_audit_form.html', 'cp_audit_tarik.html',
    'cp_audit_lembar.html', 'cp_audit_rekap.html',
    'cp_audit_jalur.html', 'cp_audit_jalur_form.html', 'cp_audit_cetak.html', 'cp_audit_cetak_kosong.html',
)


class SmokeAuditCPTests(TestCase):
    def setUp(self):
        self.manajer = buat_user('manajer-smoke', role='ADMIN_RS')
        self.asesor = buat_user('asesor-smoke', role='ASESOR')
        self.jalur = buat_jalur()
        buat_sub_kriteria()
        self.sampel = buat_sampel(self.jalur, self.manajer)

    def test_semua_rute_audit_cp_render_200_untuk_manajer(self):
        self.client.force_login(self.manajer)
        rute = [
            reverse('akreditasi:cp_audit_daftar'),
            reverse('akreditasi:cp_audit_baru'),
            reverse('akreditasi:cp_audit_tarik'),
            reverse('akreditasi:cp_audit_lembar', args=[self.sampel.pk]),
            reverse('akreditasi:cp_audit_rekap'),
            reverse('akreditasi:cp_audit_csv'),
        ]
        for url in rute:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_sidebar_menampilkan_menu_untuk_manajer_dan_asesor(self):
        url = reverse('akreditasi:cp_audit_daftar')
        for user in (self.manajer, self.asesor):
            self.client.force_login(user)
            resp = self.client.get(url)
            self.assertContains(resp, 'Audit Clinical Pathway')
            self.assertContains(resp, 'href="%s"' % url)

    def test_menu_aktif_pada_halaman_audit_cp(self):
        self.client.force_login(self.manajer)
        resp = self.client.get(reverse('akreditasi:cp_audit_rekap'))
        self.assertRegex(
            resp.content.decode('utf-8'),
            r'href="%s" class="nav-link active"' % reverse('akreditasi:cp_audit_daftar'))

    def test_teks_template_audit_cp_tanpa_em_dash(self):
        akar = Path(settings.BASE_DIR) / 'templates' / 'akreditasi'
        for nama in TEMPLATE_CP:
            isi = (akar / nama).read_text(encoding='utf-8')
            self.assertNotIn('\u2014', isi, nama)


    def test_lembar_memuat_tautan_cetak(self):
        self.client.force_login(self.manajer)
        resp = self.client.get(
            reverse('akreditasi:cp_audit_lembar', args=[self.sampel.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(
            resp, reverse('akreditasi:cp_audit_cetak', args=[self.sampel.pk]))

    def test_daftar_memuat_tautan_formulir_kosong(self):
        for user in (self.manajer, self.asesor):
            self.client.force_login(user)
            resp = self.client.get(reverse('akreditasi:cp_audit_daftar'))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(
                resp, reverse('akreditasi:cp_audit_cetak_kosong'))
