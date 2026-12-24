"""Pusat Berkas: layanan unggah, pembacaan metadata, dan tautan ke EP.

Berkas Pusat Berkas adalah ``EvidenceFile`` induk (``kelompok`` terisi,
``requirement`` kosong). Tautan ke EP berupa salinan berkas dengan ``induk``
menunjuk ke berkas Pusat Berkas, mengikuti pola ``link_existing_doc``.
Penyimpanan memakai ``upload_to_supabase_storage`` seperti unggah bukti biasa.
"""
import io
import logging
import os
import types
import re
import uuid

import requests
from django.conf import settings

from .dokumen_parser import (
    PANJANG_MAKS_NOMOR, baca_metadata, teks_halaman_pertama_pdf,
)
from .file_security import sanitize_filename, validate_uploaded_file
from .models import AuditLog, EvidenceFile
from .supabase_storage import upload_to_supabase_storage

KELOMPOK = [k for k, _ in EvidenceFile.KELOMPOK_CHOICES]
KELOMPOK_BAWAAN = 'REGULASI'
ROLE_KELOLA = ('SUPER_ADMIN', 'ADMIN_RS', 'KOORDINATOR_POKJA')
PANJANG_NAMA = 250
FOLDER = 'pusat-berkas'

logger = logging.getLogger(__name__)


class BerkasDitolak(Exception):
    """Berkas tidak lolos validasi; pesan siap tampil."""


def dokumen_tampil():
    """Berkas induk yang tampil di Pusat Berkas (bukan bukti EP biasa)."""
    return EvidenceFile.objects.filter(kelompok__in=KELOMPOK, requirement__isnull=True)


def bisa_lihat(user):
    """Membaca, mencetak, dan mengunduh: staf berprofil atau superuser."""
    if not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    return getattr(user, 'profile', None) is not None


def bisa_kelola(user):
    """Mengunggah, menyunting, mengonfirmasi, dan menautkan ke EP."""
    if not bisa_lihat(user):
        return False
    if user.is_superuser:
        return True
    return user.profile.role in ROLE_KELOLA


#: Tab Pusat Berkas: (kode_tab, label, kelompok, sumber_regulasi).
TAB = (
    ('REGULASI_EKSTERNAL', 'Regulasi Eksternal', 'REGULASI', 'EKSTERNAL'),
    ('REGULASI_INTERNAL', 'Regulasi Internal', 'REGULASI', 'INTERNAL'),
    ('PEDOMAN', 'Pedoman', 'PEDOMAN', ''),
    ('SOP', 'SOP', 'SOP', ''),
)
TAB_BAWAAN = 'REGULASI_INTERNAL'
TAB_KODE = {t[0]: t for t in TAB}
#: Parameter lama ``kelompok`` dipetakan ke tab (REGULASI lama = internal).
_TAB_LAMA = {'REGULASI': 'REGULASI_INTERNAL', 'PEDOMAN': 'PEDOMAN', 'SOP': 'SOP'}


def tab_valid(nilai, bawaan=TAB_BAWAAN):
    return nilai if nilai in TAB_KODE else bawaan


def tab_dari_permintaan(data):
    """Tab dari parameter ``tab``; bila tak ada, dari parameter lama ``kelompok``."""
    if data.get('tab') in TAB_KODE:
        return data['tab']
    return _TAB_LAMA.get(data.get('kelompok'), TAB_BAWAAN)


def tab_untuk_berkas(kelompok, sumber):
    """Tab yang memuat berkas; REGULASI bersumber kosong masuk tab internal."""
    if kelompok == 'REGULASI':
        return 'REGULASI_EKSTERNAL' if sumber == 'EKSTERNAL' else 'REGULASI_INTERNAL'
    return _TAB_LAMA.get(kelompok, TAB_BAWAAN)


def kelompok_valid(nilai, bawaan=KELOMPOK_BAWAAN):
    return nilai if nilai in KELOMPOK else bawaan


def nama_dari_berkas(nama_asli):
    """Nama dokumen = nama berkas (tanpa direktori), dipotong agar muat kolom."""
    nama = os.path.basename((nama_asli or '').replace('\\', '/')).strip()
    if not nama:
        nama = 'berkas'
    if len(nama) > PANJANG_NAMA:
        akar, ekstensi = os.path.splitext(nama)
        ekstensi = ekstensi[:10]
        nama = akar[:PANJANG_NAMA - len(ekstensi)] + ekstensi
    return nama


def nama_tampil(file_name):
    """Nama dokumen tanpa ekstensi, untuk judul."""
    akar, ekstensi = os.path.splitext(file_name or '')
    return akar if 1 <= len(ekstensi) <= 6 and akar else (file_name or '')


def adalah_pdf(file_name):
    return (file_name or '').lower().endswith('.pdf')


