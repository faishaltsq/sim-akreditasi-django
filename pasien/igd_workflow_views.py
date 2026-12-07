import json
import re

from django.conf import settings
from django import forms
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError, ObjectDoesNotExist
from django.db.models import Q
from django.shortcuts import get_object_or_404
from akreditasi.security_utils import rate_limit
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache

from .forms_igd_workflow import STEPS, VITAL_FIELDS, LEGACY_STEP7_FIELDS, LEGACY_STEP8_FIELDS, form_for_step, snapshot_visit_fields
from .services.igd_assessment_workflow import (
    CLINICAL_PROFESSIONS, IGD_SERVICE_LINE, WorkflowConflict, WorkflowValidation,
    get_visit, save_step,
)


def legacy_notes(source, names):
    from .models import KunjunganPasien
    return [{'label':KunjunganPasien._meta.get_field(name).verbose_name,'value':source.get(name)}
            for name in names if source.get(name)]


def legacy_step8_notes(source):
    return legacy_notes(source, LEGACY_STEP8_FIELDS)


def require_rollout():
    if not getattr(settings, 'IGD_WORKFLOW_ENABLED', False):
        raise Http404


@login_required
@require_GET
@never_cache
def igd_workflow(request, pk):
    visit, workflow = get_visit(pk, request.user)
    if not workflow:
        require_rollout()
    try:
        step = int(request.GET.get('step', workflow.last_step if workflow else 1))
        if step not in STEPS:
            raise ValueError
    except (ValueError, TypeError):
        return HttpResponseBadRequest('Langkah tidak valid.')
    revision = workflow.revisions.order_by('-revision').first() if workflow else None
    historical = revision.snapshot.get('visit',{}) if revision and workflow.status == 'FINAL' else None
    form_visit = visit
    if historical is not None:
        import copy
        form_visit = copy.copy(visit)
        for name in STEPS[step][1]:
            setattr(form_visit,name,historical.get(name))
    form = form_for_step(step, instance=form_visit)
    if workflow and step in (4, 10) and historical is None:
        phase = 'INITIAL' if step == 4 else 'EVALUATION'
        observation = workflow.observations.filter(phase=phase).order_by('-observed_at', '-pk').first()
        if observation:
            for name in VITAL_FIELDS:
                form.initial[name] = observation.data.get(name)
    profile = request.user.profile
    readonly = bool((workflow and workflow.status == 'FINAL') or visit.jenis_kunjungan != 'IGD'
                    or visit.status in ('PULANG','RUJUK','MENINGGAL','BATAL')
                    or not settings.IGD_WORKFLOW_ENABLED or profile.role == 'ASESOR' or profile.profesi not in CLINICAL_PROFESSIONS)
    if step == 8:
        form.fields['diagnosa_masuk'].widget=forms.HiddenInput()
        form.fields['diagnosa_masuk'].disabled=True
        for name in ('diagnosa_keperawatan_sdki','luaran_keperawatan_slki','intervensi_keperawatan_siki'):
            if profile.profesi not in ('PERAWAT','BIDAN'):
                form.fields[name].disabled=True
    if readonly:
        for field in form.fields.values():
            field.disabled = True
    if historical is not None:
        for name in form.fields:
            form.initial[name] = historical.get(name)
        if step in (4,10):
            phase = 'INITIAL' if step == 4 else 'EVALUATION'
            saved = [o for o in revision.snapshot.get('observations',[]) if o['phase']==phase]
            if saved:
                latest = max(saved,key=lambda o:(o['observed_at'],o['id']))
                form.initial.update(latest['data'])
    observations = workflow.observations.all() if workflow else []
    from .forms_igd_operations import InvestigationForm, CpptForm, ActionPlanForm, SignatureForm, FinalizationForm, AddendumForm
    from .services.igd_finalization import missing_sections
    from akreditasi.models import StandardItem, Framework, UnitKerja
    from .models import Bed, POLIKLINIK_CHOICES
    for name in ('fisik_head_to_toe','secondary_survey_detail','penanda_anatomi','skrining_jatuh_detail','skrining_gizi_detail'):
        if name in form.fields:
            form.fields[name].widget = forms.HiddenInput()
    if 'disposisi_kontrol_poli' in form.fields:
        form.fields['disposisi_kontrol_poli'].widget = forms.Select(choices=[('','— Pilih Poli —'),*POLIKLINIK_CHOICES],attrs={'class':'form-select'})
    if 'waktu_kematian' in form.fields:
        form.fields['waktu_kematian'].widget = forms.DateTimeInput(format='%Y-%m-%dT%H:%M',attrs={'type':'datetime-local','class':'form-control'})
    order_form, cppt_form, plan_form = InvestigationForm(auto_id='order_%s'), CpptForm(auto_id='cppt_%s'), ActionPlanForm(auto_id='plan_%s')
    plan_form.fields['mode'].widget.attrs['data-mode-select'] = ''
    plan_form.initial['mode'] = 'MANUAL'
    plan_form.initial['jenis'] = 'BEBAS'
    plan_form.fields['jenis'].choices=[('SIKI','SIKI (Keperawatan)'),('BEBAS','Manual')] if profile.profesi in ('PERAWAT','BIDAN') else [('ICD9','ICD-9 (Medis)'),('BEBAS','Manual')]
    ep_items = StandardItem.objects.filter(category__framework=Framework.active()).order_by('code')
    plan_form.fields['standard_item'].widget = forms.Select(choices=[('','— EP belum dipilih —'),*[(r.pk,f'{r.code} — {r.sub_title}') for r in ep_items]],attrs={'class':'form-select'})
    final_form = FinalizationForm(auto_id='final_%s')
    final_form.fields['bed_id'].widget = forms.Select(choices=[('','— Pilih Bed —'),*[(b.pk,str(b)) for b in Bed.objects.filter(status='TERSEDIA').select_related('ruangan')]],attrs={'class':'form-select'})
    organs = [('kepala_leher','Kepala & Leher'),('mata','Mata'),('tht','THT'),('thorax','Thorax'),('abdomen','Abdomen'),('ekstremitas','Ekstremitas'),('kulit','Kulit')]
    morse = [('jatuh_riwayat','Riwayat jatuh',[(0,'Tidak'),(25,'Ya')]),('jatuh_diagnosis','Diagnosis sekunder',[(0,'Tidak'),(15,'Ya')]),('jatuh_alat','Alat bantu',[(0,'Tidak / tirah baring / dibantu perawat'),(15,'Tongkat / kruk / walker'),(30,'Berpegangan perabot')]),('jatuh_infus','Infus / akses IV',[(0,'Tidak'),(20,'Ya')]),('jatuh_jalan','Cara berjalan',[(0,'Normal / tirah baring'),(10,'Lemah'),(20,'Terganggu')]),('jatuh_mental','Status mental',[(0,'Menyadari kemampuan'),(15,'Lupa keterbatasan')])]
    actions = list(visit.tindakan_asesmen.select_related('standard_item','billing_item').all())
    from decimal import Decimal
    totals = {'medical':Decimal('0'),'nursing':Decimal('0'),'unknown':0}
    for line in actions:
        if line.execution_status == 'CANCELLED':
            continue
        if line.tarif_efektif is None:
            totals['unknown'] += 1
        else:
            totals['nursing' if line.execution_team == 'KEPERAWATAN' or line.jenis == 'SIKI' else 'medical'] += line.quantity * line.tarif_efektif
    totals['all'] = totals['medical'] + totals['nursing']
    totals['fulfilled_ep'] = len({line.standard_item_id for line in actions if line.standard_item_id and line.ep_status == 'TERPENUHI' and line.execution_status != 'CANCELLED'})
    signature_form = SignatureForm(auto_id='sign_%s',initial={'exemptions':workflow.exemptions if workflow else {}})
    signature_form.fields['exemptions'].widget = forms.HiddenInput()
    addendum_form = AddendumForm(auto_id='addendum_%s')
    section_choices = [('MEDIS','Medis')] if profile.profesi in ('DOKTER_UMUM','DOKTER_SPESIALIS') else [('KEPERAWATAN','Keperawatan')]
    signature_form.fields['section'].choices = section_choices
    addendum_form.fields['section'].choices = section_choices
    exemption_labels = [('triage','Triase'),('anamnesis','Anamnesis'),('primary_survey','Primary Survey'),('initial_vitals','TTV Awal'),('screening','Skrining'),('physical_exam','Pemeriksaan Fisik'),('diagnosis','Diagnosis'),('nursing','3S Keperawatan'),('investigations','Penunjang'),('care','Pelaksanaan Asuhan'),('evaluation','Evaluasi Akhir')]
    from .physical_exam import exam_context
    physical_source = historical if historical is not None else {name:getattr(visit,name) for name in ('fisik_head_to_toe','secondary_survey_detail','keadaan_umum','kesadaran','ttv_gcs')}
    physical_exam = exam_context(physical_source.get('fisik_head_to_toe'),physical_source.get('secondary_survey_detail'),physical_source)
    stale_signatures = False
    if workflow and workflow.status == 'DRAFT' and workflow.signatures:
        from .services.igd_finalization import clinical_snapshot
        from .services.igd_actions import digest
        fingerprint = digest(clinical_snapshot(visit,workflow))
        stale_signatures = any(value.get('content_digest')!=fingerprint for value in workflow.signatures.values())
    from .models import ResepElektronik, PharmacyServiceGrant
    from .services.medication_safety import evaluate_prescription
    prescriptions=list(visit.resep_list.select_related('serving_unit').prefetch_related('items__components').all()) if historical is None else []
    for rx in prescriptions:
        rx.safety_findings=evaluate_prescription(rx)
        rx.payload_script_id=f'rx-payload-{rx.pk}'
        rx.draft_payload={'serving_unit_id':rx.serving_unit_id,'lines':[]}
        for row in rx.items.all():
            if not row.product_id:
                continue
            line={'label':row.nama_obat,'product_id':row.product_id,'kind':row.kind,'regimen':row.regimen,'quantity':str(row.quantity_decimal),'quantity_reason':row.quantity_reason,'formulary':row.product_snapshot.get('formulary',{}).get('type','RS')}
            if row.kind=='RACIKAN':
                line.update(components=[{'product_id':c.produk_id,'amount':str(c.amount),'unit':c.unit} for c in row.components.all()],compound_instructions=row.product_snapshot.get('compound_instructions',''),compound_form=row.bentuk_sediaan)
            rx.draft_payload['lines'].append(line)
    stored_modes=(revision.snapshot.get('diagnosis_provenance',{}) if historical is not None else visit.diagnosis_provenance).get('components',{})
    planning_components=[{'key':key,'label':label,'catalogue_type':kind,'field':form[field],'mode':stored_modes.get(key,{}).get('mode','MANUAL')} for key,label,kind,field in [('sdki','Diagnosis Keperawatan (SDKI)','SDKI','diagnosa_keperawatan_sdki'),('slki','Luaran Keperawatan (SLKI)','SLKI','luaran_keperawatan_slki'),('siki','Intervensi Keperawatan (SIKI)','SIKI','intervensi_keperawatan_siki')]] if step==8 else []
    from .services.professional_presentation import professional_panel_context
    from klinis.services.igd_recommendation_context import build_igd_recommendation_context
    recommendation_context = build_igd_recommendation_context(visit) if step == 8 and historical is None else None
    return render(request, 'pasien/igd_workflow.html', {
        'recommendation_context': recommendation_context,
        **(professional_panel_context(visit,workflow,request.user,revision) if step==9 else {}),
        'kunjungan': visit, 'pasien': visit.pasien, 'workflow': workflow,
        'version': workflow.version if workflow else 0,
        'steps': [{'number': n, 'title': title} for n, (title, fields) in STEPS.items()],
        'step': step, 'step_title': STEPS[step][0], 'form': form, 'readonly': readonly,
        'orders': visit.order_penunjang.all(), 'cppt': visit.cppt.all(),
        'billing': visit.billing.all(), 'observations': observations,
        'order_form':order_form,'cppt_form':cppt_form,'plan_form':plan_form,
        'signature_form':signature_form,'final_form':final_form,'addendum_form':addendum_form,
        'exemption_fields':[{'key':key,'label':label,'reason':workflow.exemptions.get(key,'') if workflow else ''} for key,label in exemption_labels],
        'clinical_actions':actions,'action_totals':totals,'rollout_enabled':settings.IGD_WORKFLOW_ENABLED,
        'diagnosis_lines':revision.snapshot.get('diagnoses', []) if historical is not None else list(visit.diagnoses.order_by('pk').values('id','kode','nama','mode','active','is_primary')),
        'can_sign_medical':profile.profesi in ('DOKTER_UMUM','DOKTER_SPESIALIS') and profile.role!='ASESOR',
        'can_sign_nursing':profile.profesi in ('PERAWAT','BIDAN') and profile.role!='ASESOR',
        'missing_sections':missing_sections(visit,workflow) if workflow else [],
        'organs':[{'key':key,'label':label,'value':(historical.get('fisik_head_to_toe',{}) if historical is not None else visit.fisik_head_to_toe).get(key,'')} for key,label in organs],
        'morse_questions':[{'key':key,'label':label,'choices':choices,'selected':(historical.get('skrining_jatuh_detail',{}) if historical is not None else visit.skrining_jatuh_detail).get(key)} for key,label,choices in morse],
        'mst_detail':historical.get('skrining_gizi_detail',{}) if historical is not None else visit.skrining_gizi_detail,
        'markers':historical.get('penanda_anatomi',[]) if historical is not None else visit.penanda_anatomi,
        'attachments':visit.lampiran_asesmen.all(),
        'latest_revision':revision,
        'planning_components':planning_components,'prescriptions':prescriptions,
        'legacy_step8_notes':legacy_step8_notes(historical if historical is not None else {name:getattr(visit,name) for name in LEGACY_STEP8_FIELDS}) if step == 8 else [],
        'legacy_step7_notes':legacy_notes(historical if historical is not None else {name:getattr(visit,name) for name in LEGACY_STEP7_FIELDS}, LEGACY_STEP7_FIELDS) if step == 7 else [],
        'legacy_medical_diagnosis':historical.get('diagnosa_masuk','') if historical is not None else visit.diagnosa_masuk,
        'pharmacy_units':UnitKerja.objects.filter(pk__in=PharmacyServiceGrant.objects.values('unit_id')).order_by('name'),
        'active_diagnoses':visit.diagnoses.filter(active=True),
        'cascade_levels':[{'number':1,'label':'Kategori Utama'},{'number':2,'label':'Instalasi'},{'number':3,'label':'Kelompok'},{'number':4,'label':'Item Pemeriksaan'}],
        'preparation_fields':[
            {'key':'fasting','label':'Status puasa','kind':'select','choices':[('UNKNOWN','Belum diketahui'),('YES','Ya'),('NO','Tidak'),('NA','Tidak relevan')]},
            {'key':'pregnancy','label':'Status kehamilan','kind':'select','choices':[('UNKNOWN','Belum diketahui'),('YES','Hamil'),('NO','Tidak hamil'),('NA','Tidak relevan')]},
            {'key':'contrast_allergy','label':'Alergi kontras','kind':'select','choices':[('UNKNOWN','Belum diketahui'),('YES','Ada'),('NO','Tidak ada'),('NA','Tidak relevan')]},
            {'key':'specimen','label':'Spesimen','kind':'text'},
            {'key':'site','label':'Lokasi pemeriksaan','kind':'text'},
            {'key':'region','label':'Regio tubuh','kind':'text'},
            {'key':'side','label':'Sisi','kind':'select','choices':[('','—'),('DEXTER','Kanan'),('SINISTER','Kiri'),('BILATERAL','Bilateral'),('NA','Tidak relevan')]},
            {'key':'contrast','label':'Kontras','kind':'select','choices':[('','—'),('POLOS','Tanpa kontras'),('KONTRAS','Dengan kontras'),('NA','Tidak relevan')]},
            {'key':'external_destination','label':'Tujuan rujukan luar','kind':'text'},
        ],
        'physical_exam':physical_exam,'physical_gcs':physical_source.get('ttv_gcs'),
        'stale_signatures':stale_signatures,
    })


