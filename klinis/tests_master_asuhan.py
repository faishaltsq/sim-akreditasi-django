"""Master IDNT dan DRP (Task 4.1, ruling S5): bentuk dan aturan, bukan isi atau jumlah baris."""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib import admin
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from klinis.models import MasterDrp, MasterIdnt

FIXTURES = Path(__file__).resolve().parent.parent / 'fixtures'


def jalankan(nama, fixture=None):
    out = StringIO()
    if fixture is None:
        call_command(nama, stdout=out)
    else:
        with mock.patch(f'klinis.management.commands.{nama}.FIXTURE', fixture):
            call_command(nama, stdout=out)
    return out.getvalue()


def berkas_sementara(isi):
    d = tempfile.mkdtemp()
    p = Path(d) / 'f.json'
    p.write_text(json.dumps(isi), encoding='utf-8')
    return p


class BentukBarisTest(TestCase):
    def test_bentuk_baris_idnt_sah_bila_ada(self):
        jalankan('seed_master_idnt')
        kode = [b.kode for b in MasterIdnt.objects.all()]
        self.assertEqual(len(kode), len(set(kode)))
        for b in MasterIdnt.objects.all():
            self.assertIn(b.domain, {'NI', 'NC', 'NB'})
            self.assertTrue(b.kode.strip())
            self.assertTrue(b.perlu_verifikasi)
            self.assertTrue(b.sumber.strip())

    def test_bentuk_baris_drp_sah_bila_ada(self):
        jalankan('seed_master_drp')
        for b in MasterDrp.objects.all():
            self.assertIn(b.jenis, {'MASALAH', 'PENYEBAB'})
            self.assertTrue(b.kode.strip())
            self.assertTrue(b.perlu_verifikasi)
            self.assertIn('PCNE', b.sumber)

    def test_fixture_tidak_memuat_baris_tanpa_sumber(self):
        for nama in ('master_idnt.json', 'master_drp.json'):
            data = json.loads((FIXTURES / nama).read_text(encoding='utf-8'))
            for entri in data:
                self.assertTrue(str(entri.get('sumber', '')).strip(), f'{nama}: {entri}')


