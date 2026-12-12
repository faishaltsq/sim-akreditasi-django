"""Task 3.1: model sumber regulasi, tautan regulasi eksternal, kelengkapan unit."""
from django.db import IntegrityError, transaction
from django.test import TestCase

from django.urls import reverse

from akreditasi import pusat_berkas as pb
from akreditasi.models import (
    EvidenceFile, TautanKelengkapanUnit, TautanRegulasiEksternal,
)
from akreditasi.tests_pusat_berkas import PusatBerkasBase, berkas


class ModelRegulasiTest(TestCase):
    def _berkas(self, nama='a.pdf', **kw):
        return EvidenceFile.objects.create(file_name=nama, **kw)

    def test_sumber_regulasi_bawaan_kosong_dan_pilihan_dua(self):
        berkas = self._berkas(kelompok='REGULASI')
        self.assertEqual(berkas.sumber_regulasi, '')
        pilihan = EvidenceFile._meta.get_field('sumber_regulasi').choices
        self.assertEqual(
            list(pilihan),
            [('', 'Belum dikelompokkan'), ('EKSTERNAL', 'Eksternal'), ('INTERNAL', 'Internal')],
        )

    def test_tautan_regulasi_dicabut_boleh_menunjuk_pengganti(self):
        baru = TautanRegulasiEksternal.objects.create(
            judul='UU Baru', nomor='UU 17/2023', status='BERLAKU', urutan=2)
        lama = TautanRegulasiEksternal.objects.create(
            judul='UU Lama', nomor='UU 36/2009', status='DICABUT', pengganti=baru, urutan=1)
        self.assertEqual(lama.pengganti, baru)
        self.assertEqual(list(baru.menggantikan.all()), [lama])
        self.assertEqual(
            list(TautanRegulasiEksternal.objects.values_list('pk', flat=True)),
            [lama.pk, baru.pk])
        baru.delete()
        lama.refresh_from_db()
        self.assertIsNone(lama.pengganti)

    def test_kelengkapan_unik_per_unit_kategori_berkas(self):
        berkas = self._berkas()
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='FORMULIR_RM', berkas=berkas)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TautanKelengkapanUnit.objects.create(
                unit_kode='POLI-BEDAH', kategori='FORMULIR_RM', berkas=berkas)
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='KREDENSIAL', berkas=berkas)
        self.assertEqual(berkas.kelengkapan_unit.count(), 2)
        self.assertEqual(
            [k for k, _ in TautanKelengkapanUnit._meta.get_field('kategori').choices],
            ['KREDENSIAL', 'FORMULIR_RM', 'LOGBOOK_INVENTARIS', 'MUTU_KESELAMATAN'])

    def test_migrasi_aditif_berkas_lama_tidak_berubah(self):
        lama = self._berkas(nama='lama.pdf', kelompok='SOP')
        lama.refresh_from_db()
        self.assertEqual(lama.sumber_regulasi, '')
        self.assertEqual(lama.kelompok, 'SOP')
        self.assertEqual(lama.status, 'VALID')


class TabUnggahTest(PusatBerkasBase):
    """Task 3.2: empat tab Pusat Berkas dan sumber regulasi pada unggahan."""

    def _unggah_tab(self, tab, nama='uji.pdf', user=None):
        c = self.masuk(user or self.admin)
        return c.post(reverse('akreditasi:pusat_berkas_unggah'),
                      {'tab': tab, 'berkas': [berkas(nama)]}, follow=True)

    def _daftar(self, query):
        return self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas') + query)

    def test_unggah_ke_tab_eksternal_menyimpan_kelompok_regulasi_sumber_eksternal(self):
        self._unggah_tab('REGULASI_EKSTERNAL', 'ext.pdf')
        f = EvidenceFile.objects.get(file_name='ext.pdf')
        self.assertEqual((f.kelompok, f.sumber_regulasi), ('REGULASI', 'EKSTERNAL'))

    def test_unggah_ke_tab_internal_menyimpan_sumber_internal(self):
        r = self._unggah_tab('REGULASI_INTERNAL', 'int.pdf')
        f = EvidenceFile.objects.get(file_name='int.pdf')
        self.assertEqual((f.kelompok, f.sumber_regulasi), ('REGULASI', 'INTERNAL'))
        self.assertContains(r, 'int.pdf')

    def test_tab_internal_menampilkan_berkas_lama_bersumber_kosong(self):
        EvidenceFile.objects.create(file_name='lama-kosong.pdf', kelompok='REGULASI')
        EvidenceFile.objects.create(file_name='baru-internal.pdf', kelompok='REGULASI',
                                    sumber_regulasi='INTERNAL')
        r = self._daftar('?tab=REGULASI_INTERNAL')
        self.assertContains(r, 'lama-kosong.pdf')
        self.assertContains(r, 'baru-internal.pdf')

    def test_tab_eksternal_tidak_menampilkan_berkas_internal(self):
        EvidenceFile.objects.create(file_name='lama-kosong.pdf', kelompok='REGULASI')
        EvidenceFile.objects.create(file_name='baru-internal.pdf', kelompok='REGULASI',
                                    sumber_regulasi='INTERNAL')
        EvidenceFile.objects.create(file_name='baru-eksternal.pdf', kelompok='REGULASI',
                                    sumber_regulasi='EKSTERNAL')
        r = self._daftar('?tab=REGULASI_EKSTERNAL')
        self.assertContains(r, 'baru-eksternal.pdf')
        self.assertNotContains(r, 'baru-internal.pdf')
        self.assertNotContains(r, 'lama-kosong.pdf')

    def test_tab_pedoman_dan_sop_tidak_menyimpan_sumber(self):
        self._unggah_tab('PEDOMAN', 'ped.pdf')
        self._unggah_tab('SOP', 'sop.pdf')
        ped = EvidenceFile.objects.get(file_name='ped.pdf')
        sop = EvidenceFile.objects.get(file_name='sop.pdf')
        self.assertEqual((ped.kelompok, ped.sumber_regulasi), ('PEDOMAN', ''))
        self.assertEqual((sop.kelompok, sop.sumber_regulasi), ('SOP', ''))

    def test_tab_tidak_dikenal_jatuh_ke_bawaan(self):
        self.assertEqual(pb.tab_valid('NGAWUR'), 'REGULASI_INTERNAL')
        self.assertEqual(pb.tab_valid(None), 'REGULASI_INTERNAL')
        self.assertEqual(pb.tab_valid('SOP'), 'SOP')
        r = self._daftar('?tab=NGAWUR')
        self.assertEqual(r.context['tab'], 'REGULASI_INTERNAL')
        self.assertEqual([t[0] for t in pb.TAB], [
            'REGULASI_EKSTERNAL', 'REGULASI_INTERNAL', 'PEDOMAN', 'SOP'])

    def test_post_lama_kelompok_regulasi_tetap_berfungsi(self):
        self.unggah([berkas('lama.pdf')], kelompok='REGULASI')
        f = EvidenceFile.objects.get(file_name='lama.pdf')
        self.assertEqual((f.kelompok, f.sumber_regulasi), ('REGULASI', ''))

    def test_hanya_pengelola_dapat_mengunggah(self):
        r = self.masuk(self.staf).post(
            reverse('akreditasi:pusat_berkas_unggah'),
            {'tab': 'REGULASI_EKSTERNAL', 'berkas': [berkas('x.pdf')]})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(EvidenceFile.objects.filter(file_name='x.pdf').exists())
