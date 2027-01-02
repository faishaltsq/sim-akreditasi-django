"""View asesmen POLI-JANTUNG (F1.6).

Route baru, mesin yang sama: ``get_visit``/``save_step``/``perform_action``
dipakai ulang dengan ``service_line='RAJAL_JANTUNG'``. Tidak ada satu pun view
IGD yang disentuh.

Flag rilis diperiksa **eksplisit** lewat ``POLI_JANTUNG_WORKFLOW_ENABLED``
(ADR-8). ``require_rollout()`` tidak dipakai karena hanya membaca
``IGD_WORKFLOW_ENABLED`` ketika episode belum punya workflow.
"""
import json
import logging
import re
import secrets
from functools import partial
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import poli_registry
from .services.igd_assessment_workflow import (
    WorkflowConflict, WorkflowValidation, get_visit, poli_for_pk, save_step,
)
from .services.poli_rbac import (
    DPJP, KASIR, PERAWAT, alasan_hanya_baca, authorize_step, bisa_finalisasi, fill_roles,
    label_peran, peran_pesan, resolve_role,
)

logger = logging.getLogger(__name__)

#: Kelompok panel asuhan Bedah -> nama field Langkah 9 pada skema.
_KELOMPOK_ASUHAN = {'keperawatan': 'asuhan_keperawatan', 'gizi': 'asuhan_gizi',
                    'farmasi': 'asuhan_farmasi'}
#: Field Langkah 9 Bedah yang dirender panel asuhan, bukan formulir umum.
PANEL_ASUHAN = frozenset((*_KELOMPOK_ASUHAN.values(), 'sumber_isian'))

CLOSED_VISIT_STATUSES = ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL')


def require_poli_rollout(pk=None):
    """404 bila flag poli kunjungan ``pk`` mati; tanpa ``pk``, bila tak satu poli pun aktif."""
    if pk is None:
        if not any(spec.enabled() for spec in poli_registry._REGISTRY):
            raise Http404
        return
    if not poli_for_pk(pk).enabled():
        raise Http404


def _step_or_bad_request(raw, workflow, steps):
    try:
        step = int(raw if raw is not None else (workflow.last_step if workflow else 1))
    except (TypeError, ValueError):
        return None
    return step if step in steps else None


def _idle_menit(poli):
    """Menit idle sebelum kunci layar; 0 (tanpa atribut) di luar Poli Bedah atau bila dimatikan."""
    if poli.service_line != 'RAJAL_BEDAH':
        return 0
    from akreditasi.system_models import SystemConfig

    return SystemConfig.get_solo().idle_lock_menit


#: Kunci sesi untuk draf lokal terenkripsi (Task 6.3).
DRAF_KUNCI_SESI = 'poli_draf_kunci'


def _draf_kunci(request, poli):
    """Kunci draf lokal per sesi; hanya Poli Bedah, dibuat saat halaman pertama dimuat.

    Batasan S11: draf lokal hanya melindungi data di peramban setelah logout atau
    sesi berakhir. Ia tidak melindungi dari skrip di halaman yang sama, karena
    kunci per sesi terlihat oleh JS halaman (kelas paparan sama dengan token CSRF).
    """
    if poli.service_line != 'RAJAL_BEDAH':
        return ''
    kunci = request.session.get(DRAF_KUNCI_SESI)
    if not kunci:
        kunci = secrets.token_urlsafe(32)
        request.session[DRAF_KUNCI_SESI] = kunci
    return kunci


@login_required
@require_POST
@never_cache
def poli_kunci_buka(request):
    """Verifikasi sandi pengguna sendiri untuk membuka kunci layar idle Poli Bedah.

    Batasan: kunci layar adalah layar privasi sisi klien, bukan batas keamanan
    server. Sesi Django tetap aktif dan nilai formulir tetap berada di DOM; view
    ini hanya memeriksa sandi (tanpa login ulang, tanpa mengubah sesi) dan tidak
    membuka data apa pun. Percobaan dibatasi 5 per 5 menit per pengguna.
    """
    if getattr(request.user, 'profile', None) is None:
        raise PermissionDenied('Profil pengguna tidak ditemukan.')
    from .services import throttle

    if not throttle.cek('poli-kunci', str(request.user.pk), limit=5, window_detik=300):
        response = JsonResponse({'ok': False}, status=429)
        response['Retry-After'] = '300'
        return response
    if request.user.check_password(request.POST.get('password', '')):
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False}, status=400)


@login_required
@require_GET
@never_cache
def poli_workflow(request, pk):
    require_poli_rollout(pk)
    poli = poli_for_pk(pk)
    steps_schema = poli.steps
    visit, workflow = get_visit(pk, request.user, service_line=poli.service_line)
    step = _step_or_bad_request(request.GET.get('step'), workflow, steps_schema)
    if step is None:
        return HttpResponseBadRequest('Langkah tidak valid.')
    authorize_step(request.user, visit, step, 'read')
    role = resolve_role(request.user, visit)
    spec = steps_schema[step]
    values = (workflow.draft_payload or {}).get(str(step), {}) if workflow else {}
    if step == 9:
        # K1: isian rencana kini di Langkah 9, draf Langkah 8 lama tetap terbaca.
        from .services.poli_rencana import nilai_rencana

        values = nilai_rencana(workflow.draft_payload) if workflow else {}
    lapis_maks = lapis_maksimum(poli, step)
    layer_mode = _layer_mode(request, role, lapis_maks, step)
    dipilih = _lapis_diminta(request.GET.get('lapis')) is not None
    tujuan = {n: _tautan_lapis(poli, layer_mode, lapis_maks, n, dipilih) for n in steps_schema}
    # Asuhan diisi di Langkah 8; formulir Langkah 9 tidak lagi memuat isiannya.
    dipanel = PANEL_ASUHAN if poli.service_line == 'RAJAL_BEDAH' and step == 9 else ()
    clinical = _clinical_context(visit, workflow, values)
    # Mode baca dijelaskan satu fungsi: banner, tombol simpan, finalisasi, dan
    # Langkah 9 membaca kalimat yang sama dengan yang ditegakkan server.
    from .services.poli_rbac import READONLY_TANPA_DPJP, alasan_hanya_baca

    alasan_baca = alasan_hanya_baca(request.user, visit, step, workflow)
    can_fill = not alasan_baca
    # Bedah: tanpa satu pun isian milik peran ini (metode input tidak dihitung), tidak ada Simpan.
    bisa_simpan = can_fill and (poli.service_line != 'RAJAL_BEDAH' or any(
        item.name != 'input_mode' and not item.tersembunyi
        and (not item.roles or role in item.roles) for item in spec.fields))
    fields_l1 = _with_derived(
        [_mark_locked(_field_view(item, values), item, role, poli) for item in spec.fields
         if item.layer == 1 and not item.tersembunyi and item.name not in dipanel], clinical)
    fields_l3 = _with_derived(
        [_mark_locked(_field_view(item, values), item, role, poli) for item in spec.fields
         if item.layer == 3 and not item.tersembunyi and item.name not in dipanel], clinical)
    fields_l2 = _with_derived(
        [_mark_locked(_field_view(item, values), item, role, poli) for item in spec.fields
         if item.layer == 2 and not item.tersembunyi and item.name not in dipanel], clinical)
    # Penutupan episode adalah Langkah 10, bukan langkah yang sedang dibuka: perawat yang boleh
    # mengisi Langkah 2 (atau 10 di Bedah) tetap tidak boleh finalisasi.
    can_finalize = bisa_finalisasi(request.user, visit, workflow)
    konteks_step8 = _step8_context(
        request, visit, workflow, step, values, poli.service_line == 'RAJAL_BEDAH')
    return render(request, 'pasien/poli_workflow.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'dpjp_display': _dpjp_display(visit, workflow),
        **_igd_transfer_context(request.user, visit, role),
        'idle_menit': _idle_menit(poli),
        'draf_kunci': _draf_kunci(request, poli),
        'workflow': workflow,
        'version': workflow.version if workflow else 0,
        'steps': [
            {'number': number, 'title': steps_schema[number].title,
             'current': number == step, **tujuan[number],
             'filled': bool((workflow.draft_payload or {}).get(str(number))) if workflow else False}
            for number in sorted(steps_schema)
        ],
        'step': step,
        'step_title': spec.title,
        'fields': [_field_view(item, values) for item in spec.fields if not item.tersembunyi],
        'fields_l1': fields_l1,
        'fields_l2': fields_l2,
        # Nilai Lapis 2 yang sudah terisi tetap terbaca saat mode "Lapis 1":
        # melipat fieldset tidak boleh menyembunyikan data yang sudah ada.
        'layer2_filled': _layer_filled(spec, values, 2, dipanel),
        'fields_l3': fields_l3,
        'layer3_filled': _layer_filled(spec, values, 3, dipanel),
        # Poli Bedah Langkah 7 sampai 10 memakai panel berlapis, bukan hanya isian.
        'sebut_tanpa_lapis2': not (poli.service_line == 'RAJAL_BEDAH' and step >= 7),
        'can_fill': can_fill,
        'bisa_simpan': bisa_simpan,
        'can_finalize': can_finalize,
        'readonly': not can_fill,
        'readonly_reason': alasan_baca,
        'readonly_antrean_url': (
            _antrean_rawat_jalan_url() if alasan_baca == READONLY_TANPA_DPJP else ''
        ),
        'role_label': label_peran(role, visit),
        # K1: menulis e-resep adalah kewenangan DPJP, bukan semua pengisi.
        'can_prescribe': can_fill and role == 'DPJP',
        'is_final': bool(workflow and workflow.status == 'FINAL'),
        'missing_sections': [{**item, **tujuan[item['number']]}
                             for item in _missing_step_numbers(visit, workflow, steps_schema)],
        'data_wajib_kurang': _data_wajib_kurang_context(workflow, poli),
        'layer_mode': layer_mode,
        'layer_modes': [
            {
                'value': mode,
                'label': (
                    'Lab Satuan (Lapis 1)' if mode == 'L1'
                    else 'Paket & Radiologi (Lapis 1 + 2)' if mode == 'L12'
                    else label
                ) if (step == 7 and poli.service_line == 'RAJAL_BEDAH') else label,
            }
            for mode, label in LAYER_MODES[:lapis_maks]
        ],
        # Angka lapis tertinggi yang tampil; dipakai penanda data-poli-layer di template.
        'lapis_aktif': len(layer_mode) - 1,
        'step_total': len(steps_schema),
        'next_step': step + 1 if step + 1 in steps_schema else None,
        'next_tujuan': tujuan.get(step + 1),
        'rollout_enabled': poli.enabled(),
        'poli': poli,
        'clinical': clinical,
        'step7': step == 7,
        'step7_bedah': step == 7 and poli.service_line == 'RAJAL_BEDAH',
        'ringkasan_tertutup': step == 7 and poli.service_line == 'RAJAL_BEDAH',
        # Task 11: layar order penunjang Lapis 1 dan Lapis 2.
        'penunjang': (
            _konteks_penunjang(request.user, visit, can_fill, request, workflow=workflow)
            if step == 7 else None
        ),
        **konteks_step8,
        **_mode_input_bedah(poli, step, values, bisa_simpan),
        **_bedah_context(poli, visit, workflow, step, role),
        **_asuhan_context(poli, step, values),
        **_kategori_context(request, poli, visit, workflow, step, role, can_fill, fields_l1),
        'acuan_bedah': _acuan_bedah(poli, step, request.user),
        'cek_rujukan': _cek_rujukan_context(poli, visit, role),
        **_step9_context(request, visit, workflow, step),
        **_step10_context(visit, workflow, step, poli, role=role),
        **_penutupan_bedah_context(
            poli, visit, workflow, step, values, can_finalize, fields_l1 + fields_l2),
        'registrasi': (
            _registrasi_context(visit, _dpjp_display(visit, workflow)) if spec.hidden_only else []
        ),
        'langkah_tanpa_isian': spec.hidden_only,
        'can_addendum': bool(
            workflow and workflow.status == 'FINAL' and role == DPJP
        ),
        # Di akhir: layar Langkah 8 Bedah membawa toolbar metode input sendiri.
        **_langkah8_bedah_context(
            request.user, poli, visit, workflow, step, values, role, fields_l1, fields_l3,
            bisa_simpan, konteks_step8),
    })


#: Isian Langkah 10 Bedah yang hanya tampil untuk cabang disposisinya.
_CABANG_DISPOSISI = {
    'disposisi_poli': ('RUJUK_ANTAR_POLI',),
    'disposisi_alasan': ('RUJUK_ANTAR_POLI', 'RUJUK_KELUAR'),
    'disposisi_rs_tujuan': ('RUJUK_KELUAR',),
    'disposisi_stabilisasi': ('RUJUK_KELUAR',),
}
_ISIAN_RINCIAN_INSIDEN = ('insiden_kronologi_bedah', 'insiden_tindak_lanjut_bedah')


def _penutupan_bedah_context(poli, visit, workflow, step, values, can_finalize, fields):
    """Data penutupan Poli Bedah; di Langkah 10 juga menandai isian cabang pada ``fields``."""
    final = bool(workflow and workflow.status == 'FINAL')
    if poli.service_line != 'RAJAL_BEDAH' or not (step == 10 or (can_finalize and not final)):
        return {}
    from .services import bedah_penutupan

    data = {} if final else bedah_penutupan.konteks_panel(visit, workflow)
    if step != 10:
        return {'penutupan': data}
    data.update(bedah_penutupan.konteks_langkah10(visit, workflow))
    insiden = values.get('insiden_mutu_bedah') not in (None, '', 'TIDAK_ADA')
    disposisi = values.get('disposisi_bedah')
    for view in fields:
        nama = view['name']
        if nama == 'disposisi_bedah':
            for pilihan in view['choices']:
                if pilihan['value'] not in data['boleh']:
                    pilihan['label'] = f"{pilihan['label']} (tidak sesuai)"
            continue
        if nama in _CABANG_DISPOSISI:
            view['bila'] = ' '.join(_CABANG_DISPOSISI[nama])
            aktif = disposisi in _CABANG_DISPOSISI[nama]
        elif nama in _ISIAN_RINCIAN_INSIDEN:
            view['bila'] = 'INSIDEN'
            aktif = insiden
        else:
            continue
        # Teks yang sudah tersimpan tetap terlihat, supaya tidak ditandatangani tanpa dibaca.
        view['tersembunyi'] = not aktif and not view['value']
    return {'penutupan': data}


def _mode_input_bedah(poli, step, values, bisa_simpan):
    """Toolbar Poli Bedah: Bantuan AI dapat dipilih bila administrator menyalakannya."""
    if poli.service_line != 'RAJAL_BEDAH' or step not in (8, 9):
        return {}
    from klinis.services.ai_poli import ai_poli_aktif
    from pasien.workflow_schemas import INPUT_MODE_CHOICES, INPUT_MODE_LABELS

    mode = [{'value': kode, 'label': INPUT_MODE_LABELS[kode], 'available': True}
            for kode in INPUT_MODE_CHOICES]
    if ai_poli_aktif():
        return {'input_modes': mode}
    hasil = {'input_modes': [m if m['value'] != 'AI' else {
        'value': 'AI', 'label': 'Bantuan AI', 'available': False,
        'keterangan': 'belum diaktifkan administrator',
        'judul': 'Bantuan AI belum diaktifkan administrator',
    } for m in mode]}
    # Formulir yang masih dapat disimpan mengirim Master, sama dengan yang ditampilkan.
    if bisa_simpan and values.get('input_mode') == 'AI':
        hasil['input_mode_value'] = 'MASTER'
    return hasil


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
    require_poli_rollout(pk)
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


