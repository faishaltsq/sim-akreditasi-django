"""Task 2.2: layanan asesmen pra-bedah (DOC-BED-01) dan usulan status puasa."""
from datetime import datetime, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.ibs_models import AsesmenPraBedah
from pasien.services.asesmen_pra_bedah import (
    PUASA_CAIR_MIN_JAM, PUASA_PADAT_MIN_JAM, simpan_asesmen, tandatangani, usulan_puasa, usulan_puasa_asesmen,
)
from pasien.services.ibs import batalkan_jadwal
from pasien.tests_ibs_models import IbsBase


class PrabedahBase(IbsBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.kasir_b = cls._account('kasir_prabedah', 'PEREKAM_MEDIS', cls.unit_b)

    def setUp(self):
        super().setUp()
        self.klasifikasi('OPERASI_ELEKTIF')
        self.jadwal = self.jadwalkan()

    def rencana(self):
        return timezone.make_aware(datetime.combine(self.jadwal.tanggal_operasi, self.jadwal.jam_mulai))


class UsulanPuasaTest(PrabedahBase):
    def test_konstanta_pedoman(self):
        self.assertEqual((PUASA_CAIR_MIN_JAM, PUASA_PADAT_MIN_JAM), (2, 6))

    def test_usulan_puasa_batas_tepat_memenuhi(self):
        r = self.rencana()
        hasil = usulan_puasa(self.jadwal, r - timedelta(hours=6), r - timedelta(hours=2))
        self.assertIs(hasil['memenuhi'], True)
        self.assertEqual((hasil['padat_jam'], hasil['cair_jam']), (6.0, 2.0))
        self.assertEqual(hasil['alasan'], [])

    def test_usulan_puasa_padat_kurang_enam_jam(self):
        r = self.rencana()
        hasil = usulan_puasa(self.jadwal, r - timedelta(hours=5, minutes=59), r - timedelta(hours=3))
        self.assertIs(hasil['memenuhi'], False)
        self.assertEqual(len(hasil['alasan']), 1)
        self.assertIn('Makan padat', hasil['alasan'][0])

    def test_usulan_puasa_cair_kurang_dua_jam(self):
        r = self.rencana()
        hasil = usulan_puasa(self.jadwal, r - timedelta(hours=8), r - timedelta(hours=1))
        self.assertIs(hasil['memenuhi'], False)
        self.assertEqual(len(hasil['alasan']), 1)
        self.assertIn('Cairan bening', hasil['alasan'][0])

    def test_usulan_puasa_tanpa_waktu_none(self):
        r = self.rencana()
        hasil = usulan_puasa(self.jadwal, None, r - timedelta(hours=3))
        self.assertIsNone(hasil['memenuhi'])
        self.assertIsNone(hasil['padat_jam'])
        hasil = usulan_puasa(self.jadwal, r - timedelta(hours=7), None)
        self.assertIsNone(hasil['memenuhi'])
        self.assertIsNone(hasil['cair_jam'])

    def test_usulan_datetime_naive_sama_dengan_aware(self):
        r = self.rencana()
        aware = usulan_puasa(self.jadwal, r - timedelta(hours=7), r - timedelta(hours=3))
        naive = usulan_puasa(self.jadwal, (r - timedelta(hours=7)).replace(tzinfo=None),
                             (r - timedelta(hours=3)).replace(tzinfo=None))
        self.assertEqual(naive, aware)
        self.assertIs(naive['memenuhi'], True)

    def test_usulan_puasa_asesmen_memakai_field_asesmen(self):
        r = self.rencana()
        a = simpan_asesmen(self.jadwal, self.nurse_b, {
            'puasa_padat_terakhir': r - timedelta(hours=5), 'puasa_cair_terakhir': r - timedelta(hours=3)})
        hasil = usulan_puasa_asesmen(a)
        self.assertEqual(hasil, usulan_puasa(self.jadwal, a.puasa_padat_terakhir, a.puasa_cair_terakhir))
        self.assertIs(hasil['memenuhi'], False)
        kosong = AsesmenPraBedah(jadwal=self.jadwal)
        self.assertIsNone(usulan_puasa_asesmen(kosong)['memenuhi'])

    def test_usulan_tidak_menulis_apa_pun(self):
        r = self.rencana()
        usulan_puasa(self.jadwal, r - timedelta(hours=1), r - timedelta(hours=1))
        self.jadwal.refresh_from_db()
        self.assertEqual((self.jadwal.puasa_padat_jam, self.jadwal.puasa_cair_jam), ('', ''))
        self.assertNotIn('PUASA_DIPENUHI', self.jadwal.daftar_periksa)


class SimpanAsesmenTest(PrabedahBase):
    def test_centang_memenuhi_tetap_manual(self):
        r = self.rencana()
        padat, cair = r - timedelta(hours=8), r - timedelta(hours=3)
        self.assertIs(usulan_puasa(self.jadwal, padat, cair)['memenuhi'], True)
        a = simpan_asesmen(self.jadwal, self.nurse_b,
                           {'puasa_padat_terakhir': padat, 'puasa_cair_terakhir': cair})
        a.refresh_from_db()
        self.assertEqual((a.puasa_padat_terakhir, a.puasa_cair_terakhir), (padat, cair))
        self.assertIsNone(a.puasa_memenuhi)
        self.jadwal.refresh_from_db()
        self.assertEqual((self.jadwal.puasa_padat_jam, self.jadwal.puasa_cair_jam), ('', ''))
        self.assertNotIn('PUASA_DIPENUHI', self.jadwal.daftar_periksa)

    def test_puasa_memenuhi_dari_input_pengguna(self):
        for nilai in (True, False, None):
            with self.subTest(nilai=nilai):
                simpan_asesmen(self.jadwal, self.nurse_b, {'puasa_memenuhi': nilai})
                self.assertIs(AsesmenPraBedah.objects.get().puasa_memenuhi, nilai)
        self.jadwal.refresh_from_db()
        self.assertEqual((self.jadwal.puasa_padat_jam, self.jadwal.puasa_cair_jam), ('', ''))
        self.assertNotIn('PUASA_DIPENUHI', self.jadwal.daftar_periksa)

    def test_instruksi_puasa_jadwal_tidak_berubah_setelah_simpan(self):
        from pasien.ibs_models import JadwalOperasi
        JadwalOperasi.objects.filter(pk=self.jadwal.pk).update(puasa_padat_jam='22:00', puasa_cair_jam='04:00')
        r = self.rencana()
        simpan_asesmen(self.jadwal, self.nurse_b, {
            'puasa_padat_terakhir': r - timedelta(hours=9), 'puasa_cair_terakhir': r - timedelta(hours=4),
            'puasa_memenuhi': True})
        self.jadwal.refresh_from_db()
        self.assertEqual((self.jadwal.puasa_padat_jam, self.jadwal.puasa_cair_jam), ('22:00', '04:00'))

    def test_simpan_membuat_lalu_memperbarui_dan_mengaudit(self):
        a = simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'II', 'komorbid': ['HIPERTENSI', 'DM']})
        self.assertEqual(AuditLog.objects.filter(model_name='AsesmenPraBedah', aksi='CREATE').count(), 1)
        b = simpan_asesmen(self.jadwal, self.dpjp_b, {'asa': 'III'})
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(AsesmenPraBedah.objects.count(), 1)
        self.assertEqual(AsesmenPraBedah.objects.get().asa, 'III')
        self.assertEqual(AuditLog.objects.filter(model_name='AsesmenPraBedah', aksi='UPDATE').count(), 1)

    def test_perawat_dan_dpjp_boleh_menyimpan_kasir_tidak(self):
        simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'I'})
        simpan_asesmen(self.jadwal, self.dpjp_b, {'asa': 'II'})
        with self.assertRaises(PermissionDenied):
            simpan_asesmen(self.jadwal, self.kasir_b, {'asa': 'III'})
        self.assertEqual(AsesmenPraBedah.objects.get().asa, 'II')

    def test_pilihan_di_luar_docx_ditolak(self):
        for data in ({'mallampati': 'V'}, {'asa': 'V'}, {'caprini': 'SANGAT_TINGGI'},
                     {'kesimpulan': 'BATAL'}, {'komorbid': ['NGAWUR']}, {'komorbid': 'DM'}):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                simpan_asesmen(self.jadwal, self.dpjp_b, data)
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)

    def test_kunci_tak_dikenal_ditolak(self):
        for kunci in ('dpjp_at', 'pengkaji', 'jadwal', 'tidak_ada'):
            with self.subTest(kunci=kunci), self.assertRaises(ValidationError):
                simpan_asesmen(self.jadwal, self.dpjp_b, {kunci: 'x'})
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)

    def test_gcs_di_luar_rentang_ditolak_dan_tidak_tersimpan(self):
        with self.assertRaises(ValidationError):
            simpan_asesmen(self.jadwal, self.dpjp_b, {'gcs_e': 5})
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)
        simpan_asesmen(self.jadwal, self.dpjp_b, {'gcs_e': 4, 'gcs_v': 5, 'gcs_m': 6})
        with self.assertRaises(ValidationError):
            simpan_asesmen(self.jadwal, self.dpjp_b, {'gcs_m': 7})
        self.assertEqual(AsesmenPraBedah.objects.get().gcs_m, 6)

    def test_jadwal_batal_tidak_dapat_diubah(self):
        batalkan_jadwal(self.jadwal, self.dpjp_b, 'Batal uji')
        with self.assertRaises(ValidationError):
            simpan_asesmen(self.jadwal, self.dpjp_b, {'asa': 'I'})
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)


