"""Tes komponen tarif dan alokasi tagihan penunjang (Task 14)."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils import timezone

from klinis.models import TarifPenunjang
from pasien.models import AlokasiTagihan
from pasien.services.penunjang_billing import charge_order, release_order
from pasien.services.penunjang_results import record_result
from pasien.services.poli_penunjang import daftar_order
from pasien.tests_penunjang_f4 import PenunjangF4Fixture


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
class AlokasiTagihanTest(PenunjangF4Fixture):
    """Komponen tarif mengalir ke alokasi tagihan dan ikut batal saat void."""

    def _item_berkomponen(self, kode, nama, nominal='100000', jasa='60000', alat='40000'):
        item = self.make_item(kode, nama, tarif=nominal)
        tarif = TarifPenunjang.objects.get(item=item, penjamin='UMUM')
        tarif.jasa_tindakan = Decimal(jasa)
        tarif.biaya_alat = Decimal(alat)
        tarif.save()
        return item

    def test_komponen_tidak_sama_nominal_ditolak(self):
        item = self.make_item('QA-ALOK-01', 'Kalium Serum')
        hari = timezone.localdate()
        salah_jumlah = TarifPenunjang(
            item=item, penjamin='BPJS', nominal=Decimal('100000'), valid_from=hari,
            jasa_tindakan=Decimal('60000'), biaya_alat=Decimal('30000'),
        )
        with self.assertRaises(ValidationError):
            salah_jumlah.full_clean()
        komponen_tunggal = TarifPenunjang(
            item=item, penjamin='BPJS', nominal=Decimal('100000'), valid_from=hari,
            jasa_tindakan=Decimal('100000'),
        )
        with self.assertRaises(ValidationError):
            komponen_tunggal.full_clean()
        pas = TarifPenunjang(
            item=item, penjamin='BPJS', nominal=Decimal('100000'), valid_from=hari,
            jasa_tindakan=Decimal('60000'), biaya_alat=Decimal('40000'),
        )
        pas.full_clean()
        self.assertEqual(pas.jasa_tindakan + pas.biaya_alat, pas.nominal)

    def test_tagihan_membuat_dua_alokasi(self):
        item = self._item_berkomponen('QA-ALOK-02', 'Natrium Serum')
        order = self.make_order(catalogue_item=item, nama_pemeriksaan='Natrium Serum')
        baris = charge_order(order)
        self.assertIsNotNone(baris)
        order.refresh_from_db()
        aktif = AlokasiTagihan.objects.filter(order=order, status='AKTIF')
        self.assertEqual(aktif.count(), 2)
        per_jenis = {alokasi.jenis: alokasi for alokasi in aktif}
        self.assertEqual(per_jenis['INSENTIF_PELAKSANA'].nominal, Decimal('60000'))
        self.assertEqual(per_jenis['SEWA_ALAT'].nominal, Decimal('40000'))
        self.assertEqual(per_jenis['INSENTIF_PELAKSANA'].billing_item_id, order.billing_item_id)
        self.assertEqual(per_jenis['SEWA_ALAT'].billing_item_id, order.billing_item_id)
        charge_order(order)
        self.assertEqual(
            AlokasiTagihan.objects.filter(order=order, status='AKTIF').count(), 2)
        record_result(order.pk, self.analyst, {
            'status': 'SELESAI', 'hasil_pemeriksaan': 'ok', 'interpretasi': 'ok',
        })
        insentif = AlokasiTagihan.objects.get(
            order=order, status='AKTIF', jenis='INSENTIF_PELAKSANA')
        self.assertEqual(insentif.penerima_id, self.analyst.pk)

    def test_void_membatalkan_alokasi(self):
        item = self._item_berkomponen('QA-ALOK-03', 'Klorida Serum')
        order = self.make_order(catalogue_item=item, nama_pemeriksaan='Klorida Serum')
        charge_order(order)
        order.refresh_from_db()
        self.assertTrue(release_order(order))
        alokasi = AlokasiTagihan.objects.filter(order=order)
        self.assertEqual(alokasi.count(), 2)
        self.assertFalse(alokasi.filter(status='AKTIF').exists())
        for baris in alokasi:
            self.assertEqual(baris.status, 'BATAL')
            self.assertIsNotNone(baris.dibatalkan_pada)

    def test_tanpa_komponen_tidak_ada_alokasi_dan_label(self):
        item = self.make_item('QA-ALOK-04', 'Glukosa Sewaktu', tarif='75000')
        order = self.make_order(catalogue_item=item, nama_pemeriksaan='Glukosa Sewaktu')
        baris = charge_order(order)
        self.assertIsNotNone(baris)
        self.assertFalse(AlokasiTagihan.objects.filter(order=order).exists())
        data = daftar_order(self.visit)[0]
        self.assertEqual(data['komponen'], 'komponen belum diatur')

    def test_tarif_per_penjamin_tampil(self):
        item = self.make_item('QA-ALOK-05', 'Albumin', tarif='90000')
        TarifPenunjang.objects.create(
            item=item, penjamin='BPJS', nominal=Decimal('85000'),
            valid_from=timezone.localdate() - timedelta(days=1),
        )
        self.make_order(catalogue_item=item, nama_pemeriksaan='Albumin')
        data = daftar_order(self.visit)[0]
        urut = [baris['penjamin'] for baris in data['tarif_per_penjamin']]
        self.assertEqual(urut, ['Umum', 'BPJS'])
        nominal = {baris['penjamin']: baris['nominal'] for baris in data['tarif_per_penjamin']}
        self.assertEqual(nominal['Umum'], Decimal('90000'))
        self.assertEqual(nominal['BPJS'], Decimal('85000'))
