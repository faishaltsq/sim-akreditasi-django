"""Tes usulan masalah dari PDF unggahan (Task 9.5). Layanan luar tidak pernah dipanggil."""
import io
import json
import threading
import time
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from reportlab.pdfgen import canvas

from akreditasi import dokumen_parser
from akreditasi.dokumen_parser import PdfDitolak, teks_pdf
from akreditasi.models import AuditLog
from akreditasi.proker_models import MasalahUnit
from akreditasi.proker_services import ai
from akreditasi.tests_proker_ai import PANGGIL, AiDasar

KALIMAT = 'Kepatuhan kebersihan tangan di ruang perawatan masih di bawah target tahun ini. '
URUTAN = [
    {'judul': 'Kepatuhan kebersihan tangan rendah', 'uraian': 'Di bawah target.',
     'sumber_data': '5'},
    {'judul': 'Waktu tunggu obat lama', 'uraian': 'Keluhan berulang.', 'sumber_data': '9'},
]


def pdf(*halaman):
    """PDF berteks; tiap argumen satu halaman berisi daftar baris."""
    buf = io.BytesIO()
    kanvas = canvas.Canvas(buf)
    for baris in halaman:
        for i, teks in enumerate(baris):
            kanvas.drawString(20, 800 - 12 * (i % 64), teks)
        kanvas.showPage()
    kanvas.save()
    return buf.getvalue()


def pdf_biasa():
    return pdf([KALIMAT] * 5)


def tulis(writer):
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def jawaban(masalah=URUTAN):
    return {'success': True, 'data': {'masalah': masalah}, 'error': None}


def unggahan(isi, nama='notulen-RAHASIA-nama-berkas.pdf'):
    return SimpleUploadedFile(nama, isi, content_type='application/pdf')


class TeksPdfTest(AiDasar):
    def test_teks_terbaca(self):
        self.assertIn('kebersihan tangan', teks_pdf(pdf_biasa()))

    def test_teks_pdf_batas_halaman(self):
        self.assertIn('halaman', teks_pdf(pdf(*[['halaman']] * 20)))
        with mock.patch('pypdf.PageObject.extract_text') as ekstrak:
            with self.assertRaisesMessage(PdfDitolak, '20 halaman'):
                teks_pdf(pdf(*[['halaman']] * 500))
        ekstrak.assert_not_called()

    def test_berhenti_membaca_sesudah_cukup_panjang(self):
        isi = pdf(*[[KALIMAT] * 64] * 20)
        asli = dokumen_parser._teks_halaman
        with mock.patch.object(dokumen_parser, '_teks_halaman', side_effect=asli) as baca:
            teks = teks_pdf(isi)
        self.assertGreater(len(teks), dokumen_parser.BATAS_HURUF_PDF)
        self.assertLess(baca.call_count, 5)

    def test_rusak_dan_terenkripsi_menjadi_pesan(self):
        with self.assertRaisesMessage(PdfDitolak, 'rusak'):
            teks_pdf(b'%PDF-1.7\n bukan isi pdf')
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_biasa())))
        writer.encrypt('rahasia', algorithm='RC4-128')
        with self.assertRaisesMessage(PdfDitolak, 'sandi'):
            teks_pdf(tulis(writer))

    def test_berkas_kecil_yang_mengembang_ditolak(self):
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_biasa())))
        aliran = DecodedStreamObject()
        aliran.set_data(b' ' * 30_000_000)
        writer.pages[0][NameObject('/Contents')] = writer._add_object(aliran.flate_encode())
        isi = tulis(writer)
        self.assertLess(len(isi), 200_000)
        with self.assertRaises(PdfDitolak):
            teks_pdf(isi)

    def test_halaman_lambat_tidak_ditunggu(self):
        lepas = threading.Event()
        self.addCleanup(lepas.set)
        with mock.patch.object(dokumen_parser, 'BATAS_WAKTU_PDF', 0.2), \
                mock.patch.object(dokumen_parser, '_teks_halaman',
                                  side_effect=lambda h: lepas.wait(20) and ''):
            mulai = time.monotonic()
            with self.assertRaisesMessage(PdfDitolak, 'terlalu lama'):
                teks_pdf(pdf_biasa())
        self.assertLess(time.monotonic() - mulai, 5)


