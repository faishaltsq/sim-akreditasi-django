"""Task 22: bukti edukasi bertanda tangan (dua tanda tangan, tersimpan terbatas)."""
import json
from io import BytesIO

from django.test import override_settings
from django.urls import reverse
from pypdf import PdfReader

from pasien.models import BuktiEdukasi, LampiranAsesmen
from pasien.pdf_utils import generate_edukasi_kardio_pdf
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_poli_langkah9_f6 import PNG_DATA_URL, Langkah9Fixture
from pasien.tests_poli_workflow import TEST_STORAGES


def _png_bytes(warna=(0, 0, 0)):
    import base64
    from PIL import Image
    if warna == (0, 0, 0):
        return base64.b64decode(PNG_DATA_URL.split(',', 1)[1])
    keluar = BytesIO()
    Image.new('RGB', (8, 8), warna).save(keluar, format='PNG')
    return keluar.getvalue()


def _teks(data):
    return '\n'.join(h.extract_text() or '' for h in PdfReader(BytesIO(data)).pages)


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class BuktiEdukasiBertandaTanganTest(Langkah9Fixture):
    def setUp(self):
        workflow = self.ensure_workflow()
        save_step(self.visit.pk, self.doctor, 9,
                  {'edukasi': self._kode_edukasi(),
                   'edukasi_penerima': 'Ibu Pasien'},
                  workflow.version, service_line='RAJAL_JANTUNG')

    def _kode_edukasi(self):
        from pasien.workflow_schemas import EDUKASI_KARDIO_CHOICES
        return list(EDUKASI_KARDIO_CHOICES[:2])

    def _ekspor(self, penerima=PNG_DATA_URL, edukator=PNG_DATA_URL, user=None):
        self.client.force_login(user or self.doctor)
        return self.client.post(
            reverse('pasien:poli_edukasi_ekspor', args=[self.visit.pk]),
            data=json.dumps({'ttd_penerima': penerima, 'ttd_edukator': edukator}),
            content_type='application/json')

    def test_pdf_memuat_dua_tanda_tangan(self):
        pdf = generate_edukasi_kardio_pdf(
            self.visit.pk, ttd_penerima=_png_bytes(), ttd_edukator=_png_bytes((200, 30, 30)))
        gambar = sum(len(halaman.images) for halaman in PdfReader(BytesIO(pdf)).pages)
        self.assertGreaterEqual(gambar, 2)
        self.assertIn('memuat tanda tangan elektronik', _teks(pdf))
        self.assertNotIn('BELUM LENGKAP', _teks(pdf))

    def test_tanpa_tanda_tangan_dinyatakan_belum_lengkap(self):
        pdf = generate_edukasi_kardio_pdf(self.visit.pk)
        self.assertIn('BELUM LENGKAP', _teks(pdf))
        sebagian = generate_edukasi_kardio_pdf(self.visit.pk, ttd_penerima=_png_bytes())
        self.assertIn('BELUM LENGKAP', _teks(sebagian))

    def test_tersimpan_di_bukti_ke(self):
        tanggapan = self._ekspor()
        self.assertEqual(tanggapan.status_code, 200, tanggapan.content)
        data = tanggapan.json()
        bukti = BuktiEdukasi.objects.get()
        self.assertEqual(bukti.lampiran_id, data['lampiran_id'])
        self.assertEqual(bukti.kunjungan, self.visit)
        self.assertEqual(len(bukti.ttd_penerima_hash), 64)
        lampiran = LampiranAsesmen.objects.get(pk=data['lampiran_id'])
        self.assertEqual(lampiran.kunjungan, self.visit)
        self.assertTrue(lampiran.nama_asli.startswith('Bukti_Edukasi_'))
        # Hanya akun dengan hak episode yang dapat mengunduhnya.
        unduh = self.client.get(data['url'])
        self.assertEqual(unduh.status_code, 200)
        self.assertTrue(unduh.content.startswith(b'%PDF'))
        self.client.logout()
        self.assertNotEqual(self.client.get(data['url']).status_code, 200)

    def test_rujukan_ditulis_ke_korelasi_ep_ke_bila_ada(self):
        from akreditasi.models import Category, StandardItem
        from pasien.models import KorelasiEpAsesmen
        kategori = Category.objects.filter(code='KE').first()
        if kategori is None:
            self.skipTest('Kategori KE tidak ada pada data uji.')
        item = StandardItem.objects.filter(category=kategori).first()
        if item is None:
            self.skipTest('Butir KE tidak ada pada data uji.')
        baris = KorelasiEpAsesmen.objects.create(kunjungan=self.visit, standard_item=item)
        self._ekspor()
        baris.refresh_from_db()
        self.assertIn('Bukti edukasi bertanda tangan: lampiran #', baris.catatan)
        self.assertEqual(baris.status, 'BELUM')

    def test_tanda_tangan_tidak_sah_ditolak(self):
        for rusak in ('', None, 'bukan data url', 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
                      'data:image/png;base64,AAAA'):
            with self.subTest(rusak=rusak):
                tanggapan = self._ekspor(penerima=rusak)
                self.assertEqual(tanggapan.status_code, 400)
        self.assertEqual(self._ekspor(edukator='xyz').status_code, 400)
        self.assertFalse(BuktiEdukasi.objects.exists())
        self.assertFalse(LampiranAsesmen.objects.exists())

    def test_tanpa_materi_edukasi_ditolak(self):
        workflow = self.ensure_workflow()
        save_step(self.visit.pk, self.doctor, 9, {'edukasi': []}, workflow.version,
                  service_line='RAJAL_JANTUNG')
        self.assertEqual(self._ekspor().status_code, 400)

    def test_edukator_di_dokumen_adalah_akun_penanda_tangan(self):
        tanggapan = self._ekspor(user=self.nurse)
        self.assertEqual(tanggapan.status_code, 200, tanggapan.content)
        bukti = BuktiEdukasi.objects.get()
        self.assertEqual(bukti.edukator, self.nurse)

    def test_peran_tanpa_hak_isi_langkah9_tidak_boleh_mengekspor(self):
        from django.contrib.auth.models import User
        pembaca = User.objects.get(username='qa9-admin')
        tanggapan = self._ekspor(user=pembaca)
        self.assertIn(tanggapan.status_code, (403, 404))
        self.assertFalse(BuktiEdukasi.objects.exists())

    def test_halaman_memuat_dua_kanvas_dan_tombol_ekspor(self):
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(tanggapan, 'data-ttd-kanvas="penerima"')
        self.assertContains(tanggapan, 'data-ttd-kanvas="edukator"')
        self.assertContains(tanggapan, 'Ekspor PDF Bukti Edukasi')
