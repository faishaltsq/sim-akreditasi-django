"""Tunda seed struktur unit lama sampai seluruh skema selesai dimigrasikan.

Migrasi ``0011`` dan ``0013``-``0022`` memanggil management command yang
memakai model hidup ``UnitKerja``. Setiap kolom yang ditambahkan ke
``UnitKerja`` sesudah migrasi itu (mis. ``jenjang_proker``) membuat
``migrate`` pada database kosong gagal dengan ``no such column``. Pola yang
sama dengan ``0041``: command dijalankan dari receiver ``post_migrate``
sekali-jalan, saat skema sudah lengkap, berurutan sesuai pendaftaran.
Command bersifat idempotent, jadi aman pada database yang sudah berisi data.
"""
import io

from django.core.management import call_command
from django.db.models.signals import post_migrate


def jalankan_setelah_migrate(nama_command):
    uid = f'akreditasi.seed_tertunda.{nama_command}'

    def receiver(sender, **kwargs):
        post_migrate.disconnect(dispatch_uid=uid)
        call_command(nama_command, verbosity=0, stdout=io.StringIO())

    post_migrate.connect(receiver, dispatch_uid=uid, weak=False)
