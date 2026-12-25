"""Struktur perencanaan program kerja: pemetaan unit ke jenjang L1-L4."""
from django.core.exceptions import ValidationError
from django.db import transaction

from akreditasi.models import UnitKerja

JENJANG_NAMA = {1: 'RS', 2: 'Bidang', 3: 'Instalasi', 4: 'Unit/Bangsal'}

KODE_L1 = 'DIRUT'
KODE_L2 = ('BID-YANMED', 'BID-KEP', 'BID-PENJMED', 'TU-SEK', 'KMKP')
AWALAN_L2 = 'BAG-'
AWALAN_SUB = 'SUB-'
AWALAN_POLI = 'POLI-'
INDUK_L3 = {
    'IRIN': 'BID-YANMED', 'IRJ': 'BID-YANMED', 'IGD': 'BID-YANMED',
    'INTENSIF': 'BID-YANMED', 'IBS': 'BID-YANMED',
    'FARM': 'BID-PENJMED', 'LAB-BDRS': 'BID-PENJMED', 'RAD-IMAGING': 'BID-PENJMED',
    'GIZI-DIETETIK': 'BID-PENJMED', 'REKAM-MEDIS': 'BID-PENJMED', 'HD': 'BID-PENJMED',
    'PENDUKUNG-TEKNIS': 'BAG-FASILITAS', 'SUB-IPSRS': 'BAG-FASILITAS',
    'MUTU-PEL': 'KMKP', 'KP-RISIKO': 'KMKP', 'PPI-TIM': 'KMKP',
}


def usulan_pemetaan():
    """Hitung usulan jenjang dan induk tiap unit tanpa menulis ke DB.

    Satu lintasan: jenjang yang diusulkan pada tahap sebelumnya dipakai tahap berikutnya.
    """
    units = list(UnitKerja.objects.select_related('parent').order_by('level', 'order', 'code'))
    by_code = {u.code: u for u in units}
    hasil = {}  # pk -> dict usulan

    def catat(unit, jenjang, induk, alasan):
        hasil[unit.pk] = {'unit': unit, 'jenjang': jenjang, 'induk': induk, 'alasan': alasan}

    def efektif(unit):
        """Jenjang yang berlaku: nilai manual di DB untuk baris manual, usulan untuk lainnya."""
        if unit is None:
            return None
        if unit.jenjang_proker_manual and unit.jenjang_proker is not None:
            return unit.jenjang_proker
        return hasil[unit.pk]['jenjang'] if unit.pk in hasil else None

    dirut = by_code.get(KODE_L1)
    if dirut:
        catat(dirut, 1, None, 'Kode DIRUT: pimpinan rumah sakit.')

    for unit in units:
        if unit.pk in hasil or not (unit.code in KODE_L2 or unit.code.startswith(AWALAN_L2)):
            continue
        if dirut:
            catat(unit, 2, dirut, 'Bidang atau bagian di bawah direktur utama.')

    for kode, kode_induk in INDUK_L3.items():
        unit, induk = by_code.get(kode), by_code.get(kode_induk)
        if unit and induk and unit.pk not in hasil and efektif(induk) == 2:
            catat(unit, 3, induk, f'Tabel eksplisit: di bawah {kode_induk}.')

    for unit in units:
        if unit.pk in hasil or unit.code in INDUK_L3 or not unit.code.startswith(AWALAN_SUB):
            continue
        induk = unit.parent
        if efektif(induk) == 2:
            catat(unit, 3, induk, 'Awalan SUB- di bawah bidang atau bagian.')

    for unit in units:
        if unit.pk in hasil or not unit.is_active:
            continue
        induk = unit.parent
        if efektif(induk) == 3:
            catat(unit, 4, induk, 'Unit aktif di bawah instalasi.')

    # Poli di bawah poli lain ikut instalasi induknya. Urutan level membuat poli bertingkat ikut terpetakan.
    for unit in units:
        poli = unit.parent
        if unit.pk in hasil or not unit.is_active or poli is None:
            continue
        if not (unit.code.startswith(AWALAN_POLI) and poli.code.startswith(AWALAN_POLI)):
            continue
        if efektif(poli) != 4:
            continue
        induk = poli.induk_proker if poli.jenjang_proker_manual else hasil[poli.pk]['induk']
        if induk:
            catat(unit, 4, induk, f'Poli di bawah {poli.code}: mengikuti induk perencanaannya.')

    return list(hasil.values())


