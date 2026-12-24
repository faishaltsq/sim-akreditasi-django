"""Tes unggah langsung ke penyimpanan: tiket bertanda tangan, verifikasi objek, dan rute JSON."""
import os
import time
from unittest import mock

import requests
from django.db import connection
from django.db.models import QuerySet
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from akreditasi import unggah_langsung as ul
from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import BuktiProker, DataUnitTahunan, MasalahUnit, ProgramKerja
from akreditasi.proker_services import bukti
from akreditasi.tests_utils import make_unit, make_user

BASIS = 'https://contoh.test'
KUNCI = 'kunci-service-rahasia'
BUCKET = 'bukti-uji'
PDF = b'%PDF-1.7\n0123456789abcdef'
OLE = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\x00' * 8
PENGGANTI = b'Berkas ditolak saat pemeriksaan.'


class Balasan:
    """Tiruan requests.Response secukupnya; mencatat berapa byte yang benar-benar dibaca."""

    def __init__(self, status=200, headers=None, isi=b'', json=None):
        self.status_code = status
        self.headers = requests.structures.CaseInsensitiveDict(headers or {})
        self._isi = isi
        self._json = json
        self.dibaca = 0
        self.ditutup = False

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._isi), chunk_size):
            potong = self._isi[i:i + chunk_size]
            self.dibaca += len(potong)
            yield potong

    @property
    def content(self):
        raise AssertionError('Berkas tidak boleh diunduh utuh.')

    def json(self):
        if self._json is None:
            raise ValueError('bukan JSON')
        return self._json

    def close(self):
        self.ditutup = True


def objek(isi=PDF, tipe='application/pdf', ukuran=None):
    """Balasan 206 untuk permintaan Range."""
    ukuran = len(isi) if ukuran is None else ukuran
    return Balasan(206, {
        'Content-Range': f'bytes 0-15/{ukuran}', 'Content-Type': tipe,
        'Content-Length': str(min(16, ukuran)),
    }, isi[:16])


def balasan_tanda_tangan(url, **kwargs):
    jalur = url.split('/storage/v1', 1)[1]
    return Balasan(200, json={'url': f'{jalur}?token=tkn', 'token': 'tkn'})


class Penyimpanan:
    """Storage tiruan berkeadaan: PUT bertanda tangan ditolak bila path sudah berisi."""

    def __init__(self):
        self.isi = {}

    def put(self, url_unggah, isi, tipe):
        path = url_unggah.split(f'/{BUCKET}/', 1)[1].split('?')[0]
        if path in self.isi:
            return False
        self.isi[path] = (isi, tipe)
        return True

    def post(self, url, headers=None, data=None, timeout=None):
        if '/upload/sign/' in url:
            return balasan_tanda_tangan(url)
        path = url.split(f'/{BUCKET}/', 1)[1]
        if path in self.isi and headers.get('x-upsert') != 'true':
            return Balasan(400)
        self.isi[path] = (data, headers['Content-Type'])
        return Balasan(200)

    def get(self, url, **kwargs):
        path = url.split(f'/{BUCKET}/', 1)[1]
        if path not in self.isi:
            return Balasan(400)
        return objek(*self.isi[path])


