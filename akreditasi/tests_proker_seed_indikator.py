"""Tes perintah seed_kamus_indikator_contoh (Master Kamus Indikator, Bangsal Penyakit Dalam)."""
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from akreditasi.models import UnitKerja
from akreditasi.proker_models import CapaianTahunanManual, TargetIndikator
from akreditasi.proker_services.indikator import capaian_tahun
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import make_unit

KUTIPAN = Path(settings.BASE_DIR) / 'docs' / 'sumber' / '2026-12-12-kutipan-proker-v5.md'
JUDUL = [
    ('Kelengkapan Asesmen Awal Keperawatan <= 24 Jam', 'IMU'),
    ('Kepatuhan Kebersihan Tangan (Hand Hygiene)', 'INM'),
    ('Ketepatan Identifikasi Pasien Sebelum Tindakan / Pemberian Obat', 'IMRS'),
    ('Kepatuhan Komunikasi Efektif SBAR Antar-Shift', 'IMU'),
    ('Ketepatan Pelaporan Insiden Keselamatan Pasien (<= 2x24 Jam)', 'IMU'),
]
DIMENSI = ['TEPAT_WAKTU', 'AMAN', 'AMAN', 'AMAN', 'TEPAT_WAKTU']


def _seed():
    call_command('seed_kamus_indikator_contoh', stdout=StringIO())


def _kutipan():
    return KUTIPAN.read_text(encoding='utf-8').split('\n')


class SeedKamusIndikatorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = UnitKerja.objects.filter(code='BANGSAL-INTERNA').first() or make_unit(
            'BANGSAL-INTERNA', 'Bangsal Penyakit Dalam', level=4)

    def _semua(self):
        return IndikatorMutu.objects.filter(unit=self.unit, kode_indikator__startswith='KAMUS-')

    def _ind(self, n):
        return IndikatorMutu.objects.get(kode_indikator=f'KAMUS-{self.unit.code}-{n:02d}')

    def test_seed_membuat_5_indikator_judul_dan_jenis_persis(self):
        _seed()
        self.assertEqual(self._semua().count(), 5)
        for n, (judul, jenis) in enumerate(JUDUL, 1):
            ind = self._ind(n)
            self.assertEqual(ind.nama_indikator, judul)
            self.assertEqual(ind.jenis, jenis)
            self.assertEqual(ind.dimensi_mutu, DIMENSI[n - 1])
            self.assertEqual(ind.tipe_pengukuran, 'persen')
            self.assertEqual(ind.faktor_pengali, 100)
            self.assertIn(ind.dimensi_mutu, dict(IndikatorMutu.DIMENSI_CHOICES))

    def test_seed_capaian_dan_target(self):
        _seed()
        ind1, ind2 = self._ind(1), self._ind(2)
        self.assertEqual(capaian_tahun(ind1, 2026), (Decimal('79.00'), 'MANUAL'))
        self.assertEqual(capaian_tahun(ind2, 2026), (Decimal('86.50'), 'MANUAL'))
        tw = {t.triwulan: t.nilai for t in TargetIndikator.objects.filter(indikator=ind1, tahun=2027)}
        self.assertEqual(tw, {0: Decimal('100'), 1: Decimal('88'), 2: Decimal('94'),
                              3: Decimal('98'), 4: Decimal('100')})
        self.assertEqual(
            TargetIndikator.objects.get(indikator=ind2, tahun=2027, triwulan=0).nilai, Decimal('100'))
        self.assertEqual(TargetIndikator.objects.filter(indikator=ind2).count(), 1)
        self.assertEqual(ind1.target_nilai, Decimal('100'))
        self.assertEqual(self._ind(4).target_nilai, Decimal('95'))
        self.assertEqual(
            CapaianTahunanManual.objects.get(indikator=ind1, tahun=2026).sumber,
            'Data contoh Master Kamus Indikator')

    def test_seed_tidak_membuat_catatan_bulanan(self):
        _seed()
        self.assertEqual(CatatanIndikator.objects.filter(indikator__in=self._semua()).count(), 0)

    def test_rumus_sumber_berbentuk_persen(self):
        baris = _kutipan()
        rumus = [b for b in baris[294:376] if b.startswith('Formula / Rumus Perhitungan:')]
        self.assertEqual(len(rumus), 5)
        for r in rumus:
            self.assertTrue(r.endswith(') x 100%'), r)
            self.assertIn(' / ', r)

    def test_numerator_denominator_persis_dari_kutipan(self):
        baris = _kutipan()
        _seed()
        ind = self._ind(1)
        self.assertEqual(ind.numerator, baris[300].split('Numerator (Pembilang): ', 1)[1].strip())
        self.assertEqual(ind.denominator, baris[301].split('Denominator (Penyebut): ', 1)[1].strip())

    def test_seed_idempoten(self):
        _seed()
        _seed()
        self.assertEqual(self._semua().count(), 5)
        self.assertEqual(CapaianTahunanManual.objects.filter(indikator__in=self._semua()).count(), 5)
        self.assertEqual(TargetIndikator.objects.filter(indikator__in=self._semua()).count(), 9)

    def test_tidak_menimpa_profil_terisi(self):
        ind = IndikatorMutu.objects.create(
            nama_indikator=JUDUL[0][0], kode_indikator='KAMUS-BANGSAL-INTERNA-01', unit=self.unit,
            jenis='IMU', dimensi_mutu='AMAN', numerator='N sendiri', denominator='D sendiri',
            target_nilai=Decimal('90'), definisi_operasional='Definisi sendiri', pj='')
        stempel = IndikatorMutu.objects.get(pk=ind.pk).definisi_diubah_at
        _seed()
        ind.refresh_from_db()
        self.assertEqual(ind.definisi_operasional, 'Definisi sendiri')
        self.assertEqual(ind.numerator, 'N sendiri')
        self.assertEqual(ind.target_nilai, Decimal('90'))
        self.assertTrue(ind.tujuan)  # kosong -> terisi
        self.assertTrue(ind.pj)
        self.assertEqual(ind.definisi_diubah_at, stempel)
        self.assertEqual(self._semua().count(), 5)

    def test_memakai_ulang_indikator_berdasarkan_unit_dan_nama(self):
        ada = IndikatorMutu.objects.create(
            nama_indikator=JUDUL[1][0], kode_indikator='KODE-LAIN-99', unit=self.unit,
            jenis='INM', dimensi_mutu='AMAN', numerator='n', denominator='d',
            target_nilai=Decimal('100'))
        _seed()
        self.assertEqual(
            IndikatorMutu.objects.filter(unit=self.unit, nama_indikator=JUDUL[1][0]).count(), 1)
        self.assertFalse(IndikatorMutu.objects.filter(kode_indikator__endswith='-02').exists())
        self.assertEqual(capaian_tahun(ada, 2026), (Decimal('86.50'), 'MANUAL'))
        self.assertEqual(self._semua().count(), 4)

    def test_unit_tidak_ada_tidak_galat(self):
        UnitKerja.objects.filter(code='BANGSAL-INTERNA').delete()
        out = StringIO()
        call_command('seed_kamus_indikator_contoh', stdout=out)
        self.assertIn('BANGSAL-INTERNA', out.getvalue())
        self.assertEqual(IndikatorMutu.objects.filter(kode_indikator__startswith='KAMUS-').count(), 0)
