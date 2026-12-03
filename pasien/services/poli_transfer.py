"""Transfer cito dari POLI-JANTUNG ke IGD (matriks langkah 2: red flag berat).

Tim poli tidak memegang modul IGD, jadi tombolnya tidak menautkan ke dasbor IGD
(yang menolak mereka dengan 403). Sebagai gantinya episode IGD baru didaftarkan
atas nama pasien yang sama dan muncul di antrean IGD dengan triase merah. Hak
akses siapa pun tidak diperluas.

Episode poli tidak ditutup di sini: disposisinya tetap diisi DPJP di Langkah 10.
Tetapi antreannya dilepas (status ``DISPOSISI``, antrean ``SELESAI``) supaya pasien
tidak tampil menunggu di poli sekaligus di IGD.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.models import KunjunganPasien
from pasien.workflow_schemas import STEP_LABELS

from .antrean import allocate_queue_number
from .igd_assessment_workflow import (
    RAJAL_JANTUNG_SERVICE_LINE, WorkflowValidation, get_visit,
)
from .poli_rbac import DPJP, PERAWAT, resolve_role

TRANSFER_ROLES = frozenset({PERAWAT, DPJP})


def _tag(visit):
    """Penanda asal di ``catatan_admisi``; dipakai untuk mencegah transfer ganda."""
    return f'Transfer cito dari Poli Jantung, kunjungan {visit.no_kunjungan}.'


def active_transfer(visit):
    """Episode IGD yang sudah dibuat dari kunjungan poli ini, atau ``None``."""
    return (
        KunjunganPasien.objects
        .filter(pasien_id=visit.pasien_id, jenis_kunjungan='IGD',
                catatan_admisi__startswith=_tag(visit))
        .exclude(status='BATAL')
        .order_by('-pk')
        .first()
    )


@transaction.atomic
def transfer_to_igd(pk, user):
    """``(episode IGD, baru dibuat?)`` untuk satu kunjungan poli ber-red-flag."""
    visit, _workflow = get_visit(pk, user, lock=True, service_line=RAJAL_JANTUNG_SERVICE_LINE)
    if resolve_role(user, visit) not in TRANSFER_ROLES:
        raise PermissionDenied('Transfer ke IGD dilakukan perawat atau DPJP poli.')
    existing = active_transfer(visit)
    if existing:
        return existing, False
    if not visit.red_flag_kardio:
        raise WorkflowValidation({'__all__': [
            'Transfer ke IGD memerlukan red flag kardiovaskular yang tersimpan di Langkah 2.']})
    if visit.status in ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL'):
        raise WorkflowValidation({'__all__': ['Kunjungan poli sudah ditutup.']})

    now = timezone.now()
    red_flag = STEP_LABELS['red_flag_kardio'].get(visit.red_flag_kardio, visit.red_flag_kardio)
    igd = KunjunganPasien.objects.create(
        pasien=visit.pasien,
        no_kunjungan=f'IGD-TRF-{now:%y%m%d%H%M%S}-{visit.pk}',
        jenis_kunjungan='IGD',
        status='TRIAGE',
        triage='MERAH',
        flag_khusus='KRITIS',
        status_antrean='MENUNGGU',
        nomor_antrean=allocate_queue_number('IGD', tanggal=timezone.localdate()),
        penjamin=visit.penjamin,
        dpjp='Dokter Jaga IGD',
        tanggal_masuk=now,
        catatan_admisi=f'{_tag(visit)} Red flag: {red_flag}.',
        created_by=user,
    )
    # Pasien kini dilayani IGD: antrean poli dilepas supaya tidak tampil menunggu
    # di dua tempat. Status DISPOSISI sama dengan yang dipakai rujuk antar-poli;
    # episode tetap terbuka dan DPJP menutupnya di Langkah 10.
    visit.status = 'DISPOSISI'
    visit.status_antrean = 'SELESAI'
    visit.save(update_fields=['status', 'status_antrean'])
    AuditLog.objects.create(
        user=user, aksi='CREATE', model_name='KunjunganPasien',
        object_repr=f'Kunjungan #{igd.pk}',
        detail=f'Transfer cito ke IGD dari kunjungan poli {visit.no_kunjungan}.')
    return igd, True


def episode_dialihkan(queryset):
    """Episode poli yang dilepas dari antrean karena transfer ke IGD, tanpa disposisi akhir.

    Mengembalikan kunjungan poli (terbaru dulu) dengan ``igd_transfer`` pada tiap
    baris. Episode yang workflow-nya sudah FINAL tidak ditampilkan.
    """
    from pasien.models import IgdAssessmentWorkflow

    kandidat = list(
        queryset.filter(jenis_kunjungan='RAJAL', status='DISPOSISI')
        .exclude(pk__in=IgdAssessmentWorkflow.objects.filter(
            service_line=RAJAL_JANTUNG_SERVICE_LINE, status='FINAL').values('kunjungan_id'))
        .select_related('pasien').order_by('-tanggal_masuk')[:50]
    )
    rows = []
    for row in kandidat:
        row.igd_transfer = active_transfer(row)
        if row.igd_transfer is not None:
            rows.append(row)
    return rows
