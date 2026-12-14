"""Tes model Program Kerja Unit: ProgramKerja, PersetujuanProker, NomorDokumenProker."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from akreditasi.proker_models import (
    JENIS_PER_JENJANG, NomorDokumenProker, PersetujuanProker, ProgramKerja,
)
from akreditasi.tests_utils import make_unit, make_user


class ProgramKerjaModelTests(TestCase):
    def setUp(self):
        self.unit = make_unit('UJI-PRG', 'Unit Uji Program')
        self.user = make_user('uji_prg', 'ADMIN')

    def _program(self, **kw):
        data = dict(jenis='RK_UNIT', unit=self.unit, tahun=2027, nomor='RK-UJI-PRG-2027-01')
        data.update(kw)
        return ProgramKerja.objects.create(**data)

    def test_unik_jenis_unit_tahun(self):
        self._program()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._program(nomor='RK-UJI-PRG-2027-02')

    def test_nomor_unik(self):
        self._program()
        unit2 = make_unit('UJI-PRG2', 'Unit Uji Program 2')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._program(unit=unit2)

    def test_status_bawaan_draf_mode_rutin(self):
        p = self._program()
        self.assertEqual(p.status, 'DRAF')
        self.assertEqual(p.mode_anggaran, 'RUTIN')
        self.assertEqual(p.revisi, 0)
        self.assertEqual(p.sumber_isian, {})
        self.assertFalse(p.terkunci)

    def test_terkunci_hanya_saat_ditetapkan(self):
        p = self._program(status='DITETAPKAN')
        self.assertTrue(p.terkunci)

    def test_induk_set_null_dan_related_name(self):
        induk = self._program(jenis='PRG_BID', nomor='PRG-BID-UJI-PRG-2027-01')
        anak = self._program(jenis='RK_UNIT', induk=induk)
        self.assertEqual(list(induk.turunan.all()), [anak])
        induk.delete()
        anak.refresh_from_db()
        self.assertIsNone(anak.induk)

    def test_regulasi_acuan_m2m(self):
        p = self._program()
        self.assertEqual(p.regulasi_acuan.count(), 0)

    def test_persetujuan_tidak_bisa_diubah_atau_dihapus(self):
        p = self._program()
        jejak = PersetujuanProker.objects.create(
            program=p, aksi='AJUKAN', oleh=self.user, jenjang_pelaku=4)
        self.assertEqual(list(p.jejak.all()), [jejak])
        jejak.catatan = 'diubah'
        with self.assertRaises(ValidationError):
            jejak.save()
        with self.assertRaises(ValidationError):
            jejak.delete()
        self.assertEqual(PersetujuanProker.objects.count(), 1)
        jejak.refresh_from_db()
        self.assertEqual(jejak.catatan, '')

    def test_nomor_dokumen_unik(self):
        NomorDokumenProker.objects.create(jenis='RK_UNIT', kode_unit='UJI', tahun=2027)
        with self.assertRaises(IntegrityError), transaction.atomic():
            NomorDokumenProker.objects.create(jenis='RK_UNIT', kode_unit='UJI', tahun=2027)
        self.assertEqual(NomorDokumenProker.objects.get().terakhir, 0)

    def test_jenis_per_jenjang_sesuai_p3(self):
        self.assertEqual(
            JENIS_PER_JENJANG, {1: 'PRG_RS', 2: 'PRG_BID', 3: 'PRG_INST', 4: 'RK_UNIT'})
