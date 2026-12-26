"""Pembenaran Langkah 7: seed di atas katalog lama, estimasi tarif, dan brosur penunjang."""
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang, TarifPenunjang
from klinis.services import poli_bedah_seed
from pasien.models import IgdAssessmentWorkflow, OrderPenunjang
from pasien.services import brosur_penunjang
from pasien.services.penunjang_billing import tarif_aktif
from pasien.services.penunjang_orders import order_batch
from pasien.services.penunjang_results import record_result
from pasien.services.poli_penunjang import estimasi_item, estimasi_massal
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

TEKS_BPJS = 'Paket klaim INA-CBG, tarif riil dicatat sebagai shadow billing'
TEKS_KASIR = 'Tagihan kasir pasien'
BAGIAN = ('definisi', 'tujuan', 'manfaat', 'persiapan', 'prosedur', 'risiko')


def _item(kode):
    return ItemPenunjang.objects.get(kode=kode)


def _tarif(item, penjamin, nominal, jasa=None, alat=None):
    return TarifPenunjang.objects.create(
        item=item, penjamin=penjamin, nominal=Decimal(nominal),
        jasa_tindakan=None if jasa is None else Decimal(jasa),
        biaya_alat=None if alat is None else Decimal(alat),
        valid_from=timezone.localdate() - timedelta(days=1))


def _katalog_lama():
    """Potongan katalog v2.3 dengan nama kelompok lama."""
    def item(kode, nama, jenis='LAB'):
        return {'kode': 'bedah-' + kode, 'nama': nama, 'jenis_order': jenis,
                'preparation_schema': {'required': []}}

    def node(kode, nama, **lain):
        return dict({'kode': 'bedah-' + kode, 'nama': nama}, **lain)

    return {'source_version': 'SPEC-LAMA', 'source_note': 'lama', 'tingkat': [
        node('lab', 'Laboratorium', children=[node('lab-lis', 'Routing ke LIS', unit='LAB', children=[
            node('lab-hemostasis', 'Hemostasis', items=[item('pt-aptt-inr', 'PT / APTT / INR')]),
            node('lab-imunoserologi', 'Imunoserologi lama', items=[item('crp', 'CRP')]),
        ])]),
        node('rad', 'Radiologi & Pencitraan', children=[node('rad-ris', 'Routing ke RIS/PACS', unit='RAD', children=[
            node('rad-ct', 'CT-Scan (Non-Kontras / Kontras)',
                 items=[item('ct-scan-non-kontras', 'CT-Scan Non-Kontras', 'RADIOLOGI')]),
            node('rad-usg', 'Ultrasonografi (USG)', items=[item('usg-abdomen', 'USG Abdomen', 'RADIOLOGI')]),
        ])]),
    ]}


class _Dasar(PenunjangBedahFixture):
    def katalog(self, user, visit, parent=None):
        self.client.force_login(user)
        url = reverse('pasien:poli_penunjang_katalog', args=[visit.pk])
        return self.client.get(url, {'parent': parent} if parent else {})

    def isi_kelompok(self, kode):
        kelompok = KategoriPenunjang.objects.get(kode=kode)
        return self.katalog(self.dpjp_b, self.visit_b, kelompok.pk)


