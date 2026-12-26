"""Informed consent pemeriksaan penunjang: tanda tangan di layar, penolakan, formulir cetak, dan verifikasi QR."""
import base64
import hashlib
import re
from unittest import mock

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import AuditLog
from pasien.models import (
    BillingItem, ConsentPenunjang, IgdAssessmentWorkflow, OrderPenunjang, TandaTanganConsentPenunjang,
)
from pasien.services import consent_penunjang
from pasien.services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from pasien.services.penunjang_results import record_result
from pasien.tests_bedah_consent_penunjang import ConsentFixture
from pasien.tests_bedah_ttd_consent import data_url, png
from pasien.tests_tindakan_poli_master import TindakanBase
from pasien.tests_tindakan_poli_timeout_billing import EKSISI

WAJIB = override_settings(POLI_CONSENT_TTD_WAJIB=True)
ALASAN_TOLAK = 'Pasien menolak pemeriksaan'


class TtdPenunjangBase(ConsentFixture):
    def setUp(self):
        super().setUp()
        self.dpjp_b.first_name, self.dpjp_b.last_name = 'Dokter', 'Penguji'
        self.dpjp_b.save(update_fields=['first_name', 'last_name'])
        self.raw_pw, self.url_pw = png(b'pasien-wali')
        self.raw_sk, self.url_sk = png(b'saksi')
        self.raw_dr, self.url_dr = png(b'dokter')
        self.ttd = {'ttd_pasien_wali': self.url_pw, 'ttd_penanda': 'PASIEN',
                    'ttd_saksi': self.url_sk, 'ttd_dokter': self.url_dr}

    def catat(self, order, user=None, **kw):
        kw.setdefault('pemberi', 'Budi Santoso')
        kw.setdefault('saksi', 'Ani')
        pemberi = kw.pop('pemberi')
        return consent_penunjang.catat_consent(order, user or self.dpjp_b, pemberi, **kw)

    def tidak_berubah(self, order):
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')
        self.assertFalse(ConsentPenunjang.objects.exists())
        self.assertFalse(TandaTanganConsentPenunjang.objects.exists())
        self.assertFalse(BillingItem.objects.filter(kunjungan=order.kunjungan).exists())


