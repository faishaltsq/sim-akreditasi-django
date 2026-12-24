"""Operasi produksi sekali jalan: hapus dua berkas uji unggah Program Kerja. Tanpa jaringan."""
import os
import re
from io import StringIO
from unittest import mock

import requests
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from akreditasi import unggah_langsung as ul
from akreditasi.models import AuditLog, EvidenceFile, UnitKerja
from akreditasi.proker_models import BuktiProker, ProgramKerja
from akreditasi.tests_utils import make_unit, make_user

BASIS = 'https://contoh.test'
KUNCI = 'kunci-service-rahasia'
BUCKET = 'bukti-uji'
PERINTAH = 'hapus_berkas_uji_proker'
PDF = 'proker-bukti/82a6c8027637_Contoh_uji_unggah_6_MB_m.pdf'
MP4 = 'proker-bukti/23b6408648b9_Contoh_uji_unggah_20_MB.mp4'
LAIN = 'proker-bukti/000000000000_Notulen.pdf'


class Balasan:
    def __init__(self, status=200, json=None):
        self.status_code = status
        self._json = json

    def json(self):
        if self._json is None:
            raise ValueError('bukan JSON')
        return self._json


def tidak_ada():
    return Balasan(400, {'statusCode': '404', 'error': 'not_found', 'message': 'Object not found'})


def url_objek(path):
    return f'{BASIS}/storage/v1/object/{BUCKET}/{path}'


