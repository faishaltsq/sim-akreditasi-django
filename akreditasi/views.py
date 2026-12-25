import json
import logging
from functools import wraps
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db import transaction
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum, F, Avg, Exists, OuterRef
from django.db.models.deletion import ProtectedError
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from .models import (
    Category, StandardItem, QualityRecord,
    EvidenceReq, EvidenceFile, UnitKerja, Framework, AuditLog, RumahSakitProfile,
    active_framework,
)
from .forms import StandardItemForm, QualityRecordForm, UnitKerjaForm, EvidenceFileUploadForm
from .supabase_storage import upload_to_supabase_storage
from .file_security import validate_uploaded_file, sanitize_filename
from .input_parsing import bad_request_json, json_body, parse_int
from .instrumen_2024 import sort_standards

logger = logging.getLogger(__name__)

# STARKES 2024 installs 800 EP. Rendering all of them in one response makes
# the page heavy and unusable, so the EP list is paginated.
EP_PAGE_SIZE = 50


def custom_csrf_failure(request, reason=""):
    """
    CSRF failure view kustom:
    Jika request adalah API/AJAX (mengakses /ai/ atau /api/ atau accept json),
    kembalikan JsonResponse 403. Jika view biasa, kembalikan halaman CSRF default Django.

    Kasus khusus: POST duplikat saat login (double-tap tombol Masuk di jaringan
    lambat). Login pertama sukses dan memutar token CSRF, sehingga POST kedua
    membawa token lama dan ditolak middleware — padahal user sudah berhasil
    masuk. Alih-alih menampilkan 403, arahkan user ke dashboard.
    """
    # Formulir survei publik: tanpa login dan tanpa tautan aplikasi.
    match = getattr(request, 'resolver_match', None)
    if match and match.url_name == 'proker_survei_publik':
        from akreditasi.proker_views_survei import halaman_csrf_gagal
        return halaman_csrf_gagal(request, match.kwargs['token'])

    is_api = (
        request.path.startswith('/ai/') or
        request.path.startswith('/api/') or
        request.headers.get('x-requested-with') == 'XMLHttpRequest' or
        'application/json' in request.headers.get('accept', '') or
        'application/json' in request.headers.get('content-type', '')
    )
    if is_api:
        return JsonResponse({
            'success': False,
            'error': 'Token keamanan (CSRF) tidak valid atau kedaluwarsa. Harap muat ulang halaman.',
            'csrf_error': True
        }, status=403)

    if (
        request.method == 'POST'
        and request.path == '/accounts/login/'
        and request.user.is_authenticated
    ):
        # Login pertama sudah sukses; POST kedua ini double-submit yang tertinggal.
        # POST membawa hidden 'next', GET jarang ada pada double-submit.
        redirect_to = request.POST.get('next') or request.GET.get('next') or ''
        if not url_has_allowed_host_and_scheme(redirect_to, allowed_hosts=None):
            # Kosong / lintas-origin -> dashboard bawaan (bisa berupa nama URL,
            # resolve lewat redirect(), bukan HttpResponseRedirect literal).
            redirect_to = settings.LOGIN_REDIRECT_URL
        return redirect(redirect_to)

    from django.views.csrf import csrf_failure as django_csrf_failure
    return django_csrf_failure(request, reason=reason)


from .file_security import validate_uploaded_file, sanitize_filename

from . import catalogue


def _can_edit(user):
    """Role yang boleh create/edit/delete EP (bukan Asesor, bukan Nakes)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    p = getattr(user, 'profile', None)
    return p and p.can_edit


def _is_nakes_or_admin(user):
    """Nakes sendiri atau Admin."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    p = getattr(user, 'profile', None)
    return p and p.role in ('SUPER_ADMIN', 'ADMIN_RS', 'STAF_NAKES')


editor_required = user_passes_test(_can_edit, login_url='/accounts/login/')
nakes_or_admin = user_passes_test(_is_nakes_or_admin, login_url='/accounts/login/')


def require_permission(perm_code):
    """Gate berbasis kode izin (RolePermissionConfig / custom_permissions).

    - Anonim  -> redirect ke LOGIN_URL (perilaku login_required).
    - Terautentikasi tanpa izin -> PermissionDenied (HTTP 403), bukan 302.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(f"{settings.LOGIN_URL}?next={request.path}")
            profile = getattr(request.user, 'profile', None)
            if request.user.is_superuser or (profile and profile.has_permission(perm_code)):
                return view_func(request, *args, **kwargs)
            raise PermissionDenied(
                f"Anda tidak memiliki izin '{perm_code}' untuk mengakses halaman ini."
            )
        return _wrapped
    return decorator


def _can_modify_ep(user, standard_item) -> bool:
    """
    Cek hak modifikasi EP (IDOR & unit-scope guard).
    Admin/SuperAdmin: always True.
    Unit-scoped: hanya jika pokja + sub_standard terdaftar di standar_terkait unit.
    """
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    p = getattr(user, 'profile', None)
    if not p:
        return False
    if p.role in ('SUPER_ADMIN', 'ADMIN_RS', 'SURVEYOR_INTERNAL', 'KOORDINATOR_POKJA'):
        return True
    if p.is_unit_scoped and p.unit_kerja:
        mapping = p.unit_kerja.standar_terkait or {}
        cat_code = standard_item.category.code
        if cat_code not in mapping:
            return False
        allowed_subs = mapping[cat_code]
        return not allowed_subs or standard_item.sub_standard in allowed_subs
    return True


def _is_manager_role(user) -> bool:
    """True untuk role yang berhak melihat data agregat (rekap, auto-scoring)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    p = getattr(user, 'profile', None)
    return p and p.role in ('SUPER_ADMIN', 'ADMIN_RS', 'KEPALA_UNIT', 'KOORDINATOR_POKJA')


