"""Task 8.1: PaketInaCbg, AturanPemetaanCbg, cari_paket, dan impor Excel (data fiktif)."""
import os
import uuid
from datetime import date
from decimal import Decimal
from io import StringIO
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from openpyxl import Workbook

from pasien.casemix_models import AturanPemetaanCbg, PaketInaCbg
from klinis.models import MasterIcd9, MasterIcd10
from akreditasi.models import RumahSakitProfile
from pasien.models import BillingItem, IgdAssessmentWorkflow, DiagnosisKunjungan, KunjunganPasien
from pasien.services import bedah_dokumen
from pasien.services.shadow_billing import cari_paket, estimasi_kunjungan
from pasien.tests_bedah_step10 import LANGKAH10, Langkah10Bedah
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.tindakan_models import TindakanBedahPoli, TindakanPoliMaster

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

    def test_versi_tarif_tumpang_tindih_paket_berlaku_dari_terbaru_menang(self):
        lama = buat_paket('DUP', versi_tarif='V1', berlaku_dari=date(2026, 1, 1))
        baru = buat_paket('DUP', versi_tarif='V2', berlaku_dari=date(2026, 4, 1))
        # aturan versi lama diimpor lebih dulu (pk lebih kecil), awalan dan prioritas sama
        AturanPemetaanCbg.objects.create(icd10_awalan='K40', paket=lama, prioritas=5)
        AturanPemetaanCbg.objects.create(icd10_awalan='K40', paket=baru, prioritas=5)
        self.assertEqual(cari_paket('K401', [], HARI), baru)
        # prioritas tetap mengalahkan tanggal
        AturanPemetaanCbg.objects.create(icd10_awalan='K41', paket=lama, prioritas=1)
        AturanPemetaanCbg.objects.create(icd10_awalan='K41', paket=baru, prioritas=2)
        self.assertEqual(cari_paket('K411', [], HARI), lama)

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


LABEL = 'Estimasi, bukan hasil grouper E-Klaim'
KALIMAT_TERBATAS = 'Estimasi tarif hanya dapat dilihat DPJP dan petugas kasir/rekam medis.'


