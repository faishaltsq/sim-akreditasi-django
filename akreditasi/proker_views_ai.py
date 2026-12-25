"""Rute saran AI isian naratif Program Kerja. Tidak menyimpan apa pun."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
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
