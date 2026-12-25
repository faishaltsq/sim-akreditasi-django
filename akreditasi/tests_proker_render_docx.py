"""Tes perender Word dokumen Program Kerja dan TOR (``render_docx``)."""
import ast
import io
import pathlib
import zipfile

from django.test import SimpleTestCase, TestCase
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn

from akreditasi.proker_models import ItemRAB, KegiatanProker, TorKegiatan
from akreditasi.proker_services import render_docx as modul
from akreditasi.proker_services.dokumen import (
    BAB_11, BULAN_GANTT, TANDA_DRAF, TANDA_JADWAL, Bagian, Paragraf, Tabel, TandaTangan,
    susun_dokumen, susun_tor,
)
from akreditasi.proker_services.program import buat_program
from akreditasi.proker_services.render_docx import render_docx, render_tor_docx
from akreditasi.tests_proker_render_pdf import (
    BATAS_UKURAN, NOMOR, dokumen, gantt, isian, program_besar,
)
from akreditasi.tests_utils import make_unit, make_user

TUJUH_ISIAN = (
    'Latar Belakang', 'Tujuan', 'Sasaran', 'Metode', 'Jadwal', 'Biaya (dari RAB)',
    'Penanggung Jawab')


def buka(data):
    return Document(io.BytesIO(data))


def paragraf(doc):
    """Semua paragraf badan, termasuk yang di dalam sel tabel."""
    return [''.join((t.text or '') if t.tag == qn('w:t') else '\n'
                    for t in p.iter(qn('w:t'), qn('w:br')))
            for p in doc.element.body.iter(qn('w:p'))]


def semua(doc):
    return '\n'.join(paragraf(doc))


def heading(doc):
    return [p.text for p in doc.paragraphs if p.style.name == 'Heading 1']


def ada(elemen, tag):
    return next(elemen.iter(qn(tag)), None) is not None


def arsir(sel):
    shd = sel._tc.find(f'{qn("w:tcPr")}/{qn("w:shd")}')
    return None if shd is None else shd.get(qn('w:fill'))


def lebar_grid(tabel):
    return [int(g.get(qn('w:w'))) for g in tabel._tbl.tblGrid.findall(qn('w:gridCol'))]


