"""Menu yang tampil untuk staf poli harus bisa dibuka (laporan 2026-12-21).

Kepala Unit Poli Spesialis Bedah (profesi perawat) melihat menu "Dashboard
pasien", "Master pasien", "Kunjungan unit saya", dan tombol "Pendaftaran Baru"
yang semuanya berakhir 403: halaman itu mewajibkan modul ``pendaftaran``
(remediasi keamanan 2026-10-31), sedangkan sidebar menyaring dengan modul lain.
Akses tidak dilonggarkan; tautan yang pasti ditolak tidak ditampilkan.

Tombol "Cetak A4" general consent galat 500 untuk kunjungan yang belum punya
dokumen consent.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, Pasien

PASSWORD = 'pass123-rahasia'


def _user(username, role, profesi, unit):
    user = User.objects.create_user(username=username, password=PASSWORD)
    UserProfile.objects.create(user=user, role=role, profesi=profesi, unit_kerja=unit)
    return user


class _Fixture(TestCase):
    def setUp(self):
        self.bedah = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Bedah', 'level': 4})[0]
        self.loket = UnitKerja.objects.get_or_create(
            code='PENDAFTARAN-ADMISSION', defaults={'name': 'Loket', 'level': 4})[0]
        self.kepala_bedah = _user('kepala.bedah', 'KEPALA_UNIT', 'PERAWAT', self.bedah)
        self.petugas_loket = _user('petugas.loket', 'STAF_NON_NAKES', '', self.loket)
        self.pasien = Pasien.objects.create(
            no_rm='RM-MENU-001', nik='3201010101010888', nama_lengkap='Pasien Menu',
            tanggal_lahir=timezone.localdate() - timedelta(days=365 * 35),
            jenis_kelamin='P', alamat='Jl. Uji', no_hp='081200000888')
        self.kunjungan = KunjunganPasien.objects.create(
            pasien=self.pasien, no_kunjungan='KJ-MENU-001', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), status='DAFTAR', status_antrean='MENUNGGU',
            poliklinik='Poli Spesialis Bedah', unit_kerja=self.bedah)

    def _get(self, username, url, **params):
        self.assertTrue(self.client.login(username=username, password=PASSWORD))
        return self.client.get(url, params)


class MenuStafPoliTest(_Fixture):
    TAUTAN_LOKET = ('pasien:dashboard', 'pasien:pasien_daftar', 'pasien:kunjungan_daftar',
                    'pasien:pendaftaran_dashboard')

    def test_staf_poli_tidak_melihat_tautan_yang_ditolak(self):
        resp = self._get('kepala.bedah', reverse('pasien:rajal_dashboard'), poli='Poli Spesialis Bedah')
        self.assertEqual(resp.status_code, 200)
        for nama in self.TAUTAN_LOKET:
            with self.subTest(tautan=nama):
                self.assertNotContains(resp, f'href="{reverse(nama)}"')
                # Tautan yang disembunyikan memang ditolak untuk akun ini.
                self.assertEqual(self.client.get(reverse(nama)).status_code, 403)

    def test_antrean_kosong_tanpa_tombol_daftarkan_untuk_staf_poli(self):
        self.kunjungan.delete()
        resp = self._get('kepala.bedah', reverse('pasien:rajal_dashboard'), poli='Poli Spesialis Bedah')
        self.assertNotContains(resp, 'Daftarkan pasien')
        self.assertNotContains(resp, 'Pendaftaran Baru')

    def test_petugas_loket_tetap_melihat_tautannya(self):
        resp = self._get('petugas.loket', reverse('pasien:pendaftaran_dashboard'))
        self.assertEqual(resp.status_code, 200)
        for nama in self.TAUTAN_LOKET:
            with self.subTest(tautan=nama):
                self.assertContains(resp, f'href="{reverse(nama)}')


class CetakGeneralConsentTanpaDokumenTest(_Fixture):
    def test_kunjungan_tanpa_consent_tidak_galat(self):
        resp = self._get('kepala.bedah', reverse('pasien:cetak_general_consent', args=[self.kunjungan.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Pasien Menu')
