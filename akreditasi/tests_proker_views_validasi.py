"""Tes layar Tahap 2: validasi data (PMKP 5), berita acara PDF, dan grading insiden (Task 4.4)."""
import datetime as dt
from unittest import mock

from django.contrib.messages import get_messages
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from akreditasi.proker_akses import bisa_jadi_pengumpul, calon_pengumpul
from akreditasi.proker_models import (
    BuktiProker, DataUnitTahunan, PenugasanPMKP, ValidasiDataIndikator,
)
from akreditasi.proker_services import validasi
from akreditasi.proker_services.bav_pdf import bav_pdf
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan
from akreditasi.tests_utils import make_unit, make_user

HARI_INI = dt.date(2028, 6, 1)


class ValidasiViewDasar(TestCase):
    def setUp(self):
        patcher = mock.patch('django.utils.timezone.localdate', return_value=HARI_INI)
        patcher.start()
        self.addCleanup(patcher.stop)
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        self.l1 = make_unit('T44-DIR', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('T44-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('T44-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('T44-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.lain = make_unit('T44-B', 'Bangsal B', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.kepala_irin = make_user('t44_kepala_irin', 'KEPALA_UNIT', unit=self.l3)
        self.kepala = make_user('t44_kepala_a', 'KEPALA_UNIT', unit=self.l4)
        self.kepala_lain = make_user('t44_kepala_b', 'KEPALA_UNIT', unit=self.lain)
        self.validator = self.petugas('t44_validator', 'VALIDATOR_DATA', self.l3)
        self.pengumpul = self.petugas('t44_pengumpul', 'PENGUMPUL_DATA', self.l4)
        self.prog = buat_program(self.l4, 2028, self.kepala)
        self.prog_lain = buat_program(self.lain, 2028, self.kepala_lain)
        self.ind = self.indikator('T44-1', self.l4)
        self.ind_lain = self.indikator('T44-9', self.lain)
        for bulan in (1, 2, 3, 4):
            CatatanIndikator.objects.create(
                indikator=self.ind, tahun=2027, bulan=bulan,
                nilai_numerator=80 if bulan == 4 else 50, nilai_denominator=100)

    def petugas(self, nama, peran, unit):
        user = make_user(nama, 'STAF_NAKES', unit=unit)
        PenugasanPMKP.objects.create(user=user, unit=unit, peran=peran)
        return user

    def indikator(self, kode, unit):
        return IndikatorMutu.objects.create(
            nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=unit, jenis='IMU',
            dimensi_mutu='KESELAMATAN', numerator='n', denominator='d', target_nilai=80)

    def layar(self, program=None, **params):
        return self.client.get(
            reverse('akreditasi:proker_program_layar', args=[(program or self.prog).pk]),
            {'tahap': 2, **params})

    def url_catat(self, program=None):
        return reverse('akreditasi:proker_validasi_catat', args=[(program or self.prog).pk])

    def isian(self, **kw):
        data = {'indikator': self.ind.pk, 'bulan': '4', 'pemicu': 'RUTIN', 'populasi': '100',
                'sesuai': '30', 'pengumpul': self.pengumpul.pk, 'catatan': 'Catatan uji'}
        data.update(kw)
        return data

    def catat_lonjakan(self, **kw):
        data = dict(
            pemicu='LONJAKAN', validator=self.validator, pengumpul=self.pengumpul,
            penjelasan_kasus=[{'kasus': 'K<1> & "x"', 'bukti': 'B' * 3000, 'penyebab': 'P ' * 3000,
                               'jumlah': 80}])
        data.update(kw)
        return validasi.catat_validasi(self.ind, 2027, 4, **data)

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]

    def insiden(self, unit=None, **kw):
        data = dict(
            unit=unit or self.l4, tanggal_kejadian=dt.date(2027, 3, 3), jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='Kamar Ny. Rahasia',
            deskripsi_kejadian='Pasien bernama Rahasia jatuh')
        data.update(kw)
        return InsidenKeselamatan.objects.create(**data)


class AksesTests(ValidasiViewDasar):
    def test_validasi_dan_bav_unit_lain_403(self):  # RF-1
        v = self.catat_lonjakan()
        self.client.force_login(self.kepala_lain)
        self.assertEqual(self.layar().status_code, 403)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_validasi_daftar', args=[self.prog.pk])).status_code, 403)
        self.assertEqual(self.client.post(self.url_catat(), self.isian()).status_code, 403)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_validasi_bav', args=[v.pk])).status_code, 403)
        self.assertEqual(self.client.post(
            reverse('akreditasi:proker_validasi_sahkan', args=[v.pk])).status_code, 403)
        v.refresh_from_db()
        self.assertEqual(v.status, 'MENUNGGU_PENGESAHAN')
        self.assertEqual(ValidasiDataIndikator.objects.count(), 1)

    def test_indikator_bukan_milik_program_404(self):
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian(indikator=self.ind_lain.pk))
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(ValidasiDataIndikator.objects.count(), 0)

    def test_pencatatan_tanpa_penugasan_validator_403(self):
        self.client.force_login(self.kepala)
        self.assertEqual(self.client.post(self.url_catat(), self.isian()).status_code, 403)
        html = self.layar().content.decode()
        self.assertNotIn('data-form-validasi', html)
        self.assertIn('data-matriks-validasi', html)

    def test_rute_lama_mengalihkan_ke_tahap_2(self):
        self.client.force_login(self.kepala)
        resp = self.client.get(reverse('akreditasi:proker_validasi_daftar', args=[self.prog.pk]))
        self.assertRedirects(resp, f'/proker/program/{self.prog.pk}/?tahap=2',
                             fetch_redirect_response=False)

    def test_get_validasi_tidak_membuat_baris(self):  # RF-5
        self.catat_lonjakan()
        self.client.force_login(self.validator)
        hitung = lambda: (ValidasiDataIndikator.objects.count(), DataUnitTahunan.objects.count(),
                          IndikatorMutu.objects.count(), CatatanIndikator.objects.count())
        sebelum = hitung()
        for params in ({}, {'indikator': self.ind.pk, 'bulan': 4}, {'acak': 1, 'indikator': self.ind.pk, 'bulan': 4}):
            self.assertEqual(self.layar(**params).status_code, 200)
        self.assertEqual(hitung(), sebelum)


class CatatTests(ValidasiViewDasar):
    def test_validasi_rutin_tercatat(self):
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian())
        self.assertRedirects(resp, f'/proker/program/{self.prog.pk}/?tahap=2',
                             fetch_redirect_response=False)
        v = ValidasiDataIndikator.objects.get()
        self.assertEqual((v.tahun, v.bulan, v.validator, v.status), (2027, 4, self.validator, 'TERVALIDASI'))
        self.assertIn(v.nomor_berita_acara, ' '.join(self.pesan(resp)))

    def test_berlaku_pada_status_program_apa_pun(self):
        type(self.prog).objects.filter(pk=self.prog.pk).update(status='DITETAPKAN')
        self.client.force_login(self.validator)
        self.client.post(self.url_catat(), self.isian())
        self.assertEqual(ValidasiDataIndikator.objects.count(), 1)

    def test_pengumpul_sama_ditolak_dengan_pesan(self):
        PenugasanPMKP.objects.create(user=self.validator, unit=self.l4, peran='PENGUMPUL_DATA')
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian(
            pengumpul=self.validator.pk, catatan='Isian yang harus bertahan'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.pesan(resp), ['Validator tidak boleh sama dengan pengumpul data.'])
        html = resp.content.decode()
        self.assertIn('Isian yang harus bertahan', html)
        self.assertIn('value="30"', html)
        self.assertEqual(ValidasiDataIndikator.objects.count(), 0)

    def test_pengguna_login_tidak_ditawarkan_sebagai_pengumpul(self):
        PenugasanPMKP.objects.create(user=self.validator, unit=self.l4, peran='PENGUMPUL_DATA')
        self.client.force_login(self.validator)
        konteks = self.layar().context
        pilihan = [pk for pk, _ in konteks['pengumpul_pilihan']]
        self.assertEqual(sorted(pilihan), sorted([self.pengumpul.pk, self.kepala.pk]))

    def test_calon_pengumpul_sama_dengan_aturan_akses(self):
        calon = calon_pengumpul([self.l4.pk])
        for user in (self.kepala, self.pengumpul, self.validator, self.kepala_irin):
            self.assertEqual(user.pk in {u.pk for u in calon}, bisa_jadi_pengumpul(user, self.l4))

    def test_isian_tidak_terbaca_menjadi_pesan(self):
        self.client.force_login(self.validator)
        for kw in ({'bulan': 'x'}, {'populasi': 'seratus'}, {'pengumpul': 'x'}, {'indikator': ''},
                   {'pemicu': 'PERUBAHAN_DEFINISI', 'periode_mulai': '31-31', 'periode_selesai': ''},
                   {'pemicu': 'LONJAKAN', 'kasus': ['A'], 'bukti': ['B'], 'penyebab': ['C'],
                    'jumlah': ['banyak']},
                   {'catatan': 'x', 'sesuai': ''}):
            resp = self.client.post(self.url_catat(), self.isian(**kw))
            self.assertEqual(resp.status_code, 200, kw)
            self.assertTrue(self.pesan(resp), kw)
        self.assertEqual(ValidasiDataIndikator.objects.count(), 0)

    def test_kasus_dikelompokkan_lalu_disahkan_kepala_induk(self):
        self.client.force_login(self.validator)
        self.client.post(self.url_catat(), self.isian(
            pemicu='LONJAKAN', populasi='', sesuai='', kasus=['Kelompok A', 'Kelompok B', ''],
            jumlah=['50', '30', ''], bukti=['Rekam', 'Register', ''], penyebab=['Musim', 'Rujukan', '']))
        v = ValidasiDataIndikator.objects.get()
        self.assertEqual((v.sesuai, v.sampel, v.status), (80, 80, 'MENUNGGU_PENGESAHAN'))
        self.assertEqual([k['jumlah'] for k in v.penjelasan_kasus], [50, 30])
        url = reverse('akreditasi:proker_validasi_sahkan', args=[v.pk])

        # Validator bukan kepala induk: pesan, tidak berubah, dan tombol tidak ditawarkan.
        self.assertNotIn('data-form-sahkan', self.layar().content.decode())
        resp = self.client.post(url, {'program': self.prog.pk})
        self.assertIn('kepala unit induk', ' '.join(self.pesan(resp)))
        v.refresh_from_db()
        self.assertEqual(v.status, 'MENUNGGU_PENGESAHAN')

        self.client.force_login(self.kepala_irin)
        self.assertIn('data-form-sahkan', self.layar().content.decode())
        resp = self.client.post(url, {'program': self.prog.pk})
        self.assertRedirects(resp, f'/proker/program/{self.prog.pk}/?tahap=2',
                             fetch_redirect_response=False)
        v.refresh_from_db()
        self.assertEqual((v.status, v.disahkan_oleh), ('TERVALIDASI', self.kepala_irin))

    def test_data_berubah_diberi_keterangan_tanpa_tombol_sahkan(self):
        v = self.catat_lonjakan()
        CatatanIndikator.objects.filter(indikator=self.ind, bulan=4).update(nilai_numerator=81)
        self.client.force_login(self.kepala_irin)
        resp = self.layar()
        html = resp.content.decode()
        self.assertIn('Data berubah setelah divalidasi', html)
        self.assertNotIn('data-form-sahkan', html)
        self.assertIn(reverse('akreditasi:proker_validasi_bav', args=[v.pk]), html)
        baris, = resp.context['riwayat']
        self.assertEqual(baris['status_periode'], 'BELUM_DIVALIDASI')

    def test_sampel_acak_menampilkan_seed_dan_id(self):
        self.client.force_login(self.validator)
        with mock.patch.object(validasi, 'sampel_acak_rme',
                               return_value={'seed': '12345', 'kunjungan_ids': [7001, 7002]}):
            html = self.layar(acak=1, indikator=self.ind.pk, bulan=4).content.decode()
        self.assertIn('data-sampel-acak', html)
        self.assertIn('12345', html)
        self.assertIn('7001, 7002', html)

    def test_dokumen_data_tahun_data_dapat_diunduh(self):
        data = DataUnitTahunan.objects.create(unit=self.l4, tahun=2027)
        bukti = BuktiProker.objects.create(
            jenis='LAINNYA', nama='sumber.pdf', file_url='https://berkas.example/x.pdf', data_unit=data)
        self.client.force_login(self.kepala)
        self.assertIn(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]),
                      self.layar().content.decode())


