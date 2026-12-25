"""Pembuatan program kerja dan tampilan warisan dari program induk."""
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q

from akreditasi.models import AuditLog, Framework, StandardItem
from akreditasi.proker_models import (
    JENIS_PER_JENJANG, KegiatanProker, MasalahUnit, ProgramIndikator, ProgramKerja,
    RencanaTindakLanjut,
)
from akreditasi.proker_akses import bisa_sunting, indikator_dalam_cakupan
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.proker_services.pelaksanaan import ringkasan_uang
from akreditasi.proker_services.penomoran import nomor_berikut
from akreditasi.proker_services.perubahan import (
    IsiDiubah, nama_pengubah, repr_log, sidik_ai, sidik_teks,
)
from akreditasi.proker_services.struktur import cakupan_ids


def tahun_data(program):
    """Tahun data Tahap 1 sampai 5: setahun sebelum tahun program."""
    return program.tahun - 1


# Nama tahap stepper disalin dari kolom "Nama Tahapan" berkas kutipan (baris 61-73).
# Versi ternormalisasi: kapital awal kata, tanpa koma setelah "Pelaksanaan",
# dan "resiko" ditulis "risiko".
TAHAP_STEPPER = (
    (1, 'Pengumpulan Data & Log Insiden'),
    (2, 'Validasi Data & Grading Insiden'),
    (3, 'Agregasi, Analisis Statistik, Benchmarking, & Efisiensi'),
    (4, 'Penyusunan Profil Unit, Latar Belakang, & Tujuan Program'),
    (5, 'Prioritas Masalah (USG & Risiko)'),
    (6, 'Penetapan Indikator Mutu (IMUT) & 20 Elemen Profil'),
    (7, 'Mitigasi Risiko, Perencanaan BSC, Program Kerja, Rincian Kegiatan & RAB'),
    (8, 'Pelaksanaan'),
    (9, 'Evaluasi dan Monitoring (Traffic Light & Evidence Vault), & RCA/RTL'),
    (10, 'Penilaian Kinerja Unit; Bidang Manajemen'),
)

#: Templat isian tiap tahap yang sudah dibangun; tahap lain tampil "Segera tersedia".
#: Fase berikutnya cukup menambah entri.
TAHAP_TEMPLATE = {
    1: 'akreditasi/proker/tahap_data.html',
    2: 'akreditasi/proker/tahap_validasi.html',
    3: 'akreditasi/proker/tahap_analisis.html',
    4: 'akreditasi/proker/_isian_bab.html',
    5: 'akreditasi/proker/tahap_masalah.html',
    6: 'akreditasi/proker/tahap_indikator.html',
    7: 'akreditasi/proker/tahap_kegiatan.html',
    8: 'akreditasi/proker/tahap_pelaksanaan.html',
    9: 'akreditasi/proker/tahap_monev.html',
    10: 'akreditasi/proker/tahap_kinerja.html',
}

#: Isian bab (nama field ProgramKerja) yang boleh disimpan lewat rute isian.
BAB_FIELD = (
    'pendahuluan', 'latar_belakang', 'tujuan_umum', 'tujuan_khusus',
    'cara_melaksanakan', 'evaluasi_pelaporan', 'pencatatan_pelaporan', 'penutup',
)
#: Bab yang diisi pada Tahap 4.
BAB_TAHAP_4 = ('pendahuluan', 'latar_belakang', 'tujuan_umum', 'tujuan_khusus')
#: Bab yang diisi pada Tahap 7, hanya untuk dokumen 11 Bab: (field, apa yang sudah tercetak).
BAB_TAHAP_7 = (
    ('cara_melaksanakan',
     'Bab V sudah mencetak tabel metode dan frekuensi tiap kegiatan; tulis tambahannya saja.'),
    ('evaluasi_pelaporan',
     'Bab IX sudah mencetak evaluasi bulanan tiap tanggal 5 dan evaluasi triwulanan lewat RTM; '
     'tulis tambahannya saja.'),
    ('pencatatan_pelaporan',
     'Bab X sudah mencetak formulir pelaksanaan kegiatan beserta bukti UANG; tulis tambahannya '
     'saja.'),
    ('penutup', 'Bab XI sudah mencetak blok tanda tangan; tulis kalimat penutupnya saja.'),
)


