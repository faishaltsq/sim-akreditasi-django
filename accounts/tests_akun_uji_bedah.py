"""Akun uji DPJP Bedah (``siapkan_akun_uji_bedah``): sandi hanya dari env, hak sama dengan DPJP Bedah."""
import os
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.urls import reverse

from accounts.models import UserProfile
from pasien.ibs_models import ConsentOperasi
from pasien.models import IgdAssessmentWorkflow
from pasien.services import poli_rbac
from pasien.services.asesmen_pra_bedah import simpan_asesmen, tandatangani
from pasien.services.ibs import (
    butir_daftar_periksa, buat_jadwal, catat_consent, catat_site_marking,
    finalkan_daftar_periksa, simpan_daftar_periksa,
)
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_bedah_rbac import BedahRbacBase, SEMUA
from pasien.tests_ibs_form import CONSENT
from pasien.tests_ibs_models import data_jadwal
from pasien.tests_poli_workflow import TEST_STORAGES

USERNAME = 'uji.dpjp.bedah'
SANDI = 'Kuda-Biru-Tujuh-42!'
BEDAH = 'RAJAL_BEDAH'


def siapkan(sandi=SANDI):
    env = {'AKUN_UJI_PASSWORD': sandi} if sandi is not None else {}
    out = StringIO()
    with mock.patch.dict(os.environ, env, clear=False):
        if sandi is None:
            os.environ.pop('AKUN_UJI_PASSWORD', None)
        call_command('siapkan_akun_uji_bedah', stdout=out, stderr=out)
    return out.getvalue()


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class AkunUjiBedahTest(BedahRbacBase):
    def test_tanpa_sandi_ditolak_dan_tidak_membuat_akun(self):
        with self.assertRaises(CommandError):
            siapkan(None)
        self.assertFalse(User.objects.filter(username=USERNAME).exists())

    def test_sandi_kosong_atau_pendek_ditolak(self):
        for sandi in ('', 'Pendek-1!', 'a' * 11):
            with self.subTest(sandi=sandi), self.assertRaises(CommandError):
                siapkan(sandi)
        self.assertFalse(User.objects.filter(username=USERNAME).exists())

    def test_sandi_lemah_ditolak_validator(self):
        for sandi in ('password1234', '123456789012', 'ujidpjpbedah1'):
            with self.subTest(sandi=sandi), self.assertRaises(CommandError):
                siapkan(sandi)
        self.assertFalse(User.objects.filter(username=USERNAME).exists())

    def test_sandi_tidak_dicetak(self):
        self.assertNotIn(SANDI, siapkan())

    def test_akun_dibuat_dengan_profil_dan_unit_yang_benar(self):
        siapkan()
        user = User.objects.get(username=USERNAME)
        self.assertTrue(user.check_password(SANDI))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        profil = user.profile
        self.assertEqual(profil.role, 'STAF_NAKES')
        self.assertEqual(profil.profesi, 'DOKTER_SPESIALIS')
        self.assertEqual(profil.unit_kerja, self.unit_b)
        self.assertTrue(profil.is_active_member)
        self.assertEqual(profil.custom_permissions, {})

    def test_diulang_memperbarui_bukan_menggandakan_dan_memulihkan_profil(self):
        siapkan()
        user = User.objects.get(username=USERNAME)
        user.is_staff = True
        user.is_active = False
        user.set_password('sandi-lama-xyz')
        user.save()
        profil = user.profile
        profil.role = 'ADMIN_RS'
        profil.profesi = ''
        profil.unit_kerja = self.unit
        profil.custom_permissions = {'can_edit_pdca': True}
        profil.save()
        siapkan('Sandi-Baru-Lima-77#')
        self.assertEqual(User.objects.filter(username=USERNAME).count(), 1)
        self.assertEqual(UserProfile.objects.filter(user__username=USERNAME).count(), 1)
        user.refresh_from_db()
        self.assertTrue(user.check_password('Sandi-Baru-Lima-77#'))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        profil.refresh_from_db()
        self.assertEqual((profil.role, profil.profesi, profil.unit_kerja),
                         ('STAF_NAKES', 'DOKTER_SPESIALIS', self.unit_b))
        self.assertEqual(profil.custom_permissions, {})

    def test_unit_poli_bedah_tidak_ada_ditolak(self):
        self.unit_b.code = 'POLI-BEDAH-X'
        self.unit_b.save()
        with self.assertRaises(CommandError):
            siapkan()

    # --- hak yang sama dengan DPJP Bedah ---------------------------------------------------

    def kunjungan_uji(self, nomor='QA-UJI-1'):
        siapkan()
        self.uji = User.objects.get(username=USERNAME)
        visit = self.visit_bedah(nomor, dpjp=False)
        # Penugasan dilakukan administrasi unit (bukan akun uji sendiri): lihat PenugasanDpjpEpisode.clean().
        self._assign_dpjp(visit, self.uji)
        return visit

    def test_tanpa_penugasan_akun_hanya_dokter_non_dpjp(self):
        siapkan()
        uji = User.objects.get(username=USERNAME)
        self.assertEqual(poli_rbac.resolve_role(uji, self.visit_b), poli_rbac.DOKTER_NON_DPJP)

    def test_setelah_penugasan_peran_dpjp_dan_langkah_1_sampai_10_tidak_403(self):
        visit = self.kunjungan_uji()
        self.assertEqual(poli_rbac.resolve_role(self.uji, visit), poli_rbac.DPJP)
        for langkah in SEMUA:
            status = self.post_langkah(self.uji, langkah, visit).status_code
            self.assertNotEqual(status, 403, f'langkah {langkah}')
        self.assertEqual(poli_rbac.require_dpjp(self.uji, visit).doctor, self.uji)

    def test_membaca_semua_langkah(self):
        visit = self.kunjungan_uji()
        self.masuk(self.uji)
        for langkah in SEMUA:
            res = self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': langkah})
            self.assertEqual(res.status_code, 200, f'baca langkah {langkah}')

    def test_tidak_bisa_menulis_di_kunjungan_dpjp_lain(self):
        siapkan()
        uji = User.objects.get(username=USERNAME)
        for langkah in SEMUA:
            self.assertEqual(self.post_langkah(uji, langkah).status_code, 403, f'langkah {langkah}')

    def test_tidak_bisa_menulis_di_unit_lain(self):
        siapkan()
        uji = User.objects.get(username=USERNAME)
        lain = self.make_visit('QA-UJI-LAIN', unit=self.other_unit)
        self.assertEqual(self.post_langkah(uji, 1, lain).status_code, 403)

    def test_bukan_superuser_dan_bukan_staf_tidak_masuk_admin(self):
        siapkan()
        self.masuk(User.objects.get(username=USERNAME))
        res = self.client.get('/admin/')
        self.assertNotEqual(res.status_code, 200)

    def test_alur_penuh_asesmen_jadwal_consent_dan_finalisasi_daftar_periksa(self):
        visit = self.kunjungan_uji('QA-UJI-ALUR')
        wf = lambda: (IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first() or mock.Mock(version=0)).version
        save_step(visit.pk, self.uji, 8, {
            'diagnosa_utama': 'Hernia inguinalis', 'lateralitas_diagnosis': 'KANAN',
            'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA',
            'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF', 'indikasi_klasifikasi': 'Indikasi uji.'},
            wf(), service_line=BEDAH)
        jadwal = buat_jadwal(visit, self.uji, data_jadwal())
        consent = catat_consent(jadwal, self.uji, 'BEDAH', CONSENT)
        self.assertIsInstance(consent, ConsentOperasi)
        catat_site_marking(jadwal, self.uji, '')
        asesmen = simpan_asesmen(jadwal, self.uji, {'kesimpulan': 'LAIK'})
        tandatangani(asesmen, self.uji, 'DPJP')
        simpan_daftar_periksa(jadwal, self.uji, {b['kode']: True for b in butir_daftar_periksa(jadwal)
                                                  if not b['otomatis']})
        finalkan_daftar_periksa(jadwal, self.uji)
        jadwal.refresh_from_db()
        self.assertEqual(jadwal.daftar_periksa_final_oleh, self.uji)

    def test_finalisasi_asesmen_oleh_dpjp_uji(self):
        visit = self.kunjungan_uji('QA-UJI-FINAL')
        with self.assertRaises(PermissionDenied):
            poli_rbac.require_dpjp(self.nurse_b, visit)
        self.assertEqual(poli_rbac.require_dpjp(self.uji, visit).doctor, self.uji)
