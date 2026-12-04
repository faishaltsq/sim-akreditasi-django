"""Fungsi skor murni untuk audit kepatuhan CP serta variansi LOS dan biaya."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

SESUAI = 'SESUAI'
TIDAK = 'TIDAK'
NA = 'NA'
KATEGORI_VARIANSI = ('PASIEN', 'TENAGA', 'SISTEM', 'ADMIN', 'LAIN')

_DUA_DESIMAL = Decimal('0.01')
_SERATUS = Decimal('100')


@dataclass(frozen=True)
class Butir:
    nilai: str
    kategori: str = ''
    dijelaskan: bool = False

    def __post_init__(self):
        if self.nilai not in (SESUAI, TIDAK, NA):
            raise ValueError(f'Nilai butir tidak dikenal: {self.nilai}')
        if self.nilai == TIDAK and not self.kategori:
            raise ValueError('Butir Tidak wajib berkategori variansi.')
        if self.kategori and self.kategori not in KATEGORI_VARIANSI:
            raise ValueError(
                f'Kategori variansi tidak dikenal: {self.kategori}'
            )


def _bulat_dua(nilai: Decimal) -> Decimal:
    return nilai.quantize(_DUA_DESIMAL, rounding=ROUND_HALF_UP)


def efektif(b: Butir) -> str:
    """Nilai butir setelah aturan eksklusi penyebut."""
    if b.nilai == NA or (b.nilai == TIDAK and b.kategori == 'PASIEN'):
        return NA
    return b.nilai


def hitung_kepatuhan(butir: list[Butir]) -> tuple[int, int]:
    """Kembalikan jumlah sesuai dan jumlah butir berlaku."""
    nilai = [efektif(b) for b in butir]
    sesuai = sum(1 for n in nilai if n == SESUAI)
    berlaku = sum(1 for n in nilai if n in (SESUAI, TIDAK))
    return sesuai, berlaku


def hitung_pengisian(butir: list[Butir]) -> tuple[int, int]:
    """Kembalikan jumlah pengisian sesuai dan jumlah butir berlaku."""
    sesuai, berlaku = hitung_kepatuhan(butir)
    dijelaskan = sum(
        1 for b in butir if efektif(b) == TIDAK and b.dijelaskan
    )
    return sesuai + dijelaskan, berlaku


def persen(pembilang: int, penyebut: int) -> Decimal | None:
    """Persen dua desimal, None bila penyebut nol."""
    if penyebut == 0:
        return None
    return _bulat_dua(
        Decimal(pembilang) / Decimal(penyebut) * _SERATUS
    )


def ringkas_kasus(butir: list[Butir]) -> dict:
    """Ringkasan kepatuhan dan pengisian satu kasus."""
    sesuai, berlaku = hitung_kepatuhan(butir)
    sesuai_pengisian, _ = hitung_pengisian(butir)
    return {
        'sesuai': sesuai,
        'berlaku': berlaku,
        'persen_kepatuhan': persen(sesuai, berlaku),
        'sesuai_pengisian': sesuai_pengisian,
        'persen_pengisian': persen(sesuai_pengisian, berlaku),
        'penuh': berlaku > 0 and sesuai == berlaku,
    }


def hitung_los(masuk: date, keluar: date) -> int:
    """Selisih hari kalender, minimal satu hari."""
    if keluar < masuk:
        raise ValueError(
            'Tanggal keluar tidak boleh lebih awal dari tanggal masuk.'
        )
    return max((keluar - masuk).days, 1)


def nilai_los(los: int, target: int) -> str:
    return SESUAI if los <= target else TIDAK


def arah_variansi(nilai: Decimal | int, acuan: Decimal | int) -> str:
    """Nilai lebih rendah dari acuan dianggap variansi positif."""
    nilai_d = Decimal(nilai)
    acuan_d = Decimal(acuan)
    if nilai_d < acuan_d:
        return 'POSITIF'
    if nilai_d > acuan_d:
        return 'NEGATIF'
    return 'NETRAL'


def variansi_biaya_persen(biaya: Decimal, tarif: Decimal) -> Decimal:
    """Variansi biaya terhadap tarif acuan dalam persen."""
    if tarif is None or tarif == '':
        raise ValueError('Tarif acuan belum diisi.')
    tarif_d = Decimal(tarif)
    if tarif_d <= 0:
        raise ValueError('Tarif acuan belum diisi.')
    return _bulat_dua(
        (Decimal(biaya) - tarif_d) / tarif_d * _SERATUS
    )


def nilai_biaya(
    biaya: Decimal,
    tarif: Decimal,
    toleransi: Decimal = Decimal('0'),
) -> str:
    variansi_biaya_persen(biaya, tarif)  # memvalidasi tarif
    # Bandingkan tanpa pembulatan: selisih Rp1 pada tarif besar tetap melewati batas 0%.
    mentah = (Decimal(biaya) - Decimal(tarif)) / Decimal(tarif) * _SERATUS
    return SESUAI if mentah <= Decimal(toleransi) else TIDAK


def besar_sampel(
    populasi: int, galat: Decimal = Decimal('0.05')
) -> int:
    """Besar sampel minimal dengan rumus Slovin, dibulatkan ke atas."""
    if populasi <= 0:
        return 0
    if populasi <= 30:
        return populasi
    n = Decimal(populasi)
    g = Decimal(galat)
    return int(
        (n / (Decimal('1') + n * g * g)).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def kappa_cohen(a: list[str], b: list[str]) -> Decimal | None:
    """Kappa Cohen dua penilai, None bila tidak dapat dihitung."""
    if len(a) != len(b) or not a:
        return None
    jumlah = len(a)
    sepakat = sum(1 for x, y in zip(a, b) if x == y)
    po = Decimal(sepakat) / Decimal(jumlah)
    pe = Decimal('0')
    for kategori in set(a) | set(b):
        pa = Decimal(a.count(kategori)) / Decimal(jumlah)
        pb = Decimal(b.count(kategori)) / Decimal(jumlah)
        pe += pa * pb
    if pe == 1:
        return None
    return _bulat_dua((po - pe) / (Decimal('1') - pe))


def interpretasi_kappa(k: Decimal | None) -> str:
    """Pita interpretasi Landis dan Koch."""
    if k is None:
        return 'Belum dapat dihitung'
    if k <= Decimal('0.20'):
        return 'Sangat rendah'
    if k <= Decimal('0.40'):
        return 'Cukup'
    if k <= Decimal('0.60'):
        return 'Sedang'
    if k <= Decimal('0.80'):
        return 'Kuat'
    return 'Hampir sempurna'
