"""Rute bantuan AI Program Kerja. Tidak menyimpan apa pun."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_POST

from akreditasi import proker_views as inti
from akreditasi.proker_services import ai
from akreditasi.security_utils import rate_limit


PESAN_HAK = 'Anda tidak lagi bisa menyunting program ini. Salin tulisan Anda.'


@login_required
@require_POST
@rate_limit(max_calls=10, window=60, scope='proker_ai')
def ai_saran(request, pk):
    try:
        program = inti._program_atau_403(request, pk, tulis=True)
    except PermissionDenied:  # JSON, agar tidak terbaca sebagai sesi berakhir
        return JsonResponse(
            {'success': False, 'teks': '', 'hash': '', 'error': PESAN_HAK}, status=403)
    post = inti._tanpa_nul(request.POST)
    jenis, bidang = post.get('jenis', ''), post.get('bidang', '')
    if jenis not in ai.JENIS_SARAN or (ai.BIDANG[jenis] and bidang not in ai.BIDANG[jenis]):
        return JsonResponse(
            {'success': False, 'teks': '', 'hash': '', 'error': 'Jenis saran tidak dikenal.'},
            status=400)
    konteks = ai.konteks_saran(
        program, jenis, bidang, objek=post.get('objek', ''), metode=post.get('metode', ''))
    konteks['teks'] = post.get('teks', '')
    if not post.get('objek'):
        pesan = ai.isian_tambah(jenis, konteks, post)
        if pesan:
            return JsonResponse({'success': False, 'teks': '', 'hash': '', 'error': pesan})
    return JsonResponse(ai.saran_ai(request.user, jenis, konteks))


def _tanpa_usulan(pesan, status=200):
    return JsonResponse(
        {'success': False, 'usulan': [], 'terpotong': False, 'error': pesan}, status=status)


@login_required
@require_POST
@rate_limit(max_calls=10, window=60, scope='proker_ai')
def ai_masalah_dokumen(request, pk):
    try:
        program = inti._program_atau_403(request, pk, tulis=True)
    except PermissionDenied:
        return _tanpa_usulan(PESAN_HAK, status=403)
    if not ai.ai_proker_aktif():
        raise Http404(ai.PESAN_MATI)
    if not request.POST.get('setuju'):
        return _tanpa_usulan('Centang dulu pernyataan bahwa dokumen tidak memuat identitas pasien.')
    try:
        usulan = ai.ekstrak_masalah_dokumen(request.user, program, request.FILES.get('berkas'))
    except ai.AIGagal as galat:
        return _tanpa_usulan(str(galat))
    return JsonResponse(
        {'success': True, 'usulan': usulan, 'terpotong': usulan.terpotong, 'error': ''})
