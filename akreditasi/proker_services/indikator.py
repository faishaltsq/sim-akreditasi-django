"""Penetapan indikator mutu (IMUT) pada program kerja, target bertahap, dan capaian tahunan."""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_akses import bisa_setujui
from akreditasi.proker_models import CapaianTahunanManual, ProgramIndikator, TargetIndikator
from akreditasi.proker_services.alur import CATATAN_MINIMAL, AlurDitolak
from akreditasi.risiko_models import CatatanIndikator

KEPUTUSAN = {'SETUJUI': 'DISETUJUI', 'TOLAK': 'DITOLAK'}
SUDAH_DITETAPKAN = 'Program sudah ditetapkan. Buka revisi untuk mengubah indikator.'
PERIODE = ('triwulan', 'semester', 'tahunan', 'bulanan')
JUMLAH_IMUT_UNIT = 5


def _audit(user, aksi, pi, detail):
    AuditLog.objects.create(
        user=user, aksi=aksi, model_name='ProgramIndikator',
        object_repr=f'{pi.program.nomor} - {pi.indikator.kode_indikator}'[:250], detail=detail)


def usulkan_indikator(program, indikator, masalah=None, user=None):
    """Usulkan indikator pada program; idempoten menurut (program, indikator).

    Usulan yang sebelumnya ditolak kembali menjadi USULAN dan keputusan lamanya dibersihkan;
    catatan penolakan tetap tersimpan di jejak audit. Usulan yang sudah disetujui tidak diubah."""
    with transaction.atomic():
        pi, dibuat = ProgramIndikator.objects.select_for_update().get_or_create(
            program=program, indikator=indikator, defaults={'masalah': masalah})
        if dibuat:
            _audit(user, 'CREATE', pi, f'Indikator {indikator.kode_indikator} diusulkan pada program '
                                       f'{program.nomor}.')
        elif pi.status_penetapan == 'DITOLAK':
            sebelumnya = pi.catatan
            pi.status_penetapan = 'USULAN'
            pi.disetujui_oleh = None
            pi.disetujui_at = None
            pi.catatan = ''
            if masalah is not None:
                pi.masalah = masalah
            pi.save()
            _audit(user, 'UPDATE', pi,
                   f'Indikator {indikator.kode_indikator} diusulkan kembali setelah ditolak. '
                   f'Catatan penolakan sebelumnya: {sebelumnya}')
    return pi


def putuskan_indikator(pi, keputusan, user, catatan=''):
    """Setujui atau tolak usulan indikator; hanya dari status USULAN."""
    if keputusan not in KEPUTUSAN:
        raise ValidationError('Keputusan tidak dikenal; pilih setujui atau tolak.')
    catatan = (catatan or '').strip()
    with transaction.atomic():
        terkini = ProgramIndikator.objects.select_for_update().select_related(
            'program__unit', 'indikator').get(pk=pi.pk)
        if user is None or not bisa_setujui(user, terkini.program.unit):
            raise AlurDitolak('Hanya kepala unit induk yang dapat memutuskan usulan indikator ini.')
        if terkini.program.status == 'DITETAPKAN':
            raise ValidationError(SUDAH_DITETAPKAN)
        if terkini.status_penetapan != 'USULAN':
            raise ValidationError(
                f'Indikator sudah berstatus {terkini.get_status_penetapan_display()}; '
                'hanya usulan yang dapat diputuskan.')
        if keputusan == 'TOLAK' and len(catatan) < CATATAN_MINIMAL:
            raise ValidationError(f'Catatan penolakan wajib diisi, minimal {CATATAN_MINIMAL} karakter.')
        terkini.status_penetapan = KEPUTUSAN[keputusan]
        terkini.disetujui_oleh = user
        terkini.disetujui_at = timezone.now()
        terkini.catatan = catatan
        terkini.save()
        _audit(user, 'UPDATE', terkini,
               f'{keputusan} indikator {terkini.indikator.kode_indikator}: USULAN menjadi '
               f'{terkini.status_penetapan}. Catatan: {catatan}')
    pi.status_penetapan = terkini.status_penetapan
    pi.disetujui_oleh = terkini.disetujui_oleh
    pi.disetujui_at = terkini.disetujui_at
    pi.catatan = terkini.catatan
    return pi


