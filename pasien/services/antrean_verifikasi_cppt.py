"""CPPT Poli Bedah yang menunggu verifikasi DPJP yang sedang masuk (batas 24 jam)."""
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import F
from django.utils import timezone

from pasien import poli_registry
from pasien.models import CPPT, KunjunganPasien
from pasien.professional_care_models import PenugasanDpjpEpisode
from pasien.unit_scope import scope_kunjungan_qs

from .igd_assessment_workflow import WorkflowConflict
from .poli_rbac import CLOSED_VISIT_STATUSES, DOKTER_PROFESSIONS
from .professional_cppt import verify_cppt

SERVICE_LINE = 'RAJAL_BEDAH'


def berlaku_untuk(user):
    """Antrean ini hanya untuk akun dokter, dan hanya bila layar Poli Bedah aktif."""
    profesi = getattr(getattr(user, 'profile', None), 'profesi', None)
    spec = poli_registry.by_service_line(SERVICE_LINE)
    return profesi in DOKTER_PROFESSIONS and spec.enabled()


def catatan_menunggu(user):
    """Catatan menunggu pada episode aktif yang DPJP-nya ``user``, tenggat terdekat lebih dulu.

    Episode final atau ditutup tidak ikut: di sana verifikasi sudah tidak dapat dilakukan.
    """
    if not berlaku_untuk(user):
        return CPPT.objects.none()
    hari = timezone.localdate()
    penugasan = PenugasanDpjpEpisode.objects.filter(
        doctor=user, is_active=True, valid_from__lte=hari, valid_until__gte=hari,
        unit_id=F('visit__unit_kerja_id'))
    kunjungan = scope_kunjungan_qs(
        KunjunganPasien.objects.filter(
            pk__in=penugasan.values('visit_id'), jenis_kunjungan='RAJAL',
            igd_workflow__service_line=SERVICE_LINE)
        .exclude(igd_workflow__status='FINAL').exclude(status__in=CLOSED_VISIT_STATUSES),
        user.profile)
    return (CPPT.objects.filter(kunjungan__in=kunjungan, status='SIGNED', verifikasi_dpjp=False)
            .select_related('kunjungan__pasien')
            .order_by(F('verifikasi_due_at').asc(nulls_last=True), 'pk'))


def baris_antrean(user, now=None):
    """Tiap catatan beserta sisa waktunya, untuk daftar di layar."""
    now = now or timezone.now()
    hasil = []
    for note in catatan_menunggu(user):
        sisa, lewat = '', False
        if note.verifikasi_due_at:
            menit = int((note.verifikasi_due_at - now).total_seconds() // 60)
            lewat = note.verifikasi_due_at <= now
            sisa = '' if lewat else f'Sisa {menit // 60} jam {menit % 60} menit'
        hasil.append({'note': note, 'sisa': sisa, 'lewat': lewat})
    return hasil


def verifikasi_banyak(actor, items):
    """Verifikasi beberapa CPPT menunggu satu per satu melalui ``verify_cppt``.

    ``items`` adalah daftar ``(note_id, expected_version, request_id)``.
    Kegagalan satu catatan dicatat tanpa menggagalkan catatan sah lainnya.
    """
    if not berlaku_untuk(actor):
        raise PermissionDenied('Antrean verifikasi CPPT hanya untuk dokter DPJP.')
    allowed_ids = set(catatan_menunggu(actor).values_list('pk', flat=True))
    ok, gagal = [], []
    for note_id, expected_version, request_id in items:
        if note_id not in allowed_ids:
            gagal.append({'note_id': note_id, 'error': 'Catatan tidak berada pada antrean Anda.'})
            continue
        try:
            verify_cppt(actor, note_id, expected_version, UUID(str(request_id)))
            ok.append(note_id)
        except (PermissionDenied, ValidationError, WorkflowConflict, ValueError) as exc:
            gagal.append({'note_id': note_id, 'error': str(exc)})
    return {'ok': ok, 'gagal': gagal}
