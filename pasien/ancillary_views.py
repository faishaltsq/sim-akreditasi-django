import hashlib
from pathlib import Path
from urllib.parse import urlencode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from pasien.models import IgdAssessmentWorkflow,OrderPenunjang
from .services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from .services.igd_attachments import store_attachment
from .services.penunjang_results import service_orders,record_result,terima_order,is_bedah_episode


@login_required
@never_cache
def worklist(request,kind=None):
    kind=kind or request.GET.get('jenis','LAB')
    status=request.GET.get('status','')
    if kind not in ('LAB','RADIOLOGI','EKG','LAINNYA') or status not in ('','DRAFT','DIPROSES','SELESAI','BATAL'):
        return HttpResponseBadRequest('Jenis/status penunjang tidak valid.')
    base=service_orders(request.user,read_only=True).filter(jenis=kind).select_related('kunjungan__pasien','kunjungan__unit_kerja').order_by('-created_at','-pk')
    qs=base.filter(status=status) if status else base
    page=Paginator(qs,50).get_page(request.GET.get('page'))
    critical=list(base.filter(is_critical_value=True).exclude(status='SELESAI')[:50])
    records=[*page,*critical]
    try:
        editable=set(service_orders(request.user).filter(pk__in=[order.pk for order in records]).values_list('pk',flat=True))
    except PermissionDenied:
        editable=set()
    alur={w.kunjungan_id:w for w in IgdAssessmentWorkflow.objects.filter(
        kunjungan_id__in=[order.kunjungan_id for order in records])}
    for order in records:
        order.can_record_result=order.pk in editable
        order.jejak_terima=is_bedah_episode(order.kunjungan,alur.get(order.kunjungan_id))
    return render(request,'pasien/laboratorium_dashboard.html',{'orders':page,'page_obj':page,'kind':kind,
        'critical_orders':critical,
        'total_draft':base.filter(status='DRAFT').count(),
        'total_diproses':base.filter(status='DIPROSES').count(),
        'total_selesai':base.filter(status='SELESAI').count(),
        'total_batal':base.filter(status='BATAL').count(),
        'status_filter':status})


def _error_texts(errors,nama=None):
    """Ratakan galat WorkflowValidation (field -> daftar {'message'}) jadi teks."""
    errors=errors or {}
    isi=errors.get(nama) if nama else None
    if not isi:
        isi=[galat for daftar in errors.values() for galat in daftar]
    return [str(galat.get('message') if isinstance(galat,dict) else galat) for galat in isi]


@login_required
@require_POST
@never_cache
def update_result(request,pk,kind=None):
    order=get_object_or_404(service_orders(request.user),pk=pk)
    if kind and order.jenis!=kind:
        return HttpResponseBadRequest('Jenis order tidak sesuai endpoint.')
    data={key:request.POST.get(key,'') for key in ('status','hasil_pemeriksaan','interpretasi','lvef','critical_value_catatan')}
    data['is_critical_value']=request.POST.get('is_critical_value')=='1'
    data['readback_confirmed']=request.POST.get('readback_confirmed')=='1'
    for key in ('critical_found_at','critical_reported_at','critical_reported_to','critical_reporter','critical_instruction','critical_readback_at','critical_readback_by'):
        nilai=request.POST.get(key,'').strip()
        if nilai:
            data[key]=nilai
    parameter_list=[]
    for kode,satuan in (('KALIUM','mmol/L'),('INR',''),('HB','g/dL'),('LEUKOSIT','/µL'),('TROMBOSIT','/µL')):
        nilai=request.POST.get(f'param_{kode.lower()}','').strip()
        if nilai:
            parameter_list.append({'parameter':kode,'nilai':nilai,'satuan':satuan})
    if parameter_list:
        data['parameter_list']=parameter_list
    try:
        record_result(order.pk,request.user,data,expected_state=request.POST.get('expected_state') or None,
            correction_reason=request.POST.get('correction_reason',''))
    except WorkflowConflict as exc:
        messages.error(request,str(exc))
    except WorkflowValidation as exc:
        messages.error(request,' '.join(_error_texts(getattr(exc,'errors',None))))
    except (ValueError,TypeError) as exc:
        messages.error(request,str(exc))
    else:
        messages.success(request,f'Hasil order #{order.pk} tercatat.')
    return redirect(reverse('pasien:ancillary_worklist')+'?'+urlencode({'jenis':order.jenis}))




@login_required
@require_POST
@never_cache
def receive_order(request,pk):
    order=get_object_or_404(service_orders(request.user),pk=pk)
    try:
        terima_order(order.pk,request.user)
    except WorkflowConflict as exc:
        messages.error(request,str(exc))
    else:
        messages.success(request,f'Order #{order.pk} dicatat diterima unit.')
    return redirect(reverse('pasien:ancillary_worklist')+'?'+urlencode({'jenis':order.jenis}))


@login_required
@require_POST
@never_cache
def upload_lampiran(request,pk):
    order=get_object_or_404(service_orders(request.user),pk=pk)
    berkas=request.FILES.get('file')
    if berkas is None:
        messages.error(request,'Berkas bukti hasil belum dipilih.')
    else:
        isi=berkas.read()
        berkas.seek(0)
        metadata={'jenis':'PENUNJANG','filename':Path(berkas.name).name,'size':berkas.size,
                  'sha256':hashlib.sha256(isi).hexdigest()}
        try:
            store_attachment(order.kunjungan,None,request.user,metadata,berkas,order=order)
        except WorkflowValidation as exc:
            messages.error(request,' '.join(_error_texts(getattr(exc,'errors',None),'file')))
        else:
            messages.success(request,f'Bukti hasil order #{order.pk} diunggah.')
    return redirect(reverse('pasien:ancillary_worklist')+'?'+urlencode({'jenis':order.jenis}))
