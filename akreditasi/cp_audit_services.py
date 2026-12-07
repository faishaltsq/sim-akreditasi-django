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


from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from akreditasi.cp_audit_models import (
    AuditJawaban,
    AuditKepatuhanCP,
    KATEGORI_VARIANSI_CHOICES,
    SubKriteria,
)
from akreditasi.cp_audit_scoring import (
    Butir,
    arah_variansi,
    nilai_biaya,
    nilai_los,
    ringkas_kasus,
    variansi_biaya_persen,
)
from akreditasi.models import AuditLog


#: Role yang boleh menulis audit CP (temuan audit #4). ``KEPALA_UNIT`` tidak
#: termasuk: role itu unit-scoped di modul lain, sedangkan audit CP membuka
#: nomor RM dan DPJP seluruh rumah sakit. Memakai ``_is_manager`` dari modul
#: indikator akan memberinya wewenang lintas unit tanpa dasar data.
ROLE_KELOLA_AUDIT_CP = ('SUPER_ADMIN', 'ADMIN_RS', 'KOORDINATOR_POKJA')
#: Role yang boleh membaca seluruh sampel; ASESOR ikut membaca, tidak menulis.
ROLE_BACA_SEMUA_AUDIT_CP = ROLE_KELOLA_AUDIT_CP + ('ASESOR',)


def boleh_kelola_audit_cp(user) -> bool:
    """True bila pengguna boleh membuat/mengubah/memfinalkan audit CP."""
    if not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    profil = getattr(user, 'profile', None)
    return bool(profil and profil.role in ROLE_KELOLA_AUDIT_CP)


class AuditTidakLengkap(ValueError):
    """Finalisasi audit gagal karena berkas belum lengkap."""

    def __init__(self, masalah: list[str]):
        self.masalah = list(masalah)
        super().__init__(" ".join(self.masalah))


def _kategori_variansi_sah() -> set[str]:
    return {str(pilihan[0]) for pilihan in KATEGORI_VARIANSI_CHOICES}


def _sub_kriteria_berlaku(sampel) -> list[SubKriteria]:
    """Sub-kriteria aktif yang berlaku untuk sampel, generik atau sejalur."""
    kunci = Q(jalur__isnull=True)
    if sampel.jalur_id is not None:
        kunci |= Q(jalur_id=sampel.jalur_id)
    return list(
        SubKriteria.objects.filter(aktif=True)
        .filter(kunci)
        .order_by("komponen", "kode")
    )


def _jawaban_auditor(sampel, penilai=None) -> dict:
    """Jawaban milik penilai, bawaan auditor utama, per id sub-kriteria."""
    if penilai is None:
        penilai = sampel.auditor
    return {
        jawaban.sub_kriteria_id: jawaban
        for jawaban in AuditJawaban.objects.filter(sampel=sampel, penilai=penilai)
    }


def _butir_los(sampel) -> list[Butir]:
    """Butir K5 dari perbandingan LOS dengan target jalur klinis."""
    if sampel.jalur_id is None:
        return []
    los = sampel.los_hari
    target = sampel.jalur.target_los_hari
    if los is None or target is None:
        return []

    nilai = nilai_los(los, target)
    if nilai != "TIDAK":
        return [Butir(nilai)]
    if sampel.kategori_variansi_los == "PASIEN":
        return [Butir("NA")]
    return [
        Butir(
            "TIDAK",
            sampel.kategori_variansi_los or "LAIN",
            dijelaskan=bool((sampel.penjelasan_los or "").strip()),
        )
    ]


def butir_per_komponen(sampel) -> dict[str, list[Butir]]:
    """Butir penilaian satu sampel dikelompokkan per komponen K1 sampai K5."""
    daftar = {f"K{n}": [] for n in range(1, 6)}
    jawaban = _jawaban_auditor(sampel)

    for sub in _sub_kriteria_berlaku(sampel):
        if sub.komponen not in ("K1", "K2", "K3", "K4"):
            continue
        satu_jawaban = jawaban.get(sub.pk)
        if satu_jawaban is None:
            continue
        kategori = (satu_jawaban.kategori_variansi or "").strip()
        if satu_jawaban.nilai == "TIDAK" and not kategori:
            kategori = "LAIN"
        daftar[sub.komponen].append(
            Butir(
                satu_jawaban.nilai,
                kategori,
                dijelaskan=bool((satu_jawaban.penjelasan or "").strip()),
            )
        )

    daftar["K5"].extend(_butir_los(sampel))
    return daftar


