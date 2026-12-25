"""Task 8.8: paket bukti telusur per EP (halaman dan indeks PDF)."""
from io import BytesIO
from unittest import mock

import pdfplumber
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import Category, EvidenceFile
from akreditasi.proker_models import (
    BuktiProker, DataUnitTahunan, KegiatanProker, RapatMonev, TorKegiatan,
)
from akreditasi.proker_services import bukti as layanan
from akreditasi.proker_services.paket_bukti import kumpulkan_bukti, susun_paket_bukti
from akreditasi.tests_proker_bukti_ep import AWAN, BuktiEpDasar

LAIN_1 = '1 bukti lain tidak ditampilkan karena hak akses'


def teks_pdf(isi):
    with pdfplumber.open(BytesIO(isi)) as pdf:
        return ' '.join('\n'.join(h.extract_text() or '' for h in pdf.pages).split())


class PaketDasar(BuktiEpDasar):
    def halaman(self, program=None, **data):
        return self.client.get(
            reverse('akreditasi:proker_paket_bukti', args=[(program or self.prog_a).pk]), data)

    def pdf(self, program=None):
        return self.client.get(
            reverse('akreditasi:proker_unduh_paket_bukti', args=[(program or self.prog_a).pk]))

    def kelompok(self, user=None):
        paket = kumpulkan_bukti(self.prog_a, user or self.kepala_a)
        return paket, {
            k.ep.code if k.ep else None: [b.nama for b in k.butir] for k in paket.kelompok}

    def tautkan(self):
        """Masalah ber-EP a, kegiatan ber-EP a dan b; satu bukti di masing-masing."""
        masalah = self.masalah(self.prog_a)
        masalah.ep_terkait.add(self.ep_satu)
        self.kegiatan.ep_terkait.add(self.ep_satu, self.ep_dua)
        self.bukti_a('masalah.pdf', pelaksanaan=None, masalah=masalah)
        self.bukti_a('pelaksanaan.pdf')


