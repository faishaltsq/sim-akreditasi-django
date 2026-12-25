"""Layar dokumen wajib bangsal (14 kategori), per unit jenjang 4 dan lintas tahun program.

Unit rawat inap: daftar kategori beserta berkas Pusat Berkas yang tertaut; taut dan lepas
meminta hak catat. Unit di atasnya: ringkasan jumlah per unit rawat inap di bawahnya.
Unit lain hanya melihat keterangan bahwa daftar ini untuk unit rawat inap.
Layar ini tidak mengunggah; unggah tetap lewat Tahap 1 program atau Pusat Berkas.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from akreditasi import proker_akses as akses
from akreditasi import pusat_berkas
from akreditasi import pusat_berkas_regulasi as pbr
from akreditasi.models import AuditLog, TautanKelengkapanUnit, UnitKerja
from akreditasi.proker_models import ProgramKerja
from akreditasi.proker_services import dokumen_wajib as layanan
from akreditasi.proker_services.struktur import peta_cakupan, unit_rawat_inap

BERKAS_PER_HALAMAN = 20
PANJANG_CARI = 100


def _url(unit, **params):
    url = reverse('akreditasi:proker_dokumen_wajib', args=[unit.pk])
    return f'{url}?{urlencode(params)}' if params else url


def _kategori(kode):
    for k in layanan.KATEGORI_BANGSAL:
        if k['kode'] == kode:
            return k
    raise Http404('Kategori dokumen tidak dikenal.')


def _id(nilai):
    if not (nilai or '').isdecimal() or len(nilai) > 18:
        raise Http404('Berkas tidak tersedia.')
    return int(nilai)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def dokumen_wajib(request, uid):
    unit = get_object_or_404(UnitKerja, pk=uid, is_active=True, jenjang_proker__isnull=False)
    akses.wajib(akses.bisa_baca(request.user, unit))
    if unit.jenjang_proker != 4:
        if request.method == 'POST':
            raise Http404('Dokumen wajib hanya ditautkan pada unit atau bangsal.')
        return _ringkasan(request, unit)
    if not unit_rawat_inap([unit.pk]):
        if request.method == 'POST':
            raise Http404('Dokumen wajib hanya untuk unit rawat inap.')
        return _bukan_rawat_inap(request, unit)
    boleh_catat = akses.bisa_catat(request.user, unit) and pusat_berkas.bisa_lihat(request.user)
    if request.method == 'POST':
        akses.wajib(boleh_catat)
        return _ubah_tautan(request, unit)
    if 'pilih' in request.GET:
        akses.wajib(boleh_catat)
        return _pilih_berkas(request, unit, _kategori(request.GET['pilih']))
    return _daftar(request, unit, boleh_catat)


def _bukan_rawat_inap(request, unit):
    return render(request, 'akreditasi/proker/dokumen_wajib.html',
                  {'unit': unit, 'mode': 'bukan_rawat_inap'})


def _ubah_tautan(request, unit):
    aksi = request.POST.get('aksi')
    if aksi not in ('taut', 'lepas'):
        raise Http404('Aksi tidak dikenal.')
    kategori = _kategori(request.POST.get('kategori'))
    if not request.POST.get('berkas') and aksi == 'taut':
        messages.error(request, 'Pilih satu berkas lebih dulu.')
        return redirect(_url(unit, pilih=kategori['kode']))
    berkas_id = _id(request.POST.get('berkas'))
    if aksi == 'lepas' and request.POST.get('konfirmasi') != 'ya':
        return redirect(_url(unit, lepas=kategori['kode'], berkas=berkas_id))
    with transaction.atomic():
        if aksi == 'taut':
            # Baris berkas dikunci agar tidak terhapus di antara pemeriksaan dan penautan.
            berkas = get_object_or_404(
                pusat_berkas.dokumen_tampil().select_for_update(), pk=berkas_id)
            baru = pbr.tautkan_kelengkapan(unit.code, kategori['kode'], berkas, request.user)[1]
            nama = berkas.file_name
        else:
            tautan = (TautanKelengkapanUnit.objects.select_related('berkas')
                      .filter(unit_kode=unit.code, kategori=kategori['kode'], berkas_id=berkas_id)
                      .first())
            nama = tautan.berkas.file_name if tautan else ''
            baru = bool(pbr.lepas_kelengkapan(unit.code, kategori['kode'], berkas_id))
        if baru:
            AuditLog.objects.create(
                user=request.user, aksi='UPDATE' if aksi == 'taut' else 'DELETE',
                model_name='TautanKelengkapanUnit',
                object_repr=f"{unit.code} {kategori['kode']} - {nama}"[:250],
                detail=('Menautkan berkas ke dokumen wajib bangsal' if aksi == 'taut'
                        else 'Melepas tautan dokumen wajib bangsal; berkas tidak dihapus'))
    if aksi == 'taut':
        pesan = 'Berkas ditautkan.' if baru else 'Berkas sudah tertaut pada kategori ini.'
    else:
        pesan = ('Tautan dilepas; berkas tetap ada di Pusat Berkas.' if baru
                 else 'Tautan itu sudah tidak ada.')
    messages.success(request, pesan)
    return redirect(f"{_url(unit)}#{kategori['kode']}")


def _pilih_berkas(request, unit, kategori):
    cari = (request.GET.get('cari') or '').strip()[:PANJANG_CARI]
    qs = (pusat_berkas.dokumen_tampil()
          .exclude(kelengkapan_unit__in=TautanKelengkapanUnit.objects.filter(
              unit_kode=unit.code, kategori=kategori['kode']))
          .order_by('file_name', 'pk'))
    if cari:
        qs = qs.filter(file_name__icontains=cari)
    halaman = Paginator(qs, BERKAS_PER_HALAMAN).get_page(request.GET.get('hal'))
    layanan.tandai_kedaluwarsa(halaman)
    return render(request, 'akreditasi/proker/dokumen_wajib.html', {
        'unit': unit, 'mode': 'pilih', 'kategori': kategori, 'cari': cari, 'halaman': halaman,
        'url_unit': _url(unit),
    })


def _daftar(request, unit, boleh_catat):
    daftar = layanan.status_bangsal(unit.code)
    program = list(ProgramKerja.objects.filter(unit=unit).order_by('-tahun', '-pk'))
    bisa_unggah = next(
        (p for p in program if p.status in akses.STATUS_BISA_DISUNTING), None)
    if bisa_unggah and not akses.bisa_sunting(request.user, unit, bisa_unggah.status):
        bisa_unggah = None
    lepas = None
    if boleh_catat and 'lepas' in request.GET:
        kategori = _kategori(request.GET['lepas'])
        berkas_id = _id(request.GET.get('berkas'))
        lepas = next(
            ({'kategori': k, 'berkas': f} for k in daftar if k['kode'] == kategori['kode']
             for f in k['berkas'] if f.pk == berkas_id), None)
        if lepas is None:
            messages.info(request, 'Tautan itu sudah tidak ada.')
    jumlah = [k['status'] for k in daftar]
    return render(request, 'akreditasi/proker/dokumen_wajib.html', {
        'unit': unit, 'mode': 'daftar', 'url_unit': _url(unit),
        'kelompok': [
            (judul, [k for k in daftar if k['kelompok'] == kode])
            for kode, judul in layanan.KELOMPOK_DOKUMEN],
        'jumlah': {'ada': jumlah.count('ADA'), 'draf': jumlah.count('DRAF'),
                   'belum': jumlah.count('BELUM')},
        'boleh_catat': boleh_catat,
        'boleh_lihat': pusat_berkas.bisa_lihat(request.user),
        'boleh_kelola_pusat': pusat_berkas.bisa_kelola(request.user),
        'program_unit': program[0] if program else None,
        'program_unggah': bisa_unggah,
        'lepas': lepas,
    })


def _ringkasan(request, unit):
    ids = peta_cakupan([unit.pk], aktif_saja=True)[unit.pk]
    anak = list(UnitKerja.objects.filter(pk__in=ids, is_active=True, jenjang_proker=4)
                .order_by('name', 'code'))
    hasil = layanan.ringkasan_dokumen_wajib([u.pk for u in anak])
    if not hasil:
        return _bukan_rawat_inap(request, unit)
    lingkup = akses.unit_lingkup_baca(request.user)
    return render(request, 'akreditasi/proker/dokumen_wajib.html', {
        'unit': unit, 'mode': 'ringkasan',
        'baris': [
            {'unit': u, **hasil[u.pk], 'url': _url(u) if lingkup is None or u.pk in lingkup else ''}
            for u in anak if u.pk in hasil],
    })
