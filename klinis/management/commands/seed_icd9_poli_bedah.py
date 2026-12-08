"""Seed ICD-9-CM untuk delapan tindakan Poli Spesialis Bedah.

``klinis.MasterIcd9`` di produksi kosong, sehingga ``pasien.services.tindakan_poli_seed.seed()``
tidak menautkan satu pun kode acuan tabel master tindakan (dokumen v2.3, Langkah 9). Perintah ini
memuat tepat 21 kode acuan itu, memakai judul resmi ICD-9-CM volume 3, lalu ``seed_tindakan_poli_bedah``
dijalankan ulang untuk menautkannya.

Aman diulang: baris dicocokkan lewat ``kode`` (dengan titik, format yang sama dengan
``tindakan_poli_seed``). Baris yang sudah ada tidak diubah sama sekali (nama maupun penanda
``invasif``/``requires_consent`` milik koder tetap); penanda hanya diisi saat baris dibuat.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from klinis.models import MasterIcd9

#: (kode, judul ICD-9-CM, invasif, wajib consent). Penanda adalah pertimbangan klinis awal
#: yang dapat diubah koder: insisi, eksisi, debridemen, biopsi, dan sirkumsisi bersifat invasif
#: dan wajib persetujuan; balutan, irigasi, angkat jahitan, serta ganti kateter/drain tidak.
ICD9 = (
    ('96.59', 'Other irrigation of wound', False, False),
    ('93.57', 'Application of other wound dressing', False, False),
    ('86.22', 'Excisional debridement of wound, infection, or burn', True, True),
    ('86.28', 'Nonexcisional debridement of wound, infection or burn', True, True),
    ('97.83', 'Removal of abdominal wall sutures', False, False),
    ('97.84', 'Removal of sutures from trunk, not elsewhere classified', False, False),
    ('97.38', 'Removal of sutures from head and neck', False, False),
    ('97.43', 'Removal of sutures from thorax', False, False),
    ('86.04', 'Other incision with drainage of skin and subcutaneous tissue', True, True),
    ('49.01', 'Incision of perianal abscess', True, True),
    ('83.39', 'Excision of lesion of other soft tissue', True, True),
    ('83.49', 'Other excision of soft tissue', True, True),
    ('86.21', 'Excision of pilonidal cyst or sinus', True, True),
    ('86.23', 'Removal of nail, nail bed, or nail fold', True, True),
    ('86.27', 'Debridement of nail, nail bed, or nail fold', True, True),
    ('64.0', 'Circumcision', True, True),
    ('86.11', 'Closed biopsy of skin and subcutaneous tissue', True, True),
    ('85.12', 'Open biopsy of breast', True, True),
    ('57.95', 'Replacement of indwelling urinary catheter', False, False),
    ('97.16', 'Replacement of wound packing or drain', False, False),
    ('97.82', 'Removal of peritoneal drainage device', False, False),
)


class Command(BaseCommand):
    help = 'Memuat 21 kode ICD-9-CM acuan tindakan Poli Spesialis Bedah (aman diulang).'

    @transaction.atomic
    def handle(self, *args, **options):
        dibuat = ada = 0
        for kode, nama, invasif, consent in ICD9:
            _, baru = MasterIcd9.objects.get_or_create(
                kode=kode,
                defaults={'nama': nama, 'invasif': invasif, 'requires_consent': consent})
            if baru:
                dibuat += 1
            else:
                ada += 1
        self.stdout.write(self.style.SUCCESS(
            f'ICD-9-CM Poli Bedah: {dibuat} dibuat, {ada} sudah ada (tidak diubah).'))
        self.stdout.write('Jalankan seed_tindakan_poli_bedah untuk menautkan kode ke tindakan.')