def _get_mutu_renstra_charts_context(request, profile, db_roadmaps, renstra_years):
    """Aggregate monthly indicators (Jan-Dec), multi-year trend, recap matrix
    and 5-year Renstra data for Dashboard charts."""
    import json as _json
    from .risiko_models import IndikatorMutu, CatatanIndikator
    from .models import UnitKerja

    def _tercapai(val, target, arah):
        # MAX = lower is better (e.g. waktu tunggu); MIN = higher is better
        return val <= target if arah == 'MAX' else val >= target

    mutu_jenis = request.GET.get('mutu_jenis', '')
    mutu_unit = request.GET.get('mutu_unit', '')
    try:
        mutu_tahun = int(request.GET.get('mutu_tahun', '2026'))
    except (ValueError, TypeError):
        mutu_tahun = 2026
    try:
        mutu_indikator_id = int(request.GET.get('mutu_indikator') or 0)
    except (ValueError, TypeError):
        mutu_indikator_id = 0

    # Lingkup = GABUNGAN dua sumber (lihat indikator_dashboard): batas
    # unit/subtree dari indikator_aktif_scoped() ditambah INM yang dipetakan
    # ke unit/role. INM nasional ber-unit NULL dikecualikan oleh sumber pertama,
    # jadi irisan keduanya justru menghapus INM yang sah.
    from .akses_indikator import indikator_aktif_scoped
    from .indikator_views import inm_qs_for_user
    from .risiko_models import InmUnitMapping
    _scoped = indikator_aktif_scoped(profile)
    if profile and profile.is_unit_scoped and InmUnitMapping.objects.exists():
        _mapped = inm_qs_for_user(profile, IndikatorMutu.objects.filter(aktif=True))
        ind_qs = (IndikatorMutu.objects.filter(aktif=True)
                  .filter(Q(pk__in=_scoped.values('pk')) | Q(pk__in=_mapped.values('pk'))))
    else:
        ind_qs = _scoped
    if mutu_unit and not (profile and profile.is_unit_scoped):
        ind_qs = ind_qs.filter(unit_id=mutu_unit)

    if mutu_jenis:
        # Canonical tier codes (INM/IMRS/IMU) must reach the legacy rows the DB actually stores
        _JENIS_MAP = {'INM': ['INM', 'NASIONAL'], 'IMRS': ['IMRS', 'IMP_RS'], 'IMU': ['IMU', 'IMP_UNIT']}
        ind_qs = ind_qs.filter(jenis__in=_JENIS_MAP.get(mutu_jenis, [mutu_jenis]))

    # Tiga tier kanonik. Kode legacy (IMP_RS / IMP_UNIT / NASIONAL) tidak
    # ditawarkan terpisah: _JENIS_MAP sudah memetakannya ke tier yang sama,
    # dan dua entri dropdown yang berperilaku beda untuk hal yang sama
    # membingungkan pengguna.
    _TIER_CHOICES = [
        ('INM',  'INM — Indikator Nasional Mutu'),
        ('IMRS', 'IMRS — Indikator Mutu Rumah Sakit'),
        ('IMU',  'IMU — Indikator Mutu Unit'),
    ]

    # Setiap indikator pada filter tetap muncul di dropdown; yang belum punya
    # pengukuran tahun ini diberi penanda, bukan disembunyikan. Menyembunyikan
    # indikator tanpa data membuat unit mengira indikatornya tidak ada.
    _data_ids = set(
        CatatanIndikator.objects.filter(tahun=mutu_tahun, indikator__in=ind_qs)
        .values_list('indikator_id', flat=True).distinct()
    )
    mutu_indikator_choices = list(
        ind_qs.annotate(
            punya_data=Exists(
                CatatanIndikator.objects.filter(indikator=OuterRef('pk'), tahun=mutu_tahun)
            )
        ).order_by('jenis', 'kode_indikator')
    )
    selected_indikator = next((i for i in mutu_indikator_choices if i.pk == mutu_indikator_id), None)

    # A stale id carried over from another category/unit/year must not survive into the
    # client context: MUTU_IND_ID drives the drill-down modal and its "Buat PDCA" link,
    # so an unresolved id would make the page act on an indicator the filter excludes.
    filter_mutu_indikator = selected_indikator.pk if selected_indikator else 0

    chart_qs = IndikatorMutu.objects.filter(pk=selected_indikator.pk) if selected_indikator else ind_qs
    filtered_ind_ids = list(chart_qs.values_list('id', flat=True))

    if selected_indikator:
        chart_target_val = round(float(selected_indikator.target_nilai), 1)
        arah_target = getattr(selected_indikator, 'arah_target', 'MIN')
    else:
        avg_target_raw = chart_qs.aggregate(avg=Avg('target_nilai'))['avg']
        chart_target_val = round(float(avg_target_raw), 1) if avg_target_raw else 80.0
        arah_target = 'MIN'

    BULAN_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']

    # 1. Monthly chart (Jan - Des) for the selected filter set.
    #
    # Every measurement is converted to that indicator's own capaian first, then
    # averaged. Summing numerators and denominators across indicators is wrong:
    # it weights a high-volume indicator over a small one and mixes units
    # (percent, per-1000, counts), so one big denominator can drag the whole
    # month down even when every indicator hit its own target.
    month_samples = {}
    for c in CatatanIndikator.objects.filter(
            indikator_id__in=filtered_ind_ids, tahun=mutu_tahun
    ).select_related('indikator').order_by('bulan', 'indikator__kode_indikator'):
        if not c.nilai_denominator or c.nilai_denominator <= 0:
            continue
        month_samples.setdefault(c.bulan, []).append(round(float(c.nilai_capaian), 1))

    month_data_map = {
        m: round(sum(vals) / len(vals), 1) for m, vals in month_samples.items() if vals
    }

    # Per-month tooltip detail: how many measurements back each average, and which
    # indicators missed their own target that month (the reason a bar is red).
    # Tooltip detail: which indicators produced this month's average, each with
    # its own capaian, unit and target. Without this the hover showed a number
    # nobody could trace back to a measurement.
    chart_mutu_meta = [None] * 12
    for m, caps in month_samples.items():
        rows = []
        for c in CatatanIndikator.objects.filter(
                indikator_id__in=filtered_ind_ids, tahun=mutu_tahun, bulan=m
        ).select_related('indikator').order_by('indikator__kode_indikator'):
            if not c.nilai_denominator or c.nilai_denominator <= 0:
                continue
            ind = c.indikator
            rows.append({
                'kode': ind.kode_indikator,
                'nama': ind.nama_indikator,
                'capaian': round(float(c.nilai_capaian), 1),
                'target': round(float(ind.target_nilai), 1),
                'satuan': ind.satuan or '%',
                'ok': c.tercapai,
                'num': str(c.nilai_numerator),
                'den': str(c.nilai_denominator),
            })
        if not rows:
            continue
        chart_mutu_meta[m - 1] = {
            'n': len(rows),
            'ok': sum(1 for r in rows if r['ok']),
            'mean': round(sum(vals) / len(vals), 1) if (vals := month_samples.get(m)) else None,
            'rows': rows[:8],
            'more': max(0, len(rows) - 8),
        }

    chart_mutu_bulanan_data = []
    chart_mutu_colors = []
    has_monthly_data = False
    for m in range(1, 13):
        val = month_data_map.get(m)
        chart_mutu_bulanan_data.append(val)
        if val is None:
            chart_mutu_colors.append('rgba(203, 213, 225, 0.4)')
        else:
            has_monthly_data = True
            chart_mutu_colors.append('#198754' if _tercapai(val, chart_target_val, arah_target) else '#dc3545')

    # 2. Multi-year trend + recap matrix: current year and the 4 before it.
    # Same rule as the monthly series: average per-indicator capaian, never a
    # pooled numerator/denominator ratio.
    trend_years = list(range(mutu_tahun - 4, mutu_tahun + 1))
    yearly_samples = {}
    matrix_map = {}
    for c in CatatanIndikator.objects.filter(
            indikator_id__in=filtered_ind_ids, tahun__in=trend_years
    ).only('tahun', 'bulan', 'nilai_numerator', 'nilai_denominator',
           'indikator__tipe_pengukuran', 'indikator__faktor_pengali'):
        if not c.nilai_denominator or c.nilai_denominator <= 0:
            continue
        yearly_samples.setdefault((c.tahun, c.bulan), []).append(float(c.nilai_capaian))

    for (y, m), caps in yearly_samples.items():
        if caps:
            matrix_map[(y, m)] = round(sum(caps) / len(caps), 1)

    yearly_map = {}
    for (y, _m), pct in matrix_map.items():
        yearly_map.setdefault(y, []).append(pct)

    chart_tahunan_data = []
    chart_tahunan_colors = []
    for y in trend_years:
        vals = yearly_map.get(y, [])
        if vals:
            avg_y = round(sum(vals) / len(vals), 1)
            chart_tahunan_data.append(avg_y)
            chart_tahunan_colors.append('#198754' if _tercapai(avg_y, chart_target_val, arah_target) else '#dc3545')
        else:
            chart_tahunan_data.append(None)
            chart_tahunan_colors.append('rgba(203, 213, 225, 0.4)')

    matrix_rows = []
    for y in reversed(trend_years):
        cells = []
        for m in range(1, 13):
            v = matrix_map.get((y, m))
            cells.append({'val': v, 'ok': (None if v is None else _tercapai(v, chart_target_val, arah_target))})
        vals = [c['val'] for c in cells if c['val'] is not None]
        matrix_rows.append({
            'year': y,
            'months': cells,
            'avg': round(sum(vals) / len(vals), 1) if vals else None,
        })

    # 3. Renstra Multi-Year Target vs Realization (2026 - 2030)
    renstra_years_list = [2026, 2027, 2028, 2029, 2030]
    renstra_targets_map = {2026: 75.0, 2027: 80.0, 2028: 85.0, 2029: 90.0, 2030: 95.0}
    for rm in db_roadmaps:
        if rm.tahun in renstra_targets_map and getattr(rm, 'target_persen', None):
            renstra_targets_map[rm.tahun] = float(rm.target_persen)

    renstra_targets_series = [renstra_targets_map[yr] for yr in renstra_years_list]
    renstra_actual_series = []
    for yr in renstra_years_list:
        yr_stat = next((y for y in renstra_years if y['year'] == yr), None)
        if yr_stat and yr_stat['has_data']:
            renstra_actual_series.append(yr_stat['avg_capaian'])
        else:
            renstra_actual_series.append(None)

    current_year_stat = next((y for y in renstra_years if y['year'] == mutu_tahun), None)
    kpi_mutu_avg = current_year_stat['avg_capaian'] if current_year_stat else 0.0
    kpi_mutu_tercapai = current_year_stat['tercapai'] if current_year_stat else 0
    kpi_mutu_total = current_year_stat['total_catatan'] if current_year_stat else 0

    # Renstra tooltip detail: what backs each year's realisation.
    renstra_meta = {}
    for yr in renstra_years_list:
        stat = next((y for y in renstra_years if y['year'] == yr), None)
        renstra_meta[yr] = None if not stat else {
            'label': stat['label'],
            'avg': stat['avg_capaian'],
            'tercapai': stat['tercapai'],
            'total': stat['total_catatan'],
            'has_data': stat['has_data'],
            'target': renstra_targets_map[yr],
        }

    # Yearly tooltip detail: which months contributed and what the range was.
    chart_tahunan_meta = {}
    for y in trend_years:
        vals = yearly_map.get(y, [])
        if not vals:
            chart_tahunan_meta[y] = None
            continue
        chart_tahunan_meta[y] = {
            'n': len(vals),
            'min': min(vals),
            'max': max(vals),
            'months': sorted({
                m for (yy, m) in matrix_map if yy == y
            }),
        }

    return {
        'filter_mutu_jenis': mutu_jenis,
        'filter_mutu_unit': mutu_unit,
        'filter_mutu_tahun': mutu_tahun,
        'filter_mutu_indikator': filter_mutu_indikator,
        'mutu_tahun_choices': renstra_years_list,
        'mutu_jenis_choices': _TIER_CHOICES,
        'mutu_units_choices': UnitKerja.objects.filter(is_active=True).order_by('code'),
        'mutu_indikator_choices': mutu_indikator_choices,
        'mutu_indikator_terpilih': selected_indikator,
        'mutu_arah_target': arah_target,
        'bulan_labels': BULAN_SHORT,
        'chart_mutu_labels_json': _json.dumps(BULAN_SHORT),
        'chart_mutu_data_json': _json.dumps(chart_mutu_bulanan_data),
        'chart_mutu_colors_json': _json.dumps(chart_mutu_colors),
        'chart_mutu_target_val': chart_target_val,
        'chart_mutu_target_val_json': _json.dumps(chart_target_val),
        'chart_mutu_target_line_json': _json.dumps([chart_target_val] * 12),
        'chart_mutu_meta_json': _json.dumps(chart_mutu_meta),
        'chart_mutu_nama_json': _json.dumps(
            (f"[{selected_indikator.kode_indikator}] {selected_indikator.nama_indikator}"
             if selected_indikator else 'Rata-rata seluruh indikator terfilter')
        ),
        'chart_mutu_rumus_json': _json.dumps(
            (f"{selected_indikator.numerator} ÷ {selected_indikator.denominator} × 100"
             if selected_indikator else '')
        ),
        'has_monthly_data': has_monthly_data,
        'chart_tahunan_years_json': _json.dumps(trend_years),
        'chart_tahunan_data_json': _json.dumps(chart_tahunan_data),
        'chart_tahunan_colors_json': _json.dumps(chart_tahunan_colors),
        'matrix_rows': matrix_rows,
        'chart_renstra_years_json': _json.dumps(renstra_years_list),
        'chart_renstra_targets_json': _json.dumps(renstra_targets_series),
        'chart_renstra_actuals_json': _json.dumps(renstra_actual_series),
        'chart_renstra_targets_map_json': _json.dumps(renstra_targets_map),
        'chart_renstra_meta_json': _json.dumps({str(k): v for k, v in renstra_meta.items()}),
        'chart_tahunan_meta_json': _json.dumps({str(k): v for k, v in chart_tahunan_meta.items()}),
        'kpi_mutu_avg': kpi_mutu_avg,
        'kpi_mutu_tercapai': kpi_mutu_tercapai,
        'kpi_mutu_total': kpi_mutu_total,
    }


# ==============================================================================
# 1. DASHBOARD UTAMA (SIK AP Overview)
# ==============================================================================
@login_required
def api_mutu_indikator(request):
    """AJAX: opsi dropdown Indikator Mutu untuk toolbar dashboard.

    Memakai ulang filter unit-scope yang sama dengan _get_mutu_renstra_charts_context
    agar pengguna unit tidak pernah melihat indikator unit lain.
    """
    from .risiko_models import IndikatorMutu, CatatanIndikator

    profile = getattr(request.user, 'profile', None)
    jenis = request.GET.get('jenis', '')
    try:
        tahun = int(request.GET.get('tahun') or 2026)
    except (ValueError, TypeError):
        tahun = 2026

    qs = IndikatorMutu.objects.filter(aktif=True)
    from .indikator_views import inm_qs_for_user
    if profile and profile.is_unit_scoped and profile.unit_kerja:
        qs = inm_qs_for_user(profile, qs)
    if jenis:
        _JENIS_MAP = {'INM': ['INM', 'NASIONAL'], 'IMRS': ['IMRS', 'IMP_RS'], 'IMU': ['IMU', 'IMP_UNIT']}
        qs = qs.filter(jenis__in=_JENIS_MAP.get(jenis, [jenis]))

    qs = qs.annotate(punya_data=Exists(
        CatatanIndikator.objects.filter(indikator=OuterRef('pk'), tahun=tahun)
    )).order_by('jenis', 'kode_indikator')

    return JsonResponse({'indikator': [
        {'id': i.pk, 'kode': i.kode_indikator, 'nama': i.nama_indikator,
         'punya_data': bool(i.punya_data)}
        for i in qs
    ]})


