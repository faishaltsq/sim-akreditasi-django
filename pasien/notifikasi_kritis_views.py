"""Endpoint badge nilai kritis untuk dashboard poli dan modul asesmen."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .services.nilai_kritis import MENIT_ESKALASI, perlu_eskalasi
from .services.notifikasi_kritis import BATAS_DAFTAR, akui_kritis, kritis_belum_diakui


@login_required
@require_GET
@never_cache
def notifikasi_kritis(request):
    items = []
    sekarang = timezone.now()
    for order in kritis_belum_diakui(request.user)[:BATAS_DAFTAR]:
        kunjungan = order.kunjungan
        pasien = kunjungan.pasien if kunjungan is not None else None
        items.append({
            'order_id': order.pk,
            'pasien': pasien.nama_lengkap if pasien is not None else '',
            'no_rm': pasien.no_rm if pasien is not None else '',
            'pemeriksaan': order.nama_pemeriksaan,
            'catatan': order.critical_value_catatan,
            'ditemukan': order.critical_found_at.isoformat() if order.critical_found_at else '',
            'eskalasi': perlu_eskalasi(order, sekarang),
            'menit_eskalasi': MENIT_ESKALASI,
            'akui_url': reverse('pasien:notifikasi_kritis_akui', args=[order.pk]),
            'kunjungan_url': (
                reverse('pasien:poli_workflow', args=[kunjungan.pk])
                if kunjungan is not None else ''  # noqa: E501
            ),
        })
    return JsonResponse({
        'count': len(items), 'items': items,
        'eskalasi': sum(1 for item in items if item['eskalasi']),
    })


@login_required
@require_POST
@never_cache
def akui(request, pk):
    try:
        akui_kritis(pk, request.user)
    except PermissionDenied as exc:
        return JsonResponse({'error': str(exc)}, status=403)
    return JsonResponse({'ok': True})
