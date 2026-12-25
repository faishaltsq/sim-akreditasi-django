"""Struktur netral dokumen Program Kerja dan TOR: satu-satunya sumber isi PDF dan docx (F8-R1).

Perender hanya menggambar isi di sini, tanpa kueri; keputusan tata letak yang sama untuk kedua
perender juga ada di sini. Teks isian pengguna dibiarkan apa adanya
(boleh berisi baris baru, ``<``, dan ``&``); escaping tugas perender. Semua angka berasal dari
layanan proker yang juga dipakai layar. Tidak ada uraian insiden atau identitas pasien.

Judul bab dan kalimat baku disalin dari Bab 5 berkas kutipan v5 (baris 196-207).
"""
from dataclasses import dataclass

from django.db.models import prefetch_related_objects
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import RumahSakitProfile
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import ItemRAB, KegiatanProker, TorKegiatan
from akreditasi.proker_services.evaluasi import (
    DataEvaluasi, capaian_tahunan_massal, indikator_dinilai,
)
from akreditasi.proker_services.indikator import indikator_disetujui, target_efektif
from akreditasi.proker_services.insiden import (
    BATAS_LAPOR, JENIS_BAKU, TENGGAT_INVESTIGASI, rata_waktu_lapor, rekap_insiden, rincian_insiden,
)
from akreditasi.proker_services.kapasitas import kapasitas_unit
from akreditasi.proker_services.kegiatan import (
    biaya_tor, jumlah_konsolidasi, matriks_gantt, rab_konsolidasi, total_rab_program,
)
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.proker_services.lampu import lampu, persen_pencapaian
from akreditasi.proker_services.pelaksanaan import UANG
from akreditasi.proker_services.prioritas import semua_prioritas
from akreditasi.proker_services.program import tahun_data, warisan
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.risiko_models import (
    IndikatorMutu, InsidenKeselamatan, RenstraRoadmap, angka_target,
)
from akreditasi.templatetags.akreditasi_tags import rupiah

BAB_11 = (
    'Kop Surat & Identitas Regulasi',
    'Bab I. Pendahuluan',
    'Bab II. Latar Belakang',
    'Bab III. Tujuan Umum & Khusus',
    'Bab IV. Kegiatan Pokok & Rincian',
    'Bab V. Cara Melaksanakan Kegiatan',
    'Bab VI. Sasaran',
    'Bab VII. Jadwal Pelaksanaan (12 Bln)',
    'Bab VIII. Rencana Anggaran Biaya',
    'Bab IX. Evaluasi & Pelaporan',
    'Bab X. Pencatatan & Pelaporan',
    'Bab XI. Penutup & Pengesahan',
)
BELUM_DIISI = 'Belum diisi'
BELUM_ADA_DATA = 'Belum ada data'
TANDA_DRAF = 'DRAF - belum ditetapkan'
TIDAK_BERLAKU = 'Tidak berlaku'
#: Kepala 12 kolom bulan pada tabel Gantt; sel terjadwal berisi TANDA_JADWAL.
BULAN_GANTT = tuple(nama[:3] for nama in BULAN_NAMA)
TANDA_JADWAL = 'X'
#: Paragraf sependek ini (satu baris) dianggap pengantar bagi blok sesudahnya.
PANJANG_PENGANTAR = 120
#: Label sependek ini di atas tabel (mis. kelompok kegiatan) dicetak tebal.
PANJANG_LABEL = 40
#: Kepala tabel yang lebih tinggi dari bagian halaman ini diperlakukan sebagai baris biasa.
KEPALA_MAKS = 1 / 3


@dataclass
class Paragraf:
    teks: str
    #: Selalu sehalaman dengan blok sesudahnya, sepanjang apa pun.
    lekat: bool = False


@dataclass
class Tabel:
    kepala: list[str]
    baris: list[list[str]]
    #: Bagian lebar halaman tiap kolom (jumlahnya 1); None berarti dibagi rata.
    lebar: list[float] | None = None
    #: 'kiri' atau 'kanan' per kolom; None berarti semua rata kiri.
    rata: list[str] | None = None


@dataclass
class TandaTangan:
    peran: str
    nama: str
    #: Tanggal langkah alurnya dalam kata; kosong bila belum terjadi.
    tanggal: str = ''


@dataclass
class Bagian:
    judul: str
    blok: list


