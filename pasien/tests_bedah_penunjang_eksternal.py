"""Task 5.4: order non-katalog dan hasil eksternal Poli Bedah, tanpa tagihan."""
import tempfile
from datetime import date

from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import UnitKerja
from pasien.models import BillingItem, LampiranAsesmen, OrderPenunjang
from pasien.services import penunjang_eksternal as svc
from pasien.services.igd_assessment_workflow import WorkflowValidation
from pasien.services.penunjang_billing import charge_batch, charge_order
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

PDF = b'%PDF-1.4\n%uji hasil luar\n'


def berkas(nama='hasil.pdf', isi=PDF):
    return SimpleUploadedFile(nama, isi, content_type='application/pdf')


MEDIA = tempfile.mkdtemp(prefix='uji-eksternal-')


class EksternalFixture(PenunjangBedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.farmasi_b = cls._account('apoteker_bedah_eks', 'APOTEKER', cls.unit_b)
        cls.kasir_b = cls._account('rekam_medis_bedah_eks', 'PEREKAM_MEDIS', cls.unit_b)
        cls.dokter_lain_b = cls._account('dokter_lain_bedah_eks', 'DOKTER_SPESIALIS', cls.unit_b)


@override_settings(STORAGES=TEST_STORAGES, MEDIA_ROOT=MEDIA)
class ServisEksternalTest(EksternalFixture):
    def non_katalog(self, **kw):
        args = dict(nama='Histopatologi luar', jenis='LAINNYA', alasan='Rujuk sediaan ke RS lain',
                    tujuan='RS_LAIN')
        args.update(kw)
        return svc.buat_order_non_katalog(self.visit_b, self.dpjp_b, **args)

    def eksternal(self, user=None, **kw):
        args = dict(nama='Darah lengkap luar', asal='Lab Prodia', tanggal=date(2026, 12, 10),
                    ringkasan='Hb 13,1 g/dL', berkas=berkas())
        args.update(kw)
        return svc.catat_hasil_eksternal(self.visit_b, user or self.nurse_b, **args)

    def test_order_non_katalog_tersimpan_tanpa_tagihan(self):
        sebelum = BillingItem.objects.count()
        order = self.non_katalog()
        self.assertTrue(order.non_katalog)
        self.assertIsNone(order.billing_item)
        self.assertIsNone(order.catalogue_item)
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(order.tujuan_eksternal, 'RS_LAIN')
        self.assertEqual(order.ordered_by, self.dpjp_b)
        self.assertEqual(BillingItem.objects.count(), sebelum)

    def test_nama_dan_alasan_wajib(self):
        for kw in ({'nama': '  '}, {'alasan': ''}):
            with self.assertRaises(WorkflowValidation):
                self.non_katalog(**kw)
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_tujuan_dan_jenis_tidak_valid_ditolak(self):
        with self.assertRaises(WorkflowValidation):
            self.non_katalog(tujuan='MARS')
        with self.assertRaises(WorkflowValidation):
            self.non_katalog(jenis='XYZ')

    def test_hanya_dokter_dpjp_episode(self):
        with self.assertRaises(PermissionDenied):
            svc.buat_order_non_katalog(self.visit_b, self.nurse_b, nama='X', jenis='LAB', alasan='y')
        with self.assertRaises(PermissionDenied):
            svc.buat_order_non_katalog(self.visit_b, self.dokter_lain_b, nama='X', jenis='LAB', alasan='y')

    def test_hasil_eksternal_selesai_dengan_lampiran_privat(self):
        order = self.eksternal()
        self.assertTrue(order.hasil_eksternal)
        self.assertEqual(order.status, 'SELESAI')
        self.assertEqual(order.asal_eksternal, 'Lab Prodia')
        self.assertEqual(order.tanggal_hasil_luar, date(2026, 12, 10))
        self.assertEqual(order.ringkasan_hasil_luar, 'Hb 13,1 g/dL')
        lampiran = LampiranAsesmen.objects.get(pk=order.lampiran_eksternal_id)
        self.assertEqual(lampiran.jenis, 'PENUNJANG')
        self.assertEqual(lampiran.kunjungan, self.visit_b)
        self.assertEqual(lampiran.order, order)
        self.assertEqual(lampiran.nama_asli, 'hasil.pdf')
        self.assertEqual(lampiran.ukuran, len(PDF))

    def test_hasil_eksternal_tidak_memicu_nilai_kritis_dan_tidak_ditagih(self):
        sebelum = BillingItem.objects.count()
        order = self.eksternal(ringkasan='Kalium 7,9 (kritis di lab luar)')
        self.assertFalse(order.is_critical_value)
        self.assertIsNone(order.critical_found_at)
        self.assertEqual(order.parameter_list, [])
        self.assertIsNone(order.billing_item)
        self.assertEqual(BillingItem.objects.count(), sebelum)

    def test_berkas_bukan_pdf_atau_gambar_ditolak(self):
        with self.assertRaises(WorkflowValidation):
            self.eksternal(berkas=berkas('hasil.exe', b'MZ\x90\x00'))
        with self.assertRaises(WorkflowValidation):
            self.eksternal(berkas=berkas('palsu.pdf', b'bukan pdf'))
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_ukuran_berkas_di_atas_batas_ditolak(self):
        besar = b'%PDF-' + b'0' * (10 * 1024 * 1024 + 1)
        with self.assertRaises(WorkflowValidation):
            self.eksternal(berkas=berkas('besar.pdf', besar))
        self.assertEqual(OrderPenunjang.objects.count(), 0)
        self.assertEqual(LampiranAsesmen.objects.count(), 0)

    def test_berkas_dan_isian_wajib(self):
        for kw in ({'berkas': None}, {'nama': ''}, {'asal': ''}, {'tanggal': None}):
            with self.assertRaises(WorkflowValidation):
                self.eksternal(**kw)
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_perawat_dan_dpjp_boleh_catat_hasil_peran_lain_tidak(self):
        self.assertTrue(self.eksternal(user=self.nurse_b).hasil_eksternal)
        self.assertTrue(self.eksternal(user=self.dpjp_b).hasil_eksternal)
        for user in (self.farmasi_b, self.kasir_b, self.dokter_lain_b):
            with self.assertRaises(PermissionDenied):
                self.eksternal(user=user)

    def test_charge_batch_dan_charge_order_melewati_order_eksternal(self):
        a = self.non_katalog()
        b = self.eksternal()
        sebelum = BillingItem.objects.count()
        self.assertEqual(charge_batch([a.pk, b.pk], self.dpjp_b), {a.pk: None, b.pk: None})
        self.assertIsNone(charge_order(a))
        self.assertIsNone(charge_order(b))
        self.assertEqual(BillingItem.objects.count(), sebelum)


@override_settings(STORAGES=TEST_STORAGES, MEDIA_ROOT=MEDIA)
class EndpointEksternalTest(EksternalFixture):
    def url(self, nama, visit=None):
        return reverse(f'pasien:{nama}', args=[(visit or self.visit_b).pk])

    def post_nk(self, user, visit=None, **extra):
        self.client.force_login(user)
        data = {'nama': 'Histopatologi luar', 'jenis': 'LAINNYA', 'alasan': 'Rujuk luar',
                'tujuan_eksternal': 'LAB_LUAR'}
        data.update(extra)
        return self.client.post(self.url('poli_penunjang_non_katalog', visit), data)

    def post_ext(self, user, visit=None, **extra):
        self.client.force_login(user)
        data = {'nama': 'Darah lengkap luar', 'asal': 'Lab Prodia', 'tanggal': '2026-12-10',
                'ringkasan': 'Hb 13', 'berkas': berkas()}
        data.update(extra)
        return self.client.post(self.url('poli_penunjang_eksternal', visit), data)

    def test_dpjp_membuat_non_katalog(self):
        resp = self.post_nk(self.dpjp_b)
        self.assertEqual(resp.status_code, 302)
        order = OrderPenunjang.objects.get(kunjungan=self.visit_b)
        self.assertTrue(order.non_katalog)
        self.assertEqual(order.tujuan_eksternal, 'LAB_LUAR')

    def test_non_katalog_ditolak_untuk_peran_lain(self):
        for user in (self.nurse_b, self.farmasi_b, self.kasir_b, self.dokter_lain_b):
            self.assertEqual(self.post_nk(user).status_code, 403, user.username)
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_hasil_eksternal_dicatat_perawat_dan_dpjp(self):
        for user in (self.nurse_b, self.dpjp_b):
            self.assertEqual(self.post_ext(user, berkas=berkas()).status_code, 302)
        self.assertEqual(OrderPenunjang.objects.filter(hasil_eksternal=True).count(), 2)

    def test_hasil_eksternal_ditolak_untuk_kasir_dan_apoteker(self):
        for user in (self.farmasi_b, self.kasir_b):
            self.assertEqual(self.post_ext(user).status_code, 403, user.username)
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_tanpa_dpjp_aktif_ditolak(self):
        visit = self.visit_bedah('QA-BDH-TANPA', dpjp=False)
        self.assertEqual(self.post_nk(self.dpjp_b, visit).status_code, 403)
        self.assertEqual(self.post_ext(self.nurse_b, visit).status_code, 403)
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_jantung_tidak_mendapat_endpoint(self):
        self.assertIn(self.post_nk(self.dpjp_user, self.visit).status_code, (403, 404))
        self.assertIn(self.post_ext(self.nurse, self.visit).status_code, (403, 404))
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_endpoint_hanya_post(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url('poli_penunjang_non_katalog')).status_code, 405)
        self.assertEqual(self.client.get(self.url('poli_penunjang_eksternal')).status_code, 405)

    def test_isian_salah_tidak_membuat_order(self):
        self.assertEqual(self.post_nk(self.dpjp_b, nama='').status_code, 302)
        self.assertEqual(self.post_ext(self.nurse_b, berkas=berkas('x.pdf', b'bukan pdf')).status_code, 302)
        self.assertEqual(OrderPenunjang.objects.count(), 0)

    def test_langkah_7_menampilkan_formulir_dan_tanda_hasil_eksternal(self):
        self.post_nk(self.dpjp_b)
        self.post_ext(self.nurse_b)
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertContains(resp, 'data-poli-non-katalog')
        self.assertContains(resp, 'data-poli-hasil-eksternal')
        self.assertContains(resp, 'Hasil eksternal')
        self.assertContains(resp, 'Lab Prodia')

    def test_perawat_hanya_melihat_formulir_hasil_eksternal(self):
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertNotContains(resp, 'data-poli-non-katalog')
        self.assertContains(resp, 'data-poli-hasil-eksternal')

    def test_jantung_tidak_menampilkan_formulir(self):
        resp = self.buka(self.dpjp_user, self.visit)
        self.assertNotContains(resp, 'data-poli-non-katalog')
        self.assertNotContains(resp, 'data-poli-hasil-eksternal')