def butir_sampel(sampel) -> list[Butir]:
    """Seluruh butir penilaian satu sampel dari K1 sampai K5."""
    hasil = []
    for satu_daftar in butir_per_komponen(sampel).values():
        hasil.extend(satu_daftar)
    return hasil


def hasil_audit(sampel) -> dict:
    """Ringkasan skor satu sampel ditambah LOS, biaya, dan nilai K6."""
    hasil = dict(ringkas_kasus(butir_sampel(sampel)))
    jalur = sampel.jalur if sampel.jalur_id is not None else None
    target = jalur.target_los_hari if jalur is not None else None
    toleransi = jalur.toleransi_biaya_persen if jalur is not None else None

    los = sampel.los_hari
    hasil["los"] = los
    hasil["arah_los"] = (
        arah_variansi(los, target) if los is not None and target is not None else None
    )

    biaya = sampel.biaya_riil
    tarif = sampel.tarif_acuan
    biaya_persen = None
    if biaya is not None and tarif is not None and tarif > 0:
        biaya_persen = variansi_biaya_persen(biaya, tarif)
    hasil["biaya_persen"] = biaya_persen
    hasil["arah_biaya"] = (
        arah_variansi(biaya, tarif)
        if biaya is not None and tarif is not None
        else None
    )

    k6 = None
    if biaya is not None and tarif is not None and tarif > 0:
        k6 = nilai_biaya(biaya, tarif, toleransi)
        if (
            k6 == "TIDAK"
            and biaya_persen is not None
            and sampel.kategori_variansi_biaya == "PASIEN"
        ):
            k6 = "NA"
    hasil["k6"] = k6
    return hasil


def finalkan(sampel, user) -> AuditKepatuhanCP:
    """Kunci sampel menjadi FINAL bila seluruh syarat kelengkapan terpenuhi."""
    if sampel.status == "FINAL":
        raise AuditTidakLengkap(["Audit sudah final."])

    masalah: list[str] = []
    jawaban = _jawaban_auditor(sampel)
    for sub in _sub_kriteria_berlaku(sampel):
        satu_jawaban = jawaban.get(sub.pk)
        if satu_jawaban is None:
            masalah.append(f"Butir {sub.kode} belum dijawab.")
            continue
        if satu_jawaban.nilai == "TIDAK" and not (
            satu_jawaban.kategori_variansi or ""
        ).strip():
            masalah.append(
                f"Butir {sub.kode} bernilai Tidak wajib berkategori variansi."
            )

    if sampel.tanggal_keluar is None:
        masalah.append("Tanggal keluar belum diisi.")
    elif (
        sampel.tanggal_masuk is not None
        and sampel.tanggal_keluar < sampel.tanggal_masuk
    ):
        masalah.append("Tanggal keluar lebih awal dari tanggal masuk.")

    jalur = sampel.jalur if sampel.jalur_id is not None else None
    target = jalur.target_los_hari if jalur is not None else None
    if target is None:
        masalah.append("Target LOS jalur klinis belum diisi.")
    elif (
        sampel.los_hari is not None
        and sampel.los_hari > target
        and not (sampel.kategori_variansi_los or "").strip()
    ):
        masalah.append("LOS melebihi target wajib berkategori variansi.")

    biaya = sampel.biaya_riil
    tarif = sampel.tarif_acuan
    if biaya is None or tarif is None or tarif <= 0:
        masalah.append(
            "Biaya riil dan tarif acuan wajib diisi; tarif acuan harus lebih dari 0."
        )
    else:
        toleransi = jalur.toleransi_biaya_persen if jalur is not None else None
        if (
            nilai_biaya(biaya, tarif, toleransi) == "TIDAK"
            and not (sampel.kategori_variansi_biaya or "").strip()
        ):
            masalah.append("Biaya melebihi tarif acuan wajib berkategori variansi.")

    if sampel.auditor_id is None:
        masalah.append("Auditor belum ditetapkan.")

    if masalah:
        raise AuditTidakLengkap(masalah)

    with transaction.atomic():
        terkunci = AuditKepatuhanCP.objects.select_for_update().get(pk=sampel.pk)
        if terkunci.status == "FINAL":
            raise AuditTidakLengkap(["Audit sudah final."])
        terkunci.status = "FINAL"
        terkunci.finalisasi_pada = timezone.now()
        terkunci.save(update_fields=["status", "finalisasi_pada"])
        AuditLog.objects.create(
            user=user,
            aksi="UPDATE",
            model_name="AuditKepatuhanCP",
            object_repr=terkunci.kode_sampel,
            detail="Finalisasi audit CP.",
        )

    sampel.status = terkunci.status
    sampel.finalisasi_pada = terkunci.finalisasi_pada
    return terkunci


