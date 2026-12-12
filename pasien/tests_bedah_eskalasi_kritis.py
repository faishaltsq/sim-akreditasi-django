"""Task 6.1: eskalasi nilai kritis tanpa read-back ke dokter jaga dan Kepala Unit Bedah."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from accounts.unit_scope import kode_rantai_unit
from akreditasi.models import UnitKerja
from pasien.models import OrderPenunjang
from pasien.professional_care_models import PenugasanDpjpEpisode
from pasien.services import eskalasi_kritis as ek
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


class RantaiUnitTest(SimpleTestCase):
    class Unit:
        def __init__(self, pk, code, parent=None):
            self.pk, self.code, self.parent = pk, code, parent

    def test_rantai_dari_unit_ke_leluhur(self):
        a = self.Unit(1, 'igd')
        b = self.Unit(2, 'IGD-TRIASE', a)
        self.assertEqual(kode_rantai_unit(b), ['IGD-TRIASE', 'IGD'])

    def test_siklus_dan_none_aman(self):
        a = self.Unit(1, 'A')
        b = self.Unit(2, 'B', a)
        a.parent = b
        self.assertEqual(kode_rantai_unit(b), ['B', 'A'])
        self.assertEqual(kode_rantai_unit(None), [])


@override_settings(STORAGES=TEST_STORAGES, POLI_BEDAH_WORKFLOW_ENABLED=True)
class EskalasiKritisTest(BedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.igd = UnitKerja.objects.get_or_create(
            code='IGD', defaults={'name': 'Instalasi Gawat Darurat', 'level': 2})[0]
        cls.igd_anak = UnitKerja.objects.get_or_create(
            code='IGD-OBS', defaults={'name': 'Observasi IGD', 'level': 3, 'parent': cls.igd})[0]
        cls.jaga = cls._account('dokter_igd', 'DOKTER_SPESIALIS', cls.igd)
        cls.jaga_anak = cls._account('dokter_igd_obs', 'DOKTER_UMUM', cls.igd_anak)
        cls.perawat_igd = cls._account('perawat_igd', 'PERAWAT', cls.igd)
        cls.dokter_lain = cls._account('dokter_poli_pd', 'DOKTER_SPESIALIS', cls.other_unit)
        cls.kepala_bedah = cls._account('kepala_bedah', 'DOKTER_SPESIALIS', cls.unit_b)
        UserProfile.objects.filter(user=cls.kepala_bedah).update(role='KEPALA_UNIT')
        cls.kepala_bedah = User.objects.get(pk=cls.kepala_bedah.pk)
        cls.kepala_pd = cls._account('kepala_pd', 'DOKTER_SPESIALIS', cls.other_unit)
        UserProfile.objects.filter(user=cls.kepala_pd).update(role='KEPALA_UNIT')
        cls.kepala_pd = User.objects.get(pk=cls.kepala_pd.pk)
        cls.staf_bedah = cls._account('staf_bedah_lain', 'DOKTER_SPESIALIS', cls.unit_b)

    def kritis(self, menit, visit=None, **kw):
        data = dict(
            kunjungan=visit or self.visit_b, jenis='LAB', nama_pemeriksaan='Darah Lengkap',
            status='SELESAI', is_critical_value=True, critical_value_catatan='Hb kritis',
            critical_found_at=timezone.now() - timedelta(minutes=menit))
        data.update(kw)
        return OrderPenunjang.objects.create(**data)

    def pengganti(self, user, visit):
        hari = timezone.localdate()
        return PenugasanDpjpEpisode.objects.create(
            visit=visit, doctor=user, unit=visit.unit_kerja, assignment_type='SUBSTITUTE',
            valid_from=hari, valid_until=hari + timedelta(days=3), is_active=True,
            source_version='TEST-PENGGANTI', assigned_by=self.admin)

    def antrean(self, user):
        return ek.antrean_eskalasi(user, timezone.now())

    def test_dokter_unit_igd_atau_turunannya_adalah_dokter_jaga(self):
        self.assertTrue(ek.dokter_jaga(self.jaga))
        self.assertTrue(ek.dokter_jaga(self.jaga_anak))
        self.assertFalse(ek.dokter_jaga(self.dokter_lain))
        self.assertFalse(ek.dokter_jaga(self.perawat_igd))

    def test_pengganti_episode_adalah_dokter_jaga_hanya_untuk_episode_itu(self):
        lain = self.visit_bedah('QA-BDH-2')
        self.pengganti(self.dokter_lain, self.visit_b)
        self.assertTrue(ek.dokter_jaga(self.dokter_lain, self.visit_b))
        self.assertFalse(ek.dokter_jaga(self.dokter_lain, lain))
        self.kritis(20)
        self.kritis(20, visit=lain)
        antrean = self.antrean(self.dokter_lain)
        self.assertEqual([o.kunjungan_id for o in antrean], [self.visit_b.pk])

    def test_belum_15_menit_tidak_masuk_antrean_dokter_jaga(self):
        self.kritis(14)
        self.assertEqual(self.antrean(self.jaga), [])

    def test_lewat_15_menit_belum_diakui_masuk_antrean(self):
        order = self.kritis(16)
        self.assertEqual([o.pk for o in self.antrean(self.jaga)], [order.pk])

    def test_kunjungan_tanpa_dpjp_aktif_tetap_masuk_antrean(self):
        tanpa = self.visit_bedah('QA-BDH-NODPJP', dpjp=False)
        order = self.kritis(30, visit=tanpa)
        self.assertEqual([o.pk for o in self.antrean(self.jaga)], [order.pk])

    def test_sudah_diakui_dokter_pemilik_tidak_masuk_antrean(self):
        self.kritis(30, critical_ack_at=timezone.now(), critical_ack_by=self.dpjp_b)
        self.assertEqual(self.antrean(self.jaga), [])

    def test_sudah_readback_atau_batal_tidak_masuk_antrean(self):
        self.kritis(30, critical_readback_at=timezone.now())
        self.kritis(30, status='BATAL')
        self.assertEqual(self.antrean(self.jaga), [])

    def test_tindak_lanjut_mengisi_waktu_dan_petugas_dan_mengeluarkan_dari_antrean(self):
        order = self.kritis(20)
        sekarang = timezone.now()
        hasil = ek.tindak_lanjuti(order, self.jaga, sekarang)
        order.refresh_from_db()
        self.assertEqual(order.critical_followup_at, sekarang)
        self.assertEqual(order.critical_followup_by, self.jaga)
        self.assertEqual(hasil.pk, order.pk)
        self.assertEqual(self.antrean(self.jaga), [])

    def test_bukan_dokter_jaga_antrean_kosong_dan_tindak_lanjut_ditolak(self):
        order = self.kritis(20)
        for user in (self.dokter_lain, self.perawat_igd, self.dpjp_b, self.kepala_pd):
            with self.subTest(user=user.username):
                self.assertEqual(self.antrean(user), [])
                with self.assertRaises(PermissionDenied):
                    ek.tindak_lanjuti(order, user, timezone.now())
        order.refresh_from_db()
        self.assertIsNone(order.critical_followup_at)

    def test_kepala_unit_poli_bedah_menerima_dan_kepala_unit_lain_tidak(self):
        order = self.kritis(20)
        self.assertTrue(ek.kepala_unit_bedah(self.kepala_bedah))
        self.assertFalse(ek.kepala_unit_bedah(self.kepala_pd))
        self.assertFalse(ek.kepala_unit_bedah(self.staf_bedah))
        self.assertEqual([o.pk for o in self.antrean(self.kepala_bedah)], [order.pk])
        self.assertEqual(self.antrean(self.kepala_pd), [])
        ek.tindak_lanjuti(order, self.kepala_bedah, timezone.now())
        order.refresh_from_db()
        self.assertEqual(order.critical_followup_by, self.kepala_bedah)

    def test_order_unit_lain_tidak_pernah_tampil(self):
        self.kritis(30, visit=self.visit)
        for user in (self.jaga, self.kepala_bedah, self.kepala_pd):
            self.assertEqual(self.antrean(user), [])
        order = self.kritis(30, visit=self.visit)
        with self.assertRaises(PermissionDenied):
            ek.tindak_lanjuti(order, self.jaga, timezone.now())

    def test_tindak_lanjut_ganda_idempoten(self):
        order = self.kritis(20)
        pertama = timezone.now()
        ek.tindak_lanjuti(order, self.jaga, pertama)
        ek.tindak_lanjuti(order, self.kepala_bedah, pertama + timedelta(minutes=5))
        order.refresh_from_db()
        self.assertEqual(order.critical_followup_at, pertama)
        self.assertEqual(order.critical_followup_by, self.jaga)

    # --- tampilan ---
    def hitung(self, user):
        self.client.force_login(user)
        resp = self.client.get(reverse('pasien:peringatan_kritis_hitung'))
        self.assertEqual(resp.status_code, 200)
        return resp.json()['jumlah']

    def test_lencana_topbar_menghitung_hanya_antrean_penerima(self):
        self.kritis(20)
        self.kritis(5)
        self.assertEqual(self.hitung(self.jaga), 1)
        self.assertEqual(self.hitung(self.kepala_bedah), 1)
        self.assertEqual(self.hitung(self.dokter_lain), 0)
        self.assertEqual(self.hitung(self.kepala_pd), 0)

    def test_lencana_hanya_dirender_untuk_calon_penerima(self):
        self.client.force_login(self.jaga)
        self.assertContains(self.client.get(reverse('pasien:peringatan_kritis')), 'data-peringatan-root')
        self.client.force_login(self.dokter_lain)
        resp = self.client.get(reverse('pasien:peringatan_kritis'))
        self.assertEqual(resp.status_code, 403)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('akreditasi:dashboard'))
        self.assertNotContains(resp, 'data-peringatan-root')
        self.client.force_login(self.jaga)
        resp = self.client.get(reverse('akreditasi:dashboard'))
        self.assertContains(resp, 'data-peringatan-root')

    def test_panel_menampilkan_antrean_dan_pencatat(self):
        order = self.kritis(20)
        self.client.force_login(self.jaga)
        resp = self.client.get(reverse('pasien:peringatan_kritis'))
        self.assertContains(resp, 'Pasien Uji Bedah')
        self.assertContains(resp, reverse('pasien:peringatan_kritis_tindak'))
        ek.tindak_lanjuti(order, self.kepala_bedah, timezone.now())
        resp = self.client.get(reverse('pasien:peringatan_kritis'))
        self.assertContains(resp, 'Kepala Unit Kerja')
        self.assertContains(resp, self.kepala_bedah.username)

    def test_tindak_via_post_mencatat_dan_menolak_non_penerima(self):
        order = self.kritis(20)
        url = reverse('pasien:peringatan_kritis_tindak')
        self.client.force_login(self.dokter_lain)
        self.assertEqual(self.client.post(url, {'order_id': order.pk}).status_code, 403)
        self.client.force_login(self.kepala_pd)
        self.assertEqual(self.client.post(url, {'order_id': order.pk}).status_code, 403)
        order.refresh_from_db()
        self.assertIsNone(order.critical_followup_at)
        self.client.force_login(self.jaga)
        self.assertEqual(self.client.get(url).status_code, 405)
        resp = self.client.post(url, {'order_id': order.pk})
        self.assertEqual(resp.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.critical_followup_by, self.jaga)

    def test_tindak_order_jantung_dan_id_ngawur_ditolak(self):
        jantung = self.kritis(30, visit=self.visit)
        url = reverse('pasien:peringatan_kritis_tindak')
        self.client.force_login(self.jaga)
        self.assertEqual(self.client.post(url, {'order_id': jantung.pk}).status_code, 403)
        self.assertEqual(self.client.post(url, {'order_id': 'x'}).status_code, 403)
        self.assertEqual(self.client.post(url, {'order_id': 999999}).status_code, 403)

    def test_penerima_dengan_order_basi_dialihkan_dengan_pesan_bukan_json(self):
        """F4: order sudah keluar dari antrean bagi penerima sah: pesan + redirect, bukan JSON 403."""
        url = reverse('pasien:peringatan_kritis_tindak')
        self.client.force_login(self.jaga)
        for nama, order in (
            ('readback', self.kritis(30, critical_readback_at=timezone.now())),
            ('ack', self.kritis(30, critical_ack_at=timezone.now(), critical_ack_by=self.dpjp_b)),
            ('belum15', self.kritis(5)),
        ):
            with self.subTest(nama):
                resp = self.client.post(url, {'order_id': order.pk})
                self.assertEqual(resp.status_code, 302)
                self.assertEqual(resp['Location'], reverse('pasien:peringatan_kritis'))
                pesan = [str(m) for m in get_messages(resp.wsgi_request)]
                self.assertTrue(pesan)
                order.refresh_from_db()
                self.assertIsNone(order.critical_followup_at)

    def test_penerima_tindak_lanjut_orang_lain_dialihkan_dengan_pesan(self):
        order = self.kritis(30)
        ek.tindak_lanjuti(order, self.kepala_bedah, timezone.now())
        self.client.force_login(self.jaga)
        resp = self.client.post(reverse('pasien:peringatan_kritis_tindak'), {'order_id': order.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue([str(m) for m in get_messages(resp.wsgi_request)])

    def test_non_penerima_tetap_403_pada_order_basi(self):
        order = self.kritis(30, critical_readback_at=timezone.now())
        self.client.force_login(self.dokter_lain)
        resp = self.client.post(reverse('pasien:peringatan_kritis_tindak'), {'order_id': order.pk})
        self.assertEqual(resp.status_code, 403)

    def test_anonim_dialihkan_ke_login(self):
        resp = self.client.get(reverse('pasien:peringatan_kritis'))
        self.assertEqual(resp.status_code, 302)

    def test_tidak_ada_pengiriman_whatsapp(self):
        self.kritis(20)
        with mock.patch('pasien.services.whatsapp.kirim_pesan_wa') as kirim:
            self.client.force_login(self.jaga)
            self.client.get(reverse('pasien:peringatan_kritis'))
            self.client.get(reverse('pasien:peringatan_kritis_hitung'))
            self.client.post(reverse('pasien:peringatan_kritis_tindak'),
                             {'order_id': OrderPenunjang.objects.get().pk})
        kirim.assert_not_called()


@override_settings(STORAGES=TEST_STORAGES, POLI_BEDAH_WORKFLOW_ENABLED=True)
class BiayaQueryEskalasiTest(BedahFixture):
    """Biaya query lencana dan antrean tidak boleh tumbuh per order (Task 6.1, putaran 1)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.igd = UnitKerja.objects.get_or_create(
            code='IGD', defaults={'name': 'Instalasi Gawat Darurat', 'level': 2})[0]
        cls.jaga = cls._account('dokter_igd_q', 'DOKTER_SPESIALIS', cls.igd)
        cls.pengganti_saja = cls._account('pengganti_q', 'DOKTER_SPESIALIS', cls.other_unit)
        cls.unit_mandiri = UnitKerja.objects.create(code='UNIT-Q-MANDIRI', name='Unit Mandiri Uji', level=3)
        cls.bukan_penerima = cls._account('bukan_penerima_q', 'DOKTER_SPESIALIS', cls.unit_mandiri)

    def kritis(self, visit=None):
        return OrderPenunjang.objects.create(
            kunjungan=visit or self.visit_b, jenis='LAB', nama_pemeriksaan='Darah Lengkap',
            status='SELESAI', is_critical_value=True, critical_value_catatan='Hb kritis',
            critical_found_at=timezone.now() - timedelta(minutes=30))

    def jumlah_query(self, user):
        self.client.force_login(user)
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(reverse('pasien:peringatan_kritis_hitung'))
        self.assertEqual(resp.status_code, 200)
        return len(ctx), resp.json()['jumlah']

    def test_query_hitung_tidak_tumbuh_per_order_untuk_dokter_igd(self):
        self.kritis()
        satu, n1 = self.jumlah_query(self.jaga)
        self.kritis(), self.kritis()
        tiga, n3 = self.jumlah_query(self.jaga)
        self.assertEqual((n1, n3), (1, 3))
        self.assertEqual(satu, tiga)

    def test_query_hitung_tidak_tumbuh_per_order_untuk_pengganti_saja(self):
        hari = timezone.localdate()
        PenugasanDpjpEpisode.objects.create(
            visit=self.visit_b, doctor=self.pengganti_saja, unit=self.unit_b,
            assignment_type='SUBSTITUTE', valid_from=hari,
            valid_until=hari + timedelta(days=3), is_active=True,
            source_version='TEST-Q', assigned_by=self.admin)
        self.kritis()
        satu, n1 = self.jumlah_query(self.pengganti_saja)
        self.kritis(), self.kritis()
        tiga, n3 = self.jumlah_query(self.pengganti_saja)
        self.assertEqual((n1, n3), (1, 3))
        self.assertEqual(satu, tiga)

    def test_keputusan_lencana_bukan_penerima_paling_banyak_satu_query(self):
        pengguna = User.objects.select_related('profile__unit_kerja').get(pk=self.bukan_penerima.pk)
        request = RequestFactory().get('/')
        request.user = pengguna
        with CaptureQueriesContext(connection) as ctx:
            self.assertFalse(ek.mungkin_penerima(pengguna, request))
            self.assertFalse(ek.mungkin_penerima(pengguna, request))
        self.assertLessEqual(len(ctx), 1, [q['sql'][:120] for q in ctx.captured_queries])


