"""Tahap 5: kandidat masalah dari data unit, tautan RCA/FMEA, dan rancangan indikator."""
from django.db import transaction
from django.utils import timezone
from django.utils.formats import localize

from akreditasi.models import AuditLog, Framework, QualityRecord
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import SUMBER_DATA_CHOICES, MasalahUnit, ProgramKerja, TautanSurvei
from akreditasi.proker_services.ai import BATAS_TEKS
from akreditasi.proker_services import kapasitas, survei
from akreditasi.proker_services.evaluasi import DataEvaluasi, evaluasi_periode
from akreditasi.proker_services.insiden import JENIS_BAKU, rekap_insiden
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.risiko_models import IndikatorMutu, RisikoUnit, tingkat_risiko

STATUS_RISIKO_DITUTUP = ('SELESAI',)
SUMBER_VALID = {kode for kode, _ in SUMBER_DATA_CHOICES}
KOLOM_DARI_DATA = ('judul', 'uraian', 'sumber_data', 'data_pendukung')
# Butir survei berrerata di bawah ini menjadi kandidat, bila responsnya cukup.
SURVEI_RERATA_MINIMAL = 3.5
SURVEI_RESPONS_MINIMAL = 5


def _kandidat(jenis, judul, uraian, sumber_data, data_pendukung):
    batas = MasalahUnit._meta.get_field('judul').max_length  # SQLite tidak menegakkan batas
    # Satu baris: peramban mengirim baris baru hidden-input sebagai CRLF, sehingga kunci harus tanpa CR/LF.
    judul = ' '.join(judul.split())[:batas].rstrip()
    return {'jenis': jenis, 'judul': judul, 'uraian': uraian,
            'sumber_data': sumber_data, 'data_pendukung': data_pendukung}


def _kunci(kandidat):
    return f"{kandidat['jenis']}|{kandidat['judul']}"


def kandidat_dokumen(post):
    """Kandidat dari usulan dokumen yang sudah diperiksa pengguna: (kandidat, pesan galat).

    Usulannya tidak disimpan server, jadi isiannya datang dari klien dan diperiksa di sini.
    """
    judul = post.get('judul', '')
    uraian = post.get('uraian', '').replace('\r\n', '\n').strip()
    sumber = post.get('sumber_data', '')
    batas = MasalahUnit._meta.get_field('judul').max_length
    if not judul.strip() or len(' '.join(judul.split())) > batas:
        return None, f'Isi judul masalah, paling banyak {batas} huruf.'
    if len(uraian) > BATAS_TEKS:
        angka = f'{BATAS_TEKS:,}'.replace(',', '.')
        return None, f'Uraian paling banyak {angka} huruf.'
    if sumber not in SUMBER_VALID:
        return None, 'Pilih sumber data dulu.'
    return _kandidat('dokumen', judul, uraian, sumber, ''), ''


def _indikator(S, tahun, tidak_dinilai):
    hasil = []
    daftar = list(IndikatorMutu.objects.filter(unit_id__in=S, aktif=True).order_by('kode_indikator'))
    data = DataEvaluasi(daftar, (tahun,))
    for ind in daftar:
        # Bulan yang dikunci untuk koreksi tidak ikut angka tahunan (P11).
        tahunan = evaluasi_periode(ind, tahun, 'tahunan', data=data)
        capaian, persen, warna = tahunan['capaian'], tahunan['persen'], tahunan['lampu']
        if tahunan['dikunci']:
            tidak_dinilai.append(f'{ind.kode_indikator} - {ind.nama_indikator}')
        if warna in ('KUNING', 'MERAH'):
            dikunci = ', '.join(BULAN_NAMA[b - 1] for b in tahunan['bulan_dikunci'])
            catatan = f' Bulan {dikunci} dikeluarkan karena dikunci untuk koreksi.' if dikunci else ''
            hasil.append(_kandidat(
                'INDIKATOR_MERAH_KUNING', f'Capaian indikator {ind.nama_indikator} belum mencapai target',
                f'Indikator {ind.kode_indikator} berstatus {warna} pada tahun {tahun}.', '1',
                f'Capaian {localize(capaian)} {ind.satuan} dari target {localize(tahunan["target"])} '
                f'({localize(round(persen, 1))}% pencapaian, arah {ind.arah_target}).{catatan}'))
    return hasil


def _insiden(unit, tahun):
    rekap = rekap_insiden(unit, tahun)
    terbanyak = max(JENIS_BAKU, key=lambda j: rekap[j])  # seri: urutan baku (max mengambil yang pertama)
    if rekap[terbanyak] <= 0:
        return []
    rincian = ', '.join(f'{j} {rekap[j]}' for j in JENIS_BAKU)
    return [_kandidat(
        'INSIDEN_TERBANYAK', f'Insiden keselamatan pasien terbanyak: {terbanyak}',
        f'Jenis {terbanyak} paling banyak dilaporkan pada tahun {tahun}.', '8',
        f'Jumlah insiden tahun {tahun}: {rincian}.')]


