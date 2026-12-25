"""Tahap 3: benchmarking empat metode dan analisis efisiensi kegiatan.

Benchmark milik indikator dan tahun, bukan milik program, sehingga dipakai bersama oleh semua
program yang menilai indikator itu (R9).
"""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_sunting
from akreditasi.proker_models import BenchmarkIndikator, PelaksanaanKegiatan, ProgramKerja
from akreditasi.proker_services.evaluasi import (
    DataEvaluasi, capaian_bulan, evaluasi_periode, indikator_dinilai,
)
from akreditasi.proker_services.kegiatan import (
    total_rab_kegiatan, total_rab_per_kegiatan,
)
from akreditasi.proker_services.perubahan import (
    IsiDiubah, nama_pengubah, periksa_sidik, repr_log, rincian_perubahan, sidik_isi,
)
from akreditasi.proker_services.program import perbarui_sumber, tahun_data
from akreditasi.risiko_models import IndikatorMutu

#: Kolom yang diisi unit; dipakai juga untuk sidik isi formulir.
KOLOM_ISIAN = ('nilai', 'sumber', 'catatan')
_SEN = Decimal('0.01')
_NILAI_MAKS = Decimal('9999999999.99')


class BenchmarkDitolak(Exception):
    """Benchmark tidak dapat disimpan atau dihapus; pesan siap tampil."""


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

    data = DataEvaluasi([indikator], (tahun - 1, tahun))
    lalu, ini = (evaluasi_periode(indikator, t, 'tahunan', data=data)['capaian']
                 for t in (tahun - 1, tahun))
    nasional = tersimpan.get('NASIONAL')
    inm = indikator.jenis_standar == 'INM'
    standar = None
    if nasional is not None or inm:
        # Baris nasional tanpa nilai hanya menambah sumber dan catatan pada target INM.
        nilai = None if nasional is None else nasional.nilai
        otomatis = nilai is None and inm
        standar = {'nilai': indikator.target_nilai if otomatis else nilai,
                   'sumber': nasional.sumber if nasional else '',
                   'catatan': nasional.catatan if nasional else '',
                   'otomatis': otomatis, 'baris': nasional}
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


def _program_terkunci(program, user):
    """Baris program terkunci yang boleh disunting ``user``; panggil di dalam transaksi."""
    program = ProgramKerja.objects.select_for_update().get(pk=program.pk)
    if not bisa_sunting(user, program.unit, program.status):
        raise BenchmarkDitolak('Anda tidak berwenang mengubah benchmark program kerja ini.')
    return program


def _periksa_tahun(program, tahun):
    """Program hanya menulis benchmark tahun datanya, agar tahun program lain tidak tersentuh."""
    if str(tahun).strip() != str(tahun_data(program)):
        raise BenchmarkDitolak(
            f'Benchmark program kerja ini hanya untuk tahun data {tahun_data(program)}.')


def _kunci_indikator(program, indikator_id):
    """Indikator program ini, terkunci: baris benchmark dipakai bersama antarprogram."""
    indikator = _indikator_milik(program, indikator_id)
    IndikatorMutu.objects.select_for_update().get(pk=indikator.pk)
    return indikator


def _catat(program, obj, indikator, aksi, sebutan_aksi, user, lama):
    sebutan = ' '.join(filter(None, [
        indikator.kode_indikator, str(obj.tahun), obj.get_metode_display(), obj.label_anonim]))
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name='BenchmarkIndikator',
        object_repr=repr_log(sebutan, obj.pk),
        detail=f'Benchmark {sebutan} {sebutan_aksi} dari program {program.nomor}. '
               f'{rincian_perubahan(obj, lama)}')


def simpan_benchmark(program, indikator_id, tahun, metode, user, *, nilai=None, sumber='',
                     catatan='', label_anonim='', sidik=None, hash_ai=None):
    """(baris, berubah): buat atau ganti satu benchmark; kirim ulang identik tidak menulis.

    ``sidik`` adalah ``sidik_isi(baris, KOLOM_ISIAN)`` yang dimuat formulir ('' bila barisnya
    belum ada); lihat ``perubahan.periksa_sidik``.
    """
    if metode not in dict(BenchmarkIndikator.METODE_CHOICES):
        raise BenchmarkDitolak('Metode benchmarking tidak dikenal.')

    with transaction.atomic():
        program = _program_terkunci(program, user)
        _periksa_tahun(program, tahun)
        tahun = tahun_data(program)
        indikator = _kunci_indikator(program, indikator_id)

        isi = {'nilai': _nilai(indikator, nilai), 'sumber': (sumber or '').strip(),
               'catatan': (catatan or '').strip()}
        for kolom, batas in (('sumber', 1000), ('catatan', 2000)):  # sama dengan maxlength formulir
            if len(isi[kolom]) > batas:
                raise BenchmarkDitolak(f'{kolom.capitalize()} paling banyak {batas} karakter.')
        if all(v in (None, '') for v in isi.values()):
            raise BenchmarkDitolak('Isi minimal salah satu: nilai, sumber, atau catatan.')
        if metode == 'INTERNAL' and isi['nilai'] is not None:
            raise BenchmarkDitolak(
                'Tren internal dihitung dari data; baris ini hanya catatan, kosongkan nilainya.')
        kunci = {'indikator': indikator, 'tahun': tahun, 'metode': metode,
                 'label_anonim': (label_anonim or '').strip()}
        obj = BenchmarkIndikator.objects.filter(**kunci).first()
        # Sidik kosong: formulir tambah, padahal barisnya sudah dibuat orang lain.
        if sidik == '' and obj is not None and any(getattr(obj, f) != v for f, v in isi.items()):
            saran = (' Pakai huruf lain untuk rumah sakit pembanding yang berbeda.'
                     if metode == 'RS_SETARA' else '')
            raise IsiDiubah(
                f'Benchmark ini sudah ditambahkan oleh {nama_pengubah(obj, "CREATE")}. Muat '
                f'ulang untuk melihat isinya.{saran}')
        periksa_sidik(obj, isi, sidik, 'Benchmark')
        dibuat = obj is None
        if dibuat:
            obj = BenchmarkIndikator(**kunci)
        lama = {f: getattr(obj, f) for f in KOLOM_ISIAN}
        perbarui_sumber(obj, 'catatan', isi['catatan'], hash_ai)
        for kolom, v in isi.items():
            setattr(obj, kolom, v)
        if not dibuat and lama == isi:
            return obj, False
        try:
            obj.full_clean()
        except ValidationError as galat:
            raise BenchmarkDitolak(' '.join(galat.messages)) from galat
        obj.save()

        _catat(program, obj, indikator, 'CREATE' if dibuat else 'UPDATE',
               'dibuat' if dibuat else 'diubah', user, lama)
    return obj, True


