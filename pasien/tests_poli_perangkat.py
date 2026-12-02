"""Task 20: masukan multiperangkat (tinta, frasa cepat, dikte mati secara bawaan)."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse

from pasien.models import CpptRevision
from pasien.poli_frasa import FRASA_CEPAT
from pasien.services.professional_cppt import validate_note
from pasien.tests_poli_langkah9_f6 import SOAP, Langkah9Fixture
from pasien.tests_poli_workflow import TEST_STORAGES

GORESAN = {'subjektif': [[[10, 12], [14.55, 20.1], [30, 40]]], 'plan': [[[1, 1], [2, 2]]]}


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class MasukanPerangkatTest(Langkah9Fixture):
    def test_tinta_tersimpan_di_revisi(self):
        note = self.create_note({**SOAP, 'goresan': GORESAN})
        self.assertEqual(note.structured_content['goresan']['subjektif'][0][1], [14.6, 20.1])
        self.sign_note(note)
        revisi = CpptRevision.objects.filter(note=note).order_by('-version').first()
        self.assertEqual(
            revisi.snapshot['content']['goresan']['plan'], [[[1, 1], [2, 2]]])
        self.assertIn('subjektif', revisi.snapshot['content']['goresan'])

    def test_goresan_bentuk_salah_ditolak(self):
        salah = [
            {'objektif': 'bukan daftar'},
            {'bagian_lain': [[[1, 1]]]},
            {'subjektif': [[[1, 2, 3]]]},
            {'subjektif': [[['a', 'b']]]},
            {'subjektif': [[[True, 1]]]},
            {'subjektif': [[[99999, 1]]]},
            'bukan dict',
        ]
        for nilai in salah:
            with self.subTest(nilai=nilai), self.assertRaises(ValidationError):
                validate_note('SOAP', {**SOAP, 'goresan': nilai})

    def test_goresan_terlalu_besar_ditolak(self):
        besar = {'subjektif': [[[float(i), float(i)] for i in range(2000)] for _ in range(30)]}
        with self.assertRaises(ValidationError):
            validate_note('SOAP', {**SOAP, 'goresan': besar})

    def test_catatan_adime_menolak_goresan(self):
        with self.assertRaises(ValidationError):
            validate_note('ADIME', {'asesmen_gizi': 'x', 'goresan': GORESAN})

    def test_dikte_mati_secara_bawaan(self):
        self.assertFalse(settings.POLI_DIKTE_ENABLED)
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(tanggapan, 'data-dikte="0"')

    @override_settings(POLI_DIKTE_ENABLED=True)
    def test_dikte_hidup_hanya_bila_diaktifkan(self):
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(tanggapan, 'data-dikte="1"')

    def test_frasa_dan_skrip_input_tersedia(self):
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(tanggapan, 'poli-frasa-cepat')
        self.assertContains(tanggapan, 'poli-input.js')
        for bagian, daftar in FRASA_CEPAT.items():
            self.assertTrue(daftar, bagian)
        self.assertContains(tanggapan, 'Orthopnea')

    def test_skrip_konversi_dan_dikte_bergantung_fitur_peramban(self):
        # Kontrak statis: tombol hanya dibuat bila API peramban ada.
        from pathlib import Path
        js = Path(settings.BASE_DIR, 'static/js/poli-input.js').read_text(encoding='utf-8')
        self.assertIn("typeof navigator.createHandwritingRecognizer === 'function'", js)
        self.assertIn("form.getAttribute('data-dikte') === '1'", js)
        self.assertIn('window.SpeechRecognition || window.webkitSpeechRecognition', js)
        self.assertIn('Suara diproses oleh penyedia peramban', js)
