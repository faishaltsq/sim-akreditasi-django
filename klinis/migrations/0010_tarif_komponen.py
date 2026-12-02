from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):

    dependencies = [
        ('klinis', '0009_ep_rule_layanan'),
    ]

    operations = [
        migrations.AddField(
            model_name='tarifpenunjang',
            name='jasa_tindakan',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name='Jasa Tindakan (Rp)'),
        ),
        migrations.AddField(
            model_name='tarifpenunjang',
            name='biaya_alat',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name='Biaya Alat (Rp)'),
        ),
        migrations.AddConstraint(
            model_name='tarifpenunjang',
            constraint=models.CheckConstraint(
                condition=Q(jasa_tindakan__isnull=True, biaya_alat__isnull=True) | Q(
                    jasa_tindakan__isnull=False,
                    biaya_alat__isnull=False,
                    nominal=F('jasa_tindakan') + F('biaya_alat'),
                ),
                name='tarif_penunjang_komponen_sama_nominal',
            ),
        ),
    ]
