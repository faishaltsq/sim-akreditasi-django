"""Layar order penunjang jantung Lapis 1 dan Lapis 2 (Task 11).

Status kartu diturunkan dari OrderPenunjang terbaru, bukan disimpan ulang,
supaya layar order dan riwayat pemeriksaan tidak saling basi.
"""
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
from django.utils import timezone

from klinis.models import ItemPenunjang, TarifPenunjang
from pasien.models import OrderPenunjang

from .alokasi_tagihan import komponen_tarif, label_komponen
from .consent_penunjang import order_terjadwal_terbuka
from .nilai_rujukan import tampilan_hasil, tren_teks
from .penunjang_billing import tarif_aktif, tarif_aktif_massal

KATEGORI_LAPIS1 = (
    ('LABORATORIUM', 'Laboratorium'),
    ('RADIOLOGI', 'Radiologi'),
    ('KARDIOLOGI', 'Kardiologi'),
    ('EKG', 'EKG'),
    ('TTE', 'TTE'),
    ('INVASIF', 'Tindakan Invasif'),
)

#: Kategori Lapis 1 Poli Bedah mengikuti empat kategori Level 1 katalog Langkah 7.
KATEGORI_LAPIS1_BEDAH = (
    ('LABORATORIUM', 'Laboratorium'),
    ('RADIOLOGI', 'Radiologi & Pencitraan'),
    ('PA', 'Patologi Anatomi & Mikrobiologi'),
    ('PRAANESTESI', 'Penunjang Pra-Anestesi'),
)

PEMBEBANAN_BPJS = 'Paket klaim INA-CBG, tarif riil dicatat sebagai shadow billing'
PEMBEBANAN_KASIR = 'Tagihan kasir pasien'

KODE_EKG = 'kardio-ekg-12-lead'
KODE_TTE = 'kardio-tte'

PRIORITAS_LABELS = {'CITO': 'CITO', 'RUTIN': 'Rutin'}
STATUS_LABELS = {
    'DRAFT': 'Draft',
    'DIPROSES': 'Diproses',
    'SELESAI': 'Selesai',
    'BATAL': 'Dibatalkan',
}


def _status_kartu(jenis, status):
    if status == 'BATAL':
        return 'Dibatalkan' if jenis == 'ekg' else 'Belum Diorder'
    if status in ('DRAFT', 'DIPROSES'):
        return 'Diorder / Menunggu' if jenis == 'ekg' else 'Dijadwalkan / Diproses'
    if status == 'SELESAI':
        return 'Selesai Terbaca'
    return 'Belum Diorder'


def _item_aktif(kode):
    return (
        ItemPenunjang.objects.filter(kode=kode, active=True)
        .order_by('-pk')
        .values_list('pk', flat=True)
        .first()
    )


def _order_terbaru(visit, kode):
    return (
        OrderPenunjang.objects.filter(kunjungan=visit, catalogue_item__kode=kode)
        .order_by('-pk')
        .first()
    )


def kategori_lapis1(poli):
    return KATEGORI_LAPIS1_BEDAH if poli.service_line == 'RAJAL_BEDAH' else KATEGORI_LAPIS1


def kartu_penunjang(visit, poli=None):
    """Kartu EKG/TTE Jantung; Poli Bedah memakai kartu status di Langkah 7 sendiri."""
    if poli is not None and poli.service_line == 'RAJAL_BEDAH':
        return {}
    kartu = {}
    for kunci, kode in (('ekg', KODE_EKG), ('tte', KODE_TTE)):
        order = _order_terbaru(visit, kode)
        kartu[kunci] = {
            'status': _status_kartu(kunci, order.status if order else None),
            'order_id': order.pk if order else None,
            'interpretasi': order.interpretasi if order else '',
            'lvef': order.lvef if order else None,
            'item_id': _item_aktif(kode),
        }
    return kartu


def _nominal_tagihan(order):
    billing = order.billing_item
    if billing is None or billing.is_void:
        return None
    return billing.subtotal


def _tarif_per_penjamin(item, hari):
    """Nominal tiap penjamin yang punya baris sendiri, tanpa jatuh ke UMUM."""
    if item is None:
        return []
    hasil = []
    for kode, label in TarifPenunjang.PENJAMIN_CHOICES:
        baris = (
            TarifPenunjang.objects
            .filter(item=item, penjamin=kode, valid_from__lte=hari)
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=hari))
            .order_by('-valid_from')
            .first()
        )
        if baris is not None:
            hasil.append({'penjamin': label, 'nominal': baris.nominal})
    return hasil


