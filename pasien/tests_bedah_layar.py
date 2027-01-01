"""Layar Poli Bedah: sesudah FINAL tidak ada tombol tulis tindakan, dan sasaran sentuh 48px di layar sempit."""
import io
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from pasien.tests_bedah_langkah10_hidup import INSIDEN, Langkah10Hidup
from pasien.tests_bedah_step10 import LANGKAH10
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.tindakan_models import TindakanBedahPoli

TOMBOL_TULIS = ('data-poli-tindakan-master=', 'data-poli-tindakan-kirim-pa', 'data-poli-tindakan-batal')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class TindakanSesudahFinalTest(Langkah10Hidup):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command('seed_tindakan_poli_bedah', stdout=io.StringIO(), stderr=io.StringIO())

    def catat_eksisi(self):
        self.client.force_login(self.dpjp_b)
        self.client.post(reverse('pasien:tindakan_bedah_simpan', args=[self.visit_b.pk]), {
            'permintaan_id': str(uuid.uuid4()), 'master_kode': 'eksisi-tumor-jinak', 'pelaksana': 'DPJP',
            'sisi': 'KANAN', 'jumlah_lesi': '1', 'informed_consent': 'on', 'timeout_pasien': 'on',
            'timeout_tindakan': 'on', 'timeout_sisi': 'on', 'timeout_alat': 'on'})
        return TindakanBedahPoli.objects.get(kunjungan=self.visit_b)

    def test_form_dan_tombol_tindakan_hilang_sesudah_final(self):
        self.isi_langkah_1_sampai_9(klasifikasi='BEDAH_MINOR')
        tindakan = self.catat_eksisi()
        sebelum = self.html(self.dpjp_b, step=9)
        self.assertIn('data-poli-tindakan-master=', sebelum)
        self.assertIn('data-poli-tindakan-kirim-pa', sebelum)
        self.simpan10({**LANGKAH10, **INSIDEN, 'disposisi_bedah': 'PULANG'})
        self.finalkan()
        for user in (self.dpjp_b, self.nurse_b):
            html = self.html(user, step=9)
            self.assertIn('data-poli-tindakan-baris', html, 'daftar tindakan tetap terbaca')
            for penanda in TOMBOL_TULIS:
                self.assertNotIn(penanda, html)
        self.client.force_login(self.dpjp_b)
        ditolak = self.client.post(
            reverse('pasien:tindakan_bedah_pa', args=[self.visit_b.pk, tindakan.pk]), {})
        self.assertEqual(ditolak.status_code, 403)


class SasaranSentuhBedahTest(SimpleTestCase):
    def test_kontrol_bedah_di_layar_sempit_minimal_48px(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'poli.css').read_text(encoding='utf-8')
        sempit = css[css.index('@media (max-width: 991px)'):]
        sempit = sempit[:sempit.index('\n}')]  # satu-satunya blok layar sempit
        blok = re.search(r'/\* Poli Bedah di bawah 992px[^*]*\*/\s*([^{}]+)\{\s*min-height: 48px;\s*\}', sempit)
        self.assertIsNotNone(blok, 'aturan 48px Poli Bedah belum ada')
        self.assertIn('min-height: 44px', sempit[:blok.start()], 'sesudah aturan 44px')
        pemilih = [s.strip() for s in blok.group(1).split(',')]
        for kontrol in ('.pj-step-picker > summary', '.poli-toolbar__btn',
                        '.poli-cek-rujukan__baris .form-control', '.poli-cek-rujukan__baris .btn',
                        '#poli-step-form select', '#poli-step-form .btn'):
            self.assertIn(f'[data-poli-bedah] {kontrol}', pemilih)
        self.assertTrue(all(s.startswith('[data-poli-bedah] ') for s in pemilih), 'hanya Poli Bedah')
