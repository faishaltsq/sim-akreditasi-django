"""Task 5.5 (Poli Bedah): consent penunjang berisiko.

Order item ``butuh_consent`` lahir DRAFT dan belum ditagih. Hanya dokter DPJP
episode yang mencatat consent; pada saat itu order pindah ke DIPROSES dan
ditagih tepat sekali, dalam satu transaksi.
"""
import json

from django.core.exceptions import PermissionDenied
from django.db import transaction

from akreditasi.models import AuditLog
from pasien.models import ConsentPenunjang, KunjunganPasien, OrderPenunjang

from .igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from .penunjang_billing import charge_order
from .poli_rbac import DPJP, resolve_role

DOKTER = ('DOKTER_UMUM', 'DOKTER_SPESIALIS')


def _teks(nilai, batas):
    return nilai.strip()[:batas] if isinstance(nilai, str) else ''


def _wajib_dpjp(actor, visit, pesan):
    profile = getattr(actor, 'profile', None)
    if getattr(profile, 'profesi', None) not in DOKTER or resolve_role(actor, visit) != DPJP:
        raise PermissionDenied(pesan)


@transaction.atomic
def catat_consent(order, actor, pemberi, hubungan='', saksi=''):
    """Catat consent, pindahkan order DRAFT ke DIPROSES, lalu tagih sekali."""
    _wajib_dpjp(actor, order.kunjungan, 'Consent penunjang dicatat oleh dokter DPJP episode.')
    pemberi = _teks(pemberi, 150)
    if not pemberi:
        raise WorkflowValidation({'pemberi': ['Nama pemberi persetujuan wajib diisi.']})
    order = OrderPenunjang.objects.select_for_update(of=('self',)).select_related(
        'kunjungan', 'catalogue_item').get(pk=order.pk)
    item = order.catalogue_item
    if item is None or not item.butuh_consent:
        raise WorkflowConflict('Pemeriksaan ini tidak memerlukan consent.')
    if ConsentPenunjang.objects.filter(order=order).exists():
        raise WorkflowConflict('Consent penunjang sudah tercatat.')
    if order.status != 'DRAFT' or not order.can_transition_to('DIPROSES'):
        raise WorkflowConflict('Consent hanya dicatat untuk order yang menunggu consent.')
    return _proses(order, actor, pemberi=pemberi, hubungan=_teks(hubungan, 50),
                   saksi=_teks(saksi, 150), dicatat_oleh=actor)


def _proses(order, actor, **data):
    """Simpan consent, pindahkan order ke DIPROSES, tagih."""
    consent = ConsentPenunjang.objects.create(order=order, **data)
    order.status = 'DIPROSES'
    order.save(update_fields=['status'])
    charge_order(order, user=actor)
    return consent


@transaction.atomic
def consent_dari_tindakan(tindakan, actor):
    """Informed consent tindakan poli yang sudah tercatat berlaku untuk pesanan PA-nya.

    Dasarnya hanya rekaman tindakan di basis data, bukan isian pemanggil. Tanpa consent
    tindakan, order tetap menunggu consent DPJP (``catat_consent``).
    """
    from pasien.tindakan_models import TindakanBedahPoli

    tindakan = TindakanBedahPoli.objects.select_related('master').get(pk=tindakan.pk)
    if not tindakan.informed_consent or not tindakan.pesanan_pa_id:
        return None
    order = OrderPenunjang.objects.select_for_update(of=('self',)).select_related(
        'kunjungan', 'catalogue_item').get(pk=tindakan.pesanan_pa_id, kunjungan_id=tindakan.kunjungan_id)
    item = order.catalogue_item
    if order.status != 'DRAFT' or item is None or not item.butuh_consent:
        return None
    consent = _proses(
        order, actor, dicatat_oleh=tindakan.dicatat_oleh, diberikan_at=tindakan.informed_consent_at,
        pemberi=f'Tercakup informed consent tindakan poli #{tindakan.pk}: {tindakan.master.nama}'[:150])
    AuditLog.objects.create(
        user=actor, aksi='CREATE', model_name='ConsentPenunjang', object_repr=f'Order #{order.pk}',
        detail=consent.pemberi)
    return consent


def order_terjadwal_terbuka(order):
    """Order katalog berstatus DIPROSES dengan tanggal rencana, belum ditagih, belum ada hasil."""
    return bool(not order.non_katalog and order.status == 'DIPROSES' and order.tanggal_rencana
                and not order.billing_item_id and not order.hasil_pemeriksaan and not order.interpretasi)


@transaction.atomic
def batalkan_order_bedah(visit, order_id, actor, alasan):
    """Batalkan order DRAFT (menunggu consent), order non-katalog terbuka, atau order katalog terjadwal.

    Order terjadwal: DIPROSES, ada tanggal rencana, belum ditagih, belum ada hasil.
    Hanya dokter DPJP episode. Order katalog DIPROSES lainnya tetap lewat jalur hasil. Tidak
    membuat tagihan; satu baris AuditLog mencatat alasan.
    """
    _wajib_dpjp(actor, visit, 'Order dibatalkan oleh dokter DPJP episode.')
    alasan = _teks(alasan, 5000)
    if not 8 <= len(alasan) <= 500:
        raise WorkflowValidation({'alasan': ['Alasan pembatalan wajib diisi, 8 sampai 500 karakter.']})
    KunjunganPasien.objects.select_for_update().get(pk=visit.pk)
    order = OrderPenunjang.objects.select_for_update().filter(pk=order_id, kunjungan=visit).first()
    if order is None:
        raise WorkflowConflict('Order tidak ditemukan pada kunjungan ini.')
    draft = order.status == 'DRAFT'
    non_katalog_terbuka = order.non_katalog and not order.hasil_eksternal and order.status == 'DIPROSES'
    if not (draft or non_katalog_terbuka or order_terjadwal_terbuka(order)) or not order.can_transition_to('BATAL'):
        raise WorkflowConflict('Hanya order yang menunggu consent, order non-katalog terbuka, atau order terjadwal yang belum ditagih dan belum berhasil yang dapat dibatalkan.')
    sebelum = order.status
    order.status = 'BATAL'
    order.save(update_fields=['status'])
    AuditLog.objects.create(
        user=actor, aksi='UPDATE', model_name='OrderPenunjang', object_repr=f'Order #{order.pk}',
        detail=json.dumps({'before': {'status': sebelum}, 'after': {'status': 'BATAL'},
                           'alasan_batal': alasan}))
    return order