@override_settings(SUPABASE_URL=BASIS + '/', SUPABASE_KEY='sb_publishable_x', SUPABASE_BUCKET=BUCKET)
class Dasar(TestCase):
    #: 0 = semua berkas memakai jalur langsung, agar tes alurnya cukup dengan berkas kecil.
    batas_rute_biasa = 0

    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None)
        cls.unit = make_unit('UL-A', 'Unit A', jenjang_proker=4)
        cls.lain = make_unit('UL-B', 'Unit B', jenjang_proker=4)
        cls.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=cls.unit, tahun=2027, nomor='UL/001')
        cls.program_lain = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=cls.lain, tahun=2027, nomor='UL/002')
        cls.masalah = MasalahUnit.objects.create(program=cls.program, judul='Masalah')
        cls.masalah_lain = MasalahUnit.objects.create(program=cls.program_lain, judul='Lain')
        cls.kepala_a = make_user('ul_kepala_a', 'KEPALA_UNIT', unit=cls.unit)
        cls.kepala_b = make_user('ul_kepala_b', 'KEPALA_UNIT', unit=cls.lain)

    def setUp(self):
        env = mock.patch.dict(os.environ, {'SUPABASE_STORAGE_SERVICE_KEY': KUNCI})
        env.start()
        self.addCleanup(env.stop)
        if self.batas_rute_biasa is not None:
            batas = mock.patch.object(ul, 'BATAS_RUTE_BIASA', self.batas_rute_biasa, create=True)
            batas.start()
            self.addCleanup(batas.stop)
        self.post = self._tiru('post', side_effect=balasan_tanda_tangan)
        self.get = self._tiru('get', return_value=objek())
        self.hapus = self._tiru('delete', return_value=Balasan(200))

    def tearDown(self):
        self.hapus.assert_not_called()  # objek yang ditolak diganti, tidak pernah dihapus

    def pengganti(self):
        """Panggilan yang menimpa objek dengan isi pengganti."""
        return [c for c in self.post.call_args_list if '/upload/sign/' not in c.args[0]]

    def _tiru(self, nama, **kwargs):
        tiruan = mock.patch.object(ul.requests, nama, **kwargs)
        self.addCleanup(tiruan.stop)
        return tiruan.start()

    def tiket(self, nama='Notulen Rapat.pdf', ukuran=len(PDF), tujuan='program:1', user=None):
        return ul.buat_tiket(user or self.kepala_a, nama, ukuran, tujuan, 'proker-bukti')['tiket']


class TiketTests(Dasar):
    def test_ekstensi_dan_ukuran(self):
        mb = 1024 * 1024
        for nama, ukuran in [
                ('a.exe', 10), ('a.html', 10), ('a.svg', 10), ('tanpa_ekstensi', 10), ('.pdf', 10),
                ('a.pdf', 26 * mb), ('a.mp4', 51 * mb), ('a.pdf', 0), ('a.pdf', -1), ('a.pdf', None)]:
            with self.subTest(nama=nama, ukuran=ukuran), self.assertRaises(ul.UnggahDitolak):
                self.tiket(nama, ukuran)
        self.post.assert_not_called()
        for nama, ukuran in [('a.pdf', 25 * mb), ('a.mp4', 50 * mb), ('A.MP4', 1)]:
            with self.subTest(nama=nama, ukuran=ukuran):
                self.assertTrue(self.tiket(nama, ukuran))

    def test_permintaan_tanda_tangan_tanpa_upsert(self):
        hasil = ul.buat_tiket(self.kepala_a, 'Notulen Rapat.pdf', 10, 'program:1', 'proker-bukti')
        (url,), kwargs = self.post.call_args
        self.assertRegex(
            url, rf'^{BASIS}/storage/v1/object/upload/sign/{BUCKET}'
                 r'/proker-bukti/[0-9a-f]{12}_Notulen_Rapat\.pdf$')
        self.assertEqual(kwargs['headers']['Authorization'], f'Bearer {KUNCI}')
        self.assertEqual(kwargs['headers']['apiKey'], KUNCI)
        self.assertNotEqual(kwargs['headers'].get('x-upsert', 'false').lower(), 'true')
        self.assertEqual(kwargs['timeout'], 15)
        self.assertEqual(sorted(hasil), ['content_type', 'langsung', 'tiket', 'url_unggah'])
        self.assertIs(hasil['langsung'], True)
        self.assertEqual(hasil['content_type'], 'application/pdf')
        jalur = url.split('/storage/v1', 1)[1]
        self.assertEqual(hasil['url_unggah'], f'{BASIS}/storage/v1{jalur}?token=tkn')
        self.assertNotIn(KUNCI, str(hasil))

    def test_path_dipilih_server(self):
        self.tiket('../../lain\\..\\Laporan é ?#%.PDF', 10)
        url = self.post.call_args.args[0]
        self.assertRegex(url.split(f'/{BUCKET}/', 1)[1],
                         r'^proker-bukti/[0-9a-f]{12}_Laporan\.pdf$')

    def test_nama_tampil_tanpa_karakter_kontrol_dan_pembalik_arah(self):
        nama = 'La\u202epor\x85an\x00 \u200fRapat\u2066.pdf'
        tiket = self.tiket(nama, len(PDF))
        self.assertEqual(ul.selesaikan(tiket, self.kepala_a, 'program:1').nama, 'Laporan Rapat.pdf')

    def test_gagal_tanda_tangan(self):
        for efek in (
                requests.Timeout('x'), requests.ConnectionError('x'),
                [Balasan(500, json={'message': KUNCI})], [Balasan(200)],
                [Balasan(200, json={'token': 't'})]):
            self.post.side_effect = efek
            with self.subTest(efek=efek), self.assertRaises(ul.UnggahDitolak) as galat:
                self.tiket()
            self.assertIn('coba lagi', str(galat.exception))
            self.assertNotIn(KUNCI, str(galat.exception))

    def test_tanpa_supabase_langsung_false(self):
        with override_settings(SUPABASE_URL='', SUPABASE_KEY=''):
            hasil = ul.buat_tiket(self.kepala_a, 'a.pdf', 10, 'program:1', 'proker-bukti')
        self.assertEqual(hasil, {'langsung': False})
        self.post.assert_not_called()


