"""Alur lanjutan Poli Bedah dari klasifikasi kasus dan urgensi (Langkah 8, dokumen v2.3).

Klasifikasi disimpan di draf Langkah 8; modul ini hanya membaca dan menurunkan alur yang
terbuka, sehingga tidak ada kolom baru dan perubahan klasifikasi langsung mengganti alur.
``aktif`` menamai alur yang dibuka; form IBS (Fase 4) dan alur tindakan poli (Fase 5)
membaca nama yang sama.
"""
from pasien import schemas_bedah as _sb
from pasien.schemas_bedah import rencana_diizinkan  # noqa: F401  (diekspor untuk pemanggil layanan)

KLASIFIKASI_CITO = 'OPERASI_CITO'


def klasifikasi_urgensi(workflow):
    """Kode klasifikasi tersimpan di Langkah 8, atau ``None`` bila belum/ tidak dikenal."""
    data = ((getattr(workflow, 'draft_payload', None) or {}).get('8')) or {}
    kode = data.get('klasifikasi_urgensi_bedah')
    return kode if kode in _sb.URGENSI_ALUR else None


def pemicu_alur(workflow):
    """Alur yang terbuka untuk satu episode Bedah; murni baca, tanpa tulisan DB."""
    kode = klasifikasi_urgensi(workflow)
    if kode is None:
        return {'klasifikasi': None, 'label': '', 'fokus_asuhan': '', 'pemicu': [], 'aktif': (),
                'prioritas_tinggi': False, 'bisa_transfer_igd': False, 'rencana_default': ''}
    alur = _sb.URGENSI_ALUR[kode]
    cito = kode == KLASIFIKASI_CITO
    return {
        'klasifikasi': kode,
        'label': _sb.LABELS['klasifikasi_urgensi_bedah'][kode],
        'fokus_asuhan': alur['fokus'],
        'pemicu': list(alur['pemicu']),
        'aktif': alur['aktif'],
        'prioritas_tinggi': cito,
        'bisa_transfer_igd': cito,
        'rencana_default': alur['rencana_default'],
    }


def _langkah(workflow, nomor):
    return ((getattr(workflow, 'draft_payload', None) or {}).get(str(nomor))) or {}


def _bedah(workflow):
    return getattr(workflow, 'service_line', None) == _sb.RAJAL_BEDAH_SERVICE_LINE


def instruksi_pra_operasi(workflow):
    """Instruksi penghentian/penyesuaian obat pra-operasi untuk dicetak, atau ``''``."""
    if not _bedah(workflow):
        return ''
    data = _langkah(workflow, 9)
    if data.get('terapi_status_bedah') != _sb.PENGHENTIAN_OBAT:
        return ''
    return (data.get('instruksi_penghentian_obat') or '').strip()


def peringatan_antikoagulan(workflow):
    """Peringatan bila pasien memakai antikoagulan/antiplatelet, operasinya terencana, dan
    instruksi penghentian belum dicatat. Hanya peringatan; tidak menahan penyimpanan."""
    tidak = {'perlu': False, 'obat': []}
    if not _bedah(workflow):
        return tidak
    riwayat = _langkah(workflow, 3)
    if riwayat.get('antikoagulan_status') not in ('ADA_PATUH', 'ADA_TIDAK_PATUH'):
        return tidak
    obat = [_sb.LABELS['obat_pengencer'][kode] for kode in (riwayat.get('obat_pengencer') or [])
            if kode in _sb.ANTIKOAGULAN_ANTIPLATELET]
    if not obat or klasifikasi_urgensi(workflow) not in _sb.URGENSI_WAJIB_INDIKASI:
        return tidak
    if instruksi_pra_operasi(workflow):
        return tidak
    return {'perlu': True, 'obat': obat}


def dokumen_pemicu(visit, workflow):
    """Dokumen yang dipicu rencana tindak lanjut Langkah 9; semua memakai route cetak yang ada.

    Rawat Inap memakai SPRI dan persetujuan rawat inap yang sudah ada; Rujuk Eksternal memakai
    resume rawat jalan bila resume sudah ada.
    """
    if not _bedah(workflow):
        return []
    rencana = _langkah(workflow, 9).get('rencana_tindak_lanjut_bedah')
    if rencana == _sb.RENCANA_RAWAT_INAP:
        return [{'label': 'Surat Perintah Rawat Inap (SPRI)', 'route': 'pasien:cetak_spri'},
                {'label': 'Persetujuan Rawat Inap', 'route': 'pasien:cetak_general_consent'}]
    if rencana == _sb.RENCANA_RUJUK_EKSTERNAL:
        from pasien.models import DischargeRecord
        if DischargeRecord.objects.filter(kunjungan=visit).exists():
            return [{'label': 'Resume Rawat Jalan', 'route': 'pasien:resume_pdf'}]
    return []