@override_settings(STORAGES=TEST_STORAGES)
class PanelEstimasiTest(Langkah10Bedah):
    """Task 8.2: panel estimasi BPJS vs tagihan RS di Langkah 10 (data fiktif)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.kasir = cls._account('kasir_rm_bedah', 'PEREKAM_MEDIS', cls.unit_b)
        cls.dokter_lain = cls._account('dokter_lain_bedah', 'DOKTER_SPESIALIS', cls.unit_b)
        cls.admin_rs = cls._account('admin_rs_bedah', 'PEREKAM_MEDIS', cls.unit_b)
        cls.admin_rs.profile.role = 'ADMIN_RS'
        cls.admin_rs.profile.save()

    def setUp(self):
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(penjamin='BPJS')
        self.visit_b.refresh_from_db()

    def diagnosis(self, kode='K40.9'):
        return DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, kode=kode, nama='Hernia uji', mode='MANUAL',
            ranah='MEDIS', is_primary=True, active=True)

    def paket(self, tarif='5000000', awalan='K40', icd9_awalan=''):
        p = buat_paket('CBG-UJI-9', deskripsi='Paket hernia uji', tarif=Decimal(tarif))
        AturanPemetaanCbg.objects.create(icd10_awalan=awalan, icd9_awalan=icd9_awalan, paket=p)
        return p

    def tagihan(self):
        BillingItem.objects.create(kunjungan=self.visit_b, kategori='TINDAKAN', nama_item='Tindakan uji',
                                   kuantitas=Decimal('2'), harga_satuan=Decimal('1000000'))
        BillingItem.objects.create(kunjungan=self.visit_b, kategori='TINDAKAN', nama_item='Jasa uji',
                                   kuantitas=Decimal('1'), harga_satuan=Decimal('500000'))
        BillingItem.objects.create(kunjungan=self.visit_b, kategori='TINDAKAN', nama_item='Dibatalkan',
                                   kuantitas=Decimal('1'), harga_satuan=Decimal('999000'), is_void=True)

    def buka(self, user, visit=None):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]),
                               {'step': 10})

    def test_panel_memuat_label_estimasi_bukan_grouper(self):
        self.paket()
        self.diagnosis()
        res = self.buka(self.dpjp_b)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'data-poli-estimasi-cbg')
        self.assertContains(res, LABEL)
        self.assertEqual(estimasi_kunjungan(self.visit_b)['label'], LABEL)

    def test_tanpa_paket_menampilkan_tarif_paket_belum_diimpor_dan_tanpa_angka_cbg(self):
        self.diagnosis()
        hasil = estimasi_kunjungan(self.visit_b)
        self.assertFalse(hasil['tersedia'])
        self.assertEqual(hasil['catatan'], 'Tarif paket belum diimpor')
        self.assertIsNone(hasil['paket'])
        self.assertIsNone(hasil['tarif_cbg'])
        self.assertIsNone(hasil['selisih'])
        res = self.buka(self.dpjp_b)
        self.assertContains(res, 'Tarif paket belum diimpor')
        self.assertNotContains(res, 'data-estimasi="tarif_cbg"')

    def test_tanpa_diagnosis_utama_dan_tanpa_aturan_cocok_punya_catatan_sendiri(self):
        self.paket()
        self.assertEqual(estimasi_kunjungan(self.visit_b)['catatan'], 'Diagnosis utama belum diisi')
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, kode='K40.9', nama='Bukan utama', mode='MANUAL',
            ranah='MEDIS', is_primary=False, active=True)
        self.assertEqual(estimasi_kunjungan(self.visit_b)['catatan'], 'Diagnosis utama belum diisi')
        self.diagnosis('J18.9')
        hasil = estimasi_kunjungan(self.visit_b)
        self.assertFalse(hasil['tersedia'])
        self.assertEqual(hasil['catatan'], 'Belum ada aturan pemetaan yang cocok')
        self.assertIsNone(hasil['tarif_cbg'])
        self.assertContains(self.buka(self.dpjp_b), 'Belum ada aturan pemetaan yang cocok')

    def test_diagnosis_utama_teks_bebas_tanpa_kode_punya_catatan_sendiri(self):
        self.paket()
        for kode in ('', '   '):
            DiagnosisKunjungan.objects.filter(kunjungan=self.visit_b).delete()
            self.diagnosis(kode)
            hasil = estimasi_kunjungan(self.visit_b)
            self.assertFalse(hasil['tersedia'])
            self.assertEqual(hasil['catatan'], 'Kode ICD-10 diagnosis utama belum diisi')
            self.assertIsNone(hasil['tarif_cbg'])
        self.assertContains(self.buka(self.dpjp_b), 'Kode ICD-10 diagnosis utama belum diisi')

    def test_selisih_tarif_cbg_dikurangi_total_rs(self):
        self.paket(icd9_awalan='4701')
        self.diagnosis()
        self.tagihan()
        master = TindakanPoliMaster.objects.get_or_create(
            kode='tindakan-uji-cbg', defaults={'nama': 'Tindakan uji', 'perawat_peran': 'ASISTENSI'})[0]
        icd9 = MasterIcd9.objects.get_or_create(kode='47.01', defaults={'nama': 'Prosedur uji'})[0]
        TindakanBedahPoli.objects.create(
            kunjungan=self.visit_b, permintaan_id=uuid.uuid4(), master=master, icd9=icd9,
            pelaksana='DPJP', dicatat_oleh=self.dpjp_b)
        hasil = estimasi_kunjungan(self.visit_b)
        self.assertTrue(hasil['tersedia'])
        self.assertEqual(hasil['tarif_cbg'], Decimal('5000000.00'))
        self.assertEqual(hasil['total_rs'], Decimal('2500000.00'))
        self.assertEqual(hasil['selisih'], Decimal('2500000.00'))
        self.assertEqual(hasil['paket'].kode, 'CBG-UJI-9')

    def test_kode_diagnosis_diambil_dari_master_icd10_bila_ada(self):
        self.paket()
        master = MasterIcd10.objects.get_or_create(kode='K40.9', defaults={'nama': 'Hernia uji'})[0]
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, icd10=master, kode='', nama='Hernia uji', mode='MASTER',
            ranah='MEDIS', is_primary=True, active=True)
        self.assertTrue(estimasi_kunjungan(self.visit_b)['tersedia'])

    def test_total_rs_nol_tanpa_tagihan(self):
        self.assertEqual(estimasi_kunjungan(self.visit_b)['total_rs'], Decimal('0'))

    def test_panel_hanya_untuk_penjamin_bpjs(self):
        self.paket()
        self.diagnosis()
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(penjamin='UMUM')
        res = self.buka(self.dpjp_b)
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, 'data-poli-estimasi-cbg')
        self.assertNotContains(res, LABEL)

    def test_estimasi_tidak_masuk_pdf_dan_tidak_membuat_billing_item(self):
        self.paket(tarif='7654321')
        self.diagnosis()
        self.tagihan()
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS Contoh Uji Bedah', alamat='Jl. Contoh No. 1',
                                         kota='Kota Uji', telepon='021-000000')
        # Cito + rawat inap membuka disposisi, pengantar rawat inap, dan asesmen pra-bedah.
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP')
        self.simpan10({**LANGKAH10, 'kondisi_akhir_bedah': 'MEMBURUK_IGD',
                       'respons_tindakan_bedah': 'PERLU_INTERVENSI', 'disposisi_bedah': 'RAWAT_INAP'})
        sebelum = BillingItem.objects.count()
        self.assertContains(self.buka(self.dpjp_b), 'data-estimasi="tarif_cbg"')
        self.assertEqual(BillingItem.objects.count(), sebelum)
        from pasien.tests_bedah_dokumen import teks
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        self.client.force_login(self.dpjp_b)
        urls = [reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk])]
        for dok in bedah_dokumen.daftar_dokumen(self.visit_b, wf):
            if dok['tersedia']:
                urls.append(dok['url'])
        self.assertGreaterEqual(len(urls), 4, urls)  # RM lengkap + tiga dokumen tersedia
        for url in urls:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200, url)
            # Cetak lama (SPRI/SKDP) berupa halaman HTML, dokumen baru berupa PDF.
            isi = (teks(res.content) if res['Content-Type'] == 'application/pdf'
                   else res.content.decode('utf-8'))
            self.assertNotIn(LABEL, isi, url)
            self.assertNotIn('grouper', isi.lower(), url)
            self.assertNotIn('7654321', isi.replace('.', '').replace(',', ''), url)
        self.assertEqual(BillingItem.objects.count(), sebelum)

    def test_panel_tidak_tampil_di_jantung(self):
        from pasien.tests_poli_workflow import PoliFixture  # noqa: F401
        visit = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-JTG-BPJS', jenis_kunjungan='RAJAL', penjamin='BPJS',
            tanggal_masuk=self.visit_b.tanggal_masuk, unit_kerja=self.unit, poliklinik='POLI-JANTUNG')
        self._assign_dpjp(visit, self.dpjp_user)
        self.paket()
        res = self.buka(self.dpjp_user, visit)
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, 'data-poli-estimasi-cbg')

    def test_klinisi_tanpa_hak_lihat_tagihan_tidak_melihat_angka(self):
        self.paket(tarif='7654321')
        self.diagnosis()
        self.tagihan()
        for user in (self.nurse_b, self.dokter_lain, self.admin_rs):
            res = self.buka(user)
            self.assertEqual(res.status_code, 200, user.username)
            self.assertContains(res, 'data-poli-estimasi-cbg')
            self.assertContains(res, LABEL)
            self.assertContains(res, KALIMAT_TERBATAS)
            for terlarang in ('CBG-UJI-9', 'Paket hernia uji', '7654321', '2500000', 'data-estimasi='):
                self.assertNotContains(res, terlarang, msg_prefix=user.username)

    def test_peran_terbatas_tidak_menghitung_estimasi(self):
        self.paket()
        self.diagnosis()
        self.client.force_login(self.nurse_b)
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 10})
        tabel_cbg = (PaketInaCbg._meta.db_table, AturanPemetaanCbg._meta.db_table)
        self.assertFalse([q for q in ctx.captured_queries if any(t in q['sql'] for t in tabel_cbg)])

    def test_dpjp_dan_kasir_melihat_angka(self):
        self.paket()
        self.diagnosis()
        self.tagihan()
        for user in (self.dpjp_b, self.kasir):
            res = self.buka(user)
            self.assertEqual(res.status_code, 200, user.username)
            self.assertContains(res, 'CBG-UJI-9')
            self.assertContains(res, 'Paket hernia uji')
            self.assertContains(res, LABEL)
            self.assertContains(res, '5000000', msg_prefix=user.username)
            self.assertContains(res, '2500000')
            self.assertNotContains(res, KALIMAT_TERBATAS)
        self.assertContains(res, 'data-estimasi="selisih">Rp 2500000<')

    def test_jumlah_query_konstan(self):
        self.paket()
        self.diagnosis()
        self.tagihan()
        with CaptureQueriesContext(connection) as sedikit:
            estimasi_kunjungan(self.visit_b)
        for i in range(5):
            BillingItem.objects.create(kunjungan=self.visit_b, kategori='TINDAKAN', nama_item=f'Item {i}',
                                       kuantitas=Decimal('1'), harga_satuan=Decimal('1000'))
        with CaptureQueriesContext(connection) as banyak:
            estimasi_kunjungan(self.visit_b)
        self.assertEqual(len(sedikit), len(banyak))
        self.assertLessEqual(len(banyak), 6)
