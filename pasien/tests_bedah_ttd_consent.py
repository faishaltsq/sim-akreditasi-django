"""Task 6.4: tanda tangan kanvas pada consent operasi (``TandaTanganConsent``), disimpan di baris tabel ber-RLS."""
import base64
import hashlib
from unittest import mock

from django.core.exceptions import PermissionDenied, ValidationError
from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse

from pasien.ibs_models import ConsentOperasi, TandaTanganConsent
from pasien.services import igd_attachments, ttd_consent
from pasien.services.ibs import catat_consent
from pasien.tests_ibs_form import CONSENT, IbsHttpBase

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'


def png(isi=b'tanda-tangan-uji', ukuran=None):
    raw = PNG_MAGIC + (isi if ukuran is None else b'x' * (ukuran - len(PNG_MAGIC)))
    return raw, 'data:image/png;base64,' + base64.b64encode(raw).decode()


def data_url(raw, mime='png'):
    return f'data:image/{mime};base64,' + base64.b64encode(raw).decode()


WAJIB = override_settings(POLI_CONSENT_TTD_WAJIB=True)


class TtdConsentBase(IbsHttpBase):
    def setUp(self):
        super().setUp()
        self.raw_pw, self.url_pw = png(b'pasien-wali')
        self.raw_sk, self.url_sk = png(b'saksi')
        self.ttd = {'ttd_pasien_wali': self.url_pw, 'ttd_penanda': 'PASIEN', 'ttd_saksi': self.url_sk}

    def catat(self, jadwal=None, jenis='BEDAH', user=None, **tambahan):
        jadwal = jadwal or self.jadwal_siap()
        return catat_consent(jadwal, user or self.dpjp_b, jenis, {**CONSENT, **tambahan})


