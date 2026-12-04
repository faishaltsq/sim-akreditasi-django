from django.core.management import call_command
from django.test import TestCase

from akreditasi.cp_audit_models import JalurKlinis, SubKriteria
from akreditasi.management.commands._data_cp_audit import JALUR, SUB_KRITERIA


class SeedCpAuditTests(TestCase):
    def test_seed_lima_jalur_sampel_124(self):
        call_command("seed_cp_audit")
        self.assertEqual(JalurKlinis.objects.count(), 5)
        self.assertEqual(sum(baris["target_sampel"] for baris in JALUR), 124)
        self.assertEqual(
            sum(JalurKlinis.objects.values_list("target_sampel", flat=True)), 124
        )

    def test_seed_idempoten_dan_tidak_menimpa(self):
        call_command("seed_cp_audit")
        jalur = JalurKlinis.objects.get(kode="CP-SC")
        jalur.target_los_hari = 7
        jalur.save(update_fields=["target_los_hari"])
        jumlah_jalur = JalurKlinis.objects.count()
        jumlah_sub = SubKriteria.objects.count()

        call_command("seed_cp_audit")

        jalur.refresh_from_db()
        self.assertEqual(jalur.target_los_hari, 7)
        self.assertEqual(JalurKlinis.objects.count(), jumlah_jalur)
        self.assertEqual(SubKriteria.objects.count(), jumlah_sub)

    def test_target_los_sesuai_spec(self):
        call_command("seed_cp_audit")
        harapan = {
            "CP-SC": 3,
            "CP-STROKE": 8,
            "CP-DBD": 5,
            "CP-APPENDISITIS": 3,
            "CP-DM2": None,
        }
        for kode, los in harapan.items():
            self.assertEqual(JalurKlinis.objects.get(kode=kode).target_los_hari, los)

    def test_tarif_tidak_diisi_dan_belum_ditinjau(self):
        call_command("seed_cp_audit")
        for nama in (field.name for field in JalurKlinis._meta.get_fields()):
            self.assertNotIn("tarif_paket", nama)
            self.assertNotIn("tarif_nominal", nama)
        for jalur in JalurKlinis.objects.all():
            self.assertIsNone(jalur.ditinjau_oleh)

    def test_sub_kriteria_k1_sampai_k4_saja(self):
        call_command("seed_cp_audit")
        self.assertEqual(SubKriteria.objects.count(), len(SUB_KRITERIA))
        self.assertEqual(SubKriteria.objects.count(), 28)
        komponen = set(SubKriteria.objects.values_list("komponen", flat=True))
        self.assertEqual(komponen, {"K1", "K2", "K3", "K4"})
        for butir in SubKriteria.objects.all():
            self.assertIn(butir.komponen, {"K1", "K2", "K3", "K4"})

    def test_butir_khusus_semua_punya_acuan(self):
        call_command("seed_cp_audit")
        khusus = SubKriteria.objects.filter(jalur__isnull=False)
        self.assertEqual(khusus.count(), 14)
        for butir in khusus:
            self.assertTrue(butir.acuan.strip())

    def test_butir_dbd_ditandai_dewasa(self):
        call_command("seed_cp_audit")
        butir_dbd = SubKriteria.objects.filter(jalur__kode="CP-DBD")
        self.assertEqual(butir_dbd.count(), 3)
        for butir in butir_dbd:
            teks = f"{butir.uraian} {butir.acuan}".lower()
            self.assertIn("dewasa", teks)
