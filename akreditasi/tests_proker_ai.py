"""Tes bantuan AI isian naratif Program Kerja (Task 9.4). Layanan luar tidak pernah dipanggil."""
import itertools
import json
import os
import random
import re
import socket
import threading
import time
from collections import Counter
from datetime import date
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    BenchmarkIndikator, BuktiProker, DataUnitTahunan, InstrumenSurvei, ItemRAB, KegiatanProker,
    MasalahUnit, PelaksanaanKegiatan, PersetujuanProker, ProgramIndikator, RencanaTindakLanjut,
    ResponSurvei, TorKegiatan, ValidasiDataIndikator,
)
from akreditasi.proker_services import ai
from akreditasi.proker_services.program import perbarui_sumber
from akreditasi.risiko_models import IndikatorMutu, InsidenKeselamatan, RisikoUnit
from akreditasi.system_models import SystemConfig
from akreditasi.tests_proker_views_program import ProgramViewsDasar
from akreditasi.tests_utils import make_user, reset_rate_limit

TEKS = 'Draf usulan pertama.\nDraf usulan kedua.'
PANGGIL = 'akreditasi.proker_services.ai._call_deepseek'


def jawaban(teks=TEKS):
    return {'success': True, 'data': {'teks': teks}, 'error': None}


class AiDasar(ProgramViewsDasar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.indikator = IndikatorMutu.objects.create(
            kode_indikator='IMU-T94-001', nama_indikator='IZIN-nama-indikator', jenis='IMU',
            unit=cls.bangsal_a, numerator='IZIN-numerator', denominator='IZIN-denominator',
            target_nilai=90, satuan='%', pj='RAHASIA-pj-indikator')
        cls.masalah = MasalahUnit.objects.create(
            program=cls.prog_a, judul='IZIN-judul-masalah', uraian='RAHASIA-uraian',
            data_pendukung='RAHASIA-pendukung', sumber_data='1')
        cls.pi = ProgramIndikator.objects.create(
            program=cls.prog_a, indikator=cls.indikator, masalah=cls.masalah,
            status_penetapan='DISETUJUI', catatan='RAHASIA-catatan-penetapan')
        cls.kegiatan = KegiatanProker.objects.create(
            program=cls.prog_a, urutan=1, rincian='IZIN-rincian', mitigasi='RAHASIA-mitigasi',
            program_indikator=cls.pi, masalah=cls.masalah, pj_teks='RAHASIA-pj-kegiatan')

    def setUp(self):
        reset_rate_limit('proker_ai')
        log = mock.patch.object(ai.logger, 'warning')  # galat yang sengaja dipicu tidak tercetak
        self.log = log.start()
        self.addCleanup(log.stop)
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)
        env = mock.patch.dict(os.environ, {'DEEPSEEK_API_KEY': ''})
        env.start()
        self.addCleanup(env.stop)
        self.client.force_login(self.kepala_a)

    def gerbang(self, enabled=True, proker=True, kunci='sk-uji'):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = enabled, proker, kunci
        cfg.save()

    def minta(self, jenis, program=None, **data):
        program = program or self.prog_a
        data.setdefault('bidang', (ai.BIDANG.get(jenis) or ('',))[0])
        return self.client.post(
            reverse('akreditasi:proker_ai_saran', args=[program.pk]), {'jenis': jenis, **data},
            HTTP_ACCEPT='application/json')


class GerbangTest(AiDasar):
    def test_gerbang_mati_bawaan(self):
        self.assertFalse(ai.ai_proker_aktif())
        self.gerbang(proker=False)
        self.assertFalse(ai.ai_proker_aktif())
        self.gerbang(enabled=False)
        self.assertFalse(ai.ai_proker_aktif())
        self.gerbang(kunci='')
        self.assertFalse(ai.ai_proker_aktif())
        self.gerbang()
        self.assertTrue(ai.ai_proker_aktif())

    def test_saran_tidak_memanggil_api_bila_gerbang_mati(self):
        self.gerbang(proker=False)  # AI umum menyala, modul ini tidak
        with mock.patch(PANGGIL) as panggil:
            hasil = self.minta('pendahuluan').json()
        panggil.assert_not_called()
        self.assertEqual((hasil['success'], hasil['teks'], hasil['hash']), (False, '', ''))

    def test_tidak_ada_permintaan_jaringan_selagi_gerbang_mati(self):
        galat = AssertionError('permintaan jaringan selagi gerbang mati')
        with mock.patch('requests.sessions.Session.request', side_effect=galat) as http, \
                mock.patch.object(socket.socket, 'connect', side_effect=galat) as soket, \
                mock.patch('socket.create_connection', side_effect=galat) as sambung:
            ai.ai_proker_aktif()
            for jenis in ai.JENIS_SARAN:
                self.assertFalse(ai.saran_ai(self.kepala_a, jenis, {'teks': 'a'})['success'])
            self.minta('pendahuluan')
            self.layar(self.prog_a, tahap=4)
        for tiruan in (http, soket, sambung):
            tiruan.assert_not_called()

    def test_tombol_ai_tidak_dirender_bila_mati(self):
        for tahap in (4, 5, 7):
            resp = self.layar(self.prog_a, tahap=tahap)
            self.assertNotContains(resp, 'Saran AI')
            self.assertNotContains(resp, 'ai_hash_')

    def test_tombol_ai_di_tiap_formulir_bila_menyala(self):
        self.gerbang()
        a, k = self.prog_a.pk, self.kegiatan.pk
        layar = reverse('akreditasi:proker_program_layar', args=[a])
        for url, jenis in (
                (f'{layar}?tahap=4', ('pendahuluan', 'latar_belakang', 'tujuan')),
                (f'{layar}?tahap=5', ('masalah_dokumen',)),
                (f'{layar}?tahap=7', ('rincian_kegiatan', 'mitigasi')),
                (f'{layar}?tahap=3', ('narasi_benchmark',)),
                (reverse('akreditasi:proker_tor', args=[a, k]), ('tor',)),
                (reverse('akreditasi:proker_indikator_profil', args=[a, self.indikator.pk]),
                 ('profil_indikator',))):
            resp = self.client.get(url)
            self.assertContains(resp, 'Saran AI')
            self.assertContains(resp, 'js/proker_ai')
            for satu in jenis:
                self.assertContains(resp, f'data-jenis="{satu}"')
                self.assertContains(resp, ai.peringatan(satu))

    def test_baris_praktik_terbaik_memakai_jenisnya(self):
        self.gerbang()
        BenchmarkIndikator.objects.create(
            indikator=self.indikator, tahun=self.tahun - 1, metode='PRAKTIK_TERBAIK',
            catatan='Lama')
        resp = self.layar(self.prog_a, tahap=3, indikator=self.indikator.pk)
        self.assertContains(resp, 'data-jenis="praktik_terbaik"')

    def test_profil_usulan_ditolak_tanpa_tombol(self):
        self.gerbang()
        ProgramIndikator.objects.filter(pk=self.pi.pk).update(status_penetapan='DITOLAK')
        resp = self.client.get(reverse(
            'akreditasi:proker_indikator_profil', args=[self.prog_a.pk, self.indikator.pk]))
        self.assertContains(resp, 'data-form-isian')
        self.assertNotContains(resp, 'Saran AI')

    def test_peringatan_menyebut_semua_yang_dikirim(self):
        for jenis in ai.JENIS_SARAN:
            kalimat = ai.peringatan(jenis)
            self.assertTrue(kalimat.startswith('Teks isian ini serta '), kalimat)
            self.assertTrue(kalimat.endswith(
                ' dikirim ke layanan AI di luar rumah sakit. Jangan menulis nama pasien, nomor '
                'rekam medis, atau rincian insiden.'), kalimat)
            for kunci in ai.DAFTAR_PUTIH[jenis]:
                if kunci not in ('teks', 'bagian'):
                    self.assertIn(ai.SEBUTAN[kunci], kalimat, (jenis, kunci))
        self.assertIn('nama unit, jenis program, tahun program, judul masalah, dan sumber data',
                      ai.peringatan('masalah_dokumen'))

    def test_skrip_tanpa_innerhtml(self):
        skrip = (Path(settings.BASE_DIR) / 'static/js/proker_ai.js').read_text(encoding='utf-8')
        self.assertNotIn('innerHTML', skrip)
        self.assertNotIn('insertAdjacentHTML', skrip)


