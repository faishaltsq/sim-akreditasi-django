"""Muat Master Tindakan Poliklinik Bedah dan komponen BMHP dari tabel dokumen v2.3 (aman diulang)."""
from django.core.management.base import BaseCommand

from pasien.services import tindakan_poli_seed


class Command(BaseCommand):
    help = ('Muat delapan master tindakan poli bedah, kode ICD-9-CM yang cocok dengan master sistem, '
            'dan komponen BMHP. Kode yang tidak ada di master dilewati dan dilaporkan. '
            'Tidak ada tarif atau jumlah standar yang diisi.')

    def handle(self, *args, **options):
        hasil = tindakan_poli_seed.seed()
        self.stdout.write(f'Master tindakan: {hasil["master"]}; komponen BMHP: {hasil["bmhp"]}.')
        if not hasil['dilewati']:
            self.stdout.write('Semua kode ICD-9-CM acuan cocok dengan master sistem.')
            return
        self.stdout.write('Kode ICD-9-CM acuan yang tidak ada di master sistem (dilewati, perlu dikoreksi koder):')
        for item in hasil['dilewati']:
            self.stdout.write(f'- {item["nama"]}: {", ".join(item["icd9"])}')
