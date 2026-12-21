"""Uji spec v2.2 modul POLI-JANTUNG (Task 1 sampai 7).

Fixture bersama ada di ``PoliV22Fixture``; kelas uji berikutnya mewarisinya.
"""
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser

from django.conf import settings
from django.contrib.staticfiles.storage import StaticFilesStorage
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.layanan_unit import alias_index, resolve_code
from pasien.models import (
    POLIKLINIK_CHOICES, IgdAssessmentWorkflow, KunjunganPasien, OrderPenunjang, Pasien,
)
from pasien.services.poli_completeness import poli_completeness

from .tests_poli_workflow import TEST_STORAGES, PoliFixture


class PoliV22Fixture(PoliFixture):
    """Login perawat POLI-JANTUNG sebelum tiap uji."""

    def setUp(self):
        self.client.force_login(self.nurse)


@override_settings(STORAGES=TEST_STORAGES)
class SidebarPoliMenuTests(PoliV22Fixture):
    URL = '/pasien/rajal/'

    def test_sidebar_link_targets_unit_code(self):
        resp = self.client.get(self.URL)
        self.assertContains(resp, 'href="/pasien/rajal/?poli=POLI_JANTUNG"')
        self.assertContains(resp, '>Poli Spesialis Jantung<')
        self.assertNotContains(resp, '?poli=Jantung"')

    def test_sidebar_link_lists_same_rows_as_pill(self):
        visit = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-V22-ANAK', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit, poliklinik='POLI_ANAK',
        )
        self._assign_dpjp(visit, self.dpjp_user)
        resp = self.client.get(self.URL + '?poli=POLI_JANTUNG')
        rows = [k for k in resp.context['pasien_rajal_list'] if k.pk == visit.pk]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            len(resp.context['pasien_rajal_list']),
            resp.context['poli_counts']['POLI_JANTUNG']['count'])
        self.assertGreaterEqual(len(resp.context['pasien_rajal_list']), 1)

    def test_sidebar_active_state_for_every_alias(self):
        for alias in ('POLI_JANTUNG', 'Poli%20Jantung%20%26%20Pembuluh%20Darah'):
            with self.subTest(alias=alias):
                resp = self.client.get(f'{self.URL}?poli={alias}')
                self.assertEqual(resp.context['sidebar_poli_active'], 'POLI-JANTUNG')
                html = resp.content.decode()
                self.assertRegex(
                    html,
                    r'href="/pasien/rajal/\?poli=POLI_JANTUNG" class="nav-link active" '
                    r'aria-current="page">Poli Spesialis Jantung<')

    def test_other_poli_links_use_codes(self):
        codes = ['POLI_PARU', 'POLI_PENYAKIT_DALAM', 'POLI_BEDAH', 'POLI_ANAK',
                 'POLI_OBGYN', 'POLI_MATA', 'POLI_SARAF']
        valid = {c for c, _ in POLIKLINIK_CHOICES}
        index = alias_index()
        resp = self.client.get(self.URL)
        for code in codes:
            with self.subTest(code=code):
                self.assertIn(code, valid)
                self.assertIsNotNone(resolve_code(code, None, index))
                self.assertContains(resp, f'href="/pasien/rajal/?poli={code}"')


@override_settings(STORAGES=TEST_STORAGES)
class LegacyActionReplacementTests(PoliV22Fixture):
    """Task 2: modul 10 langkah menggantikan modal lama di antrean jantung."""

    URL = '/pasien/rajal/'
    LEGACY_MODALS = ('modalSoap', 'modalOrderR', 'modalPulangR')

    @classmethod
    def setUpClass(cls):
        # CI atau shell dapat menyetel flag; uji default tidak boleh bergantung padanya.
        cls._saved_flag_env = os.environ.pop('POLI_JANTUNG_WORKFLOW_ENABLED', None)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        if cls._saved_flag_env is not None:
            os.environ['POLI_JANTUNG_WORKFLOW_ENABLED'] = cls._saved_flag_env

    def test_flag_defaults_on(self):
        env = os.environ.copy()
        env.pop('POLI_JANTUNG_WORKFLOW_ENABLED', None)
        hasil = subprocess.run(
            [sys.executable, '-c',
             'import config.settings as s; print(s.POLI_JANTUNG_WORKFLOW_ENABLED)'],
            cwd=str(settings.BASE_DIR), env=env, capture_output=True, text=True,
        )
        self.assertEqual(hasil.returncode, 0, hasil.stderr)
        self.assertEqual(hasil.stdout.strip(), 'True')

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
    def test_poli_row_has_no_legacy_modals(self):
        resp = self.client.get(self.URL)
        pk = self.visit.pk
        self.assertTrue(
            [k for k in resp.context['pasien_rajal_list'] if k.pk == pk][0].poli_deep_link)
        for prefix in self.LEGACY_MODALS:
            self.assertNotContains(resp, f'{prefix}{pk}')
        self.assertNotContains(resp, 'jalur lama')
        self.assertNotContains(resp, 'modal lama')
        soap_step = poli_completeness(None).soap_step
        base = f'/pasien/kunjungan/{pk}/asesmen-poli/'
        for step in (1, soap_step, 7, 10):
            self.assertContains(resp, f'href="{base}?step={step}"')

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True)
    def test_non_jantung_row_keeps_legacy_modals(self):
        paru = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-V22-PARU', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.other_unit, poliklinik='POLI_PARU',
        )
        self.client.force_login(self.admin)
        resp = self.client.get(self.URL)
        self.assertContains(resp, f'modalSoap{paru.pk}')
        self.assertFalse(
            [k for k in resp.context['pasien_rajal_list'] if k.pk == paru.pk][0].poli_deep_link)

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=False)
    def test_flag_off_restores_legacy(self):
        resp = self.client.get(self.URL)
        self.assertContains(resp, f'modalSoap{self.visit.pk}')
        self.assertNotContains(resp, 'asesmen-poli/')


# ── Task 3: penyelarasan field v2.2 ──────────────────────────────────────────

def _jantung_field(step, name):
    from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS
    return next(item for item in RAJAL_JANTUNG_STEPS[step].fields if item.name == name)


def _labels(name, codes):
    from pasien.workflow_schemas import STEP_LABELS
    return [STEP_LABELS[name][code] for code in codes]


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class V22FieldAlignmentTests(PoliV22Fixture):
    def save(self, step, fields, version=0, visit=None):
        from pasien.services.igd_assessment_workflow import save_step
        return save_step((visit or self.visit).pk, self.nurse, step, fields, version,
                         service_line='RAJAL_JANTUNG')

    def get_step(self, step, visit=None):
        pk = (visit or self.visit).pk
        return self.client.get(f'/pasien/kunjungan/{pk}/asesmen-poli/?step={step}')

    def test_jenis_kunjungan_options_v22(self):
        field = _jantung_field(1, 'jenis_kunjungan_klinis')
        self.assertEqual(field.choices, ('BARU', 'KONTROL_RUTIN', 'KONSUL_ANTAR_POLI', 'PASCA_RANAP'))
        self.assertEqual(_labels('jenis_kunjungan_klinis', field.choices), [
            'Kunjungan Baru', 'Kontrol Rutin', 'Konsultasi Antar-Poli',
            'Kunjungan Pasca-Rawat Inap (Kontrol Post-Op/Cath Lab)'])

    def test_legacy_code_still_valid(self):
        field = _jantung_field(1, 'jenis_kunjungan_klinis')
        self.assertEqual(field.clean('LAMA'), ('LAMA', None))
        self.assertEqual(field.clean('KONTROL'), ('KONTROL', None))
        self.assertIsNone(field.clean('NGAWUR')[0])
        self.save(1, {'jenis_kunjungan_klinis': 'LAMA'})
        # Langkah 01 tidak lagi dirender sebagai isian; tampilan kode lama
        # diperiksa pada field warisan Langkah 02.
        lama = _jantung_field(2, 'cara_datang')
        dipakai = set(_jantung_field(2, 'mobilitas_datang').choices)
        kode = next(item for item in lama.legacy_choices if item not in dipakai)
        self.save(2, {'cara_datang': kode}, self.workflow_for(self.visit).version)
        resp = self.get_step(2)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        # Opsi kode lama tetap terpilih dan TIDAK disabled (disabled tidak terkirim).
        self.assertRegex(html, rf'<option value="{kode}"[^>]*\bselected\b[^>]*>[^<]*\(kode lama\)')
        self.assertNotRegex(html, rf'<option value="{kode}"[^>]*\bdisabled\b')
        # Draf tanpa nilai itu tidak pernah menawarkan kode lama.
        fresh = self.get_step(2, self.make_visit('QA-V22-FRESH'))
        self.assertNotContains(fresh, f'value="{kode}"')
        self.assertNotContains(fresh, '(kode lama)')
        # Menyimpan ulang langkah yang sama tetap lolos validasi.
        version = self.workflow_for(self.visit).version
        again = self.save(1, {'jenis_kunjungan_klinis': 'LAMA', 'asal_rujukan': 'FKTP'}, version)
        self.assertEqual(again.draft_payload['1']['jenis_kunjungan_klinis'], 'LAMA')

    def test_penjamin_perusahaan(self):
        from decimal import Decimal
        from klinis.models import KasusTersering, KasusTindakan, KelompokLayanan, MasterIcd10, MasterIcd9
        from klinis.services.tarif import resolve
        from pasien.workflow_schemas import PENJAMIN_CHOICES
        self.assertIn(('PERUSAHAAN', 'Perusahaan / Kerja Sama'), KunjunganPasien.TIPE_PENJAMIN)
        self.assertIn('PERUSAHAAN', PENJAMIN_CHOICES)
        group, _ = KelompokLayanan.objects.get_or_create(kode='RAJAL', defaults={'nama': 'Rawat Jalan'})
        icd10 = MasterIcd10.objects.create(kode='Z.V22', nama='Sintetis')
        case = KasusTersering.objects.create(kelompok=group, icd10=icd10, urutan=902)
        icd9 = MasterIcd9.objects.create(kode='V22.01', nama='Tindakan sintetis')
        KasusTindakan.objects.create(kasus=case, icd9=icd9, tarif_umum='20000', tarif_bpjs='9000')
        visit = self.make_visit('QA-V22-PERUSAHAAN')
        visit.penjamin = 'PERUSAHAAN'
        visit.save(update_fields=['penjamin'])
        self.assertEqual(resolve(visit, 'V22.01'), Decimal('20000'))

    def test_cara_datang_is_mobilitas(self):
        field = _jantung_field(2, 'mobilitas_datang')
        self.assertEqual(field.label, 'Cara datang')
        self.assertEqual(_labels('mobilitas_datang', field.choices),
                         ['Jalan Kaki Mandiri', 'Kursi Roda', 'Brankar / Dibantu Petugas'])
        legacy = _jantung_field(2, 'cara_datang')
        self.assertTrue(legacy.legacy)
        self.assertNotEqual(legacy.label, 'Cara datang')
        self.assertNotIn('name="cara_datang"', self.get_step(2).content.decode())
        self.save(2, {'cara_datang': 'AMBULANS'})
        html = self.get_step(2).content.decode()
        self.assertRegex(html, r'<option value="AMBULANS"[^>]*\bselected\b[^>]*>[^<]*\(kode lama\)')

    def test_step5_kategori_fields(self):
        jatuh = _jantung_field(5, 'risiko_jatuh_kategori')
        self.assertEqual(jatuh.choices, ('RENDAH', 'SEDANG', 'TINGGI'))
        self.assertEqual(_labels('risiko_jatuh_kategori', jatuh.choices),
                         ['Tidak Berisiko (Rendah)', 'Risiko Sedang', 'Risiko Tinggi'])
        gizi = _jantung_field(5, 'skrining_gizi_kategori')
        self.assertEqual(gizi.choices, ('TIDAK_BERISIKO', 'BERISIKO'))
        self.assertEqual(_labels('skrining_gizi_kategori', gizi.choices),
                         ['Tidak Berisiko Malnutrisi', 'Berisiko Malnutrisi'])
        for name in ('skrining_gizi_mst', 'skrining_jatuh_skor'):
            self.assertEqual(_jantung_field(5, name).kind, 'number')
        workflow = self.save(5, {'risiko_jatuh_kategori': 'TINGGI',
                                 'skrining_gizi_kategori': 'BERISIKO'})
        self.assertEqual(workflow.draft_payload['5']['risiko_jatuh_kategori'], 'TINGGI')

    def test_step6_keadaan_umum_select(self):
        field = _jantung_field(6, 'keadaan_umum_kardio')
        self.assertEqual(field.kind, 'select')
        self.assertEqual(len(field.choices), 4)
        self.assertEqual(_labels('keadaan_umum_kardio', field.choices), [
            'Compos Mentis: Tampak Baik', 'Compos Mentis: Tampak Sakit Ringan',
            'Tampak Sakit Sedang', 'Tampak Sakit Berat'])
        gcs = _jantung_field(6, 'gcs_total')
        self.assertEqual((gcs.kind, gcs.minimum, gcs.maximum), ('number', 3, 15))
        self.assertTrue(_jantung_field(6, 'keadaan_umum').legacy)
        self.save(6, {'keadaan_umum': 'Compos mentis'})
        self.assertEqual(self.get_step(6).status_code, 200)

    def test_no_ascii_comparators_in_labels(self):
        from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS, STEP_LABELS
        banned = ('<=', '>=', '->', '—')

        def walk(item):
            yield item.label
            for child in item.children:
                yield from walk(child)

        texts = [text for mapping in STEP_LABELS.values() for text in mapping.values()]
        texts += [text for spec in RAJAL_JANTUNG_STEPS.values()
                  for item in spec.fields for text in walk(item)]
        for text in texts:
            for token in banned:
                self.assertNotIn(token, text, text)
        self.assertIn('≥', STEP_LABELS['jvp']['MENINGKAT'])

    def test_layer_metadata(self):
        from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS
        for number, spec in RAJAL_JANTUNG_STEPS.items():
            for item in spec.fields:
                self.assertIn(item.layer, (1, 2), f'{number}.{item.name}')
        for step, name in ((1, 'asal_rujukan'), (2, 'onset_gejala'), (3, 'riwayat_jantung'),
                           (4, 'berat_badan'), (6, 'fisik_kardio')):
            self.assertEqual(_jantung_field(step, name).layer, 2, name)
        self.assertEqual(_jantung_field(4, 'ttv_sistole').layer, 1)


