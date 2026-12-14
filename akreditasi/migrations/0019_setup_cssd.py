from django.db import migrations


def run_setup(apps, schema_editor):
    from ._seed_tertunda import jalankan_setelah_migrate
    jalankan_setelah_migrate('setup_cssd')


def reverse_setup(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('akreditasi', '0018_setup_kmkp'),
    ]

    operations = [
        migrations.RunPython(run_setup, reverse_setup),
    ]
