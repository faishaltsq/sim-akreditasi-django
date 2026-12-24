"""Tes Lembar RK-UNIT, laporan triwulan, dan ekspor .xlsx program kerja."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from openpyxl import load_workbook

from akreditasi.proker_models import (
    ItemRAB, KegiatanProker, MasalahUnit, PelaksanaanKegiatan, ProgramKerja,
    RencanaTindakLanjut,
)
from akreditasi.proker_services.alur import jalankan_aksi
from akreditasi.proker_services.dokumen import (
    Paragraf, Tabel, TandaTangan, susun_laporan_triwulan, susun_lembar_rk_unit,
)
from akreditasi.proker_services.ekspor_xlsx import rab_xlsx, renop_xlsx
from akreditasi.proker_services.program import buat_program
from akreditasi.proker_services.render_docx import render_docx
from akreditasi.proker_services.render_pdf import render_pdf
from akreditasi.risiko_models import CatatanIndikator
from akreditasi.tests_proker_dokumen import Dasar
from akreditasi.tests_utils import make_unit, make_user

BLOK_A = 'BLOK A — DATA TERVALIDASI & REKAP INSIDEN OTOMATIS'
BLOK_B = 'BLOK B — PRIORITAS MASALAH (USG OTOMATIS) & PENETAPAN IMUT'
BLOK_C = 'BLOK C — KEGIATAN UNIT, JADWAL 12 BULAN & OPSI ANGGARAN'
LAMPIRAN = 'Lampiran Matriks Unit'
MB = 1024 * 1024


def pada(hari):
    """Bekukan "hari ini" semua layanan (semuanya memakai ``timezone.localdate``)."""
    return mock.patch('django.utils.timezone.localdate', lambda *a, **k: hari)


class DasarUnit(Dasar):
    def setUp(self):
        super().setUp()
        self.l4 = make_unit('K84-BGS', 'Bangsal Melati', level=4, jenjang_proker=4,
                            induk_proker=self.l3)
        self.k4 = make_user('k84_k4', 'KEPALA_UNIT', unit=self.l4)
        self.rk = buat_program(self.l4, 2027, self.admin)

    def kegiatan(self, program=None, urutan=1, rincian='Audit harian', jadwal=(1, 2, 3), **isi):
        return KegiatanProker.objects.create(
            program=program or self.rk, urutan=urutan, rincian=rincian,
            jadwal_bulan=list(jadwal), **isi)

    def item(self, kegiatan, uraian='Tablet', volume=3, harga=150000, **isi):
        return ItemRAB.objects.create(
            kegiatan=kegiatan, uraian=uraian, volume=volume, satuan='unit', harga_satuan=harga,
            **isi)

    def bagian(self, dok, judul):
        return next(b for b in dok.bagian if b.judul == judul)


class LembarRkUnitTests(DasarUnit):
    def test_lembar_rk_unit_tiga_blok_dan_lampiran(self):
        masalah = MasalahUnit.objects.create(
            program=self.rk, judul='Asesmen terlambat', u=5, s=5, g=4)
        masalah.ep_terkait.add(self.ep('PP 1.1'))
        imut = self.imut('IMU-L4')
        imut.program = self.rk
        imut.save()
        self.item(self.kegiatan(program_indikator=imut, pj_teks='Kepala Bangsal'))

        dok = susun_lembar_rk_unit(self.rk)

        judul = [b.judul for b in dok.bagian]
        self.assertEqual(
            [j for j in judul if j.startswith(('BLOK', 'Lampiran'))],
            [BLOK_A, BLOK_B, BLOK_C, LAMPIRAN])
        self.assertEqual(dok.judul, 'Lembar Rencana Kerja Unit Bangsal Melati Tahun 2027')
        self.assertEqual(dok.kop['tanda'], 'DRAF - belum ditetapkan')
        usg = self.tabel(self.bagian(dok, BLOK_B), 'Skor USG')
        self.assertEqual(usg.baris, [['1', 'Asesmen terlambat', '5', '5', '4', '14', 'PP 1.1']])
        imutu = self.tabel(self.bagian(dok, BLOK_B), 'Jenis IMUT', 'TW IV')
        self.assertEqual(imutu.baris[0][0], 'IMP-Unit')
        blok_c = self.teks(self.bagian(dok, BLOK_C))
        self.assertIn('Kepala Bangsal', blok_c)
        self.assertIn('Usulan RAB Unit: Rp 450.000', blok_c)
        lampiran = self.bagian(dok, LAMPIRAN)
        self.assertEqual(self.tabel(lampiran, 'EP STARKES').baris[0][1], 'Audit harian')
        self.assertEqual(self.tabel(lampiran, 'Jan', 'Des').baris[0][2:5], ['X', 'X', 'X'])
        self.assertIn('Tablet', self.teks(lampiran))

    def test_lembar_kosong_belum_diisi_dan_tanpa_biaya(self):
        dok = susun_lembar_rk_unit(self.rk)
        for judul in (BLOK_B, BLOK_C, LAMPIRAN):
            self.assertIn(Paragraf('Belum diisi'), self.bagian(dok, judul).blok, judul)
        self.kegiatan()
        teks = self.teks(self.bagian(susun_lembar_rk_unit(self.rk), BLOK_C))
        self.assertIn('Opsi Anggaran: Tanpa Biaya Tambahan (Rutin)', teks)

    def test_lembar_hanya_untuk_rk_unit(self):
        with self.assertRaises(ValueError):
            susun_lembar_rk_unit(self.program)

    def test_lembar_tanpa_uraian_insiden_dan_id(self):
        insiden = self.insiden(grading='KUNING')
        insiden.unit = self.l4
        insiden.save()
        RencanaTindakLanjut.objects.create(
            program=self.rk, pemicu='INSIDEN_KUNING_MERAH', insiden=insiden, tahun=2026, bulan=3,
            akar_masalah=['Lantai licin'], rtl_capa='Pasang tanda', pj='Karu')
        dok = susun_lembar_rk_unit(self.rk)
        teks = self.semua_teks(dok)
        self.assertIn('Insiden KNC, 5 Maret 2026, grading Kuning', teks)
        self.assertIn('Pasang tanda', teks)
        for bocor in ('RAHASIA', 'RM-000123', f'#{insiden.pk}'):
            self.assertNotIn(bocor, teks)

    def tanda(self, dok):
        return [b for bagian in dok.bagian for b in bagian.blok if isinstance(b, TandaTangan)]

    @mock.patch('akreditasi.proker_services.alur.PEMERIKSA_AJUKAN', [])
    def test_tanda_tangan_dari_jejak_termasuk_penetapan_berjenjang(self):
        jalankan_aksi(self.rk, 'AJUKAN', self.k4)
        jalankan_aksi(self.rk, 'KEMBALIKAN', self.k3, 'Perbaiki jadwal kegiatan')
        jalankan_aksi(self.rk, 'AJUKAN', self.k4)
        penyusun, reviewer, direktur = self.tanda(susun_lembar_rk_unit(self.rk))
        self.assertEqual(
            (penyusun.peran, reviewer.peran, direktur.peran),
            ('Penyusun', 'Reviewer Instalasi', 'Direktur Utama'))
        self.assertEqual(penyusun.nama, 'k84_k4')
        self.assertEqual((reviewer.nama, reviewer.tanggal, direktur.nama), ('', '', ''))

        jalankan_aksi(self.rk, 'SETUJUI', self.k3)
        inst = self.program
        ProgramKerja.objects.filter(pk=self.rk.pk).update(induk=inst)
        jalankan_aksi(inst, 'AJUKAN', self.k3)
        jalankan_aksi(inst, 'TERUSKAN', self.k2)
        jalankan_aksi(inst, 'TETAPKAN', self.k1)
        self.rk.refresh_from_db()
        self.k3.username = 'ganti_nama'
        self.k3.save()

        dok = susun_lembar_rk_unit(self.rk)
        penyusun, reviewer, direktur = self.tanda(dok)
        self.assertEqual((reviewer.nama, direktur.nama), ('k81_k3', 'k81_k1'))
        self.assertTrue(reviewer.tanggal and direktur.tanggal)
        self.assertEqual(dok.kop['tanda'], '')

    def test_capaian_tervalidasi_dan_rekap_insiden(self):
        imut = self.imut('IMU-VAL', status='DISETUJUI')
        imut.program = self.rk
        imut.save()
        CatatanIndikator.objects.create(
            indikator=imut.indikator, tahun=2026, bulan=1, nilai_numerator=79,
            nilai_denominator=100)
        with pada(date(2027, 1, 10)):
            a = self.bagian(susun_lembar_rk_unit(self.rk), BLOK_A)
        baris = self.tabel(a, 'Status Validasi (bulan)').baris[0]
        self.assertEqual(baris[1], '79%')
        self.assertIn('1 belum selesai divalidasi', baris[3])
        self.assertIn('Rekapitulasi insiden', self.teks(a))


class LaporanTriwulanTests(DasarUnit):
    def setUp(self):
        super().setUp()
        pi = self.imut('IMU-TW', target=90)
        pi.program = self.rk
        pi.save()
        self.indikator = pi.indikator
        for bulan, num in ((1, 100), (2, 50), (4, 10)):
            CatatanIndikator.objects.create(
                indikator=self.indikator, tahun=2027, bulan=bulan, nilai_numerator=num,
                nilai_denominator=100)

    def test_laporan_triwulan_lampu_dan_rtl(self):
        k = self.kegiatan(jadwal=(1, 2, 3, 4))
        PelaksanaanKegiatan.objects.create(
            kegiatan=k, bulan=1, status='DILAKUKAN', tanggal=date(2027, 1, 20))
        PelaksanaanKegiatan.objects.create(
            kegiatan=k, bulan=2, status='TIDAK_DILAKUKAN', alasan='Petugas cuti')
        RencanaTindakLanjut.objects.create(
            program=self.rk, pemicu='MANUAL', indikator=self.indikator, tahun=2027, bulan=2,
            akar_masalah=['Staf baru'], rtl_capa='Latih ulang', pj='Karu', status='PROSES')
        RencanaTindakLanjut.objects.create(
            program=self.rk, pemicu='MANUAL', tahun=2027, bulan=5, rtl_capa='Sesudah triwulan')
        for tanggal in (date(2027, 3, 31), date(2027, 4, 1)):
            insiden = self.insiden(tanggal=tanggal)
            insiden.unit = self.l4
            insiden.save()

        with pada(date(2027, 6, 10)):
            dok = susun_laporan_triwulan(self.rk, 1)

        self.assertEqual(
            dok.judul, 'Laporan Triwulan I Rencana Kerja Unit Bangsal Melati Tahun 2027')
        lampu = self.tabel(self.bagian(dok, 'Capaian Indikator Mutu'), 'TW I')
        self.assertEqual(lampu.kepala, ['Indikator', 'Target TW I', 'Jan', 'Feb', 'Mar', 'TW I'])
        baris = lampu.baris[0]
        self.assertIn('Hijau', baris[2])
        self.assertIn('Merah 55,5%', baris[3])
        self.assertEqual(baris[4], 'Tanpa data')
        self.assertIn('Merah 83,3%', baris[5])
        realisasi = self.bagian(dok, 'Realisasi Kegiatan')
        isi = self.tabel(realisasi, 'Jan', 'Mar').baris[0]
        self.assertIn('Dilakukan', isi[2])
        self.assertEqual(isi[3:5], ['Tidak dilakukan', 'Belum dicatat'])
        self.assertIn('Petugas cuti', self.teks(realisasi))
        self.assertIn('1 dari 3 jadwal', self.teks(realisasi))
        rtl = self.teks(self.bagian(dok, 'Status Rencana Tindak Lanjut'))
        self.assertIn('Latih ulang', rtl)
        self.assertIn('Proses', rtl)
        self.assertNotIn('Sesudah triwulan', rtl)
        rekap = dict(self.tabel(
            self.bagian(dok, 'Rekapitulasi Insiden'), 'Jenis insiden').baris)
        self.assertEqual(rekap['KNC'], '1')

    def test_triwulan_belum_mulai_dan_berjalan(self):
        with pada(date(2027, 2, 15)):
            berjalan = susun_laporan_triwulan(self.rk, 1)
            belum = susun_laporan_triwulan(self.rk, 2)
        self.assertIn('data sampai 15 Februari 2027', self.semua_teks(berjalan))
        for judul in ('Capaian Indikator Mutu', 'Realisasi Kegiatan',
                      'Status Rencana Tindak Lanjut', 'Rekapitulasi Insiden'):
            self.assertEqual(self.bagian(belum, judul).blok, [Paragraf('Belum ada data')], judul)

    def test_triwulan_tidak_sah(self):
        for tw in (0, 5):
            with self.assertRaises(ValueError):
                susun_laporan_triwulan(self.rk, tw)


def buku(isi):
    return load_workbook(BytesIO(isi))


def baris(ws, awalan):
    return next(r for r in ws.iter_rows() if r[0].value == awalan)


class RabXlsxTests(DasarUnit):
    def test_rab_xlsx_total(self):
        self.item(self.kegiatan(), kode_coa='5.1')
        ws = buku(rab_xlsx(self.rk)).active
        self.assertEqual(
            [c.value for c in baris(ws, 'Kegiatan')],
            ['Kegiatan', 'Uraian', 'Volume', 'Satuan', 'Harga Satuan', 'Total', 'Kode COA'])
        total = baris(ws, 'Total')[5]
        self.assertEqual((total.value, total.data_type), (450000, 'n'))
        self.assertIn('#,##0', total.number_format)
        isi = ws[baris(ws, 'Kegiatan')[0].row + 1]
        self.assertEqual(
            [c.value for c in isi], ['1. Audit harian', 'Tablet', 3, 'unit', 150000, 450000, '5.1'])
        self.assertEqual([isi[i].data_type for i in (2, 4, 5)], ['n', 'n', 'n'])
        self.assertEqual(baris(ws, 'Status')[1].value, 'Draf')
        self.assertIn('DRAF - belum ditetapkan', [c.value for r in ws.iter_rows() for c in r])

    def test_xlsx_formula_injection_dinetralkan(self):
        jahat = ['=HYPERLINK("http://x","y")', '+1+1', '-2', '@SUM(A1)', '\tx', '\rx', '#N/A',
                 'a\x00\x07b', 'p' * 40000]
        k = self.kegiatan(rincian='=1+1')
        for teks in jahat:
            self.item(k, uraian=teks)
        for isi, ws in ((rab_xlsx(self.rk), 0), (renop_xlsx(self.rk), 0)):
            for r in buku(isi).worksheets[ws].iter_rows():
                for c in r:
                    self.assertNotIn(c.data_type, ('f', 'e'), c.coordinate)
        ws = buku(rab_xlsx(self.rk)).active
        awal = baris(ws, 'Kegiatan')[0].row + 1
        uraian = [ws.cell(awal + n, 2).value for n in range(len(jahat))]
        for asli, hasil in zip(jahat[:4], uraian):
            self.assertEqual(hasil, "'" + asli)
        self.assertTrue(uraian[4].startswith("'\t"))
        self.assertTrue(uraian[5].startswith("'"))
        self.assertEqual(uraian[6], '#N/A')
        self.assertEqual(uraian[7], 'ab')
        self.assertEqual(len(uraian[8]), 32767)
        self.assertTrue(uraian[8].endswith('...'))

    def test_rab_konsolidasi_sheet_per_unit(self):
        self.item(self.kegiatan(program=self.program), harga=1000)
        self.item(self.kegiatan(), harga=150000)
        kedua = make_unit('K84-B2', 'Bangsal [Anggrek]: Kelas 1/2 dan ruang isolasi bertekanan',
                          level=4, jenjang_proker=4, induk_proker=self.l3)
        tiga = make_unit('K84-B3', 'Bangsal [Anggrek]: Kelas 1/2 dan ruang isolasi bertekanan',
                         level=4, jenjang_proker=4, induk_proker=self.l3)
        buat_program(kedua, 2027, self.admin)
        buat_program(tiga, 2027, self.admin)
        ProgramKerja.objects.filter(pk=self.rk.pk).update(status='DITETAPKAN')

        wb = buku(rab_xlsx(self.program, konsolidasi=True))

        self.assertEqual(wb.sheetnames[0], 'Ringkasan')
        self.assertEqual(len(wb.sheetnames), 1 + 4)
        self.assertIn('Instalasi Rawat Inap', wb.sheetnames)
        self.assertIn('Bangsal Melati', wb.sheetnames)
        for nama in wb.sheetnames:
            self.assertLessEqual(len(nama), 31)
            self.assertFalse(set(nama) & set('[]:*?/\\'), nama)
        ringkas = wb['Ringkasan']
        self.assertEqual(baris(ringkas, 'Bangsal Melati')[3].value, 450000)
        self.assertEqual(baris(ringkas, 'Bangsal Melati')[2].value, 'Ditetapkan')
        for label, nilai in (
                ('Total program unit ini', 3000),
                ('Total unit di bawahnya yang sudah ditetapkan', 450000),
                ('Total unit di bawahnya yang belum ditetapkan', 0),
                ('Total keseluruhan', 453000)):
            sel = baris(ringkas, label)[3]
            self.assertEqual((sel.value, sel.data_type), (nilai, 'n'), label)
        self.assertEqual(baris(wb['Bangsal Melati'], 'Total')[5].value, 450000)

    def test_renop_xlsx_penanda_bulan(self):
        self.kegiatan(jadwal=(1, 12), pj_teks='=Karu')
        ws = buku(renop_xlsx(self.rk)).active
        kepala = baris(ws, 'No')
        self.assertEqual(len(kepala), 15)
        isi = ws[kepala[0].row + 1]
        self.assertEqual([c.value for c in isi][:4], [1, 'Audit harian', 'X', None])
        self.assertEqual(isi[13].value, 'X')
        self.assertEqual(isi[14].value, "'=Karu")


class UkuranDanKueriTests(DasarUnit):
    def _besar(self, awal, *, kegiatan, item, indikator, unit):
        imut = []
        for n in range(indikator):
            pi = self.imut(f'IMU-K{awal}-{n}')
            pi.program = self.rk
            pi.save()
            imut.append(pi)
        daftar = [self.kegiatan(
            urutan=awal * 100 + n, rincian=f'Kegiatan {n} ' * 10, jadwal=range(1, 13),
            program_indikator=imut[n % len(imut)]) for n in range(kegiatan)]
        ItemRAB.objects.bulk_create([ItemRAB(
            kegiatan=daftar[n % len(daftar)], uraian=f'Barang {n}', volume=1, satuan='x',
            harga_satuan=10) for n in range(item)])
        PelaksanaanKegiatan.objects.bulk_create([PelaksanaanKegiatan(
            kegiatan=k, bulan=1, status='DILAKUKAN', tanggal=date(2027, 1, 5)) for k in daftar])
        MasalahUnit.objects.bulk_create([MasalahUnit(
            program=self.rk, judul=f'Masalah {awal}-{n}') for n in range(kegiatan)])
        RencanaTindakLanjut.objects.bulk_create([RencanaTindakLanjut(
            program=self.rk, pemicu='MANUAL', indikator=pi.indikator, tahun=2027, bulan=1,
            rtl_capa='Perbaiki') for pi in imut])
        for n in range(unit):
            anak = make_unit(f'K84-U{awal}-{n}', f'Unit {awal}-{n}', level=4, jenjang_proker=4,
                             induk_proker=self.l3)
            program = ProgramKerja.objects.create(
                jenis='RK_UNIT', unit=anak, tahun=2027, nomor=f'RK84-{awal}-{n}',
                induk=self.program)
            self.item(self.kegiatan(program=program))

    def test_ukuran_dan_jumlah_kueri_tetap(self):
        keluaran = {
            'lembar': lambda: susun_lembar_rk_unit(self.rk),
            'triwulan': lambda: susun_laporan_triwulan(self.rk, 1),
            'rab': lambda: rab_xlsx(self.rk),
            'konsolidasi': lambda: rab_xlsx(self.program, konsolidasi=True),
            'renop': lambda: renop_xlsx(self.rk),
        }
        with pada(date(2027, 6, 10)):
            self._besar(0, kegiatan=1, item=1, indikator=1, unit=1)
            sedikit = {}
            for nama, fn in keluaran.items():
                fn()
                with CaptureQueriesContext(connection) as q:
                    fn()
                sedikit[nama] = len(q)
            self._besar(1, kegiatan=59, item=199, indikator=29, unit=94)
            hasil = {}
            for nama, fn in keluaran.items():
                with CaptureQueriesContext(connection) as q:
                    hasil[nama] = fn()
                self.assertEqual(len(q), sedikit[nama], nama)
            for nama in ('lembar', 'triwulan'):
                for render in (render_pdf, render_docx):
                    self.assertLess(len(render(hasil[nama])), 4 * MB, nama)
        for nama in ('rab', 'konsolidasi', 'renop'):
            self.assertLess(len(hasil[nama]), 4 * MB, nama)
        self.assertEqual(len(buku(hasil['konsolidasi']).sheetnames), 1 + 1 + 96)

    def test_tidak_menulis_data(self):
        self.item(self.kegiatan())
        susun_lembar_rk_unit(self.rk)  # pemanasan baris konfigurasi malas
        with CaptureQueriesContext(connection) as q:
            susun_lembar_rk_unit(self.rk)
            susun_laporan_triwulan(self.rk, 1)
            rab_xlsx(self.rk, konsolidasi=True)
            renop_xlsx(self.rk)
        tulis = [s['sql'] for s in q if s['sql'].split()[0] in ('INSERT', 'UPDATE', 'DELETE')]
        self.assertEqual(tulis, [])