@override_settings(STORAGES=TEST_STORAGES)
class V22RegistrationPerusahaanTests(PoliV22Fixture):
    def test_registration_accepts_perusahaan(self):
        from pasien.services.pendaftaran import daftarkan
        result, error = daftarkan({
            'tipe_pasien': 'BARU', 'nama_lengkap': 'Pasien Perusahaan Uji',
            'tanggal_lahir': '1985-03-04', 'jenis_layanan': 'IGD', 'penjamin': 'PERUSAHAAN',
        })
        self.assertIsNone(error, error)
        visit = KunjunganPasien.objects.get(pasien__nama_lengkap='Pasien Perusahaan Uji')
        self.assertEqual(visit.penjamin, 'PERUSAHAAN')

    def test_registration_selects_offer_perusahaan_once_each(self):
        self.client.force_login(self.admin)
        html = self.client.get('/pasien/pendaftaran/').content.decode()
        for select_id in ('penjaminLama', 'penjaminBaru'):
            start = html.index(f'id="{select_id}"')
            block = html[start:html.index('</select>', start)]
            self.assertEqual(block.count('value="PERUSAHAAN"'), 1, select_id)
        self.assertEqual(html.count('value="PERUSAHAAN"'), 2)

    def test_registration_still_rejects_unknown_penjamin(self):
        from pasien.services.pendaftaran import daftarkan
        _, error = daftarkan({
            'tipe_pasien': 'BARU', 'nama_lengkap': 'Pasien Salah',
            'tanggal_lahir': '1985-03-04', 'jenis_layanan': 'IGD', 'penjamin': 'JASARAHARJA',
        })
        self.assertIsNotNone(error)

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class V22DerivedValueTests(PoliV22Fixture):
    """Task 4: PQRST bersyarat, delta BB, dan alergi Langkah 3."""

    def save(self, step, fields, version=0, visit=None, user=None):
        from pasien.services.igd_assessment_workflow import save_step
        return save_step((visit or self.visit).pk, user or self.nurse, step, fields, version,
                         service_line='RAJAL_JANTUNG')

    def get_step(self, step, visit=None, user=None):
        if user:
            self.client.force_login(user)
        pk = (visit or self.visit).pk
        return self.client.get(f'/pasien/kunjungan/{pk}/asesmen-poli/?step={step}')

    def test_pqrst_fields_exist_and_open_at_nrs_four(self):
        from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS
        names = RAJAL_JANTUNG_STEPS[4].field_names
        for name in ('nyeri_p', 'nyeri_q', 'nyeri_r', 'nyeri_s', 'nyeri_t', 'nyeri_evaluasi_ulang'):
            self.assertIn(name, names)
            field = _jantung_field(4, name)
            self.assertEqual((field.kind, field.max_length, field.layer), ('text', 500, 2))
            self.assertEqual((field.show_min, field.show_source), (4, 'ttv_skala_nyeri'))
        # NRS kosong: PQRST tertutup, tanpa nilai karangan.
        empty = self.get_step(4).content.decode()
        self.assertIn('data-poli-show-min="4"', empty)
        self.assertIn('data-poli-show-source="ttv_skala_nyeri"', empty)
        self.assertRegex(empty, r'data-poli-show-source="ttv_skala_nyeri" hidden')
        # NRS 3 tetap tertutup.
        self.save(4, {'ttv_skala_nyeri': 3})
        low = self.get_step(4).content.decode()
        self.assertRegex(low, r'data-poli-show-source="ttv_skala_nyeri" hidden')
        # NRS 4 membuka PQRST.
        self.save(4, {'ttv_skala_nyeri': 4, 'nyeri_p': 'Aktivitas'}, version=1)
        high = self.get_step(4).content.decode()
        self.assertNotRegex(high, r'data-poli-show-source="ttv_skala_nyeri"\s+hidden')
        self.assertIn('name="nyeri_p"', high)

    def test_delta_bb_against_last_signed_revision(self):
        from decimal import Decimal
        from pasien.services.igd_finalization import clinical_snapshot
        other = self.make_visit('QA-V22-BB-A')
        KunjunganPasien.objects.filter(pk=other.pk).update(
            tanggal_masuk=timezone.now() - timezone.timedelta(days=14))
        other.refresh_from_db()
        self.save(4, {'berat_badan': 58}, visit=other)
        workflow = self.workflow_for(other)
        workflow.status = 'FINAL'
        workflow.save(update_fields=['status'])
        from pasien.models import IgdAssessmentRevision
        IgdAssessmentRevision.objects.create(
            workflow=workflow, revision=1,
            snapshot=clinical_snapshot(other, workflow), signed_by=self.dpjp_user,
        )
        self.save(4, {'berat_badan': 60.5})
        resp = self.get_step(4)
        self.assertEqual(resp.context['clinical']['delta_bb']['value'], Decimal('2.5'))
        self.assertEqual(resp.context['clinical']['delta_bb']['previous'], Decimal('58'))
        self.assertContains(resp, '+2,5 kg dibanding 58 kg')

    def test_delta_bb_first_visit_states_no_comparison(self):
        self.save(4, {'berat_badan': 60.5})
        resp = self.get_step(4)
        self.assertIsNone(resp.context['clinical']['delta_bb'])
        self.assertContains(resp, 'Kunjungan jantung pertama, belum ada pembanding')

    def sign_previous_visit(self, number, weight, days_ago=14):
        """Kunjungan jantung lain dengan berat yang sudah difinalisasi."""
        from pasien.models import IgdAssessmentRevision
        from pasien.services.igd_finalization import clinical_snapshot
        other = self.make_visit(number)
        KunjunganPasien.objects.filter(pk=other.pk).update(
            tanggal_masuk=timezone.now() - timezone.timedelta(days=days_ago))
        other.refresh_from_db()
        self.save(4, {'berat_badan': weight}, visit=other)
        workflow = self.workflow_for(other)
        workflow.status = 'FINAL'
        workflow.save(update_fields=['status'])
        IgdAssessmentRevision.objects.create(
            workflow=workflow, revision=1,
            snapshot=clinical_snapshot(other, workflow), signed_by=self.dpjp_user,
        )
        return timezone.localtime(other.tanggal_masuk).strftime('%d/%m/%Y')

    def test_delta_bb_is_stated_on_every_step_from_step_four_draft(self):
        """Panel membaca draft Langkah 4, bukan nilai langkah yang sedang dibuka."""
        tanggal = self.sign_previous_visit('QA-V22-BB-B', 58)
        self.save(4, {'berat_badan': 60.5})
        for step in (1, 3, 8, 10):
            with self.subTest(step=step):
                resp = self.get_step(step, user=self.dpjp_user)
                self.assertContains(resp, f'+2,5 kg dibanding 58 kg pada {tanggal}')
                self.assertNotContains(resp, 'Kunjungan jantung pertama')

    def test_delta_bb_without_current_weight_is_not_called_first_visit(self):
        self.sign_previous_visit('QA-V22-BB-C', 58)
        for step in (2, 4):
            with self.subTest(step=step):
                resp = self.get_step(step)
                self.assertContains(resp, 'Berat badan kunjungan ini belum dicatat')
                self.assertNotContains(resp, 'Kunjungan jantung pertama')
                self.assertNotContains(resp, 'belum ada pembanding')

    def test_returning_patient_without_signed_weight_is_not_called_first_visit(self):
        earlier = self.make_visit('QA-V22-BB-D')
        KunjunganPasien.objects.filter(pk=earlier.pk).update(
            tanggal_masuk=timezone.now() - timezone.timedelta(days=30))
        self.save(4, {'berat_badan': 60.5})
        resp = self.get_step(5)
        self.assertContains(resp, 'Belum ada pembanding: kunjungan jantung sebelumnya')
        self.assertNotContains(resp, 'Kunjungan jantung pertama')

    def add_revision(self, number, revision, weight):
        """Addendum: revisi baru pada kunjungan lama, ditandatangani belakangan."""
        from pasien.models import IgdAssessmentRevision
        other = KunjunganPasien.objects.get(no_kunjungan=number)
        workflow = self.workflow_for(other)
        step4 = {} if weight is None else {'berat_badan': weight}
        IgdAssessmentRevision.objects.create(
            workflow=workflow, revision=revision,
            snapshot={'draft_payload': {'4': step4}}, signed_by=self.dpjp_user,
        )

    def delta_after_current_weight(self):
        self.save(4, {'berat_badan': 60.5})
        return self.get_step(4).context['clinical']

    def test_delta_bb_ignores_a_later_visit(self):
        self.sign_previous_visit('QA-V22-BB-LATER', 50, days_ago=-3)
        clinical = self.delta_after_current_weight()
        self.assertIsNone(clinical['delta_bb'])
        self.assertEqual(clinical['delta_bb_text'], 'Kunjungan jantung pertama, belum ada pembanding')

    def test_delta_bb_ignores_a_cancelled_visit(self):
        self.sign_previous_visit('QA-V22-BB-OLD', 58, days_ago=30)
        self.sign_previous_visit('QA-V22-BB-VOID', 40, days_ago=7)
        KunjunganPasien.objects.filter(no_kunjungan='QA-V22-BB-VOID').update(status='BATAL')
        self.assertEqual(self.delta_after_current_weight()['delta_bb']['previous'], 58)

    def test_delta_bb_addendum_on_older_visit_does_not_outrank_newer_visit(self):
        self.sign_previous_visit('QA-V22-BB-A30', 70, days_ago=30)
        self.sign_previous_visit('QA-V22-BB-A07', 58, days_ago=7)
        self.add_revision('QA-V22-BB-A30', 2, 71)
        self.assertEqual(self.delta_after_current_weight()['delta_bb']['previous'], 58)

    def test_delta_bb_uses_only_the_latest_revision_of_a_visit(self):
        self.sign_previous_visit('QA-V22-BB-B30', 58, days_ago=30)
        self.sign_previous_visit('QA-V22-BB-B07', 90, days_ago=7)
        self.add_revision('QA-V22-BB-B07', 2, None)
        self.assertEqual(self.delta_after_current_weight()['delta_bb']['previous'], 58)

    def test_earlier_visit_known_only_by_poliklinik_is_not_called_first_visit(self):
        earlier = self.make_visit('QA-V22-BB-POLI')
        KunjunganPasien.objects.filter(pk=earlier.pk).update(
            tanggal_masuk=timezone.now() - timezone.timedelta(days=30),
            unit_kerja=None, poliklinik='POLI_JANTUNG')
        clinical = self.delta_after_current_weight()
        self.assertIn('Belum ada pembanding: kunjungan jantung sebelumnya', clinical['delta_bb_text'])

    def test_save_response_carries_fresh_derived_values(self):
        self.client.force_login(self.nurse)
        resp = self.client.post(
            reverse('pasien:poli_workflow_draft', args=[self.visit.pk, 4]),
            data=json.dumps({'version': 0, 'fields': {
                'ttv_sistole': 128, 'ttv_diastole': 82, 'berat_badan': 60.5,
                'tinggi_badan': 165, 'ttv_suhu': 36.6}}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 200, resp.content)
        derived = resp.json()['derived']
        self.assertEqual(derived['map'], '97,3 mmHg, Normal')
        self.assertEqual(derived['imt'], '22,22 kg/m², Normal')
        self.assertEqual(derived['delta_bb'], 'Kunjungan jantung pertama, belum ada pembanding')
        self.assertEqual(resp.json()['values']['ttv_suhu'], 36.6)

    def test_allergy_requires_substance_and_reaction(self):
        from pasien.services.igd_assessment_workflow import WorkflowValidation
        with self.assertRaises(WorkflowValidation) as ctx:
            self.save(3, {'alergi_status': 'OBAT'})
        self.assertIn('alergi_zat', ctx.exception.errors)
        self.assertIn('alergi_reaksi', ctx.exception.errors)
        self.assertIn('Wajib diisi bila memilih alergi.',
                      ' '.join(ctx.exception.errors['alergi_zat']).replace('wajib', 'Wajib'))

    def test_allergy_written_to_patient_master_once(self):
        payload = {'alergi_status': 'KONTRAS', 'alergi_zat': 'Iodium', 'alergi_reaksi': 'Urtikaria'}
        first = self.save(3, payload)
        second = self.save(3, payload, version=first.version)
        self.assertEqual(second.version, first.version + 1)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.alergi_obat, 'Iodium (Urtikaria)')
        self.assertEqual(self.patient.alergi_obat.casefold().count('iodium'), 1)
        self.assertTrue(self.patient.has_alergi)
        # Header modul dan baris antrean membaca master yang sama.
        self.assertContains(self.get_step(3), 'data-safety-badge="allergy"')
        self.client.force_login(self.nurse)
        queue = self.client.get('/pasien/rajal/')
        self.assertContains(queue, 'data-safety-badge="allergy"')

    def test_allergy_none_does_not_touch_master(self):
        self.patient.alergi_obat = 'Penisilin (Anafilaksis)'
        self.patient.save(update_fields=['alergi_obat'])
        self.save(3, {'alergi_status': 'TIDAK_ADA'})
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.alergi_obat, 'Penisilin (Anafilaksis)')

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class PoliShellMarkupTests(PoliV22Fixture):
    """Task 5: shell, navigasi, mode Lapis, panel, dan salinan tanpa em dash."""

    def get_step(self, step, query='', user=None):
        if user:
            self.client.force_login(user)
        return self.client.get(
            f'/pasien/kunjungan/{self.visit.pk}/asesmen-poli/?step={step}{query}')

    def save(self, step, fields, version=0, user=None):
        from pasien.services.igd_assessment_workflow import save_step
        return save_step(self.visit.pk, user or self.nurse, step, fields, version,
                         service_line='RAJAL_JANTUNG')

    def test_identity_header_shows_patient_clinic_fields(self):
        resp = self.get_step(3)
        body = resp.content.decode()
        self.assertIn('data-poli-identity', body)
        self.assertIn(self.patient.nama_lengkap, body)
        self.assertIn(f'<strong class="pj-mono">{self.patient.no_rm}</strong>', body)
        self.assertIn(self.visit.no_kunjungan, body)
        self.assertIn(self.visit.get_penjamin_display(), body)
        self.assertIn('DPJP <strong>dpjp_jantung</strong>', body)
        self.assertNotIn('DPJP <strong>Belum ditetapkan</strong>', body)
        # Badge alergi hanya bila master memuat alergi.
        self.assertNotIn('data-safety-badge="allergy"', body)
        self.patient.alergi_obat = 'Iodium (Urtikaria)'
        self.patient.save(update_fields=['alergi_obat'])
        self.assertIn('data-safety-badge="allergy"', self.get_step(3).content.decode())

    def test_missing_steps_are_humanized(self):
        body = self.get_step(3).content.decode()
        self.assertNotIn('step_3', body)
        self.assertNotIn('step_10', body)
        self.assertIn('?step=10&amp;lapis=', body)
        missing = self.get_step(3).context['missing_sections']
        self.assertTrue(all(isinstance(item['number'], int) and item['title'] for item in missing))
        self.assertIn(3, [item['number'] for item in missing])

    def test_layer_toggle_collapses_layer_two(self):
        from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS
        step_with_l2 = next(number for number in sorted(RAJAL_JANTUNG_STEPS)
                            if any(item.layer == 2 and not item.tersembunyi
                                   for item in RAJAL_JANTUNG_STEPS[number].fields))
        l1_only = self.get_step(step_with_l2, '&lapis=1')
        self.assertEqual(l1_only.context['layer_mode'], 'L1')
        self.assertRegex(l1_only.content.decode(), r'data-poli-layer="2" hidden')
        both = self.get_step(step_with_l2, '&lapis=12')
        self.assertEqual(both.context['layer_mode'], 'L12')
        self.assertNotRegex(both.content.decode(), r'data-poli-layer="2"\s+hidden')

    def test_layer_default_follows_role(self):
        self.assertEqual(self.get_step(3).context['layer_mode'], 'L1')
        self.assertEqual(self.get_step(3, user=self.dpjp_user).context['layer_mode'], 'L12')

    def test_step_nav_single_source_and_active_state(self):
        body = self.get_step(4).content.decode()
        self.assertEqual(body.count('data-poli-step-link'), 30)
        self.assertEqual(body.count('aria-current="step"'), 3)
        self.assertIn('data-poli-nav="rail"', body)
        self.assertIn('data-poli-nav="strip"', body)
        self.assertIn('data-poli-step-picker', body)

    def test_no_em_dash_in_module_pages(self):
        for step in (1, 4, 8, 9, 10):
            with self.subTest(step=step):
                self.assertNotIn('\u2014', self.get_step(step, user=self.dpjp_user).content.decode())
        viewer = type(self.nurse)(username='asesor_v22')
        from accounts.models import UserProfile
        viewer.set_password('fixture-only')
        viewer.save()
        UserProfile.objects.update_or_create(
            user=viewer, defaults={'role': 'ASESOR', 'unit_kerja': self.unit})
        self.assertNotIn('\u2014', self.get_step(5, user=viewer).content.decode())

    def test_layer_one_mode_keeps_filled_layer_two_readable(self):
        """Mode Lapis 1 melipat fieldset, bukan menyembunyikan data yang ada."""
        from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS
        step_with_l2 = next(number for number in sorted(RAJAL_JANTUNG_STEPS)
                            if any(item.layer == 2 and not item.tersembunyi
                                   for item in RAJAL_JANTUNG_STEPS[number].fields))
        layer2_name = next(item.name for item in RAJAL_JANTUNG_STEPS[step_with_l2].fields
                           if item.layer == 2 and item.kind == 'select')
        self.save(step_with_l2, {layer2_name: _jantung_field(step_with_l2, layer2_name).choices[0]})
        resp = self.client.get(
            f'/pasien/kunjungan/{self.visit.pk}/asesmen-poli/?step={step_with_l2}&lapis=1')
        body = resp.content.decode()
        self.assertIn('data-poli-layer2-read', body)
        self.assertIn('Lapis 2 sudah terisi', body)
        self.assertTrue(resp.context['layer2_filled'])
        # Fieldset tetap terlipat supaya isian cepat tidak terganggu.
        self.assertRegex(body, r'data-poli-layer="2" hidden')

    def test_readonly_final_keeps_layer_toggle(self):
        workflow = self.save(2, {'keluhan_utama': 'Nyeri dada'}, user=self.dpjp_user)
        workflow.status = 'FINAL'
        workflow.save(update_fields=['status'])
        self.visit.status = 'PULANG'
        self.visit.save(update_fields=['status'])
        resp = self.get_step(2, '&lapis=12', user=self.dpjp_user)
        body = resp.content.decode()
        self.assertIn('data-poli-layer-toggle', body)
        self.assertIn('disabled', body)
        self.assertNotIn('Simpan langkah 2', body)

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class AnatomyWidgetTests(PoliV22Fixture):
    """Task 6: diagram jantung/ekstremitas menggantikan textarea JSON."""

    def save(self, step, fields, version=0, user=None):
        from pasien.services.igd_assessment_workflow import save_step
        return save_step(self.visit.pk, user or self.nurse, step, fields, version,
                         service_line='RAJAL_JANTUNG')

    def get_step(self, step, user=None):
        if user:
            self.client.force_login(user)
        return self.client.get(f'/pasien/kunjungan/{self.visit.pk}/asesmen-poli/?step={step}')

    def test_igd_validator_unchanged(self):
        from pasien.anatomy_markers import validate_markers
        self.assertEqual(validate_markers(None), ([], None))
        legacy = [{'side': 'JANTUNG', 'x': 0.2, 'y': 0.3, 'kind': 'MURMUR', 'label': 'Apeks'}]
        self.assertEqual(validate_markers(legacy)[0], None)
        ok = [{'side': 'FRONT', 'x': 0.2, 'y': 0.3, 'kind': 'LUKA', 'label': 'Lengan'}]
        self.assertEqual(validate_markers(ok), (ok, None))

    def test_poli_accepts_kardio_and_legacy_rejects_unknown_side(self):
        from pasien.services.igd_assessment_workflow import WorkflowValidation
        workflow = self.save(6, {'penanda_anatomi': [
            {'side': 'JANTUNG', 'x': 0.42, 'y': 0.55, 'kind': 'MURMUR', 'label': 'Apeks'},
            {'side': 'FRONT', 'x': 0.2, 'y': 0.3, 'kind': 'NYERI', 'label': 'Prekordial'},
        ]})
        self.assertEqual(len(workflow.draft_payload['6']['penanda_anatomi']), 2)
        with self.assertRaises(WorkflowValidation) as ctx:
            self.save(6, {'penanda_anatomi': [
                {'side': 'PUNGGUNG', 'x': 0.2, 'y': 0.3, 'kind': 'MURMUR', 'label': 'X'},
            ]}, version=workflow.version)
        self.assertIn('penanda_anatomi', ctx.exception.errors)

    def test_widget_replaces_json_textarea(self):
        self.save(6, {'keadaan_umum_kardio': 'CM_BAIK', 'penanda_anatomi': [
            {'side': 'JANTUNG', 'x': 0.5, 'y': 0.5, 'kind': 'MURMUR', 'label': 'Apeks'},
        ]})
        resp = self.get_step(6)
        body = resp.content.decode()
        self.assertNotIn('placeholder=\'[{"side"', body)
        self.assertNotIn("placeholder='[{&quot;side&quot;", body)
        self.assertIn('data-poli-anatomy', body)
        self.assertIn('data-poli-anatomy-image="JANTUNG"', body)
        self.assertIn('data-poli-anatomy-image="EKSTREMITAS"', body)
        self.assertEqual(body.count('data-poli-anatomy-image='), 2)
        for control in ('data-poli-zoom="in"', 'data-poli-zoom="out"', 'data-poli-zoom="reset"'):
            self.assertIn(control, body)
        self.assertIn('aria-label="Perbesar"', body)
        self.assertIn('data-poli-marker-list', body)
        self.assertIn('<input type="hidden" name="penanda_anatomi"', body)
        self.assertIn('Apeks', body)

    def test_legacy_front_marker_is_listed_as_old_diagram(self):
        self.save(6, {'penanda_anatomi': [
            {'side': 'FRONT', 'x': 0.2, 'y': 0.3, 'kind': 'NYERI', 'label': 'Lengan kiri'},
        ]})
        body = self.get_step(6).content.decode()
        self.assertIn('(diagram tubuh lama)', body)
        self.assertEqual(body.count('data-poli-pin'), 0)  # diisi JS, bukan server

    def test_final_step_six_disables_widget_controls(self):
        workflow = self.save(6, {'keadaan_umum_kardio': 'CM_BAIK'}, user=self.dpjp_user)
        workflow.status = 'FINAL'
        workflow.save(update_fields=['status'])
        self.visit.status = 'PULANG'
        self.visit.save(update_fields=['status'])
        body = self.get_step(6, user=self.dpjp_user).content.decode()
        self.assertIn('data-poli-marker-input disabled', body)
        self.assertNotIn('data-poli-marker-save', body)

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class QueueRedesignTests(PoliV22Fixture):
    """Task 7: antrean responsif, unit label, kartu ponsel, tanpa em dash."""

    URL = '/pasien/rajal/'

    def setUp(self):
        super().setUp()
        self.visit.poliklinik = 'POLI_ANAK'
        self.visit.save(update_fields=['poliklinik'])

    def test_unit_label_column_uses_serving_unit(self):
        resp = self.client.get(self.URL + '?poli=POLI_JANTUNG')
        body = resp.content.decode()
        self.assertIn('Poli Jantung &amp; Pembuluh Darah', body)
        # Kode mentah tidak boleh jadi teks sel; di tautan filter pill tetap sah.
        self.assertNotIn('>POLI_ANAK<', body)
        row = [k for k in resp.context['pasien_rajal_list'] if k.pk == self.visit.pk][0]
        self.assertTrue(row.unit_label)

    def _login_admin(self):
        from django.contrib.auth.models import User
        admin = User.objects.create_superuser('admin.antrean', 'admin@rs.test', 'pass123-rahasia')
        self.client.force_login(admin)

    def test_no_hero_banner_and_toolbar_kept(self):
        body = self.client.get(self.URL).content.decode()
        self.assertNotIn('Dasbor Poli Rawat Jalan (Spesialis)', body)
        # Perawat poli tidak memegang modul pendaftaran: tombolnya akan 403.
        self.assertNotIn('href="/pasien/pendaftaran/"', body)
        self._login_admin()
        body = self.client.get(self.URL).content.decode()
        self.assertIn('href="/pasien/pendaftaran/"', body)
        self.assertIn('Pendaftaran Baru', body)

    def test_sticky_identity_column_and_css(self):
        body = self.client.get(self.URL).content.decode()
        self.assertIn('class="pj-sticky ps-3"', body)
        css = open(os.path.join(str(settings.BASE_DIR), 'static', 'css', 'poli.css'), encoding='utf-8').read()
        self.assertIn('.pj-sticky', css)
        self.assertIn('position: sticky', css)
        self.assertIn('left: 0', css)

    def test_safety_indicator_has_icon_and_text(self):
        self.patient.alergi_obat = 'Iodium (Urtikaria)'
        self.patient.save(update_fields=['alergi_obat'])
        body = self.client.get(self.URL).content.decode()
        self.assertIn('data-safety-badge="allergy"', body)
        self.assertIn('aria-hidden="true"', body)
        self.assertIn('>Alergi<', body.replace('\n', '').replace('  ', ''))

    def test_mobile_card_uses_numbered_step_actions(self):
        body = self.client.get(self.URL).content.decode()
        self.assertIn('pj-queue__card', body)
        self.assertIn('pj-queue__card-actions', body)
        self.assertIn('01 Registrasi', body)

    def test_empty_state_names_cause_and_offers_action(self):
        self.visit.status = 'PULANG'
        self.visit.save(update_fields=['status'])
        body = self.client.get(self.URL).content.decode()
        self.assertIn('Belum ada pasien aktif', body)
        self.assertNotIn('Daftarkan pasien', body)
        self.assertIn('didaftarkan di loket Pendaftaran', body)
        self._login_admin()
        body = self.client.get(self.URL).content.decode()
        self.assertIn('Daftarkan pasien', body)

    def test_card_header_and_empty_state_use_poli_label(self):
        """Kode unit di query string tidak boleh bocor ke judul kartu."""
        body = self.client.get(self.URL + '?poli=POLI_JANTUNG').content.decode()
        self.assertIn('Antrean pasien Poli Jantung &amp; Pembuluh Darah', body)
        self.assertNotIn('Antrean pasien POLI_JANTUNG', body)
        self.visit.status = 'PULANG'
        self.visit.save(update_fields=['status'])
        empty = self.client.get(self.URL + '?poli=POLI_JANTUNG').content.decode()
        self.assertIn('Belum ada pasien aktif di Poli Jantung &amp; Pembuluh Darah hari ini.', empty)
        self.assertNotIn('POLI_JANTUNG hari ini', empty)

    def test_desktop_actions_carry_step_numbers(self):
        body = self.client.get(self.URL).content.decode()
        self.assertIn('<span class="pj-mono">01</span> Registrasi', body)
        self.assertIn('<span class="pj-mono">07</span> Penunjang', body)
        self.assertIn('<span class="pj-mono">10</span> Disposisi', body)

    def test_no_dead_hash_links(self):
        body = self.client.get(self.URL).content.decode()
        for match in re.finditer(r'<a [^>]*href="#"([^>]*)>', body):
            self.assertIn('data-bs-toggle', match.group(1), match.group(0))

    def test_no_em_dash_in_dashboard_and_longitudinal(self):
        self.assertNotIn('\u2014', self.client.get(self.URL).content.decode())
        self.assertNotIn('\u2014', self.client.get(
            f'/pasien/rajal/kunjungan/{self.visit.pk}/longitudinal/').content.decode())


