"""Task 4.3: panel asuhan terstruktur Langkah 9 Poli Bedah dan cetaknya di RM lengkap."""
import json
import re

from django.test import override_settings
from django.urls import reverse

from akreditasi.system_models import SystemConfig
from klinis.models import MasterDrp, MasterIdnt, SdkiDiagnosis, SikiIntervensi, SlkiLuaran
from pasien.models import IgdAssessmentWorkflow
from pasien.tests_bedah_asuhan import Master3S
from pasien.tests_bedah_dokumen import DokumenBedahBase, teks
from pasien.tests_poli_workflow import TEST_STORAGES

PES = ('Asupan oral tidak adekuat berkaitan dengan nyeri pasca operasi '
       'ditandai dengan asupan kurang dari 50 persen kebutuhan')


def rapat(isi):
    return re.sub(r'\s+', ' ', isi)


@override_settings(STORAGES=TEST_STORAGES)
class AsuhanUiBase(Master3S, DokumenBedahBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.buat_3s()
        cls.gizi_b = cls._account('gizi_bedah', 'NUTRISIONIS', cls.unit_b)
        cls.farmasi_b = cls._account('farmasi_bedah', 'APOTEKER', cls.unit_b)
        cls.kasir_b = cls._account('kasir_bedah', 'PEREKAM_MEDIS', cls.unit_b)

    def setUp(self):
        super().setUp()
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def url_master(self, visit=None):
        return reverse('pasien:poli_asuhan_master', args=[(visit or self.visit_b).pk])

    def buka9(self, user, visit=None):
        self.client.force_login(user)
        return self.client.get(
            reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]), {'step': 9})

    def master_gizi_farmasi(self):
        MasterIdnt.objects.create(kode='NI-1.2', domain='NI', label='Asupan oral tidak adekuat',
                                  sumber='uji', perlu_verifikasi=False)
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.2', label='Efek terapi tidak optimal',
                                 sumber='uji', perlu_verifikasi=True)
        MasterDrp.objects.create(jenis='PENYEBAB', kode='C1.1', label='Obat tidak sesuai pedoman',
                                 sumber='uji', perlu_verifikasi=False)

    def isi_asuhan(self):
        self.master_gizi_farmasi()
        self.simpan(9, {
            'asuhan_keperawatan': {'sdki_kode': 'D.0077', 'slki_kode': 'L.08066',
                                   'siki_kode': 'I.08238'},
            'asuhan_gizi': {'idnt_kode': 'NI-1.2', 'idnt_etiologi': 'nyeri pasca operasi',
                            'idnt_tanda_gejala': 'asupan kurang dari 50 persen kebutuhan'},
            'asuhan_farmasi': {'drp_masalah': 'P1.2', 'drp_penyebab': 'C1.1'},
            'sumber_isian': {'sdki_kode': 'MASTER', 'idnt_kode': 'MASTER'},
        })


