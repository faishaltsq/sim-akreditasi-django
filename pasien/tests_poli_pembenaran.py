"""Pembenaran audit Poli Jantung 1 Desember 2026.

Setiap tes menyatakan perilaku yang dapat diamati: kode respons HTTP, isi
``error`` pada JSON, variabel konteks, atau baris ORM. Fixture bersama diambil
dari ``tests_poli_workflow`` supaya data uji tidak digandakan.
"""
import json
import uuid
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from klinis.models import (
    ItemPenunjang, KasusTindakan, KategoriPenunjang, LayananProfesional, ProfessionalCareGrant,
    TarifPenunjang,
)

from .models import (
    CPPT, DischargeRecord, IgdAssessmentWorkflow, KunjunganPasien, OrderPenunjang,
    PenugasanDpjpEpisode, PharmacyServiceGrant,
)
from .services.edukasi_kardio import edukasi_proof
from .services.igd_assessment_workflow import WorkflowValidation, save_step
from .services.igd_finalization import missing_rajal_sections
from .services.poli_completeness import data_wajib_kurang, poli_completeness
from .tests_poli_langkah9_f6 import SOAP, Langkah9Fixture
from .tests_poli_workflow import TEST_STORAGES, PoliFixture
from .workflow_schemas import RAJAL_JANTUNG_STEPS

@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class PenolakanSimpanTest(PoliFixture):
    def _post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type='application/json')

    def test_simpan_draf_tanpa_dpjp_dibalas_json_beralasan(self):
        visit = self.make_visit('QA-BENAR-01', dpjp=False)
        self.client.force_login(self.nurse)
        res = self._post(reverse('pasien:poli_workflow_draft', args=[visit.pk, 2]),
                         {'fields': {'keluhan_utama': 'x'}, 'version': 0})
        self.assertEqual(res.status_code, 403)
        self.assertIn('DPJP', res.json()['error'])

    def test_aksi_tanpa_dpjp_dibalas_json_beralasan(self):
        visit = self.make_visit('QA-BENAR-02', dpjp=False)
        self.client.force_login(self.nurse)
        res = self._post(reverse('pasien:poli_workflow_action', args=[visit.pk]),
                         {'operation': 'sign', 'fields': {'section': 'MEDIS'},
                          'version': 0, 'request_id': str(uuid.uuid4())})
        self.assertEqual(res.status_code, 403)
        self.assertIn('DPJP', res.json()['error'])


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class ModeBacaTest(PoliFixture):
    def _buka(self, visit, step):
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})

    def test_tanpa_dpjp_tidak_menawarkan_simpan(self):
        visit = self.make_visit('QA-BENAR-03', dpjp=False)
        self.client.force_login(self.nurse)
        res = self._buka(visit, 2)
        self.assertFalse(res.context['can_fill'])
        self.assertContains(res, 'DPJP belum ditetapkan')
        self.assertNotContains(res, 'Simpan langkah 2')

    def test_admin_melihat_alasan_hanya_baca(self):
        self.client.force_login(self.admin)
        self.assertContains(self._buka(self.visit, 10), 'hanya dapat membaca')

    def test_dokter_lain_melihat_alasan(self):
        self.client.force_login(self.other_doctor)
        self.assertContains(self._buka(self.visit, 8), 'bukan DPJP')

    def test_dpjp_tidak_melihat_banner(self):
        self.client.force_login(self.dpjp_user)
        res = self._buka(self.visit, 10)
        self.assertTrue(res.context['can_fill'])
        self.assertNotContains(res, 'data-poli-readonly')


# F6.1: episode POLI-JANTUNG baru belum punya workflow. Panel CPPT harus
# tetap tampil, dan aksi ``cppt_create`` versi 0 harus membuat workflow jalur
# jantung lebih dulu dengan DPJP aktif sebagai syarat.

