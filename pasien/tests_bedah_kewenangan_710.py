"""Kewenangan Langkah 8 sampai 10 Poli Bedah: perawat aktif, isian medis tetap milik DPJP."""
import json

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse

from pasien.models import CPPT, IgdAssessmentWorkflow
from pasien.services.igd_actions import perform_action
from pasien.services.igd_assessment_workflow import WorkflowValidation
from pasien.services.poli_rbac import (
    FILL_ROLES, PSIKOLOG, ROHANIAWAN, STEP_ACCESS, authorize_step, fill_roles, label_peran,
    resolve_role,
)
from pasien.tests_bedah_step10 import LANGKAH10, TTV_AKHIR, Langkah10Bedah
from pasien.tests_poli_workflow import TEST_STORAGES

ISIAN_PERAWAT = {
    'kondisi_akhir_bedah': 'STABIL_MEMBAIK', **TTV_AKHIR,
    'stabil_disposisi_bedah': 'YA', 'insiden_mutu_bedah': 'TIDAK_ADA',
}
DISPOSISI = ('disposisi_bedah', 'disposisi_poli', 'disposisi_alasan', 'disposisi_rs_tujuan',
             'disposisi_stabilisasi')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class KewenanganLangkah710BedahTest(Langkah10Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.psikolog_b = cls._account('psikolog_bedah', 'PSIKOLOG', cls.unit_b)
        cls.rohaniawan_b = cls._account('rohaniawan_bedah', 'ROHANIAWAN', cls.unit_b)
        cls.kasir_b = cls._account('kasir_bedah_710', 'PEREKAM_MEDIS', cls.unit_b)

    def post(self, user, langkah, fields, visit=None):
        visit = visit or self.visit_b
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_workflow_draft', args=[visit.pk, langkah]),
            data=json.dumps({'fields': fields, 'version': wf.version if wf else 0}),
            content_type='application/json')

    def halaman(self, user, langkah, visit=None):
        self.client.force_login(user)
        res = self.client.get(
            reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]),
            {'step': langkah, 'lapis': '12'})
        self.assertEqual(res.status_code, 200)
        return res

    def draf(self, langkah):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return ((wf.draft_payload if wf else {}) or {}).get(str(langkah), {})

    def test_perawat_mengisi_langkah_10_tanpa_disposisi(self):
        res = self.post(self.nurse_b, 10, ISIAN_PERAWAT)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf(10)['ttv_pulang_nadi'], TTV_AKHIR['ttv_pulang_nadi'])
        self.assertEqual(self.draf(10)['kondisi_akhir_bedah'], 'STABIL_MEMBAIK')

    def test_perawat_mengirim_disposisi_ditolak_403(self):
        self.simpan10(LANGKAH10)
        sebelum = self.draf(10)
        for nama in DISPOSISI:
            for nilai in ('RUJUK_KELUAR', ''):
                with self.subTest(nama=nama, nilai=nilai):
                    res = self.post(self.nurse_b, 10, {**ISIAN_PERAWAT, nama: nilai})
                    self.assertEqual(res.status_code, 403, res.content)
        self.assertEqual(self.draf(10), sebelum)

    def test_simpan_perawat_tidak_menghapus_disposisi_dpjp(self):
        self.simpan10({'disposisi_bedah': 'PULANG'})
        self.assertEqual(self.post(self.nurse_b, 10, ISIAN_PERAWAT).status_code, 200)
        self.assertEqual(self.draf(10)['disposisi_bedah'], 'PULANG')

    def test_simpan_perawat_tidak_mengubah_diagnosis_dpjp_di_langkah_8(self):
        medis = {'diagnosa_utama': 'Hernia inguinalis', 'lateralitas_diagnosis': 'KANAN',
                 'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA'}
        self.simpan(8, medis)
        self.assertEqual(self.post(self.nurse_b, 8, {'input_mode': 'MANUAL'}).status_code, 200)
        self.assertEqual(self.draf(8), {**medis, 'input_mode': 'MANUAL'})
        self.assertEqual(self.post(self.nurse_b, 8, {'diagnosa_utama': 'Lain'}).status_code, 403)
        self.assertEqual(self.draf(8)['diagnosa_utama'], 'Hernia inguinalis')

    def test_perawat_tidak_melihat_dan_tidak_dapat_finalisasi(self):
        self.assertNotContains(self.halaman(self.nurse_b, 10), 'data-poli-action="finalize"')
        self.assertContains(self.halaman(self.dpjp_b, 10), 'data-poli-action="finalize"')
        for operasi, fields in (('sign', {'section': 'MEDIS'}), ('finalize', {'resume': 'x'})):
            with self.subTest(operasi), self.assertRaises(PermissionDenied):
                self.aksi(operasi, fields, user=self.nurse_b)

    def test_petunjuk_menyebut_sp_b(self):
        res = self.halaman(self.kasir_b, 8)
        self.assertContains(res, 'DPJP Sp.B')
        self.assertNotContains(res, 'Sp.JP')
        self.assertContains(self.halaman(self.records, 8, self.visit), 'DPJP Sp.JP')
        self.assertEqual(label_peran('DPJP', self.visit_b), 'DPJP Sp.B')
        self.assertEqual(label_peran('DPJP', self.visit), 'DPJP Sp.JP')

    def test_perawat_membuka_langkah_8_tanpa_banner_baca(self):
        res = self.halaman(self.nurse_b, 8)
        self.assertNotContains(res, 'data-poli-readonly')
        self.assertContains(res, 'Diisi oleh DPJP.')
        self.assertRegex(res.content.decode(), r'name="diagnosa_utama" disabled')
        self.assertNotContains(res, 'data-poli-ai="diagnosis"')
        self.assertNotContains(self.halaman(self.dpjp_b, 8), 'Diisi oleh DPJP.')

    def test_jantung_tidak_mendapat_petunjuk_terkunci(self):
        self.assertNotContains(self.halaman(self.nurse, 9, self.visit), 'Diisi oleh')

    def test_saran_diagnosis_ai_hanya_dpjp(self):
        from klinis.services.ai_poli import saran_diagnosis
        for user in (self.nurse_b, self.psikolog_b):
            with self.subTest(user.username), self.assertRaises(PermissionDenied):
                saran_diagnosis(self.visit_b, None, user)

    def test_psikolog_dan_rohaniawan_dikenal(self):
        for user, peran in ((self.psikolog_b, PSIKOLOG), (self.rohaniawan_b, ROHANIAWAN)):
            with self.subTest(peran):
                self.assertEqual(resolve_role(user, self.visit_b), peran)
                self.assertIsNone(resolve_role(user, self.visit))
                self.assertEqual(self.post(user, 8, {'input_mode': 'MANUAL'}).status_code, 200)
                self.assertEqual(self.post(user, 10, ISIAN_PERAWAT).status_code, 403)
                self.assertEqual(
                    self.post(user, 8, {'input_mode': 'MANUAL'}, self.visit).status_code, 403)

    def test_psikolog_dan_rohaniawan_mencatat_sebagai_ppa_lain_bukan_diagnosis(self):
        for user in (self.psikolog_b, self.rohaniawan_b):
            with self.subTest(user.username):
                hasil = self.aksi('cppt', {'subjektif': 'Pendampingan.'}, user=user)
                self.assertEqual(CPPT.objects.get(pk=hasil['cppt_id']).profesi, 'LAINNYA')
                with self.assertRaises(PermissionDenied):
                    self.aksi('diagnosis_set', {'changes': [{
                        'op': 'upsert', 'temp_id': 'x', 'ranah': 'MEDIS', 'mode': 'MANUAL',
                        'text': 'Uji', 'code': '', 'is_primary': False}]}, user=user)

    def test_matriks_bedah(self):
        tambahan = {'PSIKOLOG', 'ROHANIAWAN'}
        self.assertEqual(fill_roles(8, self.visit_b),
                         {'PERAWAT', 'DPJP', 'FARMASI', 'GIZI', 'FISIOTERAPI'} | tambahan)
        self.assertEqual(fill_roles(9, self.visit_b), FILL_ROLES[9] | tambahan)
        self.assertEqual(fill_roles(10, self.visit_b), {'PERAWAT', 'DPJP'})
        for n in range(1, 8):
            self.assertEqual(fill_roles(n, self.visit_b), FILL_ROLES[n], n)

    def test_matriks_jantung_tidak_berubah(self):
        for n in range(1, 11):
            self.assertEqual(fill_roles(n, self.visit), FILL_ROLES[n], n)
            self.assertEqual(fill_roles(n), FILL_ROLES[n], n)
        self.assertEqual(FILL_ROLES[8], {'DPJP'})
        self.assertEqual(FILL_ROLES[10], {'DPJP'})


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class SimpanPerawatTidakTertahanBedahTest(Langkah10Bedah):
    """Ketidaksesuaian pada isian milik DPJP memperingatkan perawat, bukan menahan simpan."""

    post = KewenanganLangkah710BedahTest.post
    halaman = KewenanganLangkah710BedahTest.halaman
    draf = KewenanganLangkah710BedahTest.draf

    def workflow(self):
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)

    def disposisi_jadi_tidak_sesuai(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.simpan(9, {'rencana_tindak_lanjut_bedah': 'RUJUK_EKSTERNAL'})

    def test_rencana_berubah_perawat_tetap_menyimpan_dengan_peringatan(self):
        self.disposisi_jadi_tidak_sesuai()
        res = self.post(self.nurse_b, 10, {'ttv_pulang_nadi': 90})
        self.assertEqual(res.status_code, 200, res.content)
        peringatan = res.json()['warnings']
        self.assertEqual(len(peringatan), 1, peringatan)
        self.assertTrue(peringatan[0].startswith('Disposisi perlu ditinjau DPJP: '), peringatan)
        self.assertEqual(self.draf(10)['ttv_pulang_nadi'], 90)
        self.assertEqual(self.draf(10)['disposisi_bedah'], 'PULANG')

    def test_kondisi_tidak_lagi_memburuk_perawat_tetap_menyimpan(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({**LANGKAH10, 'kondisi_akhir_bedah': 'MEMBURUK_IGD',
                       'disposisi_bedah': 'RAWAT_INAP'})
        res = self.post(self.nurse_b, 10, {'kondisi_akhir_bedah': 'STABIL_MEMBAIK'})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()['warnings']), 1)
        self.assertEqual(self.draf(10)['kondisi_akhir_bedah'], 'STABIL_MEMBAIK')

    def test_perawat_mencatat_memburuk_setelah_dpjp_memilih_pulang(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        res = self.post(self.nurse_b, 10, {'kondisi_akhir_bedah': 'MEMBURUK_IGD'})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf(10)['kondisi_akhir_bedah'], 'MEMBURUK_IGD')

    def test_tanda_tangan_dan_finalisasi_ditolak_sampai_disposisi_dibetulkan(self):
        self.disposisi_jadi_tidak_sesuai()
        self.assertEqual(self.post(self.nurse_b, 10, {'ttv_pulang_nadi': 90}).status_code, 200)
        with self.assertRaises(WorkflowValidation) as ctx:
            self.aksi('sign', {'section': 'MEDIS'})
        self.assertIn('disposisi_bedah', ctx.exception.errors)
        with self.assertRaises(WorkflowValidation) as ctx:
            self.aksi('finalize', {'resume': 'x'})
        self.assertIn('Disposisi tidak sesuai', ' '.join(ctx.exception.errors['finalisasi']))
        self.simpan10({'disposisi_bedah': 'RUJUK_KELUAR', 'disposisi_rs_tujuan': 'RSUD Uji',
                       'disposisi_alasan': 'Alat.', 'disposisi_stabilisasi': 'Stabil.'})
        self.finalkan()
        self.assertEqual(self.workflow().status, 'FINAL')

    def test_simpan_dpjp_dengan_ketidaksesuaian_yang_sama_tetap_400(self):
        self.disposisi_jadi_tidak_sesuai()
        res = self.post(self.dpjp_b, 10, {'ttv_pulang_nadi': 90})
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn('disposisi_bedah', res.json()['fields'])

    def test_galat_isian_perawat_sendiri_tetap_400(self):
        res = self.post(self.nurse_b, 10, {'insiden_mutu_bedah': 'KNC'})
        self.assertEqual(res.status_code, 400, res.content)

    def test_simpan_tanpa_perubahan_tidak_menaikkan_versi_atau_menghapus_tanda_tangan(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.aksi('sign', {'section': 'MEDIS'})
        sebelum = self.workflow()
        self.assertIn('MEDIS', sebelum.signatures)
        for langkah, isian in ((10, {'ttv_pulang_nadi': LANGKAH10['ttv_pulang_nadi']}),
                               (8, {'input_mode': ''})):
            with self.subTest(langkah):
                res = self.post(self.nurse_b, langkah, isian)
                self.assertEqual(res.status_code, 200, res.content)
                sesudah = self.workflow()
                self.assertEqual(res.json()['version'], sebelum.version)
                self.assertEqual(sesudah.version, sebelum.version)
                self.assertEqual(sesudah.signatures, sebelum.signatures)

    def test_tombol_simpan_hanya_bila_ada_isian_yang_boleh_diubah(self):
        self.assertNotContains(self.halaman(self.nurse_b, 8), 'Simpan langkah 8')
        self.assertContains(self.halaman(self.dpjp_b, 8), 'Simpan langkah 8')
        self.assertContains(self.halaman(self.nurse_b, 10), 'Simpan langkah 10')
        # Metode input tetap dapat dipilih: perawat memakainya untuk formulir asuhannya.
        self.assertNotRegex(self.halaman(self.nurse_b, 8).content.decode(),
                            r'data-poli-mode="MANUAL"[^>]*disabled')

    def test_lima_isian_disposisi_terkunci_di_halaman_perawat(self):
        isi = self.halaman(self.nurse_b, 10).content.decode()
        for nama in DISPOSISI:
            with self.subTest(nama):
                self.assertRegex(isi, rf'name="{nama}"[^>]*disabled')

    def test_matriks_isi_hanya_lewat_fill_roles(self):
        self.assertNotIn('fill', STEP_ACCESS)
        with self.assertRaises(PermissionDenied):
            authorize_step(self.dpjp_b, self.visit_b, 11, 'fill')
