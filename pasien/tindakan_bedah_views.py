"""Tindakan Poliklinik Bedah dari Langkah 9 (formulir HTML, tanpa JS khusus)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from pasien.ibs_views import _kembali, _kunjungan_bedah, _pesan_galat
from pasien.services import tindakan_poli
from pasien.services.igd_assessment_workflow import WorkflowConflict
from pasien.tindakan_models import TindakanBedahPoli


def _data_dari_post(post):
    bmhp = []
    for kunci, nilai in post.items():
        if kunci.startswith('bmhp_') and nilai.strip():
            bmhp.append({'produk_id': kunci[len('bmhp_'):], 'jumlah': nilai})
    return {
        'permintaan_id': post.get('permintaan_id', ''),
        'master_kode': post.get('master_kode', ''),
        'kode_icd9': post.get('kode_icd9', ''),
        'pelaksana': post.get('pelaksana', ''),
        'supervisor_nama': post.get('supervisor_nama', ''),
        'sisi': post.get('sisi', ''),
        'regio': post.get('regio', ''),
        'jumlah_lesi': post.get('jumlah_lesi', '1'),
        'catatan': post.get('catatan', ''),
        'timeout': {nama: post.get(f'timeout_{nama}') == 'on' for nama in ('pasien', 'tindakan', 'sisi', 'alat')},
        'informed_consent': post.get('informed_consent') == 'on',
        'bmhp': bmhp,
        'siki': post.get('siki', ''),
        'kirim_pa': post.get('kirim_pa') == 'on',
        'pa_item': post.get('pa_item', ''),
    }


def _tindakan_kunjungan(visit, tid):
    return get_object_or_404(TindakanBedahPoli, pk=tid, kunjungan=visit)


@login_required
@require_POST
@never_cache
def tindakan_simpan(request, pk):
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    try:
        tindakan = tindakan_poli.catat_tindakan(visit, request.user, _data_dari_post(request.POST))
    except ValidationError as exc:
        _pesan_galat(request, exc)
        return _kembali(request, pk)
    messages.success(request, f'Tindakan {tindakan.master.nama} tersimpan ({tindakan_poli.status_tagihan(tindakan).lower()}).')
    # Hanya peringatan: keputusan klinis tetap pada dokter.
    if tindakan.informed_consent and tindakan.master_id in tindakan_poli.master_ditolak(visit):
        messages.warning(request, tindakan_poli.PERINGATAN_PENOLAKAN)
    return _kembali(request, pk)


@login_required
@require_POST
@never_cache
def tindakan_pa(request, pk, tid):
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    tindakan = _tindakan_kunjungan(visit, tid)
    try:
        tindakan_poli.kirim_jaringan_pa(tindakan, request.user, request.POST.get('pa_item') or None)
    except ValidationError as exc:
        _pesan_galat(request, exc)
        return _kembali(request, pk)
    messages.success(request, 'Pesanan patologi anatomi dibuat.')
    return _kembali(request, pk)


@login_required
@require_POST
@never_cache
def tindakan_batal(request, pk, tid):
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    tindakan = _tindakan_kunjungan(visit, tid)
    try:
        tindakan_poli.batalkan_tagihan(request.user, tindakan.pk, request.POST.get('request_id', ''),
                                       request.POST.get('alasan', ''))
    except ValidationError as exc:
        _pesan_galat(request, exc)
        return _kembali(request, pk)
    except WorkflowConflict as exc:
        messages.error(request, str(exc))
        return _kembali(request, pk)
    messages.success(request, 'Tagihan tindakan dibatalkan; baris tagihan dipertahankan sebagai jejak audit.')
    return _kembali(request, pk)
