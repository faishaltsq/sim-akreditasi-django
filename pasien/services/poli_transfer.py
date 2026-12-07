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

from .antrean import allocate_queue_number
from pasien import poli_registry

from .igd_assessment_workflow import (
    WorkflowValidation, get_visit, poli_for_pk,
)
from .poli_rbac import DPJP, PERAWAT, resolve_role

TRANSFER_ROLES = frozenset({PERAWAT, DPJP})


def _poli(visit):
    """Poli milik kunjungan; unit tak terdaftar dianggap Jantung (perilaku lama)."""
    kode = visit.unit_kerja.code if visit.unit_kerja_id else None
    return poli_registry.by_unit_code(kode) or poli_registry.by_poli('POLI_JANTUNG')


def _tag(visit):
    """Penanda asal di ``catatan_admisi``; dipakai untuk mencegah transfer ganda."""
    return f'Transfer cito dari {_poli(visit).transfer_label}, kunjungan {visit.no_kunjungan}.'


def _alasan_cito(poli, workflow):
    """Label klasifikasi cito Poli Bedah yang tersimpan di Langkah 8, atau ``''``."""
    if poli.service_line != 'RAJAL_BEDAH':
        return ''
    from .poli_bedah_alur import KLASIFIKASI_CITO, klasifikasi_urgensi
    from pasien.schemas_bedah import LABELS
    if klasifikasi_urgensi(workflow) != KLASIFIKASI_CITO:
        return ''
    return LABELS['klasifikasi_urgensi_bedah'][KLASIFIKASI_CITO]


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
    poli = poli_for_pk(pk)
    visit, _workflow = get_visit(pk, user, lock=True, service_line=poli.service_line)
    if resolve_role(user, visit) not in TRANSFER_ROLES:
        raise PermissionDenied('Transfer ke IGD dilakukan perawat atau DPJP poli.')
    existing = active_transfer(visit)
    if existing:
        return existing, False
    cito = _alasan_cito(poli, _workflow)
    if not visit.red_flag_kardio and not cito:
        jenis = 'bedah' if poli.service_line == 'RAJAL_BEDAH' else 'kardiovaskular'
        raise WorkflowValidation({'__all__': [
            f'Transfer ke IGD memerlukan red flag {jenis} yang tersimpan di Langkah 2'
            + (' atau klasifikasi operasi cito di Langkah 8.' if poli.service_line == 'RAJAL_BEDAH'
               else '.')]})
    if visit.status in ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL'):
        raise WorkflowValidation({'__all__': ['Kunjungan poli sudah ditutup.']})

    now = timezone.now()
    alasan = (f'Red flag: {poli.red_flag_labels().get(visit.red_flag_kardio, visit.red_flag_kardio)}.'
              if visit.red_flag_kardio else f'Klasifikasi: {cito}.')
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
        catatan_admisi=f'{_tag(visit)} {alasan}',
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
            service_line__in=poli_registry.rajal_service_lines(),
            status='FINAL').values('kunjungan_id'))
        .select_related('pasien').order_by('-tanggal_masuk')[:50]
    )
    rows = []
    for row in kandidat:
        row.igd_transfer = active_transfer(row)
        if row.igd_transfer is not None:
            rows.append(row)
    return rows
