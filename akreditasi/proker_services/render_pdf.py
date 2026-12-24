"""PDF A4 dokumen Program Kerja dari struktur netral ``Dokumen`` (F8-R1).

Perender hanya menggambar: tanpa kueri dan tanpa isi sendiri selain label halaman dan kop.
Semua teks dibersihkan dan di-escape lewat ``teks_pdf`` sebelum masuk ``Paragraph``.
"""
from functools import partial
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate, Frame, HRFlowable, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
)

from akreditasi.proker_services.dokumen import (
    BELUM_DIISI, BULAN_GANTT, TANDA_JADWAL, Dokumen, Paragraf, Tabel, TandaTangan,
)
from akreditasi.proker_services.teks_pdf import teks_aman, winansi
from pasien import pdf_utils as pu

UKURAN = {'portrait': A4, 'landscape': landscape(A4)}
BANTALAN_BINGKAI = 6  # bawaan Frame reportlab, tiap sisi
NAVY = colors.HexColor('#1E3A5F')
MERAH = colors.HexColor('#b91c1c')
MARGIN_SISI = 15 * mm
MARGIN_TEGAK = 18 * mm
#: Paragraf sependek ini (satu baris) dianggap pengantar bagi blok sesudahnya.
PANJANG_PENGANTAR = 120
#: Label sependek ini di atas tabel (mis. kelompok kegiatan) dicetak tebal.
PANJANG_LABEL = 40
#: Kepala tabel yang lebih tinggi dari bagian halaman ini diperlakukan sebagai baris biasa.
KEPALA_MAKS = 1 / 3
#: Penanda pada kolom pertama potongan baris yang lebih tinggi dari halaman.
LANJUTAN = '(lanjutan)'
#: Bab XI yang paragrafnya tidak melebihi ini dicetak utuh bersama tanda tangan.
PANJANG_PENUTUP_UTUH = 1500


def _tinggi(f, lebar):
    """Tinggi satu flowable beserta jaraknya."""
    if isinstance(f, KeepTogether):
        return sum(_tinggi(isi, lebar) for isi in f._content)
    return f.getSpaceBefore() + f.wrap(lebar, 10**6)[1] + f.getSpaceAfter()


def _tinggi_awal(f, lebar):
    """Bagian ``f`` yang harus sehalaman dengan judulnya."""
    if isinstance(f, Table):
        f.wrap(lebar, 10**6)
        # Kepala (bila diulang) dan baris pertama.
        return f.getSpaceBefore() + sum(f._rowHeights[:f.repeatRows + 1])
    if isinstance(f, Paragraph):
        return min(_tinggi(f, lebar), f.getSpaceBefore() + 2 * f.style.leading)
    return _tinggi(f, lebar)


class _BersamaAwalIsi(KeepTogether):
    """Kelompok ``keepWithNext``: judul bersama awal isinya, menurut tinggi sebenarnya."""

    def split(self, aW, aH):
        *judul, isi = self._content
        perlu = sum(_tinggi(f, aW) for f in judul) + _tinggi_awal(isi, aW)
        if aH >= perlu or getattr(getattr(self, '_frame', None), '_atTop', False):
            return list(self._content)
        return [self.FrameBreak(), *self._content]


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
        'sel_rapat': pu._style('pk_sel_rapat', fontSize=7.5, leading=9),
        'kepala_rapat': pu._style('pk_kepala_rapat', fontSize=7.5, leading=9, **tebal),
        'arsir': pu._style('pk_arsir', fontSize=7.5, leading=9, textColor=colors.white, **tengah),
        'ttd': pu._style('pk_ttd', fontSize=9, leading=12, **tengah),
    }


