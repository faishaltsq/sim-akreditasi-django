"""Tampilan kelola audit kepatuhan clinical pathway.

Mencakup daftar sampel, formulir sampel baru, lembar penilaian, penarikan
sampel acak, finalisasi, dan pembukaan kembali audit.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from akreditasi.cp_audit_models import (
    KATEGORI_VARIANSI_CHOICES, STATUS_KELUAR_CHOICES, AuditJawaban,
    AuditKepatuhanCP, JalurKlinis, SubKriteria,
)
from akreditasi.cp_audit_services import (
    AuditTidakLengkap, buka_kembali, finalkan, hasil_audit, isi_awal,
    kerangka_sampel, rancang_sampel, simpan_jawaban, tarik_acak,
)
from akreditasi.indikator_views import _is_manager
from akreditasi.input_parsing import query_int
from akreditasi.models import AuditLog
from pasien.models import KunjunganPasien

LABEL_KOMPONEN = {
    'K1': 'Asesmen awal dan kriteria masuk',
    'K2': 'Pemeriksaan penunjang',
    'K3': 'Obat: jenis, dosis, formularium',
    'K4': 'Asuhan keperawatan dan SKP',
}
KOMPONEN_LEMBAR = ('K1', 'K2', 'K3', 'K4')


def _hari_ini():
    return timezone.localdate()


def _ke_int(nilai):
    try:
        return int(str(nilai).strip())
    except (TypeError, ValueError):
        return None


def _parse_tanggal(teks):
    if not teks:
        return None
    try:
        return datetime.strptime(str(teks).strip(), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _desimal_atau_galat(teks, label, galat):
    if not teks:
        return None
    try:
        return Decimal(teks)
    except (InvalidOperation, TypeError, ValueError):
        galat.append('%s harus berupa angka.' % label)
        return None


def _kode_sampel_berikutnya(tahun):
    awalan = 'CPA-%s-' % tahun
    nomor = AuditKepatuhanCP.objects.filter(kode_sampel__startswith=awalan).count() + 1
    while AuditKepatuhanCP.objects.filter(kode_sampel='%s%04d' % (awalan, nomor)).exists():
        nomor += 1
    return '%s%04d' % (awalan, nomor)


def _pesan_validation(exc):
    pesan = getattr(exc, 'messages', None)
    if pesan:
        return [str(p) for p in pesan]
    return [str(exc)]


def _daftar_masalah(exc):
    for atribut in ('masalah', 'galat', 'messages'):
        nilai = getattr(exc, atribut, None)
        if nilai:
            return [str(m) for m in nilai]
    if len(exc.args) > 1:
        return [str(m) for m in exc.args]
    if exc.args and isinstance(exc.args[0], (list, tuple, set)):
        return [str(m) for m in exc.args[0]]
    return [str(exc)]


def _nama_penilai(user):
    if user is None:
        return ''
    return user.get_full_name() or user.username


def _konteks_form(awal, kunjungan_id, galat):
    return {
        'jalur_pilihan': JalurKlinis.objects.filter(aktif=True).order_by('nama'),
        'awal': awal,
        'kunjungan_id': kunjungan_id or '',
        'status_keluar_pilihan': STATUS_KELUAR_CHOICES,
        'user_pilihan': User.objects.filter(is_active=True).order_by('username'),
        'hari_ini': _hari_ini(),
        'galat': galat,
    }


def _butir_lembar(sampel):
    return SubKriteria.objects.filter(aktif=True).filter(
        Q(jalur__isnull=True) | Q(jalur=sampel.jalur)
    ).filter(komponen__in=KOMPONEN_LEMBAR).order_by('komponen', 'urutan', 'kode')


def _kelompok_lembar(sampel, penilai):
    jawaban = {
        j.sub_kriteria_id: j
        for j in AuditJawaban.objects.filter(sampel=sampel, penilai=penilai)
    }
    per_komponen = {k: [] for k in KOMPONEN_LEMBAR}
    for sub in _butir_lembar(sampel):
        if sub.komponen in per_komponen:
            per_komponen[sub.komponen].append(sub)
    kelompok = []
    for komponen in KOMPONEN_LEMBAR:
        butir = []
        for sub in per_komponen[komponen]:
            j = jawaban.get(sub.pk)
            butir.append({
                'sub': sub,
                'nilai': j.nilai if j else '',
                'kategori': j.kategori_variansi if j else '',
                'penjelasan': j.penjelasan if j else '',
            })
        kelompok.append({
            'komponen': komponen,
            'label': LABEL_KOMPONEN[komponen],
            'butir': butir,
        })
    return kelompok


def _simpan_lembar(request, sampel, penilai, boleh_header):
    galat = []
    data = []
    for sub in _butir_lembar(sampel):
        nilai = request.POST.get('nilai_%s' % sub.pk, '').strip()
        if not nilai:
            continue
        data.append({
            'sub_kriteria_id': sub.pk,
            'nilai': nilai,
            'kategori_variansi': request.POST.get('kategori_%s' % sub.pk, '').strip(),
            'penjelasan': request.POST.get('penjelasan_%s' % sub.pk, '').strip(),
        })

    header = {}
    if boleh_header:
        for kunci in ('kategori_variansi_los', 'penjelasan_los',
                      'kategori_variansi_biaya', 'penjelasan_biaya',
                      'kode_cbg', 'catatan'):
            if kunci in request.POST:
                header[kunci] = request.POST.get(kunci, '').strip()
        for kunci, label in (('tarif_acuan', 'Tarif acuan'), ('biaya_riil', 'Biaya riil')):
            if kunci not in request.POST:
                continue
            teks = request.POST.get(kunci, '').strip()
            if not teks:
                header[kunci] = None
                continue
            try:
                header[kunci] = Decimal(teks)
            except (InvalidOperation, TypeError, ValueError):
                galat.append('%s harus berupa angka.' % label)

    if galat:
        return galat

    try:
        simpan_jawaban(sampel, penilai, data)
    except ValidationError as exc:
        return _pesan_validation(exc)

    if header:
        for kunci, nilai in header.items():
            setattr(sampel, kunci, nilai)
        sampel.save(update_fields=list(header.keys()))
    return []


@login_required
def cp_audit_daftar(request):
    f_jalur = request.GET.get('jalur', '').strip()
    f_status = request.GET.get('status', '').strip()
    f_tahun = query_int(request, 'tahun')
    f_bulan = query_int(request, 'bulan')

    qs = AuditKepatuhanCP.objects.select_related('jalur').order_by(
        '-tanggal_audit', 'kode_sampel')
    if f_jalur:
        qs = qs.filter(jalur__kode=f_jalur)
    if f_status in ('DRAFT', 'FINAL'):
        qs = qs.filter(status=f_status)
    if f_tahun:
        qs = qs.filter(tanggal_keluar__year=f_tahun)
    if f_bulan:
        qs = qs.filter(tanggal_keluar__month=f_bulan)

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))

    konteks = {
        'page_obj': page_obj,
        'jalur_pilihan': JalurKlinis.objects.filter(aktif=True).order_by('nama'),
        'f_jalur': f_jalur,
        'f_status': f_status,
        'f_tahun': f_tahun,
        'f_bulan': f_bulan,
        'boleh_kelola': _is_manager(request.user),
        'status_pilihan': [('DRAFT', 'Draf'), ('FINAL', 'Final')],
    }
    return render(request, 'akreditasi/cp_audit_daftar.html', konteks)


@login_required
def cp_audit_baru(request):
    if not _is_manager(request.user):
        raise PermissionDenied

    galat = []
    awal = {}
    kunjungan = None
    kunjungan_id = None

    if request.method == 'POST':
        jalur_id = _ke_int(request.POST.get('jalur'))
        kunjungan_id = request.POST.get('kunjungan_id', '').strip() or None
        no_rm = request.POST.get('no_rm', '').strip()
        ruang = request.POST.get('ruang', '').strip()
        penjamin = request.POST.get('penjamin', '').strip()
        dpjp = request.POST.get('dpjp', '').strip()
        tanggal_masuk = _parse_tanggal(request.POST.get('tanggal_masuk', ''))
        tanggal_keluar_teks = request.POST.get('tanggal_keluar', '').strip()
        tanggal_keluar = _parse_tanggal(tanggal_keluar_teks)
        status_keluar = request.POST.get('status_keluar', '').strip()
        cp_digunakan = bool(request.POST.get('cp_digunakan'))
        biaya_teks = request.POST.get('biaya_riil', '').strip()
        kode_cbg = request.POST.get('kode_cbg', '').strip()
        tarif_teks = request.POST.get('tarif_acuan', '').strip()
        auditor_kedua_id = _ke_int(request.POST.get('auditor_kedua'))
        catatan = request.POST.get('catatan', '').strip()

        jalur = JalurKlinis.objects.filter(pk=jalur_id).first() if jalur_id else None
        if jalur is None:
            galat.append('Jalur klinis wajib dipilih.')

        if kunjungan_id:
            kunjungan = KunjunganPasien.objects.filter(pk=_ke_int(kunjungan_id) or 0).first()
            if kunjungan is None:
                galat.append('Kunjungan tidak ditemukan.')
            elif AuditKepatuhanCP.objects.filter(kunjungan=kunjungan).exists():
                galat.append('Kunjungan ini sudah diaudit.')

        if tanggal_masuk is None:
            galat.append('Tanggal masuk wajib diisi dengan format YYYY-MM-DD.')
        if tanggal_keluar_teks and tanggal_keluar is None:
            galat.append('Tanggal keluar harus berformat YYYY-MM-DD.')

        biaya_riil = _desimal_atau_galat(biaya_teks, 'Biaya riil', galat)
        tarif_acuan = _desimal_atau_galat(tarif_teks, 'Tarif acuan', galat)

        auditor_kedua = None
        if auditor_kedua_id:
            auditor_kedua = User.objects.filter(pk=auditor_kedua_id, is_active=True).first()
            if auditor_kedua is None:
                galat.append('Auditor kedua tidak ditemukan.')

        if not galat:
            sampel = AuditKepatuhanCP.objects.create(
                kode_sampel=_kode_sampel_berikutnya(_hari_ini().year),
                jalur=jalur,
                kunjungan=kunjungan,
                auditor=request.user,
                auditor_kedua=auditor_kedua,
                no_rm=no_rm,
                ruang=ruang,
                penjamin=penjamin,
                dpjp=dpjp,
                tanggal_masuk=tanggal_masuk,
                tanggal_keluar=tanggal_keluar,
                status_keluar=status_keluar,
                cp_digunakan=cp_digunakan,
                biaya_riil=biaya_riil,
                kode_cbg=kode_cbg,
                tarif_acuan=tarif_acuan,
                catatan=catatan,
                status='DRAFT',
                tanggal_audit=_hari_ini(),
            )
            AuditLog.objects.create(
                user=request.user,
                aksi='CREATE',
                model_name='AuditKepatuhanCP',
                object_repr=sampel.kode_sampel,
                detail='Membuat sampel audit CP.',
            )
            return redirect('akreditasi:cp_audit_lembar', pk=sampel.pk)

        awal = request.POST
    else:
        kunjungan_id = request.GET.get('kunjungan', '').strip() or None
        if kunjungan_id:
            kunjungan = get_object_or_404(KunjunganPasien, pk=_ke_int(kunjungan_id) or 0)
            awal = isi_awal(kunjungan)

    konteks = _konteks_form(awal, kunjungan_id, galat)
    status = 400 if request.method == 'POST' else 200
    return render(request, 'akreditasi/cp_audit_form.html', konteks, status=status)


@login_required
def cp_audit_tarik(request):
    if not _is_manager(request.user):
        raise PermissionDenied

    hari_ini = _hari_ini()
    galat = []
    dari = None
    sampai = None
    dari_teks = ''
    sampai_teks = ''

    if request.method == 'POST':
        jalur_id = _ke_int(request.POST.get('jalur'))
        dari_teks = request.POST.get('dari', '').strip()
        sampai_teks = request.POST.get('sampai', '').strip()
        dari = _parse_tanggal(dari_teks)
        sampai = _parse_tanggal(sampai_teks)
        n = _ke_int(request.POST.get('n'))
        benih = _ke_int(request.POST.get('benih'))

        jalur = JalurKlinis.objects.filter(pk=jalur_id).first() if jalur_id else None
        if jalur is None:
            galat.append('Jalur klinis wajib dipilih.')
        if dari is None:
            galat.append('Tanggal awal wajib berformat YYYY-MM-DD.')
        if sampai is None:
            galat.append('Tanggal akhir wajib berformat YYYY-MM-DD.')
        if dari is not None and sampai is not None and dari > sampai:
            galat.append('Tanggal awal tidak boleh setelah tanggal akhir.')
        if n is None or n < 1:
            galat.append('Jumlah sampel harus bilangan bulat lebih dari 0.')
        if benih is None:
            galat.append('Benih acak wajib berupa bilangan bulat.')

        if not galat:
            try:
                kerangka = kerangka_sampel(jalur, dari, sampai)
                terpilih = tarik_acak(kerangka, n, benih)
            except ValueError as exc:
                galat.append(str(exc))
            else:
                dibuat = 0
                for item in terpilih:
                    if isinstance(item, KunjunganPasien):
                        kunjungan = item
                    else:
                        kunjungan = KunjunganPasien.objects.get(pk=item)
                    data = dict(isi_awal(kunjungan))
                    data.update({
                        'kode_sampel': _kode_sampel_berikutnya(hari_ini.year),
                        'jalur': jalur,
                        'kunjungan': kunjungan,
                        'auditor': request.user,
                        'tanggal_audit': hari_ini,
                        'benih_sampel': benih,
                        'status': 'DRAFT',
                    })
                    AuditKepatuhanCP.objects.create(**data)
                    dibuat += 1
                messages.success(request, '%s sampel dibuat.' % dibuat)
                return redirect('akreditasi:cp_audit_daftar')
    else:
        dari_teks = request.GET.get('dari', '').strip() or '%s-01-01' % hari_ini.year
        sampai_teks = request.GET.get('sampai', '').strip() or hari_ini.isoformat()
        dari = _parse_tanggal(dari_teks)
        sampai = _parse_tanggal(sampai_teks)
        if dari is None:
            galat.append('Tanggal awal harus berformat YYYY-MM-DD.')
            dari = date(hari_ini.year, 1, 1)
            dari_teks = dari.isoformat()
        if sampai is None:
            galat.append('Tanggal akhir harus berformat YYYY-MM-DD.')
            sampai = hari_ini
            sampai_teks = sampai.isoformat()

    if dari is None or sampai is None:
        rancangan = []
    else:
        rancangan = rancang_sampel(dari, sampai)

    konteks = {
        'rancangan': rancangan,
        'dari': dari_teks,
        'sampai': sampai_teks,
        'galat': galat,
        'jalur_pilihan': JalurKlinis.objects.filter(aktif=True).order_by('nama'),
    }
    status = 400 if request.method == 'POST' else 200
    return render(request, 'akreditasi/cp_audit_tarik.html', konteks, status=status)


@login_required
def cp_audit_lembar(request, pk):
    sampel = get_object_or_404(
        AuditKepatuhanCP.objects.select_related('jalur', 'auditor', 'auditor_kedua'), pk=pk)
    boleh_kelola = _is_manager(request.user)
    auditor_kedua = request.user.pk == sampel.auditor_kedua_id
    penilai = request.user if auditor_kedua else sampel.auditor
    terkunci = sampel.status == 'FINAL'
    boleh_edit = (not terkunci) and (boleh_kelola or auditor_kedua)
    boleh_header = boleh_kelola and not terkunci
    galat = []

    if request.method == 'POST':
        if not (boleh_kelola or auditor_kedua):
            raise PermissionDenied
        if terkunci:
            galat.append('Audit sudah final dan terkunci.')
        else:
            galat = _simpan_lembar(request, sampel, penilai, boleh_header)
            if not galat:
                messages.success(request, 'Jawaban tersimpan.')
                return redirect('akreditasi:cp_audit_lembar', pk=sampel.pk)

    konteks = {
        'sampel': sampel,
        'kelompok': _kelompok_lembar(sampel, penilai),
        'hasil': hasil_audit(sampel),
        'kategori_pilihan': KATEGORI_VARIANSI_CHOICES,
        'boleh_kelola': boleh_kelola,
        'boleh_edit': boleh_edit,
        'terkunci': terkunci,
        'galat': galat,
        'penilai_nama': _nama_penilai(penilai),
        'boleh_header': boleh_header,
    }
    status = 400 if request.method == 'POST' and galat else 200
    return render(request, 'akreditasi/cp_audit_lembar.html', konteks, status=status)


@login_required
@require_POST
def cp_audit_final(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied
    sampel = get_object_or_404(AuditKepatuhanCP, pk=pk)
    try:
        finalkan(sampel, request.user)
    except AuditTidakLengkap as exc:
        for masalah in _daftar_masalah(exc):
            messages.error(request, masalah)
    else:
        messages.success(request, 'Audit difinalkan.')
    return redirect('akreditasi:cp_audit_lembar', pk=sampel.pk)


@login_required
@require_POST
def cp_audit_buka(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied
    sampel = get_object_or_404(AuditKepatuhanCP, pk=pk)
    alasan = request.POST.get('alasan', '').strip()
    try:
        buka_kembali(sampel, request.user, alasan)
    except PermissionDenied:
        messages.error(request, 'Tidak berwenang membuka kembali audit ini.')
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Audit dibuka kembali.')
    return redirect('akreditasi:cp_audit_lembar', pk=sampel.pk)
