"""Telaah dan penutupan catatan DRP Poli Bedah di antrean farmasi (K-84)."""
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import AuditLog
from pasien.models import AsuhanPpa, KunjunganPasien, PharmacyServiceGrant
from pasien.services import asuhan_ppa
from pasien.tests_bedah_asuhan_ppa import data_farmasi, data_perawat
from pasien.tests_bedah_langkah8_ui import Layar, Pohon
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class DrpTelaahFarmasiTest(Layar):
    def setUp(self):
        super().setUp()
        PharmacyServiceGrant.objects.create(user=self.farmasi_b, unit=self.unit_b)

    def catat(self, **isi):
        return self.simpan_asuhan('FARMASI', {'isi': {
            'masalah': 'Interaksi obat', 'penyebab': 'Dosis ganda',
            'rencana': 'Konfirmasi DPJP', **isi}})

    def post_telaah(self, pk, keputusan, catatan='', user=None, follow=False):
        self.client.force_login(user or self.farmasi_b)
        return self.client.post(
            reverse('pasien:drp_telaah', args=[pk]),
            {'keputusan': keputusan, 'catatan': catatan},
            follow=follow,
        )

    def test_menolak_non_farmasi_dan_tanpa_hak_unit_farmasi(self):
        baris = self.catat()
        self.assertEqual(self.post_telaah(baris.pk, 'SESUAI', user=self.nurse_b).status_code, 403)
        PharmacyServiceGrant.objects.all().delete()
        # Penolakan terjadi sebelum lookup objek agar ID tidak bocor.
        self.assertEqual(self.post_telaah(baris.pk, 'SESUAI').status_code, 403)
        self.assertEqual(self.post_telaah(999999, 'SESUAI').status_code, 403)

    def test_perlu_konfirmasi_wajib_catatan_minimal_5_karakter(self):
        baris = self.catat()
        res = self.post_telaah(baris.pk, 'PERLU_KONFIRMASI_DPJP', 'ok', follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'minimal 5 karakter')
        baris.refresh_from_db()
        self.assertEqual(baris.status, 'AKTIF')
        self.assertNotIn('telaah_farmasi', baris.isi)

    def test_perlu_konfirmasi_menyimpan_telaah_dan_bertahan_saat_disunting(self):
        self.farmasi_b.first_name = 'Apt Telaah'
        self.farmasi_b.save()
        baris = self.catat()
        res = self.post_telaah(
            baris.pk, 'PERLU_KONFIRMASI_DPJP', 'Mohon cek ulang dosis warfarin.', follow=True)
        self.assertEqual(res.status_code, 200)
        baris.refresh_from_db()
        self.assertEqual(baris.status, 'AKTIF')
        telaah = baris.isi['telaah_farmasi']
        self.assertEqual(telaah['keputusan'], 'PERLU_KONFIRMASI_DPJP')
        self.assertEqual(telaah['catatan'], 'Mohon cek ulang dosis warfarin.')
        self.assertEqual(telaah['oleh_id'], self.farmasi_b.pk)
        self.assertIn('Apt Telaah', telaah['oleh'])
        self.assertTrue(telaah['at'])

        bagian = Pohon(res.content.decode()).akar.satu('data-drp-bedah')
        self.assertIsNotNone(bagian)
        self.assertIn('Perlu konfirmasi DPJP', bagian.teks())
        self.assertIn('Mohon cek ulang dosis warfarin.', bagian.teks())

        # Suntingan ulang DRP di Langkah 8 tidak menghapus jejak telaah farmasi.
        baris = asuhan_ppa.simpan(
            self.visit_b, self.farmasi_b, 'FARMASI',
            {**data_farmasi(), 'isi': {
                'masalah': 'Interaksi obat', 'penyebab': 'Dosis ganda',
                'rencana': 'Turunkan dosis setelah konfirmasi'}},
            pk=baris.pk,
        )
        self.assertEqual(baris.isi['telaah_farmasi']['catatan'], 'Mohon cek ulang dosis warfarin.')

        label_rincian = dict(asuhan_ppa.rincian({
            'profesi': 'FARMASI', 'isi': baris.isi,
        }))
        self.assertIn('Telaah farmasi', label_rincian)
        self.assertIn('Mohon cek ulang dosis warfarin.', label_rincian['Telaah farmasi'])
        self.assertTrue(
            AuditLog.objects.filter(
                model_name='AsuhanPpa',
                detail__contains='TELAAH_DRP',
            ).exists()
        )

    def test_sesuai_menutup_drp_sebagai_teratasi(self):
        baris = self.catat()
        res = self.post_telaah(baris.pk, 'SESUAI', 'Sudah selaras resep.', follow=True)
        self.assertEqual(res.status_code, 200)
        baris.refresh_from_db()
        self.assertEqual(baris.status, 'TERATASI')
        self.assertEqual(baris.isi['telaah_farmasi']['keputusan'], 'SESUAI')
        self.assertNotIn('Masalah terkait obat (DRP) dari Poli Bedah', res.content.decode())
        self.assertTrue(
            AuditLog.objects.filter(
                model_name='AsuhanPpa',
                detail__contains='TELAAH_DRP',
            ).exists()
        )

    def test_menolak_keputusan_tidak_dikenal_dan_non_farmasi_dan_tertutup(self):
        baris = self.catat()
        res_bad = self.post_telaah(baris.pk, 'ASAL', 'Catatan cukup panjang.', follow=True)
        self.assertContains(res_bad, 'Pilih hasil telaah')

        # Tutup dulu, lalu coba tutup ulang.
        self.post_telaah(baris.pk, 'SESUAI')
        res_dup = self.post_telaah(baris.pk, 'SESUAI', follow=True)
        self.assertContains(res_dup, 'sudah teratasi')

        # Kunjungan batal ditolak.
        status_awal = self.visit_b.status
        batal = self.catat(masalah='Alergi obat')
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(status='BATAL')
        res_batal = self.post_telaah(batal.pk, 'SESUAI', follow=True)
        self.assertContains(res_batal, 'dibatalkan')

        # Catatan profesi lain (PERAWAT) menghasilkan 404.
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(status=status_awal)
        perawat = self.simpan_asuhan('PERAWAT', data_perawat())
        self.assertEqual(self.post_telaah(perawat.pk, 'SESUAI').status_code, 404)

        # Catatan yang sudah ditarik (active=False) menghasilkan 404.
        AsuhanPpa.objects.filter(pk=batal.pk).update(active=False)
        self.assertEqual(self.post_telaah(batal.pk, 'SESUAI').status_code, 404)
