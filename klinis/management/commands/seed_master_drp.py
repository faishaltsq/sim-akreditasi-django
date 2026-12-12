"""Seed ``MasterDrp`` dari ``fixtures/master_drp.json`` (hanya dari dokumen PCNE resmi; ruling S5)."""
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from klinis.models import MasterDrp
from klinis.services import master_asuhan_seed

FIXTURE = Path(__file__).resolve().parents[3] / 'fixtures' / 'master_drp.json'


class Command(BaseCommand):
    help = 'Memuat master DRP PCNE dari fixture bersumber (aman diulang).'

    @transaction.atomic
    def handle(self, *args, **options):
        n = master_asuhan_seed.seed(
            MasterDrp, master_asuhan_seed.muat_fixture(FIXTURE), ('jenis', 'kode'),
            ('label', 'sumber'), self.stdout, self.style,
        )
        self.stdout.write(f'MasterDrp: {n} baris diproses.')
