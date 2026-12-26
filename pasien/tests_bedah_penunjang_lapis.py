"""Langkah 7 Poli Bedah: dua lapis, usulan order perawat, jejak waktu unit."""
import json
import re

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import AuditLog, UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang, TarifPenunjang
from pasien.models import (BillingItem, IgdAssessmentWorkflow, KunjunganPasien, OrderPenunjang,
                           UsulanOrderPenunjang)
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
        pembungkus = re.findall(r'<div class="pj-penunjang__lapis"[^>]*>', html)
        self.assertEqual(pembungkus, ['<div class="pj-penunjang__lapis" data-poli-layer="2" hidden>'] * 2)

    def test_paket_order_cepat_hanya_di_lapis_2(self):
        html = self.buka(self.nurse_b, self.visit_b).content.decode()
        self.assertEqual(html.count('<button type="button" class="btn btn-outline-secondary" data-poli-bundle'), 4)
        self.assertEqual(lapis2(html).count('data-poli-bundel-box'), 1)
        self.assertEqual(html.count('data-poli-bundel-box'), 1)

    def test_nominal_tabel_memakai_pemisah_ribuan(self):
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah uji', catalogue_item=self.lab)
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn('Rp 50.000', html)
        self.assertNotIn('Rp 50000', html)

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
        for teks in ('Usulkan', 'Usulan order', 'data-poli-usulan-url', 'pj-penunjang__lapis"'):
            self.assertNotIn(teks, html)

    def katalog_lama(self):
        """Ganti katalog Bedah dengan bentuk seed v2.3 (kelompok dan nama lama)."""
        contoh = self.lab
        TarifPenunjang.objects.filter(item__kode__startswith='bedah-').delete()
        ItemPenunjang.objects.filter(kode__startswith='bedah-').delete()
        for tingkat in (3, 2, 1):
            KategoriPenunjang.objects.filter(kode__startswith='bedah-', level=tingkat).delete()
        KategoriPenunjang.objects.filter(kode__startswith='bedah-').delete()

        def kategori(kode, nama, induk=None):
            return KategoriPenunjang.objects.create(
                kode=kode, nama=nama, parent=induk, level=induk.level + 1 if induk else 1, active=True)

        def item(kelompok, kode, nama, jenis):
            ItemPenunjang.objects.create(
                group=kelompok, kode=kode, nama=nama, jenis_order=jenis, destination=contoh.destination,
                reviewed_by=contoh.reviewed_by, source_version='SPEC-2026-12-06-POLI-BEDAH-V2.3', active=True)

        lab = kategori('bedah-lab', 'Laboratorium')
        lis = kategori('bedah-lab-lis', 'Routing ke LIS', lab)
        item(kategori('bedah-lab-hemostasis', 'Hemostasis / Koagulasi', lis), 'bedah-pt-aptt-inr',
             'PT / APTT / INR', 'LAB')
        rad = kategori('bedah-rad', 'Radiologi & Pencitraan')
        ris = kategori('bedah-rad-ris', 'Routing ke RIS/PACS', rad)
        item(kategori('bedah-rad-ct', 'CT-Scan (Non-Kontras / Kontras)', ris), 'bedah-ct-scan-non-kontras',
             'CT-Scan Non-Kontras', 'RADIOLOGI')

    def test_katalog_lama_tetap_melayani_cabang_kelompok_dan_item(self):
        self.katalog_lama()
        self.assertEqual(self.buka(self.nurse_b, self.visit_b).status_code, 200)
        url = reverse('pasien:poli_penunjang_katalog', args=[self.visit_b.pk])

        def ambil(induk=None):
            return self.client.get(url, {'parent': induk['id']} if induk else {}).json()['results']

        cabang = {r['kode']: r for r in ambil()}
        self.assertEqual({k: r['lapis'] for k, r in cabang.items()}, {'bedah-lab': 1, 'bedah-rad': 2})
        for kode, routing, kelompok, nama, lapis in (
                ('bedah-lab', 'Routing ke LIS', 'Hemostasis / Koagulasi', 'PT / APTT / INR', 1),
                ('bedah-rad', 'Routing ke RIS/PACS', 'CT-Scan (Non-Kontras / Kontras)', 'CT-Scan Non-Kontras', 2)):
            (tingkat,) = ambil(cabang[kode])
            self.assertEqual(tingkat['nama'], routing)
            (grup,) = ambil(tingkat)
            self.assertEqual(grup['nama'], kelompok)
            (baris,) = ambil(grup)
            self.assertEqual((baris['nama'], baris['lapis']), (nama, lapis))
            self.assertIn('estimasi', baris)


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
        IgdAssessmentWorkflow.objects.update_or_create(
            kunjungan=self.visit_b, defaults={'status': 'FINAL', 'service_line': 'RAJAL_BEDAH',
                                              'origin_unit': self.unit_b})
        with self.assertRaises(WorkflowConflict):
            usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)