@override_settings(
    POLI_JANTUNG_WORKFLOW_ENABLED=True,
    IGD_PROFESSIONAL_CARE_ENABLED=False,
    STORAGES=TEST_STORAGES,
)
class CpptEpisodeBaruTest(Langkah9Fixture):
    """F6.1/F6.2: CPPT pada episode baru, tertutup tanpa DPJP dan di unit lain."""

    def _body(self, **overrides):
        body = {
            'operation': 'cppt_create',
            'fields': {
                'service_id': self.service.pk,
                'format_code': 'SOAP',
                'payload': dict(SOAP),
            },
            'version': 0,
            'request_id': str(uuid.uuid4()),
        }
        body.update(overrides)
        return body

    def _post(self, visit, **overrides):
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[visit.pk]),
            data=json.dumps(self._body(**overrides)), content_type='application/json',
        )

    def _new_visit(self, unit, no_kunjungan, poliklinik):
        return KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan=no_kunjungan, jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=unit,
            poliklinik=poliklinik, penjamin='BPJS',
        )

    def test_form_cppt_tampil_pada_episode_baru(self):
        self.client.force_login(self.doctor)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'data-poli-cppt-form')

    def test_cppt_create_pada_episode_baru(self):
        self.client.force_login(self.doctor)
        res = self._post(self.visit)
        self.assertEqual(res.status_code, 200, res.content[:400])
        self.assertEqual(CPPT.objects.filter(kunjungan=self.visit).count(), 1)
        workflow = self.workflow()
        self.assertIsNotNone(workflow)
        self.assertEqual(workflow.service_line, 'RAJAL_JANTUNG')

    def test_cppt_tanpa_dpjp_ditolak(self):
        visit = self._new_visit(self.unit, 'QA-L9-002', 'POLI-JANTUNG')
        self.client.force_login(self.doctor)
        res = self._post(visit)
        self.assertEqual(res.status_code, 403)
        self.assertFalse(CPPT.objects.filter(kunjungan=visit).exists())
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=visit).exists())

    def test_rajal_unit_lain_tetap_ditolak(self):
        unit = UnitKerja.objects.get_or_create(
            code='POLI-PD', defaults={'name': 'Poliklinik Penyakit Dalam', 'level': 3},
        )[0]
        visit = self._new_visit(unit, 'QA-L9-003', 'POLI-PD')
        today = timezone.localdate()
        PenugasanDpjpEpisode.objects.create(
            visit=visit, doctor=self.doctor, unit=unit, assignment_type='PRIMARY',
            valid_from=today, valid_until=today + timedelta(days=30), is_active=True,
            source_version='QA-L9-PD', assigned_by=self.admin,
        )
        self.client.force_login(self.doctor)
        res = self._post(visit)
        self.assertEqual(res.status_code, 403)
        self.assertFalse(CPPT.objects.filter(kunjungan=visit).exists())


NAMA_BARIS_KESIAPAN = (
    'akun dokter aktif',
    'kunjungan jantung aktif tanpa dpjp',
    'layanan profesional aktif ditinjau',
    'grant cppt di unit',
    'item penunjang dapat diorder',
    'tarif penunjang',
    'tarif tindakan poli',
    'depo farmasi',
)


