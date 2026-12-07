"""Views Manajemen Pasien — Dashboard, Daftar, Detail, Form."""
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Avg, Sum, Q, F
from django.db.models.functions import Round
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse, FileResponse, Http404
from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.conf import settings
from pathlib import Path
import re
from .decorators import (
    get_unit_scope, has_patient_module, require_patient_module, scope_kunjungan_qs, scope_pasien_qs,
)
from .services.poli_dpjp import (
    SOURCE_RAJAL_DASHBOARD, SOURCE_REGISTRATION, assert_display_writable,
)
from .physical_exam import exam_context
from .unit_scope import (
    boleh_detail_kunjungan, can_read_kunjungan, can_read_pasien,
)
from akreditasi.input_parsing import parse_int
from akreditasi.layanan_unit import (
    POLI_UNIT_CODE, alias_index, resolve_code, unit_poli_tujuan, visit_unit_code,
)
from akreditasi.models import StandardItem, AuditLog
from django.utils import timezone
from datetime import timedelta

from .models import (
    Pasien, KunjunganPasien, Bed, Ruangan, CPPT, AsesmenRisikoKlinis,
    BillingItem, DischargeRecord, ResepElektronik, ResepDetail,
    OrderPenunjang, POLIKLINIK_CHOICES, DPJP_CHOICES, BookingKamar,
    GeneralConsentRawatInap, generate_no_rm, generate_no_kunjungan,
    JadwalDinusAdmission, LogbookHarianAdmission, DPJP_POLI_MAP,
    KorelasiEpAsesmen, LampiranAsesmen, PenugasanDpjpEpisode,
    IgdAssessmentWorkflow,
)
from .expansion_models import AlergiPasienTerstruktur
from klinis.models import (
    AturanEpAsesmen, MasterIcd9, KasusTindakan, TarifPenunjang,
    Pemetaan3S, SlkiLuaran, SikiIntervensi, SdkiDiagnosis
)
from klinis.services.tarif import (
    SUMBER_ASESMEN_KLINIS, SUMBER_ICD9, sync_billing, _kelompok_for, resolve_detail,
)
from klinis.services.saran import saran_untuk
from klinis.services.ep_tindakan import primary_for
from klinis.services.penunjang_catalogue import item_snapshot, orderable_items, resolve_items
from .asesmen_tindakan import has_tindakan_payload, parse_tindakan, simpan_tindakan
from .pdf_utils import generate_resume_pdf
from .satusehat import sync_encounter_satusehat, parse_qr_medis
from .bridging_services import BPJSVClaimService, SatuSehatService


# ── ICD-10 Quick Reference (80+ common inpatient codes) ──────────────────────
ICD10_CODES = [
    ('A01.0', 'Demam Tifoid'),
    ('A09', 'Gastroenteritis Akut (GEA)'),
    ('A15.0', 'Tuberkulosis Paru (TB Paru)'),
    ('A90', 'Demam Dengue (DD)'),
    ('A91', 'Demam Berdarah Dengue (DHF)'),
    ('B15.9', 'Hepatitis A Akut'),
    ('B16.9', 'Hepatitis B Akut'),
    ('B20', 'HIV / AIDS'),
    ('B34.9', 'Infeksi Virus Akut, Tidak Spesifik'),
    ('C18.9', 'Kanker Kolon'),
    ('C50.9', 'Kanker Payudara'),
    ('D50.9', 'Anemia Defisiensi Besi'),
    ('D64.9', 'Anemia, Tidak Spesifik'),
    ('E10.9', 'Diabetes Melitus Tipe 1'),
    ('E11.2', 'DM Tipe 2 dengan Nefropati'),
    ('E11.5', 'DM Tipe 2 dengan Ulkus Diabetikum'),
    ('E11.9', 'Diabetes Melitus Tipe 2'),
    ('E14.9', 'Diabetes Melitus Tidak Spesifik'),
    ('E86', 'Dehidrasi'),
    ('E87.1', 'Hiponatremia'),
    ('G40.9', 'Epilepsi'),
    ('G43.9', 'Migrain'),
    ('G44.2', 'Tension-type Headache'),
    ('H10.9', 'Konjungtivitis'),
    ('H66.9', 'Otitis Media'),
    ('I10', 'Hipertensi Esensial'),
    ('I11.9', 'Penyakit Jantung Hipertensi'),
    ('I20.9', 'Angina Pectoris'),
    ('I21.9', 'Infark Miokard Akut (IMA / STEMI)'),
    ('I50.9', 'Gagal Jantung Kongestif (CHF)'),
    ('I61.9', 'Stroke Hemoragik'),
    ('I63.9', 'Stroke Iskemik'),
    ('I64', 'Stroke, Tidak Spesifik'),
    ('J06.9', 'ISPA (Infeksi Saluran Napas Atas)'),
    ('J18.9', 'Pneumonia'),
    ('J44.9', 'PPOK (Penyakit Paru Obstruktif Kronik)'),
    ('J45.9', 'Asma Bronkial'),
    ('K21.9', 'GERD (Refluks Gastroesofageal)'),
    ('K25.9', 'Ulkus Peptikum / Tukak Lambung'),
    ('K29.7', 'Gastritis'),
    ('K35.8', 'Apendisitis Akut'),
    ('K80.2', 'Kolelitiasis (Batu Empedu)'),
    ('K81.0', 'Kolesistitis Akut'),
    ('K92.2', 'Perdarahan Saluran Cerna'),
    ('L02.9', 'Abses Kulit'),
    ('L03.9', 'Selulitis'),
    ('M54.5', 'Nyeri Punggung Bawah (LBP)'),
    ('N17.9', 'Gagal Ginjal Akut (AKI)'),
    ('N18.9', 'Gagal Ginjal Kronik (CKD)'),
    ('N20.1', 'Ureterolitiasis (Batu Ureter)'),
    ('N39.0', 'Infeksi Saluran Kemih (ISK)'),
    ('N40', 'Benign Prostatic Hyperplasia (BPH)'),
    ('O03', 'Abortus Spontan'),
    ('O14.9', 'Preeklampsia'),
    ('O60', 'Persalinan Prematur'),
    ('O80', 'Persalinan Normal Spontan'),
    ('R00.0', 'Takikardia'),
    ('R04.0', 'Epistaksis (Mimisan)'),
    ('R05', 'Batuk'),
    ('R06.0', 'Sesak Napas (Dyspnoea)'),
    ('R07.4', 'Nyeri Dada'),
    ('R10.4', 'Nyeri Perut / Kolik Abdomen'),
    ('R11', 'Mual dan Muntah'),
    ('R50.9', 'Demam, Tidak Spesifik'),
    ('R51', 'Sefalgia (Nyeri Kepala)'),
    ('R53', 'Malaise / Kelelahan'),
    ('R55', 'Sinkop (Pingsan)'),
    ('R56.0', 'Kejang Demam'),
    ('S00.9', 'Cedera Kepala Ringan (CKR)'),
    ('S02.9', 'Fraktur Tulang Tengkorak'),
    ('S06.0', 'Cedera Kepala Sedang (CKS / Commotio)'),
    ('S22.3', 'Fraktur Kosta (Tulang Rusuk)'),
    ('S42.0', 'Fraktur Klavikula'),
    ('S42.3', 'Fraktur Humerus'),
    ('S52.5', 'Fraktur Radius Distal (Colles)'),
    ('S72.0', 'Fraktur Collum Femur'),
    ('S82.2', 'Fraktur Tibia'),
    ('S82.4', 'Fraktur Fibula'),
    ('S92.9', 'Fraktur Tulang Kaki'),
    ('Z00.0', 'Pemeriksaan Kesehatan Umum (MCU)'),
    ('Z38.0', 'Bayi Baru Lahir Normal di RS'),
    ('Z48.0', 'Perawatan Luka Pasca Bedah'),
    ('Z51.1', 'Sesi Kemoterapi'),
]

SDKI_CODES = [
    ('D.0001', 'Bersihan Jalan Napas Tidak Efektif'),
    ('D.0003', 'Gangguan Pertukaran Gas'),
    ('D.0005', 'Pola Napas Tidak Efektif'),
    ('D.0007', 'Gangguan Sirkulasi Spontan'),
    ('D.0008', 'Penurunan Curah Jantung'),
    ('D.0009', 'Perfusi Perifer Tidak Efektif'),
    ('D.0019', 'Defisit Nutrisi'),
    ('D.0020', 'Diare'),
    ('D.0022', 'Hipervolemia'),
    ('D.0023', 'Hipovolemia'),
    ('D.0036', 'Konstipasi'),
    ('D.0049', 'Toleransi Aktivitas Menurun'),
    ('D.0056', 'Intoleransi Aktivitas'),
    ('D.0074', 'Gangguan Rasa Nyaman'),
    ('D.0077', 'Nyeri Akut'),
    ('D.0078', 'Nyeri Kronis'),
    ('D.0080', 'Ansietas'),
    ('D.0129', 'Gangguan Integritas Kulit/Jaringan'),
    ('D.0130', 'Hipertermia'),
    ('D.0131', 'Hipotermia'),
    ('D.0136', 'Risiko Cedera'),
    ('D.0142', 'Risiko Infeksi'),
    ('D.0143', 'Risiko Jatuh'),
    ('D.0149', 'Risiko Perdarahan'),
]


def _kpi():
    now = timezone.now()
    aktif_qs = KunjunganPasien.objects.filter(status__in=['DAFTAR','TRIAGE','ASESMEN','RANAP'])

    total_pasien  = Pasien.objects.count()
    pasien_aktif  = aktif_qs.count()
    pasien_ranap  = aktif_qs.filter(jenis_kunjungan='RANAP').count()
    pasien_igd    = aktif_qs.filter(jenis_kunjungan='IGD').count()
    pasien_rajal  = aktif_qs.filter(jenis_kunjungan='RAJAL').count()

    total_bed  = Bed.objects.exclude(status='TIDAK_AKTIF').count()
    bed_terisi = Bed.objects.filter(status='TERISI').count()
    bor        = round((bed_terisi / total_bed) * 100, 1) if total_bed > 0 else 0

    pulang_qs = KunjunganPasien.objects.filter(
        status='PULANG', tanggal_keluar__gte=now - timedelta(days=30)
    )
    los_avg = 0
    if pulang_qs.exists():
        total_los = sum(k.lama_rawat for k in pulang_qs)
        los_avg = round(total_los / pulang_qs.count(), 1)

    kunjungan_week = KunjunganPasien.objects.filter(
        tanggal_masuk__gte=now - timedelta(days=7)
    ).count()

    try:
        risiko_tinggi = AsesmenRisikoKlinis.objects.filter(
            grade__in=['TINGGI', 'SANGAT_TINGGI'],
            kunjungan__status__in=['DAFTAR','TRIAGE','ASESMEN','RANAP']
        ).count()
    except Exception:
        risiko_tinggi = 0

    return {
        'total_pasien': total_pasien, 'pasien_aktif': pasien_aktif,
        'pasien_ranap': pasien_ranap, 'pasien_igd': pasien_igd,
        'pasien_rajal': pasien_rajal, 'total_bed': total_bed,
        'bed_terisi': bed_terisi, 'bor': bor,
        'los_avg': los_avg, 'kunjungan_week': kunjungan_week,
        'risiko_tinggi': risiko_tinggi,
    }


@login_required
@require_patient_module('pendaftaran')
def dashboard(request):
    try:
        kpi = _kpi()
    except Exception:
        kpi = {'total_pasien': 0, 'pasien_aktif': 0, 'pasien_ranap': 0,
               'pasien_igd': 0, 'pasien_rajal': 0, 'total_bed': 0,
               'bed_terisi': 0, 'bor': 0, 'los_avg': 0, 'kunjungan_week': 0,
               'risiko_tinggi': 0}
    try:
        ruangan_list = Ruangan.objects.prefetch_related('beds').order_by('jenis', 'kelas')
        kunjungan_terbaru = KunjunganPasien.objects.select_related('pasien', 'bed__ruangan').order_by('-created_at')[:10]
        penjamin_dist = KunjunganPasien.objects.values('penjamin').annotate(n=Count('id')).order_by('-n')
    except Exception:
        ruangan_list = []
        kunjungan_terbaru = []
        penjamin_dist = []

    now = timezone.now()
    tren = []
    for i in range(6, -1, -1):
        d = now - timedelta(days=i)
        c = KunjunganPasien.objects.filter(tanggal_masuk__date=d.date()).count()
        tren.append({'label': d.strftime('%d/%m'), 'count': c})

    ctx = {**kpi, 'ruangan_list': ruangan_list, 'kunjungan_terbaru': kunjungan_terbaru,
           'penjamin_dist': penjamin_dist, 'tren': tren}
    return render(request, 'pasien/dashboard.html', ctx)


@login_required
@require_patient_module('pendaftaran')
def pasien_daftar(request):
    q = request.GET.get('q', '')
    profile = getattr(request.user, 'profile', None)
    qs = scope_pasien_qs(Pasien.objects.all(), profile)
    if q:
        qs = qs.filter(Q(nama_lengkap__icontains=q) | Q(no_rm__icontains=q) | Q(nik__icontains=q) | Q(no_bpjs__icontains=q))
    return render(request, 'pasien/pasien_daftar.html', {'pasien_list': qs[:100], 'q': q})


@login_required
@require_patient_module('master_pasien')
def pasien_detail(request, pk):
    p = get_object_or_404(Pasien, pk=pk)
    profile = getattr(request.user, 'profile', None)
    scope = get_unit_scope(profile)
    if not can_read_pasien(p, profile):
        raise PermissionDenied("Anda tidak memiliki akses ke data pasien unit lain.")
    kunjungan_list = p.kunjungan.select_related('bed__ruangan').order_by('-tanggal_masuk')
    if scope is not None:
        kunjungan_list = scope_kunjungan_qs(kunjungan_list, profile)
    return render(request, 'pasien/pasien_detail.html', {'pasien': p, 'kunjungan_list': kunjungan_list})


@login_required
@require_patient_module('pendaftaran')
def pasien_daftar_baru(request):
    if request.method == 'POST':
        try:
            p = Pasien(
                no_rm=request.POST['no_rm'],
                nik=request.POST.get('nik', ''),
                nama_lengkap=request.POST['nama_lengkap'],
                tanggal_lahir=request.POST['tanggal_lahir'],
                jenis_kelamin=request.POST['jenis_kelamin'],
                golongan_darah=request.POST.get('golongan_darah', '-'),
                alamat=request.POST.get('alamat', ''),
                no_hp=request.POST.get('no_hp', ''),
                no_bpjs=request.POST.get('no_bpjs', ''),
                alergi_obat=request.POST.get('alergi_obat', ''),
                alergi_lain=request.POST.get('alergi_lain', ''),
            )
            p.full_clean()
            p.save()
            messages.success(request, f'Pasien {p.nama_lengkap} berhasil didaftarkan. No. RM: {p.no_rm}')
            return redirect('pasien:pasien_detail', pk=p.pk)
        except Exception as e:
            messages.error(request, f'Gagal: {e}')
    return render(request, 'pasien/pasien_form.html', {
        'goldar_choices': Pasien.GOLDAR, 'jk_choices': Pasien.JENIS_KELAMIN,
    })


@login_required
@require_patient_module('pendaftaran')
def kunjungan_daftar(request):
    status_filter = request.GET.get('status', '')
    jenis_filter  = request.GET.get('jenis', '')
    profile = getattr(request.user, 'profile', None)
    qs = scope_kunjungan_qs(
        KunjunganPasien.objects.select_related('pasien', 'bed__ruangan').order_by('-tanggal_masuk'),
        profile
    )
    if status_filter:
        qs = qs.filter(status=status_filter)
    if jenis_filter:
        qs = qs.filter(jenis_kunjungan=jenis_filter)
    ctx = {
        'kunjungan_list': qs[:100],
        'status_choices': KunjunganPasien.STATUS_KUNJUNGAN,
        'jenis_choices': KunjunganPasien.JENIS_KUNJUNGAN,
        'filter_status': status_filter, 'filter_jenis': jenis_filter,
    }
    return render(request, 'pasien/kunjungan_daftar.html', ctx)


@login_required
@require_patient_module('riwayat')
def kunjungan_detail(request, pk):
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien', 'bed__ruangan', 'created_by'), pk=pk)
    profile = getattr(request.user, 'profile', None)
    if not can_read_kunjungan(k, profile):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
    billing_list  = k.billing.all()
    total_billing = sum(b.subtotal for b in billing_list)
    ctx = {
        'k': k, 'cppt_list': k.cppt.all(), 'asesmen_list': k.asesmen_risiko.all(),
        'billing_list': billing_list, 'total_billing': total_billing,
        'resep_list': k.resep_list.prefetch_related('items').all(),
        'discharge': getattr(k, 'discharge', None),
        'profesi_choices': CPPT.PROFESI,
        'asesmen_choices': AsesmenRisikoKlinis.JENIS_ASESMEN,
        'grade_choices': AsesmenRisikoKlinis.GRADE,
        'billing_choices': BillingItem.KATEGORI,
        'status_choices': KunjunganPasien.STATUS_KUNJUNGAN,
        'kondisi_pulang_choices': DischargeRecord.KONDISI_PULANG,
    }
    return render(request, 'pasien/kunjungan_detail.html', ctx)


@login_required
@require_patient_module('riwayat')
def kunjungan_asesmen_awal(request, pk):
    """Halaman penuh form Asesmen Awal (Standar 3.09) untuk satu kunjungan."""
    k = get_object_or_404(
        KunjunganPasien.objects
        .select_related('pasien', 'bed__ruangan', 'unit_kerja')
        .prefetch_related('tindakan_asesmen__standard_item', 'tindakan_asesmen__icd9',
                          'tindakan_asesmen__siki'),
        pk=pk)
    profile = getattr(request.user, 'profile', None)
    if not can_read_kunjungan(k, profile):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")

    kelompok = _kelompok_for(k)
    if kelompok:
        icd9_kodes = list(KasusTindakan.objects.filter(kasus__kelompok=kelompok).values_list('icd9__kode', flat=True).distinct())
        if icd9_kodes:
            icd9_list = MasterIcd9.objects.filter(kode__in=icd9_kodes).order_by('kode')
        else:
            icd9_list = MasterIcd9.objects.all().order_by('kode')
    else:
        icd9_list = MasterIcd9.objects.all().order_by('kode')

    all_sub_standards = (
        StandardItem.objects.values('sub_standard', 'category__name', 'category__code')
        .distinct()
        .order_by('category__code', 'sub_standard')
    )
    all_standard_items = StandardItem.objects.select_related('category').order_by('category__order', 'order', 'code')

    aturan_rules = []
    # F7.5: aturan ber-cakupan RAJAL_JANTUNG hanya untuk episode poli jantung;
    # baris global (''), termasuk seluruh data lama, tetap tampil seperti dulu.
    for r in AturanEpAsesmen.objects.filter(layanan='').order_by('urutan'):
        std_item = StandardItem.objects.filter(sub_standard=r.sub_standard).first()
        aturan_rules.append({
            'rule': r,
            'sub_standard': r.sub_standard,
            'deskripsi': r.label,
            'standard_item': std_item,
            'unresolved': std_item is None,
        })

    existing_korelasi = {rel.standard_item_id: rel for rel in k.korelasi_ep.select_related('standard_item').all()}
    lampiran_list = k.lampiran_asesmen.all().order_by('-diunggah_pada')
    pemetaan_3s = Pemetaan3S.objects.select_related('sdki', 'slki', 'siki').all()
    slki_list = SlkiLuaran.objects.all().order_by('kode')
    siki_list = SikiIntervensi.objects.all().order_by('kode')

    return render(request, 'pasien/asesmen_awal_form.html', {
        'k': k,
        'icd10_codes': ICD10_CODES,
        'sdki_codes': SDKI_CODES,
        'icd9_list': icd9_list,
        'all_sub_standards': all_sub_standards,
        'all_standard_items': all_standard_items,
        'aturan_rules': aturan_rules,
        'existing_korelasi': existing_korelasi,
        'lampiran_list': lampiran_list,
        'pemetaan_3s':        pemetaan_3s,
        'slki_list':          slki_list,
        'siki_list':          siki_list,
        'ep_sub_choices':     StandardItem.objects.values_list('sub_standard', flat=True).distinct().order_by('sub_standard'),
        'next_url': reverse('pasien:kunjungan_asesmen_awal', args=[k.pk]),
    })


