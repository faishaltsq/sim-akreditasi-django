"""Task 6.2: kunci layar idle Poli Bedah, dibuka dengan sandi pengguna sendiri."""
from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse

from akreditasi.system_models import SystemConfig
from pasien.models import ThrottleCounter
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

SANDI = 'fixture-only'


class KunciIdleBase(BedahFixture):
    def setUp(self):
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def atur_menit(self, menit):
        config = SystemConfig.get_solo()
        config.idle_lock_menit = menit
        config.save()

    def buka_bedah(self, user=None):
        self.client.force_login(user or self.nurse_b)
        return self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 2})

    def buka(self, sandi, user=None):
        self.client.force_login(user or self.nurse_b)
        return self.client.post(reverse('pasien:poli_kunci_buka'), {'password': sandi})


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, POLI_JANTUNG_WORKFLOW_ENABLED=True,
                   STORAGES=TEST_STORAGES)
class AtributHalamanTest(KunciIdleBase):
    def test_halaman_bedah_memuat_atribut_idle_menit_sesuai_pengaturan(self):
        resp = self.buka_bedah()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-idle-menit="10"', count=1)
        self.assertContains(resp, 'js/poli-kunci.js')
        self.atur_menit(3)
        self.assertContains(self.buka_bedah(), 'data-idle-menit="3"', count=1)

    def test_atribut_ada_di_elemen_akar_yang_sama_dengan_data_poli_root(self):
        html = self.buka_bedah().content.decode()
        awal = html.index('data-idle-menit')
        tag = html[html.rindex('<', 0, awal):html.index('>', awal)]
        self.assertIn('data-poli-root', tag)
        self.assertIn('data-kunci-url="%s"' % reverse('pasien:poli_kunci_buka'), tag)

    def test_halaman_jantung_tidak_memuat_kunci_idle(self):
        self.client.force_login(self.nurse)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 2})
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'data-idle-menit')
        self.assertNotContains(resp, 'poli-kunci.js')
        self.assertNotContains(resp, 'data-kunci-lapisan')

    def test_pengaturan_nol_menonaktifkan(self):
        self.atur_menit(0)
        resp = self.buka_bedah()
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'data-idle-menit')
        self.assertNotContains(resp, 'poli-kunci.js')

    def test_lapisan_kunci_tersembunyi_dan_memuat_formulir_sandi(self):
        resp = self.buka_bedah()
        self.assertContains(resp, 'data-kunci-lapisan', count=1)
        self.assertContains(resp, 'name="password"')


class KunciBukaTest(KunciIdleBase):
    def test_tamu_diarahkan_ke_login(self):
        resp = self.client.post(reverse('pasien:poli_kunci_buka'), {'password': SANDI})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])

    def test_pengguna_tanpa_profil_403(self):
        polos = User.objects.create_user('tanpa_profil', password=SANDI)
        self.assertEqual(self.buka(SANDI, polos).status_code, 403)
        self.assertEqual(ThrottleCounter.objects.filter(scope='poli-kunci').count(), 0)

    def test_sandi_benar_membuka(self):
        resp = self.buka(SANDI)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'ok': True})

    def test_sandi_benar_tidak_mengubah_sesi(self):
        self.client.force_login(self.nurse_b)
        sebelum = (self.client.session.session_key, dict(self.client.session))
        resp = self.client.post(reverse('pasien:poli_kunci_buka'), {'password': SANDI})
        self.assertEqual(resp.json(), {'ok': True})
        self.assertEqual((self.client.session.session_key, dict(self.client.session)), sebelum)

    def test_sandi_pengguna_lain_ditolak(self):
        pengguna = User.objects.get(username='dpjp_bedah')
        pengguna.set_password('sandi-dokter-lain')
        pengguna.save()
        resp = self.buka('sandi-dokter-lain', self.nurse_b)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'ok': False})

    def test_sandi_salah_ditolak_dan_dibatasi_setelah_lima_kali(self):
        for _ in range(5):
            resp = self.buka('salah')
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json(), {'ok': False})
        resp = self.buka('salah')
        self.assertEqual(resp.status_code, 429)
        # Setelah batas, sandi benar pun tidak diperiksa.
        self.assertEqual(self.buka(SANDI).status_code, 429)

    def test_batas_per_pengguna_bukan_global(self):
        for _ in range(6):
            self.buka('salah')
        self.assertEqual(self.buka(SANDI, self.dpjp_b).status_code, 200)

    def test_sandi_kosong_ditolak(self):
        self.client.force_login(self.nurse_b)
        resp = self.client.post(reverse('pasien:poli_kunci_buka'), {})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'ok': False})

    def test_metode_get_ditolak(self):
        self.client.force_login(self.nurse_b)
        self.assertEqual(self.client.get(reverse('pasien:poli_kunci_buka')).status_code, 405)


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class PengaturanIdleLockTest(KunciIdleBase):
    def setUp(self):
        super().setUp()
        from accounts.models import UserProfile
        self.admin_sistem = User.objects.create_user('admin_idle', password=SANDI)
        UserProfile.objects.update_or_create(
            user=self.admin_sistem, defaults={'role': 'SUPER_ADMIN', 'unit_kerja': self.unit_b})

    def simpan(self, nilai):
        self.client.force_login(self.admin_sistem)
        return self.client.post(
            reverse('accounts:update_system_config'), {'idle_lock_menit': nilai}, follow=True)

    def pesan(self, resp):
        return [str(m) for m in resp.context['messages']]

    def test_simpan_lima_tampil_di_halaman_bedah(self):
        self.simpan('5')
        SystemConfig._solo_cache = None
        self.assertEqual(SystemConfig.objects.get(pk=1).idle_lock_menit, 5)
        self.assertContains(self.buka_bedah(), 'data-idle-menit="5"', count=1)

    def test_simpan_nol_mematikan_kunci(self):
        self.simpan('0')
        SystemConfig._solo_cache = None
        self.assertEqual(SystemConfig.objects.get(pk=1).idle_lock_menit, 0)
        resp = self.buka_bedah()
        self.assertNotContains(resp, 'data-idle-menit')
        self.assertNotContains(resp, 'poli-kunci.js')

    def test_nilai_di_luar_rentang_atau_bukan_angka_ditolak_dengan_peringatan(self):
        for nilai in ('500', 'abc', '121', '-1', ''):
            with self.subTest(nilai=nilai):
                resp = self.simpan(nilai)
                SystemConfig._solo_cache = None
                self.assertEqual(SystemConfig.objects.get(pk=1).idle_lock_menit, 10)
                self.assertTrue(
                    any('Kunci layar idle' in m for m in self.pesan(resp)), self.pesan(resp))

    def test_batas_atas_120_diterima(self):
        self.simpan('120')
        SystemConfig._solo_cache = None
        self.assertEqual(SystemConfig.objects.get(pk=1).idle_lock_menit, 120)

    def test_halaman_pusat_kendali_menampilkan_input_dengan_nilai_saat_ini(self):
        self.atur_menit(7)
        self.client.force_login(self.admin_sistem)
        resp = self.client.get(reverse('accounts:admin_control_center'))
        self.assertContains(resp, 'name="idle_lock_menit"')
        self.assertContains(resp, 'value="7"')
        self.assertContains(resp, 'Kunci layar idle RME Poli Bedah (menit, 0 = nonaktif)')
