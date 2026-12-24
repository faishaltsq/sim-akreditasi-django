"""Tes model Tahap 7: sasaran BSC, kegiatan, RAB, TOR, pemilik bukti, dan seed master."""
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

from akreditasi.models import Category, Framework, IndikatorMutu, StandardItem
from akreditasi.proker_models import (
    BuktiProker, ItemRAB, KegiatanProker, MasalahUnit, ProgramIndikator, ProgramKerja,
    SasaranBSC, TorKegiatan,
)
from akreditasi.proker_services import bukti
from akreditasi.tests_utils import make_unit, make_user

KUTIPAN = Path(settings.BASE_DIR) / 'docs' / 'sumber' / '2026-12-12-kutipan-proker-v5.md'


def _baris_sumber():
    """Sel tabel Bab 4 (baris 182-185 kutipan); " / " adalah pemisah baris di dalam sel."""
    baris = KUTIPAN.read_text(encoding='utf-8').splitlines()[181:185]
    return [[sel.strip() for sel in b.strip().strip('|').split('|')] for b in baris]


class DasarPerencanaan(TestCase):
    def setUp(self):
        self.unit = make_unit(name='Bangsal Uji', code='BGS-UJI')
        self.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=2027, nomor='RK-UNIT-BGS-UJI-2027-01')

    def kegiatan(self, **isi):
        return KegiatanProker.objects.create(program=self.program, **isi)


class KegiatanProkerTests(DasarPerencanaan):
    def test_jadwal_bulan_di_luar_1_12_ditolak(self):
        for jadwal in ([0], [13], [1, 1], ['1'], [True], [1.5], '1,2', None):
            with self.subTest(jadwal=jadwal):
                with self.assertRaises(ValidationError) as ctx:
                    KegiatanProker(program=self.program, jadwal_bulan=jadwal).full_clean()
                self.assertIn('jadwal_bulan', ctx.exception.message_dict)
        KegiatanProker(program=self.program, jadwal_bulan=list(range(1, 13))).full_clean()
        KegiatanProker(program=self.program).full_clean()  # tanpa jadwal dan perspektif sah

    def test_hapus_rujukan_tidak_menghapus_kegiatan(self):
        masalah = MasalahUnit.objects.create(program=self.program, judul='Jatuh')
        indikator = IndikatorMutu.objects.create(
            nama_indikator='IMUT uji', kode_indikator='IMU-UJI', unit=self.unit, jenis='IMU',
            target_nilai=100)
        pi = ProgramIndikator.objects.create(program=self.program, indikator=indikator)
        sasaran = SasaranBSC.objects.create(kode='BSC-X', perspektif='KEUANGAN', sasaran='x')
        user = make_user('pj', 'STAF', unit=self.unit)
        k = self.kegiatan(
            masalah=masalah, program_indikator=pi, sasaran_bsc=sasaran, pj_user=user)
        for obj in (masalah, pi, sasaran, user):
            obj.delete()
        k.refresh_from_db()
        self.assertEqual(
            (k.masalah_id, k.program_indikator_id, k.sasaran_bsc_id, k.pj_user_id),
            (None, None, None, None))

    def test_ep_terkait_memakai_standard_item(self):
        fw = Framework.objects.create(name='FW uji')
        kategori = Category.objects.create(framework=fw, code='PMKP', name='PMKP')
        ep = StandardItem.objects.create(
            category=kategori, sub_standard='PMKP 1', code='PMKP 1 EP a', description='x')
        k = self.kegiatan()
        k.ep_terkait.add(ep)
        self.assertEqual(list(ep.kegiatan_proker.all()), [k])


class ItemRABTests(DasarPerencanaan):
    def item(self, **isi):
        data = {'kegiatan': self.kegiatan(), 'uraian': 'Konsumsi', 'satuan': 'paket',
                'volume': Decimal('3'), 'harga_satuan': Decimal('150000')}
        data.update(isi)
        return ItemRAB(**data)

    def test_total_item_rab(self):
        item = self.item()
        item.save()
        item.refresh_from_db()
        self.assertEqual(item.total, Decimal('450000'))

    def test_nilai_batas_muat_dan_volume_dua_desimal(self):
        item = self.item(volume=Decimal('2.25'), harga_satuan=Decimal('999999999999'))
        item.full_clean()
        item.save()
        item.refresh_from_db()
        self.assertEqual((item.volume, item.harga_satuan),
                         (Decimal('2.25'), Decimal('999999999999')))

    def test_nilai_negatif_atau_terlalu_besar_ditolak_dengan_kunci_kolom(self):
        for kolom, nilai in (('volume', Decimal('-1')), ('harga_satuan', Decimal('-0.01')),
                             ('harga_satuan', Decimal('1000000000000'))):
            with self.subTest(kolom=kolom, nilai=nilai):
                with self.assertRaises(ValidationError) as ctx:
                    self.item(**{kolom: nilai}).full_clean()
                self.assertEqual(list(ctx.exception.message_dict), [kolom])


