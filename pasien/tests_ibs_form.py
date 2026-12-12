"""Task 4.2: form IBS di Langkah 9, site marking, consent bedah dan anestesi, daftar periksa, surat pengantar."""
from datetime import time, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import RumahSakitProfile
from pasien.ibs_models import ConsentOperasi
from pasien.models import KunjunganPasien, Pasien
from pasien.services.ibs import (
    butir_daftar_periksa, catat_consent, catat_site_marking, finalkan_daftar_periksa,
    simpan_daftar_periksa,
)
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_ibs_models import HARI, IbsBase
from pasien.tests_poli_workflow import TEST_STORAGES

BEDAH = 'RAJAL_BEDAH'
POST_JADWAL = {
    'tanggal_operasi': HARI.isoformat(), 'jam_mulai': '08:00', 'durasi_menit': '60',
    'jenis_ok': 'BERSIH', 'ruang_ok': 'OK-1', 'kode_icd9': '', 'tindakan_nama': 'Herniorafi',
    'sisi': 'KANAN', 'lokasi_anatomi': 'Regio inguinal', 'anestesi': 'LOKAL',
    'kebutuhan_darah': 'TIDAK_ADA', 'darah_kolf': '', 'puasa_padat_jam': '22.00',
    'puasa_cair_jam': '04.00', 'profilaksis_antibiotik': 'Sefazolin 1 g',
    'obat_dihentikan': '', 'obat_dilanjutkan': '',
}
CONSENT = {'penandatangan_nama': 'Istri Pasien', 'hubungan': 'SUAMI_ISTRI',
           'pemberi_info': 'dr. Bedah Uji', 'saksi_nama': 'Ns. Saksi Uji'}


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class IbsHttpBase(IbsBase):
    def url(self, nama, *args):
        return reverse(f'pasien:{nama}', args=[self.visit_b.pk, *args])

    def langkah9(self, user=None):
        self.client.force_login(user or self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + '?step=9')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def kirim(self, data=None, user=None, nama='ibs_simpan'):
        self.client.force_login(user or self.dpjp_b)
        return self.client.post(self.url(nama), data or POST_JADWAL)

    def jadwal_siap(self, **tambahan):
        self.klasifikasi('OPERASI_ELEKTIF')
        return self.jadwalkan(**tambahan)


