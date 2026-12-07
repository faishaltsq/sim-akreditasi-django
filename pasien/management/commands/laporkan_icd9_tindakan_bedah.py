"""Laporkan kode ICD-9-CM acuan master tindakan poli bedah yang tidak ada di master sistem."""
from django.core.management.base import BaseCommand

from pasien.services.tindakan_poli_seed import kode_icd9_tidak_cocok


class Command(BaseCommand):
    help = 'Daftar kode ICD-9-CM acuan tindakan poli bedah yang tidak ditemukan di master ICD-9-CM. Tidak mengubah data.'

    def handle(self, *args, **options):
        hasil = kode_icd9_tidak_cocok()
        if not hasil:
            self.stdout.write('Semua kode ICD-9-CM acuan cocok dengan master sistem.')
            return
        self.stdout.write('Kode ICD-9-CM acuan yang tidak ditemukan di master sistem:')
        for item in hasil:
            self.stdout.write(f'- {item["nama"]}: {", ".join(item["icd9"])}')