@login_required
def dashboard(request):
    profile = getattr(request.user, 'profile', None)

    # Renstra 2026–2030: kalkulasi ringkasan indikator mutu per tahun (dynamic DB)
    from .risiko_models import IndikatorMutu, CatatanIndikator, RenstraRoadmap
    from django.db.models import ExpressionWrapper, DecimalField
    renstra_years = []
    total_indikator = IndikatorMutu.objects.filter(aktif=True).count()

    # DB-driven roadmap with fallback to static defaults
    db_roadmaps = list(RenstraRoadmap.objects.filter(aktif=True).order_by('urutan', 'tahun'))
    if db_roadmaps:
        year_sources = [(rm.tahun, rm.isu_strategis, rm.ikon, rm.warna_hex) for rm in db_roadmaps]
    else:
        # ponytail: static fallback — remove when DB is always seeded
        year_sources = [
            (2026, 'Consolidation & Digital Foundation', 'bi-cpu', '#0d6efd'),
            (2027, 'Service Modernization & Cost Containment', 'bi-gear-wide-connected', '#6f42c1'),
            (2028, 'Capacity Expansion & Clinical Excellence', 'bi-hospital', '#198754'),
            (2029, 'Market Leadership & Sustainability', 'bi-tree', '#20c997'),
            (2030, 'Regional Benchmark & Well-being', 'bi-trophy', '#fd7e14'),
        ]

    for yr, label, icon, color in year_sources:
        catatan_yr = CatatanIndikator.objects.filter(tahun=yr)
        total_catatan = catatan_yr.count()
        tercapai = catatan_yr.filter(
            nilai_numerator__gte=F('indikator__target_nilai') * F('nilai_denominator') / 100
        ).count() if total_catatan > 0 else 0
        avg_capaian = 0
        if total_catatan > 0:
            avg_raw = catatan_yr.annotate(
                pct=ExpressionWrapper(
                    F('nilai_numerator') * 100 / F('nilai_denominator'),
                    output_field=DecimalField()
                )
            ).aggregate(avg=Avg('pct'))['avg']
            avg_capaian = round(float(avg_raw), 1) if avg_raw else 0
        renstra_years.append({
            'year': yr,
            'label': label,
            'icon': icon,
            'color': color,
            'total_catatan': total_catatan,
            'tercapai': tercapai,
            'avg_capaian': avg_capaian,
            'total_indikator': total_indikator,
            'has_data': total_catatan > 0,
        })

    # Data grafik capaian mutu bulanan & perkembangan Renstra
    mutu_chart_ctx = _get_mutu_renstra_charts_context(request, profile, db_roadmaps, renstra_years)

    # ===== MODE UNIT-SCOPED: user punya unit_kerja & bukan admin/direktur =====
    if profile and profile.is_unit_scoped and profile.unit_kerja:
        unit = profile.unit_kerja
        # Kumpulkan unit ini + child units-nya agar EP dari sub-unit juga masuk
        unit_ids = [unit.id] + list(UnitKerja.objects.filter(parent=unit).values_list('id', flat=True))

        items = StandardItem.objects.filter(
            record__unit_id__in=unit_ids
        ).select_related('category', 'record__unit').prefetch_related('evidence_reqs__files')
        total_ep = items.count()

        total_possible_score = total_ep * 10
        total_current_score = sum(i.record.score if hasattr(i, 'record') and i.record else 0 for i in items)
        capaian_rata_rata = round((total_current_score / total_possible_score) * 100, 1) if total_possible_score > 0 else 0

        # Dokumen terunggah vs target
        unit_reqs = EvidenceReq.objects.filter(standard_item__record__unit_id__in=unit_ids)
        total_target_dokumen = unit_reqs.count()
        total_uploaded_dokumen = EvidenceFile.objects.filter(
            requirement__standard_item__record__unit_id__in=unit_ids
        ).values('requirement_id').distinct().count()

        # Status EP
        count_tercapai = QualityRecord.objects.filter(unit_id__in=unit_ids, score=10).count()
        count_proses = QualityRecord.objects.filter(unit_id__in=unit_ids, score=5).count()
        count_belum = total_ep - (count_tercapai + count_proses)
        if total_ep > 0:
            pct_tercapai = round((count_tercapai / total_ep) * 100, 1)
            pct_proses = round((count_proses / total_ep) * 100, 1)
            pct_belum = round((count_belum / total_ep) * 100, 1)
        else:
            pct_tercapai = pct_proses = pct_belum = 0

        # Risiko unit — skor = dampak * probabilitas
        from .risiko_models import RisikoUnit
        from django.db.models import ExpressionWrapper, IntegerField
        risiko_unit = RisikoUnit.objects.filter(unit_id__in=unit_ids)
        total_risiko = risiko_unit.count()
        # Risiko tinggi: dampak >= 4 dan probabilitas >= 3, atau kombinasi skor >= 12
        risiko_tinggi = risiko_unit.filter(
            dampak__gte=3, probabilitas__gte=3
        ).count()

        # PDCA siklus breakdown — untuk widget Dashboard Unit
        risiko_plan = risiko_unit.filter(status='PLAN').count()
        risiko_do   = risiko_unit.filter(status='DO').count()
        risiko_rtl  = risiko_unit.filter(status__in=['SELESAI', 'ACCEPTED']).count()

        # Aktivitas terkini unit
        aktivitas_terkini = AuditLog.objects.filter(
            Q(user=request.user) | Q(detail__icontains=unit.name)
        ).order_by('-timestamp')[:5]

        context = {
            'rs_profile': RumahSakitProfile.get_default(),
            'unit_dashboard': True,
            'unit': unit,
            'total_ep': total_ep,
            'capaian_rata_rata': capaian_rata_rata,
            'total_uploaded_dokumen': total_uploaded_dokumen,
            'total_target_dokumen': total_target_dokumen,
            'count_tercapai': count_tercapai,
            'count_proses': count_proses,
            'count_belum': count_belum,
            'pct_tercapai': pct_tercapai,
            'pct_proses': pct_proses,
            'pct_belum': pct_belum,
            'total_risiko': total_risiko,
            'risiko_tinggi': risiko_tinggi,
            'risiko_plan': risiko_plan,
            'risiko_do': risiko_do,
            'risiko_rtl': risiko_rtl,
            'aktivitas_terkini': aktivitas_terkini,
            'renstra_years': renstra_years,
        }
        context.update(mutu_chart_ctx)
        return render(request, 'akreditasi/dashboard.html', context)

    # ===== MODE GLOBAL: Admin / Direktur / user tanpa unit_kerja =====

    # Cache seluruh dashboard context selama 5 menit (kunci per framework)
    from django.core.cache import cache
    _cache_key = 'dashboard_global_context'
    cached_ctx = cache.get(_cache_key)

    if cached_ctx is not None:
        # Gabungkan renstra_years & grafik mutu yang real-time ke cached ctx
        cached_ctx['renstra_years'] = renstra_years
        cached_ctx.update(mutu_chart_ctx)
        return render(request, 'akreditasi/dashboard.html', cached_ctx)

    rs_profile = RumahSakitProfile.get_default()
    framework = Framework.active()
    categories = Category.objects.all().order_by('order')

    all_items = StandardItem.objects.select_related('category', 'record__unit').prefetch_related('evidence_reqs__files')
    total_ep = all_items.count()

    total_possible_score = total_ep * 10
    total_current_score = sum(getattr(i, 'record', None).score if hasattr(i, 'record') and i.record else 0 for i in all_items)
    capaian_rata_rata = round((total_current_score / total_possible_score) * 100, 1) if total_possible_score > 0 else 0

    # Total Dokumen: file bukti terunggah vs target (total evidence requirements)
    all_reqs = EvidenceReq.objects.all()
    total_target_dokumen = all_reqs.count()
    total_uploaded_dokumen = EvidenceFile.objects.filter(requirement__isnull=False).values('requirement_id').distinct().count()

    # Evaluasi PDCA: % EP yang sudah masuk tahap Check atau Action
    ep_check_action = QualityRecord.objects.filter(
        Q(eval_notes__isnull=False, eval_notes__gt='') |
        Q(action_plan__isnull=False, action_plan__gt='') |
        Q(score__gt=0)
    ).count()
    persen_evaluasi_pdca = round((ep_check_action / total_ep) * 100, 1) if total_ep > 0 else 0

    # Anggaran RKA
    total_anggaran = QualityRecord.objects.aggregate(total=Sum('est_cost'))['total'] or 0
    anggaran_capex = QualityRecord.objects.filter(
        Q(budget_source__icontains='Capex') | Q(budget_source__icontains='Sarpras')
    ).aggregate(total=Sum('est_cost'))['total'] or 0
    anggaran_opex = max(0, float(total_anggaran) - float(anggaran_capex))
    non_biaya_count = QualityRecord.objects.filter(est_cost=0).count()

    # Data Pie Chart "Status Kepatuhan EP"
    count_tercapai = QualityRecord.objects.filter(score=10).count()
    count_proses = QualityRecord.objects.filter(score=5).count()
    count_belum = total_ep - (count_tercapai + count_proses)
    if total_ep > 0:
        pct_tercapai = round((count_tercapai / total_ep) * 100, 1)
        pct_proses = round((count_proses / total_ep) * 100, 1)
        pct_belum = round((count_belum / total_ep) * 100, 1)
    else:
        pct_tercapai = pct_proses = pct_belum = 0

    # Aktivitas Terkini (5 log audit terbaru)
    aktivitas_terkini = AuditLog.objects.select_related('user').order_by('-timestamp')[:5]

    # Struktur Unit Kerja RS untuk Dashboard (Pohon Hierarki)
    root_units = UnitKerja.objects.filter(level=1).prefetch_related('children__children').order_by('code')
    total_units_count = UnitKerja.objects.count()

    context = {
        'rs_profile': rs_profile,
        'framework': framework,
        'categories': categories,
        'total_ep': total_ep,
        'capaian_rata_rata': capaian_rata_rata,
        'total_uploaded_dokumen': total_uploaded_dokumen,
        'total_target_dokumen': total_target_dokumen,
        'persen_evaluasi_pdca': persen_evaluasi_pdca,
        'ep_check_action': ep_check_action,
        'total_anggaran': float(total_anggaran),
        'anggaran_capex': float(anggaran_capex),
        'anggaran_opex': float(anggaran_opex),
        'non_biaya_count': non_biaya_count,
        'count_tercapai': count_tercapai,
        'count_proses': count_proses,
        'count_belum': count_belum,
        'pct_tercapai': pct_tercapai,
        'pct_proses': pct_proses,
        'pct_belum': pct_belum,
        'aktivitas_terkini': aktivitas_terkini,
        'root_units': root_units,
        'total_units_count': total_units_count,
        'renstra_years': renstra_years,
    }
    context.update(mutu_chart_ctx)
    cache.set(_cache_key, context, 300)
    return render(request, 'akreditasi/dashboard.html', context)


