"""Tes model data unit, masalah, bukti Program Kerja Unit dan layanan unggah bukti."""
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import (
    SUMBER_DATA_CHOICES, BuktiProker, DataUnitTahunan, MasalahUnit, ProgramKerja,
)
from akreditasi.proker_services import bukti
from akreditasi.tests_utils import make_unit, make_user

HASIL_UNGGAH = {'success': True, 'path': 'x', 'url': 'u', 'is_cloud': True}
PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'


def berkas(nama='Notulen Rapat.pdf', isi=PDF, tipe='application/pdf'):
    return SimpleUploadedFile(nama, isi, content_type=tipe)


class BuktiProkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None)
        cls.unit = make_unit('B21-A', 'Unit A', jenjang_proker=4)
        cls.lain = make_unit('B21-B', 'Unit B', jenjang_proker=4)
        cls.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=cls.unit, tahun=2027, nomor='B21/001')
        cls.masalah = MasalahUnit.objects.create(program=cls.program, judul='Masalah')
        cls.data_unit = DataUnitTahunan.objects.create(unit=cls.unit, tahun=2026)
        cls.kepala_a = make_user('b21_kepala_a', 'KEPALA_UNIT', unit=cls.unit)
        cls.kepala_b = make_user('b21_kepala_b', 'KEPALA_UNIT', unit=cls.lain)

    def test_check_constraint_satu_pemilik(self):
        kasus = [
            {},
            {'program': self.program, 'masalah': self.masalah},
            {'program': self.program, 'data_unit': self.data_unit},
        ]
        for isi in kasus:
            with self.subTest(isi=list(isi)), self.assertRaises(IntegrityError):
                with transaction.atomic():
                    BuktiProker.objects.create(jenis='LAINNYA', nama='x', **isi)
        BuktiProker.objects.create(jenis='LAINNYA', nama='x', program=self.program)

    def test_unik_unit_tahun(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DataUnitTahunan.objects.create(unit=self.unit, tahun=2026)

    def test_usg_di_luar_1_5_ditolak(self):
        for nilai in (0, 6):
            for field in ('u', 's', 'g', 'dampak', 'probabilitas'):
                m = MasalahUnit(program=self.program, judul='M', **{field: nilai})
                with self.subTest(field=field, nilai=nilai), self.assertRaises(ValidationError):
                    m.full_clean()
        MasalahUnit(program=self.program, judul='M', u=5, s=1, g=3).full_clean()

    def test_sumber_data_memiliki_11_pilihan_teks_persis(self):
        self.assertEqual(SUMBER_DATA_CHOICES, [
            ('1', 'Capaian indikator mutu tahun berjalan'),
            ('2', 'Proses operasional/kepatuhan prosedur'),
            ('3', 'Output operasional (kesembuhan, pulang, rujuk, meninggal, HAIs)'),
            ('4', 'Kapasitas & utilisasi TT (TT, BOR, AvLOS, TOI, BTO)'),
            ('5', 'Hasil temuan audit'),
            ('6', 'Kebijakan pimpinan'),
            ('7', 'Isu nasional dan global'),
            ('8', 'Laporan insiden tahunan (IKP: KPCS/KNC/KTC/KTD/Sentinel & K3)'),
            ('9', 'Hasil survei kepuasan pelanggan'),
            ('10', 'Hasil Rapat Tinjauan Manajemen (RTM)'),
            ('11', 'Hasil studi banding'),
        ])

    def test_unggah_menolak_ekstensi_berbahaya(self):
        with mock.patch.object(bukti, 'upload_to_supabase_storage') as simpan:
            with self.assertRaises(bukti.BuktiDitolak):
                bukti.unggah_bukti(
                    berkas('virus.exe', b'MZ\x90\x00', 'application/octet-stream'),
                    'LAINNYA', self.program, self.kepala_a)
        simpan.assert_not_called()
        self.assertFalse(BuktiProker.objects.exists())

    def test_nama_berkas_jadi_nama_bukti(self):
        with mock.patch.object(
                bukti, 'upload_to_supabase_storage', return_value=HASIL_UNGGAH) as simpan:
            b = bukti.unggah_bukti(berkas(), 'NOTULEN', self.program, self.kepala_a)
        self.assertEqual(b.nama, 'Notulen Rapat.pdf')
        self.assertEqual((b.path, b.file_url), ('x', 'u'))
        self.assertEqual(b.content_type, 'application/pdf')
        self.assertEqual(b.ukuran, len(PDF))
        self.assertEqual(b.program, self.program)
        self.assertEqual(b.diunggah_oleh, self.kepala_a)
        self.assertEqual(simpan.call_args.kwargs['folder'], 'proker-bukti')
        log = AuditLog.objects.filter(aksi='UPLOAD', model_name='BuktiProker').get()
        self.assertEqual(log.user, self.kepala_a)

    def test_dua_unggahan_nama_sama_path_berbeda(self):
        with mock.patch.object(
                bukti, 'upload_to_supabase_storage', return_value=HASIL_UNGGAH) as simpan:
            bukti.unggah_bukti(berkas(), 'NOTULEN', self.program, self.kepala_a)
            bukti.unggah_bukti(berkas(), 'NOTULEN', self.program, self.kepala_a)
        nama1, nama2 = (c.args[1] for c in simpan.call_args_list)
        self.assertNotEqual(nama1, nama2)
        self.assertTrue(nama1.endswith('_Notulen_Rapat.pdf') or nama1.endswith('Notulen_Rapat.pdf'))

    def test_pemilik_masalah_dan_data_unit(self):
        with mock.patch.object(bukti, 'upload_to_supabase_storage', return_value=HASIL_UNGGAH):
            b1 = bukti.unggah_bukti(berkas(), 'LAINNYA', self.masalah, self.kepala_a)
            b2 = bukti.unggah_bukti(berkas(), 'LAINNYA', self.data_unit, self.kepala_a)
        self.assertEqual(bukti.unit_pemilik(b1), self.unit)
        self.assertEqual(bukti.unit_pemilik(b2), self.unit)

    def test_data_sumber_wajib_sumber_data(self):
        with mock.patch.object(
                bukti, 'upload_to_supabase_storage', return_value=HASIL_UNGGAH) as simpan:
            for salah in ('', '12', 'x'):
                with self.subTest(salah=salah), self.assertRaises(bukti.BuktiDitolak):
                    bukti.unggah_bukti(
                        berkas(), 'DATA_SUMBER', self.data_unit, self.kepala_a, sumber_data=salah)
            simpan.assert_not_called()
            b = bukti.unggah_bukti(
                berkas(), 'DATA_SUMBER', self.data_unit, self.kepala_a, sumber_data='4')
        self.assertEqual(b.sumber_data, '4')

    def test_gagal_simpan_menjadi_bukti_ditolak(self):
        with mock.patch.object(
                bukti, 'upload_to_supabase_storage',
                return_value={'success': False, 'error': 'penuh'}):
            with self.assertRaises(bukti.BuktiDitolak):
                bukti.unggah_bukti(berkas(), 'LAINNYA', self.program, self.kepala_a)
        self.assertFalse(BuktiProker.objects.exists())

    def test_bisa_akses_bukti_unit_lain_false(self):
        with mock.patch.object(bukti, 'upload_to_supabase_storage', return_value=HASIL_UNGGAH):
            b = bukti.unggah_bukti(berkas(), 'LAINNYA', self.program, self.kepala_a)
        self.assertTrue(bukti.bisa_akses_bukti(self.kepala_a, b))
        self.assertFalse(bukti.bisa_akses_bukti(self.kepala_b, b))
