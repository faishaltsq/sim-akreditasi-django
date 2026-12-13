"""Penjadwalan operasi Instalasi Bedah Sentral (IBS) dari Poli Spesialis Bedah.

Satu jadwal aktif per kunjungan (kendala basis data). Tiket konsul pra-anestesi dan permintaan
darah adalah catatan turunan jadwal; keduanya dibatalkan bersama jadwal. Data pasien tidak
disalin ke sini: identitas selalu dibaca lewat ``kunjungan``.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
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
    ('BATAL', 'Dibatalkan'), ('DITOLAK', 'Ditolak'),
]


# Pilihan formulir DOC-BED-01 (asesmen pra-bedah) dan DOC-BED-02 (surat pengantar operasi).
MALLAMPATI_CHOICES = [('I', 'I'), ('II', 'II'), ('III', 'III'), ('IV', 'IV')]
ASA_CHOICES = [
    ('I', 'ASA I (Sehat)'), ('II', 'ASA II (Penyakit sistemik ringan)'),
    ('III', 'ASA III (Penyakit sistemik berat)'), ('IV', 'ASA IV (Ancaman jiwa konstan)'),
]
CAPRINI_CHOICES = [('RENDAH', 'Rendah'), ('SEDANG', 'Sedang'), ('TINGGI', 'Tinggi')]
KESIMPULAN_PRABEDAH_CHOICES = [
    ('LAIK', 'Laik / Siap Operasi sesuai jadwal'),
    ('LAIK_CATATAN', 'Laik dengan catatan/persiapan khusus'),
    ('TUNDA', 'Tunda operasi untuk optimalisasi/konsultasi lanjutan'),
]
METS_CHOICES = [('LT4', '< 4 METs'), ('GTE4', '≥ 4 METs')]
KOMORBID_CHOICES = [
    ('HIPERTENSI', 'Hipertensi'), ('DM', 'Diabetes Melitus'), ('JANTUNG', 'Penyakit Jantung'),
    ('ASMA_PPOK', 'Asma/PPOK'), ('GINJAL_HEPAR', 'Gangguan Ginjal/Hepar'),
    ('KOAGULASI', 'Gangguan Koagulasi'), ('LAINNYA', 'Lainnya'),
]
KOMPLIKASI_ANESTESI_CHOICES = [
    ('TIDAK', 'Tidak'), ('MUAL_MUNTAH', 'Mual muntah'),
    ('SULIT_JALAN_NAPAS', 'Sulit jalan napas'), ('LAINNYA', 'Lainnya'),
]
KATEGORI_OPERASI_CHOICES = [('MAYOR', 'Mayor'), ('SEDANG', 'Sedang'), ('MINOR', 'Minor')]
GIGI_PALSU_CHOICES = [('TIDAK', 'Tidak'), ('YA_DILEPAS', 'Ya, dilepas')]
BUNYI_JANTUNG_CHOICES = [('NORMAL', 'Normal'), ('BISING', 'Bising')]
SUARA_NAPAS_CHOICES = [('VESIKULER', 'Vesikuler'), ('RONKI', 'Ronki'), ('WHEEZING', 'Wheezing')]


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
    # Surat pengantar operasi DOC-BED-02 (Task 2.5). Nomor kosong sampai surat diterbitkan.
    nomor_surat = models.CharField('Nomor surat pengantar operasi', max_length=30, blank=True, default='')
    kategori_operasi = models.CharField(max_length=6, choices=KATEGORI_OPERASI_CHOICES, blank=True)
    asisten_operator = models.CharField('Asisten operator', max_length=150, blank=True)
    dokter_anestesi = models.CharField('Dokter anestesi', max_length=150, blank=True)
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
            # Unik hanya bila terisi: baris lama dan jadwal tanpa surat tetap boleh kosong.
            models.UniqueConstraint(fields=['nomor_surat'], condition=~Q(nomor_surat=''),
                                    name='unik_nomor_surat_operasi'),
        ]

    def __str__(self):
        return f'{self.tindakan_nama} ({self.tanggal_operasi:%d/%m/%Y} {self.jam_mulai:%H:%M})'


def _gcs(maks):
    return dict(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(maks)])


class AsesmenPraBedah(models.Model):
    """Isian terstruktur DOC-BED-01 bagian B sampai D untuk satu jadwal operasi.

    Data puasa di sini adalah waktu asupan terakhir pasien dan centang manual "memenuhi syarat"
    (berbeda dari ``JadwalOperasi.puasa_*``, yang hanya teks instruksi dari form penjadwalan).
    Kategori Caprini hanya kategori, tanpa kalkulator skor. Nilai laboratorium berupa teks bebas
    agar sistem tidak mengarang rentang rujukan.
    """
    jadwal = models.OneToOneField(JadwalOperasi, on_delete=models.CASCADE,
                                  related_name='asesmen_pra_bedah')
    riwayat_operasi_ada = models.BooleanField('Pernah operasi/anestesi', null=True, blank=True)
    riwayat_operasi_jenis = models.CharField(max_length=200, blank=True)
    riwayat_operasi_tahun = models.CharField(max_length=20, blank=True)
    riwayat_komplikasi = models.CharField(max_length=20, choices=KOMPLIKASI_ANESTESI_CHOICES, blank=True)
    riwayat_komplikasi_lain = models.CharField(max_length=200, blank=True)
    komorbid = models.JSONField('Komorbid (daftar kode)', default=list, blank=True)
    komorbid_lain = models.CharField(max_length=200, blank=True)
    gcs_e = models.PositiveSmallIntegerField('GCS E', **_gcs(4))
    gcs_v = models.PositiveSmallIntegerField('GCS V', **_gcs(5))
    gcs_m = models.PositiveSmallIntegerField('GCS M', **_gcs(6))
    jalan_napas_paten = models.BooleanField(null=True, blank=True)
    mallampati = models.CharField(max_length=3, choices=MALLAMPATI_CHOICES, blank=True)
    gigi_palsu_perhiasan = models.CharField(max_length=12, choices=GIGI_PALSU_CHOICES, blank=True)
    bunyi_jantung = models.CharField(max_length=8, choices=BUNYI_JANTUNG_CHOICES, blank=True)
    suara_napas = models.CharField(max_length=10, choices=SUARA_NAPAS_CHOICES, blank=True)
    mets = models.CharField(max_length=4, choices=METS_CHOICES, blank=True)
    riwayat_perdarahan = models.BooleanField('Riwayat mudah memar/perdarahan', null=True, blank=True)
    caprini = models.CharField(max_length=6, choices=CAPRINI_CHOICES, blank=True)
    lab_hb = models.CharField(max_length=30, blank=True)
    lab_leukosit = models.CharField(max_length=30, blank=True)
    lab_trombosit = models.CharField(max_length=30, blank=True)
    lab_gds = models.CharField(max_length=30, blank=True)
    lab_pt_aptt_inr = models.CharField(max_length=60, blank=True)
    lab_ur_cr = models.CharField(max_length=60, blank=True)
    lab_penunjang_teks = models.CharField('EKG/Ro/USG dan penunjang lain', max_length=300, blank=True)
    asa = models.CharField(max_length=3, choices=ASA_CHOICES, blank=True)
    kesimpulan = models.CharField(max_length=14, choices=KESIMPULAN_PRABEDAH_CHOICES, blank=True)
    rencana_persiapan = models.TextField(blank=True)
    puasa_padat_terakhir = models.DateTimeField('Waktu makan padat terakhir', null=True, blank=True)
    puasa_cair_terakhir = models.DateTimeField('Waktu cairan bening terakhir', null=True, blank=True)
    puasa_memenuhi = models.BooleanField('Memenuhi syarat puasa', null=True, blank=True)
    pengkaji = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name='+')
    pengkaji_at = models.DateTimeField(null=True, blank=True)
    dpjp = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                             on_delete=models.SET_NULL, related_name='+')
    dpjp_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Asesmen pra-bedah jadwal #{self.jadwal_id}'


class KonsulPraAnestesi(models.Model):
    """Tiket konsul untuk Sp.An; dibuat otomatis bila anestesi bukan lokal."""
    jadwal = models.OneToOneField(JadwalOperasi, on_delete=models.CASCADE, related_name='konsul_anestesi')
    status = models.CharField(max_length=10, choices=STATUS_TIKET_CHOICES, default='MENUNGGU')
    diproses_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name='+')
    diproses_at = models.DateTimeField(null=True, blank=True)
    jawaban = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PermintaanDarah(models.Model):
    """Permintaan ke Unit Transfusi Darah; dibuat otomatis bila ada kebutuhan darah."""
    jadwal = models.OneToOneField(JadwalOperasi, on_delete=models.CASCADE, related_name='permintaan_darah')
    jenis = models.CharField(max_length=3, choices=DARAH_CHOICES[1:])
    jumlah_kolf = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=STATUS_TIKET_CHOICES, default='MENUNGGU')
    diproses_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name='+')
    diproses_at = models.DateTimeField(null=True, blank=True)
    jawaban = models.CharField(max_length=300, blank=True)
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


class TandaTanganConsent(models.Model):
    """Tanda tangan kanvas pada consent operasi; byte PNG disimpan di baris (tabel ber-RLS).

    Satu baris per consent dan penanda. Paling banyak satu tanda tangan PASIEN atau WALI per
    consent (dijaga ``UniqueConstraint`` bersyarat), ditambah satu SAKSI.
    """
    PENANDA_CHOICES = [('PASIEN', 'Pasien'), ('WALI', 'Wali'), ('SAKSI', 'Saksi')]

    consent = models.ForeignKey(ConsentOperasi, on_delete=models.CASCADE, related_name='ttd')
    penanda = models.CharField(max_length=10, choices=PENANDA_CHOICES)
    gambar = models.BinaryField(editable=False)
    sha256 = models.CharField(max_length=64)
    ukuran = models.PositiveIntegerField()
    dicatat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                                     on_delete=models.SET_NULL, related_name='+')
    dicatat_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['consent', 'penanda'], name='unik_ttd_consent_per_penanda'),
            models.UniqueConstraint(fields=['consent'], condition=models.Q(penanda__in=['PASIEN', 'WALI']),
                                    name='unik_ttd_consent_pasien_atau_wali'),
        ]
