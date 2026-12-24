from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang
from klinis.services.penunjang_catalogue import item_snapshot, orderable_items

REVIEWER = 'dr-peninjau-kardio'
SOURCE_VERSION = 'SPEC-2026-12-01-POLI-JANTUNG'
PER_TINGKAT = {
    'Laboratorium': 14,
    'Radiologi & Pencitraan': 7,
    'Penunjang Kardiologi': 8,
    'Tindakan Invasif': 3,
}
NAMA_WAJIB = (
    'hs-Troponin I / Troponin T',
    'ApoB & Lipoprotein(a)',
    'Cardiac MRI (CMR)',
    'Ekokardiografi Transtorakal (TTE)',
    'ABI (Ankle Brachial Index)',
    'Pemasangan Pacu Jantung',
)


class SeedPoliJantungPenunjangTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reviewer = get_user_model().objects.create_user(username=REVIEWER, password='uji-kardio-2026')
        for kode, nama in (('LAB-BDRS', 'Laboratorium'), ('RAD', 'Radiologi'),
                           ('POLI-JANTUNG', 'Poli Jantung')):
            UnitKerja.objects.get_or_create(code=kode, defaults={'name': nama, 'level': 3})

    def seed(self):
        call_command('seed_poli_jantung_penunjang', reviewer=REVIEWER)

    def item_kardio(self):
        return ItemPenunjang.objects.filter(kode__startswith='kardio-')

    def test_impor_dua_kali_tanpa_duplikat(self):
        self.seed()
        jumlah_item = self.item_kardio().count()
        jumlah_kategori = KategoriPenunjang.objects.filter(kode__startswith='kardio-').count()
        self.assertGreater(jumlah_item, 0)
        self.seed()
        self.assertEqual(self.item_kardio().count(), jumlah_item)
        self.assertEqual(KategoriPenunjang.objects.filter(kode__startswith='kardio-').count(),
                         jumlah_kategori)
        self.assertEqual(self.item_kardio().filter(active=True).count(), jumlah_item)

    def test_seluruh_item_spec_ada(self):
        self.seed()
        items = self.item_kardio()
        self.assertEqual(items.count(), sum(PER_TINGKAT.values()))
        for tingkat, jumlah in PER_TINGKAT.items():
            self.assertEqual(items.filter(group__parent__parent__nama=tingkat).count(), jumlah, tingkat)
        for nama in NAMA_WAJIB:
            self.assertTrue(items.filter(nama=nama).exists(), nama)
        self.assertEqual(set(items.filter(jenis_order='LAB').values_list('destination__code', flat=True)),
                         {'LAB-BDRS'})
        self.assertEqual(set(items.filter(jenis_order='RADIOLOGI').values_list('destination__code', flat=True)),
                         {'RAD'})
        self.assertEqual(set(items.exclude(jenis_order__in=['LAB', 'RADIOLOGI'])
                             .values_list('destination__code', flat=True)), {'POLI-JANTUNG'})
        for item in items:
            self.assertEqual(item.group.level, 3, item.kode)
            self.assertTrue(item.active, item.kode)
            self.assertIsNotNone(item.reviewed_by_id, item.kode)
            self.assertEqual(item.source_version, SOURCE_VERSION, item.kode)
            harapan = {'required': ['specimen']} if item.jenis_order == 'LAB' else {'required': []}
            self.assertEqual(item.preparation_schema, harapan, item.kode)

    def test_ekg_jantung_tidak_ke_igd(self):
        self.seed()
        ekg = ItemPenunjang.objects.get(kode='kardio-ekg-12-lead')
        self.assertEqual(ekg.jenis_order, 'EKG')
        self.assertEqual(ekg.destination.code, 'POLI-JANTUNG')
        self.assertFalse(self.item_kardio().filter(destination__code='IGD').exists())

    def test_tanpa_unit_gagal_tanpa_menulis(self):
        UnitKerja.objects.filter(code__in=('RAD', 'RAD-IMAGING')).delete()
        with self.assertRaisesMessage(CommandError, 'RAD'):
            self.seed()
        self.assertEqual(self.item_kardio().count(), 0)
        self.assertEqual(KategoriPenunjang.objects.filter(kode__startswith='kardio-').count(), 0)

    def test_item_dapat_diorder(self):
        self.seed()
        tersedia = {item.kode for item in orderable_items()}
        items = list(self.item_kardio())
        self.assertEqual(len(items), sum(PER_TINGKAT.values()))
        for item in items:
            self.assertIn(item.kode, tersedia)
            snapshot = item_snapshot(item)
            self.assertEqual(len(snapshot['path']), 3, item.kode)
            self.assertEqual(snapshot['path'][0]['kode'], item.group.parent.parent.kode, item.kode)
            self.assertEqual(snapshot['destination_id'], item.destination_id, item.kode)
            self.assertEqual(snapshot['source_version'], SOURCE_VERSION, item.kode)
