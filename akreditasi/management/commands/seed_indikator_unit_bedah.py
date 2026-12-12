"""Seed delapan indikator mutu unit Poli Spesialis Bedah (IMU-POLBED-01 sampai 08).

Data disalin dari tabel Bab V pada ``docs/sumber/2026-12-12-kutipan-bedah-v23.md``
(baris 569 dst) dan spec B1 (target, arah). Target dokumen berbentuk rentang;
bawaan memakai batas paling minimal [konfirmasi].

Perintah idempoten dan tidak menimpa ubahan pengguna:

- Indikator dicocokkan lewat ``kode_indikator``. Baris yang belum ada dibuat
  lengkap (termasuk target dan arah).
- Baris yang sudah ada tidak diubah target, arah, tipe, atau faktornya. Dari
  profil hanya field yang masih kosong yang diisi (definisi, sumber data,
  metode pengumpulan, populasi/sampel).
- ``CatatanIndikator`` tidak disentuh.

Task 1.3 membaca IMU-POLBED-02, -04, dan -05 lewat kode ``INDIKATOR_BEDAH``.
"""
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from akreditasi.models import UnitKerja
from akreditasi.risiko_models import IndikatorMutu

UNIT_CODE = 'POLI-BEDAH'
PJ = 'Kepala Unit Poli Spesialis Bedah'

#: Field profil yang diisi saat indikator dibuat dan dilengkapi bila masih kosong.
FIELD_PROFIL = ('definisi_operasional', 'sumber_data', 'metode_pengumpulan', 'populasi_sampel')

