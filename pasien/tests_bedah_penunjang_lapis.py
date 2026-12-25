"""Langkah 7 Poli Bedah: dua lapis, usulan order perawat, jejak waktu unit."""
import json
import re

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import AuditLog, UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang, TarifPenunjang
from pasien.models import BillingItem, OrderPenunjang, UsulanOrderPenunjang
from pasien.services import usulan_penunjang
from pasien.services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from pasien.services.penunjang_results import terima_order
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


def lapis2(html):
    """Isi seluruh pembungkus lapis 2 milik panel penunjang."""
    return ''.join(re.findall(r'<!--lapis2-->(.*?)<!--/lapis2-->', html, re.S))


@override_settings(STORAGES=TEST_STORAGES)
class LapisFixture(PenunjangBedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.lab = ItemPenunjang.objects.filter(
            kode__startswith='bedah-', jenis_order='LAB', active=True, butuh_consent=False).first()
        cls.consent = ItemPenunjang.objects.filter(
            kode__startswith='bedah-', butuh_consent=True, active=True).first()
        TarifPenunjang.objects.create(item=cls.lab, penjamin='UMUM', nominal=50000, valid_from='2020-01-01')
        cls.analis = cls._account('analis_uji', 'ANALIS_LAB', cls.lab.destination)
        unit_lain = UnitKerja.objects.get_or_create(code='UNIT-LAIN-UJI', defaults={'name': 'Lain', 'level': 3})[0]
        cls.analis_lain = cls._account('analis_lain', 'ANALIS_LAB', unit_lain)

    def entri(self, item=None, **ganti):
        item = item or self.lab
        data = {'item_id': item.pk, 'prioritas': 'RUTIN', 'indication': 'Persiapan operasi',
                'preparation': {f: 'darah' for f in item.preparation_schema.get('required', [])}}
        for field, choices in item.variants.items():
            data['preparation'][field] = choices[0]
        data.update(ganti)
        return data

    def usul(self, item=None):
        return usulan_penunjang.usulkan(self.visit_b, self.nurse_b, [self.entri(item)])[0]


class PanelDuaLapisTest(LapisFixture):
    def test_perawat_melihat_dropdown_lapis_1_dan_usulkan(self):
        html = self.buka(self.nurse_b, self.visit_b).content.decode()
        self.assertIn('Order laboratorium', html)
        self.assertIn('data-poli-katalog-kategori="LABORATORIUM"', html)
        self.assertIn('Usulkan ke DPJP', html)
        self.assertNotIn('Kirim order', html)
        self.assertIn('data-poli-can-propose="1"', html)
        self.assertIn('Buat &amp; Cetak Brosur Edukasi Penunjang', html)

    def test_dokter_melihat_kirim_order(self):
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn('Kirim order', html)
        self.assertNotIn('Usulkan ke DPJP', html)

    def test_radiologi_dan_isian_lanjutan_hanya_di_lapis_2(self):
        for user in (self.nurse_b, self.dpjp_b):
            html = self.buka(user, self.visit_b).content.decode()
            dua = lapis2(html)
            satu = html[html.index('data-poli-layer-penunjang'):]
            satu = re.sub(r'<!--lapis2-->.*?<!--/lapis2-->', '', satu, flags=re.S)
            self.assertIn('<option value="RADIOLOGI">', dua)
            self.assertIn('<option value="PA">', dua)
            self.assertIn('<option value="PRAANESTESI">', dua)
            self.assertNotIn('<option value="RADIOLOGI">', satu.split('</section>')[0].replace(
                '<option value="RADIOLOGI">Radiologi</option>', ''))
            self.assertIn('Nilai kritis dan pelaporan', dua)
        dpjp = lapis2(self.buka(self.dpjp_b, self.visit_b).content.decode())
        self.assertIn('data-poli-non-katalog', dpjp)
        self.assertIn('data-poli-hasil-eksternal', dpjp)

    def test_lapis_2_perawat_dilipat_bawaan(self):
        html = self.buka(self.nurse_b, self.visit_b).content.decode()
        self.assertRegex(html, r'<!--lapis2-->\s*<div class="pj-penunjang__lapis" data-poli-layer="2" hidden>')

    def test_nilai_kritis_dirangkum(self):
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Kalium uji', is_critical_value=True,
            critical_value_catatan='K 7.0')
        self.assertIn('Kalium uji', lapis2(self.buka(self.dpjp_b, self.visit_b).content.decode()))

    def test_tabel_order_menampilkan_jejak_waktu_dan_pecahan_tarif(self):
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah uji', catalogue_item=self.lab)
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        for teks in ('Diterima unit', 'Hasil tervalidasi', 'Jasa pelaksana', 'Sewa alat dan BHP', 'Pembebanan',
                     'belum ditetapkan', f'name="item" value="{self.lab.pk}"'):
            self.assertIn(teks, html)

    def test_jantung_tanpa_usulan(self):
        html = self.buka(self.dpjp_user, self.visit).content.decode()
        for teks in ('Usulkan', 'Usulan order', 'data-poli-usulan-url', 'data-poli-layer="2" hidden><!--'):
            self.assertNotIn(teks, html)

    def test_katalog_lama_tanpa_kelompok_baru_tetap_terender(self):
        KategoriPenunjang.objects.filter(kode__startswith='bedah-rad').update(active=False)
        KategoriPenunjang.objects.filter(kode__startswith='bedah-pa').update(active=False)
        self.assertEqual(self.buka(self.nurse_b, self.visit_b).status_code, 200)