def perbarui_sumber(objek, field, nilai_baru, hash_ai=None, lama=None):
    """Catat asal satu isian yang berubah. True bila ``sumber_isian`` berubah.

    ``hash_ai`` = sidik usulan AI yang dikirim formulir: 'AI' hanya bila sama dengan nilai yang
    disimpan, selain itu 'MANUAL'. Tanpa hash, hanya isian bersumber AI yang menjadi 'MANUAL'.
    ``lama`` untuk pemanggil yang ``objek``-nya sudah terisi nilai baru.
    """
    lama = getattr(objek, field) if lama is None else lama
    if sidik_ai(nilai_baru) == sidik_ai(lama):
        return False
    sumber = dict(objek.sumber_isian or {})
    if hash_ai and nilai_baru.strip() and sidik_ai(nilai_baru) == hash_ai:
        baru = 'AI'
    elif hash_ai or sumber.get(field) == 'AI':
        baru = 'MANUAL'
    else:
        return False
    if sumber.get(field) == baru:
        return False
    sumber[field] = baru
    objek.sumber_isian = sumber
    return True


#: Penutup pesan penolakan isian bab: muat ulang menghapus ketikan, jadi disalin dulu.
SALIN_DULU = (' Tidak ada bab yang disimpan. Salin isian Anda di bawah, lalu buka lagi tahap ini '
              'untuk melihat isi terbaru.')


def simpan_isian(program, isian, sidik, user, hash_ai=None):
    """Simpan isian bab yang benar-benar diubah pengguna; kembalikan daftar kolomnya.

    ``sidik`` {kolom: sidik_teks yang dimuat formulir}; kolom tanpa sidik dianggap diubah.
    Bila salah satu bab yang diubah juga sudah diubah orang lain, tidak ada yang disimpan dan
    ``IsiDiubah`` menyebut bab serta namanya. Status dan hak sunting diperiksa lagi pada baris
    yang terkunci. Tiap bab yang berubah dicatat di AuditLog.
    """
    with transaction.atomic():
        terkini = ProgramKerja.objects.select_for_update().get(pk=program.pk)
        if not bisa_sunting(user, terkini.unit, terkini.status):
            raise IsiDiubah(
                'Program ini tidak lagi dapat Anda ubah: statusnya atau kewenangan Anda berubah '
                'sesudah formulir dimuat.' + SALIN_DULU)
        berubah, bentrok = {}, []
        for kolom, nilai in isian.items():
            tersimpan = sidik_teks(getattr(terkini, kolom))
            dimuat, baru = sidik.get(kolom), sidik_teks(nilai)
            if baru in (tersimpan, dimuat):
                continue
            if dimuat is not None and dimuat != tersimpan:
                bentrok.append(kolom)
            else:
                berubah[kolom] = nilai
        if bentrok:
            raise IsiDiubah(' '.join(
                f'{ProgramKerja._meta.get_field(k).verbose_name} baru saja diubah oleh '
                f'{nama_pengubah(terkini, kolom=k)}.' for k in bentrok) + SALIN_DULU)
        if not berubah:
            return []
        bidang = ['diubah_at']
        for kolom, nilai in berubah.items():
            if perbarui_sumber(terkini, kolom, nilai, (hash_ai or {}).get(kolom)):
                bidang.append('sumber_isian')
            setattr(terkini, kolom, nilai)
            bidang.append(kolom)
            AuditLog.objects.create(
                user=user, aksi='UPDATE', model_name='ProgramKerja',
                object_repr=repr_log(f'{terkini.nomor} {kolom}', terkini.pk),
                detail=f'Isian {ProgramKerja._meta.get_field(kolom).verbose_name} program '
                       f'{terkini.nomor} diubah.')
        terkini.save(update_fields=list(dict.fromkeys(bidang)))
    return list(berubah)


