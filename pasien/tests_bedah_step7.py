"""Task 2.2: Poli Bedah Langkah 7, status dan interpretasi radiologi dan PA."""
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.tests_bedah_step12 import BedahFixture

BEDAH = 'RAJAL_BEDAH'


class BedahLangkah7Test(BedahFixture):
    def simpan(self, payload, version=0):
        return save_step(self.visit_b.pk, self.nurse_b, 7, payload, version, service_line=BEDAH)

    def galat(self, payload, version=0):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(payload, version)
        return ctx.exception.errors

    def test_status_radiologi_lima_dan_pa_empat_terpisah_dari_interpretasi(self):
        for status in ('BELUM_DIORDER', 'DIORDER_MENUNGGU', 'SEDANG_DIPERIKSA',
                       'SELESAI_TERBACA', 'DIBATALKAN'):
            with self.subTest(radiologi=status):
                self.visit_b.refresh_from_db()
                from pasien.models import IgdAssessmentWorkflow
                wf = IgdAssessmentWorkflow.objects.filter(
                    kunjungan=self.visit_b, service_line=BEDAH).first()
                self.simpan({'status_radiologi_bedah': status}, wf.version if wf else 0)
        self.assertIn('status_radiologi_bedah', self.galat({'status_radiologi_bedah': 'ENTAH'}, 5))
        self.assertIn('status_pa_bedah', self.galat({'status_pa_bedah': 'DIORDER_MENUNGGU'}, 5))

    def test_interpretasi_tidak_dapat_diisi_saat_belum_diorder(self):
        galat = self.galat({'status_radiologi_bedah': 'BELUM_DIORDER',
                            'interpretasi_radiologi_bedah': 'NORMAL'})
        self.assertIn('interpretasi_radiologi_bedah', galat)

    def test_interpretasi_tanpa_status_ditolak(self):
        self.assertIn('interpretasi_radiologi_bedah',
                      self.galat({'interpretasi_radiologi_bedah': 'MASSA'}))
        self.assertIn('interpretasi_pa_bedah', self.galat({'interpretasi_pa_bedah': 'JINAK'}))

    def test_interpretasi_hanya_setelah_selesai_terbaca(self):
        for status in ('DIORDER_MENUNGGU', 'SEDANG_DIPERIKSA', 'DIBATALKAN'):
            with self.subTest(status):
                self.assertIn('interpretasi_radiologi_bedah', self.galat(
                    {'status_radiologi_bedah': status, 'interpretasi_radiologi_bedah': 'NORMAL'}))

    def test_interpretasi_radiologi_tersimpan_setelah_selesai_terbaca(self):
        self.simpan({'status_radiologi_bedah': 'SELESAI_TERBACA',
                     'interpretasi_radiologi_bedah': 'ILEUS_PNEUMOPERITONEUM'})
        self.visit_b.refresh_from_db()
        from pasien.models import IgdAssessmentWorkflow
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b, service_line=BEDAH)
        data = wf.draft_payload['7']
        self.assertEqual(data['status_radiologi_bedah'], 'SELESAI_TERBACA')
        self.assertEqual(data['interpretasi_radiologi_bedah'], 'ILEUS_PNEUMOPERITONEUM')

    def test_pa_terorder_mewajibkan_nomor_sediaan_dan_lokasi(self):
        for status in ('SAMPEL_DIKIRIM', 'SELESAI_TERBACA', 'SAMPEL_TIDAK_LAYAK'):
            with self.subTest(status):
                galat = self.galat({'status_pa_bedah': status})
                self.assertIn('nomor_sediaan_pa', galat)
                self.assertIn('lokasi_pengambilan_pa', galat)

    def test_pa_belum_diorder_tidak_mewajibkan_identitas_sediaan(self):
        self.simpan({'status_pa_bedah': 'BELUM_DIORDER'})

    def test_pa_lengkap_dengan_interpretasi_tersimpan(self):
        self.simpan({'status_pa_bedah': 'SELESAI_TERBACA', 'interpretasi_pa_bedah': 'GANAS',
                     'nomor_sediaan_pa': 'PA-26-0001', 'lokasi_pengambilan_pa': 'Payudara kiri kuadran atas luar'})

    def test_nomor_sediaan_kosong_spasi_ditolak(self):
        galat = self.galat({'status_pa_bedah': 'SAMPEL_DIKIRIM', 'nomor_sediaan_pa': '   ',
                            'lokasi_pengambilan_pa': 'Leher kanan'})
        self.assertIn('nomor_sediaan_pa', galat)