@dataclass
class Dokumen:
    judul: str
    nomor: str
    #: rumah_sakit, alamat, kontak, unit, tahun, nomor, tanda (tanda draf atau kosong),
    #: dicetak (kalimat waktu cetak).
    kop: dict
    bagian: list[Bagian]


def periksa_tabel(blok):
    """Bentuk tabel yang salah adalah kesalahan pengembang: gagal jelas, bukan teks hilang."""
    jumlah = len(blok.kepala)
    if not jumlah:
        raise ValueError('Tabel tanpa kepala kolom.')
    for nama in ('lebar', 'rata'):
        nilai = getattr(blok, nama)
        if nilai is not None and len(nilai) != jumlah:
            raise ValueError(f'Tabel {blok.kepala}: {nama} berisi {len(nilai)}, kolom {jumlah}.')
    if blok.rata is not None and not set(blok.rata) <= {'kiri', 'kanan'}:
        raise ValueError(f"Tabel {blok.kepala}: rata hanya 'kiri' atau 'kanan'.")
    for baris in blok.baris:
        if len(baris) != jumlah:
            raise ValueError(f'Tabel {blok.kepala}: baris {baris} berisi {len(baris)} sel, '
                             f'kolom {jumlah}.')


def kolom_bulan(blok):
    """Indeks 12 kolom bulan; kosong bila tabel ini bukan jadwal."""
    kolom = {i for i, judul in enumerate(blok.kepala) if judul in BULAN_GANTT}
    return kolom if len(kolom) == len(BULAN_GANTT) else set()


def peran_paragraf(blok, berikut):
    """'pengantar' (tebal, bersama isinya), 'lekat' (bersama isinya), atau 'isi'."""
    teks = blok.teks
    if blok.lekat:
        return 'lekat'
    if len(teks) <= PANJANG_PENGANTAR and '\n' not in teks:
        if teks.endswith(':') or (isinstance(berikut, Tabel) and len(teks) <= PANJANG_LABEL
                                  and teks != BELUM_DIISI):
            return 'pengantar'
        if isinstance(berikut, Tabel):
            return 'lekat'
    return 'isi'


def sebutan_penanda(nama):
    return f'( {nama} )' if nama else '(..............................)'


def _tabel(kepala, baris, bobot, kanan=()):
    """``kanan``: judul kolom yang rata kanan (angka uang)."""
    total = sum(bobot)
    rata = ['kanan' if judul in kanan else 'kiri' for judul in kepala] if kanan else None
    return Tabel(list(kepala), baris, [b / total for b in bobot], rata)


def _isian(teks):
    return Paragraf(teks if (teks or '').strip() else BELUM_DIISI)


def _angka(nilai):
    """Paling banyak dua desimal, tanpa nol di belakang, berkoma."""
    return f'{nilai:.2f}'.rstrip('0').rstrip('.').replace('.', ',')


def _nilai_indikator(indikator, nilai):
    if nilai is None:
        return '-'
    if indikator.tipe_pengukuran == 'persen':
        return f'{_angka(nilai)}%'
    return f'{_angka(nilai)} {indikator.satuan or ""}'.strip()


def sel_target(indikator, peta, triwulan=0):
    """Isi sel target di semua dokumen (F8-R43); ``triwulan`` 0 berarti target tahunan.

    ``peta`` {(indikator_id, triwulan): nilai} milik satu tahun. Urutan cadangannya sama dengan
    ``target_efektif``, dan angka yang bukan milik periode itu diberi keterangan asalnya.
    """
    nilai, asal = peta.get((indikator.pk, triwulan)), ''
    if nilai is None and triwulan:
        nilai, asal = peta.get((indikator.pk, 0)), ' (tahunan)'
    if nilai is None:
        nilai, asal = indikator.target_nilai, ' (target umum)'
    arah = '<=' if indikator.arah_target == 'MAX' else '>='
    satuan = '%' if indikator.tipe_pengukuran == 'persen' else f' {indikator.satuan}'.rstrip()
    return f'{arah} {angka_target(nilai)}{satuan}{asal}'


def _sebutan_indikator(indikator):
    nonaktif = '' if indikator.aktif else ' (nonaktif)'
    return f'{indikator.kode_indikator} - {indikator.nama_indikator}{nonaktif}'


def _kode_ep(objek):
    return ', '.join(sorted(ep.code for ep in objek.ep_terkait.all())) or '-'


def _rincian(kegiatan):
    return kegiatan.rincian if kegiatan.rincian.strip() else BELUM_DIISI


