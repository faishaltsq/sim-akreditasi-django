"""Antrean CPPT Poli Bedah yang menunggu verifikasi DPJP (satuan dan sekaligus)."""
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .decorators import require_patient_module
from .services import antrean_verifikasi_cppt as antrean


@login_required
@require_patient_module('rajal')
@require_GET
@never_cache
def poli_verifikasi_cppt(request):
    if not antrean.berlaku_untuk(request.user):
        raise PermissionDenied('Antrean verifikasi CPPT hanya untuk dokter DPJP.')
    return render(request, 'pasien/poli_verifikasi_cppt.html', {
        'daftar': antrean.baris_antrean(request.user),
    })


@login_required
@require_patient_module('rajal')
@require_POST
@never_cache
def poli_verifikasi_cppt_batch(request):
    """Verifikasi beberapa CPPT terpilih dari antrean DPJP."""
    if not antrean.berlaku_untuk(request.user):
        raise PermissionDenied('Antrean verifikasi CPPT hanya untuk dokter DPJP.')
    mentah = request.POST.getlist('note')
    if not mentah:
        messages.warning(request, 'Pilih minimal satu catatan untuk diverifikasi.')
        return redirect('pasien:poli_verifikasi_cppt')
    items, tidak_valid = [], 0
    for token in mentah:
        bagian = (token or '').split(':', 1)
        if len(bagian) == 2 and bagian[0].isdigit() and bagian[1].isdigit():
            items.append((int(bagian[0]), int(bagian[1]), uuid4()))
        else:
            tidak_valid += 1
    hasil = antrean.verifikasi_banyak(request.user, items) if items else {'ok': [], 'gagal': []}
    jumlah_gagal = len(hasil['gagal']) + tidak_valid
    if hasil['ok']:
        messages.success(request, f'{len(hasil["ok"])} catatan CPPT berhasil diverifikasi.')
    if jumlah_gagal:
        messages.warning(
            request,
            f'{jumlah_gagal} catatan tidak dapat diverifikasi (basi, tidak sah, atau di luar antrean Anda).',
        )
    return redirect('pasien:poli_verifikasi_cppt')
