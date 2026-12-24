"""Tes layanan Tahap 8: realisasi kegiatan, tenggat, UANG, rapat monev, dan buktinya."""
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    BuktiProker, KegiatanProker, PelaksanaanKegiatan, ProgramKerja, RapatMonev,
)
from akreditasi.proker_services import bukti, pelaksanaan as layanan
from akreditasi.proker_services import kegiatan as layanan_kegiatan
from akreditasi.proker_services.program import warisan
from akreditasi.tests_unggah_langsung import PDF, Dasar as DasarUnggah
from akreditasi.tests_utils import make_unit, make_user


def waktu(*args):
    """Saat tertentu dalam waktu lokal."""
    return timezone.make_aware(datetime(*args))


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('PL-A', 'Unit A', jenjang_proker=4)
        cls.lain = make_unit('PL-B', 'Unit B', jenjang_proker=4)
        cls.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=cls.unit, tahun=2027, nomor='PL/001', status='DITETAPKAN')
        cls.kegiatan = KegiatanProker.objects.create(
            program=cls.program, rincian='Rapat mutu', jadwal_bulan=[1, 2, 3, 12])
        cls.kepala = make_user('pl_kepala', 'KEPALA_UNIT', unit=cls.unit)
        cls.kepala_lain = make_user('pl_kepala_b', 'KEPALA_UNIT', unit=cls.lain)

    def setUp(self):
        self.pada(2027, 3, 10, 9)

    def pada(self, *args):
        """Bekukan jam aplikasi pada waktu lokal tertentu."""
        tiruan = mock.patch('django.utils.timezone.now', return_value=waktu(*args))
        tiruan.start()
        self.addCleanup(tiruan.stop)

    def catat(self, bulan=2, status='DILAKUKAN', **isi):
        if status == 'DILAKUKAN':
            isi.setdefault('tanggal', date(2027, 2, 5))
        return layanan.catat_pelaksanaan(self.kegiatan, bulan, status, self.kepala, **isi)

    def log(self, model):
        return AuditLog.objects.filter(model_name=model).order_by('pk')

    def bukti(self, pemilik, jenis):
        return BuktiProker.objects.create(jenis=jenis, nama=jenis, pelaksanaan=pemilik)


class TenggatTests(Dasar):
    def test_tenggat_tanggal_5(self):
        self.assertFalse(layanan.terlambat(2027, 1, date(2027, 2, 5)))
        self.assertTrue(layanan.terlambat(2027, 1, date(2027, 2, 6)))
        self.assertFalse(layanan.terlambat(2027, 12, date(2028, 1, 5)))
        self.assertTrue(layanan.terlambat(2027, 12, date(2028, 1, 6)))

    def test_terlambat_dari_pencatatan_pertama_waktu_lokal(self):
        # 6 Februari 00.30 WIB masih 5 Februari menurut UTC.
        self.pada(2027, 2, 6, 0, 30)
        self.assertTrue(layanan.pelaksanaan_terlambat(self.catat(bulan=1)))

    def test_koreksi_tidak_menjadikan_terlambat(self):
        self.pada(2027, 3, 5, 23)
        pertama = self.catat()
        self.pada(2027, 3, 20, 8)
        kedua = self.catat(catatan='Ditambah catatan', realisasi_biaya=1000)
        self.assertEqual(kedua.pk, pertama.pk)
        self.assertFalse(layanan.pelaksanaan_terlambat(kedua))

    def test_tidak_dilakukan_menjadi_dilakukan_pencatatan_baru(self):
        self.pada(2027, 3, 5, 9)
        self.catat(status='TIDAK_DILAKUKAN', alasan='Libur')
        self.pada(2027, 3, 20, 8)
        hasil = self.catat()
        hasil.refresh_from_db()
        self.assertEqual(hasil.waktu, waktu(2027, 3, 20, 8))
        self.assertTrue(layanan.pelaksanaan_terlambat(hasil))


