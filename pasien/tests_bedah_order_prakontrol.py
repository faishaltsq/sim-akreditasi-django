"""Task 7.3: order penunjang pra-kontrol dengan tanggal rencana (hanya Poli Bedah)."""
from datetime import timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import BillingItem, OrderPenunjang
from pasien.services import consent_penunjang
from pasien.services.igd_assessment_workflow import WorkflowValidation
from pasien.services.penunjang_billing import charge_order
from pasien.services.penunjang_orders import order_batch
from pasien.services.penunjang_results import record_result, service_orders
from pasien.services.poli_mutu import kesiapan_klaim
from pasien.tests_bedah_consent_penunjang import ConsentFixture
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class PrakontrolBase(ConsentFixture):
    def hari(self, selisih):
        return timezone.localdate() + timedelta(days=selisih)

    def kirim_tgl(self, item, tanggal, visit=None, line='RAJAL_BEDAH'):
        visit = visit or self.visit_b
        entri = {'item_id': item.pk, 'prioritas': 'RUTIN', 'indication': 'Pra-kontrol',
                 'preparation': {'specimen': 'darah'}}
        if tanggal is not None:
            entri['tanggal_rencana'] = tanggal
        hasil = order_batch(visit, self.workflow(visit, line), self.dpjp_b, {'items': [entri]})
        return OrderPenunjang.objects.get(pk=hasil['order_ids'][0])

    def tagihan(self):
        return BillingItem.objects.filter(kunjungan=self.visit_b).count()


