"""Unggah langsung dari peramban ke Supabase Storage, untuk video dan berkas di atas 4 MB.

Server hanya menandatangani (``buat_tiket``) lalu memeriksa objek yang benar-benar
tersimpan (``selesaikan``). Bucket bersifat publik, jadi semua isian klien tidak
dipercaya: path dipilih server, tanda tangan tanpa upsert, dan berkas yang gagal
diperiksa ditimpa dengan isi pengganti sehingga path-nya tetap terisi.
"""
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

import requests
from django.conf import settings
from django.core import signing

from akreditasi.file_security import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_BYTES
from akreditasi.models import EvidenceFile
from akreditasi.proker_models import BuktiProker
from akreditasi.pusat_berkas import _nama_simpan, nama_dari_berkas
from akreditasi.supabase_auth import ada_kunci_layanan, kunci_tulis_storage

BATAS_DOKUMEN = MAX_FILE_SIZE_BYTES  # 25 MB
BATAS_VIDEO = 50 * 1024 * 1024
# Sampai batas ini berkas selain video lewat formulir biasa: Vercel menolak permintaan di atas 4,5 MB.
BATAS_RUTE_BIASA = 4 * 1024 * 1024
EKSTENSI_VIDEO = ('.mp4',)
UMUR_TIKET = 7200
BATAS_WAKTU = 15  # detik, untuk setiap panggilan ke penyimpanan
_GARAM = 'akreditasi.unggah_langsung'
ISI_PENGGANTI = b'Berkas ditolak saat pemeriksaan.'

_OFFICE = 'application/vnd.openxmlformats-officedocument.'
TIPE_KONTEN = {
    '.pdf': 'application/pdf',
    '.doc': 'application/msword',
    '.docx': _OFFICE + 'wordprocessingml.document',
    '.xls': 'application/vnd.ms-excel',
    '.xlsx': _OFFICE + 'spreadsheetml.sheet',
    '.ppt': 'application/vnd.ms-powerpoint',
    '.pptx': _OFFICE + 'presentationml.presentation',
    '.txt': 'text/plain',
    '.csv': 'text/csv',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.zip': 'application/zip',
    '.mp4': 'video/mp4',
}

PESAN_COBA_LAGI = 'Penyimpanan berkas sedang tidak dapat dihubungi. Silakan coba lagi.'
PESAN_TIKET = 'Tiket unggah tidak berlaku. Unggah ulang berkasnya.'


class UnggahDitolak(Exception):
    """Unggahan tidak dapat diterima; pesan siap tampil."""


class TiketMati(UnggahDitolak):
    """Tiket ini tidak akan pernah berhasil; berkas harus diunggah ulang dengan tiket baru."""


class HapusGagal(Exception):
    """Objek tidak dapat dipastikan terhapus; pesan tanpa alamat maupun kunci."""


@dataclass
class BerkasTersimpan:
    path: str
    url: str
    nama: str
    ukuran: int
    content_type: str


def _konfigurasi():
    """(alamat dasar, header berkunci), atau None bila Supabase tidak diatur."""
    dasar = (getattr(settings, 'SUPABASE_URL', '') or '').rstrip('/')
    kunci_settings = getattr(settings, 'SUPABASE_KEY', '')
    if not (dasar and kunci_settings):
        return None
    kunci = kunci_tulis_storage(kunci_settings)
    if not kunci:
        return None
    return f'{dasar}/storage/v1', {'Authorization': f'Bearer {kunci}', 'apiKey': kunci}


def _bucket():
    return getattr(settings, 'SUPABASE_BUCKET', 'bukti-akreditasi')


def _batas(ekstensi):
    return BATAS_VIDEO if ekstensi in EKSTENSI_VIDEO else BATAS_DOKUMEN


def _periksa_nama_ukuran(nama, ukuran, video=True):
    ekstensi = Path(nama).suffix.lower()
    if ekstensi not in ALLOWED_EXTENSIONS and ekstensi not in EKSTENSI_VIDEO:
        raise UnggahDitolak(
            'Tipe berkas tidak diizinkan. Format yang diterima: PDF, DOC, DOCX, XLS, XLSX, '
            'PPT, PPTX, TXT, CSV, JPG, PNG, WEBP, ZIP' + (', MP4.' if video else '.'))
    if not isinstance(ukuran, int):
        raise UnggahDitolak('Ukuran berkas tidak valid.')
    if ukuran <= 0:
        raise UnggahDitolak('Berkas yang diunggah kosong (0 byte).')
    if ukuran > _batas(ekstensi):
        raise UnggahDitolak(
            f'Ukuran berkas melebihi batas maksimal {_batas(ekstensi) // (1024 * 1024)} MB.')
    return ekstensi


def _path_baru(folder, nama):
    return f'{folder}/{uuid.uuid4().hex[:12]}_{_nama_simpan(nama)}'


