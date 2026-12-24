"""Tes laporan kegiatan PDF per pelaksanaan (Tahap 8, Task 6.5)."""
import datetime as dt
from unittest import mock

from django.urls import reverse

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    BuktiProker, KegiatanProker, PelaksanaanKegiatan, ProgramKerja,
)
from akreditasi.proker_services.laporan_kegiatan_pdf import baris_laporan, laporan_kegiatan_pdf
from akreditasi.tests_proker_views_monev import Dasar


class Dasarnya(Dasar):
    def url_pdf(self, p):
        return reverse('akreditasi:proker_pelaksanaan_pdf', args=[p.pk])

    def bagian(self, p):
        return {judul: dict(baris) for judul, baris in baris_laporan(p)}

    def bukti(self, p, jenis, nama):
        return BuktiProker.objects.create(
            pelaksanaan=p, jenis=jenis, nama=nama, path=f'rahasia/{nama}',
            file_url=f'https://berkas.example/rahasia/{nama}')


class IsiTests(Dasarnya):
    def test_dilakukan_memuat_kegiatan_dan_bukti_uang(self):
        p = self.pelaksanaan(
            tanggal=dt.date(2027, 2, 15), realisasi_biaya=1500000, catatan='Lancar')
        self.bukti(p, 'UNDANGAN', 'undangan-1.pdf')
        self.bukti(p, 'UNDANGAN', 'undangan-2.pdf')
        self.bukti(p, 'NOTULEN', 'notulensi.pdf')
        self.bukti(p, 'LAPORAN', 'laporan.pdf')
        isi = self.bagian(p)
        self.assertEqual(isi['Kegiatan'], {
            'Kegiatan': 'Rapat mutu', 'Program': 'Rencana Kerja Unit 2027',
            'Nomor': self.prog_a.nomor, 'Unit': 'Bangsal A'})
        self.assertEqual(isi['Pelaksanaan'], {
            'Bulan': 'Februari 2027', 'Status': 'Dilakukan', 'Tanggal pelaksanaan': '15/02/2027',
            'Realisasi biaya': 'Rp 1.500.000', 'Catatan': 'Lancar'})
        uang = isi['Bukti UANG']
        self.assertEqual(list(uang), ['Undangan', 'Absensi', 'Materi', 'Notulensi'])
        self.assertEqual(uang['Undangan'].split('\n')[0], 'Ada')
        self.assertCountEqual(
            uang['Undangan'].split('\n')[1:], ['undangan-1.pdf', 'undangan-2.pdf'])
        self.assertEqual(uang['Absensi'], 'Belum')
        self.assertEqual(uang['Materi'], 'Belum')
        self.assertEqual(uang['Notulensi'], 'Ada\nnotulensi.pdf')
        self.assertEqual(isi['Bukti lain'], {'Laporan': 'laporan.pdf'})
        self.assertNotIn('rahasia', str(baris_laporan(p)))

    def test_pdf_tidak_dilakukan_memuat_alasan(self):
        p = self.pelaksanaan(status='TIDAK_DILAKUKAN', alasan='Ruang dipakai')
        self.bukti(p, 'ABSENSI', 'absensi-lama.pdf')
        isi = self.bagian(p)
        self.assertEqual(isi['Pelaksanaan'], {
            'Bulan': 'Februari 2027', 'Status': 'Tidak Dilakukan', 'Alasan': 'Ruang dipakai'})
        self.assertNotIn('Bukti UANG', isi)
        self.assertEqual(
            isi['Bukti (tidak dihitung karena kegiatan tidak dilakukan)'],
            {'Absensi': 'absensi-lama.pdf'})
        with mock.patch('reportlab.rl_config.pageCompression', 0):
            self.assertIn(b'Ruang dipakai', laporan_kegiatan_pdf(p))

    def test_teks_panjang_karakter_khusus_dan_tanpa_bukti(self):
        self.keg_a.rincian = 'Audit <A> & <b>tanpa tutup \u2265 \u0101 \U0001F600 \x0b ' * 300
        self.keg_a.save()
        p = self.pelaksanaan(tanggal=dt.date(2027, 2, 15), catatan=('x' * 4000 + '\n') * 5)
        self.assertEqual(self.bagian(p)['Bukti UANG']['Undangan'], 'Belum')
        self.assertTrue(laporan_kegiatan_pdf(p).startswith(b'%PDF'))
        for nomor in range(120):
            self.bukti(p, 'MATERI', f'{nomor} <&> \u7530 ' + 'n' * 230)
        self.bukti(p, 'LAINNYA', '<i> terakhir.pdf')
        with mock.patch('reportlab.rl_config.pageCompression', 0):
            self.assertIn(b'terakhir.pdf', laporan_kegiatan_pdf(p))


class LayarTests(Dasarnya):
    def test_pdf_header_dan_isi(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(nomor='PRG/\u00c9 "1"/2027')
        KegiatanProker.objects.filter(pk=self.keg_a.pk).update(urutan=3)
        p = self.pelaksanaan(tanggal=dt.date(2027, 2, 15))
        jumlah = (AuditLog.objects.count(), PelaksanaanKegiatan.objects.count())
        resp = self.client.get(self.url_pdf(p))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertTrue(resp.content.startswith(b'%PDF'))
        self.assertEqual(
            resp['Content-Disposition'],
            'inline; filename="Laporan-Kegiatan-PRG-1-2027-keg3-bulan02.pdf"')
        self.assertIn('no-store', resp['Cache-Control'])
        self.assertEqual(
            (AuditLog.objects.count(), PelaksanaanKegiatan.objects.count()), jumlah)
        self.assertEqual(self.client.post(self.url_pdf(p)).status_code, 405)

    def test_pdf_unit_lain_403(self):
        p = self.pelaksanaan()
        self.client.force_login(self.kepala_b)
        self.assertEqual(self.client.get(self.url_pdf(p)).status_code, 403)

    def test_pembaca_boleh_unduh_dan_id_asing_404(self):
        p = self.pelaksanaan()
        self.client.force_login(self.admin)  # membaca semua unit, tidak mencatat unit A
        self.assertEqual(self.client.get(self.url_pdf(p)).status_code, 200)
        self.assertEqual(self.client.get(self.url_pdf(PelaksanaanKegiatan(pk=999999))).status_code,
                         404)

    def test_tautan_di_sel_terpilih_juga_bagi_pembaca(self):
        p = self.pelaksanaan()
        for user in (self.kepala_a, self.admin):
            self.client.force_login(user)
            isi = self.buka_sel(2)
            self.assertIn(f'href="{self.url_pdf(p)}"', isi)
            self.assertIn('Unduh laporan kegiatan (PDF)', isi)
        self.assertNotIn('data-form-pelaksanaan', isi)  # admin memang hanya pembaca
        self.assertNotIn('Unduh laporan kegiatan', self.buka_sel(4))  # belum dicatat