class SeedTest(TestCase):
    def test_fixture_kosong_menghasilkan_nol_baris_tanpa_galat(self):
        kosong = berkas_sementara([])
        for nama, model in (('seed_master_idnt', MasterIdnt), ('seed_master_drp', MasterDrp)):
            keluaran = jalankan(nama, kosong)
            self.assertEqual(model.objects.count(), 0)
            self.assertIn('master kosong', keluaran)

    def test_seed_idempoten(self):
        data = [{'jenis': 'MASALAH', 'kode': 'P9', 'label': 'Contoh', 'sumber': 'PCNE uji'}]
        f = berkas_sementara(data)
        jalankan('seed_master_drp', f)
        jalankan('seed_master_drp', f)
        self.assertEqual(MasterDrp.objects.count(), 1)
        g = berkas_sementara([{'kode': 'NI-9', 'domain': 'NI', 'label': 'Contoh', 'sumber': 'uji'}])
        jalankan('seed_master_idnt', g)
        jalankan('seed_master_idnt', g)
        self.assertEqual(MasterIdnt.objects.count(), 1)
        self.assertTrue(MasterIdnt.objects.get().perlu_verifikasi)

    def test_seed_ulang_tidak_menimpa_baris_terverifikasi_manusia(self):
        f = berkas_sementara([{'jenis': 'PENYEBAB', 'kode': 'C9', 'label': 'Asli', 'sumber': 'PCNE uji'}])
        jalankan('seed_master_drp', f)
        g = berkas_sementara([{'kode': 'NB-9', 'domain': 'NB', 'label': 'Asli', 'sumber': 'uji'}])
        jalankan('seed_master_idnt', g)
        MasterDrp.objects.update(label='Edit manual', sumber='Sumber manual', perlu_verifikasi=False)
        MasterIdnt.objects.update(label='Edit manual', sumber='Sumber manual', perlu_verifikasi=False)
        jalankan('seed_master_drp', berkas_sementara([{'jenis': 'PENYEBAB', 'kode': 'C9', 'label': 'Dari fixture', 'sumber': 'PCNE baru'}]))
        jalankan('seed_master_idnt', berkas_sementara([{'kode': 'NB-9', 'domain': 'NB', 'label': 'Dari fixture', 'sumber': 'baru'}]))
        drp = MasterDrp.objects.get()
        self.assertEqual((drp.label, drp.sumber, drp.perlu_verifikasi), ('Edit manual', 'Sumber manual', False))
        idnt = MasterIdnt.objects.get()
        self.assertEqual((idnt.label, idnt.sumber, idnt.perlu_verifikasi), ('Edit manual', 'Sumber manual', False))

    def test_seed_ulang_memperbarui_baris_belum_diverifikasi(self):
        jalankan('seed_master_drp', berkas_sementara([{'jenis': 'MASALAH', 'kode': 'P9', 'label': 'Lama', 'sumber': 'PCNE uji'}]))
        jalankan('seed_master_drp', berkas_sementara([{'jenis': 'MASALAH', 'kode': 'P9', 'label': 'Baru', 'sumber': 'PCNE uji v2'}]))
        drp = MasterDrp.objects.get()
        self.assertEqual((drp.label, drp.sumber, drp.perlu_verifikasi), ('Baru', 'PCNE uji v2', True))
        jalankan('seed_master_idnt', berkas_sementara([{'kode': 'NI-9', 'domain': 'NI', 'label': 'Lama', 'sumber': 'uji'}]))
        jalankan('seed_master_idnt', berkas_sementara([{'kode': 'NI-9', 'domain': 'NI', 'label': 'Baru', 'sumber': 'uji v2'}]))
        idnt = MasterIdnt.objects.get()
        self.assertEqual((idnt.label, idnt.sumber, idnt.perlu_verifikasi), ('Baru', 'uji v2', True))

    def test_seed_tidak_menimpa_aktif_manual(self):
        f = berkas_sementara([{'jenis': 'PENYEBAB', 'kode': 'C9', 'label': 'A', 'sumber': 'PCNE uji'}])
        jalankan('seed_master_drp', f)
        MasterDrp.objects.update(aktif=False)
        jalankan('seed_master_drp', f)
        self.assertFalse(MasterDrp.objects.get().aktif)
        g = berkas_sementara([{'kode': 'NB-9', 'domain': 'NB', 'label': 'A', 'sumber': 'uji'}])
        jalankan('seed_master_idnt', g)
        MasterIdnt.objects.update(aktif=False)
        jalankan('seed_master_idnt', g)
        self.assertFalse(MasterIdnt.objects.get().aktif)


class AturanModelTest(TestCase):
    def test_kode_duplikat_ditolak(self):
        MasterIdnt.objects.create(kode='X-1', domain='NI', label='a', sumber='s')
        with self.assertRaises(IntegrityError), transaction.atomic():
            MasterIdnt.objects.create(kode='X-1', domain='NC', label='b', sumber='s')
        MasterDrp.objects.create(jenis='MASALAH', kode='K1', label='a', sumber='PCNE')
        MasterDrp.objects.create(jenis='PENYEBAB', kode='K1', label='a', sumber='PCNE')
        with self.assertRaises(IntegrityError), transaction.atomic():
            MasterDrp.objects.create(jenis='MASALAH', kode='K1', label='b', sumber='PCNE')

    def test_admin_terdaftar_dan_dapat_menambah_baris_manual(self):
        from django.contrib.auth import get_user_model
        self.assertIn(MasterIdnt, admin.site._registry)
        self.assertIn(MasterDrp, admin.site._registry)
        user = get_user_model().objects.create_superuser('adm', 'a@example.com', 'x')
        self.client.force_login(user)
        for model in (MasterIdnt, MasterDrp):
            url = reverse(f'admin:klinis_{model._meta.model_name}_add')
            self.assertEqual(self.client.get(url).status_code, 200)
