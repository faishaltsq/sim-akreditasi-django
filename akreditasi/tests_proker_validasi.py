"""Tes layanan validasi data PMKP 5 (Task 4.3)."""
import datetime as dt
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import (
    MasalahUnit, PenugasanPMKP, ProgramIndikator, ValidasiDataIndikator,
)
from akreditasi.proker_services import alur, validasi
from akreditasi.proker_services.alur import AlurDitolak, jalankan_aksi
from akreditasi.proker_services.program import buat_program, tahun_data
from akreditasi.proker_services.validasi import ValidasiDitolak
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import make_kunjungan, make_pasien, make_unit, make_user

HARI_INI = dt.date(2028, 6, 1)


def kasus(nomor, bukti='Rekam medis', penyebab='Lonjakan pasien'):
    return {'kasus': nomor, 'bukti': bukti, 'penyebab': penyebab}


class ValidasiDasar(TestCase):
    def setUp(self):
        patcher = mock.patch('django.utils.timezone.localdate', return_value=HARI_INI)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.l1 = make_unit('V43-DIR', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('V43-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('V43-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4, _ = UnitKerja.objects.update_or_create(code='BANGSAL-INTERNA', defaults={
            'name': 'Bangsal Interna', 'level': 4, 'jenjang_proker': 4, 'induk_proker': self.l3,
            'is_active': True})
        self.kepala = make_user('kepala_v43', 'KEPALA_UNIT', unit=self.l3)
        self.kepala_unit = make_user('k4_v43', 'KEPALA_UNIT', unit=self.l4)
        self.validator = self.petugas('validator_v43', 'VALIDATOR_DATA', self.l3)
        self.pengumpul = self.petugas('pengumpul_v43', 'PENGUMPUL_DATA', self.l4)
        self.ind = self.indikator('V43-1')

    def petugas(self, nama, peran, unit):
        user = make_user(nama, 'STAF', unit=unit)
        PenugasanPMKP.objects.create(user=user, unit=unit, peran=peran)
        return user

    def indikator(self, kode, **kw):
        data = dict(
            nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=self.l4, jenis='IMU',
            dimensi_mutu='KESELAMATAN', numerator='n', denominator='d', target_nilai=80)
        data.update(kw)
        return IndikatorMutu.objects.create(**data)

    def catat(self, tahun, bulan, n=50, d=100, ind=None):
        return CatatanIndikator.objects.create(
            indikator=ind or self.ind, tahun=tahun, bulan=bulan,
            nilai_numerator=n, nilai_denominator=d)

    def riwayat(self, ind=None, n=50, d=100):
        """Catatan Januari-Maret 2027: April 2027 bukan lagi periode indikator baru."""
        for bulan in (1, 2, 3):
            self.catat(2027, bulan, n, d, ind=ind)

    def diubah(self, tanggal, ind=None):
        ind = ind or self.ind
        waktu = timezone.make_aware(dt.datetime.combine(tanggal, dt.time(12)))
        IndikatorMutu.objects.filter(pk=ind.pk).update(definisi_diubah_at=waktu)
        ind.definisi_diubah_at = waktu

    def validasi(self, tahun=2027, bulan=4, pemicu='RUTIN', **kw):
        data = dict(
            pemicu=pemicu, populasi=100, sesuai=30, validator=self.validator,
            pengumpul=self.pengumpul)
        data.update(kw)
        return validasi.catat_validasi(self.ind, tahun, bulan, **data)

    def status(self, tahun=2027, bulan=4):
        return validasi.status_validasi(self.ind, tahun, bulan)

    def lonjakan(self, n=80, d=100):
        self.riwayat()
        self.catat(2027, 4, n, d)


class HitunganTests(TestCase):
    def test_ukuran_sampel(self):
        for populasi, sampel in ((100, 30), (1000, 100), (20, 20), (0, 0), (301, 31), (30, 30)):
            self.assertEqual(validasi.ukuran_sampel(populasi), sampel, populasi)

    def test_akurasi_dan_ambang_90(self):
        self.assertEqual(validasi.akurasi(27, 30), 90.0)
        self.assertEqual(validasi.status_dari_akurasi(validasi.akurasi(27, 30)), 'TERVALIDASI')
        self.assertAlmostEqual(validasi.akurasi(26, 30), 86.67, places=2)
        self.assertEqual(validasi.status_dari_akurasi(validasi.akurasi(26, 30)), 'PERLU_KOREKSI')
        self.assertIsNone(validasi.akurasi(0, 0))
        self.assertEqual(validasi.status_dari_akurasi(None), 'PERLU_KOREKSI')


class PemicuTests(ValidasiDasar):
    def pemicu(self, tahun=2027, bulan=4):
        return validasi.pemicu_validasi(self.ind, tahun, bulan)

    def test_pemicu_lonjakan_15_persen(self):
        self.riwayat()
        rec = self.catat(2027, 4, 58)
        self.assertEqual(self.pemicu(), ['LONJAKAN'])
        for numerator, hasil in ((57, []), (42, ['LONJAKAN']), (43, [])):
            rec.nilai_numerator = numerator
            rec.save()
            self.assertEqual(self.pemicu(), hasil, numerator)

    def test_tepat_15_persen_bukan_lonjakan(self):
        self.riwayat(n=100, d=200)
        self.catat(2027, 4, 115, 200)
        self.assertEqual(self.pemicu(), [])

    def test_tepat_15_persen_pada_pecahan_tak_berhingga(self):
        self.riwayat(n=20, d=30)
        rec = self.catat(2027, 4, 23, 30)
        self.assertEqual(self.pemicu(), [])
        rec.nilai_numerator = 17
        rec.save()
        self.assertEqual(self.pemicu(), [])

    def test_kurang_dari_tiga_bulan_sebelumnya_tidak_dinilai(self):
        for bulan in (1, 2):
            self.catat(2026, bulan)
        self.catat(2026, 4)
        self.catat(2026, 5, 90)
        self.assertEqual(self.pemicu(2026, 5), [])

    def test_lonjakan_melewati_batas_tahun(self):
        for bulan in (1, 10, 11, 12):
            self.catat(2026, bulan)
        self.catat(2027, 1, 80)
        self.assertEqual(self.pemicu(2027, 1), ['LONJAKAN'])

    def test_rerata_nol(self):
        self.riwayat(n=0)
        rec = self.catat(2027, 4, 0)
        self.assertEqual(self.pemicu(), [])
        rec.nilai_numerator = 1
        rec.save()
        self.assertEqual(self.pemicu(), ['LONJAKAN'])

    def test_denominator_nol_dianggap_tidak_ada_capaian(self):
        self.riwayat()
        self.catat(2027, 4, 0, 0)
        self.assertEqual(self.pemicu(), [])

    def test_pemicu_baru_dan_perubahan_definisi(self):
        for bulan in (11, 12):
            self.catat(2026, bulan)
        for bulan in (1, 2, 3):
            self.catat(2027, bulan)
        self.assertEqual(self.pemicu(2026, 11), ['BARU'])
        self.assertEqual(self.pemicu(2027, 1), ['BARU'])
        self.assertEqual(self.pemicu(2027, 2), [])
        self.diubah(dt.date(2027, 1, 1))
        self.assertEqual(self.pemicu(2027, 1), ['BARU'])
        self.assertEqual(self.pemicu(2027, 2), ['PERUBAHAN_DEFINISI'])
        self.assertEqual(self.pemicu(2027, 3), [])
        self.diubah(dt.date(2026, 12, 31))
        self.assertEqual(self.pemicu(2027, 1), ['BARU', 'PERUBAHAN_DEFINISI'])

    def test_tanpa_catatan_tidak_ada_pemicu(self):
        self.diubah(dt.date(2027, 3, 1))
        self.assertEqual(self.pemicu(), [])

    def test_periode_belum_selesai_dilewati(self):
        self.catat(2027, 4)
        self.assertEqual(
            validasi.pemicu_validasi(self.ind, 2027, 4, hari_ini=dt.date(2027, 4, 30)), [])
        self.assertEqual(
            validasi.pemicu_validasi(self.ind, 2027, 4, hari_ini=dt.date(2027, 5, 1)), ['BARU'])


class CatatValidasiTests(ValidasiDasar):
    def setUp(self):
        super().setUp()
        self.riwayat()
        self.catat(2027, 4)

    def ditolak(self, pesan, **kw):
        with self.assertRaisesMessage(ValidasiDitolak, pesan):
            self.validasi(**kw)
        self.assertFalse(ValidasiDataIndikator.objects.exists())

    def test_reabstraksi_menghitung_sampel_dan_menulis_audit(self):
        v = self.validasi(sesuai=27, catatan=' ok ')
        self.assertEqual(
            (v.metode, v.sampel, v.status, v.catatan), ('REABSTRAKSI', 30, 'TERVALIDASI', 'ok'))
        self.assertEqual((v.validator, v.pengumpul), (self.validator, self.pengumpul))
        log = AuditLog.objects.get(model_name='ValidasiDataIndikator')
        self.assertEqual((log.user, log.aksi), (self.validator, 'CREATE'))
        self.assertIn(v.nomor_berita_acara, log.object_repr)
        self.assertLessEqual(len(log.object_repr), 250)

    def test_validator_tidak_boleh_pengumpul(self):
        PenugasanPMKP.objects.create(user=self.validator, unit=self.l4, peran='PENGUMPUL_DATA')
        self.ditolak('tidak boleh sama', pengumpul=self.validator)

    def test_validator_wajib_penugasan(self):
        self.ditolak('Validator Data', validator=self.kepala)

    def test_pengumpul_wajib_dan_berhak_mencatat(self):
        self.ditolak('Pengumpul data', pengumpul=None)
        self.ditolak('Pengumpul data', pengumpul=self.kepala)
        for user in (self.kepala_unit, self.petugas('pj_v43', 'PJ_PMKP_UNIT', self.l4)):
            self.assertEqual(self.validasi(pengumpul=user).pengumpul, user)

    def test_sesuai_melebihi_sampel_ditolak(self):
        self.ditolak('melebihi', sesuai=31)

    def test_populasi_nol_ditolak(self):
        self.ditolak('Tidak ada data untuk divalidasi.', populasi=0, sesuai=0)

    def test_isian_tidak_sah_ditolak(self):
        self.ditolak('bilangan bulat', populasi=None)
        self.ditolak('bilangan bulat', sesuai=-1)
        self.ditolak('Pemicu', pemicu='LAIN')
        self.ditolak('Bulan', bulan=13)

    def test_periode_tanpa_catatan_ditolak(self):
        self.ditolak('Belum ada data', bulan=5)

    def test_pemicu_yang_tidak_berlaku_ditolak(self):
        self.ditolak('tidak berlaku', pemicu='BARU')

    def test_indikator_tanpa_unit_ditolak(self):
        IndikatorMutu.objects.filter(pk=self.ind.pk).update(unit=None)
        self.ind.refresh_from_db()
        self.ditolak('unit kerja')

    def test_nomor_bav_berurutan(self):
        self.assertEqual(self.validasi().nomor_berita_acara, 'BAV-BANGSAL-INTERNA-2027-001')
        self.assertEqual(self.validasi(catatan='Kedua').nomor_berita_acara, 'BAV-BANGSAL-INTERNA-2027-002')

    def test_audit_silang_menolak_periode_kurang_dari_sebulan(self):
        self.diubah(dt.date(2027, 3, 10))
        data = dict(pemicu='PERUBAHAN_DEFINISI', populasi=40, sesuai=36)
        for mulai, selesai in (
                (None, None), (dt.date(2027, 4, 2), dt.date(2027, 4, 30)),
                (dt.date(2027, 4, 1), dt.date(2027, 4, 29))):
            self.ditolak('satu bulan kalender penuh', periode_mulai=mulai,
                         periode_selesai=selesai, **data)
        v = self.validasi(
            periode_mulai=dt.date(2027, 4, 1), periode_selesai=dt.date(2027, 4, 30), **data)
        self.assertEqual((v.metode, v.sampel, v.status), ('AUDIT_SILANG', 40, 'TERVALIDASI'))
        self.assertEqual(v.periode_selesai, dt.date(2027, 4, 30))


class LonjakanTests(ValidasiDasar):
    def catat_kasus(self, daftar, **kw):
        kw.setdefault('pemicu', 'LONJAKAN')
        return self.validasi(penjelasan_kasus=daftar, populasi=None, sesuai=None, **kw)

    def test_lonjakan_29_dari_30_kasus_tetap_perlu_koreksi(self):
        self.lonjakan(n=30, d=40)
        daftar = [kasus(f'K{i}') for i in range(29)] + [kasus('K29', penyebab=' ')]
        v = self.catat_kasus(daftar)
        self.assertEqual(
            (v.metode, v.populasi, v.sampel, v.sesuai, v.status),
            ('VERIFIKASI_KASUS', 30, 30, 29, 'PERLU_KOREKSI'))

    def test_kasus_kembar_dihitung_sekali(self):
        self.lonjakan(n=2, d=2)
        v = self.catat_kasus([kasus('K1'), kasus(' k1 ')])
        self.assertEqual((v.sesuai, v.status), (1, 'PERLU_KOREKSI'))

    def test_kasus_melebihi_numerator_ditolak(self):
        self.lonjakan(n=1, d=1)
        with self.assertRaisesMessage(ValidasiDitolak, 'melebihi'):
            self.catat_kasus([kasus('K1'), kasus('K2')])

    def test_penjelasan_berbentuk_salah_ditolak(self):
        self.lonjakan(n=1, d=1)
        for isi in ('K1', ['K1'], [{'kasus': 5}]):
            with self.assertRaises(ValidasiDitolak):
                self.catat_kasus(isi)

    def test_lonjakan_lengkap_menunggu_pengesahan_lalu_tervalidasi(self):
        self.lonjakan(n=80)
        v = self.catat_kasus([kasus(f'K{i}') for i in range(80)])
        self.assertEqual(v.status, 'MENUNGGU_PENGESAHAN')
        self.assertEqual(self.status(), 'MENUNGGU_PENGESAHAN')
        self.assertFalse(validasi.periode_dikunci(self.ind, 2027, 4))
        validasi.sahkan_validasi(v, self.kepala)
        v.refresh_from_db()
        self.assertEqual((v.status, v.disahkan_oleh), ('TERVALIDASI', self.kepala))
        self.assertIsNotNone(v.disahkan_at)
        self.assertEqual(self.status(), 'TERVALIDASI')
        self.assertTrue(AuditLog.objects.filter(
            user=self.kepala, aksi='UPDATE', model_name='ValidasiDataIndikator').exists())
        with self.assertRaisesMessage(ValidasiDitolak, 'menunggu pengesahan'):
            validasi.sahkan_validasi(v, self.kepala)

    def test_lonjakan_numerator_0_wajib_penjelasan(self):
        self.lonjakan(n=0)
        with self.assertRaisesMessage(ValidasiDitolak, 'minimal 10 karakter'):
            self.catat_kasus([], catatan='  nihil   ')
        v = self.catat_kasus([], catatan='Tidak ada kasus sama sekali bulan ini')
        self.assertEqual((v.populasi, v.status), (0, 'MENUNGGU_PENGESAHAN'))

    def test_pengesah_bukan_kepala_instalasi_ditolak(self):
        self.lonjakan(n=1, d=1)
        v = self.catat_kasus([kasus('K1')])
        superuser = make_user('su_v43', 'SUPER_ADMIN')
        superuser.is_superuser = True
        superuser.save()
        for user in (self.kepala_unit, self.validator, superuser, None):
            with self.assertRaisesMessage(ValidasiDitolak, 'kepala unit induk'):
                validasi.sahkan_validasi(v, user)
        v.refresh_from_db()
        self.assertEqual(v.status, 'MENUNGGU_PENGESAHAN')

    def test_kepala_yang_menjadi_validator_tidak_boleh_mengesahkan(self):
        self.lonjakan(n=1, d=1)
        PenugasanPMKP.objects.create(user=self.kepala, unit=self.l3, peran='VALIDATOR_DATA')
        v = self.catat_kasus([kasus('K1')], validator=self.kepala)
        with self.assertRaisesMessage(ValidasiDitolak, 'validator'):
            validasi.sahkan_validasi(v, self.kepala)

    def test_validasi_yang_sudah_digantikan_tidak_dapat_disahkan(self):
        self.lonjakan(n=1, d=1)
        lama = self.catat_kasus([kasus('K1')])
        self.catat_kasus([])
        with self.assertRaisesMessage(ValidasiDitolak, 'lebih baru'):
            validasi.sahkan_validasi(lama, self.kepala)


class StatusTests(ValidasiDasar):
    def test_status_validasi_lima_nilai(self):
        self.riwayat()
        self.assertEqual(self.status(2027, 6), 'BELUM_ADA_DATA')
        self.catat(2027, 4)
        self.assertEqual(self.status(), 'TIDAK_PERLU')
        self.assertEqual(self.status(2027, 1), 'BELUM_DIVALIDASI')
        self.validasi(bulan=1, pemicu='BARU', sesuai=30)
        self.assertEqual(self.status(2027, 1), 'TERVALIDASI')
        self.validasi(bulan=2, pemicu='BARU', sesuai=26)
        self.assertEqual(self.status(2027, 2), 'PERLU_KOREKSI')

    def test_periode_dikunci_lalu_dibuka_validasi_baru(self):
        self.riwayat()
        self.catat(2027, 4)
        self.validasi(sesuai=26)
        self.assertEqual(self.status(), 'PERLU_KOREKSI')
        self.assertTrue(validasi.periode_dikunci(self.ind, 2027, 4))
        self.validasi(sesuai=27)
        self.assertEqual(self.status(), 'TERVALIDASI')
        self.assertFalse(validasi.periode_dikunci(self.ind, 2027, 4))

    def test_dua_pemicu_harus_lulus_keduanya(self):
        self.riwayat()
        self.catat(2027, 4, 80)
        self.diubah(dt.date(2027, 3, 5))
        self.assertEqual(
            validasi.pemicu_validasi(self.ind, 2027, 4), ['PERUBAHAN_DEFINISI', 'LONJAKAN'])
        self.validasi(
            pemicu='PERUBAHAN_DEFINISI', populasi=100, sesuai=95,
            periode_mulai=dt.date(2027, 4, 1), periode_selesai=dt.date(2027, 4, 30))
        self.assertEqual(self.status(), 'BELUM_DIVALIDASI')
        v = self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[kasus(f'K{i}') for i in range(80)])
        self.assertEqual(self.status(), 'MENUNGGU_PENGESAHAN')
        self.validasi(sesuai=30)
        self.assertEqual(self.status(), 'MENUNGGU_PENGESAHAN')
        validasi.sahkan_validasi(v, self.kepala)
        self.assertEqual(self.status(), 'TERVALIDASI')

    def test_rutin_perlu_koreksi_mengunci_dan_tidak_menggantikan_pemicu(self):
        self.catat(2027, 4)
        self.validasi(sesuai=30)
        self.assertEqual(self.status(), 'BELUM_DIVALIDASI')
        self.validasi(sesuai=1)
        self.assertEqual(self.status(), 'PERLU_KOREKSI')

    def test_koreksi_data_tidak_membuka_kunci_tanpa_validasi_baru(self):
        self.lonjakan(n=80)
        self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[])
        CatatanIndikator.objects.filter(tahun=2027, bulan=4).update(nilai_numerator=50)
        self.assertEqual(self.status(), 'PERLU_KOREKSI')
        self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[kasus(f'K{i}') for i in range(50)])
        self.assertEqual(self.status(), 'MENUNGGU_PENGESAHAN')

    def test_matriks_sama_dengan_status_dan_kueri_tetap(self):
        self.lonjakan(n=80)
        self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[])
        daftar = [self.ind]
        with self.assertNumQueries(2):
            satu = validasi.matriks_validasi(daftar, 2027)
        for nomor in range(2, 7):
            ind = self.indikator(f'V43-{nomor}')
            self.riwayat(ind=ind)
            daftar.append(ind)
        daftar = list(IndikatorMutu.objects.filter(pk__in=[i.pk for i in daftar]))
        with self.assertNumQueries(2):
            matriks = validasi.matriks_validasi(daftar, 2027)
        self.assertEqual(len(satu), 12)
        self.assertEqual(len(matriks), 72)
        self.assertEqual(matriks[(self.ind.pk, 4)], 'PERLU_KOREKSI')
        self.assertEqual(matriks[(self.ind.pk, 5)], 'BELUM_ADA_DATA')
        for (pk, bulan), status in matriks.items():
            ind = next(i for i in daftar if i.pk == pk)
            self.assertEqual(validasi.status_validasi(ind, 2027, bulan), status)


