"""Tahap 3: benchmarking empat metode dan analisis efisiensi kegiatan.

Benchmark milik indikator dan tahun, bukan milik program, sehingga dipakai bersama oleh semua
program yang menilai indikator itu (R9).
"""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import Http404

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_sunting
from akreditasi.proker_models import BenchmarkIndikator, ProgramKerja
from akreditasi.proker_services.evaluasi import (
    DataEvaluasi, capaian_bulan, indikator_dinilai,
)
from akreditasi.proker_services.kegiatan import total_rab_kegiatan
from akreditasi.proker_services.perubahan import periksa_sidik, repr_log, rincian_perubahan
from akreditasi.risiko_models import IndikatorMutu

#: Kolom yang diisi unit; dipakai juga untuk sidik isi formulir.
KOLOM_ISIAN = ('nilai', 'sumber', 'catatan')
_SEN = Decimal('0.01')
_NILAI_MAKS = Decimal('9999999999.99')
_TAHUN_SAH = range(2000, 2101)


class BenchmarkDitolak(Exception):
    """Benchmark tidak dapat disimpan; pesan siap tampil."""


def benchmark_indikator(indikator, tahun) -> dict:
    """Empat metode untuk satu indikator pada satu tahun. Hanya membaca.

    ``baris`` adalah BenchmarkIndikator tersimpan (None bila belum ada), bahan sidik formulir.
    """
    tersimpan, rs_setara = {}, []
    for baris in BenchmarkIndikator.objects.filter(
            indikator=indikator, tahun=tahun).order_by('label_anonim'):
        if baris.metode == 'RS_SETARA':
            rs_setara.append(baris)
        else:
            tersimpan[baris.metode] = baris

    ini = indikator.agregat_capaian(tahun)['capaian']
    lalu = indikator.agregat_capaian(tahun - 1)['capaian']
    nasional = tersimpan.get('NASIONAL')
    standar = None
    if nasional is not None:
        standar = {'nilai': nasional.nilai, 'sumber': nasional.sumber, 'otomatis': False,
                   'baris': nasional}
    elif indikator.jenis_standar == 'INM':
        standar = {'nilai': indikator.target_nilai, 'sumber': '', 'otomatis': True,
                   'baris': None}
    return {
        'tren_internal': {
            'rerata_ini': ini, 'rerata_lalu': lalu,
            'selisih': None if ini is None or lalu is None else round(ini - lalu, 2),
            'baris': tersimpan.get('INTERNAL'),
        },
        'rs_setara': rs_setara,
        'standar': standar,
        'praktik_terbaik': tersimpan.get('PRAKTIK_TERBAIK'),
    }


def _nilai(indikator, teks):
    """Decimal yang muat di kolom, None bila kosong; selain itu BenchmarkDitolak."""
    teks = '' if teks is None else str(teks).strip()
    if not teks:
        return None
    try:
        angka = Decimal(teks)
    except InvalidOperation:
        angka = None
    if angka is None or not angka.is_finite():
        raise BenchmarkDitolak('Nilai benchmark harus berupa angka.')
    if angka < 0:
        raise BenchmarkDitolak('Nilai benchmark tidak boleh negatif.')
    if indikator.tipe_pengukuran == 'persen' and angka > 100:
        raise BenchmarkDitolak(
            'Nilai benchmark untuk indikator persentase harus antara 0 dan 100.')
    if angka > _NILAI_MAKS:
        raise BenchmarkDitolak('Nilai benchmark terlalu besar; paling besar 9999999999,99.')
    if angka != angka.quantize(_SEN):
        raise BenchmarkDitolak('Nilai benchmark paling banyak dua angka di belakang koma.')
    return angka


def _indikator_milik(program, indikator_id):
    """Indikator yang dinilai program ini; 404 untuk id lain (F7-R4)."""
    for indikator in indikator_dinilai(program):
        if str(indikator.pk) == str(indikator_id):
            return indikator
    raise Http404('Indikator bukan bagian dari program kerja ini.')


