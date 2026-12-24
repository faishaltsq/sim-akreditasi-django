"""Laporan kegiatan satu pelaksanaan (Tahap 8) dalam PDF A4."""
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from akreditasi.models import RumahSakitProfile
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import BuktiProker
from akreditasi.proker_services.pelaksanaan import UANG
from akreditasi.proker_services.teks_pdf import teks_aman
from akreditasi.templatetags.akreditasi_tags import rupiah
from pasien import pdf_utils as pu


def _per_jenis(bukti):
    """``{jenis: [nama berkas]}``; alamat penyimpanan sengaja tidak ikut."""
    hasil = {}
    for b in sorted(bukti, key=lambda b: b.pk):
        hasil.setdefault(b.jenis, []).append(b.nama)
    return hasil


def baris_laporan(pelaksanaan):
    """Isi laporan sebagai ``[(judul bagian, [(label, nilai)])]``, teksnya belum di-escape."""
    kegiatan = pelaksanaan.kegiatan
    program = kegiatan.program
    dilakukan = pelaksanaan.status == 'DILAKUKAN'
    catatan = [('Bulan', f'{BULAN_NAMA[pelaksanaan.bulan - 1]} {program.tahun}'),
               ('Status', pelaksanaan.get_status_display())]
    if dilakukan:
        tanggal, biaya = pelaksanaan.tanggal, pelaksanaan.realisasi_biaya
        catatan += [
            ('Tanggal pelaksanaan', f'{tanggal:%d/%m/%Y}' if tanggal else '-'),
            ('Realisasi biaya', '-' if biaya is None else rupiah(biaya))]
    else:
        catatan.append(('Alasan', pelaksanaan.alasan))
    if pelaksanaan.catatan:
        catatan.append(('Catatan', pelaksanaan.catatan))
    bagian = [
        ('Kegiatan', [
            ('Kegiatan', kegiatan.rincian), ('Program', f'{program.get_jenis_display()} {program.tahun}'),
            ('Nomor', program.nomor), ('Unit', program.unit.name)]),
        ('Pelaksanaan', catatan),
    ]

    bukti = _per_jenis(pelaksanaan.bukti.all())
    sebutan_jenis = dict(BuktiProker.JENIS_CHOICES) | UANG
    judul_sisa = 'Bukti (tidak dihitung karena kegiatan tidak dilakukan)'
    if dilakukan:
        bagian.append(('Bukti UANG', [
            (sebutan, '\n'.join(['Ada', *bukti.pop(jenis)]) if jenis in bukti else 'Belum')
            for jenis, sebutan in UANG.items()]))
        judul_sisa = 'Bukti lain'
    if bukti:
        bagian.append((judul_sisa, [
            (sebutan_jenis.get(jenis, jenis), '\n'.join(nama))
            for jenis, nama in bukti.items()]))
    return bagian


def laporan_kegiatan_pdf(pelaksanaan) -> bytes:
    """PDF laporan satu pelaksanaan menurut keadaan yang tersimpan."""
    judul = pu._style('lk_judul', fontName='Helvetica-Bold', fontSize=13, leading=17, alignment=1)
    kepala = pu._style('lk_kepala', fontName='Helvetica-Bold', textColor=pu.TEAL, spaceBefore=8,
                       spaceAfter=3, keepWithNext=1)
    nilai_gaya = pu._style('lk_nilai', fontSize=9, spaceAfter=3)
    rs = RumahSakitProfile.objects.first()

    isi = [
        Paragraph(teks_aman(rs.name if rs else 'Rumah Sakit'), judul),
        Paragraph('LAPORAN KEGIATAN PROGRAM KERJA', judul),
        HRFlowable(width='100%', thickness=1.2, color=pu.TEAL, spaceBefore=4, spaceAfter=4),
    ]
    # Paragraph biasa, bukan sel tabel: teks dan daftar berkas panjang berlanjut antarhalaman.
    for nama_bagian, baris in baris_laporan(pelaksanaan):
        isi.append(Paragraph(teks_aman(nama_bagian), kepala))
        isi += [Paragraph(f'<b>{teks_aman(label)}:</b> {teks_aman(nilai)}', nilai_gaya)
                for label, nilai in baris]
    isi.append(Spacer(1, 3 * mm))

    buf = BytesIO()
    SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
        bottomMargin=18 * mm, title=f'Laporan kegiatan {pelaksanaan.kegiatan.program.nomor}',
    ).build(isi)
    return buf.getvalue()
