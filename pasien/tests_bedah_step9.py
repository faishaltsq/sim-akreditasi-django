"""Task 3.3: Poli Bedah Langkah 9 Lapis 1, terapi, edukasi, kontrol dan e-SKDP, serta pemicu SPRI."""
from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import DischargeRecord, IgdAssessmentWorkflow
from pasien.pdf_utils import generate_edukasi_kardio_pdf
from pasien.services.edukasi_kardio import edukasi_proof
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.services.poli_bedah_alur import (
    dokumen_pemicu, instruksi_pra_operasi, peringatan_antikoagulan,
)
from pasien.services.skdp import jadwal_kontrol_tanggal
from pasien.tests_bedah_step8 import Langkah8Bedah
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

BEDAH = 'RAJAL_BEDAH'
TERAPI_DOKUMEN = ('RESEP_RAJAL', 'TINDAKAN_POLI', 'PENGHENTIAN_OBAT_PRAOP', 'TIDAK_ADA_TERAPI')
TOPIK_DOKUMEN = ('PERAWATAN_LUKA', 'INFO_PROSEDUR', 'PERSIAPAN_PRAOP', 'OBAT_AMAN',
                 'DIET_PEMULIHAN', 'TANDA_BAHAYA')
METODE_DOKUMEN = ('LISAN', 'DEMONSTRASI', 'LEAFLET', 'VIDEO')
TEACH_BACK_DOKUMEN = ('MENJELASKAN_ULANG', 'MENDEMONSTRASIKAN', 'PERLU_RE_EDUKASI')
KONTROL_DOKUMEN = ('H3', 'H7', 'H14', 'H30', 'SESUAI_JADWAL_OPERASI', 'TANGGAL_MANUAL')
INDIKASI = 'Indikasi klinis uji.'


class Langkah9Bedah(Langkah8Bedah):
    def simpan9(self, payload, user=None):
        return save_step(self.visit_b.pk, user or self.dpjp_b, 9, payload, self.versi(),
                         service_line=BEDAH)

    def galat9(self, payload):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan9(payload)
        return ctx.exception.errors

    def wf(self):
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)

    def edukasi_lengkap(self, **tambahan):
        return {'edukasi_topik_bedah': ['PERAWATAN_LUKA', 'TANDA_BAHAYA'],
                'edukasi_metode_bedah': ['LISAN', 'LEAFLET'],
                'edukasi_teachback_bedah': 'MENJELASKAN_ULANG', **tambahan}


class PilihanLangkah9BedahTest(Langkah9Bedah):
    def test_pilihan_mengikuti_dokumen(self):
        spec = {f.name: f for f in RAJAL_BEDAH_STEPS[9].fields}
        self.assertEqual(spec['terapi_status_bedah'].choices, TERAPI_DOKUMEN)
        self.assertEqual(spec['edukasi_topik_bedah'].choices, TOPIK_DOKUMEN)
        self.assertEqual(spec['edukasi_metode_bedah'].choices, METODE_DOKUMEN)
        self.assertEqual(spec['edukasi_teachback_bedah'].choices, TEACH_BACK_DOKUMEN)
        self.assertEqual(spec['jadwal_kontrol_bedah'].choices, KONTROL_DOKUMEN)

    def test_kolom_langkah_9_hanya_ditulis_dpjp(self):
        spec = {f.name: f for f in RAJAL_BEDAH_STEPS[9].fields}
        for nama in ('terapi_status_bedah', 'edukasi_topik_bedah', 'jadwal_kontrol_bedah',
                     'rencana_tindak_lanjut_bedah'):
            self.assertEqual(spec[nama].roles, frozenset({'DPJP'}), nama)

    def test_perawat_tidak_dapat_mengubah_kolom_dpjp(self):
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.simpan9({'terapi_status_bedah': 'RESEP_RAJAL'}, user=self.nurse_b)


