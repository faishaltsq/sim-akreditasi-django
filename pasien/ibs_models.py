"""Penjadwalan operasi Instalasi Bedah Sentral (IBS) dari Poli Spesialis Bedah.

Satu jadwal aktif per kunjungan (kendala basis data). Tiket konsul pra-anestesi dan permintaan
darah adalah catatan turunan jadwal; keduanya dibatalkan bersama jadwal. Data pasien tidak
disalin ke sini: identitas selalu dibaca lewat ``kunjungan``.
"""
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

URGENSI_CHOICES = [('ELEKTIF', 'Elektif'), ('CITO', 'Cito (Emergensi)')]
JENIS_OK_CHOICES = [('BERSIH', 'OK Bersih / Non-Infeksius'), ('INFEKSIUS', 'OK Infeksius')]
SISI_CHOICES = [('KANAN', 'Kanan'), ('KIRI', 'Kiri'), ('BILATERAL', 'Bilateral')]
ANESTESI_CHOICES = [
    ('LOKAL', 'Lokal'), ('REGIONAL', 'Regional (Spinal/Epidural)'),
    ('GA', 'General Anestesi (GA)'), ('SEDASI', 'Sedasi'),
]
DARAH_CHOICES = [
    ('TIDAK_ADA', 'Tidak Ada'), ('PRC', 'Siapkan / Crossmatch: PRC'),
    ('WB', 'Siapkan / Crossmatch: WB'), ('TC', 'Siapkan / Crossmatch: TC'),
]
STATUS_JADWAL_CHOICES = [
    ('TERJADWAL', 'Terjadwal'), ('SELESAI', 'Selesai'), ('BATAL', 'Dibatalkan'),
]
STATUS_AKTIF = ('TERJADWAL',)
STATUS_TIKET_CHOICES = [
    ('MENUNGGU', 'Menunggu'), ('DIPROSES', 'Diproses'), ('SELESAI', 'Selesai'),
    ('BATAL', 'Dibatalkan'),
]


class JadwalOperasi(models.Model):
    kunjungan = models.ForeignKey('pasien.KunjunganPasien', on_delete=models.PROTECT,
                                  related_name='jadwal_operasi')
    urgensi = models.CharField(max_length=8, choices=URGENSI_CHOICES)
    jenis_ok = models.CharField('Jenis kamar operasi', max_length=10, choices=JENIS_OK_CHOICES)
    ruang_ok = models.CharField('Ruang OK', max_length=30, blank=True)
    tindakan_icd9 = models.ForeignKey('klinis.MasterIcd9', null=True, blank=True,
                                      on_delete=models.PROTECT, related_name='+')
    tindakan_nama = models.CharField('Nama rencana tindakan operasi', max_length=300)
    sisi = models.CharField(max_length=10, choices=SISI_CHOICES, blank=True)
    lokasi_anatomi = models.CharField('Lokasi anatomi', max_length=300, blank=True)
    tanggal_operasi = models.DateField()
    jam_mulai = models.TimeField()
    durasi_menit = models.PositiveIntegerField('Perkiraan durasi (menit)',
                                               validators=[MinValueValidator(1)])
    anestesi = models.CharField(max_length=10, choices=ANESTESI_CHOICES)
    kebutuhan_darah = models.CharField(max_length=10, choices=DARAH_CHOICES, default='TIDAK_ADA')
    darah_kolf = models.PositiveIntegerField('Jumlah kolf', null=True, blank=True)
    puasa_padat_jam = models.CharField('Mulai puasa makan padat', max_length=40, blank=True)
    puasa_cair_jam = models.CharField('Mulai puasa cairan jernih', max_length=40, blank=True)
    profilaksis_antibiotik = models.CharField(max_length=300, blank=True)
    obat_dihentikan = models.TextField('Obat rutin yang dihentikan', blank=True)
    obat_dilanjutkan = models.TextField('Obat rutin yang dilanjutkan', blank=True)
    status = models.CharField(max_length=10, choices=STATUS_JADWAL_CHOICES, default='TERJADWAL')
    alasan_batal = models.CharField(max_length=300, blank=True)
    # Site marking (SKP 4) dan daftar periksa pra-bedah (Task 4.2).
    site_marking_at = models.DateTimeField(null=True, blank=True)
    site_marking_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                          on_delete=models.SET_NULL, related_name='+')
    site_marking_catatan = models.CharField(max_length=300, blank=True)
    daftar_periksa = models.JSONField(default=dict, blank=True)
    daftar_periksa_final_at = models.DateTimeField(null=True, blank=True)
    daftar_periksa_final_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                                  on_delete=models.SET_NULL, related_name='+')
    dibuat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                                    on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['tanggal_operasi', 'jam_mulai', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['kunjungan'], condition=Q(status='TERJADWAL'),
                                    name='unik_jadwal_operasi_aktif_per_kunjungan'),
            models.CheckConstraint(condition=Q(durasi_menit__gt=0), name='jadwal_operasi_durasi_positif'),
        ]

    def __str__(self):
        return f'{self.tindakan_nama} ({self.tanggal_operasi:%d/%m/%Y} {self.jam_mulai:%H:%M})'


class KonsulPraAnestesi(models.Model):
    """Tiket konsul untuk Sp.An; dibuat otomatis bila anestesi bukan lokal."""
    jadwal = models.OneToOneField(JadwalOperasi, on_delete=models.CASCADE, related_name='konsul_anestesi')
    status = models.CharField(max_length=10, choices=STATUS_TIKET_CHOICES, default='MENUNGGU')
    created_at = models.DateTimeField(auto_now_add=True)


class PermintaanDarah(models.Model):
    """Permintaan ke Unit Transfusi Darah; dibuat otomatis bila ada kebutuhan darah."""
    jadwal = models.OneToOneField(JadwalOperasi, on_delete=models.CASCADE, related_name='permintaan_darah')
    jenis = models.CharField(max_length=3, choices=DARAH_CHOICES[1:])
    jumlah_kolf = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=STATUS_TIKET_CHOICES, default='MENUNGGU')
    created_at = models.DateTimeField(auto_now_add=True)


class ConsentOperasi(models.Model):
    """Persetujuan tindakan bedah atau anestesi untuk satu jadwal, dengan saksi.

    Satu baris per jadwal dan jenis; mencatat ulang memperbarui baris yang sama sampai daftar
    periksa final. ``penolakan`` mencatat penolakan tindakan dan tidak memenuhi daftar periksa.
    """
    JENIS_CHOICES = [('BEDAH', 'Tindakan Bedah'), ('ANESTESI', 'Anestesi')]

    jadwal = models.ForeignKey(JadwalOperasi, on_delete=models.CASCADE, related_name='consent')
    jenis = models.CharField(max_length=8, choices=JENIS_CHOICES)
    penandatangan_nama = models.CharField('Pasien / wali yang menandatangani', max_length=150)
    hubungan = models.CharField('Hubungan dengan pasien', max_length=20)
    pemberi_info = models.CharField('Dokter pemberi informasi', max_length=150, blank=True)
    saksi_nama = models.CharField('Saksi', max_length=150)
    penolakan = models.BooleanField(default=False)
    dicatat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                                     on_delete=models.SET_NULL, related_name='+')
    signed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['jadwal', 'jenis'],
                                               name='unik_consent_operasi_per_jenis')]
