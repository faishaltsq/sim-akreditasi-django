"""Tes pembaca metadata dokumen Pusat Berkas (nomor dan masa berlaku)."""

import datetime
import io

from django.test import SimpleTestCase

from akreditasi.dokumen_parser import (
    PANJANG_MAKS_NOMOR, baca_metadata, teks_halaman_pertama_pdf,
)


class TestBacaMetadata(SimpleTestCase):
    def test_01_nomor_dari_nama_berkas(self):
        hasil = baca_metadata("SK 012/DIR/XII/2026 Penetapan Unit.pdf", "")
        self.assertEqual(hasil["nomor"], "012/DIR/XII/2026")
        self.assertEqual(hasil["sumber"], "nama")
        self.assertIsNone(hasil["berlaku_sampai"])

    def test_02_nomor_dari_isi_dengan_label(self):
        teks = "PEDOMAN\nNomor: 045/SK/RS-ARIMA/I/2025\nTentang Pelayanan Rawat Inap"
        hasil = baca_metadata("Pedoman Pelayanan.pdf", teks)
        self.assertEqual(hasil["nomor"], "045/SK/RS-ARIMA/I/2025")
        self.assertEqual(hasil["sumber"], "isi")

    def test_03_berlaku_sampai_format_angka(self):
        hasil = baca_metadata("apa.pdf", "Dokumen ini berlaku sampai 01-12-2029.")
        self.assertEqual(hasil["berlaku_sampai"], datetime.date(2029, 12, 1))
        self.assertIsNone(hasil["nomor"])
        self.assertEqual(hasil["sumber"], "isi")

    def test_04_berlaku_hingga_format_bulan(self):
        hasil = baca_metadata("apa.pdf", "berlaku hingga 1 Desember 2029")
        self.assertEqual(hasil["berlaku_sampai"], datetime.date(2029, 12, 1))

    def test_05_durasi_tahun_dengan_tanggal_penetapan(self):
        teks = (
            "Masa berlaku: 3 tahun\n"
            "Ditetapkan di Jakarta\n"
            "pada tanggal 15 Maret 2026"
        )
        hasil = baca_metadata("apa.pdf", teks)
        self.assertEqual(hasil["berlaku_sampai"], datetime.date(2029, 3, 15))
        self.assertEqual(hasil["sumber"], "isi")

    def test_06_durasi_tanpa_tanggal_penetapan(self):
        hasil = baca_metadata("apa.pdf", "Masa berlaku: 3 tahun")
        self.assertIsNone(hasil["berlaku_sampai"])
        self.assertIsNone(hasil["nomor"])
        self.assertIsNone(hasil["sumber"])

    def test_07_tanpa_metadata(self):
        hasil = baca_metadata("Notulen rapat.pdf", "Rapat koordinasi unit bedah")
        self.assertIsNone(hasil["nomor"])
        self.assertIsNone(hasil["berlaku_sampai"])
        self.assertIsNone(hasil["sumber"])

    def test_08_input_aneh_tidak_melempar(self):
        hasil = baca_metadata(None, None)
        self.assertEqual(
            hasil, {"nomor": None, "berlaku_sampai": None, "sumber": None}
        )

        for nama, teks in (
            (b"\xff\xfe", b"\xff\xfe"),
            (12345, 12345),
            (None, 12345),
            ("", ""),
            ("X" * 200_000, "012/DIR/XII/2026 " * 5_000),
            (object(), object()),
        ):
            hasil = baca_metadata(nama, teks)  # tidak boleh melempar
            self.assertIsInstance(hasil, dict)
            self.assertEqual(set(hasil), {"nomor", "berlaku_sampai", "sumber"})

    def test_09_tanggal_tidak_valid(self):
        hasil = baca_metadata("apa.pdf", "berlaku sampai 31-02-2029")
        self.assertIsNone(hasil["berlaku_sampai"])

    def test_10_nomor_di_nama_diutamakan(self):
        teks = "Nomor: 099/SK/RS/V/2025"
        hasil = baca_metadata("SK 012/DIR/XII/2026 Pedoman.pdf", teks)
        self.assertEqual(hasil["nomor"], "012/DIR/XII/2026")
        self.assertEqual(hasil["sumber"], "nama")

    def test_11_bukan_nomor_dokumen(self):
        hasil = baca_metadata("Versi 2/2026.pdf", "Versi 2/2026")
        self.assertIsNone(hasil["nomor"])
        self.assertIsNone(hasil["sumber"])

    def test_12_kabisat_29_februari(self):
        teks = (
            "Masa berlaku: 1 tahun\n"
            "Ditetapkan di Bandung\n"
            "pada tanggal 29 Februari 2024"
        )
        hasil = baca_metadata("apa.pdf", teks)
        self.assertEqual(hasil["berlaku_sampai"], datetime.date(2025, 2, 28))

    def test_13_nomor_dari_nama_pemisah_garis_bawah(self):
        hasil = baca_metadata("SK 012_DIR_XII_2026 Penetapan.pdf", "")
        self.assertEqual(hasil["nomor"], "012/DIR/XII/2026")
        self.assertEqual(hasil["sumber"], "nama")
        self.assertIsNone(hasil["berlaku_sampai"])

    def test_14_nama_garis_bawah_bukan_nomor(self):
        hasil = baca_metadata("laporan_bulanan_2026.pdf", "")
        self.assertIsNone(hasil["nomor"])
        self.assertIsNone(hasil["berlaku_sampai"])
        self.assertIsNone(hasil["sumber"])

    def test_15_nomor_melebihi_panjang_kolom_menjadi_none(self):
        panjang = "/".join(["A" * 30] * 4 + ["XII", "2026"])
        self.assertGreater(len(panjang), PANJANG_MAKS_NOMOR)
        hasil = baca_metadata(panjang + ".pdf", "")
        self.assertIsNone(hasil["nomor"])
        hasil = baca_metadata("apa.pdf", "Nomor: " + panjang)
        self.assertIsNone(hasil["nomor"])
        self.assertIsNone(hasil["sumber"])

    def test_16_nomor_tepat_di_batas_panjang_masih_diterima(self):
        # nomor tepat sepanjang batas kolom
        awal = "9" * (PANJANG_MAKS_NOMOR - len("/XII/2026"))
        nomor = awal + "/XII/2026"
        self.assertEqual(len(nomor), PANJANG_MAKS_NOMOR)
        self.assertEqual(baca_metadata("SK %s.pdf" % nomor, "")["nomor"], nomor)
        self.assertIsNone(
            baca_metadata("SK %s.pdf" % ("9" + nomor), "")["nomor"])


