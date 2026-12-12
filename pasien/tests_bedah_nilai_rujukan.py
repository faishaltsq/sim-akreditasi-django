import tempfile
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from openpyxl import Workbook

from klinis.models import ItemPenunjang, KategoriPenunjang, NilaiRujukan
from pasien.models import Pasien
from pasien.services import nilai_rujukan as svc

HARI_INI = date(2026, 12, 12)


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='kepala-lab', password='x')
        l1 = KategoriPenunjang.objects.create(kode='uji-k1', nama='K1', level=1)
        l2 = KategoriPenunjang.objects.create(kode='uji-k2', nama='K2', level=2, parent=l1)
        cls.l3 = KategoriPenunjang.objects.create(kode='uji-k3', nama='K3', level=3, parent=l2)
        cls.item = cls.buat_item('LAB-HB')
        cls.pria = Pasien.objects.create(
            no_rm='RJ-1', nama_lengkap='Pasien Uji Pria', tanggal_lahir=date(1990, 1, 1), jenis_kelamin='L')
        cls.wanita = Pasien.objects.create(
            no_rm='RJ-2', nama_lengkap='Pasien Uji Wanita', tanggal_lahir=date(1990, 1, 1), jenis_kelamin='P')

    @classmethod
    def buat_item(cls, kode):
        return ItemPenunjang.objects.create(
            kode=kode, nama=f'Item {kode}', group=cls.l3, jenis_order='LAB', source_version='UJI')

    def baris(self, sah=True, item=None, **kw):
        data = dict(item=item or self.item, parameter='Hb', satuan='g/dL', batas_bawah=Decimal('1'),
                    batas_atas=Decimal('2'))
        data.update(kw)
        if sah:
            data.setdefault('disahkan_at', timezone.now())
            data.setdefault('disahkan_oleh', self.user)
        return NilaiRujukan.objects.create(**data)


class PilihRujukanTests(Dasar):
    def test_jk_spesifik_menang_atas_semua(self):
        self.baris(jenis_kelamin='SEMUA')
        khusus = self.baris(jenis_kelamin='P')
        self.assertEqual(svc.pilih_rujukan(self.item, 'Hb', self.wanita, HARI_INI), khusus)
        semua = NilaiRujukan.objects.get(jenis_kelamin='SEMUA')
        self.assertEqual(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI), semua)

    def test_rentang_usia_lebih_sempit_menang(self):
        self.baris(usia_min_hari=0, usia_maks_hari=None)
        lebar = self.baris(usia_min_hari=0, usia_maks_hari=40000)
        sempit = self.baris(usia_min_hari=10000, usia_maks_hari=15000)
        self.assertEqual(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI), sempit)
        self.assertNotEqual(sempit, lebar)

    def test_seri_dimenangkan_disahkan_terbaru(self):
        lama = timezone.now() - timedelta(days=5)
        self.baris(disahkan_at=lama)
        baru = self.baris(disahkan_at=timezone.now())
        self.assertEqual(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI), baru)

    def test_baris_belum_disahkan_tidak_pernah_dipilih(self):
        self.baris(sah=False)
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI))

    def test_baris_setengah_disahkan_tidak_resmi(self):
        self.baris(sah=False, disahkan_at=timezone.now())
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI))

    def test_pasien_di_luar_semua_rentang_none(self):
        self.baris(usia_min_hari=0, usia_maks_hari=100)
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI))

    def test_batas_usia_inklusif_pada_hari_ke_min_dan_maks(self):
        usia = (HARI_INI - self.pria.tanggal_lahir).days
        r = self.baris(usia_min_hari=usia, usia_maks_hari=usia)
        self.assertEqual(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI), r)
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI + timedelta(days=1)))
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI - timedelta(days=1)))

    def test_tanggal_lahir_kosong_hanya_baris_tanpa_batas_usia(self):
        self.pria.tanggal_lahir = None
        self.baris(usia_min_hari=0, usia_maks_hari=40000)
        self.baris(usia_min_hari=100, usia_maks_hari=None)
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI))
        polos = self.baris(usia_min_hari=0, usia_maks_hari=None)
        self.assertEqual(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI), polos)

    def test_parameter_lain_tidak_dipilih(self):
        self.baris(parameter='Ht')
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI))


