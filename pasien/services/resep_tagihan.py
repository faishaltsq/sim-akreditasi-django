"""Ringkasan resep episode: waktu, tarif satuan, dan total yang masuk tagihan (Task 21).

Total tagihan dihitung dari baris ``BillingItem`` yang benar-benar tertaut ke
item resep (bukan dari hitungan ulang), supaya angka di layar sama dengan yang
dilihat kasir. Item tanpa tarif atau kuantitas yang tidak bisa ditagih ditandai
belum ditagih; tidak ada nominal yang dikarang.
"""
import json
from decimal import Decimal


def _diterima_farmasi(nomor):
    """``{no_resep: (waktu, oleh apoteker)}`` dari jejak audit penerimaan resep oleh farmasi."""
    from akreditasi.models import AuditLog

    hasil = {}
    for log in (AuditLog.objects.filter(model_name='ResepElektronik', object_repr__in=nomor)
                .select_related('user__profile').order_by('pk')):
        try:
            aksi = json.loads(log.detail).get('action')
        except (ValueError, AttributeError):
            continue
        if aksi == 'dispensing':
            profesi = getattr(getattr(log.user, 'profile', None), 'profesi', '')
            hasil[log.object_repr] = (log.timestamp, profesi == 'APOTEKER')
    return hasil


def _rupiah(nilai):
    return Decimal(nilai).quantize(Decimal('.01'))


def ringkasan_resep(visit):
    """Daftar resep episode (terbaru dulu) beserta baris, waktu, dan totalnya."""
    hasil = []
    resep_list = list(visit.resep_list.exclude(status='BATAL')
                      .prefetch_related('items__billing_item').order_by('-tanggal_resep', '-pk'))
    diterima = _diterima_farmasi([resep.no_resep for resep in resep_list])
    for resep in resep_list:
        waktu_terima, oleh_apoteker = diterima.get(resep.no_resep, (None, False))
        baris = []
        total_item = Decimal('0')
        total_tagihan = Decimal('0')
        for item in resep.items.all():
            harga = item.reference_price
            kuantitas = item.quantity_decimal
            subtotal = (_rupiah(harga * kuantitas)
                        if harga is not None and kuantitas is not None else None)
            tagihan = item.billing_item
            ditagih = bool(tagihan is not None and not tagihan.is_void)
            if subtotal is not None:
                total_item += subtotal
            if ditagih:
                total_tagihan += tagihan.subtotal
            baris.append({
                'nama': item.nama_obat,
                'kuantitas': kuantitas,
                'tarif_satuan': harga,
                'subtotal': subtotal,
                'ditagih': ditagih,
            })
        hasil.append({
            'id': resep.pk,
            'no_resep': resep.no_resep,
            'status': resep.get_status_display(),
            'waktu_order': resep.tanggal_resep,
            # Telaah hanya disebut bila penerimanya apoteker; petugas lain bukan penelaah.
            'waktu_telaah': waktu_terima if oleh_apoteker else None,
            'diproses_farmasi': waktu_terima is not None or resep.status in ('DISPENSING', 'SELESAI'),
            'waktu_serah_terima': resep.waktu_selesai,
            'baris': baris,
            'total_resep': _rupiah(total_item),
            'total_tagihan': _rupiah(total_tagihan),
            'tagihan_tertunda': bool(resep.financial_pending),
        })
    return hasil
