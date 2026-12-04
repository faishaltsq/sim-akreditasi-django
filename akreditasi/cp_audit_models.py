"""Model audit kepatuhan clinical pathway (CP) dan variansi.

Memuat empat tabel: jalur klinis, sub kriteria, sampel audit kepatuhan, dan
jawaban butir per penilai. Tabel sampel dan jawaban memuat data pasien
sehingga dikunci dari PostgREST lewat migrasi RLS 0065.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from .cp_audit_scoring import hitung_los


KATEGORI_VARIANSI_CHOICES = [
    ('PASIEN', 'Kondisi atau komorbid pasien'),
    ('TENAGA', 'Tenaga klinis'),
    ('SISTEM', 'Sistem atau fasilitas RS'),
    ('ADMIN', 'Administratif atau penjamin'),
    ('LAIN', 'Lain-lain'),
]

NILAI_JAWABAN_CHOICES = [
    ('SESUAI', 'Sesuai'),
    ('TIDAK', 'Tidak sesuai'),
    ('NA', 'Tidak berlaku'),
]

KOMPONEN_CHOICES = [
    ('K1', 'K1'),
    ('K2', 'K2'),
    ('K3', 'K3'),
    ('K4', 'K4'),
]

STATUS_KELUAR_CHOICES = [
    ('PULANG', 'Pulang'),
    ('APS', 'Atas permintaan sendiri'),
    ('RUJUK', 'Rujuk'),
    ('MENINGGAL', 'Meninggal'),
]

STATUS_AUDIT_CHOICES = [
    ('DRAFT', 'Draf'),
    ('FINAL', 'Final'),
]


# ---------------------------------------------------------------------------
# 1. JalurKlinis - master jalur klinis (clinical pathway) per diagnosis
# ---------------------------------------------------------------------------

class JalurKlinis(models.Model):
    """Jalur klinis beserta target LOS dan tarif acuan."""

    kode = models.CharField(max_length=50, unique=True)
    nama = models.CharField(max_length=200)
    icd10_prefix = models.JSONField(default=list, blank=True)
    versi_cp = models.CharField(max_length=50, blank=True)
    target_los_hari = models.PositiveSmallIntegerField(null=True, blank=True)
    kode_tarif_acuan = models.CharField(max_length=50, blank=True)
    toleransi_biaya_persen = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('0')
    )
    target_sampel = models.PositiveSmallIntegerField(default=0)
    sumber_acuan = models.TextField(blank=True)
    ditinjau_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='jalur_klinis_ditinjau',
    )
    ditinjau_pada = models.DateField(null=True, blank=True)
    aktif = models.BooleanField(default=True)

    class Meta:
        ordering = ['kode']
        verbose_name = 'Jalur Klinis'
        verbose_name_plural = 'Jalur Klinis'

    def __str__(self):
        return f'{self.kode} {self.nama}'


# ---------------------------------------------------------------------------
# 2. SubKriteria - butir penilaian kepatuhan (generik atau per jalur)
# ---------------------------------------------------------------------------

class SubKriteria(models.Model):
    """Butir kepatuhan pada satu komponen; jalur kosong berarti generik."""

    komponen = models.CharField(max_length=10, choices=KOMPONEN_CHOICES)
    jalur = models.ForeignKey(
        JalurKlinis,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='sub_kriteria',
    )
    kode = models.CharField(max_length=50, unique=True)
    uraian = models.TextField()
    acuan = models.CharField(max_length=300, blank=True)
    urutan = models.PositiveSmallIntegerField(default=0)
    aktif = models.BooleanField(default=True)

    class Meta:
        ordering = ['komponen', 'urutan', 'kode']
        verbose_name = 'Sub Kriteria'
        verbose_name_plural = 'Sub Kriteria'

    def __str__(self):
        return f'{self.kode} {self.komponen}'


# ---------------------------------------------------------------------------
# 3. AuditKepatuhanCP - satu sampel audit per kunjungan
# ---------------------------------------------------------------------------

class AuditKepatuhanCP(models.Model):
    """Sampel audit kepatuhan CP; maksimal satu sampel per kunjungan."""

    kode_sampel = models.CharField(max_length=50, unique=True)
    kunjungan = models.ForeignKey(
        'pasien.KunjunganPasien',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_kepatuhan_cp',
    )
    no_rm = models.CharField(max_length=30, blank=True)
    jalur = models.ForeignKey(
        JalurKlinis, on_delete=models.PROTECT, related_name='sampel_audit'
    )
    ruang = models.CharField(max_length=100, blank=True)
    penjamin = models.CharField(max_length=100, blank=True)
    dpjp = models.CharField(max_length=150, blank=True)
    tanggal_masuk = models.DateField()
    tanggal_keluar = models.DateField(null=True, blank=True)
    status_keluar = models.CharField(
        max_length=20, choices=STATUS_KELUAR_CHOICES, blank=True, default='PULANG'
    )
    cp_digunakan = models.BooleanField(default=True)
    biaya_riil = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    kode_cbg = models.CharField(max_length=50, blank=True)
    tarif_acuan = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    kategori_variansi_los = models.CharField(
        max_length=20, choices=KATEGORI_VARIANSI_CHOICES, blank=True
    )
    penjelasan_los = models.TextField(blank=True)
    kategori_variansi_biaya = models.CharField(
        max_length=20, choices=KATEGORI_VARIANSI_CHOICES, blank=True
    )
    penjelasan_biaya = models.TextField(blank=True)
    catatan = models.TextField(blank=True)
    auditor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='audit_cp_sebagai_auditor',
    )
    auditor_kedua = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_cp_sebagai_auditor_kedua',
    )
    tanggal_audit = models.DateField()
    status = models.CharField(
        max_length=10, choices=STATUS_AUDIT_CHOICES, default='DRAFT'
    )
    finalisasi_pada = models.DateTimeField(null=True, blank=True)
    benih_sampel = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ['-tanggal_audit', 'kode_sampel']
        verbose_name = 'Audit Kepatuhan CP'
        verbose_name_plural = 'Audit Kepatuhan CP'
        constraints = [
            models.UniqueConstraint(
                fields=['kunjungan'],
                condition=Q(kunjungan__isnull=False),
                name='akreditasi_uniq_audit_cp_kunjungan',
            ),
        ]

    def __str__(self):
        return f'{self.kode_sampel} {self.jalur_id}'

    @property
    def los_hari(self):
        """LOS hari kalender, minimal 1 (``cp_audit_scoring.hitung_los``).

        ``None`` bila tanggal keluar belum diisi atau lebih awal dari tanggal
        masuk (data tidak valid ditolak saat finalisasi, bukan di tampilan).
        """
        if self.tanggal_masuk is None or self.tanggal_keluar is None:
            return None
        if self.tanggal_keluar < self.tanggal_masuk:
            return None
        return hitung_los(self.tanggal_masuk, self.tanggal_keluar)


# ---------------------------------------------------------------------------
# 4. AuditJawaban - nilai butir per sampel dan penilai (unikal)
# ---------------------------------------------------------------------------

class AuditJawaban(models.Model):
    """Jawaban satu butir sub kriteria oleh satu penilai."""

    sampel = models.ForeignKey(
        AuditKepatuhanCP, on_delete=models.CASCADE, related_name='jawaban'
    )
    sub_kriteria = models.ForeignKey(
        SubKriteria, on_delete=models.PROTECT, related_name='jawaban_audit'
    )
    penilai = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='jawaban_audit_cp',
    )
    nilai = models.CharField(max_length=10, choices=NILAI_JAWABAN_CHOICES)
    kategori_variansi = models.CharField(
        max_length=20, choices=KATEGORI_VARIANSI_CHOICES, blank=True
    )
    penjelasan = models.TextField(blank=True)

    class Meta:
        ordering = ['sampel', 'sub_kriteria']
        verbose_name = 'Jawaban Audit CP'
        verbose_name_plural = 'Jawaban Audit CP'
        constraints = [
            models.UniqueConstraint(
                fields=['sampel', 'sub_kriteria', 'penilai'],
                name='akreditasi_uniq_jawaban_cp_penilai',
            ),
        ]

    def __str__(self):
        return f'{self.sampel_id} {self.sub_kriteria_id} {self.penilai_id}'
