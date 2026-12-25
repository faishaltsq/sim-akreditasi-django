"""Tes profil 20 elemen IndikatorMutu, TargetIndikator, CapaianTahunanManual, ProgramIndikator."""
from django.db import IntegrityError, transaction
from django.test import TestCase

from akreditasi.proker_models import (
    CapaianTahunanManual, ProgramIndikator, ProgramKerja, TargetIndikator,
)
from akreditasi.risiko_models import ELEMEN_PROFIL, IndikatorMutu
from akreditasi.tests_utils import make_unit, make_user


class ProfilIndikatorTests(TestCase):
    def setUp(self):
        self.unit = make_unit('UJI-IND', 'Unit Uji Indikator')

    def _ind(self, kode='UJI-IND-1', **kw):
        data = dict(
            nama_indikator='Kepatuhan Cuci Tangan', kode_indikator=kode,
            unit=self.unit, jenis='IMU', dimensi_mutu='AMAN',
            numerator='Jumlah patuh', denominator='Jumlah peluang',
            target_nilai=85, satuan='%',
        )
        data.update(kw)
        return IndikatorMutu.objects.create(**data)

    def test_profil_tepat_20_elemen_urutan_label_p10(self):
        profil = self._ind().profil_20_elemen()
        self.assertEqual(len(profil), 20)
        self.assertEqual(len(ELEMEN_PROFIL), 20)
        self.assertEqual([p[0] for p in profil], ELEMEN_PROFIL)
        self.assertEqual(ELEMEN_PROFIL[0], 'Judul Indikator')
        self.assertEqual(ELEMEN_PROFIL[9], 'Target pencapaian (termasuk target bertahap)')
        self.assertEqual(ELEMEN_PROFIL[19], 'Penanggung jawab')

    def test_numerator_denominator_dan_satuan_target_terpisah(self):
        profil = self._ind().profil_20_elemen()
        self.assertEqual(profil[7], ('Numerator (Pembilang)', 'Jumlah patuh'))
        self.assertEqual(profil[8], ('Denominator (Penyebut)', 'Jumlah peluang'))
        self.assertEqual(profil[6], ('Satuan pengukuran', '%'))
        self.assertIn('85', profil[9][1])
        self.assertEqual(len({profil[6][1] + '|' + profil[7][1], profil[8][1], profil[9][1]}), 3)

    def test_elemen_11_terisi_bila_salah_satu_terisi(self):
        ind = self._ind()
        self.assertEqual(ind.kelengkapan_profil(), (8, 20))
        ind.kriteria_inklusi = 'Semua pasien rawat inap'
        self.assertEqual(ind.kelengkapan_profil(), (9, 20))
        ind.kriteria_inklusi = ''
        ind.kriteria_eksklusi = 'Pasien pulang paksa'
        self.assertEqual(ind.kelengkapan_profil(), (9, 20))
        ind.kriteria_inklusi = 'Semua pasien rawat inap'
        self.assertEqual(ind.kelengkapan_profil(), (9, 20))
        ind.kriteria_inklusi = '  '
        ind.kriteria_eksklusi = ''
        self.assertEqual(ind.kelengkapan_profil(), (8, 20))
        self.assertEqual(len(ind.profil_20_elemen()), 20)

    def test_kelengkapan_profil_dari_20_elemen(self):
        ind = self._ind()
        self.assertEqual(ind.kelengkapan_profil(), (8, 20))
        ind.dasar_pemikiran = 'a'
        ind.tujuan = 'b'
        ind.definisi_operasional = 'c'
        ind.kriteria_inklusi = 'd'
        ind.metode_pengumpulan = 'e'
        ind.sumber_data = 'f'
        ind.instrumen = 'g'
        ind.populasi_sampel = 'h'
        ind.periode_pengumpulan = 'i'
        ind.periode_analisis = 'j'
        ind.penyajian_data = 'k'
        ind.pj = 'l'
        self.assertEqual(ind.kelengkapan_profil(), (20, 20))

    def test_rujukan_regulasi_tidak_dihitung(self):
        ind = self._ind()
        sebelum = ind.kelengkapan_profil()
        ind.rujukan_regulasi = 'PMK 30/2022'
        self.assertEqual(ind.kelengkapan_profil(), sebelum)
        self.assertEqual(len(ind.profil_20_elemen()), 20)
        self.assertEqual(ind.rujukan_regulasi_teks(), 'PMK 30/2022')

    def test_label_jenis_imp(self):
        label = lambda ind: ind.profil_20_elemen()[5][1]
        self.assertEqual(label(self._ind('J1', jenis='IMU')), 'IMP-Unit')
        legacy = self._ind('J2', jenis='IMP_RS')
        self.assertEqual(label(legacy), 'IMP-RS')
        self.assertEqual(label(self._ind('J3', jenis='NASIONAL')), 'INM')
        self.assertEqual(label(self._ind('J4', jenis='IMP_UNIT')), 'IMP-Unit')
        legacy.refresh_from_db()
        self.assertEqual(legacy.jenis, 'IMP_RS')

    def test_target_bertahap_tampil_pada_elemen_10(self):
        ind = self._ind()
        TargetIndikator.objects.create(indikator=ind, tahun=2027, triwulan=1, nilai=80)
        TargetIndikator.objects.create(indikator=ind, tahun=2027, triwulan=2, nilai=85)
        TargetIndikator.objects.create(indikator=ind, tahun=2026, triwulan=1, nilai=70)
        nilai = ind.profil_20_elemen(tahun=2027)[9][1]
        self.assertIn('85', nilai)
        self.assertIn('TW I: ', nilai)
        self.assertIn('TW II: ', nilai)
        self.assertIn('80', nilai)
        self.assertNotIn('70', nilai)

    def test_target_unik_per_triwulan(self):
        ind = self._ind()
        TargetIndikator.objects.create(indikator=ind, tahun=2027, triwulan=1, nilai=80)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TargetIndikator.objects.create(indikator=ind, tahun=2027, triwulan=1, nilai=90)
        TargetIndikator.objects.create(indikator=ind, tahun=2027, triwulan=0, nilai=90)
        self.assertEqual(ind.target_tahunan.count(), 2)

    def test_program_indikator_unik(self):
        ind = self._ind()
        program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=2027, nomor='RK-UJI-IND-2027-01')
        pi = ProgramIndikator.objects.create(program=program, indikator=ind)
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertEqual(program.indikator.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProgramIndikator.objects.create(program=program, indikator=ind)

    def test_capaian_manual_unik_per_tahun(self):
        ind = self._ind()
        user = make_user('uji_ind_cm', 'ADMIN')
        CapaianTahunanManual.objects.create(
            indikator=ind, tahun=2026, nilai=77.5, sumber='Rekap manual', dicatat_oleh=user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CapaianTahunanManual.objects.create(
                indikator=ind, tahun=2026, nilai=80, sumber='Lain')
        self.assertEqual(ind.capaian_manual.count(), 1)