def _periksa(blok):
    """Bentuk tabel yang salah adalah kesalahan pengembang: gagal jelas, bukan teks hilang."""
    jumlah = len(blok.kepala)
    if not jumlah:
        raise ValueError('Tabel tanpa kepala kolom.')
    for nama in ('lebar', 'rata'):
        nilai = getattr(blok, nama)
        if nilai is not None and len(nilai) != jumlah:
            raise ValueError(f'Tabel {blok.kepala}: {nama} berisi {len(nilai)}, kolom {jumlah}.')
    if blok.rata is not None and not set(blok.rata) <= {'kiri', 'kanan'}:
        raise ValueError(f"Tabel {blok.kepala}: rata hanya 'kiri' atau 'kanan'.")
    for baris in blok.baris:
        if len(baris) != jumlah:
            raise ValueError(f'Tabel {blok.kepala}: baris {baris} berisi {len(baris)} sel, '
                             f'kolom {jumlah}.')


def _bulan(blok):
    """Indeks 12 kolom bulan; kosong bila tabel ini bukan jadwal."""
    kolom = {i for i, judul in enumerate(blok.kepala) if judul in BULAN_GANTT}
    return kolom if len(kolom) == len(BULAN_GANTT) else set()


def _baris_teks(teks, gaya):
    """Satu flowable per baris isian, agar potongan sel tidak diawali baris kosong."""
    return [Paragraph(_aman(baris), gaya) if baris.strip() else Spacer(1, gaya.leading)
            for baris in teks.replace('\r\n', '\n').split('\n')]


def _bagi(antrean, lebar, batas):
    """Flowable satu sel menjadi beberapa potongan; potongan ke-i setinggi ``batas(i)``."""
    potongan, isi, sisa = [], [], batas(0)
    antrean = list(antrean)
    while antrean:
        f = antrean.pop(0)
        if not isi and potongan and isinstance(f, Spacer):
            continue
        tinggi = f.wrap(lebar, 10**6)[1]
        if tinggi <= sisa:
            isi.append(f)
            sisa -= tinggi
            continue
        pecahan = f.split(lebar, sisa) if isinstance(f, Paragraph) else []
        if len(pecahan) == 2:
            isi.append(pecahan[0])
            antrean.insert(0, pecahan[1])
        elif isi:
            antrean.insert(0, f)
        else:
            isi.append(f)
        potongan.append(isi)
        isi, sisa = [], batas(len(potongan))
    if isi:
        potongan.append(isi)
    return potongan


def _potong(teks, gaya_sel, lebar_teks, batas):
    """Baris yang lebih tinggi dari halaman sebagai beberapa baris tabel.

    Kolom pertama potongan lanjutan memuat nomor yang sama ditambah ``LANJUTAN``; bila kolom
    pertama itu sendiri teks panjang, ``LANJUTAN`` mendahului sisanya.
    """
    nomor = teks[0] if len(teks[0]) <= 12 and '\n' not in teks[0] else ''
    tanda = ([Paragraph(_aman(nomor), gaya_sel[0])] if nomor else []) + [
        Paragraph(LANJUTAN, gaya_sel[0])]
    cadangan = len(tanda) * gaya_sel[0].leading
    kolom = [
        _bagi(_baris_teks(t, g), w, lambda i: batas(i) - (cadangan if i else 0))
        for t, g, w in zip(teks, gaya_sel, lebar_teks)]
    hasil = []
    for i in range(max(map(len, kolom))):
        baris = [list(k[i]) if i < len(k) else [] for k in kolom]
        if i:
            baris[0] = tanda + ([] if nomor else baris[0])
        hasil.append(baris)
    return hasil