class KesiapanPoliJantungTests(TestCase):
    """Perintah pemeriksaan kesiapan hanya membaca dan melaporkan nol."""

    def test_kesiapan_melaporkan_nol_dan_tidak_menulis(self):
        model_terkait = (
            get_user_model(),
            KunjunganPasien,
            PenugasanDpjpEpisode,
            PharmacyServiceGrant,
            LayananProfesional,
            ProfessionalCareGrant,
            ItemPenunjang,
            TarifPenunjang,
            KasusTindakan,
        )
        sebelum = {m._meta.label_lower: m.objects.count() for m in model_terkait}
        keluaran = StringIO()

        call_command('cek_kesiapan_poli_jantung', stdout=keluaran)

        baris = [b for b in keluaran.getvalue().splitlines() if b.strip()]
        self.assertIn('layanan profesional aktif ditinjau: 0', baris)
        for nama in NAMA_BARIS_KESIAPAN:
            cocok = [b for b in baris if b.startswith(f'{nama}: ')]
            self.assertEqual(len(cocok), 1, f'baris "{nama}" harus muncul tepat satu kali')
        sesudah = {m._meta.label_lower: m.objects.count() for m in model_terkait}
        self.assertEqual(sebelum, sesudah)


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class LangkahSatuHanyaBacaTest(PoliFixture):
    """Task 6: Langkah 01 hanya menampilkan data pendaftaran."""

    def _buka(self, visit, step):
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})

    def test_langkah1_tanpa_dropdown_penjamin(self):
        self.client.force_login(self.nurse)
        res = self._buka(self.visit, 1)
        for nama in ('penjamin', 'jenis_kunjungan_klinis', 'asal_rujukan', 'status_rujukan'):
            self.assertNotContains(res, f'name="{nama}"')
        self.assertContains(res, 'data-poli-registrasi')
        self.assertContains(res, self.patient.no_rm)
        self.assertContains(res, self.unit.code)
        self.assertContains(res, 'Belum tercatat')
        self.assertNotContains(res, 'Simpan langkah 1')
        self.assertNotContains(res, 'tidak memiliki isian Lapis 2')

    def test_ringkasan_pendaftaran_hanya_di_langkah1(self):
        self.client.force_login(self.nurse)
        self.assertNotContains(self._buka(self.visit, 2), 'data-poli-registrasi')

    def test_finalisasi_tidak_menuntut_langkah1(self):
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit, origin_unit=self.unit, service_line='RAJAL_JANTUNG')
        kurang = missing_rajal_sections(workflow)
        self.assertNotIn('step_1', kurang)
        self.assertIn('step_2', kurang)
        self.assertIn(1, poli_completeness(workflow).filled_steps)
        self.assertIn(1, poli_completeness(None).filled_steps)

    def test_draf_lama_langkah1_tidak_rusak(self):
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit, origin_unit=self.unit, service_line='RAJAL_JANTUNG',
            draft_payload={'1': {'penjamin': 'BPJS'}})
        self.client.force_login(self.nurse)
        for step in (1, 3):
            res = self._buka(self.visit, step)
            self.assertEqual(res.status_code, 200)
        self.assertNotIn(1, [item['number'] for item in res.context['missing_sections']])
        workflow.refresh_from_db()
        self.assertEqual(workflow.draft_payload, {'1': {'penjamin': 'BPJS'}})


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class RencanaDiLangkah9Test(PoliFixture):
    """Task 7 (K1): judul 08/09 dan isian rencana di Langkah 09."""

    def _simpan(self, user, step, fields, version=0):
        return save_step(self.visit.pk, user, step, fields, version, service_line='RAJAL_JANTUNG')

    def test_judul_langkah_8_dan_9(self):
        self.assertEqual(RAJAL_JANTUNG_STEPS[8].title, 'Penetapan Diagnosis')
        self.assertEqual(RAJAL_JANTUNG_STEPS[9].title, 'Rencana dan Pelaksanaan (CPPT)')
        for nama in ('rencana_tindak_lanjut', 'rencana_terapi', 'terapi_status',
                     'edukasi', 'edukasi_penerima', 'jadwal_kontrol'):
            self.assertNotIn(nama, RAJAL_JANTUNG_STEPS[8].field_names)
            self.assertIn(nama, RAJAL_JANTUNG_STEPS[9].field_names)

    def test_perawat_tidak_bisa_menulis_field_rencana_di_langkah9(self):
        workflow = self._simpan(self.nurse, 9, {'cppt_ringkas': 'Edukasi diet.'})
        with self.assertRaises(PermissionDenied):
            self._simpan(self.nurse, 9, {'jadwal_kontrol': 'H7'}, workflow.version)
        workflow.refresh_from_db()
        self.assertEqual(workflow.draft_payload['9'], {'cppt_ringkas': 'Edukasi diet.'})
        self.assertFalse(DischargeRecord.objects.filter(kunjungan=self.visit).exists())

    def test_perawat_melihat_field_rencana_terkunci(self):
        self.client.force_login(self.nurse)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]),
                              {'step': 9, 'lapis': '12'})
        self.assertContains(res, 'id="poli-field-jadwal_kontrol" name="jadwal_kontrol" disabled')
        self.assertContains(res, 'id="poli-field-cppt_ringkas" name="cppt_ringkas">')
        self.assertNotContains(res, 'data-poli-rx-save')

    def test_resep_hanya_di_langkah9_untuk_dpjp(self):
        self.client.force_login(self.dpjp_user)
        url = reverse('pasien:poli_workflow', args=[self.visit.pk])
        delapan = self.client.get(url, {'step': 8})
        self.assertContains(delapan, 'data-poli-diagnosis')
        self.assertNotContains(delapan, 'poli-rx-heading')
        sembilan = self.client.get(url, {'step': 9, 'lapis': '12'})
        self.assertContains(sembilan, 'data-poli-rx-save')
        self.assertContains(sembilan, 'poli-edu-heading')
        self.assertContains(sembilan, 'poli-skdp-heading')

    def test_edukasi_lama_di_langkah8_tetap_terbaca(self):
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit, origin_unit=self.unit, service_line='RAJAL_JANTUNG',
            draft_payload={'8': {'edukasi': ['TANDA_BAHAYA_IGD'], 'edukasi_penerima': 'Istri',
                                 'jadwal_kontrol': 'H14'}})
        bukti = edukasi_proof(self.visit, workflow)
        self.assertEqual([row['code'] for row in bukti['edukasi']], ['TANDA_BAHAYA_IGD'])
        self.assertEqual(bukti['penerima'], 'Istri')
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]),
                              {'step': 9, 'lapis': '12'})
        self.assertContains(res, '<option value="H14" selected>')

    def test_jadwal_kontrol_di_langkah9_menerbitkan_skdp(self):
        workflow = self._simpan(self.dpjp_user, 8, {'diagnosa_utama': 'Gagal jantung'})
        self._simpan(self.dpjp_user, 9, {'jadwal_kontrol': 'H30'}, workflow.version)
        record = DischargeRecord.objects.get(kunjungan=self.visit)
        self.assertTrue(record.skdp_nomor)
        self.assertEqual(record.skdp_diagnosa, 'Gagal jantung')




