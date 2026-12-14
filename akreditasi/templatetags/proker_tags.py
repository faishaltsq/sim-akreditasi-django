"""Tag inklusi menu topbar modul Program Kerja dan dropdown Dokumen."""
import logging

from django import template
from django.utils import timezone

from akreditasi import proker_akses
from akreditasi import pusat_berkas as pb
from akreditasi.models import EvidenceFile

logger = logging.getLogger(__name__)
register = template.Library()

#: Jumlah dokumen Pusat Berkas yang ditampilkan pada dropdown Dokumen.
BATAS_DOKUMEN = 8


@register.inclusion_tag('akreditasi/proker/_menu_topbar.html')
def proker_menu_topbar(request):
    """Konteks menu Program Kerja.

    ``kelompok`` berisi program per jenis; masih kosong pada Fase 0 dan diisi
    saat model program tersedia (Fase 1).
    """
    tahun_ini = timezone.localdate().year
    return {
        'kelompok': [], 'tahun_ini': tahun_ini, 'tahun_depan': tahun_ini + 1,
        'bisa_struktur': proker_akses.bisa_kelola_struktur(getattr(request, 'user', None)),
    }


@register.inclusion_tag('akreditasi/proker/_menu_dokumen.html')
def dokumen_menu_topbar(request):
    """Dokumen Pusat Berkas terbaru. Aturan lihat sama dengan halaman Pusat Berkas."""
    daftar = []
    try:
        if pb.bisa_lihat(getattr(request, 'user', None)):
            qs = (EvidenceFile.objects
                  .filter(kelompok__in=pb.KELOMPOK, requirement__isnull=True)
                  .only('id', 'file_name', 'uploaded_at')
                  .order_by('-uploaded_at', '-pk')[:BATAS_DOKUMEN])
            daftar = [{'f': f, 'nama': pb.nama_tampil(f.file_name)} for f in qs]
    except Exception:
        logger.exception('Dropdown Dokumen gagal dihitung; dirender kosong.')
    return {'daftar': daftar}
