from django.core.management.base import BaseCommand, CommandError

from akreditasi.cp_audit_models import JalurKlinis, SubKriteria

from ._data_cp_audit import JALUR, SUB_KRITERIA


class Command(BaseCommand):
    help = "Mengisi jalur klinis dan sub-kriteria audit kepatuhan CP."

    def handle(self, *args, **options):
        peta_jalur = {}
        dibuat_jalur = 0
        ada_jalur = 0

        for baris in JALUR:
            isian = dict(baris)
            kode = isian.pop("kode")
            jalur, dibuat = JalurKlinis.objects.get_or_create(kode=kode, defaults=isian)
            peta_jalur[kode] = jalur
            if dibuat:
                dibuat_jalur += 1
            else:
                ada_jalur += 1

        dibuat_sub = 0
        ada_sub = 0

        for baris in SUB_KRITERIA:
            isian = dict(baris)
            kode = isian.pop("kode")
            kode_jalur = isian.pop("jalur")
            if kode_jalur is None:
                isian["jalur"] = None
            else:
                if kode_jalur not in peta_jalur:
                    raise CommandError(
                        f"Jalur klinis {kode_jalur} tidak dikenal pada data seed."
                    )
                isian["jalur"] = peta_jalur[kode_jalur]
            _, dibuat = SubKriteria.objects.get_or_create(kode=kode, defaults=isian)
            if dibuat:
                dibuat_sub += 1
            else:
                ada_sub += 1

        self.stdout.write(
            f"Jalur klinis: {dibuat_jalur} dibuat, {ada_jalur} sudah ada."
        )
        self.stdout.write(
            f"Sub-kriteria: {dibuat_sub} dibuat, {ada_sub} sudah ada."
        )
