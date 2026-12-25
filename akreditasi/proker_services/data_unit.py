"""Penyegaran data tahunan unit (Tahap 1) dan skema isian manual.

``tahun`` selalu tahun data; semua agregasi memakai ``struktur.cakupan_ids``.
Hanya agregat yang disimpan, tanpa identitas pasien.
"""
import datetime as dt
from collections import Counter

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from akreditasi.proker_models import DataUnitTahunan
from akreditasi.proker_services import survei
from akreditasi.proker_services.evaluasi import capaian_tahunan_massal
from akreditasi.proker_services.insiden import rekap_insiden
from akreditasi.proker_services.kapasitas import (
    kapasitas_bulanan, kapasitas_unit, kunjungan_milik,
)
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.risiko_models import IndikatorMutu, RisikoUnit
from pasien.models import DiagnosisKunjungan

KELOMPOK_DATA = (
    ('profil_produktivitas', 'Data Profil dan Produktivitas Pelayanan (Input & Output Operasional)'),
    ('mutu_keselamatan', 'Data Mutu Layanan dan Keselamatan Pasien'),
    ('sdm', 'Data Sumber Daya Manusia (SDM) Keperawatan & Penunjang'),
    ('sarpras_logistik', 'Data Sarana, Prasarana, Logistik, dan Alat Kesehatan'),
    ('risiko_umpan_balik', 'Data Risiko Unit dan Umpan Balik Pasien/Keluarga'),
)

MANUAL_PER_KELOMPOK = {
    'profil_produktivitas': (
        'ketergantungan_pasien', 'pasien_per_shift', 'rasio_perawat_pasien',
        'pasien_risiko_tinggi', 'alur_masuk_keluar'),
    'mutu_keselamatan': ('kepatuhan_asuhan',),
    'sdm': ('budaya_keselamatan', 'kompetensi_pelatihan', 'absensi_turnover'),
    'sarpras_logistik': (
        'kondisi_alat', 'bmhp_apd_linen', 'fasilitas_mfk', 'obat_high_alert_lasa'),
    'risiko_umpan_balik': (
        'keluhan', 'catatan_rtm_sebelumnya', 'indeks_kepuasan', 'kegagalan_edukasi'),
}

SKEMA_MANUAL = tuple(k for kunci, _ in KELOMPOK_DATA for k in MANUAL_PER_KELOMPOK[kunci])

TINGKAT = ('SANGAT_TINGGI', 'TINGGI', 'SEDANG', 'RENDAH', 'SANGAT_RENDAH')


