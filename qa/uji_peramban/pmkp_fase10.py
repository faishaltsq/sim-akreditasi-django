"""Uji peramban Fase 10 Program Kerja: siapkan program tahun berikutnya.

Ruang, akun, program, indikator, masalah, dan RTL dibuat sendiri (kode UJI10-); sandi acak hanya
di memori. Butir: 1 (tombol di bilah aksi), 2 (layar konfirmasi tidak menulis), 3 (hasil draf),
4 (asal masalah di Tahap 5), 5 (penolakan ganda, juga dari tab konfirmasi lama), 6 (360 px tanpa
JavaScript), 7 (konsol dan galat server).
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji

LEBAR_PONSEL, LEBAR_UTAMA, TINGGI = 360, 1366, 800


def siapkan_data(sandi):
    import io

    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import MasalahUnit, ProgramIndikator, RencanaTindakLanjut
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import IndikatorMutu

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    call_command('seed_proker_master', stdout=io.StringIO())
    induk = UnitKerja.objects.filter(is_active=True, jenjang_proker=2).order_by('code').first()
    cap = f'{int(time.time()) % 100000}'
    tahun = timezone.localdate().year
    hasil = []
    for huruf in ('A', 'B'):  # A untuk layar lebar, B untuk ponsel tanpa JavaScript
        ruang = UnitKerja.objects.create(
            code=f'UJI10-{huruf}{cap}', name=f'Ruang Uji Siklus {huruf} {cap}', level=4,
            jenjang_proker=4, induk_proker=induk)
        kepala = User.objects.create_user(f'uji.pmkp10.{huruf.lower()}{cap}', password=sandi)
        UserProfile.objects.update_or_create(user=kepala, defaults={
            'role': 'KEPALA_UNIT', 'unit_kerja': ruang, 'full_name': f'Kepala Ruang {huruf}'})
        program = buat_program(ruang, tahun, kepala)
        program.status = 'DITETAPKAN'
        program.tujuan_umum = 'Meningkatkan mutu pelayanan ruang rawat inap.'
        program.tujuan_khusus = 'Menurunkan kejadian nyaris cedera.'
        program.save()
        masalah = MasalahUnit.objects.create(
            program=program, judul='Kepatuhan kebersihan tangan belum mencapai target',
            data_pendukung='Capaian 70% dari target 85%', sumber_data='1', u=4, s=4, g=4)

        def indikator(n, pada=None):
            baru = IndikatorMutu.objects.create(
                kode_indikator=f'IMU-{ruang.code}-{n}', nama_indikator=f'Indikator uji {n}',
                unit=ruang, jenis='IMU', target_nilai=85, arah_target='MIN',
                tipe_pengukuran='persen')
            ProgramIndikator.objects.create(
                program=program, indikator=baru, masalah=pada, status_penetapan='DISETUJUI')
            return baru

        berulang = indikator(1, masalah)
        indikator(2)
        RencanaTindakLanjut.objects.create(
            program=program, indikator=berulang, tahun=tahun, pemicu='MANUAL', status='PROSES')
        RencanaTindakLanjut.objects.create(program=program, tahun=tahun, pemicu='MANUAL')
        hasil.append({'ruang': ruang, 'kepala': kepala, 'program': program})
    return hasil


def ukur(page, pemilih):
    """(lebar gulir, tinggi terkecil unsur ``pemilih``)."""
    return page.evaluate("""(p) => [document.documentElement.scrollWidth,
        Math.min(...[...document.querySelectorAll(p)]
            .map(e => e.getBoundingClientRect().height))]""", pemilih)


def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.proker_models import ProgramKerja

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    a, b = siapkan_data(sandi)
    galat_konsol, galat_5xx = [], []

    def halaman(data, lebar, js=True):
        ctx = browser.new_context(
            viewport={'width': lebar, 'height': TINGGI}, java_script_enabled=js)
        ctx.set_default_timeout(30000)
        page = ctx.new_page()
        galat_konsol.append(d.PengumpulGalat(page))
        page.on('response', lambda r: galat_5xx.append(f'{r.status} {r.url}')
                if r.status >= 500 else None)
        if '/accounts/login' in d.login(page, data['kepala'].username, sandi, base):
            raise RuntimeError('login kepala gagal')
        return page

    def alamat(nama, program):
        return base + reverse(f'akreditasi:{nama}', args=[program.pk])

    def buka(page, url):
        respons = page.goto(url)
        page.wait_for_load_state('load')
        return respons

    lama = a['program']
    tahun_baru = lama.tahun + 1
    staf = halaman(a, LEBAR_UTAMA)
    tab_lama = staf.context.new_page()
    tab_lama.set_default_timeout(30000)
    galat_konsol.append(d.PengumpulGalat(tab_lama))
    konfirmasi = alamat('proker_program_tahun_berikut', lama)

    def draf():
        return ProgramKerja.objects.filter(unit=a['ruang'], tahun=tahun_baru)

    def b1():
        buka(staf, alamat('proker_program_layar', lama))
        tombol = staf.get_by_role('link', name=f'Siapkan program tahun {tahun_baru}')
        tombol.scroll_into_view_if_needed()
        staf.screenshot(path=str(keluaran / '01-bilah-aksi.png'))
        return tombol.count() == 1, f'tombol {tombol.count()}'

    def b2():
        staf.get_by_role('link', name=f'Siapkan program tahun {tahun_baru}').click()
        staf.wait_for_selector('[data-konfirmasi-siklus]')
        d.screenshot(staf, keluaran, '02-konfirmasi')
        jumlah = (staf.inner_text('[data-jumlah-indikator]'), staf.inner_text('[data-jumlah-masalah]'))
        teks = staf.inner_text('[data-konfirmasi-siklus]')
        ok = (jumlah == ('2', '1') and not draf().exists()
              and '1 rencana tindak lanjut yang belum selesai' in teks)
        return ok, f'indikator dan masalah {jumlah}, draf sebelum dikirim {draf().count()}'

    def b3():
        buka(tab_lama, konfirmasi)
        staf.get_by_role('button', name=f'Buat draf {tahun_baru}').click()
        staf.wait_for_url(lambda u: 'tahap=4' in u)
        d.screenshot(staf, keluaran, '03-hasil-draf')
        baru = draf().get()
        teks = staf.inner_text('body')
        ok = (baru.status == 'DRAF' and baru.masalah.count() == 1 and baru.indikator.count() == 2
              and f'Draf {baru.nomor} dibuat' in teks
              and staf.input_value('#bab-tujuan_umum') == lama.tujuan_umum)
        return ok, f'{baru.nomor}: masalah {baru.masalah.count()}, indikator {baru.indikator.count()}'

    def b4():
        buka(staf, alamat('proker_program_layar', draf().get()) + '?tahap=5')
        asal = staf.locator('[data-asal-masalah]')
        asal.scroll_into_view_if_needed()
        staf.screenshot(path=str(keluaran / '04-asal-masalah.png'))
        teks = asal.inner_text().strip()
        return teks == f'Dari {lama.nomor} ({lama.tahun})', teks

    def b5():
        baru = draf().get()
        tujuan = reverse('akreditasi:proker_program_layar', args=[baru.pk])
        tab_lama.get_by_role('button', name=f'Buat draf {tahun_baru}').click()
        tab_lama.wait_for_load_state('load')
        tab_lama.wait_for_selector('.alert')
        tab_lama.screenshot(path=str(keluaran / '05-penolakan-ganda.png'))
        tautan = tab_lama.locator(f'.alert a[href="{tujuan}"]').count()
        tombol = tab_lama.get_by_role('link', name=f'Siapkan program tahun {tahun_baru}').count()
        di_bilah = tab_lama.locator(f'[data-siklus] a[href="{tujuan}"]')
        di_bilah.scroll_into_view_if_needed()
        tab_lama.screenshot(path=str(keluaran / '05b-bilah-sudah-ada.png'))
        ok = tautan == 1 and tombol == 0 and di_bilah.count() == 1 and draf().count() == 1
        return ok, f'tautan di pesan {tautan}, tombol {tombol}, draf {draf().count()}'

    def b6():
        ponsel = halaman(b, LEBAR_PONSEL, js=False)
        buka(ponsel, alamat('proker_program_layar', b['program']))
        tautan = ponsel.locator('[data-siklus] a')
        tautan.scroll_into_view_if_needed()
        ponsel.screenshot(path=str(keluaran / '06-bilah-360.png'))
        _, tinggi_tautan = ukur(ponsel, '[data-siklus] a')
        tautan.click()
        ponsel.wait_for_selector('[data-konfirmasi-siklus]')
        d.screenshot(ponsel, keluaran, '06b-konfirmasi-360')
        lebar, tinggi = ukur(
            ponsel, '[data-konfirmasi-siklus] button, [data-konfirmasi-siklus] a')
        ponsel.get_by_role('button', name=f'Buat draf {tahun_baru}').click()
        ponsel.wait_for_url(lambda u: 'tahap=4' in u)
        ponsel.screenshot(path=str(keluaran / '06c-hasil-360.png'))
        jumlah = ProgramKerja.objects.filter(unit=b['ruang'], tahun=tahun_baru).count()
        ok = lebar <= LEBAR_PONSEL and min(tinggi, tinggi_tautan) >= 43.5 and jumlah == 1
        return ok, f'lebar gulir {lebar}, tinggi tombol {tinggi}, tautan {tinggi_tautan}, draf {jumlah}'

    def b7():
        konsol = [g for p in galat_konsol for g in p.galat]
        return not konsol and not galat_5xx, f'konsol {konsol}; 5xx {galat_5xx}'

    for nama, page, fungsi in (
            ('1 tombol di bilah aksi', staf, b1), ('2 konfirmasi tanpa menulis', staf, b2),
            ('3 hasil draf', staf, b3), ('4 asal masalah di Tahap 5', staf, b4),
            ('5 penolakan ganda', tab_lama, b5), ('6 ponsel 360 px tanpa JavaScript', None, b6),
            ('7 konsol dan galat server', None, b7)):
        uji(nama, page, fungsi)


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban Fase 10: program tahun berikutnya', isi))