class FormIbsMuncul(IbsHttpBase):
    def test_form_muncul_untuk_elektif_dan_cito(self):
        for kode in ('OPERASI_ELEKTIF', 'OPERASI_CITO'):
            with self.subTest(kode):
                self.klasifikasi(kode)
                self.assertIn('data-poli-ibs-form', self.langkah9())

    def test_form_tidak_muncul_untuk_konservatif_minor_atau_tanpa_klasifikasi(self):
        self.assertNotIn('data-poli-ibs-form', self.langkah9())
        for kode in ('KONSERVATIF', 'BEDAH_MINOR'):
            with self.subTest(kode):
                self.klasifikasi(kode)
                self.assertNotIn('data-poli-ibs-form', self.langkah9())

    def test_halaman_jantung_tidak_memuat_form_ibs(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=9')
        self.assertNotContains(res, 'data-poli-ibs')


class SimpanJadwalHttp(IbsHttpBase):
    def test_dpjp_menyimpan_jadwal_lewat_form(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        res = self.kirim()
        self.assertEqual(res.status_code, 302)
        self.assertIn('step=9', res['Location'])
        self.assertEqual(self.visit_b.jadwal_operasi.get().tindakan_nama, 'Herniorafi')

    def test_data_tidak_sah_tidak_membuat_jadwal_dan_menampilkan_pesan(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        respons = self.kirim({**POST_JADWAL, 'durasi_menit': '0'})
        self.assertEqual(respons.status_code, 302)
        self.assertEqual(self.visit_b.jadwal_operasi.count(), 0)
        halaman = self.client.get(respons['Location']).content.decode()
        self.assertIn('durasi', halaman.lower())

    def test_perawat_tidak_dapat_menjadwalkan(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.assertEqual(self.kirim(user=self.nurse_b).status_code, 403)
        self.assertEqual(self.visit_b.jadwal_operasi.count(), 0)

    def test_hanya_metode_post(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url('ibs_simpan')).status_code, 405)

    def test_kunjungan_jantung_tidak_dapat_dijadwalkan_lewat_alamat_ini(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.post(reverse('pasien:ibs_simpan', args=[self.visit.pk]), POST_JADWAL)
        self.assertIn(res.status_code, (403, 404))
        self.assertEqual(KunjunganPasien.objects.get(pk=self.visit.pk).jadwal_operasi.count(), 0)

    def test_batalkan_jadwal_lewat_http(self):
        jadwal = self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        res = self.client.post(self.url('ibs_batal'), {'alasan': 'Pasien menunda'})
        self.assertEqual(res.status_code, 302)
        jadwal.refresh_from_db()
        self.assertEqual((jadwal.status, jadwal.alasan_batal), ('BATAL', 'Pasien menunda'))


class SuratPengantarTest(IbsHttpBase):
    def test_surat_memuat_identitas_hanya_dari_kunjungan_ini(self):
        profil = RumahSakitProfile.objects.first() or RumahSakitProfile()
        profil.name, profil.alamat, profil.telepon = 'RS Uji Profil', 'Jl. Uji 1', '021-000'
        profil.save()
        lain = self.pasien_lain('QA-LAIN-SURAT')
        self.klasifikasi('OPERASI_ELEKTIF', lain)
        self.jadwalkan(lain, jam_mulai=time(13, 0))
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url('ibs_surat_pengantar'))
        self.assertContains(res, 'Pasien Uji Bedah')
        self.assertContains(res, 'QA-POLI-BEDAH')
        self.assertContains(res, 'Herniorafi')
        self.assertContains(res, 'RS Uji Profil')
        self.assertNotContains(res, 'Pasien Bedah Dua')
        self.assertNotContains(res, 'QA-LAIN-SURAT')

    def test_surat_memuat_instruksi_pra_operasi(self):
        from pasien.models import IgdAssessmentWorkflow
        self.klasifikasi('OPERASI_ELEKTIF')
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        save_step(self.visit_b.pk, self.dpjp_b, 9,
                  {'terapi_status_bedah': 'PENGHENTIAN_OBAT_PRAOP',
                   'instruksi_penghentian_obat': 'Hentikan warfarin 5 hari sebelumnya.'},
                  wf.version, service_line=BEDAH)
        self.jadwalkan()
        self.client.force_login(self.dpjp_b)
        self.assertContains(self.client.get(self.url('ibs_surat_pengantar')),
                            'Hentikan warfarin 5 hari sebelumnya.')

    def test_surat_tanpa_jadwal_404(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url('ibs_surat_pengantar')).status_code, 404)

    def test_akun_unit_lain_tidak_dapat_mengunduh(self):
        self.jadwal_siap()
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(self.url('ibs_surat_pengantar')).status_code, 403)


class SiteMarkingTest(IbsBase):
    def test_site_marking_tercatat_dengan_pelaku_dan_waktu(self):
        jadwal = self.jadwal_siap()
        catat_site_marking(jadwal, self.nurse_b, 'Ditandai bersama pasien')
        jadwal.refresh_from_db()
        self.assertEqual(jadwal.site_marking_oleh, self.nurse_b)
        self.assertIsNotNone(jadwal.site_marking_at)

    def test_tanpa_sisi_tidak_ada_yang_ditandai(self):
        jadwal = self.jadwal_siap(sisi='')
        with self.assertRaises(ValidationError):
            catat_site_marking(jadwal, self.dpjp_b, '')

    def test_peran_tanpa_hak_tulis_ditolak(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(PermissionDenied):
            catat_site_marking(jadwal, self.pharmacist, '')

    def jadwal_siap(self, **tambahan):
        self.klasifikasi('OPERASI_ELEKTIF')
        return self.jadwalkan(**tambahan)


class ConsentOperasiTest(IbsBase):
    def jadwal_siap(self, **tambahan):
        self.klasifikasi('OPERASI_ELEKTIF')
        return self.jadwalkan(**tambahan)

    def test_consent_bedah_tercatat_dengan_saksi(self):
        jadwal = self.jadwal_siap()
        consent = catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        self.assertEqual((consent.saksi_nama, consent.jenis, consent.penolakan),
                         ('Ns. Saksi Uji', 'BEDAH', False))

    def test_consent_tanpa_saksi_atau_penandatangan_ditolak(self):
        jadwal = self.jadwal_siap()
        for kunci in ('saksi_nama', 'penandatangan_nama'):
            with self.subTest(kunci):
                with self.assertRaises(ValidationError):
                    catat_consent(jadwal, self.dpjp_b, 'BEDAH', {**CONSENT, kunci: '  '})
        self.assertEqual(ConsentOperasi.objects.count(), 0)

    def test_hubungan_di_luar_pilihan_ditolak(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            catat_consent(jadwal, self.dpjp_b, 'BEDAH', {**CONSENT, 'hubungan': 'TETANGGA'})

    def test_consent_anestesi_ditolak_bila_anestesi_lokal(self):
        jadwal = self.jadwal_siap(anestesi='LOKAL')
        with self.assertRaises(ValidationError):
            catat_consent(jadwal, self.dpjp_b, 'ANESTESI', CONSENT)

    def test_consent_anestesi_diterima_untuk_ga(self):
        jadwal = self.jadwal_siap(anestesi='GA')
        self.assertEqual(catat_consent(jadwal, self.dpjp_b, 'ANESTESI', CONSENT).jenis, 'ANESTESI')

    def test_jenis_tidak_dikenal_ditolak(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            catat_consent(jadwal, self.dpjp_b, 'KOSMETIK', CONSENT)

    def test_mencatat_ulang_memperbarui_satu_baris(self):
        jadwal = self.jadwal_siap()
        catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        catat_consent(jadwal, self.dpjp_b, 'BEDAH', {**CONSENT, 'saksi_nama': 'Ns. Pengganti'})
        self.assertEqual(ConsentOperasi.objects.filter(jadwal=jadwal).count(), 1)
        self.assertEqual(ConsentOperasi.objects.get(jadwal=jadwal).saksi_nama, 'Ns. Pengganti')

    def test_penolakan_tercatat_dan_tidak_memenuhi_daftar_periksa(self):
        jadwal = self.jadwal_siap()
        catat_consent(jadwal, self.dpjp_b, 'BEDAH', {**CONSENT, 'penolakan': True})
        butir = {b['kode']: b for b in butir_daftar_periksa(jadwal)}
        self.assertFalse(butir['CONSENT_BEDAH']['terpenuhi'])


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class ConsentCetakTest(IbsHttpBase):
    def test_cetak_memakai_formulir_consent_yang_ada_dengan_saksi_dan_tindakan(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.client.post(self.url('ibs_consent', 'BEDAH'), CONSENT)
        res = self.client.get(self.url('ibs_consent_cetak', 'BEDAH'))
        self.assertContains(res, 'FORMULIR PERSETUJUAN TINDAKAN')
        self.assertContains(res, 'Herniorafi')
        self.assertContains(res, 'Ns. Saksi Uji')
        self.assertContains(res, 'Pasien Uji Bedah')
        self.assertNotContains(res, 'Poli Jantung')

    def test_cetak_jenis_tidak_dikenal_404(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url('ibs_consent_cetak', 'KOSMETIK')).status_code, 404)

    def test_consent_tanpa_saksi_lewat_http_tidak_tersimpan(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.client.post(self.url('ibs_consent', 'BEDAH'), {**CONSENT, 'saksi_nama': ''})
        self.assertEqual(ConsentOperasi.objects.count(), 0)


class DaftarPeriksaTest(IbsBase):
    def jadwal_siap(self, **tambahan):
        self.klasifikasi('OPERASI_ELEKTIF')
        return self.jadwalkan(**tambahan)

    def lengkapi(self, jadwal):
        catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        catat_site_marking(jadwal, self.dpjp_b, '')
        self.asesmen_final(jadwal)
        simpan_daftar_periksa(jadwal, self.nurse_b, {b['kode']: True for b in butir_daftar_periksa(jadwal)
                                                      if not b['otomatis']})

    def test_butir_otomatis_mengikuti_consent_dan_site_marking(self):
        jadwal = self.jadwal_siap()
        butir = {b['kode']: b for b in butir_daftar_periksa(jadwal)}
        self.assertFalse(butir['CONSENT_BEDAH']['terpenuhi'])
        self.assertFalse(butir['SITE_MARKING']['terpenuhi'])
        catat_consent(jadwal, self.dpjp_b, 'BEDAH', CONSENT)
        catat_site_marking(jadwal, self.dpjp_b, '')
        jadwal.refresh_from_db()
        butir = {b['kode']: b for b in butir_daftar_periksa(jadwal)}
        self.assertTrue(butir['CONSENT_BEDAH']['terpenuhi'])
        self.assertTrue(butir['SITE_MARKING']['terpenuhi'])

    def test_butir_kondisional_hanya_bila_relevan(self):
        kode = {b['kode'] for b in butir_daftar_periksa(self.jadwal_siap())}
        self.assertNotIn('CONSENT_ANESTESI', kode)
        self.assertNotIn('KONSUL_ANESTESI', kode)
        self.assertNotIn('DARAH_SIAP', kode)
        self.assertNotIn('OBAT_DIHENTIKAN', kode)

    def test_butir_kondisional_muncul_untuk_ga_darah_dan_obat(self):
        jadwal = self.jadwal_siap(anestesi='GA', kebutuhan_darah='PRC', darah_kolf=2,
                                  obat_dihentikan='Warfarin')
        kode = {b['kode'] for b in butir_daftar_periksa(jadwal)}
        self.assertTrue({'CONSENT_ANESTESI', 'KONSUL_ANESTESI', 'DARAH_SIAP',
                         'OBAT_DIHENTIKAN'} <= kode)

    def test_finalisasi_ditolak_selama_butir_wajib_belum_terpenuhi(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError) as ctx:
            finalkan_daftar_periksa(jadwal, self.dpjp_b)
        self.assertIn('Informed consent bedah', str(ctx.exception))
        jadwal.refresh_from_db()
        self.assertIsNone(jadwal.daftar_periksa_final_at)

    def test_finalisasi_berhasil_dan_mengunci_semuanya(self):
        jadwal = self.jadwal_siap()
        self.lengkapi(jadwal)
        finalkan_daftar_periksa(jadwal, self.dpjp_b)
        jadwal.refresh_from_db()
        self.assertEqual(jadwal.daftar_periksa_final_oleh, self.dpjp_b)
        self.assertIsNotNone(jadwal.daftar_periksa_final_at)
        with self.assertRaises(ValidationError):
            simpan_daftar_periksa(jadwal, self.nurse_b, {'PUASA_DIPENUHI': False})
        with self.assertRaises(ValidationError):
            catat_site_marking(jadwal, self.dpjp_b, 'ubah')
        with self.assertRaises(ValidationError):
            catat_consent(jadwal, self.dpjp_b, 'BEDAH', {**CONSENT, 'saksi_nama': 'Lain'})

    def test_hanya_dpjp_dapat_memfinalkan(self):
        jadwal = self.jadwal_siap()
        self.lengkapi(jadwal)
        with self.assertRaises(PermissionDenied):
            finalkan_daftar_periksa(jadwal, self.nurse_b)

    def test_kode_butir_tidak_dikenal_ditolak(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            simpan_daftar_periksa(jadwal, self.nurse_b, {'BUTIR_KARANGAN': True})

    def test_butir_otomatis_tidak_dapat_dicentang_manual(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            simpan_daftar_periksa(jadwal, self.nurse_b, {'CONSENT_BEDAH': True})

    def test_membatalkan_jadwal_final_tetap_diizinkan(self):
        from pasien.services.ibs import batalkan_jadwal
        jadwal = self.jadwal_siap()
        self.lengkapi(jadwal)
        finalkan_daftar_periksa(jadwal, self.dpjp_b)
        batalkan_jadwal(jadwal, self.dpjp_b, 'Operasi dibatalkan')
        jadwal.refresh_from_db()
        self.assertEqual(jadwal.status, 'BATAL')


class DaftarPeriksaHttpTest(IbsHttpBase):
    def test_simpan_dan_finalkan_lewat_http(self):
        jadwal = self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.client.post(self.url('ibs_consent', 'BEDAH'), CONSENT)
        self.client.post(self.url('ibs_site_marking'), {'catatan': 'Ditandai'})
        self.asesmen_final(jadwal)
        manual = {b['kode']: 'on' for b in butir_daftar_periksa(jadwal) if not b['otomatis']}
        self.client.post(self.url('ibs_daftar_periksa'), manual)
        res = self.client.post(self.url('ibs_daftar_periksa'), {**manual, 'finalkan': '1'})
        self.assertEqual(res.status_code, 302)
        jadwal.refresh_from_db()
        self.assertIsNotNone(jadwal.daftar_periksa_final_at)

    def test_halaman_menampilkan_butir_dan_status_terkunci(self):
        jadwal = self.jadwal_siap()
        body = self.langkah9()
        self.assertIn('data-poli-ibs-daftar', body)
        self.assertIn('Informed consent bedah', body)
        self.assertNotIn('data-poli-ibs-terkunci', body)
        self.assertEqual(jadwal.daftar_periksa_final_at, None)
