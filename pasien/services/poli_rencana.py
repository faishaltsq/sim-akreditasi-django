"""Pembaca isian rencana poli jantung setelah pemindahan ke Langkah 9.

Isian rencana (tindak lanjut, terapi, edukasi, jadwal kontrol) dahulu
disimpan di draf Langkah 8. Episode yang direkam sebelum pemindahan tetap
harus terbaca, jadi semua pembaca memakai :func:`nilai_rencana` dan bukan
membaca kunci draf secara langsung.
"""


def _field_rencana():
    from pasien.workflow_schemas import RAJAL_JANTUNG_STEPS

    spec = RAJAL_JANTUNG_STEPS.get(9)
    return tuple(spec.fields) if spec is not None else ()


def nama_field_rencana():
    """Nama field ber-``roles`` pada Langkah 9 (yang pindah dari Langkah 8)."""
    return tuple(field.name for field in _field_rencana() if field.roles)


def nilai_rencana(draft_payload):
    """Gabungkan draf Langkah 9 dengan draf Langkah 8 warisan.

    Nilai Langkah 9 menang. Kunci yang belum ada di sana diambil dari draf
    Langkah 8 supaya isian lama tidak hilang dari layar maupun dari dokumen.
    """
    draft = draft_payload or {}
    baru = dict(draft.get('9') or {})
    lama = draft.get('8') or {}
    for name in nama_field_rencana():
        if name not in baru and name in lama:
            baru[name] = lama[name]
    return baru
