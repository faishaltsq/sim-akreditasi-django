"""Modal bukti Matriks PDCA untuk EP tanpa jenis bukti RDWOS (laporan 2026-12-21).

Dropdown "Jenis bukti RDWOS" wajib diisi; bila EP tidak punya EvidenceReq,
dropdown kosong dan tombol simpan menolak tanpa penjelasan. Skrip modal harus
menampilkan alasannya dan menonaktifkan tombol simpan.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

JS = Path(settings.BASE_DIR) / 'templates' / 'akreditasi' / '_matriks_pdca_js.html'


class ModalBuktiTanpaRdwosTest(SimpleTestCase):
    def test_pesan_dan_tombol_dinonaktifkan(self):
        src = JS.read_text(encoding='utf-8')
        self.assertIn('data.reqs.length === 0', src)
        self.assertIn('EP ini belum punya jenis bukti RDWOS', src)
        self.assertIn("document.getElementById('btnSubmitUpload').disabled = tanpaReq", src)
