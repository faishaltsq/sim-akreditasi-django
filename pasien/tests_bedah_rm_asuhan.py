"""Asuhan yang dicatat di Langkah 8 ikut rekam medis lengkap, dan tanda master belum ditinjau."""
from django.test import override_settings
from django.urls import reverse

from klinis.models import MasterDrp
from pasien.services import asuhan_ppa
from pasien.tests_bedah_asuhan_ppa import (
    AsuhanPpaFixture, data_farmasi, data_gizi, data_perawat, data_umum,
)
from pasien.tests_bedah_dokumen import teks
from pasien.tests_poli_workflow import TEST_STORAGES

JUDUL = 'Asuhan Terstruktur (Langkah 8)'


@override_settings(STORAGES=TEST_STORAGES)
class RmAsuhanLangkah8Test(AsuhanPpaFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.2', label='Efek terapi tidak optimal',
                                 sumber='uji', perlu_verifikasi=True)
        MasterDrp.objects.create(jenis='PENYEBAB', kode='C1.1', label='Obat tidak sesuai pedoman',
                                 sumber='uji', perlu_verifikasi=False)

    def setUp(self):
        super().setUp()
        # Cetak RM lengkap hanya ada setelah asesmen punya isian.
        self.isi_langkah_1_sampai_9()

    def cetak(self):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk]))
        self.assertEqual(res.status_code, 200)
        return ' '.join(teks(res.content).split())

    def test_catatan_tiap_profesi_tercetak_dengan_kode_dan_nama(self):
        self.simpan_asuhan('PERAWAT')
        self.simpan_asuhan('GIZI')
        self.simpan_asuhan('FARMASI', data_farmasi(isi={
            'masalah': 'P1.2', 'penyebab': 'C1.1', 'rencana': 'Konfirmasi DPJP uji'}))
        self.simpan_asuhan('FISIOTERAPI')
        isi = self.cetak()
        self.assertIn(JUDUL, isi)
        for kata in ('D.0077 Nyeri Akut', 'L.08066 Tingkat Nyeri', 'I.08238 Manajemen Nyeri',
                     'Asupan oral tidak adekuat berkaitan dengan nyeri ditandai dengan asupan 40 persen',
                     'P1.2 Efek terapi tidak optimal', 'C1.1 Obat tidak sesuai pedoman',
                     'Konfirmasi DPJP uji', 'Keterbatasan gerak', 'Latihan'):
            self.assertIn(kata, isi)

    def test_masalah_drp_dari_master_belum_ditinjau_diberi_tanda(self):
        self.simpan_asuhan('FARMASI', data_farmasi(isi={
            'masalah': 'P1.2', 'penyebab': 'C1.1', 'rencana': 'Konfirmasi DPJP uji'}))
        isi = self.cetak()
        self.assertIn('P1.2 Efek terapi tidak optimal (perlu verifikasi)', isi)
        self.assertNotIn('C1.1 Obat tidak sesuai pedoman (perlu verifikasi)', isi)

    def test_catatan_yang_ditarik_tidak_tercetak(self):
        catatan = self.simpan_asuhan('GIZI', data_gizi(etiologi='penyebab yang ditarik uji'))
        self.simpan_asuhan('PERAWAT', data_perawat())
        asuhan_ppa.hapus(self.visit_b, self.gizi_b, catatan.pk, 'Salah pasien uji')
        isi = self.cetak()
        self.assertIn('D.0077 Nyeri Akut', isi)
        self.assertNotIn('penyebab yang ditarik uji', isi)

    def test_isi_berkarakter_khusus_tercetak_apa_adanya(self):
        self.simpan_asuhan('FISIOTERAPI', data_umum(nama='Gerak <b>terbatas</b> & kaku'))
        self.assertIn('Gerak <b>terbatas</b> & kaku', self.cetak())

    def test_tanpa_catatan_tidak_ada_bagian_asuhan(self):
        self.assertNotIn('Asuhan Terstruktur', self.cetak())