RINGKASAN_PANJANG = 300
RINGKASAN_MAKS_HALAMAN = 3
#: Batas supaya pratinjau (permintaan GET) tidak membaca PDF besar atau terlalu banyak berkas sekaligus.
RINGKASAN_MAKS_BYTE = 5 * 1024 * 1024
RINGKASAN_MAKS_BERKAS_PER_PERMINTAAN = 2


def anggaran_ringkasan():
    """Anggaran ekstraksi satu permintaan; teruskan ke ``ringkasan_berkas`` untuk tiap berkas."""
    return {'sisa': RINGKASAN_MAKS_BERKAS_PER_PERMINTAAN}


def ringkasan_berkas(f, anggaran=None):
    """300 karakter pertama teks PDF (maks 3 halaman), tanpa AI.

    Diekstrak malas lalu disimpan di ``ringkasan_teks``: ``None`` = belum diekstrak,
    ``''`` = tidak ada teks. ``''`` disimpan hanya bila berkas bukan PDF, tanpa teks,
    atau pypdf gagal mem-parse. Kolom tetap ``None`` (dicoba lagi pada permintaan
    berikutnya) bila pypdf tidak terpasang, ukuran di atas batas atau tak terbaca,
    anggaran permintaan habis, atau storage gagal dibuka/dibaca. Berkas cloud (``file`` kosong,
    ``file_url`` di bucket publik Supabase proyek ini) diunduh dengan batas ukuran yang sama;
    URL lain tidak pernah diminta. Tidak pernah melempar galat.
    """
    if f.ringkasan_teks is not None:
        return f.ringkasan_teks
    cloud = not f.file
    if cloud:
        if not _url_cloud_sah(f.file_url):
            return ''
    if not adalah_pdf(f.file_name):
        return _simpan_ringkasan(f, '')
    if cloud:
        if _ukuran_byte(f.file_size) > RINGKASAN_MAKS_BYTE:
            return ''
    else:
        try:
            if f.file.size > RINGKASAN_MAKS_BYTE:
                return ''
        except Exception:
            return ''
    if anggaran is not None:
        if anggaran['sisa'] <= 0:
            return ''
        anggaran['sisa'] -= 1
    try:
        import pypdf  # impor malas: pypdf hanya dibutuhkan di sini
    except ImportError:
        return ''
    if cloud:
        data = _unduh_cloud(f)
        if data is None:
            return ''
    else:
        try:
            with f.file.open('rb') as stream:
                data = stream.read()
        except Exception:
            logger.warning('Berkas %s tidak terbaca dari storage; ringkasan dicoba lagi nanti.', f.pk)
            return ''
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        teks = ' '.join((page.extract_text() or '')
                        for page in reader.pages[:RINGKASAN_MAKS_HALAMAN])
        ringkas = ' '.join(teks.split())[:RINGKASAN_PANJANG]
    except Exception:
        logger.warning('Ringkasan berkas %s gagal diekstrak.', f.pk)
        ringkas = ''
    return _simpan_ringkasan(f, ringkas)


def _url_cloud_sah(url):
    """Hanya URL publik bucket Supabase proyek ini yang boleh diminta server (cegah SSRF)."""
    dasar = (getattr(settings, 'SUPABASE_URL', '') or '').rstrip('/')
    return bool(dasar and url and url.startswith(f'{dasar}/storage/v1/object/public/'))


def _ukuran_byte(teks):
    """``EvidenceFile.file_size`` berupa teks seperti '1.2 MB'; tak terbaca dianggap melewati batas."""
    cocok = re.fullmatch(r'\s*([\d.,]+)\s*(KB|MB|GB|B)?\s*', teks or '', re.IGNORECASE)
    if not cocok:
        return RINGKASAN_MAKS_BYTE + 1
    try:
        angka = float(cocok.group(1).replace(',', '.'))
    except ValueError:
        return RINGKASAN_MAKS_BYTE + 1
    satuan = {'B': 1, 'KB': 1024, 'MB': 1024 ** 2, 'GB': 1024 ** 3}[(cocok.group(2) or 'B').upper()]
    return int(angka * satuan)


def _unduh_cloud(f):
    """Byte berkas cloud, atau None (kegagalan sementara atau melewati batas; kolom tetap None)."""
    try:
        resp = requests.get(f.file_url, timeout=5, stream=True)
        try:
            if resp.status_code != 200:
                return None
            panjang = resp.headers.get('Content-Length')
            if panjang and panjang.isdigit() and int(panjang) > RINGKASAN_MAKS_BYTE:
                return None
            potongan, total = [], 0
            for bagian in resp.iter_content(chunk_size=64 * 1024):
                total += len(bagian)
                if total > RINGKASAN_MAKS_BYTE:
                    return None
                potongan.append(bagian)
            return b''.join(potongan)
        finally:
            resp.close()
    except requests.RequestException:
        logger.warning('Berkas cloud %s tidak terunduh; ringkasan dicoba lagi nanti.', f.pk)
        return None
    except Exception:
        logger.warning('Berkas cloud %s gagal dibaca; ringkasan dicoba lagi nanti.', f.pk)
        return None


