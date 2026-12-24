"""Muat katalog penunjang Poli Spesialis Bedah tiga tingkat (dokumen v2.3, Langkah 7)."""
from klinis.management.commands.seed_poli_jantung_penunjang import Command as KatalogCommand
from klinis.services import poli_bedah_seed


class Command(KatalogCommand):
    label_katalog = 'Poli Spesialis Bedah'
    help = 'Muat katalog penunjang Poli Spesialis Bedah dari dokumen v2.3; aman diulang.'
    MAP_DEFAULT = poli_bedah_seed.DEFAULT_MAP

    def add_arguments(self, parser):
        parser.add_argument('--reviewer', metavar='USERNAME',
                            help='Username peninjau klinis yang dicatat pada setiap item.')
        parser.add_argument('--map', action='append', default=[], metavar='KEY=KODE',
                            help='Ganti kode unit tujuan untuk kunci LAB, RAD, PA atau PRAANESTESI. '
                                 'Dapat diulang.')

    def handle(self, *args, **options):
        options['data'] = ''
        super().handle(*args, **options)

    def load_payload(self, path):
        return poli_bedah_seed.katalog()
