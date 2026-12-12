"""Tautan regulasi eksternal Pusat Berkas: verifikasi URL dan seed idempoten.

Setiap URL dibuka dan judul halamannya diperiksa sebelum disimpan. URL yang
gagal diverifikasi disimpan kosong dengan keterangan ``tautan belum diverifikasi``.
Pengambil URL (``ambil``) disuntikkan agar tes tidak menyentuh jaringan.
"""
import re

import requests

from .models import TautanRegulasiEksternal

KETERANGAN_BELUM = 'tautan belum diverifikasi'
TIMEOUT_DETIK = 15
_POLA_JUDUL = re.compile(r'<title[^>]*>(.*?)</title>', re.DOTALL | re.IGNORECASE)

#: Data seed (spec B5). URL KMK 1596/2024 sengaja kosong: hanya lewat argumen.
DATA_REGULASI = (
    {'judul': 'PP 47/2021 tentang Penyelenggaraan Bidang Perumahsakitan',
     'nomor': 'PP 47/2021', 'status': 'DICABUT', 'pengganti': 'PP 28/2024',
     'url': 'https://peraturan.bpk.go.id/Details/161982/pp-no-47-tahun-2021',
     'token': ('47', '2021')},
    {'judul': 'PP 28/2024', 'nomor': 'PP 28/2024', 'status': 'BERLAKU', 'pengganti': '',
     'url': 'https://peraturan.bpk.go.id/Details/294077/pp-no-28-tahun-2024',
     'token': ('28', '2024')},
    {'judul': 'KMK HK.01.07/MENKES/1128/2022 tentang Standar Akreditasi RS',
     'nomor': 'HK.01.07/MENKES/1128/2022', 'status': 'DICABUT',
     'pengganti': 'HK.01.07/MENKES/1596/2024',
     'url': 'https://keslan.kemkes.go.id/view_unduhan/59/kepmenkes-nomor-1128-tahun-2022',
     'token': ('1128', '2022')},
    {'judul': 'KMK HK.01.07/MENKES/1596/2024',
     'nomor': 'HK.01.07/MENKES/1596/2024', 'status': 'BERLAKU', 'pengganti': '',
     'url': '', 'token': ('1596', '2024')},
)


def periksa_tautan(url, token_wajib, ambil=requests.get):
    """Buka ``url``; sah bila status 200 dan judul memuat semua token (huruf kecil).

    Mengembalikan ``(sah, judul_atau_alasan)``.
    """
    try:
        respons = ambil(url, timeout=TIMEOUT_DETIK)
    except Exception as exc:  # galat jaringan apa pun berarti belum terverifikasi
        return False, f'galat jaringan: {exc}'
    if respons.status_code != 200:
        return False, f'status {respons.status_code}'
    cocok = _POLA_JUDUL.search(respons.text or '')
    judul = ' '.join(cocok.group(1).split()) if cocok else ''
    judul_kecil = judul.lower()
    sah = bool(judul) and all(t.lower() in judul_kecil for t in token_wajib)
    return sah, judul


def seed_tautan_regulasi(ambil=requests.get, url_kmk_1596='', tanpa_jaringan=False):
    """Tulis empat tautan regulasi (idempoten per nomor); kembalikan ringkasan per baris."""
    hasil = []
    baris = {}
    for urutan, d in enumerate(DATA_REGULASI, start=1):
        calon = d['url'] or (url_kmk_1596 or '').strip()
        url, catatan = '', 'tanpa URL'
        if calon and not tanpa_jaringan:
            sah, catatan = periksa_tautan(calon, d['token'], ambil=ambil)
            if sah:
                url = calon
        elif tanpa_jaringan:
            catatan = 'tanpa jaringan'
        obj, _ = TautanRegulasiEksternal.objects.update_or_create(
            nomor=d['nomor'],
            defaults={
                'judul': d['judul'], 'status': d['status'], 'url': url,
                'keterangan': '' if url else KETERANGAN_BELUM, 'urutan': urutan,
            })
        baris[d['nomor']] = obj
        hasil.append({'nomor': d['nomor'], 'url': url, 'terverifikasi': bool(url),
                      'catatan': catatan})
    for d in DATA_REGULASI:
        pengganti = baris.get(d['pengganti'])
        if baris[d['nomor']].pengganti != pengganti:
            baris[d['nomor']].pengganti = pengganti
            baris[d['nomor']].save(update_fields=['pengganti'])
    return hasil
