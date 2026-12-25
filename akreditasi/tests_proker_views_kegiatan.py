"""Tes layar Tahap 7: kegiatan, jadwal, RAB, Gantt, usulan, dan TOR beserta buktinya."""
import os
import re
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib import admin
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from akreditasi import unggah_langsung as ul
from akreditasi.models import Category, Framework, IndikatorMutu, StandardItem, UnitKerja
from akreditasi.proker_models import (
    BuktiProker, ItemRAB, KegiatanProker, MasalahUnit, PenugasanPMKP, ProgramIndikator, ProgramKerja,
    RencanaTindakLanjut, SasaranBSC, TorKegiatan,
)
from akreditasi.proker_services import bukti as layanan_bukti
from akreditasi.proker_services import kegiatan as layanan
from akreditasi.proker_services.dokumen import Paragraf, susun_dokumen
from akreditasi.proker_services.program import buat_program
from akreditasi.tests_unggah_langsung import (
    BASIS, BUCKET, KUNCI, PDF as PDF_GUDANG, balasan_tanda_tangan, objek,
)
from akreditasi.tests_utils import make_unit, make_user

PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'
HASIL_UNGGAH = {'success': True, 'path': 'x', 'url': 'https://berkas.example/x.pdf', 'is_cloud': True}
USULAN = 'Usulan otomatis, periksa dan sesuaikan'


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.rs = make_unit('T53-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T53-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin = make_unit('T53-IRIN', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.unit_a = make_unit('T53-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=cls.irin)
        cls.unit_b = make_unit('T53-B', 'Bangsal B', level=4, jenjang_proker=4, induk_proker=cls.irin)
        cls.admin = make_user('t53_admin', 'ADMIN_RS', unit=cls.rs)
        cls.kepala_a = make_user('t53_kepala_a', 'KEPALA_UNIT', unit=cls.unit_a)
        cls.kepala_b = make_user('t53_kepala_b', 'KEPALA_UNIT', unit=cls.unit_b)
        cls.kepala_irin = make_user('t53_kepala_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.prog_a = buat_program(cls.unit_a, 2027, cls.admin)
        cls.prog_b = buat_program(cls.unit_b, 2027, cls.admin)
        cls.prog_irin = buat_program(cls.irin, 2027, cls.admin)

    def setUp(self):
        self.client.force_login(self.kepala_a)

    def url(self, nama, program=None, *args):
        return reverse(f'akreditasi:{nama}', args=[(program or self.prog_a).pk, *args])

    def layar(self, program=None):
        return self.client.get(self.url('proker_program_layar', program), {'tahap': 7})

    def html(self, program=None):
        return self.layar(program).content.decode()

    def ke_tahap_7(self, program=None):
        return self.url('proker_program_layar', program) + '?tahap=7'

    def pesan(self, resp):
        return ' '.join(str(m) for m in get_messages(resp.wsgi_request))

    def keg(self, program=None, **isi):
        program = program or self.prog_a
        isi.setdefault('rincian', 'Kegiatan uji')
        isi.setdefault('urutan', program.kegiatan.count() + 1)
        return KegiatanProker.objects.create(program=program, **isi)

    def item(self, kegiatan, volume='1', harga='1000'):
        return ItemRAB.objects.create(
            kegiatan=kegiatan, uraian='Barang', satuan='buah',
            volume=Decimal(volume), harga_satuan=Decimal(harga))

    def imut(self, kode, status='DISETUJUI', program=None, masalah=None):
        program = program or self.prog_a
        indikator = IndikatorMutu.objects.create(
            nama_indikator=f'Nama {kode}', kode_indikator=kode, unit=program.unit, jenis='IMU',
            target_nilai=100)
        return ProgramIndikator.objects.create(
            program=program, indikator=indikator, status_penetapan=status, masalah=masalah)

    def isian(self, **kw):
        data = {
            'perspektif': 'PROSES_BISNIS_INTERNAL', 'sasaran_bsc': '', 'program_indikator': '',
            'masalah': '', 'rincian': 'Pelatihan cuci tangan', 'mitigasi': '', 'kelompok': 'MUTU',
            'metode': 'IHT', 'jadwal_bulan': ['2', '5', '11'], 'pj_teks': 'Ns. Uji', 'kode_ep': ''}
        data.update(kw)
        return data

    def isian_rab(self, **kw):
        data = {'uraian': 'Konsumsi', 'volume': '2,5', 'satuan': 'kotak',
                'harga_satuan': '1.500.000', 'kode_coa': '5.2.1'}
        data.update(kw)
        return data


class AksesTests(Dasar):
    def rute(self, program, kegiatan, item):
        """(nama, args, isian) seluruh rute tulis Tahap 7."""
        return [
            ('proker_kegiatan_tambah', [], self.isian()),
            ('proker_kegiatan_usulan', [], {'program_indikator_id': '1'}),
            ('proker_kegiatan_ubah', [kegiatan.pk], self.isian()),
            ('proker_kegiatan_hapus', [kegiatan.pk], {}),
            ('proker_rab_item', [kegiatan.pk], self.isian_rab()),
            ('proker_rab_hapus', [item.pk], {}),
            ('proker_mode_anggaran', [], {'mode_anggaran': 'USULAN_RAB'}),
            ('proker_tor', [kegiatan.pk], {'tujuan': 'x'}),
            ('proker_tor_unggah', [kegiatan.pk],
             {'jenis': 'TOR', 'berkas': SimpleUploadedFile('a.pdf', PDF)}),
        ]

    def potret(self):
        return (
            list(KegiatanProker.objects.values_list('pk', 'rincian')),
            list(ItemRAB.objects.values_list('pk', flat=True)),
            TorKegiatan.objects.count(), BuktiProker.objects.count(),
            list(ProgramKerja.objects.order_by('pk').values_list('mode_anggaran', flat=True)))

    def test_kegiatan_rab_tor_unit_lain_403(self):  # RF-1
        keg_b = self.keg(self.prog_b)
        item_b = self.item(keg_b)
        sebelum = self.potret()
        for nama, args, data in self.rute(self.prog_b, keg_b, item_b):
            with self.subTest(nama):
                resp = self.client.post(self.url(nama, self.prog_b, *args), data)
                self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.client.get(self.url('proker_tor', self.prog_b, keg_b.pk)).status_code, 403)
        self.assertEqual(self.layar(self.prog_b).status_code, 403)
        self.assertEqual(self.potret(), sebelum)

    def test_id_milik_program_lain_404(self):  # RF-1
        keg_b = self.keg(self.prog_b)
        item_b = self.item(keg_b)
        sebelum = self.potret()
        for nama, args, data in self.rute(self.prog_b, keg_b, item_b):
            if not args:
                continue
            with self.subTest(nama):
                resp = self.client.post(self.url(nama, self.prog_a, *args), data)
                self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.client.get(self.url('proker_tor', self.prog_a, keg_b.pk)).status_code, 404)
        self.assertEqual(self.potret(), sebelum)

    def test_pembaca_dan_program_ditetapkan_tidak_bisa_menulis(self):
        keg = self.keg()
        item = self.item(keg)
        sebelum = self.potret()
        for user, status in ((self.kepala_irin, 'DRAF'), (self.kepala_a, 'DITETAPKAN')):
            ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status=status)
            self.client.force_login(user)
            for nama, args, data in self.rute(self.prog_a, keg, item):
                with self.subTest(nama=nama, status=status):
                    resp = self.client.post(self.url(nama, self.prog_a, *args), data)
                    self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.potret(), sebelum)

    def test_baca_saja_tampil_lengkap_tanpa_formulir(self):
        self.imut('IMU-T53-BACA')
        keg = self.keg(rincian='Rapat bulanan', jadwal_bulan=[1], pj_teks='Ns. Baca')
        self.item(keg, '2', '5000')
        TorKegiatan.objects.create(kegiatan=keg, tujuan='Tujuan terbaca')
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        html = self.html()
        isi = html[html.index('data-tahap-kegiatan'):html.index('data-zona="3"')]
        for teks in ('Rapat bulanan', 'Ns. Baca', 'Barang', 'Rp 10.000', 'data-gantt'):
            self.assertIn(teks, isi)
        self.assertNotIn('<form', isi)
        self.assertNotIn('<button', isi)
        self.assertNotIn(USULAN, isi)
        tor = self.client.get(self.url('proker_tor', None, keg.pk)).content.decode()
        self.assertIn('Tujuan terbaca', tor)
        isi_tor = tor[tor.index('data-tor'):]
        isi_tor = isi_tor[:isi_tor.index('</main>')]
        self.assertNotIn('<form', isi_tor)


