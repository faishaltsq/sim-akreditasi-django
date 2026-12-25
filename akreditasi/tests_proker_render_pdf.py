"""Tes perender PDF dokumen Program Kerja (``render_pdf``)."""
from io import BytesIO

import pdfplumber
from django.test import SimpleTestCase, TestCase
from reportlab.lib.pagesizes import A4

from akreditasi.models import IndikatorMutu
from akreditasi.proker_models import ItemRAB, KegiatanProker, MasalahUnit, ProgramIndikator
from akreditasi.proker_services.dokumen import (
    BAB_11, BULAN_GANTT, TANDA_DRAF, TANDA_JADWAL, Bagian, Dokumen, Paragraf, Tabel, TandaTangan,
    susun_dokumen,
)
from akreditasi.proker_services.program import buat_program
from akreditasi.proker_services.render_pdf import render_pdf
from akreditasi.tests_utils import make_unit, make_user

NOMOR = 'PRG-INST-K82-2027-01'
BATAS_UKURAN = 4_000_000
NAVY = (0x1E / 255, 0x3A / 255, 0x5F / 255)


def dokumen(*bagian, tanda=TANDA_DRAF):
    kop = {
        'rumah_sakit': 'RS Contoh', 'alamat': 'Jalan Uji 1', 'kontak': '021-000',
        'unit': 'Instalasi Uji', 'tahun': '2027', 'nomor': NOMOR, 'tanda': tanda,
        'dicetak': 'Dicetak 1 Maret 2027 09.00 WIB. Data dibaca pada waktu itu.',
    }
    return Dokumen(judul='Program Kerja Instalasi Uji Tahun 2027', nomor=NOMOR, kop=kop,
                   bagian=list(bagian))


def _mendatar(objek):
    """Bukan huruf miring: cap air diagonal tidak ikut menyela baris teks."""
    return objek['object_type'] != 'char' or abs(objek['matrix'][1]) < 0.01


def halaman(pdf):
    """Teks mendatar tiap halaman."""
    with pdfplumber.open(BytesIO(pdf)) as berkas:
        return [p.filter(_mendatar).extract_text() or '' for p in berkas.pages]


def semua(pdf):
    return '\n'.join(halaman(pdf))


def garis_datar(hal):
    """Posisi tegak garis mendatar pada satu halaman."""
    return sorted({round(g['top'], 1) for g in hal.lines if abs(g['top'] - g['bottom']) < 0.1})


def letak_teks(hal, teks):
    return next((g['top'] for g in hal.filter(_mendatar).extract_text_lines()
                 if teks in g['text']), None)


def isian(n):
    return [Paragraf(f'Baris pengisi {i}.') for i in range(n)]


def gantt(jumlah):
    kepala = ['No', 'Kegiatan', *BULAN_GANTT, 'Penanggung Jawab']
    baris = [[str(i), f'Kegiatan {i}',
              *[TANDA_JADWAL if b in (0, 5, 11) else '' for b in range(12)], 'Kepala Unit']
             for i in range(1, jumlah + 1)]
    lebar = [b / 70 for b in (3, 20, *[3] * 12, 11)]
    return Tabel(kepala, baris, lebar)


