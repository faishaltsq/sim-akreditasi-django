"""Gelombang perbaikan Fase 7: navigasi, alasan penolakan tiket, batal order terjadwal, input buruk, re-cek kirim."""
import json
import uuid
from datetime import timedelta
from unittest import mock

from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang
from pasien.models import BookingKontrol, OrderPenunjang
from pasien import kontrol_views
from pasien.services import consent_penunjang, ibs_tiket, pengingat_kontrol
from pasien.services.igd_assessment_workflow import WorkflowConflict
from pasien.services.penunjang_results import record_result, service_orders
from pasien.services.poli_mutu import kesiapan_klaim
from pasien.services.poli_penunjang import daftar_order
from pasien.tests_bedah_ibs_tiket import TiketBase
from pasien.tests_bedah_order_prakontrol import PrakontrolBase
from pasien.tests_bedah_pengingat_kontrol import GATEWAY, PengingatBase, inti
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

URL_PENGINGAT = 'pasien:pengingat_kontrol'


def _link(nama):
    return f'href="{reverse(nama)}"'


@override_settings(STORAGES=TEST_STORAGES)
class NavigasiBedahTest(TiketBase):
    """W1: tiga tautan sidebar dengan predikat yang sama dengan view."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        jantung = UnitKerja.objects.get_or_create(
            code='POLI-JANTUNG', defaults={'name': 'Poli Jantung', 'level': 3})[0]
        cls.perawat_jantung = cls._akun('perawat_jantung_nav', 'STAF_NAKES', jantung)

    def halaman(self, user):
        self.client.force_login(user)
        res = self.client.get(reverse('akreditasi:dashboard'))
        self.assertEqual(res.status_code, 200)
        return res

    def assertTautan(self, user, pengingat, tiket, daftar):
        res = self.halaman(user)
        for nama, harap in ((URL_PENGINGAT, pengingat), ('pasien:ibs_tiket', tiket), ('pasien:ibs_daftar', daftar)):
            with self.subTest(user=user.username, tautan=nama):
                if harap:
                    self.assertContains(res, _link(nama))
                else:
                    self.assertNotContains(res, _link(nama))

    def test_staf_poli_bedah_melihat_pengingat_dan_daftar_ibs(self):
        self.assertTautan(self.staf_bedah, True, False, True)

    def test_staf_ksm_anestesi_melihat_tiket_dan_daftar_ibs(self):
        self.assertTautan(self.sp_an, False, True, True)

    def test_asesor_dan_perawat_jantung_tidak_melihat_apa_pun(self):
        self.assertTautan(self.asesor_ksm, False, False, False)
        self.assertTautan(self.perawat_jantung, False, False, False)

    def test_superuser_melihat_tiket_dan_daftar_ibs(self):
        res = self.halaman(self.super)
        self.assertContains(res, _link('pasien:ibs_tiket'))
        self.assertContains(res, _link('pasien:ibs_daftar'))

    def test_predikat_sama_dengan_view_untuk_semua_akun(self):
        from pasien.services import navigasi_bedah
        akun = (self.staf_bedah, self.sp_an, self.sp_an_kepala, self.utd, self.utd_anak,
                self.asesor_ksm, self.admin_rs, self.super, self.perawat_jantung, self.nurse_b)
        for user in akun:
            with self.subTest(user=user.username):
                flag = navigasi_bedah.akses_navigasi(user)
                self.assertEqual(flag['pengingat'], kontrol_views.boleh_pengingat(user))
                self.assertEqual(flag['tiket'], any(ibs_tiket.boleh_melihat(user, j) for j in ibs_tiket.JENIS))
                self.assertEqual(flag['daftar'], ibs_tiket.boleh_daftar_ibs(user))

    def test_galat_apa_pun_menutup_semua_tautan(self):
        from pasien.services import navigasi_bedah
        with mock.patch.object(ibs_tiket, 'boleh_daftar_ibs', side_effect=RuntimeError('rusak')):
            self.assertEqual(navigasi_bedah.akses_navigasi(self.staf_bedah),
                             {'pengingat': False, 'tiket': False, 'daftar': False})
        self.assertEqual(navigasi_bedah.akses_navigasi(object()),
                         {'pengingat': False, 'tiket': False, 'daftar': False})

    def test_penghitung_kueri_tidak_bertambah_setelah_rantai_unit_termuat(self):
        from pasien.services import navigasi_bedah
        user = self.staf_bedah
        user.profile.get_allowed_patient_modules()
        with CaptureQueriesContext(connection) as ctx:
            navigasi_bedah.akses_navigasi(user)
        self.assertEqual(len(ctx), 0, [q['sql'] for q in ctx.captured_queries])


@override_settings(STORAGES=TEST_STORAGES, POLI_BEDAH_WORKFLOW_ENABLED=True)
class AlasanPenolakanTest(TiketBase):
    """W2: jawaban penolakan sampai ke dokter bedah."""

    def langkah9(self):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=9')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def test_panel_menampilkan_jawaban_tiket_ditolak_dengan_escape(self):
        jadwal = self.jadwal_tiket()
        ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an, 'DITOLAK', '<b>Jadwal penuh</b>')
        ibs_tiket.ubah_status(jadwal.permintaan_darah, self.utd, 'DITOLAK', 'Stok kosong')
        isi = self.langkah9()
        self.assertIn('konsul pra-anestesi: Ditolak', isi)
        self.assertIn('&lt;b&gt;Jadwal penuh&lt;/b&gt;', isi)
        self.assertNotIn('<b>Jadwal penuh</b>', isi)
        self.assertIn('Stok kosong', isi)

    def test_peringatan_daftar_periksa_hanya_untuk_ditolak(self):
        jadwal = self.jadwal_tiket()
        self.assertNotIn('data-poli-ibs-tiket-ditolak', self.langkah9())
        ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an, 'DIPROSES')
        self.assertNotIn('data-poli-ibs-tiket-ditolak', self.langkah9())
        ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an, 'DITOLAK', 'Hubungi lewat telepon')
        isi = self.langkah9()
        self.assertEqual(isi.count('data-poli-ibs-tiket-ditolak'), 1)
        self.assertIn('Hubungi lewat telepon', isi)

    def test_centang_manual_tetap_boleh(self):
        from pasien.services.ibs import simpan_daftar_periksa
        jadwal = self.jadwal_tiket()
        ibs_tiket.ubah_status(jadwal.konsul_anestesi, self.sp_an, 'DITOLAK', 'Jadwal penuh')
        simpan_daftar_periksa(jadwal, self.nurse_b, {'KONSUL_ANESTESI': True})
        jadwal.refresh_from_db()
        self.assertTrue(jadwal.daftar_periksa['KONSUL_ANESTESI'])


class BatalOrderTerjadwalTest(PrakontrolBase):
    """W3: order katalog terjadwal belum ditagih dan belum berhasil dapat dibatalkan DPJP."""

    ALASAN = 'Tanggal kontrol berubah'

    def batal(self, order, user=None):
        return consent_penunjang.batalkan_order_bedah(
            self.visit_b, order.pk, user or self.dpjp_b, self.ALASAN)

    def test_dpjp_membatalkan_order_katalog_terjadwal_tanpa_tagihan(self):
        from akreditasi.models import AuditLog
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        self.assertEqual((order.status, order.billing_item_id), ('DIPROSES', None))
        sebelum = AuditLog.objects.filter(model_name='OrderPenunjang').count()
        self.batal(order)
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')
        self.assertEqual(self.tagihan(), 0)
        self.assertEqual(AuditLog.objects.filter(model_name='OrderPenunjang').count(), sebelum + 1)

    def test_setelah_hasil_dicatat_ditolak(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        record_result(order.pk, self.analis, self.payload())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(7))
        with self.assertRaises(WorkflowConflict):
            self.batal(order)
        order.refresh_from_db()
        self.assertEqual(order.status, 'SELESAI')

    def test_hasil_tersimpan_tanpa_selesai_tetap_ditolak(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(hasil_pemeriksaan='Sebagian')
        with self.assertRaises(WorkflowConflict):
            self.batal(order)

    def test_katalog_diproses_tanpa_tanggal_rencana_tetap_ditolak(self):
        order = self.kirim_tgl(self.biasa, None)
        with self.assertRaises(WorkflowConflict) as ctx:
            self.batal(order)
        self.assertIn('terjadwal', str(ctx.exception))
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')

    def test_order_terjadwal_sudah_ditagih_ditolak(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(billing_item=self._tagihan_palsu(order))
        with self.assertRaises(WorkflowConflict):
            self.batal(order)

    def _tagihan_palsu(self, order):
        from pasien.services.penunjang_billing import charge_order
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=None)
        order.refresh_from_db()
        charge_order(order)
        order.refresh_from_db()
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(7))
        return order.billing_item

    def test_bukan_dpjp_ditolak(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        for user in (self.nurse_b, self.dokter_lain):
            with self.assertRaises(PermissionDenied):
                self.batal(order, user)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')

    def test_hilang_dari_antrean_layanan_dan_baris_terjadwal(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        self.assertIn(order.pk, service_orders(self.analis).values_list('pk', flat=True))
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(7))
        self.batal(order)
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(0))
        self.assertNotIn(order.pk, service_orders(self.analis).filter(
            status='DIPROSES').values_list('pk', flat=True))
        with self.assertRaises(WorkflowConflict):
            record_result(order.pk, self.analis, self.payload())
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=self.hari(7))
        kurang = kesiapan_klaim(self.visit_b, self.workflow(self.visit_b, 'RAJAL_BEDAH'))
        self.assertFalse([k for k in kurang if order.nama_pemeriksaan in k], kurang)

    def test_tombol_batal_tampil_untuk_order_terjadwal(self):
        order = self.kirim_tgl(self.biasa, self.hari(7).isoformat())
        baris = next(b for b in daftar_order(self.visit_b) if b['id'] == order.pk)
        self.assertTrue(baris['bisa_batal'])
        self.client.force_login(self.dpjp_b)
        isi = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=7').content.decode()
        self.assertIn(reverse('pasien:poli_penunjang_batal', args=[self.visit_b.pk, order.pk]), isi)
        konvensional = self.kirim_tgl(self.biasa, None)
        baris2 = next(b for b in daftar_order(self.visit_b) if b['id'] == konvensional.pk)
        self.assertFalse(baris2['bisa_batal'])


class InputBurukTest(TiketBase):
    """W4: tanggal mustahil dan tiket non-angka tidak menghasilkan 500."""

    def test_tanggal_mustahil_pada_dua_halaman_tetap_200(self):
        self.client.force_login(self.staf_bedah)
        for nama in (URL_PENGINGAT, 'pasien:ibs_daftar'):
            with self.subTest(nama):
                res = self.client.get(reverse(nama), {'tanggal': '2026-02-30'})
                self.assertEqual(res.status_code, 200)

    def test_kirim_pengingat_dengan_tanggal_mustahil_tidak_500(self):
        self.client.force_login(self.staf_bedah)
        with mock.patch(GATEWAY):
            res = self.client.post(reverse('pasien:pengingat_kontrol_kirim'), {'tanggal': '2026-02-30'})
        self.assertEqual(res.status_code, 302)

    def test_tiket_non_angka_404(self):
        self.client.force_login(self.sp_an)
        res = self.client.post(reverse('pasien:ibs_tiket'),
                               {'jenis': 'ANESTESI', 'status': 'DIPROSES', 'tiket': 'abc'})
        self.assertEqual(res.status_code, 404)


class KirimMassalCekUlangTest(PengingatBase):
    """W5: booking dibatalkan setelah daftar dibuat tidak dikirimi."""

    def test_booking_dibatalkan_sebelum_kirim_dilewati(self):
        booking = self.buat('P1')
        daftar = pengingat_kontrol.daftar_h1(self.unit_b, self.besok)
        self.assertEqual([b.pk for b in daftar], [booking.pk])
        BookingKontrol.objects.filter(pk=booking.pk).update(status='BATAL')
        with mock.patch(GATEWAY) as gateway:
            hasil = pengingat_kontrol.kirim_massal(daftar, self.staf)
        gateway.assert_not_called()
        self.assertEqual(inti(hasil), {'terkirim': 0, 'dilewati': 1, 'gagal': 0})


@override_settings(STORAGES=TEST_STORAGES)
class GaleatTanggalRencanaTest(PenunjangBedahFixture):
    """W6.1 sisi server: galat tanggal rencana membawa fields.tanggal_rencana."""

    def kirim(self, tanggal):
        item = ItemPenunjang.objects.get(kode='bedah-darah-lengkap')
        self.client.force_login(self.dpjp_b)
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit_b.pk]),
            data=json.dumps({'operation': 'order_batch', 'version': 0, 'request_id': str(uuid.uuid4()),
                             'fields': {'items': [{'item_id': item.pk, 'prioritas': 'RUTIN',
                                                   'indication': 'Pra-kontrol', 'tanggal_rencana': tanggal,
                                                   'preparation': {'specimen': 'darah'}}]}}),
            content_type='application/json')

    def test_tanggal_lampau_dan_lebih_dari_90_hari_membawa_pesan_per_isian(self):
        hari = timezone.localdate()
        for tanggal in ((hari - timedelta(days=1)).isoformat(), (hari + timedelta(days=91)).isoformat()):
            with self.subTest(tanggal):
                res = self.kirim(tanggal)
                self.assertEqual(res.status_code, 400)
                pesan = res.json()['fields']['tanggal_rencana']
                self.assertTrue(pesan and str(pesan[0]), pesan)