def kembalikan_ke_usulan(pi, user, alasan):
    """Kembalikan indikator DISETUJUI ke USULAN setelah isinya berubah; True bila berubah.

    Memakai transaksi pemanggil bila ada, mengunci barisnya, dan mencatat jejak audit."""
    with transaction.atomic():
        terkini = ProgramIndikator.objects.select_for_update().select_related(
            'program', 'indikator').get(pk=pi.pk)
        if terkini.status_penetapan != 'DISETUJUI':
            return False
        terkini.status_penetapan = 'USULAN'
        terkini.disetujui_oleh = None
        terkini.disetujui_at = None
        terkini.save()
        _audit(user, 'UPDATE', terkini,
               f'Indikator {terkini.indikator.kode_indikator} kembali dari DISETUJUI menjadi USULAN: {alasan}')
    pi.status_penetapan = 'USULAN'
    pi.disetujui_oleh = None
    pi.disetujui_at = None
    return True


def target_berubah(indikator, tahun, tahunan, tw):
    """Apakah target yang diajukan berbeda dari baris TargetIndikator yang ada (dibandingkan sebagai Decimal)."""
    ada = {t.triwulan: t.nilai for t in TargetIndikator.objects.filter(indikator=indikator, tahun=tahun)}
    diajukan = {0: tahunan}
    for nomor, nilai in (tw or {}).items():
        if nilai is not None:
            diajukan[nomor] = nilai
    return {k: Decimal(v) for k, v in ada.items()} != {k: Decimal(v) for k, v in diajukan.items()}


def program_ditetapkan_lain(program, indikator, semua_tahun=False):
    """Nomor program lain yang sudah disetujui atau ditetapkan dan memakai ``indikator`` (F8-R45).

    Target berlaku per tahun, jadi hanya tahun program; ``semua_tahun`` untuk profil, yang tidak
    bertahun.
    """
    baris = ProgramIndikator.objects.filter(
        indikator=indikator, program__status__in=('DISETUJUI', 'DITETAPKAN'))
    if not semua_tahun:
        baris = baris.filter(program__tahun=program.tahun)
    return list(baris.exclude(program=program).exclude(status_penetapan='DITOLAK')
                .order_by('program__nomor').values_list('program__nomor', flat=True))


def indikator_disetujui(program):
    """Indikator program yang sudah disetujui (bahan Tahap 7)."""
    return program.indikator.filter(status_penetapan='DISETUJUI').select_related('indikator')


def _periksa_nilai(indikator, nilai, label):
    if nilai < 0:
        raise ValidationError(f'Target {label} tidak boleh negatif.')
    if indikator.tipe_pengukuran == 'persen' and nilai > 100:
        raise ValidationError(f'Target {label} untuk indikator persentase harus antara 0 dan 100.')


def atur_target(indikator, tahun, tahunan, tw):
    """Simpan target tahunan (triwulan 0) dan target tiap triwulan; nilai None menghapus targetnya."""
    tw = tw or {}
    for nomor in tw:
        if nomor not in (1, 2, 3, 4):
            raise ValidationError('Nomor triwulan harus 1 sampai 4.')
    _periksa_nilai(indikator, tahunan, 'tahunan')
    for nomor, nilai in tw.items():
        if nilai is not None:
            _periksa_nilai(indikator, nilai, f'triwulan {nomor}')
    with transaction.atomic():
        TargetIndikator.objects.update_or_create(
            indikator=indikator, tahun=tahun, triwulan=0, defaults={'nilai': tahunan})
        for nomor, nilai in tw.items():
            if nilai is None:
                TargetIndikator.objects.filter(indikator=indikator, tahun=tahun, triwulan=nomor).delete()
            else:
                TargetIndikator.objects.update_or_create(
                    indikator=indikator, tahun=tahun, triwulan=nomor, defaults={'nilai': nilai})


def _target(indikator, tahun, triwulan, peta):
    if peta is not None:
        return peta.get((indikator.pk, triwulan))
    return TargetIndikator.objects.filter(
        indikator=indikator, tahun=tahun, triwulan=triwulan).values_list('nilai', flat=True).first()


