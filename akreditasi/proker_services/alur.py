"""Alur status Program Kerja Unit: transisi, pelaku, gatekeeping, penetapan berantai, revisi."""
import importlib
import importlib.util

from django.db import transaction

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_akses import (
    bisa_setujui, bisa_sunting, kepala_di, kepala_l1, peran_penyunting,
)
from akreditasi.proker_models import PersetujuanProker, ProgramKerja
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.proker_services.penomoran import nomor_revisi

AKSI_URUT = ('AJUKAN', 'SETUJUI', 'TERUSKAN', 'TETAPKAN', 'KEMBALIKAN', 'BUKA_REVISI')
CATATAN_MINIMAL = 10
_DAPAT_DIAJUKAN = ('DRAF', 'DIKEMBALIKAN')

# {(jenis, status_asal, aksi): status_tujuan}
TRANSISI = {
    ('RK_UNIT', 'DRAF', 'AJUKAN'): 'DIAJUKAN',
    ('RK_UNIT', 'DIKEMBALIKAN', 'AJUKAN'): 'DIAJUKAN',
    ('RK_UNIT', 'DIAJUKAN', 'SETUJUI'): 'DISETUJUI',
    ('RK_UNIT', 'DIAJUKAN', 'KEMBALIKAN'): 'DIKEMBALIKAN',
    ('PRG_INST', 'DRAF', 'AJUKAN'): 'DIAJUKAN',
    ('PRG_INST', 'DIKEMBALIKAN', 'AJUKAN'): 'DIAJUKAN',
    ('PRG_INST', 'DIAJUKAN', 'TERUSKAN'): 'DIREVIEW',
    ('PRG_INST', 'DIREVIEW', 'TETAPKAN'): 'DITETAPKAN',
    ('PRG_INST', 'DIAJUKAN', 'KEMBALIKAN'): 'DIKEMBALIKAN',
    ('PRG_INST', 'DIREVIEW', 'KEMBALIKAN'): 'DIKEMBALIKAN',
    ('PRG_BID', 'DRAF', 'AJUKAN'): 'DIAJUKAN',
    ('PRG_BID', 'DIKEMBALIKAN', 'AJUKAN'): 'DIAJUKAN',
    ('PRG_BID', 'DIAJUKAN', 'TETAPKAN'): 'DITETAPKAN',
    ('PRG_BID', 'DIAJUKAN', 'KEMBALIKAN'): 'DIKEMBALIKAN',
    ('PRG_RS', 'DRAF', 'TETAPKAN'): 'DITETAPKAN',
}
for _jenis in ('PRG_RS', 'PRG_BID', 'PRG_INST', 'RK_UNIT'):
    TRANSISI[(_jenis, 'DITETAPKAN', 'BUKA_REVISI')] = 'DRAF'

PESAN_PELAKU = {
    'AJUKAN': 'Anda tidak berwenang mengajukan program kerja ini.',
    'SETUJUI': 'Hanya kepala unit induk yang dapat menyetujui program kerja ini.',
    'TERUSKAN': 'Hanya kepala unit induk yang dapat meneruskan program kerja ini.',
    'TETAPKAN': 'Hanya kepala unit tingkat rumah sakit yang dapat menetapkan program kerja ini.',
    'KEMBALIKAN': 'Anda tidak berwenang mengembalikan program kerja ini.',
    'BUKA_REVISI': 'Hanya kepala unit tingkat rumah sakit yang dapat membuka revisi.',
}


class AlurDitolak(Exception):
    """Aksi alur ditolak; pesan siap ditampilkan kepada pengguna."""


# Registri gatekeeping. Setiap pemeriksa menyaring program.jenis sendiri.
PEMERIKSA_AJUKAN = []
PERINGATAN_AJUKAN = []
MODUL_PEMERIKSA = (
    'akreditasi.proker_services.prioritas',
    'akreditasi.proker_services.validasi',
    'akreditasi.proker_services.evaluasi',
    'akreditasi.proker_services.kegiatan',
)


def _daftar(registri, fn):
    for i, ada in enumerate(registri):
        if ada.__name__ == fn.__name__:
            registri[i] = fn
            return fn
    registri.append(fn)
    return fn


def daftarkan_pemeriksa(fn):
    """Daftarkan pemeriksa penghalang pengajuan; idempoten menurut fn.__name__."""
    return _daftar(PEMERIKSA_AJUKAN, fn)


