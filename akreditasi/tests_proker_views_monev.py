"""Tes layar Tahap 8 (pelaksanaan dan rapat) dan Tahap 9 (lampu, RTL, roll-up)."""
import datetime as dt
import re
from unittest import mock

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.proker_models import (
    BuktiProker, KegiatanProker, MasalahUnit, PelaksanaanKegiatan, ProgramIndikator, ProgramKerja,
    RapatMonev, RencanaTindakLanjut, ValidasiDataIndikator,
)
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan
from akreditasi.tests_unggah_langsung import PDF
from akreditasi.tests_utils import make_unit, make_user

HASIL_UNGGAH = {'success': True, 'path': '', 'url': 'https://berkas.example/x.pdf', 'is_cloud': True}
SEKARANG = timezone.make_aware(dt.datetime(2027, 5, 10, 9))


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.irin = make_unit('V64-IRIN', 'Instalasi Uji', level=3, jenjang_proker=3)
        cls.unit_a = make_unit('V64-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=cls.irin)
        cls.unit_b = make_unit('V64-B', 'Bangsal B', level=4, jenjang_proker=4, induk_proker=cls.irin)
        cls.admin = make_user('v64_admin', 'ADMIN_RS')
        cls.kepala_a = make_user('v64_a', 'KEPALA_UNIT', unit=cls.unit_a)
        cls.kepala_b = make_user('v64_b', 'KEPALA_UNIT', unit=cls.unit_b)
        cls.kepala_irin = make_user('v64_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.staf_a = make_user('v64_staf', 'STAF', unit=cls.unit_a)
        cls.prog_a = buat_program(cls.unit_a, 2027, cls.admin)
        cls.prog_b = buat_program(cls.unit_b, 2027, cls.admin)
        cls.prog_irin = buat_program(cls.irin, 2027, cls.admin)
        ProgramKerja.objects.filter(pk__in=[cls.prog_a.pk, cls.prog_b.pk]).update(status='DISETUJUI')
        cls.keg_a = KegiatanProker.objects.create(
            program=cls.prog_a, rincian='Rapat mutu', jadwal_bulan=[2, 4, 12])
        cls.keg_b = KegiatanProker.objects.create(
            program=cls.prog_b, rincian='Kegiatan unit B', jadwal_bulan=[2])

    def setUp(self):
        tiruan = mock.patch('django.utils.timezone.now', return_value=SEKARANG)
        tiruan.start()
        self.addCleanup(tiruan.stop)
        self.client.force_login(self.kepala_a)

    def url(self, nama, program=None, *args):
        return reverse(f'akreditasi:{nama}', args=[(program or self.prog_a).pk, *args])

    def html(self, tahap, program=None, **params):
        resp = self.client.get(
            self.url('proker_program_layar', program), {'tahap': tahap, **params})
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()

    def isi_tahap(self, tahap, program=None):
        """HTML isi tahap saja: tanpa panel kiri, Zona 1, dan bilah aksi."""
        html = self.html(tahap, program)
        awal = html.index('pmkp-isi-tahap')
        return html[awal:html.index('data-zona="3"')]

    def teks(self, html):
        return ' '.join(re.sub(r'<[^>]+>', ' ', html).split())

    def pesan(self, resp):
        return ' '.join(str(m) for m in get_messages(resp.wsgi_request))

    def indikator(self, kode, program=None, status='DISETUJUI'):
        program = program or self.prog_a
        ind = IndikatorMutu.objects.create(
            kode_indikator=kode, nama_indikator=f'Indikator {kode}', unit=program.unit, jenis='IMU',
            target_nilai=100, arah_target='MIN')
        ProgramIndikator.objects.create(program=program, indikator=ind, status_penetapan=status)
        return ind

    def catat(self, ind, bulan, n, d=100, tahun=2027):
        return CatatanIndikator.objects.create(
            indikator=ind, tahun=tahun, bulan=bulan, nilai_numerator=n, nilai_denominator=d)

    def merah(self, ind, tahun=2027):
        for bulan in (1, 2):
            self.catat(ind, bulan, 50, tahun=tahun)

    def data_catat(self, **isi):
        return {'kegiatan': self.keg_a.pk, 'bulan': 2, 'status': 'DILAKUKAN',
                'tanggal': '2027-02-15', 'realisasi_biaya': '', 'alasan': '', 'catatan': '', **isi}

    def data_rtl(self, **isi):
        return {'akar1': 'Belum ada pengingat', 'akar2': '', 'akar3': 'Jadwal tidak disepakati',
                'akar4': '  ', 'akar5': '', 'rtl_capa': 'Pasang pengingat', 'waktu_selesai': '',
                'pj': 'Ns. Uji', 'status': 'PROSES', **isi}

    def pelaksanaan(self, keg=None, bulan=2, **isi):
        isi.setdefault('status', 'DILAKUKAN')
        return PelaksanaanKegiatan.objects.create(
            kegiatan=keg or self.keg_a, bulan=bulan, **isi)


class Tahap8Tests(Dasar):
    def test_catat_pelaksanaan_dan_uang(self):
        resp = self.client.post(self.url('proker_pelaksanaan_catat'),
                                self.data_catat(realisasi_biaya='1.500.000', catatan='Lan\x00car'))
        self.assertRedirects(
            resp, self.url('proker_program_layar') + f'?tahap=8#kegiatan-{self.keg_a.pk}',
            fetch_redirect_response=False)
        p = PelaksanaanKegiatan.objects.get()
        self.assertEqual((int(p.realisasi_biaya), p.catatan), (1500000, 'Lancar'))
        isi = self.isi_tahap(8)
        for teks in ('Undangan: Belum', 'Absensi: Belum', 'Materi: Belum', 'Notulensi: Belum',
                     'Dicatat terlambat', 'MP4', 'data-form-unggah="pelaksanaan"'):
            self.assertIn(teks, self.teks(isi) if ':' in teks else isi)
        # Isian koreksi terisi nilai lama, dalam format yang dapat dikirim ulang.
        self.assertIn('value="1.500.000"', isi)
        with mock.patch('akreditasi.proker_services.bukti.upload_to_supabase_storage',
                        return_value=HASIL_UNGGAH):
            resp = self.client.post(
                self.url('proker_pelaksanaan_bukti', None, p.pk),
                {'jenis': 'UNDANGAN',
                 'berkas': SimpleUploadedFile('undangan.pdf', PDF, 'application/pdf')})
        self.assertEqual(resp.status_code, 302)
        bukti = BuktiProker.objects.get(pelaksanaan=p)
        isi = self.isi_tahap(8)
        self.assertIn('Undangan: Ada', self.teks(isi))
        self.assertIn(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]), isi)
        self.assertIn('UANG lengkap: 0 dari 1', self.html(8))

    def test_isian_ditolak_bertahan(self):
        for isi, galat in (
                ({'realisasi_biaya': '1,500,000'}, 'Angka tidak terbaca'),
                ({'tanggal': '2027-02-31'}, 'tanggal'),
                ({'tanggal': ''}, 'Tanggal pelaksanaan wajib diisi'),
                ({'status': 'TIDAK_DILAKUKAN'}, 'Alasan wajib diisi')):
            with self.subTest(isi=isi):
                resp = self.client.post(self.url('proker_pelaksanaan_catat'),
                                        self.data_catat(catatan='Catatan bertahan', **isi))
                self.assertEqual(resp.status_code, 200)
                html = resp.content.decode()
                self.assertIn(galat.lower(), html.lower())
                self.assertIn('Catatan bertahan', html)
                self.assertIn('data-url-layar=', html)
        self.assertFalse(PelaksanaanKegiatan.objects.exists())

    def test_bulan_belum_dimulai_tanpa_formulir(self):
        isi = self.isi_tahap(8)
        self.assertIn('Belum dimulai', isi)
        self.assertIn(f'data-catat="{self.keg_a.pk}-2"', isi)
        self.assertNotIn(f'data-catat="{self.keg_a.pk}-12"', isi)
        self.assertIn('Lewat tenggat', isi)  # Februari dan April belum dicatat

    def test_tidak_dilakukan_tanpa_unggah_bukti_lama_tetap(self):
        p = self.pelaksanaan(status='TIDAK_DILAKUKAN', alasan='Libur bersama')
        bukti = BuktiProker.objects.create(jenis='UNDANGAN', nama='lama.pdf', pelaksanaan=p)
        isi = self.isi_tahap(8)
        self.assertIn('Libur bersama', isi)
        self.assertIn('Tidak dihitung karena kegiatan tidak dilakukan', isi)
        self.assertIn(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]), isi)
        self.assertNotIn('data-form-unggah="pelaksanaan"', isi)

    def test_rapat_catat_dan_koreksi(self):
        data = {'jenis': 'BULANAN', 'periode': 3, 'tanggal': '2027-04-02',
                'ringkasan': 'Ringkas', 'keputusan': 'Lanjut'}
        for _ in range(2):
            resp = self.client.post(self.url('proker_rapat_catat'), data)
            self.assertEqual(resp.status_code, 302)
        self.client.post(self.url('proker_rapat_catat'),
                         {**data, 'jenis': 'RTM_TRIWULAN', 'periode': 1})
        self.assertEqual(RapatMonev.objects.count(), 2)
        isi = self.isi_tahap(8)
        self.assertIn('data-form-unggah="rapat"', isi)
        self.assertNotIn('MP4', isi.split('data-rapat-daftar')[1])
        resp = self.client.post(self.url('proker_rapat_catat'),
                                {**data, 'periode': 4, 'tanggal': '', 'ringkasan': 'Jangan hilang'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Jangan hilang', resp.content.decode())
        # Sesudah ditolak pun bulan yang sudah dicatat tidak ditawarkan untuk ditimpa.
        baru = resp.content.decode().split('data-rapat-baru="BULANAN"')[1].split('</select>')[0]
        self.assertIn('<option value="4" selected>', baru)
        self.assertNotIn('<option value="3"', baru)
        resp = self.client.post(self.url('proker_rapat_catat'), {**data, 'periode': 'x'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(RapatMonev.objects.count(), 2)

    def test_pengingat_rapat_bulanan(self):
        self.assertIn('Rapat bulanan belum dicatat', self.isi_tahap(8))
        RapatMonev.objects.create(
            program=self.prog_a, jenis='BULANAN', tahun=2027, bulan=4, tanggal=dt.date(2027, 5, 3))
        self.assertNotIn('Rapat bulanan belum dicatat', self.isi_tahap(8))

    def test_program_belum_disetujui_dijelaskan_tanpa_formulir(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        isi = self.isi_tahap(8)
        self.assertIn('setelah program disetujui atau ditetapkan', isi)
        self.assertNotIn('<form', isi)
        resp = self.client.post(self.url('proker_pelaksanaan_catat'), self.data_catat())
        self.assertEqual(resp.status_code, 403)


class AksesTests(Dasar):
    def setUp(self):
        super().setUp()
        self.p = self.pelaksanaan()
        self.p_b = self.pelaksanaan(self.keg_b)
        self.ind = self.indikator('V64-1')
        self.ind_b = self.indikator('V64-2', self.prog_b)
        self.rtl = RencanaTindakLanjut.objects.create(
            program=self.prog_a, pemicu='MANUAL', tahun=2027, rtl_capa='Rencana A')
        self.rtl_b = RencanaTindakLanjut.objects.create(
            program=self.prog_b, pemicu='MANUAL', tahun=2027, rtl_capa='Rencana B')

    def permintaan(self):
        return [
            (self.url('proker_pelaksanaan_catat'), self.data_catat(bulan=4, tanggal='2027-04-01')),
            (self.url('proker_pelaksanaan_bukti', None, self.p.pk), {'jenis': 'UNDANGAN'}),
            (self.url('proker_rapat_catat'),
             {'jenis': 'BULANAN', 'periode': 3, 'tanggal': '2027-04-02'}),
            (self.url('proker_rtl_buat'), {'pemicu': 'MANUAL', **self.data_rtl()}),
            (self.url('proker_rtl_ubah', None, self.rtl.pk), self.data_rtl()),
        ]

    def tak_berubah(self):
        self.assertEqual(PelaksanaanKegiatan.objects.count(), 2)
        self.assertFalse(RapatMonev.objects.exists())
        self.assertFalse(BuktiProker.objects.exists())
        self.assertEqual(
            sorted(RencanaTindakLanjut.objects.values_list('rtl_capa', flat=True)),
            ['Rencana A', 'Rencana B'])

    def test_pelaksanaan_rtl_bukti_unit_lain_403(self):
        self.client.force_login(self.kepala_b)
        for url, data in self.permintaan():
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, data).status_code, 403)
        for nama in ('proker_program_layar', 'proker_monev'):
            self.assertEqual(self.client.get(self.url(nama)).status_code, 403)
        self.tak_berubah()

    def test_id_anak_program_lain_404(self):
        insiden_b = InsidenKeselamatan.objects.create(
            unit=self.unit_b, tanggal_kejadian=dt.date(2027, 1, 2), jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='x', deskripsi_kejadian='x',
            grading='MERAH')
        for url, data in (
                (self.url('proker_pelaksanaan_catat'), self.data_catat(kegiatan=self.keg_b.pk)),
                (self.url('proker_pelaksanaan_catat'), self.data_catat(kegiatan='x')),
                (self.url('proker_pelaksanaan_bukti', None, self.p_b.pk), {'jenis': 'UNDANGAN'}),
                (self.url('proker_rtl_ubah', None, self.rtl_b.pk), self.data_rtl()),
                (self.url('proker_rtl_buat'),
                 {'pemicu': 'MERAH_2_BULAN', 'indikator': self.ind_b.pk, 'tahun': 2027,
                  'bulan': 2}),
                (self.url('proker_rtl_buat'),
                 {'pemicu': 'INSIDEN_KUNING_MERAH', 'insiden': insiden_b.pk}),
                (self.url('proker_rtl_buat'),
                 {'pemicu': 'MANUAL', 'indikator': self.ind_b.pk, **self.data_rtl()})):
            with self.subTest(url=url, data=data):
                self.assertEqual(self.client.post(url, data).status_code, 404)
        self.tak_berubah()

    def test_pencatat_tanpa_hak_403(self):
        self.client.force_login(self.staf_a)
        for url, data in self.permintaan():
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, data).status_code, 403)
        self.tak_berubah()
        BuktiProker.objects.create(jenis='UNDANGAN', nama='u.pdf', pelaksanaan=self.p)
        isi8, isi9 = self.isi_tahap(8), self.isi_tahap(9)
        for isi in (isi8, isi9):
            for tag in ('<form', '<input', '<select', '<textarea', '<button'):
                self.assertNotIn(tag, isi)
        self.assertIn('u.pdf', isi8)
        self.assertIn('Rencana A', isi9)


class Tahap9Tests(Dasar):
    def buat_merah(self, **isi):
        ind = self.indikator('V64-M', **isi)
        self.merah(ind)
        return ind

    def test_get_monev_tidak_membuat_rtl(self):
        ind = self.buat_merah()
        for _ in range(3):
            resp = self.client.get(self.url('proker_monev'), follow=True)
            self.assertEqual(resp.redirect_chain[0][0],
                             self.url('proker_program_layar') + '?tahap=9')
            self.assertIn('Wajib RTL', resp.content.decode())
        self.assertFalse(RencanaTindakLanjut.objects.exists())
        data = {'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 2027, 'bulan': 2}
        for _ in range(2):
            resp = self.client.post(self.url('proker_rtl_buat'), data)
        rtl = RencanaTindakLanjut.objects.get()
        self.assertEqual(
            resp.url,
            self.url('proker_program_layar') + f'?tahap=9&rtl={rtl.pk}#rtl-{rtl.pk}')
        isi = self.isi_tahap(9)
        self.assertIn('Belum lengkap', isi)
        self.assertIn(f'id="rtl-{rtl.pk}"', isi)

    def test_insiden_merah_dapat_dibuatkan_rtl(self):
        insiden = InsidenKeselamatan.objects.create(
            unit=self.unit_a, tanggal_kejadian=dt.date(2027, 1, 2), jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='Ruang rawat', deskripsi_kejadian='x',
            grading='MERAH')
        self.assertIn('Insiden KTD di Ruang rawat', self.isi_tahap(9))
        self.client.post(self.url('proker_rtl_buat'), {
            'pemicu': 'INSIDEN_KUNING_MERAH', 'insiden': insiden.pk})
        rtl = RencanaTindakLanjut.objects.get()
        self.assertEqual((rtl.insiden_id, rtl.tahun, rtl.bulan), (insiden.pk, 2027, 1))
        self.assertIn(f'#rtl-{rtl.pk}"', self.isi_tahap(9))

    def test_rtl_buat_ditolak_menjadi_pesan(self):
        ind = self.indikator('V64-H')
        for data in ({'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 2027, 'bulan': 2},
                     {'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 'x', 'bulan': 'y'},
                     {'pemicu': 'LAIN'}):
            resp = self.client.post(self.url('proker_rtl_buat'), data)
            self.assertEqual(resp.status_code, 302)
            self.assertTrue(self.pesan(resp))
        self.assertFalse(RencanaTindakLanjut.objects.exists())

    def test_dari_penolakan_ajukan_sampai_rtl_lengkap_pada_draf(self):
        ind = self.buat_merah()
        MasalahUnit.objects.create(program=self.prog_a, judul='Masalah uji')
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        ajukan = self.url('proker_program_aksi')
        resp = self.client.post(ajukan, {'aksi': 'AJUKAN'}, follow=True)
        tautan = self.url('proker_program_layar') + '?tahap=9#wajib-rtl'
        self.assertIn(f'href="{tautan}"', resp.content.decode())
        self.assertIn('Belum dibuat', self.isi_tahap(9))
        self.client.post(self.url('proker_rtl_buat'), {
            'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 2027, 'bulan': 2})
        rtl = RencanaTindakLanjut.objects.get()

        resp = self.client.post(self.url('proker_rtl_ubah', None, rtl.pk), self.data_rtl(
            waktu_selesai='31/31/2027', rtl_capa='Ketikan bertahan'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        for teks in ('Ketikan bertahan', 'Jadwal tidak disepakati', 'data-url-layar='):
            self.assertIn(teks, html)
        rtl.refresh_from_db()
        self.assertEqual((rtl.rtl_capa, rtl.akar_masalah), ('', []))

        resp = self.client.post(self.url('proker_rtl_ubah', None, rtl.pk), self.data_rtl(
            waktu_selesai='2027-06-30', pj='Ns.\x00 Uji'))
        self.assertEqual(resp.status_code, 302)
        rtl.refresh_from_db()
        self.assertEqual(rtl.akar_masalah, ['Belum ada pengingat', 'Jadwal tidak disepakati'])
        self.assertEqual((rtl.pj, rtl.status, rtl.waktu_selesai),
                         ('Ns. Uji', 'PROSES', dt.date(2027, 6, 30)))
        self.assertIn('>Lengkap<', self.isi_tahap(9))
        self.client.post(ajukan, {'aksi': 'AJUKAN'})
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.status, 'DIAJUKAN')

    def test_rtl_manual_kirim_ulang_identik_tidak_ganda(self):
        ind = self.indikator('V64-N')
        data = {'pemicu': 'MANUAL', 'indikator': ind.pk, 'bulan': '3', **self.data_rtl()}
        for _ in range(2):
            self.assertEqual(
                self.client.post(self.url('proker_rtl_buat'), data).status_code, 302)
        self.assertEqual(RencanaTindakLanjut.objects.count(), 1)
        self.client.post(self.url('proker_rtl_buat'), {**data, 'rtl_capa': 'Rencana lain'})
        self.assertEqual(RencanaTindakLanjut.objects.count(), 2)
        resp = self.client.post(self.url('proker_rtl_buat'), {
            **data, 'rtl_capa': '', 'pj': 'Ketikan PJ'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('value="Ketikan PJ"', resp.content.decode())
        self.assertEqual(RencanaTindakLanjut.objects.count(), 2)

    def test_lampu_dengan_teks_persen(self):
        ind = self.indikator('V64-L')
        self.catat(ind, 1, 105)
        self.catat(ind, 2, 8499, 10000)
        self.catat(ind, 3, 9999, 10000)
        self.catat(ind, 4, 70)
        ValidasiDataIndikator.objects.create(
            indikator=ind, tahun=2027, bulan=4, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')
        isi = self.isi_tahap(9)

        def sel(kunci):
            cocok = re.search(rf'<td data-sel="{ind.pk}-{kunci}">(.*?)</td>', isi, re.S)
            return self.teks(cocok.group(1))

        self.assertIn('Hijau 105%', sel('B1'))
        self.assertIn('pmkp-lampu-hijau', isi)
        self.assertIn('Merah 84,9%', sel('B2'))
        self.assertIn('Kuning 99,9%', sel('B3'))
        self.assertIn('Dikunci untuk koreksi', sel('B4'))
        self.assertIn('Tanpa data', sel('B5'))
        self.assertIn('Bulan berjalan', sel('B5'))
        self.assertIn('Belum berjalan', sel('B6'))
        self.assertIn('Tanpa Apr (dikunci)', sel('TW2'))
        self.assertIn('Periode berjalan', sel('TAHUN'))

    def test_roll_up_tampil_di_program_l3(self):
        ind = self.indikator('V64-R')
        self.catat(ind, 1, 100)
        self.client.force_login(self.kepala_irin)
        isi = self.isi_tahap(9, self.prog_irin)
        self.assertIn('data-rollup', isi)
        self.assertRegex(isi, r'Hijau</t[hd]>\s*<td[^>]*>1</td>')
        self.assertIn('Program tanpa data', isi)
        self.client.force_login(self.kepala_a)
        self.assertNotIn('data-rollup', self.isi_tahap(9))


class KueriTests(Dasar):
    def jumlah(self, tahap, program=None):
        self.html(tahap, program)  # pemanasan cache
        with CaptureQueriesContext(connection) as konteks:
            self.html(tahap, program)
        return len(konteks)

    def test_tahap_8_kueri_tetap(self):
        def tambah(bulan):
            keg = KegiatanProker.objects.create(
                program=self.prog_a, rincian=f'K{bulan}', jadwal_bulan=[1, 2, bulan])
            for b in (1, bulan):
                p = self.pelaksanaan(keg, b)
                BuktiProker.objects.create(jenis='UNDANGAN', nama='u.pdf', pelaksanaan=p)
            rapat = RapatMonev.objects.create(
                program=self.prog_a, jenis='BULANAN', tahun=2027, bulan=bulan,
                tanggal=dt.date(2027, 5, 1))
            BuktiProker.objects.create(jenis='NOTULEN', nama='n.pdf', rapat=rapat)

        tambah(3)
        sebelum = self.jumlah(8)
        tambah(4)
        tambah(5)
        self.assertEqual(self.jumlah(8), sebelum)

    def test_tahap_9_kueri_tetap(self):
        def tambah(kode, unit):
            ind = self.indikator(kode)
            self.merah(ind)
            self.client.post(self.url('proker_rtl_buat'), {
                'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 2027, 'bulan': 2})
            anak = make_unit(unit, unit, level=4, jenjang_proker=4, induk_proker=self.unit_a)
            program = buat_program(anak, 2027, self.admin)
            self.catat(self.indikator(f'{kode}-A', program), 1, 100)

        tambah('Q1', 'V64-C1')
        sebelum = self.jumlah(9)
        tambah('Q2', 'V64-C2')
        tambah('Q3', 'V64-C3')
        self.assertEqual(self.jumlah(9), sebelum)