class UsulanOrderTest(LapisFixture):
    def kirim(self, user, visit, items):
        self.client.force_login(user)
        return self.client.post(reverse('pasien:poli_usulan_buat', args=[visit.pk]),
                                json.dumps({'items': items}), content_type='application/json')

    def putus(self, user, usulan, aksi, **data):
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_usulan_putus', args=[usulan.kunjungan_id, usulan.pk]), {'aksi': aksi, **data})

    def test_perawat_mengusulkan_tanpa_order_dan_tagihan(self):
        resp = self.kirim(self.nurse_b, self.visit_b, [self.entri()])
        self.assertEqual(resp.status_code, 200, resp.content)
        usulan = UsulanOrderPenunjang.objects.get()
        self.assertEqual((usulan.status, usulan.diusulkan_oleh), ('MENUNGGU', self.nurse_b))
        self.assertFalse(OrderPenunjang.objects.exists())
        self.assertFalse(BillingItem.objects.exists())
        self.assertIn(self.lab.nama, self.buka(self.dpjp_b, self.visit_b).content.decode())

    def test_indikasi_wajib_dan_usulan_ganda_ditolak(self):
        self.assertEqual(self.kirim(self.nurse_b, self.visit_b, [self.entri(indication=' ')]).status_code, 400)
        self.usul()
        self.assertEqual(self.kirim(self.nurse_b, self.visit_b, [self.entri()]).status_code, 400)
        self.assertEqual(UsulanOrderPenunjang.objects.count(), 1)

    def test_dokter_dan_unit_lain_tidak_mengusulkan(self):
        self.assertEqual(self.kirim(self.dpjp_b, self.visit_b, [self.entri()]).status_code, 403)
        self.assertIn(self.kirim(self.nurse, self.visit_b, [self.entri()]).status_code, (403, 404))
        self.assertIn(self.kirim(self.nurse, self.visit, [self.entri()]).status_code, (403, 404))
        self.assertFalse(UsulanOrderPenunjang.objects.exists())

    def test_disetujui_menjadi_satu_order_atas_nama_dpjp_dan_satu_tagihan(self):
        usulan = self.usul()
        self.assertEqual(self.putus(self.dpjp_b, usulan, 'setujui').status_code, 302)
        usulan.refresh_from_db()
        order = OrderPenunjang.objects.get()
        self.assertEqual((usulan.status, usulan.order, usulan.diputus_oleh, usulan.diusulkan_oleh),
                         ('DISETUJUI', order, self.dpjp_b, self.nurse_b))
        self.assertEqual((order.ordered_by, order.status), (self.dpjp_b, 'DIPROSES'))
        self.assertEqual(BillingItem.objects.count(), 1)
        with self.assertRaises(WorkflowConflict):
            usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)
        self.assertEqual(OrderPenunjang.objects.count(), 1)
        self.assertEqual(BillingItem.objects.count(), 1)

    def test_item_nonaktif_ditolak_dengan_pesan(self):
        usulan = self.usul()
        ItemPenunjang.objects.filter(pk=self.lab.pk).update(active=False)
        resp = self.putus(self.dpjp_b, usulan, 'setujui')
        pesan = [str(m) for m in resp.wsgi_request._messages]
        self.assertTrue(any('belum aktif' in p for p in pesan), pesan)
        usulan.refresh_from_db()
        self.assertEqual(usulan.status, 'MENUNGGU')
        self.assertFalse(OrderPenunjang.objects.exists())

    def test_perawat_tidak_menyetujui(self):
        usulan = self.usul()
        self.assertEqual(self.putus(self.nurse_b, usulan, 'setujui').status_code, 403)
        self.assertEqual(self.putus(self.nurse_b, usulan, 'tolak', alasan='tidak diperlukan').status_code, 403)

    def test_item_butuh_consent_tetap_draft(self):
        usulan = self.usul(self.consent)
        order = usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)
        self.assertEqual(order.status, 'DRAFT')
        self.assertFalse(BillingItem.objects.exists())

    def test_tolak_wajib_alasan_dan_batal_hanya_pengusul(self):
        usulan = self.usul()
        with self.assertRaises(WorkflowValidation):
            usulan_penunjang.tolak(usulan.pk, self.visit_b, self.dpjp_b, 'pendek')
        usulan_penunjang.tolak(usulan.pk, self.visit_b, self.dpjp_b, 'sudah diperiksa kemarin')
        kedua = self.usul()
        lain = self._account('perawat_bedah_2', 'PERAWAT', self.unit_b)
        with self.assertRaises(PermissionDenied):
            usulan_penunjang.batalkan(kedua.pk, self.visit_b, lain)
        self.assertEqual(self.putus(self.nurse_b, kedua, 'batal').status_code, 302)
        kedua.refresh_from_db()
        self.assertEqual((kedua.status, kedua.alasan), ('DITOLAK', 'Dibatalkan pengusul'))

    def test_workflow_final_ditolak(self):
        usulan = self.usul()
        from pasien.models import IgdAssessmentWorkflow
        IgdAssessmentWorkflow.objects.update_or_create(
            kunjungan=self.visit_b, defaults={'status': 'FINAL', 'service_line': 'RAJAL_BEDAH',
                                              'origin_unit': self.unit_b})
        with self.assertRaises(WorkflowConflict):
            usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)


