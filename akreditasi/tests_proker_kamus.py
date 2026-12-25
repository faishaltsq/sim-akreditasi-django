"""Tes Kamus Indikator Mutu (Task 8.6): isi, rute unduh PDF dan Word, serta tombol Tahap 6."""
from decimal import Decimal
from io import BytesIO

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from docx import Document

from akreditasi.proker_models import ProgramIndikator, ProgramKerja, TargetIndikator
from akreditasi.proker_services.dokumen import Paragraf, Tabel
from akreditasi.proker_services.dokumen_kamus import susun_kamus_indikator
from akreditasi.proker_services.program import buat_program
from akreditasi.proker_services.render_docx import render_docx
from akreditasi.proker_services.render_pdf import render_pdf
from akreditasi.risiko_models import ELEMEN_PROFIL, IndikatorMutu
from akreditasi.system_models import SystemConfig
from akreditasi.tests_proker_render_pdf import program_besar
from akreditasi.tests_proker_views_unduh import DOCX, MB, TULIS, teks_pdf
from akreditasi.tests_utils import make_unit, make_user

KOSONG = 'Belum ada indikator yang disetujui'


class DasarKamus(TestCase):
    def setUp(self):
        SystemConfig._solo_cache = None  # salinan memori dari kelas lain: barisnya belum tentu ada
        SystemConfig.get_solo()
        self.l2 = make_unit('K86-BID', 'Bidang Yanmed', level=2, jenjang_proker=2)
        self.l3 = make_unit('K86-IRIN', 'Instalasi Rawat Inap', level=3, jenjang_proker=3,
                            induk_proker=self.l2)
        self.lain = make_unit('K86-LAIN', 'Instalasi Lain', level=3, jenjang_proker=3,
                              induk_proker=self.l2)
        self.k3 = make_user('k86_k3', 'KEPALA_UNIT', unit=self.l3)
        self.admin = make_user('k86_adm', 'ADMIN_RS')
        self.program = buat_program(self.l3, 2027, self.admin)
        self.client.force_login(self.k3)

    def indikator(self, kode, status='DISETUJUI', program=None, **isi):
        data = dict(nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=self.l3,
                    jenis='IMU', target_nilai=Decimal('90'), satuan='%')
        data.update(isi)
        ind = IndikatorMutu.objects.create(**data)
        ProgramIndikator.objects.create(
            program=program or self.program, indikator=ind, status_penetapan=status)
        return ind

    def target(self, indikator, triwulan, nilai, tahun=2027):
        TargetIndikator.objects.create(
            indikator=indikator, tahun=tahun, triwulan=triwulan, nilai=Decimal(nilai))

    def url(self, ekstensi, program=None):
        return reverse('akreditasi:proker_unduh_kamus',
                       args=[(program or self.program).pk, ekstensi])


def semua_teks(dok):
    hasil = [dok.judul]
    for bagian in dok.bagian:
        hasil.append(bagian.judul)
        for blok in bagian.blok:
            if isinstance(blok, Paragraf):
                hasil.append(blok.teks)
            else:
                hasil += blok.kepala + [sel for baris in blok.baris for sel in baris]
    return '\n'.join(hasil)


def tabel(bagian, *kepala):
    return next(b for b in bagian.blok
                if isinstance(b, Tabel) and set(kepala) <= set(b.kepala))


