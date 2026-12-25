"""Tes rute unduh dokumen Program Kerja (PDF, Word, Excel) dan tombolnya di layar."""
from io import BytesIO
from unittest import mock

import pdfplumber
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from docx import Document
from openpyxl import load_workbook

from akreditasi.models import AuditLog
from akreditasi.proker_models import NomorDokumenProker, ProgramKerja
from akreditasi.proker_services.program import buat_program
from akreditasi.system_models import SystemConfig
from akreditasi.tests_proker_keluaran import DasarUnit
from akreditasi.tests_proker_render_pdf import program_besar
from akreditasi.tests_utils import make_unit, make_user

TULIS = ('INSERT', 'UPDATE', 'DELETE')
MB = 1024 * 1024
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
PEMBUAT = (
    'susun_dokumen', 'susun_lembar_rk_unit', 'susun_laporan_triwulan', 'render_pdf',
    'render_docx', 'render_tor_docx', 'rab_xlsx', 'renop_xlsx')


def rute(program, kegiatan):
    """{nama: (url, tipe isi)} keenam rute unduh satu program."""
    def url(nama, *args):
        return reverse(f'akreditasi:{nama}', args=list(args))

    return {
        'pdf': (url('proker_unduh_pdf', program.pk), 'application/pdf'),
        'docx': (url('proker_unduh_docx', program.pk), DOCX),
        'rab': (url('proker_unduh_rab', program.pk), XLSX),
        'konsolidasi': (url('proker_unduh_rab', program.pk) + '?konsolidasi=1', XLSX),
        'renop': (url('proker_unduh_renop', program.pk), XLSX),
        'triwulan': (url('proker_unduh_triwulan', program.pk, 1), 'application/pdf'),
        'tor': (url('proker_unduh_tor', kegiatan.pk), DOCX),
    }


def teks_pdf(isi):
    with pdfplumber.open(BytesIO(isi)) as pdf:
        return '\n'.join(h.extract_text() or '' for h in pdf.pages)


class DasarUnduh(DasarUnit):
    def setUp(self):
        super().setUp()
        SystemConfig._solo_cache = None  # salinan memori dari kelas lain: barisnya belum tentu ada
        SystemConfig.get_solo()  # baris tunggal yang dibuat malas oleh layar mana pun
        self.lain = make_unit('K85-LAIN', 'Instalasi Lain', level=3, jenjang_proker=3,
                              induk_proker=self.l2)
        self.prog_lain = buat_program(self.lain, 2027, self.admin)
        self.keg = self.kegiatan(self.program, rincian='Audit kepatuhan')
        self.item(self.keg)
        self.keg_rk = self.kegiatan(self.rk)
        self.keg_lain = self.kegiatan(self.prog_lain)
        self.client.force_login(self.k3)

    def unduh(self, nama, program=None, kegiatan=None):
        return self.client.get(rute(program or self.program, kegiatan or self.keg)[nama][0])

    def layar(self, tahap, program=None):
        resp = self.client.get(
            reverse('akreditasi:proker_program_layar', args=[(program or self.program).pk]),
            {'tahap': tahap})
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()