class PenyimpananTest(TtdConsentBase):
    def test_png_valid_tersimpan_di_baris_tabel_ber_rls(self):
        with mock.patch.object(igd_attachments, 'private_storage', side_effect=AssertionError('tanpa storage')):
            consent = self.catat(**self.ttd)
        baris = {t.penanda: t for t in consent.ttd.all()}
        self.assertEqual(set(baris), {'PASIEN', 'SAKSI'})
        self.assertEqual(bytes(baris['PASIEN'].gambar), self.raw_pw)
        self.assertEqual(baris['PASIEN'].sha256, hashlib.sha256(self.raw_pw).hexdigest())
        self.assertEqual(baris['PASIEN'].ukuran, len(self.raw_pw))
        self.assertEqual(bytes(baris['SAKSI'].gambar), self.raw_sk)
        self.assertEqual(baris['SAKSI'].dicatat_oleh, self.dpjp_b)
        self.assertEqual(ttd_consent.baca_ttd(consent, 'PASIEN'), self.raw_pw)
        self.assertIsNone(ttd_consent.baca_ttd(consent, 'WALI'))

    def test_wali_tersimpan_sebagai_penanda_wali(self):
        consent = self.catat(**{**self.ttd, 'ttd_penanda': 'WALI'})
        self.assertEqual(sorted(consent.ttd.values_list('penanda', flat=True)), ['SAKSI', 'WALI'])

    def test_bukan_png_ditolak_walau_data_url_mengaku_png(self):
        jadwal = self.jadwal_siap()
        for nama, url in (('png palsu', data_url(b'bukan png sama sekali')),
                          ('jpeg', data_url(b'\xff\xd8\xff\xe0jpeg', 'jpeg')),
                          ('gif', data_url(b'GIF89a....', 'gif'))):
            with self.subTest(nama), self.assertRaises(ValidationError):
                self.catat(jadwal, **{**self.ttd, 'ttd_pasien_wali': url})
        self.assertEqual(ConsentOperasi.objects.count(), 0)
        self.assertEqual(TandaTanganConsent.objects.count(), 0)

    def test_ukuran_di_atas_200kb_ditolak(self):
        jadwal = self.jadwal_siap()
        _, besar = png(ukuran=200 * 1024 + 1)
        with self.assertRaises(ValidationError) as ctx:
            self.catat(jadwal, **{**self.ttd, 'ttd_saksi': besar})
        self.assertIn('200 KB', ' '.join(ctx.exception.messages))
        _, batas = png(ukuran=200 * 1024)
        consent = self.catat(jadwal, **{**self.ttd, 'ttd_saksi': batas})
        self.assertEqual(consent.ttd.get(penanda='SAKSI').ukuran, 200 * 1024)

    def test_base64_rusak_ditolak(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            self.catat(jadwal, **{**self.ttd, 'ttd_pasien_wali': 'data:image/png;base64,@@@@bukan-base64'})
        self.assertEqual(TandaTanganConsent.objects.count(), 0)

    def test_penanda_tidak_dikenal_ditolak(self):
        with self.assertRaises(ValidationError):
            self.catat(**{**self.ttd, 'ttd_penanda': 'SAKSI'})

    def test_mencatat_ulang_mengganti_ttd_secara_atomik(self):
        jadwal = self.jadwal_siap()
        self.catat(jadwal, **self.ttd)
        raw_baru, url_baru = png(b'pasien-baru')
        consent = self.catat(jadwal, **{**self.ttd, 'ttd_pasien_wali': url_baru, 'ttd_penanda': 'WALI'})
        self.assertEqual(consent.ttd.count(), 2)
        self.assertEqual(bytes(consent.ttd.get(penanda='WALI').gambar), raw_baru)
        self.assertFalse(consent.ttd.filter(penanda='PASIEN').exists())

    def test_catat_ulang_gagal_mempertahankan_ttd_lama(self):
        jadwal = self.jadwal_siap()
        self.catat(jadwal, **self.ttd)
        with self.assertRaises(ValidationError):
            self.catat(jadwal, **{**self.ttd, 'ttd_saksi': data_url(b'rusak'), 'saksi_nama': 'Ns. Baru'})
        consent = ConsentOperasi.objects.get(jadwal=jadwal)
        self.assertEqual(consent.saksi_nama, 'Ns. Saksi Uji')
        self.assertEqual(bytes(consent.ttd.get(penanda='SAKSI').gambar), self.raw_sk)

    def test_catat_ulang_tanpa_gambar_menghapus_semua_ttd(self):
        jadwal = self.jadwal_siap()
        self.catat(jadwal, **self.ttd)
        consent = self.catat(jadwal)
        self.assertEqual(consent.ttd.count(), 0)

    def test_perubahan_penandatangan_saksi_atau_penolakan_tidak_mewarisi_gambar_lama(self):
        jadwal = self.jadwal_siap()
        for nama, ubah in (('penandatangan', {'penandatangan_nama': 'Wali Baru'}),
                           ('hubungan', {'hubungan': 'ANAK'}),
                           ('saksi', {'saksi_nama': 'Ns. Pengganti'}),
                           ('penolakan', {'penolakan': True})):
            with self.subTest(nama):
                self.assertEqual(self.catat(jadwal, **self.ttd).ttd.count(), 2)
                consent = self.catat(jadwal, **ubah)
                self.assertEqual(consent.ttd.count(), 0)

    def test_catat_ulang_hanya_saksi_membuang_ttd_pasien_lama(self):
        jadwal = self.jadwal_siap()
        self.catat(jadwal, **self.ttd)
        consent = self.catat(jadwal, ttd_saksi=self.url_sk)
        self.assertEqual(list(consent.ttd.values_list('penanda', flat=True)), ['SAKSI'])

    def test_catat_ulang_hanya_pasien_membuang_ttd_saksi_lama(self):
        jadwal = self.jadwal_siap()
        self.catat(jadwal, **self.ttd)
        consent = self.catat(jadwal, ttd_pasien_wali=self.url_pw, ttd_penanda='PASIEN')
        self.assertEqual(list(consent.ttd.values_list('penanda', flat=True)), ['PASIEN'])


class PengaturanWajibTest(TtdConsentBase):
    def test_bawaan_pengaturan_false(self):
        self.assertIs(settings.POLI_CONSENT_TTD_WAJIB, False)

    def test_tanpa_ttd_diterima_saat_pengaturan_nonaktif(self):
        consent = self.catat()
        self.assertEqual(consent.ttd.count(), 0)

    def test_kanvas_kosong_tidak_mengirim_apa_pun_saat_nonaktif(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.client.post(self.url('ibs_consent', 'BEDAH'),
                         {**CONSENT, 'ttd_pasien_wali': '', 'ttd_saksi': '', 'ttd_penanda': 'PASIEN'})
        self.assertEqual(ConsentOperasi.objects.count(), 1)
        self.assertEqual(TandaTanganConsent.objects.count(), 0)

    @WAJIB
    def test_tanpa_ttd_ditolak_saat_pengaturan_wajib_aktif_termasuk_post_langsung(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            self.catat(jadwal)
        self.client.force_login(self.dpjp_b)
        res = self.client.post(self.url('ibs_consent', 'BEDAH'), CONSENT, follow=True)
        self.assertContains(res, 'Tanda tangan')
        self.assertEqual(ConsentOperasi.objects.count(), 0)
        self.assertEqual(TandaTanganConsent.objects.count(), 0)

    @WAJIB
    def test_ttd_pasien_tanpa_saksi_ditolak_saat_pengaturan_wajib_aktif(self):
        jadwal = self.jadwal_siap()
        with self.assertRaises(ValidationError):
            self.catat(jadwal, ttd_pasien_wali=self.url_pw, ttd_penanda='PASIEN')
        with self.assertRaises(ValidationError):
            self.catat(jadwal, ttd_saksi=self.url_sk)
        self.assertEqual(ConsentOperasi.objects.count(), 0)

    @WAJIB
    def test_ttd_lengkap_diterima_saat_pengaturan_wajib_aktif(self):
        self.assertEqual(self.catat(**self.ttd).ttd.count(), 2)

    @WAJIB
    def test_post_http_dengan_ttd_lengkap_tersimpan(self):
        self.jadwal_siap()
        self.client.force_login(self.dpjp_b)
        self.client.post(self.url('ibs_consent', 'BEDAH'), {**CONSENT, **self.ttd})
        self.assertEqual(TandaTanganConsent.objects.count(), 2)


class BatasanBarisTest(TtdConsentBase):
    def setUp(self):
        super().setUp()
        self.consent = self.catat()

    def test_ttd_ganda_penanda_sama_untuk_consent_sama_ditolak(self):
        ttd_consent.simpan_ttd(self.consent, self.dpjp_b, 'PASIEN', self.url_pw)
        with self.assertRaises(ValidationError):
            ttd_consent.simpan_ttd(self.consent, self.dpjp_b, 'PASIEN', self.url_sk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TandaTanganConsent.objects.create(consent=self.consent, penanda='PASIEN', gambar=self.raw_pw,
                                              sha256='a' * 64, ukuran=1)
        self.assertEqual(self.consent.ttd.count(), 1)

    def test_pasien_dan_wali_bersamaan_ditolak(self):
        ttd_consent.simpan_ttd(self.consent, self.dpjp_b, 'PASIEN', self.url_pw)
        with self.assertRaises(ValidationError):
            ttd_consent.simpan_ttd(self.consent, self.dpjp_b, 'WALI', self.url_sk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TandaTanganConsent.objects.create(consent=self.consent, penanda='WALI', gambar=self.raw_pw,
                                              sha256='b' * 64, ukuran=1)
        self.assertEqual(list(self.consent.ttd.values_list('penanda', flat=True)), ['PASIEN'])

    def test_saksi_boleh_bersama_pasien(self):
        ttd_consent.simpan_ttd(self.consent, self.dpjp_b, 'PASIEN', self.url_pw)
        ttd_consent.simpan_ttd(self.consent, self.dpjp_b, 'SAKSI', self.url_sk)
        self.assertEqual(self.consent.ttd.count(), 2)

    def test_simpan_ttd_hanya_oleh_dpjp_episode(self):
        for user in (self.nurse_b, self.nurse):
            with self.subTest(user.username), self.assertRaises(PermissionDenied):
                ttd_consent.simpan_ttd(self.consent, user, 'PASIEN', self.url_pw)
        self.assertEqual(self.consent.ttd.count(), 0)


class HakAksesDanCetakTest(TtdConsentBase):
    def cetak_urls(self):
        return [self.url('ibs_consent_cetak', 'BEDAH'), self.url('poli_consent_cetak')]

    def test_ttd_tidak_dapat_dibaca_pengguna_tanpa_hak_kunjungan(self):
        self.catat(**self.ttd)
        self.client.force_login(self.nurse)
        for url in self.cetak_urls():
            res = self.client.get(url)
            self.assertEqual(res.status_code, 403, url)
            self.assertNotIn(b'data:image/png;base64', res.content)

    def test_ttd_tidak_dapat_ditulis_pengguna_tanpa_hak_kunjungan(self):
        self.jadwal_siap()
        self.client.force_login(self.nurse)
        res = self.client.post(self.url('ibs_consent', 'BEDAH'), {**CONSENT, **self.ttd})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(ConsentOperasi.objects.count(), 0)
        self.assertEqual(TandaTanganConsent.objects.count(), 0)

    def test_perawat_bedah_tidak_dapat_menulis_ttd_consent(self):
        self.jadwal_siap()
        self.client.force_login(self.nurse_b)
        res = self.client.post(self.url('ibs_consent', 'BEDAH'), {**CONSENT, **self.ttd})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(TandaTanganConsent.objects.count(), 0)

    def test_cetak_consent_memuat_gambar_tanda_tangan(self):
        jadwal = self.jadwal_siap(anestesi='GA')
        for jenis in ('BEDAH', 'ANESTESI'):
            self.catat(jadwal, jenis=jenis, **self.ttd)
        self.client.force_login(self.dpjp_b)
        for jenis in ('BEDAH', 'ANESTESI'):
            url = self.url('ibs_consent_cetak', jenis)
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200, url)
            html = res.content.decode()
            self.assertIn(f'<img src="data:image/png;base64,{base64.b64encode(self.raw_pw).decode()}"', html, url)
            self.assertIn(f'<img src="data:image/png;base64,{base64.b64encode(self.raw_sk).decode()}"', html, url)
            self.assertEqual(html.count('<img src="data:image/png;base64,'), 2, url)

    def test_cetak_tanpa_ttd_tidak_memuat_gambar(self):
        self.catat()
        self.client.force_login(self.dpjp_b)
        self.assertNotContains(self.client.get(self.url('ibs_consent_cetak', 'BEDAH')), '<img src="data:image')

    def test_cetak_consent_poli_umum_tidak_memuat_ttd_consent_operasi(self):
        self.catat(**self.ttd)
        self.assertEqual(TandaTanganConsent.objects.count(), 2)
        self.client.force_login(self.dpjp_b)
        res = self.client.get(self.url('poli_consent_cetak'))
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, 'data:image/png;base64')

    def test_cetak_wali_diberi_label_wali(self):
        self.catat(**{**self.ttd, 'ttd_penanda': 'WALI'})
        self.client.force_login(self.dpjp_b)
        self.assertContains(self.client.get(self.url('ibs_consent_cetak', 'BEDAH')), 'Tanda tangan wali')


class LayarConsentTest(TtdConsentBase):
    def test_layar_consent_memuat_dua_kanvas_dengan_label_dan_tombol_hapus(self):
        self.jadwal_siap(anestesi='GA')
        html = self.langkah9()
        for jenis in ('BEDAH', 'ANESTESI'):
            self.assertIn(f'data-poli-ibs-consent="{jenis}"', html)
        self.assertGreaterEqual(html.count('data-ttd-consent-kanvas="pasien_wali"'), 1)
        self.assertGreaterEqual(html.count('data-ttd-consent-kanvas="saksi"'), 1)
        self.assertIn('name="ttd_penanda"', html)
        self.assertIn('name="ttd_pasien_wali"', html)
        self.assertIn('name="ttd_saksi"', html)
        self.assertIn('data-ttd-consent-hapus="pasien_wali"', html)
        self.assertIn('js/poli-ttd-consent.js', html)
        self.assertIn('aria-label="Kanvas tanda tangan saksi"', html)
