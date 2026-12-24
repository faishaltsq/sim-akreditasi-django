"""Evaluasi Tahap 9: lampu per periode, Merah dua bulan berturut-turut, RTL, dan roll-up.

Semua lampu dihitung saat dibaca. Bulan yang dikunci validasi (PERLU_KOREKSI) tidak dinilai
dan dikeluarkan dari jumlah numerator serta denominator periode yang lebih panjang.
"""
import math
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format, number_format

from akreditasi.models import AuditLog
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_akses import bisa_catat
from akreditasi.proker_models import (
    CapaianTahunanManual, ProgramIndikator, ProgramKerja, RencanaTindakLanjut, TargetIndikator,
)
from akreditasi.proker_services import alur
from akreditasi.proker_services.indikator import target_efektif
from akreditasi.proker_services.insiden import insiden_pemicu_rtl, sebutan_insiden
from akreditasi.proker_services.lampu import lampu, persen_pencapaian
from akreditasi.proker_services.perubahan import repr_log
from akreditasi.proker_services.program import tahun_data
from akreditasi.proker_services.struktur import peta_cakupan
from akreditasi.proker_services.validasi import catatan_periode, matriks_validasi, peta_catatan

WARNA = ('HIJAU', 'KUNING', 'MERAH', 'TANPA_DATA')
_PANJANG_PERIODE = {'triwulan': 3, 'semester': 6}
_TAHUN_SAH = range(2000, 2101)
NAMA_LAMPU = {'HIJAU': 'Hijau', 'KUNING': 'Kuning', 'MERAH': 'Merah'}
STATUS_WAJIB_RTL = {
    'BELUM_DIBUAT': 'Belum dibuat', 'BELUM_LENGKAP': 'Belum lengkap', 'LENGKAP': 'Lengkap'}


class RtlDitolak(Exception):
    """Pembuatan RTL ditolak; pesan siap ditampilkan kepada pengguna."""


