"""Tiket IBS untuk unit penerima (Sp.An dan UTD/BDRS) dan daftar jadwal IBS lintas pasien.

Unit penerima dibaca dari settings (``IBS_UNIT_KONSUL_ANESTESI``, ``IBS_UNIT_PERMINTAAN_DARAH``)
dan dicocokkan dengan rantai unit pengguna. Hanya STAF_NAKES atau KEPALA_UNIT unit penerima
yang boleh mengubah status; superuser hanya membaca.
"""
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, DateField, F, IntegerField, Q, TimeField, Value, When
from django.utils import timezone

from accounts.unit_scope import unit_memuat_kode
from akreditasi.models import AuditLog
from pasien.ibs_models import STATUS_AKTIF, JadwalOperasi, KonsulPraAnestesi, PermintaanDarah

PERAN_PENERIMA = ('STAF_NAKES', 'KEPALA_UNIT')
JENIS = {
    'ANESTESI': (KonsulPraAnestesi, 'IBS_UNIT_KONSUL_ANESTESI', 'KONSUL_ANESTESI', 'Konsul pra-anestesi'),
    'DARAH': (PermintaanDarah, 'IBS_UNIT_PERMINTAAN_DARAH', 'DARAH_SIAP', 'Permintaan darah'),
}
STATUS_TIKET_TERBUKA = ('MENUNGGU', 'DIPROSES')
HARI_RIWAYAT = 7
TRANSISI = {
    'MENUNGGU': ('DIPROSES', 'DITOLAK'),
    'DIPROSES': ('SELESAI', 'DITOLAK'),
}


def _galat(pesan):
    return ValidationError({'__all__': [pesan]})


def _kode_unit(jenis):
    if jenis not in JENIS:
        raise ValueError(f'Jenis tiket tidak dikenal: {jenis}')
    return getattr(settings, JENIS[jenis][1])


def _peran(user):
    profil = getattr(user, 'profile', None)
    return getattr(profil, 'role', None)


def jenis_tiket(tiket):
    for jenis, (model, *_rest) in JENIS.items():
        if isinstance(tiket, model):
            return jenis
    raise ValueError('Bukan tiket IBS.')


def unit_penerima(user, jenis):
    """True bila rantai unit pengguna memuat kode unit penerima jenis tiket ini."""
    return unit_memuat_kode(user, _kode_unit(jenis))


def boleh_mengubah(user, jenis):
    """Hanya STAF_NAKES/KEPALA_UNIT di unit penerima; superuser tidak punya hak ubah."""
    if user.is_superuser:
        return False
    return unit_penerima(user, jenis) and _peran(user) in PERAN_PENERIMA


def boleh_melihat(user, jenis):
    return bool(user.is_superuser) or boleh_mengubah(user, jenis)


PERAN_DAFTAR_IBS = ('STAF_NAKES', 'KEPALA_UNIT')


def boleh_daftar_ibs(user):
    """Akses daftar jadwal IBS lintas pasien: superuser, atau staf/kepala unit terkait."""
    if user.is_superuser:
        return True
    profil = getattr(user, 'profile', None)
    if profil is None or profil.role not in PERAN_DAFTAR_IBS:
        return False
    kode = ('POLI-BEDAH', 'IBS', settings.IBS_UNIT_KONSUL_ANESTESI, settings.IBS_UNIT_PERMINTAAN_DARAH)
    return any(unit_memuat_kode(user, k) for k in kode)


def tiket_masuk(user, jenis):
    """Tiket jenis ``ANESTESI``/``DARAH`` yang boleh dilihat pengguna; selain itu kosong."""
    model = JENIS[jenis][0]
    if not boleh_melihat(user, jenis):
        return model.objects.none()
    terbuka = Q(status__in=STATUS_TIKET_TERBUKA)
    batas = timezone.now() - timedelta(days=HARI_RIWAYAT)
    return (model.objects.select_related('jadwal__kunjungan__pasien', 'diproses_oleh')
            .filter((terbuka & Q(jadwal__status__in=STATUS_AKTIF))
                    | (Q(status__in=('SELESAI', 'DITOLAK')) & Q(diproses_at__gte=batas)))
            .annotate(
                grup=Case(When(terbuka, then=Value(0)), default=Value(1), output_field=IntegerField()),
                urut_tgl=Case(When(terbuka, then=F('jadwal__tanggal_operasi')), output_field=DateField()),
                urut_jam=Case(When(terbuka, then=F('jadwal__jam_mulai')), output_field=TimeField()))
            .order_by('grup', 'urut_tgl', 'urut_jam', '-diproses_at', 'pk'))


@transaction.atomic
def ubah_status(tiket, user, status, jawaban=''):
    """Pindahkan tiket: MENUNGGU>DIPROSES>SELESAI, atau MENUNGGU/DIPROSES>DITOLAK (jawaban wajib)."""
    jenis = jenis_tiket(tiket)
    if not boleh_mengubah(user, jenis):
        raise PermissionDenied('Hanya staf atau Kepala Unit penerima yang dapat mengubah status tiket.')
    model, _kode, butir, nama = JENIS[jenis]
    # Urutan kunci sama dengan ``ibs.batalkan_jadwal``: jadwal dulu, baru tiket (cegah deadlock).
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=tiket.jadwal_id)
    tiket = model.objects.select_for_update().get(pk=tiket.pk)
    if jadwal.status not in STATUS_AKTIF:
        raise _galat(f'Jadwal operasi sudah {jadwal.get_status_display()}; tiket tidak dapat diproses lagi.')
    if status not in TRANSISI.get(tiket.status, ()):
        raise _galat(f'{nama} berstatus {tiket.get_status_display()} dan tidak dapat diubah ke {status}.')
    jawaban = (jawaban or '').strip()
    if status == 'DITOLAK' and not jawaban:
        raise _galat('Penolakan wajib disertai jawaban.')
    if len(jawaban) > 300:
        raise _galat('Jawaban paling banyak 300 karakter.')
    tiket.status = status
    tiket.diproses_oleh = user
    tiket.diproses_at = timezone.now()
    if jawaban:
        tiket.jawaban = jawaban
    tiket.save(update_fields=['status', 'diproses_oleh', 'diproses_at', 'jawaban'])
    if status == 'SELESAI':
        daftar = dict(jadwal.daftar_periksa or {})
        if jadwal.daftar_periksa_final_at is None and not daftar.get(butir):
            daftar[butir] = True
            jadwal.daftar_periksa = daftar
            jadwal.save(update_fields=['daftar_periksa', 'updated_at'])
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name=model.__name__,
                            object_repr=f'{nama} jadwal #{tiket.jadwal_id}',
                            detail=f'Status tiket menjadi {status}')
    return tiket


def daftar_ibs(tanggal, ruang=None):
    """Jadwal aktif lintas pasien pada ``tanggal``, urut jam mulai; ``ruang`` menyaring ruang OK."""
    qs = (JadwalOperasi.objects.filter(status__in=STATUS_AKTIF, tanggal_operasi=tanggal)
          .select_related('kunjungan__pasien'))
    if ruang:
        qs = qs.filter(ruang_ok__iexact=ruang)
    return qs.order_by('jam_mulai', 'pk')
