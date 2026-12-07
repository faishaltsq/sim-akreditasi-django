"""Task 25: bantuan AI Poli Jantung opsional. Penyedia selalu di-mock; tanpa jaringan."""
import json
from unittest import mock

from django.core import signing
from django.test import override_settings
from django.urls import reverse

from akreditasi.models import AuditLog
from akreditasi.system_models import SystemConfig
from klinis.models import MasterIcd10
from klinis.services import ai_poli
from pasien.models import IgdAssessmentWorkflow
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture
from pasien.workflow_schemas import EDUKASI_KARDIO_CHOICES

PATH = 'klinis.services.ai_poli._call_deepseek'


def _aktifkan(nilai=True):
    cfg = SystemConfig.get_solo()
    cfg.ai_enabled = nilai
    cfg.ai_enable_poli = nilai
    cfg.save()


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class BantuanAiPoliTest(PoliFixture):
    def setUp(self):
        # SystemConfig.get_solo menyimpan objek di cache proses; tes lain yang
        # menyalakan flag tidak boleh bocor ke sini (baris DB sudah di-rollback).
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)
        MasterIcd10.objects.get_or_create(kode='I50.9', defaults={'nama': 'Heart failure, unspecified'})
        MasterIcd10.objects.get_or_create(kode='I10', defaults={'nama': 'Essential (primary) hypertension'})
        save_step(self.visit.pk, self.nurse, 3,
                  {'anamnesis_rps': 'Budi Santoso sesak sejak kemarin', 'keluhan_utama_kardio': 'SESAK',
                   'alergi_status': 'TIDAK_ADA'}, 0, service_line='RAJAL_JANTUNG')
        self.workflow = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)

    def test_mati_secara_bawaan(self):
        self.assertFalse(SystemConfig.get_solo().ai_enable_poli)
        with mock.patch(PATH) as panggil:
            hasil = ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)
        self.assertFalse(hasil['success'])
        self.assertEqual(hasil['error'], 'Bantuan AI poli belum diaktifkan administrator.')
        panggil.assert_not_called()

    def test_hanya_flag_poli_tanpa_saklar_utama_tetap_mati(self):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled = False
        cfg.ai_enable_poli = True
        cfg.save()
        with mock.patch(PATH) as panggil:
            self.assertFalse(ai_poli.saran_evaluasi(self.visit, self.workflow, self.dpjp_user)['success'])
        panggil.assert_not_called()

    def test_konteks_tanpa_identitas(self):
        konteks = ai_poli.konteks_poli(self.visit, self.workflow)
        teks = json.dumps(konteks, ensure_ascii=False).lower()
        self.assertNotIn(self.visit.pasien.nama_lengkap.lower(), teks)
        self.assertNotIn(self.visit.pasien.no_rm.lower(), teks)
        self.assertNotIn('budi', teks)
        self.assertNotIn('kemarin', teks)
        self.assertNotIn(str(self.visit.pasien.tanggal_lahir), teks)
        self.assertEqual(set(konteks), {'age_band', 'sex', 'istilah_terstruktur', 'vitals'})
        self.assertTrue(konteks['istilah_terstruktur'])

    def test_prompt_yang_dikirim_tanpa_identitas(self):
        _aktifkan()
        with mock.patch(PATH, return_value={'success': True, 'data': {'medical': [{'kode': 'I50.9', 'alasan': 'x'}]}}) as panggil:
            ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)
        kirim = panggil.call_args.args[0].lower()
        self.assertNotIn(self.visit.pasien.nama_lengkap.lower(), kirim)
        self.assertNotIn(self.visit.pasien.no_rm.lower(), kirim)
        self.assertNotIn('budi', kirim)

    def test_saran_diagnosis_valid_dicatat_dan_bertiket(self):
        _aktifkan()
        jawab = {'success': True, 'data': {'medical': [{'kode': 'I50.9', 'alasan': 'Sesak kardiak.'}]}}
        awal = AuditLog.objects.filter(model_name='POLI_AI').count()
        with mock.patch(PATH, return_value=jawab):
            hasil = ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual(hasil['saran'][0]['kode'], 'I50.9')
        self.assertEqual(AuditLog.objects.filter(model_name='POLI_AI').count(), awal + 1)
        klaim = signing.loads(hasil['ticket'], salt='igd-ai-suggestion')
        self.assertEqual(klaim['visit'], self.visit.pk)
        self.assertEqual(klaim['user'], self.dpjp_user.pk)
        self.assertEqual(klaim['medical'], ['I50.9'])

    def test_kode_di_luar_kandidat_ditolak(self):
        _aktifkan()
        jawab = {'success': True, 'data': {'medical': [{'kode': 'Z99.99', 'alasan': 'karangan'}]}}
        with mock.patch(PATH, return_value=jawab):
            hasil = ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)
        self.assertFalse(hasil['success'])
        self.assertNotIn('Z99.99', json.dumps(hasil))
        self.assertNotIn('ticket', hasil)

    def test_respons_penyedia_rusak_atau_error_tidak_membocorkan(self):
        _aktifkan()
        for jawab in ({'success': False, 'error': 'kunci rahasia xyz'}, {'success': True, 'data': 'bukan dict'},
                      {'success': True, 'data': {'medical': []}}):
            with self.subTest(jawab=jawab), mock.patch(PATH, return_value=jawab):
                hasil = ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)
                self.assertFalse(hasil['success'])
                self.assertNotIn('rahasia', json.dumps(hasil))
        with mock.patch(PATH, side_effect=RuntimeError('rahasia')):
            self.assertFalse(ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)['success'])

    def test_evaluasi_hanya_kode_kandidat(self):
        _aktifkan()
        baik = {'success': True, 'data': {'respons': 'MEMBAIK', 'klasifikasi': 'NYHA_II', 'alasan': 'Stabil.'}}
        with mock.patch(PATH, return_value=baik):
            hasil = ai_poli.saran_evaluasi(self.visit, self.workflow, self.dpjp_user)
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual(hasil['saran']['respons']['label'], 'Membaik')
        buruk = {'success': True, 'data': {'respons': 'SEMBUH', 'klasifikasi': 'NYHA_II'}}
        with mock.patch(PATH, return_value=buruk):
            self.assertFalse(ai_poli.saran_evaluasi(self.visit, self.workflow, self.dpjp_user)['success'])

    def test_brosur_hanya_materi_terpilih(self):
        _aktifkan()
        kode = EDUKASI_KARDIO_CHOICES[0]
        lain = EDUKASI_KARDIO_CHOICES[1]
        self.workflow.draft_payload['9'] = {'edukasi': [kode]}
        self.workflow.save(update_fields=['draft_payload'])
        with mock.patch(PATH, return_value={'success': True, 'data': {'butir': [{'kode': kode, 'teks': 'Kurangi garam.'}]}}):
            hasil = ai_poli.brosur_ai(self.visit, self.workflow, self.dpjp_user)
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual([b['kode'] for b in hasil['saran']], [kode])
        with mock.patch(PATH, return_value={'success': True, 'data': {'butir': [{'kode': lain, 'teks': 'Materi lain.'}]}}):
            self.assertFalse(ai_poli.brosur_ai(self.visit, self.workflow, self.dpjp_user)['success'])
        self.workflow.draft_payload['9'] = {'edukasi': []}
        self.workflow.save(update_fields=['draft_payload'])
        with mock.patch(PATH) as panggil:
            kosong = ai_poli.brosur_ai(self.visit, self.workflow, self.dpjp_user)
        self.assertFalse(kosong['success'])
        panggil.assert_not_called()

    def test_endpoint_nonaktif_dan_jenis_tidak_dikenal(self):
        self.client.force_login(self.dpjp_user)
        mati = self.client.post(reverse('pasien:poli_ai_saran', args=[self.visit.pk, 'diagnosis']))
        self.assertEqual(mati.status_code, 409)
        self.assertEqual(mati.json()['error'], 'Bantuan AI poli belum diaktifkan administrator.')
        asing = self.client.post(reverse('pasien:poli_ai_saran', args=[self.visit.pk, 'resep']))
        self.assertEqual(asing.status_code, 404)

    def test_endpoint_dibatasi_rate_limit(self):
        # Temuan audit #6: endpoint AI poli sebelumnya tanpa @rate_limit.
        from akreditasi.tests_utils import reset_rate_limit

        reset_rate_limit('ai')
        self.addCleanup(reset_rate_limit, 'ai')
        _aktifkan()
        self.client.force_login(self.dpjp_user)
        url = reverse('pasien:poli_ai_saran', args=[self.visit.pk, 'diagnosis'])
        jawab = {'success': True, 'data': {'medical': []}}
        with mock.patch(PATH, return_value=jawab):
            for urutan in range(1, 13):
                tanggapan = self.client.post(url, HTTP_ACCEPT='application/json')
                self.assertNotEqual(tanggapan.status_code, 429, f'panggilan ke-{urutan}')
            terakhir = self.client.post(url, HTTP_ACCEPT='application/json')
        self.assertEqual(terakhir.status_code, 429)

    def test_endpoint_aktif_tidak_menyimpan_ke_rekam_klinis(self):
        _aktifkan()
        self.client.force_login(self.dpjp_user)
        sebelum = IgdAssessmentWorkflow.objects.get(pk=self.workflow.pk)
        jawab = {'success': True, 'data': {'medical': [{'kode': 'I10', 'alasan': 'x'}]}}
        with mock.patch(PATH, return_value=jawab):
            tanggapan = self.client.post(reverse('pasien:poli_ai_saran', args=[self.visit.pk, 'diagnosis']))
        self.assertEqual(tanggapan.status_code, 200, tanggapan.content)
        sesudah = IgdAssessmentWorkflow.objects.get(pk=self.workflow.pk)
        self.assertEqual(sebelum.version, sesudah.version)
        self.assertEqual(sebelum.draft_payload, sesudah.draft_payload)
        self.assertFalse(self.visit.diagnoses.exists())

    def test_diagnosis_mode_ai_menerima_tiket_dan_menolak_tiket_palsu(self):
        from pasien.services.igd_actions import perform_action
        import uuid
        _aktifkan()
        jawab = {'success': True, 'data': {'medical': [{'kode': 'I10', 'alasan': 'x'}]}}
        with mock.patch(PATH, return_value=jawab):
            hasil = ai_poli.saran_diagnosis(self.visit, self.workflow, self.dpjp_user)
        workflow = IgdAssessmentWorkflow.objects.get(pk=self.workflow.pk)
        ubah = {'changes': [{'op': 'upsert', 'temp_id': 'dx-1', 'ranah': 'MEDIS', 'mode': 'AI',
                             'code': 'I10', 'text': '', 'is_primary': True, 'ai_ticket': 'palsu'}]}
        with self.assertRaises(Exception):
            perform_action(self.visit.pk, self.dpjp_user, 'diagnosis_set', ubah, workflow.version,
                           str(uuid.uuid4()), service_line='RAJAL_JANTUNG')
        ubah['changes'][0]['ai_ticket'] = hasil['ticket']
        perform_action(self.visit.pk, self.dpjp_user, 'diagnosis_set', ubah, workflow.version,
                       str(uuid.uuid4()), service_line='RAJAL_JANTUNG')
        baris = self.visit.diagnoses.get()
        self.assertEqual(baris.mode, 'AI')
        self.assertEqual(baris.kode, 'I10')

    def test_halaman_memuat_tombol_ai_dan_flag_admin(self):
        self.client.force_login(self.dpjp_user)
        langkah8 = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 8})
        self.assertContains(langkah8, 'data-poli-ai="diagnosis"')
        self.assertContains(langkah8, 'Saran diagnosis (AI)')
        langkah9 = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(langkah9, 'data-poli-ai="evaluasi"')
        self.assertContains(langkah9, 'data-poli-ai="brosur"')
