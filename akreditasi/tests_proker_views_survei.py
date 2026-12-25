"""Tes tampilan survei kepuasan (Task 9.3): halaman publik, petugas, kelola, QR, rekap."""
import re
import uuid
from datetime import date, datetime, timedelta, timezone as tz
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    ButirSurvei, InstrumenSurvei, JawabanSurvei, ProgramIndikator, ResponSurvei, TautanSurvei,
)
from akreditasi.proker_services import survei
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import login, make_unit, make_user
from pasien.models import Bed, Ruangan

SKRIP = '<script>alert(1)</script>'


def u(nama, *args):
    return reverse(f'akreditasi:proker_survei_{nama}', args=list(args))


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_proker_master', stdout=StringIO())

    def setUp(self):
        self.instrumen = InstrumenSurvei.objects.get(kode='SURVEI-RANAP-1')
        self.unit = make_unit('SV-A', 'Bangsal Melati', level=4, jenjang_proker=4)
        self.lain = make_unit('SV-B', 'Bangsal Kenanga', level=4, jenjang_proker=4)
        self.kepala = make_user('kepala_sv', 'KEPALA_UNIT', unit=self.unit)
        self.kepala_lain = make_user('kepala_b', 'KEPALA_UNIT', unit=self.lain)
        self.tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        self.kode = list(self.instrumen.butir.order_by('urutan').values_list('kode', flat=True))
        self.url = u('publik', self.tautan.token)

    def data(self, nilai=4, tanpa=(), **lain):
        isi = {f'butir_{k}': str(nilai) for k in self.kode if k not in tanpa}
        isi['kunci_kirim'] = str(uuid.uuid4())
        isi.update(lain)
        return isi

    def kirim(self, client=None, url=None, **isi):
        return (client or self.client).post(url or self.url, self.data(**isi))

    def assertTercentang(self, resp, nama, nilai):
        self.assertRegex(
            resp.content.decode(), rf'name="{nama}" value="{nilai}"[^>]*\schecked')


