from django.core.management.base import BaseCommand

from akreditasi.pusat_berkas_regulasi import seed_tautan_regulasi


class Command(BaseCommand):
    help = ('Memuat tautan regulasi eksternal Pusat Berkas (idempoten). Setiap URL dibuka '
            'dan judul halamannya diperiksa sebelum disimpan.')

    def add_arguments(self, parser):
        parser.add_argument('--url-kmk-1596', default='',
                            help='URL halaman KMK HK.01.07/MENKES/1596/2024 (diverifikasi dulu).')
        parser.add_argument('--tanpa-jaringan', action='store_true',
                            help='Jangan buka URL; semua tautan disimpan kosong.')

    def handle(self, *args, **opsi):
        hasil = seed_tautan_regulasi(
            url_kmk_1596=opsi['url_kmk_1596'], tanpa_jaringan=opsi['tanpa_jaringan'])
        for h in hasil:
            status = 'terverifikasi' if h['terverifikasi'] else 'belum diverifikasi'
            self.stdout.write(f"{h['nomor']}: {status} ({h['catatan']})")
        self.stdout.write(self.style.SUCCESS(f'Selesai: {len(hasil)} tautan regulasi.'))
