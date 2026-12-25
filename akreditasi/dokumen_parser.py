"""Ekstraksi metadata dokumen Pusat Dokumen RS (nomor surat & masa berlaku).

Pembacaan berbasis aturan (nama berkas dan teks halaman pertama PDF).
Hasilnya hanya usulan: pemanggil wajib menampilkannya sebagai "perlu dikonfirmasi".
Kontrak utama: baca_metadata() dan teks_halaman_pertama_pdf() TIDAK PERNAH melempar.
teks_pdf() (usulan masalah dari dokumen) hanya melempar PdfDitolak berpesan.
"""

from __future__ import annotations

import calendar
import datetime
import io
import re
import threading

__all__ = [
    "PANJANG_MAKS_NOMOR", "PdfDitolak", "baca_metadata", "teks_halaman_pertama_pdf", "teks_pdf",
]

# Sama dengan max_length kolom EvidenceFile.nomor_dokumen.
PANJANG_MAKS_NOMOR = 100

_KOSONG = {"nomor": None, "berlaku_sampai": None, "sumber": None}

# --------------------------------------------------------------------------
# Kosakata
# --------------------------------------------------------------------------

_BULAN = {
    "januari": 1, "jan": 1,
    "februari": 2, "feb": 2, "pebruari": 2, "peb": 2,
    "maret": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5,
    "juni": 6, "jun": 6,
    "juli": 7, "jul": 7,
    "agustus": 8, "agust": 8, "agt": 8, "agu": 8, "ags": 8,
    "september": 9, "sept": 9, "sep": 9,
    "oktober": 10, "okt": 10,
    "november": 11, "nov": 11,
    "desember": 12, "des": 12,
}

# Alternatif terpanjang lebih dulu supaya "Desember" tidak dipotong jadi "Des".
_ALT_BULAN = "|".join(sorted(_BULAN, key=len, reverse=True))

