"""Task 7.3: seed idempoten draf regulasi Bedah (status DRAFT, placeholder dipertahankan)."""
import io
import tempfile

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import UserProfile
from akreditasi.models import EvidenceFile

PERKIRAAN = {
    'Pedoman Pelayanan dan Pengorganisasian Unit Rawat Jalan (DRAF).pdf': 'PEDOMAN',
    'Kebijakan Pelayanan Rawat Jalan dan Bedah (DRAF).pdf': 'REGULASI',
    'SK Direktur Penetapan Unit Rawat Jalan dan Poliklinik Spesialis Bedah (DRAF).pdf': 'REGULASI',
    'Uraian Tugas dan Kualifikasi SDM Unit Rawat Jalan (DRAF).pdf': 'PEDOMAN',
    'SOP Alur Rujukan Cito ke IGD (DRAF).pdf': 'SOP',
    'Triase Red Flags Bedah (DRAF).pdf': 'PEDOMAN',
}


def teks_semua_halaman(ef):
    import pdfplumber
    with ef.file.open('rb') as fh:
        data = fh.read()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return '\n'.join((p.extract_text() or '') for p in pdf.pages)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class SeedDrafRegulasiBedahTest(TestCase):
    def seed(self):
        out = io.StringIO()
        call_command('seed_draf_regulasi_bedah', stdout=out)
        return out.getvalue()

    def test_memuat_enam_dokumen_dengan_kelompok_yang_benar(self):
        self.seed()
        qs = EvidenceFile.objects.exclude(kelompok='')
        self.assertEqual(qs.count(), 6)
        self.assertEqual({f.file_name: f.kelompok for f in qs}, PERKIRAAN)
        for f in qs:
            self.assertIsNone(f.requirement)

    def test_idempoten(self):
        self.seed()
        keluaran = self.seed()
        self.assertEqual(EvidenceFile.objects.exclude(kelompok='').count(), 6)
        self.assertIn('dilewati', keluaran)

    def test_semua_berstatus_draf_tanpa_nomor_dan_tidak_ada_yang_final(self):
        self.seed()
        for f in EvidenceFile.objects.exclude(kelompok=''):
            self.assertEqual(f.status, 'DRAFT')
            self.assertEqual(f.nomor_dokumen, '')
            self.assertIsNone(f.berlaku_sampai)
            self.assertEqual(f.status_metadata, 'PERLU_KONFIRMASI')
        self.assertFalse(EvidenceFile.objects.exclude(kelompok='').exclude(status='DRAFT').exists())
        self.assertFalse(EvidenceFile.objects.filter(status_metadata='DIKONFIRMASI').exists())

    def test_seed_tidak_menimpa_dokumen_yang_sudah_disunting(self):
        self.seed()
        f = EvidenceFile.objects.get(file_name__startswith='Triase Red Flags')
        f.nomor_dokumen = '001/XII/2026'
        f.status_metadata = 'DIKONFIRMASI'
        f.save()
        self.seed()
        f.refresh_from_db()
        self.assertEqual(f.nomor_dokumen, '001/XII/2026')
        self.assertEqual(EvidenceFile.objects.filter(file_name__startswith='Triase').count(), 1)

    def test_placeholder_dipertahankan_dan_ditandai_draf(self):
        self.seed()
        pedoman = EvidenceFile.objects.get(file_name__startswith='Pedoman Pelayanan')
        teks = teks_semua_halaman(pedoman)
        self.assertIn('[Nomor Telepon]', teks)
        self.assertIn('DRAF', teks)
        sk = EvidenceFile.objects.get(file_name__startswith='SK Direktur')
        self.assertIn('[NAMA RUMAH SAKIT / KLINIK]', teks_semua_halaman(sk))

    def test_isi_acuan_mengikuti_docx(self):
        self.seed()
        triase = teks_semua_halaman(EvidenceFile.objects.get(file_name__startswith='Triase'))
        self.assertIn('Hemodinamik', triase)
        self.assertIn('Perdarahan aktif', triase)
        cito = teks_semua_halaman(EvidenceFile.objects.get(file_name__startswith='SOP Alur Rujukan Cito'))
        self.assertIn('SBAR', cito)
        self.assertIn('Pencatatan', cito)

    def test_dokumen_seed_dapat_diunduh_pengguna_berprofil(self):
        self.seed()
        user = User.objects.create_user('seed_staf', 's@rs.id', 'pass123')
        UserProfile.objects.get_or_create(user=user)[0].save()
        c = Client()
        c.force_login(user)
        f = EvidenceFile.objects.get(file_name__startswith='Triase')
        r = c.get(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]), {'inline': '1'})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b''.join(r.streaming_content).startswith(b'%PDF'))

    def test_tidak_membuat_tautan_ep_otomatis(self):
        self.seed()
        self.assertFalse(EvidenceFile.objects.exclude(induk=None).exists())
