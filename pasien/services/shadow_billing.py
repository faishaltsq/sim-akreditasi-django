"""Pencarian paket INA-CBG dari diagnosis ICD-10 dan tindakan ICD-9 (estimasi bayangan)."""
from datetime import date

from django.db.models import Q

from pasien.casemix_models import AturanPemetaanCbg, PaketInaCbg


def normalisasi_kode(kode) -> str:
    """Huruf besar, tanpa spasi dan titik: ``k35.8`` menjadi ``K358``."""
    return ''.join(str(kode or '').split()).replace('.', '').upper()


def cari_paket(icd10: str, icd9_daftar: list[str], pada: date) -> PaketInaCbg | None:
    """Paket dari aturan yang cocok dengan awalan total terpanjang, lalu prioritas, lalu pk terkecil.

    Aturan cocok bila ICD-10 diawali ``icd10_awalan`` dan (``icd9_awalan`` kosong atau salah
    satu ICD-9 diawali ``icd9_awalan``). Hanya paket yang berlaku pada ``pada`` dipakai.
    """
    icd10 = normalisasi_kode(icd10)
    if not icd10:
        return None
    icd9 = [k for k in (normalisasi_kode(x) for x in (icd9_daftar or [])) if k]
    awalan = [icd10[:n] for n in range(1, len(icd10) + 1)]
    aturan = (
        AturanPemetaanCbg.objects.filter(icd10_awalan__in=awalan, paket__berlaku_dari__lte=pada)
        .filter(Q(paket__berlaku_sampai__isnull=True) | Q(paket__berlaku_sampai__gte=pada))
        .select_related('paket')
    )
    terbaik = None
    kunci_terbaik = None
    for a in aturan:
        if a.icd9_awalan and not any(k.startswith(a.icd9_awalan) for k in icd9):
            continue
        kunci = (-(len(a.icd10_awalan) + len(a.icd9_awalan)), a.prioritas, a.pk)
        if kunci_terbaik is None or kunci < kunci_terbaik:
            terbaik, kunci_terbaik = a, kunci
    return terbaik.paket if terbaik else None
