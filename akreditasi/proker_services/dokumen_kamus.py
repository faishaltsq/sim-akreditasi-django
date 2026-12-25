"""Kamus Indikator Mutu program: daftar, 20 elemen profil, dan target tiap indikator disetujui.

Memakai struktur netral ``dokumen`` (F8-R1). Elemen, label jenis, dan penulisan angka target
sama dengan layar Tahap 6 dan layar profil indikator. Target di daftar, tabel, dan elemen 10
berasal dari target tahun program; daftar dan tabel memakai sel target semua dokumen.
"""
from django.db.models import prefetch_related_objects

from akreditasi.models import RumahSakitProfile
from akreditasi.proker_services.dokumen import (
    BELUM_DIISI, Bagian, Dokumen, Paragraf, _kop, _tabel, sel_target,
)
from akreditasi.proker_services.indikator import indikator_disetujui
from akreditasi.risiko_models import _LABEL_JENIS_PROFIL

BELUM_ADA_INDIKATOR = 'Belum ada indikator yang disetujui'
NONAKTIF = 'Nonaktif'
#: Kolom target tabel: triwulan 0 adalah target tahunan.
KOLOM_TARGET = ('Tahunan', 'TW I', 'TW II', 'TW III', 'TW IV')


def _isi(teks):
    return str(teks) if str(teks).strip() else BELUM_DIISI


def _jenis(indikator):
    return _LABEL_JENIS_PROFIL.get(indikator.jenis_standar, indikator.get_jenis_display())


def _bagian_indikator(nomor, indikator, target, tahun):
    elemen = [[str(n), label, _isi(nilai)]
              for n, (label, nilai) in enumerate(indikator.profil_20_elemen(tahun), 1)]
    unit = indikator.unit.name if indikator.unit else BELUM_DIISI
    identitas = [f'Kode Indikator: {indikator.kode_indikator}']
    if not indikator.aktif:
        identitas.append(f'Keterangan: {NONAKTIF}')
    return Bagian(f'{nomor}. {indikator.nama_indikator} ({_jenis(indikator)})', [
        # Keduanya ditandai lekat agar tetap sehalaman dengan judul bagian dan tabelnya.
        Paragraf(' | '.join(identitas), lekat=True),
        Paragraf(f'Unit: {unit}', lekat=True),
        _tabel(('No', 'Elemen', 'Isi'), elemen, (1, 5, 14)),
        Paragraf(f'Rujukan Regulasi: {_isi(indikator.rujukan_regulasi_teks())}'),
        Paragraf(f'Target {tahun}:'),
        _tabel(KOLOM_TARGET, [[sel_target(indikator, target, n) for n in range(5)]], (1,) * 5),
    ])


def susun_kamus_indikator(program) -> Dokumen:
    """Kamus indikator disetujui milik ``program`` (yang tampil di Tahap 6 program itu)."""
    daftar = [pi.indikator for pi in indikator_disetujui(program).select_related(
        'indikator__unit').order_by(
        'indikator__kode_indikator', 'indikator__nama_indikator')]
    prefetch_related_objects(daftar, 'target_tahunan')
    target = {
        (i.pk, t.triwulan): t.nilai
        for i in daftar for t in i.target_tahunan.all() if t.tahun == program.tahun}
    if daftar:
        baris = [
            [str(n), i.kode_indikator,
             i.nama_indikator if i.aktif else f'{i.nama_indikator} ({NONAKTIF})',
             _jenis(i), sel_target(i, target)]
            for n, i in enumerate(daftar, 1)]
        ringkas = [_tabel(
            ('No', 'Kode', 'Nama Indikator', 'Jenis', f'Target Tahunan {program.tahun}'), baris,
            (1, 4, 9, 3, 3))]
    else:
        ringkas = [Paragraf(BELUM_ADA_INDIKATOR)]
    nama_unit = 'Rumah Sakit' if program.jenis == 'PRG_RS' else program.unit.name
    return Dokumen(
        judul=f'Kamus Indikator Mutu {nama_unit} Tahun {program.tahun}', nomor=program.nomor,
        kop=_kop(program, RumahSakitProfile.objects.first()),
        bagian=[Bagian('Daftar Indikator', ringkas), *[
            _bagian_indikator(n, i, target, program.tahun)
            for n, i in enumerate(daftar, 1)]])
