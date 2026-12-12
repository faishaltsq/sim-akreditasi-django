"""Task 4.1: JadwalOperasi (IBS), slot, tiket konsul pra-anestesi, dan permintaan darah."""
from datetime import date, time, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from pasien.ibs_models import JadwalOperasi, KonsulPraAnestesi, PermintaanDarah
from pasien.models import KunjunganPasien, Pasien
from pasien.services.ibs import antrean_ibs, batalkan_jadwal, buat_jadwal
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_bedah_step8 import Langkah8Bedah

BEDAH = 'RAJAL_BEDAH'
HARI = timezone.localdate() + timedelta(days=3)


def data_jadwal(**tambahan):
    data = {
        'tanggal_operasi': HARI, 'jam_mulai': time(8, 0), 'durasi_menit': 60,
        'jenis_ok': 'BERSIH', 'tindakan_nama': 'Herniorafi', 'kode_icd9': '',
        'sisi': 'KANAN', 'lokasi_anatomi': 'Regio inguinal', 'ruang_ok': '',
        'anestesi': 'LOKAL', 'kebutuhan_darah': 'TIDAK_ADA', 'darah_kolf': None,
        'puasa_padat_jam': '', 'puasa_cair_jam': '', 'profilaksis_antibiotik': '',
        'obat_dihentikan': '', 'obat_dilanjutkan': '',
    }
    data.update(tambahan)
    return data


class IbsBase(Langkah8Bedah):
    def klasifikasi(self, kode, kunjungan=None):
        kunjungan = kunjungan or self.visit_b
        from pasien.models import IgdAssessmentWorkflow
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=kunjungan).first()
        save_step(kunjungan.pk, self.dpjp_b, 8,
                  {'klasifikasi_urgensi_bedah': kode, 'indikasi_klasifikasi': 'Indikasi uji.'},
                  wf.version if wf else 0, service_line=BEDAH)

    def pasien_lain(self, no_rm='QA-POLI-BEDAH-2'):
        pasien = Pasien.objects.create(no_rm=no_rm, nama_lengkap='Pasien Bedah Dua',
                                       tanggal_lahir='1975-05-05', jenis_kelamin='P')
        visit = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=f'{no_rm}-K', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b, poliklinik='POLI_BEDAH')
        self._assign_dpjp(visit, self.dpjp_b)
        return visit

    def asesmen_final(self, jadwal, perawat=None, dpjp=None):
        """Asesmen pra-bedah bertanda tangan pengkaji dan DPJP lewat layanan asli (syarat finalisasi daftar periksa)."""
        from pasien.services.asesmen_pra_bedah import simpan_asesmen, tandatangani
        asesmen = simpan_asesmen(jadwal, perawat or self.nurse_b, {'kesimpulan': 'LAIK'})
        tandatangani(asesmen, perawat or self.nurse_b, 'PENGKAJI')
        return tandatangani(asesmen, dpjp or self.dpjp_b, 'DPJP')

    def jadwalkan(self, kunjungan=None, user=None, **tambahan):
        return buat_jadwal(kunjungan or self.visit_b, user or self.dpjp_b, data_jadwal(**tambahan))