class PanelTampilTest(AsuhanUiBase):
    def test_panel_tampil_di_langkah_9_bedah_dan_tidak_di_jantung(self):
        isi = self.buka9(self.dpjp_b).content.decode()
        self.assertIn('data-poli-asuhan', isi)
        for nama in ('asuhan_keperawatan.sdki_kode', 'asuhan_gizi.idnt_kode',
                     'asuhan_farmasi.drp_masalah'):
            self.assertEqual(isi.count(f'name="{nama}"'), 1, nama)
        self.client.force_login(self.dpjp_user)
        jantung = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]),
                                  {'step': 9}).content.decode()
        self.assertNotIn('data-poli-asuhan', jantung)
        self.assertNotIn('poli-asuhan.js', jantung)

    def test_petunjuk_gizi_bedah_diganti_jantung_tetap(self):
        self.client.force_login(self.dpjp_b)
        bedah = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]),
                                {'step': 8}).content.decode()
        self.assertIn('Master IDNT belum diisi', bedah)
        self.assertNotIn('Master IDNT belum tersedia', bedah)
        self.client.force_login(self.dpjp_user)
        jantung = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]),
                                  {'step': 8}).content.decode()
        self.assertIn('Master IDNT belum tersedia', jantung)

    def test_pilih_sdki_memunculkan_usulan_slki_siki(self):
        self.simpan(9, {'asuhan_keperawatan': {'sdki_kode': 'D.0077'}}, self.nurse_b)
        resp = self.buka9(self.nurse_b)
        usulan = resp.context['asuhan']['keperawatan']['usulan']
        self.assertEqual([x['kode'] for x in usulan['slki']], ['L.08066', 'L.08065'])
        self.assertEqual([x['kode'] for x in usulan['siki']], ['I.08238', 'I.08243'])
        isi = resp.content.decode()
        for kata in ('L.08066', 'Tingkat Nyeri', 'I.08238', 'Manajemen Nyeri'):
            self.assertIn(kata, isi)
        url = reverse('pasien:poli_asuhan_usulan', args=[self.visit_b.pk])
        data = self.client.get(url, {'sdki': 'D.0077'}).json()
        self.assertEqual([x['kode'] for x in data['siki']], ['I.08238', 'I.08243'])
        self.assertEqual(self.client.get(url, {'sdki': 'X.1'}).json()['sdki'], None)
        self.assertEqual(self.client.get(url).status_code, 400)
        self.client.force_login(self.kasir_b)
        self.assertEqual(self.client.get(url, {'sdki': 'D.0077'}).status_code, 403)

    def test_master_idnt_kosong_menampilkan_pesan_belum_diisi(self):
        isi = self.buka9(self.gizi_b).content.decode()
        self.assertIn('Master IDNT belum diisi', isi)
        self.assertIn('name="asuhan_gizi.idnt_kode"', isi)
        self.assertIn('Master DRP belum diisi', self.buka9(self.farmasi_b).content.decode())
        self.master_gizi_farmasi()
        isi = self.buka9(self.gizi_b).content.decode()
        self.assertNotIn('Master IDNT belum diisi', isi)
        self.assertNotIn('Master DRP belum diisi', self.buka9(self.farmasi_b).content.decode())

    def test_master_sdki_kosong_menampilkan_pesan_tanpa_isian_bebas(self):
        isi = self.buka9(self.nurse_b).content.decode()
        self.assertNotIn('Master SDKI belum diisi', isi)
        self.assertIn('name="asuhan_keperawatan.sdki_kode"', isi)
        SdkiDiagnosis.objects.all().delete()
        isi = self.buka9(self.nurse_b).content.decode()
        self.assertIn('Master SDKI belum diisi; hubungi admin untuk mengisi master SDKI/SLKI/SIKI.',
                      isi)
        self.assertNotIn('ketik kode', isi.split('data-poli-asuhan-grup="keperawatan"')[1]
                         .split('data-poli-asuhan-grup="gizi"')[0])
        for nama in ('sdki_kode', 'slki_kode', 'siki_kode'):
            self.assertNotIn(f'name="asuhan_keperawatan.{nama}"', isi)
            self.assertNotIn(f'data-poli-asuhan-cari="{nama}"', isi)
        # IDNT dan DRP tetap boleh manual.
        self.assertIn('name="asuhan_gizi.idnt_kode"', self.buka9(self.gizi_b).content.decode())

    def test_sdki_tanpa_pemetaan_tetap_menawarkan_pencarian_slki_siki(self):
        SdkiDiagnosis.objects.create(kode='D.0100', nama='Diagnosis Tanpa Pemetaan')
        self.simpan(9, {'asuhan_keperawatan': {'sdki_kode': 'D.0100'}}, self.nurse_b)
        resp = self.buka9(self.nurse_b)
        self.assertEqual(resp.context['asuhan']['keperawatan']['usulan']['slki'], [])
        isi = resp.content.decode()
        self.assertIn('data-poli-asuhan-cari="slki_kode"', isi)
        self.assertIn('data-poli-asuhan-cari="siki_kode"', isi)
        # Kotak cari tidak bernama: hanya select yang ikut terkirim.
        self.assertEqual(isi.count('name="asuhan_keperawatan.slki_kode"'), 1)

    def test_kelompok_milik_profesi_lain_hanya_baca_dengan_nama(self):
        self.isi_asuhan()
        isi = self.buka9(self.gizi_b).content.decode()
        self.assertIn('name="asuhan_gizi.idnt_kode"', isi)
        self.assertNotIn('name="asuhan_keperawatan.sdki_kode"', isi)
        self.assertNotIn('name="asuhan_farmasi.drp_masalah"', isi)
        for kata in ('D.0077', 'Nyeri Akut', 'Tingkat Nyeri', 'Manajemen Nyeri',
                     'P1.2', 'Efek terapi tidak optimal'):
            self.assertIn(kata, isi)
        # Hanya sumber isian milik profesi pengguna yang dikirim panel.
        self.assertIn('name="sumber_isian.idnt_kode"', isi)
        self.assertNotIn('name="sumber_isian.sdki_kode"', isi)
        self.assertNotIn('name="sumber_isian.drp_masalah"', isi)

    def test_perawat_hanya_memiliki_kontrol_keperawatan(self):
        isi = self.buka9(self.nurse_b).content.decode()
        self.assertIn('name="asuhan_keperawatan.sdki_kode"', isi)
        self.assertNotIn('name="asuhan_gizi.idnt_kode"', isi)
        self.assertIn('name="sumber_isian.sdki_kode"', isi)
        self.assertIn('name="sumber_isian.siki_kode"', isi)
        self.assertNotIn('name="sumber_isian.idnt_kode"', isi)

    def test_penanda_perlu_verifikasi_dan_status_ai(self):
        self.master_gizi_farmasi()
        resp = self.buka9(self.farmasi_b)
        self.assertEqual(resp.context['asuhan']['ai_aktif'], False)
        self.assertIn('data-ai-aktif="0"', resp.content.decode())
        jenis = {x['kode']: x['perlu_verifikasi']
                 for x in self.client.get(self.url_master(), {'jenis': 'drp_masalah'}).json()['hasil']}
        self.assertEqual(jenis, {'P1.2': True})