def buka_kembali(sampel, user, alasan: str) -> AuditKepatuhanCP:
    """Kembalikan sampel FINAL ke DRAFT. Hanya manajer dan wajib beralasan."""
    if not boleh_kelola_audit_cp(user):
        raise PermissionDenied("Hanya manajer yang boleh membuka kembali audit.")

    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise ValueError("Alasan buka kembali minimal 5 karakter.")

    with transaction.atomic():
        terkunci = AuditKepatuhanCP.objects.select_for_update().get(pk=sampel.pk)
        if terkunci.status != "FINAL":
            raise ValueError("Audit belum berstatus final.")
        terkunci.status = "DRAFT"
        terkunci.finalisasi_pada = None
        terkunci.save(update_fields=["status", "finalisasi_pada"])
        AuditLog.objects.create(
            user=user,
            aksi="UPDATE",
            model_name="AuditKepatuhanCP",
            object_repr=terkunci.kode_sampel,
            detail=f"Buka kembali audit CP. Alasan: {alasan}",
        )

    sampel.status = terkunci.status
    sampel.finalisasi_pada = terkunci.finalisasi_pada
    return terkunci


def simpan_jawaban(sampel, penilai, data: list[dict]) -> list[AuditJawaban]:
    """Simpan jawaban formulir audit setelah seluruh baris divalidasi."""
    if sampel.status == "FINAL":
        raise ValidationError("Audit sudah final dan tidak dapat diubah.")

    kategori_sah = _kategori_variansi_sah()
    berlaku = {sub.pk for sub in _sub_kriteria_berlaku(sampel)}

    siap = []
    for baris in data:
        mentah_id = baris.get("sub_kriteria_id")
        try:
            sub_kriteria_id = int(mentah_id)
        except (TypeError, ValueError):
            raise ValidationError("Sub-kriteria tidak berlaku untuk sampel ini.")

        nilai = baris.get("nilai")
        kategori = (baris.get("kategori_variansi") or "").strip()
        penjelasan = baris.get("penjelasan") or ""

        if sub_kriteria_id not in berlaku:
            raise ValidationError("Sub-kriteria tidak berlaku untuk sampel ini.")
        if nilai not in ("SESUAI", "TIDAK", "NA"):
            raise ValidationError("Nilai jawaban harus Sesuai, Tidak, atau NA.")
        if nilai == "TIDAK" and not kategori:
            raise ValidationError("Jawaban Tidak wajib berkategori variansi.")
        if kategori and kategori not in kategori_sah:
            raise ValidationError("Kategori variansi tidak dikenal.")

        siap.append((sub_kriteria_id, nilai, kategori, penjelasan))

    disimpan = []
    with transaction.atomic():
        for sub_kriteria_id, nilai, kategori, penjelasan in siap:
            jawaban, _ = AuditJawaban.objects.update_or_create(
                sampel=sampel,
                sub_kriteria_id=sub_kriteria_id,
                penilai=penilai,
                defaults={
                    "nilai": nilai,
                    "kategori_variansi": kategori,
                    "penjelasan": penjelasan,
                },
            )
            disimpan.append(jawaban)
    return disimpan



from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import QuerySet

from akreditasi.cp_audit_models import AuditJawaban, AuditKepatuhanCP, JalurKlinis
from akreditasi.cp_audit_scoring import interpretasi_kappa, kappa_cohen, persen
from akreditasi.models import AuditLog
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu

STATUS_DIKECUALIKAN = ("APS", "MENINGGAL")

