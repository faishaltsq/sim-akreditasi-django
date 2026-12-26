"""Matriks kewenangan 6 peran × 10 langkah POLI-JANTUNG (ADR-11, F1.10).

Kewenangan ditegakkan **di sini**, di jalur layanan, bukan di template. Setiap
penolakan adalah ``PermissionDenied`` yang diterjemahkan view menjadi HTTP 403.

ADR-11 menetapkan pembagian klinis vs administratif:

* Langkah administratif/penyiapan (registrasi, triase, penunjang, pelaksanaan
  asuhan) boleh diisi perawat dan peran non-DPJP sesuai matriks.
* Langkah penutup klinis (diagnosis & rencana, evaluasi akhir + kondisi pulang)
  dan finalisasi hanya DPJP.

**Otoritas DPJP.** ``require_doctor`` (``pasien/services/igd_actions.py``)
menerima dokter apa pun; itu bukan pemeriksaan DPJP. Sumber otoritas yang
dipakai di sini adalah ``PenugasanDpjpEpisode`` — FK ke akun dokter, terikat
unit episode, dengan masa berlaku. Kolom teks bebas ``KunjunganPasien.dpjp``
hanya untuk tampilan dan **tidak pernah** dipakai sebagai otoritas.

Konsekuensi: episode POLI-JANTUNG wajib punya satu penugasan DPJP aktif
sebelum langkah klinis dapat diisi. Bila tidak ada, seluruh penulisan ditolak
(ADR-11 butir 4). Penugasan ganda juga ditolak — ambigu berarti tidak ada
DPJP yang dapat dipertanggungjawabkan.
"""
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from pasien.models import PenugasanDpjpEpisode
from pasien.workflow_schemas import RAJAL_JANTUNG_STEP_NUMBERS

PERAWAT = 'PERAWAT'
DPJP = 'DPJP'
FARMASI = 'FARMASI'
GIZI = 'GIZI'
FISIOTERAPI = 'FISIOTERAPI'
KASIR = 'KASIR'
PSIKOLOG = 'PSIKOLOG'
ROHANIAWAN = 'ROHANIAWAN'
#: Dokter yang belum ditugaskan sebagai DPJP episode. Bukan salah satu dari 6
#: peran matriks; ada supaya penolakan ADR-11 dapat dinyatakan eksplisit.
DOKTER_NON_DPJP = 'DOKTER_NON_DPJP'
#: Asesor/viewer — baca saja, bukan anggota tim pelayanan.
VIEWER = 'VIEWER'

ROLE_LABELS = {
    PERAWAT: 'Perawat Poli',
    DPJP: 'DPJP Sp.JP',
    FARMASI: 'Farmasi',
    GIZI: 'Gizi',
    FISIOTERAPI: 'Fisioterapi',
    KASIR: 'Kasir / Rekam Medis',
    PSIKOLOG: 'Psikolog Klinis',
    ROHANIAWAN: 'Rohaniawan',
    DOKTER_NON_DPJP: 'Dokter non-DPJP',
    VIEWER: 'Asesor / Viewer',
}

DOKTER_PROFESSIONS = frozenset({'DOKTER_UMUM', 'DOKTER_SPESIALIS', 'DOKTER_GIGI'})
NURSE_PROFESSIONS = frozenset({'PERAWAT', 'BIDAN'})
FARMASI_PROFESSIONS = frozenset({'APOTEKER', 'TTK'})
GIZI_PROFESSIONS = frozenset({'NUTRISIONIS'})
FISIOTERAPI_PROFESSIONS = frozenset({'FISIOTERAPIS'})
KASIR_PROFESSIONS = frozenset({'PEREKAM_MEDIS'})
#: Profesi yang hanya dikenal sebagai anggota tim pada episode Poli Bedah.
BEDAH_PROFESSIONS = {'PSIKOLOG': PSIKOLOG, 'ROHANIAWAN': ROHANIAWAN}

_READ_ALL = frozenset({PERAWAT, DPJP, FARMASI, GIZI, FISIOTERAPI, KASIR, PSIKOLOG, ROHANIAWAN,
                       DOKTER_NON_DPJP, VIEWER})

