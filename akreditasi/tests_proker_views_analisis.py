"""Tes layar Tahap 3 (analisis, benchmarking) dan Tahap 10 (penilaian kinerja)."""
import datetime as dt
import os
import re
import time
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    BenchmarkIndikator, CapaianTahunanManual, KegiatanProker, MasalahUnit, PelaksanaanKegiatan, ProgramIndikator,
    ProgramKerja, RencanaTindakLanjut, ValidasiDataIndikator,
)
from akreditasi.proker_services.data_unit import segarkan_data_unit
from akreditasi.proker_services.program import buat_program
from akreditasi.proker_views import _konteks_insiden
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan
from akreditasi.tests_utils import make_unit, make_user

SEKARANG = timezone.make_aware(dt.datetime(2027, 5, 10, 9))
TULIS = ('INSERT', 'UPDATE', 'DELETE')


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.irin = make_unit('A74-IRIN', 'Instalasi Uji', level=3, jenjang_proker=3)
        cls.unit_a = make_unit(
            'A74-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=cls.irin)
        cls.unit_b = make_unit(
            'A74-B', 'Bangsal B', level=4, jenjang_proker=4, induk_proker=cls.irin)
        cls.admin = make_user('a74_admin', 'ADMIN_RS')
        cls.kepala_a = make_user('a74_a', 'KEPALA_UNIT', unit=cls.unit_a)
        cls.kepala_b = make_user('a74_b', 'KEPALA_UNIT', unit=cls.unit_b)
        cls.kepala_irin = make_user('a74_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.staf_a = make_user('a74_staf', 'STAF', unit=cls.unit_a)
        cls.prog_a = buat_program(cls.unit_a, 2027, cls.admin)
        cls.prog_b = buat_program(cls.unit_b, 2027, cls.admin)
        cls.prog_irin = buat_program(cls.irin, 2027, cls.admin)
        cls.ind = cls.indikator('A74-1', cls.prog_a)
        cls.ind_b = cls.indikator('A74-B1', cls.prog_b, unit=cls.unit_b)

    @classmethod
    def indikator(cls, kode, program=None, *, unit=None, nama=None, **kw):
        ind = IndikatorMutu.objects.create(
            kode_indikator=kode, nama_indikator=nama or f'Indikator {kode}', jenis='IMU',
            target_nilai=80, unit=unit or cls.unit_a, **kw)
        if program is not None:
            ProgramIndikator.objects.create(
                program=program, indikator=ind, status_penetapan='DISETUJUI')
        return ind

    def setUp(self):
        tiruan = mock.patch('django.utils.timezone.now', return_value=SEKARANG)
        tiruan.start()
        self.addCleanup(tiruan.stop)
        self.client.force_login(self.kepala_a)

    def catat(self, bulan, n, d=100, tahun=2026, ind=None):
        CatatanIndikator.objects.create(
            indikator=ind or self.ind, tahun=tahun, bulan=bulan,
            nilai_numerator=n, nilai_denominator=d)

    def setujui(self, *program):
        ProgramKerja.objects.filter(pk__in=[p.pk for p in program]).update(status='DISETUJUI')

    def url(self, nama, program=None, *args):
        return reverse(f'akreditasi:{nama}', args=[(program or self.prog_a).pk, *args])

    def html(self, tahap=3, program=None, **params):
        resp = self.client.get(
            self.url('proker_program_layar', program), {'tahap': tahap, **params})
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()

    def potong(self, html):
        """Isi tahap saja: tanpa panel kiri, Zona 1, dan bilah aksi."""
        awal = html.index('pmkp-isi-tahap')
        return html[awal:html.index('data-zona="3"')]

    def isi(self, tahap=3, program=None, **params):
        return self.potong(self.html(tahap, program, **params))

    def api(self, jenis, indikator=None, program=None):
        return self.client.get(self.url('proker_api_grafik', program), {
            'jenis': jenis, 'indikator': (indikator or self.ind).pk})

    def kirim(self, program=None, **isi):
        data = {'indikator': self.ind.pk, 'tahun': 2026, 'metode': 'NASIONAL', 'nilai': '',
                'sumber': '', 'catatan': '', 'label_anonim': '', 'sidik': '', 'baris': '', **isi}
        return self.client.post(self.url('proker_benchmark_simpan', program), data)

    def pembanding(self, metode='NASIONAL', **isi):
        return BenchmarkIndikator.objects.create(
            indikator=self.ind, tahun=2026, metode=metode, **isi)

    def sidik_hapus(self, baris):
        pola = (re.escape(self.url('proker_benchmark_hapus', None, baris.pk))
                + r'".*?name="sidik" value="([0-9a-f]+)"')
        return re.search(pola, self.isi(), re.S).group(1)


class AksesTests(Dasar):
    def test_analisis_kinerja_kapasitas_unit_lain_403(self):
        baris = self.pembanding(nilai=90)
        self.client.force_login(self.kepala_b)
        layar = self.url('proker_program_layar')
        self.assertEqual(self.client.get(layar, {'tahap': 3}).status_code, 403)
        self.assertEqual(self.client.get(layar, {'tahap': 10}).status_code, 403)
        self.assertEqual(self.api('run').status_code, 403)
        self.assertEqual(self.kirim(nilai='50').status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_benchmark_hapus', None, baris.pk)).status_code, 403)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_kapasitas'), {'unit': self.unit_a.pk}).status_code, 403)
        self.assertEqual(BenchmarkIndikator.objects.get().nilai, 90)

    def test_id_indikator_dan_benchmark_program_lain_404(self):
        self.assertEqual(self.api('run', self.ind_b).status_code, 404)
        self.assertEqual(self.kirim(indikator=self.ind_b.pk, nilai='50').status_code, 404)
        lain = BenchmarkIndikator.objects.create(
            indikator=self.ind_b, tahun=2026, metode='NASIONAL', nilai=90)
        self.assertEqual(self.client.post(
            self.url('proker_benchmark_hapus', None, lain.pk)).status_code, 404)
        self.assertEqual(BenchmarkIndikator.objects.count(), 1)

    def test_pilihan_indikator_tidak_sah_kembali_ke_bawaan(self):
        for dipilih in ('abc', '999999', self.ind_b.pk, ''):
            html = self.isi(indikator=dipilih)
            self.assertIn(f'data-indikator-terpilih="{self.ind.pk}"', html)
            self.assertNotIn('A74-B1', html)

    def test_pembaca_melihat_semua_tanpa_formulir_tulis(self):
        self.pembanding(nilai=90, sumber='Permenkes uji')
        self.client.force_login(self.staf_a)
        html = self.isi()
        self.assertIn('Permenkes uji', html)
        self.assertNotIn('method="post"', html)
        self.assertNotIn('method="post"', self.isi(10))
        self.assertEqual(self.kirim(nilai='50').status_code, 403)

    def test_program_disetujui_tanpa_formulir(self):
        self.setujui(self.prog_a)
        self.assertNotIn('data-form-benchmark', self.isi())
        self.assertEqual(self.kirim(nilai='50').status_code, 403)

    def test_get_analisis_tidak_menulis(self):
        self.catat(1, 90)
        self.pembanding(nilai=90)
        self.html(3)  # cache basis data dihangatkan dulu
        self.html(10)
        with CaptureQueriesContext(connection) as kueri:
            self.html(3)
            self.html(10)
            for jenis in ('run', 'p', 'hist', 'pareto'):
                self.assertEqual(self.api(jenis).status_code, 200)
        tulis = [q['sql'] for q in kueri.captured_queries
                 if q['sql'].lstrip().upper().startswith(TULIS) and 'session' not in q['sql']]
        self.assertEqual(tulis, [])