class TandaTanganPenunjangTest(TtdPenunjangBase):
    def test_tanda_tangan_pasien_dokter_saksi_tersimpan_dengan_dokter_pemberi_informasi(self):
        order = self.order_risiko()
        consent = self.catat(order, ttd=self.ttd)
        baris = {t.penanda: t for t in consent.ttd.all()}
        self.assertEqual(set(baris), {'PASIEN', 'SAKSI', 'DOKTER'})
        self.assertEqual(bytes(baris['PASIEN'].gambar), self.raw_pw)
        self.assertEqual(bytes(baris['DOKTER'].gambar), self.raw_dr)
        self.assertEqual(baris['SAKSI'].sha256, hashlib.sha256(self.raw_sk).hexdigest())
        self.assertEqual(baris['SAKSI'].ukuran, len(self.raw_sk))
        self.assertEqual(baris['SAKSI'].dicatat_oleh, self.dpjp_b)
        self.assertEqual(consent.pemberi_info, 'Dokter Penguji')
        self.assertFalse(consent.penolakan)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)
        self.assertTrue(AuditLog.objects.filter(
            model_name='ConsentPenunjang', object_repr=f'Order #{order.pk}').exists())

    def test_wali_tersimpan_sebagai_penanda_wali(self):
        consent = self.catat(self.order_risiko(), ttd={**self.ttd, 'ttd_penanda': 'WALI'}, hubungan='Ibu')
        self.assertEqual(sorted(consent.ttd.values_list('penanda', flat=True)), ['DOKTER', 'SAKSI', 'WALI'])

    def test_pasien_dan_wali_tidak_dapat_keduanya(self):
        consent = self.catat(self.order_risiko(), ttd=self.ttd)
        with transaction.atomic(), self.assertRaises(IntegrityError):
            TandaTanganConsentPenunjang.objects.create(
                consent=consent, penanda='WALI', gambar=self.raw_pw, sha256='0' * 64, ukuran=1)

    def test_tanpa_tanda_tangan_tetap_sah_saat_tidak_wajib(self):
        consent = self.catat(self.order_risiko())
        self.assertEqual(consent.ttd.count(), 0)
        self.assertEqual(consent.pemberi_info, 'Dokter Penguji')

    def test_png_rusak_bukan_png_atau_terlalu_besar_ditolak_tanpa_perubahan(self):
        order = self.order_risiko()
        buruk = {
            'rusak': 'data:image/png;base64,@@@bukan-base64',
            'jpeg': data_url(b'\xff\xd8\xff\xe0isi', 'jpeg'),
            'terlalu besar': png(ukuran=200 * 1024 + 1)[1],
        }
        for isian in ('ttd_pasien_wali', 'ttd_saksi', 'ttd_dokter'):
            for nama, nilai in buruk.items():
                with self.subTest(isian=isian, nilai=nama):
                    with self.assertRaises(WorkflowValidation) as ctx:
                        self.catat(order, ttd={**self.ttd, isian: nilai})
                    self.assertIn(isian, ctx.exception.errors)
                    self.tidak_berubah(order)

    def test_penanda_dan_nama_saksi_wajib_bila_menandatangani(self):
        order = self.order_risiko()
        for galat, kw in (('ttd_penanda', {'ttd': {**self.ttd, 'ttd_penanda': 'SAKSI'}}),
                          ('saksi', {'ttd': self.ttd, 'saksi': '  '})):
            with self.subTest(galat):
                with self.assertRaises(WorkflowValidation) as ctx:
                    self.catat(order, **kw)
                self.assertIn(galat, ctx.exception.errors)
                self.tidak_berubah(order)

    @WAJIB
    def test_bila_wajib_pasien_atau_wali_dan_saksi_harus_menandatangani(self):
        order = self.order_risiko()
        for ttd, kurang in (
                (None, ('ttd_pasien_wali', 'ttd_saksi')),
                ({'ttd_pasien_wali': self.url_pw, 'ttd_penanda': 'PASIEN'}, ('ttd_saksi',)),
                ({'ttd_saksi': self.url_sk, 'ttd_dokter': self.url_dr}, ('ttd_pasien_wali',))):
            for penolakan in (False, True):
                with self.subTest(kurang=kurang, penolakan=penolakan):
                    with self.assertRaises(WorkflowValidation) as ctx:
                        self.catat(order, ttd=ttd, penolakan=penolakan)
                    for kunci in kurang:
                        self.assertIn(kunci, ctx.exception.errors)
                    self.tidak_berubah(order)
        tanpa_dokter = {k: v for k, v in self.ttd.items() if k != 'ttd_dokter'}
        self.assertEqual(self.catat(order, ttd=tanpa_dokter).ttd.count(), 2)

    def test_kunjungan_batal_atau_meninggal_tidak_dapat_dicatat(self):
        order = self.order_risiko()
        for status in ('BATAL', 'MENINGGAL'):
            with self.subTest(status):
                type(self.visit_b).objects.filter(pk=self.visit_b.pk).update(status=status)
                with self.assertRaises(WorkflowConflict):
                    self.catat(order)
                self.tidak_berubah(order)


