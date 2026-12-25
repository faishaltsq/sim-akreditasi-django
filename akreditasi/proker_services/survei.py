"""Survei kepuasan rawat inap: tautan, simpan respons, batas kiriman, rekap, umpan indikator.

Responden adalah pasien: teks saran, No. RM, dan identitas tidak pernah masuk AuditLog atau pesan
galat. Token tautan juga tidak dicatat.
"""
import datetime as dt
import hashlib
import hmac
import logging
import re
import secrets
import uuid
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.formats import localize

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_akses import _profil, bisa_catat, bisa_validasi, wajib
from akreditasi.proker_services.validasi import status_pemicu
from akreditasi.proker_models import (
    InstrumenSurvei, JawabanSurvei, ProgramIndikator, ResponSurvei, TautanSurvei,
    ValidasiDataIndikator, bersihkan_identitas,
)
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu

logger = logging.getLogger(__name__)

TAHUN_MIN, TAHUN_MAKS = 2000, 2100
BATAS_KIRIMAN = 5
BATAS_UNIT = 60  # kiriman publik per unit per jam, dari alamat mana pun
# Di bawah jumlah ini angka tidak ditampilkan dan tidak dicatat (jawaban satu pasien dikenali).
RESPONS_MINIMAL = 5
ALASAN_MAKS = ResponSurvei._meta.get_field('alasan_keluar').max_length
KALIMAT_CATATAN = 'Dari survei kepuasan: {} responden.'
POLA_CATATAN = re.compile(r'Dari survei kepuasan: \d+ responden\.')
JENDELA_BATAS = dt.timedelta(hours=1)
SARAN_MAKS = ResponSurvei._meta.get_field('saran_1').max_length
NO_RM_MAKS = ResponSurvei._meta.get_field('no_rm').max_length
NILAI_MAKS = 5


class SurveiTidakValid(Exception):
    """Permintaan survei ditolak; pesan siap ditampilkan kepada pengguna."""


class BatasTerlampaui(SurveiTidakValid):
    """Batas kiriman publik per jam tercapai (tampilan menjawab 429)."""


class IsianBerbeda(SurveiTidakValid):
    """Kunci sekali pakai sudah dipakai untuk isian lain (tampilan menjawab 409).

    Terjadi bila halaman yang sudah terkirim dipulihkan lalu diisi lagi.
    """

    def __init__(self):
        super().__init__(
            'Jawaban sebelumnya dari halaman ini sudah terkirim. Bila ini jawaban orang lain, '
            'tekan Kirim sekali lagi.')


class SimpanGagal(SurveiTidakValid):
    """Database menolak penyimpanan (tampilan menjawab 500).

    Pesannya umum: galat asli PostgreSQL memuat isi baris, yaitu saran dan No. RM.
    """


class AngkaBerubah(SurveiTidakValid):
    """Angka survei tidak lagi sama dengan yang dilihat saat konfirmasi."""

    def __init__(self):
        super().__init__(
            'Angka survei berubah sejak halaman ini dibuka. Periksa lagi sebelum menyimpan.')


def _audit(user, aksi, obj, repr_, detail):
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name=type(obj).__name__, object_repr=repr_[:250],
        detail=detail)


def _wajib_aktif(instrumen):
    # Dibaca dari database: objek di tangan pemanggil bisa sudah usang.
    if not InstrumenSurvei.objects.filter(pk=instrumen.pk, aktif=True).exists():
        raise SurveiTidakValid('Instrumen survei ini tidak aktif.')


def _wajib_unit_aktif(unit):
    if not UnitKerja.objects.filter(pk=unit.pk, is_active=True).exists():
        raise SurveiTidakValid('Unit ini tidak aktif.')


# ── Tautan dan batas kiriman ─────────────────────────────────────────────

def buat_tautan(unit, instrumen, user):
    """Tautan publik baru untuk unit yang boleh dicatat ``user``."""
    wajib(bisa_catat(user, unit))
    _wajib_unit_aktif(unit)
    _wajib_aktif(instrumen)
    with transaction.atomic():
        tautan = TautanSurvei.objects.create(
            unit=unit, instrumen=instrumen, token=secrets.token_urlsafe(24), dibuat_oleh=user)
        _audit(user, 'CREATE', tautan, f'Tautan survei {unit.code}',
               f'Tautan survei {instrumen.kode} dibuat untuk unit {unit.code}.')
    return tautan


