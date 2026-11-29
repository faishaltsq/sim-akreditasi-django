"""Token CSRF harus dibaca dari input halaman, bukan cookie.

``CSRF_COOKIE_HTTPONLY = True``: ``document.cookie`` tidak pernah memuat
``csrftoken``, sehingga halaman yang menyimpan lewat fetch dengan token dari
cookie selalu ditolak 403.
"""
from django.conf import settings
from django.test import SimpleTestCase

PAGES = (
    'accounts/admin_control_center.html',
    'akreditasi/_matriks_pdca_js.html',
)


class CsrfTokenSourceTests(SimpleTestCase):
    def source(self, path):
        return (settings.BASE_DIR / path).read_text(encoding='utf-8')

    def test_pages_do_not_override_the_shared_token_reader(self):
        """Fungsi global senama di halaman menimpa pembaca di ``main.js``."""
        for page in PAGES:
            with self.subTest(page=page):
                text = self.source(f'templates/{page}')
                self.assertNotIn('function getCookie', text)
                self.assertNotIn('document.cookie', text)
                self.assertIn("getCookie('csrftoken')", text)

    def test_shared_reader_takes_the_token_from_the_form_input_first(self):
        text = self.source('static/js/main.js')
        reader = text[text.index('function getCookie'):]
        self.assertLess(reader.index('csrfmiddlewaretoken'), reader.index('document.cookie'))

    def test_layout_renders_a_token_input_for_signed_in_users(self):
        self.assertIn('{% csrf_token %}', self.source('templates/base.html'))
