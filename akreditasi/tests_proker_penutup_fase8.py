"""Task 8.F, gelombang penutup Fase 8: sel target, waktu cetak, keputusan indikator, RK-UNIT."""
import datetime as dt
import re
from io import BytesIO
from unittest import mock

import pdfplumber
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from docx import Document
from openpyxl import load_workbook

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import CapaianTahunanManual, ProgramIndikator, ProgramKerja, TargetIndikator
from akreditasi.proker_services.program import simpan_isian
from akreditasi.proker_services.perubahan import IsiDiubah
from akreditasi.proker_services.dokumen import Paragraf, Tabel, susun_dokumen, susun_tor
from akreditasi.proker_services.dokumen_kamus import susun_kamus_indikator
from akreditasi.proker_services.dokumen_unit import susun_laporan_triwulan, susun_lembar_rk_unit
from akreditasi.proker_services.ekspor_xlsx import rab_xlsx, renop_xlsx
from akreditasi.proker_services.indikator import putuskan_indikator
from akreditasi.proker_services.paket_bukti import susun_paket_bukti
from akreditasi.proker_services.render_docx import render_docx
from akreditasi.proker_services.render_pdf import render_pdf
from akreditasi.proker_services.struktur import unit_rawat_inap
from akreditasi.tests_proker_dokumen_wajib import tempat_tidur
from akreditasi.tests_proker_keluaran import BLOK_A, BLOK_B, DasarUnit, pada
from akreditasi.tests_utils import make_unit, make_user

SUDAH_DITETAPKAN = 'Program sudah ditetapkan. Buka revisi untuk mengubah indikator.'
DICETAK = 'Dicetak 25 Desember 2026 10.15 WIB. Data dibaca pada waktu itu.'
SAAT_CETAK = dt.datetime(2026, 12, 25, 3, 15, tzinfo=dt.timezone.utc)


def saat(waktu=SAAT_CETAK):
    return mock.patch('django.utils.timezone.now', return_value=waktu)


