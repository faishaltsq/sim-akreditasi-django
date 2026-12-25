"""Koreksi survei dari review fase (Task 9.6, F9-R49 sampai F9-R54)."""
import datetime as dt
import threading
import unittest
import uuid
from io import StringIO
from unittest import mock

from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import connection, connections
from django.db.models import QuerySet
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    DataUnitTahunan, InstrumenSurvei, PenugasanPMKP, ProgramIndikator, ProgramKerja,
    ResponSurvei, TautanSurvei, ValidasiDataIndikator,
)
from akreditasi.proker_services import statistik, survei, validasi
from akreditasi.proker_services.data_unit import segarkan_data_unit
from akreditasi.proker_services.evaluasi import evaluasi_periode
from akreditasi.proker_services.kandidat import kandidat_masalah
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import login, make_unit, make_user

TAHUN = 2025


def u(nama, *args):
    return reverse(f'akreditasi:proker_survei_{nama}', args=list(args))


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_proker_master', stdout=StringIO())

    def setUp(self):
        self.instrumen = InstrumenSurvei.objects.get(kode='SURVEI-RANAP-1')
        self.unit = make_unit('SK-A', 'Bangsal Melati', level=4, jenjang_proker=4)
        self.lain = make_unit('SK-B', 'Bangsal Kenanga', level=4, jenjang_proker=4)
        self.kepala = make_user('kepala_sk', 'KEPALA_UNIT', unit=self.unit)
        self.kepala_lain = make_user('kepala_sk_b', 'KEPALA_UNIT', unit=self.lain)
        self.validator = make_user('validator_sk', 'STAF', unit=self.unit)
        PenugasanPMKP.objects.create(
            user=self.validator, unit=self.unit, peran='VALIDATOR_DATA', mulai=dt.date(2025, 1, 1))
        self.pembaca = make_user('pembaca_sk', 'STAF', unit=self.unit)
        self.admin = make_user('admin_sk', 'ADMIN_RS')
        self.kode = list(self.instrumen.butir.order_by('urutan').values_list('kode', flat=True))
        self.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=TAHUN + 1, nomor='RK-SK-A-2026-01')

    # -- pembantu

    def indikator(self, kode='SK-PUAS', target=75, arah='MIN'):
        ind = IndikatorMutu.objects.create(
            nama_indikator=f'Ind {kode}', kode_indikator=kode, unit=self.unit, jenis='IMU',
            target_nilai=target, arah_target=arah)
        ProgramIndikator.objects.create(
            program=self.program, indikator=ind, status_penetapan='DISETUJUI')
        return ind

    def isi(self, n=5, nilai=4, tanggal=dt.date(TAHUN, 3, 10), **lain):
        return [survei.simpan_respons(
            self.unit, {k: nilai for k in self.kode}, mode='PETUGAS', instrumen=self.instrumen,
            user=self.kepala, identitas={'tanggal_pengisian': tanggal}, **lain)
            for _ in range(n)]

    def publik(self, tautan, ip_hash='a' * 64, **lain):
        return survei.simpan_respons(
            tautan, {k: 4 for k in self.kode}, mode='PUBLIK', ip_hash=ip_hash, **lain)

    def validasi(self, indikator, bulan=3, status='TERVALIDASI'):
        c = CatatanIndikator.objects.get(indikator=indikator, tahun=TAHUN, bulan=bulan)
        return ValidasiDataIndikator.objects.create(
            indikator=indikator, tahun=TAHUN, bulan=bulan, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=5, sampel=5, sesuai=5, status=status,
            nilai_numerator=c.nilai_numerator, nilai_denominator=c.nilai_denominator)

    def buka(self, user, url):
        login(self.client, user)
        return self.client.get(url)

    def rekap(self, user=None, q=f'?tahun={TAHUN}&bulan=3'):
        return self.buka(user or self.kepala, u('rekap', self.unit.pk) + q)


class BobotBulanTests(Dasar):
    """1. Denominator = responden, sehingga bulan survei tidak menelan bulan lain."""

    def test_tahunan_tidak_didominasi_bulan_survei(self):
        ind = self.indikator(target=90)
        for bulan in range(1, 12):
            CatatanIndikator.objects.create(
                indikator=ind, tahun=TAHUN, bulan=bulan, nilai_numerator=95, nilai_denominator=100)
        sebelum = evaluasi_periode(ind, TAHUN, 'tahunan')
        self.isi(20, nilai=4, tanggal=dt.date(TAHUN, 12, 10))
        c = survei.catat_ke_indikator(self.unit, TAHUN, 12, ind, self.kepala)
        c.refresh_from_db()
        self.assertEqual((c.nilai_numerator, c.nilai_denominator, c.nilai_capaian), (16, 20, 80))
        sesudah = evaluasi_periode(ind, TAHUN, 'tahunan')
        self.assertAlmostEqual(float(sesudah['capaian']), 94.73, delta=0.05)
        self.assertEqual(sesudah['lampu'], sebelum['lampu'])
        bagan = statistik.p_chart(
            [95] * 11 + [float(c.nilai_numerator)], [100] * 11 + [int(c.nilai_denominator)])
        self.assertEqual(bagan['di_luar'], statistik.p_chart(
            [95] * 11 + [16], [100] * 11 + [20])['di_luar'])

    def test_numerator_dibulatkan_dua_desimal(self):
        ind = self.indikator()
        self.isi(4, nilai=4)
        self.isi(3, nilai=5)
        c = survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        c.refresh_from_db()
        # 4 x 0,8 + 3 x 1 = 6,2
        self.assertEqual(str(c.nilai_numerator), '6.20')
        self.assertEqual(c.nilai_denominator, 7)
        self.assertEqual(c.jejak_survei, '6.20/7.00')


