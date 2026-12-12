import tempfile
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang, NilaiRujukan
from pasien.models import OrderPenunjang, Pasien
from pasien.services import nilai_rujukan as svc
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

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
        self.assertIn('DRY-RUN: 2 baris diimpor (belum disahkan), 0 dilewati.', keluar)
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

    def test_baris_batas_terbalik_dilewati_dan_dilaporkan(self):
        path = self.buat_xlsx([
            ['LAB-HB', 'Hb', 'g/dL', 'SEMUA', 0, None, 20, 10, 's'],
            ['LAB-HB', 'Hb', 'g/dL', 'L', 0, None, 10, 20, 's'],
        ])
        keluar = self.jalankan(path)
        self.assertEqual(NilaiRujukan.objects.count(), 1)
        self.assertEqual(NilaiRujukan.objects.get().jenis_kelamin, 'L')
        self.assertIn('Baris 2 dilewati', keluar)
        self.assertIn('1 baris diimpor (belum disahkan), 1 dilewati.', keluar)

    def test_baris_usia_terbalik_dan_tanpa_batas_dilewati(self):
        path = self.buat_xlsx([
            ['LAB-HB', 'Hb', 'g/dL', 'SEMUA', 100, 50, 1, 2, 's'],
            ['LAB-HB', 'Hb', 'g/dL', 'SEMUA', 0, None, None, None, 's'],
        ])
        keluar = self.jalankan(path)
        self.assertEqual(NilaiRujukan.objects.count(), 0)
        self.assertIn('Baris 2 dilewati', keluar)
        self.assertIn('Baris 3 dilewati', keluar)

    def test_impor_dua_kali_tidak_menggandakan_baris(self):
        path = self.buat_xlsx([['LAB-HB', 'Hb', 'g/dL', 'L', 0, None, 13.5, 17.5, 's']])
        self.jalankan(path)
        keluar = self.jalankan(path)
        self.assertEqual(NilaiRujukan.objects.count(), 1)
        self.assertIn('duplikat', keluar)
        self.assertIn('0 baris diimpor (belum disahkan), 1 dilewati.', keluar)

    def test_duplikat_dalam_satu_lembar_dilewati(self):
        baris = ['LAB-HB', 'Hb', 'g/dL', 'L', 0, None, 13.5, 17.5, 's']
        self.jalankan(self.buat_xlsx([baris, baris]))
        self.assertEqual(NilaiRujukan.objects.count(), 1)

    def test_jk_tidak_sah_dilewati(self):
        path = self.buat_xlsx([['LAB-HB', 'Hb', 'g/dL', 'X', 0, None, 1, 2, 's']])
        keluar = self.jalankan(path)
        self.assertEqual(NilaiRujukan.objects.count(), 0)
        self.assertIn('jk tidak valid', keluar)


class ValidasiModelTests(Dasar):
    def test_batas_terbalik_ditolak_saat_simpan(self):
        with self.assertRaises(ValidationError):
            self.baris(sah=False, batas_bawah=Decimal('5'), batas_atas=Decimal('1'))
        self.assertEqual(NilaiRujukan.objects.count(), 0)

    def test_usia_maks_di_bawah_min_ditolak(self):
        with self.assertRaises(ValidationError):
            self.baris(sah=False, usia_min_hari=10, usia_maks_hari=5)

    def test_tanpa_batas_sama_sekali_ditolak(self):
        with self.assertRaises(ValidationError):
            self.baris(sah=False, batas_bawah=None, batas_atas=None)

    def test_tak_hingga_dan_nan_ditolak(self):
        for nilai in (Decimal('Infinity'), Decimal('NaN')):
            with self.assertRaises(ValidationError):
                NilaiRujukan(item=self.item, batas_bawah=Decimal('1'), batas_atas=nilai).clean()

    def test_batas_sama_diperbolehkan(self):
        r = self.baris(sah=False, batas_bawah=Decimal('3'), batas_atas=Decimal('3'))
        self.assertIsNotNone(r.pk)