class RuteTest(AiDasar):
    def setUp(self):
        super().setUp()
        self.gerbang()

    def test_saran_berhasil_dengan_hash(self):
        with mock.patch(PANGGIL, return_value=jawaban('  Baris 1\r\nBaris 2  ')) as panggil:
            hasil = self.minta('pendahuluan').json()
        self.assertEqual(hasil['teks'], 'Baris 1\nBaris 2')
        self.assertEqual(
            hasil['hash'], __import__('hashlib').sha256(b'Baris 1\nBaris 2').hexdigest())
        self.assertEqual(panggil.call_args.kwargs['timeout'], 45)

    def test_konteks_disanitasi(self):
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            self.minta('pendahuluan', teks='Keluhan Tn. Budi Santoso, No. RM 00123456.')
        prompt = panggil.call_args.args[0]
        self.assertIn('Keluhan', prompt)
        for bocor in ('Budi', 'Santoso', '00123456'):
            self.assertNotIn(bocor, prompt)

    def test_audit_log_ai_tercatat_tanpa_isi(self):
        with mock.patch(PANGGIL, return_value=jawaban()):
            self.minta('pendahuluan', teks='IZIN-teks-sunting')
        baris = AuditLog.objects.get(model_name='AI_DEEPSEEK')
        self.assertEqual(baris.user, self.kepala_a)
        self.assertIn('[SUKSES]', baris.detail)
        self.assertIn(f'jenis=pendahuluan program={self.prog_a.pk}', baris.detail)
        self.assertNotIn('IZIN', baris.detail + baris.object_repr)
        self.assertNotIn('Draf usulan', baris.detail + baris.object_repr)

    def test_saran_tidak_menyimpan_isian(self):
        sebelum = AuditLog.objects.exclude(model_name='AI_DEEPSEEK').count()
        with mock.patch(PANGGIL, return_value=jawaban()):
            self.assertTrue(self.minta('pendahuluan', teks='x').json()['success'])
        self.prog_a.refresh_from_db()
        self.assertEqual((self.prog_a.pendahuluan, self.prog_a.sumber_isian), ('', {}))
        self.assertEqual(AuditLog.objects.exclude(model_name='AI_DEEPSEEK').count(), sebelum)

    def test_saran_ai_unit_lain_403(self):
        with mock.patch(PANGGIL) as panggil:
            self.assertEqual(self.minta('pendahuluan', program=self.prog_b).status_code, 403)
        panggil.assert_not_called()

    def test_bukan_penyunting_403(self):
        self.client.force_login(self.kepala_irin)  # boleh membaca, tidak boleh menyunting
        with mock.patch(PANGGIL) as panggil:
            self.assertEqual(self.minta('pendahuluan').status_code, 403)
        panggil.assert_not_called()

    def test_anak_milik_program_lain_404(self):
        asing = MasalahUnit.objects.create(program=self.prog_b, judul='RAHASIA-unit-b')
        keg = KegiatanProker.objects.create(program=self.prog_b, urutan=1, rincian='RAHASIA')
        ind = IndikatorMutu.objects.create(
            kode_indikator='IMU-T94-009', nama_indikator='RAHASIA', jenis='IMU',
            unit=self.bangsal_b, target_nilai=1)
        with mock.patch(PANGGIL) as panggil:
            for jenis, objek in (('masalah_dokumen', asing.pk), ('mitigasi', keg.pk),
                                 ('tor', keg.pk), ('profil_indikator', ind.pk),
                                 ('narasi_benchmark', ind.pk), ('tor', ''),
                                 ('profil_indikator', 'abc')):
                self.assertEqual(self.minta(jenis, objek=objek).status_code, 404, jenis)
        panggil.assert_not_called()

    def test_jenis_tak_dikenal_400(self):
        with mock.patch(PANGGIL) as panggil:
            self.assertEqual(self.minta('insiden').status_code, 400)
            self.assertEqual(self.minta('pendahuluan', bidang='penutup').status_code, 400)
        panggil.assert_not_called()
        self.assertFalse(ai.saran_ai(self.kepala_a, 'insiden', {})['success'])

    def test_hanya_post(self):
        url = reverse('akreditasi:proker_ai_saran', args=[self.prog_a.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_galat_penyedia_tidak_diteruskan(self):
        for galat in ('Error API: PENYEDIA-rahasia', 'Error tidak terduga: PENYEDIA'):
            with mock.patch(PANGGIL, return_value={'success': False, 'error': galat}):
                hasil = self.minta('pendahuluan').json()
            self.assertFalse(hasil['success'])
            self.assertNotIn('PENYEDIA', hasil['error'])
        self.assertNotIn('PENYEDIA', str(self.log.call_args_list))

    def test_waktu_habis_disebut(self):
        galat = {'success': False, 'error': 'Koneksi ke AI timeout (45s). Coba lagi sebentar.'}
        with mock.patch(PANGGIL, return_value=galat):
            hasil = self.minta('pendahuluan').json()
        self.assertEqual(hasil['error'], ai.PESAN_WAKTU)

    def test_bentuk_jawaban_salah_ditolak(self):
        for data in (None, [], 'teks', {}, {'teks': 5}, {'teks': ['a']}, {'teks': '   '},
                     {'lain': 'a'}, {'teks': 'a' * (ai.BATAS_TEKS + 1)}):
            with mock.patch(PANGGIL, return_value={'success': True, 'data': data, 'error': None}):
                hasil = self.minta('pendahuluan').json()
            self.assertEqual((hasil['success'], hasil['teks'], hasil['error']),
                             (False, '', ai.PESAN_GAGAL), data)

    def test_dibatasi_sepuluh_per_menit(self):
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            status = [self.minta('pendahuluan').status_code for _ in range(11)]
        self.assertEqual(status, [200] * 10 + [429])
        self.assertEqual(panggil.call_count, 10)


class TeksPanjangTest(AiDasar):
    """Teks yang sedang disunting tidak pernah dipotong diam-diam."""

    def setUp(self):
        super().setUp()
        self.gerbang()

    def test_teks_terlalu_panjang_ditolak_sebelum_memanggil(self):
        for jenis, batas, tampil, data in (
                ('pendahuluan', 4000, '4.000', {}),
                ('narasi_benchmark', 2000, '2.000', {'objek': self.indikator.pk})):
            with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
                hasil = self.minta(jenis, teks='a' * (batas + 1), **data).json()
                panggil.assert_not_called()
                self.assertEqual(
                    hasil['error'], f'Teks ini lebih dari {tampil} huruf. Saran AI hanya untuk '
                                    'teks yang lebih pendek.')
                # Tepat di batas (baris baru CRLF dihitung satu huruf) dikirim utuh.
                teks = 'b\r\n' * (batas // 2)
                self.assertTrue(self.minta(jenis, teks=teks, **data).json()['success'])
                data_kirim = json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])
                self.assertEqual(data_kirim['teks'], ('b\n' * (batas // 2)).strip())

    def test_penyamaran_yang_memanjangkan_tidak_memotong(self):
        teks = 'Ny. Al, ' + 'x ' * 1990 + 'akhir'  # di bawah 4000, lewat 4000 sesudah disamarkan
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            self.minta('pendahuluan', teks=teks)
        kirim = json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])['teks']
        self.assertGreater(len(kirim), 4000)
        self.assertTrue(kirim.endswith('akhir'))

    def test_konteks_lain_dipotong_per_butir(self):
        KegiatanProker.objects.filter(pk=self.kegiatan.pk).update(rincian='r' * 5000)
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            self.assertTrue(self.minta('mitigasi', objek=self.kegiatan.pk).json()['success'])
        data = json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])
        self.assertEqual(len(data['rincian_kegiatan']), 4000)

    def test_jawaban_lebih_panjang_dari_isian_ditolak(self):
        with mock.patch(PANGGIL, return_value=jawaban('a' * 2001)):
            hasil = self.minta('narasi_benchmark', objek=self.indikator.pk).json()
        self.assertEqual((hasil['teks'], hasil['error']), ('', ai.PESAN_GAGAL))


