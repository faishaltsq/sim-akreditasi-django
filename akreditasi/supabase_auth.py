"""Pemilihan kunci Supabase untuk menulis ke Storage.

Tidak ada kunci di kode: repo ini publik, dan kunci ``anon`` yang pernah
tertanam memberi siapa pun hak tulis ke bucket bukti.
"""
import os

from django.conf import settings

# Kunci service dibaca dari lingkungan; urutan ini menentukan yang dipakai.
VAR_KUNCI_SERVICE = ('SUPABASE_STORAGE_SERVICE_KEY', 'HC_PRIVATE_STORAGE_SERVICE_KEY')


def ada_kunci_layanan():
    """Apakah kunci service Storage tersedia di lingkungan.

    Tanpa kunci ini balasan "tidak ada" dari Storage tidak membuktikan objeknya hilang.
    """
    return any(os.environ.get(nama, '').strip() for nama in VAR_KUNCI_SERVICE)


def kunci_tulis_storage(kunci_settings=''):
    """Kembalikan kunci untuk header Storage, atau teks kosong bila tidak ada.

    Kunci service dari lingkungan didahulukan. Cadangan hanya berupa JWT
    (``eyJ...``) dari pengaturan atau ``SUPABASE_ANON_KEY``; kunci
    ``sb_publishable_*`` ditolak karena Storage meminta JWT pada Authorization.
    """
    for nama in VAR_KUNCI_SERVICE:
        nilai = os.environ.get(nama, '').strip()
        if nilai:
            return nilai
    for nilai in (
        kunci_settings,
        getattr(settings, 'SUPABASE_ANON_KEY', ''),
        os.environ.get('SUPABASE_ANON_KEY', ''),
    ):
        nilai = (nilai or '').strip()
        if nilai.startswith('eyJ'):
            return nilai
    return ''
