"""Tahap 10: skor kinerja unit (indikator, kegiatan, insiden, UANG) dan rerata turunannya.

Dihitung saat dibaca, tidak disimpan, dan selalu massal: satu program adalah perhitungan massal
berisi satu program, sehingga skor di layar unit dan di rerata induknya tidak bisa berbeda.
Tahun yang dinilai adalah tahun program. Komponen tanpa data bernilai None (bukan 0) dan
bobotnya dibagikan ke komponen lain.
"""
import datetime as dt

from django.utils import timezone

from akreditasi.models import UnitKerja
from akreditasi.proker_models import KegiatanProker, PelaksanaanKegiatan, ProgramKerja
from akreditasi.proker_services.evaluasi import (
    DataEvaluasi, evaluasi_periode, indikator_dinilai_massal,
)
from akreditasi.proker_services.insiden import (
    JENIS_BAKU, ketepatan_investigasi, ketepatan_lapor,
)
from akreditasi.proker_services.pelaksanaan import STATUS_BISA_DICATAT, status_uang
from akreditasi.proker_services.struktur import peta_cakupan
from akreditasi.risiko_models import InsidenKeselamatan

BOBOT = {'indikator': 40, 'kegiatan': 30, 'insiden': 15, 'uang': 15}


def kategori(skor: float) -> str:
    """BURUK (merah) sampai 50, BAIK (hijau) sampai 85, selebihnya SANGAT_BAIK (biru)."""
    if skor <= 50:
        return 'BURUK'
    return 'BAIK' if skor <= 85 else 'SANGAT_BAIK'


def _rerata(nilai):
    nilai = [n for n in nilai if n is not None]
    return sum(nilai) / len(nilai) if nilai else None


def _persen(bagian, total):
    return bagian * 100 / total if total else None


def _komponen(nilai, alasan, **angka):
    return {'nilai': nilai, 'alasan': alasan if nilai is None else '', **angka}


def _indikator(programs):
    """Rerata pencapaian tahunan (paling tinggi 100), sama dengan lampu Tahap 9."""
    daftar = indikator_dinilai_massal([p.pk for p in programs])
    semua = {i.pk: i for isi in daftar.values() for i in isi}
    data = DataEvaluasi(semua.values(), sorted({p.tahun for p in programs})) if semua else None
    hasil = {}
    for p in programs:
        persen = [
            evaluasi_periode(i, p.tahun, 'tahunan', data=data)['persen'] for i in daftar[p.pk]]
        dinilai = [min(100.0, n) for n in persen if n is not None]
        hasil[p.pk] = _komponen(
            _rerata(dinilai),
            'Belum ada indikator dengan capaian yang dapat dinilai.' if persen
            else 'Program ini belum punya indikator.',
            dinilai=len(dinilai), total=len(persen))
    return hasil


def _pelaksanaan(programs, hari_ini):
    """(komponen kegiatan, komponen uang) per program; jumlah kueri tetap."""
    ids = [p.pk for p in programs]
    jadwal = {pk: {} for pk in ids}  # program -> {kegiatan: bulan terjadwal}
    for pk, program_id, bulan in KegiatanProker.objects.filter(program_id__in=ids).values_list(
            'pk', 'program_id', 'jadwal_bulan'):
        jadwal[program_id][pk] = bulan if isinstance(bulan, list) else []
    catatan = {pk: [] for pk in ids}
    for p in PelaksanaanKegiatan.objects.filter(kegiatan__program_id__in=ids).select_related(
            'kegiatan').prefetch_related('bukti'):
        catatan[p.kegiatan.program_id].append(p)

    batas = (hari_ini.year, hari_ini.month)  # bulan berjalan belum dihitung lewat
    kegiatan, uang = {}, {}
    for program in programs:
        lewat = {
            (pk, b) for pk, bulan in jadwal[program.pk].items() for b in bulan
            if (program.tahun, b) < batas}
        dilakukan = [p for p in catatan[program.pk] if p.status == 'DILAKUKAN']
        selesai = sum((p.kegiatan_id, p.bulan) in lewat for p in dilakukan)
        # Pelaksanaan belum bisa dicatat, jadi 0 di sini bukan ukuran kinerja.
        belum_bisa = (
            program.status not in STATUS_BISA_DICATAT and not catatan[program.pk])
        kegiatan[program.pk] = _komponen(
            None if belum_bisa else _persen(selesai, len(lewat)),
            'Program belum disetujui; pelaksanaan belum dapat dicatat.' if belum_bisa
            else 'Belum ada kegiatan terjadwal pada bulan yang sudah lewat.',
            dilakukan=selesai, terjadwal=len(lewat))
        lengkap = sum(status_uang(p)['lengkap'] for p in dilakukan)
        uang[program.pk] = _komponen(
            _persen(lengkap, len(dilakukan)), 'Belum ada kegiatan yang dicatat dilakukan.',
            lengkap=lengkap, total=len(dilakukan))
    return kegiatan, uang


