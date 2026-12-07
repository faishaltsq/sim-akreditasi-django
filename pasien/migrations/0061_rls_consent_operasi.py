from django.db import migrations


def protect_tables(apps, schema_editor):
    """Kunci ``ConsentOperasi`` dari PostgREST (pola 0032, 0056, 0059): memuat nama pasien/wali dan saksi."""
    if schema_editor.connection.vendor != 'postgresql':
        return
    table = schema_editor.quote_name(apps.get_model('pasien', 'ConsentOperasi')._meta.db_table)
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
        ('pasien', '0060_consent_operasi'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