class PublikTests(Dasar):
    def test_publik_tanpa_login_200(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        isi = resp.content.decode()
        self.assertContains(resp, 'Bangsal Melati')
        self.assertContains(resp, 'Kecepatan Dokter:')
        self.assertContains(resp, 'Sangat Puas')
        self.assertEqual(isi.count('<fieldset class="survei-butir'), 16)
        self.assertEqual(len(re.findall(r'type="radio" name="butir_', isi)), 80)
        self.assertNotIn('Bangsal Kenanga', isi)
        self.assertNotIn('sidebar', isi)
        self.assertNotIn(reverse('accounts:login'), isi)
        self.assertNotIn('<script>', isi)
        self.assertNotIn('name="tanggal_pengisian"', isi)
        self.assertNotIn('name="no_rm"', isi)

    def test_header_halaman_publik(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp['X-Robots-Tag'], 'noindex, nofollow')
        self.assertIn('no-store', resp['Cache-Control'])
        # strict-origin: token tidak ikut Referer, tetapi Origin POST tidak menjadi "null".
        self.assertEqual(resp['Referrer-Policy'], 'strict-origin')

    def test_get_publik_tidak_membuat_respons(self):
        self.client.get(self.url)
        self.client.head(self.url)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_metode_lain_405(self):
        self.assertEqual(self.client.put(self.url).status_code, 405)

    def test_kirim_menyimpan_lalu_terima_kasih(self):
        resp = self.kirim(
            hubungan='Keluarga', kelas='III', lama_dirawat_hari='4', pembiayaan='BPJS',
            saran_1='Perawat ramah', saran_2='Kipas rusak')
        self.assertRedirects(resp, u('terima_kasih'), fetch_redirect_response=False)
        r = ResponSurvei.objects.get()
        self.assertEqual((r.unit, r.mode, r.saran_1, r.saran_2),
                         (self.unit, 'PUBLIK', 'Perawat ramah', 'Kipas rusak'))
        self.assertEqual(r.identitas, {
            'hubungan': 'Keluarga', 'kelas': 'III', 'lama_dirawat_hari': 4, 'pembiayaan': 'BPJS',
            'tanggal_pengisian': timezone.localdate().isoformat()})
        self.assertEqual(JawabanSurvei.objects.filter(respons=r, nilai=4).count(), 16)
        self.assertEqual(len(r.ip_hash), 64)
        akhir = self.client.get(u('terima_kasih'))
        self.assertContains(akhir, 'Terima kasih atas waktu dan masukan Anda')
        self.assertEqual(akhir['Referrer-Policy'], 'no-referrer')

    def test_publik_tidak_menyimpan_no_rm_walau_dikirim(self):
        self.client.force_login(self.kepala)
        self.kirim(no_rm='00123456', tanggal_pengisian='2001-01-01')
        r = ResponSurvei.objects.get()
        self.assertEqual((r.no_rm, r.dibuat_oleh), ('', None))
        self.assertEqual(r.identitas['tanggal_pengisian'], timezone.localdate().isoformat())

    def test_butir_kosong_menyebut_nomor_dan_mempertahankan_jawaban(self):
        resp = self.kirim(
            tanpa=('D2', 'P1'), hubungan='Pasien', lama_dirawat_hari='3', saran_1='Bagus sekali')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(ResponSurvei.objects.exists())
        self.assertContains(resp, 'Pertanyaan 2 belum dijawab')
        self.assertContains(resp, 'Pertanyaan 4 belum dijawab')
        self.assertContains(resp, 'href="#tanya-D2"')
        self.assertTercentang(resp, 'butir_D1', 4)
        self.assertTercentang(resp, 'hubungan', 'Pasien')
        self.assertContains(resp, 'value="3"')
        self.assertContains(resp, 'Bagus sekali')

    def test_lama_dirawat_tidak_sah_jadi_pesan_bukan_dibuang(self):
        for nilai in ('tiga', '-1', '1000', '2.5'):
            with self.subTest(nilai=nilai):
                resp = self.kirim(lama_dirawat_hari=nilai, saran_2='Tetap ada')
                self.assertContains(resp, 'angka bulat 0 sampai 999')
                self.assertContains(resp, 'Tetap ada')
                self.assertContains(resp, f'value="{nilai}"')
        self.assertFalse(ResponSurvei.objects.exists())

    def test_nilai_di_luar_skala_ditolak(self):
        resp = self.kirim(butir_D1='9')
        self.assertContains(resp, 'Pertanyaan 1 belum dijawab')
        self.assertFalse(ResponSurvei.objects.exists())

    def test_kunci_rusak_atau_hilang_jadi_pesan_usang(self):
        for kunci in ('bukan-uuid', ''):
            with self.subTest(kunci=kunci):
                resp = self.kirim(kunci_kirim=kunci, saran_1='Jangan hilang')
                self.assertContains(resp, 'sudah usang', status_code=400)
                self.assertContains(resp, 'Jangan hilang', status_code=400)
                baru = re.search(r'name="kunci_kirim" value="([^"]*)"', resp.content.decode())[1]
                uuid.UUID(baru)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_kirim_ganda_satu_respons(self):
        data = self.data()
        self.client.post(self.url, data)
        resp = self.client.post(self.url, data)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_honeypot_terisi_tidak_menyimpan(self):
        resp = self.kirim(website='http://spam.example')
        self.assertRedirects(resp, u('terima_kasih'), fetch_redirect_response=False)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_batas_ke_6_dalam_satu_jam_429(self):
        for _ in range(5):
            self.assertEqual(self.kirim().status_code, 302)
        resp = self.kirim(saran_1='Keenam')
        self.assertContains(resp, 'Coba lagi nanti', status_code=429)
        self.assertContains(resp, 'Keenam', status_code=429)
        self.assertEqual(ResponSurvei.objects.count(), 5)
        self.assertTrue(resp._has_been_logged)

    def test_post_tanpa_csrf_403(self):
        ketat = Client(enforce_csrf_checks=True)
        resp = ketat.post(self.url, self.data(saran_1='Masih ada'))
        self.assertContains(resp, 'Masih ada', status_code=403)
        self.assertContains(resp, 'tekan Kirim sekali lagi', status_code=403)
        self.assertTrue(resp._has_been_logged)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_post_dengan_csrf_dan_origin_sama_diterima(self):
        ketat = Client(enforce_csrf_checks=True)
        token = ketat.get(self.url).context['csrf_token']
        resp = ketat.post(self.url, {**self.data(), 'csrfmiddlewaretoken': str(token)},
                          HTTP_ORIGIN='http://testserver')
        self.assertEqual(resp.status_code, 302)

    def test_token_salah_dan_nonaktif_404_tanpa_nama_unit(self):
        def periksa(url):
            for resp in (self.client.get(url), self.client.post(url, self.data())):
                self.assertEqual(resp.status_code, 404)
                self.assertNotIn('Melati', resp.content.decode())
                self.assertNotIn('<form', resp.content.decode())
                self.assertEqual(resp['Referrer-Policy'], 'no-referrer')
                self.assertEqual(resp['X-Robots-Tag'], 'noindex, nofollow')
                self.assertTrue(resp._has_been_logged)

        periksa(u('publik', 'token-ngawur'))
        with mock.patch.object(TautanSurvei.objects, 'select_related') as kueri:
            self.assertEqual(self.client.get(u('publik', 'a\x00b')).status_code, 404)
        kueri.assert_not_called()
        for ubah, balik in (
                (lambda: TautanSurvei.objects.update(aktif=False),
                 lambda: TautanSurvei.objects.update(aktif=True)),
                (lambda: InstrumenSurvei.objects.update(aktif=False),
                 lambda: InstrumenSurvei.objects.update(aktif=True)),
                (lambda: type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False),
                 lambda: type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=True))):
            ubah()
            periksa(self.url)
            balik()
        self.assertFalse(ResponSurvei.objects.exists())

    def test_isian_terlalu_besar_413(self):
        resp = self.kirim(saran_1='a' * 70_000)
        self.assertEqual(resp.status_code, 413)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_saran_dipotong_dan_nul_dibuang(self):
        self.kirim(saran_1='a\x00b\r\n' + 'c' * 1200)
        self.assertEqual(ResponSurvei.objects.get().saran_1, 'ab\n' + 'c' * 997)

    def test_saran_berisi_script_tersimpan_teks_dan_tampil_terescape(self):
        self.kirim(saran_1=SKRIP, saran_2=SKRIP)
        self.assertEqual(ResponSurvei.objects.get().saran_1, SKRIP)
        for n in range(4):  # rekap tampil setelah sedikitnya 5 respons
            survei.simpan_respons(
                self.unit, {k: 4 for k in self.kode}, mode='PETUGAS', instrumen=self.instrumen,
                user=self.kepala)
        login(self.client, self.kepala)
        resp = self.client.get(u('rekap', self.unit.pk))
        self.assertContains(resp, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(resp, '<script>alert')

    def test_galat_database_500_tanpa_isi_di_log(self):
        rusak = IntegrityError('Failing row contains (Suster Ani)')
        with mock.patch.object(JawabanSurvei.objects, 'bulk_create', side_effect=rusak), \
                self.assertLogs('akreditasi.proker_services.survei', 'ERROR') as log, \
                self.assertNoLogs('django.request', 'ERROR'):
            resp = self.kirim(saran_1='Suster Ani')
        self.assertContains(resp, 'belum dapat disimpan', status_code=500)
        self.assertContains(resp, 'Suster Ani', status_code=500)
        self.assertNotIn('Ani', ''.join(log.output))


class PublikUlangTests(Dasar):
    def test_kunci_terpakai_isi_berbeda_409_lalu_kunci_baru_tersimpan(self):
        data = self.data(saran_1='Rahasia pertama')
        self.client.post(self.url, data)
        ubah = {**data, 'butir_D1': '1', 'saran_1': 'Orang kedua'}
        resp = self.client.post(self.url, ubah)
        self.assertContains(resp, 'sudah terkirim', status_code=409)
        self.assertContains(resp, 'tekan Kirim sekali lagi', status_code=409)
        self.assertContains(resp, 'Orang kedua', status_code=409)
        self.assertNotContains(resp, 'Rahasia pertama', status_code=409)
        self.assertRegex(resp.content.decode(), r'name="butir_D1" value="1"[^>]*\schecked')
        baru = re.search(r'name="kunci_kirim" value="([^"]*)"', resp.content.decode())[1]
        self.assertNotEqual(baru, data['kunci_kirim'])
        self.assertEqual(ResponSurvei.objects.count(), 1)
        self.assertEqual(self.client.post(self.url, {**ubah, 'kunci_kirim': baru}).status_code, 302)
        self.assertEqual(ResponSurvei.objects.count(), 2)

    def test_csrf_dari_situs_lain_menampilkan_formulir_kosong(self):
        ketat = Client(enforce_csrf_checks=True)
        for kepala, terisi in (
                ({}, True),
                ({'HTTP_ORIGIN': 'http://testserver', 'HTTP_SEC_FETCH_SITE': 'same-origin'}, True),
                ({'HTTP_ORIGIN': 'http://jahat.example'}, False),
                ({'HTTP_ORIGIN': 'null'}, False),
                ({'HTTP_SEC_FETCH_SITE': 'cross-site'}, False)):
            with self.subTest(kepala=kepala):
                resp = ketat.post(self.url, self.data(saran_1='Titipan'), **kepala)
                self.assertContains(
                    resp, 'tekan Kirim sekali lagi' if terisi else 'Isi lagi, lalu tekan Kirim',
                    status_code=403)
                isi = resp.content.decode()
                self.assertEqual('Titipan' in isi, terisi)
                self.assertEqual(
                    bool(re.search(r'name="butir_D1" value="4"[^>]*\schecked', isi)), terisi)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_identitas_opsional_punya_pilihan_tidak_diisi(self):
        isi = self.client.get(self.url).content.decode()
        for nama in ('hubungan', 'kelas', 'pembiayaan'):
            self.assertRegex(isi, rf'name="{nama}" value=""[^>]*\schecked')
        self.assertEqual(isi.count('Tidak diisi'), 3)
        resp = self.kirim(hubungan='', kelas='', pembiayaan='')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(list(ResponSurvei.objects.get().identitas), ['tanggal_pengisian'])

    def test_galat_pertanyaan_terhubung_ke_fieldset(self):
        isi = self.kirim(tanpa=('D2',)).content.decode()
        self.assertRegex(isi, r'<fieldset[^>]*id="tanya-D2"[^>]*aria-describedby="galat-D2"')
        self.assertIn('id="galat-D2"', isi)
        self.assertNotIn('galat-D1', isi)


class PetugasTests(Dasar):
    def setUp(self):
        super().setUp()
        self.url_petugas = u('petugas', self.unit.pk)

    def test_petugas_butuh_login(self):
        resp = self.client.get(self.url_petugas)
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('accounts:login'), resp['Location'])
        self.assertEqual(self.kirim(url=self.url_petugas).status_code, 302)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_petugas_menyimpan_dengan_no_rm_tanpa_batas(self):
        login(self.client, self.kepala)
        kemarin = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertContains(self.client.get(self.url_petugas), 'name="no_rm"')
        for _ in range(6):
            resp = self.kirim(url=self.url_petugas, no_rm='00123456', tanggal_pengisian=kemarin)
            self.assertRedirects(resp, self.url_petugas, fetch_redirect_response=False)
        r = ResponSurvei.objects.first()
        self.assertEqual((r.mode, r.no_rm, r.dibuat_oleh), ('PETUGAS', '00123456', self.kepala))
        self.assertEqual(r.identitas['tanggal_pengisian'], kemarin)

    def test_petugas_tanggal_di_luar_60_hari_ditolak(self):
        login(self.client, self.kepala)
        hari_ini = timezone.localdate()
        for selisih in (-61, 1):
            with self.subTest(selisih=selisih):
                resp = self.kirim(
                    url=self.url_petugas, no_rm='77',
                    tanggal_pengisian=(hari_ini + timedelta(days=selisih)).isoformat())
                self.assertContains(resp, '60 hari ke belakang')
                self.assertContains(resp, 'value="77"')
        self.assertFalse(ResponSurvei.objects.exists())
        self.kirim(url=self.url_petugas,
                   tanggal_pengisian=(hari_ini - timedelta(days=60)).isoformat())
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_petugas_unit_lain_403(self):
        login(self.client, self.kepala_lain)
        self.assertEqual(self.client.get(self.url_petugas).status_code, 403)
        self.assertEqual(self.kirim(url=self.url_petugas).status_code, 403)
        self.assertFalse(ResponSurvei.objects.exists())


