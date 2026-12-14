"""Seed lima indikator contoh dari "Master Kamus Indikator" (Bangsal Penyakit Dalam).

Teks disalin persis dari ``docs/sumber/2026-12-12-kutipan-proker-v5.md``
(baris 294-376; ``sumber_baris`` tiap indikator menyebut rentang barisnya).
Rumus sumber seluruhnya berbentuk "(Numerator / Denominator) x 100%", jadi
elemen Formula diturunkan dari ``tipe_pengukuran='persen'`` dan
``faktor_pengali=100`` dan tidak disalin ke field teks.

Perintah opsional dan idempoten:

- Indikator dicocokkan lewat (unit, nama_indikator), lalu lewat kode. Yang belum
  ada dibuat lengkap lewat ``create``.
- Indikator yang sudah ada tidak di-``save()`` dan ``definisi_diubah_at`` tidak
  disentuh: hanya field profil yang masih kosong diisi lewat ``update()``.
- Capaian 2026 disimpan hanya sebagai ``CapaianTahunanManual`` (bukan
  ``CatatanIndikator``). Target 2027 disimpan sebagai ``TargetIndikator``
  (triwulan 0 = tahunan).
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from akreditasi.models import UnitKerja
from akreditasi.proker_models import CapaianTahunanManual, TargetIndikator
from akreditasi.risiko_models import IndikatorMutu

UNIT_CODE = 'BANGSAL-INTERNA'
KODE_INM_KANONIK = 'INM-01'
NAMA_KANONIK = 'kebersihan tangan'
TAHUN_CAPAIAN = 2026
TAHUN_TARGET = 2027
SUMBER_CAPAIAN = 'Data contoh Master Kamus Indikator'

#: Field profil yang diisi hanya bila masih kosong pada indikator yang sudah ada.
FIELD_PROFIL = (
    'rujukan_regulasi', 'definisi_operasional', 'tujuan', 'numerator',
    'denominator', 'sumber_data', 'periode_pengumpulan', 'pj',
)

#: Target bertahap per triwulan, hanya indikator 1.
TARGET_TRIWULAN = {
    1: (Decimal('88'), Decimal('94'), Decimal('98'), Decimal('100')),
}

KAMUS_CONTOH = (
    {
        'nomor': 1,
        'nama_indikator': 'Kelengkapan Asesmen Awal Keperawatan <= 24 Jam',
        'jenis': 'IMU',
        'dimensi_mutu': 'TEPAT_WAKTU',
        'rujukan_regulasi': 'STARKES v5.0; Pedoman Pelayanan Rawat Inap & Asuhan Klinis (SAK/PPK/CP) — PND-YAN/004/RS-MNS • PAP 1-2 • SKP 1-6 (asesmen/re-asesmen, nyeri & deteksi perburukan)',
        'definisi_operasional': 'Kelengkapan pengisian seluruh item asesmen awal keperawatan pasien rawat inap di Bangsal Penyakit Dalam (Melati) secara akurat dan terdokumentasi dalam rekam medis dalam waktu maksimal 24 jam sejak pasien masuk/diterima di ruang rawat inap.',
        'tujuan': 'Menjamin identifikasi masalah keperawatan, risiko jatuh, status nyeri, dan deteksi dini perburukan kondisi pasien sejak awal perawatan.',
        'numerator': 'Jumlah pasien rawat inap di Bangsal Penyakit Dalam (Melati) yang asesmen awal keperawatannya terisi lengkap dalam <= 24 jam pada periode pengukuran.',
        'denominator': 'Jumlah seluruh pasien rawat inap yang masuk ke Bangsal Penyakit Dalam (Melati) pada periode pengukuran yang sama.',
        'sumber_data': 'Rekam Medis / Electronic Medical Record (EMR) rawat inap Bangsal Penyakit Dalam (Melati).',
        'periode_pengumpulan': 'Bulanan / Triwulanan (sesuai siklus pelaporan unit & Rencana Kerja Unit / RK-UNIT).',
        'pj': 'Kepala Ruang / Penanggung Jawab Mutu Bangsal Penyakit Dalam (Melati) di bawah koordinasi Bidang Pelayanan Medis & Keperawatan.',
        'capaian_2026': Decimal('79.00'),
        'target_2027': Decimal('100'),
        'sumber_baris': '295-309',
    },
    {
        'nomor': 2,
        'nama_indikator': 'Kepatuhan Kebersihan Tangan (Hand Hygiene)',
        'jenis': 'INM',
        'dimensi_mutu': 'AMAN',
        'rujukan_regulasi': 'STARKES v5.0; Pedoman Pencegahan dan Pengendalian Infeksi (PPI) & standar nasional kebersihan tangan (5 Moments).',
        'definisi_operasional': 'Kepatuhan pemberi pelayanan (PPA / petugas kesehatan) di Bangsal Penyakit Dalam (Melati) dalam melakukan kebersihan tangan menggunakan sabun dan air mengalir atau handrub berbasis alkohol sesuai 5 momen dan 6 langkah kebersihan tangan pada setiap peluang yang terobservasi.',
        'tujuan': 'Menurunkan risiko Healthcare-Associated Infections (HAIs) dan penularan mikroorganisme patogen antar pasien maupun petugas.',
        'numerator': 'Jumlah tindakan kebersihan tangan yang dilakukan sesuai indikasi/5 momen pada peluang yang terobservasi di Bangsal Penyakit Dalam (Melati).',
        'denominator': 'Jumlah seluruh peluang kebersihan tangan yang seharusnya dilakukan oleh petugas terobservasi di Bangsal Penyakit Dalam (Melati).',
        'sumber_data': 'Formulir / lembar observasi audit kepatuhan kebersihan tangan di Bangsal Penyakit Dalam (Melati).',
        'periode_pengumpulan': 'Bulanan / Triwulanan.',
        'pj': 'IPCN / IPCLN unit & Kepala Ruang Bangsal Penyakit Dalam (Melati).',
        'capaian_2026': Decimal('86.50'),
        'target_2027': Decimal('100'),
        'sumber_baris': '310-324',
    },
    {
        'nomor': 3,
        'nama_indikator': 'Ketepatan Identifikasi Pasien Sebelum Tindakan / Pemberian Obat',
        'jenis': 'IMRS',
        'dimensi_mutu': 'AMAN',
        'rujukan_regulasi': 'STARKES v5.0; Sasaran Keselamatan Pasien (SKP 1-6) & Pedoman Pelayanan Rawat Inap (PND-YAN/004/RS-MNS).',
        'definisi_operasional': 'Kepatuhan petugas klinis di Bangsal Penyakit Dalam (Melati) dalam melakukan verifikasi identitas pasien menggunakan minimal dua identitas yang valid (misalnya nama lengkap dan tanggal lahir atau nomor rekam medis, dicocokkan dengan gelang identitas/rekam medis) secara aktif sebelum melakukan tindakan medis/keperawatan, pemberian obat, pengambilan spesimen, atau prosedur lainnya.',
        'tujuan': 'Mencegah terjadinya kesalahan identifikasi pasien yang dapat berakibat fatal pada pemberian terapi, obat, maupun tindakan klinis.',
        'numerator': 'Jumlah tindakan/pemberian obat yang terobservasi telah dilakukan identifikasi pasien secara tepat di Bangsal Penyakit Dalam (Melati).',
        'denominator': 'Jumlah seluruh tindakan/pemberian obat yang terobservasi di Bangsal Penyakit Dalam (Melati) pada periode pengukuran.',
        'sumber_data': 'Lembar observasi keselamatan pasien / audit kepatuhan identifikasi di Bangsal Penyakit Dalam (Melati).',
        'periode_pengumpulan': 'Bulanan / Triwulanan.',
        'pj': 'Kepala Ruang / Tim Keselamatan Pasien unit Bangsal Penyakit Dalam (Melati).',
        'capaian_2026': Decimal('93.00'),
        'target_2027': Decimal('100'),
        'sumber_baris': '325-339',
    },
    {
        'nomor': 4,
        'nama_indikator': 'Kepatuhan Komunikasi Efektif SBAR Antar-Shift',
        'jenis': 'IMU',
        'dimensi_mutu': 'AMAN',
        'rujukan_regulasi': 'STARKES v5.0; Sasaran Keselamatan Pasien (SKP) & Pedoman Pelayanan Rawat Inap (PND-YAN/004/RS-MNS).',
        'definisi_operasional': 'Pelaksanaan serah terima (operan/handover) informasi kondisi klinis pasien antar-shift perawat/tim jaga di Bangsal Penyakit Dalam (Melati) secara terstruktur menggunakan metode SBAR (Situation, Background, Assessment, Recommendation) dan terdokumentasi dengan lengkap.',
        'tujuan': 'Menjamin kesinambungan asuhan keperawatan dan keakuratan transfer informasi kritis pasien antar pergantian shift.',
        'numerator': 'Jumlah pergantian shift / serah terima pasien di Bangsal Penyakit Dalam (Melati) yang menerapkan komunikasi SBAR lengkap dan terdokumentasi sesuai standar.',
        'denominator': 'Jumlah seluruh pergantian shift / serah terima pasien yang diobservasi/diaudit di Bangsal Penyakit Dalam (Melati).',
        'sumber_data': 'Catatan serah terima shift (operan) / rekam medis / lembar observasi SBAR Bangsal Penyakit Dalam (Melati).',
        'periode_pengumpulan': 'Bulanan / Triwulanan.',
        'pj': 'Kepala Ruang & Katim / Perawat Penanggung Jawab Shift Bangsal Penyakit Dalam (Melati).',
        'capaian_2026': Decimal('84.00'),
        'target_2027': Decimal('95'),
        'sumber_baris': '340-354',
    },
    {
        'nomor': 5,
        'nama_indikator': 'Ketepatan Pelaporan Insiden Keselamatan Pasien (<= 2x24 Jam)',
        'jenis': 'IMU',
        'dimensi_mutu': 'TEPAT_WAKTU',
        'rujukan_regulasi': 'STARKES v5.0; Pedoman Keselamatan Pasien & Manajemen Risiko (struktur ramping tanpa komite sesuai regulasi terbaru).',
        'definisi_operasional': 'Ketepatan waktu pelaporan setiap insiden keselamatan pasien (Kejadian Tidak Diharapkan / KTD, Kejadian Nyaris Cedera / KNC, Kejadian Tidak Cedera / KTC, Kondisi Potensial Cedera / KPC) yang terjadi di Bangsal Penyakit Dalam (Melati) kepada unit pengelola mutu/risiko rumah sakit dalam batas waktu maksimal 2 x 24 jam (48 jam) sejak insiden diketahui.',
        'tujuan': 'Memastikan percepatan investigasi, analisis akar masalah (RCA/investigasi sederhana), dan tindak lanjut perbaikan sistem agar insiden berulang dapat dicegah.',
        'numerator': 'Jumlah insiden keselamatan pasien di Bangsal Penyakit Dalam (Melati) yang dilaporkan tepat waktu dalam <= 2 x 24 jam sejak kejadian diketahui.',
        'denominator': 'Jumlah seluruh insiden keselamatan pasien yang terjadi/ditemukan di Bangsal Penyakit Dalam (Melati) pada periode yang sama (jika tidak ada insiden, dicatat sesuai ketentuan pelaporan nihil/0 kejadian).',
        'sumber_data': 'Formulir / sistem pelaporan Insiden Keselamatan Pasien (IKP) dan logbook insiden Bangsal Penyakit Dalam (Melati).',
        'periode_pengumpulan': 'Setiap kejadian (maksimal <= 2x24 jam) dan direkapitulasi bulanan/triwulanan.',
        'pj': 'Kepala Ruang Bangsal Penyakit Dalam (Melati) berkoordinasi dengan unit pengelola mutu/risiko rumah sakit.',
        'capaian_2026': Decimal('92.86'),
        'target_2027': Decimal('100'),
        'sumber_baris': '355-369',
    },
)


class Command(BaseCommand):
    help = 'Seed 5 indikator contoh Master Kamus Indikator untuk BANGSAL-INTERNA (opsional, idempoten).'

    def handle(self, *args, **options):
        unit = UnitKerja.objects.filter(code=UNIT_CODE).first()
        if unit is None:
            self.stdout.write(self.style.WARNING(
                f'Unit kerja {UNIT_CODE} belum ada; tidak ada indikator contoh yang dibuat.'))
            return

        dibuat = dilengkapi = 0
        with transaction.atomic():
            for data in KAMUS_CONTOH:
                ind, baru, diisi = self._indikator(unit, data)
                dibuat += baru
                dilengkapi += diisi
                self._capaian_dan_target(ind, data)

        self.stdout.write(self.style.SUCCESS(
            f'{len(KAMUS_CONTOH)} indikator contoh siap '
            f'({dibuat} dibuat, {dilengkapi} dilengkapi profilnya).'))

    def _kanonik(self, data):
        """INM kanonik (INM-01) untuk entri INM; None bila tidak ada atau namanya tidak cocok."""
        if data['jenis'] != 'INM':
            return None
        kanonik = IndikatorMutu.objects.filter(
            kode_indikator=KODE_INM_KANONIK, inm_induk__isnull=True).first()
        if kanonik is None or NAMA_KANONIK not in kanonik.nama_indikator.casefold():
            return None
        return kanonik

    def _cari(self, unit, data, kode, kanonik):
        ind = (IndikatorMutu.objects.filter(unit=unit, nama_indikator=data['nama_indikator']).first()
               or IndikatorMutu.objects.filter(kode_indikator=kode).first())
        if ind is not None or data['jenis'] != 'INM':
            return ind
        if kanonik is not None:
            ind = IndikatorMutu.objects.filter(unit=unit, inm_induk=kanonik).order_by('pk').first()
            if ind is not None:
                return ind
        kandidat = IndikatorMutu.objects.filter(unit=unit, jenis__in=('INM', 'NASIONAL'))
        if kanonik is not None:
            kandidat = kandidat.exclude(pk=kanonik.pk)
        for calon in kandidat.order_by('pk'):
            if NAMA_KANONIK in calon.nama_indikator.casefold():
                return calon
        return None

    def _indikator(self, unit, data):
        """Kembalikan (indikator, dibuat 0/1, dilengkapi 0/1)."""
        kode = f'KAMUS-{unit.code}-{data["nomor"]:02d}'
        kanonik = self._kanonik(data)
        ind = self._cari(unit, data, kode, kanonik)
        if ind is None:
            ind = IndikatorMutu.objects.create(
                kode_indikator=kode, unit=unit, nama_indikator=data['nama_indikator'],
                jenis=data['jenis'], dimensi_mutu=data['dimensi_mutu'],
                target_nilai=data['target_2027'], satuan='%',
                tipe_pengukuran='persen', faktor_pengali=100, aktif=True,
                inm_induk=kanonik, **{f: data[f] for f in FIELD_PROFIL})
            return ind, 1, 0

        # Sudah ada: isi hanya yang kosong, tanpa save() agar definisi_diubah_at utuh.
        isi = {f: data[f] for f in FIELD_PROFIL if not getattr(ind, f)}
        if kanonik is not None and ind.inm_induk_id is None and ind.pk != kanonik.pk:
            isi['inm_induk'] = kanonik
        if isi:
            IndikatorMutu.objects.filter(pk=ind.pk).update(**isi)
        return ind, 0, 1 if isi else 0

    def _capaian_dan_target(self, ind, data):
        CapaianTahunanManual.objects.get_or_create(
            indikator=ind, tahun=TAHUN_CAPAIAN,
            defaults={'nilai': data['capaian_2026'], 'sumber': SUMBER_CAPAIAN})
        TargetIndikator.objects.get_or_create(
            indikator=ind, tahun=TAHUN_TARGET, triwulan=0,
            defaults={'nilai': data['target_2027']})
        for tw, nilai in enumerate(TARGET_TRIWULAN.get(data['nomor'], ()), 1):
            TargetIndikator.objects.get_or_create(
                indikator=ind, tahun=TAHUN_TARGET, triwulan=tw, defaults={'nilai': nilai})