@login_required
@require_patient_module('pendaftaran')
def kunjungan_baru(request):
    if request.method == 'POST':
        try:
            with transaction.atomic():
                is_pasien_baru = request.POST.get('is_pasien_baru') in ['1', 'true', 'True', True]
                
                if is_pasien_baru:
                    no_rm = request.POST.get('no_rm', '').strip() or generate_no_rm()
                    from .services.ktp_validator import parse_flexible_date
                    tgl_lahir_raw = request.POST.get('tanggal_lahir', '').strip()
                    parsed_dob = parse_flexible_date(tgl_lahir_raw, prefer='MDY')
                    tgl_lahir_val = parsed_dob if parsed_dob else tgl_lahir_raw

                    foto_ktp_file = request.FILES.get('foto_ktp')
                    if not foto_ktp_file and request.POST.get('foto_ktp_base64'):
                        import base64
                        from django.core.files.base import ContentFile
                        b64_raw = request.POST.get('foto_ktp_base64', '').strip()
                        if ',' in b64_raw:
                            b64_raw = b64_raw.split(',', 1)[1]
                        try:
                            foto_ktp_file = ContentFile(base64.b64decode(b64_raw), name=f'ktp_{no_rm}.jpg')
                        except Exception:
                            foto_ktp_file = None

                    pasien_obj = Pasien(
                        no_rm=no_rm,
                        nik=request.POST.get('nik', '').strip(),
                        nama_lengkap=request.POST['nama_lengkap'].strip(),
                        tempat_lahir=request.POST.get('tempat_lahir', '').strip(),
                        tanggal_lahir=tgl_lahir_val,
                        jenis_kelamin=request.POST['jenis_kelamin'],
                        agama=request.POST.get('agama', ''),
                        status_perkawinan=request.POST.get('status_perkawinan', ''),
                        pendidikan_terakhir=request.POST.get('pendidikan_terakhir', ''),
                        pekerjaan=request.POST.get('pekerjaan', '').strip(),
                        golongan_darah=request.POST.get('golongan_darah', '-'),
                        alamat=request.POST.get('alamat', '').strip(),
                        rt_rw=request.POST.get('rt_rw', '').strip(),
                        kelurahan=request.POST.get('kelurahan', '').strip(),
                        kecamatan=request.POST.get('kecamatan', '').strip(),
                        kota_kabupaten=request.POST.get('kota_kabupaten', '').strip(),
                        provinsi=request.POST.get('provinsi', '').strip(),
                        no_hp=request.POST.get('no_hp', '').strip(),
                        email=request.POST.get('email', '').strip(),
                        no_bpjs=request.POST.get('no_bpjs', '').strip(),
                        nama_pj=request.POST.get('nama_pj', '').strip(),
                        hubungan_pj=request.POST.get('hubungan_pj', ''),
                        no_hp_pj=request.POST.get('no_hp_pj', '').strip(),
                        alamat_pj=request.POST.get('alamat_pj', '').strip(),
                        foto_ktp=foto_ktp_file,
                        alergi_obat=request.POST.get('alergi_obat', '').strip(),
                        alergi_lain=request.POST.get('alergi_lain', '').strip(),
                    )
                    pasien_obj.full_clean()
                    pasien_obj.save()
                else:
                    pasien_obj = get_object_or_404(Pasien, pk=request.POST['pasien_id'])
                    # If patient has updated BPJS number from form, save it
                    new_bpjs = request.POST.get('no_bpjs', '').strip()
                    if new_bpjs and pasien_obj.no_bpjs != new_bpjs:
                        pasien_obj.no_bpjs = new_bpjs
                        pasien_obj.save(update_fields=['no_bpjs'])

                from akreditasi.models import UnitKerja
                from akreditasi.kontrol_data import invalidate_snapshot_cache

                jenis_kunjungan = request.POST.get('jenis_kunjungan', 'RAJAL')
                no_kunjungan = request.POST.get('no_kunjungan', '').strip() or generate_no_kunjungan(jenis=jenis_kunjungan)
                tgl_masuk = request.POST.get('tanggal_masuk') or timezone.now()
                profile = getattr(request.user, 'profile', None)
                unit_kerja_val = None
                bed_id = request.POST.get('bed')
                if bed_id:
                    bed_obj = Bed.objects.select_related('ruangan__unit_kerja').filter(pk=bed_id).first()
                    if bed_obj and bed_obj.ruangan and bed_obj.ruangan.unit_kerja:
                        unit_kerja_val = bed_obj.ruangan.unit_kerja

                if jenis_kunjungan == 'IGD':
                    unit_kerja_val = UnitKerja.objects.filter(code='IGD').first()
                    poliklinik_val = 'IGD'
                    dpjp_val = (
                        request.POST.get('dpjp_igd_baru', '').strip()
                        or request.POST.get('dpjp_igd_lama', '').strip()
                        or request.POST.get('dpjp', '').strip()
                        or 'dr. Jaga IGD'
                    )
                    triage_val = request.POST.get('triage', '').strip() or 'HIJAU'
                else:
                    poliklinik_val = request.POST.get('poliklinik', '').strip()
                    # RAJAL dengan Poli Tujuan = routing ke poli itu: tanpa
                    # stempel unit poli, kunjungan tetap milik unit pendaftar
                    # dan tidak pernah muncul di antrean poli (stempel menang
                    # atas peta poliklinik, lihat ``visit_unit_code``).
                    if not unit_kerja_val and jenis_kunjungan == 'RAJAL':
                        unit_kerja_val = unit_poli_tujuan(poliklinik_val)
                    if not unit_kerja_val and profile and profile.unit_kerja:
                        unit_kerja_val = profile.unit_kerja
                    dpjp_val = request.POST.get('dpjp', '').strip()
                    triage_val = ''

                k = KunjunganPasien(
                    pasien=pasien_obj,
                    no_kunjungan=no_kunjungan,
                    jenis_kunjungan=jenis_kunjungan,
                    unit_kerja=unit_kerja_val,
                    tanggal_masuk=tgl_masuk,
                    dpjp=dpjp_val,
                    poliklinik=poliklinik_val,
                    penjamin=request.POST.get('penjamin', 'UMUM'),
                    triage=triage_val,
                    catatan_admisi=request.POST.get('catatan_admisi', ''),
                    general_consent=bool(request.POST.get('general_consent')),
                    status='TRIAGE' if jenis_kunjungan == 'IGD' else 'DAFTAR',
                    created_by=request.user,
                )
                if jenis_kunjungan == 'IGD':
                    k.nomor_antrean = generate_nomor_antrean('IGD')
                    k.status_antrean = 'MENUNGGU'
                elif jenis_kunjungan == 'RAJAL':
                    k.nomor_antrean = generate_nomor_antrean('RAJAL', poliklinik_val)
                    k.status_antrean = 'MENUNGGU'

                k.full_clean()
                k.save()
                _apply_dpjp_account(k, request, channel=SOURCE_REGISTRATION)
                invalidate_snapshot_cache()

            messages.success(request, f'✅ Pasien {pasien_obj.nama_lengkap} (RM: {pasien_obj.no_rm}) berhasil didaftarkan. Kunjungan: {k.no_kunjungan}')
            next_url = request.POST.get('next_url')
            if next_url:
                return redirect(next_url)
            # Kunjungan yang sudah milik poli tujuan tidak lagi bisa dibuka
            # petugas pendaftar (403): kembalikan ke dasbor pendaftaran.
            if not can_read_kunjungan(k, getattr(request.user, 'profile', None)):
                return redirect('pasien:pendaftaran_dashboard')
            return redirect('pasien:kunjungan_detail', pk=k.pk)
        except Exception as e:
            messages.error(request, f'Gagal mendaftarkan kunjungan: {e}')

    pasien_id = request.GET.get('pasien')
    ctx = {
        'pasien_list': Pasien.objects.order_by('nama_lengkap'),
        'selected_pasien': Pasien.objects.filter(pk=pasien_id).first() if pasien_id else None,
        'jenis_choices': KunjunganPasien.JENIS_KUNJUNGAN,
        'penjamin_choices': KunjunganPasien.TIPE_PENJAMIN,
        'triage_choices': KunjunganPasien.TRIAGE_CHOICES,
        'poliklinik_choices': POLIKLINIK_CHOICES,
        'dpjp_choices': DPJP_CHOICES,
        'dpjp_accounts': _dpjp_account_choices(),
        'agama_choices': Pasien.AGAMA_CHOICES,
        'status_kawin_choices': Pasien.STATUS_KAWIN_CHOICES,
        'pendidikan_choices': Pasien.PENDIDIKAN_CHOICES,
        'hubungan_pj_choices': Pasien.HUBUNGAN_PJ_CHOICES,
        'goldar_choices': Pasien.GOLDAR,
        'jk_choices': Pasien.JENIS_KELAMIN,
        'auto_no_rm': generate_no_rm(),
        'auto_no_kunjungan_rajal': generate_no_kunjungan('RAJAL'),
        'auto_no_kunjungan_igd': generate_no_kunjungan('IGD'),
    }
    return render(request, 'pasien/kunjungan_form.html', ctx)


@login_required
def cppt_tambah(request, kunjungan_pk):
    k = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    if request.method == 'POST':
        try:
            CPPT.objects.create(
                kunjungan=k, profesi=request.POST['profesi'],
                nama_ppa=request.POST['nama_ppa'], tanggal=request.POST['tanggal'],
                subjektif=request.POST['subjektif'], objektif=request.POST['objektif'],
                asesmen=request.POST['asesmen'], plan=request.POST['plan'],
                verifikasi_dpjp=bool(request.POST.get('verifikasi_dpjp')),
            )
            messages.success(request, 'CPPT berhasil ditambahkan.')
        except Exception as e:
            messages.error(request, f'Gagal: {e}')
    return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)


@login_required
def billing_tambah(request, kunjungan_pk):
    k = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    if request.method == 'POST':
        try:
            BillingItem.objects.create(
                kunjungan=k, kategori=request.POST['kategori'],
                nama_item=request.POST['nama_item'],
                kuantitas=request.POST.get('kuantitas', 1),
                harga_satuan=request.POST.get('harga_satuan', 0),
                kode_icd=request.POST.get('kode_icd', ''),
                dicatat_oleh=request.user,
            )
            messages.success(request, 'Item billing ditambahkan.')
        except Exception as e:
            messages.error(request, f'Gagal: {e}')
    return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)


@login_required
def discharge_proses(request, kunjungan_pk):
    k = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    if request.method == 'POST':
        try:
            total = sum(b.subtotal for b in k.billing.all())
            DischargeRecord.objects.update_or_create(
                kunjungan=k,
                defaults=dict(
                    tanggal_discharge=request.POST['tanggal_discharge'],
                    kondisi_pulang=request.POST['kondisi_pulang'],
                    resume_medis=request.POST['resume_medis'],
                    edukasi_pulang=request.POST.get('edukasi_pulang', ''),
                    obat_pulang=request.POST.get('obat_pulang', ''),
                    jadwal_kontrol=request.POST.get('jadwal_kontrol') or None,
                    total_tagihan=total,
                    status_clearance='CLEARANCE' if request.POST.get('clearance') else 'PROSES',
                    dibuat_oleh=request.user,
                )
            )
            k.status = request.POST.get('status_keluar', 'PULANG')
            k.tanggal_keluar = request.POST['tanggal_discharge']
            k.diagnosa_keluar = request.POST.get('diagnosa_keluar', '')
            k.save()
            if k.bed:
                k.bed.status = 'STERILISASI'
                k.bed.save()
            messages.success(request, 'Discharge berhasil diproses.')
        except Exception as e:
            messages.error(request, f'Gagal: {e}')
    return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)


@login_required
@require_patient_module('ranap')
def bed_management(request):
    ruangan_list = Ruangan.objects.prefetch_related('beds').order_by('jenis', 'kelas', 'kode')
    total_bed    = Bed.objects.exclude(status='TIDAK_AKTIF').count()
    bed_terisi   = Bed.objects.filter(status='TERISI').count()
    bor = round((bed_terisi / total_bed) * 100, 1) if total_bed else 0
    return render(request, 'pasien/bed_management.html', {
        'ruangan_list': ruangan_list, 'total_bed': total_bed,
        'bed_terisi': bed_terisi, 'bor': bor,
    })


@login_required
def discharge_planning_set(request, kunjungan_pk):
    """GAP 2: Set/update discharge planning H-1 on a KunjunganPasien."""
    if request.method != 'POST':
        return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)
    k = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    try:
        k.discharge_planning_aktif = bool(request.POST.get('discharge_planning_aktif'))
        k.discharge_planning_catatan = request.POST.get('discharge_planning_catatan', '').strip()
        tgl = request.POST.get('discharge_planning_tgl', '').strip()
        k.discharge_planning_tgl = tgl if tgl else None
        k.save(update_fields=['discharge_planning_aktif', 'discharge_planning_catatan', 'discharge_planning_tgl'])
        messages.success(request, 'Discharge Planning berhasil diperbarui.')
    except Exception as e:
        messages.error(request, f'Gagal: {e}')
    return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)


@login_required
def api_icd10_master(request):
    """Saran ICD-10 dari master untuk kolom kode diagnosis Langkah 8."""
    from django.db.models import Q

    from klinis.models import MasterIcd10

    awalan_kategori = {
        'I10': ('I10',),
        'I20_I25': ('I20', 'I25'),
        'I50': ('I50',),
        'I48_I49': ('I48', 'I49'),
        'I34_I38': ('I34', 'I35', 'I36', 'I37', 'I38'),
    }
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    awalan = awalan_kategori.get(request.GET.get('kategori', '').strip(), ())
    rows = MasterIcd10.objects.filter(Q(kode__icontains=q) | Q(nama__icontains=q))
    if awalan:
        kode_q = Q()
        for prefix in awalan:
            kode_q |= Q(kode__istartswith=prefix)
        rows = rows.filter(kode_q)
    hasil = [{'kode': row.kode, 'nama': row.nama} for row in rows.order_by('kode')[:10]]
    return JsonResponse(hasil, safe=False)


@login_required
def api_icd10(request):
    """GAP 3: AJAX ICD-10 quick picker — returns max 10 matches as JSON."""
    q = request.GET.get('q', '').strip().lower()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    results = [
        {'kode': kode, 'nama': nama}
        for kode, nama in ICD10_CODES
        if q in kode.lower() or q in nama.lower()
    ][:10]
    return JsonResponse(results, safe=False)


def api_sdki(request):
    """AJAX SDKI quick picker — returns matching SDKI codes as JSON."""
    q = request.GET.get('q', '').strip().lower()
    if len(q) < 2:
        return JsonResponse([{'kode': k, 'nama': n} for k, n in SDKI_CODES[:15]], safe=False)
    results = [
        {'kode': kode, 'nama': nama}
        for kode, nama in SDKI_CODES
        if q in kode.lower() or q in nama.lower()
    ][:15]
    return JsonResponse(results, safe=False)


@login_required
def resume_pdf(request, kunjungan_pk):
    k = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    from .services import bedah_dokumen
    bedah_dokumen.pastikan_boleh_baca(request.user, k)
    if not hasattr(k, 'discharge'):
        messages.error(request, 'Pasien belum memiliki data discharge / resume medis.')
        return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)

    pdf_bytes = generate_resume_pdf(kunjungan_pk, rs=bedah_dokumen.profil_rs_bedah(k))
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename=Resume_Medis_download.pdf'
    return response


# ── GAP 4: E-Prescribing & Farmasi Views ──────────────────────────────────────

@login_required
def resep_buat(request, kunjungan_pk):
    """Legacy entry delegates prescribing to the validated composer of the line.

    F5.3: episode POLI-JANTUNG memakai komposer pada Langkah 8 alur rawat jalan;
    episode IGD tetap diarahkan ke Langkah 8 alur IGD. Hanya tujuan
    pengalihannya yang bercabang — tidak ada peresepan lewat payload bebas di
    kedua jalur.
    """
    from . import poli_registry
    from .services.igd_assessment_workflow import get_visit
    from .services.prescriptions import require_prescriber
    from .models import IgdAssessmentWorkflow
    require_prescriber(request.user)
    target = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    existing = IgdAssessmentWorkflow.objects.filter(kunjungan=target).first()
    if existing is not None:
        poli = poli_registry.by_service_line(existing.service_line)
    elif target.jenis_kunjungan == 'RAJAL' and target.unit_kerja_id:
        poli = poli_registry.by_unit_code(target.unit_kerja.code)
    else:
        poli = None
    rajal = poli is not None
    # Temuan audit #7: episode poli yang flag rilisnya mati tidak boleh masuk
    # lewat pintu lama. Gate yang sama dipakai view asesmen poli.
    if rajal and not poli.enabled():
        raise Http404
    visit, _workflow = get_visit(
        kunjungan_pk, request.user, write=request.method == 'POST',
        service_line=poli.service_line if rajal else None,
    )
    if request.method == 'POST':
        return HttpResponseBadRequest('Gunakan komposer resep terstruktur pada langkah 8; resep tidak dikirim melalui payload nama/harga bebas.')
    if rajal:
        return redirect(reverse('pasien:poli_workflow', args=[visit.pk]) + '?step=8')
    return redirect(reverse('pasien:igd_workflow', args=[visit.pk]) + '?step=8')


@login_required
@require_patient_module('farmasi')
def farmasi_antrean(request):
    from .pharmacy_views import worklist
    return worklist(request)


@login_required
def resep_update_status(request, resep_pk):
    from .pharmacy_views import pharmacy_transition
    return pharmacy_transition(request,resep_pk)


# ── GAP 5: SatuSehat Kemenkes & QR Scanner Views ──────────────────────────────

@login_required
def satusehat_sync_view(request, kunjungan_pk):
    """Kirim encounter FHIR R4 ke SatuSehat Kemenkes."""
    kunjungan = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    result = sync_encounter_satusehat(kunjungan)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json':
        return JsonResponse(result)

    if result['success']:
        messages.success(request, result['message'])
    else:
        messages.error(request, f"Gagal SatuSehat: {result['message']}")
    return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)


@login_required
def api_parse_qr(request):
    """Parse text hasil scan QR KTP/BPJS/SatuSehat."""
    if request.method == 'POST':
        import json
        try:
            body = json.loads(request.body)
            raw = body.get('qr_text', '')
        except Exception:
            raw = request.POST.get('qr_text', '')

        parsed = parse_qr_medis(raw)
        return JsonResponse(parsed)
    return JsonResponse({'error': 'POST method required'}, status=405)


# ── HELPER ANTREAN ────────────────────────────────────────────────────────────

def generate_nomor_antrean(jenis, poliklinik=''):
    """Reserve from the same daily sequence used by the self-service kiosk."""
    from .services.antrean import allocate_queue_number
    return allocate_queue_number(jenis, poliklinik)


# ── DASBOR KHUSUS PENDAFTARAN ─────────────────────────────────────────────────

@login_required
@require_patient_module('pendaftaran')
def pendaftaran_dashboard(request):
    """Dedicated Front-Office Registration & Routing Desk."""
    today = timezone.localdate()
    qs_today = KunjunganPasien.objects.filter(tanggal_masuk__date=today).select_related('pasien', 'created_by')
    profile = getattr(request.user, 'profile', None)

    # Bed availability summary matrix
    ruangan_list = Ruangan.objects.filter(jenis='RANAP').prefetch_related('beds')
    bed_matrix = []
    for r in ruangan_list:
        total = r.beds.exclude(status='TIDAK_AKTIF').count()
        tersedia = r.beds.filter(status='TERSEDIA').count()
        terisi = r.beds.filter(status='TERISI').count()
        bed_matrix.append({
            'ruangan': r,
            'total': total,
            'tersedia': tersedia,
            'terisi': terisi,
            'persen': round((terisi / total) * 100) if total else 0
        })

    kunjungan_hari_ini = list(qs_today.order_by('-tanggal_masuk')[:100])
    for k in kunjungan_hari_ini:
        k.can_detail = boleh_detail_kunjungan(k, profile)
        k.can_pasien = can_read_pasien(k.pasien, profile)

    ctx = {
        'kunjungan_hari_ini': kunjungan_hari_ini,
        'total_hari_ini':      qs_today.count(),
        'ke_igd':              qs_today.filter(jenis_kunjungan='IGD').count(),
        'ke_rajal':            qs_today.filter(jenis_kunjungan='RAJAL').count(),
        'ke_ranap':            qs_today.filter(jenis_kunjungan='RANAP').count(),
        'ke_batal':            qs_today.filter(status='BATAL').count(),
        'poliklinik_choices':  POLIKLINIK_CHOICES,
        'dpjp_choices':        DPJP_CHOICES,
        'dpjp_accounts':       _dpjp_account_choices(),
        'shift_choices':       JadwalDinusAdmission.SHIFT_CHOICES,
        'today_iso':           today.isoformat(),
        'jadwal_hari_ini':     JadwalDinusAdmission.objects.filter(tanggal=today).select_related('petugas'),
        'logbook_hari_ini':    LogbookHarianAdmission.objects.filter(tanggal=today).select_related('petugas')[:50],
        'dpjp_choices_poli':   [
            (val, label, ' '.join(p for p, dps in DPJP_POLI_MAP.items() if val in dps))
            for val, label in DPJP_CHOICES
        ],
        'triage_choices':      KunjunganPasien.TRIAGE_CHOICES,
        'penjamin_choices':    KunjunganPasien.TIPE_PENJAMIN,
        'pasien_recent':       Pasien.objects.order_by('-created_at')[:10],
        'pasien_list':         Pasien.objects.order_by('nama_lengkap'),
        'bed_matrix':          bed_matrix,
        'agama_choices':       Pasien.AGAMA_CHOICES,
        'status_kawin_choices': Pasien.STATUS_KAWIN_CHOICES,
        'pendidikan_choices':  Pasien.PENDIDIKAN_CHOICES,
        'hubungan_pj_choices': Pasien.HUBUNGAN_PJ_CHOICES,
        'goldar_choices':      Pasien.GOLDAR,
        'jk_choices':          Pasien.JENIS_KELAMIN,
        'auto_no_rm':          generate_no_rm(),
        'auto_no_kunjungan_rajal': generate_no_kunjungan('RAJAL'),
        'auto_no_kunjungan_igd': generate_no_kunjungan('IGD'),
        # Reporting metrics
        'total_pasien_baru_hari_ini': Pasien.objects.filter(created_at__date=today).count(),
        'total_pasien_lama_hari_ini': qs_today.exclude(pasien__created_at__date=today).values('pasien').distinct().count(),
    }
    return render(request, 'pasien/pendaftaran_dashboard.html', ctx)