KOMPONEN_REKAP = ("K1", "K2", "K3", "K4", "K5")


def _kasus_layak_rekap(tahun: int, bulan: int | None = None) -> QuerySet:
    """Kasus FINAL yang tanggal keluarnya jatuh pada periode rekap."""
    kasus = AuditKepatuhanCP.objects.filter(
        status="FINAL", tanggal_keluar__year=tahun
    ).exclude(status_keluar__in=STATUS_DIKECUALIKAN)
    if bulan is not None:
        kasus = kasus.filter(tanggal_keluar__month=bulan)
    return kasus.select_related("jalur").order_by("tanggal_keluar", "pk")


def _rerata_pengisian_rekap(daftar: list[Decimal]) -> Decimal | None:
    if not daftar:
        return None
    rata = sum(daftar) / Decimal(len(daftar))
    return rata.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _baris_rekap(jalur: JalurKlinis | None, kasus: list[AuditKepatuhanCP]) -> dict:
    sesuai = 0
    berlaku = 0
    cp_digunakan = 0
    pengisian: list[Decimal] = []
    sesuai_komponen = {kode: 0 for kode in KOMPONEN_REKAP}
    berlaku_komponen = {kode: 0 for kode in KOMPONEN_REKAP}
    k6_sesuai = 0
    k6_berlaku = 0

    for sampel in kasus:
        hasil = hasil_audit(sampel)
        sesuai += int(hasil["sesuai"])
        berlaku += int(hasil["berlaku"])
        if sampel.cp_digunakan:
            cp_digunakan += 1

        nilai_pengisian = hasil["persen_pengisian"]
        if nilai_pengisian is not None:
            pengisian.append(Decimal(str(nilai_pengisian)))

        butir_komponen = butir_per_komponen(sampel)
        for kode in KOMPONEN_REKAP:
            for butir in butir_komponen.get(kode, []):
                if butir.nilai == "NA":
                    continue
                berlaku_komponen[kode] += 1
                if butir.nilai == "SESUAI":
                    sesuai_komponen[kode] += 1

        if hasil["k6"] == "SESUAI":
            k6_sesuai += 1
            k6_berlaku += 1
        elif hasil["k6"] == "TIDAK":
            k6_berlaku += 1

    baris = {
        "kasus": len(kasus),
        "sesuai": sesuai,
        "berlaku": berlaku,
        "persen_kepatuhan": persen(sesuai, berlaku),
        "rerata_pengisian": _rerata_pengisian_rekap(pengisian),
        "pemanfaatan_cp": persen(cp_digunakan, len(kasus)),
        "komponen": {
            kode: persen(sesuai_komponen[kode], berlaku_komponen[kode])
            for kode in KOMPONEN_REKAP
        },
        "k6": {"sesuai": k6_sesuai, "berlaku": k6_berlaku},
    }
    if jalur is None:
        return baris
    return {"kode": jalur.kode, "nama": jalur.nama, **baris}


def _pareto_rekap(kasus: list[AuditKepatuhanCP]) -> list[dict]:
    cacah: dict[tuple[str, str], int] = {}

    def tambah(komponen: str, kategori: str) -> None:
        if kategori == "PASIEN":
            return
        kunci = (komponen, kategori)
        cacah[kunci] = cacah.get(kunci, 0) + 1

    for sampel in kasus:
        for kode, daftar_butir in butir_per_komponen(sampel).items():
            for butir in daftar_butir:
                if butir.nilai != "TIDAK":
                    continue
                tambah(kode, butir.kategori or "LAIN")

        hasil = hasil_audit(sampel)
        if hasil["k6"] == "TIDAK":
            tambah("K6", sampel.kategori_variansi_biaya or "LAIN")

    pareto = [
        {"komponen": komponen, "kategori": kategori, "jumlah": jumlah}
        for (komponen, kategori), jumlah in cacah.items()
    ]
    pareto.sort(key=lambda baris: (-baris["jumlah"], baris["komponen"], baris["kategori"]))
    return pareto


