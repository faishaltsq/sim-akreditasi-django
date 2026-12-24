"""Validasi data indikator mutu (PMKP 5): pemicu, sampel, pencatatan, pengesahan, dan penguncian.

Pemicu dinilai terhadap periode (tahun, bulan) yang divalidasi. Tiap pemicu dinilai dari
validasi terbarunya; validasi yang pernah dicatat tetap dihitung walaupun pemicunya sudah
hilang (misalnya data dikoreksi), sehingga penguncian hanya dibuka oleh validasi baru.
Hasil lulus (tervalidasi atau menunggu pengesahan) hanya berlaku selama numerator dan
denominator catatan sama dengan yang divalidasi.
"""
import datetime as dt
import random
import secrets
from decimal import ROUND_HALF_UP
from fractions import Fraction

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_jadi_pengumpul, bisa_setujui, bisa_validasi
from akreditasi.proker_models import ValidasiDataIndikator
from akreditasi.proker_services import alur
from akreditasi.proker_services.kapasitas import kunjungan_milik
from akreditasi.proker_services.penomoran import naikkan
from akreditasi.proker_services.program import tahun_data
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu

# Urutan dari yang terburuk; status periode adalah yang terburuk di antara semua pemicunya.
URUTAN_STATUS = ('PERLU_KOREKSI', 'MENUNGGU_PENGESAHAN', 'BELUM_DIVALIDASI', 'TERVALIDASI')
URUTAN_PEMICU = ('BARU', 'PERUBAHAN_DEFINISI', 'LONJAKAN', 'RUTIN')
METODE_PEMICU = {
    'BARU': 'REABSTRAKSI',
    'RUTIN': 'REABSTRAKSI',
    'PERUBAHAN_DEFINISI': 'AUDIT_SILANG',
    'LONJAKAN': 'VERIFIKASI_KASUS',
}
AKURASI_MINIMAL = 90
CATATAN_MINIMAL = 10
_BILANGAN_MAKS = 2147483647
BARIS_KASUS_MAKS = 100
#: Kiriman yang persis sama dari validator yang sama dalam jendela ini dianggap kirim ulang.
JENDELA_KIRIM_ULANG = dt.timedelta(minutes=10)
PESAN_DATA_BERUBAH = 'Data berubah setelah divalidasi. Lakukan validasi ulang.'


class ValidasiDitolak(Exception):
    """Validasi ditolak; pesan siap ditampilkan kepada pengguna."""


def _urutan(tahun, bulan):
    """Nomor bulan berurutan lintas tahun."""
    return tahun * 12 + bulan - 1


