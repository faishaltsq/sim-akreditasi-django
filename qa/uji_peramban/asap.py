"""Uji asap: server menyala, halaman login 200, tanpa galat JS, satu screenshot."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d


def isi(keluaran, laporan, base, browser):
    laporan.butir('Server menyala', True, f'melayani {base}')
    page = browser.new_page(viewport={'width': 1280, 'height': 800})
    galat = d.PengumpulGalat(page)
    resp = page.goto(f'{base}/accounts/login/')
    page.wait_for_load_state('networkidle')
    laporan.butir('/accounts/login/ menjawab 200', resp.status == 200, f'status HTTP {resp.status}')
    daftar = galat.ambil_dan_kosongkan()
    laporan.butir('Tanpa galat JavaScript', not daftar, '; '.join(daftar) or '0 galat konsol/pageerror')
    judul = page.title()
    laporan.butir('Form login tampil', page.locator('#loginSubmitBtn').count() == 1, f'judul halaman: {judul!r}')
    berkas = d.screenshot(page, keluaran, 'login')
    laporan.butir('Screenshot diambil', (Path(keluaran) / berkas).exists(), berkas)
    page.close()


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji asap', isi))
