"""Tes layar Tahap 1 dan 5 (data unit, masalah, prioritas) serta unduh bukti."""
import html as html_lib
import re
from decimal import Decimal
from unittest import mock

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import (
    BuktiProker, CapaianTahunanManual, DataUnitTahunan, MasalahUnit, PenugasanPMKP, ProgramKerja,
)
from akreditasi.proker_services.data_unit import KELOMPOK_DATA, MANUAL_PER_KELOMPOK
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, RisikoUnit
from akreditasi.tests_utils import make_unit, make_user

PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'
HASIL_UNGGAH = {'success': True, 'path': 'x', 'url': 'https://berkas.example/x.pdf', 'is_cloud': True}


class DataViewDasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.tahun = timezone.localdate().year
        cls.rs = make_unit('T26-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T26-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin = make_unit('T26-IRIN', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.unit_a = make_unit('T26-A', 'Bangsal A', jenjang_proker=4, induk_proker=cls.irin)
        cls.unit_b = make_unit('T26-B', 'Bangsal B', jenjang_proker=4, induk_proker=cls.irin)
        cls.admin = make_user('t26_admin', 'ADMIN_RS', unit=cls.rs)
        cls.kepala_a = make_user('t26_kepala_a', 'KEPALA_UNIT', unit=cls.unit_a)
        cls.kepala_irin = make_user('t26_kepala_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.staf_a = make_user('t26_staf_a', 'STAF_NAKES', unit=cls.unit_a)
        cls.pengumpul = make_user('t26_pengumpul', 'STAF_NAKES', unit=cls.unit_a)
        PenugasanPMKP.objects.create(user=cls.pengumpul, unit=cls.unit_a, peran='PENGUMPUL_DATA')
        cls.prog_a = buat_program(cls.unit_a, cls.tahun, cls.admin)
        cls.prog_b = buat_program(cls.unit_b, cls.tahun, cls.admin)
        cls.prog_irin = buat_program(cls.irin, cls.tahun, cls.admin)

    def url(self, nama, program, *args):
        return reverse(f'akreditasi:{nama}', args=[program.pk, *args])

    def layar(self, program, tahap):
        return self.client.get(self.url('proker_program_layar', program), {'tahap': tahap})

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]

    def masalah(self, program, judul='Masalah X', **kw):
        return MasalahUnit.objects.create(program=program, judul=judul, **kw)

    def bukti(self, **pemilik):
        return BuktiProker.objects.create(
            jenis='LAINNYA', nama='bukti.pdf', file_url='https://berkas.example/rahasia.pdf', **pemilik)

    def isian_masalah(self, **kw):
        data = {'judul': 'Masalah Baru', 'uraian': '', 'sumber_data': '', 'data_pendukung': '',
                'u': 5, 's': 5, 'g': 4, 'dampak': 3, 'probabilitas': 4}
        data.update(kw)
        return data


class AksesTests(DataViewDasar):
    def test_masalah_dan_bukti_unit_lain_403(self):  # RF-1
        masalah_b = self.masalah(self.prog_b)
        bukti_b = self.bukti(program=self.prog_b)
        self.client.force_login(self.kepala_a)
        resp = self.client.post(
            self.url('proker_masalah_ubah', self.prog_b, masalah_b.pk), self.isian_masalah())
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(
            self.url('proker_bukti_unggah', self.prog_b),
            {'pemilik': 'program', 'jenis': 'LAINNYA',
             'berkas': SimpleUploadedFile('a.pdf', PDF, content_type='application/pdf')})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_bukti_unduh', args=[bukti_b.pk])).status_code, 403)
        masalah_b.refresh_from_db()
        self.assertEqual(masalah_b.judul, 'Masalah X')
        self.assertEqual(BuktiProker.objects.count(), 1)

    def test_mid_program_lain_404(self):
        milik_b = self.masalah(self.prog_b)
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.post(
            self.url('proker_masalah_ubah', self.prog_a, milik_b.pk),
            self.isian_masalah()).status_code, 404)
        self.assertEqual(self.client.post(
            self.url('proker_masalah_analisis', self.prog_a, milik_b.pk),
            {'metode': 'RCA'}).status_code, 404)
        self.assertEqual(self.client.post(
            self.url('proker_bukti_unggah', self.prog_a),
            {'pemilik': 'masalah', 'pemilik_id': milik_b.pk, 'jenis': 'LAINNYA'}).status_code, 404)
        milik_b.refresh_from_db()
        self.assertEqual(milik_b.judul, 'Masalah X')

    def test_unduh_bukti_tidak_ada_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_bukti_unduh', args=[999999])).status_code, 404)

    def test_get_tahap_1_dan_5_tidak_membuat_baris(self):  # RF-5
        self.client.force_login(self.kepala_a)
        sebelum = (DataUnitTahunan.objects.count(), MasalahUnit.objects.count(),
                   BuktiProker.objects.count())
        for tahap in (1, 5):
            self.assertEqual(self.layar(self.prog_a, tahap).status_code, 200)
        self.assertEqual((DataUnitTahunan.objects.count(), MasalahUnit.objects.count(),
                          BuktiProker.objects.count()), sebelum)

    def test_segarkan_hanya_post_dan_hanya_pencatat(self):
        url = self.url('proker_data_segarkan', self.prog_a)
        self.client.force_login(self.staf_a)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertFalse(DataUnitTahunan.objects.exists())
        self.client.force_login(self.pengumpul)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(DataUnitTahunan.objects.get().tahun, self.tahun - 1)

    def test_pembaca_tidak_boleh_menyimpan_data_manual(self):
        self.client.force_login(self.staf_a)
        self.assertEqual(self.layar(self.prog_a, 1).status_code, 200)
        resp = self.client.post(self.url('proker_data_manual', self.prog_a), {'keluhan': 'Ada'})
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(DataUnitTahunan.objects.exists())

    def test_post_only_rute_menolak_get(self):
        masalah = self.masalah(self.prog_a)
        self.client.force_login(self.admin)
        urls = [
            self.url('proker_data_segarkan', self.prog_a),
            self.url('proker_data_manual', self.prog_a),
            self.url('proker_masalah_tambah', self.prog_a),
            self.url('proker_masalah_jadikan', self.prog_a),
            self.url('proker_masalah_ubah', self.prog_a, masalah.pk),
            self.url('proker_masalah_analisis', self.prog_a, masalah.pk),
            self.url('proker_bukti_unggah', self.prog_a),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)

    def test_catat_tidak_bergantung_status_program(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.client.force_login(self.pengumpul)
        resp = self.client.post(self.url('proker_data_manual', self.prog_a), {'keluhan': 'Ada'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(DataUnitTahunan.objects.get().manual, {'keluhan': 'Ada'})
        # Masalah tetap mengikuti status program.
        self.assertEqual(self.client.post(
            self.url('proker_masalah_tambah', self.prog_a), self.isian_masalah()).status_code, 403)


class Tahap1Tests(DataViewDasar):
    def test_belum_pernah_disegarkan(self):
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertIn('Data belum pernah disegarkan.', html)
        self.assertIn('data-tombol-segarkan', html)
        self.assertIn(f'Data tahun {self.tahun - 1}', html)
        self.assertIn('data-form-manual', html)

    def test_segarkan_dan_tampil_dikelompokkan(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_data_segarkan', self.prog_a), follow=True)
        html = resp.content.decode()
        self.assertEqual(DataUnitTahunan.objects.get().tahun, self.tahun - 1)
        self.assertNotIn('Data belum pernah disegarkan.', html)
        for kunci in ('profil_produktivitas', 'mutu_keselamatan', 'sdm', 'risiko_umpan_balik'):
            self.assertIn(f'data-kelompok="{kunci}"', html)
        self.assertIn('Rincian: kapasitas', html)
        self.assertIn('data-metrik="bor"', html)

    def test_metrik_none_tampil_tidak_tersedia(self):
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_data_segarkan', self.prog_a))
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertIn('Tidak tersedia', html)
        self.assertIn('Tidak ada tempat tidur aktif', html)
        self.assertIn('60-85', html)  # pita Depkes sebagai acuan
        bor = html.split('data-metrik="bor"')[1].split('</tr>')[0]
        self.assertNotIn('>0 %', bor)

    def test_catatan_tanpa_tanggal_keluar_dan_sampai(self):
        DataUnitTahunan.objects.create(unit=self.unit_a, tahun=self.tahun - 1, disegarkan_at=timezone.now(),
                                       otomatis={'kapasitas': {'tahunan': {
                                           'tt': 5, 'hari': 10, 'hp': 3, 'd': 1,
                                           'bor': {'nilai': 50.0, 'alasan': ''},
                                           'avlos': {'nilai': None, 'alasan': 'x'},
                                           'toi': {'nilai': None, 'alasan': 'x'},
                                           'bto': {'nilai': None, 'alasan': 'x'},
                                           'volume_kunjungan': 4, 'tanpa_tanggal_keluar': 2,
                                           'sampai': '2026-01-10',
                                           'ruangan_belum_dipetakan': ['Ruangan belum dipetakan: R1']}}})
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertIn('s.d. 10/01/2026', html)
        self.assertIn('2 kunjungan selesai tanpa tanggal keluar tidak dihitung dalam hari perawatan', html)
        self.assertIn('Ruangan belum dipetakan: R1', html)
        self.assertIn('di luar pita', html)

    def teks_tahap_1(self, otomatis):
        DataUnitTahunan.objects.create(
            unit=self.unit_a, tahun=self.tahun - 1, disegarkan_at=timezone.now(), otomatis=otomatis)
        self.client.force_login(self.kepala_a)
        return ' '.join(strip_tags(self.layar(self.prog_a, 1).content.decode()).split())

    def test_urutan_tetap_walau_kunci_json_diacak(self):
        # jsonb di PostgreSQL menyusun ulang kunci; urutan tampil tidak boleh bergantung padanya.
        teks = self.teks_tahap_1({
            'risiko_per_level': {
                'RENDAH': 4, 'LAIN': 9, 'SEDANG': 2, 'TINGGI': 1, 'SANGAT_RENDAH': 0,
                'SANGAT_TINGGI': 0},
            'insiden': {'K3': 6, 'KTC': 3, 'BARU': 7, 'KPC': 1, 'KTD': 4, 'SENTINEL': 5, 'KNC': None},
            'sdm': {'tersedia': True, 'total': 12,
                    'per_profesi': {'-': 2, 'Perawat': 7, 'Dokter': 1, 'Bidan': 2},
                    'per_jenjang': {'PK II': 1, 'PK I': 1, 'PK III': 3}},
        })
        self.assertIn('Risiko menurut tingkat: Sangat tinggi 0; Tinggi 1; Sedang 2; Rendah 4; '
                      'Sangat rendah 0; LAIN 9.', teks)
        self.assertIn('KPC 1; KNC tidak tersedia; KTC 3; KTD 4; Sentinel 5; K3 6; BARU 7', teks)
        self.assertIn('Per profesi: Perawat 7; Belum diisi 2; Bidan 2; Dokter 1.', teks)
        self.assertIn('Per jenjang: PK III 3; PK I 1; PK II 1.', teks)

    def test_data_tanpa_rincian_tidak_error(self):
        teks = self.teks_tahap_1({'sdm': {'tersedia': True, 'total': 0}})
        self.assertIn('Per profesi: -.', teks)
        self.assertIn('Periode kapasitas belum berjalan', teks)

    def test_simpan_manual_membuat_baris_dan_membuang_kunci_asing(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_data_manual', self.prog_a),
                                {'keluhan': '  Lama menunggu ', 'asing': 'x'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(DataUnitTahunan.objects.get().manual.get('keluhan'), 'Lama menunggu')
        self.assertNotIn('asing', DataUnitTahunan.objects.get().manual)

    def test_layar_mengelompokkan_isian(self):
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 1).content.decode()  # belum pernah disegarkan
        form = html.split('data-form-manual')[1].split('</form>')[0]
        kelompok = form.split('<fieldset')[1:]
        self.assertEqual(len(kelompok), len(KELOMPOK_DATA))
        for bagian, (kunci, judul) in zip(kelompok, KELOMPOK_DATA):
            with self.subTest(kelompok=kunci):
                self.assertIn(f'<legend class="h6 mb-1">{html_lib.escape(judul)}</legend>', bagian)
                self.assertEqual(tuple(re.findall(r'id="manual-(\w+)"', bagian)),
                                 MANUAL_PER_KELOMPOK[kunci])
        self.assertEqual(form.count('type="submit"'), 1)

    def test_pembaca_melihat_isian_berkelompok(self):
        DataUnitTahunan.objects.create(
            unit=self.unit_a, tahun=self.tahun - 1, manual={'keluhan': 'Antrean lama'})
        self.client.force_login(self.staf_a)
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertNotIn('data-form-manual', html)
        kelompok = html.split('data-kelompok-manual=')[1:]
        self.assertEqual(len(kelompok), len(KELOMPOK_DATA))
        for bagian, (kunci, judul) in zip(kelompok, KELOMPOK_DATA):
            self.assertTrue(bagian.startswith(f'"{kunci}"'))
            self.assertIn(html_lib.escape(judul), bagian)
        self.assertIn('Antrean lama', kelompok[-1])
        self.assertIn('Belum diisi.', kelompok[0])

    def test_kirim_sebagian_tidak_menghapus_isian_lain(self):
        DataUnitTahunan.objects.create(
            unit=self.unit_a, tahun=self.tahun - 1, manual={'kondisi_alat': 'Baik'})
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_data_manual', self.prog_a), {'keluhan': 'Ada'})
        self.assertEqual(DataUnitTahunan.objects.get().manual,
                         {'kondisi_alat': 'Baik', 'keluhan': 'Ada'})

    def test_unggah_bukti_data_unit_dan_unduh(self):
        self.client.force_login(self.pengumpul)
        with mock.patch('akreditasi.proker_services.bukti.upload_to_supabase_storage',
                        return_value=HASIL_UNGGAH):
            resp = self.client.post(self.url('proker_bukti_unggah', self.prog_a), {
                'pemilik': 'data_unit', 'jenis': 'DATA_SUMBER', 'sumber_data': '4',
                'berkas': SimpleUploadedFile('data.pdf', PDF, content_type='application/pdf')})
        self.assertEqual(resp.status_code, 302)
        bukti = BuktiProker.objects.get()
        self.assertEqual(bukti.data_unit.tahun, self.tahun - 1)
        self.assertEqual(bukti.sumber_data, '4')
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertIn(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]), html)
        unduh = self.client.get(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]))
        self.assertEqual(unduh.status_code, 302)
        self.assertEqual(unduh['Location'], HASIL_UNGGAH['url'])

    def test_unggah_ditolak_tampil_pesan_bukan_500(self):
        self.client.force_login(self.pengumpul)
        resp = self.client.post(self.url('proker_bukti_unggah', self.prog_a), {
            'pemilik': 'data_unit', 'jenis': 'DATA_SUMBER',  # tanpa Sumber Data
            'berkas': SimpleUploadedFile('data.pdf', PDF, content_type='application/pdf')})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('Pilih Sumber Data (1-11) untuk bukti Data Sumber.', self.pesan(resp))
        self.assertFalse(BuktiProker.objects.exists())

    def test_unduh_tanpa_file_url_404(self):
        bukti = BuktiProker.objects.create(jenis='LAINNYA', nama='x', program=self.prog_a)
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk])).status_code, 404)

    def test_template_tidak_memuat_file_url(self):
        self.bukti(program=self.prog_a)
        data = DataUnitTahunan.objects.create(unit=self.unit_a, tahun=self.tahun - 1)
        self.bukti(data_unit=data)
        masalah = self.masalah(self.prog_a)
        self.bukti(masalah=masalah)
        self.client.force_login(self.kepala_a)
        for tahap in (1, 5):
            html = self.layar(self.prog_a, tahap).content.decode()
            self.assertNotIn('berkas.example', html)
            self.assertIn('data-bukti-unduh', html)


