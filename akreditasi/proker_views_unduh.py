"""Unduhan dokumen Program Kerja: PDF, Word, dan Excel.

Semua rute hanya GET, cukup hak baca, dan tidak menulis data. Hak baca diperiksa sebelum
dokumen disusun. Penyusunan yang gagal tidak mengirim berkas: pengguna dikembalikan ke layar
asalnya dengan pesan, dan rinciannya dicatat di log.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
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
from akreditasi.proker_services.render_docx import render_docx, render_tor_docx
from akreditasi.proker_services.render_pdf import render_pdf

logger = logging.getLogger(__name__)

PDF = 'application/pdf'
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
PESAN_GAGAL = 'Berkas belum dapat dibuat. Coba lagi; bila tetap gagal, hubungi admin.'


def _berkas(request, program, susun, tipe, awalan, akhiran, kembali):
    """Respons unduhan dari ``susun()``; nama berkas berasal dari nomor program."""
    try:
        isi = susun()
    except Exception:
        logger.exception('Gagal menyusun unduhan program #%s: %s', program.pk, request.path)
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
