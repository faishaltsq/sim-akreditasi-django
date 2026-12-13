"""Pengingat kontrol H-1 Poli Bedah: daftar booking besok dan kirim massal WhatsApp.

Tidak ada penjadwal latar; petugas menekan tombol kirim. Idempotensi per booking
dan tanggal lewat ``idempotency_key``; hanya log SENT yang final, log lain
(SIMULASI, THROTTLED, FAILED) tidak menghalangi kirim ulang, yang memakai kunci bersufiks
``:uN`` karena kunci pada ``WhatsAppLog`` unik. Pengiriman massal tanpa backoff
dan dengan anggaran waktu agar muat dalam batas fungsi Vercel.
"""
import logging
import time

from django.db import transaction
from django.db.models import Q

from accounts.unit_scope import kode_rantai_unit
from pasien.models import BookingKontrol, WhatsAppLog
from pasien.services.whatsapp import kirim_pesan_wa, normalisasi_nomor

logger = logging.getLogger(__name__)

JENIS_PESAN = 'REMINDER_H1'
ANGGARAN_DETIK = 25
_jam = time.monotonic
ALASAN_TERTAHAN = 'Nomor sama dengan pasien lain dalam 5 detik; kirim ulang sebentar lagi.'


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


def _log_booking(booking):
    dasar = kunci_idempoten(booking)
    return WhatsAppLog.objects.filter(
        Q(idempotency_key=dasar) | Q(idempotency_key__startswith=f'{dasar}:u'))


def _kunci_kirim(booking):
    """``(kunci, sudah_terkirim)``; kunci bersufiks ``:uN`` bila sudah ada percobaan gagal."""
    log = _log_booking(booking)
    if log.filter(status='SENT').exists():
        return None, True
    dasar = kunci_idempoten(booking)
    jumlah = log.count()
    return (dasar if jumlah == 0 else f'{dasar}:u{jumlah + 1}'), False


def susun_pesan(booking):
    """Nama pasien, tanggal, jam estimasi, dan nama poli saja; tanpa data klinis."""
    waktu = f' pukul {booking.jam_estimasi:%H:%M}' if booking.jam_estimasi else ''
    return (f'Yth. {booking.pasien.nama_lengkap}, kami mengingatkan jadwal kontrol Anda '
            f'pada {booking.tanggal:%d/%m/%Y}{waktu} di {booking.unit.name}. '
            'Mohon hadir tepat waktu.')


def kirim_massal(daftar, user):
    """Kirim pengingat per booking tanpa backoff; galat satu booking tidak menghentikan sisanya.

    Berhenti memulai pengiriman baru setelah ``ANGGARAN_DETIK``; booking yang belum
    terjangkau dihitung ``sisa`` dan dilanjutkan oleh pengiriman berikutnya.
    """
    hasil = {'terkirim': 0, 'dilewati': 0, 'gagal': 0, 'sisa': 0, 'simulasi': False, 'tertahan': 0}
    mulai = _jam()
    for indeks, booking in enumerate(daftar):
        if _jam() - mulai >= ANGGARAN_DETIK:
            hasil['sisa'] = len(daftar) - indeks
            break
        nomor = (booking.pasien.no_hp or '').strip()
        if not nomor:
            hasil['dilewati'] += 1
            continue
        kunci, sudah = _kunci_kirim(booking)
        if sudah:
            hasil['dilewati'] += 1
            continue
        try:
            with transaction.atomic():
                # Kunci baris booking agar dua klik bersamaan tidak mengirim ganda.
                # Baca ulang status di bawah kunci: dokter bisa membatalkan sejak daftar dibuat.
                if not BookingKontrol.objects.select_for_update().filter(
                        pk=booking.pk, status='BOOKED').exists():
                    hasil['dilewati'] += 1
                    continue
                kunci, sudah = _kunci_kirim(booking)
                if sudah:
                    hasil['dilewati'] += 1
                    continue
                respons = kirim_pesan_wa(
                    nomor, susun_pesan(booking), jenis_pesan=JENIS_PESAN,
                    idempotency_key=kunci, percobaan_maks=1)
        except Exception:
            logger.exception('Pengingat kontrol %s oleh %s gagal', booking.pk, getattr(user, 'pk', None))
            hasil['gagal'] += 1
            continue
        mode = respons.get('mode')
        if mode in ('duplicate', 'invalid_number'):
            hasil['dilewati'] += 1
        elif respons.get('success'):
            hasil['terkirim'] += 1
            if mode == 'simulated':
                hasil['simulasi'] = True
        else:
            hasil['gagal'] += 1
            if mode == 'throttled':
                hasil['tertahan'] += 1
    return hasil
