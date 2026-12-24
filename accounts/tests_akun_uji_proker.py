"""Akun uji Program Kerja (``siapkan_akun_uji_proker``): enam akun, dua penugasan, sandi hanya dari env."""
import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import Group, Permission, User
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import Category, Framework, UnitKerja
from akreditasi.proker_models import PenugasanPMKP
from akreditasi.proker_services.kesiapan import kesiapan_alur
from akreditasi.tests_utils import make_unit, make_user

SANDI = 'Kuda-Biru-Tujuh-42!'
AKUN = {
    'uji.dirut': ('KEPALA_UNIT', 'DIRUT'),
    'uji.kabid.yanmed': ('KEPALA_UNIT', 'BID-YANMED'),
    'uji.ka.irin': ('KEPALA_UNIT', 'IRIN'),
    'uji.ka.irj': ('KEPALA_UNIT', 'IRJ'),
    'uji.pj.bangsal': ('STAF_NAKES', 'BANGSAL-DEWASA'),
    'uji.validator.pmkp': ('STAF_NAKES', 'MUTU-PEL'),
}
TUGAS = {
    ('uji.pj.bangsal', 'BANGSAL-DEWASA', 'PJ_PMKP_UNIT'),
    ('uji.validator.pmkp', 'BID-YANMED', 'VALIDATOR_DATA'),
}


def jalankan(*args, sandi=SANDI):
    out = StringIO()
    with mock.patch.dict(os.environ, {'AKUN_UJI_PASSWORD': sandi or ''}):
        if sandi is None:
            os.environ.pop('AKUN_UJI_PASSWORD', None)
        call_command('siapkan_akun_uji_proker', *args, stdout=out, stderr=out)
    return out.getvalue()


def tugas_aktif():
    return set(PenugasanPMKP.objects.filter(aktif=True, user__username__in=AKUN)
               .values_list('user__username', 'unit__code', 'peran'))


