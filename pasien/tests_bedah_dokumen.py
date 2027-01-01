"""Task 6.2: tujuh dokumen PDF Poli Bedah, cetak RM lengkap, hak akses cetak, dan indeks bukti EP."""
from io import BytesIO
from unittest import mock

from django.test import override_settings
from django.urls import NoReverseMatch, reverse
from pypdf import PdfReader

from akreditasi.models import Category, Framework, RumahSakitProfile, StandardItem
from klinis.models import AturanEpAsesmen
from pasien.models import DischargeRecord, Pasien
from pasien.services import bedah_dokumen
from pasien.tests_bedah_step10 import LANGKAH10, Langkah10Bedah
from pasien.tests_poli_workflow import TEST_STORAGES

KODE_TUJUH = ('SURAT_KONTROL', 'DISPOSISI_RANAP', 'RUJUKAN_EKSTERNAL', 'RESUME',
              'PENGANTAR_RANAP', 'ASESMEN_PRA_BEDAH', 'PENGANTAR_OPERASI')


def teks(data):
    return '\n'.join(h.extract_text() or '' for h in PdfReader(BytesIO(data)).pages)


@override_settings(STORAGES=TEST_STORAGES)
class DokumenBedahBase(Langkah10Bedah):
    def setUp(self):
        super().setUp()
        RumahSakitProfile.objects.all().delete()
        self.rs = RumahSakitProfile.objects.create(
            name='RS Contoh Uji Bedah', alamat='Jl. Contoh No. 1', kota='Kota Uji', telepon='021-000000')
        self.client.force_login(self.dpjp_b)

    def url_pdf(self, kode, visit=None):
        return reverse('pasien:bedah_dokumen_pdf', args=[(visit or self.visit_b).pk, kode])

    def siapkan_ranap(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP')
        self.simpan10({**LANGKAH10, 'kondisi_akhir_bedah': 'MEMBURUK_IGD',
                       'respons_tindakan_bedah': 'PERLU_INTERVENSI', 'disposisi_bedah': 'RAWAT_INAP'})

    def siapkan_rujuk(self):
        self.isi_langkah_1_sampai_9(rencana='RUJUK_EKSTERNAL')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_KELUAR',
                       'disposisi_rs_tujuan': 'RS Rujukan Contoh',
                       'disposisi_alasan': 'Butuh fasilitas ICU.',
                       'disposisi_stabilisasi': 'Hemodinamik stabil.'})


class RegistriDokumenTest(DokumenBedahBase):
    def test_tujuh_dokumen_terdaftar_dan_dua_acuan_tidak(self):
        kode = tuple(d['kode'] for d in bedah_dokumen.DOKUMEN_BEDAH)
        self.assertEqual(kode, KODE_TUJUH)
        for acuan in ('TRIASE_RED_FLAGS', 'SOP_CITO'):
            self.assertNotIn(acuan, kode)

    def test_setiap_dokumen_punya_url(self):
        self.isi_langkah_1_sampai_9()
        daftar = bedah_dokumen.daftar_dokumen(self.visit_b, None)
        self.assertEqual([d['kode'] for d in daftar], list(KODE_TUJUH))
        for d in daftar:
            self.assertTrue(d['url'].startswith('/'), d)

    def test_ketersediaan_mengikuti_disposisi(self):
        self.siapkan_ranap()
        wf = self.workflow()
        ada = {d['kode']: d['tersedia'] for d in bedah_dokumen.daftar_dokumen(self.visit_b, wf)}
        self.assertTrue(ada['DISPOSISI_RANAP'])
        self.assertTrue(ada['PENGANTAR_RANAP'])
        self.assertTrue(ada['ASESMEN_PRA_BEDAH'])
        self.assertFalse(ada['RUJUKAN_EKSTERNAL'])
        self.assertFalse(ada['PENGANTAR_OPERASI'])

    def workflow(self):
        from pasien.models import IgdAssessmentWorkflow
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)