def _pasangan_kappa_rekap(kasus: list[AuditKepatuhanCP]) -> tuple[Decimal | None, str]:
    nilai_auditor: list[str] = []
    nilai_kedua: list[str] = []

    for sampel in kasus:
        if sampel.auditor_kedua_id is None:
            continue

        per_penilai: dict[int, dict[int, str]] = {}
        jawaban = AuditJawaban.objects.filter(
            sampel=sampel,
            penilai_id__in=[sampel.auditor_id, sampel.auditor_kedua_id],
        )
        for satu in jawaban:
            per_penilai.setdefault(satu.penilai_id, {})[satu.sub_kriteria_id] = satu.nilai

        utama = per_penilai.get(sampel.auditor_id, {})
        kedua = per_penilai.get(sampel.auditor_kedua_id, {})
        for sub_kriteria_id, nilai in utama.items():
            if sub_kriteria_id in kedua:
                nilai_auditor.append(nilai)
                nilai_kedua.append(kedua[sub_kriteria_id])

    if not nilai_auditor:
        return None, "Belum dapat dihitung"

    kappa = kappa_cohen(nilai_auditor, nilai_kedua)
    if kappa is None:
        return None, "Belum dapat dihitung"
    return kappa, interpretasi_kappa(kappa)


def sinkron_inm08(bulan: int, tahun: int, user) -> CatatanIndikator | None:
    """Sinkronkan butir audit CP satu bulan ke catatan indikator INM-08."""
    indikator = IndikatorMutu.objects.filter(
        kode_indikator="INM-08", inm_induk__isnull=True
    ).first()
    if indikator is None:
        raise ValueError("Indikator INM-08 belum ada.")

    kasus = list(_kasus_layak_rekap(tahun, bulan))

    pembilang = 0
    penyebut = 0
    cacah_jalur: dict[str, int] = {}
    for sampel in kasus:
        hasil = hasil_audit(sampel)
        pembilang += int(hasil["sesuai"])
        penyebut += int(hasil["berlaku"])
        kode = sampel.jalur.kode
        cacah_jalur[kode] = cacah_jalur.get(kode, 0) + 1

    if penyebut == 0:
        return None

    rincian = ", ".join(
        f"{kode}={cacah_jalur[kode]} kasus" for kode in sorted(cacah_jalur)
    )
    isi_catatan = f"Audit CP otomatis: {len(kasus)} kasus."
    if rincian:
        isi_catatan = f"{isi_catatan} {rincian}"

    with transaction.atomic():
        catatan_indikator, _ = CatatanIndikator.objects.update_or_create(
            indikator=indikator,
            bulan=bulan,
            tahun=tahun,
            defaults={
                "nilai_numerator": pembilang,
                "nilai_denominator": penyebut,
                "catatan": isi_catatan,
            },
        )
        AuditLog.objects.create(
            user=user,
            aksi="UPDATE",
            model_name="CatatanIndikator",
            object_repr=f"INM-08 {bulan}/{tahun}",
            detail=f"Sinkron audit CP: {pembilang}/{penyebut}.",
        )
    return catatan_indikator


def rekap(tahun: int, bulan: int | None = None) -> dict:
    """Rekap kepatuhan clinical pathway per jalur dan total."""
    kasus = list(_kasus_layak_rekap(tahun, bulan))

    per_jalur: dict[int, list[AuditKepatuhanCP]] = {}
    for sampel in kasus:
        per_jalur.setdefault(sampel.jalur_id, []).append(sampel)

    baris_jalur = [
        _baris_rekap(jalur, per_jalur.get(jalur.pk, []))
        for jalur in JalurKlinis.objects.filter(aktif=True).order_by("kode")
    ]

    kappa, interpretasi = _pasangan_kappa_rekap(kasus)

    return {
        "tahun": tahun,
        "bulan": bulan,
        "jalur": baris_jalur,
        "total": _baris_rekap(None, kasus),
        "pareto": _pareto_rekap(kasus),
        "kappa": kappa,
        "interpretasi_kappa": interpretasi,
    }


def boleh_baca_semua_audit_cp(user) -> bool:
    """Manajer dan asesor membaca seluruh audit CP; staf lain hanya sampel miliknya.

    ``KEPALA_UNIT`` tidak lagi termasuk (temuan audit #4): gate ini membuka
    nomor RM dan DPJP lintas unit, sedangkan role tersebut unit-scoped.
    """
    if not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    profil = getattr(user, 'profile', None)
    return bool(profil and profil.role in ROLE_BACA_SEMUA_AUDIT_CP)