class SelTargetTests(DasarUnit):
    """R1 (F8-R43): satu fungsi menulis sel target di semua dokumen."""

    def pasang(self, kode, target, per_tahun=None, **isi):
        """Indikator yang sama pada program instalasi dan RK-UNIT."""
        pi = self.imut(kode, target=target, **isi)
        ProgramIndikator.objects.create(
            program=self.rk, indikator=pi.indikator, status_penetapan='DISETUJUI')
        for (tahun, tw), nilai in (per_tahun or {}).items():
            TargetIndikator.objects.create(
                indikator=pi.indikator, tahun=tahun, triwulan=tw, nilai=nilai)
        return pi.indikator

    def baris(self, bagian, indikator, *kepala):
        return next(b for b in self.tabel(bagian, *kepala).baris
                    if any(indikator.kode_indikator in sel for sel in b))

    def sel(self, indikator):
        """{tempat: sel target} indikator itu di keempat dokumen."""
        hasil = {}
        with pada(dt.date(2027, 6, 10)):
            dok = susun_dokumen(self.program)
            hasil['bab3'] = self.baris(self.bab('Bab III.', dok), indikator, 'Indikator Mutu')[1]
            vi = self.baris(self.bab('Bab VI.', dok), indikator, 'TW I')
            hasil['bab6'] = vi[2]
            hasil.update({f'bab6_tw{n}': vi[2 + n] for n in (1, 2, 3, 4)})
            lembar = susun_lembar_rk_unit(self.rk)
            a = self.baris(self.bagian(lembar, BLOK_A), indikator, 'Validasi Terakhir')
            hasil['blok_a_2026'] = a[2]
            b = self.baris(self.bagian(lembar, BLOK_B), indikator, 'Jenis IMUT')
            hasil['blok_b'] = b[2]
            hasil.update({f'blok_b_tw{n}': b[2 + n] for n in (1, 2, 3, 4)})
            tw = susun_laporan_triwulan(self.program, 1)
            hasil['triwulan'] = self.baris(
                self.bagian(tw, 'Capaian Indikator Mutu'), indikator, 'Target TW I')[1]
            kamus = susun_kamus_indikator(self.program)
        hasil['kamus_daftar'] = self.baris(kamus.bagian[0], indikator, 'Kode')[4]
        bagian = next(b for b in kamus.bagian if indikator.nama_indikator in b.judul)
        lima = self.tabel(bagian, 'Tahunan').baris[0]
        hasil['kamus'] = lima[0]
        hasil.update({f'kamus_tw{n}': lima[n] for n in (1, 2, 3, 4)})
        return hasil

    def periksa(self, hasil, harap):
        for tempat, teks in harap.items():
            with self.subTest(tempat=tempat):
                self.assertEqual(hasil[tempat], teks)

    def test_target_tersimpan_dan_triwulan_kosong(self):
        indikator = self.pasang('IMU-R1A', 80, {(2027, 0): '92.5', (2027, 2): '99.50'})
        tahunan = '>= 92,5%'
        warisan = '>= 92,5% (tahunan)'
        self.periksa(self.sel(indikator), {
            'bab3': tahunan, 'bab6': tahunan, 'blok_b': tahunan, 'kamus': tahunan,
            'kamus_daftar': tahunan,
            'bab6_tw1': warisan, 'blok_b_tw1': warisan, 'kamus_tw1': warisan, 'triwulan': warisan,
            'bab6_tw2': '>= 99,5%', 'blok_b_tw2': '>= 99,5%', 'kamus_tw2': '>= 99,5%',
            'blok_a_2026': '>= 80% (target umum)'})

    def test_tanpa_target_tahun_itu(self):
        indikator = self.pasang('IMU-R1B', 90, {(2025, 0): '70'})
        umum = '>= 90% (target umum)'
        hasil = self.sel(indikator)
        self.periksa(hasil, dict.fromkeys(hasil, umum))

    def test_arah_makin_rendah_makin_baik(self):
        indikator = self.pasang(
            'IMU-R1C', 10, {(2027, 0): '5.00'}, arah_target='MAX', satuan='menit',
            tipe_pengukuran='rate_absolut', faktor_pengali=1)
        self.periksa(self.sel(indikator), {
            'bab3': '<= 5 menit', 'bab6': '<= 5 menit', 'blok_b': '<= 5 menit',
            'kamus': '<= 5 menit', 'kamus_daftar': '<= 5 menit',
            'triwulan': '<= 5 menit (tahunan)', 'kamus_tw3': '<= 5 menit (tahunan)',
            'blok_a_2026': '<= 10 menit (target umum)'})

    def test_di_bawah_target_dan_elemen_10_tidak_berubah(self):
        indikator = self.pasang('IMU-R1D', 90, {(2027, 0): '92.5'})
        CapaianTahunanManual.objects.create(
            indikator=indikator, tahun=2026, nilai=50, sumber='Arsip')
        bab = self.bab('Bab II.')
        self.assertEqual(
            self.baris(bab, indikator, 'Pencapaian')[2], '>= 90% (target umum)')
        self.assertEqual(indikator.profil_20_elemen(2027)[9][1].split(' (')[0], '>= 92,5 %')


class WaktuCetakTests(DasarUnit):
    """R2 (F8-R44): waktu cetak di semua berkas, diambil penyusun."""

    def teks_pdf(self, isi):
        with pdfplumber.open(BytesIO(isi)) as pdf:
            return [h.extract_text() or '' for h in pdf.pages]

    def test_semua_dokumen_pdf_dan_word(self):
        keg = self.kegiatan(program=self.program)
        with saat():
            dokumen = {
                'program': susun_dokumen(self.program), 'tor': susun_tor(keg),
                'lembar': susun_lembar_rk_unit(self.rk),
                'triwulan': susun_laporan_triwulan(self.rk, 1),
                'kamus': susun_kamus_indikator(self.program),
                'paket': susun_paket_bukti(self.program, self.admin)}
        # Perender berjalan belakangan: waktunya tetap waktu susun.
        with saat(SAAT_CETAK + dt.timedelta(days=3)):
            for nama, dok in dokumen.items():
                with self.subTest(nama=nama):
                    for halaman in self.teks_pdf(render_pdf(dok)):
                        self.assertIn(DICETAK, halaman)
                    doc = Document(BytesIO(render_docx(dok)))
                    kaki = '\n'.join(p.text for p in doc.sections[0].footer.paragraphs)
                    self.assertIn(DICETAK, kaki)

    def test_semua_lembar_xlsx(self):
        self.item(self.kegiatan())
        with saat():
            berkas = {
                'rab': rab_xlsx(self.rk), 'renop': renop_xlsx(self.rk),
                'konsolidasi': rab_xlsx(self.program, konsolidasi=True, unit_terbaca=None)}
        for nama, isi in berkas.items():
            for ws in load_workbook(BytesIO(isi)).worksheets:
                with self.subTest(nama=nama, sheet=ws.title):
                    self.assertIn(DICETAK, [c.value for c in ws['A']])