class PdfBaruTest(DokumenBedahBase):
    def test_disposisi_ranap_pdf_memuat_identitas_dan_profil_rs(self):
        self.siapkan_ranap()
        res = self.client.get(self.url_pdf('DISPOSISI_RANAP'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        isi = teks(res.content)
        for kata in ('DISPOSISI RAWAT INAP', 'Pasien Uji Bedah', 'QA-POLI-BEDAH',
                     'RS Contoh Uji Bedah', 'Jl. Contoh No. 1', 'Hernia inguinalis'):
            self.assertIn(kata, isi)
        self.assertNotIn('RS MonsisKami', isi)

    def test_disposisi_ditolak_bila_bukan_cabang_rawat_inap(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.assertEqual(self.client.get(self.url_pdf('DISPOSISI_RANAP')).status_code, 404)

    def test_rujukan_eksternal_pdf_memuat_tujuan_dan_alasan(self):
        self.siapkan_rujuk()
        res = self.client.get(self.url_pdf('RUJUKAN_EKSTERNAL'))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        for kata in ('SURAT RUJUKAN', 'RS Rujukan Contoh', 'Butuh fasilitas ICU.',
                     'Pasien Uji Bedah', 'RS Contoh Uji Bedah'):
            self.assertIn(kata, isi)

    def test_asesmen_pra_bedah_pdf_memuat_isi_langkah(self):
        self.siapkan_ranap()
        res = self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH'))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        for kata in ('ASESMEN PRA-BEDAH', 'Pasien Uji Bedah', 'Hernia inguinalis',
                     'Benjolan perut kanan bawah.', 'RS Contoh Uji Bedah'):
            self.assertIn(kata, isi)

    def test_asesmen_pra_bedah_ditolak_untuk_kasus_konservatif(self):
        self.isi_langkah_1_sampai_9(klasifikasi='KONSERVATIF')
        self.assertEqual(self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH')).status_code, 404)

    def test_kode_tak_dikenal_404(self):
        self.siapkan_ranap()
        self.assertEqual(self.client.get(self.url_pdf('TRIASE_RED_FLAGS')).status_code, 404)

    def test_identitas_hanya_dari_kunjungan_itu(self):
        lain = Pasien.objects.create(no_rm='QA-LAIN-1', nama_lengkap='Pasien Lain Rahasia',
                                     tanggal_lahir='1990-01-01', jenis_kelamin='P')
        self.siapkan_ranap()
        isi = teks(self.client.get(self.url_pdf('DISPOSISI_RANAP')).content)
        self.assertNotIn(lain.nama_lengkap, isi)


class CetakLamaBedahTest(DokumenBedahBase):
    def test_skdp_bedah_memakai_profil_rs_dan_bukan_nama_jantung(self):
        self.isi_langkah_1_sampai_9()
        res = self.client.get(reverse('pasien:cetak_skdp', args=[self.visit_b.pk]))
        self.assertContains(res, 'RS Contoh Uji Bedah')
        self.assertContains(res, 'Pasien Uji Bedah')
        self.assertNotContains(res, 'RS MonsisKami</p>')

    def test_spri_bedah_memakai_profil_rs(self):
        self.siapkan_ranap()
        res = self.client.get(reverse('pasien:cetak_spri', args=[self.visit_b.pk]))
        self.assertContains(res, 'RS Contoh Uji Bedah')

    def test_resume_pdf_bedah_memuat_ttv_akhir_lengkap_dan_profil_rs(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        self.assertTrue(DischargeRecord.objects.filter(kunjungan=self.visit_b).exists())
        res = self.client.get(reverse('pasien:resume_pdf', args=[self.visit_b.pk]))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        self.assertIn('RS Contoh Uji Bedah', isi)
        self.assertIn('Laju Napas', isi)
        self.assertIn('Suhu', isi)
        self.assertIn('SpO2', isi)


class AksesCetakTest(DokumenBedahBase):
    def _semua_url(self):
        pk = self.visit_b.pk
        return [
            reverse('pasien:cetak_skdp', args=[pk]),
            reverse('pasien:cetak_spri', args=[pk]),
            reverse('pasien:resume_pdf', args=[pk]),
            self.url_pdf('DISPOSISI_RANAP'),
            self.url_pdf('RUJUKAN_EKSTERNAL'),
            self.url_pdf('ASESMEN_PRA_BEDAH'),
            reverse('pasien:bedah_rm_lengkap_pdf', args=[pk]),
        ]

    def test_perawat_jantung_tanpa_hak_mendapat_403(self):
        self.siapkan_ranap()
        self.client.force_login(self.nurse)
        for url in self._semua_url():
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_dpjp_bedah_boleh_membuka(self):
        self.siapkan_ranap()
        for url in self._semua_url()[:2] + self._semua_url()[3:4] + self._semua_url()[5:]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_jantung_tetap_dapat_dicetak_oleh_unitnya(self):
        self.client.force_login(self.dpjp_user)
        for nama in ('cetak_skdp', 'cetak_spri'):
            res = self.client.get(reverse(f'pasien:{nama}', args=[self.visit.pk]))
            self.assertEqual(res.status_code, 200, nama)
            self.assertContains(res, 'RS MonsisKami')

    def test_dpjp_bedah_tidak_membuka_cetak_kunjungan_jantung(self):
        for nama in ('cetak_skdp', 'cetak_spri'):
            res = self.client.get(reverse(f'pasien:{nama}', args=[self.visit.pk]))
            self.assertEqual(res.status_code, 403, nama)


class RmLengkapTest(DokumenBedahBase):
    URL = 'pasien:bedah_rm_lengkap_pdf'

    def _cppt(self, *, terverifikasi):
        return {'notes': [{
            'id': 1, 'format_code': 'SOAP', 'status': 'SIGNED', 'version': 1,
            'author_name': 'dr. Uji', 'actual_at': None,
            'content': {'subjektif': 'Keluhan CPPT terverifikasi uji',
                        'objektif': 'Objektif uji', 'asesmen': 'Asesmen uji', 'plan': 'Rencana uji'},
            'verification': ({'verifier_name': 'DPJP Uji', 'at': '2026-12-07T08:00:00+00:00'}
                             if terverifikasi else None),
        }]}

    def test_memuat_semua_langkah_terisi(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        res = self.client.get(reverse(self.URL, args=[self.visit_b.pk]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        isi = teks(res.content)
        for kata in ('REKAM MEDIS RAWAT JALAN', 'Pasien Uji Bedah', 'RS Contoh Uji Bedah',
                     'Langkah 3', 'Langkah 8', 'Langkah 10', 'Hernia inguinalis',
                     'Benjolan perut kanan bawah.'):
            self.assertIn(kata, isi)

    def test_cppt_belum_diverifikasi_tetap_dimuat_dengan_penanda(self):
        self.isi_langkah_1_sampai_9()
        with mock.patch('pasien.services.bedah_dokumen.snapshot_professional_care',
                        return_value=self._cppt(terverifikasi=True)):
            isi = ' '.join(teks(self.client.get(reverse(self.URL, args=[self.visit_b.pk])).content).split())
        self.assertIn('Keluhan CPPT terverifikasi uji', isi)
        self.assertIn('DPJP Uji', isi)
        with mock.patch('pasien.services.bedah_dokumen.snapshot_professional_care',
                        return_value=self._cppt(terverifikasi=False)):
            isi = ' '.join(teks(self.client.get(reverse(self.URL, args=[self.visit_b.pk])).content).split())
        self.assertIn('Keluhan CPPT terverifikasi uji', isi)
        self.assertIn('Belum diverifikasi DPJP', isi)

    def test_kunjungan_jantung_ditolak(self):
        self.client.force_login(self.dpjp_user)
        self.assertEqual(self.client.get(reverse(self.URL, args=[self.visit.pk])).status_code, 404)

    def test_rm_lengkap_memuat_jejak_waktu_penunjang_dan_strip_bila_kosong(self):
        from datetime import datetime
        from django.utils import timezone
        from pasien.models import OrderPenunjang

        self.isi_langkah_1_sampai_9()
        terima = timezone.make_aware(datetime(2026, 12, 20, 9, 15))
        valid = timezone.make_aware(datetime(2026, 12, 20, 10, 45))
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah Lengkap',
            status='SELESAI', diterima_at=terima, result_recorded_at=valid,
        )
        OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='RADIOLOGI', nama_pemeriksaan='Rontgen Thorax',
            status='DIPROSES',
        )
        isi = ' '.join(teks(self.client.get(reverse(self.URL, args=[self.visit_b.pk])).content).split())
        self.assertIn('Jejak Waktu Pemeriksaan Penunjang', isi)
        self.assertIn('Darah Lengkap', isi)
        self.assertIn('20/12/2026 09:15', isi)
        self.assertIn('20/12/2026 10:45', isi)
        self.assertIn('Rontgen Thorax', isi)
        self.assertIn('Diterima: -', isi)
        self.assertNotIn('None', isi)


class PanelDokumenTest(DokumenBedahBase):
    def test_langkah_10_menampilkan_tautan_dokumen(self):
        self.siapkan_ranap()
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 10})
        self.assertContains(res, 'data-poli-dokumen-bedah')
        self.assertContains(res, self.url_pdf('DISPOSISI_RANAP'))
        self.assertContains(res, reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk]))
        self.assertNotContains(res, self.url_pdf('RUJUKAN_EKSTERNAL'))

    def test_dokumen_acuan_bukan_dokumen_pasien(self):
        self.siapkan_ranap()
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 10})
        self.assertNotContains(res, 'Triase Red Flags Bedah</a>')
        self.assertNotContains(res, 'SOP Alur Rujukan Cito</a>')


