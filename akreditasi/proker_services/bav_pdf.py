"""Berita acara validasi data indikator (PMKP 5) dalam PDF A4."""
import re
import unicodedata
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from akreditasi.models import RumahSakitProfile
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.proker_services.validasi import akurasi
from pasien import pdf_utils as pu

#: Lebar isi: A4 dikurangi margin, sama dengan lebar bawaan helper ``pdf_utils``.
LEBAR_KASUS = (9 * mm, 40 * mm, 16 * mm, 50 * mm, 50 * mm)


#: Font bawaan PDF hanya memuat WinAnsi (cp1252); simbol umum diberi pengganti yang terbaca.
PENGGANTI = str.maketrans({
    '\u2265': '>=', '\u2264': '<=', '\u2192': '->', '\u2190': '<-', '\u2194': '<->', '\u21d2': '=>',
    '\u2260': '!=', '\u2248': '~', '\u2212': '-', '\u2713': 'v', '\u2714': 'v',
    '\u2010': '-', '\u2011': '-', '\u2044': '/', '\u03bc': '\u00b5',
})
#: Deretan pangkat (¹²³ dan U+2070-207F); pecahan satu karakter di luar ¼½¾.
PANGKAT = re.compile('[\u00b2\u00b3\u00b9\u2070-\u207f]+')
PECAHAN = re.compile('(\\d?)([\u2150-\u215f\u2189])')


def _pangkat(cocok):
    """Pangkat di luar ¹²³ ditulis dengan ^ agar angkanya tidak menyatu (10^4, bukan 104)."""
    teks = cocok[0]
    if set(teks) <= set('\u00b9\u00b2\u00b3'):
        return teks
    return '^' + unicodedata.normalize('NFKD', teks)


def _pecahan(cocok):
    """Pecahan ditulis a/b, dipisah spasi dari angka di depannya (1 2/3, bukan 12/3)."""
    depan, pecahan = cocok.groups()
    return (f'{depan} ' if depan else '') + unicodedata.normalize('NFKD', pecahan)


def _winansi(teks):
    teks = PECAHAN.sub(_pecahan, unicodedata.normalize('NFC', teks))
    hasil = []
    for c in PANGKAT.sub(_pangkat, teks).translate(PENGGANTI):
        if c not in '\n\t' and unicodedata.category(c) == 'Cc':
            continue
        try:
            c.encode('cp1252')
        except UnicodeEncodeError:
            if unicodedata.category(c) == 'Mn':
                continue
            c = unicodedata.normalize('NFKD', c).encode('cp1252', 'ignore').decode('cp1252') or '?'
        hasil.append(c)
    return ''.join(hasil)


def _gaya():
    return {
        'rs': pu._style('rs', fontName='Helvetica-Bold', fontSize=14, leading=18, alignment=TA_CENTER),
        'judul': pu._style('jd', fontName='Helvetica-Bold', fontSize=11, leading=15, alignment=TA_CENTER),
        'kecil': pu._style('kc', fontSize=8, textColor=pu.MUTED, alignment=TA_CENTER),
        'sec_head': pu._style('sh', fontName='Helvetica-Bold', textColor=pu.WHITE),
        'label': pu._style('lb', fontName='Helvetica-Bold', fontSize=8.5, textColor=pu.MUTED),
        'value': pu._style('vl', fontSize=8.5),
        'ttd': pu._style('tt', fontSize=8.5, alignment=TA_CENTER),
    }


def _teks(nilai):
    """Nilai dinamis yang aman untuk Paragraph: di-escape, baris baru dipertahankan."""
    if nilai is None or nilai == '':
        return '-'
    return escape(_winansi(str(nilai).replace('\r\n', '\n'))).replace('\n', '<br/>')


def _nama(user):
    return nama_tampil(user) if user else '-'


def _waktu(nilai):
    return timezone.localtime(nilai).strftime('%d/%m/%Y %H:%M') if nilai else '-'


def _angka(nilai):
    if nilai is None:
        return '-'
    return f'{nilai:.2f}'.rstrip('0').rstrip('.').replace('.', ',')


def _baris_hasil(v):
    baris = [
        ('Numerator / denominator divalidasi',
         f'{_angka(v.nilai_numerator)} / {_angka(v.nilai_denominator)}'),
        ('Populasi', v.populasi), ('Sampel', v.sampel),
    ]
    if v.metode == 'VERIFIKASI_KASUS':
        baris.append(('Jumlah kasus terjelaskan', f'{v.sesuai} dari {v.populasi}'))
    else:
        persen = akurasi(v.sesuai, v.sampel)
        baris += [('Sesuai', v.sesuai),
                  ('Akurasi', '-' if persen is None else f'{persen:.2f}%'.replace('.', ','))]
    return baris


