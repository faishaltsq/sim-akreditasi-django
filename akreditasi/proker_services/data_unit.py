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

SKEMA_MANUAL = (
    'ketergantungan_pasien', 'pasien_per_shift', 'rasio_perawat_pasien', 'kondisi_alat',
    'bmhp_apd_linen', 'fasilitas_mfk', 'budaya_keselamatan', 'keluhan',
    'catatan_rtm_sebelumnya',
)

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
    return [
        {'kode': i.kode_indikator, 'nama': i.nama_indikator,
         'capaian': i.agregat_capaian(tahun)['capaian']}
        for i in IndikatorMutu.objects.filter(unit_id__in=S).order_by('kode_indikator')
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
        'survei': {},
    }
    with transaction.atomic():
        obj, _ = DataUnitTahunan.objects.get_or_create(unit=unit, tahun=tahun)
        obj.otomatis = _tanpa_decimal(otomatis)
        obj.disegarkan_at = timezone.now()
        obj.save(update_fields=['otomatis', 'disegarkan_at'])
    return obj


def simpan_manual(data_unit, isian):
    """Simpan hanya kunci ``SKEMA_MANUAL`` dengan nilai teks ter-strip."""
    data_unit.manual = {
        k: str(isian[k]).strip() for k in SKEMA_MANUAL if k in isian and isian[k] is not None
    }
    data_unit.save(update_fields=['manual'])


def ambil_data_unit(unit, tahun):
    """Data tahunan unit bila ada; tidak membuat baris."""
    return DataUnitTahunan.objects.filter(unit=unit, tahun=tahun).first()
