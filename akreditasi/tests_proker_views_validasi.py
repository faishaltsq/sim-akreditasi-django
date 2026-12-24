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
from akreditasi.proker_akses import (
    bisa_jadi_pengumpul, bisa_setujui, bisa_validasi, calon_pengumpul, unit_disetujui,
    unit_divalidasi,
)
from akreditasi.proker_models import (
    BuktiProker, DataUnitTahunan, PenugasanPMKP, ProgramIndikator, ValidasiDataIndikator,
)
from akreditasi.proker_services import bav_pdf as modul_bav
from akreditasi.proker_services import validasi
from akreditasi.proker_services.bav_pdf import bav_pdf
from akreditasi.proker_services.insiden import berwenang_grading, unit_berwenang_grading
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
        calon = {u.pk for u, _ in calon_pengumpul([self.l4.pk])}
        for user in (self.kepala, self.pengumpul, self.validator, self.kepala_irin):
            self.assertEqual(user.pk in calon, bisa_jadi_pengumpul(user, self.l4))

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
    def unit_baru(self, n):
        unit = make_unit(f'T44-U{n}', f'Bangsal {n}', level=4, jenjang_proker=4, induk_proker=self.l3)
        ind = self.indikator(f'T44-U{n}', unit)
        CatatanIndikator.objects.create(
            indikator=ind, tahun=2027, bulan=2, nilai_numerator=1, nilai_denominator=2)
        pengumpul = self.petugas(f't44_p{n}', 'PENGUMPUL_DATA', unit)
        validasi.catat_validasi(
            ind, 2027, 2, pemicu='RUTIN', validator=self.validator, pengumpul=pengumpul,
            populasi=10, sesuai=10)
        self.insiden(unit)

    def hitung(self, program):
        with CaptureQueriesContext(connection) as kueri:
            self.assertEqual(self.layar(program).status_code, 200)
        return kueri

    def test_jumlah_kueri_tidak_tumbuh_dengan_unit_indikator_dan_insiden(self):
        program = buat_program(self.l3, 2028, self.kepala_irin)
        self.unit_baru(1)
        for user in (self.kepala_irin, self.validator):
            self.client.force_login(user)
            self.layar(program)
        awal = {}
        for user in (self.kepala_irin, self.validator):
            self.client.force_login(user)
            self.layar(program)
            awal[user] = len(self.hitung(program))
        for n in range(2, 6):
            self.unit_baru(n)
        for user in (self.kepala_irin, self.validator):
            self.client.force_login(user)
            self.layar(program)
            self.assertEqual(len(self.hitung(program)), awal[user], user.username)

    def test_catatan_indikator_dibaca_sekali_per_layar(self):
        self.catat_lonjakan()
        for user in (self.kepala, self.validator):
            self.client.force_login(user)
            self.layar()
            kueri = [q['sql'] for q in self.hitung(self.prog)
                     if 'FROM "akreditasi_catatanindikator"' in q['sql']]
            self.assertEqual(len(kueri), 1, (user.username, kueri))


class KirimUlangTests(ValidasiViewDasar):  # H1
    def kirim(self, **kw):
        resp = self.client.post(self.url_catat(), self.isian(**kw))
        self.assertEqual(resp.status_code, 302)
        return self.pesan(resp)[-1]

    def test_kirim_ulang_sama_tidak_membuat_validasi_kedua(self):
        self.client.force_login(self.validator)
        pertama = self.kirim()
        self.assertEqual(self.kirim(), pertama)
        self.assertEqual(ValidasiDataIndikator.objects.count(), 1)
        self.kirim(sesuai='29')
        self.assertEqual(ValidasiDataIndikator.objects.count(), 2)

    def test_lebih_dari_sepuluh_menit_membuat_validasi_baru(self):
        self.client.force_login(self.validator)
        self.kirim()
        ValidasiDataIndikator.objects.update(waktu=timezone.now() - dt.timedelta(minutes=11))
        self.kirim()
        self.assertEqual(ValidasiDataIndikator.objects.count(), 2)
        self.assertEqual(
            len(set(ValidasiDataIndikator.objects.values_list('nomor_berita_acara', flat=True))), 2)

    def test_data_berubah_atau_validator_lain_membuat_validasi_baru(self):
        self.client.force_login(self.validator)
        self.kirim()
        CatatanIndikator.objects.filter(indikator=self.ind, bulan=4).update(nilai_numerator=81)
        self.kirim()
        lain = self.petugas('t44_validator2', 'VALIDATOR_DATA', self.l3)
        self.client.force_login(lain)
        self.kirim()
        self.assertEqual(ValidasiDataIndikator.objects.count(), 3)

    def test_kasus_sama_tidak_digandakan(self):
        self.client.force_login(self.validator)
        kasus = dict(pemicu='LONJAKAN', kasus=['A'], jumlah=['80'], bukti=['B'], penyebab=['C'])
        self.kirim(**kasus)
        self.kirim(**kasus)
        self.assertEqual(ValidasiDataIndikator.objects.count(), 1)


