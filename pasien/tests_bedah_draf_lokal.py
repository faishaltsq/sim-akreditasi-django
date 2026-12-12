"""Task 6.3: kunci draf lokal per sesi untuk RME Poli Bedah.

Batasan S11: draf lokal terenkripsi hanya melindungi data di peramban setelah
logout atau sesi berakhir. Ia tidak melindungi dari skrip di halaman yang sama,
karena kunci per sesi terlihat oleh JS halaman (kelas paparan sama dengan token
CSRF). Cakupan hanya halaman RME Poli Bedah. Cipher teks di IndexedDB
diperiksa uji peramban CI penutup Fase 6.
"""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import logout
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse

from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

KUNCI_SESI = 'poli_draf_kunci'
POLA = re.compile(r'data-draf-kunci="([^"]+)"')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, POLI_JANTUNG_WORKFLOW_ENABLED=True,
                   STORAGES=TEST_STORAGES)
class KunciDrafTest(BedahFixture):
    def buka_bedah(self, client=None):
        client = client or self.client
        return client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 2})

    def kunci_halaman(self, resp):
        cocok = POLA.search(resp.content.decode())
        self.assertIsNotNone(cocok, 'data-draf-kunci tidak ada di halaman Bedah')
        return cocok.group(1)

    def test_halaman_bedah_memuat_kunci_draf_dan_menyimpannya_di_sesi(self):
        self.client.force_login(self.nurse_b)
        resp = self.buka_bedah()
        kunci = self.kunci_halaman(resp)
        self.assertEqual(self.client.session[KUNCI_SESI], kunci)
        self.assertGreaterEqual(len(kunci), 43)
        # Satu elemen akar yang sama dengan data-poli-root.
        html = resp.content.decode()
        awal = html.index('data-draf-kunci')
        tag = html[html.rindex('<', 0, awal):html.index('>', awal)]
        self.assertIn('data-poli-root', tag)
        self.assertEqual(html.count('data-draf-kunci='), 1)
        self.assertContains(resp, 'js/poli-draf-lokal.js')
        # Muat ulang di sesi yang sama memakai kunci yang sama.
        self.assertEqual(self.kunci_halaman(self.buka_bedah()), kunci)

    def test_kunci_berbeda_antar_sesi(self):
        self.client.force_login(self.nurse_b)
        kunci_a = self.kunci_halaman(self.buka_bedah())
        klien_lain = Client()
        klien_lain.force_login(self.nurse_b)
        kunci_b = self.kunci_halaman(self.buka_bedah(klien_lain))
        self.assertNotEqual(kunci_a, kunci_b)

    def test_kunci_dihapus_saat_logout(self):
        self.client.force_login(self.nurse_b)
        kunci_lama = self.kunci_halaman(self.buka_bedah())
        self.assertIn(KUNCI_SESI, self.client.session)
        self.client.post(reverse('accounts:logout'))
        self.assertNotIn(KUNCI_SESI, self.client.session)
        # Sesi baru tidak membawa kunci lama.
        self.client.force_login(self.nurse_b)
        self.assertNotIn(KUNCI_SESI, self.client.session)
        self.assertNotEqual(self.kunci_halaman(self.buka_bedah()), kunci_lama)

    def test_penerima_sinyal_logout_membuang_kunci_dari_sesi(self):
        from django.contrib.sessions.backends.db import SessionStore

        request = RequestFactory().get('/')
        request.session = SessionStore()
        request.session[KUNCI_SESI] = 'rahasia'
        request.user = self.nurse_b
        logout(request)
        self.assertNotIn(KUNCI_SESI, request.session)

    def test_halaman_jantung_tanpa_kunci_draf(self):
        self.client.force_login(self.nurse)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 2})
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'data-draf-kunci')
        self.assertNotContains(resp, 'poli-draf-lokal.js')
        self.assertNotIn(KUNCI_SESI, self.client.session)

    def test_kunci_tidak_muncul_di_cookie_atau_header(self):
        self.client.force_login(self.nurse_b)
        resp = self.buka_bedah()
        kunci = self.kunci_halaman(resp)
        for nama, nilai in resp.headers.items():
            self.assertNotIn(kunci, nilai, 'kunci bocor di header %s' % nama)
        for nama, morsel in resp.cookies.items():
            self.assertNotIn(kunci, morsel.value, 'kunci bocor di cookie %s' % nama)
        for nama, nilai in self.client.cookies.items():
            self.assertNotIn(kunci, nilai.value, 'kunci bocor di cookie %s' % nama)

    def test_berkas_js_tidak_memakai_web_storage_untuk_data_klinis(self):
        js = (Path(settings.BASE_DIR) / 'static/js/poli-draf-lokal.js').read_text(encoding='utf-8')
        for terlarang in ('localStorage.setItem', 'sessionStorage.setItem', 'document.cookie'):
            self.assertNotIn(terlarang, js)
        self.assertIn("'poli-draf'", js)
        self.assertIn('100000', js)
        self.assertIn('AES-GCM', js)
