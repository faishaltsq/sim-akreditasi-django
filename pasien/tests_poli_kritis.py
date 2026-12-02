from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import OrderPenunjang
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class NotifikasiKritisTests(PoliFixture):
    """Badge nilai kritis: hanya DPJP episode yang melihat dan mengakui."""

    def setUp(self):
        super().setUp()
        self.order = self._buat_order()

    def _buat_order(self, **kwargs):
        data = {
            'kunjungan': self.visit, 'jenis': 'LAB', 'nama_pemeriksaan': 'Kalium',
            'status': 'SELESAI', 'is_critical_value': True,
            'critical_value_catatan': 'Kalium 6,8', 'critical_found_at': timezone.now(),
        }
        data.update(kwargs)
        return OrderPenunjang.objects.create(**data)

    def _login(self, username):
        self.assertTrue(self.client.login(username=username, password='fixture-only'))

    def _muat(self):
        resp = self.client.get(reverse('pasien:notifikasi_kritis'))
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def test_dpjp_melihat_kritis_miliknya(self):
        self._login('dpjp_jantung')
        data = self._muat()
        self.assertEqual(data['count'], 1)
        item = data['items'][0]
        self.assertEqual(item['order_id'], self.order.pk)
        self.assertEqual(item['pemeriksaan'], 'Kalium')
        self.assertEqual(item['catatan'], 'Kalium 6,8')
        self.assertEqual(item['no_rm'], self.patient.no_rm)
        self.assertTrue(item['akui_url'])
        self.assertTrue(item['kunjungan_url'])

    def test_dokter_lain_tidak_melihat(self):
        self._login('dokter_lain')
        self.assertEqual(self._muat()['count'], 0)
        resp = self.client.post(
            reverse('pasien:notifikasi_kritis_akui', args=[self.order.pk]))
        self.assertEqual(resp.status_code, 403)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.critical_ack_at)
        self.assertIsNone(self.order.critical_ack_by)

    def test_setelah_diakui_hilang(self):
        self._login('dpjp_jantung')
        url = reverse('pasien:notifikasi_kritis_akui', args=[self.order.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['ok'])
        self.order.refresh_from_db()
        self.assertEqual(self.order.critical_ack_by, self.dpjp_user)
        self.assertIsNotNone(self.order.critical_ack_at)
        self.assertEqual(self._muat()['count'], 0)
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['ok'])

    def test_order_batal_tidak_muncul(self):
        self.order.status = 'BATAL'
        self.order.save(update_fields=['status'])
        self._login('dpjp_jantung')
        self.assertEqual(self._muat()['count'], 0)

    def test_halaman_dasbor_memuat_badge(self):
        self._login('dpjp_jantung')
        resp = self.client.get(reverse('pasien:rajal_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-kritis-root')