def _ganda(jenis, unit, tahun):
    ada = ProgramKerja.objects.filter(jenis=jenis, unit=unit, tahun=tahun).first()
    return ValidationError(
        'Program kerja untuk unit dan tahun ini sudah ada.', code='ganda',
        params={'pk': ada.pk if ada else None})


def buat_program(unit, tahun, user):
    """Buat program kerja DRAF untuk unit; jenis dari jenjang, induk dari induk_proker."""
    if unit.jenjang_proker is None:
        raise ValueError('Unit belum berjenjang perencanaan')
    jenis = JENIS_PER_JENJANG[unit.jenjang_proker]
    if ProgramKerja.objects.filter(jenis=jenis, unit=unit, tahun=tahun).exists():
        raise _ganda(jenis, unit, tahun)
    induk = None
    if unit.induk_proker_id:
        induk = ProgramKerja.objects.filter(unit_id=unit.induk_proker_id, tahun=tahun).first()
    nama = nama_tampil(user) if user else ''
    try:
        with transaction.atomic():
            program = ProgramKerja.objects.create(
                jenis=jenis, unit=unit, tahun=tahun, nomor=nomor_berikut(jenis, unit, tahun),
                induk=induk, dibuat_oleh=user, nama_penyusun=nama[:200])
            # Program unit anak yang dibuat lebih dulu belum punya induk: adopsi.
            ProgramKerja.objects.filter(
                unit__induk_proker=unit, tahun=tahun, induk__isnull=True,
            ).exclude(pk=program.pk).update(induk=program)
    except IntegrityError:
        raise _ganda(jenis, unit, tahun)
    AuditLog.objects.create(
        user=user, aksi='CREATE', model_name='ProgramKerja', object_repr=program.nomor,
        detail=f'Program kerja {program.get_jenis_display()} {unit.code} tahun {tahun}.')
    return program


#: Program yang boleh menjadi dasar draf tahun berikutnya.
STATUS_BISA_DILANJUTKAN = ('DISETUJUI', 'DITETAPKAN')
PESAN_BELUM_DISETUJUI = (
    'Program tahun berikutnya disiapkan dari program yang sudah disetujui atau ditetapkan.')
#: Isian bab yang ikut ke draf tahun berikutnya.
BAB_DIBAWA = ('tujuan_umum', 'tujuan_khusus')
_KETERANGAN_TAHUN = re.compile(r'Data tahun \d{4} \(program \d{4}\): ')


def program_tahun_berikut_ada(program):
    """Program unit yang sama untuk tahun sesudah ``program``, jenis dan status apa pun."""
    return ProgramKerja.objects.filter(
        unit_id=program.unit_id, tahun=program.tahun + 1).order_by('pk').first()


def _asal(isian):
    """Jejak asal pada ``sumber_isian`` sebuah masalah, atau {}."""
    return (isian or {}).get('asal') or {}


def _terbuka_lewat_asal(program, masalah):
    """pk ``masalah`` yang masalah asalnya (rantai tahun sebelumnya) masih punya RTL terbuka.

    Satu kueri per tingkat tahun; tahun batas selalu turun, jadi penelusuran pasti berhenti.
    """
    rtl_terbuka = RencanaTindakLanjut.objects.filter(
        program_id=OuterRef('program_id'),
        indikator__program_indikator__masalah_id=OuterRef('pk'),
    ).exclude(status='SELESAI')
    telusur = {m.pk: _asal(m.sumber_isian).get('masalah') for m in masalah}
    telusur = {pk: asal for pk, asal in telusur.items() if asal}
    batas, terbuka = program.tahun, set()
    while telusur:
        baris = {pk: sisa for pk, *sisa in MasalahUnit.objects.filter(
            pk__in=set(telusur.values()), program__unit_id=program.unit_id,
            program__tahun__lt=batas,
        ).annotate(buka=Exists(rtl_terbuka)).values_list(
            'pk', 'buka', 'sumber_isian', 'program__tahun')}
        lanjut = {}
        for pk, asal in telusur.items():
            if asal not in baris:
                continue
            buka, isian, _ = baris[asal]
            if buka:
                terbuka.add(pk)
            elif _asal(isian).get('masalah'):
                lanjut[pk] = _asal(isian)['masalah']
        telusur = lanjut
        batas = max((tahun for *_, tahun in baris.values()), default=batas)
    return terbuka


