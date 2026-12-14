"""Tes alur status, gatekeeping, dan penetapan berantai Program Kerja Unit."""
import sys
from unittest import mock

from django.db.models.query import QuerySet
from django.test import TestCase

from akreditasi.models import AuditLog
from akreditasi.proker_models import PersetujuanProker, ProgramKerja
from akreditasi.proker_services import alur
from akreditasi.proker_services.alur import AlurDitolak, jalankan_aksi
from akreditasi.proker_services.program import buat_program
from akreditasi.tests_utils import make_unit, make_user

CATATAN = 'Catatan cukup panjang.'


class AlurDasar(TestCase):
    def setUp(self):
        self.l1 = make_unit('A13-DIRUT', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('A13-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('A13-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('A13-BANGSAL', 'Bangsal Melati', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.l4b = make_unit('A13-BANGSAL2', 'Bangsal Mawar', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.k1 = make_user('k1_a13', 'KEPALA_UNIT', unit=self.l1)
        self.k2 = make_user('k2_a13', 'KEPALA_UNIT', unit=self.l2)
        self.k3 = make_user('k3_a13', 'KEPALA_UNIT', unit=self.l3)
        self.k4 = make_user('k4_a13', 'KEPALA_UNIT', unit=self.l4)
        self.admin = make_user('adm_a13', 'ADMIN_RS')
        self.super = make_user('sup_a13', 'SUPER_ADMIN')
        self.super.is_superuser = True
        self.super.save()

    def program(self, unit, tahun=2027):
        return buat_program(unit, tahun, self.admin)


class RkUnitTests(AlurDasar):
    def test_rk_unit_alur_normal(self):
        p = self.program(self.l4)
        jalankan_aksi(p, 'AJUKAN', self.k4)
        self.assertEqual(p.status, 'DIAJUKAN')
        jalankan_aksi(p, 'SETUJUI', self.k3)
        p.refresh_from_db()
        self.assertEqual(p.status, 'DISETUJUI')
        self.assertEqual(
            list(p.jejak.values_list('aksi', 'oleh', 'jenjang_pelaku')),
            [('AJUKAN', self.k4.pk, 4), ('SETUJUI', self.k3.pk, 3)])
        self.assertEqual(
            AuditLog.objects.filter(model_name='ProgramKerja', object_repr=p.nomor, aksi='UPDATE').count(), 2)

    def test_kembalikan_catatan_minimal_10_karakter(self):
        p = self.program(self.l4)
        jalankan_aksi(p, 'AJUKAN', self.k4)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'KEMBALIKAN', self.k3, 'kurang')
        p.refresh_from_db()
        self.assertEqual(p.status, 'DIAJUKAN')
        jalankan_aksi(p, 'KEMBALIKAN', self.k3, '1234567890')
        self.assertEqual(p.status, 'DIKEMBALIKAN')
        jalankan_aksi(p, 'AJUKAN', self.k4)
        self.assertEqual(p.status, 'DIAJUKAN')

    def test_kepala_l3_tidak_bisa_tetapkan_prg_inst(self):
        p = self.program(self.l3)
        jalankan_aksi(p, 'AJUKAN', self.k3)
        jalankan_aksi(p, 'TERUSKAN', self.k2)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'TETAPKAN', self.k3)
        p.refresh_from_db()
        self.assertEqual(p.status, 'DIREVIEW')

    def test_super_admin_tidak_bisa_setujui(self):
        p = self.program(self.l4)
        jalankan_aksi(p, 'AJUKAN', self.k4)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'SETUJUI', self.super)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'KEMBALIKAN', self.super, CATATAN)
        self.assertEqual(alur.aksi_tersedia(p, self.super), [])

    def test_pelaku_salah_jenjang_tidak_menulis_jejak(self):
        p = self.program(self.l4)
        jalankan_aksi(p, 'AJUKAN', self.k4)
        for pelaku in (self.k4, self.k2, self.k1):
            with self.assertRaises(AlurDitolak):
                jalankan_aksi(p, 'SETUJUI', pelaku)
        self.assertEqual(p.jejak.count(), 1)
        self.assertEqual(AuditLog.objects.filter(object_repr=p.nomor, aksi='UPDATE').count(), 1)

    def test_ajukan_ganda_satu_transisi(self):
        p = self.program(self.l4)
        salinan = ProgramKerja.objects.get(pk=p.pk)
        jalankan_aksi(p, 'AJUKAN', self.k4)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(salinan, 'AJUKAN', self.k4)
        self.assertEqual(p.jejak.count(), 1)

    def test_aksi_tidak_dikenal_ditolak(self):
        p = self.program(self.l4)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'HAPUS', self.k4)

    def test_aksi_tersedia(self):
        p = self.program(self.l4)
        self.assertEqual(alur.aksi_tersedia(p, self.k4), ['AJUKAN'])
        self.assertEqual(alur.aksi_tersedia(p, self.k3), [])
        jalankan_aksi(p, 'AJUKAN', self.k4)
        self.assertEqual(alur.aksi_tersedia(p, self.k3), ['SETUJUI', 'KEMBALIKAN'])
        self.assertEqual(alur.aksi_tersedia(p, self.k4), [])


