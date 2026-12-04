"""Tes rekap, ekspor CSV, sinkron INM-08, dan tautan risiko audit CP."""
import csv
import io
from decimal import Decimal

from django.apps import apps
from django.test import TestCase
from django.urls import reverse

from akreditasi.tests_cp_audit_helpers import (
    buat_inm08, buat_jalur, buat_sampel, buat_sub_kriteria, buat_user, jawab,
)


class RekapAuditCPTests(TestCase):
    """Sembilan tes untuk rekap, sinkron INM-08, ekspor CSV, dan tautan risiko."""

    def setUp(self):
        self.manajer = buat_user('m', role='ADMIN_RS')
        self.asesor = buat_user('a', role='ASESOR')
        self.jalur = buat_jalur()
        buat_sub_kriteria()
        self.url_rekap = reverse('akreditasi:cp_audit_rekap')
        self.url_sinkron = reverse('akreditasi:cp_audit_sinkron')
        self.url_csv = reverse('akreditasi:cp_audit_csv')

    def _rekap(self, **params):
        self.client.force_login(self.asesor)
        return self.client.get(self.url_rekap, params)

    def _csv(self, **params):
        self.client.force_login(self.asesor)
        return self.client.get(self.url_csv, params)

    def _sampel(self, kode='CPA-UJI-1', status='FINAL', **extra):
        sampel = buat_sampel(
            self.jalur, self.asesor, kode=kode, status=status, **extra)
        jawab(sampel, sampel.auditor)
        return sampel

    def test_rekap_menampilkan_target_inm08_dari_database(self):
        buat_inm08(target=Decimal('85'))
        resp = self._rekap(tahun=2026, bulan=3)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['target_inm08'], Decimal('85'))
        self.assertContains(resp, '85')

    def test_rekap_kosong_tidak_error(self):
        resp = self._rekap(tahun=2026, bulan=1)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'belum ada data')

    def test_rekap_menampilkan_garis_80_dan_100_persen(self):
        resp = self._rekap(tahun=2026, bulan=1)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '80%')
        self.assertContains(resp, '100%')

    def test_sinkron_hanya_manajer(self):
        CatatanIndikator = apps.get_model('akreditasi', 'CatatanIndikator')
        buat_inm08()
        self._sampel()
        self.client.force_login(self.asesor)
        resp = self.client.post(self.url_sinkron, {'tahun': 2026, 'bulan': 3})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(CatatanIndikator.objects.count(), 0)
        self.client.force_login(self.manajer)
        resp = self.client.post(self.url_sinkron, {'tahun': 2026, 'bulan': 3})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(CatatanIndikator.objects.count(), 1)

    def test_sinkron_bulan_kosong_menampilkan_pesan_tanpa_baris(self):
        CatatanIndikator = apps.get_model('akreditasi', 'CatatanIndikator')
        buat_inm08()
        self.client.force_login(self.manajer)
        resp = self.client.post(
            self.url_sinkron, {'tahun': 2026, 'bulan': 2}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Tidak ada kasus layak pada periode ini')
        self.assertEqual(CatatanIndikator.objects.count(), 0)

    def test_csv_tanpa_no_rm_nama_dpjp(self):
        self._sampel(kode='CPA-CSV-1', no_rm='RM-RAHASIA-77',
                     dpjp='dr. Rahasia', ruang='Ruang Rahasia')
        resp = self._csv(tahun=2026, bulan=3)
        self.assertEqual(resp.status_code, 200)
        isi = resp.content.decode('utf-8')
        self.assertIn('CPA-CSV-1', isi)
        self.assertNotIn('RM-RAHASIA-77', isi)
        self.assertNotIn('dr. Rahasia', isi)
        self.assertNotIn('Ruang Rahasia', isi)

    def test_csv_menetralkan_sel_berawalan_rumus(self):
        self._sampel(kode='=HYPERLINK("x")')
        resp = self._csv(tahun=2026, bulan=3)
        self.assertEqual(resp.status_code, 200)
        isi = resp.content.decode('utf-8')
        self.assertIn("'=HYPERLINK", isi)
        baris = list(csv.reader(io.StringIO(isi.lstrip('\ufeff'))))
        self.assertEqual(baris[1][0], '\'=HYPERLINK("x")')

    def test_csv_hanya_sampel_final(self):
        self._sampel(kode='CPA-FINAL-1')
        self._sampel(kode='CPA-DRAF-1', status='DRAFT')
        resp = self._csv(tahun=2026, bulan=3)
        self.assertEqual(resp.status_code, 200)
        isi = resp.content.decode('utf-8')
        self.assertIn('CPA-FINAL-1', isi)
        self.assertNotIn('CPA-DRAF-1', isi)

    def test_tautan_risiko_mengarah_ke_risiko_input(self):
        tujuan = reverse('akreditasi:risiko_input')
        resp = self._rekap(tahun=2026, bulan=3)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(tujuan, resp.context['link_risiko'])
        self.assertNotIn('indikator=', resp.context['link_risiko'])
        inm08 = buat_inm08()
        resp = self._rekap(tahun=2026, bulan=3)
        self.assertIn('indikator=%d' % inm08.pk, resp.context['link_risiko'])
        self.assertIn('bulan=3', resp.context['link_risiko'])