def rencana_siklus(program):
    """Yang akan dibawa ke draf tahun berikutnya. Tidak menulis DB.

    Masalah dibawa bila salah satu indikatornya punya RTL yang belum selesai pada program ini,
    atau RTL masalah asalnya pada tahun sebelumnya masih belum selesai.
    ``rtl_lepas`` = jumlah RTL belum selesai yang tidak terhubung ke masalah mana pun.
    """
    tautan = list(ProgramIndikator.objects.filter(program=program)
                  .select_related('indikator').order_by('pk'))
    rtl = list(RencanaTindakLanjut.objects.filter(program=program)
               .exclude(status='SELESAI').values_list('indikator_id', flat=True))
    terbuka = set(rtl) - {None}
    ids_masalah = {pi.masalah_id for pi in tautan
                   if pi.masalah_id and pi.indikator_id in terbuka}
    semua = list(MasalahUnit.objects.filter(program=program)
                 .prefetch_related('ep_terkait').order_by('pk'))
    ids_masalah |= _terbuka_lewat_asal(program, [m for m in semua if m.pk not in ids_masalah])
    masalah = [m for m in semua if m.pk in ids_masalah]
    ids_masalah = {m.pk for m in masalah}
    bermasalah = {pi.indikator_id for pi in tautan if pi.masalah_id in ids_masalah}
    cakupan = cakupan_ids(program.unit)
    hasil = {'masalah': masalah, 'indikator': [], 'nonaktif': 0, 'luar_cakupan': 0,
             'belum_disetujui': 0, 'masalah_tanpa_rtl': len(semua) - len(masalah),
             'rtl_lepas': sum(1 for i in rtl if i not in bermasalah)}
    for pi in tautan:
        if pi.status_penetapan != 'DISETUJUI':
            hasil['belum_disetujui'] += 1
        elif not pi.indikator.aktif:
            hasil['nonaktif'] += 1
        elif not indikator_dalam_cakupan(pi.indikator, cakupan):
            hasil['luar_cakupan'] += 1
        else:
            hasil['indikator'].append(pi)
    return hasil


def _salin_masalah(lama, program_lama, program_baru):
    """Baris masalah baru dengan jejak asal. Skor USG dan risiko kembali ke nilai awal.

    Risiko dan metode analisisnya milik tahun lama, jadi tidak ditautkan; pk risiko itu hanya
    dicatat di jejak, dan analisis tahun baru membuat risiko baru.
    """
    pendukung = lama.data_pendukung
    if pendukung and not _KETERANGAN_TAHUN.match(pendukung):
        pendukung = (f'Data tahun {tahun_data(program_lama)} (program {program_lama.tahun}): '
                     f'{pendukung}')
    asal = {'masalah': lama.pk, 'program': program_lama.nomor, 'tahun': program_lama.tahun}
    # Salinan dari salinan meneruskan risiko asalnya, juga yang sudah diganti analisis baru.
    jejak = _asal(lama.sumber_isian)
    risiko = lama.risiko_id or jejak.get('risiko')
    if risiko:
        asal['risiko'] = risiko
    risiko_lama = [r for r in (*jejak.get('risiko_lama', ()), jejak.get('risiko'))
                   if r and r != risiko]
    if risiko_lama:
        asal['risiko_lama'] = risiko_lama
    baru = MasalahUnit.objects.create(
        program=program_baru, judul=lama.judul, uraian=lama.uraian, sumber_data=lama.sumber_data,
        data_pendukung=pendukung,
        sumber_isian={**(lama.sumber_isian or {}), 'asal': asal})
    baru.ep_terkait.set(lama.ep_terkait.all())
    return baru


