"""Task 5.5 (Poli Bedah): consent penunjang berisiko.

Order item ``butuh_consent`` lahir DRAFT dan belum ditagih. Hanya dokter DPJP
episode yang mencatat consent; pada saat itu order pindah ke DIPROSES dan
ditagih tepat sekali, dalam satu transaksi.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction

from pasien.models import ConsentPenunjang, OrderPenunjang

from .igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from .penunjang_billing import charge_order
from .poli_rbac import DPJP, resolve_role

DOKTER = ('DOKTER_UMUM', 'DOKTER_SPESIALIS')


def _teks(nilai, batas):
    return nilai.strip()[:batas] if isinstance(nilai, str) else ''


@transaction.atomic
def catat_consent(order, actor, pemberi, hubungan='', saksi=''):
    """Catat consent, pindahkan order DRAFT ke DIPROSES, lalu tagih sekali."""
    profile = getattr(actor, 'profile', None)
    if getattr(profile, 'profesi', None) not in DOKTER or resolve_role(actor, order.kunjungan) != DPJP:
        raise PermissionDenied('Consent penunjang dicatat oleh dokter DPJP episode.')
    pemberi = _teks(pemberi, 150)
    if not pemberi:
        raise WorkflowValidation({'pemberi': ['Nama pemberi persetujuan wajib diisi.']})
    order = OrderPenunjang.objects.select_for_update().select_related(
        'kunjungan', 'catalogue_item').get(pk=order.pk)
    item = order.catalogue_item
    if item is None or not item.butuh_consent:
        raise WorkflowConflict('Pemeriksaan ini tidak memerlukan consent.')
    if ConsentPenunjang.objects.filter(order=order).exists():
        raise WorkflowConflict('Consent penunjang sudah tercatat.')
    if order.status != 'DRAFT' or not order.can_transition_to('DIPROSES'):
        raise WorkflowConflict('Consent hanya dicatat untuk order yang menunggu consent.')
    consent = ConsentPenunjang.objects.create(
        order=order, pemberi=pemberi, hubungan=_teks(hubungan, 50), saksi=_teks(saksi, 150),
        dicatat_oleh=actor)
    order.status = 'DIPROSES'
    order.save(update_fields=['status'])
    charge_order(order, user=actor)
    return consent
