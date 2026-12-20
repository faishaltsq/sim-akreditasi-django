"""Pindahkan kunjungan RAJAL aktif yang tertahan di unit loket ke unit poli tujuannya.

Sebelum perbaikan 2026-12-20, ``kunjungan_baru`` menstempel unit petugas
pendaftar walaupun Poli Tujuan sudah dipilih, sehingga kunjungan tidak pernah
muncul di antrean poli. Perintah ini memperbaiki data yang terlanjur tersimpan.
Bawaan hanya melapor; ``--terapkan`` baru menulis. Aman diulang.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from akreditasi.layanan_unit import ADMISSION_DESK_CODES, unit_poli_tujuan
from pasien.models import KunjunganPasien

#: Status antrean poli (sama dengan ``rajal_dashboard``).
STATUS_ANTREAN_RAJAL = ('DAFTAR', 'ASESMEN')

#: Label pilihan lama yang sudah diganti di ``POLIKLINIK_CHOICES`` tetapi masih
#: tersimpan di kunjungan lama (migrasi 0064 mengganti label Poli Bedah).
LABEL_LAMA = {
    'Poli Bedah Umum': 'POLI_BEDAH',
}


class Command(BaseCommand):
    help = ('Stempel ulang kunjungan RAJAL aktif yang masih ber-unit loket pendaftaran '
            'ke unit poli tujuannya. Bawaan dry-run; pakai --terapkan untuk menulis.')

    def add_arguments(self, parser):
        parser.add_argument('--terapkan', action='store_true',
                            help='Tulis perubahan (tanpa ini hanya laporan).')

    def handle(self, *args, **options):
        terapkan = options['terapkan']
        kandidat = (KunjunganPasien.objects
                    .filter(jenis_kunjungan='RAJAL', status__in=STATUS_ANTREAN_RAJAL,
                            unit_kerja__code__in=ADMISSION_DESK_CODES)
                    .select_related('unit_kerja').order_by('pk'))

        rencana = []
        for k in kandidat:
            poliklinik = LABEL_LAMA.get(k.poliklinik, k.poliklinik)
            unit = unit_poli_tujuan(poliklinik)
            if unit is None:
                self.stdout.write(f'- lewati id={k.pk}: poliklinik {k.poliklinik!r} tanpa unit poli')
                continue
            rencana.append((k, unit))
            self.stdout.write(f'- id={k.pk} {k.poliklinik!r}: {k.unit_kerja.code} -> {unit.code}')

        if not terapkan:
            self.stdout.write(f'Dry-run: {len(rencana)} kunjungan akan dipindahkan. '
                              'Ulangi dengan --terapkan untuk menulis.')
            return

        with transaction.atomic():
            for k, unit in rencana:
                KunjunganPasien.objects.filter(pk=k.pk).update(unit_kerja=unit)
        from akreditasi.kontrol_data import invalidate_snapshot_cache
        invalidate_snapshot_cache()
        self.stdout.write(self.style.SUCCESS(f'{len(rencana)} kunjungan dipindahkan ke unit poli.'))