class IsiKamusTests(DasarKamus):
    def test_dua_puluh_elemen_berurutan(self):
        ind = self.indikator(
            'K86-A', numerator='Asesmen lengkap <= 24 jam & sah\nbaris kedua',
            dimensi_mutu='AMAN', kriteria_inklusi='Pasien >= 18 tahun',
            rujukan_regulasi='STARKES PAP 1')
        self.target(ind, 0, '95')
        dok = susun_kamus_indikator(self.program)
        elemen = tabel(dok.bagian[1], 'Elemen', 'Isi')
        layar = ind.profil_20_elemen(2027)
        self.assertEqual([b[0] for b in elemen.baris], [str(n) for n in range(1, 21)])
        self.assertEqual([b[1] for b in elemen.baris], ELEMEN_PROFIL)
        self.assertEqual(
            [b[2] for b in elemen.baris],
            [str(v) if str(v).strip() else 'Belum diisi' for _, v in layar])
        self.assertEqual(elemen.baris[1][2], 'Belum diisi')
        self.assertIn('\nbaris kedua', elemen.baris[7][2])
        self.assertTrue(elemen.baris[9][2].startswith('>= 95 % ('))
        teks = semua_teks(dok)
        self.assertIn('Kode Indikator: K86-A', teks)
        self.assertIn('Rujukan Regulasi: STARKES PAP 1', teks)

    def test_hanya_indikator_disetujui(self):
        self.indikator('K86-SAH')
        self.indikator('K86-USUL', status='USULAN')
        self.indikator('K86-TOLAK', status='DITOLAK')
        dok = susun_kamus_indikator(self.program)
        self.assertEqual(len(dok.bagian), 2)
        teks = semua_teks(dok)
        self.assertIn('K86-SAH', teks)
        self.assertNotIn('K86-USUL', teks)
        self.assertNotIn('K86-TOLAK', teks)

    def test_daftar_di_depan_dan_urut_kode(self):
        self.indikator('K86-B', jenis='NASIONAL')
        a = self.indikator('K86-A')
        self.target(a, 0, '99.5')
        dok = susun_kamus_indikator(self.program)
        self.assertEqual(dok.judul, 'Kamus Indikator Mutu Instalasi Rawat Inap Tahun 2027')
        daftar = tabel(dok.bagian[0], 'Kode', 'Jenis')
        self.assertEqual(daftar.baris, [
            ['1', 'K86-A', 'Indikator K86-A', 'IMP-Unit', '>= 99,5%'],
            ['2', 'K86-B', 'Indikator K86-B', 'INM', '>= 90% (target umum)']])
        self.assertEqual([b.judul for b in dok.bagian[1:]], [
            '1. Indikator K86-A (IMP-Unit)', '2. Indikator K86-B (INM)'])

    def test_target_tahunan_dan_triwulan_seperti_tahap_6(self):
        ind = self.indikator('K86-A')
        for triwulan, nilai in ((0, '99.5'), (1, '88'), (4, '100')):
            self.target(ind, triwulan, nilai)
        self.target(ind, 2, '11', tahun=2026)
        dok = susun_kamus_indikator(self.program)
        target = tabel(dok.bagian[1], 'Tahunan')
        self.assertEqual(target.kepala, ['Tahunan', 'TW I', 'TW II', 'TW III', 'TW IV'])
        self.assertEqual(target.baris, [[
            '>= 99,5%', '>= 88%', '>= 99,5% (tahunan)', '>= 99,5% (tahunan)', '>= 100%']])
        layar = self.client.get(
            reverse('akreditasi:proker_program_layar', args=[self.program.pk]), {'tahap': 6})
        self.assertIn('Tahunan: 99,5<br>', layar.content.decode())

    def test_indikator_nonaktif_tetap_dicetak_berketerangan(self):
        self.indikator('K86-A', aktif=False)
        self.indikator('K86-B')
        dok = susun_kamus_indikator(self.program)
        self.assertEqual([b[2] for b in tabel(dok.bagian[0], 'Kode').baris],
                         ['Indikator K86-A (Nonaktif)', 'Indikator K86-B'])
        self.assertIn('Keterangan: Nonaktif', dok.bagian[1].blok[0].teks)
        self.assertNotIn('Nonaktif', dok.bagian[2].blok[0].teks)

    def test_hanya_indikator_program_ini(self):
        bawah = make_unit('K86-BGS', 'Bangsal', level=4, jenjang_proker=4, induk_proker=self.l3)
        rk = buat_program(bawah, 2027, self.admin)
        self.indikator('K86-BAWAH', program=rk, unit=bawah)
        self.assertNotIn('K86-BAWAH', semua_teks(susun_kamus_indikator(self.program)))
        self.assertIn('K86-BAWAH', semua_teks(susun_kamus_indikator(rk)))

    def test_tanda_draf_mengikuti_status_program(self):
        self.assertEqual(susun_kamus_indikator(self.program).kop['tanda'],
                         'DRAF - belum ditetapkan')
        self.program.status = 'DITETAPKAN'
        self.assertEqual(susun_kamus_indikator(self.program).kop['tanda'], '')

    def test_program_tanpa_indikator_tetap_render(self):
        self.indikator('K86-USUL', status='USULAN')
        dok = susun_kamus_indikator(self.program)
        self.assertEqual([b.blok for b in dok.bagian], [[Paragraf(KOSONG)]])
        self.assertIn(KOSONG, teks_pdf(render_pdf(dok)))
        isi = Document(BytesIO(render_docx(dok)))
        self.assertIn(KOSONG, [p.text for p in isi.paragraphs])

    def test_jumlah_kueri_tetap(self):
        def ukur():
            program = ProgramKerja.objects.select_related('unit').get(pk=self.program.pk)
            with CaptureQueriesContext(connection) as tangkap:
                susun_kamus_indikator(program)
            return len(tangkap)

        self.target(self.indikator('K86-00'), 0, '90')
        satu = ukur()
        for i in range(1, 12):
            self.target(self.indikator(f'K86-{i:02}'), 1, '90')
        self.assertEqual(ukur(), satu)