# ==============================================================================
# 2. HALAMAN INTI: MATRIKS PDCA (Detail Per Pokja & Standar)
# ==============================================================================
@login_required
def matriks_pdca(request):
    framework = catalogue.select_catalogue_for_read(
        request.user, framework_id=request.GET.get('framework') or None
    )
    categories = catalogue.scope_categories(framework).order_by('order')
    if not categories.exists():
        return render(request, 'akreditasi/empty.html')

    # --- Unit-scoped filtering ---
    is_unit_scoped = False
    unit_standar_map = {}
    user_unit = None
    # ``profile`` hanya ada untuk user yang punya UserProfile. Superuser atau
    # akun yang baru dibuat (mis. lewat shell/import) tidak punya, dan dulu
    # AttributeError di sini tertangkap ``except Exception`` lalu berubah jadi
    # 403 — halaman matriks jadi tidak bisa dibuka sama sekali oleh admin.
    profile = getattr(request.user, 'profile', None)
    if profile is not None and profile.is_unit_scoped and profile.unit_kerja:
        is_unit_scoped = True
        user_unit = profile.unit_kerja
        unit_standar_map = user_unit.standar_terkait or {}
        if unit_standar_map:
            allowed_codes = list(unit_standar_map.keys())
            categories = categories.filter(code__in=allowed_codes)

    selected_cat_id = request.GET.get('cat')
    selected_sub = request.GET.get('sub', 'ALL')
    selected_unit_id = request.GET.get('unit', 'ALL')

    if selected_cat_id:
        active_category = get_object_or_404(
            catalogue.scope_categories(framework), id=selected_cat_id
        )
    else:
        active_category = categories.first()

    # Ambil list sub-standar unik di Pokja ini untuk filter.
    # Diurutkan natural: "PKPO 3" harus muncul sebelum "PKPO 3.1", dan
    # "PPI 2" sebelum "PPI 10" — .order_by() lexikografis men Reversed.
    sub_standards = sort_standards(
        catalogue.scope_items(framework).filter(category=active_category)
        .values_list('sub_standard', flat=True)
        .distinct()
    )

    # Jika unit-scoped, filter sub_standards hanya yang ada di standar_terkait
    if is_unit_scoped and active_category.code in unit_standar_map:
        allowed_subs = unit_standar_map[active_category.code]
        sub_standards = [s for s in sub_standards if s in allowed_subs]

    items_qs = active_category.items.prefetch_related(
        'evidence_reqs__files',
        'record__unit'
    ).order_by('order', 'code')

    # Jika unit-scoped, filter items hanya sub_standard yang diizinkan
    if is_unit_scoped and active_category.code in unit_standar_map:
        allowed_subs = unit_standar_map[active_category.code]
        items_qs = items_qs.filter(sub_standard__in=allowed_subs)

    if selected_sub != 'ALL':
        items_qs = items_qs.filter(sub_standard=selected_sub)

    if selected_unit_id != 'ALL':
        items_qs = items_qs.filter(record__unit_id=selected_unit_id)

    items = list(items_qs)

    # Kalkulasi metriks pokja aktif
    total_possible = len(items) * 10
    total_score = sum(getattr(item, 'record', None).score if hasattr(item, 'record') and item.record else 0 for item in items)
    percentage = round((total_score / total_possible) * 100) if total_possible > 0 else 0

    # Unit-scoped: lock ke unit sendiri; admin: tampilkan semua
    if is_unit_scoped:
        units = UnitKerja.objects.filter(id=user_unit.id)
        selected_unit_id = str(user_unit.id)
    else:
        units = UnitKerja.objects.all().order_by('code')

    context = {
        'categories': categories,
        'active_category': active_category,
        'sub_standards': sub_standards,
        'selected_sub': selected_sub,
        'selected_unit_id': selected_unit_id,
        'units': units,
        'items': items,
        'total_possible': total_possible,
        'total_score': total_score,
        'percentage': percentage,
        'is_unit_scoped': is_unit_scoped,
    }
    return render(request, 'akreditasi/matriks_pdca.html', context)


# ==============================================================================
# 3. QUICK SCORE AJAX (Dropdown Skor 10, 5, 0 Langsung Simpan)
# ==============================================================================
@login_required
@require_POST
def quick_score(request, record_id):
    record = get_object_or_404(QualityRecord, id=record_id)
    # K-1 IDOR guard: cek hak akses unit terhadap EP ini
    if not _can_modify_ep(request.user, record.standard_item):
        return JsonResponse({'success': False, 'error': 'Akses ditolak: EP di luar cakupan unit Anda.'}, status=403)
    data = json_body(request)
    if data is None:
        return bad_request_json('Payload request tidak valid (bukan JSON).')
    new_score = parse_int(data.get('score'))
    if new_score is None:
        return bad_request_json('Skor harus berupa angka 0, 5, atau 10.')
    try:
        if new_score in [10, 5, 0]:
            old_score = record.score
            record.score = new_score
            record.save()

            AuditLog.objects.create(
                user=request.user,
                aksi='SCORE',
                model_name='QualityRecord',
                object_repr=f"{record.standard_item.code} - {record.unit.name}",
                detail=f"Skor diubah dari {old_score} ke {new_score}"
            )

            cat = record.standard_item.category
            return JsonResponse({
                'success': True,
                'score': new_score,
                'cat_score': cat.total_score,
                'cat_max': cat.max_possible_score,
                'cat_percentage': cat.percentage,
            })
        return JsonResponse({'success': False, 'error': 'Invalid score'}, status=400)
    except Exception as e:
        logger.exception("quick_score error")
        return JsonResponse({'success': False, 'error': 'Terjadi kesalahan internal.'}, status=500)


# ==============================================================================
# 4. INLINE EDIT SEL PDCA (Plan, Do, Check, Action AJAX)
# ==============================================================================
@login_required
@require_POST
def inline_edit_pdca(request, record_id):
    record = get_object_or_404(QualityRecord, id=record_id)
    # K-1 IDOR guard
    if not _can_modify_ep(request.user, record.standard_item):
        return JsonResponse({'success': False, 'error': 'Akses ditolak: EP di luar cakupan unit Anda.'}, status=403)
    data = json_body(request)
    if data is None:
        return bad_request_json('Payload request tidak valid (bukan JSON).')
    try:
        field = data.get('field')  # 'baseline_data', 'quality_target', 'risk_mitigation', 'eval_notes', 'action_plan'
        value = (data.get('value') or '').strip()
        is_text = not isinstance(value, str)

        allowed_fields = ['baseline_data', 'quality_target', 'risk_mitigation', 'eval_notes', 'action_plan', 'pic', 'target_date', 'est_cost', 'budget_source', 'budget_status']
        if field in allowed_fields:
            if field == 'est_cost':
                from decimal import Decimal, InvalidOperation
                try:
                    value = Decimal(str(value).replace('.', '').replace(',', '.')) if value else Decimal('0')
                except (InvalidOperation, ValueError):
                    value = Decimal('0')
            elif is_text:
                return bad_request_json('Nilai sel harus berupa teks.')
            setattr(record, field, value)

            # Jika action_plan dikirim bersama pic + est_cost (batch save dari modal)
            extra_pic = data.get('pic')
            extra_cost = data.get('est_cost')
            if extra_pic is not None:
                # `pic` bisa datang sebagai angka (kolom input numerik) —
                # `.strip()` mentah di sini dulu memicu AttributeError 500.
                record.pic = str(extra_pic).strip()
            if extra_cost is not None:
                from decimal import Decimal, InvalidOperation
                try:
                    cost_str = str(extra_cost).replace('.', '').replace(',', '.')
                    record.est_cost = Decimal(cost_str) if cost_str else Decimal('0')
                except (InvalidOperation, ValueError):
                    pass

            record.save()

            AuditLog.objects.create(
                user=request.user,
                aksi='UPDATE',
                model_name='QualityRecord',
                object_repr=f"{record.standard_item.code} ({field})",
                # `value` berisi Decimal untuk est_cost → slice langsung 500.
                detail=f"Update isi sel {field}: {str(value)[:80]}"
            )
            return JsonResponse({'success': True, 'field': field, 'value': value})
        return JsonResponse({'success': False, 'error': 'Field tidak diizinkan'}, status=400)
    except Exception as e:
        logger.exception("inline_edit_pdca error")
        return JsonResponse({'success': False, 'error': 'Terjadi kesalahan internal.'}, status=500)


# ==============================================================================
# 5. MODAL MANAJEMEN BUKTI DOKUMEN (3-TAB: Upload Baru, Pilih Repo, Terlink)
# ==============================================================================
@login_required
def modal_bukti_data(request, item_id):
    item = get_object_or_404(StandardItem, id=item_id)
    reqs = item.evidence_reqs.prefetch_related('files').all()

    # Tab 3: Daftar berkas terlink ke EP ini
    linked_files = []
    for req in reqs:
        for f in req.files.all():
            linked_files.append({
                'id': f.id,
                'req_id': req.id,
                'req_type': req.category_type,
                'req_title': req.title,
                'file_name': f.file_name,
                'file_size': f.file_size,
                'file_url': f.get_download_url,
                'version': f.version,
                'status': f.status,
                'uploaded_at': f.uploaded_at.strftime('%d/%m/%Y %H:%M'),
            })

    # Tab 2: Dokumen repositori lain yang sudah ada di sistem (bisa ditautkan)
    all_repo_files = EvidenceFile.objects.select_related('requirement__standard_item').all().order_by('-uploaded_at')[:30]
    repo_list = []
    current_linked_ids = [f['id'] for f in linked_files]
    for rf in all_repo_files:
        if rf.id not in current_linked_ids:
            repo_list.append({
                'id': rf.id,
                'file_name': rf.file_name,
                'file_size': rf.file_size,
                'ep_origin': rf.requirement.standard_item.code if rf.requirement_id else 'Pusat Berkas',
                'type': rf.requirement.category_type if rf.requirement_id else rf.get_kelompok_display(),
            })

    req_options = [{'id': r.id, 'type': r.category_type, 'title': r.title} for r in reqs]

    return JsonResponse({
        'item_code': item.code,
        'item_desc': item.description,
        'reqs': req_options,
        'linked_files': linked_files,
        'repo_files': repo_list,
    })


@login_required
@require_POST
def upload_bukti_ajax(request, req_id):
    evidence_req = get_object_or_404(EvidenceReq, id=req_id)
    # K-1 IDOR guard
    if not _can_modify_ep(request.user, evidence_req.standard_item):
        return JsonResponse({'success': False, 'error': 'Akses ditolak: EP di luar cakupan unit Anda.'}, status=403)
    file_obj = request.FILES.get('file')
    doc_name = request.POST.get('doc_name', '').strip()

    # K-3 file validation
    is_valid, error_msg = validate_uploaded_file(file_obj)
    if not is_valid:
        return JsonResponse({'success': False, 'error': error_msg}, status=400)

    final_name = sanitize_filename(doc_name if doc_name else file_obj.name)
    res = upload_to_supabase_storage(file_obj, final_name)
    if res.get('success'):
        size_mb = f"{file_obj.size / (1024 * 1024):.1f} MB" if file_obj.size >= 1024 * 1024 else f"{file_obj.size / 1024:.0f} KB"
        ev_file = EvidenceFile.objects.create(
            requirement=evidence_req,
            file=file_obj if not res.get('is_cloud') else None,
            file_url=res.get('url', ''),
            file_name=final_name,
            file_size=size_mb,
            status='VALID'
        )
        AuditLog.objects.create(
            user=request.user,
            aksi='UPLOAD',
            model_name='EvidenceFile',
            object_repr=f"{evidence_req.standard_item.code} - {final_name}",
            detail="Berkas bukti diunggah via Modal Manajemen Bukti"
        )
        return JsonResponse({
            'success': True,
            'file_id': ev_file.id,
            'file_name': ev_file.file_name,
            'file_url': ev_file.get_download_url,
            'file_size': ev_file.file_size,
        })
    return JsonResponse({'success': False, 'error': res.get('error', 'Gagal upload')}, status=500)


