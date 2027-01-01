"""Kotak tanda tangan CPPT Bedah tidak boleh melebar melewati layar ponsel.

Buktinya di peramban ada pada butir lebar layar ``qa/uji_peramban/bedah_fase6.py`` dan
``bedah_fase7.py``; ini penjaga aturan gayanya.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class LebarKotakTandaTanganTest(SimpleTestCase):
    def test_lebar_kotak_tanda_tangan_bedah_memuat_bantalannya(self):
        # Di layar ponsel kotak ini diberi width: 100%; bantalan dan garis tepinya harus ikut dihitung,
        # juga bila lembar gaya dari luar (yang biasanya mengatur hal ini) tidak termuat.
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'poli.css').read_text(encoding='utf-8')
        blok = re.search(r'\.poli-sentuh48 \.poli-multi\[data-cppt-tte\]\s*\{([^}]*)\}', css)
        # Dibatasi ke Bedah: kotak yang sama di Poli Jantung tidak berubah.
        self.assertIsNotNone(blok)
        self.assertRegex(blok.group(1), r'box-sizing:\s*border-box')
