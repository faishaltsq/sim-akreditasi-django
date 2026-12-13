"""Task 8.1: PaketInaCbg, AturanPemetaanCbg, cari_paket, dan impor Excel (data fiktif)."""
import os
from datetime import date
from decimal import Decimal
from io import StringIO
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.test import TestCase
from openpyxl import Workbook

from pasien.casemix_models import AturanPemetaanCbg, PaketInaCbg
from pasien.services.shadow_billing import cari_paket

HARI = date(2026, 6, 1)
KOLOM_PAKET = ['kode', 'deskripsi', 'tarif', 'kelas', 'regional', 'versi_tarif', 'berlaku_dari', 'berlaku_sampai']
KOLOM_ATURAN = ['icd10_awalan', 'icd9_awalan', 'paket_kode', 'kelas', 'regional', 'versi_tarif', 'prioritas']


def buat_paket(kode='TST-1', **kw):
    data = dict(kode=kode, deskripsi='Paket uji', tarif=Decimal('1000.00'), kelas='', regional='',
                versi_tarif='UJI-1', berlaku_dari=date(2026, 1, 1), berlaku_sampai=None)
    data.update(kw)
    return PaketInaCbg.objects.create(**data)


class CariPaketTests(TestCase):
    def test_awalan_terpanjang_menang_lalu_prioritas(self):
        a = buat_paket('A')
        b = buat_paket('B')
        c = buat_paket('C')
        d = buat_paket('D')
        AturanPemetaanCbg.objects.create(icd10_awalan='K358', icd9_awalan='', paket=a, prioritas=1)
        AturanPemetaanCbg.objects.create(icd10_awalan='K35', icd9_awalan='4701', paket=b, prioritas=50)
        # total 7 mengalahkan 4 walau prioritas lebih besar
        self.assertEqual(cari_paket('k35.8', ['47.01'], HARI), b)
        # tanpa ICD-9 cocok, aturan K358 dipakai
        self.assertEqual(cari_paket('K358', ['9999'], HARI), a)
        # seri panjang total: prioritas terkecil menang, lalu pk terkecil
        AturanPemetaanCbg.objects.create(icd10_awalan='K36', icd9_awalan='', paket=c, prioritas=20)
        AturanPemetaanCbg.objects.create(icd10_awalan='K36', icd9_awalan='', paket=d, prioritas=10)
        self.assertEqual(cari_paket('K360', [], HARI), d)

    def test_pk_terkecil_bila_prioritas_sama(self):
        a, b = buat_paket('A'), buat_paket('B')
        AturanPemetaanCbg.objects.create(icd10_awalan='K40', paket=a, prioritas=5)
        AturanPemetaanCbg.objects.create(icd10_awalan='K40', paket=b, prioritas=5)
        self.assertEqual(cari_paket('K401', [], HARI), a)

    def test_paket_di_luar_masa_berlaku_tidak_dipakai(self):
        lama = buat_paket('LAMA', berlaku_sampai=date(2026, 3, 31))
        baru = buat_paket('BARU', versi_tarif='UJI-2', berlaku_dari=date(2026, 4, 1))
        AturanPemetaanCbg.objects.create(icd10_awalan='K358', paket=lama)
        AturanPemetaanCbg.objects.create(icd10_awalan='K35', paket=baru)
        self.assertEqual(cari_paket('K358', [], date(2026, 6, 1)), baru)
        self.assertEqual(cari_paket('K358', [], date(2026, 3, 31)), lama)
        self.assertIsNone(cari_paket('K358', [], date(2025, 12, 31)))

    def test_tanpa_aturan_cocok_none(self):
        AturanPemetaanCbg.objects.create(icd10_awalan='K35', paket=buat_paket())
        self.assertIsNone(cari_paket('', ['4701'], HARI))
        self.assertIsNone(cari_paket('J18', [], HARI))
        self.assertIsNone(cari_paket('K3', [], HARI))


