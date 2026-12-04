from django.db import migrations


TABEL_TERLINDUNGI = ('JalurKlinis', 'SubKriteria', 'AuditKepatuhanCP', 'AuditJawaban')


def protect_tables(apps, schema_editor):
    """Kunci empat tabel audit clinical pathway dari PostgREST.

    ``AuditKepatuhanCP`` memuat no. RM dan DPJP, ``AuditJawaban`` memuat
    penilaian per butir; keduanya hanya boleh dibaca lewat aplikasi Django.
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
        ('akreditasi', '0064_cp_audit'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
