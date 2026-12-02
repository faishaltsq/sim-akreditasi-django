"""Task 24: ringkasan mutu, resume otomatis, kesiapan klaim, penguncian akhir."""
import json
import uuid
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import (
    DiagnosisKunjungan, IgdAssessmentWorkflow, OrderPenunjang, ResepDetail, ResepElektronik,
    TindakanAsesmen,
)
from pasien.services.igd_assessment_workflow import WorkflowConflict, save_step
from pasien.services.poli_mutu import kesiapan_klaim, ringkasan_mutu, susun_resume
from pasien.tests_poli_langkah10_f7 import STEP10, KatalogFixture
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import EDUKASI_KARDIO_CHOICES, EDUKASI_KARDIO_LABELS


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class MutuResumeKlaimTest(KatalogFixture):
    def _workflow(self):
        self.fill(self.visit)
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)

    def test_resume_memuat_icd10_icd9_obat_edukasi(self):
        workflow = self._workflow()
        kode = EDUKASI_KARDIO_CHOICES[0]
        workflow.draft_payload['9']['edukasi'] = [kode]
        workflow.save(update_fields=['draft_payload'])
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit, kode='I50.9', nama='Gagal jantung', mode='MANUAL',
            is_primary=True, active=True)
        TindakanAsesmen.objects.create(
            kunjungan=self.visit, jenis='ICD9', kode='89.52', nama='Elektrokardiogram', urutan=1)
        resep = ResepElektronik.objects.create(
            no_resep='RX-MUTU-1', kunjungan=self.visit, status='SELESAI')
        ResepDetail.objects.create(
            resep=resep, nama_obat='Bisoprolol', dosis='2,5 mg', aturan_pakai='1x1 pagi', jumlah=30)
        teks = susun_resume(self.visit, workflow)
        self.assertIn('Diagnosis utama (ICD-10): I50.9 Gagal jantung', teks)
        self.assertIn('Tindakan (ICD-9-CM): 89.52 Elektrokardiogram', teks)
        self.assertIn('Obat pulang: Bisoprolol 2,5 mg 1x1 pagi', teks)
        self.assertIn(f'Instruksi edukasi: {EDUKASI_KARDIO_LABELS[kode]}', teks)
        self.assertIn('Status tagihan:', teks)

    def test_data_kosong_tertulis_belum_tercatat(self):
        teks = susun_resume(self.visit, None)
        self.assertIn('Diagnosis utama (ICD-10): belum tercatat', teks)
        self.assertIn('Tindakan (ICD-9-CM): belum tercatat', teks)
        self.assertIn('Obat pulang: belum tercatat', teks)
        self.assertIn('Instruksi edukasi: belum tercatat', teks)
        self.assertIn('belum ada baris tagihan', teks)

    def test_kesiapan_klaim_menyebut_diagnosis_kosong(self):
        kurang = kesiapan_klaim(self.visit, None)
        self.assertIn('Diagnosis utama belum ditetapkan.', kurang)
        self.assertIn('Belum ada baris tagihan pada kunjungan ini.', kurang)
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit, kode='', nama='Keluhan jantung', mode='MANUAL',
            is_primary=True, active=True)
        self.assertIn('Diagnosis utama belum berkode ICD-10.', kesiapan_klaim(self.visit, None))

    def test_mutu_tanpa_data_tidak_mengarang_angka(self):
        mutu = {baris['kode']: baris for baris in ringkasan_mutu(self.visit, None)}
        self.assertEqual(set(mutu), {'door_to_ecg', 'selisih_bb', 'verifikasi_cppt', 'gdmt'})
        self.assertEqual(mutu['door_to_ecg']['status'], 'TIDAK_BERLAKU')
        self.assertEqual(mutu['selisih_bb']['status'], 'BELUM')
        self.assertEqual(mutu['verifikasi_cppt']['status'], 'BELUM')
        self.assertEqual(mutu['gdmt']['status'], 'BELUM')
        self.assertEqual(mutu['door_to_ecg']['status_label'], 'Tidak berlaku')

    def test_door_to_ecg_dihitung_dari_red_flag_dan_order_ekg(self):
        sekarang = timezone.now()
        self.visit.red_flag_kardio = 'ANGINA'
        self.visit.red_flag_at = sekarang - timedelta(minutes=11)
        self.visit.save(update_fields=['red_flag_kardio', 'red_flag_at'])
        awal = {b['kode']: b for b in ringkasan_mutu(self.visit, None)}['door_to_ecg']
        self.assertEqual(awal['status'], 'BELUM')
        order = OrderPenunjang.objects.create(
            kunjungan=self.visit, jenis='EKG', nama_pemeriksaan='EKG 12 Lead')
        OrderPenunjang.objects.filter(pk=order.pk).update(created_at=sekarang - timedelta(minutes=2))
        akhir = {b['kode']: b for b in ringkasan_mutu(self.visit, None)}['door_to_ecg']
        self.assertEqual(akhir['status'], 'PATUH')
        self.assertEqual(akhir['nilai'], '9.0 menit')

    def test_halaman_langkah10_memuat_mutu_resume_dan_tombol_kunci(self):
        self._workflow()
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 10})
        self.assertContains(tanggapan, 'Ringkasan mutu kunjungan')
        self.assertContains(tanggapan, 'Kesiapan klaim')
        self.assertContains(tanggapan, 'Diagnosis utama (ICD-10)')
        self.assertContains(tanggapan, 'Finalisasi &amp; Kunci Kunjungan')

    def test_setelah_final_semua_tulis_ditolak(self):
        version = self.fill(self.visit, {**STEP10, 'disposisi': 'PULANG'})
        self.client.force_login(self.dpjp_user)
        self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            data=json.dumps({'operation': 'sign', 'fields': {'section': 'MEDIS'},
                             'version': version, 'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        workflow = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)
        final = self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            data=json.dumps({'operation': 'finalize', 'fields': {'resume': 'Resume.'},
                             'version': workflow.version, 'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        self.assertEqual(final.status_code, 200, final.content)
        workflow.refresh_from_db()
        self.assertEqual(workflow.status, 'FINAL')
        self.assertTrue(workflow.revisions.exists())
        with self.assertRaises((WorkflowConflict, PermissionDenied)):
            save_step(self.visit.pk, self.dpjp_user, 9, {'cppt_ringkas': 'Ubah setelah final.'},
                      workflow.version, service_line='RAJAL_JANTUNG')
        tulis = self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            data=json.dumps({'operation': 'cppt_create', 'fields': {},
                             'version': workflow.version, 'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        self.assertGreaterEqual(tulis.status_code, 400)