def _versi_episode(visit):
    """Versi workflow RAJAL_JANTUNG untuk aksi diagnosis yang diuji langsung."""
    workflow = (
        IgdAssessmentWorkflow.objects
        .filter(kunjungan=visit, service_line='RAJAL_JANTUNG')
        .order_by('-pk')
        .first()
    )
    return workflow.version if workflow else 0


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class Icd10DanRanahDiagnosisTests(PoliFixture):
    def test_cari_icd10_master(self):
        from klinis.models import MasterIcd10

        baris, _ = MasterIcd10.objects.get_or_create(
            kode='I50.0', defaults={'nama': 'Congestive heart failure'})
        url = reverse('pasien:api_icd10_master')
        self.client.force_login(self.dpjp_user)

        # Kueri di bawah dua huruf tidak menghasilkan saran.
        self.assertEqual(self.client.get(url, {'q': 'i'}).json(), [])

        hasil = self.client.get(url, {'q': 'i50'}).json()
        self.assertLessEqual(len(hasil), 10)
        self.assertTrue(hasil)
        self.assertEqual(set(hasil[0]), {'kode', 'nama'})
        self.assertIn({'kode': baris.kode, 'nama': baris.nama}, hasil)

        # Nama juga dicari tanpa peduli huruf besar.
        self.assertIn(
            {'kode': baris.kode, 'nama': baris.nama},
            self.client.get(url, {'q': baris.nama.upper()}).json(),
        )

        # Kategori diagnosis utama menyaring awalan kode.
        self.assertEqual(self.client.get(url, {'q': 'i50', 'kategori': 'I10'}).json(), [])
        self.assertIn(
            {'kode': baris.kode, 'nama': baris.nama},
            self.client.get(url, {'q': 'i50', 'kategori': 'I50'}).json(),
        )

        self.client.logout()
        self.assertEqual(self.client.get(url, {'q': 'i50'}).status_code, 302)

    def test_perawat_isi_keperawatan_tidak_bisa_medis(self):
        from pasien.services.igd_actions import perform_action

        medis_awal = self.visit.diagnoses.filter(active=True, ranah='MEDIS').count()
        perform_action(
            self.visit.pk, self.nurse, 'diagnosis_set',
            {'changes': [{
                'op': 'upsert',
                'temp_id': 'dx-perawat-1',
                'ranah': 'KEPERAWATAN',
                'mode': 'MANUAL',
                'text': 'Pola napas tidak efektif',
                'code': 'D.0005',
                'is_primary': False,
            }]},
            _versi_episode(self.visit), str(uuid.uuid4()), service_line='RAJAL_JANTUNG',
        )
        perawat = (
            self.visit.diagnoses.filter(active=True, ranah='KEPERAWATAN')
            .order_by('-pk').first()
        )
        self.assertIsNotNone(perawat)
        self.assertEqual(perawat.nama, 'Pola napas tidak efektif')
        self.assertEqual(perawat.kode, 'D.0005')
        self.assertFalse(perawat.is_primary)

        # Ranah medis tetap milik DPJP, bukan perawat.
        with self.assertRaises(PermissionDenied):
            perform_action(
                self.visit.pk, self.nurse, 'diagnosis_set',
                {'changes': [{
                    'op': 'upsert',
                    'temp_id': 'dx-perawat-2',
                    'ranah': 'MEDIS',
                    'mode': 'MANUAL',
                    'text': 'Hipertensi esensial',
                    'is_primary': False,
                }]},
                _versi_episode(self.visit), str(uuid.uuid4()), service_line='RAJAL_JANTUNG',
            )
        self.assertEqual(
            self.visit.diagnoses.filter(active=True, ranah='MEDIS').count(), medis_awal)

    def test_diagnosis_utama_hanya_medis_dan_tunggal(self):
        from pasien.services.igd_actions import perform_action
        from pasien.services.igd_assessment_workflow import WorkflowValidation

        self.visit.diagnoses.filter(active=True, is_primary=True).update(is_primary=False)

        def kirim(user, changes):
            return perform_action(
                self.visit.pk, user, 'diagnosis_set', {'changes': changes},
                _versi_episode(self.visit), str(uuid.uuid4()), service_line='RAJAL_JANTUNG',
            )

        kirim(self.dpjp_user, [{
            'op': 'upsert',
            'temp_id': 'dx-dpjp-1',
            'ranah': 'MEDIS',
            'mode': 'MANUAL',
            'text': 'Gagal jantung kronik',
            'is_primary': True,
        }])
        utama = self.visit.diagnoses.get(active=True, is_primary=True)
        self.assertEqual(utama.ranah, 'MEDIS')
        self.assertEqual(utama.nama, 'Gagal jantung kronik')
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.diagnosa_masuk, 'Gagal jantung kronik')

        # Ranah non-medis tidak boleh menjadi diagnosis utama.
        with self.assertRaises(WorkflowValidation):
            kirim(self.nurse, [{
                'op': 'upsert',
                'temp_id': 'dx-perawat-utama',
                'ranah': 'KEPERAWATAN',
                'mode': 'MANUAL',
                'text': 'Nyeri akut',
                'code': 'D.0077',
                'is_primary': True,
            }])

        # Diagnosis utama kedua ditolak; yang lama tetap utama.
        with self.assertRaises(WorkflowValidation):
            kirim(self.dpjp_user, [{
                'op': 'upsert',
                'temp_id': 'dx-dpjp-2',
                'ranah': 'MEDIS',
                'mode': 'MANUAL',
                'text': 'Fibrilasi atrium',
                'is_primary': True,
            }])
        self.assertEqual(
            self.visit.diagnoses.filter(active=True, is_primary=True).count(), 1)
        self.assertEqual(
            self.visit.diagnoses.get(active=True, is_primary=True).nama, 'Gagal jantung kronik')


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class DiagnosisPendampingTambahanTest(PoliFixture):
    """Diagnosis pendamping tidak boleh mengubah diagnosis masuk kunjungan."""

    def test_diagnosis_keperawatan_tidak_menghapus_diagnosa_masuk(self):
        from .services.igd_actions import perform_action

        self.visit.diagnosa_masuk = 'Observasi nyeri dada'
        self.visit.save(update_fields=['diagnosa_masuk'])
        perform_action(
            self.visit.pk, self.nurse, 'diagnosis_set',
            {'changes': [{'op': 'upsert', 'temp_id': 'k1', 'ranah': 'KEPERAWATAN', 'mode': 'MANUAL',
                          'code': '', 'text': 'Intoleransi aktivitas', 'is_primary': False}]},
            0, str(uuid.uuid4()), service_line='RAJAL_JANTUNG')
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.diagnosa_masuk, 'Observasi nyeri dada')

    def test_tanpa_dpjp_tidak_ada_ranah_yang_ditawarkan(self):
        visit = self.make_visit('QA-BENAR-08', dpjp=False)
        self.client.force_login(self.nurse)
        res = self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': 8})
        self.assertEqual(res.context['ranah_boleh'], [])
        self.assertNotContains(res, 'data-poli-dx-ranah')


