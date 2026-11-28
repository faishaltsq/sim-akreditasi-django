"""View asesmen POLI-JANTUNG (F1.6).

Route baru, mesin yang sama: ``get_visit``/``save_step``/``perform_action``
dipakai ulang dengan ``service_line='RAJAL_JANTUNG'``. Tidak ada satu pun view
IGD yang disentuh.

Flag rilis diperiksa **eksplisit** lewat ``POLI_JANTUNG_WORKFLOW_ENABLED``
(ADR-8). ``require_rollout()`` tidak dipakai karena hanya membaca
``IGD_WORKFLOW_ENABLED`` ketika episode belum punya workflow.
"""
import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .services.igd_assessment_workflow import (
    RAJAL_JANTUNG_SERVICE_LINE, WorkflowConflict, WorkflowValidation, get_visit, save_step,
)
from .services.poli_rbac import (
    DPJP, FILL_ROLES, PERAWAT, ROLE_LABELS, authorize_step, resolve_role,
)
from .workflow_schemas import RAJAL_JANTUNG_STEPS

CLOSED_VISIT_STATUSES = ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL')


def require_poli_rollout():
    if not getattr(settings, 'POLI_JANTUNG_WORKFLOW_ENABLED', False):
        raise Http404


def _step_or_bad_request(raw, workflow):
    try:
        step = int(raw if raw is not None else (workflow.last_step if workflow else 1))
    except (TypeError, ValueError):
        return None
    return step if step in RAJAL_JANTUNG_STEPS else None


@login_required
@require_GET
@never_cache
def poli_workflow(request, pk):
    require_poli_rollout()
    visit, workflow = get_visit(pk, request.user, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    step = _step_or_bad_request(request.GET.get('step'), workflow)
    if step is None:
        return HttpResponseBadRequest('Langkah tidak valid.')
    authorize_step(request.user, visit, step, 'read')
    role = resolve_role(request.user, visit)
    spec = RAJAL_JANTUNG_STEPS[step]
    values = (workflow.draft_payload or {}).get(str(step), {}) if workflow else {}
    layer_mode = _layer_mode(request, role)
    clinical = _clinical_context(visit, workflow, values)
    can_fill = (
        role in FILL_ROLES[step]
        and (workflow is None or workflow.status != 'FINAL')
        and visit.status not in CLOSED_VISIT_STATUSES
    )
    return render(request, 'pasien/poli_workflow.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'dpjp_display': _dpjp_display(visit, workflow),
        **_igd_transfer_context(request.user, visit, role),
        'workflow': workflow,
        'version': workflow.version if workflow else 0,
        'steps': [
            {'number': number, 'title': RAJAL_JANTUNG_STEPS[number].title,
             'current': number == step,
             'filled': bool((workflow.draft_payload or {}).get(str(number))) if workflow else False}
            for number in sorted(RAJAL_JANTUNG_STEPS)
        ],
        'step': step,
        'step_title': spec.title,
        'fields': [_field_view(item, values) for item in spec.fields],
        'fields_l1': _with_derived(
            [_field_view(item, values) for item in spec.fields if item.layer == 1], clinical),
        'fields_l2': _with_derived(
            [_field_view(item, values) for item in spec.fields if item.layer == 2], clinical),
        # Nilai Lapis 2 yang sudah terisi tetap terbaca saat mode "Lapis 1":
        # melipat fieldset tidak boleh menyembunyikan data yang sudah ada.
        'layer2_filled': _layer2_filled(spec, values),
        'can_fill': can_fill,
        'can_finalize': (
            role == DPJP
            and (workflow is None or workflow.status != 'FINAL')
            and visit.status not in CLOSED_VISIT_STATUSES
        ),
        'readonly': not can_fill,
        'role_label': ROLE_LABELS.get(role, 'Tanpa peran asesmen'),
        'is_final': bool(workflow and workflow.status == 'FINAL'),
        'missing_sections': _missing_step_numbers(visit, workflow),
        'layer_mode': layer_mode,
        'layer_modes': [{'value': 'L1', 'label': 'Lapis 1'},
                        {'value': 'L12', 'label': 'Lapis 1 + 2'}],
        'step_total': len(RAJAL_JANTUNG_STEPS),
        'next_step': step + 1 if step + 1 in RAJAL_JANTUNG_STEPS else None,
        'rollout_enabled': settings.POLI_JANTUNG_WORKFLOW_ENABLED,
        'clinical': clinical,
        **_step8_context(request, visit, workflow, step, values),
        **_step9_context(request, visit, workflow, step),
        **_step10_context(visit, workflow, step),
        'can_addendum': bool(
            workflow and workflow.status == 'FINAL' and role == DPJP
        ),
    })