def buat_tiket(user, nama: str, ukuran: int, tujuan: str, folder: str, video=True) -> dict:
    """Tiket dan URL unggah bertanda tangan untuk satu berkas; ``video=False`` menolak MP4.

    ``{'langsung': False}`` berarti berkas dikirim lewat rute formulir biasa.
    """
    # Cc dan Cf: karakter kontrol dan pembalik arah tidak boleh ada di nama tampil.
    nama = nama_dari_berkas(
        ''.join(c for c in nama or '' if unicodedata.category(c) not in ('Cc', 'Cf')))
    ekstensi = _periksa_nama_ukuran(nama, ukuran, video)
    if not video and ekstensi in EKSTENSI_VIDEO:
        raise UnggahDitolak('Video tidak dapat diunggah sebagai dokumen.')
    if ekstensi not in EKSTENSI_VIDEO and ukuran <= BATAS_RUTE_BIASA:
        return {'langsung': False}
    konfigurasi = _konfigurasi()
    if konfigurasi is None:
        return {'langsung': False}
    dasar, header = konfigurasi
    path = _path_baru(folder, nama)
    try:
        # Tanpa upsert: objek yang sudah lolos pemeriksaan tidak bisa ditimpa.
        balasan = requests.post(
            f'{dasar}/object/upload/sign/{_bucket()}/{path}',
            headers={**header, 'x-upsert': 'false'}, timeout=BATAS_WAKTU)
        if balasan.status_code != 200:
            raise UnggahDitolak(PESAN_COBA_LAGI)
        url = balasan.json()['url']
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise UnggahDitolak(PESAN_COBA_LAGI) from None
    tiket = signing.TimestampSigner(salt=_GARAM).sign_object({
        'user': user.pk, 'path': path, 'nama': nama, 'ukuran': ukuran, 'tujuan': tujuan})
    return {
        'langsung': True, 'tiket': tiket, 'url_unggah': f'{dasar}{url}',
        'content_type': TIPE_KONTEN[ekstensi],
    }


def _baca_tiket(tiket, user, tujuan):
    try:
        isi = signing.TimestampSigner(salt=_GARAM).unsign_object(tiket or '', max_age=UMUR_TIKET)
    except signing.SignatureExpired:
        raise TiketMati('Tiket unggah sudah kedaluwarsa. Unggah ulang berkasnya.') from None
    except (signing.BadSignature, ValueError, TypeError):
        raise TiketMati(PESAN_TIKET) from None
    if isi['user'] != user.pk or isi['tujuan'] != tujuan:
        raise TiketMati(PESAN_TIKET)
    return isi


def _baca_objek(url, header):
    """(ukuran sebenarnya, 16 byte pertama, content type) tanpa mengunduh seluruh berkas."""
    try:
        balasan = requests.get(
            url, headers={**header, 'Range': 'bytes=0-15', 'Accept-Encoding': 'identity'},
            stream=True, timeout=BATAS_WAKTU)
        try:
            status = balasan.status_code
            if status in (400, 404):  # Storage membalas 400 untuk objek yang tidak ada
                raise TiketMati(
                    'Berkas belum ada di penyimpanan. Unggah ulang lalu coba lagi.')
            if status in (200, 206) and balasan.headers.get(
                    'Content-Encoding', 'identity').lower() != 'identity':
                raise UnggahDitolak(PESAN_COBA_LAGI)  # ukuran terkompresi tidak bisa dipercaya
            if status == 416:  # tidak ada byte 0: objek kosong
                return 0, b'', ''
            if status == 206:
                ukuran = balasan.headers.get('Content-Range', '').rpartition('/')[2]
            elif status == 200:
                ukuran = balasan.headers.get('Content-Length', '')
            else:
                raise UnggahDitolak(PESAN_COBA_LAGI)
            ukuran = int(ukuran)
            awal = b''
            for potongan in balasan.iter_content(chunk_size=16):
                awal += potongan
                if len(awal) >= 16:
                    break
            return ukuran, awal[:16], balasan.headers.get('Content-Type', '')
        finally:
            balasan.close()
    except (requests.RequestException, ValueError):
        raise UnggahDitolak(PESAN_COBA_LAGI) from None


def _isi_cocok(ekstensi, awal):
    if ekstensi == '.pdf':
        return awal.startswith(b'%PDF')
    if ekstensi == '.mp4':
        return awal[4:8] == b'ftyp'
    if ekstensi in ('.docx', '.xlsx', '.pptx', '.zip'):
        return awal.startswith(b'PK')
    if ekstensi in ('.doc', '.xls', '.ppt'):
        return awal.startswith(b'\xd0\xcf\x11\xe0')
    if ekstensi in ('.jpg', '.jpeg'):
        return awal.startswith(b'\xff\xd8\xff')
    if ekstensi == '.png':
        return awal.startswith(b'\x89PNG\r\n\x1a\n')
    if ekstensi == '.webp':
        return awal[:4] == b'RIFF' and awal[8:12] == b'WEBP'
    if ekstensi in ('.txt', '.csv'):
        return b'\x00' not in awal and not awal.removeprefix(b'\xef\xbb\xbf').lstrip().startswith(b'<')
    return False