class SampelTests(ValidasiDasar):
    def test_sampel_acak_seed_dicatat_dan_dapat_diulang(self):
        pasien = make_pasien('V43-RM', 'Pasien Uji')
        waktu = timezone.make_aware(dt.datetime(2027, 4, 15, 10))
        milik = {
            make_kunjungan(pasien, f'V43-{i}', unit_kerja=self.l4, tanggal_masuk=waktu).pk
            for i in range(40)}
        make_kunjungan(pasien, 'V43-L1', unit_kerja=self.l3, tanggal_masuk=waktu)
        make_kunjungan(pasien, 'V43-L2', unit_kerja=self.l4, tanggal_masuk=waktu, status='BATAL')
        make_kunjungan(
            pasien, 'V43-L3', unit_kerja=self.l4,
            tanggal_masuk=timezone.make_aware(dt.datetime(2027, 5, 1)))
        pertama = validasi.sampel_acak_rme(self.ind, 2027, 4)
        self.assertEqual(set(pertama), {'seed', 'kunjungan_ids'})
        self.assertEqual(len(pertama['kunjungan_ids']), 30)
        self.assertLessEqual(set(pertama['kunjungan_ids']), milik)
        self.assertEqual(validasi.sampel_acak_rme(self.ind, 2027, 4, seed=pertama['seed']), pertama)
        self.assertNotEqual(
            validasi.sampel_acak_rme(self.ind, 2027, 4, seed='lain')['kunjungan_ids'],
            pertama['kunjungan_ids'])
        self.catat(2027, 4)
        v = self.validasi(pemicu='BARU', seed_acak=pertama['seed'])
        self.assertEqual(v.seed_acak, pertama['seed'])

    def test_unit_tanpa_kunjungan(self):
        self.assertEqual(validasi.sampel_acak_rme(self.ind, 2027, 4, seed=1),
                         {'seed': '1', 'kunjungan_ids': []})