@override_settings(STORAGES=TEST_STORAGES, MEDIA_ROOT=MEDIA)
class RujukanLuarTest(EksternalFixture):
    """Fix round 1: rujukan luar dan hasil eksternal tidak masuk worklist lab RS."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.unit_lab = UnitKerja.objects.get(code='LAB-BDRS')
        cls.analis = cls._account('analis_eksternal', 'ANALIS_LAB', cls.unit_lab)

    def nk(self, nama, tujuan, jenis='LAB', visit=None):
        return svc.buat_order_non_katalog(
            visit or self.visit_b, self.dpjp_b, nama=nama, jenis=jenis, alasan='uji', tujuan=tujuan)

    def eks(self, **kw):
        args = dict(nama='Luar', asal='Lab X', tanggal=date(2026, 12, 10), ringkasan='', berkas=berkas())
        args.update(kw)
        return svc.catat_hasil_eksternal(self.visit_b, self.nurse_b, **args)

    def test_worklist_tidak_menampilkan_rujukan_luar_dan_hasil_eksternal(self):
        luar = self.nk('Rujuk luar', 'RS_LAIN', jenis='LAB')
        dalam = self.nk('Tes internal non-katalog', '', jenis='LAB')
        ext = self.eks(nama='Hasil luar')
        ext.jenis = 'LAB'
        ext.save(update_fields=['jenis'])
        self.client.force_login(self.analis)
        resp = self.client.get(reverse('pasien:ancillary_worklist'), {'jenis': 'LAB'})
        self.assertEqual(resp.status_code, 200)
        ids = {o.pk for o in resp.context['orders']}
        self.assertEqual(ids, {dalam.pk})
        self.assertNotIn(luar.pk, ids)
        self.assertNotIn(ext.pk, ids)
        self.assertEqual(resp.context['total_diproses'], 1)
        self.assertEqual(resp.context['total_selesai'], 0)

    def test_record_result_menolak_rujukan_luar_dan_hasil_eksternal(self):
        from pasien.services.penunjang_results import record_result
        from pasien.services.igd_assessment_workflow import WorkflowConflict
        luar = self.nk('Rujuk luar', 'LAB_LUAR')
        ext = self.eks()
        for order in (luar, ext):
            with self.assertRaisesMessage(WorkflowConflict, 'Hasil rujukan luar dicatat lewat Hasil eksternal.'):
                record_result(order.pk, self.analis, {'status': 'SELESAI', 'hasil_pemeriksaan': 'x'})
        luar.refresh_from_db()
        self.assertEqual(luar.status, 'DIPROSES')

    def test_hasil_eksternal_menutup_order_rujukan_luar_tanpa_order_baru_dan_tagihan(self):
        luar = self.nk('Rujuk luar', 'RS_LAIN')
        jumlah, tagihan = OrderPenunjang.objects.count(), BillingItem.objects.count()
        order = self.eks(order=luar, nama='Diabaikan')
        self.assertEqual(order.pk, luar.pk)
        luar.refresh_from_db()
        self.assertEqual(luar.status, 'SELESAI')
        self.assertTrue(luar.hasil_eksternal)
        self.assertTrue(luar.non_katalog)
        self.assertEqual(luar.asal_eksternal, 'Lab X')
        self.assertEqual(luar.nama_pemeriksaan, 'Rujuk luar')
        self.assertIsNotNone(luar.lampiran_eksternal_id)
        self.assertEqual(OrderPenunjang.objects.count(), jumlah)
        self.assertEqual(BillingItem.objects.count(), tagihan)
        self.assertIsNone(luar.billing_item)

    def test_order_yang_ditutup_ditolak_bila_tidak_memenuhi_syarat(self):
        lain_visit = self.visit_bedah('QA-BDH-LAIN')
        lain = self.nk('Luar visit lain', 'RS_LAIN', visit=lain_visit)
        internal = self.nk('Internal', '')
        selesai = self.nk('Sudah selesai', 'RS_LAIN')
        self.eks(order=selesai)
        for order in (lain, internal, selesai):
            with self.assertRaises(WorkflowValidation):
                self.eks(order=order)
        lain.refresh_from_db()
        self.assertEqual(lain.status, 'DIPROSES')
        self.assertFalse(lain.hasil_eksternal)

    def test_endpoint_dan_panel_menutup_order_rujukan_luar(self):
        luar = self.nk('Rujuk luar', 'LAB_LUAR')
        self.client.force_login(self.nurse_b)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 7})
        self.assertContains(resp, 'Hasil baru (tanpa order)')
        self.assertContains(resp, f'value="{luar.pk}"')
        jumlah = OrderPenunjang.objects.count()
        self.client.post(reverse('pasien:poli_penunjang_eksternal', args=[self.visit_b.pk]), {
            'order_id': luar.pk, 'nama': 'x', 'asal': 'Lab X', 'tanggal': '2026-12-10', 'berkas': berkas()})
        luar.refresh_from_db()
        self.assertEqual((luar.status, luar.hasil_eksternal), ('SELESAI', True))
        self.assertEqual(OrderPenunjang.objects.count(), jumlah)


@override_settings(STORAGES=TEST_STORAGES, MEDIA_ROOT=MEDIA)
class TanpaTujuanDanKlaimTest(EksternalFixture):
    """Fix wave F3 dan F4."""

    def nk(self, jenis='RADIOLOGI', tujuan=''):
        return svc.buat_order_non_katalog(
            self.visit_b, self.dpjp_b, nama='Rontgen luar', jenis=jenis, alasan='uji', tujuan=tujuan)

    def test_order_non_katalog_tanpa_tujuan_ditutup_lewat_hasil_eksternal(self):
        order = self.nk()
        jumlah, tagihan = OrderPenunjang.objects.count(), BillingItem.objects.count()
        hasil = svc.catat_hasil_eksternal(
            self.visit_b, self.nurse_b, nama='x', asal='Lab X', tanggal=date(2026, 12, 10),
            ringkasan='', berkas=berkas(), order=order)
        self.assertEqual(hasil.pk, order.pk)
        order.refresh_from_db()
        self.assertEqual((order.status, order.hasil_eksternal), ('SELESAI', True))
        self.assertEqual(OrderPenunjang.objects.count(), jumlah)
        self.assertEqual(BillingItem.objects.count(), tagihan)

    def test_order_katalog_tetap_ditolak(self):
        katalog = OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Katalog', prioritas='RUTIN',
            status='DIPROSES', ordered_by=self.dpjp_b)
        with self.assertRaises(WorkflowValidation):
            svc.catat_hasil_eksternal(
                self.visit_b, self.nurse_b, nama='x', asal='Lab X', tanggal=date(2026, 12, 10),
                ringkasan='', berkas=berkas(), order=katalog)

    def test_panel_menawarkan_semua_order_non_katalog_terbuka(self):
        tanpa, luar = self.nk(), self.nk(jenis='LAINNYA', tujuan='RS_LAIN')
        self.client.force_login(self.nurse_b)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 7})
        self.assertContains(resp, f'<option value="{tanpa.pk}">')
        self.assertContains(resp, f'<option value="{luar.pk}">')

    def test_klaim_tidak_menyebut_belum_ditagih_untuk_order_tanpa_tagihan_by_design(self):
        from pasien.services.poli_mutu import kesiapan_klaim
        self.nk()
        ext = svc.catat_hasil_eksternal(
            self.visit_b, self.nurse_b, nama='Luar', asal='Lab X', tanggal=date(2026, 12, 10),
            ringkasan='', berkas=berkas())
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='CT kontras', prioritas='RUTIN',
            status='DRAFT', ordered_by=self.dpjp_b)
        kurang = kesiapan_klaim(self.visit_b, None)
        self.assertFalse([k for k in kurang if 'belum ditagih' in k])
        self.assertEqual([k for k in kurang if 'menunggu consent' in k], ['Order CT kontras menunggu consent.'])
        self.assertTrue(ext.hasil_eksternal)

    def test_order_katalog_tanpa_tagihan_tetap_belum_ditagih(self):
        from pasien.services.poli_mutu import kesiapan_klaim
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah rutin', prioritas='RUTIN',
            status='DIPROSES', ordered_by=self.dpjp_b)
        self.assertIn('Order Darah rutin belum ditagih (tarif belum ditetapkan).',
                      kesiapan_klaim(self.visit_b, None))