def _simpan_ringkasan(f, ringkas):
    f.ringkasan_teks = ringkas
    f.save(update_fields=['ringkasan_teks'])
    return ringkas


def _nama_simpan(nama):
    """Kunci penyimpanan: ASCII saja (Storage menolak huruf lain) dan pendek; nama tampil tidak diubah."""
    akar, ekstensi = os.path.splitext(sanitize_filename(nama))
    akar = re.sub(r'[^A-Za-z0-9\-]+', '_', akar).strip('_') or 'berkas'
    return akar[:80] + re.sub(r'[^A-Za-z0-9.]+', '', ekstensi)[:10]


def _ukuran(byte):
    if byte >= 1024 * 1024:
        return f"{byte / (1024 * 1024):.1f} MB"
    return f"{byte / 1024:.0f} KB"


def unggah_berkas(file_obj, kelompok, user, sumber_regulasi='', periksa_isi=False):
    """Simpan satu berkas sebagai dokumen Pusat Berkas.

    Metadata hanya usulan: status selalu PERLU_KONFIRMASI, nomor dan tanggal
    kosong bila tidak terbaca. Kegagalan membaca tidak menggagalkan penyimpanan.
    ``periksa_isi`` mencocokkan byte awal dengan ekstensi (unggahan dari Program Kerja Unit).
    """
    # impor malas: unggah_langsung mengimpor modul ini
    from .unggah_langsung import PESAN_COBA_LAGI, BerkasTersimpan, UnggahDitolak, periksa_isi_berkas

    ok, pesan = validate_uploaded_file(file_obj)
    if not ok:
        raise BerkasDitolak(pesan)

    nama = nama_dari_berkas(file_obj.name)
    if periksa_isi:
        try:
            periksa_isi_berkas(file_obj, nama)
        except UnggahDitolak as exc:
            raise BerkasDitolak(str(exc)) from None
    teks = teks_halaman_pertama_pdf(file_obj) if adalah_pdf(nama) else ''
    meta = baca_metadata(nama, teks)

    file_obj.seek(0)
    simpan = upload_to_supabase_storage(
        file_obj, f"{uuid.uuid4().hex[:8]}_{_nama_simpan(nama)}",
        folder=FOLDER)
    if not simpan.get('success'):
        logger.error('Gagal menyimpan berkas Pusat Berkas: %s', simpan.get('error'))
        raise BerkasDitolak(PESAN_COBA_LAGI)

    tersimpan = BerkasTersimpan(
        path=simpan.get('path', ''), url=simpan.get('url', '') if simpan.get('is_cloud') else '',
        nama=nama, ukuran=file_obj.size, content_type=getattr(file_obj, 'content_type', '') or '')
    return daftarkan_berkas(tersimpan, kelompok, user, sumber_regulasi, meta=meta)


def daftarkan_berkas(tersimpan, kelompok, user, sumber_regulasi='', meta=None):
    """Catat berkas yang sudah ada di penyimpanan; URL yang sudah terdaftar tidak digandakan.

    ``tersimpan.url`` kosong berarti berkas lokal di ``tersimpan.path``. Tanpa ``meta``
    (isi berkas tidak ada di server) metadata dibaca dari nama berkas saja. Pemanggil yang
    mungkin dijalankan serentak wajib mengunci baris miliknya lebih dulu.
    """
    if tersimpan.url:
        ada = dokumen_tampil().filter(file_url=tersimpan.url).first()
        if ada is not None:
            return ada
    nama = tersimpan.nama
    meta = meta or baca_metadata(nama, '')
    ef = EvidenceFile.objects.create(
        requirement=None,
        kelompok=kelompok,
        sumber_regulasi=sumber_regulasi if kelompok == 'REGULASI' else '',
        # Berkas lokal hanya lewat FileField (diakses lewat tampilan unduh),
        # bukan lewat URL media publik; berkas cloud lewat URL penyimpanan.
        file=None if tersimpan.url else tersimpan.path,
        file_url=tersimpan.url,
        file_name=nama,
        file_size=_ukuran(tersimpan.ukuran),
        status='DRAFT',
        nomor_dokumen=(meta['nomor'] or '')[:PANJANG_MAKS_NOMOR],
        berlaku_sampai=meta['berlaku_sampai'],
        sumber_pembacaan=meta['sumber'] or '',
        status_metadata='PERLU_KONFIRMASI',
    )
    AuditLog.objects.create(
        user=user, aksi='UPLOAD', model_name='EvidenceFile',
        object_repr=f"Pusat Berkas {kelompok} - {nama}"[:250],
        detail='Berkas diunggah ke Pusat Berkas; metadata menunggu konfirmasi')
    return ef