def _igd_transfer_context(user, visit, role):
    """Keadaan tombol transfer cito di banner red flag."""
    from .services.poli_transfer import TRANSFER_ROLES, active_transfer

    transfer = active_transfer(visit)
    profile = getattr(user, 'profile', None)
    return {
        'igd_transfer': transfer,
        'can_transfer_igd': (
            transfer is None and role in TRANSFER_ROLES
            and visit.status not in CLOSED_VISIT_STATUSES
        ),
        # Tautan dasbor IGD hanya untuk akun yang memang boleh membukanya.
        'can_open_igd': bool(
            user.is_superuser
            or (profile and 'igd' in profile.get_allowed_patient_modules())),
    }


@login_required
@require_POST
@never_cache
def poli_transfer_igd(request, pk):
    """Daftarkan pasien poli ber-red-flag ke antrean IGD, lalu kembali ke modul."""
    require_poli_rollout()
    from .services.poli_transfer import transfer_to_igd

    back = f'{reverse("pasien:poli_workflow", args=[pk])}?step=2'
    try:
        igd, created = transfer_to_igd(pk, request.user)
    except WorkflowValidation as exc:
        messages.error(request, ' '.join(
            message for rows in exc.errors.values() for message in rows))
        return redirect(back)
    if created:
        messages.success(request, f'Pasien masuk antrean IGD nomor {igd.nomor_antrean}.')
    else:
        messages.info(request, f'Pasien sudah ada di antrean IGD nomor {igd.nomor_antrean}.')
    return redirect(back)


def _dpjp_display(visit, workflow=None):
    """Nama DPJP episode untuk header identitas (SKP 1).

    Dibaca dari penugasan, bukan string ``visit.dpjp``. Episode final menyebut
    DPJP yang memegangnya saat difinalisasi, bukan penugasan hari ini.
    Penugasan ganda tidak dipilih diam-diam: semuanya disebut.
    """
    from django.utils import timezone

    from .services.poli_rbac import active_dpjp_assignments

    on = None
    if workflow and workflow.status == 'FINAL' and workflow.finalized_at:
        on = timezone.localdate(workflow.finalized_at)
    names = []
    for row in active_dpjp_assignments(visit, on=on).select_related('doctor__profile'):
        profile = getattr(row.doctor, 'profile', None)
        names.append(
            getattr(profile, 'full_name', '')
            or row.doctor.get_full_name() or row.doctor.username)
    if not names:
        return 'Belum ditetapkan'
    if len(names) > 1:
        return f'{", ".join(names)} (penugasan ganda, perlu diperbaiki)'
    return names[0]


def _layer_mode(request, role):
    """Mode tampilan Lapis: ``L1`` (isian cepat) atau ``L12`` (mendalam).

    Default mengikuti peran menurut matriks: perawat memulai dari Lapis 1,
    DPJP dari Lapis 1 + 2. ``?lapis=`` menang supaya pilihan pengguna bertahan
    saat berpindah langkah.
    """
    raw = (request.GET.get('lapis') or '').upper()
    if raw in ('1', 'L1'):
        return 'L1'
    if raw in ('12', 'L12', '2'):
        return 'L12'
    return 'L1' if role == PERAWAT else 'L12'


def _layer2_filled(spec, values):
    """``[{'label','text'}]`` nilai Lapis 2 yang sudah terisi.

    Dipakai mode "Lapis 1" supaya isian mendalam yang sudah ada tetap terbaca
    sebagai teks (bukan hilang bersama fieldset yang dilipat).
    """
    out = []
    for item in spec.fields:
        if item.layer != 2:
            continue
        text = _readable(item, values.get(item.name))
        if text:
            out.append({'label': item.label or item.name, 'text': text})
    return out


def _readable(item, value):
    """Satu nilai tersimpan sebagai teks: label anak dan label pilihan, bukan kode."""
    from pasien.workflow_schemas import STEP_LABELS

    if value in (None, '', [], {}):
        return ''
    if item.kind == 'group' and isinstance(value, dict):
        parts = []
        for child in item.children:
            text = _readable(child, value.get(child.name))
            if text:
                parts.append(f'{child.label}: {text}')
        return '; '.join(parts)
    labels = STEP_LABELS.get(item.name, {})
    if isinstance(value, list):
        return ', '.join(
            str(part.get('label', '')) if isinstance(part, dict) else labels.get(part, part)
            for part in value
        )
    if item.kind == 'number':
        return _angka(value)
    if item.kind == 'select':
        text = labels.get(value, str(value))
        if value in item.legacy_choices and value not in item.choices:
            text = f'{text} (kode lama)'
        return text
    return str(value)