_ROMAN = frozenset(
    {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"}
)

# --------------------------------------------------------------------------
# Utilitas input
# --------------------------------------------------------------------------


def _ke_teks(nilai) -> str:
    """Normalisasi input apa pun menjadi str. Tidak pernah melempar."""
    if isinstance(nilai, str):
        return nilai
    if isinstance(nilai, (bytes, bytearray)):
        try:
            return bytes(nilai).decode("utf-8", "ignore")
        except Exception:
            return ""
    return ""


# --------------------------------------------------------------------------
# Nomor dokumen
# --------------------------------------------------------------------------

# Kandidat: rangkaian segmen dipisah "/" minimal dua segmen.
_KANDIDAT_NOMOR = re.compile(
    r"(?<![0-9A-Za-z])[0-9A-Za-z][0-9A-Za-z.\-]*(?:/[0-9A-Za-z.\-]+)+"
)

# Varian nama berkas: sistem operasi tidak mengizinkan "/" di nama berkas,
# jadi segmen sering dipisah garis bawah ("SK 012_DIR_XII_2026 Penetapan.pdf").
# Aturan polanya sama, hanya pemisahnya "_".
_KANDIDAT_NOMOR_GARIS_BAWAH = re.compile(
    r"(?<![0-9A-Za-z_])[0-9A-Za-z][0-9A-Za-z.\-]*(?:_[0-9A-Za-z.\-]+)+"
)

_RE_LABEL = re.compile(r"(?:nomor|\bno)\s*[.:]{0,2}\s*$", re.IGNORECASE)

_RE_EKSTENSI = re.compile(r"\.[A-Za-z0-9]{1,5}$")

_RE_TAHUN = re.compile(r"(?:19|20)\d{2}")


def _validasi_segmen(segmen):
    """Validasi daftar segmen nomor.

    Kembalikan daftar segmen ternormalisasi (segmen pertama sudah dipangkas
    bila perlu) atau None bila tidak memenuhi pola nomor dokumen.
    """
    if len(segmen) < 3:
        return None

    for i in range(0, len(segmen) - 2):
        calon = segmen[i]
        if not calon:
            continue
        if not calon[0].isdigit():
            # Hanya segmen pertama yang boleh dipangkas ("SK.012" -> "012").
            if i != 0:
                continue
            m = re.search(r"\d", calon)
            if m is None:
                continue
            calon = calon[m.start():]

        sisa = segmen[i + 1:]
        if not sisa:
            continue
        if _RE_TAHUN.fullmatch(sisa[-1]) is None:
            continue
        tengah = sisa[:-1]
        if not tengah:
            continue
        if not any(s.upper() in _ROMAN for s in tengah):
            continue
        return [calon] + sisa

    return None


def _validasi_nomor(kandidat: str, pemisah: str = "/"):
    """Kembalikan nomor valid dengan pemisah "/" atau None.

    `pemisah` menentukan cara kandidat dipecah; hasil selalu dinormalkan
    memakai "/" agar bentuknya seragam.
    """
    kandidat = kandidat.strip().strip(".,;:")
    kandidat = re.sub(r"[.\-]+$", "", kandidat)
    segmen = _validasi_segmen(kandidat.split(pemisah))
    if segmen is None:
        return None
    nomor = "/".join(segmen)
    if len(nomor) > PANJANG_MAKS_NOMOR:
        return None
    return nomor


def _kandidat_dalam(teks: str):
    """Daftar (nomor, start, end) untuk semua nomor valid dalam teks."""
    hasil = []
    if not teks:
        return hasil
    for m in _KANDIDAT_NOMOR.finditer(teks):
        nomor = _validasi_nomor(m.group(0))
        if nomor is not None:
            hasil.append((nomor, m.start(), m.end()))
    return hasil


def _didahului_label(teks: str, posisi: int) -> bool:
    jendela = teks[max(0, posisi - 40):posisi]
    return _RE_LABEL.search(jendela) is not None


def _nomor_dari_nama(nama_berkas: str):
    if not nama_berkas:
        return None

    # nama_berkas berasal dari UploadedFile.name Django: sudah tanpa direktori,
    # jadi JANGAN dipotong seperti path. Cukup buang ekstensi terakhir.
    dasar = _RE_EKSTENSI.sub("", nama_berkas)

    for nomor, _start, _end in _kandidat_dalam(dasar):
        return nomor

    # Bentuk garis bawah: "SK 012_DIR_XII_2026 Penetapan" -> "012/DIR/XII/2026".
    if "_" in dasar:
        for m in _KANDIDAT_NOMOR_GARIS_BAWAH.finditer(dasar):
            nomor = _validasi_nomor(m.group(0), "_")
            if nomor is not None:
                return nomor

    return None


def _nomor_dari_isi(teks: str):
    kandidat = _kandidat_dalam(teks)
    if not kandidat:
        return None
    for nomor, start, _end in kandidat:
        if _didahului_label(teks, start):
            return nomor
    return kandidat[0][0]


# --------------------------------------------------------------------------
# Tanggal
# --------------------------------------------------------------------------

_RE_ISO = r"(?P<y_iso>\d{4})-(?P<m_iso>\d{1,2})-(?P<d_iso>\d{1,2})"
_RE_DMY = (
    r"(?P<d_dmy>\d{1,2})\s*[-/]\s*(?P<m_dmy>\d{1,2})\s*[-/]\s*(?P<y_dmy>\d{4})"
)
_RE_TXT = (
    r"(?P<d_txt>\d{1,2})\s+(?P<nama_bulan>"
    + _ALT_BULAN
    + r")\.?\s*,?\s*(?P<y_txt>\d{4})"
)
_RE_TANGGAL = "(?:" + _RE_ISO + "|" + _RE_DMY + "|" + _RE_TXT + ")"


def _tanggal_dari_match(m):
    """Bangun datetime.date dari match; None bila tidak valid/tidak lengkap."""
    gd = m.groupdict()
    try:
        if gd.get("y_iso"):
            return datetime.date(
                int(gd["y_iso"]), int(gd["m_iso"]), int(gd["d_iso"])
            )
        if gd.get("y_dmy"):
            return datetime.date(
                int(gd["y_dmy"]), int(gd["m_dmy"]), int(gd["d_dmy"])
            )
        if gd.get("y_txt"):
            nama = (gd["nama_bulan"] or "").strip().rstrip(".").lower()
            bulan = _BULAN.get(nama)
            if bulan is None:
                return None
            return datetime.date(int(gd["y_txt"]), bulan, int(gd["d_txt"]))
    except (TypeError, ValueError, KeyError):
        return None
    return None


# Frasa eksplisit "berlaku sampai ..." (a)
_RE_FRASA_BERLAKU = (
    r"(?:masa\s+berlaku\s+sampai"
    r"|berlaku\s+sampai"
    r"|berlaku\s+hingga"
    r"|masa\s+berlaku\s+s\s*[./]\s*d\.?"
    r"|berlaku\s+s\s*[./]\s*d\.?)"
)

_RE_BERLAKU_EKSPLISIT = re.compile(
    _RE_FRASA_BERLAKU
    + r"\s*:?\s*(?:sampai\s+)?(?:dengan\s+)?(?:tanggal\s+)?"
    + _RE_TANGGAL,
    re.IGNORECASE,
)

# Durasi "masa berlaku: N tahun" / "berlaku selama N tahun" (b)
_RE_DURASI = re.compile(
    r"(?:masa\s+berlaku\s*:?\s*|berlaku\s+selama\s+)(\d{1,2})\s*tahun",
    re.IGNORECASE,
)

# Tanggal penetapan
_RE_PENETAPAN_TANGGAL = re.compile(
    r"tanggal\s+ditetapkan\s*:?\s*" + _RE_TANGGAL, re.IGNORECASE
)
_RE_PENETAPAN_DI = re.compile(
    r"ditetapkan\b[\s\S]{0,200}?tanggal\s*:?\s*" + _RE_TANGGAL, re.IGNORECASE
)


def _cari_berlaku_eksplisit(teks: str):
    for m in _RE_BERLAKU_EKSPLISIT.finditer(teks):
        tanggal = _tanggal_dari_match(m)
        if tanggal is not None:
            return tanggal
    return None


def _tambah_tahun(tanggal, jumlah: int):
    tahun = tanggal.year + jumlah
    hari = tanggal.day
    if tanggal.month == 2 and hari == 29 and not calendar.isleap(tahun):
        hari = 28
    try:
        return datetime.date(tahun, tanggal.month, hari)
    except ValueError:
        return None


def _cari_berlaku_durasi(teks: str):
    m = _RE_DURASI.search(teks)
    if m is None:
        return None
    try:
        n = int(m.group(1))
    except (TypeError, ValueError):
        return None
    if not (1 <= n <= 10):
        return None

    for pola in (_RE_PENETAPAN_TANGGAL, _RE_PENETAPAN_DI):
        for mp in pola.finditer(teks):
            tanggal = _tanggal_dari_match(mp)
            if tanggal is not None:
                return _tambah_tahun(tanggal, n)
    return None


def _cari_berlaku_sampai(teks: str):
    tanggal = _cari_berlaku_eksplisit(teks)
    if tanggal is not None:
        return tanggal
    return _cari_berlaku_durasi(teks)


# --------------------------------------------------------------------------
# API publik
# --------------------------------------------------------------------------


def baca_metadata(nama_berkas, teks_halaman_pertama) -> dict:
    """{'nomor': str|None, 'berlaku_sampai': date|None, 'sumber': 'nama'|'isi'|None}."""
    try:
        nama = _ke_teks(nama_berkas)
        teks = _ke_teks(teks_halaman_pertama)

        nomor = _nomor_dari_nama(nama)
        sumber = None
        if nomor is not None:
            sumber = "nama"
        else:
            nomor = _nomor_dari_isi(teks)
            if nomor is not None:
                sumber = "isi"

        berlaku = _cari_berlaku_sampai(teks)

        if sumber is None and berlaku is not None:
            sumber = "isi"

        return {"nomor": nomor, "berlaku_sampai": berlaku, "sumber": sumber}
    except Exception:
        return dict(_KOSONG)


# --------------------------------------------------------------------------
# Teks halaman pertama PDF
# --------------------------------------------------------------------------


def teks_halaman_pertama_pdf(berkas) -> str:
    """Teks halaman pertama PDF ('' bila gagal). Tidak pernah melempar.

    `berkas` boleh bytes atau objek berkas (UploadedFile, BytesIO). Posisi baca
    objek berkas dikembalikan ke awal agar dapat disimpan sesudahnya.
    """
    import io

    asal = None
    try:
        if isinstance(berkas, (bytes, bytearray)):
            data = bytes(berkas)
        elif hasattr(berkas, "read"):
            asal = berkas
            try:
                asal.seek(0)
            except Exception:
                pass
            data = asal.read()
        else:
            return ""
        if not isinstance(data, (bytes, bytearray)) or not data:
            return ""
        if not bytes(data[:1024]).lstrip().startswith(b"%PDF"):
            return ""
        import pdfplumber

        with pdfplumber.open(io.BytesIO(bytes(data))) as pdf:
            if not pdf.pages:
                return ""
            return pdf.pages[0].extract_text() or ""
    except Exception:
        return ""
    finally:
        if asal is not None:
            try:
                asal.seek(0)
            except Exception:
                pass


# --------------------------------------------------------------------------
# Teks beberapa halaman dari berkas yang tidak dipercaya
# --------------------------------------------------------------------------

#: Membaca berhenti sesudah teksnya melewati angka ini; pemanggil memotongnya.
BATAS_HURUF_PDF = 12000
#: Detik. Bersama tenggat layanan AI (45) harus di bawah batas fungsi 60 detik.
BATAS_WAKTU_PDF = 8
#: Byte hasil urai satu aliran. pdfplumber (pdfminer) mengurai tanpa batas, sehingga berkas kecil
#: bisa menghabiskan memori; karena itu di sini dipakai pypdf, yang membatasinya.
_BATAS_URAI = 5_000_000


class PdfDitolak(ValueError):
    """PDF tidak dibaca; pesannya untuk ditampilkan kepada pengguna."""


def _teks_halaman(halaman) -> str:
    return halaman.extract_text() or ""


def _baca_pdf(data: bytes, maks_halaman: int, henti: threading.Event) -> str:
    import pypdf

    batas = {nama: _BATAS_URAI for nama in (
        "zlib_maximum_output_length", "lzw_maximum_output_length",
        "run_length_maximum_output_length", "array_based_stream_maximum_output_length",
        "brotli_maximum_output_length", "jbig2_maximum_output_length")}
    # Berlaku hanya untuk thread ini (ContextVar).
    with pypdf.apply_configuration(
            stream_decoding_work_maximum_length=4 * _BATAS_URAI,
            xform_maximum_invocations_per_extraction=200, **batas):
        pdf = pypdf.PdfReader(io.BytesIO(data))
        if pdf.is_encrypted:
            raise PdfDitolak("PDF dilindungi sandi. Unggah salinan tanpa sandi.")
        if len(pdf.pages) > maks_halaman:
            raise PdfDitolak(f"PDF lebih dari {maks_halaman} halaman. Unggah bagian yang perlu saja.")
        bagian, panjang = [], 0
        for halaman in pdf.pages:
            if henti.is_set() or panjang > BATAS_HURUF_PDF:
                break
            teks = _teks_halaman(halaman)
            bagian.append(teks)
            panjang += len(teks)
        return "\n".join(bagian)


def teks_pdf(berkas, maks_halaman: int = 20) -> str:
    """Teks PDF dari bytes atau objek berkas, dibatasi halaman, ukuran urai, dan waktu.

    Thread yang lewat tenggat ditinggalkan; ia berhenti di halaman berikutnya.
    """
    data = bytes(berkas) if isinstance(berkas, (bytes, bytearray)) else berkas.read()
    if not data[:1024].lstrip().startswith(b"%PDF"):
        raise PdfDitolak("Berkas bukan PDF.")
    hasil, henti, selesai = {}, threading.Event(), threading.Event()

    def kerja():
        try:
            hasil["teks"] = _baca_pdf(data, maks_halaman, henti)
        except PdfDitolak as galat:
            hasil["galat"] = galat
        except Exception:  # isi berkas tidak diteruskan ke pesan maupun log
            hasil["galat"] = PdfDitolak("PDF tidak dapat dibaca: berkasnya rusak atau terlalu besar.")
        finally:
            selesai.set()

    threading.Thread(target=kerja, daemon=True).start()
    if not selesai.wait(BATAS_WAKTU_PDF):
        henti.set()
        raise PdfDitolak("PDF terlalu lama dibaca. Unggah bagian yang lebih sederhana.")
    if "teks" not in hasil:
        raise hasil.get("galat") or PdfDitolak("PDF tidak dapat dibaca: berkasnya rusak atau terlalu besar.")
    return hasil["teks"]