class PenjagaUsulanTest(LapisFixture):
    def test_hanya_item_katalog_bedah_yang_diusulkan(self):
        kardio = ItemPenunjang.objects.filter(
            kode__startswith='kardio-', active=True, destination__isnull=False, reviewed_by__isnull=False).first()
        with self.assertRaises(WorkflowValidation):
            usulan_penunjang.usulkan(self.visit_b, self.nurse_b, [self.entri(kardio)])
        self.assertFalse(UsulanOrderPenunjang.objects.exists())

    def test_persetujuan_menaikkan_versi_dan_menggugurkan_tanda_tangan(self):
        usulan = self.usul()
        IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit_b, service_line='RAJAL_BEDAH', origin_unit=self.unit_b,
            version=3, signatures={'DPJP': 'lama'})
        usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)
        alur = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        self.assertEqual((alur.version, alur.signatures), (4, {}))

    def test_kunjungan_ditutup_menolak_usul_dan_setuju(self):
        usulan = self.usul()
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(status='PULANG')
        with self.assertRaises(PermissionDenied):
            usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)
        with self.assertRaises(PermissionDenied):
            usulan_penunjang.usulkan(self.visit_b, self.nurse_b, [self.entri(self.consent)])
        self.assertEqual(UsulanOrderPenunjang.objects.count(), 1)
        self.assertFalse(OrderPenunjang.objects.exists())

    def test_dokter_bukan_dpjp_tidak_menyetujui_atau_menolak(self):
        usulan = self.usul()
        lain = self._account('dokter_bedah_2', 'DOKTER_SPESIALIS', self.unit_b)
        with self.assertRaises(PermissionDenied):
            usulan_penunjang.setujui(usulan.pk, self.visit_b, lain)
        with self.assertRaises(PermissionDenied):
            usulan_penunjang.tolak(usulan.pk, self.visit_b, lain, 'tidak diperlukan lagi')
        usulan.refresh_from_db()
        self.assertEqual(usulan.status, 'MENUNGGU')

    def test_order_terbuka_item_yang_sama_menahan_persetujuan(self):
        usulan = self.usul()
        order = OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan=self.lab.nama, catalogue_item=self.lab)
        for status in ('DIPROSES', 'DRAFT'):
            OrderPenunjang.objects.filter(pk=order.pk).update(status=status)
            with self.assertRaisesMessage(WorkflowConflict, self.lab.nama):
                usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)
        self.assertEqual(OrderPenunjang.objects.count(), 1)
        self.assertFalse(BillingItem.objects.exists())
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn('Sudah ada order terbuka', html)
        self.assertNotIn('Setujui dan kirim order', html)
        self.assertIn('Tolak usulan', html)
        OrderPenunjang.objects.filter(pk=order.pk).update(status='BATAL')
        usulan_penunjang.setujui(usulan.pk, self.visit_b, self.dpjp_b)

    def test_dpjp_melihat_persiapan_yang_diisi_perawat(self):
        usulan_penunjang.usulkan(self.visit_b, self.nurse_b, [
            self.entri(preparation={'specimen': 'Darah vena uji', 'fasting': 'YES'})])
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn('Spesimen: Darah vena uji', html)
        self.assertIn('Puasa: Ya', html)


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

    def test_hanya_order_diproses_yang_diterima(self):
        order = self.order()
        for status in ('DRAFT', 'SELESAI', 'BATAL'):
            OrderPenunjang.objects.filter(pk=order.pk).update(status=status)
            with self.assertRaises(WorkflowConflict):
                terima_order(order.pk, self.analis)

    def test_order_bukan_bedah_tidak_punya_terima(self):
        order = OrderPenunjang.objects.create(
            kunjungan=self.visit, jenis='LAB', nama_pemeriksaan='Darah jantung', destination=self.lab.destination)
        with self.assertRaises(WorkflowConflict):
            terima_order(order.pk, self.analis)
        self.client.force_login(self.analis)
        daftar = self.client.get(reverse('pasien:ancillary_worklist'), {'jenis': 'LAB'})
        self.assertContains(daftar, 'Darah jantung')
        self.assertNotContains(daftar, reverse('pasien:ancillary_receive', args=[order.pk]))
        self.assertNotContains(daftar, 'Diterima ')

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