class CetakXlsxTests(DasarUnit):
    """Catatan 8.4: judul tidak terlipat dan lembar siap cetak."""

    def test_judul_utuh_dan_pengaturan_cetak(self):
        self.item(self.kegiatan())
        berkas = {
            'rab': rab_xlsx(self.rk), 'renop': renop_xlsx(self.rk),
            'konsolidasi': rab_xlsx(self.program, konsolidasi=True, unit_terbaca=None)}
        for nama, isi in berkas.items():
            for ws in load_workbook(BytesIO(isi)).worksheets:
                with self.subTest(nama=nama, sheet=ws.title):
                    self.assertFalse(ws['A1'].alignment.wrap_text)
                    kepala = int(ws.freeze_panes[1:]) - 1
                    self.assertEqual(ws.print_title_rows, f'${kepala}:${kepala}')
                    self.assertEqual(ws.page_setup.orientation, 'landscape')
                    self.assertTrue(ws.sheet_properties.pageSetUpPr.fitToPage)
                    self.assertEqual((ws.page_setup.fitToWidth or 1, ws.page_setup.fitToHeight),
                                     (1, 0))


class KeputusanSesudahDitetapkanTests(DasarUnit):
    """R3 (F8-R45)."""

    def tetapkan(self, program):
        ProgramKerja.objects.filter(pk=program.pk).update(status='DITETAPKAN')

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]

    def test_layanan_dan_rute_menolak_dokumen_tidak_berubah(self):
        pi = self.imut('IMU-R3A', status='USULAN')
        self.tetapkan(self.program)
        self.program.refresh_from_db()
        sebelum = susun_dokumen(self.program).bagian
        with self.assertRaisesMessage(ValidationError, SUDAH_DITETAPKAN):
            putuskan_indikator(pi, 'SETUJUI', self.k2)
        self.client.force_login(self.k2)
        url = reverse('akreditasi:proker_indikator_putus', args=[self.program.pk, pi.pk])
        resp = self.client.post(url, {'keputusan': 'SETUJUI'})
        self.assertEqual(self.pesan(resp), [SUDAH_DITETAPKAN])
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertEqual(susun_dokumen(self.program).bagian, sebelum)

    def test_tombol_keputusan_hanya_sebelum_ditetapkan(self):
        self.imut('IMU-R3B', status='USULAN')
        self.client.force_login(self.k2)
        url = reverse('akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=6'
        self.assertContains(self.client.get(url), 'data-form-putus')
        self.tetapkan(self.program)
        self.assertNotContains(self.client.get(url), 'data-form-putus')

    def bersama(self, status_lain='DITETAPKAN'):
        indikator = self.imut('IMU-R3C').indikator
        ProgramIndikator.objects.create(
            program=self.rk, indikator=indikator, status_penetapan='DISETUJUI')
        ProgramKerja.objects.filter(pk=self.rk.pk).update(status=status_lain)
        return indikator

    def kirim_target(self, indikator):
        self.client.force_login(self.k3)
        url = reverse('akreditasi:proker_indikator_target', args=[self.program.pk, indikator.pk])
        return self.client.post(url, {'tahunan': '95'})

    def catatan_bersama(self):
        return AuditLog.objects.filter(detail__contains=self.rk.nomor)

    def test_target_indikator_bersama_tersimpan_dengan_peringatan(self):
        indikator = self.bersama()
        resp = self.kirim_target(indikator)
        self.assertEqual(TargetIndikator.objects.get(indikator=indikator, triwulan=0).nilai, 95)
        self.assertTrue(any(self.rk.nomor in p for p in self.pesan(resp)), self.pesan(resp))
        self.assertEqual(self.catatan_bersama().count(), 1)

    def test_profil_indikator_bersama_tersimpan_dengan_peringatan(self):
        indikator = self.bersama()
        self.client.force_login(self.k3)
        url = reverse('akreditasi:proker_indikator_profil', args=[self.program.pk, indikator.pk])
        form = self.client.get(url).context['form']
        data = {nama: ('' if form[nama].value() is None else form[nama].value())
                for nama in form.fields}
        data.update(dimensi_mutu='AMAN', numerator='Patuh', denominator='Semua',
                    tujuan='Tujuan baru')
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302, getattr(resp, 'context', None) and resp.context['form'].errors)
        indikator.refresh_from_db()
        self.assertEqual(indikator.tujuan, 'Tujuan baru')
        self.assertTrue(any(self.rk.nomor in p for p in self.pesan(resp)), self.pesan(resp))
        self.assertEqual(self.catatan_bersama().count(), 1)

    def test_profil_memperingatkan_program_ditetapkan_tahun_lain(self):  # N2
        indikator = self.bersama()
        ProgramKerja.objects.filter(pk=self.rk.pk).update(tahun=2028)
        self.client.force_login(self.k3)
        url = reverse('akreditasi:proker_indikator_profil', args=[self.program.pk, indikator.pk])
        form = self.client.get(url).context['form']
        data = {nama: ('' if form[nama].value() is None else form[nama].value())
                for nama in form.fields}
        data.update(dimensi_mutu='AMAN', numerator='Patuh', denominator='Semua',
                    tujuan='Tujuan lintas tahun')
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(any(self.rk.nomor in p for p in self.pesan(resp)), self.pesan(resp))
        self.assertEqual(self.catatan_bersama().count(), 1)

    def test_program_lain_belum_ditetapkan_atau_tahun_lain_tanpa_peringatan(self):
        indikator = self.bersama(status_lain='DIAJUKAN')
        resp = self.kirim_target(indikator)
        self.assertFalse(any(self.rk.nomor in p for p in self.pesan(resp)))
        ProgramKerja.objects.filter(pk=self.rk.pk).update(status='DITETAPKAN', tahun=2028)
        TargetIndikator.objects.all().delete()
        resp = self.kirim_target(indikator)
        self.assertFalse(any(self.rk.nomor in p for p in self.pesan(resp)))
        self.assertEqual(self.catatan_bersama().count(), 0)


