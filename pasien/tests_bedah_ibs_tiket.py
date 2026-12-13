"""Task 7.5: layar penerima tiket Sp.An dan UTD serta daftar IBS lintas pasien."""
from datetime import time

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import override_settings
from django.urls import reverse

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.ibs_models import JadwalOperasi, KonsulPraAnestesi, PermintaanDarah
from pasien.services import ibs, ibs_tiket
from pasien.services.ibs import butir_daftar_periksa
from pasien.tests_ibs_models import HARI, IbsBase
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class TiketBase(IbsBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.ksm = UnitKerja.objects.get_or_create(
            code='KSM-ANESTESI', defaults={'name': 'KSM Anestesi', 'level': 3})[0]
        cls.lab = UnitKerja.objects.get_or_create(
            code='LAB-BDRS', defaults={'name': 'Lab dan Bank Darah', 'level': 3})[0]
        cls.bank, _ = UnitKerja.objects.get_or_create(
            code='BANK-DARAH-BDRS', defaults={'name': 'Bank Darah', 'level': 4, 'parent': cls.lab})
        cls.bank.parent = cls.lab
        cls.bank.save()
        cls.sp_an = cls._akun('sp_an', 'STAF_NAKES', cls.ksm)
        cls.sp_an_kepala = cls._akun('sp_an_kepala', 'KEPALA_UNIT', cls.ksm)
        cls.utd = cls._akun('utd', 'STAF_NAKES', cls.lab)
        cls.utd_anak = cls._akun('utd_anak', 'KEPALA_UNIT', cls.bank)
        cls.asesor_ksm = cls._akun('asesor_ksm', 'ASESOR', cls.ksm)
        cls.staf_bedah = cls._akun('staf_bedah_t', 'STAF_NAKES', cls.unit_b)
        cls.admin_rs = cls._akun('admin_rs_t', 'ADMIN_RS', cls.unit_b)
        cls.super = User.objects.create_superuser('su_tiket', password='fixture-only')

    @classmethod
    def _akun(cls, username, role, unit):
        user = User.objects.create_user(username, password='fixture-only')
        UserProfile.objects.update_or_create(user=user, defaults={'role': role, 'unit_kerja': unit})
        return user

    def jadwal_tiket(self, **tambahan):
        self.klasifikasi('OPERASI_ELEKTIF')
        data = {'anestesi': 'GA', 'kebutuhan_darah': 'PRC', 'darah_kolf': 2}
        data.update(tambahan)
        return self.jadwalkan(**data)


class PenerimaTest(TiketBase):
    def test_unit_penerima_dibaca_dari_settings_bukan_kode_keras(self):
        jadwal = self.jadwal_tiket()
        self.assertEqual(list(ibs_tiket.tiket_masuk(self.sp_an, 'ANESTESI')), [jadwal.konsul_anestesi])
        with override_settings(IBS_UNIT_KONSUL_ANESTESI='X'):
            self.assertEqual(list(ibs_tiket.tiket_masuk(self.sp_an, 'ANESTESI')), [])

    def test_pengguna_unit_turunan_lab_bdrs_menerima_permintaan_darah(self):
        jadwal = self.jadwal_tiket()
        self.assertEqual(list(ibs_tiket.tiket_masuk(self.utd_anak, 'DARAH')), [jadwal.permintaan_darah])
        self.assertEqual(list(ibs_tiket.tiket_masuk(self.utd, 'DARAH')), [jadwal.permintaan_darah])

    def test_penerima_anestesi_hanya_melihat_konsul_anestesi(self):
        self.jadwal_tiket()
        self.assertEqual(ibs_tiket.tiket_masuk(self.sp_an, 'DARAH').count(), 0)
        self.assertEqual(ibs_tiket.tiket_masuk(self.sp_an, 'ANESTESI').count(), 1)

    def test_penerima_darah_hanya_melihat_permintaan_darah(self):
        self.jadwal_tiket()
        self.assertEqual(ibs_tiket.tiket_masuk(self.utd, 'ANESTESI').count(), 0)
        self.assertEqual(ibs_tiket.tiket_masuk(self.utd, 'DARAH').count(), 1)

    def test_pengguna_poli_bedah_tidak_melihat_tiket_unit_lain(self):
        self.jadwal_tiket()
        for jenis in ('ANESTESI', 'DARAH'):
            self.assertEqual(ibs_tiket.tiket_masuk(self.staf_bedah, jenis).count(), 0)

    def test_superuser_melihat_kedua_antrean(self):
        self.jadwal_tiket()
        self.assertEqual(ibs_tiket.tiket_masuk(self.super, 'ANESTESI').count(), 1)
        self.assertEqual(ibs_tiket.tiket_masuk(self.super, 'DARAH').count(), 1)


class TransisiTest(TiketBase):
    def test_transisi_sah_dan_tidak_sah(self):
        tiket = self.jadwal_tiket().konsul_anestesi
        tiket = ibs_tiket.ubah_status(tiket, self.sp_an, 'DIPROSES')
        self.assertEqual(tiket.status, 'DIPROSES')
        self.assertEqual(tiket.diproses_oleh, self.sp_an)
        self.assertIsNotNone(tiket.diproses_at)
        tiket = ibs_tiket.ubah_status(tiket, self.sp_an, 'SELESAI')
        self.assertEqual(tiket.status, 'SELESAI')
        for tujuan in ('MENUNGGU', 'DIPROSES', 'DITOLAK', 'BATAL'):
            with self.subTest(tujuan), self.assertRaises(ValidationError):
                ibs_tiket.ubah_status(tiket, self.sp_an, tujuan, jawaban='x')

    def test_menunggu_tidak_boleh_langsung_selesai(self):
        tiket = self.jadwal_tiket().konsul_anestesi
        with self.assertRaises(ValidationError):
            ibs_tiket.ubah_status(tiket, self.sp_an, 'SELESAI')

    def test_status_basi_ditolak_klik_ganda(self):
        tiket = self.jadwal_tiket().konsul_anestesi
        basi = KonsulPraAnestesi.objects.get(pk=tiket.pk)
        ibs_tiket.ubah_status(tiket, self.sp_an, 'DIPROSES')
        with self.assertRaises(ValidationError):
            ibs_tiket.ubah_status(basi, self.sp_an, 'DIPROSES')

    def test_penolakan_wajib_jawaban(self):
        tiket = self.jadwal_tiket().permintaan_darah
        for kosong in ('', '   '):
            with self.assertRaises(ValidationError):
                ibs_tiket.ubah_status(tiket, self.utd, 'DITOLAK', jawaban=kosong)
        tiket = ibs_tiket.ubah_status(tiket, self.utd, 'DITOLAK', jawaban='Stok kosong')
        self.assertEqual((tiket.status, tiket.jawaban), ('DITOLAK', 'Stok kosong'))
        with self.assertRaises(ValidationError):
            ibs_tiket.ubah_status(tiket, self.utd, 'DIPROSES')

    def test_batal_bersifat_final(self):
        jadwal = self.jadwal_tiket()
        ibs.batalkan_jadwal(jadwal, self.dpjp_b, 'Tunda')
        tiket = KonsulPraAnestesi.objects.get(jadwal=jadwal)
        self.assertEqual(tiket.status, 'BATAL')
        with self.assertRaises(ValidationError):
            ibs_tiket.ubah_status(tiket, self.sp_an, 'DIPROSES')

    def test_selesai_memenuhi_butir_daftar_periksa_terkait(self):
        jadwal = self.jadwal_tiket()

        def butir(kode):
            jd = JadwalOperasi.objects.get(pk=jadwal.pk)
            return next(b for b in butir_daftar_periksa(jd) if b['kode'] == kode)['terpenuhi']
        self.assertFalse(butir('KONSUL_ANESTESI'))
        self.assertFalse(butir('DARAH_SIAP'))
        k = ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an, 'DIPROSES')
        self.assertFalse(butir('KONSUL_ANESTESI'))
        ibs_tiket.ubah_status(k, self.sp_an, 'SELESAI')
        self.assertTrue(butir('KONSUL_ANESTESI'))
        self.assertFalse(butir('DARAH_SIAP'))
        d = ibs_tiket.ubah_status(jadwal.permintaan_darah, self.utd, 'DIPROSES')
        ibs_tiket.ubah_status(d, self.utd, 'SELESAI')
        self.assertTrue(butir('DARAH_SIAP'))

    def test_ditolak_tidak_memenuhi_butir(self):
        jadwal = self.jadwal_tiket()
        ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an, 'DITOLAK', jawaban='Belum laik')
        jd = JadwalOperasi.objects.get(pk=jadwal.pk)
        self.assertFalse(next(b for b in butir_daftar_periksa(jd) if b['kode'] == 'KONSUL_ANESTESI')['terpenuhi'])

    def test_peran_dan_unit_menentukan_hak_ubah(self):
        jadwal = self.jadwal_tiket()
        for user in (self.asesor_ksm, self.staf_bedah, self.super, self.utd):
            with self.subTest(user.username), self.assertRaises(PermissionDenied):
                ibs_tiket.ubah_status(jadwal.konsul_anestesi, user, 'DIPROSES')
        with self.assertRaises(PermissionDenied):
            ibs_tiket.ubah_status(jadwal.permintaan_darah, self.sp_an, 'DIPROSES')
        ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an_kepala, 'DIPROSES')