def simpan_benchmark(program, indikator_id, tahun, metode, user, *, nilai=None, sumber='',
                     catatan='', label_anonim='', sidik=None):
    """(baris, berubah): buat atau ganti satu benchmark; kirim ulang identik tidak menulis.

    ``sidik`` adalah ``sidik_isi(baris, KOLOM_ISIAN)`` yang dimuat formulir ('' bila barisnya
    belum ada); lihat ``perubahan.periksa_sidik``.
    """
    if metode not in dict(BenchmarkIndikator.METODE_CHOICES):
        raise BenchmarkDitolak('Metode benchmarking tidak dikenal.')
    try:
        tahun = int(tahun)
    except (TypeError, ValueError):
        tahun = None
    if tahun not in _TAHUN_SAH:
        raise BenchmarkDitolak('Tahun tidak sah.')

    with transaction.atomic():
        program = ProgramKerja.objects.select_for_update().get(pk=program.pk)
        if not bisa_sunting(user, program.unit, program.status):
            raise BenchmarkDitolak('Anda tidak berwenang mengubah benchmark program kerja ini.')
        indikator = _indikator_milik(program, indikator_id)
        # Baris dipakai bersama antarprogram, jadi penulisannya diurutkan per indikator.
        IndikatorMutu.objects.select_for_update().get(pk=indikator.pk)

        isi = {'nilai': _nilai(indikator, nilai), 'sumber': (sumber or '').strip(),
               'catatan': (catatan or '').strip()}
        if all(v in (None, '') for v in isi.values()):
            raise BenchmarkDitolak('Isi minimal salah satu: nilai, sumber, atau catatan.')
        kunci = {'indikator': indikator, 'tahun': tahun, 'metode': metode,
                 'label_anonim': (label_anonim or '').strip()}
        obj = BenchmarkIndikator.objects.filter(**kunci).first()
        periksa_sidik(obj, isi, sidik, 'Benchmark')
        dibuat = obj is None
        if dibuat:
            obj = BenchmarkIndikator(**kunci)
        lama = {f: getattr(obj, f) for f in KOLOM_ISIAN}
        for kolom, v in isi.items():
            setattr(obj, kolom, v)
        if not dibuat and lama == isi:
            return obj, False
        try:
            obj.full_clean()
        except ValidationError as galat:
            raise BenchmarkDitolak(' '.join(galat.messages)) from galat
        obj.save()

        sebutan = ' '.join(filter(None, [
            indikator.kode_indikator, str(tahun), obj.get_metode_display(), obj.label_anonim]))
        AuditLog.objects.create(
            user=user, aksi='CREATE' if dibuat else 'UPDATE', model_name='BenchmarkIndikator',
            object_repr=repr_log(sebutan, obj.pk),
            detail=f'Benchmark {sebutan} {"dibuat" if dibuat else "diubah"} dari program '
                   f'{program.nomor}. {rincian_perubahan(obj, lama)}')
    return obj, True


def efisiensi_kegiatan(kegiatan) -> dict:
    """RAB, realisasi, rasionya, dan capaian indikator tertaut sebelum dan sesudah kegiatan.

    "Sebelum" adalah bulan tahun program sebelum jadwal pertama, "sesudah" setelah jadwal
    terakhir. Bulan yang dikunci validasi tidak dihitung, sama seperti lampu evaluasi.
    """
    rab = total_rab_kegiatan(kegiatan)
    realisasi = (kegiatan.pelaksanaan.aggregate(t=Sum('realisasi_biaya'))['t']
                 or Decimal('0')).quantize(_SEN)
    sebelum = sesudah = None
    jadwal = kegiatan.jadwal_bulan
    if kegiatan.program_indikator_id and jadwal:
        indikator = kegiatan.program_indikator.indikator
        tahun = kegiatan.program.tahun
        data = DataEvaluasi([indikator], (tahun,))
        sebelum = capaian_bulan(indikator, tahun, range(1, min(jadwal)), data)[0]
        sesudah = capaian_bulan(indikator, tahun, range(max(jadwal) + 1, 13), data)[0]
    return {
        'rab': rab, 'realisasi': realisasi,
        'rasio': round(float(realisasi / rab), 4) if rab else None,
        'capaian_sebelum': sebelum, 'capaian_sesudah': sesudah,
    }
