"""Unggah dan akses bukti Program Kerja Unit (undangan, absensi, notulen, data sumber, dll.)."""
import logging
import uuid
from pathlib import Path

from django.db import transaction

from akreditasi import proker_akses
from akreditasi.file_security import validate_uploaded_file
from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    SUMBER_DATA_CHOICES, BuktiProker, DataUnitTahunan, KegiatanProker, MasalahUnit,
    PelaksanaanKegiatan, ProgramKerja, RapatMonev, TorKegiatan,
)
from akreditasi.proker_services import pelaksanaan as layanan_pelaksanaan
from akreditasi.pusat_berkas import _nama_simpan, nama_dari_berkas
from akreditasi.supabase_storage import upload_to_supabase_storage
from akreditasi.unggah_langsung import (
    EKSTENSI_VIDEO, PESAN_COBA_LAGI, BerkasTersimpan, UnggahDitolak, periksa_isi_berkas,
)

logger = logging.getLogger(__name__)

FOLDER = 'proker-bukti'
PESAN_TOR_HILANG = 'Kegiatan untuk TOR ini sudah dihapus; muat ulang halaman.'
PESAN_TIDAK_DILAKUKAN = (
    'Kegiatan pada bulan ini dicatat tidak dilakukan, jadi bukti pelaksanaan tidak dapat '
    'diunggah.')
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
    # Kegiatan berarti TOR-nya; baris TOR baru dibuat saat buktinya dicatat.
    if isinstance(pemilik, (KegiatanProker, TorKegiatan)):
        return 'tor'
    if isinstance(pemilik, PelaksanaanKegiatan):
        return 'pelaksanaan'
    if isinstance(pemilik, RapatMonev):
        return 'rapat'
    raise BuktiDitolak('Pemilik bukti tidak dikenal.')


def periksa_isian(jenis, sumber_data=''):
    """Aturan jenis dan Sumber Data; dipakai juga sebelum tiket unggah diterbitkan."""
    if jenis not in JENIS_VALID:
        raise BuktiDitolak('Jenis bukti tidak dikenal.')
    if jenis == 'DATA_SUMBER' and sumber_data not in SUMBER_DATA_VALID:
        raise BuktiDitolak('Pilih Sumber Data (1-11) untuk bukti Data Sumber.')


def _program_id(pemilik):
    if isinstance(pemilik, PelaksanaanKegiatan):
        return pemilik.kegiatan.program_id
    return pemilik.pk if isinstance(pemilik, ProgramKerja) else pemilik.program_id


def periksa_pelaksanaan(pemilik):
    """Pelaksanaan yang tidak dilakukan tidak menerima bukti baru; yang sudah ada tetap."""
    if isinstance(pemilik, PelaksanaanKegiatan) and PelaksanaanKegiatan.objects.filter(
            pk=pemilik.pk, status='TIDAK_DILAKUKAN').exists():
        raise BuktiDitolak(PESAN_TIDAK_DILAKUKAN)


def _periksa_pencatatan(pemilik, user):
    """Bukti pelaksanaan dan rapat hanya saat boleh dicatat (F6-R3)."""
    if isinstance(pemilik, (PelaksanaanKegiatan, RapatMonev)):
        program = ProgramKerja.objects.select_related('unit').get(pk=_program_id(pemilik))
        if not layanan_pelaksanaan.boleh_catat(user, program):
            raise BuktiDitolak(layanan_pelaksanaan.PESAN_TIDAK_BERWENANG)
        periksa_pelaksanaan(pemilik)


def unggah_bukti(file_obj, jenis, pemilik, user, ep=None, sumber_data=''):
    """Simpan satu berkas sebagai bukti milik salah satu pemilik yang dikenal."""
    periksa_isian(jenis, sumber_data)
    _kolom_pemilik(pemilik)
    _periksa_pencatatan(pemilik, user)  # sebelum berkas menyentuh penyimpanan
    ok, pesan = validate_uploaded_file(file_obj)
    if not ok:
        raise BuktiDitolak(pesan)

    nama = nama_dari_berkas(file_obj.name)
    try:
        periksa_isi_berkas(file_obj, nama)
    except UnggahDitolak as exc:
        raise BuktiDitolak(str(exc)) from None
    simpan = upload_to_supabase_storage(
        file_obj, f'{uuid.uuid4().hex[:12]}_{_nama_simpan(nama)}', folder=FOLDER)
    if not simpan.get('success'):
        logger.error('Gagal menyimpan bukti Program Kerja Unit: %s', simpan.get('error'))
        raise BuktiDitolak(PESAN_COBA_LAGI)

    tersimpan = BerkasTersimpan(
        path=simpan.get('path', ''), url=simpan.get('url', ''), nama=nama, ukuran=file_obj.size,
        content_type=getattr(file_obj, 'content_type', '') or '')
    return catat_bukti(tersimpan, jenis, pemilik, user, ep=ep, sumber_data=sumber_data)