@login_required
@require_POST
@never_cache
def igd_workflow_draft(request, pk, step):
    require_rollout()
    if request.content_type != 'application/json':
        return JsonResponse({'success': False, 'error': 'Gunakan JSON.'}, status=400)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict) or not isinstance(data.get('fields'), dict) or 'version' not in data:
            raise ValueError('Payload harus berisi fields dan version.')
        if set(data) - {'fields', 'version'}:
            raise ValueError('Atribut payload tidak valid.')
        if any(not isinstance(key, str) for key in data['fields']):
            raise ValueError('Nama field tidak valid.')
        workflow = save_step(pk, request.user, step, data['fields'], data['version'],
                             service_line=IGD_SERVICE_LINE)
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success': False, 'error': str(exc), 'fields': exc.errors}, status=400)
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        return JsonResponse({'success': False, 'error': 'Payload atau nilai field tidak valid.'}, status=400)
    saved_visit, _ = get_visit(pk, request.user)
    return JsonResponse({'success': True, 'version': workflow.version,
                         'values': {name:getattr(saved_visit,name) for name in STEPS[step][1]},
                         'saved_at': workflow.updated_at.isoformat(), 'step': workflow.last_step})


def _action_response(request, pk, forced=None):
    from .services.igd_actions import perform_action
    require_rollout()
    try:
        body = json.loads(request.body)
        if not isinstance(body,dict) or set(body) - {'operation','fields','version','request_id'}:
            raise ValueError('body')
        operation = forced or body.get('operation')
        if forced and body.get('operation',forced) != forced:
            raise ValueError('operation')
        result = perform_action(pk,request.user,operation,body.get('fields'),body.get('version'),body.get('request_id'),
                                service_line=IGD_SERVICE_LINE)
    except WorkflowConflict as exc:
        return JsonResponse({'success':False,'error':str(exc)},status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success':False,'error':str(exc),'fields':exc.errors},status=400)
    except (ValueError,TypeError,UnicodeDecodeError):
        return JsonResponse({'success':False,'error':'Payload aksi tidak valid.'},status=400)
    except ValidationError as exc:
        return JsonResponse({'success':False,'error':' '.join(exc.messages)},status=400)
    except ObjectDoesNotExist:
        return JsonResponse({'success':False,'error':'Objek tidak ditemukan pada lingkup ini.'},status=404)
    return JsonResponse({'success':True,**result})


@login_required
@require_POST
@never_cache
def igd_workflow_action(request,pk):
    return _action_response(request,pk)


@login_required
@require_POST
@never_cache
def igd_workflow_finalize(request,pk):
    return _action_response(request,pk,'finalize')


@login_required
@require_POST
@never_cache
def igd_workflow_addendum(request,pk):
    return _action_response(request,pk,'addendum')


@login_required
@require_POST
@rate_limit(max_calls=5,window=60,scope='igd_clinical_ai')
@never_cache
def igd_workflow_ai(request,pk):
    require_rollout()
    visit, workflow = get_visit(pk,request.user,write=True,service_line=IGD_SERVICE_LINE)
    try:
        data = json.loads(request.body)
        if not isinstance(data,dict) or set(data)-{'query','target','sdki_code','slki_codes'} or not isinstance(data.get('query',''),str) or len(data.get('query',''))>4000:
            raise ValueError
    except (ValueError,TypeError,UnicodeDecodeError):
        return JsonResponse({'success':False,'error':'Kueri saran tidak valid.'},status=400)
    if 'target' in data:
        from klinis.services.ai_igd_targets import generate_target
        if data.get('target') not in ('medical','procedure','sdki','slki','siki') or not isinstance(data.get('sdki_code',''),str) or len(data.get('sdki_code',''))>20 or not isinstance(data.get('slki_codes',[]),list) or len(data.get('slki_codes',[]))>30 or any(not isinstance(code,str) or len(code)>20 for code in data.get('slki_codes',[])):
            return JsonResponse({'success':False,'error':'Target/konteks AI tidak valid.'},status=400)
        result=generate_target(visit,request.user,data['target'],data.get('query',''),data.get('sdki_code',''),data.get('slki_codes',[]))
        if result['success']:
            result['ticket']=signing.dumps({'visit':visit.pk,'user':request.user.pk,'version':workflow.version if workflow else 0,'target':data['target'],'codes':[r['kode'] for r in result['candidates']]},salt='igd-ai-target',compress=True)
        return JsonResponse(result,status=200 if result['success'] else 503)
    from klinis.services.ai_igd import generate_igd_suggestions
    result = generate_igd_suggestions(visit,request.user,data.get('query',''))
    if result['success']:
        result['ticket'] = signing.dumps({'visit':visit.pk,'user':request.user.pk,'version':workflow.version if workflow else 0,
            'medical':[r['kode'] for r in result['suggestions']['medical']],
            'nursing':[r['sdki_kode'] for r in result['suggestions']['nursing']]},salt='igd-ai-suggestion',compress=True)
    return JsonResponse(result,status=200 if result['success'] else 503)


@login_required
@require_GET
@never_cache
def igd_workflow_catalogue(request,pk):
    require_rollout()
    visit, _ = get_visit(pk,request.user)
    from klinis.models import MasterIcd10, MasterIcd9, SdkiDiagnosis, SlkiLuaran, SikiIntervensi, Pemetaan3S
    q = request.GET.get('q','')[:100]
    kind = request.GET.get('type','ICD10')
    diagnosis_id = request.GET.get('diagnosis_id')
    models = {'ICD10':MasterIcd10,'ICD9':MasterIcd9,'SDKI':SdkiDiagnosis,'SLKI':SlkiLuaran,'SIKI':SikiIntervensi}
    if kind not in models:
        return JsonResponse({'error':'Jenis katalog tidak valid.'},status=400)
    if kind == 'ICD9' and diagnosis_id is not None:
        # Pemetaan tindakan dari diagnosis ICD-10 tersimpan -> saran Master kasus.
        from .models import DiagnosisKunjungan
        raw = request.GET.get('diagnosis_id','')
        if not isinstance(raw,str) or not re.fullmatch(r'\d{1,10}', raw):
            return JsonResponse({'error':'ID diagnosis tidak valid.'},status=400)
        diagnosis_id = int(raw)
        if diagnosis_id < 1:
            return JsonResponse({'error':'ID diagnosis tidak valid.'},status=400)
        diagnosis = DiagnosisKunjungan.objects.filter(pk=diagnosis_id, kunjungan_id=pk, active=True).first()
        if diagnosis is None:
            return JsonResponse({'error':'Diagnosis tidak ditemukan pada kunjungan ini.'},status=404)
        if not diagnosis.kode:
            return JsonResponse({'results': [], 'mapping_available': False, 'source': 'KASUS_MASTER'})
        from klinis.services.saran import tindakan_untuk_diagnosis
        mapping_available = bool(tindakan_untuk_diagnosis(visit, diagnosis.kode, limit=1))
        q_filtered = tindakan_untuk_diagnosis(visit, diagnosis.kode, query=q, limit=30)
        return JsonResponse({'results': q_filtered, 'mapping_available': mapping_available, 'source': 'KASUS_MASTER'})
    rows = list(models[kind].objects.filter(Q(kode__icontains=q)|Q(nama__icontains=q)).order_by('kode').values('kode','nama')[:30])
    if kind == 'SDKI':
        for row in rows:
            mappings = Pemetaan3S.objects.filter(sdki__kode=row['kode']).select_related('slki','siki')[:30]
            row['slki'] = list({m.slki.kode:f'{m.slki.kode} — {m.slki.nama}' for m in mappings}.values())
            row['siki'] = list({m.siki.kode:f'{m.siki.kode} — {m.siki.nama}' for m in mappings}.values())
    return JsonResponse({'results':rows})


@login_required
@require_GET
@never_cache
def igd_workflow_resume(request,pk):
    visit, workflow = get_visit(pk,request.user)
    if not workflow:
        raise Http404
    revisions = workflow.revisions.order_by('-revision')
    if request.GET.get('revision'):
        try:
            revisions = revisions.filter(revision=int(request.GET['revision']))
        except ValueError:
            return HttpResponseBadRequest('Nomor revisi tidak valid.')
    revision = revisions.first()
    if not revision:
        raise Http404
    from .services.igd_actions import digest
    from .models import KunjunganPasien
    snapshot_visit = revision.snapshot.get('visit',{}) or {}
    # Jangan padding field yang tidak tercatat di snapshot: "tidak ada di
    # snapshot" harus tetap bisa dibedakan dari "dicatat kosong", karena
    # partial pemeriksaan fisik membedakan keduanya.
    saved = {name:snapshot_visit[name] for name in snapshot_visit_fields() if name in snapshot_visit}
    sections = []
    for number,(title,names) in STEPS.items():
        if number==6:
            # Pemeriksaan fisik punya partial sendiri (data terstruktur, bukan
            # field datar). Tandai eksplisit: nomor langkah bergeser setiap kali
            # alur IGD ditata ulang, dan penanda berbasis nomor sudah pernah
            # membuat blok ini hilang dari resume.
            sections.append({'number':number,'title':title,'rows':[],'is_physical_exam':True})
            continue
        if not names:
            continue
        sections.append({'number':number,'title':title,'is_physical_exam':False,'rows':[{'label':KunjunganPasien._meta.get_field(name).verbose_name,'value':saved.get(name)} for name in names]})
    from .physical_exam import exam_context
    physical_exam = exam_context(saved.get('fisik_head_to_toe'),saved.get('secondary_survey_detail'),saved)
    from .services.professional_presentation import professional_panel_context
    return render(request,'pasien/igd_workflow_resume.html',{**professional_panel_context(visit,workflow,request.user,revision),'record':revision,'snapshot':revision.snapshot,'workflow':workflow,'sections':sections,'legacy_step8_notes':legacy_step8_notes(saved),'legacy_step7_notes':legacy_notes(saved, LEGACY_STEP7_FIELDS),'record_digest':digest(revision.snapshot),'physical_exam':physical_exam})


@login_required
@require_GET
@never_cache
def igd_workflow_records(request):
    from .models import IgdAssessmentWorkflow
    from .unit_scope import get_unit_scope
    profile = getattr(request.user,'profile',None)
    if not profile or not ({'igd','riwayat'} & profile.get_allowed_patient_modules()):
        raise PermissionDenied
    scope = get_unit_scope(profile)
    qs = IgdAssessmentWorkflow.objects.filter(status='FINAL').select_related('kunjungan__pasien')
    if scope is not None:
        ids = [unit.pk for unit in scope]
        qs = qs.filter(Q(origin_unit_id__in=ids)|Q(kunjungan__unit_kerja_id__in=ids))
    return render(request,'pasien/igd_workflow_records.html',{'records':qs.order_by('-finalized_at')[:100]})


@login_required
@require_POST
@never_cache
def igd_workflow_upload(request,pk):
    import hashlib
    from pathlib import Path
    from .services.igd_actions import perform_action
    require_rollout()
    uploaded = request.FILES.get('file')
    if uploaded is None or uploaded.size > 10*1024*1024 or set(request.POST)-{'csrfmiddlewaretoken','version','request_id','jenis'}:
        return JsonResponse({'success':False,'error':'Berkas wajib, maksimal 10 MB; metadata tidak valid.'},status=400)
    checksum = hashlib.sha256()
    for chunk in uploaded.chunks():
        checksum.update(chunk)
    uploaded.seek(0)
    try:
        try:
            result = perform_action(pk,request.user,'attachment',{'jenis':request.POST.get('jenis','PENUNJANG'),
                'filename':Path(uploaded.name).name,'size':uploaded.size,'sha256':checksum.hexdigest()},
                request.POST.get('version'),request.POST.get('request_id'),attachment=uploaded,
                service_line=IGD_SERVICE_LINE)
        except Exception:
            from .services.igd_attachments import cleanup_attachment
            cleanup_attachment(uploaded)
            raise
    except WorkflowConflict as exc:
        return JsonResponse({'success':False,'error':str(exc)},status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success':False,'error':str(exc),'fields':exc.errors},status=400)
    return JsonResponse({'success':True,**result})


@login_required
@require_GET
@never_cache
def igd_workflow_download(request,pk,attachment_id):
    from django.http import FileResponse
    from .models import LampiranAsesmen
    get_visit(pk,request.user)
    record = get_object_or_404(LampiranAsesmen,pk=attachment_id,kunjungan_id=pk)
    from .services.igd_attachments import attachment_file, PrivateStorageError
    try:
        stream = attachment_file(record)
    except PrivateStorageError:
        return JsonResponse({'success':False,'error':'Lampiran sementara tidak tersedia.'},status=503)
    response = FileResponse(stream,as_attachment=True,filename=record.nama_asli,content_type='application/octet-stream')
    response['X-Content-Type-Options'] = 'nosniff'
    return response
