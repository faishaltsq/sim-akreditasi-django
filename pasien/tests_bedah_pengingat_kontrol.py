"""Task 7.2: pengingat kontrol H-1 Poli Bedah dengan kirim massal WhatsApp idempoten."""
from datetime import time, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import BookingKontrol, KunjunganPasien, Pasien, WhatsAppLog
from pasien.services import pengingat_kontrol
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

GATEWAY = 'pasien.services.pengingat_kontrol.kirim_pesan_wa'
OK = {'success': True, 'mode': 'simulated', 'log_id': 1, 'percobaan': 1}


class PengingatBase(BedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.besok = timezone.localdate() + timedelta(days=1)
        cls.kepala = cls._akun('kepala_bedah', 'KEPALA_UNIT', cls.unit_b)
        cls.staf = cls._akun('staf_bedah', 'STAF_NAKES', cls.unit_b)

    @classmethod
    def _akun(cls, username, role, unit):
        user = User.objects.create_user(username, password='fixture-only')
        UserProfile.objects.update_or_create(user=user, defaults={'role': role, 'unit_kerja': unit})
        return user

    def buat(self, no, no_hp=None, status='BOOKED', tanggal=None, unit=None):
        if no_hp is None:
            no_hp = f'08123456{int("".join(c for c in no if c.isdigit()) or 0):04d}'
        pasien = Pasien.objects.create(no_rm=f'RM-{no}-77', nama_lengkap=f'Pasien {no}', no_hp=no_hp,
                                       tanggal_lahir='1970-01-01', jenis_kelamin='L')
        visit = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=f'V-{no}', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b, poliklinik='POLI_BEDAH')
        return BookingKontrol.objects.create(
            kunjungan_asal=visit, pasien=pasien, unit=unit or self.unit_b,
            tanggal=tanggal or self.besok, jam_estimasi=time(8, 30), status=status,
            dibuat_oleh=self.dpjp_b)


class LayananPengingatTest(PengingatBase):
    def test_daftar_h1_memuat_booking_besok_saja(self):
        ada = self.buat('P1')
        self.buat('P2', tanggal=self.besok + timedelta(days=1))
        self.buat('P3', tanggal=self.besok - timedelta(days=1))
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        self.assertEqual([b.pk for b in daftar], [ada.pk])

    def test_booking_batal_dan_tanpa_slot_tidak_masuk_daftar(self):
        self.buat('P1', status='BATAL')
        self.buat('P2', status='TANPA_SLOT')
        self.buat('P3', status='HADIR')
        self.assertEqual(pengingat_kontrol.daftar_h1(self.unit_b, self.besok), [])

    def test_daftar_dibatasi_unit_bedah_dan_turunannya(self):
        anak = UnitKerja.objects.create(code='POLI-BEDAH-ANAK', name='Anak Bedah', level=4,
                                        parent=self.unit_b)
        ada = self.buat('P1', unit=anak)
        self.buat('P2', unit=self.other_unit)
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        self.assertEqual([b.pk for b in daftar], [ada.pk])

    def test_pasien_tanpa_telepon_ditandai_dan_tidak_dikirim(self):
        kosong = self.buat('P1', no_hp='')
        ada = self.buat('P2')
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        tanda = {b.pk: b.tanpa_telepon for b in daftar}
        self.assertEqual(tanda, {kosong.pk: True, ada.pk: False})
        with mock.patch(GATEWAY, return_value=OK) as gw:
            hasil = pengingat_kontrol.kirim_massal(daftar, self.staf)
        self.assertEqual(gw.call_count, 1)
        self.assertEqual(hasil, {'terkirim': 1, 'dilewati': 1, 'gagal': 0})

    def test_isi_pesan_tanpa_data_klinis(self):
        b = self.buat('P1')
        with mock.patch(GATEWAY, return_value=OK) as gw:
            pengingat_kontrol.kirim_massal(pengingat_kontrol.daftar_h1(self.unit_b, self.besok), self.staf)
        args, kwargs = gw.call_args
        pesan = kwargs.get('pesan') or args[1]
        self.assertIn('Pasien P1', pesan)
        self.assertIn('08:30', pesan)
        self.assertIn(self.unit_b.name, pesan)
        self.assertNotIn(b.pasien.no_rm, pesan)
        self.assertEqual(kwargs['jenis_pesan'], 'REMINDER_H1')
        self.assertEqual(kwargs['idempotency_key'], f'REMINDER_H1:{b.pk}:{b.tanggal}')

    def test_kirim_massal_menulis_log_reminder_h1(self):
        self.buat('P1')
        self.buat('P2')
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        hasil = pengingat_kontrol.kirim_massal(daftar, self.staf)
        self.assertEqual(hasil, {'terkirim': 2, 'dilewati': 0, 'gagal': 0})
        self.assertEqual(WhatsAppLog.objects.filter(jenis_pesan='REMINDER_H1').count(), 2)

    def test_kirim_ganda_tidak_mengirim_dua_kali(self):
        self.buat('P1')
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        pertama = pengingat_kontrol.kirim_massal(daftar, self.staf)
        kedua = pengingat_kontrol.kirim_massal(daftar, self.staf)
        self.assertEqual(pertama, {'terkirim': 1, 'dilewati': 0, 'gagal': 0})
        self.assertEqual(kedua, {'terkirim': 0, 'dilewati': 1, 'gagal': 0})
        self.assertEqual(WhatsAppLog.objects.filter(jenis_pesan='REMINDER_H1').count(), 1)

    def test_galat_gateway_dihitung_gagal_tanpa_menghentikan_sisanya(self):
        for no in ('P1', 'P2', 'P3', 'P4'):
            self.buat(no)
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        respons = [RuntimeError('putus'), {'success': False, 'mode': 'throttled'},
                   {'success': False, 'mode': 'invalid_number'}, OK]
        with mock.patch(GATEWAY, side_effect=respons) as gw, self.assertLogs('pasien.services.pengingat_kontrol', 'ERROR'):
            hasil = pengingat_kontrol.kirim_massal(daftar, self.staf)
        self.assertEqual(gw.call_count, 4)
        self.assertEqual(hasil, {'terkirim': 1, 'dilewati': 1, 'gagal': 2})

    def test_duplicate_dari_gateway_dihitung_dilewati(self):
        self.buat('P1')
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        with mock.patch(GATEWAY, return_value={'success': True, 'mode': 'duplicate'}):
            hasil = pengingat_kontrol.kirim_massal(daftar, self.staf)
        self.assertEqual(hasil, {'terkirim': 0, 'dilewati': 1, 'gagal': 0})


