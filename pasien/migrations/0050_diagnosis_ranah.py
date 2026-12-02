from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pasien', '0049_stempel_unit_poli_jantung'),
    ]

    operations = [
        migrations.AddField(
            model_name='diagnosiskunjungan',
            name='ranah',
            field=models.CharField(
                choices=[('MEDIS', 'Medis'), ('KEPERAWATAN', 'Keperawatan'),
                         ('GIZI', 'Gizi'), ('FARMASI', 'Farmasi')],
                default='MEDIS',
                max_length=12,
            ),
        ),
    ]