class SyaratPenjadwalanTest(IbsBase):
    def test_tanpa_klasifikasi_operatif_ditolak(self):
        with self.assertRaises(ValidationError):
            self.jadwalkan()

    def test_konservatif_dan_minor_ditolak(self):
        for kode in ('KONSERVATIF', 'BEDAH_MINOR'):
            with self.subTest(kode):
                self.klasifikasi(kode)
                with self.assertRaises(ValidationError):
                    self.jadwalkan()

    def test_urgensi_jadwal_diturunkan_dari_klasifikasi(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.assertEqual(self.jadwalkan().urgensi, 'ELEKTIF')

    def test_cito_menghasilkan_urgensi_cito(self):
        self.klasifikasi('OPERASI_CITO')
        self.assertEqual(self.jadwalkan().urgensi, 'CITO')

    def test_hanya_dpjp_dapat_menjadwalkan(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        with self.assertRaises(PermissionDenied):
            self.jadwalkan(user=self.nurse_b)

    def test_kunjungan_jantung_ditolak(self):
        with self.assertRaises((ValidationError, PermissionDenied)):
            buat_jadwal(self.visit, self.dpjp_user, data_jadwal())

    def test_durasi_harus_positif(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        for durasi in (0, -30, None):
            with self.subTest(durasi):
                with self.assertRaises(ValidationError):
                    self.jadwalkan(durasi_menit=durasi)
        self.assertEqual(JadwalOperasi.objects.count(), 0)

    def test_tanggal_elektif_tidak_boleh_lampau(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        with self.assertRaises(ValidationError):
            self.jadwalkan(tanggal_operasi=timezone.localdate() - timedelta(days=1))

    def test_nama_tindakan_wajib(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        with self.assertRaises(ValidationError):
            self.jadwalkan(tindakan_nama='  ')

    def test_pilihan_di_luar_dokumen_ditolak(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        for kunci, nilai in (('jenis_ok', 'STERIL'), ('anestesi', 'HIPNOSIS'),
                             ('sisi', 'ATAS'), ('kebutuhan_darah', 'FFP')):
            with self.subTest(kunci):
                with self.assertRaises(ValidationError):
                    self.jadwalkan(**{kunci: nilai})


class JadwalGandaTest(IbsBase):
    def setUp(self):
        self.klasifikasi('OPERASI_ELEKTIF')

    def test_satu_jadwal_aktif_per_kunjungan(self):
        self.jadwalkan()
        with self.assertRaises(ValidationError):
            self.jadwalkan(jam_mulai=time(13, 0))
        self.assertEqual(JadwalOperasi.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_constraint_basis_data_menolak_dua_jadwal_aktif(self):
        from django.db import IntegrityError, transaction
        self.jadwalkan()
        with self.assertRaises(IntegrityError), transaction.atomic():
            JadwalOperasi.objects.create(
                kunjungan=self.visit_b, urgensi='ELEKTIF', jenis_ok='BERSIH', tindakan_nama='X',
                durasi_menit=30, tanggal_operasi=HARI, jam_mulai=time(15, 0), anestesi='LOKAL',
                kebutuhan_darah='TIDAK_ADA', status='TERJADWAL', dibuat_oleh=self.dpjp_b)

    def test_jadwal_dapat_dibuat_ulang_setelah_dibatalkan(self):
        jadwal = self.jadwalkan()
        batalkan_jadwal(jadwal, self.dpjp_b, 'Pasien menunda')
        jadwal.refresh_from_db()
        self.assertEqual(jadwal.status, 'BATAL')
        baru = self.jadwalkan(jam_mulai=time(10, 0))
        self.assertEqual(baru.status, 'TERJADWAL')
        self.assertEqual(JadwalOperasi.objects.filter(kunjungan=self.visit_b).count(), 2)

    def test_pasien_sama_tidak_dapat_berada_di_dua_operasi_yang_bertumpuk(self):
        self.jadwalkan(jam_mulai=time(8, 0), durasi_menit=90)
        kunjungan_lain = KunjunganPasien.objects.create(
            pasien=self.patient_b, no_kunjungan='QA-BDH-LAIN', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b, poliklinik='POLI_BEDAH')
        self._assign_dpjp(kunjungan_lain, self.dpjp_b)
        self.klasifikasi('OPERASI_ELEKTIF', kunjungan_lain)
        with self.assertRaises(ValidationError):
            self.jadwalkan(kunjungan_lain, jam_mulai=time(9, 0))
        self.jadwalkan(kunjungan_lain, jam_mulai=time(9, 30))

    def test_ruang_ok_yang_sama_tidak_dapat_bertumpuk_untuk_dua_elektif(self):
        self.jadwalkan(ruang_ok='OK-1', jam_mulai=time(8, 0), durasi_menit=60)
        lain = self.pasien_lain()
        self.klasifikasi('OPERASI_ELEKTIF', lain)
        with self.assertRaises(ValidationError):
            self.jadwalkan(lain, ruang_ok='OK-1', jam_mulai=time(8, 30))
        self.jadwalkan(lain, ruang_ok='OK-2', jam_mulai=time(8, 30))
        self.assertEqual(JadwalOperasi.objects.exclude(status='BATAL').count(), 2)

    def test_slot_berurutan_tanpa_tumpang_tindih_diterima(self):
        self.jadwalkan(ruang_ok='OK-1', jam_mulai=time(8, 0), durasi_menit=60)
        lain = self.pasien_lain()
        self.klasifikasi('OPERASI_ELEKTIF', lain)
        self.jadwalkan(lain, ruang_ok='OK-1', jam_mulai=time(9, 0))


class CitoTidakMenghapusElektifTest(IbsBase):
    def setUp(self):
        self.klasifikasi('OPERASI_ELEKTIF')

    def test_cito_di_slot_elektif_diterima_dan_elektif_tetap_aktif(self):
        elektif = self.jadwalkan(ruang_ok='OK-1', jam_mulai=time(8, 0), durasi_menit=120)
        lain = self.pasien_lain()
        self.klasifikasi('OPERASI_CITO', lain)
        cito = self.jadwalkan(lain, ruang_ok='OK-1', jam_mulai=time(9, 0),
                              tanggal_operasi=HARI)
        elektif.refresh_from_db()
        self.assertEqual(elektif.status, 'TERJADWAL')
        self.assertEqual(cito.urgensi, 'CITO')
        self.assertEqual([j.pk for j in cito.bentrok_elektif], [elektif.pk])

    def test_dua_cito_di_ruang_dan_jam_sama_ditolak(self):
        self.klasifikasi('OPERASI_CITO')
        self.jadwalkan(ruang_ok='OK-1', jam_mulai=time(8, 0), durasi_menit=60)
        lain = self.pasien_lain()
        self.klasifikasi('OPERASI_CITO', lain)
        with self.assertRaises(ValidationError):
            self.jadwalkan(lain, ruang_ok='OK-1', jam_mulai=time(8, 30))

    def test_antrean_mendahulukan_cito_tanpa_membuang_elektif(self):
        elektif = self.jadwalkan(jam_mulai=time(8, 0))
        lain = self.pasien_lain()
        self.klasifikasi('OPERASI_CITO', lain)
        cito = self.jadwalkan(lain, jam_mulai=time(14, 0))
        urutan = [j.pk for j in antrean_ibs()]
        self.assertEqual(urutan, [cito.pk, elektif.pk])

    def test_antrean_tidak_memuat_jadwal_batal(self):
        jadwal = self.jadwalkan()
        batalkan_jadwal(jadwal, self.dpjp_b, 'Batal')
        self.assertEqual(list(antrean_ibs()), [])


class TiketTurunanTest(IbsBase):
    def setUp(self):
        self.klasifikasi('OPERASI_ELEKTIF')

    def test_anestesi_lokal_tidak_membuat_tiket(self):
        jadwal = self.jadwalkan(anestesi='LOKAL')
        self.assertFalse(KonsulPraAnestesi.objects.filter(jadwal=jadwal).exists())

    def test_anestesi_selain_lokal_membuat_tiket_konsul_pra_anestesi(self):
        for anestesi in ('REGIONAL', 'GA', 'SEDASI'):
            with self.subTest(anestesi):
                lain = self.pasien_lain(f'QA-AN-{anestesi}')
                self.klasifikasi('OPERASI_ELEKTIF', lain)
                jadwal = self.jadwalkan(lain, anestesi=anestesi, jam_mulai=time(7, 0))
                tiket = KonsulPraAnestesi.objects.get(jadwal=jadwal)
                self.assertEqual(tiket.status, 'MENUNGGU')

    def test_membatalkan_jadwal_membatalkan_tiket_dan_permintaan_darah(self):
        jadwal = self.jadwalkan(anestesi='GA', kebutuhan_darah='PRC', darah_kolf=2)
        batalkan_jadwal(jadwal, self.dpjp_b, 'Batal')
        self.assertEqual(KonsulPraAnestesi.objects.get(jadwal=jadwal).status, 'BATAL')
        self.assertEqual(PermintaanDarah.objects.get(jadwal=jadwal).status, 'BATAL')

    def test_tanpa_kebutuhan_darah_tidak_ada_permintaan(self):
        jadwal = self.jadwalkan(kebutuhan_darah='TIDAK_ADA')
        self.assertFalse(PermintaanDarah.objects.filter(jadwal=jadwal).exists())

    def test_kebutuhan_darah_membuat_permintaan_ke_unit_transfusi(self):
        for jenis in ('PRC', 'WB', 'TC'):
            with self.subTest(jenis):
                lain = self.pasien_lain(f'QA-DR-{jenis}')
                self.klasifikasi('OPERASI_ELEKTIF', lain)
                jadwal = self.jadwalkan(lain, kebutuhan_darah=jenis, darah_kolf=2,
                                        jam_mulai=time(6, 0))
                permintaan = PermintaanDarah.objects.get(jadwal=jadwal)
                self.assertEqual((permintaan.jenis, permintaan.jumlah_kolf, permintaan.status),
                                 (jenis, 2, 'MENUNGGU'))

    def test_kebutuhan_darah_menuntut_jumlah_kolf_positif(self):
        for kolf in (None, 0, -1):
            with self.subTest(kolf):
                with self.assertRaises(ValidationError):
                    self.jadwalkan(kebutuhan_darah='PRC', darah_kolf=kolf)
        self.assertEqual(JadwalOperasi.objects.count(), 0)

    def test_jumlah_kolf_tanpa_kebutuhan_darah_ditolak(self):
        with self.assertRaises(ValidationError):
            self.jadwalkan(kebutuhan_darah='TIDAK_ADA', darah_kolf=2)

    def test_kegagalan_validasi_tidak_meninggalkan_tiket_setengah_jadi(self):
        with self.assertRaises(ValidationError):
            self.jadwalkan(anestesi='GA', kebutuhan_darah='PRC', darah_kolf=None)
        self.assertEqual(KonsulPraAnestesi.objects.count(), 0)
        self.assertEqual(PermintaanDarah.objects.count(), 0)
