"""Isi unit kerja kunjungan rawat jalan jantung yang masih aktif dan tanpa unit."""
from django.db import migrations

from akreditasi.layanan_unit import normalize_label


def stempel_unit_poli_jantung(apps, schema_editor):
    UnitKerja = apps.get_model('akreditasi', 'UnitKerja')
    KunjunganPasien = apps.get_model('pasien', 'KunjunganPasien')
    unit = UnitKerja.objects.filter(code='POLI-JANTUNG', is_active=True).first()
    if unit is None:
        return
    nama_jantung = {
        normalize_label(nilai) for nilai in
        ('POLI_JANTUNG', 'Poli Jantung & Pembuluh Darah', unit.code, unit.name)
    }
    kandidat = KunjunganPasien.objects.filter(
        jenis_kunjungan='RAJAL', status__in=['DAFTAR', 'ASESMEN'],
        unit_kerja__isnull=True, bed__isnull=True,
    ).values_list('pk', 'poliklinik')
    pks = [pk for pk, nama in kandidat if normalize_label(nama) in nama_jantung]
    KunjunganPasien.objects.filter(pk__in=pks).update(unit_kerja_id=unit.pk)


class Migration(migrations.Migration):

    dependencies = [
        ('pasien', '0048_label_triage_tanpa_em_dash'),
        ('akreditasi', '0062_insidenkeselamatan_kunjungan'),
    ]

    operations = [
        migrations.RunPython(stempel_unit_poli_jantung, migrations.RunPython.noop),
    ]
