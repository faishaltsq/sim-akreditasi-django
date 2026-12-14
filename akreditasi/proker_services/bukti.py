"""Unggah dan akses bukti Program Kerja Unit (undangan, absensi, notulen, data sumber, dll.)."""
import uuid

from akreditasi import proker_akses
from akreditasi.file_security import validate_uploaded_file
from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    SUMBER_DATA_CHOICES, BuktiProker, DataUnitTahunan, MasalahUnit, ProgramKerja,
)
from akreditasi.pusat_berkas import _nama_simpan, nama_dari_berkas
from akreditasi.supabase_storage import upload_to_supabase_storage

FOLDER = 'proker-bukti'
JENIS_VALID = {kode for kode, _ in BuktiProker.JENIS_CHOICES}
SUMBER_DATA_VALID = {kode for kode, _ in SUMBER_DATA_CHOICES}


class BuktiDitolak(Exception):
    """Bukti tidak dapat disimpan; pesan siap tampil."""


def _kolom_pemilik(pemilik):
    if isinstance(pemilik, ProgramKerja):
        return 'program'
    if isinstance(pemilik, MasalahUnit):
        return 'masalah'
    if isinstance(pemilik, DataUnitTahunan):
        return 'data_unit'
    raise BuktiDitolak('Pemilik bukti tidak dikenal.')


def unggah_bukti(file_obj, jenis, pemilik, user, ep=None, sumber_data=''):
    """Simpan satu berkas sebagai bukti milik program, masalah, atau data unit."""
    if jenis not in JENIS_VALID:
        raise BuktiDitolak('Jenis bukti tidak dikenal.')
    kolom = _kolom_pemilik(pemilik)
    if jenis == 'DATA_SUMBER' and sumber_data not in SUMBER_DATA_VALID:
        raise BuktiDitolak('Pilih Sumber Data (1-11) untuk bukti Data Sumber.')
    ok, pesan = validate_uploaded_file(file_obj)
    if not ok:
        raise BuktiDitolak(pesan)

    nama = nama_dari_berkas(file_obj.name)
    file_obj.seek(0)
    simpan = upload_to_supabase_storage(
        file_obj, f'{uuid.uuid4().hex[:12]}_{_nama_simpan(nama)}', folder=FOLDER)
    if not simpan.get('success'):
        raise BuktiDitolak(simpan.get('error') or 'Gagal menyimpan berkas.')

    obj = BuktiProker.objects.create(
        jenis=jenis, nama=nama, path=simpan.get('path', ''), file_url=simpan.get('url', ''),
        content_type=(getattr(file_obj, 'content_type', '') or '')[:100],
        ukuran=file_obj.size, ep_terkait=ep,
        sumber_data=sumber_data if jenis == 'DATA_SUMBER' else '',
        diunggah_oleh=user if getattr(user, 'is_authenticated', False) else None,
        **{kolom: pemilik},
    )
    AuditLog.objects.create(
        user=obj.diunggah_oleh, aksi='UPLOAD', model_name='BuktiProker',
        object_repr=f'Bukti {jenis} - {nama}'[:250],
        detail=f'Bukti Program Kerja Unit diunggah ({kolom} #{pemilik.pk})')
    return obj


def unit_pemilik(bukti):
    """Unit kerja pemilik bukti, lewat program, masalah, atau data unit."""
    if bukti.program_id:
        return bukti.program.unit
    if bukti.masalah_id:
        return bukti.masalah.program.unit
    return bukti.data_unit.unit


def bisa_akses_bukti(user, bukti):
    return proker_akses.bisa_baca(user, unit_pemilik(bukti))
