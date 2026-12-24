"""Tahap 5: skor USG, tingkat risiko, peringkat prioritas, dan penghalang pengajuan RK-UNIT."""
from akreditasi.proker_models import MasalahUnit, ProgramIndikator, TargetIndikator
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
        program_id__in=_id_program_turunan(program)).select_related('program__unit')
    return [dict(_baris(m), program_asal=m.program) for m in peringkat(masalah)]


def semua_prioritas(program):
    """Semua baris prioritas: milik sendiri untuk RK_UNIT, gabungan turunan untuk jenjang atasnya."""
    if program.jenis == 'RK_UNIT':
        return prioritas_teratas(program, n=None)
    return rollup_masalah(program)


def tabel_masalah_indikator(program):
    """Tabel "No, Masalah dan data, Indikator mutu, Target": semua masalah menurut peringkat.

    ``target`` sejajar ``indikator``: target tahunan tahun program, selain itu ``target_nilai``.
    Indikator ``DITOLAK`` tidak ikut; tiap indikator diberi atribut ``usulan``.
    """
    baris = semua_prioritas(program)
    tautan = list(ProgramIndikator.objects.filter(
        masalah_id__in=[b['masalah'].pk for b in baris]).exclude(
        status_penetapan='DITOLAK').select_related('indikator').order_by('pk'))
    target = dict(TargetIndikator.objects.filter(
        indikator_id__in=[pi.indikator_id for pi in tautan], tahun=program.tahun,
        triwulan=0).values_list('indikator_id', 'nilai'))
    per_masalah = {}
    for pi in tautan:
        pi.indikator.usulan = pi.status_penetapan == 'USULAN'
        per_masalah.setdefault(pi.masalah_id, []).append(pi.indikator)
    hasil = []
    for no, b in enumerate(baris, 1):
        indikator = per_masalah.get(b['masalah'].pk, [])
        hasil.append({
            'no': no, 'masalah': b['masalah'], 'data': b['masalah'].data_pendukung,
            'program_asal': b.get('program_asal'), 'indikator': indikator,
            'target': [target.get(i.pk, i.target_nilai) for i in indikator],
        })
    return hasil


def pemeriksa_usg(program):
    if program.jenis != 'RK_UNIT':
        return []
    if program.masalah.exists():
        return []
    return [PESAN_TANPA_MASALAH]


alur.daftarkan_pemeriksa(pemeriksa_usg)
