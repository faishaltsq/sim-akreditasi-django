"""Telaah resep apoteker (K-132 / PKPO 5 & 6) tanpa migrasi."""
import uuid

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog, UnitKerja
from pasien.models import (
    KunjunganPasien, PharmacyServiceGrant, ResepElektronik,
)
from pasien.services.prescriptions import telaah_resep, transition_prescription
from pasien.services.resep_tagihan import ringkasan_resep
from pasien.tests_bedah_dokumen import DokumenBedahBase, teks
from pasien.tests_bedah_g2 import ResepBase
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class ResepTelaahFarmasiTest(ResepBase):
    def kirim(self):
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(skrining_alergi_status='TIDAK_ADA')
        pk = self.simpan()
        res = self.aksi('prescription_submit', {'prescription_id': pk, 'acknowledgements': []})
        self.assertEqual(res.status_code, 200, res.content)
        return ResepElektronik.objects.get(pk=pk)

    def post_telaah(self, pk, keputusan, catatan='', user=None, follow=False):
        self.client.force_login(user or self.apoteker_b)
        return self.client.post(
            reverse('pasien:resep_telaah', args=[pk]),
            {'keputusan': keputusan, 'catatan': catatan},
            follow=follow,
        )

    def test_menolak_non_apoteker_tanpa_hak_dan_beda_depo(self):
        rx = self.kirim()
        depo_ttk = UnitKerja.objects.create(code='DEPO-TTK-TELAAH', name='Depo TTK Uji')
        ttk = self._account('ttk_telaah_rx', 'TTK', depo_ttk)
        PharmacyServiceGrant.objects.create(user=ttk, unit=self.unit_b)
        # TTK dengan akses modul farmasi, perawat, dan ID fiktif ditolak 403 sebelum lookup objek.
        self.assertEqual(self.post_telaah(rx.pk, 'SESUAI', user=ttk).status_code, 403)
        self.assertEqual(self.post_telaah(rx.pk, 'SESUAI', user=self.nurse_b).status_code, 403)
        self.assertEqual(self.post_telaah(999999, 'SESUAI', user=ttk).status_code, 403)

        # Apoteker tanpa PharmacyServiceGrant ditolak 403 sebelum lookup.
        apt_lain = self._account('apt_tanpa_grant', 'APOTEKER', self.unit_b)
        self.assertEqual(self.post_telaah(rx.pk, 'SESUAI', user=apt_lain).status_code, 403)
        self.assertEqual(self.post_telaah(999999, 'SESUAI', user=apt_lain).status_code, 403)

        # Apoteker dengan grant di depo berbeda tetap ditolak 403 oleh layanan.
        depo_lain = UnitKerja.objects.create(code='DEPO-LAIN-TELAAH', name='Depo Lain Uji')
        PharmacyServiceGrant.objects.create(user=apt_lain, unit=depo_lain)
        self.assertEqual(self.post_telaah(rx.pk, 'SESUAI', user=apt_lain).status_code, 403)

    def test_validasi_keputusan_catatan_dan_status(self):
        rx = self.kirim()
        res_bad = self.post_telaah(rx.pk, 'ASAL', 'Catatan panjang.', follow=True)
        self.assertContains(res_bad, 'hasil telaah resep yang valid')

        res_pendek = self.post_telaah(rx.pk, 'PERLU_KONFIRMASI_DPJP', 'ok', follow=True)
        self.assertContains(res_pendek, 'minimal 5 karakter')

        res_panjang = self.post_telaah(rx.pk, 'SESUAI', 'x' * 251, follow=True)
        self.assertContains(res_panjang, 'maksimal 250 karakter')
        self.assertFalse(
            AuditLog.objects.filter(
                model_name='ResepElektronik', object_repr=rx.no_resep,
                detail__contains='telaah_resep',
            ).exists()
        )

        # DRAFT ditolak.
        draft_pk = self.simpan()
        with self.assertRaises(ValueError):
            telaah_resep(self.apoteker_b, draft_pk, 'SESUAI', 'Sudah cek.')

        # SELESAI dan BATAL ditolak.
        transition_prescription(self.apoteker_b, rx.pk, 'dispensing', rx.version, str(uuid.uuid4()))
        rx.refresh_from_db()
        transition_prescription(self.apoteker_b, rx.pk, 'selesai', rx.version, str(uuid.uuid4()))
        with self.assertRaises(ValueError):
            telaah_resep(self.apoteker_b, rx.pk, 'SESUAI', 'Terlambat.')

        rx_batal = self.kirim()
        transition_prescription(self.apoteker_b, rx_batal.pk, 'batal', rx_batal.version,
                                str(uuid.uuid4()), 'Batal uji telaah.')
        with self.assertRaises(ValueError):
            telaah_resep(self.apoteker_b, rx_batal.pk, 'SESUAI', 'Sudah batal.')

    def test_telaah_tidak_mengubah_versi_dan_tampil_di_poli_serta_antrean(self):
        self.apoteker_b.first_name = 'Apt Telaah RX'
        self.apoteker_b.save()
        rx = self.kirim()
        versi_awal = rx.version

        # Telaah pertama: perlu konfirmasi DPJP, lalu disusuli telaah akhir sesuai.
        res1 = self.post_telaah(
            rx.pk, 'PERLU_KONFIRMASI_DPJP', 'Cek interaksi dengan antikoagulan.', follow=True)
        self.assertEqual(res1.status_code, 200)
        rx.refresh_from_db()
        self.assertEqual((rx.status, rx.version), ('DIKIRIM', versi_awal))
        self.assertEqual(rx.catatan_apoteker, 'Cek interaksi dengan antikoagulan.')
        self.assertContains(res1, 'Jejak Waktu Resep (PKPO 5 &amp; 6)')
        self.assertContains(res1, 'Perlu konfirmasi DPJP')
        self.assertContains(res1, 'data-resep-telaah-form')

        res2 = self.post_telaah(rx.pk, 'SESUAI', 'Sudah dikonfirmasi DPJP.', follow=True)
        self.assertEqual(res2.status_code, 200)
        rx.refresh_from_db()
        self.assertEqual((rx.status, rx.version), ('DIKIRIM', versi_awal))
        self.assertContains(res2, 'Sesuai')
        self.assertContains(res2, 'Sudah dikonfirmasi DPJP.')

        # Versi tidak berubah sehingga transisi dispensing dan selesai tetap berhasil.
        transition_prescription(self.apoteker_b, rx.pk, 'dispensing', versi_awal, str(uuid.uuid4()))
        rx.refresh_from_db()
        transition_prescription(self.apoteker_b, rx.pk, 'selesai', rx.version, str(uuid.uuid4()))

        log = AuditLog.objects.filter(
            model_name='ResepElektronik', object_repr=rx.no_resep,
            detail__contains='telaah_resep',
        ).order_by('-pk').first()
        self.assertIsNotNone(log)
        waktu = f'{timezone.localtime(log.timestamp):%d/%m/%Y %H:%M}'

        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertIn(f'telaah apoteker {waktu} (Sesuai)', isi)
        self.assertNotIn('telaah resep belum tercatat', isi)

        # Form telaah tidak muncul bagi TTK (termasuk di status aktif) maupun pada resep selesai.
        depo_ttk = UnitKerja.objects.create(code='DEPO-LIHAT-TTK', name='Depo Lihat TTK Uji')
        ttk = self._account('ttk_lihat_rx', 'TTK', depo_ttk)
        PharmacyServiceGrant.objects.create(user=ttk, unit=self.unit_b)
        rx_aktif = self.kirim()
        self.client.force_login(ttk)
        antrean_ttk = self.client.get(reverse('pasien:farmasi_antrean') + '?status=DIKIRIM')
        self.assertEqual(antrean_ttk.status_code, 200)
        self.assertContains(antrean_ttk, rx_aktif.no_resep)
        self.assertNotContains(antrean_ttk, 'data-resep-telaah-form')

        self.client.force_login(self.apoteker_b)
        antrean_selesai = self.client.get(reverse('pasien:farmasi_antrean') + '?status=SELESAI')
        self.assertEqual(antrean_selesai.status_code, 200)
        self.assertContains(antrean_selesai, rx.no_resep)
        self.assertNotContains(antrean_selesai, 'data-resep-telaah-form')

    def test_ringkasan_jantung_tidak_membaca_auditlog(self):
        ResepElektronik.objects.create(
            no_resep='RX-JTG-TELAAH', kunjungan=self.visit, dokter_peresep=self.dpjp_user,
            status='DIKIRIM', jenis_resep='RAWAT_JALAN')
        with CaptureQueriesContext(connection) as tangkap:
            ringkasan = ringkasan_resep(self.visit, penerimaan=False)
        self.assertEqual(len(ringkasan), 1)
        self.assertIsNone(ringkasan[0]['waktu_telaah_apoteker'])
        self.assertFalse(any('akreditasi_auditlog' in q['sql'] for q in tangkap.captured_queries))


