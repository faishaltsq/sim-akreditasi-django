"""Lampu lalu lintas capaian indikator (P8). Fungsi murni, dipakai bersama Tahap 5 dan 6."""

AMBANG_HIJAU = 100
AMBANG_KUNING = 85


def persen_pencapaian(capaian, target, arah):
    """Persen capaian terhadap target; None bila capaian atau target tidak ada.

    Arah MIN: makin besar makin baik. Arah MAX: makin kecil makin baik.
    Dibulatkan 6 desimal agar galat titik mengambang tidak menjatuhkan nilai tepat di ambang.
    """
    if capaian is None or target is None:
        return None
    if arah == 'MAX':
        if capaian <= target:
            return 100.0
        return round(float(target) / float(capaian) * 100, 6)  # capaian > target >= 0, jadi capaian > 0
    if target == 0:
        return 100.0
    return round(float(capaian) / float(target) * 100, 6)


def lampu(persen):
    """HIJAU >= 100, KUNING >= 85, selain itu MERAH; None bila persen None."""
    if persen is None:
        return None
    if persen >= AMBANG_HIJAU:
        return 'HIJAU'
    if persen >= AMBANG_KUNING:
        return 'KUNING'
    return 'MERAH'