def daftarkan_peringatan(fn):
    """Daftarkan pemeriksa peringatan (tidak menghalangi); idempoten menurut fn.__name__."""
    return _daftar(PERINGATAN_AJUKAN, fn)


def muat_pemeriksa():
    """Impor lazy modul pendaftar; modul yang belum ada dilewati, galat di dalamnya naik."""
    for nama in MODUL_PEMERIKSA:
        if importlib.util.find_spec(nama) is not None:
            importlib.import_module(nama)


def semua_rk_unit_disetujui(program):
    """P5: PRG-INST tidak dapat diajukan bila ada RK-UNIT turunan yang belum disetujui
    (berstatus Disetujui atau Ditetapkan dianggap memenuhi; Ditetapkan muncul setelah BUKA_REVISI)."""
    if program.jenis != 'PRG_INST':
        return []
    belum = program.turunan.filter(jenis='RK_UNIT').exclude(status__in=('DISETUJUI', 'DITETAPKAN')).order_by('nomor')
    return [
        f'RK-UNIT {rk.nomor} masih berstatus {rk.get_status_display()}; '
        'semua RK-UNIT turunan harus disetujui atau ditetapkan lebih dulu.'
        for rk in belum
    ]


def unit_l4_tanpa_rk_unit(program):
    """P5 (peringatan): unit L4 di bawah instalasi yang belum punya RK-UNIT tahun ini."""
    if program.jenis != 'PRG_INST':
        return []
    sudah = ProgramKerja.objects.filter(jenis='RK_UNIT', tahun=program.tahun).values('unit_id')
    unit = UnitKerja.objects.filter(
        induk_proker_id=program.unit_id, jenjang_proker=4, is_active=True,
    ).exclude(pk__in=sudah).order_by('name')
    return [f'Unit {u.name} belum memiliki RK-UNIT tahun {program.tahun}.' for u in unit]


def indikator_masih_usulan(program):
    """Peringatan: indikator program yang belum diputus tidak ditawarkan sebagai usulan Tahap 7."""
    if program.jenis not in ('RK_UNIT', 'PRG_INST'):
        return []
    n = program.indikator.filter(status_penetapan='USULAN').count()
    if not n:
        return []
    return [f'{n} indikator masih berstatus Usulan; belum disetujui, sehingga tidak ditawarkan '
            'sebagai usulan kegiatan baru di Tahap 7.']


daftarkan_pemeriksa(semua_rk_unit_disetujui)
daftarkan_peringatan(unit_l4_tanpa_rk_unit)
daftarkan_peringatan(indikator_masih_usulan)


def _kumpulkan(registri, program):
    pesan = []
    for fn in list(registri):
        pesan.extend(fn(program))
    return pesan


def peringatan_ajukan(program):
    """Peringatan yang tidak menghalangi pengajuan."""
    muat_pemeriksa()
    return _kumpulkan(PERINGATAN_AJUKAN, program)


def _kepala_induk(user, unit):
    """Kepala unit induk perencanaan; tidak pernah memanggil bisa_setujui dengan None."""
    return unit.induk_proker_id is not None and bisa_setujui(user, unit)


def _penyetuju_langkah(user, program):
    """Penyetuju pada langkah yang sedang berjalan (dasar aksi KEMBALIKAN)."""
    if program.jenis in ('RK_UNIT', 'PRG_INST') and program.status == 'DIAJUKAN':
        return _kepala_induk(user, program.unit)
    if (program.jenis == 'PRG_INST' and program.status == 'DIREVIEW') or (
            program.jenis == 'PRG_BID' and program.status == 'DIAJUKAN'):
        return kepala_l1(user)
    return False


