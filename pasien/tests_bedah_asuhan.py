"""Task 4.2: Poli Bedah Langkah 9, asuhan terstruktur SDKI-SLKI-SIKI, IDNT/PES, dan DRP PCNE."""
from django.core.exceptions import PermissionDenied

from akreditasi.system_models import SystemConfig
from klinis.models import (
    MasterDrp, MasterIdnt, Pemetaan3S, SdkiDiagnosis, SikiIntervensi, SlkiLuaran,
)
from pasien.models import IgdAssessmentWorkflow
from pasien.services import asuhan_bedah
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.services.poli_rbac import FILL_ROLES
from pasien.tests_bedah_step12 import BedahFixture
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS, RAJAL_JANTUNG_STEPS

BEDAH = 'RAJAL_BEDAH'


class Master3S:
    @classmethod
    def buat_3s(cls):
        cls.sdki = SdkiDiagnosis.objects.create(kode='D.0077', nama='Nyeri Akut')
        cls.slki_a = SlkiLuaran.objects.create(kode='L.08066', nama='Tingkat Nyeri')
        cls.slki_b = SlkiLuaran.objects.create(kode='L.08065', nama='Kontrol Nyeri')
        cls.siki_a = SikiIntervensi.objects.create(kode='I.08238', nama='Manajemen Nyeri')
        cls.siki_b = SikiIntervensi.objects.create(kode='I.08243', nama='Pemberian Analgesik')
        Pemetaan3S.objects.create(sdki=cls.sdki, slki=cls.slki_b, siki=cls.siki_b, prioritas=2)
        Pemetaan3S.objects.create(sdki=cls.sdki, slki=cls.slki_a, siki=cls.siki_a, prioritas=1)