@override_settings(STORAGES=TEST_STORAGES)
class HalamanPengingatTest(PengingatBase):
    def url(self):
        return reverse('pasien:pengingat_kontrol')

    def kirim_url(self):
        return reverse('pasien:pengingat_kontrol_kirim')

    def test_hanya_peran_pelayanan_unit_bedah_yang_mengakses(self):
        diizinkan = [self.kepala, self.staf]
        ditolak = [
            self._akun('asesor_x', 'ASESOR', self.unit_b),
            self._akun('pokja_x', 'KOORDINATOR_POKJA', self.unit_b),
            self._akun('admin_x', 'ADMIN_RS', self.unit_b),
            self._akun('staf_jantung', 'STAF_NAKES', self.other_unit),
        ]
        for user in diizinkan:
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url()).status_code, 200, user.username)
        for user in ditolak:
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url()).status_code, 403, user.username)
            self.assertEqual(self.client.post(self.kirim_url()).status_code, 403, user.username)
        self.client.logout()
        self.assertEqual(self.client.get(self.url()).status_code, 302)

    def test_superuser_boleh(self):
        su = User.objects.create_superuser('su_x', password='fixture-only')
        self.client.force_login(su)
        self.assertEqual(self.client.get(self.url()).status_code, 200)

    def test_get_bawaan_besok_dan_menandai_tanpa_telepon(self):
        self.buat('P1')
        self.buat('P2', no_hp='')
        self.client.force_login(self.staf)
        resp = self.client.get(self.url())
        self.assertEqual(resp.context['tanggal'], self.besok)
        self.assertContains(resp, 'Pasien P1')
        self.assertContains(resp, 'data-tanpa-telepon="1"', count=1)
        self.assertContains(resp, 'data-pengingat-kirim')

    def test_post_mengirim_dan_melaporkan_hitungan(self):
        self.buat('P1')
        self.buat('P2', no_hp='')
        self.client.force_login(self.staf)
        with mock.patch(GATEWAY, return_value=OK):
            resp = self.client.post(self.kirim_url(), {'tanggal': self.besok.isoformat()}, follow=True)
        self.assertRedirects(resp, f'{self.url()}?tanggal={self.besok.isoformat()}')
        self.assertContains(resp, '1 terkirim')
        self.assertContains(resp, '1 dilewati')

    def test_get_tidak_boleh_mengirim(self):
        self.client.force_login(self.staf)
        self.assertEqual(self.client.get(self.kirim_url()).status_code, 405)

    def test_post_dibatasi_laju(self):
        self.buat('P1')
        self.client.force_login(self.staf)
        with mock.patch(GATEWAY, return_value=OK):
            kode = [self.client.post(self.kirim_url(), {'tanggal': self.besok.isoformat()}).status_code
                    for _ in range(6)]
        self.assertEqual(kode[:5], [302] * 5)
        self.assertEqual(kode[5], 429)
