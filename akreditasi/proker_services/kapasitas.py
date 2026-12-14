"""Metrik kapasitas rawat inap per unit: TT, BOR, AvLOS, TOI, BTO, volume kunjungan.

Atribusi kunjungan RANAP ke unit (satu kunjungan paling banyak satu unit):
(a) bed terisi dan ``bed.ruangan.unit_kerja`` di cakupan unit; atau
(b) bed kosong (pasien sudah pulang, dirujuk, atau meninggal) dan ``unit_kerja`` di cakupan.
Kunjungan BATAL dikecualikan.

Keterbatasan yang diketahui: pasien yang masuk lewat IGD (``admit_to_ranap``) tetap
berstempel unit IGD setelah pulang, sehingga tidak terhitung di bangsal tujuannya.
"""
import calendar
import datetime as dt

from django.db.models import Q
from django.utils import timezone

from akreditasi.proker_services.struktur import cakupan_ids
from pasien.models import Bed, DischargeRecord, KunjunganPasien, Ruangan

PITA_DEPKES = {'bor': (60, 85), 'avlos': (6, 9), 'toi': (1, 3), 'bto': (40, 50)}
JENIS_RANAP = ('RANAP', 'ICU')
ALASAN_TT = 'Tidak ada tempat tidur aktif'
ALASAN_D = 'Tidak ada pasien keluar pada periode ini'


def di_luar_pita(metrik, nilai, bulanan=False):
    """True bila nilai di luar pita Depkes; None bila tidak dapat dinilai."""
    if nilai is None or (metrik == 'bto' and bulanan):
        return None
    rendah, tinggi = PITA_DEPKES[metrik]
    return nilai < rendah or nilai > tinggi


def _periode(tahun, bulan):
    if bulan is None:
        return dt.date(tahun, 1, 1), dt.date(tahun, 12, 31)
    return dt.date(tahun, bulan, 1), dt.date(tahun, bulan, calendar.monthrange(tahun, bulan)[1])


def _aware(tanggal):
    return timezone.make_aware(dt.datetime.combine(tanggal, dt.time.min))


def _nilai(angka, alasan=''):
    if angka is None:
        return {'nilai': None, 'alasan': alasan}
    return {'nilai': round(angka, 2), 'alasan': ''}


def _lokal(waktu):
    return timezone.localtime(waktu).date()


def _atribusi(S):
    return Q(bed__ruangan__unit_kerja_id__in=S) | Q(bed__isnull=True, unit_kerja_id__in=S)


def kunjungan_milik(S):
    """Kunjungan (semua jenis, bukan BATAL) milik cakupan unit ``S``.

    Dipakai untuk volume kunjungan dan agregat diagnosis: unit kunjungan di ``S``,
    atau bila unit kosong, unit ruangan bed-nya di ``S``.
    """
    return KunjunganPasien.objects.exclude(status='BATAL').filter(
        Q(unit_kerja_id__in=S) | Q(unit_kerja__isnull=True, bed__ruangan__unit_kerja_id__in=S)
    )


def _hari_pasien(kunjungan, keluar, awal, akhir):
    """Jumlah tengah malam pasien ini yang jatuh di [awal, akhir]."""
    masuk = _lokal(kunjungan.tanggal_masuk)
    if keluar is None:
        terakhir = akhir
    else:
        tgl_keluar = _lokal(keluar)
        terakhir = masuk if tgl_keluar <= masuk else tgl_keluar - dt.timedelta(days=1)
    batas_awal, batas_akhir = max(masuk, awal), min(terakhir, akhir)
    return max(0, (batas_akhir - batas_awal).days + 1)


def kapasitas_unit(unit, tahun, bulan=None):
    awal, akhir_penuh = _periode(tahun, bulan)
    hari_ini = timezone.localdate()
    belum_mulai = awal > hari_ini
    # Periode efektif: dari awal sampai min(akhir periode, hari ini), kedua ujung inklusif.
    akhir = akhir_penuh if belum_mulai else min(akhir_penuh, hari_ini)
    hari = 0 if belum_mulai else (akhir - awal).days + 1
    akhir_hp = akhir
    S = cakupan_ids(unit)

    tt = Bed.objects.filter(
        ruangan__jenis__in=JENIS_RANAP, ruangan__unit_kerja_id__in=S,
    ).exclude(status='TIDAK_AKTIF').count()
    belum = list(
        Ruangan.objects.filter(jenis__in=JENIS_RANAP, unit_kerja__isnull=True)
        .order_by('kode').values_list('kode', flat=True)
    )

    ranap = KunjunganPasien.objects.filter(jenis_kunjungan='RANAP').exclude(status='BATAL')
    ranap = ranap.filter(_atribusi(S))
    batas_atas = _aware(akhir + dt.timedelta(days=1))
    discharge_di = {
        d.kunjungan_id: d.tanggal_discharge
        for d in DischargeRecord.objects.filter(kunjungan__in=ranap)
    }

    hp = tanpa_keluar = 0
    if not belum_mulai:
        for k in ranap.filter(tanggal_masuk__lt=batas_atas):
            keluar = discharge_di.get(k.pk) or k.tanggal_keluar
            if keluar is None and k.status != 'RANAP':
                # Tanggal keluar tidak diketahui (mis. rujuk tanpa discharge): jangan dihitung.
                if _lokal(k.tanggal_masuk) <= akhir_hp:
                    tanpa_keluar += 1
                continue
            if keluar is not None and _lokal(keluar) < awal:
                continue
            hp += _hari_pasien(k, keluar, awal, akhir_hp)

    d = ld = 0
    for rec in DischargeRecord.objects.filter(
        kunjungan__in=ranap, tanggal_discharge__gte=_aware(awal), tanggal_discharge__lt=batas_atas,
    ).select_related('kunjungan'):
        d += 1
        ld += max(1, (_lokal(rec.tanggal_discharge) - _lokal(rec.kunjungan.tanggal_masuk)).days)

    volume = kunjungan_milik(S).filter(
        tanggal_masuk__gte=_aware(awal), tanggal_masuk__lt=batas_atas,
    ).count()

    if belum_mulai:
        bor = avlos = toi = bto = _nilai(None, 'Periode belum berjalan')
    elif tt == 0:
        bor = avlos = toi = bto = _nilai(None, ALASAN_TT)
    else:
        bor = _nilai(hp / (tt * hari) * 100)
        if d == 0:
            avlos = toi = bto = _nilai(None, ALASAN_D)
        else:
            avlos = _nilai(ld / d)
            toi = _nilai((tt * hari - hp) / d)
            bto = _nilai(d / tt)
    return {
        'tt': tt, 'hari': hari, 'hp': hp, 'd': d, 'ld': ld,
        'bor': bor, 'avlos': avlos, 'toi': toi, 'bto': bto,
        'volume_kunjungan': volume, 'tanpa_tanggal_keluar': tanpa_keluar,
        'sampai': None if belum_mulai else akhir.isoformat(),
        'ruangan_belum_dipetakan': [f'Ruangan belum dipetakan: {k}' for k in belum],
    }


def kapasitas_bulanan(unit, tahun):
    return [kapasitas_unit(unit, tahun, bulan) for bulan in range(1, 13)]
