"""Tahap 8: realisasi kegiatan, tenggat pencatatan, UANG, dan rapat monev.

Seperti ``kegiatan.py``: data ditolak dengan ``ValidationError``, wewenang dan keadaan dengan
``PencatatanDitolak``. Semua waktu memakai tanggal lokal.
"""
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_catat
from akreditasi.proker_models import PelaksanaanKegiatan, ProgramKerja, RapatMonev
from akreditasi.proker_services.perubahan import periksa_sidik, repr_log, rincian_perubahan

#: Status program yang realisasi, buktinya, dan rapatnya boleh dicatat (F6-R3).
STATUS_BISA_DICATAT = ('DISETUJUI', 'DITETAPKAN')
PESAN_TIDAK_BERWENANG = (
    'Anda tidak berwenang mencatat pelaksanaan program kerja ini, atau program belum disetujui.')
#: Kolom yang diisi unit; sidiknya dibawa formulir koreksi.
KOLOM_PELAKSANAAN = ('status', 'alasan', 'tanggal', 'realisasi_biaya', 'catatan')
KOLOM_RAPAT = ('tanggal', 'ringkasan', 'keputusan')
#: Jenis bukti UANG dan sebutannya di layar.
UANG = {'UNDANGAN': 'Undangan', 'ABSENSI': 'Absensi', 'MATERI': 'Materi', 'NOTULEN': 'Notulensi'}


class PencatatanDitolak(Exception):
    """Realisasi atau rapat tidak dapat dicatat; pesan siap tampil."""


def boleh_catat(user, program):
    return program.status in STATUS_BISA_DICATAT and bisa_catat(user, program.unit)


def terlambat(tahun: int, bulan: int, dicatat_pada: date) -> bool:
    """Tepat waktu bila dicatat paling lambat tanggal 5 bulan berikutnya."""
    batas = date(tahun + 1, 1, 5) if bulan == 12 else date(tahun, bulan + 1, 5)
    return dicatat_pada > batas


def pelaksanaan_terlambat(pelaksanaan) -> bool:
    """Menurut pencatatan pertama (``waktu``) dalam waktu lokal; koreksi tidak menggesernya."""
    return terlambat(
        pelaksanaan.kegiatan.program.tahun, pelaksanaan.bulan,
        timezone.localtime(pelaksanaan.waktu).date())


def _teks(nilai):
    return (nilai or '').replace('\x00', '').strip()


def _bulat(nilai, kolom, pesan):
    try:
        return int(nilai)
    except (TypeError, ValueError):
        raise ValidationError({kolom: pesan}) from None


def _tanggal(model, nilai):
    """Tanggal dari ``date`` atau teks formulir, tidak di masa depan; None bila kosong."""
    try:
        hasil = model._meta.get_field('tanggal').to_python(nilai or None)
    except ValidationError as exc:
        raise ValidationError({'tanggal': exc.messages}) from None
    if hasil is not None and hasil > timezone.localdate():
        raise ValidationError({'tanggal': 'Tanggal tidak boleh di masa depan.'})
    return hasil


def _belum_dimulai(tahun, bulan):
    hari_ini = timezone.localdate()
    return (tahun, bulan) > (hari_ini.year, hari_ini.month)


def _kunci_program(program_id, user):
    """Baris program terkunci yang boleh dicatat pengguna; panggil di dalam transaksi."""
    program = ProgramKerja.objects.select_for_update().get(pk=program_id)
    if not boleh_catat(user, program):
        raise PencatatanDitolak(PESAN_TIDAK_BERWENANG)
    return program


def _nilai(obj, kolom):
    return {f: getattr(obj, f) for f in kolom}


def _simpan(obj, lama, user, sebutan):
    """Validasi lalu simpan; kirim ulang identik tidak menulis apa pun (F6-R8).

    ``lama`` adalah nilai kolom sebelum diubah, atau None untuk baris baru.
    """
    obj.full_clean()
    if lama is None:
        aksi, detail = 'CREATE', f'{sebutan} dicatat.'
    else:
        berubah = rincian_perubahan(obj, lama)
        if not berubah:
            return obj
        aksi, detail = 'UPDATE', f'{sebutan} diperbaiki. {berubah}'
    obj.save()
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name=type(obj).__name__,
        object_repr=repr_log(sebutan, obj.pk), detail=detail)
    return obj


