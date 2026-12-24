"""Struktur netral dokumen Program Kerja dan TOR: satu-satunya sumber isi PDF dan docx (F8-R1).

Perender hanya menggambar isi di sini, tanpa kueri; keputusan tata letak yang sama untuk kedua
perender juga ada di sini. Teks isian pengguna dibiarkan apa adanya
(boleh berisi baris baru, ``<``, dan ``&``); escaping tugas perender. Semua angka berasal dari
layanan proker yang juga dipakai layar. Tidak ada uraian insiden atau identitas pasien.

Judul bab dan kalimat baku disalin dari Bab 5 berkas kutipan v5 (baris 196-207).
"""
from dataclasses import dataclass

from django.db.models import Prefetch, prefetch_related_objects
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import RumahSakitProfile
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import (
    ItemRAB, KegiatanProker, PelaksanaanKegiatan, ProgramKerja, RencanaTindakLanjut, TorKegiatan,
    ValidasiDataIndikator,
)
from akreditasi.proker_services.evaluasi import (
    STATUS_WAJIB_RTL, DataEvaluasi, capaian_tahunan_massal, daftar_wajib_rtl, evaluasi_periode,
    indikator_dinilai, sel_lampu,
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
from akreditasi.proker_services.pelaksanaan import UANG, ringkasan_uang, teks_sel
from akreditasi.proker_services.prioritas import semua_prioritas
from akreditasi.proker_services.program import tahun_data, warisan
from akreditasi.proker_services.struktur import cakupan_ids
from akreditasi.proker_services.validasi import akurasi, catatan_periode
from akreditasi.risiko_models import (
    _LABEL_JENIS_PROFIL, IndikatorMutu, InsidenKeselamatan, RenstraRoadmap,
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
#: Judul tiga blok lembar RK-UNIT, disalin dari wireframe Bab 6 berkas kutipan (baris 212).
BLOK_A = 'BLOK A — DATA TERVALIDASI & REKAP INSIDEN OTOMATIS'
BLOK_B = 'BLOK B — PRIORITAS MASALAH (USG OTOMATIS) & PENETAPAN IMUT'
BLOK_C = 'BLOK C — KEGIATAN UNIT, JADWAL 12 BULAN & OPSI ANGGARAN'
ROMAWI = ('I', 'II', 'III', 'IV')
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
    #: rumah_sakit, alamat, kontak, unit, tahun, nomor, tanda (tanda draf atau kosong).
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


def _target(indikator, nilai):
    if nilai is None:
        return '-'
    tanda = '<=' if indikator.arah_target == 'MAX' else '>='
    return f'{tanda} {_nilai_indikator(indikator, nilai)}'


def _sebutan_indikator(indikator):
    return f'{indikator.kode_indikator} - {indikator.nama_indikator}'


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

    def target(self, indikator, periode, nomor=None):
        return target_efektif(
            indikator, self.program.tahun, periode, nomor, peta=self.peta_target)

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
                _sebutan_indikator(i), _nilai_indikator(i, nilai) + manual, _target(i, target),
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
        baris = [[_sebutan_indikator(i), _target(i, bahan.target(i, 'tahunan'))]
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
            _target(i, bahan.target(i, 'tahunan')),
            *[_target(i, bahan.target(i, 'triwulan', tw)) for tw in (1, 2, 3, 4)],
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


def _kop(program, rs):
    return {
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


# ------------------------------------------------------------- Lembar RK-UNIT


def _diwarisi(bahan):
    """Program induk, tujuan umum, regulasi acuan, dan EP terkait (panel kiri layar)."""
    program, warisan_ = bahan.program, bahan.warisan
    induk, terlihat = program.induk, set()
    baris = []
    while induk is not None and induk.pk not in terlihat:
        terlihat.add(induk.pk)
        baris.append([induk.nomor, induk.unit.name, induk.get_status_display()])
        induk = ProgramKerja.objects.select_related('unit').filter(pk=induk.induk_id).first()
    blok = [Paragraf('Program induk:')]
    blok.append(_tabel(('Nomor Program', 'Unit', 'Status'), baris, (4, 5, 2))
                if baris else Paragraf(BELUM_DIISI))
    blok.append(Paragraf('Tujuan umum program induk:'))
    blok += [Paragraf(f'{t["unit"].name}: {t["teks"]}') for t in warisan_['tujuan_umum']] or [
        Paragraf(BELUM_DIISI)]
    regulasi = {f.pk: f.file_name for f in [*program.regulasi_acuan.all(), *warisan_['regulasi']]}
    blok.append(Paragraf('Regulasi acuan:'))
    blok += [Paragraf(f'- {nama}') for nama in regulasi.values()] or [Paragraf(BELUM_DIISI)]
    ep = ', '.join(e.code for e in warisan_['ep_terkait'])
    blok.append(Paragraf(f'EP STARKES terkait: {ep or BELUM_DIISI}'))
    uang = ringkasan_uang(program.induk) if program.induk else {}
    blok.append(Paragraf('Checklist Bukti (UANG) program induk:'))
    blok.append(_tabel(('Bukti', 'Kegiatan berbukti'), [list(p) for p in uang.items()], (2, 1))
                if uang else Paragraf(BELUM_ADA_DATA))
    return blok


def _status_validasi_bulan(data, indikator, tahun):
    status = [data.kunci[tahun][(indikator.pk, b)] for b in range(1, 13)]
    jumlah = (
        (status.count('TERVALIDASI'), 'tervalidasi'),
        (status.count('PERLU_KOREKSI'), 'dikunci untuk koreksi'),
        (status.count('MENUNGGU_PENGESAHAN') + status.count('BELUM_DIVALIDASI'),
         'belum selesai divalidasi'),
    )
    return ', '.join(f'{n} {sebutan}' for n, sebutan in jumlah if n) or 'Tidak ada bulan wajib validasi'


def _validasi_terakhir(data, validasi):
    """Sebutan berita acara selesai terakhir satu indikator, dengan akurasi sampelnya."""
    if validasi is None:
        return 'Belum divalidasi'
    periode = f'({BULAN_NAMA[validasi.bulan - 1]} {validasi.tahun})'
    catatan = catatan_periode(data.peta, validasi.indikator_id, validasi.tahun, validasi.bulan)
    # Sama dengan layar Tahap 2: validasi atas angka yang sudah berubah tidak berlaku lagi.
    if validasi.status == 'TERVALIDASI' and (catatan is None or (
            catatan.nilai_numerator, catatan.nilai_denominator) != (
            validasi.nilai_numerator, validasi.nilai_denominator)):
        return f'Belum divalidasi ulang, data berubah {periode}'
    nilai = akurasi(validasi.sesuai, validasi.sampel)
    sampel = '' if nilai is None else f', akurasi sampel {nilai:.2f}%'.replace('.', ',')
    return f'{validasi.get_status_display()}{sampel} {periode}'


def _capaian_tervalidasi(program, tahun):
    sampai = _sampai(tahun)
    judul = Paragraf(f'Capaian indikator mutu dan status validasi data tahun {tahun}{sampai or ""}:')
    if sampai is None:
        return [judul, Paragraf(BELUM_ADA_DATA)]
    daftar = _indikator_kinerja(program)
    if not daftar:
        return [judul, Paragraf(BELUM_DIISI)]
    capaian = capaian_tahunan_massal(daftar, tahun)
    data = DataEvaluasi(daftar, (tahun,))
    terakhir = {v.indikator_id: v for v in ValidasiDataIndikator.objects.filter(
        indikator_id__in=data.peta, tahun=tahun, status__in=('TERVALIDASI', 'PERLU_KOREKSI'),
    ).order_by('waktu', 'pk')}
    baris = []
    for i in daftar:
        nilai, sumber, _ = capaian[i.pk]
        manual = ' (dicatat manual)' if sumber == 'MANUAL' else ''
        baris.append([
            _sebutan_indikator(i),
            BELUM_ADA_DATA if nilai is None else _nilai_indikator(i, nilai) + manual,
            _target(i, target_efektif(i, tahun, 'tahunan', peta=data.target[tahun])),
            _status_validasi_bulan(data, i, tahun),
            _validasi_terakhir(data, terakhir.get(i.pk))])
    return [judul, _tabel(
        ('Indikator', f'Capaian {tahun}', f'Target {tahun}', 'Status Validasi (bulan)',
         'Validasi Terakhir'), baris, (5, 2, 2, 4, 4))]


def _blok_a(bahan):
    return _capaian_tervalidasi(bahan.program, bahan.td) + _insiden(
        bahan.program.unit, bahan.td, ringkasan=True)


def _blok_b(bahan):
    program = bahan.program
    prioritas = semua_prioritas(program)
    prefetch_related_objects([b['masalah'] for b in prioritas], 'ep_terkait')
    blok = [Paragraf(f'Prioritas masalah tahun {program.tahun}:')]
    if prioritas:
        blok.append(_tabel(
            ('Peringkat', 'Masalah', 'U', 'S', 'G', 'Skor USG', 'EP STARKES'),
            [[str(n), b['masalah'].judul, *[
                '-' if v is None else str(v)
                for v in (b['masalah'].u, b['masalah'].s, b['masalah'].g)],
              str(b['usg']), _kode_ep(b['masalah'])] for n, b in enumerate(prioritas, 1)],
            (2, 8, 1, 1, 1, 2, 3)))
    else:
        blok.append(Paragraf(BELUM_DIISI))
    blok.append(Paragraf(f'Indikator mutu (IMUT) yang ditetapkan tahun {program.tahun}:'))
    if not bahan.imut:
        return [*blok, Paragraf(BELUM_DIISI)]
    baris = [
        [_LABEL_JENIS_PROFIL.get(i.jenis_standar, '-'), _sebutan_indikator(i),
         _target(i, bahan.target(i, 'tahunan')),
         *[_target(i, bahan.target(i, 'triwulan', tw)) for tw in (1, 2, 3, 4)]]
        for i in bahan.imut]
    return [*blok, _tabel(
        ('Jenis IMUT', 'Judul', f'Target {program.tahun}', 'TW I', 'TW II', 'TW III', 'TW IV'),
        baris, (3, 8, 3, 2, 2, 2, 2))]


def _opsi_anggaran(bahan):
    program = bahan.program
    if not bahan.kegiatan:
        return Paragraf(f'Opsi Anggaran: {BELUM_DIISI}')
    # Ada rincian biaya: tidak menyatakan "tanpa biaya", apa pun modenya.
    if ItemRAB.objects.filter(kegiatan__program=program).exists():
        isi = f'Usulan RAB Unit: {rupiah(total_rab_program(program))} (rincian pada lampiran)'
    elif program.mode_anggaran == 'RUTIN':
        isi = 'Tanpa Biaya Tambahan (Rutin)'
    else:
        isi = f'Usulan RAB Unit: {BELUM_DIISI}'
    return Paragraf(f'Opsi Anggaran: {isi}')


def _perihal_rtl(pemicu, indikator, insiden):
    """Sebutan pemicu di kertas: tanpa nomor, lokasi, atau uraian insiden."""
    if insiden is not None:
        grading = insiden.get_grading_display() if insiden.grading else 'belum di-grading'
        return (f'Insiden {insiden.jenis_insiden}, '
                f'{date_format(insiden.tanggal_kejadian, "j F Y")}, grading {grading}')
    if indikator is not None:
        return _sebutan_indikator(indikator)
    return dict(RencanaTindakLanjut.PEMICU_CHOICES)[pemicu]


def _periode_rtl(tahun, bulan):
    return f'{BULAN_NAMA[bulan - 1]} {tahun}' if bulan else str(tahun)


def _tabel_rtl(daftar):
    baris = []
    for r in daftar:
        akar = r.akar_masalah if isinstance(r.akar_masalah, list) else []
        baris.append([
            _perihal_rtl(r.pemicu, r.indikator, r.insiden), _periode_rtl(r.tahun, r.bulan),
            '\n'.join(str(a) for a in akar) or BELUM_DIISI, r.rtl_capa or BELUM_DIISI,
            r.pj or '-',
            date_format(r.waktu_selesai, 'j F Y') if r.waktu_selesai else '-',
            r.get_status_display()])
    return _tabel(
        ('Perihal', 'Periode', 'Akar Masalah', 'Rencana Tindak Lanjut (CAPA)',
         'Penanggung Jawab', 'Waktu Selesai', 'Status'), baris, (5, 3, 4, 5, 3, 3, 2))


def _daftar_rtl(program):
    return list(program.rtl.select_related('indikator', 'insiden').order_by('tahun', 'bulan', 'pk'))


def _blok_c(bahan):
    program = bahan.program
    blok = [Paragraf(f'Rincian kegiatan dan jadwal tahun {program.tahun}:')]
    if bahan.gantt:
        baris = [
            [str(b['kegiatan'].urutan), _rincian(b['kegiatan']),
             bahan.indikator_kegiatan(b['kegiatan']), _frekuensi(b), b['pj'] or '-']
            for b in bahan.gantt]
        blok.append(_tabel(
            ('No', 'Rincian Kegiatan', 'Indikator', 'Jadwal', 'Penanggung Jawab'), baris,
            (1, 6, 4, 4, 3)))
    else:
        blok.append(Paragraf(BELUM_DIISI))
    blok += [_opsi_anggaran(bahan), Paragraf('RTL/CAPA insiden dan indikator:')]
    rtl = _daftar_rtl(program)
    return [*blok, _tabel_rtl(rtl) if rtl else Paragraf(BELUM_DIISI)]


def _pengesahan(bahan):
    """Tanda tangan lembar (F8-R21): AJUKAN, SETUJUI, TETAPKAN termasuk penetapan berjenjang."""
    berlaku = _jejak_berlaku(bahan.program)
    return [
        _penyusun(bahan.program, berlaku.get('AJUKAN')),
        _langkah('Reviewer Instalasi', berlaku.get('SETUJUI')),
        _langkah('Direktur Utama', berlaku.get('TETAPKAN')),
    ]


def _lampiran(bahan):
    blok = [Paragraf('Matriks kegiatan:')]
    if bahan.kegiatan:
        baris = [
            [str(k.urutan), _rincian(k), k.get_kelompok_display(), k.get_metode_display(),
             k.mitigasi or '-', _kode_ep(k)] for k in bahan.kegiatan]
        blok.append(_tabel(
            ('No', 'Kegiatan', 'Kelompok', 'Metode', 'Mitigasi Risiko', 'EP STARKES'), baris,
            (1, 6, 3, 3, 4, 3)))
    else:
        blok.append(Paragraf(BELUM_DIISI))
    return blok + _rab_program(bahan) + _jadwal(bahan)


def susun_lembar_rk_unit(program) -> Dokumen:
    """Lembar Rencana Kerja Unit (Level 4): tiga blok dan lampiran matriks."""
    if program.jenis != 'RK_UNIT':
        raise ValueError('Lembar Rencana Kerja Unit hanya untuk RK-UNIT.')
    bahan = _Bahan(program)
    penyusun = (
        (BAB_11[0], _identitas), ('Program Induk Diwarisi', _diwarisi), (BLOK_A, _blok_a),
        (BLOK_B, _blok_b),
        # Tanda tangan menutup lembar di bagian yang sama, agar tidak berdiri sendiri di halaman.
        (BLOK_C, lambda b: _blok_c(b) + _pengesahan(b)), ('Lampiran Matriks Unit', _lampiran))
    return Dokumen(
        judul=f'Lembar Rencana Kerja Unit {program.unit.name} Tahun {program.tahun}',
        nomor=program.nomor, kop=_kop(program, bahan.rs),
        bagian=[Bagian(judul, isi(bahan)) for judul, isi in penyusun])


# ------------------------------------------------------------ Laporan triwulan


def _capaian_triwulan(program, triwulan, bulan, hari_ini):
    """Lampu tiap bulan dan triwulannya; angka dan teksnya sama dengan layar Tahap 9."""
    indikator = indikator_dinilai(program)
    if not indikator:
        return [Paragraf(BELUM_DIISI)]
    disetujui = {pi.indikator_id for pi in indikator_disetujui(program)}
    data = DataEvaluasi(indikator, (program.tahun,))
    sebutan_tw = f'TW {ROMAWI[triwulan - 1]}'
    baris = []
    for i in indikator:
        sel = []
        for periode, nomor, awal, akhir in (
                *[('bulanan', b, b, b) for b in bulan],
                ('triwulan', triwulan, bulan[0], bulan[-1])):
            hasil = evaluasi_periode(i, program.tahun, periode, nomor, data=data)
            isi = sel_lampu(hasil, program.tahun, awal, akhir, hari_ini)
            teks = [isi['teks']]
            if isi['capaian'] is not None:
                teks.append(f'Capaian {_nilai_indikator(i, isi["capaian"])}')
            sel.append('\n'.join(teks + isi['catatan']))
        usulan = '' if i.pk in disetujui else ' (usulan, belum disetujui)'
        baris.append([_sebutan_indikator(i) + usulan, _target(i, hasil['target']), *sel])
    return [Paragraf('Lampu bulan dan periode berjalan bersifat sementara.'), _tabel(
        ('Indikator', f'Target {sebutan_tw}', *[BULAN_GANTT[b - 1] for b in bulan], sebutan_tw),
        baris, (5, 2, 3, 3, 3, 3))]


def _realisasi(program, bulan, hari_ini):
    """Isi sel sama dengan matriks Tahap 8; hanya bulan yang sudah selesai yang dihitung."""
    kegiatan = list(program.kegiatan.select_related('pj_user__profile').prefetch_related(
        Prefetch('pelaksanaan', queryset=PelaksanaanKegiatan.objects.prefetch_related('bukti'))))
    bulan_ini = (hari_ini.year, hari_ini.month)
    baris, alasan = [], []
    terjadwal_selesai = dilakukan = tidak = 0
    for k in kegiatan:
        per_bulan = {p.bulan: p for p in k.pelaksanaan.all()}
        jadwal = k.jadwal_bulan if isinstance(k.jadwal_bulan, list) else []
        if not any(b in jadwal or b in per_bulan for b in bulan):
            continue
        sel = []
        for b in bulan:
            p = per_bulan.get(b)
            teks, uang = teks_sel(p, b in jadwal, (program.tahun, b) <= bulan_ini)
            sel.append(f'{teks}\n{uang}' if uang else teks or '-')
            if p is not None and p.status != 'DILAKUKAN':
                alasan.append([str(k.urutan), BULAN_NAMA[b - 1], p.alasan or BELUM_DIISI])
            if b in jadwal and (program.tahun, b) < bulan_ini:
                terjadwal_selesai += 1
                dilakukan += p is not None and p.status == 'DILAKUKAN'
                tidak += p is not None and p.status != 'DILAKUKAN'
        pj = k.pj_teks or _nama_orang(k.pj_user) or '-'
        baris.append([str(k.urutan), _rincian(k), *sel, pj])
    if not baris:
        return [Paragraf('Tidak ada kegiatan terjadwal pada triwulan ini.')]
    blok = [
        Paragraf(f'{dilakukan} dari {terjadwal_selesai} jadwal pada bulan yang sudah selesai '
                 f'dilakukan, {tidak} tidak dilakukan, '
                 f'{terjadwal_selesai - dilakukan - tidak} belum dicatat.'),
        _tabel(('No', 'Kegiatan', *[BULAN_GANTT[b - 1] for b in bulan], 'Penanggung Jawab'),
               baris, (1, 6, 3, 3, 3, 3))]
    if alasan:
        blok += [Paragraf('Kegiatan yang tidak dilakukan:'),
                 _tabel(('No', 'Bulan', 'Alasan'), alasan, (1, 3, 8))]
    return blok


def _status_rtl(program, bulan):
    """RTL sampai akhir triwulan, lalu kewajiban triwulan itu dan tunggakan sebelumnya."""
    awal, akhir = (program.tahun, bulan[0]), (program.tahun, bulan[-1])
    rtl = [r for r in _daftar_rtl(program) if (r.tahun, r.bulan or 0) <= akhir]
    blok = [Paragraf('Rencana Tindak Lanjut (status saat dokumen dibuat):'),
            _tabel_rtl(rtl) if rtl else Paragraf('Belum ada RTL yang dicatat.')]
    kini, tunggakan = [], []
    for w in daftar_wajib_rtl(program):
        periode = (w['tahun'], w['bulan'])
        if periode > akhir or (periode < awal and w['status'] == 'LENGKAP'):
            continue
        status = STATUS_WAJIB_RTL[w['status']]
        if w['program_asal']:
            status += f' (pada program {w["program_asal"]})'
        (kini if periode >= awal else tunggakan).append([
            _perihal_rtl(w['pemicu'], w['indikator'], w['insiden']),
            _periode_rtl(w['tahun'], w['bulan']), status])
    for judul, baris in (
            ('Kewajiban RTL triwulan ini (Merah 2 bulan berturut-turut dan insiden grading '
             'Kuning atau Merah):', kini),
            ('Belum selesai dari periode sebelumnya:', tunggakan)):
        blok += [Paragraf(judul), _tabel(('Perihal', 'Periode', 'Status'), baris, (6, 3, 3))
                 if baris else Paragraf('Tidak ada.')]
    return blok


def _rekap_triwulan(program, bulan):
    rekap = rekap_insiden(program.unit, program.tahun, bulan)
    baris = [[j, str(rekap[j])] for j in JENIS_BAKU]
    baris.append(['K3 (pegawai)', 'Tidak tersedia' if rekap['K3'] is None else str(rekap['K3'])])
    return [_tabel(('Jenis insiden', 'Jumlah'), baris, (2, 1))]


def susun_laporan_triwulan(program, triwulan: int) -> Dokumen:
    """Bahan RTM satu triwulan tahun program: lampu, realisasi, RTL, dan rekap insiden."""
    if triwulan not in (1, 2, 3, 4):
        raise ValueError('Nomor triwulan harus 1 sampai 4.')
    bulan = tuple(range(3 * triwulan - 2, 3 * triwulan + 1))
    hari_ini = timezone.localdate()
    bulan_ini = (hari_ini.year, hari_ini.month)
    tahun = program.tahun
    mulai = (tahun, bulan[0]) <= bulan_ini
    if not mulai:
        keadaan = BELUM_ADA_DATA
    elif bulan_ini <= (tahun, bulan[-1]):
        keadaan = f'Triwulan berjalan, data sampai {date_format(hari_ini, "j F Y")}'
    else:
        keadaan = f'Triwulan selesai, dibuat {date_format(hari_ini, "j F Y")}'
    sebutan = ROMAWI[triwulan - 1]
    periode = (f'Triwulan {sebutan} ({BULAN_NAMA[bulan[0] - 1]} sampai '
               f'{BULAN_NAMA[bulan[-1] - 1]} {tahun})')
    identitas = _identitas_dasar(program) + [['Periode', periode], ['Keadaan Data', keadaan]]
    isi = (
        ('Capaian Indikator Mutu',
         lambda: _capaian_triwulan(program, triwulan, bulan, hari_ini)),
        ('Realisasi Kegiatan', lambda: _realisasi(program, bulan, hari_ini)),
        ('Status Rencana Tindak Lanjut', lambda: _status_rtl(program, bulan)),
        ('Rekapitulasi Insiden', lambda: _rekap_triwulan(program, bulan)),
    )
    nama_program = ('Program Kerja Rumah Sakit' if program.jenis == 'PRG_RS' else
                    f'{"Rencana Kerja Unit" if program.jenis == "RK_UNIT" else "Program Kerja"} '
                    f'{program.unit.name}')
    return Dokumen(
        judul=f'Laporan Triwulan {sebutan} {nama_program} Tahun {tahun}', nomor=program.nomor,
        kop=_kop(program, RumahSakitProfile.objects.first()),
        bagian=[Bagian('Identitas Laporan', [_tabel(('Uraian', 'Isi'), identitas, (1, 2))])] + [
            Bagian(judul, fn() if mulai else [Paragraf(BELUM_ADA_DATA)]) for judul, fn in isi])