class PetugasUlangTests(Dasar):
    def setUp(self):
        super().setUp()
        login(self.client, self.kepala)
        self.url_petugas = u('petugas', self.unit.pk)

    def test_unit_nonaktif_ditolak_dengan_pesan(self):
        type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False)
        resp = self.kirim(url=self.url_petugas, no_rm='77')
        self.assertContains(resp, 'Unit ini tidak aktif', status_code=400)
        self.assertContains(resp, 'value="77"', status_code=400)
        self.assertFalse(ResponSurvei.objects.exists())

    def test_instrumen_dinonaktifkan_antara_get_dan_post(self):
        halaman = self.client.get(self.url_petugas)
        self.assertContains(
            halaman, f'name="instrumen" value="{self.instrumen.pk}"')
        InstrumenSurvei.objects.update(aktif=False)
        resp = self.kirim(
            url=self.url_petugas, instrumen=self.instrumen.pk, no_rm='77', saran_1='Sudah diketik')
        self.assertContains(resp, 'Instrumen survei ini tidak aktif', status_code=400)
        self.assertContains(resp, 'Sudah diketik', status_code=400)
        self.assertRegex(resp.content.decode(), r'name="butir_D1" value="4"[^>]*\schecked')
        self.assertFalse(ResponSurvei.objects.exists())

    def test_galat_tanggal_dan_no_rm_di_tempat(self):
        besok = (timezone.localdate() + timedelta(days=1)).isoformat()
        isi = self.kirim(
            url=self.url_petugas, no_rm='9' * 31, tanggal_pengisian=besok).content.decode()
        for nama in ('no_rm', 'tanggal_pengisian'):
            self.assertRegex(
                isi, rf'<input[^>]*name="{nama}"[^>]*aria-invalid="true"[^>]*'
                     rf'aria-describedby="galat-{nama}"')
            self.assertIn(f'id="galat-{nama}"', isi)
        self.assertFalse(ResponSurvei.objects.exists())


