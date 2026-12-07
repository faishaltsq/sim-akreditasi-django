"""Diagnosis Poli Bedah Langkah 8: pintasan dari master ICD-10 dan kelengkapan atribut.

Kode ICD-10 tidak ditanam dari dokumen v2.3 (G5): dokumen memuat contoh kode yang
meragukan, dan Indonesia memakai ICD-10 WHO. Pintasan hanya menunjuk awalan kode;
yang tampil adalah baris master sistem. Awalan tanpa baris master dilewati dan
dilaporkan supaya koder dapat memperbaikinya, bukan dibuatkan diam-diam.
"""
from django.db.models import Q, Value
from django.db.models.functions import Replace

from pasien import schemas_bedah as _sb

#: Batas baris master per pintasan; pencarian bebas tetap mencakup semuanya.
BATAS_KODE_PER_PINTASAN = 40


def _normal(kode):
    return (kode or '').replace('.', '').upper()


def pintasan_diagnosis():
    """``{'pintasan': [...], 'tidak_cocok': [...]}`` dari master ICD-10 sistem.

    ``pintasan``: kelompok dengan sedikitnya satu baris master, berisi
    ``kode``/``nama`` baris yang cocok. ``tidak_cocok``: awalan yang tidak punya
    baris master, per kelompok, dalam urutan dokumen.
    """
    from klinis.models import MasterIcd10

    awalan = {kunci: tuple(_normal(a) for a in daftar)
              for kunci, daftar in _sb.PINTASAN_DIAGNOSIS.items()}
    kondisi = Q()
    for daftar in awalan.values():
        for item in daftar:
            kondisi |= Q(kode_polos__startswith=item)
    baris = list(
        MasterIcd10.objects.annotate(kode_polos=Replace('kode', Value('.'), Value('')))
        .filter(kondisi).order_by('kode').values('kode', 'nama', 'kode_polos'))
    label = _sb.LABELS['diagnosis_utama_bedah']
    pintasan, tidak_cocok = [], []
    for kunci, daftar in awalan.items():
        cocok = [b for b in baris if b['kode_polos'].upper().startswith(daftar)]
        hilang = [asli for asli, item in zip(_sb.PINTASAN_DIAGNOSIS[kunci], daftar)
                  if not any(b['kode_polos'].upper().startswith(item) for b in cocok)]
        if cocok:
            pintasan.append({
                'kunci': kunci, 'label': label[kunci],
                'kode': [{'kode': b['kode'], 'nama': b['nama']}
                         for b in cocok[:BATAS_KODE_PER_PINTASAN]],
            })
        if hilang:
            tidak_cocok.append({'kunci': kunci, 'label': label[kunci], 'prefiks': hilang})
    return {'pintasan': pintasan, 'tidak_cocok': tidak_cocok}


def atribut_diagnosis_lengkap(workflow):
    """Sisi anatomi dan status kepastian sudah tersimpan di draf Langkah 8."""
    data = ((getattr(workflow, 'draft_payload', None) or {}).get('8')) or {}
    return bool(data.get('lateralitas_diagnosis') and data.get('status_kepastian_diagnosis'))