class LayarTests(DasarUnit):
    def url(self, program, tahap):
        return reverse('akreditasi:proker_program_layar', args=[program.pk]) + f'?tahap={tahap}'

    def test_tahap_4_rk_unit_tidak_memakai_peringatan_cetak(self):  # R4
        self.client.force_login(self.k4)
        html = self.client.get(self.url(self.rk, 4)).content.decode()
        form = next(f for f in re.findall(r'<form\b.*?</form>', html, re.S) if '<textarea' in f)
        self.assertIn('Isian ini tidak dicetak di Lembar Rencana Kerja Unit.', form)
        self.assertNotIn('data-peringatan-cetak', form)
        self.client.force_login(self.k3)
        html = self.client.get(self.url(self.program, 4)).content.decode()
        form = next(f for f in re.findall(r'<form\b.*?</form>', html, re.S) if '<textarea' in f)
        self.assertIn('data-peringatan-cetak', form)
        self.assertNotIn('tidak dicetak di Lembar', html)

    def test_indikator_nonaktif_ditandai_di_dokumen(self):  # R5
        pi = self.imut('IMU-MATI', aktif=False)
        ProgramIndikator.objects.create(
            program=self.rk, indikator=pi.indikator, status_penetapan='DISETUJUI')
        sebutan = 'IMU-MATI - Indikator IMU-MATI (nonaktif)'
        dok = susun_dokumen(self.program)
        for awalan in ('Bab III.', 'Bab VI.'):
            self.assertIn(sebutan, self.teks(self.bab(awalan, dok)), awalan)
        self.assertIn(sebutan, self.teks(self.bagian(susun_lembar_rk_unit(self.rk), BLOK_B)))

    def test_tombol_kamus_hanya_bila_ada_indikator_disetujui(self):  # R7
        pi = self.imut('IMU-KMS', status='USULAN')
        self.client.force_login(self.k3)
        kamus = reverse('akreditasi:proker_unduh_kamus', args=[self.program.pk, 'pdf'])
        self.assertNotContains(self.client.get(self.url(self.program, 6)), kamus)
        ProgramIndikator.objects.filter(pk=pi.pk).update(status_penetapan='DISETUJUI')
        self.assertContains(self.client.get(self.url(self.program, 6)), kamus)

    def test_berkas_lebih_dari_4_mb_tidak_dikirim(self):  # R8
        self.client.force_login(self.k3)
        url = reverse('akreditasi:proker_unduh_pdf', args=[self.program.pk])
        with mock.patch('akreditasi.proker_views_unduh.render_pdf',
                        return_value=b'%PDF' + b'x' * (4 * 1024 * 1024)), \
                self.assertLogs('akreditasi.proker_views_unduh', 'ERROR') as log:
            resp = self.client.get(url, follow=True)
        self.assertNotIn('Content-Disposition', resp)
        self.assertContains(resp, 'Berkas belum dapat dibuat')
        self.assertIn(f'#{self.program.pk}', log.output[0])