# \u2500\u2500 Review akhir C1: antrean ponsel setara tabel \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500

class _IdCollector(HTMLParser):
    """Catat setiap ``id`` beserta kelas seluruh leluhur elemennya."""

    VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
            'meta', 'source', 'track', 'wbr'}

    def __init__(self):
        super().__init__()
        self.stack = []
        self.ids = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get('class') or '').split())
        if attrs.get('id'):
            inherited = set().union(*(entry[1] for entry in self.stack))
            self.ids.append((attrs['id'], inherited))
        if tag not in self.VOID:
            self.stack.append((tag, classes))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class QueueCardParityTests(PoliV22Fixture):
    """Di bawah 768px kartu adalah satu-satunya antrean: aksinya harus lengkap."""

    URL = '/pasien/rajal/'
    SHARED_MODALS = ('modalRanapR', 'modalBookingR', 'modalConsentR', 'modalKonsulR')
    LEGACY_MODALS = ('modalSoap', 'modalOrderR', 'modalPulangR')

    def setUp(self):
        # ADMIN_RS melihat semua unit dan berwenang menetapkan DPJP.
        self.client.force_login(self.admin)
        self.paru = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-V22-CARD-PARU', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.other_unit,
            poliklinik='POLI_PARU', penjamin='BPJS',
        )

    def page(self):
        return self.client.get(self.URL).content.decode()

    def block(self, html, opening, tag, visit):
        match = re.search(
            rf'<{opening}data-visit="{visit.pk}"[^>]*>(.*?)</{tag}>', html, re.S)
        self.assertIsNotNone(match, f'{tag} kunjungan {visit.pk} tidak ditemukan')
        return match.group(1)

    def card(self, html, visit):
        return self.block(html, 'article class="pj-queue__card" ', 'article', visit)

    def assert_shared_actions(self, card, visit):
        status_url = reverse('pasien:rajal_antrean_status', args=[visit.pk])
        self.assertIn(f'action="{status_url}"', card)
        self.assertIn('name="status_antrean"', card)
        self.assertIn(f'aria-label="Status antrean {visit.pasien.nama_lengkap}"', card)
        for prefix in self.SHARED_MODALS:
            self.assertIn(f'data-bs-target="#{prefix}{visit.pk}"', card)
        self.assertIn(reverse('pasien:cetak_gelang', args=[visit.pk]), card)
        self.assertIn(reverse('pasien:cetak_skdp', args=[visit.pk]), card)

    def assert_dpjp_form(self, card, visit):
        self.assertIn(f'action="{reverse("pasien:rajal_dpjp_simpan", args=[visit.pk])}"', card)
        self.assertIn('name="dpjp_user"', card)
        self.assertIn('>Tetapkan</button>', card)
        self.assertNotIn('>Set</button>', card)

    def test_cardiology_card_offers_every_row_action(self):
        card = self.card(self.page(), self.visit)
        base = reverse('pasien:poli_workflow', args=[self.visit.pk])
        for step in (1, poli_completeness(None).soap_step, 7, 10):
            self.assertIn(f'href="{base}?step={step}"', card)
        longitudinal = reverse('pasien:rajal_longitudinal', args=[self.visit.pk])
        self.assertIn(f'href="{longitudinal}"', card)
        self.assert_shared_actions(card, self.visit)
        self.assert_dpjp_form(card, self.visit)
        for prefix in self.LEGACY_MODALS:
            self.assertNotIn(f'{prefix}{self.visit.pk}', card)

    def test_legacy_card_offers_every_row_action(self):
        card = self.card(self.page(), self.paru)
        for prefix in self.LEGACY_MODALS:
            self.assertIn(f'data-bs-target="#{prefix}{self.paru.pk}"', card)
        self.assert_shared_actions(card, self.paru)
        self.assertIn(reverse('pasien:cetak_sep', args=[self.paru.pk]), card)
        detail = reverse('pasien:kunjungan_detail', args=[self.paru.pk])
        self.assertIn(f'href="{detail}"', card)
        # DPJP hanya dapat ditetapkan dari antrean untuk episode POLI-JANTUNG.
        self.assertNotIn('name="dpjp_user"', card)

    @override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=False)
    def test_flag_off_cardiology_card_has_legacy_actions_and_dpjp(self):
        card = self.card(self.page(), self.visit)
        for prefix in self.LEGACY_MODALS:
            self.assertIn(f'data-bs-target="#{prefix}{self.visit.pk}"', card)
        self.assert_dpjp_form(card, self.visit)
        self.assertNotIn('asesmen-poli/', card)

    def test_card_and_table_row_reach_the_same_destinations(self):
        html = self.page()
        pattern = re.compile(r'(?:href|action|data-bs-target)="([^"]+)"')
        for visit in (self.visit, self.paru):
            with self.subTest(visit=visit.no_kunjungan):
                row = set(pattern.findall(self.block(html, 'tr ', 'tr', visit)))
                card = set(pattern.findall(self.card(html, visit)))
                self.assertEqual(row, card)

    def test_each_modal_exists_once_outside_hidden_queue_wrappers(self):
        html = self.page()
        collector = _IdCollector()
        collector.feed(html)
        modals = {pk: classes for pk, classes in collector.ids if pk.startswith('modal')}
        targets = set(re.findall(r'data-bs-target="#(modal[A-Za-z]+\d+)"', html))
        self.assertTrue(targets)
        self.assertTrue(targets <= set(modals), targets - set(modals))
        for modal_id, ancestors in modals.items():
            for wrapper in ('pj-queue__table', 'pj-queue__card-list', 'table-responsive'):
                self.assertNotIn(wrapper, ancestors, modal_id)
        all_ids = [pk for pk, _ in collector.ids]
        duplicates = sorted({pk for pk in all_ids if all_ids.count(pk) > 1})
        self.assertEqual(duplicates, [])

    def test_allergy_badge_uses_one_severity_colour(self):
        self.patient.alergi_obat = 'Iodium (Urtikaria)'
        self.patient.save(update_fields=['alergi_obat'])
        html = self.page()
        badges = re.findall(r'<span class="([^"]*)" data-safety-badge="allergy"', html)
        self.assertEqual(len(badges), 4)  # dua baris tabel + dua kartu
        self.assertEqual(set(badges), {'pj-chip pj-chip--danger'})

    def test_wristband_link_prints_this_patient(self):
        """Route gelang menerima pk kunjungan; pk pasien mencetak gelang orang lain."""
        other = Pasien.objects.create(
            no_rm='QA-V22-GELANG', nama_lengkap='Pasien Gelang Uji',
            tanggal_lahir='1990-01-01', jenis_kelamin='P',
        )
        visit = KunjunganPasien.objects.create(
            pasien=other, no_kunjungan='QA-V22-GELANG', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.other_unit, poliklinik='POLI_PARU',
        )
        card = self.card(self.page(), visit)
        href = re.search(r'href="([^"]*cetak-gelang/)"', card).group(1)
        printed = self.client.get(href)
        self.assertContains(printed, 'QA-V22-GELANG')
        self.assertNotContains(printed, self.patient.no_rm)

    def test_special_flag_is_shown_on_card_too(self):
        self.visit.flag_khusus = 'KRITIS'
        self.visit.save(update_fields=['flag_khusus'])
        self.assertIn(self.visit.get_flag_khusus_display(),
                      self.card(self.page(), self.visit))


