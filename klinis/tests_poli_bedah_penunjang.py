"""Task 2.1: katalog penunjang Poli Spesialis Bedah dan empat bundel (dokumen v2.3, Langkah 7)."""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang, TarifPenunjang
from klinis.services import poli_bedah_seed
from klinis.services.poli_bedah_seed import BUNDEL, bundel_bedah, kode_item_bundel

REVIEWER = 'dr-peninjau-bedah'

#: Kategori Level 1, kelompok Level 2 dan item persis tabel dokumen (K-10..K-12, K-29..K-32).
#: Amilase / Lipase, Urinalisis dan USG Regio / Massa tetap ada karena dipakai paket order;
#: histopatologi tetap tiga ukuran dan MRI tetap ada sesuai nama kelompoknya.
KATALOG_DOKUMEN = {
    'Laboratorium': {
        'Hematologi & Hemostasis (Pra-Bedah)': [
            'Darah Lengkap (CBC)', 'Golongan Darah ABO/Rhesus',
            'Masa Perdarahan (BT) & Masa Pembekuan (CT)', 'PT, INR, & APTT'],
        'Kimia Klinik, Ginjal & Elektrolit': [
            'Gula Darah Sewaktu (GDS)', 'Gula Darah Puasa (GDP)', 'HbA1c', 'Ureum', 'Kreatinin (eGFR)',
            'SGOT, SGPT', 'Elektrolit Lengkap (Na, K, Cl)', 'Albumin', 'Amilase / Lipase', 'Urinalisis'],
        'Imunoserologi & Penanda Tumor': [
            'HBsAg', 'Anti-HCV', 'Anti-HIV', 'CEA', 'AFP', 'CA 19-9', 'CA 125', 'PSA'],
    },
    'Radiologi & Pencitraan': {
        'Radiologi Konvensional & Kontras': [
            'Rontgen Thorax PA (evaluasi pra-anestesi)', 'Foto Polos Abdomen 3 Posisi (BNO)',
            'Barium Enema', 'Appendicogram', 'Urografi Intravena (IVP)'],
        'Ultrasonografi (USG) & CT-Scan / MRI': [
            'USG Abdomen Atas-Bawah', 'USG Apendiks', 'USG Soft Tissue', 'USG Mammae', 'USG Tiroid',
            'Doppler Vaskular', 'USG Regio / Massa',
            'CT-Scan Abdomen Tanpa Kontras', 'CT-Scan Abdomen Dengan Kontras',
            'CT-Scan Kepala Tanpa Kontras', 'CT-Scan Kepala Dengan Kontras',
            'CT-Scan Toraks Tanpa Kontras', 'CT-Scan Toraks Dengan Kontras', 'MRI'],
    },
    'Patologi Anatomi & Mikrobiologi': {
        'Sitologi, Histopatologi & Kultur': [
            'FNAB (Biopsi Aspirasi Jarum Halus)',
            'Histopatologi Jaringan Biopsi / Operasi Kecil',
            'Histopatologi Jaringan Biopsi / Operasi Sedang',
            'Histopatologi Jaringan Biopsi / Operasi Besar',
            'Kultur Pus / Swab Luka & Uji Sensitivitas Antibiotik'],
    },
    'Penunjang Pra-Anestesi': {
        'Evaluasi Kardiopulmonal': [
            'EKG 12-Lead (usia ≥ 40 tahun atau dengan komorbid)', 'Konsultasi Pra-Anestesi',
            'Konsultasi Penyakit Dalam', 'Konsultasi Jantung'],
    },
}

#: Pemeriksaan berisiko yang menunggu consent.
ITEM_CONSENT = {
    'bedah-ct-abdomen-kontras', 'bedah-ct-kepala-kontras', 'bedah-ct-toraks-kontras', 'bedah-fnab',
    'bedah-histopatologi-kecil', 'bedah-histopatologi-sedang', 'bedah-histopatologi-besar',
}

BUNDEL_DOKUMEN = {
    'PRA_OPERASI_MINOR': 'Paket Pra-Operasi Minor',
    'PRA_OPERASI_MAYOR': 'Paket Pra-Operasi Mayor',
    'EVALUASI_BENJOLAN': 'Paket Evaluasi Benjolan / Tumor',
    'NYERI_ABDOMEN_AKUT': 'Paket Nyeri Abdomen Akut',
}
#: Bundel 2 dan 4 persis dari dokumen (11 dan 5 pemeriksaan).
JUMLAH_ITEM_BUNDEL = {'PRA_OPERASI_MAYOR': 11, 'EVALUASI_BENJOLAN': 3, 'NYERI_ABDOMEN_AKUT': 5}


class SeedPoliBedahPenunjangTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        get_user_model().objects.create_user(username=REVIEWER, password='uji-bedah-2026')
        for kode, nama in (('LAB-BDRS', 'Laboratorium'), ('RAD', 'Radiologi'),
                           ('PATOLOGI-MIKRO', 'Patologi dan Mikrobiologi'),
                           ('POLI-JANTUNG', 'Poli Jantung'), ('KSM-PD', 'KSM Penyakit Dalam')):
            UnitKerja.objects.get_or_create(code=kode, defaults={'name': nama, 'level': 3})

    def seed(self, **kwargs):
        call_command('seed_poli_bedah_penunjang', reviewer=REVIEWER, **kwargs)

    def item_bedah(self):
        return ItemPenunjang.objects.filter(kode__startswith='bedah-')

    def test_kategori_kelompok_dan_item_aktif_sesuai_dokumen(self):
        self.seed()
        level1 = KategoriPenunjang.objects.filter(kode__startswith='bedah-', level=1, active=True)
        self.assertEqual(sorted(k.nama for k in level1), sorted(KATALOG_DOKUMEN))
        for kategori in level1:
            kelompok = KategoriPenunjang.objects.filter(
                kode__startswith='bedah-', level=3, active=True, parent__parent=kategori)
            self.assertEqual(sorted(k.nama for k in kelompok),
                             sorted(KATALOG_DOKUMEN[kategori.nama]), kategori.nama)
            for k in kelompok:
                self.assertEqual(sorted(i.nama for i in k.items.filter(active=True)),
                                 sorted(KATALOG_DOKUMEN[kategori.nama][k.nama]), k.nama)

    def test_consent_hanya_pada_pemeriksaan_berisiko(self):
        self.seed()
        self.assertEqual(set(self.item_bedah().filter(butuh_consent=True).values_list('kode', flat=True)),
                         ITEM_CONSENT)

    def test_consent_yang_dinyalakan_tidak_dimatikan_seed(self):
        self.seed()
        self.item_bedah().filter(kode='bedah-gds').update(butuh_consent=True)
        self.seed()
        self.assertTrue(ItemPenunjang.objects.get(kode='bedah-gds').butuh_consent)

    def test_seed_dua_kali_tidak_menggandakan(self):
        self.seed()
        sebelum = (KategoriPenunjang.objects.filter(kode__startswith='bedah-').count(),
                   self.item_bedah().count())
        self.seed()
        sesudah = (KategoriPenunjang.objects.filter(kode__startswith='bedah-').count(),
                   self.item_bedah().count())
        self.assertEqual(sebelum, sesudah)
        self.assertGreater(sesudah[1], 0)

    def test_setiap_item_aktif_bertujuan_dan_tercatat_peninjau(self):
        self.seed()
        for item in self.item_bedah():
            with self.subTest(item.kode):
                self.assertTrue(item.active)
                self.assertIsNotNone(item.destination)
                self.assertEqual(item.reviewed_by.username, REVIEWER)
                self.assertEqual(item.source_version, poli_bedah_seed.SOURCE_VERSION)
                self.assertEqual(item.group.level, 3)

    def test_routing_unit_mengikuti_kategori(self):
        self.seed()
        tujuan = {
            'bedah-darah-lengkap': 'LAB-BDRS', 'bedah-rontgen-thorax': 'RAD',
            'bedah-fnab': 'PATOLOGI-MIKRO', 'bedah-kultur-resistensi': 'PATOLOGI-MIKRO',
            'bedah-ekg-12-lead': 'POLI-JANTUNG',
            'bedah-konsultasi-pra-anestesi': 'POLI-JANTUNG',
            'bedah-konsultasi-penyakit-dalam': 'KSM-PD',
            'bedah-konsultasi-jantung': 'POLI-JANTUNG',
        }
        for kode, unit in tujuan.items():
            with self.subTest(kode):
                self.assertEqual(ItemPenunjang.objects.get(kode=kode).destination.code, unit)

    def test_unit_tujuan_dapat_diganti_dengan_map(self):
        UnitKerja.objects.get_or_create(code='LAB-LAIN', defaults={'name': 'Lab lain', 'level': 3})
        self.seed(map=['LAB=LAB-LAIN'])
        self.assertEqual(ItemPenunjang.objects.get(kode='bedah-gds').destination.code, 'LAB-LAIN')

    def test_radiologi_memakai_alias_rad_imaging_bila_rad_tidak_ada(self):
        """Produksi memakai RAD-IMAGING; kode bawaan RAD dipetakan ke sana tanpa --map."""
        UnitKerja.objects.filter(code__in=('RAD', 'RAD-IMAGING')).delete()
        UnitKerja.objects.create(code='RAD-IMAGING', name='Instalasi Radiologi', level=3)
        self.seed()
        self.assertEqual(
            ItemPenunjang.objects.get(kode='bedah-rontgen-thorax').destination.code, 'RAD-IMAGING')

    def test_map_eksplisit_ke_unit_tidak_ada_tidak_memakai_alias(self):
        with self.assertRaises(CommandError):
            self.seed(map=['RAD=RAD-TIDAK-ADA'])

    def test_kunci_map_tidak_dikenal_ditolak(self):
        with self.assertRaises(CommandError):
            self.seed(map=['KARDIO=POLI-JANTUNG'])

    def test_tujuan_konsultasi_dapat_diganti_dengan_map(self):
        for kode in ('UJI-PD', 'UJI-JTG'):
            UnitKerja.objects.create(code=kode, name=kode, level=3)
        self.seed(map=['KONSUL_PD=UJI-PD', 'KONSUL_JANTUNG=UJI-JTG'])
        for kode, unit in (('bedah-konsultasi-penyakit-dalam', 'UJI-PD'),
                           ('bedah-konsultasi-jantung', 'UJI-JTG'),
                           ('bedah-konsultasi-pra-anestesi', 'POLI-JANTUNG')):
            self.assertEqual(ItemPenunjang.objects.get(kode=kode).destination.code, unit)

    def test_tanpa_peninjau_ditolak(self):
        with self.assertRaises(CommandError):
            call_command('seed_poli_bedah_penunjang')

    def test_tarif_tidak_dikarang(self):
        self.seed()
        self.assertFalse(TarifPenunjang.objects.filter(item__kode__startswith='bedah-').exists())

    def test_katalog_jantung_tidak_tersentuh(self):
        kat = KategoriPenunjang.objects.create(kode='kardio-k', nama='K', level=1)
        self.seed()
        self.assertTrue(KategoriPenunjang.objects.filter(kode=kat.kode).exists())
        self.assertFalse(ItemPenunjang.objects.filter(kode__startswith='kardio-').exists())

    def test_tidak_ada_em_dash_pada_nama(self):
        self.seed()
        for teks in [k.nama for k in KategoriPenunjang.objects.filter(kode__startswith='bedah-')] + \
                    [i.nama for i in self.item_bedah()]:
            self.assertNotIn('—', teks)


class BundelBedahTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        get_user_model().objects.create_user(username=REVIEWER, password='uji-bedah-2026')
        for kode, nama in (('LAB-BDRS', 'Laboratorium'), ('RAD', 'Radiologi'),
                           ('PATOLOGI-MIKRO', 'Patologi dan Mikrobiologi'),
                           ('POLI-JANTUNG', 'Poli Jantung'), ('KSM-PD', 'KSM Penyakit Dalam')):
            UnitKerja.objects.get_or_create(code=kode, defaults={'name': nama, 'level': 3})

    def test_empat_bundel_bernama_sesuai_dokumen(self):
        self.assertEqual({k: v['nama'] for k, v in BUNDEL.items()}, BUNDEL_DOKUMEN)

    def test_jumlah_pemeriksaan_bundel_sesuai_dokumen(self):
        for kunci, jumlah in JUMLAH_ITEM_BUNDEL.items():
            with self.subTest(kunci):
                self.assertEqual(len(BUNDEL[kunci]['item']), jumlah)

    def test_setiap_kode_bundel_ada_di_katalog(self):
        kode_katalog = {item['kode'] for tingkat in poli_bedah_seed.katalog()['tingkat']
                        for item in _item_pohon(tingkat)}
        for kunci in BUNDEL:
            for kode in kode_item_bundel(kunci):
                with self.subTest(kunci=kunci, kode=kode):
                    self.assertIn(kode, kode_katalog)

    def test_bundel_dari_basis_data_lengkap_setelah_seed(self):
        call_command('seed_poli_bedah_penunjang', reviewer=REVIEWER)
        hasil = {b['kunci']: b for b in bundel_bedah()}
        self.assertEqual(set(hasil), set(BUNDEL_DOKUMEN))
        for kunci, bundel in hasil.items():
            with self.subTest(kunci):
                self.assertEqual(bundel['tidak_tersedia'], [])
                self.assertEqual([i['kode'] for i in bundel['item']], kode_item_bundel(kunci))
        mayor = {i['nama'] for i in hasil['PRA_OPERASI_MAYOR']['item']}
        self.assertIn('Rontgen Thorax PA (evaluasi pra-anestesi)', mayor)
        self.assertIn('EKG 12-Lead (usia ≥ 40 tahun atau dengan komorbid)', mayor)

    def test_bundel_melaporkan_item_yang_belum_dimuat(self):
        hasil = {b['kunci']: b for b in bundel_bedah()}
        self.assertEqual(hasil['PRA_OPERASI_MAYOR']['item'], [])
        self.assertEqual(len(hasil['PRA_OPERASI_MAYOR']['tidak_tersedia']), 11)

    def test_item_nonaktif_tidak_masuk_bundel(self):
        call_command('seed_poli_bedah_penunjang', reviewer=REVIEWER)
        ItemPenunjang.objects.filter(kode='bedah-hbsag').update(active=False)
        minor = next(b for b in bundel_bedah() if b['kunci'] == 'PRA_OPERASI_MINOR')
        self.assertIn('bedah-hbsag', minor['tidak_tersedia'])
        self.assertNotIn('bedah-hbsag', [i['kode'] for i in minor['item']])

    def test_item_lab_bertanda_spesimen(self):
        call_command('seed_poli_bedah_penunjang', reviewer=REVIEWER)
        minor = next(b for b in bundel_bedah() if b['kunci'] == 'PRA_OPERASI_MINOR')
        self.assertTrue(all(i['specimen'] for i in minor['item']))


def _item_pohon(node):
    yield from node.get('items', [])
    for anak in node.get('children', []):
        yield from _item_pohon(anak)
