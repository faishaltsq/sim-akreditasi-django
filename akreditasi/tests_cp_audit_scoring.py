"""Tes fungsi skor murni audit CP."""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from akreditasi.cp_audit_scoring import (
    Butir,
    NA,
    SESUAI,
    TIDAK,
    arah_variansi,
    besar_sampel,
    efektif,
    hitung_kepatuhan,
    hitung_los,
    hitung_pengisian,
    interpretasi_kappa,
    kappa_cohen,
    nilai_biaya,
    nilai_los,
    persen,
    ringkas_kasus,
    variansi_biaya_persen,
)


class SkorAuditTests(SimpleTestCase):
    def test_butir_tidak_tanpa_kategori_ditolak(self):
        with self.assertRaisesMessage(
            ValueError, 'Butir Tidak wajib berkategori variansi.'
        ):
            Butir(TIDAK)

    def test_butir_nilai_asing_ditolak(self):
        with self.assertRaises(ValueError):
            Butir('MUNGKIN')

    def test_efektif_pasien_dikeluarkan(self):
        self.assertEqual(efektif(Butir(TIDAK, 'PASIEN')), NA)
        self.assertEqual(efektif(Butir(TIDAK, 'SISTEM')), TIDAK)

    def test_kepatuhan_mengabaikan_na_dan_variasi_pasien(self):
        butir = [
            Butir(SESUAI),
            Butir(SESUAI),
            Butir(SESUAI),
            Butir(TIDAK, 'TENAGA'),
            Butir(NA),
            Butir(TIDAK, 'PASIEN'),
        ]
        self.assertEqual(hitung_kepatuhan(butir), (3, 4))

    def test_pengisian_menghitung_tidak_yang_dijelaskan(self):
        dijelaskan = [
            Butir(SESUAI),
            Butir(SESUAI),
            Butir(SESUAI),
            Butir(TIDAK, 'TENAGA', dijelaskan=True),
            Butir(NA),
            Butir(TIDAK, 'PASIEN'),
        ]
        self.assertEqual(hitung_pengisian(dijelaskan), (4, 4))

        tanpa_penjelasan = [
            Butir(SESUAI),
            Butir(SESUAI),
            Butir(SESUAI),
            Butir(TIDAK, 'TENAGA'),
            Butir(NA),
            Butir(TIDAK, 'PASIEN'),
        ]
        self.assertEqual(hitung_pengisian(tanpa_penjelasan), (3, 4))

    def test_persen_penyebut_nol_none(self):
        self.assertIsNone(persen(0, 0))

    def test_ringkas_kasus_semua_dikeluarkan(self):
        hasil = ringkas_kasus([Butir(NA), Butir(NA)])
        self.assertIsNone(hasil['persen_kepatuhan'])
        self.assertFalse(hasil['penuh'])

    def test_ringkas_kasus_penuh(self):
        hasil = ringkas_kasus(
            [Butir(SESUAI), Butir(SESUAI), Butir(NA), Butir(TIDAK, 'PASIEN')]
        )
        self.assertTrue(hasil['penuh'])
        self.assertEqual(hasil['berlaku'], 2)
        self.assertEqual(hasil['persen_kepatuhan'], Decimal('100.00'))

    def test_los_hari_sama_adalah_satu(self):
        self.assertEqual(
            hitung_los(date(2026, 12, 1), date(2026, 12, 1)), 1
        )

    def test_los_lewat_tengah_malam_adalah_satu(self):
        self.assertEqual(
            hitung_los(date(2026, 12, 1), date(2026, 12, 2)), 1
        )

    def test_los_lima_hari(self):
        self.assertEqual(
            hitung_los(date(2026, 12, 1), date(2026, 12, 6)), 5
        )

    def test_los_keluar_sebelum_masuk_ditolak(self):
        with self.assertRaises(ValueError):
            hitung_los(date(2026, 12, 6), date(2026, 12, 1))

    def test_nilai_los_batas(self):
        self.assertEqual(nilai_los(5, 5), SESUAI)
        self.assertEqual(nilai_los(6, 5), TIDAK)

    def test_arah_variansi_positif_negatif_netral(self):
        self.assertEqual(arah_variansi(90, 100), 'POSITIF')
        self.assertEqual(arah_variansi(110, 100), 'NEGATIF')
        self.assertEqual(arah_variansi(100, 100), 'NETRAL')

    def test_variansi_biaya_persen(self):
        self.assertEqual(
            variansi_biaya_persen(Decimal('1100000'), Decimal('1000000')),
            Decimal('10.00'),
        )

    def test_nilai_biaya_toleransi_nol_default(self):
        self.assertEqual(
            nilai_biaya(Decimal('1000000'), Decimal('1000000')), SESUAI
        )
        self.assertEqual(
            nilai_biaya(Decimal('1000001'), Decimal('1000000')), TIDAK
        )
        self.assertEqual(
            nilai_biaya(
                Decimal('1100000'), Decimal('1000000'), Decimal('10')
            ),
            SESUAI,
        )
        self.assertEqual(
            nilai_biaya(
                Decimal('1100100'), Decimal('1000000'), Decimal('10')
            ),
            TIDAK,
        )

    def test_tarif_nol_atau_none_ditolak(self):
        with self.assertRaisesMessage(ValueError, 'Tarif acuan belum diisi.'):
            variansi_biaya_persen(Decimal('1000000'), Decimal('0'))
        with self.assertRaisesMessage(ValueError, 'Tarif acuan belum diisi.'):
            variansi_biaya_persen(Decimal('1000000'), None)

    def test_besar_sampel_batas_30(self):
        self.assertEqual(besar_sampel(0), 0)
        self.assertEqual(besar_sampel(18), 18)
        self.assertEqual(besar_sampel(30), 30)
        self.assertEqual(besar_sampel(31), 29)
        self.assertEqual(besar_sampel(124), 95)
        self.assertEqual(besar_sampel(296), 171)

    def test_kappa_sama_persis_satu(self):
        a = [SESUAI, TIDAK, SESUAI, NA]
        self.assertEqual(kappa_cohen(a, list(a)), Decimal('1.00'))

    def test_kappa_kebetulan_nol(self):
        a = [SESUAI, SESUAI, TIDAK, TIDAK]
        b = [SESUAI, TIDAK, SESUAI, TIDAK]
        self.assertEqual(kappa_cohen(a, b), Decimal('0.00'))

    def test_kappa_panjang_beda_none(self):
        self.assertIsNone(kappa_cohen([SESUAI], [SESUAI, TIDAK]))

    def test_interpretasi_kappa_pita(self):
        self.assertEqual(interpretasi_kappa(Decimal('0.0')), 'Sangat rendah')
        self.assertEqual(interpretasi_kappa(Decimal('0.30')), 'Cukup')
        self.assertEqual(interpretasi_kappa(Decimal('0.50')), 'Sedang')
        self.assertEqual(interpretasi_kappa(Decimal('0.70')), 'Kuat')
        self.assertEqual(
            interpretasi_kappa(Decimal('0.90')), 'Hampir sempurna'
        )
        self.assertEqual(
            interpretasi_kappa(None), 'Belum dapat dihitung'
        )
