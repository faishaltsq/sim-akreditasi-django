"""Impor paket dan aturan pemetaan INA-CBG dari berkas Excel milik rumah sakit."""
import datetime
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from openpyxl import load_workbook

from pasien.casemix_models import AturanPemetaanCbg, PaketInaCbg
from pasien.services.shadow_billing import normalisasi_kode

KOLOM_PAKET = ['kode', 'deskripsi', 'tarif', 'kelas', 'regional', 'versi_tarif', 'berlaku_dari', 'berlaku_sampai']
KOLOM_ATURAN = ['icd10_awalan', 'icd9_awalan', 'paket_kode', 'kelas', 'regional', 'versi_tarif', 'prioritas']


class Cacat(Exception):
    """Baris tidak sah; pesan menjadi alasan di laporan."""


class Batalkan(Exception):
    """Dipakai untuk membatalkan transaksi pada --dry-run."""


def _teks(nilai, nama, maks, wajib=False):
    if nilai is None:
        teks = ''
    elif isinstance(nilai, float) and nilai.is_integer():
        teks = str(int(nilai))
    else:
        teks = str(nilai).strip()
    if wajib and not teks:
        raise Cacat(f'{nama} wajib diisi')
    if len(teks) > maks:
        raise Cacat(f'{nama} melebihi {maks} karakter')
    return teks


def _kode_icd(nilai, nama, wajib=False):
    # Sel angka kehilangan digit (47.10 menjadi 47.1), jadi kode ICD wajib sel teks.
    if isinstance(nilai, (bool, int, float, Decimal)):
        raise Cacat('kode ICD harus berupa teks')
    teks = normalisasi_kode(nilai)
    if wajib and not teks:
        raise Cacat(f'{nama} wajib diisi')
    if len(teks) > 10:
        raise Cacat(f'{nama} melebihi 10 karakter')
    return teks


def _tarif(nilai):
    if nilai is None or str(nilai).strip() == '' or isinstance(nilai, bool):
        raise Cacat('tarif wajib diisi')
    try:
        d = Decimal(str(nilai).strip())
    except InvalidOperation:
        raise Cacat('tarif bukan angka')
    if not d.is_finite():
        raise Cacat('tarif bukan angka')
    if d < 0:
        raise Cacat('tarif tidak boleh negatif')
    n = d.normalize()
    digit, eksponen = n.as_tuple().digits, n.as_tuple().exponent
    if eksponen < -2:
        raise Cacat('tarif maksimal 2 desimal')
    if len(digit) + eksponen > 12 and n != 0:
        raise Cacat('tarif maksimal 12 digit bulat')
    return d.quantize(Decimal('0.01'))


def _tanggal(nilai, nama, wajib=False):
    if nilai is None or str(nilai).strip() == '':
        if wajib:
            raise Cacat(f'{nama} wajib diisi')
        return None
    if isinstance(nilai, datetime.datetime):
        return nilai.date()
    if isinstance(nilai, datetime.date):
        return nilai
    try:
        return datetime.date.fromisoformat(str(nilai).strip())
    except ValueError:
        raise Cacat(f'{nama} bukan tanggal sah (pakai sel tanggal atau YYYY-MM-DD)')


def _prioritas(nilai):
    if nilai is None or str(nilai).strip() == '':
        return 100
    if isinstance(nilai, bool):
        raise Cacat('prioritas bukan bilangan bulat')
    try:
        d = Decimal(str(nilai).strip())
    except InvalidOperation:
        raise Cacat('prioritas bukan bilangan bulat')
    if not d.is_finite() or d != d.to_integral_value():
        raise Cacat('prioritas bukan bilangan bulat')
    if not 0 <= d <= 32767:
        raise Cacat('prioritas harus 0 sampai 32767')
    return int(d)