class BenderaTests(Dasar):
    def test_bendera_h_l_dan_nilai_sama_batas_tanpa_bendera(self):
        r = self.baris(batas_bawah=Decimal('10'), batas_atas=Decimal('20'))
        self.assertEqual(svc.bendera(Decimal('9.99'), r), 'L')
        self.assertEqual(svc.bendera(Decimal('20.01'), r), 'H')
        self.assertIsNone(svc.bendera(Decimal('10'), r))
        self.assertIsNone(svc.bendera(Decimal('20'), r))
        self.assertIsNone(svc.bendera(Decimal('15'), r))

    def test_bendera_batas_sebelah_kosong(self):
        r = self.baris(batas_bawah=None, batas_atas=Decimal('20'))
        self.assertIsNone(svc.bendera(Decimal('-5'), r))
        self.assertEqual(svc.bendera(Decimal('21'), r), 'H')
        r2 = self.baris(batas_bawah=Decimal('10'), batas_atas=None)
        self.assertIsNone(svc.bendera(Decimal('999'), r2))
        self.assertEqual(svc.bendera(Decimal('9'), r2), 'L')

    def test_bendera_none_tanpa_rujukan_walau_nilai_ekstrem(self):
        self.assertIsNone(svc.bendera(Decimal('99999'), None))
        self.assertIsNone(svc.bendera(Decimal('-99999'), None))


class ImporTests(Dasar):
    def buat_xlsx(self, baris):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in folder.glob('*')] and folder.rmdir())
        wb = Workbook()
        ws = wb.active
        ws.append(['kode_item', 'parameter', 'satuan', 'jk', 'usia_min_hari', 'usia_maks_hari',
                   'batas_bawah', 'batas_atas', 'sumber'])
        for b in baris:
            ws.append(b)
        path = folder / 'rujukan.xlsx'
        wb.save(path)
        return str(path)

    def jalankan(self, path, *args):
        out = StringIO()
        call_command('impor_nilai_rujukan', path, *args, stdout=out, stderr=out)
        return out.getvalue()

    def test_impor_excel_dry_run_tidak_menulis_dan_baris_masuk_belum_disahkan(self):
        path = self.buat_xlsx([
            ['LAB-HB', 'Hb', 'g/dL', 'L', 0, None, 13.5, 17.5, 'Buku rujukan RS'],
            ['LAB-HB', 'Hb', 'g/dL', 'P', 0, 36500, 12, 16, 'Buku rujukan RS'],
        ])
        keluar = self.jalankan(path, '--dry-run')
        self.assertEqual(NilaiRujukan.objects.count(), 0)
        self.assertIn('2', keluar)
        self.jalankan(path)
        self.assertEqual(NilaiRujukan.objects.count(), 2)
        for r in NilaiRujukan.objects.all():
            self.assertIsNone(r.disahkan_at)
            self.assertIsNone(r.disahkan_oleh)
        pria = NilaiRujukan.objects.get(jenis_kelamin='L')
        self.assertEqual(pria.batas_bawah, Decimal('13.5'))
        self.assertIsNone(pria.usia_maks_hari)
        self.assertEqual(pria.sumber, 'Buku rujukan RS')
        self.assertIsNone(svc.pilih_rujukan(self.item, 'Hb', self.pria, HARI_INI))

    def test_impor_kode_item_tak_dikenal_dilewati_dan_dilaporkan(self):
        path = self.buat_xlsx([
            ['LAB-HB', 'Hb', 'g/dL', 'SEMUA', 0, None, 1, 2, 's'],
            ['LAB-GAIB', 'Hb', 'g/dL', 'SEMUA', 0, None, 1, 2, 's'],
        ])
        keluar = self.jalankan(path)
        self.assertEqual(NilaiRujukan.objects.count(), 1)
        self.assertEqual(NilaiRujukan.objects.get().item, self.item)
        self.assertIn('LAB-GAIB', keluar)