def _bulan_periode(periode, nomor):
    if periode == 'tahunan':
        return range(1, 13)
    if periode == 'bulanan':
        if nomor in range(1, 13):
            return (nomor,)
    elif periode in _PANJANG_PERIODE:
        panjang = _PANJANG_PERIODE[periode]
        if nomor in range(1, 12 // panjang + 1):
            return range((nomor - 1) * panjang + 1, nomor * panjang + 1)
    raise ValidationError('Periode tidak dikenal.')


class DataEvaluasi:
    """Bahan lampu banyak indikator dan tahun dengan jumlah kueri tetap (F6-R7)."""

    def __init__(self, indikator_list, tahun_list):
        indikator = list(indikator_list)
        self.peta = peta_catatan(indikator, max(tahun_list))
        self.kunci = {t: matriks_validasi(indikator, t, self.peta) for t in tahun_list}
        self.target = {t: {} for t in tahun_list}
        for pk, tahun, triwulan, nilai in TargetIndikator.objects.filter(
                indikator_id__in=self.peta, tahun__in=tahun_list,
        ).values_list('indikator_id', 'tahun', 'triwulan', 'nilai'):
            self.target[tahun][(pk, triwulan)] = nilai


def capaian_bulan(indikator, tahun, bulan_list, data):
    """(capaian ΣN/ΣD atas ``bulan_list``, bulan yang dikunci validasi dan tidak dihitung)."""
    num = den = 0
    bulan_dikunci = []
    for bulan in bulan_list:
        if data.kunci[tahun][(indikator.pk, bulan)] == 'PERLU_KOREKSI':
            bulan_dikunci.append(bulan)
            continue
        catatan = catatan_periode(data.peta, indikator.pk, tahun, bulan)
        if catatan is not None and catatan.nilai_denominator > 0:
            num += catatan.nilai_numerator
            den += catatan.nilai_denominator
    return indikator.capaian_dari(num, den), bulan_dikunci


def evaluasi_periode(indikator, tahun, periode, nomor=None, *, data=None):
    """{capaian, target, persen, lampu, dikunci, bulan_dikunci} satu periode (ΣN/ΣD).

    ``dikunci`` True bila tidak ada angka yang boleh dinilai karena bulannya dikunci.
    ``data`` (DataEvaluasi) dipakai layar yang menilai banyak indikator atau periode.
    """
    bulan_list = _bulan_periode(periode, nomor)
    data = data or DataEvaluasi([indikator], (tahun,))
    capaian, bulan_dikunci = capaian_bulan(indikator, tahun, bulan_list, data)
    target = target_efektif(indikator, tahun, periode, nomor, peta=data.target[tahun])
    persen = persen_pencapaian(
        capaian, None if target is None else float(target), indikator.arah_target)
    return {
        'capaian': capaian, 'target': target, 'persen': persen, 'lampu': lampu(persen),
        'dikunci': capaian is None and bool(bulan_dikunci), 'bulan_dikunci': bulan_dikunci,
    }


def sel_lampu(hasil, tahun, awal, akhir, hari_ini):
    """Isi satu sel lampu (layar Tahap 9 dan laporan triwulan) dari ``evaluasi_periode``.

    Selalu berteks; bulan terkunci, tanpa data, dan belum selesai ditandai.
    """
    bulan_ini = (hari_ini.year, hari_ini.month)
    berjalan = (tahun, awal) <= bulan_ini <= (tahun, akhir)
    sel = {'lampu': '', 'capaian': None, 'catatan': []}
    # Periode gabungan menyebut bulan yang dikeluarkan dari jumlahnya (F6-R5).
    tanpa = []
    if awal != akhir and hasil['bulan_dikunci']:
        dikunci = ', '.join(BULAN_NAMA[b - 1][:3] for b in hasil['bulan_dikunci'])
        tanpa = [f'Tanpa {dikunci} (dikunci)']
    if hasil['dikunci']:
        sel.update(teks='Dikunci untuk koreksi', catatan=tanpa)
        return sel
    if hasil['lampu']:
        # Dibulatkan ke bawah agar tidak tampil "Merah 85,0%" atau "Kuning 100,0%" (F6-R24).
        persen = math.floor(round(hasil['persen'] * 10, 4)) / 10
        angka = number_format(persen, 0 if persen == int(persen) else 1)
        sel.update(lampu=hasil['lampu'].lower(), capaian=hasil['capaian'],
                   teks=f'{NAMA_LAMPU[hasil["lampu"]]} {angka}%')
    elif (tahun, awal) > bulan_ini:
        sel['teks'] = 'Belum berjalan'
    elif hasil['capaian'] is not None:
        sel.update(teks='Tanpa target', capaian=hasil['capaian'])
    else:
        sel['teks'] = 'Tanpa data'
    if berjalan:
        sel['catatan'].append('Bulan berjalan' if awal == akhir else 'Periode berjalan')
    sel['catatan'] += tanpa
    return sel


def capaian_tahunan_massal(indikator_list, tahun):
    """{pk: (nilai, sumber, bulan_dikunci)}; jumlah kueri tetap.

    Angkanya sama dengan lampu tahunan (tanpa bulan PERLU_KOREKSI); angka manual hanya dipakai
    bila tidak ada data bulanan yang dapat dinilai. ``sumber``: 'DATA', 'MANUAL', atau None.
    """
    daftar = list(indikator_list)
    data = DataEvaluasi(daftar, (tahun,))
    manual = dict(CapaianTahunanManual.objects.filter(
        indikator_id__in=data.peta, tahun=tahun).values_list('indikator_id', 'nilai'))
    hasil = {}
    for i in daftar:
        tahunan = evaluasi_periode(i, tahun, 'tahunan', data=data)
        if tahunan['capaian'] is not None:
            nilai, sumber = Decimal(str(tahunan['capaian'])), 'DATA'
        else:
            nilai = manual.get(i.pk)
            sumber = None if nilai is None else 'MANUAL'
        hasil[i.pk] = (nilai, sumber, tahunan['bulan_dikunci'])
    return hasil


def _pasangan_merah(indikator, tahun, data):
    """{bulan kedua: hasil bulan itu} tiap pasangan bulan beruntun Merah yang berakhir di ``tahun``.

    Bulan kedua 1 berpasangan dengan Desember tahun sebelumnya (P9), sehingga ``data`` harus
    memuat tahun itu juga. Bulan yang belum selesai tidak dihitung: angkanya masih bisa berubah.
    """
    hari_ini = timezone.localdate()
    deret = [
        evaluasi_periode(indikator, t, 'bulanan', b, data=data)
        if (t, b) < (hari_ini.year, hari_ini.month) else None
        for t, b in [(tahun - 1, 12)] + [(tahun, b) for b in range(1, 13)]]
    return {
        b: deret[b] for b in range(1, 13)
        if all(h is not None and h['lampu'] == 'MERAH' for h in (deret[b - 1], deret[b]))}


def _data_merah(indikator_list, tahun_list):
    """Bahan pasangan Merah: tiap tahun beserta tahun sebelumnya (untuk Desember)."""
    return DataEvaluasi(indikator_list, sorted({t for n in tahun_list for t in (n - 1, n)}))


def merah_dua_bulan(indikator, tahun):
    """Bulan kedua dari tiap pasangan; 1 berarti Desember tahun sebelumnya dan Januari."""
    return list(_pasangan_merah(indikator, tahun, _data_merah([indikator], (tahun,))))


def _tahun_rtl(program):
    """Tahun yang diperiksa kewajiban RTL-nya: tahun data dan tahun program (F6-R2)."""
    return (tahun_data(program), program.tahun)


def indikator_dinilai_massal(program_ids):
    """{program_id: indikator selain yang ditolak, urut kode}; satu kueri.

    Usulan ikut dinilai, agar penghalang RTL tidak bisa dilewati dengan membiarkan atau
    mengembalikan indikator ke status Usulan.
    """
    hasil = {pk: [] for pk in program_ids}
    for pi in ProgramIndikator.objects.filter(program_id__in=hasil).exclude(
            status_penetapan='DITOLAK').select_related('indikator').order_by(
            'indikator__kode_indikator', 'pk'):
        hasil[pi.program_id].append(pi.indikator)
    return hasil


def indikator_dinilai(program):
    """Indikator program yang dinilai; lihat ``indikator_dinilai_massal``."""
    return indikator_dinilai_massal([program.pk])[program.pk]


def _ada_akar(akar):
    return isinstance(akar, list) and any(isinstance(a, str) and a.strip() for a in akar)


def rtl_lengkap(akar, capa):
    """Akar masalah dan rencana tindak lanjut sudah terisi."""
    return _ada_akar(akar) and bool(capa.strip())


def _keadaan_rtl(program):
    """{kunci pemicu: (status, nomor program lain asalnya, id RTL program ini)} dari RTL unit ini.

    RTL program lain hanya dihitung bila sudah lengkap; yang belum lengkap tidak memenuhi apa pun.
    """
    peringkat = {}  # kunci -> (nilai, status, asal, id); nilai terbesar menang
    for rtl_id, pk, nomor, pemicu, indikator, insiden, tahun, bulan, akar, capa in (
            RencanaTindakLanjut.objects.filter(program__unit_id=program.unit_id).order_by('pk')
            .values_list('pk', 'program_id', 'program__nomor', 'pemicu', 'indikator_id',
                         'insiden_id',
                         'tahun', 'bulan', 'akar_masalah', 'rtl_capa')):
        lengkap = rtl_lengkap(akar, capa)
        sendiri = pk == program.pk
        if not (sendiri or lengkap):
            continue
        # RTL insiden dikenali dari insidennya saja, sesuai constraint uniq_rtl_insiden.
        kunci = (pemicu, insiden) if pemicu == 'INSIDEN_KUNING_MERAH' else (
            pemicu, indikator, tahun, bulan)
        nilai = (lengkap, sendiri)
        if kunci not in peringkat or nilai > peringkat[kunci][0]:
            peringkat[kunci] = (
                nilai, 'LENGKAP' if lengkap else 'BELUM_LENGKAP', None if sendiri else nomor,
                rtl_id if sendiri else None)
    return {kunci: tuple(isi) for kunci, (_, *isi) in peringkat.items()}


def _wajib(keadaan, kunci, **isi):
    status, asal, rtl_id = keadaan.get(kunci, ('BELUM_DIBUAT', None, None))
    return {**isi, 'status': status, 'sudah_ada': status != 'BELUM_DIBUAT', 'program_asal': asal,
            'rtl_id': rtl_id}


def _wajib_merah(program, keadaan):
    indikator = indikator_dinilai(program)
    if not indikator:
        return []
    data = _data_merah(indikator, _tahun_rtl(program))
    hasil = []
    for i in indikator:
        for tahun in _tahun_rtl(program):
            for bulan in _pasangan_merah(i, tahun, data):
                sebelum = (f'{BULAN_NAMA[11]} {tahun - 1}' if bulan == 1
                           else BULAN_NAMA[bulan - 2])
                hasil.append(_wajib(
                    keadaan, ('MERAH_2_BULAN', i.pk, tahun, bulan),
                    pemicu='MERAH_2_BULAN', indikator=i, insiden=None, tahun=tahun, bulan=bulan,
                    nama=f'{i.kode_indikator} - {i.nama_indikator}',
                    alasan=f'Merah pada {sebelum} dan {BULAN_NAMA[bulan - 1]} {tahun}.'))
    return hasil


def daftar_wajib_rtl(program):
    """Pasangan Merah dan insiden pemicu pada tahun data dan tahun program. Hanya membaca.

    ``status``: BELUM_DIBUAT, BELUM_LENGKAP, atau LENGKAP; ``program_asal`` terisi bila
    kewajiban dipenuhi RTL program lain dari unit yang sama, ``rtl_id`` bila RTL-nya milik
    program ini.
    """
    keadaan = _keadaan_rtl(program)
    hasil = _wajib_merah(program, keadaan)
    for tahun in _tahun_rtl(program):
        for insiden in insiden_pemicu_rtl(program.unit, tahun).select_related(
                'unit').order_by('tanggal_kejadian', 'pk'):
            tanggal = insiden.tanggal_kejadian
            hasil.append(_wajib(
                keadaan, ('INSIDEN_KUNING_MERAH', insiden.pk),
                pemicu='INSIDEN_KUNING_MERAH', indikator=None, insiden=insiden, tahun=tahun,
                bulan=tanggal.month,
                nama=sebutan_insiden(insiden),
                alasan=f'Insiden grading {insiden.get_grading_display()} pada '
                       f'{date_format(tanggal, "j F Y")}.'))
    return hasil


def catat_log_rtl(program, rtl, aksi, user, sebutan, rincian=''):
    """Satu pintu jejak audit RTL: pembuatan dari pemicu, manual, dan pengisian."""
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name='RencanaTindakLanjut',
        object_repr=repr_log(f'{program.nomor} - {rtl.get_pemicu_display()}', rtl.pk),
        detail=f'RTL {rtl.get_pemicu_display()} tahun {rtl.tahun} bulan {rtl.bulan or "-"} '
               f'{sebutan} pada program {program.nomor}.' + (f' {rincian}' if rincian else ''))


