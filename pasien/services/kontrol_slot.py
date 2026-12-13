"""Kapasitas dan booking kunjungan kontrol Poli Bedah dari ``JadwalDokterPoli``.

Jadwal dikunci dengan string ``nama_dokter`` dan ``poliklinik`` seperti
``KunjunganPasien.dpjp``/``poliklinik``; status ``PENUH``/``BUKA`` adalah bendera
pendaftaran hari-H dan tidak berlaku untuk tanggal kontrol.
"""
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction

from pasien.models import BookingKontrol, JadwalDokterPoli
from pasien.professional_care_models import PenugasanDpjpEpisode

CATATAN_TANPA_SLOT = 'Kuota penuh atau dokter tidak praktik'
CATATAN_TANGGAL_DIUBAH = 'Tanggal kontrol diubah'


def jadwal_kontrol(visit):
    """Jadwal dokter DPJP kunjungan pada poliklinik yang sama, atau ``None``."""
    if not visit.dpjp:
        return None
    return JadwalDokterPoli.objects.filter(
        poliklinik=visit.poliklinik, nama_dokter=visit.dpjp).order_by('pk').first()


def _terpakai(jadwal, tanggal, kecuali_kunjungan=None):
    booking = BookingKontrol.objects.filter(jadwal=jadwal, tanggal=tanggal, status='BOOKED')
    if kecuali_kunjungan is not None:
        booking = booking.exclude(kunjungan_asal=kecuali_kunjungan)
    return booking.count() + jadwal.get_terdaftar_hari_ini(tanggal)


def sisa_kuota(jadwal, tanggal):
    """Sisa kuota kontrol pada ``tanggal``; ``None`` bila dokter tidak praktik."""
    if jadwal is None or jadwal.status_ketersediaan == 'LIBUR' or not jadwal.praktik_pada(tanggal):
        return None
    return max(0, jadwal.kuota_maksimal - _terpakai(jadwal, tanggal))


def _dokter_utama(visit):
    penugasan = (PenugasanDpjpEpisode.objects
                 .filter(visit=visit, assignment_type='PRIMARY', is_active=True)
                 .select_related('doctor').order_by('-pk').first())
    return penugasan.doctor if penugasan else None


def _jam_estimasi(jadwal, terpakai):
    mulai = datetime.combine(datetime.min, jadwal.jam_mulai)
    return (mulai + timedelta(minutes=terpakai * jadwal.durasi_per_pasien_menit)).time()


def _booking_aktif_lain(visit, tanggal):
    return BookingKontrol.objects.filter(
        pasien=visit.pasien, unit=visit.unit_kerja, tanggal=tanggal,
        status__in=BookingKontrol.AKTIF).first()


def booking_dari_rencana(visit, user, tanggal):
    """Selaraskan booking kontrol kunjungan dengan tanggal rencana Langkah 9.

    Idempoten per kunjungan asal; tidak pernah melempar karena kapasitas atau duplikat.
    """
    if visit.unit_kerja_id is None:
        return None
    saat_ini = BookingKontrol.objects.filter(
        kunjungan_asal=visit, status__in=('BOOKED', 'TANPA_SLOT')).first()
    if saat_ini is not None:
        if tanggal is not None and saat_ini.tanggal == tanggal:
            return saat_ini
        saat_ini.status = 'BATAL'
        saat_ini.catatan = CATATAN_TANGGAL_DIUBAH
        saat_ini.save(update_fields=['status', 'catatan'])
    if tanggal is None:
        return None
    ada = _booking_aktif_lain(visit, tanggal)
    if ada is not None:
        return ada
    jadwal = jadwal_kontrol(visit)
    sisa = sisa_kuota(jadwal, tanggal)
    if sisa:
        status, catatan = 'BOOKED', ''
        jam = _jam_estimasi(jadwal, _terpakai(jadwal, tanggal))
    else:
        status, catatan, jam = 'TANPA_SLOT', CATATAN_TANPA_SLOT, None
    try:
        with transaction.atomic():
            return BookingKontrol.objects.create(
                kunjungan_asal=visit, pasien=visit.pasien, unit=visit.unit_kerja,
                dokter=_dokter_utama(visit), jadwal=jadwal, tanggal=tanggal,
                jam_estimasi=jam, status=status, dibuat_oleh=user, catatan=catatan)
    except IntegrityError:
        ada = _booking_aktif_lain(visit, tanggal)
        if ada is None:
            raise
        return ada
