"""Tes penomoran otomatis, pembuatan program, dan pewarisan Program Kerja Unit."""
import threading
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import NomorDokumenProker, ProgramKerja
from akreditasi.proker_services import penomoran
from akreditasi.proker_services.program import buat_program, warisan
from akreditasi.tests_utils import make_unit, make_user


class PenomoranTests(TestCase):
    def setUp(self):
        self.rs = make_unit('T12-RS', 'RS Uji', level=1)
        self.inst = make_unit('IRIN-T12', 'Instalasi Uji', level=2)
        self.unit = make_unit('BANGSAL-INTERNA', 'Bangsal Interna Uji', level=3)

    def test_format_nomor(self):
        self.assertEqual(
            penomoran.nomor_berikut('RK_UNIT', self.unit, 2027), 'RK-UNIT-BANGSAL-INTERNA-2027-01')
        self.assertEqual(penomoran.nomor_berikut('PRG_RS', self.rs, 2027), 'PRG-RS-2027-01')
        self.assertEqual(
            penomoran.nomor_berikut('PRG_INST', self.inst, 2027), 'PRG-INST-IRIN-T12-2027-01')
        self.assertEqual(
            penomoran.nomor_berikut('PRG_BID', self.inst, 2027), 'PRG-BID-IRIN-T12-2027-01')

    def test_nomor_revisi(self):
        p = ProgramKerja(
            jenis='RK_UNIT', unit=self.unit, tahun=2027,
            nomor='RK-UNIT-BANGSAL-INTERNA-2027-01', revisi=2)
        self.assertEqual(penomoran.nomor_revisi(p), 'RK-UNIT-BANGSAL-INTERNA-2027-01/Rev.2')
        p.nomor = 'RK-UNIT-BANGSAL-INTERNA-2027-01/Rev.1'
        self.assertEqual(penomoran.nomor_revisi(p), 'RK-UNIT-BANGSAL-INTERNA-2027-01/Rev.2')

    def test_nn_berlanjut_per_jenis_unit_tahun(self):
        self.assertTrue(penomoran.nomor_berikut('RK_UNIT', self.unit, 2027).endswith('-2027-01'))
        self.assertTrue(penomoran.nomor_berikut('RK_UNIT', self.unit, 2027).endswith('-2027-02'))
        self.assertTrue(penomoran.nomor_berikut('RK_UNIT', self.unit, 2028).endswith('-2028-01'))
        self.assertTrue(penomoran.nomor_berikut('PRG_INST', self.unit, 2027).endswith('-2027-01'))

    def test_naikkan_mengembalikan_nilai_baru(self):
        self.assertEqual(penomoran.naikkan('BAV', 'X', 2027), 1)
        self.assertEqual(penomoran.naikkan('BAV', 'X', 2027), 2)
        self.assertEqual(NomorDokumenProker.objects.get(jenis='BAV', kode_unit='X').terakhir, 2)

    def test_nomor_berikut_memakai_select_for_update(self):
        panggilan = []
        asli = QuerySet.select_for_update

        def pembungkus(qs, *a, **kw):
            panggilan.append(1)
            return asli(qs, *a, **kw)

        with mock.patch.object(QuerySet, 'select_for_update', pembungkus):
            penomoran.nomor_berikut('RK_UNIT', self.unit, 2027)
        self.assertTrue(panggilan)


@skipUnlessDBFeature('has_select_for_update')
class PenomoranBersamaanTests(TransactionTestCase):
    def test_penomoran_bersamaan_tidak_kembar(self):
        unit = make_unit('BERSAMAAN-T12', 'Unit Bersamaan', level=3)
        hasil, galat = [], []
        gerbang = threading.Barrier(2)

        def kerja():
            try:
                gerbang.wait(timeout=10)
                hasil.append(penomoran.nomor_berikut('RK_UNIT', unit, 2027))
            except Exception as e:  # pragma: no cover
                galat.append(e)
            finally:
                connections.close_all()

        t = [threading.Thread(target=kerja) for _ in range(2)]
        for x in t:
            x.start()
        for x in t:
            x.join()
        self.assertEqual(galat, [])
        self.assertEqual(len(set(hasil)), 2)


