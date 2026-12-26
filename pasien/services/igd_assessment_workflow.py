"""Aplikasi penyimpanan draft IGD dan batas kompatibilitas writer lama."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.forms_igd_workflow import STEPS, VITAL_FIELDS, form_for_step
from pasien.models import IgdAssessmentWorkflow, IgdVitalObservation, KunjunganPasien
from pasien.unit_scope import can_read_kunjungan, get_unit_scope
from pasien.workflow_schemas import (
    RAJAL_JANTUNG_SCHEMA_KEY, RAJAL_JANTUNG_STEPS, STEP_SCHEMAS, validate_alergi_rajal,
    validate_disposisi_rajal,
)
from .poli_rbac import authorize_step, boleh_tanpa_dpjp, can_write, dpjp_tunggal, episode_dpjp
from .. import poli_registry

CLINICAL_PROFESSIONS = {'DOKTER_UMUM', 'DOKTER_SPESIALIS', 'PERAWAT', 'BIDAN'}

IGD_SERVICE_LINE = 'IGD'
RAJAL_JANTUNG_SERVICE_LINE = 'RAJAL_JANTUNG'
POLI_JANTUNG_UNIT_CODE = 'POLI-JANTUNG'
#: Modul yang boleh membuka episode POLI-JANTUNG. ``farmasi`` ikut karena
#: matriks ADR-11 memberi Farmasi wewenang menulis langkah 9, sedangkan
#: ``get_allowed_patient_modules`` memetakan profesi apoteker/TTK ke modul
#: ``farmasi`` dan bukan ``rajal``. Wewenang per langkah tetap ditentukan
#: matriks; gerbang modul hanya mencegah peran di luar tim (lab, admisi).
RAJAL_JANTUNG_MODULES = {'rajal', 'farmasi'}


class WorkflowConflict(ValueError):
    pass


class WorkflowValidation(ValueError):
    def __init__(self, errors, rincian=None):
        self.errors = errors
        #: ``[{'teks', 'url'?}]`` bila layar perlu menautkan tiap galat ke tempat memperbaikinya.
        self.rincian = rincian
        super().__init__('Data langkah belum valid.')


def resolve_service_line(visit, workflow, service_line=None):
    """Tentukan jalur layanan tanpa menebak: eksplisit > workflow > episode > IGD.

    Langkah terakhir (F6.1) ada karena episode POLI-JANTUNG dapat belum punya
    workflow saat operasi pertama dijalankan — ``perform_action`` membuatnya
    sendiri. Tanpa turunan ini, ``require_scope`` (yang tidak membawa workflow)
    akan memeriksa episode rawat jalan sebagai IGD dan menolaknya karena modul
    IGD. Episode IGD dan rawat jalan di unit lain tetap menghasilkan ``IGD``
    persis seperti sebelumnya.
    """
    if service_line is not None:
        if service_line not in STEP_SCHEMAS:
            raise PermissionDenied('Jalur layanan tidak dikenal.')
        if workflow is not None and workflow.service_line != service_line:
            raise PermissionDenied('Jalur layanan episode tidak sesuai.')
        return service_line
    if workflow is not None:
        return workflow.service_line
    if visit is not None and visit.jenis_kunjungan == 'RAJAL' and visit.unit_kerja_id:
        spec = poli_registry.by_unit_code(visit.unit_kerja.code)
        if spec is not None:
            return spec.service_line
    return IGD_SERVICE_LINE

def require_rajal_poli_episode(visit, service_line):
    """Episode harus rawat jalan pada unit poli milik ``service_line`` (lihat poli_registry)."""
    spec = poli_registry.by_service_line(service_line)
    if visit.jenis_kunjungan != 'RAJAL':
        raise PermissionDenied(f'Asesmen {spec.unit_code} hanya untuk episode rawat jalan.')
    if not visit.unit_kerja_id or visit.unit_kerja.code != spec.unit_code:
        raise PermissionDenied(f'Episode bukan pada unit {spec.unit_code}.')


def poli_for_pk(pk):
    """``PoliSpec`` poli rawat jalan milik kunjungan ``pk``.

    404 bila kunjungan tidak ada; 403 bila kunjungan bukan rawat jalan di poli
    terdaftar. Tidak pernah jatuh ke poli lain: kunjungan Bedah tidak boleh
    dibaca lewat jalur Jantung dan sebaliknya.
    """
    baris = (KunjunganPasien.objects.filter(pk=pk)
             .values_list('jenis_kunjungan', 'unit_kerja__code').first())
    if baris is None:
        raise Http404('Kunjungan tidak ditemukan.')
    spec = poli_registry.by_unit_code(baris[1]) if baris[0] == 'RAJAL' else None
    if spec is None:
        raise PermissionDenied('Episode bukan pada poli rawat jalan yang terdaftar.')
    return spec


def require_rajal_jantung_episode(visit):
    """Episode harus rawat jalan pada unit POLI-JANTUNG."""
    require_rajal_poli_episode(visit, RAJAL_JANTUNG_SERVICE_LINE)

def _authorize_rajal_visit(visit, user, *, write, workflow, step=None):
    profile = getattr(user, 'profile', None)
    if not user.is_authenticated:
        raise PermissionDenied('Profil pengguna diperlukan.')
    if profile is None:
        # ADR-16: akun teknis (superuser) sering tidak punya profil. Boleh
        # MEMBACA modul; penulisan tetap ditolak karena tanpa profil tidak ada
        # dasar kewenangan unit/profesi.
        if user.is_superuser and not write:
            return
        raise PermissionDenied('Profil pengguna diperlukan.')
    modules = profile.get_allowed_patient_modules()
    if not user.is_superuser and not (RAJAL_JANTUNG_MODULES & modules):
        raise PermissionDenied('Akses modul rawat jalan diperlukan.')
    scope = get_unit_scope(profile)
    historical_units = {workflow.origin_unit_id} if workflow and workflow.origin_unit_id else set()
    origin_access = workflow is not None and (scope is None or any(u.pk in historical_units for u in scope))
    readable = can_read_kunjungan(visit, profile)
    if not readable and not (origin_access and not write):
        if not (origin_access and write and workflow is not None and workflow.status == 'FINAL'):
            raise PermissionDenied('Kunjungan di luar lingkup unit Anda.')
    if write:
        if not can_write(visit, user):
            raise PermissionDenied('Penyimpanan klinis memerlukan peran asesmen POLI-JANTUNG.')
        # Episode FINAL tidak lagi aktif sehingga lolos dari scope baca; penulisan
        # draft harus berakhir 409 "gunakan addendum", bukan 403 yang menyamarkan
        # sebabnya. Matriks per langkah tetap ditegakkan di _save_rajal_step.
        if workflow is not None and workflow.status == 'FINAL':
            return
        if visit.status in ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL'):
            raise PermissionDenied('Episode yang sudah ditutup hanya dapat dibaca.')
        # ADR-11 butir 4: tanpa DPJP aktif, episode tidak boleh masuk langkah klinis.
        # S13: pengecualian Poli Bedah — perawat boleh mengisi Lapis 1 (langkah 1-6)
        # sebelum DPJP ditetapkan; penugasan ganda tetap ditolak.
        if step is not None and boleh_tanpa_dpjp(visit, step, user=user):
            dpjp_tunggal(visit)
        else:
            episode_dpjp(visit)

def authorize_visit(visit, user, *, write=False, workflow=None, service_line=None, step=None):
    line = resolve_service_line(visit, workflow, service_line)
    if line in poli_registry.rajal_service_lines():
        return _authorize_rajal_visit(visit, user, write=write, workflow=workflow, step=step)
    profile = getattr(user, 'profile', None)
    if not user.is_authenticated or profile is None:
        raise PermissionDenied('Profil pengguna diperlukan.')
    modules = profile.get_allowed_patient_modules()
    if not user.is_superuser and 'igd' not in modules and not (not write and workflow and workflow.status == 'FINAL' and 'riwayat' in modules):
        raise PermissionDenied('Akses modul IGD diperlukan.')
    scope = get_unit_scope(profile)
    historical_units = {workflow.origin_unit_id} if workflow else set()
    if workflow and workflow.status == 'FINAL':
        historical_units.add(visit.unit_kerja_id)
    origin_access = workflow is not None and (scope is None or any(u.pk in historical_units for u in scope))
    if not can_read_kunjungan(visit, profile) and not (origin_access and not write):
        raise PermissionDenied('Kunjungan di luar lingkup unit Anda.')
    if write and (profile.profesi not in CLINICAL_PROFESSIONS or profile.role == 'ASESOR'):
        raise PermissionDenied('Penyimpanan klinis memerlukan profesi klinis yang berwenang.')
    if write and visit.jenis_kunjungan != 'IGD':
        raise PermissionDenied('Episode IGD yang sudah ditransfer hanya dapat dibaca.')
    if write and visit.status in ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL'):
        raise PermissionDenied('Episode yang sudah ditutup hanya dapat dibaca.')


def get_visit(pk, user, *, write=False, lock=False, service_line=None, step=None):
    qs = KunjunganPasien.objects.select_for_update() if lock else KunjunganPasien.objects.all()
    visit = get_object_or_404(qs, pk=pk)
    workflow = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
    line = resolve_service_line(visit, workflow, service_line)
    if line in poli_registry.rajal_service_lines():
        require_rajal_poli_episode(visit, line)
    elif visit.jenis_kunjungan != 'IGD' and workflow is None:
        raise PermissionDenied('Alur ini hanya untuk episode IGD.')
    authorize_visit(visit, user, write=write, workflow=workflow, service_line=line, step=step)
    return visit, workflow


@transaction.atomic
def save_step(pk, user, step, payload, version, *, service_line=None):
    visit, workflow = get_visit(pk, user, write=True, lock=True, service_line=service_line,
                                step=step)
    if resolve_service_line(visit, workflow, service_line) in poli_registry.rajal_service_lines():
        return _save_rajal_step(visit, workflow, user, step, payload, version)
    if step not in STEPS or set(payload) - set(STEPS[step][1]) - ({'ai_ticket', 'component_modes', 'component_tickets'} if step == 8 else set()) - {'observed_at','corrects_id'}:
        raise WorkflowValidation({'__all__': ['Field tidak dimiliki langkah ini.']})
    if 'observed_at' in payload and step not in (4, 10):
        raise WorkflowValidation({'observed_at': ['Waktu pengukuran hanya untuk langkah TTV.']})
    correction = None
    if payload.get('corrects_id'):
        from django.forms import IntegerField
        from django.core.exceptions import ValidationError
        try:
            correction_id = IntegerField(min_value=1).clean(payload['corrects_id'])
        except ValidationError as exc:
            raise WorkflowValidation({'corrects_id':exc.messages}) from exc
        if step not in (4,10) or workflow is None or not any(name in payload for name in VITAL_FIELDS):
            raise WorkflowValidation({'corrects_id':['Koreksi memerlukan pengukuran pada episode dan fase yang sama.']})
        correction = workflow.observations.filter(pk=correction_id,phase='INITIAL' if step == 4 else 'EVALUATION').first()
        if correction is None:
            raise WorkflowValidation({'corrects_id':['Observasi sumber tidak ditemukan pada episode/fase ini.']})
    if workflow is not None and workflow.status == 'FINAL':
        raise WorkflowConflict('Asesmen sudah final; gunakan addendum.')
    try:
        expected = int(version)
    except (TypeError, ValueError) as exc:
        raise WorkflowConflict('Nomor versi tidak valid.') from exc
    if expected != (workflow.version if workflow else 0):
        raise WorkflowConflict('Konflik versi: muat ulang draft terbaru sebelum menyimpan.')
    if not payload and STEPS[step][1]:
        raise WorkflowValidation({'__all__': ['Tidak ada perubahan untuk disimpan.']})
    provenance = None
    if step == 8:
        if 'diagnosa_masuk' in payload and visit.diagnoses.exists() and payload['diagnosa_masuk'] != visit.diagnosa_masuk:
            raise WorkflowValidation({'diagnosa_masuk': ['Gunakan daftar diagnosis terstruktur untuk mengubah diagnosis medis.']})
        from .igd_planning import validate_planning
        payload, provenance = validate_planning(visit,user,payload,expected)
    if 'penjamin' in payload and payload['penjamin'] != visit.penjamin:
        raise WorkflowValidation({'penjamin': ['Koreksi penjamin melalui admisi dan tinjau ulang tarif terlebih dahulu.']})
    fields = STEPS[step][1]
    merged = {}
    form = form_for_step(step, instance=visit)
    for name in fields:
        merged[name] = form.fields[name].prepare_value(getattr(visit, name))
    merged.update({name: value for name, value in payload.items() if name in fields})
    form = form_for_step(step, instance=visit, data=merged)
    if not form.is_valid():
        raise WorkflowValidation(form.errors.get_json_data())
    observed_at = correction.observed_at if correction else timezone.now()
    if 'observed_at' in payload:
        from django.forms import DateTimeField
        from django.core.exceptions import ValidationError
        try:
            observed_at = DateTimeField().clean(payload['observed_at'])
        except ValidationError as exc:
            raise WorkflowValidation({'observed_at': exc.messages}) from exc
        if observed_at is None or observed_at > timezone.now():
            raise WorkflowValidation({'observed_at': ['Waktu pengukuran tidak boleh kosong atau di masa depan.']})
    if workflow is None:
        workflow = IgdAssessmentWorkflow.objects.create(kunjungan=visit, origin_unit=visit.unit_kerja)
    changed = [name for name in payload if name in fields]
    if step == 6 and 'secondary_survey_detail' in payload:
        for name in ('secondary_survey_detail','fisik_head_to_toe'):
            if name not in changed:
                changed.append(name)
    if step in (4,10) and any(name in payload for name in ('gcs_e','gcs_v','gcs_m')) and all(form.cleaned_data.get(name) is not None for name in ('gcs_e','gcs_v','gcs_m')):
        visit.ttv_gcs = form.cleaned_data['ttv_gcs']
        if 'ttv_gcs' not in changed:
            changed.append('ttv_gcs')
    if provenance is not None:
        visit.diagnosis_provenance = provenance
        changed.append('diagnosis_provenance')
    if step == 5:
        for source, derived in [('skrining_jatuh_detail', ('skrining_jatuh_skor','skrining_jatuh_grade','metode_risiko_jatuh')), ('skrining_gizi_detail', ('skrining_gizi_mst',))]:
            if payload.get(source):
                for name in derived:
                    setattr(visit, name, form.cleaned_data[name])
                    if name not in changed:
                        changed.append(name)
    latest = workflow.observations.order_by('-observed_at', '-pk').first()
    observation_values = {name: form.cleaned_data[name] for name in changed if name in VITAL_FIELDS}
    if step in (4, 10) and observation_values:
        phase = 'INITIAL' if step == 4 else 'EVALUATION'
        previous = correction or workflow.observations.filter(phase=phase).order_by('-observed_at','-pk').first()
        IgdVitalObservation.objects.create(
            workflow=workflow, phase=phase, corrects=correction,
            observed_at=observed_at, recorded_by=user, data={**(previous.data if previous else {}), **observation_values},
        )
        if latest and latest.observed_at > observed_at:
            changed = [name for name in changed if name not in VITAL_FIELDS]
    if changed:
        visit.save(update_fields=changed)
    workflow.version += 1
    workflow.last_step = step
    workflow.updated_by = user
    workflow.signatures = {}
    workflow.save(update_fields=['version', 'last_step', 'updated_by', 'updated_at', 'signatures'])
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name='IgdAssessmentWorkflow',
                            object_repr=f'Workflow #{workflow.pk}',
                            detail=f'Draft langkah {step}; versi {workflow.version}; field: {", ".join(sorted(payload))}')
    return workflow

def _expand_group_keys(payload):
    """Ubah kunci bertitik menjadi dict bersarang sebelum validasi.

    Formulir merender sub-field ``group`` sebagai ``fisik_kardio.murmur_derajat``
    karena HTML tidak punya objek bersarang. Skema tetap menerima bentuk dict
    (``{'fisik_kardio': {'murmur_derajat': '2/6'}}``), jadi kedua bentuk masuk
    lewat jalur yang sama dan hanya ada satu aturan validasi.
    """
    expanded = {}
    for name, value in payload.items():
        if isinstance(name, str) and '.' in name:
            parent, child = name.split('.', 1)
            bucket = expanded.get(parent)
            if not isinstance(bucket, dict):
                bucket = {}
                expanded[parent] = bucket
            bucket[child] = value
        elif isinstance(value, dict) and isinstance(expanded.get(name), dict):
            expanded[name] = {**expanded[name], **value}
        else:
            expanded[name] = value
    return expanded

def _isi_saja(nilai):
    """Kelompok isian tanpa anak yang kosong; ``None`` bila tidak ada isinya."""
    if isinstance(nilai, dict):
        return {k: v for k, v in nilai.items() if v not in (None, '', [], {})}
    return nilai or None


def _pisah_galat_peran_lain(spec, role, payload, galat):
    """Pisahkan galat lintas-field menjadi ``(penahan, peringatan)``.

    Berlaku pada setiap langkah Bedah: isian milik peran lain yang tidak dikirim tidak boleh
    menahan simpan peran ini, pesannya diteruskan sebagai peringatan. Tanda tangan dan
    finalisasi hanya memeriksa ulang aturan Langkah 10.
    """
    from .poli_rbac import peran_pesan

    pemilik = {}
    for field in spec.fields:
        pemilik[field.name] = (field.roles, field.name, field.label)
        for child in field.children:
            pemilik[child.name] = (field.roles, field.name, child.label)
    penahan, peringatan = {}, []
    for nama, pesan in galat.items():
        roles, induk, label = pemilik.get(nama, (None, nama, nama))
        if not roles or role in roles or induk in payload:
            penahan[nama] = pesan
            continue
        judul = 'Disposisi' if nama.startswith('disposisi') else label or nama
        peringatan.extend(f'{judul} perlu ditinjau {peran_pesan(roles)}: {teks}' for teks in pesan)
    return penahan, peringatan


def _save_rajal_step(visit, workflow, user, step, payload, version):
    """Simpan satu langkah RAJAL_JANTUNG ke ``draft_payload`` (ADR-9).

    Satu-satunya kolom ``KunjunganPasien`` yang ikut ditulis adalah
    ``red_flag_kardio``/``red_flag_at`` (F2.5): keduanya di-query per baris
    antrean dan untuk agregat door-to-ECG, sehingga tidak dapat tinggal di JSON.
    Nilai langkah lain tidak menyentuh kolom model.
    """
    poli = poli_registry.by_unit_code(visit.unit_kerja.code)
    spec = poli.steps.get(step)
    if spec is None:
        raise WorkflowValidation({'__all__': ['Langkah tidak valid.']})
    if not isinstance(payload, dict):
        raise WorkflowValidation({'__all__': ['Payload langkah harus objek.']})
    payload = _expand_group_keys(payload)
    if set(payload) - set(spec.field_names):
        raise WorkflowValidation({'__all__': ['Field tidak dimiliki langkah ini.']})
    role = authorize_step(user, visit, step, 'fill')
    # K1: isian rencana pindah ke Langkah 9, kewenangan menulisnya tetap DPJP.
    # Matriks langkah hanya menjaga langkah, bukan field, jadi field ber-roles
    # diperiksa di sini sebelum nilai apa pun disimpan.
    if any(field.roles for field in spec.fields):
        from django.core.exceptions import PermissionDenied as _PermissionDenied

        for field in spec.fields:
            if not field.roles or role in field.roles:
                continue
            if field.name in payload or any(
                    child.name in payload for child in field.children):
                if field.roles == frozenset({'DPJP'}):
                    raise _PermissionDenied(
                        f'Isian {field.label or field.name} hanya dapat diubah DPJP.')
                from .poli_rbac import peran_pesan
                raise _PermissionDenied(
                    f'Isian {field.label or field.name} hanya dapat diubah '
                    f'{peran_pesan(field.roles)}.')
    if workflow is not None and workflow.status == 'FINAL':
        raise WorkflowConflict('Asesmen sudah final; gunakan addendum.')
    try:
        expected = int(version)
    except (TypeError, ValueError) as exc:
        raise WorkflowConflict('Nomor versi tidak valid.') from exc
    if expected != (workflow.version if workflow else 0):
        raise WorkflowConflict('Konflik versi: muat ulang draft terbaru sebelum menyimpan.')
    asuhan_terbuang = False
    if step == 9 and poli.service_line == 'RAJAL_BEDAH':
        # Asuhan diisi di Langkah 8: isian asuhan lama Langkah 9 tidak menerima nilai baru,
        # apa pun yang dikirim. Yang tersimpan dipertahankan oleh ``merge``.
        from .asuhan_bedah import ISIAN_ASUHAN_LAMA
        lama = ((workflow.draft_payload or {}).get('9') or {}) if workflow else {}
        asuhan_terbuang = any(
            _isi_saja(payload.get(nama)) not in (None, {}, _isi_saja(lama.get(nama)))
            for nama in ISIAN_ASUHAN_LAMA if nama != 'sumber_isian')
        payload = {nama: nilai for nama, nilai in payload.items()
                   if nama not in ISIAN_ASUHAN_LAMA}
    if not payload and spec.fields:
        raise WorkflowValidation({'__all__': ['Tidak ada perubahan untuk disimpan.']})
    cleaned, errors = spec.validate(payload)
    if errors:
        raise WorkflowValidation(errors)
    previous_step = ((workflow.draft_payload if workflow else {}) or {}).get(str(step)) or {}
    new_step = spec.merge(previous_step, payload, cleaned)
    # Aturan lintas-field milik poli (alergi, disposisi, antikoagulan, ...)
    # diperiksa terhadap draft gabungan: isian boleh dikirim bertahap.
    rule_errors = poli.validate_step(step, new_step, draft=(workflow.draft_payload if workflow else {}))
    peringatan = []
    if rule_errors and poli.service_line == 'RAJAL_BEDAH':
        rule_errors, peringatan = _pisah_galat_peran_lain(spec, role, payload, rule_errors)
    if rule_errors:
        raise WorkflowValidation(rule_errors)
    # F5.7: matriks S8-L1-01 menyebut tiga mode, tetapi penyedia AI baru F9.
    # Menerima nilai AI lalu menyimpannya diam-diam akan membuat provenance
    # berbohong, jadi ditolak dengan sebab yang eksplisit.
    from pasien.workflow_schemas import INPUT_MODE_UNAVAILABLE
    if cleaned.get('input_mode') in INPUT_MODE_UNAVAILABLE:
        if poli.service_line != 'RAJAL_BEDAH':
            raise WorkflowValidation({
                'input_mode': [
                    'Bantuan AI belum tersedia pada rilis ini (dijadwalkan F9); '
                    'pilih Manual atau Master.'
                ],
            })
        from klinis.services.ai_poli import ai_poli_aktif
        # Poli Bedah punya penyedia. Nilai yang sudah tersimpan tetap diterima saat AI dimatikan,
        # supaya simpan ulang formulir tidak tertahan.
        if not (ai_poli_aktif() or previous_step.get('input_mode') == cleaned['input_mode']):
            raise WorkflowValidation({'input_mode': [
                'Bantuan AI belum diaktifkan administrator; pilih Manual atau Master.']})
    if workflow is None:
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=visit, origin_unit=visit.unit_kerja,
            service_line=poli.service_line, schema_key=poli.schema_key,
        )
    draft = dict(workflow.draft_payload or {})
    # Bedah: simpan yang tidak mengubah isi langkah tidak menaikkan versi dan tidak
    # membatalkan tanda tangan. Efek samping di bawah tetap jalan (mis. ulang booking kontrol).
    berubah = (poli.service_line != 'RAJAL_BEDAH' or not workflow.version
               or new_step != previous_step)
    draft[str(step)] = new_step
    if berubah:
        workflow.draft_payload = draft
        workflow.version += 1
        workflow.last_step = step
        workflow.updated_by = user
        workflow.signatures = {}
        workflow.save(update_fields=['draft_payload', 'version', 'last_step', 'updated_by',
                                     'updated_at', 'signatures'])
    if asuhan_terbuang:
        peringatan.append(
            'Asuhan diisi di Langkah 8; isian asuhan di halaman ini tidak disimpan')
    workflow.peringatan = peringatan
    workflow.berubah = berubah
    if step == 2 and poli.red_flag_field in payload:
        # Kunci dikirim walau nilainya dikosongkan: ``StepField.clean`` membuang
        # nilai kosong dari ``cleaned``, sehingga memakai ``cleaned`` saja membuat
        # red flag tidak pernah bisa dicabut.
        _sync_red_flag(visit, cleaned.get(poli.red_flag_field) or '', poli)
    if step == 3:
        # S3-L2-06: alergi yang tercatat ikut ke master pasien supaya badge
        # merah di header dan antrean membaca sumber yang sama. Hanya saat
        # isian alergi berubah pada penyimpanan ini.
        from .poli_allergy import allergy_changed, record_step3_allergy
        if allergy_changed(previous_step, draft['3']):
            record_step3_allergy(visit, draft['3'], user)
    if step == 9 and cleaned.get('jadwal_kontrol'):
        # F5.6: menyimpan jarak kontrol menerbitkan e-SKDP dengan skema nomor
        # yang sudah dipakai dasbor rawat jalan (lihat pasien/services/skdp.py).
        from .skdp import apply_jadwal_kontrol
        apply_jadwal_kontrol(
            visit, cleaned['jadwal_kontrol'],
            diagnosa=(
                (draft.get('8') or {}).get('diagnosa_utama')
                or visit.diagnosa_masuk
            ),
            terapi=cleaned.get('rencana_terapi') or '',
        )
    if step == 9 and poli.service_line == 'RAJAL_BEDAH' and (
            'jadwal_kontrol_bedah' in payload or 'tanggal_kontrol_manual' in payload):
        # Kunci diuji pada ``payload``: ``cleaned`` membuang nilai kosong sehingga
        # rencana yang dikosongkan tidak akan pernah membatalkan booking.
        _terbitkan_skdp_bedah(visit, draft, user)
    if not berubah:
        return workflow
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name='IgdAssessmentWorkflow',
                            object_repr=f'Workflow #{workflow.pk}',
                            detail=f'Draft rajal langkah {step}; versi {workflow.version}; field: {", ".join(sorted(cleaned))}')
    return workflow


def _terbitkan_skdp_bedah(visit, draft, user):
    """Terbitkan e-SKDP dari jadwal kontrol Langkah 9 Poli Bedah (pola sama dengan Jantung),
    lalu selaraskan booking kontrolnya; kapasitas penuh tidak menggagalkan penyimpanan."""
    from datetime import date

    from .skdp import apply_jadwal_kontrol
    from pasien.schemas_bedah import KONTROL_TANGGAL_MANUAL

    langkah9 = draft.get('9') or {}
    kode = langkah9.get('jadwal_kontrol_bedah')
    if not kode:
        from .kontrol_slot import booking_dari_rencana
        booking_dari_rencana(visit, user, None)
        return
    manual = None
    if kode == KONTROL_TANGGAL_MANUAL:
        manual = date.fromisoformat(langkah9['tanggal_kontrol_manual'])
    _record, tanggal_kontrol = apply_jadwal_kontrol(
        visit, kode,
        diagnosa=(draft.get('8') or {}).get('diagnosa_utama') or visit.diagnosa_masuk,
        terapi=langkah9.get('rencana_terapi') or '',
        tanggal_manual=manual,
    )
    from .kontrol_slot import booking_dari_rencana
    booking_dari_rencana(visit, user, tanggal_kontrol)

def _sync_red_flag(visit, code, poli=None):
    """Turunkan kolom ``red_flag_*`` dari langkah 2.

    ``red_flag_at`` hanya diisi saat red flag pemicu door-to-ECG dipilih
    (matriks §7). Memilih ulang red flag pemicu pada episode yang sudah punya
    stempel **tidak** menggeser jam: door-to-ECG mengukur skrining pertama,
    bukan penyuntingan terakhir. Mengganti ke red flag non-pemicu menghapus
    stempel, karena tidak ada lagi indikator yang harus dihitung.
    """
    poli = poli or poli_registry.by_unit_code(visit.unit_kerja.code)
    changed = []
    if visit.red_flag_kardio != code:
        visit.red_flag_kardio = code
        changed.append('red_flag_kardio')
    if code in poli.red_flag_pemicu():
        if visit.red_flag_at is None:
            visit.red_flag_at = timezone.now()
            changed.append('red_flag_at')
    elif visit.red_flag_at is not None:
        visit.red_flag_at = None
        changed.append('red_flag_at')
    if changed:
        visit.save(update_fields=changed)


def legacy_workflow_guard(view):
    @wraps(view)
    def guarded(request, *args, **kwargs):
        mutation = request.method not in ('GET', 'HEAD', 'OPTIONS') or view.__name__ == 'igd_asesmen_copy_prev'
        pk = kwargs.get('pk', kwargs.get('kunjungan_pk', kwargs.get('kunjungan_id')))
        if request.user.is_authenticated and pk and view.__name__ in ('cetak_resume_igd','cetak_asesmen_medis_igd','asesmen_detail'):
            if IgdAssessmentWorkflow.objects.filter(kunjungan_id=pk,status='FINAL').exists():
                from django.shortcuts import redirect
                get_visit(pk,request.user)
                return redirect('pasien:igd_workflow_resume',pk=pk)
        if not mutation or pk is None or not request.user.is_authenticated:
            return view(request, *args, **kwargs)
        with transaction.atomic():
            visit = KunjunganPasien.objects.select_for_update().filter(pk=pk).first()
            workflow = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first() if visit else None
            from django.conf import settings
            if visit and visit.jenis_kunjungan=='IGD' and getattr(settings,'IGD_PROFESSIONAL_CARE_ENABLED',False) and view.__name__ in {'cppt_tambah','igd_cppt_quick_add','igd_eksekusi_tindakan'}:
                authorize_visit(visit,request.user,workflow=workflow)
                return JsonResponse({'success':False,'error':'Gunakan pelaksanaan dan CPPT profesional yang tervalidasi.'},status=409)
            if workflow:
                # F6.1 (ADR-3): pengecualian F1.9 sudah dicabut. Sejak CPPT
                # profesional tersedia untuk RAJAL_JANTUNG, penulis lama
                # (`cppt_tambah`, `rajal_soap_simpan`) ditutup 409 agar catatan
                # rajal tidak bercabang antara status LEGACY dan SIGNED.
                if workflow.service_line in poli_registry.rajal_service_lines() and visit.jenis_kunjungan == 'RAJAL':
                    authorize_visit(visit, request.user, workflow=workflow)
                    if view.__name__ in ('cppt_tambah', 'rajal_soap_simpan'):
                        return JsonResponse({'success': False, 'error': 'CPPT POLI-JANTUNG wajib melalui jalur CPPT profesional (create/save/sign) yang tervalidasi.'}, status=409)
                    if view.__name__ in ('order_penunjang_buat', 'order_lab_create'):
                        return JsonResponse({'success': False, 'error': 'Order penunjang POLI-JANTUNG wajib melalui jalur penunjang berversi.'}, status=409)
                later_care = {'cppt_tambah','order_penunjang_buat','order_lab_create','discharge_proses','kunjungan_disposisi','asesmen_lampiran_upload'}
                if workflow.status == 'FINAL' and visit.jenis_kunjungan in ('RANAP','RAJAL') and view.__name__ in later_care:
                    profile = getattr(request.user,'profile',None)
                    module = 'ranap' if visit.jenis_kunjungan == 'RANAP' else 'rajal'
                    if not profile or profile.profesi not in CLINICAL_PROFESSIONS or profile.role == 'ASESOR' or not can_read_kunjungan(visit,profile):
                        raise PermissionDenied('Perawatan lanjutan memerlukan profesi dan lingkup unit tujuan.')
                    if not request.user.is_superuser and module not in profile.get_allowed_patient_modules():
                        raise PermissionDenied('Akses modul layanan tujuan diperlukan.')
                    return view(request,*args,**kwargs)
                authorize_visit(visit, request.user, workflow=workflow)
                return JsonResponse({'success': False, 'error': 'Episode ini dikelola alur IGD. Gunakan draft berversi atau addendum untuk rekam final.'}, status=409)
            return view(request, *args, **kwargs)
    return guarded
