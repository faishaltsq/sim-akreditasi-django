"""Katalog penunjang Poli Spesialis Bedah dan empat bundel order (dokumen v2.3, Langkah 7).

Struktur mengikuti dokumen: Level 1 kategori/routing unit, Level 2 sub-kelompok,
Level 3 item. Model katalog membutuhkan satu tingkat instalasi di antaranya
(kategori > instalasi > kelompok > item), sama seperti katalog Poli Jantung.

Hanya pemeriksaan yang disebut dokumen yang dibuat. Tidak ada tarif di sini:
tarif tetap berasal dari master tarif; item tanpa tarif berarti belum ditetapkan.
"""
import json
from collections import OrderedDict

SOURCE_VERSION = 'SPEC-2026-12-06-POLI-BEDAH-V2.3'
SOURCE_NOTE = 'Katalog penunjang Lapis 2, Modul RME Polispesialis Bedah ARIMA v2.3 (Langkah 7).'
PREFIX = 'bedah-'

#: Kunci unit tujuan dan kode UnitKerja bawaan; dapat diganti lewat ``--map``.
DEFAULT_MAP = {
    'LAB': 'LAB-BDRS',
    'RAD': 'RAD',
    'PA': 'PATOLOGI-MIKRO',
    'PRAANESTESI': 'POLI-JANTUNG',
}

_LAB = {'required': ['specimen']}
_TANPA = {'required': []}
#: CT-Scan kontras membutuhkan persiapan; skemanya mengikuti kunci yang sudah dipakai katalog.
_KONTRAS = {'required': []}


def _item(kode, nama, jenis, prep, panel=False, note=''):
    data = {'kode': PREFIX + kode, 'nama': nama, 'jenis_order': jenis,
            'preparation_schema': prep}
    if panel:
        data['is_panel'] = True
    if note:
        data['source_note'] = note
    return data


def _kelompok(kode, nama, urutan, items):
    return {'kode': PREFIX + kode, 'nama': nama, 'urutan': urutan, 'items': items}