class CatatPelaksanaanTests(Dasar):
    def test_tidak_dilakukan_wajib_alasan(self):
        for alasan in ('', '  ', '\x00'):
            with self.subTest(alasan=alasan), self.assertRaises(ValidationError) as ctx:
                self.catat(status='TIDAK_DILAKUKAN', alasan=alasan)
            self.assertIn('alasan', ctx.exception.message_dict)
        self.assertFalse(PelaksanaanKegiatan.objects.exists())

    def test_bulan_di_luar_jadwal_ditolak(self):
        self.pada(2027, 12, 31, 9)
        for bulan in (4, 0, 13, 'x', None):
            with self.subTest(bulan=bulan), self.assertRaises(ValidationError) as ctx:
                self.catat(bulan=bulan)
            self.assertIn('bulan', ctx.exception.message_dict)
        self.assertFalse(PelaksanaanKegiatan.objects.exists())

    def test_bulan_belum_dimulai_ditolak(self):
        self.pada(2027, 2, 28, 23)
        with self.assertRaisesMessage(ValidationError, 'belum dimulai'):
            self.catat(bulan=3)
        self.pada(2027, 3, 1, 0, 30)  # masih Februari menurut UTC
        self.assertEqual(self.catat(bulan=3).bulan, 3)

    def test_dilakukan_wajib_tanggal_tidak_di_masa_depan(self):
        for tanggal in (None, '', date(2027, 3, 11), 'kemarin', '2027-02-30'):
            with self.subTest(tanggal=tanggal), self.assertRaises(ValidationError) as ctx:
                self.catat(tanggal=tanggal)
            self.assertIn('tanggal', ctx.exception.message_dict)
        # Hari ini sah, juga di luar bulan jadwalnya, dan boleh berupa teks formulir.
        self.assertEqual(self.catat(tanggal='2027-03-10').tanggal, date(2027, 3, 10))

    def test_biaya_tidak_terbaca_atau_negatif_menjadi_pesan(self):
        for biaya in ('seribu', 'NaN', -1):
            with self.subTest(biaya=biaya), self.assertRaises(ValidationError) as ctx:
                self.catat(realisasi_biaya=biaya)
            self.assertIn('realisasi_biaya', ctx.exception.message_dict)

    def test_status_tidak_dikenal_ditolak(self):
        with self.assertRaises(ValidationError) as ctx:
            self.catat(status='MUNGKIN')
        self.assertIn('status', ctx.exception.message_dict)

    def test_hanya_program_disetujui_atau_ditetapkan(self):
        for status in ('DRAF', 'DIAJUKAN', 'DIREVIEW', 'DIKEMBALIKAN'):
            ProgramKerja.objects.filter(pk=self.program.pk).update(status=status)
            with self.subTest(status=status), self.assertRaises(layanan.PencatatanDitolak):
                self.catat()
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DISETUJUI')
        self.assertTrue(self.catat().pk)

    def test_tanpa_hak_catat_ditolak(self):
        with self.assertRaises(layanan.PencatatanDitolak):
            layanan.catat_pelaksanaan(
                self.kegiatan, 2, 'DILAKUKAN', self.kepala_lain, tanggal=date(2027, 2, 5))
        self.assertFalse(PelaksanaanKegiatan.objects.exists())

    def test_kirim_ulang_identik_tidak_menggandakan(self):
        isi = {'realisasi_biaya': '1500', 'catatan': 'Lancar'}
        pertama = self.catat(**isi)
        self.assertEqual(self.catat(**isi).pk, pertama.pk)
        self.assertEqual(PelaksanaanKegiatan.objects.count(), 1)
        self.assertEqual([x.aksi for x in self.log('PelaksanaanKegiatan')], ['CREATE'])

    def test_koreksi_mencatat_nilai_lama_dan_baru(self):
        pertama = self.catat(realisasi_biaya=1500)
        kedua = self.catat(status='TIDAK_DILAKUKAN', alasan='Salah isi', tanggal=date(2027, 2, 5),
                           realisasi_biaya=1500)
        self.assertEqual(kedua.pk, pertama.pk)
        kedua.refresh_from_db()
        self.assertEqual((kedua.status, kedua.alasan, kedua.tanggal, kedua.realisasi_biaya),
                         ('TIDAK_DILAKUKAN', 'Salah isi', None, None))
        log = self.log('PelaksanaanKegiatan').last()
        self.assertEqual((log.aksi, log.user), ('UPDATE', self.kepala))
        for teks in ('Status: DILAKUKAN -> TIDAK_DILAKUKAN', 'Tanggal Pelaksanaan: 2027-02-05 -> -',
                     'Realisasi Biaya: 1500.00 -> -', 'Alasan: - -> Salah isi'):
            self.assertIn(teks, log.detail)