class KegiatanTests(Dasar):
    def test_tambah_kegiatan_dengan_jadwal_tiga_bulan(self):
        resp = self.client.post(self.url('proker_kegiatan_tambah'), self.isian())
        self.assertRedirects(resp, self.ke_tahap_7(), fetch_redirect_response=False)
        keg = self.prog_a.kegiatan.get()
        self.assertEqual(
            (keg.rincian, keg.jadwal_bulan, keg.pj_teks, keg.perspektif, keg.urutan),
            ('Pelatihan cuci tangan', [2, 5, 11], 'Ns. Uji', 'PROSES_BISNIS_INTERNAL', 1))

    def test_master_kosong_tetap_bisa_dan_perspektif_manual(self):
        SasaranBSC.objects.all().delete()
        html = self.html()
        self.assertIn('name="perspektif"', html)
        self.client.post(self.url('proker_kegiatan_tambah'), self.isian(perspektif='KEUANGAN'))
        self.assertEqual(self.prog_a.kegiatan.get().perspektif, 'KEUANGAN')

    def test_sasaran_master_mengisi_perspektif_dan_nonaktif_tidak_ditawarkan(self):
        aktif = SasaranBSC.objects.create(perspektif='PELANGGAN', kode='T53-1', sasaran='Puas')
        mati = SasaranBSC.objects.create(
            perspektif='KEUANGAN', kode='T53-2', sasaran='Lama', aktif=False)
        html = self.html()
        self.assertIn('T53-1', html)
        self.assertNotIn('T53-2', html)
        self.client.post(self.url('proker_kegiatan_tambah'),
                         self.isian(sasaran_bsc=aktif.pk, perspektif=''))
        self.assertEqual(self.prog_a.kegiatan.get().perspektif, 'PELANGGAN')
        resp = self.client.post(self.url('proker_kegiatan_tambah'), self.isian(sasaran_bsc=mati.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.prog_a.kegiatan.count(), 1)

    def test_hanya_imut_disetujui_di_pilihan(self):
        setuju = self.imut('IMU-T53-YA')
        usul = self.imut('IMU-T53-USUL', status='USULAN')
        tolak = self.imut('IMU-T53-TOLAK', status='DITOLAK')
        lain = self.imut('IMU-T53-LAIN', program=self.prog_b)
        resp = self.layar()
        nilai = [str(v) for v, _ in resp.context['form_tambah'].fields['program_indikator'].choices]
        self.assertEqual(nilai, ['', str(setuju.pk)])
        for pi in (usul, tolak, lain):
            resp = self.client.post(
                self.url('proker_kegiatan_tambah'), self.isian(program_indikator=pi.pk))
            self.assertEqual(resp.status_code, 200)
        self.assertFalse(KegiatanProker.objects.exists())

    def test_isian_ditolak_tetap_tampil(self):
        resp = self.client.post(self.url('proker_kegiatan_tambah'), self.isian(
            rincian='Harus bertahan', kode_ep='ZZZ 9 EP 9'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('ZZZ 9 EP 9', self.pesan(resp))
        html = resp.content.decode()
        self.assertIn('Harus bertahan', html)
        self.assertIn('value="ZZZ 9 EP 9"', html)
        self.assertEqual(resp.context['url_layar'], self.ke_tahap_7())
        self.assertFalse(KegiatanProker.objects.exists())

    def test_ep_terpilih_tersimpan_dan_tampil(self):
        fw = Framework.active() or Framework.objects.create(name='Uji', code='UJI53', is_active=True)
        kategori = Category.objects.create(framework=fw, code='T53K', name='Kategori')
        ep = StandardItem.objects.create(category=kategori, code='T53K 1 EP 1', description='d')
        self.client.post(self.url('proker_kegiatan_tambah'), self.isian(kode_ep='t53k 1 ep 1'))
        keg = self.prog_a.kegiatan.get()
        self.assertEqual(list(keg.ep_terkait.all()), [ep])
        self.assertIn('T53K 1 EP 1', self.html())
        self.client.post(self.url('proker_kegiatan_ubah', None, keg.pk), self.isian(kode_ep=''))
        self.assertEqual(list(keg.ep_terkait.all()), [])

    def test_nul_dibuang_dan_jadwal_tak_sah_jadi_pesan(self):
        self.client.post(self.url('proker_kegiatan_tambah'), self.isian(rincian='a\x00b'))
        self.assertEqual(self.prog_a.kegiatan.get().rincian, 'ab')
        for nilai in (['13'], ['x']):
            resp = self.client.post(
                self.url('proker_kegiatan_tambah'), self.isian(jadwal_bulan=nilai))
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.prog_a.kegiatan.count(), 1)

    def test_ubah_mempertahankan_indikator_yang_kemudian_ditolak(self):
        pi = self.imut('IMU-T53-UBAH')
        keg = self.keg(program_indikator=pi)
        pi.status_penetapan = 'DITOLAK'
        pi.save()
        resp = self.client.post(
            self.url('proker_kegiatan_ubah', None, keg.pk),
            self.isian(rincian='Diubah', program_indikator=pi.pk, jadwal_bulan=['1']))
        self.assertRedirects(resp, self.ke_tahap_7(), fetch_redirect_response=False)
        keg.refresh_from_db()
        self.assertEqual((keg.rincian, keg.program_indikator, keg.jadwal_bulan), ('Diubah', pi, [1]))

    def test_penolakan_layanan_mempertahankan_isian_kegiatan(self):
        keg = self.keg()
        for nama, fungsi, args in (('proker_kegiatan_tambah', 'buat_kegiatan', []),
                                   ('proker_kegiatan_ubah', 'ubah_kegiatan', [keg.pk])):
            with self.subTest(nama), mock.patch.object(layanan, fungsi, side_effect=ValidationError(
                    {'rincian': 'Ditolak layanan.', 'urutan': 'Galat tanpa isian.'})):
                resp = self.client.post(
                    self.url(nama, None, *args), self.isian(rincian='Jangan hilang'))
                self.assertEqual(resp.status_code, 200)
                self.assertIn('Ditolak layanan.', self.pesan(resp))
                self.assertIn('Galat tanpa isian.', self.pesan(resp))
                self.assertIn('Jangan hilang', resp.content.decode())
                self.assertEqual(resp.context['url_layar'], self.ke_tahap_7())

    def test_ganti_sasaran_perspektif_mengikuti(self):
        lama = SasaranBSC.objects.create(perspektif='KEUANGAN', kode='T53-F1', sasaran='Lama')
        baru = SasaranBSC.objects.create(perspektif='PELANGGAN', kode='T53-F2', sasaran='Baru')
        keg = self.keg(sasaran_bsc=lama, perspektif='KEUANGAN')
        url = self.url('proker_kegiatan_ubah', None, keg.pk)
        resp = self.client.post(url, self.isian(sasaran_bsc=baru.pk, perspektif='KEUANGAN'))
        self.assertRedirects(resp, self.ke_tahap_7(), fetch_redirect_response=False)
        keg.refresh_from_db()
        self.assertEqual((keg.sasaran_bsc, keg.perspektif), (baru, 'PELANGGAN'))

    def test_perspektif_sengaja_diubah_dan_bertentangan_ditolak(self):
        lama = SasaranBSC.objects.create(perspektif='KEUANGAN', kode='T53-F3', sasaran='Lama')
        baru = SasaranBSC.objects.create(perspektif='PELANGGAN', kode='T53-F4', sasaran='Baru')
        keg = self.keg(sasaran_bsc=lama, perspektif='KEUANGAN')
        url = self.url('proker_kegiatan_ubah', None, keg.pk)
        for sasaran in (lama, baru):
            resp = self.client.post(
                url, self.isian(sasaran_bsc=sasaran.pk, perspektif='PROSES_BISNIS_INTERNAL'))
            self.assertEqual(resp.status_code, 200)
            self.assertIn('Perspektif harus mengikuti sasaran BSC', self.pesan(resp))
        keg.refresh_from_db()
        self.assertEqual((keg.sasaran_bsc, keg.perspektif), (lama, 'KEUANGAN'))

    def test_hapus_kegiatan_tanpa_bukti_dan_tombolnya_berkonfirmasi(self):
        keg = self.keg()
        self.item(keg)
        TorKegiatan.objects.create(kegiatan=keg)
        self.assertRegex(self.html(), r'data-konfirmasi="Hapus kegiatan')
        self.client.post(self.url('proker_kegiatan_hapus', None, keg.pk))
        self.assertFalse(KegiatanProker.objects.exists())
        self.assertFalse(ItemRAB.objects.exists())

    def test_hapus_kegiatan_dengan_tor_berbukti_ditolak(self):  # F5-R8
        keg = self.keg()
        tor = TorKegiatan.objects.create(kegiatan=keg)
        BuktiProker.objects.create(jenis='TOR', nama='tor.pdf', tor=tor)
        resp = self.client.post(self.url('proker_kegiatan_hapus', None, keg.pk))
        self.assertIn('bukti', self.pesan(resp))
        with self.assertRaises(layanan.KegiatanDitolak):
            layanan.hapus_kegiatan(self.prog_a, keg.pk, self.kepala_a)
        self.assertTrue(KegiatanProker.objects.filter(pk=keg.pk).exists())
        self.assertEqual(BuktiProker.objects.count(), 1)

    def test_get_tidak_membuat_baris(self):  # RF-5
        self.imut('IMU-T53-GET')
        keg = self.keg()
        self.layar()
        self.assertEqual(self.client.get(self.url('proker_tor', None, keg.pk)).status_code, 200)
        self.assertEqual(
            (KegiatanProker.objects.count(), ItemRAB.objects.count(), TorKegiatan.objects.count()),
            (1, 0, 0))
        for nama, args in (('proker_kegiatan_tambah', []), ('proker_kegiatan_usulan', []),
                           ('proker_kegiatan_hapus', [keg.pk]), ('proker_rab_item', [keg.pk]),
                           ('proker_mode_anggaran', []), ('proker_tor_unggah', [keg.pk])):
            self.assertEqual(self.client.get(self.url(nama, None, *args)).status_code, 405, nama)

    def test_tombol_kirim_sekali(self):
        self.keg()
        html = self.html()
        isi = html[html.index('data-tahap-kegiatan'):html.index('data-zona="3"')]
        formulir = re.findall(r'<form[^>]*>', isi)
        self.assertTrue(formulir)
        for tag in formulir:
            self.assertIn('data-sekali', tag)
        self.assertNotIn('onsubmit', isi)
        self.assertNotIn('<script>', isi)


class UsulanTests(Dasar):
    def test_pakai_usulan_sekali_walau_dikirim_dua_kali(self):
        pi = self.imut('IMU-T53-U')
        html = self.html()
        self.assertIn(USULAN, html)
        self.assertIn('Pakai usulan', html)
        for _ in range(2):
            resp = self.client.post(
                self.url('proker_kegiatan_usulan'), {'program_indikator_id': pi.pk})
            self.assertRedirects(resp, self.ke_tahap_7(), fetch_redirect_response=False)
        keg = self.prog_a.kegiatan.get()
        self.assertEqual(keg.program_indikator, pi)
        self.assertEqual(self.layar().context['usulan'], [])
        self.assertIn(USULAN, self.html())  # ditandai sampai kegiatannya disunting
        self.client.post(self.url('proker_kegiatan_ubah', None, keg.pk),
                         self.isian(program_indikator=pi.pk))
        self.assertNotIn(USULAN, self.html())

    def test_indikator_program_lain_atau_teks_ditolak(self):
        lain = self.imut('IMU-T53-UL', program=self.prog_b)
        for nilai in (lain.pk, 'x', ''):
            resp = self.client.post(
                self.url('proker_kegiatan_usulan'), {'program_indikator_id': nilai})
            self.assertIn('tidak ditemukan', self.pesan(resp))
        self.assertFalse(KegiatanProker.objects.exists())


class GanttTests(Dasar):
    def baris(self, html, kegiatan):
        return re.search(rf'<tr data-gantt-baris="{kegiatan.pk}".*?</tr>', html, re.S).group(0)

    def test_gantt_sel_terarsir_sesuai_jadwal(self):
        keg = self.keg(jadwal_bulan=[2, 5, 11], pj_teks='Ns. Gantt')
        baris = self.baris(self.html(), keg)
        sel = re.findall(r'<td[^>]*data-bulan="(\d+)"[^>]*>(.*?)</td>', baris, re.S)
        self.assertEqual([int(b) for b, _ in sel], list(range(1, 13)))
        self.assertEqual(
            [int(b) for b in re.findall(r'<td class="pmkp-gantt-on" data-bulan="(\d+)"', baris)],
            [2, 5, 11])
        for bulan, isi in sel:  # status berupa teks, bukan hanya warna
            self.assertEqual('Ya' in isi, int(bulan) in (2, 5, 11), bulan)
        self.assertIn('Ns. Gantt', baris)

    def test_jadwal_bukan_daftar_dianggap_kosong(self):  # F5-R17
        rusak = [5, 'semua', {'1': True}, None]
        kegiatan = [self.keg(jadwal_bulan=nilai) for nilai in rusak[:-1]]
        for baris in layanan.matriks_gantt(self.prog_a):
            self.assertEqual(baris['bulan'], [False] * 12)
        resp = self.layar()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['gantt']), len(kegiatan))


