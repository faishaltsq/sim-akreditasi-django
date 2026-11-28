"""Uji spec v2.2 modul POLI-JANTUNG (Task 1 sampai 7).

Fixture bersama ada di ``PoliV22Fixture``; kelas uji berikutnya mewarisinya.
"""
from django.test import override_settings
from django.utils import timezone

from akreditasi.layanan_unit import alias_index, resolve_code
from pasien.models import POLIKLINIK_CHOICES, KunjunganPasien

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