class UangTests(Dasar):
    def test_uang_lengkap_butuh_4_jenis(self):
        p = self.catat()
        for jenis in ('UNDANGAN', 'ABSENSI', 'MATERI', 'LAPORAN', 'LAINNYA'):
            self.bukti(p, jenis)
        self.assertEqual(layanan.status_uang(p), {
            'UNDANGAN': True, 'ABSENSI': True, 'MATERI': True, 'NOTULEN': False,
            'lengkap': False})
        self.bukti(p, 'NOTULEN')
        self.assertIs(layanan.status_uang(p)['lengkap'], True)

    def test_ringkasan_hanya_yang_dilakukan_dengan_satu_kueri(self):
        self.assertEqual(layanan.ringkasan_uang(self.program), {})
        lengkap = self.catat(bulan=1)
        for jenis in ('UNDANGAN', 'ABSENSI', 'MATERI', 'NOTULEN', 'NOTULEN'):
            self.bukti(lengkap, jenis)
        self.bukti(self.catat(bulan=2), 'ABSENSI')
        self.catat(bulan=3)
        self.bukti(self.catat(bulan=2, status='TIDAK_DILAKUKAN', alasan='x'), 'UNDANGAN')
        with CaptureQueriesContext(connection) as kueri:
            hasil = layanan.ringkasan_uang(self.program)
        self.assertEqual(len(kueri), 1)
        # Bulan 2 dikoreksi menjadi tidak dilakukan, sehingga tidak dihitung.
        self.assertEqual(hasil, {
            'Undangan': '1 dari 2', 'Absensi': '1 dari 2', 'Materi': '1 dari 2',
            'Notulensi': '1 dari 2', 'UANG lengkap': '1 dari 2'})
        self.assertEqual(warisan(self.program)['ringkasan_uang'], hasil)

    def test_ringkasan_tampil_di_panel_kiri(self):
        self.bukti(self.catat(), 'ABSENSI')
        self.client.force_login(self.kepala)
        resp = self.client.get(
            reverse('akreditasi:proker_program_layar', args=[self.program.pk]))
        self.assertContains(resp, '<li>Absensi: 1 dari 1</li>', html=True)
        self.assertContains(resp, '<li>UANG lengkap: 0 dari 1</li>', html=True)

    def test_panel_kiri_pembaca_dan_tanpa_kegiatan_terlaksana(self):
        url = reverse('akreditasi:proker_program_layar', args=[self.program.pk])
        self.client.force_login(make_user('pl_asesor', 'ASESOR'))
        self.catat(status='TIDAK_DILAKUKAN', alasan='Libur')
        resp = self.client.get(url)
        self.assertFalse(resp.context['bisa_tulis'])
        self.assertContains(resp, 'Belum ada ringkasan.')
        self.assertNotContains(resp, 'UANG lengkap')
        self.bukti(self.catat(bulan=1), 'ABSENSI')
        resp = self.client.get(url)
        self.assertContains(resp, '<li>Absensi: 1 dari 1</li>', html=True)
        self.assertNotContains(resp, 'Belum ada ringkasan.')