class PenolakanTest(TtdPenunjangBase):
    def test_penolakan_membatalkan_order_tanpa_tagihan(self):
        order = self.order_risiko()
        consent = self.catat(order, ttd=self.ttd, penolakan=True)
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')
        self.assertTrue(consent.penolakan)
        self.assertEqual(consent.ttd.count(), 3)
        self.assertFalse(BillingItem.objects.filter(kunjungan=self.visit_b).exists())
        jejak = AuditLog.objects.filter(model_name='OrderPenunjang').order_by('-pk').first()
        self.assertEqual(jejak.object_repr, f'Order #{order.pk}')
        self.assertIn(ALASAN_TOLAK, jejak.detail)
        with self.assertRaises(WorkflowConflict):
            record_result(order.pk, self.analis, self.payload())
        with self.assertRaises(WorkflowConflict):
            self.catat(order)

    def test_penolakan_hanya_oleh_dpjp(self):
        order = self.order_risiko()
        for user in (self.nurse_b, self.kasir_b, self.dokter_lain, self.analis):
            with self.assertRaises(PermissionDenied):
                self.catat(order, user=user, penolakan=True, ttd=self.ttd)
        self.tidak_berubah(order)


class ConsentTtdEndpointTest(TtdPenunjangBase):
    def post(self, user, order, keputusan='setuju', follow=False):
        self.client.force_login(user)
        data = {'pemberi': 'Budi Santoso', 'hubungan': 'Suami', 'saksi': 'Ani', **self.ttd}
        if keputusan is not None:
            data['keputusan'] = keputusan
        return self.client.post(
            reverse('pasien:poli_penunjang_consent', args=[self.visit_b.pk, order.pk]), data, follow=follow)

    def test_tanda_tangan_dari_formulir_tersimpan(self):
        order = self.order_risiko()
        self.assertEqual(self.post(self.dpjp_b, order).status_code, 302)
        self.assertEqual(TandaTanganConsentPenunjang.objects.count(), 3)

    def test_pilihan_menolak_membatalkan_order(self):
        order = self.order_risiko()
        self.assertEqual(self.post(self.dpjp_b, order, keputusan='menolak').status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'BATAL')
        self.assertTrue(order.consent.penolakan)
        self.assertFalse(BillingItem.objects.filter(kunjungan=self.visit_b).exists())

    def test_peran_lain_403_tanpa_menulis_apa_pun(self):
        order = self.order_risiko()
        for user in (self.nurse_b, self.kasir_b, self.dokter_lain, self.nurse):
            with self.subTest(user.username):
                self.assertEqual(self.post(user, order).status_code, 403)
                self.assertEqual(self.post(user, order, keputusan=None).status_code, 403)
        self.tidak_berubah(order)

    def test_tanpa_pilihan_keputusan_yang_jelas_ditolak_dengan_pesan(self):
        order = self.order_risiko()
        for nilai in (None, '', 'on', 'ya'):
            with self.subTest(keputusan=nilai):
                resp = self.post(self.dpjp_b, order, keputusan=nilai, follow=True)
                self.assertContains(resp, 'Pilih keputusan pasien: setuju dilakukan pemeriksaan atau menolak.')
                self.tidak_berubah(order)