class DokumenWajibTests(DasarUnit):
    """R6 dan catatan 8.7."""

    def setUp(self):
        super().setUp()
        tempat_tidur(self.l4)

    def test_ada_dokumen_wajib_paling_banyak_dua_kueri(self):
        from akreditasi.proker_services.dokumen_wajib import ada_dokumen_wajib
        poli = make_unit('K8F-POLI', 'Poli', level=4, jenjang_proker=4, induk_proker=self.l2)
        berbed = make_unit('K8F-ICU', 'ICU', level=4, jenjang_proker=4, induk_proker=self.l2)
        tempat_tidur(berbed, jenis='ICU')
        tanpa = make_unit('K8F-NOL', 'Tanpa jenjang')
        for unit, harap in ((self.l1, True), (self.l2, True), (self.l3, True), (self.l4, True),
                            (berbed, True), (poli, False), (tanpa, False)):
            with self.subTest(unit=unit.code):
                with CaptureQueriesContext(connection) as q:
                    self.assertIs(ada_dokumen_wajib(unit), harap)
                self.assertLessEqual(len(q), 0 if unit is tanpa else 2)

    def test_rantai_induk_memakai_satu_induk_seperti_cakupan(self):
        irin = UnitKerja.objects.get_or_create(code='IRIN', defaults={'name': 'IRIN'})[0]
        ruang = make_unit('K8F-PRT', 'Ruang lewat organisasi', level=4, jenjang_proker=4,
                          parent=irin)
        self.assertEqual(unit_rawat_inap([ruang.pk]), {ruang.pk})

    def test_unit_nonaktif_tidak_dimuat(self):
        from akreditasi.proker_services.dokumen_wajib import (
            ada_dokumen_wajib, ringkasan_dokumen_wajib,
        )
        self.assertTrue(ada_dokumen_wajib(self.l3))
        self.l4.is_active = False
        self.l4.save()
        self.assertEqual(ringkasan_dokumen_wajib([self.l4.pk]), {})
        self.assertFalse(ada_dokumen_wajib(self.l3))
        self.assertFalse(ada_dokumen_wajib(self.l4))

    def test_halaman_bukan_rawat_inap_tanpa_bilah_14_kategori(self):
        poli = make_unit('K8F-POLI', 'Poli', level=4, jenjang_proker=4, induk_proker=self.l2)
        self.client.force_login(self.admin)
        url = reverse('akreditasi:proker_dokumen_wajib', args=[poli.pk])
        resp = self.client.get(url)
        self.assertContains(resp, 'Daftar ini berlaku untuk unit rawat inap.')
        self.assertNotContains(resp, '14 kategori')
        self.assertContains(self.client.get(
            reverse('akreditasi:proker_dokumen_wajib', args=[self.l4.pk])), '14 kategori')