class TanggalPeriodeTests(Dasar):
    """2. Bulan menurut tanggal pengisian."""

    def test_petugas_memakai_tanggal_pengisian_publik_hari_ini(self):
        hari = timezone.localdate()
        lalu = hari.replace(day=1) - dt.timedelta(days=3)
        r = self.isi(1, tanggal=lalu)[0]
        self.assertEqual(r.tanggal_periode, lalu)
        self.assertEqual(survei.rekap_survei(self.unit, lalu.year, lalu.month)['jumlah_respons'], 1)
        self.assertEqual(survei.rekap_survei(self.unit, hari.year, hari.month)['jumlah_respons'], 0)
        tanpa = survei.simpan_respons(
            self.unit, {k: 4 for k in self.kode}, mode='PETUGAS', instrumen=self.instrumen,
            user=self.kepala)
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        publik = self.publik(tautan, identitas={'tanggal_pengisian': lalu})
        self.assertEqual((tanpa.tanggal_periode, publik.tanggal_periode), (hari, hari))

    def test_susulan_setelah_dicatat_diberi_tahu(self):
        ind = self.indikator()
        self.isi(5)
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.assertNotContains(self.rekap(), 'berubah sejak capaian')
        self.isi(1, nilai=1)
        self.assertContains(
            self.rekap(), 'Jawaban bulan ini berubah sejak capaian dicatat. Tekan Catat lagi.')
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.assertNotContains(self.rekap(), 'berubah sejak capaian')

    def test_susulan_pada_bulan_tervalidasi(self):
        ind = self.indikator()
        self.isi(5)
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.validasi(ind)
        self.isi(1, nilai=1)
        resp = self.rekap()
        self.assertContains(
            resp, 'Bulan ini sudah divalidasi; jawaban susulan tidak mengubah capaian.')
        self.assertNotContains(resp, 'Tekan Catat lagi')