@login_required
@require_POST
def link_existing_doc(request):
    data = json_body(request)
    if data is None:
        return bad_request_json('Payload request tidak valid (bukan JSON).')

    target_req_id = parse_int(data.get('req_id'))
    source_file_id = parse_int(data.get('file_id'))
    if target_req_id is None or source_file_id is None:
        return JsonResponse({'success': False, 'error': 'ID berkas atau kebutuhan bukti tidak valid.'}, status=400)

    target_req = EvidenceReq.objects.filter(id=target_req_id).first()
    source_file = EvidenceFile.objects.filter(id=source_file_id).first()
    if target_req is None or source_file is None:
        return JsonResponse({'success': False, 'error': 'Berkas atau kebutuhan bukti tidak ditemukan.'}, status=404)

    # Guard IDOR: sejajar dengan upload_bukti_ajax / unlink_doc / quick_score.
    if not _can_modify_ep(request.user, target_req.standard_item):
        return JsonResponse({'success': False, 'error': 'Akses ditolak: EP di luar cakupan unit Anda.'}, status=403)

    try:
        if source_file.kelompok and source_file.requirement_id is None:
            # Berkas Pusat Berkas: salinan membawa metadata dan induknya.
            from .pusat_berkas import tautkan_ke_requirement
            new_file, _baru = tautkan_ke_requirement(source_file, target_req, request.user)
            return JsonResponse({'success': True, 'file_id': new_file.id, 'file_name': new_file.file_name})
        # Clone record EvidenceFile ke target requirement
        new_file = EvidenceFile.objects.create(
            requirement=target_req,
            file=source_file.file,
            file_url=source_file.file_url,
            file_name=source_file.file_name,
            file_size=source_file.file_size,
            version=source_file.version,
            status=source_file.status
        )

        AuditLog.objects.create(
            user=request.user,
            aksi='UPLOAD',
            model_name='EvidenceFile',
            object_repr=f"{target_req.standard_item.code} - {new_file.file_name}",
            detail=f"Menautkan dokumen dari repositori ({source_file.file_name})"
        )
        return JsonResponse({'success': True, 'file_id': new_file.id, 'file_name': new_file.file_name})
    except Exception:
        logger.exception("link_existing_doc error")
        return JsonResponse({'success': False, 'error': 'Gagal menautkan berkas bukti.'}, status=500)


@login_required
@require_POST
def unlink_doc(request, file_id):
    # Berkas induk Pusat Berkas (requirement null) bukan tautan EP: tidak dilepas dari sini.
    ev_file = get_object_or_404(EvidenceFile, id=file_id, requirement__isnull=False)
    # K-1 IDOR guard
    if not _can_modify_ep(request.user, ev_file.requirement.standard_item):
        return JsonResponse({'success': False, 'error': 'Akses ditolak.'}, status=403)
    name = ev_file.file_name
    ep_code = ev_file.requirement.standard_item.code
    ev_file.delete()

    AuditLog.objects.create(
        user=request.user,
        aksi='DELETE',
        model_name='EvidenceFile',
        object_repr=f"{ep_code} - {name}",
        detail="Membatalkan tautan dokumen bukti"
    )
    return JsonResponse({'success': True, 'message': f"Dokumen {name} berhasil dilepas dari tautan."})


# ==============================================================================
# 6. DAFTAR ELEMEN PENILAIAN (EP LIST VIEW)
# ==============================================================================
@login_required
def ep_list(request):
    framework = catalogue.select_catalogue_for_read(
        request.user, framework_id=request.GET.get('framework') or None
    )
    categories = catalogue.scope_categories(framework).order_by('order')
    units = UnitKerja.objects.all().order_by('code')

    selected_cat = request.GET.get('cat', 'ALL')
    selected_sub = request.GET.get('sub', 'ALL')
    selected_unit = request.GET.get('unit', 'ALL')
    search_q = request.GET.get('q', '').strip()

    items_qs = catalogue.scope_items(
        framework,
        StandardItem.objects.select_related('category', 'record__unit')
        .prefetch_related('evidence_reqs__files'),
    ).order_by('category__order', 'order', 'code')

    if selected_cat != 'ALL':
        items_qs = items_qs.filter(category_id=selected_cat)
    if selected_sub != 'ALL':
        items_qs = items_qs.filter(sub_standard=selected_sub)
    if selected_unit != 'ALL':
        items_qs = items_qs.filter(record__unit_id=selected_unit)
    if search_q:
        items_qs = items_qs.filter(
            Q(code__icontains=search_q) |
            Q(description__icontains=search_q) |
            Q(sub_title__icontains=search_q)
        )

    # Sub-standard list for filtering (same edition only). When a chapter is
    # selected, only that chapter's standards are offered; otherwise the
    # dropdown carries every standard of the instrument while the table shows
    # one chapter, and picking another chapter's standard yields an empty page.
    sub_qs = catalogue.scope_items(framework)
    if selected_cat != 'ALL':
        sub_qs = sub_qs.filter(category_id=selected_cat)
    # ``order_by()`` wajib sebelum ``distinct()``: StandardItem.Meta.ordering
    # menambahkan kolom urutan ke SELECT, sehingga SELECT DISTINCT tidak pernah
    # menyusut dan dropdown berisi satu entri per EP, bukan per standar.
    sub_list = sort_standards(
        sub_qs.order_by().values_list('sub_standard', flat=True).distinct()
    )

    # Ratusan EP dalam satu tabel = respons multi-megabyte. Paginate.
    paginator = Paginator(items_qs, EP_PAGE_SIZE)
    page = paginator.get_page(request.GET.get('page', 1))

    return render(request, 'akreditasi/ep_list.html', {
        'items': page.object_list,
        'page': page,
        'categories': categories,
        'units': units,
        'sub_list': sub_list,
        'selected_cat': selected_cat,
        'selected_sub': selected_sub,
        'selected_unit': selected_unit,
        'search_q': search_q,
        'selected_framework': framework,
        'total_matched': paginator.count,
    })


# ==============================================================================
# 7. REPOSITORI DOKUMEN BUKTI (RDWOS HUB)
# ==============================================================================
@login_required
def dokumen_hub(request):
    framework = catalogue.select_catalogue_for_read(
        request.user, framework_id=request.GET.get('framework') or None
    )
    selected_type = request.GET.get('type', 'ALL')
    search_q = request.GET.get('q', '').strip()

    files_qs = EvidenceFile.objects.filter(
        requirement__standard_item__category__framework=framework
    ).select_related(
        'requirement__standard_item__category',
        'requirement__standard_item__record__unit'
    ).order_by('-uploaded_at')

    if selected_type != 'ALL':
        files_qs = files_qs.filter(requirement__category_type=selected_type)

    if search_q:
        files_qs = files_qs.filter(
            Q(file_name__icontains=search_q) |
            Q(requirement__title__icontains=search_q) |
            Q(requirement__standard_item__code__icontains=search_q)
        )

    return render(request, 'akreditasi/dokumen_hub.html', {
        'files': files_qs,
        'selected_type': selected_type,
        'search_q': search_q,
        'total_files': files_qs.count(),
        'selected_framework': framework,
    })


# ==============================================================================
# 8. FORM CREATE & EDIT EP
# ==============================================================================
@login_required
@editor_required
def ep_create(request):
    if request.method == 'POST':
        item_form = StandardItemForm(request.POST)
        record_form = QualityRecordForm(request.POST)
        if item_form.is_valid() and record_form.is_valid():
            with transaction.atomic():
                item = item_form.save()
                record = record_form.save(commit=False)
                record.standard_item = item
                record.save()

                req_types = request.POST.getlist('req_type[]')
                req_titles = request.POST.getlist('req_title[]')
                for t, title in zip(req_types, req_titles):
                    if t and title:
                        EvidenceReq.objects.create(
                            standard_item=item,
                            category_type=t,
                            title=title,
                            is_mandatory=True
                        )

                AuditLog.objects.create(
                    user=request.user,
                    aksi='CREATE',
                    model_name='StandardItem',
                    object_repr=item.code,
                    detail=f"EP baru ditambahkan: {item.description[:100]}"
                )

                messages.success(request, f"Elemen Penilaian {item.code} berhasil ditambahkan!")
                return redirect(f"/matriks/?cat={item.category.id}")
    else:
        init_cat = request.GET.get('cat')
        initial_data = {}
        if init_cat:
            initial_data['category'] = init_cat
        item_form = StandardItemForm(initial=initial_data)
        record_form = QualityRecordForm()

    return render(request, 'akreditasi/ep_form.html', {
        'item_form': item_form,
        'record_form': record_form,
        'title': 'Tambah Elemen Penilaian Baru',
    })


@login_required
@editor_required
def ep_edit(request, item_id):
    item = get_object_or_404(StandardItem, id=item_id)
    record, _ = QualityRecord.objects.get_or_create(
        standard_item=item,
        defaults={'unit': UnitKerja.objects.first(), 'score': 0}
    )

    if request.method == 'POST':
        item_form = StandardItemForm(request.POST, instance=item)
        record_form = QualityRecordForm(request.POST, instance=record)
        if item_form.is_valid() and record_form.is_valid():
            with transaction.atomic():
                item_form.save()
                record_form.save()

                AuditLog.objects.create(
                    user=request.user,
                    aksi='UPDATE',
                    model_name='StandardItem',
                    object_repr=item.code,
                    detail="Data EP dan Siklus PDCA diperbarui"
                )

                messages.success(request, f"Perubahan pada {item.code} berhasil disimpan!")
                return redirect(f"/matriks/?cat={item.category.id}")
    else:
        item_form = StandardItemForm(instance=item)
        record_form = QualityRecordForm(instance=record)

    return render(request, 'akreditasi/ep_form.html', {
        'item_form': item_form,
        'record_form': record_form,
        'item': item,
        'title': f'Edit EP: {item.code}',
    })


@login_required
def ep_detail(request, item_id):
    item = get_object_or_404(StandardItem, id=item_id)
    record = getattr(item, 'record', None)
    upload_form = EvidenceFileUploadForm()
    return render(request, 'akreditasi/ep_detail.html', {
        'item': item,
        'record': record,
        'upload_form': upload_form,
    })


def _safe_next_target(request, fallback):
    """Tujuan kembali setelah unggah (?next=). Hanya path lokal yang diterima
    agar parameter ini tidak membuka celah open redirect."""
    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}):
        return next_url
    return fallback