LAYER_MODES = (('L1', 'Lapis 1'), ('L12', 'Lapis 1 + 2'), ('L123', 'Lapis 1 + 2 + 3'))


def lapis_maksimum(poli, step):
    """Jumlah lapis layar satu langkah: Poli Bedah Langkah 8 dan 9 tiga, lainnya dua."""
    return 3 if poli.service_line == 'RAJAL_BEDAH' and step in (8, 9) else 2


def _lapis_diminta(raw):
    """Jumlah lapis yang diminta ``?lapis=``, atau ``None`` bila kosong atau tidak dikenal."""
    return {'1': 1, '12': 2, '2': 2, '123': 3}.get((raw or '').upper().removeprefix('L'))


def lapis_dari_asal(request):
    """``&lapis=..&kategori=..`` pilihan pada halaman pengirim formulir, untuk redirect."""
    try:
        asal = parse_qs(urlsplit(request.META.get('HTTP_REFERER', '')).query)
    except ValueError:  # Referer rusak (mis. kurung siku tanpa pasangan) tidak membawa pilihan.
        return ''
    jumlah = _lapis_diminta(asal.get('lapis', [''])[0])
    kategori = asal.get('kategori', [''])[0]
    return ((f'&lapis={"123"[:jumlah]}' if jumlah else '')
            + (f'&kategori={kategori}' if kategori in dict(KATEGORI_RENCANA) else ''))


def _tautan_lapis(poli, mode, lapis_maks, tujuan, dipilih):
    """``lapis`` sebuah tautan langkah: mode "semua lapis" tetap berarti semua lapis
    di langkah tujuan, mode yang lebih rendah dibawa apa adanya.

    Poli Bedah tanpa pilihan pengguna: tautan tidak membawa ``lapis``, sehingga
    bawaan peran di langkah tujuan yang berlaku. ``lapis_maks`` (untuk
    JavaScript) juga hanya diisi pada Poli Bedah.
    """
    maks = lapis_maksimum(poli, tujuan)
    bedah = poli.service_line == 'RAJAL_BEDAH'
    lapis = LAYER_MODES[maks - 1][0] if len(mode) - 1 == lapis_maks else mode
    return {
        'lapis': lapis if dipilih or not bedah else '',
        'lapis_maks': maks if bedah else None,
    }


def _layer_mode(request, role, lapis_maks, step):
    """Mode tampilan Lapis: ``L1``, ``L12``, atau ``L123`` (kumulatif).

    Default mengikuti peran: DPJP dari mode tertinggi, perawat dari Lapis 1,
    peran lain dari Lapis 1 + 2. Pada langkah tiga lapis (Poli Bedah), Langkah 9
    terbuka penuh untuk semua peran dan perawat memulai Langkah 8 dari Lapis
    1 + 2. ``?lapis=`` menang supaya pilihan pengguna bertahan saat berpindah
    langkah.
    """
    jumlah = _lapis_diminta(request.GET.get('lapis'))
    if jumlah is None:
        if role == DPJP or (lapis_maks == 3 and step == 9):
            jumlah = lapis_maks
        elif role == PERAWAT and lapis_maks == 2:
            jumlah = 1
        else:
            jumlah = 2
    return LAYER_MODES[min(jumlah, lapis_maks) - 1][0]


def _layer_filled(spec, values, lapis, kecuali=()):
    """``[{'label','text'}]`` nilai satu lapis yang sudah terisi.

    Dipakai saat lapis itu dilipat, supaya isian yang sudah ada tetap terbaca
    sebagai teks (bukan hilang bersama fieldset yang dilipat).
    """
    out = []
    for item in spec.fields:
        if item.layer != lapis or item.tersembunyi or item.name in kecuali:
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


def _missing_step_numbers(visit, workflow, steps_schema):
    """``[{'number','title'}]`` untuk langkah yang belum terisi.

    Kunci internal (``step_3``) tidak pernah dirender: pengguna membaca nomor
    dan judul langkah, bukan nama variabel.
    """
    from .services.igd_finalization import missing_sections
    if workflow is None:
        # Episode tanpa draft: belum ada satu pun langkah yang terisi, dan
        # daftar kosong akan terbaca sebagai "sudah lengkap".
        return [{'number': number, 'title': steps_schema[number].title}
                for number in sorted(steps_schema)
                if not steps_schema[number].hidden_only]
    numbers = []
    for key in missing_sections(visit, workflow):
        _, _, raw = str(key).partition('_')
        try:
            numbers.append(int(raw))
        except (TypeError, ValueError):
            continue
    seen, out = set(), []
    for number in sorted(numbers):
        if number in seen or number not in steps_schema:
            continue
        seen.add(number)
        out.append({'number': number, 'title': steps_schema[number].title})
    return out


def _bedah_context(poli, visit, workflow, step, role):
    """Alur lanjutan, pintasan diagnosis, dan pemicu rencana Poli Bedah (Langkah 8 dan 9)."""
    if poli.service_line != 'RAJAL_BEDAH' or step not in (8, 9):
        return {'bedah': None}
    from pasien.schemas_bedah import LABELS
    from .services.poli_bedah_alur import (
        dokumen_pemicu, pemicu_alur, peringatan_antikoagulan,
    )
    from .services.poli_bedah_diagnosis import pintasan_diagnosis

    from .services import asuhan_bedah

    alur = pemicu_alur(workflow)
    return {'bedah': {
        'alur': alur,
        'idnt_kosong': asuhan_bedah.master_kosong('idnt') if step == 8 else None,
        'rencana_default_label': LABELS['rencana_tindak_lanjut_bedah'].get(alur['rencana_default'], ''),
        'pintasan': pintasan_diagnosis() if step == 8 else None,
        'antikoagulan': peringatan_antikoagulan(workflow) if step == 9 else None,
        'dokumen_pemicu': [
            {'label': item['label'], 'url': reverse(item['route'], args=[visit.pk])}
            for item in dokumen_pemicu(visit, workflow)
        ] if step == 9 else [],
        'hambatan_ke2': asuhan_bedah.hambatan_pasien(visit, workflow) if step == 9 else None,
        'ibs': _ibs_context(visit, alur) if step == 9 and 'form_ibs' in alur['aktif'] else None,
        # Panel tindakan selalu tampil di Langkah 9; klasifikasi menentukan isinya beserta sebabnya.
        'tindakan': _tindakan_context(visit, workflow) if step == 9 else None,
        'tagihan': _tagihan_context(visit, workflow, role) if step == 9 else None,
        'booking_kontrol': (
            visit.booking_kontrol.filter(status__in=('BOOKED', 'TANPA_SLOT')).first()
            if step == 9 else None
        ),
    }}




#: Profesi layar Langkah 8 Bedah: kode, pilihan dropdown, judul tab, judul panel, yang berwenang.
_PROFESI_LAYAR_8 = (
    ('PERAWAT', 'Perawat', 'Keperawatan',
     'Diagnosis & Rencana Asuhan Keperawatan (SDKI-SLKI-SIKI)', 'Perawat/Ners atau DPJP'),
    ('GIZI', 'Gizi', 'Gizi', 'Diagnosis Gizi (IDNT)',
     'Ahli Gizi (Nutrisionis/Dietisien) atau DPJP'),
    ('FARMASI', 'Apoteker', 'DRP (Obat)',
     'Masalah Terkait Obat / DRP (Drug-Related Problems)', 'Apoteker atau DPJP'),
    ('FISIOTERAPI', 'Fisioterapis', 'Fisioterapi', 'Diagnosis dan Rencana Fisioterapi',
     'Fisioterapis atau DPJP'),
    ('PSIKOLOGI', 'Psikologi', 'Psikologi', 'Masalah dan Rencana Psikologi',
     'Psikolog Klinis atau DPJP'),
    ('ROHANI', 'Rohaniawan', 'Rohaniawan', 'Masalah dan Rencana Kerohanian', 'Rohaniawan'),
)
#: Ranah diagnosis lama (DiagnosisKunjungan) yang tampil baca-saja pada panel profesinya.
_RANAH_PROFESI = {'KEPERAWATAN': 'PERAWAT', 'GIZI': 'GIZI', 'FARMASI': 'FARMASI',
                  'FISIOTERAPI': 'FISIOTERAPI', 'PSIKOLOGI': 'PSIKOLOGI', 'ROHANI': 'ROHANI'}
#: Bagian Langkah 9 (jangkar, label) yang dibuka tiap penanda alur ``URGENSI_ALUR['aktif']``.
_TAUTAN_ALUR = {
    'terapi_kontrol': (('poli-rx-heading', 'Terapi obat (e-Resep)'),
                       ('poli-skdp-heading', 'Jadwal kontrol (e-SKDP)')),
    'alur_tindakan_poli': (('poli-tindakan-bedah-heading', 'Tindakan bedah minor di poli'),),
    'form_ibs': (('poli-ibs-heading', 'Penjadwalan operasi (IBS)'),),
}


#: Formulir asuhan per profesi: (kunci, label, bentuk, master). Kunci yang sama dipakai skrip
#: untuk menyusun kiriman dan menempatkan galat; aturan isinya milik ``asuhan_ppa``.
_UMUM_ISIAN = (
    ('diagnosis', 'Masalah atau diagnosis', 'teks', ''),
    ('status', 'Status', 'pilih', ''),
    ('temuan', 'Temuan / asesmen', 'area', ''),
    ('tujuan', 'Tujuan', 'area', ''),
    ('intervensi', 'Intervensi', 'area', ''),
    ('evaluasi', 'Evaluasi', 'area', ''),
)
_ISIAN_ASUHAN = {
    'PERAWAT': (
        ('diagnosis', 'Diagnosis Keperawatan (SDKI)', 'ref', 'sdki'),
        ('status', 'Status diagnosis', 'pilih', ''),
        ('data_mayor', 'Data mayor (tanda dan gejala)', 'area', ''),
        ('data_minor', 'Data minor', 'area', ''),
        ('slki', 'Output / Luaran Keperawatan (SLKI)', 'ref', 'slki'),
        ('ekspektasi', 'Ekspektasi', 'pilih', ''),
        ('kriteria', 'Kriteria hasil', 'area', ''),
        ('target_waktu', 'Target waktu', 'teks', ''),
        ('siki', 'Intervensi Keperawatan (SIKI)', 'siki', 'siki'),
        ('fokus', 'Fokus asuhan (opsional)', 'area', ''),
    ),
    'GIZI': (
        ('diagnosis', 'Problem (IDNT)', 'ref', 'idnt'),
        ('status', 'Status', 'pilih', ''),
        ('etiologi', 'Etiologi', 'area', ''),
        ('tanda_gejala', 'Sign/Symptoms', 'area', ''),
        ('preskripsi', 'Preskripsi diet', 'area', ''),
        ('monitoring', 'Monitoring dan evaluasi', 'area', ''),
    ),
    'FARMASI': (
        ('masalah', 'Masalah terkait obat (DRP)', 'ref', 'drp_masalah'),
        ('penyebab', 'Penyebab', 'ref', 'drp_penyebab'),
        ('status', 'Status', 'pilih', ''),
        ('rencana', 'Rencana tindak lanjut', 'area', ''),
        ('catatan', 'Catatan', 'area', ''),
    ),
    'FISIOTERAPI': _UMUM_ISIAN, 'PSIKOLOGI': _UMUM_ISIAN, 'ROHANI': _UMUM_ISIAN,
}
_NAMA_MASTER = {'sdki': 'SDKI', 'slki': 'SLKI', 'siki': 'SIKI', 'idnt': 'IDNT',
                'drp_masalah': 'masalah DRP', 'drp_penyebab': 'penyebab DRP'}
_CONTOH_ISIAN = {
    'sdki': 'mis. Nyeri Akut, Gangguan Integritas Kulit/Jaringan, Ansietas Pra-Operasi, '
            'Risiko Infeksi, Risiko Perdarahan',
    'drp_masalah': 'mis. interaksi obat, duplikasi terapi, dosis tidak tepat',
}
_PETUNJUK_PROFESI = {
    'PERAWAT': 'Intervensi terhubung ke CPPT Perawat (SOAP) dan rencana tata laksana di Langkah 9. '
               'Metode Manual dengan master terisi: ketik kode.',
    'GIZI': 'Format PES; terhubung ke asuhan gizi / ADIME.',
    'FARMASI': 'Interaksi obat, duplikasi terapi, risiko perdarahan akibat antikoagulan atau '
               'antiplatelet, ketidaktepatan dosis atau alergi. Terhubung ke telaah farmasi / PKPO.',
}


#: Penanda isian wajib per profesi, mengikuti ``asuhan_ppa._bersihkan``.
_SALAH_SATU = '(wajib salah satu)'
_WAJIB_UMUM = dict.fromkeys(('diagnosis', 'temuan', 'intervensi'), '(wajib)')
_WAJIB_ASUHAN = {
    'PERAWAT': {**dict.fromkeys(('diagnosis', 'slki', 'ekspektasi'), '(wajib)'),
                'kriteria': _SALAH_SATU, 'target_waktu': _SALAH_SATU,
                'siki': '(wajib, minimal satu)'},
    'GIZI': dict.fromkeys(('diagnosis', 'etiologi', 'tanda_gejala'), '(wajib)'),
    'FARMASI': dict.fromkeys(('masalah', 'rencana'), '(wajib)'),
    'FISIOTERAPI': _WAJIB_UMUM, 'PSIKOLOGI': _WAJIB_UMUM, 'ROHANI': _WAJIB_UMUM,
}


def _isian_asuhan(profesi, master_kosong):
    """Butir formulir satu profesi untuk template."""
    from .asuhan_models import STATUS_ASUHAN
    from .services.asuhan_ppa import EKSPEKTASI_LABEL, JENIS_SIKI_LABEL

    pilihan = {
        'status': STATUS_ASUHAN,
        'ekspektasi': (('', 'Pilih ekspektasi'), *EKSPEKTASI_LABEL.items()),
        'siki': tuple(JENIS_SIKI_LABEL.items()),
    }
    return [{
        'kunci': kunci, 'label': label, 'widget': widget, 'master': master,
        'wajib': _WAJIB_ASUHAN[profesi].get(kunci, ''),
        'kosong': master_kosong.get(master, False), 'nama_master': _NAMA_MASTER.get(master, ''),
        'contoh': _CONTOH_ISIAN.get(master, ''), 'pilihan': pilihan.get(kunci, ()),
        'lebar': widget in ('area', 'siki', 'ref'),
    } for kunci, label, widget, master in _ISIAN_ASUHAN[profesi]]