class CetakConsentPenunjangTest(TtdPenunjangBase):
    def url(self, order, visit=None):
        return reverse('pasien:poli_consent_penunjang_cetak', args=[(visit or self.visit_b).pk, order.pk])

    def cetak(self, order, user=None, visit=None):
        self.client.force_login(user or self.dpjp_b)
        return self.client.get(self.url(order, visit))

    def test_formulir_sebelum_tanda_tangan_terisi_identitas_pemeriksaan_dan_dokter(self):
        order = self.order_risiko()
        for user in (self.dpjp_b, self.nurse_b):
            resp = self.cetak(order, user=user)
            self.assertEqual(resp.status_code, 200)
            for teks in (self.patient_b.nama_lengkap, self.patient_b.no_rm, order.nama_pemeriksaan,
                         'Dokter Penguji', self.visit_b.no_kunjungan):
                self.assertContains(resp, teks)
            self.assertNotContains(resp, 'data:image')
            self.assertNotContains(resp, 'pengesahan/consent-penunjang/')

    def test_versi_bertanda_tangan_memuat_gambar_dan_qr(self):
        order = self.order_risiko()
        self.catat(order, ttd=self.ttd, hubungan='Suami')
        resp = self.cetak(order)
        for raw in (self.raw_pw, self.raw_sk, self.raw_dr):
            self.assertContains(resp, f'<img src="data:image/png;base64,{base64.b64encode(raw).decode()}"')
        for teks in ('Budi Santoso', 'Suami', 'Ani', 'Dokter Penguji', 'MENYETUJUI',
                     'aria-label="QR pengesahan"', 'pengesahan/consent-penunjang/'):
            self.assertContains(resp, teks)
        self.assertNotContains(resp, 'MENOLAK')

    def test_penolakan_tercetak_sebagai_menolak(self):
        order = self.order_risiko()
        self.catat(order, ttd=self.ttd, penolakan=True)
        resp = self.cetak(order)
        self.assertContains(resp, 'MENOLAK')
        self.assertNotContains(resp, 'MENYETUJUI')

    def test_consent_tanpa_tanda_tangan_di_layar_tidak_memakai_qr(self):
        order = self.order_risiko()
        self.catat(order)
        resp = self.cetak(order)
        self.assertContains(resp, 'Budi Santoso')
        self.assertNotContains(resp, 'pengesahan/consent-penunjang/')

    def test_isian_pengguna_selalu_di_escape(self):
        order = self.order_risiko()
        self.catat(order, pemberi='<script>alert(1)</script>')
        resp = self.cetak(order)
        self.assertNotContains(resp, '<script>alert(1)</script>')
        self.assertContains(resp, '&lt;script&gt;alert(1)&lt;/script&gt;')

    def test_order_tanpa_formulir_atau_bukan_milik_kunjungan_404(self):
        biasa = OrderPenunjang.objects.get(pk=self.kirim(self.biasa)['order_ids'][0])
        self.assertEqual(self.cetak(biasa).status_code, 404)
        lain = self.visit_bedah('QA-BDH-CTK')
        self.assertEqual(self.cetak(self.order_risiko(visit=lain)).status_code, 404)
        batal = self.order_risiko()
        consent_penunjang.batalkan_order_bedah(self.visit_b, batal.pk, self.dpjp_b, 'Order salah pilih')
        self.assertEqual(self.cetak(batal).status_code, 404)
        self.assertEqual(self.cetak(biasa, user=self.dpjp_user, visit=self.visit).status_code, 404)

    def test_unit_lain_ditolak(self):
        order = self.order_risiko()
        self.assertEqual(self.cetak(order, user=self.nurse).status_code, 403)


