"""Unduhan dokumen Program Kerja: PDF, Word, dan Excel, serta halaman paket bukti telusur.

Semua rute hanya GET, cukup hak baca, dan tidak menulis data. Hak baca diperiksa sebelum
dokumen disusun. Penyusunan yang gagal tidak mengirim berkas: pengguna dikembalikan ke layar
asalnya dengan pesan, dan rinciannya dicatat di log.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from akreditasi import proker_akses as akses
from akreditasi import proker_views as inti
from akreditasi.file_security import sanitize_filename
from akreditasi.proker_models import KegiatanProker
from akreditasi.proker_services.dokumen import susun_dokumen
from akreditasi.proker_services.dokumen_kamus import susun_kamus_indikator
from akreditasi.proker_services.dokumen_unit import susun_laporan_triwulan, susun_lembar_rk_unit
from akreditasi.proker_services.ekspor_xlsx import rab_xlsx, renop_xlsx
from akreditasi.proker_services import paket_bukti as layanan_paket
from akreditasi.proker_services.paket_bukti import (
    kumpulkan_bukti, pesan_tersembunyi, susun_paket_bukti,
)
from akreditasi.proker_services.render_docx import render_docx, render_tor_docx
from akreditasi.proker_services.render_pdf import render_pdf

logger = logging.getLogger(__name__)

PDF = 'application/pdf'
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
PESAN_GAGAL = 'Berkas belum dapat dibuat. Coba lagi; bila tetap gagal, hubungi admin.'
BUKTI_PER_HALAMAN = 200
#: Di atas ini berkas tidak dikirim: batas respons Vercel 4,5 MB.
UKURAN_MAKS = 4 * 1024 * 1024


def _berkas(request, program, susun, tipe, awalan, akhiran, kembali):
    """Respons unduhan dari ``susun()``; nama berkas berasal dari nomor program."""
    try:
        isi = susun()
    except Exception:
        logger.exception('Gagal menyusun unduhan program #%s: %s', program.pk, request.path)
        isi = None
    else:
        if len(isi) > UKURAN_MAKS:
            logger.error('Unduhan program #%s terlalu besar (%s byte): %s',
                         program.pk, len(isi), request.path)
            isi = None
    if isi is None:
        messages.error(request, PESAN_GAGAL)
        return redirect(kembali)
    # Garis miring diganti dulu: sanitize_filename hanya mengambil bagian sesudahnya.
    nama = sanitize_filename(
        f'{awalan}{program.nomor}{akhiran}'.replace('/', '_').replace('\\', '_'))
    respons = HttpResponse(isi, content_type=tipe)
    respons['Content-Disposition'] = content_disposition_header(True, nama)
    return respons


def _dokumen_program(program):
    """RK-UNIT memakai Lembar Rencana Kerja Unit, jenis lain dokumen 11 Bab."""
    susun = susun_lembar_rk_unit if program.jenis == 'RK_UNIT' else susun_dokumen
    return susun(program)


@login_required
@require_GET
@never_cache
def unduh_pdf(request, pk):
    program = inti._program_atau_403(request, pk)
    return _berkas(
        request, program, lambda: render_pdf(_dokumen_program(program)), PDF, '', '.pdf',
        inti._url_layar(program))


@login_required
@require_GET
@never_cache
def unduh_docx(request, pk):
    program = inti._program_atau_403(request, pk)
    return _berkas(
        request, program, lambda: render_docx(_dokumen_program(program)), DOCX, '', '.docx',
        inti._url_layar(program))


@login_required
@require_GET
@never_cache
def unduh_kamus(request, pk, ekstensi):
    program = inti._program_atau_403(request, pk)
    if ekstensi not in ('pdf', 'docx'):
        raise Http404('Kamus Indikator tersedia dalam PDF atau Word.')
    render, tipe = (render_pdf, PDF) if ekstensi == 'pdf' else (render_docx, DOCX)
    return _berkas(
        request, program, lambda: render(susun_kamus_indikator(program)), tipe, 'Kamus-',
        f'.{ekstensi}', inti._url_layar(program, tahap=6))


@login_required
@require_GET
@never_cache
def unduh_rab(request, pk):
    program = inti._program_atau_403(request, pk)
    konsolidasi = request.GET.get('konsolidasi') == '1'
    return _berkas(
        request, program,
        lambda: rab_xlsx(program, konsolidasi, akses.unit_lingkup_baca(request.user)), XLSX,
        'RAB-konsolidasi-' if konsolidasi else 'RAB-', '.xlsx',
        inti._url_layar(program, tahap=7))


@login_required
@require_GET
@never_cache
def unduh_renop(request, pk):
    program = inti._program_atau_403(request, pk)
    return _berkas(
        request, program, lambda: renop_xlsx(program), XLSX, 'Renop-', '.xlsx',
        inti._url_layar(program, tahap=7))


@login_required
@require_GET
@never_cache
def unduh_triwulan(request, pk, tw):
    program = inti._program_atau_403(request, pk)
    if tw not in (1, 2, 3, 4):
        raise Http404('Nomor triwulan harus 1 sampai 4.')
    return _berkas(
        request, program, lambda: render_pdf(susun_laporan_triwulan(program, tw)), PDF,
        f'Laporan-TW{tw}-', '.pdf', inti._url_layar(program, tahap=9))


def _halaman_paket(paket, nomor):
    """Bagian EP pada halaman ``nomor``; dibagi hanya bila baris tercetak lebih dari 200 (F8-R38).

    Satu baris per bukti per EP; EP tanpa baris tetap menempati satu baris agar tidak hilang.
    Kembalikan (halaman, bagian di halaman itu, daftar (kelompok, halaman awalnya)).
    """
    baris, awal = [], []
    for kelompok in paket.kelompok:
        awal.append((kelompok, len(baris)))
        baris += [(kelompok, butir) for butir in kelompok.butir or [None]]
    per = BUKTI_PER_HALAMAN if len(baris) > BUKTI_PER_HALAMAN else max(len(baris), 1)
    halaman = Paginator(baris, per).get_page(nomor)
    bagian = []
    for posisi, (kelompok, butir) in enumerate(halaman.object_list, halaman.start_index() - 1):
        if not bagian or bagian[-1]['kelompok'] is not kelompok:
            ep = kelompok.ep
            standar = ep.sub_standard if ep else ''
            bagian.append({
                'kelompok': kelompok, 'butir': [],
                'judul_standar': bool(ep) and (
                    not bagian or bagian[-1]['standar'] != standar),
                'standar': standar,
            })
        if butir:
            bagian[-1]['butir'].append(butir)
        sisa = baris[posisi + 1] if posisi + 1 < len(baris) else None
        bagian[-1]['terakhir'] = sisa is None or sisa[0] is not kelompok
    return halaman, bagian, [(k, i // per + 1) for k, i in awal]


@login_required
@require_GET
@never_cache
def paket_bukti(request, pk):
    program = inti._program_atau_403(request, pk)
    paket = kumpulkan_bukti(program, request.user)
    halaman, bagian, daftar_ep = _halaman_paket(paket, request.GET.get('hal'))
    return render(request, 'akreditasi/proker/paket_bukti.html', {
        'program': program, 'paket': paket, 'halaman': halaman, 'bagian': bagian,
        'daftar_ep': daftar_ep, 'url_program': inti._url_layar(program),
        'pesan_tersembunyi': pesan_tersembunyi(paket.tersembunyi),
        'label_belum_ada': layanan_paket.BELUM_ADA_BUKTI,
        'label_belum_tertaut': layanan_paket.BELUM_TERTAUT,
        'label_sumber_dihapus': layanan_paket.SUMBER_DIHAPUS,
    })


@login_required
@require_GET
@never_cache
def unduh_paket_bukti(request, pk):
    program = inti._program_atau_403(request, pk)
    return _berkas(
        request, program, lambda: render_pdf(susun_paket_bukti(program, request.user)), PDF,
        'Paket-bukti-', '.pdf', reverse('akreditasi:proker_paket_bukti', args=[program.pk]))


@login_required
@require_GET
@never_cache
def unduh_tor(request, kid):
    kegiatan = get_object_or_404(
        KegiatanProker.objects.select_related('program__unit'), pk=kid)
    program = kegiatan.program
    akses.wajib(akses.bisa_baca(request.user, program.unit))
    return _berkas(
        request, program, lambda: render_tor_docx(kegiatan), DOCX, 'TOR-',
        f'-keg{kegiatan.urutan}.docx',
        reverse('akreditasi:proker_tor', args=[program.pk, kegiatan.pk]))