def pemilik_tor(kegiatan):
    """TOR kegiatan sebagai pemilik bukti, dibuat bila belum ada.

    Dipanggil ``catat_bukti`` sesudah berkasnya lolos, agar unggahan yang ditolak tidak
    meninggalkan TOR kosong."""
    with transaction.atomic():
        ProgramKerja.objects.select_for_update().get(pk=kegiatan.program_id)
        if not KegiatanProker.objects.filter(pk=kegiatan.pk).exists():
            raise BuktiDitolak(PESAN_TOR_HILANG)
        return TorKegiatan.objects.get_or_create(kegiatan=kegiatan)[0]


def _kunci_pemilik(pemilik):
    """Kunci baris pemilik (program, atau data unit) sampai transaksi selesai."""
    if isinstance(pemilik, TorKegiatan):
        # Penghapusan kegiatan mengunci program yang sama: kunci dulu, baru periksa TOR-nya.
        rekaman = TorKegiatan.objects.filter(pk=pemilik.pk)
        program_id = rekaman.values_list('kegiatan__program_id', flat=True).first()
        ProgramKerja.objects.select_for_update().filter(pk=program_id).first()
        if not rekaman.all().exists():
            raise BuktiDitolak(PESAN_TOR_HILANG)
        return
    if isinstance(pemilik, DataUnitTahunan):
        model, pk = DataUnitTahunan, pemilik.pk
    else:
        model, pk = ProgramKerja, _program_id(pemilik)
    model.objects.select_for_update().get(pk=pk)


def catat_bukti(tersimpan, jenis, pemilik, user, ep=None, sumber_data=''):
    """Catat berkas yang sudah ada di penyimpanan; path yang sudah tercatat tidak digandakan."""
    periksa_isian(jenis, sumber_data)
    kolom = _kolom_pemilik(pemilik)
    if kolom == 'rapat' and Path(tersimpan.nama).suffix.lower() in EKSTENSI_VIDEO:
        raise BuktiDitolak('Video hanya untuk bukti pelaksanaan kegiatan, bukan rapat.')
    with transaction.atomic():
        # Kunci dulu baru periksa, agar dua penyelesaian serentak menghasilkan satu baris.
        if isinstance(pemilik, KegiatanProker):
            pemilik = pemilik_tor(pemilik)
        _kunci_pemilik(pemilik)
        _periksa_pencatatan(pemilik, user)
        if tersimpan.path:
            ada = BuktiProker.objects.filter(path=tersimpan.path).first()
            if ada is not None:
                return ada
        obj = BuktiProker.objects.create(
            jenis=jenis, nama=tersimpan.nama, path=tersimpan.path, file_url=tersimpan.url,
            content_type=tersimpan.content_type[:100], ukuran=tersimpan.ukuran, ep_terkait=ep,
            sumber_data=sumber_data if jenis == 'DATA_SUMBER' else '',
            diunggah_oleh=user if getattr(user, 'is_authenticated', False) else None,
            **{kolom: pemilik},
        )
        AuditLog.objects.create(
            user=obj.diunggah_oleh, aksi='UPLOAD', model_name='BuktiProker',
            object_repr=f'Bukti {jenis} - {obj.nama}'[:250],
            detail=f'Bukti Program Kerja Unit diunggah ({kolom} #{pemilik.pk})')
    return obj


def unit_pemilik(bukti):
    """Unit kerja pemilik bukti (program, masalah, data unit, TOR, pelaksanaan, atau rapat)."""
    if bukti.program_id:
        return bukti.program.unit
    if bukti.masalah_id:
        return bukti.masalah.program.unit
    if bukti.tor_id:
        return bukti.tor.kegiatan.program.unit
    if bukti.pelaksanaan_id:
        return bukti.pelaksanaan.kegiatan.program.unit
    if bukti.rapat_id:
        return bukti.rapat.program.unit
    return bukti.data_unit.unit


def bisa_akses_bukti(user, bukti):
    return proker_akses.bisa_baca(user, unit_pemilik(bukti))