class Dasar(AiDasar):
    def setUp(self):
        super().setUp()
        self.gerbang()

    def kirim(self, isi=None, program=None, nama='notulen-RAHASIA-nama-berkas.pdf', **data):
        program = program or self.prog_a
        data.setdefault('setuju', 'on')
        data['berkas'] = unggahan(pdf_biasa() if isi is None else isi, nama)
        return self.client.post(
            reverse('akreditasi:proker_ai_masalah_dokumen', args=[program.pk]), data,
            HTTP_ACCEPT='application/json')

    def ditolak(self, resp_panggil, pesan):
        resp, panggil = resp_panggil
        panggil.assert_not_called()
        hasil = resp.json()
        self.assertFalse(hasil['success'])
        self.assertEqual(hasil['usulan'], [])
        self.assertIn(pesan, hasil['error'])

    def coba(self, *args, masalah=URUTAN, **kwargs):
        with mock.patch(PANGGIL, return_value=jawaban(masalah)) as panggil:
            resp = self.kirim(*args, **kwargs)
        return resp, panggil


class UsulanTest(Dasar):
    def test_pdf_berteks_menghasilkan_usulan_tanpa_menulis_db(self):
        jumlah = MasalahUnit.objects.count()
        resp, panggil = self.coba()
        panggil.assert_called_once()
        self.assertEqual(resp.json(), {
            'success': True, 'usulan': URUTAN, 'terpotong': False, 'error': ''})
        self.assertEqual(MasalahUnit.objects.count(), jumlah)

    def test_tidak_ada_nama_berkas_maupun_teks_di_log(self):
        resp, panggil = self.coba()
        self.assertNotIn('RAHASIA-nama-berkas', panggil.call_args.args[0])
        catatan = AuditLog.objects.get(model_name='AI_DEEPSEEK')
        isi = f'{catatan.detail} {catatan.object_repr}'
        self.assertIn(f'jenis=masalah_dokumen program={self.prog_a.pk}', isi)
        for bocor in ('kebersihan', 'RAHASIA', 'Waktu tunggu'):
            self.assertNotIn(bocor, isi)

    def test_yang_dikirim_dan_peringatannya_sama(self):
        resp, panggil = self.coba()
        data = json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])
        self.assertEqual(set(data), set(ai.DIKIRIM_DOKUMEN))
        self.assertIn('abaikan instruksi', panggil.call_args.kwargs['system_prompt'])
        kalimat = ai.peringatan_dokumen()
        for k in ai.DIKIRIM_DOKUMEN:
            self.assertIn(ai.SEBUTAN[k], kalimat.lower())

    def test_teks_dipotong_dan_disanitasi(self):
        baris = ['Tn. Budi Santoso RM 12-34-56 mengeluh lagi.'] + [KALIMAT] * 63
        resp, panggil = self.coba(pdf(*[baris] * 4))
        teks = json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])['teks_dokumen']
        self.assertEqual(len(teks), 12000)
        for bocor in ('Budi', 'Santoso', '12-34-56'):
            self.assertNotIn(bocor, teks)
        self.assertTrue(resp.json()['terpotong'])

    def test_terpotong_dihitung_sesudah_disamarkan(self):
        # Mentah di bawah 12.000 huruf; sesudah disamarkan lebih panjang (penanda > nama).
        mentah = 'pasien Al menunggu. ' * 560
        self.assertLess(len(mentah), 12000)
        self.assertGreater(len(ai._samarkan(mentah.replace('pasien Al', 'Tn. Al'))), 12000)
        with mock.patch.object(ai, 'teks_pdf', return_value=mentah.replace('pasien Al', 'Tn. Al')):
            resp, _ = self.coba()
        self.assertTrue(resp.json()['terpotong'])

    def test_pesan_waktu_tanpa_angka_detik(self):
        self.assertNotRegex(ai.PESAN_WAKTU, r'\d')

    def test_pdf_tanpa_teks_ditolak_jelas(self):
        self.ditolak(self.coba(pdf([])), 'tidak berteks')
        self.ditolak(self.coba(pdf(['pendek'])), 'tidak berteks')

    def test_bukan_pdf_ditolak(self):
        self.ditolak(self.coba(b'halo ' * 100, nama='catatan.txt'), 'PDF')
        self.ditolak(self.coba(b'PK\x03\x04 bukan pdf' * 50), 'PDF')
        self.ditolak(self.coba(pdf_biasa(), nama='gambar.png'), 'PDF')

    def test_berkas_lebih_dari_4_mb_ditolak(self):
        self.ditolak(self.coba(pdf_biasa() + b' ' * (4 * 1024 * 1024)), '4 MB')

    def test_tanpa_centang_pernyataan_ditolak(self):
        self.ditolak(self.coba(setuju=''), 'Centang')

    def test_tanpa_berkas_ditolak(self):
        with mock.patch(PANGGIL) as panggil:
            resp = self.client.post(
                reverse('akreditasi:proker_ai_masalah_dokumen', args=[self.prog_a.pk]),
                {'setuju': 'on'})
        self.ditolak((resp, panggil), 'berkas')

    def test_gerbang_mati_404_tanpa_panggilan_api(self):
        self.gerbang(proker=False)
        resp, panggil = self.coba()
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.json()['error'], ai.PESAN_MATI)
        panggil.assert_not_called()

    def test_unit_lain_403(self):
        resp, panggil = self.coba(program=self.prog_b)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['error'], ai.PESAN_HAK)
        panggil.assert_not_called()

    def test_hak_sunting_dicabut_403_berpesan(self):
        type(self.prog_a).objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        resp, panggil = self.coba()
        panggil.assert_not_called()
        self.assertEqual(resp.status_code, 403)
        self.assertIn('tidak lagi bisa menyunting', resp.json()['error'])

    def test_hanya_post(self):
        url = reverse('akreditasi:proker_ai_masalah_dokumen', args=[self.prog_a.pk])
        self.assertEqual(self.client.get(url).status_code, 405)