class LembarDanKamusTests(DasarUnit):
    def test_checklist_uang_memakai_program_unit_itu_sendiri(self):  # koreksi L6
        from akreditasi.proker_models import PelaksanaanKegiatan
        ProgramKerja.objects.filter(pk=self.rk.pk).update(induk=self.program)
        self.rk.refresh_from_db()
        for program, bulan in ((self.program, 1), (self.rk, 1), (self.rk, 2)):
            PelaksanaanKegiatan.objects.create(
                kegiatan=self.kegiatan(program=program, urutan=bulan), bulan=bulan,
                status='DILAKUKAN', tanggal=dt.date(2027, bulan, 5))
        bagian = self.bagian(susun_lembar_rk_unit(self.rk), 'Program Induk Diwarisi')
        self.assertIn(Paragraf('Checklist Bukti (UANG):'), bagian.blok)
        self.assertNotIn('UANG) program induk', self.teks(bagian))
        self.assertEqual(dict(self.tabel(bagian, 'Bukti').baris)['Undangan'], '0 dari 2')

    def test_validasi_terakhir_memakai_catatan_terbaru_per_bulan_dan_jenis(self):
        from akreditasi.proker_models import ValidasiDataIndikator
        from akreditasi.risiko_models import CatatanIndikator
        pi = self.imut('IMU-VT')
        pi.program = self.rk
        pi.save()
        CatatanIndikator.objects.create(
            indikator=pi.indikator, tahun=2026, bulan=3, nilai_numerator=79, nilai_denominator=100)
        for status in ('TERVALIDASI', 'MENUNGGU_PENGESAHAN'):
            ValidasiDataIndikator.objects.create(
                indikator=pi.indikator, tahun=2026, bulan=3, pemicu='RUTIN', metode='REABSTRAKSI',
                nilai_numerator=79, nilai_denominator=100, populasi=30, sampel=30, sesuai=29,
                status=status)
        with pada(dt.date(2027, 1, 10)):
            tabel = self.tabel(
                self.bagian(susun_lembar_rk_unit(self.rk), BLOK_A), 'Validasi Terakhir')
        self.assertIn('belum selesai divalidasi', tabel.baris[0][3])
        self.assertEqual(tabel.baris[0][4], 'Belum divalidasi')

    def test_kamus_memisahkan_unit_dan_tetap_menempel_pada_tabel(self):  # catatan 8.6
        from akreditasi.proker_services.dokumen import peran_paragraf
        self.l3.name = 'Instalasi Rawat Inap dengan Nama yang Sangat Panjang ' * 2
        self.l3.save()
        self.imut('IMU-KU', aktif=False)
        blok = susun_kamus_indikator(self.program).bagian[1].blok
        awal = blok[:next(i for i, b in enumerate(blok) if isinstance(b, Tabel))]
        self.assertEqual([p.teks for p in awal], [
            'Kode Indikator: IMU-KU | Keterangan: Nonaktif', f'Unit: {self.l3.name}'])
        for p in awal:
            self.assertEqual(peran_paragraf(p, blok[len(awal)]), 'lekat')


