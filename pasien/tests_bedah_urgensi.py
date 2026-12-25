"""Task 3.2: klasifikasi urgensi Bedah, pemicu alur lanjutan, dan sinkron dengan rencana Langkah 9."""
from django.test import override_settings
from django.urls import reverse

from pasien.models import IgdAssessmentWorkflow, KunjunganPasien
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.services.poli_bedah_alur import pemicu_alur, rencana_diizinkan
from pasien.services.poli_transfer import transfer_to_igd
from pasien.tests_bedah_step8 import Langkah8Bedah
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

BEDAH = 'RAJAL_BEDAH'
KLASIFIKASI_DOKUMEN = ('KONSERVATIF', 'BEDAH_MINOR', 'OPERASI_ELEKTIF', 'OPERASI_CITO')
RENCANA_DOKUMEN = ('RAJAL_KONTROL_LUKA', 'ELEKTIF_BOOKING_IBS', 'OPERASI_CITO', 'RAWAT_INAP_PREOP',
                   'KONSUL_INTERNAL', 'RUJUK_EKSTERNAL', 'SELESAI_SEMBUH')
INDIKASI = 'Indikasi klinis uji untuk klasifikasi.'


class UrgensiBedahBase(Langkah8Bedah):
    def klasifikasi(self, kode, indikasi=INDIKASI):
        data = {'klasifikasi_urgensi_bedah': kode}
        if indikasi:
            data['indikasi_klasifikasi'] = indikasi
        return self.simpan(data)

    def simpan9(self, payload):
        return save_step(self.visit_b.pk, self.dpjp_b, 9, payload, self.versi(), service_line=BEDAH)

    def galat9(self, payload):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan9(payload)
        return ctx.exception.errors


class PilihanUrgensiTest(UrgensiBedahBase):
    def test_empat_klasifikasi_dan_tujuh_rencana_mengikuti_dokumen(self):
        langkah8 = {f.name: f for f in RAJAL_BEDAH_STEPS[8].fields}
        langkah9 = {f.name: f for f in RAJAL_BEDAH_STEPS[9].fields}
        self.assertEqual(langkah8['klasifikasi_urgensi_bedah'].choices, KLASIFIKASI_DOKUMEN)
        self.assertEqual(langkah9['rencana_tindak_lanjut_bedah'].choices, RENCANA_DOKUMEN)

    def test_klasifikasi_di_lapis_tiga_dan_catatan_indikasi_tersedia(self):
        langkah8 = {f.name: f for f in RAJAL_BEDAH_STEPS[8].fields}
        self.assertEqual(langkah8['klasifikasi_urgensi_bedah'].layer, 3)
        self.assertIn('indikasi_klasifikasi', langkah8)

    def test_klasifikasi_di_luar_dokumen_ditolak(self):
        self.assertIn('klasifikasi_urgensi_bedah',
                      self.galat({'klasifikasi_urgensi_bedah': 'ELEKTIF'}))

    def test_catatan_indikasi_wajib_untuk_elektif_dan_cito(self):
        for kode in ('OPERASI_ELEKTIF', 'OPERASI_CITO'):
            with self.subTest(kode):
                self.assertIn('indikasi_klasifikasi',
                              self.galat({'klasifikasi_urgensi_bedah': kode}))

    def test_catatan_indikasi_tidak_wajib_untuk_konservatif_dan_minor(self):
        for kode in ('KONSERVATIF', 'BEDAH_MINOR'):
            with self.subTest(kode):
                self.klasifikasi(kode, indikasi='')


