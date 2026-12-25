"""Alokasi baris tagihan penunjang ke insentif pelaksana dan sewa alat (Task 14).

Komponen tarif hanya dipakai bila jasa tindakan dan biaya alat sama-sama
diisi. Tanpa komponen tidak ada alokasi sama sekali, dan layar menyebut
komponen belum diatur. Nominal 0 tetap dialokasikan karena komponennya sah.
"""
from django.utils import timezone

from pasien.models import AlokasiTagihan

JENIS_INSENTIF = 'INSENTIF_PELAKSANA'
JENIS_SEWA = 'SEWA_ALAT'


def _target_komponen(tarif):
    """Pasangan jenis dan nominal yang dituju, atau ``None`` bila tak diatur."""
    if tarif is None:
        return None
    if tarif.jasa_tindakan is None or tarif.biaya_alat is None:
        return None
    return {JENIS_INSENTIF: tarif.jasa_tindakan, JENIS_SEWA: tarif.biaya_alat}


def _batalkan(kueriset):
    return kueriset.update(status='BATAL', dibatalkan_pada=timezone.now())


def komponen_tarif(tarif):
    """``(jasa, alat)`` sebuah tarif, atau ``(None, None)`` bila komponen belum diatur."""
    target = _target_komponen(tarif)
    if target is None:
        return None, None
    return target[JENIS_INSENTIF], target[JENIS_SEWA]


def sinkronkan_alokasi(order, baris_tagihan, tarif):
    """Samakan alokasi aktif satu order dengan komponen tarif yang berlaku.

    Idempoten: alokasi aktif yang sudah persis sama dibiarkan, supaya
    penagihan ulang tidak menggandakan baris.
    """
    aktif = AlokasiTagihan.objects.filter(order=order, status='AKTIF')
    target = _target_komponen(tarif)
    if target is None:
        _batalkan(aktif)
        return []
    sekarang = list(aktif)
    sudah = {(baris.jenis, baris.nominal) for baris in sekarang}
    if len(sekarang) == len(target) and sudah == set(target.items()):
        return sekarang
    _batalkan(aktif)
    penerima_id = getattr(order, 'result_recorded_by_id', None)
    return [
        AlokasiTagihan.objects.create(
            order=order,
            billing_item=baris_tagihan,
            jenis=jenis,
            nominal=nominal,
            penerima_id=penerima_id if jenis == JENIS_INSENTIF else None,
        )
        for jenis, nominal in target.items()
    ]


def batalkan_alokasi(order):
    """Batalkan seluruh alokasi aktif satu order. Return jumlah baris."""
    return _batalkan(AlokasiTagihan.objects.filter(order=order, status='AKTIF'))


def catat_pelaksana(order, user):
    """Isi penerima insentif yang masih kosong dengan pelaksana yang dicatat."""
    if user is None:
        return 0
    return AlokasiTagihan.objects.filter(
        order=order, status='AKTIF', jenis=JENIS_INSENTIF, penerima__isnull=True,
    ).update(penerima=user)


def label_komponen(tarif):
    """Ringkasan komponen untuk layar, atau penanda komponen belum diatur."""
    target = _target_komponen(tarif)
    if target is None:
        return 'komponen belum diatur'
    jasa = _angka(target[JENIS_INSENTIF])
    alat = _angka(target[JENIS_SEWA])
    return f'Jasa Rp {jasa} | Alat Rp {alat}'


def _angka(nilai):
    return f'{nilai:,.0f}'.replace(',', '.')
