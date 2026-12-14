"""Rekap insiden keselamatan dan K3 per unit (agregat, tanpa identitas)."""
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.risiko_models import InsidenKeselamatan

JENIS_BAKU = ('KPC', 'KNC', 'KTC', 'KTD', 'SENTINEL')


def rekap_insiden(unit, tahun):
    """Jumlah insiden per jenis (urutan baku) plus ``K3`` (baca saja dari sdm).

    ``K3`` bernilai None bila modul sdm tidak dapat diimpor.
    """
    S = cakupan_ids(unit)
    dasar = InsidenKeselamatan.objects.filter(unit_id__in=S, tanggal_kejadian__year=tahun)
    hasil = {j: dasar.filter(jenis_insiden=j).count() for j in JENIS_BAKU}
    try:
        from sdm.models.k3 import InsidenK3Pegawai
        hasil['K3'] = InsidenK3Pegawai.objects.filter(
            unit_kerja_id__in=S, tanggal__year=tahun).count()
    except ImportError:
        hasil['K3'] = None
    return hasil
