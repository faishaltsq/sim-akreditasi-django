"""Ekspor .xlsx program kerja: RAB (satu program atau konsolidasi) dan matriks Renop.

Semua angka berasal dari layanan proker; total ditulis sebagai angka, bukan rumus. Teks isian
pengguna tidak pernah tersimpan sebagai sel rumus (``_tulis``).
"""
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

from akreditasi.proker_models import ItemRAB
from akreditasi.proker_services.dokumen import (
    BULAN_GANTT, TANDA_DRAF, TANDA_JADWAL, teks_dicetak,
)
from akreditasi.proker_services.kegiatan import (
    jumlah_konsolidasi, matriks_gantt, rab_konsolidasi, total_rab_program,
)

#: Batas teks satu sel Excel dan panjang nama sheet.
TEKS_MAKS = 32767
NAMA_SHEET_MAKS = 31
_AWAL_RUMUS = ('=', '+', '-', '@', '\t', '\r')
#: Bukan karakter XML; lolos dari ILLEGAL_CHARACTERS_RE milik openpyxl.
_BUKAN_XML = str.maketrans('', '', '\ufffe\uffff')
_TEBAL = Font(bold=True)
_ISIAN_KEPALA = PatternFill('solid', fgColor='E2E8F0')
_BUNGKUS = Alignment(wrap_text=True, vertical='top')
#: Judul dan waktu cetak meluber ke sel kosong di kanannya, tidak dilipat di kolom A yang sempit.
_UTUH = Alignment(vertical='top')
#: Penanda "lingkup belum disebut": konsolidasi tidak punya bawaan yang membuka semuanya.
_WAJIB = object()


def _bersih(teks):
    return ILLEGAL_CHARACTERS_RE.sub('', str(teks)).translate(_BUKAN_XML)


def teks_sel_aman(teks):
    """Teks isian untuk satu sel: tanpa karakter kontrol, rumus diberi awalan ``'``."""
    teks = _bersih(teks)
    if teks.startswith(_AWAL_RUMUS):
        teks = "'" + teks
    if len(teks) > TEKS_MAKS:
        teks = teks[:TEKS_MAKS - 3] + '...'
    return teks


def _tulis(ws, baris, tebal=False):
    """Tambah satu baris; angka tetap angka, teks selalu bertipe teks."""
    nomor = ws.max_row + 1 if ws['A1'].value else 1  # baris pertama selalu judul
    for kolom, nilai in enumerate(baris, 1):
        sel = ws.cell(nomor, kolom)
        if isinstance(nilai, Decimal):
            nilai = nilai.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            bulat = nilai == nilai.to_integral_value()
            sel.value = int(nilai) if bulat else float(nilai)
            sel.number_format = '#,##0' if bulat else '#,##0.00'
        elif isinstance(nilai, str):
            if nilai:
                sel.value = teks_sel_aman(nilai)
                # openpyxl menebak "#N/A" dan sejenisnya sebagai galat.
                sel.data_type = 's'
        else:
            sel.value = nilai
        sel.alignment = _BUNGKUS
        if tebal:
            sel.font = _TEBAL
    return nomor


def _kepala_tabel(ws, judul):
    nomor = _tulis(ws, judul, tebal=True)
    for sel in ws[nomor]:
        sel.fill = _ISIAN_KEPALA
    ws.freeze_panes = f'A{nomor + 1}'  # teks, agar tidak membuat sel kosong
    ws.print_title_rows = f'{nomor}:{nomor}'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0  # selebar satu halaman, tingginya sebanyak perlu


def _identitas(ws, judul, program, dicetak):
    ws.cell(_tulis(ws, [judul], tebal=True), 1).alignment = _UTUH
    _tulis(ws, ['Nomor Dokumen', program.nomor])
    _tulis(ws, ['Unit Kerja', program.unit.name])
    _tulis(ws, ['Tahun Anggaran', program.tahun])
    _tulis(ws, ['Status', program.get_status_display()])
    ws.cell(_tulis(ws, [dicetak]), 1).alignment = _UTUH
    if program.status != 'DITETAPKAN':
        _tulis(ws, [TANDA_DRAF], tebal=True)
    _tulis(ws, [''])


def _lebar(ws, *lebar):
    for nomor, nilai in enumerate(lebar):
        ws.column_dimensions[chr(ord('A') + nomor)].width = nilai


def _nama_sheet(nama, terpakai):
    """Nama sheet yang sah dan unik (tanpa membedakan huruf besar)."""
    bersih = ''.join(' ' if c in '[]:*?/\\' else c for c in _bersih(nama))
    bersih = ' '.join(bersih.split()).strip("' ") or 'Unit'
    n, hasil = 1, bersih[:NAMA_SHEET_MAKS].rstrip("' ")
    # "History" nama cadangan Excel.
    while hasil.lower() in terpakai or hasil.lower() == 'history':
        n += 1
        akhiran = f' ({n})'
        hasil = bersih[:NAMA_SHEET_MAKS - len(akhiran)].rstrip("' ") + akhiran
    terpakai.add(hasil.lower())
    return hasil


