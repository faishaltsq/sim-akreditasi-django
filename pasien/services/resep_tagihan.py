"""Ringkasan resep episode: waktu, tarif satuan, dan total yang masuk tagihan (Task 21).

Total tagihan dihitung dari baris ``BillingItem`` yang benar-benar tertaut ke
item resep (bukan dari hitungan ulang), supaya angka di layar sama dengan yang
dilihat kasir. Item tanpa tarif atau kuantitas yang tidak bisa ditagih ditandai
belum ditagih; tidak ada nominal yang dikarang.
"""
from decimal import Decimal


def _rupiah(nilai):
    return Decimal(nilai).quantize(Decimal('.01'))


def ringkasan_resep(visit):
    """Daftar resep episode (terbaru dulu) beserta baris, waktu, dan totalnya."""
    hasil = []
    resep_list = (visit.resep_list.exclude(status='BATAL')
                  .prefetch_related('items__billing_item').order_by('-tanggal_resep', '-pk'))
    for resep in resep_list:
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
            'waktu_serah_terima': resep.waktu_selesai,
            'baris': baris,
            'total_resep': _rupiah(total_item),
            'total_tagihan': _rupiah(total_tagihan),
            'tagihan_tertunda': bool(resep.financial_pending),
        })
    return hasil