#: Peran yang boleh **mengisi** tiap langkah.
FILL_ROLES = {
    1: frozenset({PERAWAT, DPJP}),
    2: frozenset({PERAWAT, DPJP}),
    3: frozenset({PERAWAT, DPJP}),
    4: frozenset({PERAWAT, DPJP}),
    5: frozenset({PERAWAT, DPJP, GIZI}),
    6: frozenset({PERAWAT, DPJP}),
    7: frozenset({PERAWAT, DPJP}),
    8: frozenset({DPJP}),
    9: frozenset({PERAWAT, DPJP, FARMASI, GIZI, FISIOTERAPI}),
    10: frozenset({DPJP}),
}

#: Matriks Poli Bedah: perawat dan PPA lain ikut mengisi Langkah 8 sampai 10. Isian medis
#: tetap milik DPJP lewat ``StepField.roles``; finalisasi lewat ``bisa_finalisasi``.
FILL_ROLES_BEDAH = {
    **FILL_ROLES,
    8: frozenset({PERAWAT, DPJP, FARMASI, GIZI, FISIOTERAPI, PSIKOLOG, ROHANIAWAN}),
    9: FILL_ROLES[9] | {PSIKOLOG, ROHANIAWAN},
    10: frozenset({PERAWAT, DPJP}),
}

#: Verifikasi klinis per langkah — hanya DPJP.
VERIFY_ROLES = {number: frozenset({DPJP}) for number in RAJAL_JANTUNG_STEP_NUMBERS}

#: Baca — seluruh peran matriks; lingkup unit/modul tetap dijaga authorize_visit.
READ_ROLES = {number: _READ_ALL for number in RAJAL_JANTUNG_STEP_NUMBERS}

#: ``fill`` sengaja tidak ada di sini: matriks isi bergantung poli, lihat ``fill_roles``.
STEP_ACCESS = {'read': READ_ROLES, 'verify': VERIFY_ROLES}

ACTION_LABELS = {'fill': 'mengisi', 'read': 'membaca', 'verify': 'memverifikasi'}


_NAMA_PESAN = {PERAWAT: 'Perawat', DPJP: 'DPJP', FARMASI: 'Farmasi', GIZI: 'Gizi',
               FISIOTERAPI: 'Fisioterapi', PSIKOLOG: 'Psikolog Klinis',
               ROHANIAWAN: 'Rohaniawan'}


def peran_pesan(roles):
    """Daftar peran untuk pesan penolakan, DPJP di akhir: ``Perawat atau DPJP``."""
    urut = sorted(roles, key=lambda r: (r == DPJP, _NAMA_PESAN.get(r, r)))
    return ' atau '.join(_NAMA_PESAN.get(r, r) for r in urut)


def active_dpjp_assignments(visit, user=None, on=None):
    """Penugasan DPJP aktif untuk episode ini (opsional disaring per akun).

    ``on`` menanyakan penugasan yang berlaku pada tanggal lampau, untuk
    menampilkan episode final; otorisasi selalu memakai hari ini.
    """
    if not visit.unit_kerja_id:
        return PenugasanDpjpEpisode.objects.none()
    day = on or timezone.localdate()
    qs = PenugasanDpjpEpisode.objects.filter(
        visit=visit, unit_id=visit.unit_kerja_id, is_active=True,
        valid_from__lte=day, valid_until__gte=day,
    )
    if user is not None:
        qs = qs.filter(doctor=user)
    return qs


def dpjp_tunggal(visit):
    """Penugasan DPJP aktif tunggal, ``None`` bila belum ada; ambigu tetap ditolak."""
    rows = list(active_dpjp_assignments(visit)[:2])
    if len(rows) > 1:
        raise PermissionDenied('Penugasan DPJP ambigu; selesaikan penugasan sebelum mengisi asesmen.')
    return rows[0] if rows else None


def episode_dpjp(visit):
    """Penugasan DPJP tunggal yang aktif, atau ``PermissionDenied``."""
    row = dpjp_tunggal(visit)
    if row is None:
        raise PermissionDenied('Episode belum memiliki DPJP aktif; langkah klinis tidak dapat dimulai.')
    return row


