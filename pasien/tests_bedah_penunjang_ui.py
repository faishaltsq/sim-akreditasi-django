"""Task 2.1/2.2: panel order penunjang Langkah 7 Poli Bedah (katalog, paket, order)."""
import json
import uuid

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang
from pasien.models import OrderPenunjang
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


class PenunjangBedahFixture(BedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for kode, nama in (('LAB-BDRS', 'Laboratorium'), ('RAD', 'Radiologi'),
                           ('PATOLOGI-MIKRO', 'Patologi'), ('POLI-JANTUNG', 'Poli Jantung'),
                           ('KSM-PD', 'KSM Penyakit Dalam')):
            UnitKerja.objects.get_or_create(code=kode, defaults={'name': nama, 'level': 3})
        cls.reviewer = cls._account('peninjau_bedah', 'DOKTER_SPESIALIS', cls.unit_b)
        call_command('seed_poli_bedah_penunjang', reviewer=cls.reviewer.username, verbosity=0)
        call_command('seed_poli_jantung_penunjang', reviewer=cls.reviewer.username, verbosity=0)

    def buka(self, user, visit, step=7):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})


@override_settings(STORAGES=TEST_STORAGES)
class PanelPenunjangBedahTest(PenunjangBedahFixture):
    def test_panel_bedah_memakai_awalan_katalog_dan_empat_paket(self):
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertContains(resp, 'data-poli-prefix="bedah-"')
        self.assertContains(resp, 'Order penunjang bedah')
        for nama in ('Paket Pra-Operasi Minor', 'Paket Pra-Operasi Mayor',
                     'Paket Evaluasi Benjolan / Tumor', 'Paket Nyeri Abdomen Akut'):
            self.assertContains(resp, nama)
        self.assertContains(resp, 'data-poli-bundle', count=4)

    def test_kategori_lapis_satu_empat_unit_dokumen(self):
        resp = self.buka(self.dpjp_b, self.visit_b)
        for label in ('Laboratorium', 'Radiologi &amp; Pencitraan', 'Patologi Anatomi &amp; Mikrobiologi',
                      'Penunjang Pra-Anestesi'):
            self.assertContains(resp, f'>{label}</option>')

    def test_kartu_ekg_tte_jantung_tidak_muncul_pada_bedah(self):
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertNotContains(resp, 'data-poli-kartu="ekg"')
        self.assertNotContains(resp, 'Ekokardiografi TTE')

    def test_perawat_melihat_paket_nonaktif(self):
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertContains(resp, 'data-poli-bundle', count=4)
        import re
        tombol = re.findall(r'<button[^>]*data-poli-bundle[^>]*>', resp.content.decode())
        self.assertEqual(len(tombol), 4)
        self.assertTrue(all('disabled' in t for t in tombol))

    def test_dokter_melihat_paket_aktif(self):
        import re
        resp = self.buka(self.dpjp_b, self.visit_b)
        tombol = re.findall(r'<button[^>]*data-poli-bundle[^>]*>', resp.content.decode())
        self.assertEqual(len(tombol), 4)
        self.assertFalse(any('disabled' in t for t in tombol))

    def test_panel_jantung_tidak_berubah(self):
        resp = self.buka(self.dpjp_user, self.visit)
        self.assertContains(resp, 'data-poli-prefix="kardio-"')
        self.assertContains(resp, 'data-poli-kartu="ekg"')
        self.assertNotContains(resp, 'data-poli-bundle')

    def _tabel_di_dalam_pembungkus(self, user, visit):
        OrderPenunjang.objects.create(
            kunjungan=visit, jenis='LAB', nama_pemeriksaan='Darah rutin', prioritas='RUTIN',
            status='DIPROSES', ordered_by=user)
        html = self.buka(user, visit).content.decode()
        awal = html.index('<div class="pj-table-scroll">')
        tabel = html.index('<table class="pj-penunjang__table">')
        self.assertLess(awal, tabel)
        self.assertLess(tabel, html.index('</table>', tabel))
        self.assertLess(html.index('</table>', tabel), html.index('</div>', html.index('</table>', tabel)) + 1)
        # Tidak ada penutup div di antara pembungkus dan tabel.
        self.assertNotIn('</div>', html[awal:tabel])

    def test_tabel_order_bedah_dibungkus_pj_table_scroll(self):
        self._tabel_di_dalam_pembungkus(self.dpjp_b, self.visit_b)

    def test_tabel_order_jantung_dibungkus_pj_table_scroll(self):
        self._tabel_di_dalam_pembungkus(self.dpjp_user, self.visit)

    def test_langkah_7_bedah_menampilkan_status_dan_interpretasi(self):
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertContains(resp, 'Status pemeriksaan radiologi')
        self.assertContains(resp, 'Interpretasi klinis patologi anatomi')
        self.assertContains(resp, 'Nomor sediaan PA')


