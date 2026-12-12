"""Impor nilai rujukan laboratorium dari Excel. Baris masuk belum disahkan."""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from klinis.models import ItemPenunjang, NilaiRujukan

KOLOM = ['kode_item', 'parameter', 'satuan', 'jk', 'usia_min_hari', 'usia_maks_hari',
         'batas_bawah', 'batas_atas', 'sumber']


def _teks(v):
    return '' if v is None else str(v).strip()


def _desimal(v):
    if v is None or _teks(v) == '':
        return None
    try:
        return Decimal(str(v).strip())
    except InvalidOperation:
        raise ValueError(f'angka tidak valid: {v!r}')


def _bulat(v, default):
    if v is None or _teks(v) == '':
        return default
    return int(Decimal(str(v).strip()))


class Command(BaseCommand):
    help = 'Impor nilai rujukan dari berkas xlsx (baris masuk belum disahkan).'

    def add_arguments(self, parser):
        parser.add_argument('berkas')
        parser.add_argument('--dry-run', action='store_true', help='Hitung dan laporkan tanpa menulis.')

    def handle(self, *args, **opts):
        try:
            wb = load_workbook(opts['berkas'], read_only=True, data_only=True)
        except Exception as exc:
            raise CommandError(f'Berkas tidak dapat dibaca: {exc}')
        try:
            rows = list(wb.active.iter_rows(values_only=True))
        finally:
            wb.close()
        if not rows:
            raise CommandError('Berkas kosong.')
        header = [_teks(h) for h in rows[0]]
        hilang = [k for k in KOLOM if k not in header]
        if hilang:
            raise CommandError('Kolom tidak ada: ' + ', '.join(hilang))
        idx = {k: header.index(k) for k in KOLOM}
        item_map = {i.kode: i for i in ItemPenunjang.objects.all()}
        dibuat, dilewati = [], []
        ada = {tuple(getattr(r, k) for k in NilaiRujukan.KOLOM_TERKUNCI) for r in NilaiRujukan.objects.all()}
        for no, row in enumerate(rows[1:], start=2):
            if not any(c not in (None, '') for c in row):
                continue
            ambil = {k: (row[i] if i < len(row) else None) for k, i in idx.items()}
            kode = _teks(ambil['kode_item'])
            item = item_map.get(kode)
            if item is None:
                dilewati.append((no, kode, 'kode item tak dikenal'))
                continue
            jk = _teks(ambil['jk']).upper() or 'SEMUA'
            if jk not in ('SEMUA', 'L', 'P'):
                dilewati.append((no, kode, f'jk tidak valid: {jk}'))
                continue
            try:
                baru = NilaiRujukan(
                    item=item, parameter=_teks(ambil['parameter']), satuan=_teks(ambil['satuan']),
                    jenis_kelamin=jk, usia_min_hari=_bulat(ambil['usia_min_hari'], 0),
                    usia_maks_hari=_bulat(ambil['usia_maks_hari'], None),
                    batas_bawah=_desimal(ambil['batas_bawah']), batas_atas=_desimal(ambil['batas_atas']),
                    sumber=_teks(ambil['sumber']))
                baru.clean()
            except ValidationError as exc:
                dilewati.append((no, kode, '; '.join(exc.messages)))
                continue
            except (ValueError, InvalidOperation) as exc:
                dilewati.append((no, kode, str(exc)))
                continue
            kunci = tuple(getattr(baru, k) for k in NilaiRujukan.KOLOM_TERKUNCI)
            if kunci in ada:
                dilewati.append((no, kode, 'duplikat'))
                continue
            ada.add(kunci)
            dibuat.append(baru)
        if not opts['dry_run']:
            with transaction.atomic():
                NilaiRujukan.objects.bulk_create(dibuat)
        for no, kode, alasan in dilewati:
            self.stderr.write(f'Baris {no} dilewati ({alasan}): {kode}')
        awal = 'DRY-RUN: ' if opts['dry_run'] else ''
        self.stdout.write(f'{awal}{len(dibuat)} baris diimpor (belum disahkan), {len(dilewati)} dilewati.')
