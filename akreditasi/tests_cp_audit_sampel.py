"""Tes kerangka, rancangan, dan tarikan sampel audit kepatuhan CP."""

from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from akreditasi.cp_audit_models import AuditKepatuhanCP, JalurKlinis
from akreditasi.cp_audit_services import (
    isi_awal,
    kerangka_sampel,
    rancang_sampel,
    tarik_acak,
)
from pasien.models import (
    BillingItem,
    DiagnosisKunjungan,
    DischargeRecord,
    KunjunganPasien,
    Pasien,
)

DARI = date(2026, 3, 1)
SAMPAI = date(2026, 3, 31)


def waktu(hari, jam=9, bulan=3, tahun=2026):
    return timezone.make_aware(datetime(tahun, bulan, hari, jam, 0))


def buat_pasien(no_rm):
    return Pasien.objects.create(
        no_rm=no_rm, nama_lengkap="Pasien Contoh", jenis_kelamin="L"
    )


def buat_jalur(kode="T-DM2", nama="Diabetes Melitus Tipe 2", prefiks=None, aktif=True):
    return JalurKlinis.objects.create(
        kode=kode,
        nama=nama,
        icd10_prefix=["E11"] if prefiks is None else prefiks,
        aktif=aktif,
    )


def buat_kunjungan(pasien, no_kunjungan, masuk, keluar=None, **kwargs):
    data = {
        "pasien": pasien,
        "no_kunjungan": no_kunjungan,
        "jenis_kunjungan": "RANAP",
        "tanggal_masuk": masuk,
        "tanggal_keluar": keluar,
        "status": "PULANG",
        "dpjp": "dr. Contoh, Sp.PD",
        "penjamin": "UMUM",
        "diagnosa_keluar": "",
    }
    data.update(kwargs)
    return KunjunganPasien.objects.create(**data)


def buat_banyak_kunjungan(jumlah, awalan):
    pasien = buat_pasien("RM-" + awalan)
    hasil = []
    for nomor in range(1, jumlah + 1):
        hasil.append(
            buat_kunjungan(
                pasien,
                "{}-{:03d}".format(awalan, nomor),
                waktu(2, jam=8),
                waktu(6, jam=10),
                diagnosa_keluar="E11.9",
            )
        )
    return hasil


def entri_rancangan(hasil, jalur):
    for baris in hasil:
        if baris["jalur"].pk == jalur.pk:
            return baris
    raise AssertionError("jalur tidak ditemukan pada rancangan sampel")