def _kartu_asuhan(butir, belum):
    """Satu catatan asuhan untuk dibaca di layar, plus data formulir ubahnya."""
    from .asuhan_models import STATUS_ASUHAN
    from .services.asuhan_ppa import judul, rincian

    kartu = {
        **butir,
        'judul': judul(butir, belum),
        'status_label': dict(STATUS_ASUHAN).get(butir['status'], ''),
        'sumber_label': {'MANUAL': 'Manual', 'MASTER': 'Master', 'AI': 'Bantuan AI'}.get(
            butir['sumber'], butir['sumber']),
        'rincian': rincian(butir, belum),
    }
    if not butir['warisan']:
        kartu['data_id'] = f"l8-butir-data-{butir['pk']}"
        kartu['data'] = {k: butir[k] for k in
                         ('pk', 'versi', 'kode', 'nama', 'status', 'sumber', 'isi')}
    return kartu


#: Potongan yang dirender tepat di bawah isian Lapis 3 Langkah 8 Bedah.
_SISIPAN_LAPIS3 = {
    'klasifikasi_urgensi_bedah': 'pasien/_poli_bedah_langkah8_pemicu.html',
    'indikasi_klasifikasi': 'pasien/_poli_bedah_langkah8_indikasi.html',
}


def _stempel_langkah8(workflow):
    """Penyimpanan Langkah 8 terakhir yang membawa atribut medis atau klasifikasi (jejak audit).

    ``updated_by`` workflow berganti pada langkah mana pun, jadi tidak dapat dipakai.
    """
    from django.db.models import Q

    from akreditasi.models import AuditLog

    if workflow is None:
        return None
    bawa = Q()
    for nama in ('lateralitas_diagnosis', 'status_kepastian_diagnosis', 'klasifikasi_urgensi_bedah'):
        bawa |= Q(detail__contains=nama)
    return (AuditLog.objects
            .filter(bawa, model_name='IgdAssessmentWorkflow', object_repr=f'Workflow #{workflow.pk}',
                    detail__startswith='Draft rajal langkah 8;')
            .select_related('user').order_by('-timestamp', '-pk').first())


def _langkah8_bedah_context(user, poli, visit, workflow, step, values, role, fields_l1,
                            fields_l3, bisa_simpan, step8):
    """Layar Langkah 8 Poli Bedah: diagnosis medis, asuhan per profesi, dan klasifikasi."""
    if poli.service_line != 'RAJAL_BEDAH' or step != 8:
        return {'l8': None}
    from klinis.services.ai_poli import ai_poli_aktif, data_pengkajian

    from .schemas_bedah import URGENSI_ALUR
    from .services import asuhan_bedah, asuhan_ppa
    from .workflow_schemas import STEP_LABELS

    boleh = asuhan_ppa.profesi_boleh(user, visit, workflow)
    boleh_medis = step8['ranah_boleh_medis']
    catatan = asuhan_ppa.untuk_layar(visit, workflow)
    belum = asuhan_ppa.drp_belum_ditinjau()
    lama = step8['diagnoses']
    master_kosong = {j: asuhan_bedah.master_kosong(j) for j in asuhan_bedah.JENIS_MASTER}
    profesi_akun = asuhan_ppa.PROFESI_PERAN.get(role)
    daftar = [
        {'kode': kode, 'pilihan': pilihan, 'tab': tab, 'judul': judul, 'pengisi': pengisi,
         'bisa': kode in boleh, 'petunjuk': _PETUNJUK_PROFESI.get(kode, ''),
         'isian': _isian_asuhan(kode, master_kosong) if kode in boleh else [],
         'butir': [_kartu_asuhan(b, belum) for b in catatan.get(kode, [])],
         'tercatat': [d for d in lama if _RANAH_PROFESI.get(d.ranah) == kode]}
        for kode, pilihan, tab, judul, pengisi in _PROFESI_LAYAR_8]
    pilihan = [{'kode': 'DOKTER', 'pilihan': 'Dokter', 'pengisi': 'DPJP', 'bisa': boleh_medis},
               *daftar]
    awal = profesi_akun or 'DOKTER'
    label_klasifikasi = STEP_LABELS.get('klasifikasi_urgensi_bedah', {})
    tersimpan = values.get('klasifikasi_urgensi_bedah')
    tautan = []
    if tersimpan in URGENSI_ALUR:
        for penanda in URGENSI_ALUR[tersimpan]['aktif']:
            tautan += _TAUTAN_ALUR.get(penanda, ())
        tautan.append(('poli-cppt-heading', 'CPPT multiprofesi (SOAP)'))
    mode = values.get('input_mode')
    ai_aktif = ai_poli_aktif()
    isian = {item['name']: item for item in fields_l1}
    isian['diagnosa_utama'] = {
        **isian['diagnosa_utama'],
        'label': 'Diagnosis utama (uraian bebas; wajib untuk Diagnosis Lainnya)'}
    stempel = _stempel_langkah8(workflow)
    punya_atribut = values.get('lateralitas_diagnosis') or values.get('status_kepastian_diagnosis')
    return {'show_toolbar': False, 'l8': {
        'isian': isian,
        'isian_l3': [{**item, 'sisipan': _SISIPAN_LAPIS3.get(item['name'])} for item in fields_l3],
        'stempel_medis': stempel if punya_atribut else None,
        'stempel_klasifikasi': stempel if tersimpan else None,
        'pilihan': pilihan,
        'awal': next(p for p in pilihan if p['kode'] == awal),
        'tab_awal': profesi_akun or 'PERAWAT',
        'profesi': daftar,
        'ada_asuhan': any(p['butir'] for p in daftar),
        'boleh_medis': boleh_medis,
        'toolbar_mati': not (bisa_simpan or boleh_medis or boleh),
        'mode_awal': mode if mode in ('MANUAL', 'MASTER') or (mode == 'AI' and ai_aktif)
        else 'MASTER',
        'ai_mati': not ai_aktif,
        'data_pengkajian': data_pengkajian(workflow) if 'PERAWAT' in boleh else None,
        'utama': step8['primary_diagnosis'],
        'sekunder': [d for d in lama if d.ranah == 'MEDIS' and not d.is_primary],
        'klasifikasi': [
            {'label': label_klasifikasi.get(kode, kode), 'fokus': alur['fokus'],
             'tersimpan': kode == tersimpan}
            for kode, alur in URGENSI_ALUR.items()],
        'tautan': [{'jangkar': jangkar, 'label': label} for jangkar, label in tautan],
    }}


def _asuhan_context(poli, step, values):
    """Isian asuhan lama pada draf Langkah 9 Poli Bedah, hanya baca; ``None`` bila tidak ada."""
    if (poli.service_line != 'RAJAL_BEDAH' or step != 9
            or not any(values.get(nama) for nama in _KELOMPOK_ASUHAN.values())):
        return {'asuhan': None}
    from .services import asuhan_bedah

    ringkas = asuhan_bedah.ringkasan(values)
    return {'asuhan': {
        'sumber': ringkas['sumber'],
        **{kunci: ringkas[kunci] if any(ringkas[kunci].values()) else None
           for kunci in _KELOMPOK_ASUHAN},
    }}


#: Langkah 9 Poli Bedah Lapis 1: kategori rencana asuhan, urut dan teks dokumen.
KATEGORI_RENCANA = (
    ('tindak-lanjut', 'Rencana Tindak Lanjut Utama'),
    ('asuhan', 'Rencana Asuhan Keperawatan & PPA Pendamping (SDKI-SLKI-SIKI / ADIME / DRP)'),
    ('terapi', 'Terapi Farmakologis / E-Resep'),
    ('operasi', 'Penjadwalan Operasi (IBS)'),
    ('edukasi', 'Edukasi Pasien & Keluarga'),
    ('kontrol', 'Jadwal Kontrol & Penunjang Lanjutan'),
)
#: Isian formulir milik tiap kategori; isian lain (metode input, ringkasan) selalu tampil.
_ISIAN_KATEGORI = {
    'tindak-lanjut': ('rencana_tindak_lanjut_bedah',),
    'terapi': ('terapi_status_bedah', 'instruksi_penghentian_obat', 'rencana_terapi'),
    'edukasi': ('edukasi_topik_bedah', 'edukasi_metode_bedah', 'edukasi_teachback_bedah',
                'edukasi_penerima', 'edukasi_hubungan'),
    'kontrol': ('jadwal_kontrol_bedah', 'tanggal_kontrol_manual'),
}
#: Ringkasan asuhan Langkah 8: (judul, (profesi, anak judul), tampil walau kosong).
_RINGKASAN_LANGKAH9 = (
    ('Rencana Asuhan Keperawatan (SDKI-SLKI-SIKI)', (('PERAWAT', ''),), True),
    ('Sinkronisasi Gizi & Farmasi Klinis',
     (('GIZI', 'Preskripsi diet (ADIME)'), ('FARMASI', 'Penyelesaian masalah obat (DRP)')), True),
    ('PPA pendamping lain', (('FISIOTERAPI', 'Fisioterapi'), ('PSIKOLOGI', 'Psikologi'),
                             ('ROHANI', 'Rohaniawan')), False),
)


def _ringkasan_ppa_langkah9(user, visit, workflow):
    """Catatan asuhan Langkah 8 yang masih berjalan, untuk dibaca di Langkah 9."""
    from .services import asuhan_ppa

    aktif, teratasi = {}, 0
    belum = asuhan_ppa.drp_belum_ditinjau()
    for profesi, catatan in asuhan_ppa.untuk_layar(visit, workflow).items():
        # Asuhan lama draf Langkah 9 (``warisan``) punya bagian hanya bacanya sendiri.
        catatan = [b for b in catatan if not b['warisan']]
        teratasi += sum(b['status'] == 'TERATASI' for b in catatan)
        aktif[profesi] = [_kartu_asuhan(b, belum) for b in catatan if b['status'] != 'TERATASI']
    kelompok = []
    for judul, daftar, selalu in _RINGKASAN_LANGKAH9:
        butir = [{**kartu, 'anak_judul': anak}
                 for profesi, anak in daftar for kartu in aktif.get(profesi, [])]
        if butir or selalu:
            kelompok.append({'judul': judul, 'butir': butir})
    bisa = asuhan_ppa.profesi_boleh(user, visit, workflow)
    return {'kelompok': kelompok, 'teratasi': teratasi,
            'tautan': 'Ubah di Langkah 8' if bisa else 'Buka Langkah 8'}


def _kategori_context(request, poli, visit, workflow, step, role, can_fill, fields):
    """Langkah 9 Poli Bedah Lapis 1: satu kategori tampil, semua isian tetap di formulir."""
    if poli.service_line != 'RAJAL_BEDAH' or step != 9:
        return {'kategori': None}
    from .schemas_bedah import LABELS
    from .services.poli_bedah_alur import pemicu_alur

    alur = pemicu_alur(workflow)
    aktif = request.GET.get('kategori')
    if aktif not in dict(KATEGORI_RENCANA):
        aktif = 'tindak-lanjut' if role == DPJP else 'asuhan'
    operasi_terbuka = 'form_ibs' in alur['aktif']
    isian = {item['name']: item for item in fields}
    rencana = isian['rencana_tindak_lanjut_bedah']
    usulan = ''
    if can_fill and role == DPJP and not rencana['value'] and alur['rencana_default']:
        # Usulan di layar saja: tersimpan hanya bila DPJP menyimpan Langkah 9.
        rencana['value'] = alur['rencana_default']
        usulan = LABELS['rencana_tindak_lanjut_bedah'][alur['rencana_default']]
    terpetakan = {nama for milik in _ISIAN_KATEGORI.values() for nama in milik}
    return {'kategori': {
        'aktif': aktif,
        'pilihan': [
            {'kode': kode, 'label': label + (
                ' (tertutup)' if kode == 'operasi' and not operasi_terbuka else '')}
            for kode, label in KATEGORI_RENCANA],
        'isian': {kode.replace('-', '_'): [isian[n] for n in milik if n in isian]
                  for kode, milik in _ISIAN_KATEGORI.items()},
        'umum_awal': [item for item in fields if item['name'] == 'input_mode'],
        'umum_akhir': [item for item in fields
                       if item['name'] != 'input_mode' and item['name'] not in terpetakan],
        'usulan': usulan,
        'operasi_terbuka': operasi_terbuka,
        'klasifikasi': alur['label'],
        'ringkasan': _ringkasan_ppa_langkah9(request.user, visit, workflow),
    }}


def _acuan_bedah(poli, step, user):
    """Tautan acuan Triase Red Flags dan SOP Cito di Langkah 2 Bedah (hanya tautan)."""
    if poli.service_line != 'RAJAL_BEDAH' or step != 2:
        return []
    from akreditasi.pusat_berkas import acuan_langkah2_bedah, bisa_lihat
    return acuan_langkah2_bedah() if bisa_lihat(user) else []


def _tindakan_context(visit, workflow):
    """Panel tindakan poli bedah; isinya mengikuti klasifikasi kasus Langkah 8."""
    from .services.tindakan_poli import konteks_panel
    return konteks_panel(visit, workflow)


def _tagihan_context(visit, workflow, role):
    """Tagihan berjalan kunjungan (Langkah 9 Lapis 3); pasien BPJS juga mendapat estimasi INA-CBG."""
    from .services.tindakan_poli import tagihan_berjalan

    tagihan = tagihan_berjalan(visit, workflow)
    if visit.penjamin == 'BPJS':
        from .services.shadow_billing import estimasi_kunjungan

        # Aturan yang sama dengan Langkah 10: angka paket hanya untuk DPJP dan kasir/RM.
        lihat = role in (DPJP, KASIR)
        tagihan['bpjs'] = {'lihat': lihat, 'estimasi': estimasi_kunjungan(visit) if lihat else None}
    return tagihan


def _boleh_isi_langkah9(user, visit, workflow):
    """Matriks Langkah 9 untuk tulisan Poli Bedah: peran, status kunjungan, belum FINAL."""
    authorize_step(user, visit, 9, 'fill')
    sebab = alasan_hanya_baca(user, visit, 9, workflow)
    if sebab:
        raise PermissionDenied(sebab)


def _khusus_bedah(pk):
    require_poli_rollout(pk)
    if poli_for_pk(pk).service_line != 'RAJAL_BEDAH':
        raise Http404


