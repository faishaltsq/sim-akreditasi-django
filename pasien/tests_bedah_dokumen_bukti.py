"""Task 1.5: PDF laporan insiden unit dan dokumen terindeks e-Consent dan bukti edukasi."""
from unittest import mock

from django.urls import resolve, reverse

from akreditasi.risiko_models import InsidenKeselamatan
from pasien.bedah_dokumen_views import bedah_insiden_pdf
from pasien.models import IgdAssessmentWorkflow
from pasien.services import bedah_dokumen, ibs
from pasien.tests_bedah_dokumen import DokumenBedahBase, teks
from pasien.tests_bedah_step10 import LANGKAH10
from pasien.tests_ibs_form import CONSENT
from pasien.tests_ibs_models import data_jadwal
from pasien.tests_tindakan_poli_master import TindakanBase
from akreditasi.models import RumahSakitProfile

KRONOLOGI = 'Label spesimen tertukar, lesi <5 cm & nyeri.'
TINDAK = 'Label diganti, petugas dibriefing.'


class BuktiBase(DokumenBedahBase):
    def final_dengan_insiden(self, visit_kronologi=KRONOLOGI):
        self.isi_langkah_1_sampai_9()
        self.simpan10({**LANGKAH10, 'insiden_mutu_bedah': 'KNC',
                       'insiden_kronologi_bedah': visit_kronologi,
                       'insiden_tindak_lanjut_bedah': TINDAK})
        self.finalkan()

    def wf(self, visit=None):
        return IgdAssessmentWorkflow.objects.filter(kunjungan=visit or self.visit_b).first()

    def bab(self):
        return bedah_dokumen.dokumen_bukti_bab(self.visit_b, self.wf())

    def url_insiden(self, visit=None):
        return reverse('pasien:bedah_insiden_pdf', args=[(visit or self.visit_b).pk])


class PdfInsidenTest(BuktiBase):
    def test_pdf_insiden_memuat_kronologi_dan_identitas_kunjungan_ini(self):
        self.final_dengan_insiden()
        res = self.client.get(self.url_insiden())
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        isi = teks(res.content)
        insiden = InsidenKeselamatan.objects.get(kunjungan=self.visit_b)
        for butir in (self.visit_b.pasien.nama_lengkap, self.visit_b.pasien.no_rm, 'Label spesimen tertukar',
                      'lesi <5 cm & nyeri', TINDAK, 'Kejadian Nyaris Cedera',
                      insiden.get_tingkat_keparahan_display(), 'Dilaporkan', self.rs.name):
            self.assertIn(butir, isi)

    def test_insiden_kunjungan_lain_tidak_pernah_tercetak(self):
        self.final_dengan_insiden()
        lain = self.pasien_lain_bedah()
        InsidenKeselamatan.objects.create(
            kunjungan=lain, unit=self.unit_b, tanggal_kejadian='2026-01-01', jenis_insiden='KTD',
            tingkat_keparahan='MODERAT', lokasi_kejadian='Lokasi lain',
            deskripsi_kejadian='Kejadian milik pasien lain.')
        isi = teks(self.client.get(self.url_insiden()).content)
        self.assertNotIn('Pasien Lain Insiden', isi)
        self.assertNotIn('Kejadian milik pasien lain', isi)
        self.assertIn('Label spesimen tertukar', isi)

    def pasien_lain_bedah(self):
        from pasien.models import KunjunganPasien, Pasien
        from django.utils import timezone
        pasien = Pasien.objects.create(no_rm='QA-INS-LAIN', nama_lengkap='Pasien Lain Insiden',
                                       tanggal_lahir='1970-01-01', jenis_kelamin='P')
        visit = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan='QA-INS-LAIN-K', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b, poliklinik='POLI_BEDAH')
        self._assign_dpjp(visit, self.dpjp_b)
        return visit

    def test_tanpa_insiden_404(self):
        self.isi_langkah_1_sampai_9()
        self.assertEqual(self.client.get(self.url_insiden()).status_code, 404)

    def test_rute_insiden_mendahului_rute_generik(self):
        url = self.url_insiden()
        self.assertTrue(url.endswith(f'/kunjungan/{self.visit_b.pk}/dokumen-bedah/insiden/pdf/'))
        self.assertIs(resolve(url).func, bedah_insiden_pdf)
        self.assertEqual(resolve(url).url_name, 'bedah_insiden_pdf')

    def test_pengguna_di_luar_lingkup_403(self):
        self.final_dengan_insiden()
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(self.url_insiden()).status_code, 403)

    def test_tanpa_login_dialihkan(self):
        self.final_dengan_insiden()
        self.client.logout()
        self.assertEqual(self.client.get(self.url_insiden()).status_code, 302)

    def test_kunjungan_jantung_404(self):
        self.client.force_login(self.dpjp_user)
        self.assertEqual(self.client.get(self.url_insiden(self.visit)).status_code, 404)