def _insiden(pasangan, hari_ini):
    """{(unit_id, tahun): komponen} atas insiden unit beserta turunannya."""
    cakupan = peta_cakupan({unit_id for unit_id, _ in pasangan})
    # Tenggat investigasi yang jatuh pada ``hari_ini`` baru dihitung terlambat esoknya.
    sekarang = timezone.make_aware(dt.datetime.combine(hari_ini, dt.time.min))
    per_unit = {}
    for i in InsidenKeselamatan.objects.filter(
            unit_id__in=set().union(*cakupan.values()), jenis_insiden__in=JENIS_BAKU,
            tanggal_kejadian__year__in={tahun for _, tahun in pasangan}):
        per_unit.setdefault((i.unit_id, i.tanggal_kejadian.year), []).append(
            (ketepatan_lapor(i), ketepatan_investigasi(i, sekarang)))

    hasil = {}
    for unit_id, tahun in pasangan:
        isi = [n for u in cakupan[unit_id] for n in per_unit.get((u, tahun), ())]
        angka = {'total': len(isi)}
        sisi = []
        for nama, nilai in (('lapor', [n[0] for n in isi]), ('investigasi', [n[1] for n in isi])):
            tepat = nilai.count('TEPAT')
            dinilai = tepat + nilai.count('TERLAMBAT')
            angka[f'{nama}_tepat'], angka[f'{nama}_dinilai'] = tepat, dinilai
            sisi.append(_persen(tepat, dinilai))
        hasil[(unit_id, tahun)] = _komponen(
            _rerata(sisi),
            'Belum ada insiden yang ketepatannya dapat dinilai.' if isi
            else 'Tidak ada insiden tercatat pada tahun ini.',
            **angka)
    return hasil


def _gabung(komponen):
    """Skor berbobot; komponen None dikeluarkan dan bobot sisanya dinormalkan ke 100."""
    # Disalin: program seunit memakai hasil insiden yang sama, dan nilainya dibulatkan di sini.
    komponen = {k: dict(v) for k, v in komponen.items()}
    ada = {k: BOBOT[k] for k, v in komponen.items() if v['nilai'] is not None}
    total = sum(ada.values())
    skor = round(sum(komponen[k]['nilai'] * b for k, b in ada.items()) / total, 1) if ada else None
    for isi in komponen.values():
        if isi['nilai'] is not None:
            isi['nilai'] = round(isi['nilai'], 1)
    return {
        'skor': skor,
        'kategori': None if skor is None else kategori(skor),
        'komponen': komponen,
        'bobot_terpakai': {k: b * 100 / total for k, b in ada.items()},
    }


def skor_massal(programs, hari_ini=None):
    """{program_id: hasil ``skor_kinerja``} dengan jumlah kueri tetap."""
    programs = list(programs)
    if not programs:
        return {}
    hari_ini = hari_ini or timezone.localdate()
    indikator = _indikator(programs)
    kegiatan, uang = _pelaksanaan(programs, hari_ini)
    insiden = _insiden({(p.unit_id, p.tahun) for p in programs}, hari_ini)
    return {
        p.pk: _gabung({
            'indikator': indikator[p.pk], 'kegiatan': kegiatan[p.pk],
            'insiden': insiden[(p.unit_id, p.tahun)], 'uang': uang[p.pk],
        }) for p in programs}


def skor_kinerja(program, hari_ini=None) -> dict:
    """{'skor', 'kategori', 'komponen', 'bobot_terpakai'} satu program.

    Tiap komponen: ``nilai`` (0-100 atau None), ``alasan`` bila None, dan angka pembentuknya.
    ``skor`` satu desimal; kategori ditentukan dari angka yang sama.
    """
    return skor_massal([program], hari_ini)[program.pk]


def komp_indikator(program):
    return _indikator([program])[program.pk]['nilai']


def komp_kegiatan(program, hari_ini=None):
    return _pelaksanaan([program], hari_ini or timezone.localdate())[0][program.pk]['nilai']


def komp_insiden(unit, tahun, hari_ini=None):
    hasil = _insiden({(unit.pk, tahun)}, hari_ini or timezone.localdate())
    return hasil[(unit.pk, tahun)]['nilai']


def komp_uang(program):
    return _pelaksanaan([program], timezone.localdate())[1][program.pk]['nilai']


def skor_rollup(program, hari_ini=None) -> dict:
    """Rerata skor unit aktif di bawah unit program pada tahun yang sama.

    Tiap unit dihitung sekali (rerata programnya bila lebih dari satu); unit tanpa skor tidak
    ikut rerata, tetapi jumlahnya disebut (``tanpa_program``, ``tanpa_skor``).
    """
    cakupan = peta_cakupan([program.unit_id])[program.unit_id] - {program.unit_id}
    programs = list(ProgramKerja.objects.filter(unit_id__in=cakupan, tahun=program.tahun))
    berprogram = {p.unit_id for p in programs}
    # Ruang organisasi tanpa jenjang perencanaan tidak diharapkan punya program.
    units = [
        u for u in UnitKerja.objects.filter(pk__in=cakupan, is_active=True).order_by('code')
        if u.jenjang_proker is not None or u.pk in berprogram]
    skor = skor_massal(programs, hari_ini)
    per_unit = []
    for unit in units:
        nilai = _rerata(skor[p.pk]['skor'] for p in programs if p.unit_id == unit.pk)
        nilai = None if nilai is None else round(nilai, 1)
        per_unit.append({
            'unit': unit, 'skor': nilai,
            'kategori': None if nilai is None else kategori(nilai)})
    rerata = _rerata(u['skor'] for u in per_unit)
    rerata = None if rerata is None else round(rerata, 1)
    berskor = sum(u['skor'] is not None for u in per_unit)
    tanpa_program = sum(u['unit'].pk not in berprogram for u in per_unit)
    return {
        'skor': rerata,
        'kategori': None if rerata is None else kategori(rerata),
        'jumlah_unit': len(per_unit),
        'berskor': berskor,
        'tanpa_program': tanpa_program,
        'tanpa_skor': len(per_unit) - berskor - tanpa_program,
        'per_unit': per_unit,
    }
