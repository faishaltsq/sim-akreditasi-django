"""Task 2.3: nilai kritis Poli Bedah, log read-back SKP 2, eskalasi 15 menit."""
from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, OrderPenunjang, PenugasanDpjpEpisode
from pasien.services import nilai_kritis as nk
from pasien.services.igd_assessment_workflow import WorkflowValidation
from pasien.services.penunjang_results import record_result
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_penunjang_f4 import PenunjangF4Fixture


class AmbangBedahTest(SimpleTestCase):
    def kritis(self, parameter, nilai):
        return nk.deteksi_nilai_kritis(parameter, nilai, nk.PROFIL_BEDAH)

    def test_empat_ambang_dokumen(self):
        self.assertIsNotNone(self.kritis('HB', '6.9'))
        self.assertIsNotNone(self.kritis('LEUKOSIT', '25001'))
        self.assertIsNotNone(self.kritis('TROMBOSIT', '49999'))
        self.assertIsNotNone(self.kritis('INR', '3.6'))

    def test_batas_tepat_bukan_kritis(self):
        for parameter, nilai in (('HB', '7.0'), ('LEUKOSIT', '25000'),
                                 ('TROMBOSIT', '50000'), ('INR', '3.5')):
            with self.subTest(parameter):
                self.assertIsNone(self.kritis(parameter, nilai))

    def test_nilai_normal_bukan_kritis(self):
        for parameter, nilai in (('HB', '13,2'), ('LEUKOSIT', '8000'),
                                 ('TROMBOSIT', '250000'), ('INR', '1.1')):
            self.assertIsNone(self.kritis(parameter, nilai))

    def test_koma_desimal_dan_teks_peringatan(self):
        pesan = self.kritis('HB', '5,2')
        self.assertIn('Hemoglobin', pesan)
        self.assertIn('5,2', pesan)

    def test_inr_bedah_lebih_ketat_dari_ambang_umum(self):
        self.assertIsNotNone(nk.deteksi_nilai_kritis('INR', '4.0', nk.PROFIL_BEDAH))
        self.assertIsNone(nk.deteksi_nilai_kritis('INR', '4.0'))

    def test_profil_umum_tidak_menilai_hb(self):
        self.assertIsNone(nk.deteksi_nilai_kritis('HB', '3.0'))

    def test_kalium_tetap_memakai_ambang_umum_pada_bedah(self):
        self.assertIsNotNone(self.kritis('KALIUM', '6.5'))

    def test_nilai_tak_terbaca_ditolak(self):
        with self.assertRaises(ValueError):
            self.kritis('HB', 'abc')

    def test_periksa_parameter_mengumpulkan_pesan_kritis(self):
        baris, kritis = nk.periksa_parameter(
            [{'parameter': 'hb', 'nilai': '6.5', 'satuan': 'g/dL'},
             {'parameter': 'trombosit', 'nilai': '300000'}], nk.PROFIL_BEDAH)
        self.assertEqual([b['parameter'] for b in baris], ['HB', 'TROMBOSIT'])
        self.assertEqual(len(kritis), 1)


class EskalasiTest(SimpleTestCase):
    class Order:
        def __init__(self, **kw):
            self.is_critical_value = True
            self.critical_readback_at = None
            self.critical_found_at = None
            self.status = 'SELESAI'
            self.__dict__.update(kw)

    sekarang = timezone.now()

    def test_belum_lima_belas_menit_tidak_dieskalasi(self):
        order = self.Order(critical_found_at=self.sekarang - timedelta(minutes=14, seconds=59))
        self.assertFalse(nk.perlu_eskalasi(order, self.sekarang))

    def test_lima_belas_menit_tanpa_readback_dieskalasi(self):
        order = self.Order(critical_found_at=self.sekarang - timedelta(minutes=15))
        self.assertTrue(nk.perlu_eskalasi(order, self.sekarang))

    def test_sudah_readback_tidak_dieskalasi(self):
        order = self.Order(critical_found_at=self.sekarang - timedelta(hours=2),
                           critical_readback_at=self.sekarang - timedelta(hours=1))
        self.assertFalse(nk.perlu_eskalasi(order, self.sekarang))

    def test_bukan_kritis_atau_batal_tidak_dieskalasi(self):
        lama = self.sekarang - timedelta(hours=1)
        self.assertFalse(nk.perlu_eskalasi(
            self.Order(is_critical_value=False, critical_found_at=lama), self.sekarang))
        self.assertFalse(nk.perlu_eskalasi(
            self.Order(status='BATAL', critical_found_at=lama), self.sekarang))

    def test_tanpa_jam_temuan_tidak_dihitung(self):
        self.assertFalse(nk.perlu_eskalasi(self.Order(), self.sekarang))


