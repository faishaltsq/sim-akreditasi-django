from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('pasien', '0051_lampiran_order'),
    ]

    operations = [
        migrations.AddField(
            model_name='orderpenunjang',
            name='critical_ack_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Jam Diakui DPJP'),
        ),
        migrations.AddField(
            model_name='orderpenunjang',
            name='critical_ack_by',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='DPJP Pengakui'),
        ),
    ]