@override_settings(PUBLIC_BASE_URL='')  # CI mengisinya
class KelolaTests(Dasar):
    def setUp(self):
        super().setUp()
        login(self.client, self.kepala)

    def test_kelola_menampilkan_alamat_dan_qr(self):
        resp = self.client.get(u('kelola', self.unit.pk))
        self.assertContains(resp, f'http://testserver{self.url}')
        self.assertContains(resp, u('qr', self.tautan.pk))
        self.assertContains(resp, u('petugas', self.unit.pk))
        self.assertContains(resp, u('rekap', self.unit.pk))

    @override_settings(PUBLIC_BASE_URL='https://arima.example.org/')
    def test_alamat_memakai_public_base_url_dan_memperingatkan_host_beda(self):
        resp = self.client.get(u('kelola', self.unit.pk))
        self.assertContains(resp, f'https://arima.example.org{self.url}')
        self.assertContains(resp, 'bukan ke situs yang sedang Anda buka')
        with mock.patch('qrcode.make') as buat:
            buat.return_value.save = lambda f, **kw: f.write(b'\x89PNG')
            self.client.get(u('qr', self.tautan.pk))
        buat.assert_called_once_with(f'https://arima.example.org{self.url}')

    def test_qr_png_header(self):
        resp = self.client.get(u('qr', self.tautan.pk))
        self.assertEqual(resp['Content-Type'], 'image/png')
        self.assertTrue(resp.content.startswith(b'\x89PNG'))
        self.assertIn('no-store', resp['Cache-Control'])

    def test_cetak_qr_menyebut_ruang(self):
        resp = self.client.get(u('qr_cetak', self.tautan.pk))
        self.assertContains(resp, 'Bangsal Melati')
        self.assertContains(resp, 'Pindai')
        self.assertContains(resp, 'jawab 16 pertanyaan')
        ButirSurvei.objects.create(
            instrumen=self.instrumen, kode='T9', variabel='T', teks='Tambahan', urutan=99)
        self.assertContains(
            self.client.get(u('qr_cetak', self.tautan.pk)), 'jawab 17 pertanyaan')
        self.assertContains(resp, u('qr', self.tautan.pk))

    def test_buat_dan_toggle(self):
        resp = self.client.post(u('tautan_buat', self.unit.pk))
        self.assertRedirects(resp, u('kelola', self.unit.pk), fetch_redirect_response=False)
        self.assertEqual(TautanSurvei.objects.filter(unit=self.unit, aktif=True).count(), 2)
        toggle = u('tautan_toggle', self.tautan.pk)
        for _ in range(2):  # klik ganda tidak membalik lagi
            self.client.post(toggle, {'aktif': '0'})
        self.tautan.refresh_from_db()
        self.assertFalse(self.tautan.aktif)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(u('qr', self.tautan.pk)).status_code, 404)
        self.assertEqual(self.client.get(u('qr_cetak', self.tautan.pk)).status_code, 404)
        self.client.post(toggle, {'aktif': '1'})
        self.assertEqual(self.client.get(self.url).status_code, 200)
        for log in AuditLog.objects.filter(model_name='TautanSurvei'):
            self.assertNotIn(self.tautan.token, log.object_repr + log.detail)

    def test_get_pada_aksi_405(self):
        for url in (u('tautan_buat', self.unit.pk), u('tautan_toggle', self.tautan.pk),
                    u('catat_indikator', self.unit.pk)):
            self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(TautanSurvei.objects.count(), 1)

    def test_unit_nonaktif_tidak_bisa_buat_atau_aktifkan(self):
        TautanSurvei.objects.update(aktif=False)
        type(self.unit).objects.filter(pk=self.unit.pk).update(is_active=False)
        self.client.post(u('tautan_buat', self.unit.pk))
        self.client.post(u('tautan_toggle', self.tautan.pk), {'aktif': '1'})
        self.assertEqual(TautanSurvei.objects.count(), 1)
        self.assertFalse(TautanSurvei.objects.get().aktif)
        resp = self.client.get(u('kelola', self.unit.pk))
        self.assertNotContains(resp, u('tautan_buat', self.unit.pk))

    def test_kelola_rekap_qr_catat_indikator_unit_lain_403(self):
        client = Client()
        login(client, self.kepala_lain)
        for nama, pk in (('kelola', self.unit.pk), ('rekap', self.unit.pk),
                         ('qr', self.tautan.pk), ('qr_cetak', self.tautan.pk)):
            with self.subTest(nama=nama):
                self.assertEqual(client.get(u(nama, pk)).status_code, 403)
        for nama, pk in (('tautan_buat', self.unit.pk), ('tautan_toggle', self.tautan.pk),
                         ('catat_indikator', self.unit.pk)):
            with self.subTest(nama=nama):
                self.assertEqual(client.post(u(nama, pk), {'aktif': '0'}).status_code, 403)
        self.tautan.refresh_from_db()
        self.assertTrue(self.tautan.aktif)
        self.assertEqual(TautanSurvei.objects.count(), 1)
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_tautan_di_layar_indikator_hanya_bagi_yang_berhak(self):
        ruangan = Ruangan.objects.create(
            kode='SVR', nama='Ruang SV', kelas='1', jenis='RANAP', unit_kerja=self.unit)
        Bed.objects.create(ruangan=ruangan, kode_bed='1')
        program = buat_program(self.unit, timezone.localdate().year, self.kepala)
        url = reverse('akreditasi:proker_program_layar', args=[program.pk]) + '?tahap=6'
        self.assertContains(self.client.get(url), u('kelola', self.unit.pk))
        pembaca = make_user('baca_sv', 'STAF', unit=self.unit)
        client = Client()
        login(client, pembaca)
        resp = client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, u('kelola', self.unit.pk))