class RenderPdfTest(SimpleTestCase):
    def test_pdf_header_dan_non_kosong(self):
        pdf = render_pdf(dokumen(Bagian(BAB_11[1], [Paragraf('Isi pendahuluan.')])))
        self.assertTrue(pdf.startswith(b'%PDF'))
        self.assertGreater(len(pdf), 2000)
        teks = semua(pdf)
        for harus in ('RS Contoh', 'Jalan Uji 1', '021-000',
                      'Program Kerja Instalasi Uji Tahun 2027', BAB_11[1], 'Isi pendahuluan.'):
            self.assertIn(harus, teks)

    def test_teks_berisi_kurung_sudut_tidak_error(self):
        kotor = '<b>x</b> & <script>'
        tabel = Tabel([kotor, 'B'], [[kotor, 'dua\nbaris \u2022 butir \u2265 5 \U0001F600']])
        dok = dokumen(Bagian(kotor, [Paragraf(kotor), tabel, TandaTangan(kotor, kotor, kotor)]))
        dok.kop['rumah_sakit'] = kotor
        teks = semua(render_pdf(dok))
        self.assertGreaterEqual(teks.count('<script>'), 7)
        self.assertIn('butir >= 5', teks)

    def test_dokumen_tanpa_bab_terisi_tetap_render(self):
        dok = dokumen(*[Bagian(j, []) for j in BAB_11[:6]],
                      *[Bagian(j, [Tabel(['No', 'Isi'], [])]) for j in BAB_11[6:]])
        dok.kop.update(alamat='', kontak='')
        teks = semua(render_pdf(dok))
        for judul in BAB_11:
            self.assertIn(judul, teks)

    def test_tabel_panjang_banyak_halaman(self):
        baris = [[str(i), f'Uraian anggaran nomor {i}.'] for i in range(1, 201)]
        lembar = halaman(render_pdf(dokumen(
            Bagian(BAB_11[8], [Tabel(['Nomor', 'Kepala Uraian'], baris, [0.2, 0.8])]))))
        self.assertGreater(len(lembar), 3)
        for isi in lembar:
            self.assertIn('Kepala Uraian', isi)
        teks = '\n'.join(lembar)
        for i in range(1, 201):
            self.assertIn(f'Uraian anggaran nomor {i}.', teks)

    def test_nomor_halaman_nomor_program_dan_draf_di_setiap_halaman(self):
        lembar = halaman(render_pdf(dokumen(Bagian(BAB_11[1], isian(150)))))
        total = len(lembar)
        self.assertGreater(total, 2)
        for ke, isi in enumerate(lembar, 1):
            self.assertIn(f'Halaman {ke} dari {total}', isi)
            self.assertIn(NOMOR, isi)
            self.assertIn(TANDA_DRAF, isi)

    def test_dokumen_final_tanpa_tanda_draf(self):
        teks = semua(render_pdf(dokumen(Bagian(BAB_11[1], isian(80)), tanda='')))
        self.assertNotIn('DRAF', teks)

    def test_sel_lebih_tinggi_dari_halaman_dan_kata_sangat_panjang(self):
        tinggi = '\n'.join(f'{i}. kegiatan ke {i};' for i in range(1, 301))
        kata = 'Z' * 3000
        jadwal = gantt(3)
        jadwal.baris[1][1] = tinggi
        jadwal.baris[2][-1] = kata
        dok = dokumen(Bagian(BAB_11[6], [
            jadwal, Tabel(['A', 'B'], [[tinggi, kata]]), Paragraf(kata), Paragraf(tinggi)]))
        teks = semua(render_pdf(dok))
        self.assertEqual(teks.count('kegiatan ke 300;'), 3)
        self.assertGreaterEqual(teks.count('Z'), 9000)

    def test_kepala_tabel_sekali_per_halaman_dan_baris_tidak_terbelah(self):
        """Baris beberapa baris teks pindah utuh; kepala tabel tidak muncul di tengah halaman."""
        for n in range(1, 10):
            baris = [[str(i), '\n'.join(f'r{i}b{j}' for j in range(n))] for i in range(60)]
            lembar = halaman(render_pdf(dokumen(
                Bagian(BAB_11[6], [Tabel(['Nomor', 'Kepala Uraian'], baris, [0.2, 0.8])]))))
            for isi in lembar:
                self.assertLessEqual(isi.count('Kepala Uraian'), 1, n)
            for i in range(60):
                letak = [isi for isi in lembar if f'r{i}b0' in isi]
                self.assertIn(f'r{i}b{n - 1}', letak[0], (n, i))

    def test_judul_bab_tidak_tertinggal_di_kaki_halaman(self):
        """Judul bab digeser ke setiap posisi halaman; sesudahnya selalu ada isi."""
        isi_bab = {
            'paragraf': [Paragraf('Kalimat panjang sekali. ' * 40)],
            'tabel': [Tabel(['Kepala'], [[f'Sel {i}'] for i in range(60)])],
            'pengantar': [Paragraf('Pengantar:'), Tabel(['Kepala'], [['Sel\n' * 8]] * 3)],
        }
        for nama, blok in isi_bab.items():
            for n in range(20, 48):
                lembar = halaman(render_pdf(dokumen(
                    Bagian('Bab Awal', isian(n)), Bagian('Bab Uji', blok), tanda='')))
                for isi in lembar:
                    garis = [g for g in isi.split('\n')
                             if not g.startswith(NOMOR) and 'Halaman' not in g]
                    for akhir in ('Bab Uji', 'Pengantar:', 'Kepala'):
                        self.assertNotEqual(garis[-1], akhir, f'{nama}, {n} baris pengisi')

    def test_blok_tanda_tangan_tidak_terpotong(self):
        tanda = [TandaTangan(f'Peran{i}', f'Nama{i}', f'{i} Maret 2027') for i in range(1, 5)]
        for n in range(20, 48):
            lembar = halaman(render_pdf(dokumen(
                Bagian('Bab Awal', isian(n)),
                Bagian(BAB_11[11], [Paragraf('Kalimat penutup.'), *tanda]))))
            kunci = ('Peran1', 'Nama4', '4 Maret 2027', BAB_11[11], 'Kalimat penutup.')
            letak = {k: [i for i, isi in enumerate(lembar) if k in isi] for k in kunci}
            self.assertEqual(len({tuple(v) for v in letak.values()}), 1, f'{n}: {letak}')

    def test_tebal_hanya_untuk_pengantar_tabel(self):
        kalimat = 'Kalimat baku sebelum tabel, bukan pengantar.'
        pdf = render_pdf(dokumen(Bagian('Bab', [
            Paragraf('Daftar:'), Paragraf(kalimat), Tabel(['A'], [['b']]),
            Paragraf('Belum diisi'), Tabel(['A'], [['b']])])))
        with pdfplumber.open(BytesIO(pdf)) as berkas:
            garis = {g['text']: g['chars'][0]['fontname']
                     for g in berkas.pages[0].filter(_mendatar).extract_text_lines()}
        self.assertIn('Bold', garis['Daftar:'])
        self.assertNotIn('Bold', garis[kalimat])
        self.assertNotIn('Bold', garis['Belum diisi'])

    def test_tanda_tangan_belum_terjadi_tanpa_nama(self):
        teks = semua(render_pdf(dokumen(
            Bagian(BAB_11[11], [TandaTangan('Penyusun', ''), TandaTangan('Direktur Utama', '')]))))
        self.assertIn('Penyusun Direktur Utama', teks)
        self.assertEqual(teks.count('(.....'), 2)

    def test_gantt_terarsir_navy_dan_sel_kosong_tetap_kosong(self):
        jadwal = gantt(4)
        jadwal.baris[0][1] = TANDA_JADWAL  # nama kegiatan "X" bukan jadwal
        pdf = render_pdf(dokumen(Bagian(BAB_11[7], [jadwal]), tanda=''))
        with pdfplumber.open(BytesIO(pdf)) as berkas:
            navy = [r for p in berkas.pages for r in p.rects
                    if r['fill'] and len(r['non_stroking_color'] or ()) == 3
                    and all(abs(a - b) < 0.01 for a, b in zip(r['non_stroking_color'], NAVY))]
        self.assertEqual(len(navy), 4 * 3)
        self.assertNotIn('-', semua(render_pdf(dokumen(
            Bagian('Bab', [Tabel(['A', 'B'], [['', 'isi']])]), tanda=''))).replace(NOMOR, '')
            .replace('021-000', ''))

    def test_orientasi(self):
        dok = dokumen(Bagian(BAB_11[1], isian(2)))
        for orientasi, ukuran in (('portrait', A4), ('landscape', A4[::-1])):
            with pdfplumber.open(BytesIO(render_pdf(dok, orientasi))) as berkas:
                self.assertAlmostEqual(berkas.pages[0].width, ukuran[0], places=1)
        with self.assertRaises(KeyError):
            render_pdf(dok, 'miring')


