"""Layar survei kepuasan: formulir publik (QR), petugas, kelola tautan, QR, dan rekap.

Satu-satunya bagian modul yang terbuka ke internet adalah ``survei_publik`` dan
``survei_terima_kasih``. Token tautan adalah rahasia: tidak ditulis ke log mana pun.
"""
import io
import uuid
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from akreditasi import proker_akses as akses
from akreditasi.management.commands.seed_proker_master import (
    KETERANGAN_SKALA, LABEL_SKALA, UCAPAN_TERIMA_KASIH,
)
from akreditasi.models import UnitKerja
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_forms_survei import SurveiForm
from akreditasi.proker_models import ButirSurvei, InstrumenSurvei, ResponSurvei, TautanSurvei
from akreditasi.proker_services import survei
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.risiko_models import IndikatorMutu
from akreditasi.security_utils import extract_client_ip

# Dua saran 1000 karakter yang di-URL-encode jauh di bawah ini.
BATAS_BADAN = 64 * 1024
RESPONS_PER_HALAMAN = 25
PESAN_USANG = 'Formulir ini sudah usang. Jawaban Anda masih ada; tekan Kirim sekali lagi.'
PESAN_CSRF = (
    'Jawaban belum terkirim karena halaman sudah tidak berlaku. Jawaban Anda masih ada; tekan '
    'Kirim sekali lagi. Bila tetap gagal, minta bantuan petugas ruangan.')
PESAN_CSRF_KOSONG = (
    'Jawaban belum terkirim karena halaman sudah tidak berlaku. Isi lagi, lalu tekan Kirim. '
    'Bila tetap gagal, minta bantuan petugas ruangan.')


def _angka(nilai):
    try:
        return int(nilai)
    except (TypeError, ValueError):
        return None


def _instrumen_ranap():
    return InstrumenSurvei.objects.filter(jenis='RANAP', aktif=True).order_by('kode').first()


def _kunci_sah(nilai):
    try:
        return str(uuid.UUID(nilai or ''))
    except ValueError:
        return None


def _konteks_isian(form, kunci=None, galat=''):
    return {
        'form': form, 'galat': galat, 'kunci': kunci or str(uuid.uuid4()),
        'kelompok': form.pertanyaan(), 'daftar_galat': form.daftar_galat(),
        'skala': list(zip(LABEL_SKALA, KETERANGAN_SKALA)),
    }


def _proses(request, form, simpan):
    """Validasi lalu simpan POST: (None, 0) bila tersimpan, selain itu (konteks, status)."""
    kunci = _kunci_sah(request.POST.get('kunci_kirim'))
    sah = form.is_valid()
    if kunci is None:
        return _konteks_isian(form, galat=PESAN_USANG), 400
    if not sah:
        return _konteks_isian(form, kunci), 200
    try:
        simpan(kunci)
    except survei.BatasTerlampaui as e:
        return _konteks_isian(form, kunci, str(e)), 429
    except survei.SimpanGagal as e:
        return _konteks_isian(form, kunci, str(e)), 500
    except survei.IsianBerbeda as e:
        return _konteks_isian(form, galat=str(e)), 409  # kunci baru
    except survei.SurveiTidakValid as e:
        return _konteks_isian(form, galat=str(e)), 400
    return None, 0


# ── Halaman publik ───────────────────────────────────────────────────────

def _publik(response, referrer='no-referrer'):
    response['Referrer-Policy'] = referrer
    response['X-Robots-Tag'] = 'noindex, nofollow'
    # django.request menulis alamat lengkap (berisi token) untuk setiap jawaban 4xx/5xx.
    response._has_been_logged = True
    return response


def _halaman_isian(request, tautan, konteks, status=200):
    # Bukan 'no-referrer': peramban lalu mengirim "Origin: null" pada POST dan Django
    # menolaknya. 'strict-origin' tetap tidak pernah membawa alamat (token) di Referer.
    return _publik(render(request, 'akreditasi/proker/survei_publik.html', {
        **konteks, 'instrumen': tautan.instrumen, 'nama_unit': tautan.unit.name,
    }, status=status), 'strict-origin')