def _tabel(blok, lebar_isi, tinggi_isi, gaya, tinggi_pengantar):
    """``tinggi_pengantar``: tinggi judul yang harus sehalaman dengan baris pertama."""
    _periksa(blok)
    jumlah = len(blok.kepala)
    lebar = [b * lebar_isi for b in blok.lebar or [1 / jumlah] * jumlah]
    rapat = jumlah >= 10
    sel, kepala = (gaya['sel_rapat'], gaya['kepala_rapat']) if rapat else (
        gaya['sel'], gaya['kepala'])
    bulan = _bulan(blok)
    rata = blok.rata or ['kiri'] * jumlah

    def kanan(dasar):
        return [ParagraphStyle(f'{dasar.name}_kanan', parent=dasar, alignment=TA_RIGHT)
                if r == 'kanan' else dasar for r in rata]

    gaya_kepala, gaya_isi = kanan(kepala), kanan(sel)
    atas, bawah = 2, 3
    bantalan = 0.8 * mm if rapat else 1 * mm

    def tinggi_baris(isi, lebar_teks):
        return atas + bawah + max(p.wrap(w, 10**6)[1] for p, w in zip(isi, lebar_teks))

    def susun(lebar):
        lebar_teks = [w - 2 * bantalan for w in lebar]
        judul = [Paragraph(_aman(t), g) for t, g in zip(blok.kepala, gaya_kepala)]
        tinggi_kepala = tinggi_baris(judul, lebar_teks)
        sumber = [(baris, gaya_isi, False) for baris in blok.baris]
        ulang = 1
        if tinggi_kepala > tinggi_isi * KEPALA_MAKS:
            sumber.insert(0, (blok.kepala, gaya_kepala, True))
            ulang, tinggi_kepala = 0, 0
        data, akhir, arsir, terpotong = [judul] if ulang else [], [], [], False
        for y, (teks, gaya_sel, adalah_kepala) in enumerate(sumber):
            terjadwal = [] if adalah_kepala else [
                x for x in bulan if teks[x] == TANDA_JADWAL]
            gaya_sel = [gaya['arsir'] if x in terjadwal else g for x, g in enumerate(gaya_sel)]
            isi = [Paragraph(_aman(t), g) for t, g in zip(teks, gaya_sel)]
            # Baris pertama harus sehalaman dengan judul dan pengantarnya.
            muat = tinggi_isi - tinggi_kepala - (tinggi_pengantar if not y else 0) - 8
            if tinggi_baris(isi, lebar_teks) <= muat:
                potongan = [isi]
            else:
                terpotong = True
                lanjut = tinggi_isi - tinggi_kepala - 8
                potongan = _potong(
                    teks, gaya_sel, lebar_teks,
                    lambda i, muat=muat: (lanjut if i else muat) - atas - bawah)
            if terjadwal:
                arsir += [('BACKGROUND', (x, len(data)), (x, len(data)), NAVY) for x in terjadwal]
            data += potongan
            akhir.append(len(data) - 1)
        return data, akhir, arsir, ulang, terpotong

    data, akhir, arsir, ulang, terpotong = susun(lebar)
    if terpotong:
        # Kolom pertama harus muat penanda lanjutan tanpa memotong katanya.
        perlu = stringWidth(LANJUTAN, sel.fontName, sel.fontSize) + 2 * bantalan + 2
        if lebar[0] < perlu:
            terlebar = max(range(1, jumlah), key=lebar.__getitem__, default=0)
            lebar[terlebar] -= perlu - lebar[0]
            lebar[0] = perlu
            data, akhir, arsir, ulang, terpotong = susun(lebar)

    tabel = Table(data, colWidths=lebar, repeatRows=ulang, spaceBefore=2,
                  spaceAfter=6)
    # Garis mendatar hanya di antara baris data, tidak di antara potongan satu baris.
    garis = [('LINEBELOW', (0, y), (-1, y), 0.5, pu.MUTED)
             for y in ([0] if ulang else []) + akhir]
    tabel.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, pu.MUTED),
        ('LINEBEFORE', (1, 0), (-1, -1), 0.5, pu.MUTED),
        *garis,
        *([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e2e8f0'))] if ulang else []),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), bantalan),
        ('RIGHTPADDING', (0, 0), (-1, -1), bantalan),
        ('TOPPADDING', (0, 0), (-1, -1), atas),
        ('BOTTOMPADDING', (0, 0), (-1, -1), bawah),
        *arsir,
    ]))
    return tabel


