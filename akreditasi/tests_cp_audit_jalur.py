"""Tes layanan pengaturan jalur klinis audit CP.

Hanya memuat tes ``ubah_jalur``; tes tampilan halaman jalur ditulis terpisah.
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi.cp_audit_services import JalurTidakValid, ubah_jalur
from akreditasi.models import AuditLog
from akreditasi.tests_cp_audit_helpers import buat_jalur, buat_sampel, buat_user


def isian(**extra):
    """Isian formulir jalur yang sah; ``extra`` menimpa kunci tertentu."""
    data = {
        'versi_cp': 'v1',
        'target_los_hari': '',
        'kode_tarif_acuan': '',
        'toleransi_biaya_persen': '10',
        'sumber_acuan': 'PMK 30/2022',
        'aktif': True,
        'ditinjau': False,
    }
    data.update(extra)
    return data


class CpAuditJalurTest(TestCase):
    """Perilaku ``ubah_jalur`` pada jalur CP yang target LOS-nya belum diisi."""

    def setUp(self):
        self.manajer = buat_user('manajer-jalur', role='ADMIN_RS')
        self.staf = buat_user('staf-jalur', role='STAF_NAKES')
        self.asesor = buat_user('asesor-jalur', role='ASESOR')
        self.jalur = buat_jalur(kode='CP-ATUR', target_los=None)

    def test_ubah_jalur_menyimpan_nilai_dan_menulis_auditlog(self):
        jumlah_awal = AuditLog.objects.count()

        ubah_jalur(self.jalur, self.manajer, isian(
            target_los_hari='7', toleransi_biaya_persen='10'))

        self.jalur.refresh_from_db()
        self.assertEqual(self.jalur.target_los_hari, 7)
        self.assertEqual(self.jalur.toleransi_biaya_persen, Decimal('10'))
        self.assertEqual(AuditLog.objects.count(), jumlah_awal + 1)
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.model_name, 'JalurKlinis')
        self.assertEqual(log.user_id, self.manajer.pk)
        self.assertIn('7', log.detail)

    def test_target_kosong_sah_dan_menjadi_none(self):
        self.jalur.target_los_hari = 5
        self.jalur.save(update_fields=['target_los_hari'])

        ubah_jalur(self.jalur, self.manajer, isian(target_los_hari=''))

        self.jalur.refresh_from_db()
        self.assertIsNone(self.jalur.target_los_hari)

    def test_target_nol_negatif_atau_di_atas_365_ditolak(self):
        for nilai in ('0', '-1', '366', 'abc'):
            with self.subTest(target_los_hari=nilai):
                with self.assertRaises(JalurTidakValid) as ctx:
                    ubah_jalur(self.jalur, self.manajer,
                               isian(target_los_hari=nilai))
                self.assertIn('365', ' '.join(ctx.exception.galat))

        self.jalur.refresh_from_db()
        self.assertIsNone(self.jalur.target_los_hari)

    def test_toleransi_di_luar_0_sampai_100_atau_kosong_ditolak(self):
        for nilai in ('-1', '100.01', '', 'x'):
            with self.subTest(toleransi_biaya_persen=nilai):
                with self.assertRaises(JalurTidakValid) as ctx:
                    ubah_jalur(self.jalur, self.manajer,
                               isian(toleransi_biaya_persen=nilai))
                self.assertIn('100', ' '.join(ctx.exception.galat))

        self.jalur.refresh_from_db()
        self.assertEqual(self.jalur.toleransi_biaya_persen, Decimal('0'))

    def test_jalur_dengan_sampel_final_menolak_ubah_target_dan_toleransi(self):
        self.jalur.target_los_hari = 5
        self.jalur.toleransi_biaya_persen = Decimal('10')
        self.jalur.save(update_fields=['target_los_hari',
                                       'toleransi_biaya_persen'])
        buat_sampel(self.jalur, self.manajer, kode='CPA-ATUR-1', status='FINAL')

        with self.assertRaises(JalurTidakValid) as ctx:
            ubah_jalur(self.jalur, self.manajer, isian(
                target_los_hari='6', toleransi_biaya_persen='10'))
        self.jalur.refresh_from_db()
        self.assertEqual(self.jalur.target_los_hari, 5)
        self.assertIn('1 sampel final', str(ctx.exception))

        with self.assertRaises(JalurTidakValid) as ctx:
            ubah_jalur(self.jalur, self.manajer, isian(
                target_los_hari='5', toleransi_biaya_persen='11'))
        self.jalur.refresh_from_db()
        self.assertEqual(self.jalur.toleransi_biaya_persen, Decimal('10'))
        self.assertIn('1 sampel final', str(ctx.exception))

        ubah_jalur(self.jalur, self.manajer, isian(
            versi_cp='v2', target_los_hari='5', toleransi_biaya_persen='10'))

        self.jalur.refresh_from_db()
        self.assertEqual(self.jalur.versi_cp, 'v2')

    def test_ditinjau_diisi_dan_dikosongkan(self):
        ubah_jalur(self.jalur, self.manajer, isian(ditinjau=True))

        self.jalur.refresh_from_db()
        self.assertEqual(self.jalur.ditinjau_oleh_id, self.manajer.pk)
        self.assertEqual(self.jalur.ditinjau_pada, timezone.localdate())

        ubah_jalur(self.jalur, self.manajer, isian(ditinjau=False))

        self.jalur.refresh_from_db()
        self.assertIsNone(self.jalur.ditinjau_oleh_id)
        self.assertIsNone(self.jalur.ditinjau_pada)




class CpAuditJalurViewsTest(TestCase):
    """Tes tampilan pengaturan jalur: hak akses, galat 400, dan penanda target."""

    def setUp(self):
        self.manajer = buat_user('manajer-jv', role='ADMIN_RS')
        self.staf = buat_user('staf-jv', role='STAF_NAKES')
        self.asesor = buat_user('asesor-jv', role='ASESOR')
        self.jalur = buat_jalur(kode='CP-JV', target_los=None)
        self.url_daftar = reverse('akreditasi:cp_audit_jalur')
        self.url_ubah = reverse(
            'akreditasi:cp_audit_jalur_ubah', args=[self.jalur.pk])

    def _isian_sah(self, **extra):
        """Data POST jalur yang sah; ``extra`` menimpa kunci tertentu."""
        data = {
            'versi_cp': 'v1',
            'target_los_hari': '7',
            'kode_tarif_acuan': '',
            'toleransi_biaya_persen': '10',
            'sumber_acuan': 'uji',
            'aktif': 'on',
        }
        data.update(extra)
        return data

    def test_halaman_daftar_jalur_manajer_200_staf_dan_asesor_403(self):
        for user, status in (
                (self.manajer, 200), (self.staf, 403), (self.asesor, 403)):
            self.client.force_login(user)
            with self.subTest(pengguna=user.username):
                self.assertEqual(
                    self.client.get(self.url_daftar).status_code, status)
                self.assertEqual(
                    self.client.get(self.url_ubah).status_code, status)

    def test_post_ubah_oleh_staf_403_dan_nilai_tidak_berubah(self):
        self.client.force_login(self.staf)
        respons = self.client.post(
            self.url_ubah, self._isian_sah(target_los_hari='7'))
        self.assertEqual(respons.status_code, 403)
        self.jalur.refresh_from_db()
        self.assertIsNone(self.jalur.target_los_hari)

    def test_post_tidak_valid_menampilkan_400_dengan_pesan(self):
        self.client.force_login(self.manajer)
        respons = self.client.post(
            self.url_ubah, self._isian_sah(target_los_hari='999'))
        self.assertEqual(respons.status_code, 400)
        self.assertContains(respons, '365', status_code=400)

    def test_daftar_jalur_menandai_target_kosong(self):
        self.client.force_login(self.manajer)
        respons = self.client.get(self.url_daftar)
        self.assertEqual(respons.status_code, 200)
        self.assertContains(respons, 'Target LOS belum ditetapkan')