class EndpointMasterTest(AsuhanUiBase):
    def minta(self, user, **query):
        self.client.force_login(user)
        return self.client.get(self.url_master(), query)

    def test_membaca_master_terbatas_15_dan_hanya_aktif(self):
        for i in range(20):
            MasterIdnt.objects.create(kode=f'NI-{i}', domain='NI', label=f'Diagnosis gizi {i}',
                                      sumber='uji')
        MasterIdnt.objects.create(kode='NI-X', domain='NI', label='Nonaktif', sumber='uji',
                                  aktif=False)
        data = self.minta(self.gizi_b, jenis='idnt').json()
        self.assertEqual(len(data['hasil']), 15)
        self.assertNotIn('NI-X', [x['kode'] for x in data['hasil']])
        self.assertEqual(set(data['hasil'][0]), {'kode', 'label', 'perlu_verifikasi'})
        cari = self.minta(self.gizi_b, jenis='idnt', q='gizi 7').json()['hasil']
        self.assertEqual([x['kode'] for x in cari], ['NI-7'])

    def test_drp_dipisah_per_jenis(self):
        self.master_gizi_farmasi()
        masalah = self.minta(self.farmasi_b, jenis='drp_masalah').json()['hasil']
        penyebab = self.minta(self.farmasi_b, jenis='drp_penyebab').json()['hasil']
        self.assertEqual([x['kode'] for x in masalah], ['P1.2'])
        self.assertEqual([x['kode'] for x in penyebab], ['C1.1'])
        self.assertEqual(penyebab[0]['perlu_verifikasi'], False)

    def test_jenis_sdki_membaca_tabel_master_saja(self):
        SdkiDiagnosis.objects.create(kode='D.0001', nama='Bersihan Jalan Napas Tidak Efektif')
        data = self.minta(self.nurse_b, jenis='sdki').json()
        self.assertEqual(sorted(x['kode'] for x in data['hasil']), ['D.0001', 'D.0077'])
        self.assertFalse(data['master_kosong'])
        self.assertEqual(set(data['hasil'][0]), {'kode', 'label', 'perlu_verifikasi'})
        nama = self.minta(self.nurse_b, jenis='sdki', q='nyeri').json()['hasil']
        self.assertEqual([(x['kode'], x['label']) for x in nama], [('D.0077', 'Nyeri Akut')])
        kode = self.minta(self.nurse_b, jenis='sdki', q='D.0001').json()['hasil']
        self.assertEqual([x['kode'] for x in kode], ['D.0001'])
        # Kode hardcoded api_sdki yang tidak ada di tabel tidak muncul.
        self.assertEqual(self.minta(self.nurse_b, jenis='sdki', q='D.0008').json()['hasil'], [])

    def test_jenis_sdki_dibatasi_15_baris(self):
        for i in range(20):
            SdkiDiagnosis.objects.create(kode=f'D.9{i:03d}', nama=f'Diagnosis {i}')
        self.assertEqual(len(self.minta(self.nurse_b, jenis='sdki').json()['hasil']), 15)

    def test_jenis_sdki_kasir_403(self):
        self.assertEqual(self.minta(self.kasir_b, jenis='sdki').status_code, 403)

    def test_jenis_slki_siki_membaca_tabel_master_saja(self):
        SlkiLuaran.objects.create(kode='L.99999', nama='Luaran Tanpa Pemetaan')
        SikiIntervensi.objects.create(kode='I.99999', nama='Intervensi Tanpa Pemetaan')
        slki = self.minta(self.nurse_b, jenis='slki').json()
        self.assertEqual(sorted(x['kode'] for x in slki['hasil']), ['L.08065', 'L.08066', 'L.99999'])
        self.assertEqual(set(slki['hasil'][0]), {'kode', 'label', 'perlu_verifikasi'})
        siki = self.minta(self.nurse_b, jenis='siki', q='tanpa').json()['hasil']
        self.assertEqual([(x['kode'], x['label']) for x in siki],
                         [('I.99999', 'Intervensi Tanpa Pemetaan')])
        self.assertEqual([x['kode'] for x in self.minta(self.nurse_b, jenis='slki', q='L.080').json()['hasil']],
                         ['L.08065', 'L.08066'])
        self.assertEqual(self.minta(self.nurse_b, jenis='siki', q='L.080').json()['hasil'], [])

    def test_jenis_slki_siki_dibatasi_15_baris(self):
        for i in range(20):
            SlkiLuaran.objects.create(kode=f'L.9{i:04d}', nama=f'Luaran {i}')
            SikiIntervensi.objects.create(kode=f'I.9{i:04d}', nama=f'Intervensi {i}')
        for jenis in ('slki', 'siki'):
            self.assertEqual(len(self.minta(self.nurse_b, jenis=jenis).json()['hasil']), 15)

    def test_jenis_slki_siki_kasir_403(self):
        for jenis in ('slki', 'siki'):
            self.assertEqual(self.minta(self.kasir_b, jenis=jenis).status_code, 403)

    def test_master_sdki_kosong_daftar_kosong(self):
        SdkiDiagnosis.objects.all().delete()
        self.assertEqual(self.minta(self.nurse_b, jenis='sdki').json(),
                         {'hasil': [], 'master_kosong': True})

    def test_master_kosong_mengembalikan_daftar_kosong(self):
        self.assertEqual(self.minta(self.gizi_b, jenis='idnt').json(),
                         {'hasil': [], 'master_kosong': True})

    def test_endpoint_master_membaca_saja_dan_menghormati_hak_langkah_9(self):
        self.assertEqual(self.minta(self.kasir_b, jenis='idnt').status_code, 403)
        for user in (self.nurse_b, self.gizi_b, self.farmasi_b, self.dpjp_b):
            self.assertEqual(self.minta(user, jenis='idnt').status_code, 200)
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.post(self.url_master(), {'jenis': 'idnt'}).status_code, 405)
        self.assertEqual(self.minta(self.dpjp_b, jenis='aneh').status_code, 400)

    def test_dokter_tanpa_dpjp_aktif_ditolak(self):
        visit = self.visit_bedah('QA-BDH-NODPJP', dpjp=False)
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url_master(visit), {'jenis': 'idnt'}).status_code, 403)

    def test_kunjungan_jantung_404(self):
        self.client.force_login(self.dpjp_user)
        self.assertEqual(
            self.client.get(self.url_master(self.visit), {'jenis': 'idnt'}).status_code, 404)