@override_settings(STORAGES=TEST_STORAGES)
class SeedDiAtasKatalogLamaTest(_Dasar):
    def setUp(self):
        # Buang katalog baru milik fixture, lalu muat potongan lama.
        ItemPenunjang.objects.filter(kode__startswith='bedah-').delete()
        for level in (3, 2, 1):
            KategoriPenunjang.objects.filter(kode__startswith='bedah-', level=level).delete()
        with mock.patch.multiple(poli_bedah_seed, katalog=_katalog_lama,
                                 ITEM_PENSIUN=(), KELOMPOK_PENSIUN=()):
            self.seed()

    def seed(self):
        call_command('seed_poli_bedah_penunjang', reviewer=self.reviewer.username, verbosity=0)

    def order(self, *kodes):
        workflow = IgdAssessmentWorkflow.objects.get_or_create(
            kunjungan=self.visit_b, defaults={'service_line': 'RAJAL_BEDAH'})[0]
        data = {'items': [{'item_id': _item(k).pk, 'prioritas': 'RUTIN', 'indication': 'Pra-operasi',
                           'preparation': {}} for k in kodes]}
        return order_batch(self.visit_b, workflow, self.dpjp_b, data)['order_ids']

    def test_endpoint_katalog_lama_menyertakan_lapis_dan_estimasi(self):
        akar = self.katalog(self.dpjp_b, self.visit_b).json()['results']
        self.assertEqual({r['kode']: r['lapis'] for r in akar}, {'bedah-lab': 1, 'bedah-rad': 2})
        item = self.isi_kelompok('bedah-lab-hemostasis').json()['results']
        self.assertEqual([r['lapis'] for r in item], [1])
        self.assertIsNone(item[0]['estimasi']['nominal'])
        kelompok = self.isi_kelompok('bedah-rad-ris').json()['results']
        self.assertEqual({r['lapis'] for r in kelompok}, {2})

    def test_item_dan_order_lama_tetap_dipakai_tanpa_duplikat(self):
        lama = _item('bedah-pt-aptt-inr')
        order_id = self.order('bedah-pt-aptt-inr')[0]
        self.seed()
        self.assertEqual(ItemPenunjang.objects.filter(kode='bedah-pt-aptt-inr').count(), 1)
        self.assertEqual(OrderPenunjang.objects.get(pk=order_id).catalogue_item_id, lama.pk)
        baru = _item('bedah-pt-aptt-inr')
        self.assertEqual(baru.pk, lama.pk)
        self.assertEqual(baru.group.kode, 'bedah-lab-hematologi')
        self.assertEqual(_item('bedah-usg-abdomen').nama, 'USG Abdomen Atas-Bawah')

    def test_yang_tidak_dipakai_lagi_menjadi_tidak_aktif(self):
        self.seed()
        for kode in ('bedah-crp', 'bedah-ct-scan-non-kontras'):
            self.assertFalse(_item(kode).active, kode)
        for kode in ('bedah-lab-hemostasis', 'bedah-rad-ct'):
            self.assertFalse(KategoriPenunjang.objects.get(kode=kode).active, kode)

    def test_order_item_yang_dinonaktifkan_tetap_tampil_dan_bisa_diisi(self):
        order = OrderPenunjang.objects.get(pk=self.order('bedah-crp')[0])
        self.seed()
        self.assertContains(self.buka(self.dpjp_b, self.visit_b), order.nama_pemeriksaan)
        analis = self._account('analis_brosur', 'ANALIS_LAB', UnitKerja.objects.get(code='LAB-BDRS'))
        record_result(order.pk, analis, {
            'status': 'SELESAI', 'hasil_pemeriksaan': 'Negatif', 'interpretasi': 'Normal'})
        order.refresh_from_db()
        self.assertEqual(order.status, 'SELESAI')

    def test_seed_tidak_mencabut_consent(self):
        ItemPenunjang.objects.filter(kode='bedah-usg-abdomen').update(butuh_consent=True)
        self.seed()
        self.seed()
        self.assertTrue(_item('bedah-usg-abdomen').butuh_consent)