class DaftarIbsTest(TiketBase):
    def test_daftar_ibs_lintas_pasien_urut_jam_dan_dapat_difilter_ruang(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        a = self.jadwalkan(jam_mulai=time(11, 0), ruang_ok='OK-1')
        visit2 = self.pasien_lain()
        self.klasifikasi('OPERASI_ELEKTIF', visit2)
        b = self.jadwalkan(visit2, jam_mulai=time(8, 0), ruang_ok='OK-2')
        semua = list(ibs_tiket.daftar_ibs(HARI))
        self.assertEqual(semua, [b, a])
        self.assertEqual(list(ibs_tiket.daftar_ibs(HARI, 'OK-1')), [a])
        self.assertEqual(list(ibs_tiket.daftar_ibs(HARI, 'OK-9')), [])

    def test_jadwal_batal_tidak_tampil_di_daftar(self):
        jadwal = self.jadwal_tiket()
        ibs.batalkan_jadwal(jadwal, self.dpjp_b, 'Tunda')
        self.assertEqual(list(ibs_tiket.daftar_ibs(HARI)), [])


@override_settings(STORAGES=TEST_STORAGES)
class HttpTest(TiketBase):
    def tampil(self, user, nama='ibs_tiket', **query):
        self.client.force_login(user)
        return self.client.get(reverse(f'pasien:{nama}'), query)

    def kirim(self, user, tiket, status, jawaban='', jenis=None):
        self.client.force_login(user)
        jenis = jenis or ('ANESTESI' if isinstance(tiket, KonsulPraAnestesi) else 'DARAH')
        return self.client.post(reverse('pasien:ibs_tiket'), {
            'jenis': jenis, 'tiket': tiket.pk, 'status': status, 'jawaban': jawaban})

    def test_penerima_melihat_layar_dan_mengubah_status(self):
        jadwal = self.jadwal_tiket()
        res = self.tampil(self.sp_an)
        self.assertContains(res, 'data-tiket-jenis="ANESTESI"')
        self.assertContains(res, f'data-tiket="{jadwal.konsul_anestesi.pk}"')
        self.assertNotContains(res, 'data-tiket-jenis="DARAH"')
        res = self.kirim(self.sp_an, jadwal.konsul_anestesi, 'DIPROSES')
        self.assertEqual(res.status_code, 302)
        jadwal.konsul_anestesi.refresh_from_db()
        self.assertEqual(jadwal.konsul_anestesi.status, 'DIPROSES')

    def test_post_langsung_oleh_peran_tidak_berwenang_ditolak(self):
        jadwal = self.jadwal_tiket()
        for user in (self.staf_bedah, self.asesor_ksm, self.super, self.utd):
            with self.subTest(user.username):
                self.assertEqual(self.kirim(user, jadwal.konsul_anestesi, 'DIPROSES').status_code, 403)
        jadwal.konsul_anestesi.refresh_from_db()
        self.assertEqual(jadwal.konsul_anestesi.status, 'MENUNGGU')

    def test_layar_tertutup_bagi_pengguna_tanpa_hak(self):
        self.jadwal_tiket()
        self.assertEqual(self.tampil(self.staf_bedah).status_code, 403)
        self.assertEqual(self.tampil(self.asesor_ksm).status_code, 403)

    def test_superuser_baca_saja(self):
        jadwal = self.jadwal_tiket()
        res = self.tampil(self.super)
        self.assertContains(res, 'data-tiket-jenis="ANESTESI"')
        self.assertContains(res, 'data-tiket-jenis="DARAH"')
        self.assertNotContains(res, 'data-tiket-aksi')

    def test_penolakan_tanpa_jawaban_tidak_mengubah_status(self):
        jadwal = self.jadwal_tiket()
        res = self.kirim(self.sp_an, jadwal.konsul_anestesi, 'DITOLAK')
        self.assertEqual(res.status_code, 302)
        jadwal.konsul_anestesi.refresh_from_db()
        self.assertEqual(jadwal.konsul_anestesi.status, 'MENUNGGU')

    def test_get_tidak_mengubah_dan_post_tanpa_csrf_ditolak(self):
        from django.test import Client
        jadwal = self.jadwal_tiket()
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.sp_an)
        res = c.post(reverse('pasien:ibs_tiket'), {'jenis': 'ANESTESI', 'tiket': jadwal.konsul_anestesi.pk,
                                                   'status': 'DIPROSES'})
        self.assertEqual(res.status_code, 403)

    def test_halaman_daftar_ibs_dan_aksesnya(self):
        jadwal = self.jadwal_tiket(ruang_ok='OK-1')
        res = self.tampil(self.staf_bedah, 'ibs_daftar', tanggal=HARI.isoformat())
        self.assertContains(res, f'data-jadwal="{jadwal.pk}"')
        self.assertContains(res, 'data-ibs-daftar')
        res = self.tampil(self.staf_bedah, 'ibs_daftar', tanggal=HARI.isoformat(), ruang='OK-9')
        self.assertNotContains(res, f'data-jadwal="{jadwal.pk}"')
        self.assertEqual(self.tampil(self.sp_an, 'ibs_daftar').status_code, 200)
        self.assertEqual(self.tampil(self.utd, 'ibs_daftar').status_code, 200)
        self.assertEqual(self.tampil(self.super, 'ibs_daftar').status_code, 200)
        self.assertEqual(self.tampil(self.admin_rs, 'ibs_daftar').status_code, 403)
        self.assertEqual(self.tampil(self.asesor_ksm, 'ibs_daftar').status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('pasien:ibs_daftar')).status_code, 302)