def _ibs_context(visit, alur):
    """Form dan status penjadwalan operasi IBS (hanya untuk klasifikasi elektif atau cito)."""
    from pasien import ibs_models as m
    from pasien.models import GeneralConsentRawatInap
    from .forms_ibs import AsesmenPraBedahForm
    from .services.asesmen_pra_bedah import usulan_puasa_asesmen
    from .services.ibs import butir_daftar_periksa

    jadwal = visit.jadwal_operasi.filter(status='TERJADWAL').first()
    consent = {c.jenis: c for c in jadwal.consent.all()} if jadwal else {}
    asesmen = m.AsesmenPraBedah.objects.filter(jadwal=jadwal).first() if jadwal else None
    return {
        'jadwal': jadwal,
        'asesmen': asesmen,
        'form_asesmen': AsesmenPraBedahForm(instance=asesmen) if jadwal else None,
        'usulan_puasa': usulan_puasa_asesmen(asesmen) if asesmen else None,
        'butir': butir_daftar_periksa(jadwal) if jadwal else [],
        'terkunci': bool(jadwal and jadwal.daftar_periksa_final_at),
        'consent': consent,
        'jenis_consent': ([('BEDAH', 'Tindakan bedah')]
                          + ([('ANESTESI', 'Anestesi')] if jadwal and jadwal.anestesi != 'LOKAL' else []))
        if jadwal else [],
        'hubungan': GeneralConsentRawatInap.HUBUNGAN_CHOICES,
        'ttd_wajib': settings.POLI_CONSENT_TTD_WAJIB,
        'jenis_ok': m.JENIS_OK_CHOICES, 'sisi': m.SISI_CHOICES,
        'anestesi': m.ANESTESI_CHOICES, 'darah': m.DARAH_CHOICES,
        'kategori': m.KATEGORI_OPERASI_CHOICES,
        'urgensi_label': 'Cito' if alur['klasifikasi'] == 'OPERASI_CITO' else 'Elektif',
    }


@login_required
@require_GET
@never_cache
def poli_asuhan_master(request, pk):
    """Cari master IDNT atau DRP untuk panel asuhan Bedah; hanya baca, hak pengisi Langkah 9."""
    from .ibs_views import _kunjungan_bedah
    from .services import asuhan_bedah

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=False)
    authorize_step(request.user, visit, 9, 'fill')
    jenis = request.GET.get('jenis', '')
    if jenis not in asuhan_bedah.JENIS_MASTER:
        return JsonResponse({'error': 'Jenis master tidak dikenal.'}, status=400)
    baris, kosong = asuhan_bedah.cari_master(jenis, request.GET.get('q', ''))
    return JsonResponse({'hasil': baris, 'master_kosong': kosong})


def _tulis_asuhan(request, pk, wajib, pilihan, tulis):
    """Satu tulisan Poli Bedah di luar formulir langkah, dari badan JSON; galat dipetakan seperti draf.

    ``tulis`` mengembalikan baris asuhan, atau dict yang ikut pada jawaban.
    """
    from .models import KunjunganPasien

    require_poli_rollout(pk)
    if poli_for_pk(pk).service_line != 'RAJAL_BEDAH':
        raise Http404
    if request.content_type != 'application/json':
        return JsonResponse({'success': False, 'error': 'Gunakan JSON.'}, status=400)
    try:
        isi = json.loads(request.body)
        if not isinstance(isi, dict) or not wajib <= set(isi) <= wajib | pilihan:
            raise ValueError('Atribut payload tidak valid.')
        baris = tulis(get_object_or_404(KunjunganPasien, pk=pk), isi)
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success': False, 'error': str(exc), 'fields': exc.errors}, status=400)
    except PermissionDenied as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=403)
    except (ValueError, TypeError, UnicodeDecodeError):
        return JsonResponse({'success': False, 'error': 'Payload atau nilai field tidak valid.'},
                            status=400)
    tambahan = baris if isinstance(baris, dict) else {'pk': getattr(baris, 'pk', isi.get('pk'))}
    return JsonResponse({'success': True, **tambahan})


@login_required
@require_POST
@never_cache
def poli_asuhan_simpan(request, pk):
    """Buat atau ubah satu catatan asuhan; ubah wajib membawa ``versi`` yang dirender."""
    from .services import asuhan_ppa

    return _tulis_asuhan(
        request, pk, {'profesi', 'data'}, {'pk', 'versi'},
        lambda visit, isi: asuhan_ppa.simpan(
            visit, request.user, isi['profesi'], isi['data'], pk=isi.get('pk'),
            versi=isi.get('versi') or ''))


@login_required
@require_POST
@never_cache
def poli_asuhan_hapus(request, pk):
    """Tarik satu catatan asuhan dengan alasan; barisnya tetap tersimpan."""
    from .services import asuhan_ppa

    return _tulis_asuhan(
        request, pk, {'pk', 'alasan'}, {'versi'},
        lambda visit, isi: asuhan_ppa.hapus(
            visit, request.user, isi['pk'], isi['alasan'], versi=isi.get('versi') or ''))


@login_required
@require_GET
@never_cache
def poli_pratinjau_berkas(request, pk):
    """Pratinjau berkas "Regulasi & SOP" panel kanan Langkah 9 Poli Bedah; hanya baca, tanpa AI.

    Mencari hanya di kumpulan yang sama dengan panel (``regulasi_tertaut``), bukan semua berkas.
    """
    from django.db.models import Q

    from akreditasi import pusat_berkas as pb
    from .ibs_views import _kunjungan_bedah
    from .services.professional_presentation import regulasi_tertaut

    _kunjungan_bedah(request, pk, tulis=False)
    if not pb.bisa_lihat(request.user):
        raise PermissionDenied
    q = request.GET.get('q', '').strip()[:100]
    daftar = regulasi_tertaut()
    if 'id' in request.GET:
        # Hanya digit ASCII, maksimal 10 karakter; selain itu 400 dengan daftar kosong.
        if not re.fullmatch(r'[0-9]{1,10}', request.GET['id']):
            return JsonResponse({'error': 'Parameter id tidak valid.', 'hasil': []}, status=400)
        daftar = daftar.filter(pk=int(request.GET['id']))
    if q:
        daftar = daftar.filter(Q(requirement__title__icontains=q) | Q(file_name__icontains=q)
                               | Q(nomor_dokumen__icontains=q))
    anggaran = pb.anggaran_ringkasan()
    hasil = [{
        'id': f.pk,
        'nama': f.requirement.title,
        'nomor': f.nomor_dokumen,
        'berlaku_sampai': f.berlaku_sampai.isoformat() if f.berlaku_sampai else '',
        'ringkasan': pb.ringkasan_berkas(f, anggaran),
        'url_unduh': f.get_download_url if (f.file_url or f.file) else '',
    } for f in daftar[:8]]
    return JsonResponse({'hasil': hasil})


#: Nomor rujukan diketik manual; hanya alfanumerik 8 sampai 30 karakter. Nomor
#: ditempel ke jalur VClaim (``/Rujukan/Peserta/{nomor}``), jadi garis miring
#: dan karakter khusus tidak boleh sampai ke sana.
_POLA_NO_RUJUKAN = re.compile(r'[A-Za-z0-9]{8,30}')
_CEK_RUJUKAN_DIBATASI = 'Terlalu banyak pengecekan rujukan. Coba lagi satu menit lagi.'
_CEK_RUJUKAN_GALAT = 'Pengecekan rujukan ke BPJS belum berhasil. Coba lagi nanti atau periksa nomor secara manual.'


def _cek_rujukan_context(poli, visit, role):
    """Tombol Cek rujukan: hanya Poli Bedah, peran pengisi, dan mode BPJS aktif (predikat sama dengan APM)."""
    from .services import bpjs_vclaim

    if poli.service_line != 'RAJAL_BEDAH' or role not in fill_roles(9, visit):
        return None
    if not (bpjs_vclaim._is_live_mode() or bpjs_vclaim.simulation_allowed()):
        return None
    return {'url': reverse('pasien:poli_cek_rujukan', args=[visit.pk])}


def _json_cek(ok, pesan, data=None, status=200):
    return JsonResponse({'ok': ok, 'pesan': pesan, 'data': data}, status=status)


@login_required
@require_POST
@never_cache
def poli_cek_rujukan(request, pk):
    """Validasi nomor rujukan BPJS yang diketik manual; hasil hanya ditampilkan, tidak disimpan ke kunjungan."""
    from .ibs_views import _kunjungan_bedah
    from .services import bpjs_vclaim, throttle

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=False)
    if resolve_role(request.user, visit) not in fill_roles(9, visit):
        raise PermissionDenied
    if not throttle.cek('cek-rujukan', str(request.user.pk), limit=10, window_detik=60):
        return _json_cek(False, _CEK_RUJUKAN_DIBATASI, status=429)
    nomor = (request.POST.get('no_rujukan') or '').strip()
    if not _POLA_NO_RUJUKAN.fullmatch(nomor):
        return _json_cek(False, 'Nomor rujukan harus 8 sampai 30 huruf atau angka, tanpa spasi atau tanda baca.',
                         status=400)
    try:
        hasil = bpjs_vclaim.validasi_rujukan(nomor)
    except Exception as exc:  # noqa: BLE001 - galat bridging apa pun tidak boleh menjadi 500
        # Nomor rujukan dan pesan galat (memuat jalur API) sengaja tidak dicatat.
        logger.warning('Cek rujukan BPJS gagal: %s (kunjungan %s)', type(exc).__name__, visit.pk)
        _audit_cek_rujukan(request.user, visit, 'galat')
        return _json_cek(False, _CEK_RUJUKAN_GALAT)
    hasil = hasil or {}
    if not hasil.get('ditemukan'):
        _audit_cek_rujukan(request.user, visit, 'tidak_ditemukan')
        return _json_cek(False, hasil.get('alasan') or 'Rujukan tidak ditemukan.',
                         _data_cek_rujukan(hasil, identitas=False))
    kartu_pasien = _normalisasi_kartu(visit.pasien.no_bpjs)
    if not kartu_pasien:
        _audit_cek_rujukan(request.user, visit, 'pasien_tanpa_bpjs')
        return _json_cek(False, 'Nomor BPJS pasien belum tercatat, jadi rujukan tidak dapat dicocokkan '
                                'dan data peserta tidak ditampilkan.',
                         _data_cek_rujukan(hasil, identitas=False))
    if _normalisasi_kartu(hasil.get('no_kartu')) != kartu_pasien:
        _audit_cek_rujukan(request.user, visit, 'tidak_cocok')
        return _json_cek(False, 'Nomor rujukan bukan milik pasien ini. Data peserta tidak ditampilkan.',
                         _data_cek_rujukan(hasil, identitas=False))
    _audit_cek_rujukan(request.user, visit, 'cocok')
    return _json_cek(True, 'Rujukan ditemukan. Hasil hanya ditampilkan dan tidak disimpan ke kunjungan.',
                     _data_cek_rujukan(hasil, identitas=True))


#: Kunci hasil VClaim yang boleh keluar ke peramban; sama dengan yang ditampilkan ``poli-bedah.js``.
_KUNCI_CEK_RUJUKAN = (
    'nama_peserta', 'no_kartu', 'jenis_rujukan', 'tgl_rujukan', 'nama_ppk_rujukan',
    'nama_ppk_tujuan', 'nama_poli_tujuan', 'nama_diagnosa_awal', 'mode',
)


def _data_cek_rujukan(hasil, *, identitas):
    """Whitelist kunci; tanpa ``identitas`` hanya status rujukan (bukan data peserta atau diagnosis)."""
    boleh = _KUNCI_CEK_RUJUKAN if identitas else ('mode', 'jenis_rujukan', 'tgl_rujukan')
    return {k: hasil[k] for k in boleh if hasil.get(k)}


def _normalisasi_kartu(nilai):
    return re.sub(r'\s+', '', str(nilai or ''))


def _audit_cek_rujukan(user, visit, hasil):
    """Satu baris audit per cek; sengaja tanpa nomor rujukan dan tanpa nomor kartu."""
    from akreditasi.models import AuditLog

    AuditLog.objects.create(
        user=user, aksi='VIEW', model_name='RujukanBpjs',
        object_repr=f'Cek rujukan kunjungan #{visit.pk}',
        detail=json.dumps({'kunjungan': visit.pk, 'hasil': hasil}),
    )


@login_required
@require_GET
@never_cache
def poli_resep_cari(request, pk):
    """Cari produk obat untuk e-resep Poli Bedah; menulis resep adalah kewenangan DPJP episode (K1, ADR-11)."""
    from .ibs_views import _kunjungan_bedah
    from klinis.services.medication_catalogue import cari_produk

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    if resolve_role(request.user, visit) != DPJP:
        raise PermissionDenied
    q = request.GET.get('q', '').strip()
    if not q or len(q) > 200:
        return JsonResponse({'results': []})
    return JsonResponse({'results': cari_produk(q)})


@login_required
@require_GET
@never_cache
def poli_asuhan_usulan(request, pk):
    """Usulan SLKI dan SIKI dari pemetaan 3S untuk satu kode SDKI; hanya baca, hak pengisi Langkah 9.

    ``api_3s_cascade`` tidak dipakai panel: ia mensyaratkan modul IGD, yang tidak dimiliki
    staf unit poliklinik.
    """
    from .ibs_views import _kunjungan_bedah
    from .services import asuhan_bedah

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=False)
    authorize_step(request.user, visit, 9, 'fill')
    sdki = request.GET.get('sdki', '').strip()
    if not sdki:
        return JsonResponse({'error': 'Parameter sdki diperlukan.'}, status=400)
    return JsonResponse(asuhan_bedah.usulan_3s(sdki))


def _angka_jumlah(nilai):
    """Jumlah resep tanpa nol di belakang koma; kosong bila belum ada."""
    return f'{nilai.normalize():f}' if nilai is not None else ''


