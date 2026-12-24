"""PDF A4 dokumen Program Kerja dari struktur netral ``Dokumen`` (F8-R1).

Perender hanya menggambar: tanpa kueri dan tanpa isi sendiri selain label halaman dan kop.
Semua teks dibersihkan dan di-escape lewat ``teks_pdf`` sebelum masuk ``Paragraph``.
"""
from functools import partial
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from akreditasi.proker_services.dokumen import (
    BELUM_DIISI, BULAN_GANTT, TANDA_JADWAL, Dokumen, Paragraf, Tabel, TandaTangan,
)
from akreditasi.proker_services.teks_pdf import teks_aman, winansi
from pasien import pdf_utils as pu

UKURAN = {'portrait': A4, 'landscape': landscape(A4)}
NAVY = colors.HexColor('#1E3A5F')
MERAH = colors.HexColor('#b91c1c')
MARGIN_SISI = 15 * mm
MARGIN_TEGAK = 18 * mm
#: Di bawah sisa tinggi ini, judul pindah halaman bersama awal isinya; di atasnya isi mengalir
#: biasa (tabel panjang tidak meninggalkan halaman yang nyaris kosong).
SISA_PINDAH = 60 * mm
#: Paragraf sependek ini (satu baris) dianggap pengantar bagi blok sesudahnya.
PANJANG_PENGANTAR = 120
#: Label sependek ini di atas tabel (mis. kelompok kegiatan) dicetak tebal.
PANJANG_LABEL = 40
#: Baris tabel yang lebih tinggi dipotong menjadi beberapa baris. ``splitInRow`` reportlab tidak
#: dipakai karena membelah baris biasa dan mengulang kepala tabel di tengah halaman.
TINGGI_BARIS_MAKS = 45 * mm
#: Bab XI yang paragrafnya tidak melebihi ini dicetak utuh bersama tanda tangan.
PANJANG_PENUTUP_UTUH = 1500


class _BersamaAwalIsi(KeepTogether):
    """Kelompok ``keepWithNext``: pindah halaman hanya bila sisa halaman sudah sempit."""

    def split(self, aW, aH):
        hasil = super().split(aW, aH)
        return list(self._content) if aH >= SISA_PINDAH else hasil


def _aman(teks):
    """Seperti ``teks_aman``, tetapi isian kosong tetap kosong (bukan '-')."""
    return teks_aman(teks) if teks else ''


def _gaya():
    tengah = {'alignment': TA_CENTER}
    tebal = {'fontName': 'Helvetica-Bold'}
    return {
        'rs': pu._style('pk_rs', fontSize=14, leading=18, **tebal, **tengah),
        'kop': pu._style('pk_kop', fontSize=8.5, leading=11, **tengah),
        'judul': pu._style('pk_judul', fontSize=12, leading=16, **tebal, **tengah),
        'tanda': pu._style('pk_tanda', fontSize=11, leading=15, textColor=MERAH, **tebal,
                           **tengah),
        'bab': pu._style('pk_bab', fontSize=11, leading=15, textColor=NAVY, spaceBefore=10,
                         spaceAfter=4, keepWithNext=1, **tebal),
        'isi': pu._style('pk_isi', fontSize=9.5, leading=13, spaceAfter=4),
        'lekat': pu._style('pk_lekat', fontSize=9.5, leading=13, spaceAfter=4, keepWithNext=1),
        'pengantar': pu._style('pk_pengantar', fontSize=9.5, leading=13, spaceBefore=3,
                               spaceAfter=3, keepWithNext=1, **tebal),
        'sel': pu._style('pk_sel', fontSize=8, leading=10),
        'kepala': pu._style('pk_kepala', fontSize=8, leading=10, **tebal),
        'sel_rapat': pu._style('pk_sel_rapat', fontSize=6.5, leading=8),
        'kepala_rapat': pu._style('pk_kepala_rapat', fontSize=6.5, leading=8, **tebal),
        'arsir': pu._style('pk_arsir', fontSize=6.5, leading=8, textColor=colors.white, **tengah),
        'ttd': pu._style('pk_ttd', fontSize=9, leading=12, **tengah),
    }


