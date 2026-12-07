"""Regresi temuan keamanan audit item 6 untuk aplikasi ``akreditasi``.

Temuan #4: peran khusus modul audit CP (tanpa ``KEPALA_UNIT`` untuk baca semua
dan tanpa siapa pun selain manajer untuk menulis) serta Mode Kunci Survei.
Temuan #9: ``SupabaseMediaStorage._save`` tidak boleh menembak API dengan kunci
kosong dan harus menyimpan lokal.
"""
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.test import TestCase
from django.urls import reverse

from akreditasi import storage as storage_module
from akreditasi.cp_audit_services import (
    boleh_baca_semua_audit_cp, boleh_kelola_audit_cp,
)
from akreditasi.storage import SupabaseMediaStorage
from akreditasi.supabase_auth import VAR_KUNCI_SERVICE
from akreditasi.system_models import SystemConfig
from akreditasi.tests_cp_audit_helpers import buat_jalur, buat_sampel, buat_user


def _freeze(aktif):
    SystemConfig._solo_cache = None
    konfigurasi = SystemConfig.get_solo()
    konfigurasi.survey_freeze_mode = aktif
    konfigurasi.save(update_fields=['survey_freeze_mode'])
    SystemConfig._solo_cache = None


class AuditCPRoleGateTest(TestCase):
    """Temuan #4: KEPALA_UNIT tidak lagi membaca/mengelola seluruh audit CP."""

    def setUp(self):
        self.manajer = buat_user('cp-manajer', role='ADMIN_RS')
        self.pokja = buat_user('cp-pokja', role='KOORDINATOR_POKJA')
        self.asesor = buat_user('cp-asesor', role='ASESOR')
        self.kepala = buat_user('cp-kepala', role='KEPALA_UNIT')
        self.jalur = buat_jalur()
        self.sampel = buat_sampel(self.jalur, self.manajer)
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def test_gate_baca_semua_tanpa_kepala_unit(self):
        for user in (self.manajer, self.pokja, self.asesor):
            self.assertTrue(boleh_baca_semua_audit_cp(user), user.username)
        self.assertFalse(boleh_baca_semua_audit_cp(self.kepala))

    def test_gate_kelola_hanya_manajer(self):
        for user in (self.manajer, self.pokja):
            self.assertTrue(boleh_kelola_audit_cp(user), user.username)
        self.assertFalse(boleh_kelola_audit_cp(self.asesor))
        self.assertFalse(boleh_kelola_audit_cp(self.kepala))

    def test_kepala_unit_tidak_bisa_membaca_seluruh_rs(self):
        self.client.force_login(self.kepala)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_daftar')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_rekap')).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('akreditasi:cp_audit_sinkron'),
                             {'tahun': 2026, 'bulan': 1}).status_code, 403)

    def test_asesor_membaca_tetapi_tidak_mengelola(self):
        self.client.force_login(self.asesor)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_rekap')).status_code, 200)
        self.assertEqual(
            self.client.post(
                reverse('akreditasi:cp_audit_final', args=[self.sampel.pk])).status_code,
            403)

    def test_manajer_tetap_membaca_dan_mengelola(self):
        self.client.force_login(self.manajer)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_rekap')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_tarik')).status_code, 200)


class AuditCPFreezeTest(TestCase):
    """Temuan #4: Mode Kunci Survei menutup semua jalur tulis audit CP."""

    def setUp(self):
        self.manajer = buat_user('cp-freeze-manajer', role='ADMIN_RS')
        self.pokja = buat_user('cp-freeze-pokja', role='KOORDINATOR_POKJA')
        self.superuser = buat_user('cp-freeze-super', superuser=True)
        self.jalur = buat_jalur(kode='CP-FREEZE')
        self.sampel = buat_sampel(self.jalur, self.manajer, kode='CPA-FREEZE-1')
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def test_semua_tulis_ditolak_saat_freeze(self):
        _freeze(True)
        for user in (self.manajer, self.pokja):
            self.client.force_login(user)
            kasus = (
                ('get', reverse('akreditasi:cp_audit_baru'), None),
                ('get', reverse('akreditasi:cp_audit_tarik'), None),
                ('post', reverse('akreditasi:cp_audit_final', args=[self.sampel.pk]), {}),
                ('post', reverse('akreditasi:cp_audit_buka', args=[self.sampel.pk]),
                 {'alasan': 'koreksi'}),
                ('post', reverse('akreditasi:cp_audit_sinkron'),
                 {'tahun': 2026, 'bulan': 1}),
                ('get', reverse('akreditasi:cp_audit_jalur_ubah', args=[self.jalur.pk]), None),
                ('post', reverse('akreditasi:cp_audit_lembar', args=[self.sampel.pk]), {}),
            )
            for metode, url, data in kasus:
                respons = getattr(self.client, metode)(url, data or {})
                self.assertEqual(respons.status_code, 403, f'{user.username} {metode} {url}')

    def test_tulis_kembali_terbuka_saat_freeze_mati(self):
        _freeze(False)
        self.client.force_login(self.manajer)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_tarik')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_baru')).status_code, 200)

    def test_superuser_tetap_dapat_menulis_saat_freeze(self):
        _freeze(True)
        self.client.force_login(self.superuser)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_tarik')).status_code, 200)


class StorageKunciKosongTest(TestCase):
    """Temuan #9: tanpa kunci tulis, jangan panggil API; simpan lokal."""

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
        )

    def test_kunci_kosong_tidak_memanggil_api_dan_simpan_lokal(self):
        with self._settings(), mock.patch.dict(os.environ, self.kosong, clear=False), \
                mock.patch('akreditasi.storage.requests.post') as post:
            nama = SupabaseMediaStorage()._save(
                'uji/berkas.txt', ContentFile(b'isi uji'))
        post.assert_not_called()
        self.assertEqual(nama, 'uji/berkas.txt')
        tersimpan = Path(self.media, nama)
        self.assertTrue(tersimpan.exists())
        self.assertEqual(tersimpan.read_bytes(), b'isi uji')

    def test_kunci_tersedia_tetap_memanggil_api(self):
        with self._settings(), mock.patch.dict(
                os.environ, {**self.kosong, 'SUPABASE_STORAGE_SERVICE_KEY': 'svc-uji'},
                clear=False), \
                mock.patch('akreditasi.storage.requests.post') as post:
            post.return_value.status_code = 200
            nama = SupabaseMediaStorage()._save(
                'uji/berkas.txt', ContentFile(b'isi uji'))
        post.assert_called_once()
        self.assertEqual(nama, 'uji/berkas.txt')
