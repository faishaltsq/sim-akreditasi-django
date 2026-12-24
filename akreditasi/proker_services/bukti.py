"""Unggah, akses, pencerminan ke EP, dan penghapusan bukti Program Kerja Unit."""
import logging
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q

from akreditasi import proker_akses
from akreditasi.file_security import validate_uploaded_file
from akreditasi.models import AuditLog, EvidenceFile, EvidenceReq, Framework, StandardItem
from akreditasi.proker_models import (
    SUMBER_DATA_CHOICES, BuktiProker, DataUnitTahunan, KegiatanProker, MasalahUnit,
    PelaksanaanKegiatan, ProgramKerja, RapatMonev, TorKegiatan,
)
from akreditasi.proker_services import pelaksanaan as layanan_pelaksanaan
from akreditasi.pusat_berkas import _nama_simpan, _ukuran, nama_dari_berkas
from akreditasi.storage import SupabaseMediaStorage
from akreditasi.supabase_storage import upload_to_supabase_storage
from akreditasi.unggah_langsung import (
    EKSTENSI_VIDEO, PESAN_COBA_LAGI, BerkasTersimpan, HapusGagal, UnggahDitolak, hapus_objek,
    periksa_isi_berkas,
)

logger = logging.getLogger(__name__)

FOLDER = 'proker-bukti'
PESAN_TOR_HILANG = 'Kegiatan untuk TOR ini sudah dihapus; muat ulang halaman.'
PESAN_TIDAK_DILAKUKAN = (
    'Kegiatan pada bulan ini dicatat tidak dilakukan, jadi bukti pelaksanaan tidak dapat '
    'diunggah.')
PESAN_EP_TANPA_KEBUTUHAN = 'EP belum memiliki kebutuhan bukti'
PESAN_TIDAK_DILAKUKAN_EP = (
    'Kegiatan pada bulan ini dicatat tidak dilakukan, jadi buktinya tidak dapat ditampilkan pada EP.')
PESAN_EP_TERKUNCI = (
    'Data unit ini dipakai program yang tidak dapat disunting, jadi buktinya tidak dapat '
    'ditampilkan pada EP. Kosongkan isian EP lalu unggah ulang.')
PESAN_HAPUS_GAGAL = (
    'Berkas belum dapat dihapus dari penyimpanan, sehingga bukti tidak dihapus. '
    'Silakan coba lagi.')
JENIS_VALID = {kode for kode, _ in BuktiProker.JENIS_CHOICES}
SUMBER_DATA_VALID = {kode for kode, _ in SUMBER_DATA_CHOICES}


class BuktiDitolak(Exception):
    """Bukti tidak dapat disimpan; pesan siap tampil."""


class PilihRequirement(Exception):
    """EP punya lebih dari satu kebutuhan bukti dan pengguna belum memilih."""

    def __init__(self, pilihan):
        super().__init__('Pilih kebutuhan bukti pada EP ini.')
        self.pilihan = pilihan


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


# ------------------------------------------------------------------ pencerminan ke halaman EP

def program_pemilik(bukti):
    """Program pemilik bukti; untuk data unit, program unit itu yang memakai datanya (atau None)."""
    if bukti.data_unit_id:
        return ProgramKerja.objects.filter(
            unit_id=bukti.data_unit.unit_id, tahun=bukti.data_unit.tahun + 1).order_by('pk').first()
    if bukti.program_id:
        return bukti.program
    if bukti.masalah_id:
        return bukti.masalah.program
    if bukti.tor_id:
        return bukti.tor.kegiatan.program
    if bukti.pelaksanaan_id:
        return bukti.pelaksanaan.kegiatan.program
    return bukti.rapat.program


def dengan_ep(queryset):
    """Bukti beserta EP-nya, agar daftar bukti tidak menambah kueri per baris."""
    return queryset.select_related('ep_terkait', 'salinan_ep__requirement__standard_item')


def _boleh_ubah_ep(user, ep):
    from akreditasi.views import _can_modify_ep  # views memuat banyak modul; hindari impor melingkar

    return _can_modify_ep(user, ep)


def _ep_aktif(framework):
    return StandardItem.objects.filter(category__framework=framework).select_related('category')


def pilihan_ep(user, framework):
    """EP aktif yang punya kebutuhan bukti dan boleh diubah pengguna (F6-R35)."""
    items = _ep_aktif(framework).filter(
        evidence_reqs__isnull=False).distinct().order_by('code', 'pk')
    return [ep for ep in items if _boleh_ubah_ep(user, ep)]