class TargetSatuSumberTests(DasarKamus):
    def elemen_10(self, dok):
        return tabel(dok.bagian[1], 'Elemen', 'Isi').baris[9][2]

    def layar_profil(self, ind):
        """Layar profil baca-saja (20 elemen), seperti dilihat pembaca."""
        self.client.force_login(make_user('k86_baca', 'STAF', unit=self.l3))
        resp = self.client.get(reverse(
            'akreditasi:proker_indikator_profil', args=[self.program.pk, ind.pk]))
        return resp.content.decode()

    def test_elemen_10_memakai_target_tahun_bukan_nilai_induk(self):
        ind = self.indikator('K86-A')
        for triwulan, nilai in ((0, '99.5'), (1, '88'), (4, '100')):
            self.target(ind, triwulan, nilai)
        teks = '>= 99,5 % (TW I: 88; TW II: -; TW III: -; TW IV: 100)'
        self.assertEqual(self.elemen_10(susun_kamus_indikator(self.program)), teks)
        self.assertIn(teks.replace('>', '&gt;'), self.layar_profil(ind))

    def test_elemen_10_tanpa_target_tahun_itu(self):
        ind = self.indikator('K86-A')
        self.target(ind, 0, '77', tahun=2026)
        dok = susun_kamus_indikator(self.program)
        self.assertEqual(self.elemen_10(dok),
                         '>= 90 % (target umum, target tahun 2027 belum diisi)')
        umum = '>= 90% (target umum)'
        self.assertEqual(tabel(dok.bagian[0], 'Kode').baris[0][4], umum)
        self.assertEqual(tabel(dok.bagian[1], 'Tahunan').baris, [[umum] * 5])

    def test_elemen_10_hanya_target_triwulan(self):
        self.target(self.indikator('K86-A'), 2, '93')
        self.assertEqual(
            self.elemen_10(susun_kamus_indikator(self.program)),
            'Target tahunan 2027 belum diisi (TW I: -; TW II: >= 93 %; TW III: -; TW IV: -)')

    def test_arah_makin_rendah_makin_baik(self):
        ind = self.indikator(
            'K86-A', arah_target='MAX', satuan='menit', tipe_pengukuran='rate_absolut',
            faktor_pengali=1)
        self.target(ind, 0, '30')
        self.target(ind, 1, '45.5')
        dok = susun_kamus_indikator(self.program)
        self.assertEqual(
            self.elemen_10(dok),
            '<= 30 menit (TW I: 45,5; TW II: -; TW III: -; TW IV: -)')
        self.assertEqual(tabel(dok.bagian[0], 'Kode').baris[0][4], '<= 30 menit')
        self.assertEqual(tabel(dok.bagian[1], 'Tahunan').baris[0][:2],
                         ['<= 30 menit', '<= 45,5 menit'])

    def test_tanpa_tahun_tidak_berubah(self):
        ind = self.indikator('K86-A', target_nilai=Decimal('99.5'), arah_target='MAX')
        self.target(ind, 0, '80')
        self.assertEqual(ind.profil_20_elemen()[9][1], '99.5 %')

    def test_tiap_indikator_menyebut_unitnya(self):
        self.indikator('K86-A')
        self.indikator('K86-B', unit=self.lain)
        self.indikator('K86-C', unit=None)
        dok = susun_kamus_indikator(self.program)
        self.assertEqual([[p.teks for p in b.blok[:2]] for b in dok.bagian[1:]], [
            ['Kode Indikator: K86-A', 'Unit: Instalasi Rawat Inap'],
            ['Kode Indikator: K86-B', 'Unit: Instalasi Lain'],
            ['Kode Indikator: K86-C', 'Unit: Belum diisi']])

    def test_kriteria_kosong_disebut_pada_bagiannya(self):
        for kode, isi, teks in (
                ('A', {'kriteria_inklusi': 'Dewasa'}, 'Inklusi: Dewasa; Eksklusi: Belum diisi'),
                ('B', {'kriteria_eksklusi': 'Anak'}, 'Inklusi: Belum diisi; Eksklusi: Anak'),
                ('C', {}, '')):
            with self.subTest(kode=kode):
                ind = self.indikator(f'K86-{kode}', **isi)
                self.assertEqual(ind.profil_20_elemen(2027)[10][1], teks)