class JadwalBercatatanTests(Dasar):
    """Sesudah revisi dibuka, bulan yang sudah punya catatan tidak bisa dibuang dari jadwal."""

    def setUp(self):
        super().setUp()
        self.catat(bulan=1)
        self.catat(bulan=3, status='TIDAK_DILAKUKAN', alasan='Libur')
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DRAF')

    def ubah(self, jadwal):
        return layanan_kegiatan.ubah_kegiatan(
            self.program, self.kegiatan.pk, {'jadwal_bulan': jadwal}, self.kepala)

    def jadwal(self):
        self.kegiatan.refresh_from_db()
        return self.kegiatan.jadwal_bulan

    def test_layanan_menyebut_setiap_bulan_yang_dibuang(self):
        with self.assertRaises(ValidationError) as ctx:
            self.ubah([2, 12])
        self.assertEqual(ctx.exception.message_dict, {'jadwal_bulan': [
            'Bulan Januari, Maret sudah punya catatan pelaksanaan, jadi tidak bisa dihapus '
            'dari jadwal.']})
        self.assertEqual(self.jadwal(), [1, 2, 3, 12])

    def test_bulan_tanpa_catatan_boleh_dibuang_dan_ditambah(self):
        self.ubah([1, 3, 7])
        self.assertEqual(self.jadwal(), [1, 3, 7])

    def test_formulir_tahap_7_galat_pada_jadwal_dan_isian_bertahan(self):
        self.client.force_login(self.kepala)
        resp = self.client.post(
            reverse('akreditasi:proker_kegiatan_ubah', args=[self.program.pk, self.kegiatan.pk]),
            {'perspektif': 'PROSES_BISNIS_INTERNAL', 'sasaran_bsc': '', 'program_indikator': '',
             'masalah': '', 'rincian': 'Rincian yang diketik', 'mitigasi': '',
             'kelompok': 'MUTU', 'metode': 'IHT', 'jadwal_bulan': ['2', '3'], 'pj_teks': 'Ns. Uji',
             'kode_ep': ''})
        self.assertEqual(resp.status_code, 200)
        form = resp.context['daftar_kegiatan'][0]['form']
        self.assertEqual(form.errors['jadwal_bulan'], [
            'Bulan Januari sudah punya catatan pelaksanaan, jadi tidak bisa dihapus dari jadwal.'])
        self.assertEqual(form['rincian'].value(), 'Rincian yang diketik')
        self.assertEqual(form['jadwal_bulan'].value(), ['2', '3'])
        self.assertContains(resp, 'Rincian yang diketik')
        self.assertContains(resp, 'data-galat="jadwal_bulan"')
        self.assertEqual(self.jadwal(), [1, 2, 3, 12])


class RapatTests(Dasar):
    def rapat(self, jenis='BULANAN', periode=2, tanggal=date(2027, 3, 4), tahun=2027,
              ringkasan='Capaian dibahas', keputusan='Lanjut', user=None):
        return layanan.catat_rapat(
            self.program, jenis, tahun, periode, tanggal, ringkasan, keputusan,
            user or self.kepala)

    def test_pengingat_rapat_setelah_tanggal_5(self):
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2027, 3, 5)))
        self.assertTrue(layanan.perlu_rapat_bulanan(self.program, date(2027, 3, 6)))
        self.rapat(periode=2)
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2027, 3, 6)))
        self.assertTrue(layanan.perlu_rapat_bulanan(self.program, date(2027, 4, 6)))

    def test_pengingat_januari_dan_tahun_di_luar_program(self):
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2027, 1, 20)))
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2026, 6, 20)))
        self.assertTrue(layanan.perlu_rapat_bulanan(self.program, date(2028, 1, 6)))
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2028, 3, 6)))
        RapatMonev.objects.create(
            program=self.program, jenis='BULANAN', tahun=2027, bulan=12, tanggal=date(2028, 1, 3))
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2028, 1, 6)))

    def test_pengingat_tidak_untuk_program_yang_belum_bisa_mencatat(self):
        self.program.status = 'DRAF'
        self.assertFalse(layanan.perlu_rapat_bulanan(self.program, date(2027, 3, 6)))

    def test_rtm_per_triwulan_unik(self):
        pertama = self.rapat('RTM_TRIWULAN', 1)
        self.assertEqual((pertama.triwulan, pertama.bulan), (1, None))
        self.assertEqual(self.rapat('RTM_TRIWULAN', '1').pk, pertama.pk)
        self.assertEqual([x.aksi for x in self.log('RapatMonev')], ['CREATE'])
        kedua = self.rapat('RTM_TRIWULAN', 1, keputusan='Tambah tenaga')
        self.assertEqual(kedua.pk, pertama.pk)
        self.assertEqual(RapatMonev.objects.get().keputusan, 'Tambah tenaga')
        log = self.log('RapatMonev').last()
        self.assertEqual(log.aksi, 'UPDATE')
        self.assertIn('Keputusan: Lanjut -> Tambah tenaga', log.detail)

    def test_isian_salah_menjadi_pesan(self):
        for kolom, kw in (
                ('jenis', {'jenis': 'TAHUNAN'}), ('tahun', {'tahun': 2028}),
                ('tahun', {'tahun': 'x'}), ('periode', {'periode': 13}),
                ('periode', {'periode': ''}), ('periode', {'jenis': 'RTM_TRIWULAN', 'periode': 5}),
                ('periode', {'periode': 4}),  # April belum dimulai
                ('periode', {'jenis': 'RTM_TRIWULAN', 'periode': 2}),
                ('tanggal', {'tanggal': None}), ('tanggal', {'tanggal': '31/03/2027'}),
                ('tanggal', {'tanggal': date(2027, 3, 11)})):
            with self.subTest(kw=kw), self.assertRaises(ValidationError) as ctx:
                self.rapat(**kw)
            self.assertIn(kolom, ctx.exception.message_dict)
        self.assertFalse(RapatMonev.objects.exists())

    def test_wewenang_dan_status(self):
        with self.assertRaises(layanan.PencatatanDitolak):
            self.rapat(user=self.kepala_lain)
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DIAJUKAN')
        with self.assertRaises(layanan.PencatatanDitolak):
            self.rapat()
        self.assertFalse(RapatMonev.objects.exists())


