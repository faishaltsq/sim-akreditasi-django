"""Mutu, resume, dan kesiapan klaim Langkah 10 (Task 24).

Semua fungsi hanya membaca. Yang belum tercatat ditulis apa adanya sebagai
"belum tercatat": tidak ada angka, kode, atau nilai klinis yang dikarang.
GDMT hanya melaporkan kelompok obat yang memang ada pada resep; penilaian
kepatuhan klinis di luar itu bukan urusan modul ini.
"""
from decimal import Decimal

from pasien.models import DOOR_TO_ECG_TARGET_MINUTES
from pasien.workflow_schemas import EDUKASI_KARDIO_LABELS

BELUM = 'belum tercatat'

#: Label tampilan untuk kode status indikator.
STATUS_LABEL = {
    'TIDAK_BERLAKU': 'Tidak berlaku',
    'BELUM': 'Belum tercatat',
    'PATUH': 'Sesuai target',
    'TERLAMBAT': 'Melewati target',
    'PERINGATAN': 'Perlu perhatian',
    'WAJAR': 'Wajar',
    'TIDAK_ADA_PEMBANDING': 'Tanpa pembanding',
    'MENUNGGU': 'Menunggu',
    'ADA': 'Ada',
}
AMBANG_BB_NAIK = Decimal('2')


def _draf(workflow, langkah):
    payload = getattr(workflow, 'draft_payload', None) or {}
    nilai = payload.get(str(langkah))
    return nilai if isinstance(nilai, dict) else {}


def _rupiah(nilai):
    return f'Rp {Decimal(nilai):,.0f}'.replace(',', '.')


def _door_to_ecg(visit):
    data = visit.door_to_ecg_indicator()
    if data is None:
        return {'kode': 'door_to_ecg', 'label': 'Door-to-ECG', 'status': 'TIDAK_BERLAKU',
                'nilai': 'tidak berlaku',
                'keterangan': 'Tidak ada red flag nyeri dada atau sesak berat pada kunjungan ini.'}
    if data['minutes'] is None:
        return {'kode': 'door_to_ecg', 'label': 'Door-to-ECG', 'status': 'BELUM',
                'nilai': BELUM,
                'keterangan': f'EKG belum diorder; target {DOOR_TO_ECG_TARGET_MINUTES} menit sejak red flag.'}
    return {'kode': 'door_to_ecg', 'label': 'Door-to-ECG', 'status': data['status'],
            'nilai': f'{data["minutes"]} menit',
            'keterangan': f'Target {DOOR_TO_ECG_TARGET_MINUTES} menit sejak red flag.'}


def _selisih_bb(visit, workflow):
    from .poli_weight import weight_delta

    bb = _draf(workflow, 4).get('berat_badan')
    if bb in (None, ''):
        return {'kode': 'selisih_bb', 'label': 'Selisih berat badan', 'status': 'BELUM',
                'nilai': BELUM, 'keterangan': 'Berat badan Langkah 4 belum diisi.'}
    delta = weight_delta(visit, bb)
    if delta is None:
        return {'kode': 'selisih_bb', 'label': 'Selisih berat badan', 'status': 'TIDAK_ADA_PEMBANDING',
                'nilai': f'{bb} kg', 'keterangan': 'Belum ada kunjungan jantung final sebagai pembanding.'}
    naik = delta['value'] >= AMBANG_BB_NAIK
    return {'kode': 'selisih_bb', 'label': 'Selisih berat badan',
            'status': 'PERINGATAN' if naik else 'WAJAR',
            'nilai': f'{delta["value"]:+.1f} kg',
            'keterangan': ('Naik 2 kg atau lebih: waspadai retensi cairan. ' if naik else '')
                          + f'Dibanding kunjungan {delta["previous_visit_at"]:%d/%m/%Y}.'}


def _verifikasi_cppt(visit):
    from .professional_cppt import verification_state_at
    from .professional_presentation import _note_proxy, snapshot_professional_care

    catatan = [n for n in snapshot_professional_care(visit).get('notes', [])
               if n.get('status') == 'SIGNED']
    if not catatan:
        return {'kode': 'verifikasi_cppt', 'label': 'Verifikasi DPJP atas CPPT', 'status': 'BELUM',
                'nilai': BELUM, 'keterangan': 'Belum ada CPPT bertanda tangan.'}
    hitung = {'TEPAT': 0, 'TERLAMBAT': 0, 'MENUNGGU': 0, None: 0}
    for note in catatan:
        proxy = _note_proxy(note)
        hitung[verification_state_at(proxy['due'], proxy['performed_at'])] += 1
    status = 'TERLAMBAT' if hitung['TERLAMBAT'] else ('MENUNGGU' if hitung['MENUNGGU'] else 'PATUH')
    return {'kode': 'verifikasi_cppt', 'label': 'Verifikasi DPJP atas CPPT', 'status': status,
            'nilai': f'{hitung["TEPAT"]} tepat waktu, {hitung["MENUNGGU"]} menunggu, '
                     f'{hitung["TERLAMBAT"]} terlambat',
            'keterangan': f'{len(catatan)} CPPT bertanda tangan; batas verifikasi 24 jam.'}