class RangkaianSapaanTest(SimpleTestCase):
    """Ruling F9-R58. Kalimat dibangkitkan, bukan didaftar satu per satu."""

    SAPAAN = ('Tn', 'Ny', 'Nn', 'An', 'Bpk', 'Bapak', 'Ibu', 'Sdr', 'Sdri', 'Px', 'By', 'a.n')
    #: Sapaan yang dengan titik juga mengenali nama berhuruf kecil.
    BERTITIK = ('tn', 'ny', 'nn', 'an', 'sdr', 'by')

    def bersih(self, kalimat):
        """``kalimat``: pasangan (teks, kata nama yang tidak boleh tersisa)."""
        for teks, nama in kalimat:
            sisa = ai._samarkan(teks).lower()
            if any(n in sisa for n in nama):
                self.fail(f'nama lolos: {teks!r} -> {ai._samarkan(teks)!r}')

    def test_semua_rangkaian_sapaan(self):
        def kalimat():
            nama_uji = (('Budi', ('budi',)), ('Siti Aminah', ('siti', 'aminah')),
                        ('M. Yusuf', ('yusuf',)))
            for panjang in (1, 2, 3):
                for rangkaian in itertools.product(self.SAPAAN, repeat=panjang):
                    for pemisah in ('.', '. ', ' ', ', '):
                        deret = pemisah.join(rangkaian) + pemisah
                        for nama, kata in nama_uji:
                            yield f'{deret}{nama} dirawat.', kata
                            yield f'Keluhan dari {deret}{nama} dicatat.', kata
        self.bersih(kalimat())

    def test_rangkaian_huruf_kecil_bertitik(self):
        semua = [s.lower() for s in self.SAPAAN]

        def kalimat():
            for panjang in (1, 2, 3):
                for depan in itertools.product(semua, repeat=panjang - 1):
                    for akhir in self.BERTITIK:
                        for pemisah in ('.', '. '):
                            deret = pemisah.join((*depan, akhir)) + pemisah
                            yield f'{deret}siti aminah', ('siti', 'aminah')
                            yield f'laporan {deret}budi.', ('budi',)

        def campuran():
            # Pemisah berbeda dalam satu rangkaian, sesudah sapaan bertitik.
            sela = ('.', '. ', ' ', ', ')
            for awal in self.BERTITIK:
                for dua, tiga in itertools.product(self.SAPAAN, repeat=2):
                    for x, y in itertools.product(sela, repeat=2):
                        # "an" dan "by" tanpa tanda baca dibaca sebagai nama.
                        yield f'{awal}. {dua}{x}{tiga}{y}Budi dirawat.', ('budi',)
        self.bersih(kalimat())
        self.bersih(campuran())

    def test_nama_sesudah_sapaan_bertitik_disamarkan_utuh(self):
        self.bersih((t, n) for t, n in (
            ('Ny. Siti aminah', ('siti', 'aminah')), ('Ny. Siti binti Ahmad', ('siti', 'ahmad')),
            ('tn. budi Santoso', ('budi', 'santoso')), ('Ny. Siti Ny. Aminah', ('siti', 'aminah')),
            ('Ibu Siti By. ani', ('siti', 'ani')), ('Tn. Budi, An. By. Ny. Siti', ('budi', 'siti')),
            ('Px, Ani\nBAPAK.Siti', ('ani', 'siti')), ('tn. Ani Bpk. Siti', ('ani', 'siti')),
            ('pasien Budi Ibu, Siti', ('budi', 'siti')), ('Ibu Nur pasien Budi', ('nur', 'budi')),
            ('NY.budi\npasien bernama siti', ('budi', 'siti')),
            ('BY. Nn. Santoso  A.N. a.n Ahmad', ('santoso', 'ahmad')),
            ('By. SDR. budi PASIEN Sdri ahmad', ('budi', 'ahmad')),
            ('tn. Nur ani pasien (Al-Amin)', ('nur', 'ani', 'amin')),
            ('nn, M. Ani Al-Amin M. Aminah Ibu A.N.Siti', ('aminah', 'siti'))))

    def test_tabel_angka_utuh(self):
        for teks in ('Capaian 0.85 0.90 0.95', 'Rata-rata 62.5 70.2 80.1 90.3 95.4',
                     '62 75 80 90 100', '62\t75\t80\t90\t100', '2023 2024 2025 2026',
                     '2023\t2024\t2025\t2026\t2027'):
            self.assertEqual(ai._samarkan(teks), teks)

    def test_telepon_dan_nik_tetap_disamarkan(self):
        for nomor in ('0812-3456-7890', '0812 3456 7890', '0812.3456.7890', '+62 812 3456 7890',
                      '022-7654321', '6281234567890', '0812 3456 7890 12-34-56', '+6281234567890', '3273 0123 4567 8901',
                      '3273.0123.4567.8901', '3273-0123-4567-8901', '2023 2024 2025 8901'):
            self.assertNotIn(nomor[-4:], ai._samarkan(f'Hubungi {nomor}.'), nomor)
        # Nomor sesudah telepon tetap disamarkan utuh.
        for teks in ('+6281234567890 12-34-56', '0812 3456 7890 12-34-56'):
            self.assertNotIn('34-56', ai._samarkan(teks), teks)

    def test_kalimat_baru_sesudah_ibu_bapak_an(self):
        # "An." tidak ikut: lapis 1 sudah menyamarkan kata sesudahnya.
        for sapaan in ('Ibu', 'Bapak'):
            for kata in ('Target', 'Melahirkan', 'Direktur', 'PONEK', 'Kota', 'Nasional', 'Post',
                         'Partum', 'Error'):
                teks = f'Angka Kematian {sapaan}. {kata} 2027'
                self.assertEqual(ai._samarkan(teks), teks)
        self.bersih((f'{s}. Budi', ('budi',)) for s in ('Ibu', 'Bapak', 'An'))

    def test_waktu_pada_deretan_spasi(self):
        kunci = ('rm', 'no. rm', 'rekam medis', 'reg', 'registrasi', 'bpjs', 'nik', 'ktp', 'kk',
                 'no', 'lahir', 'tanggal lahir', 'tgl', 'dob', 'ttl', 'pasien', 'pasien (',
                 'pasien bernama', *self.SAPAAN, *(f'{s}.' for s in self.SAPAAN))
        teks_uji = [k + isi * 12000 for k in kunci for isi in (' ', '\t', '\n', ' \n', '\r\n')]
        teks_uji += [(f'{s} ' * 6000)[:12000] for s in ('tn', 'tn.', 'Ibu,', 'an. an')]
        teks_uji += ['tn' + ',' * 12000]
        for teks in teks_uji:
            mulai = time.perf_counter()
            ai._samarkan(teks)
            self.assertLess(time.perf_counter() - mulai, 1, repr(teks[:30]))

    def test_deretan_spasi_dirapatkan_tanpa_membuang_baris_baru(self):
        self.assertEqual(ai._samarkan('Satu      dua\n\n\n\n\ntiga'), 'Satu  dua\n\ntiga')


