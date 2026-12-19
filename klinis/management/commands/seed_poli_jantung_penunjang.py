"""Muat katalog penunjang kardiovaskular tiga tingkat untuk poli jantung."""
import json
from collections import Counter
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from akreditasi.models import UnitKerja
from klinis.models import ItemPenunjang, KategoriPenunjang

DEFAULT_DATA = Path(__file__).resolve().parents[2] / 'data' / 'penunjang_kardio.json'
DEFAULT_MAP = {'LAB': 'LAB-BDRS', 'RAD': 'RAD', 'KARDIO': 'POLI-JANTUNG'}
#: Kode unit alternatif bila kode bawaan tidak ada di basis data. Produksi memakai
#: ``RAD-IMAGING`` untuk instalasi radiologi, bukan ``RAD``. Hanya berlaku untuk
#: pemetaan bawaan; ``--map`` eksplisit ke kode yang tidak ada tetap ditolak.
UNIT_ALIASES = {'RAD': ('RAD-IMAGING',)}


class Command(BaseCommand):
    label_katalog = 'kardiovaskular'
    help = 'Muat katalog penunjang kardiovaskular tiga tingkat dari spec poli jantung.'
    MAP_DEFAULT = DEFAULT_MAP

    def add_arguments(self, parser):
        parser.add_argument('--reviewer', metavar='USERNAME',
                            help='Username peninjau klinis yang dicatat pada setiap item.')
        parser.add_argument('--data', default=str(DEFAULT_DATA), help='Berkas katalog (JSON).')
        parser.add_argument('--map', action='append', default=[], metavar='KEY=KODE',
                            help='Ganti kode unit tujuan untuk kunci LAB, RAD atau KARDIO. Dapat diulang.')

    def handle(self, *args, **options):
        payload = self.load_payload(options['data'])
        mapping = self.build_map(options['map'])
        units = self.resolve_units(payload, mapping)
        reviewer = self.resolve_reviewer(options['reviewer'])
        source_version = str(payload.get('source_version') or '').strip()
        if not source_version:
            raise CommandError('Berkas katalog tidak mencantumkan source_version.')
        counters = Counter()
        with transaction.atomic():
            for node in payload['tingkat']:
                self.sync_node(node, parent=None, level=1, unit=None, units=units,
                               reviewer=reviewer, source_version=source_version,
                               source_note=payload.get('source_note', ''), counters=counters)
        self.stdout.write(self.style.SUCCESS(
            f'Katalog {self.label_katalog} dimuat: '
            f'{counters["kategori_baru"]} kategori baru, {counters["kategori_lama"]} kategori diperbarui, '
            f'{counters["item_baru"]} item baru, {counters["item_lama"]} item diperbarui.'))

    def load_payload(self, path):
        berkas = Path(path)
        if not berkas.exists():
            raise CommandError(f'Berkas katalog tidak ditemukan: {berkas}')
        try:
            payload = json.loads(berkas.read_text(encoding='utf-8'))
        except json.JSONDecodeError as exc:
            raise CommandError(f'Berkas katalog bukan JSON yang valid: {exc}') from exc
        if not payload.get('tingkat'):
            raise CommandError(f'Berkas katalog tidak memuat daftar tingkat: {berkas}')
        return payload

    def build_map(self, pairs):
        mapping = {key: (kode, *UNIT_ALIASES.get(kode, ()))
                   for key, kode in self.MAP_DEFAULT.items()}
        for pair in pairs:
            key, sep, kode = pair.partition('=')
            key = key.strip().upper()
            if not sep or not key or not kode.strip():
                raise CommandError(f'Format --map tidak valid: {pair}. Gunakan KEY=KODE.')
            if key not in self.MAP_DEFAULT:
                raise CommandError(
                    f'Kunci --map tidak dikenal: {key}. Pilihan: {", ".join(self.MAP_DEFAULT)}')
            mapping[key] = (kode.strip(),)
        return mapping

    def walk_units(self, node):
        if node.get('unit'):
            yield node['unit']
        for child in node.get('children', []):
            yield from self.walk_units(child)

    def resolve_units(self, payload, mapping):
        units = {}
        for node in payload['tingkat']:
            for key in self.walk_units(node):
                if key in units:
                    continue
                kandidat = mapping.get(key)
                if not kandidat:
                    raise CommandError(f'Kunci unit tujuan belum dipetakan: {key}')
                unit = None
                for kode in kandidat:
                    unit = UnitKerja.objects.filter(code=kode).first()
                    if unit is not None:
                        break
                if unit is None:
                    raise CommandError(f'Unit tujuan tidak ditemukan: {kandidat[0]}')
                units[key] = unit
        return units

    def resolve_reviewer(self, username):
        if not username:
            raise CommandError('--reviewer wajib diisi: katalog mencatat peninjau klinis per item.')
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise CommandError(f'Pengguna reviewer tidak ditemukan: {username}')
        if not user.is_active:
            raise CommandError(f'Pengguna reviewer tidak aktif: {username}')
        return user

    def sync_node(self, node, parent, level, unit, units, reviewer, source_version, source_note,
                  counters):
        kategori = KategoriPenunjang.objects.filter(kode=node['kode']).first()
        if kategori is None:
            kategori = KategoriPenunjang(kode=node['kode'])
            counters['kategori_baru'] += 1
        else:
            counters['kategori_lama'] += 1
        kategori.nama = node['nama']
        kategori.level = level
        kategori.parent = parent
        kategori.active = True
        kategori.urutan = node.get('urutan', 0)
        self.save_clean(kategori, node['kode'])
        if node.get('unit'):
            unit = units.get(node['unit'])
            if unit is None:
                raise CommandError(f'Unit tujuan belum dipetakan: {node["unit"]}')
        for data in node.get('items', []):
            self.sync_item(data, kategori, unit, reviewer, source_version, source_note, counters)
        for child in node.get('children', []):
            self.sync_node(child, kategori, level + 1, unit, units, reviewer,
                           source_version, source_note, counters)
        return kategori

    def sync_item(self, data, kelompok, unit, reviewer, source_version, source_note, counters):
        if unit is None:
            raise CommandError(f'Item tanpa unit tujuan: {data["kode"]}')
        item = ItemPenunjang.objects.filter(kode=data['kode']).first()
        if item is None:
            item = ItemPenunjang(kode=data['kode'])
            counters['item_baru'] += 1
        else:
            counters['item_lama'] += 1
        item.nama = data['nama']
        item.group = kelompok
        item.jenis_order = data['jenis_order']
        item.destination = unit
        item.active = True
        item.source_version = source_version
        item.source_note = data.get('source_note', source_note)
        item.reviewed_by = reviewer
        item.preparation_schema = data.get('preparation_schema') or {'required': []}
        item.variants = data.get('variants') or {}
        item.is_panel = bool(data.get('is_panel', False))
        self.save_clean(item, data['kode'])
        return item

    def save_clean(self, obj, kode):
        try:
            obj.full_clean()
        except ValidationError as exc:
            raise CommandError(f'Data katalog tidak valid untuk {kode}: {"; ".join(exc.messages)}') from exc
        obj.save()