class IndeksBuktiEpTest(DokumenBedahBase):
    def test_bab_dokumen(self):
        self.assertEqual(bedah_dokumen.BAB_DOKUMEN['ASESMEN_PRA_BEDAH'], 'PAB')
        self.assertEqual(bedah_dokumen.BAB_DOKUMEN['PENGANTAR_OPERASI'], 'PAB')
        for kode in ('RESUME', 'PENGANTAR_RANAP', 'RUJUKAN_EKSTERNAL', 'SURAT_KONTROL', 'DISPOSISI_RANAP'):
            self.assertEqual(bedah_dokumen.BAB_DOKUMEN[kode], 'AKP', kode)

    def test_finalisasi_menautkan_dokumen_ke_bukti_ep_bab(self):
        kerangka = Framework.objects.create(name='STARKES uji dokumen', version='2024',
                                            edition='2022', lifecycle='ACTIVE', is_active=True)
        kategori = Category.objects.create(framework=kerangka, code='AKP', name='Uji AKP', order=1)
        item = StandardItem.objects.create(category=kategori, sub_standard='AKP UJI-DOK',
                                           sub_title='Uji', code='AKP UJI-DOK EP a',
                                           description='EP uji', order=1)
        AturanEpAsesmen.objects.create(sub_standard=item.sub_standard, label='Uji dokumen AKP',
                                       layanan='RAJAL_BEDAH', wajib=True, urutan=1)
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        baris = self.visit_b.korelasi_ep.get(standard_item=item)
        self.assertIn('Resume Rawat Jalan', baris.catatan)
        self.assertNotIn('Asesmen Pra-Bedah', baris.catatan)
        self.assertEqual(baris.status, 'TERPENUHI')


