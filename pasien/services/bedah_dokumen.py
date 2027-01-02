"""Task 6.2: paket dokumen pasien Poli Bedah (tujuh dokumen) dan cetak RM lengkap.

Satu registri untuk tujuh dokumen per kunjungan. Empat dokumen memakai pencetak yang sudah ada
(SKDP, SPRI, resume, surat pengantar operasi); tiga dokumen baru (disposisi rawat inap, surat
rujukan eksternal, asesmen pra-bedah) dan RM lengkap dibangun di sini dengan reportlab.

Aturan: identitas pasien hanya dari kunjungan yang sedang dicetak; nama, alamat, dan kontak RS
hanya dari ``RumahSakitProfile``. Dua acuan (Triase Red Flags, SOP Cito) bukan dokumen pasien dan
tidak didaftarkan di sini.
"""
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from pasien import pdf_utils as pu
from pasien import schemas_bedah as sb
from pasien.services.professional_presentation import snapshot_professional_care

#: Bab katalog tempat tiap dokumen diindeks sebagai bukti EP. "ARK" pada docx adalah AKP di katalog
#: sistem (ruling Fase 6); tidak ada nomor EP yang ditulis di sini.
BAB_DOKUMEN = {
    'SURAT_KONTROL': 'AKP',
    'DISPOSISI_RANAP': 'AKP',
    'RUJUKAN_EKSTERNAL': 'AKP',
    'RESUME': 'AKP',
    'PENGANTAR_RANAP': 'AKP',
    'ASESMEN_PRA_BEDAH': 'PAB',
    'PENGANTAR_OPERASI': 'PAB',
}

#: Tujuh dokumen per kunjungan. ``route`` + ``baru`` menentukan tautan: dokumen baru lewat
#: ``bedah_dokumen_pdf``; yang lain memakai route cetak yang sudah ada.
DOKUMEN_BEDAH = (
    {'kode': 'SURAT_KONTROL', 'judul': 'Surat Kontrol Pasca-Operasi', 'route': 'pasien:cetak_skdp'},
    {'kode': 'DISPOSISI_RANAP', 'judul': 'Disposisi Rawat Inap', 'baru': True},
    {'kode': 'RUJUKAN_EKSTERNAL', 'judul': 'Surat Rujukan Eksternal', 'baru': True},
    {'kode': 'RESUME', 'judul': 'Resume Rawat Jalan', 'route': 'pasien:resume_pdf'},
    {'kode': 'PENGANTAR_RANAP', 'judul': 'Surat Pengantar Rawat Inap', 'route': 'pasien:cetak_spri'},
    {'kode': 'ASESMEN_PRA_BEDAH', 'judul': 'Asesmen Pra-Bedah', 'baru': True},
    {'kode': 'PENGANTAR_OPERASI', 'judul': 'Surat Pengantar Operasi',
     'route': 'pasien:ibs_surat_pengantar'},
)
#: Dokumen per tindakan, di luar tujuh dokumen per kunjungan: tidak masuk ``daftar_dokumen``, hanya
#: diindeks sebagai bukti bab oleh ``dokumen_bukti_bab``. ``bab`` memakai kode bab katalog.
DOKUMEN_TAMBAHAN = (
    {'kode': 'LAPORAN_TINDAKAN', 'judul': 'Laporan Tindakan Bedah Minor', 'bab': ('PAB',)},
    {'kode': 'LAPORAN_INSIDEN', 'judul': 'Laporan Insiden Unit', 'bab': ('PMKP', 'SKP')},
    {'kode': 'E_CONSENT_OPERASI', 'judul': 'e-Consent Operasi', 'bab': ('PAB', 'HPK')},
    {'kode': 'BUKTI_EDUKASI', 'judul': 'Bukti Edukasi Pasien', 'bab': ('KE',)},
    {'kode': 'E_CONSENT_TINDAKAN', 'judul': 'e-Consent Tindakan Poli', 'bab': ('PAB', 'HPK')},
)
JUDUL = {d['kode']: d['judul'] for d in DOKUMEN_BEDAH}
DOKUMEN_BARU = tuple(d['kode'] for d in DOKUMEN_BEDAH if d.get('baru'))


# ── akses ────────────────────────────────────────────────────────────────────
def pastikan_boleh_baca(user, visit):
    """403 bila pengguna tidak punya hak atas kunjungan ini (cetak umum: SKDP, SPRI, resume)."""
    from akreditasi.layanan_unit import resolve_visit_ids
    from pasien.models import KunjunganPasien
    from pasien.unit_scope import get_unit_scope

    if not getattr(user, 'is_authenticated', False):
        raise PermissionDenied('Login diperlukan.')
    if user.is_superuser:
        return
    profile = getattr(user, 'profile', None)
    if profile is None:
        raise PermissionDenied('Profil pengguna diperlukan.')
    if get_unit_scope(profile) is None:
        return
    # Dokumen dicetak justru setelah kunjungan ditutup, jadi status tidak disaring
    # (``can_read_kunjungan`` hanya melihat kunjungan aktif).
    milik = KunjunganPasien.objects.filter(pk=visit.pk).select_related('bed__ruangan')
    if profile.unit_kerja is None or visit.pk not in resolve_visit_ids(milik, profile.unit_kerja):
        raise PermissionDenied('Kunjungan di luar lingkup unit Anda.')


def profil_rs_bedah(visit):
    """Profil RS untuk dokumen Bedah; ``None`` untuk kunjungan non-Bedah (perilaku lama)."""
    from akreditasi.models import RumahSakitProfile
    from pasien.models import IgdAssessmentWorkflow

    if not IgdAssessmentWorkflow.objects.filter(kunjungan=visit, service_line='RAJAL_BEDAH').exists():
        return None
    return RumahSakitProfile.objects.first()


# ── data kunjungan ───────────────────────────────────────────────────────────
def _draf(workflow, nomor):
    return ((getattr(workflow, 'draft_payload', None) or {}).get(str(nomor)) or {})


def _label(nama, kode):
    from pasien.workflow_schemas import STEP_LABELS

    if kode in (None, '', []):
        return ''
    peta = STEP_LABELS.get(nama, {})
    if isinstance(kode, (list, tuple)):
        return ', '.join(peta.get(k, str(k)) for k in kode)
    return peta.get(kode, str(kode))