# ---------------------------------------------------------------------------
# Pengaturan jalur klinis: target LOS, toleransi biaya, dan status tinjau
# ---------------------------------------------------------------------------

_BATAS_TEKS_JALUR = 50
_STEP_TOLERANSI = Decimal('0.01')
_PESAN_TARGET = 'Target LOS harus bilangan bulat antara 1 sampai 365 hari.'
_PESAN_TOLERANSI = 'Toleransi biaya harus angka 0 sampai 100 persen.'
_PESAN_TOLERANSI_KOSONG = (
    'Toleransi biaya wajib diisi dengan angka 0 sampai 100 persen.'
)


class JalurTidakValid(ValueError):
    """Isian pengaturan jalur tidak sah; ``galat`` memuat daftar pesan."""

    def __init__(self, galat):
        if isinstance(galat, str):
            galat = [galat]
        self.galat = [str(pesan) for pesan in galat]
        super().__init__(' '.join(self.galat))


def _jalur_teks(nilai):
    """Teks satu nilai untuk baris ``detail`` AuditLog."""
    if nilai is None or nilai == '':
        return '-'
    if isinstance(nilai, bool):
        return 'ya' if nilai else 'tidak'
    return str(nilai)


def _jalur_baca_target(nilai, galat):
    """Kosong sah dan menjadi ``None``; selain itu bilangan bulat 1 sampai 365."""
    teks = '' if nilai is None else str(nilai)
    if teks == '':
        return None
    try:
        angka = int(teks)
    except (TypeError, ValueError):
        galat.append(_PESAN_TARGET)
        return None
    if angka < 1 or angka > 365:
        galat.append(_PESAN_TARGET)
        return None
    return angka


def _jalur_baca_toleransi(nilai, galat):
    """Desimal 0 sampai 100; kosong, bukan angka, atau di luar rentang ditolak."""
    teks = '' if nilai is None else str(nilai).strip()
    if teks == '':
        galat.append(_PESAN_TOLERANSI_KOSONG)
        return None
    try:
        angka = Decimal(teks)
    except (ArithmeticError, TypeError, ValueError):
        galat.append(_PESAN_TOLERANSI)
        return None
    if not angka.is_finite() or angka < 0 or angka > 100:
        galat.append(_PESAN_TOLERANSI)
        return None
    try:
        return angka.quantize(_STEP_TOLERANSI)
    except ArithmeticError:
        galat.append('Toleransi biaya paling banyak dua angka desimal.')
        return None


def _jalur_baca_bool(nilai, bawaan=False):
    """Nilai kotak centang: bool, teks formulir, atau ``None`` (pakai ``bawaan``)."""
    if nilai is None:
        return bawaan
    if isinstance(nilai, bool):
        return nilai
    return str(nilai).strip().lower() not in ('', '0', 'false', 'off', 'tidak')


