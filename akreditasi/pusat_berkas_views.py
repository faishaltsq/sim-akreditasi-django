"""Halaman Pusat Berkas: daftar per kelompok, unggah banyak berkas, sunting dan
konfirmasi metadata, unduh atau cetak, dan tautan ke EP."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import catalogue
from . import pusat_berkas as pb
from . import pusat_berkas_regulasi as pbr
from .dokumen_parser import PANJANG_MAKS_NOMOR
from .models import (
    AuditLog, EvidenceFile, EvidenceReq, StandardItem, TautanRegulasiEksternal,
)
from .views import _can_modify_ep


def _wajib_lihat(user):
    if not pb.bisa_lihat(user):
        raise PermissionDenied('Pusat Berkas hanya untuk staf berprofil.')


def _wajib_kelola(user):
    if not pb.bisa_kelola(user):
        raise PermissionDenied('Anda tidak berhak mengelola Pusat Berkas.')


def _berkas_pusat(pk):
    return get_object_or_404(EvidenceFile, pk=pk, requirement__isnull=True, kelompok__in=pb.KELOMPOK)


def _url_tab(tab):
    return f"{reverse('akreditasi:pusat_berkas')}?tab={tab}"


def _url_daftar(f):
    return _url_tab(pb.tab_untuk_berkas(f.kelompok, f.sumber_regulasi))


@login_required
def pusat_berkas(request):
    _wajib_lihat(request.user)
    tab = pb.tab_dari_permintaan(request.GET)
    _kode, nama_kelompok, kelompok, sumber = next(t for t in pb.TAB if t[0] == tab)
    q = (request.GET.get('q') or '').strip()
    qs = (EvidenceFile.objects.filter(kelompok=kelompok, requirement__isnull=True)
          .prefetch_related('tautan_ep__requirement__standard_item')
          .order_by('-uploaded_at', '-pk'))
    if kelompok == 'REGULASI':
        # Berkas lama dan draf seed belum dikelompokkan: tampil di tab internal.
        qs = qs.filter(Q(sumber_regulasi='EKSTERNAL') if sumber == 'EKSTERNAL'
                       else Q(sumber_regulasi__in=('INTERNAL', '')))
    if q:
        qs = qs.filter(Q(file_name__icontains=q) | Q(nomor_dokumen__icontains=q))
    daftar = []
    for f in qs:
        daftar.append({
            'f': f,
            'nama': pb.nama_tampil(f.file_name),
            'pdf': pb.adalah_pdf(f.file_name),
            'tautan': [t for t in f.tautan_ep.all() if t.requirement_id],
            'ada_isi': bool(f.file_url or f.file),
        })
    tautan_eksternal = []
    if tab == 'REGULASI_EKSTERNAL':
        tautan_eksternal = list(
            TautanRegulasiEksternal.objects.select_related('pengganti'))
    return render(request, 'akreditasi/pusat_berkas.html', {
        'tab': tab,
        'tautan_eksternal': tautan_eksternal,
        'tab_pilihan': pb.TAB,
        'nama_kelompok': nama_kelompok,
        'daftar': daftar,
        'q': q,
        'boleh_kelola': pb.bisa_kelola(request.user),
    })


@login_required
@require_POST
def pusat_berkas_unggah(request):
    _wajib_kelola(request.user)
    kode = request.POST.get('tab')
    if kode in pb.TAB_KODE:
        _kode, _label, kelompok, sumber = pb.TAB_KODE[kode]
    else:
        # POST lama: kelompok saja (REGULASI tanpa sumber).
        kelompok, sumber = request.POST.get('kelompok'), ''
        if kelompok not in pb.KELOMPOK:
            messages.error(request, 'Kelompok dokumen tidak valid. Pilih Regulasi, Pedoman, atau SOP.')
            return redirect('akreditasi:pusat_berkas')
        kode = pb.tab_untuk_berkas(kelompok, sumber)
    url_balik = _url_tab(kode)
    daftar = request.FILES.getlist('berkas')
    if not daftar:
        messages.error(request, 'Pilih sedikitnya satu berkas untuk diunggah.')
        return redirect(url_balik)
    berhasil = 0
    for file_obj in daftar:
        try:
            pb.unggah_berkas(file_obj, kelompok, request.user, sumber)
            berhasil += 1
        except pb.BerkasDitolak as exc:
            messages.error(request, f"{pb.nama_dari_berkas(file_obj.name)}: {exc}")
    if berhasil:
        messages.success(
            request,
            f"{berhasil} berkas tersimpan. Nomor dan masa berlaku hanya usulan "
            "dan perlu dikonfirmasi.")
    return redirect(url_balik)


class MetadataForm(forms.Form):
    file_name = forms.CharField(label='Nama dokumen', max_length=pb.PANJANG_NAMA, required=False)
    nomor_dokumen = forms.CharField(label='Nomor dokumen', max_length=PANJANG_MAKS_NOMOR, required=False)
    berlaku_sampai = forms.DateField(
        label='Berlaku sampai', required=False,
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        input_formats=['%Y-%m-%d'])


@login_required
def pusat_berkas_sunting(request, pk):
    _wajib_lihat(request.user)
    _wajib_kelola(request.user)
    f = _berkas_pusat(pk)
    if request.method == 'POST':
        form = MetadataForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            nomor = cd['nomor_dokumen'].strip()
            berubah = nomor != f.nomor_dokumen or cd['berlaku_sampai'] != f.berlaku_sampai
            nama = cd['file_name'].strip()
            with transaction.atomic():
                if nama:
                    f.file_name = nama
                f.nomor_dokumen = nomor
                f.berlaku_sampai = cd['berlaku_sampai']
                if berubah:
                    f.sumber_pembacaan = 'manual'
                if request.POST.get('aksi') == 'konfirmasi':
                    f.status_metadata = 'DIKONFIRMASI'
                f.save()
                f.tautan_ep.update(
                    nomor_dokumen=f.nomor_dokumen, berlaku_sampai=f.berlaku_sampai,
                    sumber_pembacaan=f.sumber_pembacaan, status_metadata=f.status_metadata)
                AuditLog.objects.create(
                    user=request.user, aksi='UPDATE', model_name='EvidenceFile',
                    object_repr=f"Pusat Berkas {f.kelompok} - {f.file_name}"[:250],
                    detail=('Metadata dokumen dikonfirmasi'
                            if f.status_metadata == 'DIKONFIRMASI'
                            else 'Metadata dokumen disunting (belum dikonfirmasi)'))
            messages.success(
                request,
                'Metadata dikonfirmasi.' if f.status_metadata == 'DIKONFIRMASI'
                else 'Perubahan disimpan. Metadata masih perlu dikonfirmasi.')
            return redirect(_url_daftar(f))
    else:
        form = MetadataForm(initial={
            'file_name': f.file_name, 'nomor_dokumen': f.nomor_dokumen,
            'berlaku_sampai': f.berlaku_sampai})
    return render(request, 'akreditasi/pusat_berkas_sunting.html', {
        'f': f, 'form': form, 'nama': pb.nama_tampil(f.file_name),
        'nama_kelompok': f.get_kelompok_display(),
        'url_daftar': _url_daftar(f),
    })


@login_required
@never_cache
def pusat_berkas_unduh(request, pk):
    """Unduh atau cetak. Satu-satunya jalan ke berkas Pusat Berkas dari aplikasi."""
    _wajib_lihat(request.user)
    f = _berkas_pusat(pk)
    if f.file_url:
        return HttpResponseRedirect(f.file_url)
    if not f.file:
        raise Http404('Berkas tidak tersedia.')
    try:
        stream = f.file.open('rb')
    except Exception:
        try:
            return HttpResponseRedirect(f.file.url)
        except Exception:
            raise Http404('Berkas tidak tersedia.')
    inline = request.GET.get('inline') == '1' and pb.adalah_pdf(f.file_name)
    resp = FileResponse(
        stream, as_attachment=not inline, filename=f.file_name,
        content_type='application/pdf' if inline else 'application/octet-stream')
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


@login_required
def pusat_berkas_tautan(request, pk):
    _wajib_lihat(request.user)
    _wajib_kelola(request.user)
    f = _berkas_pusat(pk)
    usulan = None
    if request.method == 'POST' and request.POST.get('aksi') == 'usulkan':
        usulan = []
        for u in pb.usulkan_ep(
                f, request.user,
                boleh=lambda ep: _can_modify_ep(request.user, ep)):
            u['reqs'] = list(u['ep'].evidence_reqs.all())
            usulan.append(u)
        AuditLog.objects.create(
            user=request.user, aksi='UPDATE', model_name='EvidenceFile',
            object_repr=f"Pusat Berkas {f.kelompok} - {f.file_name}"[:250],
            detail=f"Meminta usulan EP ({usulan[0]['sumber'] if usulan else 'tanpa hasil'}); tautan belum dibuat")
    elif request.method == 'POST':
        try:
            req_id = int(request.POST.get('req_id', ''))
        except (TypeError, ValueError):
            raise Http404('Kebutuhan bukti tidak valid.')
        req = get_object_or_404(EvidenceReq.objects.select_related('standard_item__category'), pk=req_id)
        if not _can_modify_ep(request.user, req.standard_item):
            raise PermissionDenied('EP di luar cakupan unit Anda.')
        _salinan, baru = pb.tautkan_ke_requirement(f, req, request.user)
        if baru:
            messages.success(request, f"Ditautkan ke {req.standard_item.code}.")
        else:
            messages.info(request, f"Sudah tertaut ke {req.standard_item.code}.")
        return redirect(_url_daftar(f))

    q = (request.GET.get('q') or '').strip()
    hasil = []
    if len(q) >= 2:
        framework = catalogue.select_catalogue_for_read(request.user)
        items = (StandardItem.objects
                 .filter(category__framework=framework)
                 .filter(Q(code__icontains=q) | Q(sub_standard__icontains=q))
                 .select_related('category').prefetch_related('evidence_reqs')
                 .order_by('code')[:20])
        for it in items:
            if _can_modify_ep(request.user, it):
                hasil.append({'ep': it, 'reqs': list(it.evidence_reqs.all())})
    return render(request, 'akreditasi/pusat_berkas_tautan.html', {
        'f': f, 'nama': pb.nama_tampil(f.file_name), 'q': q, 'hasil': hasil,
        'usulan': usulan,
        'url_daftar': _url_daftar(f),
    })


UNIT_KELENGKAPAN = 'POLI-BEDAH'


@login_required
def pusat_berkas_kelengkapan(request):
    _wajib_lihat(request.user)
    boleh_kelola = pb.bisa_kelola(request.user)
    pilihan = []
    if boleh_kelola:
        pilihan = list(EvidenceFile.objects
                       .filter(requirement__isnull=True, kelompok__in=pb.KELOMPOK)
                       .order_by('file_name', 'pk'))
    return render(request, 'akreditasi/pusat_berkas_kelengkapan.html', {
        'tab': 'KELENGKAPAN',
        'tab_pilihan': pb.TAB,
        'kategori': pbr.status_kelengkapan(UNIT_KELENGKAPAN),
        'boleh_kelola': boleh_kelola,
        'pilihan_berkas': pilihan,
    })


@login_required
@require_POST
def pusat_berkas_kelengkapan_tautkan(request):
    _wajib_lihat(request.user)
    _wajib_kelola(request.user)
    kategori = request.POST.get('kategori', '')
    if kategori not in pbr.KODE_KELENGKAPAN:
        raise Http404('Kategori tidak dikenal.')
    try:
        berkas_id = int(request.POST.get('berkas_id', ''))
    except (TypeError, ValueError):
        raise Http404('Berkas tidak valid.')
    f = _berkas_pusat(berkas_id)
    if request.POST.get('aksi') == 'lepas':
        if pbr.lepas_kelengkapan(UNIT_KELENGKAPAN, kategori, f) > 0:
            messages.success(request, 'Tautan dilepas.')
        else:
            messages.info(request, 'Tidak ada tautan untuk dilepas.')
    else:
        _t, baru = pbr.tautkan_kelengkapan(UNIT_KELENGKAPAN, kategori, f, request.user)
        if baru:
            messages.success(request, 'Berkas ditautkan.')
        else:
            messages.info(request, 'Berkas sudah tertaut.')
    return redirect('akreditasi:pusat_berkas_kelengkapan')
