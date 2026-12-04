"""Pabrik data bersama untuk tes audit kepatuhan clinical pathway.

Berkas ini tidak berisi tes. Dipakai oleh ``tests_cp_audit_final``,
``tests_cp_audit_inm08``, ``tests_cp_audit_views`` dan ``tests_cp_audit_rekap``.
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User

from accounts.models import UserProfile
from akreditasi.cp_audit_models import (
    AuditJawaban, AuditKepatuhanCP, JalurKlinis, SubKriteria,
)
from akreditasi.risiko_models import IndikatorMutu


def buat_user(username, role=None, superuser=False):
    """User biasa; ``role`` mengisi ``UserProfile.role`` bila diberikan."""
    user = User.objects.create_user(username=username, password='kata-sandi-uji')
    if superuser:
        user.is_superuser = True
        user.save(update_fields=['is_superuser'])
    if role:
        UserProfile.objects.create(user=user, role=role)
    return user


def buat_jalur(kode='CP-UJI', target_los=5, prefix=('E11',), toleransi=Decimal('0'), **extra):
    return JalurKlinis.objects.create(
        kode=kode, nama='Jalur uji %s' % kode, icd10_prefix=list(prefix),
        target_los_hari=target_los, toleransi_biaya_persen=toleransi, **extra)


def buat_sub_kriteria(jalur=None, komponen=('K1', 'K2', 'K3', 'K4')):
    """Satu sub-kriteria generik per komponen: ``<K>.1``. Mengembalikan dict komponen -> objek."""
    hasil = {}
    for urutan, k in enumerate(komponen, start=1):
        hasil[k] = SubKriteria.objects.get_or_create(
            kode='%s.1' % k,
            defaults={'komponen': k, 'jalur': None, 'uraian': 'Butir %s.1' % k,
                      'acuan': 'PMK 30/2022', 'urutan': urutan})[0]
    return hasil


def buat_sampel(jalur, auditor, kode='CPA-UJI-1', masuk=date(2026, 3, 1),
                keluar=date(2026, 3, 4), status_keluar='PULANG',
                biaya=Decimal('1000000'), tarif=Decimal('1000000'), **extra):
    data = {
        'kode_sampel': kode, 'jalur': jalur, 'auditor': auditor,
        'tanggal_masuk': masuk, 'tanggal_keluar': keluar,
        'status_keluar': status_keluar, 'biaya_riil': biaya,
        'tarif_acuan': tarif, 'tanggal_audit': date(2026, 3, 10),
    }
    data.update(extra)
    return AuditKepatuhanCP.objects.create(**data)


def jawab(sampel, penilai, nilai='SESUAI', kategori='', penjelasan='', hanya=None):
    """Isi semua sub-kriteria aktif yang berlaku (generik atau jalur sampel) dengan nilai sama.

    ``hanya``: daftar kode untuk membatasi. Mengembalikan daftar ``AuditJawaban``.
    """
    from django.db.models import Q
    butir = SubKriteria.objects.filter(aktif=True).filter(
        Q(jalur__isnull=True) | Q(jalur=sampel.jalur))
    if hanya is not None:
        butir = butir.filter(kode__in=hanya)
    return [
        AuditJawaban.objects.create(
            sampel=sampel, sub_kriteria=b, penilai=penilai, nilai=nilai,
            kategori_variansi=kategori, penjelasan=penjelasan)
        for b in butir.order_by('urutan', 'kode')
    ]


def jawab_peta(sampel, penilai, peta):
    """``peta``: kode sub-kriteria -> (nilai, kategori) atau (nilai, kategori, penjelasan)."""
    hasil = []
    for kode, isi in peta.items():
        nilai, kategori, *sisa = isi
        hasil.append(AuditJawaban.objects.create(
            sampel=sampel, sub_kriteria=SubKriteria.objects.get(kode=kode),
            penilai=penilai, nilai=nilai, kategori_variansi=kategori,
            penjelasan=sisa[0] if sisa else ''))
    return hasil


def buat_inm08(target=Decimal('80')):
    """Indikator INM-08 kanonik (``inm_induk`` kosong)."""
    return IndikatorMutu.objects.create(
        nama_indikator='Kepatuhan Terhadap Clinical Pathway',
        kode_indikator='INM-08', jenis='INM', dimensi_mutu='EFEKTIF',
        numerator='Jumlah pelayanan PPA sesuai CP',
        denominator='Jumlah seluruh pelayanan PPA pada CP yang diobservasi',
        target_nilai=target)