#: Acuan Langkah 2 Poli Bedah (G7): tautan saja ke dokumen Pusat Berkas hasil seed.
ACUAN_LANGKAH2_BEDAH = (
    ('Triase Red Flags Bedah', 'Triase Red Flags Bedah'),
    ('SOP Alur Rujukan Cito ke IGD', 'SOP Alur Rujukan Cito ke IGD'),
)


def acuan_langkah2_bedah():
    """[{'judul', 'url', 'draf'}] untuk acuan yang sudah ada; kosong bila belum di-seed."""
    from django.urls import reverse

    hasil = []
    for judul, awalan in ACUAN_LANGKAH2_BEDAH:
        f = (EvidenceFile.objects
             .filter(requirement__isnull=True, kelompok__in=KELOMPOK, file_name__startswith=awalan)
             .order_by('pk').first())
        if f is None or not (f.file or f.file_url):
            continue
        hasil.append({
            'judul': judul,
            'url': reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]) + ('?inline=1' if adalah_pdf(f.file_name) else ''),
            'draf': f.status == 'DRAFT',
        })
    return hasil


def tautkan_ke_requirement(induk, requirement, user):
    """Salin berkas Pusat Berkas sebagai bukti pada kebutuhan bukti EP.

    Mengembalikan (salinan, dibuat_baru). Tautan ganda ke requirement yang
    sama tidak digandakan.
    """
    ada = EvidenceFile.objects.filter(requirement=requirement, induk=induk).first()
    if ada:
        return ada, False
    salinan = EvidenceFile.objects.create(
        requirement=requirement,
        induk=induk,
        file=induk.file,
        file_url=induk.file_url,
        file_name=induk.file_name,
        file_size=induk.file_size,
        version=induk.version,
        status=induk.status,
        nomor_dokumen=induk.nomor_dokumen,
        berlaku_sampai=induk.berlaku_sampai,
        sumber_pembacaan=induk.sumber_pembacaan,
        status_metadata=induk.status_metadata,
    )
    AuditLog.objects.create(
        user=user, aksi='UPLOAD', model_name='EvidenceFile',
        object_repr=f"{requirement.standard_item.code} - {salinan.file_name}"[:250],
        detail=f"Menautkan berkas Pusat Berkas ({induk.kelompok}) ke EP")
    return salinan, True


def _indikator_pengganti(berkas):
    """Objek mirip indikator mutu agar mesin usulan EP dapat dipakai ulang."""
    return types.SimpleNamespace(
        nama_indikator=nama_tampil(berkas.file_name), numerator='',
        denominator='', unit=None, jenis='', kode_indikator='')


def usulkan_ep(berkas, user, n=5, boleh=None):
    """Usulan EP untuk berkas Pusat Berkas: AI bila menyala, selain itu leksikal.

    Hanya mengembalikan usulan; tidak membuat tautan. ``boleh`` (opsional) adalah
    callable ``boleh(ep) -> bool`` dari pemanggil (view) untuk cakupan EP
    pengguna; disaring SEBELUM dipangkas ke ``n``. Tiap elemen: ep, code, skor,
    alasan, sumber (LEXICAL atau AI).
    """
    from . import ai_service, ep_sync
    ind = _indikator_pengganti(berkas)

    def _saring(daftar):
        return [u for u in daftar if boleh is None or boleh(u['ep'])][:n]

    try:
        hasil = ai_service.generate_ep_rekomendasi(user, ind)
        data = hasil.get('data') or {}
        sumber = 'AI' if data.get('sumber') == 'AI' else 'LEXICAL'
        usulan = []
        for r in data.get('rekomendasi') or []:
            ep = ep_sync.resolve_ep_by_code(r.get('ep_code'))
            if ep is None:
                continue
            usulan.append({
                'ep': ep, 'code': ep.code, 'skor': float(r.get('confidence') or 0),
                'alasan': r.get('alasan') or 'Kecocokan kata dengan teks EP.',
                'sumber': sumber,
            })
        usulan = _saring(usulan)
        if usulan:
            return usulan
    except Exception:
        logger.exception('Usulan EP lewat AI gagal; memakai kecocokan kata.')
    kolam = n if boleh is None else max(n * 10, 50)
    return _saring([{
        'ep': k['ep'], 'code': k['code'], 'skor': float(k['skor']),
        'alasan': 'Kecocokan kata dengan teks EP.', 'sumber': 'LEXICAL',
    } for k in ep_sync.lexical_top(ind, kolam)])