class TanggalRencanaTest(PrakontrolBase):
    def test_order_dengan_tanggal_rencana_tersimpan(self):
        besok = self.hari(7)
        order = self.kirim_tgl(self.biasa, besok.isoformat())
        self.assertEqual(order.tanggal_rencana, besok)
        self.assertEqual(order.status, 'DIPROSES')

    def test_tanggal_lampau_dan_lebih_dari_90_hari_ditolak(self):
        for nilai in (self.hari(-1).isoformat(), self.hari(91).isoformat(),
                      '2026/12/20', '20261220', 'besok', 5):
            with self.assertRaises(WorkflowValidation, msg=str(nilai)) as ctx:
                self.kirim_tgl(self.biasa, nilai)
            self.assertIn('tanggal_rencana', ctx.exception.errors if hasattr(ctx.exception, 'errors')
                          else str(ctx.exception))
        self.assertFalse(OrderPenunjang.objects.filter(kunjungan=self.visit_b).exists())
        # Batas 90 hari masih sah.
        self.assertEqual(self.kirim_tgl(self.biasa, self.hari(90).isoformat()).tanggal_rencana, self.hari(90))

    def test_order_masa_depan_tidak_tampil_di_antrean_penunjang_sebelum_harinya(self):
        masa_depan = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        hari_ini = self.kirim_tgl(self.biasa, self.hari(0).isoformat())
        self.assertNotIn(masa_depan.pk, service_orders(self.analis).values_list('pk', flat=True))
        self.assertIn(hari_ini.pk, service_orders(self.analis).values_list('pk', flat=True))
        OrderPenunjang.objects.filter(pk=masa_depan.pk).update(tanggal_rencana=self.hari(0))
        self.assertIn(masa_depan.pk, service_orders(self.analis).values_list('pk', flat=True))

    def test_order_tanpa_tanggal_rencana_berjalan_seperti_biasa(self):
        for nilai in (None, ''):
            order = self.kirim_tgl(self.biasa, nilai)
            self.assertIsNone(order.tanggal_rencana)
            self.assertIsNotNone(order.billing_item)
            self.assertIn(order.pk, service_orders(self.analis).values_list('pk', flat=True))

    def test_tagihan_tidak_dibuat_sebelum_hari_rencana(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        self.assertIsNone(order.billing_item)
        self.assertEqual(self.tagihan(), 0)
        self.assertIsNone(charge_order(order))
        self.assertEqual(self.tagihan(), 0)

    def test_ditagih_tepat_sekali_saat_hasil_dicatat(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        record_result(order.pk, self.analis, self.payload())
        order.refresh_from_db()
        self.assertEqual(self.tagihan(), 1)
        self.assertEqual(order.billing_item.harga_satuan, Decimal('50000'))
        record_result(order.pk, self.analis, self.payload(interpretasi='Koreksi'),
                      correction_reason='Koreksi interpretasi')
        self.assertEqual(self.tagihan(), 1)

    def test_koreksi_hasil_tidak_mengubah_tagihan_yang_sudah_terbit(self):
        from klinis.models import TarifPenunjang
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        record_result(order.pk, self.analis, self.payload())
        order.refresh_from_db()
        baris = order.billing_item
        self.assertEqual((baris.harga_satuan, baris.dicatat_oleh), (Decimal('50000'), self.analis))
        TarifPenunjang.objects.filter(item=self.biasa).update(nominal=Decimal('90000'))
        record_result(order.pk, self.dpjp_b, self.payload(interpretasi='Koreksi'),
                      requesting=True, correction_reason='Koreksi interpretasi')
        baris.refresh_from_db()
        self.assertEqual(baris.harga_satuan, Decimal('50000'))
        self.assertEqual(baris.dicatat_oleh, self.analis)
        self.assertEqual(self.tagihan(), 1)

    def test_kesiapan_klaim_hari_rencana_tiba_menunggu_hasil(self):
        tgl = self.hari(7)
        order = self.kirim_tgl(self.biasa, tgl.isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        kurang = kesiapan_klaim(self.visit_b, self.workflow(self.visit_b, 'RAJAL_BEDAH'))
        self.assertIn(f'Order {order.nama_pemeriksaan} menunggu hasil (terjadwal {self.hari(0):%d/%m/%Y}).', kurang)
        self.assertFalse([k for k in kurang if 'belum ditagih' in k and order.nama_pemeriksaan in k])

    def test_consent_lalu_hasil_menagih_tepat_sekali(self):
        order = self.kirim_tgl(self.risiko, self.hari(7).isoformat())
        self.assertEqual(order.status, 'DRAFT')
        consent_penunjang.catat_consent(order, self.dpjp_b, 'Budi')
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(self.tagihan(), 0)
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        record_result(order.pk, self.analis, self.payload())
        self.assertEqual(self.tagihan(), 1)
        order.refresh_from_db()
        charge_order(order)
        self.assertEqual(self.tagihan(), 1)

    def test_pembatalan_order_terjadwal_tanpa_tagihan(self):
        order = self.kirim_tgl(self.risiko, self.hari(7).isoformat())
        consent_penunjang.batalkan_order_bedah(self.visit_b, order.pk, self.dpjp_b, 'Pasien menolak pemeriksaan')
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')
        self.assertEqual(self.tagihan(), 0)

    def test_kesiapan_klaim_menampilkan_terjadwal_bukan_belum_ditagih(self):
        tgl = self.hari(7)
        order = self.kirim_tgl(self.biasa, tgl.isoformat())
        wf = self.workflow(self.visit_b, 'RAJAL_BEDAH')
        kurang = kesiapan_klaim(self.visit_b, wf)
        self.assertIn(f'Order {order.nama_pemeriksaan} terjadwal {tgl:%d/%m/%Y}.', kurang)
        self.assertFalse([k for k in kurang if 'belum ditagih' in k and order.nama_pemeriksaan in k])

    def test_panel_bedah_menampilkan_input_dan_label_terjadwal(self):
        tgl = self.hari(7)
        self.kirim_tgl(self.biasa, tgl.isoformat())
        self.client.force_login(self.dpjp_b)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 7})
        self.assertContains(resp, 'data-poli-tanggal-rencana-aktif="1"')
        self.assertContains(resp, f'data-poli-terjadwal="{tgl.isoformat()}"')
        self.assertContains(resp, f'terjadwal {tgl:%d/%m/%Y}')


class JantungTidakBerubahTest(PrakontrolBase):
    def test_jantung_tidak_berubah(self):
        # Kunci diabaikan di luar alur Bedah: order tetap langsung ditagih dan tampil.
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat(), line='RAJAL_JANTUNG')
        self.assertIsNone(order.tanggal_rencana)
        self.assertIsNotNone(order.billing_item)
        # Panel Jantung tanpa input tanggal rencana.
        self.client.force_login(self.dpjp_user)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 7})
        self.assertNotContains(resp, 'data-poli-tanggal-rencana-aktif')