def _kosong(nilai, pengganti='-'):
    return nilai if nilai not in (None, '', []) else pengganti


def _tgl(nilai, fmt='%d/%m/%Y'):
    # Datetime aware (UTC dari basis data) dicetak dalam zona proyek (WIB); date dan datetime naive apa adanya.
    if isinstance(nilai, datetime) and timezone.is_aware(nilai):
        nilai = timezone.localtime(nilai)
    return nilai.strftime(fmt) if hasattr(nilai, 'strftime') else (str(nilai) if nilai else '-')


def _diagnosis(visit, workflow):
    utama = visit.diagnoses.filter(active=True, is_primary=True).first()
    teks = _draf(workflow, 8).get('diagnosa_utama') or (visit.diagnosa_masuk or '')
    kode = (utama.kode or '').strip() if utama is not None else ''
    if utama is not None and not teks:
        teks = (utama.nama or '').strip()
    return teks or 'Belum ditetapkan', kode


def _ttv_teks(draf4):
    return (f'TD: {_kosong(draf4.get("ttv_sistole"))}/{_kosong(draf4.get("ttv_diastole"))} mmHg | '
            f'Nadi: {_kosong(draf4.get("ttv_nadi"))} x/mnt | Napas: {_kosong(draf4.get("ttv_rr"))} x/mnt | '
            f'Suhu: {_kosong(draf4.get("ttv_suhu"))} C | SpO2: {_kosong(draf4.get("ttv_spo2"))} %')


def _ttv_akhir_teks(draf10):
    return (f'TD: {_kosong(draf10.get("ttv_pulang_sistole"))}/{_kosong(draf10.get("ttv_pulang_diastole"))} mmHg | '
            f'Nadi: {_kosong(draf10.get("ttv_pulang_nadi"))} x/mnt | Napas: {_kosong(draf10.get("ttv_pulang_rr"))} x/mnt | '
            f'Suhu: {_kosong(draf10.get("ttv_pulang_suhu"))} C | SpO2: {_kosong(draf10.get("ttv_pulang_spo2"))} %')


def _jadwal(visit):
    from pasien.ibs_models import JadwalOperasi

    return (JadwalOperasi.objects.filter(kunjungan=visit).exclude(status='BATAL')
            .order_by('-pk').first())


# ── daftar dan gerbang dokumen ───────────────────────────────────────────────
def _tersedia(kode, visit, workflow):
    """``(tersedia, alasan)``: gerbang tiap dokumen mengikuti Langkah 8 sampai 10 episode ini."""
    draf8, draf9, draf10 = _draf(workflow, 8), _draf(workflow, 9), _draf(workflow, 10)
    cabang = draf10.get('disposisi_bedah')
    if kode == 'SURAT_KONTROL':
        ada = bool(draf9.get('jadwal_kontrol_bedah')) or hasattr(visit, 'discharge')
        return ada, 'Jadwal kontrol belum dipilih di Langkah 9.'
    if kode in ('DISPOSISI_RANAP', 'PENGANTAR_RANAP'):
        return cabang == 'RAWAT_INAP', 'Hanya untuk disposisi Rawat Inap.'
    if kode == 'RUJUKAN_EKSTERNAL':
        return cabang == 'RUJUK_KELUAR', 'Hanya untuk disposisi Rujuk Keluar.'
    if kode == 'RESUME':
        return hasattr(visit, 'discharge'), 'Resume terbentuk setelah finalisasi.'
    if kode == 'ASESMEN_PRA_BEDAH':
        urgensi = draf8.get('klasifikasi_urgensi_bedah')
        return (urgensi in sb.URGENSI_WAJIB_INDIKASI or _jadwal(visit) is not None,
                'Hanya untuk kasus operasi elektif atau cito.')
    if kode == 'PENGANTAR_OPERASI':
        return _jadwal(visit) is not None, 'Belum ada jadwal operasi IBS aktif.'
    return False, ''


def url_dokumen(kode, visit):
    spec = next(d for d in DOKUMEN_BEDAH if d['kode'] == kode)
    if spec.get('baru'):
        return reverse('pasien:bedah_dokumen_pdf', args=[visit.pk, kode])
    return reverse(spec['route'], args=[visit.pk])


def daftar_dokumen(visit, workflow):
    """Tujuh dokumen dengan url, status ketersediaan, dan alasan bila belum tersedia."""
    hasil = []
    for spec in DOKUMEN_BEDAH:
        ada, alasan = _tersedia(spec['kode'], visit, workflow)
        hasil.append({'kode': spec['kode'], 'judul': spec['judul'], 'url': url_dokumen(spec['kode'], visit),
                      'tersedia': bool(ada), 'alasan': '' if ada else alasan,
                      'bab': BAB_DOKUMEN[spec['kode']]})
    return hasil


def sumber_ada(bab, visit, workflow):
    """True bila kunjungan punya sumber data untuk aturan EP kondisional bab ``bab``.

    Hanya PAB yang bergantung pada ``dokumen_bukti_bab`` (ada dokumen operasi atau laporan tindakan).
    HPK, KE, dan SKP dihitung langsung dari datanya: HPK ada consent IBS atau consent tindakan
    poli; KE ada topik edukasi di Langkah 9; SKP ada jadwal operasi (penandaan lokasi dan daftar periksa). PMKP tidak punya sumber
    kondisional (selalu False).
    """
    if bab == 'PAB':
        return bool(dokumen_bukti_bab(visit, workflow).get('PAB'))
    jadwal = _jadwal(visit)
    if bab == 'HPK':
        return (jadwal is not None and jadwal.consent.exists()) or visit.consent_tindakan.exists()
    if bab == 'KE':
        return bool(_draf(workflow, 9).get('edukasi_topik_bedah'))
    if bab == 'SKP':
        return jadwal is not None
    return False