class UsulanDanPesTest(Master3S, BedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.buat_3s()

    def test_usulan_3s_dari_pemetaan_terurut_prioritas(self):
        hasil = asuhan_bedah.usulan_3s('D.0077')
        self.assertEqual(hasil['sdki'], {'kode': 'D.0077', 'nama': 'Nyeri Akut'})
        self.assertEqual([x['kode'] for x in hasil['slki']], ['L.08066', 'L.08065'])
        self.assertEqual([x['prioritas'] for x in hasil['slki']], [1, 2])
        self.assertEqual([x['kode'] for x in hasil['siki']], ['I.08238', 'I.08243'])

    def test_usulan_3s_kode_tak_dikenal_kosong(self):
        self.assertEqual(asuhan_bedah.usulan_3s('X.9999'),
                         {'sdki': None, 'slki': [], 'siki': []})

    def test_pes_tersusun_dari_tiga_bagian(self):
        self.assertEqual(
            asuhan_bedah.pernyataan_pes('Asupan oral tidak adekuat', 'nyeri pasca operasi',
                                        'asupan kurang dari 50 persen kebutuhan'),
            'Asupan oral tidak adekuat berkaitan dengan nyeri pasca operasi ditandai dengan '
            'asupan kurang dari 50 persen kebutuhan')

    def test_pes_bagian_kosong_valueerror(self):
        for argumen in (('', 'b', 'c'), ('a', '  ', 'c'), ('a', 'b', '')):
            with self.assertRaises(ValueError):
                asuhan_bedah.pernyataan_pes(*argumen)


class Langkah9Asuhan(Master3S, BedahFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.buat_3s()
        cls.gizi_b = cls._account('gizi_bedah', 'NUTRISIONIS', cls.unit_b)
        cls.farmasi_b = cls._account('farmasi_bedah', 'APOTEKER', cls.unit_b)

    def setUp(self):
        # get_solo menyimpan objek di cache proses; flag AI tes lain tidak boleh bocor.
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def versi(self):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return wf.version if wf else 0

    def simpan9(self, payload, user=None):
        return save_step(self.visit_b.pk, user or self.dpjp_b, 9, payload, self.versi(),
                         service_line=BEDAH)

    def galat9(self, payload, user=None):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan9(payload, user)
        return ctx.exception.errors

    def draft9(self):
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b).draft_payload['9']

    def idnt(self):
        return MasterIdnt.objects.create(kode='NI-1.2', domain='NI', label='Asupan oral tidak adekuat',
                                         sumber='uji')


class KeperawatanTest(Langkah9Asuhan):
    def test_kode_sdki_tak_ada_di_master_ditolak(self):
        galat = self.galat9({'asuhan_keperawatan': {'sdki_kode': 'D.9999'}}, self.nurse_b)
        self.assertIn('sdki_kode', galat)

    def test_kode_slki_siki_tak_ada_di_master_ditolak(self):
        galat = self.galat9({'asuhan_keperawatan': {
            'sdki_kode': 'D.0077', 'slki_kode': 'L.0', 'siki_kode': 'I.0'}}, self.nurse_b)
        self.assertEqual(set(galat), {'slki_kode', 'siki_kode'})

    def test_payload_tersimpan_dan_terbaca_ulang(self):
        self.simpan9({'asuhan_keperawatan': {
            'sdki_kode': 'D.0077', 'slki_kode': 'L.08066', 'siki_kode': 'I.08238'},
            'sumber_isian': {'sdki_kode': 'MASTER', 'slki_kode': 'MASTER'}}, self.nurse_b)
        draf = self.draft9()
        self.assertEqual(draf['asuhan_keperawatan']['siki_kode'], 'I.08238')
        self.assertEqual(draf['sumber_isian'], {'sdki_kode': 'MASTER', 'slki_kode': 'MASTER'})

    def test_hanya_perawat_menulis_keperawatan_hanya_gizi_menulis_idnt(self):
        self.idnt()
        with self.assertRaises(PermissionDenied):
            self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'}}, self.gizi_b)
        with self.assertRaises(PermissionDenied):
            self.simpan9({'asuhan_gizi': {'idnt_kode': 'NI-1.2'}}, self.nurse_b)
        with self.assertRaises(PermissionDenied):
            self.simpan9({'asuhan_farmasi': {'drp_catatan': 'x'}}, self.gizi_b)
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'}}, self.nurse_b)
        self.assertEqual(self.draft9()['asuhan_keperawatan'], {'sdki_kode': 'D.0077'})

    def test_langkah_8_tetap_hanya_dpjp(self):
        self.assertEqual(FILL_ROLES[8], frozenset({'DPJP'}))
        for user in (self.nurse_b, self.gizi_b, self.farmasi_b):
            with self.assertRaises(PermissionDenied):
                save_step(self.visit_b.pk, user, 8, {'indikasi_klasifikasi': 'x'}, self.versi(),
                          service_line=BEDAH)


class GiziTest(Langkah9Asuhan):
    def test_idnt_butuh_etiologi_dan_tanda_gejala(self):
        self.idnt()
        galat = self.galat9({'asuhan_gizi': {'idnt_kode': 'NI-1.2'}}, self.gizi_b)
        self.assertEqual(set(galat), {'idnt_etiologi', 'idnt_tanda_gejala'})

    def test_pes_server_menimpa_kiriman_klien(self):
        self.idnt()
        self.simpan9({'asuhan_gizi': {
            'idnt_kode': 'NI-1.2', 'idnt_etiologi': 'nyeri pasca operasi',
            'idnt_tanda_gejala': 'asupan kurang dari 50 persen', 'idnt_pes': 'KIRIMAN PALSU'}},
            self.gizi_b)
        self.assertEqual(
            self.draft9()['asuhan_gizi']['idnt_pes'],
            'Asupan oral tidak adekuat berkaitan dengan nyeri pasca operasi ditandai dengan '
            'asupan kurang dari 50 persen')

    def test_idnt_kode_tak_ada_di_master_berisi_ditolak(self):
        self.idnt()
        galat = self.galat9({'asuhan_gizi': {
            'idnt_kode': 'NI-9.9', 'idnt_etiologi': 'a', 'idnt_tanda_gejala': 'b'}}, self.gizi_b)
        self.assertIn('idnt_kode', galat)

    def test_master_kosong_menerima_isian_manual_dan_menolak_sumber_master(self):
        self.assertFalse(MasterIdnt.objects.exists())
        isi = {'idnt_kode': 'Teks bebas', 'idnt_etiologi': 'a', 'idnt_tanda_gejala': 'b'}
        self.simpan9({'asuhan_gizi': isi, 'sumber_isian': {'idnt_kode': 'MANUAL'}}, self.gizi_b)
        self.assertEqual(self.draft9()['asuhan_gizi']['idnt_kode'], 'Teks bebas')
        galat = self.galat9({'asuhan_gizi': isi, 'sumber_isian': {'idnt_kode': 'MASTER'}},
                            self.gizi_b)
        self.assertIn('sumber_isian', galat)


class FarmasiTest(Langkah9Asuhan):
    def setUp(self):
        super().setUp()
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.1', label='Tidak ada efek', sumber='uji')
        MasterDrp.objects.create(jenis='PENYEBAB', kode='C1.1', label='Obat tidak sesuai',
                                 sumber='uji')

    def test_drp_masalah_dan_penyebab_dari_master_yang_benar(self):
        galat = self.galat9({'asuhan_farmasi': {'drp_masalah': 'C1.1', 'drp_penyebab': 'P1.1'}},
                            self.farmasi_b)
        self.assertEqual(set(galat), {'drp_masalah', 'drp_penyebab'})
        self.simpan9({'asuhan_farmasi': {'drp_masalah': 'P1.1', 'drp_penyebab': 'C1.1',
                                         'drp_catatan': 'Pantau'}}, self.farmasi_b)
        self.assertEqual(self.draft9()['asuhan_farmasi']['drp_penyebab'], 'C1.1')

    def test_drp_nonaktif_tidak_dihitung_dan_master_kosong_per_jenis(self):
        MasterDrp.objects.filter(jenis='PENYEBAB').update(aktif=False)
        self.simpan9({'asuhan_farmasi': {'drp_masalah': 'P1.1', 'drp_penyebab': 'bebas'}},
                     self.farmasi_b)
        galat = self.galat9({'asuhan_farmasi': {'drp_masalah': 'bebas'}}, self.farmasi_b)
        self.assertIn('drp_masalah', galat)


class SumberIsianTest(Langkah9Asuhan):
    def test_sumber_ai_ditolak_saat_ai_poli_mati(self):
        galat = self.galat9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                             'sumber_isian': {'sdki_kode': 'AI'}}, self.nurse_b)
        self.assertIn('sumber_isian', galat)

    def test_sumber_ai_diterima_saat_ai_poli_aktif(self):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled = cfg.ai_enable_poli = True
        cfg.save()
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                      'sumber_isian': {'sdki_kode': 'AI'}}, self.nurse_b)
        self.assertEqual(self.draft9()['sumber_isian'], {'sdki_kode': 'AI'})

    def test_sumber_untuk_isian_kosong_ditolak(self):
        galat = self.galat9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                             'sumber_isian': {'siki_kode': 'MASTER'}}, self.nurse_b)
        self.assertIn('sumber_isian', galat)