def _nama_orang(user):
    return nama_tampil(user) if user else ''


class _Bahan:
    """Data yang dipakai lebih dari satu bab, dibaca sekali."""

    def __init__(self, program):
        self.program = program
        self.td = tahun_data(program)
        self.rs = RumahSakitProfile.objects.first()
        self.warisan = warisan(program)
        self.gantt = matriks_gantt(program)
        self.kegiatan = [b['kegiatan'] for b in self.gantt]
        prefetch_related_objects(self.kegiatan, 'ep_terkait', 'program_indikator__indikator')
        self.imut = [pi.indikator for pi in indikator_disetujui(program)]
        self.peta_target = DataEvaluasi(self.imut, (program.tahun,)).target[program.tahun]
        self.id_imut = {i.pk for i in self.imut}

    def indikator_kegiatan(self, kegiatan):
        """Sebutan indikator kegiatan; hanya indikator yang disetujui yang masuk dokumen."""
        pi = kegiatan.program_indikator
        if pi is None or pi.indikator_id not in self.id_imut:
            return '-'
        return _sebutan_indikator(pi.indikator)


def _sampai(tahun):
    """Keterangan judul untuk angka tahun ``tahun``; None bila tahun itu belum mulai."""
    hari_ini = timezone.localdate()
    if tahun > hari_ini.year:
        return None
    if tahun < hari_ini.year:
        return ''
    return f' (data sampai {date_format(hari_ini, "j F Y")})'


def _identitas_dasar(program):
    return [
        ['Nomor Dokumen', program.nomor],
        ['Jenis Dokumen', program.get_jenis_display()],
        ['Unit Kerja', program.unit.name],
        ['Tahun Anggaran', str(program.tahun)],
        ['Revisi', str(program.revisi)],
        ['Status', program.get_status_display()],
    ]


def _identitas(bahan):
    return [_tabel(('Uraian', 'Isi'), _identitas_dasar(bahan.program), (1, 2))]


def _renstra(tahun):
    blok = [Paragraf(f'Renstra tahun {tahun}:')]
    renstra = RenstraRoadmap.objects.filter(tahun=tahun, aktif=True).first()
    if renstra is None:
        return [*blok, Paragraf(BELUM_DIISI)]
    blok.append(Paragraf(f'Isu strategis: {renstra.isu_strategis}'))
    if renstra.sub_tema:
        blok.append(Paragraf(f'Fokus utama: {renstra.sub_tema}'))
    fokus = [[str(f.nomor), f.nama_fokus, f.target_label or '-', f.unit_kerja_label or '-']
             for f in renstra.fokus_items.all()]
    if fokus:
        blok.append(_tabel(
            ('No', 'Fokus', 'Target', 'Penanggung Jawab'), fokus, (1, 6, 2, 3)))
    return blok


def _kapasitas(program, tahun):
    unit = program.unit
    sampai = _sampai(tahun)
    judul = Paragraf(f'Profil kapasitas {unit.name} tahun {tahun}{sampai or ""}:')
    if sampai is None:
        return [judul, Paragraf(BELUM_ADA_DATA)]
    data = kapasitas_unit(unit, tahun)

    def metrik(kunci, satuan):
        isi = data[kunci]
        if isi['nilai'] is None:
            return f'Tidak tersedia ({isi["alasan"]})'
        return f'{_angka(isi["nilai"])}{satuan}'

    baris = [
        ['Tempat tidur aktif saat dokumen dibuat', str(data['tt'])],
        ['BOR', metrik('bor', '%')],
        ['AvLOS', metrik('avlos', ' hari')],
        ['TOI', metrik('toi', ' hari')],
        ['BTO', metrik('bto', ' kali')],
        ['Volume kunjungan', str(data['volume_kunjungan'])],
    ]
    catatan = []
    if data['tanpa_tanggal_keluar']:
        catatan.append(f'{data["tanpa_tanggal_keluar"]} kunjungan selesai tanpa tanggal keluar '
                       'tidak dihitung dalam hari perawatan.')
    ruangan = len(data['ruangan_belum_dipetakan'])
    # Kunjungan di ruangan belum dipetakan tidak dapat diatribusikan lewat tempat tidurnya,
    # jadi catatannya menyertai setiap angka rawat inap unit, dan dokumen rumah sakit.
    if ruangan and (program.jenis == 'PRG_RS' or data['tt'] > 0 or data['hp'] > 0):
        catatan.append(f'{ruangan} ruangan rawat inap di rumah sakit belum dipetakan ke unit '
                       'kerja; tempat tidurnya belum ikut dihitung pada unit mana pun.')
    return [judul, _tabel(('Ukuran', 'Nilai'), baris, (1, 2)),
            *[Paragraf(f'Catatan: {c}') for c in catatan]]


