"""Word (.docx) dokumen Program Kerja dan TOR dari struktur netral ``Dokumen`` (F8-R1).

Perender hanya menggambar: tanpa kueri dan tanpa isi sendiri selain label halaman dan kop.
``docx`` diimpor di dalam fungsi supaya cold start halaman lain tidak ikut memuat lxml (F8-R16).
"""
import math
import re
from datetime import datetime, timezone
from io import BytesIO

from akreditasi.proker_services.dokumen import (
    KEPALA_MAKS, TANDA_JADWAL, Dokumen, Paragraf, Tabel, TandaTangan, kolom_bulan, peran_paragraf,
    periksa_tabel, sebutan_penanda, susun_tor,
)

NAVY = '1E3A5F'
MERAH = 'B91C1C'
ABU_KEPALA = 'E2E8F0'
FONT = 'Arial'
A4_MM = (210, 297)
MARGIN_SISI_MM = 15
MARGIN_TEGAK_MM = 18
#: Baris yang diperkirakan lebih tinggi dari bagian halaman ini boleh terbelah: Word tidak
#: memindahkan isi baris ``cantSplit`` yang melebihi halaman, melainkan memotongnya.
BARIS_UTUH_MAKS = 1 / 2
#: Perkiraan tinggi baris sebagai kelipatan ukuran huruf.
TINGGI_BARIS = 1.2
#: Nama gaya paragraf tambahan dan ukuran hurufnya (pt).
GAYA = {'Sel': 8, 'Sel rapat': 7.5, 'Kop': 8.5, 'Pemisah': 1}

_GANTI_BARIS = re.compile('\r\n|[\r\x85\u2028\u2029]')
#: Karakter kontrol dan karakter yang dilarang XML.
_TERLARANG = re.compile('[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]')


def _bersih(teks):
    return _TERLARANG.sub('', _GANTI_BARIS.sub('\n', str(teks)))


def _tulis(paragraf, teks, tebal=False, warna=None, ukuran=None):
    from docx.shared import Pt, RGBColor

    run = paragraf.add_run(_bersih(teks))  # '\n' menjadi pemisah baris Word
    if tebal:
        run.bold = True
    if warna:
        run.font.color.rgb = RGBColor.from_string(warna)
    if ukuran:
        run.font.size = Pt(ukuran)
    return run


def _elemen(induk, tag, **atribut):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    anak = OxmlElement(tag)
    for nama, nilai in atribut.items():
        anak.set(qn(f'w:{nama}'), str(nilai))
    induk.append(anak)
    return anak


def _atur_huruf(gaya, ukuran):
    from docx.oxml.ns import qn
    from docx.shared import Pt

    gaya.font.name = FONT
    gaya.font.size = Pt(ukuran)
    # Atribut tema pada gaya bawaan mengalahkan nama huruf.
    huruf = gaya.element.rPr.rFonts
    for nama in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
        huruf.attrib.pop(qn(f'w:{nama}'), None)


def _siapkan_gaya(doc):
    from docx.enum.style import WD_STYLE_TYPE
    from docx.shared import Pt, RGBColor

    normal = doc.styles['Normal']
    _atur_huruf(normal, 9.5)
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.0
    for nama, ukuran in GAYA.items():
        gaya = doc.styles.add_style(nama, WD_STYLE_TYPE.PARAGRAPH)
        gaya.base_style = normal
        _atur_huruf(gaya, ukuran)
        gaya.paragraph_format.space_after = Pt(0)
    bab = doc.styles['Heading 1']
    _atur_huruf(bab, 11)
    bab.font.color.rgb = RGBColor.from_string(NAVY)
    bab.paragraph_format.space_before = Pt(10)
    bab.paragraph_format.space_after = Pt(4)
    bab.paragraph_format.keep_with_next = True


def _atur_halaman(seksi, mendatar):
    from docx.enum.section import WD_ORIENT
    from docx.shared import Mm

    lebar, tinggi = A4_MM[::-1] if mendatar else A4_MM
    seksi.orientation = WD_ORIENT.LANDSCAPE if mendatar else WD_ORIENT.PORTRAIT
    seksi.page_width, seksi.page_height = Mm(lebar), Mm(tinggi)
    seksi.left_margin = seksi.right_margin = Mm(MARGIN_SISI_MM)
    seksi.top_margin = seksi.bottom_margin = Mm(MARGIN_TEGAK_MM)
    seksi.header_distance = seksi.footer_distance = Mm(8)


