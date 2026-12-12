"""Seed ``MasterIdnt`` dari ``fixtures/master_idnt.json`` (hanya dari dokumen PAGT resmi; ruling S5)."""
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from klinis.models import MasterIdnt
from klinis.services import master_asuhan_seed

FIXTURE = Path(__file__).resolve().parents[3] / 'fixtures' / 'master_idnt.json'


class Command(BaseCommand):
    help = 'Memuat master diagnosis gizi IDNT dari fixture bersumber (aman diulang).'

    @transaction.atomic
    def handle(self, *args, **options):
        n = master_asuhan_seed.seed(
            MasterIdnt, master_asuhan_seed.muat_fixture(FIXTURE), ('kode',),
            ('domain', 'label', 'sumber'), self.stdout, self.style,
        )
        self.stdout.write(f'MasterIdnt: {n} baris diproses.')
