"""Muat katalog penunjang Poli Spesialis Bedah tiga tingkat (dokumen v2.3, Langkah 7)."""
from django.core.management.base import CommandError

from klinis.management.commands.seed_poli_jantung_penunjang import Command as KatalogCommand
from klinis.services import poli_bedah_seed


class Command(KatalogCommand):
    label_katalog = 'Poli Spesialis Bedah'
    help = 'Muat katalog penunjang Poli Spesialis Bedah dari dokumen v2.3; aman diulang.'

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

    def build_map(self, pairs):
        mapping = dict(poli_bedah_seed.DEFAULT_MAP)
        for pair in pairs:
            key, sep, kode = pair.partition('=')
            key = key.strip().upper()
            if not sep or not key or not kode.strip():
                raise CommandError(f'Format --map tidak valid: {pair}. Gunakan KEY=KODE.')
            if key not in mapping:
                raise CommandError(
                    f'Kunci --map tidak dikenal: {key}. Pilihan: {", ".join(poli_bedah_seed.DEFAULT_MAP)}')
            mapping[key] = kode.strip()
        return mapping