# ── Review akhir I4: aset poli lewat {% static %} (cache immutable) ──────────

class MarkedStaticStorage(StaticFilesStorage):
    """URL bertanda: membedakan ``{% static %}`` dari path yang ditulis tangan."""

    def url(self, name):
        return f'/static/hashed/{name}'


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES={
    **TEST_STORAGES,
    'staticfiles': {'BACKEND': 'pasien.tests_poli_v22.MarkedStaticStorage'},
})
class PoliStaticUrlTests(PoliV22Fixture):
    def test_every_poli_page_loads_assets_through_static_storage(self):
        pages = ('/pasien/rajal/', f'/pasien/kunjungan/{self.visit.pk}/asesmen-poli/?step=6')
        for url in pages:
            with self.subTest(url=url):
                body = self.client.get(url).content.decode()
                self.assertIn('href="/static/hashed/css/poli.css"', body)
                self.assertNotRegex(body, r'(?:href|src)="/static/(?:css|js|img)/poli')

    def test_no_template_hardcodes_a_poli_asset(self):
        hardcoded = []
        for path in (settings.BASE_DIR / 'templates').rglob('*.html'):
            if re.search(r'(?:href|src)=["\']/static/(?:css|js|img)/poli', path.read_text(encoding='utf-8')):
                hardcoded.append(path.name)
        self.assertEqual(hardcoded, [])


