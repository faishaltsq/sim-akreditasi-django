"""Alur lanjutan Poli Bedah dari klasifikasi kasus dan urgensi (Langkah 8, dokumen v2.3).

Klasifikasi disimpan di draf Langkah 8; modul ini hanya membaca dan menurunkan alur yang
terbuka, sehingga tidak ada kolom baru dan perubahan klasifikasi langsung mengganti alur.
``aktif`` menamai alur yang dibuka; form IBS (Fase 4) dan alur tindakan poli (Fase 5)
membaca nama yang sama.
"""
from pasien import schemas_bedah as _sb
from pasien.schemas_bedah import rencana_diizinkan  # noqa: F401  (diekspor untuk pemanggil layanan)

KLASIFIKASI_CITO = 'OPERASI_CITO'


def klasifikasi_urgensi(workflow):
    """Kode klasifikasi tersimpan di Langkah 8, atau ``None`` bila belum/ tidak dikenal."""
    data = ((getattr(workflow, 'draft_payload', None) or {}).get('8')) or {}
    kode = data.get('klasifikasi_urgensi_bedah')
    return kode if kode in _sb.URGENSI_ALUR else None


def pemicu_alur(workflow):
    """Alur yang terbuka untuk satu episode Bedah; murni baca, tanpa tulisan DB."""
    kode = klasifikasi_urgensi(workflow)
    if kode is None:
        return {'klasifikasi': None, 'label': '', 'fokus_asuhan': '', 'pemicu': [], 'aktif': (),
                'prioritas_tinggi': False, 'bisa_transfer_igd': False, 'rencana_default': ''}
    alur = _sb.URGENSI_ALUR[kode]
    cito = kode == KLASIFIKASI_CITO
    return {
        'klasifikasi': kode,
        'label': _sb.LABELS['klasifikasi_urgensi_bedah'][kode],
        'fokus_asuhan': alur['fokus'],
        'pemicu': list(alur['pemicu']),
        'aktif': alur['aktif'],
        'prioritas_tinggi': cito,
        'bisa_transfer_igd': cito,
        'rencana_default': alur['rencana_default'],
    }