class Command(BaseCommand):
    help = (
        'Impor paket dan aturan pemetaan INA-CBG dari berkas Excel (.xlsx). Tidak ada data tarif bawaan. '
        'Lembar "Paket" berkolom: kode, deskripsi, tarif, kelas, regional, versi_tarif, berlaku_dari, '
        'berlaku_sampai. Lembar "Aturan" berkolom: icd10_awalan, icd9_awalan, paket_kode, kelas, regional, '
        'versi_tarif, prioritas. Kolom icd10_awalan dan icd9_awalan wajib sel berformat Teks (sel angka '
        'ditolak karena 47.10 tersimpan sebagai 47.1). Baris cacat dilaporkan dan dilewati; baris sah tetap masuk. '
        'Aman diulang (upsert).'
    )

    def add_arguments(self, parser):
        parser.add_argument('berkas', help='Jalur berkas .xlsx')
        parser.add_argument('--dry-run', action='store_true', help='Hitung dan laporkan tanpa menulis.')

    def handle(self, *args, **opts):
        try:
            wb = load_workbook(opts['berkas'], read_only=True, data_only=True)
        except Exception as exc:
            raise CommandError(f'Berkas tidak dapat dibuka: {exc}')
        try:
            for nama in ('Paket', 'Aturan'):
                if nama not in wb.sheetnames:
                    raise CommandError(f'Lembar "{nama}" tidak ditemukan')
            baris_paket = self._baca(wb['Paket'], KOLOM_PAKET)
            baris_aturan = self._baca(wb['Aturan'], KOLOM_ATURAN)
        finally:
            wb.close()
        try:
            with transaction.atomic():
                self._tulis('Paket', baris_paket, self._paket)
                self._tulis('Aturan', baris_aturan, self._aturan)
                if opts['dry_run']:
                    raise Batalkan
        except Batalkan:
            self.stdout.write('Dry run: tidak ada data ditulis.')

    def _baca(self, ws, kolom):
        rows = ws.iter_rows(values_only=True)
        kepala = next(rows, None)
        kepala = [str(h).strip().lower() if h is not None else '' for h in (kepala or [])]
        hilang = [k for k in kolom if k not in kepala]
        if hilang:
            raise CommandError(f'Lembar "{ws.title}" tidak punya kolom: {", ".join(hilang)}')
        indeks = {k: kepala.index(k) for k in kolom}
        hasil = []
        for no, row in enumerate(rows, start=2):
            if row is None or all(c is None or str(c).strip() == '' for c in row):
                continue
            hasil.append((no, {k: (row[i] if i < len(row) else None) for k, i in indeks.items()}))
        return hasil

    def _tulis(self, nama, baris, fungsi):
        dibuat = diperbarui = 0
        cacat = []
        for no, data in baris:
            try:
                with transaction.atomic():
                    dibuat_baru = fungsi(data)
                if dibuat_baru:
                    dibuat += 1
                else:
                    diperbarui += 1
            except Cacat as exc:
                cacat.append(f'Lembar {nama} baris {no}: {exc}')
            except DatabaseError as exc:
                cacat.append(f'Lembar {nama} baris {no}: galat basis data ({type(exc).__name__})')
        self.stdout.write(f'Lembar {nama}: dibuat {dibuat}, diperbarui {diperbarui}, cacat {len(cacat)}')
        for baris_cacat in cacat:
            self.stdout.write(baris_cacat)

    def _paket(self, d):
        kunci = dict(
            kode=_teks(d['kode'], 'kode', 20, wajib=True),
            kelas=_teks(d['kelas'], 'kelas', 10),
            regional=_teks(d['regional'], 'regional', 20),
            versi_tarif=_teks(d['versi_tarif'], 'versi_tarif', 40, wajib=True),
        )
        nilai = dict(
            deskripsi=_teks(d['deskripsi'], 'deskripsi', 300, wajib=True),
            tarif=_tarif(d['tarif']),
            berlaku_dari=_tanggal(d['berlaku_dari'], 'berlaku_dari', wajib=True),
            berlaku_sampai=_tanggal(d['berlaku_sampai'], 'berlaku_sampai'),
        )
        if nilai['berlaku_sampai'] and nilai['berlaku_sampai'] < nilai['berlaku_dari']:
            raise Cacat('berlaku_sampai lebih awal dari berlaku_dari')
        _, dibuat = PaketInaCbg.objects.update_or_create(defaults=nilai, **kunci)
        return dibuat

    def _aturan(self, d):
        icd10 = _kode_icd(d['icd10_awalan'], 'icd10_awalan', wajib=True)
        icd9 = _kode_icd(d['icd9_awalan'], 'icd9_awalan')
        kunci_paket = dict(
            kode=_teks(d['paket_kode'], 'paket_kode', 20, wajib=True),
            kelas=_teks(d['kelas'], 'kelas', 10),
            regional=_teks(d['regional'], 'regional', 20),
            versi_tarif=_teks(d['versi_tarif'], 'versi_tarif', 40, wajib=True),
        )
        prioritas = _prioritas(d['prioritas'])
        paket = PaketInaCbg.objects.filter(**kunci_paket).first()
        if paket is None:
            raise Cacat('paket tidak ditemukan untuk kode/kelas/regional/versi_tarif tersebut')
        _, dibuat = AturanPemetaanCbg.objects.update_or_create(
            icd10_awalan=icd10, icd9_awalan=icd9, paket=paket, defaults={'prioritas': prioritas},
        )
        return dibuat
