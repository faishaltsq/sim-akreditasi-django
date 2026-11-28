"""Kerangka aplikasi: kontrol sidebar dan bilah atas >= 44px di tablet/sentuh."""
import re

from django.conf import settings
from django.test import SimpleTestCase

QUERY = '@media (max-width: 991.98px), (pointer: coarse)'


class ShellTouchTargetTests(SimpleTestCase):
    def block(self):
        css = (settings.BASE_DIR / 'static' / 'css' / 'style.css').read_text(encoding='utf-8')
        start = css.index(QUERY)
        brace = css.index('{', start)
        depth, index = 1, brace + 1
        while depth:
            depth += {'{': 1, '}': -1}.get(css[index], 0)
            index += 1
        return css[brace + 1:index - 1]

    def rule_for(self, selector):
        bodies = [
            body for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', self.block())
            if selector in [part.strip() for part in selectors.split(',')]
        ]
        self.assertTrue(bodies, selector)
        return ' '.join(bodies)

    def test_shell_controls_are_at_least_44px_tall(self):
        for selector in ('.sidebar-nav .nav-link', '.sidebar-search .form-control',
                         '.v3-topsearch', '.v3-breadcrumb a'):
            with self.subTest(selector=selector):
                self.assertIn('min-height: 44px', self.rule_for(selector))

    def test_square_shell_buttons_are_44px(self):
        for selector in ('.brand-mark', '.btn-logout', '.mobile-topbar .btn-menu',
                         '.offcanvas-sidebar .btn-close'):
            with self.subTest(selector=selector):
                rule = self.rule_for(selector)
                self.assertIn('width: 44px', rule)
                self.assertIn('height: 44px', rule)

    def test_search_input_itself_is_44px(self):
        self.assertIn('min-height: 44px', self.rule_for('.v3-topsearch input'))


class ShellWidthTests(SimpleTestCase):
    def source(self, relative):
        return (settings.BASE_DIR / relative).read_text(encoding='utf-8')

    def test_top_bar_wraps_between_768_and_1199px_on_every_page(self):
        css = self.source('static/css/style.css')
        self.assertRegex(
            css, r'@media \(min-width: 768px\) and \(max-width: 1199px\) \{\s*'
                 r'\.top-bar \{ flex-wrap: wrap;')

    def test_registration_headers_wrap_and_badge_is_readable(self):
        html = self.source('templates/pasien/pendaftaran_dashboard.html')
        self.assertIn('<div class="d-none d-md-flex flex-wrap gap-2">', html)
        self.assertNotIn('bg-success-subtle text-white', html)


class ContentChoiceTargetTests(SimpleTestCase):
    """Radio dan centang disentuh lewat labelnya."""
    block = ShellTouchTargetTests.block
    rule_for = ShellTouchTargetTests.rule_for

    def test_choice_labels_are_44px(self):
        self.assertIn('min-height: 44px', self.rule_for('.content-area .form-check-label'))
