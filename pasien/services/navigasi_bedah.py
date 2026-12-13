"""Penanda tautan sidebar untuk tiga layar Poli Bedah v2.3 (pengingat kontrol, tiket IBS, daftar IBS).

Predikat sama dengan yang dipakai view masing-masing. Galat apa pun menutup semua tautan
(gagal tertutup) supaya sidebar tidak pernah menghasilkan 500.
"""
import logging

logger = logging.getLogger(__name__)

TERTUTUP = {'pengingat': False, 'tiket': False, 'daftar': False}


def akses_navigasi(user):
    try:
        from pasien import kontrol_views
        from pasien.services import ibs_tiket
        return {
            'pengingat': bool(kontrol_views.boleh_pengingat(user)),
            'tiket': any(ibs_tiket.boleh_melihat(user, j) for j in ibs_tiket.JENIS),
            'daftar': bool(ibs_tiket.boleh_daftar_ibs(user)),
        }
    except Exception:
        logger.warning('Penanda navigasi Bedah gagal dihitung; tautan disembunyikan', exc_info=True)
        return dict(TERTUTUP)
