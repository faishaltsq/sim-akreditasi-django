"""Mode RME Poli Jantung berlaku untuk setiap kunjungan jantung di antrean.

Antrean menentukan mode RME dari unit kerja. Kiosk APM dan pendaftaran tanpa
unit petugas hanya menyimpan nama poliklinik, jadi unitnya harus distempel.
"""
import importlib

from django.apps import apps as django_apps
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import KunjunganPasien

from .tests_poli_workflow import TEST_STORAGES, PoliFixture


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class StempelUnitJantungTest(PoliFixture):
    def _visit(self, no, poliklinik, **extra):
        extra.setdefault('jenis_kunjungan', 'RAJAL')
        return KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan=no, tanggal_masuk=timezone.now(),
            poliklinik=poliklinik, **extra)

    def test_kunjungan_jantung_tanpa_unit_distempel(self):
        nilai_jantung = (
            'POLI_JANTUNG', 'Poli Jantung & Pembuluh Darah', 'POLI-JANTUNG')
        for nomor, nilai in enumerate(nilai_jantung):
            with self.subTest(poliklinik=nilai):
                visit = self._visit(f'QA-RME-{nomor}', nilai)
                visit.refresh_from_db()
                self.assertEqual(visit.unit_kerja, self.unit)

    def test_poli_lain_dan_nama_ambigu_tidak_distempel(self):
        nilai_lain = (
            'POLI_PARU', 'Poli Penyakit Dalam (Interna)', 'POLI_UMUM', 'Poli', '')
        for nomor, nilai in enumerate(nilai_lain):
            with self.subTest(poliklinik=nilai):
                visit = self._visit(f'QA-RME-L{nomor}', nilai)
                visit.refresh_from_db()
                self.assertIsNone(visit.unit_kerja)

    def test_unit_yang_sudah_ada_tidak_ditimpa(self):
        visit = self._visit('QA-RME-U', 'POLI_JANTUNG', unit_kerja=self.other_unit)
        visit.refresh_from_db()
        self.assertEqual(visit.unit_kerja, self.other_unit)

    def test_unit_jantung_nonaktif_tidak_dipakai(self):
        self.unit.is_active = False
        self.unit.save(update_fields=['is_active'])
        visit = self._visit('QA-RME-N', 'POLI_JANTUNG')
        visit.refresh_from_db()
        self.assertIsNone(visit.unit_kerja)

    def test_antrean_memberi_mode_rme(self):
        visit = self._visit('QA-RME-A', 'Poli Jantung & Pembuluh Darah')
        self.client.force_login(self.nurse)
        response = self.client.get(reverse('pasien:rajal_dashboard'))
        self.assertEqual(response.status_code, 200)
        rows = {row.pk: row for row in response.context['pasien_rajal_list']}
        self.assertTrue(rows[visit.pk].poli_deep_link)
        self.assertContains(
            response,
            reverse('pasien:poli_workflow', args=[visit.pk]) + '?step=1')

    def test_migration_mengisi_baris_aktif_saja(self):
        aktif = self._visit('QA-RME-M1', 'Poli Jantung & Pembuluh Darah')
        selesai = self._visit('QA-RME-M2', 'POLI_JANTUNG', status='PULANG')
        lain = self._visit('QA-RME-M3', 'POLI_PARU')
        milik_lain = self._visit(
            'QA-RME-M4', 'POLI_JANTUNG', unit_kerja=self.other_unit)
        # Tiru baris yang dibuat sebelum stempel ada.
        KunjunganPasien.objects.filter(
            pk__in=[aktif.pk, selesai.pk, lain.pk]).update(unit_kerja=None)

        modul = importlib.import_module(
            'pasien.migrations.0049_stempel_unit_poli_jantung')
        modul.stempel_unit_poli_jantung(django_apps, None)

        hasil = dict(KunjunganPasien.objects.filter(
            pk__in=[aktif.pk, selesai.pk, lain.pk, milik_lain.pk],
        ).values_list('pk', 'unit_kerja_id'))
        self.assertEqual(hasil[aktif.pk], self.unit.pk)
        self.assertIsNone(hasil[selesai.pk])
        self.assertIsNone(hasil[lain.pk])
        self.assertEqual(hasil[milik_lain.pk], self.other_unit.pk)