class PengeluaranTests(Dasar):
    """3. Mengeluarkan respons, mengosongkan saran, daftar respons."""

    def test_hanya_validator_bukan_pencatat(self):
        r = self.isi(1)[0]
        merangkap = make_user('merangkap', 'KEPALA_UNIT', unit=self.lain)
        for user, unit in ((self.kepala, None), (self.pembaca, None), (self.kepala_lain, None),
                           (self.admin, None)):
            with self.subTest(user=user.username), self.assertRaises(PermissionDenied):
                survei.keluarkan_respons(r, 'uji', user)
        PenugasanPMKP.objects.create(
            user=merangkap, unit=self.lain, peran='VALIDATOR_DATA', mulai=dt.date(2025, 1, 1))
        milik_lain = survei.simpan_respons(
            self.lain, {k: 4 for k in self.kode}, mode='PETUGAS', instrumen=self.instrumen,
            user=merangkap)
        with self.assertRaises(PermissionDenied):
            survei.keluarkan_respons(milik_lain, 'uji', merangkap)

    def test_dikeluarkan_tidak_dihitung_di_mana_pun_lalu_dibatalkan(self):
        self.isi(5, nilai=4)
        buruk = self.isi(1, nilai=1, no_rm='123', saran_1='RAHASIA-ISI')[0]
        survei.keluarkan_respons(buruk, 'Diisi petugas sendiri', self.validator)
        buruk.refresh_from_db()
        self.assertEqual(
            (buruk.dikeluarkan_oleh, buruk.alasan_keluar), (self.validator, 'Diisi petugas sendiri'))
        self.assertIsNotNone(buruk.dikeluarkan_at)
        rekap = survei.rekap_survei(self.unit, TAHUN, 3)
        self.assertEqual((rekap['jumlah_respons'], rekap['total']['indeks']), (5, 80))
        self.assertEqual(survei.saran_survei(self.unit, TAHUN, 3), ([], []))
        self.assertEqual(survei.komposisi(self.unit, TAHUN, 3),
                         {'sendiri': 0, 'petugas': 5, 'dikeluarkan': 1})
        self.assertEqual(survei.ringkasan([self.unit.pk], TAHUN)['responden'], 5)
        ind = self.indikator()
        c = survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.assertEqual((c.nilai_numerator, c.nilai_denominator), (4, 5))
        for log in AuditLog.objects.filter(model_name='ResponSurvei'):
            self.assertNotIn('RAHASIA-ISI', log.object_repr + log.detail)
            self.assertNotIn('123', log.object_repr)

        survei.batalkan_pengeluaran(buruk, self.validator)
        buruk.refresh_from_db()
        self.assertEqual((buruk.dikeluarkan_at, buruk.alasan_keluar), (None, ''))
        self.assertEqual(survei.rekap_survei(self.unit, TAHUN, 3)['jumlah_respons'], 6)
        # Sudah tercatat tanpa respons ini: layar memberi tahu.
        self.assertContains(self.rekap(), 'Tekan Catat lagi')

    def test_dikeluarkan_setelah_dicatat_diberi_tahu(self):
        ind = self.indikator()
        r = self.isi(6)[0]
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        survei.keluarkan_respons(r, 'ganda', self.validator)
        self.assertContains(self.rekap(), 'Tekan Catat lagi')

    def test_alasan_wajib_dan_bulan_tervalidasi_ditolak(self):
        r, lain = self.isi(5)[:2]
        for alasan in ('', '  ', 'a' * 201):
            with self.subTest(alasan=alasan[:3]), self.assertRaises(survei.SurveiTidakValid):
                survei.keluarkan_respons(r, alasan, self.validator)
        survei.keluarkan_respons(lain, 'ganda', self.validator)
        ind = self.indikator()
        self.isi(1)
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.validasi(ind)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'divalidasi'):
            survei.keluarkan_respons(r, 'uji', self.validator)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'divalidasi'):
            survei.batalkan_pengeluaran(lain, self.validator)

    def test_kosongkan_saran(self):
        r = self.isi(1, saran_1='Nama Suster Ani', saran_2='Kipas')[0]
        for user in (self.pembaca, self.validator):  # validator tidak melihat teksnya
            with self.subTest(user=user.username), self.assertRaises(PermissionDenied):
                survei.kosongkan_saran(r, user)
        survei.kosongkan_saran(r, self.kepala)
        r.refresh_from_db()
        self.assertEqual((r.saran_1, r.saran_2), ('', ''))
        log = AuditLog.objects.get(model_name='ResponSurvei', aksi='UPDATE')
        self.assertNotIn('Ani', log.object_repr + log.detail)

    def test_daftar_respons_menurut_peran(self):
        self.isi(1, no_rm='RM-7788', saran_1='SARAN-TAMPAK', ip_hash='')
        self.isi(4)  # indeks dan saran per respons tampil mulai 5 respons
        url = u('respons', self.unit.pk) + f'?tahun={TAHUN}&bulan=3'
        kepala = self.buka(self.kepala, url)
        self.assertContains(kepala, 'RM-7788')
        self.assertContains(kepala, 'SARAN-TAMPAK')
        self.assertContains(kepala, '80,0')
        self.assertContains(kepala, 'Bersama petugas')
        self.assertNotContains(kepala, 'Keluarkan respons')
        validator = self.buka(self.validator, url)
        self.assertNotContains(validator, 'RM-7788')
        self.assertNotContains(validator, 'SARAN-TAMPAK')
        self.assertContains(validator, 'Keluarkan respons')
        self.assertNotContains(validator, 'Kosongkan saran')
        for user in (self.pembaca, self.kepala_lain):
            self.assertEqual(self.buka(user, url).status_code, 403)

    def test_daftar_dibagi_halaman(self):
        self.isi(26)
        url = u('respons', self.unit.pk) + f'?tahun={TAHUN}&bulan=3'
        isi = self.buka(self.kepala, url).content.decode()
        self.assertEqual(isi.count('data-respons='), 25)
        isi = self.client.get(url + '&hal=2').content.decode()
        self.assertEqual(isi.count('data-respons='), 1)

    def test_aksi_lewat_layar_dengan_konfirmasi(self):
        r = self.isi(1, saran_1='Nama Suster Ani')[0]
        self.isi(4)
        login(self.client, self.kepala)
        url = u('kosongkan_saran', r.pk)
        halaman = self.client.post(url)
        self.assertContains(halaman, 'tidak bisa dibatalkan')
        self.assertNotContains(halaman, 'Ani')
        r.refresh_from_db()
        self.assertEqual(r.saran_1, 'Nama Suster Ani')
        self.assertEqual(self.client.post(url, {'konfirmasi': '1'}).status_code, 302)
        r.refresh_from_db()
        self.assertEqual(r.saran_1, '')
        self.assertEqual(self.client.post(u('keluarkan', r.pk), {'alasan': 'x'}).status_code, 403)
        login(self.client, self.validator)
        self.client.post(u('keluarkan', r.pk), {'alasan': 'ganda'})
        r.refresh_from_db()
        self.assertEqual(r.alasan_keluar, 'ganda')
        self.client.post(u('batalkan', r.pk))
        r.refresh_from_db()
        self.assertIsNone(r.dikeluarkan_at)
        for nama in ('keluarkan', 'batalkan', 'kosongkan_saran'):
            self.assertEqual(self.client.get(u(nama, r.pk)).status_code, 405)


