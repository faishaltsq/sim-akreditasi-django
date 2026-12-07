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
    """``(berat, waktu tanda tangan)`` pembanding, atau ``(None, None)``."""
    berat, signed_at, _ = _previous_row(visit)
    return berat, signed_at


def _previous_row(visit):
    """``(berat, waktu tanda tangan, waktu kunjungan)`` pembanding.

    Pembanding adalah kunjungan jantung pasien yang sama yang **terjadi lebih
    dulu** dan tidak dibatalkan; yang paling dekat waktunya menang. Dari tiap
    kunjungan hanya revisi terakhirnya yang dibaca, sehingga addendum pada
    kunjungan lama tidak menggeser kunjungan yang lebih baru dan berat yang
    sudah dikosongkan addendum tidak dihidupkan kembali.
    """
    from pasien.models import IgdAssessmentRevision

    rows = (
        IgdAssessmentRevision.objects
        .filter(
            workflow__service_line=_poli_visit(visit).service_line,
            workflow__kunjungan__pasien_id=visit.pasien_id,
            workflow__kunjungan__tanggal_masuk__lt=visit.tanggal_masuk,
        )
        .exclude(workflow__kunjungan__status='BATAL')
        .order_by('-workflow__kunjungan__tanggal_masuk', '-workflow__kunjungan_id',
                  '-revision')
        .values_list('workflow__kunjungan_id', 'snapshot', 'signed_at',
                     'workflow__kunjungan__tanggal_masuk')
    )
    read = set()
    for visit_id, snapshot, signed_at, visit_at in rows.iterator(chunk_size=50):
        if visit_id in read:
            continue
        read.add(visit_id)
        payload = ((snapshot or {}).get('draft_payload') or {}).get('4') or {}
        raw = payload.get('berat_badan')
        if raw in (None, ''):
            continue
        try:
            berat = Decimal(str(raw))
        except (ArithmeticError, ValueError, TypeError):
            continue
        return berat, signed_at, visit_at
    return None, None, None


def _poli_visit(visit):
    """Poli milik kunjungan; unit tak terdaftar dianggap Jantung (perilaku lama)."""
    from pasien import poli_registry

    kode = visit.unit_kerja.code if visit.unit_kerja_id else None
    return poli_registry.by_unit_code(kode) or poli_registry.by_poli('POLI_JANTUNG')


def has_earlier_cardiac_visit(visit):
    """True bila pasien sudah pernah berkunjung ke poli kunjungan ini sebelum episode ini.

    Nama lama dipertahankan: untuk Jantung artinya "pernah ke jantung", untuk
    poli lain "pernah ke poli yang sama".

    Membedakan "kunjungan pertama" dari "pernah berkunjung tetapi belum ada
    berat yang difinalisasi": menyebut pasien lama sebagai pasien pertama adalah
    pernyataan klinis yang salah. Unit kunjungan ditentukan dengan aturan yang
    sama dengan antrean, termasuk kunjungan lama yang hanya punya ``poliklinik``.
    """
    from akreditasi.layanan_unit import alias_index, visit_unit_code
    from pasien.models import KunjunganPasien
    poli = _poli_visit(visit)
    earlier = (
        KunjunganPasien.objects
        .filter(pasien_id=visit.pasien_id, tanggal_masuk__lt=visit.tanggal_masuk)
        .exclude(status='BATAL')
        .select_related('unit_kerja', 'bed__ruangan')
    )
    if earlier.filter(igd_workflow__service_line=poli.service_line).exists():
        return True
    index = alias_index()
    return any(visit_unit_code(row, index) == poli.unit_code for row in earlier)


def weight_delta(visit, current):
    """``{'value','previous','previous_at','previous_visit_at'}`` atau ``None``.

    ``None`` bila tidak ada yang dapat dibandingkan; pemanggil menyebut sebabnya,
    bukan menulis ``0 kg``.
    """
    if current in (None, ''):
        return None
    previous, previous_at, previous_visit_at = _previous_row(visit)
    if previous is None:
        return None
    try:
        value = Decimal(str(current)) - previous
    except (ArithmeticError, ValueError, TypeError):
        return None
    return {
        'value': value, 'previous': previous, 'previous_at': previous_at,
        'previous_visit_at': previous_visit_at,
    }
