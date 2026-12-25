"""Insiden keselamatan: tenggat lapor dan investigasi, grading, serta rekap IKP dan K3 per unit.

Semua tenggat dihitung saat dibaca. Rekap bersifat agregat, tanpa identitas.
"""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import AuditLog
from akreditasi.proker_akses import kepala_di, unit_dikepalai
from akreditasi.proker_models import RencanaTindakLanjut
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.risiko_models import InsidenKeselamatan

JENIS_BAKU = ('KPC', 'KNC', 'KTC', 'KTD', 'SENTINEL')
BATAS_LAPOR = timedelta(hours=48)
TENGGAT_INVESTIGASI = {
    'BIRU': (7, 'Investigasi sederhana'),
    'HIJAU': (14, 'Investigasi sederhana'),
    'KUNING': (45, 'RCA'),
    'MERAH': (45, 'RCA'),
}
GRADING_PEMICU_RTL = ('KUNING', 'MERAH')


class GradingDitolak(Exception):
    """Grading ditolak; pesan siap ditampilkan kepada pengguna."""


class GradingTidakBerwenang(GradingDitolak, PermissionDenied):
    """Penolakan karena wewenang: menjadi 403 bila tidak ditangkap."""


def ketepatan_lapor(insiden):
    """'TEPAT' bila dilaporkan paling lambat 48 jam sejak diketahui."""
    if insiden.diketahui_at is None:
        return 'TIDAK_DAPAT_DINILAI'
    if insiden.dilaporkan_at - insiden.diketahui_at <= BATAS_LAPOR:
        return 'TEPAT'
    return 'TERLAMBAT'


def status_investigasi_tenggat(insiden, sekarang=None):
    """Batas, keterlambatan, dan jenis investigasi menurut grading."""
    if not insiden.grading or insiden.grading_at is None:
        return {'batas': None, 'terlambat': False, 'jenis': None}
    hari, jenis = TENGGAT_INVESTIGASI[insiden.grading]
    batas = insiden.grading_at + timedelta(days=hari)
    selesai = insiden.investigasi_selesai_at
    if selesai is None and insiden.status_investigasi == 'SELESAI':
        terlambat = False  # data lama tanpa waktu selesai: tidak dapat dinilai
    else:
        terlambat = (selesai or sekarang or timezone.now()) > batas
    return {'batas': batas, 'terlambat': terlambat, 'jenis': jenis}


def ketepatan_investigasi(insiden, sekarang=None):
    """'TIDAK_DAPAT_DINILAI' bila belum di-grading, belum jatuh tempo, atau tanpa waktu selesai."""
    tenggat = status_investigasi_tenggat(insiden, sekarang)
    if tenggat['terlambat']:
        return 'TERLAMBAT'
    if tenggat['batas'] is None or insiden.investigasi_selesai_at is None:
        return 'TIDAK_DAPAT_DINILAI'
    return 'TEPAT'


def berwenang_grading(user, unit):
    """Kepala unit insiden atau kepala unit induknya; tanpa unit tidak ada yang berwenang."""
    return unit is not None and (kepala_di(user, unit) or kepala_di(user, unit.induk_proker))


def unit_berwenang_grading(user, units):
    """Id dari ``units`` yang memenuhi ``berwenang_grading``; satu kueri."""
    kepala = unit_dikepalai(user)
    return set() if kepala is None else {
        u.pk for u in units if kepala in (u.pk, u.induk_proker_id)}


@transaction.atomic
def beri_grading(insiden, grading, user):
    """Tetapkan grading risiko insiden; grading yang sama tidak mengubah apa pun."""
    terkunci = InsidenKeselamatan.objects.select_for_update().get(pk=insiden.pk)
    if not berwenang_grading(user, terkunci.unit):
        raise GradingTidakBerwenang(
            'Hanya kepala unit insiden atau kepala unit induknya yang dapat memberi grading.')
    if grading not in TENGGAT_INVESTIGASI:
        raise GradingDitolak('Pilih grading risiko: Biru, Hijau, Kuning, atau Merah.')
    lama = terkunci.grading
    if grading != lama:
        terkunci.grading = grading
        terkunci.grading_oleh = user
        terkunci.grading_at = timezone.now()
        terkunci.save(update_fields=['grading', 'grading_oleh', 'grading_at', 'updated_at'])
        # Tanpa __str__ insiden: lokasinya teks bebas yang dapat memuat identitas.
        AuditLog.objects.create(
            user=user, aksi='UPDATE', model_name='InsidenKeselamatan',
            object_repr=f'Insiden #{terkunci.pk} ({terkunci.jenis_insiden})'[:250],
            detail=f'Grading risiko: {lama or "(belum ada)"} -> {grading}')
    insiden.grading = terkunci.grading
    insiden.grading_oleh = terkunci.grading_oleh
    insiden.grading_at = terkunci.grading_at