@login_required
@require_patient_module('master_pasien')
def api_cari_pasien(request):
    """API endpoint for live search of patients by No. RM or Name (scoped, PII redacted)."""
    q = request.GET.get('q', '').strip()
    if not q:
        return JsonResponse({'results': []})

    profile = getattr(request.user, 'profile', None)
    qs = scope_pasien_qs(Pasien.objects.all(), profile)
    qs = qs.filter(
        Q(no_rm__icontains=q) |
        Q(nama_lengkap__icontains=q)
    ).order_by('nama_lengkap')[:20]

    results = []
    for p in qs:
        results.append({
            'id': p.pk,
            'no_rm': p.no_rm,
            'nama_lengkap': p.nama_lengkap,
            'tanggal_lahir': p.tanggal_lahir.strftime('%d/%m/%Y') if p.tanggal_lahir else '',
            'tanggal_lahir_raw': p.tanggal_lahir.strftime('%Y-%m-%d') if p.tanggal_lahir else '',
            'umur': p.umur,
            'jenis_kelamin': p.get_jenis_kelamin_display(),
        })
    return JsonResponse({'results': results})


@login_required
@require_patient_module('master_pasien')
def api_cek_nik(request):
    """API endpoint to check duplicate NIK / No RM (scoped, no PII leak)."""
    nik = request.GET.get('nik', '').strip()
    no_rm = request.GET.get('no_rm', '').strip()
    profile = getattr(request.user, 'profile', None)
    qs = scope_pasien_qs(Pasien.objects.all(), profile)
    p = None
    if nik:
        p = qs.filter(nik=nik).first()
    elif no_rm:
        p = qs.filter(no_rm=no_rm).first()

    decoded = {}
    valid = True
    if nik:
        from .services.ktp_validator import decode_nik
        decoded = decode_nik(nik)
        valid = decoded.get('valid', False)

    resp = {
        'exists': bool(p),
        'valid': valid,
        'decoded': decoded,
    }
    if p:
        resp['pasien'] = {'id': p.pk, 'no_rm': p.no_rm}
    return JsonResponse(resp)


_KTP_MAX_BYTES = 8 * 1024 * 1024
_KTP_BASE64_KEYS = ('foto_ktp_base64', 'image_base64', 'foto_ktp', 'image', 'file')


def _decode_ktp_base64(raw):
    """Decode a data URL or bare base64 string into bytes, or None."""
    import base64
    import binascii
    if not raw or not isinstance(raw, str):
        return None
    payload = raw.strip()
    if payload.startswith('data:') and ',' in payload:
        payload = payload.split(',', 1)[1]
    payload = ''.join(payload.split())
    payload += '=' * (-len(payload) % 4)
    try:
        return base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError):
        return None


def _ktp_image_bytes_from_request(request):
    """Return ``(image_bytes, error)`` for every upload shape the UI can send.

    The camera path posts ``{"foto_ktp_base64": "data:image/jpeg;base64,..."}``
    while the file path posts multipart ``foto_ktp``. Accepting only
    ``image_base64`` silently broke the camera scan with a 400.
    """
    for field in ('foto_ktp', 'image', 'file', 'ktp'):
        upload = request.FILES.get(field)
        if upload is not None:
            data = upload.read()
            if not data:
                return None, 'Berkas gambar KTP kosong.'
            if len(data) > _KTP_MAX_BYTES:
                return None, 'Ukuran gambar KTP terlalu besar (maks 8 MB). Perkecil foto lalu ulangi.'
            return data, ''

    payload = {}
    if request.content_type == 'application/json':
        import json
        try:
            payload = json.loads(request.body or b'{}')
        except Exception:
            return None, 'Body JSON tidak valid.'
        if not isinstance(payload, dict):
            return None, 'Body JSON harus berupa objek.'
    else:
        payload = request.POST

    for key in _KTP_BASE64_KEYS:
        data = _decode_ktp_base64(payload.get(key))
        if data:
            if len(data) > _KTP_MAX_BYTES:
                return None, 'Ukuran gambar KTP terlalu besar (maks 8 MB). Perkecil foto lalu ulangi.'
            return data, ''

    return None, 'Berkas gambar KTP tidak ditemukan. Kirim multipart "foto_ktp" atau JSON "foto_ktp_base64".'


@login_required
@require_patient_module('pendaftaran')
def api_ocr_ktp(request):
    """API endpoint for KTP image upload/webcam OCR extraction.
    
    Adheres to STARKES SKP 1 (two-identifier patient verification) and MRMIK standards.
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Method not allowed'}, status=405)

    image_bytes, extract_error = _ktp_image_bytes_from_request(request)
    if not image_bytes:
        return JsonResponse({'success': False, 'error': extract_error}, status=400)

    from .services.ktp_ocr import extract_ktp_pasien_detailed
    from .services.ktp_validator import decode_nik

    data, ocr_error = extract_ktp_pasien_detailed(image_bytes)
    if ocr_error:
        # 200 + success=False so the browser shows the reason instead of a
        # silent blank form (the old behaviour hid every failure mode).
        return JsonResponse({'success': False, 'error': ocr_error, 'data': data})

    nik = data.get('nik', '')
    profile = getattr(request.user, 'profile', None)
    qs = scope_pasien_qs(Pasien.objects.all(), profile)
    is_existing = False
    if nik and len(nik) == 16:
        is_existing = qs.filter(nik=nik).exists()

    nik_decoded = decode_nik(nik) if nik else {}

    return JsonResponse({
        'success': True,
        'data': data,
        'is_existing_patient': is_existing,
        'nik_decoded': nik_decoded,
    })


def _dpjp_account_choices():
    """Akun dokter yang dapat dipilih sebagai DPJP (ADR-12 opsi b)."""
    from .services.poli_dpjp import dpjp_display_name, eligible_dpjp_accounts
    return [
        (account.pk, dpjp_display_name(account))
        for account in eligible_dpjp_accounts()
    ]


def _apply_dpjp_account(visit, request, *, channel):
    """F0.11/ADR-12: tetapkan DPJP berbasis akun dalam transaksi yang sama.

    Hanya akun dokter aktif yang dapat dipilih — tidak ada jalur "buat akun
    dari nama". Bila tidak ada ``dpjp_user`` yang dikirim, tidak ada penugasan
    yang dibuat dan jalur lama (string ``dpjp``) berjalan seperti sebelumnya.
    """
    raw = (request.POST.get('dpjp_user') or '').strip()
    if not raw:
        return None
    from .services.poli_dpjp import assign_dpjp, eligible_dpjp_accounts
    doctor = eligible_dpjp_accounts().filter(pk=raw).first()
    if doctor is None:
        raise PermissionDenied('Akun DPJP yang dipilih bukan akun dokter aktif.')
    assignment, _created = assign_dpjp(visit, doctor, request.user, channel=channel)
    return assignment


@login_required
def pendaftaran_route(request, pk):
    """Route a registered visit to IGD or Poli Rawat Jalan."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        tujuan = request.POST.get('tujuan')
        dpjp = request.POST.get('dpjp', '')
        flag = request.POST.get('flag_khusus', 'NORMAL')
        try:
            with transaction.atomic():
                if tujuan == 'IGD':
                    k.jenis_kunjungan = 'IGD'
                    k.poliklinik = 'IGD'
                    from akreditasi.models import UnitKerja
                    igd_unit = UnitKerja.objects.filter(code='IGD').first()
                    if igd_unit:
                        k.unit_kerja = igd_unit
                    k.triage = request.POST.get('triage', 'HIJAU')
                    k.flag_khusus = flag
                    k.status = 'TRIAGE'
                    k.status_antrean = 'MENUNGGU'
                    if not k.nomor_antrean:
                        k.nomor_antrean = generate_nomor_antrean('IGD')
                    if dpjp:
                        assert_display_writable(k, dpjp)
                        k.dpjp = dpjp
                    k.save()
                    _apply_dpjp_account(k, request, channel=SOURCE_REGISTRATION)
                elif tujuan == 'RAJAL':
                    poli_dict = dict(POLIKLINIK_CHOICES)
                    poli_key = request.POST.get('poliklinik', '')
                    k.jenis_kunjungan = 'RAJAL'
                    k.poliklinik = poli_dict.get(poli_key, poli_key)
                    # Stempel unit dibaca dari ``poli_key`` (KODE, mis.
                    # 'POLI_JANTUNG') — bukan dari ``k.poliklinik`` yang sudah
                    # berisi LABEL dan karena itu tidak pernah cocok dengan
                    # kunci ``POLI_UNIT_CODE``. Tanpa stempel ini episode rajal
                    # tidak punya unit, sehingga ``require_rajal_jantung_episode``
                    # menolak setiap langkah klinis POLI-JANTUNG.
                    from akreditasi.layanan_unit import POLI_UNIT_CODE
                    from akreditasi.models import UnitKerja
                    rajal_unit_code = POLI_UNIT_CODE.get(poli_key)
                    # ``POLI_UNIT_CODE['POLI_UMUM'] is None``: poliklinik itu
                    # memang belum punya unit kerja, jadi unit dibiarkan kosong
                    # alih-alih menebak unit lain.
                    if rajal_unit_code:
                        rajal_unit = UnitKerja.objects.filter(code=rajal_unit_code).first()
                        if rajal_unit:
                            k.unit_kerja = rajal_unit
                    k.flag_khusus = flag
                    k.status = 'DAFTAR'
                    k.status_antrean = 'MENUNGGU'
                    if not k.nomor_antrean:
                        k.nomor_antrean = generate_nomor_antrean('RAJAL', k.poliklinik)
                    if dpjp:
                        assert_display_writable(k, dpjp)
                        k.dpjp = dpjp
                    k.save()
                    _apply_dpjp_account(k, request, channel=SOURCE_REGISTRATION)
                else:
                    messages.error(request, 'Pilih tujuan: IGD atau Poli Rawat Jalan.')
                    return redirect('pasien:pendaftaran_dashboard')
            from akreditasi.kontrol_data import invalidate_snapshot_cache
            invalidate_snapshot_cache()
            if tujuan == 'IGD':
                messages.success(request, f'Pasien {k.pasien.nama_lengkap} diarahkan ke IGD ({k.get_triage_display()}) — Antrean: {k.nomor_antrean}.')
                return redirect('pasien:igd_dashboard')
            messages.success(request, f'Pasien {k.pasien.nama_lengkap} diarahkan ke {k.poliklinik} — Antrean: {k.nomor_antrean}.')
            return redirect('pasien:rajal_dashboard')
        except Exception as e:
            messages.error(request, f'Gagal routing: {e}')
    return redirect('pasien:pendaftaran_dashboard')


# ── DASBOR IGD ───────────────────────────────────────────────────────────────

ACTIVE_IGD_STATUSES = ['DAFTAR', 'TRIAGE', 'ASESMEN', 'PENUNJANG', 'TINDAKAN', 'DISPOSISI']


@login_required
@require_patient_module('igd')
def igd_dashboard(request):
    """Dedicated Emergency Department (IGD) Clinical Dashboard with Dwell-Time."""
    triage_filter = request.GET.get('triage', '')
    qs = KunjunganPasien.objects.filter(
        jenis_kunjungan='IGD',
        status__in=ACTIVE_IGD_STATUSES
    ).select_related('pasien', 'bed').prefetch_related(
        'order_penunjang',
        'tindakan_asesmen__standard_item',
        'tindakan_asesmen__icd9',
        'tindakan_asesmen__siki',
    )

    if triage_filter:
        qs = qs.filter(triage=triage_filter)
    qs = qs.order_by('triage', 'tanggal_masuk')

    def _cnt(t):
        return KunjunganPasien.objects.filter(jenis_kunjungan='IGD', status__in=ACTIVE_IGD_STATUSES, triage=t).count()

    available_beds = (
        Bed.objects.filter(status='TERSEDIA')
        .select_related('ruangan')
        .order_by('ruangan__kelas', 'ruangan__kode', 'kode_bed')
    )
    try:
        critical_orders = (
            OrderPenunjang.objects.filter(
                kunjungan__jenis_kunjungan='IGD',
                is_critical_value=True
            )
            .select_related('kunjungan__pasien')
            .order_by('-created_at')[:5]
        )
        critical_orders = list(critical_orders)  # force eval now
    except Exception:
        critical_orders = []
    try:
        active_bookings = list(
            BookingKamar.objects.filter(
                status='BOOKED',
                batas_waktu__gte=timezone.now()
            )
            .select_related('pasien', 'bed__ruangan')
            .order_by('-waktu_booking')[:10]
        )
    except Exception:
        active_bookings = []
    # Bed matrix for IGD (Revisi 02 — "Tampilkan manajemen bed")
    ruangan_list = Ruangan.objects.prefetch_related('beds').order_by('kode')
    bed_matrix = []
    for r in ruangan_list:
        total = r.beds.exclude(status='TIDAK_AKTIF').count()
        if total == 0:
            continue
        tersedia = r.beds.filter(status='TERSEDIA').count()
        terisi = r.beds.filter(status='TERISI').count()
        bed_matrix.append({
            'ruangan': r,
            'total': total,
            'tersedia': tersedia,
            'terisi': terisi,
            'persen': round((terisi / total) * 100) if total else 0,
        })

    # Pilihan pemeriksaan penunjang berasal dari katalog (ItemPenunjang),
    # bukan daftar teks bebas — lihat _penunjang_order_choices().

    ctx = {
        'pasien_igd_list':    qs,
        'triage_filter':      triage_filter,
        'count_merah':        _cnt('MERAH'),
        'count_kuning':       _cnt('KUNING'),
        'count_hijau':        _cnt('HIJAU'),
        'count_hitam':        _cnt('HITAM'),
        'available_beds':     available_beds,
        'bed_matrix':         bed_matrix,
        'penunjang_items':    _penunjang_order_choices(),
        'lab_items':          _penunjang_order_choices('LAB'),
        'critical_orders':    critical_orders,
        'active_bookings':    active_bookings,
        'triage_choices':     KunjunganPasien.TRIAGE_CHOICES,
        'kondisi_choices':    DischargeRecord.KONDISI_PULANG,
        'ews_data':           {k.pk: k.hitung_news_score() for k in qs},
        'igd_workflow_enabled': settings.IGD_WORKFLOW_ENABLED,
        'profesi_cppt':       CPPT.PROFESI,
        'icd10_codes':        ICD10_CODES,
        'sdki_codes':         SDKI_CODES,
        'icd9_list':          MasterIcd9.objects.all().order_by('kode'),
        'ep_sub_choices':     StandardItem.objects.values_list('sub_standard', flat=True).distinct().order_by('sub_standard'),
        'all_sub_standards':  StandardItem.objects.values('sub_standard', 'category__name', 'category__code').distinct().order_by('category__code', 'sub_standard'),
        'all_standard_items': StandardItem.objects.select_related('category').order_by('category__order', 'order', 'code'),
        'aturan_rules':       [
            {
                'rule': r,
                'sub_standard': r.sub_standard,
                'deskripsi': r.label,
                'standard_item': StandardItem.objects.filter(sub_standard=r.sub_standard).first(),
                'unresolved': not StandardItem.objects.filter(sub_standard=r.sub_standard).exists(),
            }
            for r in AturanEpAsesmen.objects.filter(layanan='').order_by('urutan')
        ],
        'pemetaan_3s':        Pemetaan3S.objects.select_related('sdki', 'slki', 'siki').all(),
        'slki_list':          SlkiLuaran.objects.all().order_by('kode'),
        'siki_list':          SikiIntervensi.objects.all().order_by('kode'),
        'status_choices':     [(s, l) for s, l in KunjunganPasien.STATUS_KUNJUNGAN if s in ACTIVE_IGD_STATUSES],
    }
    return render(request, 'pasien/igd_dashboard.html', ctx)