def _missing_step_numbers(visit, workflow):
    """``[{'number','title'}]`` untuk langkah yang belum terisi.

    Kunci internal (``step_3``) tidak pernah dirender: pengguna membaca nomor
    dan judul langkah, bukan nama variabel.
    """
    from .services.igd_finalization import missing_sections
    if workflow is None:
        # Episode tanpa draft: belum ada satu pun langkah yang terisi, dan
        # daftar kosong akan terbaca sebagai "sudah lengkap".
        return [{'number': number, 'title': RAJAL_JANTUNG_STEPS[number].title}
                for number in sorted(RAJAL_JANTUNG_STEPS)]
    numbers = []
    for key in missing_sections(visit, workflow):
        _, _, raw = str(key).partition('_')
        try:
            numbers.append(int(raw))
        except (TypeError, ValueError):
            continue
    seen, out = set(), []
    for number in sorted(numbers):
        if number in seen or number not in RAJAL_JANTUNG_STEPS:
            continue
        seen.add(number)
        out.append({'number': number, 'title': RAJAL_JANTUNG_STEPS[number].title})
    return out


def _step8_context(request, visit, workflow, step, values):
    """Data Langkah 8/9: toolbar, diagnosis, GDMT, resep draf, edukasi, SKDP.

    Semua daftar berasal dari matriks (``workflow_schemas``) atau katalog
    (``pasien.services.gdmt``); tidak ada nama obat atau pilihan yang dikarang
    di view.
    """
    from pasien.services.gdmt import adjustment_choices, empty_gdmt_groups, gdmt_panel
    from pasien.workflow_schemas import INPUT_MODE_CHOICES, INPUT_MODE_LABELS, INPUT_MODE_UNAVAILABLE

    diagnoses = list(
        visit.diagnoses.filter(active=True).order_by('pk')
    ) if step == 8 else []
    draft_rx = None
    if step == 8:
        draft_rx = (
            visit.resep_list
            .filter(status='DRAFT', dokter_peresep=request.user)
            .prefetch_related('items')
            .order_by('-pk')
            .first()
        )
    from akreditasi.models import UnitKerja
    from pasien.models import PharmacyServiceGrant

    serving_units = (
        UnitKerja.objects
        .filter(pk__in=PharmacyServiceGrant.objects.values('unit_id'))
        .order_by('name')
        if step == 8 else UnitKerja.objects.none()
    )
    return {
        # F5.7: toolbar dipakai Langkah 8 dan 9; mode AI ditandai tidak tersedia.
        'input_modes': [
            {
                'value': code,
                'label': INPUT_MODE_LABELS[code],
                'available': code not in INPUT_MODE_UNAVAILABLE,
            }
            for code in INPUT_MODE_CHOICES
        ],
        'input_mode_value': values.get('input_mode', ''),
        'show_toolbar': step in (8, 9),
        'step8': step == 8,
        # F5.1: diagnosis primer/sekunder dari DiagnosisKunjungan (bukan model baru).
        'diagnoses': diagnoses,
        'has_primary': any(row.is_primary for row in diagnoses),
        'primary_diagnosis': next((row for row in diagnoses if row.is_primary), None),
        # F5.4: panel GDMT — kelompok tanpa produk katalog tampil eksplisit.
        'gdmt_groups': gdmt_panel() if step == 8 else [],
        'gdmt_empty_groups': empty_gdmt_groups() if step == 8 else [],
        'gdmt_adjustments': adjustment_choices() if step == 8 else [],
        # F5.3/F5.4: draf resep dokter ini untuk episode ini.
        'draft_prescription': draft_rx,
        'serving_units': serving_units,
        'prescription_lines': [
            {
                'product_id': item.product_id,
                'nama': item.nama_obat,
                'dosis': item.dosis,
                'aturan_pakai': item.aturan_pakai,
                'jumlah': item.jumlah,
                'regimen': item.regimen or {},
            }
            for item in (draft_rx.items.all() if draft_rx else [])
        ],
        # F5.5/F5.6: bukti edukasi dan surat kontrol yang sudah terbit.
        'edukasi_codes': values.get('edukasi') or [],
        'edukasi_penerima': values.get('edukasi_penerima') or '',
        'skdp': getattr(visit, 'discharge', None),
    }