class JenisLainTests(AlurDasar):
    def test_prg_inst_alur_penuh(self):
        p = self.program(self.l3)
        jalankan_aksi(p, 'AJUKAN', self.k3)
        self.assertEqual(p.status, 'DIAJUKAN')
        jalankan_aksi(p, 'TERUSKAN', self.k2)
        self.assertEqual(p.status, 'DIREVIEW')
        jalankan_aksi(p, 'TETAPKAN', self.k1)
        self.assertEqual(p.status, 'DITETAPKAN')
        self.assertTrue(p.terkunci)
        self.assertEqual(
            list(p.jejak.values_list('aksi', flat=True)), ['AJUKAN', 'TERUSKAN', 'TETAPKAN'])

    def test_prg_inst_kembalikan_dari_direview_oleh_l1(self):
        p = self.program(self.l3)
        jalankan_aksi(p, 'AJUKAN', self.k3)
        jalankan_aksi(p, 'TERUSKAN', self.k2)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'KEMBALIKAN', self.k2, CATATAN)
        jalankan_aksi(p, 'KEMBALIKAN', self.k1, CATATAN)
        self.assertEqual(p.status, 'DIKEMBALIKAN')

    def test_prg_bid_alur(self):
        p = self.program(self.l2)
        jalankan_aksi(p, 'AJUKAN', self.k2)
        jalankan_aksi(p, 'TETAPKAN', self.k1)
        self.assertEqual(p.status, 'DITETAPKAN')

    def test_prg_rs_admin_menyusun_l1_menetapkan(self):
        p = self.program(self.l1)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'TETAPKAN', self.admin)
        self.assertTrue(alur.aksi_tersedia(p, self.k1) == ['TETAPKAN'])
        jalankan_aksi(p, 'TETAPKAN', self.k1)
        self.assertEqual(p.status, 'DITETAPKAN')

    def test_terkunci_menolak_transisi_selain_buka_revisi(self):
        p = self.program(self.l1)
        jalankan_aksi(p, 'TETAPKAN', self.k1)
        for aksi in ('AJUKAN', 'SETUJUI', 'TETAPKAN', 'KEMBALIKAN'):
            with self.assertRaises(AlurDitolak):
                jalankan_aksi(p, aksi, self.k1, CATATAN)
        self.assertEqual(alur.aksi_tersedia(p, self.k1), ['BUKA_REVISI'])


