"""Task 5.1: master tindakan poli bedah, kode ICD-9-CM dari master, validasi pelaksana (RKK), BMHP dan stok."""
import uuid
from decimal import Decimal
from io import StringIO

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import override_settings

from klinis.models import MasterIcd9, ProdukFarmasi
from pasien.models import IgdAssessmentWorkflow
from pasien.services import tindakan_poli, tindakan_poli_seed
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_ibs_models import IbsBase
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.tindakan_models import (
    MutasiStok, PemakaianBmhp, StokDepo, TindakanBedahPoli, TindakanPoliBmhp, TindakanPoliIcd9,
    TindakanPoliMaster,
)

BEDAH = 'RAJAL_BEDAH'
TIMEOUT = {'pasien': True, 'tindakan': True, 'sisi': True, 'alat': True}
#: Kode acuan tabel dokumen yang sengaja tidak dimasukkan ke master ICD-9-CM uji.
TANPA_MASTER = {'49.01', '85.12', '97.43'}


def semua_kode_acuan():
    return {kode for baris in tindakan_poli_seed.TINDAKAN for kode in baris['icd9']}


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class TindakanBase(IbsBase, PenunjangBedahFixture):
    """Master ICD-9-CM sebagian, seed tindakan, klasifikasi Bedah Minor, dan sisi diagnosis kanan."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for kode in semua_kode_acuan() - TANPA_MASTER:
            MasterIcd9.objects.create(kode=kode, nama=f'Prosedur {kode}')
        tindakan_poli_seed.seed()
        cls.apoteker_b = cls._account('apoteker_bedah', 'APOTEKER', cls.unit_b)

    def setUp(self):
        self.atur_langkah8('BEDAH_MINOR', 'KANAN')

    def atur_langkah8(self, klasifikasi='BEDAH_MINOR', sisi='KANAN'):
        payload = {'klasifikasi_urgensi_bedah': klasifikasi, 'indikasi_klasifikasi': 'Indikasi uji.'}
        payload.update({'lateralitas_diagnosis': sisi or '',
                        'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA' if sisi else ''})
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        save_step(self.visit_b.pk, self.dpjp_b, 8, payload, wf.version if wf else 0, service_line=BEDAH)

    def data(self, master_kode='perawatan-luka-sederhana', **tambahan):
        data = {'permintaan_id': str(uuid.uuid4()), 'master_kode': master_kode, 'pelaksana': 'DPJP',
                'sisi': 'KANAN', 'regio': 'Regio antebrakhii', 'jumlah_lesi': 1, 'timeout': dict(TIMEOUT),
                'bmhp': [], 'kode_icd9': '96.59',
                'informed_consent': True}
        data.update(tambahan)
        return data

    def catat(self, user=None, **kw):
        return tindakan_poli.catat_tindakan(self.visit_b, user or self.dpjp_b, self.data(**kw))

    def produk(self, kunci):
        return ProdukFarmasi.objects.get(kode=f'bmhp-bedah-{kunci}')

    def isi_stok(self, kunci, jumlah, unit=None):
        return StokDepo.objects.create(unit=unit or self.unit_b, produk=self.produk(kunci),
                                       jumlah=Decimal(jumlah))


class SeedMasterTest(TindakanBase):
    def test_delapan_tindakan_dari_tabel_dokumen_ditambah_pilihan_tanpa_tindakan(self):
        nyata = TindakanPoliMaster.objects.filter(tanpa_tindakan=False)
        self.assertEqual(nyata.count(), 8)
        self.assertEqual(TindakanPoliMaster.objects.count(), 9)
        self.assertEqual(
            set(nyata.values_list('kode', flat=True)),
            {'perawatan-luka-sederhana', 'debridement', 'angkat-jahitan', 'insisi-drainase-abses',
             'eksisi-tumor-jinak', 'ekstraksi-kuku', 'sirkumsisi-biopsi-fnab', 'stoma-kateter-drain'})
        self.assertEqual(TindakanPoliMaster.objects.get(tanpa_tindakan=True).nama,
                         'Tidak Ada Tindakan Tambahan')

    def test_seed_idempoten_tanpa_ganda(self):
        sebelum = (TindakanPoliMaster.objects.count(), TindakanPoliIcd9.objects.count(),
                   TindakanPoliBmhp.objects.count(), ProdukFarmasi.objects.count())
        tindakan_poli_seed.seed()
        call_command('seed_tindakan_poli_bedah', stdout=StringIO())
        self.assertEqual(sebelum, (TindakanPoliMaster.objects.count(), TindakanPoliIcd9.objects.count(),
                                   TindakanPoliBmhp.objects.count(), ProdukFarmasi.objects.count()))

    def test_flag_master_mengikuti_tabel(self):
        ambil = TindakanPoliMaster.objects.get
        self.assertTrue(ambil(kode='eksisi-tumor-jinak').picu_pa)
        self.assertTrue(ambil(kode='sirkumsisi-biopsi-fnab').picu_pa)
        self.assertFalse(ambil(kode='debridement').picu_pa)
        for kode in ('debridement', 'insisi-drainase-abses', 'eksisi-tumor-jinak', 'ekstraksi-kuku',
                     'sirkumsisi-biopsi-fnab'):
            self.assertTrue(ambil(kode=kode).invasif, kode)
        for kode in ('perawatan-luka-sederhana', 'angkat-jahitan', 'stoma-kateter-drain'):
            self.assertFalse(ambil(kode=kode).invasif, kode)
            self.assertEqual(ambil(kode=kode).perawat_peran, 'MANDIRI')

    def test_kode_icd9_hanya_yang_ada_di_master(self):
        tertaut = set(TindakanPoliIcd9.objects.values_list('icd9__kode', flat=True))
        self.assertEqual(tertaut, semua_kode_acuan() - TANPA_MASTER)
        self.assertEqual(MasterIcd9.objects.count(), len(semua_kode_acuan() - TANPA_MASTER))

    def test_kode_tidak_cocok_dilewati_dan_dilaporkan(self):
        hasil = tindakan_poli_seed.seed()
        dilewati = {kode for item in hasil['dilewati'] for kode in item['icd9']}
        self.assertEqual(dilewati, TANPA_MASTER)
        out = StringIO()
        call_command('laporkan_icd9_tindakan_bedah', stdout=out)
        for kode in TANPA_MASTER:
            self.assertIn(kode, out.getvalue())
        self.assertNotIn('96.59', out.getvalue())
        self.assertEqual(MasterIcd9.objects.filter(kode__in=TANPA_MASTER).count(), 0)

    def test_master_icd9_kosong_semua_dilaporkan_tanpa_membuat_kode(self):
        TindakanPoliIcd9.objects.all().delete()
        MasterIcd9.objects.all().delete()
        out = StringIO()
        call_command('seed_tindakan_poli_bedah', stdout=out)
        self.assertEqual(MasterIcd9.objects.count(), 0)
        self.assertEqual(TindakanPoliIcd9.objects.count(), 0)
        for kode in semua_kode_acuan():
            self.assertIn(kode, out.getvalue())

    def test_bmhp_komponen_tanpa_harga_dan_tanpa_jumlah_standar(self):
        eksisi = TindakanPoliMaster.objects.get(kode='eksisi-tumor-jinak')
        nama = {k.produk.nama for k in eksisi.komponen_bmhp.select_related('produk')}
        self.assertIn('Pot / formalin spesimen PA', nama)
        self.assertIn('Anestesi lokal (lidokain) dan spuit', nama)
        self.assertFalse(ProdukFarmasi.objects.filter(kode__startswith='bmhp-bedah-', price__isnull=False))
        self.assertFalse(ProdukFarmasi.objects.filter(kode__startswith='bmhp-bedah-', active=True))
        self.assertFalse(TindakanPoliBmhp.objects.filter(jumlah_standar__isnull=False))
        self.assertEqual(TindakanPoliMaster.objects.get(kode='tidak-ada-tindakan').komponen_bmhp.count(), 0)


class PelaksanaRkkTest(TindakanBase):
    def test_perawat_tidak_boleh_menjadi_pelaksana_eksisi_atau_insisi(self):
        for master, icd9 in (('eksisi-tumor-jinak', '83.39'), ('insisi-drainase-abses', '86.04'),
                             ('debridement', '86.22'), ('ekstraksi-kuku', '86.23'),
                             ('sirkumsisi-biopsi-fnab', '64.0')):
            with self.subTest(master):
                with self.assertRaises(ValidationError) as ctx:
                    self.catat(master_kode=master, pelaksana='PERAWAT', kode_icd9=icd9)
                self.assertIn('pelaksana', ctx.exception.message_dict)
                self.assertIn('asistensi', ' '.join(ctx.exception.message_dict['pelaksana']))
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_perawat_boleh_mandiri_untuk_perawatan_luka_aff_hecting_stoma(self):
        for master, icd9 in (('perawatan-luka-sederhana', '96.59'), ('angkat-jahitan', '97.83'),
                             ('stoma-kateter-drain', '57.95')):
            with self.subTest(master):
                t = self.catat(user=self.nurse_b, master_kode=master, pelaksana='PERAWAT', kode_icd9=icd9)
                self.assertEqual(t.pelaksana, 'PERAWAT')
                self.assertEqual(t.tindakan_asesmen.execution_team, 'KEPERAWATAN')

    def test_dokter_pelaksana_eksisi_diterima(self):
        t = self.catat(master_kode='eksisi-tumor-jinak', kode_icd9='83.39')
        self.assertEqual((t.pelaksana, t.tindakan_asesmen.execution_team), ('DPJP', 'MEDIS'))

    def test_perawat_pencatat_dapat_mencatat_dokter_sebagai_pelaksana(self):
        t = self.catat(user=self.nurse_b, master_kode='eksisi-tumor-jinak', kode_icd9='83.39')
        self.assertEqual((t.pelaksana, t.dicatat_oleh), ('DPJP', self.nurse_b))

    def test_residen_wajib_menyebut_supervisor(self):
        with self.assertRaises(ValidationError) as ctx:
            self.catat(pelaksana='UMUM_RESIDEN')
        self.assertIn('supervisor_nama', ctx.exception.message_dict)
        t = self.catat(pelaksana='UMUM_RESIDEN', supervisor_nama='dr. Sp.B Uji')
        self.assertEqual(t.supervisor_nama, 'dr. Sp.B Uji')

    def test_pelaksana_di_luar_pilihan_ditolak(self):
        with self.assertRaises(ValidationError):
            self.catat(pelaksana='DUKUN')

    def test_kode_icd9_harus_acuan_tindakan_dan_ada_di_master(self):
        with self.assertRaises(ValidationError):
            self.catat(master_kode='perawatan-luka-sederhana', kode_icd9='86.22')
        with self.assertRaises(ValidationError):
            self.catat(master_kode='insisi-drainase-abses', kode_icd9='49.01', pelaksana='DPJP')
        with self.assertRaises(ValidationError):
            self.catat(master_kode='perawatan-luka-sederhana', kode_icd9='')  # dua kode, wajib pilih

    def test_tindakan_tanpa_kode_master_tersimpan_tanpa_icd9(self):
        TindakanPoliIcd9.objects.filter(master__kode='insisi-drainase-abses').delete()
        t = self.catat(master_kode='insisi-drainase-abses', kode_icd9='')
        self.assertIsNone(t.icd9)
        self.assertEqual(t.tindakan_asesmen.jenis, 'BEBAS')

    def test_tidak_ada_tindakan_tambahan_tanpa_tagihan_dan_bmhp(self):
        t = self.catat(master_kode='tidak-ada-tindakan', pelaksana='PERAWAT', sisi='', kode_icd9='')
        self.assertIsNone(t.tindakan_asesmen)
        self.assertEqual(t.jumlah_lesi, 1)
        with self.assertRaises(ValidationError):
            self.catat(master_kode='tidak-ada-tindakan', sisi='', kode_icd9='',
                       bmhp=[{'produk_id': self.produk('kassa').pk, 'jumlah': '1'}])


class SyaratKlasifikasiDanPeranTest(TindakanBase):
    def test_klasifikasi_menentukan_tindakan(self):
        # Konservatif dan elektif hanya tindakan tidak invasif; cito tanpa tindakan poli.
        for klasifikasi in ('KONSERVATIF', 'OPERASI_ELEKTIF'):
            with self.subTest(klasifikasi):
                self.atur_langkah8(klasifikasi)
                with self.assertRaises(ValidationError):
                    self.catat(master_kode='insisi-drainase-abses', kode_icd9='86.04')
        self.atur_langkah8('OPERASI_CITO')
        with self.assertRaises(ValidationError):
            self.catat()
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_tanpa_klasifikasi_ditolak(self):
        # Kunjungan lain belum pernah menyimpan klasifikasi.
        lain = self.pasien_lain('QA-TND-LAIN')
        with self.assertRaises(ValidationError):
            tindakan_poli.catat_tindakan(lain, self.dpjp_b, self.data())

    def test_kunjungan_jantung_ditolak(self):
        with self.assertRaises((ValidationError, PermissionDenied)):
            tindakan_poli.catat_tindakan(self.visit, self.dpjp_user, self.data())

    def test_peran_tanpa_hak_ditolak(self):
        for user in (self.apoteker_b, self.nurse):
            with self.subTest(user.username):
                with self.assertRaises(PermissionDenied):
                    self.catat(user=user)
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_id_permintaan_tidak_valid_ditolak(self):
        with self.assertRaises(ValidationError):
            self.catat(permintaan_id='bukan-uuid')


class BmhpStokTest(TindakanBase):
    def bmhp(self, **jumlah):
        return [{'produk_id': self.produk(k.replace('_', '-')).pk, 'jumlah': v} for k, v in jumlah.items()]

    def test_stok_dikurangi_sekali_per_tindakan(self):
        stok = self.isi_stok('kassa', '10')
        t = self.catat(bmhp=self.bmhp(kassa='3'))
        stok.refresh_from_db()
        self.assertEqual(stok.jumlah, Decimal('7.00'))
        self.assertIsNotNone(t.stok_dipotong_at)
        mutasi = MutasiStok.objects.get()
        self.assertEqual((mutasi.jumlah, mutasi.saldo_setelah, mutasi.tindakan), (Decimal('-3.00'), Decimal('7.00'), t))
        self.assertTrue(PemakaianBmhp.objects.get().stok_tercatat)

    def test_kirim_ulang_dengan_id_sama_tidak_mengurangi_lagi(self):
        stok = self.isi_stok('kassa', '10')
        data = self.data(bmhp=self.bmhp(kassa='3'))
        pertama = tindakan_poli.catat_tindakan(self.visit_b, self.dpjp_b, data)
        kedua = tindakan_poli.catat_tindakan(self.visit_b, self.dpjp_b, data)
        self.assertEqual(pertama.pk, kedua.pk)
        stok.refresh_from_db()
        self.assertEqual(stok.jumlah, Decimal('7.00'))
        self.assertEqual((TindakanBedahPoli.objects.count(), MutasiStok.objects.count(),
                          PemakaianBmhp.objects.count()), (1, 1, 1))

    def test_id_permintaan_kunjungan_lain_ditolak(self):
        data = self.data()
        tindakan_poli.catat_tindakan(self.visit_b, self.dpjp_b, data)
        lain = self.pasien_lain('QA-TND-LAIN2')
        with self.assertRaises(ValidationError):
            tindakan_poli.catat_tindakan(lain, self.dpjp_b, data)

    def test_tindakan_berbeda_mengurangi_stok_masing_masing(self):
        stok = self.isi_stok('kassa', '10')
        self.catat(bmhp=self.bmhp(kassa='3'))
        self.catat(master_kode='angkat-jahitan', kode_icd9='97.83', bmhp=self.bmhp(kassa='2'))
        stok.refresh_from_db()
        self.assertEqual(stok.jumlah, Decimal('5.00'))
        self.assertEqual(MutasiStok.objects.count(), 2)

    def test_mutasi_ganda_untuk_tindakan_dan_stok_sama_ditolak_basis_data(self):
        stok = self.isi_stok('kassa', '10')
        t = self.catat(bmhp=self.bmhp(kassa='3'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            MutasiStok.objects.create(stok=stok, tindakan=t, jumlah=Decimal('-3'), saldo_setelah=Decimal('4'))

    def test_stok_kurang_menolak_seluruh_tindakan(self):
        stok = self.isi_stok('kassa', '2')
        with self.assertRaises(ValidationError) as ctx:
            self.catat(bmhp=self.bmhp(kassa='3'))
        self.assertIn('tidak cukup', ' '.join(ctx.exception.message_dict['bmhp']))
        stok.refresh_from_db()
        self.assertEqual(stok.jumlah, Decimal('2.00'))
        self.assertEqual((TindakanBedahPoli.objects.count(), PemakaianBmhp.objects.count()), (0, 0))

    def test_stok_belum_diatur_tetap_tercatat_tanpa_mutasi(self):
        t = self.catat(bmhp=self.bmhp(kassa='3'))
        self.assertFalse(PemakaianBmhp.objects.get().stok_tercatat)
        self.assertEqual(MutasiStok.objects.count(), 0)
        self.assertIsNotNone(t.stok_dipotong_at)

    def test_stok_unit_lain_tidak_tersentuh(self):
        from akreditasi.models import UnitKerja
        lain = UnitKerja.objects.create(code='DEPO-UJI', name='Depo Uji', level=3)
        stok_lain = self.isi_stok('kassa', '10', unit=lain)
        self.catat(bmhp=self.bmhp(kassa='3'))
        stok_lain.refresh_from_db()
        self.assertEqual(stok_lain.jumlah, Decimal('10.00'))

    def test_bmhp_di_luar_komponen_tindakan_ditolak(self):
        for baris in (self.bmhp(pot_pa='1'),):  # pot PA bukan komponen perawatan luka sederhana
            with self.assertRaises(ValidationError):
                self.catat(bmhp=baris)

    def test_jumlah_harus_angka_positif_dan_tanpa_duplikat(self):
        for jumlah in ('0', '-1', 'abc', ''):
            with self.subTest(jumlah):
                with self.assertRaises(ValidationError):
                    self.catat(bmhp=self.bmhp(kassa=jumlah))
        ganda = self.bmhp(kassa='1') * 2
        with self.assertRaises(ValidationError):
            self.catat(bmhp=ganda)

    def test_stok_negatif_ditolak_kendala_basis_data(self):
        stok = self.isi_stok('kassa', '1')
        stok.jumlah = Decimal('-1')
        with self.assertRaises(IntegrityError), transaction.atomic():
            stok.save()