@override_settings(STORAGES=TEST_STORAGES)
class EstimasiTest(_Dasar):
    def test_dengan_komponen(self):
        item = _item('bedah-gds')
        _tarif(item, 'UMUM', '50000', '20000', '30000')
        self.assertEqual(estimasi_item(item, 'UMUM'), {
            'nominal': Decimal('50000'), 'jasa': Decimal('20000'), 'alat': Decimal('30000'),
            'pembebanan': TEKS_KASIR})

    def test_tanpa_komponen(self):
        item = _item('bedah-gds')
        _tarif(item, 'UMUM', '50000')
        hasil = estimasi_item(item, 'ASURANSI')
        self.assertEqual((hasil['nominal'], hasil['jasa'], hasil['alat']), (Decimal('50000'), None, None))
        self.assertEqual(hasil['pembebanan'], TEKS_KASIR)

    def test_tanpa_tarif(self):
        hasil = estimasi_item(_item('bedah-gds'), 'BPJS')
        self.assertEqual(hasil, {'nominal': None, 'jasa': None, 'alat': None, 'pembebanan': TEKS_BPJS})

    def test_memilih_baris_yang_sama_dengan_tagihan(self):
        item, lain = _item('bedah-gds'), _item('bedah-ureum')
        _tarif(item, 'UMUM', '50000')
        _tarif(item, 'BPJS', '40000')
        _tarif(lain, 'UMUM', '70000')
        TarifPenunjang.objects.create(item=item, penjamin='BPJS', nominal=Decimal('99000'),
                                      valid_from=timezone.localdate() + timedelta(days=5))
        hasil = estimasi_massal([item.pk, lain.pk], 'BPJS')
        for obj in (item, lain):
            self.assertEqual(hasil[obj.pk]['nominal'], tarif_aktif(obj, 'BPJS').nominal)
        self.assertEqual(hasil[item.pk]['nominal'], Decimal('40000'))

    def test_endpoint_memakai_penjamin_kunjungan(self):
        item = _item('bedah-gds')
        _tarif(item, 'UMUM', '50000', '20000', '30000')
        self.visit_b.penjamin = 'BPJS'
        self.visit_b.save(update_fields=['penjamin'])
        baris = {r['kode']: r for r in self.isi_kelompok('bedah-lab-kimia').json()['results']}
        self.assertEqual(Decimal(baris['bedah-gds']['estimasi']['nominal']), Decimal('50000'))
        self.assertEqual(baris['bedah-gds']['estimasi']['pembebanan'], TEKS_BPJS)
        self.assertIsNone(baris['bedah-ureum']['estimasi']['nominal'])
        self.assertEqual(baris['bedah-gds']['lapis'], 1)

    def test_jumlah_query_tidak_bertambah_dengan_jumlah_item(self):
        def jumlah():
            kelompok = KategoriPenunjang.objects.get(kode='bedah-lab-kimia')
            self.client.force_login(self.dpjp_b)
            url = reverse('pasien:poli_penunjang_katalog', args=[self.visit_b.pk])
            self.client.get(url, {'parent': kelompok.pk})
            with CaptureQueriesContext(connection) as q:
                resp = self.client.get(url, {'parent': kelompok.pk})
            return len(q), len(resp.json()['results'])

        for item in ItemPenunjang.objects.filter(group__kode='bedah-lab-kimia'):
            _tarif(item, 'UMUM', '1000')
        banyak = jumlah()
        ItemPenunjang.objects.filter(group__kode='bedah-lab-kimia').exclude(kode='bedah-gds').update(active=False)
        satu = jumlah()
        self.assertEqual((satu[1], banyak[1] > 5), (1, True))
        self.assertEqual(satu[0], banyak[0])


@override_settings(STORAGES=TEST_STORAGES)
class TujuanKonsultasiTest(_Dasar):
    def test_konsultasi_dikirim_ke_unitnya_dan_terlihat_di_daftar_kerja(self):
        for kode, unit in (('bedah-konsultasi-penyakit-dalam', 'KSM-PD'),
                           ('bedah-konsultasi-jantung', 'POLI-JANTUNG')):
            self.assertEqual(_item(kode).destination.code, unit)
        dokter_pd = self._account('dokter_ksm_pd', 'DOKTER_SPESIALIS', UnitKerja.objects.get(code='KSM-PD'))
        workflow = IgdAssessmentWorkflow.objects.get_or_create(
            kunjungan=self.visit_b, defaults={'service_line': 'RAJAL_BEDAH'})[0]
        order_batch(self.visit_b, workflow, self.dpjp_b, {'items': [{
            'item_id': _item('bedah-konsultasi-penyakit-dalam').pk, 'prioritas': 'RUTIN',
            'indication': 'Konsul pra-operasi', 'preparation': {}}]})
        self.client.force_login(dokter_pd)
        resp = self.client.get(reverse('pasien:ancillary_worklist'), {'jenis': 'LAINNYA'})
        self.assertContains(resp, 'Konsultasi Penyakit Dalam')