class IsianTests(ValidasiViewDasar):
    def test_lebih_dari_100_baris_kasus_ditolak(self):  # H2
        CatatanIndikator.objects.filter(indikator=self.ind, bulan=4).update(
            nilai_numerator=101, nilai_denominator=125)
        self.client.force_login(self.validator)
        for jumlah, status in ((101, 200), (100, 302)):
            resp = self.client.post(self.url_catat(), self.isian(
                pemicu='LONJAKAN', kasus=[f'K{n}' for n in range(jumlah)], jumlah=['1'] * jumlah,
                bukti=['B'] * jumlah, penyebab=['C'] * jumlah))
            self.assertEqual(resp.status_code, status, jumlah)
            if status == 200:
                self.assertIn('Paling banyak 100 baris kasus', self.pesan(resp)[0])
                self.assertIn('jumlah', self.pesan(resp)[0])
                self.assertEqual(ValidasiDataIndikator.objects.count(), 0)

    def test_karakter_nul_dibuang(self):  # H3
        self.client.force_login(self.validator)
        self.client.post(self.url_catat(), self.isian(
            pemicu='LONJAKAN', catatan='ca\x00tatan', seed_acak='12\x0034', kasus=['K\x00', '\x00'],
            jumlah=['8\x000', ''], bukti=['B\x00', ''], penyebab=['C\x00', '']))
        v = ValidasiDataIndikator.objects.get()
        self.assertEqual((v.catatan, v.seed_acak), ('catatan', '1234'))
        self.assertEqual(v.penjelasan_kasus, [{'kasus': 'K', 'bukti': 'B', 'penyebab': 'C', 'jumlah': 80}])
        with mock.patch.object(validasi, 'sampel_acak_rme',
                               return_value={'seed': '1', 'kunjungan_ids': []}) as sampel:
            self.layar(acak=1, indikator=self.ind.pk, bulan=4, seed='9\x009')
        self.assertEqual(sampel.call_args.kwargs['seed'], '99')
        insiden = self.insiden()
        self.client.force_login(self.kepala)
        self.client.post(reverse('akreditasi:proker_insiden_grading', args=[insiden.pk]),
                         {'grading': 'BI\x00RU', 'program': self.prog.pk})
        insiden.refresh_from_db()
        self.assertEqual(insiden.grading, 'BIRU')

    def test_pilihan_pengumpul_menyebut_unit_bila_lebih_dari_satu(self):  # H5
        program = buat_program(self.l3, 2028, self.kepala_irin)
        self.client.force_login(self.validator)
        label = dict(self.layar(program).context['pengumpul_pilihan'])
        self.assertEqual(label[self.pengumpul.pk], 't44_pengumpul (Bangsal A)')
        self.assertEqual(dict(self.layar().context['pengumpul_pilihan'])[self.pengumpul.pk], 't44_pengumpul')

    def test_pengumpul_nonaktif_ditolak(self):  # H5
        type(self.pengumpul).objects.filter(pk=self.pengumpul.pk).update(is_active=False)
        self.client.force_login(self.validator)
        self.assertNotIn(self.pengumpul.pk, dict(self.layar().context['pengumpul_pilihan']))
        resp = self.client.post(self.url_catat(), self.isian())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(ValidasiDataIndikator.objects.count(), 0)

    def test_tautan_matriks_memilih_pemicu_pertama_yang_belum_lulus(self):  # H6
        for bulan in (1, 2, 3):
            CatatanIndikator.objects.create(
                indikator=self.ind_lain, tahun=2027, bulan=bulan, nilai_numerator=50,
                nilai_denominator=100)
        # Indikator T44-1 Maret: BARU dan PERUBAHAN_DEFINISI (definisi diubah Februari).
        waktu = timezone.make_aware(dt.datetime(2027, 2, 10, 12))
        IndikatorMutu.objects.filter(pk=self.ind.pk).update(definisi_diubah_at=waktu)
        self.client.force_login(self.validator)
        self.assertEqual(self.layar(indikator=self.ind.pk, bulan=3).context['nilai']['pemicu'], 'BARU')
        self.client.post(self.url_catat(), self.isian(bulan='3', pemicu='BARU'))
        self.assertEqual(self.layar(indikator=self.ind.pk, bulan=3).context['nilai']['pemicu'],
                         'PERUBAHAN_DEFINISI')

    def test_bantuan_tanpa_identitas_pada_catatan(self):  # H7
        self.client.force_login(self.validator)
        html = self.layar().content.decode()
        self.assertEqual(html.count('Jangan menulis nama atau nomor rekam medis pasien.'), 2)
        self.assertIn('aria-describedby="bantuan-catatan"', html)

    def test_unduh_bav_hanya_bila_boleh(self):  # H8
        # Indikator unit lain yang dipakai program: tercatat di riwayat, tetapi di luar lingkup baca.
        ProgramIndikator.objects.create(program=self.prog, indikator=self.ind_lain)
        CatatanIndikator.objects.create(
            indikator=self.ind_lain, tahun=2027, bulan=2, nilai_numerator=1, nilai_denominator=2)
        v = validasi.catat_validasi(
            self.ind_lain, 2027, 2, pemicu='RUTIN', validator=self.validator,
            pengumpul=self.kepala_lain, populasi=10, sesuai=10)
        url = reverse('akreditasi:proker_validasi_bav', args=[v.pk])
        self.client.force_login(self.kepala)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotIn(url, self.layar().content.decode())
        self.client.force_login(self.kepala_irin)
        self.assertIn(url, self.layar().content.decode())

    def test_unit_divalidasi_sama_dengan_bisa_validasi(self):  # H8
        kedaluwarsa = make_user('t44_lama', 'STAF_NAKES', unit=self.l3)
        PenugasanPMKP.objects.create(
            user=kedaluwarsa, unit=self.l3, peran='VALIDATOR_DATA', mulai=dt.date(2027, 1, 1),
            selesai=dt.date(2027, 12, 31))
        unit = (self.l1, self.l2, self.l3, self.l4, self.lain)
        for user in (self.validator, self.petugas('t44_v4', 'VALIDATOR_DATA', self.l4),
                     kedaluwarsa, self.kepala):
            harap = {u.pk for u in unit if bisa_validasi(user, u)}
            self.assertEqual(unit_divalidasi(user, [u.pk for u in unit]), harap, user.username)
        for user in (self.validator, self.kepala, self.kepala_irin,
                     make_user('t44_kepala_dir', 'KEPALA_UNIT', unit=self.l1)):
            self.assertEqual(
                unit_disetujui(user, unit), {u.pk for u in unit if bisa_setujui(user, u)},
                user.username)
            self.assertEqual(
                unit_berwenang_grading(user, unit),
                {u.pk for u in unit if berwenang_grading(user, u)}, user.username)

    def test_tautan_buka_laporan_hanya_bagi_penilai(self):  # H9
        insiden = self.insiden()
        url = reverse('akreditasi:insiden_detail', args=[insiden.pk])
        self.client.force_login(self.validator)
        self.assertNotIn(url, self.layar().content.decode())
        self.client.force_login(self.kepala)
        html = self.layar().content.decode()
        self.assertIn(f'href="{url}"', html)
        self.assertIn('Buka laporan', html)
        self.assertNotIn('Rahasia', html)


