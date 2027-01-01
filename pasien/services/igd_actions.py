"""Aksi episode IGD: transaksi, scope, versi dan replay persisten satu pintu."""
import hashlib
import json
from uuid import UUID
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.forms_igd_operations import InvestigationForm, CpptForm, ActionPlanForm, ActionIdForm, ActionExecutionForm
from pasien.models import IgdAssessmentWorkflow, IgdWorkflowAction, OrderPenunjang, TindakanAsesmen, BillingItem, CPPT
from .igd_assessment_workflow import (
    RAJAL_JANTUNG_SCHEMA_KEY, RAJAL_JANTUNG_SERVICE_LINE, get_visit, authorize_visit,
    resolve_service_line, WorkflowConflict, WorkflowValidation,
)
from .poli_rbac import KASIR, can_write, resolve_role
from pasien import poli_registry

DOCTORS = {'DOKTER_UMUM', 'DOKTER_SPESIALIS'}
NURSES = {'PERAWAT', 'BIDAN'}
#: Profesi yang boleh melaksanakan tindakan berpelaksana "Nakes Lain" selain
#: dokter. Perawat dan bidan tidak termasuk: tindakan mereka memakai tim
#: KEPERAWATAN dan dicek terpisah.
NAKES_LAIN = {'APOTEKER', 'TTK', 'NUTRISIONIS', 'FISIOTERAPIS', 'RADIOGRAFER', 'ANALIS_LAB', 'LAINNYA'}


def validate(form_type, data):
    form = form_type(data=data)
    if not form.is_valid():
        raise WorkflowValidation(form.errors.get_json_data())
    return form.cleaned_data


def require_nakes_lain(user):
    profesi = user.profile.profesi
    if profesi not in DOCTORS and profesi not in NAKES_LAIN:
        raise PermissionDenied('Pelaksanaan oleh Nakes Lain memerlukan tenaga kesehatan yang ditugaskan.')


def require_doctor(user):
    if user.profile.profesi not in DOCTORS:
        raise PermissionDenied('Aksi ini memerlukan dokter terautentikasi.')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, cls=DjangoJSONEncoder, allow_nan=False).encode()).hexdigest()


def order(visit, workflow, user, data):
    require_doctor(user)
    values = validate(InvestigationForm, data)
    record = OrderPenunjang.objects.create(kunjungan=visit, ordered_by=user, dokter_pengirim=user.get_full_name() or user.username, **values)
    return {'order_id': record.pk}


#: Profesi PPA pada CPPT Poli Bedah untuk profesi di luar dokter dan perawat (Task 8.2).
PROFESI_CPPT_BEDAH = {'APOTEKER': 'FARMASI', 'TTK': 'FARMASI', 'NUTRISIONIS': 'GIZI', 'FISIOTERAPIS': 'REHAB',
                      'PSIKOLOG': 'LAINNYA', 'ROHANIAWAN': 'LAINNYA'}


def _kunjungan_bedah(visit):
    poli = poli_registry.by_unit_code(visit.unit_kerja.code if visit.unit_kerja_id else None)
    return poli is not None and poli.service_line == 'RAJAL_BEDAH'


def _profesi_cppt(visit, user):
    profesi = user.profile.profesi
    if profesi in DOCTORS:
        return 'DOKTER'
    if profesi == 'PERAWAT':
        return 'PERAWAT'
    if _kunjungan_bedah(visit) and profesi in PROFESI_CPPT_BEDAH:
        return PROFESI_CPPT_BEDAH[profesi]
    return 'BIDAN'


def cppt(visit, workflow, user, data):
    values = validate(CpptForm, data)
    note = CPPT.objects.create(kunjungan=visit, profesi=_profesi_cppt(visit, user),
                               nama_ppa=user.get_full_name() or user.username, tanggal=timezone.now(), created_by=user,
                               verifikasi_dpjp=user.profile.profesi in DOCTORS, **values)
    return {'cppt_id':note.pk}


