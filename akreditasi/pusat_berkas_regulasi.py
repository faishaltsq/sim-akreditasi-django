"""Tautan regulasi eksternal Pusat Berkas: verifikasi URL dan seed idempoten.

Setiap URL dibuka dan judul halamannya diperiksa sebelum disimpan. URL yang
gagal diverifikasi disimpan kosong dengan keterangan ``tautan belum diverifikasi``,
kecuali baris itu sudah punya URL (lolos sebelumnya atau diisi admin): URL lama dipertahankan.
Pengambil URL (``ambil``) disuntikkan agar tes tidak menyentuh jaringan.
"""
import re

import requests

from .models import EvidenceFile, TautanKelengkapanUnit, TautanRegulasiEksternal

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
        lulus, catatan = False, 'tanpa URL'
        if calon and not tanpa_jaringan:
            lulus, catatan = periksa_tautan(calon, d['token'], ambil=ambil)
        elif tanpa_jaringan:
            catatan = 'tanpa jaringan'
        lama = TautanRegulasiEksternal.objects.filter(nomor=d['nomor']).first()
        defaults = {'judul': d['judul'], 'status': d['status'], 'urutan': urutan}
        if lulus:
            defaults.update(url=calon, keterangan='')
        elif lama is not None and lama.url:
            # Hanya pemeriksaan yang lulus menulis URL; URL lama tidak dihapus.
            catatan = f'{catatan}; URL lama dipertahankan'
        else:
            defaults.update(url='', keterangan=KETERANGAN_BELUM)
        obj, _ = TautanRegulasiEksternal.objects.update_or_create(
            nomor=d['nomor'], defaults=defaults)
        baris[d['nomor']] = obj
        hasil.append({'nomor': d['nomor'], 'url': obj.url, 'terverifikasi': lulus,
                      'catatan': catatan})
    for d in DATA_REGULASI:
        pengganti = baris.get(d['pengganti'])
        if baris[d['nomor']].pengganti != pengganti:
            baris[d['nomor']].pengganti = pengganti
            baris[d['nomor']].save(update_fields=['pengganti'])
    return hasil


#: Kolom "Contoh Isi / Fungsi di Poli Bedah" (kutipan docx v2.3). Label diambil dari
#: ``TautanKelengkapanUnit.KATEGORI_CHOICES`` (hanya empat kategori Poli Bedah; kategori
#: bangsal ada di ``proker_services/dokumen_wajib.py``) agar tidak ada salinan kedua.
_CONTOH_KELENGKAPAN = {
    'KREDENSIAL': 'Bukti STR, SIP, SPK, dan RKK aktif bagi dokter spesialis bedah serta perawat pelaksana.',
    'FORMULIR_RM': ('Lembar skrining, asesmen awal, CPPT, lembar informed consent tindakan, '
                    'formulir permintaan penunjang, dan lembar edukasi/kontrol.'),
    'LOGBOOK_INVENTARIS': ('Logbook pemakaian alkes/BMHP, kartu stok/pemantauan kedaluwarsa, '
                           'jadwal pembersihan/sterilisasi alat, dan daftar inventaris ruang.'),
    'MUTU_KESELAMATAN': ('Rekap indikator mutu unit (misalnya waktu tunggu rawat jalan, '
                         'kepatuhan identifikasi, kepatuhan informed consent atau site marking), '
                         'laporan insiden keselamatan pasien, dan evaluasi kepatuhan SPO.'),
}
KATEGORI_KELENGKAPAN = tuple(
    {'kode': kode, 'label': label, 'contoh': _CONTOH_KELENGKAPAN[kode]}
    for kode, label in TautanKelengkapanUnit.KATEGORI_CHOICES)
KODE_KELENGKAPAN = frozenset(k['kode'] for k in KATEGORI_KELENGKAPAN)


def status_dari(berkas):
    """'ADA', 'DRAF', atau 'BELUM' dari berkas yang tertaut pada satu kategori."""
    if not berkas:
        return 'BELUM'
    if any(b.status_metadata == 'DIKONFIRMASI' or b.status == 'VALID' for b in berkas):
        return 'ADA'
    return 'DRAF'


def status_kelengkapan(unit_kode='POLI-BEDAH', daftar=KATEGORI_KELENGKAPAN, tautan=None):
    """Status per kategori ``daftar``, hanya dari tautan manual.

    ``tautan`` (opsional) adalah queryset tautan unit itu yang sudah disaring pemanggil.

    ADA: ada berkas tertaut yang metadatanya sudah dikonfirmasi lewat Sunting
    (``status_metadata == 'DIKONFIRMASI'``) atau berstatus ``VALID``.
    DRAF: ada berkas tertaut tetapi tidak satu pun memenuhi syarat itu.
    BELUM: tidak ada berkas tertaut.
    """
    if tautan is None:
        tautan = TautanKelengkapanUnit.objects.filter(unit_kode=unit_kode)
    tautan = tautan.select_related('berkas').order_by('ditautkan_at', 'pk')
    per_kategori = {}
    for t in tautan:
        per_kategori.setdefault(t.kategori, []).append(t.berkas)
    hasil = []
    for k in daftar:
        berkas = per_kategori.get(k['kode'], [])
        hasil.append({**k, 'status': status_dari(berkas), 'berkas': berkas})
    return hasil


def tautkan_kelengkapan(unit_kode, kategori, berkas, user):
    """Tautkan ``berkas`` ke kategori; kembalikan ``(tautan, baru)`` tanpa menggandakan."""
    return TautanKelengkapanUnit.objects.get_or_create(
        unit_kode=unit_kode, kategori=kategori, berkas=berkas,
        defaults={'ditautkan_oleh': user})


def lepas_kelengkapan(unit_kode, kategori, berkas):
    """Lepas tautan (berkas tidak dihapus); kembalikan jumlah tautan yang dilepas."""
    jumlah, _ = TautanKelengkapanUnit.objects.filter(
        unit_kode=unit_kode, kategori=kategori, berkas=berkas).delete()
    return jumlah
