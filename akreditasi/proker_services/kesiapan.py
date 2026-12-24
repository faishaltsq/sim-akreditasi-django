"""Kesiapan alur persetujuan: siapa pemegang tiap peran per unit dan jabatan yang masih kosong.

Aturannya cermin `proker_akses` (_penyunting, bisa_setujui, kepala_l1, bisa_validasi) untuk
seluruh unit sekaligus dengan jumlah kueri tetap; akun nonaktif tidak dihitung. Superuser tidak
dihitung sebagai penyetuju, penerus, atau penetap (`alur._pelaku_sah` menolaknya).
"""
from django.db.models import Q
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from akreditasi.proker_akses import unit_l1
from akreditasi.proker_models import PenugasanPMKP


def _muat():
    """Semua bahan aturan dalam empat kueri."""
    units = {u.pk: u for u in UnitKerja.objects.order_by('code')}
    kepala, pejabat, admin, tugas = {}, {}, [], {}
    for profil in UserProfile.objects.filter(
            role__in=('KEPALA_UNIT', 'ADMIN_RS'), user__is_active=True).select_related('user'):
        if profil.role == 'ADMIN_RS':
            admin.append(profil.user)
        elif profil.unit_kerja_id is not None:
            kepala.setdefault(profil.unit_kerja_id, []).append(profil.user)
            if not profil.user.is_superuser:
                pejabat.setdefault(profil.unit_kerja_id, []).append(profil.user)
    hari_ini = timezone.localdate()
    for t in PenugasanPMKP.objects.filter(
            peran__in=('PJ_PMKP_UNIT', 'VALIDATOR_DATA'), aktif=True, mulai__lte=hari_ini,
            user__is_active=True,
    ).filter(Q(selesai__isnull=True) | Q(selesai__gte=hari_ini)).select_related('user__profile'):
        tugas.setdefault((t.peran, t.unit_id), []).append(t.user)
    return {'units': units, 'l1': unit_l1(), 'kepala': kepala, 'pejabat': pejabat,
            'admin': admin, 'tugas': tugas}


def nama_tampil(user):
    """Nama Lengkap di profil, lalu nama akun, lalu username; akun boleh tanpa profil."""
    profil = getattr(user, 'profile', None)
    return (profil and profil.full_name) or user.get_full_name() or user.username


def _nama(users):
    unik = {u.pk: nama_tampil(u) for u in users}
    return sorted(unik.values())


def _baris(unit, data):
    """Satu-satunya tempat aturan pemegang peran."""
    kepala, pejabat, tugas = data['kepala'], data['pejabat'], data['tugas']

    penyusun = kepala.get(unit.pk, []) + tugas.get(('PJ_PMKP_UNIT', unit.pk), [])
    if unit.jenjang_proker == 1:
        penyusun += data['admin']

    penyetuju_unit = unit.pk if unit.jenjang_proker == 1 else unit.induk_proker_id
    penetap = pejabat.get(data['l1'].pk, []) if data['l1'] else []

    # RK-UNIT ditetapkan lewat PRG-INST instalasinya, yang harus diteruskan kepala bidang.
    # L4 tanpa induk sudah ditandai lewat PENYETUJU.
    induk = data['units'].get(unit.induk_proker_id)
    perlu_penerus = unit.jenjang_proker == 4 and induk is not None
    penerus = (pejabat.get(induk.induk_proker_id, [])
               if perlu_penerus and induk.jenjang_proker == 3 else [])

    validator, terlihat, saat_ini = [], set(), unit
    while saat_ini is not None and saat_ini.pk not in terlihat:
        terlihat.add(saat_ini.pk)
        validator += tugas.get(('VALIDATOR_DATA', saat_ini.pk), [])
        saat_ini = data['units'].get(saat_ini.induk_proker_id)

    baris = {
        'unit': unit,
        'penyusun': _nama(penyusun),
        'penyetuju': _nama(pejabat.get(penyetuju_unit, [])),
        'penerus': _nama(penerus),
        'penetap': _nama(penetap),
        'validator': _nama(validator),
    }
    baris['kurang'] = [
        kode for kode in ('PENYUSUN', 'PENYETUJU', 'PENERUS', 'PENETAP', 'VALIDATOR')
        if not baris[kode.lower()] and (kode != 'PENERUS' or perlu_penerus)
    ]
    return baris


def kesiapan_alur():
    """Satu baris per unit aktif berjenjang, urut kode."""
    data = _muat()
    return [
        _baris(unit, data) for unit in data['units'].values()
        if unit.is_active and unit.jenjang_proker is not None
    ]


def _label(unit):
    return f'{unit.name} ({unit.code})'


def _kalimat(kode, unit, data):
    if kode == 'PENYUSUN':
        jabatan = ('kepala unit, PJ PMKP unit, atau Admin RS' if unit.jenjang_proker == 1
                   else 'kepala unit atau PJ PMKP unit')
        return f'Belum ada {jabatan} aktif di {_label(unit)} untuk menyusun.'
    if kode == 'PENYETUJU':
        atasan = unit if unit.jenjang_proker == 1 else data['units'].get(unit.induk_proker_id)
        if atasan is None:
            return (f'{_label(unit)} belum memiliki induk perencanaan, sehingga belum ada yang '
                    'dapat menyetujui.')
        return f'Belum ada kepala unit aktif di {_label(atasan)} untuk menyetujui.'
    if kode == 'PENERUS':
        instalasi = data['units'][unit.induk_proker_id]
        if instalasi.jenjang_proker != 3:
            return (f'{_label(unit)} tidak berada di bawah instalasi, sehingga RK-UNIT tidak '
                    'dapat ditetapkan.')
        bidang = data['units'].get(instalasi.induk_proker_id)
        if bidang is None:
            return (f'{_label(instalasi)} belum memiliki induk perencanaan, sehingga RK-UNIT '
                    'belum dapat ditetapkan.')
        return (f'Belum ada kepala unit aktif di {_label(bidang)} untuk meneruskan Program Kerja '
                f'{_label(instalasi)}, sehingga RK-UNIT belum dapat ditetapkan.')
    if kode == 'PENETAP':
        if data['l1'] is None:
            return 'Belum ada unit jenjang 1 yang aktif, sehingga belum ada yang dapat menetapkan.'
        return f'Belum ada kepala unit aktif di {_label(data["l1"])} untuk menetapkan.'
    return (f'Belum ada validator data aktif di {_label(unit)} atau atasannya '
            'untuk validasi data.')


def kekurangan_unit(unit):
    """Kalimat siap tampil untuk tiap jabatan kosong; unit tanpa jenjang tidak dinilai."""
    if unit.jenjang_proker is None:
        return []
    data = _muat()
    kurang = _baris(unit, data)['kurang']
    # Program L1 dan L2 tidak punya langkah "Setujui" (alur.TRANSISI); hanya induk yang hilang
    # pada L2 yang masih perlu disebut.
    if unit.jenjang_proker == 1 or (unit.jenjang_proker == 2 and unit.induk_proker_id):
        kurang = [kode for kode in kurang if kode != 'PENYETUJU']
    return [_kalimat(kode, unit, data) for kode in kurang]