def pengelola_tautan(user):
    """ADMIN_RS dan superuser: boleh menonaktifkan tautan unit mana pun, tidak mengaktifkan."""
    return user.is_superuser or getattr(_profil(user), 'role', None) == 'ADMIN_RS'


def ubah_aktif(tautan, aktif, user):
    """Aktifkan atau nonaktifkan tautan. Nilai dikirim tegas, jadi klik ganda tidak membalik."""
    wajib(bisa_catat(user, tautan.unit) or (not aktif and pengelola_tautan(user)))
    if aktif:
        _wajib_unit_aktif(tautan.unit)
        _wajib_aktif(tautan.instrumen)
    if tautan.aktif == aktif:
        return
    with transaction.atomic():
        tautan.aktif = aktif
        tautan.save(update_fields=['aktif'])
        if not aktif:
            ResponSurvei.objects.filter(tautan=tautan).exclude(ip_hash='').update(ip_hash='')
        kata = 'diaktifkan' if aktif else 'dinonaktifkan'
        _audit(user, 'UPDATE', tautan, f'Tautan survei {tautan.unit.code}',
               f'Tautan survei unit {tautan.unit.code} {kata}.')


def hash_ip(ip, unit_id):
    """HMAC-SHA256 alamat IP per unit; IP mentah tidak disimpan."""
    return hmac.new(
        settings.SECRET_KEY.encode(), f'{unit_id}:{ip}'.encode(), hashlib.sha256).hexdigest()


def batas_terlampaui(unit, ip_hash, sekarang=None):
    """Batas satu jam: per hash alamat di unit itu, atau seluruh kiriman publik unit itu."""
    if not ip_hash:
        return False
    sejak = (sekarang or timezone.now()) - JENDELA_BATAS
    baru = ResponSurvei.objects.filter(unit=unit, dibuat_at__gt=sejak)
    return (baru.filter(ip_hash=ip_hash).count() >= BATAS_KIRIMAN
            or baru.filter(mode='PUBLIK').count() >= BATAS_UNIT)


# ── Simpan respons ───────────────────────────────────────────────────────

def _teks(nilai):
    return str(nilai or '').replace('\x00', '').strip()


def _kunci(kunci_kirim):
    if not kunci_kirim:
        return None
    try:
        return uuid.UUID(str(kunci_kirim))
    except ValueError:
        raise SurveiTidakValid(
            'Formulir tidak sah. Muat ulang halaman lalu isi kembali.') from None


def _respons_terkirim(unit, kunci):
    if kunci is None:
        return None
    return ResponSurvei.objects.filter(unit=unit, kunci_kirim=kunci).first()


def _kiriman_ganda(lama, isi, nilai):
    """``lama`` bila isiannya sama persis dengan yang akan disimpan; selain itu ditolak.

    Tanggal pengisian mode PUBLIK diisi server, jadi tidak ikut dibandingkan.
    """
    identitas, tersimpan = bersihkan_identitas(isi['identitas']), dict(lama.identitas)
    if isi['mode'] == 'PUBLIK':
        identitas.pop('tanggal_pengisian', None)
        tersimpan.pop('tanggal_pengisian', None)
    sama = (
        all(getattr(lama, k) == isi[k] for k in ('mode', 'no_rm', 'saran_1', 'saran_2'))
        and tersimpan == identitas
        and dict(lama.jawaban.values_list('butir_id', 'nilai'))
        == {b.pk: n for b, n in nilai.items()})
    if not sama:
        raise IsianBerbeda() from None
    return lama


def _tanggal_periode(mode, identitas, sekarang):
    """Bulan hitungan: tanggal pengisian petugas; selain itu hari ini (WIB)."""
    if mode == 'PETUGAS':
        teks = bersihkan_identitas(identitas).get('tanggal_pengisian')
        if teks:
            return dt.date.fromisoformat(teks)
    return timezone.localtime(sekarang).date()


