from django.db import migrations
from django.db.models import F


def isi_dilaporkan_at(apps, schema_editor):
    """Baris lama belum punya waktu lapor; pakai waktu baris dibuat (satu UPDATE)."""
    Insiden = apps.get_model('akreditasi', 'InsidenKeselamatan')
    Insiden.objects.update(dilaporkan_at=F('created_at'))


class Migration(migrations.Migration):
    # Dipisah dari migrasi skema: di PostgreSQL, ALTER TABLE atau CREATE INDEX dalam
    # transaksi yang sama dapat ditolak selama masih ada trigger event tertunda.

    dependencies = [
        ('akreditasi', '0081_proker_validasi_insiden'),
    ]

    operations = [
        migrations.RunPython(isi_dilaporkan_at, migrations.RunPython.noop),
    ]
