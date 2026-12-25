"""Task 5.4 (Poli Bedah): order non-katalog dan hasil eksternal, keduanya tanpa tagihan.

Order non-katalog adalah rujuk luar yang tidak ada di katalog; hasil eksternal
adalah dokumentasi hasil yang dibawa pasien beserta lampirannya. Keduanya tidak
membuat ``BillingItem`` dan hasil luar tidak masuk alur nilai kritis RS.
"""
import hashlib
from datetime import date

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from pasien.models import OrderPenunjang

from .igd_assessment_workflow import WorkflowValidation
from .igd_attachments import store_attachment
from .poli_rbac import DPJP, fill_roles, resolve_role

DOKTER = ('DOKTER_UMUM', 'DOKTER_SPESIALIS')


def _teks(nilai, batas):
    return (nilai or '').strip()[:batas] if isinstance(nilai, str) or nilai is None else ''


def buat_order_non_katalog(visit, actor, nama, jenis, alasan, tujuan=''):
    """Order di luar katalog; hanya dokter DPJP episode. Status langsung DIPROSES."""
    profile = getattr(actor, 'profile', None)
    if getattr(profile, 'profesi', None) not in DOKTER or resolve_role(actor, visit) != DPJP:
        raise PermissionDenied('Order non-katalog hanya untuk dokter DPJP episode.')
    nama, alasan = _teks(nama, 255), _teks(alasan, 4000)
    errors = {}
    if not nama:
        errors['nama'] = ['Nama pemeriksaan wajib diisi.']
    if not alasan:
        errors['alasan'] = ['Alasan atau indikasi wajib diisi.']
    if jenis not in dict(OrderPenunjang.JENIS_CHOICES):
        errors['jenis'] = ['Jenis penunjang tidak valid.']
    if tujuan and tujuan not in dict(OrderPenunjang.TUJUAN_EKSTERNAL_CHOICES):
        errors['tujuan_eksternal'] = ['Tujuan eksternal tidak valid.']
    if errors:
        raise WorkflowValidation(errors)
    return OrderPenunjang.objects.create(
        kunjungan=visit, jenis=jenis, nama_pemeriksaan=nama, catatan_klinis=alasan,
        prioritas='RUTIN', status='DIPROSES', non_katalog=True, tujuan_eksternal=tujuan,
        ordered_by=actor, dokter_pengirim=actor.get_full_name() or actor.username)


def catat_hasil_eksternal(visit, actor, nama, asal, tanggal, ringkasan, berkas, workflow=None, order=None):
    """Catat hasil luar beserta lampiran privat; peran pengisi Langkah 7 (perawat, DPJP).

    ``order`` (opsional) adalah order non-katalog terbuka (dengan atau tanpa tujuan eksternal) milik kunjungan yang sama;
    bila diberikan, order itu yang diselesaikan dan tidak ada order baru.
    """
    if resolve_role(actor, visit) not in fill_roles(7, visit):
        raise PermissionDenied('Hasil eksternal dicatat oleh perawat atau DPJP.')
    if order is not None and (order.kunjungan_id != visit.pk or not order.non_katalog
                              or order.hasil_eksternal
                              or order.status != 'DIPROSES'):
        raise WorkflowValidation({'order': ['Pilih order non-katalog yang masih terbuka pada kunjungan ini.']})
    if order is not None:
        nama = order.nama_pemeriksaan
    nama, asal, ringkasan = _teks(nama, 255), _teks(asal, 200), _teks(ringkasan, 4000)
    errors = {}
    if not nama:
        errors['nama'] = ['Nama pemeriksaan wajib diisi.']
    if not asal:
        errors['asal'] = ['Asal hasil (lab atau RS) wajib diisi.']
    if not isinstance(tanggal, date):
        errors['tanggal'] = ['Tanggal hasil wajib diisi.']
    if berkas is None:
        errors['berkas'] = ['Lampiran hasil wajib diunggah.']
    if errors:
        raise WorkflowValidation(errors)
    isi = berkas.read()
    berkas.seek(0)
    meta = {'jenis': 'PENUNJANG', 'filename': berkas.name, 'size': berkas.size,
            'sha256': hashlib.sha256(isi).hexdigest()}
    with transaction.atomic():
        if order is not None:
            order = OrderPenunjang.objects.select_for_update().get(pk=order.pk)
            if order.status != 'DIPROSES' or order.hasil_eksternal:
                raise WorkflowValidation({'order': ['Order rujukan luar sudah tidak terbuka.']})
            order.status = 'SELESAI'
            order.hasil_eksternal = True
            order.asal_eksternal = asal
            order.tanggal_hasil_luar = tanggal
            order.ringkasan_hasil_luar = ringkasan
            order.result_recorded_by = actor
            order.result_recorded_at = timezone.now()
            order.save()
        else:
            order = OrderPenunjang.objects.create(
                kunjungan=visit, jenis='LAINNYA', nama_pemeriksaan=nama, prioritas='RUTIN',
                status='SELESAI', hasil_eksternal=True, asal_eksternal=asal, tanggal_hasil_luar=tanggal,
                ringkasan_hasil_luar=ringkasan, ordered_by=actor, result_recorded_by=actor,
                result_recorded_at=timezone.now(), dokter_pengirim=actor.get_full_name() or actor.username)
        hasil = store_attachment(visit, workflow, actor, meta, berkas, order=order)
        order.lampiran_eksternal_id = hasil['attachment_id']
        order.save(update_fields=['lampiran_eksternal'])
    return order
