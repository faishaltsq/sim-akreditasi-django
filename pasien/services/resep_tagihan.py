"""Ringkasan resep episode: waktu, tarif satuan, dan total yang masuk tagihan (Task 21).

Total tagihan dihitung dari baris ``BillingItem`` yang benar-benar tertaut ke
item resep (bukan dari hitungan ulang), supaya angka di layar sama dengan yang
dilihat kasir. Item tanpa tarif atau kuantitas yang tidak bisa ditagih ditandai
belum ditagih; tidak ada nominal yang dikarang.
"""
import json
from decimal import Decimal


def riwayat_farmasi(nomor):
    """``{no_resep: dict}`` jejak penerimaan dan telaah resep oleh apoteker."""
    from akreditasi.models import AuditLog
    from .prescriptions import KEPUTUSAN_TELAAH_RESEP_LABEL

    if not nomor:
        return {}
    hasil = {}
    for log in (AuditLog.objects.filter(model_name='ResepElektronik', object_repr__in=nomor)
                .select_related('user__profile').order_by('pk')):
        try:
            detail = json.loads(log.detail)
        except (ValueError, TypeError):
            continue
        if not isinstance(detail, dict):
            continue
        profesi = getattr(getattr(log.user, 'profile', None), 'profesi', '')
        if profesi != 'APOTEKER':
            continue
        aksi = detail.get('action')
        entri = hasil.setdefault(log.object_repr, {})
        if aksi == 'dispensing':
            entri['diterima_at'] = log.timestamp
        elif aksi == 'telaah_resep':
            keputusan = detail.get('keputusan') or ''
            entri['telaah_at'] = log.timestamp
            entri['telaah_keputusan'] = keputusan
            entri['telaah_label'] = KEPUTUSAN_TELAAH_RESEP_LABEL.get(keputusan, keputusan)
            entri['telaah_oleh'] = (log.user.get_full_name() or log.user.username) if log.user else ''
            entri['telaah_catatan'] = detail.get('catatan') or ''
    return hasil


def _diterima_apoteker(nomor):
    """``{no_resep: waktu}`` resep yang diproses apoteker dari antrean farmasi."""
    return {
        kode: entri['diterima_at']
        for kode, entri in riwayat_farmasi(nomor).items()
        if 'diterima_at' in entri
    }


def _rupiah(nilai):
    return Decimal(nilai).quantize(Decimal('.01'))


def ringkasan_resep(visit, *, penerimaan=False):
    """Daftar resep episode (terbaru dulu) beserta baris, waktu, dan totalnya.

    ``penerimaan`` menambahkan waktu penerimaan dan telaah apoteker (layar Poli Bedah).
    """
    hasil = []
    resep_list = list(visit.resep_list.exclude(status='BATAL')
                      .prefetch_related('items__billing_item').order_by('-tanggal_resep', '-pk'))
    jejak = riwayat_farmasi([resep.no_resep for resep in resep_list]) if penerimaan else {}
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
        info = jejak.get(resep.no_resep, {})
        hasil.append({
            'id': resep.pk,
            'no_resep': resep.no_resep,
            'status': resep.get_status_display(),
            'waktu_order': resep.tanggal_resep,
            'waktu_diterima_apoteker': info.get('diterima_at'),
            'waktu_telaah_apoteker': info.get('telaah_at'),
            'telaah_label': info.get('telaah_label', ''),
            'telaah_oleh': info.get('telaah_oleh', ''),
            'telaah_catatan': info.get('telaah_catatan', ''),
            'waktu_serah_terima': resep.waktu_selesai,
            'baris': baris,
            'total_resep': _rupiah(total_item),
            'total_tagihan': _rupiah(total_tagihan),
            'tagihan_tertunda': bool(resep.financial_pending),
        })
    return hasil
