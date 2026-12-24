"""Tahap 7: kegiatan program kerja, RAB, matriks Gantt, dan usulan kegiatan tanpa AI.

Data ditolak dengan ``ValidationError``; wewenang dan keadaan dengan ``KegiatanDitolak``.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Sum

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_sunting
from akreditasi.proker_models import ItemRAB, KegiatanProker, ProgramIndikator, ProgramKerja
from akreditasi.proker_services import alur
from akreditasi.proker_services.indikator import indikator_disetujui
from akreditasi.proker_services.struktur import cakupan_ids

# [konfirmasi] Bulan bawaan tiap metode pada usulan kegiatan.
JADWAL_BAWAAN = {
    'RAPAT_KOORDINASI': list(range(1, 13)),
    'SENSUS_SIMRS': list(range(1, 13)),
    'TELUSUR_LAPANGAN': [3, 6, 9, 12],
    'IHT': [3, 9],
    'LAINNYA': [],
}
FIELD_ISIAN = (
    'perspektif', 'sasaran_bsc', 'program_indikator', 'masalah', 'mitigasi', 'rincian', 'kelompok',
    'metode', 'jadwal_bulan', 'pj_teks', 'pj_user', 'tanpa_biaya', 'sumber_isian',
)
_SEN = Decimal('0.01')


class KegiatanDitolak(Exception):
    """Kegiatan tidak dapat dibuat; pesan siap tampil."""


def _jumlah_rab(awalan=''):
    """Sum(volume x harga satuan) di basis data; ``awalan`` adalah jalur relasi ke ItemRAB."""
    return Sum(ExpressionWrapper(
        F(f'{awalan}volume') * F(f'{awalan}harga_satuan'),
        output_field=DecimalField(max_digits=30, decimal_places=4)))


def _rupiah_bulat_sen(nilai):
    return Decimal(nilai or 0).quantize(_SEN, rounding=ROUND_HALF_UP)


def total_rab_kegiatan(kegiatan):
    return _rupiah_bulat_sen(kegiatan.rab.aggregate(t=_jumlah_rab())['t'])


def total_rab_program(program):
    return _rupiah_bulat_sen(
        ItemRAB.objects.filter(kegiatan__program=program).aggregate(t=_jumlah_rab())['t'])


def rab_konsolidasi(program):
    """Total RAB tiap program unit turunan pada tahun yang sama: ``{unit, program, total}``.

    Tiap baris hanya berisi RAB program itu sendiri; program induknya tidak ikut dihitung."""
    turunan = (
        ProgramKerja.objects
        .filter(unit_id__in=cakupan_ids(program.unit), tahun=program.tahun)
        .exclude(pk=program.pk)
        .select_related('unit')
        .annotate(total_rab=_jumlah_rab('kegiatan__rab__'))
        .order_by('unit__code', 'pk'))
    return [{'unit': p.unit, 'program': p, 'total': _rupiah_bulat_sen(p.total_rab)} for p in turunan]


def _sebutan(kegiatan):
    rincian = ' '.join(kegiatan.rincian.split())
    if len(rincian) > 60:
        rincian = rincian[:57] + '...'
    return f'Kegiatan {kegiatan.urutan} ({rincian})' if rincian else f'Kegiatan {kegiatan.urutan}'


def peringatan_rab(program):
    """Peringatan (bukan penghalang): kegiatan berbiaya tanpa rincian RAB pada mode Usulan RAB."""
    if program.mode_anggaran != 'USULAN_RAB':
        return []
    return [
        f'{_sebutan(k)} belum memiliki rincian RAB; isi item RAB atau tandai tanpa biaya.'
        for k in program.kegiatan.filter(tanpa_biaya=False, rab__isnull=True)
    ]


pemeriksa_rab = peringatan_rab


def peringatan_indikator_ditolak(program):
    daftar = program.kegiatan.filter(
        program_indikator__status_penetapan='DITOLAK',
    ).select_related('program_indikator__indikator')
    return [
        f'{_sebutan(k)} memakai indikator {k.program_indikator.indikator.kode_indikator} '
        'yang sudah ditolak.'
        for k in daftar
    ]


def matriks_gantt(program):
    """Baris Gantt: ``{kegiatan, bulan: 12 bool (Januari sampai Desember), pj}``."""
    hasil = []
    for k in program.kegiatan.select_related('pj_user'):
        pj = k.pj_teks
        if not pj and k.pj_user:
            pj = k.pj_user.get_full_name() or k.pj_user.username
        jadwal = k.jadwal_bulan or []
        hasil.append({'kegiatan': k, 'bulan': [b in jadwal for b in range(1, 13)], 'pj': pj})
    return hasil


def saran_perspektif(kegiatan):
    """Perspektif dari sasaran BSC terpilih, atau None; hanya saran."""
    return kegiatan.sasaran_bsc.perspektif if kegiatan.sasaran_bsc_id else None


def imut_untuk_bsc(program):
    return indikator_disetujui(program)


def _kunci_program(program, user):
    """Baris program yang terkunci dan boleh disunting pengguna; panggil di dalam transaksi."""
    terkini = ProgramKerja.objects.select_for_update().get(pk=program.pk)
    if not bisa_sunting(user, terkini.unit, terkini.status):
        raise KegiatanDitolak(
            'Anda tidak berwenang mengubah kegiatan program kerja ini, atau statusnya tidak dapat '
            'disunting.')
    return terkini


def _simpan(program, data, user):
    urutan = program.kegiatan.order_by('-urutan').values_list('urutan', flat=True).first() or 0
    kegiatan = KegiatanProker(
        program=program, urutan=urutan + 1, **{f: data[f] for f in FIELD_ISIAN if f in data})
    kegiatan.full_clean()
    kegiatan.save()
    if data.get('ep_terkait'):
        kegiatan.ep_terkait.set(data['ep_terkait'])
    AuditLog.objects.create(
        user=user, aksi='CREATE', model_name='KegiatanProker',
        object_repr=f'{program.nomor} - Kegiatan {kegiatan.urutan}',
        detail=f'Kegiatan {kegiatan.urutan} ditambahkan pada program {program.nomor}.')
    return kegiatan


def buat_kegiatan(program, data, user):
    """Tambah kegiatan di urutan terakhir; ``data`` memakai nama field model."""
    with transaction.atomic():
        return _simpan(_kunci_program(program, user), data, user)


def _mitigasi(masalah):
    if masalah is None or masalah.risiko is None:
        return ''
    aksi = masalah.risiko.rencana_aksi_list
    if len(aksi) == 1:
        return aksi[0]['text']
    return '\n'.join(f'{a["urutan"]}. {a["text"]}' for a in aksi)


def _kelompok_metode(masalah):
    """[konfirmasi] Kelompok dan metode usulan menurut asal masalah."""
    if masalah is not None:
        if masalah.sumber_data == '8':  # laporan insiden
            return 'IKP', 'RAPAT_KOORDINASI'
        if masalah.metode_analisis == 'FMEA':
            return 'MANAJEMEN_RISIKO', 'RAPAT_KOORDINASI'
        if masalah.sumber_data in ('2', '5'):  # kepatuhan prosedur, temuan audit
            return 'MUTU', 'TELUSUR_LAPANGAN'
    return 'MUTU', 'SENSUS_SIMRS'


def _usulan(pi):
    masalah = pi.masalah
    kelompok, metode = _kelompok_metode(masalah)
    return {
        'program_indikator_id': pi.pk,
        'kode_indikator': pi.indikator.kode_indikator,
        'indikator': pi.indikator.nama_indikator,
        # Kegiatan hanya boleh menunjuk masalah program yang sama.
        'masalah_id': masalah.pk if masalah and masalah.program_id == pi.program_id else None,
        'rincian': f'Pemantauan dan perbaikan indikator {pi.indikator.nama_indikator}',
        'mitigasi': _mitigasi(masalah),
        'kelompok': kelompok,
        'metode': metode,
        'jadwal_bulan': list(JADWAL_BAWAAN[metode]),
    }


def rancang_kegiatan(program):
    """Usulan kegiatan untuk tiap indikator disetujui yang belum punya kegiatan; tanpa menulis."""
    daftar = indikator_disetujui(program).filter(
        kegiatan__isnull=True).select_related('masalah__risiko').order_by('pk')
    return [_usulan(pi) for pi in daftar]


def pakai_usulan(program, program_indikator_id, user):
    """Buat kegiatan dari usulan yang dihitung ulang; panggilan kedua mengembalikan yang ada."""
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        try:
            pi = terkini.indikator.select_related('indikator', 'masalah__risiko').get(
                pk=int(program_indikator_id))
        except (TypeError, ValueError, ProgramIndikator.DoesNotExist):
            raise KegiatanDitolak('Indikator tidak ditemukan pada program kerja ini.')
        ada = terkini.kegiatan.filter(program_indikator=pi).first()
        if ada is not None:
            return ada
        if pi.status_penetapan != 'DISETUJUI':
            raise KegiatanDitolak('Usulan kegiatan hanya untuk indikator yang sudah disetujui.')
        usulan = _usulan(pi)
        data = {f: usulan[f] for f in ('rincian', 'mitigasi', 'kelompok', 'metode', 'jadwal_bulan')}
        data['program_indikator'] = pi
        data['masalah'] = pi.masalah if usulan['masalah_id'] else None
        return _simpan(terkini, data, user)


alur.daftarkan_peringatan(peringatan_rab)
alur.daftarkan_peringatan(peringatan_indikator_ditolak)
