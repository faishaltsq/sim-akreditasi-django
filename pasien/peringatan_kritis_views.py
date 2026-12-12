"""Panel eskalasi nilai kritis Bedah untuk dokter jaga dan Kepala Unit (Task 6.1).

Panel ini lintas pasien dan penerimanya bukan anggota tim kunjungan, jadi
gerbangnya bukan ``_kunjungan_bedah``: login, POST + CSRF, ``boleh_eskalasi``
dan keanggotaan order pada antrean pengguna. Endpoint hanya menulis
``critical_followup_at/by``.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import OrderPenunjang
from .services import eskalasi_kritis


def _peran(user):
    profil = getattr(user, 'profile', None)
    return profil.get_role_display() if profil is not None else ''


@login_required
@require_GET
@never_cache
def peringatan_kritis(request):
    if not eskalasi_kritis.mungkin_penerima(request.user, request):
        raise PermissionDenied('Panel ini khusus dokter jaga dan Kepala Unit Bedah.')
    sekarang = timezone.now()
    riwayat = eskalasi_kritis.riwayat_tindak_lanjut(request.user, sekarang, request)
    for order in riwayat:
        pencatat = order.critical_followup_by
        profil = getattr(pencatat, 'profile', None)
        order.pencatat_nama = (profil.full_name if profil and profil.full_name else pencatat.username)
        order.pencatat_peran = _peran(pencatat)
    return render(request, 'pasien/peringatan_kritis.html', {
        'antrean': eskalasi_kritis.antrean_eskalasi(request.user, sekarang, request),
        'riwayat': riwayat,
        'menit': eskalasi_kritis.MENIT_ESKALASI,
    })


def _penerima_order_basi(user, order):
    """Penerima sah yang order Bedah-nya sudah keluar dari antrean (bukan penolakan akses)."""
    kunjungan = order.kunjungan
    unit = kunjungan.unit_kerja if kunjungan is not None else None
    return (unit is not None and unit.code == eskalasi_kritis.UNIT_BEDAH
            and order.is_critical_value
            and eskalasi_kritis.boleh_eskalasi(user, kunjungan))


@login_required
@require_POST
def peringatan_kritis_tindak(request):
    try:
        order = OrderPenunjang.objects.filter(pk=int(request.POST.get('order_id', ''))).first()
    except ValueError:
        order = None
    try:
        if order is None:
            raise PermissionDenied('Order tidak ditemukan dalam antrean Anda.')
        eskalasi_kritis.tindak_lanjuti(order, request.user, timezone.now())
    except PermissionDenied as exc:
        if order is not None and _penerima_order_basi(request.user, order):
            messages.warning(
                request, 'Order ini tidak lagi ada di antrean eskalasi (mungkin sudah di-read-back, '
                         'diakui, atau ditindaklanjuti). Daftar di bawah sudah diperbarui.')
            return redirect('pasien:peringatan_kritis')
        return JsonResponse({'error': str(exc)}, status=403)
    messages.success(request, 'Tindak lanjut nilai kritis dicatat.')
    return redirect('pasien:peringatan_kritis')


@login_required
@require_GET
@never_cache
def peringatan_kritis_hitung(request):
    jumlah = eskalasi_kritis.jumlah_antrean(request.user, timezone.now(), request)
    return JsonResponse({'jumlah': jumlah})