@login_required
def igd_ttv_update(request, pk):
    """Quick TTV & Tindakan ICD-9-CM entry from IGD dashboard."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        try:
            k.ttv_sistole = int(request.POST['ttv_sistole']) if request.POST.get('ttv_sistole') else None
            k.ttv_diastole = int(request.POST['ttv_diastole']) if request.POST.get('ttv_diastole') else None
            k.ttv_nadi = int(request.POST['ttv_nadi']) if request.POST.get('ttv_nadi') else None
            k.ttv_rr = int(request.POST['ttv_rr']) if request.POST.get('ttv_rr') else None
            k.ttv_suhu = float(request.POST['ttv_suhu'].strip().replace(',', '.')) if request.POST.get('ttv_suhu') and request.POST['ttv_suhu'].strip() else None
            k.ttv_spo2 = int(request.POST['ttv_spo2']) if request.POST.get('ttv_spo2') else None
            k.ttv_gcs = request.POST.get('ttv_gcs', '').strip()
            k.ttv_skala_nyeri = int(request.POST['ttv_skala_nyeri']) if request.POST.get('ttv_skala_nyeri') else None
            k.icd9_tindakan = request.POST.get('icd9_tindakan', '').strip()
            if request.POST.get('diagnosa_masuk'):
                k.diagnosa_masuk = request.POST.get('diagnosa_masuk').strip()
            if 'diagnosa_keperawatan_sdki' in request.POST:
                k.diagnosa_keperawatan_sdki = request.POST.get('diagnosa_keperawatan_sdki', '').strip()
            k.status = 'ASESMEN'
            k.save()
            messages.success(request, f'TTV Pasien {k.pasien.nama_lengkap} berhasil diperbarui.')
        except Exception as e:
            messages.error(request, f'Gagal update TTV: {e}')
    return redirect('pasien:igd_dashboard')


@login_required
@require_POST
def igd_kunjungan_edit(request, pk):
    kunjungan = get_object_or_404(KunjunganPasien, pk=pk, jenis_kunjungan='IGD')
    catatan_admisi = request.POST.get('catatan_admisi', '').strip()
    dpjp = request.POST.get('dpjp', '').strip()
    triage = request.POST.get('triage', '').strip()
    penjamin = request.POST.get('penjamin', '').strip()
    diagnosa_masuk = request.POST.get('diagnosa_masuk', '').strip()
    diagnosa_sdki = request.POST.get('diagnosa_keperawatan_sdki', '').strip()

    with transaction.atomic():
        if catatan_admisi:
            kunjungan.catatan_admisi = catatan_admisi
        if dpjp:
            assert_display_writable(kunjungan, dpjp)
            kunjungan.dpjp = dpjp
        if triage in dict(KunjunganPasien.TRIAGE_CHOICES):
            kunjungan.triage = triage
        if penjamin in dict(KunjunganPasien.TIPE_PENJAMIN):
            kunjungan.penjamin = penjamin
        if diagnosa_masuk:
            kunjungan.diagnosa_masuk = diagnosa_masuk
        if diagnosa_sdki:
            kunjungan.diagnosa_keperawatan_sdki = diagnosa_sdki

        kunjungan.save()
        _apply_dpjp_account(kunjungan, request, channel=SOURCE_REGISTRATION)

    messages.success(request, f"Data kunjungan {kunjungan.no_kunjungan} berhasil diperbarui.")
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or reverse('pasien:igd_dashboard')
    return redirect(next_url)


@login_required
@require_POST
def igd_kunjungan_batal(request, pk):
    kunjungan = get_object_or_404(KunjunganPasien, pk=pk, jenis_kunjungan='IGD')
    alasan = request.POST.get('alasan_batal', '').strip() or 'Dibatalkan oleh petugas'

    if kunjungan.bed:
        bed = kunjungan.bed
        bed.status = 'TERSEDIA'
        bed.save()
        kunjungan.bed = None

    kunjungan.status = 'BATAL'
    waktu_str = timezone.now().strftime('%d/%m/%Y %H:%M')
    prefix = f"[BATAL {waktu_str} oleh {request.user.username}]: {alasan}"
    kunjungan.catatan_admisi = f"{prefix}\n{kunjungan.catatan_admisi}".strip()
    kunjungan.save()

    messages.warning(request, f"Kunjungan {kunjungan.no_kunjungan} telah dibatalkan.")
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or reverse('pasien:igd_dashboard')
    return redirect(next_url)


@login_required
@require_POST
def igd_status_update(request, pk):
    kunjungan = get_object_or_404(KunjunganPasien, pk=pk, jenis_kunjungan='IGD')
    new_status = request.POST.get('status', '').strip()
    valid_statuses = dict(KunjunganPasien.STATUS_KUNJUNGAN)

    if new_status not in valid_statuses:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'message': 'Status tidak valid'}, status=400)
        messages.error(request, 'Status tidak valid.')
        return redirect('pasien:igd_dashboard')

    kunjungan.status = new_status
    kunjungan.save()

    label = valid_statuses[new_status]
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'status': 'ok',
            'new_status': new_status,
            'label': label,
            'message': f"Status pasien diubah menjadi {label}."
        })

    messages.success(request, f"Status pasien {kunjungan.no_kunjungan} diubah menjadi {label}.")
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or reverse('pasien:igd_dashboard')
    return redirect(next_url)


# ── DASBOR POLI RAWAT JALAN ───────────────────────────────────────────────────

#: Kode unit -> kode pilihan poliklinik; kebalikan ``POLI_UNIT_CODE``.
_UNIT_TO_POLIKLINIK = {unit: code for code, unit in POLI_UNIT_CODE.items()}
_POLIKLINIK_LABEL = dict(POLIKLINIK_CHOICES)


def _queue_unit_label(visit, index=None):
    """Label poliklinik satu baris antrean, dari unit yang benar-benar melayani.

    Kolom ``poliklinik`` dapat berisi kode lama (mis. ``POLI_ANAK`` pada episode
    jantung), sehingga membaca kolom itu saja membuat tabel dan pill berbeda
    pendapat. Unit kerja menang; kolom dipakai hanya bila tidak ada unit.
    """
    code = visit_unit_code(visit, index if index is not None else alias_index())
    if code:
        poli_code = _UNIT_TO_POLIKLINIK.get(code)
        if poli_code:
            return _POLIKLINIK_LABEL.get(poli_code, poli_code)
        unit = getattr(visit, 'unit_kerja', None)
        if unit is not None and unit.name:
            return unit.name
    raw = visit.poliklinik or ''
    return _POLIKLINIK_LABEL.get(raw, raw) or 'Poli Umum'


@login_required
@require_patient_module('rajal')
def rajal_dashboard(request):
    """Dedicated Outpatient Clinics (Poli Rawat Jalan) Dashboard."""
    poli_filter = request.GET.get('poli', '')
    profile = getattr(request.user, 'profile', None)
    base_qs = scope_kunjungan_qs(KunjunganPasien.objects.filter(
        jenis_kunjungan='RAJAL',
        status__in=['DAFTAR', 'ASESMEN']
    ), profile).select_related('pasien', 'unit_kerja', 'bed__ruangan')

    # Hitungan per poli memakai kode unit (``akreditasi.layanan_unit``), bukan
    # potongan label: ``poliklinik`` berisi campuran label pilihan
    # ('Poli Anak (Pediatri)') dan kode ('POLI_ANAK'), sehingga pencocokan
    # substring melewatkan baris berkode. Satu lintasan dipakai untuk hitungan
    # sekaligus daftar PK per unit, supaya tabel dan angka pill tidak bisa
    # berbeda pendapat.
    index = alias_index()
    per_unit_count = {}
    per_unit_pks = {}
    per_poliklinik_exact = {}
    for kunjungan in base_qs:
        kode_unit = visit_unit_code(kunjungan, index)
        if kode_unit:
            per_unit_count[kode_unit] = per_unit_count.get(kode_unit, 0) + 1
            per_unit_pks.setdefault(kode_unit, []).append(kunjungan.pk)
        else:
            # Poliklinik tanpa unit kerja (mis. POLI_UMUM): tidak ada kode unit
            # yang bisa dipakai, jadi hitung lewat kecocokan persis kode/label.
            nilai = kunjungan.poliklinik
            per_poliklinik_exact[nilai] = per_poliklinik_exact.get(nilai, 0) + 1

    poli_counts = {}
    for code, label in POLIKLINIK_CHOICES:
        unit_code = POLI_UNIT_CODE.get(code)
        if unit_code:
            count = per_unit_count.get(unit_code, 0)
        else:
            count = per_poliklinik_exact.get(code, 0) + per_poliklinik_exact.get(label, 0)
        poli_counts[code] = {'label': label, 'count': count}

    qs = base_qs
    poli_active_code = ''
    if poli_filter:
        unit_code = resolve_code(poli_filter, None, index)
        if unit_code:
            qs = qs.filter(pk__in=per_unit_pks.get(unit_code, []))
            poli_active_code = next(
                (code for code, target in POLI_UNIT_CODE.items() if target == unit_code), '')
        else:
            qs = qs.filter(poliklinik__icontains=poli_filter)
    qs = qs.order_by('status_antrean', 'tanggal_masuk')

    # F0.11: penetapan DPJP episode POLI-JANTUNG langsung dari antrean. Hanya
    # episode ber-unit POLI-JANTUNG dan pengguna berwenang administrasi yang
    # mendapat pemilih; akun dokter diambil dari ORM, bukan DPJP_CHOICES.
    from . import poli_registry
    from .services.poli_completeness import poli_completeness
    from .services.poli_dpjp import can_assign_dpjp, eligible_dpjp_accounts
    from .services.poli_rbac import resolve_role
    from .services.poli_bedah_alur import pemicu_alur

    rows = list(qs)
    # Seluruh poli terdaftar (registri), bukan hanya Jantung.
    poli_visit_ids = {
        k.pk for k in rows
        if k.unit_kerja_id and k.unit_kerja.code in poli_registry.rajal_unit_codes()
    }
    active_dpjp_doctor = {}
    if poli_visit_ids:
        for assignment in PenugasanDpjpEpisode.objects.filter(
                visit_id__in=poli_visit_ids, is_active=True,
        ).only('visit_id', 'doctor_id'):
            active_dpjp_doctor[assignment.visit_id] = assignment.doctor_id
    assignable_dpjp_visit_ids = {
        k.pk for k in rows if k.pk in poli_visit_ids and can_assign_dpjp(request.user, k)
    }
    dpjp_accounts = list(eligible_dpjp_accounts()) if assignable_dpjp_visit_ids else []
    from django.contrib.auth import get_user_model
    User = get_user_model()
    dpjp_name = {}
    if active_dpjp_doctor:
        for akun in User.objects.filter(pk__in=set(active_dpjp_doctor.values())).select_related('profile'):
            dpjp_name[akun.pk] = (getattr(getattr(akun, 'profile', None), 'full_name', '')
                                  or akun.username)

    # ── F8.1–F8.3: deep-link langkah + indikator keselamatan per baris ──────
    # Tautan hanya dirender untuk episode POLI-JANTUNG saat flag rilis aktif
    # (ADR-8) dan akun ini punya peran asesmen: route asesmen menolak peran
    # lain dengan 403, dan tautan yang pasti ditolak bukan tautan.
    poli_workflows = {
        workflow.kunjungan_id: workflow
        for workflow in IgdAssessmentWorkflow.objects.filter(
            kunjungan_id__in=poli_visit_ids,
            service_line__in=poli_registry.rajal_service_lines(),
        )
    } if poli_visit_ids else {}
    # Alergi: baris terstruktur aktif (F3) atau kolom teks lama — keduanya
    # data nyata, tidak ada badge hiasan.
    allergy_patient_ids = set(
        AlergiPasienTerstruktur.objects.filter(
            pasien_id__in={k.pasien_id for k in rows}, active=True,
        ).values_list('pasien_id', flat=True)
    )
    # Nilai kritis yang belum di-read-back: yang belum dibaca, bukan semua
    # nilai kritis historis.
    unread_critical_visit_ids = set(
        OrderPenunjang.objects.filter(
            kunjungan_id__in=[k.pk for k in rows],
            is_critical_value=True, critical_readback_at__isnull=True,
        ).values_list('kunjungan_id', flat=True)
    )
    # Episode POLI-JANTUNG yang dilepas dari antrean karena transfer cito ke
    # IGD tetap perlu disposisi akhir DPJP: dicantumkan terpisah dari antrean.
    from .services.poli_transfer import episode_dialihkan
    dialihkan_igd = []
    unit_dialihkan = [
        spec.unit_code for spec in poli_registry._REGISTRY
        if poli_active_code in ('', spec.poli_code)
    ]
    if unit_dialihkan:
        dialihkan_igd = episode_dialihkan(scope_kunjungan_qs(
            KunjunganPasien.objects.filter(unit_kerja__code__in=unit_dialihkan), profile))

    # Tautan langkah muncul per unit: flag poli itu aktif dan akun ini punya
    # peran asesmen di salah satu episodenya (peran dinilai sekali per unit).
    deep_link_unit = {}
    for kandidat in [k for k in rows if k.pk in poli_visit_ids] + list(dialihkan_igd):
        kode_unit = kandidat.unit_kerja.code if kandidat.unit_kerja_id else None
        if kode_unit in deep_link_unit:
            continue
        spec = poli_registry.by_unit_code(kode_unit)
        deep_link_unit[kode_unit] = bool(
            spec is not None and spec.enabled()
            and resolve_role(request.user, kandidat) is not None)
    poli_deep_links = any(deep_link_unit.values())
    # Tempelkan penanda ke baris yang sudah dievaluasi di atas, supaya template
    # tidak butuh lookup dict bersarang (dan tidak menambah query per baris).
    for kunjungan in rows:
        kunjungan.dpjp_assignable = kunjungan.pk in assignable_dpjp_visit_ids
        kunjungan.dpjp_doctor_id = active_dpjp_doctor.get(kunjungan.pk)
        kunjungan.has_allergy = bool(
            kunjungan.pasien.has_alergi or kunjungan.pasien_id in allergy_patient_ids
        )
        kunjungan.unit_label = _queue_unit_label(kunjungan, index)
        kunjungan.unread_critical = kunjungan.pk in unread_critical_visit_ids
        # Penanda khas Bedah dari draf alur (Langkah 3 antikoagulan, Langkah 8 klasifikasi).
        kunjungan.on_anticoagulant = False
        kunjungan.is_cito = False
        wf = poli_workflows.get(kunjungan.pk)
        if wf is not None and wf.service_line == 'RAJAL_BEDAH':
            kunjungan.on_anticoagulant = (
                ((wf.draft_payload or {}).get('3') or {}).get('antikoagulan_status')
                in ('ADA_PATUH', 'ADA_TIDAK_PATUH'))
            kunjungan.is_cito = bool(pemicu_alur(wf)['prioritas_tinggi'])
        # DPJP tampil: teks kunjungan, atau nama dokter penugasan aktif bila teks kosong.
        kunjungan.dpjp_label = (kunjungan.dpjp or '').strip() or dpjp_name.get(
            active_dpjp_doctor.get(kunjungan.pk), '')
        kunjungan.poli_deep_link = bool(
            kunjungan.pk in poli_visit_ids
            and deep_link_unit.get(kunjungan.unit_kerja.code if kunjungan.unit_kerja_id else None))
        kunjungan.legacy_actions = not kunjungan.poli_deep_link
        if kunjungan.poli_deep_link:
            # F8.2: satu tombol SOAP, dua target, satu aturan bernama.
            kunjungan.soap_step = poli_completeness(
                poli_workflows.get(kunjungan.pk)).soap_step

    # Label filter untuk judul kartu dan pesan kosong: pengguna membaca nama
    # poli, bukan kode unit yang datang dari query string.
    poli_filter_label = ''
    if poli_filter:
        if poli_active_code:
            poli_filter_label = _POLIKLINIK_LABEL.get(poli_active_code, '')
        if not poli_filter_label:
            poli_filter_label = next(
                (label for code, label in POLIKLINIK_CHOICES
                 if poli_filter.upper() in (code, label.upper())),
                poli_filter,
            )

    available_beds = (
        Bed.objects.filter(status='TERSEDIA')
        .select_related('ruangan')
        .order_by('ruangan__kelas', 'ruangan__kode', 'kode_bed')
    )

    try:
        active_bookings = list(
            BookingKamar.objects.filter(
                status='BOOKED',
                batas_waktu__gte=timezone.now()
            )
            .select_related('pasien', 'bed__ruangan')
            .order_by('-waktu_booking')[:10]
        )
    except Exception:
        active_bookings = []
    try:
        critical_orders = list(
            OrderPenunjang.objects.filter(
                kunjungan__jenis_kunjungan='RAJAL',
                is_critical_value=True
            )
            .select_related('kunjungan__pasien')
            .order_by('-created_at')[:5]
        )
    except Exception:
        critical_orders = []

    ctx = {
        'dialihkan_igd':       dialihkan_igd,
        'pasien_rajal_list':   qs,
        'poli_filter':         poli_filter,
        'poliklinik_choices':  POLIKLINIK_CHOICES,
        'poli_counts':         poli_counts,
        'poli_active_code':    poli_active_code,
        'penunjang_items':     _penunjang_order_choices(),
        'available_beds':      available_beds,
        'poli_filter_label':   poli_filter_label,
        'active_bookings':     active_bookings,
        'critical_orders':     critical_orders,
        'kondisi_choices':     DischargeRecord.KONDISI_PULANG,
        'dpjp_accounts':       dpjp_accounts,
        'assignable_dpjp_visit_ids': assignable_dpjp_visit_ids,
        'active_dpjp_doctor':  active_dpjp_doctor,
        'poli_deep_links':     poli_deep_links,
        # Tombol pendaftaran hanya untuk akun yang boleh membuka dasbor
        # pendaftaran; staf poli akan menerima 403 di sana.
        'boleh_pendaftaran':   has_patient_module(request.user, 'pendaftaran'),
    }
    return render(request, 'pasien/rajal_dashboard.html', ctx)


@login_required
@require_patient_module('rajal')
def rajal_longitudinal(request, pk):
    """F8.4 — panel pratinjau longitudinal RME, dirender server (tanpa JS).

    Riwayat, tren TTV/LVEF, alergi, dan obat aktif dibaca dari data yang sudah
    ada; kunjungan di luar lingkup unit profil tidak ikut tampil.
    """
    from .services.poli_longitudinal import longitudinal_panel

    profile = getattr(request.user, 'profile', None)
    kunjungan = get_object_or_404(
        scope_kunjungan_qs(KunjunganPasien.objects.select_related('pasien'), profile),
        pk=pk,
    )
    return render(request, 'pasien/rajal_longitudinal.html', {
        'kunjungan': kunjungan,
        'pasien': kunjungan.pasien,
        'panel': longitudinal_panel(kunjungan, profile),
    })

def _kunjungan_berwenang(request, pk):
    """Kunjungan yang boleh disentuh pengguna, atau 403/404.

    Temuan audit #2: ketiga endpoint antrean/TTV sebelumnya hanya
    ``login_required`` sehingga unit lain dan akun tanpa profil dapat menulis
    kunjungan mana pun. Profil kosong bukan berarti "tanpa batas":
    ``get_unit_scope(None)`` sengaja mengembalikan ``None`` untuk admin, jadi
    pemeriksaannya eksplisit di sini.
    """
    kunjungan = get_object_or_404(KunjunganPasien, pk=pk)
    if getattr(request.user, 'is_superuser', False):
        return kunjungan
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        raise PermissionDenied('Profil pengguna diperlukan untuk mengakses kunjungan.')
    if not can_read_kunjungan(kunjungan, profile):
        raise PermissionDenied('Kunjungan berada di luar unit kerja Anda.')
    return kunjungan


@login_required
@require_patient_module('rajal')
def rajal_antrean_status(request, pk):
    """Update Outpatient queue caller status (MENUNGGU/DIPANGGIL/SEDANG_DILAYANI/SELESAI)."""
    k = _kunjungan_berwenang(request, pk)
    if request.method == 'POST':
        st = request.POST.get('status_antrean')
        if st in ['MENUNGGU', 'DIPANGGIL', 'SEDANG_DILAYANI', 'SELESAI']:
            # Pasien tidak boleh masuk asesmen tanpa DPJP yang bertanggung jawab:
            # status kunjungan ikut naik ke ASESMEN di transisi ini, sehingga
            # penolakan harus terjadi sebelum ada mutasi apa pun.
            if st == 'SEDANG_DILAYANI' and not (k.dpjp or '').strip():
                messages.error(
                    request,
                    f'Antrean {k.nomor_antrean or k.no_kunjungan} belum dapat dilayani: '
                    'DPJP belum ditetapkan. Tetapkan DPJP terlebih dahulu.'
                )
            else:
                k.status_antrean = st
                if st == 'SEDANG_DILAYANI':
                    k.status = 'ASESMEN'
                k.save()
                messages.info(request, f'Status Antrean {k.nomor_antrean} ({k.pasien.nama_lengkap}) diubah ke {k.get_status_antrean_display()}.')
    return redirect('pasien:rajal_dashboard')


@login_required
@require_POST
def rajal_dpjp_simpan(request, pk):
    """F0.11 butir 3: jalur produksi menetapkan/mengganti DPJP episode rajal.

    Satu-satunya cara mengubah DPJP episode POLI-JANTUNG yang sedang berjalan
    tanpa Django admin. Penugasan lama dinonaktifkan, tidak dihapus; string
    ``visit.dpjp`` diturunkan dari akun yang dipilih (ADR-12).
    """
    from . import poli_registry
    from .services.igd_assessment_workflow import require_rajal_poli_episode
    from .services.poli_dpjp import assign_dpjp, clear_dpjp, eligible_dpjp_accounts

    k = get_object_or_404(KunjunganPasien, pk=pk)
    poli = poli_registry.by_unit_code(k.unit_kerja.code if k.unit_kerja_id else None)
    if poli is None:
        raise PermissionDenied('Episode bukan pada poli rawat jalan yang terdaftar.')
    if not poli.enabled():
        raise Http404
    require_rajal_poli_episode(k, poli.service_line)
    raw = (request.POST.get('dpjp_user') or '').strip()
    try:
        if raw:
            doctor = eligible_dpjp_accounts().filter(pk=raw).first()
            if doctor is None:
                raise PermissionDenied('Akun DPJP yang dipilih bukan akun dokter aktif.')
            assign_dpjp(k, doctor, request.user, channel=SOURCE_RAJAL_DASHBOARD)
            messages.success(request, f'DPJP {k.pasien.nama_lengkap} ditetapkan: {k.dpjp}.')
        else:
            clear_dpjp(k, request.user, channel=SOURCE_RAJAL_DASHBOARD)
            messages.info(request, f'DPJP {k.pasien.nama_lengkap} dicabut.')
    except PermissionDenied:
        raise
    except ValidationError as exc:
        messages.error(request, f'DPJP tidak berubah: {exc.messages[0]}')
    return redirect('pasien:rajal_dashboard')

@login_required
@require_POST
@require_patient_module('pendaftaran')
def pendaftaran_ttv_simpan(request, pk):
    """Simpan TTV awal (RME ringkas) dari loket pendaftaran & admisi."""
    k = _kunjungan_berwenang(request, pk)

    def _int(name):
        val = request.POST.get(name, '').strip()
        return int(val) if val else None

    k.ttv_sistole = _int('ttv_sistole')
    k.ttv_diastole = _int('ttv_diastole')
    k.ttv_nadi = _int('ttv_nadi')
    k.ttv_rr = _int('ttv_rr')
    k.ttv_spo2 = _int('ttv_spo2')
    suhu = request.POST.get('ttv_suhu', '').strip().replace(',', '.')
    try:
        k.ttv_suhu = float(suhu) if suhu else None
    except ValueError:
        k.ttv_suhu = None
    catatan = request.POST.get('catatan_admisi', '').strip()
    if catatan:
        k.catatan_admisi = catatan
    k.save()
    messages.success(request, f'TTV {k.pasien.nama_lengkap} berhasil disimpan.')
    return redirect('pasien:pendaftaran_dashboard')


@login_required
@require_POST
@require_patient_module('pendaftaran')
def pendaftaran_antrean_status(request, pk):
    """Panggil / layani / selesaikan antrean loket pendaftaran."""
    k = _kunjungan_berwenang(request, pk)
    st = request.POST.get('status_antrean', '')
    allowed = ['DIPANGGIL', 'SEDANG_DILAYANI', 'SELESAI']
    if st in allowed and k.status != 'BATAL':
        k.status_antrean = st
        k.save(update_fields=['status_antrean'])
        messages.info(request, f'Antrean {k.nomor_antrean or k.no_kunjungan} ({k.pasien.nama_lengkap}) → {k.get_status_antrean_display()}.')
    return redirect('pasien:pendaftaran_dashboard')


@login_required
@require_POST
def pendaftaran_logbook_simpan(request):
    """Catat kegiatan & kendala harian staf pendaftaran (akuntabilitas loket)."""
    kegiatan = request.POST.get('kegiatan', '').strip()
    if not kegiatan:
        messages.error(request, 'Uraian kegiatan wajib diisi.')
        return redirect('pasien:pendaftaran_dashboard')
    LogbookHarianAdmission.objects.create(
        petugas=request.user,
        kegiatan=kegiatan,
        kendala=request.POST.get('kendala', '').strip(),
    )
    messages.success(request, 'Logbook harian tersimpan.')
    return redirect('pasien:pendaftaran_dashboard')


@login_required
@require_POST
def pendaftaran_jadwal_simpan(request):
    """Catat shift dinas staf pendaftaran."""
    shift = request.POST.get('shift', '')
    if shift not in dict(JadwalDinusAdmission.SHIFT_CHOICES):
        messages.error(request, 'Shift tidak valid.')
        return redirect('pasien:pendaftaran_dashboard')
    JadwalDinusAdmission.objects.create(
        petugas=request.user,
        tanggal=request.POST.get('tanggal') or timezone.localdate(),
        shift=shift,
        status_kehadiran=request.POST.get('status_kehadiran', 'HADIR'),
        catatan=request.POST.get('catatan', '').strip(),
    )
    messages.success(request, 'Jadwal dinas tersimpan.')
    return redirect('pasien:pendaftaran_dashboard')


def _penunjang_order_choices(jenis_order=None):
    """Item katalog yang boleh diorder, untuk dropdown kedua dasbor.

    Sumbernya ``klinis.services.penunjang_catalogue.orderable_items`` — bukan
    query model langsung — supaya daftar yang ditawarkan ke dokter identik
    dengan daftar yang akan diterima ``order_penunjang_buat`` dan
    ``order_lab_create``. ``jenis_order`` mempersempit ke satu jenis (mis. 'LAB'
    untuk formulir permintaan laboratorium).
    """
    items = orderable_items()
    if jenis_order:
        items = items.filter(jenis_order=jenis_order)
    return [
        {
            'id': item.pk,
            'kode': item.kode,
            'nama': item.nama,
            'jenis_order': item.get_jenis_order_display(),
        }
        for item in items.order_by('jenis_order', 'kode')
    ]

def _tarif_penunjang_aktif(item, penjamin, hari):
    return (
        TarifPenunjang.objects
        .filter(item=item, penjamin=penjamin, valid_from__lte=hari)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=hari))
        .order_by('-valid_from')
        .first()
    )

def _resolve_penunjang_price(item, penjamin):
    """Harga satuan satu item penunjang, atau ``None`` bila tarif belum ada.

    Sumbernya ``TarifPenunjang`` yang berlaku hari ini untuk penjamin pasien.
    Bila penjamin itu belum punya baris, dipakai nominal UMUM — ADR-4/ADR-10
    menetapkan satu nominal per item untuk semua penjamin sampai tabel tarif
    resmi per penjamin tersedia. Pemanggil WAJIB melewati pembuatan
    ``BillingItem`` saat hasilnya ``None`` — lebih baik tagihan menyusul
    daripada menulis nominal karangan atau Rp 0.
    """
    hari = timezone.localdate()
    baris = _tarif_penunjang_aktif(item, penjamin, hari)
    if baris is None and penjamin != 'UMUM':
        baris = _tarif_penunjang_aktif(item, 'UMUM', hari)
    return baris.nominal if baris else None

@login_required
def order_penunjang_buat(request, pk):
    """Direct-entry diagnostic order (Lab / Radiologi) dari katalog penunjang."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        catatan = request.POST.get('catatan_klinis', '').strip()
        prioritas = request.POST.get('prioritas', 'RUTIN')
        is_critical = request.POST.get('is_critical_value') in ('1', 'true', 'True', 'on')
        critical_catatan = request.POST.get('critical_value_catatan', '').strip()

        try:
            item_id = int((request.POST.get('catalogue_item') or '').strip())
        except (TypeError, ValueError):
            item_id = None

        item, snapshot = None, None
        if item_id is None:
            messages.error(request, 'Pilih pemeriksaan dari katalog penunjang. Order tanpa item katalog tidak diterima.')
        else:
            try:
                item = resolve_items(request.user, [item_id])[0]
                snapshot = item_snapshot(item)
            except ValueError as exc:
                messages.error(request, f'Pemeriksaan tidak dapat diorder: {exc}')
                item = None

        if item is not None:
            OrderPenunjang.objects.create(
                kunjungan=k,
                catalogue_item=item,
                catalogue_snapshot=snapshot,
                jenis=item.jenis_order,
                nama_pemeriksaan=item.nama,
                catatan_klinis=catatan,
                prioritas=prioritas,
                dokter_pengirim=request.user.get_full_name() or request.user.username,
                ordered_by=request.user,
                destination_id=item.destination_id,
                is_critical_value=is_critical,
                critical_value_catatan=critical_catatan,
            )
            # Auto-upgrade triage to MERAH when critical value flagged (Revisi 02 IGD)
            if is_critical and k.jenis_kunjungan == 'IGD' and k.triage != 'MERAH':
                old_triage = k.get_triage_display()
                k.triage = 'MERAH'
                k.save(update_fields=['triage'])
                messages.warning(request, f'⚠️ CRITICAL VALUE — Triage otomatis di-eskalasi dari {old_triage} → Merah (P1).')
            harga = _resolve_penunjang_price(item, k.penjamin)
            if harga is None:
                messages.warning(
                    request,
                    f'Order {item.jenis_order} "{item.nama}" berhasil dikirim. '
                    'Tarif belum ditetapkan untuk item ini; tagihan menyusul.'
                )
            else:
                BillingItem.objects.create(
                    kunjungan=k,
                    kategori='LAB' if item.jenis_order == 'LAB' else 'RADIOLOGI',
                    nama_item=f'Pemeriksaan {item.jenis_order}: {item.nama}',
                    kuantitas=1,
                    harga_satuan=harga,
                    dicatat_oleh=request.user,
                )
                messages.success(request, f'Order {item.jenis_order} "{item.nama}" berhasil dikirim & ditambahkan ke billing.')
    back = 'pasien:igd_dashboard' if k.jenis_kunjungan == 'IGD' else 'pasien:rajal_dashboard'
    return redirect(back)