class PemeriksaTests(ValidasiDasar):
    def setUp(self):
        super().setUp()
        self.admin = make_user('adm_v43', 'ADMIN_RS')
        self.rk = buat_program(self.l4, 2028, self.admin)
        MasalahUnit.objects.create(program=self.rk, judul='M', u=1, s=1, g=1)

    def test_tahun_data(self):
        self.assertEqual(tahun_data(self.rk), 2027)

    def test_belum_divalidasi_hanya_peringatan(self):
        self.catat(2027, 1)
        self.assertEqual(validasi.pemeriksa_data_tervalidasi(self.rk), [])
        pesan = ' '.join(alur.peringatan_ajukan(self.rk))
        self.assertIn('belum divalidasi', pesan)
        self.assertIn('V43-1', pesan)
        jalankan_aksi(self.rk, 'AJUKAN', self.kepala_unit)
        self.assertEqual(self.rk.status, 'DIAJUKAN')

    def test_pemeriksa_menghalangi_ajukan_bila_ada_koreksi(self):
        self.catat(2027, 1)
        self.validasi(bulan=1, pemicu='BARU', sesuai=1)
        with self.assertRaisesMessage(AlurDitolak, 'perlu koreksi'):
            jalankan_aksi(self.rk, 'AJUKAN', self.kepala_unit)
        self.validasi(bulan=1, pemicu='BARU', sesuai=30)
        jalankan_aksi(self.rk, 'AJUKAN', self.kepala_unit)

    def test_menunggu_pengesahan_menghalangi_indikator_program(self):
        lain = self.indikator('V43-LUAR', unit=self.l3)
        ProgramIndikator.objects.create(program=self.rk, indikator=lain)
        self.riwayat(ind=lain)
        self.catat(2027, 4, 0, ind=lain)
        PenugasanPMKP.objects.create(user=self.pengumpul, unit=self.l3, peran='PENGUMPUL_DATA')
        validasi.catat_validasi(
            lain, 2027, 4, pemicu='LONJAKAN', validator=self.validator,
            pengumpul=self.pengumpul, catatan='Tidak ada kasus bulan ini')
        pesan = ' '.join(validasi.pemeriksa_data_tervalidasi(self.rk))
        self.assertIn('menunggu pengesahan', pesan)
        self.assertIn('V43-LUAR', pesan)
        ProgramIndikator.objects.update(status_penetapan='DITOLAK')
        self.assertEqual(validasi.pemeriksa_data_tervalidasi(self.rk), [])

    def test_tahun_lain_dan_jenis_lain_diabaikan(self):
        self.catat(2026, 1)
        self.validasi(tahun=2026, bulan=1, pemicu='BARU', sesuai=1)
        self.assertEqual(validasi.pemeriksa_data_tervalidasi(self.rk), [])
        prg = buat_program(self.l3, 2027, self.admin)
        self.assertEqual(validasi.pemeriksa_data_tervalidasi(prg), [])

    def test_terdaftar_di_alur(self):
        alur.muat_pemeriksa()
        self.assertIn(validasi.pemeriksa_data_tervalidasi, alur.PEMERIKSA_AJUKAN)
        self.assertIn(validasi.peringatan_data_belum_divalidasi, alur.PERINGATAN_AJUKAN)


