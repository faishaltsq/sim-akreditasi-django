"""Task 3.4: seed idempoten draf SPO poli Bedah (tiga kelompok SPO, status DRAFT)."""
import io
import tempfile

from django.core.management import call_command
from django.test import TestCase, override_settings

from akreditasi.models import EvidenceFile

NAMA_BERKAS = {
    'SPO Alur Pasien dan Asuhan Klinis Poli Bedah.pdf',
    'SPO Tindakan Bedah Minor dan Keselamatan Pasien Poli Bedah.pdf',
    'SPO PPI, Alat Kesehatan, Logistik dan Kondisi Darurat Poli Bedah.pdf',
}


def teks_pdf(ef):
    from pypdf import PdfReader
    with ef.file.open('rb') as fh:
        data = fh.read()
    return '\n'.join((p.extract_text() or '') for p in PdfReader(io.BytesIO(data)).pages)


def spo_qs():
    return EvidenceFile.objects.filter(file_name__in=NAMA_BERKAS)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class SeedDrafSpoBedahTest(TestCase):
    def seed(self):
        out = io.StringIO()
        call_command('seed_draf_spo_poli_bedah', stdout=out)
        return out.getvalue()

    def test_tiga_draf_spo_dibuat_kelompok_sop_status_draft(self):
        self.seed()
        qs = spo_qs()
        self.assertEqual(qs.count(), 3)
        self.assertEqual({f.file_name for f in qs}, NAMA_BERKAS)
        for f in qs:
            self.assertEqual(f.kelompok, 'SOP')
            self.assertIsNone(f.requirement)
            self.assertEqual(f.status, 'DRAFT')

    def test_teks_pdf_memuat_kalimat_docx_persis(self):
        self.seed()
        ef = EvidenceFile.objects.get(file_name='SPO Alur Pasien dan Asuhan Klinis Poli Bedah.pdf')
        teks = ' '.join(teks_pdf(ef).split())
        self.assertIn(
            'Penerimaan dan pemanggilan pasien sesuai nomor antrean serta verifikasi identitas pasien.',
            teks)
        self.assertIn('Alur Pasien & Asuhan Klinis', teks)

    def test_idempoten_dilewati_bukan_ditimpa(self):
        self.seed()
        pk_awal = sorted(spo_qs().values_list('pk', flat=True))
        keluaran = self.seed()
        self.assertEqual(spo_qs().count(), 3)
        self.assertEqual(sorted(spo_qs().values_list('pk', flat=True)), pk_awal)
        self.assertIn('dilewati', keluaran)

    def test_nomor_dokumen_kosong_dan_perlu_konfirmasi(self):
        self.seed()
        for f in spo_qs():
            self.assertEqual(f.nomor_dokumen, '')
            self.assertEqual(f.status_metadata, 'PERLU_KONFIRMASI')

    def test_seed_regulasi_lama_tetap_berfungsi(self):
        call_command('seed_draf_regulasi_bedah', stdout=io.StringIO())
        self.assertEqual(EvidenceFile.objects.exclude(kelompok='').count(), 6)
        self.assertEqual(spo_qs().count(), 0)
