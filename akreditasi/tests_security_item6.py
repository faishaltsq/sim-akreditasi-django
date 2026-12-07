"""Regresi temuan keamanan audit item 6 untuk aplikasi ``akreditasi``.

Temuan #9: ``SupabaseMediaStorage._save`` tidak boleh menembak API dengan kunci
kosong dan harus menyimpan lokal.

Temuan #4 (role gate audit CP + Mode Kunci Survei) tidak lagi punya sasaran di
aplikasi ini: modul audit clinical pathway dicabut di master (dipindah ke proyek
``sim-penelitian-cp``), lihat ``akreditasi/tests_cp_audit_dicabut.py``.
"""
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.test import TestCase

from akreditasi import storage as storage_module
from akreditasi.storage import SupabaseMediaStorage
from akreditasi.supabase_auth import VAR_KUNCI_SERVICE


class StorageKunciKosongTest(TestCase):
    """Temuan #9: tanpa kunci tulis, simpan lokal dan URL ikut lokal."""

    def setUp(self):
        self.media = tempfile.mkdtemp(prefix='aud6-media-')
        self.addCleanup(shutil.rmtree, self.media, True)
        self.addCleanup(setattr, storage_module, '_KUNCI_KOSONG_DICATAT', False)
        self.kosong = {nama: '' for nama in VAR_KUNCI_SERVICE}
        self.kosong['SUPABASE_ANON_KEY'] = ''

    def _settings(self):
        return self.settings(
            SUPABASE_URL='https://contoh.supabase.co',
            SUPABASE_KEY='sb_publishable_uji',
            SUPABASE_ANON_KEY='',
            MEDIA_ROOT=self.media,
            MEDIA_URL='/media/',
        )

    def test_kunci_kosong_tidak_memanggil_api_dan_url_lokal(self):
        with self._settings(), mock.patch.dict(os.environ, self.kosong, clear=False), \
                mock.patch('akreditasi.storage.requests.post') as post:
            storage = SupabaseMediaStorage()
            nama = storage._save('uji/berkas.txt', ContentFile(b'isi uji'))
            url_instance_sama = storage.url(nama)
            url_instance_baru = SupabaseMediaStorage().url(nama)
        post.assert_not_called()
        self.assertEqual(nama, storage_module.PREFIX_LOKAL + 'uji/berkas.txt')
        tersimpan = Path(self.media, nama)
        self.assertTrue(tersimpan.exists())
        self.assertEqual(tersimpan.read_bytes(), b'isi uji')
        # URL harus menunjuk MEDIA_URL, bukan bucket Supabase yang tidak pernah
        # menerima objek ini. Prefix tersimpan di nama sehingga proses baru
        # (cold start) tetap menyimpulkan hal yang sama.
        self.assertEqual(url_instance_sama, '/media/lokal/uji/berkas.txt')
        self.assertEqual(url_instance_baru, '/media/lokal/uji/berkas.txt')
        self.assertNotIn('contoh.supabase.co', url_instance_sama)

    def test_nama_lokal_konsisten_di_exists_size_delete_tanpa_api(self):
        with self._settings(), mock.patch.dict(os.environ, self.kosong, clear=False), \
                mock.patch('akreditasi.storage.requests.post') as post, \
                mock.patch('akreditasi.storage.requests.head') as head, \
                mock.patch('akreditasi.storage.requests.delete') as hapus:
            storage = SupabaseMediaStorage()
            nama = storage._save('uji/berkas.txt', ContentFile(b'isi uji'))
            self.assertTrue(storage.exists(nama))
            self.assertEqual(storage.size(nama), len(b'isi uji'))
            storage.delete(nama)
        post.assert_not_called()
        head.assert_not_called()
        hapus.assert_not_called()
        self.assertFalse(Path(self.media, nama).exists())

    def test_kunci_tersedia_tetap_memanggil_api_dan_url_cloud(self):
        with self._settings(), mock.patch.dict(
                os.environ, {**self.kosong, 'SUPABASE_STORAGE_SERVICE_KEY': 'svc-uji'},
                clear=False), \
                mock.patch('akreditasi.storage.requests.post') as post:
            post.return_value.status_code = 200
            storage = SupabaseMediaStorage()
            nama = storage._save('uji/berkas.txt', ContentFile(b'isi uji'))
            url = storage.url(nama)
        post.assert_called_once()
        self.assertEqual(nama, 'uji/berkas.txt')
        self.assertEqual(
            url,
            'https://contoh.supabase.co/storage/v1/object/public/'
            'bukti-akreditasi/uji/berkas.txt')