@login_required
def rajal_soap_simpan(request, pk):
    """Direct entry SOAP note -> saves into integrated CPPT."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        s = request.POST.get('subjektif', '').strip()
        o = request.POST.get('objektif', '').strip()
        a = request.POST.get('asesmen', '').strip()
        p = request.POST.get('plan', '').strip()
        if s or o or a or p:
            CPPT.objects.create(
                kunjungan=k,
                profesi='DOKTER',
                nama_ppa=request.user.get_full_name() or request.user.username,
                tanggal=timezone.now(),
                subjektif=s or '-',
                objektif=o or '-',
                asesmen=a or '-',
                plan=p or '-',
                verifikasi_dpjp=True,
            )
            messages.success(request, f'Catatan SOAP untuk {k.pasien.nama_lengkap} berhasil disimpan ke CPPT.')
        else:
            messages.error(request, 'Harap isi minimal salah satu elemen SOAP.')
    return redirect('pasien:rajal_dashboard')


# ── DISPOSISI KLINIS COMPREHENSIVE (IGD & RAJAL) ──────────────────────────────

@login_required
def kunjungan_disposisi(request, pk):
    """Comprehensive disposition handler — Sembuh, PAPS, Ranap (SPRI), SISRUTE, Meninggal, Konsul."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    back = 'pasien:igd_dashboard' if k.jenis_kunjungan == 'IGD' else 'pasien:rajal_dashboard'
    back = request.POST.get('next_url', back)

    if request.method == 'POST':
        aksi = request.POST.get('aksi')
        try:
            if aksi == 'PULANG':
                k.discharge_patient(
                    kondisi=request.POST.get('kondisi_pulang', 'MEMBAIK'),
                    resume=request.POST.get('resume_medis', 'Pelayanan rawat jalan / IGD selesai.'),
                    user=request.user,
                    edukasi=request.POST.get('edukasi_pulang', ''),
                    obat=request.POST.get('obat_pulang', ''),
                    kontrol=request.POST.get('jadwal_kontrol') or None,
                )
                k.status_antrean = 'SELESAI'
                # If SKDP requested
                if request.POST.get('jadwal_kontrol'):
                    # F5.6: satu skema nomor, dipakai juga oleh Langkah 8.
                    from .services.skdp import skdp_nomor
                    k.discharge.skdp_nomor = skdp_nomor(k)
                    k.discharge.skdp_diagnosa = request.POST.get('resume_medis', '')[:200]
                    k.discharge.skdp_terapi = request.POST.get('obat_pulang', '')
                    k.discharge.save()
                k.save()
                messages.success(request, f'Pasien {k.pasien.nama_lengkap} berhasil dipulangkan.')

            elif aksi == 'PAPS':
                k.discharge_patient(
                    kondisi='APS',
                    resume=request.POST.get('resume_medis', 'Pulang Atas Permintaan Sendiri (PAPS).'),
                    user=request.user,
                    edukasi='Telah diedukasi risiko perburukan dan penolakan rawat.',
                )
                k.status_antrean = 'SELESAI'
                k.discharge.paps_alasan = request.POST.get('paps_alasan', '')
                k.discharge.paps_nama_penolak = request.POST.get('paps_nama_penolak', '')
                k.discharge.save()
                k.save()
                messages.warning(request, f'Pasien {k.pasien.nama_lengkap} dipulangkan PAPS (Refusal recorded).')

            elif aksi == 'RANAP':
                bed_id = request.POST.get('bed_id')
                if not bed_id:
                    raise ValueError('Pilih Bed rawat inap terlebih dahulu.')
                bed_obj = get_object_or_404(Bed, pk=bed_id)
                k.admit_to_ranap(
                    bed=bed_obj,
                    dpjp=request.POST.get('dpjp', k.dpjp),
                    catatan=request.POST.get('catatan_admisi', ''),
                )
                k.status_antrean = 'SELESAI'
                k.save()
                messages.success(request, f'Pasien {k.pasien.nama_lengkap} berhasil masuk Rawat Inap di {bed_obj}.')
                return redirect('pasien:cetak_spri', pk=k.pk)

            elif aksi == 'RUJUK_EKSTERNAL':
                k.status = 'RUJUK'
                k.status_antrean = 'SELESAI'
                k.sisrute_rs_tujuan = request.POST.get('sisrute_rs_tujuan', '')
                k.sisrute_alasan = request.POST.get('sisrute_alasan', '')
                if k.bed:
                    k.bed.status = 'STERILISASI'
                    k.bed.save()
                    k.bed = None
                k.save()
                messages.info(request, f'Pasien {k.pasien.nama_lengkap} dirujuk keluar ke {k.sisrute_rs_tujuan} (SISRUTE).')

            elif aksi == 'MENINGGAL':
                from django.utils.dateparse import parse_datetime
                k.status = 'MENINGGAL'
                k.status_antrean = 'SELESAI'
                waktu_str = request.POST.get('waktu_kematian')
                k.waktu_kematian = parse_datetime(waktu_str) if waktu_str else timezone.now()
                k.penyebab_kematian = request.POST.get('penyebab_kematian', '')
                if k.bed:
                    k.bed.status = 'STERILISASI'
                    k.bed.save()
                    k.bed = None
                k.save()
                # Create discharge record for mortuary
                DischargeRecord.objects.update_or_create(
                    kunjungan=k,
                    defaults={
                        'tanggal_discharge': k.waktu_kematian,
                        'kondisi_pulang': 'MENINGGAL',
                        'resume_medis': f"Penyebab kematian: {k.penyebab_kematian}",
                        'status_clearance': 'CLEARANCE',
                        'dibuat_oleh': request.user,
                    }
                )
                messages.error(request, f'Protokol Pasien Meninggal Dunia tercatat untuk {k.pasien.nama_lengkap}. Notifikasi kamar jenazah diteruskan.')

            elif aksi == 'KONSUL_INTERNAL':
                target_poli = request.POST.get('konsul_ke_poli')
                if not target_poli:
                    raise ValueError('Pilih Poliklinik tujuan konsul.')
                k.konsul_ke_poli = target_poli
                k.konsul_catatan = request.POST.get('konsul_catatan', '')
                k.poliklinik = target_poli
                k.status_antrean = 'MENUNGGU'
                k.nomor_antrean = generate_nomor_antrean('RAJAL', target_poli)
                k.status = 'DAFTAR'
                k.save()
                messages.success(request, f'Pasien {k.pasien.nama_lengkap} berhasil dialihkan antrean ke {target_poli} ({k.nomor_antrean}).')

            else:
                messages.error(request, 'Aksi disposisi tidak dikenali.')
        except Exception as e:
            messages.error(request, f'Gagal disposisi: {e}')
    return redirect(back)


# ── PRINTABLE VIEWS ───────────────────────────────────────────────────────────

@login_required
def cetak_gelang(request, pk):
    """Printable patient identity wristband (thermal standard 25x280mm)."""
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=pk)
    return render(request, 'pasien/cetak_gelang.html', {'k': k, 'p': k.pasien})


@login_required
def cetak_sep(request, pk):
    """Printable BPJS Surat Eligibilitas Peserta (SEP).

    Nomor SEP hanya boleh berasal dari respons VClaim yang tersimpan di
    ``KunjunganPasien.no_sep``. Sistem tidak pernah merekayasa nomor SEP.
    """
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=pk)
    if not k.no_sep:
        return HttpResponse(
            'SEP belum diterbitkan untuk kunjungan ini. Terbitkan SEP melalui bridging '
            'VClaim terlebih dahulu — nomor SEP tidak boleh direkayasa.',
            status=409,
            content_type='text/plain; charset=utf-8',
        )
    return render(request, 'pasien/cetak_sep.html', {
        'k': k,
        'p': k.pasien,
        'no_sep': k.no_sep,
        'sep_simulasi': k.sep_mode != 'LIVE',
    })


@login_required
def cetak_spri(request, pk):
    """Printable Surat Perintah Rawat Inap (SPRI)."""
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien', 'bed__ruangan'), pk=pk)
    from .services import bedah_dokumen
    bedah_dokumen.pastikan_boleh_baca(request.user, k)
    today_str = timezone.localdate().strftime('%Y%m%d')
    no_spri = f"SPRI-{today_str}-{k.pk:04d}"
    from .services.poli_bedah_alur import instruksi_pra_operasi
    workflow = IgdAssessmentWorkflow.objects.filter(kunjungan=k, service_line='RAJAL_BEDAH').first()
    return render(request, 'pasien/cetak_spri.html', {
        'k': k, 'p': k.pasien, 'no_spri': no_spri,
        'instruksi_pra_operasi': instruksi_pra_operasi(workflow),
        'rs': bedah_dokumen.profil_rs_bedah(k)})


@login_required
def cetak_skdp(request, pk):
    """Printable Surat Keterangan Dalam Perawatan (SKDP / Surat Kontrol)."""
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=pk)
    from .services import bedah_dokumen
    bedah_dokumen.pastikan_boleh_baca(request.user, k)
    discharge = getattr(k, 'discharge', None)
    return render(request, 'pasien/cetak_skdp.html', {
        'k': k, 'p': k.pasien, 'discharge': discharge, 'rs': bedah_dokumen.profil_rs_bedah(k)})


# ── PEMESANAN KAMAR (BOOKING BED) & GENERAL CONSENT RANAP ─────────────────────

@login_required
def booking_kamar_buat(request, kunjungan_id):
    """Pesan / booking tempat tidur rawat inap dari IGD atau Poliklinik."""
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=kunjungan_id)
    back = request.META.get('HTTP_REFERER') or (
        'pasien:igd_dashboard' if k.jenis_kunjungan == 'IGD' else 'pasien:rajal_dashboard'
    )
    if request.method == 'POST':
        bed_id = request.POST.get('bed_id')
        durasi_jam = int(request.POST.get('durasi_jam', 2))
        catatan = request.POST.get('catatan', '').strip()

        if not bed_id:
            messages.error(request, 'Pilih bed / tempat tidur yang tersedia terlebih dahulu.')
            return redirect(back)

        bed = get_object_or_404(Bed, pk=bed_id)
        if bed.status != 'TERSEDIA':
            messages.error(request, f'Tempat tidur {bed.ruangan.nama} - {bed.kode_bed} tidak tersedia (status: {bed.get_status_display()}).')
            return redirect(back)

        now = timezone.now()
        nomor_booking = f"BK-{now.strftime('%Y%m%d')}-{k.pk:04d}-{bed.pk}"
        batas_waktu = now + timedelta(hours=durasi_jam)

        BookingKamar.objects.create(
            nomor_booking=nomor_booking,
            pasien=k.pasien,
            kunjungan=k,
            bed=bed,
            batas_waktu=batas_waktu,
            catatan=catatan,
            petugas=request.user
        )
        messages.success(
            request,
            f'Tempat tidur {bed.ruangan.nama} ({bed.kode_bed}) berhasil dipesan/dibooking '
            f'untuk {k.pasien.nama_lengkap}. No. Booking: {nomor_booking}. Berlaku hingga {batas_waktu.strftime("%H:%M WIB")}.'
        )
    return redirect(back)


@login_required
def booking_kamar_batal(request, booking_id):
    """Batalkan pemesanan tempat tidur dan lepaskan bed ke status TERSEDIA."""
    booking = get_object_or_404(BookingKamar.objects.select_related('bed', 'kunjungan'), pk=booking_id)
    alasan = request.POST.get('alasan_batal', request.GET.get('alasan', 'Dibatalkan oleh petugas/keluarga pasien'))
    booking.batalkan(alasan=alasan)
    messages.info(request, f'Pemesanan kamar {booking.nomor_booking} telah dibatalkan. Bed {booking.bed} kini TERSEDIA.')
    back = request.META.get('HTTP_REFERER') or 'pasien:bed_management'
    return redirect(back)


@login_required
def booking_kamar_checkin(request, booking_id):
    """Check-in pasien ke kamar ranap dari reservasi booking."""
    booking = get_object_or_404(BookingKamar.objects.select_related('bed', 'kunjungan', 'pasien'), pk=booking_id)
    booking.checkin()
    messages.success(request, f'Pasien {booking.pasien.nama_lengkap} resmi masuk (check-in) ke {booking.bed.ruangan.nama} - {booking.bed.kode_bed}.')
    if booking.kunjungan:
        return redirect('pasien:kunjungan_detail', pk=booking.kunjungan.pk)
    return redirect('pasien:bed_management')


@login_required
def api_bed_tersedia(request):
    """JSON API untuk memuat daftar tempat tidur TERSEDIA (bisa difilter kelas)."""
    kelas = request.GET.get('kelas')
    qs = Bed.objects.filter(status='TERSEDIA').select_related('ruangan')
    if kelas:
        qs = qs.filter(ruangan__kelas=kelas)
    qs = qs.order_by('ruangan__kelas', 'ruangan__nama', 'kode_bed')
    data = [
        {
            'id': b.id,
            'kode_bed': b.kode_bed,
            'ruangan_nama': b.ruangan.nama,
            'kelas': b.ruangan.kelas,
            'kelas_display': b.ruangan.get_kelas_display(),
            'label': f"{b.ruangan.nama} — Bed {b.kode_bed} ({b.ruangan.get_kelas_display()})"
        }
        for b in qs
    ]
    return JsonResponse({'status': 'ok', 'beds': data})


@login_required
def general_consent_simpan(request, kunjungan_id):
    """Simpan / perbarui Formulir Persetujuan Rawat Inap (General Consent Ranap STARKES HPK)."""
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=kunjungan_id)
    back = request.META.get('HTTP_REFERER') or (
        'pasien:igd_dashboard' if k.jenis_kunjungan == 'IGD' else 'pasien:rajal_dashboard'
    )
    if request.method == 'POST':
        nama_pj = request.POST.get('nama_pj', '').strip()
        nik_pj = request.POST.get('nik_pj', '').strip()
        hubungan = request.POST.get('hubungan', 'DIRI_SENDIRI')
        telepon_pj = request.POST.get('telepon_pj', '').strip()
        alamat_pj = request.POST.get('alamat_pj', '').strip()

        setuju_perawatan = request.POST.get('setuju_perawatan_umum') in ('1', 'true', 'True', 'on')
        setuju_informasi = request.POST.get('setuju_pelepasan_informasi') in ('1', 'true', 'True', 'on')
        setuju_tatatertib = request.POST.get('setuju_tata_tertib') in ('1', 'true', 'True', 'on')
        nama_anggota = request.POST.get('nama_anggota_akses_info', '').strip()

        jaminan = request.POST.get('jaminan_biaya', 'BPJS')
        selisih = request.POST.get('pernyataan_selisih_biaya') in ('1', 'true', 'True', 'on')

        if not nama_pj or not nik_pj:
            messages.error(request, 'Nama dan NIK Penanggung Jawab wajib diisi.')
            return redirect(back)

        GeneralConsentRawatInap.objects.update_or_create(
            kunjungan=k,
            defaults={
                'nama_pj': nama_pj,
                'nik_pj': nik_pj,
                'hubungan': hubungan,
                'telepon_pj': telepon_pj,
                'alamat_pj': alamat_pj,
                'setuju_perawatan_umum': setuju_perawatan,
                'setuju_pelepasan_informasi': setuju_informasi,
                'setuju_tata_tertib': setuju_tatatertib,
                'nama_anggota_akses_info': nama_anggota,
                'jaminan_biaya': jaminan,
                'pernyataan_selisih_biaya': selisih,
                'petugas_saksi': request.user
            }
        )
        k.general_consent = True
        k.save(update_fields=['general_consent'])
        messages.success(request, f'General Consent Rawat Inap untuk {k.pasien.nama_lengkap} berhasil disimpan dan ditandatangani.')
    return redirect(back)


