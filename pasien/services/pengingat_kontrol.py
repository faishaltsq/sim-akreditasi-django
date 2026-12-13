"""Pengingat kontrol H-1 Poli Bedah: daftar booking besok dan kirim massal WhatsApp.

Tidak ada penjadwal latar; petugas menekan tombol kirim. Idempotensi diserahkan
ke ``kirim_pesan_wa`` lewat ``idempotency_key`` per booking dan tanggal.
"""
import logging

from accounts.unit_scope import kode_rantai_unit
from pasien.models import BookingKontrol
from pasien.services.whatsapp import kirim_pesan_wa, normalisasi_nomor

logger = logging.getLogger(__name__)

JENIS_PESAN = 'REMINDER_H1'


def daftar_h1(unit, tanggal_kontrol):
    """Booking ``BOOKED`` pada ``tanggal_kontrol`` untuk ``unit`` dan unit turunannya.

    Tiap booking diberi atribut ``tanpa_telepon`` (nomor kosong atau tidak valid).
    """
    kode = unit.code.upper()
    kandidat = (BookingKontrol.objects
                .filter(status='BOOKED', tanggal=tanggal_kontrol)
                .select_related('pasien', 'unit', 'unit__parent', 'unit__parent__parent'))
    daftar = [b for b in kandidat if kode in kode_rantai_unit(b.unit)]
    for booking in daftar:
        booking.tanpa_telepon = not normalisasi_nomor((booking.pasien.no_hp or '').strip())
    return daftar


def kunci_idempoten(booking):
    return f'{JENIS_PESAN}:{booking.pk}:{booking.tanggal}'


def susun_pesan(booking):
    """Nama pasien, tanggal, jam estimasi, dan nama poli saja; tanpa data klinis."""
    waktu = f' pukul {booking.jam_estimasi:%H:%M}' if booking.jam_estimasi else ''
    return (f'Yth. {booking.pasien.nama_lengkap}, kami mengingatkan jadwal kontrol Anda '
            f'pada {booking.tanggal:%d/%m/%Y}{waktu} di {booking.unit.name}. '
            'Mohon hadir tepat waktu.')


def kirim_massal(daftar, user):
    """Kirim pengingat untuk tiap booking; galat satu booking tidak menghentikan sisanya."""
    hasil = {'terkirim': 0, 'dilewati': 0, 'gagal': 0}
    for booking in daftar:
        nomor = (booking.pasien.no_hp or '').strip()
        if not nomor:
            hasil['dilewati'] += 1
            continue
        try:
            respons = kirim_pesan_wa(
                nomor, susun_pesan(booking), jenis_pesan=JENIS_PESAN,
                idempotency_key=kunci_idempoten(booking))
        except Exception:
            logger.exception('Pengingat kontrol %s oleh %s gagal', booking.pk, getattr(user, 'pk', None))
            hasil['gagal'] += 1
            continue
        mode = respons.get('mode')
        if mode in ('duplicate', 'invalid_number'):
            hasil['dilewati'] += 1
        elif respons.get('success'):
            hasil['terkirim'] += 1
        else:
            hasil['gagal'] += 1
    return hasil
