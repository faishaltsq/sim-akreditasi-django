"""Task 6.2: PDF dokumen pasien Poli Bedah dan cetak RM lengkap; akses lewat RBAC poli."""
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from akreditasi.models import RumahSakitProfile
from pasien.ibs_views import _kunjungan_bedah
from pasien.services import bedah_dokumen
from pasien.tindakan_models import TindakanBedahPoli


def _pdf(data, nama):
    respons = HttpResponse(data, content_type='application/pdf')
    respons['Content-Disposition'] = f'inline; filename="{nama}.pdf"'
    return respons


@login_required
@require_GET
@never_cache
def bedah_dokumen_pdf(request, pk, kode):
    """Satu dari tiga dokumen baru; 404 bila kode tak dikenal atau gerbang disposisi belum terpenuhi."""
    if kode not in bedah_dokumen.DOKUMEN_BARU:
        raise Http404
    visit, workflow = _kunjungan_bedah(request, pk, tulis=False)
    ada, _alasan = bedah_dokumen._tersedia(kode, visit, workflow)
    if not ada:
        raise Http404
    data = bedah_dokumen.bangun_pdf(kode, visit, workflow, RumahSakitProfile.objects.first())
    return _pdf(data, f'{kode}_{visit.pasien.no_rm}')


@login_required
@require_GET
@never_cache
def bedah_rm_lengkap_pdf(request, pk):
    """Cetak RM lengkap: seluruh langkah terisi ditambah CPPT SOAP/ADIME terverifikasi."""
    visit, workflow = _kunjungan_bedah(request, pk, tulis=False)
    # Asuhan Langkah 8 disimpan di luar draf langkah, jadi bisa ada sebelum alur kerja dibuat.
    if workflow is None and not visit.asuhan_ppa.filter(active=True).exists():
        raise Http404
    data = bedah_dokumen.bangun_rm_lengkap(visit, workflow, RumahSakitProfile.objects.first())
    return _pdf(data, f'RM_LENGKAP_{visit.pasien.no_rm}')


@login_required
@require_GET
@never_cache
def bedah_laporan_tindakan_pdf(request, pk, tid):
    """Laporan satu tindakan bedah minor; 404 bila tindakan milik kunjungan lain."""
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=False)
    tindakan = get_object_or_404(
        TindakanBedahPoli.objects.select_related('master', 'icd9', 'timeout_oleh', 'pesanan_pa'),
        pk=tid, kunjungan=visit)
    data = bedah_dokumen.bangun_laporan_tindakan(tindakan, visit, bedah_dokumen.profil_rs_bedah(visit))
    return _pdf(data, f'LAPORAN_TINDAKAN_{visit.pasien.no_rm}_{tindakan.pk}')


@login_required
@require_GET
@never_cache
def bedah_insiden_pdf(request, pk):
    """Laporan insiden otomatis Langkah 10 milik kunjungan ini; 404 bila tidak ada insiden."""
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=False)
    insiden = visit.insiden_otomatis.first()
    if insiden is None:
        raise Http404
    data = bedah_dokumen.bangun_laporan_insiden(insiden, visit, bedah_dokumen.profil_rs_bedah(visit))
    return _pdf(data, f'LAPORAN_INSIDEN_{visit.pasien.no_rm}')