@login_required
def cetak_general_consent(request, pk):
    """Cetak Dokumen Akreditasi Standar STARKES HPK: Formulir General Consent Rawat Inap (A4)."""
    k = get_object_or_404(
        KunjunganPasien.objects.select_related('pasien', 'bed__ruangan'),
        pk=pk
    )
    consent = getattr(k, 'general_consent_doc', None)
    return render(request, 'pasien/cetak_general_consent.html', {
        'k': k,
        'p': k.pasien,
        'consent': consent,
        'petugas': request.user,
        'now': timezone.now()
    })


# ── DASBOR LABORATORIUM & LIS ────────────────────────────────────────────────

@login_required
@require_patient_module('laboratorium')
def laboratorium_dashboard(request):
    from .ancillary_views import worklist
    return worklist(request,kind='LAB')


@login_required
@require_patient_module('laboratorium')
def order_penunjang_update(request, pk):
    from .ancillary_views import update_result
    return update_result(request,pk,kind='LAB')





# ── FAST-TRACK IGD & REGISTRATION UTILITIES ───────────────────────────────────

@login_required
@require_patient_module('pendaftaran')
def fast_track_igd(request):
    """Rapid emergency admission — minimal input for critical patients."""
    if request.method != 'POST':
        return redirect('pasien:pendaftaran_dashboard')

    nama = request.POST.get('nama_pasien', '').strip() or 'Mr./Mrs. X'
    jk = request.POST.get('jenis_kelamin', 'L')
    usia_raw = request.POST.get('estimasi_usia')
    usia = parse_int(usia_raw, 30)
    if usia_raw and usia is None:
        messages.error(request, 'Estimasi usia harus berupa angka.')
        return redirect('pasien:pendaftaran_dashboard')
    if usia is None or not 0 <= usia <= 150:
        messages.error(request, 'Estimasi usia harus di antara 0 dan 150 tahun.')
        return redirect('pasien:pendaftaran_dashboard')
    triage_val = request.POST.get('triage', 'MERAH')
    keluhan = request.POST.get('keluhan', '').strip() or 'Observasi IGD'

    import uuid
    from datetime import date
    now = timezone.now()
    rm_suffix = now.strftime('%y%m%d') + str(uuid.uuid4().int)[:4]
    no_rm = f'RM-IGD-{rm_suffix}'
    no_kunj = f'IGD-{now.strftime("%Y%m%d%H%M%S")}-{str(uuid.uuid4().int)[:3]}'

    try:
        tgl_lahir = date(now.year - usia, now.month, now.day)
    except ValueError:
        tgl_lahir = date(now.year - usia, now.month, 28)

    pasien = Pasien.objects.create(
        no_rm=no_rm,
        nama_lengkap=nama,
        jenis_kelamin=jk,
        tanggal_lahir=tgl_lahir,
    )

    KunjunganPasien.objects.create(
        pasien=pasien,
        no_kunjungan=no_kunj,
        jenis_kunjungan='IGD',
        status='TRIAGE',
        triage=triage_val,
        tanggal_masuk=now,
        catatan_admisi=keluhan,
    )
    messages.success(request, f'✅ Pasien {nama} terdaftar fast-track IGD. RM: {no_rm}')
    return redirect('pasien:igd_dashboard')


@login_required
def api_cek_bpjs(request):
    """Mock BPJS V-Claim eligibility check (simulated response)."""
    no_kartu = request.GET.get('no_kartu', '').strip()
    nik = request.GET.get('nik', '').strip()

    if not no_kartu and not nik:
        return JsonResponse({'status': False, 'message': 'Masukkan No Kartu BPJS atau NIK.'}, status=400)

    # Check if patient exists locally
    p = None
    if nik:
        p = Pasien.objects.filter(nik=nik).first()
    if no_kartu and not p:
        p = Pasien.objects.filter(no_bpjs=no_kartu).first()

    # Simulated response matching V-Claim format
    return JsonResponse({
        'status': True,
        'message': 'Data peserta ditemukan (SIMULASI)',
        'peserta': {
            'no_kartu': no_kartu or (p.no_bpjs if p else '0001234567890'),
            'nik': nik or (p.nik if p else ''),
            'nama': p.nama_lengkap if p else 'Data Simulasi',
            'status_peserta': 'AKTIF',
            'hak_kelas': '3',
            'jenis_peserta': 'PBI',
            'faskes_perujuk': 'Puskesmas Kecamatan',
            'faskes_rujukan': 'RS MonsisKami',
            'catatan': 'Ini adalah data simulasi. Integrasi V-Claim BPJS belum terhubung.',
        }
    })


@login_required
def api_bridging_peserta(request):
    """Auto-fill identitas pasien by NIK: data lokal dulu, fallback simulasi V-Claim BPJS."""
    nik = request.GET.get('nik', '').strip()
    if not nik:
        return JsonResponse({'status': 'error', 'message': 'Parameter nik wajib.'}, status=400)

    p = Pasien.objects.filter(nik=nik).first()
    if p:
        return JsonResponse({
            'status': 'success',
            'source': 'LOKAL',
            'peserta': {
                'nama': p.nama_lengkap,
                'tglLahir': p.tanggal_lahir.isoformat() if p.tanggal_lahir else '',
                'sex': p.jenis_kelamin,
                'noKartu': p.no_bpjs or '',
                'hakKelas': '',
                'statusPeserta': '',
            },
        })

    try:
        peserta = BPJSVClaimService.cek_peserta_by_nik(nik)
    except ValueError as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    return JsonResponse({'status': 'success', 'source': 'BPJS_VCLAIM', 'peserta': peserta})


@login_required
@require_patient_module('pendaftaran')
def kunjungan_batal(request, pk):
    """Cancel a visit — free booked beds and queue numbers."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        alasan = request.POST.get('alasan_batal', 'Tanpa keterangan').strip()
        k.status = 'BATAL'
        k.catatan_admisi = f'[BATAL] {alasan}'
        k.nomor_antrean = ''
        k.save()

        # Free any booked beds
        BookingKamar.objects.filter(pasien=k.pasien, status='BOOKED').update(status='BATAL')

        messages.warning(request, f'Kunjungan {k.no_kunjungan} ({k.pasien.nama_lengkap}) telah DIBATALKAN.')
    return redirect('pasien:pendaftaran_dashboard')


@login_required
def cetak_tracer(request, pk):
    """Print medical record tracer slip for archive tracking."""
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=pk)
    return render(request, 'pasien/cetak_tracer.html', {
        'kunjungan': k,
        'pasien': k.pasien,
        'printed_at': timezone.now(),
    })


# ── REVISI 02 IGD: ASESMEN AWAL, CPPT QUICK-ADD & E-RESUME MEDIS ──

@login_required
def igd_asesmen_awal_save(request, pk):
    """Save comprehensive initial clinical assessment (Biopsikososiospiritual, Physical, 3S, Standar 3.09)."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if not can_read_kunjungan(k, getattr(request.user, 'profile', None)):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
    if request.method == 'POST':
        # Keadaan Umum & Kesadaran (Standar 3.09)
        if request.POST.get('keadaan_umum'):
            k.keadaan_umum = request.POST.get('keadaan_umum', '').strip()
        if request.POST.get('kesadaran'):
            k.kesadaran = request.POST.get('kesadaran', '').strip()
        if request.POST.get('nyeri_karakteristik'):
            k.nyeri_karakteristik = request.POST.get('nyeri_karakteristik', '').strip()
        if request.POST.get('fungsional_adl'):
            k.fungsional_adl = request.POST.get('fungsional_adl', '').strip()

        # TTV update if provided
        if request.POST.get('ttv_sistole'):
            k.ttv_sistole = int(request.POST['ttv_sistole']) if request.POST['ttv_sistole'].isdigit() else None
        if request.POST.get('ttv_diastole'):
            k.ttv_diastole = int(request.POST['ttv_diastole']) if request.POST['ttv_diastole'].isdigit() else None
        if request.POST.get('ttv_nadi'):
            k.ttv_nadi = int(request.POST['ttv_nadi']) if request.POST['ttv_nadi'].isdigit() else None
        if request.POST.get('ttv_rr'):
            k.ttv_rr = int(request.POST['ttv_rr']) if request.POST['ttv_rr'].isdigit() else None
        if request.POST.get('ttv_suhu'):
            try:
                suhu_raw = request.POST['ttv_suhu'].strip().replace(',', '.')
                k.ttv_suhu = float(suhu_raw)
            except (ValueError, TypeError):
                pass
        if request.POST.get('ttv_spo2'):
            k.ttv_spo2 = int(request.POST['ttv_spo2']) if request.POST['ttv_spo2'].isdigit() else None
        if request.POST.get('ttv_gcs'):
            k.ttv_gcs = request.POST.get('ttv_gcs', '').strip()
        if request.POST.get('ttv_skala_nyeri'):
            val = request.POST['ttv_skala_nyeri'].strip()
            k.ttv_skala_nyeri = int(val) if val.isdigit() else None

        # Anamnesis
        if request.POST.get('anamnesis_rps'):
            k.anamnesis_rps = request.POST.get('anamnesis_rps', '').strip()
        if request.POST.get('anamnesis_rpd'):
            k.anamnesis_rpd = request.POST.get('anamnesis_rpd', '').strip()
        if request.POST.get('anamnesis_rpk'):
            k.anamnesis_rpk = request.POST.get('anamnesis_rpk', '').strip()
        if request.POST.get('anamnesis_obat'):
            k.anamnesis_obat = request.POST.get('anamnesis_obat', '').strip()

        # Fisik ABCDE
        if request.POST.get('fisik_airway'):
            k.fisik_airway = request.POST.get('fisik_airway', '').strip()
        if request.POST.get('fisik_breathing'):
            k.fisik_breathing = request.POST.get('fisik_breathing', '').strip()
        if request.POST.get('fisik_circulation'):
            k.fisik_circulation = request.POST.get('fisik_circulation', '').strip()
        if request.POST.get('fisik_disability'):
            k.fisik_disability = request.POST.get('fisik_disability', '').strip()
        if request.POST.get('fisik_exposure'):
            k.fisik_exposure = request.POST.get('fisik_exposure', '').strip()

        # Fisik Head-To-Toe (Standar 3.09)
        htt = k.fisik_head_to_toe or {}
        for part in ['kepala_leher', 'toraks_dada', 'abdomen', 'ekstremitas', 'genitalia_anus', 'integumen_kulit']:
            val = request.POST.get(f'fisik_{part}', '').strip()
            if val:
                htt[part] = val
        k.fisik_head_to_toe = htt

        # Sync fisik ABCDE dari Head-To-Toe jika form memakai modal Head-To-Toe
        if not k.fisik_airway and htt.get('kepala_leher'):
            k.fisik_airway = htt['kepala_leher']
        if not k.fisik_breathing and htt.get('toraks_dada'):
            k.fisik_breathing = htt['toraks_dada']
        if not k.fisik_circulation and htt.get('abdomen'):
            k.fisik_circulation = htt['abdomen']
        if not k.fisik_disability and htt.get('ekstremitas'):
            k.fisik_disability = htt['ekstremitas']
        if not k.fisik_exposure and htt.get('integumen_kulit'):
            k.fisik_exposure = htt['integumen_kulit']
        # Bio-Psiko-Sosial-Spiritual
        if request.POST.get('status_psikososial'):
            k.status_psikososial = request.POST.get('status_psikososial', '').strip()
        if request.POST.get('status_spiritual'):
            k.status_spiritual = request.POST.get('status_spiritual', '').strip()

        # Skrining Risiko
        skor_jatuh = request.POST.get('skrining_jatuh_skor')
        if skor_jatuh and skor_jatuh.isdigit():
            k.skrining_jatuh_skor = int(skor_jatuh)
        if request.POST.get('skrining_jatuh_grade'):
            k.skrining_jatuh_grade = request.POST.get('skrining_jatuh_grade', '').strip()

        # Skrining Gizi (MST) — hitung ulang dari 2 pertanyaan; fallback input manual legacy
        mst_q1 = request.POST.get('mst_q1', '').strip()
        mst_q2 = request.POST.get('mst_q2', '').strip()
        if mst_q1.isdigit() and mst_q2.isdigit():
            k.skrining_gizi_mst = min(int(mst_q1) + int(mst_q2), 5)
        else:
            skor_gizi = request.POST.get('skrining_gizi_mst', '').strip()
            if skor_gizi.isdigit():
                k.skrining_gizi_mst = min(int(skor_gizi), 5)

        # Diagnosis Medis & Keperawatan 3S
        if request.POST.get('diagnosa_masuk'):
            k.diagnosa_masuk = request.POST.get('diagnosa_masuk', '').strip()
        if request.POST.get('icd9_tindakan'):
            k.icd9_tindakan = request.POST.get('icd9_tindakan', '').strip()
        if request.POST.get('diagnosa_keperawatan_sdki'):
            k.diagnosa_keperawatan_sdki = request.POST.get('diagnosa_keperawatan_sdki', '').strip()
        if request.POST.get('luaran_keperawatan_slki'):
            k.luaran_keperawatan_slki = request.POST.get('luaran_keperawatan_slki', '').strip()
        if request.POST.get('intervensi_keperawatan_siki'):
            k.intervensi_keperawatan_siki = request.POST.get('intervensi_keperawatan_siki', '').strip()

        # Alergi pada pasien
        if request.POST.get('alergi_obat'):
            k.pasien.alergi_obat = request.POST.get('alergi_obat', '').strip()
            k.pasien.save(update_fields=['alergi_obat'])

        # Skrining Jatuh Morse Detail
        detail_jatuh = {}
        for key in ('jatuh_riwayat', 'jatuh_diagnosis', 'jatuh_alat',
                    'jatuh_infus', 'jatuh_jalan', 'jatuh_mental'):
            val = request.POST.get(key, '').strip()
            if val.isdigit():
                detail_jatuh[key] = int(val)
        if detail_jatuh:
            k.skrining_jatuh_detail = detail_jatuh

        # Catatan Waktu
        if 'asesmen_catatan_waktu' in request.POST:
            k.asesmen_catatan_waktu = request.POST['asesmen_catatan_waktu'].strip()

        k.save()

        # ── Baris tindakan: tarif editable + EP per item ──
        if has_tindakan_payload(request):
            try:
                simpan_tindakan(k, parse_tindakan(request), user=request.user)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect(request.path)
            k.icd9_tindakan = '; '.join(t.nama for t in k.tindakan_asesmen.all())
            k.save(update_fields=['icd9_tindakan'])
        elif not k.tindakan_asesmen.exists():
            # Kompatibilitas form lama: hanya teks bebas yang dikirim.
            kode_list = [c.strip().split(' - ')[0]
                         for c in request.POST.getlist('icd9_kode') if c.strip()]
            if not kode_list and request.POST.get('icd9_tindakan'):
                raw_tindakan = request.POST.get('icd9_tindakan', '').strip()
                if raw_tindakan:
                    parts = re.split(r'[,;\n]+', raw_tindakan)
                    for p in parts:
                        clean_p = p.strip()
                        if clean_p:
                            kode_list.append(clean_p.split(' - ')[0].split(' ')[0].strip())
            with transaction.atomic():
                sync_billing(k, kode_list, user=request.user)

        # ── Korelasi EP ──
        for rule in AturanEpAsesmen.objects.filter(layanan=''):
            status = request.POST.get(f'ep_status_{rule.pk}')
            if status not in ('TERPENUHI', 'BELUM', 'NA'):
                continue
            std_item = StandardItem.objects.filter(sub_standard=rule.sub_standard).first()
            if not std_item:
                continue
            KorelasiEpAsesmen.objects.update_or_create(
                kunjungan=k, standard_item=std_item,
                defaults={
                    'status': status,
                    'catatan': request.POST.get(f'ep_catatan_{rule.pk}', '').strip(),
                    'diverifikasi_oleh': request.user,
                    'diverifikasi_pada': timezone.now(),
                }
            )

        for std_id in request.POST.getlist('custom_ep_id'):
            if not std_id:
                continue
            status = request.POST.get(f'custom_ep_status_{std_id}', 'TERPENUHI')
            if status not in ('TERPENUHI', 'BELUM', 'NA'):
                continue
            std_item = StandardItem.objects.filter(pk=std_id).first()
            if not std_item:
                continue
            KorelasiEpAsesmen.objects.update_or_create(
                kunjungan=k, standard_item=std_item,
                defaults={
                    'status': status,
                    'catatan': request.POST.get(f'custom_ep_catatan_{std_id}', '').strip(),
                    'diverifikasi_oleh': request.user,
                    'diverifikasi_pada': timezone.now(),
                }
            )

        action_mode = request.POST.get('action_mode', 'save')
        if action_mode == 'selesai':
            if k.is_asesmen_awal_lengkap:
                messages.success(request, f'Asesmen awal pasien {k.pasien.nama_lengkap} selesai dan lengkap!')
            else:
                messages.warning(request, f'Asesmen awal pasien {k.pasien.nama_lengkap} berhasil disimpan. Lengkapi parameter wajib (anamnesis, fisik, diagnosis) untuk mencapai status Lengkap.')
        elif action_mode == 'draft':
            messages.info(request, f'Draft asesmen awal pasien {k.pasien.nama_lengkap} berhasil disimpan sementara.')
        else:
            messages.success(request, f'Asesmen awal pasien {k.pasien.nama_lengkap} berhasil diperbarui.')
        next_url = request.POST.get('next_url')
        if next_url:
            return redirect(next_url)
    return redirect('pasien:igd_dashboard')


COPY_PREV_FIELDS = [
    'keadaan_umum', 'kesadaran', 'nyeri_karakteristik', 'fungsional_adl',
    'skrining_gizi_mst', 'skrining_jatuh_skor', 'skrining_jatuh_grade',
    'anamnesis_rps', 'anamnesis_rpd', 'anamnesis_rpk', 'anamnesis_obat',
    'status_psikososial',
]


@login_required
def igd_asesmen_copy_prev(request, pk):
    """Salin field asesmen non-klinis dari kunjungan terakhir pasien yang sama."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if not can_read_kunjungan(k, getattr(request.user, 'profile', None)):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
    target_url = request.GET.get('next') or reverse('pasien:igd_dashboard')
    prev = (KunjunganPasien.objects
            .filter(pasien=k.pasien, tanggal_masuk__lt=k.tanggal_masuk)
            .exclude(pk=k.pk).order_by('-tanggal_masuk').first())
    if prev is None:
        messages.info(request, 'Belum ada asesmen sebelumnya untuk pasien ini.')
        return redirect(target_url)
    for f in COPY_PREV_FIELDS:
        setattr(k, f, getattr(prev, f))
    k.save()
    messages.success(request, f'Asesmen disalin dari kunjungan {prev.no_kunjungan}.')
    return redirect(target_url)


@login_required
def igd_cppt_quick_add(request, pk):
    """Quick CPPT SOAP logging directly from IGD dashboard modal."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        profesi = request.POST.get('profesi', 'DOKTER')
        nama_ppa = request.user.get_full_name() or request.user.username
        subjektif = request.POST.get('subjektif', '').strip()
        objektif = request.POST.get('objektif', '').strip()
        asesmen = request.POST.get('asesmen', '').strip()
        plan = request.POST.get('plan', '').strip()
        if subjektif or objektif or asesmen or plan:
            CPPT.objects.create(
                kunjungan=k,
                profesi=profesi,
                nama_ppa=nama_ppa,
                tanggal=timezone.now(),
                subjektif=subjektif,
                objektif=objektif,
                asesmen=asesmen,
                plan=plan,
                verifikasi_dpjp=(profesi == 'DOKTER'),
            )
            messages.success(request, f'Catatan CPPT ({profesi}) berhasil dicatat.')
        else:
            messages.error(request, 'Isian CPPT tidak boleh kosong.')
    return redirect('pasien:igd_dashboard')


@login_required
def igd_eksekusi_tindakan(request, pk):
    """One-click execution of standard nursing/medical interventions in IGD."""
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        tindakan = request.POST.get('tindakan_nama', '').strip()
        profesi = request.POST.get('profesi', 'PERAWAT')
        nama_ppa = request.user.get_full_name() or request.user.username
        waktu_str = timezone.now().strftime('%H:%M WIB')
        if tindakan:
            CPPT.objects.create(
                kunjungan=k,
                profesi=profesi,
                nama_ppa=nama_ppa,
                tanggal=timezone.now(),
                subjektif='Realisasi instruksi klinis / rencana asuhan',
                objektif=f'TTV: TD {k.ttv_sistole or "-"}/{k.ttv_diastole or "-"} mmHg, Nadi {k.ttv_nadi or "-"} x/m, SpO2 {k.ttv_spo2 or "-"}%',
                asesmen='Tindakan asuhan IGD dieksekusi',
                plan=f'[{waktu_str}] [EKSEKUSI REAL-TIME] {tindakan} telah dilaksanakan oleh {nama_ppa}.',
                verifikasi_dpjp=(profesi == 'DOKTER'),
            )
            messages.success(request, f'Tindakan "{tindakan}" berhasil dieksekusi dan dicatat ke CPPT.')
        else:
            messages.error(request, 'Nama tindakan tidak boleh kosong.')
    return redirect('pasien:igd_dashboard')