def _field_view(item, values):
    """Satu field untuk template: kode pilihan + label yang terbaca manusia."""
    from pasien.workflow_schemas import STEP_LABELS

    labels = STEP_LABELS.get(item.name, {})
    value = values.get(item.name, '')
    view = {
        'name': item.name, 'kind': item.kind, 'label': item.label or item.name,
        'choices': [{'value': code, 'label': labels.get(code, code)} for code in item.choices],
        'minimum': item.minimum, 'maximum': item.maximum,
        'value': value,
        'layer': item.layer,
        'legacy': item.legacy,
        'show_min': item.show_min,
        'show_source': item.show_source,
        'decimal': item.decimal,
    }
    if item.kind == 'select' and value and value in item.legacy_choices and value not in item.choices:
        # Kode lama yang tersimpan tetap menjadi opsi terpilih dan TIDAK
        # disabled: opsi disabled tidak terkirim, sehingga menyimpan ulang
        # akan menghapus kodenya tanpa disadari.
        view['choices'].append({'value': value, 'label': f'{labels.get(value, value)} (kode lama)'})
    # Field warisan hanya tampil bila draf sudah memuat nilainya.
    view['hidden'] = bool(item.legacy and value in ('', None, [], {}))
    if item.show_min is not None:
        # S4-L2-03: ambang dibaca dari nilai sumber pada draft yang sama, jadi
        # server dan JS memakai aturan yang sama (JS hanya mempercepat).
        source = values.get(item.show_source)
        try:
            open_now = int(source) >= item.show_min
        except (TypeError, ValueError):
            open_now = False
        # Teks yang sudah ditulis tetap terlihat: isi yang tersembunyi akan
        # ikut tersimpan dan ditandatangani tanpa dibaca.
        view['show_hidden'] = not open_now and not value
    if item.kind == 'multiselect':
        selected = value if isinstance(value, list) else []
        view['selected'] = selected
        view['choices'] = [
            {'value': code, 'label': labels.get(code, code), 'checked': code in selected}
            for code in item.choices
        ]
    elif item.kind == 'group':
        # Sub-field dirender sebagai ``<induk>.<anak>``; layanan menyatukannya
        # kembali menjadi dict sebelum validasi.
        group_values = value if isinstance(value, dict) else {}
        rules = {rule.name: rule for rule in item.conditional}
        children = []
        for child in item.children:
            child_view = _field_view(child, group_values) | {'name': f'{item.name}.{child.name}'}
            rule = rules.get(child.name)
            if rule is not None:
                # AMBIGU-17(b): teks bebas hanya tampil untuk satu nilai pemicu.
                child_view['show_when'] = f'{item.name}.{rule.trigger}'
                child_view['show_value'] = rule.trigger_value
                child_view['visible'] = group_values.get(rule.trigger) == rule.trigger_value
            children.append(child_view)
        view['children'] = children
    elif item.kind == 'markers':
        view.update(_markers_view(value))
    return view


def _markers_view(value):
    """Penanda anatomi: JSON tersimpan apa adanya plus baris berlabel."""
    from pasien.anatomy_markers import KARDIO_KINDS, KIND_LABELS, SIDE_LABELS

    markers = value if isinstance(value, list) else []
    return {
        'value': markers,
        'json': json.dumps(markers) if markers else '',
        'rows': [
            {
                'number': number,
                'label': marker.get('label', ''),
                'kind_label': KIND_LABELS.get(marker.get('kind'), marker.get('kind')),
                'side_label': SIDE_LABELS.get(marker.get('side'), marker.get('side')),
            }
            for number, marker in enumerate(markers, start=1)
        ],
        'kind_options': [{'value': code, 'label': KIND_LABELS[code]} for code in KARDIO_KINDS],
        'kind_labels': json.dumps(KIND_LABELS),
        'side_labels': json.dumps(SIDE_LABELS),
    }


