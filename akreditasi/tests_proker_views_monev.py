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

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    BuktiProker, ItemRAB, KegiatanProker, MasalahUnit, PelaksanaanKegiatan, PenugasanPMKP,
    ProgramIndikator, ProgramKerja, RapatMonev, RencanaTindakLanjut, ValidasiDataIndikator,
)
from akreditasi.proker_services import evaluasi, pelaksanaan as layanan
from akreditasi.proker_services import rtl as layanan_rtl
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

    def isi_tahap(self, tahap, program=None, **params):
        """HTML isi tahap saja: tanpa panel kiri, Zona 1, dan bilah aksi."""
        html = self.html(tahap, program, **params)
        awal = html.index('pmkp-isi-tahap')
        return html[awal:html.index('data-zona="3"')]

    def sel(self, bulan, keg=None):
        """Alamat satu sel matriks Tahap 8."""
        keg = keg or self.keg_a
        return (self.url('proker_program_layar', keg.program)
                + f'?tahap=8&kegiatan={keg.pk}&bulan={bulan}#catat')

    def buka_sel(self, bulan, keg=None):
        keg = keg or self.keg_a
        return self.isi_tahap(8, keg.program, kegiatan=keg.pk, bulan=bulan)

    def sidik(self, html, penanda):
        """Isian tersembunyi ``sidik`` pada formulir sesudah ``penanda``."""
        cocok = re.search(r'name="sidik"(?: value="([^"]*)")?', html.split(penanda)[1])
        return cocok.group(1) or ''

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
        self.assertRedirects(resp, self.sel(2), fetch_redirect_response=False)
        p = PelaksanaanKegiatan.objects.get()
        self.assertEqual((int(p.realisasi_biaya), p.catatan), (1500000, 'Lancar'))
        isi = self.buka_sel(2)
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
        self.assertRedirects(resp, self.sel(2), fetch_redirect_response=False)
        bukti = BuktiProker.objects.get(pelaksanaan=p)
        isi = self.buka_sel(2)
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

    def test_matriks_status_berteks_dan_satu_formulir(self):
        lain = KegiatanProker.objects.create(
            program=self.prog_a, rincian='Kegiatan kedua', jadwal_bulan=[1, 3], urutan=2)
        p = self.pelaksanaan(bulan=2)  # dicatat 10 Mei: terlambat
        for jenis in ('UNDANGAN', 'ABSENSI', 'MATERI', 'NOTULEN'):
            BuktiProker.objects.create(jenis=jenis, nama=f'{jenis}.pdf', pelaksanaan=p)
        tepat = self.pelaksanaan(bulan=4)
        PelaksanaanKegiatan.objects.filter(pk=tepat.pk).update(
            waktu=timezone.make_aware(dt.datetime(2027, 5, 1, 8)))
        self.pelaksanaan(lain, 1, status='TIDAK_DILAKUKAN', alasan='Libur')
        isi = self.isi_tahap(8)

        def sel(keg, bulan):
            cocok = re.search(rf'<td data-sel="{keg.pk}-{bulan}">(.*?)</td>', isi, re.S)
            return self.teks(cocok.group(1))

        self.assertEqual(sel(self.keg_a, 2), 'Terlambat UANG lengkap')
        self.assertEqual(sel(self.keg_a, 4), 'Dilakukan UANG belum lengkap')
        self.assertEqual(sel(self.keg_a, 12), 'Belum waktunya')
        self.assertEqual(sel(self.keg_a, 1), '')
        self.assertEqual(sel(lain, 1), 'Tidak dilakukan')
        self.assertEqual(sel(lain, 3), 'Belum dicatat')
        self.assertIn(f'href="{self.sel(2).replace("&", "&amp;")}"', isi)
        # Pilihan bawaan: bulan terlewat paling awal yang belum dicatat.
        self.assertEqual(re.findall(r'data-catat="([^"]+)"', isi), [f'{lain.pk}-3'])
        self.assertEqual(isi.count('data-form-pelaksanaan'), 1)
        self.assertNotIn('data-form-unggah="pelaksanaan"', isi)

    def test_pilihan_tidak_sah_kembali_ke_bawaan(self):
        bawaan = [f'{self.keg_a.pk}-2']
        for kegiatan, bulan in ((self.keg_b.pk, 2), ('x', 2), (self.keg_a.pk, 13),
                                (self.keg_a.pk, 3), (self.keg_a.pk, 'y'), ('9' * 30, 2)):
            with self.subTest(kegiatan=kegiatan, bulan=bulan):
                isi = self.isi_tahap(8, kegiatan=kegiatan, bulan=bulan)
                self.assertEqual(re.findall(r'data-catat="([^"]+)"', isi), bawaan)
                self.assertNotIn('Kegiatan unit B', isi)

    def test_tanpa_bulan_terlewat_berpesan(self):
        for bulan in (2, 4):
            self.pelaksanaan(bulan=bulan)
        isi = self.isi_tahap(8)
        self.assertIn('Tidak ada bulan terlewat yang belum dicatat', isi)
        self.assertNotIn('data-form-pelaksanaan', isi)

    def test_bulan_ditolak_berpesan_dan_isian_bertahan(self):
        url = self.url('proker_pelaksanaan_catat')
        resp = self.client.post(url, self.data_catat(bulan=12, catatan='Jangan hilang'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('Bulan ini belum dimulai.', self.pesan(resp))
        self.assertIn('Jangan hilang', html)
        self.assertIn(f'data-catat="{self.keg_a.pk}-12"', html)
        resp = self.client.post(url, self.data_catat(bulan=3))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Bulan ini tidak ada dalam jadwal kegiatan.', self.pesan(resp))
        self.assertFalse(PelaksanaanKegiatan.objects.exists())

    def test_formulir_unggah_video_hanya_pelaksanaan(self):
        self.pelaksanaan()
        RapatMonev.objects.create(
            program=self.prog_a, jenis='BULANAN', tahun=2027, bulan=3, tanggal=dt.date(2027, 4, 2))
        isi = self.buka_sel(2)
        form = {p: re.search(rf'<form[^>]*data-form-unggah="{p}"[^>]*>', isi).group(0)
                for p in ('pelaksanaan', 'rapat')}
        self.assertIn('data-batas-video="52428800"', form['pelaksanaan'])
        self.assertNotIn('data-batas-video', form['rapat'])

    def test_tidak_dilakukan_tanpa_unggah_bukti_lama_tetap(self):
        p = self.pelaksanaan(status='TIDAK_DILAKUKAN', alasan='Libur bersama')
        bukti = BuktiProker.objects.create(jenis='UNDANGAN', nama='lama.pdf', pelaksanaan=p)
        isi = self.buka_sel(2)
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

    def test_revisi_dibuka_saat_formulir_terbuka_dijelaskan(self):
        p = self.pelaksanaan()
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF', revisi=1)
        for url, data, tujuan in (
                (self.url('proker_pelaksanaan_catat'), self.data_catat(), self.sel(2)),
                (self.url('proker_rapat_catat'),
                 {'jenis': 'BULANAN', 'periode': 3, 'tanggal': '2027-04-02'},
                 self.url('proker_program_layar') + '?tahap=8#rapat'),
                (self.url('proker_pelaksanaan_bukti', None, p.pk), {'jenis': 'UNDANGAN'},
                 self.sel(2)),
                (self.url('proker_bukti_unggah'),
                 {'pemilik': 'pelaksanaan', 'pemilik_id': p.pk, 'jenis': 'UNDANGAN'},
                 self.url('proker_program_layar') + '?tahap=8')):
            with self.subTest(url=url):
                resp = self.client.post(url, data)
                self.assertRedirects(resp, tujuan, fetch_redirect_response=False)
                self.assertIn('dibuka untuk revisi', self.pesan(resp))
        # Unggah langsung dari skrip menampilkan penjelasan yang sama.
        for nama in ('proker_unggah_tiket', 'proker_unggah_selesai'):
            resp = self.client.post(self.url(nama), {
                'pemilik': 'pelaksanaan', 'pemilik_id': p.pk, 'jenis': 'UNDANGAN',
                'nama': 'a.pdf', 'ukuran': 9})
            self.assertEqual(resp.status_code, 403)
            self.assertIn('dibuka untuk revisi', resp.json()['error'])
        self.assertFalse(BuktiProker.objects.exists())
        self.assertFalse(RapatMonev.objects.exists())
        for user in (self.kepala_b, self.staf_a):
            self.client.force_login(user)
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
        isi8, isi9 = self.buka_sel(2), self.isi_tahap(9)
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
        self.assertIn(f'Insiden KTD #{insiden.pk}, Bangsal A, 2 Januari 2027', self.isi_tahap(9))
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

        sidik = self.sidik(self.isi_tahap(9, rtl=rtl.pk), f'data-isi-rtl="{rtl.pk}"')
        resp = self.client.post(self.url('proker_rtl_ubah', None, rtl.pk), self.data_rtl(
            waktu_selesai='31/31/2027', rtl_capa='Ketikan bertahan', sidik=sidik))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        for teks in ('Ketikan bertahan', 'Jadwal tidak disepakati', 'data-url-layar='):
            self.assertIn(teks, html)
        rtl.refresh_from_db()
        self.assertEqual((rtl.rtl_capa, rtl.akar_masalah), ('', []))

        resp = self.client.post(self.url('proker_rtl_ubah', None, rtl.pk), self.data_rtl(
            waktu_selesai='2027-06-30', pj='Ns.\x00 Uji', sidik=sidik))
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


class TimpaTests(Dasar):
    """Dua orang mengubah isi yang sama: simpan kedua ditolak, isiannya bertahan."""

    PESAN = 'baru saja diubah oleh v64_irin'

    def orang_kedua(self):
        """Penulis kedua yang berhak pada unit A."""
        PenugasanPMKP.objects.get_or_create(
            user=self.kepala_irin, unit=self.unit_a, peran='PJ_PMKP_UNIT',
            defaults={'mulai': dt.date(2027, 1, 1)})
        return self.kepala_irin

    def test_rtl_yang_sudah_berubah_ditolak(self):
        rtl = RencanaTindakLanjut.objects.create(
            program=self.prog_a, pemicu='MANUAL', tahun=2027, rtl_capa='Awal')
        url = self.url('proker_rtl_ubah', None, rtl.pk)
        penanda = f'data-isi-rtl="{rtl.pk}"'
        sidik = self.sidik(self.isi_tahap(9, rtl=rtl.pk), penanda)
        layanan_rtl.ubah_rtl(
            self.prog_a, rtl.pk,
            {'akar_masalah': [], 'rtl_capa': 'Milik orang lain', 'waktu_selesai': None,
             'pj': '', 'status': 'TERBUKA'},
            self.orang_kedua())
        data = self.data_rtl(rtl_capa='Isian saya', sidik=sidik)
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.PESAN, self.pesan(resp))
        self.assertIn('isian Anda masih ada di bawah', self.pesan(resp))
        self.assertEqual(resp.content.decode().count(self.PESAN), 1)  # V7
        self.assertIn('Isian saya', resp.content.decode())
        # Kirim ulang tanpa memuat ulang tetap ditolak.
        self.assertEqual(self.sidik(resp.content.decode(), penanda), sidik)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        rtl.refresh_from_db()
        self.assertEqual(rtl.rtl_capa, 'Milik orang lain')
        log = AuditLog.objects.filter(model_name='RencanaTindakLanjut').latest('pk')
        self.assertIn('Awal -> Milik orang lain', log.detail)
        baru = self.sidik(self.isi_tahap(9, rtl=rtl.pk), penanda)
        for _ in range(2):  # klik ganda dengan isi sama diterima
            self.assertEqual(self.client.post(url, {**data, 'sidik': baru}).status_code, 302)
        rtl.refresh_from_db()
        self.assertEqual(rtl.rtl_capa, 'Isian saya')

    def test_koreksi_dengan_sidik_terbaru_diterima(self):
        url = self.url('proker_pelaksanaan_catat')
        self.client.post(url, self.data_catat(sidik='', realisasi_biaya='1.500.000'))
        sidik = self.sidik(self.buka_sel(2), 'data-form-pelaksanaan')
        resp = self.client.post(url, self.data_catat(catatan='Koreksi', sidik=sidik))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(PelaksanaanKegiatan.objects.get().catatan, 'Koreksi')
        url = self.url('proker_rapat_catat')
        data = {'jenis': 'BULANAN', 'periode': 3, 'tanggal': '2027-04-02',
                'ringkasan': 'Awal', 'keputusan': 'Lanjut'}
        self.client.post(url, {**data, 'sidik': ''})
        rapat = RapatMonev.objects.get()
        sidik = self.sidik(self.isi_tahap(8), f'data-ubah-rapat="{rapat.pk}"')
        resp = self.client.post(
            url, {**data, 'ringkasan': 'Koreksi', 'asal': rapat.pk, 'sidik': sidik})
        self.assertEqual(resp.status_code, 302)
        rapat.refresh_from_db()
        self.assertEqual(rapat.ringkasan, 'Koreksi')

    def test_pelaksanaan_yang_sudah_berubah_ditolak(self):
        url = self.url('proker_pelaksanaan_catat')
        for keterangan in ('belum ada saat dimuat', 'koreksi'):
            with self.subTest(keterangan):
                sidik = self.sidik(self.buka_sel(2), 'data-form-pelaksanaan')
                layanan.catat_pelaksanaan(
                    self.keg_a, 2, 'DILAKUKAN', self.orang_kedua(),
                    tanggal=dt.date(2027, 2, 1), catatan=f'Orang lain ({keterangan})')
                resp = self.client.post(url, self.data_catat(catatan='Isian saya', sidik=sidik))
                self.assertEqual(resp.status_code, 200)
                self.assertIn(self.PESAN, self.pesan(resp))
                self.assertIn('Isian saya', resp.content.decode())
                self.assertEqual(PelaksanaanKegiatan.objects.get().catatan,
                                 f'Orang lain ({keterangan})')

    def test_rapat_yang_sudah_berubah_ditolak(self):
        def orang_lain(ringkasan):
            layanan.catat_rapat(
                self.prog_a, 'BULANAN', 2027, 3, dt.date(2027, 4, 2), ringkasan, '',
                self.orang_kedua())

        url = self.url('proker_rapat_catat')
        data = {'jenis': 'BULANAN', 'periode': 3, 'tanggal': '2027-04-02',
                'ringkasan': 'Isian saya', 'keputusan': ''}
        orang_lain('Rapat baru orang lain')
        resp = self.client.post(url, {**data, 'sidik': ''})  # formulir rapat baru
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.PESAN, self.pesan(resp))
        rapat = RapatMonev.objects.get()
        sidik = self.sidik(self.isi_tahap(8), f'data-ubah-rapat="{rapat.pk}"')
        orang_lain('Koreksi orang lain')
        resp = self.client.post(url, {**data, 'asal': rapat.pk, 'sidik': sidik})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.PESAN, self.pesan(resp))
        self.assertIn('Isian saya', resp.content.decode())
        rapat.refresh_from_db()
        self.assertEqual(rapat.ringkasan, 'Koreksi orang lain')