class BedahKritisFixture(PenunjangF4Fixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.unit_bedah = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3})[0]
        cls.visit_bedah = KunjunganPasien.objects.create(
            pasien=cls.patient, no_kunjungan='QA-BDH-K1', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=cls.unit_bedah,
            poliklinik='POLI_BEDAH', penjamin='UMUM')
        # Temuan audit #1: verifikator read-back ditentukan server dari penugasan
        # DPJP aktif pada episode ini, bukan dari isi POST.
        cls.penugasan_bedah = PenugasanDpjpEpisode.objects.create(
            visit=cls.visit_bedah, doctor=cls.doctor, unit=cls.unit_bedah,
            assignment_type='PRIMARY', valid_from=timezone.localdate(),
            valid_until=timezone.localdate() + timedelta(days=30), is_active=True,
            source_version='QA-BDH-DPJP', assigned_by=cls.admin)

    def order_bedah(self):
        return self.make_order(kunjungan=self.visit_bedah)

    def payload(self, **kwargs):
        base = {
            'status': 'SELESAI', 'hasil_pemeriksaan': 'Hb 5,1 g/dL',
            'interpretasi': 'Anemia berat',
            'parameter_list': [{'parameter': 'HB', 'nilai': '5.1', 'satuan': 'g/dL'}],
            'critical_found_at': timezone.now(), 'critical_reported_at': timezone.now(),
            'critical_reporter': 'Analis Lab Bedah', 'critical_reported_to': 'dr. Bedah, Sp.B',
            'critical_instruction': 'Siapkan transfusi PRC dan puasakan pasien.',
            # Read-back: hanya checkbox. Identitas dan jam diisi server dari
            # penugasan DPJP aktif (temuan audit #1); nilai dari klien dibuang.
            'readback_confirmed': True,
        }
        base.update(kwargs)
        return base


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True)
class KritisBedahOrderTest(BedahKritisFixture):
    def test_hasil_melewati_ambang_menandai_kritis_otomatis(self):
        order = self.order_bedah()
        record_result(order.pk, self.analyst, self.payload())
        order.refresh_from_db()
        self.assertTrue(order.is_critical_value)
        self.assertIn('Hemoglobin', order.critical_value_catatan)
        self.assertEqual(order.critical_reporter, 'Analis Lab Bedah')
        self.assertEqual(order.critical_instruction, 'Siapkan transfusi PRC dan puasakan pasien.')

    def test_log_bedah_tanpa_pelapor_ditolak(self):
        order = self.order_bedah()
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, self.payload(critical_reporter=''))
        self.assertIn('critical_reporter', ctx.exception.errors)
        order.refresh_from_db()
        self.assertFalse(order.is_critical_value)

    def test_log_bedah_tanpa_instruksi_ditolak(self):
        order = self.order_bedah()
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, self.payload(critical_instruction='  '))
        self.assertIn('critical_instruction', ctx.exception.errors)

    def test_log_bedah_tanpa_readback_ditolak(self):
        order = self.order_bedah()
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, self.payload(readback_confirmed=False))
        self.assertIn('critical_readback_by', ctx.exception.errors)

    def test_readback_bedah_memakai_dpjp_server_dan_mengabaikan_klien(self):
        order = self.order_bedah()
        record_result(order.pk, self.analyst, self.payload(critical_readback_by=999999,
                                                           critical_readback_at=None))
        order.refresh_from_db()
        self.assertEqual(order.critical_readback_by, self.doctor)
        self.assertIsNotNone(order.critical_readback_at)

    def test_readback_bedah_gagal_tertutup_tanpa_dpjp_aktif(self):
        self.penugasan_bedah.is_active = False
        self.penugasan_bedah.save(update_fields=['is_active'])
        order = self.order_bedah()
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, self.payload())
        self.assertIn('critical_readback_by', ctx.exception.errors)
        order.refresh_from_db()
        self.assertIsNone(order.critical_readback_by)
        self.assertFalse(order.is_critical_value)

    def test_nilai_normal_tidak_menandai_kritis(self):
        order = self.order_bedah()
        record_result(order.pk, self.analyst, {
            'status': 'SELESAI', 'hasil_pemeriksaan': 'Hb 13 g/dL', 'interpretasi': 'Normal',
            'parameter_list': [{'parameter': 'HB', 'nilai': '13.0', 'satuan': 'g/dL'}]})
        order.refresh_from_db()
        self.assertFalse(order.is_critical_value)

    def test_hasil_bedah_wajib_interpretasi_seperti_jantung(self):
        order = self.order_bedah()
        with self.assertRaises(WorkflowValidation) as ctx:
            record_result(order.pk, self.analyst, {'status': 'SELESAI', 'hasil_pemeriksaan': 'Hb 13'})
        self.assertIn('interpretasi', ctx.exception.errors)

    def test_episode_jantung_tidak_menilai_hb_dan_tidak_butuh_pelapor(self):
        order = self.make_order()
        record_result(order.pk, self.analyst, {
            'status': 'SELESAI', 'hasil_pemeriksaan': 'Hb 5', 'interpretasi': 'Anemia',
            'parameter_list': [{'parameter': 'HB', 'nilai': '5.0', 'satuan': 'g/dL'}]})
        order.refresh_from_db()
        self.assertFalse(order.is_critical_value)

    def test_log_pelaporan_kurang_berurutan_seperti_dokumen(self):
        order = self.order_bedah()
        self.assertEqual(nk.log_pelaporan_kurang(order), [
            'Jam hasil kritis ditemukan', 'Jam lapor ke DPJP', 'Nama pelapor (unit)',
            'Nama penerima laporan (DPJP)', 'Konfirmasi tulis dan baca ulang',
            'Instruksi tindak lanjut DPJP'])
        record_result(order.pk, self.analyst, self.payload())
        order.refresh_from_db()
        self.assertEqual(nk.log_pelaporan_kurang(order), [])

    def test_lembar_kerja_menerima_parameter_dan_log_bedah(self):
        order = self.order_bedah()
        self.client.force_login(self.analyst)
        resp = self.client.post(reverse('pasien:ancillary_result', args=[order.pk]), {
            'status': 'SELESAI', 'hasil_pemeriksaan': 'Hb 5,1', 'interpretasi': 'Anemia berat',
            'param_hb': '5.1', 'is_critical_value': '1', 'critical_value_catatan': 'Hb kritis',
            'critical_found_at': '2026-12-06T08:00', 'critical_reported_at': '2026-12-06T08:10',
            'critical_reporter': 'Analis', 'critical_reported_to': 'dr. B',
            'critical_instruction': 'Transfusi', 'readback_confirmed': '1'})
        self.assertEqual(resp.status_code, 302)
        order.refresh_from_db()
        self.assertTrue(order.is_critical_value)
        self.assertEqual(order.critical_instruction, 'Transfusi')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True)