def _pendahuluan(bahan):
    program, rs = bahan.program, bahan.rs
    visi, misi = (rs.visi, rs.misi) if rs else ('', '')
    blok = [
        _isian(program.pendahuluan),
        Paragraf(f'Visi: {visi if visi.strip() else BELUM_DIISI}'),
        Paragraf(f'Misi: {misi if misi.strip() else BELUM_DIISI}'),
        *_renstra(program.tahun),
    ]
    for induk in bahan.warisan['tujuan_umum']:
        blok += [Paragraf(f'Tujuan umum program induk ({induk["unit"].name}):'),
                 Paragraf(induk['teks'])]
    return blok + _kapasitas(program, bahan.td)


def _waktu_lapor(unit, tahun):
    data = rata_waktu_lapor(unit, tahun)
    isi = (BELUM_ADA_DATA if data['jam'] is None
           else f'{_angka(data["jam"])} jam (dari {data["jumlah"]} insiden)')
    blok = [Paragraf(f'Rata-rata waktu lapor insiden: {isi}')]
    if data['negatif']:
        blok.append(Paragraf(
            f'{data["negatif"]} insiden dengan waktu lapor mendahului waktu diketahui tidak '
            'dihitung.'))
    return blok


def _insiden(unit, tahun, ringkasan=False):
    """``ringkasan``: tambahkan jumlah kasus dan rata-rata waktu lapor (lembar RK-UNIT)."""
    sampai = _sampai(tahun)
    blok = [Paragraf(f'Rekapitulasi insiden keselamatan pasien dan K3 {unit.name} tahun '
                     f'{tahun}{sampai or ""}:')]
    if sampai is None:
        return [*blok, Paragraf(BELUM_ADA_DATA)]
    rekap = rekap_insiden(unit, tahun)
    if not any(rekap.values()):
        blok.append(Paragraf(f'Tidak ada insiden tercatat pada tahun {tahun}.'))
        return blok + (_waktu_lapor(unit, tahun) if ringkasan else [])
    nama = dict(InsidenKeselamatan._meta.get_field('grading').choices)
    jenis = [[j, str(rekap[j])] for j in JENIS_BAKU]
    jenis.append(['K3 (pegawai)', 'Tidak tersedia' if rekap['K3'] is None else str(rekap['K3'])])
    blok.append(_tabel(('Jenis insiden', 'Jumlah'), jenis, (2, 1)))
    if ringkasan:
        total = sum(rekap[j] for j in JENIS_BAKU)
        blok.append(Paragraf(f'Jumlah seluruh kasus insiden keselamatan pasien: {total} kasus'))
        blok += _waktu_lapor(unit, tahun)
    if not any(rekap[j] for j in JENIS_BAKU):
        return blok
    rinci = rincian_insiden(unit, tahun)
    bulanan = [[BULAN_NAMA[i], str(n)] for i, n in enumerate(rinci['bulanan'])]
    grading = [[nama.get(pita, 'Belum di-grading'), str(n)] for pita, n in rinci['grading'].items()]
    wajib, dilakukan = rinci['rca_wajib'], rinci['rca_dilakukan']
    return blok + [
        Paragraf(f'Tren bulanan insiden keselamatan pasien tahun {tahun}:'),
        _tabel(('Bulan', 'Jumlah'), bulanan, (2, 1)),
        Paragraf(f'Grading risiko insiden keselamatan pasien tahun {tahun}:'),
        _tabel(('Grading risiko', 'Jumlah'), grading, (2, 1)),
        Paragraf(f'Status RCA insiden bergrading Kuning dan Merah tahun {tahun}:'),
        _tabel(('Status RCA', 'Jumlah'), [
            ['Wajib RCA', str(wajib)], ['Sudah dilakukan', str(dilakukan)],
            ['Belum dilakukan', str(wajib - dilakukan)]], (2, 1)),
    ]


def _indikator_kinerja(program):
    """Indikator aktif milik unit (beserta turunannya) dan milik program, urut kode."""
    daftar = {i.pk: i for i in IndikatorMutu.objects.filter(
        unit_id__in=cakupan_ids(program.unit), aktif=True)}
    daftar.update((i.pk, i) for i in indikator_dinilai(program) if i.aktif)
    return sorted(daftar.values(), key=lambda i: i.kode_indikator)


