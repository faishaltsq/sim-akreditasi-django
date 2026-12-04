"""Tes sinkron INM-08 dan rekap audit kepatuhan clinical pathway.

Berkas ini hanya berisi tes. Pabrik data diambil dari
``akreditasi.tests_cp_audit_helpers``.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from akreditasi.cp_audit_models import SubKriteria
from akreditasi.cp_audit_scoring import interpretasi_kappa
from akreditasi.cp_audit_services import hasil_audit, rekap, sinkron_inm08
from akreditasi.risiko_models import CatatanIndikator
from akreditasi.tests_cp_audit_helpers import (
    buat_inm08, buat_jalur, buat_sampel, buat_sub_kriteria, buat_user,
    jawab, jawab_peta,
)


def _final(**tambahan):
    """Lengkapi kwargs agar sampel langsung berstatus FINAL."""
    tambahan.setdefault('status', 'FINAL')
    tambahan.setdefault('finalisasi_pada', timezone.now())
    return tambahan


class Inm08DanRekapTests(TestCase):
    def test_sinkron_inm08_menghitung_butir_bukan_kasus(self):
        user = buat_user('manajer-inm08', role='ADMIN_RS')
        buat_inm08()
        jalur_a = buat_jalur(kode='CP-A', target_los=5)
        jalur_b = buat_jalur(kode='CP-B', target_los=5)
        buat_sub_kriteria()
        SubKriteria.objects.create(
            kode='K1.2', komponen='K1', jalur=jalur_a,
            uraian='Butir tambahan K1.2', acuan='PMK 30/2022',
            urutan=5, aktif=True)
        auditor = buat_user('auditor-inm08', role='ASESOR')

        # Kasus A: 4 dari 5 butir, K4.1 NA keluar dari penyebut.
        sampel_a = buat_sampel(
            jalur_a, auditor, kode='CPA-A-1',
            masuk=date(2026, 3, 1), keluar=date(2026, 3, 3), **_final())
        jawab_peta(sampel_a, auditor, {
            'K1.1': ('SESUAI', ''),
            'K2.1': ('TIDAK', 'ADMIN', 'Dokumen terlambat.'),
            'K3.1': ('SESUAI', ''),
            'K4.1': ('NA', ''),
            'K1.2': ('SESUAI', ''),
        })

        # Kasus B: 2 dari 4 butir, K5 NA karena PASIEN dan LOS di atas target.
        sampel_b = buat_sampel(
            jalur_b, auditor, kode='CPA-B-1',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 10),
            kategori_variansi_los='PASIEN', **_final())
        jawab_peta(sampel_b, auditor, {
            'K1.1': ('SESUAI', ''),
            'K2.1': ('SESUAI', ''),
            'K3.1': ('TIDAK', 'SISTEM', 'Obat tidak tersedia.'),
            'K4.1': ('TIDAK', 'ADMIN', 'Resume medis terlambat.'),
        })

        hasil_a = hasil_audit(sampel_a)
        hasil_b = hasil_audit(sampel_b)
        self.assertEqual(hasil_a['los'], 2)
        self.assertEqual(hasil_b['los'], 8)
        self.assertEqual((hasil_a['sesuai'], hasil_a['berlaku']), (4, 5))
        self.assertEqual((hasil_b['sesuai'], hasil_b['berlaku']), (2, 4))

        catatan = sinkron_inm08(3, 2026, user)
        self.assertIsNotNone(catatan)
        self.assertEqual(catatan.indikator.kode_indikator, 'INM-08')
        self.assertEqual((catatan.bulan, catatan.tahun), (3, 2026))
        self.assertEqual(catatan.nilai_numerator, 6)
        self.assertEqual(catatan.nilai_denominator, 9)
        self.assertIn('2 kasus', catatan.catatan)
        self.assertIn('CP-A=1 kasus', catatan.catatan)
        self.assertIn('CP-B=1 kasus', catatan.catatan)

    def test_sinkron_inm08_mengecualikan_aps_meninggal_draft_dan_bulan_lain(self):
        user = buat_user('manajer-inm08', role='ADMIN_RS')
        buat_inm08()
        jalur = buat_jalur(kode='CP-A', target_los=5)
        buat_sub_kriteria()
        auditor = buat_user('auditor-inm08', role='ASESOR')

        layak = buat_sampel(
            jalur, auditor, kode='CPA-LAYAK',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        jawab(layak, auditor)

        aps = buat_sampel(
            jalur, auditor, kode='CPA-APS', status_keluar='APS',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        jawab(aps, auditor)

        meninggal = buat_sampel(
            jalur, auditor, kode='CPA-MENINGGAL', status_keluar='MENINGGAL',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        jawab(meninggal, auditor)

        draf = buat_sampel(
            jalur, auditor, kode='CPA-DRAF', status='DRAFT',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5))
        jawab(draf, auditor)

        april = buat_sampel(
            jalur, auditor, kode='CPA-APRIL', status_keluar='RUJUK',
            masuk=date(2026, 3, 30), keluar=date(2026, 4, 2), **_final())
        jawab(april, auditor)

        catatan = sinkron_inm08(3, 2026, user)
        self.assertIsNotNone(catatan)
        self.assertEqual(catatan.nilai_numerator, 5)
        self.assertEqual(catatan.nilai_denominator, 5)

        catatan_april = sinkron_inm08(4, 2026, user)
        self.assertIsNotNone(catatan_april)
        self.assertEqual(catatan_april.nilai_numerator, 5)
        self.assertEqual(catatan_april.nilai_denominator, 5)

    def test_sinkron_inm08_bulan_kosong_tidak_membuat_baris(self):
        user = buat_user('manajer-inm08', role='ADMIN_RS')
        indikator = buat_inm08()
        jalur = buat_jalur(kode='CP-A', target_los=5)
        buat_sub_kriteria()
        auditor = buat_user('auditor-inm08', role='ASESOR')

        maret = buat_sampel(
            jalur, auditor, kode='CPA-MARET',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        jawab(maret, auditor)

        lama = CatatanIndikator.objects.create(
            indikator=indikator, bulan=2, tahun=2026,
            nilai_numerator=3, nilai_denominator=4,
            catatan='Catatan manual.')
        sebelum = CatatanIndikator.objects.count()

        self.assertIsNone(sinkron_inm08(2, 2026, user))
        self.assertEqual(CatatanIndikator.objects.count(), sebelum)
        lama.refresh_from_db()
        self.assertEqual((lama.nilai_numerator, lama.nilai_denominator), (3, 4))
        self.assertEqual(lama.catatan, 'Catatan manual.')

    def test_sinkron_inm08_idempoten_memperbarui_baris_sama(self):
        user = buat_user('manajer-inm08', role='ADMIN_RS')
        buat_inm08()
        jalur = buat_jalur(kode='CP-A', target_los=5)
        buat_sub_kriteria()
        auditor = buat_user('auditor-inm08', role='ASESOR')

        pertama = buat_sampel(
            jalur, auditor, kode='CPA-1',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        jawab(pertama, auditor)

        awal = sinkron_inm08(3, 2026, user)
        self.assertEqual((awal.nilai_numerator, awal.nilai_denominator), (5, 5))

        kedua = buat_sampel(
            jalur, auditor, kode='CPA-2',
            masuk=date(2026, 3, 10), keluar=date(2026, 3, 12), **_final())
        jawab(kedua, auditor)

        ulang = sinkron_inm08(3, 2026, user)
        self.assertEqual(
            CatatanIndikator.objects.filter(
                indikator=awal.indikator, bulan=3, tahun=2026).count(), 1)
        self.assertEqual(ulang.pk, awal.pk)
        self.assertEqual((ulang.nilai_numerator, ulang.nilai_denominator), (10, 10))

    def test_rekap_pemanfaatan_cp_dan_rerata_pengisian(self):
        jalur = buat_jalur(kode='CP-A', target_los=5)
        buat_sub_kriteria()
        auditor = buat_user('auditor-rekap', role='ASESOR')

        satu = buat_sampel(
            jalur, auditor, kode='CPA-1',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5),
            cp_digunakan=True, **_final())
        jawab(satu, auditor)

        dua = buat_sampel(
            jalur, auditor, kode='CPA-2',
            masuk=date(2026, 3, 6), keluar=date(2026, 3, 8),
            cp_digunakan=False, **_final())
        jawab(dua, auditor)

        hasil = rekap(2026, 3)
        baris = next(b for b in hasil['jalur'] if b['kode'] == 'CP-A')
        self.assertEqual(baris['kasus'], 2)
        self.assertEqual(baris['sesuai'], 10)
        self.assertEqual(baris['berlaku'], 10)
        self.assertEqual(baris['persen_kepatuhan'], Decimal('100.00'))
        self.assertEqual(baris['rerata_pengisian'], Decimal('100.00'))
        self.assertEqual(baris['pemanfaatan_cp'], Decimal('50.00'))
        self.assertEqual(hasil['total']['kasus'], 2)
        self.assertEqual(hasil['total']['pemanfaatan_cp'], Decimal('50.00'))

    def test_rekap_pareto_variansi_urut_turun_tanpa_pasien(self):
        jalur = buat_jalur(kode='CP-A', target_los=5)
        buat_sub_kriteria()
        auditor = buat_user('auditor-pareto', role='ASESOR')

        satu = buat_sampel(
            jalur, auditor, kode='CPA-1',
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        jawab_peta(satu, auditor, {
            'K1.1': ('TIDAK', 'ADMIN', 'Dokumen terlambat.'),
            'K2.1': ('TIDAK', 'ADMIN', 'Dokumen terlambat.'),
            'K3.1': ('TIDAK', 'ADMIN', 'Dokumen terlambat.'),
            'K4.1': ('TIDAK', 'PASIEN', 'Pasien menolak.'),
        })

        dua = buat_sampel(
            jalur, auditor, kode='CPA-2',
            masuk=date(2026, 3, 6), keluar=date(2026, 3, 8), **_final())
        jawab_peta(dua, auditor, {
            'K1.1': ('TIDAK', 'SISTEM', 'Alur tidak tersedia.'),
            'K2.1': ('SESUAI', ''),
            'K3.1': ('TIDAK', 'ADMIN', 'Dokumen terlambat.'),
            'K4.1': ('SESUAI', ''),
        })

        hasil = rekap(2026, 3)
        self.assertEqual(hasil['pareto'], [
            {'komponen': 'K3', 'kategori': 'ADMIN', 'jumlah': 2},
            {'komponen': 'K1', 'kategori': 'ADMIN', 'jumlah': 1},
            {'komponen': 'K1', 'kategori': 'SISTEM', 'jumlah': 1},
            {'komponen': 'K2', 'kategori': 'ADMIN', 'jumlah': 1},
        ])

    def test_rekap_kappa_dua_penilai_identik_satu(self):
        jalur = buat_jalur(kode='CP-A', target_los=5)
        buat_sub_kriteria()
        auditor = buat_user('auditor-1', role='ASESOR')
        kedua = buat_user('auditor-2', role='ASESOR')
        sampel = buat_sampel(
            jalur, auditor, kode='CPA-1', auditor_kedua=kedua,
            masuk=date(2026, 3, 2), keluar=date(2026, 3, 5), **_final())
        peta = {
            'K1.1': ('SESUAI', ''),
            'K2.1': ('TIDAK', 'ADMIN', 'Dokumen terlambat.'),
            'K3.1': ('SESUAI', ''),
            'K4.1': ('SESUAI', ''),
        }
        jawab_peta(sampel, auditor, peta)
        jawab_peta(sampel, kedua, peta)

        hasil = rekap(2026, 3)
        self.assertEqual(hasil['kappa'], Decimal('1'))
        self.assertEqual(
            hasil['interpretasi_kappa'], interpretasi_kappa(hasil['kappa']))
