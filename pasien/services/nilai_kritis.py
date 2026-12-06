"""Deteksi nilai kritis penunjang (K2, SKP 2/PP).

Ambang di bawah adalah kebijakan klinis yang sudah berlaku; jangan diubah
tanpa persetujuan Komite Mutu. Modul ini tidak menyimpan data apa pun.
"""
from decimal import Decimal, InvalidOperation

AMBANG_KALIUM = (Decimal('2.8'), Decimal('6.0'))
AMBANG_INR = Decimal('4.5')

PROFIL_BEDAH = 'BEDAH'

#: Ambang kritis Poli Spesialis Bedah (dokumen v2.3 Langkah 7), sebagai data
#: konfigurasi: ``(nama, satuan, bawah, atas)``; batas bersifat eksklusif
#: ("kurang dari", "lebih dari"). Menggantikan ambang umum untuk parameter yang
#: sama (INR) pada episode Bedah; pengesahan klinis konsultan tetap dibutuhkan (G6).
AMBANG_BEDAH = {
    'HB': ('Hemoglobin', 'g/dL', Decimal('7.0'), None),
    'LEUKOSIT': ('Leukosit', '/µL', None, Decimal('25000')),
    'TROMBOSIT': ('Trombosit', '/µL', Decimal('50000'), None),
    'INR': ('INR', '', None, Decimal('3.5')),
}


def _desimal(nilai):
    """Baca nilai menjadi Decimal; koma desimal diterima."""
    teks = str(nilai or '').strip().replace(',', '.')
    if not teks:
        raise ValueError(f'Nilai tidak terbaca: {nilai}')
    try:
        angka = Decimal(teks)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f'Nilai tidak terbaca: {nilai}')
    if not angka.is_finite():
        raise ValueError(f'Nilai tidak terbaca: {nilai}')
    return angka, teks


def _tampil(teks):
    return teks.replace('.', ',')


def _deteksi_bedah(kode, angka, teks):
    nama, satuan, bawah, atas = AMBANG_BEDAH[kode]
    if (bawah is not None and angka < bawah) or (atas is not None and angka > atas):
        return f'{nama} {_tampil(teks)} {satuan}'.rstrip() + ' di luar batas kritis'
    return None


def deteksi_nilai_kritis(parameter, nilai, profil=None):
    """Teks peringatan bila nilai melewati ambang kritis, selain itu None.

    ``profil='BEDAH'`` memakai ``AMBANG_BEDAH`` untuk parameter yang
    didefinisikannya; parameter lain tetap memakai ambang umum.
    """
    kode = str(parameter or '').strip().upper()
    angka, teks = _desimal(nilai)
    if profil == PROFIL_BEDAH and kode in AMBANG_BEDAH:
        return _deteksi_bedah(kode, angka, teks)
    if kode == 'KALIUM':
        bawah, atas = AMBANG_KALIUM
        if angka < bawah or angka > atas:
            return f'Kalium {_tampil(teks)} mmol/L di luar batas kritis'
    elif kode == 'INR' and angka > AMBANG_INR:
        return f'INR {_tampil(teks)} di luar batas kritis'
    return None


def periksa_parameter(daftar, profil=None):
    """Bersihkan baris parameter dan kumpulkan teks kritisnya.

    Baris tanpa nilai dilewati. ValueError dari deteksi dibiarkan naik supaya
    pemanggil dapat menolak hasil yang tidak terbaca.
    """
    baris, kritis = [], []
    for item in daftar or ():
        nilai = str(item.get('nilai') or '').strip()
        if not nilai:
            continue
        parameter = str(item.get('parameter') or '').strip().upper()
        satuan = str(item.get('satuan') or '').strip()
        baris.append({'parameter': parameter, 'nilai': nilai, 'satuan': satuan})
        pesan = deteksi_nilai_kritis(parameter, nilai, profil)
        if pesan:
            kritis.append(pesan)
    return baris, kritis


#: Eskalasi bila belum ada konfirmasi read-back setelah sekian menit (dokumen Langkah 7).
MENIT_ESKALASI = 15


def perlu_eskalasi(order, sekarang):
    """True bila nilai kritis belum di-read-back dan sudah ``MENIT_ESKALASI`` menit.

    Dihitung saat dibaca dari jam temuan; tidak ada pekerja latar. Order tanpa
    jam temuan tidak dapat dihitung sehingga tidak dieskalasi di sini.
    """
    if not order.is_critical_value or order.critical_readback_at or order.status == 'BATAL':
        return False
    if order.critical_found_at is None:
        return False
    return (sekarang - order.critical_found_at).total_seconds() >= MENIT_ESKALASI * 60


def log_pelaporan_kurang(order):
    """Nama kolom log read-back Bedah yang belum terisi, berurutan seperti dokumen."""
    kolom = (
        ('critical_found_at', 'Jam hasil kritis ditemukan'),
        ('critical_reported_at', 'Jam lapor ke DPJP'),
        ('critical_reporter', 'Nama pelapor (unit)'),
        ('critical_reported_to', 'Nama penerima laporan (DPJP)'),
        ('critical_readback_at', 'Konfirmasi tulis dan baca ulang'),
        ('critical_instruction', 'Instruksi tindak lanjut DPJP'),
    )
    return [label for nama, label in kolom if not getattr(order, nama)]
