"""Task 1.4: laporan tindakan bedah minor (PDF) sebagai bukti bab PAB."""
import re
from datetime import date, datetime, timezone as dt_tz
from decimal import Decimal

from django.urls import reverse

from akreditasi.models import RumahSakitProfile
from pasien.models import IgdAssessmentWorkflow
from pasien.services import bedah_dokumen, tindakan_poli
from pasien.tests_bedah_dokumen import teks
from pasien.tests_tindakan_poli_master import TindakanBase

INVASIF = dict(master_kode='insisi-drainase-abses', kode_icd9='86.04')
EKSISI = dict(master_kode='eksisi-tumor-jinak', kode_icd9='83.39')


class LaporanTindakanTest(TindakanBase):
    def setUp(self):
        super().setUp()
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS Contoh Uji Laporan', alamat='Jl. Contoh', kota='Kota Uji',
                                         telepon='021-000')
        self.client.force_login(self.dpjp_b)

    def url(self, tindakan, visit=None):
        return reverse('pasien:bedah_laporan_tindakan_pdf', args=[(visit or self.visit_b).pk, tindakan.pk])

    def test_pdf_memuat_semua_isian_spec(self):
        t = self.catat(**INVASIF)
        res = self.client.get(self.url(t))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        isi = teks(res.content)
        for butir in ('86.04', 'Benar Pasien', 'Benar Tindakan', 'Benar Sisi', 'Kesiapan Alat', 'Pelaksana',
                      self.visit_b.pasien.nama_lengkap, 'Regio antebrakhii', 'Kanan'):
            self.assertIn(butir, isi)

    def test_isian_kosong_bertuliskan_tidak_dicatat(self):
        t = self.catat(regio='', catatan='', sisi='')
        isi = teks(self.client.get(self.url(t)).content)
        self.assertIn('Tidak dicatat', isi)

    def test_pesanan_pa_dan_bmhp_tampil_bila_ada(self):
        self.isi_stok('kassa', '10')
        t = self.catat(kirim_pa=True, catatan='Catatan laporan uji.',
                       bmhp=[{'produk_id': self.produk('kassa').pk, 'jumlah': '3'}], **EKSISI)
        isi = teks(self.client.get(self.url(t)).content)
        self.assertIn('Kassa steril', isi)
        self.assertIn('Catatan laporan uji.', isi)
        self.assertIn(t.pesanan_pa.get_status_display(), isi)
        self.assertIn(t.pesanan_pa.catalogue_item.nama, isi)

    def test_tanpa_pesanan_pa_dan_bmhp_tertulis_tidak_ada(self):
        t = self.catat()
        isi = teks(self.client.get(self.url(t)).content)
        self.assertNotIn('Kassa steril', isi)
        self.assertIn('Tidak ada', isi)

    def test_tindakan_kunjungan_lain_404(self):
        t = self.catat()
        lain = self.pasien_lain('QA-LAP-LAIN')
        res = self.client.get(reverse('pasien:bedah_laporan_tindakan_pdf', args=[lain.pk, t.pk]))
        self.assertEqual(res.status_code, 404)

    def test_kunjungan_jantung_ditolak(self):
        t = self.catat()
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:bedah_laporan_tindakan_pdf', args=[self.visit.pk, t.pk]))
        self.assertEqual(res.status_code, 404)

    def test_tanpa_login_dialihkan(self):
        t = self.catat()
        self.client.logout()
        self.assertEqual(self.client.get(self.url(t)).status_code, 302)

    def test_terindeks_ke_bab_pab_hanya_bila_ada_tindakan(self):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        self.assertNotIn('Laporan Tindakan Bedah Minor',
                         bedah_dokumen.dokumen_bukti_bab(self.visit_b, wf).get('PAB', []))
        self.catat()
        self.assertIn('Laporan Tindakan Bedah Minor', bedah_dokumen.dokumen_bukti_bab(self.visit_b, wf)['PAB'])

    def test_registri_tambahan_tidak_mengubah_tujuh_dokumen(self):
        self.assertEqual(len(bedah_dokumen.DOKUMEN_BEDAH), 7)
        self.assertEqual(bedah_dokumen.DOKUMEN_TAMBAHAN[0]['kode'], 'LAPORAN_TINDAKAN')
        self.assertEqual(bedah_dokumen.DOKUMEN_TAMBAHAN[0]['bab'], ('PAB',))

    def test_tautan_laporan_ada_di_panel_tindakan(self):
        t = self.catat()
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9})
        self.assertContains(res, self.url(t))


class JamWibTest(TindakanBase):
    def setUp(self):
        super().setUp()
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS Contoh Uji Jam', alamat='Jl. Contoh', kota='Kota Uji',
                                         telepon='021-000')
        self.client.force_login(self.dpjp_b)

    def test_pdf_mencetak_jam_wib_bukan_utc(self):
        t = self.catat(**INVASIF)
        utc = datetime(2026, 12, 12, 2, 49, tzinfo=dt_tz.utc)
        type(t).objects.filter(pk=t.pk).update(created_at=utc, timeout_at=utc)
        res = self.client.get(reverse('pasien:bedah_laporan_tindakan_pdf', args=[self.visit_b.pk, t.pk]))
        isi = teks(res.content)
        self.assertIn('12/12/2026 09:49', isi)
        self.assertNotIn('02:49', isi)

    def test_tgl_aware_utc_menjadi_jam_lokal(self):
        self.assertEqual(bedah_dokumen._tgl(datetime(2026, 12, 12, 2, 49, tzinfo=dt_tz.utc), '%H:%M'), '09:49')

    def test_tgl_date_tidak_berubah(self):
        self.assertEqual(bedah_dokumen._tgl(date(2026, 12, 12)), '12/12/2026')

    def test_tgl_naive_tidak_error(self):
        self.assertEqual(bedah_dokumen._tgl(datetime(2026, 12, 12, 2, 49), '%H:%M'), '02:49')


class TabelTindakanBergulirTest(TindakanBase):
    def test_tabel_tindakan_di_dalam_pembungkus_gulir(self):
        self.catat(**INVASIF)
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9})
        self.assertRegex(res.content.decode(),
                         r'(?s)<div class="[^"]*\bpj-table-scroll\b[^"]*">\s*<table[^>]*data-poli-tindakan-daftar')


class LaporanTindakanEscapeTest(TindakanBase):
    def test_nama_pasien_dan_produk_bmhp_di_escape(self):
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS Uji & Escape', alamat='Jl. <Uji>', kota='Kota', telepon='021')
        self.client.force_login(self.dpjp_b)
        pasien = self.visit_b.pasien
        pasien.nama_lengkap = 'Ani & <Budi>'
        pasien.save()
        self.isi_stok('kassa', '10')
        produk = self.produk('kassa')
        produk.nama = 'Kasa & Plester <10cm>'
        produk.save()
        t = self.catat(kirim_pa=True, catatan='Luka <dalam> & bersih',
                       bmhp=[{'produk_id': produk.pk, 'jumlah': '3'}], **EKSISI)
        res = self.client.get(reverse('pasien:bedah_laporan_tindakan_pdf', args=[self.visit_b.pk, t.pk]))
        self.assertEqual(res.status_code, 200)
        isi = teks(res.content)
        for kata in ('Ani & <Budi>', 'Kasa & Plester <10cm>', 'Luka <dalam> & bersih', 'RS Uji & Escape'):
            self.assertIn(kata, isi)
        self.assertNotIn('&amp;', isi)