class RabTests(Dasar):
    def test_angka_indonesia_dipahami(self):
        keg = self.keg()
        url = self.url('proker_rab_item', None, keg.pk)
        for volume, harga, v, h in (
                ('2,5', '1.500.000', '2.5', '1500000'), ('10', '750', '10', '750'),
                ('1.000', '2.500', '1000', '2500'), ('2,25', '750,00', '2.25', '750')):
            resp = self.client.post(url, self.isian_rab(volume=volume, harga_satuan=harga))
            self.assertRedirects(resp, self.ke_tahap_7(), fetch_redirect_response=False)
            item = keg.rab.order_by('-pk').first()
            self.assertEqual((item.volume, item.harga_satuan), (Decimal(v), Decimal(h)))

    def test_angka_tak_terbaca_jadi_pesan_bukan_500(self):
        keg = self.keg()
        url = self.url('proker_rab_item', None, keg.pk)
        for kw in ({'volume': '2.5'}, {'volume': '0.500'}, {'harga_satuan': '1,500,000'},
                   {'harga_satuan': '1,500'}, {'volume': '-1'}, {'volume': 'dua'},
                   {'volume': '1e3'}, {'volume': 'NaN'}, {'volume': '١'},
                   {'volume': '100000000'}, {'harga_satuan': '1.000.000.000.000'},
                   {'harga_satuan': '9' * 5000}, {'volume': ''}, {'uraian': 'x' * 251}):
            with self.subTest(kw=str(kw)[:60]):
                resp = self.client.post(url, self.isian_rab(**{'satuan': 'bertahan', **kw}))
                self.assertEqual(resp.status_code, 200)
                self.assertIn('value="bertahan"', resp.content.decode())
                self.assertTrue(self.pesan(resp))
        self.assertFalse(ItemRAB.objects.exists())
        resp = self.client.post(url, self.isian_rab(volume='-1'))
        self.assertIn('negatif', self.pesan(resp))
        resp = self.client.post(url, self.isian_rab(volume='2.5'))
        self.assertIn('koma untuk desimal', self.pesan(resp))

    def test_harga_satuan_hanya_rupiah_utuh(self):
        keg = self.keg()
        url = self.url('proker_rab_item', None, keg.pk)
        for harga in ('750,50', '1.500,5'):
            resp = self.client.post(url, self.isian_rab(harga_satuan=harga))
            self.assertEqual(resp.status_code, 200)
            self.assertIn('Harga satuan ditulis dalam rupiah utuh, tanpa sen.', self.pesan(resp))
        self.assertFalse(ItemRAB.objects.exists())

    def test_penolakan_layanan_mempertahankan_isian_item(self):
        keg = self.keg()
        with mock.patch.object(layanan, 'tambah_item_rab', side_effect=ValidationError(
                {'kegiatan': 'Ditolak layanan.'})):
            resp = self.client.post(
                self.url('proker_rab_item', None, keg.pk), self.isian_rab(uraian='Tetap ada'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Ditolak layanan.', self.pesan(resp))
        self.assertIn('value="Tetap ada"', resp.content.decode())
        self.assertEqual(resp.context['url_layar'], self.ke_tahap_7())

    def test_total_tampil_dan_hapus_item(self):
        keg = self.keg()
        a = self.item(keg, '2', '500000')
        self.item(self.keg(), '1', '234567')
        html = self.html()
        self.assertIn('Rp 1.000.000', html)
        self.assertIn('Rp 1.234.567', html)
        self.assertRegex(html, r'data-konfirmasi="Hapus item RAB')
        self.client.post(self.url('proker_rab_hapus', None, a.pk))
        self.assertEqual(ItemRAB.objects.count(), 1)

    def test_mode_anggaran(self):
        url = self.url('proker_mode_anggaran')
        self.client.post(url, {'mode_anggaran': 'USULAN_RAB'})
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.mode_anggaran, 'USULAN_RAB')
        resp = self.client.post(url, {'mode_anggaran': 'BEBAS'})
        self.assertIn('tidak dikenal', self.pesan(resp))
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.mode_anggaran, 'USULAN_RAB')

    def test_konsolidasi_status_dan_dua_jumlah(self):  # F5-R16
        self.item(self.keg(), '1', '1000')
        self.item(self.keg(self.prog_b), '1', '2000')
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        self.assertNotIn('data-konsolidasi', self.html())  # level 4 tanpa turunan
        self.client.force_login(self.kepala_irin)
        resp = self.layar(self.prog_irin)
        html = resp.content.decode()
        blok = html[html.index('data-konsolidasi'):html.index('data-zona="3"')]
        for teks in ('Bangsal A', 'Bangsal B', 'Ditetapkan', 'Draf', 'Semua program',
                     'Sudah ditetapkan', 'Rp 3.000', 'Rp 1.000', 'Rp 2.000'):
            self.assertIn(teks, blok)
        self.assertEqual(
            resp.context['jumlah_konsolidasi'],
            {'semua': Decimal('3000.00'), 'ditetapkan': Decimal('1000.00')})

    def test_kueri_tidak_bertambah_per_kegiatan_item_dan_unit(self):
        self.client.force_login(self.kepala_irin)
        pi = self.imut('IMU-T53-K0', program=self.prog_irin)
        masalah = MasalahUnit.objects.create(program=self.prog_irin, judul='M')

        def isi(n):
            keg = self.keg(self.prog_irin, masalah=masalah, program_indikator=pi, jadwal_bulan=[1])
            self.item(keg)
            self.item(keg)
            unit = make_unit(f'T53-K{n}', f'U{n}', level=4, jenjang_proker=4, induk_proker=self.irin)
            self.item(self.keg(buat_program(unit, 2027, self.admin)))
            self.imut(f'IMU-T53-K{n}', program=self.prog_irin, masalah=masalah)

        def hitung():
            ProgramKerja.objects.filter(pk=self.prog_irin.pk).update(status='DRAF')
            self.layar(self.prog_irin)
            with CaptureQueriesContext(connection) as kueri:
                self.assertEqual(self.layar(self.prog_irin).status_code, 200)
            return len(kueri)


        PenugasanPMKP.objects.create(user=self.kepala_irin, unit=self.irin, peran='PJ_PMKP_UNIT')
        isi(1)
        sedikit = hitung()
        for n in range(2, 7):
            isi(n)
        self.assertEqual(hitung(), sedikit)