class RenderDocxTest(SimpleTestCase):
    def test_docx_dapat_dibuka_ulang(self):
        doc = buka(render_docx(dokumen(*[Bagian(j, [Paragraf('isi')]) for j in BAB_11])))
        self.assertEqual(heading(doc), list(BAB_11))
        teks = semua(doc)
        for harus in ('RS Contoh', 'Jalan Uji 1', '021-000', f'Nomor: {NOMOR}',
                      'Program Kerja Instalasi Uji Tahun 2027'):
            self.assertIn(harus, teks)

    def test_tabel_gantt_12_kolom_plus_kolom_pj(self):
        jadwal = gantt(4)
        jadwal.baris[0][1] = TANDA_JADWAL  # nama kegiatan "X" bukan jadwal
        tabel = buka(render_docx(dokumen(Bagian(BAB_11[7], [jadwal])))).tables[0]
        self.assertEqual(
            [s.text for s in tabel.rows[0].cells],
            ['No', 'Kegiatan', *BULAN_GANTT, 'Penanggung Jawab'])
        self.assertEqual(len(lebar_grid(tabel)), 15)
        terarsir = [(y, x) for y, baris in enumerate(tabel.rows)
                    for x, sel in enumerate(baris.cells) if y and arsir(sel)]
        self.assertEqual(terarsir, [(y, x) for y in range(1, 5) for x in (2, 7, 13)])
        self.assertEqual(arsir(tabel.cell(1, 2)), '1E3A5F')
        self.assertEqual(tabel.cell(1, 3).text, '')

    def test_teks_script_tersimpan_sebagai_teks(self):
        kotor = '<b>x</b> & <script>alert(1)</script>'
        tabel = Tabel([kotor, 'B'], [[kotor, 'c']])
        doc = buka(render_docx(dokumen(
            Bagian(kotor, [Paragraf(kotor), tabel, TandaTangan(kotor, kotor, kotor)]))))
        self.assertIn(kotor, [p.text for p in doc.paragraphs])
        self.assertEqual(heading(doc), [kotor])
        self.assertEqual(doc.tables[0].cell(1, 0).text, kotor)
        self.assertEqual(doc.tables[1].cell(1, 0).text, f'( {kotor} )')

    def test_karakter_kontrol_dibuang_dan_baris_baru_menjadi_pemisah_baris(self):
        kotor = 'a\x00b\x0bc\x1f\ud800\ufffe\r\nbaris dua\rbaris tiga\u2028empat \u2265 \U0001F600'
        bersih = 'abc\nbaris dua\nbaris tiga\nempat \u2265 \U0001F600'
        dok = dokumen(Bagian(kotor, [Paragraf(kotor), Tabel([kotor], [[kotor]]),
                                     TandaTangan(kotor, kotor, kotor)]), tanda=kotor)
        dok.judul = kotor
        dok.kop['rumah_sakit'] = dok.kop['nomor'] = dok.nomor = kotor
        doc = buka(render_docx(dok))
        self.assertIn(bersih, [p.text for p in doc.paragraphs])
        sel = doc.tables[0].cell(1, 0)
        self.assertEqual(sel.text, bersih)
        self.assertEqual(len(sel._tc.findall(f'.//{qn("w:br")}')), 3)
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, bersih)

    def test_kepala_tabel_diulang_dan_baris_tidak_terbelah(self):
        baris = [[str(i), f'Uraian {i}'] for i in range(1, 201)]
        tabel = buka(render_docx(dokumen(
            Bagian('Bab', [Tabel(['No', 'Uraian'], baris, [0.2, 0.8])])))).tables[0]
        self.assertEqual(len(tabel.rows), 201)
        for y, row in enumerate(tabel.rows):
            self.assertTrue(ada(row._tr, 'w:cantSplit'), y)
            self.assertEqual(ada(row._tr, 'w:tblHeader'), y == 0, y)
        self.assertEqual(tabel.style.name, 'Table Grid')
        # Kepala yang diulang tidak boleh tertinggal sendirian di kaki halaman.
        self.assertEqual(
            [[s.paragraphs[0].paragraph_format.keep_with_next for s in r.cells]
             for r in list(tabel.rows)[:2]], [[True, True], [None, None]])

    def test_baris_dan_kepala_lebih_tinggi_dari_halaman_boleh_terbelah(self):
        """Word memotong (menghilangkan) isi baris cantSplit yang lebih tinggi dari halaman."""
        tinggi = '\n'.join(f'langkah {i}' for i in range(150))
        tabel = buka(render_docx(dokumen(Bagian('Bab', [
            Tabel([tinggi, 'B'], [['1', tinggi], ['2', 'K' * 9000], ['3', 'pendek']],
                  [0.2, 0.8])])))).tables[0]
        self.assertEqual([ada(r._tr, 'w:cantSplit') for r in tabel.rows],
                         [False, False, False, True])
        self.assertFalse(ada(tabel.rows[0]._tr, 'w:tblHeader'))
        self.assertEqual(tabel.cell(1, 1).text, tinggi)

    def test_judul_bab_dan_pengantar_bersama_isinya(self):
        kalimat = 'Kalimat baku sebelum tabel, bukan pengantar. ' * 4
        doc = buka(render_docx(dokumen(Bagian('Bab', [
            Paragraf('Daftar:'), Paragraf(kalimat), Tabel(['A'], [['b']]),
            Paragraf('Belum diisi'), Tabel(['A'], [['b']]), Tabel(['C'], [['d']])]))))
        cari = {p.text: p for p in doc.paragraphs}
        self.assertTrue(cari['Bab'].style.paragraph_format.keep_with_next)
        self.assertTrue(cari['Daftar:'].paragraph_format.keep_with_next)
        self.assertTrue(cari['Daftar:'].runs[0].bold)
        self.assertFalse(cari[kalimat].runs[0].bold)
        self.assertTrue(cari['Belum diisi'].paragraph_format.keep_with_next)
        self.assertFalse(cari['Belum diisi'].runs[0].bold)
        # Dua tabel berurutan tidak boleh menyatu di Word.
        isi = [e.tag for e in doc.element.body]
        self.assertFalse([1 for a, b in zip(isi, isi[1:]) if a == b == qn('w:tbl')])

    def test_tanda_tangan_satu_tabel_empat_kolom_tidak_terbelah(self):
        tanda = [TandaTangan('Penyusun', 'Nama Satu', '1 Maret 2027'),
                 TandaTangan('Reviewer Instalasi', ''), TandaTangan('Reviewer Bidang', ''),
                 TandaTangan('Direktur Utama', '')]
        doc = buka(render_docx(dokumen(
            Bagian(BAB_11[11], [Paragraf('Kalimat penutup.'), *tanda]))))
        tabel = doc.tables[0]
        self.assertEqual((len(tabel.rows), len(tabel.columns)), (3, 4))
        self.assertEqual([s.text for s in tabel.rows[0].cells], [t.peran for t in tanda])
        self.assertEqual(tabel.cell(1, 0).text, '( Nama Satu )')
        self.assertEqual(tabel.cell(1, 1).text, '(..............................)')
        self.assertEqual(tabel.cell(2, 0).text, '1 Maret 2027')
        self.assertFalse(ada(tabel._tbl, 'w:tblHeader'))
        for row in tabel.rows:
            self.assertTrue(ada(row._tr, 'w:cantSplit'))
        for row in tabel.rows[:-1]:
            for sel in row.cells:
                self.assertTrue(sel.paragraphs[0].paragraph_format.keep_with_next)
        penutup = [p for p in doc.paragraphs if p.text == 'Kalimat penutup.']
        self.assertEqual(len(penutup), 1)
        self.assertTrue(penutup[0].paragraph_format.keep_with_next)

    def test_baris_huruf_besar_di_kolom_sempit_boleh_terbelah(self):
        # Kolom 27 mm (0,15 dari 180 mm): 782 huruf besar lebih tinggi dari setengah halaman.
        teks = ('EVALUASI KEPATUHAN IDENTIFIKASI PASIEN ' * 21)[:782]
        tabel = Tabel(['Uraian', 'Isi'], [[teks, 'pendek'], ['pendek', 'pendek']], [0.15, 0.85])
        baris = buka(render_docx(dokumen(Bagian('Bab', [tabel])))).tables[0].rows
        self.assertFalse(ada(baris[1]._tr, 'w:cantSplit'))
        self.assertTrue(ada(baris[2]._tr, 'w:cantSplit'))

    def test_tanpa_properti_aplikasi_dan_gambar_mini_templat(self):
        nama = zipfile.ZipFile(io.BytesIO(render_docx(dokumen(Bagian('Bab', isian(1)))))).namelist()
        self.assertIn('docProps/core.xml', nama)
        self.assertEqual([n for n in nama if 'app.xml' in n or 'thumbnail' in n], [])

    def test_kolom_rata_kanan_dan_lebar_kolom(self):
        tabel = Tabel(['Uraian', 'Jumlah'], [['a', 'Rp 1']], [0.75, 0.25], ['kiri', 'kanan'])
        doc = buka(render_docx(dokumen(Bagian('Bab', [tabel]))))
        hasil = doc.tables[0]
        self.assertEqual(
            [[s.paragraphs[0].alignment == 2 for s in r.cells] for r in hasil.rows],
            [[False, True], [False, True]])
        seksi = doc.sections[0]
        isi = (seksi.page_width - seksi.left_margin - seksi.right_margin) / 635  # twip
        lebar = lebar_grid(hasil)
        self.assertAlmostEqual(sum(lebar), isi, delta=2)
        self.assertAlmostEqual(lebar[0] / sum(lebar), 0.75, places=2)
        self.assertEqual(
            [int(s._tc.tcPr.find(qn('w:tcW')).get(qn('w:w'))) for s in hasil.rows[1].cells], lebar)
        self.assertFalse(hasil.autofit)

    def test_tabel_bulan_di_seksi_mendatar_lalu_tegak_lagi(self):
        doc = buka(render_docx(dokumen(
            Bagian('Bab Awal', isian(2)), Bagian(BAB_11[7], [gantt(3)]),
            Bagian('Bab Akhir', isian(2)))))
        self.assertEqual(
            [(s.orientation, s.page_width > s.page_height) for s in doc.sections],
            [(WD_ORIENT.PORTRAIT, False), (WD_ORIENT.LANDSCAPE, True),
             (WD_ORIENT.PORTRAIT, False)])
        self.assertAlmostEqual(doc.sections[0].page_width.mm, 210, delta=0.5)
        self.assertAlmostEqual(sum(lebar_grid(doc.tables[0])) / 1440 * 25.4, 267, delta=1)
        # Pemisah seksi menempel pada paragraf terakhir; sesudah tabel terpaksa paragraf kosong,
        # dibuat 1 pt agar tidak menjadi halaman kosong.
        kosong = [p for p in doc.paragraphs if not p.text]
        self.assertEqual([p.style.font.size.pt for p in kosong], [1])
        # Kepala dan kaki halaman seksi berikutnya mengikuti yang pertama.
        for s in list(doc.sections)[1:]:
            self.assertTrue(s.header.is_linked_to_previous)
            self.assertTrue(s.footer.is_linked_to_previous)

    def test_nomor_halaman_dan_tanda_draf_di_kepala_halaman(self):
        seksi = buka(render_docx(dokumen(Bagian('Bab', isian(1))))).sections[0]
        self.assertEqual(seksi.header.paragraphs[0].text, TANDA_DRAF)
        kaki = seksi.footer._element
        self.assertEqual([t.text.strip() for t in kaki.iter(qn('w:instrText'))],
                         ['PAGE', 'NUMPAGES'])
        self.assertEqual([c.get(qn('w:fldCharType')) for c in kaki.iter(qn('w:fldChar'))],
                         ['begin', 'separate', 'end'] * 2)
        self.assertEqual([p.text for p in seksi.footer.paragraphs], [
            f'{NOMOR} | Halaman 1 dari 1',
            'Dicetak 1 Maret 2027 09.00 WIB. Data dibaca pada waktu itu.'])

    def test_dokumen_final_tanpa_tanda_draf(self):
        doc = buka(render_docx(dokumen(Bagian('Bab', isian(1)), tanda='')))
        kepala = ''.join(p.text for p in doc.sections[0].header.paragraphs)
        self.assertNotIn('DRAF', kepala + semua(doc))

    def test_properti_berkas_tanpa_akun_dan_nilai_bawaan(self):
        dok = dokumen()
        dok.judul = 'Judul ' * 100
        inti = buka(render_docx(dok)).core_properties
        self.assertEqual(inti.title, dok.judul[:255])
        for nilai in (inti.author, inti.last_modified_by, inti.comments, inti.subject,
                      inti.keywords, inti.category):
            self.assertEqual(nilai, '')
        self.assertGreaterEqual(inti.created.year, 2026)

    def test_tabel_salah_bentuk_ditolak_dengan_jelas(self):
        salah = [
            Tabel(['A', 'B'], [['x']]), Tabel(['A'], [['x', 'hilang']]),
            Tabel(['A', 'B'], [], [1.0]), Tabel([], []),
            Tabel(['A', 'B'], [], rata=['kiri']), Tabel(['A'], [], rata=['tengah']),
        ]
        for tabel in salah:
            with self.assertRaisesRegex(ValueError, 'Tabel', msg=tabel):
                render_docx(dokumen(Bagian('Bab', [tabel])))

    def test_docx_dan_lxml_tidak_diimpor_di_tingkat_modul(self):
        pohon = ast.parse(pathlib.Path(modul.__file__).read_text(encoding='utf-8'))
        nama = [a.name for n in pohon.body if isinstance(n, ast.Import) for a in n.names]
        nama += [n.module for n in pohon.body if isinstance(n, ast.ImportFrom)]
        self.assertFalse([n for n in nama if n.split('.')[0] in ('docx', 'lxml')])


