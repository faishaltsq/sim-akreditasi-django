from django.db import migrations


# Konvensi: nama model; tabel through M2M ditulis 'Model.field'.
TABEL_TERLINDUNGI = (
    'TargetIndikator', 'ProgramIndikator', 'CapaianTahunanManual',
)


def _tabel_model(apps, entri):
    """Kembalikan nama tabel untuk 'Model' atau tabel through 'Model.field'."""
    nama, _, field = entri.partition('.')
    model = apps.get_model('akreditasi', nama)
    if field:
        return model._meta.get_field(field).remote_field.through._meta.db_table
    return model._meta.db_table


def protect_tables(apps, schema_editor):
    """Kunci tabel target, indikator program, dan capaian manual dari PostgREST.
    """
    if schema_editor.connection.vendor != 'postgresql':
        return
    for entri in TABEL_TERLINDUNGI:
        table = schema_editor.quote_name(_tabel_model(apps, entri))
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
        ('akreditasi', '0079_proker_indikator'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
