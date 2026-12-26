"""Usulan order penunjang Poli Bedah (Langkah 7).

Perawat mengusulkan, DPJP episode menyetujui atau menolak. Persetujuan membuat
order biasa lewat ``order_batch`` atas nama DPJP (termasuk consent dan tagihan);
baris usulan menyimpan siapa pengusulnya.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from akreditasi.models import AuditLog
from klinis.services.penunjang_catalogue import resolve_items
from pasien.models import IgdAssessmentWorkflow, UsulanOrderPenunjang

from .igd_assessment_workflow import WorkflowConflict, WorkflowValidation, get_visit
from .penunjang_orders import order_batch, periksa_persiapan
from .poli_rbac import DPJP, PERAWAT, authorize_step

LINE = 'RAJAL_BEDAH'
DOKTER = ('DOKTER_UMUM', 'DOKTER_SPESIALIS')


def _buka(visit, actor, peran, pesan):
    """Kunci kunjungan Bedah yang masih boleh ditulis oleh ``peran``."""
    visit, workflow = get_visit(visit.pk, actor, write=True, lock=True, service_line=LINE)
    if authorize_step(actor, visit, 7, 'fill') != peran or (
            peran == DPJP and actor.profile.profesi not in DOKTER):
        raise PermissionDenied(pesan)
    if workflow and workflow.status == 'FINAL':
        raise WorkflowConflict('Dokumentasi sudah final; usulan order tidak dapat diubah.')
    return visit, workflow


def _menunggu(usulan_id, visit):
    usulan = UsulanOrderPenunjang.objects.select_for_update().filter(pk=usulan_id, kunjungan=visit).first()
    if usulan is None:
        raise WorkflowConflict('Usulan tidak ditemukan pada kunjungan ini.')
    if usulan.status != 'MENUNGGU':
        raise WorkflowConflict('Usulan ini sudah diputus.')
    return usulan


def item_berorder_terbuka(visit):
    """Item yang masih punya order DRAFT atau DIPROSES pada kunjungan ini."""
    return set(visit.order_penunjang.filter(status__in=('DRAFT', 'DIPROSES'), catalogue_item__isnull=False)
               .values_list('catalogue_item_id', flat=True))


LABEL_PERSIAPAN = {
    'fasting': 'Puasa', 'pregnancy': 'Kehamilan', 'contrast_allergy': 'Alergi kontras', 'specimen': 'Spesimen',
    'site': 'Lokasi', 'region': 'Regio', 'side': 'Sisi', 'contrast': 'Kontras',
    'external_destination': 'Tujuan luar',
}
NILAI_PERSIAPAN = {'YES': 'Ya', 'NO': 'Tidak', 'UNKNOWN': 'Belum diketahui', 'NA': 'Tidak berlaku'}


def usulan_untuk_layar(visit):
    """Usulan kunjungan beserta teks persiapan dan penanda order terbuka."""
    terbuka = item_berorder_terbuka(visit)
    daftar = list(visit.usulan_penunjang.select_related('item', 'diusulkan_oleh', 'diputus_oleh'))
    for usulan in daftar:
        usulan.persiapan_teks = [
            f'{LABEL_PERSIAPAN.get(kunci, kunci)}: {NILAI_PERSIAPAN.get(nilai, nilai)}'
            for kunci, nilai in usulan.persiapan.items() if nilai]
        usulan.order_terbuka = usulan.status == 'MENUNGGU' and usulan.item_id in terbuka
    return daftar


def _putuskan(usulan, actor, status, alasan='', order=None):
    usulan.status = status
    usulan.alasan = alasan
    usulan.order = order
    usulan.diputus_oleh = actor
    usulan.diputus_at = timezone.now()
    usulan.save(update_fields=['status', 'alasan', 'order', 'diputus_oleh', 'diputus_at'])
    _audit(actor, 'UPDATE', usulan, f'{status}. {alasan}'.strip())


def _audit(actor, aksi, usulan, detail):
    AuditLog.objects.create(user=actor, aksi=aksi, model_name='UsulanOrderPenunjang',
                            object_repr=f'Usulan #{usulan.pk}', detail=detail)


@transaction.atomic
def usulkan(visit, actor, items):
    """Simpan usulan per pemeriksaan. Persiapan wajib diperiksa saat disetujui."""
    visit, _workflow = _buka(visit, actor, PERAWAT, 'Usulan order dibuat oleh perawat.')
    if not isinstance(items, list) or any(not isinstance(e, dict) for e in items):
        raise WorkflowValidation({'items': ['Gunakan daftar pemeriksaan.']})
    katalog = resolve_items(actor, [e.get('item_id') for e in items])
    menunggu = set(visit.usulan_penunjang.filter(status='MENUNGGU').values_list('item_id', flat=True))
    hasil = []
    for entri, item in zip(items, katalog):
        indikasi = entri.get('indication')
        if not isinstance(indikasi, str) or not 1 <= len(indikasi.strip()) <= 4000 \
                or entri.get('prioritas') not in ('CITO', 'RUTIN'):
            raise WorkflowValidation({'items': ['Indikasi dan prioritas wajib diisi.']})
        if not item.kode.startswith('bedah-'):
            raise WorkflowValidation({'items': ['Pemeriksaan di luar katalog Poli Bedah.']})
        if item.pk in menunggu:
            raise WorkflowValidation({'items': [f'{item.nama} sudah diusulkan dan menunggu DPJP.']})
        persiapan = entri.get('preparation', {})
        periksa_persiapan(persiapan)
        usulan = UsulanOrderPenunjang.objects.create(
            kunjungan=visit, item=item, prioritas=entri['prioritas'], indikasi=indikasi.strip(),
            persiapan=persiapan, diusulkan_oleh=actor)
        _audit(actor, 'CREATE', usulan, item.nama)
        hasil.append(usulan)
    return hasil


@transaction.atomic
def setujui(usulan_id, visit, actor):
    """Jadikan satu usulan order DPJP; sekali saja."""
    visit, workflow = _buka(visit, actor, DPJP, 'Usulan disetujui oleh dokter DPJP episode.')
    usulan = _menunggu(usulan_id, visit)
    if usulan.item_id in item_berorder_terbuka(visit):
        raise WorkflowConflict(f'{usulan.item.nama} sudah punya order yang masih terbuka. '
                               'Tolak usulan ini atau selesaikan order itu lebih dulu.')
    if workflow is None:
        # order_batch mengenali alur Bedah (order menunggu consent) dari workflow.
        from .. import poli_registry
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=visit, origin_unit=visit.unit_kerja, service_line=LINE,
            schema_key=poli_registry.by_service_line(LINE).schema_key)
    hasil = order_batch(visit, workflow, actor, {'items': [{
        'item_id': usulan.item_id, 'prioritas': usulan.prioritas, 'indication': usulan.indikasi,
        'preparation': usulan.persiapan}]})
    order = visit.order_penunjang.get(pk=hasil['order_ids'][0])
    # Sama seperti order lewat layar: isi klinis berubah, tanda tangan lama gugur.
    workflow.signatures = {}
    workflow.version += 1
    workflow.updated_by = actor
    workflow.save()
    _putuskan(usulan, actor, 'DISETUJUI', order=order)
    return order


@transaction.atomic
def tolak(usulan_id, visit, actor, alasan):
    visit, _workflow = _buka(visit, actor, DPJP, 'Usulan ditolak oleh dokter DPJP episode.')
    usulan = _menunggu(usulan_id, visit)
    alasan = alasan.strip() if isinstance(alasan, str) else ''
    if not 8 <= len(alasan) <= 500:
        raise WorkflowValidation({'alasan': ['Alasan penolakan wajib diisi, 8 sampai 500 karakter.']})
    _putuskan(usulan, actor, 'DITOLAK', alasan)
    return usulan


@transaction.atomic
def batalkan(usulan_id, visit, actor):
    """Perawat menarik usulannya sendiri selama belum diputus."""
    visit, _workflow = _buka(visit, actor, PERAWAT, 'Usulan dibatalkan oleh pengusulnya.')
    usulan = _menunggu(usulan_id, visit)
    if usulan.diusulkan_oleh_id != actor.pk:
        raise PermissionDenied('Usulan dibatalkan oleh pengusulnya.')
    _putuskan(usulan, actor, 'DITOLAK', 'Dibatalkan pengusul')
    return usulan