def _tautan_publik(token):
    if '\x00' in token:  # PostgreSQL menolak NUL dalam kueri
        return None
    return TautanSurvei.objects.select_related('unit', 'instrumen').filter(
        token=token, aktif=True, unit__is_active=True, instrumen__aktif=True).first()


def _tidak_ada(request):
    return _publik(render(request, 'akreditasi/proker/survei_tidak_ada.html', status=404))


@never_cache
@sensitive_post_parameters()
def survei_publik(request, token):
    if request.method not in ('GET', 'HEAD', 'POST'):
        return _publik(HttpResponseNotAllowed(['GET', 'HEAD', 'POST']))
    tautan = _tautan_publik(token)
    if tautan is None:
        return _tidak_ada(request)
    butir = tautan.instrumen.butir.order_by('urutan', 'kode')
    if request.method != 'POST':
        return _halaman_isian(request, tautan, _konteks_isian(SurveiForm(butir=butir)))
    if (_angka(request.META.get('CONTENT_LENGTH')) or 0) > BATAS_BADAN:
        return _publik(HttpResponse('Isian terlalu besar.', status=413))
    if request.POST.get('website'):  # perangkap bot: pura-pura berhasil
        return _publik(redirect('akreditasi:proker_survei_terima_kasih'))
    form = SurveiForm(request.POST, butir=butir)

    def simpan(kunci):
        survei.simpan_respons(
            tautan, form.jawaban(), mode='PUBLIK',
            ip_hash=survei.hash_ip(extract_client_ip(request), tautan.unit_id),
            identitas=form.identitas(), saran_1=form.cleaned_data['saran_1'],
            saran_2=form.cleaned_data['saran_2'], kunci_kirim=kunci)

    konteks, status = _proses(request, form, simpan)
    if konteks is None:
        return _publik(redirect('akreditasi:proker_survei_terima_kasih'))
    return _halaman_isian(request, tautan, konteks, status)


def _dari_situs_sendiri(request):
    """Origin kosong atau sama dengan host, dan bukan lintas situs ("null" dianggap asing)."""
    origin = request.META.get('HTTP_ORIGIN')
    return (request.META.get('HTTP_SEC_FETCH_SITE') != 'cross-site'
            and (not origin or urlsplit(origin).netloc == request.get_host()))


@never_cache
def halaman_csrf_gagal(request, token):
    """Dipanggil custom_csrf_failure: 403 dengan token CSRF baru.

    Jawaban dipertahankan hanya bila kiriman berasal dari situs ini, agar situs lain tidak bisa
    mengisikan formulir lalu meminta korban menekan Kirim.
    """
    tautan = _tautan_publik(token)
    if tautan is None:
        return _tidak_ada(request)
    sendiri = _dari_situs_sendiri(request)
    form = SurveiForm(
        request.POST if sendiri else None,
        butir=tautan.instrumen.butir.order_by('urutan', 'kode'))
    konteks = _konteks_isian(
        form, _kunci_sah(request.POST.get('kunci_kirim')) if sendiri else None,
        PESAN_CSRF if sendiri else PESAN_CSRF_KOSONG)
    konteks['daftar_galat'] = []
    return _halaman_isian(request, tautan, konteks, 403)


@require_GET
def survei_terima_kasih(request):
    return _publik(render(
        request, 'akreditasi/proker/survei_terima_kasih.html', {'ucapan': UCAPAN_TERIMA_KASIH}))


# ── Petugas ──────────────────────────────────────────────────────────────

def _unit_catat(request, uid):
    unit = get_object_or_404(UnitKerja, pk=uid)
    akses.wajib(akses.bisa_catat(request.user, unit))
    return unit