def _seksi_baru(doc, mendatar):
    """Seksi halaman baru; kepala dan kaki halaman diwarisi dari seksi pertama."""
    from docx.enum.section import WD_SECTION
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    seksi = doc.add_section(WD_SECTION.NEW_PAGE)
    _atur_halaman(seksi, mendatar)
    pemisah = doc.element.body[-2]  # paragraf berisi sectPr seksi sebelumnya
    sebelum = pemisah.getprevious()
    if sebelum is not None and sebelum.tag == qn('w:p'):
        sebelum.get_or_add_pPr()._insert_sectPr(pemisah.pPr.sectPr)
        doc.element.body.remove(pemisah)
    else:
        Paragraph(pemisah, doc._body).style = doc.styles['Pemisah']


def _ukuran_isi(seksi):
    """Lebar (twip) dan tinggi (pt) ruang isi seksi."""
    lebar = seksi.page_width - seksi.left_margin - seksi.right_margin
    tinggi = seksi.page_height - seksi.top_margin - seksi.bottom_margin
    return lebar // 635, tinggi / 12700


def _jumlah_baris(teks, lebar_pt, ukuran, tebal):
    """Perkiraan jumlah baris satu paragraf yang dibungkus per kata, menurut lebar tiap huruf."""
    # Metrik Helvetica sama dengan Arial, huruf dokumen ini.
    from reportlab.pdfbase.pdfmetrics import stringWidth

    huruf = 'Helvetica-Bold' if tebal else 'Helvetica'
    spasi = stringWidth(' ', huruf, ukuran)
    baris, isi = 1, 0
    for kata in teks.split(' '):
        lebar = stringWidth(kata, huruf, ukuran)
        perlu = isi + spasi + lebar if isi else lebar
        if perlu <= lebar_pt:
            isi = perlu
            continue
        baris += bool(isi)
        # Kata yang lebih lebar dari kolom dipotong Word di tengah kata.
        potongan = max(1, math.ceil(lebar / lebar_pt))
        baris += potongan - 1
        isi = lebar - (potongan - 1) * lebar_pt
    return baris


def _tinggi_teks(teks, lebar_pt, ukuran, tebal=False):
    """Perkiraan tinggi (pt) teks pada lebar tertentu; Word yang menentukan tata letak asli."""
    baris = sum(
        _jumlah_baris(t, max(lebar_pt, 1), ukuran, tebal) for t in _bersih(teks).split('\n'))
    return baris * TINGGI_BARIS * ukuran


def _tinggi_baris(sel, lebar, ukuran, tebal=False):
    """``lebar`` dalam twip per sel."""
    return 4 + max(_tinggi_teks(t, w / 20 - 6, ukuran, tebal) for t, w in zip(sel, lebar))


def _bagi_lebar(bobot, total):
    lebar = [int(b / sum(bobot) * total) for b in bobot]
    lebar[-1] += total - sum(lebar)
    return lebar


def _buat_tabel(doc, jumlah_baris, lebar, gaya=None):
    """Tabel berlebar tetap (twip); mengembalikan tabel dan daftar barisnya."""
    from docx.shared import Twips

    tabel = doc.add_table(rows=jumlah_baris, cols=len(lebar), style=gaya)
    tabel.autofit = False
    for kolom, w in zip(tabel._tbl.tblGrid.gridCol_lst, lebar):
        kolom.w = Twips(w)
    baris = list(tabel.rows)
    for row in baris:
        for sel, w in zip(row._tr.tc_lst, lebar):
            sel.width = Twips(w)
    return tabel, baris


def _batas_sel(tabel, twip):
    """Jarak kiri-kanan isi sel."""
    pr = tabel._tbl.tblPr
    batas = _elemen(pr, 'w:tblCellMar')
    for sisi in ('left', 'right'):
        _elemen(batas, f'w:{sisi}', w=twip, type='dxa')
    # Urutan skema: tblCellMar mendahului tblLook.
    for lanjut in pr.xpath('./w:tblLook'):
        lanjut.addprevious(batas)


def _arsir(sel, warna):
    _elemen(sel._tc.get_or_add_tcPr(), 'w:shd', val='clear', color='auto', fill=warna)