@override_settings(STORAGES=TEST_STORAGES, POLI_BEDAH_WORKFLOW_ENABLED=True)
class LencanaTidakMenggagalkanHalamanTest(BedahFixture):
    """F5: lencana topbar tidak pernah menggagalkan render halaman mana pun."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.unit_mandiri = UnitKerja.objects.create(code='UNIT-F5', name='Unit F5', level=3)
        cls.perawat = cls._account('perawat_f5', 'PERAWAT', cls.unit_mandiri)
        cls.dokter = cls._account('dokter_f5', 'DOKTER_SPESIALIS', cls.unit_mandiri)

    def test_galat_basis_data_pada_keputusan_lencana_tetap_200_tanpa_lencana(self):
        self.client.force_login(self.dokter)
        with mock.patch('pasien.templatetags.peringatan_kritis.mungkin_penerima',
                        side_effect=RuntimeError('db down')):
            with self.assertLogs('pasien.templatetags.peringatan_kritis', level='ERROR'):
                resp = self.client.get(reverse('akreditasi:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'data-peringatan-root')

    def test_non_dokter_tidak_memicu_kueri_penugasan_pengganti(self):
        pengguna = User.objects.select_related('profile__unit_kerja').get(pk=self.perawat.pk)
        request = RequestFactory().get('/')
        request.user = pengguna
        with CaptureQueriesContext(connection) as ctx:
            self.assertFalse(ek.mungkin_penerima(pengguna, request))
        sql = ' '.join(q['sql'].lower() for q in ctx.captured_queries)
        self.assertNotIn(PenugasanDpjpEpisode._meta.db_table, sql)

    def test_pengguna_tiruan_tidak_menggagalkan_render(self):
        pengguna = mock.MagicMock()
        request = RequestFactory().get('/')
        request.user = pengguna
        self.assertFalse(ek.mungkin_penerima(pengguna, request))