class KritisBedahBadgeTest(BedahFixture):
    def kritis(self, menit):
        return OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah Lengkap',
            status='SELESAI', is_critical_value=True, critical_value_catatan='Hb kritis',
            critical_found_at=timezone.now() - timedelta(minutes=menit))

    def badge(self):
        self.client.force_login(self.dpjp_b)
        return self.client.get(reverse('pasien:notifikasi_kritis')).json()

    def test_badge_menandai_eskalasi_setelah_lima_belas_menit(self):
        self.kritis(16)
        data = self.badge()
        self.assertEqual(data['count'], 1)
        self.assertTrue(data['items'][0]['eskalasi'])
        self.assertEqual(data['items'][0]['menit_eskalasi'], 15)
        self.assertEqual(data['eskalasi'], 1)

    def test_badge_belum_eskalasi_sebelum_lima_belas_menit(self):
        self.kritis(5)
        data = self.badge()
        self.assertEqual(data['count'], 1)
        self.assertFalse(data['items'][0]['eskalasi'])
        self.assertEqual(data['eskalasi'], 0)

    def test_eskalasi_hilang_setelah_readback(self):
        order = self.kritis(30)
        order.critical_readback_at = timezone.now()
        order.save(update_fields=['critical_readback_at'])
        self.assertEqual(self.badge()['eskalasi'], 0)
