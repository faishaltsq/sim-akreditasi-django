"""Tahap 5: skor USG, tingkat risiko, peringkat prioritas, dan penghalang pengajuan RK-UNIT."""
from akreditasi.proker_models import MasalahUnit
from akreditasi.proker_services import alur
from akreditasi.risiko_models import tingkat_risiko

LABEL_TINGKAT = {
    'SANGAT_RENDAH': 'Sangat rendah', 'RENDAH': 'Rendah', 'SEDANG': 'Sedang',
    'TINGGI': 'Tinggi', 'SANGAT_TINGGI': 'Sangat tinggi',
}

PESAN_TANPA_MASALAH = 'Tambahkan minimal satu masalah di Tahap 5 sebelum mengajukan.'


def skor_usg(m):
    return m.u + m.s + m.g


def skor_risiko(m):
    return m.dampak * m.probabilitas


def _kunci(m):
    return (-skor_usg(m), -skor_risiko(m), m.dibuat_at, m.pk)


def peringkat(masalah):
    """USG turun, skor risiko turun, dibuat lebih awal dahulu, lalu pk."""
    return sorted(masalah, key=_kunci)


def _baris(m):
    risiko = skor_risiko(m)
    tingkat = tingkat_risiko(risiko)
    return {'masalah': m, 'usg': skor_usg(m), 'risiko': risiko, 'tingkat': tingkat,
            'tingkat_label': LABEL_TINGKAT[tingkat]}


def prioritas_teratas(program, n=10):
    """Masalah milik program itu sendiri, terurut menurut prioritas."""
    return [_baris(m) for m in peringkat(program.masalah.all())[:n]]


def _id_program_turunan(program):
    """Id program itu dan seluruh turunannya (rekursif, tahan siklus)."""
    ditemui = {program.pk}
    antrean = [program.pk]
    while antrean:
        anak = set(
            type(program).objects.filter(induk_id__in=antrean).values_list('pk', flat=True)
        ) - ditemui
        ditemui |= anak
        antrean = list(anak)
    return ditemui


def rollup_masalah(program):
    """Peringkat gabungan masalah program ini dan semua program turunannya."""
    masalah = MasalahUnit.objects.filter(
        program_id__in=_id_program_turunan(program)).select_related('program')
    return [dict(_baris(m), program_asal=m.program) for m in peringkat(masalah)]


def pemeriksa_usg(program):
    if program.jenis != 'RK_UNIT':
        return []
    if program.masalah.exists():
        return []
    return [PESAN_TANPA_MASALAH]


alur.daftarkan_pemeriksa(pemeriksa_usg)