class LabelBedahMinorFase3Test(DokumenBedahBase):
    """Minor Fase 3: CPPT awal dan resume memakai label dan field Bedah, bukan Jantung."""

    def test_isian_awal_cppt_bedah(self):
        from pasien.services.cppt_isian_awal import isian_awal
        self.isi_langkah_1_sampai_9()
        isi = isian_awal(self.visit_b, self.workflow_b())
        semua = '\n'.join(str(v) for v in isi.values())
        self.assertIn('Hernia inguinalis', semua)
        self.assertIn('Benjolan perut kanan bawah.', semua)
        for jantung in ('LVEF', 'Kepatuhan obat', 'JVP', 'Klasifikasi fungsional', 'Troponin'):
            self.assertNotIn(jantung, semua)

    def test_resume_dan_mutu_bedah(self):
        from pasien.services.poli_mutu import kesiapan_klaim, ringkasan_mutu, susun_resume
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        wf = self.workflow_b()
        resume = susun_resume(self.visit_b, wf)
        self.assertIn('Disposisi:', resume)
        self.assertIn('Rencana tindak lanjut:', resume)
        kode = {b['kode'] for b in ringkasan_mutu(self.visit_b, wf)}
        self.assertIn('ttv_akhir', kode)
        for kardio in ('door_to_ecg', 'gdmt'):
            self.assertNotIn(kardio, kode)
        self.assertIsInstance(kesiapan_klaim(self.visit_b, wf), list)

    def workflow_b(self):
        from pasien.models import IgdAssessmentWorkflow
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)


