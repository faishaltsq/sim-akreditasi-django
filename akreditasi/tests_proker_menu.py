import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from akreditasi.models import EvidenceFile
from akreditasi.system_models import SystemConfig
from akreditasi.tests_utils import make_user


class MenuTopbarProkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staf = make_user('t05_staf', 'STAF_NAKES')
        cls.tanpa_profil = User.objects.create_user('t05_noprofile', password='x')

    def test_menu_topbar_muncul_untuk_staf_berprofil(self):
        self.client.force_login(self.staf)
        html = self.client.get(reverse('akreditasi:dashboard')).content.decode()
        self.assertIn('Program Kerja', html)
        self.assertIn('Program Kerja (belum ada)', html)
        self.assertIn('id="dokumenMenu"', html)
        self.assertIn(reverse('akreditasi:pusat_berkas'), html)

    def test_menu_tidak_muncul_tanpa_profil(self):
        self.client.force_login(self.tanpa_profil)
        resp = self.client.get(reverse('akreditasi:dashboard'))
        html = resp.content.decode()
        self.assertNotIn('Program Kerja (belum ada)', html)
        self.assertNotIn('id="dokumenMenu"', html)


class MenuDokumenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staf = make_user('t05_dok_staf', 'STAF_NAKES')

    def berkas(self, nama, **kw):
        kw.setdefault('kelompok', 'SOP')
        return EvidenceFile.objects.create(file_name=nama, **kw)

    def html(self):
        self.client.force_login(self.staf)
        return self.client.get(reverse('akreditasi:dashboard')).content.decode()

    def test_dokumen_pusat_berkas_tampil_dengan_tautan_unduh(self):
        f = self.berkas('sop-cuci-tangan.pdf')
        html = self.html()
        self.assertIn('sop-cuci-tangan', html)
        self.assertIn(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]), html)

    def test_dokumen_yang_tampil_di_pusat_berkas_tampil_di_dropdown(self):
        f = self.berkas('pedoman-mutu-rs.pdf', kelompok='PEDOMAN')
        self.client.force_login(self.staf)
        daftar = self.client.get(reverse('akreditasi:pusat_berkas'), {'tab': 'PEDOMAN'})
        self.assertContains(daftar, 'pedoman-mutu-rs')
        self.assertIn(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]), self.html())

    def test_bukan_dokumen_pusat_berkas_tidak_tampil(self):
        # Berkas bukti EP biasa (tanpa kelompok) bukan dokumen Pusat Berkas.
        self.berkas('bukti-ep-biasa.pdf', kelompok='')
        self.assertNotIn('bukti-ep-biasa', self.html())

    def test_paling_banyak_delapan_terbaru(self):
        for i in range(10):
            self.berkas(f'dok-nomor-{i:02d}.pdf')
        html = self.html()
        self.assertIn('dok-nomor-09', html)
        self.assertIn('dok-nomor-02', html)
        self.assertNotIn('dok-nomor-01', html)
        self.assertNotIn('dok-nomor-00', html)

    def test_jumlah_kueri_tidak_bertambah_dengan_jumlah_dokumen(self):
        self.client.force_login(self.staf)
        url = reverse('akreditasi:dashboard')
        self.client.get(url)  # pemanasan cache (ContentType, dll)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as kosong:
            self.client.get(url)
        for i in range(8):
            self.berkas(f'dok-banyak-{i}.pdf')
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as penuh:
            self.client.get(url)
        self.assertEqual(len(kosong), len(penuh))


class FlagAiProkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.super_admin = make_user('t05_super', 'SUPER_ADMIN')
        cls.admin_rs = make_user('t05_adminrs', 'ADMIN_RS')

    def test_flag_ai_proker_tersimpan(self):
        self.client.force_login(self.super_admin)
        url = reverse('accounts:update_system_config')
        self.client.post(url, {'bagian_bool': '1', 'ai_enable_proker': 'true'})
        self.assertIs(SystemConfig.get_solo().ai_enable_proker, True)
        self.client.post(url, {'bagian_bool': '1'})
        self.assertIs(SystemConfig.get_solo().ai_enable_proker, False)

    def test_admin_rs_ditolak_dan_nilai_tidak_berubah(self):
        self.client.force_login(self.admin_rs)
        resp = self.client.post(reverse('accounts:update_system_config'),
                                {'ai_enable_proker': 'true'})
        self.assertEqual(resp.status_code, 403)
        self.assertIs(SystemConfig.get_solo().ai_enable_proker, False)

    def test_kotak_centang_ada_di_control_center(self):
        self.client.force_login(self.super_admin)
        resp = self.client.get(reverse('accounts:admin_control_center'))
        self.assertContains(resp, 'name="ai_enable_proker"')


class CssProkerTests(TestCase):
    def aturan(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'proker.css').read_text(encoding='utf-8')
        css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
        return re.findall(r'([^{}]+)\{([^{}]*)\}', css)

    def test_judul_di_bilah_navy_mewarisi_warna_bilah(self):  # F8
        aturan = {
            s.strip(): isi for pemilih, isi in self.aturan() for s in pemilih.split(',')}
        for judul in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6',
                      '.h1', '.h2', '.h3', '.h4', '.h5', '.h6'):
            self.assertRegex(
                aturan.get(f'.modul-pmkp .pmkp-bar {judul}', ''), r'color:\s*inherit', judul)

    def test_css_tidak_memuat_teks_kuning_di_putih(self):
        teks_kuning = re.compile(r'(?<![-\w])color\s*:\s*(var\(--pmkp-kuning\)|#FACC15)', re.I)
        latar_navy = re.compile(r'background(-color)?\s*:\s*(var\(--pmkp-navy\)|#1E3A5F)', re.I)
        for pemilih, isi in self.aturan():
            if teks_kuning.search(isi):
                self.assertRegex(isi, latar_navy, f'Teks kuning tanpa latar navy: {pemilih.strip()}')

    def test_ada_aturan_latar_kuning_dengan_teks_navy(self):
        latar_kuning = re.compile(r'background(-color)?\s*:\s*var\(--pmkp-kuning\)', re.I)
        teks_navy = re.compile(r'(?<![-\w])color\s*:\s*var\(--pmkp-navy\)', re.I)
        cocok = [p for p, isi in self.aturan() if latar_kuning.search(isi) and teks_navy.search(isi)]
        self.assertTrue(cocok, 'Tidak ada aturan latar kuning dengan teks navy.')

    def test_semua_aturan_dalam_modul_pmkp(self):
        for pemilih, _ in self.aturan():
            for bagian in pemilih.split(','):
                self.assertIn('.modul-pmkp', bagian, f'Di luar lingkup modul: {bagian.strip()}')


class MenuStrukturPerencanaanTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user('t04_menu_admin', 'ADMIN_RS')
        cls.staf = make_user('t04_menu_staf', 'STAF_NAKES')

    def html(self, user):
        self.client.force_login(user)
        return self.client.get(reverse('akreditasi:dashboard')).content.decode()

    def test_tautan_struktur_muncul_untuk_admin(self):
        html = self.html(self.admin)
        self.assertIn(reverse('akreditasi:proker_struktur'), html)
        self.assertIn('Struktur Perencanaan', html)

    def test_tautan_struktur_tidak_muncul_untuk_staf(self):
        html = self.html(self.staf)
        self.assertNotIn(reverse('akreditasi:proker_struktur'), html)
