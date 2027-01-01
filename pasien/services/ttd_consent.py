"""Tanda tangan kanvas consent: validasi PNG, penulisan baris, dan pembacaan untuk cetak.

Dipakai consent operasi (``TandaTanganConsent``), consent penunjang
(``TandaTanganConsentPenunjang``), dan consent tindakan poli (``TandaTanganConsentTindakan``); byte PNG disimpan di baris tabel ber-RLS, bukan di
penyimpanan berkas. Dekode data URL memakai ``professional_cppt.ttd_decode``; di sini
hanya ditambah syarat PNG saja dan batas 200 KB.
"""
import base64

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from pasien.ibs_models import TandaTanganConsent

from .professional_cppt import ttd_decode

UKURAN_MAKS = 200 * 1024
PENANDA_UTAMA = ('PASIEN', 'WALI')
LABEL = {'PASIEN': 'Tanda tangan pasien', 'WALI': 'Tanda tangan wali', 'SAKSI': 'Tanda tangan saksi',
         'DOKTER': 'Tanda tangan dokter'}


def wajib():
    return bool(getattr(settings, 'POLI_CONSENT_TTD_WAJIB', False))


def dekode_png(data_url):
    """``(byte, sha256)`` dari data URL PNG kanvas; JPEG dan di atas 200 KB ditolak."""
    raw, sha = ttd_decode(data_url)
    if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValidationError('Tanda tangan consent harus berupa gambar PNG dari kanvas.')
    if len(raw) > UKURAN_MAKS:
        raise ValidationError('Gambar tanda tangan melebihi batas 200 KB.')
    return raw, sha


def _baris(consent, actor, penanda, raw, sha):
    # Model baris mengikuti jenis consent (operasi atau penunjang).
    return consent.ttd.model(consent=consent, penanda=penanda, gambar=raw, sha256=sha,
                             ukuran=len(raw), dicatat_oleh=actor)


@transaction.atomic
def simpan_ttd(consent, actor, penanda, data_url):
    """Tambah satu tanda tangan; DPJP episode saja. Penanda ganda atau PASIEN bersama WALI ditolak."""
    from .ibs import _boleh_consent
    _boleh_consent(actor, consent.jadwal)
    if penanda not in dict(TandaTanganConsent.PENANDA_CHOICES):
        raise ValidationError({'ttd_penanda': ['Penanda tanda tangan tidak dikenal.']})
    raw, sha = dekode_png(data_url)
    ada = set(consent.ttd.values_list('penanda', flat=True))
    if penanda in ada:
        raise ValidationError({'ttd_penanda': ['Tanda tangan ini sudah tercatat untuk consent tersebut.']})
    if penanda in PENANDA_UTAMA and ada & set(PENANDA_UTAMA):
        raise ValidationError({'ttd_penanda': ['Consent hanya memuat tanda tangan pasien atau wali, tidak keduanya.']})
    baris = _baris(consent, actor, penanda, raw, sha)
    baris.save()
    return baris


def siapkan(data):
    """Validasi tanda tangan dari ``data`` catat_consent; ``({penanda: (byte, sha)}, galat)``.

    Kanvas kosong (string kosong) berarti tidak ada tanda tangan yang dikirim. Tidak menulis
    apa pun: semua gambar divalidasi lebih dulu supaya kegagalan tidak mengubah baris lama.
    """
    galat, hasil = {}, {}
    pasien_wali = (data.get('ttd_pasien_wali') or '').strip()
    saksi = (data.get('ttd_saksi') or '').strip()
    if pasien_wali:
        penanda = data.get('ttd_penanda')
        if penanda not in PENANDA_UTAMA:
            galat['ttd_penanda'] = ['Pilih penanda tangan: pasien atau wali.']
        else:
            try:
                hasil[penanda] = dekode_png(pasien_wali)
            except ValidationError as exc:
                galat['ttd_pasien_wali'] = list(exc.messages)
    if saksi:
        try:
            hasil['SAKSI'] = dekode_png(saksi)
        except ValidationError as exc:
            galat['ttd_saksi'] = list(exc.messages)
    if wajib() and not galat:
        if not pasien_wali:
            galat['ttd_pasien_wali'] = ['Tanda tangan pasien atau wali wajib diisi.']
        if not saksi:
            galat['ttd_saksi'] = ['Tanda tangan saksi wajib diisi.']
    return hasil, galat


def siapkan_dengan_dokter(data):
    """``siapkan`` ditambah kanvas dokter (``ttd_dokter``), untuk consent yang ditandatangani dokter."""
    hasil, galat = siapkan(data)
    dokter = (data.get('ttd_dokter') or '').strip()
    if dokter:
        try:
            hasil['DOKTER'] = dekode_png(dokter)
        except ValidationError as exc:
            galat['ttd_dokter'] = list(exc.messages)
    return hasil, galat


def terapkan(consent, actor, hasil):
    """Tulis tanda tangan hasil ``siapkan`` dalam transaksi pemanggil.

    Mencatat ulang consent mengganti seluruh set tanda tangannya dengan yang dikirim POST ini;
    bila tidak ada yang dikirim, tidak ada tanda tangan yang tersisa.
    """
    consent.ttd.all().delete()
    for penanda, (raw, sha) in hasil.items():
        _baris(consent, actor, penanda, raw, sha).save()


def baca_ttd(consent, penanda):
    """Byte PNG tanda tangan, atau ``None``. Hak lihat ditegakkan oleh view kunjungan pemanggil."""
    baris = consent.ttd.filter(penanda=penanda).first()
    return bytes(baris.gambar) if baris else None


def ttd_cetak(consent):
    """Daftar ``{'label', 'src'}`` (data URL base64) untuk formulir cetak; kosong bila tanpa consent."""
    if consent is None:
        return []
    urutan = {'PASIEN': 0, 'WALI': 0, 'SAKSI': 1, 'DOKTER': 2}
    hasil = []
    for baris in sorted(consent.ttd.all(), key=lambda b: urutan[b.penanda]):
        src = 'data:image/png;base64,' + base64.b64encode(bytes(baris.gambar)).decode()
        hasil.append({'penanda': baris.penanda, 'label': LABEL[baris.penanda], 'src': src})
    return hasil
