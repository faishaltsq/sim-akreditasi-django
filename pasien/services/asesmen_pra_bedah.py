"""Asesmen pra-bedah terstruktur (DOC-BED-01 bagian B sampai D) dan usulan status puasa.

Penulisan hanya oleh DPJP atau perawat episode. Tanda tangan DPJP (hanya DPJP aktif episode,
ADR-11) mengunci asesmen. Asesmen menyimpan waktu asupan terakhir dan centang manual
``puasa_memenuhi`` (tidak pernah diturunkan dari usulan). ``JadwalOperasi.puasa_*`` (teks instruksi)
dan butir daftar periksa ``PUASA_DIPENUHI`` tidak disentuh.
"""
from datetime import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.ibs_models import KOMORBID_CHOICES, AsesmenPraBedah, JadwalOperasi

# Sesuai pedoman puasa praoperasi ASA [konfirmasi].
PUASA_CAIR_MIN_JAM = 2
PUASA_PADAT_MIN_JAM = 6

PERAN_PENGKAJI = 'PENGKAJI'
PERAN_DPJP = 'DPJP'

_BUKAN_ISIAN = {'id', 'jadwal', 'pengkaji', 'pengkaji_at', 'dpjp', 'dpjp_at', 'created_at', 'updated_at'}
_KUNCI_ISIAN = frozenset(
    f.name for f in AsesmenPraBedah._meta.get_fields()
    if getattr(f, 'concrete', False) and f.name not in _BUKAN_ISIAN)
_KODE_KOMORBID = {k for k, _ in KOMORBID_CHOICES}


def _galat(pesan, kolom='__all__'):
    return ValidationError({kolom: [pesan]})


def _boleh_menulis(user, jadwal):
    from .poli_rbac import DPJP, PERAWAT, resolve_role
    if resolve_role(user, jadwal.kunjungan) not in (DPJP, PERAWAT):
        raise PermissionDenied('Hanya DPJP atau perawat episode yang boleh mengisi asesmen pra-bedah.')


def _jadwal_terkunci(jadwal):
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=jadwal.pk)
    if jadwal.status != 'TERJADWAL':
        raise _galat('Jadwal operasi ini sudah tidak aktif.')
    return jadwal


def _periksa_belum_dikunci(asesmen):
    if asesmen.dpjp_at:
        raise _galat('Asesmen sudah ditandatangani DPJP; isian terkunci.')


def _periksa_komorbid(data):
    nilai = data.get('komorbid', [])
    if not isinstance(nilai, (list, tuple)) or any(k not in _KODE_KOMORBID for k in nilai):
        raise _galat('Komorbid di luar pilihan dokumen.', 'komorbid')
    return list(nilai)


@transaction.atomic
def simpan_asesmen(jadwal, user, data):
    """Simpan isian asesmen (buat atau perbarui); kunci tak dikenal dan pilihan di luar docx ditolak."""
    _boleh_menulis(user, jadwal)
    data = dict(data or {})
    tak_dikenal = sorted(set(data) - _KUNCI_ISIAN)
    if tak_dikenal:
        raise _galat(f'Isian tidak dikenal: {", ".join(tak_dikenal)}.')
    jadwal = _jadwal_terkunci(jadwal)
    asesmen = AsesmenPraBedah.objects.select_for_update().filter(jadwal=jadwal).first()
    baru = asesmen is None
    if baru:
        asesmen = AsesmenPraBedah(jadwal=jadwal)
    else:
        _periksa_belum_dikunci(asesmen)
    if 'komorbid' in data:
        data['komorbid'] = _periksa_komorbid(data)
    for kolom, nilai in data.items():
        setattr(asesmen, kolom, nilai)
    if not baru:
        # Isian berubah: tanda tangan pengkaji sebelumnya tidak lagi mewakili isi, harus diulang.
        asesmen.pengkaji, asesmen.pengkaji_at = None, None
    asesmen.full_clean()
    asesmen.save()
    AuditLog.objects.create(
        user=user, aksi='CREATE' if baru else 'UPDATE', model_name='AsesmenPraBedah',
        object_repr=f'Asesmen pra-bedah jadwal #{jadwal.pk}',
        detail=f'Kolom: {", ".join(sorted(data)) or "-"}')
    return asesmen


@transaction.atomic
def tandatangani(asesmen, user, peran):
    """Tanda tangan pengkaji (perawat atau DPJP) atau DPJP episode (butuh kesimpulan; mengunci)."""
    from .poli_rbac import DPJP, PERAWAT, resolve_role
    if peran not in (PERAN_PENGKAJI, PERAN_DPJP):
        raise _galat('Peran tanda tangan tidak dikenal.', 'peran')
    jadwal = _jadwal_terkunci(asesmen.jadwal)
    role = resolve_role(user, jadwal.kunjungan)
    asesmen = AsesmenPraBedah.objects.select_for_update().get(pk=asesmen.pk)
    if peran == PERAN_DPJP:
        if role != DPJP:
            raise PermissionDenied('Tanda tangan DPJP hanya oleh DPJP episode.')
    elif role not in (DPJP, PERAWAT):
        raise PermissionDenied('Hanya DPJP atau perawat episode yang boleh menandatangani sebagai pengkaji.')
    _periksa_belum_dikunci(asesmen)
    if peran == PERAN_DPJP:
        if not asesmen.kesimpulan:
            raise _galat('Kesimpulan wajib diisi sebelum DPJP menandatangani.', 'kesimpulan')
        asesmen.dpjp, asesmen.dpjp_at = user, timezone.now()
        kolom = ['dpjp', 'dpjp_at', 'updated_at']
    else:
        asesmen.pengkaji, asesmen.pengkaji_at = user, timezone.now()
        kolom = ['pengkaji', 'pengkaji_at', 'updated_at']
    asesmen.save(update_fields=kolom)
    AuditLog.objects.create(
        user=user, aksi='UPDATE', model_name='AsesmenPraBedah',
        object_repr=f'Asesmen pra-bedah jadwal #{jadwal.pk}', detail=f'Tanda tangan {peran}')
    return asesmen


def usulan_puasa(jadwal, padat_terakhir, cair_terakhir):
    """Usulan status puasa dari waktu makan/minum terakhir; murni, tidak menulis apa pun."""
    rencana = timezone.make_aware(datetime.combine(jadwal.tanggal_operasi, jadwal.jam_mulai))

    def selisih(waktu):
        if waktu and timezone.is_naive(waktu):
            waktu = timezone.make_aware(waktu)
        return (rencana - waktu).total_seconds() / 3600 if waktu else None

    cair, padat = selisih(cair_terakhir), selisih(padat_terakhir)
    alasan = []
    if cair is not None and cair < PUASA_CAIR_MIN_JAM:
        alasan.append(f'Cairan bening terakhir kurang dari {PUASA_CAIR_MIN_JAM} jam sebelum jadwal.')
    if padat is not None and padat < PUASA_PADAT_MIN_JAM:
        alasan.append(f'Makan padat terakhir kurang dari {PUASA_PADAT_MIN_JAM} jam sebelum jadwal.')
    memenuhi = None if cair is None or padat is None else not alasan
    return {'padat_jam': padat, 'cair_jam': cair, 'memenuhi': memenuhi, 'alasan': alasan}


def usulan_puasa_asesmen(asesmen):
    """Usulan puasa dari waktu asupan terakhir yang tersimpan di asesmen."""
    return usulan_puasa(asesmen.jadwal, asesmen.puasa_padat_terakhir, asesmen.puasa_cair_terakhir)