def _risiko(S, tahun_program, sudah_dibawa):
    """Risiko tinggi yang masih terbuka dan belum diangkat pada program tahun ini atau sesudahnya.

    ``sudah_dibawa``: pk risiko tahun lama milik masalah yang disalin ke program tahun ini, pada
    unit ini atau unit di bawahnya.
    """
    hasil = []
    risiko = RisikoUnit.objects.filter(unit_id__in=S).exclude(
        masalah_unit__program__tahun__gte=tahun_program).exclude(pk__in=sudah_dibawa).exclude(
        status__in=STATUS_RISIKO_DITUTUP).order_by('jenis_risiko', 'pk')
    for r in risiko:
        tingkat = tingkat_risiko(r.skor_inherent)
        if tingkat in ('TINGGI', 'SANGAT_TINGGI'):
            hasil.append(_kandidat(
                'RISIKO_TINGGI', f'Risiko {tingkat.lower().replace("_", " ")}: {r.jenis_risiko}',
                r.deskripsi_risiko, '2',
                f'Skor risiko {r.skor_inherent} (dampak {r.dampak} x probabilitas '
                f'{r.probabilitas}), status {r.status}.'))
    return hasil


def _ep(S, framework):
    rekaman = QualityRecord.objects.filter(unit_id__in=S, score=0).exclude(
        assessment_state='UNASSESSED').select_related('standard_item').order_by(
        'standard_item__code', 'pk')
    if framework is not None:  # kode yang sama di katalog lama berkunci sama dengan yang aktif
        rekaman = rekaman.filter(standard_item__category__framework=framework)
    return [{**_kandidat(
        'EP_SKOR_0', f'EP {r.standard_item.code} belum terpenuhi',
        r.standard_item.description, '5', 'Skor self-assessment 0 (belum terpenuhi).'),
        'ep_id': r.standard_item_id} for r in rekaman]


def _survei(S, tahun, kurang):
    if not survei.TAHUN_MIN <= tahun <= survei.TAHUN_MAKS:
        return []
    jumlah, baris = survei.agregat_butir(S, tahun)
    if jumlah < SURVEI_RESPONS_MINIMAL:
        # Tahun yang sudah lewat hanya disebut bila ada respons; tahun berjalan juga bila unit
        # memang menjalankan survei.
        if jumlah or (tahun >= timezone.localdate().year and TautanSurvei.objects.filter(
                unit_id__in=S, unit__is_active=True, aktif=True, instrumen__aktif=True).exists()):
            kurang.append(jumlah)
        return []
    hasil = []
    for b in baris:
        # Dibandingkan sebagai bilangan bulat terhadap ambang, tanpa pembagian.
        if b['n'] < SURVEI_RESPONS_MINIMAL or b['total'] >= SURVEI_RERATA_MINIMAL * b['n']:
            continue
        kode, teks = b['butir__kode'], b['butir__teks']
        hasil.append(_kandidat(
            'SURVEI_KEPUASAN', f'Kepuasan rendah pada butir {kode}: {teks.partition(":")[0]}',
            teks, '9',
            # Dipotong (bukan dibulatkan) agar 3,499 tidak tampil sebagai 3,5.
            f'Rerata {localize(b["total"] * 100 // b["n"] / 100)} dari 5 '
            f'(batas {localize(SURVEI_RERATA_MINIMAL)}), {b["n"]} respons tahun {tahun}.'))
    return hasil


def _bor(unit, tahun):
    bor = kapasitas.kapasitas_unit(unit, tahun)['bor']['nilai']
    if bor is None or not kapasitas.di_luar_pita('bor', bor):
        return []
    rendah, tinggi = kapasitas.PITA_DEPKES['bor']
    return [_kandidat(
        'BOR_DI_LUAR_PITA', 'BOR di luar pita ideal',
        f'BOR tahun {tahun} berada di luar pita {rendah}-{tinggi}%.', '4',
        f'BOR {localize(bor)}% (pita Depkes {rendah}-{tinggi}%).')]


