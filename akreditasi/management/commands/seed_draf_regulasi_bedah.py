"""Seed idempoten draf regulasi Poli Bedah (Pusat Berkas, Fase 7).

Isi diambil dari dokumen Modul RME Poli Spesialis Bedah v2.3 (bagian Dokumen
Regulasi Acuan) lewat ``fixtures/draf_regulasi_bedah.json``. Semua berkas
berstatus DRAFT, placeholder seperti ``[Nomor Telepon]`` dipertahankan, dan
nomor dokumen tidak diisi. Dokumen yang sudah ada (nama dan kelompok sama)
dilewati, bukan ditimpa.
"""
import io
import json
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from xml.sax.saxutils import escape

from akreditasi.models import EvidenceFile

FIXTURE = Path(settings.BASE_DIR) / 'fixtures' / 'draf_regulasi_bedah.json'
CATATAN = ('DRAF dari dokumen Modul RME Poli Spesialis Bedah v2.3. Belum disahkan, '
           'bukan dokumen final, dan belum bernomor.')


def _daftarkan_font():
    """Vera (bawaan reportlab) memuat ≥ ≤ ° µ ±; Helvetica standar tidak."""
    import os

    import reportlab
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    folder = os.path.join(os.path.dirname(reportlab.__file__), 'fonts')
    pdfmetrics.registerFont(TTFont('Vera', os.path.join(folder, 'Vera.ttf')))
    pdfmetrics.registerFont(TTFont('Vera-Bold', os.path.join(folder, 'VeraBd.ttf')))


def _xml(teks):
    # Vera tidak memuat panah dan font standar gagal menampilkannya: dirender sebagai ->.
    return escape(teks).replace('→', '-&gt;')


def buat_pdf(judul, paragraf):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    _daftarkan_font()
    gaya = getSampleStyleSheet()
    judul_s = ParagraphStyle('J', parent=gaya['Title'], fontName='Vera-Bold', fontSize=14, leading=18)
    badan = ParagraphStyle('B', parent=gaya['BodyText'], fontName='Vera', fontSize=8.5, leading=11.5)
    tebal = ParagraphStyle('T', parent=badan, fontName='Vera-Bold', spaceBefore=6)
    catatan = ParagraphStyle('C', parent=badan, textColor='#8a1c1c', fontName='Vera-Bold')

    def kepala(canvas, doc):
        canvas.saveState()
        canvas.setFont('Vera-Bold', 8)
        canvas.setFillColorRGB(0.54, 0.11, 0.11)
        canvas.drawString(18 * mm, A4[1] - 10 * mm, 'DRAF - belum disahkan, bukan dokumen final')
        canvas.setFillColorRGB(0.3, 0.3, 0.3)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f'Halaman {doc.page}')
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=16 * mm, title=judul)
    isi = [Paragraph(_xml(judul), judul_s), Paragraph(_xml(CATATAN), catatan), Spacer(1, 4 * mm)]
    for baris in paragraf:
        judul_bagian = baris.isupper() or baris.startswith(('BAB ', 'PASAL ', 'LAMPIRAN '))
        isi.append(Paragraph(_xml(baris), tebal if judul_bagian else badan))
    doc.build(isi, onFirstPage=kepala, onLaterPages=kepala)
    return buf.getvalue()


def muat_dokumen(command, path):
    """Muat fixture draf ke Pusat Berkas; kembalikan (dibuat, dilewati)."""
    dokumen = json.loads(Path(path).read_text(encoding='utf-8'))
    dibuat = dilewati = 0
    for d in dokumen:
        ada = EvidenceFile.objects.filter(
            kelompok=d['kelompok'], file_name=d['file_name'], requirement__isnull=True).exists()
        if ada:
            dilewati += 1
            command.stdout.write(f"dilewati: {d['file_name']}")
            continue
        data = buat_pdf(d['judul'], d['paragraf'])
        ef = EvidenceFile(
            requirement=None, kelompok=d['kelompok'], file_name=d['file_name'],
            file_size=f"{max(1, len(data) // 1024)} KB", status='DRAFT',
            nomor_dokumen='', status_metadata='PERLU_KONFIRMASI')
        ef.file.save(d['file_name'], ContentFile(data), save=False)
        ef.save()
        dibuat += 1
        command.stdout.write(f"dibuat: {d['file_name']}")
    return dibuat, dilewati


class Command(BaseCommand):
    help = 'Memuat draf regulasi Poli Bedah ke Pusat Berkas (idempoten, status DRAFT).'

    def handle(self, *args, **options):
        dibuat, dilewati = muat_dokumen(self, FIXTURE)
        self.stdout.write(self.style.SUCCESS(
            f"Selesai: {dibuat} dibuat, {dilewati} dilewati. Semua berstatus DRAFT, tanpa nomor."))
