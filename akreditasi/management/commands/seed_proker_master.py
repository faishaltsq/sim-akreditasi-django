"""Isi data master Program Kerja Unit: sasaran BSC dan instrumen survei rawat inap."""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from akreditasi.proker_models import ButirSurvei, InstrumenSurvei, SasaranBSC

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

# Disalin dari docs/sumber/2026-12-12-kutipan-proker-v5.md baris 379-423.
KODE_INSTRUMEN = 'SURVEI-RANAP-1'
JUDUL_INSTRUMEN = (
    'INSTRUMEN SURVEI KEPUASAN PASIEN / KELUARGA '
    'Bangsal Perawatan Rawat Inap (Skala Penilaian 1 - 5)'
)
LABEL_SKALA = (
    '1 - Sangat Tidak Puas', '2 - Kurang Puas', '3 - Cukup Puas',
    '4 - Puas', '5 - Sangat Puas',
)
# Keterangan tiap label skala, urut 1 sampai 5; ditampilkan pada formulir.
KETERANGAN_SKALA = (
    'Layanan tidak sesuai harapan atau menghambat kenyamanan.',
    'Layanan masih lambat, kurang tepat, atau belum memadai.',
    'Layanan cukup berjalan namun masih perlu peningkatan.',
    'Layanan sesuai harapan, ramah, dan berjalan baik.',
    'Layanan sangat cepat, ramah, empatik, dan melampaui harapan.',
)
UCAPAN_TERIMA_KASIH = (
    'Terima kasih atas waktu dan masukan Anda demi peningkatan mutu pelayanan rawat inap.'
)
# (kode, teks); variabel = huruf pertama kode, urutan = posisi.
BUTIR_SURVEI = (
    ('D1',
     'Kecepatan Dokter: Dokter melakukan kunjungan (visite) dan merespons keluhan medis secara '
     'tepat waktu.'),
    ('D2',
     'Keramahan Dokter: Dokter menyapa dengan sopan, menggunakan bahasa santun, dan bersikap '
     'terbuka.'),
    ('D3',
     'Empati Dokter: Dokter mendengarkan keluhan dengan saksama serta menjelaskan kondisi dan '
     'terapi dengan jelas.'),
    ('P1',
     'Kecepatan Perawat: Perawat merespons panggilan (nurse call) dan kebutuhan perawatan '
     'dengan cepat dan sigap.'),
    ('P2',
     'Keramahan Perawat: Perawat bersikap ramah, sabar, sopan, dan menjaga privasi saat '
     'melakukan tindakan.'),
    ('P3',
     'Empati Perawat: Perawat peka terhadap rasa nyeri/cemas pasien serta mendampingi dengan '
     'penuh perhatian.'),
    ('G1',
     'Kecepatan Gizi: Makanan/diet disajikan tepat waktu sesuai jadwal makan dan perubahan '
     'instruksi diet.'),
    ('G2',
     'Keramahan Gizi: Petugas pengantar makanan/ahli gizi menyapa dengan ramah dan sopan saat '
     'berinteraksi.'),
    ('G3',
     'Empati Gizi: Menu/diet memperhatikan kondisi medis, alergi/pantangan, serta selera makan '
     'pasien.'),
    ('F1',
     'Kenyamanan Ruang: Suhu/ventilasi, pencahayaan, dan ketenangan ruang rawat mendukung '
     'istirahat pasien.'),
    ('F2',
     'Kelengkapan Fasilitas: Tempat tidur, bel panggil, kamar mandi/WC, air bersih, dan tirai '
     'tersedia serta berfungsi baik.'),
    ('F3',
     'Kebersihan Ruang: Ruang perawatan, kamar mandi, linen, dan area sekitar bersih, rapi, '
     'dan bebas bau.'),
    ('T1',
     'Koordinasi Antar-Profesi: Informasi tindakan, jadwal pemeriksaan, obat, dan rencana '
     'pulang selaras dan jelas.'),
    ('T2',
     'Keselamatan Pasien: Petugas menerapkan keselamatan (cek identitas, pengaman tempat '
     'tidur, kebersihan tangan).'),
    ('T3',
     'Administrasi & Pembiayaan: Alur administrasi rawat inap, pembiayaan/penjaminan, dan '
     'kepulangan jelas serta tertib.'),
    ('T4',
     'Kepuasan Menyeluruh: Secara keseluruhan, saya puas dengan layanan rawat inap ini dan '
     'bersedia merekomendasikannya.'),
)


def _samakan(model, kunci, isi):
    """Buat atau samakan satu baris master tanpa menghapus; pk (dan jawabannya) tetap."""
    obj, baru = model.objects.get_or_create(**kunci, defaults=isi)
    if baru:
        return obj, 'dibuat'
    if any(getattr(obj, k) != v for k, v in isi.items()):
        for k, v in isi.items():
            setattr(obj, k, v)
        obj.save(update_fields=list(isi))
        return obj, 'diperbarui'
    return obj, 'tetap'


class Command(BaseCommand):
    help = 'Mengisi master sasaran Balanced Scorecard dan instrumen survei (aman diulang).'

    @transaction.atomic
    def handle(self, *args, **options):
        # Kolom aktif sengaja tidak disentuh: pilihan administrator dipertahankan.
        hasil = Counter(
            _samakan(SasaranBSC, {'kode': kode}, dict(zip(KOLOM, nilai)))[1]
            for kode, *nilai in SASARAN_BSC)
        self._lapor('Sasaran BSC', hasil)

        instrumen, keadaan = _samakan(
            InstrumenSurvei, {'kode': KODE_INSTRUMEN},
            {'judul': JUDUL_INSTRUMEN, 'jenis': 'RANAP'})
        self._lapor('Instrumen survei', Counter([keadaan]))
        hasil = Counter(
            _samakan(ButirSurvei, {'instrumen': instrumen, 'kode': kode}, {
                'variabel': kode[0], 'teks': teks, 'urutan': urutan,
                'label_skala': list(LABEL_SKALA),
            })[1]
            for urutan, (kode, teks) in enumerate(BUTIR_SURVEI, start=1))
        self._lapor('Butir survei', hasil)

    def _lapor(self, nama, hasil):
        self.stdout.write(
            f"{nama}: {hasil['dibuat']} dibuat, {hasil['diperbarui']} diperbarui, "
            f"{hasil['tetap']} tetap.")
