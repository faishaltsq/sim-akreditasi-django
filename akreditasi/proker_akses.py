"""Aturan akses modul Program Kerja Unit (PMKP): lingkup baca, sunting, catat, validasi, setujui."""
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from akreditasi.proker_models import PenugasanPMKP
from akreditasi.proker_services.struktur import turunan_ids

STATUS_BISA_DISUNTING = ('DRAF', 'DIKEMBALIKAN')
PERAN_BACA_SEMUA = ('SUPER_ADMIN', 'ADMIN_RS', 'ASESOR')


def _profil(user):
    """Profil pengguna dengan unit kerjanya (satu query), atau None."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    return UserProfile.objects.select_related('unit_kerja').filter(user_id=user.pk).first()


def _penugasan_aktif(user, peran, unit_ids):
    hari_ini = timezone.localdate()
    return PenugasanPMKP.objects.filter(
        user_id=user.pk, peran=peran, unit_id__in=unit_ids, aktif=True, mulai__lte=hari_ini,
    ).filter(Q(selesai__isnull=True) | Q(selesai__gte=hari_ini)).exists()


def wajib(kondisi):
    if not kondisi:
        raise PermissionDenied
    return True


def _unit_tugas_ids(user):
    """Subkueri id unit dari penugasan PMKP pengguna yang berlaku hari ini (semua peran)."""
    hari_ini = timezone.localdate()
    return PenugasanPMKP.objects.filter(
        user_id=user.pk, aktif=True, mulai__lte=hari_ini,
    ).filter(Q(selesai__isnull=True) | Q(selesai__gte=hari_ini)).values_list('unit_id', flat=True)


def ids_jalur_unit(user):
    """Id unit profil dan unit penugasan beserta seluruh leluhurnya (induk_proker).

    Hanya agar unit itu dapat dicapai lewat pilihan berantai; BUKAN hak baca
    (lihat ``unit_lingkup_baca``). Jumlah kueri tetap, berapa pun jumlah penugasannya.
    """
    profil = _profil(user)
    awal = list(_unit_tugas_ids(user))
    if profil is not None and profil.unit_kerja_id is not None:
        awal.append(profil.unit_kerja_id)
    induk = dict(UnitKerja.objects.values_list('pk', 'induk_proker_id'))
    ids = set()
    for pk in awal:
        while pk is not None and pk not in ids:
            ids.add(pk)
            pk = induk.get(pk)
    return ids


def unit_lingkup_baca(user):
    """Id unit yang boleh dibaca; None berarti semua unit."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return set()
    if user.is_superuser:
        return None
    profil = _profil(user)
    if profil is not None:
        if profil.role in PERAN_BACA_SEMUA:
            return None
        if profil.unit_kerja is not None and profil.unit_kerja.jenjang_proker == 1:
            return None
    lingkup = set()
    if profil is not None and profil.unit_kerja is not None:
        lingkup |= turunan_ids(profil.unit_kerja)
    for unit in UnitKerja.objects.filter(pk__in=_unit_tugas_ids(user)):
        lingkup |= turunan_ids(unit)
    return lingkup


def bisa_baca(user, unit):
    lingkup = unit_lingkup_baca(user)
    return lingkup is None or unit.pk in lingkup


def bisa_sunting(user, unit, status):
    if status not in STATUS_BISA_DISUNTING:
        return False
    return _penyunting(user, unit)


def _penyunting(user, unit):
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    profil = _profil(user)
    if profil is not None:
        if profil.role == 'KEPALA_UNIT' and profil.unit_kerja_id == unit.pk:
            return True
        if profil.role == 'ADMIN_RS' and unit.jenjang_proker == 1:
            return True
    return _penugasan_aktif(user, 'PJ_PMKP_UNIT', [unit.pk])


def peran_penyunting(user, unit):
    """Peran yang membuat ``user`` boleh menyunting ``unit``, untuk disimpan pada jejak."""
    if kepala_di(user, unit):
        return 'KEPALA_UNIT'
    profil = _profil(user)
    if profil is not None and profil.role == 'ADMIN_RS' and unit.jenjang_proker == 1:
        return 'ADMIN_RS'
    return 'PJ_PMKP'


def bisa_catat(user, unit):
    if _penyunting(user, unit):
        return True
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return _penugasan_aktif(user, 'PENGUMPUL_DATA', [unit.pk])


def bisa_jadi_pengumpul(user, unit):
    """Boleh dipilih sebagai pengumpul data saat validasi (F4-R5)."""
    if user is None or not getattr(user, 'is_authenticated', False) or not user.is_active:
        return False
    return (kepala_di(user, unit)
            or _penugasan_aktif(user, 'PENGUMPUL_DATA', [unit.pk])
            or _penugasan_aktif(user, 'PJ_PMKP_UNIT', [unit.pk]))