class RekapTampilanTests(Dasar):
    def setUp(self):
        super().setUp()
        login(self.client, self.kepala)

    def respons(self, nilai=4, **isi):
        r = survei.simpan_respons(
            self.unit, {k: nilai for k in self.kode}, mode='PETUGAS', instrumen=self.instrumen,
            user=self.kepala, **isi)
        ResponSurvei.objects.filter(pk=r.pk).update(
            dibuat_at=datetime(2025, 3, 10, 3, tzinfo=tz.utc), tanggal_periode=date(2025, 3, 10))
        return r

    def indikator(self, unit=None):
        ind = IndikatorMutu.objects.create(
            nama_indikator='Kepuasan pasien', kode_indikator=f'SV-{(unit or self.unit).code}',
            unit=unit or self.unit, jenis='IMU', dimensi_mutu='AMAN', numerator='a',
            denominator='b', target_nilai=80, tipe_pengukuran='persen')
        program = buat_program(unit or self.unit, 2025, self.kepala)
        ProgramIndikator.objects.create(
            program=program, indikator=ind, status_penetapan='DISETUJUI')
        return ind

    def rekap(self, q='?tahun=2025&bulan=3'):
        return self.client.get(u('rekap', self.unit.pk) + q)

    def test_tanpa_respons_menulis_belum_ada(self):
        resp = self.rekap()
        self.assertContains(resp, 'Belum ada respons')
        self.assertNotContains(resp, '0,0%')
        self.assertNotContains(resp, 'data-rekap-total')

    def test_ringkasan_tanpa_no_rm(self):
        for _ in range(5):
            self.respons(no_rm='99887766', saran_1='Terus ramah')
        resp = self.rekap()
        self.assertContains(resp, 'data-rekap-total')
        self.assertContains(resp, '80,0')
        self.assertContains(resp, 'PELAYANAN PERAWAT')
        self.assertContains(resp, 'Terus ramah')
        self.assertNotContains(resp, '99887766')

    def test_periode_tidak_sah_jadi_pesan(self):
        for q in ('?tahun=abc', '?tahun=10000', '?tahun=2025&bulan=13'):
            with self.subTest(q=q):
                self.assertContains(self.rekap(q), 'Bulan atau tahun tidak sah')

    def test_catat_ke_indikator(self):
        for _ in range(5):
            self.respons()
        ind = self.indikator()
        self.assertContains(self.rekap(), u('catat_indikator', self.unit.pk))
        data = {'tahun': '2025', 'bulan': '3', 'indikator': ind.pk}
        dilihat = self.client.post(u('catat_indikator', self.unit.pk), data).context['dilihat']
        resp = self.client.post(u('catat_indikator', self.unit.pk),
                                {**data, **dilihat, 'konfirmasi': '1'})
        self.assertEqual(resp.status_code, 302)
        catatan = CatatanIndikator.objects.get(indikator=ind)
        self.assertEqual((catatan.nilai_numerator, catatan.nilai_denominator), (4, 5))

    def test_catat_indikator_unit_lain_404_dan_periode_kosong_ditolak(self):
        self.respons()
        asing = self.indikator(self.lain)
        url = u('catat_indikator', self.unit.pk)
        self.assertEqual(self.client.post(
            url, {'tahun': '2025', 'bulan': '3', 'indikator': asing.pk}).status_code, 404)
        self.assertEqual(self.client.post(url, {'indikator': 'x'}).status_code, 404)
        milik = self.indikator()
        resp = self.client.post(url, {'tahun': '2025', 'indikator': milik.pk}, follow=True)
        self.assertContains(resp, 'Bulan atau tahun tidak sah')
        self.assertFalse(CatatanIndikator.objects.exists())
