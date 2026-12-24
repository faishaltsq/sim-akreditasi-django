"""Uji peramban Fase 7 Program Kerja: Tahap 3 (analisis, benchmarking) dan Tahap 10 (kinerja).

Unit, akun, program, indikator, dan data dibuat sendiri (kode UJI7-), karena database CI juga berisi
data demo. Sandi acak hanya hidup di memori. Butir: 1 (grafik tergambar, 1366 dan 768 px), 2 (CDN
diblokir: tabel tetap terbaca), 3 (pilih indikator bukan proporsi), 4 (tambah pembanding berkoma),
5 (ditolak, isian bertahan), 6 (ubah), 7 (hapus berkonfirmasi), 8 (skor dan komponennya), 9 (rerata
unit di bawah), 10 (pembaca), 11 (sasaran sentuh), 12 (galat).
"""
import datetime as dt
import io
import sys
import time
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji, rapat

PREFIKS = 'uji.pmkp7.'
LEBAR_UTAMA, LEBAR_SEMPIT, TINGGI = 1366, 768, 900
CDN = '**/cdn.jsdelivr.net/npm/chart.js**'


# --------------------------------------------------------------------------- data
def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import (
        KegiatanProker, MasalahUnit, PelaksanaanKegiatan, ProgramIndikator, ProgramKerja,
    )
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    induk = UnitKerja.objects.filter(is_active=True, jenjang_proker=2).order_by('code').first()
    cap = f'{int(time.time()) % 100000}'

    def unit(kode, nama, jenjang, atasan):
        return UnitKerja.objects.create(
            code=f'UJI7-{kode}{cap}', name=nama, level=jenjang, jenjang_proker=jenjang,
            induk_proker=atasan)

    irin = unit('I', f'Instalasi Uji Tujuh {cap}', 3, induk)
    ruang_a = unit('A', f'Ruang Uji Tujuh A {cap}', 4, irin)
    ruang_b = unit('B', f'Ruang Uji Tujuh B {cap}', 4, irin)
    unit('C', f'Ruang Uji Tujuh C Tanpa Program {cap}', 4, irin)

    def akun(nama, role, unit_kerja, nama_lengkap):
        user = User.objects.create_user(f'{PREFIKS}{nama}{cap}', password=sandi)
        UserProfile.objects.update_or_create(
            user=user, defaults={'role': role, 'unit_kerja': unit_kerja,
                                 'full_name': nama_lengkap})
        return user

    u = {'a': akun('a', 'KEPALA_UNIT', ruang_a, 'Kepala Ruang Uji A'),
         'l3': akun('l3', 'KEPALA_UNIT', irin, 'Kepala Instalasi Uji'),
         'baca': akun('baca', 'STAF', ruang_a, 'Staf Pembaca Uji')}
    tahun = timezone.localdate().year
    prog_a = buat_program(ruang_a, tahun, u['a'])
    prog_b = buat_program(ruang_b, tahun, u['l3'])
    prog_irin = buat_program(irin, tahun, u['l3'])
    ProgramKerja.objects.filter(pk__in=[prog_b.pk, prog_irin.pk]).update(status='DISETUJUI')

    def indikator(kode, nama, program, unit_kerja, **kw):
        ind = IndikatorMutu.objects.create(
            nama_indikator=nama, kode_indikator=f'UJI7-{kode}{cap}', unit=unit_kerja, jenis='IMU',
            dimensi_mutu='AMAN', numerator='Patuh', denominator='Pasien', target_nilai=85, **kw)
        ProgramIndikator.objects.create(program=program, indikator=ind, status_penetapan='DISETUJUI')
        return ind

    def catat(ind, th, bulan, n, den=100):
        CatatanIndikator.objects.create(
            indikator=ind, tahun=th, bulan=bulan, nilai_numerator=n, nilai_denominator=den)

    ind_a = indikator('A', f'Kepatuhan identifikasi pasien {cap}', prog_a, ruang_a)
    for bulan, n in enumerate((62, 66, 70, 68, 72, 74, 86, 88, 90, 92, 87, 98), 1):
        if bulan != 11:  # satu bulan kosong
            catat(ind_a, tahun - 1, bulan, n)
    rate = indikator(
        'R', f'Angka infeksi aliran darah {cap}', prog_a, ruang_a,
        tipe_pengukuran='rate_absolut', faktor_pengali=1000, satuan='permil')
    for bulan in range(1, 7):
        catat(rate, tahun - 1, bulan, bulan, 500)
    for jenis, jumlah in (('KTD', 5), ('KNC', 3), ('KTC', 1)):
        for _ in range(jumlah):
            InsidenKeselamatan.objects.create(
                unit=ruang_a, tanggal_kejadian=dt.date(tahun - 1, 3, 2), jenis_insiden=jenis,
                tingkat_keparahan='MINOR', lokasi_kejadian='Uji', deskripsi_kejadian='Uji')
    for n, sumber in enumerate(('1', '1', '5', ''), 1):
        MasalahUnit.objects.create(program=prog_a, judul=f'Masalah uji {n}', sumber_data=sumber)
    KegiatanProker.objects.create(
        program=prog_a, rincian='Pelatihan identifikasi pasien', jadwal_bulan=[3], urutan=1)

    ind_b = indikator('B', f'Kepatuhan kebersihan tangan {cap}', prog_b, ruang_b)
    catat(ind_b, tahun, 1, 80)
    keg = KegiatanProker.objects.create(
        program=prog_b, rincian='Supervisi kebersihan tangan', jadwal_bulan=[1, 2], urutan=1)
    PelaksanaanKegiatan.objects.create(kegiatan=keg, bulan=1, status='DILAKUKAN')
    return {'u': u, 'prog_a': prog_a, 'prog_b': prog_b, 'prog_irin': prog_irin, 'ind_a': ind_a,
            'rate': rate, 'tahun': tahun, 'bulan_ini': timezone.localdate().month}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.proker_models import BenchmarkIndikator

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    prog_a, ind, tahun = data['prog_a'], data['ind_a'], data['tahun']

    def layar(prog, tahap, ekor=''):
        return reverse('akreditasi:proker_program_layar', args=[prog.pk]) + f'?tahap={tahap}{ekor}'

    konteks, pengumpul, galat_5xx = {}, {}, []

    def pg(peran):
        if peran not in konteks:
            ctx = browser.new_context(viewport={'width': LEBAR_UTAMA, 'height': TINGGI})
            ctx.set_default_timeout(15000)
            page = ctx.new_page()
            pengumpul[peran] = d.PengumpulGalat(page)
            page.on('response', lambda r: galat_5xx.append(f'{r.status} {r.url}') if r.status >= 500 else None)
            if '/accounts/login' in d.login(page, data['u'][peran].username, sandi, base):
                raise RuntimeError(f'login {peran} gagal; url akhir {page.url}')
            konteks[peran] = page
        return konteks[peran]

    def buka(page, url):
        page.goto(base + url)
        page.wait_for_load_state('load')

    def kirim(page, lokator):
        with page.expect_navigation():
            lokator.click()
        page.wait_for_load_state('load')

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def geser(page):
        return page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')

    def grafik(page):
        """{kunci: tergambar} untuk semua kanvas pada halaman."""
        return page.evaluate("""() => Object.fromEntries(Array.from(
            document.querySelectorAll('canvas[data-grafik]')).map(c => [c.dataset.grafik,
            Boolean(window.Chart && window.Chart.getChart(c)) && c.offsetHeight > 100
            && c.offsetWidth > 200]))""")

    analisis = layar(prog_a, 3)
    harapan = {'run', 'p', 'hist', 'pareto-insiden', 'pareto-masalah'}

    def b1():
        page = pg('a')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, analisis)
            page.wait_for_timeout(500)
            hasil, g = grafik(page), geser(page)
            teks = rapat(page.locator('[data-tahap-analisis]').inner_text())
            ok = (ok and set(hasil) == harapan and all(hasil.values()) and g <= 0
                  and f'Analisis data tahun {tahun - 1}' in teks and 'ada tren' in teks
                  and 'Terbanyak: KTD (tidak diharapkan), 5 dari 9 insiden' in teks)
            obs.append(f'{lebar}px: grafik={hasil}, geser={g}')
            d.screenshot(page, keluaran, f'b1_analisis_{lebar}')
            for kunci in sorted(harapan):
                page.locator(f'canvas[data-grafik="{kunci}"]').screenshot(
                    path=str(keluaran / f'b1_{kunci}_{lebar}.png'))
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    uji('1 kelima grafik tergambar tanpa geser halaman (1366 dan 768 px)', None, b1)

    def b2():
        page = pg('a')
        galat = pengumpul['a']
        sebelum = list(galat.galat)
        page.route(CDN, lambda r: r.abort())
        try:
            buka(page, analisis)
            tampak = page.locator('canvas[data-grafik]:visible').count()
            baris = page.locator('[data-run-chart] tbody tr').count()
            teks = rapat(page.locator('[data-run-chart] table').inner_text())
            pareto = page.locator('[data-blok-pareto="pareto-insiden"] tbody tr').count()
            d.screenshot(page, keluaran, 'b2_tanpa_cdn')
        finally:
            page.unroute(CDN)
            galat.galat = sebelum  # galat muat CDN memang disengaja
        ok = tampak == 0 and baris == 12 and 'Tidak tersedia' in teks and pareto == 3
        return ok, f'kanvas tampak={tampak}; baris run={baris}; baris pareto={pareto}'
    uji('2 tanpa Chart.js tabel tetap terbaca', None, b2)

    def b3():
        page = pg('a')
        buka(page, analisis)
        page.select_option('#pilih-indikator', str(data['rate'].pk))
        kirim(page, page.locator('[data-pilih-indikator] button'))
        teks = rapat(page.locator('[data-p-chart]').inner_text())
        kanvas = page.locator('canvas[data-grafik="p"]').count()
        d.screenshot(page, keluaran, 'b3_bukan_proporsi')
        ok = 'p-chart hanya untuk indikator proporsi' in teks and kanvas == 0
        return ok, f'"{teks}"'
    uji('3 memilih indikator angka: p-chart diganti penjelasan', None, b3)

    tambah = '[data-tambah-benchmark]'

    def b4():
        page = pg('a')
        buka(page, analisis)
        form = page.locator(tambah)
        form.locator('[name="metode"]').select_option('RS_SETARA')
        form.locator('[name="label_anonim"]').select_option('RS Pembanding A')
        form.locator('[name="nilai"]').fill('90,5')
        form.locator('[name="sumber"]').fill('Forum mutu daerah')
        kirim(page, form.locator('button[type="submit"]'))
        tabel = rapat(page.locator('[data-benchmark] table').inner_text())
        d.screenshot(page, keluaran, 'b4_pembanding')
        baris = BenchmarkIndikator.objects.filter(indikator=ind)
        ok = (baris.count() == 1 and baris.get().nilai == Decimal('90.50')
              and 'RS Pembanding A' in tabel and '90,5' in tabel)
        return ok, f'"{pesan(page)}"; baris={baris.count()}'
    uji('4 pembanding dengan koma desimal ditambahkan', None, b4)

    def b5():
        page = pg('a')
        buka(page, analisis)
        form = page.locator(tambah)
        form.locator('summary').click()
        form.locator('[name="metode"]').select_option('PRAKTIK_TERBAIK')
        form.locator('[name="nilai"]').fill('150')
        form.locator('[name="sumber"]').fill('Jurnal ketikan saya')
        kirim(page, form.locator('button[type="submit"]'))
        teks = pesan(page)
        sumber = form.locator('[name="sumber"]').input_value()
        nilai = form.locator('[name="nilai"]').input_value()
        terbuka = form.get_attribute('open') is not None
        d.screenshot(page, keluaran, 'b5_ditolak')
        ok = ('antara 0 dan 100' in teks and sumber == 'Jurnal ketikan saya' and nilai == '150'
              and terbuka and BenchmarkIndikator.objects.filter(indikator=ind).count() == 1)
        return ok, f'"{teks}"; sumber="{sumber}"; nilai="{nilai}"'
    uji('5 pembanding yang ditolak: isian bertahan', None, b5)

    def b6():
        page = pg('a')
        buka(page, analisis)
        baris = BenchmarkIndikator.objects.get(indikator=ind)
        kartu = page.locator(f'[data-ubah-benchmark="{baris.pk}"]')
        kartu.locator('summary').click()
        kartu.locator('[data-form-benchmark] [name="nilai"]').fill('80')
        kirim(page, kartu.locator('[data-form-benchmark] button[type="submit"]'))
        baris.refresh_from_db()
        tabel = rapat(page.locator('[data-metode="RS_SETARA"]').inner_text())
        ok = baris.nilai == 80 and '80' in tabel
        return ok, f'nilai={baris.nilai}; "{tabel}"'
    uji('6 pembanding diubah', None, b6)

    def b7():
        page = pg('a')
        buka(page, analisis)
        baris = BenchmarkIndikator.objects.get(indikator=ind)
        kartu = page.locator(f'[data-ubah-benchmark="{baris.pk}"]')
        kartu.locator('summary').click()
        tombol = kartu.get_by_role('button', name='Hapus pembanding')
        tanya = []
        page.once('dialog', lambda dlg: (tanya.append(dlg.message), dlg.dismiss()))
        tombol.click()
        page.wait_for_timeout(500)
        batal = BenchmarkIndikator.objects.filter(pk=baris.pk).exists()
        page.once('dialog', lambda dlg: (tanya.append(dlg.message), dlg.accept()))
        kirim(page, tombol)
        hilang = not BenchmarkIndikator.objects.filter(pk=baris.pk).exists()
        d.screenshot(page, keluaran, 'b7_terhapus')
        ok = batal and hilang and len(tanya) == 2 and 'RS Pembanding A' in tanya[0]
        return ok, f'batal={batal}; hilang={hilang}; konfirmasi={tanya[:1]}'
    uji('7 hapus pembanding meminta konfirmasi', None, b7)

    def b8():
        page = pg('l3')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(data['prog_b'], 10))
            skor = rapat(page.locator('[data-skor]').inner_text())
            tabel = rapat(page.locator('[data-tahap-kinerja] table').first.inner_text())
            g = geser(page)
            ada_skor = page.locator('[data-angka-skor]').count() == 1
            ok = ok and ada_skor and g <= 0 and '1 dari 1 indikator dapat dinilai' in tabel
            obs.append(f'{lebar}px: "{skor}"; geser={g}')
            d.screenshot(page, keluaran, f'b8_kinerja_{lebar}')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    uji('8 skor kinerja beserta komponennya', None, b8)

    def b9():
        page = pg('l3')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(data['prog_irin'], 10))
            teks = rapat(page.locator('[data-rollup-kinerja]').inner_text())
            g = geser(page)
            ok = ok and g <= 0 and '3 unit:' in teks and '1 belum punya program kerja' in teks
            obs.append(f'{lebar}px: "{teks[:220]}"; geser={g}')
            d.screenshot(page, keluaran, f'b9_rollup_{lebar}')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        buka(pg('a'), layar(prog_a, 10))
        tanpa = pg('a').locator('[data-rollup-kinerja]').count() == 0
        d.screenshot(pg('a'), keluaran, 'b9_ruang_draf')
        return ok and tanpa, '; '.join(obs) + f'; ruang tanpa rerata={tanpa}'
    uji('9 rerata unit di bawah hanya pada unit induk', None, b9)

    def b10():
        BenchmarkIndikator.objects.create(
            indikator=ind, tahun=tahun - 1, metode='NASIONAL', nilai=85, sumber='Sumber pembaca')
        page = pg('baca')
        obs, ok = [], True
        for tahap, akar, wajib in ((3, '[data-tahap-analisis]', 'Sumber pembaca'),
                                   (10, '[data-tahap-kinerja]', 'Komponen penilaian')):
            buka(page, layar(prog_a, tahap))
            blok = page.locator(akar)
            tulis = blok.locator('form[method="post"]').count()
            ada = wajib in blok.inner_text()
            ok = ok and tulis == 0 and ada
            obs.append(f'tahap {tahap}: formulir tulis={tulis}, isi={ada}')
            d.screenshot(page, keluaran, f'b10_baca_{tahap}')
        return ok, '; '.join(obs)
    uji('10 pembaca melihat semuanya tanpa formulir', None, b10)

    def b11():
        page = pg('a')
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        buka(page, analisis)
        for el in page.locator('[data-tahap-analisis] details > summary').all():
            if el.locator('..').get_attribute('open') is None:
                el.click()
        kecil = page.evaluate("""() => Array.from(document.querySelectorAll(
            '[data-tahap-analisis] .btn, [data-tahap-analisis] summary, [data-tahap-analisis] .form-control, [data-tahap-analisis] .form-select'))
            .filter(e => e.offsetParent !== null)
            .map(e => Math.round(e.getBoundingClientRect().height)).filter(h => h < 44)""")
        g = geser(page)
        d.screenshot(page, keluaran, 'b11_formulir_768')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return not kecil and g <= 0, f'di bawah 44px={kecil[:8]}; geser={g}'
    uji('11 sasaran sentuh minimal 44 px (768 px)', None, b11)

    galat = [g for k in pengumpul.values() for g in k.galat]
    laporan.butir('12 tanpa galat konsol dan tanpa 5xx', bool(konteks) and not galat and not galat_5xx,
                  f'{len(konteks)} akun; galat={galat[:10]}; 5xx={galat_5xx[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban PMKP Fase 7: Tahap 3 analisis dan Tahap 10 kinerja', isi))