def _tabel(doc, blok):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    periksa_tabel(blok)
    jumlah = len(blok.kepala)
    total, tinggi_isi = _ukuran_isi(doc.sections[-1])
    lebar = _bagi_lebar(blok.lebar or [1] * jumlah, total)
    rapat = jumlah >= 10
    nama_gaya = 'Sel rapat' if rapat else 'Sel'
    gaya, ukuran = doc.styles[nama_gaya], GAYA[nama_gaya]
    bulan = kolom_bulan(blok)
    rata = blok.rata or ['kiri'] * jumlah
    tabel, baris = _buat_tabel(doc, len(blok.baris) + 1, lebar, 'Table Grid')
    _batas_sel(tabel, 45 if rapat else 57)
    for y, (row, teks) in enumerate(zip(baris, [blok.kepala, *blok.baris])):
        tinggi = _tinggi_baris(teks, lebar, ukuran, tebal=not y)
        ulang = not y and tinggi <= tinggi_isi * KEPALA_MAKS
        if ulang:
            _elemen(row._tr.get_or_add_trPr(), 'w:tblHeader')
        if ulang or y and tinggi <= tinggi_isi * BARIS_UTUH_MAKS:
            _elemen(row._tr.get_or_add_trPr(), 'w:cantSplit')
        for x, (sel, isi) in enumerate(zip(row.cells, teks)):
            paragraf = sel.paragraphs[0]
            paragraf.style = gaya
            if ulang:  # Word tidak menahan kepala berulang bersama baris pertamanya
                paragraf.paragraph_format.keep_with_next = True
            if rata[x] == 'kanan':
                paragraf.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            jadwal = y and x in bulan and isi == TANDA_JADWAL
            if jadwal:
                paragraf.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _arsir(sel, NAVY)
            elif not y:
                _arsir(sel, ABU_KEPALA)
            if isi:
                _tulis(paragraf, isi, tebal=not y, warna='FFFFFF' if jadwal else None)