class PenyamaranBerlapisTest(SimpleTestCase):
    """Ruling F9-R59: lapis 2 hanya menambah samaran atas hasil lapis 1."""

    POTONGAN = (
        'pasien', 'Pasien:', 'pasien (', 'An.', 'Tn.', 'tn.', 'Ny', 'Ibu', 'a.n.', 'By-', 'bin', 'M.',
        'Budi', 'budi', 'Siti', 'rahman', "Ma'ruf", 'Bayi', 'dirawat', 'RM', 'No. RM', 'nik', 'bpjs',
        'lahir', 'bayi baru lahir', '12-34-56', '00123456', '57-05-79-07', '6770', '2026',
        '3273 0123 4567 8901', '0812 3456 7890', '62 812 3456 7890', '01/02/1980', '92,5%')

    def test_hanya_menambah_samaran(self):
        """Tidak ada huruf yang disamarkan lapis 1 terbaca lagi (menurut letak, bukan kata)."""
        acak = random.Random(59)
        for _ in range(3000):
            teks = ''.join(acak.choice(self.POTONGAN) + acak.choice((' ', ' ', '. ', ', ', '-', '\n', ''))
                           for _ in range(acak.randint(2, 9)))
            muncul_lagi = set(ai._samar(teks)[1]) - set(ai._lapis1(teks)[1])
            self.assertEqual(muncul_lagi - {None}, set(), repr(teks))

    def test_temuan_tidak_menyebar_ke_kemunculan_lain(self):
        """Hanya letak yang ditemukan yang disamarkan; kata dan tahun yang sama di tempat lain utuh."""
        n, tgl = '[NAMA_PASIEN_DISAMARKAN]', '[TGL_LAHIR_DISAMARKAN]'
        angka = '[ANGKA_DISAMARKAN]'
        for teks, hasil in (
                ('Angka lahir hidup periode 01/01/2025 s.d. 31/12/2025. Program kerja 2025 target 2025',
                 f'Angka lahir hidup periode {tgl} s.d. 31/12/2025. Program kerja 2025 target 2025'),
                ('Berat Lahir Rendah (BBLR) per 01-01-2026. Rencana 2026: target 2026 naik',
                 f'Berat Lahir Rendah (BBLR) per {tgl}. Rencana 2026: target 2026 naik'),
                ('Kendali reg 2026. Rencana 2026', f'Kendali reg {angka}. Rencana 2026'),
                ('0812 2025 2026. Program 2025 dan 2026', f'{angka}. Program 2025 dan 2026'),
                ('Pendaftaran Pasien\nMutu pelayanan dinilai. Indikator mutu',
                 f'Pendaftaran Pasien\n{n} pelayanan dinilai. Indikator mutu'),
                ('Keselamatan Pasien\nIndikator mutu dipantau. Indikator yang belum tercapai',
                 f'Keselamatan Pasien\n{n} mutu dipantau. Indikator yang belum tercapai'),
                ('Identifikasi Pasien Benar dilakukan dan harus benar',
                 f'Identifikasi Pasien {n} dilakukan dan harus benar'),
                ('Ibu Ketua Komite Mutu. Komite Mutu rapat; mutu dijaga',
                 f'Ibu {n}. Komite Mutu rapat; mutu dijaga'),
                ('Keselamatan Pasien (SKP) dinilai. SKP 1 sampai SKP 6',
                 f'Keselamatan Pasien ({n}) dinilai. SKP 1 sampai SKP 6'),
                ('Ibu Indah melapor cuaca yang indah', f'Ibu {n} melapor cuaca yang indah'),
                ('Pasien Sehat Walafiat. Ibu hamil harus sehat', f'Pasien {n}. Ibu hamil harus sehat'),
                ('Ibu Al-Amin dan Sutrisno et al.', f'Ibu {n} dan Sutrisno et al.')):
            self.assertEqual(ai._samarkan(teks), hasil, teks)

    def test_inisial_sesudah_istilah_tersamar(self):
        for teks, hasil in (('Pasien JKN A', 'Pasien JKN [NAMA_PASIEN_DISAMARKAN]'),
                            ('pasien Gagal A', 'pasien Gagal [NAMA_PASIEN_DISAMARKAN]'),
                            ('Pasien Stroke A dirawat',
                             'Pasien Stroke [NAMA_PASIEN_DISAMARKAN] dirawat')):
            self.assertEqual(ai._samarkan(teks), hasil, teks)

    def test_bentuk_yang_disamarkan(self):
        for teks, bocor in (
                ('An. pasien Siti rahman', 'siti|rahman'),
                ('Tn. pasien Budi santoso dirawat', 'budi|santoso'),
                ('An. pasien Budi bin ahmad', 'budi|ahmad'), ('An. pasien Bayi budi', 'budi'),
                ('An. Pasien Siti rahman', 'siti|rahman'), ('Tn-Budi dirawat', 'budi'),
                ('bayi baru lahir RM 12-34-56-78', '12|34|56|78'),
                ('Bayi baru lahir, No. RM 00-12-34-56', '12|34|56'),
                ('Berat lahir rendah RM 12.34.56.78', '12|34|56|78'),
                ('No. 57-05-79-07 2026', '57|79'), ('RM6770/08129876543', '6770|9876'),
                ('nik4458-2815-0789-0522 2026', '4458|2815|0789|0522'),
                ('62 812 3456 7890', '812|3456|7890'), ('12 34 56/022-7654321', '7654321'),
                ('An. Sdr bin  RM 12-34-56', '12|34|56')):
            hasil = ai._samarkan(teks).lower()
            for satu in bocor.split('|'):
                self.assertNotIn(satu, hasil, teks)