#: Isian wajib minimal Langkah 02 sampai 07 (K5).
DATA_WAJIB_LENGKAP = {
    2: {'keluhan_utama': 'Nyeri dada kiri', 'alur_awal': 'LANJUT_POLI'},
    3: {'anamnesis_rps': 'Nyeri sejak pagi.', 'alergi_status': 'TIDAK_ADA'},
    4: {'ttv_sistole': 128, 'ttv_diastole': 82, 'ttv_nadi': 88, 'ttv_rr': 18,
        'ttv_suhu': 36.6, 'ttv_spo2': 98},
    5: {'risiko_jatuh_kategori': 'RENDAH', 'skrining_gizi_kategori': 'TIDAK_BERISIKO'},
    6: {'keadaan_umum_kardio': 'CM_BAIK', 'bunyi_jantung': 'REGULER_TANPA_TAMBAHAN',
        'bunyi_napas': 'VESIKULER'},
    7: {'penunjang_catatan': 'EKG 12 sadapan.'},
}


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class DataWajibSebelumDiagnosisTest(PoliFixture):
    """Task 9 (K5): data wajib Langkah 01 sampai 07 sebelum diagnosis dikunci."""

    def _isi(self, tanpa=()):
        version = 0
        for step, fields in DATA_WAJIB_LENGKAP.items():
            if step in tanpa:
                continue
            workflow = save_step(self.visit.pk, self.dpjp_user, step, dict(fields), version,
                                 service_line='RAJAL_JANTUNG')
            version = workflow.version
        return version

    def _tanda_tangan(self, version, **extra):
        from .services.igd_actions import perform_action

        return perform_action(self.visit.pk, self.dpjp_user, 'sign', {'section': 'MEDIS', **extra},
                              version, str(uuid.uuid4()), service_line='RAJAL_JANTUNG')

    def _workflow(self):
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)

    def test_tanda_tangan_ditolak_saat_ttv_kosong(self):
        version = self._isi(tanpa=(4,))
        with self.assertRaises(WorkflowValidation) as ctx:
            self._tanda_tangan(version)
        pesan = ' '.join(ctx.exception.errors['data_wajib'])
        self.assertIn('Langkah 04: Sistole', pesan)
        self.assertNotIn('Langkah 02', pesan)
        self.assertEqual(self._workflow().signatures, {})

    def test_data_lengkap_dapat_ditandatangani(self):
        self._tanda_tangan(self._isi())
        self.assertIn('MEDIS', self._workflow().signatures)

    def test_pengecualian_beralasan_meloloskan(self):
        version = self._isi(tanpa=(4,))
        alasan = {'step_4': 'Resusitasi berlangsung, tanda vital menyusul.'}
        self._tanda_tangan(version, exemptions=alasan)
        self.assertIn('MEDIS', self._workflow().signatures)
        self.assertEqual(self._workflow().exemptions, alasan)

    def test_order_penunjang_aktif_memenuhi_langkah7(self):
        self._isi(tanpa=(7,))
        self.assertEqual([n for n, _ in data_wajib_kurang(self._workflow())], [7])
        OrderPenunjang.objects.create(kunjungan=self.visit, jenis='EKG', nama_pemeriksaan='EKG')
        self.assertEqual(data_wajib_kurang(self._workflow()), [])

    def test_daftar_kekurangan_tampil_di_langkah8(self):
        self._isi(tanpa=(4,))
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 8})
        self.assertContains(res, 'data-poli-data-wajib')
        self.assertContains(res, '?step=4&amp;lapis=12')
        self.assertContains(res, 'SpO2')




