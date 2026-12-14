from datetime import timedelta

from django.contrib.auth.models import AnonymousUser, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from akreditasi import proker_akses as akses
from akreditasi.models import UnitKerja
from akreditasi.proker_models import PenugasanPMKP
from akreditasi.tests_utils import make_unit, make_user


class ProkerAksesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Data seed historis bisa sudah berjenjang; kosongkan agar pohon uji deterministik.
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None)
        cls.rs = make_unit('T03-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T03-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.inst = make_unit('T03-INST', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.bangsal_a = make_unit('T03-BA', 'Bangsal A', jenjang_proker=4, induk_proker=cls.inst)
        cls.bangsal_b = make_unit('T03-BB', 'Bangsal B', jenjang_proker=4, induk_proker=cls.inst)
        cls.irj = make_unit('T03-IRJ', 'Instalasi Lain', jenjang_proker=3, induk_proker=cls.bidang)
        cls.lepas = make_unit('T03-LEPAS', 'Unit Lepas', jenjang_proker=3, induk_proker=None)

        cls.kepala_rs = make_user('t03_kepala_rs', 'KEPALA_UNIT', unit=cls.rs)
        cls.kepala_bidang = make_user('t03_kepala_bid', 'KEPALA_UNIT', unit=cls.bidang)
        cls.kepala_inst = make_user('t03_kepala_inst', 'KEPALA_UNIT', unit=cls.inst)
        cls.kepala_a = make_user('t03_kepala_a', 'KEPALA_UNIT', unit=cls.bangsal_a)
        cls.staf_a = make_user('t03_staf_a', 'STAF_NAKES', unit=cls.bangsal_a)
        cls.admin = make_user('t03_admin', 'ADMIN_RS')
        cls.super_admin = make_user('t03_super', 'SUPER_ADMIN')
        cls.asesor = make_user('t03_asesor', 'ASESOR')
        cls.superuser = User.objects.create_superuser('t03_root', 't03@rs.test', 'x')
        cls.tanpa_profil = User.objects.create_user('t03_noprofile', password='x')
        cls.tanpa_unit = make_user('t03_nounit', 'STAF_NAKES')

    def tugaskan(self, user, unit, peran, **kw):
        return PenugasanPMKP.objects.create(user=user, unit=unit, peran=peran, **kw)

    # lingkup baca
    def test_lingkup_kepala_bangsal_hanya_unit_sendiri_dan_turunan(self):
        self.assertEqual(akses.unit_lingkup_baca(self.kepala_a), {self.bangsal_a.pk})
        self.assertEqual(
            akses.unit_lingkup_baca(self.kepala_inst),
            {self.inst.pk, self.bangsal_a.pk, self.bangsal_b.pk},
        )

    def test_lingkup_l1_dan_admin_semua(self):
        for user in (self.kepala_rs, self.admin, self.super_admin, self.superuser, self.asesor):
            self.assertIsNone(akses.unit_lingkup_baca(user), user.username)

    def test_lingkup_tanpa_profil_atau_unit_kosong(self):
        self.assertEqual(akses.unit_lingkup_baca(self.tanpa_profil), set())
        self.assertEqual(akses.unit_lingkup_baca(self.tanpa_unit), set())
        self.assertEqual(akses.unit_lingkup_baca(AnonymousUser()), set())

    def test_pengguna_bangsal_a_tidak_baca_bangsal_b(self):
        self.assertTrue(akses.bisa_baca(self.kepala_a, self.bangsal_a))
        self.assertIs(akses.bisa_baca(self.kepala_a, self.bangsal_b), False)
        self.assertTrue(akses.bisa_baca(self.admin, self.bangsal_b))
        with self.assertRaises(PermissionDenied):
            akses.wajib(akses.bisa_baca(self.kepala_a, self.bangsal_b))
        akses.wajib(True)

    def test_penugasan_aktif_di_unit_lain_memperluas_lingkup_baca(self):
        kmkp = make_unit('T03-KMKP', 'Komite Mutu Uji', jenjang_proker=3, induk_proker=self.bidang)
        user = make_user('t03_kmkp', 'STAF_NAKES', unit=kmkp)
        self.assertFalse(akses.bisa_baca(user, self.inst))
        self.tugaskan(user, self.inst, 'VALIDATOR_DATA')
        self.assertTrue(akses.bisa_baca(user, self.inst))
        self.assertTrue(akses.bisa_baca(user, self.bangsal_a))
        self.assertTrue(akses.bisa_baca(user, kmkp))
        self.assertIs(akses.bisa_baca(user, self.irj), False)

    def test_penugasan_kedaluwarsa_atau_belum_mulai_tidak_memperluas_lingkup(self):
        kmkp = make_unit('T03-KMKP2', 'Komite Mutu Uji 2', jenjang_proker=3, induk_proker=self.bidang)
        hari_ini = timezone.localdate()
        lewat = make_user('t03_lewat', 'STAF_NAKES', unit=kmkp)
        self.tugaskan(lewat, self.inst, 'VALIDATOR_DATA', selesai=hari_ini - timedelta(days=1))
        depan = make_user('t03_depan', 'STAF_NAKES', unit=kmkp)
        self.tugaskan(depan, self.inst, 'PENGUMPUL_DATA', mulai=hari_ini + timedelta(days=1))
        self.assertIs(akses.bisa_baca(lewat, self.inst), False)
        self.assertIs(akses.bisa_baca(depan, self.inst), False)

    # sunting dan catat
    def test_sunting_hanya_status_draf_atau_dikembalikan(self):
        for status in ('DRAF', 'DIKEMBALIKAN'):
            self.assertTrue(akses.bisa_sunting(self.kepala_a, self.bangsal_a, status))
        for status in ('DIAJUKAN', 'DITETAPKAN'):
            self.assertFalse(akses.bisa_sunting(self.kepala_a, self.bangsal_a, status))

    def test_sunting_kepala_hanya_unit_sendiri(self):
        self.assertFalse(akses.bisa_sunting(self.kepala_a, self.bangsal_b, 'DRAF'))
        self.assertFalse(akses.bisa_sunting(self.kepala_inst, self.bangsal_a, 'DRAF'))
        self.assertFalse(akses.bisa_sunting(self.staf_a, self.bangsal_a, 'DRAF'))

    def test_pj_pmkp_aktif_boleh_sunting_selesai_tidak(self):
        pj = make_user('t03_pj', 'STAF_NAKES', unit=self.bangsal_a)
        tugas = self.tugaskan(pj, self.bangsal_a, 'PJ_PMKP_UNIT')
        self.assertTrue(akses.bisa_sunting(pj, self.bangsal_a, 'DRAF'))
        self.assertFalse(akses.bisa_sunting(pj, self.bangsal_b, 'DRAF'))
        tugas.selesai = timezone.localdate() - timedelta(days=1)
        tugas.save()
        self.assertFalse(akses.bisa_sunting(pj, self.bangsal_a, 'DRAF'))
        tugas.selesai = timezone.localdate()
        tugas.save()
        self.assertTrue(akses.bisa_sunting(pj, self.bangsal_a, 'DRAF'))
        tugas.aktif = False
        tugas.save()
        self.assertFalse(akses.bisa_sunting(pj, self.bangsal_a, 'DRAF'))

    def test_penugasan_mulai_masa_depan_tidak_aktif(self):
        pj = make_user('t03_pj_depan', 'STAF_NAKES', unit=self.bangsal_a)
        tugas = self.tugaskan(
            pj, self.bangsal_a, 'PJ_PMKP_UNIT', mulai=timezone.localdate() + timedelta(days=1),
        )
        self.assertFalse(akses.bisa_sunting(pj, self.bangsal_a, 'DRAF'))
        tugas.mulai = timezone.localdate()
        tugas.save()
        self.assertTrue(akses.bisa_sunting(pj, self.bangsal_a, 'DRAF'))

    def test_admin_rs_sunting_hanya_unit_jenjang_1(self):
        self.assertTrue(akses.bisa_sunting(self.admin, self.rs, 'DRAF'))
        self.assertFalse(akses.bisa_sunting(self.admin, self.rs, 'DIAJUKAN'))
        self.assertFalse(akses.bisa_sunting(self.admin, self.bangsal_a, 'DRAF'))

    def test_asesor_baca_semua_tapi_tidak_sunting(self):
        self.assertTrue(akses.bisa_baca(self.asesor, self.bangsal_b))
        self.assertFalse(akses.bisa_sunting(self.asesor, self.rs, 'DRAF'))
        self.assertFalse(akses.bisa_sunting(self.super_admin, self.rs, 'DRAF'))
        self.assertFalse(akses.bisa_catat(self.asesor, self.bangsal_a))

    def test_catat_penyunting_atau_pengumpul_aktif(self):
        pengumpul = make_user('t03_kumpul', 'STAF_NAKES', unit=self.bangsal_a)
        self.assertFalse(akses.bisa_catat(pengumpul, self.bangsal_a))
        self.tugaskan(pengumpul, self.bangsal_a, 'PENGUMPUL_DATA')
        self.assertTrue(akses.bisa_catat(pengumpul, self.bangsal_a))
        self.assertFalse(akses.bisa_catat(pengumpul, self.bangsal_b))
        self.assertTrue(akses.bisa_catat(self.kepala_a, self.bangsal_a))

    # validasi
    def test_validator_bukan_pengumpul_scope_leluhur(self):
        validator = make_user('t03_valid', 'STAF_NAKES', unit=self.bangsal_a)
        self.assertFalse(akses.bisa_validasi(validator, self.bangsal_a))
        self.tugaskan(validator, self.bidang, 'VALIDATOR_DATA')
        self.assertTrue(akses.bisa_validasi(validator, self.bangsal_a))
        self.assertTrue(akses.bisa_validasi(validator, self.irj))
        self.assertFalse(akses.bisa_validasi(validator, self.rs))
        self.assertFalse(akses.bisa_catat(validator, self.bangsal_a))

    # setujui
    def test_super_admin_tidak_bisa_setujui(self):
        for unit in (self.rs, self.bidang, self.bangsal_a):
            self.assertFalse(akses.bisa_setujui(self.super_admin, unit))

    def test_kepala_l3_bukan_penyetuju_prg_inst_nya_sendiri(self):
        self.assertFalse(akses.bisa_setujui(self.kepala_inst, self.inst))
        self.assertTrue(akses.bisa_setujui(self.kepala_bidang, self.inst))
        self.assertTrue(akses.bisa_setujui(self.kepala_inst, self.bangsal_a))
        self.assertTrue(akses.bisa_setujui(self.kepala_rs, self.rs))
        self.assertFalse(akses.bisa_setujui(self.kepala_bidang, self.rs))

    def test_setujui_unit_tanpa_induk_false_tanpa_galat(self):
        kepala_lepas = make_user('t03_kepala_lepas', 'KEPALA_UNIT', unit=self.lepas)
        self.assertIs(akses.bisa_setujui(kepala_lepas, self.lepas), False)
        self.assertIs(akses.kepala_di(kepala_lepas, None), False)

    def test_kepala_di(self):
        self.assertTrue(akses.kepala_di(self.kepala_a, self.bangsal_a))
        self.assertFalse(akses.kepala_di(self.kepala_a, self.bangsal_b))
        self.assertFalse(akses.kepala_di(self.staf_a, self.bangsal_a))
        self.assertFalse(akses.kepala_di(self.tanpa_profil, self.bangsal_a))

    # kelola struktur
    def test_bisa_kelola_struktur(self):
        self.assertTrue(akses.bisa_kelola_struktur(self.superuser))
        self.assertTrue(akses.bisa_kelola_struktur(self.super_admin))
        self.assertTrue(akses.bisa_kelola_struktur(self.admin))
        self.assertFalse(akses.bisa_kelola_struktur(self.kepala_inst))
        self.assertFalse(akses.bisa_kelola_struktur(self.tanpa_profil))

    # resolver L1
    def test_unit_l1_dan_kepala_l1(self):
        self.assertEqual(akses.unit_l1(), self.rs)
        self.assertTrue(akses.kepala_l1(self.kepala_rs))
        self.assertFalse(akses.kepala_l1(self.kepala_bidang))

    def test_unit_l1_abaikan_nonaktif_dan_none_bila_tiada(self):
        UnitKerja.objects.filter(pk=self.rs.pk).update(is_active=False)
        self.assertIsNone(akses.unit_l1())
        self.assertIs(akses.kepala_l1(self.kepala_rs), False)