class TorDanBuktiTests(DasarPerencanaan):
    def setUp(self):
        super().setUp()
        self.tor = TorKegiatan.objects.create(kegiatan=self.kegiatan())

    def test_tor_satu_per_kegiatan(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            TorKegiatan.objects.create(kegiatan=self.tor.kegiatan)

    def test_bukti_satu_pemilik_mencakup_tor(self):
        obj = BuktiProker.objects.create(jenis='TOR', nama='tor.pdf', tor=self.tor)
        self.assertEqual(list(self.tor.bukti.all()), [obj])
        masalah = MasalahUnit.objects.create(program=self.program, judul='x')
        for lain in ({'program': self.program}, {'masalah': masalah}):
            with self.subTest(lain=list(lain)):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    BuktiProker.objects.create(jenis='TOR', nama='x', tor=self.tor, **lain)

    def test_unit_pemilik_bukti_tor(self):
        obj = BuktiProker.objects.create(jenis='TOR', nama='tor.pdf', tor=self.tor)
        self.assertEqual(bukti.unit_pemilik(obj), self.unit)
        lain = make_user(
            'lain', 'KEPALA_UNIT', unit=make_unit(name='Bangsal Lain', code='BGS-LAIN'))
        self.assertFalse(bukti.bisa_akses_bukti(lain, obj))


class SeedProkerMasterTests(TestCase):
    def jalankan(self):
        keluaran = StringIO()
        call_command('seed_proker_master', stdout=keluaran)
        return keluaran.getvalue()

    def test_seed_master_idempoten_4_sasaran_teks_persis(self):
        self.assertIn('4 dibuat, 0 diperbarui, 0 tetap', self.jalankan())
        self.assertIn('0 dibuat, 0 diperbarui, 4 tetap', self.jalankan())

        rows = list(SasaranBSC.objects.all())
        self.assertEqual([r.kode for r in rows], ['BSC-KEU', 'BSC-PEL', 'BSC-PBI', 'BSC-PP'])
        self.assertEqual(
            [r.perspektif for r in rows],
            ['KEUANGAN', 'PELANGGAN', 'PROSES_BISNIS_INTERNAL', 'PEMBELAJARAN_PERTUMBUHAN'])
        for row, (perspektif, sasaran, kpi, target, ep) in zip(rows, _baris_sumber()):
            with self.subTest(kode=row.kode):
                self.assertEqual(row.get_perspektif_display(), perspektif.replace(' / ', ' '))
                self.assertEqual(
                    (row.sasaran, row.kpi, row.target_teks, row.ep_teks),
                    (sasaran, kpi, target, ep.replace('; / ', '; ')))
                self.assertTrue(row.aktif)
        # Penjaga bila berkas sumber ikut berubah.
        self.assertEqual(rows[0].ep_teks, 'TKRS 3 EP 1\u20133; TKRS 4 EP 1\u20132')
        self.assertEqual(rows[2].ep_teks, 'PMKP 4, 8; MRMIK 5; MFK 4')

    def test_seed_memperbaiki_teks_tanpa_menyalakan_baris_nonaktif(self):
        self.jalankan()
        SasaranBSC.objects.filter(kode='BSC-KEU').update(aktif=False, kpi='salah')
        SasaranBSC.objects.filter(kode='BSC-PEL').update(aktif=False)
        self.assertIn('0 dibuat, 1 diperbarui, 3 tetap', self.jalankan())
        keu = SasaranBSC.objects.get(kode='BSC-KEU')
        self.assertTrue(keu.kpi.startswith('Cost Recovery Rate'))
        self.assertFalse(keu.aktif)
        self.assertFalse(SasaranBSC.objects.get(kode='BSC-PEL').aktif)
