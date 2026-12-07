"""Penjadwalan operasi IBS dari Poli Bedah: validasi slot, tiket turunan, dan antrean.

Aturan: hanya DPJP episode, hanya untuk klasifikasi Elektif atau Cito (Langkah 8), satu jadwal
aktif per kunjungan, pasien yang sama tidak berada di dua operasi yang bertumpuk, dan ruang OK
yang sama tidak bertumpuk. Cito boleh masuk slot elektif tanpa menghapusnya; elektif yang
bertumpuk dilaporkan di ``bentrok_elektif`` supaya dapat dijadwalkan ulang oleh petugas.
"""
from datetime import datetime, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, IntegerField, Value, When
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien import poli_registry
from pasien.ibs_models import (
    ANESTESI_CHOICES, DARAH_CHOICES, JENIS_OK_CHOICES, SISI_CHOICES, STATUS_AKTIF,
    JadwalOperasi, KonsulPraAnestesi, PermintaanDarah,
)
from pasien.models import KunjunganPasien

URGENSI_DARI_KLASIFIKASI = {'OPERASI_ELEKTIF': 'ELEKTIF', 'OPERASI_CITO': 'CITO'}
_PILIHAN = {
    'jenis_ok': {k for k, _ in JENIS_OK_CHOICES},
    'anestesi': {k for k, _ in ANESTESI_CHOICES},
    'kebutuhan_darah': {k for k, _ in DARAH_CHOICES},
}
_TEKS = ('lokasi_anatomi', 'ruang_ok', 'puasa_padat_jam', 'puasa_cair_jam',
         'profilaksis_antibiotik', 'obat_dihentikan', 'obat_dilanjutkan')


def _galat(pesan, kolom='__all__'):
    return ValidationError({kolom: [pesan]})


def _rentang(tanggal, jam, durasi):
    mulai = datetime.combine(tanggal, jam)
    return mulai, mulai + timedelta(minutes=durasi)


def _bertumpuk(jadwal, mulai, selesai):
    awal, akhir = _rentang(jadwal.tanggal_operasi, jadwal.jam_mulai, jadwal.durasi_menit)
    return awal < selesai and mulai < akhir


def _urgensi(workflow):
    from .poli_bedah_alur import klasifikasi_urgensi
    return URGENSI_DARI_KLASIFIKASI.get(klasifikasi_urgensi(workflow))


def _bersihkan(visit, workflow, data):
    """Nilai bersih untuk model, atau ``ValidationError`` berisi semua galat."""
    galat = {}
    urgensi = _urgensi(workflow)
    if urgensi is None:
        raise _galat('Penjadwalan operasi hanya untuk klasifikasi Rencana Operasi Elektif atau '
                     'Operasi Urgensi / Cito di Langkah 8.')
    bersih = {'urgensi': urgensi}
    for kolom, pilihan in _PILIHAN.items():
        nilai = data.get(kolom)
        if nilai not in pilihan:
            galat[kolom] = ['Pilih salah satu pilihan yang tersedia.']
        bersih[kolom] = nilai
    sisi = data.get('sisi') or ''
    if sisi and sisi not in {k for k, _ in SISI_CHOICES}:
        galat['sisi'] = ['Pilih Kanan, Kiri, atau Bilateral.']
    bersih['sisi'] = sisi
    nama = (data.get('tindakan_nama') or '').strip()
    if not nama:
        galat['tindakan_nama'] = ['Nama rencana tindakan operasi wajib diisi.']
    bersih['tindakan_nama'] = nama[:300]
    durasi = data.get('durasi_menit')
    if not isinstance(durasi, int) or isinstance(durasi, bool) or durasi <= 0:
        galat['durasi_menit'] = ['Perkiraan durasi harus lebih dari nol menit.']
    bersih['durasi_menit'] = durasi
    tanggal, jam = data.get('tanggal_operasi'), data.get('jam_mulai')
    if tanggal is None or jam is None:
        galat['tanggal_operasi'] = ['Tanggal dan jam mulai operasi wajib diisi.']
    elif urgensi == 'ELEKTIF' and tanggal < timezone.localdate():
        galat['tanggal_operasi'] = ['Tanggal operasi elektif tidak boleh sebelum hari ini.']
    bersih['tanggal_operasi'], bersih['jam_mulai'] = tanggal, jam
    kolf = data.get('darah_kolf')
    if bersih['kebutuhan_darah'] in ('PRC', 'WB', 'TC'):
        if not isinstance(kolf, int) or isinstance(kolf, bool) or kolf <= 0:
            galat['darah_kolf'] = ['Jumlah kolf wajib diisi dan lebih dari nol.']
    elif kolf not in (None, ''):
        galat['darah_kolf'] = ['Jumlah kolf hanya untuk kebutuhan darah.']
    bersih['darah_kolf'] = kolf if kolf not in ('',) else None
    for kolom in _TEKS:
        bersih[kolom] = (data.get(kolom) or '').strip()
    kode = (data.get('kode_icd9') or '').strip()
    bersih['tindakan_icd9'] = None
    if kode:
        from klinis.models import MasterIcd9
        master = MasterIcd9.objects.filter(kode=kode).first()
        if master is None:
            galat['kode_icd9'] = ['Kode ICD-9-CM tidak ditemukan pada master.']
        bersih['tindakan_icd9'] = master
    if galat:
        raise ValidationError(galat)
    return bersih


