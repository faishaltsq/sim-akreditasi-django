"""Antrean CPPT Poli Bedah yang menunggu verifikasi DPJP; verifikasi tetap di catatannya."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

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
