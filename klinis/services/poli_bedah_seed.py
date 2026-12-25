"""Katalog penunjang Poli Spesialis Bedah dan empat bundel order (dokumen v2.3, Langkah 7).

Struktur mengikuti dokumen: Level 1 kategori/routing unit, Level 2 sub-kelompok,
Level 3 item. Model katalog membutuhkan satu tingkat instalasi di antaranya
(kategori > instalasi > kelompok > item), sama seperti katalog Poli Jantung.

Hanya pemeriksaan yang disebut dokumen yang dibuat. Tidak ada tarif di sini:
tarif tetap berasal dari master tarif; item tanpa tarif berarti belum ditetapkan.
"""
import json
from collections import OrderedDict

SOURCE_VERSION = 'SPEC-2026-12-25-POLI-BEDAH-LANGKAH-7'
SOURCE_NOTE = 'Katalog penunjang Langkah 7 Poli Spesialis Bedah, dokumen pembenaran 25 Desember 2026.'
PREFIX = 'bedah-'

#: Kunci unit tujuan dan kode UnitKerja bawaan; dapat diganti lewat ``--map``.
DEFAULT_MAP = {
    'LAB': 'LAB-BDRS',
    'RAD': 'RAD',
    'PA': 'PATOLOGI-MIKRO',
    'PRAANESTESI': 'POLI-JANTUNG',
    'KONSUL_PD': 'KSM-PD',
    'KONSUL_JANTUNG': 'POLI-JANTUNG',
}

_LAB = {'required': ['specimen']}
_TANPA = {'required': []}

#: Item dan kelompok katalog lama yang sudah digantikan. Seed menonaktifkannya, tidak menghapus:
#: order lama tetap menunjuk itemnya.
ITEM_PENSIUN = ('crp', 'ct-scan-non-kontras', 'ct-scan-kontras', 'ekokardiografi', 'spirometri')
KELOMPOK_PENSIUN = ('lab-hemostasis', 'rad-ct', 'rad-mri', 'pa-histopatologi', 'pa-kultur')


def _item(kode, nama, jenis, prep, panel=False, consent=False, note=''):
    data = {'kode': PREFIX + kode, 'nama': nama, 'jenis_order': jenis,
            'preparation_schema': prep}
    if panel:
        data['is_panel'] = True
    if consent:
        data['butuh_consent'] = True
    if note:
        data['source_note'] = note
    return data


def _lab(kode, nama, **lain):
    return _item(kode, nama, 'LAB', _LAB, **lain)


def _rad(kode, nama, **lain):
    return _item(kode, nama, 'RADIOLOGI', _TANPA, **lain)


def _pa(kode, nama):
    return _item(kode, nama, 'LAINNYA', _TANPA, consent=True)


def _ct(regio, nama):
    return [_rad(f'ct-{regio}', f'CT-Scan {nama} Tanpa Kontras'),
            _rad(f'ct-{regio}-kontras', f'CT-Scan {nama} Dengan Kontras', consent=True)]


def _konsultasi(kode, nama, unit=None):
    data = _item(kode, nama, 'LAINNYA', _TANPA)
    if unit:
        data['unit'] = unit  # Unit tujuan item ini berbeda dari unit kelompoknya.
    return data


def _kelompok(kode, nama, urutan, items):
    return {'kode': PREFIX + kode, 'nama': nama, 'urutan': urutan, 'items': items}