def _tersedia_tambahan(kode, visit, workflow):
    """Gerbang dokumen tambahan: tersedia bila kunjungan punya sumber datanya."""
    if kode == 'LAPORAN_TINDAKAN':
        return visit.tindakan_bedah_poli.exists()
    if kode == 'LAPORAN_INSIDEN':
        return visit.insiden_otomatis.exists()
    if kode == 'E_CONSENT_OPERASI':
        jadwal = _jadwal(visit)
        return jadwal is not None and jadwal.consent.exists()
    if kode == 'BUKTI_EDUKASI':
        return bool(_draf(workflow, 9).get('edukasi_topik_bedah'))
    if kode == 'E_CONSENT_TINDAKAN':
        return visit.consent_tindakan.exists()
    return False


def tautan_tambahan(visit, workflow):
    """Tautan dokumen tambahan yang tersedia untuk daftar dokumen Langkah 10: ``[{judul, url}]``."""
    hasil = []
    for spec in DOKUMEN_TAMBAHAN:
        kode, judul = spec['kode'], spec['judul']
        if not _tersedia_tambahan(kode, visit, workflow):
            continue
        if kode == 'LAPORAN_TINDAKAN':
            for t in visit.tindakan_bedah_poli.select_related('master').order_by('pk'):
                hasil.append({'judul': f'{judul}: {t.master.nama}',
                              'url': reverse('pasien:bedah_laporan_tindakan_pdf', args=[visit.pk, t.pk])})
        elif kode == 'LAPORAN_INSIDEN':
            hasil.append({'judul': judul, 'url': reverse('pasien:bedah_insiden_pdf', args=[visit.pk])})
        elif kode == 'E_CONSENT_OPERASI':
            for c in _jadwal(visit).consent.order_by('jenis'):
                hasil.append({'judul': f'{judul}: {c.get_jenis_display()}',
                              'url': reverse('pasien:ibs_consent_cetak', args=[visit.pk, c.jenis])})
        elif kode == 'BUKTI_EDUKASI':
            hasil.append({'judul': judul, 'url': reverse('pasien:poli_edukasi_pdf', args=[visit.pk])})
        elif kode == 'E_CONSENT_TINDAKAN':
            cetak = reverse('pasien:poli_consent_cetak', args=[visit.pk])
            for c in visit.consent_tindakan.order_by('pk'):
                keputusan = 'Penolakan' if c.penolakan else 'Persetujuan'
                hasil.append({'judul': f'{judul}: {keputusan} {c.isi.get("tindakan") or ""}'.strip(),
                              'url': f'{cetak}?rekam={c.pk}'})
    return hasil


def dokumen_bukti_bab(visit, workflow):
    """``{bab: [judul dokumen yang tersedia]}`` untuk diindeks ke bukti EP bab terkait."""
    peta = {}
    for item in daftar_dokumen(visit, workflow):
        if item['tersedia']:
            peta.setdefault(item['bab'], []).append(item['judul'])
    for spec in DOKUMEN_TAMBAHAN:
        if _tersedia_tambahan(spec['kode'], visit, workflow):
            for bab in spec['bab']:
                peta.setdefault(bab, []).append(spec['judul'])
    return peta


# ── PDF ──────────────────────────────────────────────────────────────────────
def _gaya():
    return {
        'hospital': pu._style('h', fontName='Helvetica-Bold', fontSize=15, textColor=pu.TEAL,
                              alignment=TA_CENTER, spaceAfter=2),
        'subtitle': pu._style('s', fontName='Helvetica-Bold', fontSize=11, alignment=TA_CENTER, spaceAfter=1),
        'sub2': pu._style('s2', fontSize=8, textColor=pu.MUTED, alignment=TA_CENTER),
        'sec_head': pu._style('sh', fontName='Helvetica-Bold', fontSize=9, textColor=pu.WHITE),
        'label': pu._style('l', fontName='Helvetica-Bold', fontSize=8.5, textColor=pu.MUTED),
        'value': pu._style('v', fontSize=8.5),
        'footer_r': pu._style('fr', fontSize=7.5, textColor=pu.MUTED, alignment=TA_RIGHT),
    }


def _kop(rs, judul, visit, gaya):
    nama = escape((rs.name if rs is not None else '') or 'Rumah Sakit')
    alamat = escape(' | '.join(b for b in (
        getattr(rs, 'alamat', ''), getattr(rs, 'kota', ''),
        f'Telp: {rs.telepon}' if getattr(rs, 'telepon', '') else '') if b))
    isi = [Paragraph(nama, gaya['hospital'])]
    if alamat:
        isi.append(Paragraph(alamat, gaya['sub2']))
    isi += [Paragraph(judul, gaya['subtitle']),
            Paragraph(f'No. Kunjungan: <b>{escape(str(visit.no_kunjungan))}</b> | Dicetak: '
                      f'{datetime.now():%d/%m/%Y %H:%M}', gaya['sub2']),
            HRFlowable(width='100%', thickness=1.2, color=pu.TEAL, spaceAfter=6)]
    return isi


def _identitas(visit):
    p = visit.pasien
    return [
        ('Nama Pasien', p.nama_lengkap), ('No. Rekam Medis', p.no_rm), ('NIK', p.nik or '-'),
        ('Tanggal Lahir / Usia / JK', f'{_tgl(p.tanggal_lahir)} / {getattr(p, "umur", "-")} th / '
                                      f'{p.get_jenis_kelamin_display()}'),
        ('Alamat', p.alamat or '-'), ('No. HP', p.no_hp or '-'),
    ]


def _ttd(kiri, kanan, gaya):
    sel = [[Paragraph(f'{kiri}<br/><br/><br/>( ______________________ )<br/>Nama Lengkap &amp; SIP', gaya['value']),
            Paragraph(f'{kanan}<br/><br/><br/>( ______________________ )<br/>Nama Lengkap &amp; SIP',
                      gaya['footer_r'])]]
    t = Table(sel, colWidths=[85 * mm, 80 * mm])
    t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    return t


def _ttd_isi(kiri, kanan, gaya):
    """Blok tanda tangan berisi nama dan timestamp: ``kiri``/``kanan`` = (judul, [(label, nilai), ...])."""
    def sel(blok):
        judul, baris = blok
        garis = ''.join(f'<br/>{label}: {escape(str(nilai))}' for label, nilai in baris)
        return Paragraph(f'<b>{judul}</b>{garis}<br/><br/><br/>( ______________________ )', gaya['value'])

    t = Table([[sel(kiri), sel(kanan)]], colWidths=[85 * mm, 80 * mm])
    t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    return t


