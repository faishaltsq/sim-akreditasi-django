from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from akreditasi.models import UnitKerja
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu


class SeedIndikatorBedahTest(TestCase):
    def setUp(self):
        self.unit, _ = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3})

    def _seed(self):
        call_command('seed_indikator_unit_bedah', verbosity=0, stdout=StringIO())

    def _bedah(self):
        return IndikatorMutu.objects.filter(kode_indikator__startswith='IMU-POLBED-')

    def test_delapan_indikator_dengan_target_dan_arah_spec(self):
        self._seed()
        baris = {i.kode_indikator: (i.target_nilai, i.arah_target, i.jenis, i.unit_id)
                 for i in self._bedah()}
        self.assertEqual(len(baris), 8)
        harapan = {'01': (80, 'MIN'), '02': (60, 'MAX'), '03': (100, 'MIN'), '04': (100, 'MIN'),
                   '05': (80, 'MIN'), '06': (85, 'MIN'), '07': (0, 'MAX'), '08': (80, 'MIN')}
        for nomor, (target, arah) in harapan.items():
            t, a, jenis, unit_id = baris[f'IMU-POLBED-{nomor}']
            self.assertEqual((t, a, jenis, unit_id),
                             (Decimal(target), arah, 'IMU', self.unit.pk))

    def test_waktu_tunggu_rate_absolut_faktor_satu(self):
        self._seed()
        ind = IndikatorMutu.objects.get(kode_indikator='IMU-POLBED-02')
        self.assertEqual(ind.tipe_pengukuran, 'rate_absolut')
        self.assertEqual(ind.faktor_pengali, 1)
        self.assertEqual(ind.satuan, 'menit')
        self.assertEqual(
            ind.numerator, 'Σ menit registrasi selesai sampai CPPT pertama SIGNED')
        self.assertEqual(
            ind.denominator, 'Kunjungan POLI-BEDAH selesai dengan waktu tunggu terukur')
        self.assertEqual(ind.populasi_sampel,
                         'Kunjungan POLI-BEDAH selesai dengan waktu tunggu terukur')

    def test_definisi_dan_sumber_disalin_dari_docx(self):
        self._seed()
        ind = IndikatorMutu.objects.get(kode_indikator='IMU-POLBED-03')
        self.assertEqual(
            ind.definisi_operasional,
            'Persentase pelaksanaan identifikasi pasien (minimal 2 identitas) '
            'sebelum pemberian obat, tindakan/prosedur, atau pemeriksaan.')
        self.assertEqual(ind.sumber_data, 'Bulanan / Observasi & ceklis mutu')
        self.assertEqual(ind.nama_indikator, 'Kepatuhan Identifikasi Pasien')
        self.assertEqual(ind.pj, 'Kepala Unit Poli Spesialis Bedah')
        self.assertTrue(ind.aktif)

    def test_dimensi_mutu_sesuai_ruling_s17(self):
        self._seed()
        harapan = {'01': 'TEPAT_WAKTU', '02': 'TEPAT_WAKTU', '03': 'AMAN',
                   '04': 'BERPUSAT_PASIEN', '05': 'EFEKTIF', '06': 'AMAN',
                   '07': 'AMAN', '08': 'BERPUSAT_PASIEN'}
        nilai_valid = {kode for kode, _ in IndikatorMutu.DIMENSI_CHOICES}
        for nomor, dimensi in harapan.items():
            ind = IndikatorMutu.objects.get(kode_indikator=f'IMU-POLBED-{nomor}')
            self.assertEqual(ind.dimensi_mutu, dimensi)
            self.assertIn(dimensi, nilai_valid)

    def test_profil_04_mencatat_batasan_urutan_waktu_consent(self):
        self._seed()
        ind = IndikatorMutu.objects.get(kode_indikator='IMU-POLBED-04')
        self.assertIn('tidak dapat dibuktikan', ind.metode_pengumpulan)
        self.assertEqual(
            ind.metode_pengumpulan,
            'Consent dan tindakan dicatat pada pengiriman yang sama, sehingga urutan '
            'waktunya (consent sebelum tindakan) tidak dapat dibuktikan lebih jauh.')

    def test_seed_tidak_menimpa_ubahan_definisi_pengguna(self):
        self._seed()
        ind = IndikatorMutu.objects.get(kode_indikator='IMU-POLBED-05')
        ind.definisi_operasional = 'Definisi versi pengguna'
        ind.save()
        self._seed()
        ind.refresh_from_db()
        self.assertEqual(ind.definisi_operasional, 'Definisi versi pengguna')
        self.assertEqual(self._bedah().count(), 8)

    def test_idempoten_dan_target_manual_tidak_ditimpa(self):
        self._seed()
        self._seed()
        self.assertEqual(self._bedah().count(), 8)
        ind = IndikatorMutu.objects.get(kode_indikator='IMU-POLBED-02')
        ind.target_nilai = Decimal('45')
        ind.save()
        self._seed()
        ind.refresh_from_db()
        self.assertEqual(ind.target_nilai, Decimal('45'))
        self.assertEqual(self._bedah().count(), 8)

    def test_catatan_indikator_tidak_terhapus_saat_seed_ulang(self):
        self._seed()
        ind = IndikatorMutu.objects.get(kode_indikator='IMU-POLBED-02')
        CatatanIndikator.objects.create(
            indikator=ind, bulan=1, tahun=2026,
            nilai_numerator=Decimal('450'), nilai_denominator=Decimal('10'))
        self._seed()
        catatan = CatatanIndikator.objects.filter(indikator=ind)
        self.assertEqual(catatan.count(), 1)
        self.assertEqual(catatan.get().nilai_numerator, Decimal('450'))
        self.assertEqual(catatan.get().nilai_denominator, Decimal('10'))
        self.assertEqual(self._bedah().count(), 8)

    def test_unit_tidak_ada_menghentikan_perintah(self):
        self.unit.delete()
        with self.assertRaisesMessage(CommandError, 'Unit kerja POLI-BEDAH belum ada.'):
            self._seed()
        self.assertEqual(self._bedah().count(), 0)

    def test_tidak_menyentuh_indikator_jantung(self):
        jantung = IndikatorMutu.objects.create(
            kode_indikator='IMU-POLJAN-01', nama_indikator='Jantung uji',
            jenis='IMU', dimensi_mutu='TEPAT_WAKTU', numerator='a', denominator='b',
            target_nilai=Decimal('60'), satuan='%', pj='Kepala Unit Poli Jantung')
        sebelum = IndikatorMutu.objects.filter(kode_indikator__startswith='IMU-POLJAN-').count()
        self._seed()
        sesudah = IndikatorMutu.objects.filter(kode_indikator__startswith='IMU-POLJAN-').count()
        self.assertEqual(sebelum, 1)
        self.assertEqual(sesudah, 1)
        jantung.refresh_from_db()
        self.assertEqual(jantung.target_nilai, Decimal('60'))
        self.assertEqual(jantung.pj, 'Kepala Unit Poli Jantung')
