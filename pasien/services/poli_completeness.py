"""F8.2 — aturan "asesmen awal terisi" untuk deep-link tombol SOAP dasbor.

Matriks §5 (Bagian F) memberi satu tombol SOAP dua target: Langkah 2 bila
asesmen awal perawat (Langkah 1–6) belum terisi, Langkah 8 bila sudah terisi.
Aturan itu ditulis **satu kali** di sini dan dipakai dua tempat:

* ``rajal_dashboard`` menentukan target tautan tombol SOAP per baris;
* ``igd_finalization.missing_rajal_sections`` menentukan langkah mana yang
  masih kurang sebelum finalisasi.

Definisi "minimal terisi" tidak dikarang: sebuah langkah dianggap terisi bila
``draft_payload``-nya memuat **satu nilai saja** yang tidak kosong. Itu
predikat yang sudah dipakai penjaga finalisasi sejak F1, jadi tombol dan
gerbang finalisasi tidak dapat berbeda pendapat.

Langkah yang dikecualikan (``exemptions['step_N']``) dihitung terpenuhi,
persis seperti di penjaga finalisasi: pengecualian resmi berarti langkah itu
tidak lagi dituntut.
"""
from dataclasses import dataclass

from pasien.workflow_schemas import RAJAL_JANTUNG_STEP_NUMBERS, RAJAL_JANTUNG_STEPS

#: Langkah "asesmen awal perawat" yang menentukan target tombol SOAP.
EARLY_STEP_NUMBERS = tuple(number for number in RAJAL_JANTUNG_STEP_NUMBERS if number <= 6)

#: Target saat Langkah 1–6 belum minimal terisi — Skrining & cara datang.
SOAP_ENTRY_STEP = 2
#: Target saat Langkah 1–6 sudah minimal terisi — Diagnosis & rencana.
SOAP_CLINICAL_STEP = 8

_EMPTY = (None, '', [], {})

#: K5: isian wajib per langkah sebelum diagnosis dikunci.
DATA_WAJIB_PER_LANGKAH = {
    2: ('keluhan_utama', 'alur_awal'),
    3: ('anamnesis_rps', 'alergi_status'),
    4: ('ttv_sistole', 'ttv_diastole', 'ttv_nadi', 'ttv_rr', 'ttv_suhu', 'ttv_spo2'),
    5: ('risiko_jatuh_kategori', 'skrining_gizi_kategori'),
    6: ('keadaan_umum_kardio', 'bunyi_jantung', 'bunyi_napas'),
}

#: Poli Bedah: nama field mengikuti ``RAJAL_BEDAH_STEPS`` (dokumen v2.3).
DATA_WAJIB_BEDAH = {
    2: ('alur_awal_bedah',),
    3: ('anamnesis_rps', 'alergi_status_bedah'),
    4: ('ttv_sistole', 'ttv_diastole', 'ttv_nadi', 'ttv_rr', 'ttv_suhu', 'ttv_spo2'),
    5: ('risiko_jatuh_bedah', 'skrining_gizi_bedah'),
    6: ('keadaan_umum_bedah', 'lokalis_look'),
    10: ('kondisi_akhir_bedah', 'respons_tindakan_bedah', 'ttv_pulang_sistole',
         'ttv_pulang_diastole', 'ttv_pulang_nadi', 'ttv_pulang_rr', 'ttv_pulang_suhu',
         'ttv_pulang_spo2', 'disposisi_bedah'),
}

#: Isian wajib menurut jalur layanan; jalur tak dikenal memakai Jantung (perilaku lama).
DATA_WAJIB_MENURUT_JALUR = {'RAJAL_BEDAH': DATA_WAJIB_BEDAH}

#: Langkah penunjang: cukup satu order aktif atau catatan penunjang.
PENUNJANG_STEP = 7
PENUNJANG_LABEL = 'Order penunjang atau catatan penunjang'

#: Label cadangan bila skema langkah tidak menyediakan label isian.
FIELD_LABELS = {
    'keluhan_utama': 'Keluhan utama',
    'alur_awal': 'Alur awal kedatangan',
    'anamnesis_rps': 'Riwayat penyakit sekarang',
    'alergi_status': 'Status alergi',
    'ttv_sistole': 'Tekanan darah sistole',
    'ttv_diastole': 'Tekanan darah diastole',
    'ttv_nadi': 'Nadi',
    'ttv_rr': 'Laju napas',
    'ttv_suhu': 'Suhu',
    'ttv_spo2': 'Saturasi oksigen',
    'risiko_jatuh_kategori': 'Kategori risiko jatuh',
    'skrining_gizi_kategori': 'Kategori skrining gizi',
    'keadaan_umum_kardio': 'Keadaan umum',
    'bunyi_jantung': 'Bunyi jantung',
    'bunyi_napas': 'Bunyi napas',
}

