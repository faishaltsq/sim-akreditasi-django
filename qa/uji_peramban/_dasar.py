"""Helper bersama uji peramban Playwright (API sync) untuk GitHub Actions.

Semua data dummy. Sandi dibuat acak di runner dan tidak pernah dicetak.
"""
import argparse
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HOST = '127.0.0.1'
PORT = 8000
BASE_URL = f'http://{HOST}:{PORT}'


def setup_django():
    """Panggil django.setup() dengan settings proyek."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    # Playwright sync menjalankan event loop di thread ini; ORM sinkron tetap aman dipakai di sini.
    os.environ.setdefault('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')
    os.chdir(ROOT)
    import django
    django.setup()


def sandi_acak():
    return secrets.token_urlsafe(18)


def baca_argumen(deskripsi=''):
    p = argparse.ArgumentParser(description=deskripsi)
    p.add_argument('--keluaran', required=True, help='folder keluaran')
    args = p.parse_args()
    keluar = Path(args.keluaran)
    keluar.mkdir(parents=True, exist_ok=True)
    return keluar


@contextmanager
def server(keluaran, timeout=60, env_server=None):
    """Nyalakan runserver, tunggu siap, dan selalu matikan di akhir.

    ``env_server`` menambah variabel lingkungan proses server saja, tidak ikut ke Chromium."""
    keluaran = Path(keluaran)
    log = open(keluaran / 'server.log', 'wb')
    proc = subprocess.Popen(
        [sys.executable, 'manage.py', 'runserver', f'{HOST}:{PORT}', '--noreload'],
        cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
        env={**os.environ, **env_server} if env_server else None,
    )
    try:
        batas = time.time() + timeout
        siap = False
        while time.time() < batas:
            if proc.poll() is not None:
                raise RuntimeError(f'runserver berhenti dini (kode {proc.returncode}); lihat server.log')
            try:
                urllib.request.urlopen(f'{BASE_URL}/accounts/login/', timeout=3).close()
                siap = True
                break
            except urllib.error.HTTPError:
                siap = True
                break
            except Exception:
                time.sleep(1)
        if not siap:
            raise RuntimeError(f'server belum siap setelah {timeout} detik')
        yield BASE_URL
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        log.close()


def login(page, username, password, base=BASE_URL):
    """Login lewat form /accounts/login/. Mengembalikan URL akhir."""
    page.goto(f'{base}/accounts/login/')
    page.fill('#id_username', username)
    page.fill('#id_password', password)
    page.click('#loginSubmitBtn')
    page.wait_for_load_state('load')
    return page.url


class PengumpulGalat:
    """Kumpulkan galat konsol JavaScript dan pageerror per halaman."""

    def __init__(self, page):
        self.galat = []
        page.on('console', self._konsol)
        page.on('pageerror', self._pageerror)
        self._page = page

    def _konsol(self, msg):
        if msg.type == 'error':
            self.galat.append(f'console.error @ {self._page.url}: {msg.text}')

    def _pageerror(self, exc):
        self.galat.append(f'pageerror @ {self._page.url}: {exc}')

    def ambil_dan_kosongkan(self):
        hasil, self.galat = self.galat, []
        return hasil


def screenshot(page, keluaran, nama, full_page=True):
    path = Path(keluaran) / f'{nama}.png'
    page.screenshot(path=str(path), full_page=full_page)
    return path.name


class Laporan:
    """Penulis laporan.md: tabel butir dengan LULUS/GAGAL dan yang diamati."""

    def __init__(self, keluaran, judul):
        self.path = Path(keluaran) / 'laporan.md'
        self.judul = judul
        self.baris = []
        self.catatan = []

    def butir(self, nama, lulus, diamati=''):
        self.baris.append((nama, bool(lulus), str(diamati)))
        self.tulis()

    def tambah_catatan(self, teks):
        self.catatan.append(str(teks))
        self.tulis()

    @property
    def semua_lulus(self):
        return bool(self.baris) and all(b[1] for b in self.baris)

    def tulis(self):
        def esc(s):
            return s.replace('|', '\\|').replace('\n', ' ')
        out = [f'# {self.judul}', '', '| Butir | Hasil | Diamati |', '|---|---|---|']
        for nama, lulus, diamati in self.baris:
            out.append(f'| {esc(nama)} | {"LULUS" if lulus else "GAGAL"} | {esc(diamati)} |')
        if self.catatan:
            out += ['', '## Catatan', ''] + [f'- {c}' for c in self.catatan]
        out.append('')
        self.path.write_text('\n'.join(out), encoding='utf-8')


def jalankan(judul, isi, env_server=None):
    """Kerangka utama: isi(keluaran, laporan, base_url, browser) dijalankan
    di dalam server dan Chromium. laporan.md selalu ditulis; kode keluar 1
    bila ada butir GAGAL atau terjadi pengecualian."""
    keluaran = baca_argumen(judul)
    laporan = Laporan(keluaran, judul)
    laporan.tulis()
    kode = 1
    try:
        setup_django()
        with server(keluaran, env_server=env_server) as base:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                try:
                    isi(keluaran, laporan, base, browser)
                finally:
                    browser.close()
        kode = 0 if laporan.semua_lulus else 1
    except Exception as exc:  # noqa: BLE001
        import traceback
        laporan.butir('Eksekusi skrip', False, f'{type(exc).__name__}: {exc}')
        laporan.tambah_catatan('Traceback:\n```\n' + traceback.format_exc()[-3000:] + '\n```')
    finally:
        laporan.tulis()
    return kode
