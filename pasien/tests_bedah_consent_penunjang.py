"""Task 5.5: consent penunjang berisiko menahan order DRAFT sampai DPJP mencatat consent."""
from datetime import timedelta
from decimal import Decimal

from django.contrib import admin as django_admin
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, TarifPenunjang
from pasien.models import BillingItem, ConsentPenunjang, IgdAssessmentWorkflow, OrderPenunjang
from pasien.services import consent_penunjang
from pasien.services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from pasien.services.penunjang_billing import charge_batch, charge_order
from pasien.services.penunjang_orders import order_batch
from pasien.services.penunjang_results import record_result
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

KODE_RISIKO = 'bedah-hbsag'
KODE_BIASA = 'bedah-darah-lengkap'


@override_settings(STORAGES=TEST_STORAGES)
class ConsentFixture(PenunjangBedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.analis = cls._account('analis_consent', 'ANALIS_LAB', UnitKerja.objects.get(code='LAB-BDRS'))
        cls.kasir_b = cls._account('kasir_consent', 'PEREKAM_MEDIS', cls.unit_b)
        cls.dokter_lain = cls._account('dokter_lain_consent', 'DOKTER_SPESIALIS', cls.unit_b)

    def setUp(self):
        self.risiko = ItemPenunjang.objects.get(kode=KODE_RISIKO)
        ItemPenunjang.objects.filter(pk=self.risiko.pk).update(butuh_consent=True)
        self.biasa = ItemPenunjang.objects.get(kode=KODE_BIASA)
        for item in (self.risiko, self.biasa):
            TarifPenunjang.objects.create(item=item, penjamin='UMUM', nominal=Decimal('50000'),
                                          valid_from=timezone.localdate() - timedelta(days=1))

    def workflow(self, visit, line):
        return IgdAssessmentWorkflow.objects.get_or_create(
            kunjungan=visit, defaults={'service_line': line})[0]

    def kirim(self, *items, visit=None, user=None, line='RAJAL_BEDAH'):
        visit = visit or self.visit_b
        data = {'items': [{'item_id': i.pk, 'prioritas': 'RUTIN', 'indication': 'Pra-operasi',
                           'preparation': {'specimen': 'darah'}} for i in items]}
        return order_batch(visit, self.workflow(visit, line), user or self.dpjp_b, data)

    def order_risiko(self, visit=None):
        ids = self.kirim(self.risiko, visit=visit)['order_ids']
        return OrderPenunjang.objects.get(pk=ids[0])

    def payload(self, **kw):
        base = {'status': 'SELESAI', 'hasil_pemeriksaan': 'Negatif', 'interpretasi': 'Normal'}
        base.update(kw)
        return base


class ConsentServisTest(ConsentFixture):
    def test_order_item_butuh_consent_dibuat_draft_tanpa_tagihan(self):
        order = self.order_risiko()
        self.assertEqual(order.status, 'DRAFT')
        self.assertIsNone(order.billing_item)
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 0)

    def test_catat_consent_memindahkan_ke_diproses_dan_menagih_sekali(self):
        order = self.order_risiko()
        consent = consent_penunjang.catat_consent(
            order, self.dpjp_b, 'Budi Santoso', hubungan='Suami', saksi='Ani')
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(order.consent, consent)
        self.assertEqual((consent.pemberi, consent.hubungan, consent.saksi, consent.dicatat_oleh),
                         ('Budi Santoso', 'Suami', 'Ani', self.dpjp_b))
        self.assertIsNotNone(consent.diberikan_at)
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)
        self.assertEqual(order.billing_item.harga_satuan, Decimal('50000'))
        charge_batch([order.pk], self.dpjp_b)
        charge_order(order)
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_hasil_ditolak_selama_draft_walau_post_langsung(self):
        order = self.order_risiko()
        for status in ('SELESAI', 'DIPROSES', 'DRAFT'):
            with self.assertRaises(WorkflowConflict) as ctx:
                record_result(order.pk, self.analis, self.payload(status=status))
            self.assertIn('Consent penunjang belum dicatat.', str(ctx.exception))
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')
        self.assertEqual(order.hasil_pemeriksaan, '')

    def test_hasil_diterima_setelah_consent(self):
        order = self.order_risiko()
        consent_penunjang.catat_consent(order, self.dpjp_b, 'Budi')
        record_result(order.pk, self.analis, self.payload())
        order.refresh_from_db()
        self.assertEqual(order.status, 'SELESAI')

    def test_consent_ganda_ditolak(self):
        order = self.order_risiko()
        consent_penunjang.catat_consent(order, self.dpjp_b, 'Budi')
        with self.assertRaises(WorkflowConflict):
            consent_penunjang.catat_consent(order, self.dpjp_b, 'Budi lagi')
        self.assertEqual(ConsentPenunjang.objects.filter(order=order).count(), 1)
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_item_tanpa_butuh_consent_berjalan_seperti_biasa(self):
        ids = self.kirim(self.biasa)['order_ids']
        order = OrderPenunjang.objects.get(pk=ids[0])
        self.assertEqual(order.status, 'DIPROSES')
        self.assertIsNotNone(order.billing_item)
        with self.assertRaises(WorkflowConflict):
            consent_penunjang.catat_consent(order, self.dpjp_b, 'Budi')
        self.assertFalse(ConsentPenunjang.objects.exists())

    def test_batch_campuran_hanya_menagih_item_biasa(self):
        ids = self.kirim(self.risiko, self.biasa)['order_ids']
        status = dict(OrderPenunjang.objects.filter(pk__in=ids).values_list('catalogue_item__kode', 'status'))
        self.assertEqual(status[KODE_RISIKO], 'DRAFT')
        self.assertEqual(status[self.biasa.kode], 'DIPROSES')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_pemberi_wajib(self):
        order = self.order_risiko()
        for pemberi in ('', '   ', None):
            with self.assertRaises(WorkflowValidation):
                consent_penunjang.catat_consent(order, self.dpjp_b, pemberi)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')
        self.assertFalse(ConsentPenunjang.objects.exists())

    def test_billing_menunggu_consent(self):
        order = self.order_risiko()
        self.assertIsNone(charge_order(order))
        self.assertEqual(charge_batch([order.pk], self.dpjp_b), {order.pk: None})
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 0)

    def test_hanya_dpjp_dokter_mencatat_consent(self):
        order = self.order_risiko()
        for user in (self.nurse_b, self.kasir_b, self.dokter_lain, self.analis):
            with self.assertRaises(PermissionDenied):
                consent_penunjang.catat_consent(order, user, 'Budi')
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_jantung_tidak_terpengaruh(self):
        item = ItemPenunjang.objects.filter(kode__startswith='kardio-', active=True,
                                            butuh_consent=False).first()
        TarifPenunjang.objects.create(item=item, penjamin='UMUM', nominal=Decimal('70000'),
                                      valid_from=timezone.localdate() - timedelta(days=1))
        ids = self.kirim(item, visit=self.visit, user=self.dpjp_user, line='RAJAL_JANTUNG')['order_ids']
        order = OrderPenunjang.objects.get(pk=ids[0])
        self.assertEqual(order.status, 'DIPROSES')
        self.assertIsNotNone(order.billing_item)
        self.assertFalse(ConsentPenunjang.objects.exists())

    def test_igd_item_butuh_consent_langsung_diproses_dan_ditagih(self):
        igd = self.visit_bedah('QA-IGD-CONSENT')
        ids = self.kirim(self.risiko, visit=igd, line='IGD')['order_ids']
        order = OrderPenunjang.objects.get(pk=ids[0])
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(BillingItem.objects.filter(kunjungan=igd).count(), 1)
        self.assertFalse(ConsentPenunjang.objects.exists())

    def test_jantung_item_butuh_consent_langsung_diproses_dan_ditagih(self):
        item = ItemPenunjang.objects.filter(kode__startswith='kardio-', active=True).first()
        ItemPenunjang.objects.filter(pk=item.pk).update(butuh_consent=True)
        item.refresh_from_db()
        TarifPenunjang.objects.create(item=item, penjamin='UMUM', nominal=Decimal('70000'),
                                      valid_from=timezone.localdate() - timedelta(days=1))
        ids = self.kirim(item, visit=self.visit, user=self.dpjp_user, line='RAJAL_JANTUNG')['order_ids']
        order = OrderPenunjang.objects.get(pk=ids[0])
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit).count(), 1)