@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class PoliOrderPenunjangTests(PoliFixture):
    """Layar order penunjang jantung Lapis 1 dan Lapis 2 (Task 11)."""

    def setUp(self):
        super().setUp()
        for code, name in (('LAB-BDRS', 'Laboratorium'), ('RAD', 'Radiologi')):
            UnitKerja.objects.get_or_create(code=code, defaults={'name': name, 'level': 3})
        call_command('seed_poli_jantung_penunjang', reviewer=self.admin.username, verbosity=0)
        self.ekg = ItemPenunjang.objects.get(kode='kardio-ekg-12-lead')
        self.tte = ItemPenunjang.objects.get(kode='kardio-tte')

    def kirim_order(self, user, items, version=0):
        client = self.client_class()
        client.force_login(user)
        payload = {
            'operation': 'order_batch',
            'fields': {'items': items},
            'version': version,
            'request_id': str(uuid.uuid4()),
        }
        return client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_order_membuat_orderpenunjang_dan_tagihan_sesuai_penjamin(self):
        from pasien.services.poli_penunjang import daftar_order

        TarifPenunjang.objects.create(
            item=self.ekg, penjamin='UMUM',
            nominal=Decimal('150000'), valid_from=timezone.localdate(),
        )
        response = self.kirim_order(self.dpjp_user, [
            {'item_id': self.ekg.pk, 'prioritas': 'CITO',
             'indication': 'Nyeri dada tipikal', 'preparation': {}},
        ])
        self.assertEqual(response.status_code, 200, response.content)
        order = OrderPenunjang.objects.get(kunjungan=self.visit)
        self.assertEqual(order.ordered_by_id, self.dpjp_user.pk)
        self.assertEqual(order.prioritas, 'CITO')
        baris = daftar_order(self.visit)
        self.assertEqual(len(baris), 1)
        self.assertEqual(baris[0]['tagihan'], Decimal('150000'))

    def test_tanpa_tarif_tidak_menagih(self):
        from pasien.services.poli_penunjang import daftar_order

        response = self.kirim_order(self.dpjp_user, [
            {'item_id': self.ekg.pk, 'prioritas': 'RUTIN',
             'indication': 'Screening preoperatif', 'preparation': {}},
        ])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(OrderPenunjang.objects.filter(kunjungan=self.visit).exists())
        self.assertIsNone(daftar_order(self.visit)[0]['tagihan'])

    def test_perawat_tidak_bisa_order(self):
        response = self.kirim_order(self.nurse, [
            {'item_id': self.ekg.pk, 'prioritas': 'RUTIN',
             'indication': 'Palpitasi', 'preparation': {}},
        ])
        self.assertEqual(response.status_code, 403)
        self.assertFalse(OrderPenunjang.objects.filter(kunjungan=self.visit).exists())

    def test_status_ekg_mengikuti_order(self):
        from pasien.services.poli_penunjang import kartu_penunjang

        self.assertEqual(kartu_penunjang(self.visit)['ekg']['status'], 'Belum Diorder')
        response = self.kirim_order(self.dpjp_user, [
            {'item_id': self.ekg.pk, 'prioritas': 'RUTIN',
             'indication': 'Palpitasi', 'preparation': {}},
        ])
        self.assertEqual(response.status_code, 200, response.content)
        kartu = kartu_penunjang(self.visit)
        self.assertEqual(kartu['ekg']['status'], 'Diorder / Menunggu')
        self.assertEqual(kartu['ekg']['item_id'], self.ekg.pk)
        OrderPenunjang.objects.filter(kunjungan=self.visit).update(status='SELESAI')
        self.assertEqual(kartu_penunjang(self.visit)['ekg']['status'], 'Selesai Terbaca')
        OrderPenunjang.objects.filter(kunjungan=self.visit).update(status='BATAL')
        self.assertEqual(kartu_penunjang(self.visit)['ekg']['status'], 'Dibatalkan')

    def test_katalog_hanya_cabang_kardio(self):
        self.client.force_login(self.dpjp_user)
        url = reverse('pasien:poli_penunjang_katalog', args=[self.visit.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        baris = response.json()['results']
        self.assertTrue(baris)
        self.assertTrue(all(row['kode'].startswith('kardio-') for row in baris))
        luar = KategoriPenunjang.objects.create(
            kode='umum-lab', nama='Laboratorium Umum', level=1, active=True,
        )
        salah = self.client.get(url, {'parent': luar.pk})
        self.assertEqual(salah.status_code, 400)

    def test_langkah7_menampilkan_kartu(self):
        self.client.force_login(self.dpjp_user)
        response = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 7}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'EKG 12-Sadapan')
        self.assertContains(response, 'data-poli-kartu="ekg"')
        self.assertContains(response, 'Ekokardiografi TTE')
        self.assertContains(response, 'Belum Diorder')