def _periksa_jawaban(instrumen, jawaban):
    """{butir: nilai}; semua butir wajib, kode asing ditolak."""
    butir = list(instrumen.butir.all())
    if set(jawaban) - {b.kode for b in butir}:
        raise SurveiTidakValid('Jawaban memuat butir yang tidak dikenal.')
    kosong = [b.kode for b in butir if jawaban.get(b.kode) is None]
    if kosong:
        raise SurveiTidakValid(f'Butir belum dijawab: {", ".join(kosong)}.')
    for b in butir:
        nilai = jawaban[b.kode]
        if type(nilai) is not int or not 1 <= nilai <= NILAI_MAKS:
            raise SurveiTidakValid(f'Nilai butir {b.kode} harus 1 sampai {NILAI_MAKS}.')
    return {b: jawaban[b.kode] for b in butir}


def simpan_respons(tautan_atau_unit, jawaban, *, mode, ip_hash='', identitas=None, saran_1='',
                   saran_2='', no_rm='', user=None, instrumen=None, kunci_kirim=None):
    """Simpan satu respons beserta seluruh jawabannya.

    PUBLIK: ``tautan_atau_unit`` adalah TautanSurvei (penentu unit dan instrumen); ``ip_hash``
    wajib; No. RM dan pengguna diabaikan. PETUGAS: ``tautan_atau_unit`` adalah UnitKerja,
    ``instrumen`` wajib, dan ``user`` harus boleh mencatat data unit itu; tanpa batas kiriman.
    ``kunci_kirim`` yang sudah tersimpan mengembalikan respons lama bila isiannya sama;
    isian lain dengan kunci itu ditolak (``IsianBerbeda``).
    """
    kunci = _kunci(kunci_kirim)
    if mode == 'PUBLIK' and isinstance(tautan_atau_unit, TautanSurvei):
        if not ip_hash:
            raise ValueError('Mode PUBLIK wajib membawa ip_hash.')
        tautan = TautanSurvei.objects.select_related('unit', 'instrumen').filter(
            pk=tautan_atau_unit.pk, aktif=True, unit__is_active=True).first()
        if tautan is None:
            raise SurveiTidakValid('Tautan survei tidak aktif.')
        unit, instrumen, user, no_rm = tautan.unit, tautan.instrumen, None, ''
    elif mode == 'PETUGAS' and isinstance(tautan_atau_unit, UnitKerja) and instrumen is not None:
        unit, tautan, ip_hash = tautan_atau_unit, None, ''
        wajib(bisa_catat(user, unit))
        _wajib_unit_aktif(unit)
    else:
        raise SurveiTidakValid('Cara pengisian survei tidak dikenal.')
    _wajib_aktif(instrumen)
    nilai = _periksa_jawaban(instrumen, jawaban)
    no_rm = _teks(no_rm)
    if len(no_rm) > NO_RM_MAKS:
        raise SurveiTidakValid(f'Nomor rekam medis paling panjang {NO_RM_MAKS} karakter.')
    # Bentuk yang disimpan; dipakai juga untuk mengenali kiriman ganda.
    isi = {
        'mode': mode, 'no_rm': no_rm, 'identitas': identitas or {},
        'saran_1': _teks(saran_1)[:SARAN_MAKS], 'saran_2': _teks(saran_2)[:SARAN_MAKS],
    }

    try:
        with transaction.atomic():
            # Baris unit (bukan tautan) dikunci: satu unit bisa punya beberapa tautan aktif.
            # no_key: baris lain yang merujuk unit ini tetap bisa ditulis.
            UnitKerja.objects.select_for_update(no_key=True).get(pk=unit.pk)
            lama = _respons_terkirim(unit, kunci)
            if lama is not None:
                return _kiriman_ganda(lama, isi, nilai)
            sekarang = timezone.now()
            if mode == 'PUBLIK' and batas_terlampaui(unit, ip_hash, sekarang):
                raise BatasTerlampaui(
                    'Terlalu banyak kiriman dari jaringan ini. Coba lagi nanti atau minta bantuan '
                    'petugas ruangan.')
            # Hash hanya diperlukan selama jendela batas. Yang sudah lewat dikosongkan saat unit
            # ini menerima kiriman berikutnya atau tautannya dinonaktifkan; di luar itu tetap ada.
            ResponSurvei.objects.filter(
                unit=unit, dibuat_at__lte=sekarang - JENDELA_BATAS).exclude(ip_hash='').update(
                ip_hash='')
            try:
                with transaction.atomic():
                    respons = ResponSurvei.objects.create(
                        unit=unit, instrumen=instrumen, tautan=tautan, ip_hash=ip_hash,
                        kunci_kirim=kunci, dibuat_oleh=user,
                        tanggal_periode=_tanggal_periode(mode, isi['identitas'], sekarang), **isi)
                    JawabanSurvei.objects.bulk_create(
                        JawabanSurvei(respons=respons, butir=b, nilai=n) for b, n in nilai.items())
            except IntegrityError:
                lama = _respons_terkirim(unit, kunci)
                if lama is not None:
                    return _kiriman_ganda(lama, isi, nilai)
                if kunci is not None and ResponSurvei.objects.filter(kunci_kirim=kunci).exists():
                    raise SurveiTidakValid(
                        'Formulir tidak sah. Muat ulang halaman lalu isi kembali.') from None
                raise
            if mode == 'PETUGAS':
                _audit(user, 'CREATE', respons, f'Respons survei {unit.code}',
                       f'Respons survei unit {unit.code} dicatat bersama petugas.')
    except DatabaseError as galat:
        # Hanya jenis galat dan nama constraint: pesan database bisa memuat isian pasien.
        batasan = getattr(getattr(galat.__cause__, 'diag', None), 'constraint_name', None)
        logger.error('Gagal menyimpan respons survei unit %s: %s %s', unit.pk,
                     type(galat).__name__, batasan or '-')
        raise SimpanGagal(
            'Jawaban belum dapat disimpan. Coba kirim lagi atau minta bantuan petugas '
            'ruangan.') from None
    return respons


