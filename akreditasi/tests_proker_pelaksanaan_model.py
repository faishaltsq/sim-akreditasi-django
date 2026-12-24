"""Tes model Tahap 8-9: pelaksanaan kegiatan, rapat monev, RTL, pemilik bukti, dan salinan EP."""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from akreditasi.models import Category, EvidenceFile, Framework, IndikatorMutu, StandardItem
from akreditasi.proker_models import (
    BuktiProker, KegiatanProker, PelaksanaanKegiatan, ProgramKerja, RapatMonev,
    RencanaTindakLanjut,
)
from akreditasi.proker_services import bukti
from akreditasi.proker_services import kegiatan as layanan_kegiatan
from akreditasi.risiko_models import InsidenKeselamatan, RisikoUnit
from akreditasi.tests_utils import make_unit, make_user


class Dasar(TestCase):
    def setUp(self):
        self.unit = make_unit(name='Bangsal Uji', code='BGS-UJI')
        self.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=2027, nomor='RK-UNIT-BGS-UJI-2027-01')
        self.kegiatan = KegiatanProker.objects.create(program=self.program, rincian='Rapat mutu')

    def pelaksanaan(self, **isi):
        data = {'kegiatan': self.kegiatan, 'bulan': 3, 'status': 'DILAKUKAN'}
        data.update(isi)
        return PelaksanaanKegiatan(**data)

    def rapat(self, **isi):
        data = {'program': self.program, 'jenis': 'BULANAN', 'tahun': 2027, 'bulan': 3,
                'tanggal': date(2027, 4, 2)}
        data.update(isi)
        return RapatMonev(**data)

    def indikator(self):
        return IndikatorMutu.objects.create(
            nama_indikator='IMUT uji', kode_indikator='IMU-UJI', unit=self.unit, jenis='IMU',
            target_nilai=100)

    def insiden(self):
        return InsidenKeselamatan.objects.create(
            unit=self.unit, tanggal_kejadian=date(2027, 3, 1), jenis_insiden='KNC',
            tingkat_keparahan='MINOR', lokasi_kejadian='Ruang', deskripsi_kejadian='x')

    def rtl(self, **isi):
        data = {'program': self.program, 'tahun': 2027, 'bulan': 4, 'pemicu': 'MANUAL'}
        data.update(isi)
        return RencanaTindakLanjut(**data)

    def galat(self, obj):
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        return ctx.exception.message_dict

    def ditolak_db(self, obj):
        with self.assertRaises(IntegrityError), transaction.atomic():
            obj.save()


class PelaksanaanTests(Dasar):
    def test_alasan_wajib_bila_tidak_dilakukan(self):
        for alasan in ('', '   '):
            with self.subTest(alasan=alasan):
                galat = self.galat(self.pelaksanaan(status='TIDAK_DILAKUKAN', alasan=alasan))
                self.assertEqual(list(galat), ['alasan'])
        self.pelaksanaan(status='TIDAK_DILAKUKAN', alasan='Libur').full_clean()
        self.pelaksanaan().full_clean()

    def test_pelaksanaan_unik_per_bulan(self):
        self.pelaksanaan().save()
        self.ditolak_db(self.pelaksanaan(status='TIDAK_DILAKUKAN', alasan='x'))
        self.pelaksanaan(bulan=4).save()
        self.assertEqual(self.kegiatan.pelaksanaan.count(), 2)

    def test_bulan_di_luar_1_12_ditolak(self):
        for bulan in (0, 13):
            with self.subTest(bulan=bulan):
                self.assertIn('bulan', self.galat(self.pelaksanaan(bulan=bulan)))
                self.ditolak_db(self.pelaksanaan(bulan=bulan))

    def test_realisasi_biaya_negatif_atau_tak_terbaca(self):
        galat = self.galat(self.pelaksanaan(realisasi_biaya=Decimal('-0.01')))
        self.assertEqual(list(galat), ['realisasi_biaya'])
        # Teks yang gagal diurai menjadi galat field, bukan TypeError.
        self.assertEqual(
            list(self.galat(self.pelaksanaan(realisasi_biaya='abc'))), ['realisasi_biaya'])
        self.pelaksanaan(realisasi_biaya=Decimal('0')).full_clean()
        self.pelaksanaan(realisasi_biaya=Decimal('999999999999')).full_clean()

    def test_hapus_kegiatan_bersama_pelaksanaan_ditolak(self):
        kepala = make_user('t61_kepala', 'KEPALA_UNIT', unit=self.unit)
        self.pelaksanaan().save()
        with self.assertRaisesMessage(layanan_kegiatan.KegiatanDitolak, 'pelaksanaan'):
            layanan_kegiatan.hapus_kegiatan(self.program, self.kegiatan.pk, kepala)
        self.assertTrue(KegiatanProker.objects.filter(pk=self.kegiatan.pk).exists())
        with self.assertRaises(ProtectedError):
            self.kegiatan.delete()


