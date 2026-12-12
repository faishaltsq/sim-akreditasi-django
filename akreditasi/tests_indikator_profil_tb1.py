from decimal import Decimal

from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase

from .risiko_models import IndikatorMutu

FIELD_PROFIL = [
    'dasar_pemikiran', 'tujuan', 'definisi_operasional', 'kriteria_inklusi',
    'kriteria_eksklusi', 'metode_pengumpulan', 'sumber_data', 'instrumen',
    'populasi_sampel', 'periode_pengumpulan', 'periode_analisis',
    'penyajian_data', 'rujukan_regulasi',
]


def buat_indikator(kode='TB1-001'):
    return IndikatorMutu.objects.create(
        nama_indikator='Kepatuhan cuci tangan', kode_indikator=kode,
        jenis='IMU', dimensi_mutu='AMAN', numerator='Jumlah patuh',
        denominator='Jumlah peluang', target_nilai=Decimal('85.00'),
    )


class IndikatorProfilTB1Tests(TestCase):
    def test_field_profil_ada_dan_bawaan_kosong(self):
        ind = buat_indikator()
        for nama in FIELD_PROFIL:
            with self.subTest(field=nama):
                self.assertEqual(getattr(ind, nama), '')
        self.assertIsNone(ind.definisi_diubah_at)

    def test_insert_tidak_mengisi_definisi_diubah_at(self):
        ind = buat_indikator()
        ind.refresh_from_db()
        self.assertIsNone(ind.definisi_diubah_at)

    def test_definisi_diubah_at_terisi_saat_definisi_berubah(self):
        perubahan = {
            'numerator': 'Numerator baru',
            'definisi_operasional': 'Definisi baru',
            'denominator': 'Denominator baru',
            'tipe_pengukuran': 'rate_absolut',
            'faktor_pengali': 1000,
        }
        for i, (nama, nilai) in enumerate(perubahan.items()):
            with self.subTest(field=nama):
                ind = buat_indikator(f'TB1-D{i}')
                setattr(ind, nama, nilai)
                ind.save()
                self.assertIsNotNone(ind.definisi_diubah_at)
                ind.refresh_from_db()
                self.assertIsNotNone(ind.definisi_diubah_at)

    def test_nama_berubah_tidak_mengisi_definisi_diubah_at(self):
        ind = buat_indikator()
        ind.nama_indikator = 'Nama baru'
        ind.save()
        ind.refresh_from_db()
        self.assertIsNone(ind.definisi_diubah_at)

    def test_target_berubah_tidak_mengisi_definisi_diubah_at(self):
        ind = buat_indikator()
        ind.target_nilai = Decimal('90.00')
        ind.save()
        ind.refresh_from_db()
        self.assertIsNone(ind.definisi_diubah_at)
        ind.save()
        ind.refresh_from_db()
        self.assertIsNone(ind.definisi_diubah_at)

    def test_update_fields_definisi_ikut_menyimpan_definisi_diubah_at(self):
        ind = buat_indikator()
        ind.numerator = 'Numerator baru'
        ind.save(update_fields=['numerator'])
        ind.refresh_from_db()
        self.assertIsNotNone(ind.definisi_diubah_at)

    def test_update_fields_tanpa_field_definisi_tidak_query_dan_tidak_mengisi(self):
        ind = buat_indikator()
        ind.numerator = 'Numerator baru'  # tidak ada di update_fields
        ind.ep_skor = Decimal('0.5000')
        with self.assertNumQueries(1):
            ind.save(update_fields=['ep_skor'])
        ind.refresh_from_db()
        self.assertIsNone(ind.definisi_diubah_at)


class IndikatorProfilTB1MigrasiTests(TransactionTestCase):
    def test_migrasi_dapat_dibalik(self):
        if not connection.features.can_rollback_ddl:
            self.skipTest('Backend uji tidak mendukung rollback DDL.')
        call_command('migrate', 'akreditasi', '0067', verbosity=0)
        call_command('migrate', 'akreditasi', verbosity=0)
