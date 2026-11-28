"""S4-L2 - selisih berat badan terhadap kunjungan jantung sebelumnya.

Pasien gagal jantung menahan cairan tanpa gejala yang terlihat; kenaikan 2 kg
dalam beberapa hari adalah sinyal retensi akut. Nilainya dihitung dari revisi
**tersimpan** pasien yang sama (``IgdAssessmentRevision.snapshot``), bukan dari
draft episode lain yang belum ditandatangani: pembanding yang belum sah bukan
pembanding.

Modul ini tidak mengimpor view atau template.
"""
from decimal import Decimal


def previous_weight(visit):
    """``(berat, waktu)`` kunjungan jantung sebelumnya, atau ``(None, None)``.

    Sumber: revisi terakhir (``-signed_at``) milik workflow
    ``service_line='RAJAL_JANTUNG'`` pasien yang sama, selain kunjungan ini,
    yang snapshot-nya memuat ``draft_payload['4']['berat_badan']``.
    """
    from pasien.models import IgdAssessmentRevision
    from pasien.services.igd_assessment_workflow import RAJAL_JANTUNG_SERVICE_LINE

    rows = (
        IgdAssessmentRevision.objects
        .filter(
            workflow__service_line=RAJAL_JANTUNG_SERVICE_LINE,
            workflow__kunjungan__pasien_id=visit.pasien_id,
        )
        .exclude(workflow__kunjungan_id=visit.pk)
        .order_by('-signed_at')
        .values_list('snapshot', 'signed_at')
    )
    for snapshot, signed_at in rows.iterator(chunk_size=50):
        payload = ((snapshot or {}).get('draft_payload') or {}).get('4') or {}
        raw = payload.get('berat_badan')
        if raw in (None, ''):
            continue
        try:
            berat = Decimal(str(raw))
        except (ArithmeticError, ValueError, TypeError):
            continue
        return berat, signed_at
    return None, None


def weight_delta(visit, current):
    """``{'value','previous','previous_at'}`` atau ``None`` tanpa pembanding.

    ``current`` kosong berarti tidak ada yang dapat dibandingkan; pemanggil
    menampilkan teks "belum ada pembanding", bukan ``0 kg``.
    """
    if current in (None, ''):
        return None
    previous, previous_at = previous_weight(visit)
    if previous is None:
        return None
    try:
        value = Decimal(str(current)) - previous
    except (ArithmeticError, ValueError, TypeError):
        return None
    return {'value': value, 'previous': previous, 'previous_at': previous_at}