def plan_action(visit, workflow, user, data):
    from klinis.models import MasterIcd9, SikiIntervensi
    from klinis.services.tarif import resolve_detail
    from klinis.services.ep_tindakan import primary_for
    from akreditasi.models import StandardItem
    values = validate(ActionPlanForm, data)
    jenis = values['jenis']
    team = 'KEPERAWATAN' if jenis == 'SIKI' or (jenis == 'BEBAS' and user.profile.profesi in NURSES) else 'MEDIS'
    if team == 'MEDIS':
        require_doctor(user)
    elif user.profile.profesi not in NURSES:
        raise PermissionDenied('Rencana keperawatan memerlukan perawat/bidan.')
    reference = None
    if jenis != 'BEBAS':
        reference = (MasterIcd9 if jenis == 'ICD9' else SikiIntervensi).objects.filter(kode=values['kode']).first()
        if reference is None:
            raise WorkflowValidation({'kode':['Kode tidak ada pada master.']})
    if not values['nama'] and reference is None:
        raise WorkflowValidation({'nama':['Nama tindakan manual wajib diisi.']})
    if values['action_id']:
        line = TindakanAsesmen.objects.filter(kunjungan=visit, pk=values['action_id']).first()
        if line is None or line.execution_status != 'PLANNED' or line.billing_item_id:
            raise WorkflowConflict('Hanya rencana belum terlaksana yang dapat diedit.')
        if line.execution_team != team:
            raise PermissionDenied('Rencana tidak boleh dialihkan ke profesi lain melalui edit.')
    else:
        sequence = (visit.tindakan_asesmen.aggregate(n=Max('urutan'))['n'] or 0) + 1
        line = TindakanAsesmen(kunjungan=visit, urutan=sequence, execution_status='PLANNED')
    before = {name:getattr(line,name) for name in ('tarif','tarif_acuan','quantity','tarif_penjamin','catatan_tarif')}
    line.jenis, line.kode = jenis, values['kode']
    line.nama = reference.nama if reference else values['nama']
    line.icd9 = reference if jenis == 'ICD9' else None
    line.siki = reference if jenis == 'SIKI' else None
    mode=values['mode'] or ('MASTER' if reference else 'MANUAL')
    if mode=='MASTER' and reference is None:
        raise WorkflowValidation({'mode':['Mode Master memerlukan kode katalog.']})
    if mode=='AI':
        from django.core import signing
        try:
            claim=signing.loads(values['ai_ticket'],salt='igd-ai-target',max_age=900)
            if claim['target']!=('siki' if jenis=='SIKI' else 'procedure') or claim['visit']!=visit.pk or claim['user']!=user.pk or claim['version']!=workflow.version or line.kode not in claim['codes'] or reference is None:
                raise ValueError('binding')
        except (signing.BadSignature,ValueError,KeyError,TypeError) as exc:
            raise WorkflowValidation({'ai_ticket':['Kandidat AI tidak sesuai tindakan/versi.']}) from exc
    line.sumber_data = mode
    line.lokasi_anatomis=values['lokasi_anatomis'] if 'lokasi_anatomis' in data else line.lokasi_anatomis
    line.catatan_klinis=values['catatan_klinis'] if 'catatan_klinis' in data else line.catatan_klinis
    line.assistance_provenance={'mode':mode,'accepted_by':user.pk,'accepted_at':timezone.now().isoformat()}
    line.execution_team = team
    line.tarif_penjamin = visit.penjamin
    line.quantity = values['quantity'] or Decimal('1')
    detail = resolve_detail(visit, line.kode) if jenis == 'ICD9' and visit.penjamin != 'ASURANSI' else None
    line.tarif_acuan = detail['nominal'] if detail else None
    line.tarif, line.catatan_tarif = values['tarif'], values['catatan_tarif']
    if line.tarif is not None and line.tarif != line.tarif_acuan and not line.catatan_tarif:
        raise WorkflowValidation({'catatan_tarif':['Alasan tarif manual/override wajib diisi.']})
    from akreditasi.models import Framework
    active_items = StandardItem.objects.filter(category__framework=Framework.active())
    if values['standard_item']:
        line.standard_item = active_items.filter(pk=values['standard_item']).first()
        if not line.standard_item:
            raise WorkflowValidation({'standard_item':['EP tidak ditemukan.']})
    elif not line.pk:
        rule = primary_for(jenis, line.kode)
        if rule:
            line.standard_item = active_items.filter(sub_standard=rule.sub_standard).first()
    if values['ep_status']:
        line.ep_status = values['ep_status']
    line.ep_catatan = values['ep_catatan']
    if line.ep_status == 'TERPENUHI' and (not line.standard_item_id or not line.ep_catatan.strip()):
        raise WorkflowValidation({'ep_catatan':['Status terpenuhi memerlukan EP yang valid dan referensi bukti.']})
    line.diubah_oleh = user
    line.save()
    after = {name:getattr(line,name) for name in before}
    if before != after:
        AuditLog.objects.create(user=user,aksi='UPDATE',model_name='TindakanAsesmen',object_repr=f'Tindakan #{line.pk}',
            detail=json.dumps({'before':before,'after':after,'reason':line.catatan_tarif},cls=DjangoJSONEncoder))
    return {'action_id':line.pk}