def _awal_akhir(tahun, bulan):
    urutan = _urutan(tahun, bulan) + 1
    berikut = dt.date(urutan // 12, urutan % 12 + 1, 1)
    return dt.date(tahun, bulan, 1), berikut - dt.timedelta(days=1)


def peta_catatan(indikator_list, tahun):
    """{indikator_id: {urutan_bulan: CatatanIndikator}} sampai tahun ``tahun`` (satu kueri)."""
    indikator = {i.pk: i for i in indikator_list}
    peta = {pk: {} for pk in indikator}
    for c in CatatanIndikator.objects.filter(indikator_id__in=indikator, tahun__lte=tahun):
        c.indikator = indikator[c.indikator_id]  # agar nilai_capaian tidak memuat ulang
        peta[c.indikator_id][_urutan(c.tahun, c.bulan)] = c
    return peta


def _capaian(catatan):
    """Capaian sebagai pecahan eksak; None bila catatan tidak ada atau denominatornya 0.

    Penyebut pecahan aslinya paling besar 10 digit, jadi limit_denominator memulihkan
    nilai persis dari Decimal ``nilai_capaian`` yang dibulatkan.
    """
    if catatan is None or catatan.nilai_denominator <= 0:
        return None
    return Fraction(catatan.nilai_capaian).limit_denominator(10 ** 10)


def _lonjakan(catatan, urutan):
    """Menyimpang lebih dari 15% relatif dari rerata 3 bulan sebelumnya."""
    nilai = _capaian(catatan.get(urutan))
    sebelum = [_capaian(catatan.get(urutan - n)) for n in (1, 2, 3)]
    if nilai is None or None in sebelum:
        return False
    rerata = sum(sebelum) / 3
    if rerata == 0:
        return nilai > 0
    return abs(nilai - rerata) * 100 > 15 * rerata


def _pemicu(indikator, catatan, tahun, bulan, hari_ini):
    urutan = _urutan(tahun, bulan)
    if urutan not in catatan or _awal_akhir(tahun, bulan)[1] >= hari_ini:
        return []
    hasil = []
    if urutan - min(catatan) < 3:
        hasil.append('BARU')
    if indikator.definisi_diubah_at is not None:
        diubah = timezone.localtime(indikator.definisi_diubah_at)
        if urutan == _urutan(diubah.year, diubah.month) + 1:
            hasil.append('PERUBAHAN_DEFINISI')
    if _lonjakan(catatan, urutan):
        hasil.append('LONJAKAN')
    return hasil


def pemicu_validasi(indikator, tahun, bulan, hari_ini=None):
    """Pemicu validasi wajib untuk periode itu; periode yang belum selesai tidak dinilai."""
    catatan = peta_catatan([indikator], tahun)[indikator.pk]
    return _pemicu(indikator, catatan, tahun, bulan, hari_ini or timezone.localdate())


def ukuran_sampel(populasi):
    """min(populasi, max(ceil(10% x populasi), 30))."""
    return min(populasi, max(-(-populasi // 10), 30))


def akurasi(sesuai, sampel):
    return sesuai * 100 / sampel if sampel else None


def status_dari_akurasi(a):
    return 'TERVALIDASI' if a is not None and a >= AKURASI_MINIMAL else 'PERLU_KOREKSI'


def _nilai(catatan):
    return catatan.nilai_numerator, catatan.nilai_denominator


def catatan_periode(peta, indikator_id, tahun, bulan):
    """Catatan satu periode dari hasil ``peta_catatan``; None bila belum ada."""
    return peta[indikator_id].get(_urutan(tahun, bulan))


def status_pemicu(indikator_list, tahun, peta=None):
    """{(indikator_id, bulan): {pemicu: status}} untuk 12 bulan; None bila belum ada data."""
    indikator_list = list(indikator_list)
    peta = peta_catatan(indikator_list, tahun) if peta is None else peta
    terbaru = {}  # (indikator_id, bulan) -> {pemicu: (status, nilai) validasi terbaru}
    for pk, bulan, pemicu, status, *nilai in ValidasiDataIndikator.objects.filter(
            indikator_id__in=peta, tahun=tahun,
    ).order_by('waktu', 'pk').values_list(
            'indikator_id', 'bulan', 'pemicu', 'status', 'nilai_numerator', 'nilai_denominator'):
        terbaru.setdefault((pk, bulan), {})[pemicu] = (status, tuple(nilai))

    hari_ini = timezone.localdate()
    hasil = {}
    for indikator in indikator_list:
        catatan = peta[indikator.pk]
        for bulan in range(1, 13):
            kunci = (indikator.pk, bulan)
            rekaman = catatan.get(_urutan(tahun, bulan))
            if rekaman is None:
                hasil[kunci] = None
                continue
            per_pemicu = dict.fromkeys(
                _pemicu(indikator, catatan, tahun, bulan, hari_ini), 'BELUM_DIVALIDASI')
            for pemicu, (status, nilai) in terbaru.get(kunci, {}).items():
                if status != 'PERLU_KOREKSI' and nilai != _nilai(rekaman):
                    status = 'BELUM_DIVALIDASI'
                per_pemicu[pemicu] = status
            hasil[kunci] = per_pemicu
    return hasil


def status_periode(per_pemicu):
    """Status satu periode: yang terburuk di antara semua pemicunya."""
    if per_pemicu is None:
        return 'BELUM_ADA_DATA'
    return min(per_pemicu.values(), key=URUTAN_STATUS.index, default='TIDAK_PERLU')


def matriks_validasi(indikator_list, tahun, peta=None):
    """{(indikator_id, bulan): status} untuk 12 bulan; jumlah kueri tetap."""
    return {
        kunci: status_periode(per_pemicu)
        for kunci, per_pemicu in status_pemicu(indikator_list, tahun, peta).items()}


def status_validasi(indikator, tahun, bulan):
    return matriks_validasi([indikator], tahun).get((indikator.pk, bulan), 'BELUM_ADA_DATA')


def periode_dikunci(indikator, tahun, bulan):
    return status_validasi(indikator, tahun, bulan) == 'PERLU_KOREKSI'


def _bilangan(nilai, label):
    if not isinstance(nilai, int) or not 0 <= nilai <= _BILANGAN_MAKS:
        raise ValidasiDitolak(f'{label} wajib diisi dengan bilangan bulat tidak negatif.')
    return nilai


def _baca_kasus(daftar):
    """Rapikan penjelasan kasus; kembalikan (baris, jumlah kasus lengkap).

    Satu baris boleh mewakili ``jumlah`` kasus (bawaan 1); teks ``kasus`` yang sama dihitung sekali.
    """
    salah = ValidasiDitolak('Penjelasan kasus harus berisi nomor kasus, bukti, dan penyebab.')
    if daftar is None:
        daftar = []
    if not isinstance(daftar, (list, tuple)):
        raise salah
    baris, lengkap = [], {}
    for isi in daftar:
        if not isinstance(isi, dict):
            raise salah
        rapi = {k: isi.get(k) or '' for k in ('kasus', 'bukti', 'penyebab')}
        if not all(isinstance(v, str) for v in rapi.values()):
            raise salah
        rapi = {k: v.strip() for k, v in rapi.items()}
        jumlah = isi.get('jumlah')
        if jumlah is None:
            jumlah = 1
        if type(jumlah) is not int or jumlah < 1:
            raise ValidasiDitolak('Jumlah kasus harus berupa bilangan bulat minimal 1.')
        if jumlah > _BILANGAN_MAKS:
            raise ValidasiDitolak('Jumlah kasus melebihi jumlah numerator.')
        if not any(rapi.values()):
            continue
        baris.append(dict(rapi, jumlah=jumlah))
        if all(rapi.values()):
            lengkap.setdefault(rapi['kasus'].casefold(), jumlah)
    if len(baris) > BARIS_KASUS_MAKS:
        raise ValidasiDitolak(
            f'Paling banyak {BARIS_KASUS_MAKS} baris kasus. Gabungkan kasus sejenis dalam satu '
            'baris dan isi jumlahnya.')
    return baris, sum(lengkap.values())


def catat_validasi(indikator, tahun, bulan, *, pemicu, validator, pengumpul, populasi=None,
                   sesuai=None, catatan='', periode_mulai=None, periode_selesai=None,
                   penjelasan_kasus=None, seed_acak=''):
    """Catat satu validasi beserta nomor berita acaranya. Metode dan sampel dihitung di sini.

    Untuk LONJAKAN, ``populasi`` dan ``sesuai`` dari pemanggil diabaikan: keduanya dihitung
    dari numerator periode itu dan dari ``penjelasan_kasus``.
    """
    if pemicu not in METODE_PEMICU:
        raise ValidasiDitolak('Pemicu validasi tidak dikenal.')
    if bulan not in range(1, 13):
        raise ValidasiDitolak('Bulan harus 1 sampai 12.')
    unit = indikator.unit
    if unit is None:
        raise ValidasiDitolak('Indikator belum memiliki unit kerja sehingga tidak dapat divalidasi.')
    if validator is None or not bisa_validasi(validator, unit):
        raise ValidasiDitolak('Validator harus memiliki penugasan aktif sebagai Validator Data.')
    if pengumpul is None or not bisa_jadi_pengumpul(pengumpul, unit):
        raise ValidasiDitolak(
            'Pengumpul data wajib dipilih dari pengumpul data, PJ PMKP, atau kepala unit ini.')
    if validator.pk == pengumpul.pk:
        raise ValidasiDitolak('Validator tidak boleh sama dengan pengumpul data.')

    data = peta_catatan([indikator], tahun)[indikator.pk]
    rekaman = data.get(_urutan(tahun, bulan))
    if rekaman is None:
        raise ValidasiDitolak('Belum ada data indikator pada periode ini.')
    hari_ini = timezone.localdate()
    if _awal_akhir(tahun, bulan)[1] >= hari_ini:
        raise ValidasiDitolak('Periode ini belum selesai, sehingga belum dapat divalidasi.')
    if pemicu != 'RUTIN' and pemicu not in _pemicu(indikator, data, tahun, bulan, hari_ini) \
            and not ValidasiDataIndikator.objects.filter(
                indikator=indikator, tahun=tahun, bulan=bulan, pemicu=pemicu).exists():
        raise ValidasiDitolak('Pemicu ini tidak berlaku untuk periode yang dipilih.')
    # Pengesah = kepala unit induk (jenjang 1: kepalanya sendiri); tanpa itu validasi menggantung.
    if pemicu == 'LONJAKAN' and unit.jenjang_proker != 1 and unit.induk_proker_id is None:
        raise ValidasiDitolak(
            f'Lonjakan unit {unit.name} belum dapat dicatat karena tidak ada unit yang dapat '
            'mengesahkan. Tempatkan unit ini di Struktur Perencanaan terlebih dahulu.')

    catatan = (catatan or '').strip()
    seed_acak = str(seed_acak or '')
    if len(seed_acak) > ValidasiDataIndikator._meta.get_field('seed_acak').max_length:
        raise ValidasiDitolak('Seed acak terlalu panjang.')
    metode = METODE_PEMICU[pemicu]
    kasus = []
    if metode == 'VERIFIKASI_KASUS':
        populasi = sampel = int(rekaman.nilai_numerator.to_integral_value(ROUND_HALF_UP))
        kasus, sesuai = _baca_kasus(penjelasan_kasus)
    else:
        populasi = _bilangan(populasi, 'Populasi')
        sesuai = _bilangan(sesuai, 'Jumlah sesuai')
        if populasi == 0:
            raise ValidasiDitolak('Tidak ada data untuk divalidasi.')
        sampel = populasi if metode == 'AUDIT_SILANG' else ukuran_sampel(populasi)
    if sesuai > sampel:
        raise ValidasiDitolak(f'Jumlah sesuai ({sesuai}) melebihi jumlah sampel ({sampel}).')

    if metode == 'AUDIT_SILANG':
        awal, akhir = _awal_akhir(tahun, bulan)
        if not (periode_mulai and periode_selesai
                and periode_mulai <= awal and periode_selesai >= akhir):
            raise ValidasiDitolak(
                'Audit silang harus mencakup satu bulan kalender penuh pada periode yang divalidasi.')
        if periode_mulai < awal:
            raise ValidasiDitolak(
                'Periode audit silang tidak boleh dimulai sebelum tanggal 1 bulan yang divalidasi.')
        if periode_selesai > hari_ini:
            raise ValidasiDitolak('Periode audit silang tidak boleh berakhir setelah hari ini.')
    else:
        periode_mulai = periode_selesai = None

    if metode != 'VERIFIKASI_KASUS':
        status = status_dari_akurasi(akurasi(sesuai, sampel))
    elif sesuai < populasi:
        status = 'PERLU_KOREKSI'
    else:
        if populasi == 0 and len(catatan) < CATATAN_MINIMAL:
            raise ValidasiDitolak(
                f'Numerator 0: catatan penjelasan wajib diisi, minimal {CATATAN_MINIMAL} karakter.')
        status = 'MENUNGGU_PENGESAHAN'

    isian = dict(
        periode_mulai=periode_mulai, periode_selesai=periode_selesai, populasi=populasi,
        nilai_numerator=rekaman.nilai_numerator,
        nilai_denominator=rekaman.nilai_denominator, sesuai=sesuai, penjelasan_kasus=kasus,
        pengumpul_id=pengumpul.pk, catatan=catatan, seed_acak=seed_acak)
    with transaction.atomic():
        # Kunci indikator agar dua kiriman serentak tidak sama-sama mengambil nomor.
        IndikatorMutu.objects.select_for_update().filter(pk=indikator.pk).first()
        terakhir = ValidasiDataIndikator.objects.filter(
            indikator=indikator, tahun=tahun, bulan=bulan, pemicu=pemicu,
        ).order_by('-waktu', '-pk').first()
        if terakhir is not None and terakhir.validator_id == validator.pk \
                and timezone.now() - terakhir.waktu < JENDELA_KIRIM_ULANG \
                and all(getattr(terakhir, k) == v for k, v in isian.items()):
            return terakhir
        kode = unit.code.upper()
        nomor = f'BAV-{kode}-{tahun}-{naikkan("BAV", kode, tahun):03d}'
        validasi = ValidasiDataIndikator.objects.create(
            indikator=indikator, tahun=tahun, bulan=bulan, pemicu=pemicu, metode=metode,
            sampel=sampel, status=status, validator=validator, nomor_berita_acara=nomor, **isian)
        _audit(validator, 'CREATE', validasi,
               f'Validasi {pemicu} periode {bulan}/{tahun}: {sesuai} dari {sampel} sesuai, '
               f'status {status}.')
    return validasi


def _audit(user, aksi, validasi, detail):
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name='ValidasiDataIndikator',
        object_repr=f'{validasi.nomor_berita_acara} - {validasi.indikator.kode_indikator}'[:250],
        detail=detail)


def sahkan_validasi(validasi, user):
    """Sahkan hasil verifikasi kasus oleh kepala unit induk yang bukan validator atau pengumpulnya."""
    with transaction.atomic():
        terkini = ValidasiDataIndikator.objects.select_for_update().get(pk=validasi.pk)
        unit = terkini.indikator.unit
        if unit is None or not bisa_setujui(user, unit):
            raise ValidasiDitolak('Hanya kepala unit induk yang dapat mengesahkan validasi ini.')
        if user.pk in (terkini.validator_id, terkini.pengumpul_id):
            raise ValidasiDitolak('Pengesah tidak boleh sama dengan validator atau pengumpul data.')
        if terkini.status != 'MENUNGGU_PENGESAHAN':
            raise ValidasiDitolak('Hanya validasi yang menunggu pengesahan yang dapat disahkan.')
        sejenis = ValidasiDataIndikator.objects.filter(
            indikator_id=terkini.indikator_id, tahun=terkini.tahun, bulan=terkini.bulan,
            pemicu=terkini.pemicu)
        if sejenis.order_by('-waktu', '-pk').values_list('pk', flat=True).first() != terkini.pk:
            raise ValidasiDitolak('Sudah ada validasi yang lebih baru untuk periode ini.')
        rekaman = CatatanIndikator.objects.select_for_update().filter(
            indikator_id=terkini.indikator_id, tahun=terkini.tahun, bulan=terkini.bulan).first()
        if rekaman is None or _nilai(rekaman) != (
                terkini.nilai_numerator, terkini.nilai_denominator):
            raise ValidasiDitolak(PESAN_DATA_BERUBAH)
        terkini.status = 'TERVALIDASI'
        terkini.disahkan_oleh = user
        terkini.disahkan_at = timezone.now()
        terkini.save(update_fields=['status', 'disahkan_oleh', 'disahkan_at'])
        _audit(user, 'UPDATE', terkini,
               f'Pengesahan validasi periode {terkini.bulan}/{terkini.tahun}: '
               'MENUNGGU_PENGESAHAN menjadi TERVALIDASI.')
    validasi.status = terkini.status
    validasi.disahkan_oleh = terkini.disahkan_oleh
    validasi.disahkan_at = terkini.disahkan_at


def sampel_acak_rme(indikator, tahun, bulan, seed=None):
    """Sampel acak id kunjungan unit indikator pada bulan itu; dapat diulang dengan seed sama."""
    seed = str(secrets.randbits(64) if seed is None else seed)
    if indikator.unit is None:
        return {'seed': seed, 'kunjungan_ids': []}
    awal, akhir = (
        timezone.make_aware(dt.datetime.combine(t, dt.time.min)) for t in (
            _awal_akhir(tahun, bulan)[0], _awal_akhir(tahun, bulan)[1] + dt.timedelta(days=1)))
    ids = list(kunjungan_milik(cakupan_ids(indikator.unit)).filter(
        tanggal_masuk__gte=awal, tanggal_masuk__lt=akhir,
    ).order_by('pk').values_list('pk', flat=True))
    return {'seed': seed, 'kunjungan_ids': random.Random(seed).sample(ids, ukuran_sampel(len(ids)))}


def indikator_program(program):
    """Indikator program (selain yang ditolak) dan indikator aktif unit dalam cakupan program."""
    return IndikatorMutu.objects.filter(
        Q(pk__in=program.indikator.exclude(status_penetapan='DITOLAK').values('indikator_id'))
        | Q(unit_id__in=cakupan_ids(program.unit), aktif=True),
    ).select_related('unit').order_by('kode_indikator', 'pk')


def riwayat_validasi(indikator_list, tahun, peta=None):
    """Validasi tahun itu, terbaru lebih dulu, ditandai ``data_berubah`` dan ``terbaru``.

    ``data_berubah`` memakai aturan matriks: PERLU_KOREKSI tidak gugur oleh perubahan data.
    ``terbaru`` = validasi terakhir untuk indikator, bulan, dan pemicu yang sama.
    """
    indikator_list = list(indikator_list)
    peta = peta_catatan(indikator_list, tahun) if peta is None else peta
    baris = list(ValidasiDataIndikator.objects.filter(
        indikator_id__in=peta, tahun=tahun,
    ).select_related(
        'indikator', 'indikator__unit', 'validator__profile', 'pengumpul__profile',
        'disahkan_oleh__profile',
    ).order_by('-waktu', '-pk'))
    terlihat = set()
    for v in baris:
        rekaman = peta[v.indikator_id].get(_urutan(v.tahun, v.bulan))
        v.data_berubah = v.status != 'PERLU_KOREKSI' and (
            rekaman is None or (v.nilai_numerator, v.nilai_denominator) != _nilai(rekaman))
        kunci = (v.indikator_id, v.bulan, v.pemicu)
        v.terbaru = kunci not in terlihat
        terlihat.add(kunci)
    return baris


def _periode_berstatus(program, dicari):
    """(status, kode, bulan, tahun) per indikator program dan unit program, urut ``dicari``."""
    if program.jenis != 'RK_UNIT':
        return []
    tahun = tahun_data(program)
    indikator, peta = getattr(program, 'validasi_terbaca', None) or (
        list(indikator_program(program)), None)
    matriks = matriks_validasi(indikator, tahun, peta)
    hasil = []
    for status in dicari:
        for i in indikator:
            bulan = [str(b) for b in range(1, 13) if matriks[(i.pk, b)] == status]
            if bulan:
                hasil.append((status, i.kode_indikator, ', '.join(bulan), tahun))
    return hasil


def baca_data_program(program, tahun=None):
    """(indikator, peta catatan) untuk layar Tahap 2; ``tahun`` = tahun yang ditampilkan.

    Disimpan pada objek program agar peringatan pengajuan di layar yang sama tidak membacanya lagi.
    """
    indikator = list(indikator_program(program))
    # Peta memuat semua tahun sampai batasnya, jadi tahun yang lebih akhir juga mencakup tahun data.
    batas = max(tahun or 0, tahun_data(program))
    program.validasi_terbaca = (indikator, peta_catatan(indikator, batas))
    return program.validasi_terbaca


def pemeriksa_data_tervalidasi(program):
    """Penghalang pengajuan RK-UNIT: capaian yang perlu koreksi atau belum disahkan."""
    keterangan = {
        'PERLU_KOREKSI': 'perlu koreksi dan divalidasi ulang',
        'MENUNGGU_PENGESAHAN': 'masih menunggu pengesahan validasi',
    }
    return [
        f'Data indikator {kode} bulan {bulan} tahun {tahun} {keterangan[status]}.'
        for status, kode, bulan, tahun in _periode_berstatus(program, tuple(keterangan))
    ]


def peringatan_data_belum_divalidasi(program):
    return [
        f'Data indikator {kode} bulan {bulan} tahun {tahun} belum divalidasi.'
        for _, kode, bulan, tahun in _periode_berstatus(program, ('BELUM_DIVALIDASI',))
    ]


alur.daftarkan_pemeriksa(pemeriksa_data_tervalidasi)
alur.daftarkan_peringatan(peringatan_data_belum_divalidasi)
