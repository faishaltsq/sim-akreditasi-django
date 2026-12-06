"""Validasi penanda anatomi — satu aturan untuk jalur IGD dan rawat jalan.

Penanda disimpan sebagai daftar dict ``{'side','x','y','label','kind'}``:
``side`` FRONT/BACK, ``kind`` LUKA/NYERI/LAINNYA, ``label`` 1–200 karakter, dan
``x``/``y`` koordinat ternormalisasi 0–1 pada gambar anatomi. Maksimal 100
penanda per daftar.

Aturan ini sudah dipakai form IGD sejak sebelum F3 (``StepForm.clean``). Modul
ini memindahkannya ke satu tempat **tanpa mengubah satu pun batas atau pesan
galat**, supaya jalur rawat jalan jantung (F3.6) memakai validasi yang sama
persis dan tidak lahir tabel aturan kedua.

Modul ini tidak mengimpor Django atau model apa pun.
"""
import math

#: Batas jumlah penanda per episode.
MAX_MARKERS = 100
#: Batas panjang label penanda.
MAX_LABEL = 200
SIDES = ('FRONT', 'BACK')
KINDS = ('LUKA', 'NYERI', 'LAINNYA')
REQUIRED_KEYS = frozenset({'side', 'x', 'y', 'label', 'kind'})

ERROR_TOO_MANY = 'Maksimal 100 penanda dalam daftar.'
ERROR_INVALID = 'Koordinat/label penanda tidak valid.'

def _valid_marker(marker, sides, kinds):
    if not isinstance(marker, dict) or set(marker) != REQUIRED_KEYS:
        return False
    if marker.get('side') not in sides or marker.get('kind') not in kinds:
        return False
    label = marker.get('label')
    if not isinstance(label, str) or not 0 < len(label) <= MAX_LABEL:
        return False
    return all(
        type(marker.get(key)) in (int, float)
        and math.isfinite(marker[key])
        and 0 <= marker[key] <= 1
        for key in ('x', 'y')
    )

#: Sisi diagram kardiologi (S6-L1-05/S6-L2-03). Penanda lama ``FRONT``/``BACK``
#: tetap diterima supaya draft v1 tidak gagal validasi saat disimpan ulang.
KARDIO_SIDES = ('JANTUNG', 'EKSTREMITAS')
KARDIO_KINDS = ('IKTUS', 'MURMUR', 'EDEMA', 'PULSASI_LEMAH', 'ISKEMIA', 'LAINNYA')
POLI_SIDES = KARDIO_SIDES + SIDES
POLI_KINDS = KARDIO_KINDS + KINDS

#: Diagram tubuh utuh Poli Bedah (dokumen v2.3, Langkah 6): sisi depan/belakang
#: yang sama dengan jalur IGD, jenis penanda khas bedah. Sengaja TIDAK masuk
#: ``POLI_KINDS``: Jantung tidak boleh menerima jenis bedah dan sebaliknya.
BEDAH_SIDES = SIDES
BEDAH_KINDS = ('LESI', 'BENJOLAN', 'LUKA', 'SITE_MARKING', 'LAINNYA')
BEDAH_KIND_LABELS = {
    'LESI': 'Lesi', 'BENJOLAN': 'Benjolan', 'LUKA': 'Luka',
    'SITE_MARKING': 'Site marking', 'LAINNYA': 'Lainnya',
}
BEDAH_SIDE_LABELS = {'FRONT': 'Tubuh depan', 'BACK': 'Tubuh belakang'}

#: Label tampilan setiap kode; kode mentah tidak pernah dibaca pengguna.
KIND_LABELS = {
    'IKTUS': 'Iktus kordis', 'MURMUR': 'Murmur', 'EDEMA': 'Edema',
    'PULSASI_LEMAH': 'Pulsasi lemah', 'ISKEMIA': 'Iskemia', 'LAINNYA': 'Lainnya',
    'LUKA': 'Luka', 'NYERI': 'Nyeri',
    'LESI': 'Lesi', 'BENJOLAN': 'Benjolan', 'SITE_MARKING': 'Site marking',
}
SIDE_LABELS = {
    'JANTUNG': 'Jantung', 'EKSTREMITAS': 'Ekstremitas',
    'FRONT': 'Tubuh depan (diagram tubuh lama)',
    'BACK': 'Tubuh belakang (diagram tubuh lama)',
}


def validate_markers(value, sides=SIDES, kinds=KINDS):
    """``(cleaned, error)`` untuk satu daftar penanda; ``error`` atau ``None``.

    ``None`` berarti tidak ada penanda (menjadi daftar kosong). Pesan galatnya
    sama dengan yang selama ini dipakai form IGD. ``sides``/``kinds`` dapat
    dipersempit per jalur layanan: IGD memakai default (tubuh depan/belakang),
    POLI-JANTUNG memakai ``POLI_SIDES``/``POLI_KINDS`` yang menerima keduanya.
    """
    if value is None:
        return [], None
    if not isinstance(value, list) or len(value) > MAX_MARKERS:
        return None, ERROR_TOO_MANY
    for marker in value:
        if not _valid_marker(marker, sides, kinds):
            return None, ERROR_INVALID
    return value, None
