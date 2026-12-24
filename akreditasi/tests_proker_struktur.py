from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase

from akreditasi.models import UnitKerja
from akreditasi.proker_services.struktur import (
    JENJANG_NAMA, cakupan_ids, jalur_unit, peta_cakupan, terapkan_pemetaan, turunan_ids, ubah_struktur,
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


class PoliDiBawahPoliTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Semaian migrasi: POLI-PD di bawah IRJ, POLI-JANTUNG di bawah POLI-PD.
        make_unit('POLI-ARITMIA', 'Poli Aritmia', level=5, parent=_u('POLI-JANTUNG'))
        make_unit('POLI-LAMA', 'Poli Nonaktif', level=4, parent=_u('POLI-PD'), is_active=False)
        bangsal = make_unit('BANGSAL-INTERNA', 'Bangsal Interna', level=4, parent=_u('IRIN'))
        make_unit('SUB-BANGSAL', 'Sub Bangsal', level=5, parent=bangsal)

    def _terapkan(self):
        return terapkan_pemetaan(usulan_pemetaan())

    def test_poli_di_bawah_poli_menjadi_l4_instalasi(self):
        self._terapkan()
        self.assertEqual(_u('POLI-JANTUNG').jenjang_proker, 4)
        self.assertEqual(_u('POLI-JANTUNG').induk_proker.code, 'IRJ')

    def test_poli_bertingkat_dua_menjadi_l4_instalasi(self):
        self._terapkan()
        self.assertEqual(_u('POLI-ARITMIA').jenjang_proker, 4)
        self.assertEqual(_u('POLI-ARITMIA').induk_proker.code, 'IRJ')

    def test_ruang_di_bawah_bangsal_tetap_tidak_dipetakan(self):
        hasil = self._terapkan()
        self.assertIn('SUB-BANGSAL', hasil['tidak_dipetakan'])

    def test_poli_mengikuti_induk_manual(self):
        UnitKerja.objects.filter(code='POLI-PD').update(
            jenjang_proker=4, induk_proker=_u('IGD'), jenjang_proker_manual=True)
        self._terapkan()
        self.assertEqual(_u('POLI-JANTUNG').jenjang_proker, 4)
        self.assertEqual(_u('POLI-JANTUNG').induk_proker.code, 'IGD')
        self.assertEqual(_u('POLI-ARITMIA').induk_proker.code, 'IGD')
        pd = _u('POLI-PD')
        self.assertEqual((pd.jenjang_proker, pd.induk_proker.code, pd.jenjang_proker_manual),
                         (4, 'IGD', True))

    def test_poli_nonaktif_tidak_dipetakan(self):
        hasil = self._terapkan()
        self.assertIn('POLI-LAMA', hasil['tidak_dipetakan'])
        self.assertIsNone(_u('POLI-LAMA').jenjang_proker)


class CakupanUnitTests(TestCase):
    def test_cakupan_menggabungkan_induk_proker_dan_parent(self):
        a = make_unit('CAK-A', 'A', level=3)
        b = make_unit('CAK-B', 'B', level=4, parent=a)          # anak organisasi
        c = make_unit('CAK-C', 'C', level=4)
        UnitKerja.objects.filter(pk=c.pk).update(induk_proker=a)  # anak induk_proker
        d = make_unit('CAK-D', 'D', level=5, parent=c)          # cucu lewat parent dari anak induk_proker
        e = make_unit('CAK-E', 'E', level=4)
        UnitKerja.objects.filter(pk=e.pk).update(induk_proker=b)  # cucu lewat induk_proker dari anak parent
        luar = make_unit('CAK-X', 'X', level=3)
        self.assertEqual(cakupan_ids(a), {a.pk, b.pk, c.pk, d.pk, e.pk})
        self.assertNotIn(luar.pk, cakupan_ids(a))

    def test_cakupan_tahan_siklus(self):
        a = make_unit('CAK-S1', 'S1', level=3)
        b = make_unit('CAK-S2', 'S2', level=4, parent=a)
        UnitKerja.objects.filter(pk=a.pk).update(induk_proker=b)
        self.assertEqual(cakupan_ids(a), {a.pk, b.pk})

    def test_induk_proker_mengalahkan_parent(self):
        instalasi = make_unit('CAK-IRJ', 'Instalasi', level=3)
        poli_x = make_unit('CAK-PX', 'Poli X', level=4, parent=instalasi)
        poli_y = make_unit('CAK-PY', 'Poli Y', level=5, parent=poli_x)
        UnitKerja.objects.filter(pk__in=[poli_x.pk, poli_y.pk]).update(induk_proker=instalasi)
        ruang_x = make_unit('CAK-RX', 'Ruang X', level=5, parent=poli_x)
        ruang_y = make_unit('CAK-RY', 'Ruang Y', level=6, parent=poli_y)
        peta = peta_cakupan([instalasi.pk, poli_x.pk, poli_y.pk])
        self.assertEqual(
            peta[instalasi.pk],
            {instalasi.pk, poli_x.pk, poli_y.pk, ruang_x.pk, ruang_y.pk})
        self.assertEqual(peta[poli_x.pk], {poli_x.pk, ruang_x.pk})
        self.assertEqual(peta[poli_y.pk], {poli_y.pk, ruang_y.pk})

    def test_cakupan_siklus_campuran_berhenti(self):
        a = make_unit('CAK-M1', 'M1', level=3)
        b = make_unit('CAK-M2', 'M2', level=4, parent=a)
        c = make_unit('CAK-M3', 'M3', level=5, parent=b)
        UnitKerja.objects.filter(pk=a.pk).update(induk_proker=c)
        self.assertEqual(cakupan_ids(a), {a.pk, b.pk, c.pk})
        self.assertEqual(cakupan_ids(c), {a.pk, b.pk, c.pk})