@override_settings(SUPABASE_URL=BASIS + '/', SUPABASE_KEY='sb_publishable_x', SUPABASE_BUCKET=BUCKET)
class HapusBerkasUjiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None)
        unit = make_unit('HU-A', 'Unit A', jenjang_proker=4)
        cls.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=unit, tahun=2027, nomor='HU/001')
        cls.penguji = make_user('uji.pj.bangsal', 'KEPALA_UNIT', unit=unit)
        cls.orang_lain = make_user('hu_lain', 'KEPALA_UNIT', unit=unit)

    def setUp(self):
        env = mock.patch.dict(os.environ, {'SUPABASE_STORAGE_SERVICE_KEY': KUNCI})
        env.start()
        self.addCleanup(env.stop)
        # Semua metode requests ditiru agar tidak ada satu pun panggilan jaringan.
        for nama in ('get', 'post', 'put', 'head'):
            tiruan = mock.patch.object(requests, nama, side_effect=AssertionError(nama))
            tiruan.start()
            self.addCleanup(tiruan.stop)
        hapus = mock.patch.object(requests, 'delete', return_value=Balasan(200))
        self.hapus = hapus.start()
        self.addCleanup(hapus.stop)

    def bukti(self, path, user=None, ukuran=123):
        return BuktiProker.objects.create(
            jenis='LAINNYA', nama=path.rsplit('/', 1)[1], path=path, ukuran=ukuran,
            file_url=f'{BASIS}/storage/v1/object/public/{BUCKET}/{path}',
            program=self.program, diunggah_oleh=user or self.penguji)

    def jalankan(self, *args):
        keluaran = StringIO()
        call_command(PERINTAH, *args, stdout=keluaran)
        return keluaran.getvalue()

    def sisa(self):
        return set(BuktiProker.objects.values_list('path', flat=True))

    def log_hapus(self):
        return AuditLog.objects.filter(aksi='DELETE', model_name='BuktiProker')

    def test_bawaan_simulasi_tidak_mengubah_apa_pun(self):
        a, b = self.bukti(PDF, ukuran=6000000), self.bukti(MP4, ukuran=20000000)
        keluaran = self.jalankan()
        for obj in (a, b):
            self.assertIn(
                f'pk={obj.pk} nama={obj.nama} ukuran={obj.ukuran} byte: akan dihapus', keluaran)
        self.assertEqual(self.sisa(), {PDF, MP4})
        self.hapus.assert_not_called()
        self.assertFalse(self.log_hapus().exists())

    def test_jalankan_menghapus_hanya_dua_sasaran(self):
        self.bukti(PDF)
        self.bukti(MP4)
        self.bukti(LAIN)
        keluaran = self.jalankan('--jalankan')
        self.assertEqual(self.sisa(), {LAIN})
        self.assertEqual([c.args[0] for c in self.hapus.call_args_list],
                         [url_objek(PDF), url_objek(MP4)])
        self.assertEqual(self.hapus.call_args.kwargs['headers']['Authorization'], f'Bearer {KUNCI}')
        self.assertEqual(self.hapus.call_args.kwargs['timeout'], ul.BATAS_WAKTU)
        self.assertEqual(self.log_hapus().count(), 2)
        self.assertNotIn(KUNCI, keluaran)
        self.assertNotIn(BASIS, keluaran)

    def test_pengunggah_berbeda_menghentikan_semuanya(self):
        self.bukti(PDF)
        self.bukti(MP4, user=self.orang_lain)
        for args in ((), ('--jalankan',)):
            with self.subTest(args=args), self.assertRaisesMessage(CommandError, 'pengunggah'):
                self.jalankan(*args)
        self.assertEqual(self.sisa(), {PDF, MP4})
        self.hapus.assert_not_called()

    def test_baris_tanpa_pengunggah_menghentikan_semuanya(self):
        self.bukti(PDF)
        BuktiProker.objects.update(diunggah_oleh=None)
        with self.assertRaisesMessage(CommandError, 'pengunggah'):
            self.jalankan('--jalankan')
        self.hapus.assert_not_called()
        self.assertEqual(self.sisa(), {PDF})

    def test_url_di_luar_bucket_terpasang_menghentikan_semuanya(self):
        self.bukti(PDF)
        with override_settings(SUPABASE_BUCKET='bucket-lain'):
            with self.assertRaisesMessage(CommandError, 'bucket'):
                self.jalankan('--jalankan')
        self.hapus.assert_not_called()
        self.assertEqual(self.sisa(), {PDF})

    def test_alamat_proyek_lain_menghentikan_semuanya(self):
        self.bukti(PDF)
        with override_settings(SUPABASE_URL='https://proyek-lain.test'):
            with self.assertRaisesMessage(CommandError, 'bucket'):
                self.jalankan('--jalankan')
        self.hapus.assert_not_called()
        self.assertEqual(self.sisa(), {PDF})

    def test_simulasi_melaporkan_kesiapan_penyimpanan(self):
        self.bukti(PDF)
        self.assertIn('Penyimpanan siap.', self.jalankan())
        with override_settings(SUPABASE_URL='https://proyek-lain.test'):
            keluaran = self.jalankan()
        self.assertIn('PERINGATAN: URL bukti', keluaran)
        self.assertIn('akan dihapus', keluaran)
        self.assertNotIn('Penyimpanan siap.', keluaran)
        for rahasia in (KUNCI, BASIS, 'proyek-lain'):
            self.assertNotIn(rahasia, keluaran)
        self.hapus.assert_not_called()
        self.assertEqual(self.sisa(), {PDF})
        self.assertFalse(self.log_hapus().exists())

    def test_kunci_atau_pengaturan_kosong_gagal_sebelum_menghapus(self):
        self.bukti(PDF)
        with mock.patch.dict(os.environ, {'SUPABASE_STORAGE_SERVICE_KEY': '',
                                          'HC_PRIVATE_STORAGE_SERVICE_KEY': ''}):
            # JWT di SUPABASE_KEY bisa jadi kunci anon: tidak cukup untuk menghapus.
            with override_settings(SUPABASE_KEY='eyJanon'), self.assertRaises(CommandError):
                self.jalankan('--jalankan')
        for kosong in ({'SUPABASE_URL': ''}, {'SUPABASE_KEY': ''}, {'SUPABASE_BUCKET': ''}):
            with self.subTest(kosong=kosong), override_settings(**kosong):
                with self.assertRaises(CommandError):
                    self.jalankan('--jalankan')
        self.hapus.assert_not_called()
        self.assertEqual(self.sisa(), {PDF})

    def test_galat_penyimpanan_membiarkan_baris(self):
        self.bukti(PDF)
        self.bukti(MP4)
        for gagal in (
                Balasan(500),
                Balasan(404),
                Balasan(400, {'statusCode': '403', 'error': 'Unauthorized', 'message': KUNCI}),
                Balasan(400, {'statusCode': '404', 'error': 'Bucket not found',
                              'message': 'Bucket not found'}),
                requests.ConnectionError(f'{BASIS} Bearer {KUNCI}')):
            self.hapus.side_effect = [gagal]
            with self.subTest(gagal=gagal), self.assertRaises(CommandError) as tangkap:
                self.jalankan('--jalankan')
            pesan = str(tangkap.exception)
            self.assertIn('tidak dihapus', pesan)
            self.assertNotIn(KUNCI, pesan)
            self.assertNotIn(BASIS, pesan)
            self.assertIsNone(tangkap.exception.__cause__)
            self.assertEqual(self.sisa(), {PDF, MP4})
        self.assertFalse(self.log_hapus().exists())

    def test_gagal_pada_berkas_kedua_hanya_menyisakan_baris_kedua(self):
        self.bukti(PDF)
        self.bukti(MP4)
        self.hapus.side_effect = [Balasan(200), Balasan(500)]
        with self.assertRaises(CommandError):
            self.jalankan('--jalankan')
        self.assertEqual(self.sisa(), {MP4})
        self.assertEqual(self.log_hapus().count(), 1)

    def test_objek_sudah_tidak_ada_dianggap_berhasil(self):
        self.bukti(PDF)
        self.hapus.return_value = tidak_ada()
        self.jalankan('--jalankan')
        self.assertEqual(self.sisa(), set())
        self.assertEqual(self.log_hapus().count(), 1)

    def test_dijalankan_dua_kali_tetap_sukses(self):
        self.bukti(PDF)
        self.bukti(MP4)
        self.jalankan('--jalankan')
        self.hapus.reset_mock()
        for args in (('--jalankan',), ()):
            self.assertIn('Tidak ada berkas uji yang tersisa.', self.jalankan(*args))
        self.hapus.assert_not_called()
        self.assertEqual(self.log_hapus().count(), 2)

    def test_sasaran_tidak_bisa_ditambah_dari_baris_perintah(self):
        for args in ((LAIN,), ('--path', LAIN), ('--username', 'hu_lain')):
            with self.subTest(args=args), self.assertRaises(CommandError):
                self.jalankan(*args)

    def test_berkas_yang_tampil_di_halaman_ep_menghentikan_semuanya(self):  # F6-R34
        obj = self.bukti(PDF)
        EvidenceFile.objects.create(file_name=obj.nama, file_url=obj.file_url)
        with self.assertRaisesMessage(CommandError, 'halaman EP'):
            self.jalankan('--jalankan')
        self.hapus.assert_not_called()
        self.assertEqual(self.sisa(), {PDF})