@login_required
def upload_bukti(request, req_id):
    evidence_req = get_object_or_404(EvidenceReq, id=req_id)
    ep = evidence_req.standard_item
    # K-1 IDOR guard
    if not _can_modify_ep(request.user, ep):
        messages.error(request, "Akses ditolak: EP di luar cakupan unit Anda.")
        return redirect('akreditasi:matriks')

    ep_detail_url = reverse('akreditasi:ep_detail', args=[ep.pk])

    # GET: halaman unggah per kebutuhan bukti. View ini dulu hanya menerima POST,
    # sehingga link "unggah" di /indikator-mutu/<id>/ membalas 405.
    if request.method != 'POST':
        return render(request, 'akreditasi/upload_bukti.html', {
            'req': evidence_req,
            'ep': ep,
            'files': evidence_req.files.all(),
            'next': request.GET.get('next', ''),
            'back_url': _safe_next_target(request, ep_detail_url),
        })

    next_url = _safe_next_target(request, ep_detail_url)
    file_obj = request.FILES.get('file')

    # K-3 file validation
    is_valid, error_msg = validate_uploaded_file(file_obj)
    if not is_valid:
        messages.error(request, f"Gagal unggah: {error_msg}")
        return redirect(next_url)

    safe_name = sanitize_filename(file_obj.name)
    res = upload_to_supabase_storage(file_obj, safe_name)
    if res.get('success'):
        size_mb = f"{file_obj.size / (1024 * 1024):.1f} MB" if file_obj.size >= 1024 * 1024 else f"{file_obj.size / 1024:.0f} KB"
        EvidenceFile.objects.create(
            requirement=evidence_req,
            file=file_obj if not res.get('is_cloud') else None,
            file_url=res.get('url', ''),
            file_name=safe_name,
            file_size=size_mb,
            status='VALID'
        )
        AuditLog.objects.create(
            user=request.user,
            aksi='UPLOAD',
            model_name='EvidenceFile',
            object_repr=f"{evidence_req.standard_item.code} - {safe_name}",
            detail="Berkas bukti berhasil diunggah"
        )
        messages.success(request, f"Berkas '{safe_name}' berhasil diunggah!")
    else:
        messages.error(request, f"Gagal mengunggah berkas: {res.get('error', 'Unknown error')}")

    return redirect(next_url)


@login_required
@editor_required
@require_POST
def ep_delete(request, item_id):
    item = get_object_or_404(StandardItem, id=item_id)
    code = item.code
    cat_id = item.category.id
    item.delete()

    AuditLog.objects.create(
        user=request.user,
        aksi='DELETE',
        model_name='StandardItem',
        object_repr=code,
        detail="Elemen Penilaian dihapus permanen"
    )
    messages.success(request, f"Elemen Penilaian {code} telah dihapus.")
    return redirect(f"/matriks/?cat={cat_id}")


# ==============================================================================
# 9. MANAJEMEN DATA: UNIT KERJA HIERARKI & POKJA
# ==============================================================================
@login_required
@require_permission('can_manage_units')
def unit_list_create(request):
    # Support ?parent_id= pre-select dari tombol inline tree / tabel
    parent_id = request.GET.get('parent_id') or request.POST.get('parent')
    initial = {}
    parent_obj = None
    if parent_id:
        try:
            parent_obj = UnitKerja.objects.get(pk=parent_id)
            initial['parent'] = parent_obj
        except UnitKerja.DoesNotExist:
            pass

    if request.method == 'POST':
        form = UnitKerjaForm(request.POST)
        if form.is_valid():
            u = form.save()
            AuditLog.objects.create(
                user=request.user,
                aksi='CREATE',
                model_name='UnitKerja',
                object_repr=f"[{u.code}] {u.name}",
                detail=f"Unit Kerja baru ditambahkan (Level {u.level})"
            )
            messages.success(request, f"✅ Unit Kerja '{u.name}' (Level {u.level}) berhasil ditambahkan!")
            return redirect('akreditasi:unit_list')
        else:
            messages.error(request, f"❌ Gagal menyimpan unit: {form.errors.as_text()}")
    else:
        form = UnitKerjaForm(initial=initial)

    # Ambil semua unit dengan relasi parent dan children untuk tabel komprehensif
    all_units = UnitKerja.objects.select_related('parent').prefetch_related('children').order_by('level', 'code')
    level_counts = {}
    for lv in range(1, 6):
        level_counts[lv] = all_units.filter(level=lv).count()

    return render(request, 'akreditasi/unit_form.html', {
        'form': form,
        'parent_obj': parent_obj,
        'all_units': all_units,
        'units_l1': all_units.filter(level=1),
        'units_l2': all_units.filter(level=2),
        'units_l3': all_units.filter(level=3),
        'units_l4': all_units.filter(level=4),
        'units_l5': all_units.filter(level=5),
        'total_units': all_units.count(),
        'count_l1': level_counts[1],
        'count_l2': level_counts[2],
        'count_l3': level_counts[3],
        'count_l4': level_counts[4],
        'count_l5': level_counts[5],
    })


@login_required
def unit_tree(request):
    root_units = UnitKerja.objects.filter(parent__isnull=True).prefetch_related(
        'children__children__children__children'
    ).order_by('code')
    all_units = UnitKerja.objects.select_related('parent').prefetch_related('children').order_by('level', 'code')
    form = UnitKerjaForm()

    level_counts = {lv: all_units.filter(level=lv).count() for lv in range(1, 6)}

    return render(request, 'akreditasi/unit_tree.html', {
        'root_units': root_units,
        'all_units': all_units,
        'units_l1': all_units.filter(level=1),
        'units_l2': all_units.filter(level=2),
        'units_l3': all_units.filter(level=3),
        'units_l4': all_units.filter(level=4),
        'units_l5': all_units.filter(level=5),
        'total_units': all_units.count(),
        'count_l1': level_counts[1],
        'count_l2': level_counts[2],
        'count_l3': level_counts[3],
        'count_l4': level_counts[4],
        'count_l5': level_counts[5],
        'form': form,
    })


@login_required
@require_permission('can_manage_units')
def unit_edit(request, unit_id):
    unit = get_object_or_404(UnitKerja, id=unit_id)
    if request.method == 'POST':
        form = UnitKerjaForm(request.POST, instance=unit)
        if form.is_valid():
            u = form.save()
            AuditLog.objects.create(
                user=request.user,
                aksi='UPDATE',
                model_name='UnitKerja',
                object_repr=f"[{u.code}] {u.name}",
                detail=f"Data Unit Kerja diperbarui (Level {u.level})"
            )
            messages.success(request, f"✅ Unit Kerja '{u.name}' (Level {u.level}) berhasil diperbarui!")
            return redirect('akreditasi:unit_list')
        else:
            messages.error(request, f"❌ Gagal memperbarui unit: {form.errors.as_text()}")
    else:
        form = UnitKerjaForm(instance=unit)

    all_units = UnitKerja.objects.select_related('parent').prefetch_related('children').order_by('level', 'code')
    level_counts = {lv: all_units.filter(level=lv).count() for lv in range(1, 6)}

    return render(request, 'akreditasi/unit_form.html', {
        'form': form,
        'unit': unit,
        'title': f'Edit Unit Kerja: {unit.code}',
        'all_units': all_units,
        'units_l1': all_units.filter(level=1),
        'units_l2': all_units.filter(level=2),
        'units_l3': all_units.filter(level=3),
        'units_l4': all_units.filter(level=4),
        'units_l5': all_units.filter(level=5),
        'total_units': all_units.count(),
        'count_l1': level_counts[1],
        'count_l2': level_counts[2],
        'count_l3': level_counts[3],
        'count_l4': level_counts[4],
        'count_l5': level_counts[5],
    })


@login_required
@require_permission('can_manage_units')
@require_POST
def unit_delete(request, unit_id):
    unit = get_object_or_404(UnitKerja, id=unit_id)
    name = f"[{unit.code}] {unit.name}"
    child_count = unit.children.count()
    if child_count > 0:
        messages.error(request, f"Unit '{name}' masih memiliki {child_count} sub-unit. Hapus sub-unit terlebih dahulu.")
        return redirect('akreditasi:unit_tree')
    if unit.records.exists():
        messages.error(request, f"Unit '{name}' masih terhubung ke Record PDCA. Pindahkan record terlebih dahulu.")
        return redirect('akreditasi:unit_tree')

    try:
        unit.delete()
    except ProtectedError as exc:
        # FK PROTECT (mis. HcGrant, Risiko, Logbook) tidak bisa dihapus berantai.
        # Tanpa tangkapan ini Django melempar 500 dan unit tetap ada tanpa pesan.
        refs = ', '.join(sorted({
            str(obj._meta.verbose_name) for obj in exc.protected_objects
        })) or 'data lain'
        messages.error(
            request,
            f"Unit '{name}' tidak dapat dihapus karena masih dipakai oleh: {refs}. "
            f"Pindahkan atau hapus data tersebut lebih dahulu.",
        )
        return redirect('akreditasi:unit_tree')
    AuditLog.objects.create(
        user=request.user,
        aksi='DELETE',
        model_name='UnitKerja',
        object_repr=name,
        detail="Unit Kerja dihapus permanen"
    )
    messages.success(request, f"Unit Kerja '{name}' telah dihapus.")
    return redirect('akreditasi:unit_tree')


@login_required
@require_permission('can_manage_units')
def pokja_manage(request):
    categories = Category.objects.all().order_by('order')
    return render(request, 'akreditasi/pokja_list.html', {'categories': categories})


# ==============================================================================
# 10. PENGATURAN: PROFIL RS & LOG SISTEM
# ==============================================================================
@login_required
@require_permission('can_manage_units')
def profil_rs_view(request):
    profile = RumahSakitProfile.get_default()
    if request.method == 'POST':
        profile.name = request.POST.get('name', profile.name).strip()
        profile.kode_rs = request.POST.get('kode_rs', profile.kode_rs).strip()
        profile.alamat = request.POST.get('alamat', profile.alamat).strip()
        profile.kota = request.POST.get('kota', profile.kota).strip()
        profile.telepon = request.POST.get('telepon', profile.telepon).strip()
        profile.email = request.POST.get('email', profile.email).strip()
        profile.website = request.POST.get('website', profile.website).strip()
        profile.direktur = request.POST.get('direktur', profile.direktur).strip()
        profile.tipe = request.POST.get('tipe', profile.tipe).strip()
        tahun_raw = request.POST.get('akreditasi_tahun', profile.akreditasi_tahun)
        tahun = parse_int(tahun_raw, default=None)
        if tahun_raw not in (None, '') and tahun is None:
            messages.error(request, 'Tahun akreditasi harus berupa angka.')
            return redirect('akreditasi:profil_rs')
        profile.akreditasi_tahun = tahun or 2026
        profile.logo_url = request.POST.get('logo_url', profile.logo_url).strip()
        profile.visi = request.POST.get('visi', profile.visi).strip()
        profile.misi = request.POST.get('misi', profile.misi).strip()
        profile.tujuan = request.POST.get('tujuan', profile.tujuan).strip()
        profile.motto = request.POST.get('motto', profile.motto).strip()
        profile.save()

        AuditLog.objects.create(
            user=request.user,
            aksi='UPDATE',
            model_name='RumahSakitProfile',
            object_repr=profile.name,
            detail="Profil Rumah Sakit diperbarui"
        )
        messages.success(request, "Profil Rumah Sakit berhasil diperbarui!")
        return redirect('akreditasi:profil_rs')

    from .indikator_views import RENSTRA_ANNUAL_FOCUS
    return render(request, 'akreditasi/profil_rs.html', {
        'profile': profile,
        'renstra_matrix': RENSTRA_ANNUAL_FOCUS,
    })