class KepemilikanSumberTest(Langkah9Asuhan):
    def siapkan(self):
        MasterIdnt.objects.create(kode='NI-1.2', domain='NI', label='Asupan oral tidak adekuat',
                                  sumber='uji')
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                      'sumber_isian': {'sdki_kode': 'MASTER'}}, self.nurse_b)

    def gizi_isi(self):
        return {'idnt_kode': 'NI-1.2', 'idnt_etiologi': 'a', 'idnt_tanda_gejala': 'b'}

    def test_simpan_gizi_tidak_menghapus_sumber_perawat(self):
        self.siapkan()
        self.simpan9({'asuhan_gizi': self.gizi_isi(),
                      'sumber_isian': {'idnt_kode': 'MASTER'}}, self.gizi_b)
        self.assertEqual(self.draft9()['sumber_isian'],
                         {'sdki_kode': 'MASTER', 'idnt_kode': 'MASTER'})

    def test_kamus_penuh_tak_berubah_tetap_sah(self):
        self.siapkan()
        self.simpan9({'asuhan_gizi': self.gizi_isi(),
                      'sumber_isian': {'sdki_kode': 'MASTER', 'idnt_kode': 'MASTER'}}, self.gizi_b)
        self.assertEqual(self.draft9()['sumber_isian']['sdki_kode'], 'MASTER')

    def test_mengubah_sumber_milik_profesi_lain_ditolak(self):
        self.siapkan()
        with self.assertRaises(PermissionDenied):
            self.simpan9({'sumber_isian': {'sdki_kode': 'MANUAL'}}, self.gizi_b)
        with self.assertRaises(PermissionDenied):
            self.simpan9({'sumber_isian': {'drp_masalah': 'MANUAL'}}, self.nurse_b)
        self.assertEqual(self.draft9()['sumber_isian'], {'sdki_kode': 'MASTER'})

    def test_aturan_tetap_berlaku_pada_hasil_gabungan(self):
        self.siapkan()
        galat = self.galat9({'sumber_isian': {'siki_kode': 'MASTER'}}, self.nurse_b)
        self.assertIn('sumber_isian', galat)

    def test_pesan_penolakan_menyebut_peran_pemilik(self):
        with self.assertRaises(PermissionDenied) as ctx:
            self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'}}, self.gizi_b)
        self.assertIn('hanya dapat diubah Perawat atau DPJP', str(ctx.exception))
        with self.assertRaises(PermissionDenied) as ctx:
            self.simpan9({'asuhan_gizi': {'idnt_kode': 'x'}}, self.nurse_b)
        self.assertIn('hanya dapat diubah Gizi atau DPJP', str(ctx.exception))

    def test_pesan_isian_khusus_dpjp_tetap(self):
        with self.assertRaises(PermissionDenied) as ctx:
            self.simpan9({'rencana_terapi': 'x'}, self.nurse_b)
        self.assertEqual(str(ctx.exception), 'Isian Rencana terapi hanya dapat diubah DPJP.')