INDIKATOR_BEDAH = (
    {
        'kode_indikator': 'IMU-POLBED-01',
        'nama_indikator': 'Ketepatan Jam Buka Pelayanan Rawat Jalan',
        'definisi_operasional': 'Persentase poliklinik/layanan rawat jalan yang buka tepat waktu sesuai jadwal yang ditetapkan.',
        'sumber_data': 'Bulanan / Log kehadiran & jadwal layanan',
        'dimensi_mutu': 'TEPAT_WAKTU',
        'numerator': 'Poliklinik/layanan rawat jalan yang buka tepat waktu sesuai jadwal',
        'denominator': 'Seluruh poliklinik/layanan rawat jalan yang dijadwalkan',
        'target_nilai': Decimal('80'),
        'arah_target': 'MIN',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
    {
        'kode_indikator': 'IMU-POLBED-02',
        'nama_indikator': 'Waktu Tunggu Rawat Jalan',
        'definisi_operasional': 'Rata-rata waktu tunggu pasien sejak mendaftar/check-in hingga diperiksa dokter spesialis sesuai ketentuan unit.',
        'sumber_data': 'Bulanan / SIMRS & rekam medis',
        'dimensi_mutu': 'TEPAT_WAKTU',
        'numerator': 'Σ menit registrasi selesai sampai CPPT pertama SIGNED',
        'denominator': 'Kunjungan POLI-BEDAH selesai dengan waktu tunggu terukur',
        'populasi_sampel': 'Kunjungan POLI-BEDAH selesai dengan waktu tunggu terukur',
        'target_nilai': Decimal('60'),
        'arah_target': 'MAX',
        'satuan': 'menit',
        'tipe_pengukuran': 'rate_absolut',
        'faktor_pengali': 1,
    },
    {
        'kode_indikator': 'IMU-POLBED-03',
        'nama_indikator': 'Kepatuhan Identifikasi Pasien',
        'definisi_operasional': 'Persentase pelaksanaan identifikasi pasien (minimal 2 identitas) sebelum pemberian obat, tindakan/prosedur, atau pemeriksaan.',
        'sumber_data': 'Bulanan / Observasi & ceklis mutu',
        'dimensi_mutu': 'AMAN',
        'numerator': 'Pelaksanaan identifikasi pasien (minimal 2 identitas) yang sesuai ketentuan',
        'denominator': 'Seluruh pemberian obat, tindakan/prosedur, atau pemeriksaan yang diamati',
        'target_nilai': Decimal('100'),
        'arah_target': 'MIN',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
    {
        'kode_indikator': 'IMU-POLBED-04',
        'nama_indikator': 'Kepatuhan Informed Consent Tindakan Bedah Minor',
        'definisi_operasional': 'Persentase tindakan bedah minor/invasif yang memiliki dokumen informed consent lengkap dan terisi sebelum tindakan.',
        'sumber_data': 'Bulanan / Audit rekam medis & status tindakan',
        'metode_pengumpulan': 'Consent dan tindakan dicatat pada pengiriman yang sama, sehingga urutan waktunya (consent sebelum tindakan) tidak dapat dibuktikan lebih jauh.',
        'dimensi_mutu': 'BERPUSAT_PASIEN',
        'numerator': 'Tindakan invasif dengan informed consent tercatat',
        'denominator': 'Seluruh tindakan invasif',
        'target_nilai': Decimal('100'),
        'arah_target': 'MIN',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
    {
        'kode_indikator': 'IMU-POLBED-05',
        'nama_indikator': 'Kepatuhan Kelengkapan CPPT & Rekam Medis',
        'definisi_operasional': 'Persentase catatan asuhan/kunjungan pasien yang terisi lengkap, jelas, dan tepat waktu oleh PPA.',
        'sumber_data': 'Bulanan / Audit rekam medis/RME',
        'dimensi_mutu': 'EFEKTIF',
        'numerator': 'CPPT terverifikasi DPJP ≤ 24 jam',
        'denominator': 'Seluruh CPPT kunjungan selesai',
        'target_nilai': Decimal('80'),
        'arah_target': 'MIN',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
    {
        'kode_indikator': 'IMU-POLBED-06',
        'nama_indikator': 'Kepatuhan Kebersihan Tangan (Hand Hygiene) & PPI',
        'definisi_operasional': 'Persentase peluang kebersihan tangan yang dilakukan sesuai 5 momen dan prosedur PPI oleh petugas di area rawat jalan/tindakan.',
        'sumber_data': 'Bulanan / Surveilans PPI & observasi unit',
        'dimensi_mutu': 'AMAN',
        'numerator': 'Peluang kebersihan tangan yang dilakukan sesuai 5 momen dan prosedur PPI',
        'denominator': 'Seluruh peluang kebersihan tangan yang diamati',
        'target_nilai': Decimal('85'),
        'arah_target': 'MIN',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
    {
        'kode_indikator': 'IMU-POLBED-07',
        'nama_indikator': 'Kejadian Tidak Diharapkan / Infeksi Luka Pasca-Tindakan Minor',
        'definisi_operasional': 'Angka kejadian komplikasi/infeksi luka atau insiden keselamatan pasien terkait tindakan bedah minor rawat jalan.',
        'sumber_data': 'Bulanan / Laporan insiden & evaluasi kontrol',
        'dimensi_mutu': 'AMAN',
        'numerator': 'Kejadian komplikasi/infeksi luka atau insiden keselamatan pasien terkait tindakan bedah minor',
        'denominator': 'Seluruh tindakan bedah minor rawat jalan',
        'target_nilai': Decimal('0'),
        'arah_target': 'MAX',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
    {
        'kode_indikator': 'IMU-POLBED-08',
        'nama_indikator': 'Kepuasan Pasien Rawat Jalan',
        'definisi_operasional': 'Persentase pasien rawat jalan yang menyatakan puas terhadap layanan pendaftaran, klinis, dan fasilitas unit.',
        'sumber_data': 'Bulanan / Triwulanan: Survei kepuasan pasien',
        'dimensi_mutu': 'BERPUSAT_PASIEN',
        'numerator': 'Pasien rawat jalan yang menyatakan puas terhadap layanan pendaftaran, klinis, dan fasilitas unit',
        'denominator': 'Seluruh pasien rawat jalan yang disurvei',
        'target_nilai': Decimal('80'),
        'arah_target': 'MIN',
        'satuan': '%',
        'tipe_pengukuran': 'persen',
        'faktor_pengali': 100,
    },
)


class Command(BaseCommand):
    help = 'Seed delapan indikator mutu unit Poli Spesialis Bedah (IMU-POLBED-01 sampai 08).'

    def handle(self, *args, **options):
        unit = UnitKerja.objects.filter(code=UNIT_CODE).first()
        if unit is None:
            raise CommandError('Unit kerja POLI-BEDAH belum ada.')

        with transaction.atomic():
            for data in INDIKATOR_BEDAH:
                self._seed_satu(unit, data)

        self.stdout.write(self.style.SUCCESS(
            f'{len(INDIKATOR_BEDAH)} indikator mutu unit Poli Bedah siap.'))

    def _seed_satu(self, unit, data):
        kode = data['kode_indikator']
        isi = {
            **data,
            'unit': unit,
            'jenis': 'IMU',
            'aktif': True,
            'pj': PJ,
        }
        ind, dibuat = IndikatorMutu.objects.get_or_create(kode_indikator=kode, defaults=isi)
        if dibuat:
            return

        # Baris sudah ada: lengkapi hanya profil yang masih kosong.
        lengkapi = []
        for field in FIELD_PROFIL:
            if field in data and not getattr(ind, field):
                setattr(ind, field, data[field])
                lengkapi.append(field)
        if lengkapi:
            ind.save(update_fields=lengkapi)