class StatistikLayarTests(Dasar):
    def test_tahun_data_dan_kalimat_pergeseran(self):
        for bulan, n in enumerate((50, 50, 50, 50, 50, 50, 90, 90, 90, 90, 90, 90), 1):
            self.catat(bulan, n)
        html = self.isi()
        self.assertIn('Analisis data tahun 2026', html)
        self.assertIn('berturut-turut di atas median, ada pergeseran', html)
        self.assertIn('berturut-turut di bawah median, ada pergeseran', html)
        self.assertIn('data-grafik-analisis', html)
        self.assertIn('canvas data-grafik="run"', html)

    def test_bulan_dikunci_disebut_dan_tanpa_angka(self):
        self.catat(1, 90)
        self.catat(3, 40)
        ValidasiDataIndikator.objects.create(
            indikator=self.ind, tahun=2026, bulan=3, pemicu='RUTIN', metode='REABSTRAKSI',
            nilai_numerator=40, nilai_denominator=100, populasi=10, sampel=10, sesuai=1,
            status='PERLU_KOREKSI')
        html = self.isi()
        self.assertRegex(html, r'data-bulan-dikunci>[^<]*Maret')
        data = self.api('run').json()
        self.assertEqual([b['capaian'] for b in data['baris'][:3]], [90.0, None, None])
        self.assertEqual(data['baris'][2]['kosong'], 'Dikunci untuk koreksi')
        self.assertEqual(data['baris'][1]['kosong'], 'Tidak tersedia')

    def test_api_grafik_p_chart_d_nol_tidak_500(self):
        self.catat(1, 0, d=0)
        resp = self.api('p')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsNone(data['pbar'])
        self.assertIsNone(data['baris'][0]['p'])
        self.assertIsNone(data['grafik'])
        self.catat(2, 80)
        data = self.api('p').json()
        self.assertEqual(data['pbar'], 80.0)
        self.assertIsNone(data['baris'][0]['p'])
        self.assertEqual(data['baris'][1]['p'], 80.0)
        self.assertIn('Baru 1 bulan berdata', self.isi())

    def test_p_chart_hanya_untuk_proporsi(self):
        rate = self.indikator(
            'A74-2', self.prog_a, tipe_pengukuran='rate_absolut', faktor_pengali=1000,
            satuan='permil')
        self.catat(1, 3, d=100, ind=rate)
        html = self.isi(indikator=rate.pk)
        self.assertIn('p-chart hanya untuk indikator proporsi', html)
        self.assertNotIn('canvas data-grafik="p"', html)
        self.assertEqual(self.api('p', rate).json()['baris'], [])

    def test_histogram_satu_skala_dan_menyebut_yang_dikeluarkan(self):
        senama = self.indikator('A74-S', nama=self.ind.nama_indikator)
        rate = self.indikator(
            'A74-R', nama=self.ind.nama_indikator,
            tipe_pengukuran='rate_absolut', faktor_pengali=1000)
        unit_lain = self.indikator('A74-L', unit=self.unit_b, nama=self.ind.nama_indikator)
        self.catat(1, 90)
        self.catat(1, 70, ind=senama)
        self.catat(1, 5, ind=rate)
        self.catat(1, 10, ind=unit_lain)  # di luar lingkup baca kepala A
        data = self.api('hist').json()
        self.assertEqual(sum(b['jumlah'] for b in data['baris']), 2)
        self.assertEqual(data['jumlah_dikeluarkan'], 1)
        self.assertIn('data-dikeluarkan>1 indikator', self.isi())

    def test_pareto_insiden_hanya_jumlah_dan_masalah_per_sumber(self):
        for jenis, unit in (('KTD', self.unit_a), ('KTD', self.unit_a), ('KNC', self.unit_a),
                            ('KTC', self.unit_b)):
            InsidenKeselamatan.objects.create(
                unit=unit, tanggal_kejadian=dt.date(2026, 2, 1), jenis_insiden=jenis,
                tingkat_keparahan='MINOR', lokasi_kejadian='Kamar Rahasia',
                deskripsi_kejadian='Uraian rahasia')
        MasalahUnit.objects.create(program=self.prog_a, judul='M1', sumber_data='5')
        MasalahUnit.objects.create(program=self.prog_a, judul='M2')
        data = self.api('pareto').json()
        self.assertEqual(
            [(b['label'], b['jumlah']) for b in data['insiden']['baris']],
            [('KTD (tidak diharapkan)', 2), ('KNC (nyaris cedera)', 1)])
        self.assertEqual(data['insiden']['baris'][-1]['kumulatif_persen'], 100.0)
        self.assertEqual(
            sorted(b['label'] for b in data['masalah']['baris']),
            ['Hasil temuan audit', 'Sumber belum diisi'])
        html = self.isi()
        self.assertNotIn('Kamar Rahasia', html[html.index('data-pareto'):])
        self.assertNotIn('Uraian rahasia', html)
        self.assertIn('2 dari 3 insiden', html)

    def test_api_jenis_tidak_dikenal(self):
        self.assertEqual(self.api('lain').status_code, 400)

    def test_efisiensi_menyebut_bulan_dilakukan(self):
        kegiatan = KegiatanProker.objects.create(
            program=self.prog_a, rincian='Pelatihan uji', jadwal_bulan=[3])
        PelaksanaanKegiatan.objects.create(kegiatan=kegiatan, bulan=3, status='DILAKUKAN')
        html = self.isi()
        self.assertIn('Efisiensi kegiatan tahun 2027', html)
        self.assertIn(f'data-efisiensi-kegiatan="{kegiatan.pk}"', html)
        self.assertIn('Bulan dilakukan', html)

    def test_tanpa_indikator(self):
        ProgramIndikator.objects.filter(program=self.prog_a).delete()
        html = self.isi()
        self.assertIn('data-tanpa-indikator', html)
        self.assertNotIn('data-benchmark', html)


