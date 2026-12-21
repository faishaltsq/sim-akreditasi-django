"""Shared result boundary for requesting clinicians and assigned performing services."""
import json
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from akreditasi.models import AuditLog, UnitKerja
from pasien.models import (
    IgdAssessmentWorkflow, KunjunganPasien, OrderPenunjang, PenugasanDpjpEpisode,
)
from pasien.forms_igd_operations import InvestigationResultForm
from .igd_assessment_workflow import authorize_visit, WorkflowConflict, WorkflowValidation
from .nilai_kritis import PROFIL_BEDAH, periksa_parameter

DOCTORS={'DOKTER_UMUM','DOKTER_SPESIALIS'}
PERFORMERS=DOCTORS|{'ANALIS_LAB','RADIOGRAFER'}
User=get_user_model()

#: Unit yang menjalankan Langkah 7 kardiologi (ADR-1, F4).
KODE_UNIT_KARDIOLOGI = 'POLI-JANTUNG'
KODE_UNIT_BEDAH = 'POLI-BEDAH'

def is_cardiologi_episode(visit, workflow=None):
    """True bila order ini milik alur Poli Jantung (F4), bukan IGD."""
    if workflow is not None and getattr(workflow, 'service_line', None) == 'RAJAL_JANTUNG':
        return True
    unit = getattr(visit, 'unit_kerja', None)
    return bool(unit and unit.code == KODE_UNIT_KARDIOLOGI)


def is_bedah_episode(visit, workflow=None):
    """True bila order ini milik alur Poli Spesialis Bedah."""
    if workflow is not None and getattr(workflow, 'service_line', None) == 'RAJAL_BEDAH':
        return True
    unit = getattr(visit, 'unit_kerja', None)
    return bool(unit and unit.code == KODE_UNIT_BEDAH)


def verifikator_readback(visit, actor):
    """Verifikator read-back nilai kritis, ditentukan server (temuan audit #1).

    Identitas dan waktu read-back tidak pernah dibaca dari POST: satu permintaan
    tidak boleh menamai orang lain atau memundurkan jam. Satu-satunya sumber
    identitas adalah DPJP yang penugasannya aktif hari ini pada episode dan unit
    kunjungan (``PenugasanDpjpEpisode``). Aktor yang merekam hasil — analis,
    radiografer, atau DPJP itu sendiri — hanya dapat mengatribusikan read-back
    kepada DPJP episode tersebut. Tanpa penugasan aktif, read-back gagal tertutup.
    """
    hari = timezone.localdate()
    penugasan = (
        PenugasanDpjpEpisode.objects
        .filter(visit=visit, is_active=True, valid_from__lte=hari,
                valid_until__gte=hari, unit_id=visit.unit_kerja_id,
                doctor__is_active=True)
        .select_related('doctor').order_by('pk').first()
    )
    if penugasan is None:
        raise WorkflowValidation({'critical_readback_by': [
            'Read-back memerlukan DPJP aktif pada episode ini. '
            'Tetapkan DPJP kunjungan terlebih dahulu, lalu ulangi.'
        ]})
    return actor if penugasan.doctor_id == getattr(actor, 'pk', None) else penugasan.doctor


def service_units(actor):
    profile=getattr(actor,'profile',None)
    if not actor.is_authenticated or not actor.is_active or not profile or profile.role=='ASESOR' or profile.profesi not in PERFORMERS or not profile.unit_kerja_id:
        raise PermissionDenied('Hasil memerlukan petugas klinis dengan penugasan unit layanan.')
    units={profile.unit_kerja_id};pending=set(units)
    while pending:
        pending=set(UnitKerja.objects.filter(parent_id__in=pending).values_list('pk',flat=True))-units
        units.update(pending)
    return units


def service_orders(actor,*,read_only=False):
    # Rujukan luar dan hasil eksternal (Task 5.4) bukan pekerjaan lab/unit RS.
    # Task 7.3: order pra-kontrol baru masuk daftar kerja unit mulai hari rencana.
    return _orders_layanan(actor,read_only=read_only).exclude(hasil_eksternal=True).exclude(
        non_katalog=True,tujuan_eksternal__gt='').filter(
        Q(tanggal_rencana__isnull=True)|Q(tanggal_rencana__lte=timezone.localdate()))


def _orders_layanan(actor,*,read_only=False):
    profile=getattr(actor,'profile',None)
    if (read_only and actor.is_authenticated and actor.is_active and profile and
        (actor.is_superuser or profile.role in ('SUPER_ADMIN','ADMIN_RS','DIREKTUR'))):
        return OrderPenunjang.objects.all()
    units=service_units(actor)
    scope=Q(destination_id__in=units)
    # Existing unassigned LAB records retain their canonical laboratory worklist.
    if UnitKerja.objects.filter(pk__in=units,code='LAB-BDRS').exists():
        scope|=Q(destination__isnull=True,jenis='LAB')
    return OrderPenunjang.objects.filter(scope)


