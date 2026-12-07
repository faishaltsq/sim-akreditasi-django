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
    boleh_baca_semua_audit_cp,
    boleh_kelola_audit_cp,
    KOMPONEN_FORMULIR, ringkas_formulir,
    AuditTidakLengkap, buka_kembali, finalkan, hasil_audit, isi_awal,
    JalurTidakValid, ubah_jalur,
    kerangka_sampel, rancang_sampel, simpan_jawaban, tarik_acak,
)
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


def _tolak_saat_freeze(user):
    """Mode Kunci Survei menolak semua tulis audit CP kecuali superuser.

    Modul ini sebelumnya hanya memakai ``_is_manager`` sehingga admin, pokja,
    dan kepala unit tetap dapat menulis saat survei berlangsung. Pemeriksaan
    eksplisit di satu tempat ini menutup semuanya: buat, tarik, simpan, final,
    buka kembali, sinkron INM-08, dan ubah jalur.
    """
    if getattr(user, 'is_superuser', False):
        return
    from akreditasi.system_models import SystemConfig

    if SystemConfig.get_solo().survey_freeze_mode:
        raise PermissionDenied(
            'Mode Kunci Survei aktif: perubahan audit clinical pathway dinonaktifkan.')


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
    if not boleh_baca_semua_audit_cp(request.user):
        qs = qs.filter(Q(auditor=request.user) | Q(auditor_kedua=request.user))
        if not qs.exists():
            raise PermissionDenied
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
        'boleh_kelola': boleh_kelola_audit_cp(request.user),
        'status_pilihan': [('DRAFT', 'Draf'), ('FINAL', 'Final')],
    }
    return render(request, 'akreditasi/cp_audit_daftar.html', konteks)


