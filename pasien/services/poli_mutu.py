"""Mutu, resume, dan kesiapan klaim Langkah 10 (Task 24).

Semua fungsi hanya membaca. Yang belum tercatat ditulis apa adanya sebagai
"belum tercatat": tidak ada angka, kode, atau nilai klinis yang dikarang.
GDMT hanya melaporkan kelompok obat yang memang ada pada resep; penilaian
kepatuhan klinis di luar itu bukan urusan modul ini.
"""
from decimal import Decimal

from django.utils import timezone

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


def _bedah(workflow):
    return getattr(workflow, 'service_line', None) == 'RAJAL_BEDAH'


def _noun_poli(visit):
    """Kata benda poli kunjungan ("jantung", "bedah") untuk kalimat klinis."""
    from pasien import poli_registry

    kode = visit.unit_kerja.code if visit.unit_kerja_id else None
    spec = poli_registry.by_unit_code(kode)
    return spec.noun if spec else 'jantung'


def _selisih_bb(visit, workflow):
    from .poli_weight import weight_delta

    bb = _draf(workflow, 4).get('berat_badan')
    if bb in (None, ''):
        return {'kode': 'selisih_bb', 'label': 'Selisih berat badan', 'status': 'BELUM',
                'nilai': BELUM, 'keterangan': 'Berat badan Langkah 4 belum diisi.'}
    delta = weight_delta(visit, bb)
    if delta is None:
        return {'kode': 'selisih_bb', 'label': 'Selisih berat badan', 'status': 'TIDAK_ADA_PEMBANDING',
                'nilai': f'{bb} kg', 'keterangan': f'Belum ada kunjungan {_noun_poli(visit)} final sebagai pembanding.'}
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


def _ttv_akhir(workflow):
    """TTV akhir Bedah: peringatan ambang (Langkah 10) dan kelengkapan RR, suhu, SpO2."""
    from .bedah_klinis import alert_ttv_akhir

    langkah = _draf(workflow, 10)
    kosong = [label for nama, label in (('ttv_pulang_rr', 'RR'), ('ttv_pulang_suhu', 'suhu'),
                                        ('ttv_pulang_spo2', 'SpO2'))
              if langkah.get(nama) in (None, '')]
    if kosong:
        return {'kode': 'ttv_akhir', 'label': 'TTV akhir kunjungan', 'status': 'BELUM',
                'nilai': BELUM, 'keterangan': f'Belum diisi: {", ".join(kosong)}.'}
    alert = alert_ttv_akhir(langkah)
    if alert:
        return {'kode': 'ttv_akhir', 'label': 'TTV akhir kunjungan', 'status': 'PERINGATAN',
                'nilai': f'{len(alert)} peringatan',
                'keterangan': '; '.join(a['label'] for a in alert)}
    return {'kode': 'ttv_akhir', 'label': 'TTV akhir kunjungan', 'status': 'WAJAR',
            'nilai': 'dalam ambang', 'keterangan': 'Tidak ada nilai di luar ambang.'}