def _aman(isi):
    """Escape terpusat nilai dinamis: nilai baris ``(label, nilai)`` atau isi teks bebas.

    Label dan judul bagian ditulis kode sendiri (boleh memuat ``&amp;``) sehingga tidak di-escape;
    pemanggil tidak boleh meng-escape nilai sendiri agar tidak ganda.
    """
    if isinstance(isi, str):
        return escape(isi)
    return [(label, escape(str(nilai)) if nilai is not None else '-') for label, nilai in isi]


def _bangun(judul, visit, rs, bagian, tanda_tangan=('Petugas', 'DPJP'), ttd_isi=None):
    """Satu PDF A4 dari daftar ``bagian`` = [(judul_bagian, [(label, nilai), ...] | str), ...].

    Semua nilai dinamis di ``bagian`` di-escape di sini. ``ttd_isi`` = ``(kiri, kanan)`` opsional
    pengganti blok tanda tangan kosong.
    """
    gaya = _gaya()
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=judul)
    story = _kop(rs, judul, visit, gaya)
    for judul_bagian, isi in bagian:
        story.append(pu._section_header(judul_bagian, gaya))
        isi = _aman(isi)
        story.append(pu._text_box(isi, gaya) if isinstance(isi, str) else pu._kv_table(isi, gaya))
        story.append(Spacer(1, 3 * mm))
    story.append(Spacer(1, 4 * mm))
    if ttd_isi is not None:
        story.append(_ttd_isi(ttd_isi[0], ttd_isi[1], gaya))
    else:
        story.append(_ttd(tanda_tangan[0], f'{tanda_tangan[1]}: {escape(str(visit.dpjp or "DPJP"))}', gaya))
    doc.build(story)
    return buf.getvalue()


def _unit_asal(visit):
    return visit.unit_kerja.name if visit.unit_kerja_id else 'Poliklinik Bedah'


def _disposisi_ranap(visit, workflow, rs):
    draf3, draf8, draf9, draf10 = (_draf(workflow, n) for n in (3, 8, 9, 10))
    diagnosis, kode = _diagnosis(visit, workflow)
    urgensi = _label('klasifikasi_urgensi_bedah', draf8.get('klasifikasi_urgensi_bedah'))
    from pasien.services.bedah_penutupan import baris_asuhan
    from pasien.services.poli_bedah_alur import instruksi_pra_operasi
    asuhan = baris_asuhan(visit, workflow)
    return _bangun('FORMULIR DISPOSISI RAWAT INAP', visit, rs, [
        ('1. IDENTITAS PASIEN', _identitas(visit) + [
            ('Unit Asal', _unit_asal(visit)),
            ('Penjamin', _kosong(_label('penjamin', _draf(workflow, 1).get('penjamin'))))]),
        ('2. RINGKASAN TEMUAN KLINIS &amp; TANDA VITAL', [
            ('Keluhan', _kosong(draf3.get('anamnesis_rps'))),
            ('Tanda vital akhir', _ttv_akhir_teks(draf10)),
            ('Kondisi akhir', _kosong(_label('kondisi_akhir_bedah', draf10.get('kondisi_akhir_bedah'))))]),
        ('3. DIAGNOSIS KERJA', f'{diagnosis}' + (f' (ICD-10: {kode})' if kode else '')),
        ('4. KEPUTUSAN DISPOSISI', [
            ('Disposisi', 'Rawat Inap / Admisi dan Persiapan Operasi'),
            ('Prioritas / klasifikasi', _kosong(urgensi)),
            ('Rencana tindak lanjut (Langkah 9)',
             _kosong(_label('rencana_tindak_lanjut_bedah', draf9.get('rencana_tindak_lanjut_bedah')))),
            ('Hak kelas dan ruang tujuan', 'Ditetapkan oleh admisi saat penempatan tempat tidur.'),
            ('DPJP', visit.dpjp or '-')]),
        ('5. INSTRUKSI AWAL', _kosong(instruksi_pra_operasi(workflow), 'Sesuai instruksi DPJP pada rencana Langkah 9.')),
        *([('6. ASUHAN KEPERAWATAN (SDKI, SLKI, SIKI)', asuhan)] if asuhan else []),
    ], ('Petugas / Perawat Pemberi Disposisi', 'DPJP'))


def _rujukan(visit, workflow, rs):
    draf3, draf10 = _draf(workflow, 3), _draf(workflow, 10)
    diagnosis, kode = _diagnosis(visit, workflow)
    p = visit.pasien
    return _bangun('SURAT RUJUKAN EKSTERNAL', visit, rs, [
        ('1. TUJUAN RUJUKAN', [('Rumah sakit / fasilitas tujuan', _kosong(draf10.get('disposisi_rs_tujuan'))),
                               ('Kategori', 'Rujukan Gawat Darurat / Cito'
                                if _draf(workflow, 8).get('klasifikasi_urgensi_bedah') == 'OPERASI_CITO'
                                else 'Rujukan spesialistik terencana')]),
        ('2. IDENTITAS PASIEN', _identitas(visit) + [('No. Kartu JKN', p.no_bpjs or '-')]),
        ('3. ANAMNESIS &amp; TANDA VITAL', [('Keluhan', _kosong(draf3.get('anamnesis_rps'))),
                                            ('Tanda vital saat dirujuk', _ttv_akhir_teks(draf10))]),
        ('4. DIAGNOSIS KERJA', f'{diagnosis}' + (f' (ICD-10: {kode})' if kode else '')),
        ('5. ALASAN RUJUKAN', _kosong(draf10.get('disposisi_alasan'))),
        ('6. KONDISI STABILISASI &amp; TINDAKAN', _kosong(draf10.get('disposisi_stabilisasi'))),
    ], ('Dokter yang Merujuk', 'DPJP'))


def _ya_tidak(nilai, kosong='Belum dinilai'):
    return kosong if nilai is None else ('Ya' if nilai else 'Tidak')


