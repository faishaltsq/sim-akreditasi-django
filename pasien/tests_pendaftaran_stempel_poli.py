"""Pendaftaran RAJAL dengan Poli Tujuan langsung masuk antrean poli itu.

Bug produksi 2026-12-20: petugas mendaftarkan pasien lewat form Pendaftaran
dengan Poli Tujuan 'Poli Spesialis Bedah', tetapi antrean Poli Spesialis Bedah
kosong. ``kunjungan_baru`` menstempel unit petugas pendaftar
(PENDAFTARAN-ADMISSION), dan stempel itu menang atas peta poliklinik, sehingga
kunjungan tidak pernah dimiliki POLI-BEDAH sampai petugas mengklik
"Ubah Routing". Keputusan pengguna: pendaftaran dengan Poli Tujuan sama dengan
routing ke poli itu.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, Pasien


class PendaftaranStempelUnitPoliTest(TestCase):
    password = 'pass123-rahasia'

    def setUp(self):
        self.unit_pendaftaran = UnitKerja.objects.get_or_create(
            code='PENDAFTARAN-ADMISSION',
            defaults={'name': 'Unit Pendaftaran & Admission', 'level': 4})[0]
        self.unit_bedah = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH',
            defaults={'name': 'Poliklinik Bedah', 'level': 4})[0]
        self.petugas = self._user('petugas.daftar', 'STAF_NON_NAKES', self.unit_pendaftaran)
        self.kepala_bedah = self._user('kepala.bedah', 'KEPALA_UNIT', self.unit_bedah)
        self.pasien = Pasien.objects.create(
            no_rm='RM-STEMPEL-001', nik='3201010101010777',
            nama_lengkap='Pasien Stempel Poli',
            tanggal_lahir=timezone.localdate() - timedelta(days=365 * 40),
            jenis_kelamin='L', alamat='Jl. Uji No. 7', no_hp='081200000777',
        )

    def _user(self, username, role, unit):
        user = User.objects.create_user(
            username=username, email=f'{username}@rs.test', password=self.password)
        UserProfile.objects.create(user=user, role=role, unit_kerja=unit)
        return user

    def _login(self, username):
        self.assertTrue(self.client.login(username=username, password=self.password))

    def _daftar(self, poliklinik):
        self._login('petugas.daftar')
        return self.client.post(reverse('pasien:kunjungan_baru'), {
            'pasien_id': self.pasien.pk,
            'jenis_kunjungan': 'RAJAL',
            # Form pendaftaran mengirim LABEL pilihan, bukan kodenya.
            'poliklinik': poliklinik,
            'penjamin': 'UMUM',
        })

    def test_label_poli_tujuan_menstempel_unit_poli(self):
        self._daftar('Poli Spesialis Bedah')
        k = KunjunganPasien.objects.get(pasien=self.pasien)
        self.assertEqual(k.unit_kerja, self.unit_bedah)
        self.assertEqual(k.status, 'DAFTAR')

    def test_kode_poli_tujuan_menstempel_unit_poli(self):
        self._daftar('POLI_BEDAH')
        k = KunjunganPasien.objects.get(pasien=self.pasien)
        self.assertEqual(k.unit_kerja, self.unit_bedah)

    def test_pasien_muncul_di_antrean_poli_bedah(self):
        self._daftar('Poli Spesialis Bedah')
        self.client.logout()
        self._login('kepala.bedah')
        resp = self.client.get(reverse('pasien:rajal_dashboard'),
                               {'poli': 'Poli Spesialis Bedah'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.pasien.nama_lengkap)

    def test_poli_tanpa_unit_tetap_memakai_unit_pendaftar(self):
        """POLI_UMUM belum punya unit kerja: jangan menebak unit lain."""
        self._daftar('Poli Umum')
        k = KunjunganPasien.objects.get(pasien=self.pasien)
        self.assertEqual(k.unit_kerja, self.unit_pendaftaran)

    def test_petugas_dikembalikan_ke_dasbor_pendaftaran(self):
        """Rekam klinis kini milik poli; jangan arahkan petugas ke halaman 403."""
        resp = self._daftar('Poli Spesialis Bedah')
        self.assertRedirects(resp, reverse('pasien:pendaftaran_dashboard'),
                             fetch_redirect_response=False)


class StempelUnitPoliRajalCommandTest(TestCase):
    """Data lama: kunjungan RAJAL aktif yang tertahan di unit loket."""

    def setUp(self):
        self.loket = UnitKerja.objects.get_or_create(
            code='PENDAFTARAN-ADMISSION', defaults={'name': 'Loket', 'level': 4})[0]
        self.bedah = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Bedah', 'level': 4})[0]
        self.pasien = Pasien.objects.create(
            no_rm='RM-STEMPEL-002', nik='3201010101010778', nama_lengkap='Pasien Lama',
            tanggal_lahir=timezone.localdate() - timedelta(days=365 * 50),
            jenis_kelamin='P', alamat='Jl. Uji', no_hp='081200000778')

    def _kunjungan(self, no, poliklinik, status='DAFTAR'):
        return KunjunganPasien.objects.create(
            pasien=self.pasien, no_kunjungan=no, jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), status=status, poliklinik=poliklinik,
            unit_kerja=self.loket)

    def _jalankan(self, *args):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command('stempel_unit_poli_rajal', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_tidak_menulis(self):
        k = self._kunjungan('KJ-ST-1', 'Poli Spesialis Bedah')
        out = self._jalankan()
        self.assertIn('1 kunjungan akan dipindahkan', out)
        k.refresh_from_db()
        self.assertEqual(k.unit_kerja, self.loket)

    def test_terapkan_memindahkan_label_baru_dan_lama(self):
        baru = self._kunjungan('KJ-ST-2', 'Poli Spesialis Bedah')
        lama = self._kunjungan('KJ-ST-3', 'Poli Bedah Umum')
        umum = self._kunjungan('KJ-ST-4', 'Poli Umum')
        selesai = self._kunjungan('KJ-ST-5', 'Poli Spesialis Bedah', status='SELESAI')
        self._jalankan('--terapkan')
        for k in (baru, lama, umum, selesai):
            k.refresh_from_db()
        self.assertEqual(baru.unit_kerja, self.bedah)
        self.assertEqual(lama.unit_kerja, self.bedah)
        self.assertEqual(umum.unit_kerja, self.loket)
        self.assertEqual(selesai.unit_kerja, self.loket)