def hapus_benchmark(program, benchmark, user, sidik=None):
    """Hapus satu benchmark dengan syarat yang sama seperti menyimpannya (F7-R4)."""
    with transaction.atomic():
        program = _program_terkunci(program, user)
        _periksa_tahun(program, benchmark.tahun)
        _kunci_indikator(program, benchmark.indikator_id)
        # Dibaca ulang di bawah kunci indikator: bisa sudah diubah atau dihapus.
        obj = BenchmarkIndikator.objects.select_related('indikator').filter(
            pk=benchmark.pk).first()
        if obj is None:
            raise BenchmarkDitolak('Benchmark ini sudah dihapus; muat ulang halaman.')
        if sidik is not None and sidik != sidik_isi(obj, KOLOM_ISIAN):
            raise IsiDiubah(
                f'Benchmark ini baru saja diubah oleh {nama_pengubah(obj)}. Muat ulang dan '
                'periksa isinya sebelum menghapus.')
        lama = {f: getattr(obj, f) for f in KOLOM_ISIAN}
        obj.nilai, obj.sumber, obj.catatan = None, '', ''
        _catat(program, obj, obj.indikator, 'DELETE', 'dihapus', user, lama)
        obj.delete()


def _efisiensi(kegiatan_list, tahun, rab):
    """Hasil efisiensi tiap kegiatan (urut sama) dengan jumlah kueri tetap.

    ``rab`` {id kegiatan: total}. "Sebelum" adalah bulan tahun program sebelum jadwal pertama,
    "sesudah" setelah jadwal terakhir; keduanya None selama belum ada bulan yang dilakukan.
    Bulan yang dikunci validasi tidak dihitung, sama seperti lampu evaluasi.
    """
    realisasi, dilakukan = {}, {}
    for pk, status, biaya in PelaksanaanKegiatan.objects.filter(
            kegiatan__in=kegiatan_list).values_list('kegiatan_id', 'status', 'realisasi_biaya'):
        realisasi[pk] = realisasi.get(pk, 0) + (biaya or 0)
        dilakukan[pk] = dilakukan.get(pk, 0) + (status == 'DILAKUKAN')
    indikator = {
        k.program_indikator.indikator_id: k.program_indikator.indikator
        for k in kegiatan_list if k.program_indikator_id}
    data = DataEvaluasi(indikator.values(), (tahun,))

    hasil = []
    for k in kegiatan_list:
        anggaran = rab.get(k.pk, Decimal('0')).quantize(_SEN)
        terpakai = Decimal(realisasi.get(k.pk, 0)).quantize(_SEN)
        sebelum = sesudah = None
        if k.program_indikator_id and k.jadwal_bulan and dilakukan.get(k.pk):
            i = k.program_indikator.indikator
            sebelum = capaian_bulan(i, tahun, range(1, min(k.jadwal_bulan)), data)[0]
            sesudah = capaian_bulan(i, tahun, range(max(k.jadwal_bulan) + 1, 13), data)[0]
        hasil.append({
            'rab': anggaran, 'realisasi': terpakai,
            'rasio': round(float(terpakai / anggaran), 4) if anggaran else None,
            'bulan_dilakukan': dilakukan.get(k.pk, 0),
            'capaian_sebelum': sebelum, 'capaian_sesudah': sesudah,
        })
    return hasil


def efisiensi_kegiatan(kegiatan) -> dict:
    """RAB, realisasi, rasionya, dan capaian indikator tertaut satu kegiatan."""
    rab = {kegiatan.pk: total_rab_kegiatan(kegiatan)}
    return _efisiensi([kegiatan], kegiatan.program.tahun, rab)[0]


def efisiensi_program(program) -> list:
    """``[(kegiatan, hasil)]`` semua kegiatan program; hasil seperti ``efisiensi_kegiatan``."""
    kegiatan = list(program.kegiatan.select_related('program_indikator__indikator'))
    hasil = _efisiensi(kegiatan, program.tahun, total_rab_per_kegiatan(program))
    return list(zip(kegiatan, hasil))
