"""Tag inklusi menu topbar modul Program Kerja dan dropdown Dokumen."""
import logging

from django import template
from django.urls import reverse
from django.utils import timezone

from akreditasi import proker_akses
from akreditasi import pusat_berkas as pb
from akreditasi.proker_models import ProgramKerja, SUMBER_DATA_CHOICES
from akreditasi.proker_services import ai as layanan_ai

logger = logging.getLogger(__name__)
register = template.Library()

#: Jumlah dokumen Pusat Berkas yang ditampilkan pada dropdown Dokumen.
BATAS_DOKUMEN = 8


def _kelompok_program(user, tahun_ini):
    """Program dalam lingkup baca untuk tahun ini dan tahun depan, per jenis (satu kueri)."""
    lingkup = proker_akses.unit_lingkup_baca(user)
    if lingkup is not None and not lingkup:
        return []
    qs = (ProgramKerja.objects.filter(tahun__in=(tahun_ini, tahun_ini + 1))
          .select_related('unit').order_by('jenis', '-tahun', 'unit__code'))
    if lingkup is not None:
        qs = qs.filter(unit_id__in=lingkup)
    per_jenis = {}
    for p in qs:
        per_jenis.setdefault(p.jenis, []).append({
            'url': reverse('akreditasi:proker_program_layar', args=[p.pk]),
            'nama': f'{p.nomor} - {p.unit.name}',
        })
    return [
        {'jenis': nama, 'program': per_jenis[kode]}
        for kode, nama in ProgramKerja.JENIS_CHOICES if kode in per_jenis
    ]


@register.simple_tag
def proker_ai_aktif():
    """Gerbang tombol "Saran AI": tidak dirender sama sekali bila mati."""
    return layanan_ai.ai_proker_aktif()


@register.simple_tag
def proker_ai_peringatan_dokumen():
    return layanan_ai.peringatan_dokumen()


@register.simple_tag
def proker_sumber_data():
    return SUMBER_DATA_CHOICES


@register.filter
def ai_peringatan(jenis):
    return layanan_ai.peringatan(jenis)


@register.filter
def ai_jenis_bab(field):
    """Jenis saran untuk satu isian bab, atau ''."""
    return next((j for j in ('pendahuluan', 'latar_belakang', 'tujuan')
                 if field in layanan_ai.BIDANG[j]), '')


@register.filter
def ai_bidang_profil(field):
    return field in layanan_ai.BIDANG['profil_indikator']


@register.filter
def ai_hash(form, bidang):
    """Hash usulan pada formulir yang ditolak, agar asal teksnya tidak hilang saat dikirim ulang."""
    return form.data.get(f'ai_hash_{bidang}', '') if form.is_bound else ''


@register.inclusion_tag('akreditasi/proker/_menu_topbar.html')
def proker_menu_topbar(request):
    """Konteks menu Program Kerja: program tahun ini dan tahun depan per jenis."""
    tahun_ini = timezone.localdate().year
    user = getattr(request, 'user', None)
    try:
        kelompok = _kelompok_program(user, tahun_ini)
    except Exception:
        logger.exception('Menu Program Kerja gagal dihitung; dirender kosong.')
        kelompok = []
    return {
        'kelompok': kelompok, 'tahun_ini': tahun_ini, 'tahun_depan': tahun_ini + 1,
        'bisa_struktur': proker_akses.bisa_kelola_struktur(user),
    }


@register.inclusion_tag('akreditasi/proker/_menu_dokumen.html')
def dokumen_menu_topbar(request):
    """Dokumen Pusat Berkas terbaru. Aturan lihat sama dengan halaman Pusat Berkas."""
    daftar = []
    try:
        if pb.bisa_lihat(getattr(request, 'user', None)):
            qs = (pb.dokumen_tampil()
                  .only('id', 'file_name', 'uploaded_at')
                  .order_by('-uploaded_at', '-pk')[:BATAS_DOKUMEN])
            daftar = [{'f': f, 'nama': pb.nama_tampil(f.file_name)} for f in qs]
    except Exception:
        logger.exception('Dropdown Dokumen gagal dihitung; dirender kosong.')
    return {'daftar': daftar}