class RapatMonevTests(Dasar):
    def test_rapat_bulanan_unik_per_bulan(self):
        self.rapat().save()
        self.ditolak_db(self.rapat())
        self.rapat(bulan=4).save()
        self.rapat(tahun=2026).save()

    def test_rtm_unik_per_triwulan(self):
        isi = {'jenis': 'RTM_TRIWULAN', 'bulan': None, 'triwulan': 1}
        self.rapat(**isi).save()
        self.ditolak_db(self.rapat(**isi))
        self.rapat(**{**isi, 'triwulan': 2}).save()

    def test_periode_harus_sesuai_jenis(self):
        kasus = (
            ({'bulan': None}, 'bulan'),
            ({'bulan': 13}, 'bulan'),
            ({'triwulan': 1}, 'triwulan'),
            ({'jenis': 'RTM_TRIWULAN', 'bulan': None}, 'triwulan'),
            ({'jenis': 'RTM_TRIWULAN', 'bulan': None, 'triwulan': 5}, 'triwulan'),
            ({'jenis': 'RTM_TRIWULAN', 'triwulan': 1}, 'bulan'),
        )
        for isi, kolom in kasus:
            with self.subTest(isi=isi):
                self.assertIn(kolom, self.galat(self.rapat(**isi)))
                self.ditolak_db(self.rapat(**isi))

    def test_periode_teks_kosong_menjadi_null(self):
        obj = self.rapat(jenis='RTM_TRIWULAN', bulan='', triwulan=1)
        obj.full_clean()
        obj.save()
        self.assertIsNone(obj.bulan)
        obj = self.rapat(triwulan='')
        obj.full_clean()
        obj.save()
        self.assertIsNone(obj.triwulan)
        self.assertEqual(list(self.galat(self.rapat(bulan=''))), ['bulan'])