class TorTests(Dasar):
    def setUp(self):
        super().setUp()
        self.kegiatan = self.keg(rincian='Rapat TOR')
        self.url_tor = self.url('proker_tor', None, self.kegiatan.pk)

    def test_simpan_dan_tampil(self):
        resp = self.client.post(self.url_tor, {
            'latar_belakang': 'Baris 1\r\nBaris 2', 'tujuan': 'a\x00b', 'sasaran': '',
            'metode': '', 'jadwal_teks': 'Maret', 'pj': 'Ns. TOR'})
        self.assertRedirects(resp, self.url_tor, fetch_redirect_response=False)
        tor = TorKegiatan.objects.get()
        self.assertEqual((tor.latar_belakang, tor.tujuan, tor.pj), ('Baris 1\nBaris 2', 'ab', 'Ns. TOR'))
        self.assertIn('Ns. TOR', self.client.get(self.url_tor).content.decode())

    def test_isian_ditolak_tetap_tampil(self):
        resp = self.client.post(self.url_tor, {'tujuan': 'Jangan hilang', 'pj': 'x' * 201})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Jangan hilang', resp.content.decode())
        self.assertFalse(TorKegiatan.objects.exists())

    def kirim(self, *berkas, **kw):
        data = {'pemilik': 'tor', 'pemilik_id': self.kegiatan.pk, 'jenis': 'TOR',
                'berkas': list(berkas), **kw}
        return self.client.post(self.url('proker_tor_unggah', None, self.kegiatan.pk), data)

    def test_tor_unggah_memakai_validasi_berkas(self):
        with mock.patch.object(layanan_bukti, 'upload_to_supabase_storage',
                               return_value=HASIL_UNGGAH) as simpan:
            for nama, isi in (('a.exe', b'MZ'), ('a.mp4', b'x' * 16), ('a.pdf', b'MZ' * 8)):
                resp = self.kirim(SimpleUploadedFile(nama, isi))
                self.assertIn(nama, self.pesan(resp), nama)
            simpan.assert_not_called()
            self.assertFalse(BuktiProker.objects.exists())
            resp = self.kirim(SimpleUploadedFile('tor.pdf', PDF))
        self.assertRedirects(resp, self.url_tor, fetch_redirect_response=False)
        bukti = BuktiProker.objects.get()
        self.assertEqual((bukti.tor.kegiatan, bukti.jenis, bukti.program_id), (self.kegiatan, 'TOR', None))
        html = self.client.get(self.url_tor).content.decode()
        unduh = reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk])
        self.assertIn(unduh, html)
        self.assertEqual(self.client.get(unduh).status_code, 302)
        self.client.force_login(self.kepala_b)
        self.assertEqual(self.client.get(unduh).status_code, 403)

    def test_formulir_unggah_memakai_rute_langsung(self):
        html = self.client.get(self.url_tor).content.decode()
        form = re.search(r'<form[^>]*data-form-unggah="tor"[^>]*>', html).group(0)
        self.assertIn(f'action="{self.url("proker_tor_unggah", None, self.kegiatan.pk)}"', form)
        self.assertIn(f'data-url-tiket="{self.url("proker_unggah_tiket")}"', form)
        self.assertNotIn('data-batas-video', form)
        self.assertIn('proker_unggah', html)

    @override_settings(SUPABASE_URL='https://uji.supabase.co', SUPABASE_KEY='sb_publishable_x')
    def test_berkas_besar_dan_video_lewat_tiket(self):
        isian = {'pemilik': 'tor', 'pemilik_id': self.kegiatan.pk, 'jenis': 'TOR'}
        url = self.url('proker_unggah_tiket')
        balasan = mock.Mock(status_code=200, json=lambda: {'url': '/object/upload/sign/x?token=t'})
        with mock.patch.dict(os.environ, {'SUPABASE_STORAGE_SERVICE_KEY': 'sb_secret_uji'}), \
                mock.patch('akreditasi.unggah_langsung.requests.post', return_value=balasan):
            besar = self.client.post(url, {**isian, 'nama': 'b.pdf', 'ukuran': str(5 * 1024 * 1024)})
            video = self.client.post(url, {**isian, 'nama': 'b.mp4', 'ukuran': '1000'})
        self.assertEqual(besar.status_code, 200, besar.content)
        self.assertEqual(video.status_code, 400)
        self.assertFalse(TorKegiatan.objects.exists())  # tiket tidak membuat baris

    def test_tiket_tor_kegiatan_lain_404(self):  # RF-1
        keg_b = self.keg(self.prog_b)
        resp = self.client.post(self.url('proker_unggah_tiket'), {
            'pemilik': 'tor', 'pemilik_id': keg_b.pk, 'jenis': 'TOR', 'nama': 'a.pdf', 'ukuran': '9'})
        self.assertEqual(resp.status_code, 404)

    def test_bukti_untuk_kegiatan_yang_sudah_dihapus_ditolak(self):
        tor = TorKegiatan.objects.create(kegiatan=self.kegiatan)
        KegiatanProker.objects.filter(pk=self.kegiatan.pk).delete()
        berkas = SimpleUploadedFile('a.pdf', PDF, content_type='application/pdf')
        with mock.patch.object(layanan_bukti, 'upload_to_supabase_storage',
                               return_value=HASIL_UNGGAH):
            with self.assertRaises(layanan_bukti.BuktiDitolak):
                layanan_bukti.unggah_bukti(berkas, 'TOR', tor, self.kepala_a)


