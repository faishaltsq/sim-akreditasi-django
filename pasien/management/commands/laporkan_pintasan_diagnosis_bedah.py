"""Laporkan awalan ICD-10 pintasan diagnosis Poli Bedah yang tidak ada di master sistem."""
from django.core.management.base import BaseCommand

from pasien.services.poli_bedah_diagnosis import pintasan_diagnosis


class Command(BaseCommand):
    help = ('Daftar awalan kode pintasan diagnosis Poli Bedah yang tidak ditemukan di master '
            'ICD-10, untuk dikoreksi koder. Tidak mengubah data.')

    def handle(self, *args, **options):
        hasil = pintasan_diagnosis()
        if not hasil['tidak_cocok']:
            self.stdout.write('Semua pintasan diagnosis Bedah cocok dengan master ICD-10.')
            return
        self.stdout.write('Awalan kode pintasan yang tidak ditemukan di master ICD-10:')
        for item in hasil['tidak_cocok']:
            self.stdout.write(f'- {item["kunci"]} ({item["label"]}): {", ".join(item["prefiks"])}')
        self.stdout.write('Kelompok tanpa kode master tidak tampil sebagai pintasan; '
                          'pencarian bebas ICD-10 tetap tersedia.')