def _periksa_slot(visit, bersih):
    """Tolak jadwal ganda; kembalikan elektif yang bertumpuk dengan operasi cito."""
    mulai, selesai = _rentang(bersih['tanggal_operasi'], bersih['jam_mulai'], bersih['durasi_menit'])
    aktif = JadwalOperasi.objects.select_for_update().filter(status__in=STATUS_AKTIF)
    if aktif.filter(kunjungan=visit).exists():
        raise _galat('Kunjungan ini sudah punya jadwal operasi aktif; batalkan dulu untuk mengganti.')
    lawan = [j for j in aktif.filter(tanggal_operasi=bersih['tanggal_operasi'])
             .select_related('kunjungan') if _bertumpuk(j, mulai, selesai)]
    if any(j.kunjungan.pasien_id == visit.pasien_id for j in lawan):
        raise _galat('Pasien ini sudah punya operasi lain pada waktu yang bertumpuk.',
                     'jam_mulai')
    bentrok_elektif = []
    ruang = bersih['ruang_ok']
    for j in lawan:
        if not ruang or j.ruang_ok != ruang:
            continue
        if bersih['urgensi'] == 'CITO' and j.urgensi == 'ELEKTIF':
            bentrok_elektif.append(j)
            continue
        raise _galat(f'Ruang {ruang} sudah terpakai pada waktu yang bertumpuk.', 'ruang_ok')
    return bentrok_elektif


@transaction.atomic
def buat_jadwal(visit, user, data):
    """Buat jadwal operasi untuk satu kunjungan Bedah, beserta tiket turunannya."""
    from pasien.models import IgdAssessmentWorkflow
    from .poli_rbac import DPJP, resolve_role

    poli = poli_registry.by_unit_code(visit.unit_kerja.code if visit.unit_kerja_id else None)
    if poli is None or poli.service_line != 'RAJAL_BEDAH':
        raise _galat('Penjadwalan operasi hanya untuk kunjungan Poli Spesialis Bedah.')
    if resolve_role(user, visit) != DPJP:
        raise PermissionDenied('Penjadwalan operasi hanya oleh DPJP episode.')
    visit = KunjunganPasien.objects.select_for_update().get(pk=visit.pk)
    workflow = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
    bersih = _bersihkan(visit, workflow, data)
    bentrok = _periksa_slot(visit, bersih)
    jadwal = JadwalOperasi.objects.create(kunjungan=visit, status='TERJADWAL',
                                          dibuat_oleh=user, **bersih)
    if jadwal.anestesi != 'LOKAL':
        KonsulPraAnestesi.objects.create(jadwal=jadwal)
    if jadwal.kebutuhan_darah != 'TIDAK_ADA':
        PermintaanDarah.objects.create(jadwal=jadwal, jenis=jadwal.kebutuhan_darah,
                                       jumlah_kolf=jadwal.darah_kolf)
    AuditLog.objects.create(user=user, aksi='CREATE', model_name='JadwalOperasi',
                            object_repr=f'Jadwal operasi #{jadwal.pk}',
                            detail=f'{jadwal.urgensi}; kunjungan {visit.no_kunjungan}')
    jadwal.bentrok_elektif = bentrok
    return jadwal


@transaction.atomic
def batalkan_jadwal(jadwal, user, alasan):
    """Batalkan jadwal aktif; tiket konsul dan permintaan darah ikut dibatalkan."""
    from .poli_rbac import DPJP, resolve_role

    if resolve_role(user, jadwal.kunjungan) != DPJP:
        raise PermissionDenied('Pembatalan jadwal operasi hanya oleh DPJP episode.')
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=jadwal.pk)
    if jadwal.status != 'TERJADWAL':
        raise _galat('Hanya jadwal yang masih terjadwal yang dapat dibatalkan.')
    jadwal.status = 'BATAL'
    jadwal.alasan_batal = (alasan or '').strip()[:300]
    jadwal.save(update_fields=['status', 'alasan_batal', 'updated_at'])
    KonsulPraAnestesi.objects.filter(jadwal=jadwal).exclude(status='SELESAI').update(status='BATAL')
    PermintaanDarah.objects.filter(jadwal=jadwal).exclude(status='SELESAI').update(status='BATAL')
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name='JadwalOperasi',
                            object_repr=f'Jadwal operasi #{jadwal.pk}',
                            detail=f'Dibatalkan: {jadwal.alasan_batal or "-"}')
    return jadwal


def antrean_ibs():
    """Jadwal aktif: Cito lebih dulu, lalu menurut waktu; elektif tidak pernah dibuang."""
    urutan = Case(When(urgensi='CITO', then=Value(0)), default=Value(1), output_field=IntegerField())
    return (JadwalOperasi.objects.filter(status__in=STATUS_AKTIF)
            .select_related('kunjungan__pasien')
            .order_by(urutan, 'tanggal_operasi', 'jam_mulai', 'pk'))