class BuatProgramTests(TestCase):
    def setUp(self):
        self.user = make_user('uji_t12', 'ADMIN')
        self.l1 = make_unit('T12-L1', 'RS', level=1, jenjang_proker=1)
        self.l2 = make_unit('T12-L2', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('T12-L3', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('T12-L4', 'Bangsal', level=4, jenjang_proker=4, induk_proker=self.l3)

    def test_buat_program_menurunkan_jenis_dan_nomor(self):
        p = buat_program(self.l4, 2027, self.user)
        self.assertEqual(p.jenis, 'RK_UNIT')
        self.assertEqual(p.nomor, 'RK-UNIT-T12-L4-2027-01')
        self.assertEqual(p.status, 'DRAF')
        self.assertEqual(p.dibuat_oleh, self.user)

    def test_buat_program_menulis_audit_log(self):
        p = buat_program(self.l4, 2027, self.user)
        log = AuditLog.objects.get(model_name='ProgramKerja', object_repr=p.nomor)
        self.assertEqual(log.aksi, 'CREATE')
        self.assertEqual(log.user, self.user)

    def test_buat_program_menolak_unit_tanpa_jenjang(self):
        unit = make_unit('T12-NOL', 'Tanpa Jenjang', level=3)
        with self.assertRaisesMessage(ValueError, 'Unit belum berjenjang perencanaan'):
            buat_program(unit, 2027, self.user)
        self.assertFalse(ProgramKerja.objects.filter(unit=unit).exists())

    def test_buat_program_ganda_ditolak(self):
        ada = buat_program(self.l4, 2027, self.user)
        with self.assertRaises(ValidationError) as ctx:
            buat_program(self.l4, 2027, self.user)
        self.assertEqual(ctx.exception.code, 'ganda')
        self.assertEqual(ctx.exception.params, {'pk': ada.pk})
        self.assertEqual(ProgramKerja.objects.filter(unit=self.l4).count(), 1)

    def test_induk_otomatis_dari_induk_proker_tahun_sama(self):
        induk = buat_program(self.l3, 2027, self.user)
        self.assertEqual(buat_program(self.l4, 2027, self.user).induk, induk)
        self.assertIsNone(buat_program(self.l4, 2028, self.user).induk)

    def test_induk_kosong_bila_unit_induk_belum_punya_program(self):
        self.assertIsNone(buat_program(self.l4, 2027, self.user).induk)


class WarisanTests(TestCase):
    def setUp(self):
        self.user = make_user('uji_t12w', 'ADMIN')
        self.l1 = make_unit('T12W-L1', 'RS', level=1, jenjang_proker=1)
        self.l2 = make_unit('T12W-L2', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('T12W-L3', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('T12W-L4', 'Bangsal', level=4, jenjang_proker=4, induk_proker=self.l3)

    def test_warisan_rantai_tujuan_l3_l2_l1(self):
        p1 = buat_program(self.l1, 2027, self.user)
        p2 = buat_program(self.l2, 2027, self.user)
        p3 = buat_program(self.l3, 2027, self.user)
        p4 = buat_program(self.l4, 2027, self.user)
        for p, teks in ((p1, 'Tujuan RS'), (p2, 'Tujuan Bidang'), (p3, 'Tujuan Instalasi')):
            p.tujuan_umum = teks
            p.save()
        p4.tujuan_umum = 'Tujuan Unit'
        p4.save()
        w = warisan(p4)
        self.assertEqual(
            [(r['unit'], r['teks']) for r in w['tujuan_umum']],
            [(self.l3, 'Tujuan Instalasi'), (self.l2, 'Tujuan Bidang'), (self.l1, 'Tujuan RS')])
        self.assertEqual(w['regulasi'], [])
        self.assertEqual(len(w['ep_terkait']), 0)
        self.assertEqual(w['ringkasan_uang'], {})

    def test_warisan_read_only(self):
        p1 = buat_program(self.l1, 2027, self.user)
        p4 = buat_program(self.l4, 2027, self.user)
        sebelum = ProgramKerja.objects.count()
        warisan(p4)
        self.assertEqual(ProgramKerja.objects.count(), sebelum)
        self.assertIsNone(p1.induk)