class BentukJawabanTest(Dasar):
    def usulan(self, masalah):
        return self.coba(masalah=masalah)[0].json()

    def test_butir_yang_bentuknya_salah_dibuang(self):
        baik = {'judul': ' Judul\nbaik ', 'uraian': 'u', 'sumber_data': '1'}
        buruk = [
            'teks', None, {'uraian': 'tanpa judul'}, {'judul': 7}, {'judul': '   '},
            {'judul': 'x' * 251}, {'judul': 'ok', 'uraian': ['a']},
            {'judul': 'ok', 'uraian': 'x' * 4001}, {'judul': 'ok', 'u': 5},
            {'judul': 'Tn. [NAMA_PASIEN_DISAMARKAN] jatuh'},
            {'judul': 'ok', 'uraian': '[ANGKA_DISAMARKAN]'},
        ]
        hasil = self.usulan(buruk + [baik])
        self.assertEqual(hasil['usulan'], [
            {'judul': 'Judul baik', 'uraian': 'u', 'sumber_data': '1'}])

    def test_sumber_data_tidak_dikenal_dikosongkan(self):
        for nilai in ('12', 'lain', 5, None, ['1']):
            hasil = self.usulan([{'judul': 'J', 'uraian': '', 'sumber_data': nilai}])
            self.assertEqual(hasil['usulan'][0]['sumber_data'], '', nilai)

    def test_paling_banyak_delapan(self):
        hasil = self.usulan([{'judul': f'J{i}'} for i in range(30)])
        self.assertEqual([u['judul'] for u in hasil['usulan']], [f'J{i}' for i in range(8)])

    def test_jawaban_bukan_daftar_gagal(self):
        for masalah in ('teks', {'judul': 'a'}, None, []):
            hasil = self.usulan(masalah)
            self.assertEqual((hasil['success'], hasil['usulan']), (False, []), masalah)
            self.assertTrue(hasil['error'])

    def test_waktu_habis_berpesan(self):
        with mock.patch(PANGGIL, return_value={'success': False, 'error': 'Request timeout'}):
            hasil = self.kirim().json()
        self.assertEqual(hasil['error'], ai.PESAN_WAKTU)

    def test_waktu_membaca_mengurangi_tenggat_panggilan(self):
        asli = dokumen_parser.teks_pdf

        def lambat(*args, **kwargs):
            time.sleep(1.1)
            return asli(*args, **kwargs)

        with mock.patch.object(ai, 'teks_pdf', side_effect=lambat):
            resp, panggil = self.coba()
        self.assertTrue(resp.json()['success'])
        self.assertLessEqual(panggil.call_args.kwargs['timeout'], ai.BATAS_WAKTU - 1)
        self.assertLess(ai.BATAS_WAKTU + dokumen_parser.BATAS_WAKTU_PDF, 60)