# ── Langkah 10: disposisi konsisten dengan klasifikasi dan rencana ─────────────

def disposisi_diizinkan(klasifikasi, rencana, kondisi):
    """Himpunan disposisi Langkah 10 yang konsisten dengan Langkah 8 dan 9.

    Rencana tindak lanjut yang terisi menentukan disposisi; bila belum terisi, klasifikasi yang
    menentukan. Kondisi akhir memburuk membuka jalur eskalasi (rawat inap atau rujuk keluar).
    """
    if rencana in _sb.DISPOSISI_PER_RENCANA:
        boleh = set(_sb.DISPOSISI_PER_RENCANA[rencana])
    else:
        boleh = set(_sb.DISPOSISI_PER_KLASIFIKASI.get(klasifikasi or None, ()))
    if kondisi == _sb.KONDISI_MEMBURUK:
        boleh |= _sb.DISPOSISI_ESKALASI
    return boleh


def galat_langkah10(values, draft=None):
    """Aturan lintas-field Langkah 10 (fungsi murni), ``{field: [pesan]}``.

    Peringatan TTV tidak masuk di sini: nilai di luar ambang tidak pernah memblokir simpan.
    """
    errors = {}

    def kosong(nama):
        return values.get(nama) in (None, '', [], {})

    disposisi = values.get('disposisi_bedah')
    if disposisi == 'RUJUK_ANTAR_POLI':
        from pasien.workflow_schemas import POLI_TUJUAN_BEDAH_CHOICES
        if values.get('disposisi_poli') not in POLI_TUJUAN_BEDAH_CHOICES:
            errors['disposisi_poli'] = ['Pilih poliklinik tujuan internal.']
        if kosong('disposisi_alasan'):
            errors['disposisi_alasan'] = ['Alasan konsultasi wajib diisi.']
    elif disposisi == 'RUJUK_KELUAR':
        for nama, pesan in (('disposisi_rs_tujuan', 'RS tujuan rujukan wajib diisi.'),
                            ('disposisi_alasan', 'Alasan rujukan wajib diisi.'),
                            ('disposisi_stabilisasi', 'Kondisi stabilisasi wajib diisi.')):
            if kosong(nama):
                errors[nama] = [pesan]
    if disposisi in _sb.CHOICES['disposisi_bedah']:
        draf = draft or {}
        klasifikasi = ((draf.get('8') or {}).get('klasifikasi_urgensi_bedah')) or None
        rencana = (draf.get('9') or {}).get('rencana_tindak_lanjut_bedah') or None
        boleh = disposisi_diizinkan(klasifikasi, rencana, values.get('kondisi_akhir_bedah'))
        if disposisi not in boleh:
            urut = [_sb.LABELS['disposisi_bedah'][k] for k in _sb.CHOICES['disposisi_bedah']
                    if k in boleh]
            errors['disposisi_bedah'] = [
                'Disposisi tidak sesuai dengan klasifikasi dan rencana tindak lanjut '
                f'(Langkah 8 dan 9). Yang sesuai: {"; ".join(urut)}.']
    insiden = values.get('insiden_mutu_bedah')
    if insiden and insiden != _sb.INSIDEN_TIDAK_ADA:
        for nama, label in (('insiden_kronologi_bedah', 'Kronologi insiden'),
                            ('insiden_tindak_lanjut_bedah', 'Tindak lanjut awal')):
            if kosong(nama):
                errors[nama] = [f'{label} wajib diisi bila ada insiden atau penundaan.']
    elif insiden == _sb.INSIDEN_TIDAK_ADA:
        for nama in ('insiden_kronologi_bedah', 'insiden_tindak_lanjut_bedah'):
            if not kosong(nama):
                errors[nama] = ['Hanya diisi bila ada insiden atau penundaan.']
    return errors


def payload_kanonik(payload):
    """Langkah 10 Bedah dalam kunci yang dibaca mesin finalisasi rawat jalan (tanpa DB).

    Mesin finalisasi menamai kondisi akhir, disposisi, dan insiden dengan kunci Jantung;
    Bedah memetakan pilihannya ke kunci itu supaya satu jalur penutupan melayani keduanya.
    Booking operasi menutup kunjungan sebagai pulang terjadwal (cabang tindakan elektif).
    """
    payload = dict(payload or {})
    hasil = dict(payload)
    hasil['kondisi_akhir_rajal'] = payload.get('kondisi_akhir_bedah')
    cabang = payload.get('disposisi_bedah')
    hasil['disposisi'] = 'TINDAKAN_ELEKTIF' if cabang == 'BOOKING_OPERASI' else cabang
    hasil['insiden_keselamatan'] = payload.get('insiden_mutu_bedah')
    return hasil