def terapkan_pemetaan(usulan, *, dry_run=False):
    """Tulis usulan ke DB; unit bertanda manual dilewati. Idempoten."""
    diubah = 0
    dilewati_manual = []
    dipetakan = set()
    with transaction.atomic():
        for item in usulan:
            unit = item['unit']
            dipetakan.add(unit.pk)
            if unit.jenjang_proker_manual:
                dilewati_manual.append(unit.code)
                continue
            induk = item['induk']
            induk_id = induk.pk if induk else None
            if unit.jenjang_proker == item['jenjang'] and unit.induk_proker_id == induk_id:
                continue
            diubah += 1
            if not dry_run:
                UnitKerja.objects.filter(pk=unit.pk).update(
                    jenjang_proker=item['jenjang'], induk_proker=induk,
                )
    tidak_dipetakan = list(
        UnitKerja.objects.exclude(pk__in=dipetakan).exclude(jenjang_proker_manual=True)
        .order_by('code').values_list('code', flat=True)
    )
    return {'diubah': diubah, 'dilewati_manual': dilewati_manual,
            'tidak_dipetakan': tidak_dipetakan}


def turunan_ids(unit):
    """Id unit beserta seluruh turunannya lewat induk_proker (tanpa batas kedalaman)."""
    ids = {unit.pk}
    frontier = [unit.pk]
    while frontier:
        anak = set(
            UnitKerja.objects.filter(induk_proker_id__in=frontier)
            .values_list('pk', flat=True)
        ) - ids
        ids |= anak
        frontier = list(anak)
    return ids


def _cakupan(baris, unit_ids, aktif_saja=False):
    """``peta_cakupan`` atas baris (pk, induk_proker_id, parent_id, is_active) yang sudah dibaca."""
    anak, nonaktif = {}, set()
    for pk, induk, organisasi, aktif in baris:
        if not aktif:
            nonaktif.add(pk)
        atas = organisasi if induk is None else induk
        if atas is not None:
            anak.setdefault(atas, []).append(pk)
    hasil = {}
    for akar in unit_ids:
        ids, antrean = {akar}, [akar]
        while antrean:
            for pk in anak.get(antrean.pop(), ()):
                if pk not in ids:
                    ids.add(pk)
                    antrean.append(pk)
        hasil[akar] = ids - (nonaktif - {akar}) if aktif_saja else ids
    return hasil


def peta_cakupan(unit_ids, *, aktif_saja=False):
    """{unit_id: id unit itu dan seluruh turunannya}; satu kueri.

    Tiap unit punya SATU induk hitungan: ``induk_proker`` bila terisi, selain itu ``parent``
    (ruangan yang belum punya induk perencanaan). Data satu unit tidak terhitung di dua cabang.
    Rekursif tanpa batas kedalaman dan tahan siklus. ``aktif_saja`` membuang turunan
    nonaktif (turunan aktif di bawahnya tetap ikut); unit yang ditanyakan selalu ikut.
    """
    return _cakupan(UnitKerja.objects.values_list(
        'pk', 'induk_proker_id', 'parent_id', 'is_active'), unit_ids, aktif_saja)


def cakupan_ids(unit):
    """``peta_cakupan`` satu unit. Dipakai untuk semua agregasi per unit."""
    return peta_cakupan([unit.pk])[unit.pk]


def _baris_unit():
    """{pk: (kode, induk_proker_id, parent_id, is_active, jenjang)}; satu kueri."""
    return {pk: sisa for pk, *sisa in UnitKerja.objects.values_list(
        'pk', 'code', 'induk_proker_id', 'parent_id', 'is_active', 'jenjang_proker')}