class KerangkaSampelTests(TestCase):
    def test_kerangka_hanya_ranap_dalam_rentang_dan_diagnosis_cocok(self):
        jalur = buat_jalur()
        pasien = buat_pasien("RM-CP-001")

        cocok_primer = buat_kunjungan(pasien, "KJ-001", waktu(2), waktu(7))
        DiagnosisKunjungan.objects.create(
            kunjungan=cocok_primer, kode="E11.9", is_primary=True, active=True
        )

        cocok_diagnosa_keluar = buat_kunjungan(
            pasien, "KJ-002", waktu(3), waktu(8), diagnosa_keluar="E11.5"
        )

        buat_kunjungan(
            pasien,
            "KJ-003",
            waktu(1, bulan=2),
            waktu(6, bulan=2),
            diagnosa_keluar="E11.5",
        )
        buat_kunjungan(pasien, "KJ-004", waktu(4), waktu(9), diagnosa_keluar="I10")
        buat_kunjungan(
            pasien,
            "KJ-005",
            waktu(4),
            waktu(9),
            diagnosa_keluar="E11.5",
            jenis_kunjungan="RAJAL",
        )

        primer_lain = buat_kunjungan(
            pasien, "KJ-006", waktu(5), waktu(10), diagnosa_keluar="E11.5"
        )
        DiagnosisKunjungan.objects.create(
            kunjungan=primer_lain, kode="I10", is_primary=True, active=True
        )

        hasil = kerangka_sampel(jalur, DARI, SAMPAI)

        self.assertEqual(
            set(hasil.values_list("pk", flat=True)),
            {cocok_primer.pk, cocok_diagnosa_keluar.pk},
        )

    def test_kerangka_mengecualikan_meninggal_dan_aps(self):
        jalur = buat_jalur()
        pasien = buat_pasien("RM-CP-002")

        meninggal = buat_kunjungan(
            pasien, "KJ-101", waktu(2), waktu(5), status="MENINGGAL", diagnosa_keluar="E11.9"
        )
        DischargeRecord.objects.create(
            kunjungan=meninggal,
            kondisi_pulang="MENINGGAL",
            tanggal_discharge=meninggal.tanggal_keluar,
            resume_medis="Resume contoh",
        )

        aps = buat_kunjungan(pasien, "KJ-102", waktu(2), waktu(6), diagnosa_keluar="E11.9")
        DischargeRecord.objects.create(
            kunjungan=aps,
            kondisi_pulang="APS",
            tanggal_discharge=aps.tanggal_keluar,
            resume_medis="Resume contoh",
        )

        rujuk = buat_kunjungan(
            pasien, "KJ-103", waktu(3), waktu(7), status="RUJUK", diagnosa_keluar="E11.9"
        )
        DischargeRecord.objects.create(
            kunjungan=rujuk,
            kondisi_pulang="RUJUK",
            tanggal_discharge=rujuk.tanggal_keluar,
            resume_medis="Resume contoh",
        )

        hasil = kerangka_sampel(jalur, DARI, SAMPAI)

        self.assertEqual(list(hasil.values_list("pk", flat=True)), [rujuk.pk])

    def test_kerangka_mengecualikan_yang_sudah_diaudit(self):
        jalur = buat_jalur()
        pasien = buat_pasien("RM-CP-003")

        sudah = buat_kunjungan(pasien, "KJ-201", waktu(2), waktu(5), diagnosa_keluar="E11.9")
        belum = buat_kunjungan(pasien, "KJ-202", waktu(3), waktu(6), diagnosa_keluar="E11.9")

        AuditKepatuhanCP.objects.create(
            kode_sampel="CP-2026-001",
            jalur=jalur,
            kunjungan=sudah,
            tanggal_masuk=sudah.tanggal_masuk,
            auditor=get_user_model().objects.create_user(username="auditor-cp"),
            tanggal_audit=timezone.now(),
        )

        hasil = kerangka_sampel(jalur, DARI, SAMPAI)

        self.assertEqual(list(hasil.values_list("pk", flat=True)), [belum.pk])

    def test_kerangka_tanpa_duplikat(self):
        jalur = buat_jalur(prefiks=["E11", "E10"])
        pasien = buat_pasien("RM-CP-004")
        kunjungan = buat_kunjungan(
            pasien, "KJ-301", waktu(2), waktu(5), diagnosa_keluar="E11.5"
        )
        DiagnosisKunjungan.objects.create(
            kunjungan=kunjungan, kode="E11.9", nama="DM tipe 2", mode="MANUAL",
            is_primary=True, active=True,
        )
        for kode in ("E11.5", "E10.9", "I10"):
            DiagnosisKunjungan.objects.create(
                kunjungan=kunjungan, kode=kode, nama="Penyerta", mode="MANUAL",
                is_primary=False, active=True,
            )

        hasil = kerangka_sampel(jalur, DARI, SAMPAI)

        self.assertEqual(hasil.count(), 1)
        self.assertEqual(list(hasil.values_list("pk", flat=True)), [kunjungan.pk])


class RancangSampelTests(TestCase):
    def test_rancang_sampel_populasi_kecil_diambil_semua_dan_besar_pakai_slovin(self):
        jalur = buat_jalur()
        buat_banyak_kunjungan(18, "KECIL")

        hasil = rancang_sampel(DARI, SAMPAI)
        baris = entri_rancangan(hasil, jalur)
        self.assertEqual(baris["populasi"], 18)
        self.assertEqual(baris["n"], 18)

        buat_banyak_kunjungan(106, "BESAR")

        hasil = rancang_sampel(DARI, SAMPAI)
        baris = entri_rancangan(hasil, jalur)
        self.assertEqual(baris["populasi"], 124)
        self.assertEqual(baris["n"], 95)