def _di_bawah_target(program, tahun):
    """Indikator aktif milik unit (beserta turunannya) dan program yang di bawah target."""
    sampai = _sampai(tahun)
    judul = Paragraf(f'Capaian indikator mutu di bawah target tahun {tahun}{sampai or ""}:')
    if sampai is None:
        return [judul, Paragraf(BELUM_ADA_DATA)]
    daftar = _indikator_kinerja(program)
    capaian = capaian_tahunan_massal(daftar, tahun)
    peta = DataEvaluasi(daftar, (tahun,)).target[tahun]
    baris, dinilai, dikunci = [], 0, 0
    for i in daftar:
        nilai, sumber, bulan_dikunci = capaian[i.pk]
        dikunci += bool(bulan_dikunci)
        target = target_efektif(i, tahun, 'tahunan', peta=peta)
        persen = persen_pencapaian(
            None if nilai is None else float(nilai),
            None if target is None else float(target), i.arah_target)
        if persen is None:
            continue
        dinilai += 1
        if lampu(persen) != 'HIJAU':
            manual = ' (dicatat manual)' if sumber == 'MANUAL' else ''
            baris.append([
                _sebutan_indikator(i), _nilai_indikator(i, nilai) + manual, sel_target(i, peta),
                f'{_angka(persen)}%'])
    if baris:
        blok = [judul, _tabel(
            ('Indikator', f'Capaian {tahun}', f'Target {tahun}', 'Pencapaian'), baris,
            (5, 2, 2, 2))]
    elif dinilai:
        blok = [judul, Paragraf(f'Tidak ada indikator di bawah target pada tahun {tahun}.')]
    else:
        blok = [judul, Paragraf(f'Belum ada capaian indikator tahun {tahun} yang dapat dinilai.')]
    if len(daftar) > dinilai:
        blok.append(Paragraf(
            f'{len(daftar) - dinilai} indikator belum dapat dinilai pada tahun {tahun}.'))
    if dikunci:
        blok.append(Paragraf(
            f'{dikunci} indikator memiliki bulan yang dikunci untuk koreksi pada tahun {tahun}; '
            'bulan itu tidak ikut dihitung.'))
    return blok


def _masalah_ber_ep(program):
    prioritas = semua_prioritas(program)
    prefetch_related_objects([b['masalah'] for b in prioritas], 'ep_terkait')
    baris = []
    for b in prioritas:
        masalah = b['masalah']
        if masalah.ep_terkait.all():
            asal = b.get('program_asal', program)
            baris.append([str(len(baris) + 1), masalah.judul, asal.unit.name, _kode_ep(masalah),
                          str(b['usg'])])
    blok = [Paragraf(f'Masalah prioritas program tahun {program.tahun} yang bertaut Elemen '
                     'Penilaian (EP):')]
    if not baris:
        return [*blok, Paragraf(BELUM_DIISI)]
    return [*blok, _tabel(
        ('No', 'Masalah', 'Unit', 'EP STARKES', 'Skor USG'), baris, (1, 6, 3, 3, 2))]


def _latar_belakang(bahan):
    program = bahan.program
    return [
        _isian(program.latar_belakang),
        *_insiden(program.unit, bahan.td),
        *_di_bawah_target(program, bahan.td),
        *_masalah_ber_ep(program),
    ]