@login_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(['GET', 'POST'])
def survei_petugas(request, uid):
    unit = _unit_catat(request, uid)
    instrumen = None
    if request.method == 'POST':
        # Instrumen yang sedang diisi, walau baru dinonaktifkan: isian tetap tampil dan
        # layanan menolaknya dengan pesan.
        instrumen = InstrumenSurvei.objects.filter(
            pk=_angka(request.POST.get('instrumen')), jenis='RANAP').first()
    instrumen = instrumen or _instrumen_ranap()
    konteks, status = {'instrumen': None}, 200
    if instrumen is not None:
        butir = instrumen.butir.order_by('urutan', 'kode')
        if request.method == 'POST':
            form = SurveiForm(request.POST, butir=butir, petugas=True)

            def simpan(kunci):
                survei.simpan_respons(
                    unit, form.jawaban(), mode='PETUGAS', instrumen=instrumen, user=request.user,
                    no_rm=form.cleaned_data['no_rm'], identitas=form.identitas(),
                    saran_1=form.cleaned_data['saran_1'], saran_2=form.cleaned_data['saran_2'],
                    kunci_kirim=kunci)

            isian, status = _proses(request, form, simpan)
            if isian is None:
                messages.success(request, 'Jawaban survei tersimpan.')
                return redirect('akreditasi:proker_survei_petugas', uid=unit.pk)
        else:
            isian = _konteks_isian(SurveiForm(butir=butir, petugas=True))
        konteks = {**isian, 'instrumen': instrumen}
    return render(request, 'akreditasi/proker/survei_petugas.html',
                  {**konteks, 'unit': unit}, status=status)


# ── Kelola tautan dan QR ─────────────────────────────────────────────────

def _alamat(request, tautan):
    """Alamat publik lengkap: PUBLIC_BASE_URL, atau host permintaan bila belum diisi."""
    jalur = reverse('akreditasi:proker_survei_publik', args=[tautan.token])
    dasar = settings.PUBLIC_BASE_URL.rstrip('/')
    return dasar + jalur if dasar else request.build_absolute_uri(jalur)


def _host_lain(request):
    """Host PUBLIC_BASE_URL bila berbeda dari situs yang sedang dibuka (mis. preview)."""
    host = urlsplit(settings.PUBLIC_BASE_URL).netloc
    return host if host and host != request.get_host() else ''


def _berlaku(tautan):
    return tautan.aktif and tautan.unit.is_active and tautan.instrumen.aktif


@login_required
@never_cache
@require_GET
def survei_kelola(request, uid):
    unit = get_object_or_404(UnitKerja, pk=uid)
    catat = akses.bisa_catat(request.user, unit)
    # Admin tanpa hak catat hanya melihat daftar untuk menonaktifkan: tanpa token dan QR.
    akses.wajib(catat or survei.pengelola_tautan(request.user))
    tautan = list(TautanSurvei.objects.filter(unit=unit).select_related(
        'unit', 'instrumen', 'dibuat_oleh__profile').order_by('-dibuat_at', '-pk'))
    for t in tautan:
        t.berlaku = _berlaku(t)
        t.alamat = _alamat(request, t) if catat else ''
        t.pembuat = nama_tampil(t.dibuat_oleh) if t.dibuat_oleh else ''
    ada_instrumen = _instrumen_ranap() is not None
    return render(request, 'akreditasi/proker/survei_kelola.html', {
        'unit': unit, 'tautan': tautan, 'host_lain': _host_lain(request) if catat else '',
        'bisa_catat': catat, 'ada_instrumen': ada_instrumen,
        'bisa_buat': catat and unit.is_active and ada_instrumen,
    })


@login_required
@require_POST
def survei_tautan_buat(request, uid):
    unit = _unit_catat(request, uid)
    instrumen = _instrumen_ranap()
    try:
        if instrumen is None:
            raise survei.SurveiTidakValid('Instrumen survei belum tersedia.')
        survei.buat_tautan(unit, instrumen, request.user)
        messages.success(request, 'Tautan survei baru dibuat.')
    except survei.SurveiTidakValid as e:
        messages.error(request, str(e))
    return redirect('akreditasi:proker_survei_kelola', uid=unit.pk)