class BiayaTorTests(Dasar):
    def setUp(self):
        super().setUp()
        self.kegiatan = self.keg()
        self.url_tor = self.url('proker_tor', None, self.kegiatan.pk)

    def blok(self):
        html = self.client.get(self.url_tor).content.decode()
        mulai = html.index('data-biaya-tor')
        return html[mulai:html.index('</section>', mulai)]

    def test_biaya_dari_rab_tampil_untuk_penulis_dan_pembaca(self):
        self.item(self.kegiatan, '2', '500000')
        self.item(self.kegiatan, '1', '234567')
        for user in (self.kepala_a, self.kepala_irin):
            self.client.force_login(user)
            blok = self.blok()
            for teks in ('Biaya (dari RAB)', 'Barang', 'Rp 1.000.000', 'Rp 1.234.567'):
                self.assertIn(teks, blok)
            self.assertNotIn('<input', blok)
        biaya = layanan.biaya_tor(self.kegiatan)
        self.assertEqual(
            (biaya['tanpa_biaya'], len(biaya['item']), biaya['total']),
            (False, 2, Decimal('1234567.00')))

    def test_tanpa_item_dan_tanpa_biaya(self):
        self.assertIn('Belum ada item RAB', self.blok())
        KegiatanProker.objects.filter(pk=self.kegiatan.pk).update(tanpa_biaya=True)
        blok = self.blok()
        self.assertIn('Tanpa biaya', blok)
        self.assertNotIn('Belum ada item RAB', blok)
        self.assertFalse(TorKegiatan.objects.exists())