@login_required
def cp_audit_baru(request):
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    _tolak_saat_freeze(request.user)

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
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    _tolak_saat_freeze(request.user)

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
    boleh_kelola = boleh_kelola_audit_cp(request.user)
    auditor_kedua = request.user.pk == sampel.auditor_kedua_id
    if not (boleh_baca_semua_audit_cp(request.user)
            or request.user.pk in (sampel.auditor_id, sampel.auditor_kedua_id)):
        raise PermissionDenied
    penilai = request.user if auditor_kedua else sampel.auditor
    terkunci = sampel.status == 'FINAL'
    boleh_edit = (not terkunci) and (boleh_kelola or auditor_kedua)
    boleh_header = boleh_kelola and not terkunci
    galat = []

    if request.method == 'POST':
        _tolak_saat_freeze(request.user)
        if not (boleh_kelola or auditor_kedua):
            raise PermissionDenied
        if terkunci:
            galat.append('Audit sudah final dan terkunci.')
        else:
            galat = _simpan_lembar(request, sampel, penilai, boleh_header)
            if not galat:
                messages.success(request, 'Jawaban tersimpan.')
                return redirect('akreditasi:cp_audit_lembar', pk=sampel.pk)

    kelompok = _kelompok_lembar(sampel, penilai)
    konteks = {
        'sampel': sampel,
        'kelompok': kelompok,
        'butir_total': sum(len(g['butir']) for g in kelompok),
        'butir_terjawab': sum(1 for g in kelompok for b in g['butir'] if b['nilai']),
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
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    _tolak_saat_freeze(request.user)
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
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    _tolak_saat_freeze(request.user)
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




import csv

from django.http import HttpResponse
from django.urls import reverse

from akreditasi.cp_audit_services import (
    butir_per_komponen,
    butir_sampel,
    hasil_audit,
    rekap as hitung_rekap,
    sinkron_inm08,
)
from akreditasi.risiko_models import IndikatorMutu


LABEL_KOMPONEN_REKAP = {
    'K1': 'Asesmen awal dan kriteria masuk',
    'K2': 'Pemeriksaan penunjang',
    'K3': 'Obat: jenis, dosis, formularium',
    'K4': 'Asuhan keperawatan dan SKP',
    'K5': 'Lama hari rawat (LOS)',
    'K6': 'Variansi biaya',
}

LABEL_KATEGORI = {
    'PASIEN': 'Kondisi atau komorbid pasien',
    'TENAGA': 'Tenaga klinis',
    'SISTEM': 'Sistem atau fasilitas RS',
    'ADMIN': 'Administratif atau penjamin',
    'LAIN': 'Lain-lain',
}

DAFTAR_BULAN = [
    (1, 'Januari'), (2, 'Februari'), (3, 'Maret'), (4, 'April'),
    (5, 'Mei'), (6, 'Juni'), (7, 'Juli'), (8, 'Agustus'),
    (9, 'September'), (10, 'Oktober'), (11, 'November'), (12, 'Desember'),
]

STANDAR_CP = {'pengisian': 80, 'pemanfaatan': 100}


def _aman_csv(nilai):
    """Netralkan sel yang berawalan rumus agar tidak dieksekusi pengolah angka."""
    if nilai is None:
        return ''
    teks = nilai if isinstance(nilai, str) else str(nilai)
    if teks[:1] in ('=', '+', '-', '@'):
        return "'" + teks
    return teks


def _bulan_valid(bulan):
    if bulan is None:
        return None
    if 1 <= bulan <= 12:
        return bulan
    return None


@login_required
def cp_audit_rekap(request):
    if not boleh_baca_semua_audit_cp(request.user):
        raise PermissionDenied
    tahun = query_int(request, 'tahun') or timezone.localdate().year
    bulan = _bulan_valid(query_int(request, 'bulan', None))

    hasil = hitung_rekap(tahun, bulan)

    inm08 = IndikatorMutu.objects.filter(
        kode_indikator='INM-08', inm_induk__isnull=True).first()
    target_inm08 = inm08.target_nilai if inm08 is not None else None

    link_risiko = reverse('akreditasi:risiko_input')
    if inm08 is not None:
        if bulan is None:
            link_risiko = '%s?indikator=%s&tahun=%s' % (link_risiko, inm08.pk, tahun)
        else:
            link_risiko = '%s?indikator=%s&bulan=%s&tahun=%s' % (
                link_risiko, inm08.pk, bulan, tahun)

    pareto_tampil = []
    for baris in hasil.get('pareto') or []:
        kode_komponen = baris.get('komponen')
        kode_kategori = baris.get('kategori')
        pareto_tampil.append({
            'komponen': kode_komponen,
            'label_komponen': LABEL_KOMPONEN_REKAP.get(kode_komponen, kode_komponen),
            'kategori': kode_kategori,
            'label_kategori': LABEL_KATEGORI.get(kode_kategori, kode_kategori),
            'jumlah': baris.get('jumlah'),
        })

    konteks = {
        'hasil': hasil,
        'tahun': tahun,
        'bulan': bulan,
        'inm08': inm08,
        'target_inm08': target_inm08,
        'boleh_kelola': boleh_kelola_audit_cp(request.user),
        'link_risiko': link_risiko,
        'label_komponen': LABEL_KOMPONEN_REKAP,
        'label_kategori': LABEL_KATEGORI,
        'pareto_tampil': pareto_tampil,
        'daftar_bulan': DAFTAR_BULAN,
        'standar': STANDAR_CP,
    }
    return render(request, 'akreditasi/cp_audit_rekap.html', konteks)


@login_required
@require_POST
def cp_audit_sinkron(request):
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    _tolak_saat_freeze(request.user)

    try:
        tahun = int(request.POST.get('tahun', ''))
        bulan = int(request.POST.get('bulan', ''))
    except (TypeError, ValueError):
        messages.error(request, 'Tahun dan bulan tidak valid.')
        return redirect(reverse('akreditasi:cp_audit_rekap'))

    if not 1 <= bulan <= 12:
        messages.error(request, 'Tahun dan bulan tidak valid.')
        return redirect(reverse('akreditasi:cp_audit_rekap'))

    try:
        catatan = sinkron_inm08(bulan, tahun, request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        if catatan is None:
            messages.warning(
                request,
                'Tidak ada kasus layak pada periode ini; catatan INM-08 tidak diubah.')
        else:
            messages.success(
                request,
                'INM-08 %s/%s: %s dari %s butir.' % (
                    bulan, tahun,
                    int(catatan.nilai_numerator),
                    int(catatan.nilai_denominator)))

    tujuan = '%s?tahun=%s&bulan=%s' % (
        reverse('akreditasi:cp_audit_rekap'), tahun, bulan)
    return redirect(tujuan)


@login_required
def cp_audit_csv(request):
    if not boleh_baca_semua_audit_cp(request.user):
        raise PermissionDenied
    tahun = query_int(request, 'tahun') or timezone.localdate().year
    bulan = _bulan_valid(query_int(request, 'bulan', None))

    sampel_qs = AuditKepatuhanCP.objects.filter(
        status='FINAL', tanggal_keluar__year=tahun)
    if bulan is not None:
        sampel_qs = sampel_qs.filter(tanggal_keluar__month=bulan)
    sampel_qs = sampel_qs.select_related('jalur').order_by('kode_sampel')

    nama_berkas = 'audit_cp_%s' % tahun
    if bulan is not None:
        nama_berkas += '_%02d' % bulan
    nama_berkas += '.csv'

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="%s"' % nama_berkas
    response.write('\ufeff')

    penulis = csv.writer(response)
    penulis.writerow([
        'kode_sampel', 'jalur', 'tanggal_masuk', 'tanggal_keluar',
        'status_keluar', 'los', 'sesuai', 'berlaku', 'persen_kepatuhan',
        'persen_pengisian', 'k6', 'kategori_variansi',
    ])

    for sampel in sampel_qs:
        hasil = hasil_audit(sampel)

        kategori = set()
        for butir in butir_sampel(sampel):
            if butir.nilai == 'TIDAK' and butir.kategori:
                kategori.add(butir.kategori)
        if hasil.get('k6') == 'TIDAK' and sampel.kategori_variansi_biaya:
            kategori.add(sampel.kategori_variansi_biaya)

        baris = [
            sampel.kode_sampel,
            sampel.jalur.kode if sampel.jalur_id else '',
            sampel.tanggal_masuk.isoformat() if sampel.tanggal_masuk else '',
            sampel.tanggal_keluar.isoformat() if sampel.tanggal_keluar else '',
            sampel.status_keluar,
            hasil.get('los'),
            hasil.get('sesuai'),
            hasil.get('berlaku'),
            hasil.get('persen_kepatuhan'),
            hasil.get('persen_pengisian'),
            hasil.get('k6'),
            ';'.join(sorted(kategori)),
        ]
        penulis.writerow([_aman_csv(sel) for sel in baris])

    return response




@login_required
def cp_audit_jalur(request):
    """Daftar jalur klinis beserta jumlah sampel draf dan final."""
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    daftar = []
    for jalur in JalurKlinis.objects.order_by('kode'):
        daftar.append({
            'jalur': jalur,
            'jumlah_draft': AuditKepatuhanCP.objects.filter(
                jalur=jalur, status='DRAFT').count(),
            'jumlah_final': AuditKepatuhanCP.objects.filter(
                jalur=jalur, status='FINAL').count(),
        })
    return render(request, 'akreditasi/cp_audit_jalur.html', {
        'daftar': daftar,
        'boleh_kelola': True,
    })


@login_required
def cp_audit_jalur_ubah(request, pk):
    """Ubah target LOS, toleransi biaya, dan acuan satu jalur klinis."""
    if not boleh_kelola_audit_cp(request.user):
        raise PermissionDenied
    _tolak_saat_freeze(request.user)
    jalur = get_object_or_404(JalurKlinis, pk=pk)
    jumlah_final = AuditKepatuhanCP.objects.filter(
        jalur=jalur, status='FINAL').count()
    if request.method == 'POST':
        data = {
            'versi_cp': request.POST.get('versi_cp', ''),
            'target_los_hari': request.POST.get('target_los_hari', ''),
            'kode_tarif_acuan': request.POST.get('kode_tarif_acuan', ''),
            'toleransi_biaya_persen': request.POST.get(
                'toleransi_biaya_persen', ''),
            'sumber_acuan': request.POST.get('sumber_acuan', ''),
            'aktif': request.POST.get('aktif') is not None,
            'ditinjau': request.POST.get('ditinjau') is not None,
        }
        try:
            ubah_jalur(jalur, request.user, data)
        except JalurTidakValid as exc:
            return render(request, 'akreditasi/cp_audit_jalur_form.html', {
                'jalur': jalur,
                'isian': data,
                'galat': exc.galat,
                'jumlah_final': jumlah_final,
                'boleh_kelola': True,
            }, status=400)
        messages.success(request, 'Pengaturan jalur tersimpan.')
        return redirect('akreditasi:cp_audit_jalur')
    isian = {
        'versi_cp': jalur.versi_cp or '',
        'target_los_hari': (
            '' if jalur.target_los_hari is None else str(jalur.target_los_hari)),
        'kode_tarif_acuan': jalur.kode_tarif_acuan or '',
        'toleransi_biaya_persen': str(jalur.toleransi_biaya_persen),
        'sumber_acuan': jalur.sumber_acuan or '',
        'aktif': bool(jalur.aktif),
        'ditinjau': jalur.ditinjau_oleh_id is not None,
    }
    return render(request, 'akreditasi/cp_audit_jalur_form.html', {
        'jalur': jalur,
        'isian': isian,
        'galat': [],
        'jumlah_final': jumlah_final,
        'boleh_kelola': True,
    })




@login_required
def cp_audit_cetak(request, pk):
    """Halaman cetak lembar audit satu sampel, tanpa nama pasien."""
    sampel = get_object_or_404(
        AuditKepatuhanCP.objects.select_related('jalur', 'auditor', 'auditor_kedua'),
        pk=pk,
    )
    if not (
        boleh_baca_semua_audit_cp(request.user)
        or request.user.pk in (sampel.auditor_id, sampel.auditor_kedua_id)
    ):
        raise PermissionDenied()

    lampiran = _kelompok_lembar(sampel, sampel.auditor)
    label_kategori = dict(KATEGORI_VARIANSI_CHOICES)
    for kelompok in lampiran:
        for butir in kelompok['butir']:
            butir['kategori_label'] = label_kategori.get(butir['kategori'], '')

    konteks = {
        'sampel': sampel,
        'baris': ringkas_formulir(sampel),
        'hasil': hasil_audit(sampel),
        'lampiran': lampiran,
        'nama_auditor': _nama_penilai(sampel.auditor),
    }
    return render(request, 'akreditasi/cp_audit_cetak.html', konteks)


@login_required
def cp_audit_cetak_kosong(request):
    """Formulir audit CP kosong tanpa data pasien, siap dicetak manual."""
    kode = request.GET.get('jalur', '').strip()
    jalur = get_object_or_404(JalurKlinis, kode=kode) if kode else None

    kunci = Q(jalur__isnull=True)
    if jalur is not None:
        kunci |= Q(jalur=jalur)
    daftar_butir = SubKriteria.objects.filter(aktif=True).filter(kunci).filter(
        komponen__in=KOMPONEN_LEMBAR
    ).order_by('komponen', 'urutan', 'kode')

    per_komponen = {komponen: [] for komponen in KOMPONEN_LEMBAR}
    for sub in daftar_butir:
        if sub.komponen in per_komponen:
            per_komponen[sub.komponen].append(sub)
    kelompok = [
        {
            'komponen': komponen,
            'label': LABEL_KOMPONEN[komponen],
            'butir': per_komponen[komponen],
        }
        for komponen in KOMPONEN_LEMBAR
    ]

    konteks = {
        'jalur': jalur,
        'komponen': [
            {'no': no, 'kode': kode_komponen, 'teks': teks}
            for no, (kode_komponen, teks) in enumerate(KOMPONEN_FORMULIR, start=1)
        ],
        'kelompok': kelompok,
        'kategori_pilihan': KATEGORI_VARIANSI_CHOICES,
        'jalur_pilihan': JalurKlinis.objects.filter(aktif=True).order_by('nama'),
    }
    return render(request, 'akreditasi/cp_audit_cetak_kosong.html', konteks)