# ── Review akhir I1: mode Lapis ──────────────────────────────────────────────

class _StepPageMixin:
    """Simpan dan buka satu langkah pada kunjungan fixture."""

    def save(self, step, fields, version=0, user=None):
        from pasien.services.igd_assessment_workflow import save_step
        return save_step(self.visit.pk, user or self.nurse, step, fields, version,
                         service_line='RAJAL_JANTUNG')

    def get_step(self, step, query='', user=None):
        if user:
            self.client.force_login(user)
        return self.client.get(
            f'/pasien/kunjungan/{self.visit.pk}/asesmen-poli/?step={step}{query}')

    def body(self, step, query='', user=None):
        return self.get_step(step, query, user).content.decode()


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class LayerModeReadBlockTests(_StepPageMixin, PoliV22Fixture):
    READ_BLOCK = r'<section class="pj-layer2-read"[^>]*\bdata-poli-layer2-read\b[^>]*>'

    def read_tag(self, body):
        match = re.search(self.READ_BLOCK, body)
        self.assertIsNotNone(match, 'blok ringkasan Lapis 2 tidak dirender')
        return match.group(0)

    def test_read_block_is_rendered_and_toggled_by_attribute(self):
        self.save(3, {'status_merokok': _jantung_field(3, 'status_merokok').choices[0]})
        self.assertNotIn(' hidden', self.read_tag(self.body(3, '&lapis=1')))
        self.assertIn(' hidden', self.read_tag(self.body(3, '&lapis=12')))

    def test_read_block_waits_hidden_when_nothing_is_filled(self):
        for query in ('&lapis=1', '&lapis=12'):
            with self.subTest(query=query):
                self.assertIn(' hidden', self.read_tag(self.body(3, query)))

    def test_no_summary_paragraph_inside_the_hidden_fieldset(self):
        self.assertNotIn('data-poli-layer-summary', self.body(3, '&lapis=1'))

    def test_group_summary_uses_child_labels_and_choice_labels(self):
        self.save(6, {'fisik_kardio': {
            'murmur_derajat': '2/6', 'murmur_lokasi': 'MITRAL', 'jvp': 'TIDAK_MENINGKAT'}})
        rows = {row['label']: row['text']
                for row in self.get_step(6, '&lapis=1').context['layer2_filled']}
        text = rows['Pemeriksaan fisik kardiovaskular']
        self.assertIn('Derajat murmur: 2/6', text)
        self.assertIn('Tekanan vena jugularis (JVP): Tidak Meningkat', text)
        for raw in ('murmur_derajat', 'jvp=', 'TIDAK_MENINGKAT', 'MITRAL'):
            self.assertNotIn(raw, text)

    def test_summary_numbers_use_decimal_comma(self):
        self.save(4, {'berat_badan': 60.5})
        rows = {row['label']: row['text']
                for row in self.get_step(4, '&lapis=1').context['layer2_filled']}
        self.assertEqual(rows['Berat badan (kg)'], '60,5')

    def test_step_without_layer_two_says_so(self):
        self.assertIn('Langkah ini tidak memiliki isian Lapis 2', self.body(7))
        self.assertNotIn('Langkah ini tidak memiliki isian Lapis 2', self.body(3))


