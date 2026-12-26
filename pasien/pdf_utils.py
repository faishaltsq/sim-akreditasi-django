"""PDF generation for Resume Medis / Discharge Summary."""
from io import BytesIO
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT


# ── Colours ──────────────────────────────────────────────────────────────────
TEAL      = colors.HexColor('#0d9488')
TEAL_LITE = colors.HexColor('#ccfbf1')
DARK      = colors.HexColor('#0f172a')
MUTED     = colors.HexColor('#64748b')
WHITE     = colors.white
LIGHT_BG  = colors.HexColor('#f8fafc')

# ── Style helpers ─────────────────────────────────────────────────────────────
def _style(name, parent='Normal', **kw):
    return ParagraphStyle(name, fontName=kw.pop('fontName', 'Helvetica'),
                          fontSize=kw.pop('fontSize', 9),
                          leading=kw.pop('leading', 12),
                          textColor=kw.pop('textColor', DARK), **kw)


def _section_header(text, styles):
    """Teal-background section title row inside a Table."""
    p = Paragraph(f'<b>{text}</b>', styles['sec_head'])
    t = Table([[p]], colWidths=[165 * mm])
    t.setStyle(TableStyle([
        ('BACKGROUND',  (0, 0), (-1, -1), TEAL),
        ('TOPPADDING',  (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
    ]))
    return t


def _kv_table(rows, styles, col_w=(55 * mm, 110 * mm)):
    """Two-column label: value table with a light border box."""
    data = []
    for label, value in rows:
        data.append([
            Paragraph(label, styles['label']),
            Paragraph(str(value) if value is not None else '-', styles['value']),
        ])
    t = Table(data, colWidths=list(col_w))
    t.setStyle(TableStyle([
        ('BOX',          (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID',    (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND',   (0, 0), (0, -1), LIGHT_BG),
        ('TOPPADDING',   (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 3),
        ('LEFTPADDING',  (0, 0), (-1, -1), 5),
        ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
    ]))
    return t


def _text_box(text, styles):
    """Single-cell box for free-text fields."""
    p = Paragraph(str(text or '-').replace('\n', '<br/>'), styles['value'])
    t = Table([[p]], colWidths=[165 * mm])
    t.setStyle(TableStyle([
        ('BOX',          (0, 0), (-1, -1), 0.5, MUTED),
        ('TOPPADDING',   (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 5),
        ('LEFTPADDING',  (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    return t


def _fmt_date(d, fmt='%d/%m/%Y'):
    if d is None:
        return '-'
    if hasattr(d, 'strftime'):
        return d.strftime(fmt)
    return str(d)


def _fmt_rupiah(amount):
    try:
        return f'Rp {int(amount):,}'.replace(',', '.')
    except (TypeError, ValueError):
        return '-'


def _rajal_discharge_vitals(kunjungan):
    """TTV pulang dari ``draft_payload`` langkah 10 (F7.1, S10-L1-04).

    Hanya tiga parameter yang ditetapkan matriks (AMBIGU-06): sistolik,
    diastolik, nadi. Kembalian kosong bila episode tidak menyimpan nilainya,
    sehingga resume IGD tidak berubah bentuk.
    """
    workflow = getattr(kunjungan, 'igd_workflow', None)
    if workflow is None:
        return []
    step10 = (workflow.draft_payload or {}).get('10') or {}
    rows = [
        ('Tekanan Darah Sistolik', step10.get('ttv_pulang_sistole'), 'mmHg'),
        ('Tekanan Darah Diastolik', step10.get('ttv_pulang_diastole'), 'mmHg'),
        ('Nadi', step10.get('ttv_pulang_nadi'), 'bpm'),
    ]
    if workflow.service_line == 'RAJAL_BEDAH':
        # Bedah mewajibkan RR, suhu, dan SpO2 (Task 6.1); Jantung tetap tiga baris.
        rows += [
            ('Laju Napas', step10.get('ttv_pulang_rr'), 'x/menit'),
            ('Suhu', step10.get('ttv_pulang_suhu'), 'C'),
            ('SpO2', step10.get('ttv_pulang_spo2'), '%'),
        ]
    if all(value in (None, '') for _label, value, _unit in rows):
        return []
    return [
        (label, f'{value} {unit}' if value not in (None, '') else '-')
        for label, value, unit in rows
    ]


# ── Main generator ────────────────────────────────────────────────────────────
def generate_resume_pdf(kunjungan_pk: int, rs=None) -> bytes:
    """
    Generate A4 Resume Medis PDF for a KunjunganPasien.
    Returns raw bytes suitable for HttpResponse.
    """
    # Import here so this module is importable without Django setup
    from pasien.models import KunjunganPasien

    k = KunjunganPasien.objects.select_related(
        'pasien', 'bed__ruangan', 'created_by'
    ).prefetch_related('billing').get(pk=kunjungan_pk)

    d  = k.discharge          # DischargeRecord (guaranteed to exist by view)
    p  = k.pasien
    billing_qs = k.billing.all()

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    # ── Styles ────────────────────────────────────────────────────────────────
    styles = {
        'hospital': _style('hospital', fontName='Helvetica-Bold', fontSize=16,
                           textColor=TEAL, alignment=TA_CENTER, spaceAfter=2),
        'subtitle':  _style('subtitle', fontName='Helvetica-Bold', fontSize=10,
                            textColor=DARK, alignment=TA_CENTER, spaceAfter=1),
        'sub2':      _style('sub2', fontName='Helvetica', fontSize=8,
                            textColor=MUTED, alignment=TA_CENTER),
        'sec_head':  _style('sec_head', fontName='Helvetica-Bold', fontSize=9,
                            textColor=WHITE),
        'label':     _style('label', fontName='Helvetica-Bold', fontSize=8.5,
                            textColor=MUTED),
        'value':     _style('value', fontName='Helvetica', fontSize=8.5,
                            textColor=DARK),
        'footer':    _style('footer', fontName='Helvetica', fontSize=7.5,
                            textColor=MUTED, alignment=TA_CENTER),
        'footer_r':  _style('footer_r', fontName='Helvetica', fontSize=7.5,
                            textColor=MUTED, alignment=TA_RIGHT),
    }

    story = []
    SP = lambda n=4: Spacer(1, n * mm)

    # ── Header ────────────────────────────────────────────────────────────────
    story.append(Paragraph(rs.name if rs is not None and rs.name else 'RS MonsisKami', styles['hospital']))
    if rs is not None and (rs.alamat or rs.telepon):
        story.append(Paragraph(' | '.join(b for b in (rs.alamat, rs.kota, f'Telp: {rs.telepon}' if rs.telepon else '') if b), styles['sub2']))
    story.append(Paragraph('RESUME MEDIS / DISCHARGE SUMMARY', styles['subtitle']))
    story.append(Paragraph(
        f'Dicetak: {datetime.now().strftime("%d/%m/%Y %H:%M")} &nbsp;|&nbsp; '
        f'No. Kunjungan: <b>{k.no_kunjungan}</b>',
        styles['sub2']
    ))
    story.append(HRFlowable(width='100%', thickness=1.2, color=TEAL, spaceAfter=6))

    # ── 1. Data Pasien ────────────────────────────────────────────────────────
    story.append(_section_header('1. DATA PASIEN', styles))
    alergi = ' | '.join(filter(None, [p.alergi_obat, p.alergi_lain])) or '-'
    story.append(_kv_table([
        ('No. Rekam Medis', p.no_rm),
        ('Nama Lengkap',    p.nama_lengkap),
        ('NIK',             p.nik or '-'),
        ('Tanggal Lahir',   _fmt_date(p.tanggal_lahir)),
        ('Jenis Kelamin',   p.get_jenis_kelamin_display()),
        ('Golongan Darah',  p.golongan_darah),
        ('Alergi',          alergi),
        ('No. BPJS',        p.no_bpjs or '-'),
    ], styles))
    story.append(SP(3))

    # ── 2. Data Kunjungan ─────────────────────────────────────────────────────
    story.append(_section_header('2. DATA KUNJUNGAN', styles))
    story.append(_kv_table([
        ('No. Kunjungan',    k.no_kunjungan),
        ('Jenis Kunjungan',  k.get_jenis_kunjungan_display()),
        ('Tanggal Masuk',    _fmt_date(k.tanggal_masuk, '%d/%m/%Y %H:%M')),
        ('Tanggal Keluar',   _fmt_date(k.tanggal_keluar, '%d/%m/%Y %H:%M')),
        ('DPJP',             k.dpjp or '-'),
        ('Penjamin',         k.get_penjamin_display()),
        ('Diagnosa Masuk',   k.diagnosa_masuk or '-'),
        ('Diagnosa Keluar',  k.diagnosa_keluar or '-'),
    ], styles))
    story.append(SP(3))

    # ── 3. Resume Medis ───────────────────────────────────────────────────────
    story.append(_section_header('3. RESUME MEDIS (DISCHARGE SUMMARY)', styles))
    story.append(_text_box(d.resume_medis, styles))
    story.append(SP(3))

    # ── 4. Edukasi & Instruksi Pulang ─────────────────────────────────────────
    story.append(_section_header('4. EDUKASI & INSTRUKSI PULANG', styles))
    story.append(_text_box(d.edukasi_pulang or '-', styles))
    story.append(SP(3))

    # ── 5. Obat Pulang ────────────────────────────────────────────────────────
    story.append(_section_header('5. OBAT PULANG', styles))
    story.append(_text_box(d.obat_pulang or '-', styles))
    story.append(SP(3))

    # ── 6. Jadwal Kontrol Ulang ───────────────────────────────────────────────
    story.append(_section_header('6. JADWAL KONTROL ULANG', styles))
    story.append(_kv_table([
        ('Tanggal Kontrol', _fmt_date(d.jadwal_kontrol) if d.jadwal_kontrol else 'Tidak ada'),
    ], styles))
    story.append(SP(3))

    # ── 7. Billing Summary ────────────────────────────────────────────────────
    story.append(_section_header('7. RINGKASAN TAGIHAN', styles))
    bill_data = [[
        Paragraph('<b>Kategori</b>', styles['label']),
        Paragraph('<b>Nama Item</b>', styles['label']),
        Paragraph('<b>Qty</b>', styles['label']),
        Paragraph('<b>Harga Satuan</b>', styles['label']),
        Paragraph('<b>Subtotal</b>', styles['label']),
    ]]
    total = 0
    for b in billing_qs:
        sub = b.subtotal
        total += sub
        bill_data.append([
            Paragraph(b.get_kategori_display(), styles['value']),
            Paragraph(b.nama_item, styles['value']),
            Paragraph(str(b.kuantitas), styles['value']),
            Paragraph(_fmt_rupiah(b.harga_satuan), styles['value']),
            Paragraph(_fmt_rupiah(sub), styles['value']),
        ])
    if not billing_qs:
        bill_data.append([
            Paragraph('-', styles['value']), Paragraph('-', styles['value']),
            Paragraph('-', styles['value']), Paragraph('-', styles['value']),
            Paragraph('-', styles['value']),
        ])
    # Total row
    bill_data.append([
        Paragraph('', styles['value']),
        Paragraph('', styles['value']),
        Paragraph('', styles['value']),
        Paragraph('<b>TOTAL</b>', styles['label']),
        Paragraph(f'<b>{_fmt_rupiah(total)}</b>', styles['label']),
    ])

    col_w = [30 * mm, 68 * mm, 12 * mm, 27 * mm, 28 * mm]
    bt = Table(bill_data, colWidths=col_w)
    bt.setStyle(TableStyle([
        ('BOX',          (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID',    (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND',   (0, 0), (-1, 0), LIGHT_BG),
        ('BACKGROUND',   (0, -1), (-1, -1), TEAL_LITE),
        ('TOPPADDING',   (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 3),
        ('LEFTPADDING',  (0, 0), (-1, -1), 4),
        ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(bt)
    story.append(SP(3))

    # ── 8. Kondisi Pulang & Status Clearance ──────────────────────────────────
    story.append(_section_header('8. KONDISI PULANG & STATUS CLEARANCE', styles))
    story.append(_kv_table([
        ('Kondisi Pulang',   d.get_kondisi_pulang_display()),
        ('Status Clearance', d.get_status_clearance_display()),
        ('Tanggal Discharge', _fmt_date(d.tanggal_discharge, '%d/%m/%Y %H:%M')),
        ('Total Tagihan',    _fmt_rupiah(d.total_tagihan)),
    ], styles))
    story.append(SP(3))

    # ── 9. TTV Akhir Kunjungan (F7.1, S10-L1-04) ─────────────────────────────
    # Hanya muncul bila episode menyimpan TTV pulang di ``draft_payload``
    # langkah 10 (jalur RAJAL_JANTUNG). Episode IGD tidak punya kunci ini,
    # sehingga resume IGD tidak berubah.
    ttv_pulang = _rajal_discharge_vitals(k)
    if ttv_pulang:
        story.append(_section_header('9. TANDA VITAL AKHIR KUNJUNGAN', styles))
        story.append(_kv_table(ttv_pulang, styles))
        story.append(SP(3))
    story.append(SP(6))

    # ── Footer / Signature ────────────────────────────────────────────────────
    dpjp_name = k.dpjp or 'DPJP'
    footer_data = [[
        Paragraph(
            f'Dicetak: {datetime.now().strftime("%d/%m/%Y %H:%M")}<br/>'
            'Dokumen ini sah tanpa tanda tangan basah jika dicetak dari sistem ARIMA.',
            styles['footer']
        ),
        Paragraph(
            f'Hormat kami,<br/><br/><br/>'
            f'<b>({dpjp_name})</b><br/>Dokter Penanggung Jawab Pasien',
            styles['footer_r']
        ),
    ]]
    ft = Table(footer_data, colWidths=[110 * mm, 55 * mm])
    ft.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(HRFlowable(width='100%', thickness=0.5, color=MUTED, spaceAfter=4))
    story.append(ft)

    doc.build(story)
    return buf.getvalue()

# ── Bukti Edukasi Kardio (F5.5) ───────────────────────────────────────────────
def generate_edukasi_kardio_pdf(kunjungan_pk: int, ttd_penerima: bytes = None,
                                ttd_edukator: bytes = None, edukator=None) -> bytes:
    """PDF bukti edukasi terstruktur Langkah 8 (matriks S8-L2-02).

    Isi diambil dari ``pasien.services.edukasi_kardio.edukasi_proof`` — sumber
    yang sama dengan halaman cetak — sehingga dua ekspor tidak dapat berbeda.
    Tanda tangan diwakili nama kedua pihak + cap waktu elektronik; tidak ada
    gambar tanda tangan yang dikarang.
    """
    from pasien.models import IgdAssessmentWorkflow, KunjunganPasien
    from pasien.services.edukasi_kardio import edukasi_proof

    k = KunjunganPasien.objects.select_related('pasien').get(pk=kunjungan_pk)
    workflow = IgdAssessmentWorkflow.objects.filter(kunjungan=k).first()
    proof = edukasi_proof(k, workflow, edukator=edukator)
    p = proof['pasien']

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
    )
    styles = {
        'hospital': _style('hospital', fontName='Helvetica-Bold', fontSize=16,
                           textColor=TEAL, alignment=TA_CENTER, spaceAfter=2),
        'subtitle': _style('subtitle', fontName='Helvetica-Bold', fontSize=10,
                           textColor=DARK, alignment=TA_CENTER, spaceAfter=1),
        'sub2': _style('sub2', fontName='Helvetica', fontSize=8,
                       textColor=MUTED, alignment=TA_CENTER),
        'sec_head': _style('sec_head', fontName='Helvetica-Bold', fontSize=9,
                           textColor=WHITE),
        'label': _style('label', fontName='Helvetica-Bold', fontSize=8.5,
                        textColor=MUTED),
        'value': _style('value', fontName='Helvetica', fontSize=8.5,
                        textColor=DARK),
        'footer': _style('footer', fontName='Helvetica', fontSize=7.5,
                         textColor=MUTED, alignment=TA_CENTER),
        'footer_r': _style('footer_r', fontName='Helvetica', fontSize=7.5,
                           textColor=MUTED, alignment=TA_RIGHT),
    }
    SP = lambda n=4: Spacer(1, n * mm)
    cap = proof['cap_waktu'].strftime('%d/%m/%Y %H:%M')

    story = []
    story.append(Paragraph('RS MonsisKami', styles['hospital']))
    story.append(Paragraph('BUKTI EDUKASI PASIEN & KELUARGA', styles['subtitle']))
    story.append(Paragraph(
        f'{proof["poli_label"]} &nbsp;|&nbsp; No. Kunjungan: <b>{k.no_kunjungan}</b>'
        f' &nbsp;|&nbsp; Cap waktu: <b>{cap}</b>',
        styles['sub2']
    ))
    story.append(HRFlowable(width='100%', thickness=1.2, color=TEAL, spaceAfter=6))

    story.append(_section_header('1. IDENTITAS', styles))
    story.append(_kv_table([
        ('No. Rekam Medis', p.no_rm),
        ('Nama Pasien', p.nama_lengkap),
        ('Tanggal Lahir', _fmt_date(p.tanggal_lahir)),
        ('Penjamin', k.get_penjamin_display()),
        ('DPJP', k.dpjp or '-'),
    ], styles))
    story.append(SP(3))

    story.append(_section_header('2. MATERI EDUKASI TERSTRUKTUR', styles))
    rows = [[
        Paragraph('<b>No</b>', styles['label']),
        Paragraph('<b>Materi (matriks S8-L2-02)</b>', styles['label']),
        Paragraph('<b>Status</b>', styles['label']),
    ]]
    for index, materi in enumerate(proof['materi'], start=1):
        rows.append([
            Paragraph(str(index), styles['value']),
            Paragraph(materi['label'], styles['value']),
            Paragraph('Diberikan' if materi['given'] else 'Belum diberikan', styles['value']),
        ])
    table = Table(rows, colWidths=[12 * mm, 118 * mm, 35 * mm])
    table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BG),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(table)
    if not proof['edukasi_lengkap']:
        story.append(SP(2))
        story.append(Paragraph(
            '<b>Catatan:</b> tidak seluruh materi matriks dicatat diberikan pada episode ini.',
            styles['value']
        ))
    story.append(SP(3))

    story.append(_section_header('3. CATATAN EDUKASI', styles))
    if proof['metode'] or proof['teach_back']:
        story.append(_kv_table([
            ('Metode & media', ', '.join(proof['metode']) or '-'),
            ('Evaluasi pemahaman (teach-back)', proof['teach_back'] or '-'),
            ('Hubungan penerima dengan pasien', proof['hubungan'] or '-'),
        ], styles))
        story.append(SP(2))
    story.append(_text_box(proof['catatan'] or '-', styles))
    # Draf bantuan AI yang disetujui (Poli Bedah); paragraf lepas supaya bisa pindah halaman.
    for bagian in proof['draf_ai']:
        story.append(SP(3))
        story.append(_section_header(bagian['judul'].upper(), styles))
        if bagian['lokasi_label']:
            story.append(Paragraph(f'Lokasi luka: {bagian["lokasi_label"]}', styles['value']))
        story.extend(Paragraph(f'• {escape(teks)}', styles['value']) for teks in bagian['teks'])
        story.append(Paragraph(
            f'Sumber: Bantuan AI · Disetujui: {escape(bagian["disetujui_nama"])}, '
            f'{bagian["disetujui_pada"]}'
            + (' · Teks baku ini perlu ditinjau klinisi sebelum dipakai resmi'
               if bagian['perlu_tinjau'] else ''), styles['footer']))
    story.append(SP(6))

    story.append(_section_header('4. TANDA TANGAN', styles))
    from reportlab.platypus import Image as PdfImage

    def _gambar_ttd(raw):
        if not raw:
            return Paragraph('<br/><br/><br/>', styles['footer'])
        return PdfImage(BytesIO(raw), width=48 * mm, height=16 * mm, kind='proportional')

    lengkap = bool(ttd_penerima and ttd_edukator)
    sign_data = [[
        [
            Paragraph('Penerima edukasi (pasien/keluarga)', styles['footer']),
            _gambar_ttd(ttd_penerima),
            Paragraph(
                f'<b>({proof["penerima"]})</b><br/>Dikonfirmasi pada {cap}',
                styles['footer']
            ),
        ],
        [
            Paragraph('Edukator', styles['footer_r']),
            _gambar_ttd(ttd_edukator),
            Paragraph(
                f'<b>({proof["edukator_nama"]})</b><br/>'
                f'{proof["edukator_profesi"] or "Petugas kesehatan"}<br/>'
                f'Dicatat pada {cap}',
                styles['footer_r']
            ),
        ],
    ]]
    sign = Table(sign_data, colWidths=[82 * mm, 83 * mm])
    sign.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(sign)
    story.append(SP(3))
    if lengkap:
        story.append(Paragraph(
            'Dokumen ini memuat tanda tangan elektronik pasien/keluarga dan edukator '
            'beserta cap waktu pencatatan sistem ARIMA.',
            styles['footer']
        ))
    else:
        story.append(Paragraph(
            '<b>BELUM LENGKAP:</b> tanda tangan pasien/keluarga dan edukator belum '
            'dibubuhkan. Ekspor PDF bertanda tangan dari Langkah 9 untuk dokumen Bukti KE.',
            styles['footer']
        ))
    doc.build(story)
    return buf.getvalue()

# ── Bukti Pelaksanaan EP (F7.6) ───────────────────────────────────────────────
def generate_bukti_ep_pdf(kunjungan_pk: int) -> bytes:
    """PDF bukti pelaksanaan EP satu kunjungan (matriks §6, S10-L2-01).

    Isi diambil dari ``pasien.services.ep_evidence.bukti_ep`` — sumber yang sama
    dengan halaman cetak. Setiap baris memuat kode EP, status, catatan, dan
    timestamp verifikator; tidak ada kode EP yang ditulis di sini.
    """
    from pasien.models import KunjunganPasien
    from pasien.services.ep_evidence import bukti_ep

    k = KunjunganPasien.objects.select_related('pasien').get(pk=kunjungan_pk)
    proof = bukti_ep(k)
    p = proof['pasien']

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
    )
    styles = {
        'hospital': _style('hospital', fontName='Helvetica-Bold', fontSize=16,
                           textColor=TEAL, alignment=TA_CENTER, spaceAfter=2),
        'subtitle': _style('subtitle', fontName='Helvetica-Bold', fontSize=10,
                           textColor=DARK, alignment=TA_CENTER, spaceAfter=1),
        'sub2': _style('sub2', fontName='Helvetica', fontSize=8,
                       textColor=MUTED, alignment=TA_CENTER),
        'sec_head': _style('sec_head', fontName='Helvetica-Bold', fontSize=9,
                           textColor=WHITE),
        'label': _style('label', fontName='Helvetica-Bold', fontSize=7.5,
                        textColor=MUTED),
        'value': _style('value', fontName='Helvetica', fontSize=7.5,
                        textColor=DARK),
        'footer': _style('footer', fontName='Helvetica', fontSize=7.5,
                         textColor=MUTED, alignment=TA_CENTER),
    }
    SP = lambda n=4: Spacer(1, n * mm)

    story = []
    story.append(Paragraph('RS MonsisKami', styles['hospital']))
    story.append(Paragraph('BUKTI PELAKSANAAN ELEMEN PENILAIAN (EP)', styles['subtitle']))
    story.append(Paragraph(
        f'Poli Jantung &nbsp;|&nbsp; No. Kunjungan: <b>{k.no_kunjungan}</b>'
        f' &nbsp;|&nbsp; Dicetak: <b>{proof["generated_at"].strftime("%d/%m/%Y %H:%M")}</b>',
        styles['sub2']
    ))
    story.append(HRFlowable(width='100%', thickness=1.2, color=TEAL, spaceAfter=6))

    story.append(_section_header('1. IDENTITAS', styles))
    story.append(_kv_table([
        ('No. Rekam Medis', p.no_rm),
        ('Nama Pasien', p.nama_lengkap),
        ('Tanggal Lahir', _fmt_date(p.tanggal_lahir)),
        ('DPJP', k.dpjp or '-'),
        ('Penjamin', k.get_penjamin_display()),
        ('Status Asesmen', (
            proof['workflow'].get_status_display() if proof['workflow'] else 'Belum dimulai'
        )),
    ], styles))
    story.append(SP(3))

    story.append(_section_header('2. BUKTI EP ASESMEN', styles))
    rows = [[
        Paragraph('<b>Sub-Standar</b>', styles['label']),
        Paragraph('<b>Kode EP</b>', styles['label']),
        Paragraph('<b>Status</b>', styles['label']),
        Paragraph('<b>Catatan</b>', styles['label']),
        Paragraph('<b>Verifikator &amp; waktu</b>', styles['label']),
    ]]
    for row in proof['asesmen']:
        stamp = ''
        if row['verified_at']:
            stamp = row['verified_at'].strftime('%d/%m/%Y %H:%M')
        rows.append([
            Paragraph(row['sub_standard'], styles['value']),
            Paragraph(row['code'], styles['value']),
            Paragraph(row['status_label'], styles['value']),
            Paragraph(row['catatan'] or '-', styles['value']),
            Paragraph(f'{row["verifier"] or "-"}<br/>{stamp or "-"}', styles['value']),
        ])
    if len(rows) == 1:
        rows.append([Paragraph('Belum ada bukti EP asesmen.', styles['value'])] + [''] * 4)
    table = Table(rows, colWidths=[24 * mm, 30 * mm, 26 * mm, 62 * mm, 32 * mm])
    table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BG),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(table)
    story.append(SP(3))

    story.append(_section_header('3. BUKTI EP TINDAKAN', styles))
    rows = [[
        Paragraph('<b>Kode Tindakan</b>', styles['label']),
        Paragraph('<b>Kode EP</b>', styles['label']),
        Paragraph('<b>Status</b>', styles['label']),
        Paragraph('<b>Catatan</b>', styles['label']),
        Paragraph('<b>Waktu</b>', styles['label']),
    ]]
    for row in proof['tindakan']:
        stamp = row['verified_at'].strftime('%d/%m/%Y %H:%M') if row['verified_at'] else '-'
        rows.append([
            Paragraph(f'{row["kode_tindakan"]} — {row["nama"]}', styles['value']),
            Paragraph(row['code'] or '-', styles['value']),
            Paragraph(row['status_label'], styles['value']),
            Paragraph(row['catatan'] or '-', styles['value']),
            Paragraph(stamp, styles['value']),
        ])
    if len(rows) == 1:
        rows.append([Paragraph('Belum ada tindakan tercatat.', styles['value'])] + [''] * 4)
    table = Table(rows, colWidths=[52 * mm, 30 * mm, 26 * mm, 40 * mm, 26 * mm])
    table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BG),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(table)
    story.append(SP(4))

    story.append(Paragraph(
        f'Ringkasan: {proof["terpenuhi"]} dari {proof["total_asesmen"]} EP asesmen '
        'berstatus Terpenuhi. Dokumen ini dihasilkan otomatis dari aturan EP '
        '(AturanEpAsesmen/AturanEpTindakan) dan rekam pelaksanaan kunjungan.',
        styles['footer']
    ))

    doc.build(story)
    return buf.getvalue()


def generate_contoh_cppt_pdf() -> bytes:
    """PDF contoh pengisian CPPT format SOAP (Task 16).

    Isi tabel disalin dari ``pasien.services.cppt_panduan`` (spesifikasi
    ARIMA v2.2). Dokumen ini DATA CONTOH: setiap halaman membawa label contoh
    dan tidak memuat data pasien sungguhan.
    """
    from xml.sax.saxutils import escape

    from pasien.services.cppt_panduan import (
        CATATAN_KODE_DIAGNOSIS, CONTOH_CPPT, HEADER_CONTOH, LABEL_CONTOH,
    )

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
    )
    styles = {
        'title': _style('c_title', fontName='Helvetica-Bold', fontSize=14,
                        textColor=TEAL, alignment=TA_CENTER, spaceAfter=2),
        'label': _style('c_label', fontName='Helvetica-Bold', fontSize=9, textColor=DARK),
        'contoh': _style('c_contoh', fontName='Helvetica-Bold', fontSize=10,
                         textColor=colors.HexColor('#b91c1c'), alignment=TA_CENTER, spaceAfter=4),
        'value': _style('c_value', fontName='Helvetica', fontSize=8.5, textColor=DARK),
        'footer': _style('c_footer', fontName='Helvetica', fontSize=7.5,
                         textColor=MUTED, alignment=TA_CENTER),
    }

    def sel(teks):
        return Paragraph(escape(teks).replace('\n', '<br/>'), styles['value'])

    story = [
        Paragraph('CONTOH PENGISIAN CPPT FORMAT SOAP', styles['title']),
        Paragraph(LABEL_CONTOH, styles['contoh']),
        Paragraph('Pasien kontrol rawat jalan Poliklinik Spesialis Jantung dan Pembuluh Darah '
                  'dengan diagnosis Congestive Heart Failure (CHF).', styles['footer']),
        HRFlowable(width='100%', thickness=1.2, color=TEAL, spaceAfter=6),
    ]
    baris = [[Paragraph(f'<b>{escape(HEADER_CONTOH[0])}</b>', styles['label']),
              Paragraph(f'<b>{escape(HEADER_CONTOH[1])}</b>', styles['label'])]]
    for komponen, isian in CONTOH_CPPT:
        baris.append([sel(komponen), sel(isian)])
    tabel = Table(baris, colWidths=[35 * mm, 135 * mm], repeatRows=1)
    tabel.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, MUTED),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BG),
        ('BACKGROUND', (0, 1), (0, -1), LIGHT_BG),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(tabel)
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(escape(CATATAN_KODE_DIAGNOSIS), styles['footer']))
    story.append(Paragraph(LABEL_CONTOH, styles['footer']))
    doc.build(story)
    return buf.getvalue()