class BenchmarkLayarTests(Dasar):
    def test_tambah_menerima_koma_dan_tercatat(self):
        resp = self.kirim(nilai='90,5', sumber='Permenkes uji')
        self.assertRedirects(
            resp, self.url('proker_program_layar') + f'?tahap=3&indikator={self.ind.pk}'
            '#benchmarking', fetch_redirect_response=False)
        self.assertEqual(BenchmarkIndikator.objects.get().nilai, Decimal('90.50'))
        self.assertIn('90,5', self.isi())
        log = AuditLog.objects.filter(model_name='BenchmarkIndikator')
        self.assertEqual(log.count(), 1)
        self.kirim(nilai='90,5', sumber='Permenkes uji')  # klik ganda
        self.assertEqual(log.count(), 1)

    def test_peringatan_nama_rumah_sakit_dan_label_rs_setara(self):
        self.assertIn('Jangan menulis nama rumah sakit lain', self.isi())
        self.kirim(metode='RS_SETARA', nilai='70', label_anonim='RS Pembanding B')
        self.assertEqual(BenchmarkIndikator.objects.get().label_anonim, 'RS Pembanding B')
        # Label yang tertinggal pada metode lain diabaikan.
        self.kirim(nilai='80', label_anonim='RS Pembanding C')
        self.assertEqual(BenchmarkIndikator.objects.get(metode='NASIONAL').label_anonim, '')

    def test_ditolak_isian_bertahan(self):
        resp = self.kirim(
            metode='PRAKTIK_TERBAIK', nilai='150,5', sumber='Jurnal ketikan', catatan='Catatanku')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('antara 0 dan 100', html)
        blok = self.potong(html)
        for teks in ('Jurnal ketikan', 'Catatanku', 'value="150,5"', 'data-url-layar='):
            self.assertIn(teks, blok)
        self.assertRegex(blok, r'value="PRAKTIK_TERBAIK" selected')
        self.assertFalse(BenchmarkIndikator.objects.exists())

    def test_tahun_lain_ditolak(self):
        resp = self.kirim(tahun=2027, nilai='50')
        self.assertContains(resp, 'hanya untuk tahun data 2026')
        self.assertFalse(BenchmarkIndikator.objects.exists())

    def test_ubah_dengan_sidik_usang_ditolak(self):
        baris = self.pembanding(nilai=80)
        sidik = self.sidik_hapus(baris)
        BenchmarkIndikator.objects.filter(pk=baris.pk).update(nilai=85)
        resp = self.kirim(nilai='90', sidik=sidik, baris=baris.pk, catatan='Ketikan saya')
        self.assertContains(resp, 'baru saja diubah')
        self.assertContains(resp, 'Ketikan saya')
        self.assertEqual(BenchmarkIndikator.objects.get().nilai, 85)

    def test_ubah_baris_yang_sudah_dihapus_memindah_isian_ke_formulir_tambah(self):
        resp = self.kirim(nilai='90', sidik='abc123', baris=999999, catatan='Ketikan saya')
        self.assertContains(resp, 'sudah dihapus')
        self.assertContains(resp, 'Ketikan saya')
        self.assertFalse(BenchmarkIndikator.objects.exists())

    def test_ubah_dengan_sidik_dari_layar_berhasil(self):
        baris = self.pembanding(nilai=80)
        self.kirim(nilai='90', sidik=self.sidik_hapus(baris), baris=baris.pk)
        self.assertEqual(BenchmarkIndikator.objects.get().nilai, 90)

    def test_hapus_berkonfirmasi_dan_memakai_sidik(self):
        baris = self.pembanding(nilai=80)
        self.assertIn('data-konfirmasi="Hapus pembanding', self.isi())
        sidik = self.sidik_hapus(baris)
        url = self.url('proker_benchmark_hapus', None, baris.pk)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertContains(self.client.post(url, {'sidik': 'usang'}), 'baru saja diubah')
        self.assertContains(self.client.post(url), 'baru saja diubah')  # tanpa sidik
        self.assertTrue(BenchmarkIndikator.objects.exists())
        self.assertEqual(self.client.post(url, {'sidik': sidik}).status_code, 302)
        self.assertFalse(BenchmarkIndikator.objects.exists())


