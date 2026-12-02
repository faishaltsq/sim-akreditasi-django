"""Deteksi nilai kritis penunjang (K2, SKP 2/PP).

Ambang di bawah adalah kebijakan klinis yang sudah berlaku; jangan diubah
tanpa persetujuan Komite Mutu. Modul ini tidak menyimpan data apa pun.
"""
from decimal import Decimal, InvalidOperation

AMBANG_KALIUM = (Decimal('2.8'), Decimal('6.0'))
AMBANG_INR = Decimal('4.5')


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


def deteksi_nilai_kritis(parameter, nilai):
    """Teks peringatan bila nilai melewati ambang kritis, selain itu None."""
    kode = str(parameter or '').strip().upper()
    angka, teks = _desimal(nilai)
    if kode == 'KALIUM':
        bawah, atas = AMBANG_KALIUM
        if angka < bawah or angka > atas:
            return f'Kalium {_tampil(teks)} mmol/L di luar batas kritis'
    elif kode == 'INR' and angka > AMBANG_INR:
        return f'INR {_tampil(teks)} di luar batas kritis'
    return None


def periksa_parameter(daftar):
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
        pesan = deteksi_nilai_kritis(parameter, nilai)
        if pesan:
            kritis.append(pesan)
    return baris, kritis