def ep_dari_isian(isian):
    """EP katalog aktif dari kode yang diketik (atau id dari tombol aplikasi)."""
    teks = ' '.join((isian or '').replace('\x00', '').split())
    if not teks:
        raise BuktiDitolak('Isi kode EP.')
    if teks.isascii() and teks.isdigit() and len(teks) < 10:
        hasil = list(_ep_aktif(Framework.active()).filter(pk=int(teks))[:1])
    else:
        hasil = list(_ep_aktif(Framework.active()).filter(code__iexact=teks)[:2])
    if not hasil:
        raise BuktiDitolak(f'Kode EP "{teks[:50]}" tidak ada pada katalog EP yang berlaku.')
    if len(hasil) > 1:
        raise BuktiDitolak(f'Kode EP "{teks[:50]}" dipakai lebih dari satu elemen penilaian.')
    return hasil[0]


def ep_untuk_unggahan(user, isian):
    """EP isian opsional formulir unggah, diperiksa sebelum berkas disimpan; None bila kosong."""
    if not (isian or '').strip():
        return None
    ep = ep_dari_isian(isian)
    if not _boleh_ubah_ep(user, ep):
        raise BuktiDitolak(f'EP {ep.code} di luar cakupan unit Anda.')
    if not ep.evidence_reqs.exists():
        raise BuktiDitolak(PESAN_EP_TANPA_KEBUTUHAN)
    return ep


def _kunci_bukti(bukti):
    """Kunci pemiliknya lalu baca ulang buktinya; panggil di dalam transaksi."""
    if bukti.data_unit_id:
        DataUnitTahunan.objects.select_for_update().filter(pk=bukti.data_unit_id).first()
    else:
        ProgramKerja.objects.select_for_update().filter(pk=program_pemilik(bukti).pk).first()
    # Tanpa select_related: Postgres menolak FOR UPDATE pada sisi outer join yang boleh NULL.
    terkini = BuktiProker.objects.select_for_update().filter(pk=bukti.pk).first()
    if terkini is None:
        raise BuktiDitolak('Bukti ini sudah dihapus; muat ulang halaman.')
    return terkini


def bisa_tulis_bukti(user, bukti):
    """Hak tulis atas bukti, syarat mencerminkannya ke EP (F6-R37); hak baca tidak cukup.

    TOR, masalah, dan data unit: hak sunting. Selain itu: hak mencatat pada unit pemilik."""
    if bukti.data_unit_id:
        return boleh_tulis_data(user, bukti.data_unit.unit, bukti.data_unit.tahun)
    if bukti.masalah_id or bukti.tor_id:
        program = program_pemilik(bukti)
        return proker_akses.bisa_sunting(user, program.unit, program.status)
    return proker_akses.bisa_catat(user, unit_pemilik(bukti))


def cerminkan_bukti(bukti, ep, user, requirement=None):
    """Tampilkan bukti pada EP sebagai EvidenceFile yang memakai objek penyimpanan yang sama."""
    if requirement is not None and requirement.standard_item_id != ep.pk:
        raise BuktiDitolak('Kebutuhan bukti itu bukan milik EP yang dipilih.')
    with transaction.atomic():
        terkini = _kunci_bukti(bukti)
        # Diperiksa pada baris yang dibaca ulang: status program bisa sudah berubah.
        if not (bisa_tulis_bukti(user, terkini) and _boleh_ubah_ep(user, ep)):
            raise PermissionDenied
        salinan = terkini.salinan_ep
        if salinan is not None:
            lama = salinan.requirement
            if lama.standard_item_id != ep.pk or requirement not in (None, lama):
                raise BuktiDitolak(
                    f'Bukti ini sudah tampil pada EP {lama.standard_item.code}. Lepas tautannya '
                    'lewat halaman EP itu lebih dulu.')
        else:
            if terkini.pelaksanaan_id and terkini.pelaksanaan.status == 'TIDAK_DILAKUKAN':
                raise BuktiDitolak(PESAN_TIDAK_DILAKUKAN_EP)
            if requirement is None:
                pilihan = list(EvidenceReq.objects.filter(standard_item=ep).order_by('pk'))
                if not pilihan:
                    raise BuktiDitolak(PESAN_EP_TANPA_KEBUTUHAN)
                if len(pilihan) > 1:
                    raise PilihRequirement(pilihan)
                requirement = pilihan[0]
            salinan = EvidenceFile.objects.create(
                requirement=requirement,
                # Bukti tanpa URL berada di penyimpanan lokal pada path yang sama.
                file=None if terkini.file_url else terkini.path,
                file_url=terkini.file_url,
                file_name=terkini.nama[:250],
                file_size=_ukuran(terkini.ukuran),
                status='VALID',
            )
            terkini.ep_terkait, terkini.salinan_ep = ep, salinan
            terkini.save(update_fields=['ep_terkait', 'salinan_ep'])
            AuditLog.objects.create(
                user=user, aksi='UPLOAD', model_name='EvidenceFile',
                object_repr=f'{ep.code} - {salinan.file_name}'[:250],
                detail=f'Bukti Program Kerja Unit #{terkini.pk} ditampilkan pada EP')
    bukti.ep_terkait, bukti.salinan_ep = ep, salinan
    return salinan


