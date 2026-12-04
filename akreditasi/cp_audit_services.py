"""Layanan penyusunan sampel audit kepatuhan clinical pathway.

Modul ini menyiapkan kerangka populasi, rancangan besar sampel, tarikan acak
deterministik, dan isi awal formulir audit dari data RME. Seluruh fungsi hanya
membaca data, tidak ada penulisan di sini.
"""

from __future__ import annotations

import random
from datetime import date
from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q, QuerySet
from django.utils import timezone

from akreditasi.cp_audit_models import JalurKlinis
from akreditasi.cp_audit_scoring import besar_sampel
from pasien.models import KunjunganPasien

GALAT_BAKU = Decimal("0.05")
KONDISI_DIKELUARKAN = ["APS", "MENINGGAL"]


def kerangka_sampel(jalur: JalurKlinis, dari: date, sampai: date) -> QuerySet:
    """Populasi kunjungan rawat inap yang layak diaudit untuk satu jalur."""
    prefiks = _prefiks_jalur(jalur)
    if not prefiks:
        return KunjunganPasien.objects.none()

    cocok_primer = Q()
    cocok_diagnosa_keluar = Q()
    for satu_prefiks in prefiks:
        cocok_primer |= Q(
            diagnoses__is_primary=True,
            diagnoses__active=True,
            diagnoses__kode__istartswith=satu_prefiks,
        )
        cocok_diagnosa_keluar |= Q(diagnosa_keluar__istartswith=satu_prefiks)

    tanpa_diagnosis_primer = ~Q(diagnoses__is_primary=True, diagnoses__active=True)

    return (
        KunjunganPasien.objects.filter(
            jenis_kunjungan="RANAP",
            tanggal_keluar__date__gte=dari,
            tanggal_keluar__date__lte=sampai,
        )
        .exclude(status="MENINGGAL")
        .exclude(discharge__kondisi_pulang__in=KONDISI_DIKELUARKAN)
        .exclude(audit_kepatuhan_cp__isnull=False)
        .filter(cocok_primer | (tanpa_diagnosis_primer & cocok_diagnosa_keluar))
        .distinct()
    )


def rancang_sampel(
    dari: date, sampai: date, galat: Decimal = GALAT_BAKU
) -> list[dict]:
    """Rancangan besar sampel tiap jalur aktif pada rentang tanggal keluar."""
    hasil = []
    for jalur in JalurKlinis.objects.filter(aktif=True).order_by("kode"):
        populasi = kerangka_sampel(jalur, dari, sampai).count()
        n = 0 if populasi == 0 else besar_sampel(populasi, galat)
        hasil.append({"jalur": jalur, "populasi": populasi, "n": n})
    return hasil


def tarik_acak(kerangka, n: int, benih: int) -> list[int]:
    """Pilih n PK acak deterministik, hasil urut naik."""
    if hasattr(kerangka, "values_list"):
        daftar_pk = list(kerangka.values_list("pk", flat=True))
    else:
        daftar_pk = list(kerangka)

    pk_terurut = sorted({int(pk) for pk in daftar_pk})
    if n <= 0:
        return []
    if n >= len(pk_terurut):
        return pk_terurut
    return sorted(random.Random(benih).sample(pk_terurut, n))


def isi_awal(kunjungan: KunjunganPasien) -> dict:
    """Isi awal formulir audit dari data RME, tanpa menyimpan apa pun."""
    return {
        "no_rm": kunjungan.pasien.no_rm,
        "ruang": _nama_ruang(kunjungan),
        "penjamin": kunjungan.penjamin,
        "dpjp": kunjungan.dpjp,
        "tanggal_masuk": _tanggal_lokal(kunjungan.tanggal_masuk),
        "tanggal_keluar": _tanggal_lokal(kunjungan.tanggal_keluar),
        "status_keluar": _status_keluar(kunjungan),
        "biaya_riil": _biaya_riil(kunjungan),
    }


def _prefiks_jalur(jalur: JalurKlinis) -> list[str]:
    mentah = jalur.icd10_prefix or []
    if isinstance(mentah, str):
        mentah = mentah.split(",")
    return [str(nilai).strip() for nilai in mentah if str(nilai).strip()]


def _nama_ruang(kunjungan: KunjunganPasien) -> str:
    bed = kunjungan.bed
    if bed is not None and bed.ruangan is not None:
        return bed.ruangan.nama
    unit_kerja = kunjungan.unit_kerja
    if unit_kerja is not None:
        return unit_kerja.name
    return ""


def _tanggal_lokal(nilai):
    if nilai is None:
        return None
    if timezone.is_aware(nilai):
        return timezone.localtime(nilai).date()
    return nilai.date()


def _status_keluar(kunjungan: KunjunganPasien) -> str:
    try:
        kondisi_pulang = kunjungan.discharge.kondisi_pulang
    except ObjectDoesNotExist:
        kondisi_pulang = None

    if kunjungan.status == "MENINGGAL" or kondisi_pulang == "MENINGGAL":
        return "MENINGGAL"
    if kunjungan.status == "RUJUK" or kondisi_pulang == "RUJUK":
        return "RUJUK"
    if kondisi_pulang == "APS":
        return "APS"
    return "PULANG"


def _biaya_riil(kunjungan: KunjunganPasien) -> Decimal:
    total = Decimal("0")
    for item in kunjungan.billing.filter(is_void=False):
        total += Decimal(str(item.subtotal))
    return total
