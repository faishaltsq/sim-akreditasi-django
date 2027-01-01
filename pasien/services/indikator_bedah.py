"""Umpan indikator mutu unit Poli Bedah (IMU-POLBED-02, 04, 05) saat finalisasi.

Angka adalah agregat bulanan atas semua kunjungan Bedah berstatus FINAL milik
unit pada bulan berjalan, dihitung ulang penuh tiap finalisasi. Indikator 01,
03, 06, 07, 08 diisi manual lewat form ``CatatanIndikator``.
"""
from decimal import Decimal

from pasien.professional_care_models import CpptRevision
from pasien.services.igd_finalization import (
    _finished_rajal_visits, _waiting_minutes, _write_indicator_angka,
)
from pasien.services.professional_cppt import verification_state_at
from pasien.tindakan_models import TindakanBedahPoli

SERVICE_LINE_BEDAH = 'RAJAL_BEDAH'
KODE_WAKTU_TUNGGU = 'IMU-POLBED-02'
KODE_CONSENT = 'IMU-POLBED-04'
KODE_CPPT = 'IMU-POLBED-05'


def _waktu_tunggu(selesai, now):
    menit = [m for m in (_waiting_minutes(v) for v in selesai) if m is not None]
    total = sum((Decimal(str(round(m, 2))) for m in menit), Decimal('0'))
    return _write_indicator_angka(
        KODE_WAKTU_TUNGGU, now, total, len(menit),
        f'Dihitung otomatis dari {len(menit)} kunjungan POLI-BEDAH selesai bulan '
        f'{now.month}/{now.year} yang waktu tunggunya terukur: rerata menit dari '
        'registrasi selesai ke CPPT pertama SIGNED. Kunjungan tanpa waktu tunggu '
        'terukur dilewati.')


def _consent(selesai, now):
    invasif = TindakanBedahPoli.objects.filter(kunjungan__in=selesai, invasif=True)
    penyebut = invasif.count()
    pembilang = invasif.filter(informed_consent=True).count()
    return _write_indicator_angka(
        KODE_CONSENT, now, pembilang, penyebut,
        f'Dihitung otomatis dari tindakan invasif POLI-BEDAH bulan {now.month}/{now.year} '
        'pada kunjungan selesai. Batasan: urutan "sebelum tindakan" tidak dapat dibuktikan, '
        'yang diukur hanya consent tercatat per tindakan. Tindakan yang dicatat sebelum '
        'fitur consent tersedia terhitung tanpa consent.')


def _cppt(selesai, now):
    penyebut = pembilang = 0
    for visit in selesai:
        # Catatan sesudah asesmen poli final (mis. catatan bangsal setelah admisi) bukan milik poli.
        batas = visit.igd_workflow.finalized_at
        for note in visit.cppt.all():
            if note.status != 'SIGNED' or (batas and note.tanggal > batas):
                continue
            penyebut += 1
            revisi = (CpptRevision.objects.filter(note=note).order_by('-version')
                      .select_related('verification').first())
            verifikasi = getattr(revisi, 'verification', None) if revisi else None
            if verifikasi is not None and verification_state_at(
                    note.verifikasi_due_at, verifikasi.performed_at) == 'TEPAT':
                pembilang += 1
    return _write_indicator_angka(
        KODE_CPPT, now, pembilang, penyebut,
        f'Dihitung otomatis dari CPPT SIGNED POLI-BEDAH bulan {now.month}/{now.year}: '
        'patuh bila revisi terbaru diverifikasi DPJP dalam batas 24 jam. CPPT tanpa '
        'verifikasi dihitung tidak patuh.')


def hitung_indikator_bedah(visit, now):
    """Hitung ulang 02, 04, 05 bulan ``now``; hasil ``{kode: pk CatatanIndikator}``."""
    # Unit asal episode, bukan unit kunjungan: admisi memindahkan pasien ke unit bangsal.
    selesai = list(_finished_rajal_visits(
        visit.igd_workflow.origin_unit_id, now, service_line=SERVICE_LINE_BEDAH,
        kolom_unit='igd_workflow__origin_unit_id'))
    hasil = {}
    for kode, fungsi in ((KODE_WAKTU_TUNGGU, _waktu_tunggu), (KODE_CONSENT, _consent),
                         (KODE_CPPT, _cppt)):
        record = fungsi(selesai, now)
        if record is not None:
            hasil[kode] = record.pk
    return hasil
