"""Pengujian perbaikan UX & alur Langkah 7 Poli Bedah (masukan 2027-01-02)."""
from django.test import override_settings
from django.urls import reverse

from klinis.models import AturanEpAsesmen, ItemPenunjang, TarifPenunjang
from pasien.models import DiagnosisKunjungan, OrderPenunjang, UsulanOrderPenunjang
from pasien.tests_bedah_penunjang_ui import PenunjangBedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class BedahStep7UxTest(PenunjangBedahFixture):
    def test_step7_bedah_drawer_tertutup_footer_bawah_dan_label_klinis(self):
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn('pj-shell--bedah-s7', html)
        self.assertIn('<details class="pj-panel-drawer">', html)
        self.assertIn('Lab Satuan (Lapis 1)', html)
        self.assertIn('Paket &amp; Radiologi (Lapis 1 + 2)', html)
        self.assertIn('Mode Otorisasi (DPJP)', html)
        self.assertIn('href="?step=4"', html)
        self.assertIn('Berat badan kunjungan ini belum dicatat', html)
        self.assertIn('form="poli-step-form"', html)
        self.assertLess(html.index('data-poli-layer-penunjang'), html.index('data-poli-step7-footer'))
        self.assertIn('Draf Keranjang (Belum Dikirim)', html)
        self.assertIn('data-poli-cart-count', html)
        self.assertIn('Belum ada order yang dikirim atau tervalidasi.', html)

        # Jantung tetap terbuka panel kanannya dan tidak memakai footer/label Bedah Step 7.
        html_j = self.buka(self.dpjp_user, self.visit).content.decode()
        self.assertIn('<details class="pj-panel-drawer" open>', html_j)
        self.assertNotIn('pj-shell--bedah-s7', html_j)
        self.assertNotIn('data-poli-step7-footer', html_j)

    def test_perawat_melihat_mode_usulan_dan_dialog_konfirmasi(self):
        html = self.buka(self.nurse_b, self.visit_b).content.decode()
        self.assertIn('Mode Usulan (Perawat)', html)
        self.assertIn('data-poli-usulan-dialog', html)
        self.assertIn('Konfirmasi &amp; Kirim Usulan', html)

    def test_pencarian_cepat_katalog_dibatasi_poli_dan_memuat_estimasi(self):
        self.client.force_login(self.dpjp_b)
        url = reverse('pasien:poli_penunjang_katalog', args=[self.visit_b.pk])
        pendek = self.client.get(url, {'q': 'a'}).json()
        self.assertEqual(pendek['results'], [])

        hasil = self.client.get(url, {'q': 'Darah Lengkap'}).json()
        self.assertTrue(hasil['leaf'])
        self.assertTrue(hasil['results'])
        self.assertTrue(all(r['kode'].startswith('bedah-') for r in hasil['results']))
        self.assertIn('estimasi', hasil['results'][0])
        self.assertEqual(hasil['results'][0]['lapis'], 1)

        rad = self.client.get(url, {'q': 'Rontgen Thorax'}).json()
        self.assertTrue(rad['results'])
        self.assertEqual(rad['results'][0]['lapis'], 2)

    def test_brosur_draf_menampilkan_penanda_belum_order(self):
        item = ItemPenunjang.objects.filter(kode__startswith='bedah-', active=True).first()
        self.client.force_login(self.dpjp_b)
        url = reverse('pasien:poli_brosur_penunjang', args=[self.visit_b.pk])
        res_draf = self.client.get(url, {'item': item.pk, 'draf': '1'})
        self.assertEqual(res_draf.status_code, 200)
        self.assertContains(res_draf, 'data-brosur-draf')

        res_resmi = self.client.get(url, {'item': item.pk})
        self.assertEqual(res_resmi.status_code, 200)
        self.assertNotContains(res_resmi, 'data-brosur-draf')

    def test_tabel_order_memuat_spesimen_pengusul_dpjp_dan_peringatan_tarif(self):
        item = ItemPenunjang.objects.filter(kode__startswith='bedah-', jenis_order='LAB', active=True).first()
        TarifPenunjang.objects.filter(item=item).delete()
        order = OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan=item.nama,
            catalogue_item=item, preparation={'specimen': 'Darah EDTA'},
            status='DIPROSES', ordered_by=self.dpjp_b,
        )
        UsulanOrderPenunjang.objects.create(
            kunjungan=self.visit_b, item=item, prioritas='RUTIN',
            indikasi='Cek pra-op', status='DISETUJUI',
            diusulkan_oleh=self.nurse_b, diputus_oleh=self.dpjp_b, order=order,
        )
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        for teks in ('Darah EDTA', f'Usul: {self.nurse_b.username}', f'DPJP: {self.dpjp_b.username}',
                     'pj-tarif-warn', 'Tarif belum ditetapkan', '<th>Aksi</th>'):
            self.assertIn(teks, html)

    def test_indikasi_awal_dan_badge_starkes_dari_data_aktif(self):
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, kode='K40.9', nama='Hernia inguinalis',
            mode='MASTER', is_primary=True, active=True, updated_by=self.dpjp_b,
        )
        AturanEpAsesmen.objects.create(
            layanan='RAJAL_BEDAH', sub_standard='PP 1.1', label='Pengkajian awal',
            sumber_data='Langkah 3-7', dokumen_bukti='RM', wajib=True,
        )
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn('data-poli-indikasi-awal="K40.9 Hernia inguinalis"', html)
        self.assertIn('STARKES PP 1.1', html)
