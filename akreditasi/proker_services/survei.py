"""Survei kepuasan rawat inap: tautan, simpan respons, batas kiriman, rekap, umpan indikator.

Responden adalah pasien: teks saran, No. RM, dan identitas tidak pernah masuk AuditLog atau pesan
galat. Token tautan juga tidak dicatat.
"""
import datetime as dt
import hashlib
import hmac
import logging
import secrets
import uuid

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.formats import localize

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_akses import bisa_catat, wajib
from akreditasi.proker_models import (
    InstrumenSurvei, JawabanSurvei, ProgramIndikator, ResponSurvei, TautanSurvei,
    ValidasiDataIndikator, bersihkan_identitas,
)
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu

logger = logging.getLogger(__name__)

TAHUN_MIN, TAHUN_MAKS = 2000, 2100
BATAS_KIRIMAN = 5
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


def ubah_aktif(tautan, aktif, user):
    """Aktifkan atau nonaktifkan tautan. Nilai dikirim tegas, jadi klik ganda tidak membalik."""
    wajib(bisa_catat(user, tautan.unit))
    if aktif:
        _wajib_unit_aktif(tautan.unit)
        _wajib_aktif(tautan.instrumen)
    if tautan.aktif == aktif:
        return
    with transaction.atomic():
        tautan.aktif = aktif
        tautan.save(update_fields=['aktif'])
        kata = 'diaktifkan' if aktif else 'dinonaktifkan'
        _audit(user, 'UPDATE', tautan, f'Tautan survei {tautan.unit.code}',
               f'Tautan survei unit {tautan.unit.code} {kata}.')


def hash_ip(ip, unit_id):
    """HMAC-SHA256 alamat IP per unit; IP mentah tidak disimpan."""
    return hmac.new(
        settings.SECRET_KEY.encode(), f'{unit_id}:{ip}'.encode(), hashlib.sha256).hexdigest()


def batas_terlampaui(unit, ip_hash, sekarang=None):
    """Sudah ada ``BATAS_KIRIMAN`` respons dari hash ini pada unit itu dalam satu jam terakhir."""
    if not ip_hash:
        return False
    sejak = (sekarang or timezone.now()) - JENDELA_BATAS
    return ResponSurvei.objects.filter(
        unit=unit, ip_hash=ip_hash, dibuat_at__gt=sejak).count() >= BATAS_KIRIMAN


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
            # Hash hanya diperlukan selama jendela batas.
            ResponSurvei.objects.filter(
                unit=unit, dibuat_at__lte=sekarang - JENDELA_BATAS).exclude(ip_hash='').update(
                ip_hash='')
            try:
                with transaction.atomic():
                    respons = ResponSurvei.objects.create(
                        unit=unit, instrumen=instrumen, tautan=tautan, ip_hash=ip_hash,
                        kunci_kirim=kunci, dibuat_oleh=user, **isi)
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
    """[awal, akhir) bulan atau tahun itu menurut WIB (TIME_ZONE)."""
    if not (TAHUN_MIN <= tahun <= TAHUN_MAKS and (bulan is None or 1 <= bulan <= 12)):
        raise SurveiTidakValid('Bulan atau tahun tidak sah.')
    if bulan is None:
        awal, akhir = dt.datetime(tahun, 1, 1), dt.datetime(tahun + 1, 1, 1)
    else:
        awal = dt.datetime(tahun, bulan, 1)
        akhir = dt.datetime(tahun + bulan // 12, bulan % 12 + 1, 1)
    zona = timezone.get_default_timezone()
    return timezone.make_aware(awal, zona), timezone.make_aware(akhir, zona)


def _respons_dan_jawaban(unit_ids, tahun, bulan=None):
    """(queryset respons, queryset jawabannya) pada periode itu."""
    awal, akhir = _periode(tahun, bulan)
    respons = ResponSurvei.objects.filter(
        unit_id__in=unit_ids, dibuat_at__gte=awal, dibuat_at__lt=akhir)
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
    respons = _respons_dan_jawaban([unit.pk], tahun, bulan)[0].order_by('-dibuat_at', '-pk')
    return tuple(
        list(respons.exclude(**{f: ''}).values_list(f, flat=True)[:batas])
        for f in ('saran_1', 'saran_2'))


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


def indikator_bisa_diisi(unit, user):
    """Indikator unit yang dapat menerima capaian dari survei oleh ``user``."""
    calon = IndikatorMutu.objects.filter(
        unit=unit, aktif=True, tipe_pengukuran='persen',
        pk__in=ProgramIndikator.objects.filter(
            status_penetapan='DISETUJUI').values('indikator_id'),
    ).order_by('kode_indikator')
    return [i for i in calon if _boleh_mencatat(user, i)]


def _catatan_bulan(indikator, tahun, bulan):
    return CatatanIndikator.objects.select_for_update().filter(
        indikator=indikator, tahun=tahun, bulan=bulan).first()


def _sudah_terisi(nama_bulan, catatan):
    num, den = (localize(x.normalize() if x % 1 else int(x))
                for x in (catatan.nilai_numerator, catatan.nilai_denominator))
    return SurveiTidakValid(
        f'Capaian {nama_bulan} sudah terisi {num}/{den} dan bukan hasil survei yang belum '
        'disunting; tidak ditimpa.')


def catat_ke_indikator(unit, tahun, bulan, indikator, user):
    """Tulis indeks survei satu bulan sebagai capaian: N = jumlah nilai, D = 5 x jumlah jawaban.

    Capaian yang tidak berasal dari survei, sudah disunting manual, atau sudah divalidasi tidak
    ditimpa.
    """
    wajib(bisa_catat(user, unit) and _boleh_mencatat(user, indikator))
    if bulan is None:  # _periode menerimanya sebagai setahun penuh
        raise SurveiTidakValid('Bulan atau tahun tidak sah.')
    akhir = _periode(tahun, bulan)[1]
    nama_bulan = f'{BULAN_NAMA[bulan - 1]} {tahun}'
    if akhir > timezone.now():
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
        nilai = _respons_dan_jawaban([unit.pk], tahun, bulan)[1].aggregate(
            total=Sum('nilai'), n=Count('pk'))
        if not nilai['n']:
            raise SurveiTidakValid(f'Belum ada respons survei pada {nama_bulan}.')
        if ValidasiDataIndikator.objects.filter(
                indikator=indikator, tahun=tahun, bulan=bulan).exists():
            raise SurveiTidakValid(
                f'Data {nama_bulan} sudah divalidasi; tidak diubah dari survei.')

        catatan = _catatan_bulan(indikator, tahun, bulan)
        baru = catatan is None
        if baru:
            catatan = CatatanIndikator(indikator=indikator, tahun=tahun, bulan=bulan)
        else:
            if not catatan.jejak_survei or catatan.jejak_survei != _jejak(
                    catatan.nilai_numerator, catatan.nilai_denominator):
                raise _sudah_terisi(nama_bulan, catatan)
        catatan.indikator = indikator
        catatan.nilai_numerator = nilai['total']
        catatan.nilai_denominator = nilai['n'] * NILAI_MAKS
        catatan.jejak_survei = _jejak(catatan.nilai_numerator, catatan.nilai_denominator)
        try:
            with transaction.atomic():
                catatan.save(update_fields=None if baru else [
                    'nilai_numerator', 'nilai_denominator', 'jejak_survei'])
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
