"""Tampilan penjadwalan operasi IBS dari Langkah 9 Poli Bedah (formulir HTML, tanpa JS khusus)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from akreditasi.models import RumahSakitProfile
from pasien.decorators import require_patient_module
from pasien.forms_ibs import AsesmenPraBedahForm, JadwalOperasiForm
from pasien.ibs_models import AsesmenPraBedah, JadwalOperasi
from pasien.poli_workflow_views import lapis_dari_asal, require_poli_rollout
from pasien.services import asesmen_pra_bedah, ibs, ttd_consent
from pasien.services import ibs_tiket as ibs_tiket_service
from pasien.services.igd_assessment_workflow import get_visit, poli_for_pk
from pasien.services.poli_bedah_alur import instruksi_pra_operasi
from pasien.services.poli_rbac import authorize_step


def _kunjungan_bedah(request, pk, *, tulis):
    """``(visit, workflow)`` untuk kunjungan Poli Bedah; poli lain 404, akses ditegakkan RBAC."""
    require_poli_rollout(pk)
    poli = poli_for_pk(pk)
    if poli.service_line != 'RAJAL_BEDAH':
        raise Http404
    visit, workflow = get_visit(pk, request.user, write=tulis, service_line=poli.service_line)
    authorize_step(request.user, visit, 9, 'fill' if tulis else 'read')
    return visit, workflow


def _kunjungan_penunjang(request, pk):
    """Kunjungan Poli Bedah untuk tulisan Langkah 7; peran dan status ditegakkan di layanan."""
    require_poli_rollout(pk)
    poli = poli_for_pk(pk)
    if poli.service_line != 'RAJAL_BEDAH':
        raise Http404
    visit, _workflow = get_visit(pk, request.user, service_line=poli.service_line)
    authorize_step(request.user, visit, 7, 'fill')
    return visit


def _jadwal_aktif(visit):
    return get_object_or_404(JadwalOperasi, kunjungan=visit, status='TERJADWAL')


def _kembali(request, pk):
    return redirect(f'{reverse("pasien:poli_workflow", args=[pk])}?step=9{lapis_dari_asal(request)}')


def _pesan_galat(request, exc):
    if hasattr(exc, 'message_dict'):
        for kolom, pesan in exc.message_dict.items():
            for baris in pesan:
                messages.error(request, baris)
    else:
        for baris in exc.messages:
            messages.error(request, baris)


@login_required
@require_POST
@never_cache
def ibs_simpan(request, pk):
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    form = JadwalOperasiForm(request.POST)
    if not form.is_valid():
        for kolom, pesan in form.errors.items():
            label = form.fields[kolom].label if kolom in form.fields else kolom
            messages.error(request, f'{label}: {" ".join(pesan)}')
        return _kembali(request, pk)
    try:
        jadwal = ibs.buat_jadwal(visit, request.user, form.cleaned_data)
    except ValidationError as exc:
        _pesan_galat(request, exc)
        return _kembali(request, pk)
    messages.success(request, 'Jadwal operasi tersimpan.')
    if jadwal.bentrok_elektif:
        messages.warning(request, 'Operasi cito ini bertumpuk dengan jadwal elektif di ruang yang sama; '
                                  'jadwal elektif tidak dihapus dan perlu dijadwalkan ulang petugas IBS.')
    if request.POST.get('lanjut') == 'surat':
        return redirect('pasien:ibs_surat_pengantar', pk)
    return _kembali(request, pk)


def _aksi(request, pk, fungsi):
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    jadwal = _jadwal_aktif(visit)
    try:
        fungsi(jadwal)
    except ValidationError as exc:
        _pesan_galat(request, exc)
    return _kembali(request, pk)


@login_required
@require_POST
@never_cache
def ibs_batal(request, pk):
    return _aksi(request, pk, lambda j: ibs.batalkan_jadwal(j, request.user, request.POST.get('alasan', '')))


@login_required
@require_POST
@never_cache
def ibs_site_marking(request, pk):
    return _aksi(request, pk, lambda j: ibs.catat_site_marking(j, request.user, request.POST.get('catatan', '')))


@login_required
@require_POST
@never_cache
def ibs_consent(request, pk, jenis):
    if jenis not in ibs.JENIS_CONSENT:
        raise Http404
    data = {k: request.POST.get(k, '') for k in
            ('penandatangan_nama', 'hubungan', 'pemberi_info', 'saksi_nama')}
    data.update({k: request.POST.get(k, '') for k in ('ttd_pasien_wali', 'ttd_penanda', 'ttd_saksi')})
    data['penolakan'] = request.POST.get('penolakan') == 'on'
    return _aksi(request, pk, lambda j: ibs.catat_consent(j, request.user, jenis, data))


@login_required
@require_POST
@never_cache
def ibs_daftar_periksa(request, pk):
    def simpan(jadwal):
        manual = [b['kode'] for b in ibs.butir_daftar_periksa(jadwal) if not b['otomatis']]
        ibs.simpan_daftar_periksa(jadwal, request.user, {k: k in request.POST for k in manual})
        if request.POST.get('finalkan'):
            ibs.finalkan_daftar_periksa(jadwal, request.user)
            messages.success(request, 'Daftar periksa pra-bedah final dan terkunci.')
    return _aksi(request, pk, simpan)


# Pemetaan eksplisit segmen URL ke peran layanan (layanan hanya menerima huruf besar).
_PERAN_ASESMEN = {'pengkaji': asesmen_pra_bedah.PERAN_PENGKAJI, 'dpjp': asesmen_pra_bedah.PERAN_DPJP}


@login_required
@require_POST
@never_cache
def ibs_asesmen_pra_bedah(request, pk):
    """Simpan isian asesmen pra-bedah (DOC-BED-01 B-D) untuk jadwal aktif."""
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    jadwal = _jadwal_aktif(visit)
    form = AsesmenPraBedahForm(request.POST)
    if not form.is_valid():
        for kolom, pesan in form.errors.items():
            if kolom in form.fields:
                kolom = form.fields[kolom].label or kolom
            messages.error(request, f'{kolom}: {" ".join(pesan)}')
        return _kembali(request, pk)
    try:
        asesmen_pra_bedah.simpan_asesmen(jadwal, request.user, form.cleaned_data)
    except ValidationError as exc:
        _pesan_galat(request, exc)
        return _kembali(request, pk)
    messages.success(request, 'Asesmen pra-bedah tersimpan. Tanda tangan pengkaji perlu diulang.')
    return _kembali(request, pk)


@login_required
@require_POST
@never_cache
def ibs_asesmen_tanda_tangan(request, pk, peran):
    """Tanda tangan pengkaji atau DPJP; tanda tangan DPJP mengunci asesmen."""
    if peran not in _PERAN_ASESMEN:
        raise Http404
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=True)
    asesmen = get_object_or_404(AsesmenPraBedah, jadwal=_jadwal_aktif(visit))
    try:
        asesmen_pra_bedah.tandatangani(asesmen, request.user, _PERAN_ASESMEN[peran])
    except ValidationError as exc:
        _pesan_galat(request, exc)
        return _kembali(request, pk)
    messages.success(request, 'Tanda tangan asesmen pra-bedah tercatat.')
    return _kembali(request, pk)


@login_required
@require_GET
@never_cache
def ibs_surat_pengantar(request, pk):
    """Surat pengantar operasi; identitas hanya dari kunjungan ini."""
    visit, workflow = _kunjungan_bedah(request, pk, tulis=False)
    jadwal = (JadwalOperasi.objects.filter(kunjungan=visit).exclude(status='BATAL')
              .order_by('-pk').first())
    if jadwal is None:
        raise Http404
    langkah8 = ((workflow.draft_payload or {}).get('8') or {}) if workflow else {}
    from .services.bedah_penutupan import baris_asuhan
    return render(request, 'pasien/cetak_surat_pengantar_operasi.html', {
        'asuhan': baris_asuhan(visit, workflow),
        'kunjungan': visit, 'pasien': visit.pasien, 'jadwal': jadwal,
        'rs': RumahSakitProfile.objects.first(),
        'diagnosis': langkah8.get('diagnosa_utama') or visit.diagnosa_masuk,
        'instruksi_pra_operasi': instruksi_pra_operasi(workflow),
        'checklist': ibs.checklist_surat(jadwal),
    })


@login_required
@require_GET
@never_cache
def ibs_consent_cetak(request, pk, jenis):
    """Formulir persetujuan yang sama dengan consent poli, diisi jadwal operasi dan saksi."""
    if jenis not in ibs.JENIS_CONSENT:
        raise Http404
    visit, _workflow = _kunjungan_bedah(request, pk, tulis=False)
    jadwal = (JadwalOperasi.objects.filter(kunjungan=visit).exclude(status='BATAL')
              .order_by('-pk').first())
    if jadwal is None:
        raise Http404
    consent = jadwal.consent.filter(jenis=jenis).first()
    nama = jadwal.tindakan_nama if jenis == 'BEDAH' else f'Anestesi ({jadwal.get_anestesi_display()})'
    kode = (jadwal.tindakan_icd9.kode if jenis == 'BEDAH' and jadwal.tindakan_icd9_id else 'Operasi')
    pasien = visit.pasien
    action = {'kode': kode, 'nama': nama}
    return render(request, 'pasien/poli_consent_cetak.html', {
        'kunjungan': visit, 'pasien': pasien,
        'patient': {'nama': pasien.nama_lengkap, 'no_rm': pasien.no_rm,
                    'tanggal_lahir': pasien.tanggal_lahir, 'alamat': pasien.alamat or ''},
        'actions': [action], 'selected_action': action, 'rencana': [],
        'poli_label': 'Poli Bedah',
        'judul': ('FORMULIR PERSETUJUAN TINDAKAN (INFORMED CONSENT)' if jenis == 'BEDAH'
                  else 'FORMULIR PERSETUJUAN ANESTESI (INFORMED CONSENT)'),
        'consent': consent,
        'ttd_consent': ttd_consent.ttd_cetak(consent),
    })


# --- Layar penerima tiket dan daftar IBS lintas pasien (Task 7.5) ---

STATUS_TIKET_TUJUAN = ('DIPROSES', 'SELESAI', 'DITOLAK')


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def ibs_tiket(request):
    jenis_boleh = [j for j in ibs_tiket_service.JENIS if ibs_tiket_service.boleh_melihat(request.user, j)]
    if not jenis_boleh:
        raise PermissionDenied('Layar ini khusus unit penerima tiket IBS.')
    if request.method == 'POST':
        jenis = request.POST.get('jenis', '')
        if jenis not in ibs_tiket_service.JENIS:
            raise Http404
        if not ibs_tiket_service.boleh_mengubah(request.user, jenis):
            raise PermissionDenied('Anda tidak berwenang mengubah status tiket ini.')
        status = request.POST.get('status', '')
        if status not in STATUS_TIKET_TUJUAN:
            messages.error(request, 'Status tujuan tidak dikenal.')
            return redirect('pasien:ibs_tiket')
        model = ibs_tiket_service.JENIS[jenis][0]
        nomor = (request.POST.get('tiket') or '').strip()
        if not nomor.isdigit():
            raise Http404
        tiket = get_object_or_404(model, pk=int(nomor))
        try:
            ibs_tiket_service.ubah_status(tiket, request.user, status, request.POST.get('jawaban', ''))
        except ValidationError as exc:
            _pesan_galat(request, exc)
        else:
            messages.success(request, 'Status tiket diperbarui.')
        return redirect('pasien:ibs_tiket')
    bagian = [{
        'jenis': jenis,
        'judul': ibs_tiket_service.JENIS[jenis][3],
        'bisa_ubah': ibs_tiket_service.boleh_mengubah(request.user, jenis),
        'tiket': ibs_tiket_service.tiket_masuk(request.user, jenis),
    } for jenis in jenis_boleh]
    return render(request, 'pasien/ibs_tiket.html', {'bagian': bagian})


@login_required
@require_GET
@never_cache
def ibs_daftar(request):
    if not ibs_tiket_service.boleh_daftar_ibs(request.user):
        raise PermissionDenied('Daftar jadwal IBS khusus staf unit terkait.')
    try:
        tanggal = parse_date(request.GET.get('tanggal', '')) or timezone.localdate()
    except ValueError:
        tanggal = timezone.localdate()
    ruang = (request.GET.get('ruang') or '').strip()
    semua = ibs_tiket_service.daftar_ibs(tanggal)
    return render(request, 'pasien/ibs_daftar.html', {
        'tanggal': tanggal, 'ruang': ruang,
        'daftar': ibs_tiket_service.daftar_ibs(tanggal, ruang or None).select_related(
            'konsul_anestesi', 'permintaan_darah'),
        'ruang_pilihan': sorted({j.ruang_ok for j in semua if j.ruang_ok}),
    })


@login_required
@require_patient_module('rajal')
@require_GET
@never_cache
def api_icd9_master(request):
    """Pencarian MasterIcd9 untuk formulir jadwal operasi IBS (maks. 20 hasil)."""
    from django.db.models import Q, Value
    from django.db.models.functions import Replace
    from klinis.models import MasterIcd9

    q = (request.GET.get('q') or '').strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    q_nodot = q.replace('.', '')
    rows = (
        MasterIcd9.objects
        .annotate(kode_polos=Replace('kode', Value('.'), Value('')))
        .filter(Q(kode__icontains=q) | Q(kode_polos__icontains=q_nodot) | Q(nama__icontains=q))
        .order_by('kode')[:20]
    )
    return JsonResponse([
        {'kode': r.kode, 'nama': r.nama, 'invasif': r.invasif,
         'requires_consent': r.requires_consent}
        for r in rows
    ], safe=False)
