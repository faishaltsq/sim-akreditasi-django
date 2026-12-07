"""Registri poli: satu sumber kebenaran untuk jalur layanan rajal, tanpa mengubah perilaku Jantung."""
from django.test import SimpleTestCase, override_settings

from pasien import poli_registry as reg
from pasien.services.igd_assessment_workflow import (
    POLI_JANTUNG_UNIT_CODE, RAJAL_JANTUNG_SERVICE_LINE,
)
from pasien.workflow_schemas import RAJAL_JANTUNG_SCHEMA_KEY, RAJAL_JANTUNG_STEPS


class PoliRegistryTest(SimpleTestCase):
    def test_jantung_terdaftar_dengan_nilai_lama(self):
        spec = reg.by_poli('POLI_JANTUNG')
        self.assertIsNotNone(spec)
        self.assertEqual(spec.service_line, RAJAL_JANTUNG_SERVICE_LINE)
        self.assertEqual(spec.unit_code, POLI_JANTUNG_UNIT_CODE)
        self.assertEqual(spec.schema_key, RAJAL_JANTUNG_SCHEMA_KEY)
        self.assertIs(spec.steps, RAJAL_JANTUNG_STEPS)

    def test_pencarian_lain_mengembalikan_spec_yang_sama(self):
        spec = reg.by_poli('POLI_JANTUNG')
        self.assertIs(reg.by_service_line('RAJAL_JANTUNG'), spec)
        self.assertIs(reg.by_unit_code('POLI-JANTUNG'), spec)

    def test_tidak_terdaftar_mengembalikan_none(self):
        self.assertIsNone(reg.by_poli('POLI_MATA'))
        self.assertIsNone(reg.by_service_line('IGD'))
        self.assertIsNone(reg.by_unit_code('POLI-MATA'))
        self.assertIsNone(reg.by_unit_code(None))

    def test_enabled_mengikuti_flag(self):
        with override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=False):
            self.assertFalse(reg.enabled('POLI_JANTUNG'))
        with override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True):
            self.assertTrue(reg.enabled('POLI_JANTUNG'))
        self.assertFalse(reg.enabled('POLI_MATA'))

    def test_himpunan_jalur_dan_unit_rajal(self):
        self.assertIn('RAJAL_JANTUNG', reg.rajal_service_lines())
        self.assertNotIn('IGD', reg.rajal_service_lines())
        self.assertIn('POLI-JANTUNG', reg.rajal_unit_codes())
