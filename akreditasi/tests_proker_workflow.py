"""Opsi Program Kerja di workflow Operasi Produksi (YAML dibaca sebagai teks, tanpa PyYAML)."""
import re

from django.conf import settings
from django.test import SimpleTestCase

DRY_RUN = 'petakan-jenjang-proker-dry-run'
NYATA = 'petakan-jenjang-proker'
AKUN = 'akun-uji-proker'
NONAKTIF = 'akun-uji-proker-nonaktif'
PERINTAH_PETA = 'python manage.py petakan_jenjang_proker'


class WorkflowProkerTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.teks = (settings.BASE_DIR / '.github/workflows/operasi-produksi.yml').read_text(encoding='utf-8')
        cls.langkah = re.split(r'(?m)^      - ', cls.teks.split('\n    steps:\n')[1])

    def langkah_untuk(self, operasi):
        return [s for s in self.langkah if f"if: inputs.operasi == '{operasi}'\n" in s]

    def test_opsi_baru_terdaftar(self):
        opsi = self.teks.split('        options:\n')[1].split('      reviewer:')[0]
        daftar = [b.strip().removeprefix('- ') for b in opsi.splitlines()]
        for nilai in (DRY_RUN, NYATA, AKUN, NONAKTIF):
            self.assertIn(nilai, daftar)

    def test_langkah_dibatasi_if_operasi(self):
        for operasi, jumlah in ((DRY_RUN, 1), (NYATA, 3), (AKUN, 1), (NONAKTIF, 1)):
            self.assertEqual(len(self.langkah_untuk(operasi)), jumlah, operasi)

    def test_tanpa_input_rahasia(self):
        blok = self.teks.split('    inputs:\n')[1].split('\nconcurrency:')[0]
        self.assertEqual(re.findall(r'(?m)^      (\w+):$', blok), ['operasi', 'reviewer'])
        self.assertIn('DATABASE_URL: ${{ secrets.HC_REMINDERS_DATABASE_URL }}', self.teks)

    def test_dry_run_memanggil_flag_dry_run(self):
        [dry] = self.langkah_untuk(DRY_RUN)
        self.assertIn('set -euo pipefail', dry)
        self.assertEqual(re.findall(PERINTAH_PETA + r'.*', dry),
                         [PERINTAH_PETA + ' --dry-run | tee -a "$GITHUB_STEP_SUMMARY"'])
        nyata = self.langkah_untuk(NYATA)[-1]
        self.assertIn('set -euo pipefail', nyata)
        self.assertEqual(re.findall(PERINTAH_PETA + r'.*', nyata),
                         [PERINTAH_PETA + ' --dry-run | tee -a "$GITHUB_STEP_SUMMARY"',
                          PERINTAH_PETA + ' | tee -a "$GITHUB_STEP_SUMMARY"'])

    def test_pemetaan_nyata_ada_cadangan_terenkripsi(self):
        cadang, unggah, _ = self.langkah_untuk(NYATA)
        for potongan in ('secrets.CADANGAN_PASSPHRASE', 'if [ -z "${CADANGAN_PASSPHRASE}" ]', 'exit 1',
                         'dumpdata akreditasi.unitkerja', '--cipher-algo AES256', 'shred -u'):
            self.assertIn(potongan, cadang)
        self.assertIn('actions/upload-artifact@v4', unggah)
        self.assertEqual(re.findall(r'(?m)^ +path: (.+)$', unggah), ['cadangan-unitkerja.json.gpg'])
        self.assertIn('retention-days: 90', unggah)
        self.assertIn('if-no-files-found: error', unggah)

    def test_pemetaan_nyata_didahului_cadangan(self):
        cadang, unggah, peta = self.langkah_untuk(NYATA)
        self.assertIn('dumpdata', cadang)
        self.assertIn('upload-artifact', unggah)
        self.assertIn(PERINTAH_PETA, peta)
        self.assertNotIn(PERINTAH_PETA, cadang + unggah)

    def test_langkah_akun_uji(self):
        [aktif] = self.langkah_untuk(AKUN)
        self.assertIn('AKUN_UJI_PASSWORD: ${{ secrets.AKUN_UJI_PASSWORD }}', aktif)
        self.assertIn('if [ -z "${AKUN_UJI_PASSWORD}" ]', aktif)
        self.assertIn('python manage.py siapkan_akun_uji_proker\n', aktif)
        [tutup] = self.langkah_untuk(NONAKTIF)
        self.assertIn('python manage.py siapkan_akun_uji_proker --nonaktifkan', tutup)
        self.assertNotIn('AKUN_UJI_PASSWORD', tutup)
