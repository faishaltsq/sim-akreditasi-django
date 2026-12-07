"""Task 3.1: Poli Bedah Langkah 8, diagnosis medis ICD-10 dengan sisi anatomi dan kepastian."""
import uuid
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from klinis.models import MasterIcd10
from pasien.models import IgdAssessmentWorkflow
from pasien.services.igd_actions import perform_action
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.services.poli_bedah_diagnosis import pintasan_diagnosis
from pasien.tests_bedah_step12 import BedahFixture
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

BEDAH = 'RAJAL_BEDAH'

KATEGORI_DOKUMEN = ('HERNIA', 'APENDISITIS', 'KOLELITIASIS', 'ANOREKTAL', 'TUMOR_JINAK_KULIT',
                    'NEOPLASMA_MAMMAE', 'ULKUS_DIABETIKUM', 'LAINNYA')
SISI_DOKUMEN = ('KANAN', 'KIRI', 'BILATERAL', 'TIDAK_BERLAKU')
KEPASTIAN_DOKUMEN = ('DIAGNOSIS_KERJA', 'DIAGNOSIS_BANDING')


class Langkah8Bedah(BedahFixture):
    def versi(self):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return wf.version if wf else 0

    def simpan(self, payload, user=None):
        return save_step(self.visit_b.pk, user or self.dpjp_b, 8, payload, self.versi(),
                         service_line=BEDAH)

    def galat(self, payload):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(payload)
        return ctx.exception.errors

    def aksi(self, changes, user=None):
        return perform_action(self.visit_b.pk, user or self.dpjp_b, 'diagnosis_set',
                              {'changes': changes}, self.versi(), str(uuid.uuid4()),
                              service_line=BEDAH)

    def atribut(self):
        return {'lateralitas_diagnosis': 'KANAN', 'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA'}


class PilihanLangkah8BedahTest(Langkah8Bedah):
    def test_pilihan_mengikuti_dokumen(self):
        spec = {f.name: f for f in RAJAL_BEDAH_STEPS[8].fields}
        self.assertEqual(spec['diagnosis_utama_bedah'].choices, KATEGORI_DOKUMEN)
        self.assertEqual(spec['lateralitas_diagnosis'].choices, SISI_DOKUMEN)
        self.assertEqual(spec['status_kepastian_diagnosis'].choices, KEPASTIAN_DOKUMEN)

    def test_diagnosis_bedah_tidak_memakai_pilihan_jantung(self):
        spec = {f.name for f in RAJAL_BEDAH_STEPS[8].fields}
        self.assertNotIn('diagnosis_utama_kategori', spec)
        self.assertNotIn('klasifikasi_fungsional', spec)


class AtributDiagnosisWajibTest(Langkah8Bedah):
    def test_diagnosis_tanpa_sisi_dan_kepastian_ditolak(self):
        galat = self.galat({'diagnosis_utama_bedah': 'HERNIA'})
        self.assertIn('lateralitas_diagnosis', galat)
        self.assertIn('status_kepastian_diagnosis', galat)

    def test_diagnosis_teks_bebas_juga_menuntut_atribut(self):
        galat = self.galat({'diagnosa_utama': 'Hernia inguinalis lateralis'})
        self.assertIn('lateralitas_diagnosis', galat)
        self.assertIn('status_kepastian_diagnosis', galat)

    def test_hanya_sisi_terisi_masih_menuntut_kepastian(self):
        galat = self.galat({'diagnosis_utama_bedah': 'HERNIA', 'lateralitas_diagnosis': 'KIRI'})
        self.assertNotIn('lateralitas_diagnosis', galat)
        self.assertIn('status_kepastian_diagnosis', galat)

    def test_tanpa_diagnosis_atribut_tidak_wajib(self):
        self.simpan({'input_mode': 'MANUAL'})

    def test_diagnosis_lainnya_menuntut_uraian(self):
        galat = self.galat({'diagnosis_utama_bedah': 'LAINNYA', **self.atribut()})
        self.assertIn('diagnosa_utama', galat)

    def test_atribut_lengkap_tersimpan_di_draf(self):
        wf = self.simpan({'diagnosis_utama_bedah': 'APENDISITIS', **self.atribut()})
        data = wf.draft_payload['8']
        self.assertEqual(data['diagnosis_utama_bedah'], 'APENDISITIS')
        self.assertEqual(data['lateralitas_diagnosis'], 'KANAN')
        self.assertEqual(data['status_kepastian_diagnosis'], 'DIAGNOSIS_KERJA')

    def test_nilai_di_luar_dokumen_ditolak(self):
        self.assertIn('lateralitas_diagnosis', self.galat({'lateralitas_diagnosis': 'ATAS'}))
        self.assertIn('status_kepastian_diagnosis',
                      self.galat({'status_kepastian_diagnosis': 'PASTI'}))