class TarikAcakTests(TestCase):
    def test_tarik_acak_deterministik_dengan_benih_sama(self):
        jalur = buat_jalur()
        buat_banyak_kunjungan(12, "SAMPEL")
        kerangka = kerangka_sampel(jalur, DARI, SAMPAI)

        pertama = tarik_acak(kerangka, 4, 4242)
        kedua = tarik_acak(kerangka, 4, 4242)

        self.assertEqual(pertama, kedua)
        self.assertEqual(len(pertama), 4)
        self.assertEqual(pertama, sorted(pertama))
        self.assertEqual(kerangka.count(), 12)
        self.assertTrue(set(pertama).issubset(set(kerangka.values_list("pk", flat=True))))

    def test_tarik_acak_beda_benih_beda_hasil(self):
        jalur = buat_jalur()
        buat_banyak_kunjungan(60, "BENIH")
        kerangka = kerangka_sampel(jalur, DARI, SAMPAI)

        self.assertNotEqual(tarik_acak(kerangka, 6, 11), tarik_acak(kerangka, 6, 12))

    def test_tarik_acak_n_lebih_besar_dari_populasi(self):
        jalur = buat_jalur()
        buat_banyak_kunjungan(7, "SEMUA")
        kerangka = kerangka_sampel(jalur, DARI, SAMPAI)
        semua_pk = sorted(kerangka.values_list("pk", flat=True))

        self.assertEqual(len(semua_pk), 7)
        self.assertEqual(tarik_acak(kerangka, 50, 3), semua_pk)


class IsiAwalTests(TestCase):
    def test_isi_awal_biaya_mengabaikan_item_void(self):
        pasien = buat_pasien("RM-CP-101")
        kunjungan = buat_kunjungan(pasien, "KJ-401", waktu(2), waktu(7), diagnosa_keluar="E11.9")

        BillingItem.objects.create(
            kunjungan=kunjungan,
            kategori="LAINNYA",
            nama_item="Rawat inap",
            kuantitas=Decimal("3"),
            harga_satuan=Decimal("150000"),
        )
        BillingItem.objects.create(
            kunjungan=kunjungan,
            kategori="LAINNYA",
            nama_item="Pemeriksaan laboratorium",
            kuantitas=Decimal("1"),
            harga_satuan=Decimal("75000"),
        )
        dibatalkan = BillingItem.objects.create(
            kunjungan=kunjungan,
            kategori="LAINNYA",
            nama_item="Obat dibatalkan",
            kuantitas=Decimal("1"),
            harga_satuan=Decimal("500000"),
        )
        BillingItem.objects.filter(pk=dibatalkan.pk).update(is_void=True)

        data = isi_awal(kunjungan)

        self.assertEqual(data["biaya_riil"], Decimal("525000"))
        self.assertEqual(data["no_rm"], "RM-CP-101")
        self.assertEqual(data["penjamin"], "UMUM")
        self.assertEqual(data["dpjp"], "dr. Contoh, Sp.PD")
        self.assertEqual(data["tanggal_masuk"], date(2026, 3, 2))
        self.assertEqual(data["tanggal_keluar"], date(2026, 3, 7))
        self.assertEqual(data["status_keluar"], "PULANG")

    def test_isi_awal_tanggal_keluar_kosong_bila_masih_dirawat(self):
        pasien = buat_pasien("RM-CP-102")
        kunjungan = buat_kunjungan(pasien, "KJ-402", waktu(2), None, status="RANAP")

        data = isi_awal(kunjungan)

        self.assertIsNone(data["tanggal_keluar"])
        self.assertEqual(data["tanggal_masuk"], date(2026, 3, 2))
        self.assertEqual(data["ruang"], "")
        self.assertEqual(data["biaya_riil"], Decimal("0"))
        self.assertEqual(
            set(data),
            {
                "no_rm",
                "ruang",
                "penjamin",
                "dpjp",
                "tanggal_masuk",
                "tanggal_keluar",
                "status_keluar",
                "biaya_riil",
            },
        )