class LaporanTindakanAksesEscapeTest(TindakanBase):
    def setUp(self):
        super().setUp()
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS Contoh Uji Bukti', alamat='Jl. Contoh', kota='Kota Uji',
                                         telepon='021-000')

    def url(self, t):
        return reverse('pasien:bedah_laporan_tindakan_pdf', args=[self.visit_b.pk, t.pk])

    def test_laporan_tindakan_pengguna_di_luar_lingkup_403(self):
        t = self.catat()
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(self.url(t)).status_code, 403)

    def test_catatan_dengan_karakter_khusus_tercetak(self):
        t = self.catat(catatan='lesi <5 cm & nyeri', regio='kulit <kepala> & leher')
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url(t))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        self.assertIn('lesi <5 cm & nyeri', isi)
        self.assertIn('kulit <kepala> & leher', isi)


class IndeksBukti1_5Test(BuktiBase):
    def jadwal_dengan_consent(self):
        jadwal = ibs.buat_jadwal(self.visit_b, self.dpjp_b, data_jadwal())
        ibs.catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        return jadwal

    def test_bukti_bab_pmkp_dan_skp_memuat_laporan_insiden(self):
        self.final_dengan_insiden()
        peta = self.bab()
        self.assertIn('Laporan Insiden Unit', peta['PMKP'])
        self.assertIn('Laporan Insiden Unit', peta['SKP'])

    def test_bukti_bab_pab_dan_hpk_memuat_e_consent_bila_ada_consent(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        ibs.buat_jadwal(self.visit_b, self.dpjp_b, data_jadwal())
        self.assertNotIn('e-Consent Operasi', self.bab().get('HPK', []))
        self.assertNotIn('e-Consent Operasi', self.bab().get('PAB', []))
        from pasien.ibs_models import JadwalOperasi
        jadwal = JadwalOperasi.objects.get(kunjungan=self.visit_b)
        ibs.catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        peta = self.bab()
        self.assertIn('e-Consent Operasi', peta['PAB'])
        self.assertIn('e-Consent Operasi', peta['HPK'])

    def test_bukti_bab_ke_memuat_bukti_edukasi_bila_ada_topik(self):
        self.isi_langkah_1_sampai_9()
        self.assertNotIn('KE', self.bab())
        self.simpan(9, {'cppt_ringkas': 'Edukasi luka.', 'rencana_tindak_lanjut_bedah': 'RAJAL_KONTROL_LUKA',
                        'edukasi_topik_bedah': ['PERAWATAN_LUKA', 'TANDA_BAHAYA'],
                        'edukasi_metode_bedah': ['LISAN', 'LEAFLET'],
                        'edukasi_teachback_bedah': 'MENJELASKAN_ULANG'})
        self.assertEqual(self.bab()['KE'], ['Bukti Edukasi Pasien'])

    def test_tanpa_sumber_bab_tidak_muncul(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        peta = self.bab()
        for kode in ('PMKP', 'SKP', 'HPK', 'KE'):
            self.assertNotIn(kode, peta)
        self.assertNotIn('e-Consent Operasi', peta.get('PAB', []))

    def test_sumber_ada_hanya_pab_lewat_indeks_dan_pmkp_false(self):
        self.final_dengan_insiden()
        wf = self.wf()
        self.assertFalse(bedah_dokumen.sumber_ada('PMKP', self.visit_b, wf))
        self.assertFalse(bedah_dokumen.sumber_ada('PAB', self.visit_b, wf))
        self.assertFalse(bedah_dokumen.sumber_ada('SKP', self.visit_b, wf))
        self.assertFalse(bedah_dokumen.sumber_ada('HPK', self.visit_b, wf))
        with mock.patch.object(bedah_dokumen, 'dokumen_bukti_bab', return_value={}) as m:
            bedah_dokumen.sumber_ada('HPK', self.visit_b, wf)
            bedah_dokumen.sumber_ada('KE', self.visit_b, wf)
            bedah_dokumen.sumber_ada('SKP', self.visit_b, wf)
            m.assert_not_called()

    def test_hpk_dan_pab_aktif_lewat_consent(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        self.jadwal_dengan_consent()
        wf = self.wf()
        self.assertTrue(bedah_dokumen.sumber_ada('HPK', self.visit_b, wf))
        self.assertTrue(bedah_dokumen.sumber_ada('PAB', self.visit_b, wf))

    def test_langkah_10_menampilkan_tautan_dokumen_tambahan(self):
        self.final_dengan_insiden()
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 10})
        self.assertContains(res, self.url_insiden())
        self.assertContains(res, 'Laporan Insiden Unit')

    def test_langkah_10_tautan_consent_dan_edukasi(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        self.jadwal_dengan_consent()
        self.simpan(9, {'cppt_ringkas': 'Edukasi luka.', 'rencana_tindak_lanjut_bedah': 'RAJAL_KONTROL_LUKA',
                        'edukasi_topik_bedah': ['PERAWATAN_LUKA'], 'edukasi_metode_bedah': ['LISAN'],
                        'edukasi_teachback_bedah': 'MENJELASKAN_ULANG'})
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 10})
        self.assertContains(res, reverse('pasien:ibs_consent_cetak', args=[self.visit_b.pk, 'BEDAH']))
        self.assertContains(res, reverse('pasien:poli_edukasi_pdf', args=[self.visit_b.pk]))

    def test_registri_tiga_entri_baru(self):
        peta = {d['kode']: d['bab'] for d in bedah_dokumen.DOKUMEN_TAMBAHAN}
        self.assertEqual(peta['LAPORAN_INSIDEN'], ('PMKP', 'SKP'))
        self.assertEqual(peta['E_CONSENT_OPERASI'], ('PAB', 'HPK'))
        self.assertEqual(peta['BUKTI_EDUKASI'], ('KE',))
        self.assertEqual(peta['LAPORAN_TINDAKAN'], ('PAB',))

    def test_jantung_tidak_berubah(self):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit).first()
        sebelum = {}
        for item in bedah_dokumen.daftar_dokumen(self.visit, wf):
            if item['tersedia']:
                sebelum.setdefault(item['bab'], []).append(item['judul'])
        self.assertEqual(bedah_dokumen.dokumen_bukti_bab(self.visit, wf), sebelum)
        with mock.patch.object(bedah_dokumen, 'DOKUMEN_TAMBAHAN', ()):
            tanpa_tambahan = bedah_dokumen.dokumen_bukti_bab(self.visit, wf)
        self.assertEqual(bedah_dokumen.dokumen_bukti_bab(self.visit, wf), tanpa_tambahan)
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 10})
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, 'data-poli-dokumen-tambahan')
