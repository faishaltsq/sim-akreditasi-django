"""Muat katalog penunjang Poli Spesialis Bedah tiga tingkat (Langkah 7)."""
from django.db import transaction

from klinis.management.commands.seed_poli_jantung_penunjang import Command as KatalogCommand
from klinis.models import ItemPenunjang, KategoriPenunjang
from klinis.services import poli_bedah_seed


class Command(KatalogCommand):
    label_katalog = 'Poli Spesialis Bedah'
    help = 'Muat katalog penunjang Langkah 7 Poli Spesialis Bedah; aman diulang.'
    MAP_DEFAULT = poli_bedah_seed.DEFAULT_MAP

    def add_arguments(self, parser):
        parser.add_argument('--reviewer', metavar='USERNAME',
                            help='Username peninjau klinis yang dicatat pada setiap item.')
        parser.add_argument('--map', action='append', default=[], metavar='KEY=KODE',
                            help='Ganti kode unit tujuan untuk kunci LAB, RAD, PA, PRAANESTESI, KONSUL_PD '
                                 'atau KONSUL_JANTUNG. Dapat diulang.')

    def handle(self, *args, **options):
        options['data'] = ''
        prefix = poli_bedah_seed.PREFIX
        with transaction.atomic():
            super().handle(*args, **options)
            ItemPenunjang.objects.filter(
                kode__in=[prefix + k for k in poli_bedah_seed.ITEM_PENSIUN]).update(active=False)
            KategoriPenunjang.objects.filter(
                kode__in=[prefix + k for k in poli_bedah_seed.KELOMPOK_PENSIUN]).update(active=False)

    def walk_units(self, node):
        yield from super().walk_units(node)
        yield from (i['unit'] for i in node.get('items', []) if i.get('unit'))

    def resolve_units(self, payload, mapping):
        self._units = super().resolve_units(payload, mapping)
        return self._units

    def sync_item(self, data, kelompok, unit, *args, **kwargs):
        if data.get('unit'):
            unit = self._units[data['unit']]
        item = super().sync_item(data, kelompok, unit, *args, **kwargs)
        # Hanya menyalakan: consent yang dinyalakan lewat admin tidak pernah dimatikan seed.
        if data.get('butuh_consent') and not item.butuh_consent:
            item.butuh_consent = True
            item.save(update_fields=['butuh_consent'])
        return item

    def load_payload(self, path):
        return poli_bedah_seed.katalog()