def _gdmt(visit):
    from .gdmt import GDMT_GROUP_LABELS, GDMT_GROUPS
    from pasien.models import ResepDetail

    kelompok = set()
    barisan = ResepDetail.objects.filter(resep__kunjungan=visit).exclude(resep__status='BATAL')
    for baris in barisan.select_related('product'):
        kode = getattr(baris.product, 'pregnancy_class', '') if baris.product_id else ''
        if kode in GDMT_GROUPS:
            kelompok.add(kode)
    if not kelompok:
        return {'kode': 'gdmt', 'label': 'Kelompok obat GDMT pada resep', 'status': 'BELUM',
                'nilai': 'belum ada',
                'keterangan': 'Tidak ada obat kelompok GDMT pada resep episode ini.'}
    urut = [GDMT_GROUP_LABELS.get(kode, kode) for kode in GDMT_GROUPS if kode in kelompok]
    return {'kode': 'gdmt', 'label': 'Kelompok obat GDMT pada resep', 'status': 'ADA',
            'nilai': ', '.join(urut),
            'keterangan': 'Hanya menyebut kelompok yang ada; kepatuhan klinis dinilai DPJP.'}


def ringkasan_mutu(visit, workflow):
    """Empat penanda mutu kunjungan: door-to-ECG, selisih BB, verifikasi CPPT, GDMT."""
    baris = [_door_to_ecg(visit), _selisih_bb(visit, workflow),
             _verifikasi_cppt(visit), _gdmt(visit)]
    for item in baris:
        item['status_label'] = STATUS_LABEL.get(item['status'], item['status'])
    return baris


def _tagihan(visit):
    baris = [b for b in visit.billing.all() if not b.is_void]
    total = sum((b.subtotal for b in baris), Decimal('0'))
    return baris, total


def susun_resume(visit, workflow):
    """Isian awal resume rawat jalan (dapat disunting DPJP). Tidak menulis apa pun."""
    from .poli_rencana import nilai_rencana

    utama = visit.diagnoses.filter(active=True, is_primary=True).first()
    if utama is None:
        diagnosis = BELUM
    else:
        diagnosis = ' '.join(b for b in ((utama.kode or '').strip(), (utama.nama or '').strip()) if b) or BELUM
    tindakan = [
        ' '.join(b for b in (row.kode, row.nama) if b)
        for row in visit.tindakan_asesmen.filter(jenis='ICD9').exclude(execution_status='CANCELLED')
    ]
    obat = []
    for resep in visit.resep_list.exclude(status='BATAL').prefetch_related('items'):
        for item in resep.items.all():
            obat.append(' '.join(b for b in (item.nama_obat, item.dosis, item.aturan_pakai) if b))
    rencana = nilai_rencana(getattr(workflow, 'draft_payload', None))
    edukasi = [EDUKASI_KARDIO_LABELS.get(kode, kode) for kode in (rencana.get('edukasi') or [])]
    baris, total = _tagihan(visit)
    if baris:
        tagihan = f'{len(baris)} baris, total {_rupiah(total)}'
    else:
        tagihan = 'belum ada baris tagihan'
    tertunda = visit.tindakan_asesmen.filter(financial_status='PENDING').count()
    if tertunda:
        tagihan += f'; {tertunda} tindakan menunggu tarif'
    return '\n'.join((
        f'Diagnosis utama (ICD-10): {diagnosis}',
        f'Tindakan (ICD-9-CM): {"; ".join(tindakan) if tindakan else BELUM}',
        f'Obat pulang: {"; ".join(obat) if obat else BELUM}',
        f'Instruksi edukasi: {"; ".join(edukasi) if edukasi else BELUM}',
        f'Status tagihan: {tagihan}',
    ))


def kesiapan_klaim(visit, workflow):
    """Daftar kekurangan sebelum klaim; kosong berarti tidak ada kekurangan yang terdeteksi."""
    kurang = []
    utama = visit.diagnoses.filter(active=True, is_primary=True).first()
    if utama is None:
        kurang.append('Diagnosis utama belum ditetapkan.')
    elif not (utama.kode or '').strip():
        kurang.append('Diagnosis utama belum berkode ICD-10.')
    for row in visit.tindakan_asesmen.exclude(execution_status='CANCELLED'):
        if row.financial_status == 'PENDING':
            kurang.append(f'Tindakan {row.kode} menunggu tarif.')
        if row.jenis == 'ICD9' and not (row.kode or '').strip():
            kurang.append('Ada tindakan tanpa kode ICD-9-CM.')
    for resep in visit.resep_list.exclude(status='BATAL'):
        if resep.financial_pending:
            kurang.append(f'Resep {resep.no_resep} memiliki obat yang belum bisa ditagih.')
    baris, _total = _tagihan(visit)
    if not baris:
        kurang.append('Belum ada baris tagihan pada kunjungan ini.')
    for order in visit.order_penunjang.exclude(status='BATAL').filter(billing_item__isnull=True):
        kurang.append(f'Order {order.nama_pemeriksaan} belum ditagih (tarif belum ditetapkan).')
    mutu = _verifikasi_cppt(visit)
    if mutu['status'] == 'TERLAMBAT':
        kurang.append('Ada CPPT yang diverifikasi DPJP melewati batas 24 jam.')
    return kurang