def _isian_rtl(program, pemicu, indikator, insiden, tahun, bulan):
    """Pastikan pemicunya memang milik program; kembalikan isian awal RTL."""
    if pemicu == 'MERAH_2_BULAN':
        if tahun in _tahun_rtl(program) and indikator in indikator_dinilai(program):
            hasil = _pasangan_merah(
                indikator, tahun, _data_merah([indikator], (tahun,))).get(bulan)
            if hasil is not None:
                return {'capaian': round(hasil['capaian'], 2), 'target': hasil['target']}
        raise RtlDitolak('Indikator ini tidak merah dua bulan berturut-turut pada bulan itu.')
    if insiden is not None:
        kejadian = insiden.tanggal_kejadian.year
        if kejadian not in _tahun_rtl(program) or not insiden_pemicu_rtl(
                program.unit, kejadian).filter(pk=insiden.pk).exists():
            raise RtlDitolak('Insiden ini tidak memicu RTL pada program ini.')
    if indikator is not None and indikator not in indikator_dinilai(program):
        raise RtlDitolak('Indikator bukan bagian dari program ini.')
    return {}


def buat_rtl(program, pemicu, *, indikator=None, insiden=None, bulan=None, tahun=None, user):
    """(rtl, dibuat); idempoten menurut pemicunya. Ditolak bila ``user`` tidak boleh mencatat.

    ``tahun`` wajib untuk Merah 2 bulan (tahun bulan keduanya); untuk insiden tahun dan bulan
    diambil dari tanggal kejadian; untuk manual bawaannya tahun program. RTL manual hanya
    dipakai ulang selama masih kosong, sehingga satu bulan boleh punya beberapa.
    """
    if not bisa_catat(user, program.unit):
        raise RtlDitolak('Anda tidak berwenang mencatat RTL program kerja ini.')
    if tahun is not None and tahun not in _TAHUN_SAH:
        raise RtlDitolak('Tahun tidak sah.')
    if pemicu == 'MERAH_2_BULAN':
        if indikator is None or bulan is None or tahun is None:
            raise RtlDitolak('RTL Merah 2 bulan memerlukan indikator, bulan, dan tahun.')
        kunci = {'indikator': indikator, 'tahun': tahun, 'bulan': bulan}
        lain = {}
    elif pemicu == 'INSIDEN_KUNING_MERAH':
        if insiden is None:
            raise RtlDitolak('RTL insiden memerlukan insiden.')
        kunci = {'insiden': insiden}
        lain = {'tahun': insiden.tanggal_kejadian.year, 'bulan': insiden.tanggal_kejadian.month}
    elif pemicu == 'MANUAL':
        if bulan is not None and bulan not in range(1, 13):
            raise RtlDitolak('Bulan harus 1 sampai 12.')
        kunci = {'indikator': indikator, 'insiden': insiden,
                 'tahun': program.tahun if tahun is None else tahun, 'bulan': bulan}
        lain = {}
    else:
        raise RtlDitolak('Pemicu RTL tidak dikenal.')

    with transaction.atomic():
        # Kunci baris program agar dua klik serentak tidak membuat RTL ganda.
        ProgramKerja.objects.select_for_update().get(pk=program.pk)
        ada = RencanaTindakLanjut.objects.filter(
            program=program, pemicu=pemicu, **kunci).order_by('pk')
        if pemicu == 'MANUAL':
            ada = [r for r in ada if not (_ada_akar(r.akar_masalah) or r.rtl_capa.strip())]
        if ada:
            return ada[0], False
        lain.update(_isian_rtl(program, pemicu, indikator, insiden, kunci.get('tahun'), bulan))
        rtl = RencanaTindakLanjut.objects.create(program=program, pemicu=pemicu, **kunci, **lain)
        catat_log_rtl(program, rtl, 'CREATE', user, 'dibuat')
    return rtl, True