class TorUnggahTests(Dasar):
    def setUp(self):
        super().setUp()
        self.kegiatan = self.keg()

    def kirim(self, nama, isi=PDF):
        return self.client.post(
            self.url('proker_tor_unggah', None, self.kegiatan.pk),
            {'jenis': 'TOR', 'berkas': SimpleUploadedFile(nama, isi)})

    def test_unggahan_ditolak_tidak_meninggalkan_tor_kosong(self):
        with mock.patch.object(layanan_bukti, 'upload_to_supabase_storage',
                               return_value={'success': False, 'error': 'mati'}):
            for nama, isi in (('a.exe', b'MZ'), ('a.pdf', b'MZ' * 8), ('a.txt.mp4', b'x' * 16),
                              ('baik.pdf', PDF)):
                self.assertIn(nama, self.pesan(self.kirim(nama, isi)), nama)
        self.assertFalse(TorKegiatan.objects.exists())
        self.assertFalse(BuktiProker.objects.exists())

    def test_pesan_penolakan_rute_biasa_tanpa_mp4_dalam_daftar(self):
        pesan = self.pesan(self.kirim('a.mp4', b'x' * 16))
        self.assertIn('tidak diizinkan', pesan)
        self.assertNotIn('MP4', pesan)


@override_settings(SUPABASE_URL=BASIS + '/', SUPABASE_KEY='sb_publishable_x', SUPABASE_BUCKET=BUCKET)
class TorLangsungTests(Dasar):
    def setUp(self):
        super().setUp()
        self.kegiatan = self.keg()
        for tiruan in (
                mock.patch.dict(os.environ, {'SUPABASE_STORAGE_SERVICE_KEY': KUNCI}),
                mock.patch.object(ul, 'BATAS_RUTE_BIASA', 0),
                mock.patch.object(ul.requests, 'post', side_effect=balasan_tanda_tangan),
                mock.patch.object(ul.requests, 'get', return_value=objek())):
            tiruan.start()
            self.addCleanup(tiruan.stop)

    def isian(self, kegiatan=None, **kw):
        return {'pemilik': 'tor', 'pemilik_id': (kegiatan or self.kegiatan).pk, 'jenis': 'TOR', **kw}

    def minta(self, nama='Kerangka.pdf'):
        return self.client.post(
            self.url('proker_unggah_tiket'), self.isian(nama=nama, ukuran=str(len(PDF_GUDANG))))

    def selesai(self, tiket, kegiatan=None):
        return self.client.post(
            self.url('proker_unggah_selesai'), self.isian(kegiatan, tiket=tiket))

    def test_tiket_lalu_selesai_mencatat_bukti_tor(self):
        tiket = self.minta().json()['tiket']
        self.assertFalse(TorKegiatan.objects.exists())
        pertama, kedua = self.selesai(tiket), self.selesai(tiket)
        self.assertEqual((pertama.status_code, kedua.status_code), (200, 200), pertama.content)
        bukti = BuktiProker.objects.get()
        self.assertEqual((bukti.tor.kegiatan, bukti.nama), (self.kegiatan, 'Kerangka.pdf'))
        self.assertEqual(TorKegiatan.objects.count(), 1)

    def test_tiket_tidak_bisa_dipakai_untuk_kegiatan_lain(self):
        lain = self.keg()
        resp = self.selesai(self.minta().json()['tiket'], lain)
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(resp.json()['tiket_mati'])
        self.assertFalse(BuktiProker.objects.exists())
        self.assertFalse(TorKegiatan.objects.exists())

    def test_tiket_dan_selesai_pada_program_disetujui_ditolak(self):
        tiket = self.minta().json()['tiket']
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DISETUJUI')
        self.assertEqual(self.minta().status_code, 403)
        self.assertEqual(self.selesai(tiket).status_code, 403)
        self.assertFalse(BuktiProker.objects.exists())
        self.assertFalse(TorKegiatan.objects.exists())

    def test_pesan_tiket_hanya_menyebut_format_yang_diterima(self):
        for nama in ('a.gif', 'a.mp3'):
            pesan = self.minta(nama).json()['error']
            self.assertIn('ZIP', pesan)
            self.assertNotIn('MP4', pesan)
        program = self.client.post(self.url('proker_unggah_tiket'), {
            'pemilik': 'program', 'jenis': 'NOTULEN', 'nama': 'a.gif', 'ukuran': '10'})
        self.assertIn('MP4', program.json()['error'])


