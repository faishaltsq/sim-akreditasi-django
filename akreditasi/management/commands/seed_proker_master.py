"""Isi data master Program Kerja Unit: empat sasaran Balanced Scorecard."""
from django.core.management.base import BaseCommand
from django.db import transaction

from akreditasi.proker_models import SasaranBSC

# Disalin dari tabel Bab 4 docs/sumber/2026-12-12-kutipan-proker-v5.md baris 181-185.
SASARAN_BSC = (
    ('BSC-KEU', 'KEUANGAN',
     'Optimalisasi pendapatan layanan & efisiensi biaya operasional',
     'Cost Recovery Rate (CRR); Pertumbuhan pendapatan unit unggulan; '
     'Efisiensi realisasi anggaran vs RAB',
     'CRR >= 105%; Tumbuh >= 12%; Realisasi <= 95%',
     'TKRS 3 EP 1\u20133; TKRS 4 EP 1\u20132'),
    ('BSC-PEL', 'PELANGGAN',
     'Peningkatan kepuasan, loyalitas, dan aksesibilitas pasien',
     'Indeks Kepuasan Masyarakat (IKM); Waktu tunggu pelayanan rawat jalan; '
     'Kepuasan pasien rawat inap',
     'IKM >= 88%; Tunggu <= 30 mnt; Rawat inap >= 90%',
     'TKRS 5 EP 2; AKP 1 EP 1\u20133'),
    ('BSC-PBI', 'PROSES_BISNIS_INTERNAL',
     'Keunggulan mutu klinis, keselamatan pasien, & tata kelola fasilitas',
     'Kepatuhan Clinical Pathway; Insiden Keselamatan Pasien (IKP) berat; '
     'Kelengkapan CPPT <= 24 jam; Pemeliharaan alat medis',
     'CP >= 90%; IKP berat = 0; CPPT >= 98%; Alat = 100%',
     'PMKP 4, 8; MRMIK 5; MFK 4'),
    ('BSC-PP', 'PEMBELAJARAN_PERTUMBUHAN',
     'Penguatan kompetensi SDM, retensi staf, & transformasi digital',
     'Staf klinis berkredensial terkini; Turnover rate perawat & dokter; '
     'Tingkat adopsi modul digital ARima',
     'Kredensial = 100%; Turnover <= 5%; Adopsi = 100%',
     'KPS 4, 10; MRMIK 2 EP 1\u20133'),
)
KOLOM = ('perspektif', 'sasaran', 'kpi', 'target_teks', 'ep_teks')


class Command(BaseCommand):
    help = 'Mengisi master sasaran Balanced Scorecard (aman diulang).'

    @transaction.atomic
    def handle(self, *args, **options):
        dibuat = diperbarui = tetap = 0
        for kode, *nilai in SASARAN_BSC:
            isi = dict(zip(KOLOM, nilai))
            # Kolom aktif sengaja tidak disentuh: pilihan administrator dipertahankan.
            obj, baru = SasaranBSC.objects.get_or_create(kode=kode, defaults=isi)
            if baru:
                dibuat += 1
            elif any(getattr(obj, k) != v for k, v in isi.items()):
                for k, v in isi.items():
                    setattr(obj, k, v)
                obj.save(update_fields=KOLOM)
                diperbarui += 1
            else:
                tetap += 1
        self.stdout.write(
            f'Sasaran BSC: {dibuat} dibuat, {diperbarui} diperbarui, {tetap} tetap.')
