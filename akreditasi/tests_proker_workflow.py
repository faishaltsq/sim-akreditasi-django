"""Opsi Program Kerja di workflow Operasi Produksi (YAML dibaca sebagai teks, tanpa PyYAML)."""
import re

from django.conf import settings
from django.test import SimpleTestCase

DRY_RUN = 'petakan-jenjang-proker-dry-run'
NYATA = 'petakan-jenjang-proker'
AKUN = 'akun-uji-proker'
NONAKTIF = 'akun-uji-proker-nonaktif'
HAPUS_DRY = 'hapus-berkas-uji-proker-dry-run'
HAPUS = 'hapus-berkas-uji-proker'
SEED = 'seed-proker-master'
PERINTAH_PETA = 'python manage.py petakan_jenjang_proker'
PERINTAH_HAPUS = 'python manage.py hapus_berkas_uji_proker'
#: Setiap operasi modul -> jumlah langkah yang dijaga ``if``-nya.
OPERASI = {DRY_RUN: 1, NYATA: 3, AKUN: 1, NONAKTIF: 1, HAPUS_DRY: 1, HAPUS: 1, SEED: 1}
#: Perintah manage.py modul yang boleh ditulis workflow.
PERINTAH_MODUL = r'manage\.py (\w*proker\w*)'


class WorkflowProkerTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        teks = (settings.BASE_DIR / '.github/workflows/operasi-produksi.yml').read_text(encoding='utf-8')
        # Baris komentar bukan isi: tidak boleh memenuhi (atau melanggar) pemeriksaan mana pun.
        cls.teks = re.sub(r'(?m)^[ \t]*#.*\n', '', teks)
        cls.langkah = re.split(r'(?m)^      - ', cls.teks.split('\n    steps:\n')[1])

    def langkah_untuk(self, operasi):
        return [s for s in self.langkah if f"if: inputs.operasi == '{operasi}'\n" in s]

    def test_opsi_baru_terdaftar(self):
        opsi = self.teks.split('        options:\n')[1].split('      reviewer:')[0]
        daftar = [b.strip().removeprefix('- ') for b in opsi.splitlines()]
        for nilai in OPERASI:
            self.assertIn(nilai, daftar)
        # Tidak ada opsi Program Kerja yang luput dari tes ini.
        self.assertEqual({n for n in daftar if 'proker' in n}, set(OPERASI))
        # Uji coba ditawarkan lebih dulu daripada operasi sebenarnya.
        for coba, nyata in ((DRY_RUN, NYATA), (HAPUS_DRY, HAPUS)):
            self.assertLess(daftar.index(coba), daftar.index(nyata))

    def test_langkah_dibatasi_if_operasi(self):
        for operasi, jumlah in OPERASI.items():
            self.assertEqual(len(self.langkah_untuk(operasi)), jumlah, operasi)
        # Setiap langkah yang menjalankan perintah modul dijaga ``if`` operasi modul.
        dijaga = [s for operasi in OPERASI for s in self.langkah_untuk(operasi)]
        for langkah in self.langkah:
            if re.search(PERINTAH_MODUL, langkah):
                self.assertIn(langkah, dijaga)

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
        self.assertIn('exit 1', aktif)
        self.assertIn('python manage.py siapkan_akun_uji_proker\n', aktif)
        [tutup] = self.langkah_untuk(NONAKTIF)
        self.assertIn('python manage.py siapkan_akun_uji_proker --nonaktifkan', tutup)
        self.assertNotIn('AKUN_UJI_PASSWORD', tutup)

    def test_rahasia_hanya_dari_secrets(self):
        for operasi in OPERASI:
            for langkah in self.langkah_untuk(operasi):
                self.assertNotIn('inputs.reviewer', langkah, operasi)
                for nama, nilai in re.findall(
                        r'(?m)^ {10}(\w*(?:PASSWORD|PASSPHRASE|SUPABASE|DATABASE)\w*): (.+)$', langkah):
                    self.assertEqual(nilai, f'${{{{ secrets.{nama} }}}}', operasi)

    def test_hapus_berkas_uji_dry_run_terpisah(self):
        for operasi, argumen in ((HAPUS_DRY, ''), (HAPUS, ' --jalankan')):
            [langkah] = self.langkah_untuk(operasi)
            self.assertIn('set -euo pipefail', langkah)
            for rahasia in ('SUPABASE_URL', 'SUPABASE_KEY', 'SUPABASE_BUCKET',
                            'SUPABASE_STORAGE_SERVICE_KEY'):
                self.assertIn(f'{rahasia}: ${{{{ secrets.{rahasia} }}}}', langkah)
                self.assertIn(f'-z "${{{rahasia}}}"', langkah)
            self.assertIn('exit 1', langkah)
            self.assertEqual(re.findall(PERINTAH_HAPUS + r'.*', langkah),
                             [PERINTAH_HAPUS + argumen + ' | tee -a "$GITHUB_STEP_SUMMARY"'])

    def test_seed_master(self):
        [langkah] = self.langkah_untuk(SEED)
        self.assertIn('set -euo pipefail', langkah)
        self.assertNotIn('secrets.', langkah)
        self.assertEqual(re.findall(PERINTAH_MODUL + r'(.*)', langkah),
                         [('seed_proker_master', ' | tee -a "$GITHUB_STEP_SUMMARY"')])

    def test_job_memakai_environment_production(self):
        self.assertRegex(self.teks, r'(?m)^    environment: production$')
        self.assertNotIn('continue-on-error', self.teks.split('\n    steps:\n')[0])

    def test_langkah_modul_berhenti_pada_galat(self):
        semua = [s for operasi in OPERASI for s in self.langkah_untuk(operasi)]
        for langkah in semua:
            self.assertNotIn('continue-on-error', langkah)
        # Langkah ``run`` berbaris banyak: cadangan, pemetaan, akun uji, hapus, dan seed.
        cadang = self.langkah_untuk(NYATA)[0]
        [akun] = self.langkah_untuk(AKUN)
        for langkah in (cadang, akun, *(s for s in semua if 'run: |\n' in s)):
            self.assertRegex(langkah, r'(?m)^        run: \|\n          set -euo pipefail$')
