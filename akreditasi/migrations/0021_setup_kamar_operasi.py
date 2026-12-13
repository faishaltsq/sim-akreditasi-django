from django.db import migrations


def run_setup(apps, schema_editor):
    from ._seed_tertunda import jalankan_setelah_migrate
    jalankan_setelah_migrate('setup_kamar_operasi')


def reverse_setup(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('akreditasi', '0020_setup_rekam_medis'),
    ]

    operations = [
        migrations.RunPython(run_setup, reverse_setup),
    ]