class PenyamaranTest(AiDasar):
    def kirim(self, teks):
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            ai.saran_ai(self.kepala_a, 'pendahuluan', {'teks': teks})
        return json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])['teks']

    def test_frasa_pasien_biasa_utuh(self):
        self.gerbang()
        for teks in ('Meningkatkan keselamatan pasien di ruang rawat inap',
                     'Kepatuhan identifikasi pasien sebelum pemberian obat belum tercapai',
                     'Risiko Pasien Jatuh', 'Keselamatan Pasien Rawat Inap', 'Pasien IGD dan ICU',
                     'Kepatuhan Identifikasi Pasien Sebelum Pemberian Obat'):
            self.assertEqual(self.kirim(teks), teks)

    def test_nama_disamarkan(self):
        self.gerbang()
        tanda = '[NAMA_PASIEN_DISAMARKAN]'
        self.assertEqual(self.kirim('Pasien Budi Santoso jatuh'), f'Pasien {tanda} jatuh')
        for teks in ('tn. budi santoso', 'TN. BUDI SANTOSO', 'Ny.Siti', 'Sdr. budi', 'by. ani',
                     'An. Budi', 'pasien Tn. Budi Santoso'):
            hasil = self.kirim(teks)
            self.assertIn(tanda, hasil, teks)
            for nama in ('budi', 'santoso', 'siti', 'ani,'):
                self.assertNotIn(nama, hasil.lower(), teks)

    def test_pola_lapisan_bersama_tetap_jalan(self):
        self.gerbang()
        hasil = self.kirim('Pasien jatuh, No. RM 00123456, telepon 081234567890.')
        self.assertIn('Pasien jatuh', hasil)
        for bocor in ('00123456', '081234567890'):
            self.assertNotIn(bocor, hasil)

    def test_nomor_tidak_lolos_karena_kata_kuncinya_tertelan(self):
        for teks, bocor in (
                ('Tn. Budi Santoso RM 12-34-56', '12-34-56'),
                ('tn. budi rm 123456', '123456'),
                ('Pasien Rekam Medis 00123456', '00123456'),
                ('pasien Lahir 01/02/1980', '01/02/1980'),
                ('An. Budi Lahir 01/02/1980', '01/02/1980')):
            self.assertNotIn(bocor, ai._samarkan(teks), teks)

    def test_sapuan_sapaan_nama_kata_kunci_pemisah_nilai(self):
        nilai = {
            'RM': ('12-34-56', '123456', '12.34.56.78'),
            'No. RM': ('00123456', '12.34.56'),
            'Rekam Medis': ('00123456', '12-34-56-78'),
            'NIK': ('3273012345678901',),
            'lahir': ('01/02/1980',),
            'Lahir': ('01-02-1980',),
            'HP': ('081234567890', '+6281234567890'),
        }
        sisa, jumlah = [], 0
        for sapaan in ('Tn.', 'tn.', 'Ny.', 'An.', 'pasien', 'Pasien'):
            for nama in ('budi santoso', 'Budi Santoso', 'BUDI SANTOSO'):
                for kunci, daftar in nilai.items():
                    for pemisah in (' ', ': ', '\n'):
                        for satu in daftar:
                            jumlah += 1
                            teks = f'{sapaan}{pemisah if pemisah == chr(10) else " "}{nama}{pemisah}{kunci}{pemisah}{satu}'
                            hasil = ai._samarkan(teks)
                            # Nama huruf kecil hanya dapat dikenali sesudah sapaan.
                            berhuruf_besar = nama != 'budi santoso' or sapaan.endswith('.')
                            bocor = satu in hasil or (berhuruf_besar and any(
                                k in hasil.lower() for k in ('budi', 'santoso')))
                            if bocor:
                                sisa.append((teks, hasil))
        # Sapaan tanpa titik, tanda baca sesudah "pasien", inisial, dan angka berpemisah.
        for sapaan in ('Tn', 'Ny', 'Nn', 'An', 'Bpk', 'Bapak', 'Ibu', 'Sdr', 'Sdri', 'Px', 'a.n.',
                       'Pasien:', 'pasien (', 'pasien bernama', 'Pasien Anak', 'Pasien Bedah'):
            for nama in ('Budi Santoso', 'BUDI SANTOSO', 'M. Budi', 'Hj. Santoso'):
                for kunci, satu in (('RM', '12 34 56'), ('RM', '1234'), ('No. RM', '12\u201334\u201356'),
                                    ('lahir pada', '01.02.1980'), ('DOB', '1980-02-01'),
                                    ('TTL: Bandung,', '01-02-1980'), ('HP', '0812 3456 7890'),
                                    ('HP', '+62 812-3456-7890'), ('NIK', '3273 0123 4567 8901'),
                                    ('BPJS', '0001-2345-67890')):
                    jumlah += 1
                    teks = f'{sapaan} {nama} {kunci} {satu}'
                    hasil = ai._samarkan(teks)
                    if satu in hasil or any(k in hasil.lower() for k in ('budi', 'santoso')):
                        sisa.append((teks, hasil))
        self.assertEqual(sisa[:5], [], f'{len(sisa)} dari {jumlah} bocor')

    def test_nomor_tanpa_kata_kunci_disamarkan(self):
        angka = '[ANGKA_DISAMARKAN]'
        for nomor in ('12-34-56', '12.34.56', '12-34-56-78', '123456', '123456789012345'):
            self.assertEqual(ai._samarkan(f'Berkas {nomor} belum kembali.'),
                             f'Berkas {angka} belum kembali.', nomor)

    def test_angka_biasa_utuh(self):
        for teks in ('Rp 1.500.000', 'Rp 12.500.000', 'tahun 2026', '95,5%', '0,123456',
                     'rerata 66.66666666666667', 'tanggal 01-02-2026', 'periode 2026-12-25',
                     '12345 kunjungan'):
            self.assertEqual(ai._samarkan(teks), teks)

    def test_nama_huruf_besar_dan_setelah_ganti_baris_disamarkan(self):
        for teks in ('Pasien BUDI SANTOSO', 'pasien\nBudi Santoso', 'Pasien\r\n\r\nBudi Santoso'):
            hasil = ai._samarkan(teks)
            self.assertIn('[NAMA_PASIEN_DISAMARKAN]', hasil, teks)
            for nama in ('budi', 'santoso'):
                self.assertNotIn(nama, hasil.lower(), teks)

    def test_frasa_rumah_sakit_tidak_dianggap_nama(self):
        for teks in ('Keselamatan Pasien Rumah Sakit', 'Pasien Gawat Darurat', 'Pasien Lansia',
                     'Pasien Anak dan Pasien Dewasa', 'Pasien Bedah', 'Pasien Baru',
                     'Pasien Lama', 'Pasien Umum', 'Pasien HD', 'Pasien TB', 'Pasien HIV',
                     'Pasien COVID-19', 'Asuhan Pasien Terintegrasi', 'Pasien ODGJ'):
            self.assertEqual(ai._samarkan(teks), teks)

    def test_jawaban_bertanda_samaran_ditolak(self):
        self.gerbang()
        with mock.patch(PANGGIL, return_value=jawaban('Kepada [NAMA_PASIEN_DISAMARKAN] disarankan')):
            hasil = self.minta('pendahuluan').json()
        self.assertEqual((hasil['success'], hasil['teks'], hasil['error']),
                         (False, '', ai.PESAN_GAGAL))