class RuteBiasaTests(Dasar):
    """Sampai 4 MB selain video tetap lewat formulir biasa; di atasnya dan MP4 unggah langsung."""

    batas_rute_biasa = None
    empat_mb = 4 * 1024 * 1024

    def buat(self, nama, ukuran, video=True):
        return ul.buat_tiket(self.kepala_a, nama, ukuran, 'program:1', 'proker-bukti', video=video)

    def test_sampai_4_mb_tanpa_menghubungi_penyimpanan(self):
        for nama, ukuran in (('a.pdf', 1), ('a.pdf', self.empat_mb), ('a.DOCX', 10)):
            with self.subTest(nama=nama, ukuran=ukuran):
                self.assertEqual(self.buat(nama, ukuran), {'langsung': False})
        self.post.assert_not_called()

    def test_lebih_dari_4_mb_dan_video_langsung(self):
        for nama, ukuran in (('a.pdf', self.empat_mb + 1), ('a.mp4', 1), ('A.MP4', self.empat_mb)):
            with self.subTest(nama=nama, ukuran=ukuran):
                self.assertIs(self.buat(nama, ukuran)['langsung'], True)

    def test_pemeriksaan_tetap_mendahului_jawaban(self):
        for nama, ukuran, video in (('a.exe', 10, True), ('a.pdf', 0, True), ('a.pdf', None, True),
                                    ('a.mp4', 10, False)):
            with self.subTest(nama=nama, ukuran=ukuran), self.assertRaises(ul.UnggahDitolak):
                self.buat(nama, ukuran, video)
        self.post.assert_not_called()