class CatatTests(Dasar):
    """4. Mencatat ke indikator."""

    def test_arah_makin_rendah_ditolak_dan_tidak_ditawarkan(self):
        naik = self.indikator('SK-NAIK')
        turun = self.indikator('AA-JATUH', 5, 'MAX')
        self.isi(5)
        with self.assertRaises(survei.SurveiTidakValid):
            survei.catat_ke_indikator(self.unit, TAHUN, 3, turun, self.kepala)
        self.assertEqual(survei.indikator_bisa_diisi(self.unit, self.kepala), [naik])
        resp = self.rekap()
        self.assertRegex(
            resp.content.decode(), r'id="catat-indikator"[^>]*required>\s*'
                                   r'<option value="">Pilih indikator</option>')
        self.assertNotContains(resp, 'AA-JATUH')

    def test_paling_sedikit_5_responden(self):
        ind = self.indikator()
        self.isi(4)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'sedikitnya 5 responden'):
            survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_konfirmasi_menyebut_indikator_bulan_dan_angka(self):
        ind = self.indikator()
        self.isi(5)
        login(self.client, self.kepala)
        url = u('catat_indikator', self.unit.pk)
        data = {'tahun': TAHUN, 'bulan': 3, 'indikator': ind.pk}
        halaman = self.client.post(url, data)
        for teks in ('Ind SK-PUAS', 'Maret 2025', '80,0', '5 responden'):
            self.assertContains(halaman, teks)
        self.assertFalse(CatatanIndikator.objects.exists())
        self.client.post(url, {**data, 'konfirmasi': '1', **halaman.context['dilihat']})
        self.assertEqual(
            CatatanIndikator.objects.get().catatan, 'Dari survei kepuasan: 5 responden.')

    def test_pembaruan_hanya_mengganti_kalimat_survei(self):
        ind = self.indikator()
        self.isi(5)
        c = survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        CatatanIndikator.objects.filter(pk=c.pk).update(
            catatan='Rapat. Dari survei kepuasan: 5 responden. Tindak lanjut.')
        self.isi(2)
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.assertEqual(
            CatatanIndikator.objects.get().catatan,
            'Rapat. Dari survei kepuasan: 7 responden. Tindak lanjut.')