def estimasi_massal(item_ids, penjamin, hari=None):
    """``{item_id: estimasi}`` dengan satu query tarif; ``None`` untuk yang belum ditetapkan."""
    tarif = tarif_aktif_massal(item_ids, penjamin, hari)
    pembebanan = PEMBEBANAN_BPJS if penjamin == 'BPJS' else PEMBEBANAN_KASIR
    hasil = {}
    for item_id in item_ids:
        baris = tarif.get(item_id)
        # Sama dengan tagihan: nominal nol berarti belum ditetapkan.
        if baris is None or baris.nominal <= 0:
            baris = None
        jasa, alat = komponen_tarif(baris)
        hasil[item_id] = {'nominal': baris.nominal if baris else None,
                          'jasa': jasa, 'alat': alat, 'pembebanan': pembebanan}
    return hasil


def estimasi_item(item, penjamin, hari=None):
    return estimasi_massal([item.pk], penjamin, hari)[item.pk]


def bundel_berestimasi(bundel, penjamin):
    """Tambah estimasi tarif ke item paket supaya keranjang dapat merincinya."""
    estimasi = estimasi_massal([i['id'] for b in bundel for i in b['item']], penjamin)
    for paket in bundel:
        paket['item_json'] = json.dumps(
            [dict(i, estimasi=estimasi[i['id']]) for i in paket['item']], cls=DjangoJSONEncoder)
    return bundel


def daftar_order(visit, dengan_hasil=False):
    """Order kunjungan; ``dengan_hasil`` (Poli Bedah) menambah hasil terstruktur dan rujukannya."""
    hari = timezone.localdate()
    hasil = []
    for order in (OrderPenunjang.objects.filter(kunjungan=visit)
                  .select_related('billing_item', 'catalogue_item', 'kunjungan__pasien',
                                  'ordered_by', 'usulan__diusulkan_oleh')
                  .order_by('pk')):
        tarif_kunjungan = (
            tarif_aktif(order.catalogue_item, order.kunjungan.penjamin, hari)
            if order.catalogue_item else None
        )
        baris = {
            'id': order.pk,
            'nama': order.nama_pemeriksaan,
            'prioritas': PRIORITAS_LABELS.get(order.prioritas, order.prioritas),
            'status': STATUS_LABELS.get(order.status, order.status),
            'tagihan': _nominal_tagihan(order),
            'tarif_per_penjamin': _tarif_per_penjamin(order.catalogue_item, hari),
            'komponen': label_komponen(tarif_kunjungan),
            'menunggu_consent': order.status == 'DRAFT' and bool(
                order.catalogue_item and order.catalogue_item.butuh_consent),
            'terjadwal': order.tanggal_rencana if (
                order.tanggal_rencana and order.tanggal_rencana > hari and order.status != 'SELESAI') else None,
            'bisa_batal': order.status == 'DRAFT' or (
                order.non_katalog and not order.hasil_eksternal and order.status == 'DIPROSES')
            or order_terjadwal_terbuka(order),
        }
        if dengan_hasil:
            from django.core.exceptions import ObjectDoesNotExist

            try:
                usulan_order = order.usulan
            except ObjectDoesNotExist:
                usulan_order = None
            jasa, alat = komponen_tarif(tarif_kunjungan)
            baris.update({
                'item_id': order.catalogue_item_id,
                'waktu_order': order.created_at,
                'diterima_at': order.diterima_at,
                'tervalidasi_at': order.result_recorded_at if order.status == 'SELESAI' else None,
                'spesimen': (order.preparation.get('specimen') or '') if isinstance(order.preparation, dict) else '',
                'pengusul': (
                    (usulan_order.diusulkan_oleh.get_full_name() or usulan_order.diusulkan_oleh.username)
                    if usulan_order and usulan_order.diusulkan_oleh_id else ''
                ),
                'dpjp_pengirim': (
                    (order.ordered_by.get_full_name() or order.ordered_by.username)
                    if order.ordered_by_id else ''
                ),
                'jasa': jasa, 'alat': alat,
                'pembebanan': PEMBEBANAN_BPJS if order.kunjungan.penjamin == 'BPJS' else PEMBEBANAN_KASIR,
            })
        if order.non_katalog or order.hasil_eksternal:
            baris.update({
                'non_katalog': order.non_katalog,
                'hasil_eksternal': order.hasil_eksternal,
                'tujuan_eksternal': order.get_tujuan_eksternal_display(),
                'asal_eksternal': order.asal_eksternal,
                'tanggal_hasil_luar': order.tanggal_hasil_luar,
                'ringkasan_hasil_luar': order.ringkasan_hasil_luar,
            })
        if dengan_hasil:
            baris['hasil'] = [dict(b, tren_teks=tren_teks(b['tren'])) for b in tampilan_hasil(order)]
        hasil.append(baris)
    return hasil