@login_required
def cetak_resume_igd(request, pk):
    """Print-ready Emergency Department Clinical Resume (Resume Medis IGD)."""
    k = get_object_or_404(
        KunjunganPasien.objects.select_related('pasien', 'bed', 'created_by')
        .prefetch_related('order_penunjang', 'cppt', 'resep_list__details'),
        pk=pk
    )
    news_score, news_cat = k.hitung_news_score()
    return render(request, 'pasien/cetak_resume_igd.html', {
        'kunjungan': k,
        'pasien': k.pasien,
        'news_score': news_score,
        'news_category': news_cat,
        'printed_at': timezone.now(),
    })


@login_required
def cetak_formulir_pendaftaran(request, pk):
    """
    Official Patient Admission & Registration Form (Formulir Pendaftaran Pasien Masuk ARIMA).
    Prefilled with patient identity, visit, emergency contact, guarantor, and clinic/DPJP data.
    """
    k = get_object_or_404(
        KunjunganPasien.objects.select_related('pasien', 'created_by'),
        pk=pk
    )
    consent = getattr(k, 'general_consent_doc', None)
    is_pasien_baru = bool(k.pasien.created_at and k.tanggal_masuk and k.pasien.created_at.date() == k.tanggal_masuk.date())
    nik_str = (k.pasien.nik or '').strip()
    nik_boxes = [nik_str[i] if i < len(nik_str) else '' for i in range(16)]

    return render(request, 'pasien/cetak_formulir_pendaftaran.html', {
        'kunjungan': k,
        'pasien': k.pasien,
        'consent': consent,
        'is_pasien_baru': is_pasien_baru,
        'nik_boxes': nik_boxes,
        'printed_at': timezone.now(),
    })


@login_required
def igd_asesmen_medis_save(request, pk):
    """
    Comprehensive Medical Initial Assessment in IGD (ARIMA 2026 Revision).
    Saves all 10 standard clinical sections: Response Time, Triage ATS/ESI,
    Primary Survey, Psychosocial, Anamnesis, Secondary Survey, Diagnostic Workup,
    Diagnosis, Therapy/Procedures, and SBAR Disposition/Handover.
    """
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if request.method == 'POST':
        from .triage import validate_triage
        try:
            triase = validate_triage(request.POST)
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc))

        # Section I: Response Time & Cara Datang
        if request.POST.get('cara_datang'):
            k.cara_datang = request.POST.get('cara_datang', '').strip()
        if request.POST.get('waktu_asesmen_dokter'):
            k.waktu_asesmen_dokter = request.POST.get('waktu_asesmen_dokter', '').strip()
        if request.POST.get('waktu_disposisi'):
            k.waktu_disposisi = request.POST.get('waktu_disposisi', '').strip()

        # Section II: Triase Kategori (ATS/ESI)
        for field, value in triase.items():
            setattr(k, field, value)

        # Section III: Primary Survey (GCS, TTV, Skala Nyeri, Risiko Jatuh)
        if request.POST.get('gcs_e') and request.POST['gcs_e'].isdigit():
            k.gcs_e = int(request.POST['gcs_e'])
        if request.POST.get('gcs_v') and request.POST['gcs_v'].isdigit():
            k.gcs_v = int(request.POST['gcs_v'])
        if request.POST.get('gcs_m') and request.POST['gcs_m'].isdigit():
            k.gcs_m = int(request.POST['gcs_m'])
        if k.gcs_e and k.gcs_v and k.gcs_m:
            tot = k.gcs_e + k.gcs_v + k.gcs_m
            k.ttv_gcs = f'E{k.gcs_e}V{k.gcs_v}M{k.gcs_m} ({tot})'

        if request.POST.get('kesadaran'):
            k.kesadaran = request.POST.get('kesadaran', '').strip()
        if request.POST.get('keadaan_umum'):
            k.keadaan_umum = request.POST.get('keadaan_umum', '').strip()

        if request.POST.get('ttv_sistole') and request.POST['ttv_sistole'].isdigit():
            k.ttv_sistole = int(request.POST['ttv_sistole'])
        if request.POST.get('ttv_diastole') and request.POST['ttv_diastole'].isdigit():
            k.ttv_diastole = int(request.POST['ttv_diastole'])
        if request.POST.get('ttv_nadi') and request.POST['ttv_nadi'].isdigit():
            k.ttv_nadi = int(request.POST['ttv_nadi'])
        if request.POST.get('ttv_rr') and request.POST['ttv_rr'].isdigit():
            k.ttv_rr = int(request.POST['ttv_rr'])
        if request.POST.get('ttv_suhu'):
            try:
                suhu_raw = request.POST['ttv_suhu'].strip().replace(',', '.')
                k.ttv_suhu = float(suhu_raw)
            except (ValueError, TypeError):
                pass
        if request.POST.get('ttv_spo2') and request.POST['ttv_spo2'].isdigit():
            k.ttv_spo2 = int(request.POST['ttv_spo2'])

        k.suhu_lokasi = request.POST.get('suhu_lokasi', k.suhu_lokasi or 'Aksila').strip()
        k.nadi_kekuatan = request.POST.get('nadi_kekuatan', k.nadi_kekuatan or 'Kuat').strip()
        k.nadi_irama = request.POST.get('nadi_irama', k.nadi_irama or 'Reguler').strip()
        k.pernapasan_pola = request.POST.get('pernapasan_pola', k.pernapasan_pola or 'Spontan').strip()
        k.spo2_alat = request.POST.get('spo2_alat', k.spo2_alat or 'Udara Bebas').strip()

        # Nyeri
        nyeri_skor = request.POST.get('skala_nyeri') or request.POST.get('ttv_skala_nyeri')
        if nyeri_skor and nyeri_skor.isdigit():
            k.ttv_skala_nyeri = int(nyeri_skor)
        k.skala_nyeri_sifat = (request.POST.get('skala_nyeri_sifat') or k.skala_nyeri_sifat or 'Akut').strip()
        k.nyeri_karakteristik = (request.POST.get('nyeri_karakteristik') or k.nyeri_karakteristik or '').strip()

        # Skrining Risiko Jatuh & Gizi
        k.metode_risiko_jatuh = (request.POST.get('metode_risiko_jatuh') or k.metode_risiko_jatuh or 'Morse Fall Scale').strip()
        k.skrining_jatuh_grade = (request.POST.get('skrining_jatuh_grade') or k.skrining_jatuh_grade or 'RENDAH').strip()
        if request.POST.get('skrining_jatuh_skor') and request.POST['skrining_jatuh_skor'].isdigit():
            k.skrining_jatuh_skor = int(request.POST['skrining_jatuh_skor'])
        if request.POST.get('skrining_gizi_mst') and request.POST['skrining_gizi_mst'].isdigit():
            k.skrining_gizi_mst = int(request.POST['skrining_gizi_mst'])

        # Section IV: Psikososial, Ekonomi, Spiritual & Hambatan
        k.status_emosional = request.POST.get('status_emosional', k.status_emosional or 'Kooperatif').strip()
        k.hambatan_komunikasi = request.POST.get('hambatan_komunikasi', k.hambatan_komunikasi or 'Tidak Ada').strip()
        k.kebutuhan_spiritual = request.POST.get('kebutuhan_spiritual', k.kebutuhan_spiritual or 'Tidak Ada').strip()

        # Section V: Anamnesis
        if request.POST.get('keluhan_utama'):
            k.catatan_admisi = request.POST.get('keluhan_utama', '').strip()
        if request.POST.get('anamnesis_rps'):
            k.anamnesis_rps = request.POST.get('anamnesis_rps', '').strip()
        if request.POST.get('anamnesis_rpd'):
            k.anamnesis_rpd = request.POST.get('anamnesis_rpd', '').strip()
        if request.POST.get('anamnesis_rpk'):
            k.anamnesis_rpk = request.POST.get('anamnesis_rpk', '').strip()
        if request.POST.get('anamnesis_obat'):
            k.anamnesis_obat = request.POST.get('anamnesis_obat', '').strip()

        rpd_checks = request.POST.getlist('rpd_check') or request.POST.getlist('rpd_checklist')
        if rpd_checks:
            k.rpd_checklist = rpd_checks

        # Alergi Pasien
        alergi_obat = request.POST.get('alergi_obat', '').strip()
        alergi_lain = request.POST.get('alergi_lain', '').strip()
        if alergi_obat or alergi_lain:
            if alergi_obat:
                k.pasien.alergi_obat = alergi_obat
            if alergi_lain:
                k.pasien.alergi_lain = alergi_lain
            k.pasien.save(update_fields=['alergi_obat', 'alergi_lain'])

        # Section VI: Secondary Survey (Pemeriksaan Fisik Lengkap)
        sec = k.secondary_survey_detail or {}
        sec['mata'] = {
            'visus_od': request.POST.get('mata_visus_od', ''),
            'visus_os': request.POST.get('mata_visus_os', ''),
            'konjungtiva': request.POST.get('mata_konjungtiva', 'Normal'),
            'sklera': request.POST.get('mata_sklera', 'Normal'),
            'pupil': request.POST.get('mata_pupil', 'Isokor'),
            'pupil_diameter': request.POST.get('mata_pupil_diameter', '3mm / 3mm'),
            'refleks_cahaya': request.POST.get('mata_refleks_cahaya', '(+/+)'),
        }
        sec['tht'] = {
            'telinga_lapang': request.POST.get('tht_telinga_lapang', 'Ya'),
            'telinga_sekret': request.POST.get('tht_telinga_sekret', '(-/-)'),
            'telinga_nyeri_tragus': request.POST.get('tht_telinga_nyeri_tragus', '(-/-)'),
            'membran_timpani': request.POST.get('tht_membran_timpani', 'Intak'),
            'napas_cuping': request.POST.get('tht_napas_cuping', 'Tidak'),
            'hidung_epistaksis': request.POST.get('tht_hidung_epistaksis', '(-/-)'),
            'hidung_sekret': request.POST.get('tht_hidung_sekret', 'Jernih'),
            'mukosa_bibir': request.POST.get('tht_mukosa_bibir', 'Lembap'),
            'tonsil': request.POST.get('tht_tonsil', 'T1/T1 Tenang'),
            'faring': request.POST.get('tht_faring', 'Tenang'),
        }
        sec['kepala_leher'] = {
            'kepala': request.POST.get('kepala_kondisi', 'Normosefali'),
            'jvp': request.POST.get('leher_jvp', 'Normal'),
            'kgb': request.POST.get('leher_kgb', 'Tidak Ada Pembesaran'),
            'kaku_kuduk': request.POST.get('leher_kaku_kuduk', 'Negatif (-)'),
            'trakea': request.POST.get('leher_trakea', 'Ditengah (Normal)'),
        }
        sec['thorax'] = {
            'paru_inspeksi': request.POST.get('paru_inspeksi', 'Simetris'),
            'paru_retraksi': request.POST.get('paru_retraksi', 'Tidak Ada'),
            'paru_auskultasi': request.POST.get('paru_auskultasi', 'Vesikuler (+/+)'),
            'paru_wheezing': request.POST.get('paru_wheezing', '(-/-)'),
            'paru_ronkhi': request.POST.get('paru_ronkhi', '(-/-)'),
            'jantung_bunyi': request.POST.get('jantung_bunyi', 'S1-S2 Tunggal Reguler'),
            'jantung_murmur': request.POST.get('jantung_murmur', '(-/-)'),
            'jantung_gallop': request.POST.get('jantung_gallop', '(-/-)'),
        }
        sec['abdomen'] = {
            'inspeksi': request.POST.get('abdomen_inspeksi', 'Datar'),
            'bising_usus': request.POST.get('abdomen_bising_usus', 'Normal'),
            'palpasi': request.POST.get('abdomen_palpasi', 'Supel'),
            'nyeri_tekan': request.POST.get('abdomen_nyeri_tekan', 'Tidak Ada'),
            'organomegali': request.POST.get('abdomen_organomegali', 'Tidak Ada'),
            'perkusi': request.POST.get('abdomen_perkusi', 'Timpani'),
        }
        sec['ekstremitas'] = {
            'akral': request.POST.get('ekstremitas_akral', 'Hangat'),
            'crt': request.POST.get('ekstremitas_crt', '< 2 Detik'),
            'edema_atas': request.POST.get('ekstremitas_edema_atas', '(-/-)'),
            'edema_bawah': request.POST.get('ekstremitas_edema_bawah', '(-/-)'),
            'motorik_atas': request.POST.get('ekstremitas_motorik_atas', '5/5'),
            'motorik_bawah': request.POST.get('ekstremitas_motorik_bawah', '5/5'),
        }
        sec['genitalia'] = {
            'kondisi': request.POST.get('genitalia_kondisi', 'Tidak Diperiksa (Atas Indikasi)'),
            'kateter': request.POST.get('genitalia_kateter', 'Tidak Terpasang'),
        }
        sec['kulit'] = {
            'turgor': request.POST.get('kulit_turgor', 'Cepat Kembali (Baik/Normal)'),
            'integritas': request.POST.get('kulit_integritas', 'Utuh / Normal'),
        }
        k.secondary_survey_detail = sec

        # Section VII: Penunjang (Radiologi, EKG, Hasil Kritis)
        rads = request.POST.getlist('penunjang_radiologi') or request.POST.getlist('penunjang_radiologi_checklist')
        if rads:
            k.penunjang_radiologi_checklist = rads
        k.penunjang_ekg = (request.POST.get('penunjang_ekg') or k.penunjang_ekg or '').strip()
        k.penunjang_hasil_kritis = (request.POST.get('penunjang_hasil_kritis') or k.penunjang_hasil_kritis or '').strip()

        # Section VIII: Diagnosis Kerja Medis & Standar 3S Keperawatan
        if request.POST.get('diagnosa_masuk'):
            k.diagnosa_masuk = request.POST.get('diagnosa_masuk', '').strip()
        if request.POST.get('diagnosa_keluar'):
            k.diagnosa_keluar = request.POST.get('diagnosa_keluar', '').strip()
        if 'diagnosa_keperawatan_sdki' in request.POST:
            k.diagnosa_keperawatan_sdki = request.POST.get('diagnosa_keperawatan_sdki', '').strip()
        if 'luaran_keperawatan_slki' in request.POST:
            k.luaran_keperawatan_slki = request.POST.get('luaran_keperawatan_slki', '').strip()
        if 'intervensi_keperawatan_siki' in request.POST:
            k.intervensi_keperawatan_siki = request.POST.get('intervensi_keperawatan_siki', '').strip()

        # Section IX: Tatalaksana & Tindakan IGD
        k.tatalaksana_resusitasi = (request.POST.get('tatalaksana_resusitasi') or k.tatalaksana_resusitasi or '').strip()
        k.tatalaksana_terapi = (request.POST.get('tatalaksana_terapi') or k.tatalaksana_terapi or '').strip()
        tindakans = request.POST.getlist('tatalaksana_tindakan') or request.POST.getlist('tatalaksana_tindakan_check')
        if tindakans:
            k.tatalaksana_tindakan_check = tindakans

        # Section X: Disposisi & Handover SBAR
        if request.POST.get('disposisi_kondisi_akhir'):
            k.disposisi_kondisi_akhir = request.POST.get('disposisi_kondisi_akhir', '').strip()
        if request.POST.get('disposisi_tindak_lanjut'):
            k.disposisi_tindak_lanjut = request.POST.get('disposisi_tindak_lanjut', '').strip()
        k.disposisi_ruang_rawat = (request.POST.get('disposisi_ruang_rawat') or k.disposisi_ruang_rawat or '').strip()
        k.disposisi_kontrol_poli = (request.POST.get('disposisi_kontrol_poli') or k.disposisi_kontrol_poli or '').strip()
        k.disposisi_kontrol_tgl = (request.POST.get('disposisi_kontrol_tgl') or k.disposisi_kontrol_tgl or '').strip()
        k.disposisi_rujuk_rs = (request.POST.get('disposisi_rujuk_rs') or k.disposisi_rujuk_rs or '').strip()
        k.disposisi_rujuk_alasan = (request.POST.get('disposisi_rujuk_alasan') or k.disposisi_rujuk_alasan or '').strip()

        k.sbar_situation = (request.POST.get('sbar_situation') or k.sbar_situation or '').strip()
        k.sbar_background = (request.POST.get('sbar_background') or k.sbar_background or '').strip()
        k.sbar_assessment = (request.POST.get('sbar_assessment') or k.sbar_assessment or '').strip()
        k.sbar_recommendation = (request.POST.get('sbar_recommendation') or k.sbar_recommendation or '').strip()

        k.petugas_handover_perawat = (request.POST.get('petugas_handover_perawat') or k.petugas_handover_perawat or '').strip()
        k.petugas_handover_jam = (request.POST.get('petugas_handover_jam') or k.petugas_handover_jam or '').strip()
        k.petugas_handover_dokter = (request.POST.get('petugas_handover_dokter') or k.petugas_handover_dokter or '').strip()
        k.petugas_handover_dokter_jam = (request.POST.get('petugas_handover_dokter_jam') or k.petugas_handover_dokter_jam or '').strip()

        # Skrining Jatuh Morse Detail
        detail_jatuh = {}
        for key in ('jatuh_riwayat', 'jatuh_diagnosis', 'jatuh_alat',
                    'jatuh_infus', 'jatuh_jalan', 'jatuh_mental'):
            val = request.POST.get(key, '').strip()
            if val.isdigit():
                detail_jatuh[key] = int(val)
        if detail_jatuh:
            k.skrining_jatuh_detail = detail_jatuh

        # Catatan Waktu
        if 'asesmen_catatan_waktu' in request.POST:
            k.asesmen_catatan_waktu = request.POST['asesmen_catatan_waktu'].strip()

        k.save()

        # ── Baris tindakan: tarif editable + EP per item ──
        if has_tindakan_payload(request):
            try:
                simpan_tindakan(k, parse_tindakan(request), user=request.user)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect(request.path)
            k.icd9_tindakan = '; '.join(t.nama for t in k.tindakan_asesmen.all())
            k.save(update_fields=['icd9_tindakan'])
        elif not k.tindakan_asesmen.exists():
            # Kompatibilitas form lama: hanya teks bebas yang dikirim.
            kode_list = [c.strip().split(' - ')[0]
                         for c in request.POST.getlist('icd9_kode') if c.strip()]
            if not kode_list and request.POST.get('icd9_tindakan'):
                raw_tindakan = request.POST.get('icd9_tindakan', '').strip()
                if raw_tindakan:
                    parts = re.split(r'[,;\n]+', raw_tindakan)
                    for p in parts:
                        clean_p = p.strip()
                        if clean_p:
                            kode_list.append(clean_p.split(' - ')[0].split(' ')[0].strip())
            with transaction.atomic():
                sync_billing(k, kode_list, user=request.user)

        # ── Korelasi EP ──
        for rule in AturanEpAsesmen.objects.filter(layanan=''):
            status = request.POST.get(f'ep_status_{rule.pk}')
            if status not in ('TERPENUHI', 'BELUM', 'NA'):
                continue
            std_item = StandardItem.objects.filter(sub_standard=rule.sub_standard).first()
            if not std_item:
                continue
            KorelasiEpAsesmen.objects.update_or_create(
                kunjungan=k, standard_item=std_item,
                defaults={
                    'status': status,
                    'catatan': request.POST.get(f'ep_catatan_{rule.pk}', '').strip(),
                    'diverifikasi_oleh': request.user,
                    'diverifikasi_pada': timezone.now(),
                }
            )

        for std_id in request.POST.getlist('custom_ep_id'):
            if not std_id:
                continue
            status = request.POST.get(f'custom_ep_status_{std_id}', 'TERPENUHI')
            if status not in ('TERPENUHI', 'BELUM', 'NA'):
                continue
            std_item = StandardItem.objects.filter(pk=std_id).first()
            if not std_item:
                continue
            KorelasiEpAsesmen.objects.update_or_create(
                kunjungan=k, standard_item=std_item,
                defaults={
                    'status': status,
                    'catatan': request.POST.get(f'custom_ep_catatan_{std_id}', '').strip(),
                    'diverifikasi_oleh': request.user,
                    'diverifikasi_pada': timezone.now(),
                }
            )

        # ── Lampiran berkas ──
        files = request.FILES.getlist('lampiran_files')
        kategori = request.POST.get('lampiran_kategori', 'ASESMEN')
        for f in files:
            LampiranAsesmen.objects.create(
                kunjungan=k,
                file=f,
                nama_asli=f.name[:255],
                ukuran=f.size,
                jenis=kategori,
                diunggah_oleh=request.user if request.user.is_authenticated else None,
            )

        messages.success(request, f'Asesmen medis awal IGD pasien {k.pasien.nama_lengkap} berhasil diperbarui.')

        next_url = request.POST.get('next_url')
        if next_url:
            return redirect(next_url)
    return redirect('pasien:igd_dashboard')


