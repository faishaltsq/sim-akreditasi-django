"""Task 2.5: surat pengantar operasi DOC-BED-02 bernomor SPO-BED, kategori, tim, checklist tujuh butir."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from unittest import mock

from django.utils import timezone

from pasien.ibs_models import JadwalOperasi
from pasien.services import ibs
from pasien.services.asesmen_pra_bedah import simpan_asesmen, tandatangani
from pasien.services.ibs import butir_daftar_periksa, finalkan_daftar_periksa, simpan_daftar_periksa
from pasien.tests_ibs_form import CONSENT, IbsHttpBase
from pasien.tests_ibs_models import IbsBase

TAHUN = timezone.localdate().year
TUJUH = ['CONSENT_BEDAH', 'ASESMEN_PRA_BEDAH', 'HASIL_PRAOP', 'PUASA_DIPENUHI', 'AKSES_IV',
         'DARAH_SIAP', 'PROTESA_DILEPAS']


class NomorSuratTest(IbsBase):
    def setUp(self):
        super().setUp()
        self.klasifikasi('OPERASI_ELEKTIF')

    def test_nomor_surat_berurutan_per_tahun(self):
        pertama = self.jadwalkan()
        self.assertEqual(pertama.nomor_surat, f'SPO-BED-{TAHUN}-0001')
        batalkan = ibs.batalkan_jadwal(pertama, self.dpjp_b, 'uji')
        self.assertEqual(batalkan.status, 'BATAL')
        kedua = self.jadwalkan()
        self.assertEqual(kedua.nomor_surat, f'SPO-BED-{TAHUN}-0002')

    def test_nomor_tidak_dipakai_ulang_setelah_jadwal_batal(self):
        pertama = self.jadwalkan()
        ibs.batalkan_jadwal(pertama, self.dpjp_b, 'uji')
        pertama.refresh_from_db()
        self.assertEqual(pertama.nomor_surat, f'SPO-BED-{TAHUN}-0001')
        kedua = self.jadwalkan()
        self.assertNotEqual(kedua.nomor_surat, pertama.nomor_surat)
        self.assertEqual(JadwalOperasi.objects.exclude(nomor_surat='').count(), 2)

    def test_nomor_tidak_terbit_bila_validasi_gagal(self):
        with self.assertRaises(ValidationError):
            self.jadwalkan(tindakan_nama='')
        self.assertEqual(JadwalOperasi.objects.count(), 0)
        self.assertEqual(self.jadwalkan().nomor_surat, f'SPO-BED-{TAHUN}-0001')

    def test_tahun_berbeda_mulai_dari_0001(self):
        self.jadwalkan()
        self.assertEqual(ibs.nomor_surat_berikut(TAHUN + 1), f'SPO-BED-{TAHUN + 1}-0001')
        self.assertEqual(ibs.nomor_surat_berikut(TAHUN), f'SPO-BED-{TAHUN}-0002')

    def test_nomor_ganda_ditolak_basis_data(self):
        jadwal = self.jadwalkan()
        lain = self.pasien_lain('QA-NOMOR-GANDA')
        self.klasifikasi('OPERASI_ELEKTIF', lain)
        kedua = self.jadwalkan(lain)
        with self.assertRaises(IntegrityError), transaction.atomic():
            JadwalOperasi.objects.filter(pk=kedua.pk).update(nomor_surat=jadwal.nomor_surat)

    def test_kategori_tim_tersimpan_dan_kategori_opsional(self):
        jadwal = self.jadwalkan(kategori_operasi='MAYOR', asisten_operator='dr. Asisten',
                                dokter_anestesi='dr. Anestesi')
        jadwal.refresh_from_db()
        self.assertEqual((jadwal.kategori_operasi, jadwal.asisten_operator, jadwal.dokter_anestesi),
                         ('MAYOR', 'dr. Asisten', 'dr. Anestesi'))
        with self.assertRaises(ValidationError):
            self.jadwalkan(self.pasien_lain('QA-KAT'), kategori_operasi='RAKSASA')

    def test_kategori_kosong_sah(self):
        jadwal = self.jadwalkan()
        self.assertEqual(jadwal.kategori_operasi, '')


class UlangNomorBentrokTest(IbsBase):
    """Loop ulang ``_buat_dengan_nomor``: bentrok nomor diulang, galat lain dan percobaan ke-5 diteruskan."""

    def setUp(self):
        super().setUp()
        self.klasifikasi('OPERASI_ELEKTIF')
        pertama = self.jadwalkan()
        ibs.batalkan_jadwal(pertama, self.dpjp_b, 'uji')
        self.terpakai = pertama.nomor_surat
        self.asli = ibs.nomor_surat_berikut

    def test_bentrok_pertama_diulang_dengan_nomor_baru(self):
        panggilan = []

        def berikut(tahun):
            panggilan.append(tahun)
            return self.terpakai if len(panggilan) == 1 else self.asli(tahun)

        with mock.patch.object(ibs, 'nomor_surat_berikut', side_effect=berikut):
            jadwal = self.jadwalkan()
        self.assertEqual(len(panggilan), 2)
        self.assertNotEqual(jadwal.nomor_surat, self.terpakai)
        self.assertEqual(jadwal.nomor_surat, f'SPO-BED-{TAHUN}-0002')
        self.assertEqual(JadwalOperasi.objects.count(), 2)

    def test_bentrok_di_semua_percobaan_diteruskan_setelah_lima_kali(self):
        with mock.patch.object(ibs, 'nomor_surat_berikut', return_value=self.terpakai) as berikut:
            with self.assertRaises(IntegrityError):
                self.jadwalkan()
        self.assertEqual(berikut.call_count, 5)
        self.assertEqual(JadwalOperasi.objects.count(), 1)

    def test_galat_integritas_lain_diteruskan_tanpa_ulang(self):
        with mock.patch.object(ibs, 'nomor_surat_berikut',
                               side_effect=IntegrityError('melanggar other_constraint')) as berikut:
            with self.assertRaises(IntegrityError):
                self.jadwalkan()
        self.assertEqual(berikut.call_count, 1)
        self.assertEqual(JadwalOperasi.objects.count(), 1)


class DaftarPeriksaAsesmenTest(IbsBase):
    def jadwal_siap(self, **tambahan):
        self.klasifikasi('OPERASI_ELEKTIF')
        return self.jadwalkan(**tambahan)

    def butir(self, jadwal):
        return {b['kode']: b for b in butir_daftar_periksa(jadwal)}

    def test_butir_asesmen_pra_bedah_otomatis_menunggu_ttd_dpjp(self):
        jadwal = self.jadwal_siap()
        butir = self.butir(jadwal)['ASESMEN_PRA_BEDAH']
        self.assertTrue(butir['otomatis'])
        self.assertFalse(butir['terpenuhi'])
        asesmen = simpan_asesmen(jadwal, self.nurse_b, {'kesimpulan': 'LAIK'})
        self.assertFalse(self.butir(jadwal)['ASESMEN_PRA_BEDAH']['terpenuhi'])
        tandatangani(asesmen, self.nurse_b, 'PENGKAJI')
        self.assertFalse(self.butir(jadwal)['ASESMEN_PRA_BEDAH']['terpenuhi'])
        tandatangani(asesmen, self.dpjp_b, 'DPJP')
        self.assertTrue(self.butir(jadwal)['ASESMEN_PRA_BEDAH']['terpenuhi'])

    def test_butir_baru_manual_akses_iv_dan_protesa(self):
        butir = self.butir(self.jadwal_siap())
        self.assertEqual(butir['AKSES_IV']['label'], 'Akses IV terpasang')
        self.assertEqual(butir['PROTESA_DILEPAS']['label'], 'Pelepasan protesa/perhiasan')
        self.assertFalse(butir['AKSES_IV']['otomatis'])
        self.assertFalse(butir['PROTESA_DILEPAS']['otomatis'])
        self.assertEqual(butir['PUASA_DIPENUHI']['label'], 'Puasa sesuai instruksi')
        self.assertFalse(butir['PUASA_DIPENUHI']['otomatis'])

    def test_finalisasi_ditolak_tanpa_asesmen_final(self):
        from pasien.services.ibs import catat_consent, catat_site_marking
        jadwal = self.jadwal_siap()
        catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        catat_site_marking(jadwal, self.dpjp_b, '')
        simpan_daftar_periksa(jadwal, self.nurse_b, {b['kode']: True for b in butir_daftar_periksa(jadwal)
                                                      if not b['otomatis']})
        with self.assertRaises(ValidationError) as ctx:
            finalkan_daftar_periksa(jadwal, self.dpjp_b)
        self.assertIn('Asesmen pra-bedah', str(ctx.exception))
        jadwal.refresh_from_db()
        self.assertIsNone(jadwal.daftar_periksa_final_at)

    def test_butir_otomatis_asesmen_tidak_dapat_dicentang_manual(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            simpan_daftar_periksa(jadwal, self.nurse_b, {'ASESMEN_PRA_BEDAH': True})


class SuratOperasiHttpTest(IbsHttpBase):
    def test_surat_memuat_nomor_kategori_asisten_dan_anestesi(self):
        jadwal = self.jadwal_siap(kategori_operasi='MAYOR', asisten_operator='dr. Asisten Uji',
                                  dokter_anestesi='dr. Anestesi Uji')
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url('ibs_surat_pengantar'))
        self.assertContains(res, jadwal.nomor_surat)
        self.assertContains(res, f'SPO-BED-{TAHUN}-0001')
        self.assertContains(res, 'Bedah Mayor')
        self.assertContains(res, 'dr. Asisten Uji')
        self.assertContains(res, 'Dokter Anestesi')
        self.assertContains(res, 'dr. Anestesi Uji')

    def test_blok_tanda_tangan_dapat_membungkus_di_layar_sempit(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        html = self.client.get(self.url('ibs_surat_pengantar')).content.decode()
        self.assertIn('flex-wrap: wrap', html)
        self.assertNotIn('width: 220px', html)
        self.assertIn('max-width: 100%', html)

    def test_surat_tanpa_kategori_menulis_belum_ditetapkan(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.assertContains(self.client.get(self.url('ibs_surat_pengantar')), 'Belum ditetapkan')

    def test_jadwal_lama_tanpa_nomor_tampil_strip(self):
        jadwal = self.jadwal_siap()
        JadwalOperasi.objects.filter(pk=jadwal.pk).update(nomor_surat='')
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url('ibs_surat_pengantar'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'data-surat-nomor>-<')

    def test_checklist_surat_tujuh_butir_cocok_daftar_periksa(self):
        jadwal = self.jadwal_siap(kebutuhan_darah='PRC', darah_kolf=2)
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url('ibs_surat_pengantar'))
        kode = [b['kode'] for b in res.context['checklist']]
        self.assertEqual(kode, TUJUH)
        butir = {b['kode']: b['terpenuhi'] for b in butir_daftar_periksa(jadwal)}
        self.assertEqual({b['kode']: b['terpenuhi'] for b in res.context['checklist']},
                         {k: butir[k] for k in TUJUH})
        for b in res.context['checklist']:
            self.assertContains(res, b['label'])

    def test_checklist_darah_hanya_bila_bersyarat(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url('ibs_surat_pengantar'))
        self.assertEqual([b['kode'] for b in res.context['checklist']],
                         [k for k in TUJUH if k != 'DARAH_SIAP'])

    def test_form_jadwal_memuat_kolom_baru_dan_http_menyimpan(self):
        from pasien.tests_ibs_form import POST_JADWAL
        self.klasifikasi('OPERASI_ELEKTIF')
        body = self.langkah9()
        for nama in ('kategori_operasi', 'asisten_operator', 'dokter_anestesi'):
            self.assertIn(f'name="{nama}"', body)
        res = self.kirim({**POST_JADWAL, 'kategori_operasi': 'SEDANG', 'asisten_operator': 'dr. A',
                          'dokter_anestesi': 'dr. B'})
        self.assertEqual(res.status_code, 302)
        jadwal = self.visit_b.jadwal_operasi.get()
        self.assertEqual((jadwal.kategori_operasi, jadwal.asisten_operator, jadwal.dokter_anestesi,
                          jadwal.nomor_surat), ('SEDANG', 'dr. A', 'dr. B', f'SPO-BED-{TAHUN}-0001'))
