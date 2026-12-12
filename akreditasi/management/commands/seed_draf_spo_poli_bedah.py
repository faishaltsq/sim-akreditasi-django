"""Seed idempoten draf SPO poli Bedah: tiga kelompok SPO (Pusat Berkas).

Isi dari ``fixtures/draf_spo_poli_bedah.json`` (kutipan docx Modul RME Poli
Spesialis Bedah v2.3, bagian Kelompok SPO/SOP Utama). Berkas berstatus DRAFT,
perlu konfirmasi, tanpa nomor dokumen; yang sudah ada dilewati.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from akreditasi.management.commands.seed_draf_regulasi_bedah import muat_dokumen

FIXTURE = Path(settings.BASE_DIR) / 'fixtures' / 'draf_spo_poli_bedah.json'


class Command(BaseCommand):
    help = 'Memuat tiga draf SPO poli Bedah ke Pusat Berkas (idempoten, status DRAFT).'

    def handle(self, *args, **options):
        dibuat, dilewati = muat_dokumen(self, FIXTURE)
        self.stdout.write(self.style.SUCCESS(
            f"Selesai: {dibuat} dibuat, {dilewati} dilewati. Semua berstatus DRAFT, tanpa nomor."))
