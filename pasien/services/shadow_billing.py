"""Pencarian paket INA-CBG dari diagnosis ICD-10 dan tindakan ICD-9 (estimasi bayangan)."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum
from django.utils import timezone

from pasien.casemix_models import AturanPemetaanCbg, PaketInaCbg, normalisasi_kode  # noqa: F401


def cari_paket(icd10: str, icd9_daftar: list[str], pada: date) -> PaketInaCbg | None:
    """Paket dari aturan yang cocok: awalan total terpanjang, lalu prioritas terkecil, lalu paket
    ``berlaku_dari`` terbaru (versi tarif baru menang atas yang lama), lalu pk terkecil.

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
        kunci = (-(len(a.icd10_awalan) + len(a.icd9_awalan)), a.prioritas,
                 -a.paket.berlaku_dari.toordinal(), a.pk)
        if kunci_terbaik is None or kunci < kunci_terbaik:
            terbaik, kunci_terbaik = a, kunci
    return terbaik.paket if terbaik else None


LABEL_ESTIMASI = 'Estimasi, bukan hasil grouper E-Klaim'
CATATAN_PAKET_KOSONG = 'Tarif paket belum diimpor'
CATATAN_TANPA_DIAGNOSIS = 'Diagnosis utama belum diisi'
CATATAN_TANPA_KODE = 'Kode ICD-10 diagnosis utama belum diisi'
CATATAN_TANPA_ATURAN = 'Belum ada aturan pemetaan yang cocok'


def _total_tagihan(visit) -> Decimal:
    """Jumlah kuantitas x harga satuan seluruh BillingItem yang tidak void (satu agregat)."""
    total = visit.billing.filter(is_void=False).aggregate(
        total=Sum(ExpressionWrapper(F('kuantitas') * F('harga_satuan'),
                                    output_field=DecimalField(max_digits=22, decimal_places=4))),
    )['total']
    return (total or Decimal('0')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def estimasi_kunjungan(visit) -> dict:
    """Estimasi tarif paket INA-CBG dibanding tagihan RS. Hanya dihitung, tidak pernah disimpan."""
    hasil = {'tersedia': False, 'paket': None, 'tarif_cbg': None, 'total_rs': _total_tagihan(visit),
             'selisih': None, 'label': LABEL_ESTIMASI, 'catatan': ''}
    if not PaketInaCbg.objects.exists():
        hasil['catatan'] = CATATAN_PAKET_KOSONG
        return hasil
    diagnosis = (visit.diagnoses.filter(active=True, ranah='MEDIS', is_primary=True)
                 .select_related('icd10').order_by('pk').first())
    if diagnosis is None:
        hasil['catatan'] = CATATAN_TANPA_DIAGNOSIS
        return hasil
    icd10 = diagnosis.icd10.kode if diagnosis.icd10_id else diagnosis.kode
    if not normalisasi_kode(icd10):
        hasil['catatan'] = CATATAN_TANPA_KODE
        return hasil
    icd9 = [t.icd9.kode for t in visit.tindakan_bedah_poli.filter(icd9__isnull=False).select_related('icd9')]
    paket = cari_paket(icd10, icd9, timezone.localdate(visit.tanggal_masuk))
    if paket is None:
        hasil['catatan'] = CATATAN_TANPA_ATURAN
        return hasil
    hasil.update(tersedia=True, paket=paket, tarif_cbg=paket.tarif, selisih=paket.tarif - hasil['total_rs'])
    return hasil