# ── Review akhir I2/I3: diagram anatomi ──────────────────────────────────────

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class AnatomyReviewTests(_StepPageMixin, PoliV22Fixture):
    def setUp(self):
        super().setUp()
        self.save(6, {'penanda_anatomi': [
            {'side': 'JANTUNG', 'x': 0.5, 'y': 0.5, 'kind': 'PULSASI_LEMAH', 'label': 'Apeks'},
            {'side': 'FRONT', 'x': 0.2, 'y': 0.3, 'kind': 'NYERI', 'label': 'Lengan kiri'},
        ]})

    def test_keyboard_cursor_element_exists(self):
        self.assertRegex(self.body(6), r'<span[^>]*\bdata-poli-cursor\b[^>]*>')

    def test_marker_list_shows_indonesian_labels_not_codes(self):
        body = self.body(6)
        rows = re.findall(r'<li data-poli-marker-row.*?</li>', body, re.S)
        self.assertEqual(len(rows), 2)
        visible = [re.sub(r'<[^>]+>', ' ', row) for row in rows]
        self.assertIn('Pulsasi lemah', visible[0])
        self.assertIn('Jantung', visible[0])
        self.assertIn('Nyeri', visible[1])
        self.assertIn('Tubuh depan (diagram tubuh lama)', ' '.join(visible[1].split()))
        for text in visible:
            for raw in ('PULSASI_LEMAH', 'JANTUNG', 'FRONT', 'NYERI'):
                self.assertNotIn(raw, text)

    def test_stored_json_keeps_only_validated_keys(self):
        resp = self.get_step(6)
        field = next(item for item in resp.context['fields'] if item['name'] == 'penanda_anatomi')
        for marker in json.loads(field['json']):
            self.assertEqual(set(marker), {'side', 'x', 'y', 'kind', 'label'})

    def test_label_maps_cover_every_accepted_code(self):
        from pasien.anatomy_markers import KIND_LABELS, POLI_KINDS, POLI_SIDES, SIDE_LABELS
        self.assertEqual(set(KIND_LABELS), set(POLI_KINDS))
        self.assertEqual(set(SIDE_LABELS), set(POLI_SIDES))

    def test_no_cyrillic_in_poli_sources(self):
        paths = list((settings.BASE_DIR / 'templates' / 'pasien').glob('_poli*.html'))
        paths += list((settings.BASE_DIR / 'static' / 'js').glob('poli-*.js'))
        for path in paths:
            self.assertIsNone(re.search('[Ѐ-ӿ]', path.read_text(encoding='utf-8')),
                              path.name)


# ── Review akhir I5: angka desimal pada input ────────────────────────────────

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class DecimalInputTests(_StepPageMixin, PoliV22Fixture):
    def input_tag(self, body, name):
        match = re.search(rf'<input type="number" id="poli-field-{name}"[^>]*>', body)
        self.assertIsNotNone(match, name)
        return match.group(0)

    def test_decimal_values_render_with_dot_and_any_step(self):
        self.save(4, {'ttv_suhu': 36.6, 'berat_badan': 60.5, 'tinggi_badan': 165.5,
                      'ttv_nadi': 80})
        body = self.body(4)
        for name, value in (('ttv_suhu', '36.6'), ('berat_badan', '60.5'),
                            ('tinggi_badan', '165.5')):
            with self.subTest(name=name):
                tag = self.input_tag(body, name)
                self.assertIn(f'value="{value}"', tag)
                self.assertIn('step="any"', tag)
        self.assertNotIn('step="any"', self.input_tag(body, 'ttv_nadi'))
        self.assertIn('value="80"', self.input_tag(body, 'ttv_nadi'))

    def test_smoking_estimates_accept_decimals(self):
        self.save(3, {'batang_per_hari': 2.5, 'tahun_merokok': 0.5})
        body = self.body(3)
        self.assertIn('value="0.5"', self.input_tag(body, 'tahun_merokok'))
        self.assertIn('step="any"', self.input_tag(body, 'batang_per_hari'))


# ── Review akhir I6, I7, CB: CSS dan JS yang hanya terlihat di peramban ──────

class PoliStylesheetRuleTests(SimpleTestCase):
    def source(self, relative):
        return (settings.BASE_DIR / 'static' / relative).read_text(encoding='utf-8')

    def media(self, css, query):
        """Gabungan isi semua blok ``@media (<query>)``."""
        blocks = []
        for match in re.finditer(re.escape(f'@media ({query})') + r'\s*\{', css):
            depth, index = 1, match.end()
            while depth and index < len(css):
                depth += {'{': 1, '}': -1}.get(css[index], 0)
                index += 1
            blocks.append(css[match.end():index - 1])
        self.assertTrue(blocks, query)
        return '\n'.join(blocks)

    def test_touch_targets_are_set_once_below_992px(self):
        css = self.source('css/poli.css')
        self.assertEqual(css.count('@media (max-width: 991px)'), 1)
        block = self.media(css, 'max-width: 991px')
        for selector in ('.pj-toggle button', '.pj-steps__link', '.pj-pill',
                         '.pj-anatomy__tabs [role="tab"]', '.pj-anatomy__tools button',
                         '.pj-anatomy__list button', '.pj-field input'):
            self.assertIn(selector, block)
        self.assertIn('min-height: 44px', block)
        self.assertNotIn('min-height: 40px', css)

    def test_desktop_rail_resets_strip_column_sizing(self):
        block = self.media(self.source('css/poli.css'), 'min-width: 1200px')
        self.assertRegex(block, r'\.pj-steps \{[^}]*grid-auto-columns: minmax\(0, 1fr\)')

    def test_step_form_warns_before_leaving_with_unsaved_changes(self):
        self.assertIn("addEventListener('beforeunload'", self.source('js/poli-workflow.js'))

    def test_poli_scripts_have_clean_ui_strings(self):
        for name in ('poli-workflow.js', 'poli-anatomy.js', 'poli-cppt.js',
                     'poli-prescription.js', 'main.js'):
            with self.subTest(name=name):
                text = self.source(f'js/{name}')
                self.assertNotIn('—', text)
                self.assertNotIn('templatetag', text)
                if name != 'main.js':
                    self.assertNotRegex(text, r'[\'"]#(?:[0-9a-fA-F]{3}){1,2}[\'"]')


# ── Temuan verifikasi peramban ───────────────────────────────────────────────

class BrowserFindingRuleTests(SimpleTestCase):
    def css(self):
        return (settings.BASE_DIR / 'static' / 'css' / 'poli.css').read_text(encoding='utf-8')

    def test_queue_table_contains_its_hidden_text(self):
        """Teks ``.visually-hidden`` di tabel bergulir tidak boleh melebarkan halaman."""
        self.assertRegex(self.css(), r'\.pj-queue__table \{[^}]*position: relative')

    def test_signature_canvas_is_visible_and_fits_its_container(self):
        rule = re.search(r'canvas\[data-cppt-canvas\] \{([^}]*)\}', self.css())
        self.assertIsNotNone(rule)
        self.assertIn('max-width: 100%', rule.group(1))
        self.assertIn('border:', rule.group(1))

    def test_checkboxes_do_not_inherit_text_field_sizing(self):
        self.assertRegex(
            self.css(),
            r'\.pj-field input\[type="checkbox"\],\s*\.pj-field input\[type="radio"\] \{[^}]*width: auto')

    def test_later_step_controls_are_styled_from_tokens(self):
        css = self.css()
        for selector in ('.poli-field', '.poli-multi', '.poli-hint', '.poli-rx-table',
                         '.poli-toolbar__btn', '.poli-gdmt-group'):
            self.assertRegex(css, re.escape(selector) + r'[^{}]*\{', selector)

    def test_tablet_strip_centres_its_own_active_step(self):
        """``querySelector`` tanpa lingkup mengambil tautan rail yang tersembunyi."""
        script = (settings.BASE_DIR / 'static' / 'js' / 'poli-workflow.js').read_text(encoding='utf-8')
        self.assertIn("root.querySelector('.pj-steps-strip')", script)
        self.assertIn('strip.scrollLeft', script)

    def test_queue_name_columns_are_not_squeezed(self):
        css = self.css()
        self.assertRegex(css, r'\.pj-queue__table \.pj-queue__dpjp-name \{[^}]*min-width: 11rem')
        self.assertRegex(css, r'\.pj-queue__table \.pj-sticky \{ min-width: 11rem')

    def test_taller_neighbour_does_not_stretch_inputs(self):
        self.assertRegex(self.css(), r'(?m)^\.pj-field \{[^}]*align-content: start')

    def test_app_top_bar_does_not_cover_the_sticky_identity_header(self):
        self.assertRegex(
            self.css(), r'\.main-content:has\(\.pj-shell\) > \.top-bar \{ position: static; \}')

    def test_keyboard_focus_clears_sticky_bars(self):
        css = self.css()
        for rule in ('scroll-padding-top: 10rem', 'scroll-padding-top: 4.5rem',
                     'scroll-padding-bottom: 6rem'):
            self.assertIn(rule, css)

    def test_escape_returns_focus_to_the_step_picker(self):
        script = (settings.BASE_DIR / 'static' / 'js' / 'poli-workflow.js').read_text(encoding='utf-8')
        self.assertIn("picker.querySelector('summary').focus()", script)

    def test_alert_labels_use_clinical_notation_without_em_dash(self):
        from pasien.models import ttv_alerts
        labels = [alert['label'] for alert in ttv_alerts(
            sistole=185, diastole=125, nadi=130, spo2=85, skala_nyeri=7)]
        self.assertIn('Nyeri NRS 7 (\u2265 4): asesmen PQRST', labels)
        for label in labels:
            for banned in ('\u2014', '>=', '<=', '->'):
                self.assertNotIn(banned, label)

    def test_gdmt_status_has_no_em_dash(self):
        source = (settings.BASE_DIR / 'pasien' / 'services' / 'gdmt.py').read_text(encoding='utf-8')
        self.assertIn('Produk belum aktif/direview, belum dapat diresepkan.', source)


# ── Review akhir CC dan temuan kecil ─────────────────────────────────────────

