"""Task 6.3: seed aturan EP STARKES 2024 untuk Poli Bedah (matriks G, delapan bab).

ADR-7: pemetaan EP adalah data. Berkas ini hanya menulis baris ``AturanEpAsesmen`` dan
``AturanEpTindakan`` berjalur ``RAJAL_BEDAH``; kode Python tidak memuat sub-standar saat asesmen
berjalan.

Pemetaan berhenti di tingkat standar (``sub_standard``), bukan huruf EP, karena huruf EP yang
spesifik untuk setiap bukti tidak ditetapkan matriks. Bab "ARK" pada dokumen spesifikasi adalah
AKP pada katalog sistem.

Penjagaan, sama dengan seed Jantung: katalog aktif harus STARKES 2024 (800 EP) dan setiap
sub-standar yang akan ditulis harus ada; bila tidak, perintah berhenti tanpa menulis sebagian.
Bab yang tidak punya sumber data dilaporkan di akhir. Idempoten: baris dicocokkan lewat
``(sub_standard, layanan)`` lalu diperbarui.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from akreditasi.models import Framework, StandardItem
from klinis.models import AturanEpAsesmen, AturanEpTindakan

LAYANAN = 'RAJAL_BEDAH'
EXPECTED_EDITION = '2024'
EXPECTED_EP_COUNT = 800

#: Dokumen bukti selain tujuh dokumen pasien (``pasien.services.bedah_dokumen.JUDUL``) yang sudah
#: punya pencetak sendiri di sistem.
DOKUMEN_LAIN = (
    'Cetak RM Lengkap',
    'Bukti Edukasi',
    'Persetujuan Tindakan Bedah',
    'Persetujuan Anestesi',
    'Daftar Periksa Pra-Bedah',
)

#: (sub_standard, wajib, label, sumber data RME, dokumen bukti). ``wajib=False`` berarti bukti hanya
#: dicatat bila kunjungan memang punya sumbernya (operasi, consent, edukasi); tanpa sumber, tidak
#: ada bukti palsu yang ditulis.
ATURAN_ASESMEN = (
    ('AKP 3', True, 'Asuhan terintegrasi: CPPT multiprofesi terverifikasi',
     'Langkah 9 dan CPPT SOAP/ADIME terverifikasi', 'Cetak RM Lengkap'),
    ('AKP 5', True, 'Kriteria pemulangan, surat kontrol pasca-operasi, dan disposisi',
     'Langkah 9 dan 10: rencana tindak lanjut, jadwal kontrol, disposisi',
     'Surat Kontrol Pasca-Operasi; Disposisi Rawat Inap; Surat Pengantar Rawat Inap'),
    ('AKP 5.1', True, 'Ringkasan pasien pulang terdokumentasi',
     'Langkah 10 dan catatan pemulangan', 'Resume Rawat Jalan'),
    ('AKP 5.4', True, 'Rujukan sesuai kebutuhan kesinambungan asuhan',
     'Langkah 10: rujuk antar-poli dan rujuk keluar', 'Surat Rujukan Eksternal'),
    ('PP 1.1', True, 'Pengkajian awal medis dan keperawatan terdokumentasi',
     'Langkah 3 sampai 7', 'Cetak RM Lengkap'),
    ('PP 2', True, 'Pengkajian ulang DPJP dan PPA untuk rencana lanjutan',
     'Langkah 8 dan 9, CPPT SOAP/ADIME', 'Cetak RM Lengkap'),
    ('PAB 7', False, 'Pengkajian pra-bedah oleh DPJP',
     'Langkah 6 dan 8: status lokalis, klasifikasi, indikasi', 'Asesmen Pra-Bedah'),
    ('PAB 5', False, 'Informasi kepada pasien dan keluarga sebelum anestesi atau bedah',
     'Langkah 9: jadwal operasi IBS', 'Surat Pengantar Operasi; Persetujuan Anestesi'),
    ('HPK 4.1', False, 'Informed consent tindakan bedah dan anestesi dengan saksi',
     'Langkah 9: consent IBS', 'Persetujuan Tindakan Bedah; Persetujuan Anestesi'),
    ('KE 4', False, 'Bukti edukasi diberikan dengan cara dan bahasa yang mudah dipahami',
     'Langkah 9 Lapis 1: edukasi terstruktur dan teach-back', 'Bukti Edukasi'),
    ('KPS 4', True, 'Kompetensi PPA sesuai kebutuhan pasien',
     'Langkah 9 dan 10: validasi RKK pelaksana dan verifikasi akhir DPJP', 'Cetak RM Lengkap'),
    ('PMKP 8', True, 'Pelaporan dan pembelajaran insiden keselamatan',
     'Langkah 10: insiden mutu terhubung ke insiden keselamatan unit', 'Cetak RM Lengkap'),
    ('SKP 1', True, 'Identifikasi pasien dengan No. RM dan NIK',
     'Langkah 3 dan 4, identitas kunjungan', 'Cetak RM Lengkap'),
    ('SKP 2', True, 'Komunikasi nilai kritis hasil penunjang',
     'Langkah 7: nilai kritis dan pelaporan ke DPJP', 'Cetak RM Lengkap'),
    ('SKP 4', False, 'Verifikasi pra-operasi dan penandaan lokasi operasi',
     'Langkah 6 dan 9: site marking dan daftar periksa pra-bedah',
     'Daftar Periksa Pra-Bedah; Asesmen Pra-Bedah'),
    ('SKP 6', True, 'Skrining risiko jatuh pasien rawat jalan',
     'Langkah 5', 'Cetak RM Lengkap'),
)

#: Sama dengan Jantung: berlaku untuk semua kode tindakan di jalur ini.
ATURAN_TINDAKAN = (
    ('ANY', '', 'HPK 4.1', 'Informed consent tindakan bedah dan invasif', 1),
    ('ANY', '', 'SKP 1', 'Identifikasi pasien sebelum tindakan', 2),
)

BAB_DIPETAKAN = ('AKP', 'PP', 'PAB', 'HPK', 'KE', 'KPS', 'PMKP', 'SKP')


def _bab(sub_standard):
    return sub_standard.split(' ')[0]


class Command(BaseCommand):
    help = ('Seed aturan EP STARKES 2024 untuk Poli Bedah (delapan bab). Idempoten; menolak berjalan '
            'bila katalog aktif bukan edisi 2024 atau ada sub-standar yang tidak dikenal.')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Periksa prasyarat dan laporkan rencana tanpa menulis apa pun.')

    def handle(self, *args, **options):
        framework = Framework.objects.filter(is_active=True).first()
        if framework is None:
            raise CommandError('Tidak ada katalog akreditasi aktif.')
        if framework.version != EXPECTED_EDITION:
            raise CommandError(f'Katalog aktif versi {framework.version}, bukan {EXPECTED_EDITION}. '
                               'Jalankan cutover STARKES 2024 lebih dulu (ADR-7).')
        items = StandardItem.objects.filter(category__framework=framework)
        total = items.count()
        if total != EXPECTED_EP_COUNT:
            raise CommandError(f'Katalog aktif memuat {total} EP, bukan {EXPECTED_EP_COUNT}. '
                               'Instrumen 2024 belum lengkap; aturan tidak boleh ditulis.')
        perlu = {sub for sub, *_ in ATURAN_ASESMEN} | {t[2] for t in ATURAN_TINDAKAN}
        dikenal = set(items.values_list('sub_standard', flat=True).distinct())
        hilang = sorted(perlu - dikenal)
        if hilang:
            raise CommandError('Sub-standar berikut tidak ada di katalog aktif: ' + ', '.join(hilang))

        per_bab = {bab: [] for bab in BAB_DIPETAKAN}
        for sub, *_ in ATURAN_ASESMEN:
            per_bab.setdefault(_bab(sub), []).append(sub)
        tanpa_sumber = [bab for bab in BAB_DIPETAKAN if not per_bab.get(bab)]

        if options['dry_run']:
            self.stdout.write(self.style.WARNING('DRY RUN: tidak ada yang ditulis.'))
        else:
            with transaction.atomic():
                for urutan, (sub, wajib, label, sumber, dokumen) in enumerate(ATURAN_ASESMEN, start=1):
                    AturanEpAsesmen.objects.update_or_create(
                        sub_standard=sub, layanan=LAYANAN,
                        defaults={'label': label, 'wajib': wajib, 'urutan': urutan,
                                  'sumber_data': sumber, 'dokumen_bukti': dokumen})
                for jenis, kode, sub, label, urut in ATURAN_TINDAKAN:
                    AturanEpTindakan.objects.update_or_create(
                        jenis=jenis, kode=kode, sub_standard=sub, layanan=LAYANAN,
                        defaults={'label': label, 'wajib': True, 'urutan': urut})

        for bab in BAB_DIPETAKAN:
            self.stdout.write(f'{bab}: {", ".join(per_bab.get(bab) or ["-"])}')
        self.stdout.write('Bab tanpa sumber: ' + (', '.join(tanpa_sumber) if tanpa_sumber else 'tidak ada'))
        self.stdout.write(self.style.SUCCESS(
            f'Aturan asesmen: {len(ATURAN_ASESMEN)}, aturan tindakan: {len(ATURAN_TINDAKAN)} '
            f'(layanan {LAYANAN}).'))
