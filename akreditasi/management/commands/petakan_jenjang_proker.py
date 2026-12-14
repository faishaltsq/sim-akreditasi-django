from django.core.management.base import BaseCommand

from akreditasi.proker_services.struktur import (
    JENJANG_NAMA, terapkan_pemetaan, usulan_pemetaan,
)


class Command(BaseCommand):
    help = 'Memetakan unit kerja ke jenjang perencanaan program kerja (L1-L4).'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Tampilkan ringkasan tanpa menulis ke database.')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        usulan = usulan_pemetaan()
        hasil = terapkan_pemetaan(usulan, dry_run=dry_run)
        self.stdout.write('Simulasi (tidak menulis).' if dry_run else 'Pemetaan diterapkan.')
        for jenjang, nama in JENJANG_NAMA.items():
            jumlah = sum(1 for u in usulan if u['jenjang'] == jenjang)
            self.stdout.write(f'Jenjang {jenjang} ({nama}): {jumlah} unit')
        self.stdout.write(f"Diubah: {hasil['diubah']}")
        self.stdout.write(f"Dilewati (manual): {len(hasil['dilewati_manual'])}")
        self.stdout.write(f"Tidak terpetakan: {len(hasil['tidak_dipetakan'])}")
        for kode in hasil['tidak_dipetakan']:
            self.stdout.write(f'  - {kode}')