def step_hidden_only(number):
    """True bila semua field langkah ini hanya baca data pendaftaran.

    Sifatnya diturunkan dari skema, bukan nomor langkah yang ditulis khusus.
    """
    spec = RAJAL_JANTUNG_STEPS.get(number)
    return bool(spec and spec.hidden_only)


def step_minimally_filled(values):
    """True bila satu nilai pada langkah ini tidak kosong.

    ``values`` adalah isi ``draft_payload['<langkah>']``. Nilai kosong yang
    diakui sama dengan penjaga finalisasi: ``None``, string kosong, daftar
    kosong, dan objek kosong.
    """
    if not isinstance(values, dict):
        return False
    return any(value not in _EMPTY for value in values.values())

@dataclass(frozen=True)
class PoliCompleteness:
    """Hasil penilaian Langkah 1–6 untuk satu episode POLI-JANTUNG."""

    filled_steps: tuple
    missing_steps: tuple

    @property
    def complete(self):
        return not self.missing_steps

    @property
    def soap_step(self):
        """Langkah tujuan tombol SOAP: 8 bila lengkap, 2 bila belum."""
        return SOAP_CLINICAL_STEP if self.complete else SOAP_ENTRY_STEP

def poli_completeness(workflow):
    """Nilai Langkah 1–6 episode; ``workflow=None`` berarti belum ada isian."""
    draft = (workflow.draft_payload or {}) if workflow is not None else {}
    exemptions = (workflow.exemptions or {}) if workflow is not None else {}
    filled, missing = [], []
    for number in EARLY_STEP_NUMBERS:
        if (f'step_{number}' in exemptions or step_hidden_only(number)
                or step_minimally_filled(draft.get(str(number)))):
            filled.append(number)
        else:
            missing.append(number)
    return PoliCompleteness(tuple(filled), tuple(missing))




def _field_label(number, name, service_line=None):
    """Label isian dari skema langkah, dengan peta label lokal sebagai cadangan."""
    from pasien.workflow_schemas import STEP_SCHEMAS

    spec = STEP_SCHEMAS.get(service_line or 'RAJAL_JANTUNG', RAJAL_JANTUNG_STEPS).get(number)
    for field in getattr(spec, 'fields', ()) or ():
        if getattr(field, 'name', None) == name:
            label = getattr(field, 'label', '')
            if label:
                return str(label)
    return FIELD_LABELS.get(name, name)


def data_wajib_kurang(workflow):
    """Daftar ``(nomor_langkah, label_isian)`` yang masih kurang (K5)."""
    return [(number, label) for number, _name, label in data_wajib_kurang_rinci(workflow)]


def data_wajib_kurang_rinci(workflow):
    """Daftar ``(nomor_langkah, nama_isian, label_isian)`` yang masih kurang (K5).

    Dipakai penjaga tanda tangan/finalisasi dan blok peringatan Langkah 8.
    Langkah yang tercatat di ``workflow.exemptions`` tidak dituntut lagi.
    ``workflow`` kosong berarti semua isian wajib dianggap kurang.
    """
    draft = (workflow.draft_payload or {}) if workflow is not None else {}
    exemptions = (workflow.exemptions or {}) if workflow is not None else {}
    missing = []
    jalur = workflow.service_line if workflow is not None else None
    wajib = DATA_WAJIB_MENURUT_JALUR.get(jalur, DATA_WAJIB_PER_LANGKAH)
    for number in sorted(wajib):
        if f'step_{number}' in exemptions:
            continue
        values = draft.get(str(number))
        if not isinstance(values, dict):
            values = {}
        for name in wajib[number]:
            if values.get(name) in _EMPTY:
                missing.append((number, name, _field_label(number, name, jalur)))
    if f'step_{PENUNJANG_STEP}' not in exemptions:
        values = draft.get(str(PENUNJANG_STEP))
        if not isinstance(values, dict):
            values = {}
        ada_order = (
            workflow is not None
            and workflow.kunjungan.order_penunjang.exclude(status='BATAL').exists()
        )
        if values.get('penunjang_catatan') in _EMPTY and not ada_order:
            missing.append((PENUNJANG_STEP, 'penunjang_catatan', PENUNJANG_LABEL))
    return missing