class PaketTests(PaketDasar):
    def test_bukti_dikelompokkan_per_ep(self):
        self.tautkan()
        rapat = RapatMonev.objects.create(
            program=self.prog_a, jenis='BULANAN', tahun=self.prog_a.tahun, bulan=1,
            tanggal=timezone.localdate())
        self.bukti_a('rapat.pdf', pelaksanaan=None, rapat=rapat)
        tercermin = self.bukti_a('cermin.pdf', pelaksanaan=None, rapat=rapat)
        self.unit_a.standar_terkait = {'UJI': [], 'LUAR': []}
        self.unit_a.save(update_fields=['standar_terkait'])
        layanan.cerminkan_bukti(tercermin, self.ep_luar, self.kepala_a)

        paket, isi = self.kelompok()

        self.assertEqual(isi, {
            'LUAR 1 EP a': ['cermin.pdf'],
            'UJI 1 EP a': ['masalah.pdf', 'pelaksanaan.pdf'],
            'UJI 1 EP b': ['pelaksanaan.pdf'],
            None: ['rapat.pdf'],
        })
        self.assertEqual((paket.total, paket.tersembunyi), (4, 0))
        self.assertEqual(list(isi), ['LUAR 1 EP a', 'UJI 1 EP a', 'UJI 1 EP b', None])
        html = self.halaman().content.decode()
        for teks in ('UJI 1 EP a', 'S: T', 'Belum tertaut EP', 'Notulen', '4 bukti'):
            self.assertIn(teks, html)
        pelaksanaan = BuktiProker.objects.get(nama='pelaksanaan.pdf')
        self.assertIn(reverse('akreditasi:proker_bukti_unduh', args=[pelaksanaan.pk]), html)
        self.assertNotIn(AWAN, html)

    def test_semua_pemilik_dalam_program_dan_hanya_program_ini(self):
        tahun = self.prog_a.tahun
        data = DataUnitTahunan.objects.create(unit=self.unit_a, tahun=tahun - 1)
        lama = DataUnitTahunan.objects.create(unit=self.unit_a, tahun=tahun - 2)
        tor = TorKegiatan.objects.create(kegiatan=self.kegiatan)
        self.bukti_a('program.pdf', pelaksanaan=None, program=self.prog_a)
        self.bukti_a('data.pdf', pelaksanaan=None, data_unit=data)
        self.bukti_a('tor.pdf', pelaksanaan=None, tor=tor)
        self.bukti_a('data-lama.pdf', pelaksanaan=None, data_unit=lama)
        self.bukti_a('unit-b.pdf', pelaksanaan=None, program=self.prog_b)
        _, isi = self.kelompok()
        self.assertEqual(isi, {None: ['program.pdf', 'data.pdf', 'tor.pdf']})

    def test_ep_tanpa_bukti_ditandai(self):
        self.kegiatan.ep_terkait.add(self.ep_dua)
        paket, isi = self.kelompok()
        self.assertEqual(isi, {'UJI 1 EP b': []})
        self.assertEqual(paket.tanpa_bukti, 1)
        self.assertIn('data-ep-kosong', self.halaman().content.decode())
        self.assertIn('Belum ada bukti', self.halaman().content.decode())
        self.assertIn('Belum ada bukti', teks_pdf(self.pdf().content))

    def test_unit_lain_403(self):
        self.assertEqual(self.halaman(self.prog_b).status_code, 403)
        self.assertEqual(self.pdf(self.prog_b).status_code, 403)

    def test_salinan_hasil_tautan_di_halaman_ep_ikut_dan_tidak_digandakan(self):
        bukti = self.bukti_a('klon.pdf')
        layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        EvidenceFile.objects.create(
            requirement=self.ep_dua.evidence_reqs.first(), file_url=bukti.file_url,
            file_name='nama lain.pdf')
        paket, isi = self.kelompok()
        self.assertEqual(isi, {'UJI 1 EP a': ['klon.pdf'], 'UJI 1 EP b': ['klon.pdf']})
        self.assertEqual(paket.total, 1)

    def test_sumber_dihapus_ditandai_tanpa_tautan(self):
        bukti = self.bukti_a('hilang.pdf')
        layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        EvidenceFile.objects.filter(pk=bukti.salinan_ep_id).update(sumber_dihapus=True)
        html = self.halaman().content.decode()
        self.assertIn('hilang.pdf', html)
        self.assertIn('Sumber sudah dihapus', html)
        self.assertNotIn(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]), html)
        self.assertIn('Sumber sudah dihapus', teks_pdf(self.pdf().content))

    def test_ep_diurutkan_menurut_angka_pada_kode(self):
        pokja = Category.objects.get(code='LUAR')
        for kode in ('LUAR 10 EP a', 'LUAR 2 EP a'):
            self.kegiatan.ep_terkait.add(self.ep(pokja, kode, 0))
        _, isi = self.kelompok()
        self.assertEqual(list(isi), ['LUAR 2 EP a', 'LUAR 10 EP a'])

    def test_pdf_memuat_nama_jenis_tanggal_tanpa_tautan(self):
        self.tautkan()
        resp = self.pdf()
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertIn('Paket-bukti-', resp['Content-Disposition'])
        self.assertIn('no-store', resp['Cache-Control'])
        teks = teks_pdf(resp.content)
        for isi in ('UJI 1 EP a', 'UJI 1 EP b', 'masalah.pdf', 'pelaksanaan.pdf', 'Notulen',
                    date_format(timezone.localdate(), 'j M Y'), 'DRAF - belum ditetapkan'):
            self.assertIn(isi, teks)
        for terlarang in ('http', 'proker-bukti', '/unduh/'):
            self.assertNotIn(terlarang, teks)
        self.assertNotIn(b'/URI', resp.content)
        self.assertEqual(susun_paket_bukti(self.prog_a, self.kepala_a).nomor, self.prog_a.nomor)

    def test_get_tidak_menulis_data(self):
        self.tautkan()
        hitung = lambda: (BuktiProker.objects.count(), DataUnitTahunan.objects.count(),
                          TorKegiatan.objects.count(), EvidenceFile.objects.count(),
                          KegiatanProker.objects.count())
        awal = hitung()
        self.assertEqual((self.halaman().status_code, self.pdf().status_code), (200, 200))
        self.assertEqual(hitung(), awal)

    def test_bilah_aksi_menautkan_paket_bukti(self):
        html = self.client.get(
            reverse('akreditasi:proker_program_layar', args=[self.prog_a.pk])).content.decode()
        self.assertIn(reverse('akreditasi:proker_paket_bukti', args=[self.prog_a.pk]), html)