def _pilihan(pilihan, kode):
    """Label pilihan dari konstanta model; ``≥`` diganti ``>=`` karena font bawaan PDF tidak memilikinya."""
    return _kosong(dict(pilihan).get(kode, kode), '-').replace('≥', '>=')


def _nama_user(user):
    return (user.get_full_name() or user.get_username()) if user is not None else '-'


def _asesmen_model_bagian(a, draf):
    from pasien import ibs_models as im

    komorbid = [dict(im.KOMORBID_CHOICES).get(k, k) for k in (a.komorbid or [])]
    if a.komorbid_lain:
        komorbid.append(a.komorbid_lain)
    if a.riwayat_operasi_ada:
        riwayat = ', '.join(b for b in (a.riwayat_operasi_jenis, a.riwayat_operasi_tahun) if b) or 'Ya'
    else:
        riwayat = _ya_tidak(a.riwayat_operasi_ada)
    komplikasi = _pilihan(im.KOMPLIKASI_ANESTESI_CHOICES, a.riwayat_komplikasi)
    if a.riwayat_komplikasi_lain:
        komplikasi = f'{komplikasi}: {a.riwayat_komplikasi_lain}'
    waktu = '%d/%m/%Y %H:%M'
    gcs = (f'E{_kosong(a.gcs_e)} V{_kosong(a.gcs_v)} M{_kosong(a.gcs_m)}')
    return [
        ('B. RIWAYAT, KOMORBID, STATUS PUASA &amp; TANDA VITAL', [
            ('Riwayat operasi/anestesi', riwayat),
            ('Komplikasi anestesi sebelumnya', komplikasi),
            ('Komorbid', ', '.join(komorbid) or '-'),
            ('Alergi', _kosong(_label('alergi_status_bedah', draf[3].get('alergi_status_bedah')))),
            ('Antikoagulan / antiplatelet', _kosong(_label('antikoagulan_status', draf[3].get('antikoagulan_status')))),
            ('Makan padat terakhir', _tgl(a.puasa_padat_terakhir, waktu)),
            ('Cairan bening terakhir', _tgl(a.puasa_cair_terakhir, waktu)),
            ('Memenuhi syarat puasa', _ya_tidak(a.puasa_memenuhi)),
            ('Tanda vital', _ttv_teks(draf[4]))]),
        ('C. PEMERIKSAAN FISIK &amp; PENILAIAN PRA-ANESTESI', [
            ('GCS', gcs),
            ('Jalan napas paten', _ya_tidak(a.jalan_napas_paten)),
            ('Mallampati', _pilihan(im.MALLAMPATI_CHOICES, a.mallampati)),
            ('Gigi palsu / perhiasan', _pilihan(im.GIGI_PALSU_CHOICES, a.gigi_palsu_perhiasan)),
            ('Bunyi jantung', _pilihan(im.BUNYI_JANTUNG_CHOICES, a.bunyi_jantung)),
            ('Suara napas', _pilihan(im.SUARA_NAPAS_CHOICES, a.suara_napas)),
            ('METs', _pilihan(im.METS_CHOICES, a.mets)),
            ('Riwayat mudah memar/perdarahan', _ya_tidak(a.riwayat_perdarahan)),
            ('Caprini (risiko VTE)', _pilihan(im.CAPRINI_CHOICES, a.caprini))]),
        ('D. PENUNJANG &amp; KESIMPULAN', [
            ('Hb', _kosong(a.lab_hb)), ('Leukosit', _kosong(a.lab_leukosit)),
            ('Trombosit', _kosong(a.lab_trombosit)), ('GDS', _kosong(a.lab_gds)),
            ('PT / APTT / INR', _kosong(a.lab_pt_aptt_inr)), ('Ur / Cr', _kosong(a.lab_ur_cr)),
            ('EKG / Ro / USG', _kosong(a.lab_penunjang_teks)),
            ('Klasifikasi ASA', _pilihan(im.ASA_CHOICES, a.asa)),
            ('Kesimpulan', _pilihan(im.KESIMPULAN_PRABEDAH_CHOICES, a.kesimpulan)),
            ('Rencana persiapan', _kosong(a.rencana_persiapan))]),
    ]


def _asesmen_pra_bedah(visit, workflow, rs):
    from pasien.ibs_models import AsesmenPraBedah

    draf = {n: _draf(workflow, n) for n in range(1, 11)}
    diagnosis, kode = _diagnosis(visit, workflow)
    jadwal = _jadwal(visit)
    asesmen = (AsesmenPraBedah.objects.select_related('pengkaji', 'dpjp').filter(jadwal=jadwal).first()
               if jadwal is not None else None)
    identitas = ('A. IDENTITAS PASIEN &amp; KUNJUNGAN', _identitas(visit) + [
        ('Unit asal', _unit_asal(visit)),
        ('Diagnosis pra-operasi', diagnosis + (f' (ICD-10: {kode})' if kode else '')),
        ('Rencana tindakan', jadwal.tindakan_nama if jadwal is not None else 'Belum ada jadwal operasi'),
        ('Sisi', _kosong(_label('lateralitas_diagnosis', draf[8].get('lateralitas_diagnosis'))))])
    judul = 'ASESMEN PRA-BEDAH (PRE-OPERATIVE ASSESSMENT)'
    if asesmen is not None:
        waktu = '%d/%m/%Y %H:%M'
        return _bangun(judul, visit, rs, [identitas, *_asesmen_model_bagian(asesmen, draf)],
                       ttd_isi=(('Pengkaji', [('Nama pengkaji', _nama_user(asesmen.pengkaji)),
                                              ('Timestamp', _tgl(asesmen.pengkaji_at, waktu))]),
                                ('DPJP', [('Nama DPJP', _nama_user(asesmen.dpjp)),
                                          ('Timestamp', _tgl(asesmen.dpjp_at, waktu))])))
    identitas[1].append(('Status asesmen', 'Asesmen pra-bedah belum diisi'))
    return _bangun(judul, visit, rs, [
        identitas,
        ('B. ANAMNESIS TERFOKUS &amp; TANDA VITAL', [
            ('Keluhan dan riwayat', _kosong(draf[3].get('anamnesis_rps'))),
            ('Alergi', _kosong(_label('alergi_status_bedah', draf[3].get('alergi_status_bedah')))),
            ('Antikoagulan / antiplatelet', _kosong(_label('antikoagulan_status', draf[3].get('antikoagulan_status')))),
            ('Tanda vital', _ttv_teks(draf[4]))]),
        ('C. PEMERIKSAAN FISIK &amp; STATUS LOKALIS', [
            ('Keadaan umum', _kosong(_label('keadaan_umum_bedah', draf[6].get('keadaan_umum_bedah')))),
            ('Inspeksi', _kosong(_label('lokalis_look', draf[6].get('lokalis_look')))),
            ('Palpasi dan gerak', _kosong(_label('lokalis_feel_move', draf[6].get('lokalis_feel_move')))),
            ('Perfusi perifer', _kosong(_label('perfusi_bedah', draf[6].get('perfusi_bedah'))))]),
        ('D. PENUNJANG &amp; KESIMPULAN', [
            ('Catatan penunjang', _kosong(draf[7].get('penunjang_catatan'))),
            ('Klasifikasi kasus', _kosong(_label('klasifikasi_urgensi_bedah', draf[8].get('klasifikasi_urgensi_bedah')))),
            ('Indikasi', _kosong(draf[8].get('indikasi_klasifikasi'))),
            ('Rencana tindak lanjut', _kosong(_label('rencana_tindak_lanjut_bedah',
                                                    draf[9].get('rencana_tindak_lanjut_bedah'))))]),
    ], ('Perawat / Tenaga Kesehatan Pengkaji', 'DPJP Bedah'))