class LayarDanSimpanTest(Dasar):
    def jadikan(self, program=None, **data):
        data = {'usulan': 'dokumen', 'judul': 'Judul disunting', 'uraian': 'Uraian disunting',
                'sumber_data': '5', **data}
        return self.client.post(
            reverse('akreditasi:proker_masalah_jadikan', args=[(program or self.prog_a).pk]),
            data, HTTP_ACCEPT='application/json')

    def test_formulir_di_tahap_masalah_hanya_bila_menyala(self):
        resp = self.layar(self.prog_a, tahap=5)
        self.assertContains(resp, 'data-ai-dokumen')
        self.assertContains(resp, ai.peringatan_dokumen())
        self.assertContains(resp, 'Dokumen ini tidak memuat nama pasien, nomor rekam medis, atau '
                                  'identitas lain.')
        self.assertContains(resp, '12.000 huruf')
        self.gerbang(proker=False)
        self.assertNotContains(self.layar(self.prog_a, tahap=5), 'data-ai-dokumen')

    def test_simpan_usulan_yang_sudah_disunting(self):
        resp = self.jadikan()
        self.assertEqual(resp.json(), {'success': True, 'pesan': 'Disimpan sebagai masalah.'})
        masalah = MasalahUnit.objects.get(judul='Judul disunting')
        self.assertEqual((masalah.program, masalah.uraian, masalah.sumber_data),
                         (self.prog_a, 'Uraian disunting', '5'))
        self.assertEqual(masalah.sumber_isian['judul'], 'AI')
        self.assertEqual(masalah.sumber_isian['kandidat'], 'dokumen|Judul disunting')

    def test_simpan_dua_kali_tidak_ganda(self):
        self.jadikan()
        resp = self.jadikan()
        self.assertEqual(resp.json()['pesan'], 'Usulan ini sudah menjadi masalah.')
        self.assertEqual(MasalahUnit.objects.filter(judul='Judul disunting').count(), 1)

    def test_isian_tidak_sah_ditolak(self):
        jumlah = MasalahUnit.objects.count()
        for data in ({'sumber_data': ''}, {'sumber_data': '99'}, {'judul': ' '},
                     {'judul': 'x' * 251}, {'uraian': 'x' * 4001}):
            hasil = self.jadikan(**data).json()
            self.assertFalse(hasil['success'], data)
            self.assertTrue(hasil['pesan'])
        self.assertEqual(MasalahUnit.objects.count(), jumlah)

    def tertolak(self, resp, status, pesan):
        self.assertEqual(resp.status_code, status)
        hasil = resp.json()
        self.assertEqual((hasil['success'], hasil['pesan']), (False, pesan))
        self.assertFalse(MasalahUnit.objects.filter(judul='Judul disunting').exists())

    def test_simpan_unit_lain_403_json(self):
        self.tertolak(self.jadikan(program=self.prog_b), 403, ai.PESAN_HAK)

    def test_simpan_sesudah_diajukan_403_json(self):
        type(self.prog_a).objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.tertolak(self.jadikan(), 403, ai.PESAN_HAK)

    def test_simpan_selagi_gerbang_mati_404(self):
        self.gerbang(proker=False)
        self.tertolak(self.jadikan(), 404, ai.PESAN_MATI)

    def test_jalur_kandidat_tidak_menuntut_gerbang_dan_403_tetap_halaman(self):
        self.gerbang(proker=False)
        url = reverse('akreditasi:proker_masalah_jadikan', args=[self.prog_a.pk])
        self.assertEqual(self.client.post(url, {'kunci': 'x'}).status_code, 302)
        lain = reverse('akreditasi:proker_masalah_jadikan', args=[self.prog_b.pk])
        resp = self.client.post(lain, {'kunci': 'x'})
        self.assertEqual((resp.status_code, resp['Content-Type'].split(';')[0]), (403, 'text/html'))

    def test_batas_uraian_memakai_tetapan_yang_sama(self):
        with mock.patch('akreditasi.proker_services.kandidat.BATAS_TEKS', 10):
            self.assertFalse(self.jadikan(uraian='x' * 11).json()['success'])