def galat_final(visit, workflow, payload):
    """Galat penutupan episode Bedah yang butuh basis data atau seluruh langkah, list teks."""
    return [pesan for _langkah, _isian, pesan in galat_final_rinci(visit, workflow, payload)]


def galat_final_rinci(visit, workflow, payload):
    """``galat_final`` beserta tempat memperbaikinya: ``[(langkah, isian atau None, pesan)]``."""
    galat = []
    langkah = payload or {}
    if langkah.get('kondisi_akhir_bedah') not in _sb.CHOICES['kondisi_akhir_bedah']:
        galat.append((10, 'kondisi_akhir_bedah',
                      'Kondisi akhir kunjungan wajib dipilih pada Langkah 10.'))
    if langkah.get('disposisi_bedah') not in _sb.CHOICES['disposisi_bedah']:
        galat.append((10, 'disposisi_bedah', 'Disposisi pasien wajib dipilih pada Langkah 10.'))
        return galat
    for isian, pesan in galat_langkah10(langkah, workflow.draft_payload).items():
        galat.extend((10, isian, teks) for teks in pesan)
    if langkah.get('disposisi_bedah') == 'BOOKING_OPERASI' and jadwal_aktif(visit) is None:
        galat.append((9, None, 'Booking operasi elektif menuntut jadwal operasi aktif dari form '
                               'IBS (Langkah 9).'))
    return galat


def jadwal_aktif(visit):
    """Jadwal operasi terjadwal terbaru kunjungan ini, atau ``None``."""
    from pasien.ibs_models import JadwalOperasi
    return (JadwalOperasi.objects.filter(kunjungan=visit, status='TERJADWAL')
            .order_by('-pk').first())


#: Dokumen per cabang disposisi Bedah (nama route cetak yang sudah ada; dokumen baru Fase 6.2
#: ditambahkan di ``pasien/services/bedah_dokumen.py``).
DOKUMEN_CABANG_BEDAH = {
    'PULANG': ('pasien:resume_pdf', 'pasien:cetak_skdp', 'pasien:poli_edukasi_pdf'),
    'BOOKING_OPERASI': ('pasien:resume_pdf', 'pasien:cetak_skdp', 'pasien:ibs_surat_pengantar',
                        'pasien:poli_edukasi_pdf'),
    'RAWAT_INAP': ('pasien:cetak_spri', 'pasien:cetak_general_consent'),
    'RUJUK_ANTAR_POLI': ('pasien:resume_pdf',),
    'RUJUK_KELUAR': ('pasien:resume_pdf',),
}


def dokumen_cabang(cabang):
    """Daftar nama route cetak untuk satu cabang disposisi Bedah."""
    return list(DOKUMEN_CABANG_BEDAH.get(cabang, ()))


ROUTE_LABEL = {
    'pasien:resume_pdf': 'Resume Rawat Jalan',
    'pasien:cetak_skdp': 'Surat Kontrol Pasca-Operasi (SKDP)',
    'pasien:poli_edukasi_pdf': 'Bukti Edukasi',
    'pasien:cetak_spri': 'Surat Pengantar Rawat Inap (SPRI)',
    'pasien:cetak_general_consent': 'Persetujuan Rawat Inap',
    'pasien:ibs_surat_pengantar': 'Surat Pengantar Operasi',
}


def tautan_cabang(visit, workflow):
    """Tautan dokumen yang sudah dapat dicetak untuk cabang disposisi Bedah episode ini."""
    cabang = ((workflow.draft_payload or {}).get('10') or {}).get('disposisi_bedah')
    discharge = getattr(visit, 'discharge', None)
    tautan = []
    for route in dokumen_cabang(cabang):
        if route == 'pasien:resume_pdf' and discharge is None:
            continue
        if route == 'pasien:cetak_skdp' and not getattr(discharge, 'skdp_nomor', ''):
            continue
        if route == 'pasien:ibs_surat_pengantar':
            from pasien.ibs_models import JadwalOperasi
            if not JadwalOperasi.objects.filter(kunjungan=visit).exclude(status='BATAL').exists():
                continue
        tautan.append({'label': ROUTE_LABEL.get(route, route), 'route': route})
    if visit.korelasi_ep.exists() or visit.tindakan_asesmen.exists():
        tautan.append({'label': 'Bukti Pelaksanaan EP (PDF)', 'route': 'pasien:poli_bukti_ep_pdf'})
    return tautan