def kandidat_masalah(program, katalog=None, tidak_dinilai=None, survei_kurang=None):
    """Usulan masalah dari data tahun ``program.tahun - 1``. Tidak menulis DB.

    ``katalog`` (KatalogEP) milik permintaan, agar ``Framework.active()`` tidak dibaca dua kali.
    ``tidak_dinilai`` (list) diisi indikator yang semua angkanya dikunci untuk koreksi.
    ``survei_kurang`` (list) diisi jumlah respons survei bila belum cukup untuk dinilai.
    """
    framework = katalog.framework if katalog else Framework.active()
    tahun = program.tahun - 1
    unit = program.unit
    S = cakupan_ids(unit)
    hasil = []
    tidak_dinilai = [] if tidak_dinilai is None else tidak_dinilai
    survei_kurang = [] if survei_kurang is None else survei_kurang
    asal, dibawa = {}, set()  # satu kueri: kunci asal -> pk masalah terkecil; risiko asal
    for pk, program_id, isian in MasalahUnit.objects.filter(
            program__unit_id__in=S, program__tahun=program.tahun,
    ).order_by('pk').values_list('pk', 'program_id', 'sumber_isian'):
        isian = isian if isinstance(isian, dict) else {}
        if program_id == program.pk and isian.get('kandidat'):
            asal.setdefault(isian['kandidat'], pk)
        jejak = isian.get('asal') or {}
        dibawa.update(jejak.get('risiko_lama') or ())
        if jejak.get('risiko'):
            dibawa.add(jejak['risiko'])
    for bagian in (_indikator(S, tahun, tidak_dinilai), _insiden(unit, tahun),
                   _risiko(S, program.tahun, dibawa), _ep(S, framework),
                   _survei(S, tahun, survei_kurang), _bor(unit, tahun)):
        hasil += sorted(bagian, key=lambda k: k['judul'])  # urutan jenis, lalu judul naik
    for k in hasil:
        k['masalah_id'] = asal.get(_kunci(k))
    return hasil


def jadikan_masalah(program, kandidat, user):
    """Ubah kandidat menjadi MasalahUnit; idempoten menurut asal kandidat. Mengembalikan (masalah, dibuat)."""
    sumber = kandidat.get('sumber_data', '')
    if sumber not in SUMBER_VALID:
        raise ValueError(f'Sumber data tidak valid: {sumber!r}')
    kunci = _kunci(kandidat)
    with transaction.atomic():
        ProgramKerja.objects.select_for_update().get(pk=program.pk)  # serialkan klik ganda
        for masalah in MasalahUnit.objects.filter(program=program).order_by('pk'):
            if (masalah.sumber_isian or {}).get('kandidat') == kunci:
                return masalah, False
        masalah = MasalahUnit.objects.create(
            program=program, judul=kandidat['judul'], sumber_data=sumber,
            uraian=kandidat.get('uraian', ''), data_pendukung=kandidat.get('data_pendukung', ''),
            u=1, s=1, g=1, dampak=1, probabilitas=1,
            sumber_isian={**{kolom: 'AI' for kolom in KOLOM_DARI_DATA}, 'kandidat': kunci})
        if kandidat.get('ep_id'):  # dari kandidat_masalah, bukan dari permintaan
            masalah.ep_terkait.add(kandidat['ep_id'])
        AuditLog.objects.create(
            user=user, aksi='CREATE', model_name='MasalahUnit', object_repr=masalah.judul[:250],
            detail=f'Masalah dari kandidat {kandidat.get("jenis", "")} pada program '
                   f'{program.nomor}.')
    return masalah, True


def tautkan_analisis(masalah, metode, user):
    """Tautkan masalah ke satu RisikoUnit dengan metode RCA atau FMEA; idempoten."""
    if metode not in ('RCA', 'FMEA'):
        raise ValueError(f'Metode analisis tidak valid: {metode!r}')
    if masalah.risiko_id:
        return masalah.risiko
    program = masalah.program
    with transaction.atomic():
        risiko = RisikoUnit.objects.create(
            unit=program.unit, tahun=program.tahun, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko=masalah.judul, masalah=masalah.judul,
            data_pendukung=masalah.data_pendukung,
            deskripsi_risiko=masalah.uraian or masalah.judul,
            dampak=masalah.dampak, probabilitas=masalah.probabilitas,
            strategi_mitigasi='KURANGI', rencana_aksi='Ditentukan melalui analisis ' + metode,
            pj_mitigasi='-', metode_evaluasi=metode, created_by=user)
        masalah.risiko = risiko
        masalah.metode_analisis = metode
        masalah.save(update_fields=['risiko', 'metode_analisis'])
        AuditLog.objects.create(
            user=user, aksi='CREATE', model_name='RisikoUnit', object_repr=risiko.jenis_risiko[:250],
            detail=f'Risiko {metode} dibuat dari masalah program {program.nomor}.')
    return risiko


def rancang_indikator(masalah):
    """Nilai awal form indikator mutu dari masalah."""
    return {'jenis': 'IMU', 'unit': masalah.program.unit_id,
            'nama_indikator': masalah.judul, 'arah_target': 'MIN'}