class RuteUnduhTests(DasarUnduh):
    def test_unduh_unit_lain_403(self):  # RF-1
        pembuat = {n: mock.patch(f'akreditasi.proker_views_unduh.{n}') for n in PEMBUAT}
        tiruan = [p.start() for p in pembuat.values()]
        self.addCleanup(mock.patch.stopall)
        for nama, (url, _) in rute(self.prog_lain, self.keg_lain).items():
            with self.subTest(nama=nama):
                self.assertEqual(self.client.get(url).status_code, 403)
        for t in tiruan:
            t.assert_not_called()

    def test_triwulan_di_luar_lingkup_403_sebelum_404(self):  # RF-1
        url = reverse('akreditasi:proker_unduh_triwulan', args=[self.prog_lain.pk, 9])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_belum_masuk_dialihkan_ke_login(self):
        self.client.logout()
        for nama, (url, _) in rute(self.program, self.keg).items():
            with self.subTest(nama=nama):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 302)
                self.assertIn('/login', resp['Location'])

    def test_hanya_get(self):
        for nama, (url, _) in rute(self.program, self.keg).items():
            with self.subTest(nama=nama):
                self.assertEqual(self.client.post(url).status_code, 405)

    def test_content_type_dan_nama_berkas_aman(self):
        ProgramKerja.objects.filter(pk=self.program.pk).update(
            nomor='PRG-INST-K81/2027-01/Rev.1')
        nomor = 'PRG-INST-K81_2027-01_Rev_1'
        nama_berkas = {
            'pdf': f'{nomor}.pdf', 'docx': f'{nomor}.docx', 'rab': f'RAB-{nomor}.xlsx',
            'konsolidasi': f'RAB-konsolidasi-{nomor}.xlsx', 'renop': f'Renop-{nomor}.xlsx',
            'triwulan': f'Laporan-TW1-{nomor}.pdf', 'tor': f'TOR-{nomor}-keg1.docx',
        }
        for nama, (url, tipe) in rute(self.program, self.keg).items():
            with self.subTest(nama=nama):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp['Content-Type'], tipe)
                self.assertEqual(resp['Content-Disposition'],
                                 f'attachment; filename="{nama_berkas[nama]}"')
                self.assertIn('no-store', resp['Cache-Control'])
                self.assertTrue(resp.content.startswith(
                    b'%PDF' if tipe == 'application/pdf' else b'PK'))

    def test_nama_berkas_non_ascii_memakai_filename_bintang(self):
        ProgramKerja.objects.filter(pk=self.program.pk).update(nomor='PRG-É"\r\n-01')
        nilai = self.unduh('pdf')['Content-Disposition']
        self.assertEqual(nilai, "attachment; filename*=utf-8''PRG-%C3%89_-01.pdf")

    def test_isi_berkas_sesuai_rutenya(self):
        self.assertIn('Bab XI. Penutup', teks_pdf(self.unduh('pdf').content))
        judul = [p.text for p in Document(BytesIO(self.unduh('docx').content)).paragraphs]
        self.assertIn('Bab I. Pendahuluan', judul)
        self.assertIn('Triwulan I', teks_pdf(self.unduh('triwulan').content))
        self.assertEqual(load_workbook(BytesIO(self.unduh('rab').content)).sheetnames, ['RAB'])
        self.assertEqual(load_workbook(BytesIO(self.unduh('renop').content)).sheetnames, ['Renop'])
        konsolidasi = load_workbook(BytesIO(self.unduh('konsolidasi').content)).sheetnames
        self.assertEqual(konsolidasi, ['Ringkasan', 'Instalasi Rawat Inap', 'Bangsal Melati'])
        tor = Document(BytesIO(self.unduh('tor').content))
        self.assertIn('Kerangka Acuan', '\n'.join(p.text for p in tor.paragraphs))

    def test_konsolidasi_tanpa_rincian_unit_di_luar_lingkup_baca(self):  # RF-1
        # Anak organisasi instalasi tanpa induk perencanaan: ikut dijumlah, tetapi tak terbaca.
        luar = make_unit('K85-LUAR', 'Bangsal Luar', level=4, parent=self.l3, jenjang_proker=4)
        self.item(self.kegiatan(buat_program(luar, 2027, self.admin)),
                  uraian='Barang rahasia', harga=7777)
        wb = load_workbook(BytesIO(self.unduh('konsolidasi').content))
        self.assertNotIn('Bangsal Luar', wb.sheetnames)
        self.assertIn('Bangsal Melati', wb.sheetnames)
        semua = [c.value for ws in wb.worksheets for r in ws.iter_rows() for c in r]
        self.assertIn('Bangsal Luar', semua)
        self.assertNotIn('Barang rahasia', semua)
        self.assertNotIn(7777, semua)

    def test_hierarki_bawahan_tidak_membaca_induk_tetapi_induk_membaca_bawahan(self):  # RF-1
        self.client.force_login(self.k4)
        for nama, (url, _) in rute(self.program, self.keg).items():
            with self.subTest(arah='bawahan ke induk', nama=nama):
                self.assertEqual(self.client.get(url).status_code, 403)
        for user in (self.k3, self.k2):
            self.client.force_login(user)
            for nama, (url, _) in rute(self.rk, self.keg_rk).items():
                with self.subTest(arah=user.username, nama=nama):
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_rk_unit_memakai_lembar(self):
        self.client.force_login(self.k4)
        pdf = teks_pdf(self.unduh('pdf', self.rk, self.keg_rk).content)
        self.assertIn('BLOK A', pdf)
        self.assertNotIn('Bab XI.', pdf)
        isi = Document(BytesIO(self.unduh('docx', self.rk, self.keg_rk).content))
        self.assertTrue(any(p.text.startswith('BLOK C') for p in isi.paragraphs))

    def test_tw_di_luar_1_4_404(self):
        for tw in (0, 5, 99):
            with self.subTest(tw=tw):
                url = reverse('akreditasi:proker_unduh_triwulan', args=[self.program.pk, tw])
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_program_atau_kegiatan_tidak_ada_404(self):
        for url in ('/proker/program/999999/dokumen.pdf', '/proker/kegiatan/999999/tor.docx'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_unduh_tidak_mengubah_data(self):  # RF-5
        sebelum = (AuditLog.objects.count(), list(
            NomorDokumenProker.objects.order_by('pk').values_list('terakhir', flat=True)))
        for program, kegiatan, user in (
                (self.program, self.keg, self.k3), (self.rk, self.keg_rk, self.k4)):
            self.client.force_login(user)
            for nama, (url, _) in rute(program, kegiatan).items():
                with self.subTest(jenis=program.jenis, nama=nama):
                    with CaptureQueriesContext(connection) as tangkap:
                        self.assertEqual(self.client.get(url).status_code, 200)
                    self.assertEqual(
                        [q['sql'] for q in tangkap if q['sql'].lstrip().startswith(TULIS)], [])
        self.assertEqual(sebelum, (AuditLog.objects.count(), list(
            NomorDokumenProker.objects.order_by('pk').values_list('terakhir', flat=True))))

    def test_asesor_boleh_unduh(self):
        self.client.force_login(make_user('k85_asesor', 'ASESOR'))
        for nama, (url, _) in rute(self.program, self.keg).items():
            with self.subTest(nama=nama):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_gagal_menyusun_dialihkan_dengan_pesan_dan_dicatat(self):
        tor = reverse('akreditasi:proker_tor', args=[self.program.pk, self.keg.pk])
        layar = reverse('akreditasi:proker_program_layar', args=[self.program.pk])
        tujuan = {
            'pdf': ('render_pdf', layar), 'docx': ('render_docx', layar),
            'rab': ('rab_xlsx', f'{layar}?tahap=7'),
            'renop': ('renop_xlsx', f'{layar}?tahap=7'),
            'triwulan': ('susun_laporan_triwulan', f'{layar}?tahap=9'),
            'tor': ('render_tor_docx', tor),
        }
        for nama, (pembuat, kembali) in tujuan.items():
            with self.subTest(nama=nama):
                with mock.patch(f'akreditasi.proker_views_unduh.{pembuat}',
                                side_effect=RuntimeError('rahasia-dalam')), \
                        self.assertLogs('akreditasi.proker_views_unduh', 'ERROR') as log:
                    resp = self.client.get(rute(self.program, self.keg)[nama][0], follow=True)
                self.assertEqual(resp.redirect_chain, [(kembali, 302)])
                self.assertNotIn('Content-Disposition', resp)
                html = resp.content.decode()
                self.assertIn('Berkas belum dapat dibuat', html)
                self.assertNotIn('rahasia-dalam', html)
                self.assertIn('rahasia-dalam', log.output[0])


class TombolUnduhTests(DasarUnduh):
    def tautan(self, html, nama, *args):
        url = reverse(f'akreditasi:{nama}', args=list(args))
        return f'href="{url}"' in html

    def test_bilah_aksi_program_11_bab(self):
        html = self.layar(1)
        self.assertTrue(self.tautan(html, 'proker_unduh_pdf', self.program.pk))
        self.assertTrue(self.tautan(html, 'proker_unduh_docx', self.program.pk))
        self.assertIn('Dokumen program (PDF)', html)
        self.assertNotIn('Lembar rencana kerja (PDF)', html)

    def test_bilah_aksi_rk_unit_memakai_nama_lembar(self):
        self.client.force_login(self.k4)
        html = self.layar(1, self.rk)
        self.assertIn('Lembar rencana kerja (PDF)', html)
        self.assertIn('Lembar rencana kerja (Word)', html)
        self.assertNotIn('Dokumen program (PDF)', html)

    def test_tahap_7_rab_renop_dan_konsolidasi_hanya_bila_ada_unit_di_bawah(self):
        html = self.layar(7)
        self.assertTrue(self.tautan(html, 'proker_unduh_rab', self.program.pk))
        self.assertTrue(self.tautan(html, 'proker_unduh_renop', self.program.pk))
        self.assertIn('?konsolidasi=1"', html)
        self.client.force_login(self.k4)
        html = self.layar(7, self.rk)
        self.assertTrue(self.tautan(html, 'proker_unduh_rab', self.rk.pk))
        self.assertNotIn('?konsolidasi=1', html)

    def test_tahap_9_empat_triwulan_dan_layar_tor(self):
        html = self.layar(9)
        for tw in (1, 2, 3, 4):
            self.assertTrue(self.tautan(html, 'proker_unduh_triwulan', self.program.pk, tw), tw)
        tor = self.client.get(
            reverse('akreditasi:proker_tor', args=[self.program.pk, self.keg.pk]))
        self.assertTrue(self.tautan(tor.content.decode(), 'proker_unduh_tor', self.keg.pk))


class UnduhProgramBesarTests(TestCase):
    def test_setiap_unduhan_di_bawah_4_mb(self):
        program = program_besar()
        self.client.force_login(make_user('k85_besar', 'ADMIN_RS'))
        for nama, (url, _) in rute(program, program.kegiatan.first()).items():
            with self.subTest(nama=nama):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertLess(len(resp.content), 4 * MB)