class SelesaikanTests(Dasar):
    def selesaikan(self, tiket, user=None, tujuan='program:1'):
        return ul.selesaikan(tiket, user or self.kepala_a, tujuan)

    def ditolak(self, *args, **kwargs):
        with self.assertRaises(ul.UnggahDitolak) as galat:
            self.selesaikan(*args, **kwargs)
        return str(galat.exception)

    def test_berhasil_dan_permintaan_baca(self):
        tiket = self.tiket()
        hasil = self.selesaikan(tiket)
        jalur = self.post.call_args.args[0].split(f'/{BUCKET}/', 1)[1]
        self.assertEqual(hasil, ul.BerkasTersimpan(
            path=jalur, url=f'{BASIS}/storage/v1/object/public/{BUCKET}/{jalur}',
            nama='Notulen Rapat.pdf', ukuran=len(PDF), content_type='application/pdf'))
        (url,), kwargs = self.get.call_args
        self.assertEqual(url, f'{BASIS}/storage/v1/object/{BUCKET}/{jalur}')
        self.assertEqual(kwargs['headers']['Authorization'], f'Bearer {KUNCI}')
        self.assertEqual(kwargs['headers']['apiKey'], KUNCI)
        self.assertEqual(kwargs['headers']['Range'], 'bytes=0-15')
        self.assertIs(kwargs['stream'], True)
        self.assertEqual(kwargs['timeout'], 15)
        self.assertTrue(self.get.return_value.ditutup)
        self.assertEqual(self.pengganti(), [])

    def tiket_ditolak(self, *args, **kwargs):
        pesan = self.ditolak(*args, **kwargs)
        self.get.assert_not_called()
        self.assertEqual(self.pengganti(), [])
        return pesan

    def test_tiket_pengguna_lain_ditolak(self):
        self.tiket_ditolak(self.tiket(), user=self.kepala_b)

    def test_tiket_tujuan_lain_ditolak(self):
        tiket = self.tiket()
        for tujuan in ('program:2', 'masalah:1', 'data_unit:1'):
            with self.subTest(tujuan=tujuan):
                self.tiket_ditolak(tiket, tujuan=tujuan)

    def test_tiket_kedaluwarsa_ditolak(self):
        tiket = self.tiket()
        nanti = time.time() + ul.UMUR_TIKET + 5
        with mock.patch('django.core.signing.time.time', return_value=nanti):
            self.assertIn('kedaluwarsa', self.tiket_ditolak(tiket))

    def test_tiket_rusak_ditolak(self):
        tiket = self.tiket()
        for rusak in ('', 'x', tiket[:-2], 'A' + tiket, None):
            with self.subTest(rusak=rusak):
                self.tiket_ditolak(rusak)

    def test_ukuran_sebenarnya_berbeda_ditolak(self):
        tiket = self.tiket()
        self.get.return_value = objek(ukuran=len(PDF) + 1)
        self.assertIn('Ukuran', self.ditolak(tiket))
        [panggilan] = self.pengganti()
        self.assertEqual(panggilan.args, (self.get.call_args.args[0],))
        self.assertEqual(panggilan.kwargs, {
            'headers': {
                'Authorization': f'Bearer {KUNCI}', 'apiKey': KUNCI,
                'x-upsert': 'true', 'Content-Type': 'text/plain'},
            'data': PENGGANTI, 'timeout': 15})

    def test_pdf_palsu_ditolak(self):
        tiket = self.tiket()
        isi = b'MZ' + PDF[2:]
        self.get.return_value = objek(isi)
        self.assertIn('Isi berkas', self.ditolak(tiket))
        self.assertEqual(len(self.pengganti()), 1)

    def test_tanda_berkas_per_ekstensi(self):
        sah = {
            'pdf': PDF, 'mp4': b'\x00\x00\x00\x18ftypisom', 'docx': b'PK\x03\x04', 'xlsx': b'PK\x03\x04',
            'pptx': b'PK\x03\x04', 'zip': b'PK\x03\x04', 'doc': OLE, 'xls': OLE, 'ppt': OLE,
            'jpg': b'\xff\xd8\xff\xe0', 'jpeg': b'\xff\xd8\xff\xe1', 'png': b'\x89PNG\r\n\x1a\n',
            'webp': b'RIFF\x00\x00\x00\x00WEBP', 'txt': b'halo <b>', 'csv': b'a,b\n1,2\n',
        }
        palsu = [(e, b'MZ\x90\x00\x03\x00\x00\x00') for e in sah if e not in ('txt', 'csv')]
        palsu += [
            ('txt', b'<html>'), ('csv', b' \r\n\t<svg'), ('txt', b'\xef\xbb\xbf<script>'),
            ('txt', b'a\x00b'), ('webp', b'RIFF\x00\x00\x00\x00WAVE')]
        for daftar, lolos in ((list(sah.items()), True), (palsu, False)):
            for ekstensi, isi in daftar:
                with self.subTest(ekstensi=ekstensi, isi=isi):
                    hasil = ul.buat_tiket(
                        self.kepala_a, f'a.{ekstensi}', len(isi), 'program:1', 'proker-bukti')
                    self.get.return_value = objek(isi, hasil['content_type'])
                    if lolos:
                        self.selesaikan(hasil['tiket'])
                    else:
                        self.ditolak(hasil['tiket'])

    def test_content_type_tersimpan_harus_sesuai(self):
        tiket = self.tiket()
        for tipe in (
                'text/html', 'image/svg+xml', 'application/octet-stream', '',
                'application/pdf, text/html', 'application/pdf; a=1, text/plain',
                'application/pdf; profile=text/html'):
            with self.subTest(tipe=tipe):
                self.post.reset_mock()
                self.get.return_value = objek(tipe=tipe)
                self.assertIn('Tipe', self.ditolak(tiket))
                self.assertEqual(len(self.pengganti()), 1)
        self.get.return_value = objek(tipe='Application/PDF; charset=binary')
        self.selesaikan(tiket)

    def test_tanpa_dukungan_range_hanya_baca_16_byte(self):
        besar = PDF + b'x' * 5000
        tiket = self.tiket(ukuran=len(besar))
        balasan = Balasan(
            200, {'Content-Length': str(len(besar)), 'Content-Type': 'application/pdf'}, besar)
        self.get.return_value = balasan
        self.assertEqual(self.selesaikan(tiket).ukuran, len(besar))
        self.assertEqual(balasan.dibaca, 16)
        self.assertTrue(balasan.ditutup)

    def test_berkas_kosong_ditolak_dan_dihapus(self):
        tiket = self.tiket()
        for balasan in (
                Balasan(416, {'Content-Range': 'bytes */0'}),
                Balasan(200, {'Content-Length': '0', 'Content-Type': 'application/pdf'})):
            with self.subTest(status=balasan.status_code):
                self.post.reset_mock()
                self.get.return_value = balasan
                self.assertIn('kosong', self.ditolak(tiket))
                self.assertEqual(len(self.pengganti()), 1)

    def test_objek_tidak_ada(self):
        tiket = self.tiket()
        for status in (400, 404):
            with self.subTest(status=status):
                self.get.return_value = Balasan(status)
                self.assertIn('belum ada', self.ditolak(tiket))
        self.assertEqual(self.pengganti(), [])

    def test_galat_jaringan_tidak_mengganti(self):
        tiket = self.tiket()

        class Putus(Balasan):
            def iter_content(self, chunk_size=1):
                raise requests.ConnectionError('putus')

        putus = Putus(206, {'Content-Range': 'bytes 0-15/25', 'Content-Type': 'application/pdf'})
        for efek in (
                requests.Timeout('x'), requests.ConnectionError('x'), [putus], [Balasan(500)],
                [Balasan(401)], [Balasan(206, {'Content-Type': 'application/pdf'}, PDF)],
                [Balasan(200, {'Content-Type': 'application/pdf'}, PDF)]):
            self.get.side_effect = efek
            with self.subTest(efek=efek):
                pesan = self.ditolak(tiket)
                self.assertIn('coba lagi', pesan)
                self.assertNotIn(KUNCI, pesan)
        self.assertEqual(self.pengganti(), [])

    def test_content_encoding_lain_tidak_dipercaya(self):
        tiket = self.tiket()
        for status in (200, 206):
            with self.subTest(status=status):
                self.get.return_value = Balasan(status, {
                    'Content-Encoding': 'gzip', 'Content-Length': '9',
                    'Content-Range': 'bytes 0-15/9', 'Content-Type': 'application/pdf'}, PDF[:16])
                self.assertIn('coba lagi', self.ditolak(tiket))
        self.assertEqual(self.pengganti(), [])
        self.get.return_value = objek()
        self.get.return_value.headers['Content-Encoding'] = 'Identity'
        self.selesaikan(tiket)

    def test_gagal_ganti_tidak_menutupi_pesan(self):
        tiket = self.tiket()
        self.get.return_value = objek(b'MZ' + PDF[2:])
        for efek in (requests.Timeout(KUNCI), [Balasan(500, json={'message': KUNCI})]):
            self.post.side_effect = efek
            with self.subTest(efek=efek), mock.patch('builtins.print') as cetak:
                self.assertIn('Isi berkas', self.ditolak(tiket))
                cetak.assert_called_once()
                self.assertNotIn(KUNCI, str(cetak.call_args))

    def test_path_berkas_ditolak_tetap_terisi(self):
        gudang = Penyimpanan()
        self.post.side_effect = gudang.post
        self.get.side_effect = gudang.get
        hasil = ul.buat_tiket(self.kepala_a, 'a.pdf', len(PDF), 'program:1', 'proker-bukti')
        self.assertTrue(gudang.put(hasil['url_unggah'], b'MZ' + PDF[2:], 'application/pdf'))
        self.assertIn('Isi berkas', self.ditolak(hasil['tiket']))
        self.assertFalse(gudang.put(hasil['url_unggah'], PDF, 'application/pdf'))
        self.ditolak(hasil['tiket'])
        self.assertEqual(list(gudang.isi.values()), [(PENGGANTI, 'text/plain')])
        self.assertFalse(BuktiProker.objects.exists())

    def test_isi_pengganti_tidak_pernah_diterima(self):
        hasil = ul.buat_tiket(
            self.kepala_a, 'a.txt', len(PENGGANTI), 'program:1', 'proker-bukti')
        self.get.return_value = objek(PENGGANTI, 'text/plain')
        self.assertIn('sudah ditolak', self.ditolak(hasil['tiket']))

    def test_path_tercatat_tidak_diganti(self):
        tiket = self.tiket()
        hasil = self.selesaikan(tiket)
        BuktiProker.objects.create(
            jenis='LAINNYA', nama='x', path=hasil.path, program=self.program)
        self.get.return_value = objek(b'MZ' + PDF[2:])
        self.ditolak(tiket)
        self.assertEqual(self.pengganti(), [])