def _pelaku_sah(user, program, aksi):
    """Satu-satunya tempat keputusan siapa boleh melakukan aksi apa."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if aksi == 'AJUKAN':
        return bisa_sunting(user, program.unit, program.status)
    if user.is_superuser:
        return False
    if aksi in ('SETUJUI', 'TERUSKAN'):
        return _kepala_induk(user, program.unit)
    if aksi in ('TETAPKAN', 'BUKA_REVISI'):
        return kepala_l1(user)
    if aksi == 'KEMBALIKAN':
        return _penyetuju_langkah(user, program)
    return False


def _jenjang_pelaku(program, aksi):
    """Jenjang unit yang diwakili pelaku pada jejak."""
    if aksi == 'AJUKAN':
        return program.unit.jenjang_proker
    if aksi in ('TETAPKAN', 'BUKA_REVISI'):
        return 1
    if aksi == 'KEMBALIKAN' and program.status == 'DIREVIEW':
        return 1
    if aksi == 'KEMBALIKAN' and program.jenis == 'PRG_BID':
        return 1
    induk = program.unit.induk_proker
    return induk.jenjang_proker if induk is not None else None


def aksi_tersedia(program, user):
    """Aksi yang dapat dilakukan pengguna pada status program saat ini (untuk tombol)."""
    return [
        aksi for aksi in AKSI_URUT
        if (program.jenis, program.status, aksi) in TRANSISI and _pelaku_sah(user, program, aksi)
    ]


def _tulis_jejak(program, aksi, user, jenjang, catatan, detail):
    # Selain mengajukan, semua aksi hanya untuk kepala unit (lihat ``_pelaku_sah``).
    peran = peran_penyunting(user, program.unit) if aksi == 'AJUKAN' else 'KEPALA_UNIT'
    nama = nama_tampil(user)
    PersetujuanProker.objects.create(
        program=program, aksi=aksi, oleh=user, jenjang_pelaku=jenjang, catatan=catatan,
        nama_pelaku=nama[:200], peran_pelaku=peran)
    AuditLog.objects.create(
        user=user, aksi='UPDATE', model_name='ProgramKerja', object_repr=program.nomor,
        detail=detail)


def _tetapkan_berantai(program, user):
    """Penetapan PRG-INST menetapkan RK-UNIT turunan yang berstatus DISETUJUI."""
    turunan = program.turunan.select_for_update().filter(jenis='RK_UNIT', status='DISETUJUI')
    for rk in turunan:
        rk.status = 'DITETAPKAN'
        rk.save(update_fields=['status', 'diubah_at'])
        _tulis_jejak(
            rk, 'TETAPKAN', user, 1, f'Ikut penetapan {program.nomor}',
            f'TETAPKAN {rk.nomor}: ikut penetapan {program.nomor}.')


def jalankan_aksi(program, aksi, user, catatan=''):
    """Jalankan satu aksi alur secara atomik pada baris program yang terkunci."""
    if aksi not in AKSI_URUT:
        raise AlurDitolak('Aksi tidak dikenal.')
    muat_pemeriksa()
    catatan = (catatan or '').strip()
    with transaction.atomic():
        terkini = ProgramKerja.objects.select_for_update().get(pk=program.pk)
        tujuan = TRANSISI.get((terkini.jenis, terkini.status, aksi))
        if tujuan is None:
            if terkini.terkunci:
                raise AlurDitolak('Program kerja sudah ditetapkan dan terkunci; buka revisi untuk mengubahnya.')
            raise AlurDitolak(
                f'Aksi {aksi} tidak dapat dilakukan pada program berstatus {terkini.get_status_display()}.')
        if not _pelaku_sah(user, terkini, aksi):
            raise AlurDitolak(PESAN_PELAKU[aksi])
        if aksi in ('KEMBALIKAN', 'BUKA_REVISI') and len(catatan) < CATATAN_MINIMAL:
            raise AlurDitolak(f'Catatan wajib diisi, minimal {CATATAN_MINIMAL} karakter.')
        if aksi == 'AJUKAN':
            penghalang = _kumpulkan(PEMERIKSA_AJUKAN, terkini)
            if penghalang:
                raise AlurDitolak(' '.join(penghalang))
        asal = terkini.status
        jenjang = _jenjang_pelaku(terkini, aksi)
        terkini.status = tujuan
        bidang = ['status', 'diubah_at']
        if aksi == 'BUKA_REVISI':
            terkini.revisi += 1
            terkini.nomor = nomor_revisi(terkini)
            bidang += ['revisi', 'nomor']
        terkini.save(update_fields=bidang)
        _tulis_jejak(
            terkini, aksi, user, jenjang, catatan,
            f'{aksi} {terkini.nomor}: {asal} menjadi {tujuan}.')
        if aksi == 'TETAPKAN' and terkini.jenis == 'PRG_INST':
            _tetapkan_berantai(terkini, user)
    program.status, program.revisi, program.nomor = terkini.status, terkini.revisi, terkini.nomor
    return program
