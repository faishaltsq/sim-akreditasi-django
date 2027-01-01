"""Task 7.4: ringkasan hambatan edukasi (KE 2) di Langkah 9 Bedah, baca saja."""
from django.test import override_settings
from django.urls import reverse

from pasien.models import IgdAssessmentWorkflow
from pasien.services.asuhan_bedah import hambatan_pasien
from pasien import tests_bedah_step9 as step9
from pasien.tests_poli_workflow import TEST_STORAGES

BUTIR = ['Bahasa', 'Pendengaran', 'Penglihatan', 'Tingkat pendidikan',
         'Hambatan komunikasi dan edukasi']


class HambatanKe2Test(step9.Langkah9Bedah):
    def isi(self, pendidikan='D3_D4', komunikasi='Bicara pelan', edukasi='Perlu juru bahasa'):
        self.patient_b.pendidikan_terakhir = pendidikan
        self.patient_b.save(update_fields=['pendidikan_terakhir'])
        self.visit_b.hambatan_komunikasi = komunikasi
        self.visit_b.hambatan_edukasi = edukasi
        self.visit_b.save(update_fields=['hambatan_komunikasi', 'hambatan_edukasi'])
        self.visit_b.refresh_from_db()

    def buka(self, user, kunjungan):
        self.client.force_login(user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[kunjungan.pk]) + '?step=9')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def hasil(self):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return hambatan_pasien(self.visit_b, wf)

    def test_ringkasan_memuat_lima_butir_dari_data_kunjungan(self):
        self.isi()
        hasil = self.hasil()
        self.assertEqual([h['butir'] for h in hasil], BUTIR)
        self.assertEqual([h['nilai'] for h in hasil],
                         ['Tidak dicatat'] * 3 + ['D3 / D4', 'Bicara pelan; Perlu juru bahasa'])

    def test_nilai_kosong_ditulis_tidak_dicatat(self):
        self.isi(pendidikan='', komunikasi='', edukasi='  ')
        self.assertEqual([h['nilai'] for h in self.hasil()], ['Tidak dicatat'] * 5)

    @override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
    def test_ringkasan_tidak_mengubah_payload_langkah_9(self):
        self.isi()
        self.simpan9(self.edukasi_lengkap())
        sebelum = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        isi_sebelum, versi = dict(sebelum.draft_payload), sebelum.version
        body = self.buka(self.dpjp_b, self.visit_b)
        self.assertIn('data-hambatan-ke2', body)
        sesudah = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        self.assertEqual(sesudah.draft_payload, isi_sebelum)
        self.assertEqual(sesudah.version, versi)
        self.assertEqual(self.hasil(), self.hasil())

    @override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
    def test_ringkasan_tampil_di_langkah_9_bedah_bukan_jantung(self):
        self.isi(edukasi='<b>Tuli</b> sebelah')
        body = self.buka(self.dpjp_b, self.visit_b)
        self.assertIn('data-hambatan-ke2', body)
        self.assertIn('D3 / D4', body)
        self.assertIn('Bicara pelan', body)
        self.assertIn('&lt;b&gt;Tuli&lt;/b&gt; sebelah', body)
        self.assertNotIn('<b>Tuli</b>', body)
        jantung = self.buka(self.dpjp_user, self.visit)
        self.assertNotIn('data-hambatan-ke2', jantung)