class SimpanDariPanelTest(AsuhanUiBase):
    def kirim(self, user, fields):
        self.client.force_login(user)
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return self.client.post(
            reverse('pasien:poli_workflow_draft', args=[self.visit_b.pk, 9]),
            data=json.dumps({'fields': fields, 'version': wf.version if wf else 0}),
            content_type='application/json')

    def draf(self):
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b).draft_payload['9']

    def test_simpan_bentuk_panel_lalu_kosongkan_menghapus_sumber(self):
        res = self.kirim(self.nurse_b, {
            'asuhan_keperawatan': {'sdki_kode': 'D.0077', 'slki_kode': 'L.08066', 'siki_kode': ''},
            'sumber_isian': {'sdki_kode': 'MASTER', 'slki_kode': 'MASTER', 'siki_kode': ''}})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf()['sumber_isian'], {'sdki_kode': 'MASTER', 'slki_kode': 'MASTER'})
        res = self.kirim(self.nurse_b, {
            'asuhan_keperawatan': {'sdki_kode': 'D.0077', 'slki_kode': '', 'siki_kode': ''},
            'sumber_isian': {'sdki_kode': 'MASTER', 'slki_kode': '', 'siki_kode': ''}})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf()['sumber_isian'], {'sdki_kode': 'MASTER'})

    def test_simpan_slki_siki_di_luar_usulan_diterima(self):
        SdkiDiagnosis.objects.create(kode='D.0100', nama='Diagnosis Tanpa Pemetaan')
        SlkiLuaran.objects.create(kode='L.99999', nama='Luaran Tanpa Pemetaan')
        SikiIntervensi.objects.create(kode='I.99999', nama='Intervensi Tanpa Pemetaan')
        res = self.kirim(self.nurse_b, {
            'asuhan_keperawatan': {'sdki_kode': 'D.0100', 'slki_kode': 'L.99999',
                                   'siki_kode': 'I.99999'},
            'sumber_isian': {'sdki_kode': 'MASTER', 'slki_kode': 'MASTER', 'siki_kode': 'MASTER'}})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf()['asuhan_keperawatan']['slki_kode'], 'L.99999')
        self.assertEqual(self.draf()['sumber_isian']['siki_kode'], 'MASTER')
        # Nilai dan namanya tetap tampil saat panel dibuka kembali.
        isi = self.buka9(self.nurse_b).content.decode()
        self.assertIn('L.99999 - Luaran Tanpa Pemetaan', isi)
        self.assertIn('I.99999 - Intervensi Tanpa Pemetaan', isi)

    def test_simpan_gizi_tidak_menyentuh_sumber_perawat(self):
        self.isi_asuhan()
        res = self.kirim(self.gizi_b, {
            'asuhan_gizi': {'idnt_kode': 'NI-1.2', 'idnt_etiologi': 'nyeri pasca operasi',
                            'idnt_tanda_gejala': 'asupan kurang dari 50 persen kebutuhan'},
            'sumber_isian': {'idnt_kode': 'MASTER'}})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf()['sumber_isian'], {'sdki_kode': 'MASTER', 'idnt_kode': 'MASTER'})
        self.assertEqual(self.draf()['asuhan_gizi']['idnt_pes'], PES)


