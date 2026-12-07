from django.db import migrations


def protect_tables(apps, schema_editor):
    """Kunci tiga tabel IBS baru dari PostgREST (pola 0032 dan 0056).

    ``JadwalOperasi`` memuat rencana tindakan, anestesi, dan kebutuhan darah pasien; ketiganya
    hanya boleh dibaca lewat aplikasi Django.
    """
    if schema_editor.connection.vendor != 'postgresql':
        return
    for name in ('JadwalOperasi', 'KonsulPraAnestesi', 'PermintaanDarah'):
        table = schema_editor.quote_name(apps.get_model('pasien', name)._meta.db_table)
        schema_editor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        schema_editor.execute(f'REVOKE ALL ON TABLE {table} FROM PUBLIC')
        for role in ('anon', 'authenticated'):
            with schema_editor.connection.cursor() as cursor:
                cursor.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', [role])
                present = cursor.fetchone()
            if present:
                schema_editor.execute(f'REVOKE ALL ON TABLE {table} FROM {schema_editor.quote_name(role)}')


class Migration(migrations.Migration):

    dependencies = [
        ('pasien', '0058_jadwal_operasi'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