@override_settings(STORAGES=TEST_STORAGES)
class KatalogBedahEndpointTest(PenunjangBedahFixture):
    def katalog(self, user, visit, parent=None):
        self.client.force_login(user)
        url = reverse('pasien:poli_penunjang_katalog', args=[visit.pk])
        return self.client.get(url, {'parent': parent} if parent else {})

    def test_cabang_bedah_hanya_empat_kategori_bedah(self):
        resp = self.katalog(self.dpjp_b, self.visit_b)
        self.assertEqual(resp.status_code, 200)
        kode = {row['kode'] for row in resp.json()['results']}
        self.assertEqual(kode, {'bedah-lab', 'bedah-rad', 'bedah-pa', 'bedah-anestesi'})

    def test_cabang_jantung_tidak_memuat_katalog_bedah(self):
        resp = self.katalog(self.dpjp_user, self.visit)
        kode = {row['kode'] for row in resp.json()['results']}
        self.assertTrue(kode)
        self.assertFalse(any(k.startswith('bedah-') for k in kode))

    def test_induk_katalog_jantung_ditolak_pada_kunjungan_bedah(self):
        induk = KategoriPenunjang.objects.get(kode='kardio-lab')
        self.assertEqual(self.katalog(self.dpjp_b, self.visit_b, induk.pk).status_code, 400)

    def test_induk_katalog_bedah_ditolak_pada_kunjungan_jantung(self):
        induk = KategoriPenunjang.objects.get(kode='bedah-lab')
        self.assertEqual(self.katalog(self.dpjp_user, self.visit, induk.pk).status_code, 400)

    def test_turun_tiga_tingkat_sampai_item(self):
        lab = KategoriPenunjang.objects.get(kode='bedah-lab')
        l2 = self.katalog(self.dpjp_b, self.visit_b, lab.pk).json()['results']
        self.assertEqual([r['kode'] for r in l2], ['bedah-lab-lis'])
        kelompok = self.katalog(self.dpjp_b, self.visit_b, l2[0]['id']).json()['results']
        self.assertEqual(len(kelompok), 3)
        item = self.katalog(self.dpjp_b, self.visit_b, kelompok[0]['id']).json()['results']
        self.assertIn('Darah Lengkap (CBC)', [r['nama'] for r in item])


@override_settings(STORAGES=TEST_STORAGES)
class OrderPaketBedahTest(PenunjangBedahFixture):
    def kirim(self, user, kodes, version=0):
        items = [{'item_id': ItemPenunjang.objects.get(kode=k).pk, 'prioritas': 'RUTIN',
                  'indication': 'Pra-operasi', 'preparation': {'specimen': 'darah'}}
                 for k in kodes]
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit_b.pk]),
            data=json.dumps({'operation': 'order_batch', 'fields': {'items': items},
                             'version': version, 'request_id': str(uuid.uuid4())}),
            content_type='application/json')

    def test_dokter_bedah_mengorder_paket_minor_ke_unit_lab(self):
        from klinis.services.poli_bedah_seed import kode_item_bundel
        resp = self.kirim(self.dpjp_b, kode_item_bundel('PRA_OPERASI_MINOR'))
        self.assertEqual(resp.status_code, 200, resp.content)
        orders = OrderPenunjang.objects.filter(kunjungan=self.visit_b)
        self.assertEqual(orders.count(), 5)
        self.assertEqual({o.destination.code for o in orders}, {'LAB-BDRS'})

    def test_perawat_tidak_dapat_mengirim_order(self):
        resp = self.kirim(self.nurse_b, ['bedah-hbsag'])
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertFalse(OrderPenunjang.objects.filter(kunjungan=self.visit_b).exists())
