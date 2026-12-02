"""K2: hasil penunjang, bukti unggah, dan deteksi nilai kritis otomatis."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import LampiranAsesmen
from pasien.services.igd_assessment_workflow import WorkflowValidation
from pasien.services.nilai_kritis import deteksi_nilai_kritis
from pasien.services.penunjang_results import record_result
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.tests_penunjang_f4 import PenunjangF4Fixture


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
class NilaiKritisTest(PenunjangF4Fixture):
    """Ambang kritis, jejak read-back, dan bukti unggah hasil penunjang."""

    def critical_payload(self, **kwargs):
        base = {
            'status': 'SELESAI',
            'hasil_pemeriksaan': 'K 6.8 mmol/L',
            'interpretasi': 'Hiperkalemia berat',
            'is_critical_value': True,
            'critical_value_catatan': 'Kalium kritis',
            'critical_found_at': timezone.now(),
            'critical_reported_at': timezone.now(),
            'critical_reported_to': 'dr. Cynthia Maharani, Sp.JP',
            'critical_readback_at': timezone.now(),
            'critical_readback_by': self.doctor.pk,
        }
        base.update(kwargs)
        return base

    def test_kalium_2_7_koma_kritis(self):
        pesan = deteksi_nilai_kritis('KALIUM', '2,7')
        self.assertIsNotNone(pesan)
        self.assertIn('Kalium', pesan)

    def test_kalium_2_8_tidak(self):
        self.assertIsNone(deteksi_nilai_kritis('kalium', '2,8'))

    def test_inr_4_6_kritis(self):
        self.assertIn('INR', deteksi_nilai_kritis('INR', '4,6'))
        self.assertIsNone(deteksi_nilai_kritis('INR', '4,5'))

    def test_teks_tak_terbaca_ditolak(self):
        with self.assertRaises(ValueError):
            deteksi_nilai_kritis('KALIUM', 'abc')
        order = self.make_order()
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, {
                'status': 'SELESAI',
                'hasil_pemeriksaan': 'K tidak terbaca',
                'interpretasi': 'Perlu pengulangan',
                'parameter_list': [{'parameter': 'KALIUM', 'nilai': 'abc', 'satuan': ''}],
            })
        self.assertIn('parameter_list', ctx.exception.errors)
        order.refresh_from_db()
        self.assertFalse(order.is_critical_value)

    def test_kritis_tanpa_readback_ditolak(self):
        order = self.make_order()
        payload = self.critical_payload()
        payload.pop('critical_readback_at')
        payload.pop('critical_readback_by')
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, payload)
        self.assertIn('critical_readback_by', ctx.exception.errors)
        order.refresh_from_db()
        self.assertFalse(order.is_critical_value)

        payload['readback_confirmed'] = True
        record_result(order.pk, self.analyst, payload)
        order.refresh_from_db()
        self.assertTrue(order.is_critical_value)
        self.assertEqual(order.critical_readback_by, self.analyst)
        self.assertIsNotNone(order.critical_readback_at)

    def test_kalium_kritis_otomatis_menandai_order(self):
        order = self.make_order()
        payload = self.critical_payload(
            is_critical_value=False,
            critical_value_catatan='',
            parameter_list=[{'parameter': 'KALIUM', 'nilai': '6,8', 'satuan': 'mmol/L'}],
        )
        record_result(order.pk, self.analyst, payload)
        order.refresh_from_db()
        self.assertTrue(order.is_critical_value)
        self.assertEqual(order.parameter_list[0]['parameter'], 'KALIUM')
        self.assertIn('Kalium', order.critical_value_catatan)

    @override_settings(STORAGES=TEST_STORAGES)
    def test_unggahan_tertaut_ke_order(self):
        order = self.make_order()
        self.client.force_login(self.analyst)
        berkas = SimpleUploadedFile('hasil.pdf', b'%PDF-1.4 isi uji', content_type='application/pdf')
        tanggapan = self.client.post(reverse('pasien:ancillary_attachment', args=[order.pk]), {'file': berkas})
        self.assertEqual(tanggapan.status_code, 302)
        lampiran = LampiranAsesmen.objects.filter(order=order)
        self.assertEqual(lampiran.count(), 1)
        self.assertEqual(lampiran.get().jenis, 'PENUNJANG')

        self.client.force_login(self.doctor)
        berkas = SimpleUploadedFile('hasil.pdf', b'%PDF-1.4 isi uji', content_type='application/pdf')
        tanggapan = self.client.post(reverse('pasien:ancillary_attachment', args=[order.pk]), {'file': berkas})
        self.assertIn(tanggapan.status_code, (403, 404))
        self.assertEqual(LampiranAsesmen.objects.filter(order=order).count(), 1)

    def test_formulir_hasil_kritis_lewat_http_mengisi_readback(self):
        order = self.make_order()
        self.client.force_login(self.analyst)
        tanggapan = self.client.post(reverse('pasien:ancillary_result', args=[order.pk]), {
            'status': 'SELESAI',
            'hasil_pemeriksaan': 'Kalium 6,8',
            'interpretasi': 'Hiperkalemia',
            'param_kalium': '6,8',
            'critical_found_at': '2026-12-01T10:00',
            'critical_reported_at': '2026-12-01T10:10',
            'critical_reported_to': 'dr. Cynthia Maharani, Sp.JP',
            'readback_confirmed': '1',
        })
        self.assertEqual(tanggapan.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'SELESAI')
        self.assertTrue(order.is_critical_value)
        self.assertEqual(order.critical_readback_by, self.analyst)
        self.assertEqual(order.parameter_list[0]['nilai'], '6,8')

    def test_formulir_hasil_kritis_tanpa_readback_menampilkan_pesan(self):
        order = self.make_order()
        self.client.force_login(self.analyst)
        tanggapan = self.client.post(reverse('pasien:ancillary_result', args=[order.pk]), {
            'status': 'SELESAI',
            'hasil_pemeriksaan': 'Kalium 6,8',
            'interpretasi': 'Hiperkalemia',
            'param_kalium': '6,8',
            'critical_found_at': '2026-12-01T10:00',
            'critical_reported_at': '2026-12-01T10:10',
            'critical_reported_to': 'dr. Cynthia Maharani, Sp.JP',
        }, follow=True)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')
        pesan = ' '.join(str(m) for m in tanggapan.context['messages']).lower()
        self.assertIn('read-back', pesan)