#: S13: langkah Lapis 1 (asesmen inti dan skrining cepat) yang boleh diisi perawat
#: Poli Bedah sebelum DPJP ditetapkan. Langkah 7 sampai 10 tetap menuntut DPJP aktif,
#: dan poli lain tidak mendapat pengecualian ini.
LAPIS1_TANPA_DPJP = frozenset({1, 2, 3, 4, 5, 6})


def _poli_bedah(visit):
    """True bila kunjungan ini berada di unit Poli Bedah."""
    unit = getattr(visit, 'unit_kerja', None)
    if unit is None:
        return False
    from .. import poli_registry
    spec = poli_registry.by_unit_code(unit.code)
    return spec is not None and spec.service_line == 'RAJAL_BEDAH'


def fill_roles(step, visit=None):
    """Peran yang boleh mengisi Langkah ``step`` pada kunjungan ini."""
    matriks = FILL_ROLES_BEDAH if _poli_bedah(visit) else FILL_ROLES
    return matriks.get(step, frozenset())


def label_peran(role, visit=None):
    """Label layar satu peran; DPJP mengikuti spesialisasi polinya."""
    if role == DPJP and _poli_bedah(visit):
        return 'DPJP Sp.B'
    return ROLE_LABELS.get(role, 'Tanpa peran asesmen')


def boleh_tanpa_dpjp(visit, step, user=None, role=None):
    """True bila akun ini boleh menulis Langkah ``step`` tanpa DPJP aktif (S13, khusus Bedah).

    Hanya perawat pada episode rawat jalan unit ``POLI-BEDAH`` dan hanya Lapis 1.
    Penugasan ganda tetap ditolak di pemanggil (``dpjp_tunggal``).
    """
    if step not in LAPIS1_TANPA_DPJP:
        return False
    if getattr(visit, 'jenis_kunjungan', '') != 'RAJAL' or not _poli_bedah(visit):
        return False
    if role is None:
        if user is None:
            return False
        role = resolve_role(user, visit)
    return role == PERAWAT


def resolve_role(user, visit):
    """Peta akun → peran matriks, atau ``None`` bila tidak berwenang."""
    if not getattr(user, 'is_authenticated', False):
        return None
    # ADR-16: administrator rumah sakit bukan anggota tim pelayanan, tetapi harus
    # dapat MEMBUKA modul untuk supervisi dan dukungan. Dipetakan ke VIEWER: baca
    # 200, tulis tetap 403 karena VIEWER tidak ada di FILL_ROLES/VERIFY_ROLES.
    # Superuser diperiksa lebih dulu karena akun teknis sering tidak punya profil.
    if getattr(user, 'is_superuser', False):
        return VIEWER
    profile = getattr(user, 'profile', None)
    if profile is None:
        return None
    if profile.role == 'ASESOR':
        return VIEWER
    if profile.role in ('SUPER_ADMIN', 'ADMIN_RS'):
        return VIEWER
    # ADR-16: administrator rumah sakit (superuser / SUPER_ADMIN / ADMIN_RS) bukan
    # anggota tim pelayanan, tetapi harus dapat MEMBUKA modul untuk supervisi dan
    # dukungan. Dipetakan ke VIEWER: baca 200, tulis tetap 403 karena VIEWER tidak
    # ada di FILL_ROLES/VERIFY_ROLES. Tanpa pemetaan ini seluruh halaman modul
    # menolak 403 untuk akun administrator, termasuk halaman cetak.
    if getattr(user, 'is_superuser', False) or profile.role in ('SUPER_ADMIN', 'ADMIN_RS'):
        return VIEWER
    profesi = profile.profesi
    if profesi in DOKTER_PROFESSIONS:
        return DPJP if active_dpjp_assignments(visit, user).exists() else DOKTER_NON_DPJP
    if profesi in NURSE_PROFESSIONS:
        return PERAWAT
    if profesi in FARMASI_PROFESSIONS:
        return FARMASI
    if profesi in GIZI_PROFESSIONS:
        return GIZI
    if profesi in FISIOTERAPI_PROFESSIONS:
        return FISIOTERAPI
    if profesi in KASIR_PROFESSIONS:
        return KASIR
    if profesi in BEDAH_PROFESSIONS and _poli_bedah(visit):
        return BEDAH_PROFESSIONS[profesi]
    return None