class NormalisasiModelTests(TestCase):
    def test_simpan_menormalkan_awalan_dan_cari_paket_menemukan(self):
        paket = buat_paket()
        aturan = AturanPemetaanCbg.objects.create(icd10_awalan=' k35.8 ', icd9_awalan='47.01', paket=paket)
        aturan.refresh_from_db()
        self.assertEqual((aturan.icd10_awalan, aturan.icd9_awalan), ('K358', '4701'))
        self.assertEqual(cari_paket('K358', ['4701'], HARI), paket)

    def test_full_clean_duplikat_bertitik_validation_error_bukan_integrity_error(self):
        paket = buat_paket()
        AturanPemetaanCbg.objects.create(icd10_awalan='K358', icd9_awalan='4701', paket=paket)
        duplikat = AturanPemetaanCbg(icd10_awalan='k35.8', icd9_awalan='47.01', paket=paket)
        with self.assertRaises(ValidationError):
            duplikat.full_clean()


def tulis_xlsx(folder, paket=None, aturan=None, nama='tarif.xlsx', lembar_aturan=True):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Paket'
    ws.append(KOLOM_PAKET)
    for baris in paket or []:
        ws.append(baris)
    if lembar_aturan:
        ws2 = wb.create_sheet('Aturan')
        ws2.append(KOLOM_ATURAN)
        for baris in aturan or []:
            ws2.append(baris)
    path = os.path.join(folder, nama)
    wb.save(path)
    return path


def jalankan(path, *args):
    out = StringIO()
    call_command('impor_paket_cbg', path, *args, stdout=out)
    return out.getvalue()


PAKET_OK = ['K-1-10-I', 'Hernia ringan', 1500000.5, '1', 'R1', 'UJI-1', date(2026, 1, 1), None]
ATURAN_OK = ['K40', '', 'K-1-10-I', '1', 'R1', 'UJI-1', 10]


