"""Tes hasil, finalisasi, dan buka kembali audit kepatuhan clinical pathway.

Memakai pabrik data dari ``akreditasi.tests_cp_audit_helpers``.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from akreditasi.cp_audit_models import AuditJawaban
from akreditasi.cp_audit_services import (
    AuditTidakLengkap, buka_kembali, butir_sampel, finalkan, hasil_audit,
    simpan_jawaban,
)
from akreditasi.models import AuditLog
from akreditasi.tests_cp_audit_helpers import (
    buat_jalur, buat_sampel, buat_sub_kriteria, buat_user, jawab, jawab_peta,
)


class HasilDanFinalisasiAuditCPTests(TestCase):
    """Alur hasil, finalisasi, dan buka kembali satu sampel audit CP."""

    def setUp(self):
        self.manajer = buat_user('manajer-cp', role='ADMIN_RS')
        self.auditor = buat_user('auditor-cp', role='ASESOR')
        self.jalur = buat_jalur()
        self.sub = buat_sub_kriteria()

    def _sampel(self, **extra):
        return buat_sampel(self.jalur, self.auditor, **extra)

    def _sampel_lengkap(self, **extra):
        sampel = self._sampel(**extra)
        jawab(sampel, self.auditor)
        return sampel

    def test_final_menolak_sub_kriteria_belum_terjawab(self):
        sampel = self._sampel()
        jawab(sampel, self.auditor, hanya=['K1.1', 'K2.1'])

        with self.assertRaises(AuditTidakLengkap) as tertangkap:
            finalkan(sampel, self.manajer)

        masalah = tertangkap.exception.masalah
        self.assertEqual(len(masalah), 2, masalah)
        self.assertIn('Butir K3.1 belum dijawab.', masalah)
        self.assertIn('Butir K4.1 belum dijawab.', masalah)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertIsNone(sampel.finalisasi_pada)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_final_menolak_tidak_tanpa_kategori(self):
        sampel = self._sampel()
        jawab(sampel, self.auditor, nilai='TIDAK', kategori='')

        with self.assertRaises(AuditTidakLengkap) as tertangkap:
            finalkan(sampel, self.manajer)

        masalah = tertangkap.exception.masalah
        self.assertEqual(len(masalah), 4, masalah)
        for kode in ('K1.1', 'K2.1', 'K3.1', 'K4.1'):
            self.assertIn(
                'Butir %s bernilai Tidak wajib berkategori variansi.' % kode,
                masalah)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_final_menolak_tanggal_keluar_sebelum_masuk(self):
        sampel = self._sampel(masuk=date(2026, 3, 4), keluar=date(2026, 3, 1))
        jawab(sampel, self.auditor)

        with self.assertRaises(AuditTidakLengkap) as tertangkap:
            finalkan(sampel, self.manajer)

        masalah = tertangkap.exception.masalah
        self.assertIn('Tanggal keluar lebih awal dari tanggal masuk.', masalah)
        self.assertNotIn('Tanggal keluar belum diisi.', masalah)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_final_menolak_tanpa_tanggal_keluar(self):
        sampel = self._sampel(keluar=None)
        jawab(sampel, self.auditor)

        with self.assertRaises(AuditTidakLengkap) as tertangkap:
            finalkan(sampel, self.manajer)

        masalah = tertangkap.exception.masalah
        self.assertIn('Tanggal keluar belum diisi.', masalah)
        self.assertNotIn('Tanggal keluar lebih awal dari tanggal masuk.', masalah)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_final_menolak_tarif_acuan_kosong_atau_nol_tanpa_zerodivision(self):
        for indeks, tarif in enumerate((None, Decimal('0')), start=1):
            with self.subTest(tarif=tarif):
                sampel = self._sampel(kode='CPA-TARIF-%d' % indeks, tarif=tarif)
                jawab(sampel, self.auditor)

                hasil = hasil_audit(sampel)
                self.assertIsNone(hasil['biaya_persen'])

                with self.assertRaises(AuditTidakLengkap) as tertangkap:
                    finalkan(sampel, self.manajer)
                self.assertIn(
                    'Biaya riil dan tarif acuan wajib diisi; tarif acuan harus '
                    'lebih dari 0.', tertangkap.exception.masalah)
                sampel.refresh_from_db()
                self.assertEqual(sampel.status, 'DRAFT')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_final_menolak_target_los_jalur_kosong(self):
        jalur = buat_jalur(kode='CP-TANPA-LOS', target_los=None)
        sampel = buat_sampel(jalur, self.auditor, kode='CPA-TANPA-LOS')
        jawab(sampel, self.auditor)

        hasil = hasil_audit(sampel)
        self.assertEqual(hasil['los'], 3)
        self.assertIsNone(hasil['arah_los'])
        self.assertEqual(hasil['sesuai'], 4)
        self.assertEqual(hasil['berlaku'], 4)
        self.assertEqual(len(butir_sampel(sampel)), 4)

        with self.assertRaises(AuditTidakLengkap) as tertangkap:
            finalkan(sampel, self.manajer)
        self.assertIn('Target LOS jalur klinis belum diisi.',
                      tertangkap.exception.masalah)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')

    def test_final_menolak_los_melebihi_target_tanpa_kategori(self):
        jalur = buat_jalur(kode='CP-LOS-2', target_los=2)
        sampel = buat_sampel(jalur, self.auditor, kode='CPA-LOS-2')
        jawab(sampel, self.auditor)

        with self.assertRaises(AuditTidakLengkap) as tertangkap:
            finalkan(sampel, self.manajer)

        masalah = tertangkap.exception.masalah
        self.assertEqual(len(masalah), 1, masalah)
        self.assertIn('LOS melebihi target wajib berkategori variansi.', masalah)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_final_sukses_mengunci_dan_menulis_auditlog(self):
        sampel = self._sampel_lengkap()

        hasil = finalkan(sampel, self.manajer)
        self.assertEqual(hasil.pk, sampel.pk)

        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'FINAL')
        self.assertIsNotNone(sampel.finalisasi_pada)
        self.assertEqual(AuditLog.objects.count(), 1)
        log = AuditLog.objects.get()
        self.assertEqual(log.aksi, 'UPDATE')
        self.assertEqual(log.model_name, 'AuditKepatuhanCP')
        self.assertEqual(log.object_repr, 'CPA-UJI-1')
        self.assertEqual(log.user_id, self.manajer.id)
        self.assertIn('Finalisasi', log.detail)

    def test_hasil_audit_na_dan_variasi_pasien_keluar_dari_penyebut(self):
        sampel = self._sampel()
        jawab_peta(sampel, self.auditor, {
            'K1.1': ('SESUAI', ''),
            'K2.1': ('NA', ''),
            'K3.1': ('TIDAK', 'PASIEN'),
            'K4.1': ('SESUAI', ''),
        })

        hasil = hasil_audit(sampel)
        self.assertEqual(hasil['sesuai'], 3)
        self.assertEqual(hasil['berlaku'], 3)
        self.assertEqual(hasil['persen_kepatuhan'], Decimal('100'))
        self.assertEqual(len(butir_sampel(sampel)), 5)

        jalur_semua = buat_jalur(kode='CP-SEMUA-NA', target_los=2)
        sampel_semua = buat_sampel(
            jalur_semua, self.auditor, kode='CPA-SEMUA-NA',
            kategori_variansi_los='PASIEN')
        jawab(sampel_semua, self.auditor, nilai='NA')

        hasil_semua = hasil_audit(sampel_semua)
        self.assertEqual(hasil_semua['sesuai'], 0)
        self.assertEqual(hasil_semua['berlaku'], 0)
        self.assertIsNone(hasil_semua['persen_kepatuhan'])

    def test_hasil_audit_los_melebihi_target_menjadi_butir_tidak_dan_pasien_menjadi_na(self):
        jalur = buat_jalur(kode='CP-LOS-SISTEM', target_los=2)
        sampel = buat_sampel(
            jalur, self.auditor, kode='CPA-LOS-SISTEM',
            kategori_variansi_los='SISTEM',
            penjelasan_los='Hasil penunjang terlambat')
        jawab(sampel, self.auditor)

        hasil = hasil_audit(sampel)
        self.assertEqual(hasil['los'], 3)
        self.assertEqual(hasil['sesuai'], 4)
        self.assertEqual(hasil['berlaku'], 5)
        self.assertEqual(hasil['persen_kepatuhan'], Decimal('80'))
        self.assertEqual(len(butir_sampel(sampel)), 5)

        jalur_pasien = buat_jalur(kode='CP-LOS-PASIEN', target_los=2)
        sampel_pasien = buat_sampel(
            jalur_pasien, self.auditor, kode='CPA-LOS-PASIEN',
            kategori_variansi_los='PASIEN')
        jawab(sampel_pasien, self.auditor)

        hasil_pasien = hasil_audit(sampel_pasien)
        self.assertEqual(hasil_pasien['sesuai'], 4)
        self.assertEqual(hasil_pasien['berlaku'], 4)
        self.assertEqual(hasil_pasien['persen_kepatuhan'], Decimal('100'))

    def test_hasil_audit_biaya_terpisah_dari_inm(self):
        sampel = self._sampel(
            kode='CPA-BIAYA', biaya=Decimal('1500000'),
            tarif=Decimal('1000000'), kategori_variansi_biaya='SISTEM',
            penjelasan_biaya='Obat di luar formularium')
        jawab(sampel, self.auditor)

        hasil = hasil_audit(sampel)
        self.assertEqual(hasil['k6'], 'TIDAK')
        self.assertEqual(hasil['sesuai'], 5)
        self.assertEqual(hasil['berlaku'], 5)
        self.assertEqual(hasil['persen_kepatuhan'], Decimal('100'))
        self.assertEqual(hasil['biaya_persen'], Decimal('50'))
        self.assertIsNotNone(hasil['arah_biaya'])

    def test_jawaban_auditor_kedua_tidak_mengubah_skor(self):
        kedua = buat_user('auditor-kedua-cp', role='ASESOR')
        sampel = self._sampel()
        jawab(sampel, self.auditor)
        jawab(sampel, kedua, nilai='TIDAK', kategori='SISTEM')

        hasil = hasil_audit(sampel)
        self.assertEqual(hasil['sesuai'], 5)
        self.assertEqual(hasil['berlaku'], 5)
        self.assertEqual(hasil['persen_kepatuhan'], Decimal('100'))
        self.assertEqual(len(butir_sampel(sampel)), 5)
        self.assertEqual(AuditJawaban.objects.filter(sampel=sampel).count(), 8)

    def test_simpan_jawaban_ditolak_setelah_final(self):
        sampel = self._sampel_lengkap()
        finalkan(sampel, self.manajer)
        jumlah = AuditJawaban.objects.filter(sampel=sampel).count()

        with self.assertRaises(ValidationError):
            simpan_jawaban(sampel, self.auditor, [{
                'sub_kriteria_id': self.sub['K1'].id,
                'nilai': 'TIDAK',
                'kategori_variansi': 'SISTEM',
                'penjelasan': 'Diubah setelah final',
            }])

        self.assertEqual(AuditJawaban.objects.filter(sampel=sampel).count(), jumlah)
        jawaban = AuditJawaban.objects.get(
            sampel=sampel, sub_kriteria=self.sub['K1'], penilai=self.auditor)
        self.assertEqual(jawaban.nilai, 'SESUAI')

    def test_simpan_jawaban_menolak_tidak_tanpa_kategori_dan_nilai_asing(self):
        sampel = self._sampel()
        for data in (
            {'nilai': 'TIDAK', 'kategori_variansi': '', 'penjelasan': ''},
            {'nilai': 'MUNGKIN', 'kategori_variansi': 'SISTEM', 'penjelasan': ''},
            {'nilai': 'TIDAK', 'kategori_variansi': 'CUACA', 'penjelasan': ''},
        ):
            with self.subTest(nilai=data['nilai'], kategori=data['kategori_variansi']):
                with self.assertRaises(ValidationError):
                    simpan_jawaban(sampel, self.auditor, [
                        dict(sub_kriteria_id=self.sub['K1'].id, **data)])

        self.assertEqual(AuditJawaban.objects.count(), 0)

    def test_buka_kembali_hanya_manajer_dan_wajib_alasan(self):
        sampel = self._sampel_lengkap()
        finalkan(sampel, self.manajer)
        self.assertEqual(AuditLog.objects.count(), 1)

        with self.assertRaises(PermissionDenied):
            buka_kembali(sampel, self.auditor, 'Perlu koreksi data biaya')

        with self.assertRaisesMessage(
                ValueError, 'Alasan buka kembali minimal 5 karakter.'):
            buka_kembali(sampel, self.manajer, 'cek')

        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'FINAL')
        self.assertEqual(AuditLog.objects.count(), 1)

        buka_kembali(sampel, self.manajer, 'Perlu koreksi data biaya')

        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertIsNone(sampel.finalisasi_pada)
        self.assertEqual(AuditLog.objects.count(), 2)
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.aksi, 'UPDATE')
        self.assertEqual(log.model_name, 'AuditKepatuhanCP')
        self.assertIn('Perlu koreksi data biaya', log.detail)