def _clinical_context(visit, workflow, values):
    """Nilai turunan yang ditampilkan bersama draft (F2.2–F2.6, ADR-6).

    TTV dan skrining dihitung dari ``draft_payload`` langkah yang sedang dibuka
    (``values``), bukan dari kolom model: jalur rajal tidak menyimpan TTV ke
    ``KunjunganPasien``. Berat badan (Langkah 4) dan riwayat (Langkah 3) selalu
    dibaca dari draft langkahnya sendiri karena panel tampil di semua langkah.
    """
    from pasien.models import (
        hitung_imt, hitung_map, imt_kategori, indeks_brinkman, map_kategori, ttv_alerts,
    )
    from pasien.clinical_thresholds import hipertensi_threshold_source
    from pasien.forms_igd_workflow import MORSE_SEDANG_MIN, MORSE_TINGGI_MIN, MST_BERISIKO_MIN
    from pasien.services.pregnancy_safety import PREGNANCY_CONTRA_CLASSES, pregnancy_status
    from pasien.workflow_schemas import STEP_LABELS

    sistole, diastole = values.get('ttv_sistole'), values.get('ttv_diastole')
    berat, tinggi = values.get('berat_badan'), values.get('tinggi_badan')
    imt = hitung_imt(berat, tinggi)
    morse = values.get('skrining_jatuh_skor')
    mst = values.get('skrining_gizi_mst')
    # F3: nilai langkah 3 ditampilkan di panel untuk semua langkah, bukan hanya
    # saat langkah 3 dibuka — peringatan kehamilan harus terlihat saat menulis.
    step3 = ((workflow.draft_payload or {}).get('3') or {}) if workflow else {}
    kehamilan = pregnancy_status(visit)
    delta_bb, delta_bb_text = _delta_bb(visit, workflow)
    clinical = {
        'delta_bb': delta_bb,
        'delta_bb_text': delta_bb_text,
        'map_value': hitung_map(sistole, diastole),
        'map_kategori': map_kategori(sistole, diastole),
        # ADR-14: ambang hipertensi berasal dari konfigurasi, jadi sumbernya
        # wajib ikut tampil — bukan angka telanjang tanpa provenance.
        'map_kategori_source': hipertensi_threshold_source(),
        'imt': imt,
        'imt_kategori': imt_kategori(imt),
        'morse_grade': (
            '' if morse is None
            else 'TINGGI' if morse >= MORSE_TINGGI_MIN
            else 'SEDANG' if morse >= MORSE_SEDANG_MIN else 'RENDAH'
        ),
        'mst_score': mst,
        'mst_berisiko': None if mst is None else mst >= MST_BERISIKO_MIN,
        'alerts': ttv_alerts(
            sistole=sistole, diastole=diastole, nadi=values.get('ttv_nadi'),
            spo2=values.get('ttv_spo2'), skala_nyeri=values.get('ttv_skala_nyeri'),
        ),
        'red_flag_label': STEP_LABELS['red_flag_kardio'].get(visit.red_flag_kardio, ''),
        'door_to_ecg': visit.door_to_ecg_indicator(),
        # F3.2: indeks Brinkman sebagai angka mentah; klasifikasi masih
        # AMBIGU-03 sehingga tidak ada band yang ditampilkan.
        'brinkman': indeks_brinkman(
            step3.get('batang_per_hari'), step3.get('tahun_merokok'),
        ),
        'brinkman_komponen': (
            step3.get('batang_per_hari'), step3.get('tahun_merokok'),
        ),
        # F3.3: peringatan kontraindikasi — kelompoknya disebut apa adanya.
        'kehamilan_label': STEP_LABELS['status_kehamilan_menyusui'].get(kehamilan, ''),
        'kehamilan_kontraindikasi': list(PREGNANCY_CONTRA_CLASSES) if kehamilan else [],
        'kehamilan_status': kehamilan,
        # F3.4: rekonsiliasi obat rutin tampil di panel kanan.
        'kepatuhan_obat_label': STEP_LABELS['kepatuhan_obat'].get(step3.get('kepatuhan_obat') or '', ''),
        'obat_rutin_labels': [
            STEP_LABELS['obat_rutin'].get(code, code)
            for code in (step3.get('obat_rutin') or [])
        ],
        'obat_rutin_terakhir': step3.get('obat_rutin_terakhir') or '',
    }
    clinical['derived'] = _derived_texts(clinical)
    return clinical


BB_BELUM_DICATAT = 'Berat badan kunjungan ini belum dicatat'
BB_KUNJUNGAN_PERTAMA = 'Kunjungan jantung pertama, belum ada pembanding'
BB_TANPA_PEMBANDING = (
    'Belum ada pembanding: kunjungan jantung sebelumnya belum punya berat badan '
    'yang difinalisasi'
)


def _delta_bb(visit, workflow):
    """``(delta, teks)`` selisih BB; berat selalu dari draft Langkah 4.

    Tiga keadaan dibedakan: berat belum dicatat, tidak ada pembanding, dan
    selisih beserta tanggal kunjungan pembanding. Angka tidak pernah dikarang.
    """
    from .services.poli_weight import has_earlier_cardiac_visit, weight_delta

    step4 = ((workflow.draft_payload or {}).get('4') or {}) if workflow else {}
    berat = step4.get('berat_badan')
    if berat in (None, ''):
        return None, BB_BELUM_DICATAT
    delta = weight_delta(visit, berat)
    if delta:
        return delta, _delta_bb_text(delta)
    if has_earlier_cardiac_visit(visit):
        return None, BB_TANPA_PEMBANDING
    return None, BB_KUNJUNGAN_PERTAMA


def _delta_bb_text(delta):
    """``+2,5 kg dibanding 58 kg pada 14/11/2026`` (koma desimal)."""
    from django.utils import timezone

    value = delta['value']
    sign = '+' if value > 0 else ''
    teks = f'{sign}{value:.1f}'.replace('.', ',')
    previous = f"{delta['previous']:.1f}".replace('.', ',')
    if previous.endswith(',0'):
        previous = previous[:-2]
    tanggal = timezone.localtime(delta['previous_visit_at']).strftime('%d/%m/%Y')
    return f'{teks} kg dibanding {previous} kg pada {tanggal}'


