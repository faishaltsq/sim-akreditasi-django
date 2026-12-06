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


def _langkah(workflow, nomor):
    return ((getattr(workflow, 'draft_payload', None) or {}).get(str(nomor))) or {}


def _bedah(workflow):
    return getattr(workflow, 'service_line', None) == _sb.RAJAL_BEDAH_SERVICE_LINE


def instruksi_pra_operasi(workflow):
    """Instruksi penghentian/penyesuaian obat pra-operasi untuk dicetak, atau ``''``."""
    if not _bedah(workflow):
        return ''
    data = _langkah(workflow, 9)
    if data.get('terapi_status_bedah') != _sb.PENGHENTIAN_OBAT:
        return ''
    return (data.get('instruksi_penghentian_obat') or '').strip()


def peringatan_antikoagulan(workflow):
    """Peringatan bila pasien memakai antikoagulan/antiplatelet, operasinya terencana, dan
    instruksi penghentian belum dicatat. Hanya peringatan; tidak menahan penyimpanan."""
    tidak = {'perlu': False, 'obat': []}
    if not _bedah(workflow):
        return tidak
    riwayat = _langkah(workflow, 3)
    if riwayat.get('antikoagulan_status') not in ('ADA_PATUH', 'ADA_TIDAK_PATUH'):
        return tidak
    obat = [_sb.LABELS['obat_pengencer'][kode] for kode in (riwayat.get('obat_pengencer') or [])
            if kode in _sb.ANTIKOAGULAN_ANTIPLATELET]
    if not obat or klasifikasi_urgensi(workflow) not in _sb.URGENSI_WAJIB_INDIKASI:
        return tidak
    if instruksi_pra_operasi(workflow):
        return tidak
    return {'perlu': True, 'obat': obat}


def dokumen_pemicu(visit, workflow):
    """Dokumen yang dipicu rencana tindak lanjut Langkah 9; semua memakai route cetak yang ada.

    Rawat Inap memakai SPRI dan persetujuan rawat inap yang sudah ada; Rujuk Eksternal memakai
    resume rawat jalan bila resume sudah ada.
    """
    if not _bedah(workflow):
        return []
    rencana = _langkah(workflow, 9).get('rencana_tindak_lanjut_bedah')
    if rencana == _sb.RENCANA_RAWAT_INAP:
        return [{'label': 'Surat Perintah Rawat Inap (SPRI)', 'route': 'pasien:cetak_spri'},
                {'label': 'Persetujuan Rawat Inap', 'route': 'pasien:cetak_general_consent'}]
    if rencana == _sb.RENCANA_RUJUK_EKSTERNAL:
        from pasien.models import DischargeRecord
        if DischargeRecord.objects.filter(kunjungan=visit).exists():
            return [{'label': 'Resume Rawat Jalan', 'route': 'pasien:resume_pdf'}]
    return []
