"""Bukti edukasi terstruktur Langkah 8 (F5.5, matriks S8-L2-02).

Satu pembangun data dipakai oleh dua ekspor — PDF (``pasien/pdf_utils.py``)
dan halaman cetak (``templates/pasien/cetak_edukasi_kardio.html``) — supaya
keduanya tidak dapat menyimpang.

**Tanda tangan.** Matriks menuntut bukti bertanda tangan pasien/keluarga dan
edukator. Yang disimpan sistem adalah **nama** kedua pihak plus **cap waktu**
persetujuan; tidak ada gambar tanda tangan yang dikarang. Karena itu PDF
menyebut secara eksplisit bahwa cap waktu elektronik adalah buktinya, bukan
menampilkan tanda tangan palsu.

**Kelengkapan.** Bila edukasi belum dipilih, ekspor tetap dapat dibuat tetapi
dinyatakan belum lengkap — bukan dokumen kosong yang tampak sah.
"""
from django.utils import timezone

from pasien import schemas_bedah as _sb
from pasien.workflow_schemas import EDUKASI_KARDIO_CHOICES, EDUKASI_KARDIO_LABELS


def edukasi_proof(visit, workflow, *, timestamp=None, edukator=None):
    """Data bukti edukasi untuk satu episode; murni baca, tanpa tulisan DB."""
    from klinis.services.ai_bedah_draf import untuk_cetak

    from .poli_rencana import nilai_rencana

    draft = nilai_rencana(workflow.draft_payload) if workflow is not None else {}
    bedah = getattr(workflow, 'service_line', None) == _sb.RAJAL_BEDAH_SERVICE_LINE
    if bedah:
        pilihan, label = _sb.CHOICES['edukasi_topik_bedah'], _sb.LABELS['edukasi_topik_bedah']
        kunci_topik = 'edukasi_topik_bedah'
    else:
        pilihan, label, kunci_topik = EDUKASI_KARDIO_CHOICES, EDUKASI_KARDIO_LABELS, 'edukasi'
    selected = [code for code in (draft.get(kunci_topik) or []) if code in pilihan]
    # Ekspor bertanda tangan menamai akun yang menandatangani sebagai edukator.
    edukator = edukator or getattr(workflow, 'updated_by', None)
    dpjp_text = visit.dpjp or ''
    return {
        # Poli Bedah: draf bantuan AI yang sudah ditinjau dan disetujui.
        'draf_ai': untuk_cetak(visit, workflow) if bedah else [],
        'pasien': visit.pasien,
        'kunjungan': visit,
        'edukasi': [{'code': code, 'label': label[code]} for code in selected],
        # Seluruh materi matriks dengan penanda diberikan/belum, supaya dokumen
        # bukti dapat dinilai kelengkapannya tanpa membaca kode program.
        'materi': [
            {'code': code, 'label': label[code], 'given': code in selected}
            for code in pilihan
        ],
        'edukasi_lengkap': len(selected) == len(pilihan),
        'poli_label': 'Poli Bedah' if bedah else 'Poli Jantung',
        # Metode, teach-back (KE 5), dan hubungan penerima hanya dicatat pada Poli Bedah.
        'metode': [_sb.LABELS['edukasi_metode_bedah'][c]
                   for c in (draft.get('edukasi_metode_bedah') or [])
                   if c in _sb.LABELS['edukasi_metode_bedah']] if bedah else [],
        'teach_back': _sb.LABELS['edukasi_teachback_bedah'].get(
            draft.get('edukasi_teachback_bedah'), '') if bedah else '',
        'hubungan': (draft.get('edukasi_hubungan') or '') if bedah else '',
        'penerima': draft.get('edukasi_penerima') or visit.pasien.nama_lengkap,
        'edukator_nama': (
            (edukator.get_full_name() or edukator.username) if edukator else (dpjp_text or '-')
        ),
        'edukator_profesi': getattr(getattr(edukator, 'profile', None), 'profesi', '') or '',
        'cap_waktu': timestamp or timezone.now(),
        'catatan': draft.get('rencana_terapi') or '',
    }


def ekspor_bukti_bertanda_tangan(visit, workflow, actor, ttd_penerima, ttd_edukator):
    """Buat PDF bukti edukasi bertanda tangan dan simpan sebagai lampiran terbatas.

    Kedua gambar divalidasi sama dengan TTE CPPT (PNG/JPEG kanvas, maks 512 KB).
    PDF disimpan lewat jalur ``store_attachment`` (hash, magic bytes, penyimpanan
    privat) sehingga hanya akun dengan hak baca episode yang dapat mengunduhnya.
    Bila ada baris ``KorelasiEpAsesmen`` kategori KE untuk episode ini, catatannya
    ditambah rujukan lampiran; status EP tidak diubah (itu verifikasi manusia).
    """
    import hashlib

    from django.core.exceptions import ValidationError
    from django.core.files.uploadedfile import SimpleUploadedFile

    from akreditasi.models import AuditLog
    from pasien.models import BuktiEdukasi
    from pasien.pdf_utils import generate_edukasi_kardio_pdf
    from .igd_attachments import store_attachment
    from .professional_cppt import ttd_decode

    raw_penerima, hash_penerima = ttd_decode(ttd_penerima)
    raw_edukator, hash_edukator = ttd_decode(ttd_edukator)
    proof = edukasi_proof(visit, workflow, edukator=actor)
    if not proof['edukasi']:
        raise ValidationError('Pilih materi edukasi pada Langkah 9 sebelum mengekspor bukti.')
    pdf = generate_edukasi_kardio_pdf(
        visit.pk, ttd_penerima=raw_penerima, ttd_edukator=raw_edukator, edukator=actor)
    nama = f'Bukti_Edukasi_{visit.no_kunjungan}.pdf'
    berkas = SimpleUploadedFile(nama, pdf, content_type='application/pdf')
    hasil = store_attachment(visit, workflow, actor, {
        'jenis': 'LAINNYA', 'filename': nama, 'size': len(pdf),
        'sha256': hashlib.sha256(pdf).hexdigest(),
    }, berkas)
    from pasien.models import LampiranAsesmen
    lampiran = LampiranAsesmen.objects.get(pk=hasil['attachment_id'])
    bukti = BuktiEdukasi.objects.create(
        kunjungan=visit, lampiran=lampiran, penerima_nama=proof['penerima'][:150],
        edukator=actor, ttd_penerima_hash=hash_penerima, ttd_edukator_hash=hash_edukator,
        cap_waktu=proof['cap_waktu'],
    )
    rujukan = f'Bukti edukasi bertanda tangan: lampiran #{lampiran.pk} ({proof["cap_waktu"]:%d/%m/%Y %H:%M}).'
    for baris in visit.korelasi_ep.filter(standard_item__category__code='KE'):
        baris.catatan = (baris.catatan + '\n' if baris.catatan else '') + rujukan
        baris.save(update_fields=['catatan'])
    AuditLog.objects.create(user=actor, aksi='CREATE', model_name='BuktiEdukasi',
                            object_repr=f'Bukti edukasi #{bukti.pk}',
                            detail=f'lampiran={lampiran.pk}; ttd_penerima={hash_penerima[:12]}; ttd_edukator={hash_edukator[:12]}')
    return {'bukti_id': bukti.pk, 'lampiran_id': lampiran.pk}