class IkutDataTests(ValidasiDasar):
    """F4-R22: validasi berlaku hanya untuk nilai yang divalidasi."""

    def ubah(self, **nilai):
        CatatanIndikator.objects.filter(indikator=self.ind, tahun=2027, bulan=4).update(**nilai)

    def test_nilai_catatan_disimpan(self):
        self.catat(2027, 4, 50, 100)
        v = self.validasi(pemicu='BARU')
        v.refresh_from_db()
        self.assertEqual((v.nilai_numerator, v.nilai_denominator), (50, 100))

    def test_tervalidasi_gugur_setelah_data_diubah(self):
        for nilai in ({'nilai_numerator': 51}, {'nilai_denominator': 101}):
            CatatanIndikator.objects.all().delete()
            self.catat(2027, 4, 50, 100)
            self.validasi(pemicu='BARU')
            self.assertEqual(self.status(), 'TERVALIDASI')
            self.ubah(**nilai)
            self.assertEqual(self.status(), 'BELUM_DIVALIDASI', nilai)
            self.assertEqual(
                validasi.matriks_validasi([self.ind], 2027)[(self.ind.pk, 4)], 'BELUM_DIVALIDASI')
            self.assertFalse(validasi.periode_dikunci(self.ind, 2027, 4))

    def test_menunggu_pengesahan_gugur_dan_tidak_dapat_disahkan(self):
        self.lonjakan(n=1, d=1)
        v = self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[kasus('K1')])
        self.ubah(nilai_denominator=2)
        self.assertEqual(self.status(), 'BELUM_DIVALIDASI')
        with self.assertRaisesMessage(
                ValidasiDitolak, 'Data berubah setelah divalidasi. Lakukan validasi ulang.'):
            validasi.sahkan_validasi(v, self.kepala)
        v.refresh_from_db()
        self.assertEqual(v.status, 'MENUNGGU_PENGESAHAN')

    def test_perlu_koreksi_tetap_mengunci_setelah_data_diubah(self):
        self.catat(2027, 4)
        self.validasi(sesuai=1)
        self.ubah(nilai_numerator=60)
        self.assertEqual(self.status(), 'PERLU_KOREKSI')

    def test_catatan_dihapus_belum_ada_data(self):
        self.catat(2027, 4)
        self.validasi()
        CatatanIndikator.objects.all().delete()
        self.assertEqual(self.status(), 'BELUM_ADA_DATA')