def _step8_context(request, visit, workflow, step, values, bedah):
    """Data Langkah 8/9: toolbar, diagnosis, GDMT, resep draf, edukasi, SKDP.

    Semua daftar berasal dari matriks (``workflow_schemas``) atau katalog
    (``pasien.services.gdmt``); tidak ada nama obat atau pilihan yang dikarang
    di view.
    """
    from pasien.services.gdmt import adjustment_choices, empty_gdmt_groups, gdmt_panel
    from pasien.services.poli_rbac import ranah_diagnosis_boleh
    from pasien.services.poli_rencana import nilai_rencana
    from pasien.workflow_schemas import INPUT_MODE_CHOICES, INPUT_MODE_LABELS, INPUT_MODE_UNAVAILABLE

    # Diagnosis tetap milik Langkah 8; rencana (termasuk warisan draf 8) dibaca
    # lewat satu pintu supaya Langkah 9 tidak menampilkan isian kosong.
    rencana = nilai_rencana(workflow.draft_payload) if workflow else {}
    ada_rencana = step in (8, 9)

    diagnoses = list(
        visit.diagnoses.filter(active=True).select_related('updated_by').order_by('pk')
    ) if step == 8 else []
    ranah_boleh = ranah_diagnosis_boleh(request.user, visit, workflow) if step == 8 else []
    draft_rx = None
    if ada_rencana:
        draft_rx = (
            visit.resep_list
            .filter(status='DRAFT', dokter_peresep=request.user)
            .prefetch_related('items')
            .order_by('-pk')
            .first()
        )
    from akreditasi.models import UnitKerja
    from pasien.models import PharmacyServiceGrant
    from .services.medication_safety import evaluate_prescription, status_aturan_interaksi
    from .services.resep_tagihan import ringkasan_resep

    serving_units = (
        UnitKerja.objects
        .filter(pk__in=PharmacyServiceGrant.objects.values('unit_id'))
        .order_by('name')
        if ada_rencana else UnitKerja.objects.none()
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
        # Ranah diagnosis: formulir tambah hanya untuk peran matriks Langkah 8.
        'ranah_boleh': ranah_boleh,
        'ranah_boleh_medis': any(item['value'] == 'MEDIS' for item in ranah_boleh),
        # F5.1: diagnosis primer/sekunder dari DiagnosisKunjungan (bukan model baru).
        'diagnoses': diagnoses,
        'has_primary': any(row.is_primary for row in diagnoses),
        'primary_diagnosis': next((row for row in diagnoses if row.is_primary), None),
        # F5.4: panel GDMT — kelompok tanpa produk katalog tampil eksplisit.
        'gdmt_groups': gdmt_panel() if ada_rencana else [],
        'gdmt_empty_groups': empty_gdmt_groups() if ada_rencana else [],
        'gdmt_adjustments': adjustment_choices() if ada_rencana else [],
        # F5.3/F5.4: draf resep dokter ini untuk episode ini.
        'draft_prescription': draft_rx,
        'draft_findings': evaluate_prescription(draft_rx) if draft_rx else [],
        'interaksi_status': status_aturan_interaksi(),
        'riwayat_resep': ringkasan_resep(visit, penerimaan=bedah) if ada_rencana else [],
        'serving_units': serving_units,
        'prescription_lines': [
            {
                'product_id': item.product_id,
                'nama': item.nama_obat,
                'dosis': item.dosis,
                'aturan_pakai': item.aturan_pakai,
                'jumlah': item.jumlah,
                # Jumlah beralasan diisikan kembali; yang dihitung otomatis hanya ditampilkan.
                'jumlah_tersimpan': _angka_jumlah(item.quantity_decimal),
                'jumlah_manual': _angka_jumlah(item.quantity_decimal) if item.quantity_reason else '',
                'quantity_reason': item.quantity_reason,
                'regimen': item.regimen or {},
                'flags': (item.product_snapshot or {}).get('flags') or [],
            }
            for item in (draft_rx.items.all() if draft_rx else [])
        ],
        # F5.5/F5.6: bukti edukasi dan surat kontrol yang sudah terbit.
        'edukasi_codes': rencana.get('edukasi_topik_bedah') or rencana.get('edukasi') or [],
        'edukasi_penerima': rencana.get('edukasi_penerima') or '',
        'skdp': getattr(visit, 'discharge', None),
    }

def _registrasi_context(visit, dpjp):
    """Ringkasan hanya baca data pendaftaran untuk Langkah 1.

    Nilai kosong dibiarkan kosong; template menuliskannya "Belum tercatat".
    """
    from django.utils import timezone

    rows = (
        ('Nama', visit.pasien.nama_lengkap),
        ('No. RM', visit.pasien.no_rm),
        ('No. Kunjungan', visit.no_kunjungan),
        ('DPJP', dpjp),
        ('Unit', visit.unit_kerja.code if visit.unit_kerja_id else ''),
        ('Penjamin', visit.get_penjamin_display()),
        ('Tanggal masuk', timezone.localtime(visit.tanggal_masuk).strftime('%d/%m/%Y %H:%M')),
        ('Nomor antrean', visit.nomor_antrean),
        ('Rujukan', visit.rujukan.no_rujukan if visit.rujukan_id else ''),
        ('No. SEP', visit.no_sep),
    )
    return [{'label': label, 'value': value} for label, value in rows]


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
        view.update(_markers_view(value, item.anatomy_profile))
    elif item.kind == 'tindakan_plan':
        from .poli_tindakan_schema import ringkas_rencana, skema_ui
        rows = value if isinstance(value, list) else []
        view.update({
            'json': json.dumps(rows, ensure_ascii=False) if rows else '',
            'rows': ringkas_rencana(rows),
            'schema': skema_ui(),
        })
    return view


def _markers_view(value, profil=''):
    """Penanda anatomi: JSON tersimpan apa adanya plus baris berlabel."""
    from pasien.anatomy_markers import (
        BEDAH_KIND_LABELS, BEDAH_KINDS, BEDAH_SIDE_LABELS, KARDIO_KINDS, KIND_LABELS, SIDE_LABELS,
    )

    markers = value if isinstance(value, list) else []
    if profil == 'BEDAH':
        kind_labels, side_labels, kinds = BEDAH_KIND_LABELS, BEDAH_SIDE_LABELS, BEDAH_KINDS
    else:
        kind_labels, side_labels, kinds = KIND_LABELS, SIDE_LABELS, KARDIO_KINDS
    return {
        'profil': profil,
        'value': markers,
        'json': json.dumps(markers) if markers else '',
        'rows': [
            {
                'number': number,
                'label': marker.get('label', ''),
                'kind_label': kind_labels.get(marker.get('kind'), marker.get('kind')),
                'side_label': side_labels.get(marker.get('side'), marker.get('side')),
            }
            for number, marker in enumerate(markers, start=1)
        ],
        'kind_options': [{'value': code, 'label': kind_labels[code]} for code in kinds],
        'kind_labels': json.dumps(kind_labels),
        'side_labels': json.dumps(side_labels),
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
    from pasien.clinical_thresholds import hipertensi_threshold_note
    from pasien.forms_igd_workflow import MORSE_SEDANG_MIN, MORSE_TINGGI_MIN, MST_BERISIKO_MIN
    from pasien.services.pregnancy_safety import PREGNANCY_CONTRA_CLASSES, pregnancy_status
    from pasien.workflow_schemas import STEP_LABELS

    from .services import bedah_klinis

    poli = poli_registry.by_unit_code(visit.unit_kerja.code if visit.unit_kerja_id else None)
    poli = poli or poli_registry.by_poli('POLI_JANTUNG')
    bedah = poli.service_line == 'RAJAL_BEDAH'
    sistole, diastole = values.get('ttv_sistole'), values.get('ttv_diastole')
    berat, tinggi = values.get('berat_badan'), values.get('tinggi_badan')
    imt = hitung_imt(berat, tinggi)
    morse = values.get('skrining_jatuh_skor')
    mst = values.get('skrining_gizi_mst')
    step5 = ((workflow.draft_payload or {}).get('5') or {}) if workflow else {}
    # F3: nilai langkah 3 ditampilkan di panel untuk semua langkah, bukan hanya
    # saat langkah 3 dibuka — peringatan kehamilan harus terlihat saat menulis.
    step3 = ((workflow.draft_payload or {}).get('3') or {}) if workflow else {}
    kehamilan = pregnancy_status(visit)
    delta_bb, delta_bb_text = _delta_bb(visit, workflow)
    clinical = {
        'delta_bb': delta_bb,
        'delta_bb_text': delta_bb_text,
        'bb_belum_dicatat': delta_bb_text == BB_BELUM_DICATAT,
        'map_value': hitung_map(sistole, diastole),
        'map_kategori': map_kategori(sistole, diastole),
        # ADR-14: ambang hipertensi berasal dari konfigurasi, jadi sumbernya
        # wajib ikut tampil — bukan angka telanjang tanpa provenance.
        'map_kategori_source': hipertensi_threshold_note(),
        'imt': imt,
        'imt_kategori': imt_kategori(imt),
        'morse_grade': (
            '' if morse is None
            else 'TINGGI' if morse >= MORSE_TINGGI_MIN
            else 'SEDANG' if morse >= MORSE_SEDANG_MIN else 'RENDAH'
        ),
        'mst_score': mst,
        'mst_berisiko': None if mst is None else mst >= MST_BERISIKO_MIN,
        'alerts': bedah_klinis.alert_ttv(values) if bedah else ttv_alerts(
            sistole=sistole, diastole=diastole, nadi=values.get('ttv_nadi'),
            spo2=values.get('ttv_spo2'), skala_nyeri=values.get('ttv_skala_nyeri'),
        ),
        'poli_label': poli.label,
        'red_flag_label': poli.red_flag_labels().get(visit.red_flag_kardio, ''),
        # Door-to-ECG adalah indikator kardio; Bedah tidak punya padanannya.
        'door_to_ecg': None if bedah else visit.door_to_ecg_indicator(),
        # F3.2: indeks Brinkman sebagai angka mentah; klasifikasi masih
        # AMBIGU-03 sehingga tidak ada band yang ditampilkan.
        'brinkman': indeks_brinkman(
            step3.get('batang_per_hari'), step3.get('tahun_merokok'),
        ),
        'brinkman_komponen': (
            step3.get('batang_per_hari'), step3.get('tahun_merokok'),
        ),
        # F3.3: peringatan kontraindikasi — kelompoknya disebut apa adanya.
        'kehamilan_label': STEP_LABELS[
            'kehamilan_bedah' if bedah else 'status_kehamilan_menyusui'].get(kehamilan, ''),
        'kehamilan_kontraindikasi': (
            [] if bedah else list(PREGNANCY_CONTRA_CLASSES) if kehamilan else []),
        'kehamilan_peringatan': bedah_klinis.peringatan_kehamilan(kehamilan) if bedah else '',
        'kehamilan_status': kehamilan,
        # F3.4: rekonsiliasi obat rutin tampil di panel kanan.
        'kepatuhan_obat_label': STEP_LABELS['kepatuhan_obat'].get(step3.get('kepatuhan_obat') or '', ''),
        'obat_rutin_labels': [
            STEP_LABELS['obat_rutin'].get(code, code)
            for code in (step3.get('obat_rutin') or [])
        ],
        'obat_rutin_terakhir': step3.get('obat_rutin_terakhir') or '',
    }
    if bedah:
        # Penanda keselamatan khas bedah: antikoagulan/antiplatelet dan risiko jatuh.
        aktif = step3.get('antikoagulan_status') in ('ADA_PATUH', 'ADA_TIDAK_PATUH')
        clinical.update({
            'bedah': True,
            'imt_labels': STEP_LABELS['kategori_imt'],
            'antikoagulan_aktif': aktif,
            'antikoagulan_status_label': STEP_LABELS['antikoagulan_status'].get(
                step3.get('antikoagulan_status') or '', ''),
            'antikoagulan_labels': [
                STEP_LABELS['obat_pengencer'].get(code, code)
                for code in (step3.get('obat_pengencer') or [])],
            'obat_pengencer_terakhir': step3.get('obat_pengencer_terakhir') or '',
            'jatuh_instruksi': bedah_klinis.instruksi_jatuh(step5.get('risiko_jatuh_bedah')),
            'kategori_nyeri': bedah_klinis.kategori_nyeri(values.get('ttv_skala_nyeri')),
        })
    clinical['derived'] = _derived_texts(clinical)
    return clinical


BB_BELUM_DICATAT = 'Berat badan kunjungan ini belum dicatat'
BB_KUNJUNGAN_PERTAMA = 'Kunjungan jantung pertama, belum ada pembanding'
BB_TANPA_PEMBANDING = (
    'Belum ada pembanding: kunjungan jantung sebelumnya belum punya berat badan '
    'yang difinalisasi'
)


def _pesan_bb(teks, visit):
    """Kata "jantung" pada pesan pembanding BB mengikuti poli kunjungan."""
    from .services.poli_weight import _poli_visit

    return teks.replace('jantung', _poli_visit(visit).noun)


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
        return None, _pesan_bb(BB_TANPA_PEMBANDING, visit)
    return None, _pesan_bb(BB_KUNJUNGAN_PERTAMA, visit)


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
            else f'{_angka(imt)} kg/m², '
                 f'{clinical.get("imt_labels", IMT_KATEGORI_LABELS)[clinical["imt_kategori"]]}'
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
    require_poli_rollout(pk)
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
            service_line=poli_for_pk(pk).service_line,
        )
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except WorkflowValidation as exc:
        return JsonResponse({'success': False, 'error': str(exc), 'fields': exc.errors}, status=400)
    except PermissionDenied as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=403)
    except (ValueError, TypeError, UnicodeDecodeError):
        return JsonResponse({'success': False, 'error': 'Payload atau nilai field tidak valid.'}, status=400)
    saved = (workflow.draft_payload or {}).get(str(step), {})
    return JsonResponse({
        'success': True,
        'version': workflow.version,
        'values': saved,
        'warnings': getattr(workflow, 'peringatan', []),
        'derived': _clinical_context(workflow.kunjungan, workflow, saved)['derived'],
        # Kosong bila tidak ada yang berubah, supaya layar tidak mengaku baru menyimpan.
        'saved_at': workflow.updated_at.isoformat() if getattr(workflow, 'berubah', True) else None,
        'step': workflow.last_step,
    })


@login_required
@require_POST
@never_cache
def poli_workflow_action(request, pk):
    require_poli_rollout(pk)
    from .services.igd_actions import perform_action
    operation = None
    try:
        body = json.loads(request.body)
        if not isinstance(body, dict) or set(body) - {'operation', 'fields', 'version', 'request_id'}:
            raise ValueError('body')
        operation = body.get('operation')
        result = perform_action(
            pk, request.user, body.get('operation'), body.get('fields'), body.get('version'),
            body.get('request_id'), service_line=poli_for_pk(pk).service_line,
        )
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except WorkflowValidation as exc:
        rincian = {'rincian': exc.rincian} if exc.rincian else {}
        return JsonResponse(
            {'success': False, 'error': str(exc), 'fields': exc.errors, **rincian}, status=400)
    except PermissionDenied as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=403)
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        return JsonResponse({'success': False, 'error': _pesan_galat_aksi(operation, exc)}, status=400)
    except ValidationError as exc:
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)
    except ObjectDoesNotExist:
        return JsonResponse({'success': False, 'error': 'Objek tidak ditemukan pada lingkup ini.'}, status=404)
    if operation == 'prescription_save' and poli_for_pk(pk).service_line == 'RAJAL_BEDAH':
        # Keterangan "Tersimpan: N" di layar diperbarui tanpa memuat ulang halaman.
        from .models import ResepDetail

        result = {**result, 'jumlah_tersimpan': {
            str(produk): _angka_jumlah(jumlah) for produk, jumlah in ResepDetail.objects
            .filter(resep_id=result['prescription_id']).values_list('product_id', 'quantity_decimal')}}
    return JsonResponse({'success': True, **result})


#: Operasi resep memakai ``ValueError`` dengan kalimat Indonesia yang memang
#: ditulis untuk pengguna (rute, jumlah, risiko yang perlu dikonfirmasi).
OPERASI_PESAN_TERLIHAT = ('prescription_save', 'prescription_submit')


def _pesan_galat_aksi(operation, exc):
    """Alasan penolakan untuk pengguna; payload rusak tetap berpesan generik."""
    if (operation in OPERASI_PESAN_TERLIHAT and type(exc) is ValueError
            and exc.args and isinstance(exc.args[0], str) and exc.args[0].strip()):
        return exc.args[0]
    return 'Payload aksi tidak valid.'