def sebutan_insiden(insiden):
    """Sebutan insiden di layar proker; tanpa lokasi, teks bebas yang dapat memuat identitas."""
    unit = insiden.unit.name if insiden.unit else 'tanpa unit'
    return (f'Insiden {insiden.jenis_insiden} #{insiden.pk}, {unit}, '
            f'{date_format(insiden.tanggal_kejadian, "j F Y")}')


def insiden_pemicu_rtl(unit, tahun):
    """Insiden berpita kuning atau merah dalam cakupan unit pada tahun kejadian."""
    return InsidenKeselamatan.objects.filter(
        unit_id__in=cakupan_ids(unit), tanggal_kejadian__year=tahun,
        grading__in=GRADING_PEMICU_RTL)


def rekap_insiden(unit, tahun, bulan=None):
    """Jumlah insiden per jenis (urutan baku) plus ``K3`` (baca saja dari sdm).

    ``bulan`` (daftar nomor bulan) membatasi rekap pada bulan itu. ``K3`` bernilai None bila modul sdm tidak dapat diimpor.
    """
    S = cakupan_ids(unit)
    dasar = InsidenKeselamatan.objects.filter(unit_id__in=S, tanggal_kejadian__year=tahun)
    if bulan is not None:
        dasar = dasar.filter(tanggal_kejadian__month__in=bulan)
    hasil = {j: dasar.filter(jenis_insiden=j).count() for j in JENIS_BAKU}
    try:
        from sdm.models.k3 import InsidenK3Pegawai
        k3 = InsidenK3Pegawai.objects.filter(unit_kerja_id__in=S, tanggal__year=tahun)
        if bulan is not None:
            k3 = k3.filter(tanggal__month__in=bulan)
        hasil['K3'] = k3.count()
    except ImportError:
        hasil['K3'] = None
    return hasil


def rata_waktu_lapor(unit, tahun):
    """{jam, jumlah, negatif}: rata-rata ``dilaporkan_at - diketahui_at``; cakupan sama dengan rekap.

    Hanya insiden ``JENIS_BAKU`` yang punya kedua waktu. Selisih negatif (salah isi) tidak ikut
    dihitung, hanya dijumlah pada ``negatif``. ``jam`` None bila tidak ada yang dapat dihitung.
    """
    selisih = [
        lapor - tahu for lapor, tahu in InsidenKeselamatan.objects.filter(
            unit_id__in=cakupan_ids(unit), tanggal_kejadian__year=tahun,
            jenis_insiden__in=JENIS_BAKU, diketahui_at__isnull=False,
        ).values_list('dilaporkan_at', 'diketahui_at')]
    sah = [s for s in selisih if s >= timedelta(0)]
    return {
        'jam': sum(sah, timedelta()).total_seconds() / 3600 / len(sah) if sah else None,
        'jumlah': len(sah), 'negatif': len(selisih) - len(sah)}


def id_sudah_rca(pasangan):
    """Id insiden yang RCA-nya dilakukan: ditandai pada insiden, atau punya RTL lengkap.

    ``pasangan`` = [(id insiden, ``rca_dilakukan``)]; satu kueri.
    """
    from akreditasi.proker_services.evaluasi import rtl_lengkap  # impor melingkar
    ditandai = {pk for pk, rca in pasangan if rca}
    rtl = RencanaTindakLanjut.objects.filter(
        insiden_id__in=[pk for pk, rca in pasangan if not rca],
    ).values_list('insiden_id', 'akar_masalah', 'rtl_capa')
    return ditandai | {pk for pk, akar, capa in rtl if rtl_lengkap(akar, capa)}


def rincian_insiden(unit, tahun):
    """Tren bulanan, grading, dan status RCA insiden ``JENIS_BAKU``; cakupan sama dengan rekap.

    ``bulanan`` 12 angka Januari sampai Desember; ``grading`` per pita dengan kunci '' untuk yang
    belum di-grading; RCA wajib menurut ``TENGGAT_INVESTIGASI``, sudah dilakukan menurut
    ``id_sudah_rca``. Dua kueri selain cakupan.
    """
    bulanan = [0] * 12
    grading = dict.fromkeys([*TENGGAT_INVESTIGASI, ''], 0)
    wajib = []
    for pk, tanggal, pita, rca in InsidenKeselamatan.objects.filter(
            unit_id__in=cakupan_ids(unit), tanggal_kejadian__year=tahun,
            jenis_insiden__in=JENIS_BAKU,
    ).values_list('pk', 'tanggal_kejadian', 'grading', 'rca_dilakukan'):
        bulanan[tanggal.month - 1] += 1
        grading[pita] += 1
        if pita and TENGGAT_INVESTIGASI[pita][1] == 'RCA':
            wajib.append((pk, rca))
    return {'bulanan': bulanan, 'grading': grading, 'rca_wajib': len(wajib),
            'rca_dilakukan': len(id_sudah_rca(wajib))}
