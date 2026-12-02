"""Temuan uji produksi 2 Desember 2026: kirim e-resep poli gagal tanpa alasan.

Produk bertanda risiko (mis. LASA) menimbulkan temuan yang wajib dikonfirmasi
beralasan, tetapi komposer poli selalu mengirim daftar konfirmasi kosong dan
galat domain tertutup pesan generik. Tes ini menyatakan perilaku yang dapat
diamati: isi ``error`` JSON dan kolom konfirmasi pada halaman.
"""
import json
import uuid

from django.test import override_settings
from django.urls import reverse

from pasien.models import ResepElektronik
from pasien.tests_poli_langkah8_f5 import Langkah8Fixture, catalogue_product
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.models import PharmacyServiceGrant

REGIMEN = {'schema_version': 1, 'frequency': 'FIXED', 'times_per_day': '1', 'dose': '1',
           'dose_unit': 'tablet', 'duration_days': '30', 'route': 'PO'}


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class KonfirmasiRisikoResepPoliTest(Langkah8Fixture):
    def setUp(self):
        self.save(1, {'penjamin': 'UMUM'})
        PharmacyServiceGrant.objects.get_or_create(user=self.pharmacist, unit=self.unit)
        self.visit.skrining_alergi_status = 'TIDAK_ADA'
        self.visit.save(update_fields=['skrining_alergi_status'])
        self.produk = catalogue_product(
            kode='KARD-LASA', generik_nama='Captopril 25 mg', kelas_kode='kardio-uji', user=self.dpjp_user,
        )
        self.produk.flags = ['LASA']
        self.produk.save(update_fields=['flags'])
        self.client.force_login(self.dpjp_user)

    def _aksi(self, operation, fields):
        versi = self.workflow_for(self.visit).version
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            json.dumps({'operation': operation, 'fields': fields, 'version': versi,
                        'request_id': str(uuid.uuid4())}),
            content_type='application/json',
        )

    def _simpan_draf(self, regimen=None):
        return self._aksi('prescription_save', {
            'serving_unit_id': self.unit.pk,
            'lines': [{'product_id': self.produk.pk, 'kind': 'OBAT', 'regimen': regimen or dict(REGIMEN)}],
        })

    def test_rute_tidak_sesuai_dijelaskan_bukan_pesan_generik(self):
        res = self._simpan_draf(dict(REGIMEN, route='oral'))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['error'], 'Rute tidak sesuai sediaan produk.')

    def test_payload_rusak_tetap_pesan_generik(self):
        res = self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            '{bukan json', content_type='application/json',
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['error'], 'Payload aksi tidak valid.')

    def test_kirim_tanpa_konfirmasi_menyebut_risiko_yang_perlu_dikonfirmasi(self):
        rx_id = self._simpan_draf().json()['prescription_id']
        res = self._aksi('prescription_submit', {'prescription_id': rx_id, 'acknowledgements': []})
        self.assertEqual(res.status_code, 400)
        self.assertIn('LASA', res.json()['error'])
        self.assertIn('Konfirmasi beralasan diperlukan', res.json()['error'])
        self.assertEqual(ResepElektronik.objects.get(pk=rx_id).status, 'DRAFT')

    def test_kirim_dengan_konfirmasi_beralasan_berhasil(self):
        rx_id = self._simpan_draf().json()['prescription_id']
        res = self._aksi('prescription_submit', {
            'prescription_id': rx_id,
            'acknowledgements': [{'code': 'RISK_LASA', 'reason': 'Nama obat sudah diperiksa ulang.'}],
        })
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(ResepElektronik.objects.get(pk=rx_id).status, 'DIKIRIM')

    def test_halaman_menampilkan_kolom_konfirmasi_untuk_temuan_yang_perlu_ditinjau(self):
        self._simpan_draf()
        html = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=9').content.decode()
        self.assertIn('data-poli-rx-ack="RISK_LASA"', html)
        self.assertIn('Alasan konfirmasi', html)

    def test_halaman_tanpa_temuan_tidak_menampilkan_kolom_konfirmasi(self):
        self.produk.flags = []
        self.produk.save(update_fields=['flags'])
        self._simpan_draf()
        html = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=9').content.decode()
        self.assertNotIn('data-poli-rx-ack=', html)