class PengesahanTest(Dasar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.induk = UnitKerja.objects.create(code='INST-LAB', name='Instalasi Laboratorium')
        cls.sub = UnitKerja.objects.create(code='HEMA', name='Hematologi', parent=cls.induk)
        cls.igd = UnitKerja.objects.create(code='IGD-X', name='IGD Uji')
        cls.biasa = cls.pengguna('biasa', 'STAF_NAKES', cls.induk)
        cls.kepala_lab = cls.pengguna('kepalalab', 'KEPALA_UNIT', cls.sub)
        cls.kepala_igd = cls.pengguna('kepalaigd', 'KEPALA_UNIT', cls.igd)
        cls.tanpa_profil = get_user_model().objects.create_user(username='tanpaprofil', password='x')
        cls.admin = get_user_model().objects.create_superuser(username='su', password='x', email='s@x.id')

    @classmethod
    def pengguna(cls, nama, role, unit):
        u = get_user_model().objects.create_user(username=nama, password='x')
        UserProfile.objects.update_or_create(user=u, defaults={'role': role, 'unit_kerja': unit})
        return u

    def test_pengguna_biasa_tidak_dapat_mengesahkan(self):
        r = self.baris(sah=False)
        for u in (self.biasa, self.kepala_igd, self.tanpa_profil):
            with self.assertRaises(PermissionDenied):
                svc.sahkan(r, u)
        r.refresh_from_db()
        self.assertIsNone(r.disahkan_at)
        self.assertIsNone(r.disahkan_oleh)

    def test_pengesahan_mengisi_penandatangan_dan_waktu(self):
        r = self.baris(sah=False)
        for u in (self.kepala_lab, self.admin):
            r = self.baris(sah=False)
            hasil = svc.sahkan(r, u)
            hasil.refresh_from_db()
            self.assertEqual(hasil.disahkan_oleh, u)
            self.assertIsNotNone(hasil.disahkan_at)
            self.assertTrue(hasil.resmi)

    def test_batas_baris_tersahkan_tidak_dapat_diubah(self):
        r = svc.sahkan(self.baris(sah=False), self.kepala_lab)
        r.batas_atas = Decimal('99')
        with self.assertRaises(ValidationError):
            r.save()
        r.refresh_from_db()
        self.assertEqual(r.batas_atas, Decimal('2'))
        r.sumber = 'catatan baru'
        r.save()
        r.refresh_from_db()
        self.assertEqual(r.sumber, 'catatan baru')

    def test_aksi_admin_mengesahkan_massal_hanya_bagi_berwenang(self):
        a, b = self.baris(sah=False), self.baris(sah=False, parameter='Ht')
        url = reverse('admin:klinis_nilairujukan_changelist')
        data = {'action': 'sahkan_terpilih', '_selected_action': [a.pk, b.pk]}
        self.client.force_login(self.admin)
        self.client.post(url, data)
        self.assertEqual(NilaiRujukan.objects.filter(disahkan_oleh=self.admin).count(), 2)
        c = self.baris(sah=False, parameter='Na')
        staf = self.biasa
        staf.is_staff = True
        staf.save()
        from django.contrib.auth.models import Permission
        staf.user_permissions.add(*Permission.objects.filter(content_type__model='nilairujukan'))
        self.client.force_login(staf)
        self.client.post(url, {'action': 'sahkan_terpilih', '_selected_action': [c.pk]})
        c.refresh_from_db()
        self.assertIsNone(c.disahkan_at)


@override_settings(STORAGES=TEST_STORAGES)
class TrenDanTampilanTest(PenunjangBedahFixture):
    """Task 5.3: bendera H/L, tren lima hasil, dan tooltip pada panel hasil."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        l1 = KategoriPenunjang.objects.create(kode='trn-k1', nama='K1', level=1)
        l2 = KategoriPenunjang.objects.create(kode='trn-k2', nama='K2', level=2, parent=l1)
        l3 = KategoriPenunjang.objects.create(kode='trn-k3', nama='K3', level=3, parent=l2)
        cls.item_trn = ItemPenunjang.objects.create(
            kode='TRN-HB', nama='Hemoglobin', group=l3, jenis_order='LAB', source_version='UJI')
        cls.sekarang = timezone.now()

    def hasil(self, nilai, hari, parameter='HB', visit=None, item=None, selesai=True, satuan='g/dL'):
        """Satu order SELESAI; ``hari`` = berapa hari yang lalu hasil dicatat."""
        dibuat = OrderPenunjang.objects.create(
            kunjungan=visit or self.visit_b, jenis='LAB', nama_pemeriksaan='Hemoglobin',
            catalogue_item=item or self.item_trn, status='SELESAI' if selesai else 'DIPROSES',
            parameter_list=[{'parameter': parameter, 'nilai': nilai, 'satuan': satuan}],
            result_recorded_at=self.sekarang - timedelta(days=hari))
        # Muat ulang dari DB: tanggal lahir fixture masih berupa teks di instans cache.
        return OrderPenunjang.objects.select_related('kunjungan__pasien', 'catalogue_item').get(pk=dibuat.pk)

    def rujukan(self, sah=True, **kw):
        data = dict(item=self.item_trn, parameter='Hb', satuan='g/dL',
                    batas_bawah=Decimal('12'), batas_atas=Decimal('16'))
        data.update(kw)
        if sah:
            data.setdefault('disahkan_at', timezone.now())
            data.setdefault('disahkan_oleh', self.reviewer)
        return NilaiRujukan.objects.create(**data)

    def tren(self, **kw):
        return svc.tren(self.patient_b, 'TRN-HB', 'HB', self.sekarang, **kw)

    def test_tren_lima_hasil_terbaru_urut_waktu(self):
        for i, hari in enumerate((6, 5, 4, 3, 2, 1)):
            self.hasil(str(10 + i), hari)
        titik = self.tren()['titik']
        self.assertEqual([t['nilai'] for t in titik], [Decimal('11'), Decimal('12'), Decimal('13'),
                                                        Decimal('14'), Decimal('15')])
        self.assertEqual([t['tanggal'] for t in titik], sorted(t['tanggal'] for t in titik))

    def test_tren_arah_naik_turun_tetap(self):
        for kedua, arah in (('15', 'NAIK'), ('9', 'TURUN'), ('11.0', 'TETAP')):
            with self.subTest(arah=arah):
                OrderPenunjang.objects.all().delete()
                self.hasil('20', 3)  # titik lama tidak menentukan arah
                self.hasil('11', 2)
                self.hasil(kedua, 1)
                self.assertEqual(self.tren()['arah'], arah)

    def test_tren_hanya_pasien_dan_parameter_sama(self):
        self.hasil('10', 3)
        self.hasil('99', 2, parameter='HT')
        lain = self.visit_bedah('QA-BDH-2')
        lain.pasien = Pasien.objects.create(no_rm='TRN-LAIN', nama_lengkap='Pasien Lain', jenis_kelamin='L')
        lain.save()
        self.hasil('88', 1, visit=lain)
        self.hasil('77', 1, selesai=False)
        self.hasil('11', 1)
        self.assertEqual([t['nilai'] for t in self.tren()['titik']], [Decimal('10'), Decimal('11')])

    def test_tren_kurang_dari_dua_titik_arah_none(self):
        self.assertEqual(self.tren(), {'titik': [], 'arah': None})
        self.hasil('10', 1)
        hasil = self.tren()
        self.assertEqual(len(hasil['titik']), 1)
        self.assertIsNone(hasil['arah'])

    def test_tampilan_tanpa_rujukan_tersahkan_menulis_belum_ditetapkan_tanpa_bendera(self):
        self.rujukan(sah=False)
        order = self.hasil('1', 1)
        baris = svc.tampilan_hasil(order)[0]
        self.assertEqual(baris['rujukan_teks'], 'Nilai rujukan belum ditetapkan lab')
        self.assertIsNone(baris['bendera'])
        self.assertEqual(baris['nama'], 'HB')
        self.assertEqual(baris['satuan'], 'g/dL')

    def test_bendera_rujukan_belum_disahkan_selalu_none(self):
        self.assertIsNone(svc.bendera(Decimal('1'), self.rujukan(sah=False)))
        self.assertEqual(svc.bendera(Decimal('1'), self.rujukan()), 'L')

    def test_tampilan_dengan_rujukan_menampilkan_rentang_dan_bendera(self):
        self.rujukan()
        for nilai, bendera in (('9,5', 'L'), ('14', None), ('18', 'H')):
            with self.subTest(nilai=nilai):
                baris = svc.tampilan_hasil(self.hasil(nilai, 1))[0]
                self.assertEqual(baris['rujukan_teks'], '12.0 sampai 16.0 g/dL')
                self.assertEqual(baris['bendera'], bendera)
                self.assertEqual(baris['nilai'], nilai)

    def test_panel_hasil_bedah_menampilkan_tooltip_dan_tren(self):
        self.rujukan()
        self.hasil('13', 3)
        self.hasil('9', 1)
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertContains(resp, 'data-rujukan="12.0 sampai 16.0 g/dL"')
        self.assertContains(resp, 'title="12.0 sampai 16.0 g/dL"')
        self.assertContains(resp, 'data-tren=')
        self.assertContains(resp, 'data-bendera="L"')
        self.assertRegex(resp.content.decode(),
                         r'<strong class="pj-badge pj-badge--danger" aria-label="Rendah">L</strong>')

    def test_panel_jantung_tidak_berubah(self):
        OrderPenunjang.objects.create(
            kunjungan=self.visit, jenis='LAB', nama_pemeriksaan='Hemoglobin', status='SELESAI',
            catalogue_item=self.item_trn, result_recorded_at=self.sekarang,
            parameter_list=[{'parameter': 'HB', 'nilai': '9', 'satuan': 'g/dL'}])
        self.rujukan()
        resp = self.buka(self.dpjp_user, self.visit)
        self.assertContains(resp, 'data-poli-prefix="kardio-"')
        self.assertNotContains(resp, 'data-rujukan')
        self.assertNotContains(resp, 'data-tren')
        self.assertNotContains(resp, 'data-bendera')