def execute(visit, workflow, user, data):
    values = validate(ActionExecutionForm, data)
    occurred=values['occurred_at'] or timezone.now()
    now=timezone.now()
    if occurred>now or ((now-occurred).total_seconds()>60 and len(values['retrospective_reason'].strip())<5):
        raise WorkflowValidation({'occurred_at':['Waktu aktual tidak boleh di masa depan; pencatatan retrospektif memerlukan alasan.']})
    line = TindakanAsesmen.objects.filter(kunjungan=visit, pk=values['action_id']).first()
    if line is None:
        raise WorkflowValidation({'action_id':['Tindakan tidak ditemukan pada kunjungan ini.']})
    if line.execution_team == 'MEDIS':
        require_doctor(user)
    elif line.execution_team == 'KEPERAWATAN' and user.profile.profesi not in NURSES:
        raise PermissionDenied('Pelaksanaan keperawatan memerlukan perawat/bidan.')
    elif line.execution_team == 'LAIN':
        require_nakes_lain(user)
    if line.execution_status == 'PERFORMED':
        return {'action_id':line.pk,'cppt_id':line.execution_cppt_id,'billing_id':line.billing_item_id}
    if line.execution_status != 'PLANNED' or line.tarif_penjamin != visit.penjamin:
        raise WorkflowConflict('Status tindakan/penjamin berubah; tinjau rencana terlebih dahulu.')
    note = cppt(visit, workflow, user, {'objektif':f'Tindakan: {line.nama}', 'plan':f'Dilaksanakan {line.quantity} kali oleh petugas terautentikasi.'})
    if line.tarif_efektif is not None and line.tarif_efektif > 0:
        # F4.0: baris ini turunan TindakanAsesmen, jadi kepemilikannya
        # SUMBER_TINDAKAN — bukan 'ASESMEN' milik form teks bebas lama.
        from klinis.services.tarif import SUMBER_TINDAKAN
        line.billing_item = BillingItem.objects.create(kunjungan=visit, kategori='JASA_MEDIS', nama_item=line.nama,
            kode_icd=line.kode, sumber=SUMBER_TINDAKAN, kuantitas=line.quantity, harga_satuan=line.tarif_efektif, dicatat_oleh=user)
    line.execution_status, line.performed_by, line.performed_at = 'PERFORMED', user, occurred
    line.recorded_at=now
    if values['retrospective_reason']:
        line.catatan_klinis += '\nPencatatan retrospektif: '+values['retrospective_reason']
    line.execution_cppt_id = note['cppt_id']
    line.save()
    return {'action_id':line.pk, 'cppt_id':line.execution_cppt_id, 'billing_id':line.billing_item_id}


def cancel_action(visit, workflow, user, data):
    values = validate(ActionIdForm, data)
    line = TindakanAsesmen.objects.filter(kunjungan=visit, pk=values['action_id']).first()
    if not line or line.execution_status != 'PLANNED' or line.billing_item_id:
        raise WorkflowConflict('Tindakan historis/terlaksana tidak boleh dihapus atau dibatalkan lewat rencana.')
    if line.execution_team == 'MEDIS':
        require_doctor(user)
    elif line.execution_team == 'KEPERAWATAN' and user.profile.profesi not in NURSES:
        raise PermissionDenied('Pembatalan rencana keperawatan memerlukan perawat/bidan.')
    elif line.execution_team == 'LAIN':
        require_nakes_lain(user)
    line.execution_status = 'CANCELLED'
    line.save(update_fields=['execution_status'])
    return {'action_id':line.pk}


def order_result(visit, workflow, user, data):
    from .penunjang_results import record_result
    values=dict(data);order_id=values.pop('order_id',None)
    correction_reason=values.pop('correction_reason','')
    record = visit.order_penunjang.filter(pk=order_id).first()
    if record is None:
        raise WorkflowValidation({'order_id':['Order tidak ditemukan pada episode ini.']})
    return record_result(record.pk,user,values,requesting=True,manage_workflow=False,correction_reason=correction_reason)


from .igd_diagnoses import set_diagnoses
from .penunjang_orders import order_batch
from .prescriptions import save_prescription, submit_prescription

HANDLERS = {'order_batch':order_batch, 'prescription_save':save_prescription, 'prescription_submit':submit_prescription, 'diagnosis_set': set_diagnoses, 'order': order, 'cppt': cppt, 'plan_action': plan_action, 'execute': execute, 'cancel_action': cancel_action, 'order_result':order_result}