def pemeriksa_merah_tanpa_rtl(program):
    """Penghalang pengajuan RK-UNIT: pasangan bulan Merah tanpa RTL yang lengkap."""
    if program.jenis != 'RK_UNIT':
        return []
    belum_dibuat, belum_lengkap = {}, []
    for w in _wajib_merah(program, _keadaan_rtl(program)):
        kode, bulan = w['indikator'].kode_indikator, BULAN_NAMA[w['bulan'] - 1]
        if w['status'] == 'BELUM_DIBUAT':
            belum_dibuat.setdefault((kode, w['tahun']), []).append(bulan)
        elif w['status'] == 'BELUM_LENGKAP':
            belum_lengkap.append(
                f'RTL {kode} {bulan} {w["tahun"]} belum diisi akar masalah dan rencana '
                'tindak lanjutnya.')
    return [
        f'Indikator {kode} merah dua bulan berturut-turut pada tahun {tahun}; RTL belum dibuat '
        f'untuk bulan {", ".join(bulan)}.'
        for (kode, tahun), bulan in belum_dibuat.items()
    ] + belum_lengkap


def rollup_lampu(program):
    """Lampu tahunan indikator disetujui seluruh program unit turunan aktif pada tahun program.

    Indikator yang dipakai beberapa program dihitung sekali. ``program_tanpa_data`` adalah
    jumlah program turunan yang belum punya satu pun indikator berlampu.
    """
    unit_ids = peta_cakupan([program.unit_id], aktif_saja=True)[program.unit_id]
    program_ids = list(ProgramKerja.objects.filter(
        unit_id__in=unit_ids - {program.unit_id}, tahun=program.tahun,
    ).values_list('pk', flat=True))
    indikator, per_program = {}, {pk: set() for pk in program_ids}
    for pi in ProgramIndikator.objects.filter(
            program_id__in=program_ids, status_penetapan='DISETUJUI').select_related('indikator'):
        indikator[pi.indikator_id] = pi.indikator
        per_program[pi.program_id].add(pi.indikator_id)
    hasil = dict.fromkeys(WARNA, 0)
    warna = {}
    if indikator:
        data = DataEvaluasi(indikator.values(), (program.tahun,))
        for pk, i in indikator.items():
            warna[pk] = evaluasi_periode(
                i, program.tahun, 'tahunan', data=data)['lampu'] or 'TANPA_DATA'
            hasil[warna[pk]] += 1
    hasil['program_tanpa_data'] = sum(
        all(warna[pk] == 'TANPA_DATA' for pk in isi) for isi in per_program.values())
    return hasil


alur.daftarkan_pemeriksa(pemeriksa_merah_tanpa_rtl)
