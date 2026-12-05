"""Tes pemilihan kunci penulisan Supabase Storage.

Kunci tidak boleh tertanam di kode: repo ini publik, dan kunci ``anon`` lama
memberi siapa pun hak tulis ke bucket bukti.
"""
import os
import re
from pathlib import Path
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from akreditasi.storage import SupabaseMediaStorage
from akreditasi.supabase_auth import kunci_tulis_storage
from akreditasi.supabase_storage import upload_to_supabase_storage

AKAR = Path(__file__).resolve().parent
POLA_JWT = re.compile(r'eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}')
VAR = ('SUPABASE_STORAGE_SERVICE_KEY', 'HC_PRIVATE_STORAGE_SERVICE_KEY', 'SUPABASE_ANON_KEY')


def _lingkungan(**isi):
    """Lingkungan bersih dari tiga variabel kunci, ditambah ``isi``."""
    bersih = {k: v for k, v in os.environ.items() if k not in VAR}
    bersih.update(isi)
    return patch.dict(os.environ, bersih, clear=True)


class KunciTulisStorageTest(SimpleTestCase):

    def test_kunci_service_khusus_storage_didahulukan(self):
        with _lingkungan(SUPABASE_STORAGE_SERVICE_KEY='kunci-khusus', HC_PRIVATE_STORAGE_SERVICE_KEY='kunci-hc'):
            self.assertEqual(kunci_tulis_storage('eyJabc.def.ghi'), 'kunci-khusus')

    def test_kunci_service_hc_dipakai_bila_yang_khusus_kosong(self):
        with _lingkungan(HC_PRIVATE_STORAGE_SERVICE_KEY='kunci-hc'):
            self.assertEqual(kunci_tulis_storage(''), 'kunci-hc')

    def test_kunci_publishable_ditolak_tetapi_jwt_dari_settings_diterima(self):
        with _lingkungan():
            self.assertEqual(kunci_tulis_storage('sb_publishable_xyz'), '')
            self.assertEqual(kunci_tulis_storage('eyJabc.def.ghi'), 'eyJabc.def.ghi')

    def test_tanpa_kunci_apa_pun_hasilnya_kosong_bukan_kunci_bawaan(self):
        with _lingkungan():
            self.assertEqual(kunci_tulis_storage(''), '')

    def test_tidak_ada_kunci_jwt_tertanam_di_modul_penyimpanan(self):
        for nama in ('storage.py', 'supabase_storage.py', 'supabase_auth.py'):
            teks = (AKAR / nama).read_text(encoding='utf-8')
            self.assertIsNone(POLA_JWT.search(teks), nama)


@override_settings(SUPABASE_URL='https://contoh.test', SUPABASE_KEY='sb_publishable_xyz')
class PenulisanStorageTest(SimpleTestCase):

    def test_header_media_storage_memakai_kunci_service_dari_env(self):
        with _lingkungan(HC_PRIVATE_STORAGE_SERVICE_KEY='kunci-hc'):
            header = SupabaseMediaStorage()._get_headers()
        self.assertEqual(header['Authorization'], 'Bearer kunci-hc')
        self.assertEqual(header['apiKey'], 'kunci-hc')

    def test_unggah_tanpa_kunci_tidak_memanggil_api_dan_tidak_membocorkan_header_kosong(self):
        berkas = Mock()
        berkas.content_type = 'application/pdf'
        with _lingkungan(), patch('akreditasi.supabase_storage.requests.post') as kirim, \
                patch('akreditasi.supabase_storage.default_storage') as lokal:
            lokal.save.return_value = 'bukti/a.pdf'
            lokal.url.return_value = '/media/bukti/a.pdf'
            hasil = upload_to_supabase_storage(berkas, 'a.pdf')
        kirim.assert_not_called()
        self.assertFalse(hasil['is_cloud'])

    def test_unggah_dengan_kunci_service_memanggil_api_dengan_bearer_yang_benar(self):
        berkas = Mock()
        berkas.content_type = 'application/pdf'
        berkas.read.return_value = b'isi'
        respons = Mock(status_code=200)
        with _lingkungan(HC_PRIVATE_STORAGE_SERVICE_KEY='kunci-hc'), \
                patch('akreditasi.supabase_storage.requests.post', return_value=respons) as kirim:
            hasil = upload_to_supabase_storage(berkas, 'a.pdf')
        self.assertTrue(hasil['is_cloud'])
        self.assertEqual(kirim.call_args.kwargs['headers']['Authorization'], 'Bearer kunci-hc')