def _tautan_catat(request, tid):
    tautan = get_object_or_404(TautanSurvei.objects.select_related('unit', 'instrumen'), pk=tid)
    akses.wajib(akses.bisa_catat(request.user, tautan.unit))
    return tautan


@login_required
@require_POST
def survei_tautan_toggle(request, tid):
    tautan = get_object_or_404(TautanSurvei.objects.select_related('unit', 'instrumen'), pk=tid)
    aktif = request.POST.get('aktif') == '1'
    akses.wajib(akses.bisa_catat(request.user, tautan.unit)
                or (not aktif and survei.pengelola_tautan(request.user)))
    try:
        survei.ubah_aktif(tautan, aktif, request.user)
        messages.success(request, 'Tautan diaktifkan.' if aktif else 'Tautan dinonaktifkan.')
    except survei.SurveiTidakValid as e:
        messages.error(request, str(e))
    return redirect('akreditasi:proker_survei_kelola', uid=tautan.unit_id)


def _tautan_berlaku(request, tid):
    tautan = _tautan_catat(request, tid)
    if not _berlaku(tautan):
        raise Http404
    return tautan


@login_required
@never_cache
@require_GET
def survei_qr(request, tid):
    import qrcode
    tautan = _tautan_berlaku(request, tid)
    gambar = io.BytesIO()
    qrcode.make(_alamat(request, tautan)).save(gambar, format='PNG')
    return HttpResponse(gambar.getvalue(), content_type='image/png')


@login_required
@never_cache
@require_GET
def survei_qr_cetak(request, tid):
    tautan = _tautan_berlaku(request, tid)
    return render(request, 'akreditasi/proker/survei_qr_cetak.html', {
        'tautan': tautan, 'unit': tautan.unit, 'alamat': _alamat(request, tautan),
        'jumlah_pertanyaan': tautan.instrumen.butir.count(),
    })


# ── Rekap ────────────────────────────────────────────────────────────────

def _unit_hasil(request, uid):
    """Unit yang angka surveinya boleh dibaca, beserta hak (catat, validasi)."""
    unit = get_object_or_404(UnitKerja, pk=uid)
    catat = akses.bisa_catat(request.user, unit)
    validasi = akses.bisa_validasi(request.user, unit)
    akses.wajib(catat or validasi or akses.bisa_baca(request.user, unit))
    return unit, catat, validasi


def _periode_get(request, bulan_bawaan=None):
    """(teks tahun, teks bulan, tahun, bulan); None bila tidak berbentuk angka."""
    teks_tahun, teks_bulan = request.GET.get('tahun'), request.GET.get('bulan')
    tahun = _angka(teks_tahun) if teks_tahun else timezone.localdate().year
    bulan = _angka(teks_bulan) if teks_bulan else bulan_bawaan
    return teks_tahun, teks_bulan, tahun, bulan