@login_required
@require_permission('can_view_audit_log')
def audit_log_view(request):
    logs = AuditLog.objects.select_related('user').order_by('-timestamp')[:100]
    return render(request, 'akreditasi/audit_log.html', {'logs': logs})


# ==============================================================================
# 11. LAPORAN & EKSPOR DATA
# ==============================================================================
@login_required
def rekap_view(request):
    # T-5 RBAC: hanya role manajerial
    if not _is_manager_role(request.user):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("Akses ditolak. Halaman ini hanya untuk Admin, Kepala Unit, dan Koordinator Pokja.")
    framework = catalogue.select_catalogue_for_read(
        request.user, framework_id=request.GET.get('framework') or None
    )
    categories = catalogue.scope_categories(framework).order_by('order')
    items = catalogue.scope_items(
        framework,
        StandardItem.objects.select_related('category', 'record__unit')
        .prefetch_related('evidence_reqs__files'),
    ).order_by('category__order', 'order', 'code')

    total_possible = items.count() * 10
    total_score = sum(i.record.score for i in items if hasattr(i, 'record') and i.record)
    overall_pct = round((total_score / total_possible) * 100) if total_possible > 0 else 0

    total_rka = sum(float(i.record.est_cost or 0) for i in items if hasattr(i, 'record') and i.record)

    return render(request, 'akreditasi/rekap.html', {
        'categories': categories,
        'items': items,
        'total_possible': total_possible,
        'total_score': total_score,
        'overall_pct': overall_pct,
        'total_rka': total_rka,
        'selected_framework': framework,
    })


@login_required
def panduan_dokumentasi(request):
    """
    Halaman panduan/dokumentasi penggunaan sistem interaktif.
    Dapat diakses oleh semua pengguna yang sudah login.
    """
    from django.conf import settings
    import os
    
    # Path ke file HTML dokumentasi
    doc_path = os.path.join(settings.BASE_DIR, 'docs', 'PANDUAN_LENGKAP_RS_MONSISKAMI.html')
    if os.path.exists(doc_path):
        with open(doc_path, 'r', encoding='utf-8') as f:
            html_content = f.read()
        return HttpResponse(html_content, content_type='text/html; charset=utf-8')
    return HttpResponse("Dokumentasi sedang diperbarui.", status=404)


@login_required
def cetak_dokumen_pokja(request, cat_id):
    """Fase 3.3: Cetak dokumen standar akreditasi per Pokja (PDF / Print layout)."""
    cat = get_object_or_404(Category, id=cat_id)
    items = StandardItem.objects.filter(category=cat).select_related('record__unit').prefetch_related('evidence_reqs__files').order_by('order', 'code')
    ep_count = items.count()
    tercapai = items.filter(record__score=10).count()
    proses = items.filter(record__score=5).count()
    belum = ep_count - tercapai - proses

    return render(request, 'akreditasi/cetak_dokumen.html', {
        'cat': cat,
        'items': items,
        'ep_count': ep_count,
        'tercapai': tercapai,
        'proses': proses,
        'belum': belum,
    })


@login_required
def auto_scoring_pokja(request):
    """Fase 3.4: Auto-scoring pemenuhan EP per Pokja dengan formula KARS STARKES."""
    # RBAC: hanya role manajerial
    if not _is_manager_role(request.user):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("Akses ditolak. Fitur ini hanya untuk Admin, Kepala Unit, dan Koordinator Pokja.")
    framework = catalogue.select_catalogue_for_read(
        request.user, framework_id=request.GET.get('framework') or None
    )
    categories = catalogue.scope_categories(framework).order_by('order')

    def _nilai_akreditasi(pct):
        if pct >= 80: return ('Paripurna', '#16a34a', '★★★★★')
        if pct >= 60: return ('Utama', '#0d9488', '★★★★')
        if pct >= 40: return ('Madya', '#ca8a04', '★★★')
        if pct >= 20: return ('Dasar', '#ea580c', '★★')
        return ('Tidak Terakreditasi', '#dc2626', '★')

    pokja_data = []
    grand_total_possible = 0
    grand_total_score = 0

    for cat in categories:
        cat_items = StandardItem.objects.filter(category=cat).select_related('record')
        ep_count = cat_items.count()
        possible = ep_count * 10
        score = sum(i.record.score for i in cat_items if hasattr(i, 'record') and i.record)
        pct = round((score / possible) * 100, 1) if possible > 0 else 0
        tercapai = cat_items.filter(record__score=10).count()
        proses = cat_items.filter(record__score=5).count()
        belum = ep_count - tercapai - proses
        label, color, stars = _nilai_akreditasi(pct)

        # Hitung kelengkapan bukti per pokja
        req_count = EvidenceReq.objects.filter(standard_item__category=cat).count()
        bukti_count = EvidenceFile.objects.filter(
            requirement__standard_item__category=cat
        ).values('requirement_id').distinct().count()
        bukti_pct = round((bukti_count / req_count) * 100, 1) if req_count > 0 else 0

        grand_total_possible += possible
        grand_total_score += score

        pokja_data.append({
            'cat': cat,
            'ep_count': ep_count,
            'possible': possible,
            'score': score,
            'pct': pct,
            'tercapai': tercapai,
            'proses': proses,
            'belum': belum,
            'label': label,
            'color': color,
            'stars': stars,
            'req_count': req_count,
            'bukti_count': bukti_count,
            'bukti_pct': bukti_pct,
        })

    grand_pct = round((grand_total_score / grand_total_possible) * 100, 1) if grand_total_possible > 0 else 0
    grand_label, grand_color, grand_stars = _nilai_akreditasi(grand_pct)

    return render(request, 'akreditasi/auto_scoring.html', {
        'pokja_data': pokja_data,
        'grand_pct': grand_pct,
        'grand_label': grand_label,
        'grand_color': grand_color,
        'grand_stars': grand_stars,
        'grand_total_score': grand_total_score,
        'grand_total_possible': grand_total_possible,
    })


@login_required
def export_excel(request):
    # RBAC: hanya role manajerial
    if not _is_manager_role(request.user):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("Akses ditolak. Export hanya untuk Admin, Kepala Unit, dan Koordinator Pokja.")
    wb = Workbook()
    ws = wb.active
    ws.title = "Matriks PDCA STARKES"

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    border_thin = Border(
        left=Side(style='thin', color='E2E8F0'),
        right=Side(style='thin', color='E2E8F0'),
        top=Side(style='thin', color='E2E8F0'),
        bottom=Side(style='thin', color='E2E8F0'),
    )

    headers = [
        "Pokja", "Sub-Standar", "Kode EP", "Unit Kerja", "Asesmen Baseline",
        "PLAN: Indikator Mutu", "PLAN: Mitigasi Risiko",
        "DO: Bukti Pembuktian", "CHECK: Skor (0/5/10)", "CHECK: Catatan",
        "ACTION: RTL", "PIC", "Target Waktu", "Estimasi Biaya (Rp)", "Sumber Anggaran", "Status Anggaran"
    ]
    ws.append(headers)

    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center

    items = StandardItem.objects.select_related('category', 'record__unit').prefetch_related('evidence_reqs').order_by('category__order', 'order')

    for item in items:
        rec = getattr(item, 'record', None)
        bukti_list = [f"[{req.category_type}] {req.title}" for req in item.evidence_reqs.all()]
        bukti_str = "\n".join(bukti_list)

        row = [
            item.category.code,
            item.sub_standard,
            item.code,
            rec.unit.name if rec and rec.unit else "-",
            rec.baseline_data if rec else "-",
            rec.quality_target if rec else "-",
            rec.risk_mitigation if rec else "-",
            bukti_str,
            rec.score if rec else 0,
            rec.eval_notes if rec else "-",
            rec.action_plan if rec else "-",
            rec.pic if rec else "-",
            rec.target_date if rec else "-",
            float(rec.est_cost or 0) if rec else 0,
            rec.budget_source if rec else "-",
            rec.get_budget_status_display() if rec else "-",
        ]
        ws.append(row)

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.border = border_thin
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    ws.column_dimensions['A'].width = 10
    ws.column_dimensions['B'].width = 15
    ws.column_dimensions['C'].width = 15
    ws.column_dimensions['D'].width = 22
    ws.column_dimensions['E'].width = 30
    ws.column_dimensions['F'].width = 25
    ws.column_dimensions['G'].width = 25
    ws.column_dimensions['H'].width = 30
    ws.column_dimensions['I'].width = 12
    ws.column_dimensions['J'].width = 25
    ws.column_dimensions['K'].width = 30
    ws.column_dimensions['L'].width = 15
    ws.column_dimensions['M'].width = 12
    ws.column_dimensions['N'].width = 18
    ws.column_dimensions['O'].width = 20
    ws.column_dimensions['P'].width = 15

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename="Matriks_PDCA_Akreditasi_RS.xlsx"'
    wb.save(response)
    return response


# ==============================================================================
# 12. PORTAL NAKES (Capaian Unit + SOP + Upload Bukti + Portofolio KPS)
# ==============================================================================
@login_required
@nakes_or_admin
def portal_nakes(request):
    profile = getattr(request.user, 'profile', None)
    if not profile:
        messages.warning(request, "Profil pengguna belum dibuat.")
        return redirect('akreditasi:dashboard_alias')

    unit = profile.unit_kerja
    rs_profile = RumahSakitProfile.get_default()

    # Data EP unit
    unit_records = []
    unit_items = []
    total_score = 0
    total_possible = 0
    count_10 = count_5 = count_0 = 0
    sop_files = []

    if unit:
        unit_records_qs = QualityRecord.objects.filter(unit=unit).select_related(
            'standard_item__category'
        ).prefetch_related(
            'standard_item__evidence_reqs__files'
        ).order_by('standard_item__category__order', 'standard_item__order')

        for rec in unit_records_qs:
            unit_records.append(rec)
            unit_items.append(rec.standard_item)
            total_score += rec.score
            total_possible += 10
            if rec.score == 10:
                count_10 += 1
            elif rec.score == 5:
                count_5 += 1
            else:
                count_0 += 1

        # SOP/Regulasi (kategori R) untuk unit ini
        sop_reqs = EvidenceReq.objects.filter(
            category_type='R',
            standard_item__record__unit=unit,
        ).prefetch_related('files').select_related('standard_item')
        for req in sop_reqs:
            for f in req.files.all():
                sop_files.append({
                    'file': f,
                    'ep_code': req.standard_item.code,
                    'req_title': req.title,
                })

    percentage = round((total_score / total_possible) * 100, 1) if total_possible > 0 else 0

    # Upload bukti: requirement EP unit yang belum punya file
    upload_targets = []
    if unit:
        reqs_unit = EvidenceReq.objects.filter(
            standard_item__record__unit=unit,
            category_type='D',
        ).select_related('standard_item').prefetch_related('files')
        for req in reqs_unit:
            if req.files.count() == 0:
                upload_targets.append(req)

    # Portofolio KPS nakes
    from accounts.models import NakesCredential
    credentials = NakesCredential.objects.filter(user_profile=profile).select_related(
        'hc_document_link__version'
    ).order_by('doc_type', '-created_at')
    credentials = [
        credential
        for credential in credentials
        if not (
            getattr(credential, 'hc_document_link', None)
            and credential.hc_document_link.version.status == 'SUPERSEDED'
        )
    ]
    # Auto-check expiry
    for cred in credentials:
        cred.auto_check_expiry()

    from accounts.forms import NakesCredentialForm
    credential_form = NakesCredentialForm()

    context = {
        'profile': profile,
        'unit': unit,
        'rs_profile': rs_profile,
        'unit_records': unit_records,
        'total_score': total_score,
        'total_possible': total_possible,
        'percentage': percentage,
        'count_10': count_10,
        'count_5': count_5,
        'count_0': count_0,
        'sop_files': sop_files,
        'upload_targets': upload_targets,
        'credentials': credentials,
        'credential_form': credential_form,
    }
    return render(request, 'akreditasi/portal_nakes.html', context)