@transaction.atomic
def record_result(order_id,actor,data,*,requesting=False,manage_workflow=True,expected_state=None,correction_reason=''):
    reference=OrderPenunjang.objects.get(pk=order_id)
    visit=KunjunganPasien.objects.select_for_update().get(pk=reference.kunjungan_id)
    workflow=IgdAssessmentWorkflow.objects.select_for_update().filter(kunjungan=visit).first()
    order=OrderPenunjang.objects.select_for_update().get(pk=order_id)
    profile=getattr(actor,'profile',None)
    if order.hasil_eksternal or (order.non_katalog and order.tujuan_eksternal):
        raise WorkflowConflict('Hasil rujukan luar dicatat lewat Hasil eksternal.')
    if requesting:
        authorize_visit(visit,actor,write=False,workflow=workflow)
        if not profile or profile.profesi not in DOCTORS or profile.role=='ASESOR':
            raise PermissionDenied('Pencatatan hasil dari IGD memerlukan dokter.')
    elif not service_orders(actor).filter(pk=order.pk).exists():
        raise PermissionDenied('Order bukan penugasan layanan Anda.')
    if order.status=='DRAFT':
        # Task 5.5: DRAFT hanya keluar lewat catat_consent, bukan lewat pencatatan hasil.
        item=order.catalogue_item
        raise WorkflowConflict('Consent penunjang belum dicatat.' if item and item.butuh_consent
                               else 'Order masih berstatus draft dan belum dapat menerima hasil.')
    # Salinan: dict pemanggil tidak diubah dan kunci bantu (readback_confirmed,
    # parameter_list) tidak boleh sampai ke OperationForm.
    payload=dict(data)
    # Temuan audit #1: identitas dan jam read-back dari klien dibuang. Server
    # yang mengisi keduanya supaya satu POST tidak dapat menamai orang lain
    # maupun memundurkan waktu.
    payload.pop('critical_readback_at',None)
    payload.pop('critical_readback_by',None)
    bedah=is_bedah_episode(visit,workflow)
    parameter_list=None
    if 'parameter_list' in payload:
        try:
            parameter_list,kritis=periksa_parameter(payload.pop('parameter_list'),PROFIL_BEDAH if bedah else None)
        except ValueError as exc:
            raise WorkflowValidation({'parameter_list':[str(exc)]})
        if kritis:
            payload['is_critical_value']=True
            if not (payload.get('critical_value_catatan') or '').strip():
                payload['critical_value_catatan']='; '.join(kritis)[:200]
    if payload.pop('readback_confirmed',False):
        # Checkbox read-back: jejak waktu dan verifikator diisi sistem dari
        # DPJP episode, bukan dari nama yang dikirim formulir.
        payload['critical_readback_by']=verifikator_readback(visit,actor).pk
        payload['critical_readback_at']=timezone.now()
    # F4.3 hanya untuk episode kardiologi; jalur IGD tidak berubah.
    form=InvestigationResultForm(data={'order_id':order_id,**payload},
        require_interpretation=is_cardiologi_episode(visit,workflow) or bedah,
        require_log_bedah=bedah)
    if not form.is_valid():
        raise WorkflowValidation(form.errors.get_json_data())
    values=form.cleaned_data;values.pop('order_id')
    if expected_state is not None and order.status!=expected_state:
        raise WorkflowConflict('Status hasil berubah; muat ulang worklist.')
    # F4.4: form membawa id verifikator; simpan objeknya supaya FK PROTECT
    # menahan penghapusan akun yang membuktikan read-back.
    verifier_id=values.pop('critical_readback_by',None)
    verifier=None
    if verifier_id:
        verifier=User.objects.filter(pk=verifier_id,is_active=True).first()
        if verifier is None:
            raise WorkflowValidation({'critical_readback_by':['Verifikator read-back tidak dikenal.']})
    values['critical_readback_by']=verifier
    if not order.can_transition_to(values['status']):
        raise WorkflowConflict(
            f"Status order tidak boleh berpindah dari {order.get_status_display()} "
            f"ke {dict(OrderPenunjang.STATUS_CHOICES)[values['status']]}.")
    fields=('status','hasil_pemeriksaan','interpretasi','lvef','is_critical_value','critical_value_catatan',
            'critical_found_at','critical_reported_at','critical_reported_to','critical_reporter',
            'critical_instruction','critical_readback_at','critical_readback_by')
    if parameter_list is not None:
        # Tanpa kiriman baru, nilai terstruktur lama tidak boleh terhapus.
        fields=fields+('parameter_list',)
        values['parameter_list']=parameter_list
    before={field:getattr(order,field) for field in fields}
    if values==before:
        return {'order_id':order.pk,'late_result':bool(workflow and workflow.status=='FINAL')}
    if order.status=='SELESAI':
        if values['status']!='SELESAI' or not isinstance(correction_reason,str) or not 8<=len(correction_reason.strip())<=2000:
            raise WorkflowValidation({'correction_reason':['Koreksi hasil selesai memerlukan alasan minimal 8 karakter dan tidak boleh menurunkan status.']})
    for field,value in values.items():
        setattr(order,field,value)
    order.result_recorded_by=actor;order.result_recorded_at=timezone.now();order.save()
    from .alokasi_tagihan import catat_pelaksana
    catat_pelaksana(order, actor)
    if order.tanggal_rencana and order.status=='SELESAI' and not order.billing_item_id:
        # Task 7.3: order pra-kontrol ditagih sekali saat hasil dicatat; koreksi tidak menghitung ulang tagihan terbit.
        from .penunjang_billing import charge_order
        charge_order(order, user=actor)
    if manage_workflow and workflow:
        workflow.version+=1
        if workflow.status!='FINAL':
            workflow.signatures={}
        workflow.updated_by=actor;workflow.save(update_fields=['version','signatures','updated_by','updated_at'])
    # AuditLog menyimpan JSON: FK ditulis sebagai id, bukan objek model.
    def _audit(value):
        return getattr(value, 'pk', value)
    AuditLog.objects.create(user=actor,aksi='UPDATE',model_name='OrderPenunjang',object_repr=f'Order #{order.pk}',
        detail=json.dumps({'before':{k:_audit(v) for k,v in before.items()},
                           'after':{k:_audit(v) for k,v in values.items()},
                           'correction_reason':correction_reason,'recorded_at':order.result_recorded_at},cls=DjangoJSONEncoder))
    return {'order_id':order.pk,'late_result':bool(workflow and workflow.status=='FINAL')}
