"""Task 3 (K-320): kirim pemberitahuan brosur edukasi Poli Bedah lewat WhatsApp."""
from unittest import mock

from django.test import override_settings
from django.urls import reverse

from pasien.tests_bedah_step9 import Langkah9Bedah
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES, POLI_BEDAH_WORKFLOW_ENABLED=True)
class BrosurWaTest(Langkah9Bedah):
    def _url(self):
        return reverse('pasien:poli_brosur_kirim_wa', args=[self.visit_b.pk])

    def test_kirim_wa_requires_fill_permission_on_step9(self):
        self.simpan9(self.edukasi_lengkap())
        self.client.force_login(self.admin)
        with mock.patch('pasien.services.whatsapp.kirim_pesan_wa') as kirim:
            res = self.client.post(self._url(), {'request_id': 'req-1'})
        self.assertEqual(res.status_code, 403)
        kirim.assert_not_called()

    def test_kirim_wa_rejects_patient_without_phone_number(self):
        self.visit_b.pasien.no_hp = ''
        self.visit_b.pasien.save(update_fields=['no_hp'])
        self.simpan9(self.edukasi_lengkap())
        self.client.force_login(self.dpjp_b)
        with mock.patch('pasien.services.whatsapp.kirim_pesan_wa') as kirim:
            res = self.client.post(self._url(), {'request_id': 'req-2'}, follow=True)
        self.assertEqual(res.status_code, 200)
        kirim.assert_not_called()
        self.assertContains(res, 'Nomor WhatsApp pasien belum tercatat')

    def test_kirim_wa_message_omits_diagnosis_and_uses_idempotency_key(self):
        self.visit_b.pasien.no_hp = '081234567890'
        self.visit_b.pasien.save(update_fields=['no_hp'])
        self.visit_b.diagnosa_masuk = 'Rahasia Diagnosa Kanker'
        self.visit_b.save(update_fields=['diagnosa_masuk'])
        self.simpan9(self.edukasi_lengkap())
        self.client.force_login(self.dpjp_b)
        with mock.patch('pasien.services.whatsapp.kirim_pesan_wa',
                        return_value={'success': True, 'mode': 'simulated', 'log_id': 1, 'percobaan': 1}) as kirim:
            res = self.client.post(self._url(), {'request_id': 'req-3'})
        self.assertEqual(res.status_code, 302)
        kirim.assert_called_once()
        args, kwargs = kirim.call_args
        self.assertEqual(args[0], '081234567890')
        self.assertNotIn('Rahasia Diagnosa Kanker', args[1])
        self.assertIn('brosur', args[1].lower())
        self.assertEqual(kwargs['idempotency_key'], f'brosur-bedah-{self.visit_b.pk}-req-3')

    def test_kirim_wa_reports_simulated_and_throttled_modes_clearly(self):
        self.visit_b.pasien.no_hp = '081234567890'
        self.visit_b.pasien.save(update_fields=['no_hp'])
        self.simpan9(self.edukasi_lengkap())
        self.client.force_login(self.dpjp_b)
        for mode, harap in (
            ('simulated', 'simulasi'),
            ('throttled', 'dibatasi'),
            ('duplicate', 'sudah dikirim'),
        ):
            with self.subTest(mode), mock.patch(
                'pasien.services.whatsapp.kirim_pesan_wa',
                return_value={'success': mode == 'simulated', 'mode': mode, 'log_id': None, 'percobaan': 1},
            ):
                res = self.client.post(self._url(), {'request_id': f'req-{mode}'}, follow=True)
                self.assertEqual(res.status_code, 200)
                self.assertContains(res, harap)
