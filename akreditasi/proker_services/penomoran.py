"""Penomoran dokumen program kerja dengan satu penghitung terkunci."""
import re

from django.db import transaction

from akreditasi.proker_models import NomorDokumenProker

PREFIX_JENIS = {
    'PRG_RS': 'PRG-RS',
    'PRG_BID': 'PRG-BID',
    'PRG_INST': 'PRG-INST',
    'RK_UNIT': 'RK-UNIT',
}
_AKHIRAN_REVISI = re.compile(r'/Rev\.\d+$')


def naikkan(jenis, kode_unit, tahun):
    """Naikkan penghitung (jenis, kode_unit, tahun) dengan kunci baris; kembalikan nilai barunya."""
    with transaction.atomic():
        penghitung, _ = NomorDokumenProker.objects.select_for_update().get_or_create(
            jenis=jenis, kode_unit=kode_unit, tahun=tahun)
        penghitung.terakhir += 1
        penghitung.save(update_fields=['terakhir'])
        return penghitung.terakhir


def nomor_berikut(jenis, unit, tahun):
    """Nomor dokumen berikutnya: {PREFIX}-{KODE_UNIT}-{TAHUN}-{NN}; PRG-RS tanpa kode unit."""
    prefix = PREFIX_JENIS[jenis]
    kode = '' if jenis == 'PRG_RS' else unit.code.upper()
    nn = naikkan(jenis, kode, tahun)
    bagian = [prefix] + ([kode] if kode else []) + [str(tahun), f'{nn:02d}']
    return '-'.join(bagian)


def nomor_revisi(program):
    """Nomor dasar ditambah akhiran /Rev.N tanpa menggandakan akhiran."""
    dasar = _AKHIRAN_REVISI.sub('', program.nomor)
    return f'{dasar}/Rev.{program.revisi}'