def _tanda_tangan(blok, lebar_isi, gaya):
    ttd = gaya['ttd']
    nama = [f'( {_aman(t.nama)} )' if t.nama else '(..............................)'
            for t in blok]
    # splitInRow hanya berlaku bila satu nama membuat blok ini lebih tinggi dari halaman.
    tabel = Table([
        [Paragraph(_aman(t.peran), ttd) for t in blok],
        [Paragraph(n, ttd) for n in nama],
        [Paragraph(_aman(t.tanggal), ttd) for t in blok],
    ], colWidths=[lebar_isi / len(blok)] * len(blok), splitInRow=1, spaceBefore=6 * mm)
    tabel.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 1), (-1, 1), 18 * mm)]))
    return KeepTogether([tabel])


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


def _bab(bagian, lebar_isi, tinggi_isi, gaya):
    isi = [Paragraph(_aman(bagian.judul), gaya['bab'])]
    blok = bagian.blok
    ttd = [b for b in blok if isinstance(b, TandaTangan)]
    for i, b in enumerate(blok):
        if isinstance(b, Paragraf):
            isi.append(_paragraf(b, blok[i + 1] if i + 1 < len(blok) else None, gaya))
        elif isinstance(b, Tabel):
            pengantar = 0
            for f in reversed(isi):
                if not (isinstance(f, Paragraph) and f.getKeepWithNext()):
                    break
                pengantar += _tinggi(f, lebar_isi)
            isi.append(_tabel(b, lebar_isi, tinggi_isi, gaya, pengantar))
    if not ttd:
        return isi
    # Tanda tangan berurutan menjadi satu blok berkolom yang tidak terpotong.
    isi.append(_tanda_tangan(ttd, lebar_isi, gaya))
    panjang = sum(len(b.teks) for b in blok if isinstance(b, Paragraf))
    if panjang <= PANJANG_PENUTUP_UTUH and not any(isinstance(b, Tabel) for b in blok):
        return [KeepTogether(isi)]
    return isi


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
    lebar, tinggi = canvas._pagesize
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
    """PDF satu dokumen; ``orientasi`` ``'portrait'`` atau ``'landscape'``.

    Pada dokumen tegak, bab yang memuat jadwal 12 bulan dicetak di halaman mendatar.
    """
    ukuran = {'dasar': UKURAN[orientasi], 'mendatar': landscape(A4)}
    gaya = _gaya()
    latar = partial(_latar_halaman, tanda=winansi(dok.kop['tanda']), nomor=winansi(dok.nomor))
    # Lebar dan tinggi ruang isi tiap templat.
    ruang = {
        nama: (w - 2 * (MARGIN_SISI + BANTALAN_BINGKAI), h - 2 * (MARGIN_TEGAK + BANTALAN_BINGKAI))
        for nama, (w, h) in ukuran.items()}

    def templat(nama):
        lebar, tinggi = ukuran[nama]
        bingkai = Frame(MARGIN_SISI, MARGIN_TEGAK, lebar - 2 * MARGIN_SISI,
                        tinggi - 2 * MARGIN_TEGAK)
        return PageTemplate(id=nama, frames=[bingkai], onPage=latar, pagesize=ukuran[nama])

    def pilih(bagian):
        jadwal = any(isinstance(b, Tabel) and _bulan(b) for b in bagian.blok)
        return 'mendatar' if jadwal and orientasi == 'portrait' else 'dasar'

    isi = _kop(dok, gaya)
    kini = 'dasar'
    for bagian in dok.bagian:
        nama = pilih(bagian)
        if nama != kini:
            isi += [NextPageTemplate(nama), PageBreak()]
            kini = nama
        isi += _bab(bagian, *ruang[nama], gaya)

    buf = BytesIO()
    doc = BaseDocTemplate(buf, pagesize=ukuran['dasar'], title=dok.judul)
    doc.addPageTemplates([templat('dasar'), templat('mendatar')])
    doc.keepTogetherClass = _BersamaAwalIsi
    doc.build(isi, canvasmaker=_KanvasBernomor)
    return buf.getvalue()