@login_required
@require_GET
@never_cache
def poli_edukasi_pdf(request, pk):
    """Ekspor PDF bukti edukasi terstruktur Langkah 8 (F5.5).

    Otorisasi memakai jalur yang sama dengan asesmen (``get_visit`` +
    ``RAJAL_JANTUNG``) sehingga dokumen bukti tidak dapat diunduh oleh pengguna
    di luar lingkup episode.
    """
    require_poli_rollout(pk)
    from django.http import HttpResponse
    from pasien.pdf_utils import generate_edukasi_kardio_pdf

    visit, _workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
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
    require_poli_rollout(pk)
    from .services.edukasi_kardio import edukasi_proof

    visit, workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    return render(request, 'pasien/cetak_edukasi_kardio.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'proof': edukasi_proof(visit, workflow),
    })


# ── F6.6/F6.7/F6.8: tindakan poli, void beralasan, unggahan panel kanan ───────

@login_required
@require_POST
@never_cache
@transaction.atomic
def poli_tindakan_tambah(request, pk):
    """Tambah tindakan poliklinik (ICD-9-CM) ber-tarif penjamin + EP otomatis."""
    require_poli_rollout(pk)
    from .asesmen_tindakan import tambah_tindakan_poli

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=poli_for_pk(pk).service_line)
    if poli_for_pk(pk).service_line == 'RAJAL_BEDAH':
        return JsonResponse({'success': False, 'error': (
            'Tindakan poliklinik bedah dicatat lewat panel Tindakan poliklinik bedah di Langkah 9.')},
            status=400)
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
@transaction.atomic
def poli_tindakan_void(request, pk):
    """Batalkan tagihan tindakan beralasan; baris tagihan tidak dihapus."""
    require_poli_rollout(pk)
    from uuid import UUID
    from .services.professional_billing import void_tindakan_poli

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=poli_for_pk(pk).service_line)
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
@transaction.atomic
def poli_lampiran_upload(request, pk):
    """Unggah dokumen pendukung panel kanan; batas/tipe sama dengan IGD."""
    require_poli_rollout(pk)
    from .models import LampiranAsesmen
    from .services.igd_attachments import store_attachment
    from .services.igd_assessment_workflow import WorkflowValidation

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=poli_for_pk(pk).service_line)
    bedah = poli_for_pk(pk).service_line == 'RAJAL_BEDAH'
    fase = request.POST.get('fase', '') if bedah else ''
    if bedah:
        _boleh_isi_langkah9(request.user, visit, workflow)
        if fase and fase not in dict(LampiranAsesmen.FASE):
            return JsonResponse({'success': False, 'error': 'Fase klinis tidak dikenal.'}, status=400)
    jenis = request.POST.get('jenis', 'LAINNYA')
    if bedah and not request.POST.get('jenis'):
        # Formulir Bedah mengirim fase klinis, bukan jenis.
        jenis = 'PENUNJANG' if fase == 'PENUNJANG_LUAR' else 'LAINNYA'
    data = {
        'jenis': jenis,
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
    if bedah:
        record = LampiranAsesmen.objects.get(pk=result['attachment_id'], kunjungan=visit)
        record.fase = fase
        record.judul = (request.POST.get('judul', '').strip() or record.nama_asli)[:255]
        record.save(update_fields=['fase', 'judul'])
    return JsonResponse({'success': True, **result})


@login_required
@require_POST
@never_cache
@transaction.atomic
def poli_lampiran_ubah(request, pk):
    """Sunting judul dan fase klinis satu lampiran kunjungan Bedah; berkasnya tidak berubah."""
    _khusus_bedah(pk)
    from akreditasi.models import AuditLog
    from .models import LampiranAsesmen

    visit, workflow = get_visit(pk, request.user, write=True, lock=True, service_line='RAJAL_BEDAH')
    _boleh_isi_langkah9(request.user, visit, workflow)
    nomor = request.POST.get('lampiran_id', '')
    record = get_object_or_404(LampiranAsesmen, kunjungan=visit,
                               pk=int(nomor) if nomor.isdecimal() else 0)
    judul = request.POST.get('judul', '').strip()[:255]
    fase = request.POST.get('fase', '')
    if not judul or fase not in dict(LampiranAsesmen.FASE):
        messages.error(request, 'Judul dan fase klinis dokumen wajib diisi.')
    else:
        record.judul, record.fase = judul, fase
        record.save(update_fields=['judul', 'fase'])
        AuditLog.objects.create(
            user=request.user, aksi='UPDATE', model_name='LampiranAsesmen',
            object_repr=f'Lampiran {record.pk} ({visit.no_kunjungan})', detail=f'Fase {fase}')
        messages.success(request, 'Judul dan fase dokumen tersimpan.')
    return redirect(f'{reverse("pasien:poli_workflow", args=[pk])}?step=9{lapis_dari_asal(request)}')


@login_required
@require_GET
@never_cache
def poli_lampiran_gabungan(request, pk):
    """Ekspor lampiran terpilih menjadi satu PDF."""
    _khusus_bedah(pk)
    from .services import lampiran_gabungan
    from .services.igd_attachments import PrivateStorageError

    visit, _workflow = get_visit(pk, request.user, service_line='RAJAL_BEDAH')
    authorize_step(request.user, visit, 9, 'read')
    teks = 'text/plain; charset=utf-8'
    try:
        isi = lampiran_gabungan.pdf(visit, request.GET.getlist('id'))
    except PrivateStorageError:
        return HttpResponse('Lampiran sementara tidak tersedia.', status=503, content_type=teks)
    except ValueError as exc:
        return HttpResponse(str(exc), status=422, content_type=teks)
    response = HttpResponse(isi, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="lampiran-{visit.pk}.pdf"'
    response['Cache-Control'] = 'no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_GET
@never_cache
def poli_cppt_isian(request, pk):
    """Data terbaru untuk isian CPPT menurut profesi (tombol Tarik data terbaru); hanya baca."""
    _khusus_bedah(pk)
    from .services.cppt_isian_awal import isian_formulir
    from .services.professional_presentation import PROFESI_CPPT

    visit, workflow = get_visit(pk, request.user, service_line='RAJAL_BEDAH')
    authorize_step(request.user, visit, 9, 'read')
    profesi = request.GET.get('profesi', '')
    if profesi not in dict(PROFESI_CPPT):
        return JsonResponse({'success': False, 'error': 'Profesi PPA tidak dikenal.'}, status=400)
    return JsonResponse({'success': True, 'isian': isian_formulir(visit, workflow, profesi)})


def _consent_bedah(request, visit, data=None, galat=(), status=200):
    """Formulir persetujuan atau penolakan tindakan; isi penjelasan dari master tindakan.

    ``?rekam=`` mencetak keputusan yang sudah ditandatangani di layar dari salinan bekunya.
    Tanpa itu formulir kosong untuk tanda tangan basah, ditambah formulir tanda tangan layar
    bagi DPJP selama kunjungan masih terbuka.
    """
    from .services import consent_tindakan
    from .services.cppt_isian_awal import header_cppt
    from .services.poli_rbac import dpjp_tunggal
    from .tindakan_models import TindakanPoliMaster

    data = request.GET if data is None else data
    konteks = {'kunjungan': visit, 'galat': galat, 'isian': request.POST,
               'identitas': consent_tindakan.identitas(visit),
               'poli_label': poli_registry.by_service_line('RAJAL_BEDAH').label}
    if request.method == 'GET' and 'rekam' in request.GET:
        konteks.update(_consent_tersimpan(visit, request.GET['rekam']))
    else:
        kode = data.get('tindakan') or data.get('master_kode', '')
        tindakan = list(TindakanPoliMaster.objects.filter(
            kode=kode, aktif=True, tanpa_tindakan=False))
        if not tindakan:
            tindakan = list({t.master_id: t.master for t in
                             visit.tindakan_bedah_poli.select_related('master')
                             if not t.master.tanpa_tindakan}.values())
        penolakan = data.get('jenis') == 'penolakan'
        dpjp = dpjp_tunggal(visit)
        workflow = getattr(visit, 'igd_workflow', None)
        # Satu tindakan per tanda tangan, supaya jelas apa yang disetujui.
        form_ttd = (len(tindakan) == 1 and visit.status not in CLOSED_VISIT_STATUSES
                    and not (workflow and workflow.status == 'FINAL')
                    and consent_tindakan.boleh_mencatat(request.user, visit))
        if form_ttd:
            # Isian kiriman hanya dipakai saat formulir ditolak, dan hanya untuk tindakan yang
            # sama; tautan tidak dapat mengisinya.
            kiriman = (request.POST if request.method == 'POST'
                       and request.POST.get('master_kode') == tindakan[0].kode else {})
            konteks.update({
                'sidik': consent_tindakan.sidik(tindakan[0], penolakan),
                'penjelasan': [(nama, label, wajib, kiriman.get(nama, getattr(tindakan[0], nama)))
                               for nama, label, wajib in consent_tindakan.PENJELASAN],
            })
        konteks.update({
            'penolakan': penolakan, 'tindakan': tindakan,
            'jenis': 'penolakan' if penolakan else 'persetujuan',
            'dokter': header_cppt(dpjp.doctor, visit)['nama'] if dpjp else '',
            'pernyataan': consent_tindakan.PERNYATAAN[penolakan], 'form_ttd': form_ttd,
        })
    konteks['judul'] = f'{"PENOLAKAN" if konteks["penolakan"] else "PERSETUJUAN"} TINDAKAN KEDOKTERAN'
    return render(request, 'pasien/poli_consent_bedah_cetak.html', konteks, status=status)


def _consent_tersimpan(visit, rekam_id):
    """Konteks cetak satu keputusan bertanda tangan milik kunjungan ini; selain itu 404."""
    from .services import consent_tindakan, ttd_consent
    from .tindakan_models import ConsentTindakanPoli

    if not str(rekam_id).isdecimal():
        raise Http404
    rekam = get_object_or_404(ConsentTindakanPoli, pk=rekam_id, kunjungan=visit)
    nama = {'PASIEN': rekam.pemberi, 'WALI': f'{rekam.pemberi} ({rekam.hubungan})',
            'SAKSI': rekam.saksi, 'DOKTER': rekam.pemberi_info}
    tanda = [{**butir, 'nama': nama[butir['penanda']]} for butir in ttd_consent.ttd_cetak(rekam)]
    return {
        'rekam': rekam, 'penolakan': rekam.penolakan, 'dokter': rekam.pemberi_info,
        'identitas': rekam.isi.get('identitas') or consent_tindakan.identitas(visit),
        'tindakan': [{**rekam.isi, 'nama': rekam.isi.get('tindakan')}],
        'pernyataan': rekam.isi.get('pernyataan'), 'tanda_tangan': tanda,
        'ada_saksi': any(butir['penanda'] == 'SAKSI' for butir in tanda),
    }


@login_required
@require_GET
@never_cache
def poli_consent_cetak(request, pk):
    """Formulir informed consent siap cetak, identitas pasien terisi otomatis."""
    require_poli_rollout(pk)
    from .services.professional_presentation import right_panel_context

    visit, workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    authorize_step(request.user, visit, 9, 'read')
    if poli_for_pk(pk).service_line == 'RAJAL_BEDAH':
        return _consent_bedah(request, visit)
    context = right_panel_context(visit, workflow)
    selected = request.GET.get('tindakan', '')
    actions = [row for row in context['consent_actions'] if str(row['id']) == selected]
    from .poli_tindakan_schema import ringkas_rencana
    from .services.poli_rencana import nilai_rencana
    rencana = ringkas_rencana(
        nilai_rencana(workflow.draft_payload).get('rencana_tindakan') if workflow else [])
    return render(request, 'pasien/poli_consent_cetak.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'patient': context['consent_patient'],
        'actions': actions or context['consent_actions'],
        'selected_action': actions[0] if actions else None,
        'rencana': rencana,
    })


@login_required
@require_POST
@never_cache
def poli_consent_tindakan_simpan(request, pk):
    """Simpan persetujuan atau penolakan tindakan poli bedah yang ditandatangani di layar."""
    from .services import consent_tindakan

    require_poli_rollout(pk)
    if poli_for_pk(pk).service_line != 'RAJAL_BEDAH':
        raise Http404
    visit, _workflow = get_visit(pk, request.user, service_line='RAJAL_BEDAH')
    authorize_step(request.user, visit, 9, 'read')
    try:
        rekam = consent_tindakan.catat(visit, request.user, request.POST)
    except WorkflowValidation as exc:
        pesan = [baris for daftar in exc.errors.values() for baris in daftar]
        return _consent_bedah(request, visit, data=request.POST, galat=pesan, status=400)
    except WorkflowConflict as exc:
        return _consent_bedah(request, visit, data=request.POST, galat=[str(exc)], status=409)
    return redirect(f'{reverse("pasien:poli_consent_cetak", args=[pk])}?rekam={rekam.pk}')


def _antrean_rawat_jalan_url():
    """Tempat DPJP ditetapkan."""
    return reverse('pasien:rajal_dashboard')


def _step9_context(request, visit, workflow, step):
    """Data Langkah 9 saja; langkah lain tidak membayar biaya query ini."""
    if step != 9:
        return {'step9': None}
    from .services.cppt_pengesahan import lampirkan_pengesahan
    from .services.professional_presentation import step9_context

    step9 = step9_context(visit, workflow, request.user)
    lampirkan_pengesahan(step9['professional_notes'], request.build_absolute_uri('/').rstrip('/'))
    return {'step9': step9}

# ── F7.3/F7.6: panel versi, addendum, bukti EP ───────────────────────────────

def _step10_context(visit, workflow, step, poli=None, role=None):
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
    from .services.poli_mutu import (
        kelengkapan_disposisi_bedah, kesiapan_klaim, ringkasan_mutu, susun_resume,
    )

    belum_final = workflow is not None and workflow.status != 'FINAL'
    bedah = (workflow.service_line if workflow is not None
             else getattr(poli, 'service_line', None)) == 'RAJAL_BEDAH'
    langkah10 = ((workflow.draft_payload or {}).get('10') or {}) if workflow else {}
    ttv_alerts, kelengkapan, dokumen_bedah, dokumen_tambahan = [], [], [], []
    if bedah and workflow is not None:
        from .services.bedah_dokumen import daftar_dokumen, tautan_tambahan
        from .services.bedah_klinis import alert_ttv_akhir

        dokumen_bedah = daftar_dokumen(visit, workflow)
        dokumen_tambahan = tautan_tambahan(visit, workflow)

        ttv_alerts = alert_ttv_akhir(langkah10)
        kelengkapan = kelengkapan_disposisi_bedah(visit, workflow)
    # Task 8.2: panel estimasi hanya Bedah + BPJS; angka hanya untuk DPJP dan kasir/RM,
    # peran lain tidak dihitung sama sekali. Tidak pernah disimpan atau dicetak.
    panel_estimasi = bedah and visit.penjamin == 'BPJS'
    estimasi_cbg = None
    if panel_estimasi and role in (DPJP, KASIR):
        from .services.shadow_billing import estimasi_kunjungan

        estimasi_cbg = estimasi_kunjungan(visit)
    return {
        'step10': {
            'bedah': bedah,
            'panel_estimasi_cbg': panel_estimasi,
            'estimasi_cbg': estimasi_cbg,
            'ttv_alerts': ttv_alerts,
            'kelengkapan': kelengkapan,
            'dokumen_bedah': dokumen_bedah,
            'dokumen_tambahan': dokumen_tambahan,
            'rm_lengkap_url': reverse('pasien:bedah_rm_lengkap_pdf', args=[visit.pk]) if bedah else '',
            'peringatan_stabil': bedah and langkah10.get('stabil_disposisi_bedah') == 'BELUM',
            'mutu': ringkasan_mutu(visit, workflow) if belum_final else [],
            'resume_awal': susun_resume(visit, workflow) if belum_final else '',
            'kesiapan_klaim': kesiapan_klaim(visit, workflow) if belum_final else [],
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
    if workflow.service_line == 'RAJAL_BEDAH':
        from .services.poli_bedah_alur import tautan_cabang

        return tautan_cabang(visit, workflow)
    branch = (workflow.draft_payload or {}).get('10', {}).get('disposisi')
    links = []
    if branch in ('PULANG', 'TINDAKAN_ELEKTIF', 'RUJUK_ANTAR_POLI', 'RUJUK_KELUAR') and hasattr(visit, 'discharge'):
        links.append({'label': 'Resume Rawat Jalan', 'route': 'pasien:resume_pdf'})
    if branch == 'TINDAKAN_ELEKTIF':
        links.append({'label': 'Formulir Persetujuan Tindakan', 'route': 'pasien:poli_consent_cetak'})
    if branch in ('PULANG', 'TINDAKAN_ELEKTIF'):
        # Sebelum finalisasi episode belum tentu punya DischargeRecord.
        if getattr(getattr(visit, 'discharge', None), 'skdp_nomor', ''):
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
    require_poli_rollout(pk)
    from django.http import HttpResponse
    from pasien.pdf_utils import generate_bukti_ep_pdf

    visit, _workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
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
    require_poli_rollout(pk)
    from .services.ep_evidence import bukti_ep

    visit, workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    return render(request, 'pasien/cetak_bukti_ep.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'workflow': workflow,
        'proof': bukti_ep(visit),
    })




def _mark_locked(view, item, role, poli):
    """Tandai field ber-``roles`` yang tidak boleh diubah peran ini.

    Matriks langkah mengizinkan beberapa peran mengisi Langkah 9; field
    rencana di dalamnya tetap milik DPJP, jadi template merendernya hanya baca.
    """
    if item.roles and role not in item.roles:
        terkunci = dict(view, locked=True)
        if poli.service_line == 'RAJAL_BEDAH':
            terkunci['locked_by'] = peran_pesan(item.roles)
        return terkunci
    return view




def _data_wajib_kurang_context(workflow, poli):
    """K5: kelompokkan isian wajib yang kurang per langkah untuk Layar Langkah 8."""
    from .services.poli_completeness import data_wajib_kurang
    grouped = {}
    for number, label in data_wajib_kurang(workflow):
        grouped.setdefault(number, []).append(label)
    # Tautan membuka semua lapis langkah tujuan supaya isian yang kurang terlihat.
    return [{'number': number, 'items': items, 'lapis': '123'[:lapis_maksimum(poli, number)]}
            for number, items in sorted(grouped.items())]




def _konteks_penunjang(user, visit, can_fill, request, workflow=None):
    """Konteks layar order penunjang Langkah 7, dihitung hanya saat step == 7."""
    from .services.poli_penunjang import daftar_order, kartu_penunjang, kategori_lapis1

    poli = poli_for_pk(visit.pk)
    profile = getattr(user, 'profile', None)
    profesi = getattr(profile, 'profesi', None)
    konteks = {
        'poli': poli,
        'kartu': kartu_penunjang(visit, poli),
        'orders': daftar_order(visit, dengan_hasil=poli.service_line == 'RAJAL_BEDAH'),
        'kategori': kategori_lapis1(poli),
        'bundel': [],
        'can_order': bool(can_fill) and profesi in ('DOKTER_UMUM', 'DOKTER_SPESIALIS'),
    }
    if poli.service_line == 'RAJAL_BEDAH':
        _lengkapi_penunjang_bedah(konteks, user, visit, can_fill, request, workflow=workflow)
    return konteks


def _indikasi_awal_bedah(visit, workflow):
    """Indikasi awal non-karangan dari diagnosis utama aktif atau keluhan utama."""
    from .models import DiagnosisKunjungan

    dx = (DiagnosisKunjungan.objects
          .filter(kunjungan=visit, active=True, is_primary=True)
          .order_by('-pk').first())
    if dx is not None:
        return f'{dx.kode} {dx.nama}'.strip()[:300]
    draft = (workflow.draft_payload or {}) if workflow else {}
    for nomor in ('2', '3'):
        keluhan = str((draft.get(nomor) or {}).get('keluhan_utama') or '').strip()
        if keluhan:
            return keluhan[:300]
    return ''


def _lengkapi_penunjang_bedah(konteks, user, visit, can_fill, request, workflow=None):
    """Konteks tambahan panel Langkah 7 Poli Bedah: usulan, nilai kritis, paket."""
    from klinis.models import AturanEpAsesmen
    from klinis.services.poli_bedah_seed import bundel_bedah
    from .models import ConsentPenunjang
    from .services import eskalasi_kritis
    from .services.consent_penunjang import PERNYATAAN
    from .services.cppt_isian_awal import header_cppt
    from .services.poli_penunjang import bundel_berestimasi
    from .services.usulan_penunjang import usulan_untuk_layar

    role = resolve_role(user, visit)
    konteks['can_non_katalog'] = role == DPJP
    konteks['can_consent'] = role == DPJP and getattr(user.profile, 'profesi', None) in (
        'DOKTER_UMUM', 'DOKTER_SPESIALIS')
    konteks['can_hasil_eksternal'] = role in fill_roles(7, visit)
    konteks['can_propose'] = bool(can_fill) and role == PERAWAT
    konteks['can_putus'] = bool(can_fill) and konteks['can_consent']
    konteks['kategori_lapis2'] = konteks['kategori'][1:]
    konteks['usulan'] = usulan_untuk_layar(visit)
    konteks['menunggu_consent'] = [o for o in konteks['orders'] if o['menunggu_consent']]
    konteks['consent_tercatat'] = ConsentPenunjang.objects.filter(
        order__kunjungan=visit).select_related('order').order_by('pk')
    if konteks['can_consent'] and konteks['menunggu_consent']:
        konteks['alasan_tanpa_consent'] = _alasan_tanpa_consent(request, visit)
        konteks['dokter_pemberi'] = header_cppt(user, visit)['nama']
        konteks['ttd_wajib'] = settings.POLI_CONSENT_TTD_WAJIB
        konteks['pernyataan'] = PERNYATAAN
    konteks['kritis'] = visit.order_penunjang.filter(is_critical_value=True).exclude(status='BATAL').order_by('pk')
    konteks['bisa_buka_peringatan'] = eskalasi_kritis.mungkin_penerima(user, request)
    konteks['rujukan_terbuka'] = visit.order_penunjang.filter(
        non_katalog=True, status='DIPROSES', hasil_eksternal=False)
    konteks['bundel'] = bundel_berestimasi(bundel_bedah(), visit.penjamin)
    konteks['indikasi_awal'] = _indikasi_awal_bedah(visit, workflow)
    konteks['ep_terkait'] = list(
        AturanEpAsesmen.objects
        .filter(layanan='RAJAL_BEDAH', sub_standard__in=('PP 1.1', 'SKP 2', 'HPK 4.1'))
        .order_by('sub_standard')
        .values('sub_standard', 'label')
    )


def _alasan_tanpa_consent(request, visit):
    """Satu baris alasan bila kiriman formulir consent akan ditolak; '' bila diterima."""
    from .ibs_views import _kunjungan_bedah
    from .services.consent_penunjang import TUTUP

    if visit.status in ('BATAL', 'MENINGGAL'):
        return TUTUP
    try:
        _kunjungan_bedah(request, visit.pk, tulis=True)  # Pemeriksaan yang sama dengan POST.
    except PermissionDenied as exc:
        return TUTUP if visit.status in CLOSED_VISIT_STATUSES else f'Consent tidak dapat dicatat. {exc}'
    return ''


def _kembali_penunjang(request, pk):
    return redirect(f'{reverse("pasien:poli_workflow", args=[pk])}?step=7{lapis_dari_asal(request)}')


def _pesan_validasi(request, exc):
    for pesan in exc.errors.values():
        for baris in pesan:
            messages.error(request, baris)


@login_required
@require_POST
@never_cache
def poli_usulan_buat(request, pk):
    """Perawat mengusulkan order penunjang (JSON ``{"items": [...]}``)."""
    from .ibs_views import _kunjungan_penunjang
    from .services import usulan_penunjang

    visit = _kunjungan_penunjang(request, pk)
    try:
        body = json.loads(request.body)
        if not isinstance(body, dict) or set(body) != {'items'}:
            raise ValueError('Gunakan daftar pemeriksaan.')
        dibuat = usulan_penunjang.usulkan(visit, request.user, body['items'])
    except WorkflowValidation as exc:
        pesan = ' '.join(str(p) for daftar in exc.errors.values() for p in daftar)
        return JsonResponse({'success': False, 'error': pesan}, status=400)
    except WorkflowConflict as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=409)
    except (ValueError, TypeError) as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)
    messages.success(request, f'{len(dibuat)} usulan order dikirim ke DPJP.')
    return JsonResponse({'success': True, 'jumlah': len(dibuat)})