def can_write(visit, user):
    """Apakah akun ini peserta penulisan asesmen sama sekali (bukan viewer)."""
    return resolve_role(user, visit) not in (None, VIEWER)


def authorize_step(user, visit, step, action):
    """Tegakkan matriks; kembalikan peran yang lolos atau lempar 403."""
    role = resolve_role(user, visit)
    if action == 'fill':
        allowed = fill_roles(step, visit) or None
    else:
        allowed = STEP_ACCESS.get(action, {}).get(step)
    if allowed is None:
        raise PermissionDenied('Langkah tidak dikenal pada matriks kewenangan.')
    if role is None or role not in allowed:
        label = label_peran(role, visit) if role else 'Peran tidak dikenal'
        raise PermissionDenied(f'{label} tidak berwenang {ACTION_LABELS[action]} langkah {step}.')
    return role


def require_dpjp(user, visit):
    """ADR-11: hanya DPJP episode yang boleh menutup asesmen klinis."""
    role = resolve_role(user, visit)
    if role != DPJP:
        raise PermissionDenied('Finalisasi dan tanda tangan klinis hanya untuk DPJP episode.')
    return episode_dpjp(visit)



#: Status kunjungan yang menutup penulisan. Cermin dari ``CLOSED_VISIT_STATUSES``
#: di ``poli_workflow_views``; dipertahankan di sini supaya lapisan layanan tidak
#: perlu mengimpor view.
CLOSED_VISIT_STATUSES = frozenset({'PULANG', 'RUJUK', 'MENINGGAL', 'BATAL'})

#: Pesan mode baca. Satu sumber kalimat: view dan template tidak menyusun
#: penolakan sendiri, sehingga alasan yang tampil selalu sama dengan yang
#: ditegakkan ``authorize_step``/``episode_dpjp``.
READONLY_VIEWER = 'Akun ini hanya dapat membaca modul (administrator atau asesor).'
READONLY_TANPA_DPJP = (
    'DPJP belum ditetapkan untuk kunjungan ini. '
    'Tetapkan DPJP di antrean rawat jalan.'
)
READONLY_BUKAN_DPJP = 'Anda bukan DPJP kunjungan ini.'
READONLY_FINAL = 'Asesmen sudah final. Semua isian dikunci; koreksi hanya lewat addendum.'
READONLY_DITUTUP = 'Episode yang sudah ditutup hanya dapat dibaca.'
READONLY_DPJP_GANDA = 'Penugasan DPJP ambigu; selesaikan penugasan sebelum mengisi asesmen.'

_ROLE_ORDER = {role: index for index, role in enumerate(
    (DPJP, PERAWAT, FARMASI, GIZI, FISIOTERAPI, PSIKOLOG, ROHANIAWAN, KASIR))}


def fill_role_labels(step, visit=None):
    """Label peran yang berwenang mengisi langkah, urut seperti matriks."""
    roles = fill_roles(step, visit)
    if not roles:
        return 'peran yang berwenang'
    return ', '.join(
        label_peran(role, visit)
        for role in sorted(roles, key=lambda item: _ROLE_ORDER.get(item, len(_ROLE_ORDER)))
    )