class TorDocxTest(TestCase):
    def setUp(self):
        self.unit = make_unit('K83-IRIN', 'Instalasi Rawat Inap', level=3, jenjang_proker=3)
        self.program = buat_program(self.unit, 2027, make_user('k83_adm', 'ADMIN_RS'))
        self.kegiatan = KegiatanProker.objects.create(
            program=self.program, urutan=2, rincian='Pelatihan <hand hygiene>')

    def bagian(self, doc):
        """``{judul heading: teks di bawahnya}``."""
        hasil, kini = {}, None
        for elemen in doc.element.body:
            gaya = elemen.find(f'{qn("w:pPr")}/{qn("w:pStyle")}')
            teks = ''.join(t.text for t in elemen.iter(qn('w:t')))
            if gaya is not None and gaya.get(qn('w:val')) == 'Heading1':
                kini = hasil.setdefault(teks, [])
            elif kini is not None and teks:
                kini.append(teks)
        return {k: '\n'.join(v) for k, v in hasil.items()}

    def test_render_tor_docx_memuat_7_isian(self):
        TorKegiatan.objects.create(
            kegiatan=self.kegiatan, latar_belakang='Isi latar', tujuan='Isi tujuan',
            sasaran='Isi sasaran', metode='Isi metode', jadwal_teks='Maret\nSeptember',
            pj='Kepala Ruang')
        ItemRAB.objects.create(
            kegiatan=self.kegiatan, uraian='Konsumsi', volume=2, satuan='paket',
            harga_satuan=150000)
        doc = buka(render_tor_docx(self.kegiatan))
        isi = self.bagian(doc)
        self.assertEqual(heading(doc), ['Kegiatan', *TUJUH_ISIAN])
        self.assertEqual(isi['Kegiatan'], 'Pelatihan <hand hygiene>')
        for judul, harus in zip(TUJUH_ISIAN, (
                'Isi latar', 'Isi tujuan', 'Isi sasaran', 'Isi metode', 'Maret', 'Konsumsi',
                'Kepala Ruang')):
            self.assertIn(harus, isi[judul], judul)
        self.assertEqual(
            [[s.text for s in r.cells] for r in doc.tables[0].rows][1:],
            [['Konsumsi', '2', 'paket', 'Rp 150.000', 'Rp 300.000', '-'],
             ['Total biaya', '', '', '', 'Rp 300.000', '']])
        self.assertIn(self.program.nomor, semua(doc))
        self.assertIn('Kerangka Acuan (TOR) Kegiatan 2', semua(doc))

    def test_tor_kosong_belum_diisi_dan_draf(self):
        doc = buka(render_tor_docx(self.kegiatan))
        isi = self.bagian(doc)
        for judul in TUJUH_ISIAN:
            self.assertEqual(isi[judul], 'Belum diisi', judul)
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, TANDA_DRAF)
        self.assertFalse(TorKegiatan.objects.exists())

    def test_tanpa_biaya_dan_program_ditetapkan_tanpa_draf(self):
        self.kegiatan.tanpa_biaya = True
        self.kegiatan.save()
        self.program.status = 'DITETAPKAN'
        self.program.save()
        dok = susun_tor(self.kegiatan)
        self.assertEqual(dok.kop['tanda'], '')
        biaya = next(b for b in dok.bagian if b.judul == 'Biaya (dari RAB)')
        self.assertEqual(biaya.blok, [Paragraf('Tanpa biaya')])

    def test_perender_tidak_menjalankan_kueri(self):
        for dok in (susun_tor(self.kegiatan), susun_dokumen(self.program)):
            with self.assertNumQueries(0):
                render_docx(dok)


class RenderDocxProgramBesarTest(TestCase):
    def test_program_besar_di_bawah_batas_ukuran(self):
        program = program_besar()
        dok = susun_dokumen(program)
        data = render_docx(dok)
        self.assertLess(len(data), BATAS_UKURAN)
        teks = semua(buka(data))
        self.assertIn('Belanja bahan habis pakai 199', teks)
        self.assertIn(program.nomor, teks)