class SimpanManualBerubahTests(DataViewDasar):
    """Formulir mengirim semua isian; hanya yang berbeda dari nilai tampil yang disimpan."""

    def setUp(self):
        self.client.force_login(self.kepala_a)

    def data(self, **manual):
        return DataUnitTahunan.objects.create(unit=self.unit_a, tahun=self.tahun - 1, manual=manual)

    def isi_form(self):
        """Kiriman formulir seperti peramban: isian tersembunyi dan textarea, baris CRLF."""
        html = self.layar(self.prog_a, 1).content.decode()
        form = html.split('data-form-manual')[1].split('</form>')[0]
        pasangan = re.findall(r'<input type="hidden" name="(awal-\w+)" value="([^"]*)"', form)
        pasangan += re.findall(r'<textarea [^>]*name="(\w+)"[^>]*>(.*?)</textarea>', form, re.S)
        return {k: html_lib.unescape(v).replace('\r\n', '\n').replace('\n', '\r\n')
                for k, v in pasangan}

    def kirim(self, isian):
        resp = self.client.post(self.url('proker_data_manual', self.prog_a), isian)
        self.assertEqual(resp.status_code, 302)

    def manual(self):
        return DataUnitTahunan.objects.get().manual

    def test_halaman_lama_tidak_menimpa_isian_orang_lain(self):
        self.data()
        halaman_a, halaman_b = self.isi_form(), self.isi_form()
        self.kirim({**halaman_a, 'keluhan': 'Isian A'})
        self.kirim({**halaman_b, 'indeks_kepuasan': 'Isian B'})
        self.assertEqual(self.manual()['keluhan'], 'Isian A')
        self.assertEqual(self.manual()['indeks_kepuasan'], 'Isian B')

    def test_mengosongkan_isian(self):
        self.data(keluhan='abc', kondisi_alat='Baik')
        self.kirim({**self.isi_form(), 'keluhan': ''})
        self.assertEqual(self.manual()['keluhan'], '')
        self.assertEqual(self.manual()['kondisi_alat'], 'Baik')

    def test_multibaris_tidak_berubah_tidak_menimpa_nilai_baru(self):
        data = self.data(keluhan='baris1\nbaris2')
        data.manual = {'keluhan': 'nilai baru'}
        data.save()
        # Nilai tampil dan nilai kirim hanya berbeda akhiran baris dan spasi tepi.
        self.kirim({'awal-keluhan': 'baris1\nbaris2', 'keluhan': 'baris1\r\nbaris2\r\n'})
        self.assertEqual(self.manual(), {'keluhan': 'nilai baru'})

    def test_tanpa_nilai_awal_isian_terkirim_disimpan(self):
        self.data(keluhan='lama', kondisi_alat='Baik')
        self.kirim({'keluhan': 'baru'})
        self.assertEqual(self.manual(), {'keluhan': 'baru', 'kondisi_alat': 'Baik'})

    def test_tanpa_perubahan_tidak_menulis(self):
        self.kirim(self.isi_form())
        self.assertFalse(DataUnitTahunan.objects.exists())

    def test_formulir_memuat_nilai_awal_ter_escape(self):
        self.data(keluhan='<b>"x"')
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertIn(
            '<input type="hidden" name="awal-keluhan" value="&lt;b&gt;&quot;x&quot;">', html)