def _tingkat():
    return [
        {'kode': PREFIX + 'lab', 'nama': 'Laboratorium', 'urutan': 1, 'children': [
            {'kode': PREFIX + 'lab-lis', 'nama': 'Routing ke LIS', 'unit': 'LAB', 'urutan': 1,
             'children': [
                 _kelompok('lab-hematologi', 'Hematologi Rutin & Lengkap', 1, [
                     _item('darah-lengkap', 'Darah Lengkap', 'LAB', _LAB, panel=True),
                 ]),
                 _kelompok('lab-hemostasis', 'Hemostasis / Koagulasi (PT, APTT, INR)', 2, [
                     _item('pt-aptt-inr', 'PT / APTT / INR', 'LAB', _LAB, panel=True),
                     _item('masa-perdarahan-pembekuan', 'Masa Perdarahan / Pembekuan', 'LAB', _LAB),
                 ]),
                 _kelompok('lab-kimia', 'Kimia Klinik (Gula Darah, Fungsi Ginjal, Fungsi Hati, Elektrolit)', 3, [
                     _item('gds', 'Gula Darah Sewaktu (GDS)', 'LAB', _LAB),
                     _item('ureum', 'Ureum', 'LAB', _LAB),
                     _item('kreatinin', 'Kreatinin', 'LAB', _LAB),
                     _item('sgot-sgpt', 'SGOT / SGPT', 'LAB', _LAB, panel=True),
                     _item('elektrolit', 'Elektrolit', 'LAB', _LAB, panel=True),
                     _item('amilase-lipase', 'Amilase / Lipase', 'LAB', _LAB, panel=True),
                     _item('urinalisis', 'Urinalisis', 'LAB', _LAB,
                           note='Dokumen menyebut Urinalisis pada paket Nyeri Abdomen Akut tanpa '
                                'menyebut kelompoknya; ditempatkan di Kimia Klinik.'),
                 ]),
                 _kelompok('lab-imunoserologi', 'Imunoserologi / Penanda Infeksi & Tumor', 4, [
                     _item('hbsag', 'HBsAg', 'LAB', _LAB),
                     _item('anti-hiv', 'Anti-HIV', 'LAB', _LAB),
                     _item('crp', 'CRP', 'LAB', _LAB),
                     _item('cea', 'CEA', 'LAB', _LAB),
                     _item('afp', 'AFP', 'LAB', _LAB),
                 ]),
             ]},
        ]},
        {'kode': PREFIX + 'rad', 'nama': 'Radiologi & Pencitraan', 'urutan': 2, 'children': [
            {'kode': PREFIX + 'rad-ris', 'nama': 'Routing ke RIS/PACS', 'unit': 'RAD', 'urutan': 1,
             'children': [
                 _kelompok('rad-foto-polos', 'Foto Polos (X-Ray Konvensional)', 1, [
                     _item('rontgen-thorax', 'Rontgen Thorax', 'RADIOLOGI', _TANPA),
                     _item('foto-polos-abdomen-3-posisi', 'Foto Polos Abdomen 3 Posisi',
                           'RADIOLOGI', _TANPA),
                 ]),
                 _kelompok('rad-usg', 'Ultrasonografi (USG)', 2, [
                     _item('usg-regio-massa', 'USG Regio / Massa', 'RADIOLOGI', _TANPA),
                     _item('usg-abdomen', 'USG Abdomen', 'RADIOLOGI', _TANPA),
                 ]),
                 _kelompok('rad-ct', 'CT-Scan (Non-Kontras / Kontras)', 3, [
                     _item('ct-scan-non-kontras', 'CT-Scan Non-Kontras', 'RADIOLOGI', _TANPA),
                     _item('ct-scan-kontras', 'CT-Scan Kontras', 'RADIOLOGI', _KONTRAS),
                 ]),
                 _kelompok('rad-mri', 'MRI', 4, [
                     _item('mri', 'MRI', 'RADIOLOGI', _TANPA),
                 ]),
             ]},
        ]},
        {'kode': PREFIX + 'pa', 'nama': 'Patologi Anatomi & Mikrobiologi', 'urutan': 3, 'children': [
            {'kode': PREFIX + 'pa-unit', 'nama': 'Routing ke LIS/PA', 'unit': 'PA', 'urutan': 1,
             'children': [
                 _kelompok('pa-sitologi', 'Sitologi / FNAB', 1, [
                     _item('fnab', 'FNAB (Fine Needle Aspiration Biopsy)', 'LAINNYA', _TANPA,
                           note='Paket Evaluasi Benjolan menyebut "FNAB / Biopsi PA"; '
                                'biopsi jaringan dipilih dari kelompok Histopatologi.'),
                 ]),
                 _kelompok('pa-histopatologi', 'Histopatologi Jaringan Kecil / Sedang / Besar', 2, [
                     _item('histopatologi-kecil', 'Histopatologi Jaringan Kecil', 'LAINNYA', _TANPA),
                     _item('histopatologi-sedang', 'Histopatologi Jaringan Sedang', 'LAINNYA', _TANPA),
                     _item('histopatologi-besar', 'Histopatologi Jaringan Besar', 'LAINNYA', _TANPA),
                 ]),
                 _kelompok('pa-kultur', 'Kultur & Uji Resistensi Antibiotik', 3, [
                     _item('kultur-resistensi', 'Kultur & Uji Resistensi Antibiotik', 'LAB', _LAB),
                 ]),
             ]},
        ]},
        {'kode': PREFIX + 'anestesi', 'nama': 'Penunjang Pra-Anestesi & Kardiopulmoner',
         'urutan': 4, 'children': [
            {'kode': PREFIX + 'anestesi-unit', 'nama': 'Unit Diagnostik Pra-Anestesi',
             'unit': 'PRAANESTESI', 'urutan': 1, 'children': [
                 _kelompok('anestesi-kardiopulmoner', 'EKG, Ekokardiografi, Spirometri', 1, [
                     _item('ekg-12-lead', 'Elektrokardiografi (EKG 12 Lead)', 'EKG', _TANPA),
                     _item('ekokardiografi', 'Ekokardiografi', 'LAINNYA', _TANPA),
                     _item('spirometri', 'Spirometri', 'LAINNYA', _TANPA),
                 ]),
             ]},
        ]},
    ]