MAP_KATEGORI_LABELS = {
    'NORMAL': 'Normal', 'HIPERTENSI': 'Hipertensi',
    'KRISIS': 'Krisis hipertensi', 'HIPOTENSI': 'Hipotensi',
}
IMT_KATEGORI_LABELS = {
    'UNDERWEIGHT': 'Berat badan kurang', 'NORMAL': 'Normal',
    'OVERWEIGHT': 'Berat badan berlebih', 'OBESITAS_I': 'Obesitas I',
    'OBESITAS_II': 'Obesitas II',
}
#: Field sumber -> (kunci nilai turunan, label, field yang memengaruhinya).
DERIVED_UNDER = {
    'ttv_diastole': ('map', 'MAP', 'ttv_sistole,ttv_diastole'),
    'berat_badan': ('delta_bb', 'Selisih BB', 'berat_badan'),
    'tinggi_badan': ('imt', 'IMT', 'berat_badan,tinggi_badan'),
    'tahun_merokok': ('brinkman', 'Indeks Brinkman', 'batang_per_hari,tahun_merokok'),
}


def _angka(value):
    """Angka berkoma desimal tanpa ``,0`` yang tidak bermakna."""
    text = str(value).replace('.', ',')
    return text[:-2] if text.endswith(',0') else text


def _derived_texts(clinical):
    """Teks nilai turunan untuk tampilan inline dan balasan simpan draft."""
    map_value, imt, brinkman = clinical['map_value'], clinical['imt'], clinical['brinkman']
    return {
        'map': (
            'belum dihitung, isi sistole dan diastole' if map_value is None
            else f'{_angka(map_value)} mmHg, {MAP_KATEGORI_LABELS[clinical["map_kategori"]]}'
        ),
        'imt': (
            'belum dihitung, isi berat dan tinggi badan' if imt is None
            else f'{_angka(imt)} kg/m², {IMT_KATEGORI_LABELS[clinical["imt_kategori"]]}'
        ),
        'delta_bb': clinical['delta_bb_text'],
        'brinkman': (
            'belum dihitung, isi batang/hari dan lama merokok' if brinkman is None
            else f'{_angka(brinkman)} (klasifikasi belum ditetapkan)'
        ),
    }


def _with_derived(fields, clinical):
    """Tempelkan nilai turunan tepat di bawah field sumbernya."""
    for view in fields:
        entry = DERIVED_UNDER.get(view['name'])
        if entry:
            key, label, sources = entry
            view['derived'] = {
                'key': key, 'label': label, 'sources': sources,
                'text': clinical['derived'][key],
            }
    return fields



@login_required
@require_POST
@never_cache
def poli_workflow_draft(request, pk, step):
    require_poli_rollout()
    if request.content_type != 'application/json':
        return JsonResponse({'success': False, 'error': 'Gunakan JSON.'}, status=400)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict) or not isinstance(data.get('fields'), dict) or 'version' not in data:
            raise ValueError('Payload harus berisi fields dan version.')
        if set(data) - {'fields', 'version'}:
            raise ValueError('Atribut payload tidak valid.')
        workflow = save_step(
            pk, request.user, step, data['fields'], data['version'],
            service_line=RAJAL_JANTUNG_SERVICE_LINE,
        )
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success': False, 'error': str(exc), 'fields': exc.errors}, status=400)
    except (ValueError, TypeError, UnicodeDecodeError):
        return JsonResponse({'success': False, 'error': 'Payload atau nilai field tidak valid.'}, status=400)
    saved = (workflow.draft_payload or {}).get(str(step), {})
    return JsonResponse({
        'success': True,
        'version': workflow.version,
        'values': saved,
        'derived': _clinical_context(workflow.kunjungan, workflow, saved)['derived'],
        'saved_at': workflow.updated_at.isoformat(),
        'step': workflow.last_step,
    })


@login_required
@require_POST
@never_cache
def poli_workflow_action(request, pk):
    require_poli_rollout()
    from .services.igd_actions import perform_action
    try:
        body = json.loads(request.body)
        if not isinstance(body, dict) or set(body) - {'operation', 'fields', 'version', 'request_id'}:
            raise ValueError('body')
        result = perform_action(
            pk, request.user, body.get('operation'), body.get('fields'), body.get('version'),
            body.get('request_id'), service_line=RAJAL_JANTUNG_SERVICE_LINE,
        )
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success': False, 'error': str(exc), 'fields': exc.errors}, status=400)
    except (ValueError, TypeError, UnicodeDecodeError):
        return JsonResponse({'success': False, 'error': 'Payload aksi tidak valid.'}, status=400)
    except ValidationError as exc:
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)
    except ObjectDoesNotExist:
        return JsonResponse({'success': False, 'error': 'Objek tidak ditemukan pada lingkup ini.'}, status=404)
    return JsonResponse({'success': True, **result})