TOLAK_TANDA = ('Kegiatan ini masih punya item RAB. Hapus itemnya dulu sebelum menandai tanpa '
               'biaya.')
TOLAK_ITEM = ('Kegiatan ini ditandai tanpa biaya. Hapus tanda itu dulu sebelum menambah item '
              'RAB.')


class TanpaBiayaTests(Dasar):  # X1
    def test_tandai_tanpa_biaya_pada_kegiatan_ber_rab_ditolak(self):
        keg = self.keg()
        self.item(keg)
        resp = self.client.post(
            self.url('proker_kegiatan_ubah', None, keg.pk),
            self.isian(tanpa_biaya='on', rincian='Jangan hilang'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn(TOLAK_TANDA, self.pesan(resp))
        self.assertIn('Jangan hilang', resp.content.decode())
        keg.refresh_from_db()
        self.assertFalse(keg.tanpa_biaya)

    def test_tambah_item_pada_kegiatan_tanpa_biaya_ditolak(self):
        keg = self.keg(tanpa_biaya=True)
        resp = self.client.post(
            self.url('proker_rab_item', None, keg.pk), self.isian_rab(), follow=True)
        self.assertIn(TOLAK_ITEM, self.pesan(resp))
        self.assertFalse(ItemRAB.objects.exists())

    def test_formulir_item_tidak_tampil_pada_kegiatan_tanpa_biaya(self):
        gratis, biasa = self.keg(tanpa_biaya=True), self.keg()
        html = self.html()
        self.assertNotIn(f'data-rab-tambah="{gratis.pk}"', html)
        self.assertNotIn(self.url('proker_rab_item', None, gratis.pk), html)
        self.assertIn(f'data-rab-tambah="{biasa.pk}"', html)

    def test_tandai_tanpa_biaya_tanpa_item_diterima(self):
        keg = self.keg()
        resp = self.client.post(
            self.url('proker_kegiatan_ubah', None, keg.pk), self.isian(tanpa_biaya='on'))
        self.assertRedirects(resp, self.ke_tahap_7(), fetch_redirect_response=False)
        keg.refresh_from_db()
        self.assertTrue(keg.tanpa_biaya)


class RincianBSCTests(Dasar):  # X3
    def test_kartu_menampilkan_kpi_target_dan_ep(self):
        sasaran = SasaranBSC.objects.create(
            perspektif='KEUANGAN', kode='T53-X3', sasaran='Efisiensi', kpi='KPI uji master',
            target_teks='Target uji master', ep_teks='EP uji master')
        keg = self.keg(sasaran_bsc=sasaran, perspektif='KEUANGAN')
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        html = self.html()
        kartu = html[html.index(f'data-kegiatan="{keg.pk}"'):html.index('data-gantt')]
        for teks in ('KPI uji master', 'Target uji master', 'EP uji master'):
            self.assertIn(teks, kartu)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        pilihan = self.layar().context['form_tambah'].fields['sasaran_bsc'].choices
        self.assertIn((sasaran.pk, 'T53-X3 - Efisiensi'), list(pilihan))


class TautanKonsolidasiTests(Dasar):  # X4
    def test_unit_di_luar_lingkup_baca_tanpa_tautan(self):
        # Anak organisasi instalasi tanpa induk perencanaan: ikut dijumlah, tetapi tak terbaca.
        luar = make_unit('T53-LUAR', 'Bangsal Luar', level=4, parent=self.irin, jenjang_proker=4)
        prog_luar = buat_program(luar, 2027, self.admin)
        self.item(self.keg(prog_luar), '1', '7000')
        self.client.force_login(self.kepala_irin)
        self.assertEqual(self.layar(prog_luar).status_code, 403)
        html = self.html(self.prog_irin)
        blok = html[html.index('data-konsolidasi'):html.index('data-zona="3"')]
        self.assertIn(prog_luar.nomor, blok)
        self.assertIn('Rp 7.000', blok)
        self.assertNotIn(self.url('proker_program_layar', prog_luar), blok)
        self.assertIn(self.url('proker_program_layar', self.prog_a), blok)


class AdminTests(TestCase):
    def test_sasaran_bsc_terdaftar(self):  # F5-R12
        model_admin = admin.site._registry[SasaranBSC]
        self.assertIn('aktif', model_admin.list_filter)


class PeringatanCetakTests(Dasar):
    """F8-R15: isian bebas yang ikut tercetak diberi peringatan nama pasien."""

    KALIMAT = ('Isian ini ikut tercetak di dokumen program. '
               'Jangan tulis nama pasien atau nomor rekam medis.')

    def formulir(self, url, penanda):
        html = self.client.get(url).content.decode()
        ditemukan = [f for f in re.findall(r'<form\b.*?</form>', html, re.S) if penanda in f]
        self.assertTrue(ditemukan, f'{penanda} tidak ada di {url}')
        return ditemukan

    def test_formulir_koreksi_rtl_memuat_peringatan(self):  # L8
        rtl = RencanaTindakLanjut.objects.create(
            program=self.prog_a, pemicu='MANUAL', tahun=2027, rtl_capa='Perbaiki')
        for form in self.formulir(
                f'{self.url("proker_program_layar")}?tahap=9&rtl={rtl.pk}', 'data-form-rtl '):
            self.assertEqual(form.count(self.KALIMAT), 1)
            self.assertIn('name="akar1"', form)
            self.assertIn('name="rtl_capa"', form)

    def test_formulir_pelaksanaan_indikator_dan_unggah_dokumen_memuat_peringatan(self):
        layar = self.url('proker_program_layar')
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='Masalah cetak')
        indikator = self.imut('IMU-CETAK').indikator
        daftar = [
            (self.url('proker_indikator_dari_masalah', None, masalah.pk), 'data-form-isian'),
            (self.url('proker_indikator_profil', None, indikator.pk), 'data-form-isian'),
            (f'{layar}?tahap=4', 'value="dokumen"'),
        ]
        for url, penanda in daftar:
            with self.subTest(url=url):
                for form in self.formulir(url, penanda):
                    self.assertEqual(form.count(self.KALIMAT), 1)
        # Alasan kegiatan tidak dilakukan tercetak di laporan triwulan.
        kegiatan = self.keg(jadwal_bulan=[1])
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DISETUJUI')
        with mock.patch('django.utils.timezone.localdate', return_value=date(2027, 3, 10)):
            for form in self.formulir(
                    f'{layar}?tahap=8&kegiatan={kegiatan.pk}&bulan=1', 'data-form-pelaksanaan'):
                self.assertEqual(form.count(self.KALIMAT), 1)
                self.assertIn('name="alasan"', form)

    def test_setiap_formulir_isian_tercetak_memuat_peringatan(self):
        kegiatan = self.keg()
        layar = self.url('proker_program_layar')
        daftar = [
            (f'{layar}?tahap=5', 'data-form-masalah'),
            (f'{layar}?tahap=7', 'name="mitigasi"'),
            (f'{layar}?tahap=7', 'data-form-rab'),
            (f'{layar}?tahap=9', 'data-form-rtl-manual'),
            (self.url('proker_tor', None, kegiatan.pk), 'data-form-tor'),
        ]
        for url, penanda in daftar:
            with self.subTest(url=url, penanda=penanda):
                for form in self.formulir(url, penanda):
                    self.assertEqual(form.count(self.KALIMAT), 1)
        # Tahap 4 RK-UNIT tidak dicetak, jadi peringatannya hanya pada jenis program lain.
        self.client.force_login(self.kepala_irin)
        for form in self.formulir(
                f'{self.url("proker_program_layar", self.prog_irin)}?tahap=4',
                'name="pendahuluan"'):
            self.assertEqual(form.count(self.KALIMAT), 1)


class TeksDokumenTests(Dasar):
    """F8-R39: Bab V, IX, X, dan XI diisi di Tahap 7."""

    JUDUL = 'Teks dokumen: cara melaksanakan, evaluasi, pencatatan, dan penutup'
    ISIAN = {
        'cara_melaksanakan': ('Bab V.', 'Pendampingan di ruangan tiap pekan.'),
        'evaluasi_pelaporan': ('Bab IX.', 'Temuan dibahas saat serah terima.'),
        'pencatatan_pelaporan': ('Bab X.', 'Rekap disimpan kepala ruang.'),
        'penutup': ('Bab XI.', 'Demikian program ini disusun.'),
    }

    def kirim(self, **data):
        return self.client.post(self.url('proker_program_isian', self.prog_irin), data)

    def test_diisi_di_tahap_7_lalu_tercetak_di_bab_yang_benar(self):
        self.client.force_login(self.kepala_irin)
        html = self.html(self.prog_irin)
        self.assertIn(self.JUDUL, html)
        for nama in self.ISIAN:
            self.assertIn(f'name="{nama}"', html)
        form = next(f for f in re.findall(r'<form\b.*?</form>', html, re.S) if 'name="penutup"' in f)
        self.assertEqual(form.count(PeringatanCetakTests.KALIMAT), 1)
        for bantuan in ('metode dan frekuensi', 'tanggal 5', 'bukti UANG', 'tanda tangan'):
            self.assertIn(bantuan, html)

        resp = self.kirim(tahap='7', **{n: teks for n, (_, teks) in self.ISIAN.items()})

        self.assertRedirects(resp, self.ke_tahap_7(self.prog_irin), fetch_redirect_response=False)
        html = self.html(self.prog_irin)
        self.prog_irin.refresh_from_db()
        dok = susun_dokumen(self.prog_irin)
        for nama, (bab, teks) in self.ISIAN.items():
            with self.subTest(nama=nama):
                self.assertIn(f'>{teks}</textarea>', html)
                bagian = next(b for b in dok.bagian if b.judul.startswith(bab))
                self.assertIn(Paragraf(teks), bagian.blok)

    def test_tahap_4_dan_tahap_7_tidak_saling_mengosongkan(self):
        self.client.force_login(self.kepala_irin)
        self.kirim(tahap='7', penutup='Penutup saya')
        self.kirim(tahap='4', pendahuluan='Pendahuluan saya', latar_belakang='', tujuan_umum='',
                   tujuan_khusus='')
        self.prog_irin.refresh_from_db()
        self.assertEqual(self.prog_irin.penutup, 'Penutup saya')
        self.kirim(tahap='7', penutup='Penutup baru')
        self.prog_irin.refresh_from_db()
        self.assertEqual(self.prog_irin.pendahuluan, 'Pendahuluan saya')

    def test_pembaca_dan_program_diajukan_hanya_membaca(self):
        ProgramKerja.objects.filter(pk=self.prog_irin.pk).update(penutup='Sudah ditulis')
        for user, status in ((make_user('t53_baca', 'STAF', unit=self.irin), 'DRAF'),
                             (self.kepala_irin, 'DIAJUKAN')):
            with self.subTest(status=status):
                ProgramKerja.objects.filter(pk=self.prog_irin.pk).update(status=status)
                self.client.force_login(user)
                html = self.html(self.prog_irin)
                self.assertIn(self.JUDUL, html)
                self.assertIn('Sudah ditulis', html)
                self.assertNotIn('name="penutup"', html)
                resp = self.kirim(tahap='7', penutup='Ubah')
                if status == 'DIAJUKAN':  # penyunting: pesan, bukan 403 (Task 9.F C1)
                    self.assertContains(resp, 'Tidak ada bab yang disimpan.')
                else:
                    self.assertEqual(resp.status_code, 403)
                self.prog_irin.refresh_from_db()
                self.assertEqual(self.prog_irin.penutup, 'Sudah ditulis')

    def test_rk_unit_tidak_menampilkan_blok_teks_dokumen(self):
        html = self.html()
        self.assertIn('data-tahap-kegiatan', html)
        self.assertNotIn(self.JUDUL, html)
        self.assertNotIn('name="penutup"', html)