class KasusBerkelompokTests(ValidasiDasar):
    """F4-R23: satu baris penjelasan boleh mewakili banyak kasus."""

    def setUp(self):
        super().setUp()
        self.lonjakan(n=80)

    def catat_kasus(self, daftar):
        return self.validasi(pemicu='LONJAKAN', penjelasan_kasus=daftar)

    def test_jumlah_dijumlahkan_dan_bawaan_satu(self):
        daftar = [dict(kasus(f'Kasus {i}'), jumlah=40) for i in ('1-40', '41-79')]
        daftar[1]['jumlah'] = 39
        v = self.catat_kasus(daftar + [kasus('Kasus 80')])
        self.assertEqual((v.sesuai, v.status), (80, 'MENUNGGU_PENGESAHAN'))
        self.assertEqual([b['jumlah'] for b in v.penjelasan_kasus], [40, 39, 1])

    def test_kelompok_kembar_dan_tak_lengkap_tidak_menambah(self):
        v = self.catat_kasus([
            dict(kasus('Kasus 1-40'), jumlah=40), dict(kasus('kasus 1-40 '), jumlah=40),
            dict(kasus('Kasus 41-80', bukti=''), jumlah=40)])
        self.assertEqual((v.sesuai, v.status), (40, 'PERLU_KOREKSI'))

    def test_jumlah_melebihi_populasi_ditolak(self):
        for jumlah in (81, 10 ** 5000):
            with self.assertRaisesMessage(ValidasiDitolak, 'melebihi'):
                self.catat_kasus([dict(kasus('Semua'), jumlah=jumlah)])

    def test_jumlah_bukan_bilangan_bulat_ditolak(self):
        for jumlah in (0, -1, 1.5, 40.0, '40', 'banyak', True, [1], float('nan')):
            with self.subTest(jumlah=repr(jumlah)):
                with self.assertRaisesMessage(ValidasiDitolak, 'bilangan bulat'):
                    self.catat_kasus([dict(kasus('Semua'), jumlah=jumlah)])


