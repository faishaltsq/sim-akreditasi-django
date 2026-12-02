"""Notifikasi nilai kritis untuk DPJP episode (Task 13).

Daftar dan pengakuan dibatasi pada DPJP yang penugasannya aktif hari ini di
unit kunjungan yang sama; tidak ada pengiriman ke layanan luar.
"""

import json

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.models import OrderPenunjang
from pasien.professional_care_models import PenugasanDpjpEpisode

#: Batas jumlah baris yang dikirim ke badge; pemotongan dilakukan pemanggil
#: agar queryset tetap dapat disaring lebih lanjut.
BATAS_DAFTAR = 50


def kritis_belum_diakui(user):
    """Order nilai kritis yang belum diakui DPJP milik ``user``."""
    if user is None or not getattr(user, 'is_authenticated', False) or not user.is_active:
        return OrderPenunjang.objects.none()
    hari = timezone.localdate()
    penugasan = PenugasanDpjpEpisode.objects.filter(
        doctor=user, is_active=True,
        valid_from__lte=hari, valid_until__gte=hari,
        unit_id=OuterRef('kunjungan__unit_kerja_id'),
        visit_id=OuterRef('kunjungan_id'),
    )
    return (
        OrderPenunjang.objects
        .filter(is_critical_value=True, critical_ack_at__isnull=True)
        .exclude(status='BATAL')
        .filter(Exists(penugasan))
        .select_related('kunjungan__pasien')
        .order_by('-critical_found_at', '-pk')
    )


@transaction.atomic
def akui_kritis(order_id, user):
    """Tandai order sudah diterima DPJP; idempoten untuk akun yang sama."""
    order = OrderPenunjang.objects.select_for_update().filter(pk=order_id).first()
    if order is None:
        raise PermissionDenied('Order bukan milik DPJP Anda atau bukan nilai kritis.')
    if not kritis_belum_diakui(user).filter(pk=order.pk).exists():
        if order.critical_ack_at and order.critical_ack_by_id == getattr(user, 'pk', None):
            return order
        raise PermissionDenied('Order bukan milik DPJP Anda atau bukan nilai kritis.')
    order.critical_ack_at = timezone.now()
    order.critical_ack_by = user
    order.save(update_fields=['critical_ack_at', 'critical_ack_by'])
    AuditLog.objects.create(
        user=user, aksi='UPDATE', model_name='OrderPenunjang',
        object_repr=f'Order #{order.pk}', detail=json.dumps({'critical_ack': True}),
    )
    return order
