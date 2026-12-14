import re

from django.test import TestCase
from django.urls import reverse

from akreditasi.system_models import SystemConfig
from akreditasi.tests_utils import make_user

BOOL_FIELDS = [
    'allow_nakes_self_upload', 'ai_enabled',
    'ai_enable_risiko', 'ai_enable_pdca', 'ai_enable_insiden',
    'ai_enable_rdwos', 'ai_enable_kps', 'ai_enable_laporan', 'ai_enable_igd',
    'ai_enable_poli', 'ai_enable_proker',
]


class FlagBoolControlCenterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.super_admin = make_user('t06_super', 'SUPER_ADMIN')

    def setUp(self):
        self.url = reverse('accounts:update_system_config')
        self.client.force_login(self.super_admin)
        # get_solo() menyimpan cache kelas; bersihkan agar tidak bocor lintas tes.
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def _nyalakan_semua(self):
        cfg = SystemConfig.get_solo()
        for f in BOOL_FIELDS:
            setattr(cfg, f, True)
        cfg.save()

    def test_simpan_tampilan_tidak_mematikan_flag_bool(self):
        self._nyalakan_semua()
        self.client.post(self.url, {'theme_color': '#123456', 'kop_surat_text': 'Kop uji'})
        cfg = SystemConfig.get_solo()
        self.assertEqual(cfg.theme_color, '#123456')
        for f in BOOL_FIELDS:
            self.assertIs(getattr(cfg, f), True, f)

    def test_formulir_utama_tanpa_centang_mematikan_flag(self):
        self._nyalakan_semua()
        self.client.post(self.url, {'bagian_bool': '1', 'ai_enabled': 'true'})
        cfg = SystemConfig.get_solo()
        self.assertIs(cfg.ai_enable_proker, False)
        self.assertIs(cfg.ai_enabled, True)

    def test_formulir_utama_dengan_centang_menyalakan_flag(self):
        self.client.post(self.url, {'bagian_bool': '1', 'ai_enable_proker': 'true'})
        self.assertIs(SystemConfig.get_solo().ai_enable_proker, True)

    def test_penanda_hanya_di_formulir_utama(self):
        resp = self.client.get(reverse('accounts:admin_control_center'))
        html = resp.content.decode()
        formulir = re.findall(r'<form\b.*?</form>', html, flags=re.S)
        utama = [f for f in formulir if 'name="ai_enable_proker"' in f]
        self.assertEqual(len(utama), 1)
        self.assertIn('name="bagian_bool"', utama[0])
        tampilan = [f for f in formulir if 'name="theme_color"' in f]
        self.assertEqual(len(tampilan), 1)
        self.assertNotIn('name="bagian_bool"', tampilan[0])
