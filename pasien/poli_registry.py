"""Registri poli rawat jalan dengan alur 10 langkah.

Satu sumber kebenaran untuk: kode poli, kode unit, jalur layanan, kunci skema,
langkah, dan flag rilis. Mesin alur dan view memakai registri ini alih-alih
membandingkan dengan konstanta Jantung. Poli baru cukup didaftarkan di sini.
"""
from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class PoliSpec:
    poli_code: str
    unit_code: str
    service_line: str
    schema_key: str
    flag_name: str
    label: str
    #: Nama field Langkah 2 yang menyimpan red flag (ikut ke kolom ``red_flag_kardio``).
    red_flag_field: str = 'red_flag_kardio'
    #: Penanda asal transfer cito di ``catatan_admisi`` ("Transfer cito dari <ini>").
    transfer_label: str = 'Poli Jantung'
    #: Alamat ``modul:fungsi`` aturan lintas-field per langkah (opsional).
    rules: str = ''
    #: Kata benda dalam kalimat klinis ("kunjungan jantung pertama").
    noun: str = 'jantung'
    #: Awalan kode katalog penunjang poli ini (``kardio-``, ``bedah-``).
    katalog_prefix: str = 'kardio-'

    @property
    def steps(self):
        from .workflow_schemas import STEP_SCHEMAS
        return STEP_SCHEMAS[self.service_line]

    def red_flag_labels(self):
        from .workflow_schemas import STEP_LABELS
        return STEP_LABELS[self.red_flag_field]

    def red_flag_pemicu(self):
        """Kode red flag yang mencatat stempel waktu skrining (``red_flag_at``)."""
        if self.service_line == 'RAJAL_BEDAH':
            from .schemas_bedah import RED_FLAG_BERAT
            return RED_FLAG_BERAT
        from .workflow_schemas import RED_FLAG_DOOR_TO_ECG
        return RED_FLAG_DOOR_TO_ECG

    def validate_step(self, step, values, draft=None):
        """Aturan lintas-field langkah ini: ``{field: [pesan]}``, kosong bila sah.

        ``draft`` (draf seluruh langkah yang tersimpan) hanya dipakai aturan yang melintasi langkah.
        """
        if not self.rules:
            return {}
        from importlib import import_module
        modul, fungsi = self.rules.split(':')
        return getattr(import_module(modul), fungsi)(step, values, draft=draft)

    def enabled(self) -> bool:
        return bool(getattr(settings, self.flag_name, False))


_REGISTRY = (
    PoliSpec(
        poli_code='POLI_JANTUNG', unit_code='POLI-JANTUNG', service_line='RAJAL_JANTUNG',
        schema_key='RAJAL_JANTUNG_V1', flag_name='POLI_JANTUNG_WORKFLOW_ENABLED',
        label='Poli Spesialis Jantung', rules='pasien.workflow_schemas:validate_jantung_rules'),
    PoliSpec(
        poli_code='POLI_BEDAH', unit_code='POLI-BEDAH', service_line='RAJAL_BEDAH',
        schema_key='RAJAL_BEDAH_V1', flag_name='POLI_BEDAH_WORKFLOW_ENABLED',
        label='Poli Spesialis Bedah', red_flag_field='red_flag_bedah', transfer_label='Poli Bedah',
        noun='bedah', katalog_prefix='bedah-',
        rules='pasien.workflow_schemas:validate_bedah_rules'),
)


def by_poli(poli_code):
    return next((s for s in _REGISTRY if s.poli_code == poli_code), None)


def by_unit_code(unit_code):
    if not unit_code:
        return None
    return next((s for s in _REGISTRY if s.unit_code == unit_code), None)


def by_service_line(service_line):
    return next((s for s in _REGISTRY if s.service_line == service_line), None)


def enabled(poli_code) -> bool:
    spec = by_poli(poli_code)
    return spec.enabled() if spec else False


def rajal_service_lines():
    return frozenset(s.service_line for s in _REGISTRY)


def rajal_unit_codes():
    return frozenset(s.unit_code for s in _REGISTRY)
