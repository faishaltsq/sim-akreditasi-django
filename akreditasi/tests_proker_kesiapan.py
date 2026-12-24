"""Kesiapan alur persetujuan: pejabat penyusun, penyetuju, penetap, dan validator per unit."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi import proker_akses as akses
from akreditasi.models import UnitKerja
from akreditasi.proker_models import PenugasanPMKP
from akreditasi.proker_services.kesiapan import kekurangan_unit, kesiapan_alur
from akreditasi.proker_services.program import buat_program
from akreditasi.tests_utils import make_unit, make_user


def tugaskan(user, unit, peran, **kwargs):
    return PenugasanPMKP.objects.create(user=user, unit=unit, peran=peran, **kwargs)


def baris_untuk(unit):
    return next(b for b in kesiapan_alur() if b['unit'].pk == unit.pk)


class KesiapanDasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Data seed historis sudah berjenjang; kosongkan agar hierarki uji deterministik.
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.rs = make_unit('T3B2-DIRUT', 'Direksi Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T3B2-YANMED', 'Bidang Yanmed Uji', level=2, jenjang_proker=2,
                               induk_proker=cls.rs)
        cls.irin = make_unit('T3B2-IRIN', 'Instalasi Rawat Inap Uji', jenjang_proker=3,
                             induk_proker=cls.bidang)
        cls.bangsal = make_unit('T3B2-BA', 'Bangsal Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.yatim = make_unit('T3B2-YT', 'Unit Tanpa Induk Uji', jenjang_proker=4)
        cls.tanpa_jenjang = make_unit('T3B2-NOL', 'Unit Tanpa Jenjang Uji')
        cls.kepala_rs = make_user('t3b2_dirut', 'KEPALA_UNIT', unit=cls.rs)
        cls.kepala_bidang = make_user('t3b2_kabid', 'KEPALA_UNIT', unit=cls.bidang)
        cls.kepala_irin = make_user('t3b2_kairin', 'KEPALA_UNIT', unit=cls.irin)
        cls.kepala_bangsal = make_user('t3b2_karu', 'KEPALA_UNIT', unit=cls.bangsal)
        cls.validator = make_user('t3b2_validator', 'STAF_NAKES', unit=cls.irin)
        tugaskan(cls.validator, cls.irin, 'VALIDATOR_DATA')
        cls.pj = make_user('t3b2_pj', 'STAF_NAKES', unit=cls.bangsal)
        tugaskan(cls.pj, cls.bangsal, 'PJ_PMKP_UNIT')
        cls.admin = make_user('t3b2_admin', 'ADMIN_RS')


class KesiapanAlurTests(KesiapanDasar):
    def test_rantai_lengkap_kurang_kosong(self):
        baris = baris_untuk(self.bangsal)
        self.assertEqual(baris['kurang'], [])
        self.assertEqual(sorted(baris['penyusun']), ['t3b2_karu', 't3b2_pj'])
        self.assertEqual(baris['penyetuju'], ['t3b2_kairin'])
        self.assertEqual(baris['penetap'], ['t3b2_dirut'])
        self.assertEqual(baris['validator'], ['t3b2_validator'])
        self.assertEqual(kekurangan_unit(self.bangsal), [])

    def test_nama_lengkap_profil_didahulukan(self):
        User.objects.filter(pk=self.kepala_irin.pk).update(first_name='Label', last_name='Akun')
        UserProfile.objects.filter(user__in=[self.kepala_irin, self.pj]).update(full_name='Rina Wati')
        baris = baris_untuk(self.bangsal)
        self.assertEqual(baris['penyetuju'], ['Rina Wati'])  # dari profil kepala unit
        self.assertEqual(baris['penyusun'], ['Rina Wati', 't3b2_karu'])  # dari penugasan PJ

    def test_nama_cadangan_tanpa_nama_profil_atau_tanpa_profil(self):
        User.objects.filter(pk__in=[self.kepala_irin.pk, self.pj.pk]).update(
            first_name='Sari', last_name='Dewi')
        UserProfile.objects.filter(user__in=[self.pj, self.validator]).delete()
        baris = baris_untuk(self.bangsal)
        self.assertEqual(baris['penyetuju'], ['Sari Dewi'])
        self.assertEqual(baris['penyusun'], ['Sari Dewi', 't3b2_karu'])
        self.assertEqual(baris['validator'], ['t3b2_validator'])

    def test_atasan_kosong_disebut(self):  # RL-1
        self.kepala_irin.delete()
        self.assertIn('PENYETUJU', baris_untuk(self.bangsal)['kurang'])
        self.assertEqual(kekurangan_unit(self.bangsal), [
            'Belum ada kepala unit aktif di Instalasi Rawat Inap Uji (T3B2-IRIN) untuk menyetujui.'])

    def test_unit_tanpa_induk_disebut(self):
        baris = baris_untuk(self.yatim)
        self.assertEqual(baris['kurang'], ['PENYUSUN', 'PENYETUJU', 'VALIDATOR'])
        self.assertEqual(kekurangan_unit(self.yatim), [
            'Belum ada kepala unit atau PJ PMKP unit aktif di Unit Tanpa Induk Uji (T3B2-YT) '
            'untuk menyusun.',
            'Unit Tanpa Induk Uji (T3B2-YT) belum memiliki induk perencanaan, sehingga belum ada '
            'yang dapat menyetujui.',
            'Belum ada validator data aktif di Unit Tanpa Induk Uji (T3B2-YT) atau atasannya '
            'untuk validasi data.',
        ])

    def test_tanpa_unit_jenjang_1_aktif(self):
        UnitKerja.objects.filter(pk=self.rs.pk).update(is_active=False)
        self.assertIn('PENETAP', baris_untuk(self.bangsal)['kurang'])
        self.assertIn(
            'Belum ada unit jenjang 1 yang aktif, sehingga belum ada yang dapat menetapkan.',
            kekurangan_unit(self.bangsal))

    def test_unit_tanpa_jenjang_dan_nonaktif_tidak_berbaris(self):
        UnitKerja.objects.filter(pk=self.yatim.pk).update(is_active=False)
        ids = {b['unit'].pk for b in kesiapan_alur()}
        self.assertEqual(ids, {self.rs.pk, self.bidang.pk, self.irin.pk, self.bangsal.pk})
        self.assertEqual(kekurangan_unit(self.tanpa_jenjang), [])

    def test_siklus_induk_tidak_menggantung(self):
        UnitKerja.objects.filter(pk=self.rs.pk).update(induk_proker=self.bangsal)
        self.assertEqual(baris_untuk(self.bangsal)['validator'], ['t3b2_validator'])

    def test_akun_nonaktif_tidak_dihitung(self):
        User.objects.filter(pk__in=[
            u.pk for u in (self.kepala_rs, self.kepala_irin, self.kepala_bangsal, self.pj,
                           self.validator)]).update(is_active=False)
        baris = baris_untuk(self.bangsal)
        self.assertEqual(baris['kurang'], ['PENYUSUN', 'PENYETUJU', 'PENETAP', 'VALIDATOR'])
        self.assertEqual(len(kekurangan_unit(self.bangsal)), 4)

    def test_penugasan_kedaluwarsa_tidak_dihitung(self):
        self.kepala_bangsal.delete()
        hari_ini = timezone.localdate()
        kemarin, besok = hari_ini - timedelta(days=1), hari_ini + timedelta(days=1)
        for ubah in ({'selesai': kemarin}, {'mulai': besok}, {'aktif': False}):
            PenugasanPMKP.objects.update(aktif=True, mulai=hari_ini, selesai=None)
            PenugasanPMKP.objects.update(**ubah)
            self.assertEqual(baris_untuk(self.bangsal)['kurang'], ['PENYUSUN', 'VALIDATOR'], ubah)

    def test_sama_dengan_bisa_setujui(self):
        User.objects.create_superuser('t3b2_super', 'super@rs.test', 'pass123-rahasia')
        UserProfile.objects.filter(user=self.kepala_irin).update(full_name='Kepala Instalasi Uji')
        UserProfile.objects.filter(user=self.validator).update(full_name='Validator Uji')
        baris = kesiapan_alur()
        self.assertEqual(len(baris), 5)
        for b in baris:
            unit = b['unit']
            for user in User.objects.all():
                profil = UserProfile.objects.filter(user=user).first()
                nama = (profil and profil.full_name) or user.get_full_name() or user.username
                konteks = f'{user.username} @ {unit.code}'
                self.assertEqual(nama in b['penyetuju'], akses.bisa_setujui(user, unit), konteks)
                self.assertEqual(nama in b['penyusun'], akses._penyunting(user, unit), konteks)
                self.assertEqual(nama in b['validator'], akses.bisa_validasi(user, unit), konteks)
                self.assertEqual(nama in b['penetap'], akses.kepala_l1(user), konteks)

    def test_jumlah_kueri_tetap(self):
        def hitung():
            with CaptureQueriesContext(connection) as tangkap:
                baris = kesiapan_alur()
            return len(tangkap), len(baris)

        def tugas_tambahan(nama, unit):
            # Peran dari PenugasanPMKP, bukan dari profil kepala: nama profilnya ikut dimuat.
            for peran in ('PJ_PMKP_UNIT', 'VALIDATOR_DATA'):
                tugaskan(make_user(f'{nama}_{peran[:2].lower()}', 'STAF_NAKES'), unit, peran)

        tugas_tambahan('t3b2_a', self.irin)
        tugas_tambahan('t3b2_b', self.bangsal)
        kueri_5, jumlah_5 = hitung()
        for i in range(45):
            unit = make_unit(f'T3B2-X{i}', f'Unit Tambahan {i}', jenjang_proker=4,
                             induk_proker=self.irin)
            tugaskan(make_user(f't3b2_x{i}', 'KEPALA_UNIT', unit=unit), unit, 'PJ_PMKP_UNIT')
            tugas_tambahan(f't3b2_y{i}', unit)
        kueri_50, jumlah_50 = hitung()
        self.assertEqual((jumlah_5, jumlah_50), (5, 50))
        self.assertEqual(kueri_5, kueri_50)


class KesiapanLayarTests(KesiapanDasar):
    def test_layar_struktur_menampilkan_kekurangan_hanya_untuk_pengelola(self):
        url = reverse('akreditasi:proker_struktur')
        self.client.force_login(self.admin)
        resp = self.client.get(url)
        self.assertContains(resp, 'Kesiapan alur persetujuan')
        self.assertContains(resp, 'data-kurang="PENYETUJU"')
        baris = {b['unit'].pk: b for b in resp.context['kesiapan']}
        self.assertEqual(baris[self.bangsal.pk]['kurang'], [])

        self.client.force_login(self.kepala_bangsal)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Kesiapan alur persetujuan')
        self.assertNotIn('kesiapan', resp.context)

    def test_layar_program_menyebut_jabatan_kosong(self):
        program = buat_program(self.bangsal, timezone.localdate().year, self.admin)
        url = reverse('akreditasi:proker_program_layar', args=[program.pk])
        UnitKerja.objects.filter(pk=self.irin.pk).update(name='Rawat <Inap>')
        self.client.force_login(self.kepala_bangsal)
        self.assertNotContains(self.client.get(url), 'untuk menyetujui')

        self.kepala_irin.delete()
        resp = self.client.get(url)
        self.assertContains(
            resp, 'Belum ada kepala unit aktif di Rawat &lt;Inap&gt; (T3B2-IRIN) untuk menyetujui.')
        # Pemberitahuan saja: tombol ajukan tetap ada.
        self.assertContains(resp, 'value="AJUKAN"')