class WorkflowHapusBerkasUjiTests(SimpleTestCase):
    DRY = 'hapus-berkas-uji-proker-dry-run'
    NYATA = 'hapus-berkas-uji-proker'

    def test_dua_pilihan_dengan_rahasia_penyimpanan(self):
        teks = (settings.BASE_DIR / '.github/workflows/operasi-produksi.yml').read_text(encoding='utf-8')
        opsi = teks.split('        options:\n')[1].split('      reviewer:')[0]
        daftar = [b.strip().removeprefix('- ') for b in opsi.splitlines()]
        langkah = re.split(r'(?m)^      - ', teks.split('\n    steps:\n')[1])
        for operasi, argumen in ((self.DRY, ''), (self.NYATA, ' --jalankan')):
            with self.subTest(operasi=operasi):
                self.assertIn(operasi, daftar)
                [isi] = [s for s in langkah if f"if: inputs.operasi == '{operasi}'\n" in s]
                self.assertIn('set -euo pipefail', isi)
                for nama in ('SUPABASE_URL', 'SUPABASE_KEY', 'SUPABASE_BUCKET',
                             'SUPABASE_STORAGE_SERVICE_KEY'):
                    self.assertIn(f'{nama}: ${{{{ secrets.{nama} }}}}', isi)
                    self.assertIn(f'-z "${{{nama}}}"', isi)
                self.assertLess(isi.index('exit 1'), isi.index('python manage.py'))
                self.assertEqual(
                    re.findall(r'python manage\.py .*', isi),
                    [f'python manage.py {PERINTAH}{argumen} | tee -a "$GITHUB_STEP_SUMMARY"'])