# -------------------------------------------------------------------------------- penghapusan

def boleh_hapus_catatan(user, program):
    """Bukti pelaksanaan dan rapat: saat boleh dicatat; program DITETAPKAN hanya kepala unit."""
    return layanan_pelaksanaan.boleh_catat(user, program) and (
        program.status != 'DITETAPKAN' or proker_akses.kepala_di(user, program.unit))


def boleh_tulis_data(user, unit, tahun):
    """Bukti data unit tahun ``tahun``: pencatat, selama semua program yang memakai datanya dapat
    disunting."""
    return proker_akses.bisa_catat(user, unit) and not ProgramKerja.objects.filter(
        unit_id=unit.pk, tahun=tahun + 1,
    ).exclude(status__in=proker_akses.STATUS_BISA_DISUNTING).exists()


def bisa_hapus(user, bukti):
    if bukti.data_unit_id:
        return bisa_tulis_bukti(user, bukti)
    program = program_pemilik(bukti)
    if bukti.pelaksanaan_id or bukti.rapat_id:
        return boleh_hapus_catatan(user, program)
    return proker_akses.bisa_sunting(user, program.unit, program.status)


def _salinan_berkas(bukti):
    """EvidenceFile yang memakai objek penyimpanan bukti ini (salinan dan klonnya di halaman EP)."""
    cocok = Q(pk=bukti.salinan_ep_id)  # pk=None tidak cocok dengan baris mana pun
    if bukti.file_url:
        cocok |= Q(file_url=bukti.file_url)
    if bukti.path:
        cocok |= Q(file=bukti.path)
    return EvidenceFile.objects.filter(cocok)


def _path_dipakai_bukti_lain(bukti):
    return bool(bukti.path) and BuktiProker.objects.filter(
        path=bukti.path).exclude(pk=bukti.pk).exists()


def tandai_sumber_dihapus(daftar_bukti):
    """Sebelum baris bukti dihapus: salinannya di halaman EP tetap ada dan diberi tanda."""
    for bukti in daftar_bukti:
        salinan = (EvidenceFile.objects.filter(pk=bukti.salinan_ep_id)
                   if _path_dipakai_bukti_lain(bukti) else _salinan_berkas(bukti))
        salinan.update(sumber_dihapus=True)


def _hapus_berkas(bukti):
    if not bukti.path:
        return
    lokal = not bukti.file_url or bukti.file_url.startswith(settings.MEDIA_URL)
    try:
        # delete() milik SupabaseMediaStorage menelan galat, jadi path-nya dihapus sebagai objek.
        if not lokal or isinstance(default_storage, SupabaseMediaStorage):
            hapus_objek(bukti.path)
        else:
            default_storage.delete(bukti.path)
            if default_storage.exists(bukti.path):
                raise HapusGagal('berkas lokal masih ada')
    except (HapusGagal, OSError) as exc:
        logger.error('Gagal menghapus berkas bukti #%s: %s', bukti.pk, exc)
        raise BuktiDitolak(PESAN_HAPUS_GAGAL) from None


def hapus_bukti(bukti, user):
    """Hapus satu bukti. Objek penyimpanan lebih dulu, lalu barisnya (F6-R9); objek yang
    masih dipakai salinan EP atau bukti lain tidak dihapus."""
    if not bisa_akses_bukti(user, bukti):
        raise PermissionDenied
    with transaction.atomic():
        terkini = _kunci_bukti(bukti)
        if not bisa_hapus(user, terkini):
            raise PermissionDenied
        kolom = next(k for k in ('program', 'masalah', 'data_unit', 'tor', 'pelaksanaan', 'rapat')
                     if getattr(terkini, f'{k}_id'))
        if not (_salinan_berkas(terkini).exists() or _path_dipakai_bukti_lain(terkini)):
            _hapus_berkas(terkini)
        tandai_sumber_dihapus([terkini])
        AuditLog.objects.create(
            user=user, aksi='DELETE', model_name='BuktiProker',
            object_repr=f'Bukti {terkini.jenis} - {terkini.nama}'[:250],
            detail=(f'Bukti Program Kerja Unit dihapus ({kolom} #{getattr(terkini, kolom + "_id")}, '
                    f'bukti #{terkini.pk})'))
        terkini.delete()