class ImporTests(TestCase):
    def test_impor_dry_run_tidak_menulis(self):
        with TemporaryDirectory() as folder:
            path = tulis_xlsx(folder, [PAKET_OK], [ATURAN_OK])
            teks = jalankan(path, '--dry-run')
        self.assertEqual(PaketInaCbg.objects.count(), 0)
        self.assertEqual(AturanPemetaanCbg.objects.count(), 0)
        self.assertIn('dibuat 1', teks)

    def test_impor_sukses_dan_idempoten(self):
        with TemporaryDirectory() as folder:
            path = tulis_xlsx(folder, [PAKET_OK], [ATURAN_OK])
            jalankan(path)
            self.assertEqual(PaketInaCbg.objects.get().tarif, Decimal('1500000.50'))
            paket2 = list(PAKET_OK)
            paket2[1], paket2[2] = 'Hernia diubah', '2000000'
            aturan2 = list(ATURAN_OK)
            aturan2[0] = 'k40.1'
            aturan2[6] = 7
            teks = jalankan(tulis_xlsx(folder, [PAKET_OK, paket2], [ATURAN_OK, aturan2, ATURAN_OK], nama='b.xlsx'))
        self.assertEqual(PaketInaCbg.objects.count(), 1)
        p = PaketInaCbg.objects.get()
        self.assertEqual((p.deskripsi, p.tarif), ('Hernia diubah', Decimal('2000000.00')))
        self.assertEqual(AturanPemetaanCbg.objects.count(), 2)
        self.assertTrue(AturanPemetaanCbg.objects.filter(icd10_awalan='K401', prioritas=7).exists())
        self.assertIn('Lembar Paket', teks)

    def test_impor_baris_cacat_dilaporkan_dan_baris_sah_masuk(self):
        hari = date(2026, 1, 1)
        paket = [
            PAKET_OK,
            ['X1', 'd' * 301, 100, '', '', 'UJI-1', hari, None],           # deskripsi kepanjangan (baris 3)
            ['X2', 'ok', -5, '', '', 'UJI-1', hari, None],                 # tarif negatif (baris 4)
            ['X3', 'ok', 100, '', '', 'UJI-1', 'bukan-tanggal', None],     # tanggal salah (baris 5)
            ['X4', 'ok', 100, '', '', 'UJI-1', hari, date(2025, 1, 1)],    # sampai < dari (baris 6)
            ['X5', 'ok', '1.234', '', '', 'UJI-1', hari, None],            # 3 desimal (baris 7)
            ['X6', 'ok', '1' + '0' * 12, '', '', 'UJI-1', hari, None],     # 13 digit bulat (baris 8)
            ['', 'ok', 100, '', '', 'UJI-1', hari, None],                  # kode kosong (baris 9)
            ['X7', 'ok', 100, '', '', 'UJI-1', '2026-02-01', '2026-12-31'],  # sah, tanggal ISO
        ]
        aturan = [
            ATURAN_OK,
            ['K41', '', 'TIDAK-ADA', '', '', 'UJI-1', 1],                  # paket tak ada (baris 3)
            ['K42', '', 'X7', '', '', 'UJI-1', 99999],                     # prioritas di luar rentang (baris 4)
            ['K43', '', 'X7', '', '', 'UJI-1', 1.5],                       # prioritas bukan bulat (baris 5)
            ['K4444444444444', '', 'X7', '', '', 'UJI-1', 1],              # awalan kepanjangan (baris 6)
            ['K44', '', 'X7', '', '', 'UJI-1', 3],                         # sah, paket dari file yang sama
        ]
        with TemporaryDirectory() as folder:
            teks = jalankan(tulis_xlsx(folder, paket, aturan))
        self.assertEqual(set(PaketInaCbg.objects.values_list('kode', flat=True)), {'K-1-10-I', 'X7'})
        self.assertEqual(AturanPemetaanCbg.objects.count(), 2)
        for baris in (3, 4, 5, 6, 7, 8, 9):
            self.assertIn(f'Lembar Paket baris {baris}:', teks)
        for baris in (3, 4, 5, 6):
            self.assertIn(f'Lembar Aturan baris {baris}:', teks)

    def test_berkas_atau_lembar_hilang_gagal(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(CommandError):
                jalankan(os.path.join(folder, 'tidak-ada.xlsx'))
            with self.assertRaises(CommandError):
                jalankan(tulis_xlsx(folder, [PAKET_OK], lembar_aturan=False))

    def test_sel_angka_pada_kolom_icd_cacat(self):
        aturan = [
            ATURAN_OK,
            ['K41', 47.1, 'K-1-10-I', '1', 'R1', 'UJI-1', 1],   # float (baris 3)
            ['K42', 47, 'K-1-10-I', '1', 'R1', 'UJI-1', 1],     # int (baris 4)
            [410, '', 'K-1-10-I', '1', 'R1', 'UJI-1', 1],       # icd10 angka (baris 5)
            ['K43', '47.01', 'K-1-10-I', '1', 'R1', 'UJI-1', 2],  # teks sah
        ]
        with TemporaryDirectory() as folder:
            teks = jalankan(tulis_xlsx(folder, [PAKET_OK], aturan))
        for baris in (3, 4, 5):
            self.assertIn(f'Lembar Aturan baris {baris}: ', teks)
        self.assertEqual(teks.count('kode ICD harus berupa teks'), 3)
        self.assertEqual(
            set(AturanPemetaanCbg.objects.values_list('icd10_awalan', 'icd9_awalan')),
            {('K40', ''), ('K43', '4701')},
        )


class MigrasiTests(TestCase):
    def test_tidak_ada_data_tarif_bawaan_di_migrasi(self):
        self.assertEqual(PaketInaCbg.objects.count(), 0)
        self.assertEqual(AturanPemetaanCbg.objects.count(), 0)