# ── Rekap ────────────────────────────────────────────────────────────────

def _periode(tahun, bulan=None):
    """[awal, akhir) tanggal bulan atau tahun itu."""
    if not (TAHUN_MIN <= tahun <= TAHUN_MAKS and (bulan is None or 1 <= bulan <= 12)):
        raise SurveiTidakValid('Bulan atau tahun tidak sah.')
    if bulan is None:
        return dt.date(tahun, 1, 1), dt.date(tahun + 1, 1, 1)
    return dt.date(tahun, bulan, 1), dt.date(tahun + bulan // 12, bulan % 12 + 1, 1)


def _semua_respons(unit_ids, tahun, bulan=None):
    """Seluruh respons periode itu, termasuk yang dikeluarkan."""
    awal, akhir = _periode(tahun, bulan)
    return ResponSurvei.objects.filter(
        unit_id__in=unit_ids, tanggal_periode__gte=awal, tanggal_periode__lt=akhir)


def _respons_dan_jawaban(unit_ids, tahun, bulan=None):
    """(queryset respons yang dihitung, queryset jawabannya). Semua angka lewat sini."""
    respons = _semua_respons(unit_ids, tahun, bulan).filter(dikeluarkan_at__isnull=True)
    return respons, JawabanSurvei.objects.filter(respons__in=respons)


def agregat_butir(unit_ids, tahun, bulan=None):
    """(jumlah respons, baris per butir) untuk beberapa unit; dua kueri."""
    respons, jawaban = _respons_dan_jawaban(unit_ids, tahun, bulan)
    jumlah = respons.count()
    baris = list(jawaban.values('butir__kode', 'butir__variabel', 'butir__teks').annotate(
        n=Count('pk'), total=Sum('nilai'), puas=Count('pk', filter=Q(nilai__gte=4)),
    ).order_by('butir__urutan', 'butir__kode'))
    return jumlah, baris


def _ringkas(baris):
    n = sum(b['n'] for b in baris)
    total = sum(b['total'] for b in baris)
    return {
        'rerata': total / n,
        'indeks': total * 100 / (n * NILAI_MAKS),
        'puas_persen': sum(b['puas'] for b in baris) * 100 / n,
    }


def rekap_survei(unit, tahun, bulan=None):
    """Rekap respons satu unit (tanpa turunannya); indeks None bila belum ada respons."""
    jumlah, baris = agregat_butir([unit.pk], tahun, bulan)
    per_butir, per_variabel = {}, {}
    for b in baris:
        isi = _ringkas([b])
        per_butir[b['butir__kode']] = {k: isi[k] for k in ('rerata', 'puas_persen')}
        per_variabel.setdefault(b['butir__variabel'], []).append(b)
    total = _ringkas(baris) if baris else {'indeks': None, 'puas_persen': None}
    return {
        'per_butir': per_butir,
        'per_variabel': {k: _ringkas(v) for k, v in per_variabel.items()},
        'total': {k: total[k] for k in ('indeks', 'puas_persen')},
        'jumlah_respons': jumlah,
    }


def saran_survei(unit, tahun, bulan=None, batas=100):
    """(saran_1, saran_2) terbaru pada periode itu; hanya untuk yang boleh mencatat (F9-R4)."""
    respons = _respons_dan_jawaban([unit.pk], tahun, bulan)[0].order_by(
        '-tanggal_periode', '-pk')
    return tuple(
        list(respons.exclude(**{f: ''}).values_list(f, flat=True)[:batas])
        for f in ('saran_1', 'saran_2'))


def komposisi(unit, tahun, bulan=None):
    """Jumlah respons menurut cara pengisian, dan yang dikeluarkan."""
    dihitung = Q(dikeluarkan_at__isnull=True)
    return _semua_respons([unit.pk], tahun, bulan).aggregate(
        sendiri=Count('pk', filter=dihitung & Q(mode='PUBLIK')),
        petugas=Count('pk', filter=dihitung & Q(mode='PETUGAS')),
        dikeluarkan=Count('pk', filter=~dihitung))


def ringkasan(unit_ids, tahun):
    """Angka survei setahun untuk Tahap 1; {} bila tidak ada respons."""
    respons, jawaban = _respons_dan_jawaban(unit_ids, tahun)
    jumlah = respons.count()
    if not jumlah:
        return {}
    hasil = {'responden': jumlah, 'indeks': None, 'puas_persen': None}
    if jumlah >= RESPONS_MINIMAL:
        a = jawaban.aggregate(
            n=Count('pk'), total=Sum('nilai'), puas=Count('pk', filter=Q(nilai__gte=4)))
        isi = _ringkas([a])
        hasil.update(indeks=isi['indeks'], puas_persen=isi['puas_persen'])
    return hasil


# ── Daftar respons dan pengeluaran ───────────────────────────────────────

def boleh_mengeluarkan(user, unit):
    """Validator independen: yang ikut mencatat data unit tidak boleh memilih nilainya."""
    return bisa_validasi(user, unit) and not bisa_catat(user, unit)


def daftar_respons(unit, tahun, bulan):
    """Respons satu unit pada periode itu, termasuk yang dikeluarkan, terbaru dulu."""
    return _semua_respons([unit.pk], tahun, bulan).order_by(
        '-tanggal_periode', '-pk').prefetch_related('jawaban')


def indeks_respons(respons):
    nilai = [j.nilai for j in respons.jawaban.all()]
    return sum(nilai) * 100 / (len(nilai) * NILAI_MAKS) if nilai else None


def jumlah_dihitung(unit, tahun, bulan):
    return _respons_dan_jawaban([unit.pk], tahun, bulan)[0].count()


def bulan_terakhir(unit, tahun):
    """Bulan terakhir tahun itu yang punya respons; None bila tidak ada."""
    hari = _semua_respons([unit.pk], tahun).order_by('-tanggal_periode').values_list(
        'tanggal_periode', flat=True).first()
    return hari and hari.month


def _indikator_survei(unit, tahun, bulan):
    """Indikator unit yang capaiannya bulan itu berasal dari survei."""
    return IndikatorMutu.objects.filter(
        unit=unit, pk__in=CatatanIndikator.objects.filter(
            tahun=tahun, bulan=bulan).exclude(jejak_survei='').values('indikator_id'))


def _terkunci(indikator, tahun, bulan):
    """Id indikator yang capaian bulan itu sudah diterima validasi.

    Arti status mengikuti ``validasi``: TERVALIDASI dan MENUNGGU_PENGESAHAN menerima capaian;
    PERLU_KOREKSI (status terburuk) membuka bulan itu lagi, begitu pula validasi yang gugur karena
    nilainya tidak lagi sama.
    """
    indikator = list(indikator)
    status = status_pemicu(indikator, tahun)
    hasil = set()
    for i in indikator:
        nilai = set((status[(i.pk, bulan)] or {}).values())
        if 'PERLU_KOREKSI' not in nilai and nilai & {'TERVALIDASI', 'MENUNGGU_PENGESAHAN'}:
            hasil.add(i.pk)
    return hasil


def bulan_tervalidasi(unit, tahun, bulan):
    """Capaian hasil survei bulan itu sudah diterima validasi."""
    return bool(_terkunci(_indikator_survei(unit, tahun, bulan), tahun, bulan))


def _ubah_pengeluaran(respons, user, alasan):
    """Keluarkan (``alasan`` terisi) atau batalkan (None).

    Urutan kunci: unit, indikator yang diisi dari survei (urut id), respons. Pencatatan capaian
    dan validasi mengunci baris indikator, jadi keduanya tidak menyela pemeriksaan di sini.
    """
    wajib(boleh_mengeluarkan(user, respons.unit))
    hari = respons.tanggal_periode
    with transaction.atomic():
        UnitKerja.objects.select_for_update(no_key=True).get(pk=respons.unit_id)
        list(_indikator_survei(respons.unit, hari.year, hari.month)
             .select_for_update(no_key=True).order_by('pk'))
        tervalidasi = bulan_tervalidasi(respons.unit, hari.year, hari.month)
        r = ResponSurvei.objects.select_for_update().get(pk=respons.pk)
        if (r.dikeluarkan_at is None) == (alasan is None):
            return
        if tervalidasi:
            raise SurveiTidakValid(
                f'Data {BULAN_NAMA[hari.month - 1]} {hari.year} sudah divalidasi; daftar '
                'respons yang dihitung tidak diubah.')
        semula = r.alasan_keluar
        r.dikeluarkan_at = None if alasan is None else timezone.now()
        r.dikeluarkan_oleh = None if alasan is None else user
        r.alasan_keluar = alasan or ''
        r.save(update_fields=['dikeluarkan_at', 'dikeluarkan_oleh', 'alasan_keluar'])
        kata = (f'dikembalikan ke hitungan. Alasan pengeluaran semula: {semula}'
                if alasan is None else f'dikeluarkan dari hitungan. Alasan: {alasan}')
        _audit(user, 'UPDATE', r, f'Respons survei {respons.unit.code}',
               f'Respons survei nomor {r.pk} unit {respons.unit.code} {kata}')


def keluarkan_respons(respons, alasan, user):
    wajib(boleh_mengeluarkan(user, respons.unit))
    alasan = _teks(alasan)
    if not alasan:
        raise SurveiTidakValid('Alasan wajib diisi.')
    if len(alasan) > ALASAN_MAKS:
        raise SurveiTidakValid(f'Alasan paling panjang {ALASAN_MAKS} karakter.')
    _ubah_pengeluaran(respons, user, alasan)


def batalkan_pengeluaran(respons, user):
    _ubah_pengeluaran(respons, user, None)


def kosongkan_saran(respons, user):
    """Hapus teks saran (memuat identitas); tidak bisa dibatalkan, teksnya tidak dicatat."""
    wajib(bisa_catat(user, respons.unit))  # validator tidak melihat teksnya
    with transaction.atomic():
        ResponSurvei.objects.filter(pk=respons.pk).update(saran_1='', saran_2='')
        _audit(user, 'UPDATE', respons, f'Respons survei {respons.unit.code}',
               f'Saran respons survei nomor {respons.pk} unit {respons.unit.code} dikosongkan.')


# ── Umpan indikator mutu ─────────────────────────────────────────────────

def _jejak(numerator, denominator):
    return f'{numerator:.2f}/{denominator:.2f}'


def _boleh_mencatat(user, indikator):
    """Aturan yang sama dengan layar input capaian bulanan (indikator_views)."""
    from akreditasi.indikator_views import _is_manager, inm_qs_for_user  # hindari siklus impor
    if user is None or not getattr(user, 'is_authenticated', False) or not _is_manager(user):
        return False
    return inm_qs_for_user(
        getattr(user, 'profile', None), IndikatorMutu.objects.filter(pk=indikator.pk)).exists()


def _indikator_layak(unit):
    """Indikator unit yang dapat diisi dari survei.

    Indikator yang makin rendah makin baik (arah_target MAX) tidak termasuk.
    """
    return IndikatorMutu.objects.filter(
        unit=unit, aktif=True, tipe_pengukuran='persen', arah_target='MIN',
        pk__in=ProgramIndikator.objects.filter(
            status_penetapan='DISETUJUI').values('indikator_id'),
    ).order_by('kode_indikator')


def indikator_bisa_diisi(unit, user):
    """Indikator unit yang dapat menerima capaian dari survei oleh ``user``."""
    return [i for i in _indikator_layak(unit) if _boleh_mencatat(user, i)]


def _catatan_bulan(indikator, tahun, bulan):
    return CatatanIndikator.objects.select_for_update().filter(
        indikator=indikator, tahun=tahun, bulan=bulan).first()


def _sudah_terisi(nama_bulan, catatan):
    num, den = (localize(x.normalize() if x % 1 else int(x))
                for x in (catatan.nilai_numerator, catatan.nilai_denominator))
    return SurveiTidakValid(
        f'Capaian {nama_bulan} sudah terisi {num}/{den} dan bukan hasil survei yang belum '
        'disunting; tidak ditimpa.')


def angka_bulan(unit, tahun, bulan):
    """Angka capaian bulan itu, atau None bila tidak ada respons.

    Denominator = responden, numerator = indeks/100 x responden (2 desimal), sehingga bulan survei
    berbobot sama dengan jumlah pasiennya dalam capaian setahun dan bagan kendali.
    """
    respons, jawaban = _respons_dan_jawaban([unit.pk], tahun, bulan)
    nilai = jawaban.aggregate(total=Sum('nilai'), n=Count('pk'))
    if not nilai['n']:
        return None
    responden = respons.count()
    numerator = (Decimal(nilai['total'] * responden) / Decimal(nilai['n'] * NILAI_MAKS)).quantize(
        Decimal('0.01'), ROUND_HALF_UP)
    return {
        'responden': responden, 'numerator': numerator,
        'indeks': nilai['total'] * 100 / (nilai['n'] * NILAI_MAKS),
    }


def angka_dilihat(angka):
    """Bentuk teks yang dibawa formulir konfirmasi; hanya dibandingkan, tidak disimpan."""
    return {'responden': str(angka['responden']), 'indeks': f"{angka['indeks']:.4f}"}


def status_susulan(unit, tahun, bulan):
    """(status, id indikator yang dapat dicatat ulang) sejak capaian bulan itu dicatat.

    Status: None (belum pernah dicatat, disunting manual, atau tidak berubah), 'catat', 'kosong'
    (tidak ada respons tersisa), 'valid' (sudah divalidasi), 'berubah' (indikatornya tidak lagi
    dapat diisi). Daftar id hanya terisi pada 'catat' dan sejalan dengan ``catat_ke_indikator``.
    """
    angka = angka_bulan(unit, tahun, bulan)
    kini = _jejak(angka['numerator'], angka['responden']) if angka else ''
    berubah = [
        c.indikator_id for c in CatatanIndikator.objects.filter(
            indikator__unit=unit, tahun=tahun, bulan=bulan).exclude(jejak_survei='')
        if c.jejak_survei == _jejak(c.nilai_numerator, c.nilai_denominator) != kini]
    if not berubah:
        return None, []
    terbuka = set(berubah) - _terkunci(_indikator_survei(unit, tahun, bulan), tahun, bulan)
    if not terbuka:
        return 'valid', []
    if angka is None:
        return 'kosong', []
    layak = [i.pk for i in _indikator_layak(unit) if i.pk in terbuka]
    return ('catat', layak) if layak else ('berubah', [])


def catat_ke_indikator(unit, tahun, bulan, indikator, user, *, pratinjau=False, dilihat=None):
    """Tulis indeks survei satu bulan sebagai capaian (lihat ``angka_bulan``).

    Capaian yang tidak berasal dari survei, sudah disunting manual, atau sudah divalidasi tidak
    ditimpa. ``pratinjau`` menjalankan seluruh pemeriksaan tanpa menulis. ``dilihat`` (lihat
    ``angka_dilihat``) menolak penyimpanan bila angkanya sudah berubah sejak konfirmasi.
    Pencatatan pertama menuntut ``RESPONS_MINIMAL``; pencatatan ulang cukup satu respons.
    """
    wajib(bisa_catat(user, unit) and _boleh_mencatat(user, indikator))
    if bulan is None:  # _periode menerimanya sebagai setahun penuh
        raise SurveiTidakValid('Bulan atau tahun tidak sah.')
    akhir = _periode(tahun, bulan)[1]
    nama_bulan = f'{BULAN_NAMA[bulan - 1]} {tahun}'
    if akhir > timezone.localdate():
        raise SurveiTidakValid(f'Bulan {nama_bulan} belum selesai.')

    with transaction.atomic():
        # Dikunci agar dua pencatatan serentak berurutan.
        indikator = IndikatorMutu.objects.select_for_update(no_key=True).get(pk=indikator.pk)
        if not (indikator.unit_id == unit.pk and indikator.aktif
                and indikator.tipe_pengukuran == 'persen'
                and ProgramIndikator.objects.filter(
                    indikator=indikator, status_penetapan='DISETUJUI').exists()):
            raise SurveiTidakValid(
                'Hanya indikator persentase milik unit ini yang aktif dan sudah disetujui yang '
                'dapat diisi dari survei.')
        if indikator.arah_target == 'MAX':
            raise SurveiTidakValid(
                'Indikator yang makin rendah makin baik tidak dapat diisi dari survei kepuasan.')
        angka = angka_bulan(unit, tahun, bulan)
        if angka is None:
            raise SurveiTidakValid(f'Belum ada respons survei pada {nama_bulan}.')
        if _terkunci([indikator], tahun, bulan):
            raise SurveiTidakValid(
                f'Data {nama_bulan} sudah divalidasi; tidak diubah dari survei.')

        kalimat = KALIMAT_CATATAN.format(angka['responden'])
        catatan = _catatan_bulan(indikator, tahun, bulan)
        baru = catatan is None
        if baru and angka['responden'] < RESPONS_MINIMAL:
            raise SurveiTidakValid(
                f'Capaian dicatat setelah sedikitnya {RESPONS_MINIMAL} responden; '
                f'{nama_bulan} baru {angka["responden"]}.')
        if baru:
            catatan = CatatanIndikator(
                indikator=indikator, tahun=tahun, bulan=bulan, catatan=kalimat)
        else:
            if not catatan.jejak_survei or catatan.jejak_survei != _jejak(
                    catatan.nilai_numerator, catatan.nilai_denominator):
                raise _sudah_terisi(nama_bulan, catatan)
            catatan.catatan = POLA_CATATAN.sub(kalimat, catatan.catatan)
        catatan.indikator = indikator
        catatan.nilai_numerator = angka['numerator']
        catatan.nilai_denominator = angka['responden']
        catatan.jejak_survei = _jejak(catatan.nilai_numerator, catatan.nilai_denominator)
        if pratinjau:
            catatan.angka = angka
            return catatan
        if dilihat is not None and dilihat != angka_dilihat(angka):
            raise AngkaBerubah()
        try:
            with transaction.atomic():
                catatan.save(update_fields=None if baru else [
                    'nilai_numerator', 'nilai_denominator', 'jejak_survei', 'catatan'])
        except IntegrityError:
            # Jalur manual tidak mengunci indikator, jadi barisnya bisa baru saja dibuat.
            ada = _catatan_bulan(indikator, tahun, bulan) if baru else None
            if ada is None:
                raise
            raise _sudah_terisi(nama_bulan, ada)
        _audit(user, 'CREATE' if baru else 'UPDATE', catatan, str(catatan),
               f'Capaian {indikator.kode_indikator} {nama_bulan} dari survei kepuasan: '
               f'{catatan.nilai_numerator}/{catatan.nilai_denominator}.')
    return catatan