class HakDicabutTest(AiDasar):
    def test_403_hak_sunting_berupa_json_berpesan_sendiri(self):
        self.gerbang()
        type(self.prog_a).objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        with mock.patch(PANGGIL) as panggil:
            resp = self.minta('pendahuluan')
        panggil.assert_not_called()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['error'], 'Anda tidak lagi bisa menyunting program ini. '
                         'Salin tulisan Anda.')


class TenggatTest(AiDasar):
    def setUp(self):
        super().setUp()
        self.gerbang()

    def test_tenggat_total_tidak_menunggu_panggilan_lambat(self):
        lepas = threading.Event()
        self.addCleanup(lepas.set)

        def lambat(*args, **kwargs):
            lepas.wait(20)
            return jawaban()

        with mock.patch.object(ai, 'BATAS_WAKTU', 0.2), mock.patch(PANGGIL, side_effect=lambat):
            mulai = time.monotonic()
            hasil = self.minta('pendahuluan').json()
            lama = time.monotonic() - mulai
        self.assertEqual((hasil['success'], hasil['teks'], hasil['error']),
                         (False, '', ai.PESAN_WAKTU))
        self.assertLess(lama, 5)

    def test_panggilan_bersama_berjalan_di_dalam_tenggat(self):
        respons = mock.Mock()
        respons.json.return_value = {'choices': [{'message': {'content': '{"teks": "Usulan"}'}}]}
        SystemConfig.get_solo()  # thread memakai salinan cache, seperti sesudah cek gerbang
        with mock.patch('akreditasi.ai_service.requests.post', return_value=respons) as post:
            hasil = ai.saran_ai(self.kepala_a, 'pendahuluan', {'unit': 'Unit X'})
        self.assertEqual((hasil['success'], hasil['teks']), (True, 'Usulan'))
        self.assertEqual(post.call_args.kwargs['timeout'], 45)


class FormulirTambahTest(AiDasar):
    def setUp(self):
        super().setUp()
        self.gerbang()

    def data(self, jenis, **isi):
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            self.assertTrue(self.minta(jenis, objek='', **isi).json()['success'])
        return json.loads(panggil.call_args.args[0].split('DATA:\n', 1)[1])

    def test_ketikan_formulir_tambah_ikut(self):
        self.assertEqual(
            self.data('masalah_dokumen', judul=' Obat tertukar Tn. Budi ')['judul_masalah'],
            'Obat tertukar [NAMA_PASIEN_DISAMARKAN]')
        self.assertEqual(
            self.data('mitigasi', rincian='Telusur obat')['rincian_kegiatan'], 'Telusur obat')
        self.assertEqual(self.data('rincian_kegiatan', teks='Telusur')['teks'], 'Telusur')

    def test_formulir_tambah_kosong_diberi_pesan(self):
        for jenis, isi, pesan in (
                ('masalah_dokumen', {'judul': '  ', 'teks': 'a'}, 'Isi judul masalah dulu.'),
                ('mitigasi', {'teks': 'a'}, 'Isi rincian kegiatan dulu.'),
                ('rincian_kegiatan', {'teks': ' '}, 'Isi rincian kegiatan dulu.')):
            with mock.patch(PANGGIL) as panggil:
                hasil = self.minta(jenis, objek='', **isi).json()
            panggil.assert_not_called()
            self.assertEqual((hasil['success'], hasil['error']), (False, pesan))

    def test_isian_lama_memakai_data_tersimpan(self):
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            self.minta('masalah_dokumen', objek=self.masalah.pk, judul='Kiriman lain')
        self.assertNotIn('Kiriman lain', panggil.call_args.args[0])