def catat_pelaksanaan(kegiatan, bulan, status, user, *, alasan='', tanggal=None,
                      realisasi_biaya=None, catatan='', sidik=None):
    """Catat atau perbaiki realisasi satu bulan terjadwal; isian menggantikan seluruh baris.

    ``sidik`` adalah sidik baris yang dimuat formulir; lihat ``perubahan.periksa_sidik``.
    """
    if status not in dict(PelaksanaanKegiatan.STATUS_CHOICES):
        raise ValidationError({'status': 'Status pelaksanaan tidak dikenal.'})
    bulan = _bulat(bulan, 'bulan', 'Bulan tidak valid.')
    dilakukan = status == 'DILAKUKAN'
    isi = {
        'status': status,
        'alasan': '' if dilakukan else _teks(alasan),
        # Kegiatan yang tidak dilakukan tidak punya tanggal maupun realisasi biaya.
        'tanggal': _tanggal(PelaksanaanKegiatan, tanggal) if dilakukan else None,
        'realisasi_biaya': (
            None if not dilakukan or realisasi_biaya in (None, '') else realisasi_biaya),
        'catatan': _teks(catatan),
    }
    if dilakukan and isi['tanggal'] is None:
        raise ValidationError({'tanggal': 'Tanggal pelaksanaan wajib diisi.'})

    with transaction.atomic():
        # Penghapusan kegiatan mengunci program yang sama.
        program = _kunci_program(kegiatan.program_id, user)
        kegiatan = program.kegiatan.filter(pk=kegiatan.pk).first()
        if kegiatan is None:
            raise PencatatanDitolak('Kegiatan sudah tidak ada; muat ulang halaman.')
        jadwal = kegiatan.jadwal_bulan if isinstance(kegiatan.jadwal_bulan, list) else []
        if bulan not in jadwal:
            raise ValidationError({'bulan': 'Bulan ini tidak ada dalam jadwal kegiatan.'})
        if _belum_dimulai(program.tahun, bulan):
            raise ValidationError({'bulan': 'Bulan ini belum dimulai.'})

        obj = PelaksanaanKegiatan.objects.filter(kegiatan=kegiatan, bulan=bulan).first()
        periksa_sidik(obj, isi, sidik, 'Catatan pelaksanaan')
        lama = None
        if obj is None:
            obj = PelaksanaanKegiatan(kegiatan=kegiatan, bulan=bulan, dicatat_oleh=user)
        else:
            lama = _nilai(obj, isi)
            # Menjadi dilakukan adalah pencatatan baru: tenggatnya dinilai dari sekarang.
            if dilakukan and obj.status == 'TIDAK_DILAKUKAN':
                obj.waktu, obj.dicatat_oleh = timezone.now(), user
        for kolom, nilai in isi.items():
            setattr(obj, kolom, nilai)
        return _simpan(
            obj, lama, user,
            f'{program.nomor} - Pelaksanaan kegiatan {kegiatan.urutan} bulan {bulan}')


def status_uang(pelaksanaan) -> dict:
    """Ada tidaknya tiap jenis UANG pada bukti pelaksanaan; hormati ``prefetch_related``."""
    ada = {b.jenis for b in pelaksanaan.bukti.all()}
    hasil = {jenis: jenis in ada for jenis in UANG}
    hasil['lengkap'] = all(hasil.values())
    return hasil


def teks_sel(p, terjadwal, dimulai):
    """(teks, penanda UANG) satu sel kegiatan x bulan; kosong bila tidak terjadwal.

    Dipakai layar Tahap 8 dan laporan triwulan.
    """
    if p is None:
        if not terjadwal:
            return '', ''
        return ('Belum dicatat' if dimulai else 'Belum waktunya'), ''
    if p.status != 'DILAKUKAN':
        return 'Tidak dilakukan', ''
    teks = 'Terlambat' if pelaksanaan_terlambat(p) else 'Dilakukan'
    return teks, 'UANG lengkap' if status_uang(p)['lengkap'] else 'UANG belum lengkap'