class PenghentianObatPraOperasiTest(Langkah9Bedah):
    def test_penghentian_obat_menuntut_instruksi(self):
        galat = self.galat9({'terapi_status_bedah': 'PENGHENTIAN_OBAT_PRAOP'})
        self.assertIn('instruksi_penghentian_obat', galat)

    def test_instruksi_tanpa_status_penghentian_ditolak(self):
        galat = self.galat9({'terapi_status_bedah': 'RESEP_RAJAL',
                             'instruksi_penghentian_obat': 'Stop warfarin 5 hari'})
        self.assertIn('instruksi_penghentian_obat', galat)

    def test_instruksi_tersimpan_dan_dibaca_untuk_cetak(self):
        wf = self.simpan9({'terapi_status_bedah': 'PENGHENTIAN_OBAT_PRAOP',
                           'instruksi_penghentian_obat': 'Hentikan warfarin 5 hari sebelum operasi.'})
        self.assertEqual(instruksi_pra_operasi(wf), 'Hentikan warfarin 5 hari sebelum operasi.')

    def test_status_lain_tidak_menghasilkan_instruksi(self):
        wf = self.simpan9({'terapi_status_bedah': 'RESEP_RAJAL'})
        self.assertEqual(instruksi_pra_operasi(wf), '')
        self.assertEqual(instruksi_pra_operasi(None), '')

    def test_instruksi_tampil_di_cetak_spri(self):
        self.simpan9({'terapi_status_bedah': 'PENGHENTIAN_OBAT_PRAOP',
                      'instruksi_penghentian_obat': 'Hentikan clopidogrel 7 hari sebelum operasi.'})
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:cetak_spri', args=[self.visit_b.pk]))
        self.assertContains(res, 'Instruksi Pra-Operasi')
        self.assertContains(res, 'Hentikan clopidogrel 7 hari sebelum operasi.')

    def test_cetak_spri_tanpa_instruksi_tidak_memuat_blok(self):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:cetak_spri', args=[self.visit_b.pk]))
        self.assertNotContains(res, 'Instruksi Pra-Operasi')

    def test_peringatan_antikoagulan_bila_operatif_dan_belum_ada_instruksi(self):
        save_step(self.visit_b.pk, self.dpjp_b, 3,
                  {'antikoagulan_status': 'ADA_PATUH', 'obat_pengencer': ['WARFARIN'],
                   'obat_pengencer_terakhir': 'Kemarin pagi'}, 0, service_line=BEDAH)
        self.simpan({'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                     'indikasi_klasifikasi': INDIKASI})
        hasil = peringatan_antikoagulan(self.wf())
        self.assertTrue(hasil['perlu'])
        self.assertEqual(hasil['obat'], ['Warfarin'])

    def test_peringatan_hilang_setelah_instruksi_dicatat(self):
        save_step(self.visit_b.pk, self.dpjp_b, 3,
                  {'antikoagulan_status': 'ADA_PATUH', 'obat_pengencer': ['WARFARIN'],
                   'obat_pengencer_terakhir': 'Kemarin pagi'}, 0, service_line=BEDAH)
        self.simpan({'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                     'indikasi_klasifikasi': INDIKASI})
        self.simpan9({'terapi_status_bedah': 'PENGHENTIAN_OBAT_PRAOP',
                      'instruksi_penghentian_obat': 'Hentikan warfarin.'})
        self.assertFalse(peringatan_antikoagulan(self.wf())['perlu'])

    def test_tanpa_antikoagulan_atau_konservatif_tidak_ada_peringatan(self):
        self.simpan({'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                     'indikasi_klasifikasi': INDIKASI})
        self.assertFalse(peringatan_antikoagulan(self.wf())['perlu'])
        self.assertFalse(peringatan_antikoagulan(None)['perlu'])


class EdukasiBedahTest(Langkah9Bedah):
    def test_edukasi_lengkap_tersimpan(self):
        wf = self.simpan9(self.edukasi_lengkap(edukasi_penerima='Istri pasien',
                                                edukasi_hubungan='Istri'))
        data = wf.draft_payload['9']
        self.assertEqual(data['edukasi_topik_bedah'], ['PERAWATAN_LUKA', 'TANDA_BAHAYA'])
        self.assertEqual(data['edukasi_teachback_bedah'], 'MENJELASKAN_ULANG')
        self.assertEqual(data['edukasi_hubungan'], 'Istri')

    def test_topik_tanpa_metode_dan_teach_back_ditolak(self):
        galat = self.galat9({'edukasi_topik_bedah': ['PERAWATAN_LUKA']})
        self.assertIn('edukasi_metode_bedah', galat)
        self.assertIn('edukasi_teachback_bedah', galat)

    def test_teach_back_wajib_walau_topik_dan_metode_terisi(self):
        galat = self.galat9({'edukasi_topik_bedah': ['PERAWATAN_LUKA'],
                             'edukasi_metode_bedah': ['LISAN']})
        self.assertEqual(sorted(galat), ['edukasi_teachback_bedah'])

    def test_metode_atau_teach_back_tanpa_topik_ditolak(self):
        self.assertIn('edukasi_topik_bedah', self.galat9({'edukasi_metode_bedah': ['LISAN']}))
        self.assertIn('edukasi_topik_bedah',
                      self.galat9({'edukasi_teachback_bedah': 'PERLU_RE_EDUKASI'}))

    def test_kode_di_luar_dokumen_ditolak(self):
        self.assertIn('edukasi_topik_bedah', self.galat9(self.edukasi_lengkap(
            edukasi_topik_bedah=['EDUKASI_JANTUNG'])))

    def test_tanpa_edukasi_tidak_ada_syarat(self):
        self.simpan9({'terapi_status_bedah': 'TIDAK_ADA_TERAPI'})

    def test_bukti_edukasi_memuat_enam_topik_bedah_bukan_jantung(self):
        wf = self.simpan9(self.edukasi_lengkap(edukasi_penerima='Istri pasien',
                                                edukasi_hubungan='Istri'))
        proof = edukasi_proof(self.visit_b, wf)
        self.assertEqual([m['code'] for m in proof['materi']], list(TOPIK_DOKUMEN))
        self.assertEqual([m['code'] for m in proof['materi'] if m['given']],
                         ['PERAWATAN_LUKA', 'TANDA_BAHAYA'])
        self.assertFalse(proof['edukasi_lengkap'])
        self.assertEqual(proof['penerima'], 'Istri pasien')
        self.assertEqual(proof['hubungan'], 'Istri')
        self.assertEqual(proof['teach_back'], 'Pasien/Keluarga Mampu Menjelaskan Ulang')
        self.assertEqual(proof['metode'], ['Penjelasan Lisan', 'Leaflet / Brosur'])
        self.assertEqual(proof['poli_label'], 'Poli Bedah')

    def test_bukti_edukasi_jantung_tidak_berubah(self):
        proof = edukasi_proof(self.visit, None)
        self.assertEqual(proof['poli_label'], 'Poli Jantung')
        self.assertEqual(len(proof['materi']), 4)
        self.assertEqual(proof['metode'], [])
        self.assertEqual(proof['teach_back'], '')

    def test_pdf_bukti_edukasi_bedah_terbit(self):
        self.simpan9(self.edukasi_lengkap())
        pdf = generate_edukasi_kardio_pdf(self.visit_b.pk)
        self.assertTrue(pdf.startswith(b'%PDF'))

    @override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
    def test_halaman_cetak_memuat_topik_bedah_dan_teach_back(self):
        self.simpan9(self.edukasi_lengkap())
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_edukasi_cetak', args=[self.visit_b.pk]))
        self.assertContains(res, 'Perawatan Luka di Rumah')
        self.assertContains(res, 'Pasien/Keluarga Mampu Menjelaskan Ulang')
        self.assertNotContains(res, 'Poli Jantung')


class KontrolBedahTest(Langkah9Bedah):
    def test_empat_interval_menghitung_tanggal_kontrol(self):
        for kode, hari in (('H3', 3), ('H7', 7), ('H14', 14), ('H30', 30)):
            with self.subTest(kode):
                self.assertEqual(jadwal_kontrol_tanggal(kode),
                                 timezone.localdate() + timedelta(days=hari))

    def test_interval_jantung_tidak_berubah(self):
        self.assertEqual(jadwal_kontrol_tanggal('H7'), timezone.localdate() + timedelta(days=7))
        self.assertIsNone(jadwal_kontrol_tanggal('SESUAI_JADWAL_TINDAKAN'))

    def test_kode_tidak_dikenal_ditolak(self):
        with self.assertRaises(ValueError):
            jadwal_kontrol_tanggal('H99')

    def test_memilih_interval_menerbitkan_skdp_dengan_tanggal(self):
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        rekam = DischargeRecord.objects.get(kunjungan=self.visit_b)
        self.assertTrue(rekam.skdp_nomor.startswith('SKDP-'))
        self.assertEqual(rekam.jadwal_kontrol, timezone.localdate() + timedelta(days=7))

    def test_sesuai_jadwal_operasi_menerbitkan_nomor_tanpa_tanggal(self):
        self.simpan9({'jadwal_kontrol_bedah': 'SESUAI_JADWAL_OPERASI'})
        rekam = DischargeRecord.objects.get(kunjungan=self.visit_b)
        self.assertTrue(rekam.skdp_nomor)
        self.assertIsNone(rekam.jadwal_kontrol)

    def test_tanggal_manual_menuntut_tanggal(self):
        self.assertIn('tanggal_kontrol_manual',
                      self.galat9({'jadwal_kontrol_bedah': 'TANGGAL_MANUAL'}))

    def test_tanggal_manual_tidak_boleh_lampau(self):
        kemarin = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertIn('tanggal_kontrol_manual', self.galat9(
            {'jadwal_kontrol_bedah': 'TANGGAL_MANUAL', 'tanggal_kontrol_manual': kemarin}))

    def test_tanggal_manual_sah_menerbitkan_skdp_pada_tanggal_itu(self):
        tanggal = timezone.localdate() + timedelta(days=10)
        self.simpan9({'jadwal_kontrol_bedah': 'TANGGAL_MANUAL',
                      'tanggal_kontrol_manual': tanggal.isoformat()})
        self.assertEqual(DischargeRecord.objects.get(kunjungan=self.visit_b).jadwal_kontrol, tanggal)

    def test_tanggal_manual_hanya_untuk_pilihan_tanggal_manual(self):
        tanggal = (timezone.localdate() + timedelta(days=10)).isoformat()
        self.assertIn('tanggal_kontrol_manual', self.galat9(
            {'jadwal_kontrol_bedah': 'H7', 'tanggal_kontrol_manual': tanggal}))

    def test_skdp_memakai_diagnosis_langkah_8(self):
        self.simpan({'diagnosa_utama': 'Hernia inguinalis lateralis dekstra', **self.atribut()})
        self.simpan9({'jadwal_kontrol_bedah': 'H14'})
        self.assertEqual(DischargeRecord.objects.get(kunjungan=self.visit_b).skdp_diagnosa,
                         'Hernia inguinalis lateralis dekstra')


class PemicuSpriTest(Langkah9Bedah):
    def rute(self, wf):
        return [d['route'] for d in dokumen_pemicu(self.visit_b, wf)]

    def pilih_rawat_inap(self):
        self.simpan({'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF', 'indikasi_klasifikasi': INDIKASI})
        return self.simpan9({'rencana_tindak_lanjut_bedah': 'RAWAT_INAP_PREOP'})

    def test_rawat_inap_membuka_spri_dan_persetujuan_rawat_inap(self):
        wf = self.pilih_rawat_inap()
        self.assertEqual(self.rute(wf), ['pasien:cetak_spri', 'pasien:cetak_general_consent'])

    def test_rencana_lain_tidak_membuka_spri(self):
        self.simpan({'input_mode': 'MANUAL'})
        wf = self.simpan9({'rencana_tindak_lanjut_bedah': 'RAJAL_KONTROL_LUKA'})
        self.assertNotIn('pasien:cetak_spri', self.rute(wf))
        self.assertEqual(dokumen_pemicu(self.visit_b, None), [])

    def test_rujuk_eksternal_membuka_resume_hanya_bila_resume_ada(self):
        self.simpan({'input_mode': 'MANUAL'})
        wf = self.simpan9({'rencana_tindak_lanjut_bedah': 'RUJUK_EKSTERNAL'})
        self.assertEqual(self.rute(wf), [])
        DischargeRecord.objects.create(kunjungan=self.visit_b, tanggal_discharge=timezone.now(),
                                       kondisi_pulang='', resume_medis='')
        self.visit_b.refresh_from_db()
        self.assertEqual(self.rute(wf), ['pasien:resume_pdf'])

    @override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
    def test_halaman_langkah_9_menampilkan_tautan_spri(self):
        self.pilih_rawat_inap()
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=9')
        self.assertContains(res, reverse('pasien:cetak_spri', args=[self.visit_b.pk]))
        self.assertContains(res, 'data-poli-dokumen-pemicu')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class HalamanLangkah9BedahTest(Langkah9Bedah):
    def buka(self, user, kunjungan):
        self.client.force_login(user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[kunjungan.pk]) + '?step=9')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def test_halaman_bedah_menampilkan_kolom_dan_tanpa_panel_gdmt(self):
        body = self.buka(self.dpjp_b, self.visit_b)
        for nama in ('terapi_status_bedah', 'edukasi_topik_bedah', 'jadwal_kontrol_bedah',
                     'rencana_tindak_lanjut_bedah'):
            self.assertIn(f'name="{nama}"', body, nama)
        self.assertNotIn('Pintasan GDMT', body)

    def test_halaman_jantung_tetap_memuat_gdmt_dan_tanpa_kolom_bedah(self):
        body = self.buka(self.dpjp_user, self.visit)
        self.assertIn('Pintasan GDMT', body)
        self.assertNotIn('terapi_status_bedah', body)

    def test_peringatan_antikoagulan_tampil_di_halaman(self):
        save_step(self.visit_b.pk, self.dpjp_b, 3,
                  {'antikoagulan_status': 'ADA_PATUH', 'obat_pengencer': ['WARFARIN'],
                   'obat_pengencer_terakhir': 'Kemarin pagi'}, 0, service_line=BEDAH)
        self.simpan({'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                     'indikasi_klasifikasi': INDIKASI})
        self.assertIn('data-poli-antikoagulan', self.buka(self.dpjp_b, self.visit_b))