class BavIsiTests(ValidasiViewDasar):
    def teks(self, v):
        with mock.patch('reportlab.rl_config.pageCompression', 0):
            return bav_pdf(v).decode('latin-1')

    def test_tanda_tangan_menurut_pemicu(self):  # H10
        lonjakan = self.catat_lonjakan(penjelasan_kasus=[
            {'kasus': 'A', 'bukti': 'B', 'penyebab': 'C', 'jumlah': 80}])
        rutin = validasi.catat_validasi(
            self.ind, 2027, 2, pemicu='RUTIN', validator=self.validator, pengumpul=self.pengumpul,
            populasi=10, sesuai=10)
        for v, kolom in ((lonjakan, ['Validator', 'Pengumpul data', 'Pengesah']),
                         (rutin, ['Validator', 'Pengumpul data'])):
            blok = modul_bav._tanda_tangan(v, modul_bav._gaya())
            tabel = blok._content[-1]
            self.assertEqual([p.getPlainText() for p in tabel._cellvalues[0]], kolom)
            self.assertIn('Tanda tangan', self.teks(v))

    def test_karakter_di_luar_winansi_diganti(self):  # H11
        v = self.catat_lonjakan(
            catatan='Capaian \u2265 80 \u2192 naik \u2264 90 \u0101 \U0001F600 \x0b',
            penjelasan_kasus=[{'kasus': 'x \u2192 y', 'bukti': '\u2265 1', 'penyebab': 'z', 'jumlah': 80}])
        isi = self.teks(v).replace(') Tj (', '')  # reportlab memecah teks di sekitar < dan >
        for teks in ('>= 80', '-> naik', '<= 90', 'x -> y', '>= 1'):
            self.assertIn(teks, isi)
        self.assertNotIn('ZapfDingbats', isi)
        self.assertNotIn('/Symbol', isi)