class AkunUjiProkerTest(TestCase):
    def assert_tidak_ada_akun(self):
        self.assertFalse(User.objects.filter(username__in=AKUN).exists())
        self.assertFalse(PenugasanPMKP.objects.exists())

    def test_enam_akun_dan_dua_penugasan(self):
        jalankan()
        self.assertEqual(set(User.objects.filter(username__startswith='uji.')
                             .values_list('username', flat=True)), set(AKUN))
        for username, (role, kode) in AKUN.items():
            with self.subTest(username=username):
                user = User.objects.get(username=username)
                self.assertTrue(user.check_password(SANDI))
                self.assertEqual((user.is_active, user.is_staff, user.is_superuser), (True, False, False))
                profil = user.profile
                self.assertEqual((profil.role, profil.unit_kerja.code), (role, kode))
                self.assertIn('(akun uji)', profil.full_name)
                self.assertTrue(profil.is_active_member)
                self.assertEqual(profil.custom_permissions, {})
        self.assertEqual(tugas_aktif(), TUGAS)
        self.assertEqual(PenugasanPMKP.objects.count(), 2)

    def test_jalankan_dua_kali_tidak_ganda(self):
        jalankan()
        awal = timezone.localdate() - timedelta(days=30)
        PenugasanPMKP.objects.update(mulai=awal, aktif=False, selesai=awal)
        jalankan(sandi='Sandi-Baru-Lima-77#')
        self.assertEqual(User.objects.filter(username__in=AKUN).count(), 6)
        self.assertEqual(UserProfile.objects.filter(user__username__in=AKUN).count(), 6)
        self.assertEqual(PenugasanPMKP.objects.count(), 2)
        self.assertEqual(tugas_aktif(), TUGAS)
        self.assertEqual(set(PenugasanPMKP.objects.values_list('mulai', 'selesai')), {(awal, None)})
        self.assertTrue(User.objects.get(username='uji.dirut').check_password('Sandi-Baru-Lima-77#'))

    def test_diulang_memulihkan_keadaan_dan_mengakhiri_tugas_lain(self):
        jalankan()
        user = User.objects.get(username='uji.ka.irin')
        user.is_active = False
        user.save()
        user.groups.add(Group.objects.create(name='grup-liar'))
        user.user_permissions.add(Permission.objects.first())
        profil = user.profile
        profil.role = 'ADMIN_RS'
        profil.unit_kerja = UnitKerja.objects.get(code='DIRUT')
        profil.custom_permissions = {'can_manage_users': True}
        profil.is_active_member = False
        profil.save()
        kerangka = Framework.objects.create(name='Kerangka Uji')
        profil.pokja_access.add(Category.objects.create(framework=kerangka, code='UJI', name='Pokja Uji'))
        liar = PenugasanPMKP.objects.create(
            user=user, unit=UnitKerja.objects.get(code='IRJ'), peran='VALIDATOR_DATA')
        jalankan()
        user.refresh_from_db()
        profil.refresh_from_db()
        liar.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertFalse(user.groups.exists())
        self.assertFalse(user.user_permissions.exists())
        self.assertFalse(profil.pokja_access.exists())
        self.assertEqual((profil.role, profil.unit_kerja.code, profil.custom_permissions,
                          profil.is_active_member), ('KEPALA_UNIT', 'IRIN', {}, True))
        self.assertEqual((liar.aktif, liar.selesai), (False, timezone.localdate()))
        self.assertEqual(tugas_aktif(), TUGAS)

    def test_nonaktifkan_menutup_akun_dan_penugasan(self):
        jalankan()
        lain = make_user('orang.lain', 'KEPALA_UNIT', unit=UnitKerja.objects.get(code='IRIN'))
        tugas_lain = PenugasanPMKP.objects.create(
            user=lain, unit=UnitKerja.objects.get(code='IRIN'), peran='PJ_PMKP_UNIT')
        keluaran = jalankan('--nonaktifkan', sandi=None)
        self.assertIn('6 akun uji ditutup', keluaran)
        for username in AKUN:
            user = User.objects.get(username=username)
            self.assertFalse(user.is_active, username)
            self.assertFalse(user.has_usable_password(), username)
        self.assertEqual(tugas_aktif(), set())
        self.assertEqual(PenugasanPMKP.objects.count(), 3)
        self.assertEqual(
            set(PenugasanPMKP.objects.filter(user__username__in=AKUN).values_list('selesai', flat=True)),
            {timezone.localdate()})
        lain.refresh_from_db()
        tugas_lain.refresh_from_db()
        self.assertTrue(lain.is_active and lain.has_usable_password() and tugas_lain.aktif)

    def test_nonaktifkan_aman_bila_akun_sebagian_atau_belum_ada(self):
        self.assertIn('0 akun uji ditutup', jalankan('--nonaktifkan', sandi=''))
        make_user('uji.dirut', 'KEPALA_UNIT')
        self.assertIn('1 akun uji ditutup', jalankan('--nonaktifkan', sandi=''))
        self.assertEqual(User.objects.filter(username__in=AKUN).count(), 1)

    def test_akun_berhak_istimewa_tidak_diambil_alih(self):
        for bendera in ('is_staff', 'is_superuser'):
            with self.subTest(bendera=bendera):
                asli = make_user('uji.ka.irj', 'ADMIN_RS')
                setattr(asli, bendera, True)
                asli.save()
                with self.assertRaisesMessage(CommandError, 'uji.ka.irj'):
                    jalankan()
                self.assertEqual(User.objects.filter(username__in=AKUN).count(), 1)
                self.assertIn('uji.ka.irj', jalankan('--nonaktifkan', sandi=''))
                asli.refresh_from_db()
                self.assertTrue(asli.is_active and asli.has_usable_password())
                self.assertEqual(asli.profile.role, 'ADMIN_RS')
                asli.delete()

    def test_sandi_tidak_tercetak(self):
        self.assertNotIn(SANDI, jalankan())
        self.assertNotIn(SANDI, jalankan())
        self.assertNotIn(SANDI, jalankan('--nonaktifkan'))

    def test_sandi_kosong_pendek_atau_lemah_batal_semua(self):
        for sandi in (None, '', 'a' * 11, 'password1234', '123456789012'):
            with self.subTest(sandi=sandi), self.assertRaises(CommandError):
                jalankan(sandi=sandi)
        self.assert_tidak_ada_akun()

    def test_sandi_ditolak_untuk_akun_terakhir_batal_semua(self):
        # Mirip nama pengguna akun keenam saja: lima akun pertama lolos validator.
        with self.assertRaisesMessage(CommandError, 'uji.validator.pmkp'):
            jalankan(sandi='uji.validator.pmkp')
        self.assert_tidak_ada_akun()

    def test_unit_hilang_batal_semua(self):
        UnitKerja.objects.filter(code='IRJ').update(code='IRJ-X')
        UnitKerja.objects.filter(code='MUTU-PEL').update(code='MUTU-PEL-X')
        with self.assertRaises(CommandError) as ctx:
            jalankan()
        self.assertIn('IRJ', str(ctx.exception))
        self.assertIn('MUTU-PEL', str(ctx.exception))
        self.assert_tidak_ada_akun()

    def test_setelah_pemetaan_alur_bangsal_dewasa_lengkap(self):
        call_command('petakan_jenjang_proker', stdout=StringIO())
        jalankan()
        baris = {b['unit'].code: b for b in kesiapan_alur()}
        self.assertEqual(baris['BANGSAL-DEWASA']['kurang'], [])