class SumberKosongDanWarisanTest(Langkah9Asuhan):
    def setUp(self):
        super().setUp()
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.1', label='Tidak ada efek', sumber='uji')
        self.idnt_obj = MasterIdnt.objects.create(
            kode='NI-1.2', domain='NI', label='Asupan oral tidak adekuat', sumber='uji')

    def isi_tiga_profesi(self):
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                      'sumber_isian': {'sdki_kode': 'MASTER'}}, self.nurse_b)
        self.simpan9({'asuhan_gizi': {'idnt_kode': 'NI-1.2', 'idnt_etiologi': 'a',
                                      'idnt_tanda_gejala': 'b'},
                      'sumber_isian': {'idnt_kode': 'MASTER'}}, self.gizi_b)
        self.simpan9({'asuhan_farmasi': {'drp_masalah': 'P1.1'},
                      'sumber_isian': {'drp_masalah': 'MASTER'}}, self.farmasi_b)

    def test_sumber_isian_none_atau_kosong_berarti_tanpa_perubahan(self):
        self.isi_tiga_profesi()
        utuh = {'sdki_kode': 'MASTER', 'idnt_kode': 'MASTER', 'drp_masalah': 'MASTER'}
        for kosong in (None, ''):
            self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                          'sumber_isian': kosong}, self.nurse_b)
            self.assertEqual(self.draft9()['sumber_isian'], utuh)

    def test_sumber_ai_lama_tidak_memblokir_simpan_lain_tetapi_ai_baru_ditolak(self):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled = cfg.ai_enable_poli = True
        cfg.save()
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                      'sumber_isian': {'sdki_kode': 'AI'}}, self.nurse_b)
        cfg.ai_enabled = cfg.ai_enable_poli = False
        cfg.save()
        SystemConfig._solo_cache = None
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077', 'slki_kode': 'L.08066'}},
                     self.nurse_b)
        self.assertEqual(self.draft9()['sumber_isian'], {'sdki_kode': 'AI'})
        galat = self.galat9({'sumber_isian': {'slki_kode': 'AI'}}, self.nurse_b)
        self.assertIn('sumber_isian', galat)

    def test_idnt_teks_bebas_lama_tidak_memblokir_setelah_master_terisi(self):
        self.idnt_obj.delete()
        self.simpan9({'asuhan_gizi': {'idnt_kode': 'Teks bebas', 'idnt_etiologi': 'a',
                                      'idnt_tanda_gejala': 'b'},
                      'sumber_isian': {'idnt_kode': 'MANUAL'}}, self.gizi_b)
        MasterIdnt.objects.create(kode='NI-1.2', domain='NI', label='Asupan', sumber='uji')
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'}}, self.nurse_b)
        self.assertEqual(self.draft9()['asuhan_gizi']['idnt_kode'], 'Teks bebas')
        galat = self.galat9({'asuhan_gizi': {'idnt_kode': 'NI-9.9', 'idnt_etiologi': 'a',
                                             'idnt_tanda_gejala': 'b'}}, self.gizi_b)
        self.assertIn('idnt_kode', galat)

    def test_simpan_jantung_langkah_9_tak_berubah(self):
        wf = save_step(self.visit.pk, self.nurse, 9, {'cppt_ringkas': 'Kontrol baik'}, 0,
                       service_line='RAJAL_JANTUNG')
        self.assertEqual(wf.draft_payload['9'], {'cppt_ringkas': 'Kontrol baik'})


class SkemaTest(BedahFixture):
    def test_skema_jantung_tidak_berubah(self):
        nama = {f.name for f in RAJAL_JANTUNG_STEPS[9].fields}
        for baru in ('asuhan_keperawatan', 'asuhan_gizi', 'asuhan_farmasi', 'sumber_isian'):
            self.assertNotIn(baru, nama)

    def test_skema_bedah_memuat_kelompok_dengan_peran(self):
        spec = {f.name: f for f in RAJAL_BEDAH_STEPS[9].fields}
        self.assertEqual(spec['asuhan_keperawatan'].roles, frozenset({'PERAWAT', 'DPJP'}))
        self.assertEqual(spec['asuhan_gizi'].roles, frozenset({'GIZI', 'DPJP'}))
        self.assertEqual(spec['asuhan_farmasi'].roles, frozenset({'FARMASI', 'DPJP'}))
        self.assertEqual(spec['asuhan_gizi'].kind, 'group')
        self.assertEqual(
            {c.name for c in spec['sumber_isian'].children},
            {'sdki_kode', 'slki_kode', 'siki_kode', 'idnt_kode', 'drp_masalah', 'drp_penyebab'})