def _tujuan(bahan):
    program = bahan.program
    jam = int(BATAS_LAPOR.total_seconds() // 3600)
    blok = [
        Paragraf('Tujuan Umum:'), _isian(program.tujuan_umum),
        Paragraf('Tujuan Khusus:'), _isian(program.tujuan_khusus),
        Paragraf(f'Insiden keselamatan pasien dilaporkan paling lambat {jam // 24} x 24 jam. '
                 f'RCA diselesaikan paling lambat {TENGGAT_INVESTIGASI["MERAH"][0]} hari.'),
    ]
    if bahan.imut:
        baris = [[_sebutan_indikator(i), sel_target(i, bahan.peta_target)]
                 for i in bahan.imut]
        blok.append(_tabel(('Indikator Mutu', f'Target {program.tahun}'), baris, (3, 1)))
    return blok


def _kegiatan_pokok(bahan):
    blok = []
    for kode, label in KegiatanProker.KELOMPOK_CHOICES:
        baris = [
            [str(k.urutan), _rincian(k), k.get_perspektif_display() or '-',
             bahan.indikator_kegiatan(k), k.mitigasi or '-', _kode_ep(k)]
            for k in bahan.kegiatan if k.kelompok == kode]
        if baris:
            blok += [Paragraf(label), _tabel(
                ('No', 'Rincian Kegiatan', 'Perspektif BSC', 'Indikator', 'Mitigasi Risiko',
                 'EP STARKES'), baris, (1, 6, 3, 4, 4, 3))]
    return blok or [Paragraf(BELUM_DIISI)]


def _frekuensi(baris_gantt):
    bulan = [BULAN_NAMA[i] for i, ada in enumerate(baris_gantt['bulan']) if ada]
    if not bulan:
        return 'Belum dijadwalkan'
    if len(bulan) == 12:
        return '12 kali setahun (setiap bulan)'
    return f'{len(bulan)} kali setahun ({", ".join(bulan)})'


def _cara(bahan):
    blok = [_isian(bahan.program.cara_melaksanakan)]
    baris = [
        [str(b['kegiatan'].urutan), _rincian(b['kegiatan']),
         b['kegiatan'].get_metode_display(), _frekuensi(b)]
        for b in bahan.gantt]
    if baris:
        blok.append(_tabel(('No', 'Kegiatan', 'Metode', 'Frekuensi'), baris, (1, 6, 3, 4)))
    return blok


def _sasaran(bahan):
    baris = []
    for i in bahan.imut:
        kegiatan = [
            f'{k.urutan}. {_rincian(k)}' for k in bahan.kegiatan
            if k.program_indikator and k.program_indikator.indikator_id == i.pk]
        baris.append([
            '\n'.join(kegiatan) or 'Belum ada kegiatan', _sebutan_indikator(i),
            *[sel_target(i, bahan.peta_target, tw) for tw in (0, 1, 2, 3, 4)],
            i.periode_analisis or '-'])
    if not baris:
        return [Paragraf(BELUM_DIISI)]
    return [Paragraf(f'Sasaran terukur tahun {bahan.program.tahun}:'), _tabel(
        ('Kegiatan Pokok', 'Indikator', f'Target {bahan.program.tahun}', 'TW I', 'TW II',
         'TW III', 'TW IV', 'Periode Analisis'), baris, (5, 5, 2, 2, 2, 2, 2, 3))]


def _jadwal(bahan):
    if not bahan.gantt:
        return [Paragraf(BELUM_DIISI)]
    baris = [
        [str(b['kegiatan'].urutan), _rincian(b['kegiatan']),
         *[TANDA_JADWAL if ada else '' for ada in b['bulan']], b['pj'] or '-']
        for b in bahan.gantt]
    return [Paragraf(f'Jadwal pelaksanaan tahun {bahan.program.tahun}:'), _tabel(
        ('No', 'Kegiatan', *BULAN_GANTT, 'Penanggung Jawab'), baris, (3, 20, *[3] * 12, 11))]


def _rab_program(bahan):
    program = bahan.program
    if not bahan.kegiatan:
        return [Paragraf(BELUM_DIISI)]
    item = list(ItemRAB.objects.filter(kegiatan__program=program).select_related(
        'kegiatan').order_by('kegiatan__urutan', 'kegiatan_id', 'pk'))
    judul = Paragraf(f'Rencana Anggaran Biaya program ini tahun {program.tahun}:')
    mode = Paragraf(f'Mode anggaran: {program.get_mode_anggaran_display()}')
    if not item:
        if program.mode_anggaran == 'RUTIN':
            return [judul, Paragraf('Kegiatan program ini: Tanpa Biaya Tambahan (Rutin).')]
        return [judul, mode, Paragraf(BELUM_DIISI)]
    # Ada rincian biaya: tidak menyatakan "tanpa biaya", apa pun modenya.
    baris = [
        [str(i.kegiatan.urutan), i.uraian, _angka(i.volume), i.satuan, rupiah(i.harga_satuan),
         rupiah(i.total), i.kode_coa or '-']
        for i in item]
    baris.append(
        ['', 'Total program ini', '', '', '', rupiah(total_rab_program(program)), ''])
    return [judul, mode, _tabel(
        ('No Kegiatan', 'Uraian', 'Volume', 'Satuan', 'Harga Satuan', 'Jumlah', 'Kode COA'),
        baris, (2, 7, 2, 2, 4, 4, 2), kanan=('Harga Satuan', 'Jumlah'))]


def _konsolidasi(program):
    """RAB program unit turunan pada tahun yang sama; kosong bila belum ada programnya."""
    konsolidasi = rab_konsolidasi(program)
    if not konsolidasi:
        return []
    jumlah = jumlah_konsolidasi(konsolidasi)
    baris = [
        [b['unit'].name, b['program'].nomor, b['program'].get_status_display(),
         rupiah(b['total'])]
        for b in konsolidasi]
    baris += [
        ['Total', '', '', rupiah(jumlah['semua'])],
        ['Total yang sudah ditetapkan', '', '', rupiah(jumlah['ditetapkan'])],
    ]
    return [
        Paragraf(f'Konsolidasi RAB unit di bawahnya tahun {program.tahun}:'),
        _tabel(('Unit', 'Nomor Program', 'Status', 'Jumlah'), baris, (5, 4, 2, 3),
               kanan=('Jumlah',))]


def _anggaran(bahan):
    return _rab_program(bahan) + _konsolidasi(bahan.program)


def _evaluasi(bahan):
    return [
        _isian(bahan.program.evaluasi_pelaporan),
        Paragraf('Evaluasi bulanan dilakukan setiap tanggal 5. Evaluasi triwulanan dilakukan '
                 'melalui Rapat Tinjauan Manajemen (RTM) dan dilaporkan berjenjang kepada '
                 'Direktur Utama.'),
    ]


def _pencatatan(bahan):
    uang = list(UANG.values())
    blok = [
        _isian(bahan.program.pencatatan_pelaporan),
        Paragraf('Setiap kegiatan dicatat pada formulir pelaksanaan kegiatan di ARima dengan '
                 f'bukti UANG: {", ".join(uang[:-1])}, dan {uang[-1]}.'),
    ]
    if bahan.kegiatan:
        baris = [[str(k.urutan), _rincian(k), 'Pelaksanaan kegiatan', ', '.join(uang)]
                 for k in bahan.kegiatan]
        blok.append(_tabel(
            ('No', 'Kegiatan', 'Formulir ARima', 'Bukti UANG'), baris, (1, 6, 3, 5)))
    ringkasan = bahan.warisan['ringkasan_uang']
    if ringkasan:
        blok += [
            Paragraf(f'Kelengkapan bukti kegiatan yang sudah dilaksanakan tahun '
                     f'{bahan.program.tahun}{_sampai(bahan.program.tahun) or ""}:'),
            _tabel(('Bukti', 'Kegiatan berbukti'), [list(p) for p in ringkasan.items()], (2, 1))]
    return blok


def _nama_jejak(jejak):
    """Nama saat langkah terjadi; baris lama tanpa salinan memakai akunnya."""
    return jejak.nama_pelaku or _nama_orang(jejak.oleh)


def _jejak_berlaku(program):
    """{aksi: jejak terakhir} sesudah pengembalian atau revisi terakhir."""
    berlaku = {}
    for jejak in program.jejak.select_related('oleh__profile').order_by('waktu', 'pk'):
        if jejak.aksi in ('KEMBALIKAN', 'BUKA_REVISI'):
            berlaku = {}
        else:
            berlaku[jejak.aksi] = jejak
    return berlaku


def _langkah(peran, jejak):
    if jejak is None:
        return TandaTangan(peran, '')
    return TandaTangan(peran, _nama_jejak(jejak),
                       date_format(timezone.localtime(jejak.waktu), 'j F Y'))


def _penyusun(program, ajukan):
    if ajukan:
        return _langkah('Penyusun', ajukan)
    return TandaTangan('Penyusun', program.nama_penyusun or _nama_orang(program.dibuat_oleh))


def _tanda_tangan(program):
    """Blok pengesahan dari jejak yang masih berlaku: sesudah pengembalian atau revisi terakhir.

    Hanya jejak yang dibaca, tidak pernah profil pengguna hari ini.
    """
    berlaku = _jejak_berlaku(program)

    def tanpa(peran):
        return TandaTangan(peran, TIDAK_BERLAKU)

    ajukan = berlaku.get('AJUKAN')
    penyusun = _penyusun(program, ajukan)
    instalasi, bidang = 'Reviewer Instalasi', 'Reviewer Bidang'
    # Pengaju mewakili unitnya sebagai reviewer hanya bila saat itu ia kepala unit.
    kepala = ajukan if ajukan and ajukan.peran_pelaku == 'KEPALA_UNIT' else None
    if program.jenis == 'PRG_INST':
        tengah = [_langkah(instalasi, kepala), _langkah(bidang, berlaku.get('TERUSKAN'))]
    elif program.jenis == 'PRG_BID':
        tengah = [tanpa(instalasi), _langkah(bidang, kepala)]
    else:
        tengah = [tanpa(instalasi), tanpa(bidang)]
    return [penyusun, *tengah, _langkah('Direktur Utama', berlaku.get('TETAPKAN'))]


def _penutup(bahan):
    return [_isian(bahan.program.penutup), *_tanda_tangan(bahan.program)]


def teks_dicetak():
    """Waktu cetak satu berkas (F8-R44); diambil penyusun, sekali per berkas."""
    saat = date_format(timezone.localtime(), 'j F Y H.i')
    return f'Dicetak {saat} WIB. Data dibaca pada waktu itu.'


def _kop(program, rs):
    return {
        'dicetak': teks_dicetak(),
        'rumah_sakit': rs.name if rs else BELUM_DIISI,
        'alamat': ', '.join(filter(None, (rs.alamat, rs.kota))) if rs else '',
        'kontak': ', '.join(filter(None, (rs.telepon, rs.email, rs.website))) if rs else '',
        'unit': program.unit.name,
        'tahun': str(program.tahun),
        'nomor': program.nomor,
        'tanda': '' if program.status == 'DITETAPKAN' else TANDA_DRAF,
    }


def susun_dokumen(program) -> Dokumen:
    """Dokumen Program Kerja 11 Bab (Level 1 sampai 3); RK-UNIT memakai lembar tersendiri."""
    if program.jenis == 'RK_UNIT':
        raise ValueError('RK-UNIT memakai Lembar Rencana Kerja Unit, bukan dokumen 11 Bab.')
    bahan = _Bahan(program)
    nama_unit = 'Rumah Sakit' if program.jenis == 'PRG_RS' else program.unit.name
    penyusun = (
        _identitas, _pendahuluan, _latar_belakang, _tujuan, _kegiatan_pokok, _cara, _sasaran,
        _jadwal, _anggaran, _evaluasi, _pencatatan, _penutup)
    return Dokumen(
        judul=f'Program Kerja {nama_unit} Tahun {program.tahun}', nomor=program.nomor,
        kop=_kop(program, bahan.rs),
        bagian=[Bagian(judul, isi(bahan)) for judul, isi in zip(BAB_11, penyusun, strict=True)])


def _biaya_tor(kegiatan):
    biaya = biaya_tor(kegiatan)
    if biaya['tanpa_biaya']:
        return [Paragraf('Tanpa biaya')]
    if not biaya['item']:
        return [Paragraf(BELUM_DIISI)]
    baris = [
        [i.uraian, _angka(i.volume), i.satuan, rupiah(i.harga_satuan), rupiah(i.total),
         i.kode_coa or '-']
        for i in biaya['item']]
    baris.append(['Total biaya', '', '', '', rupiah(biaya['total']), ''])
    return [_tabel(
        ('Uraian', 'Volume', 'Satuan', 'Harga Satuan', 'Jumlah', 'Kode COA'), baris,
        (7, 2, 2, 4, 4, 2), kanan=('Harga Satuan', 'Jumlah'))]


def susun_tor(kegiatan) -> Dokumen:
    """Kerangka acuan satu kegiatan: tujuh isian TOR (P19). TOR tidak punya persetujuan sendiri,
    jadi tanda draf mengikuti status program."""
    program = kegiatan.program
    tor = TorKegiatan.objects.filter(kegiatan=kegiatan).first() or TorKegiatan()

    def isian(nama):
        return Bagian(
            str(TorKegiatan._meta.get_field(nama).verbose_name), [_isian(getattr(tor, nama))])

    return Dokumen(
        judul=f'Kerangka Acuan (TOR) Kegiatan {kegiatan.urutan} Tahun {program.tahun}',
        nomor=program.nomor, kop=_kop(program, RumahSakitProfile.objects.first()),
        bagian=[
            Bagian('Kegiatan', [Paragraf(_rincian(kegiatan))]),
            *[isian(n) for n in ('latar_belakang', 'tujuan', 'sasaran', 'metode', 'jadwal_teks')],
            Bagian('Biaya (dari RAB)', _biaya_tor(kegiatan)),
            isian('pj'),
        ])