def _tingkat():
    paket = 'Tidak disebut tabel Langkah 7; dipertahankan karena dipakai paket order.'
    return [
        {'kode': PREFIX + 'lab', 'nama': 'Laboratorium', 'urutan': 1, 'children': [
            {'kode': PREFIX + 'lab-lis', 'nama': 'Routing ke LIS', 'unit': 'LAB', 'urutan': 1,
             'children': [
                 _kelompok('lab-hematologi', 'Hematologi & Hemostasis (Pra-Bedah)', 1, [
                     _lab('darah-lengkap', 'Darah Lengkap (CBC)', panel=True),
                     _lab('golongan-darah', 'Golongan Darah ABO/Rhesus'),
                     _lab('masa-perdarahan-pembekuan', 'Masa Perdarahan (BT) & Masa Pembekuan (CT)'),
                     _lab('pt-aptt-inr', 'PT, INR, & APTT', panel=True),
                 ]),
                 _kelompok('lab-kimia', 'Kimia Klinik, Ginjal & Elektrolit', 2, [
                     _lab('gds', 'Gula Darah Sewaktu (GDS)'),
                     _lab('gdp', 'Gula Darah Puasa (GDP)'),
                     _lab('hba1c', 'HbA1c'),
                     _lab('ureum', 'Ureum'),
                     _lab('kreatinin', 'Kreatinin (eGFR)'),
                     _lab('sgot-sgpt', 'SGOT, SGPT', panel=True),
                     _lab('elektrolit', 'Elektrolit Lengkap (Na, K, Cl)', panel=True),
                     _lab('albumin', 'Albumin'),
                     _lab('amilase-lipase', 'Amilase / Lipase', panel=True, note=paket),
                     _lab('urinalisis', 'Urinalisis', note=paket),
                 ]),
                 _kelompok('lab-imunoserologi', 'Imunoserologi & Penanda Tumor', 3, [
                     _lab('hbsag', 'HBsAg'),
                     _lab('anti-hcv', 'Anti-HCV'),
                     _lab('anti-hiv', 'Anti-HIV'),
                     _lab('cea', 'CEA'),
                     _lab('afp', 'AFP'),
                     _lab('ca-19-9', 'CA 19-9'),
                     _lab('ca-125', 'CA 125'),
                     _lab('psa', 'PSA'),
                 ]),
             ]},
        ]},
        {'kode': PREFIX + 'rad', 'nama': 'Radiologi & Pencitraan', 'urutan': 2, 'children': [
            {'kode': PREFIX + 'rad-ris', 'nama': 'Routing ke RIS/PACS', 'unit': 'RAD', 'urutan': 1,
             'children': [
                 _kelompok('rad-foto-polos', 'Radiologi Konvensional & Kontras', 1, [
                     _rad('rontgen-thorax', 'Rontgen Thorax PA (evaluasi pra-anestesi)'),
                     _rad('foto-polos-abdomen-3-posisi', 'Foto Polos Abdomen 3 Posisi (BNO)'),
                     _rad('barium-enema', 'Barium Enema'),
                     _rad('appendicogram', 'Appendicogram'),
                     _rad('ivp', 'Urografi Intravena (IVP)'),
                 ]),
                 _kelompok('rad-usg', 'Ultrasonografi (USG) & CT-Scan / MRI', 2, [
                     _rad('usg-abdomen', 'USG Abdomen Atas-Bawah'),
                     _rad('usg-apendiks', 'USG Apendiks'),
                     _rad('usg-soft-tissue', 'USG Soft Tissue'),
                     _rad('usg-mammae', 'USG Mammae'),
                     _rad('usg-tiroid', 'USG Tiroid'),
                     _rad('doppler-vaskular', 'Doppler Vaskular'),
                     _rad('usg-regio-massa', 'USG Regio / Massa', note=paket),
                     *_ct('abdomen', 'Abdomen'),
                     *_ct('kepala', 'Kepala'),
                     *_ct('toraks', 'Toraks'),
                     _rad('mri', 'MRI'),
                 ]),
             ]},
        ]},
        {'kode': PREFIX + 'pa', 'nama': 'Patologi Anatomi & Mikrobiologi', 'urutan': 3, 'children': [
            {'kode': PREFIX + 'pa-unit', 'nama': 'Routing ke LIS/PA', 'unit': 'PA', 'urutan': 1,
             'children': [
                 _kelompok('pa-sitologi', 'Sitologi, Histopatologi & Kultur', 1, [
                     _pa('fnab', 'FNAB (Biopsi Aspirasi Jarum Halus)'),
                     # Tiga ukuran dipertahankan: tarif dan tindakan poli menunjuk kodenya.
                     _pa('histopatologi-kecil', 'Histopatologi Jaringan Biopsi / Operasi Kecil'),
                     _pa('histopatologi-sedang', 'Histopatologi Jaringan Biopsi / Operasi Sedang'),
                     _pa('histopatologi-besar', 'Histopatologi Jaringan Biopsi / Operasi Besar'),
                     _lab('kultur-resistensi', 'Kultur Pus / Swab Luka & Uji Sensitivitas Antibiotik'),
                 ]),
             ]},
        ]},
        {'kode': PREFIX + 'anestesi', 'nama': 'Penunjang Pra-Anestesi', 'urutan': 4, 'children': [
            {'kode': PREFIX + 'anestesi-unit', 'nama': 'Unit Diagnostik Pra-Anestesi',
             'unit': 'PRAANESTESI', 'urutan': 1, 'children': [
                 _kelompok('anestesi-kardiopulmoner', 'Evaluasi Kardiopulmonal', 1, [
                     _item('ekg-12-lead', 'EKG 12-Lead (usia ≥ 40 tahun atau dengan komorbid)',
                           'EKG', _TANPA),
                     _konsultasi('konsultasi-pra-anestesi', 'Konsultasi Pra-Anestesi'),
                     _konsultasi('konsultasi-penyakit-dalam', 'Konsultasi Penyakit Dalam', 'KONSUL_PD'),
                     _konsultasi('konsultasi-jantung', 'Konsultasi Jantung', 'KONSUL_JANTUNG'),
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