_BUILDER = {'DISPOSISI_RANAP': _disposisi_ranap, 'RUJUKAN_EKSTERNAL': _rujukan,
            'ASESMEN_PRA_BEDAH': _asesmen_pra_bedah}


def bangun_pdf(kode, visit, workflow, rs):
    return _BUILDER[kode](visit, workflow, rs)


def bangun_laporan_tindakan(tindakan, visit, rs):
    """Laporan satu tindakan bedah minor: bukti pelaksanaan (mini time-out, BMHP, pesanan PA)."""
    kosong = 'Tidak dicatat'
    ya_tidak = lambda nilai: 'Ya' if nilai else 'Tidak'  # noqa: E731
    petugas = tindakan.timeout_oleh
    nama_petugas = (petugas.get_full_name() or petugas.get_username()) if petugas is not None else kosong
    if tindakan.invasif:
        timeout = [
            ('Benar Pasien', ya_tidak(tindakan.timeout_pasien)),
            ('Benar Tindakan', ya_tidak(tindakan.timeout_tindakan)),
            ('Benar Sisi / Lokasi', ya_tidak(tindakan.timeout_sisi)),
            ('Kesiapan Alat / BMHP', ya_tidak(tindakan.timeout_alat)),
            ('Waktu mini time-out', _tgl(tindakan.timeout_at, '%d/%m/%Y %H:%M') if tindakan.timeout_at else kosong),
            ('Petugas mini time-out', nama_petugas)]
    else:
        timeout = [('Mini time-out', 'Tidak diwajibkan (tindakan non-invasif)')]
    bmhp = [(p.produk.nama, f'{p.jumlah.normalize():f}') for p in tindakan.pemakaian.select_related('produk')]
    pesanan = tindakan.pesanan_pa
    if pesanan is not None:
        item = pesanan.catalogue_item.nama if pesanan.catalogue_item_id else kosong
        pa = [('Pemeriksaan', item), ('Status pesanan', pesanan.get_status_display())]
    else:
        pa = [('Pesanan PA', 'Tidak ada')]
    return _bangun('LAPORAN TINDAKAN BEDAH MINOR', visit, rs, [
        ('1. IDENTITAS PASIEN', _identitas(visit)),
        ('2. TINDAKAN', [
            ('Tindakan', tindakan.master.nama),
            ('Kode ICD-9-CM', f'{tindakan.icd9.kode}, {tindakan.icd9.nama}' if tindakan.icd9_id else kosong),
            ('Sisi', _kosong(tindakan.get_sisi_display() if tindakan.sisi else '', kosong)),
            ('Regio tubuh', _kosong(tindakan.regio, kosong)),
            ('Jumlah tindakan / lesi', str(tindakan.jumlah_lesi)),
            ('Tanggal dicatat', _tgl(tindakan.created_at, '%d/%m/%Y %H:%M'))]),
        ('3. MINI TIME-OUT', timeout),
        ('4. PELAKSANA', [
            ('Pelaksana', tindakan.get_pelaksana_display()),
            ('Supervisor', _kosong(tindakan.supervisor_nama, kosong))]),
        ('5. BMHP TERPAKAI', bmhp or [('BMHP', 'Tidak ada')]),
        ('6. PESANAN PATOLOGI ANATOMI', pa),
        ('7. CATATAN', _kosong(tindakan.catatan, kosong)),
    ], ('Pelaksana Tindakan', 'DPJP'))


def bangun_laporan_insiden(insiden, visit, rs):
    """Laporan insiden unit untuk satu kunjungan: isi dibaca apa adanya dari ``InsidenKeselamatan``."""
    kosong = 'Tidak dicatat'
    waktu = insiden.waktu_kejadian.strftime('%H:%M') if insiden.waktu_kejadian else kosong
    return _bangun('LAPORAN INSIDEN UNIT', visit, rs, [
        ('1. IDENTITAS PASIEN', _identitas(visit)),
        ('2. KEJADIAN', [
            ('Jenis insiden', insiden.get_jenis_insiden_display()),
            ('Tanggal kejadian', _tgl(insiden.tanggal_kejadian)),
            ('Waktu kejadian', waktu),
            ('Lokasi', insiden.lokasi_kejadian),
            ('Tingkat keparahan', insiden.get_tingkat_keparahan_display()),
            ('Pasien terpapar', 'Ya' if insiden.pasien_terpapar else 'Tidak')]),
        ('3. DESKRIPSI KEJADIAN', _kosong(insiden.deskripsi_kejadian, kosong)),
        ('4. TINDAKAN SEGERA', _kosong(insiden.tindakan_segera, kosong)),
        ('5. STATUS INVESTIGASI', [('Status', insiden.get_status_investigasi_display())]),
    ], ('Pelapor', 'DPJP'))