@login_required
@require_POST
@never_cache
def poli_usulan_putus(request, pk, usulan_pk):
    """Setujui atau tolak (DPJP), atau batalkan (pengusul) satu usulan order."""
    from .ibs_views import _kunjungan_penunjang
    from .services import usulan_penunjang

    visit = _kunjungan_penunjang(request, pk)
    aksi = request.POST.get('aksi')
    try:
        if aksi == 'setujui':
            usulan_penunjang.setujui(usulan_pk, visit, request.user)
            pesan = 'Usulan disetujui; order dikirim atas nama DPJP.'
        elif aksi == 'tolak':
            usulan_penunjang.tolak(usulan_pk, visit, request.user, request.POST.get('alasan'))
            pesan = 'Usulan ditolak.'
        elif aksi == 'batal':
            usulan_penunjang.batalkan(usulan_pk, visit, request.user)
            pesan = 'Usulan dibatalkan.'
        else:
            return HttpResponseBadRequest('Aksi tidak dikenal.')
    except WorkflowValidation as exc:
        _pesan_validasi(request, exc)
    except (WorkflowConflict, ValueError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, pesan)
    return _kembali_penunjang(request, pk)


@login_required
@require_POST
@never_cache
def poli_penunjang_non_katalog(request, pk):
    """Order penunjang di luar katalog (Task 5.4); hanya DPJP episode, tidak ditagih."""
    from .ibs_views import _kunjungan_bedah
    from .services import penunjang_eksternal

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    if resolve_role(request.user, visit) != DPJP:
        raise PermissionDenied
    try:
        penunjang_eksternal.buat_order_non_katalog(
            visit, request.user, request.POST.get('nama'), request.POST.get('jenis'),
            request.POST.get('alasan'), request.POST.get('tujuan_eksternal', ''))
    except WorkflowValidation as exc:
        _pesan_validasi(request, exc)
    else:
        messages.success(request, 'Order non-katalog tersimpan dan tidak ditagih.')
    return _kembali_penunjang(request, pk)


@login_required
@require_POST
@never_cache
def poli_penunjang_eksternal(request, pk):
    """Catat hasil penunjang dari luar RS beserta lampiran privat (Task 5.4); tidak ditagih."""
    from datetime import date
    from .ibs_views import _kunjungan_bedah
    from .models import OrderPenunjang
    from .services import penunjang_eksternal

    visit, workflow = _kunjungan_bedah(request, pk, tulis=True)
    authorize_step(request.user, visit, 7, 'fill')
    try:
        tanggal = date.fromisoformat(request.POST.get('tanggal', ''))
    except ValueError:
        tanggal = None
    order = None
    if request.POST.get('order_id'):
        try:
            order = OrderPenunjang.objects.filter(pk=int(request.POST['order_id'])).first()
        except ValueError:
            order = None
        if order is None:
            messages.error(request, 'Order rujukan luar tidak ditemukan.')
            return _kembali_penunjang(request, pk)
    try:
        penunjang_eksternal.catat_hasil_eksternal(
            visit, request.user, request.POST.get('nama'), request.POST.get('asal'), tanggal,
            request.POST.get('ringkasan'), request.FILES.get('berkas'), workflow=workflow, order=order)
    except WorkflowValidation as exc:
        _pesan_validasi(request, exc)
    else:
        messages.success(request, 'Hasil eksternal tercatat dan tidak ditagih.')
    return _kembali_penunjang(request, pk)


@login_required
@require_POST
@never_cache
def poli_penunjang_consent(request, pk, order_pk):
    """Catat persetujuan atau penolakan penunjang berisiko beserta tanda tangannya; hanya DPJP episode."""
    from .ibs_views import _kunjungan_bedah
    from .models import OrderPenunjang
    from .services import consent_penunjang

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    if resolve_role(request.user, visit) != DPJP:
        raise PermissionDenied
    order = get_object_or_404(OrderPenunjang, pk=order_pk, kunjungan=visit)
    keputusan = request.POST.get('keputusan')
    penolakan = keputusan == 'menolak'
    ttd = {k: request.POST.get(k, '') for k in ('ttd_pasien_wali', 'ttd_penanda', 'ttd_saksi', 'ttd_dokter')}
    try:
        if keputusan not in ('setuju', 'menolak'):
            raise WorkflowValidation(
                {'keputusan': ['Pilih keputusan pasien: setuju dilakukan pemeriksaan atau menolak.']})
        consent_penunjang.catat_consent(
            order, request.user, request.POST.get('pemberi'),
            request.POST.get('hubungan', ''), request.POST.get('saksi', ''), ttd=ttd, penolakan=penolakan)
    except WorkflowValidation as exc:
        _pesan_validasi(request, exc)
    except WorkflowConflict as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Penolakan tercatat; order dibatalkan dan tidak ditagih.' if penolakan
                         else 'Consent tercatat; order diproses dan ditagih.')
    return _kembali_penunjang(request, pk)


@login_required
@require_GET
@never_cache
def poli_consent_penunjang_cetak(request, pk, order_pk):
    """Formulir informed consent penunjang: kosong terisi identitas, atau versi bertanda tangan."""
    require_poli_rollout(pk)
    poli = poli_for_pk(pk)
    visit, _workflow = get_visit(pk, request.user, service_line=poli.service_line)
    authorize_step(request.user, visit, 7, 'read')
    if poli.service_line != 'RAJAL_BEDAH':
        raise Http404
    from .models import OrderPenunjang
    from .services import bedah_dokumen, consent_penunjang

    order = get_object_or_404(
        OrderPenunjang.objects.select_related('catalogue_item', 'kunjungan'), pk=order_pk, kunjungan=visit)
    isi = consent_penunjang.data_cetak(order, request.build_absolute_uri('/').rstrip('/'))
    if isi is None:
        raise Http404
    return render(request, 'pasien/cetak_consent_penunjang.html', {
        'kunjungan': visit, 'pasien': visit.pasien, 'order': order,
        'rs': bedah_dokumen.profil_rs_bedah(visit), **isi,
    })