class CatatBuktiTests(Dasar):
    tersimpan = ul.BerkasTersimpan('proker-bukti/abc_a.pdf', 'u', 'a.pdf', 5, 'application/pdf')

    def test_path_sama_satu_baris(self):
        pertama = bukti.catat_bukti(self.tersimpan, 'NOTULEN', self.program, self.kepala_a)
        kedua = bukti.catat_bukti(self.tersimpan, 'NOTULEN', self.program, self.kepala_a)
        self.assertEqual(pertama.pk, kedua.pk)
        self.assertEqual(BuktiProker.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(model_name='BuktiProker').count(), 1)

    def test_mengunci_baris_pemilik_sebelum_memeriksa_path(self):
        data_unit = DataUnitTahunan.objects.create(unit=self.unit, tahun=2026)
        for pemilik, model, pk in (
                (self.program, ProgramKerja, self.program.pk),
                (self.masalah, ProgramKerja, self.program.pk),
                (data_unit, DataUnitTahunan, data_unit.pk)):
            asli = QuerySet.select_for_update
            terkunci = []

            def catat(qs, *args, **kwargs):
                terkunci.append(qs.model)
                return asli(qs, *args, **kwargs)

            with self.subTest(pemilik=pemilik), \
                    mock.patch.object(QuerySet, 'select_for_update', catat), \
                    CaptureQueriesContext(connection) as kueri:
                bukti.catat_bukti(
                    ul.BerkasTersimpan(f'p/{pemilik!r}', 'u', 'a.pdf', 5, 'application/pdf'),
                    'LAINNYA', pemilik, self.kepala_a)
            self.assertEqual(terkunci, [model])
            # SQLite tidak menulis FOR UPDATE; yang dibuktikan urutan kueri pemilik dan path.
            sql = [k['sql'] for k in kueri.captured_queries]
            kunci = next(i for i, q in enumerate(sql) if f'FROM "{model._meta.db_table}"' in q)
            cari = next(i for i, q in enumerate(sql) if '"path" = ' in q)
            self.assertLess(kunci, cari)

    def test_isian_salah_ditolak(self):
        for jenis, sumber in (('X', ''), ('DATA_SUMBER', '12')):
            with self.subTest(jenis=jenis), self.assertRaises(bukti.BuktiDitolak):
                bukti.catat_bukti(
                    self.tersimpan, jenis, self.program, self.kepala_a, sumber_data=sumber)
        self.assertFalse(BuktiProker.objects.exists())