class VerifikasiConsentPenunjangTest(TtdPenunjangBase):
    def tautan_cetak(self, order):
        """Tautan verifikasi pada formulir cetak, atau ``None`` bila formulir tidak memuat QR."""
        self.client.force_login(self.dpjp_b)
        html = self.client.get(reverse(
            'pasien:poli_consent_penunjang_cetak', args=[self.visit_b.pk, order.pk])).content.decode()
        ada = re.search(r'href="([^"]*pengesahan/consent-penunjang/[^"]+)"', html)
        return ada and ada.group(1)

    def tautan(self):
        order = self.order_risiko()
        self.consent = self.catat(order, ttd=self.ttd)
        return self.tautan_cetak(order)

    def test_sidik_dibekukan_saat_ditandatangani(self):
        consent = self.catat(self.order_risiko(), ttd=self.ttd)
        consent.refresh_from_db()
        self.assertRegex(consent.sidik, r'^[0-9a-f]{64}$')
        self.assertEqual(consent.sidik, consent_penunjang.hitung_sidik(consent))
        tanpa = self.catat(self.order_risiko())
        tanpa.refresh_from_db()
        self.assertEqual(tanpa.sidik, '')

    def test_perubahan_sebelum_cetak_pertama_terdeteksi(self):
        for ubah in ('pemberi', 'gambar'):
            with self.subTest(ubah):
                order = self.order_risiko()
                consent = self.catat(order, ttd=self.ttd)
                if ubah == 'pemberi':
                    ConsentPenunjang.objects.filter(pk=consent.pk).update(pemberi='Orang Lain')
                else:
                    consent.ttd.filter(penanda='SAKSI').update(gambar=self.raw_dr)
                self.assertContains(self.client.get(self.tautan_cetak(order)), 'TIDAK cocok')

    def test_pernyataan_disimpan_saat_dicatat(self):
        for nama, kw in (('tanda tangan', {'ttd': self.ttd}), ('tanpa tanda tangan', {}),
                         ('menolak', {'ttd': self.ttd, 'penolakan': True})):
            with self.subTest(nama):
                consent = self.catat(self.order_risiko(), **kw)
                consent.refresh_from_db()
                self.assertEqual(consent.pernyataan, consent_penunjang.PERNYATAAN)

    def test_cetak_dan_verifikasi_memakai_teks_yang_tersimpan(self):
        ditandatangani = consent_penunjang.PERNYATAAN
        url = self.tautan()
        with mock.patch.object(consent_penunjang, 'PERNYATAAN', 'Pernyataan versi baru.'):
            cetak = self.client.get(reverse(
                'pasien:poli_consent_penunjang_cetak', args=[self.visit_b.pk, self.consent.order_id]))
            self.assertContains(cetak, ditandatangani)
            self.assertNotContains(cetak, 'Pernyataan versi baru.')
            resp = self.client.get(url)
        self.assertContains(resp, ditandatangani)
        self.assertNotContains(resp, 'Pernyataan versi baru.')
        self.assertContains(resp, 'cocok dengan yang disahkan')
        self.assertNotContains(resp, 'TIDAK cocok')

    def test_teks_pernyataan_yang_diubah_terdeteksi(self):
        url = self.tautan()
        ConsentPenunjang.objects.filter(pk=self.consent.pk).update(pernyataan='Teks lain.')
        self.assertContains(self.client.get(url), 'TIDAK cocok')

    def test_consent_tanpa_teks_tersimpan_mencetak_pernyataan_yang_berlaku(self):
        order = self.order_risiko()
        consent = self.catat(order)
        ConsentPenunjang.objects.filter(pk=consent.pk).update(pernyataan='')
        self.client.force_login(self.dpjp_b)
        with mock.patch.object(consent_penunjang, 'PERNYATAAN', 'Pernyataan yang berlaku.'):
            resp = self.client.get(reverse(
                'pasien:poli_consent_penunjang_cetak', args=[self.visit_b.pk, order.pk]))
        self.assertContains(resp, 'Pernyataan yang berlaku.')

    def test_tautan_lama_tidak_cocok_walau_sidik_tersimpan_ikut_diganti(self):
        url = self.tautan()
        ConsentPenunjang.objects.filter(pk=self.consent.pk).update(pemberi='Orang Lain')
        baru = consent_penunjang.hitung_sidik(ConsentPenunjang.objects.get(pk=self.consent.pk))
        ConsentPenunjang.objects.filter(pk=self.consent.pk).update(sidik=baru)
        self.assertContains(self.client.get(url), 'TIDAK cocok')

    def test_tanpa_sidik_tersimpan_tidak_ada_qr_dan_tautan_tidak_cocok(self):
        order = self.order_risiko()
        consent = self.catat(order, ttd=self.ttd)
        url = self.tautan_cetak(order)
        ConsentPenunjang.objects.filter(pk=consent.pk).update(sidik='')
        self.assertContains(self.client.get(url), 'TIDAK cocok')
        self.assertIsNone(self.tautan_cetak(order))

    def test_tautan_qr_memastikan_isi_cocok(self):
        resp = self.client.get(self.tautan())
        self.assertContains(resp, 'cocok dengan yang disahkan')
        self.assertNotContains(resp, 'TIDAK cocok')
        for teks in ('Budi Santoso', 'Ani', 'Dokter Penguji', self.consent.order.nama_pemeriksaan):
            self.assertContains(resp, teks)
        self.assertNotContains(resp, self.patient_b.nama_lengkap)

    def test_isi_atau_tanda_tangan_yang_berubah_terdeteksi(self):
        url = self.tautan()
        ConsentPenunjang.objects.filter(pk=self.consent.pk).update(pemberi='Orang Lain')
        self.assertContains(self.client.get(url), 'TIDAK cocok')
        ConsentPenunjang.objects.filter(pk=self.consent.pk).update(pemberi='Budi Santoso')
        self.assertNotContains(self.client.get(url), 'TIDAK cocok')
        self.consent.ttd.filter(penanda='SAKSI').update(gambar=self.raw_dr)
        self.assertContains(self.client.get(url), 'TIDAK cocok')

    def test_token_diubah_ditolak_tanpa_data(self):
        url = self.tautan()
        rusak = url.rstrip('/')[:-4] + 'AAAA/'
        resp = self.client.get(rusak)
        self.assertEqual(resp.status_code, 400)
        self.assertNotContains(resp, 'Budi Santoso', status_code=400)

    def test_wajib_login_dan_hak_baca_episode(self):
        url = self.tautan()
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_catatan_yang_sudah_tidak_ada_404(self):
        url = self.tautan()
        self.consent.delete()
        self.assertEqual(self.client.get(url).status_code, 404)