@transaction.atomic
def ubah_jalur(jalur, user, data):
    """Simpan pengaturan jalur klinis dan tulis satu ``AuditLog``.

    ``data`` berisi nilai formulir untuk ``versi_cp``, ``target_los_hari``,
    ``kode_tarif_acuan``, ``toleransi_biaya_persen``, ``sumber_acuan``,
    ``aktif``, dan ``ditinjau``. Raise ``JalurTidakValid`` bila ada isian tidak
    sah. Perubahan target LOS atau toleransi biaya ditolak bila jalur sudah
    punya sampel berstatus FINAL karena akan mengubah hasil audit final.
    """
    galat = []

    versi_cp = str(data.get('versi_cp') or '').strip()
    if len(versi_cp) > _BATAS_TEKS_JALUR:
        galat.append('Versi CP paling banyak 50 karakter.')

    kode_tarif_acuan = str(data.get('kode_tarif_acuan') or '').strip()
    if len(kode_tarif_acuan) > _BATAS_TEKS_JALUR:
        galat.append('Kode tarif acuan paling banyak 50 karakter.')

    target_los_hari = _jalur_baca_target(data.get('target_los_hari'), galat)
    toleransi_biaya_persen = _jalur_baca_toleransi(
        data.get('toleransi_biaya_persen'), galat)
    if galat:
        raise JalurTidakValid(galat)

    if (target_los_hari != jalur.target_los_hari
            or toleransi_biaya_persen != jalur.toleransi_biaya_persen):
        jumlah_final = AuditKepatuhanCP.objects.filter(
            jalur=jalur, status='FINAL').count()
        if jumlah_final:
            raise JalurTidakValid(
                'Jalur ini sudah punya %d sampel final sehingga target LOS dan '
                'toleransi biaya tidak boleh diubah.' % jumlah_final)

    sumber_acuan = str(data.get('sumber_acuan') or '').strip()
    aktif = (_jalur_baca_bool(data.get('aktif'), jalur.aktif)
             if 'aktif' in data else jalur.aktif)
    ditinjau = _jalur_baca_bool(data.get('ditinjau'), False)
    ditinjau_oleh = user if (ditinjau and getattr(user, 'pk', None)) else None
    ditinjau_pada = timezone.localdate() if ditinjau_oleh is not None else None

    lama = {
        'versi_cp': jalur.versi_cp,
        'target_los_hari': jalur.target_los_hari,
        'kode_tarif_acuan': jalur.kode_tarif_acuan,
        'toleransi_biaya_persen': jalur.toleransi_biaya_persen,
        'sumber_acuan': jalur.sumber_acuan,
        'aktif': jalur.aktif,
        'ditinjau_oleh': (getattr(jalur.ditinjau_oleh, 'username', None)
                          if jalur.ditinjau_oleh_id else None),
        'ditinjau_pada': jalur.ditinjau_pada,
    }
    baru = {
        'versi_cp': versi_cp,
        'target_los_hari': target_los_hari,
        'kode_tarif_acuan': kode_tarif_acuan,
        'toleransi_biaya_persen': toleransi_biaya_persen,
        'sumber_acuan': sumber_acuan,
        'aktif': aktif,
        'ditinjau_oleh': getattr(ditinjau_oleh, 'username', None),
        'ditinjau_pada': ditinjau_pada,
    }

    jalur.versi_cp = versi_cp
    jalur.target_los_hari = target_los_hari
    jalur.kode_tarif_acuan = kode_tarif_acuan
    jalur.toleransi_biaya_persen = toleransi_biaya_persen
    jalur.sumber_acuan = sumber_acuan
    jalur.aktif = aktif
    jalur.ditinjau_oleh = ditinjau_oleh
    jalur.ditinjau_pada = ditinjau_pada
    jalur.save(update_fields=[
        'versi_cp', 'target_los_hari', 'kode_tarif_acuan',
        'toleransi_biaya_persen', 'sumber_acuan', 'aktif',
        'ditinjau_oleh', 'ditinjau_pada',
    ])

    baris = [
        '%s: %s -> %s' % (nama, _jalur_teks(lama[nama]), _jalur_teks(baru[nama]))
        for nama in baru if lama[nama] != baru[nama]
    ]
    AuditLog.objects.create(
        user=user,
        aksi='UPDATE',
        model_name='JalurKlinis',
        object_repr=str(jalur)[:250],
        detail='\n'.join(baris) or 'tidak ada perubahan nilai',
    )
    return jalur



from akreditasi.cp_audit_scoring import efektif

KOMPONEN_FORMULIR = (
    (
        "K1",
        "Asesmen Awal dan Kriteria Masuk: Kesesuaian penegakan diagnosis utama dan "
        "pemenuhan kriteria inklusi pasien masuk ke dalam alur Clinical Pathway.",
    ),
    (
        "K2",
        "Kelengkapan Pemeriksaan Penunjang: Pelaksanaan pemeriksaan laboratorium dan "
        "radiologi/diagnostik sesuai jadwal tahapan hari rawat pada Clinical Pathway.",
    ),
    (
        "K3",
        "Kepatuhan Jenis dan Dosis Terapi Obat: Kesesuaian pemberian obat-obatan dengan "
        "formularium rumah sakit dan protokol terapi pada Clinical Pathway.",
    ),
    (
        "K4",
        "Integritas Asuhan Keperawatan dan Sasaran Keselamatan Pasien: Dokumentasi intervensi "
        "keperawatan, edukasi terintegrasi, dan penerapan SKP (identifikasi, risiko jatuh, "
        "double check obat).",
    ),
    (
        "K5",
        "Kesesuaian Lama Hari Rawat Inap (Length of Stay / LOS): Pasien dipulangkan sesuai "
        "target jumlah hari rawat yang ditetapkan pada Clinical Pathway tanpa penundaan "
        "non-klinis.",
    ),
    (
        "K6",
        "Pengendalian Variansi Biaya (Cost Variance): Total biaya riil perawatan sesuai dengan "
        "paket/estimasi standar biaya Clinical Pathway tanpa pembengkakan variasi yang tidak "
        "terjustifikasi.",
    ),
)