@login_required
@require_POST
def upload_kredensial_nakes(request):
    """Nakes upload dokumen KPS melalui penyimpanan privat kanonis."""
    from accounts.forms import NakesCredentialForm
    from sdm.services.kredensial_lama import create_legacy_credential

    profile = request.user.profile
    form = NakesCredentialForm(request.POST, request.FILES)
    file_obj = request.FILES.get('file')
    if not form.is_valid() or file_obj is None:
        messages.error(request, 'Gagal mengunggah dokumen. Periksa form Anda.')
        return redirect('akreditasi:portal_nakes')

    is_valid, error_msg = validate_uploaded_file(file_obj)
    if not is_valid:
        messages.error(request, f'Gagal unggah: {error_msg}')
        return redirect('akreditasi:portal_nakes')
    if file_obj.size > 10 * 1024 * 1024:
        messages.error(request, 'Gagal unggah: ukuran berkas melebihi 10 MB.')
        return redirect('akreditasi:portal_nakes')
    file_obj.seek(0)
    cred = form.save(commit=False)
    cred.user_profile = profile
    try:
        create_legacy_credential(cred, file_obj, uploaded_by=request.user)
    except ValidationError as exc:
        messages.error(
            request,
            '; '.join(exc.messages)
            or 'Akun Anda belum tertaut ke identitas pegawai Human Capital.',
        )
        return redirect('akreditasi:portal_nakes')
    except Exception:
        messages.error(
            request,
            'Gagal mengunggah dokumen ke penyimpanan privat. Tidak ada salinan lokal dibuat.',
        )
        return redirect('akreditasi:portal_nakes')

    AuditLog.objects.create(
        user=request.user,
        aksi='UPLOAD',
        model_name='NakesCredential',
        object_repr='Kredensial privat',
        detail='Dokumen KPS diunggah ke penyimpanan privat',
    )
    messages.success(request, 'Dokumen berhasil diunggah dan menunggu verifikasi.')
    return redirect('akreditasi:portal_nakes')


@login_required
def download_kredensial_nakes(request, cred_id):
    """Berikan URL privat singkat untuk kredensial tertaut."""
    from accounts.models import NakesCredential
    from sdm.services.kredensial_lama import authorize_legacy_credential_download

    cred = get_object_or_404(NakesCredential, id=cred_id)
    profile = getattr(request.user, 'profile', None)
    owns_credential = cred.user_profile.user_id == request.user.pk
    reviewer_scope = (
        profile
        and profile.role in ('SUPER_ADMIN', 'ADMIN_RS', 'KEPALA_UNIT')
        and (
            profile.role != 'KEPALA_UNIT'
            or profile.unit_kerja_id == cred.user_profile.unit_kerja_id
        )
    )
    if not owns_credential and not reviewer_scope:
        raise PermissionDenied('Kredensial tidak tersedia.')

    signed_url = authorize_legacy_credential_download(cred, request.user)
    if signed_url is None:
        legacy_url = cred.get_download_url
        if legacy_url == '#':
            messages.error(request, 'Berkas kredensial tidak tersedia.')
            return redirect('akreditasi:portal_nakes')
        AuditLog.objects.create(
            user=request.user,
            aksi='VIEW',
            model_name='NakesCredential',
            object_repr='Kredensial lama',
            detail='Unduhan kredensial lama yang belum direkonsiliasi diberikan',
        )
        return redirect(legacy_url)
    return redirect(signed_url)


@login_required
@require_POST
def delete_kredensial_nakes(request, cred_id):
    """Arsipkan kredensial tertaut; pertahankan perilaku lama bila belum tertaut."""
    from accounts.models import NakesCredential
    from sdm.services.kredensial_lama import archive_legacy_credential

    cred = get_object_or_404(
        NakesCredential, id=cred_id, user_profile=request.user.profile
    )
    linked = archive_legacy_credential(cred, actor=request.user)
    preserved_approved = not linked and cred.status == 'VERIFIED'
    if not linked and not preserved_approved:
        cred.delete()
    AuditLog.objects.create(
        user=request.user,
        aksi='DELETE',
        model_name='NakesCredential',
        object_repr='Kredensial privat',
        detail=(
            'Dokumen KPS kanonis diarsipkan'
            if linked
            else (
                'Permintaan hapus kredensial lama terverifikasi ditolak'
                if preserved_approved
                else 'Dokumen KPS lama yang belum direkonsiliasi dihapus'
            )
        ),
    )
    if preserved_approved:
        messages.error(request, 'Dokumen terverifikasi tidak dapat dihapus.')
    else:
        messages.success(
            request,
            'Dokumen berhasil diarsipkan.' if linked else 'Dokumen berhasil dihapus.',
        )
    return redirect('akreditasi:portal_nakes')


@login_required
def rekap_kps_unit(request):
    """Rekap kelengkapan KPS staf per unit — untuk Admin RS & Kepala Unit."""
    profile = getattr(request.user, 'profile', None)
    if not profile or profile.role not in ('SUPER_ADMIN', 'ADMIN_RS', 'KEPALA_UNIT'):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("Akses ditolak.")

    from accounts.models import UserProfile, NakesCredential

    # Kepala Unit hanya lihat unitnya, Admin lihat semua / filter
    selected_unit_id = request.GET.get('unit', 'ALL')
    units = UnitKerja.objects.all().order_by('code')

    nakes_qs = UserProfile.objects.filter(role='STAF_NAKES').select_related('unit_kerja', 'user').prefetch_related('credentials')

    if profile.role == 'KEPALA_UNIT' and profile.unit_kerja:
        nakes_qs = nakes_qs.filter(unit_kerja=profile.unit_kerja)
    elif selected_unit_id != 'ALL':
        nakes_qs = nakes_qs.filter(unit_kerja_id=selected_unit_id)

    # Auto-check expiry
    for nakes in nakes_qs:
        for cred in nakes.credentials.all():
            cred.auto_check_expiry()

    # ── Alert Stats: STR/SIP expiry summary ──────────────────────
    from django.utils import timezone as tz
    from accounts.models import NakesCredential
    import datetime as _dt

    today = tz.now().date()
    d30 = today + _dt.timedelta(days=30)
    d60 = today + _dt.timedelta(days=60)
    d90 = today + _dt.timedelta(days=90)

    alert_qs = NakesCredential.objects.filter(
        doc_type__in=('STR', 'SIP'),
        valid_until__isnull=False,
    ).select_related('user_profile__unit_kerja', 'user_profile__user')

    if profile.role == 'KEPALA_UNIT' and profile.unit_kerja:
        alert_qs = alert_qs.filter(user_profile__unit_kerja=profile.unit_kerja)

    alert_expired    = [c for c in alert_qs if c.valid_until < today]
    alert_30         = [c for c in alert_qs if today <= c.valid_until <= d30]
    alert_60         = [c for c in alert_qs if d30 < c.valid_until <= d60]
    alert_90         = [c for c in alert_qs if d60 < c.valid_until <= d90]

    alert_stats = {
        'expired':  alert_expired,
        'lt_30':    alert_30,
        'lt_60':    alert_60,
        'lt_90':    alert_90,
        'total_alert': len(alert_expired) + len(alert_30) + len(alert_60) + len(alert_90),
    }

    context = {
        'nakes_list': nakes_qs,
        'units': units,
        'selected_unit_id': selected_unit_id,
        'profile': profile,
        'alert_stats': alert_stats,
    }
    return render(request, 'akreditasi/rekap_kps.html', context)


@login_required
@require_POST
def verify_kredensial(request, cred_id):
    """Admin RS / Kepala Unit verifikasi kredensial nakes."""
    profile = getattr(request.user, 'profile', None)
    if not profile or profile.role not in ('SUPER_ADMIN', 'ADMIN_RS', 'KEPALA_UNIT'):
        return JsonResponse({'success': False, 'error': 'Akses ditolak'}, status=403)

    from accounts.models import NakesCredential
    from accounts.forms import CredentialVerifyForm
    cred = get_object_or_404(NakesCredential, id=cred_id)
    # K-2 IDOR guard: KEPALA_UNIT hanya boleh verifikasi nakes di unitnya sendiri
    if profile.role == 'KEPALA_UNIT' and hasattr(profile, 'unit_kerja') and profile.unit_kerja:
        if cred.user_profile.unit_kerja != profile.unit_kerja:
            return JsonResponse({'success': False, 'error': 'Akses ditolak: nakes bukan dari unit Anda.'}, status=403)
    form = CredentialVerifyForm(request.POST, instance=cred)
    if form.is_valid():
        from sdm.services.kredensial_lama import review_legacy_credential
        if form.cleaned_data['status'] == 'EXPIRED' and getattr(
            cred, 'hc_document_link', None
        ):
            messages.error(request, 'Status kedaluwarsa ditentukan dari tanggal berlaku.')
            return redirect('akreditasi:rekap_kps')

        try:
            linked = review_legacy_credential(
                cred,
                request.user,
                status=form.cleaned_data['status'],
                notes=form.cleaned_data['verification_notes'],
            )
        except (PermissionDenied, ValidationError):
            messages.error(request, 'Gagal memperbarui status.')
            return redirect('akreditasi:rekap_kps')
        if linked is None:
            form.save()
        AuditLog.objects.create(
            user=request.user,
            aksi='UPDATE',
            model_name='NakesCredential',
            object_repr='Kredensial privat',
            detail=f'Status kredensial diubah ke {cred.status}',
        )
        messages.success(request, 'Status dokumen berhasil diperbarui.')
    else:
        messages.error(request, 'Gagal memperbarui status.')
    return redirect('akreditasi:rekap_kps')