def _sheet_rab(ws, program, item, total, dicetak):
    _lebar(ws, 40, 40, 10, 12, 18, 18, 12)
    _identitas(ws, f'Rencana Anggaran Biaya Tahun {program.tahun}', program, dicetak)
    _kepala_tabel(ws, [
        'Kegiatan', 'Uraian', 'Volume', 'Satuan', 'Harga Satuan', 'Total', 'Kode COA'])
    for i in item:
        _tulis(ws, [
            f'{i.kegiatan.urutan}. {i.kegiatan.rincian}', i.uraian, i.volume, i.satuan,
            i.harga_satuan, i.total, i.kode_coa])
    _tulis(ws, ['Total', '', '', '', '', total, ''], tebal=True)


def _item_per_program(program_ids):
    """``{id program: [item RAB]}`` dalam satu kueri."""
    hasil = {pk: [] for pk in program_ids}
    for i in ItemRAB.objects.filter(kegiatan__program_id__in=hasil).select_related(
            'kegiatan').order_by('kegiatan__urutan', 'kegiatan_id', 'pk'):
        hasil[i.kegiatan.program_id].append(i)
    return hasil


def _ringkasan(ws, program, turunan, total_sendiri, dicetak):
    _lebar(ws, 48, 34, 16, 20)
    _identitas(ws, f'Ringkasan Konsolidasi RAB Tahun {program.tahun}', program, dicetak)
    _kepala_tabel(ws, ['Unit', 'Nomor Program', 'Status', 'Total'])
    _tulis(ws, [program.unit.name, program.nomor, program.get_status_display(), total_sendiri])
    # Yang sudah ditetapkan dipisah dari yang belum (F8-R25).
    for b in sorted(turunan, key=lambda b: b['program'].status != 'DITETAPKAN'):
        p = b['program']
        _tulis(ws, [b['unit'].name, p.nomor, p.get_status_display(), b['total']])
    jumlah = jumlah_konsolidasi(turunan)
    _tulis(ws, [''])
    for label, nilai in (
            ('Total program unit ini', total_sendiri),
            ('Total unit di bawahnya yang sudah ditetapkan', jumlah['ditetapkan']),
            ('Total unit di bawahnya yang belum ditetapkan',
             jumlah['semua'] - jumlah['ditetapkan']),
            ('Total keseluruhan', total_sendiri + jumlah['semua'])):
        _tulis(ws, [label, '', '', nilai], tebal=True)


def _bytes(buku):
    buf = BytesIO()
    buku.save(buf)
    return buf.getvalue()


def rab_xlsx(program, konsolidasi: bool = False, unit_terbaca=_WAJIB) -> bytes:
    """RAB program; ``konsolidasi`` menambah ringkasan dan satu sheet per program unit turunan.

    ``unit_terbaca`` (wajib bila konsolidasi) adalah ``unit_lingkup_baca`` pengguna; None berarti
    semua unit. Rincian item hanya untuk unit itu, sama dengan tautan di Tahap 7; unit lain hanya
    tampil di Ringkasan.
    """
    if konsolidasi and unit_terbaca is _WAJIB:
        raise TypeError('rab_xlsx konsolidasi wajib menyebut unit_terbaca.')
    buku = Workbook()
    ws = buku.active
    total = total_rab_program(program)
    dicetak = teks_dicetak()
    if not konsolidasi:
        ws.title = 'RAB'
        _sheet_rab(
            ws, program, _item_per_program([program.pk])[program.pk], total, dicetak)
        return _bytes(buku)
    turunan = rab_konsolidasi(program)
    ws.title = 'Ringkasan'
    _ringkasan(ws, program, turunan, total, dicetak)
    terbuka = [b for b in turunan if unit_terbaca is None or b['unit'].pk in unit_terbaca]
    item = _item_per_program([program.pk, *[b['program'].pk for b in terbuka]])
    terpakai = {'ringkasan'}
    for p, nilai in [(program, total), *[(b['program'], b['total']) for b in terbuka]]:
        _sheet_rab(
            buku.create_sheet(_nama_sheet(p.unit.name, terpakai)), p, item[p.pk], nilai, dicetak)
    return _bytes(buku)


def renop_xlsx(program) -> bytes:
    """Matriks kegiatan x 12 bulan; bulan terjadwal ditandai ``TANDA_JADWAL``."""
    buku = Workbook()
    ws = buku.active
    ws.title = 'Renop'
    _lebar(ws, 16, 48, *[6] * 12, 28)
    _identitas(
        ws, f'Matriks Rencana Operasional Tahun {program.tahun}', program, teks_dicetak())
    _kepala_tabel(ws, ['No', 'Kegiatan', *BULAN_GANTT, 'Penanggung Jawab'])
    for b in matriks_gantt(program):
        _tulis(ws, [
            b['kegiatan'].urutan, b['kegiatan'].rincian,
            *[TANDA_JADWAL if ada else '' for ada in b['bulan']], b['pj']])
    return _bytes(buku)
