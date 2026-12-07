from django.db import migrations

TABEL = ('TindakanPoliMaster', 'TindakanPoliIcd9', 'TindakanPoliBmhp', 'StokDepo',
         'TindakanBedahPoli', 'PemakaianBmhp', 'MutasiStok')


def protect_tables(apps, schema_editor):
    """Kunci tabel tindakan poli bedah dari PostgREST (pola 0032, 0056, 0059, 0061).

    ``TindakanBedahPoli`` dan ``PemakaianBmhp`` memuat tindakan pasien; master dan stok ikut
    dikunci karena tidak pernah dibaca langsung oleh klien.
    """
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
        ('pasien', '0062_tindakan_poli_bedah'),
    ]

    operations = [
        migrations.RunPython(protect_tables, migrations.RunPython.noop),
    ]