class WajibDanRevisiTests(Dasar):
    def test_daftar_wajib_menyebut_rtl_id(self):
        ind = self.indikator('V64-W')
        self.merah(ind)
        self.assertEqual([w['rtl_id'] for w in evaluasi.daftar_wajib_rtl(self.prog_a)], [None])
        rtl, _ = evaluasi.buat_rtl(
            self.prog_a, 'MERAH_2_BULAN', indikator=ind, tahun=2027, bulan=2,
            user=self.kepala_a)
        self.assertEqual([w['rtl_id'] for w in evaluasi.daftar_wajib_rtl(self.prog_a)], [rtl.pk])

    def test_program_direvisi_diajukan_ulang_setelah_rtl_diisi(self):
        rs = make_unit('V64-RS', 'RS Uji', level=1, jenjang_proker=1)
        direktur = make_user('v64_dir', 'KEPALA_UNIT', unit=rs)
        MasalahUnit.objects.create(program=self.prog_a, judul='Masalah uji')
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        self.client.force_login(direktur)
        aksi = self.url('proker_program_aksi')
        self.client.post(aksi, {'aksi': 'BUKA_REVISI', 'catatan': 'Revisi tengah tahun uji'})
        self.client.force_login(self.kepala_a)
        ind = self.indikator('V64-V')
        self.merah(ind)
        resp = self.client.post(aksi, {'aksi': 'AJUKAN'})
        self.assertIn('RTL belum dibuat', self.pesan(resp))
        self.client.post(self.url('proker_rtl_buat'), {
            'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 2027, 'bulan': 2})
        rtl = RencanaTindakLanjut.objects.get()
        sidik = self.sidik(self.isi_tahap(9, rtl=rtl.pk), f'data-isi-rtl="{rtl.pk}"')
        self.client.post(self.url('proker_rtl_ubah', None, rtl.pk), self.data_rtl(sidik=sidik))
        self.client.post(aksi, {'aksi': 'AJUKAN'})
        self.prog_a.refresh_from_db()
        self.assertEqual((self.prog_a.revisi, self.prog_a.status), (1, 'DIAJUKAN'))


class UkuranTests(Dasar):
    """Satu respons lewat Vercel paling besar 4,5 MB."""

    def buka(self, tahap):
        self.html(tahap)  # pemanasan cache
        with CaptureQueriesContext(connection) as konteks:
            html = self.html(tahap)
        return len(html.encode()), len(konteks)

    def kegiatan(self, dari, sampai):
        return [KegiatanProker.objects.create(
            program=self.prog_a, urutan=n, jadwal_bulan=list(range(1, 13)),
            rincian=f'Kegiatan peningkatan mutu dan keselamatan pasien nomor {n}')
            for n in range(dari, sampai + 1)]

    def terisi(self, kegiatan):
        PelaksanaanKegiatan.objects.bulk_create([
            PelaksanaanKegiatan(kegiatan=k, bulan=b, status='DILAKUKAN',
                                tanggal=dt.date(2027, b, 15))
            for k in kegiatan for b in range(1, 13)])
        BuktiProker.objects.bulk_create([
            BuktiProker(jenis=j, nama=f'{j.lower()} kegiatan mutu.pdf', pelaksanaan=p)
            for p in PelaksanaanKegiatan.objects.filter(kegiatan__in=kegiatan)
            for j in ('UNDANGAN', 'ABSENSI', 'MATERI', 'NOTULEN')])

    def test_tahap_8_penuh_di_bawah_1_mb_dan_kueri_tetap(self):
        KegiatanProker.objects.filter(pk=self.keg_a.pk).delete()
        self.terisi(self.kegiatan(1, 5))
        _, kueri_lima = self.buka(8)
        self.terisi(self.kegiatan(6, 60))
        ukuran, kueri = self.buka(8)
        self.assertEqual(PelaksanaanKegiatan.objects.count(), 720)
        self.assertLess(ukuran, 1_000_000)
        self.assertEqual(kueri, kueri_lima)

    def test_tahap_7_penuh_di_bawah_2_mb(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        kegiatan = self.kegiatan(2, 60)
        ItemRAB.objects.bulk_create([
            ItemRAB(kegiatan=kegiatan[n % 59], uraian=f'Konsumsi peserta {n}', satuan='kotak',
                    volume=10, harga_satuan=25000) for n in range(200)])
        for n in range(30):
            self.indikator(f'V64-U{n:02d}')
        self.assertLess(self.buka(7)[0], 2_000_000)

    def test_tahap_9_penuh_di_bawah_2_mb(self):
        indikator = [self.indikator(f'V64-U{n:02d}') for n in range(30)]
        CatatanIndikator.objects.bulk_create([
            CatatanIndikator(indikator=i, tahun=2027, bulan=b, nilai_numerator=90,
                             nilai_denominator=100) for i in indikator for b in range(1, 13)])

        def rtl(dari, sampai):
            return RencanaTindakLanjut.objects.bulk_create([
                RencanaTindakLanjut(
                    program=self.prog_a, pemicu='MANUAL', tahun=2027, indikator=indikator[n % 30],
                    akar_masalah=['Pengingat belum ada ' * 25] * 5, pj='Ns. Uji',
                    rtl_capa='Pasang pengingat harian di ruang perawat. ' * 100)
                for n in range(dari, sampai)])

        satu = rtl(0, 30)[0]
        self.client.get(self.url('proker_program_layar'), {'tahap': 9})  # pemanasan cache

        def ukur():
            with CaptureQueriesContext(connection) as konteks:
                html = self.html(9, rtl=satu.pk)
            return html, len(konteks)

        _, kueri_30 = ukur()
        rtl(30, 300)
        html, kueri_300 = ukur()
        self.assertEqual(html.count('data-form-rtl '), 1)
        self.assertEqual(html.count('data-rtl="'), 300)
        self.assertLess(len(html.encode()), 2_000_000)
        self.assertEqual(kueri_300, kueri_30)

    def test_formulir_hanya_untuk_rtl_yang_dipilih(self):  # V4
        a, b = (RencanaTindakLanjut.objects.create(
            program=self.prog_a, pemicu='MANUAL', tahun=2027, rtl_capa=isi) for isi in ('A', 'B'))
        asing = RencanaTindakLanjut.objects.create(
            program=self.prog_b, pemicu='MANUAL', tahun=2027, rtl_capa='Unit lain')
        for params in ({}, {'rtl': 'abc'}, {'rtl': asing.pk}):
            with self.subTest(params=params):
                html = self.isi_tahap(9, **params)
                self.assertNotIn('data-form-rtl ', html)
                self.assertNotIn('Unit lain', html)
                for r in (a, b):
                    self.assertIn(f'?tahap=9&amp;rtl={r.pk}#rtl-{r.pk}', html)
                self.assertIn('Isi atau ubah RTL', html)
        html = self.isi_tahap(9, rtl=b.pk)
        self.assertEqual(html.count('data-form-rtl '), 1)
        self.assertIn(f'data-isi-rtl="{b.pk}" open', html)
        sidik = self.sidik(self.isi_tahap(9, rtl=a.pk), f'data-isi-rtl="{a.pk}"')
        resp = self.client.post(
            self.url('proker_rtl_ubah', None, a.pk), self.data_rtl(sidik=sidik))
        self.assertRedirects(
            resp, self.url('proker_program_layar') + f'?tahap=9&rtl={a.pk}#rtl-{a.pk}',
            fetch_redirect_response=False)


class SebutanInsidenTests(Dasar):
    """V2: lokasi insiden berupa teks bebas, jadi tidak tampil di Tahap 9 maupun AuditLog."""

    LOKASI = 'Kamar Tn. Rahasia'

    def test_lokasi_tidak_tampil(self):
        insiden = InsidenKeselamatan.objects.create(
            unit=self.unit_a, tanggal_kejadian=dt.date(2027, 5, 2), jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian=self.LOKASI, deskripsi_kejadian='x',
            grading='MERAH')
        sebutan = f'Insiden KTD #{insiden.pk}, Bangsal A, 2 Mei 2027'
        html = self.html(9)
        self.assertNotIn(self.LOKASI, html)
        self.assertIn(sebutan, html)
        self.client.post(self.url('proker_rtl_buat'), {
            'pemicu': 'INSIDEN_KUNING_MERAH', 'insiden': insiden.pk})
        rtl = RencanaTindakLanjut.objects.get()
        sidik = self.sidik(self.isi_tahap(9, rtl=rtl.pk), f'data-isi-rtl="{rtl.pk}"')
        resp = self.client.post(
            self.url('proker_rtl_ubah', None, rtl.pk), self.data_rtl(sidik=sidik))
        self.assertEqual(resp.status_code, 302)
        for params in ({}, {'rtl': rtl.pk}):
            html = self.isi_tahap(9, **params)
            self.assertNotIn(self.LOKASI, html)
            self.assertEqual(html.count(sebutan), 2)  # Wajib RTL dan daftar RTL
        log = AuditLog.objects.filter(model_name='RencanaTindakLanjut')
        self.assertEqual(log.count(), 2)
        for baris in log:
            self.assertNotIn(self.LOKASI, f'{baris.object_repr} {baris.detail}')


class CapaianBesarTests(Dasar):
    def test_capaian_seratus_juta_dapat_dibuatkan_rtl(self):  # V3
        ind = self.indikator('V64-BESAR')
        ind.arah_target = 'MAX'
        ind.save(update_fields=['arah_target'])
        for bulan in (1, 2):
            self.catat(ind, bulan, 1_000_000, d=1)
        resp = self.client.post(self.url('proker_rtl_buat'), {
            'pemicu': 'MERAH_2_BULAN', 'indikator': ind.pk, 'tahun': 2027, 'bulan': 2})
        self.assertEqual(resp.status_code, 302)
        rtl = RencanaTindakLanjut.objects.get()
        self.assertEqual(rtl.capaian, 100_000_000)
        rtl.full_clean()
        self.assertIn('100000000 dari target 100', self.teks(self.isi_tahap(9, rtl=rtl.pk)))
