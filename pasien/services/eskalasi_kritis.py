"""Eskalasi nilai kritis Poli Bedah yang belum di-read-back (Task 6.1, F10).

Setelah ``MENIT_ESKALASI`` menit tanpa read-back, order masuk antrean dokter
jaga (dokter di rantai unit IGD, atau pengganti DPJP aktif pada episode itu) dan
Kepala Unit POLI-BEDAH. Penerima hanya mencatat siapa dan kapan menindaklanjuti;
tidak ada instruksi klinis dan tidak ada pengiriman ke layanan luar.
"""
import json
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from accounts.unit_scope import unit_memuat_kode
from akreditasi.models import AuditLog
from pasien.models import OrderPenunjang
from pasien.professional_care_models import PenugasanDpjpEpisode
from pasien.services.nilai_kritis import MENIT_ESKALASI, perlu_eskalasi

UNIT_DOKTER_JAGA = 'IGD'
UNIT_BEDAH = 'POLI-BEDAH'
PROFESI_DOKTER = frozenset({'DOKTER_UMUM', 'DOKTER_SPESIALIS', 'DOKTER_GIGI'})
#: Batas baris panel; antrean eskalasi yang lebih panjang berarti ada masalah lain.
BATAS_PANEL = 100
JAM_RIWAYAT = 24


def _aktif(user):
    return user is not None and getattr(user, 'is_authenticated', False) and user.is_active


def _profil(user):
    return getattr(user, 'profile', None) if _aktif(user) else None


def _pengganti_aktif(user):
    hari = timezone.localdate()
    return PenugasanDpjpEpisode.objects.filter(
        doctor=user, assignment_type='SUBSTITUTE', is_active=True,
        valid_from__lte=hari, valid_until__gte=hari)


def dokter_jaga(user, visit=None):
    """Dokter di rantai unit ``IGD``, atau pengganti aktif pada episode ``visit``."""
    profil = _profil(user)
    if profil is None:
        return False
    if profil.profesi in PROFESI_DOKTER and unit_memuat_kode(user, UNIT_DOKTER_JAGA):
        return True
    if visit is None or profil.profesi not in PROFESI_DOKTER:
        return False
    return _pengganti_aktif(user).filter(visit=visit).exists()


def kepala_unit_bedah(user):
    """Kepala Unit dengan kode ``POLI-BEDAH`` pada rantai unit kerjanya."""
    profil = _profil(user)
    return (profil is not None and profil.role == 'KEPALA_UNIT'
            and unit_memuat_kode(user, UNIT_BEDAH))


def boleh_eskalasi(user, visit=None):
    return dokter_jaga(user, visit) or kepala_unit_bedah(user)


SEMUA = 'SEMUA'


def _hitung_lingkup(user):
    """Lingkup eskalasi ``user``: ``None``, ``SEMUA``, atau himpunan id kunjungan."""
    if not _aktif(user) or _profil(user) is None:
        return None
    if kepala_unit_bedah(user) or dokter_jaga(user):
        return SEMUA
    if _profil(user).profesi not in PROFESI_DOKTER:
        return None  # hanya dokter yang bisa menjadi DPJP pengganti
    ids = frozenset(_pengganti_aktif(user).values_list('visit_id', flat=True))
    return ids or None


def lingkup_penerima(user, request=None):
    """Lingkup penerima, dihitung sekali per ``request`` bila diberikan."""
    if request is None:
        return _hitung_lingkup(user)
    if not hasattr(request, '_lingkup_eskalasi_kritis'):
        request._lingkup_eskalasi_kritis = _hitung_lingkup(user)
    return request._lingkup_eskalasi_kritis


def mungkin_penerima(user, request=None):
    """Apakah ``user`` bisa menjadi penerima eskalasi pada kunjungan mana pun."""
    return lingkup_penerima(user, request) is not None


def _order_bedah_kritis():
    return (
        OrderPenunjang.objects
        .filter(is_critical_value=True, kunjungan__unit_kerja__code=UNIT_BEDAH)
        .exclude(status='BATAL')
        .select_related('kunjungan__pasien')
    )


def _batasi(qs, lingkup):
    return qs if lingkup == SEMUA else qs.filter(kunjungan_id__in=lingkup)


def _qs_antrean(user, sekarang, request=None):
    lingkup = lingkup_penerima(user, request)
    if lingkup is None:
        return None
    batas = sekarang - timedelta(minutes=MENIT_ESKALASI)
    qs = _order_bedah_kritis().filter(
        critical_ack_at__isnull=True, critical_followup_at__isnull=True,
        critical_readback_at__isnull=True, critical_found_at__lte=batas)
    return _batasi(qs, lingkup).order_by('critical_found_at', 'pk')


def antrean_eskalasi(user, sekarang, request=None):
    """Order kritis Bedah yang perlu eskalasi dan belum ditindaklanjuti untuk ``user``.

    Satu query berbasis himpunan; syaratnya sama dengan ``perlu_eskalasi``.
    """
    qs = _qs_antrean(user, sekarang, request)
    return [] if qs is None else list(qs[:BATAS_PANEL])


def jumlah_antrean(user, sekarang, request=None):
    qs = _qs_antrean(user, sekarang, request)
    return 0 if qs is None else min(qs.count(), BATAS_PANEL)


def riwayat_tindak_lanjut(user, sekarang, request=None):
    """Tindak lanjut 24 jam terakhir yang boleh dilihat ``user``, terbaru dulu."""
    lingkup = lingkup_penerima(user, request)
    if lingkup is None:
        return []
    batas = sekarang - timedelta(hours=JAM_RIWAYAT)
    qs = (_order_bedah_kritis().filter(critical_followup_at__gte=batas)
          .select_related('critical_followup_by__profile')
          .order_by('-critical_followup_at', '-pk'))
    return list(_batasi(qs, lingkup)[:BATAS_PANEL])


@transaction.atomic
def tindak_lanjuti(order, actor, sekarang):
    """Catat tindak lanjut eskalasi; idempoten, penindak pertama dipertahankan."""
    terkunci = (OrderPenunjang.objects.select_for_update(of=('self',))
                .select_related('kunjungan__unit_kerja').filter(pk=order.pk).first())
    if (terkunci is None or terkunci.kunjungan is None
            or not boleh_eskalasi(actor, terkunci.kunjungan)):
        raise PermissionDenied('Anda bukan penerima eskalasi nilai kritis ini.')
    if terkunci.critical_followup_at:
        return terkunci
    unit = terkunci.kunjungan.unit_kerja
    if (unit is None or unit.code != UNIT_BEDAH or not terkunci.is_critical_value
            or terkunci.status == 'BATAL' or terkunci.critical_ack_at
            or not perlu_eskalasi(terkunci, sekarang)):
        raise PermissionDenied('Order tidak berada dalam antrean eskalasi.')
    terkunci.critical_followup_at = sekarang
    terkunci.critical_followup_by = actor
    terkunci.save(update_fields=['critical_followup_at', 'critical_followup_by'])
    AuditLog.objects.create(
        user=actor, aksi='UPDATE', model_name='OrderPenunjang',
        object_repr=f'Order #{terkunci.pk}',
        detail=json.dumps({'critical_followup': True}),
    )
    return terkunci
