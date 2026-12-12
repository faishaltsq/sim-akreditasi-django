"""Task 2.1: model AsesmenPraBedah (DOC-BED-01) dan kolom surat pada JadwalOperasi (DOC-BED-02)."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from pasien import ibs_models
from pasien.ibs_models import AsesmenPraBedah, JadwalOperasi
from pasien.tests_ibs_models import IbsBase


def kode(pilihan):
    return tuple(k for k, _ in pilihan)


class AsesmenPraBedahModelTest(IbsBase):
    def setUp(self):
        super().setUp()
        self.klasifikasi('OPERASI_ELEKTIF')
        self.jadwal = self.jadwalkan()

    def test_satu_asesmen_per_jadwal(self):
        AsesmenPraBedah.objects.create(jadwal=self.jadwal)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AsesmenPraBedah.objects.create(jadwal=self.jadwal)
        self.assertEqual(AsesmenPraBedah.objects.filter(jadwal=self.jadwal).count(), 1)
        self.assertEqual(self.jadwal.asesmen_pra_bedah.jadwal_id, self.jadwal.pk)

    def test_rentang_gcs(self):
        asesmen = AsesmenPraBedah(jadwal=self.jadwal, gcs_e=5, gcs_v=6, gcs_m=7)
        with self.assertRaises(ValidationError) as ctx:
            asesmen.full_clean()
        self.assertEqual({'gcs_e', 'gcs_v', 'gcs_m'} & set(ctx.exception.message_dict),
                         {'gcs_e', 'gcs_v', 'gcs_m'})
        AsesmenPraBedah(jadwal=self.jadwal, gcs_e=4, gcs_v=5, gcs_m=6).full_clean()

    def test_pilihan_mallampati_asa_caprini_kesimpulan_persis_docx(self):
        self.assertEqual(kode(ibs_models.MALLAMPATI_CHOICES), ('I', 'II', 'III', 'IV'))
        self.assertEqual(kode(ibs_models.ASA_CHOICES), ('I', 'II', 'III', 'IV'))
        self.assertEqual(kode(ibs_models.CAPRINI_CHOICES), ('RENDAH', 'SEDANG', 'TINGGI'))
        self.assertEqual(kode(ibs_models.KESIMPULAN_PRABEDAH_CHOICES),
                         ('LAIK', 'LAIK_CATATAN', 'TUNDA'))
        self.assertEqual(kode(ibs_models.METS_CHOICES), ('LT4', 'GTE4'))
        self.assertEqual(kode(ibs_models.KATEGORI_OPERASI_CHOICES), ('MAYOR', 'SEDANG', 'MINOR'))
        self.assertEqual(kode(ibs_models.KOMORBID_CHOICES),
                         ('HIPERTENSI', 'DM', 'JANTUNG', 'ASMA_PPOK', 'GINJAL_HEPAR',
                          'KOAGULASI', 'LAINNYA'))
        self.assertEqual(kode(ibs_models.KOMPLIKASI_ANESTESI_CHOICES),
                         ('TIDAK', 'MUAL_MUNTAH', 'SULIT_JALAN_NAPAS', 'LAINNYA'))
        with self.assertRaises(ValidationError) as ctx:
            AsesmenPraBedah(jadwal=self.jadwal, asa='V', mallampati='V', caprini='X',
                            kesimpulan='X').full_clean()
        self.assertTrue({'asa', 'mallampati', 'caprini', 'kesimpulan'} <= set(ctx.exception.message_dict))

    def test_tanpa_field_puasa_sumber_tunggal_jadwal(self):
        nama = {f.name for f in AsesmenPraBedah._meta.get_fields()}
        self.assertFalse({n for n in nama if n.startswith('puasa')})
        self.assertIn('puasa_padat_jam', {f.name for f in JadwalOperasi._meta.get_fields()})

    def test_nomor_surat_unik_bila_terisi(self):
        visit_lain = self.pasien_lain('QA-POLI-BEDAH-3')
        self.klasifikasi('OPERASI_ELEKTIF', visit_lain)
        kedua = self.jadwalkan(kunjungan=visit_lain)
        self.assertEqual(self.jadwal.nomor_surat, '')
        self.assertEqual(kedua.nomor_surat, '')  # dua jadwal nomor kosong boleh
        JadwalOperasi.objects.filter(pk=self.jadwal.pk).update(nomor_surat='001/BEDAH/XII/2026')
        with self.assertRaises(IntegrityError), transaction.atomic():
            JadwalOperasi.objects.filter(pk=kedua.pk).update(nomor_surat='001/BEDAH/XII/2026')
        JadwalOperasi.objects.filter(pk=kedua.pk).update(nomor_surat='002/BEDAH/XII/2026')
        self.assertEqual(JadwalOperasi.objects.exclude(nomor_surat='').count(), 2)

    def test_kolom_surat_bawaan_kosong(self):
        self.assertEqual((self.jadwal.kategori_operasi, self.jadwal.asisten_operator,
                          self.jadwal.dokter_anestesi), ('', '', ''))
