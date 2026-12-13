"""Halaman pengingat kontrol H-1 Poli Bedah dengan kirim massal WhatsApp (Task 7.2)."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from accounts.unit_scope import unit_memuat_kode
from akreditasi.models import UnitKerja
from pasien.services import pengingat_kontrol, throttle

KODE_UNIT_BEDAH = 'POLI-BEDAH'
PERAN_PENGINGAT = ('STAF_NAKES', 'KEPALA_UNIT')
BATAS_KIRIM = 5
JENDELA_KIRIM_DETIK = 300


def boleh_pengingat(user):
    """Predikat akses halaman pengingat; dipakai view dan sidebar. Tidak pernah melempar."""
    if user.is_superuser:
        return True
    profil = getattr(user, 'profile', None)
    return bool(profil is not None and profil.role in PERAN_PENGINGAT
                and unit_memuat_kode(user, KODE_UNIT_BEDAH))


def _izinkan(user):
    if not boleh_pengingat(user):
        raise PermissionDenied('Halaman ini khusus staf dan Kepala Unit Poli Bedah.')


def _tanggal(request):
    sumber = request.POST if request.method == 'POST' else request.GET
    try:
        tanggal = parse_date(sumber.get('tanggal', ''))
    except ValueError:
        tanggal = None
    return tanggal or (timezone.localdate() + timedelta(days=1))


def _unit_bedah():
    return get_object_or_404(UnitKerja, code__iexact=KODE_UNIT_BEDAH)


@login_required
@require_GET
@never_cache
def pengingat_kontrol_halaman(request):
    _izinkan(request.user)
    tanggal = _tanggal(request)
    daftar = pengingat_kontrol.daftar_h1(_unit_bedah(), tanggal)
    return render(request, 'pasien/pengingat_kontrol.html', {
        'tanggal': tanggal,
        'daftar': daftar,
        'jumlah_bisa_kirim': sum(1 for b in daftar if not b.tanpa_telepon),
        'jumlah_tanpa_telepon': sum(1 for b in daftar if b.tanpa_telepon),
    })


@login_required
@require_POST
@never_cache
def pengingat_kontrol_kirim(request):
    _izinkan(request.user)
    if not throttle.cek('pengingat-kontrol', str(request.user.pk),
                        limit=BATAS_KIRIM, window_detik=JENDELA_KIRIM_DETIK):
        response = HttpResponse('Terlalu banyak pengiriman. Coba lagi beberapa menit lagi.',
                                status=429, content_type='text/plain; charset=utf-8')
        response['Retry-After'] = str(JENDELA_KIRIM_DETIK)
        return response
    tanggal = _tanggal(request)
    hasil = pengingat_kontrol.kirim_massal(pengingat_kontrol.daftar_h1(_unit_bedah(), tanggal), request.user)
    pesan = (f'Pengingat kontrol {tanggal:%d/%m/%Y}: {hasil["terkirim"]} terkirim, '
             f'{hasil["dilewati"]} dilewati, {hasil["gagal"]} gagal.')
    (messages.warning if hasil['gagal'] or hasil['sisa'] else messages.success)(request, pesan)
    if hasil['tertahan']:
        messages.warning(request, f'{hasil["tertahan"]} gagal: {pengingat_kontrol.ALASAN_TERTAHAN}')
    if hasil['sisa']:
        messages.warning(request, f'{hasil["sisa"]} belum diproses karena batas waktu. '
                                  'Klik "Kirim pengingat" lagi untuk melanjutkan.')
    if hasil['simulasi']:
        messages.warning(request, 'Pesan belum benar-benar terkirim: gateway WhatsApp belum dikonfigurasi, '
                                  'pengiriman hanya disimulasikan.')
    return redirect(f'{reverse("pasien:pengingat_kontrol")}?tanggal={tanggal.isoformat()}')