class PemisahanPeranTests(ValidasiDasar):
    def test_pengumpul_tidak_boleh_mengesahkan(self):
        """F4-R24."""
        self.lonjakan(n=1, d=1)
        PenugasanPMKP.objects.create(user=self.kepala, unit=self.l4, peran='PENGUMPUL_DATA')
        v = self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[kasus('K1')], pengumpul=self.kepala)
        with self.assertRaisesMessage(ValidasiDitolak, 'pengumpul'):
            validasi.sahkan_validasi(v, self.kepala)


class PeriodeAuditSilangTests(ValidasiDasar):
    """F4-R25."""

    def setUp(self):
        super().setUp()
        self.riwayat()
        self.catat(2027, 4)
        self.diubah(dt.date(2027, 3, 10))

    def audit(self, mulai, selesai):
        return self.validasi(
            pemicu='PERUBAHAN_DEFINISI', populasi=40, sesuai=40,
            periode_mulai=mulai, periode_selesai=selesai)

    def test_periode_selesai_tidak_boleh_melewati_hari_ini(self):
        with self.assertRaisesMessage(ValidasiDitolak, 'hari ini'):
            self.audit(dt.date(2027, 4, 1), HARI_INI + dt.timedelta(days=1))
        self.assertEqual(self.audit(dt.date(2027, 4, 1), HARI_INI).periode_selesai, HARI_INI)

    def test_periode_mulai_tidak_boleh_sebelum_bulan_divalidasi(self):
        with self.assertRaisesMessage(ValidasiDitolak, 'tanggal 1'):
            self.audit(dt.date(2027, 3, 31), dt.date(2027, 4, 30))