class PilihanTahunTests(ValidasiViewDasar):  # 4.F W1
    def setUp(self):
        super().setUp()
        for bulan, n in ((1, 50), (2, 50), (3, 50), (4, 80), (6, 50)):
            CatatanIndikator.objects.create(
                indikator=self.ind, tahun=2028, bulan=bulan, nilai_numerator=n, nilai_denominator=100)

    def ke(self, tahun=None):
        akhir = f'&tahun={tahun}' if tahun else ''
        return f'/proker/program/{self.prog.pk}/?tahap=2{akhir}'

    def test_bawaan_t_minus_1_dengan_tautan_pindah_tahun(self):
        self.client.force_login(self.kepala)
        resp = self.layar()
        self.assertEqual(resp.context['tahun_data'], 2027)
        html = resp.content.decode()
        for tahun in (2027, 2028):
            self.assertIn(f'?tahap=2&amp;tahun={tahun}"', html)
        self.assertEqual(self.layar(tahun=2028).context['tahun_data'], 2028)
        for nilai in ('2026', '2029', 'x', '', '9' * 30):
            self.assertEqual(self.layar(tahun=nilai).context['tahun_data'], 2027, nilai)

    def test_seluruh_layar_mengikuti_tahun_terpilih(self):
        validasi.catat_validasi(
            self.ind, 2028, 1, pemicu='RUTIN', validator=self.validator, pengumpul=self.pengumpul,
            populasi=10, sesuai=10)
        self.insiden()
        baru = self.insiden(tanggal_kejadian=dt.date(2028, 2, 2))
        data = DataUnitTahunan.objects.create(unit=self.l4, tahun=2028)
        bukti = BuktiProker.objects.create(
            jenis='LAINNYA', nama='t.pdf', file_url='https://berkas.example/t.pdf', data_unit=data)
        self.client.force_login(self.validator)
        resp = self.layar(tahun=2028, indikator=self.ind.pk, bulan=4)
        html = resp.content.decode()
        k = resp.context
        self.assertEqual(k['periode_terpilih']['catatan'].tahun, 2028)
        self.assertEqual([r['v'].tahun for r in k['riwayat']], [2028])
        self.assertEqual([i['pk'] for i in k['daftar_insiden']], [baru.pk])
        self.assertEqual({t['bulan'] for t in k['tindak_lanjut']}, {4})  # lonjakan April 2028
        self.assertIn(reverse('akreditasi:proker_bukti_unduh', args=[bukti.pk]), html)
        self.assertIn(f'indikator={self.ind.pk}&amp;bulan=4&amp;tahun=2028#catat-validasi', html)
        isi_tahap = html[html.index('data-zona="2b"'):]
        self.assertEqual(isi_tahap.count('<input type="hidden" name="tahun" value="2028">'), 2)
        # Juni 2028 belum selesai: sel berisi data tidak menawarkan pencatatan.
        self.assertNotIn(f'indikator={self.ind.pk}&amp;bulan=6&amp;', html)

    def test_get_tahun_program_tidak_membuat_baris(self):
        self.client.force_login(self.validator)
        self.layar(tahun=2028)
        self.assertEqual(DataUnitTahunan.objects.count(), 0)

    def test_catat_mengikuti_tahun_dan_kembali_ke_sana(self):
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian(tahun='2028', bulan='1'))
        self.assertRedirects(resp, self.ke(2028), fetch_redirect_response=False)
        self.assertEqual(ValidasiDataIndikator.objects.get().tahun, 2028)

    def test_tahun_kiriman_di_luar_pilihan_kembali_ke_bawaan(self):
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian(tahun='2031'))
        self.assertRedirects(resp, self.ke(), fetch_redirect_response=False)
        self.assertEqual(ValidasiDataIndikator.objects.get().tahun, 2027)

    def test_kiriman_ditolak_menampilkan_tahun_yang_sama(self):
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian(tahun='2028', bulan='1', sesuai='31'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['tahun_data'], 2028)
        self.assertEqual(resp.context['url_layar'], self.ke(2028))
        self.assertEqual((resp.context['nilai']['sesuai'], resp.context['bulan_terpilih']), ('31', 1))

    def test_periode_belum_selesai_tidak_dapat_divalidasi(self):
        self.client.force_login(self.validator)
        resp = self.client.post(self.url_catat(), self.isian(tahun='2028', bulan='6'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('belum selesai', ' '.join(self.pesan(resp)))
        self.assertEqual(ValidasiDataIndikator.objects.count(), 0)

    def test_sahkan_kembali_ke_tahun_validasi(self):
        v = validasi.catat_validasi(
            self.ind, 2028, 4, pemicu='LONJAKAN', validator=self.validator, pengumpul=self.pengumpul,
            penjelasan_kasus=[{'kasus': 'A', 'bukti': 'B', 'penyebab': 'C', 'jumlah': 80}])
        self.client.force_login(self.kepala_irin)
        url = reverse('akreditasi:proker_validasi_sahkan', args=[v.pk])
        for _ in range(2):  # berhasil, lalu ditolak karena sudah disahkan
            resp = self.client.post(url, {'program': self.prog.pk})
            self.assertRedirects(resp, self.ke(2028), fetch_redirect_response=False)

    def test_grading_kembali_ke_tahun_insiden(self):
        self.client.force_login(self.kepala)
        for tahun, tujuan in ((2028, 2028), (2027, None), (2025, None)):
            insiden = self.insiden(tanggal_kejadian=dt.date(tahun, 2, 2))
            url = reverse('akreditasi:proker_insiden_grading', args=[insiden.pk])
            for grading in ('BIRU', ''):
                resp = self.client.post(url, {'grading': grading, 'program': self.prog.pk})
                self.assertRedirects(resp, self.ke(tujuan), fetch_redirect_response=False)

    def test_penghalang_ajukan_tetap_t_minus_1(self):
        validasi.catat_validasi(
            self.ind, 2028, 1, pemicu='RUTIN', validator=self.validator, pengumpul=self.pengumpul,
            populasi=10, sesuai=1)
        validasi.baca_data_program(self.prog, 2028)
        self.assertEqual(validasi.pemeriksa_data_tervalidasi(self.prog), [])

    def test_panel_kiri_membawa_tahun_terpilih(self):
        self.client.force_login(self.kepala)
        html = self.layar(tahun=2028).content.decode()
        panel = html[html.index('data-zona="2a"'):html.index('data-zona="2b"')]
        for filter_ in ('semua', 'regulasi', 'panduan', 'spo'):
            self.assertIn(f'?tahap=2&amp;berkas={filter_}&amp;tahun=2028"', panel)
        # Formulir simpan regulasi, unggah dokumen, dan cari.
        self.assertEqual(panel.count('<input type="hidden" name="tahun" value="2028">'), 3)
        bawaan = self.layar().content.decode()
        self.assertNotIn('tahun=', bawaan[bawaan.index('data-zona="2a"'):bawaan.index('data-zona="2b"')])

    def test_regulasi_dan_dokumen_kembali_ke_tahun_yang_sama(self):
        self.client.force_login(self.kepala)
        for nama, data in (('proker_program_regulasi', {}),
                           ('proker_dokumen_unggah', {'kelompok': 'SOP'})):
            url = reverse(f'akreditasi:{nama}', args=[self.prog.pk])
            for tahun, tujuan in (('2028', 2028), ('2027', None), ('x', None)):
                resp = self.client.post(url, {'tahap': '2', 'tahun': tahun, **data})
                self.assertRedirects(resp, self.ke(tujuan), fetch_redirect_response=False)

    def test_kueri_tahun_program_tidak_lebih_banyak(self):
        self.client.force_login(self.validator)
        jumlah = []
        for tahun in (2027, 2028):
            self.layar(tahun=tahun)
            with CaptureQueriesContext(connection) as kueri:
                self.layar(tahun=tahun)
            jumlah.append(len(kueri))
        self.assertLessEqual(jumlah[1], jumlah[0])


class PenutupTests(ValidasiViewDasar):  # 4.F W3, W4, W6
    PESAN = ('Anda mencatat validasi ini, sehingga pengesahannya harus dilakukan setelah '
             'validator lain mencatat ulang.')

    def test_kepala_induk_yang_mencatat_diberi_alasan(self):
        PenugasanPMKP.objects.create(user=self.kepala_irin, unit=self.l3, peran='VALIDATOR_DATA')
        self.catat_lonjakan(validator=self.kepala_irin)
        self.client.force_login(self.kepala_irin)
        html = self.layar().content.decode()
        self.assertIn(self.PESAN, html)
        self.assertNotIn('data-form-sahkan', html)
        self.client.force_login(self.kepala)
        self.assertNotIn(self.PESAN, self.layar().content.decode())

    def test_kepala_induk_yang_mengumpulkan_diberi_alasan(self):
        PenugasanPMKP.objects.create(user=self.kepala_irin, unit=self.l4, peran='PENGUMPUL_DATA')
        self.catat_lonjakan(pengumpul=self.kepala_irin)
        self.client.force_login(self.kepala_irin)
        html = self.layar().content.decode()
        self.assertIn(
            'Anda tercatat sebagai pengumpul data ini, sehingga pengesahannya harus dilakukan '
            'setelah validasi dicatat ulang dengan pengumpul lain.', html)
        self.assertNotIn(self.PESAN, html)
        self.assertNotIn('data-form-sahkan', html)

    def test_tautan_matriks_diperiksa_dengan_himpunan_pk(self):
        self.client.force_login(self.validator)
        self.assertEqual(self.layar().context['pk_divalidasi'], {self.ind.pk})

    def test_kotak_periode_tidak_menyebut_rutin_sebagai_pemicu(self):
        CatatanIndikator.objects.create(
            indikator=self.ind, tahun=2027, bulan=5, nilai_numerator=60, nilai_denominator=100)
        self.client.force_login(self.validator)
        self.client.post(self.url_catat(), self.isian(bulan='5'))
        self.assertEqual(ValidasiDataIndikator.objects.count(), 1)
        resp = self.layar(indikator=self.ind.pk, bulan=5)
        self.assertEqual(resp.context['periode_terpilih']['pemicu'], '')
        self.assertIn('Tidak ada pemicu wajib', resp.content.decode())


class BavTeksTests(TestCase):  # 4.F W5
    def test_angka_tidak_berubah_makna(self):
        for masuk, keluar in (
                ('cafe\u0301', 'caf\u00e9'), ('rawat\u2010inap non\u2011medis', 'rawat-inap non-medis'),
                ('5 \u03bcg', '5 \u00b5g'), ('\u2153 dosis', '1/3 dosis'), ('1\u2154 jam', '1 2/3 jam'),
                ('\u00bd', '\u00bd'), ('10\u2074/uL', '10^4/uL'), ('10\u207b\u2076', '10^-6'),
                ('10\u00b9\u2070', '10^10'), ('m\u00b2 m\u00b3 x\u00b9', 'm\u00b2 m\u00b3 x\u00b9')):
            self.assertEqual(modul_bav._winansi(masuk), keluar, ascii(masuk))