@login_required
@require_GET
@never_cache
def poli_edukasi_pdf(request, pk):
    """Ekspor PDF bukti edukasi terstruktur Langkah 8 (F5.5).

    Otorisasi memakai jalur yang sama dengan asesmen (``get_visit`` +
    ``RAJAL_JANTUNG``) sehingga dokumen bukti tidak dapat diunduh oleh pengguna
    di luar lingkup episode.
    """
    require_poli_rollout()
    from django.http import HttpResponse
    from pasien.pdf_utils import generate_edukasi_kardio_pdf

    visit, _workflow = get_visit(pk, request.user, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    response = HttpResponse(generate_edukasi_kardio_pdf(pk), content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename=Edukasi_Kardio_{visit.no_kunjungan}.pdf'
    )
    return response

@login_required
@require_GET
@never_cache
def poli_edukasi_cetak(request, pk):
    """Halaman cetak bukti edukasi; isi identik dengan PDF (satu pembangun)."""
    require_poli_rollout()
    from .services.edukasi_kardio import edukasi_proof

    visit, workflow = get_visit(pk, request.user, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    return render(request, 'pasien/cetak_edukasi_kardio.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'proof': edukasi_proof(visit, workflow),
    })


# ── F6.6/F6.7/F6.8: tindakan poli, void beralasan, unggahan panel kanan ───────

@login_required
@require_POST
@never_cache
def poli_tindakan_tambah(request, pk):
    """Tambah tindakan poliklinik (ICD-9-CM) ber-tarif penjamin + EP otomatis."""
    require_poli_rollout()
    from .asesmen_tindakan import tambah_tindakan_poli

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=RAJAL_JANTUNG_SERVICE_LINE)
    try:
        line = tambah_tindakan_poli(
            visit, request.user,
            kode=request.POST.get('kode', ''),
            pelaksana=request.POST.get('pelaksana', ''),
            quantity=request.POST.get('quantity') or '1',
            catatan=request.POST.get('catatan', ''),
        )
    except PermissionDenied as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=403)
    except (ValidationError, WorkflowConflict) as exc:
        message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
        return JsonResponse({'success': False, 'error': message}, status=400)
    return JsonResponse({
        'success': True,
        'line_id': line.pk,
        'kode': line.kode,
        'nama': line.nama,
        'tarif_acuan': str(line.tarif_acuan) if line.tarif_acuan is not None else None,
        'tarif_penjamin': line.tarif_penjamin,
        'billing_id': line.billing_item_id,
        'billing_amount': str(line.billing_item.harga_satuan) if line.billing_item_id else None,
        'ep_code': line.standard_item.code if line.standard_item_id else '',
        'ep_sub_standard': line.standard_item.sub_standard if line.standard_item_id else '',
    })


@login_required
@require_POST
@never_cache
def poli_tindakan_void(request, pk):
    """Batalkan tagihan tindakan beralasan; baris tagihan tidak dihapus."""
    require_poli_rollout()
    from uuid import UUID
    from .services.professional_billing import void_tindakan_poli

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=RAJAL_JANTUNG_SERVICE_LINE)
    try:
        line_id = int(request.POST.get('line_id', ''))
    except (TypeError, ValueError):
        return JsonResponse({'success': False, 'error': 'Baris tindakan tidak valid.'}, status=400)
    try:
        key = UUID(str(request.POST.get('request_id', '')))
    except (TypeError, ValueError):
        return JsonResponse({'success': False, 'error': 'ID permintaan tidak valid.'}, status=400)
    try:
        result = void_tindakan_poli(request.user, line_id, key, request.POST.get('reason', ''))
    except PermissionDenied as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=403)
    except (ValidationError, WorkflowConflict) as exc:
        message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
        return JsonResponse({'success': False, 'error': message}, status=400)
    return JsonResponse({'success': True, **result})


@login_required
@require_POST
@never_cache
def poli_lampiran_upload(request, pk):
    """Unggah dokumen pendukung panel kanan; batas/tipe sama dengan IGD."""
    require_poli_rollout()
    from .services.igd_attachments import store_attachment
    from .services.igd_assessment_workflow import WorkflowValidation

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=RAJAL_JANTUNG_SERVICE_LINE)
    data = {
        'jenis': request.POST.get('jenis', 'LAINNYA'),
        'filename': request.POST.get('filename', ''),
        'size': request.POST.get('size', ''),
        'sha256': request.POST.get('sha256', ''),
    }
    try:
        result = store_attachment(visit, workflow, request.user, data, request.FILES.get('file'))
    except WorkflowValidation as exc:
        return JsonResponse({'success': False, 'error': str(exc), 'fields': exc.errors}, status=400)
    except ValidationError as exc:
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'success': True, **result})