def _pesan_isi(ekstensi):
    return f"Isi berkas tidak sesuai dengan tipe '{ekstensi}'."


def periksa_isi_berkas(file_obj, nama):
    """Pemeriksaan isi yang sama untuk berkas yang lewat formulir biasa; posisi kembali ke 0."""
    ekstensi = Path(nama).suffix.lower()
    file_obj.seek(0)
    awal = file_obj.read(16)
    file_obj.seek(0)
    if not _isi_cocok(ekstensi, awal):
        raise UnggahDitolak(_pesan_isi(ekstensi))


def _tipe_cocok(ekstensi, tipe):
    tipe = tipe.lower()
    # Koma ditolak: peramban dapat memakai tipe terakhir dari daftar.
    if any(terlarang in tipe for terlarang in (',', 'html', 'svg')):
        return False
    return tipe.split(';')[0].strip() == TIPE_KONTEN[ekstensi]


def _url_publik(dasar, path):
    return f'{dasar}/object/public/{_bucket()}/{path}'


def hapus_objek(path):
    """Hapus satu objek; objek yang memang sudah tidak ada dianggap berhasil.

    Dipakai ``proker_services.bukti.hapus_bukti`` (hapus bukti oleh pengguna) dan perintah
    pemeliharaan. Alur unggah menimpa, tidak pernah menghapus. Ditolak tanpa kunci layanan:
    kunci anon bisa membalas "tidak ada" untuk objek yang masih tersimpan.
    """
    if not ada_kunci_layanan():
        raise HapusGagal('kunci layanan penyimpanan belum diatur')
    konfigurasi = _konfigurasi()
    if konfigurasi is None:
        raise HapusGagal('penyimpanan belum diatur')
    dasar, header = konfigurasi
    try:
        balasan = requests.delete(
            f'{dasar}/object/{_bucket()}/{path}', headers=header, timeout=BATAS_WAKTU)
    except requests.RequestException as exc:
        raise HapusGagal(type(exc).__name__) from None
    if balasan.status_code == 200:
        return
    # Storage membalas 400 atau 404; status saja tidak cukup (kunci atau bucket salah juga begitu).
    if balasan.status_code in (400, 404):
        try:
            isi = balasan.json()
            if isi.get('message') == 'Object not found' or isi.get('code') == 'NoSuchKey':
                return
        except (ValueError, AttributeError):
            pass
    raise HapusGagal(f'status {balasan.status_code}')


def _ganti_bila_belum_tercatat(path, url, url_publik, header):
    if (BuktiProker.objects.filter(path=path).exists()
            or EvidenceFile.objects.filter(file_url=url_publik).exists()):
        return
    # Ditimpa, bukan DELETE: path yang kosong bisa diisi lagi dengan token unggah yang sama.
    # Dengan path selalu terisi, isi yang lolos tidak berubah, jadi pemeriksaan yang gagal
    # (termasuk yang terlambat) tidak pernah menyangkut berkas yang tercatat.
    try:
        status = requests.post(
            url, headers={**header, 'x-upsert': 'true', 'Content-Type': 'text/plain'},
            data=ISI_PENGGANTI, timeout=BATAS_WAKTU).status_code
    except requests.RequestException as exc:
        status = type(exc).__name__
    if status not in (200, 201):
        print(f'[Unggah Langsung]: gagal mengganti {path} ({status})')


def selesaikan(tiket: str, user, tujuan: str) -> BerkasTersimpan:
    """Periksa objek yang benar-benar tersimpan untuk tiket ini."""
    isi = _baca_tiket(tiket, user, tujuan)
    konfigurasi = _konfigurasi()
    if konfigurasi is None:
        raise UnggahDitolak(PESAN_COBA_LAGI)
    dasar, header = konfigurasi
    path = isi['path']
    url = f'{dasar}/object/{_bucket()}/{path}'
    ukuran, awal, tipe = _baca_objek(url, header)
    ekstensi = Path(path).suffix
    try:
        if awal and awal == ISI_PENGGANTI[:16]:
            raise UnggahDitolak('Berkas ini sudah ditolak saat pemeriksaan. Unggah ulang.')
        _periksa_nama_ukuran(path, ukuran)
        if ukuran != isi['ukuran']:
            raise UnggahDitolak('Ukuran berkas tidak sama dengan yang didaftarkan.')
        if not _isi_cocok(ekstensi, awal):
            raise UnggahDitolak(_pesan_isi(ekstensi))
        if not _tipe_cocok(ekstensi, tipe):
            raise UnggahDitolak(f"Tipe konten berkas tidak sesuai dengan tipe '{ekstensi}'.")
    except UnggahDitolak as exc:
        _ganti_bila_belum_tercatat(path, url, _url_publik(dasar, path), header)
        raise TiketMati(str(exc)) from None
    return BerkasTersimpan(
        path=path, url=_url_publik(dasar, path), nama=isi['nama'],
        ukuran=ukuran, content_type=TIPE_KONTEN[ekstensi])
