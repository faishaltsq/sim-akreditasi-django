"""Kerangka tarif INA-CBG untuk estimasi biaya bayangan (shadow billing).

Tidak ada data tarif bawaan: paket dan aturan hanya masuk lewat impor Excel dari rumah sakit
(``manage.py impor_paket_cbg``) atau admin.
"""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


def normalisasi_kode(kode) -> str:
    """Huruf besar, tanpa spasi dan titik: ``k35.8`` menjadi ``K358``."""
    return ''.join(str(kode or '').split()).replace('.', '').upper()


class PaketInaCbg(models.Model):
    kode = models.CharField(max_length=20)
    deskripsi = models.CharField(max_length=300)
    tarif = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0)])
    kelas = models.CharField(max_length=10, blank=True)
    regional = models.CharField(max_length=20, blank=True)
    versi_tarif = models.CharField(max_length=40)
    berlaku_dari = models.DateField()
    berlaku_sampai = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = 'Paket INA-CBG'
        verbose_name_plural = 'Paket INA-CBG'
        ordering = ['kode', 'versi_tarif']
        constraints = [
            models.UniqueConstraint(
                fields=['kode', 'kelas', 'regional', 'versi_tarif'], name='uniq_paket_inacbg',
            ),
        ]

    def __str__(self):
        return f'{self.kode} ({self.versi_tarif})'


class AturanPemetaanCbg(models.Model):
    icd10_awalan = models.CharField(max_length=10)
    icd9_awalan = models.CharField(max_length=10, blank=True)
    paket = models.ForeignKey(PaketInaCbg, on_delete=models.CASCADE, related_name='aturan')
    prioritas = models.PositiveSmallIntegerField(default=100, validators=[MaxValueValidator(32767)])

    class Meta:
        verbose_name = 'Aturan Pemetaan CBG'
        verbose_name_plural = 'Aturan Pemetaan CBG'
        ordering = ['icd10_awalan', 'icd9_awalan', 'prioritas']
        constraints = [
            models.UniqueConstraint(
                fields=['icd10_awalan', 'icd9_awalan', 'paket'], name='uniq_aturan_pemetaan_cbg',
            ),
        ]

    def clean(self):
        self.icd10_awalan = normalisasi_kode(self.icd10_awalan)
        self.icd9_awalan = normalisasi_kode(self.icd9_awalan)
        super().clean()

    def save(self, *args, **kwargs):
        self.icd10_awalan = normalisasi_kode(self.icd10_awalan)
        self.icd9_awalan = normalisasi_kode(self.icd9_awalan)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.icd10_awalan}+{self.icd9_awalan or "*"} -> {self.paket_id}'