class IsianBabTests(DasarUnit):
    """Catatan 8.5: halaman lama tidak menimpa teks orang lain (Tahap 4 dan 7)."""

    def setUp(self):
        super().setUp()
        #: Orang kedua yang juga berhak menyunting program instalasi.
        self.kedua = make_user('k8f_kedua', 'KEPALA_UNIT', unit=self.l3)

    def url(self):
        return reverse('akreditasi:proker_program_isian', args=[self.program.pk])

    def buka(self, user, tahap):
        """Isi formulir seperti yang dimuat peramban."""
        self.client.force_login(user)
        layar = reverse('akreditasi:proker_program_layar', args=[self.program.pk])
        return self.form(self.client.get(f'{layar}?tahap={tahap}'))

    @staticmethod
    def form(resp):
        html = resp.content.decode()
        isi = next(f for f in re.findall(r'<form\b.*?</form>', html, re.S) if '/isian' in f)
        data = dict(re.findall(r'<input type="hidden" name="(tahap|sidik_\w+)" value="([^"]*)"', isi))
        data.update(re.findall(r'<textarea[^>]*name="(\w+)"[^>]*>(.*?)</textarea>', isi, re.S))
        return data

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]

    def test_penyimpanan_kedua_tidak_menghapus_teks_orang_lain(self):
        for tahap, a, b in ((4, 'pendahuluan', 'latar_belakang'), (7, 'penutup', 'evaluasi_pelaporan')):
            with self.subTest(tahap=tahap):
                satu = self.buka(self.k3, tahap)
                dua = self.buka(self.kedua, tahap)
                self.client.force_login(self.k3)
                self.client.post(self.url(), {**satu, a: 'Teks orang pertama'}, follow=True)
                self.client.force_login(self.kedua)
                # Bab yang tidak disentuh orang kedua tidak ikut disimpan.
                resp = self.client.post(self.url(), {**dua, b: 'Teks orang kedua'})
                self.assertEqual(resp.status_code, 302)
                self.program.refresh_from_db()
                self.assertEqual(getattr(self.program, a), 'Teks orang pertama')
                self.assertEqual(getattr(self.program, b), 'Teks orang kedua')

    def test_bab_yang_sama_ditolak_menyebut_nama_dan_teks_tetap(self):
        self.k3.profile.full_name = 'Siti Rahma'
        self.k3.profile.save()
        dua = self.buka(self.kedua, 4)
        satu = self.buka(self.k3, 4)
        self.client.post(self.url(), {**satu, 'pendahuluan': 'Teks Siti'}, follow=True)
        self.client.force_login(self.kedua)
        kirim = {**dua, 'pendahuluan': 'Teks admin', 'latar_belakang': 'Latar admin'}
        for _ in range(2):  # kirim ulang tetap ditolak: sidik lama dipertahankan
            resp = self.client.post(self.url(), kirim)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(self.pesan(resp), [
                'Pendahuluan baru saja diubah oleh Siti Rahma. Tidak ada bab yang disimpan. '
                'Salin isian Anda di bawah, lalu buka lagi tahap ini untuk melihat isi terbaru.'])
            kirim = self.form(resp)
            self.assertEqual(
                (kirim['pendahuluan'], kirim['latar_belakang']), ('Teks admin', 'Latar admin'))
        self.program.refresh_from_db()
        self.assertEqual((self.program.pendahuluan, self.program.latar_belakang), ('Teks Siti', ''))

    def test_klik_ganda_tidak_ditolak(self):
        data = {**self.buka(self.k3, 4), 'pendahuluan': 'Sekali\r\nsaja'}
        for _ in range(2):
            self.assertEqual(self.client.post(self.url(), data).status_code, 302)
        self.program.refresh_from_db()
        self.assertEqual(self.program.pendahuluan, 'Sekali\nsaja')

    def test_formulir_yang_ditolak_membawa_alamat_layar(self):  # N1
        for tahap, bab in ((4, 'pendahuluan'), (7, 'penutup')):
            with self.subTest(tahap=tahap):
                dua = self.buka(self.kedua, tahap)
                satu = self.buka(self.k3, tahap)
                self.client.post(self.url(), {**satu, bab: 'Teks pertama'}, follow=True)
                self.client.force_login(self.kedua)
                resp = self.client.post(self.url(), {**dua, bab: 'Teks kedua'})
                layar = reverse('akreditasi:proker_program_layar', args=[self.program.pk])
                self.assertContains(
                    resp, f'<div data-isian-bab data-url-layar="{layar}?tahap={tahap}">')
                self.assertNotContains(
                    self.client.get(f'{layar}?tahap={tahap}'), 'data-url-layar')

    def test_status_diperiksa_lagi_pada_baris_terkunci(self):  # N3
        basi = ProgramKerja.objects.get(pk=self.program.pk)
        ProgramKerja.objects.filter(pk=basi.pk).update(status='DIAJUKAN')
        with self.assertRaisesMessage(IsiDiubah, 'Tidak ada bab yang disimpan.'):
            simpan_isian(basi, {'pendahuluan': 'Terlambat'}, {}, self.k3)
        self.program.refresh_from_db()
        self.assertEqual(self.program.pendahuluan, '')
        self.assertFalse(AuditLog.objects.filter(detail__startswith='Isian ').exists())

    def test_status_berubah_sebelum_kunci_teks_tetap_tampil(self):  # N3
        data = {**self.buka(self.k3, 4), 'pendahuluan': 'Ketikan yang terlambat'}

        def berubah_dulu(program, *args):
            ProgramKerja.objects.filter(pk=program.pk).update(status='DIAJUKAN')
            return simpan_isian(program, *args)

        with mock.patch('akreditasi.proker_views.simpan_isian', berubah_dulu):
            resp = self.client.post(self.url(), data)
        self.assertContains(resp, 'Ketikan yang terlambat')
        self.assertIn('statusnya', ' '.join(self.pesan(resp)))
        self.program.refresh_from_db()
        self.assertEqual(self.program.pendahuluan, '')

