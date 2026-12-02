"""Task 23: label disposisi spesifikasi dan cabang TINDAKAN_ELEKTIF."""
import json
import uuid
from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import DischargeRecord, IgdAssessmentWorkflow
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.tests_poli_langkah10_f7 import STEP10, KatalogFixture
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import (
    DISPOSISI_RAJAL_CHOICES, DISPOSISI_RAJAL_LABELS, validate_disposisi_rajal,
)


class LabelDisposisiTest(KatalogFixture):
    def test_label_mengikuti_spesifikasi(self):
        self.assertEqual(DISPOSISI_RAJAL_LABELS['PULANG'], 'Pulang dengan Jadwal Kontrol')
        self.assertEqual(DISPOSISI_RAJAL_LABELS['RAWAT_INAP'],
                         'Dirawat Inap (Transfer ke Bangsal / ICCU / HCU)')
        self.assertEqual(DISPOSISI_RAJAL_LABELS['TINDAKAN_ELEKTIF'],
                         'Dijadwalkan Tindakan Elektif (Cath Lab / TTE / Treadmill)')
        self.assertEqual(DISPOSISI_RAJAL_LABELS['RUJUK_KELUAR'],
                         'Dirujuk ke Fasilitas Kesehatan Tingkat Lanjut / RS Jejaring')
        self.assertEqual(DISPOSISI_RAJAL_LABELS['RUJUK_ANTAR_POLI'], 'Rujuk Antar-Poli')
        self.assertEqual(set(DISPOSISI_RAJAL_LABELS), set(DISPOSISI_RAJAL_CHOICES))

    def test_elektif_tanpa_tanggal_ditolak(self):
        galat = validate_disposisi_rajal({'disposisi': 'TINDAKAN_ELEKTIF', 'disposisi_tindakan': 'TTE'})
        self.assertIn('disposisi_tanggal', galat)
        galat = validate_disposisi_rajal({'disposisi': 'TINDAKAN_ELEKTIF', 'disposisi_tanggal': '2099-01-01'})
        self.assertIn('disposisi_tindakan', galat)

    def test_elektif_tanggal_lampau_atau_rusak_ditolak(self):
        kemarin = (timezone.localdate() - timedelta(days=1)).isoformat()
        for nilai in (kemarin, 'besok', '2026-13-40', 12345):
            with self.subTest(nilai=nilai):
                galat = validate_disposisi_rajal({
                    'disposisi': 'TINDAKAN_ELEKTIF', 'disposisi_tindakan': 'CATH_LAB',
                    'disposisi_tanggal': nilai})
                self.assertIn('disposisi_tanggal', galat)

    def test_elektif_lengkap_lolos(self):
        besok = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertEqual(validate_disposisi_rajal({
            'disposisi': 'TINDAKAN_ELEKTIF', 'disposisi_tindakan': 'TREADMILL',
            'disposisi_tanggal': besok}), {})

    def test_simpan_langkah10_elektif_tanpa_tanggal_ditolak_server(self):
        self.fill(self.visit)
        workflow = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)
        with self.assertRaises(WorkflowValidation) as ctx:
            save_step(self.visit.pk, self.dpjp_user, 10,
                      {**STEP10, 'disposisi': 'TINDAKAN_ELEKTIF', 'disposisi_tindakan': 'TTE'},
                      workflow.version, service_line='RAJAL_JANTUNG')
        self.assertIn('disposisi_tanggal', str(ctx.exception.errors))


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class CabangDisposisiBaruTest(KatalogFixture):
    def setUp(self):
        self.client.force_login(self.dpjp_user)

    def _finish(self, step10):
        version = self.fill(self.visit, step10)
        self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            data=json.dumps({'operation': 'sign', 'fields': {'section': 'MEDIS'},
                             'version': version, 'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        workflow = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)
        response = self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            data=json.dumps({'operation': 'finalize', 'fields': {'resume': 'Resume.'},
                             'version': workflow.version, 'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        self.visit.refresh_from_db()
        return response

    def test_elektif_menutup_kunjungan_pulang_terjadwal(self):
        tanggal = timezone.localdate() + timedelta(days=7)
        response = self._finish({
            **STEP10, 'disposisi': 'TINDAKAN_ELEKTIF', 'disposisi_tindakan': 'CATH_LAB',
            'disposisi_tanggal': tanggal.isoformat()})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['disposition'], 'TINDAKAN_ELEKTIF')
        self.assertEqual(self.visit.status, 'PULANG')
        self.assertEqual(self.visit.status_antrean, 'SELESAI')
        rekam = DischargeRecord.objects.get(kunjungan=self.visit)
        self.assertEqual(rekam.jadwal_kontrol, tanggal)
        self.assertIn('Tindakan elektif dijadwalkan: Cath Lab', rekam.resume_medis)
        self.assertIn(tanggal.strftime('%d/%m/%Y'), rekam.resume_medis)
        self.assertIn('pasien:poli_consent_cetak', response.json()['documents'])
        self.assertIn('pasien:resume_pdf', response.json()['documents'])

    def test_rujuk_antar_poli_tetap_berfungsi(self):
        response = self._finish({
            **STEP10, 'disposisi': 'RUJUK_ANTAR_POLI',
            'disposisi_poli': 'POLI_SARAF', 'disposisi_alasan': 'Nyeri kepala berulang.'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.visit.konsul_ke_poli, 'POLI_SARAF')
        self.assertEqual(self.visit.status, 'DISPOSISI')

    def test_halaman_langkah10_memuat_label_spesifikasi_dan_tanggal(self):
        response = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 10})
        self.assertContains(response, 'Dijadwalkan Tindakan Elektif (Cath Lab / TTE / Treadmill)')
        self.assertContains(response, 'Pulang dengan Jadwal Kontrol')
        self.assertContains(response, 'type="date"')