class DaftarPutihTest(AiDasar):
    """F9-R27: penanda di isian terlarang tidak pernah sampai ke prompt, untuk tiap jenis."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        a, tahun = cls.prog_a, cls.tahun
        penyusun = make_user('rahasia_pengguna', 'KEPALA_UNIT', unit=cls.bangsal_b,
                             full_name='RAHASIA Nama Lengkap')
        a.dibuat_oleh, a.nama_penyusun = penyusun, 'RAHASIA-penyusun'
        for bidang in ('pendahuluan', 'latar_belakang', 'tujuan_umum', 'tujuan_khusus',
                       'cara_melaksanakan', 'evaluasi_pelaporan', 'pencatatan_pelaporan',
                       'penutup'):
            setattr(a, bidang, f'RAHASIA-bab-{bidang}')
        a.save()
        cls.kepala_a.profile.full_name = 'RAHASIA Kepala'
        cls.kepala_a.profile.save()
        PersetujuanProker.objects.create(
            program=a, aksi='KEMBALIKAN', oleh=penyusun, catatan='RAHASIA-persetujuan',
            nama_pelaku='RAHASIA-pelaku')
        insiden = InsidenKeselamatan.objects.create(
            unit=cls.bangsal_a, tanggal_kejadian=date(tahun - 1, 3, 1), jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='RAHASIA-lokasi',
            deskripsi_kejadian='RAHASIA-insiden', tindakan_segera='RAHASIA-tindakan')
        RencanaTindakLanjut.objects.create(
            program=a, tahun=tahun, insiden=insiden, indikator=cls.indikator, pemicu='MANUAL',
            akar_masalah=['RAHASIA-akar'], rtl_capa='RAHASIA-capa', pj='RAHASIA-pj-rtl')
        RisikoUnit.objects.create(
            unit=cls.bangsal_a, tahun=tahun, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko='RAHASIA-risiko', deskripsi_risiko='RAHASIA-deskripsi', dampak=2,
            probabilitas=2, strategi_mitigasi='KURANGI', rencana_aksi='RAHASIA-aksi',
            pj_mitigasi='RAHASIA-pj', akar_masalah_rca='RAHASIA-rca')
        IndikatorMutu.objects.filter(pk=cls.indikator.pk).update(**{
            f: f'RAHASIA-profil-{f}' for f in (
                'dasar_pemikiran', 'tujuan', 'definisi_operasional', 'kriteria_inklusi',
                'kriteria_eksklusi', 'metode_pengumpulan', 'sumber_data', 'instrumen',
                'populasi_sampel', 'periode_pengumpulan', 'periode_analisis', 'penyajian_data',
                'rujukan_regulasi')})
        cls.masalah.risiko = RisikoUnit.objects.get(jenis_risiko='RAHASIA-risiko')
        cls.masalah.save(update_fields=['risiko'])
        PelaksanaanKegiatan.objects.create(
            kegiatan=cls.kegiatan, bulan=1, status='TIDAK_DILAKUKAN',
            alasan='RAHASIA-alasan', catatan='RAHASIA-catatan-pelaksanaan')
        ValidasiDataIndikator.objects.create(
            indikator=cls.indikator, tahun=tahun - 1, bulan=1, pemicu='BARU', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=10, status='TERVALIDASI', catatan='RAHASIA-validasi')
        ItemRAB.objects.create(
            kegiatan=cls.kegiatan, uraian='RAHASIA-rab', volume=1, satuan='RAHASIA-sat',
            harga_satuan=1)
        ResponSurvei.objects.create(
            unit=cls.bangsal_a, instrumen=InstrumenSurvei.objects.create(
                kode='T94-S', judul='Survei Uji', jenis='RANAP'),
            mode='PETUGAS', no_rm='RAHASIA-rm', identitas={'nama': 'RAHASIA-responden'},
            saran_1='RAHASIA-saran-1', saran_2='RAHASIA-saran-2')
        DataUnitTahunan.objects.create(
            unit=cls.bangsal_a, tahun=tahun - 1, manual={'catatan': 'RAHASIA-data'})
        tor = TorKegiatan.objects.create(
            kegiatan=cls.kegiatan, latar_belakang='RAHASIA-tor', pj='RAHASIA-pj-tor')
        BuktiProker.objects.create(
            jenis='LAINNYA', nama='RAHASIA-berkas.pdf', path='RAHASIA/path', program=a)
        BuktiProker.objects.create(jenis='TOR', nama='RAHASIA-berkas-tor.pdf', tor=tor)
        for metode in ('INTERNAL', 'PRAKTIK_TERBAIK'):
            BenchmarkIndikator.objects.create(
                indikator=cls.indikator, tahun=tahun - 1, metode=metode,
                sumber='RAHASIA-sumber', catatan='RAHASIA-catatan-bm')

    def test_setiap_jenis_hanya_mengirim_daftar_putih(self):
        self.gerbang()
        objek = {
            'masalah_dokumen': self.masalah.pk, 'mitigasi': self.kegiatan.pk,
            'rincian_kegiatan': self.kegiatan.pk, 'tor': self.kegiatan.pk,
            'perspektif_bsc': self.kegiatan.pk, 'profil_indikator': self.indikator.pk,
            'narasi_benchmark': self.indikator.pk, 'praktik_terbaik': self.indikator.pk}
        self.assertEqual(set(ai.DAFTAR_PUTIH), set(ai.JENIS_SARAN))
        self.assertEqual(set(ai.BIDANG), set(ai.JENIS_SARAN))
        for jenis in ai.JENIS_SARAN:
            for bidang in ai.BIDANG[jenis] or ('',):
                reset_rate_limit('proker_ai')
                with self.subTest(jenis=jenis, bidang=bidang), \
                        mock.patch(PANGGIL, return_value=jawaban()) as panggil:
                    hasil = self.minta(
                        jenis, bidang=bidang, objek=objek.get(jenis, ''),
                        teks='IZIN-teks-sunting',
                        # Kunci tambahan dari peramban tidak boleh ikut terkirim.
                        unit='RAHASIA-kiriman', masalah='RAHASIA-kiriman').json()
                    self.assertTrue(hasil['success'])
                    prompt = panggil.call_args.args[0]
                    kirim = prompt + panggil.call_args.kwargs['system_prompt']
                    self.assertNotIn('rahasia', kirim.lower())
                    data = json.loads(prompt.split('DATA:\n', 1)[1])
                    self.assertLessEqual(set(data), set(ai.DAFTAR_PUTIH[jenis]))
                    self.assertEqual(data['unit'], 'Bangsal A Uji')
                    self.assertEqual(data['teks'], 'IZIN-teks-sunting')

    def test_isian_yang_diizinkan_ikut(self):
        self.assertEqual(
            ai.konteks_saran(self.prog_a, 'latar_belakang', 'latar_belakang')['masalah'],
            ['IZIN-judul-masalah'])
        konteks = ai.konteks_saran(
            self.prog_a, 'profil_indikator', 'tujuan', objek=str(self.indikator.pk))
        self.assertEqual(
            (konteks['nama_indikator'], konteks['numerator']),
            ('IZIN-nama-indikator', 'IZIN-numerator'))

    def test_saran_ai_menyaring_kunci_asing(self):
        self.gerbang()
        with mock.patch(PANGGIL, return_value=jawaban()) as panggil:
            ai.saran_ai(self.kepala_a, 'pendahuluan', {
                'unit': 'Unit X', 'masalah': ['RAHASIA'], 'nama_penyusun': 'RAHASIA'})
        self.assertNotIn('RAHASIA', panggil.call_args.args[0])


class SumberIsianTest(AiDasar):
    """Label AI hanya bila teks yang disimpan sama persis dengan usulan."""

    def setUp(self):
        super().setUp()
        self.hash = __import__('hashlib').sha256(TEKS.encode()).hexdigest()
        self.crlf = TEKS.replace('\n', '\r\n')

    def test_perbarui_sumber(self):
        program = self.prog_a
        program.sumber_isian = {}
        self.assertTrue(perbarui_sumber(program, 'pendahuluan', TEKS, self.hash))
        self.assertEqual(program.sumber_isian['pendahuluan'], 'AI')
        self.assertTrue(perbarui_sumber(program, 'pendahuluan', TEKS + '.', self.hash))
        self.assertEqual(program.sumber_isian['pendahuluan'], 'MANUAL')

    def test_sumber_isian_ai_lalu_manual(self):
        self.isian(self.prog_a, tahap=4, pendahuluan=self.crlf, ai_hash_pendahuluan=self.hash)
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.pendahuluan, TEKS)
        self.assertEqual(self.prog_a.sumber_isian, {'pendahuluan': 'AI'})
        self.isian(self.prog_a, tahap=4, pendahuluan=self.crlf + '!', ai_hash_pendahuluan=self.hash)
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.sumber_isian, {'pendahuluan': 'MANUAL'})

    def test_hash_saja_bukan_isian(self):
        url = reverse('akreditasi:proker_program_isian', args=[self.prog_a.pk])
        self.assertEqual(self.client.post(url, {'ai_hash_pendahuluan': self.hash}).status_code, 400)

    def test_masalah(self):
        isian = dict(judul='Masalah AI', uraian=self.crlf, sumber_data='1', u=1, s=1, g=1,
                     dampak=1, probabilitas=1, ai_hash_uraian=self.hash)
        self.client.post(
            reverse('akreditasi:proker_masalah_tambah', args=[self.prog_a.pk]), isian)
        m = MasalahUnit.objects.get(judul='Masalah AI')
        self.assertEqual(m.sumber_isian, {'uraian': 'AI'})
        ubah = reverse('akreditasi:proker_masalah_ubah', args=[self.prog_a.pk, m.pk])
        # Kirim ulang tanpa ubahan pada uraian (CRLF) tidak menghapus label.
        del isian['ai_hash_uraian']
        self.client.post(ubah, {**isian, 'judul': 'Judul baru'})
        m.refresh_from_db()
        self.assertEqual(m.sumber_isian, {'uraian': 'AI'})
        self.client.post(ubah, {**isian, 'uraian': 'Diketik sendiri'})
        m.refresh_from_db()
        self.assertEqual(m.sumber_isian, {'uraian': 'MANUAL'})

    def test_kegiatan(self):
        isian = dict(rincian=self.crlf, mitigasi='Manual', kelompok='MUTU', metode='LAINNYA',
                     ai_hash_rincian=self.hash)
        self.client.post(
            reverse('akreditasi:proker_kegiatan_tambah', args=[self.prog_a.pk]), isian)
        k = self.prog_a.kegiatan.get(urutan=2)
        self.assertEqual(k.sumber_isian, {'rincian': 'AI'})
        url = reverse('akreditasi:proker_kegiatan_ubah', args=[self.prog_a.pk, k.pk])
        self.client.post(url, {**isian, 'mitigasi': self.crlf, 'ai_hash_mitigasi': self.hash,
                               'ai_hash_rincian': ''})
        k.refresh_from_db()
        self.assertEqual(k.sumber_isian, {'rincian': 'AI', 'mitigasi': 'AI'})
        self.client.post(url, {**isian, 'rincian': 'Diketik sendiri', 'mitigasi': self.crlf})
        k.refresh_from_db()
        self.assertEqual(k.sumber_isian, {'rincian': 'MANUAL', 'mitigasi': 'AI'})

    def test_tor(self):
        url = reverse('akreditasi:proker_tor', args=[self.prog_a.pk, self.kegiatan.pk])
        self.client.post(url, {'latar_belakang': self.crlf, 'ai_hash_latar_belakang': self.hash})
        tor = TorKegiatan.objects.get(kegiatan=self.kegiatan)
        self.assertEqual(tor.sumber_isian, {'latar_belakang': 'AI'})
        self.client.post(url, {'latar_belakang': 'Diketik sendiri'})
        tor.refresh_from_db()
        self.assertEqual(tor.sumber_isian, {'latar_belakang': 'MANUAL'})

    def test_benchmark(self):
        url = reverse('akreditasi:proker_benchmark_simpan', args=[self.prog_a.pk])
        isian = dict(indikator=self.indikator.pk, tahun=self.tahun - 1, metode='PRAKTIK_TERBAIK',
                     sidik='', catatan=self.crlf, ai_hash_catatan=self.hash)
        self.client.post(url, isian)
        baris = BenchmarkIndikator.objects.get(indikator=self.indikator)
        self.assertEqual(baris.sumber_isian, {'catatan': 'AI'})

    def test_hash_bertahan_pada_formulir_ditolak(self):
        self.gerbang()
        resp = self.client.post(
            reverse('akreditasi:proker_masalah_tambah', args=[self.prog_a.pk]),
            {'uraian': TEKS, 'ai_hash_uraian': self.hash})  # judul kosong: ditolak
        self.assertContains(resp, f'name="ai_hash_uraian" value="{self.hash}"')