class GatekeepingTests(AlurDasar):
    def test_p5_prg_inst_diblokir_bila_rk_unit_belum_disetujui(self):
        inst = self.program(self.l3)
        rk = self.program(self.l4)
        self.assertEqual(rk.induk, inst)
        with self.assertRaises(AlurDitolak) as ctx:
            jalankan_aksi(inst, 'AJUKAN', self.k3)
        self.assertIn(rk.nomor, str(ctx.exception))
        inst.refresh_from_db()
        self.assertEqual(inst.status, 'DRAF')
        jalankan_aksi(rk, 'AJUKAN', self.k4)
        jalankan_aksi(rk, 'SETUJUI', self.k3)
        jalankan_aksi(inst, 'AJUKAN', self.k3)
        self.assertEqual(inst.status, 'DIAJUKAN')

    def test_p5_unit_l4_tanpa_rk_unit_jadi_peringatan(self):
        inst = self.program(self.l3)
        self.program(self.l4)
        pesan = alur.peringatan_ajukan(inst)
        self.assertEqual(len(pesan), 1)
        self.assertIn(self.l4b.name, pesan[0])
        self.assertNotIn(self.l4.name, pesan[0])
        rk = ProgramKerja.objects.get(unit=self.l4)
        jalankan_aksi(rk, 'AJUKAN', self.k4)
        jalankan_aksi(rk, 'SETUJUI', self.k3)
        jalankan_aksi(inst, 'AJUKAN', self.k3)  # peringatan tidak menghalangi
        self.assertEqual(inst.status, 'DIAJUKAN')

    def test_penetapan_berantai_rk_unit_ikut_ditetapkan(self):
        inst = self.program(self.l3)
        rk_ok = self.program(self.l4)
        jalankan_aksi(rk_ok, 'AJUKAN', self.k4)
        jalankan_aksi(rk_ok, 'SETUJUI', self.k3)
        jalankan_aksi(inst, 'AJUKAN', self.k3)
        # RK-UNIT draf baru muncul setelah pengajuan: tidak ikut ditetapkan
        rk_draf = self.program(self.l4b)
        ProgramKerja.objects.filter(pk=rk_draf.pk).update(induk=inst)
        jalankan_aksi(inst, 'TERUSKAN', self.k2)
        jalankan_aksi(inst, 'TETAPKAN', self.k1)
        rk_ok.refresh_from_db()
        rk_draf.refresh_from_db()
        self.assertEqual(rk_ok.status, 'DITETAPKAN')
        self.assertEqual(rk_draf.status, 'DRAF')
        ikut = rk_ok.jejak.get(aksi='TETAPKAN')
        self.assertEqual(ikut.catatan, f'Ikut penetapan {inst.nomor}')
        self.assertEqual(ikut.oleh, self.k1)
        self.assertEqual(rk_draf.jejak.count(), 0)
        self.assertTrue(
            AuditLog.objects.filter(object_repr=rk_ok.nomor, detail__contains='TETAPKAN').exists())

    def test_pemeriksa_terdaftar_menghalangi(self):
        def pemeriksa_uji(program):
            return ['Dokumen belum lengkap.']
        with mock.patch.object(alur, 'PEMERIKSA_AJUKAN', []), \
                mock.patch.object(alur, 'MODUL_PEMERIKSA', ()):
            alur.daftarkan_pemeriksa(pemeriksa_uji)
            alur.daftarkan_pemeriksa(pemeriksa_uji)  # idempoten
            self.assertEqual(len(alur.PEMERIKSA_AJUKAN), 1)
            p = self.program(self.l4)
            with self.assertRaises(AlurDitolak) as ctx:
                jalankan_aksi(p, 'AJUKAN', self.k4)
            self.assertIn('Dokumen belum lengkap.', str(ctx.exception))
            self.assertEqual(p.jejak.count(), 0)

    def test_muat_pemeriksa_lazy_dari_modul_terdaftar(self):
        nama = 'akreditasi.tests_proker_alur_stub'
        sys.modules.pop(nama, None)
        self.addCleanup(sys.modules.pop, nama, None)
        with mock.patch.object(alur, 'PEMERIKSA_AJUKAN', []), \
                mock.patch.object(alur, 'PERINGATAN_AJUKAN', []), \
                mock.patch.object(alur, 'MODUL_PEMERIKSA', (nama, 'akreditasi.tidak_ada_modul')):
            p = self.program(self.l4)
            with self.assertRaises(AlurDitolak) as ctx:
                jalankan_aksi(p, 'AJUKAN', self.k4)
            self.assertIn('Pemeriksa stub menghalangi.', str(ctx.exception))
            self.assertIn('Peringatan stub.', alur.peringatan_ajukan(p))

    def test_galat_dalam_modul_pemeriksa_tidak_ditelan(self):
        with mock.patch.object(alur, 'MODUL_PEMERIKSA', ('akreditasi.tests_proker_alur_rusak',)), \
                mock.patch.object(alur.importlib.util, 'find_spec', return_value=object()), \
                mock.patch.object(alur.importlib, 'import_module', side_effect=RuntimeError('rusak')):
            with self.assertRaisesMessage(RuntimeError, 'rusak'):
                alur.muat_pemeriksa()


class RevisiTests(AlurDasar):
    def test_revisi(self):
        p = self.program(self.l1)
        jalankan_aksi(p, 'TETAPKAN', self.k1)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'BUKA_REVISI', self.k1)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'BUKA_REVISI', self.k2, CATATAN)
        with self.assertRaises(AlurDitolak):
            jalankan_aksi(p, 'BUKA_REVISI', self.admin, CATATAN)
        jalankan_aksi(p, 'BUKA_REVISI', self.k1, CATATAN)
        p.refresh_from_db()
        self.assertEqual(p.status, 'DRAF')
        self.assertEqual(p.revisi, 1)
        self.assertTrue(p.nomor.endswith('/Rev.1'))
        jalankan_aksi(p, 'TETAPKAN', self.k1)
        jalankan_aksi(p, 'BUKA_REVISI', self.k1, CATATAN)
        self.assertTrue(p.nomor.endswith('-01/Rev.2'))
        self.assertEqual(p.jejak.filter(aksi='BUKA_REVISI').count(), 2)


class PenguncianBarisTests(AlurDasar):
    def test_jalankan_aksi_mengunci_baris_program(self):
        asli = QuerySet.select_for_update
        model_terkunci = []

        def pembungkus(qs, *a, **kw):
            model_terkunci.append(qs.model)
            return asli(qs, *a, **kw)

        p = self.program(self.l4)
        with mock.patch.object(QuerySet, 'select_for_update', pembungkus):
            jalankan_aksi(p, 'AJUKAN', self.k4)
        self.assertIn(ProgramKerja, model_terkunci)