class RuteKamusTests(DasarKamus):
    def test_unduh_pdf_dan_word(self):
        self.indikator('K86-A', definisi_operasional='Kepatuhan <= 24 jam & >= 90')
        # Ditetapkan: tanpa cap air DRAF yang menyela teks hasil ekstraksi.
        ProgramKerja.objects.filter(pk=self.program.pk).update(
            nomor='PRG-INST-K86/2027-01', status='DITETAPKAN')
        for ekstensi, tipe in (('pdf', 'application/pdf'), ('docx', DOCX)):
            with self.subTest(ekstensi=ekstensi):
                with CaptureQueriesContext(connection) as tangkap:
                    resp = self.client.get(self.url(ekstensi))
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp['Content-Type'], tipe)
                self.assertEqual(
                    resp['Content-Disposition'],
                    f'attachment; filename="Kamus-PRG-INST-K86_2027-01.{ekstensi}"')
                self.assertIn('no-store', resp['Cache-Control'])
                self.assertEqual(
                    [q['sql'] for q in tangkap if q['sql'].lstrip().startswith(TULIS)], [])
        self.assertIn('Kepatuhan <= 24 jam & >= 90',
                      ' '.join(teks_pdf(self.client.get(self.url('pdf')).content).split()))

    def test_unit_lain_403(self):  # RF-1
        prog_lain = buat_program(self.lain, 2027, self.admin)
        for ekstensi in ('pdf', 'docx', 'xls'):
            with self.subTest(ekstensi=ekstensi):
                resp = self.client.get(self.url(ekstensi, prog_lain))
                self.assertEqual(resp.status_code, 403)

    def test_format_lain_404_dan_hanya_get(self):
        self.assertEqual(self.client.get(self.url('xls')).status_code, 404)
        self.assertEqual(self.client.post(self.url('pdf')).status_code, 405)

    def test_pembaca_boleh_mengunduh(self):
        self.client.force_login(make_user('k86_staf', 'STAF', unit=self.l3))
        self.assertEqual(self.client.get(self.url('pdf')).status_code, 200)

    def test_tombol_di_tahap_6(self):
        self.indikator('K86-A')
        html = self.client.get(
            reverse('akreditasi:proker_program_layar', args=[self.program.pk]),
            {'tahap': 6}).content.decode()
        for ekstensi in ('pdf', 'docx'):
            self.assertIn(f'href="{self.url(ekstensi)}"', html)


class UkuranKamusTests(TestCase):
    def test_tiga_puluh_indikator_berteks_panjang_di_bawah_4_mb(self):
        program = program_besar()
        panjang = '\n'.join(['Jumlah pasien <= 24 jam & >= 18 tahun yang dinilai lengkap.'] * 15)
        # numerator dan denominator varchar(300); teks lebih panjang hanya di kolom bebas.
        IndikatorMutu.objects.filter(kode_indikator__startswith='K82-').update(
            dasar_pemikiran=panjang, definisi_operasional=panjang, numerator=panjang[:300],
            denominator=panjang[:300])
        dok = susun_kamus_indikator(program)
        self.assertEqual(len(dok.bagian), 31)
        pdf = render_pdf(dok)
        self.assertLess(len(pdf), 4 * MB)
        self.assertIn('K82-29', teks_pdf(pdf))
        self.assertLess(len(render_docx(dok)), 4 * MB)
