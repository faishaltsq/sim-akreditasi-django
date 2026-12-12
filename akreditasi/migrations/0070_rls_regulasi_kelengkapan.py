from django.db import migrations


TABEL_TERLINDUNGI = ('TautanRegulasiEksternal', 'TautanKelengkapanUnit')


def protect_tables(apps, schema_editor):
    """Kunci dua tabel regulasi eksternal dan kelengkapan unit dari PostgREST.

    Hanya boleh dibaca dan ditulis lewat aplikasi Django.
    """
    if schema_editor.connection.vendor != 'postgresql':
        return
    for name in TABEL_TERLINDUNGI:
        table = schema_editor.quote_name(
            apps.get_model('akreditasi', name)._meta.db_table
        )
        schema_editor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        schema_editor.execute(f'REVOKE ALL ON TABLE {table} FROM PUBLIC')
        for role in ('anon', 'authenticated'):
            with schema_editor.connection.cursor() as cursor:
                cursor.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', [role])
                present = cursor.fetchone()
            if present:
                schema_editor.execute(
                    f'REVOKE ALL ON TABLE {table} FROM {schema_editor.quote_name(role)}'
                )


class Migration(migrations.Migration):

    dependencies = [
        ('akreditasi', '0069_regulasi_eksternal_kelengkapan'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
