"""Penjadwalan operasi IBS dari Poli Bedah: validasi slot, tiket turunan, dan antrean.

Aturan: hanya DPJP episode, hanya untuk klasifikasi Elektif atau Cito (Langkah 8), satu jadwal
aktif per kunjungan, pasien yang sama tidak berada di dua operasi yang bertumpuk, dan ruang OK
yang sama tidak bertumpuk. Cito boleh masuk slot elektif tanpa menghapusnya; elektif yang
bertumpuk dilaporkan di ``bentrok_elektif`` supaya dapat dijadwalkan ulang oleh petugas.
"""
from datetime import datetime, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Value, When
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien import poli_registry
from pasien.ibs_models import (
    ANESTESI_CHOICES, DARAH_CHOICES, JENIS_OK_CHOICES, KATEGORI_OPERASI_CHOICES, SISI_CHOICES,
    STATUS_AKTIF,
    AsesmenPraBedah, ConsentOperasi, JadwalOperasi, KonsulPraAnestesi, PermintaanDarah,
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
    kategori = data.get('kategori_operasi') or ''
    if kategori and kategori not in {k for k, _ in KATEGORI_OPERASI_CHOICES}:
        galat['kategori_operasi'] = ['Pilih Mayor, Sedang, atau Minor.']
    bersih['kategori_operasi'] = kategori
    for kolom in ('asisten_operator', 'dokter_anestesi'):
        bersih[kolom] = (data.get(kolom) or '').strip()[:150]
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


def nomor_surat_berikut(tahun):
    """Nomor surat pengantar operasi berikutnya, ``SPO-BED-{TAHUN}-{NNNN}``; jadwal batal tetap memegang nomornya."""
    awalan = f'SPO-BED-{tahun}-'
    terakhir = (JadwalOperasi.objects.filter(nomor_surat__startswith=awalan)
                .order_by('-nomor_surat').values_list('nomor_surat', flat=True).first())
    return f'{awalan}{(int(terakhir[len(awalan):]) + 1) if terakhir else 1:04d}'


def _buat_dengan_nomor(visit, user, bersih):
    """Buat jadwal dengan nomor surat baru; balapan nomor diulang dalam savepoint (maksimal 5 kali)."""
    tahun = timezone.localdate().year
    for percobaan in range(5):
        try:
            with transaction.atomic():
                return JadwalOperasi.objects.create(
                    kunjungan=visit, status='TERJADWAL', dibuat_oleh=user,
                    nomor_surat=nomor_surat_berikut(tahun), **bersih)
        except IntegrityError as exc:
            if 'nomor_surat' not in str(exc) and 'unik_nomor_surat_operasi' not in str(exc):
                raise
            if percobaan == 4:
                raise
    raise AssertionError('tidak tercapai')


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
    jadwal = _buat_dengan_nomor(visit, user, bersih)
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
    KonsulPraAnestesi.objects.filter(jadwal=jadwal).exclude(status__in=('SELESAI', 'DITOLAK')).update(status='BATAL')
    PermintaanDarah.objects.filter(jadwal=jadwal).exclude(status__in=('SELESAI', 'DITOLAK')).update(status='BATAL')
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


# ── Site marking, consent, dan daftar periksa pra-bedah ──────────────────────

JENIS_CONSENT = ('BEDAH', 'ANESTESI')


def _boleh_menulis(user, jadwal):
    from .poli_rbac import DPJP, PERAWAT, resolve_role
    if resolve_role(user, jadwal.kunjungan) not in (DPJP, PERAWAT):
        raise PermissionDenied('Hanya DPJP atau perawat episode yang boleh mencatat persiapan operasi.')


def _boleh_consent(user, jadwal):
    """Persetujuan tindakan: DPJP (pemberi informasi); perawat memegang persiapan lain, bukan consent."""
    from .poli_rbac import DPJP, resolve_role
    if resolve_role(user, jadwal.kunjungan) != DPJP:
        raise PermissionDenied('Persetujuan tindakan operasi hanya dicatat oleh DPJP episode.')


def _boleh_diubah(jadwal):
    if jadwal.status != 'TERJADWAL':
        raise _galat('Jadwal operasi ini sudah tidak aktif.')
    if jadwal.daftar_periksa_final_at:
        raise _galat('Daftar periksa pra-bedah sudah final; isian terkunci.')


@transaction.atomic
def catat_site_marking(jadwal, user, catatan=''):
    """Catat penandaan lokasi operasi (SKP 4); butuh sisi anatomi pada jadwal."""
    _boleh_menulis(user, jadwal)
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=jadwal.pk)
    _boleh_diubah(jadwal)
    if not jadwal.sisi:
        raise _galat('Jadwal ini tidak punya sisi anatomi yang perlu ditandai.', 'sisi')
    jadwal.site_marking_at = timezone.now()
    jadwal.site_marking_oleh = user
    jadwal.site_marking_catatan = (catatan or '').strip()[:300]
    jadwal.save(update_fields=['site_marking_at', 'site_marking_oleh', 'site_marking_catatan',
                               'updated_at'])
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name='JadwalOperasi',
                            object_repr=f'Jadwal operasi #{jadwal.pk}', detail='Site marking dicatat')
    return jadwal


