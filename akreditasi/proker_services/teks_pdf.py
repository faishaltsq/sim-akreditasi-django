"""Pembersih teks untuk PDF reportlab berfont bawaan (dipakai semua PDF program kerja)."""
import re
import unicodedata
from xml.sax.saxutils import escape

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


def winansi(teks):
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


def teks_aman(nilai):
    """Nilai dinamis yang aman untuk Paragraph: di-escape, baris baru dipertahankan."""
    if nilai is None or nilai == '':
        return '-'
    return escape(winansi(str(nilai).replace('\r\n', '\n'))).replace('\n', '<br/>')