class BavTests(ValidasiViewDasar):
    def test_bav_pdf_header_dan_nomor(self):
        v = self.catat_lonjakan(catatan='Catatan <b & panjang ' * 800)
        validasi.sahkan_validasi(v, self.kepala_irin)
        self.client.force_login(self.kepala)
        resp = self.client.get(reverse('akreditasi:proker_validasi_bav', args=[v.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertTrue(resp.content.startswith(b'%PDF'))
        self.assertIn(f'{v.nomor_berita_acara}.pdf', resp['Content-Disposition'])

    def test_bav_memuat_isi_yang_diwajibkan(self):
        v = self.catat_lonjakan(penjelasan_kasus=[
            {'kasus': 'Kelompok <A>', 'bukti': 'Rekam & register', 'penyebab': 'Musim', 'jumlah': 80}],
            seed_acak='998877')
        validasi.sahkan_validasi(v, self.kepala_irin)
        with mock.patch('reportlab.rl_config.pageCompression', 0):
            isi = bav_pdf(v).decode('latin-1')
        for teks in (v.nomor_berita_acara, 'Bangsal A', 'T44-1', 'April 2027', 'Lonjakan capaian',
                     'Verifikasi kasus', '80 dari 80', 'Kelompok <', 'Rekam & register',
                     'Menunggu pengesahan', 't44_validator', 't44_pengumpul', 't44_kepala_irin',
                     '998877'):
            self.assertIn(teks, isi)


class GradingTests(ValidasiViewDasar):
    def url(self, insiden):
        return reverse('akreditasi:proker_insiden_grading', args=[insiden.pk])

    def test_grading_hanya_kepala(self):
        insiden = self.insiden()
        for user in (self.validator, self.pengumpul, self.kepala_lain):
            self.client.force_login(user)
            resp = self.client.post(self.url(insiden), {'grading': 'MERAH', 'program': self.prog.pk})
            self.assertEqual(resp.status_code, 403)
        self.client.force_login(self.validator)
        self.assertNotIn('data-form-grading', self.layar().content.decode())
        for user in (self.kepala, self.kepala_irin):
            self.client.force_login(user)
            self.assertIn('data-form-grading', self.layar().content.decode())
        self.client.force_login(self.kepala)
        resp = self.client.post(self.url(insiden), {'grading': 'KUNING', 'program': self.prog.pk})
        self.assertRedirects(resp, f'/proker/program/{self.prog.pk}/?tahap=2',
                             fetch_redirect_response=False)
        insiden.refresh_from_db()
        self.assertEqual((insiden.grading, insiden.grading_oleh), ('KUNING', self.kepala))

    def test_grading_kosong_menjadi_pesan_dan_tanpa_unit_403(self):
        self.client.force_login(self.kepala)
        resp = self.client.post(self.url(self.insiden()), {'grading': '', 'program': self.prog.pk})
        self.assertIn('Pilih grading risiko', ' '.join(self.pesan(resp)))
        tanpa = self.insiden()
        InsidenKeselamatan.objects.filter(pk=tanpa.pk).update(unit=None)
        self.assertEqual(self.client.post(self.url(tanpa), {'grading': 'BIRU'}).status_code, 403)

    def test_daftar_insiden_tanpa_identitas_dengan_ketepatan(self):
        kini = timezone.now()
        self.insiden(diketahui_at=kini - dt.timedelta(hours=72), dilaporkan_at=kini,
                     status_investigasi='SELESAI', grading='BIRU', grading_at=kini)
        self.insiden(tanggal_kejadian=dt.date(2026, 3, 3), jenis_insiden='KNC')
        self.insiden(jenis_insiden='KEJADIAN_LAIN')
        self.client.force_login(self.kepala)
        resp = self.layar()
        html = resp.content.decode()
        self.assertNotIn('Rahasia', html)
        self.assertEqual(len(resp.context['daftar_insiden']), 1)
        self.assertIn('Terlambat lapor', html)
        self.assertIn('Waktu selesai tidak tercatat', html)


class KueriTests(ValidasiViewDasar):
    def test_jumlah_kueri_tidak_tumbuh_dengan_indikator_dan_insiden(self):
        self.catat_lonjakan()
        self.insiden()
        self.client.force_login(self.kepala_irin)
        self.layar()
        with CaptureQueriesContext(connection) as awal:
            self.layar()
        for n in range(2, 7):
            ind = self.indikator(f'T44-{n}', self.l4)
            CatatanIndikator.objects.create(
                indikator=ind, tahun=2027, bulan=2, nilai_numerator=1, nilai_denominator=2)
            self.insiden()
        with CaptureQueriesContext(connection) as akhir:
            self.layar()
        self.assertEqual(len(akhir), len(awal))
