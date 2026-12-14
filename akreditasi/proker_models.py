"""Model Program Kerja Unit (PMKP): penugasan peran per unit."""
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class PenugasanPMKP(models.Model):
    PERAN_CHOICES = [
        ('PJ_PMKP_UNIT', 'PJ PMKP Unit'),
        ('PENGUMPUL_DATA', 'Pengumpul Data'),
        ('VALIDATOR_DATA', 'Validator Data'),
    ]

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='penugasan_pmkp', verbose_name='Pengguna',
    )
    unit = models.ForeignKey(
        'akreditasi.UnitKerja', on_delete=models.CASCADE, related_name='penugasan_pmkp',
        verbose_name='Unit Kerja',
    )
    peran = models.CharField('Peran PMKP', max_length=20, choices=PERAN_CHOICES)
    aktif = models.BooleanField('Aktif', default=True)
    mulai = models.DateField('Mulai', default=timezone.localdate)
    selesai = models.DateField('Selesai', null=True, blank=True)

    class Meta:
        verbose_name = 'Penugasan PMKP'
        verbose_name_plural = 'Penugasan PMKP'
        ordering = ['unit__code', 'peran', 'user__username']
        constraints = [
            models.UniqueConstraint(fields=['user', 'unit', 'peran'], name='uniq_penugasan_pmkp'),
        ]

    def __str__(self):
        return f'{self.user.username} - {self.get_peran_display()} - {self.unit.code}'
