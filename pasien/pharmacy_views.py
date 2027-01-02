import json
from uuid import uuid4
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from klinis.services.penunjang_catalogue import list_choices
from klinis.services.medication_catalogue import medication_choices
from pasien.asuhan_models import AsuhanPpa
from pasien.decorators import require_patient_module
from pasien.models import ResepElektronik, PharmacyServiceGrant, PpraReviewRequest
from .services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation, get_visit
from .services.prescriptions import telaah_resep, transition_prescription
from .services.resep_tagihan import riwayat_farmasi
from .services.ppra_review import review_ppra
from .services.asuhan_ppa import (
    KEPUTUSAN_DRP_LABEL, drp_belum_ditinjau, drp_belum_teratasi, tutup_telaah_drp,
)


def body(request,allowed):
    if len(request.body)>256*1024:
        raise ValueError('Payload terlalu besar.')
    data=json.loads(request.body)
    if not isinstance(data,dict) or set(data)-set(allowed):
        raise ValueError('Atribut permintaan tidak valid.')
    return data


def catalogue_query(request):
    parent=request.GET.get('parent')
    page=int(request.GET.get('page','1'))
    if page<1 or page>10000:
        raise ValueError('Halaman tidak valid.')
    return {'parent_id':int(parent) if parent else None,'query':request.GET.get('q',''),'page':page}


@login_required
@require_GET
@never_cache
def ancillary_catalogue(request,pk):
    get_visit(pk,request.user)
    try:
        return JsonResponse(list_choices(request.user,**catalogue_query(request)))
    except (ValueError,TypeError):
        return JsonResponse({'success':False,'error':'Parameter katalog penunjang tidak valid.'},status=400)


@login_required
@require_GET
@never_cache
def medication_catalogue(request,pk):
    visit,_=get_visit(pk,request.user)
    try:
        return JsonResponse(medication_choices(request.user,visit=visit,kind=request.GET.get('kind','OBAT'),
            level=request.GET.get('level','class'),formulary=request.GET.get('formulary',''),**catalogue_query(request)))
    except (ValueError,TypeError):
        return JsonResponse({'success':False,'error':'Parameter katalog obat tidak valid.'},status=400)


@login_required
@require_POST
@never_cache
def pharmacy_transition(request,resep_pk):
    try:
        if request.content_type=='application/json':
            data=body(request,{'action','version','request_id','reason'})
        else:
            data={'action':request.POST.get('aksi'),'version':int(request.POST.get('version','-1')),
                  'request_id':request.POST.get('request_id'),'reason':request.POST.get('reason','')}
        get_object_or_404(ResepElektronik,pk=resep_pk)
        result=transition_prescription(request.user,resep_pk,data.get('action'),data.get('version'),data.get('request_id'),data.get('reason',''))
    except (ValueError,TypeError,UnicodeDecodeError) as exc:
        if request.content_type=='application/json':
            return JsonResponse({'success':False,'error':str(exc)},status=400)
        messages.error(request,str(exc)); return redirect('pasien:farmasi_antrean')
    if request.content_type=='application/json':
        return JsonResponse({'success':True,**result})
    messages.success(request,'Status resep diperbarui. '+('Billing masih memerlukan rekonsiliasi.' if result.get('financial_pending') else ''))
    return redirect('pasien:farmasi_antrean')


@login_required
@require_POST
@never_cache
def ppra_decision(request,pk):
    try:
        data=body(request,{'decision','reason','digest'}) if request.content_type=='application/json' else request.POST
        get_object_or_404(PpraReviewRequest,pk=pk)
        result=review_ppra(request.user,pk,data.get('decision'),data.get('reason',''),data.get('digest'))
        if request.content_type=='application/json':
            return JsonResponse({'success':True,**result})
        messages.success(request,'Keputusan PPRA tercatat.')
    except (ValueError,TypeError,UnicodeDecodeError) as exc:
        if request.content_type=='application/json':
            return JsonResponse({'success':False,'error':str(exc)},status=400)
        messages.error(request,str(exc))
    return redirect('pasien:farmasi_antrean')


