"""Task 4.2: Poli Bedah Langkah 9, asuhan terstruktur SDKI-SLKI-SIKI, IDNT/PES, dan DRP PCNE."""
from django.core.exceptions import PermissionDenied

from klinis.models import Pemetaan3S, SdkiDiagnosis, SikiIntervensi, SlkiLuaran
from pasien import poli_registry
from pasien.models import IgdAssessmentWorkflow
from pasien.services import asuhan_bedah
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.services.poli_rbac import FILL_ROLES
from pasien.tests_bedah_step12 import BedahFixture
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS, RAJAL_JANTUNG_STEPS

BEDAH = 'RAJAL_BEDAH'


def tulis_asuhan_lama(visit, isi):
    """Asuhan dari Langkah 9 versi lama, ditulis langsung: jalur simpan tidak menerimanya lagi."""
    poli = poli_registry.by_unit_code(visit.unit_kerja.code)
    wf, _ = IgdAssessmentWorkflow.objects.get_or_create(
        kunjungan=visit, defaults={'origin_unit': visit.unit_kerja,
                                   'service_line': poli.service_line,
                                   'schema_key': poli.schema_key})
    wf.draft_payload = {**wf.draft_payload, '9': {**wf.draft_payload.get('9', {}), **isi}}
    wf.version = max(wf.version, 1)
    wf.save(update_fields=['draft_payload', 'version'])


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


class IsianLamaDitutupTest(Langkah9Asuhan):
    """Asuhan diisi di Langkah 8: Langkah 9 tidak lagi menerima nilai asuhan baru."""

    LAMA = {
        'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
        'asuhan_gizi': {'idnt_kode': 'Asupan kurang', 'idnt_etiologi': 'nyeri',
                        'idnt_tanda_gejala': 'porsi sisa', 'idnt_pes': 'Kalimat lama'},
        'asuhan_farmasi': {'drp_masalah': 'Interaksi', 'drp_catatan': 'Pantau'},
        'sumber_isian': {'sdki_kode': 'MASTER'},
    }
    #: Bentuk dict dan bentuk bertitik seperti yang dikirim formulir.
    KIRIMAN = {
        'asuhan_keperawatan': {'sdki_kode': 'D.0077', 'slki_kode': 'L.08066'},
        'asuhan_gizi.idnt_kode': 'Lain', 'asuhan_gizi.idnt_etiologi': 'x',
        'asuhan_gizi.idnt_tanda_gejala': 'y', 'asuhan_gizi.idnt_pes': 'Kiriman klien',
        'asuhan_farmasi': {'drp_masalah': '', 'drp_catatan': ''},
        'sumber_isian': {'sdki_kode': 'MANUAL', 'slki_kode': 'MASTER'},
    }

    def test_kiriman_asuhan_diabaikan_dan_isian_lain_tetap_tersimpan(self):
        tulis_asuhan_lama(self.visit_b, self.LAMA)
        self.simpan9({**self.KIRIMAN, 'cppt_ringkas': 'Kontrol baik'})
        self.assertEqual(self.draft9(), {**self.LAMA, 'cppt_ringkas': 'Kontrol baik'})

    def test_hanya_isian_asuhan_berarti_tidak_ada_yang_disimpan(self):
        tulis_asuhan_lama(self.visit_b, self.LAMA)
        versi = self.versi()
        for kiriman in (self.KIRIMAN, {'asuhan_gizi': None, 'sumber_isian': None}):
            self.assertEqual(self.galat9(kiriman),
                             {'__all__': ['Tidak ada perubahan untuk disimpan.']})
        self.assertEqual(self.draft9(), self.LAMA)
        self.assertEqual(self.versi(), versi)

    def test_kunjungan_tanpa_data_lama_tidak_mendapat_isian_asuhan(self):
        self.simpan9({'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                      'sumber_isian': {'sdki_kode': 'MASTER'},
                      'cppt_ringkas': 'Kontrol baik'}, self.nurse_b)
        self.assertEqual(self.draft9(), {'cppt_ringkas': 'Kontrol baik'})

    def test_isian_lama_yang_tak_lengkap_tidak_menahan_simpan(self):
        # Isian lama tidak dapat diubah lagi, jadi tidak boleh menahan simpan isian lain.
        lama = {'asuhan_gizi': {'idnt_kode': 'Teks bebas'},
                'sumber_isian': {'siki_kode': 'MASTER'}}
        tulis_asuhan_lama(self.visit_b, lama)
        self.simpan9({'cppt_ringkas': 'Kontrol baik'})
        self.assertEqual(self.draft9(), {**lama, 'cppt_ringkas': 'Kontrol baik'})

    def test_peran_yang_tidak_berhak_tetap_ditolak(self):
        for user, kiriman, pemilik in (
                (self.gizi_b, {'asuhan_keperawatan': {'sdki_kode': 'D.0077'}}, 'Perawat atau DPJP'),
                (self.nurse_b, {'asuhan_gizi': {'idnt_kode': 'x'}}, 'Gizi atau DPJP')):
            with self.assertRaises(PermissionDenied) as ctx:
                self.simpan9(kiriman, user)
            self.assertIn(f'hanya dapat diubah {pemilik}', str(ctx.exception))
        with self.assertRaises(PermissionDenied) as ctx:
            self.simpan9({'rencana_terapi': 'x'}, self.nurse_b)
        self.assertEqual(str(ctx.exception), 'Isian Rencana terapi hanya dapat diubah DPJP.')

    def test_langkah_8_tetap_hanya_dpjp(self):
        self.assertEqual(FILL_ROLES[8], frozenset({'DPJP'}))
        for user in (self.nurse_b, self.gizi_b):
            with self.assertRaises(PermissionDenied):
                save_step(self.visit_b.pk, user, 8, {'indikasi_klasifikasi': 'x'}, self.versi(),
                          service_line=BEDAH)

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