class Tahap5Tests(DataViewDasar):
    def test_form_masalah_menolak_usg_6(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_masalah_tambah', self.prog_a),
                                self.isian_masalah(u=6))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(MasalahUnit.objects.exists())
        self.assertTrue(self.pesan(resp))
        resp = self.client.post(self.url('proker_masalah_tambah', self.prog_a), self.isian_masalah())
        self.assertEqual(MasalahUnit.objects.get().program, self.prog_a)

    def test_ubah_masalah_dan_sumber_ai_menjadi_manual(self):
        m = self.masalah(self.prog_a, judul='Lama', sumber_isian={'judul': 'AI', 'uraian': 'AI'})
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_masalah_ubah', self.prog_a, m.pk),
                         self.isian_masalah(judul='Baru', uraian=''))
        m.refresh_from_db()
        self.assertEqual(m.judul, 'Baru')
        self.assertEqual(m.sumber_isian, {'judul': 'MANUAL', 'uraian': 'AI'})

    def test_tahap_5_menampilkan_urutan_dan_skor_14(self):
        rendah = self.masalah(self.prog_a, judul='Rendah', u=1, s=1, g=1)
        tinggi = self.masalah(self.prog_a, judul='Tinggi', u=5, s=5, g=4)
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertLess(html.index(f'data-prioritas="{tinggi.pk}"'),
                        html.index(f'data-prioritas="{rendah.pk}"'))
        baris = html.split(f'data-prioritas="{tinggi.pk}"')[1].split('</tr>')[0]
        self.assertIn('data-usg="14"', html)
        self.assertIn('data-angka-usg>14<', baris)
        self.assertIn('data-bar-usg="93"', baris)
        self.assertIn('width: 93%', baris)
        self.assertIn('data-rubrik-usg', html)
        self.assertIn('Dapat ditunda lebih dari 12 bulan', html)
        self.assertNotIn('[konfirmasi]', html)
        self.assertIn('data-form-masalah', html)
        self.assertIn('data-tabel-risk-register', html)

    def test_prioritas_maksimal_10_dan_rollup_dengan_program_asal(self):
        for i in range(12):
            self.masalah(self.prog_a, judul=f'M{i}', u=1 + i % 5)
        self.masalah(self.prog_irin, judul='Milik Irin')
        self.client.force_login(self.admin)  # ADMIN_RS membaca semua
        self.assertEqual(self.layar(self.prog_a, 5).content.decode().count('data-prioritas='), 10)
        html = self.layar(self.prog_irin, 5).content.decode()
        self.assertEqual(html.count('data-prioritas='), 10)
        self.assertIn('Program asal', html)
        self.assertNotIn('Program asal', self.layar(self.prog_a, 5).content.decode())

    def test_tautan_risiko_di_risk_register(self):
        risiko = RisikoUnit.objects.create(
            unit=self.unit_a, tahun=self.tahun, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko='R', masalah='R', deskripsi_risiko='R', dampak=2, probabilitas=2,
            strategi_mitigasi='KURANGI', rencana_aksi='x', pj_mitigasi='-')
        self.masalah(self.prog_a, risiko=risiko)
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertIn(reverse('akreditasi:risiko_detail', args=[risiko.pk]), html)

    def test_tombol_hanya_untuk_penulis(self):
        self.masalah(self.prog_a)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertNotIn('data-form-masalah', html)
        self.assertNotIn('data-form-analisis', html)

    def test_jadikan_kandidat_dan_kunci_kedaluwarsa(self):
        from akreditasi.proker_services import kandidat as layanan
        kand = {'jenis': 'BOR_DI_LUAR_PITA', 'judul': 'BOR di luar pita ideal', 'uraian': 'u',
                'sumber_data': '4', 'data_pendukung': 'd'}
        self.client.force_login(self.kepala_a)
        with mock.patch.object(layanan, 'kandidat_masalah', return_value=[kand]):
            html = self.layar(self.prog_a, 5).content.decode()
            self.assertIn('data-kandidat="BOR_DI_LUAR_PITA|BOR di luar pita ideal"', html)
            self.assertIn('data-tombol-jadikan', html)
            # Isian klien selain kunci tidak dipercaya.
            resp = self.client.post(self.url('proker_masalah_jadikan', self.prog_a), {
                'kunci': 'BOR_DI_LUAR_PITA|BOR di luar pita ideal', 'judul': 'Dipalsukan',
                'sumber_data': '9'})
        self.assertEqual(resp.status_code, 302)
        m = MasalahUnit.objects.get()
        self.assertEqual((m.judul, m.sumber_data), ('BOR di luar pita ideal', '4'))

    def test_jadikan_kandidat_kunci_kedaluwarsa(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_masalah_jadikan', self.prog_a),
                                {'kunci': 'INSIDEN_TERBANYAK|Tidak ada'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('Kandidat sudah tidak berlaku.', self.pesan(resp))
        self.assertFalse(MasalahUnit.objects.exists())

    def test_analisis_menautkan_risiko_dan_mengarah_ke_layar_rca_fmea(self):
        m = self.masalah(self.prog_a)
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_masalah_analisis', self.prog_a, m.pk),
                                {'metode': 'RCA'})
        m.refresh_from_db()
        self.assertEqual(m.metode_analisis, 'RCA')
        self.assertIsNotNone(m.risiko)
        self.assertEqual(
            resp['Location'], reverse('akreditasi:risiko_detail', kwargs={'risiko_id': m.risiko.pk}))

    def test_analisis_metode_tidak_valid_pesan_galat(self):
        m = self.masalah(self.prog_a)
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_masalah_analisis', self.prog_a, m.pk),
                                {'metode': 'XYZ'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(self.pesan(resp))
        m.refresh_from_db()
        self.assertIsNone(m.risiko)

    def test_unggah_bukti_masalah(self):
        m = self.masalah(self.prog_a)
        self.client.force_login(self.kepala_a)
        with mock.patch('akreditasi.proker_services.bukti.upload_to_supabase_storage',
                        return_value=HASIL_UNGGAH):
            self.client.post(self.url('proker_bukti_unggah', self.prog_a), {
                'pemilik': 'masalah', 'pemilik_id': m.pk, 'jenis': 'LAINNYA',
                'berkas': SimpleUploadedFile('b.pdf', PDF, content_type='application/pdf')})
        self.assertEqual(BuktiProker.objects.get().masalah, m)
        self.assertIn('data-form-unggah="masalah"', self.layar(self.prog_a, 5).content.decode())


class KandidatBrowserDanTandaTests(DataViewDasar):
    def risiko_tinggi(self, nama):
        return RisikoUnit.objects.create(
            unit=self.unit_a, tahun=self.tahun - 1, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko=nama, masalah='x', deskripsi_risiko='d', dampak=5, probabilitas=5,
            strategi_mitigasi='KURANGI', rencana_aksi='x', pj_mitigasi='-')

    def kunci_di_layar(self, html):
        return [html_lib.unescape(x) for x in re.findall(r'<input type="hidden" name="kunci" value="([^"]*)"', html)]

    def test_kunci_multibaris_dari_html_dapat_diposting(self):
        self.risiko_tinggi('Pasien jatuh\nSalah obat')
        self.client.force_login(self.kepala_a)
        kunci = self.kunci_di_layar(self.layar(self.prog_a, 5).content.decode())
        self.assertEqual(len(kunci), 1)
        # peramban mengirim baris baru sebagai CRLF; kunci dari HTML tidak boleh memuatnya
        self.assertNotIn('\n', kunci[0])
        resp = self.client.post(self.url('proker_masalah_jadikan', self.prog_a), {'kunci': kunci[0]})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(MasalahUnit.objects.filter(program=self.prog_a).count(), 1)
        self.assertNotIn('Kandidat sudah tidak berlaku.', self.pesan(resp))

    def test_kandidat_xss_di_escape_dan_dapat_diposting(self):
        self.risiko_tinggi('<script>alert(1)</script>')
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertNotIn('<script>alert(1)</script>', html)
        mentah = re.findall(r'name="kunci" value="([^"]*)"', html)
        self.assertEqual(len(mentah), 1)
        self.assertNotIn('<script>', mentah[0])
        resp = self.client.post(self.url('proker_masalah_jadikan', self.prog_a),
                                {'kunci': html_lib.unescape(mentah[0])})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(MasalahUnit.objects.filter(program=self.prog_a).count(), 1)

    def test_sudah_dijadikan_ditandai_dan_ulang_tidak_menggandakan(self):
        self.risiko_tinggi('Pasien jatuh')
        self.client.force_login(self.kepala_a)
        kunci = self.kunci_di_layar(self.layar(self.prog_a, 5).content.decode())[0]
        url = self.url('proker_masalah_jadikan', self.prog_a)
        resp = self.client.post(url, {'kunci': kunci})
        self.assertIn('Kandidat dijadikan masalah.', self.pesan(resp))
        m = MasalahUnit.objects.get(program=self.prog_a)
        # ubah judul lewat layar ubah
        data = self.isian_masalah(judul='Judul diganti', sumber_data=m.sumber_data or '')
        self.client.post(self.url('proker_masalah_ubah', self.prog_a, m.pk), data)
        m.refresh_from_db()
        self.assertEqual(m.judul, 'Judul diganti')
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertIn('Sudah menjadi masalah', html)
        self.assertIn('data-sudah-masalah', html)
        self.assertNotIn('data-tombol-jadikan', html)
        resp = self.client.post(url, {'kunci': kunci})
        self.assertIn('Kandidat ini sudah menjadi masalah.', self.pesan(resp))
        self.assertEqual(MasalahUnit.objects.filter(program=self.prog_a).count(), 1)


class MasalahHapusTests(DataViewDasar):
    def hapus(self, program, mid, metode='post'):
        return getattr(self.client, metode)(self.url('proker_masalah_hapus', program, mid))

    def test_penulis_menghapus_dengan_audit(self):
        m = self.masalah(self.prog_a, judul='Hapus saya')
        self.client.force_login(self.kepala_a)
        resp = self.hapus(self.prog_a, m.pk)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(MasalahUnit.objects.filter(pk=m.pk).exists())
        log = AuditLog.objects.get(aksi='DELETE', model_name='MasalahUnit')
        self.assertEqual(log.object_repr, 'Hapus saya')
        self.assertIn('Masalah dihapus.', self.pesan(resp))

    def test_masalah_berbukti_tidak_dapat_dihapus(self):  # V5
        m = self.masalah(self.prog_a)
        b = self.bukti(masalah=m)
        self.client.force_login(self.kepala_a)
        resp = self.hapus(self.prog_a, m.pk)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(MasalahUnit.objects.filter(pk=m.pk).exists())
        self.assertTrue(BuktiProker.objects.filter(pk=b.pk).exists())
        self.assertIn('Hapus buktinya terlebih dahulu', ' '.join(self.pesan(resp)))
        self.assertFalse(AuditLog.objects.filter(aksi='DELETE', model_name='MasalahUnit').exists())

    def test_kepala_unit_lain_403(self):
        m = self.masalah(self.prog_a)
        self.client.force_login(self.make_kepala_b())
        self.assertEqual(self.hapus(self.prog_a, m.pk).status_code, 403)
        self.assertTrue(MasalahUnit.objects.filter(pk=m.pk).exists())

    def make_kepala_b(self):
        return make_user('t26_kepala_b_hapus', 'KEPALA_UNIT', unit=self.unit_b)

    def test_mid_asing_404(self):
        m_b = self.masalah(self.prog_b)
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.hapus(self.prog_a, m_b.pk).status_code, 404)
        self.assertTrue(MasalahUnit.objects.filter(pk=m_b.pk).exists())

    def test_get_405(self):
        m = self.masalah(self.prog_a)
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.hapus(self.prog_a, m.pk, 'get').status_code, 405)
        self.assertTrue(MasalahUnit.objects.filter(pk=m.pk).exists())

    def test_setelah_diajukan_403(self):
        m = self.masalah(self.prog_a)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.hapus(self.prog_a, m.pk).status_code, 403)
        self.assertTrue(MasalahUnit.objects.filter(pk=m.pk).exists())

    def test_tombol_hapus_hanya_untuk_penulis(self):
        self.masalah(self.prog_a)
        self.client.force_login(self.kepala_a)
        self.assertIn('data-tombol-hapus-masalah', self.layar(self.prog_a, 5).content.decode())
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.assertNotIn('data-tombol-hapus-masalah', self.layar(self.prog_a, 5).content.decode())