@transaction.atomic
def catat_consent(jadwal, user, jenis, data):
    """Catat persetujuan (atau penolakan) tindakan bedah/anestesi dengan saksi."""
    from pasien.models import GeneralConsentRawatInap

    _boleh_consent(user, jadwal)
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=jadwal.pk)
    _boleh_diubah(jadwal)
    if jenis not in JENIS_CONSENT:
        raise _galat('Jenis persetujuan tidak dikenal.', 'jenis')
    if jenis == 'ANESTESI' and jadwal.anestesi == 'LOKAL':
        raise _galat('Anestesi lokal tidak memerlukan persetujuan anestesi terpisah.', 'jenis')
    galat = {}
    penandatangan = (data.get('penandatangan_nama') or '').strip()
    saksi = (data.get('saksi_nama') or '').strip()
    hubungan = data.get('hubungan')
    if not penandatangan:
        galat['penandatangan_nama'] = ['Nama pasien atau wali yang menandatangani wajib diisi.']
    if not saksi:
        galat['saksi_nama'] = ['Nama saksi wajib diisi.']
    if hubungan not in {k for k, _ in GeneralConsentRawatInap.HUBUNGAN_CHOICES}:
        galat['hubungan'] = ['Pilih hubungan dengan pasien.']
    from . import ttd_consent
    ttd, galat_ttd = ttd_consent.siapkan(data)
    galat.update(galat_ttd)
    if galat:
        raise ValidationError(galat)
    pemberi = (data.get('pemberi_info') or '').strip() or (user.get_full_name() or user.username)
    consent, _ = ConsentOperasi.objects.update_or_create(
        jadwal=jadwal, jenis=jenis,
        defaults={'penandatangan_nama': penandatangan[:150], 'hubungan': hubungan,
                  'pemberi_info': pemberi[:150], 'saksi_nama': saksi[:150],
                  'penolakan': bool(data.get('penolakan')), 'dicatat_oleh': user})
    ttd_consent.terapkan(consent, user, ttd)
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name='ConsentOperasi',
                            object_repr=f'Consent {jenis} jadwal #{jadwal.pk}',
                            detail=('Penolakan' if consent.penolakan else 'Persetujuan')
                            + (f'; tanda tangan {", ".join(sorted(ttd))}' if ttd else ''))
    return consent