def _rawat_inap(peta, unit_ids):
    """``unit_rawat_inap`` atas ``_baris_unit()``; paling banyak satu kueri tambahan."""
    # impor malas: kapasitas mengimpor modul ini
    from akreditasi.proker_services.kapasitas import JENIS_RANAP
    from pasien.models import Bed

    def di_irin(pk):
        dilewati = set()
        while pk in peta and pk not in dilewati:
            kode, induk, organisasi = peta[pk][:3]
            if kode == 'IRIN':
                return True
            dilewati.add(pk)
            pk = organisasi if induk is None else induk
        return False

    calon = [pk for pk in unit_ids if pk in peta and peta[pk][4] == 4]
    hasil = {pk for pk in calon if di_irin(pk)}
    sisa = [pk for pk in calon if pk not in hasil]
    if sisa:
        cakupan = _cakupan([(pk, b[1], b[2], b[3]) for pk, b in peta.items()], sisa)
        berbed = set(Bed.objects.filter(
            ruangan__jenis__in=JENIS_RANAP,
            ruangan__unit_kerja_id__in=set().union(*cakupan.values()),
        ).exclude(status='TIDAK_AKTIF').values_list('ruangan__unit_kerja_id', flat=True))
        hasil |= {pk for pk in sisa if cakupan[pk] & berbed}
    return hasil


def unit_rawat_inap(unit_ids):
    """Bagian ``unit_ids`` yang merupakan unit rawat inap (F8-R41); paling banyak dua kueri.

    Unit jenjang 4 yang rantai induk hitungannya (aturan ``peta_cakupan``) memuat IRIN, atau
    yang cakupannya punya tempat tidur rawat inap aktif (penyaring yang sama dengan
    ``kapasitas.py``).
    """
    return _rawat_inap(_baris_unit(), unit_ids)


def ada_rawat_inap_di_cakupan(unit):
    """Unit aktif itu sendiri (jenjang 4) atau unit jenjang 4 aktif di bawahnya ada yang rawat
    inap; paling banyak dua kueri, tanpa kueri bila unit tidak berjenjang atau nonaktif."""
    if unit.jenjang_proker is None or not unit.is_active:
        return False
    peta = _baris_unit()
    if unit.jenjang_proker == 4:
        calon = [unit.pk]
    else:
        baris = [(pk, b[1], b[2], b[3]) for pk, b in peta.items()]
        calon = _cakupan(baris, [unit.pk], aktif_saja=True)[unit.pk] - {unit.pk}
    return bool(_rawat_inap(peta, calon))


def jalur_unit(unit):
    """Daftar unit dari jenjang teratas sampai unit itu sendiri lewat induk_proker."""
    jalur, terlihat = [], set()
    saat_ini = unit
    while saat_ini is not None and saat_ini.pk not in terlihat:
        terlihat.add(saat_ini.pk)
        jalur.append(saat_ini)
        saat_ini = saat_ini.induk_proker
    return list(reversed(jalur))


def ubah_struktur(unit, jenjang, induk):
    """Setel jenjang dan induk secara manual setelah validasi."""
    if jenjang not in JENJANG_NAMA:
        raise ValidationError('Jenjang harus bernilai 1 sampai 4.')
    if jenjang == 1:
        if induk is not None:
            raise ValidationError('Jenjang 1 (RS) tidak boleh memiliki induk.')
    else:
        if induk is None:
            raise ValidationError('Jenjang 2 sampai 4 wajib memiliki induk.')
        if induk.jenjang_proker is None:
            raise ValidationError('Induk belum memiliki jenjang perencanaan.')
        if induk.jenjang_proker >= jenjang:
            raise ValidationError('Jenjang induk harus lebih kecil daripada jenjang unit.')
        if induk.pk in turunan_ids(unit):
            raise ValidationError('Induk tidak boleh berupa unit itu sendiri atau turunannya (siklus).')
    unit.jenjang_proker = jenjang
    unit.induk_proker = induk
    unit.jenjang_proker_manual = True
    unit.save(update_fields=['jenjang_proker', 'induk_proker', 'jenjang_proker_manual'])
