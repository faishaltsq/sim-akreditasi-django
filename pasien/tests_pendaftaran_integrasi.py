from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import date
from django.urls import reverse
from pasien.bridging_services import BPJSVClaimService, SatuSehatService
from pasien.models import (
    DPJP_CHOICES, DPJP_POLI_MAP, POLIKLINIK_CHOICES,
    JadwalDinusAdmission, LogbookHarianAdmission, Pasien, KunjunganPasien,
)


class DPJPPoliMapTest(TestCase):
    def test_every_dpjp_mapped_to_at_least_one_poli(self):
        mapped = {dpjp for dpjps in DPJP_POLI_MAP.values() for dpjp in dpjps}
        for val, _label in DPJP_CHOICES:
            self.assertIn(val, mapped, f'{val} tidak ter-map ke poliklinik manapun')

    def test_map_contains_only_known_dpjp_and_poli(self):
        dpjp_vals = {val for val, _ in DPJP_CHOICES}
        poli_vals = {val for val, _ in POLIKLINIK_CHOICES}
        for poli, dpjps in DPJP_POLI_MAP.items():
            self.assertIn(poli, poli_vals)
            for dpjp in dpjps:
                self.assertIn(dpjp, dpjp_vals)

    def test_every_poli_has_at_least_one_dpjp(self):
        for poli, _label in POLIKLINIK_CHOICES:
            self.assertIn(poli, DPJP_POLI_MAP, f'{poli} tidak punya DPJP')
            self.assertTrue(DPJP_POLI_MAP[poli])


class AdmissionShiftLogbookModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='petugas_loket', password='password123')

    def test_create_jadwal_dinus_defaults(self):
        j = JadwalDinusAdmission.objects.create(petugas=self.user, tanggal=date(2026, 11, 4), shift='PAGI')
        self.assertEqual(j.status_kehadiran, 'HADIR')
        self.assertEqual(str(j), f'{self.user.username} — 2026-11-04 Pagi (07:00 - 14:00)')

    def test_create_logbook_defaults(self):
        log = LogbookHarianAdmission.objects.create(
            petugas=self.user, kegiatan='Verifikasi berkas 12 pasien BPJS')
        self.assertEqual(log.tanggal, timezone.localdate())
        self.assertIsNotNone(log.jam_aktivitas)
        self.assertIn('Verifikasi berkas', str(log))


class BridgingServiceTest(TestCase):
    def test_vclaim_valid_nik_returns_simulated_payload(self):
        p = BPJSVClaimService.cek_peserta_by_nik('3201234567890001')
        self.assertEqual(p['nik'], '3201234567890001')
        self.assertIn(p['sex'], ('L', 'P'))
        self.assertEqual(p['statusPeserta'], 'AKTIF')
        date.fromisoformat(p['tglLahir'])  # raises if not ISO
        self.assertTrue(p['noKartu'])

    def test_vclaim_invalid_nik_raises(self):
        with self.assertRaises(ValueError):
            BPJSVClaimService.cek_peserta_by_nik('12345')
        with self.assertRaises(ValueError):
            BPJSVClaimService.cek_peserta_by_nik('32012345678900AB')

    def test_satusehat_patient_shape(self):
        p = SatuSehatService.get_patient_by_nik('3201234567890001')
        self.assertEqual(p['resourceType'], 'Patient')
        self.assertIn(p['gender'], ('male', 'female'))
        self.assertEqual(p['identifier'][0]['system'], 'https://fhir.kemkes.go.id/id/nik')
        self.assertEqual(p['identifier'][0]['value'], '3201234567890001')


class ApiBridgingPesertaTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='petugas_bridging', password='password123')
        self.client.login(username='petugas_bridging', password='password123')
        self.pasien = Pasien.objects.create(
            no_rm='RM-BRIDGE-001', nik='3201000000000009', nama_lengkap='Siti Nurhaliza',
            tanggal_lahir='1988-02-02', jenis_kelamin='P', no_bpjs='0001234567890')

    def test_local_pasien_wins(self):
        res = self.client.get(reverse('pasien:api_bridging_peserta') + '?nik=3201000000000009')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'success')
        self.assertEqual(data['source'], 'LOKAL')
        self.assertEqual(data['peserta']['nama'], 'Siti Nurhaliza')
        self.assertEqual(data['peserta']['sex'], 'P')

    def test_unknown_nik_falls_back_to_vclaim_simulation(self):
        res = self.client.get(reverse('pasien:api_bridging_peserta') + '?nik=3209998887770001')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['source'], 'BPJS_VCLAIM')
        self.assertIn('tglLahir', data['peserta'])

    def test_missing_nik_returns_400(self):
        res = self.client.get(reverse('pasien:api_bridging_peserta'))
        self.assertEqual(res.status_code, 400)

    def test_short_nik_returns_400(self):
        res = self.client.get(reverse('pasien:api_bridging_peserta') + '?nik=123')
        self.assertEqual(res.status_code, 400)


class PendaftaranTtvAntreanTest(TestCase):
    def setUp(self):
        from accounts.models import UserProfile
        from akreditasi.models import UnitKerja

        # Endpoint TTV/antrean kini dibatasi unit kunjungan; petugas loket
        # memerlukan profil dengan unit, bukan akun tanpa profil.
        self.unit = UnitKerja.objects.get_or_create(
            code='ADMISI', defaults={'name': 'Unit Pendaftaran & Admisi', 'level': 2})[0]
        self.user = User.objects.create_user(username='loket_ttv', password='password123')
        UserProfile.objects.create(
            user=self.user, role='STAF_NAKES', profesi='PERAWAT',
            unit_kerja=self.unit)
        self.client.login(username='loket_ttv', password='password123')
        self.pasien = Pasien.objects.create(
            no_rm='RM-TTV-001', nik='3201000000000011', nama_lengkap='Budi Harjanto',
            tanggal_lahir='1980-01-01', jenis_kelamin='L')
        self.kunjungan = KunjunganPasien.objects.create(
            pasien=self.pasien, jenis_kunjungan='RAJAL', no_kunjungan='RAJAL-TTV-001',
            poliklinik='POLI_JANTUNG', dpjp='dr. Faisal, Sp.JP', penjamin='BPJS',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit)

    def test_ttv_saved_and_redirects_to_dashboard(self):
        res = self.client.post(reverse('pasien:pendaftaran_ttv_simpan', args=[self.kunjungan.pk]), {
            'ttv_sistole': '120', 'ttv_diastole': '80', 'ttv_nadi': '78',
            'ttv_rr': '18', 'ttv_suhu': '36.5', 'ttv_spo2': '98',
            'catatan_admisi': 'Keluhan nyeri dada sejak pagi',
        })
        self.assertRedirects(res, reverse('pasien:pendaftaran_dashboard'))
        self.kunjungan.refresh_from_db()
        self.assertEqual(self.kunjungan.ttv_sistole, 120)
        self.assertEqual(self.kunjungan.ttv_diastole, 80)
        self.assertEqual(self.kunjungan.ttv_nadi, 78)
        self.assertEqual(self.kunjungan.ttv_rr, 18)
        self.assertEqual(float(self.kunjungan.ttv_suhu), 36.5)
        self.assertEqual(self.kunjungan.ttv_spo2, 98)
        self.assertEqual(self.kunjungan.catatan_admisi, 'Keluhan nyeri dada sejak pagi')

    def test_ttv_empty_values_become_null_not_error(self):
        res = self.client.post(reverse('pasien:pendaftaran_ttv_simpan', args=[self.kunjungan.pk]), {
            'ttv_sistole': '', 'ttv_diastole': '', 'ttv_nadi': '',
            'ttv_rr': '', 'ttv_suhu': '', 'ttv_spo2': '',
        })
        self.assertEqual(res.status_code, 302)
        self.kunjungan.refresh_from_db()
        self.assertIsNone(self.kunjungan.ttv_sistole)

    def test_antrean_panggil_updates_status(self):
        res = self.client.post(reverse('pasien:pendaftaran_antrean_status', args=[self.kunjungan.pk]),
                               {'status_antrean': 'DIPANGGIL'})
        self.assertRedirects(res, reverse('pasien:pendaftaran_dashboard'))
        self.kunjungan.refresh_from_db()
        self.assertEqual(self.kunjungan.status_antrean, 'DIPANGGIL')

    def test_antrean_selesai_updates_status(self):
        res = self.client.post(reverse('pasien:pendaftaran_antrean_status', args=[self.kunjungan.pk]),
                               {'status_antrean': 'SELESAI'})
        self.assertEqual(res.status_code, 302)
        self.kunjungan.refresh_from_db()
        self.assertEqual(self.kunjungan.status_antrean, 'SELESAI')

    def test_antrean_invalid_status_ignored(self):
        res = self.client.post(reverse('pasien:pendaftaran_antrean_status', args=[self.kunjungan.pk]),
                               {'status_antrean': 'HANCUR'})
        self.assertEqual(res.status_code, 302)
        self.kunjungan.refresh_from_db()
        self.assertEqual(self.kunjungan.status_antrean, 'MENUNGGU')

    def test_ttv_get_not_allowed(self):
        res = self.client.get(reverse('pasien:pendaftaran_ttv_simpan', args=[self.kunjungan.pk]))
        self.assertEqual(res.status_code, 405)


class PendaftaranLogbookJadwalTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='loket_log', password='password123')
        self.client.login(username='loket_log', password='password123')

    def test_logbook_valid_post_creates_row(self):
        res = self.client.post(reverse('pasien:pendaftaran_logbook_simpan'), {
            'kegiatan': 'Verifikasi 8 berkas BPJS pagi ini',
            'kendala': 'Server V-Claim lambat',
        })
        self.assertRedirects(res, reverse('pasien:pendaftaran_dashboard'))
        log = LogbookHarianAdmission.objects.get(petugas=self.user)
        self.assertEqual(log.kegiatan, 'Verifikasi 8 berkas BPJS pagi ini')
        self.assertEqual(log.kendala, 'Server V-Claim lambat')

    def test_logbook_empty_kegiatan_rejected(self):
        res = self.client.post(reverse('pasien:pendaftaran_logbook_simpan'), {
            'kegiatan': '   ', 'kendala': '',
        })
        self.assertRedirects(res, reverse('pasien:pendaftaran_dashboard'))
        self.assertFalse(LogbookHarianAdmission.objects.filter(petugas=self.user).exists())

    def test_jadwal_valid_post_creates_row(self):
        res = self.client.post(reverse('pasien:pendaftaran_jadwal_simpan'), {
            'tanggal': '2026-11-04', 'shift': 'MALAM',
            'status_kehadiran': 'HADIR', 'catatan': 'Jaga loket',
        })
        self.assertRedirects(res, reverse('pasien:pendaftaran_dashboard'))
        j = JadwalDinusAdmission.objects.get(petugas=self.user)
        self.assertEqual(j.shift, 'MALAM')

    def test_jadwal_invalid_shift_rejected(self):
        res = self.client.post(reverse('pasien:pendaftaran_jadwal_simpan'), {
            'tanggal': '2026-11-04', 'shift': 'FOGGING',
        })
        self.assertRedirects(res, reverse('pasien:pendaftaran_dashboard'))
        self.assertFalse(JadwalDinusAdmission.objects.filter(petugas=self.user).exists())

    def test_dashboard_context_has_shift_logbook_and_dpjp_poli(self):
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertIn('jadwal_hari_ini', res.context)
        self.assertIn('logbook_hari_ini', res.context)
        self.assertEqual(len(res.context['shift_choices']), 3)
        # setiap dpjp punya string data-poli (boleh kosong hanya bila belum ter-map)
        mapped = {dpjp for dpjps in DPJP_POLI_MAP.values() for dpjp in dpjps}
        for val, _label, polis in res.context['dpjp_choices_poli']:
            if val in mapped:
                self.assertTrue(polis, f'{val} kehilangan data-poli')


class PendaftaranDashboardTabTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='loket_tab', password='password123')
        self.client.login(username='loket_tab', password='password123')

    def test_tab_shift_logbook_rendered(self):
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'id="tab-shift"')
        self.assertContains(res, 'id="pane-shift"')
        self.assertContains(res, 'Shift &amp; Logbook Staf')
        self.assertContains(res, reverse('pasien:pendaftaran_logbook_simpan'))
        self.assertContains(res, reverse('pasien:pendaftaran_jadwal_simpan'))
        self.assertContains(res, 'Belum ada jadwal dinas')

    def test_tab_shift_logbook_lists_rows(self):
        JadwalDinusAdmission.objects.create(petugas=self.user, tanggal=timezone.localdate(), shift='PAGI')
        LogbookHarianAdmission.objects.create(petugas=self.user, kegiatan='Scan ulang berkas BPJS')
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertContains(res, 'loket_tab')
        self.assertContains(res, 'Scan ulang berkas BPJS')
        self.assertContains(res, 'Pagi (07:00 - 14:00)')


class PendaftaranBridgingUiTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='loket_ui', password='password123')
        self.client.login(username='loket_ui', password='password123')

    def test_kotak_baru_inputs_have_autofill_ids(self):
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertContains(res, 'id="namaLengkapBaru"')
        self.assertContains(res, 'id="tglLahirBaru"')
        self.assertContains(res, 'id="bpjsBaruInput"')

    def test_dpjp_options_carry_data_poli(self):
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertContains(res, 'data-poli="POLI_MATA"')  # dr. Farida, Sp.M hanya di Poli Mata
        self.assertContains(res, 'data-poli="POLI_ANAK"')

    def test_nik_bridging_js_present(self):
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertContains(res, 'cekNikBridging')
        self.assertContains(res, reverse('pasien:api_bridging_peserta'))


class PendaftaranRmeAntreanUiTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='loket_rme', password='password123')
        self.client.login(username='loket_rme', password='password123')
        self.pasien = Pasien.objects.create(
            no_rm='RM-RME-001', nik='3201000000000021', nama_lengkap='Rina Wulandari',
            tanggal_lahir='1992-07-07', jenis_kelamin='P')
        self.kunjungan = KunjunganPasien.objects.create(
            pasien=self.pasien, jenis_kunjungan='RAJAL', no_kunjungan='RAJAL-RME-001',
            poliklinik='POLI_ANAK', dpjp='dr. Nurul, Sp.A', penjamin='BPJS',
            nomor_antrean='A-001', status_antrean='MENUNGGU', tanggal_masuk=timezone.now())

    def test_rme_and_antrean_controls_rendered(self):
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertContains(res, 'modalRme%d' % self.kunjungan.pk)
        self.assertContains(res, reverse('pasien:pendaftaran_ttv_simpan', args=[self.kunjungan.pk]))
        self.assertContains(res, reverse('pasien:pendaftaran_antrean_status', args=[self.kunjungan.pk]))
        self.assertContains(res, 'RME Awal')
        self.assertContains(res, 'Panggil')

    def test_ttv_badge_shown_when_ttv_exists(self):
        self.kunjungan.ttv_sistole = 110
        self.kunjungan.save()
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        self.assertContains(res, '</i> ✓')  # tombol RME bertanda ✓ saat TTV sudah terisi

    def test_cancelled_visit_has_no_call_button(self):
        self.kunjungan.status = 'BATAL'
        self.kunjungan.save()
        res = self.client.get(reverse('pasien:pendaftaran_dashboard'))
        content = res.content.decode()
        self.assertNotIn(reverse('pasien:pendaftaran_antrean_status', args=[self.kunjungan.pk]), content)
