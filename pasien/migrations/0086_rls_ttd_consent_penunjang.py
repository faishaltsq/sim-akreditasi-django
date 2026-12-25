from django.db import migrations

TABEL = ('TandaTanganConsentPenunjang',)


def protect_tables(apps, schema_editor):
    """Kunci tabel tanda tangan consent penunjang dari PostgREST (pola 0080)."""
    if schema_editor.connection.vendor != 'postgresql':
        return
    for name in TABEL:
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
        ('pasien', '0085_ttd_consent_penunjang'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
