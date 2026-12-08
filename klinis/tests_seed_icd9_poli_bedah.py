"""Seed ICD-9-CM Poli Bedah: 21 kode acuan tabel master tindakan (v2.3, Langkah 9)."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from klinis.models import MasterIcd9
from pasien.services import tindakan_poli_seed
from pasien.tindakan_models import TindakanPoliIcd9


def jalankan():
    out = StringIO()
    call_command('seed_icd9_poli_bedah', stdout=out)
    return out.getvalue()


class SeedIcd9PoliBedahTest(TestCase):
    def test_tabel_kosong_membuat_21_baris(self):
        MasterIcd9.objects.all().delete()
        jalankan()
        self.assertEqual(MasterIcd9.objects.count(), 21)

    def test_diulang_tidak_membuat_baris_baru(self):
        jalankan()
        jumlah = MasterIcd9.objects.count()
        jalankan()
        self.assertEqual(MasterIcd9.objects.count(), jumlah)

    def test_nama_baris_yang_sudah_ada_tidak_ditimpa(self):
        MasterIcd9.objects.all().delete()
        MasterIcd9.objects.create(kode='86.22', nama='Nama buatan koder', invasif=False,
                                  requires_consent=False)
        jalankan()
        baris = MasterIcd9.objects.get(kode='86.22')
        self.assertEqual(baris.nama, 'Nama buatan koder')
        self.assertFalse(baris.invasif)
        self.assertFalse(baris.requires_consent)
        self.assertEqual(MasterIcd9.objects.count(), 21)

    def test_kode_sama_dengan_acuan_tabel_master_tindakan(self):
        from klinis.management.commands.seed_icd9_poli_bedah import ICD9
        acuan = {kode for baris in tindakan_poli_seed.TINDAKAN for kode in baris['icd9']}
        self.assertEqual({kode for kode, *_ in ICD9}, acuan)
        self.assertEqual(len(ICD9), 21)

    def test_flag_invasif_dan_consent(self):
        MasterIcd9.objects.all().delete()
        jalankan()
        for kode in ('96.59', '93.57', '97.83', '97.84', '97.38', '97.43', '97.16', '97.82',
                     '57.95'):
            baris = MasterIcd9.objects.get(kode=kode)
            self.assertEqual((baris.invasif, baris.requires_consent), (False, False), kode)
        for kode in ('86.22', '86.28', '86.04', '49.01', '83.39', '83.49', '86.21', '86.23', '86.27',
                     '64.0', '86.11', '85.12'):
            baris = MasterIcd9.objects.get(kode=kode)
            self.assertEqual((baris.invasif, baris.requires_consent), (True, True), kode)

    def test_setelah_seed_tidak_ada_kode_yang_tidak_cocok_dan_seed_menautkan_semua(self):
        MasterIcd9.objects.all().delete()
        self.assertTrue(tindakan_poli_seed.kode_icd9_tidak_cocok())
        jalankan()
        self.assertEqual(tindakan_poli_seed.kode_icd9_tidak_cocok(), [])
        tindakan_poli_seed.seed()
        total = sum(len(b['icd9']) for b in tindakan_poli_seed.TINDAKAN)
        self.assertEqual(TindakanPoliIcd9.objects.count(), total)
