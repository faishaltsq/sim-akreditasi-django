"""Uji spec v2.2 modul POLI-JANTUNG (Task 1 sampai 7).

Fixture bersama ada di ``PoliV22Fixture``; kelas uji berikutnya mewarisinya.
"""
import os
import subprocess
import sys

from django.conf import settings
from django.test import override_settings
from django.utils import timezone

from akreditasi.layanan_unit import alias_index, resolve_code
from pasien.models import POLIKLINIK_CHOICES, KunjunganPasien
from pasien.services.poli_completeness import poli_completeness

from .tests_poli_workflow import TEST_STORAGES, PoliFixture


class PoliV22Fixture(PoliFixture):
    """Login perawat POLI-JANTUNG sebelum tiap uji."""

    def setUp(self):
        self.client.force_login(self.nurse)


@override_settings(STORAGES=TEST_STORAGES)
class SidebarPoliMenuTests(PoliV22Fixture):
    URL = '/pasien/rajal/'

    def test_sidebar_link_targets_unit_code(self):
        resp = self.client.get(self.URL)
        self.assertContains(resp, 'href="/pasien/rajal/?poli=POLI_JANTUNG"')
        self.assertContains(resp, '>Poli Spesialis Jantung<')
        self.assertNotContains(resp, '?poli=Jantung"')

    def test_sidebar_link_lists_same_rows_as_pill(self):
        visit = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-V22-ANAK', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit, poliklinik='POLI_ANAK',
        )
        self._assign_dpjp(visit, self.dpjp_user)
        resp = self.client.get(self.URL + '?poli=POLI_JANTUNG')
        rows = [k for k in resp.context['pasien_rajal_list'] if k.pk == visit.pk]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            len(resp.context['pasien_rajal_list']),
            resp.context['poli_counts']['POLI_JANTUNG']['count'])
        self.assertGreaterEqual(len(resp.context['pasien_rajal_list']), 1)

    def test_sidebar_active_state_for_every_alias(self):
        for alias in ('POLI_JANTUNG', 'Poli%20Jantung%20%26%20Pembuluh%20Darah'):
            with self.subTest(alias=alias):
                resp = self.client.get(f'{self.URL}?poli={alias}')
                self.assertEqual(resp.context['sidebar_poli_active'], 'POLI-JANTUNG')
                html = resp.content.decode()
                self.assertRegex(
                    html,
                    r'href="/pasien/rajal/\?poli=POLI_JANTUNG" class="nav-link active" '
                    r'aria-current="page">Poli Spesialis Jantung<')

    def test_other_poli_links_use_codes(self):
        codes = ['POLI_PARU', 'POLI_PENYAKIT_DALAM', 'POLI_BEDAH', 'POLI_ANAK',
                 'POLI_OBGYN', 'POLI_MATA', 'POLI_SARAF']
        valid = {c for c, _ in POLIKLINIK_CHOICES}
        index = alias_index()
        resp = self.client.get(self.URL)
        for code in codes:
            with self.subTest(code=code):
                self.assertIn(code, valid)
                self.assertIsNotNone(resolve_code(code, None, index))
                self.assertContains(resp, f'href="/pasien/rajal/?poli={code}"')


@override_settings(STORAGES=TEST_STORAGES)
class LegacyActionReplacementTests(PoliV22Fixture):
    """Task 2: modul 10 langkah menggantikan modal lama di antrean jantung."""

    URL = '/pasien/rajal/'
    LEGACY_MODALS = ('modalSoap', 'modalOrderR', 'modalPulangR')

    @classmethod
    def setUpClass(cls):
        # CI atau shell dapat menyetel flag; uji default tidak boleh bergantung padanya.
        cls._saved_flag_env = os.environ.pop('POLI_JANTUNG_WORKFLOW_ENABLED', None)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        if cls._saved_flag_env is not None:
            os.environ['POLI_JANTUNG_WORKFLOW_ENABLED'] = cls._saved_flag_env

    def test_flag_defaults_on(self):
        env = os.environ.copy()
        env.pop('POLI_JANTUNG_WORKFLOW_ENABLED', None)
        hasil = subprocess.run(
            [sys.executable, '-c',
             'import config.settings as s; print(s.POLI_JANTUNG_WORKFLOW_ENABLED)'],
            cwd=str(settings.BASE_DIR), env=env, capture_output=True, text=True,
        )
        self.assertEqual(hasil.returncode, 0, hasil.stderr)
        self.assertEqual(hasil.stdout.strip(), 'True')

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
    def test_poli_row_has_no_legacy_modals(self):
        resp = self.client.get(self.URL)
        pk = self.visit.pk
        self.assertTrue(
            [k for k in resp.context['pasien_rajal_list'] if k.pk == pk][0].poli_deep_link)
        for prefix in self.LEGACY_MODALS:
            self.assertNotContains(resp, f'{prefix}{pk}')
        self.assertNotContains(resp, 'jalur lama')
        self.assertNotContains(resp, 'modal lama')
        soap_step = poli_completeness(None).soap_step
        base = f'/pasien/kunjungan/{pk}/asesmen-poli/'
        for step in (1, soap_step, 7, 10):
            self.assertContains(resp, f'href="{base}?step={step}"')

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
    def test_non_jantung_row_keeps_legacy_modals(self):
        paru = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-V22-PARU', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.other_unit, poliklinik='POLI_PARU',
        )
        self.client.force_login(self.admin)
        resp = self.client.get(self.URL)
        self.assertContains(resp, f'modalSoap{paru.pk}')
        self.assertFalse(
            [k for k in resp.context['pasien_rajal_list'] if k.pk == paru.pk][0].poli_deep_link)

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=False)
    def test_flag_off_restores_legacy(self):
        resp = self.client.get(self.URL)
        self.assertContains(resp, f'modalSoap{self.visit.pk}')
        self.assertNotContains(resp, 'asesmen-poli/')
