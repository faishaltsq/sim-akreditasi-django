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

    @property
    def steps(self):
        from .workflow_schemas import STEP_SCHEMAS
        return STEP_SCHEMAS[self.service_line]

    def enabled(self) -> bool:
        return bool(getattr(settings, self.flag_name, False))


_REGISTRY = (
    PoliSpec(
        poli_code='POLI_JANTUNG', unit_code='POLI-JANTUNG', service_line='RAJAL_JANTUNG',
        schema_key='RAJAL_JANTUNG_V1', flag_name='POLI_JANTUNG_WORKFLOW_ENABLED',
        label='Poli Spesialis Jantung'),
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