class HakBuktiTests(PaketDasar):
    """F8-R36: izin per bukti mengikuti satu aturan yang juga dipakai rute unduh."""

    def setUp(self):
        super().setUp()
        self.tautkan()
        self.rahasia = self.bukti_a('nama-rahasia.pdf')
        asli = layanan.penyaring_akses

        def penyaring(user):
            boleh = asli(user)
            return lambda b: b.pk != self.rahasia.pk and boleh(b)

        tambal = mock.patch.object(layanan, 'penyaring_akses', penyaring)
        tambal.start()
        self.addCleanup(tambal.stop)

    def test_yang_tidak_boleh_dibuka_hanya_terhitung(self):
        paket, isi = self.kelompok()
        self.assertEqual((paket.total, paket.tersembunyi), (2, 1))
        self.assertNotIn('nama-rahasia.pdf', str(isi))
        html = self.halaman().content.decode()
        teks = teks_pdf(self.pdf().content)
        for keluaran in (html, teks):
            self.assertIn(LAIN_1, keluaran)
            self.assertNotIn('nama-rahasia', keluaran)
        self.assertNotIn(reverse('akreditasi:proker_bukti_unduh', args=[self.rahasia.pk]), html)

    def test_ep_yang_hanya_berisi_bukti_tertutup_tidak_disebut_kosong(self):
        BuktiProker.objects.exclude(pk=self.rahasia.pk).delete()
        paket, _ = self.kelompok()
        self.assertEqual(paket.tanpa_bukti, 0)
        self.assertNotIn('data-ep-kosong', self.halaman().content.decode())

    def test_rute_unduh_memakai_aturan_yang_sama(self):
        url = reverse('akreditasi:proker_bukti_unduh', args=[self.rahasia.pk])
        self.assertEqual(self.client.get(url).status_code, 403)


