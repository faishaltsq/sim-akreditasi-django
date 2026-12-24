"""Operasi ``tetapkan_dpjp_unit``: DPJP untuk kunjungan RAJAL aktif tanpa DPJP.

Laporan 2026-12-24: order penunjang Bedah terkunci karena kunjungan 40/41/43
belum punya DPJP. Perintah ini menetapkan akun dokter unit lewat penulis
tunggal ``assign_dpjp``; dry-run tidak menulis, kunjungan ber-DPJP dan yang
sudah ditutup tidak disentuh.
"""
from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, Pasien, PenugasanDpjpEpisode


class TetapkanDpjpUnitTest(TestCase):
    def setUp(self):
        self.bedah = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Bedah', 'level': 4})[0]
        self.jantung = UnitKerja.objects.get_or_create(
            code='POLI-JANTUNG', defaults={'name': 'Poliklinik Jantung', 'level': 4})[0]
        self.dokter = self._user('dokter.bedah', 'STAF_NAKES', 'DOKTER_SPESIALIS', self.bedah)
        self.dokter_lain = self._user('dokter.bedah2', 'STAF_NAKES', 'DOKTER_SPESIALIS', self.bedah)
        self.perawat = self._user('perawat.bedah', 'STAF_NAKES', 'PERAWAT', self.bedah)
        self.admin = User.objects.create_superuser('admin.ops', 'admin@rs.test', 'x-rahasia-123')
        UserProfile.objects.create(user=self.admin, role='SUPER_ADMIN')
        self.pasien = Pasien.objects.create(
            no_rm='RM-DPJP-OPS-1', nik='3201010101010888', nama_lengkap='Pasien Operasi DPJP',
            tanggal_lahir=timezone.localdate() - timedelta(days=365 * 40),
            jenis_kelamin='L', alamat='Jl. Uji No. 8', no_hp='081200000888')

    def _user(self, username, role, profesi, unit):
        user = User.objects.create_user(username=username, password='x-rahasia-123')
        UserProfile.objects.create(user=user, role=role, profesi=profesi, unit_kerja=unit)
        return user

    def _kunjungan(self, no, unit, status='DAFTAR', jenis='RAJAL'):
        return KunjunganPasien.objects.create(
            pasien=self.pasien, no_kunjungan=no, jenis_kunjungan=jenis,
            tanggal_masuk=timezone.now(), status=status,
            poliklinik='Poli Spesialis Bedah', unit_kerja=unit)

    def _jalankan(self, *extra, dokter='dokter.bedah', oleh='admin.ops'):
        out = StringIO()
        call_command('tetapkan_dpjp_unit', '--unit', 'POLI-BEDAH', '--dokter', dokter,
                     '--oleh', oleh, *extra, stdout=out)
        return out.getvalue()

    def test_dry_run_tidak_menulis(self):
        self._kunjungan('REG-OPS-1', self.bedah)
        out = self._jalankan()
        self.assertIn('Dry-run: 1 kunjungan', out)
        self.assertFalse(PenugasanDpjpEpisode.objects.exists())

    def test_terapkan_hanya_kunjungan_aktif_tanpa_dpjp_di_unit(self):
        target = self._kunjungan('REG-OPS-1', self.bedah)
        ber_dpjp = self._kunjungan('REG-OPS-2', self.bedah)
        PenugasanDpjpEpisode.objects.create(
            visit=ber_dpjp, doctor=self.dokter_lain, unit=self.bedah, assignment_type='PRIMARY',
            valid_from=timezone.localdate(), valid_until=timezone.localdate() + timedelta(days=30),
            is_active=True, source_version='UJI', assigned_by=self.admin)
        tutup = self._kunjungan('REG-OPS-3', self.bedah, status='PULANG')
        unit_lain = self._kunjungan('REG-OPS-4', self.jantung)
        ranap = self._kunjungan('REG-OPS-5', self.bedah, jenis='RANAP')

        out = self._jalankan('--terapkan')

        self.assertIn('1 kunjungan kini ber-DPJP dokter.bedah', out)
        baris = PenugasanDpjpEpisode.objects.get(visit=target, is_active=True)
        self.assertEqual(baris.doctor, self.dokter)
        self.assertEqual(baris.assigned_by, self.admin)
        self.assertTrue(baris.source_version.startswith('OPERASI_PRODUKSI:REG-OPS-1:'))
        target.refresh_from_db()
        self.assertEqual(target.dpjp, 'dokter.bedah')
        self.assertEqual(PenugasanDpjpEpisode.objects.get(visit=ber_dpjp).doctor, self.dokter_lain)
        for k in (tutup, unit_lain, ranap):
            self.assertFalse(PenugasanDpjpEpisode.objects.filter(visit=k).exists())

    def test_aman_diulang(self):
        self._kunjungan('REG-OPS-1', self.bedah)
        self._jalankan('--terapkan')
        out = self._jalankan('--terapkan')
        self.assertIn('0 kunjungan kini ber-DPJP', out)
        self.assertEqual(PenugasanDpjpEpisode.objects.count(), 1)

    def test_tolak_akun_bukan_dokter_unit(self):
        self._kunjungan('REG-OPS-1', self.bedah)
        with self.assertRaisesMessage(CommandError, 'bukan akun dokter aktif'):
            self._jalankan(dokter='perawat.bedah')

    def test_tolak_penetap_tanpa_wewenang(self):
        self._kunjungan('REG-OPS-1', self.bedah)
        with self.assertRaisesMessage(CommandError, 'tidak boleh menetapkan DPJP'):
            self._jalankan('--terapkan', oleh='perawat.bedah')
        self.assertFalse(PenugasanDpjpEpisode.objects.exists())