@login_required
@require_GET
@never_cache
def poli_consent_penunjang_verifikasi(request, token):
    """Halaman verifikasi QR consent penunjang; wajib login dan hak baca Langkah 7 episode."""
    require_poli_rollout()
    from django.core import signing
    from .services.consent_penunjang import verifikasi_token

    templat = 'pasien/poli_consent_penunjang_verifikasi.html'
    try:
        data = verifikasi_token(token)
    except signing.BadSignature:
        return render(request, templat, {'valid': False}, status=400)
    if data is None:
        return render(request, templat, {'valid': False}, status=404)
    pk = data['kunjungan'].pk
    visit, _workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    authorize_step(request.user, visit, 7, 'read')
    return render(request, templat, {'valid': True, **data})


@login_required
@require_POST
@never_cache
def poli_penunjang_batal(request, pk, order_pk):
    """Batalkan order DRAFT atau non-katalog terbuka beserta alasannya; hanya DPJP episode."""
    from .ibs_views import _kunjungan_bedah
    from .models import OrderPenunjang
    from .services import consent_penunjang

    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    if resolve_role(request.user, visit) != DPJP:
        raise PermissionDenied
    order = get_object_or_404(OrderPenunjang, pk=order_pk, kunjungan=visit)
    try:
        consent_penunjang.batalkan_order_bedah(visit, order.pk, request.user, request.POST.get('alasan'))
    except WorkflowValidation as exc:
        _pesan_validasi(request, exc)
    except WorkflowConflict as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Order dibatalkan.')
    return _kembali_penunjang(request, pk)


@login_required
@require_GET
@never_cache
def poli_penunjang_katalog(request, pk):
    """Katalog penunjang poli untuk dropdown Lapis 2 (Task 11)."""
    require_poli_rollout(pk)
    prefix = poli_for_pk(pk).katalog_prefix
    from klinis.models import KategoriPenunjang
    from klinis.services.penunjang_catalogue import list_choices

    visit, _workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    authorize_step(request.user, visit, 7, 'read')
    cari = (request.GET.get('q') or '').strip()
    if cari:
        if len(cari) < 2 or len(cari) > 100:
            return JsonResponse({'results': [], 'leaf': True, 'q': cari})
        from django.db.models import Q
        from klinis.services.penunjang_catalogue import item_snapshot, orderable_items

        qs = (orderable_items()
              .filter(kode__startswith=prefix, group__active=True,
                      group__parent__active=True, group__parent__parent__active=True)
              .filter(Q(kode__icontains=cari) | Q(nama__icontains=cari))
              .select_related('group__parent__parent')
              .order_by('nama')[:20])
        data = {'results': [item_snapshot(item) for item in qs], 'page': 1,
                'has_more': False, 'leaf': True, 'q': cari}
        if poli_for_pk(pk).service_line == 'RAJAL_BEDAH':
            _lengkapi_katalog_bedah(data, visit, None, prefix)
            # Gunakan kode akar dari path agar lapis akurat saat pencarian datar.
            for row in data['results']:
                kode_akar = row['path'][0]['kode'] if row.get('path') else row['kode']
                row['lapis'] = 1 if kode_akar == f'{prefix}lab' else 2
        return JsonResponse(data)
    parent_id = None
    mentah = request.GET.get('parent')
    if mentah:
        try:
            parent_id = int(mentah)
        except (TypeError, ValueError):
            parent_id = None
        if parent_id is None or parent_id < 1:
            return JsonResponse({'errors': {'parent': ['Induk pemeriksaan tidak valid.']}}, status=400)
        induk = KategoriPenunjang.objects.filter(pk=parent_id).first()
        if induk is None or not induk.kode.startswith(prefix):
            return JsonResponse({'errors': {'parent': ['Induk pemeriksaan di luar katalog poli ini.']}}, status=400)
    try:
        data = list_choices(request.user, parent_id=parent_id, page=1)
    except ValueError as exc:
        return JsonResponse({'errors': {'detail': [str(exc)]}}, status=400)
    if parent_id is None:
        data['results'] = [
            row for row in data['results']
            if str(row.get('kode', '')).startswith(prefix)
        ]
    if poli_for_pk(pk).service_line == 'RAJAL_BEDAH':
        _lengkapi_katalog_bedah(data, visit, induk if parent_id else None, prefix)
    return JsonResponse(data)


def _lengkapi_katalog_bedah(data, visit, induk, prefix):
    """Tambah ``lapis`` (1 cabang laboratorium, 2 lainnya) dan estimasi tarif per item.

    Lapis diturunkan dari kode akar cabang, sehingga katalog lama tetap terbaca.
    """
    from .services.poli_penunjang import estimasi_massal

    akar = induk
    while akar is not None and akar.parent_id:
        akar = akar.parent
    estimasi = estimasi_massal([r['id'] for r in data['results']], visit.penjamin) if data['leaf'] else {}
    for row in data['results']:
        kode_akar = akar.kode if akar else row['kode']
        row['lapis'] = 1 if kode_akar == f'{prefix}lab' else 2
        if data['leaf']:
            row['estimasi'] = estimasi[row['id']]


@login_required
@require_GET
@never_cache
def poli_brosur_penunjang(request, pk):
    """Brosur edukasi penunjang siap cetak untuk satu atau beberapa item katalog Bedah."""
    require_poli_rollout(pk)
    poli = poli_for_pk(pk)
    visit, _workflow = get_visit(pk, request.user, service_line=poli.service_line)
    authorize_step(request.user, visit, 7, 'read')
    if poli.service_line != 'RAJAL_BEDAH':
        raise Http404
    from klinis.models import ItemPenunjang
    from .services import bedah_dokumen, brosur_penunjang

    mentah = list(dict.fromkeys(request.GET.getlist('item')))
    if not 1 <= len(mentah) <= 50 or not all(re.fullmatch(r'[0-9]{1,12}', m) for m in mentah):
        raise Http404
    ada = {i.pk: i for i in ItemPenunjang.objects.select_related('group__parent__parent').filter(
        pk__in=mentah, kode__startswith=poli.katalog_prefix)}
    if len(ada) != len(mentah):
        raise Http404
    return render(request, 'pasien/cetak_brosur_penunjang.html', {
        'kunjungan': visit,
        'pasien': visit.pasien,
        'rs': bedah_dokumen.profil_rs_bedah(visit),
        'brosur': brosur_penunjang.susun([ada[int(m)] for m in mentah], visit.penjamin),
        'tertinjau': brosur_penunjang.TERTINJAU,
        'draf_belum_order': request.GET.get('draf') == '1',
    })


@login_required
@require_GET
@never_cache
def poli_cppt_contoh_pdf(request, pk):
    """PDF contoh pengisian CPPT (Task 16): data contoh, bukan data pasien.

    Tetap lewat ``get_visit`` supaya hanya akun yang berhak membuka episode
    ini yang dapat mengunduhnya, sama seperti ekspor dokumen lain modul ini.
    """
    require_poli_rollout(pk)
    from django.http import HttpResponse
    from pasien.pdf_utils import generate_contoh_cppt_pdf

    get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    response = HttpResponse(generate_contoh_cppt_pdf(), content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename=Contoh_Pengisian_CPPT.pdf'
    return response


@login_required
@require_GET
@never_cache
def poli_lampiran_unduh(request, pk, lampiran_id):
    """Lihat atau unduh lampiran episode ini sebagai PDF (Task 18).

    Hak akses diputuskan ``get_visit`` + ``authorize_step``. Lampiran dicari
    dengan ``kunjungan=visit`` sehingga id milik kunjungan lain tidak pernah
    ditemukan lewat episode ini.
    """
    require_poli_rollout(pk)
    from django.http import HttpResponse
    from .models import LampiranAsesmen
    from .services.igd_attachments import PrivateStorageError
    from .services.lampiran_ekspor import nama_pdf, sebagai_pdf

    visit, _workflow = get_visit(pk, request.user, service_line=poli_for_pk(pk).service_line)
    authorize_step(request.user, visit, 9, 'read')
    record = get_object_or_404(LampiranAsesmen, pk=lampiran_id, kunjungan=visit)
    try:
        isi = sebagai_pdf(record)
    except PrivateStorageError:
        return HttpResponse('Lampiran sementara tidak tersedia.', status=503)
    except ValueError as exc:
        return HttpResponse(str(exc), status=422)
    inline = request.GET.get('mode') != 'unduh'
    response = HttpResponse(isi, content_type='application/pdf')
    response['Content-Disposition'] = (
        f'{"inline" if inline else "attachment"}; filename="{nama_pdf(record)}"'
    )
    response['Cache-Control'] = 'no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_GET
@never_cache
def poli_cppt_pengesahan(request, token):
    """Halaman verifikasi QR pengesahan CPPT (Task 19).

    Wajib login dan hak baca Langkah 9 pada episode catatan. Token yang diubah
    atau bukan milik fitur ini ditolak tanpa membuka data apa pun.
    """
    require_poli_rollout()
    from django.core import signing
    from .services.cppt_pengesahan import verifikasi_token

    try:
        data = verifikasi_token(token)
    except signing.BadSignature:
        return render(request, 'pasien/poli_cppt_verifikasi.html', {'valid': False}, status=400)
    if data is None:
        return render(request, 'pasien/poli_cppt_verifikasi.html', {'valid': False}, status=404)
    visit, _workflow = get_visit(data['kunjungan'].pk, request.user,
                                 service_line=poli_for_pk(data['kunjungan'].pk).service_line)
    authorize_step(request.user, visit, 9, 'read')
    return render(request, 'pasien/poli_cppt_verifikasi.html', {'valid': True, **data})


@login_required
@require_POST
@never_cache
@transaction.atomic
def poli_edukasi_ekspor(request, pk):
    """Ekspor PDF bukti edukasi bertanda tangan dan simpan sebagai lampiran terbatas."""
    require_poli_rollout(pk)
    from .services.edukasi_kardio import ekspor_bukti_bertanda_tangan

    visit, workflow = get_visit(pk, request.user, write=True, lock=True,
                                service_line=poli_for_pk(pk).service_line)
    authorize_step(request.user, visit, 9, 'fill')
    try:
        payload = json.loads(request.body or b'{}')
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Isi permintaan tidak valid.'}, status=400)
    try:
        hasil = ekspor_bukti_bertanda_tangan(
            visit, workflow, request.user,
            payload.get('ttd_penerima'), payload.get('ttd_edukator'))
    except ValidationError as exc:
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)
    return JsonResponse({
        'success': True, **hasil,
        'url': reverse('pasien:poli_lampiran_unduh', args=[visit.pk, hasil['lampiran_id']]),
    })


@login_required
@require_POST
@never_cache
def poli_ai_saran(request, pk, jenis):
    """Saran AI opsional (Task 25). Tidak menyimpan apa pun ke rekam klinis."""
    require_poli_rollout(pk)
    from klinis.services import ai_bedah_draf, ai_poli

    service_line = poli_for_pk(pk).service_line
    fungsi = {
        'diagnosis': ai_poli.saran_diagnosis,
        'keperawatan': ai_poli.saran_keperawatan,
        'evaluasi': ai_poli.saran_evaluasi,
        'brosur': ai_poli.brosur_ai,
    }.get(jenis)
    if fungsi is None and jenis in ai_bedah_draf.JENIS and service_line == 'RAJAL_BEDAH':
        fungsi = partial(ai_bedah_draf.susun, jenis, lokasi=request.POST.get('lokasi', ''))
    if fungsi is None:
        raise Http404('Jenis saran AI tidak dikenal.')
    visit, workflow = get_visit(pk, request.user, service_line=service_line)
    hasil = fungsi(visit, workflow, request.user)
    return JsonResponse(hasil, status=200 if hasil.get('success') else 409)


@login_required
@require_POST
@never_cache
def poli_draf_bedah_simpan(request, pk):
    """Setujui, atau hapus dari brosur, satu draf bantuan AI Langkah 9 Bedah."""
    from klinis.services import ai_bedah_draf

    def tulis(visit, isi):
        if isi.get('hapus'):
            ai_bedah_draf.hapus(visit.pk, request.user, isi['jenis'])
            return {}
        return {'draf': ai_bedah_draf.setujui(
            visit.pk, request.user, isi['jenis'], isi.get('ticket'), isi.get('butir'))}

    return _tulis_asuhan(request, pk, {'jenis'}, {'ticket', 'butir', 'hapus'}, tulis)


@login_required
@require_POST
@never_cache
def poli_brosur_kirim_wa(request, pk):
    """Kirim pemberitahuan umum brosur edukasi Poli Bedah lewat WhatsApp (tanpa diagnosis)."""
    from django.utils import timezone
    from akreditasi.models import RumahSakitProfile
    from .services import whatsapp

    require_poli_rollout(pk)
    poli = poli_for_pk(pk)
    if poli.service_line != 'RAJAL_BEDAH':
        raise Http404
    visit, _workflow = get_visit(pk, request.user, service_line=poli.service_line)
    authorize_step(request.user, visit, 9, 'fill')
    back = f'{reverse("pasien:poli_workflow", args=[visit.pk])}?step=9&lapis=12'
    nomor = (visit.pasien.no_hp or '').strip()
    if not nomor:
        messages.error(request, 'Nomor WhatsApp pasien belum tercatat.')
        return redirect(back)
    rs = RumahSakitProfile.objects.first()
    nama_rs = (rs.name if rs is not None and rs.name else 'Rumah Sakit')
    req_id = (request.POST.get('request_id') or timezone.localdate().isoformat()).strip()[:64]
    pesan = (
        f'Yth. Bapak/Ibu, materi brosur edukasi pelayanan rawat jalan Anda telah disiapkan '
        f'oleh {nama_rs}. Silakan terima lembar cetak dari petugas poli atau hubungi '
        f'layanan rumah sakit bila membutuhkan penjelasan ulang.'
    )
    hasil = whatsapp.kirim_pesan_wa(
        nomor, pesan, jenis_pesan='BROSUR_EDUKASI', kunjungan=visit,
        idempotency_key=f'brosur-bedah-{visit.pk}-{req_id}',
    )
    mode = hasil.get('mode')
    if mode in ('fonnte', 'waba'):
        messages.success(request, 'Pemberitahuan brosur edukasi dikirim ke WhatsApp pasien.')
    elif mode == 'simulated':
        messages.info(request, 'Mode simulasi: pemberitahuan brosur edukasi dicatat tanpa pengiriman keluar.')
    elif mode == 'throttled':
        messages.warning(request, 'Pengiriman dibatasi sementara karena batas frekuensi pesan. Coba lagi nanti.')
    elif mode == 'duplicate':
        messages.info(request, 'Pemberitahuan brosur edukasi ini sudah dikirim sebelumnya.')
    else:
        messages.error(request, 'Pengiriman pemberitahuan brosur edukasi gagal.')
    return redirect(back)