def _pdf_sederhana(teks):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 760, teks)
    c.showPage()
    c.drawString(72, 760, "HALAMAN KEDUA")
    c.showPage()
    c.save()
    return buf.getvalue()


class TestTeksHalamanPertamaPdf(SimpleTestCase):
    def test_membaca_halaman_pertama_saja(self):
        data = _pdf_sederhana("Nomor: 012/DIR/XII/2026")
        teks = teks_halaman_pertama_pdf(io.BytesIO(data))
        self.assertIn("012/DIR/XII/2026", teks)
        self.assertNotIn("HALAMAN KEDUA", teks)

    def test_menerima_bytes(self):
        data = _pdf_sederhana("Halo Dunia")
        self.assertIn("Halo", teks_halaman_pertama_pdf(data))

    def test_pdf_rusak_bukan_pdf_dan_kosong_mengembalikan_string_kosong(self):
        for isi in (b"%PDF-1.4 rusak total", b"bukan pdf sama sekali", b"", None):
            self.assertEqual(teks_halaman_pertama_pdf(isi), "")
        self.assertEqual(teks_halaman_pertama_pdf(io.BytesIO(b"")), "")
        self.assertEqual(teks_halaman_pertama_pdf(object()), "")

    def test_posisi_berkas_dikembalikan_ke_awal(self):
        data = _pdf_sederhana("Halo")
        f = io.BytesIO(data)
        teks_halaman_pertama_pdf(f)
        self.assertEqual(f.tell(), 0)