class PintasanDiagnosisMasterTest(Langkah8Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        MasterIcd10.objects.create(kode='K40.9', nama='Hernia inguinalis uji')
        MasterIcd10.objects.create(kode='K35.8', nama='Apendisitis akut uji')
        MasterIcd10.objects.create(kode='E116', nama='Ulkus diabetikum uji tanpa titik')

    def kunci(self):
        return {p['kunci']: p for p in pintasan_diagnosis()['pintasan']}

    def test_pintasan_hanya_untuk_kode_yang_ada_di_master(self):
        kunci = self.kunci()
        self.assertEqual(set(kunci), {'HERNIA', 'APENDISITIS', 'ULKUS_DIABETIKUM'})
        self.assertEqual([k['kode'] for k in kunci['HERNIA']['kode']], ['K40.9'])

    def test_kode_tanpa_titik_dicocokkan_dengan_prefiks_bertitik(self):
        self.assertEqual([k['kode'] for k in self.kunci()['ULKUS_DIABETIKUM']['kode']], ['E116'])

    def test_kelompok_tanpa_kode_master_dilaporkan_bukan_dibuat(self):
        laporan = {t['kunci']: t['prefiks'] for t in pintasan_diagnosis()['tidak_cocok']}
        self.assertEqual(laporan['KOLELITIASIS'], ['K80', 'K81'])
        self.assertEqual(laporan['NEOPLASMA_MAMMAE'], ['D24', 'C50'])

    def test_prefiks_yang_hilang_dari_kelompok_sebagian_dilaporkan(self):
        laporan = {t['kunci']: t['prefiks'] for t in pintasan_diagnosis()['tidak_cocok']}
        self.assertEqual(laporan['HERNIA'], ['K41', 'K42'])
        self.assertNotIn('LAINNYA', laporan)

    def test_master_tidak_pernah_ditambah_oleh_pintasan(self):
        sebelum = MasterIcd10.objects.count()
        pintasan_diagnosis()
        self.assertEqual(MasterIcd10.objects.count(), sebelum)

    def test_perintah_laporan_menyebut_kode_yang_tidak_cocok(self):
        out = StringIO()
        call_command('laporkan_pintasan_diagnosis_bedah', stdout=out)
        teks = out.getvalue()
        self.assertIn('KOLELITIASIS', teks)
        self.assertIn('K80', teks)
        self.assertIn('K41', teks)
        self.assertNotIn('—', teks)

    def test_perintah_laporan_bersih_bila_semua_cocok(self):
        for kode in ('K41.9', 'K42.9', 'K36', 'K37', 'K80.2', 'K81.0', 'K64.9', 'K60.3', 'K61.0',
                     'D17.1', 'L72.1', 'D24.9', 'C50.9', 'E11.6', 'L03.1'):
            MasterIcd10.objects.get_or_create(kode=kode, defaults={'nama': f'uji {kode}'})
        out = StringIO()
        call_command('laporkan_pintasan_diagnosis_bedah', stdout=out)
        self.assertIn('Semua pintasan', out.getvalue())


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True)
class DiagnosisEpisodeBedahTest(Langkah8Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for kode, nama in (('K40.9', 'Hernia uji'), ('E11.9', 'DM uji'), ('I10', 'Hipertensi uji'),
                           ('D64.9', 'Anemia uji')):
            MasterIcd10.objects.create(kode=kode, nama=nama)

    def utama(self, kode='K40.9', **tambahan):
        return {'op': 'upsert', 'temp_id': 'p', 'mode': 'MASTER', 'code': kode,
                'is_primary': True, **tambahan}

    def sekunder(self, indeks, kode):
        return {'op': 'upsert', 'temp_id': f's{indeks}', 'mode': 'MASTER', 'code': kode,
                'is_primary': False}

    def test_diagnosis_utama_medis_menuntut_atribut_di_langkah_8(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.aksi([self.utama()])
        self.assertIn('changes', ctx.exception.errors)
        self.assertEqual(self.visit_b.diagnoses.count(), 0)

    def test_diagnosis_utama_tersimpan_setelah_atribut_lengkap(self):
        self.simpan({'diagnosis_utama_bedah': 'HERNIA', **self.atribut()})
        self.aksi([self.utama()])
        utama = self.visit_b.diagnoses.get(is_primary=True)
        self.assertEqual(utama.kode, 'K40.9')
        self.assertEqual(utama.icd10.nama, 'Hernia uji')

    def test_diagnosis_sekunder_multi_pilih_dari_master(self):
        self.simpan({'diagnosis_utama_bedah': 'HERNIA', **self.atribut()})
        self.aksi([self.utama(), self.sekunder(1, 'E11.9'), self.sekunder(2, 'I10'),
                   self.sekunder(3, 'D64.9')])
        aktif = self.visit_b.diagnoses.filter(active=True)
        self.assertEqual(aktif.count(), 4)
        self.assertEqual(aktif.filter(is_primary=True).count(), 1)
        self.assertEqual(sorted(aktif.filter(is_primary=False).values_list('kode', flat=True)),
                         ['D64.9', 'E11.9', 'I10'])

    def test_diagnosis_sekunder_saja_tidak_menuntut_atribut(self):
        self.aksi([self.sekunder(1, 'E11.9')])
        self.assertEqual(self.visit_b.diagnoses.filter(active=True).count(), 1)

    def test_kode_di_luar_master_ditolak(self):
        self.simpan({'diagnosis_utama_bedah': 'HERNIA', **self.atribut()})
        with self.assertRaises(WorkflowValidation):
            self.aksi([self.utama('Z99.999')])

    def test_perawat_bedah_menulis_diagnosis_keperawatan_bukan_medis(self):
        self.aksi([{'op': 'upsert', 'temp_id': 'n', 'ranah': 'KEPERAWATAN', 'mode': 'MANUAL',
                    'text': 'Nyeri akut', 'code': '', 'is_primary': False}], user=self.nurse_b)
        self.assertEqual(self.visit_b.diagnoses.get().ranah, 'KEPERAWATAN')
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.aksi([self.utama()], user=self.nurse_b)

    def test_diagnosis_utama_jantung_tidak_menuntut_atribut_bedah(self):
        perform_action(self.visit.pk, self.dpjp_user, 'diagnosis_set',
                       {'changes': [{'op': 'upsert', 'temp_id': 'j', 'mode': 'MANUAL',
                                     'text': 'Angina stabil', 'code': '', 'is_primary': True}]},
                       0, str(uuid.uuid4()), service_line='RAJAL_JANTUNG')
        self.assertEqual(self.visit.diagnoses.get(is_primary=True).nama, 'Angina stabil')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True)
class HalamanDiagnosisBedahTest(Langkah8Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        MasterIcd10.objects.create(kode='K40.9', nama='Hernia inguinalis uji')

    def buka(self, user, kunjungan=None, step=8):
        self.client.force_login(user)
        pk = (kunjungan or self.visit_b).pk
        res = self.client.get(reverse('pasien:poli_workflow', args=[pk]) + f'?step={step}')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def test_halaman_menampilkan_pintasan_dari_master_dan_melaporkan_yang_hilang(self):
        body = self.buka(self.dpjp_b)
        self.assertIn('data-poli-dx-pintasan="K40.9"', body)
        self.assertIn('data-poli-pintasan-hilang', body)
        self.assertIn('KOLELITIASIS: K80, K81', body)

    def test_pintasan_tidak_membuat_baris_master(self):
        sebelum = MasterIcd10.objects.count()
        self.buka(self.dpjp_b)
        self.assertEqual(MasterIcd10.objects.count(), sebelum)

    def test_halaman_jantung_tidak_memuat_pintasan_bedah(self):
        self.assertNotIn('data-poli-pintasan', self.buka(self.dpjp_user, self.visit))
