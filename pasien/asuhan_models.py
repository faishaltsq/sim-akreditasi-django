"""Asuhan terstruktur per profesi (PPA) pada satu kunjungan; satu baris satu masalah."""
from django.contrib.auth.models import User
from django.db import models

PROFESI_ASUHAN = (
    ('PERAWAT', 'Perawat'), ('GIZI', 'Gizi'), ('FARMASI', 'Farmasi'),
    ('FISIOTERAPI', 'Fisioterapi'), ('PSIKOLOGI', 'Psikologi'), ('ROHANI', 'Rohaniawan'),
)
STATUS_ASUHAN = (
    ('AKTIF', 'Aktif'), ('BARU', 'Baru'), ('TERATASI', 'Teratasi'), ('BERISIKO', 'Berisiko'),
)
SUMBER_ASUHAN = (('MANUAL', 'Manual'), ('MASTER', 'Master'), ('AI', 'Bantuan AI'))


class AsuhanPpa(models.Model):
    """Ditulis lewat ``pasien.services.asuhan_ppa``; ditarik dengan ``active=False``."""

    kunjungan = models.ForeignKey(
        'pasien.KunjunganPasien', on_delete=models.PROTECT, related_name='asuhan_ppa')
    profesi = models.CharField(max_length=12, choices=PROFESI_ASUHAN)
    kode = models.CharField(max_length=20, blank=True)
    nama = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=STATUS_ASUHAN, default='AKTIF')
    isi = models.JSONField(default=dict, blank=True)
    sumber = models.CharField(max_length=6, choices=SUMBER_ASUHAN, default='MANUAL')
    disetujui_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    dicatat_oleh = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    dicatat_at = models.DateTimeField(auto_now_add=True)
    diubah_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    diubah_at = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['pk']
        verbose_name = 'Asuhan PPA'
        verbose_name_plural = 'Asuhan PPA'

    def __str__(self):
        return f'{self.profesi}: {self.nama}'
