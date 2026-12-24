import datetime as dt
import json
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from akreditasi.proker_models import DataUnitTahunan
from akreditasi.proker_services import data_unit
from akreditasi.proker_services.data_unit import (
    KELOMPOK_DATA, MANUAL_PER_KELOMPOK, SKEMA_MANUAL, ambil_data_unit, segarkan_data_unit,
    simpan_manual,
)
from akreditasi.proker_teks import LABEL_MANUAL
from akreditasi.proker_services.insiden import rekap_insiden
from akreditasi.risiko_models import IndikatorMutu, InsidenKeselamatan, RisikoUnit
from akreditasi.tests_utils import make_kunjungan, make_pasien, make_unit
from pasien.models import DiagnosisKunjungan

TAHUN = 2025


def _dt(bulan, hari, tahun=TAHUN):
    return timezone.make_aware(dt.datetime(tahun, bulan, hari, 10, 0))


class DataUnitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('BANGSAL-D', 'Bangsal D', level=4)
        cls.anak = make_unit('BANGSAL-D1', 'Sub D', level=5, parent=cls.unit)
        cls.lain = make_unit('LAIN-D', 'Unit Lain', level=4)
        cls.pasien = make_pasien('RM-D1', 'Pasien D')
        cls.n = 0

    def _kunj(self, unit=None, tanggal=None, status='PULANG'):
        self.n += 1
        return make_kunjungan(
            self.pasien, f'KD-{self.n}', jenis='RANAP',
            tanggal_masuk=tanggal or _dt(3, 3), unit_kerja=unit or self.unit, status=status)

    def _dx(self, kunj, kode, nama='Dx', **kw):
        return DiagnosisKunjungan.objects.create(
            kunjungan=kunj, kode=kode, nama=nama, mode='MANUAL', **kw)

    def test_kelompok_data_lima_judul_persis(self):
        teks = (Path(settings.BASE_DIR) / 'docs/sumber/2026-12-12-kutipan-proker-v5.md'
                ).read_text(encoding='utf-8').splitlines()
        judul = [b.split(':')[0].strip() for b in teks[78:83]]
        self.assertEqual([j for _, j in KELOMPOK_DATA], judul)
        self.assertEqual([k for k, _ in KELOMPOK_DATA], [
            'profil_produktivitas', 'mutu_keselamatan', 'sdm', 'sarpras_logistik',
            'risiko_umpan_balik'])

    def test_segarkan_mengisi_kelompok_data(self):
        obj = segarkan_data_unit(self.unit, TAHUN)
        for kunci in ('kapasitas', 'diagnosis_top10', 'sdm', 'insiden',
                      'baseline_indikator', 'risiko_per_level', 'survei'):
            self.assertIn(kunci, obj.otomatis)
        self.assertEqual(set(obj.otomatis['kapasitas']), {'tahunan', 'bulanan'})
        self.assertEqual(len(obj.otomatis['kapasitas']['bulanan']), 12)
        self.assertEqual(obj.otomatis['survei'], {})
        self.assertIsNotNone(obj.disegarkan_at)
        json.dumps(obj.otomatis)
        # idempoten: tidak membuat baris kedua
        segarkan_data_unit(self.unit, TAHUN)
        self.assertEqual(DataUnitTahunan.objects.count(), 1)

    def test_diagnosis_top10_urut_dan_batas_10(self):
        for i in range(12):
            for _ in range(i + 1):
                self._dx(self._kunj(), f'A{i:02d}', f'Nama {i}', is_primary=True)
        top = segarkan_data_unit(self.unit, TAHUN).otomatis['diagnosis_top10']
        self.assertEqual(len(top), 10)
        jumlah = [t['jumlah'] for t in top]
        self.assertEqual(jumlah, sorted(jumlah, reverse=True))
        self.assertEqual(top[0], {'kode': 'A11', 'nama': 'Nama 11', 'jumlah': 12})
        self.assertEqual(set(top[0]), {'kode', 'nama', 'jumlah'})

    def test_diagnosis_utama_cakupan_dan_tahun(self):
        k1, k2 = self._kunj(), self._kunj(unit=self.anak)
        self._dx(k1, 'B01', is_primary=True)
        self._dx(k1, 'B02', is_primary=False)           # sekunder: tidak dihitung
        self._dx(k2, 'B01', is_primary=True)            # anak termasuk cakupan
        self._dx(self._kunj(unit=self.lain), 'B01', is_primary=True)        # unit lain
        self._dx(self._kunj(tanggal=_dt(3, 3, TAHUN - 1)), 'B01', is_primary=True)  # tahun lain
        self._dx(self._kunj(status='BATAL'), 'B01', is_primary=True)        # batal
        top = segarkan_data_unit(self.unit, TAHUN).otomatis['diagnosis_top10']
        self.assertEqual([(t['kode'], t['jumlah']) for t in top], [('B01', 2)])

    def test_sdm_tersedia_dan_fallback(self):
        from sdm.models.pegawai import Pegawai, PenempatanPegawai
        peg = Pegawai.objects.create(nama_lengkap='X', kategori='PPA', profesi='Perawat')
        PenempatanPegawai.objects.create(
            pegawai=peg, unit_kerja=self.anak, tanggal_mulai=dt.date(2020, 1, 1), alokasi_fte=1)
        off = Pegawai.objects.create(nama_lengkap='Y', kategori='PPA', profesi='Perawat',
                                     status='NONAKTIF')
        PenempatanPegawai.objects.create(
            pegawai=off, unit_kerja=self.unit, tanggal_mulai=dt.date(2020, 1, 1), alokasi_fte=1)
        sdm = segarkan_data_unit(self.unit, TAHUN).otomatis['sdm']
        self.assertTrue(sdm['tersedia'])
        self.assertEqual(sdm['total'], 1)
        self.assertEqual(sdm['per_profesi'], {'Perawat': 1})
        from unittest import mock
        with mock.patch.dict('sys.modules', {'sdm.models.pegawai': None}):
            self.assertEqual(data_unit._sdm(self.unit), {'tersedia': False})

    def test_sdm_pegawai_pindahan_dan_dua_penempatan_dihitung_sekali(self):
        from sdm.models.pegawai import Pegawai, PenempatanPegawai
        mulai = dt.date(2020, 1, 1)
        pindahan = Pegawai.objects.create(nama_lengkap='P', kategori='PPA', profesi='Perawat')
        PenempatanPegawai.objects.create(  # lama, sudah berakhir di unit lain
            pegawai=pindahan, unit_kerja=self.lain, tanggal_mulai=mulai,
            tanggal_selesai=dt.date(2021, 1, 1), alokasi_fte=1)
        PenempatanPegawai.objects.create(
            pegawai=pindahan, unit_kerja=self.unit, tanggal_mulai=dt.date(2021, 1, 2),
            alokasi_fte=1)
        ganda = Pegawai.objects.create(nama_lengkap='G', kategori='PPA', profesi='Bidan')
        for u in (self.unit, self.anak):
            PenempatanPegawai.objects.create(
                pegawai=ganda, unit_kerja=u, tanggal_mulai=mulai, alokasi_fte=0.5)
        selesai = Pegawai.objects.create(nama_lengkap='S', kategori='PPA', profesi='Perawat')
        PenempatanPegawai.objects.create(  # sudah berakhir di unit ini
            pegawai=selesai, unit_kerja=self.unit, tanggal_mulai=mulai,
            tanggal_selesai=dt.date(2021, 1, 1), alokasi_fte=1)
        sdm = segarkan_data_unit(self.unit, TAHUN).otomatis['sdm']
        self.assertEqual(sdm['total'], 2)
        self.assertEqual(sdm['per_profesi'], {'Perawat': 1, 'Bidan': 1})

    def test_baseline_indikator_none_bila_tanpa_data(self):
        IndikatorMutu.objects.create(
            nama_indikator='Ind X', kode_indikator='IND-X', unit=self.anak,
            target_nilai=90)
        base = segarkan_data_unit(self.unit, TAHUN).otomatis['baseline_indikator']
        self.assertEqual(base, [{'kode': 'IND-X', 'nama': 'Ind X', 'capaian': None}])

    def test_risiko_per_level_lima_tingkat(self):
        hasil = segarkan_data_unit(self.unit, TAHUN).otomatis['risiko_per_level']
        self.assertEqual(list(hasil), ['SANGAT_TINGGI', 'TINGGI', 'SEDANG', 'RENDAH',
                                       'SANGAT_RENDAH'])
        self.assertEqual(sum(hasil.values()), 0)

    def test_rekap_urutan_baku_dan_k3_baca_saja(self):
        for jenis in ('KNC', 'KNC', 'SENTINEL'):
            InsidenKeselamatan.objects.create(
                unit=self.anak, tanggal_kejadian=dt.date(TAHUN, 5, 1), jenis_insiden=jenis,
                tingkat_keparahan='TIDAK_CEDERA', lokasi_kejadian='x', deskripsi_kejadian='x')
        InsidenKeselamatan.objects.create(  # tahun lain
            unit=self.unit, tanggal_kejadian=dt.date(TAHUN - 1, 5, 1), jenis_insiden='KNC',
            tingkat_keparahan='TIDAK_CEDERA', lokasi_kejadian='x', deskripsi_kejadian='x')
        from sdm.models.k3 import InsidenK3Pegawai
        from sdm.models.pegawai import Pegawai
        peg = Pegawai.objects.create(nama_lengkap='K', kategori='PPA')
        InsidenK3Pegawai.objects.create(
            employee=peg, unit_kerja=self.unit, kategori='LAINNYA',
            tanggal=dt.date(TAHUN, 2, 2), deskripsi='x')
        n_k3 = InsidenK3Pegawai.objects.count()
        hasil = rekap_insiden(self.unit, TAHUN)
        self.assertEqual(list(hasil), ['KPC', 'KNC', 'KTC', 'KTD', 'SENTINEL', 'K3'])
        self.assertEqual(hasil, {'KPC': 0, 'KNC': 2, 'KTC': 0, 'KTD': 0, 'SENTINEL': 1, 'K3': 1})
        self.assertEqual(InsidenK3Pegawai.objects.count(), n_k3)
        self.assertEqual(segarkan_data_unit(self.unit, TAHUN).otomatis['insiden'], hasil)

    def test_simpan_manual_membuang_kunci_asing(self):
        obj = segarkan_data_unit(self.unit, TAHUN)
        simpan_manual(obj, {'keluhan': '  lambat  ', 'asing': 'x', 'pasien_per_shift': 5})
        obj.refresh_from_db()
        self.assertEqual(obj.manual, {'keluhan': 'lambat', 'pasien_per_shift': '5'})

    def test_setiap_kunci_punya_label_dan_kelompok(self):
        self.assertEqual(list(MANUAL_PER_KELOMPOK), [k for k, _ in KELOMPOK_DATA])
        self.assertEqual(MANUAL_PER_KELOMPOK, {
            'profil_produktivitas': (
                'ketergantungan_pasien', 'pasien_per_shift', 'rasio_perawat_pasien',
                'pasien_risiko_tinggi', 'alur_masuk_keluar'),
            'mutu_keselamatan': ('kepatuhan_asuhan',),
            'sdm': ('budaya_keselamatan', 'kompetensi_pelatihan', 'absensi_turnover'),
            'sarpras_logistik': (
                'kondisi_alat', 'bmhp_apd_linen', 'fasilitas_mfk', 'obat_high_alert_lasa'),
            'risiko_umpan_balik': (
                'keluhan', 'catatan_rtm_sebelumnya', 'indeks_kepuasan', 'kegagalan_edukasi'),
        })
        gabungan = tuple(k for isi in MANUAL_PER_KELOMPOK.values() for k in isi)
        self.assertEqual(SKEMA_MANUAL, gabungan)
        self.assertEqual(len(set(gabungan)), len(gabungan))
        self.assertEqual(set(LABEL_MANUAL), set(gabungan))
        baru = {
            'pasien_risiko_tinggi': 'Pasien risiko tinggi',
            'alur_masuk_keluar': 'Alur masuk dan keluar pasien',
            'kepatuhan_asuhan': 'Kepatuhan asesmen, CP/SAK/SPO, dan kelengkapan CPPT',
            'kompetensi_pelatihan': 'Kompetensi, pelatihan, dan kredensial',
            'absensi_turnover': 'Absensi, lembur, rotasi, dan turnover',
            'obat_high_alert_lasa': 'Pengelolaan obat high-alert dan LASA',
            'indeks_kepuasan': 'Indeks kepuasan pasien/keluarga',
            'kegagalan_edukasi': 'Tingkat kegagalan edukasi',
            'bmhp_apd_linen': 'Logistik: BMHP, APD, dan linen',
        }
        self.assertEqual({k: LABEL_MANUAL.get(k) for k in baru}, baru)

    def test_kunci_lama_dipertahankan(self):
        lama = (
            'ketergantungan_pasien', 'pasien_per_shift', 'rasio_perawat_pasien', 'kondisi_alat',
            'bmhp_apd_linen', 'fasilitas_mfk', 'budaya_keselamatan', 'keluhan',
            'catatan_rtm_sebelumnya')
        self.assertLessEqual(set(lama), set(SKEMA_MANUAL))

    def test_simpan_sebagian_tidak_menghapus_isian_lain(self):
        obj = DataUnitTahunan.objects.create(
            unit=self.unit, tahun=TAHUN,
            manual={'keluhan': 'lama', 'kondisi_alat': 'baik', 'asing': 'x'})
        basi = DataUnitTahunan.objects.get(pk=obj.pk)
        simpan_manual(obj, {'indeks_kepuasan': ' 80 ', 'keluhan': None})
        # Objek yang dibaca sebelum simpanan pertama tidak boleh menimpa isian orang lain.
        simpan_manual(basi, {'kegagalan_edukasi': '5%'})
        harapan = {'keluhan': 'lama', 'kondisi_alat': 'baik', 'indeks_kepuasan': '80',
                   'kegagalan_edukasi': '5%'}
        self.assertEqual(basi.manual, harapan)
        obj.refresh_from_db()
        self.assertEqual(obj.manual, harapan)
        simpan_manual(obj, {'keluhan': '   '})
        obj.refresh_from_db()
        self.assertEqual(obj.manual, {**harapan, 'keluhan': ''})

    def test_ambil_tidak_membuat_baris(self):
        self.assertIsNone(ambil_data_unit(self.unit, TAHUN))
        self.assertEqual(DataUnitTahunan.objects.count(), 0)
        obj = segarkan_data_unit(self.unit, TAHUN)
        self.assertEqual(ambil_data_unit(self.unit, TAHUN), obj)