class RuteTests(Dasar):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.kepala_a)

    def url(self, nama, program=None):
        return reverse(f'akreditasi:{nama}', args=[(program or self.program).pk])

    def minta(self, program=None, **isian):
        data = {'pemilik': 'program', 'jenis': 'NOTULEN', 'nama': 'Notulen Rapat.pdf',
                'ukuran': str(len(PDF))}
        data.update(isian)
        return self.client.post(self.url('proker_unggah_tiket', program), data)

    def selesai(self, tiket, program=None, **isian):
        data = {'pemilik': 'program', 'jenis': 'NOTULEN', 'tiket': tiket}
        data.update(isian)
        return self.client.post(self.url('proker_unggah_selesai', program), data)

    def test_tiket_dipakai_dua_kali_satu_baris(self):
        tiket = self.minta().json()['tiket']
        pertama = self.selesai(tiket)
        kedua = self.selesai(tiket)
        self.assertEqual((pertama.status_code, kedua.status_code), (200, 200))
        self.assertEqual(pertama.json(), kedua.json())
        baris = BuktiProker.objects.get()
        self.assertEqual(
            pertama.json(), {'id': baris.pk, 'nama': 'Notulen Rapat.pdf', 'ukuran': len(PDF)})
        self.assertEqual((baris.program, baris.jenis, baris.diunggah_oleh),
                         (self.program, 'NOTULEN', self.kepala_a))
        self.assertEqual(AuditLog.objects.filter(model_name='BuktiProker').count(), 1)

    def test_masalah_dan_data_unit(self):
        isian = {'pemilik': 'masalah', 'pemilik_id': self.masalah.pk}
        tiket = self.minta(**isian).json()['tiket']
        self.assertEqual(self.selesai(tiket, **isian).status_code, 200)
        self.assertEqual(BuktiProker.objects.get().masalah, self.masalah)

        isian = {'pemilik': 'data_unit', 'jenis': 'DATA_SUMBER', 'sumber_data': '4'}
        tiket = self.minta(**isian).json()['tiket']
        self.assertFalse(DataUnitTahunan.objects.exists())
        self.assertFalse(BuktiProker.objects.filter(data_unit__isnull=False).exists())
        self.assertEqual(self.selesai(tiket, **isian).status_code, 200)
        baris = BuktiProker.objects.get(data_unit__isnull=False)
        self.assertEqual((baris.data_unit.unit, baris.data_unit.tahun, baris.sumber_data),
                         (self.unit, 2026, '4'))

    def test_tiket_dialihkan_ke_pemilik_lain_400(self):
        tiket = self.minta().json()['tiket']
        balasan = self.selesai(tiket, pemilik='masalah', pemilik_id=self.masalah.pk)
        self.assertEqual(balasan.status_code, 400)
        self.assertIn('error', balasan.json())
        self.assertFalse(BuktiProker.objects.exists())
        self.hapus.assert_not_called()

    def test_tiket_tidak_membuat_baris(self):
        jumlah = AuditLog.objects.count()
        for isian in ({}, {'pemilik': 'data_unit'}):
            self.assertEqual(self.minta(**isian).status_code, 200)
        self.assertFalse(BuktiProker.objects.exists())
        self.assertFalse(DataUnitTahunan.objects.exists())
        self.assertEqual(AuditLog.objects.count(), jumlah)

    def test_penolakan_aturan_400_tanpa_tiket(self):
        for isian in (
                {'jenis': 'X'}, {'jenis': 'DATA_SUMBER', 'sumber_data': ''},
                {'nama': 'a.exe'}, {'ukuran': 'banyak'}, {'ukuran': str(26 * 1024 * 1024)},
                {'pemilik': 'asing'}, {'pemilik': 'masalah', 'pemilik_id': 'x'}):
            with self.subTest(isian=isian):
                balasan = self.minta(**isian)
                self.assertEqual(balasan.status_code, 400)
                self.assertTrue(balasan.json()['error'])
        self.post.assert_not_called()

    def test_selesai_isian_salah_400_tanpa_menghubungi_penyimpanan(self):
        tiket = self.minta().json()['tiket']
        balasan = self.selesai(tiket, jenis='X')
        self.assertEqual(balasan.status_code, 400)
        self.get.assert_not_called()
        self.hapus.assert_not_called()

    def test_unit_lain_403(self):
        tiket = self.minta().json()['tiket']
        self.post.reset_mock()
        self.client.force_login(self.kepala_b)
        for pemilik in ('program', 'data_unit', 'masalah'):
            with self.subTest(pemilik=pemilik):
                isian = {'pemilik': pemilik, 'pemilik_id': self.masalah.pk}
                self.assertEqual(self.minta(**isian).status_code, 403)
                self.assertEqual(self.selesai(tiket, **isian).status_code, 403)
        self.post.assert_not_called()
        self.get.assert_not_called()
        self.assertFalse(BuktiProker.objects.exists())

    def test_masalah_program_lain_404(self):
        isian = {'pemilik': 'masalah', 'pemilik_id': self.masalah_lain.pk}
        self.assertEqual(self.minta(**isian).status_code, 404)
        self.assertEqual(self.selesai('x', **isian).status_code, 404)

    def test_get_405_dan_csrf_aktif(self):
        ketat = Client(enforce_csrf_checks=True)
        ketat.force_login(self.kepala_a)
        for nama in ('proker_unggah_tiket', 'proker_unggah_selesai'):
            with self.subTest(nama=nama):
                self.assertEqual(self.client.get(self.url(nama)).status_code, 405)
                self.assertEqual(ketat.post(self.url(nama), {'pemilik': 'program'}).status_code, 403)