@login_required
@require_GET
@never_cache
def poli_consent_cetak(request, pk):
    """Formulir informed consent siap cetak, identitas pasien terisi otomatis."""
    require_poli_rollout()
    from .services.professional_presentation import right_panel_context

    visit, workflow = get_visit(pk, request.user, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    authorize_step(request.user, visit, 9, 'read')
    context = right_panel_context(visit, workflow)
    selected = request.GET.get('tindakan', '')
    actions = [row for row in context['consent_actions'] if str(row['id']) == selected]
    return render(request, 'pasien/poli_consent_cetak.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'patient': context['consent_patient'],
        'actions': actions or context['consent_actions'],
        'selected_action': actions[0] if actions else None,
    })


def _step9_context(request, visit, workflow, step):
    """Data Langkah 9 saja; langkah lain tidak membayar biaya query ini."""
    if step != 9:
        return {'step9': None}
    from .services.professional_presentation import step9_context

    return {'step9': step9_context(visit, workflow, request.user)}

# ── F7.3/F7.6: panel versi, addendum, bukti EP ───────────────────────────────

def _step10_context(visit, workflow, step):
    """Panel Langkah 10: revisi final, addendum, dan tautan bukti.

    Nilai yang tampil diambil dari revisi tersimpan, bukan dihitung ulang —
    panel versi/waktu harus menunjukkan keadaan yang benar-benar difinalisasi.
    """
    if step != 10:
        return {'step10': None}
    revisions = []
    latest = None
    if workflow is not None:
        revisions = list(workflow.revisions.order_by('-revision')[:5])
        latest = revisions[0] if revisions else None
    return {
        'step10': {
            'disposition': (workflow.draft_payload or {}).get('10', {}) if workflow else {},
            'revisions': revisions,
            'latest_revision': latest,
            'disposition_documents': _document_links(visit, workflow),
        },
    }

def _document_links(visit, workflow):
    """Dokumen yang sudah dapat dicetak untuk cabang disposisi episode ini.

    Semua route adalah route cetak yang sudah ada; tidak ada pencetak baru.
    """
    if workflow is None:
        return []
    branch = (workflow.draft_payload or {}).get('10', {}).get('disposisi')
    links = []
    if branch in ('PULANG', 'RUJUK_ANTAR_POLI', 'RUJUK_KELUAR') and hasattr(visit, 'discharge'):
        links.append({'label': 'Resume Rawat Jalan', 'route': 'pasien:resume_pdf'})
    if branch == 'PULANG':
        if getattr(visit.discharge, 'skdp_nomor', ''):
            links.append({'label': 'Surat Kontrol (SKDP)', 'route': 'pasien:cetak_skdp'})
        links.append({'label': 'Bukti Edukasi', 'route': 'pasien:poli_edukasi_pdf'})
    if branch == 'RAWAT_INAP':
        links.append({'label': 'Surat Pengantar Rawat Inap', 'route': 'pasien:cetak_spri'})
        links.append({'label': 'Persetujuan Rawat Inap', 'route': 'pasien:cetak_general_consent'})
    if visit.korelasi_ep.exists() or visit.tindakan_asesmen.exists():
        links.append({'label': 'Bukti Pelaksanaan EP (PDF)', 'route': 'pasien:poli_bukti_ep_pdf'})
    return links

@login_required
@require_GET
@never_cache
def poli_bukti_ep_pdf(request, pk):
    """F7.6 — ekspor PDF bukti EP per kunjungan (kode + status + catatan + waktu)."""
    require_poli_rollout()
    from django.http import HttpResponse
    from pasien.pdf_utils import generate_bukti_ep_pdf

    visit, _workflow = get_visit(pk, request.user, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    response = HttpResponse(generate_bukti_ep_pdf(pk), content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename=Bukti_EP_{visit.no_kunjungan}.pdf'
    )
    return response

@login_required
@require_GET
@never_cache
def poli_bukti_ep_cetak(request, pk):
    """Halaman cetak bukti EP; isi identik dengan PDF (satu sumber data)."""
    require_poli_rollout()
    from .services.ep_evidence import bukti_ep

    visit, workflow = get_visit(pk, request.user, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    return render(request, 'pasien/cetak_bukti_ep.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'workflow': workflow,
        'proof': bukti_ep(visit),
    })