def ringkasan_mutu(visit, workflow):
    """Penanda mutu kunjungan.

    Jantung: door-to-ECG, selisih BB, verifikasi CPPT, GDMT. Bedah: selisih BB, verifikasi CPPT,
    dan TTV akhir (door-to-ECG dan GDMT adalah indikator kardio).
    """
    if _bedah(workflow):
        baris = [_selisih_bb(visit, workflow), _verifikasi_cppt(visit), _ttv_akhir(workflow)]
    else:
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
    bedah = _bedah(workflow)
    if bedah:
        from pasien import schemas_bedah as sb

        langkah9 = _draf(workflow, 9)
        edukasi = [sb.LABELS['edukasi_topik_bedah'].get(kode, kode)
                   for kode in (langkah9.get('edukasi_topik_bedah') or [])]
        if utama is None and _draf(workflow, 8).get('diagnosa_utama'):
            diagnosis = _draf(workflow, 8)['diagnosa_utama']
    else:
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
    baris_resume = [
        f'Diagnosis utama (ICD-10): {diagnosis}',
        f'Tindakan (ICD-9-CM): {"; ".join(tindakan) if tindakan else BELUM}',
        f'Obat pulang: {"; ".join(obat) if obat else BELUM}',
        f'Instruksi edukasi: {"; ".join(edukasi) if edukasi else BELUM}',
        f'Status tagihan: {tagihan}',
    ]
    if bedah:
        from pasien import schemas_bedah as sb

        rencana_kode = _draf(workflow, 9).get('rencana_tindak_lanjut_bedah')
        disposisi = _draf(workflow, 10).get('disposisi_bedah')
        baris_resume.insert(4, 'Rencana tindak lanjut: '
                            + (sb.LABELS['rencana_tindak_lanjut_bedah'].get(rencana_kode, BELUM)
                               if rencana_kode else BELUM))
        baris_resume.insert(5, 'Disposisi: '
                            + (sb.LABELS['disposisi_bedah'].get(disposisi, BELUM)
                               if disposisi else BELUM))
    return '\n'.join(baris_resume)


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
    # Order non-katalog, hasil eksternal, dan DRAFT memang tidak ditagih (by design).
    hari = timezone.localdate()
    for order in visit.order_penunjang.exclude(status='BATAL').filter(
            billing_item__isnull=True, non_katalog=False, hasil_eksternal=False).exclude(status='DRAFT'):
        if order.tanggal_rencana and order.tanggal_rencana > hari and order.status != 'SELESAI':
            # Task 7.3: order pra-kontrol terjadwal ditagih saat hasil dicatat.
            kurang.append(f'Order {order.nama_pemeriksaan} terjadwal {order.tanggal_rencana:%d/%m/%Y}.')
            continue
        if order.tanggal_rencana and order.status == 'DIPROSES':
            kurang.append(f'Order {order.nama_pemeriksaan} menunggu hasil (terjadwal {order.tanggal_rencana:%d/%m/%Y}).')
            continue
        kurang.append(f'Order {order.nama_pemeriksaan} belum ditagih (tarif belum ditetapkan).')
    for order in visit.order_penunjang.filter(status='DRAFT'):
        kurang.append(f'Order {order.nama_pemeriksaan} menunggu consent.')
    mutu = _verifikasi_cppt(visit)
    if mutu['status'] == 'TERLAMBAT':
        kurang.append('Ada CPPT yang diverifikasi DPJP melewati batas 24 jam.')
    if _bedah(workflow):
        kurang.extend(
            f'{butir["label"]} belum ada.' for butir in kelengkapan_disposisi_bedah(visit, workflow)
            if not butir['ada'])
    return kurang


def kelengkapan_disposisi_bedah(visit, workflow):
    """Indikator ringan: berkas yang diperlukan disposisi terpilih sudah terisi atau terbentuk.

    Daftar kosong bila disposisi belum dipilih. Hanya membaca; tidak mengarang berkas.
    """
    from pasien.services.poli_bedah_alur import jadwal_aktif

    langkah9, langkah10 = _draf(workflow, 9), _draf(workflow, 10)
    cabang = langkah10.get('disposisi_bedah')
    butir = []
    if cabang in ('PULANG', 'BOOKING_OPERASI'):
        if langkah9.get('terapi_status_bedah') == 'RESEP_RAJAL':
            butir.append({'label': 'E-Resep rawat jalan',
                          'ada': visit.resep_list.exclude(status='BATAL').exists()})
        kontrol = langkah9.get('jadwal_kontrol_bedah')
        if kontrol:
            discharge = getattr(visit, 'discharge', None)
            butir.append({'label': 'Surat kontrol (SKDP)',
                          'ada': bool(getattr(discharge, 'skdp_nomor', ''))})
        if langkah9.get('edukasi_topik_bedah'):
            butir.append({'label': 'Bukti edukasi',
                          'ada': bool(langkah9.get('edukasi_metode_bedah')
                                      and langkah9.get('edukasi_teachback_bedah'))})
    if cabang == 'BOOKING_OPERASI':
        butir.append({'label': 'Jadwal operasi IBS aktif', 'ada': jadwal_aktif(visit) is not None})
    if cabang == 'RUJUK_KELUAR':
        butir.append({'label': 'Tujuan dan alasan rujukan',
                      'ada': bool(langkah10.get('disposisi_rs_tujuan')
                                  and langkah10.get('disposisi_alasan'))})
    if cabang == 'RUJUK_ANTAR_POLI':
        butir.append({'label': 'Poliklinik tujuan dan alasan konsultasi',
                      'ada': bool(langkah10.get('disposisi_poli')
                                  and langkah10.get('disposisi_alasan'))})
    return butir
