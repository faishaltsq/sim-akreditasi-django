"""Isian Rencana Tindak Lanjut: mengubah RTL yang ada dan membuat RTL manual berisi.

Pembuatan RTL dari pemicu (Merah 2 bulan, insiden) ada di ``evaluasi.buat_rtl``. Berbeda dengan
pelaksanaan dan rapat, RTL boleh dicatat pada semua status program (F6-R3).
"""
from django.db import transaction

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_catat
from akreditasi.proker_models import ProgramKerja, RencanaTindakLanjut
from akreditasi.proker_services.evaluasi import RtlDitolak

#: Kolom yang diisi unit.
KOLOM_ISIAN = ('akar_masalah', 'rtl_capa', 'waktu_selesai', 'pj', 'status')
PESAN_TIDAK_BERWENANG = 'Anda tidak berwenang mencatat RTL program kerja ini.'


def _kunci_program(program, user):
    """Baris program terkunci; panggil di dalam transaksi."""
    if not bisa_catat(user, program.unit):
        raise RtlDitolak(PESAN_TIDAK_BERWENANG)
    ProgramKerja.objects.select_for_update().get(pk=program.pk)


def _catat_log(program, rtl, aksi, user, sebutan):
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name='RencanaTindakLanjut',
        object_repr=f'{program.nomor} - {rtl.get_pemicu_display()}'[:250],
        detail=f'RTL {rtl.get_pemicu_display()} tahun {rtl.tahun} bulan {rtl.bulan or "-"} '
               f'{sebutan} pada program {program.nomor}.')


def ubah_rtl(program, rtl_id, isian, user):
    """Ganti isian satu RTL program ini; kirim ulang identik tidak menulis apa pun."""
    with transaction.atomic():
        _kunci_program(program, user)
        rtl = RencanaTindakLanjut.objects.filter(pk=rtl_id, program=program).first()
        if rtl is None:
            raise RtlDitolak('RTL sudah tidak ada; muat ulang halaman.')
        berubah = [f for f in KOLOM_ISIAN if getattr(rtl, f) != isian[f]]
        if berubah:
            for f in berubah:
                setattr(rtl, f, isian[f])
            rtl.full_clean()
            rtl.save(update_fields=berubah)
            _catat_log(program, rtl, 'UPDATE', user, 'diisi')
    return rtl


def buat_rtl_manual(program, isian, user, *, indikator=None, bulan=None):
    """(rtl, dibuat): RTL manual dibuat beserta isinya; isi yang sama persis tidak digandakan."""
    isi = {f: isian[f] for f in KOLOM_ISIAN}
    kunci = {'indikator': indikator, 'bulan': bulan, 'tahun': program.tahun}
    with transaction.atomic():
        _kunci_program(program, user)
        for rtl in RencanaTindakLanjut.objects.filter(
                program=program, pemicu='MANUAL', insiden=None, **kunci).order_by('pk'):
            if all(getattr(rtl, f) == v for f, v in isi.items()):
                return rtl, False
        rtl = RencanaTindakLanjut(program=program, pemicu='MANUAL', **kunci, **isi)
        rtl.full_clean()
        rtl.save()
        _catat_log(program, rtl, 'CREATE', user, 'dibuat')
    return rtl, True