class ConsentEndpointTest(ConsentFixture):
    def post(self, user, order, visit=None, **extra):
        self.client.force_login(user)
        data = {'pemberi': 'Budi Santoso', 'hubungan': 'Suami', 'saksi': 'Ani', 'keputusan': 'setuju'}
        data.update(extra)
        url = reverse('pasien:poli_penunjang_consent', args=[(visit or self.visit_b).pk, order.pk])
        return self.client.post(url, data)

    def test_dpjp_mencatat_consent(self):
        order = self.order_risiko()
        resp = self.post(self.dpjp_b, order)
        self.assertEqual(resp.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(order.consent.pemberi, 'Budi Santoso')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_peran_lain_ditolak_403(self):
        order = self.order_risiko()
        for user in (self.nurse_b, self.kasir_b, self.dokter_lain):
            self.assertEqual(self.post(user, order).status_code, 403, user.username)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')
        self.assertFalse(ConsentPenunjang.objects.exists())

    def test_tanpa_dpjp_aktif_ditolak(self):
        visit = self.visit_bedah('QA-BDH-CONSENT', dpjp=False)
        order = self.order_risiko(visit=visit)
        self.assertEqual(self.post(self.dpjp_b, order, visit=visit).status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_jantung_mendapat_404_atau_403(self):
        order = self.order_risiko()
        resp = self.post(self.dpjp_user, order, visit=self.visit)
        self.assertIn(resp.status_code, (403, 404))
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_order_kunjungan_lain_tidak_ditemukan(self):
        lain = self.visit_bedah('QA-BDH-LAIN')
        order = self.order_risiko(visit=lain)
        self.assertEqual(self.post(self.dpjp_b, order).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_pemberi_kosong_tidak_mengubah_order(self):
        order = self.order_risiko()
        self.assertEqual(self.post(self.dpjp_b, order, pemberi='').status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_hanya_post(self):
        order = self.order_risiko()
        self.client.force_login(self.dpjp_b)
        url = reverse('pasien:poli_penunjang_consent', args=[self.visit_b.pk, order.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_post_langsung_ke_endpoint_hasil_tanpa_consent_ditolak(self):
        order = self.order_risiko()
        self.client.force_login(self.analis)
        resp = self.client.post(reverse('pasien:ancillary_result', args=[order.pk]),
                                {'status': 'SELESAI', 'hasil_pemeriksaan': 'Negatif', 'interpretasi': 'Normal'},
                                follow=True)
        self.assertContains(resp, 'Consent penunjang belum dicatat.')
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')
        self.assertEqual(order.hasil_pemeriksaan, '')


class ConsentUiTest(ConsentFixture):
    def test_draft_menampilkan_menunggu_consent_dan_formulir_bagi_dpjp(self):
        order = self.order_risiko()
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertContains(resp, 'Menunggu consent')
        self.assertContains(resp, reverse('pasien:poli_penunjang_consent', args=[self.visit_b.pk, order.pk]))
        self.assertContains(resp, 'name="pemberi"')

    def test_perawat_melihat_status_tanpa_formulir(self):
        self.order_risiko()
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertContains(resp, 'Menunggu consent')
        self.assertNotContains(resp, 'name="pemberi"')

    def test_jantung_tidak_berubah(self):
        resp = self.buka(self.dpjp_user, self.visit)
        self.assertNotContains(resp, 'Menunggu consent')
        self.assertNotContains(resp, 'name="pemberi"')


class ConsentAdminTest(ConsentFixture):
    def test_butuh_consent_ada_di_daftar_dan_filter_admin(self):
        model_admin = django_admin.site._registry[ItemPenunjang]
        self.assertIn('butuh_consent', model_admin.list_display)
        self.assertIn('butuh_consent', model_admin.list_filter)

    def test_halaman_ubah_admin_memuat_field(self):
        su = get_user_model().objects.create_superuser('su_consent', password='fixture-only')
        self.client.force_login(su)
        resp = self.client.get(reverse('admin:klinis_itempenunjang_change', args=[self.risiko.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="butuh_consent"')


class BatalkanOrderBedahTest(ConsentFixture):
    """Fix wave F2: DPJP membatalkan order DRAFT atau non-katalog terbuka."""

    ALASAN = 'Pasien menolak consent tindakan'

    def non_katalog(self, tujuan=''):
        from pasien.services import penunjang_eksternal
        return penunjang_eksternal.buat_order_non_katalog(
            self.visit_b, self.dpjp_b, nama='Rontgen luar', jenis='RADIOLOGI', alasan='uji', tujuan=tujuan)

    def batal(self, order, user=None, alasan=None, visit=None):
        return consent_penunjang.batalkan_order_bedah(
            visit or self.visit_b, order.pk, user or self.dpjp_b, self.ALASAN if alasan is None else alasan)

    def test_draft_menjadi_batal_tanpa_tagihan_dengan_satu_jejak_audit(self):
        from akreditasi.models import AuditLog
        order = self.order_risiko()
        sebelum = AuditLog.objects.filter(model_name='OrderPenunjang').count()
        hasil = self.batal(order)
        self.assertEqual(hasil.pk, order.pk)
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 0)
        baris = AuditLog.objects.filter(model_name='OrderPenunjang')
        self.assertEqual(baris.count(), sebelum + 1)
        terakhir = baris.order_by('-pk').first()
        self.assertEqual((terakhir.aksi, terakhir.object_repr), ('UPDATE', f'Order #{order.pk}'))
        self.assertIn(self.ALASAN, terakhir.detail)

    def test_non_katalog_terbuka_tanpa_dan_dengan_tujuan_menjadi_batal(self):
        for tujuan in ('', 'RS_LAIN'):
            order = self.non_katalog(tujuan)
            self.batal(order)
            order.refresh_from_db()
            self.assertEqual(order.status, 'BATAL')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 0)

    def test_order_katalog_diproses_ditolak(self):
        order = OrderPenunjang.objects.get(pk=self.kirim(self.biasa)['order_ids'][0])
        self.assertEqual(order.status, 'DIPROSES')
        with self.assertRaises(WorkflowConflict):
            self.batal(order)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')

    def test_order_sudah_batal_atau_selesai_ditolak(self):
        order = self.order_risiko()
        self.batal(order)
        with self.assertRaises(WorkflowConflict):
            self.batal(order)

    def test_alasan_terlalu_pendek_atau_panjang_ditolak(self):
        order = self.order_risiko()
        for alasan in ('', '   pendek  ', 'x' * 501):
            with self.assertRaises(WorkflowValidation) as ctx:
                self.batal(order, alasan=alasan)
            self.assertIn('alasan', ctx.exception.errors)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_peran_selain_dpjp_ditolak(self):
        order = self.order_risiko()
        for user in (self.nurse_b, self.dokter_lain, self.kasir_b):
            with self.assertRaises(PermissionDenied):
                self.batal(order, user=user)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_catat_consent_setelah_batal_ditolak(self):
        order = self.order_risiko()
        self.batal(order)
        with self.assertRaises(WorkflowConflict):
            consent_penunjang.catat_consent(order, self.dpjp_b, 'Budi')
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 0)

    def test_order_milik_kunjungan_lain_ditolak(self):
        lain = self.visit_bedah('QA-BDH-LAIN')
        asing = OrderPenunjang.objects.create(
            kunjungan=lain, jenis='LAINNYA', nama_pemeriksaan='Asing', prioritas='RUTIN',
            status='DIPROSES', non_katalog=True, ordered_by=self.dpjp_b)
        with self.assertRaises(WorkflowConflict):
            self.batal(asing)
        asing.refresh_from_db()
        self.assertEqual(asing.status, 'DIPROSES')


class BatalkanOrderEndpointTest(ConsentFixture):
    def url(self, order, visit=None):
        return reverse('pasien:poli_penunjang_batal', args=[(visit or self.visit_b).pk, order.pk])

    def post(self, user, order, visit=None, alasan='Pasien menolak consent'):
        self.client.force_login(user)
        return self.client.post(self.url(order, visit), {'alasan': alasan})

    def test_dpjp_membatalkan_draft(self):
        order = self.order_risiko()
        self.assertEqual(self.post(self.dpjp_b, order).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')

    def test_perawat_ditolak_403(self):
        order = self.order_risiko()
        self.assertEqual(self.post(self.nurse_b, order).status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_alasan_pendek_tidak_mengubah_order(self):
        order = self.order_risiko()
        resp = self.client.force_login(self.dpjp_b) or self.client.post(
            self.url(order), {'alasan': 'x'}, follow=True)
        self.assertContains(resp, 'Alasan')
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')

    def test_kunjungan_jantung_404(self):
        order = self.order_risiko()
        self.assertEqual(self.post(self.dpjp_user, order, visit=self.visit).status_code, 404)

    def test_order_kunjungan_lain_404(self):
        lain = self.visit_bedah('QA-BDH-LAIN')
        asing = OrderPenunjang.objects.create(
            kunjungan=lain, jenis='LAINNYA', nama_pemeriksaan='Asing', prioritas='RUTIN',
            status='DIPROSES', non_katalog=True, ordered_by=self.dpjp_b)
        self.assertEqual(self.post(self.dpjp_b, asing).status_code, 404)

    def test_hanya_post(self):
        order = self.order_risiko()
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url(order)).status_code, 405)

    def test_panel_menampilkan_formulir_hanya_bagi_dpjp(self):
        draft = self.order_risiko()
        from pasien.services import penunjang_eksternal
        nk = penunjang_eksternal.buat_order_non_katalog(
            self.visit_b, self.dpjp_b, nama='Rontgen luar', jenis='RADIOLOGI', alasan='uji', tujuan='')
        katalog = OrderPenunjang.objects.get(pk=self.kirim(self.biasa)['order_ids'][0])
        buka = lambda user: self.client.force_login(user) or self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 7})
        resp = buka(self.dpjp_b)
        self.assertContains(resp, self.url(draft))
        self.assertContains(resp, self.url(nk))
        self.assertNotContains(resp, self.url(katalog))
        self.assertContains(resp, 'Alasan, mis. pasien menolak consent')
        self.assertContains(resp, 'Batalkan order')
        resp = buka(self.nurse_b)
        self.assertNotContains(resp, self.url(draft))
        self.assertNotContains(resp, 'Batalkan order')