@override_settings(STORAGES=TEST_STORAGES)
class BrosurTest(_Dasar):
    def buka_brosur(self, user, visit, *items):
        self.client.force_login(user)
        url = reverse('pasien:poli_brosur_penunjang', args=[visit.pk])
        return self.client.get(url, {'item': [i if isinstance(i, str) else i.pk for i in items]})

    def test_setiap_item_aktif_punya_tujuh_bagian_tanpa_angka_karangan(self):
        for item in ItemPenunjang.objects.filter(kode__startswith='bedah-', active=True):
            with self.subTest(item.kode):
                teks = brosur_penunjang.isi(item, 'UMUM')
                self.assertEqual(set(teks), {*BAGIAN, 'estimasi'})
                for kunci in BAGIAN:
                    self.assertTrue(teks[kunci].strip(), kunci)
                    self.assertNotIn('—', teks[kunci])
                    self.assertIsNone(re.search(r'\d+\s*(jam|menit|hari|%)', teks[kunci]), kunci)
                self.assertEqual(teks['definisi'].startswith('Pemeriksaan penunjang'), False)

    def test_pengecualian_per_item(self):
        def persiapan(kode):
            return brosur_penunjang.isi(_item(kode), 'UMUM')['persiapan'].lower()

        self.assertIn('puasa', persiapan('bedah-gdp'))
        self.assertIn('petunjuk petugas laboratorium', persiapan('bedah-gdp'))
        self.assertNotIn('puasa', persiapan('bedah-gds'))
        self.assertIn('tahan', persiapan('bedah-usg-abdomen'))
        self.assertIn('kontras', persiapan('bedah-ct-abdomen-kontras'))
        self.assertNotIn('riwayat alergi', persiapan('bedah-ct-abdomen'))
        self.assertIn('pengencer darah', persiapan('bedah-fnab'))
        self.assertIn('pengencer darah', persiapan('bedah-histopatologi-kecil'))

    def test_barium_tidak_memakai_risiko_kontras_suntik(self):
        def semua(kode):
            teks = brosur_penunjang.isi(_item(kode), 'UMUM')
            return ' '.join(teks[k] for k in BAGIAN).lower()

        for kode in ('bedah-barium-enema', 'bedah-appendicogram'):
            with self.subTest(kode):
                teks = semua(kode)
                for dilarang in ('ginjal', 'hangat'):
                    self.assertNotIn(dilarang, teks)
                for wajib in ('barium', 'pencahar', 'nyeri perut hebat', 'bocor', 'hamil', 'pucat',
                              'sembelit', 'sesuai petunjuk petugas', 'perdarahan'):
                    self.assertIn(wajib, teks)
        self.assertIn('datang kembali', semua('bedah-appendicogram'))
        self.assertIn('cedera pada usus', semua('bedah-barium-enema'))
        self.assertNotIn('cedera pada usus', semua('bedah-appendicogram'))
        self.assertIn('ginjal', semua('bedah-ivp'))
        self.assertIn('hangat', semua('bedah-ivp'))

    def test_ivp_kontras_ke_pembuluh_darah_untuk_saluran_kemih(self):
        teks = brosur_penunjang.isi(_item('bedah-ivp'), 'UMUM')
        semua = ' '.join(teks[k] for k in BAGIAN).lower()
        for wajib in ('pembuluh darah', 'saluran kemih'):
            self.assertIn(wajib, semua)
        for dilarang in ('mulut', 'dubur', 'saluran cerna', 'kembung'):
            self.assertNotIn(dilarang, semua)

    def test_usg_ct_dan_jaringan(self):
        usg = brosur_penunjang.isi(_item('bedah-usg-abdomen'), 'UMUM')['persiapan'].lower()
        self.assertIn('air putih', usg)
        self.assertIn('puasa makanan', usg)
        for kode in ('bedah-ct-abdomen', 'bedah-ct-kepala-kontras'):
            self.assertIn('kehamilan', brosur_penunjang.isi(_item(kode), 'UMUM')['risiko'])
        for kode in ('bedah-fnab', 'bedah-histopatologi-besar'):
            self.assertIn('pemeriksaan lanjutan', brosur_penunjang.isi(_item(kode), 'UMUM')['risiko'])

    def test_pembebanan_bpjs_pada_brosur_memakai_bahasa_pasien(self):
        self.visit_b.penjamin = 'BPJS'
        self.visit_b.save(update_fields=['penjamin'])
        resp = self.buka_brosur(self.dpjp_b, self.visit_b, _item('bedah-gds'))
        self.assertContains(
            resp, 'Termasuk paket klaim BPJS. Angka ini tarif rumah sakit sebagai informasi.')
        self.assertNotContains(resp, 'shadow')
        self.assertEqual(estimasi_item(_item('bedah-gds'), 'BPJS')['pembebanan'], TEKS_BPJS)

    def test_halaman_memuat_bagian_estimasi_dan_tanda_tinjauan(self):
        gds, ureum = _item('bedah-gds'), _item('bedah-ureum')
        _tarif(gds, 'UMUM', '50000')
        resp = self.buka_brosur(self.nurse_b, self.visit_b, gds, ureum)
        self.assertEqual(resp.status_code, 200)
        for judul in ('Definisi', 'Tujuan', 'Manfaat', 'Persiapan', 'Prosedur', 'Risiko', 'Estimasi Biaya'):
            self.assertContains(resp, judul)
        self.assertContains(resp, gds.nama)
        self.assertContains(resp, ureum.nama)
        self.assertContains(resp, 'Rp 50.000')
        self.assertContains(resp, 'belum ditetapkan')
        self.assertContains(resp, TEKS_KASIR)
        self.assertContains(resp, 'Isi brosur ini perlu ditinjau klinisi sebelum dipakai resmi.')
        self.assertContains(resp, self.visit_b.pasien.no_rm)
        self.assertNotContains(resp, 'Diagnos')

    def test_tanda_hilang_setelah_ditinjau(self):
        with mock.patch.object(brosur_penunjang, 'TERTINJAU', True):
            resp = self.buka_brosur(self.dpjp_b, self.visit_b, _item('bedah-gds'))
        self.assertNotContains(resp, 'perlu ditinjau klinisi')

    def test_item_di_luar_katalog_bedah_atau_tidak_sah_404(self):
        jantung = ItemPenunjang.objects.filter(kode__startswith='kardio-').first()
        gds = _item('bedah-gds')
        for items in ((jantung,), (gds, jantung), ('abc',), ('999999',), ()):
            with self.subTest(items=items):
                self.assertEqual(self.buka_brosur(self.dpjp_b, self.visit_b, *items).status_code, 404)

    def test_kunjungan_unit_lain_ditolak(self):
        gds = _item('bedah-gds')
        self.assertEqual(self.buka_brosur(self.dpjp_user, self.visit, gds).status_code, 404)
        self.assertEqual(self.buka_brosur(self.dpjp_user, self.visit_b, gds).status_code, 403)

    def test_hanya_get_dan_wajib_login(self):
        url = reverse('pasien:poli_brosur_penunjang', args=[self.visit_b.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.post(url).status_code, 405)
