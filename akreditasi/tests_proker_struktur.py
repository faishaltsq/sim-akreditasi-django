from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase

from akreditasi.models import UnitKerja
from akreditasi.proker_services.struktur import (
    JENJANG_NAMA, jalur_unit, terapkan_pemetaan, turunan_ids, ubah_struktur,
    usulan_pemetaan,
)
from akreditasi.tests_utils import make_unit


def _u(kode):
    return UnitKerja.objects.get(code=kode)


class StrukturProkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Migrasi sudah menyemai hierarki produksi (DIRUT, IRIN, FARM, ...); tes hanya menambah unit khusus.
        irin = _u('IRIN')
        bangsal = make_unit('BANGSAL-INTERNA', 'Bangsal Interna', level=4, parent=irin)
        make_unit('SUB-BANGSAL', 'Sub Bangsal', level=5, parent=bangsal)
        organisasi = make_unit('ORG-LAIN', 'Unit Organisasi Lain', level=2, parent=_u('DIRUT'))
        make_unit('ORPHAN-X', 'Unit Tanpa Induk Perencanaan', level=3, parent=organisasi)

    def _terapkan(self, **kw):
        return terapkan_pemetaan(usulan_pemetaan(), **kw)

    def test_aturan_p1(self):
        self._terapkan()
        self.assertEqual(JENJANG_NAMA[4], 'Unit/Bangsal')
        self.assertEqual((_u('DIRUT').jenjang_proker, _u('DIRUT').induk_proker), (1, None))
        for kode in ('KMKP', 'BID-YANMED', 'BID-KEP', 'BAG-FASILITAS'):
            self.assertEqual(_u(kode).jenjang_proker, 2, kode)
            self.assertEqual(_u(kode).induk_proker.code, 'DIRUT', kode)
        for kode, induk in (('IRIN', 'BID-YANMED'), ('SUB-IPSRS', 'BAG-FASILITAS'),
                            ('FARM', 'BID-PENJMED')):
            self.assertEqual(_u(kode).jenjang_proker, 3, kode)
            self.assertEqual(_u(kode).induk_proker.code, induk, kode)
        self.assertEqual(_u('BANGSAL-INTERNA').jenjang_proker, 4)
        self.assertEqual(_u('BANGSAL-INTERNA').induk_proker.code, 'IRIN')

    def test_sub_berinduk_l2_menjadi_l3(self):
        make_unit('SUB-BARU', 'Sub Baru', level=3, parent=_u('BID-KEP'))
        self._terapkan()
        self.assertEqual(_u('SUB-BARU').jenjang_proker, 3)
        self.assertEqual(_u('SUB-BARU').induk_proker.code, 'BID-KEP')

    def test_induk_tabel_tidak_ada_tidak_dipetakan(self):
        make_unit('HD', 'Hemodialisis', level=3, parent=_u('DIRUT'))
        UnitKerja.objects.filter(code='BID-PENJMED').delete()
        hasil = self._terapkan()
        self.assertIn('HD', hasil['tidak_dipetakan'])
        self.assertIsNone(_u('HD').jenjang_proker)
        self.assertEqual(_u('IGD').jenjang_proker, 3)

    def test_idempoten(self):
        self._terapkan()
        self.assertEqual(self._terapkan()['diubah'], 0)

    def test_manual_tidak_ditimpa(self):
        UnitKerja.objects.filter(code='IRIN').update(jenjang_proker=4, jenjang_proker_manual=True)
        hasil = self._terapkan()
        self.assertIn('IRIN', hasil['dilewati_manual'])
        self.assertEqual(_u('IRIN').jenjang_proker, 4)
        self.assertIsNone(_u('IRIN').induk_proker)

    def test_dry_run_tidak_menulis(self):
        hasil = self._terapkan(dry_run=True)
        self.assertGreater(hasil['diubah'], 0)
        self.assertFalse(UnitKerja.objects.exclude(jenjang_proker=None).exists())

    def test_usulan_tidak_menulis(self):
        usulan = usulan_pemetaan()
        self.assertTrue(usulan)
        self.assertEqual({'unit', 'jenjang', 'induk', 'alasan'}, set(usulan[0]))
        self.assertFalse(UnitKerja.objects.exclude(jenjang_proker=None).exists())

    def test_tidak_dipetakan_dilaporkan(self):
        hasil = self._terapkan()
        self.assertIn('ORPHAN-X', hasil['tidak_dipetakan'])
        self.assertIn('ORG-LAIN', hasil['tidak_dipetakan'])
        self.assertIn('SUB-BANGSAL', hasil['tidak_dipetakan'])

    def test_turunan_ids_penuh(self):
        self._terapkan()
        irin = _u('IRIN')
        make_unit('BANGSAL-X', 'Bangsal X', level=4, parent=irin)
        UnitKerja.objects.filter(code='BANGSAL-X').update(induk_proker=irin)
        UnitKerja.objects.filter(code='SUB-BANGSAL').update(induk_proker=_u('BANGSAL-INTERNA'))
        ids = turunan_ids(irin)
        self.assertLessEqual(
            {irin.pk, _u('BANGSAL-INTERNA').pk, _u('SUB-BANGSAL').pk, _u('BANGSAL-X').pk}, ids)
        self.assertNotIn(_u('FARM').pk, ids)

    def test_jalur_unit(self):
        self._terapkan()
        self.assertEqual([u.code for u in jalur_unit(_u('BANGSAL-INTERNA'))],
                         ['DIRUT', 'BID-YANMED', 'IRIN', 'BANGSAL-INTERNA'])

    def test_ubah_struktur_tolak_siklus(self):
        self._terapkan()
        yanmed = _u('BID-YANMED')
        # IRIN adalah turunan BID-YANMED; menjadikannya induk BID-YANMED adalah siklus.
        with self.assertRaises(ValidationError):
            ubah_struktur(yanmed, 2, _u('IRIN'))
        UnitKerja.objects.filter(pk=yanmed.pk).update(jenjang_proker=4)
        with self.assertRaises(ValidationError):
            ubah_struktur(_u('BID-YANMED'), 4, _u('IRIN'))

    def test_ubah_struktur_tolak_jenjang_induk_tidak_lebih_kecil(self):
        self._terapkan()
        with self.assertRaises(ValidationError):
            ubah_struktur(_u('IRIN'), 3, _u('FARM'))

    def test_ubah_struktur_tolak_jenjang_luar_rentang(self):
        self._terapkan()
        for j in (0, 5):
            with self.assertRaises(ValidationError):
                ubah_struktur(_u('IRIN'), j, _u('BID-YANMED'))

    def test_ubah_struktur_jenjang3_tanpa_induk(self):
        self._terapkan()
        with self.assertRaises(ValidationError):
            ubah_struktur(_u('IRIN'), 3, None)

    def test_ubah_struktur_induk_tanpa_jenjang(self):
        self._terapkan()
        with self.assertRaises(ValidationError):
            ubah_struktur(_u('IRIN'), 3, _u('ORPHAN-X'))

    def test_ubah_struktur_jenjang1_tanpa_induk(self):
        self._terapkan()
        with self.assertRaises(ValidationError):
            ubah_struktur(_u('DIRUT'), 1, _u('KMKP'))
        ubah_struktur(_u('ORPHAN-X'), 1, None)
        self.assertEqual(_u('ORPHAN-X').jenjang_proker, 1)

    def test_ubah_struktur_sukses_menandai_manual(self):
        self._terapkan()
        ubah_struktur(_u('IRIN'), 3, _u('BID-KEP'))
        irin = _u('IRIN')
        self.assertTrue(irin.jenjang_proker_manual)
        self.assertEqual(irin.induk_proker.code, 'BID-KEP')

    def test_perintah_dry_run(self):
        usulan = usulan_pemetaan()
        jumlah = {j: sum(1 for u in usulan if u['jenjang'] == j) for j in JENJANG_NAMA}
        self.assertEqual(jumlah[1], 1)
        self.assertGreater(jumlah[4], 0)
        out = StringIO()
        call_command('petakan_jenjang_proker', '--dry-run', stdout=out)
        baris = out.getvalue().splitlines()
        self.assertIn('Simulasi (tidak menulis).', baris)
        for j, nama in JENJANG_NAMA.items():
            self.assertIn(f'Jenjang {j} ({nama}): {jumlah[j]} unit', baris)
        self.assertIn('  - ORPHAN-X', baris)
        self.assertFalse(UnitKerja.objects.exclude(jenjang_proker=None).exists())

    def test_induk_manual_menentukan_anak(self):
        self._terapkan()
        ubah_struktur(_u('IRIN'), 4, _u('BID-YANMED'))
        UnitKerja.objects.filter(code='BANGSAL-INTERNA').update(
            jenjang_proker=None, induk_proker=None)
        hasil = self._terapkan()
        self.assertIn('IRIN', hasil['dilewati_manual'])
        self.assertIn('BANGSAL-INTERNA', hasil['tidak_dipetakan'])
        self.assertIsNone(_u('BANGSAL-INTERNA').jenjang_proker)
        self.assertNotIn('BANGSAL-INTERNA', [u['unit'].code for u in usulan_pemetaan()])

    def test_perintah_menulis(self):
        call_command('petakan_jenjang_proker', stdout=StringIO())
        self.assertEqual(_u('DIRUT').jenjang_proker, 1)