# ── RM lengkap (G8) ──────────────────────────────────────────────────────────
def cppt_bertanda_tangan(visit):
    """Setiap CPPT bertanda tangan; yang belum diverifikasi (atau diverifikasi ulang) ditandai.

    Catatan beraddendum dicetak dengan isi asal, lalu tiap addendum beserta alasannya.
    """
    from pasien.models import VerifikasiCppt
    from pasien.services.professional_cppt import FIELDS
    from pasien.services.professional_presentation import LABELS, lengkapi_catatan_bedah

    notes = [n for n in snapshot_professional_care(visit).get('notes', [])
             if n.get('status') == 'SIGNED' and n.get('format_code') in FIELDS]
    lengkapi_catatan_bedah(notes)
    pernah_diverifikasi = set(VerifikasiCppt.objects.filter(revision__note__kunjungan=visit)
                              .values_list('revision__note_id', flat=True))
    hasil = []
    for note in notes:
        verifikasi = note.get('verification')
        isi = note.get('content') or {}
        if note['addendum']:
            baris = [(butir['label'], butir['value']) for butir in note['fields']]
            for blok in note['addendum']:
                nama = f'Addendum {blok["nomor"]}'
                baris.append((nama, f'{blok["oleh"]}, {blok["waktu"]}. Alasan koreksi: {blok["alasan"]}'))
                baris += [(f'{nama}: {butir["label"]}', butir['value']) for butir in blok['isian']]
        else:
            baris = [(LABELS[k], isi.get(k) or '-') for k in FIELDS[note['format_code']]]
        if isi.get('instruksi'):
            baris.append(('Peran pencatat',
                          f'Entri atas instruksi/delegasi: {isi["instruksi"]["pemberi_nama"]}'))
        if verifikasi:
            status = verifikasi.get('verifier_name') or '-'
        elif note.get('id') in pernah_diverifikasi:
            status = 'Belum diverifikasi ulang DPJP'
        else:
            status = 'Belum diverifikasi DPJP'
        baris.append(('Diverifikasi DPJP', status))
        hasil.append((f'{note["format_code"]} oleh {note.get("author_name") or "-"}', baris))
    return hasil


def consent_tindakan_terekam(visit):
    """``[(judul, baris)]`` persetujuan dan penolakan tindakan poli yang ditandatangani di layar."""
    hasil = []
    for rekam in visit.consent_tindakan.prefetch_related('ttd'):
        keputusan = 'Penolakan' if rekam.penolakan else 'Persetujuan'
        pemberi = f'{rekam.pemberi} ({rekam.hubungan})' if rekam.hubungan else rekam.pemberi
        baris = [('Pemberi keputusan', pemberi), ('Dokter pemberi informasi', rekam.pemberi_info),
                 ('Saksi', rekam.saksi or '-')]
        if rekam.penolakan:
            baris.append(('Alasan penolakan', rekam.alasan_penolakan or 'tidak disebutkan'))
        baris.append(('Waktu', f'{timezone.localtime(rekam.diberikan_at):%d/%m/%Y %H:%M} WIB'))
        baris.append(('Tanda tangan di layar',
                      ', '.join(sorted(t.get_penanda_display() for t in rekam.ttd.all()))))
        hasil.append((f'{keputusan} tindakan: {rekam.isi.get("tindakan") or "-"}', baris))
    return hasil


def _nilai_tampil(item, nilai):
    if isinstance(nilai, dict):
        return '; '.join(f'{k}: {v}' for k, v in nilai.items() if v not in (None, '', []))
    if isinstance(nilai, (list, tuple)):
        return _label(item.name, list(nilai)) if item.choices else ', '.join(str(v) for v in nilai)
    return _label(item.name, nilai) if item.choices else str(nilai)


#: Isian Langkah 9 yang dicetak di bagian "Asuhan Terstruktur" (bernama), bukan sebagai kamus mentah.
_ASUHAN_TERSTRUKTUR = ('asuhan_keperawatan', 'asuhan_gizi', 'asuhan_farmasi', 'sumber_isian')
_SUMBER_LABEL = {'MANUAL': 'Manual', 'MASTER': 'Master', 'AI': 'Saran AI'}
_SUMBER_ISIAN_LABEL = {
    'sdki_kode': 'SDKI', 'slki_kode': 'SLKI', 'siki_kode': 'SIKI', 'idnt_kode': 'IDNT',
    'drp_masalah': 'Masalah DRP', 'drp_penyebab': 'Penyebab DRP',
}


def _kode_nama(entri):
    """``kode - nama``; tanpa nama di master dicetak kodenya apa adanya."""
    if not entri:
        return ''
    nama = entri.get('nama') or ''
    teks = f'{entri["kode"]} - {nama}' if nama else str(entri['kode'])
    return teks + (' (perlu verifikasi)' if entri.get('perlu_verifikasi') else '')


def asuhan_terstruktur_baris(draf9):
    """Baris cetak asuhan Langkah 9 dengan nama dari master; kosong bila belum ada isian."""
    from pasien.services import asuhan_bedah

    r = asuhan_bedah.ringkasan(draf9)
    sumber = '; '.join(
        f'{_SUMBER_ISIAN_LABEL[n]}: {_SUMBER_LABEL.get(a, a)}'
        for n, a in r['sumber'].items() if n in _SUMBER_ISIAN_LABEL and a)
    baris = [
        ('Diagnosis keperawatan (SDKI)', _kode_nama(r['keperawatan']['sdki'])),
        ('Luaran (SLKI)', _kode_nama(r['keperawatan']['slki'])),
        ('Intervensi (SIKI)', _kode_nama(r['keperawatan']['siki'])),
        ('Diagnosis gizi (IDNT)', _kode_nama(r['gizi']['idnt'])),
        ('Etiologi (E)', r['gizi']['etiologi']),
        ('Tanda dan gejala (S)', r['gizi']['tanda_gejala']),
        ('Pernyataan PES', r['gizi']['pes']),
        ('Masalah DRP', _kode_nama(r['farmasi']['masalah'])),
        ('Penyebab DRP', _kode_nama(r['farmasi']['penyebab'])),
        ('Catatan farmasi', r['farmasi']['catatan']),
        ('Sumber isian', sumber),
    ]
    return [(label, nilai) for label, nilai in baris if nilai]