@login_required
@never_cache
@require_GET
def survei_rekap(request, uid):
    unit, catat, validasi = _unit_hasil(request, uid)
    teks_tahun, teks_bulan, tahun, bulan = _periode_get(request)
    konteks = {
        'unit': unit, 'tahun': tahun if tahun is not None else teks_tahun, 'bulan': bulan,
        'pilihan_bulan': list(enumerate(BULAN_NAMA, start=1)), 'rekap': None,
        'bisa_catat': catat, 'bisa_daftar': catat or validasi,
        'bisa_kelola': catat or survei.pengelola_tautan(request.user),
        'minimal': survei.RESPONS_MINIMAL,
    }
    try:
        if tahun is None or (teks_bulan and bulan is None):
            raise survei.SurveiTidakValid('Bulan atau tahun tidak sah.')
        rekap = survei.rekap_survei(unit, tahun, bulan)
    except survei.SurveiTidakValid as e:
        konteks['galat'] = str(e)
        return render(request, 'akreditasi/proker/survei_rekap.html', konteks)
    konteks.update({
        'rekap': rekap,
        'periode': f'{BULAN_NAMA[bulan - 1]} {tahun}' if bulan else f'Tahun {tahun}',
        'komposisi': survei.komposisi(unit, tahun, bulan),
    })
    diisi = []
    if bulan:
        hari_ini = timezone.localdate()
        konteks['bulan_selesai'] = (tahun, bulan) < (hari_ini.year, hari_ini.month)
        konteks['susulan'], ulang_id = survei.status_susulan(unit, tahun, bulan)
        if catat:
            diisi = survei.indikator_bisa_diisi(unit, request.user)
    if rekap['jumlah_respons'] < survei.RESPONS_MINIMAL:
        # Di bawah batas hanya pencatatan ulang bulan yang sudah tercatat.
        ulang = [i for i in diisi if i.pk in ulang_id] if diisi else []
        konteks.update(indikator=ulang, ajakan=bool(ulang))
        return render(request, 'akreditasi/proker/survei_rekap.html', konteks)
    butir = {b.kode: b for b in ButirSurvei.objects.filter(
        instrumen__jenis='RANAP', kode__in=rekap['per_butir']).order_by('instrumen__kode')}
    urut = sorted(butir.values(), key=lambda b: (b.urutan, b.kode))
    nama_variabel = dict(ButirSurvei.VARIABEL_CHOICES)
    konteks.update({
        'tampil': True,
        'variabel': [
            (nama_variabel[v], rekap['per_variabel'][v])
            for v in dict.fromkeys(b.variabel for b in urut)],
        'butir': [(b, rekap['per_butir'][b.kode]) for b in urut],
    })
    if catat:
        saran_1, saran_2 = survei.saran_survei(unit, tahun, bulan)
        konteks.update(saran_1=saran_1, saran_2=saran_2, indikator=diisi)
        if bulan:
            konteks['ajakan'] = any(i.pk in ulang_id for i in diisi)
    return render(request, 'akreditasi/proker/survei_rekap.html', konteks)


@login_required
@never_cache
@require_POST
def survei_catat_indikator(request, uid):
    unit = _unit_catat(request, uid)
    tahun, bulan = _angka(request.POST.get('tahun')), _angka(request.POST.get('bulan'))
    url = reverse('akreditasi:proker_survei_rekap', args=[unit.pk])
    if tahun is not None and bulan is not None:
        url += f'?tahun={tahun}&bulan={bulan}'
    if not request.POST.get('indikator'):
        messages.error(request, 'Pilih indikator terlebih dahulu.')
        return redirect(url)
    indikator = get_object_or_404(
        IndikatorMutu, pk=_angka(request.POST.get('indikator')), unit=unit)
    konfirmasi = request.POST.get('konfirmasi') == '1'
    berubah = ''
    try:
        if tahun is None:
            raise survei.SurveiTidakValid('Bulan atau tahun tidak sah.')
        if konfirmasi:
            try:
                catatan = survei.catat_ke_indikator(
                    unit, tahun, bulan, indikator, request.user,
                    dilihat={k: request.POST.get(k, '') for k in ('responden', 'indeks')})
            except survei.AngkaBerubah as e:
                berubah = str(e)
        if berubah or not konfirmasi:
            catatan = survei.catat_ke_indikator(
                unit, tahun, bulan, indikator, request.user, pratinjau=True)
    except survei.SurveiTidakValid as e:
        messages.error(request, str(e))
        return redirect(url)
    if berubah or not konfirmasi:
        return render(request, 'akreditasi/proker/survei_catat_konfirmasi.html', {
            'unit': unit, 'indikator': indikator, 'tahun': tahun, 'bulan': bulan,
            'periode': f'{BULAN_NAMA[bulan - 1]} {tahun}', 'catatan': catatan,
            'angka': catatan.angka, 'dilihat': survei.angka_dilihat(catatan.angka),
            'berubah': berubah, 'sedikit': catatan.angka['responden'] < survei.RESPONS_MINIMAL,
            'batal': url,
        })
    messages.success(
        request, f'Capaian {indikator.kode_indikator} {BULAN_NAMA[bulan - 1]} {tahun} '
                 f'tercatat: {catatan.nilai_numerator}/{catatan.nilai_denominator}.')
    return redirect(url)