class BuktiPelaksanaanTests(DasarUnggah):
    """Unggah bukti pelaksanaan dan rapat lewat tiket dan rute formulir biasa."""

    def setUp(self):
        super().setUp()
        ProgramKerja.objects.filter(
            pk__in=[self.program.pk, self.program_lain.pk]).update(status='DITETAPKAN')
        self.pel, self.rapat = self._pemilik(self.program)
        self.pel_lain, self.rapat_lain = self._pemilik(self.program_lain)
        self.client.force_login(self.kepala_a)

    def _pemilik(self, program):
        kegiatan = KegiatanProker.objects.create(
            program=program, rincian='IHT', jadwal_bulan=[1])
        return (
            PelaksanaanKegiatan.objects.create(
                kegiatan=kegiatan, bulan=1, status='DILAKUKAN', tanggal=date(2027, 1, 4)),
            RapatMonev.objects.create(
                program=program, jenis='BULANAN', tahun=2027, bulan=1,
                tanggal=date(2027, 2, 1)))

    def kirim(self, nama_url, **data):
        return self.client.post(
            reverse(f'akreditasi:{nama_url}', args=[self.program.pk]), data)

    def tiket_untuk(self, pemilik, obj, nama='a.pdf', ukuran=len(PDF)):
        return self.kirim('proker_unggah_tiket', pemilik=pemilik, pemilik_id=obj.pk,
                          jenis='MATERI', nama=nama, ukuran=ukuran)

    def test_tiket_lalu_selesai(self):
        for pemilik, obj in (('pelaksanaan', self.pel), ('rapat', self.rapat)):
            with self.subTest(pemilik=pemilik):
                tiket = self.tiket_untuk(pemilik, obj).json()['tiket']
                for _ in range(2):
                    resp = self.kirim('proker_unggah_selesai', pemilik=pemilik,
                                      pemilik_id=obj.pk, jenis='MATERI', tiket=tiket)
                    self.assertEqual(resp.status_code, 200)
                self.assertEqual(obj.bukti.get().jenis, 'MATERI')
                self.assertEqual(bukti.unit_pemilik(obj.bukti.get()), self.unit)

    def test_rute_formulir_biasa(self):
        hasil = {'success': True, 'path': 'p', 'url': 'u'}
        with mock.patch.object(bukti, 'upload_to_supabase_storage', return_value=hasil):
            resp = self.kirim(
                'proker_bukti_unggah', pemilik='pelaksanaan', pemilik_id=self.pel.pk,
                jenis='ABSENSI', berkas=SimpleUploadedFile('a.pdf', PDF))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.pel.bukti.get().jenis, 'ABSENSI')

    def test_video_boleh_untuk_pelaksanaan_bukan_rapat(self):
        self.assertEqual(self.tiket_untuk('pelaksanaan', self.pel, 'a.mp4').status_code, 200)
        resp = self.tiket_untuk('rapat', self.rapat, 'a.mp4')
        self.assertEqual(resp.status_code, 400)
        video = bukti.BerkasTersimpan(path='v', url='u', nama='a.MP4', ukuran=9, content_type='')
        with self.assertRaises(bukti.BuktiDitolak):
            bukti.catat_bukti(video, 'MATERI', self.rapat, self.kepala_a)
        self.assertTrue(bukti.catat_bukti(video, 'MATERI', self.pel, self.kepala_a).pk)

    def test_layanan_menolak_sebelum_menyentuh_penyimpanan(self):
        with mock.patch.object(bukti, 'upload_to_supabase_storage') as simpan:
            with self.assertRaises(bukti.BuktiDitolak):
                bukti.unggah_bukti(
                    SimpleUploadedFile('a.pdf', PDF), 'MATERI', self.pel, self.kepala_b)
            ProgramKerja.objects.filter(pk=self.program.pk).update(status='DRAF')
            for obj in (self.pel, self.rapat):
                with self.assertRaises(bukti.BuktiDitolak):
                    bukti.unggah_bukti(
                        SimpleUploadedFile('a.pdf', PDF), 'MATERI', obj, self.kepala_a)
        simpan.assert_not_called()
        self.assertFalse(BuktiProker.objects.exists())

    def test_tidak_dilakukan_menolak_bukti_baru(self):
        kalimat = 'dicatat tidak dilakukan'
        lama = BuktiProker.objects.create(jenis='LAINNYA', nama='lama', pelaksanaan=self.pel)
        tiket = self.tiket_untuk('pelaksanaan', self.pel).json()['tiket']
        PelaksanaanKegiatan.objects.filter(pk=self.pel.pk).update(
            status='TIDAK_DILAKUKAN', alasan='Libur', tanggal=None)

        for resp in (
                self.tiket_untuk('pelaksanaan', self.pel),
                self.kirim('proker_unggah_selesai', pemilik='pelaksanaan',
                           pemilik_id=self.pel.pk, jenis='MATERI', tiket=tiket)):
            self.assertEqual(resp.status_code, 400)
            self.assertIn(kalimat, resp.json()['error'])

        with mock.patch.object(bukti, 'upload_to_supabase_storage') as simpan:
            resp = self.kirim(
                'proker_bukti_unggah', pemilik='pelaksanaan', pemilik_id=self.pel.pk,
                jenis='ABSENSI', berkas=SimpleUploadedFile('a.pdf', PDF))
            with self.assertRaisesMessage(bukti.BuktiDitolak, kalimat):
                bukti.unggah_bukti(
                    SimpleUploadedFile('a.pdf', PDF), 'MATERI', self.pel, self.kepala_a)
        simpan.assert_not_called()
        self.assertEqual(resp.status_code, 302)
        pesan = [str(m) for m in get_messages(resp.wsgi_request)]
        self.assertEqual(len(pesan), 1)
        self.assertIn(kalimat, pesan[0])
        self.assertEqual(list(self.pel.bukti.all()), [lama])

    def test_tiket_lalu_revisi_dibuka_selesai_ditolak(self):
        for pemilik, obj in (('pelaksanaan', self.pel), ('rapat', self.rapat)):
            with self.subTest(pemilik=pemilik):
                ProgramKerja.objects.filter(pk=self.program.pk).update(status='DITETAPKAN')
                tiket = self.tiket_untuk(pemilik, obj).json()['tiket']
                ProgramKerja.objects.filter(pk=self.program.pk).update(status='DRAF')
                resp = self.kirim('proker_unggah_selesai', pemilik=pemilik, pemilik_id=obj.pk,
                                  jenis='MATERI', tiket=tiket)
                self.assertEqual(resp.status_code, 403)
        self.assertFalse(BuktiProker.objects.exists())

    def test_milik_program_lain_404(self):
        for pemilik, obj in (('pelaksanaan', self.pel_lain), ('rapat', self.rapat_lain)):
            with self.subTest(pemilik=pemilik):
                self.assertEqual(self.tiket_untuk(pemilik, obj).status_code, 404)
        self.assertFalse(BuktiProker.objects.exists())

    def test_di_luar_lingkup_atau_status_403(self):
        self.client.force_login(self.kepala_b)
        self.assertEqual(self.tiket_untuk('pelaksanaan', self.pel).status_code, 403)
        self.client.force_login(self.kepala_a)
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DRAF')
        for pemilik, obj in (('pelaksanaan', self.pel), ('rapat', self.rapat)):
            with self.subTest(pemilik=pemilik):
                self.assertEqual(self.tiket_untuk(pemilik, obj).status_code, 403)
        self.post.assert_not_called()