def _tanda_tangan(doc, blok):
    """Tanda tangan berurutan menjadi satu tabel berkolom tanpa garis yang tidak terbelah."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm

    total, tinggi_isi = _ukuran_isi(doc.sections[-1])
    lebar = _bagi_lebar([1] * len(blok), total)
    _, baris = _buat_tabel(doc, 3, lebar)
    isi = [[t.peran for t in blok], [sebutan_penanda(t.nama) for t in blok],
           [t.tanggal for t in blok]]
    gaya = doc.styles['Sel']
    for y, (row, teks) in enumerate(zip(baris, isi)):
        if _tinggi_baris(teks, lebar, GAYA['Sel']) <= tinggi_isi * BARIS_UTUH_MAKS:
            _elemen(row._tr.get_or_add_trPr(), 'w:cantSplit')
        for sel, nilai in zip(row.cells, teks):
            paragraf = sel.paragraphs[0]
            paragraf.style = gaya
            paragraf.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if y < 2:
                paragraf.paragraph_format.keep_with_next = True
            if y == 1:
                paragraf.paragraph_format.space_before = Mm(18)
            _tulis(paragraf, nilai)


def _bab_muat_sehalaman(bagian, doc):
    total, tinggi_isi = _ukuran_isi(doc.sections[-1])
    tinggi = 40  # judul bab
    for b in bagian.blok:
        if isinstance(b, Paragraf):
            tinggi += _tinggi_teks(b.teks, total / 20, 9.5) + 4
        elif isinstance(b, Tabel):
            periksa_tabel(b)
            lebar = _bagi_lebar(b.lebar or [1] * len(b.kepala), total)
            tinggi += sum(_tinggi_baris(t, lebar, 8) for t in [b.kepala, *b.baris])
        else:
            tinggi += 100  # ruang tanda tangan
    return tinggi <= tinggi_isi


def _lekatkan(doc, awal, hanya_terakhir):
    """``keep_with_next`` pada isi badan sejak indeks ``awal``."""
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    isi = doc.element.body[awal:-1]
    if hanya_terakhir:
        isi = isi[-1:]
    for elemen in isi:
        for p in elemen.iter(qn('w:p')):
            Paragraph(p, doc._body).paragraph_format.keep_with_next = True


def _bab(doc, bagian):
    awal = len(doc.element.body) - 1
    _tulis(doc.add_paragraph(style='Heading 1'), bagian.judul)
    ttd = [b for b in bagian.blok if isinstance(b, TandaTangan)]
    blok = [b for b in bagian.blok if not isinstance(b, TandaTangan)]
    for i, b in enumerate(blok):
        berikut = blok[i + 1] if i + 1 < len(blok) else None
        if isinstance(b, Paragraf):
            peran = peran_paragraf(b, berikut)
            paragraf = doc.add_paragraph()
            _tulis(paragraf, b.teks, tebal=peran == 'pengantar')
            if peran != 'isi':
                paragraf.paragraph_format.keep_with_next = True
        elif isinstance(b, Tabel):
            _tabel(doc, b)
            if isinstance(berikut, Tabel):  # tanpa pemisah, Word menyatukan keduanya
                doc.add_paragraph(style='Sel')
    if ttd:
        _lekatkan(doc, awal, hanya_terakhir=not _bab_muat_sehalaman(bagian, doc))
        _tanda_tangan(doc, ttd)


def _garis_bawah(paragraf):
    garis = _elemen(paragraf._p.get_or_add_pPr(), 'w:pBdr')
    _elemen(garis, 'w:bottom', val='single', sz=12, space=4, color=NAVY)
    # Urutan skema pPr: pBdr mendahului spacing dan jc.
    for lanjut in paragraf._p.pPr.xpath('./w:spacing | ./w:jc'):
        lanjut.addprevious(garis)
        break


def _kop(doc, dok):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    kop = dok.kop

    def baris(teks, **huruf):
        paragraf = doc.add_paragraph(style='Kop')
        paragraf.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _tulis(paragraf, teks, **huruf)
        return paragraf

    akhir = baris(kop['rumah_sakit'], tebal=True, ukuran=14)
    for kunci in ('alamat', 'kontak'):
        if kop[kunci]:
            akhir = baris(kop[kunci])
    _garis_bawah(akhir)
    baris(dok.judul, tebal=True, ukuran=12)
    baris(f'Nomor: {kop["nomor"]}')
    baris(f'Unit: {kop["unit"]} | Tahun: {kop["tahun"]}')
    if kop['tanda']:
        baris(kop['tanda'], tebal=True, warna=MERAH, ukuran=11)


def _field(paragraf, instruksi):
    """Field Word (PAGE, NUMPAGES); angka sementara diganti saat dokumen dibuka."""
    def bagian(tag, **atribut):
        return _elemen(paragraf.add_run()._r, tag, **atribut)

    bagian('w:fldChar', fldCharType='begin')
    bagian('w:instrText').text = f' {instruksi} '
    bagian('w:fldChar', fldCharType='separate')
    paragraf.add_run('1')
    bagian('w:fldChar', fldCharType='end')


def _kepala_dan_kaki(seksi, dok):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    if dok.kop['tanda']:
        kepala = seksi.header.paragraphs[0]
        kepala.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _tulis(kepala, dok.kop['tanda'], tebal=True, warna=MERAH, ukuran=10)
    kaki = seksi.footer.paragraphs[0]
    kaki.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _tulis(kaki, f'{dok.nomor} | Halaman ')
    _field(kaki, 'PAGE')
    _tulis(kaki, ' dari ')
    _field(kaki, 'NUMPAGES')
    cetak = seksi.footer.add_paragraph()
    cetak.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cetak.paragraph_format.space_after = 0
    _tulis(cetak, dok.kop['dicetak'], ukuran=8)


def _buang_bawaan_templat(doc):
    """docProps/app.xml templat menyebut "Microsoft Macintosh Word"; gambar mininya kosong."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    hubungan = doc.part.package.rels
    for kunci in [k for k, r in hubungan.items()
                  if r.reltype in (RT.EXTENDED_PROPERTIES, RT.THUMBNAIL)]:
        del hubungan[kunci]


def _properti(doc, dok):
    """Ganti properti bawaan python-docx; tanpa nama akun."""
    inti = doc.core_properties
    inti.title = _bersih(dok.judul)[:255]
    for nama in ('author', 'last_modified_by', 'comments', 'subject', 'keywords', 'category'):
        setattr(inti, nama, '')
    inti.created = inti.modified = datetime.now(timezone.utc)
    inti.revision = 1


def render_docx(dok: Dokumen) -> bytes:
    """Word satu dokumen A4 tegak; bab yang memuat jadwal 12 bulan di halaman mendatar."""
    from docx import Document

    doc = Document()
    _buang_bawaan_templat(doc)
    _properti(doc, dok)
    _siapkan_gaya(doc)
    _atur_halaman(doc.sections[0], mendatar=False)
    _kepala_dan_kaki(doc.sections[0], dok)
    _kop(doc, dok)
    kini = False
    for bagian in dok.bagian:
        mendatar = any(isinstance(b, Tabel) and kolom_bulan(b) for b in bagian.blok)
        if mendatar != kini:
            _seksi_baru(doc, mendatar)
            kini = mendatar
        _bab(doc, bagian)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def render_tor_docx(kegiatan) -> bytes:
    """Word TOR satu kegiatan (P19); isinya disusun ``susun_tor``."""
    return render_docx(susun_tor(kegiatan))