@override_settings(STORAGES=TEST_STORAGES)
class RmLengkapResepJejakTest(DokumenBedahBase):
    def test_rm_lengkap_memuat_jejak_waktu_resep_dan_mengabaikan_draft(self):
        self.isi_langkah_1_sampai_9()
        ResepElektronik.objects.create(
            no_resep='RX-DRAFT-RM', kunjungan=self.visit_b, dokter_peresep=self.dpjp_b,
            status='DRAFT', jenis_resep='RAWAT_JALAN')
        rx = ResepElektronik.objects.create(
            no_resep='RX-KIRIM-RM', kunjungan=self.visit_b, dokter_peresep=self.dpjp_b,
            status='DIKIRIM', jenis_resep='RAWAT_JALAN', serving_unit=self.unit_b)
        apt = self._account('apt_rm_jejak', 'APOTEKER', self.unit_b)
        AuditLog.objects.create(
            user=apt, aksi='UPDATE', model_name='ResepElektronik',
            object_repr=rx.no_resep,
            detail='{"action": "telaah_resep", "keputusan": "SESUAI", "catatan": "OK"}')
        isi = ' '.join(teks(self.client.get(reverse('pasien:bedah_rm_lengkap_pdf',
                                                    args=[self.visit_b.pk])).content).split())
        self.assertIn('Jejak Waktu Resep Elektronik (PKPO 5 & 6)', isi)
        self.assertIn('RX-KIRIM-RM', isi)
        self.assertIn('Sesuai', isi)
        self.assertIn('Diterima: -', isi)
        self.assertIn('Serah terima: -', isi)
        self.assertNotIn('RX-DRAFT-RM', isi)
        self.assertNotIn('None', isi)