class PenghalangSekaliHitungTests(ValidasiDasar):
    def test_penghalang_menghitung_matriks_sekali(self):
        rk = buat_program(self.l4, 2028, make_user('adm2_v43', 'ADMIN_RS'))
        with mock.patch.object(
                validasi, 'matriks_validasi', wraps=validasi.matriks_validasi) as matriks:
            validasi.pemeriksa_data_tervalidasi(rk)
        self.assertEqual(matriks.call_count, 1)


class TanpaPengesahTests(ValidasiDasar):  # 4.F W2
    def lepas_induk(self, jenjang):
        UnitKerja.objects.filter(pk=self.l4.pk).update(induk_proker=None, jenjang_proker=jenjang)
        self.l4.refresh_from_db()
        self.ind.unit = self.l4
        PenugasanPMKP.objects.create(user=self.validator, unit=self.l4, peran='VALIDATOR_DATA')

    def lonjakan_lengkap(self):
        self.lonjakan()
        return self.validasi(pemicu='LONJAKAN', penjelasan_kasus=[dict(kasus('A'), jumlah=80)])

    def test_lonjakan_tanpa_unit_pengesah_ditolak(self):
        self.lepas_induk(4)
        with self.assertRaisesMessage(ValidasiDitolak, 'Struktur Perencanaan'):
            self.lonjakan_lengkap()
        self.assertEqual(ValidasiDataIndikator.objects.count(), 0)
        self.assertEqual(self.validasi(sesuai=30).status, 'TERVALIDASI')

    def test_jenjang_1_disahkan_kepalanya_sendiri(self):
        self.lepas_induk(1)
        self.assertEqual(self.lonjakan_lengkap().status, 'MENUNGGU_PENGESAHAN')
