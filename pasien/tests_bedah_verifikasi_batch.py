"""Task 2 (K-253): verifikasi CPPT sekaligus dari antrean DPJP Poli Bedah."""
from django.test import override_settings
from django.urls import reverse

from pasien.models import KunjunganPasien
from pasien.services import antrean_verifikasi_cppt as antrean
from pasien.tests_bedah_g1 import G1Base
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class VerifikasiBatchTest(G1Base):
    def _post_batch(self, user, pairs):
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_verifikasi_cppt_batch'),
            {'note': [f'{pk}:{ver}' for pk, ver in pairs]},
        )

    def _visit_kedua_dengan_dpjp(self, dpjp):
        from django.utils import timezone
        from pasien.models import IgdAssessmentWorkflow, Pasien
        pasien = Pasien.objects.create(
            no_rm='QA-BATCH-2', nama_lengkap='Pasien Batch Kedua',
            tanggal_lahir='1985-05-05', jenis_kelamin='L',
        )
        visit = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan='REG-BATCH-2', jenis_kunjungan='RAJAL',
            poliklinik='POLI_BEDAH', unit_kerja=self.unit_b, status='ASESMEN',
            penjamin='UMUM', tanggal_masuk=timezone.now(),
        )
        self._assign_dpjp(visit, dpjp)
        IgdAssessmentWorkflow.objects.create(
            kunjungan=visit, origin_unit=self.unit_b,
            service_line='RAJAL_BEDAH', schema_key='RAJAL_BEDAH_V1',
        )
        return visit

    def _buat_cppt_pada(self, visit, actor):
        import json
        import uuid
        from pasien.models import CPPT
        from pasien.tests_bedah_langkah9_lapis23 import SOAP
        from pasien.tests_poli_langkah9_f6 import PNG_DATA_URL

        self.client.force_login(actor)
        url = reverse('pasien:poli_workflow_action', args=[visit.pk])
        res = self.client.post(
            url,
            json.dumps({
                'operation': 'cppt_create',
                'fields': {'service_id': self.layanan['perawat'].pk, 'format_code': 'SOAP', 'payload': SOAP},
                'version': visit.igd_workflow.version,
                'request_id': str(uuid.uuid4()),
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200, res.content)
        pk = res.json()['cppt_id']
        visit.igd_workflow.refresh_from_db()
        res = self.client.post(
            url,
            json.dumps({
                'operation': 'cppt_sign',
                'fields': {'note_id': pk, 'note_version': 1, 'ttd_image': PNG_DATA_URL, 'credential_confirmed': True},
                'version': visit.igd_workflow.version,
                'request_id': str(uuid.uuid4()),
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200, res.content)
        return CPPT.objects.get(pk=pk)

    def test_batch_verifies_multiple_waiting_notes_for_active_dpjp(self):
        n1 = self.buat(plan='Catatan satu.')
        n2 = self.buat(plan='Catatan dua.')
        res = self._post_batch(self.dpjp_b, [(n1.pk, n1.version), (n2.pk, n2.version)])
        self.assertEqual(res.status_code, 302)
        n1.refresh_from_db()
        n2.refresh_from_db()
        self.assertTrue(n1.verifikasi_dpjp)
        self.assertTrue(n2.verifikasi_dpjp)

    def test_batch_rejects_non_doctor_with_403(self):
        note = self.buat()
        res = self._post_batch(self.nurse_b, [(note.pk, note.version)])
        self.assertEqual(res.status_code, 403)
        note.refresh_from_db()
        self.assertFalse(note.verifikasi_dpjp)

    def test_batch_rejects_note_belonging_to_other_dpjp_without_stopping_valid_notes(self):
        n1 = self.buat(plan='Catatan milik saya.')
        visit2 = self._visit_kedua_dengan_dpjp(self.pendamping_b)
        n_lain = self._buat_cppt_pada(visit2, self.nurse_b)
        hasil = antrean.verifikasi_banyak(
            self.dpjp_b,
            [(n1.pk, n1.version, '00000000-0000-4000-8000-000000000001'),
             (n_lain.pk, n_lain.version, '00000000-0000-4000-8000-000000000002')],
        )
        self.assertEqual(hasil['ok'], [n1.pk])
        self.assertEqual([g['note_id'] for g in hasil['gagal']], [n_lain.pk])
        n1.refresh_from_db()
        n_lain.refresh_from_db()
        self.assertTrue(n1.verifikasi_dpjp)
        self.assertFalse(n_lain.verifikasi_dpjp)

    def test_batch_reports_version_conflict_per_note_without_500(self):
        n1 = self.buat(plan='Catatan versi cocok.')
        n2 = self.buat(plan='Catatan versi basi.')
        res = self._post_batch(self.dpjp_b, [(n1.pk, n1.version), (n2.pk, n2.version + 9)])
        self.assertEqual(res.status_code, 302)
        n1.refresh_from_db()
        n2.refresh_from_db()
        self.assertTrue(n1.verifikasi_dpjp)
        self.assertFalse(n2.verifikasi_dpjp)

    def test_batch_empty_selection_redirects_with_warning_message(self):
        self.client.force_login(self.dpjp_b)
        res = self.client.post(reverse('pasien:poli_verifikasi_cppt_batch'), {}, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Pilih minimal satu catatan')
