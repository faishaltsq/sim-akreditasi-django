"""Evaluasi Tahap 9: lampu per periode, Merah dua bulan berturut-turut, RTL, dan roll-up.

Semua lampu dihitung saat dibaca. Bulan yang dikunci validasi (PERLU_KOREKSI) tidak dinilai
dan dikeluarkan dari jumlah numerator serta denominator periode yang lebih panjang.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.formats import date_format

from akreditasi.models import AuditLog
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import (
    ProgramIndikator, ProgramKerja, RencanaTindakLanjut, TargetIndikator,
)
from akreditasi.proker_services import alur
from akreditasi.proker_services.indikator import indikator_disetujui, target_efektif
from akreditasi.proker_services.insiden import insiden_pemicu_rtl
from akreditasi.proker_services.lampu import lampu, persen_pencapaian
from akreditasi.proker_services.program import tahun_data
from akreditasi.proker_services.struktur import turunan_ids
from akreditasi.proker_services.validasi import catatan_periode, matriks_validasi, peta_catatan

WARNA = ('HIJAU', 'KUNING', 'MERAH', 'TANPA_DATA')
_PANJANG_PERIODE = {'triwulan': 3, 'semester': 6}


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


def evaluasi_periode(indikator, tahun, periode, nomor=None, *, data=None):
    """{capaian, target, persen, lampu, dikunci, bulan_dikunci} satu periode (ΣN/ΣD).

    ``dikunci`` True bila tidak ada angka yang boleh dinilai karena bulannya dikunci.
    ``data`` (DataEvaluasi) dipakai layar yang menilai banyak indikator atau periode.
    """
    bulan_list = _bulan_periode(periode, nomor)
    data = data or DataEvaluasi([indikator], (tahun,))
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
    capaian = indikator.capaian_dari(num, den)
    target = target_efektif(indikator, tahun, periode, nomor, peta=data.target[tahun])
    persen = persen_pencapaian(
        capaian, None if target is None else float(target), indikator.arah_target)
    return {
        'capaian': capaian, 'target': target, 'persen': persen, 'lampu': lampu(persen),
        'dikunci': capaian is None and bool(bulan_dikunci), 'bulan_dikunci': bulan_dikunci,
    }


def _pasangan_merah(indikator, tahun, data):
    """{bulan kedua: hasil bulan itu} tiap pasangan bulan beruntun Merah dalam satu tahun."""
    hasil = {b: evaluasi_periode(indikator, tahun, 'bulanan', b, data=data) for b in range(1, 13)}
    return {
        b: hasil[b] for b in range(2, 13)
        if hasil[b - 1]['lampu'] == hasil[b]['lampu'] == 'MERAH'}


def merah_dua_bulan(indikator, tahun, *, data=None):
    """Bulan kedua dari tiap pasangan; Desember dan Januari tahun berikutnya bukan pasangan."""
    data = data or DataEvaluasi([indikator], (tahun,))
    return list(_pasangan_merah(indikator, tahun, data))


def _tahun_rtl(program):
    """Tahun yang diperiksa kewajiban RTL-nya: tahun data dan tahun program (F6-R2)."""
    return (tahun_data(program), program.tahun)


def _rtl_ada(program):
    return set(program.rtl.values_list('pemicu', 'indikator_id', 'insiden_id', 'tahun', 'bulan'))


def _wajib_merah(program, ada):
    indikator = [pi.indikator for pi in indikator_disetujui(program).order_by(
        'indikator__kode_indikator', 'pk')]
    if not indikator:
        return []
    data = DataEvaluasi(indikator, _tahun_rtl(program))
    hasil = []
    for i in indikator:
        for tahun in _tahun_rtl(program):
            for bulan in _pasangan_merah(i, tahun, data):
                hasil.append({
                    'pemicu': 'MERAH_2_BULAN', 'indikator': i, 'insiden': None,
                    'tahun': tahun, 'bulan': bulan,
                    'sudah_ada': ('MERAH_2_BULAN', i.pk, None, tahun, bulan) in ada,
                    'nama': f'{i.kode_indikator} - {i.nama_indikator}',
                    'alasan': f'Merah pada {BULAN_NAMA[bulan - 2]} dan '
                              f'{BULAN_NAMA[bulan - 1]} {tahun}.',
                })
    return hasil


def daftar_wajib_rtl(program):
    """Pasangan Merah dan insiden pemicu pada tahun data dan tahun program. Hanya membaca."""
    ada = _rtl_ada(program)
    hasil = _wajib_merah(program, ada)
    # RTL insiden dikenali dari insidennya saja, sesuai constraint uniq_rtl_insiden.
    insiden_ada = {baris[2] for baris in ada if baris[0] == 'INSIDEN_KUNING_MERAH'}
    for tahun in _tahun_rtl(program):
        for insiden in insiden_pemicu_rtl(program.unit, tahun).order_by('tanggal_kejadian', 'pk'):
            tanggal = insiden.tanggal_kejadian
            hasil.append({
                'pemicu': 'INSIDEN_KUNING_MERAH', 'indikator': None, 'insiden': insiden,
                'tahun': tahun, 'bulan': tanggal.month, 'sudah_ada': insiden.pk in insiden_ada,
                'nama': f'Insiden {insiden.jenis_insiden} di {insiden.lokasi_kejadian}',
                'alasan': f'Insiden grading {insiden.get_grading_display()} pada '
                          f'{date_format(tanggal, "j F Y")}.',
            })
    return hasil


def _isian_rtl(program, pemicu, indikator, insiden, tahun, bulan):
    """Pastikan pemicunya memang milik program; kembalikan isian awal RTL."""
    if pemicu == 'MERAH_2_BULAN':
        if (tahun in _tahun_rtl(program)
                and indikator_disetujui(program).filter(indikator=indikator).exists()):
            hasil = _pasangan_merah(
                indikator, tahun, DataEvaluasi([indikator], (tahun,))).get(bulan)
            if hasil is not None:
                return {'capaian': round(hasil['capaian'], 2), 'target': hasil['target']}
        raise RtlDitolak('Indikator ini tidak merah dua bulan berturut-turut pada bulan itu.')
    if insiden is not None:
        kejadian = insiden.tanggal_kejadian.year
        if kejadian not in _tahun_rtl(program) or not insiden_pemicu_rtl(
                program.unit, kejadian).filter(pk=insiden.pk).exists():
            raise RtlDitolak('Insiden ini tidak memicu RTL pada program ini.')
    if indikator is not None and not program.indikator.exclude(
            status_penetapan='DITOLAK').filter(indikator=indikator).exists():
        raise RtlDitolak('Indikator bukan bagian dari program ini.')
    return {}


def buat_rtl(program, pemicu, *, indikator=None, insiden=None, bulan=None, tahun=None, user):
    """(rtl, dibuat); idempoten menurut pemicunya. Wewenang pengguna diperiksa pemanggil.

    ``tahun`` wajib untuk Merah 2 bulan (tahun bulan merahnya); untuk insiden tahun dan bulan
    diambil dari tanggal kejadian; untuk manual bawaannya tahun program.
    """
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
                 'tahun': tahun or program.tahun, 'bulan': bulan}
        lain = {}
    else:
        raise RtlDitolak('Pemicu RTL tidak dikenal.')

    with transaction.atomic():
        # Kunci baris program agar dua klik serentak tidak membuat RTL ganda.
        ProgramKerja.objects.select_for_update().get(pk=program.pk)
        ada = RencanaTindakLanjut.objects.filter(program=program, pemicu=pemicu, **kunci).first()
        if ada is not None:
            return ada, False
        lain.update(_isian_rtl(program, pemicu, indikator, insiden, kunci.get('tahun'), bulan))
        rtl, dibuat = RencanaTindakLanjut.objects.get_or_create(
            program=program, pemicu=pemicu, **kunci, defaults=lain)
        AuditLog.objects.create(
            user=user, aksi='CREATE', model_name='RencanaTindakLanjut',
            object_repr=f'{program.nomor} - {rtl.get_pemicu_display()}'[:250],
            detail=f'RTL {rtl.get_pemicu_display()} tahun {rtl.tahun} bulan {rtl.bulan or "-"} '
                   f'dibuat pada program {program.nomor}.')
    return rtl, dibuat


def pemeriksa_merah_tanpa_rtl(program):
    """Penghalang pengajuan RK-UNIT: pasangan bulan Merah yang belum punya RTL."""
    if program.jenis != 'RK_UNIT':
        return []
    kurang = {}
    for w in _wajib_merah(program, _rtl_ada(program)):
        if not w['sudah_ada']:
            kurang.setdefault((w['indikator'].kode_indikator, w['tahun']), []).append(
                BULAN_NAMA[w['bulan'] - 1])
    return [
        f'Indikator {kode} merah dua bulan berturut-turut pada tahun {tahun}; RTL belum dibuat '
        f'untuk bulan {", ".join(bulan)}.'
        for (kode, tahun), bulan in kurang.items()
    ]


def rollup_lampu(program):
    """Lampu tahunan indikator disetujui seluruh program turunan pada tahun program.

    Indikator yang dipakai beberapa program dihitung sekali. ``program_tanpa_data`` adalah
    jumlah program turunan yang belum punya satu pun indikator berlampu.
    """
    program_ids = list(ProgramKerja.objects.filter(
        unit_id__in=turunan_ids(program.unit) - {program.unit_id}, tahun=program.tahun,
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