def target_efektif(indikator, tahun, periode, nomor=None, *, peta=None):
    """Target berlaku untuk satu periode: triwulan, lalu tahunan, lalu target_nilai indikator.

    ``peta`` {(indikator_id, triwulan): nilai} milik tahun itu menggantikan kueri per panggilan."""
    if periode not in PERIODE:
        raise ValidationError('Periode tidak dikenal.')
    if periode == 'bulanan':
        if nomor is None or not 1 <= nomor <= 12:
            raise ValidationError('Bulan harus 1 sampai 12.')
        urutan = [(nomor - 1) // 3 + 1, 0]
    elif periode == 'triwulan':
        if nomor not in (1, 2, 3, 4):
            raise ValidationError('Nomor triwulan harus 1 sampai 4.')
        urutan = [nomor, 0]
    else:
        urutan = [0]
    for triwulan in urutan:
        nilai = _target(indikator, tahun, triwulan, peta)
        if nilai is not None:
            return nilai
    return indikator.target_nilai


def capaian_tahun(indikator, tahun):
    """(nilai, sumber): data bulanan bila ada, selain itu capaian manual, selain itu (None, None)."""
    from akreditasi.proker_services.evaluasi import capaian_tahunan_massal  # impor melingkar
    return capaian_tahunan_massal([indikator], tahun)[indikator.pk][:2]


def _nilai_capaian_sah(indikator, nilai):
    """Nilai sebagai Decimal yang muat di kolom (6 digit, 2 desimal), atau ValidationError."""
    try:
        angka = Decimal(str(nilai))
    except InvalidOperation:
        angka = None
    if angka is None or not angka.is_finite():
        raise ValidationError('Nilai capaian harus berupa angka.')
    if angka < 0:
        raise ValidationError('Nilai capaian tidak boleh negatif.')
    if indikator.tipe_pengukuran == 'persen' and angka > 100:
        raise ValidationError('Nilai capaian untuk indikator persentase harus antara 0 dan 100.')
    if angka >= 10000:
        raise ValidationError('Nilai capaian terlalu besar; paling besar 9999,99.')
    if angka != angka.quantize(Decimal('0.01')):
        raise ValidationError('Nilai capaian paling banyak 2 angka desimal.')
    return angka


def simpan_capaian_manual(indikator, tahun, nilai, sumber, user):
    """Catat capaian tahunan tanpa data bulanan; satu baris per (indikator, tahun).

    Ditolak bila tahun itu sudah punya ``CatatanIndikator``."""
    nilai = _nilai_capaian_sah(indikator, nilai)
    sumber = (sumber or '').strip()
    if not sumber:
        raise ValidationError('Sumber capaian wajib diisi.')
    if len(sumber) > CapaianTahunanManual._meta.get_field('sumber').max_length:
        raise ValidationError('Sumber capaian paling banyak 200 karakter.')
    if CatatanIndikator.objects.filter(indikator=indikator, tahun=tahun).exists():
        raise ValidationError(
            f'Capaian {tahun} tidak dapat diisi manual karena sudah ada data bulanan.')
    with transaction.atomic():
        capaian, dibuat = CapaianTahunanManual.objects.select_for_update().get_or_create(
            indikator=indikator, tahun=tahun,
            defaults={'nilai': nilai, 'sumber': sumber, 'dicatat_oleh': user})
        if not dibuat:
            if (capaian.nilai, capaian.sumber) == (nilai, sumber):
                return capaian
            sebelumnya = f' Sebelumnya {capaian.nilai} (sumber: {capaian.sumber}).'
            capaian.nilai, capaian.sumber, capaian.dicatat_oleh = nilai, sumber, user
            capaian.save(update_fields=['nilai', 'sumber', 'dicatat_oleh'])
        AuditLog.objects.create(
            user=user, aksi='CREATE' if dibuat else 'UPDATE', model_name='IndikatorMutu',
            object_repr=f'{indikator.kode_indikator} - {indikator.nama_indikator}'[:250],
            detail=f'Capaian tahunan {tahun} dicatat manual: {nilai} (sumber: {sumber}).'
                   + ('' if dibuat else sebelumnya))
    return capaian
