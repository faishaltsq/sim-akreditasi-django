"""Tes model ValidasiDataIndikator dan field tenggat insiden (Task 4.1)."""
import datetime
import importlib

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from akreditasi.proker_models import ValidasiDataIndikator
from akreditasi.risiko_models import IndikatorMutu, InsidenKeselamatan
from akreditasi.tests_utils import make_user


def buat_insiden(**kwargs):
    return InsidenKeselamatan.objects.create(
        tanggal_kejadian=datetime.date(2027, 1, 5), jenis_insiden='KNC',
        tingkat_keparahan='MINOR', lokasi_kejadian='Bangsal',
        deskripsi_kejadian='Uji', **kwargs)


class FieldInsidenTests(TestCase):
    def test_isian_bawaan_insiden_baru(self):
        sebelum = timezone.now()
        insiden = buat_insiden()
        insiden.full_clean()  # jalur insiden_lapor memanggil full_clean
        self.assertGreaterEqual(insiden.dilaporkan_at, sebelum)
        self.assertIsNone(insiden.diketahui_at)
        self.assertEqual(insiden.grading, '')
        self.assertIsNone(insiden.grading_oleh)
        self.assertIsNone(insiden.grading_at)
        self.assertIsNone(insiden.investigasi_selesai_at)

    def test_kode_lama_tanpa_kolom_baru_tetap_dapat_menyimpan(self):
        # Saat deploy, kode lama masih melayani: INSERT-nya tidak menyebut kolom baru.
        contoh = buat_insiden()
        tabel = InsidenKeselamatan._meta.db_table
        kolom = ', '.join(
            connection.ops.quote_name(f.column) for f in InsidenKeselamatan._meta.concrete_fields
            if f.name not in ('id', 'dilaporkan_at', 'grading'))
        with connection.cursor() as kursor:
            kursor.execute(
                f'INSERT INTO {tabel} ({kolom}) SELECT {kolom} FROM {tabel} WHERE id = %s',
                [contoh.pk])
        baru = InsidenKeselamatan.objects.exclude(pk=contoh.pk).get()
        self.assertIsNotNone(baru.dilaporkan_at)
        self.assertEqual(baru.grading, '')

    def test_pilihan_grading(self):
        self.assertEqual(
            [k for k, _ in InsidenKeselamatan._meta.get_field('grading').choices],
            ['BIRU', 'HIJAU', 'KUNING', 'MERAH'])

    def test_isi_dilaporkan_at_dari_created_at(self):
        migrasi = importlib.import_module('akreditasi.migrations.0082_isi_dilaporkan_at')
        lama = buat_insiden()
        dibuat = timezone.now() - datetime.timedelta(days=400)
        InsidenKeselamatan.objects.filter(pk=lama.pk).update(created_at=dibuat)

        with self.assertNumQueries(1):
            migrasi.isi_dilaporkan_at(apps, None)

        lama.refresh_from_db()
        self.assertEqual(lama.dilaporkan_at, dibuat)
        self.assertIsNone(lama.diketahui_at)


class ValidasiDataIndikatorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.indikator = IndikatorMutu.objects.create(
            kode_indikator='T41-1', nama_indikator='Indikator Uji', jenis='IMU',
            dimensi_mutu='AMAN', numerator='n', denominator='d', target_nilai=90)
        cls.validator = make_user('t41_validator', 'STAF')
        cls.pengumpul = make_user('t41_pengumpul', 'STAF')
        cls.pengesah = make_user('t41_pengesah', 'KEPALA_UNIT')

    def isian(self, **kwargs):
        data = dict(
            indikator=self.indikator, tahun=2027, bulan=3, pemicu='BARU',
            metode='REABSTRAKSI', populasi=100, sampel=30, sesuai=27,
            status='TERVALIDASI', validator=self.validator, pengumpul=self.pengumpul)
        data.update(kwargs)
        return ValidasiDataIndikator(**data)

    def simpan(self, **kwargs):
        validasi = self.isian(**kwargs)
        validasi.save()
        return validasi

    def test_riwayat_validasi_terbaru_dahulu(self):
        lama = self.simpan(status='PERLU_KOREKSI')
        baru = self.simpan()
        ValidasiDataIndikator.objects.filter(pk=lama.pk).update(
            waktu=timezone.now() - datetime.timedelta(days=2))
        self.assertEqual(list(ValidasiDataIndikator.objects.all()), [baru, lama])

    def test_waktu_sama_yang_terakhir_dicatat_dahulu(self):
        pertama = self.simpan()
        kedua = self.simpan()
        ValidasiDataIndikator.objects.update(waktu=timezone.now())
        self.assertEqual(list(ValidasiDataIndikator.objects.all()), [kedua, pertama])

    def test_nilai_terpanjang_lolos_full_clean_dan_isian_bawaan(self):
        validasi = self.isian(
            pemicu='PERUBAHAN_DEFINISI', metode='VERIFIKASI_KASUS',
            status='MENUNGGU_PENGESAHAN')
        validasi.full_clean()
        validasi.save()
        validasi.refresh_from_db()
        self.assertEqual(validasi.penjelasan_kasus, [])
        self.assertIsNone(validasi.periode_mulai)
        self.assertIsNone(validasi.periode_selesai)
        self.assertIsNone(validasi.disahkan_oleh)
        self.assertIsNone(validasi.disahkan_at)
        self.assertIsNotNone(validasi.waktu)

    def test_bulan_hanya_1_sampai_12(self):
        for bulan in (1, 12):
            self.isian(bulan=bulan).full_clean()
        for bulan in (0, 13):
            with self.assertRaises(ValidationError) as galat:
                self.isian(bulan=bulan).full_clean()
            self.assertIn('bulan', galat.exception.message_dict)
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.simpan(bulan=bulan)

    def test_nomor_berita_acara_unik_bila_terisi(self):
        self.simpan()
        self.simpan()  # dua nomor kosong boleh
        self.simpan(nomor_berita_acara='BAV-UJI-2027-001')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.simpan(nomor_berita_acara='BAV-UJI-2027-001')

    def test_riwayat_bertahan_saat_akun_dihapus(self):
        validasi = self.simpan(disahkan_oleh=self.pengesah, disahkan_at=timezone.now())
        for akun in (self.validator, self.pengumpul, self.pengesah):
            akun.delete()
        validasi.refresh_from_db()
        self.assertIsNone(validasi.validator)
        self.assertIsNone(validasi.pengumpul)
        self.assertIsNone(validasi.disahkan_oleh)
        self.assertIsNotNone(validasi.disahkan_at)