class TandaTanganTest(PrabedahBase):
    def test_pengkaji_perawat_dan_dpjp(self):
        simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'II'})
        a = tandatangani(AsesmenPraBedah.objects.get(), self.nurse_b, 'PENGKAJI')
        self.assertEqual(a.pengkaji, self.nurse_b)
        self.assertIsNotNone(a.pengkaji_at)
        a = tandatangani(a, self.dpjp_b, 'PENGKAJI')
        self.assertEqual(a.pengkaji, self.dpjp_b)

    def test_ubah_setelah_ttd_pengkaji_mengosongkan_ttd_pengkaji(self):
        a = simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'II'})
        a = tandatangani(a, self.nurse_b, 'PENGKAJI')
        self.assertEqual(a.pengkaji, self.nurse_b)
        a = simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'III'})
        a.refresh_from_db()
        self.assertIsNone(a.pengkaji)
        self.assertIsNone(a.pengkaji_at)
        self.assertIsNone(a.dpjp_at)
        a = tandatangani(a, self.dpjp_b, 'PENGKAJI')
        self.assertEqual(a.pengkaji, self.dpjp_b)

    def test_simpan_tanpa_ttd_pengkaji_tidak_mengubah_apa_pun_pada_ttd(self):
        a = simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'II'})
        a = simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'III'})
        self.assertIsNone(a.pengkaji)

    def test_peran_tidak_dikenal_atau_kasir_ditolak(self):
        a = simpan_asesmen(self.jadwal, self.nurse_b, {'asa': 'II'})
        with self.assertRaises(ValidationError):
            tandatangani(a, self.nurse_b, 'pengkaji')
        with self.assertRaises(PermissionDenied):
            tandatangani(a, self.kasir_b, 'PENGKAJI')

    def test_ttd_dpjp_butuh_kesimpulan(self):
        a = simpan_asesmen(self.jadwal, self.dpjp_b, {'asa': 'II'})
        with self.assertRaises(ValidationError):
            tandatangani(a, self.dpjp_b, 'DPJP')
        a.refresh_from_db()
        self.assertIsNone(a.dpjp_at)

    def test_ttd_dpjp_hanya_dpjp_episode(self):
        a = simpan_asesmen(self.jadwal, self.dpjp_b, {'kesimpulan': 'LAIK'})
        with self.assertRaises(PermissionDenied):
            tandatangani(a, self.nurse_b, 'DPJP')
        a.refresh_from_db()
        self.assertIsNone(a.dpjp_at)

    def test_tanda_tangan_dpjp_mengunci_asesmen(self):
        a = simpan_asesmen(self.jadwal, self.dpjp_b, {'kesimpulan': 'LAIK'})
        a = tandatangani(a, self.dpjp_b, 'DPJP')
        self.assertEqual(a.dpjp, self.dpjp_b)
        self.assertIsNotNone(a.dpjp_at)
        with self.assertRaises(ValidationError):
            simpan_asesmen(self.jadwal, self.dpjp_b, {'asa': 'I'})
        with self.assertRaises(ValidationError):
            tandatangani(a, self.dpjp_b, 'DPJP')
        self.assertEqual(AsesmenPraBedah.objects.get().asa, '')

    def test_ttd_pada_jadwal_batal_ditolak(self):
        a = simpan_asesmen(self.jadwal, self.dpjp_b, {'kesimpulan': 'LAIK'})
        batalkan_jadwal(self.jadwal, self.dpjp_b, 'Batal uji')
        with self.assertRaises(ValidationError):
            tandatangani(a, self.dpjp_b, 'DPJP')