def asuhan_ppa_baris(visit):
    """Catatan asuhan Langkah 8 yang aktif, tiap catatan diawali profesi dan masalahnya."""
    from pasien.asuhan_models import PROFESI_ASUHAN, STATUS_ASUHAN
    from pasien.services import asuhan_ppa

    profesi_label, status_label = dict(PROFESI_ASUHAN), dict(STATUS_ASUHAN)
    belum = asuhan_ppa.drp_belum_ditinjau()
    baris = []
    for profesi, catatan in asuhan_ppa.untuk_layar(visit, None).items():
        for butir in catatan:
            masalah = asuhan_ppa.judul(butir, belum)
            baris.append((profesi_label[profesi], f'{masalah} [{status_label[butir["status"]]}]'))
            baris += asuhan_ppa.rincian(butir, belum)
            jejak = [f'{butir["dicatat_oleh"]}, {_tgl(butir["dicatat_at"], "%d/%m/%Y %H:%M")}',
                     f'sumber {_SUMBER_LABEL.get(butir["sumber"], butir["sumber"])}']
            if butir['disetujui_oleh']:
                jejak.append(f'disetujui {butir["disetujui_oleh"]}')
            if butir['diubah_at']:
                jejak.append(f'diubah {butir["diubah_oleh"]}, '
                             f'{_tgl(butir["diubah_at"], "%d/%m/%Y %H:%M")}')
            baris.append(('Dicatat', '; '.join(jejak)))
    return baris


def penunjang_jejak_waktu_baris(visit):
    """Jejak waktu tiap order penunjang untuk PDF RM lengkap; nilai kosong dicetak ``-``."""
    from pasien.models import OrderPenunjang

    waktu = '%d/%m/%Y %H:%M'
    baris = []
    for order in OrderPenunjang.objects.filter(kunjungan=visit).order_by('created_at', 'pk'):
        t_order = _tgl(order.created_at, waktu) if order.created_at else '-'
        t_terima = _tgl(order.diterima_at, waktu) if order.diterima_at else '-'
        t_valid = _tgl(order.result_recorded_at, waktu) if order.result_recorded_at else '-'
        ringkas = (f'Order: {t_order} | Diterima: {t_terima} | Tervalidasi: {t_valid} | '
                   f'Status: {order.get_status_display()}')
        baris.append((escape(order.nama_pemeriksaan), ringkas))
    return baris


def resep_jejak_waktu_baris(visit):
    """Jejak waktu resep elektronik untuk PDF RM lengkap (PKPO 5 & 6); nilai kosong dicetak ``-``."""
    from pasien.services.resep_tagihan import ringkasan_resep

    waktu = '%d/%m/%Y %H:%M'
    baris = []
    for resep in ringkasan_resep(visit, penerimaan=True):
        if resep['status'] == 'Draft Dokter':
            continue
        t_order = _tgl(resep['waktu_order'], waktu) if resep['waktu_order'] else '-'
        t_terima = _tgl(resep['waktu_diterima_apoteker'], waktu) if resep['waktu_diterima_apoteker'] else '-'
        if resep['waktu_telaah_apoteker']:
            t_telaah = f"{_tgl(resep['waktu_telaah_apoteker'], waktu)} ({resep['telaah_label']})"
        else:
            t_telaah = '-'
        t_serah = _tgl(resep['waktu_serah_terima'], waktu) if resep['waktu_serah_terima'] else '-'
        ringkas = (
            f'Order: {t_order} | Diterima: {t_terima} | Telaah apoteker: {t_telaah} | '
            f'Serah terima: {t_serah} | Status: {resep["status"]} | '
            f'Tagihan: Rp {resep["total_tagihan"]}'
        )
        baris.append((escape(resep['no_resep']), escape(ringkas)))
    return baris


def bangun_rm_lengkap(visit, workflow, rs):
    """Seluruh langkah terisi, CPPT bertanda tangan, dan persetujuan tindakan."""
    from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

    bagian = [('IDENTITAS PASIEN', _identitas(visit) + [('DPJP', visit.dpjp or '-')])]
    for nomor, spec in RAJAL_BEDAH_STEPS.items():
        draf = _draf(workflow, nomor)
        baris = []
        for item in spec.fields:
            nilai = draf.get(item.name)
            if nilai in (None, '', [], {}) or (nomor == 9 and item.name in _ASUHAN_TERSTRUKTUR):
                continue
            tampil = _nilai_tampil(item, nilai)
            if tampil:
                baris.append((item.label or item.name, tampil))
        if baris:
            bagian.append((escape(f'Langkah {nomor}: {spec.title}'), baris))
        if nomor == 7 and (jejak := penunjang_jejak_waktu_baris(visit)):
            bagian.append(('Jejak Waktu Pemeriksaan Penunjang', jejak))
        if nomor == 8 and (asuhan := asuhan_ppa_baris(visit)):
            bagian.append(('Asuhan Terstruktur (Langkah 8)', asuhan))
        if nomor == 9 and (asuhan := asuhan_terstruktur_baris(draf)):
            bagian.append(('Asuhan Terstruktur (Langkah 9)', asuhan))
        if nomor == 9 and (resep := resep_jejak_waktu_baris(visit)):
            bagian.append(('Jejak Waktu Resep Elektronik (PKPO 5 & 6)', resep))
    for judul, baris in cppt_bertanda_tangan(visit):
        bagian.append((escape(f'CPPT {judul}'), baris))
    bagian += [(escape(judul), baris) for judul, baris in consent_tindakan_terekam(visit)]
    return _bangun('REKAM MEDIS RAWAT JALAN LENGKAP POLI BEDAH', visit, rs, bagian,
                   ('Petugas Rekam Medis', 'DPJP'))
