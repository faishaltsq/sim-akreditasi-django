"""Dokumen tingkat unit: Lembar RK-UNIT dan laporan triwulan (bahan RTM).

Memakai struktur netral dan bagian bersama dari ``dokumen`` (F8-R1); angkanya berasal dari
layanan proker yang juga dipakai layar.
"""
from django.db.models import Prefetch, prefetch_related_objects
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import RumahSakitProfile
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import (
    ItemRAB, PelaksanaanKegiatan, RencanaTindakLanjut, ValidasiDataIndikator,
)
from akreditasi.proker_services.dokumen import (
    BAB_11, BELUM_ADA_DATA, BELUM_DIISI, BULAN_GANTT, Bagian, Dokumen, Paragraf, _Bahan,
    _frekuensi, _identitas, _identitas_dasar, _indikator_kinerja, _insiden, _jadwal,
    _jejak_berlaku, _kode_ep, _kop, _langkah, _nama_orang, _nilai_indikator, _penyusun,
    _rab_program, _rincian, _sampai, _sebutan_indikator, _tabel, sel_target,
)
from akreditasi.proker_services.evaluasi import (
    STATUS_WAJIB_RTL, DataEvaluasi, capaian_tahunan_massal, daftar_wajib_rtl, evaluasi_periode,
    indikator_dinilai, sel_lampu,
)
from akreditasi.proker_services.indikator import indikator_disetujui
from akreditasi.proker_services.insiden import JENIS_BAKU, rekap_insiden
from akreditasi.proker_services.kegiatan import total_rab_program
from akreditasi.proker_services.pelaksanaan import teks_sel
from akreditasi.proker_services.prioritas import semua_prioritas
from akreditasi.proker_services.validasi import akurasi, catatan_periode
from akreditasi.risiko_models import _LABEL_JENIS_PROFIL
from akreditasi.templatetags.akreditasi_tags import rupiah

#: Judul tiga blok lembar RK-UNIT, disalin dari wireframe Bab 6 berkas kutipan (baris 212).
BLOK_A = 'BLOK A — DATA TERVALIDASI & REKAP INSIDEN OTOMATIS'
BLOK_B = 'BLOK B — PRIORITAS MASALAH (USG OTOMATIS) & PENETAPAN IMUT'
BLOK_C = 'BLOK C — KEGIATAN UNIT, JADWAL 12 BULAN & OPSI ANGGARAN'
ROMAWI = ('I', 'II', 'III', 'IV')


# ------------------------------------------------------------- Lembar RK-UNIT


def _diwarisi(bahan):
    """Program induk, tujuan umum, regulasi acuan, dan EP terkait (panel kiri layar)."""
    program, warisan_ = bahan.program, bahan.warisan
    rantai = warisan_['induk']
    baris = [[p.nomor, p.unit.name, p.get_status_display()] for p in rantai]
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
    # Angka program unit ini sendiri, sama dengan panel kiri di layar.
    uang = warisan_['ringkasan_uang']
    blok.append(Paragraf('Checklist Bukti (UANG):'))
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


def _validasi_selesai_terakhir(indikator_ids, tahun):
    """{indikator_id: berita acara selesai terakhir}.

    Catatan terbaru tiap bulan dan pemicu diambil dulu, baru disaring yang selesai: catatan lama
    yang sudah digantikan catatan menunggu pengesahan tidak boleh tampil sebagai selesai.
    """
    terbaru = {}
    for v in ValidasiDataIndikator.objects.filter(
            indikator_id__in=indikator_ids, tahun=tahun).order_by('waktu', 'pk'):
        kunci = (v.indikator_id, v.bulan, v.pemicu)
        terbaru.pop(kunci, None)  # urutan dict mengikuti waktu catatan terbaru
        terbaru[kunci] = v
    return {v.indikator_id: v for v in terbaru.values()
            if v.status in ('TERVALIDASI', 'PERLU_KOREKSI')}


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
    terakhir = _validasi_selesai_terakhir(data.peta, tahun)
    baris = []
    for i in daftar:
        nilai, sumber, _ = capaian[i.pk]
        manual = ' (dicatat manual)' if sumber == 'MANUAL' else ''
        baris.append([
            _sebutan_indikator(i),
            BELUM_ADA_DATA if nilai is None else _nilai_indikator(i, nilai) + manual,
            sel_target(i, data.target[tahun]),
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
         *[sel_target(i, bahan.peta_target, tw) for tw in (0, 1, 2, 3, 4)]]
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
        baris.append([
            _sebutan_indikator(i) + usulan,
            sel_target(i, data.target[program.tahun], triwulan), *sel])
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