def _label_variansi(kategori) -> str:
    """Label kategori variansi dari pilihan model."""
    return dict(KATEGORI_VARIANSI_CHOICES).get(kategori or "", "")


def _segmen_catatan(kategori, penjelasan, judul="") -> str:
    """Satu segmen catatan variansi: ``judul: label - penjelasan``."""
    teks = _label_variansi(kategori or "LAIN")
    if judul:
        teks = "%s: %s" % (judul, teks)
    penjelasan = (penjelasan or "").strip()
    if penjelasan:
        teks = "%s - %s" % (teks, penjelasan)
    return teks


def _butir_formulir(jawaban) -> Butir:
    """Butir penilaian dari satu jawaban; kategori kosong pada TIDAK menjadi LAIN."""
    kategori = (jawaban.kategori_variansi or "").strip()
    if jawaban.nilai == "TIDAK" and not kategori:
        kategori = "LAIN"
    return Butir(jawaban.nilai, kategori)


def _nilai_baris(daftar) -> str:
    """Nilai baris ringkas: TIDAK menang, lalu SESUAI, lalu NA, kosong tanpa butir."""
    if not daftar:
        return ""
    nilai = [efektif(butir) for butir in daftar]
    if "TIDAK" in nilai:
        return "TIDAK"
    if "SESUAI" in nilai:
        return "SESUAI"
    return "NA"


def ringkas_formulir(sampel) -> list[dict]:
    """Enam baris ringkas formulir audit K1 sampai K6 untuk satu sampel."""
    jawaban = _jawaban_auditor(sampel)
    butir_komponen = {kode: [] for kode in ("K1", "K2", "K3", "K4")}
    catatan_komponen = {kode: [] for kode in ("K1", "K2", "K3", "K4")}

    for sub in _sub_kriteria_berlaku(sampel):
        if sub.komponen not in butir_komponen:
            continue
        satu_jawaban = jawaban.get(sub.pk)
        if satu_jawaban is None:
            continue
        butir_komponen[sub.komponen].append(_butir_formulir(satu_jawaban))
        if satu_jawaban.nilai == "TIDAK":
            catatan_komponen[sub.komponen].append(
                _segmen_catatan(
                    (satu_jawaban.kategori_variansi or "").strip(),
                    satu_jawaban.penjelasan,
                    judul=sub.kode,
                )
            )

    nilai_komponen = {
        kode: _nilai_baris(daftar) for kode, daftar in butir_komponen.items()
    }

    butir_los = _butir_los(sampel)
    nilai_k5 = efektif(butir_los[0]) if butir_los else ""
    catatan_k5 = ""
    if nilai_k5 in ("TIDAK", "NA"):
        catatan_k5 = _segmen_catatan(
            sampel.kategori_variansi_los, sampel.penjelasan_los)

    nilai_k6 = hasil_audit(sampel)["k6"] or ""
    catatan_k6 = ""
    if nilai_k6 == "TIDAK":
        catatan_k6 = _segmen_catatan(
            sampel.kategori_variansi_biaya, sampel.penjelasan_biaya)

    baris = []
    for nomor, (kode, teks) in enumerate(KOMPONEN_FORMULIR, start=1):
        if kode == "K5":
            nilai, catatan = nilai_k5, catatan_k5
        elif kode == "K6":
            nilai, catatan = nilai_k6, catatan_k6
        else:
            nilai = nilai_komponen[kode]
            catatan = "; ".join(catatan_komponen[kode])
        baris.append(
            {
                "kode": kode,
                "no": nomor,
                "teks": teks,
                "nilai": nilai,
                "catatan": catatan,
            }
        )
    return baris
