"""Pembuatan program kerja dan tampilan warisan dari program induk."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from akreditasi.models import AuditLog
from akreditasi.proker_models import JENIS_PER_JENJANG, ProgramKerja
from akreditasi.proker_services.penomoran import nomor_berikut


def _ganda(jenis, unit, tahun):
    ada = ProgramKerja.objects.filter(jenis=jenis, unit=unit, tahun=tahun).first()
    return ValidationError(
        'Program kerja untuk unit dan tahun ini sudah ada.', code='ganda',
        params={'pk': ada.pk if ada else None})


def buat_program(unit, tahun, user):
    """Buat program kerja DRAF untuk unit; jenis dari jenjang, induk dari induk_proker."""
    if unit.jenjang_proker is None:
        raise ValueError('Unit belum berjenjang perencanaan')
    jenis = JENIS_PER_JENJANG[unit.jenjang_proker]
    if ProgramKerja.objects.filter(jenis=jenis, unit=unit, tahun=tahun).exists():
        raise _ganda(jenis, unit, tahun)
    induk = None
    if unit.induk_proker_id:
        induk = ProgramKerja.objects.filter(unit_id=unit.induk_proker_id, tahun=tahun).first()
    try:
        with transaction.atomic():
            program = ProgramKerja.objects.create(
                jenis=jenis, unit=unit, tahun=tahun, nomor=nomor_berikut(jenis, unit, tahun),
                induk=induk, dibuat_oleh=user)
    except IntegrityError:
        raise _ganda(jenis, unit, tahun)
    AuditLog.objects.create(
        user=user, aksi='CREATE', model_name='ProgramKerja', object_repr=program.nomor,
        detail=f'Program kerja {program.get_jenis_display()} {unit.code} tahun {tahun}.')
    return program


def _ambil(pk):
    """Baca program dari DB (bukan salinan di memori) agar warisan selalu terbaru."""
    if pk is None:
        return None
    return ProgramKerja.objects.select_related('unit').filter(pk=pk).first()


def warisan(program):
    """Tampilan baca-saja warisan dari rantai program induk (L3 -> L2 -> L1)."""
    tujuan, regulasi, terlihat = [], [], set()
    ids_regulasi = set()
    induk = _ambil(program.induk_id)
    while induk is not None and induk.pk not in terlihat:
        terlihat.add(induk.pk)
        if induk.tujuan_umum.strip():
            tujuan.append({'unit': induk.unit, 'teks': induk.tujuan_umum})
        for berkas in induk.regulasi_acuan.all():
            if berkas.pk not in ids_regulasi:
                ids_regulasi.add(berkas.pk)
                regulasi.append(berkas)
        induk = _ambil(induk.induk_id)
    return {
        'tujuan_umum': tujuan,
        'regulasi': regulasi,
        'ep_terkait': set(),
        'ringkasan_uang': {},
    }
