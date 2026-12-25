"""Tes layanan penetapan IMUT, target bertahap, capaian tahunan, dan lingkup indikator."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from akreditasi import proker_akses as akses
from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import CapaianTahunanManual, ProgramKerja, TargetIndikator
from akreditasi.proker_services import indikator as svc
from akreditasi.proker_services.alur import AlurDitolak
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import make_unit, make_user

TAHUN = 2027


class LayananIndikatorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None)
        cls.rs = make_unit('T32-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T32-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.inst = make_unit('T32-INST', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.bangsal = make_unit('T32-BA', 'Bangsal A', jenjang_proker=4, induk_proker=cls.inst)
        cls.lain = make_unit('T32-LAIN', 'Bangsal Lain', jenjang_proker=4, induk_proker=cls.inst)
        cls.kepala_rs = make_user('t32_kepala_rs', 'KEPALA_UNIT', unit=cls.rs)
        cls.kepala_inst = make_user('t32_kepala_inst', 'KEPALA_UNIT', unit=cls.inst)
        cls.kepala_bangsal = make_user('t32_kepala_ba', 'KEPALA_UNIT', unit=cls.bangsal)
        cls.kepala_lain = make_user('t32_kepala_lain', 'KEPALA_UNIT', unit=cls.lain)
        cls.program = ProgramKerja.objects.create(
            jenis='RK_UNIT', unit=cls.bangsal, tahun=TAHUN, nomor='RK-T32-BA-2027-01')
        cls.program_inst = ProgramKerja.objects.create(
            jenis='PRG_INST', unit=cls.inst, tahun=TAHUN, nomor='PRG-T32-INST-2027-01')

    def _ind(self, kode='T32-1', unit=None, **kw):
        data = dict(
            nama_indikator='Kepatuhan Cuci Tangan', kode_indikator=kode,
            unit=unit or self.bangsal, jenis='IMU', dimensi_mutu='AMAN',
            numerator='Patuh', denominator='Peluang', target_nilai=Decimal('85'), satuan='%')
        data.update(kw)
        return IndikatorMutu.objects.create(**data)

    def _catat(self, ind, bulan, num, den, tahun=TAHUN):
        return CatatanIndikator.objects.create(
            indikator=ind, bulan=bulan, tahun=tahun, nilai_numerator=num, nilai_denominator=den)

    # usulan dan keputusan
    def test_hanya_disetujui_muncul_di_tahap_7(self):
        a, b, c = self._ind('A'), self._ind('B'), self._ind('C')
        pa = svc.usulkan_indikator(self.program, a)
        pb = svc.usulkan_indikator(self.program, b)
        svc.usulkan_indikator(self.program, c)
        svc.putuskan_indikator(pa, 'SETUJUI', self.kepala_inst)
        svc.putuskan_indikator(pb, 'TOLAK', self.kepala_inst, 'Tidak sesuai masalah unit')
        self.assertEqual([p.pk for p in svc.indikator_disetujui(self.program)], [pa.pk])

    def test_usulkan_idempoten(self):
        ind = self._ind()
        p1 = svc.usulkan_indikator(self.program, ind)
        p2 = svc.usulkan_indikator(self.program, ind)
        self.assertEqual(p1.pk, p2.pk)
        self.assertEqual(self.program.indikator.count(), 1)

    def test_usulkan_ulang_ditolak_kembali_ke_usulan_catatan_di_audit(self):
        ind = self._ind()
        pi = svc.usulkan_indikator(self.program, ind)
        svc.putuskan_indikator(pi, 'TOLAK', self.kepala_inst, 'Belum relevan dengan masalah')
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DITOLAK')
        ulang = svc.usulkan_indikator(self.program, ind)
        self.assertEqual(ulang.pk, pi.pk)
        ulang.refresh_from_db()
        self.assertEqual(ulang.status_penetapan, 'USULAN')
        self.assertIsNone(ulang.disetujui_oleh)
        self.assertIsNone(ulang.disetujui_at)
        self.assertEqual(ulang.catatan, '')
        self.assertTrue(AuditLog.objects.filter(
            model_name='ProgramIndikator', detail__contains='Belum relevan dengan masalah').exists())

    def test_usulkan_ulang_disetujui_tidak_berubah(self):
        ind = self._ind()
        pi = svc.usulkan_indikator(self.program, ind)
        svc.putuskan_indikator(pi, 'SETUJUI', self.kepala_inst)
        self.assertEqual(
            svc.usulkan_indikator(self.program, ind).status_penetapan, 'DISETUJUI')

    def test_setujui_mengisi_penyetuju_dan_audit(self):
        pi = svc.usulkan_indikator(self.program, self._ind())
        hasil = svc.putuskan_indikator(pi, 'SETUJUI', self.kepala_inst, 'Sesuai')
        hasil.refresh_from_db()
        self.assertEqual(hasil.status_penetapan, 'DISETUJUI')
        self.assertEqual(hasil.disetujui_oleh, self.kepala_inst)
        self.assertIsNotNone(hasil.disetujui_at)
        self.assertTrue(AuditLog.objects.filter(
            model_name='ProgramIndikator', user=self.kepala_inst).exists())

    def test_tolak_butuh_catatan_10_karakter(self):
        pi = svc.usulkan_indikator(self.program, self._ind())
        for catatan in ('', '   ', 'pendek', '  123456789  '):
            with self.assertRaises(ValidationError):
                svc.putuskan_indikator(pi, 'TOLAK', self.kepala_inst, catatan)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        svc.putuskan_indikator(pi, 'TOLAK', self.kepala_inst, '1234567890')
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DITOLAK')
        self.assertEqual(pi.catatan, '1234567890')

    def test_kepala_unit_sendiri_tidak_bisa_menyetujui_usulan_unitnya(self):
        pi = svc.usulkan_indikator(self.program, self._ind())
        for user in (self.kepala_bangsal, self.kepala_lain, self.kepala_rs):
            with self.assertRaises(AlurDitolak):
                svc.putuskan_indikator(pi, 'SETUJUI', user)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertFalse(AuditLog.objects.filter(model_name='ProgramIndikator', aksi='UPDATE').exists())

    def test_putuskan_hanya_dari_usulan(self):
        pi = svc.usulkan_indikator(self.program, self._ind())
        svc.putuskan_indikator(pi, 'SETUJUI', self.kepala_inst)
        for keputusan, catatan in (('SETUJUI', ''), ('TOLAK', 'Catatan yang cukup panjang')):
            with self.assertRaises(ValidationError):
                svc.putuskan_indikator(pi, keputusan, self.kepala_inst, catatan)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DISETUJUI')

    def test_keputusan_tidak_dikenal(self):
        pi = svc.usulkan_indikator(self.program, self._ind())
        with self.assertRaises(ValidationError):
            svc.putuskan_indikator(pi, 'BATAL', self.kepala_inst)

    # target
    def test_target_efektif_p8(self):
        ind = self._ind(target_nilai=Decimal('85'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'tahunan'), Decimal('85'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'bulanan', 5), Decimal('85'))
        svc.atur_target(ind, TAHUN, Decimal('90'), {2: Decimal('95')})
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'semester', 1), Decimal('90'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'tahunan'), Decimal('90'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'triwulan', 2), Decimal('95'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'triwulan', 3), Decimal('90'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'bulanan', 5), Decimal('95'))
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'bulanan', 7), Decimal('90'))
        self.assertEqual(svc.target_efektif(ind, TAHUN + 1, 'bulanan', 5), Decimal('85'))

    def test_atur_target_upsert_dan_hapus_triwulan_kosong(self):
        ind = self._ind()
        svc.atur_target(ind, TAHUN, Decimal('90'), {1: Decimal('80'), 2: Decimal('85')})
        svc.atur_target(ind, TAHUN, Decimal('92'), {1: Decimal('81'), 2: None})
        nilai = {t.triwulan: t.nilai for t in TargetIndikator.objects.filter(indikator=ind, tahun=TAHUN)}
        self.assertEqual(nilai, {0: Decimal('92.00'), 1: Decimal('81.00')})
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'triwulan', 2), Decimal('92.00'))

    def test_atur_target_persen_di_luar_0_100_ditolak_tanpa_menyimpan(self):
        ind = self._ind(tipe_pengukuran='persen')
        for tahunan, tw in ((Decimal('101'), {}), (Decimal('90'), {1: Decimal('100.5')}),
                            (Decimal('-1'), {})):
            with self.assertRaises(ValidationError):
                svc.atur_target(ind, TAHUN, tahunan, tw)
        self.assertFalse(TargetIndikator.objects.filter(indikator=ind).exists())

    def test_atur_target_rate_absolut_hanya_tidak_negatif(self):
        ind = self._ind('RATE', tipe_pengukuran='rate_absolut', faktor_pengali=1000)
        svc.atur_target(ind, TAHUN, Decimal('250'), {1: Decimal('300')})
        self.assertEqual(svc.target_efektif(ind, TAHUN, 'triwulan', 1), Decimal('300.00'))
        with self.assertRaises(ValidationError):
            svc.atur_target(ind, TAHUN, Decimal('-1'), {})

    def test_atur_target_triwulan_tidak_sah(self):
        ind = self._ind()
        with self.assertRaises(ValidationError):
            svc.atur_target(ind, TAHUN, Decimal('90'), {5: Decimal('90')})
        self.assertFalse(TargetIndikator.objects.filter(indikator=ind).exists())

    # capaian
    def test_capaian_tahun_data_mengalahkan_manual(self):
        ind = self._ind()
        self._catat(ind, 1, 8, 10)
        self._catat(ind, 2, 9, 10)
        CapaianTahunanManual.objects.create(indikator=ind, tahun=TAHUN, nilai=Decimal('50'), sumber='Laporan')
        nilai, sumber = svc.capaian_tahun(ind, TAHUN)
        self.assertEqual((nilai, sumber), (Decimal('85.00'), 'DATA'))

    def test_capaian_tahun_data_bertipe_decimal(self):
        ind = self._ind()
        self._catat(ind, 1, 1, 3)
        nilai, sumber = svc.capaian_tahun(ind, TAHUN)
        self.assertIsInstance(nilai, Decimal)
        self.assertEqual(nilai, Decimal('33.33'))
        self.assertEqual(sumber, 'DATA')

    def test_capaian_tahun_manual_bila_tanpa_data(self):
        ind = self._ind()
        self._catat(ind, 1, 0, 0)
        CapaianTahunanManual.objects.create(indikator=ind, tahun=TAHUN, nilai=Decimal('79'), sumber='Laporan')
        self.assertEqual(svc.capaian_tahun(ind, TAHUN), (Decimal('79.00'), 'MANUAL'))

    def test_capaian_tahun_kosong(self):
        ind = self._ind()
        CapaianTahunanManual.objects.create(indikator=ind, tahun=TAHUN - 1, nilai=Decimal('79'), sumber='x')
        self.assertEqual(svc.capaian_tahun(ind, TAHUN), (None, None))

    # lingkup indikator (F16)
    def test_indikator_dalam_lingkup(self):
        milik = self._ind('OWN', unit=self.bangsal)
        anak = self._ind('ANAK', unit=self.bangsal)
        lain = self._ind('LAIN', unit=self.lain)
        tanpa_unit = self._ind('NOL', unit=self.bangsal)
        IndikatorMutu.objects.filter(pk=tanpa_unit.pk).update(unit=None)
        tanpa_unit.refresh_from_db()
        self.assertTrue(akses.indikator_dalam_lingkup(self.kepala_bangsal, self.program, milik))
        self.assertTrue(akses.indikator_dalam_lingkup(self.kepala_inst, self.program_inst, anak))
        self.assertFalse(akses.indikator_dalam_lingkup(self.kepala_bangsal, self.program, lain))
        self.assertFalse(akses.indikator_dalam_lingkup(self.kepala_bangsal, self.program, tanpa_unit))
        self.assertFalse(akses.indikator_dalam_lingkup(self.kepala_lain, self.program, milik))

    def test_program_disetujui_lain_ikut_diperingatkan(self):
        ind = self._ind()
        for status, ikut in (('DRAF', False), ('DIAJUKAN', False), ('DISETUJUI', True),
                             ('DITETAPKAN', True)):
            with self.subTest(status=status):
                ProgramKerja.objects.filter(pk=self.program_inst.pk).update(status=status)
                svc.ProgramIndikator.objects.get_or_create(
                    program=self.program_inst, indikator=ind)
                self.assertEqual(
                    svc.program_ditetapkan_lain(self.program, ind),
                    [self.program_inst.nomor] if ikut else [])