# ── Daftar respons ───────────────────────────────────────────────────────

@login_required
@never_cache
@require_GET
def survei_respons(request, uid):
    unit, catat, validasi = _unit_hasil(request, uid)
    akses.wajib(catat or validasi)
    _, teks_bulan, tahun, bulan = _periode_get(request)
    konteks = {
        'unit': unit, 'tahun': tahun, 'bulan': bulan, 'bisa_catat': catat,
        'bisa_keluarkan': survei.boleh_mengeluarkan(request.user, unit),
        'pilihan_bulan': list(enumerate(BULAN_NAMA, start=1)),
        'alasan_maks': survei.ALASAN_MAKS,
    }
    try:
        if tahun is None or (teks_bulan and bulan is None):
            raise survei.SurveiTidakValid('Bulan atau tahun tidak sah.')
        if bulan is None:  # dari rekap setahun: bulan terakhir yang punya respons
            bulan = konteks['bulan'] = (
                survei.bulan_terakhir(unit, tahun) or timezone.localdate().month)
        daftar = survei.daftar_respons(unit, tahun, bulan)
    except survei.SurveiTidakValid as e:
        konteks['galat'] = str(e)
        return render(request, 'akreditasi/proker/survei_respons.html', konteks)
    halaman = Paginator(daftar, RESPONS_PER_HALAMAN).get_page(request.GET.get('hal'))
    # Di bawah batas, nilai dan teks satu pasien tidak dikirim ke templat (peran apa pun).
    rahasia = survei.jumlah_dihitung(unit, tahun, bulan) < survei.RESPONS_MINIMAL
    for r in halaman:
        r.indeks = None if rahasia else survei.indeks_respons(r)
        r.ada_saran = bool(r.saran_1 or r.saran_2)  # tombol kosongkan tetap ada tanpa teksnya
        if rahasia:
            r.saran_1 = r.saran_2 = ''  # hanya di objek tampilan; tidak disimpan
    konteks.update(
        halaman=halaman, rahasia=rahasia, minimal=survei.RESPONS_MINIMAL, periode=f'{BULAN_NAMA[bulan - 1]} {tahun}',
        tervalidasi=survei.bulan_tervalidasi(unit, tahun, bulan))
    return render(request, 'akreditasi/proker/survei_respons.html', konteks)


def _respons(rid):
    return get_object_or_404(ResponSurvei.objects.select_related('unit'), pk=rid)


def _ke_daftar(respons):
    hari = respons.tanggal_periode
    url = reverse('akreditasi:proker_survei_respons', args=[respons.unit_id])
    return redirect(f'{url}?tahun={hari.year}&bulan={hari.month}')


def _ubah_respons(request, respons, aksi, pesan):
    try:
        aksi()
        messages.success(request, pesan)
    except survei.SurveiTidakValid as e:
        messages.error(request, str(e))
    return _ke_daftar(respons)


@login_required
@require_POST
def survei_keluarkan(request, rid):
    r = _respons(rid)
    return _ubah_respons(
        request, r,
        lambda: survei.keluarkan_respons(r, request.POST.get('alasan'), request.user),
        'Respons dikeluarkan dari hitungan.')


@login_required
@require_POST
def survei_batalkan(request, rid):
    r = _respons(rid)
    return _ubah_respons(
        request, r, lambda: survei.batalkan_pengeluaran(r, request.user),
        'Respons dihitung kembali.')


@login_required
@never_cache
@require_POST
def survei_kosongkan_saran(request, rid):
    r = _respons(rid)
    akses.wajib(akses.bisa_catat(request.user, r.unit))
    if request.POST.get('konfirmasi') != '1':
        return render(request, 'akreditasi/proker/survei_saran_konfirmasi.html', {
            'unit': r.unit, 'respons': r})
    return _ubah_respons(
        request, r, lambda: survei.kosongkan_saran(r, request.user), 'Saran dikosongkan.')