class BarisUtuhTest(SimpleTestCase):
    def _lembar(self, pdf):
        berkas = pdfplumber.open(BytesIO(pdf))
        self.addCleanup(berkas.close)
        return berkas.pages

    def test_baris_yang_muat_satu_halaman_tidak_dipotong(self):
        sel = '\n'.join(f'b{i:02};' for i in range(17))  # sekitar 60 mm
        for n in range(20, 48):
            pdf = render_pdf(dokumen(
                Bagian('Bab Awal', isian(n)),
                Bagian('Bab Uji', [Tabel(['No', 'Isi'], [['1', sel]], [0.2, 0.8])]), tanda=''))
            self.assertNotIn('lanjutan', semua(pdf))
            kena = [h for h in self._lembar(pdf) if letak_teks(h, 'b00;') is not None]
            self.assertEqual(len(kena), 1, n)
            atas, bawah = letak_teks(kena[0], 'b00;'), letak_teks(kena[0], 'b16;')
            self.assertIsNotNone(bawah, n)
            self.assertFalse([y for y in garis_datar(kena[0]) if atas < y < bawah], n)

    def test_baris_lebih_tinggi_dari_halaman_bersambung(self):
        sel = '\n'.join(f'b{i:03};' for i in range(150))
        pdf = render_pdf(dokumen(Bagian('Bab Uji', [
            Tabel(['No', 'Isi'], [['7', sel]], [1 / 23, 22 / 23])]), tanda=''))
        teks = semua(pdf)
        for i in range(150):
            self.assertEqual(teks.count(f'b{i:03};'), 1, i)
        # Halaman kop bisa tanpa baris: potongan pertama setinggi satu halaman penuh.
        lembar = [h for h in self._lembar(pdf) if letak_teks(h, ';') is not None]
        self.assertGreater(len(lembar), 2)
        for nomor, hal in enumerate(lembar):
            baris = [g for g in hal.extract_text_lines() if ';' in g['text']]
            atas, bawah = baris[0]['top'], baris[-1]['top']
            self.assertFalse([y for y in garis_datar(hal) if atas < y < bawah], nomor)
            if nomor:
                isi = hal.extract_text()
                self.assertIn('(lanjutan)', isi)
                self.assertRegex(isi, r'(?m)^7 b\d{3};')
                # Tidak ada baris kosong di awal potongan.
                self.assertLess(atas - letak_teks(hal, 'Isi'), 20)

    def test_gantt_baris_bersambung_diarsir_sekali_per_bulan(self):
        jadwal = gantt(1)
        jadwal.baris[0][1] = '\n'.join(f'langkah {i};' for i in range(150))
        pdf = render_pdf(dokumen(Bagian(BAB_11[7], [jadwal]), tanda=''))
        lembar = self._lembar(pdf)
        self.assertGreater(len(lembar), 2)
        navy = [r for h in lembar for r in h.rects
                if r['fill'] and len(r['non_stroking_color'] or ()) == 3
                and all(abs(a - b) < 0.01 for a, b in zip(r['non_stroking_color'], NAVY))]
        self.assertEqual(len(navy), 3)

    def test_judul_pengantar_kepala_dan_baris_pertama_sehalaman(self):
        sel = '\n'.join(f'b{i:02};' for i in range(12))
        for n in range(1, 50):
            lembar = halaman(render_pdf(dokumen(
                Bagian('Bab Awal', isian(n)),
                Bagian('Bab Uji', [Paragraf('Pengantar:'),
                                   Tabel(['Kepala'], [[sel], ['lain']])]), tanda='')))
            kunci = ('Bab Uji', 'Pengantar:', 'Kepala', 'b00;', 'b11;')
            letak = {tuple(i for i, isi in enumerate(lembar) if k in isi) for k in kunci}
            self.assertEqual(len(letak), 1, f'{n}: {letak}')

    def test_bab_xi_pendek_tetap_di_halaman_yang_masih_cukup(self):
        tanda = [TandaTangan(f'Peran{i}', f'Nama{i}', f'{i} Maret 2027') for i in range(1, 5)]
        for n in (1, 10, 20):
            lembar = halaman(render_pdf(dokumen(
                Bagian('Bab Awal', isian(n)),
                Bagian(BAB_11[11], [Paragraf('Kalimat penutup.'), *tanda]))))
            self.assertEqual(len(lembar), 1, n)

    def test_tanda_tangan_utuh_sesudah_penutup_banyak_baris(self):
        tanda = [TandaTangan(f'Peran{i}', f'Nama{i}', f'{i} Maret 2027') for i in range(1, 5)]
        penutup = Paragraf('\n'.join(f'butir {i}' for i in range(45)))
        for n in range(1, 50):
            lembar = halaman(render_pdf(dokumen(
                Bagian('Bab Awal', isian(n)), Bagian(BAB_11[11], [penutup, *tanda]))))
            letak = {tuple(i for i, isi in enumerate(lembar) if k in isi)
                     for k in ('Peran1', 'Nama4', '4 Maret 2027')}
            self.assertEqual(len(letak), 1, f'{n}: {letak}')