class TerimaOrderTest(LapisFixture):
    def order(self):
        return usulan_penunjang.setujui(self.usul().pk, self.visit_b, self.dpjp_b)

    def test_unit_tujuan_menerima_sekali(self):
        order = self.order()
        self.client.force_login(self.analis)
        daftar = self.client.get(reverse('pasien:ancillary_worklist'), {'jenis': 'LAB'})
        self.assertContains(daftar, reverse('pasien:ancillary_receive', args=[order.pk]))
        self.client.post(reverse('pasien:ancillary_receive', args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual((order.diterima_oleh, order.status), (self.analis, 'DIPROSES'))
        self.assertIsNotNone(order.diterima_at)
        self.assertTrue(AuditLog.objects.filter(model_name='OrderPenunjang', detail__startswith='Diterima').exists())
        with self.assertRaises(WorkflowConflict):
            terima_order(order.pk, self.analis)

    def test_bukan_unit_tujuan_ditolak(self):
        order = self.order()
        for user, status in ((self.analis_lain, 404), (self.nurse_b, 403)):
            self.client.force_login(user)
            resp = self.client.post(reverse('pasien:ancillary_receive', args=[order.pk]))
            self.assertEqual(resp.status_code, status)
        with self.assertRaises(PermissionDenied):
            terima_order(order.pk, self.dpjp_b)
        order.refresh_from_db()
        self.assertIsNone(order.diterima_at)