@login_required
@require_patient_module('farmasi')
@require_POST
@never_cache
def drp_telaah(request, pk):
    if not PharmacyServiceGrant.objects.filter(user=request.user).exists():
        raise PermissionDenied('Telaah DRP hanya untuk petugas dengan hak layanan farmasi.')
    get_object_or_404(AsuhanPpa, pk=pk, profesi='FARMASI', active=True)
    keputusan = (request.POST.get('keputusan') or '').strip()
    catatan = request.POST.get('catatan') or ''
    try:
        tutup_telaah_drp(request.user, pk, keputusan, catatan)
    except WorkflowValidation as exc:
        pesan = '; '.join(msg for items in exc.errors.values() for msg in items)
        messages.error(request, pesan or 'Telaah DRP tidak valid.')
    except WorkflowConflict as exc:
        messages.error(request, str(exc))
    else:
        if keputusan == 'SESUAI':
            messages.success(request, 'Telaah DRP disimpan dan catatan ditandai teratasi.')
        else:
            messages.success(request, 'Telaah DRP disimpan dengan tanda perlu konfirmasi DPJP.')
    return redirect('pasien:farmasi_antrean')


@login_required
@require_patient_module('farmasi')
@require_POST
@never_cache
def resep_telaah(request, resep_pk):
    profile = getattr(request.user, 'profile', None)
    if (not profile or profile.role == 'ASESOR' or profile.profesi != 'APOTEKER'
            or not PharmacyServiceGrant.objects.filter(user=request.user).exists()):
        raise PermissionDenied('Telaah resep hanya untuk apoteker dengan hak layanan farmasi.')
    get_object_or_404(ResepElektronik, pk=resep_pk)
    keputusan = (request.POST.get('keputusan') or '').strip()
    catatan = request.POST.get('catatan') or ''
    try:
        telaah_resep(request.user, resep_pk, keputusan, catatan)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        if keputusan == 'SESUAI':
            messages.success(request, 'Telaah resep disimpan dengan hasil sesuai.')
        else:
            messages.success(request, 'Telaah resep disimpan dengan tanda perlu konfirmasi DPJP.')
    return redirect('pasien:farmasi_antrean')


def worklist(request):
    grants=PharmacyServiceGrant.objects.filter(user=request.user)
    qs=ResepElektronik.objects.filter(serving_unit_id__in=grants.values('unit_id')).exclude(status='DRAFT').select_related('kunjungan__pasien','dokter_peresep','apoteker').prefetch_related('items')
    status=request.GET.get('status','AKTIF');q=request.GET.get('q','')[:200]
    if q:
        qs=qs.filter(Q(no_resep__icontains=q)|Q(kunjungan__pasien__nama_lengkap__icontains=q)|Q(kunjungan__pasien__no_rm__icontains=q))
    counts={'total':qs.count(),'dikirim':qs.filter(status='DIKIRIM').count(),'dispensing':qs.filter(status='DISPENSING').count(),'selesai':qs.filter(status='SELESAI').count()}
    if status=='AKTIF':
        qs=qs.filter(status__in=['DIKIRIM','DISPENSING'])
    elif status in ('DIKIRIM','DISPENSING','SELESAI','BATAL'):
        qs=qs.filter(status=status)
    page=Paginator(qs,50).get_page(request.GET.get('page'))
    jejak=riwayat_farmasi([rx.no_resep for rx in page])
    for rx in page:
        rx.operation_key=str(uuid4())
        info=jejak.get(rx.no_resep,{})
        rx.diterima_at=info.get('diterima_at')
        rx.telaah_at=info.get('telaah_at')
        rx.telaah_label=info.get('telaah_label','')
        rx.telaah_oleh=info.get('telaah_oleh','')
        rx.telaah_catatan=info.get('telaah_catatan','')
    profile=getattr(request.user,'profile',None)
    is_apoteker=bool(profile and profile.role!='ASESOR' and profile.profesi=='APOTEKER')
    ppra=PpraReviewRequest.objects.filter(resep__serving_unit_id__in=grants.filter(can_ppra_review=True).values('unit_id'),decision='PENDING').exclude(requested_by=request.user).exclude(resep__dokter_peresep=request.user).select_related('resep').prefetch_related('resep__items')
    # Catatan DRP Poli Bedah hanya untuk pemegang unit layanan farmasi, sama seperti resep.
    drp=drp_belum_teratasi(50) if grants.exists() else []
    if drp:
        belum=drp_belum_ditinjau()
        for d in drp:
            d.masalah_belum_ditinjau=('MASALAH',d.kode) in belum
            d.penyebab_belum_ditinjau=('PENYEBAB',d.isi.get('penyebab')) in belum
            telaah=d.isi.get('telaah_farmasi') if isinstance(d.isi,dict) else None
            d.telaah_label=KEPUTUSAN_DRP_LABEL.get(telaah.get('keputusan'),'') if isinstance(telaah,dict) else ''
    return render(request,'pasien/farmasi_antrean.html',{'resep_list':page,'page_obj':page,'status_filter':status,'q':q,'counts':counts,'ppra_requests':ppra,'drp_list':drp[:50],'drp_terpotong':len(drp)>50,'is_apoteker':is_apoteker})
