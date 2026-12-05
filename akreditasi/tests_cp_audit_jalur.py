"""Tes layanan pengaturan jalur klinis audit CP.

Hanya memuat tes ``ubah_jalur``; tes tampilan halaman jalur ditulis terpisah.
"""
from decimal import Decimal

from django.test import TestCase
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