class StrukturPdfTest(SimpleTestCase):
    def test_tabel_salah_bentuk_ditolak_dengan_jelas(self):
        salah = [
            Tabel(['A', 'B'], [['x']]), Tabel(['A'], [['x', 'hilang']]),
            Tabel(['A', 'B'], [], [1.0]), Tabel([], []),
            Tabel(['A', 'B'], [], rata=['kiri']), Tabel(['A'], [], rata=['tengah']),
        ]
        for tabel in salah:
            with self.assertRaisesRegex(ValueError, 'Tabel', msg=tabel):
                render_pdf(dokumen(Bagian('Bab', [tabel])))

    def test_nama_dan_kepala_sangat_panjang_tetap_tercetak(self):
        nama, kepala = 'Nama ' * 2000, 'Judul ' * 2000
        teks = semua(render_pdf(dokumen(
            Bagian('Bab', [Tabel([kepala, 'B'], [['isi', 'dua']], [0.1, 0.9])]),
            Bagian(BAB_11[11], [TandaTangan('Penyusun', nama), TandaTangan('Direktur', '')]))))
        self.assertGreaterEqual(teks.count('Nama'), 2000)
        self.assertGreaterEqual(teks.count('Judul'), 2000)

    def test_kolom_rata_kanan(self):
        tabel = Tabel(['Uraian', 'Jumlah'], [['a', 'Rp 1'], ['b', 'Rp 1.000.000']],
                      rata=['kiri', 'kanan'])
        with pdfplumber.open(BytesIO(render_pdf(dokumen(Bagian('Bab', [tabel]), tanda='')))) as f:
            ujung = [g['x1'] for g in f.pages[0].extract_text_lines() if 'Rp' in g['text']]
        self.assertEqual(len(ujung), 2)
        self.assertAlmostEqual(*ujung, places=1)

    def test_tabel_bulan_di_halaman_mendatar_lalu_tegak_lagi(self):
        pdf = render_pdf(dokumen(
            Bagian('Bab Awal', isian(2)), Bagian(BAB_11[7], [gantt(3)]),
            Bagian('Bab Akhir', isian(2)), tanda=''))
        with pdfplumber.open(BytesIO(pdf)) as berkas:
            self.assertEqual([p.width > p.height for p in berkas.pages], [False, True, False])
            mendatar = berkas.pages[1]
            self.assertIn(BAB_11[7], mendatar.extract_text())
            kecil = [c['size'] for c in mendatar.chars
                     if c['text'].strip() and c['top'] < mendatar.height - 40]
            self.assertGreaterEqual(min(kecil), 7.5)