def alasan_hanya_baca(user, visit, step, workflow):
    """Sebab akun ini hanya dapat membaca Langkah ``step``; kosong berarti boleh isi.

    Satu-satunya sumber mode baca: dipakai untuk ``can_fill``, ``bisa_finalisasi``,
    ``can_fill_step9``, dan banner. Urutannya disengaja. Penonton dan dokter
    non-DPJP diperiksa lebih dulu supaya mereka membaca sebab tentang dirinya
    sendiri, bukan kalimat matriks langkah yang berlaku untuk semua orang.
    """
    if workflow is not None and workflow.status == 'FINAL':
        return READONLY_FINAL
    if visit.status in CLOSED_VISIT_STATUSES:
        return READONLY_DITUTUP
    role = resolve_role(user, visit)
    if role == VIEWER:
        return READONLY_VIEWER
    # ADR-11 butir 4: tanpa DPJP aktif seluruh penulisan ditolak, termasuk
    # langkah administratif yang perannya sudah cocok. Diperiksa sebelum peran
    # supaya dokter pun diarahkan menetapkan DPJP lebih dulu. S13: perawat
    # Poli Bedah boleh mengisi Lapis 1 (langkah 1-6) sebelum DPJP ditetapkan.
    rows = list(active_dpjp_assignments(visit)[:2])
    if not rows:
        if not boleh_tanpa_dpjp(visit, step, role=role):
            return READONLY_TANPA_DPJP
    elif len(rows) > 1:
        return READONLY_DPJP_GANDA
    if role == DOKTER_NON_DPJP:
        return READONLY_BUKAN_DPJP
    if role not in fill_roles(step, visit):
        return f'Langkah {step} diisi oleh {fill_role_labels(step, visit)}.'
    return ''


def alasan_cppt_hanya_baca(user, visit, workflow):
    """Sebab akun ini tidak dapat menulis CPPT Langkah 9; kosong berarti boleh.

    Di Poli Bedah dokter bukan DPJP (pendamping atau ruangan) boleh menulis CPPT, hanya CPPT;
    isian dan tindakan lain tetap mengikuti ``alasan_hanya_baca``. Kewenangan klinis dan
    pemetaan layanan diperiksa terpisah, dan catatannya tetap diverifikasi DPJP.
    """
    alasan = alasan_hanya_baca(user, visit, 9, workflow)
    if alasan == READONLY_BUKAN_DPJP and _poli_bedah(visit):
        return ''
    return alasan


def bisa_finalisasi(user, visit, workflow):
    """Penutupan dan tanda tangan medis hanya DPJP, walau perawat boleh mengisi Langkah 10."""
    return (resolve_role(user, visit) == DPJP
            and not alasan_hanya_baca(user, visit, 10, workflow))




# Ranah diagnosis Langkah 8: DPJP menulis ranah medis, profesi lain hanya
# ranahnya sendiri supaya catatan tiap profesi tidak saling menimpa.
RANAH_DIAGNOSIS_LABELS = {
    'MEDIS': 'Medis',
    'KEPERAWATAN': 'Keperawatan',
    'GIZI': 'Gizi',
    'FARMASI': 'Farmasi',
    'FISIOTERAPI': 'Fisioterapi',
    'PSIKOLOGI': 'Psikologi',
    'ROHANI': 'Rohaniawan',
}
RANAH_DIAGNOSIS_BY_ROLE = {
    DPJP: ('MEDIS',),
    PERAWAT: ('KEPERAWATAN',),
    GIZI: ('GIZI',),
    FARMASI: ('FARMASI',),
}
#: Ranah PPA tambahan hanya berlaku di Poli Bedah.
RANAH_DIAGNOSIS_BY_ROLE_BEDAH = {
    **RANAH_DIAGNOSIS_BY_ROLE,
    FISIOTERAPI: ('FISIOTERAPI',),
    PSIKOLOG: ('PSIKOLOGI',),
    ROHANIAWAN: ('ROHANI',),
}


def ranah_diagnosis_boleh(user, visit, workflow=None):
    """Daftar ranah diagnosis yang boleh ditulis akun ini pada episode ini."""
    if workflow is not None and getattr(workflow, 'status', '') == 'FINAL':
        return []
    if visit.status in CLOSED_VISIT_STATUSES:
        return []
    # ADR-11 butir 4: tanpa tepat satu DPJP aktif semua penulisan ditolak.
    if len(active_dpjp_assignments(visit)[:2]) != 1:
        return []
    matriks = RANAH_DIAGNOSIS_BY_ROLE_BEDAH if _poli_bedah(visit) else RANAH_DIAGNOSIS_BY_ROLE
    allowed = matriks.get(resolve_role(user, visit), ())
    return [{'value': value, 'label': RANAH_DIAGNOSIS_LABELS[value]} for value in allowed]