class RmLengkapAsuhanTest(AsuhanUiBase):
    URL = 'pasien:bedah_rm_lengkap_pdf'

    def cetak(self):
        self.client.force_login(self.dpjp_b)
        return rapat(teks(self.client.get(reverse(self.URL, args=[self.visit_b.pk])).content))

    def test_rm_lengkap_mencetak_asuhan_terstruktur_dengan_nama(self):
        self.isi_langkah_1_sampai_9()
        self.isi_asuhan()
        isi = self.cetak()
        self.assertIn('Asuhan Terstruktur', isi)
        for kata in ('D.0077', 'Nyeri Akut', 'L.08066', 'Tingkat Nyeri', 'I.08238',
                     'Manajemen Nyeri', 'NI-1.2', 'Asupan oral tidak adekuat',
                     'P1.2', 'Efek terapi tidak optimal', 'C1.1', 'Obat tidak sesuai pedoman'):
            self.assertIn(kata, isi)

    def test_pes_tampil_dalam_satu_kalimat_di_rm_lengkap(self):
        self.isi_langkah_1_sampai_9()
        self.isi_asuhan()
        self.assertIn(PES, self.cetak())

    def test_tanpa_asuhan_tidak_ada_bagian_asuhan_terstruktur(self):
        self.isi_langkah_1_sampai_9()
        self.assertNotIn('Asuhan Terstruktur', self.cetak())

    def test_kode_di_luar_master_dicetak_apa_adanya(self):
        self.isi_langkah_1_sampai_9()
        self.simpan(9, {'asuhan_gizi': {'idnt_kode': 'Risiko malnutrisi',
                                        'idnt_etiologi': 'a', 'idnt_tanda_gejala': 'b'}})
        isi = self.cetak()
        self.assertIn('Risiko malnutrisi', isi)
        self.assertIn('Risiko malnutrisi berkaitan dengan a ditandai dengan b', isi)