@transaction.atomic
def perform_action(pk, user, operation, payload, version, request_id, attachment=None, *, service_line=None):
    from django.conf import settings
    from .professional_execution import PRO_OPERATIONS, authorize_professional_operation, dispatch_professional
    from .poli_rbac import episode_dpjp
    professional=operation in PRO_OPERATIONS
    if getattr(settings,'IGD_PROFESSIONAL_CARE_ENABLED',False) and operation in {'execute','cppt'}:
        raise WorkflowValidation({'operation':['Gunakan operasi pelaksanaan/CPPT profesional yang tervalidasi.']})
    if operation == 'attachment':
        from .igd_attachments import store_attachment
        HANDLERS['attachment'] = store_attachment
    if operation in ('sign','finalize','addendum'):
        from .igd_finalization import sign, finalize, addendum
        HANDLERS.update(sign=sign, finalize=finalize, addendum=addendum)
    if (operation not in HANDLERS and not professional) or not isinstance(payload, dict):
        raise WorkflowValidation({'__all__':['Aksi/payload tidak valid.']})
    try:
        key = UUID(str(request_id))
        fingerprint = digest({'operation':operation,'payload':payload})
    except (ValueError, TypeError) as exc:
        raise WorkflowValidation({'request_id':['ID permintaan atau payload tidak valid.']}) from exc
    visit, workflow = get_visit(pk, user, lock=True, service_line=service_line)
    if professional:
        line = resolve_service_line(visit, workflow, service_line)
        if line in poli_registry.rajal_service_lines():
            # F6.1: jalur jantung wajib punya DPJP aktif, juga saat episode
            # belum ber-workflow. CPPT pertama membuat workflow lebih dulu agar
            # otorisasi melihat jalur RAJAL_JANTUNG; penolakan sesudahnya
            # membatalkan pembuatan karena seluruh fungsi dalam transaksi.
            episode_dpjp(visit)
            if workflow is None and operation == 'cppt_create':
                workflow = IgdAssessmentWorkflow.objects.create(
                    kunjungan=visit, origin_unit=visit.unit_kerja,
                    service_line=line, schema_key=poli_registry.by_service_line(line).schema_key,
                )
        authorize_professional_operation(operation,visit,workflow,user,payload)
    elif resolve_service_line(visit, workflow, service_line) in poli_registry.rajal_service_lines():
        if not can_write(visit, user):
            raise PermissionDenied('Aksi klinis memerlukan peran asesmen POLI-JANTUNG.')
        if _kunjungan_bedah(visit) and resolve_role(user, visit) == KASIR:
            raise PermissionDenied('Kasir / rekam medis tidak menulis aksi klinis Poli Bedah.')
    elif user.profile.profesi not in DOCTORS | NURSES or user.profile.role == 'ASESOR':
        raise PermissionDenied('Aksi klinis memerlukan profesi klinis yang berwenang.')
    if workflow:
        previous = workflow.actions.filter(request_id=key).first()
        if previous:
            if previous.digest != fingerprint or previous.actor_id != user.pk:
                raise WorkflowConflict('ID permintaan sudah dipakai untuk aksi berbeda.')
            return {**previous.result, 'version':workflow.version, 'replayed':True}
    if not professional and operation != 'addendum' and not (operation == 'order_result' and workflow and workflow.status == 'FINAL'):
        authorize_visit(visit, user, write=True, workflow=workflow, service_line=service_line)
    if workflow and workflow.status == 'FINAL' and operation not in ('addendum','order_result'):
        raise WorkflowConflict('Dokumentasi final tidak dapat ditimpa; gunakan addendum.')
    try:
        if int(version) != (workflow.version if workflow else 0):
            raise WorkflowConflict('Konflik versi: muat ulang episode.')
    except (TypeError, ValueError) as exc:
        raise WorkflowConflict('Konflik versi: muat ulang episode.') from exc
    if workflow is None:
        line = resolve_service_line(visit, None, service_line)
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=visit, origin_unit=visit.unit_kerja, service_line=line,
            schema_key=(poli_registry.by_service_line(line).schema_key
                        if line in poli_registry.rajal_service_lines() else ''),
        )
    result = dispatch_professional(operation,visit,workflow,user,payload,key) if professional else HANDLERS[operation](visit, workflow, user, payload, attachment) if operation == 'attachment' else HANDLERS[operation](visit, workflow, user, payload)
    if operation not in ('sign','finalize','addendum') and workflow.status != 'FINAL':
        workflow.signatures = {}
    workflow.version += 1
    workflow.updated_by = user
    workflow.save()
    IgdWorkflowAction.objects.create(workflow=workflow, request_id=key, operation=operation,
                                     digest=fingerprint, actor=user, result=result)
    AuditLog.objects.create(user=user, aksi='CREATE', model_name='IgdWorkflowAction',
                            object_repr=f'Workflow #{workflow.pk}', detail=f'{operation}; versi {workflow.version}')
    return {**result, 'version':workflow.version, 'replayed':False}
