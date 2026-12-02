"""Tes sisi server Task 15: header CPPT dan isian awal S/O/A/P."""
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse

from pasien.models import DiagnosisKunjungan, OrderPenunjang
from pasien.services.cppt_isian_awal import _pilih_izin, header_cppt, isian_awal
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture
from pasien.workflow_schemas import HEPATOMEGALI_CHOICES, RAJAL_JANTUNG_STEPS

JAKARTA = ZoneInfo('Asia/Jakarta')


def _draf():
    """Draf ringkas Langkah 3, 4, 6, dan 8 seperti yang ditulis poli_workflow."""
    return {
        '3': {
            'keluhan_utama_kardio': 'SESAK_NAPAS',
            'anamnesis_rps': 'Sesak memberat saat berbaring.',
            'kepatuhan_obat': 'TERATUR',
        },
        '4': {
            'ttv_sistole': 110, 'ttv_diastole': 70, 'ttv_nadi': 88,
            'irama_nadi': 'TERATUR', 'ttv_rr': 20, 'ttv_suhu': '36,8',
            'ttv_spo2': 98, 'berat_badan': 70,
        },
        '6': {'fisik_kardio': {
            'jvp': 'MENINGKAT', 'bunyi_jantung': 'S1S2', 'bunyi_napas': 'RONKI',
            'hepatomegali': 'TERABA', 'edema_ekstremitas': 'PRETIBIAL_RINGAN',
        }},
        '8': {'klasifikasi_fungsional': 'NYHA_III'},
    }


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class CpptIsianAwalTest(PoliFixture):
    """Task 15a: isian awal dan header tidak mengarang nilai klinis."""

    def _isian(self, draf=None):
        workflow = SimpleNamespace(draft_payload=_draf() if draf is None else draf)
        return isian_awal(self.visit, workflow)

    def test_isian_awal_a_memuat_icd10_utama(self):
        self.visit.diagnoses.filter(active=True, is_primary=True).update(active=False)
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit, kode='I50.9', nama='Gagal jantung',
            mode='MANUAL', is_primary=True, active=True,
        )
        hasil = self._isian()
        self.assertIn('I50.9', hasil['asesmen'])
        self.assertIn('Gagal jantung', hasil['asesmen'])

    def test_isian_awal_o_menandai_kritis(self):
        OrderPenunjang.objects.create(
            kunjungan=self.visit, nama_pemeriksaan='Elektrolit', status='SELESAI',
            is_critical_value=True,
            parameter_list=[{'parameter': 'KALIUM', 'nilai': '6,8', 'satuan': 'mmol/L'}],
        )
        OrderPenunjang.objects.create(
            kunjungan=self.visit, nama_pemeriksaan='Koagulasi', status='SELESAI',
            is_critical_value=False,
            parameter_list=[{'parameter': 'INR', 'nilai': '2,0', 'satuan': 'tanpa satuan'}],
        )
        hasil = self._isian()
        self.assertIn('[KRITIS]', hasil['objektif'])
        penanda = {item['parameter']: item for item in hasil['penanda']}
        self.assertTrue(penanda['KALIUM']['kritis'])
        self.assertFalse(penanda['INR']['kritis'])
        self.assertIn('KALIUM', penanda)

    def test_header_memuat_sip_atau_belum_tercatat(self):
        akun = get_user_model().objects.create_user(
            username='cppt-tanpa-pegawai', password='fixture-only',
        )
        hasil = header_cppt(
            akun, self.visit,
            sekarang=datetime(2026, 12, 1, 10, 5, tzinfo=JAKARTA),
        )
        self.assertEqual(hasil['sip'], 'Belum tercatat')
        self.assertEqual(hasil['str'], 'Belum tercatat')
        self.assertEqual(hasil['hari_tanggal'], 'Selasa, 01 Desember 2026')
        self.assertEqual(hasil['jam'], '10:05 WIB')

    def test_pilih_izin_abaikan_kedaluwarsa_dan_utamakan_lokal(self):
        hari = date(2026, 12, 1)

        def izin(nomor, terbit, lokal, berakhir=None, mode='DATED'):
            return SimpleNamespace(
                subtype='SIP', nomor_izin=nomor, validity_mode=mode,
                tanggal_berakhir=berakhir, tanggal_terbit=terbit, is_local_rs=lokal,
            )

        kedaluwarsa = izin('LAMA', date(2024, 1, 1), True, date(2025, 1, 1))
        lokal = izin('LOKAL', date(2025, 6, 1), True, date(2027, 6, 1))
        luar = izin('LUAR', date(2026, 1, 1), False, None)
        seumur_hidup = izin('SEUMUR', date(2020, 1, 1), False, None, mode='LIFETIME')
        self.assertEqual(_pilih_izin([kedaluwarsa, luar], hari), luar)
        self.assertEqual(_pilih_izin([luar, lokal], hari), lokal)
        self.assertEqual(_pilih_izin([kedaluwarsa, seumur_hidup], hari), seumur_hidup)
        self.assertIsNone(_pilih_izin([kedaluwarsa], hari))

    def test_hepatomegali_ada_di_skema_langkah6_dan_tidak_wajib(self):
        langkah = RAJAL_JANTUNG_STEPS[6]
        grup = next(field for field in langkah.fields if field.name == 'fisik_kardio')
        field = next(child for child in grup.children if child.name == 'hepatomegali')
        self.assertEqual(field.choices, HEPATOMEGALI_CHOICES)
        self.assertFalse(getattr(field, 'required', False))




@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class FormulirCpptTemplateTest(PoliFixture):
    """Formulir CPPT Langkah 9: header, profesi, format ADIME, isian awal."""

    def _buka_langkah9(self):
        self.client.force_login(self.dpjp_user)
        return self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})

    def test_header_dan_pilihan_profesi_tampil(self):
        tanggapan = self._buka_langkah9()
        self.assertContains(tanggapan, 'data-cppt-header')
        self.assertContains(tanggapan, 'Belum tercatat')
        self.assertContains(tanggapan, 'data-cppt-profesi')
        self.assertContains(tanggapan, 'dikunci saat disimpan')

    def test_bagian_adime_ada_dan_tersembunyi_awal(self):
        tanggapan = self._buka_langkah9()
        self.assertContains(tanggapan, 'data-cppt-format="ADIME" hidden')
        for kunci in ('asesmen_gizi', 'diagnosis_gizi', 'intervensi', 'monitoring', 'evaluasi'):
            self.assertContains(tanggapan, f'data-cppt-field="{kunci}"')

    def test_isian_awal_terisi_di_textarea(self):
        tanggapan = self._buka_langkah9()
        self.assertContains(tanggapan, 'Diagnosis utama: belum ditetapkan')
        self.assertContains(tanggapan, 'Diet dan efek samping obat: belum tercatat')

    def test_tanpa_layanan_menjelaskan_cara_mengatur(self):
        tanggapan = self._buka_langkah9()
        self.assertContains(tanggapan, 'Minta admin menautkan akun ke data')