def katalog():
    """Payload katalog dalam bentuk yang sama dengan ``penunjang_kardio.json``."""
    return {'source_version': SOURCE_VERSION, 'source_note': SOURCE_NOTE, 'tingkat': _tingkat()}


#: Empat bundel one-click dari dokumen. Nilai: kode item katalog (tanpa awalan).
BUNDEL = OrderedDict([
    ('PRA_OPERASI_MINOR', {
        'nama': 'Paket Pra-Operasi Minor',
        'item': ('darah-lengkap', 'masa-perdarahan-pembekuan', 'pt-aptt-inr', 'gds', 'hbsag'),
        'catatan': 'Dokumen: Darah Lengkap, Masa Perdarahan/Pembekuan atau PT/APTT, GDS, HBsAg. '
                   'Kedua pilihan hemostasis dimuat; dokter menghapus yang tidak diperlukan.',
    }),
    ('PRA_OPERASI_MAYOR', {
        'nama': 'Paket Pra-Operasi Mayor',
        'item': ('darah-lengkap', 'pt-aptt-inr', 'ureum', 'kreatinin', 'sgot-sgpt', 'gds',
                 'elektrolit', 'hbsag', 'anti-hiv', 'rontgen-thorax', 'ekg-12-lead'),
        'catatan': '',
    }),
    ('EVALUASI_BENJOLAN', {
        'nama': 'Paket Evaluasi Benjolan / Tumor',
        'item': ('darah-lengkap', 'usg-regio-massa', 'fnab'),
        'catatan': 'Dokumen menyebut "FNAB / Biopsi PA"; biopsi jaringan ditambahkan dari '
                   'kelompok Histopatologi bila FNAB tidak memadai.',
    }),
    ('NYERI_ABDOMEN_AKUT', {
        'nama': 'Paket Nyeri Abdomen Akut',
        'item': ('darah-lengkap', 'amilase-lipase', 'urinalisis',
                 'foto-polos-abdomen-3-posisi', 'usg-abdomen'),
        'catatan': '',
    }),
])


def kode_item_bundel(kunci):
    """Kode katalog lengkap (dengan awalan) untuk satu bundel."""
    return [PREFIX + kode for kode in BUNDEL[kunci]['item']]


def bundel_bedah():
    """Bundel dengan item aktif dari basis data, urut sesuai dokumen.

    Item yang belum dimuat atau belum aktif dilaporkan di ``tidak_tersedia``
    supaya tombol bundel tidak diam-diam memesan lebih sedikit dari yang dijanjikan.
    """
    from klinis.models import ItemPenunjang

    hasil = []
    for kunci, bundel in BUNDEL.items():
        kode_list = kode_item_bundel(kunci)
        ada = {i.kode: i for i in ItemPenunjang.objects.filter(kode__in=kode_list, active=True)}
        item = [{'id': ada[k].pk, 'kode': k, 'nama': ada[k].nama,
                 'specimen': 'specimen' in (ada[k].preparation_schema or {}).get('required', [])}
                for k in kode_list if k in ada]
        hasil.append({
            'kunci': kunci,
            'nama': bundel['nama'],
            'catatan': bundel['catatan'],
            'item': item,
            'item_json': json.dumps(item),
            'tidak_tersedia': [k for k in kode_list if k not in ada],
        })
    return hasil
