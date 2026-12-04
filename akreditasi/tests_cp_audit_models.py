"""Tes model audit kepatuhan clinical pathway (Task 2)."""
import importlib
import types
from datetime import date
from decimal import Decimal

from django.apps import apps
from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from akreditasi.cp_audit_models import (
    AuditJawaban,
    AuditKepatuhanCP,
    JalurKlinis,
    SubKriteria,
)
from pasien.models import KunjunganPasien, Pasien


class CpAuditModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.auditor = User.objects.create_user(username="auditor-cp", password="x")
        cls.penilai_lain = User.objects.create_user(username="penilai-cp", password="x")
        cls.pasien = Pasien.objects.create(
            no_rm="RM-CP-001",
            nama_lengkap="Pasien Contoh",
            jenis_kelamin="L",
            tanggal_lahir=date(1980, 1, 1),
        )
        cls.jalur = JalurKlinis.objects.create(
            kode="CP-DM2",
            nama="Clinical pathway DM tipe 2",
            icd10_prefix=["E11"],
            aktif=True,
        )

    def _kunjungan(self, nomor):
        return KunjunganPasien.objects.create(
            pasien=self.pasien,
            no_kunjungan=nomor,
            jenis_kunjungan="RANAP",
            tanggal_masuk=timezone.now(),
        )

    def _sampel(self, kode_sampel, kunjungan=None, **extra):
        data = {
            "kode_sampel": kode_sampel,
            "kunjungan": kunjungan,
            "no_rm": self.pasien.no_rm,
            "jalur": self.jalur,
            "ruang": "Melati",
            "penjamin": "BPJS",
            "dpjp": "dr. Contoh",
            "tanggal_masuk": date(2026, 1, 5),
            "status_keluar": "PULANG",
            "auditor": self.auditor,
            "tanggal_audit": date(2026, 1, 8),
            "status": "DRAFT",
            "catatan": "",
        }
        data.update(extra)
        return AuditKepatuhanCP.objects.create(**data)

    def test_kunjungan_tidak_bisa_diaudit_dua_kali(self):
        kunjungan = self._kunjungan("KJ-CP-001")
        self._sampel("SMP-001", kunjungan=kunjungan)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._sampel("SMP-002", kunjungan=kunjungan)

    def test_jawaban_unik_per_penilai(self):
        sampel = self._sampel("SMP-010")
        sub = SubKriteria.objects.create(
            kode="SK-01",
            komponen="K1",
            uraian="Assesmen awal",
            urutan=1,
            aktif=True,
        )
        AuditJawaban.objects.create(
            sampel=sampel,
            sub_kriteria=sub,
            penilai=self.auditor,
            nilai="SESUAI",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AuditJawaban.objects.create(
                    sampel=sampel,
                    sub_kriteria=sub,
                    penilai=self.auditor,
                    nilai="TIDAK",
                    kategori_variansi="TENAGA",
                )
        AuditJawaban.objects.create(
            sampel=sampel,
            sub_kriteria=sub,
            penilai=self.penilai_lain,
            nilai="NA",
        )
        self.assertEqual(sampel.jawaban.count(), 2)

    def test_los_hari_none_bila_belum_keluar(self):
        sampel = self._sampel("SMP-020", tanggal_masuk=date(2026, 1, 5))
        self.assertIsNone(sampel.tanggal_keluar)
        self.assertIsNone(sampel.los_hari)

    def test_los_hari_memakai_hari_kalender_minimal_satu(self):
        sampel = self._sampel(
            "SMP-021", tanggal_masuk=date(2026, 12, 1), tanggal_keluar=date(2026, 12, 2))
        self.assertEqual(sampel.los_hari, 1)
        sama = self._sampel(
            "SMP-022", tanggal_masuk=date(2026, 12, 1), tanggal_keluar=date(2026, 12, 1))
        self.assertEqual(sama.los_hari, 1)
        lima = self._sampel(
            "SMP-023", tanggal_masuk=date(2026, 12, 1), tanggal_keluar=date(2026, 12, 6))
        self.assertEqual(lima.los_hari, 5)

    def test_los_hari_none_bila_tanggal_keluar_sebelum_masuk(self):
        sampel = self._sampel(
            "SMP-024", tanggal_masuk=date(2026, 12, 5), tanggal_keluar=date(2026, 12, 1))
        self.assertIsNone(sampel.los_hari)

    def test_jalur_toleransi_biaya_default_nol_dan_belum_ditinjau(self):
        jalur = JalurKlinis.objects.create(
            kode="CP-STROKE",
            nama="Clinical pathway stroke",
            icd10_prefix=["I63"],
        )
        self.assertEqual(jalur.toleransi_biaya_persen, Decimal("0.00"))
        self.assertIsNone(jalur.ditinjau_oleh)
        self.assertIsNone(jalur.ditinjau_pada)

    def test_rls_dilewati_di_sqlite(self):
        if connection.vendor != "sqlite":
            self.skipTest("Uji ini hanya berlaku pada SQLite")
        modul = importlib.import_module("akreditasi.migrations.0065_rls_cp_audit")
        editor = types.SimpleNamespace(connection=types.SimpleNamespace(vendor="sqlite"))
        self.assertIsNone(modul.protect_tables(apps, editor))
