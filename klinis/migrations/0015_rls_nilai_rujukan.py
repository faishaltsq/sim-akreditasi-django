from django.db import migrations


def protect_tables(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    for name in ('NilaiRujukan',):
        table = schema_editor.quote_name(apps.get_model('klinis', name)._meta.db_table)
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
        ('klinis', '0014_nilai_rujukan_consent_item'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