class RencanaTindakLanjutTests(Dasar):
    def test_rtl_merah_2_bulan_unik_per_indikator_bulan_kedua(self):
        isi = {'pemicu': 'MERAH_2_BULAN', 'indikator': self.indikator()}
        self.rtl(**isi).save()
        self.ditolak_db(self.rtl(**isi))
        self.rtl(**isi, bulan=5).save()
        self.rtl(**isi, tahun=2026).save()

    def test_rtl_insiden_unik_per_program(self):
        isi = {'pemicu': 'INSIDEN_KUNING_MERAH', 'insiden': self.insiden()}
        self.rtl(**isi).save()
        self.ditolak_db(self.rtl(**isi, bulan=5))

    def test_rtl_manual_boleh_ganda(self):
        indikator, insiden = self.indikator(), self.insiden()
        for _ in range(2):
            obj = self.rtl(indikator=indikator, insiden=insiden)
            obj.full_clean()
            obj.save()
        self.assertEqual(self.program.rtl.count(), 2)
        self.assertEqual(obj.status, 'TERBUKA')
        self.assertEqual(obj.akar_masalah, [])

    def test_pemicu_otomatis_wajib_rujukannya(self):
        self.assertIn('indikator', self.galat(self.rtl(pemicu='MERAH_2_BULAN')))
        self.assertIn('insiden', self.galat(self.rtl(pemicu='INSIDEN_KUNING_MERAH')))
        indikator = self.indikator()
        galat = self.galat(self.rtl(pemicu='MERAH_2_BULAN', indikator=indikator, bulan=None))
        self.assertIn('bulan', galat)
        self.ditolak_db(self.rtl(pemicu='MERAH_2_BULAN', indikator=indikator, bulan=None))

    def test_bulan_teks_kosong_menjadi_null(self):
        obj = self.rtl(bulan='')
        obj.full_clean()
        obj.save()
        self.assertIsNone(obj.bulan)

    def test_bulan_rtl_di_luar_1_12_ditolak_db(self):
        for bulan in (0, 13):
            with self.subTest(bulan=bulan):
                self.assertIn('bulan', self.galat(self.rtl(bulan=bulan)))
                self.ditolak_db(self.rtl(bulan=bulan))
        for bulan in (None, 1, 12):
            self.rtl(bulan=bulan).save()

    def test_akar_masalah_harus_daftar_teks(self):
        for nilai in ('x', {'a': 1}, [1], None):
            with self.subTest(nilai=nilai):
                self.assertIn('akar_masalah', self.galat(self.rtl(akar_masalah=nilai)))
        self.rtl(akar_masalah=['Mengapa 1', 'Mengapa 2']).full_clean()

    def test_hapus_rujukan_tidak_menghapus_rtl(self):
        indikator, insiden = self.indikator(), self.insiden()
        risiko = RisikoUnit.objects.create(unit=self.unit, dampak=1, probabilitas=1)
        merah = self.rtl(pemicu='MERAH_2_BULAN', indikator=indikator, risiko=risiko)
        merah.save()
        ikp = self.rtl(pemicu='INSIDEN_KUNING_MERAH', insiden=insiden)
        ikp.save()
        for obj in (indikator, insiden, risiko):
            obj.delete()
        merah.refresh_from_db()
        ikp.refresh_from_db()
        self.assertEqual((merah.indikator_id, merah.risiko_id, ikp.insiden_id), (None, None, None))
        # RTL yang kehilangan rujukannya tetap dapat disunting.
        merah.full_clean()
        ikp.full_clean()


class BuktiDanEPTests(Dasar):
    def setUp(self):
        super().setUp()
        self.pl = self.pelaksanaan()
        self.pl.save()
        self.rp = self.rapat()
        self.rp.save()

    def test_bukti_pemilik_pelaksanaan_dan_rapat(self):
        lain = make_user(
            'lain', 'KEPALA_UNIT', unit=make_unit(name='Bangsal Lain', code='BGS-LAIN'))
        for kolom, pemilik in (('pelaksanaan', self.pl), ('rapat', self.rp)):
            with self.subTest(kolom=kolom):
                obj = BuktiProker.objects.create(jenis='NOTULEN', nama='n.pdf', **{kolom: pemilik})
                self.assertEqual(list(pemilik.bukti.all()), [obj])
                self.assertEqual(bukti.unit_pemilik(obj), self.unit)
                self.assertFalse(bukti.bisa_akses_bukti(lain, obj))
        for isi in ({'pelaksanaan': self.pl, 'rapat': self.rp},
                    {'pelaksanaan': self.pl, 'program': self.program},
                    {'rapat': self.rp, 'program': self.program}, {}):
            with self.subTest(isi=list(isi)):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    BuktiProker.objects.create(jenis='NOTULEN', nama='x', **isi)

    def test_evidencefile_sumber_dihapus_bawaan_false_dan_salinan_ep_null(self):
        berkas = EvidenceFile.objects.create(file_name='a.pdf')
        berkas.refresh_from_db()
        self.assertIs(berkas.sumber_dihapus, False)
        self.assertIs(EvidenceFile._meta.get_field('sumber_dihapus').db_default, False)
        obj = BuktiProker.objects.create(jenis='NOTULEN', nama='n.pdf', rapat=self.rp)
        self.assertIsNone(obj.salinan_ep)
        obj.salinan_ep = berkas
        obj.save()
        self.assertEqual(list(berkas.sumber_proker.all()), [obj])
        berkas.delete()
        obj.refresh_from_db()
        self.assertIsNone(obj.salinan_ep_id)