@login_required
@require_patient_module('igd')
def api_tarif_preview(request):
    kunjungan_id = request.GET.get('kunjungan')
    if not kunjungan_id:
        return JsonResponse({'error': 'Parameter kunjungan diperlukan'}, status=400)
    kunjungan = get_object_or_404(KunjunganPasien, pk=kunjungan_id)
    profile = getattr(request.user, 'profile', None)
    if not can_read_kunjungan(kunjungan, profile):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")

    icd9_raw = request.GET.get('icd9', '')
    codes = [c.strip().split(' - ')[0] for c in icd9_raw.replace(';', ',').split(',') if c.strip()]
    if not codes:
        codes = [c.strip().split(' - ')[0] for c in request.GET.getlist('icd9') if c.strip()]

    total = 0
    all_resolved = True
    items = []
    for code in codes:
        detail = resolve_detail(kunjungan, code)
        if detail:
            nom = detail['nominal']
            if nom is None:
                all_resolved = False
            else:
                total += nom
            items.append({
                'kode': code,
                'nama': detail['icd9'].nama,
                'nominal': nom,
                'penjamin': detail['penjamin'],
                'kelompok': detail['kelompok'].nama if detail['kelompok'] else '-',
                'found': nom is not None,
            })
        else:
            all_resolved = False
            items.append({
                'kode': code,
                'nama': '',
                'nominal': None,
                'penjamin': kunjungan.penjamin,
                'kelompok': '-',
                'found': False,
            })
    return JsonResponse({
        'kunjungan_id': kunjungan.pk,
        'penjamin': kunjungan.penjamin,
        'penjamin_display': kunjungan.get_penjamin_display(),
        'total': total if all_resolved else None,
        'all_resolved': all_resolved,
        'items': items,
    })


@login_required
@require_patient_module('igd')
def api_saran_icd(request):
    """Saran diagnosis deterministik dari katalog kasus tersering (bukan LLM)."""
    kunjungan_id = request.GET.get('kunjungan')
    if not kunjungan_id:
        return JsonResponse({'error': 'Parameter kunjungan diperlukan'}, status=400)
    kunjungan = get_object_or_404(KunjunganPasien, pk=kunjungan_id)
    if not can_read_kunjungan(kunjungan, getattr(request.user, 'profile', None)):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")

    jenis = request.GET.get('jenis', 'ICD10').upper()
    if jenis not in ('ICD10', 'ICD9'):
        jenis = 'ICD10'
    items = saran_untuk(kunjungan, request.GET.get('q', '').strip(), jenis)
    return JsonResponse({'kunjungan_id': kunjungan.pk, 'jenis': jenis, 'items': items})


@login_required
@require_patient_module('igd')
def api_3s_cascade(request):
    """
    Cascading 3S: Menerima kode SDKI dan mengembalikan rekomendasi
    Luaran SLKI dan Intervensi SIKI dari Pemetaan3S.
    """
    kunjungan_id = request.GET.get('kunjungan')
    penjamin = 'UMUM'
    if kunjungan_id:
        kunjungan = get_object_or_404(KunjunganPasien, pk=kunjungan_id)
        if not can_read_kunjungan(kunjungan, getattr(request.user, 'profile', None)):
            raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
        penjamin = kunjungan.penjamin

    sdki_input = request.GET.get('sdki', '').strip()
    if not sdki_input:
        return JsonResponse({'error': 'Parameter sdki diperlukan'}, status=400)

    # Cari diagnosis SDKI via kode atau substring kode
    sdki = SdkiDiagnosis.objects.filter(kode__iexact=sdki_input).first()
    if not sdki:
        first_token = sdki_input.split()[0].strip()
        sdki = SdkiDiagnosis.objects.filter(kode__iexact=first_token).first()
    if not sdki:
        sdki = SdkiDiagnosis.objects.filter(nama__icontains=sdki_input).first()

    if not sdki:
        return JsonResponse({
            'sdki': {'kode': sdki_input, 'nama': ''},
            'slki_list': [],
            'siki_list': [],
        })

    pemetaan_qs = (
        Pemetaan3S.objects
        .filter(sdki=sdki)
        .select_related('slki', 'siki')
        .order_by('prioritas')
    )

    slki_list = []
    seen_slki = set()
    siki_list = []
    seen_siki = set()

    for p in pemetaan_qs:
        if p.slki.kode not in seen_slki:
            seen_slki.add(p.slki.kode)
            slki_list.append({
                'kode': p.slki.kode,
                'nama': p.slki.nama,
            })
        if p.siki.kode not in seen_siki:
            seen_siki.add(p.siki.kode)
            ep_rule = primary_for('SIKI', p.siki.kode)
            ep_sub = (ep_rule.sub_standard if ep_rule else '') or 'PAP 2.1'
            siki_list.append({
                'kode': p.siki.kode,
                'nama': p.siki.nama,
                'ep_sub': ep_sub,
                'ep_status': 'TERPENUHI',
            })

    return JsonResponse({
        'sdki': {'kode': sdki.kode, 'nama': sdki.nama},
        'slki_list': slki_list,
        'siki_list': siki_list,
        'penjamin': penjamin,
    })


# ── LAMPIRAN ASESMEN DOKUMEN / PENUNJANG ──────────────────────────────────────

LAMPIRAN_EKSTENSI = {'.pdf', '.xls', '.xlsx', '.doc', '.docx'}
LAMPIRAN_MAKS_BYTE = 10 * 1024 * 1024


@login_required
@require_POST
def asesmen_lampiran_upload(request, pk):
    k = get_object_or_404(KunjunganPasien, pk=pk)
    if not can_read_kunjungan(k, getattr(request.user, 'profile', None)):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
    target_url = request.POST.get('next_url') or request.META.get('HTTP_REFERER') or reverse('pasien:igd_dashboard')
    f = request.FILES.get('file')
    if not f:
        messages.error(request, 'Tidak ada berkas yang dipilih.')
        return redirect(target_url)
    ext = Path(f.name).suffix.lower()
    if ext not in LAMPIRAN_EKSTENSI:
        messages.error(request, f'Format berkas {ext} tidak diizinkan. Unggah PDF, DOC, DOCX, XLS, atau XLSX.')
        return redirect(target_url)
    if f.size > LAMPIRAN_MAKS_BYTE:
        messages.error(request, 'Ukuran berkas melebihi batas maksimal 10 MB.')
        return redirect(target_url)

    LampiranAsesmen.objects.create(
        kunjungan=k,
        jenis=request.POST.get('jenis', 'ASESMEN'),
        file=f,
        nama_asli=f.name,
        ukuran=f.size,
        diunggah_oleh=request.user,
    )
    messages.success(request, f'Lampiran "{f.name}" berhasil diunggah.')
    return redirect(target_url)


@login_required
def asesmen_lampiran_download(request, pk, lampiran_id):
    lap = get_object_or_404(LampiranAsesmen, pk=lampiran_id, kunjungan_id=pk)
    if not can_read_kunjungan(lap.kunjungan, getattr(request.user, 'profile', None)):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
    from .services.igd_attachments import attachment_file, PrivateStorageError
    try:
        stream = attachment_file(lap)
    except PrivateStorageError:
        return HttpResponse('Lampiran sementara tidak tersedia.',status=503)
    resp = FileResponse(stream, as_attachment=True, filename=lap.nama_asli)
    resp['Content-Type'] = 'application/octet-stream'
    resp['Cache-Control'] = 'no-store'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


@login_required
@require_POST
def asesmen_lampiran_hapus(request, pk, lampiran_id):
    lap = get_object_or_404(LampiranAsesmen, pk=lampiran_id, kunjungan_id=pk)
    if not can_read_kunjungan(lap.kunjungan, getattr(request.user, 'profile', None)):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")
    if lap.file:
        try:
            lap.file.delete(save=False)
        except Exception:
            pass
    lap.delete()
    messages.success(request, 'Lampiran berhasil dihapus.')
    target_url = request.POST.get('next_url') or request.META.get('HTTP_REFERER') or reverse('pasien:igd_dashboard')
    return redirect(target_url)


# ── Rekapitulasi & Manajemen Asesmen Medis Awal IGD (ARIMA 2026) ──

ASESMEN_DELETE_NILAI = {
    **{f: '' for f in (
        'keadaan_umum', 'kesadaran', 'nyeri_karakteristik', 'fungsional_adl',
        'anamnesis_rps', 'anamnesis_rpd', 'anamnesis_rpk', 'anamnesis_obat',
        'fisik_airway', 'fisik_breathing', 'fisik_circulation', 'fisik_disability',
        'fisik_exposure', 'status_psikososial', 'status_spiritual',
        'skrining_jatuh_grade', 'diagnosa_keperawatan_sdki',
        'luaran_keperawatan_slki', 'intervensi_keperawatan_siki',
        'diagnosa_masuk', 'icd9_tindakan', 'asesmen_catatan_waktu',
    )},
    'fisik_head_to_toe': {},
    'skrining_jatuh_detail': {},
    'skrining_jatuh_skor': None,
    'skrining_gizi_mst': None,
}


@login_required
@require_patient_module('igd')
def asesmen_rekap(request):
    """
    Tabel rekapitulasi asesmen medis awal IGD.
    Hanya menampilkan kunjungan IGD yang memiliki asesmen klinis (exclude anamnesis_rps='').
    Mendukung filter pencarian, penjamin, status EP, dan rentang tanggal.
    """
    profile = getattr(request.user, 'profile', None)
    base_qs = (
        KunjunganPasien.objects
        .filter(jenis_kunjungan='IGD')
        .exclude(anamnesis_rps='')
        .select_related('pasien', 'unit_kerja')
        .prefetch_related('korelasi_ep__standard_item', 'lampiran_asesmen')
        .annotate(
            tarif_asesmen=Sum(
                Round(F('billing__kuantitas') * F('billing__harga_satuan'),2),
                filter=Q(billing__sumber__in=[*SUMBER_ASESMEN_KLINIS,'PROFESI'],billing__is_void=False)
            )
        )
        .order_by('-tanggal_masuk')
    )
    qs = scope_kunjungan_qs(base_qs, profile)

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(pasien__no_rm__icontains=q) |
            Q(pasien__nama_lengkap__icontains=q) |
            Q(no_kunjungan__icontains=q) |
            Q(diagnosa_masuk__icontains=q) |
            Q(diagnosa_keperawatan_sdki__icontains=q)
        )

    penjamin = request.GET.get('penjamin', '').strip()
    if penjamin:
        qs = qs.filter(penjamin=penjamin)

    tgl_awal = request.GET.get('tanggal_awal', '').strip()
    if tgl_awal:
        qs = qs.filter(tanggal_masuk__date__gte=tgl_awal)

    tgl_akhir = request.GET.get('tanggal_akhir', '').strip()
    if tgl_akhir:
        qs = qs.filter(tanggal_masuk__date__lte=tgl_akhir)

    ep_filter = request.GET.get('ep_status', '').strip()
    if ep_filter:
        items = [k for k in qs if k.status_ep_ringkas.lower() == ep_filter.lower()]
        paginator = Paginator(items, 20)
    else:
        paginator = Paginator(qs, 20)

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(request, 'pasien/asesmen_rekap.html', {
        'page_obj': page_obj,
        'q': q,
        'penjamin': penjamin,
        'tanggal_awal': tgl_awal,
        'tanggal_akhir': tgl_akhir,
        'ep_status': ep_filter,
    })


@login_required
@require_patient_module('igd')
def asesmen_detail(request, pk):
    """
    Tampilan detail read-only asesmen medis awal IGD.
    Menampilkan anamnesis, TTV, 3S, tindakan ICD-9, billing, Morse Fall Scale, EP, dan lampiran.
    """
    k = get_object_or_404(
        KunjunganPasien.objects.select_related('pasien', 'unit_kerja')
        .prefetch_related('korelasi_ep__standard_item', 'lampiran_asesmen', 'billing'),
        pk=pk
    )
    profile = getattr(request.user, 'profile', None)
    if not can_read_kunjungan(k, profile):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")

    billing_asesmen = k.billing.filter(sumber__in=[*SUMBER_ASESMEN_KLINIS,'PROFESI'],is_void=False)
    total_tarif = billing_asesmen.aggregate(
        total=Sum(Round(F('kuantitas') * F('harga_satuan'),2))
    )['total'] or 0

    return render(request, 'pasien/asesmen_detail.html', {
        'k': k,
        'billing_asesmen': billing_asesmen,
        'total_tarif_asesmen': total_tarif,
        'korelasi_ep_list': k.korelasi_ep.all(),
        'lampiran_list': k.lampiran_asesmen.all(),
    })


@login_required
@require_POST
@require_patient_module('igd')
def asesmen_hapus(request, pk):
    """
    Menghapus data asesmen awal IGD dengan sistem pengamanan prompt 'HAPUS'.
    Mengosongkan field klinis di KunjunganPasien, menghapus korelasi EP, lampiran berkas,
    dan billing tindakan asesmen. Record KunjunganPasien tetap dipertahankan.
    """
    k = get_object_or_404(KunjunganPasien, pk=pk)
    profile = getattr(request.user, 'profile', None)
    if not can_read_kunjungan(k, profile):
        raise PermissionDenied("Anda tidak memiliki akses ke kunjungan unit lain.")

    konfirmasi = request.POST.get('konfirmasi', '').strip().upper()
    if konfirmasi != 'HAPUS':
        messages.error(request, 'Ketik HAPUS untuk mengonfirmasi penghapusan data asesmen.')
        return redirect('pasien:asesmen_rekap')

    with transaction.atomic():
        # 1. Hapus artefak asesmen
        k.korelasi_ep.all().delete()
        k.lampiran_asesmen.all().delete()
        # Temuan audit #3: sapuan ini hanya memiliki baris ASESMEN milik form
        # teks bebas lama. Baris TINDAKAN adalah turunan ``TindakanAsesmen`` dan
        # bukti penagihan; menghapusnya lewat queryset melewati guard
        # ``BillingItem.delete()`` dan jalur void beralasan. Baris yang sudah
        # dirujuk baris tindakan, order penunjang, atau resep juga dikecualikan
        # agar tidak ada tagihan yang bisa lahir ulang tanpa jejak.
        BillingItem.objects.filter(
            kunjungan=k, kategori='JASA_MEDIS', sumber=SUMBER_ICD9,
            professional_price_snapshot={},
            tindakan_asesmen__isnull=True,
            order_penunjang__isnull=True,
            prescription_detail__isnull=True,
        ).delete()

        # 2. Reset field klinis
        for field, nilai in ASESMEN_DELETE_NILAI.items():
            setattr(k, field, nilai)
        k.save(update_fields=list(ASESMEN_DELETE_NILAI))

        # 3. Log audit tindakan
        AuditLog.objects.create(
            user=request.user,
            aksi='DELETE',
            model_name='AsesmenKlinis',
            object_repr=f"Kunjungan #{k.pk} - {k.pasien.nama_lengkap}",
            detail="Penghapusan data asesmen klinis awal IGD via rekapitulasi (soft-reset field klinis & hapus artefak EP/lampiran/billing ASESMEN)"
        )

    messages.success(request, f'Data asesmen pasien {k.pasien.nama_lengkap} berhasil dihapus.')
    return redirect('pasien:asesmen_rekap')



@login_required
def order_lab_create(request, pk):
    """Permintaan laboratorium dari katalog penunjang (jenis ``LAB``).

    Kontraknya sama dengan ``order_penunjang_buat``: item wajib berasal dari
    katalog aktif yang sudah direview, dan tagihan hanya dibuat bila
    ``_resolve_penunjang_price`` menemukan tarif. Tanpa tarif, order tetap
    dikirim dan tagihan ditunda — tidak ada nominal karangan maupun Rp 0.
    """
    k = get_object_or_404(KunjunganPasien, pk=pk)
    back = 'pasien:igd_dashboard' if k.jenis_kunjungan == 'IGD' else 'pasien:rajal_dashboard'
    if request.method == 'POST':
        prioritas = request.POST.get('prioritas', 'RUTIN')
        kondisi_sampel = request.POST.get('kondisi_sampel', 'Tidak Puasa')
        catatan_klinis = request.POST.get('catatan_klinis', k.diagnosa_masuk or '')
        dokter_pengirim = request.POST.get('dokter_pengirim', k.dpjp or 'dr. Jaga IGD')

        try:
            item_id = int((request.POST.get('catalogue_item') or '').strip())
        except (TypeError, ValueError):
            item_id = None

        item, snapshot = None, None
        if item_id is None:
            messages.error(
                request,
                'Pilih pemeriksaan laboratorium dari katalog. Order tanpa item katalog tidak diterima.')
        else:
            try:
                item = resolve_items(request.user, [item_id])[0]
            except ValueError as exc:
                messages.error(request, f'Pemeriksaan tidak dapat diorder: {exc}')
                item = None
            else:
                if item.jenis_order != 'LAB':
                    messages.error(
                        request,
                        f'"{item.nama}" bukan pemeriksaan laboratorium; '
                        'gunakan formulir order penunjang.')
                    item = None
                else:
                    snapshot = item_snapshot(item)

        if item is not None:
            order = OrderPenunjang.objects.create(
                kunjungan=k,
                catalogue_item=item,
                catalogue_snapshot=snapshot,
                jenis='LAB',
                nama_pemeriksaan=item.nama,
                catatan_klinis=catatan_klinis,
                prioritas=prioritas,
                status='DIPROSES',
                dokter_pengirim=dokter_pengirim,
                ordered_by=request.user,
                destination_id=item.destination_id,
                kondisi_sampel=kondisi_sampel,
            )
            harga = _resolve_penunjang_price(item, k.penjamin)
            if harga is None:
                messages.warning(
                    request,
                    f'Permintaan laboratorium "{item.nama}" ({order.prioritas}) berhasil dikirim. '
                    'Tarif belum ditetapkan untuk item ini; tagihan menyusul.'
                )
            else:
                BillingItem.objects.create(
                    kunjungan=k,
                    kategori='LAB',
                    nama_item=f'Pemeriksaan LAB: {item.nama}',
                    kuantitas=1,
                    harga_satuan=harga,
                    dicatat_oleh=request.user,
                )
                messages.success(
                    request,
                    f'Permintaan laboratorium "{item.nama}" ({order.prioritas}) berhasil dikirim '
                    'ke Unit Laboratorium & ditambahkan ke billing.'
                )
    return redirect(back)


@login_required
def cetak_asesmen_medis_igd(request, pk):
    """
    Official A4 Medical Assessment Print Form (Formulir Asesmen Medis Awal IGD ARIMA).
    Matches 10 sections from Hospital Accreditation Standard.
    """
    k = get_object_or_404(
        KunjunganPasien.objects.select_related('pasien', 'bed', 'created_by')
        .prefetch_related('order_penunjang', 'cppt'),
        pk=pk
    )
    news_score, news_cat = k.hitung_news_score()
    return render(request, 'pasien/cetak_asesmen_medis_igd.html', {
        'kunjungan': k,
        'pasien': k.pasien,
        'news_score': news_score,
        'news_category': news_cat,
        'printed_at': timezone.now(),
        'physical_exam':exam_context(k.fisik_head_to_toe,k.secondary_survey_detail,{'keadaan_umum':k.keadaan_umum,'kesadaran':k.kesadaran}),
    })


@login_required
def cetak_permintaan_lab(request, pk, order_id=None):
    """
    Official A4 Laboratory Examination Request Form (Formulir Permintaan Pemeriksaan Laboratorium).
    Includes letterhead RS MONSISKAMI ARIMA, clinical indication, priority, and categorized parameter checklist table.
    """
    k = get_object_or_404(KunjunganPasien.objects.select_related('pasien'), pk=pk)
    if order_id:
        order = get_object_or_404(OrderPenunjang, pk=order_id, kunjungan=k)
    else:
        order = OrderPenunjang.objects.filter(kunjungan=k, jenis='LAB').order_by('-created_at').first()

    return render(request, 'pasien/cetak_permintaan_lab.html', {
        'kunjungan': k,
        'pasien': k.pasien,
        'order': order,
        'printed_at': timezone.now(),
    })


@login_required
def bpjs_cek_peserta_view(request):
    """Cek eligibilitas peserta BPJS via AJAX."""
    from .bpjs import cek_eligibilitas
    no_bpjs = request.GET.get('no_bpjs', '').strip()
    if not no_bpjs:
        return JsonResponse({'success': False, 'message': 'No. BPJS wajib diisi'}, status=400)
    res = cek_eligibilitas(no_bpjs)
    return JsonResponse(res)


@login_required
def bpjs_buat_sep_view(request, kunjungan_pk):
    """Penerbitan SEP BPJS untuk kunjungan pasien."""
    from .bpjs import buat_sep
    kunjungan = get_object_or_404(KunjunganPasien, pk=kunjungan_pk)
    res = buat_sep(kunjungan)
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json':
        return JsonResponse(res)
    if res['success']:
        messages.success(request, res['message'])
    else:
        messages.error(request, f"Gagal SEP: {res['message']}")
    return redirect('pasien:kunjungan_detail', pk=kunjungan_pk)


@login_required
def integrasi_status_view(request):
    """Status integrasi SatuSehat dan BPJS Bridging."""
    from .satusehat import satusehat_connection_status
    from .bpjs import bpjs_connection_status
    return JsonResponse({
        'satusehat': satusehat_connection_status(),
        'bpjs': bpjs_connection_status(),
    })