def _tabel_kasus(kasus, gaya):
    data = [[Paragraph(j, gaya['label']) for j in ('No', 'Kasus', 'Jumlah', 'Bukti', 'Penyebab')]]
    for nomor, k in enumerate(kasus, 1):
        data.append([Paragraph(_teks(x), gaya['value']) for x in (
            nomor, k.get('kasus'), k.get('jumlah', 1), k.get('bukti'), k.get('penyebab'))])
    # splitInRow: satu penjelasan yang lebih tinggi dari halaman tetap bisa dicetak.
    tabel = Table(data, colWidths=LEBAR_KASUS, repeatRows=1, splitInRow=1)
    tabel.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, pu.MUTED), ('BACKGROUND', (0, 0), (-1, 0), pu.LIGHT_BG),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    return tabel


def _tanda_tangan(validasi, gaya):
    """Kolom tanda tangan; Pengesah hanya untuk lonjakan. Tidak terpotong antarhalaman."""
    orang = [('Validator', validasi.validator), ('Pengumpul data', validasi.pengumpul)]
    if validasi.pemicu == 'LONJAKAN':
        orang.append(('Pengesah', validasi.disahkan_oleh))
    tengah = gaya['ttd']
    tabel = Table([
        [Paragraph(jabatan, tengah) for jabatan, _ in orang],
        [Spacer(1, 18 * mm) for _ in orang],
        [Paragraph(f'( {_teks(nama_tampil(u)) if u else "........................"} )', tengah)
         for _, u in orang],
    ], colWidths=[165 * mm / len(orang)] * len(orang))
    tabel.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    return KeepTogether([Spacer(1, 3 * mm), Paragraph('Tanda tangan', gaya['label']), tabel])


def bav_pdf(validasi):
    """PDF berita acara satu validasi; isinya keadaan yang tersimpan pada baris validasi."""
    gaya = _gaya()
    rs = RumahSakitProfile.objects.first()
    indikator = validasi.indikator
    # Verifikasi kasus yang disahkan tercatat lebih dulu sebagai menunggu pengesahan.
    status_awal = 'MENUNGGU_PENGESAHAN' if validasi.disahkan_at else validasi.status
    periode = f'{BULAN_NAMA[validasi.bulan - 1]} {validasi.tahun}'
    if validasi.periode_mulai and validasi.periode_selesai:
        periode += (f' (audit {validasi.periode_mulai:%d/%m/%Y} sampai '
                    f'{validasi.periode_selesai:%d/%m/%Y})')

    isi = [Paragraph(_teks(rs.name if rs else 'Rumah Sakit'), gaya['rs'])]
    alamat = ' | '.join(b for b in (getattr(rs, 'alamat', ''), getattr(rs, 'kota', '')) if b)
    if alamat:
        isi.append(Paragraph(_teks(alamat), gaya['kecil']))
    isi += [
        Paragraph('BERITA ACARA VALIDASI DATA INDIKATOR MUTU', gaya['judul']),
        Paragraph(f'Nomor: <b>{_teks(validasi.nomor_berita_acara)}</b>', gaya['kecil']),
        HRFlowable(width='100%', thickness=1.2, color=pu.TEAL, spaceBefore=4, spaceAfter=8),
    ]

    def bagian(judul, baris):
        isi.append(pu._section_header(judul, gaya))
        isi.append(pu._kv_table([(label, _teks(nilai)) for label, nilai in baris], gaya))
        isi.append(Spacer(1, 3 * mm))

    bagian('Indikator dan periode', [
        ('Unit', indikator.unit.name if indikator.unit else None),
        ('Indikator', f'{indikator.kode_indikator} - {indikator.nama_indikator}'),
        ('Periode', periode),
        ('Pemicu', validasi.get_pemicu_display()),
        ('Metode', validasi.get_metode_display()),
    ])
    bagian('Hasil validasi', _baris_hasil(validasi) + [
        ('Status saat dicatat', dict(validasi.STATUS_CHOICES)[status_awal]),
        ('Waktu dicatat', _waktu(validasi.waktu)),
    ] + ([('Seed sampel acak', validasi.seed_acak)] if validasi.seed_acak else []))
    if validasi.penjelasan_kasus:
        isi.append(pu._section_header('Penjelasan kasus', gaya))
        isi.append(_tabel_kasus(validasi.penjelasan_kasus, gaya))
        isi.append(Spacer(1, 3 * mm))
    if validasi.catatan:
        # Paragraph biasa, bukan sel tabel: catatan panjang dapat berlanjut ke halaman berikut.
        isi += [pu._section_header('Catatan validator', gaya),
                Paragraph(_teks(validasi.catatan), gaya['value']), Spacer(1, 3 * mm)]
    bagian('Pelaksana dan pengesahan', [
        ('Validator', _nama(validasi.validator)),
        ('Pengumpul data', _nama(validasi.pengumpul)),
        ('Pengesah', _nama(validasi.disahkan_oleh)),
        ('Tanggal pengesahan', _waktu(validasi.disahkan_at)),
    ])
    isi.append(_tanda_tangan(validasi, gaya))

    buf = BytesIO()
    SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
        bottomMargin=18 * mm, title=validasi.nomor_berita_acara,
    ).build(isi)
    return buf.getvalue()