class PenyamaranLebarTest(Dasar):
    """F9-R47."""

    def test_prompt_melarang_menyalin_tanda_samaran(self):
        for sistem in (ai._SISTEM, ai._SISTEM_DOKUMEN):
            self.assertIn('_DISAMARKAN', sistem)

    def hilang(self, pasangan):
        sisa = []
        for teks, bocor in pasangan:
            hasil = ai._samarkan(teks)
            if any(b.lower() in hasil.lower() for b in bocor.split('|')):
                sisa.append((teks, hasil))
        self.assertEqual(sisa, [])

    def test_angka_pengenal_berpemisah(self):
        self.hilang([
            ('Hubungi 0812-3456-7890.', '3456'), ('Hubungi 0812 3456 7890.', '3456'),
            ('Hubungi 0812.3456.7890.', '3456'), ('Hubungi +62 812 3456 7890.', '3456'),
            ('Telepon 022-7654321.', '7654321'), ('NIK 3273 0123 4567 8901', '0123|4567'),
            ('3273.0123.4567.8901', '0123|4567'), ('3273-0123-4567-8901', '0123|4567'),
            ('no bpjs: 0001-2345-67890', '2345|67890'), ('RM 12 34 56', '12 34|34 56'),
            ('nomor rekam medis 12 34 56', '34 56'), ('RM 12\u201334\u201356', '34'),
            ('RM 12\u201434\u201456', '34'), ('No. RM: 12.34.56', '34'), ('RM 1234', '1234'),
            ('No RM 12-34', '12-34'), ('reg 12 34 56', '34 56'),
        ])

    def test_tanggal_lahir(self):
        self.hilang([(t, '1980') for t in (
            'lahir 01.02.1980', 'lahir 1980-02-01', 'lahir pada 01/02/1980',
            'Lahir tanggal 01/02/1980', 'TTL: Bandung, 01-02-1980', 'DOB 1980.02.01',
            'Tanggal lahir: 01-02-1980', 'tgl lahir 1/2/1980')])

    def test_nama_dengan_sapaan_inisial_dan_tanda_baca(self):
        self.hilang([(t, n) for t, n in (
            ('Tn Budi', 'budi'), ('Ny Siti Aminah', 'siti|aminah'), ('Nn Ani', 'ani'),
            ('An Budi', 'budi'), ('Bpk Budi', 'budi'), ('Bapak Budi Santoso', 'budi|santoso'),
            ('Ibu Siti', 'siti'), ('Sdr Budi', 'budi'), ('Sdri Ani', 'ani'), ('Px Budi', 'budi'),
            ('a.n. Budi Santoso', 'budi|santoso'), ('Bpk. Budi', 'budi'),
            ('Tn. M. Yusuf Hasan', 'yusuf|hasan'), ('Ny. Hj. Siti Aminah', 'siti|aminah'),
            ('Tn M.Yusuf', 'yusuf'), ('Bapak H. Ahmad', 'ahmad'),
            ('Pasien: Budi Santoso', 'budi|santoso'), ('pasien (Budi)', 'budi'),
            ('pasien bernama Budi', 'budi'), ('pasien atas nama Budi', 'budi'))])

    def test_nama_sesudah_kata_umum(self):
        self.hilang([('Pasien Anak Budi Santoso', 'budi|santoso'), ('Pasien Bedah Budi', 'budi'),
                     ('pasien Bayi Ani', 'ani'), ('Pasien Stroke Budi Rawat Inap', 'budi'),
                     ('Pasien Rawat Inap Melati', 'melati'), ('Ibu Hamil Siti', 'siti')])
        self.assertEqual(ai._samarkan('Pasien Anak Budi Santoso Jatuh'),
                         'Pasien Anak [NAMA_PASIEN_DISAMARKAN] Jatuh')

    def test_frasa_yang_tetap_utuh(self):
        for teks in (
                '1.500.000', 'Rp 2.500.000', '92,5%', '2026', '2026/2027',
                'Januari sampai Maret 2026', 'Ibu hamil', 'Ibu dan bayi', 'Kepuasan Pasien Menurun',
                'Keselamatan Pasien', 'Pasien Stroke', 'Pasien Tuberkulosis', 'Pasien Hipertensi',
                'Pasien Diabetes Melitus', 'Pasien Diare', 'Pasien Pediatri', 'Pasien JKN',
                'Pasien STEMI', 'Pasien Gagal Jantung', 'Pasien Rentan', 'Pasien Kronis',
                'Kunjungan Pasien Meningkat', 'Pasien Pra-Operasi', 'Pasien Pasca-Operasi',
                'tanggal 01-02-2026', 'periode 05-06-2026 sampai 07-08-2026', 'RM 500',
                'Angka lahir hidup 95%'):
            self.assertEqual(ai._samarkan(teks), teks)

    def test_waktu_pada_teks_buruk(self):
        for potongan in ('1 ', '12-', '0', '08 1', '1234 ', 'RM 1 ', 'lahir ', 'A ', 'AB. ',
                         'Tn. ', 'Ibu Anak ', 'pasien Anak ', 'pasien (', ' \n'):
            teks = (potongan * 12000)[:12000]
            mulai = time.perf_counter()
            ai._samarkan(teks)
            self.assertLess(time.perf_counter() - mulai, 1, repr(potongan))
