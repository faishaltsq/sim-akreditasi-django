"""Tahap 7: kegiatan program kerja, RAB, matriks Gantt, dan usulan kegiatan tanpa AI.

Data ditolak dengan ``ValidationError``; wewenang dan keadaan dengan ``KegiatanDitolak``.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum

from akreditasi.models import AuditLog
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_akses import bisa_sunting
from akreditasi.proker_models import (
    BuktiProker, ItemRAB, KegiatanProker, ProgramIndikator, ProgramKerja, TorKegiatan,
)
from akreditasi.proker_services import alur
from akreditasi.proker_services.indikator import indikator_disetujui
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.proker_services.program import perbarui_sumber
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
# "Tanpa biaya" dan item RAB tidak boleh berlaku bersama.
PESAN_MASIH_ADA_ITEM = ('Kegiatan ini masih punya item RAB. Hapus itemnya dulu sebelum menandai '
                        'tanpa biaya.')
PESAN_TANPA_BIAYA = ('Kegiatan ini ditandai tanpa biaya. Hapus tanda itu dulu sebelum menambah '
                     'item RAB.')


class KegiatanDitolak(Exception):
    """Kegiatan, RAB, atau TOR tidak dapat diubah; pesan siap tampil."""


def _jumlah_rab(awalan='', **kwargs):
    """Sum(volume x harga satuan) di basis data; ``awalan`` adalah jalur relasi ke ItemRAB."""
    return Sum(ExpressionWrapper(
        F(f'{awalan}volume') * F(f'{awalan}harga_satuan'),
        output_field=DecimalField(max_digits=30, decimal_places=4)), **kwargs)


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


def total_rab_per_kegiatan(program):
    """``{id kegiatan: total}`` dalam satu kueri; kegiatan tanpa item tidak muncul."""
    baris = (ItemRAB.objects.filter(kegiatan__program=program).order_by()
             .values('kegiatan_id').annotate(t=_jumlah_rab()))
    return {b['kegiatan_id']: _rupiah_bulat_sen(b['t']) for b in baris}


def biaya_tor(kegiatan):
    """Isian TOR "Biaya dari RAB": ``{tanpa_biaya, item, total}``; dipakai layar dan cetakan TOR."""
    return {
        'tanpa_biaya': kegiatan.tanpa_biaya,
        'item': list(kegiatan.rab.order_by('pk')),
        'total': total_rab_kegiatan(kegiatan),
    }


def jumlah_konsolidasi(baris):
    """Jumlah RAB baris ``rab_konsolidasi``: semua program dan yang sudah ditetapkan."""
    hasil = ItemRAB.objects.filter(
        kegiatan__program_id__in=[b['program'].pk for b in baris],
    ).aggregate(
        semua=_jumlah_rab(),
        ditetapkan=_jumlah_rab(filter=Q(kegiatan__program__status='DITETAPKAN')))
    return {k: _rupiah_bulat_sen(v) for k, v in hasil.items()}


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
    for k in program.kegiatan.select_related('pj_user__profile'):
        pj = k.pj_teks
        if not pj and k.pj_user:
            pj = nama_tampil(k.pj_user)
        # Data rusak (bukan daftar) diperlakukan kosong, agar layar tetap terbuka.
        jadwal = k.jadwal_bulan if isinstance(k.jadwal_bulan, list) else []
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


#: Isian naratif yang asalnya (AI atau manual) dicatat.
_NARASI_KEGIATAN = ('rincian', 'mitigasi')
_NARASI_TOR = ('latar_belakang', 'tujuan', 'sasaran', 'metode')


def _catat_sumber(objek, data, kolom, hash_ai):
    for f in kolom:
        if f in data:
            perbarui_sumber(objek, f, data[f], (hash_ai or {}).get(f))


def buat_kegiatan(program, data, user, hash_ai=None):
    """Tambah kegiatan di urutan terakhir; ``data`` memakai nama field model."""
    baru = KegiatanProker()
    _catat_sumber(baru, data, _NARASI_KEGIATAN, hash_ai)
    with transaction.atomic():
        return _simpan(
            _kunci_program(program, user), {**data, 'sumber_isian': baru.sumber_isian}, user)


def _ambil_kegiatan(program, kegiatan_id):
    try:
        return program.kegiatan.get(pk=kegiatan_id)
    except KegiatanProker.DoesNotExist:
        raise KegiatanDitolak('Kegiatan sudah tidak ada; muat ulang halaman.')


def _catat(program, user, aksi, model, sebutan, detail):
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name=model,
        object_repr=f'{program.nomor} - {sebutan}'[:250], detail=detail)


def _periksa_bulan_tercatat(kegiatan, jadwal_baru):
    """Bulan yang sudah punya pelaksanaan tidak boleh dibuang: barisnya tak bisa dikoreksi lagi."""
    lama = kegiatan.jadwal_bulan if isinstance(kegiatan.jadwal_bulan, list) else []
    dibuang = set(lama) - set(jadwal_baru or [])
    bulan = kegiatan.pelaksanaan.filter(bulan__in=dibuang).order_by('bulan').values_list(
        'bulan', flat=True)
    if bulan:
        nama = ', '.join(BULAN_NAMA[b - 1] for b in bulan)
        raise ValidationError({'jadwal_bulan': (
            f'Bulan {nama} sudah punya catatan pelaksanaan, jadi tidak bisa dihapus dari '
            'jadwal.')})


def ubah_kegiatan(program, kegiatan_id, data, user, hash_ai=None):
    """Simpan suntingan; kegiatan dari usulan tidak lagi ditandai usulan setelah disunting."""
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        kegiatan = _ambil_kegiatan(terkini, kegiatan_id)
        if 'jadwal_bulan' in data:
            _periksa_bulan_tercatat(kegiatan, data['jadwal_bulan'])
        _catat_sumber(kegiatan, data, _NARASI_KEGIATAN, hash_ai)  # sebelum nilai lama tertimpa
        for f in FIELD_ISIAN:
            if f in data:
                setattr(kegiatan, f, data[f])
        # Diperiksa di bawah kunci program, sama dengan penambahan item.
        if kegiatan.tanpa_biaya and kegiatan.rab.exists():
            raise ValidationError({'tanpa_biaya': PESAN_MASIH_ADA_ITEM})
        kegiatan.sumber_isian = {
            k: v for k, v in (kegiatan.sumber_isian or {}).items() if v != 'USULAN'}
        kegiatan.full_clean()
        kegiatan.save()
        if 'ep_terkait' in data:
            kegiatan.ep_terkait.set(data['ep_terkait'])
        _catat(terkini, user, 'UPDATE', 'KegiatanProker', f'Kegiatan {kegiatan.urutan}',
               f'Kegiatan {kegiatan.urutan} diubah pada program {terkini.nomor}.')
    return kegiatan


def hapus_kegiatan(program, kegiatan_id, user):
    """Hapus kegiatan beserta RAB dan TOR-nya; pelaksanaan atau TOR berbukti menghalangi.

    Objek bukti di penyimpanan tidak pernah dihapus otomatis, jadi barisnya juga dipertahankan.
    """
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        kegiatan = _ambil_kegiatan(terkini, kegiatan_id)
        if kegiatan.pelaksanaan.exists():
            raise KegiatanDitolak(
                'Kegiatan tidak dapat dihapus karena sudah memiliki catatan pelaksanaan.')
        if BuktiProker.objects.filter(tor__kegiatan=kegiatan).exists():
            raise KegiatanDitolak(
                'Kegiatan tidak dapat dihapus karena TOR-nya sudah memiliki bukti.')
        urutan = kegiatan.urutan
        kegiatan.delete()
        _catat(terkini, user, 'DELETE', 'KegiatanProker', f'Kegiatan {urutan}',
               f'Kegiatan {urutan} dihapus dari program {terkini.nomor}.')


def tambah_item_rab(program, kegiatan_id, data, user):
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        kegiatan = _ambil_kegiatan(terkini, kegiatan_id)
        if kegiatan.tanpa_biaya:
            raise KegiatanDitolak(PESAN_TANPA_BIAYA)
        item = ItemRAB(kegiatan=kegiatan, **data)
        item.full_clean()
        item.save()
        _catat(terkini, user, 'CREATE', 'ItemRAB', item.uraian,
               f'Item RAB ditambahkan pada program {terkini.nomor}.')
    return item


def hapus_item_rab(program, item_id, user):
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        item = ItemRAB.objects.filter(pk=item_id, kegiatan__program=terkini).first()
        if item is None:
            raise KegiatanDitolak('Item RAB sudah tidak ada; muat ulang halaman.')
        uraian = item.uraian
        item.delete()
        _catat(terkini, user, 'DELETE', 'ItemRAB', uraian,
               f'Item RAB dihapus dari program {terkini.nomor}.')


def atur_mode_anggaran(program, mode, user):
    if mode not in dict(ProgramKerja.MODE_ANGGARAN_CHOICES):
        raise KegiatanDitolak('Mode anggaran tidak dikenal.')
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        terkini.mode_anggaran = mode
        terkini.save(update_fields=['mode_anggaran', 'diubah_at'])
        _catat(terkini, user, 'UPDATE', 'ProgramKerja', 'Mode anggaran',
               f'Mode anggaran diubah menjadi {terkini.get_mode_anggaran_display()}.')


def simpan_tor(program, kegiatan_id, data, user, hash_ai=None):
    with transaction.atomic():
        terkini = _kunci_program(program, user)
        kegiatan = _ambil_kegiatan(terkini, kegiatan_id)
        lama = TorKegiatan.objects.filter(kegiatan=kegiatan).first() or TorKegiatan()
        _catat_sumber(lama, data, _NARASI_TOR, hash_ai)
        tor, _ = TorKegiatan.objects.update_or_create(
            kegiatan=kegiatan, defaults={**data, 'sumber_isian': lama.sumber_isian})
        _catat(terkini, user, 'UPDATE', 'TorKegiatan', f'TOR kegiatan {kegiatan.urutan}',
               f'TOR kegiatan {kegiatan.urutan} disimpan pada program {terkini.nomor}.')
    return tor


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
        data['sumber_isian'] = {f: 'USULAN' for f in data}
        data['program_indikator'] = pi
        data['masalah'] = pi.masalah if usulan['masalah_id'] else None
        return _simpan(terkini, data, user)


alur.daftarkan_peringatan(peringatan_rab)
alur.daftarkan_peringatan(peringatan_indikator_ditolak)
