from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('pasien', '0052_order_kritis_diakui'),
    ]

    operations = [
        migrations.CreateModel(
            name='AlokasiTagihan',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('jenis', models.CharField(choices=[('INSENTIF_PELAKSANA', 'Insentif pelaksana'), ('SEWA_ALAT', 'Sewa alat')], max_length=20, verbose_name='Jenis')),
                ('nominal', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='Nominal (Rp)')),
                ('status', models.CharField(choices=[('AKTIF', 'Aktif'), ('BATAL', 'Dibatalkan')], default='AKTIF', max_length=6, verbose_name='Status')),
                ('dibuat_pada', models.DateTimeField(auto_now_add=True)),
                ('dibatalkan_pada', models.DateTimeField(blank=True, null=True)),
                ('billing_item', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='alokasi', to='pasien.billingitem')),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='alokasi', to='pasien.orderpenunjang')),
                ('penerima', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Alokasi Tagihan',
                'ordering': ['pk'],
            },
        ),
    ]