def calon_pengumpul(unit_ids):
    """[(user, {unit_id})] yang memenuhi ``bisa_jadi_pengumpul`` (kueri tetap, untuk pilihan)."""
    hari_ini = timezone.localdate()
    ditugaskan = PenugasanPMKP.objects.filter(
        peran__in=('PENGUMPUL_DATA', 'PJ_PMKP_UNIT'), unit_id__in=unit_ids, aktif=True,
        mulai__lte=hari_ini,
    ).filter(Q(selesai__isnull=True) | Q(selesai__gte=hari_ini))
    kepala = UserProfile.objects.filter(role='KEPALA_UNIT', unit_kerja_id__in=unit_ids)
    unit_user = {}
    for user_id, unit_id in [*ditugaskan.values_list('user_id', 'unit_id'),
                             *kepala.values_list('user_id', 'unit_kerja_id')]:
        unit_user.setdefault(user_id, set()).add(unit_id)
    return [
        (u, unit_user[u.pk])
        for u in User.objects.filter(pk__in=unit_user, is_active=True).select_related('profile')]


def unit_dikepalai(user):
    """Id unit yang dikepalai pengguna (aturan ``kepala_di``), atau None; satu kueri."""
    profil = _profil(user)
    if profil is None or profil.role != 'KEPALA_UNIT':
        return None
    return profil.unit_kerja_id


def unit_disetujui(user, units):
    """Id dari ``units`` yang memenuhi ``bisa_setujui``; satu kueri berapa pun jumlah unitnya."""
    kepala = unit_dikepalai(user)
    return set() if kepala is None else {
        u.pk for u in units
        if kepala == (u.pk if u.jenjang_proker == 1 else u.induk_proker_id)}


def unit_divalidasi(user, unit_ids):
    """Bagian ``unit_ids`` yang boleh divalidasi pengguna (aturan ``bisa_validasi``, dua kueri)."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return set()
    hari_ini = timezone.localdate()
    tugas = set(PenugasanPMKP.objects.filter(
        user_id=user.pk, peran='VALIDATOR_DATA', aktif=True, mulai__lte=hari_ini,
    ).filter(Q(selesai__isnull=True) | Q(selesai__gte=hari_ini)).values_list('unit_id', flat=True))
    if not tugas:
        return set()
    induk = dict(UnitKerja.objects.values_list('pk', 'induk_proker_id'))
    hasil = set()
    for awal in unit_ids:
        pk, dilewati = awal, set()
        while pk is not None and pk not in dilewati:
            if pk in tugas:
                hasil.add(awal)
                break
            dilewati.add(pk)
            pk = induk.get(pk)
    return hasil


def bisa_validasi(user, unit):
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return _penugasan_aktif(user, 'VALIDATOR_DATA', _id_leluhur_dan_sendiri(unit))


def _id_leluhur_dan_sendiri(unit):
    ids, saat_ini = [], unit
    while saat_ini is not None and saat_ini.pk not in ids:
        ids.append(saat_ini.pk)
        saat_ini = saat_ini.induk_proker
    return ids


def kepala_di(user, unit):
    if unit is None:
        return False
    profil = _profil(user)
    return bool(
        profil is not None and profil.role == 'KEPALA_UNIT' and profil.unit_kerja_id == unit.pk
    )


def bisa_setujui(user, unit):
    if unit.jenjang_proker == 1:
        return kepala_di(user, unit)
    return kepala_di(user, unit.induk_proker)


def bisa_kelola_struktur(user):
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    profil = _profil(user)
    return profil is not None and profil.role in ('SUPER_ADMIN', 'ADMIN_RS')


def unit_l1():
    return UnitKerja.objects.filter(jenjang_proker=1, is_active=True).order_by('pk').first()


def kepala_l1(user):
    return kepala_di(user, unit_l1())


def indikator_dalam_lingkup(user, program, indikator):
    """Indikator boleh diakses lewat program ini: pengguna boleh membaca unit program, dan
    indikator sudah tertaut ke program (tetap bisa diurus walau unitnya pindah) atau unitnya
    berada dalam cakupan unit program. Usulan baru tetap dibatasi cakupan oleh pemanggilnya."""
    from akreditasi.proker_models import ProgramIndikator
    from akreditasi.proker_services.struktur import cakupan_ids
    if not bisa_baca(user, program.unit):
        return False
    if ProgramIndikator.objects.filter(program=program, indikator=indikator).exists():
        return True
    return indikator_dalam_cakupan(indikator, cakupan_ids(program.unit))


def indikator_dalam_cakupan(indikator, cakupan):
    """Batas usulan baru: indikator milik unit di dalam ``cakupan`` (id unit program)."""
    return indikator.unit_id is not None and indikator.unit_id in cakupan