def ringkasan_uang(program) -> dict:
    """``{sebutan: "n dari total"}`` atas kegiatan DILAKUKAN; kosong bila belum ada. Satu kueri."""
    jenis_per = {}
    for pk, jenis in PelaksanaanKegiatan.objects.filter(
            kegiatan__program=program, status='DILAKUKAN',
    ).values_list('pk', 'bukti__jenis'):
        jenis_per.setdefault(pk, set()).add(jenis)
    if not jenis_per:
        return {}
    total = len(jenis_per)
    hasil = {
        sebutan: f'{sum(jenis in ada for ada in jenis_per.values())} dari {total}'
        for jenis, sebutan in UANG.items()}
    lengkap = sum(UANG.keys() <= ada for ada in jenis_per.values())
    hasil['UANG lengkap'] = f'{lengkap} dari {total}'
    return hasil


def perlu_rapat_bulanan(program, hari_ini) -> bool:
    """Pengingat "Rapat bulanan belum dicatat": lewat tanggal 5 tanpa rapat bulan sebelumnya.

    Hanya untuk bulan pada tahun program, dan hanya saat rapatnya memang bisa dicatat.
    """
    if hari_ini.day <= 5 or program.status not in STATUS_BISA_DICATAT:
        return False
    tahun, bulan = hari_ini.year, hari_ini.month - 1
    if not bulan:
        tahun, bulan = tahun - 1, 12
    return tahun == program.tahun and not program.rapat_monev.filter(
        jenis='BULANAN', tahun=tahun, bulan=bulan).exists()


def catat_rapat(program, jenis, tahun, periode, tanggal, ringkasan, keputusan, user, *,
                sidik=None):
    """Catat atau perbaiki satu rapat; ``periode`` adalah bulan atau triwulan sesuai jenisnya."""
    if jenis not in dict(RapatMonev.JENIS_CHOICES):
        raise ValidationError({'jenis': 'Jenis rapat tidak dikenal.'})
    tahun = _bulat(tahun, 'tahun', 'Tahun tidak valid.')
    periode = _bulat(periode, 'periode', 'Periode rapat tidak valid.')
    bulanan = jenis == 'BULANAN'
    if not 1 <= periode <= (12 if bulanan else 4):
        raise ValidationError({'periode': 'Periode rapat tidak valid.'})
    tanggal = _tanggal(RapatMonev, tanggal)
    if tanggal is None:
        raise ValidationError({'tanggal': 'Tanggal rapat wajib diisi.'})
    isi = {'tanggal': tanggal, 'ringkasan': _teks(ringkasan), 'keputusan': _teks(keputusan)}
    kolom = 'bulan' if bulanan else 'triwulan'

    with transaction.atomic():
        terkini = _kunci_program(program.pk, user)
        if tahun != terkini.tahun:
            raise ValidationError({'tahun': f'Rapat dicatat untuk tahun program {terkini.tahun}.'})
        if _belum_dimulai(tahun, periode if bulanan else periode * 3 - 2):
            raise ValidationError({'periode': 'Periode rapat ini belum dimulai.'})
        kunci = {'program': terkini, 'jenis': jenis, 'tahun': tahun, kolom: periode}
        obj = RapatMonev.objects.filter(**kunci).first()
        periksa_sidik(obj, isi, sidik, 'Catatan rapat')
        lama = None if obj is None else _nilai(obj, isi)
        obj = obj or RapatMonev(**kunci)
        for f, nilai in isi.items():
            setattr(obj, f, nilai)
        sebutan_periode = f'bulan {periode}' if bulanan else f'triwulan {periode}'
        return _simpan(
            obj, lama, user,
            f'{terkini.nomor} - {obj.get_jenis_display()} {sebutan_periode} {tahun}')