def _potong(sel, lebar_teks):
    """Satu baris sebagai beberapa baris setinggi paling banyak ``TINGGI_BARIS_MAKS``."""
    hasil = []
    while True:
        atas, sisa = [], []
        for isi, lebar in zip(sel, lebar_teks):
            ekor = ''
            if isi and isi.wrap(lebar, TINGGI_BARIS_MAKS)[1] > TINGGI_BARIS_MAKS:
                isi, ekor = isi.split(lebar, TINGGI_BARIS_MAKS)
            atas.append(isi)
            sisa.append(ekor)
        hasil.append(atas)
        if not any(sisa):
            return hasil
        sel = sisa


def _tabel(blok, lebar_isi, gaya):
    jumlah = len(blok.kepala)
    lebar = [b * lebar_isi for b in blok.lebar or [1 / jumlah] * jumlah]
    rapat = jumlah >= 10
    sel, kepala = (gaya['sel_rapat'], gaya['kepala_rapat']) if rapat else (
        gaya['sel'], gaya['kepala'])
    bulan = {i for i, judul in enumerate(blok.kepala) if judul in BULAN_GANTT}

    bantalan = 0.8 * mm if rapat else 1 * mm
    lebar_teks = [w - 2 * bantalan for w in lebar]

    data = [[Paragraph(_aman(judul), kepala) for judul in blok.kepala]]
    arsir = []
    for baris in blok.baris:
        terjadwal = [x for x, teks in enumerate(baris) if x in bulan and teks == TANDA_JADWAL]
        isi = [Paragraph(_aman(teks), gaya['arsir'] if x in terjadwal else sel)
               for x, teks in enumerate(baris)]
        for potongan in _potong(isi, lebar_teks):
            arsir += [('BACKGROUND', (x, len(data)), (x, len(data)), NAVY) for x in terjadwal]
            data.append(potongan)

    tabel = Table(data, colWidths=lebar, repeatRows=1, spaceBefore=2, spaceAfter=6)
    tabel.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, pu.MUTED),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e2e8f0')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), bantalan),
        ('RIGHTPADDING', (0, 0), (-1, -1), bantalan),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        *arsir,
    ]))
    return tabel


def _tanda_tangan(blok, lebar_isi, gaya):
    ttd = gaya['ttd']
    nama = [f'( {_aman(t.nama)} )' if t.nama else '(..............................)'
            for t in blok]
    tabel = Table([
        [Paragraph(_aman(t.peran), ttd) for t in blok],
        [Spacer(1, 18 * mm) for _ in blok],
        [Paragraph(n, ttd) for n in nama],
        [Paragraph(_aman(t.tanggal), ttd) for t in blok],
    ], colWidths=[lebar_isi / len(blok)] * len(blok), spaceBefore=6 * mm)
    tabel.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    return tabel


def _paragraf(blok, berikut, gaya):
    teks = blok.teks
    nama = 'isi'
    if len(teks) <= PANJANG_PENGANTAR and '\n' not in teks:
        if teks.endswith(':') or (isinstance(berikut, Tabel) and len(teks) <= PANJANG_LABEL
                                  and teks != BELUM_DIISI):
            nama = 'pengantar'
        elif isinstance(berikut, Tabel):
            nama = 'lekat'
    return Paragraph(_aman(teks), gaya[nama])


