"""Uji peramban Fase 5 Program Kerja: Tahap 7 (kegiatan, jadwal, RAB, Gantt) dan TOR.

Unit, akun, program, dan indikator dibuat sendiri (kode UJI5-), karena database CI juga berisi data demo.
Langkah pengguna lewat peramban sebagai kepala unit dan kepala instalasi (tanpa superuser). Sandi acak hanya
hidup di memori. Butir: s1, 1 (Tahap 7 pada 1366 dan 768 px), 2 (pakai usulan, klik ganda), 3 (kegiatan tiga
bulan dan Gantt), 4 (dua item RAB, angka tak terbaca, total), 5 (konfirmasi hapus), 6 (TOR dan unggahan
ditolak), 7 (sasaran sentuh 768 px), 8 (konsolidasi), 9 (hanya baca), 10 (galat).
"""
import io
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji, rapat

PREFIKS = 'uji.pmkp5.'
LEBAR_UTAMA, LEBAR_SEMPIT, TINGGI = 1366, 768, 900
FORM_BARU = 'form[data-form-kegiatan]'


# --------------------------------------------------------------------------- data
def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import ProgramIndikator
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import IndikatorMutu

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    induk = UnitKerja.objects.filter(is_active=True, jenjang_proker=2).order_by('code').first()
    cap = f'{int(time.time()) % 100000}'

    def unit(kode, nama, jenjang, atasan):
        return UnitKerja.objects.create(
            code=f'UJI5-{kode}{cap}', name=nama, level=jenjang, jenjang_proker=jenjang,
            induk_proker=atasan)

    irin = unit('I', f'Instalasi Uji Lima {cap}', 3, induk)
    ruang = unit('R', f'Ruang Uji Lima {cap}', 4, irin)

    def akun(nama, unit_kerja, nama_lengkap):
        user = User.objects.create_user(f'{PREFIKS}{nama}{cap}', password=sandi)
        UserProfile.objects.update_or_create(
            user=user, defaults={'role': 'KEPALA_UNIT', 'unit_kerja': unit_kerja,
                                 'full_name': nama_lengkap})
        return user

    u = {'a': akun('a', ruang, 'Kepala Ruang Uji'), 'l3': akun('l3', irin, 'Kepala Instalasi Uji')}
    tahun = timezone.localdate().year + 1
    program = buat_program(ruang, tahun, u['a'])
    program_irin = buat_program(irin, tahun, u['l3'])
    indikator = IndikatorMutu.objects.create(
        nama_indikator='Kepatuhan identifikasi pasien', kode_indikator=f'UJI5-{cap}', unit=ruang,
        jenis='IMU', dimensi_mutu='KESELAMATAN', numerator='Jumlah patuh', denominator='Jumlah pasien',
        target_nilai=100)
    pi = ProgramIndikator.objects.create(
        program=program, indikator=indikator, status_penetapan='DISETUJUI')
    return {'u': u, 'ruang': ruang, 'irin': irin, 'program': program, 'program_irin': program_irin,
            'pi': pi, 'tahun': tahun}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.proker_models import BuktiProker, ItemRAB, KegiatanProker, ProgramKerja

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    program, pi = data['program'], data['pi']

    def layar(prog):
        return reverse('akreditasi:proker_program_layar', args=[prog.pk]) + '?tahap=7'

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

    def kirim(page, lokator, ganda=False):
        with page.expect_navigation():
            lokator.dblclick() if ganda else lokator.click()
        page.wait_for_load_state('load')

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def geser(page):
        return page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')

    def butir(nama, fungsi):
        uji(nama, None, fungsi)

    butir('s1 data awal', lambda: (True, f'unit {data["ruang"].code}, program {program.nomor}'))

    def b1():
        page = pg('a')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(program))
            g = geser(page)
            usulan = page.locator('[data-daftar-usulan] li').count()
            form = page.locator(FORM_BARU).is_visible()
            ok = ok and g <= 0 and usulan == 1 and form
            obs.append(f'{lebar}px: geser={g}, usulan={usulan}, formulir={form}')
            d.screenshot(page, keluaran, f'b1_tahap7_{lebar}')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('1 Tahap 7 tampil pada 1366 dan 768 px tanpa geser halaman', b1)

    def b2():
        page = pg('a')
        buka(page, layar(program))
        label = 'Usulan otomatis, periksa dan sesuaikan' in page.locator('[data-daftar-usulan]').inner_text()
        kiriman = []
        catat = lambda r: kiriman.append(r.url) if r.method == 'POST' else None
        page.on('request', catat)
        kirim(page, page.locator('[data-form-usulan] button'), ganda=True)
        page.remove_listener('request', catat)
        jumlah = KegiatanProker.objects.filter(program=program, program_indikator=pi).count()
        habis = page.locator('[data-daftar-usulan]').count() == 0
        ok = label and jumlah == 1 and len(kiriman) == 1 and habis
        return ok, f'label={label}; kegiatan={jumlah}; POST={len(kiriman)}; usulan hilang={habis}; "{pesan(page)}"'
    butir('2 Pakai usulan membuat satu kegiatan walau diklik ganda', b2)

    def kegiatan_uji():
        return KegiatanProker.objects.get(program=program, rincian='Pelatihan identifikasi pasien')

    def b3():
        page = pg('a')
        buka(page, layar(program))
        page.select_option(f'{FORM_BARU} [name="perspektif"]', 'PROSES_BISNIS_INTERNAL')
        page.fill(f'{FORM_BARU} [name="rincian"]', 'Pelatihan identifikasi pasien')
        page.fill(f'{FORM_BARU} [name="pj_teks"]', 'Ns. Uji Lima')
        for bulan in (2, 5, 11):
            page.check(f'{FORM_BARU} [name="jadwal_bulan"][value="{bulan}"]')
        kirim(page, page.locator(f'{FORM_BARU} button[type="submit"]'))
        keg = kegiatan_uji()
        baris = page.locator(f'[data-gantt-baris="{keg.pk}"]')
        on = [int(x) for x in baris.locator('td.pmkp-gantt-on').evaluate_all(
            'els => els.map(e => e.dataset.bulan)')]
        teks = [rapat(t) for t in baris.locator('td.pmkp-gantt-on').all_inner_texts()]
        warna = baris.locator('td.pmkp-gantt-on').first.evaluate('e => getComputedStyle(e).backgroundColor')
        pj = 'Ns. Uji Lima' in baris.inner_text()
        baris.scroll_into_view_if_needed()
        page.locator('[data-gantt]').screenshot(path=str(keluaran / 'b3_gantt.png'))
        # Pada 1366 px kedua belas bulan terlihat tanpa menggulir wadah.
        lebih = page.locator('[data-gantt]').evaluate('e => e.parentElement.scrollWidth - e.parentElement.clientWidth')
        ok = keg.jadwal_bulan == [2, 5, 11] and on == [2, 5, 11] and teks == ['Ya'] * 3 and pj and lebih <= 0
        return ok, f'jadwal={keg.jadwal_bulan}; sel={on} {teks}; warna={warna}; PJ={pj}; gulir wadah={lebih}px'
    butir('3 kegiatan berjadwal tiga bulan tampil pada Gantt', b3)

    def tambah_item(page, keg, uraian, volume, satuan, harga):
        rincian = page.locator(f'[data-rab-tambah="{keg.pk}"]')
        if rincian.get_attribute('open') is None:
            rincian.locator('summary').click()
        for nama, nilai in (('uraian', uraian), ('volume', volume), ('satuan', satuan), ('harga_satuan', harga)):
            rincian.locator(f'[name="{nama}"]').fill(nilai)
        kirim(page, rincian.locator('button[type="submit"]'))

    def b4():
        page = pg('a')
        buka(page, layar(program))
        keg = kegiatan_uji()
        tambah_item(page, keg, 'Honor narasumber', '2,5', 'jam', '1.500.000')
        tambah_item(page, keg, 'Konsumsi peserta', '30', 'kotak', '35.000')
        total = rapat(page.locator('[data-total-rab]').inner_text())
        tambah_item(page, keg, 'Item salah', '2.5', 'jam', '1000')
        ditolak = pesan(page)
        bertahan = page.locator(f'[data-rab-tambah="{keg.pk}"] [name="uraian"]').input_value()
        d.screenshot(page, keluaran, 'b4_rab_ditolak')
        buka(page, layar(program))
        d.screenshot(page, keluaran, 'b4_rab_dua_item')
        jumlah = ItemRAB.objects.filter(kegiatan=keg).count()
        ok = total == 'Rp 4.800.000' and jumlah == 2 and 'koma untuk desimal' in ditolak and bertahan == 'Item salah'
        return ok, f'total="{total}"; item={jumlah}; pesan="{ditolak}"; isian bertahan="{bertahan}"'
    butir('4 dua item RAB, total benar, angka tak terbaca ditolak dengan kalimat', b4)

    def b5():
        page = pg('a')
        buka(page, layar(program))
        keg = kegiatan_uji()
        tombol = page.locator(f'[data-kegiatan="{keg.pk}"] [data-form-kegiatan-hapus] button')
        dialog = []

        def tolak(dg):
            dialog.append(dg.message)
            dg.dismiss()

        page.once('dialog', tolak)
        tombol.click()
        page.wait_for_timeout(800)
        tetap = KegiatanProker.objects.filter(pk=keg.pk).exists()
        hidup = tombol.is_enabled()
        page.once('dialog', lambda dg: dg.accept())
        kirim(page, page.locator(f'[data-kegiatan="{keg.pk}"] [data-rab] button').last)
        sisa = ItemRAB.objects.filter(kegiatan=keg).count()
        ok = bool(dialog) and tetap and hidup and sisa == 1
        return ok, f'dialog="{dialog[:1]}"; dibatalkan tetap ada={tetap}, tombol aktif={hidup}; item sisa={sisa}'
    butir('5 tombol hapus meminta konfirmasi; batal tidak menghapus', b5)

    def b6():
        page = pg('a')
        buka(page, layar(program))
        keg = kegiatan_uji()
        with page.expect_navigation():
            page.locator(f'[data-kegiatan="{keg.pk}"] [data-buka-tor]').click()
        page.wait_for_load_state('load')
        page.fill('form[data-form-tor] [name="latar_belakang"]', 'Kejadian salah identifikasi.\nPerlu pelatihan.')
        page.fill('form[data-form-tor] [name="tujuan"]', 'Kepatuhan identifikasi 100%')
        kirim(page, page.locator('form[data-form-tor] button[type="submit"]'), ganda=True)
        simpan = pesan(page)
        nilai = page.input_value('form[data-form-tor] [name="tujuan"]')
        galat_sebelum = list(pengumpul['a'].galat)
        unggah = 'form[data-form-unggah="tor"]'
        page.set_input_files(f'{unggah} input[type="file"]', files=[
            {'name': 'virus.exe', 'mimeType': 'application/octet-stream', 'buffer': b'MZ' * 20}])
        page.locator(f'{unggah} button[type="submit"]').click()
        page.locator(f'{unggah} [data-status-unggah]:has-text("Gagal")').wait_for()
        status = rapat(page.locator(f'{unggah} [data-status-unggah]').inner_text())
        # Penolakan 400 memang dicatat peramban sebagai galat konsol; hanya galat lain yang dihitung.
        baru = [g for g in pengumpul['a'].galat[len(galat_sebelum):] if 'status of 400' not in g]
        pengumpul['a'].galat = galat_sebelum + baru
        biaya = rapat(page.locator('[data-biaya-tor]').inner_text())
        d.screenshot(page, keluaran, 'b6_tor_1366')
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        buka(page, reverse('akreditasi:proker_tor', args=[program.pk, keg.pk]))
        g = geser(page)
        d.screenshot(page, keluaran, 'b6_tor_768')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        jumlah = BuktiProker.objects.filter(tor__kegiatan=keg).count()
        ok = ('TOR disimpan' in simpan and nilai == 'Kepatuhan identifikasi 100%' and 'virus.exe' in status
              and 'tidak diizinkan' in status and 'MP4' not in status and jumlah == 0 and g <= 0
              and all(t in biaya for t in ('Biaya (dari RAB)', 'Honor narasumber', 'Rp 3.750.000')))
        return ok, f'"{simpan}"; status="{status}"; bukti={jumlah}; geser 768={g}; biaya="{biaya}"'
    butir('6 TOR tersimpan; unggahan .exe ditolak dengan alasan', b6)

    def b7():
        page = pg('a')
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        buka(page, layar(program))
        for el in page.locator('[data-tahap-kegiatan] details > summary').all():
            el.click()
        kecil = page.evaluate('''() => Array.from(document.querySelectorAll(
            '[data-tahap-kegiatan] .btn, [data-tahap-kegiatan] summary, [data-tahap-kegiatan] .form-select,'
            + ' [data-tahap-kegiatan] .form-control, [data-tahap-kegiatan] .form-check-label'))
            .filter(e => e.offsetParent !== null)
            .map(e => [e.tagName, (e.textContent || e.name || '').trim().slice(0, 30),
                       Math.round(e.getBoundingClientRect().height)])
            .filter(x => x[2] < 44)''')
        g = geser(page)
        wadah = page.evaluate('''() => Array.from(document.querySelectorAll('[data-tahap-kegiatan] .table-responsive'))
            .map(e => [e.clientWidth, e.scrollWidth])''')
        d.screenshot(page, keluaran, 'b7_tahap7_768_terbuka')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return not kecil and g <= 0, f'di bawah 44px={kecil[:8]}; geser={g}; wadah tabel={wadah}'
    butir('7 sasaran sentuh minimal 44 px dan tabel lebar menggulir di wadahnya (768 px)', b7)

    def b8():
        page = pg('l3')
        buka(page, layar(data['program_irin']))
        blok = rapat(page.locator('[data-konsolidasi]').inner_text())
        page.locator('[data-konsolidasi]').screenshot(path=str(keluaran / 'b8_konsolidasi.png'))
        d.screenshot(page, keluaran, 'b8_instalasi')
        ok = all(t.lower() in blok.lower() for t in (data['ruang'].name, 'Draf', 'Semua program', 'Sudah ditetapkan',
                                     'Rp 3.750.000', 'Rp 0'))
        return ok, f'"{blok}"'
    butir('8 konsolidasi RAB instalasi menampilkan status dan dua jumlah', b8)

    def b9():
        ProgramKerja.objects.filter(pk=program.pk).update(status='DITETAPKAN')
        page = pg('a')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(program))
            isi_tahap = page.locator('[data-tahap-kegiatan]')
            kendali = isi_tahap.locator('form, button, input, select, textarea').count()
            teks = isi_tahap.inner_text()
            g = geser(page)
            ok = ok and kendali == 0 and 'Pelatihan identifikasi pasien' in teks and g <= 0
            obs.append(f'{lebar}px: kendali={kendali}, geser={g}')
            d.screenshot(page, keluaran, f'b9_baca_{lebar}')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        buka(page, reverse('akreditasi:proker_tor', args=[program.pk, kegiatan_uji().pk]))
        tor = page.locator('[data-tor]')
        kendali = tor.locator('form, button, input, select, textarea').count()
        ok = ok and kendali == 0 and 'Kepatuhan identifikasi 100%' in tor.inner_text()
        d.screenshot(page, keluaran, 'b9_tor_baca')
        return ok, '; '.join(obs) + f'; TOR kendali={kendali}'
    butir('9 program ditetapkan: semua tampil tanpa formulir dan tombol', b9)

    galat = [g for k in pengumpul.values() for g in k.galat]
    laporan.butir('10 tanpa galat konsol dan tanpa 5xx', bool(konteks) and not galat and not galat_5xx,
                  f'{len(konteks)} akun; galat={galat[:10]}; 5xx={galat_5xx[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban PMKP Fase 5: Tahap 7 kegiatan, RAB, Gantt, dan TOR', isi))
