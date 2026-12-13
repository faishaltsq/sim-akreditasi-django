"""Penelusuran rantai unit kerja ke leluhur (dipakai bersama oleh banyak modul)."""

#: Batas kedalaman penelusuran; melindungi dari data induk yang berputar.
BATAS_KEDALAMAN = 20


def kode_rantai_unit(unit):
    """Kode unit, induk, dan seterusnya (huruf besar), urut dari unit itu sendiri.

    Aman terhadap siklus induk dan dibatasi ``BATAS_KEDALAMAN``. ``None`` atau
    unit tanpa kode menghasilkan daftar kosong untuk bagian yang tidak ada.
    """
    hasil, terlihat = [], set()
    saat_ini = unit
    while saat_ini is not None and len(hasil) < BATAS_KEDALAMAN:
        if saat_ini.pk in terlihat:
            break
        terlihat.add(saat_ini.pk)
        if saat_ini.code:
            hasil.append(saat_ini.code.upper())
        saat_ini = saat_ini.parent
    return hasil


def unit_memuat_kode(user, kode):
    """True bila ``kode`` ada pada rantai unit kerja profil ``user`` (kecocokan persis)."""
    profil = getattr(user, 'profile', None) if getattr(user, 'is_authenticated', False) else None
    if profil is None or profil.unit_kerja_id is None:
        return False
    return kode.upper() in kode_rantai_unit(profil.unit_kerja)