class TingkatRisikoLabelTests(DataViewDasar):
    def test_risk_register_memakai_label_bukan_kode(self):
        self.masalah(self.prog_a, dampak=5, probabilitas=5)
        self.masalah(self.prog_a, judul='Kecil', dampak=1, probabilitas=1)
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertIn('Sangat tinggi', html)
        self.assertIn('Sangat rendah', html)
        for kode in ('SANGAT_', '_RENDAH', '_TINGGI'):
            self.assertNotIn(kode, html)


class CapaianManualTahap1Tests(DataViewDasar):
    def test_capaian_dari_angka_manual_ditandai(self):  # F8-R11c
        tahun = self.tahun - 1
        manual = IndikatorMutu.objects.create(
            nama_indikator='Dari manual', kode_indikator='T26-M', unit=self.unit_a, target_nilai=90)
        CapaianTahunanManual.objects.create(
            indikator=manual, tahun=tahun, nilai=Decimal('79'), sumber='Laporan lama',
            dicatat_oleh=self.admin)
        bulanan = IndikatorMutu.objects.create(
            nama_indikator='Dari data', kode_indikator='T26-D', unit=self.unit_a, target_nilai=90)
        CatatanIndikator.objects.create(
            indikator=bulanan, tahun=tahun, bulan=1, nilai_numerator=50, nilai_denominator=100)
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_data_segarkan', self.prog_a))
        html = self.layar(self.prog_a, 1).content.decode()
        self.assertIn('T26-M Dari manual: 79,0 (manual)</li>', html)
        self.assertIn('T26-D Dari data: 50,0</li>', html)
