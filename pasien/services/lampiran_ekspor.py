"""Ekspor lampiran kunjungan ke PDF (Task 18).

PDF dikembalikan apa adanya. PNG dan JPEG dibungkus menjadi PDF satu halaman.
Pemanggil bertanggung jawab atas pemeriksaan hak akses; modul ini hanya membaca
berkas lewat ``attachment_file`` (jalur yang sama dengan unduhan lampiran lama,
termasuk batas ukuran dan penyimpanan privat).
"""
from io import BytesIO
from pathlib import Path

from PIL import Image

from .igd_attachments import attachment_file

EKSTENSI_GAMBAR = {'.png', '.jpg', '.jpeg'}


def nama_pdf(record):
    """Nama berkas PDF: nama asli tanpa ekstensi lalu ``.pdf``."""
    return Path(record.nama_asli).stem + '.pdf'


def sebagai_pdf(record):
    """Isi PDF satu lampiran. ``ValueError`` bila bentuknya tidak didukung."""
    ekstensi = Path(record.nama_asli).suffix.lower()
    aliran = attachment_file(record)
    try:
        isi = aliran.read()
    finally:
        aliran.close()
    if ekstensi == '.pdf':
        if not isi.startswith(b'%PDF-'):
            raise ValueError('Isi berkas bukan PDF yang sah.')
        return isi
    if ekstensi in EKSTENSI_GAMBAR:
        try:
            gambar = Image.open(BytesIO(isi))
            gambar.load()
        except Exception as exc:
            raise ValueError('Isi berkas bukan gambar yang sah.') from exc
        keluar = BytesIO()
        gambar.convert('RGB').save(keluar, format='PDF')
        return keluar.getvalue()
    raise ValueError('Format lampiran tidak dapat diekspor ke PDF.')
