"""Rincian tagihan kunjungan menurut komponen tarif; hanya membaca.

Komponen diambil dari data yang sudah tercatat: alokasi tarif penunjang (jasa tindakan menjadi Jasa
Medis, biaya alat menjadi Jasa Sarana), tarif layanan profesional (jasa sarana dan jasa pelayanan),
pemakaian BMHP, dan baris e-Resep. Nilai yang tarifnya tidak dipecah ditulis "Belum dirinci";
tidak ada angka bagi hasil yang dikarang.
"""
from decimal import Decimal, InvalidOperation

from pasien.models import AlokasiTagihan, ResepDetail
from pasien.tindakan_models import PemakaianBmhp

KOMPONEN = (('sarana', 'Jasa Sarana'), ('medis', 'Jasa Medis'), ('bmhp', 'BMHP'), ('obat', 'Obat'),
            ('lain', 'Belum dirinci'))
_ALOKASI = {'INSENTIF_PELAKSANA': 'medis', 'SEWA_ALAT': 'sarana'}


def _nominal(nilai):
    try:
        return Decimal(str(nilai))
    except (InvalidOperation, ValueError):
        return Decimal('0')


def rincian_komponen(visit, items):
    """``({pk baris: [(label, nominal)]}, [{'kode', 'label', 'nominal'}])`` untuk ``items``.

    Jumlah seluruh komponen sama dengan jumlah subtotal baris; baris batal bernilai nol.
    """
    alokasi = {}
    for bagi in AlokasiTagihan.objects.filter(billing_item__kunjungan=visit, status='AKTIF'):
        per_baris = alokasi.setdefault(bagi.billing_item_id, {})
        kode = _ALOKASI[bagi.jenis]
        per_baris[kode] = per_baris.get(kode, 0) + bagi.nominal
    bmhp = set(PemakaianBmhp.objects.filter(billing_item__kunjungan=visit)
               .values_list('billing_item_id', flat=True))
    resep = dict(ResepDetail.objects.filter(billing_item__kunjungan=visit)
                 .values_list('billing_item_id', 'kind'))

    total = {kode: Decimal('0') for kode, _label in KOMPONEN}
    per_item = {}
    for item in items:
        subtotal = item.subtotal
        if not subtotal:
            per_item[item.pk] = []
            continue
        harga = item.professional_price_snapshot or {}
        if item.pk in bmhp or resep.get(item.pk) == 'BMHP':
            bagian = {'bmhp': subtotal}
        elif item.pk in alokasi:
            bagian = dict(alokasi[item.pk])
        elif item.pk in resep:
            bagian = {'obat': subtotal}
        elif harga.get('jasa_sarana') is not None and harga.get('jasa_pelayanan') is not None:
            bagian = {'sarana': _nominal(harga['jasa_sarana']) * item.kuantitas,
                      'medis': _nominal(harga['jasa_pelayanan']) * item.kuantitas}
        else:
            bagian = {}
        # Sisa yang tidak tercakup komponen tarif tetap terlihat, sehingga jumlahnya utuh.
        sisa = subtotal - sum(bagian.values())
        if sisa < 0:
            # Harga baris tidak lagi cocok dengan komponennya: seluruhnya ditulis belum dirinci.
            bagian = {'lain': subtotal}
        elif sisa:
            bagian['lain'] = sisa
        for kode, nominal in bagian.items():
            total[kode] += nominal
        per_item[item.pk] = [(label, bagian[kode]) for kode, label in KOMPONEN if bagian.get(kode)]
    return per_item, [{'kode': kode, 'label': label, 'nominal': total[kode]} for kode, label in KOMPONEN]
