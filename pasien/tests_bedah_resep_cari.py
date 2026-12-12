"""Task 4.5: pencarian produk e-resep Poli Bedah (hanya DPJP peresep, data produk dibuat di tes)."""
import json
import uuid
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse

from klinis.models import GenerikObat, KelasTerapiObat, ProdukFarmasi
from klinis.services.medication_catalogue import cari_produk
from pasien.models import IgdAssessmentWorkflow, PharmacyServiceGrant, ResepDetail
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

REGIMEN = {'schema_version': 1, 'frequency': 'FIXED', 'times_per_day': '2', 'dose': '1',
           'dose_unit': 'tablet', 'duration_days': '3', 'route': 'PO'}


@override_settings(STORAGES=TEST_STORAGES)
class CariProdukBase(BedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.kasir_b = cls._account('rekam_medis_cari', 'PEREKAM_MEDIS', cls.unit_b)
        cls.apoteker_b = cls._account('apoteker_cari', 'APOTEKER', cls.unit_b)
        cls.kelas = KelasTerapiObat.objects.create(kode='KELAS-CARI', nama='Kelas Cari Uji', kind='OBAT')
        cls.generik = GenerikObat.objects.create(
            kode='GEN-CARI', nama='Generik Cari Uji', kelas=cls.kelas, bentuk='TABLET',
            dispense_unit='tablet', conversion={})

    @classmethod
    def produk(cls, kode, nama=None, **kw):
        data = dict(kode=kode, nama=nama or f'Produk {kode}', generik=cls.generik, kind='OBAT',
                    active=True, source_version='FIXTURE-CARI', reviewed_by=cls.dpjp_b,
                    price=Decimal('1000'), allowed_routes=['PO'])
        data.update(kw)
        return ProdukFarmasi.objects.create(**data)

    def url(self, visit=None):
        return reverse('pasien:poli_resep_cari', args=[(visit or self.visit_b).pk])

    def cari(self, user, q='', visit=None):
        self.client.force_login(user)
        return self.client.get(self.url(visit), {'q': q})

    def buka9(self, user, visit):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]),
                               {'step': 9}).content.decode()


class CariProdukTest(CariProdukBase):
    def test_cari_produk_hanya_produk_layak(self):
        self.produk('LAYAK-1')
        self.produk('BELUM-REVIEW', reviewed_by=None)
        self.produk('NONAKTIF', active=False)
        self.produk('TANPA-SUMBER', source_version='')
        self.produk('BMHP-1', kind='BMHP')
        gen_off = GenerikObat.objects.create(kode='GEN-OFF', nama='Generik Off', kelas=self.kelas,
                                             bentuk='TABLET', dispense_unit='tablet', conversion={}, active=False)
        self.produk('GEN-NONAKTIF', generik=gen_off)
        kelas_off = KelasTerapiObat.objects.create(kode='KELAS-OFF', nama='Kelas Off', kind='OBAT', active=False)
        gen_k = GenerikObat.objects.create(kode='GEN-KOFF', nama='Generik K', kelas=kelas_off,
                                           bentuk='TABLET', dispense_unit='tablet', conversion={})
        self.produk('KELAS-NONAKTIF', generik=gen_k)
        kode = [p['kode'] for p in cari_produk('')]
        self.assertEqual(kode, ['LAYAK-1'])
        self.assertEqual([p['kode'] for p in cari_produk('', kind='BMHP')], ['BMHP-1'])

    def test_cari_produk_mencocokkan_kode_atau_nama_dan_batas_15(self):
        for i in range(20):
            self.produk(f'BATAS-{i:02d}', nama=f'Obat Massal {i}')
        self.produk('XYZ-9', nama='Nama Unik Kaliprat')
        self.assertEqual(len(cari_produk('Massal')), 15)
        self.assertEqual([p['kode'] for p in cari_produk('Massal')],
                         [f'BATAS-{i:02d}' for i in range(15)])
        self.assertEqual([p['kode'] for p in cari_produk('xyz')], ['XYZ-9'])
        self.assertEqual([p['kode'] for p in cari_produk('kaliprat')], ['XYZ-9'])
        self.assertEqual(len(cari_produk('Massal', batas=3)), 3)

    def test_medication_choices_produk_tetap_sama_setelah_helper_dibagi(self):
        from klinis.services.medication_catalogue import medication_choices
        self.produk('MC-1')
        self.produk('MC-NONAKTIF', active=False)
        self.produk('MC-BELUM', reviewed_by=None)
        hasil = medication_choices(self.dpjp_b, visit=self.visit_b, kind='OBAT',
                                   parent_id=self.generik.pk, level='product')
        self.assertEqual([r['kode'] for r in hasil['results']], ['MC-1'])

    def test_endpoint_hanya_dpjp_peresep(self):
        self.produk('EP-1', nama='Obat Endpoint')
        for user in (self.nurse_b, self.kasir_b):
            self.assertEqual(self.cari(user, 'Endpoint').status_code, 403)
        resp = self.cari(self.dpjp_b, 'Endpoint')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r['kode'] for r in resp.json()['results']], ['EP-1'])

    def test_q_kosong_atau_terlalu_panjang_tanpa_hasil(self):
        self.produk('EP-2')
        self.assertEqual(self.cari(self.dpjp_b, '').json(), {'results': []})
        self.assertEqual(self.cari(self.dpjp_b, 'E' * 201).json(), {'results': []})

    def test_endpoint_tanpa_dpjp_aktif_ditolak(self):
        visit = self.visit_bedah('QA-BDH-CARI-NODPJP', dpjp=False)
        self.assertEqual(self.cari(self.dpjp_b, 'x', visit).status_code, 403)

    def test_endpoint_poli_jantung_404(self):
        self.assertEqual(self.cari(self.dpjp_user, 'x', self.visit).status_code, 404)

    def test_endpoint_hanya_get(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.post(self.url(), {'q': 'x'}).status_code, 405)

    def test_hasil_membawa_flags_untuk_lencana(self):
        self.produk('FLAG-1', nama='Obat Berflag', flags=['HIGH_ALERT'])
        hasil = self.cari(self.dpjp_b, 'Berflag').json()['results']
        self.assertEqual(len(hasil), 1)
        self.assertIn('HIGH_ALERT', hasil[0]['flags'])
        self.assertEqual(hasil[0]['unit'], 'tablet')