class LayarConsentPenunjangTest(TtdPenunjangBase):
    def url_cetak(self, order):
        return reverse('pasien:poli_consent_penunjang_cetak', args=[self.visit_b.pk, order.pk])

    def test_dpjp_melihat_tombol_cetak_dan_tiga_kanvas(self):
        order = self.order_risiko()
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        self.assertIn(self.url_cetak(order), html)
        self.assertIn('Cetak / TTE Informed Consent', html)
        self.assertIn('Dokter pemberi informasi: <strong>Dokter Penguji</strong>', html)
        for nama in ('pasien_wali', 'saksi', 'dokter'):
            self.assertIn(f'data-ttd-consent-kanvas="{nama}"', html)
            self.assertIn(f'data-ttd-consent-hapus="{nama}"', html)
            self.assertIn(f'name="ttd_{nama}"', html)
        self.assertIn('name="ttd_penanda"', html)
        self.assertIn('name="keputusan"', html)
        self.assertIn('js/poli-ttd-consent.js', html)
        self.assertNotIn('Tanda tangan pasien atau wali dan saksi wajib diisi.', html)

    @WAJIB
    def test_layar_memberi_tahu_bila_wajib(self):
        self.order_risiko()
        self.assertContains(self.buka(self.dpjp_b, self.visit_b),
                            'Tanda tangan pasien atau wali dan saksi wajib diisi.')

    def test_perawat_dapat_mencetak_tanpa_kanvas(self):
        order = self.order_risiko()
        html = self.buka(self.nurse_b, self.visit_b).content.decode()
        self.assertIn(self.url_cetak(order), html)
        self.assertNotIn('data-ttd-consent', html)

    def test_consent_tercatat_dapat_dicetak_ulang(self):
        setuju, tolak = self.order_risiko(), self.order_risiko()
        self.catat(setuju, ttd=self.ttd)
        self.catat(tolak, penolakan=True)
        resp = self.buka(self.dpjp_b, self.visit_b)
        self.assertContains(resp, self.url_cetak(setuju))
        self.assertContains(resp, self.url_cetak(tolak))
        self.assertContains(resp, 'Menyetujui')
        self.assertContains(resp, 'Menolak')

    def test_pernyataan_dan_pilihan_keputusan_dibaca_sebelum_kanvas(self):
        order = self.order_risiko()
        html = self.buka(self.dpjp_b, self.visit_b).content.decode()
        kanvas = html.index('data-ttd-consent-kanvas')
        self.assertIn('Saya telah menerima penjelasan', html[:kanvas])
        self.assertIn(consent_penunjang.PERNYATAAN, html[:kanvas])
        pilihan = re.findall(r'<input type="radio" name="keputusan"[^>]*>', html[:kanvas])
        self.assertEqual([re.search(r'value="([^"]*)"', t).group(1) for t in pilihan], ['setuju', 'menolak'])
        for tombol in pilihan:
            self.assertIn('required', tombol)
            self.assertNotIn('checked', tombol)
        self.assertContains(self.client.get(self.url_cetak(order)), consent_penunjang.PERNYATAAN)

    def test_formulir_disembunyikan_tepat_saat_kiriman_akan_ditolak(self):
        order = self.order_risiko()
        url = reverse('pasien:poli_penunjang_consent', args=[self.visit_b.pk, order.pk])

        def atur(status, asesmen='DRAFT'):
            type(self.visit_b).objects.filter(pk=self.visit_b.pk).update(status=status)
            # Asesmen nyata selalu menyimpan unit asal; itu yang membuat kunjungan tertutup tetap terbaca.
            IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(
                status=asesmen, origin_unit=self.unit_b)
            return self.buka(self.dpjp_b, self.visit_b)

        def tersembunyi(resp):
            self.assertNotContains(resp, 'data-poli-consent')
            self.assertNotContains(resp, 'data-ttd-consent-kanvas')
            self.assertContains(resp, 'Consent tidak dapat dicatat. Kunjungan ini sudah ditutup.')
            self.assertContains(resp, self.url_cetak(order))

        tersembunyi(atur('PULANG'))
        self.assertEqual(self.client.post(url, {'pemberi': 'Budi', 'keputusan': 'setuju'}).status_code, 403)
        tersembunyi(atur('BATAL', 'FINAL'))
        # follow: pesan penolakan dipakai habis di sini, tidak terbawa ke halaman berikutnya.
        self.assertContains(self.client.post(url, {'pemberi': 'Budi', 'keputusan': 'setuju'}, follow=True),
                            'Kunjungan ini sudah ditutup.')
        self.assertFalse(ConsentPenunjang.objects.exists())
        # Asesmen final tanpa kunjungan batal: kiriman diterima (pemeriksaan terjadwal).
        resp = atur('PULANG', 'FINAL')
        self.assertContains(resp, 'data-poli-consent')
        self.assertNotContains(resp, 'Consent tidak dapat dicatat.')
        self.assertEqual(self.client.post(url, {'pemberi': 'Budi', 'keputusan': 'setuju'}).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')

    def test_jantung_tidak_berubah(self):
        resp = self.buka(self.dpjp_user, self.visit)
        self.assertNotContains(resp, 'Informed Consent')
        self.assertNotContains(resp, 'data-ttd-consent')
        self.assertNotContains(resp, 'js/poli-ttd-consent.js')


class CetakConsentTercakupTest(TindakanBase):
    def test_consent_dari_tindakan_dicetak_sebagai_keterangan_tanpa_tanda_tangan(self):
        tindakan = self.catat(kirim_pa=True, **EKSISI)
        order = tindakan.pesanan_pa
        self.assertEqual(order.consent.pernyataan, '')
        self.client.force_login(self.dpjp_b)
        resp = self.client.get(reverse(
            'pasien:poli_consent_penunjang_cetak', args=[self.visit_b.pk, order.pk]))
        self.assertContains(resp, f'tercakup dalam informed consent tindakan: {tindakan.master.nama}')
        self.assertContains(resp, order.nama_pemeriksaan)
        self.assertContains(resp, self.patient_b.nama_lengkap)
        for dilarang in ('poli #', 'Saya telah menerima penjelasan', '<div class="ttd-row">', 'Keputusan',
                         'FORMULIR PERSETUJUAN', 'pengesahan/consent-penunjang/'):
            self.assertNotContains(resp, dilarang)