def siapkan_tahun_berikut(program, user):
    """Draf program tahun N+1 dari program yang sudah disetujui; program lama tidak diubah.

    Hasilnya membawa atribut ``dibawa`` (isi ``rencana_siklus``). ``PermissionDenied`` bila
    ``user`` tidak boleh menyunting draf unit itu; ``ValidationError`` berkode ``status`` atau
    ``ganda``; ``ValueError`` bila unitnya nonaktif atau belum berjenjang.
    """
    with transaction.atomic():
        lama = ProgramKerja.objects.select_for_update().get(pk=program.pk)
        unit = lama.unit
        if not bisa_sunting(user, unit, 'DRAF'):
            raise PermissionDenied
        if lama.status not in STATUS_BISA_DILANJUTKAN:
            raise ValidationError(PESAN_BELUM_DISETUJUI, code='status')
        if not unit.is_active:
            raise ValueError('Unit sudah nonaktif')
        ada = program_tahun_berikut_ada(lama)
        if ada is not None:
            raise ValidationError(
                'Program kerja untuk unit dan tahun ini sudah ada.', code='ganda',
                params={'pk': ada.pk})
        rencana = rencana_siklus(lama)
        baru = buat_program(unit, lama.tahun + 1, user)
        sumber = lama.sumber_isian or {}
        baru.sumber_isian = {k: sumber[k] for k in BAB_DIBAWA if k in sumber}
        for kolom in BAB_DIBAWA:
            setattr(baru, kolom, getattr(lama, kolom))
        baru.save(update_fields=[*BAB_DIBAWA, 'sumber_isian', 'diubah_at'])
        salinan = {m.pk: _salin_masalah(m, lama, baru) for m in rencana['masalah']}
        for pi in rencana['indikator']:
            ProgramIndikator.objects.create(
                program=baru, indikator=pi.indikator, masalah=salinan.get(pi.masalah_id))
        AuditLog.objects.create(
            user=user, aksi='CREATE', model_name='ProgramKerja',
            object_repr=repr_log(f'{baru.nomor} dari {lama.nomor}', baru.pk),
            detail=f'Draf tahun {baru.tahun} disiapkan dari {lama.nomor}: {len(salinan)} masalah '
                   f'dan {len(rencana["indikator"])} indikator dibawa.')
    baru.dibawa = rencana
    return baru


def _ambil(pk):
    """Baca program dari DB (bukan salinan di memori) agar warisan selalu terbaru."""
    if pk is None:
        return None
    return ProgramKerja.objects.select_related('unit').filter(pk=pk).first()


def _ep_terkait(program_ids, framework):
    """EP katalog aktif yang tertaut pada masalah atau kegiatan program-program itu."""
    if framework is None:
        return []
    masalah = MasalahUnit.ep_terkait.through.objects.filter(masalahunit__program_id__in=program_ids)
    kegiatan = KegiatanProker.ep_terkait.through.objects.filter(
        kegiatanproker__program_id__in=program_ids)
    return list(StandardItem.objects.filter(
        Q(pk__in=masalah.values('standarditem_id')) | Q(pk__in=kegiatan.values('standarditem_id')),
        category__framework=framework,
    ).order_by('code', 'pk'))


def warisan(program, katalog=None):
    """Tampilan baca-saja warisan dari rantai program induk (L3 -> L2 -> L1).

    ``katalog`` (punya atribut ``framework``) menghindari membaca katalog aktif dua kali."""
    tujuan, regulasi, rantai, terlihat = [], [], [], set()
    ids_regulasi = set()
    induk = _ambil(program.induk_id)
    while induk is not None and induk.pk not in terlihat:
        terlihat.add(induk.pk)
        rantai.append(induk)
        if induk.tujuan_umum.strip():
            tujuan.append({'unit': induk.unit, 'teks': induk.tujuan_umum})
        for berkas in induk.regulasi_acuan.all():
            if berkas.pk not in ids_regulasi:
                ids_regulasi.add(berkas.pk)
                regulasi.append(berkas)
        induk = _ambil(induk.induk_id)
    framework = katalog.framework if katalog is not None else Framework.active()
    return {
        'induk': rantai,
        'tujuan_umum': tujuan,
        'regulasi': regulasi,
        'ep_terkait': _ep_terkait(terlihat | {program.pk}, framework),
        'ringkasan_uang': ringkasan_uang(program),
    }