class TahapSatuTests(Dasar):
    """5. Data Tahap 1."""

    def test_otomatis_survei_dan_layar(self):
        anak = make_unit('SK-A1', 'Sub Melati', level=5, jenjang_proker=5,
                         induk_proker=self.unit)
        PenugasanPMKP.objects.create(
            user=self.kepala, unit=anak, peran='PENGUMPUL_DATA', mulai=dt.date(2025, 1, 1))
        self.isi(4, nilai=4)
        survei.simpan_respons(
            anak, {k: 5 for k in self.kode}, mode='PETUGAS', instrumen=self.instrumen,
            user=self.kepala, identitas={'tanggal_pengisian': dt.date(TAHUN, 5, 1)})
        buang = self.isi(1, nilai=1)[0]
        ResponSurvei.objects.filter(pk=buang.pk).update(dikeluarkan_at=timezone.now())
        d = segarkan_data_unit(self.unit, TAHUN)
        self.assertEqual(d.otomatis['survei'], {'responden': 5, 'indeks': 84.0, 'puas_persen': 100.0})
        resp = self.buka(self.kepala, reverse(
            'akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=1')
        self.assertContains(resp, 'formulir survei kepuasan rawat inap')
        self.assertContains(resp, '5 responden')
        self.assertContains(resp, '84,0')

    def test_di_bawah_5_hanya_jumlah(self):
        self.isi(2)
        d = segarkan_data_unit(self.unit, TAHUN)
        self.assertEqual(d.otomatis['survei'], {'responden': 2, 'indeks': None, 'puas_persen': None})
        resp = self.buka(self.kepala, reverse(
            'akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=1')
        self.assertContains(resp, 'Hasil tampil setelah sedikitnya 5 respons.')

    def test_data_lama_tanpa_kunci_survei(self):
        DataUnitTahunan.objects.create(
            unit=self.unit, tahun=TAHUN, otomatis={}, manual={}, disegarkan_at=timezone.now())
        resp = self.buka(self.kepala, reverse(
            'akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=1')
        self.assertContains(resp, 'Survei kepuasan: belum tersedia')


class AksesRekapTests(Dasar):
    """6. Siapa melihat apa."""

    def test_angka_untuk_pembaca_dan_validator_saran_untuk_pencatat(self):
        self.isi(5, saran_1='SARAN-TAMPAK')
        for user in (self.kepala, self.validator, self.pembaca):
            with self.subTest(user=user.username):
                resp = self.rekap(user)
                self.assertContains(resp, 'data-rekap-total')
                self.assertContains(resp, '0 diisi sendiri, 5 bersama petugas, 0 dikeluarkan')
                tampak = user == self.kepala
                self.assertEqual('SARAN-TAMPAK' in resp.content.decode(), tampak)
                self.assertEqual(
                    u('respons', self.unit.pk) in resp.content.decode(), user != self.pembaca)
        self.assertEqual(self.rekap(self.kepala_lain).status_code, 403)

    def test_di_bawah_5_respons_hanya_jumlah(self):
        self.isi(4, saran_1='SARAN-TAMPAK')
        self.indikator()
        resp = self.rekap()
        self.assertContains(resp, 'Hasil tampil setelah sedikitnya 5 respons.')
        self.assertContains(resp, '0 diisi sendiri, 4 bersama petugas, 0 dikeluarkan')
        for teks in ('data-rekap-total', 'SARAN-TAMPAK', '80,0', 'PELAYANAN PERAWAT',
                     'catat-indikator'):
            self.assertNotContains(resp, teks)

    def test_formulir_publik_memberi_tahu(self):
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        self.assertContains(
            self.client.get(u('publik', tautan.token)),
            'Hasilnya dibaca pengelola mutu ruangan ini setelah sedikitnya 5 jawaban terkumpul.')

    def test_validator_menemukan_rekap_dari_tahap_6(self):
        survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        resp = self.buka(self.validator, reverse(
            'akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=6')
        self.assertContains(resp, u('rekap', self.unit.pk))
        self.assertNotContains(resp, u('kelola', self.unit.pk))


class LainLainTests(Dasar):
    """7."""

    def test_kelola_tanpa_instrumen(self):
        InstrumenSurvei.objects.update(aktif=False)
        self.assertContains(
            self.buka(self.kepala, u('kelola', self.unit.pk)),
            'Instrumen survei belum tersedia. Hubungi pengelola mutu.')

    def test_hash_dikosongkan_saat_tautan_dinonaktifkan(self):
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        lain = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        a, b = self.publik(tautan), self.publik(lain)
        survei.ubah_aktif(tautan, False, self.kepala)
        self.assertEqual(
            [ResponSurvei.objects.get(pk=x.pk).ip_hash for x in (a, b)], ['', 'a' * 64])

    def test_batas_60_per_unit_per_jam(self):
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        for n in range(60):
            self.publik(tautan, ip_hash=f'{n:064d}')
        with self.assertRaisesMessage(survei.BatasTerlampaui, 'Terlalu banyak kiriman'):
            self.publik(tautan, ip_hash='f' * 64)
        self.isi(1)  # petugas tidak dibatasi
        ResponSurvei.objects.update(dibuat_at=timezone.now() - dt.timedelta(minutes=61))
        self.publik(tautan, ip_hash='f' * 64)

    def test_x_forwarded_for_palsu_tidak_melewati_batas(self):
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        url = u('publik', tautan.token)
        status = []
        for n in range(6):
            data = {f'butir_{k}': '4' for k in self.kode}
            data['kunci_kirim'] = str(uuid.uuid4())
            status.append(self.client.post(
                url, data, HTTP_X_FORWARDED_FOR=f'10.0.0.{n}, 203.0.113.9').status_code)
        self.assertEqual(status, [302] * 5 + [429])

    def test_belum_cukup_hanya_tahun_berjalan_atau_ada_respons(self):
        survei.buat_tautan(self.unit, self.instrumen, self.kepala)

        def kurang(program):
            hasil = []
            kandidat_masalah(program, survei_kurang=hasil)
            return hasil

        self.assertEqual(kurang(self.program), [])  # tahun data 2025 sudah lewat
        berjalan = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=self.unit, tahun=timezone.localdate().year + 1, nomor='RK-X')
        self.assertEqual(kurang(berjalan), [0])
        self.isi(1)
        self.assertEqual(kurang(self.program), [1])
        resp = self.buka(self.kepala, reverse(
            'akreditasi:proker_program_layar', args=[self.program.pk]) + '?tahap=5')
        self.assertContains(resp, u('rekap', self.unit.pk) + f'?tahun={TAHUN}')

    def test_admin_hanya_boleh_menonaktifkan(self):
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        superuser = make_user('super_sk', 'STAF')
        superuser.is_superuser = True
        superuser.save()
        for user in (self.admin, superuser):
            with self.subTest(user=user.username):
                TautanSurvei.objects.filter(pk=tautan.pk).update(aktif=True)
                resp = self.buka(user, u('kelola', self.unit.pk))
                self.assertContains(resp, 'Nonaktifkan')
                self.assertNotContains(resp, tautan.token)
                self.assertNotContains(resp, u('tautan_buat', self.unit.pk))
                self.client.post(u('tautan_toggle', tautan.pk), {'aktif': '0'})
                tautan.refresh_from_db()
                self.assertFalse(tautan.aktif)
                self.assertEqual(
                    self.client.post(u('tautan_toggle', tautan.pk), {'aktif': '1'}).status_code, 403)

    def test_pesan_formulir_kosong_asal_asing(self):
        from django.test import Client
        tautan = survei.buat_tautan(self.unit, self.instrumen, self.kepala)
        ketat = Client(enforce_csrf_checks=True)
        asing = ketat.post(u('publik', tautan.token), {}, HTTP_ORIGIN='http://jahat.example')
        self.assertContains(asing, 'Isi lagi, lalu tekan Kirim.', status_code=403)
        self.assertNotContains(asing, 'Jawaban Anda masih ada', status_code=403)
        sendiri = ketat.post(u('publik', tautan.token), {})
        self.assertContains(sendiri, 'Jawaban Anda masih ada', status_code=403)


class PutaranSatuTests(Dasar):
    """Task 9.6 putaran 1 (F9-R55 sampai F9-R57)."""

    def keluarkan_paksa(self, bulan, sisa):
        """Sisakan ``sisa`` respons dihitung pada bulan itu, tanpa lewat layanan."""
        qs = ResponSurvei.objects.filter(unit=self.unit, tanggal_periode__month=bulan)
        buang = list(qs.order_by('pk').values_list('pk', flat=True)[sisa:])
        ResponSurvei.objects.filter(pk__in=buang).update(dikeluarkan_at=timezone.now())

    def siapkan(self, ind, bulan, keadaan, sisa):
        self.isi(6, tanggal=dt.date(TAHUN, bulan, 10))
        if keadaan != 'belum':
            c = survei.catat_ke_indikator(self.unit, TAHUN, bulan, ind, self.kepala)
            if keadaan == 'disunting':
                CatatanIndikator.objects.filter(pk=c.pk).update(nilai_numerator=1)
            elif keadaan == 'tervalidasi':
                self.validasi(ind, bulan)
        self.keluarkan_paksa(bulan, sisa)

    # 1
    def test_daftar_di_bawah_5_tanpa_indeks_dan_saran(self):
        self.isi(4, no_rm='RM-7788', saran_1='SARAN-TAMPAK')
        buang = self.isi(1, saran_2='SARAN-BUANG')[0]
        survei.keluarkan_respons(buang, 'ganda', self.validator)
        url = u('respons', self.unit.pk) + f'?tahun={TAHUN}&bulan=3'
        for user in (self.kepala, self.validator):
            with self.subTest(user=user.username):
                resp = self.buka(user, url)
                baris = list(resp.context['halaman'])
                self.assertEqual(
                    {(r.indeks, r.saran_1, r.saran_2) for r in baris}, {(None, '', '')})
                for teks in ('SARAN-TAMPAK', 'SARAN-BUANG', '80,0'):
                    self.assertNotContains(resp, teks)
                # Rekap setahun masih menampilkan saran itu, jadi pencatat tetap bisa menghapusnya.
                penanda = 5 if user == self.kepala else 0
                for teks in ('Kosongkan saran', 'Ada saran; tampil setelah sedikitnya 5 respons.'):
                    self.assertContains(resp, teks, count=penanda)
                for teks in ('10-03-2025', 'Bersama petugas', 'Dikeluarkan', 'Dihitung',
                             'sedikitnya 5 respons'):
                    self.assertContains(resp, teks)
                self.assertEqual('RM-7788' in resp.content.decode(), user == self.kepala)
        self.assertEqual(ResponSurvei.objects.filter(saran_1='SARAN-TAMPAK').count(), 4)
        self.isi(1)
        resp = self.buka(self.kepala, url)
        self.assertContains(resp, 'SARAN-TAMPAK')
        self.assertContains(resp, '80,0')

    def test_di_bawah_5_tombol_hanya_pada_respons_bersaran_dan_bisa_dipakai(self):
        self.isi(1)
        r = self.isi(1, saran_2='SARAN-NAMA')[0]
        url = u('respons', self.unit.pk) + f'?tahun={TAHUN}&bulan=3'
        resp = self.buka(self.kepala, url)
        self.assertContains(resp, 'Kosongkan saran', count=1)
        self.assertContains(resp, u('kosongkan_saran', r.pk))
        self.assertNotContains(resp, 'SARAN-NAMA')
        self.client.post(u('kosongkan_saran', r.pk), {'konfirmasi': '1'})
        r.refresh_from_db()
        self.assertEqual(r.saran_2, '')
        self.assertNotContains(self.buka(self.kepala, url), 'Kosongkan saran')

    # 2
    def test_tabel_susulan_dan_pencatatan_sepakat(self):
        ind = self.indikator()
        tabel = (  # keadaan, sisa, status susulan, boleh dicatat
            ('belum', 0, None, False), ('belum', 3, None, False), ('belum', 5, None, True),
            ('tercatat', 0, 'kosong', False), ('tercatat', 3, 'catat', True),
            ('tercatat', 5, 'catat', True),
            ('disunting', 0, None, False), ('disunting', 3, None, False),
            ('disunting', 5, None, False),
            ('tervalidasi', 0, 'valid', False), ('tervalidasi', 3, 'valid', False),
            ('tervalidasi', 5, 'valid', False),
        )
        for bulan, (keadaan, sisa, status, boleh) in enumerate(tabel, start=1):
            with self.subTest(keadaan=keadaan, sisa=sisa):
                self.siapkan(ind, bulan, keadaan, sisa)
                self.assertEqual(
                    survei.status_susulan(self.unit, TAHUN, bulan),
                    (status, [ind.pk] if status == 'catat' else []))
                try:
                    survei.catat_ke_indikator(self.unit, TAHUN, bulan, ind, self.kepala)
                    hasil = True
                except survei.SurveiTidakValid:
                    hasil = False
                self.assertEqual(hasil, boleh)

    def test_layar_susulan_di_bawah_5(self):
        ind = self.indikator()
        self.siapkan(ind, 3, 'tercatat', 3)
        resp = self.rekap()
        self.assertContains(
            resp, 'Jawaban bulan ini berubah sejak capaian dicatat. Tekan Catat lagi.')
        self.assertContains(resp, 'id="catat-indikator"')
        self.assertNotContains(resp, 'data-rekap-total')
        konfirmasi = self.client.post(u('catat_indikator', self.unit.pk), {
            'tahun': TAHUN, 'bulan': 3, 'indikator': ind.pk})
        self.assertContains(konfirmasi, 'Tinggal 3 respons')
        validator = self.rekap(self.validator)
        self.assertContains(validator, 'Jawaban bulan ini berubah sejak capaian dicatat.')
        self.assertNotContains(validator, 'Tekan Catat')
        self.assertNotContains(validator, 'catat-indikator')
        self.keluarkan_paksa(3, 0)
        resp = self.rekap()
        self.assertContains(
            resp, 'Tidak ada respons yang tersisa. Perbaiki capaian bulan ini lewat Indikator Mutu.')
        self.assertNotContains(resp, 'Tekan Catat')
        self.assertNotContains(resp, 'catat-indikator')

    # 3
    def test_daftar_dari_rekap_setahun_membuka_bulan_terakhir_berisi(self):
        self.isi(1, tanggal=dt.date(TAHUN, 2, 1))
        self.isi(2, tanggal=dt.date(TAHUN, 7, 1))
        resp = self.buka(self.kepala, u('respons', self.unit.pk) + f'?tahun={TAHUN}')
        self.assertEqual((resp.context['bulan'], len(resp.context['halaman'])), (7, 2))

    # 4
    def test_urutan_kunci_pengeluaran(self):
        ind = self.indikator()
        r = self.isi(6)[0]
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        asli, urutan = QuerySet.select_for_update, []

        def catat(qs, *a, **kw):
            urutan.append(qs.model.__name__)
            return asli(qs, *a, **kw)

        with mock.patch.object(QuerySet, 'select_for_update', catat):
            survei.keluarkan_respons(r, 'uji', self.validator)
        self.assertEqual(urutan, ['UnitKerja', 'IndikatorMutu', 'ResponSurvei'])

    # 5
    def test_hanya_validasi_yang_menerima_capaian_mengunci(self):
        ind = self.indikator()
        self.isi(7)
        survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        r = ResponSurvei.objects.first()
        v = self.validasi(ind, status='PERLU_KOREKSI')
        survei.keluarkan_respons(r, 'uji', self.validator)
        self.assertEqual(survei.status_susulan(self.unit, TAHUN, 3), ('catat', [ind.pk]))
        c = survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)
        self.assertEqual(c.nilai_denominator, 6)
        v.delete()
        self.validasi(ind, status='MENUNGGU_PENGESAHAN')
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'divalidasi'):
            survei.batalkan_pengeluaran(r, self.validator)
        with self.assertRaisesMessage(survei.SurveiTidakValid, 'divalidasi'):
            survei.catat_ke_indikator(self.unit, TAHUN, 3, ind, self.kepala)

    # 8
    def test_admin_dan_superuser_mendapat_tautan_kelola(self):
        superuser = make_user('super_p1', 'STAF')
        superuser.is_superuser = True
        superuser.save()
        for user in (self.admin, superuser):
            with self.subTest(user=user.username):
                self.assertContains(self.rekap(user), u('kelola', self.unit.pk))
        self.assertNotContains(self.rekap(self.validator), u('kelola', self.unit.pk))

    # 9
    def test_angka_berubah_setelah_konfirmasi_tidak_disimpan(self):
        ind = self.indikator()
        self.isi(5)
        login(self.client, self.kepala)
        url = u('catat_indikator', self.unit.pk)
        data = {'tahun': TAHUN, 'bulan': 3, 'indikator': ind.pk}
        dilihat = self.client.post(url, data).context['dilihat']
        self.assertEqual(dilihat['responden'], '5')
        self.isi(1, nilai=1)
        for kiriman in ({**data, **dilihat}, data, {**data, **dilihat, 'indeks': '<x>'}):
            resp = self.client.post(url, {**kiriman, 'konfirmasi': '1'})
            self.assertContains(resp, 'Angka survei berubah sejak halaman ini dibuka.')
            self.assertContains(resp, '6 responden')
            self.assertFalse(CatatanIndikator.objects.exists())
        self.client.post(url, {**data, 'konfirmasi': '1', **resp.context['dilihat']})
        self.assertEqual(CatatanIndikator.objects.get().nilai_denominator, 6)

    # 10
    def test_audit_pengeluaran_memuat_alasan(self):
        r = self.isi(1, saran_1='RAHASIA-ISI')[0]
        survei.keluarkan_respons(r, 'Diisi dua kali', self.validator)
        survei.batalkan_pengeluaran(r, self.validator)
        rinci = [a.detail for a in AuditLog.objects.filter(
            model_name='ResponSurvei', aksi='UPDATE')]
        self.assertEqual(len(rinci), 2)
        for teks in rinci:
            self.assertIn('Diisi dua kali', teks)
            self.assertNotIn('RAHASIA-ISI', teks)

    # 11
    def test_lonjakan_desember_berpopulasi_paling_banyak_20(self):
        induk = make_unit('SK-IRNA', 'Instalasi', level=3, jenjang_proker=3)
        type(self.unit).objects.filter(pk=self.unit.pk).update(induk_proker=induk)
        self.unit.refresh_from_db()
        ind = self.indikator(target=90)
        for bulan in range(1, 12):
            CatatanIndikator.objects.create(
                indikator=ind, tahun=TAHUN, bulan=bulan, nilai_numerator=95, nilai_denominator=100)
        self.isi(20, tanggal=dt.date(TAHUN, 12, 10))
        survei.catat_ke_indikator(self.unit, TAHUN, 12, ind, self.kepala)
        self.assertIn('LONJAKAN', validasi.pemicu_validasi(ind, TAHUN, 12))
        v = validasi.catat_validasi(
            ind, TAHUN, 12, pemicu='LONJAKAN', validator=self.validator, pengumpul=self.kepala,
            penjelasan_kasus=[{'kasus': 'A', 'bukti': 'B', 'penyebab': 'C', 'jumlah': 16}])
        self.assertLessEqual(v.populasi, 20)


@unittest.skipUnless(connection.vendor == 'postgresql', 'penguncian baris hanya di PostgreSQL')
class KirimanSerentakTests(TransactionTestCase):
    """Dua utas; barrier, batas kunci, dan join berbatas waktu agar macet berakhir sendiri."""

    def setUp(self):
        call_command('seed_proker_master', stdout=StringIO())
        self.unit = make_unit('SK-SERENTAK', 'Bangsal Serentak', level=4, jenjang_proker=4)
        kepala = make_user('kepala_serentak', 'KEPALA_UNIT', unit=self.unit)
        instrumen = InstrumenSurvei.objects.get(kode='SURVEI-RANAP-1')
        self.tautan = survei.buat_tautan(self.unit, instrumen, kepala)
        self.jawaban = {k: 4 for k in instrumen.butir.values_list('kode', flat=True)}

    def kirim(self, kunci=None):
        return survei.simpan_respons(
            self.tautan, self.jawaban, mode='PUBLIK', ip_hash='a' * 64, kunci_kirim=kunci)

    def serentak(self, kunci):
        hasil, galat = [], []
        gerbang = threading.Barrier(2)

        def kerja(k):
            try:
                with connections['default'].cursor() as c:
                    c.execute("SET statement_timeout = '15s'")
                gerbang.wait(timeout=10)
                hasil.append(self.kirim(k).pk)
            except Exception as e:  # noqa: BLE001 - diperiksa di utas utama
                galat.append(type(e))
            finally:
                connections.close_all()

        utas = [threading.Thread(target=kerja, args=(k,), daemon=True) for k in kunci]
        for x in utas:
            x.start()
        for x in utas:
            x.join(timeout=30)
        self.assertFalse(any(x.is_alive() for x in utas), 'kiriman serentak macet')
        return hasil, galat

    def test_kunci_sama_menjadi_satu_respons(self):
        kunci = uuid.uuid4()
        hasil, galat = self.serentak([kunci, kunci])
        self.assertEqual(galat, [])
        self.assertEqual(len(set(hasil)), 1)
        self.assertEqual(ResponSurvei.objects.count(), 1)

    def test_kiriman_ke_5_dan_ke_6(self):
        for _ in range(4):
            self.kirim()
        hasil, galat = self.serentak([uuid.uuid4(), uuid.uuid4()])
        self.assertEqual((len(hasil), galat), (1, [survei.BatasTerlampaui]))
        self.assertEqual(ResponSurvei.objects.count(), 5)