class BuktiEpKondisionalTest(DokumenBedahBase):
    """Aturan EP kondisional (wajib=False) hanya dicatat bila kunjungan punya sumber datanya."""

    def _aturan_pab(self):
        kerangka = Framework.objects.create(name='STARKES uji kondisional', version='2024',
                                            edition='2022', lifecycle='ACTIVE', is_active=True)
        kategori = Category.objects.create(framework=kerangka, code='PAB', name='Uji PAB', order=1)
        item = StandardItem.objects.create(category=kategori, sub_standard='PAB 7', sub_title='Uji',
                                           code='PAB 7 EP a', description='EP uji', order=1)
        AturanEpAsesmen.objects.create(sub_standard='PAB 7', label='Pra-bedah', layanan='RAJAL_BEDAH',
                                       wajib=False, urutan=1)
        return item

    def test_kasus_konservatif_tidak_mendapat_bukti_pab(self):
        item = self._aturan_pab()
        self.isi_langkah_1_sampai_9(klasifikasi='KONSERVATIF')
        self.simpan10(LANGKAH10)
        self.finalkan()
        self.assertFalse(self.visit_b.korelasi_ep.filter(standard_item=item).exists())

    def test_kasus_operasi_mendapat_bukti_pab_dengan_dokumen(self):
        item = self._aturan_pab()
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        from datetime import timedelta
        from django.utils import timezone
        self._jadwal_ibs(timezone.localdate() + timedelta(days=5))
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'BOOKING_OPERASI'})
        self.finalkan()
        baris = self.visit_b.korelasi_ep.get(standard_item=item)
        self.assertEqual(baris.status, 'TERPENUHI')
        self.assertIn('Asesmen Pra-Bedah', baris.catatan)
        self.assertIn('Surat Pengantar Operasi', baris.catatan)

    def _jadwal_ibs(self, tanggal):
        from pasien.services import ibs
        from pasien.tests_ibs_models import data_jadwal
        return ibs.buat_jadwal(self.visit_b, self.dpjp_b, data_jadwal(tanggal_operasi=tanggal))