def _diagnosis_top10(S, tahun):
    """10 diagnosis utama (``is_primary``, aktif) terbanyak pada kunjungan milik cakupan.

    Kunjungan dipilih dengan aturan kepemilikan yang sama dengan volume kapasitas.
    """
    kunjungan = kunjungan_milik(S).filter(tanggal_masuk__year=tahun)
    jumlah, nama = Counter(), {}
    rows = DiagnosisKunjungan.objects.filter(
        kunjungan__in=kunjungan, is_primary=True, active=True,
    ).select_related('icd10').order_by('pk')
    for d in rows:
        kode = d.kode or (d.icd10.kode if d.icd10_id else '')
        if not kode:
            continue
        jumlah[kode] += 1
        nama.setdefault(kode, d.nama)
    urut = sorted(jumlah.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    return [{'kode': k, 'nama': nama[k], 'jumlah': n} for k, n in urut]


def _hitung_sdm(S, Pegawai, PenempatanPegawai):
    hari = timezone.localdate()
    berlaku = PenempatanPegawai.objects.filter(
        Q(tanggal_selesai__isnull=True) | Q(tanggal_selesai__gte=hari),
        unit_kerja_id__in=S, tanggal_mulai__lte=hari,
    ).values('pegawai_id')
    pegawai = Pegawai.objects.filter(
        status='AKTIF', pk__in=berlaku,
    ).select_related('profesi_master', 'jenjang_master')
    per_profesi, per_jenjang, total = Counter(), Counter(), 0
    for p in pegawai:
        total += 1
        per_profesi[(p.profesi_master.nama if p.profesi_master_id else p.profesi) or '-'] += 1
        if p.jenjang_master_id:
            per_jenjang[p.jenjang_master.nama] += 1
    return {'tersedia': True, 'total': total,
            'per_profesi': dict(per_profesi), 'per_jenjang': dict(per_jenjang)}


def _sdm(unit):
    try:
        from sdm.models.pegawai import Pegawai, PenempatanPegawai
    except ImportError:
        return {'tersedia': False}
    return _hitung_sdm(cakupan_ids(unit), Pegawai, PenempatanPegawai)


def _baseline_indikator(S, tahun):
    daftar = list(IndikatorMutu.objects.filter(unit_id__in=S).order_by('kode_indikator'))
    capaian = capaian_tahunan_massal(daftar, tahun)
    return [
        {'kode': i.kode_indikator, 'nama': i.nama_indikator, 'capaian': capaian[i.pk][0],
         **({'manual': True} if capaian[i.pk][1] == 'MANUAL' else {})}
        for i in daftar
    ]


def _risiko_per_level(S):
    hitung = dict.fromkeys(TINGKAT, 0)
    for risiko in RisikoUnit.objects.filter(unit_id__in=S):
        hitung[risiko.risk_level] += 1
    return hitung


def _tanpa_decimal(nilai):
    """Pastikan nilai dapat diserialisasi JSON (Decimal -> float)."""
    if isinstance(nilai, dict):
        return {k: _tanpa_decimal(v) for k, v in nilai.items()}
    if isinstance(nilai, (list, tuple)):
        return [_tanpa_decimal(v) for v in nilai]
    if hasattr(nilai, 'as_tuple'):
        return float(nilai)
    return nilai


def segarkan_data_unit(unit, tahun):
    """Hitung ulang data otomatis unit untuk ``tahun`` (tahun data) dalam satu transaksi."""
    S = cakupan_ids(unit)
    otomatis = {
        'kapasitas': {'tahunan': kapasitas_unit(unit, tahun),
                      'bulanan': kapasitas_bulanan(unit, tahun)},
        'diagnosis_top10': _diagnosis_top10(S, tahun),
        'sdm': _sdm(unit),
        'insiden': rekap_insiden(unit, tahun),
        'baseline_indikator': _baseline_indikator(S, tahun),
        'risiko_per_level': _risiko_per_level(S),
        'survei': survei.ringkasan(S, tahun),
    }
    with transaction.atomic():
        obj, _ = DataUnitTahunan.objects.get_or_create(unit=unit, tahun=tahun)
        obj.otomatis = _tanpa_decimal(otomatis)
        obj.disegarkan_at = timezone.now()
        obj.save(update_fields=['otomatis', 'disegarkan_at'])
    return obj


def simpan_manual(data_unit, isian):
    """Timpa hanya kunci ``SKEMA_MANUAL`` yang dikirim (bukan None); teks kosong mengosongkan.

    Nilai tersimpan dibaca ulang dengan baris terkunci agar simpanan bersamaan tidak hilang.
    """
    with transaction.atomic():
        terkini = DataUnitTahunan.objects.select_for_update().get(pk=data_unit.pk)
        manual = {k: v for k, v in (terkini.manual or {}).items() if k in SKEMA_MANUAL}
        manual.update({
            k: str(isian[k]).strip() for k in SKEMA_MANUAL if isian.get(k) is not None
        })
        terkini.manual = manual
        terkini.save(update_fields=['manual'])
    data_unit.manual = manual


def ambil_data_unit(unit, tahun):
    """Data tahunan unit bila ada; tidak membuat baris."""
    return DataUnitTahunan.objects.filter(unit=unit, tahun=tahun).first()
