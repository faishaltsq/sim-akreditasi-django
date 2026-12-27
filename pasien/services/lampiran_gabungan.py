"""Ekspor gabungan lampiran kunjungan ke satu PDF (Langkah 9 Lapis 3 Poli Bedah).

Hanya lampiran milik kunjungan yang diminta yang ikut; id lain diabaikan. Tiap berkas dibaca
lewat ``sebagai_pdf`` (PDF apa adanya, gambar menjadi satu halaman A4). Kesalahan yang dapat
dijelaskan ke pengguna dilempar sebagai ``ValueError``.
"""
from io import BytesIO

from pypdf import PdfReader, PdfWriter

from pasien.models import LampiranAsesmen

from .igd_attachments import PrivateStorageError
from .lampiran_ekspor import sebagai_pdf

MAKS_KELUARAN = 4 * 1024 * 1024
MAKS_BERKAS = 30
#: Batas teknis ukuran masukan, supaya pilihan yang pasti terlalu berat ditolak sebelum dibaca.
MAKS_MASUKAN = 20 * 1024 * 1024


def pdf(visit, ids):
    """Byte PDF gabungan lampiran ``ids`` milik ``visit``, urut waktu unggah."""
    nomor = {int(i) for i in (str(i) for i in ids) if i.isdecimal()}
    if len(nomor) > MAKS_BERKAS:
        raise ValueError(f'Pilih paling banyak {MAKS_BERKAS} berkas dalam satu gabungan.')
    lampiran = list(LampiranAsesmen.objects.filter(kunjungan=visit, pk__in=nomor)
                    .order_by('diunggah_pada', 'pk'))
    if not lampiran:
        raise ValueError('Centang minimal satu berkas untuk digabung.')
    if sum(berkas.ukuran for berkas in lampiran) > MAKS_MASUKAN:
        raise ValueError(f'Total ukuran berkas yang dipilih terlalu besar (batas '
                         f'{MAKS_MASUKAN // (1024 * 1024)} MB). Kurangi berkas yang dipilih.')
    hasil = PdfWriter()
    for berkas in lampiran:
        judul = berkas.judul or berkas.nama_asli
        try:
            hasil.append(PdfReader(BytesIO(sebagai_pdf(berkas))))
        except PrivateStorageError:
            raise
        except Exception as exc:  # berkas rusak atau terkunci: jelaskan, jangan 500
            raise ValueError(f'Berkas "{judul}" rusak atau terkunci sehingga tidak dapat digabung. '
                             'Hapus centangnya lalu ulangi.') from exc
    keluaran = BytesIO()
    hasil.write(keluaran)
    if keluaran.tell() > MAKS_KELUARAN:
        raise ValueError('Hasil gabungan melebihi 4 MB. Kurangi berkas yang dipilih atau unduh '
                         'satu per satu.')
    return keluaran.getvalue()