class AsesmenPraBedahPdfTest(DokumenBedahBase):
    """Task 2.4: PDF asesmen pra-bedah membaca model terstruktur DOC-BED-01."""

    def _jadwal(self):
        from datetime import timedelta
        from django.utils import timezone
        from pasien.services import ibs
        from pasien.tests_ibs_models import data_jadwal
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        return ibs.buat_jadwal(self.visit_b, self.dpjp_b,
                               data_jadwal(tanggal_operasi=timezone.localdate() + timedelta(days=5)))

    def _asesmen(self, jadwal, **tambahan):
        from datetime import datetime, timezone as dt_tz
        from pasien.ibs_models import AsesmenPraBedah
        data = dict(
            jadwal=jadwal, riwayat_operasi_ada=True, riwayat_operasi_jenis='Apendektomi',
            riwayat_operasi_tahun='2015', riwayat_komplikasi='MUAL_MUNTAH',
            komorbid=['HIPERTENSI', 'DM'], gcs_e=4, gcs_v=5, gcs_m=6, jalan_napas_paten=True,
            mallampati='II', gigi_palsu_perhiasan='YA_DILEPAS', bunyi_jantung='NORMAL',
            suara_napas='VESIKULER', mets='GTE4', riwayat_perdarahan=False, caprini='SEDANG',
            lab_hb='13,2', lab_leukosit='8.100', lab_trombosit='250.000', lab_gds='110',
            lab_pt_aptt_inr='12/30/1,0', lab_ur_cr='30/0,9', lab_penunjang_teks='EKG sinus ritme',
            asa='III', kesimpulan='LAIK_CATATAN', rencana_persiapan='Hentikan aspirin tiga hari.',
            puasa_padat_terakhir=datetime(2026, 12, 12, 17, 30, tzinfo=dt_tz.utc),
            puasa_cair_terakhir=datetime(2026, 12, 12, 20, 0, tzinfo=dt_tz.utc), puasa_memenuhi=True,
            pengkaji=self.nurse_b, pengkaji_at=datetime(2026, 12, 12, 2, 49, tzinfo=dt_tz.utc),
            dpjp=self.dpjp_b, dpjp_at=datetime(2026, 12, 12, 3, 15, tzinfo=dt_tz.utc))
        data.update(tambahan)
        return AsesmenPraBedah.objects.create(**data)

    def test_pdf_memuat_isian_model(self):
        self._asesmen(self._jadwal())
        res = self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH'))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        for kata in ('Mallampati', 'II', 'ASA III', 'Laik dengan catatan', 'Hb', '13,2', 'Apendektomi',
                     'Hipertensi', 'Diabetes Melitus', '4 METs', 'Hentikan aspirin tiga hari.',
                     'Caprini', 'Sedang', 'Memenuhi syarat', 'GCS', self.nurse_b.get_full_name()
                     or self.nurse_b.get_username()):
            self.assertIn(kata, isi)
        self.assertNotIn('Asesmen pra-bedah belum diisi', isi)

    def test_tanda_tangan_memuat_nama_dan_waktu_penandatangan(self):
        self._asesmen(self._jadwal())
        isi = teks(self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH')).content)
        self.assertIn('Nama pengkaji', isi)
        self.assertIn('Timestamp', isi)
        self.assertIn('12/12/2026 09:49', isi)
        self.assertIn('12/12/2026 10:15', isi)
        self.assertIn(self.dpjp_b.get_full_name() or self.dpjp_b.get_username(), isi)
        # jam puasa juga WIB (UTC 17:30 -> 00:30 hari berikutnya)
        self.assertIn('13/12/2026 00:30', isi)

    def test_tanpa_model_memakai_data_langkah_dan_tanda_belum_diisi(self):
        self.siapkan_ranap()
        isi = teks(self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH')).content)
        self.assertIn('Asesmen pra-bedah belum diisi', isi)
        self.assertIn('Hernia inguinalis', isi)
        self.assertIn('Benjolan perut kanan bawah.', isi)

    def test_ketersediaan_dokumen_tidak_berubah(self):
        self.siapkan_ranap()
        wf = self.workflow_b()
        sebelum = {d['kode']: d['tersedia'] for d in bedah_dokumen.daftar_dokumen(self.visit_b, wf)}
        self._asesmen(self._jadwal())
        sesudah = {d['kode']: d['tersedia'] for d in bedah_dokumen.daftar_dokumen(self.visit_b, wf)}
        self.assertTrue(sebelum['ASESMEN_PRA_BEDAH'])
        self.assertEqual(sesudah['ASESMEN_PRA_BEDAH'], sebelum['ASESMEN_PRA_BEDAH'])

    def test_kasus_konservatif_tetap_404_walau_tanpa_model(self):
        self.isi_langkah_1_sampai_9(klasifikasi='KONSERVATIF')
        self.assertEqual(self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH')).status_code, 404)

    def test_nilai_dinamis_di_escape_nama_pasien_dan_isian_model(self):
        pasien = self.visit_b.pasien
        pasien.nama_lengkap = 'Ani & <Budi>'
        pasien.save()
        self._asesmen(self._jadwal(), rencana_persiapan='Kurangi <aspirin> & puasa', lab_hb='<10 & rendah')
        res = self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH'))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        self.assertIn('Ani & <Budi>', isi)
        self.assertIn('Kurangi <aspirin> & puasa', isi)
        self.assertIn('<10 & rendah', isi)
        self.assertNotIn('&amp;', isi)

    def test_fallback_tanpa_model_nama_pasien_di_escape(self):
        self.siapkan_ranap()
        pasien = self.visit_b.pasien
        pasien.nama_lengkap = 'Ani & <Budi>'
        pasien.save()
        res = self.client.get(self.url_pdf('ASESMEN_PRA_BEDAH'))
        self.assertEqual(res.status_code, 200)
        self.assertIn('Ani & <Budi>', teks(res.content))

    def workflow_b(self):
        from pasien.models import IgdAssessmentWorkflow
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
