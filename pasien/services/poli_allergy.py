"""S3-L2-06 - alergi Langkah 3 menulis ke master pasien sekali saja.

Matriks menuntut badge alergi merah permanen di header pasien dan baris
antrean. Badge itu dibaca dari ``Pasien.alergi_obat``/``alergi_lain`` dan dari
``AlergiPasienTerstruktur`` aktif, jadi alergi yang dicatat di Langkah 3 harus
mendarat di salah satu sumber tersebut - bukan tinggal di ``draft_payload``.

Penulisan bersifat idempoten: menyimpan langkah yang sama dua kali tidak
menggandakan teks. Format entri ``"<zat> (<reaksi>)"`` dipisah ``"; "``.
"""
SEPARATOR = '; '

#: Isian Langkah 3 yang bersama-sama membentuk satu entri alergi.
ALLERGY_FIELDS = ('alergi_status', 'alergi_status_bedah', 'alergi_zat', 'alergi_reaksi')

#: ``alergi_status`` -> kolom master pasien yang menerima entri.
TARGET_FIELD = {
    'OBAT': 'alergi_obat', 'KONTRAS': 'alergi_obat', 'MAKANAN_LAIN': 'alergi_lain',
    # Poli Bedah: plester/antiseptik/lateks bukan obat sistemik, masuk alergi lain.
    'PLESTER_ANTISEPTIK': 'alergi_lain',
}


def allergy_entry(zat, reaksi):
    """``"Iodium (Urtikaria)"`` - satu bentuk entri untuk semua jalur."""
    return f'{(zat or "").strip()} ({(reaksi or "").strip()})'


def allergy_changed(before, after):
    """True bila penyimpanan ini benar-benar mengubah isian alergi.

    Formulir selalu mengirim ulang seluruh isian Langkah 3. Menulis ke master
    pada setiap simpan akan mengembalikan entri yang sudah dihapus petugas lain
    dari master.
    """
    def key(values):
        return tuple(((values or {}).get(name) or '').strip() for name in ALLERGY_FIELDS)

    return key(before) != key(after)


def record_step3_allergy(visit, values, user):
    """Tulis alergi Langkah 3 ke master pasien; ``True`` bila master berubah.

    ``values`` adalah draft langkah 3 yang sudah divalidasi. Nilai kosong atau
    ``alergi_status='TIDAK_ADA'`` tidak menyentuh master sama sekali: menghapus
    alergi yang sudah tercatat bukan wewenang modul ini.
    """
    status = (values or {}).get('alergi_status') or (values or {}).get('alergi_status_bedah')
    field_name = TARGET_FIELD.get(status)
    if field_name is None:
        return False
    zat = (values.get('alergi_zat') or '').strip()
    reaksi = (values.get('alergi_reaksi') or '').strip()
    if not zat or not reaksi:
        return False
    entry = allergy_entry(zat, reaksi)
    pasien = visit.pasien
    existing = (getattr(pasien, field_name) or '').strip()
    entries = [part.strip() for part in existing.split(';') if part.strip()]
    if any(part.casefold() == entry.casefold() for part in entries):
        return False
    pasien.__dict__[field_name] = SEPARATOR.join(entries + [entry]) if entries else entry
    pasien.save(update_fields=[field_name])
    return True