def butir_daftar_periksa(jadwal):
    """Butir daftar periksa pra-bedah, hanya yang relevan dengan isi jadwal.

    Butir otomatis mengikuti catatan consent dan site marking; butir manual dicentang petugas.
    Butir bersumber dari isian Langkah 9 dokumen v2.3 (puasa, obat, konsul anestesi, darah,
    persetujuan, penandaan lokasi); tidak ada butir klinis lain yang ditambahkan.
    """
    consent = {c.jenis: c for c in jadwal.consent.all()}
    manual = jadwal.daftar_periksa or {}

    def otomatis(kode, label, terpenuhi):
        return {'kode': kode, 'label': label, 'otomatis': True, 'terpenuhi': terpenuhi}

    def centang(kode, label, tiket=None):
        baris = {'kode': kode, 'label': label, 'otomatis': False, 'terpenuhi': bool(manual.get(kode))}
        if tiket is not None and tiket.status == 'DITOLAK':
            baris['ditolak'] = tiket.jawaban
        return baris

    butir = [otomatis('CONSENT_BEDAH', 'Informed consent bedah ditandatangani dengan saksi',
                      'BEDAH' in consent and not consent['BEDAH'].penolakan)]
    if jadwal.anestesi != 'LOKAL':
        butir.append(otomatis('CONSENT_ANESTESI', 'Informed consent anestesi ditandatangani dengan saksi',
                              'ANESTESI' in consent and not consent['ANESTESI'].penolakan))
    if jadwal.sisi:
        butir.append(otomatis('SITE_MARKING', 'Site marking lokasi operasi sudah dilakukan',
                              jadwal.site_marking_at is not None))
    asesmen = AsesmenPraBedah.objects.filter(jadwal=jadwal).first() if jadwal.pk else None
    butir.append(otomatis('ASESMEN_PRA_BEDAH', 'Asesmen pra-bedah ditandatangani DPJP',
                          asesmen is not None and asesmen.dpjp_at is not None))
    butir.append(centang('PUASA_DIPENUHI', 'Puasa sesuai instruksi'))
    butir.append(centang('HASIL_PRAOP', 'Hasil penunjang pra-operasi tersedia'))
    butir.append(centang('AKSES_IV', 'Akses IV terpasang'))
    butir.append(centang('PROTESA_DILEPAS', 'Pelepasan protesa/perhiasan'))
    if jadwal.obat_dihentikan:
        butir.append(centang('OBAT_DIHENTIKAN', 'Obat rutin dihentikan sesuai instruksi'))
    if jadwal.anestesi != 'LOKAL':
        butir.append(centang('KONSUL_ANESTESI', 'Konsul pra-anestesi selesai',
                              getattr(jadwal, 'konsul_anestesi', None)))
    if jadwal.kebutuhan_darah != 'TIDAK_ADA':
        butir.append(centang('DARAH_SIAP', 'Darah sudah siap dari unit transfusi',
                              getattr(jadwal, 'permintaan_darah', None)))
    return butir


@transaction.atomic
def simpan_daftar_periksa(jadwal, user, nilai):
    """Simpan butir manual; butir otomatis atau tidak dikenal ditolak."""
    _boleh_menulis(user, jadwal)
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=jadwal.pk)
    _boleh_diubah(jadwal)
    manual = {b['kode'] for b in butir_daftar_periksa(jadwal) if not b['otomatis']}
    tidak_sah = set(nilai) - manual
    if tidak_sah:
        raise _galat('Butir tidak dikenal atau diisi otomatis: ' + ', '.join(sorted(tidak_sah)) + '.')
    tersimpan = dict(jadwal.daftar_periksa or {})
    tersimpan.update({kode: bool(isi) for kode, isi in nilai.items()})
    jadwal.daftar_periksa = tersimpan
    jadwal.save(update_fields=['daftar_periksa', 'updated_at'])
    return jadwal


@transaction.atomic
def finalkan_daftar_periksa(jadwal, user):
    """Kunci daftar periksa bila semua butir wajib terpenuhi; hanya DPJP."""
    from .poli_rbac import DPJP, resolve_role

    if resolve_role(user, jadwal.kunjungan) != DPJP:
        raise PermissionDenied('Hanya DPJP episode yang dapat memfinalkan daftar periksa.')
    jadwal = JadwalOperasi.objects.select_for_update().get(pk=jadwal.pk)
    _boleh_diubah(jadwal)
    kurang = [b['label'] for b in butir_daftar_periksa(jadwal) if not b['terpenuhi']]
    if kurang:
        raise _galat('Daftar periksa belum lengkap: ' + '; '.join(kurang) + '.')
    jadwal.daftar_periksa_final_at = timezone.now()
    jadwal.daftar_periksa_final_oleh = user
    jadwal.save(update_fields=['daftar_periksa_final_at', 'daftar_periksa_final_oleh', 'updated_at'])
    AuditLog.objects.create(user=user, aksi='UPDATE', model_name='JadwalOperasi',
                            object_repr=f'Jadwal operasi #{jadwal.pk}', detail='Daftar periksa final')
    return jadwal


KODE_CHECKLIST_SURAT = ('CONSENT_BEDAH', 'ASESMEN_PRA_BEDAH', 'HASIL_PRAOP', 'PUASA_DIPENUHI',
                        'AKSES_IV', 'DARAH_SIAP', 'PROTESA_DILEPAS')


def checklist_surat(jadwal):
    """Tujuh butir checklist surat pengantar (DOC-BED-02), diambil dari daftar periksa yang sama dengan IBS."""
    butir = {b['kode']: b for b in butir_daftar_periksa(jadwal)}
    return [butir[k] for k in KODE_CHECKLIST_SURAT if k in butir]
