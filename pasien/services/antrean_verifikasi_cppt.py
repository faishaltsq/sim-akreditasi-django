"""CPPT Poli Bedah yang menunggu verifikasi DPJP yang sedang masuk (batas 24 jam)."""
from django.db.models import F
from django.utils import timezone

from pasien import poli_registry
from pasien.models import CPPT, KunjunganPasien
from pasien.professional_care_models import PenugasanDpjpEpisode
from pasien.unit_scope import scope_kunjungan_qs

from .poli_rbac import CLOSED_VISIT_STATUSES, DOKTER_PROFESSIONS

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
