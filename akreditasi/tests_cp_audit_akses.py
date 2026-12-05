"""Tes pembatasan akses baca audit kepatuhan clinical pathway.

Daftar, lembar, rekap, dan ekspor CSV memuat no. RM, DPJP, dan penilaian per
kasus. Hanya manajer dan asesor yang boleh membaca semuanya. Staf lain hanya
melihat sampel yang ditugaskan kepadanya sebagai auditor.
"""
from django.test import TestCase
from django.urls import reverse

from akreditasi.tests_cp_audit_helpers import (
    buat_jalur, buat_sampel, buat_sub_kriteria, buat_user,
)


class CpAuditAksesBacaTest(TestCase):

    def setUp(self):
        buat_sub_kriteria()
        self.jalur = buat_jalur(kode='CP-AKSES')
        self.manajer = buat_user('manajer-akses', role='ADMIN_RS')
        self.asesor = buat_user('asesor-akses', role='ASESOR')
        self.staf = buat_user('staf-akses', role='STAF_NAKES')
        self.tanpa_profil = buat_user('tanpa-profil-akses')
        self.sampel = buat_sampel(
            self.jalur, self.manajer, kode='CPA-AKSES-1', no_rm='RM-RAHASIA-1',
            dpjp='dr. Rahasia')
        self.url = {
            'daftar': reverse('akreditasi:cp_audit_daftar'),
            'rekap': reverse('akreditasi:cp_audit_rekap'),
            'csv': reverse('akreditasi:cp_audit_csv'),
            'lembar': reverse('akreditasi:cp_audit_lembar', args=[self.sampel.pk]),
        }

    def test_staf_tanpa_penugasan_ditolak_di_semua_halaman_baca(self):
        for user in (self.staf, self.tanpa_profil):
            self.client.force_login(user)
            for nama, url in self.url.items():
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 403, '%s %s' % (user.username, nama))
                self.assertNotContains(resp, 'RM-RAHASIA-1', status_code=403)
                self.assertNotContains(resp, 'dr. Rahasia', status_code=403)

    def test_manajer_dan_asesor_bisa_baca_semua(self):
        for user in (self.manajer, self.asesor):
            self.client.force_login(user)
            for nama, url in self.url.items():
                self.assertEqual(
                    self.client.get(url).status_code, 200, '%s %s' % (user.username, nama))

    def test_auditor_kedua_staf_hanya_melihat_sampel_miliknya(self):
        milik = buat_sampel(
            self.jalur, self.manajer, kode='CPA-AKSES-MILIK', auditor_kedua=self.staf)
        self.client.force_login(self.staf)
        resp = self.client.get(self.url['daftar'])
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'CPA-AKSES-MILIK')
        self.assertNotContains(resp, 'CPA-AKSES-1')
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_lembar', args=[milik.pk])).status_code, 200)
        self.assertEqual(self.client.get(self.url['lembar']).status_code, 403)
        self.assertEqual(self.client.get(self.url['rekap']).status_code, 403)
        self.assertEqual(self.client.get(self.url['csv']).status_code, 403)

    def test_tautan_menu_hanya_untuk_yang_berhak(self):
        halaman = reverse('akreditasi:indikator_dashboard')
        tautan = reverse('akreditasi:cp_audit_daftar')
        for user, harus_ada in ((self.manajer, True), (self.asesor, True), (self.staf, False)):
            self.client.force_login(user)
            resp = self.client.get(halaman)
            self.assertEqual(resp.status_code, 200, user.username)
            self.assertEqual(tautan in resp.content.decode(), harus_ada, user.username)