class PaketBesarTests(PaketDasar):
    def isi_banyak(self, jumlah, mulai=0):
        BuktiProker.objects.bulk_create([
            BuktiProker(
                jenis='NOTULEN', nama=f'bukti-{n:04d} notulen rapat koordinasi mutu.pdf',
                path=f'proker-bukti/{n}.pdf', file_url=f'{AWAN}proker-bukti/{n}.pdf',
                pelaksanaan=self.pelaksanaan)
            for n in range(mulai, mulai + jumlah)])

    def test_jumlah_kueri_tetap(self):
        self.tautkan()
        self.halaman()  # pemanasan cache
        jumlah = []
        for tambahan in (3, 120):
            self.isi_banyak(tambahan, mulai=len(jumlah) * 500)
            with CaptureQueriesContext(connection) as halaman:
                self.assertEqual(self.halaman().status_code, 200)
            with CaptureQueriesContext(connection) as pdf:
                self.assertEqual(self.pdf().status_code, 200)
            jumlah.append((len(halaman), len(pdf)))
        self.assertEqual(jumlah[0], jumlah[1])

    def test_dibagi_per_halaman_bila_lebih_dari_200(self):
        self.kegiatan.ep_terkait.add(self.ep_satu, self.ep_dua)
        self.isi_banyak(100)  # 200 baris tercetak
        self.assertNotIn('data-halaman', self.halaman().content.decode())
        self.isi_banyak(1, mulai=100)  # 101 bukti, 202 baris
        self.assertEqual(self.halaman().content.decode().count('data-butir='), 200)
        self.isi_banyak(100, mulai=101)
        satu, tiga = (self.halaman(hal=n).content.decode() for n in (1, 3))
        self.assertEqual(satu.count('data-butir='), 200)
        self.assertEqual(tiga.count('data-butir='), 2)  # 201 bukti x 2 EP = 402 baris
        self.assertIn('data-halaman', satu)
        self.assertIn('?hal=2#ep-', satu)  # daftar EP menunjuk halaman tempat EP itu mulai

    def test_jumlah_kueri_tetap_dengan_semua_pemilik_dan_salinan_ep(self):
        tahun = self.prog_a.tahun
        masalah = self.masalah(self.prog_a)
        masalah.ep_terkait.add(self.ep_satu)
        self.kegiatan.ep_terkait.add(self.ep_dua)
        pemilik = (
            {'program': self.prog_a}, {'masalah': masalah},
            {'tor': TorKegiatan.objects.create(kegiatan=self.kegiatan)}, {},
            {'rapat': RapatMonev.objects.create(
                program=self.prog_a, jenis='BULANAN', tahun=tahun, bulan=1,
                tanggal=timezone.localdate())},
            {'data_unit': DataUnitTahunan.objects.create(unit=self.unit_a, tahun=tahun - 1)})

        def isi(putaran):
            for n, milik in enumerate(pemilik):
                if milik:
                    milik = {'pelaksanaan': None, **milik}
                bukti = self.bukti_a(f'p{putaran}-{n}.pdf', **milik)
                layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)

        def ukur():
            with CaptureQueriesContext(connection) as halaman:
                self.assertEqual(self.halaman().status_code, 200)
            with CaptureQueriesContext(connection) as pdf:
                self.assertEqual(self.pdf().status_code, 200)
            return len(halaman), len(pdf)

        isi(1)
        self.halaman()  # pemanasan cache
        sedikit = ukur()
        for putaran in range(2, 7):
            isi(putaran)
        self.assertEqual(ukur(), sedikit)
        self.assertEqual(kumpulkan_bukti(self.prog_a, self.kepala_a).total, 36)

    def test_nilai_hal_yang_salah_tetap_menampilkan_halaman(self):
        self.kegiatan.ep_terkait.add(self.ep_satu, self.ep_dua)
        self.isi_banyak(101)
        for nilai, nomor in (('abc', 1), ('', 1), ('-1', 2), ('0', 2), ('999', 2), ('1.5', 1)):
            with self.subTest(hal=nilai):
                resp = self.halaman(hal=nilai)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.context['halaman'].number, nomor)

    def test_kalimat_halaman_memakai_konstanta_layanan(self):
        self.kegiatan.ep_terkait.add(self.ep_dua)
        bukti = self.bukti_a('hilang.pdf', pelaksanaan=None, program=self.prog_a)
        layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        EvidenceFile.objects.filter(pk=BuktiProker.objects.get(pk=bukti.pk).salinan_ep_id).update(
            sumber_dihapus=True)
        self.bukti_a('lepas.pdf', pelaksanaan=None, program=self.prog_a)
        modul = 'akreditasi.proker_services.paket_bukti.'
        with mock.patch(modul + 'BELUM_ADA_BUKTI', 'Kalimat-kosong'), \
                mock.patch(modul + 'BELUM_TERTAUT', 'Kalimat-tanpa-EP'), \
                mock.patch(modul + 'SUMBER_DIHAPUS', 'Kalimat-terhapus'):
            html = self.halaman().content.decode()
        for teks in ('Kalimat-kosong', 'Kalimat-tanpa-EP', 'Kalimat-terhapus'):
            self.assertIn(teks, html)

    def test_seribu_bukti_di_bawah_4_mb(self):
        self.kegiatan.ep_terkait.add(self.ep_satu, self.ep_dua)
        self.isi_banyak(1000)
        pdf = self.pdf().content
        self.assertLess(len(pdf), 4 * 1024 * 1024)
        self.assertLess(len(self.halaman().content), 4 * 1024 * 1024)
        teks = teks_pdf(pdf)
        self.assertIn('bukti-0000', teks)
        self.assertIn('bukti-0999', teks)