class LayarCariTest(CariProdukBase):
    def test_kotak_cari_tampil_di_bedah_untuk_dpjp_saja(self):
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertIn('data-poli-rx-cari', isi)
        self.assertIn('data-poli-rx-cari-hasil', isi)
        self.assertIn(self.url(), isi)
        isi_perawat = self.buka9(self.nurse_b, self.visit_b)
        self.assertNotIn('data-poli-rx-cari', isi_perawat)

    def test_jantung_tidak_berubah(self):
        isi = self.buka9(self.dpjp_user, self.visit)
        self.assertNotIn('data-poli-rx-cari', isi)
        self.assertIn('Pintasan GDMT', isi)

    def test_draf_dari_produk_hasil_cari_tersimpan(self):
        self.produk('SIMPAN-1', nama='Obat Simpan')
        hasil = self.cari(self.dpjp_b, 'Simpan').json()['results']
        self.assertEqual(len(hasil), 1)
        PharmacyServiceGrant.objects.get_or_create(user=self.apoteker_b, unit=self.unit_b)
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        resp = self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit_b.pk]),
            json.dumps({'operation': 'prescription_save', 'version': wf.version if wf else 0,
                        'request_id': str(uuid.uuid4()),
                        'fields': {'serving_unit_id': self.unit_b.pk, 'lines': [
                            {'product_id': hasil[0]['id'], 'kind': 'OBAT', 'regimen': dict(REGIMEN)}]}}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 200, resp.content)
        detail = ResepDetail.objects.get(resep_id=resp.json()['prescription_id'])
        self.assertEqual(detail.product_snapshot['kode'], 'SIMPAN-1')

    def test_js_cari_memakai_textcontent_dan_makerow(self):
        from pathlib import Path
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / 'static/js/poli-prescription.js').read_text(encoding='utf-8')
        self.assertIn('data-poli-rx-cari', js)
        bagian = js[js.index('data-poli-rx-cari'):]
        cari = bagian.split('function collectLines')[0]
        self.assertIn('pilihProduk(', cari)
        self.assertIn('rowsBody.appendChild(makeRow(product))', js)
        self.assertIn('textContent', cari)
        self.assertNotIn('innerHTML', cari)
