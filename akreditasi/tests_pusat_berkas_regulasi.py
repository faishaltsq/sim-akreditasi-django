"""Task 3.1: model sumber regulasi, tautan regulasi eksternal, kelengkapan unit."""
from django.db import IntegrityError, transaction
from django.test import TestCase

from akreditasi.models import (
    EvidenceFile, TautanKelengkapanUnit, TautanRegulasiEksternal,
)


class ModelRegulasiTest(TestCase):
    def _berkas(self, nama='a.pdf', **kw):
        return EvidenceFile.objects.create(file_name=nama, **kw)

    def test_sumber_regulasi_bawaan_kosong_dan_pilihan_dua(self):
        berkas = self._berkas(kelompok='REGULASI')
        self.assertEqual(berkas.sumber_regulasi, '')
        pilihan = EvidenceFile._meta.get_field('sumber_regulasi').choices
        self.assertEqual(
            list(pilihan),
            [('', 'Belum dikelompokkan'), ('EKSTERNAL', 'Eksternal'), ('INTERNAL', 'Internal')],
        )

    def test_tautan_regulasi_dicabut_boleh_menunjuk_pengganti(self):
        baru = TautanRegulasiEksternal.objects.create(
            judul='UU Baru', nomor='UU 17/2023', status='BERLAKU', urutan=2)
        lama = TautanRegulasiEksternal.objects.create(
            judul='UU Lama', nomor='UU 36/2009', status='DICABUT', pengganti=baru, urutan=1)
        self.assertEqual(lama.pengganti, baru)
        self.assertEqual(list(baru.menggantikan.all()), [lama])
        self.assertEqual(
            list(TautanRegulasiEksternal.objects.values_list('pk', flat=True)),
            [lama.pk, baru.pk])
        baru.delete()
        lama.refresh_from_db()
        self.assertIsNone(lama.pengganti)

    def test_kelengkapan_unik_per_unit_kategori_berkas(self):
        berkas = self._berkas()
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='FORMULIR_RM', berkas=berkas)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TautanKelengkapanUnit.objects.create(
                unit_kode='POLI-BEDAH', kategori='FORMULIR_RM', berkas=berkas)
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='KREDENSIAL', berkas=berkas)
        self.assertEqual(berkas.kelengkapan_unit.count(), 2)
        self.assertEqual(
            [k for k, _ in TautanKelengkapanUnit._meta.get_field('kategori').choices],
            ['KREDENSIAL', 'FORMULIR_RM', 'LOGBOOK_INVENTARIS', 'MUTU_KESELAMATAN'])

    def test_migrasi_aditif_berkas_lama_tidak_berubah(self):
        lama = self._berkas(nama='lama.pdf', kelompok='SOP')
        lama.refresh_from_db()
        self.assertEqual(lama.sumber_regulasi, '')
        self.assertEqual(lama.kelompok, 'SOP')
        self.assertEqual(lama.status, 'VALID')