@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class StepShellReviewTests(_StepPageMixin, PoliV22Fixture):
    def identity(self, body):
        start = body.index('data-poli-identity')
        return body[start:body.index('data-poli-nav="rail"')]

    def test_identity_header_names_the_active_dpjp(self):
        self.assertIn('DPJP <strong>dpjp_jantung</strong>', self.identity(self.body(3)))
        self.dpjp_user.profile.full_name = 'dr. Nama Lengkap Uji, Sp.JP(K)'
        self.dpjp_user.profile.save(update_fields=['full_name'])
        self.assertIn('DPJP <strong>dr. Nama Lengkap Uji, Sp.JP(K)</strong>',
                      self.identity(self.body(3)))

    def test_identity_header_states_missing_dpjp(self):
        from pasien.models import PenugasanDpjpEpisode
        PenugasanDpjpEpisode.objects.filter(visit=self.visit).update(is_active=False)
        self.assertIn('DPJP <strong>Belum ditetapkan</strong>', self.identity(self.body(3)))

    def test_red_flag_header_badge_is_short_and_banner_keeps_full_text(self):
        self.save(2, {'red_flag_kardio': 'ANGINA'})
        body = self.body(2)
        label = 'Nyeri Dada Khas Angina (Suspek SKA)'
        self.assertNotIn(label, self.identity(body))
        self.assertIn('Red flag', self.identity(body))
        banner = body[body.index('pj-banner--red'):]
        self.assertIn(label, banner[:banner.index('</div>')])

    def test_next_step_link_follows_layer_mode(self):
        body = self.body(4, '&lapis=1')
        self.assertRegex(body, r'data-poli-next-step href="\?step=5&amp;lapis=L1"')
        self.assertIn('Langkah berikutnya', body)
        self.assertNotIn('data-poli-next-step', self.body(10, user=self.dpjp_user))

    def test_next_step_link_stays_for_read_only_account(self):
        body = self.body(4, user=self.admin)
        self.assertNotIn('Simpan langkah 4', body)
        self.assertIn('data-poli-next-step', body)

    def test_derived_values_sit_under_their_source_inputs(self):
        self.save(4, {'ttv_sistole': 128, 'ttv_diastole': 82, 'berat_badan': 60.5,
                      'tinggi_badan': 165})
        body = self.body(4)
        for source, following, key, text in (
            ('ttv_diastole', 'ttv_nadi', 'map', '97,3 mmHg, Normal'),
            ('berat_badan', 'tinggi_badan', 'delta_bb', 'Kunjungan jantung pertama'),
            ('tinggi_badan', None, 'imt', '22,22 kg/m², Normal'),
        ):
            with self.subTest(source=source):
                start = body.index(f'id="poli-field-{source}"')
                end = body.index(f'id="poli-field-{following}"') if following else body.index('</form>')
                chunk = body[start:end] if start < end else body[start:]
                self.assertRegex(chunk, rf'class="pj-derived"[^>]*>[^<]*<span data-poli-derived="{key}">{re.escape(text)}')

    def test_brinkman_sits_under_smoking_years(self):
        self.save(3, {'batang_per_hari': 20, 'tahun_merokok': 15})
        body = self.body(3)
        start = body.index('id="poli-field-tahun_merokok"')
        self.assertIn('<span data-poli-derived="brinkman">300 (klasifikasi belum ditetapkan)',
                      body[start:start + 700])

    def test_registration_template_comment_is_not_sent_to_browser(self):
        self.client.force_login(self.admin)
        html = self.client.get('/pasien/pendaftaran/').content.decode()
        self.assertNotIn('Jasa Raharja bukan kode', html)
        self.assertNotIn('{#', html)


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class AllergyMasterWriteTests(_StepPageMixin, PoliV22Fixture):
    ALLERGY = {'alergi_status': 'OBAT', 'alergi_zat': 'Penisilin', 'alergi_reaksi': 'Ruam'}

    def master(self):
        self.patient.refresh_from_db()
        return self.patient.alergi_obat

    def remove_from_master(self):
        self.patient.alergi_obat = ''
        self.patient.save(update_fields=['alergi_obat'])

    def test_unrelated_later_save_does_not_restore_removed_entry(self):
        first = self.save(3, self.ALLERGY)
        self.assertEqual(self.master(), 'Penisilin (Ruam)')
        self.remove_from_master()
        second = self.save(3, {'anamnesis_rps': 'Sesak saat aktivitas.'}, first.version)
        self.assertEqual(self.master(), '')
        # Formulir peramban selalu mengirim ulang isian alergi yang tidak berubah.
        self.save(3, {**self.ALLERGY, 'anamnesis_rps': 'Membaik.'}, second.version)
        self.assertEqual(self.master(), '')

    def test_changed_allergy_is_still_written(self):
        first = self.save(3, self.ALLERGY)
        self.save(3, {**self.ALLERGY, 'alergi_zat': 'Aspirin'}, first.version)
        self.assertEqual(self.master(), 'Penisilin (Ruam); Aspirin (Ruam)')


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class ClearedFieldTests(_StepPageMixin, PoliV22Fixture):
    """Isian yang dikosongkan harus benar-benar hilang dari draft."""

    def draft(self, step):
        return self.workflow_for(self.visit).draft_payload[str(step)]

    def test_emptied_number_and_text_are_removed_and_other_keys_stay(self):
        self.save(4, {'berat_badan': 60.5, 'tinggi_badan': 165, 'nyeri_p': 'Aktivitas'})
        self.save(4, {'berat_badan': None, 'nyeri_p': ''}, version=1)
        self.assertEqual(self.draft(4), {'tinggi_badan': 165})

    def test_emptied_select_is_removed(self):
        self.save(2, {'alur_awal': self.first_choice(2, 'alur_awal'), 'keluhan_utama': 'Nyeri'})
        self.save(2, {'alur_awal': ''}, version=1)
        self.assertEqual(self.draft(2), {'keluhan_utama': 'Nyeri'})

    def test_stored_code_the_form_cannot_show_is_not_erased_by_a_blank(self):
        """Select yang tidak mengenal kode tersimpan mengirim kosong; kode dijaga."""
        self.save(2, {'keluhan_utama': 'Nyeri'})
        workflow = self.workflow_for(self.visit)
        workflow.draft_payload['2']['alur_awal'] = 'KODE_TIDAK_DIKENAL'
        workflow.save(update_fields=['draft_payload'])
        self.save(2, {'alur_awal': ''}, version=1)
        self.assertEqual(self.draft(2)['alur_awal'], 'KODE_TIDAK_DIKENAL')

    def test_conditional_allergy_rule_sees_the_cleared_value(self):
        from pasien.services.igd_assessment_workflow import WorkflowValidation
        self.save(3, {'alergi_status': 'OBAT', 'alergi_zat': 'Aspirin', 'alergi_reaksi': 'Ruam'})
        with self.assertRaises(WorkflowValidation) as ctx:
            self.save(3, {'alergi_zat': ''}, version=1)
        self.assertIn('alergi_zat', ctx.exception.errors)

    def first_choice(self, step, name):
        from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS
        return next(f for f in RAJAL_JANTUNG_STEPS[step].fields if f.name == name).choices[0]


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class SecondReviewShellTests(_StepPageMixin, PoliV22Fixture):
    def identity(self, body):
        start = body.index('data-poli-identity')
        return body[start:body.index('data-poli-nav="rail"')]

    def test_final_episode_names_the_dpjp_who_held_it_at_finalization(self):
        from pasien.models import PenugasanDpjpEpisode
        self.save(2, {'keluhan_utama': 'Nyeri'})
        today = timezone.localdate()
        PenugasanDpjpEpisode.objects.filter(visit=self.visit).update(
            valid_from=today - timezone.timedelta(days=60),
            valid_until=today - timezone.timedelta(days=30))
        workflow = self.workflow_for(self.visit)
        workflow.status = 'FINAL'
        workflow.finalized_at = timezone.now() - timezone.timedelta(days=40)
        workflow.save(update_fields=['status', 'finalized_at'])
        header = self.identity(self.body(3, user=self.dpjp_user))
        self.assertIn('DPJP <strong>dpjp_jantung</strong>', header)

    def test_open_episode_with_expired_assignment_still_says_missing(self):
        from pasien.models import PenugasanDpjpEpisode
        today = timezone.localdate()
        PenugasanDpjpEpisode.objects.filter(visit=self.visit).update(
            valid_from=today - timezone.timedelta(days=60),
            valid_until=today - timezone.timedelta(days=30))
        self.assertIn('DPJP <strong>Belum ditetapkan</strong>', self.identity(self.body(3)))

    def test_pqrst_text_stays_visible_when_score_drops_below_threshold(self):
        self.save(4, {'ttv_skala_nyeri': 2, 'nyeri_p': 'Aktivitas'})
        body = self.body(4)
        self.assertRegex(body, r'data-poli-show-source="ttv_skala_nyeri">\s*<label[^>]*for="poli-field-nyeri_p"')
        self.assertRegex(body, r'data-poli-show-source="ttv_skala_nyeri" hidden>\s*<label[^>]*for="poli-field-nyeri_q"')

    def test_readonly_step_disables_input_mode_controls(self):
        body = self.body(8, user=self.nurse)
        self.assertRegex(body, r'name="input_mode" value="[^"]*" disabled')
        self.assertRegex(body, r'data-poli-mode="MANUAL"[^>]*disabled')


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class TransferIgdTests(_StepPageMixin, PoliV22Fixture):
    """Tombol "Transfer ke IGD" mendaftarkan pasien ke antrean IGD."""

    def red_flag(self):
        self.save(2, {'red_flag_kardio': 'ANGINA'})

    def transfer(self, user=None):
        self.client.force_login(user or self.nurse)
        return self.client.post(
            reverse('pasien:poli_transfer_igd', args=[self.visit.pk]), follow=True)

    def igd_visits(self):
        return KunjunganPasien.objects.filter(pasien=self.patient, jenis_kunjungan='IGD')

    def test_nurse_and_dpjp_see_a_transfer_form_not_a_link_they_cannot_open(self):
        self.red_flag()
        action = reverse('pasien:poli_transfer_igd', args=[self.visit.pk])
        for user in (self.nurse, self.dpjp_user):
            with self.subTest(user=user.username):
                body = self.body(2, user=user)
                self.assertIn(f'action="{action}"', body)
                self.assertNotIn(f'href="{reverse("pasien:igd_dashboard")}">Transfer', body)

    def test_transfer_registers_a_red_triage_igd_visit_and_returns_to_the_module(self):
        self.red_flag()
        response = self.transfer()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0].split('?')[0],
                         reverse('pasien:poli_workflow', args=[self.visit.pk]))
        igd = self.igd_visits().get()
        self.assertEqual((igd.triage, igd.status, igd.flag_khusus), ('MERAH', 'TRIAGE', 'KRITIS'))
        self.assertTrue(igd.nomor_antrean)
        self.assertEqual(igd.penjamin, self.visit.penjamin)
        self.assertIn(self.visit.no_kunjungan, igd.catatan_admisi)
        self.assertIn('Nyeri Dada Khas Angina', igd.catatan_admisi)
        self.assertContains(response, igd.nomor_antrean)
        self.assertNotContains(response, 'name="transfer-igd"')

    def test_second_transfer_does_not_create_a_second_visit(self):
        self.red_flag()
        self.transfer()
        self.transfer(self.dpjp_user)
        self.assertEqual(self.igd_visits().count(), 1)

    def test_transferred_visit_leaves_the_poli_queue(self):
        """Pasien yang sudah di antrean IGD tidak boleh tetap menunggu di poli."""
        self.red_flag()
        self.assertContains(self.client.get(reverse('pasien:rajal_dashboard')),
                            self.visit.no_kunjungan)
        self.transfer()
        self.visit.refresh_from_db()
        self.assertEqual((self.visit.status, self.visit.status_antrean), ('DISPOSISI', 'SELESAI'))
        self.client.force_login(self.nurse)
        antrean = self.client.get(reverse('pasien:rajal_dashboard')).context['pasien_rajal_list']
        self.assertNotIn(self.visit.pk, [k.pk for k in antrean])

    def _dasbor(self, user):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:rajal_dashboard') + '?poli=POLI_JANTUNG')

    def test_released_episode_is_listed_apart_with_a_step_10_link(self):
        """DPJP tetap menemukan episode yang dilepas, di daftar terpisah dari antrean."""
        self.red_flag()
        self.assertNotContains(self._dasbor(self.dpjp_user), 'data-poli-dialihkan')
        self.transfer()
        igd = self.igd_visits().get()
        response = self._dasbor(self.dpjp_user)
        self.assertContains(response, 'data-poli-dialihkan')
        self.assertContains(response, 'Dialihkan ke IGD')
        self.assertContains(response, igd.nomor_antrean)
        self.assertContains(
            response, reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=10')
        self.assertEqual(list(response.context['pasien_rajal_list']), [])

    def test_released_episode_disappears_once_the_poli_episode_is_final(self):
        self.red_flag()
        self.transfer()
        IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit).update(status='FINAL')
        self.assertNotContains(self._dasbor(self.dpjp_user), 'data-poli-dialihkan')

    def test_transferred_episode_stays_open_for_the_dpjp_disposition(self):
        """Episode keluar dari antrean, bukan ditutup: Langkah 10 tetap bisa dibuka."""
        self.red_flag()
        self.transfer()
        self.client.force_login(self.dpjp_user)
        response = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=10')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sudah di antrean IGD')

    def test_transfer_without_red_flag_is_refused(self):
        response = self.transfer()
        self.assertFalse(self.igd_visits().exists())
        self.assertContains(response, 'Transfer ke IGD memerlukan red flag')

    def test_non_clinical_team_role_cannot_transfer(self):
        self.red_flag()
        self.client.force_login(self.records)
        response = self.client.post(reverse('pasien:poli_transfer_igd', args=[self.visit.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.igd_visits().exists())

    def test_get_does_not_transfer(self):
        self.red_flag()
        response = self.client.get(reverse('pasien:poli_transfer_igd', args=[self.visit.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertFalse(self.igd_visits().exists())


class QueueFitsEveryWidthTests(SimpleTestCase):
    """Antrean tidak boleh menyembunyikan aksi di balik geser samping."""
    source = PoliStylesheetRuleTests.source
    media = PoliStylesheetRuleTests.media

    def test_cards_replace_the_table_below_1200px(self):
        block = self.media(self.source('css/poli.css'), 'max-width: 1199px')
        self.assertRegex(block, r'\.pj-queue__table \{ display: none; \}')
        self.assertRegex(block, r'\.pj-queue__card-list \{[^}]*display: grid')

    def test_table_has_four_columns_so_actions_fit_at_1366px(self):
        text = (settings.BASE_DIR / 'templates' / 'pasien' / 'rajal_dashboard.html').read_text(
            encoding='utf-8')
        head = text[text.index('<thead'):text.index('</thead>')]
        self.assertEqual(
            re.findall(r'<th[^>]*>([^<]+)</th>', head),
            ['Pasien', 'Antrean', 'Status dan DPJP', 'Aksi'])
        self.assertNotIn('min-width: 260px', head)


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class Step9AccessibleControlTests(_StepPageMixin, PoliV22Fixture):
    def regulation(self, **file_fields):
        from akreditasi.models import (
            Category, EvidenceFile, EvidenceReq, Framework, StandardItem,
        )
        framework = Framework.objects.create(name='QA V22', version='QA')
        category = Category.objects.create(framework=framework, code='QAR', name='QA')
        item = StandardItem.objects.create(
            category=category, code='QA.R', sub_standard='QA.R.1',
            sub_title='Uji', description='Uji.')
        requirement = EvidenceReq.objects.create(
            standard_item=item, category_type='R', title='Panduan Praktik Uji')
        EvidenceFile.objects.create(
            requirement=requirement, file_name='ppk.pdf', status='VALID', **file_fields)

    def test_regulation_with_a_file_opens_it(self):
        self.regulation(file_url='https://example.invalid/ppk.pdf')
        body = self.body(9)
        self.assertRegex(body, r'<a href="https://example\.invalid/ppk\.pdf" target="_blank"')
        self.assertNotIn('href="#" data-poli-preview', body)

    def test_regulation_without_a_file_is_text_not_a_dead_link(self):
        self.regulation()
        body = self.body(9)
        self.assertIn('Panduan Praktik Uji', body)
        self.assertNotRegex(body, r'<a href="#"[^>]*data-poli-preview')
        self.assertIn('Berkas belum diunggah', body)

    def test_signature_has_a_keyboard_path(self):
        # Formulir CPPT hanya dirender bagi akun berlayanan profesional, jadi
        # kontrolnya diperiksa pada sumber templat.
        body = (settings.BASE_DIR / 'templates' / 'pasien' / 'poli_workflow.html').read_text(
            encoding='utf-8')
        self.assertRegex(body, r'<button type="button"[^>]*data-cppt-type-signature')
        self.assertRegex(body, r'data-cppt-canvas data-cppt-signer="\{\{ request\.user')
        script = (settings.BASE_DIR / 'static' / 'js' / 'poli-cppt.js').read_text(encoding='utf-8')
        self.assertIn('data-cppt-type-signature', script)
        self.assertIn('fillText', script)

    def test_document_links_are_touch_sized(self):
        css = (settings.BASE_DIR / 'static' / 'css' / 'poli.css').read_text(encoding='utf-8')
        block = PoliStylesheetRuleTests.media(self, css, 'max-width: 991px')
        self.assertIn('.poli-doc-list a', block)
        self.assertIn('.pj-main .poli-hint a', block)


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class RegistrationPageTextTests(PoliV22Fixture):
    def test_registration_page_has_no_em_dash(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        found = [body[max(0, m.start() - 60):m.start() + 40].replace('\n', ' ')
                 for m in re.finditer('\u2014', body)]
        self.assertFalse(found, '\n'.join(found))


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class ReadableClinicalTextTests(_StepPageMixin, PoliV22Fixture):
    """Layar klinis tidak menampilkan kode mentah atau catatan pengembang."""

    def filled(self):
        self.save(4, {'ttv_sistole': 128, 'ttv_diastole': 82, 'berat_badan': 80,
                      'tinggi_badan': 165})
        self.save(3, {'batang_per_hari': 10, 'tahun_merokok': 3}, version=1)

    def test_side_panel_uses_words_not_codes_or_setting_names(self):
        self.filled()
        for step in (1, 4, 9):
            with self.subTest(step=step):
                body = self.body(step)
                if step == 4:
                    # MAP dan IMT panel mengikuti nilai langkah yang dibuka.
                    panel = body[body.index('Ringkasan kunjungan'):]
                    self.assertIn('Obesitas I', panel)
                    self.assertIn('belum diratifikasi Komite Medis', panel)
                for banned in ('OBESITAS_I', '>NORMAL', 'AMBIGU', 'ADR-', 'CLINICAL_HT',
                               'draft_payload', 'matriks §'):
                    self.assertNotIn(banned, body)

    def test_vitals_source_is_named_for_people(self):
        from pasien.services.professional_presentation import latest_vitals
        self.filled()
        vitals = latest_vitals(self.visit, self.workflow_for(self.visit))
        self.assertEqual(vitals['source_label'], 'Langkah 4 (Tanda-Tanda Vital)')

    def test_cppt_objective_text_has_no_em_dash_or_anatomy_codes(self):
        from pasien.services.professional_presentation import (
            LABELS, cppt_objective_default,
        )
        self.visit.penanda_anatomi = [
            {'side': 'JANTUNG', 'kind': 'MURMUR', 'label': '', 'x': 0.5, 'y': 0.5}]
        self.visit.save(update_fields=['penanda_anatomi'])
        OrderPenunjang.objects.create(
            kunjungan=self.visit, jenis='EKG', nama_pemeriksaan='EKG 12-lead',
            status='SELESAI')
        text = cppt_objective_default(self.visit)
        self.assertNotIn('\u2014', text)
        self.assertIn('EKG 12-lead, hasil belum diinterpretasi', text)
        self.assertIn('Murmur (Jantung)', text)
        for banned in ('JANTUNG', 'MURMUR', 'x=0.5'):
            self.assertNotIn(banned, text)
        self.assertFalse([label for label in LABELS.values() if '\u2014' in label])

    def test_staff_messages_do_not_name_model_fields(self):
        source = (settings.BASE_DIR / 'pasien' / 'asesmen_tindakan.py').read_text(encoding='utf-8')
        self.assertNotIn("pada TindakanAsesmen.execution_team '", source)
        template = (settings.BASE_DIR / 'templates' / 'pasien' / 'poli_workflow.html').read_text(
            encoding='utf-8')
        self.assertNotIn('{{ line.execution_team|default:"-" }}', template)
        script = (settings.BASE_DIR / 'static' / 'js' / 'poli-workflow.js').read_text(
            encoding='utf-8')
        self.assertIn('fieldLabel(first)', script)

    def test_adjustment_note_has_no_em_dash(self):
        from pasien.services.gdmt import adjustment_note
        self.assertNotIn('\u2014', adjustment_note('TITRASI_NAIK', 'sesak membaik'))


class HeartDiagramTests(SimpleTestCase):
    """Diagram jantung: satu titik per area auskultasi, orientasi tampak depan."""

    NS = '{http://www.w3.org/2000/svg}'

    def tree(self):
        from xml.etree import ElementTree
        path = settings.BASE_DIR / 'static' / 'img' / 'poli' / 'jantung.svg'
        return ElementTree.fromstring(path.read_text(encoding='utf-8'))

    def areas(self):
        found = {}
        for group in self.tree().iter(f'{self.NS}g'):
            name = group.get('data-area')
            if not name:
                continue
            circle = group.find(f'{self.NS}circle')
            texts = ' '.join((node.text or '') for node in group.findall(f'{self.NS}text'))
            found[name] = (float(circle.get('cx')), float(circle.get('cy')), texts)
        return found

    def test_each_auscultation_area_has_its_own_point_and_label(self):
        areas = self.areas()
        self.assertEqual(sorted(areas), ['aorta', 'mitral', 'pulmonal', 'trikuspid'])
        for name, word in (('aorta', 'Aorta'), ('pulmonal', 'Pulmonal'),
                           ('trikuspid', 'Trikuspid'), ('mitral', 'Mitral')):
            self.assertIn(word, areas[name][2])
        self.assertEqual(len({(x, y) for x, y, _ in areas.values()}), 4)

    def test_front_view_orientation(self):
        areas = self.areas()
        middle = 160
        # Tampak depan: kanan pasien ada di kiri gambar.
        self.assertLess(areas['aorta'][0], middle)
        for name in ('pulmonal', 'trikuspid', 'mitral'):
            self.assertGreater(areas[name][0], middle, name)
        self.assertLess(areas['aorta'][1], areas['trikuspid'][1])
        self.assertGreater(areas['mitral'][0], areas['trikuspid'][0])
        words = ' '.join((node.text or '') for node in self.tree().iter(f'{self.NS}text'))
        self.assertIn('Kanan pasien', words)
        self.assertIn('Kiri pasien', words)

    def test_chambers_are_coloured(self):
        fills = {node.get('fill') for node in self.tree().iter(f'{self.NS}path')}
        self.assertGreaterEqual(len(fills - {None, 'none'}), 2)


class DesignDeviationTests(SimpleTestCase):
    def css(self):
        return (settings.BASE_DIR / 'static' / 'css' / 'poli.css').read_text(encoding='utf-8')

    def test_step_number_sits_in_a_24px_box(self):
        self.assertRegex(self.css(), r'\.pj-steps__num \{[^}]*width: 24px;[^}]*height: 24px')

    def test_filter_pills_follow_the_control_radius(self):
        self.assertNotIn('999px', self.css())

    def test_phone_identity_header_flows_inline(self):
        block = PoliStylesheetRuleTests.media(self, self.css(), 'max-width: 767px')
        self.assertRegex(block, r'\.pj-id__row \{ display: contents; \}')
