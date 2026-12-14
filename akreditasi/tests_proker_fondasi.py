"""Tes fondasi Program Kerja Unit (PMKP): field jenjang, penugasan, flag AI, label KPC, RLS."""
import importlib
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.test import TestCase

from akreditasi import proker_models
from akreditasi.models import InsidenKeselamatan, SystemConfig
from akreditasi.proker_models import PenugasanPMKP
from akreditasi.tests_utils import make_unit, make_user


class FondasiProkerTests(TestCase):
    def test_field_jenjang_default_kosong(self):
        unit = make_unit('U-PRK', 'Unit Proker')
        unit.refresh_from_db()
        self.assertIsNone(unit.jenjang_proker)
        self.assertIsNone(unit.induk_proker)
        self.assertIs(unit.jenjang_proker_manual, False)

    def test_induk_proker_related_name_dan_set_null(self):
        induk = make_unit('U-IND', 'Induk', level=2)
        anak = make_unit('U-ANK', 'Anak', induk_proker=induk)
        self.assertEqual(list(induk.anak_proker.all()), [anak])
        induk.delete()
        anak.refresh_from_db()
        self.assertIsNone(anak.induk_proker)

    def test_jenjang_proker_menolak_di_luar_1_sampai_4(self):
        unit = make_unit('U-JNJ', 'Unit Jenjang')
        for nilai in (0, 5):
            unit.jenjang_proker = nilai
            with self.assertRaises(ValidationError):
                unit.full_clean(exclude=['parent', 'induk_proker'])
        for nilai in (1, 4):
            unit.jenjang_proker = nilai
            unit.full_clean(exclude=['parent', 'induk_proker'])

    def test_penugasan_unik(self):
        user = make_user('pj1', 'UNIT_USER')
        unit = make_unit('U-PNG', 'Unit Penugasan')
        PenugasanPMKP.objects.create(user=user, unit=unit, peran='PJ_PMKP_UNIT')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PenugasanPMKP.objects.create(user=user, unit=unit, peran='PJ_PMKP_UNIT')
        PenugasanPMKP.objects.create(user=user, unit=unit, peran='PENGUMPUL_DATA')
        self.assertEqual(PenugasanPMKP.objects.count(), 2)

    def test_penugasan_bawaan_aktif_dan_mulai_hari_ini(self):
        from django.utils import timezone
        user = make_user('pj2', 'UNIT_USER')
        unit = make_unit('U-PN2', 'Unit Penugasan 2')
        p = PenugasanPMKP.objects.create(user=user, unit=unit, peran='VALIDATOR_DATA')
        self.assertTrue(p.aktif)
        self.assertEqual(p.mulai, timezone.localdate())
        self.assertIsNone(p.selesai)
        self.assertEqual(
            [k for k, _ in PenugasanPMKP.PERAN_CHOICES],
            ['PJ_PMKP_UNIT', 'PENGUMPUL_DATA', 'VALIDATOR_DATA'],
        )

    def test_label_kpc(self):
        self.assertEqual(
            dict(InsidenKeselamatan.JENIS_CHOICES)['KPC'], 'KPC: Kondisi Potensial Cedera'
        )
        from akreditasi.mutu_laporan import IKP_JENIS
        self.assertEqual(dict(IKP_JENIS)['KPC'], 'KPC: Kondisi Potensial Cedera')

    def test_ai_enable_proker_bawaan_mati(self):
        self.assertIs(SystemConfig.get_solo().ai_enable_proker, False)

    def test_semua_tabel_proker_terlindungi_rls(self):
        """Setiap tabel model proker_models (termasuk through M2M) harus ada di migrasi RLS.

        Konvensi: ``TABEL_TERLINDUNGI`` memuat nama model; through M2M ditulis
        ``'Model.field'``. Fase berikutnya menambah migrasi ``*_rls_proker_*.py``.
        """
        diharapkan = set()
        for obj in vars(proker_models).values():
            if (isinstance(obj, type) and issubclass(obj, models.Model)
                    and obj.__module__ == proker_models.__name__
                    and not obj._meta.abstract):
                diharapkan.add(obj.__name__)
                for f in obj._meta.get_fields():
                    if isinstance(f, models.ManyToManyField) and f.model is obj:
                        diharapkan.add(f'{obj.__name__}.{f.name}')
        terdaftar = set()
        folder = Path(__file__).parent / 'migrations'
        for berkas in sorted(folder.glob('*_rls_proker_*.py')):
            modul = importlib.import_module(f'akreditasi.migrations.{berkas.stem}')
            terdaftar.update(modul.TABEL_TERLINDUNGI)
        self.assertEqual(diharapkan, terdaftar)