class PemicuAlurTest(UrgensiBedahBase):
    def pemicu(self):
        return pemicu_alur(IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b))

    def test_tanpa_klasifikasi_tidak_ada_alur_aktif(self):
        hasil = pemicu_alur(None)
        self.assertIsNone(hasil['klasifikasi'])
        self.assertEqual(hasil['aktif'], ())
        self.assertFalse(hasil['prioritas_tinggi'])

    def test_konservatif_mengarah_ke_terapi_dan_kontrol(self):
        self.klasifikasi('KONSERVATIF')
        hasil = self.pemicu()
        self.assertEqual(hasil['aktif'], ('terapi_kontrol',))
        self.assertEqual(hasil['rencana_default'], 'RAJAL_KONTROL_LUKA')
        self.assertFalse(hasil['prioritas_tinggi'])

    def test_bedah_minor_mengaktifkan_alur_tindakan_poli(self):
        self.klasifikasi('BEDAH_MINOR')
        self.assertEqual(self.pemicu()['aktif'], ('alur_tindakan_poli',))

    def test_elektif_mengaktifkan_form_ibs_tanpa_prioritas(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        hasil = self.pemicu()
        self.assertEqual(hasil['aktif'], ('form_ibs',))
        self.assertEqual(hasil['rencana_default'], 'ELEKTIF_BOOKING_IBS')
        self.assertFalse(hasil['prioritas_tinggi'])
        self.assertFalse(hasil['bisa_transfer_igd'])

    def test_cito_menandai_prioritas_tinggi_dan_membuka_transfer(self):
        self.klasifikasi('OPERASI_CITO')
        hasil = self.pemicu()
        self.assertEqual(hasil['aktif'], ('prioritas_cito', 'form_ibs'))
        self.assertTrue(hasil['prioritas_tinggi'])
        self.assertTrue(hasil['bisa_transfer_igd'])
        self.assertEqual(hasil['rencana_default'], 'OPERASI_CITO')

    def test_mengubah_klasifikasi_mengganti_alur(self):
        self.klasifikasi('OPERASI_CITO')
        self.klasifikasi('KONSERVATIF')
        hasil = self.pemicu()
        self.assertEqual(hasil['aktif'], ('terapi_kontrol',))
        self.assertFalse(hasil['prioritas_tinggi'])

    def test_setiap_klasifikasi_membawa_fokus_asuhan_dan_pemicu_dari_dokumen(self):
        for kode in KLASIFIKASI_DOKUMEN:
            with self.subTest(kode):
                indikasi = INDIKASI if kode in ('OPERASI_ELEKTIF', 'OPERASI_CITO') else ''
                self.klasifikasi(kode, indikasi=indikasi)
                hasil = self.pemicu()
                self.assertTrue(hasil['fokus_asuhan'])
                self.assertTrue(hasil['pemicu'])
                self.assertNotIn('—', hasil['fokus_asuhan'] + ''.join(hasil['pemicu']))


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class TransferCitoBedahTest(UrgensiBedahBase):
    def test_cito_tanpa_red_flag_dapat_ditransfer_ke_igd(self):
        self.klasifikasi('OPERASI_CITO')
        igd, baru = transfer_to_igd(self.visit_b.pk, self.dpjp_b)
        self.assertTrue(baru)
        self.assertEqual(igd.jenis_kunjungan, 'IGD')
        self.assertIn('Transfer cito dari Poli Bedah', igd.catatan_admisi)
        self.assertIn('Operasi Urgensi / Cito', igd.catatan_admisi)

    def test_elektif_tanpa_red_flag_tetap_ditolak(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        with self.assertRaises(WorkflowValidation):
            transfer_to_igd(self.visit_b.pk, self.dpjp_b)
        self.assertFalse(KunjunganPasien.objects.filter(jenis_kunjungan='IGD',
                                                        pasien=self.patient_b).exists())

    def test_transfer_ganda_tidak_membuat_episode_igd_kedua(self):
        self.klasifikasi('OPERASI_CITO')
        pertama, _ = transfer_to_igd(self.visit_b.pk, self.dpjp_b)
        kedua, baru = transfer_to_igd(self.visit_b.pk, self.dpjp_b)
        self.assertFalse(baru)
        self.assertEqual(pertama.pk, kedua.pk)


class RencanaSinkronTest(UrgensiBedahBase):
    def test_tanpa_klasifikasi_rencana_operasi_ditolak(self):
        self.simpan({'input_mode': 'MANUAL'})
        for kode in ('ELEKTIF_BOOKING_IBS', 'OPERASI_CITO', 'RAWAT_INAP_PREOP'):
            with self.subTest(kode):
                self.assertIn('rencana_tindak_lanjut_bedah',
                              self.galat9({'rencana_tindak_lanjut_bedah': kode}))

    def test_tanpa_klasifikasi_rencana_non_operatif_diterima(self):
        self.simpan({'input_mode': 'MANUAL'})
        for kode in ('RAJAL_KONTROL_LUKA', 'KONSUL_INTERNAL', 'RUJUK_EKSTERNAL', 'SELESAI_SEMBUH'):
            with self.subTest(kode):
                self.simpan9({'rencana_tindak_lanjut_bedah': kode})

    def test_rencana_operasi_harus_cocok_dengan_klasifikasi(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.assertIn('rencana_tindak_lanjut_bedah',
                      self.galat9({'rencana_tindak_lanjut_bedah': 'OPERASI_CITO'}))
        self.simpan9({'rencana_tindak_lanjut_bedah': 'ELEKTIF_BOOKING_IBS'})

    def test_konservatif_menolak_rencana_operasi_dan_menerima_selesai(self):
        self.klasifikasi('KONSERVATIF')
        self.assertIn('rencana_tindak_lanjut_bedah',
                      self.galat9({'rencana_tindak_lanjut_bedah': 'ELEKTIF_BOOKING_IBS'}))
        self.simpan9({'rencana_tindak_lanjut_bedah': 'SELESAI_SEMBUH'})

    def test_operatif_menolak_selesai_sembuh(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.assertIn('rencana_tindak_lanjut_bedah',
                      self.galat9({'rencana_tindak_lanjut_bedah': 'SELESAI_SEMBUH'}))

    def test_cito_menerima_operasi_cito_dan_rawat_inap(self):
        self.klasifikasi('OPERASI_CITO')
        self.simpan9({'rencana_tindak_lanjut_bedah': 'OPERASI_CITO'})
        self.simpan9({'rencana_tindak_lanjut_bedah': 'RAWAT_INAP_PREOP'})

    def test_mengubah_klasifikasi_yang_membuat_rencana_tidak_sinkron_ditolak(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.simpan9({'rencana_tindak_lanjut_bedah': 'ELEKTIF_BOOKING_IBS'})
        galat = self.galat({'klasifikasi_urgensi_bedah': 'KONSERVATIF'})
        self.assertIn('klasifikasi_urgensi_bedah', galat)
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        self.assertEqual(wf.draft_payload['8']['klasifikasi_urgensi_bedah'], 'OPERASI_ELEKTIF')

    def test_fungsi_rencana_diizinkan_menurut_matriks(self):
        self.assertEqual(rencana_diizinkan(None), {'RAJAL_KONTROL_LUKA', 'KONSUL_INTERNAL',
                                                   'RUJUK_EKSTERNAL', 'SELESAI_SEMBUH'})
        self.assertIn('OPERASI_CITO', rencana_diizinkan('OPERASI_CITO'))
        self.assertNotIn('ELEKTIF_BOOKING_IBS', rencana_diizinkan('OPERASI_CITO'))


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class HalamanUrgensiBedahTest(UrgensiBedahBase):
    def buka(self, step=8):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + f'?step={step}')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def test_halaman_langkah_8_menampilkan_alur_dan_fokus_asuhan(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        body = self.buka()
        self.assertIn('data-poli-urgensi', body)
        self.assertIn('Fokus asuhan keperawatan', body)
        self.assertIn('penjadwalan operasi elektif', body.lower())

    def test_cito_menampilkan_penanda_prioritas_tinggi(self):
        self.klasifikasi('OPERASI_CITO')
        body = self.buka()
        self.assertIn('Prioritas Tinggi / Cito', body)

    def test_elektif_tidak_menampilkan_penanda_cito(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.assertNotIn('Prioritas Tinggi / Cito', self.buka())

    def test_halaman_jantung_tidak_memuat_panel_urgensi_bedah(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=8')
        self.assertNotIn('data-poli-urgensi', res.content.decode())
