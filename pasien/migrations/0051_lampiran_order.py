from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('pasien', '0050_diagnosis_ranah'),
    ]

    operations = [
        migrations.AddField(
            model_name='lampiranasesmen',
            name='order',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='lampiran', to='pasien.orderpenunjang',
                                    verbose_name='Order Penunjang'),
        ),
    ]