class PutaranSatuTests(Dasar):
    def ruangan(self):
        """Ruangan di bawah Bangsal A tanpa induk perencanaan: di luar lingkup baca turunan."""
        return make_unit('A74-RGN', 'Ruang A1', level=5, parent=self.unit_a)

    def insiden(self, unit, jenis='KTD'):
        InsidenKeselamatan.objects.create(
            unit=unit, tanggal_kejadian=dt.date(2026, 2, 1), jenis_insiden=jenis,
            tingkat_keparahan='MINOR', lokasi_kejadian='x', deskripsi_kejadian='x')

    def test_pareto_insiden_sama_dengan_rekap_tahap_2(self):
        ruang = self.ruangan()
        for unit in (self.unit_a, ruang, ruang, self.unit_b):
            self.insiden(unit)
        rekap = _konteks_insiden(self.prog_a, self.kepala_a, 2026)
        data = self.api('pareto').json()['insiden']
        self.assertEqual(len(rekap), 3)
        self.assertEqual(sum(b['jumlah'] for b in data['baris']), 3)

    def test_sebaran_memuat_ruangan_unit_sendiri(self):
        ind_ruang = self.indikator(
            'A74-RI', unit=self.ruangan(), nama=self.ind.nama_indikator)
        self.catat(1, 70, ind=ind_ruang)
        self.catat(1, 90)
        data = self.api('hist').json()
        self.assertEqual(sum(b['jumlah'] for b in data['baris']), 2)
        self.assertEqual(data['jumlah_unit'], 2)
        self.assertIn('gabungan 2 unit', self.isi())

    def test_sebaran_satu_unit_tidak_menyebut_antar_unit(self):
        self.catat(1, 90)
        html = self.isi()
        self.assertIn('Sebaran capaian 2026', html)
        self.assertNotIn('Sebaran antar unit', html)
        self.assertNotIn('gabungan', html.lower())

    def test_p_chart_satu_bulan_tidak_menyimpulkan(self):
        self.catat(1, 80)
        teks = ' '.join(self.api('p').json()['kalimat'])
        self.assertEqual(
            teks, 'Baru 1 bulan berdata; batas kendali belum cukup kuat untuk disimpulkan.')

    def test_p_chart_tujuh_bulan_menandai_titik_tanpa_kesimpulan(self):
        for bulan in range(1, 7):
            self.catat(bulan, 80)
        self.catat(7, 20)
        data = self.api('p').json()
        teks = ' '.join(data['kalimat'])
        self.assertIn('Baru 7 bulan berdata', teks)
        self.assertNotIn('penyebab khusus', teks)
        self.assertEqual(data['baris'][6]['status'], 'Di luar batas')
        self.catat(8, 80)
        teks = ' '.join(self.api('p').json()['kalimat'])
        self.assertIn('penyebab khusus', teks)

    def test_p_chart_menyebut_bulan_yang_numeratornya_lebih_besar(self):
        self.catat(1, 80)
        self.catat(3, 120)
        self.assertIn('pada bulan Maret numerator lebih besar', self.api('p').json()['pesan'])

    def test_kalimat_histogram(self):
        def kalimat():
            return ' '.join(self.api('hist').json()['kalimat'])

        self.catat(1, 90)
        self.assertEqual(kalimat(), 'Baru satu capaian bulanan: 90%.')
        self.catat(2, 90)
        self.assertEqual(kalimat(), 'Semua 2 capaian bulanan bernilai 90%.')
        self.catat(3, 50)
        self.catat(4, 50)
        self.assertIn('Tidak ada rentang yang paling sering', kalimat())
        self.catat(5, 70)
        self.assertIn('paling sering berada pada 50 sampai <54 dan 86 sampai 90', kalimat())

    def test_label_kelas_histogram(self):
        self.catat(1, 62)
        self.catat(2, 98)
        label = [b['label'] for b in self.api('hist').json()['baris']]
        self.assertEqual((label[0], label[-1]), ('62 sampai <65,6', '94,4 sampai 98'))

    def test_kalimat_pareto(self):
        def kalimat():
            return ' '.join(self.api('pareto').json()['insiden']['kalimat'])

        self.insiden(self.unit_a)
        self.insiden(self.unit_a)
        self.assertEqual(kalimat(), 'Semua 2 insiden berjenis KTD (tidak diharapkan).')
        self.insiden(self.unit_a, 'KNC')
        self.insiden(self.unit_a, 'KNC')
        self.assertIn('Tidak ada yang paling banyak', kalimat())
        self.insiden(self.unit_a, 'KTC')
        self.assertIn(
            'Terbanyak: KNC (nyaris cedera) dan KTD (tidak diharapkan), masing-masing 2 dari 5',
            kalimat())

    def test_pengantar_istilah_dan_arah(self):
        for bulan in range(1, 9):
            self.catat(bulan, 40 + bulan * 5)
        html = self.isi()
        for teks in ('Median adalah', 'Batas kendali adalah', 'Pareto mengurutkan',
                     'ada tren membaik'):
            self.assertIn(teks, html)
        IndikatorMutu.objects.filter(pk=self.ind.pk).update(arah_target='MAX')
        self.assertIn('ada tren memburuk', self.isi())

    def test_pergeseran_menyebut_membaik_atau_memburuk(self):
        for bulan, n in enumerate((50, 51, 50, 51, 50, 51, 90, 91, 90, 91, 90, 91), 1):
            self.catat(bulan, n)
        self.assertIn('Dibandingkan sebelumnya, capaian membaik', self.isi())
        IndikatorMutu.objects.filter(pk=self.ind.pk).update(arah_target='MAX')
        self.assertIn('Dibandingkan sebelumnya, capaian memburuk', self.isi())

    def test_shift_tampil_tanpa_indikator(self):
        ProgramIndikator.objects.filter(program=self.prog_a).delete()
        self.assertIn('data-shift', self.isi())

    def test_angka_bertitik_ribuan_ditolak_bukan_ditebak(self):
        rate = self.indikator(
            'A74-3', self.prog_a, tipe_pengukuran='rate_absolut', faktor_pengali=1000)
        for nilai in ('1.250', '1.250.000'):
            resp = self.kirim(indikator=rate.pk, nilai=nilai)
            self.assertContains(resp, 'rancu')
            self.assertContains(resp, f'value="{nilai}"')
        self.assertFalse(BenchmarkIndikator.objects.exists())
        self.assertEqual(self.kirim(indikator=rate.pk, nilai='1.250,5').status_code, 302)
        self.assertEqual(BenchmarkIndikator.objects.get().nilai, Decimal('1250.50'))

    def test_hapus_oleh_pembaca_dan_pada_program_disetujui_ditolak(self):
        baris = self.pembanding(nilai=90)
        url = self.url('proker_benchmark_hapus', None, baris.pk)
        self.client.force_login(self.staf_a)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.kepala_a)
        self.setujui(self.prog_a)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(BenchmarkIndikator.objects.exists())

    def test_simpan_pada_program_diajukan_ditolak(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.assertEqual(self.kirim(nilai='50').status_code, 403)
        self.assertFalse(BenchmarkIndikator.objects.exists())


class CapaianSeragamTests(Dasar):  # 7.F E2
    def kunci(self, bulan, ind=None):
        ValidasiDataIndikator.objects.create(
            indikator=ind or self.ind, tahun=2026, bulan=bulan, pemicu='INDIKATOR_BARU',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')

    def sel_tahap_6(self):
        return ' '.join(re.sub(r'<[^>]+>', ' ', re.search(
            r'<td data-capaian="[A-Z]*">(.*?)(<details|</td>)', self.isi(6), re.S).group(1)).split())

    def baseline(self):
        data = segarkan_data_unit(self.unit_a, 2026).otomatis['baseline_indikator']
        return {b['kode']: b['capaian'] for b in data}

    def test_satu_bulan_terkunci_sama_di_semua_tahap(self):
        self.catat(1, 10)  # dikunci; bila ikut dihitung capaiannya 30, bukan 50
        self.catat(2, 50)
        self.kunci(1)
        self.assertEqual(self.baseline()['A74-1'], 50.0)
        self.assertIn('A74-1 Indikator A74-1: 50,0', self.isi(1))
        self.assertIn('Rata-rata unit tahun 2026: 50%.', self.isi(3))
        self.assertIn('Capaian 50,0', self.isi(5))
        self.assertEqual(self.sel_tahap_6(), '50 tanpa bulan Januari: perlu koreksi')
        lalu = buat_program(self.unit_a, 2026, self.admin)
        ProgramIndikator.objects.create(
            program=lalu, indikator=self.ind, status_penetapan='DISETUJUI')
        tahunan = re.search(
            rf'data-sel="{self.ind.pk}-TAHUN"(.*?)</td>', self.isi(9, lalu), re.S).group(1)
        self.assertIn('50', tahunan)

    def test_angka_manual_bila_tidak_ada_bulan_yang_dapat_dinilai(self):
        CapaianTahunanManual.objects.create(
            indikator=self.ind, tahun=2026, nilai=Decimal('79'), sumber='Laporan lama',
            dicatat_oleh=self.admin)
        self.catat(1, 10)
        self.kunci(1)
        self.assertEqual(self.baseline()['A74-1'], 79.0)
        sel = self.sel_tahap_6()
        self.assertIn('79', sel)
        self.assertIn('(manual)', sel)
        self.assertIn('tanpa bulan Januari: perlu koreksi', sel)

    def test_kueri_tahap_1_dan_6_tidak_bertambah_per_indikator(self):
        def hitung():
            self.isi(6)
            with CaptureQueriesContext(connection) as layar:
                self.isi(6)
            with CaptureQueriesContext(connection) as segarkan:
                self.baseline()
            return len(layar), len(segarkan)

        self.catat(1, 50)
        segarkan_data_unit(self.unit_a, 2026)
        satu = hitung()
        for n in range(6):
            ind = self.indikator(f'A74-Q{n}', self.prog_a)
            self.catat(1, 50, ind=ind)
        self.assertEqual(hitung(), satu)


class PenutupTests(Dasar):  # 7.F E3-E6
    def seri(self, nilai, tahun=2026):
        for bulan, n in enumerate(nilai, 1):
            if n is not None:
                self.catat(bulan, n, tahun=tahun)

    def test_naik_lalu_turun_kembali_tanpa_kalimat_penutup(self):
        self.seri([50, 51, 50, 90, 91, 90, 91, 90, 91, 50, 51, 50])
        html = self.isi()
        self.assertIn('ada pergeseran', html)
        self.assertNotIn('Dibandingkan sebelumnya', html)

    def test_turun_lalu_naik_kembali_tanpa_kalimat_penutup(self):
        self.seri([90, 91, 90, 50, 51, 50, 51, 50, 51, 90, 91, 90])
        html = self.isi()
        self.assertIn('ada pergeseran', html)
        self.assertNotIn('Dibandingkan sebelumnya', html)

    def test_pergeseran_yang_masih_berlangsung(self):
        self.seri([90, 91, 92, 93, 94, 95, 50, 51, 52, 53, 54, 55])
        self.assertIn('Dibandingkan sebelumnya, capaian memburuk', self.isi())

    def test_tahap_10_menyebut_unit_aktif_dan_indikator_dapat_dinilai(self):
        self.setujui(self.prog_a)
        self.catat(1, 40, tahun=2027)
        html = self.isi(10)
        self.assertIn('Tidak ada insiden tercatat pada unit aktif tahun 2027.', html)
        self.assertIn('1 dari 1 indikator dapat dinilai', html)
        self.assertNotIn('berdata', html)
        self.assertNotIn('data-revisi', html)

    def test_tahap_10_menjelaskan_revisi(self):
        kalimat = ('Program sedang direvisi: pencatatan pelaksanaan berhenti, dan bulan yang '
                   'jatuh tempo dihitung belum dilakukan sampai disetujui kembali.')
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF', revisi=1)
        self.assertIn(kalimat, self.isi(10))
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DISETUJUI')
        self.assertNotIn(kalimat, self.isi(10))

    def test_tahap_3_tanpa_capaian_yang_dapat_dinilai(self):
        html = self.isi()
        self.assertIn('Belum ada capaian bulanan yang dapat dinilai pada tahun 2026.', html)
        self.assertNotIn('yang dapat digambar', html)
        self.assertNotIn('yang dapat dibandingkan', html)

    def test_pembaca_melihat_bahwa_pembanding_dipakai_bersama(self):
        self.client.force_login(self.staf_a)
        self.assertIn('Pembanding dipakai bersama', self.isi())

    def test_satu_insiden(self):
        InsidenKeselamatan.objects.create(
            unit=self.unit_a, tanggal_kejadian=dt.date(2026, 2, 1), jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='x', deskripsi_kejadian='x')
        self.assertEqual(
            self.api('pareto').json()['insiden']['kalimat'],
            ['Baru satu insiden: KTD (tidak diharapkan).'])

    def test_satu_bulan_berdata_dengan_numerator_lebih_besar_disebut(self):
        self.catat(3, 120)
        self.assertIn('pada bulan Maret numerator lebih besar', self.api('p').json()['pesan'])

    def test_sumber_dan_catatan_terlalu_panjang_ditolak(self):
        for kolom, batas in (('sumber', 1000), ('catatan', 2000)):
            resp = self.kirim(**{kolom: 'x' * (batas + 1)})
            self.assertContains(resp, f'paling banyak {batas} karakter')
            self.assertFalse(BenchmarkIndikator.objects.exists())
            self.assertIn(f'name="{kolom}" rows="2" maxlength="{batas}"', self.isi())
        self.assertEqual(
            self.kirim(sumber='x' * 1000, catatan='y' * 2000).status_code, 302)


class UkuranRumahSakitTests(Dasar):  # 7.F E7
    def bangun(self, dari, sampai, rs, instalasi):
        units = [make_unit(f'A74-R{n}', f'Ruang uji {n}', level=4, jenjang_proker=4,
                           induk_proker=instalasi) for n in range(dari, sampai)]
        programs = [buat_program(u, 2027, self.admin) for u in units]
        self.setujui(*programs)
        indikator = IndikatorMutu.objects.bulk_create([
            IndikatorMutu(
                kode_indikator=f'R{u.pk}-{n}', nama_indikator=f'Kepatuhan uji {n}', jenis='IMU',
                target_nilai=80, unit=u)
            for u in units for n in range(30)])
        per_unit = {u.pk: p for u, p in zip(units, programs)}
        ProgramIndikator.objects.bulk_create([
            ProgramIndikator(
                program=per_unit[i.unit_id], indikator=i, status_penetapan='DISETUJUI')
            for i in indikator])
        CatatanIndikator.objects.bulk_create([
            CatatanIndikator(
                indikator=i, tahun=2027, bulan=b, nilai_numerator=70, nilai_denominator=100)
            for i in indikator for b in range(1, 13)])

    def ukur(self, program):
        self.html(10, program)
        with CaptureQueriesContext(connection) as kueri:
            mulai = time.perf_counter()
            html = self.html(10, program)
            lama = time.perf_counter() - mulai
        return len(kueri), len(html.encode()), lama, html

    def test_tahap_10_tingkat_rumah_sakit(self):
        rs = make_unit('A74-RS', 'RS Uji', level=1, jenjang_proker=1)
        bidang = make_unit('A74-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=rs)
        instalasi = make_unit(
            'A74-INS', 'Instalasi Besar', level=3, jenjang_proker=3, induk_proker=bidang)
        program = buat_program(rs, 2027, self.admin)
        self.client.force_login(self.admin)
        self.bangun(0, 3, rs, instalasi)
        kecil = self.ukur(program)
        self.bangun(3, 93, rs, instalasi)  # 93 ruang, instalasi, dan bidang = 95 unit di bawah RS
        besar = self.ukur(program)
        self.assertIn('95 unit:', besar[3])
        self.assertLessEqual(besar[0], kecil[0])
        self.assertLess(besar[1], 1_000_000)
        # Waktu hanya dicatat, tidak diasersikan.
        with open(os.environ.get('UKURAN_LOG') or os.devnull, 'w', encoding='utf-8') as berkas:
            berkas.write(f'kueri {kecil[0]} -> {besar[0]}, {besar[1]} byte, {besar[2]:.2f} s\n')


class KinerjaLayarTests(Dasar):
    def test_kinerja_menampilkan_kategori_dan_bobot_terpakai(self):
        self.setujui(self.prog_a)
        self.catat(1, 40, tahun=2027)  # 40 dari target 80 = 50
        html = self.isi(10)
        self.assertIn('tahun 2027', html)
        self.assertRegex(html, r'data-angka-skor>50<')
        self.assertIn('data-kategori>Buruk<', html)
        baris = re.search(r'data-komponen="indikator">(.*?)</tr>', html, re.S).group(1)
        self.assertIn('<td>40%</td>', baris)
        self.assertIn('<td>100%</td>', baris)
        self.assertIn('1 dari 1 indikator dapat dinilai', baris)
        kegiatan = re.search(r'data-komponen="kegiatan">(.*?)</tr>', html, re.S).group(1)
        self.assertIn('Tidak dipakai', kegiatan)
        self.assertIn('Belum ada data', kegiatan)
        self.assertIn('0 dari 0 jadwal kegiatan', kegiatan)

    def test_tanpa_skor_menampilkan_alasan_bukan_nol(self):
        html = self.isi(10)
        self.assertIn('data-alasan-skor', html)
        self.assertNotIn('data-angka-skor', html)
        self.assertIn('0 dari 1 indikator dapat dinilai', html)

    def test_alasan_dari_layanan_tampil_di_tempat_skor(self):
        hasil = {
            'skor': None, 'kategori': None, 'bobot_terpakai': {'indikator': 100.0},
            'alasan': 'Program belum disetujui, jadi kinerja belum dinilai.',
            'komponen': {
                'indikator': {'nilai': 50.0, 'alasan': '', 'dinilai': 3, 'total': 10},
                'kegiatan': {'nilai': None, 'alasan': 'a', 'dilakukan': 0, 'terjadwal': 0},
                'insiden': {'nilai': None, 'alasan': 'b', 'total': 0, 'lapor_tepat': 0,
                            'lapor_dinilai': 0, 'investigasi_tepat': 0,
                            'investigasi_dinilai': 0},
                'uang': {'nilai': None, 'alasan': 'c', 'lengkap': 0, 'total': 0},
            },
        }
        with mock.patch('akreditasi.proker_services.kinerja.skor_kinerja', return_value=hasil):
            html = self.isi(10)
        self.assertIn('data-alasan-skor>Program belum disetujui, jadi kinerja', html)
        self.assertIn('3 dari 10 indikator dapat dinilai', html)
        self.assertNotIn('<td>100%</td>', html)

    def test_rollup_hanya_pada_unit_induk(self):
        self.setujui(self.prog_a)
        self.catat(1, 80, tahun=2027)
        unit_c = make_unit(
            'A74-C', 'Bangsal C', level=4, jenjang_proker=4, induk_proker=self.irin)
        self.client.force_login(self.kepala_irin)
        html = self.isi(10, self.prog_irin)
        self.assertIn('data-rollup-kinerja', html)
        self.assertIn('3 unit: 1 punya skor, 1 belum punya program kerja', html)
        self.assertRegex(html, rf'(?s)data-unit="{unit_c.pk}">.*?Belum ada skor')
        self.client.force_login(self.kepala_a)
        self.assertNotIn('data-rollup-kinerja', self.isi(10))


class RtlDitolakTests(Dasar):
    def test_penolakan_rtl_memuat_id_rtl_di_alamat(self):
        rtl = RencanaTindakLanjut.objects.create(program=self.prog_a, pemicu='MANUAL', tahun=2027)
        self.setujui(self.prog_a)
        resp = self.client.post(
            self.url('proker_rtl_ubah', None, rtl.pk),
            {'rtl_capa': 'x', 'status': 'BUKAN_STATUS'})
        self.assertEqual(resp.status_code, 200)
        alamat = re.search(r'data-url-layar="([^"]+)"', resp.content.decode()).group(1)
        self.assertIn(f'rtl={rtl.pk}', alamat)


class UkuranTests(Dasar):
    def isi_besar(self, dari, sampai, unit_sampai):
        for n in range(dari, sampai):
            ind = self.indikator(f'A74-U{n}', self.prog_a, nama=f'Kepatuhan uji nomor {n} ' * 4)
            for bulan in range(1, 13):
                self.catat(bulan, 70 + bulan, ind=ind)
                self.catat(bulan, 70 + bulan, ind=ind, tahun=2027)
            for metode in ('NASIONAL', 'PRAKTIK_TERBAIK'):
                BenchmarkIndikator.objects.create(
                    indikator=ind, tahun=2026, metode=metode, nilai=90, sumber='Sumber uji')
            kegiatan = KegiatanProker.objects.create(
                program=self.prog_a, rincian=f'Kegiatan uji {n}', jadwal_bulan=[3],
                program_indikator=ProgramIndikator.objects.get(indikator=ind))
            PelaksanaanKegiatan.objects.create(kegiatan=kegiatan, bulan=3, status='DILAKUKAN')
        for n in range(len(self.turunan), unit_sampai):
            unit = make_unit(
                f'A74-T{n}', f'Ruang turunan uji {n}', level=4, jenjang_proker=4,
                induk_proker=self.irin)
            program = buat_program(unit, 2027, self.admin)
            self.setujui(program)
            self.indikator(f'A74-TI{n}', program, unit=unit)
            self.turunan.append(unit)

    def ukur(self, tahap, program):
        self.html(tahap, program)  # cache basis data dihangatkan dulu
        with CaptureQueriesContext(connection) as kueri:
            html = self.html(tahap, program)
        return len(kueri), len(html.encode())

    def test_kueri_tetap_dan_respons_di_bawah_1_mb(self):
        self.turunan = []
        layar = [(3, self.prog_a, self.kepala_a), (10, self.prog_a, self.kepala_a),
                 (10, self.prog_irin, self.kepala_irin), (3, self.prog_irin, self.kepala_irin)]

        def semua():
            hasil = []
            for tahap, program, user in layar:
                self.client.force_login(user)
                hasil.append(self.ukur(tahap, program))
            return hasil

        self.isi_besar(0, 2, 3)
        kecil = semua()
        self.isi_besar(2, 30, 95)
        besar = semua()
        self.assertEqual([k for k, _ in kecil], [k for k, _ in besar])
        for _, ukuran in besar:
            self.assertLess(ukuran, 1_000_000)


class SisaKecilTahap3Tests(Dasar):
    def test_benchmark_tanpa_capaian_memakai_kalimat_yang_sama(self):  # F8-R11a
        html = self.html()
        self.assertNotIn('untuk dibandingkan', html)
        blok = html[html.index('data-benchmark'):]
        self.assertIn('Belum ada capaian bulanan yang dapat dinilai pada tahun 2026.', blok)

    def test_histogram_memuat_unit_indikator_terpilih_di_luar_lingkup(self):  # F8-R11b
        # Indikator tertaut ke program A tetapi unitnya kini di luar lingkup baca kepala A.
        pindah = self.indikator('A74-P', self.prog_a, unit=self.unit_b)
        self.catat(1, 40, ind=pindah)
        run = self.api('run', pindah).json()['baris']
        self.assertEqual([b['capaian'] for b in run if b['capaian'] is not None], [40.0])
        hist = self.api('hist', pindah).json()
        self.assertEqual(sum(b['jumlah'] for b in hist['baris']), 1)