def program_besar():
    """60 kegiatan, 30 indikator, 200 item RAB, 95 unit turunan (dipakai tes docx)."""
    direksi = make_unit('K82-RS', 'Direktorat', level=1, jenjang_proker=1)
    bidang = make_unit('K82-BID', 'Bidang Yanmed', level=2, jenjang_proker=2,
                       induk_proker=direksi)
    instalasi = make_unit('K82-IRIN', 'Instalasi Rawat Inap', level=3, jenjang_proker=3,
                          induk_proker=bidang)
    for i in range(95):
        make_unit(f'K82-R{i}', f'Ruang {i}', level=4, jenjang_proker=4,
                  induk_proker=instalasi)
    program = buat_program(instalasi, 2027, make_user('k82_adm', 'ADMIN_RS'))
    indikator = [
        ProgramIndikator.objects.create(
            program=program, status_penetapan='DISETUJUI',
            indikator=IndikatorMutu.objects.create(
                nama_indikator=f'Indikator mutu pelayanan ke {i}', kode_indikator=f'K82-{i:02}',
                unit=instalasi, jenis='IMU', target_nilai=90))
        for i in range(30)]
    kegiatan = [
        KegiatanProker.objects.create(
            program=program, urutan=i, kelompok='MUTU' if i % 2 else 'DIKLAT',
            rincian=f'Kegiatan peningkatan mutu ke {i} ' * 5, mitigasi='Mitigasi risiko ' * 5,
            program_indikator=indikator[i % 30], jadwal_bulan=[1, 4, 7, 10])
        for i in range(1, 61)]
    for i in range(200):
        ItemRAB.objects.create(
            kegiatan=kegiatan[i % 60], uraian=f'Belanja bahan habis pakai {i}', volume=2,
            satuan='paket', harga_satuan=150000)
    MasalahUnit.objects.create(program=program, judul='Masalah uji')
    return program


class RenderPdfProgramBesarTest(TestCase):
    def test_program_besar_di_bawah_batas_ukuran(self):
        program = program_besar()
        dok = susun_dokumen(program)
        rab = next(b for bagian in dok.bagian for b in bagian.blok
                   if isinstance(b, Tabel) and 'Harga Satuan' in b.kepala)
        self.assertEqual(
            [j for j, r in zip(rab.kepala, rab.rata) if r == 'kanan'],
            ['Harga Satuan', 'Jumlah'])
        pdf = render_pdf(dok)

        self.assertLess(len(pdf), BATAS_UKURAN)
        teks = semua(pdf)
        self.assertIn('Belanja bahan habis pakai 199', teks)
        self.assertIn(program.nomor, teks)