def _bab(bagian, lebar_isi, gaya):
    isi = [Paragraph(_aman(bagian.judul), gaya['bab'])]
    blok = bagian.blok
    ttd = [b for b in blok if isinstance(b, TandaTangan)]
    for i, b in enumerate(blok):
        if isinstance(b, Paragraf):
            isi.append(_paragraf(b, blok[i + 1] if i + 1 < len(blok) else None, gaya))
        elif isinstance(b, Tabel):
            isi.append(_tabel(b, lebar_isi, gaya))
    if not ttd:
        return isi
    # Tanda tangan berurutan menjadi satu blok berkolom yang tidak terpotong.
    isi.append(_tanda_tangan(ttd, lebar_isi, gaya))
    panjang = sum(len(b.teks) for b in blok if isinstance(b, Paragraf))
    if panjang <= PANJANG_PENUTUP_UTUH and not any(isinstance(b, Tabel) for b in blok):
        return [KeepTogether(isi)]
    return [*isi[:-1], KeepTogether(isi[-1:])]


def _kop(dok, gaya):
    kop = dok.kop
    isi = [Paragraph(_aman(kop['rumah_sakit']), gaya['rs'])]
    isi += [Paragraph(_aman(kop[k]), gaya['kop']) for k in ('alamat', 'kontak') if kop[k]]
    isi += [
        HRFlowable(width='100%', thickness=1.5, color=NAVY, spaceBefore=4, spaceAfter=6),
        Paragraph(_aman(dok.judul), gaya['judul']),
        Paragraph(f'Nomor: {_aman(kop["nomor"])}', gaya['kop']),
        Paragraph(f'Unit: {_aman(kop["unit"])} | Tahun: {_aman(kop["tahun"])}', gaya['kop']),
    ]
    if kop['tanda']:
        isi.append(Paragraph(_aman(kop['tanda']), gaya['tanda']))
    return isi


def _latar_halaman(canvas, doc, tanda, nomor):
    """Digambar sebelum isi: tanda draf (cap air dan kepala halaman) serta nomor program."""
    lebar, tinggi = doc.pagesize
    canvas.saveState()
    if tanda:
        canvas.saveState()
        canvas.translate(lebar / 2, tinggi / 2)
        canvas.rotate(50)
        canvas.setFillColor(MERAH, alpha=0.12)
        canvas.setFont('Helvetica-Bold', 44)
        canvas.drawCentredString(0, 0, tanda)
        canvas.restoreState()
        canvas.setFillColor(MERAH)
        canvas.setFont('Helvetica-Bold', 10)
        canvas.drawRightString(lebar - MARGIN_SISI, tinggi - 11 * mm, tanda)
    canvas.setFillColor(pu.MUTED)
    canvas.setFont('Helvetica', 8)
    canvas.drawString(MARGIN_SISI, 10 * mm, nomor)
    canvas.restoreState()


class _KanvasBernomor(Canvas):
    """Menahan halaman sampai jumlahnya diketahui, lalu menulis "Halaman x dari y"."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._halaman = []

    def showPage(self):
        self._halaman.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._halaman)
        for keadaan in self._halaman:
            self.__dict__.update(keadaan)
            self.setFillColor(pu.MUTED)
            self.setFont('Helvetica', 8)
            self.drawRightString(
                self._pagesize[0] - MARGIN_SISI, 10 * mm,
                f'Halaman {self._pageNumber} dari {total}')
            super().showPage()
        super().save()


def render_pdf(dok: Dokumen, orientasi: str = 'portrait') -> bytes:
    """PDF satu dokumen; ``orientasi`` ``'portrait'`` atau ``'landscape'``."""
    gaya = _gaya()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=UKURAN[orientasi], leftMargin=MARGIN_SISI, rightMargin=MARGIN_SISI,
        topMargin=MARGIN_TEGAK, bottomMargin=MARGIN_TEGAK, title=dok.judul)
    doc.keepTogetherClass = _BersamaAwalIsi
    lebar_isi = doc.width - 12  # bantalan bingkai bawaan 6 pt di kiri dan kanan

    isi = _kop(dok, gaya)
    for bagian in dok.bagian:
        isi += _bab(bagian, lebar_isi, gaya)

    latar = partial(_latar_halaman, tanda=winansi(dok.kop['tanda']), nomor=winansi(dok.nomor))
    doc.build(isi, onFirstPage=latar, onLaterPages=latar, canvasmaker=_KanvasBernomor)
    return buf.getvalue()
