"""Uji peramban Fase 9 Program Kerja: survei kepuasan rawat inap (publik lewat QR dan staf).

Ruang, akun, program, dan tautan dibuat sendiri (kode UJI9-). Sandi acak hanya di memori; token
tautan tidak ditulis ke laporan. Butir: 1 (formulir publik 360 px tanpa sesi), 2 (keyboard),
3 (galat validasi), 4 (kirim, juga tanpa JavaScript), 5 (tautan dari Tahap 6, kelola, QR, cetak),
6 (rekap di bawah 5 respons), 11 (tombol Kembali lalu kirim isian lain), 7 (isian petugas),
14 (rekap penuh dan daftar respons), 15 (validator mengeluarkan respons), 8 (nonaktifkan tautan),
9 (konsol dan galat server), 10 (tombol Saran
AI tidak ada selagi gerbang mati; layanan AI tidak pernah dipanggil), 12 (skrip Saran AI:
gerbang menyala dengan kunci palsu di basis data uji, rute saran dijawab buatan oleh Playwright),
13 (usulan masalah dari PDF buatan skrip, dengan cegatan yang sama; simpan lewat "Jadikan masalah"),
16 (token formulir usang ditolak server sungguhan, centang lepas saat berkas diganti, konfirmasi
sebelum mengganti usulan, gerbang dimatikan sesudah layar dibuka).
"""
import io
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji

LEBAR_PONSEL, LEBAR_UTAMA, TINGGI = 360, 1366, 800
#: Aset halaman (CSS dan skrip) yang boleh diambil peramban selain dari server uji.
HOST_ASET = 'cdn.jsdelivr.net'
USULAN = 'Usulan baris pertama.\n<img src=x onerror="window.__xss=1"><b>tebal</b> & selesai.'


def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import InstrumenSurvei
    from akreditasi.proker_services import survei
    from akreditasi.proker_services.program import buat_program
    from pasien.models import Bed, Ruangan

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    call_command('seed_proker_master', stdout=io.StringIO())
    induk = UnitKerja.objects.filter(is_active=True, jenjang_proker=2).order_by('code').first()
    cap = f'{int(time.time()) % 100000}'
    ruang = UnitKerja.objects.create(
        code=f'UJI9-R{cap}', name=f'Ruang Rawat Inap Uji Sembilan {cap}', level=4,
        jenjang_proker=4, induk_proker=induk)
    ruangan = Ruangan.objects.create(
        kode=f'UJI9R{cap}', nama=f'Ruang Uji {cap}', kelas='1', jenis='RANAP', unit_kerja=ruang)
    Bed.objects.create(ruangan=ruangan, kode_bed='1')
    kepala = User.objects.create_user(f'uji.pmkp9.kepala{cap}', password=sandi)
    UserProfile.objects.update_or_create(user=kepala, defaults={
        'role': 'KEPALA_UNIT', 'unit_kerja': ruang, 'full_name': 'Kepala Ruang Uji'})
    program = buat_program(ruang, timezone.localdate().year, kepala)
    tautan = survei.buat_tautan(ruang, InstrumenSurvei.objects.get(kode='SURVEI-RANAP-1'), kepala)
    return {'ruang': ruang, 'kepala': kepala, 'program': program, 'tautan': tautan}


def jawab(page, nilai=4, lewati=()):
    for n, butir in enumerate(page.locator('fieldset.survei-butir').all(), start=1):
        if n not in lewati:
            butir.locator(f'input[value="{nilai}"]').check()


def ukur(page):
    """(lebar gulir, tinggi terkecil pilihan dan tombol) pada halaman."""
    return page.evaluate("""() => [document.documentElement.scrollWidth,
        Math.min(...[...document.querySelectorAll('.survei-opsi, .survei-kirim')]
            .map(e => e.getBoundingClientRect().height))]""")


def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.proker_models import ResponSurvei

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    ruang, tautan = data['ruang'], data['tautan']
    url_publik = reverse('akreditasi:proker_survei_publik', args=[tautan.token])
    galat_konsol, galat_5xx = [], []

    def halaman(lebar, js=True):
        ctx = browser.new_context(
            viewport={'width': lebar, 'height': TINGGI}, java_script_enabled=js)
        ctx.set_default_timeout(30000)
        page = ctx.new_page()
        pengumpul = d.PengumpulGalat(page)
        galat_konsol.append(pengumpul)
        page.on('response', lambda r: galat_5xx.append(str(r.status))
                if r.status >= 500 else None)
        return page

    def buka(page, url):
        respons = page.goto(base + url)
        page.wait_for_load_state('load')
        return respons

    ponsel = halaman(LEBAR_PONSEL)

    def b1():
        r = buka(ponsel, url_publik)
        d.screenshot(ponsel, keluaran, '01-publik-360')
        ponsel.screenshot(path=str(keluaran / '01a-publik-360-atas.png'))
        lebar, tinggi = ukur(ponsel)
        asing = ponsel.locator('nav, aside, .sidebar, a[href]').count()
        kepala = r.headers
        ok = (r.status == 200 and ponsel.locator('fieldset.survei-butir').count() == 16
              and lebar <= LEBAR_PONSEL and tinggi >= 44 and asing == 0
              and kepala.get('referrer-policy') == 'strict-origin'
              and 'no-store' in kepala.get('cache-control', '')
              and ruang.name in ponsel.inner_text('body'))
        return ok, f'status {r.status}, lebar gulir {lebar}, pilihan terkecil {tinggi}px, tautan/menu {asing}'

    def b2():
        butir = ponsel.locator('fieldset.survei-butir').first
        butir.locator('input[value="1"]').focus()
        ponsel.keyboard.press('Space')
        ponsel.keyboard.press('ArrowDown')
        ponsel.keyboard.press('ArrowDown')
        terpilih = butir.locator('input:checked').get_attribute('value')
        butir.screenshot(path=str(keluaran / '02-keyboard.png'))
        nama = ponsel.get_by_role('group', name='Kecepatan Dokter', exact=False).count()
        return terpilih == '3' and nama == 1, f'terpilih lewat keyboard {terpilih}, grup bernama {nama}'

    def b3():
        buka(ponsel, url_publik)
        jawab(ponsel, lewati=(2, 16))
        ponsel.fill('#saran_1', 'Perawat sangat sabar.')
        ponsel.fill('#lama_dirawat_hari', 'tiga')
        ponsel.get_by_label('Keluarga', exact=True).check()
        ponsel.click('.survei-kirim')
        ponsel.wait_for_selector('.survei-galat')
        ponsel.screenshot(path=str(keluaran / '03-galat-360.png'))
        d.screenshot(ponsel, keluaran, '03b-galat-penuh')
        pesan = ponsel.inner_text('.survei-galat')
        tersisa = ponsel.locator('fieldset.survei-butir input:checked').count()
        ponsel.locator('.survei-galat a', has_text='Pertanyaan 16').click()
        ponsel.screenshot(path=str(keluaran / '03c-loncat-ke-16.png'))
        ok = ('Pertanyaan 2 belum dijawab' in pesan and 'Pertanyaan 16 belum dijawab' in pesan
              and '0 sampai 999' in pesan and tersisa == 14
              and ponsel.input_value('#saran_1') == 'Perawat sangat sabar.'
              and ponsel.get_by_label('Keluarga', exact=True).is_checked()
              and not ResponSurvei.objects.filter(unit=ruang).exists())
        return ok, f'jawaban tersisa {tersisa}; {pesan!r}'

    def b4():
        jawab(ponsel)
        ponsel.fill('#lama_dirawat_hari', '3')
        ponsel.click('.survei-kirim')
        ponsel.wait_for_url(lambda u: '/survei/terima-kasih/' in u)
        ponsel.screenshot(path=str(keluaran / '04-terima-kasih.png'))
        tanpa = halaman(LEBAR_PONSEL, js=False)
        buka(tanpa, url_publik)
        jawab(tanpa, 5)
        tanpa.click('.survei-kirim')
        tanpa.wait_for_url(lambda u: '/survei/terima-kasih/' in u)
        lebar = halaman(LEBAR_UTAMA)
        buka(lebar, url_publik)
        lebar.screenshot(path=str(keluaran / '04b-publik-1366.png'))
        jumlah = ResponSurvei.objects.filter(unit=ruang, mode='PUBLIK').count()
        return jumlah == 2, f'respons publik tersimpan {jumlah} (satu tanpa JavaScript)'

    def b11():
        publik = ResponSurvei.objects.filter(unit=ruang, mode='PUBLIK')
        awal = publik.count()

        def kirim():
            with ponsel.expect_response(lambda r: r.request.method == 'POST') as info:
                ponsel.click('.survei-kirim')
            ponsel.wait_for_load_state('load')
            return info.value.status

        buka(ponsel, url_publik)
        jawab(ponsel, 4)
        kunci = ponsel.input_value('input[name="kunci_kirim"]')
        kirim()
        ponsel.go_back()
        ponsel.wait_for_load_state('load')
        kunci_kembali = ponsel.input_value('input[name="kunci_kirim"]')
        # Sebagian peramban memulihkan halaman lama beserta kuncinya; ditiru di sini.
        ponsel.locator('input[name="kunci_kirim"]').evaluate('(e, v) => e.value = v', kunci)
        jawab(ponsel, 2)
        pertama = kirim()
        ponsel.wait_for_selector('.survei-galat')
        ponsel.screenshot(path=str(keluaran / '11-kunci-terpakai.png'))
        belum = publik.count() == awal + 1
        galat_konsol[0].ambil_dan_kosongkan()  # peramban mencatat status 409
        kedua = kirim()
        ponsel.wait_for_url(lambda u: '/survei/terima-kasih/' in u)
        nilai = set(publik.order_by('-pk').first().jawaban.values_list('nilai', flat=True))
        ok = pertama == 409 and belum and kedua == 302 and publik.count() == awal + 2 and nilai == {2}
        return ok, (f'Kembali memuat kunci {"lama" if kunci_kembali == kunci else "baru"}; dengan '
                    f'kunci lama status {pertama} lalu {kedua}, respons bertambah {publik.count() - awal}')

    staf = halaman(LEBAR_UTAMA)

    def b5():
        if '/accounts/login' in d.login(staf, data['kepala'].username, sandi, base):
            raise RuntimeError('login kepala gagal')
        buka(staf, reverse('akreditasi:proker_program_layar', args=[data['program'].pk]) + '?tahap=6')
        staf.get_by_role('link', name='Kelola survei dan kode QR').click()
        staf.wait_for_load_state('load')
        d.screenshot(staf, keluaran, '05-kelola')
        lebar_qr = staf.locator('img[alt^="Kode QR"]').evaluate('e => e.naturalWidth')
        alamat = base + url_publik in staf.inner_text('main, body')
        staf.get_by_role('link', name='Cetak QR').click()
        staf.wait_for_load_state('load')
        staf.emulate_media(media='print')
        d.screenshot(staf, keluaran, '05b-cetak-qr')
        tombol_hilang = not staf.locator('[data-cetak]').is_visible()
        staf.emulate_media(media='screen')
        ok = lebar_qr > 0 and alamat and tombol_hilang
        return ok, f'QR {lebar_qr}px, alamat tampil {alamat}, tombol hilang saat cetak {tombol_hilang}'

    def b6():
        buka(staf, reverse('akreditasi:proker_survei_rekap', args=[ruang.pk]))
        d.screenshot(staf, keluaran, '06-rekap')
        teks = staf.inner_text('body')
        ok = (staf.locator('[data-rekap-total]').count() == 0 and 'Perawat sangat sabar.' not in teks
              and 'Hasil tampil setelah sedikitnya 5 respons.' in teks
              and '4 diisi sendiri, 0 bersama petugas, 0 dikeluarkan' in teks)
        return ok, staf.inner_text('[data-rekap-sedikit]')

    def b14():
        staf.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        buka(staf, reverse('akreditasi:proker_survei_rekap', args=[ruang.pk]))
        d.screenshot(staf, keluaran, '14-rekap-penuh')
        teks = staf.inner_text('body')
        rekap = (staf.locator('[data-rekap-total]').count() == 1 and 'Perawat sangat sabar.' in teks)
        staf.get_by_role('link', name='Daftar respons').click()
        staf.wait_for_load_state('load')
        d.screenshot(staf, keluaran, '14b-daftar-kepala')
        daftar = (staf.locator('[data-respons]').count() == 5
                  and 'No. RM: 00000001' in staf.inner_text('body')
                  and staf.get_by_role('button', name='Keluarkan respons').count() == 0)
        staf.get_by_role('button', name='Kosongkan saran').first.click()
        staf.wait_for_load_state('load')
        staf.screenshot(path=str(keluaran / '14c-konfirmasi-saran.png'))
        konfirmasi = 'tidak bisa dibatalkan' in staf.inner_text('body')
        staf.get_by_role('link', name='Batal').click()
        staf.wait_for_load_state('load')
        staf.set_viewport_size({'width': LEBAR_PONSEL, 'height': TINGGI})
        lebar = staf.evaluate('document.documentElement.scrollWidth')
        staf.screenshot(path=str(keluaran / '14d-daftar-360.png'))
        ok = rekap and daftar and konfirmasi and lebar <= LEBAR_PONSEL
        return ok, f'rekap {rekap}, daftar {daftar}, konfirmasi {konfirmasi}, lebar gulir {lebar}'

    def b15():
        from django.contrib.auth.models import User
        from django.utils import timezone

        from accounts.models import UserProfile
        from akreditasi.proker_models import PenugasanPMKP

        validator = User.objects.create_user(f'uji.pmkp9.validator{ruang.pk}', password=sandi)
        UserProfile.objects.update_or_create(user=validator, defaults={
            'role': 'STAF', 'unit_kerja': ruang, 'full_name': 'Validator Uji'})
        PenugasanPMKP.objects.create(
            user=validator, unit=ruang, peran='VALIDATOR_DATA', mulai=timezone.localdate())
        layar = halaman(LEBAR_UTAMA)
        if '/accounts/login' in d.login(layar, validator.username, sandi, base):
            raise RuntimeError('login validator gagal')
        buka(layar, reverse('akreditasi:proker_survei_respons', args=[ruang.pk]))
        teks = layar.inner_text('body')
        tersembunyi = '00000001' not in teks and 'Perawat sangat sabar.' not in teks
        layar.locator('[data-respons] input[name="alasan"]').first.fill('Diisi dua kali')
        layar.get_by_role('button', name='Keluarkan respons').first.click()
        layar.wait_for_selector('text=Respons dikeluarkan dari hitungan.')
        d.screenshot(layar, keluaran, '15-daftar-validator')
        buang = ResponSurvei.objects.filter(unit=ruang, dikeluarkan_at__isnull=False)
        keluar = buang.count() == 1 and buang.get().dikeluarkan_oleh == validator
        buka(layar, reverse('akreditasi:proker_survei_rekap', args=[ruang.pk]))
        d.screenshot(layar, keluaran, '15b-rekap-validator')
        teks = layar.inner_text('body')
        hitung = ('1 dikeluarkan' in teks and 'sedikitnya 5 respons' in teks)
        # Tinggal 4 respons: daftar tidak lagi menampilkan indeks per respons.
        buka(layar, reverse('akreditasi:proker_survei_respons', args=[ruang.pk]))
        layar.screenshot(path=str(keluaran / '15c-daftar-di-bawah-5.png'))
        teks = layar.inner_text('body')
        tanpa_nilai = ('sedikitnya 5 respons' in teks
                       and '80,0' not in layar.locator('[data-respons]').all_inner_texts().__str__())
        ok = tersembunyi and keluar and hitung and tanpa_nilai
        return ok, (f'RM dan saran tersembunyi {tersembunyi}, dikeluarkan {keluar}, rekap {hitung}, '
                    f'indeks tersembunyi di bawah 5 {tanpa_nilai}')

    def b7():
        staf.set_viewport_size({'width': LEBAR_PONSEL, 'height': TINGGI})
        buka(staf, reverse('akreditasi:proker_survei_petugas', args=[ruang.pk]))
        lebar, tinggi = ukur(staf)
        staf.screenshot(path=str(keluaran / '07-petugas-360.png'))
        jawab(staf)
        staf.fill('#no_rm', '00000001')
        staf.click('.survei-kirim')
        staf.wait_for_load_state('load')
        staf.wait_for_selector('text=Jawaban survei tersimpan.')
        jumlah = ResponSurvei.objects.filter(unit=ruang, mode='PETUGAS').count()
        ok = jumlah == 1 and lebar <= LEBAR_PONSEL and tinggi >= 44
        return ok, f'respons petugas {jumlah}, lebar gulir {lebar}, pilihan terkecil {tinggi}px'

    def b8():
        buka(staf, reverse('akreditasi:proker_survei_kelola', args=[ruang.pk]))
        staf.screenshot(path=str(keluaran / '08-kelola-360.png'))
        staf.get_by_role('button', name='Nonaktifkan').click()
        staf.wait_for_selector('text=Tautan dinonaktifkan.')
        for p in galat_konsol:  # galat sebelum halaman 404 yang disengaja
            if p.galat:
                return False, str(p.galat)
        r = buka(ponsel, url_publik)
        ponsel.screenshot(path=str(keluaran / '08b-nonaktif.png'))
        for p in galat_konsol:  # peramban mencatat status 404 sebagai galat konsol
            p.ambil_dan_kosongkan()
        ok = r.status == 404 and ruang.name not in ponsel.inner_text('body')
        return ok, f'status {r.status}'

    def b10():
        from akreditasi.proker_services.ai import ai_proker_aktif

        if ai_proker_aktif():
            return False, 'gerbang AI Program Kerja menyala di basis data uji; butir tidak dijalankan'
        staf.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        jumlah = []
        for tahap in (4, 5, 7):
            buka(staf, reverse('akreditasi:proker_program_layar', args=[data['program'].pk])
                 + f'?tahap={tahap}')
            jumlah.append(staf.locator('[data-ai], [data-ai-dokumen]').count()
                          + staf.get_by_text('Saran AI').count())
        d.screenshot(staf, keluaran, '10-tanpa-saran-ai')
        return jumlah == [0, 0, 0], f'tombol atau wadah Saran AI di tahap 4, 5, 7: {jumlah}'

    def b12():
        from urllib.parse import parse_qs, urlsplit

        from akreditasi.models import AuditLog
        from akreditasi.system_models import SystemConfig

        cfg = SystemConfig.get_solo()
        semula = (cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key)
        panggilan_server = AuditLog.objects.filter(model_name='AI_DEEPSEEK').count()
        asing, tertahan, dialog, terima = [], [], [], []
        server_uji = urlsplit(base).netloc

        def saring(route):
            alamat = urlsplit(route.request.url)
            if alamat.netloc == server_uji or (
                    alamat.netloc == HOST_ASET and route.request.method == 'GET'):
                route.fallback()
            else:
                asing.append(route.request.url)
                route.abort()

        def jawab_buatan(isi=None, status=200):
            batas = time.time() + 10
            while not tertahan and time.time() < batas:
                staf.wait_for_timeout(50)
            route = tertahan.pop()
            kirim = parse_qs(route.request.post_data or '', keep_blank_values=True)
            if status == 200:
                route.fulfill(status=200, content_type='application/json', body=json.dumps(isi))
            else:
                route.fulfill(status=status, content_type='text/html', body='<p>ditolak</p>')
            return kirim

        def nyalakan(aktif):
            cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = (
                (True, True, 'sk-palsu-uji') if aktif else semula)
            cfg.save()

        berhasil = {'success': True, 'teks': USULAN, 'hash': 'a' * 64, 'error': ''}
        hasil = {}
        staf.context.route('**/*', saring)
        staf.context.route('**/ai/saran/', lambda route: tertahan.append(route))
        try:
            nyalakan(True)
            time.sleep(11)  # server menyimpan SystemConfig paling lama 10 detik
            staf.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
            layar = reverse('akreditasi:proker_program_layar', args=[data['program'].pk])
            buka(staf, layar + '?tahap=4')
            isian = staf.locator('#bab-pendahuluan')
            kotak = staf.locator('[data-ai][data-bidang="pendahuluan"]')
            tombol = kotak.locator('[data-ai-minta]')
            panel = kotak.locator('[data-ai-panel]')
            pakai = kotak.locator('[data-ai-pakai]')
            hasil['peringatan'] = 'serta nama unit, jenis program, dan tahun program' in kotak.inner_text()

            tombol.click()
            staf.wait_for_timeout(300)
            hasil['tombol mati saat menunggu'] = tombol.is_disabled() and not panel.is_visible()
            kirim = jawab_buatan(berhasil)
            panel.wait_for()
            teks = panel.locator('[data-ai-teks]')
            hasil['panel tampil'] = teks.text_content() == USULAN and tombol.is_enabled()
            hasil['HTML jadi teks'] = (
                teks.locator('img, b').count() == 0 and not staf.evaluate('window.__xss'))
            hasil['isian belum berubah'] = isian.input_value() == ''
            hasil['kirim jenis'] = kirim.get('jenis') == ['pendahuluan']
            kotak.scroll_into_view_if_needed()
            staf.screenshot(path=str(keluaran / '12a-panel-usulan.png'))

            def jawab_dialog(dlg):
                dialog.append(dlg.message)
                dlg.accept() if terima else dlg.dismiss()

            staf.on('dialog', jawab_dialog)
            pakai.click()
            hasil['pakai pada isian kosong tanpa konfirmasi'] = (
                not dialog and isian.input_value() == USULAN
                and kotak.locator('[data-ai-hash]').input_value() == 'a' * 64
                and not panel.is_visible())
            staf.screenshot(path=str(keluaran / '12b-dipakai.png'))

            isian.fill('Tulisan sendiri')
            tombol.click()
            kirim = jawab_buatan(berhasil)
            panel.wait_for()
            hasil['teks sendiri ikut dikirim'] = kirim.get('teks') == ['Tulisan sendiri']
            pakai.click()
            hasil['konfirmasi ditolak, isian tetap'] = (
                len(dialog) == 1 and isian.input_value() == 'Tulisan sendiri')
            terima.append(True)
            pakai.click()
            hasil['konfirmasi diterima, isian diganti'] = (
                len(dialog) == 2 and isian.input_value() == USULAN)
            staf.remove_listener('dialog', jawab_dialog)

            tombol.click()
            jawab_buatan({'success': False, 'teks': '', 'hash': '', 'error': 'Pesan galat buatan.'})
            status = kotak.locator('[data-ai-status]')
            staf.wait_for_function(
                "document.querySelector('[data-bidang=pendahuluan] [data-ai-status]')"
                ".textContent.includes('galat')")
            hasil['galat tampil'] = (
                status.inner_text() == 'Pesan galat buatan.' and not panel.is_visible()
                and tombol.is_enabled())
            staf.screenshot(path=str(keluaran / '12c-galat.png'))

            tombol.click()
            jawab_buatan(status=403)
            staf.wait_for_function(
                "document.querySelector('[data-bidang=pendahuluan] [data-ai-status]')"
                ".textContent.includes('Sesi')")
            hasil['sesi berakhir'] = (
                status.inner_text()
                == 'Sesi berakhir. Salin tulisan Anda, masuk lagi, lalu buka ulang halaman ini.'
                and isian.input_value() == USULAN)
            staf.screenshot(path=str(keluaran / '12d-sesi.png'))

            tombol.click()
            batas = time.time() + 10
            while not tertahan and time.time() < batas:
                staf.wait_for_timeout(50)
            tertahan.pop().fulfill(status=403, content_type='application/json', body=json.dumps(
                {'success': False, 'error': 'Anda tidak lagi bisa menyunting program ini.'}))
            staf.wait_for_function(
                "document.querySelector('[data-bidang=pendahuluan] [data-ai-status]')"
                ".textContent.includes('menyunting')")
            hasil['hak dicabut berpesan sendiri'] = tombol.is_enabled()

            buka(staf, layar + '?tahap=5')
            formulir = staf.locator('form[data-form-masalah]')
            formulir.locator('[name="judul"]').fill('Judul yang baru diketik')
            formulir.locator('[data-ai-minta]').click()
            kirim = jawab_buatan(berhasil)
            formulir.locator('[data-ai-panel]').wait_for()
            hasil['formulir tambah mengirim judul'] = (
                kirim.get('judul') == ['Judul yang baru diketik'] and kirim.get('objek') in (None, ['']))
            staf.set_viewport_size({'width': LEBAR_PONSEL, 'height': TINGGI})
            formulir.locator('[data-ai]').scroll_into_view_if_needed()
            hasil['360 px tanpa gulir samping'] = staf.evaluate(
                'document.documentElement.scrollWidth') <= LEBAR_PONSEL
            staf.screenshot(path=str(keluaran / '12e-ponsel.png'))
        finally:
            nyalakan(False)
            staf.context.unroute('**/ai/saran/')
            staf.context.unroute('**/*')
        for p in galat_konsol:  # peramban mencatat status 403 buatan sebagai galat konsol
            p.galat = [g for g in p.galat if '403' not in g]
        hasil['tidak ada host lain'] = not asing
        hasil['server tidak memanggil AI'] = (
            AuditLog.objects.filter(model_name='AI_DEEPSEEK').count() == panggilan_server)
        gagal = [nama for nama, ok in hasil.items() if not ok]
        return not gagal, f'{len(hasil)} periksa, gagal {gagal}, host lain {asing}'

    def b13():
        from urllib.parse import urlsplit

        from reportlab.pdfgen import canvas

        from akreditasi.models import AuditLog
        from akreditasi.proker_models import MasalahUnit
        from akreditasi.system_models import SystemConfig

        def buat_pdf(baris):
            buf = io.BytesIO()
            kanvas = canvas.Canvas(buf)
            for i, teks in enumerate(baris):
                kanvas.drawString(20, 800 - 14 * i, teks)
            kanvas.save()
            return {'name': 'notulen.pdf', 'mimeType': 'application/pdf', 'buffer': buf.getvalue()}

        cfg = SystemConfig.get_solo()
        semula = (cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key)
        panggilan_server = AuditLog.objects.filter(model_name='AI_DEEPSEEK').count()
        asing, tertahan = [], []
        server_uji = urlsplit(base).netloc
        judul_baru = f'Judul disunting {int(time.time())}'

        def saring(route):
            alamat = urlsplit(route.request.url)
            if alamat.netloc == server_uji or (
                    alamat.netloc == HOST_ASET and route.request.method == 'GET'):
                route.fallback()
            else:
                asing.append(route.request.url)
                route.abort()

        def tahan():
            batas = time.time() + 10
            while not tertahan and time.time() < batas:
                staf.wait_for_timeout(50)
            return tertahan.pop()

        hasil = {}
        staf.context.route('**/*', saring)
        try:
            cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = True, True, 'sk-palsu-uji'
            cfg.save()
            time.sleep(11)  # server menyimpan SystemConfig paling lama 10 detik
            staf.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
            buka(staf, reverse('akreditasi:proker_program_layar', args=[data['program'].pk])
                 + '?tahap=5')
            kotak = staf.locator('[data-ai-dokumen]')
            status = kotak.locator('[data-dokumen-status]')
            tombol = kotak.locator('[data-dokumen-minta]')
            berkas = kotak.locator('input[type=file]')
            hasil['formulir tampil'] = kotak.is_visible()

            # Tanpa cegatan: server menolak PDF tanpa teks sebelum layanan AI dipanggil.
            berkas.set_input_files(buat_pdf(['pendek']))
            kotak.locator('[name="setuju"]').check()
            tombol.click()
            staf.wait_for_function(
                "document.querySelector('[data-dokumen-status]').textContent.includes('berteks')")
            hasil['pdf tanpa teks ditolak server'] = tombol.is_enabled()

            staf.context.route('**/ai/masalah-dokumen/', lambda route: tertahan.append(route))
            berkas.set_input_files(buat_pdf(['Kepatuhan kebersihan tangan masih rendah.'] * 10))
            kotak.locator('[name="setuju"]').check()  # berkas lain, dinyatakan lagi
            tombol.click()
            staf.wait_for_timeout(300)
            hasil['tombol mati saat menunggu'] = tombol.is_disabled()
            route = tahan()
            kirim = route.request.post_data_buffer or b''
            hasil['berkas dan pernyataan terkirim'] = b'%PDF' in kirim and b'name="setuju"' in kirim
            route.fulfill(status=200, content_type='application/json', body=json.dumps({
                'success': True, 'terpotong': True, 'error': '', 'usulan': [
                    {'judul': USULAN.splitlines()[1], 'uraian': USULAN, 'sumber_data': ''},
                    {'judul': 'Usulan kedua', 'uraian': '', 'sumber_data': '5'}]}))
            butir = kotak.locator('form[data-dokumen-simpan]')
            butir.first.wait_for()
            satu = butir.first
            hasil['dua usulan'] = butir.count() == 2
            hasil['HTML jadi teks'] = (
                kotak.locator('img, b').count() == 0 and not staf.evaluate('window.__xss')
                and satu.locator('[name="uraian"]').input_value() == USULAN)
            hasil['bagian awal disebut'] = 'hanya bagian awalnya' in status.inner_text()

            simpan = satu.locator('button')
            simpan.click()  # sumber belum dipilih: peramban menahan
            staf.wait_for_timeout(300)
            hasil['tanpa sumber data tidak terkirim'] = (
                satu.locator('[data-simpan-status]').inner_text() == '')
            satu.locator('[name="judul"]').fill(judul_baru)
            satu.locator('[name="sumber_data"]').select_option('2')
            kotak.scroll_into_view_if_needed()
            staf.screenshot(path=str(keluaran / '13a-usulan.png'))
            simpan.click()
            staf.wait_for_function(
                "document.querySelector('[data-simpan-status]').textContent.includes('Disimpan')")
            masalah = MasalahUnit.objects.filter(program=data['program'], judul=judul_baru)
            hasil['tersimpan sesuai suntingan'] = (
                masalah.count() == 1 and masalah.get().sumber_data == '2')
            hasil['butir terkunci, lainnya tetap'] = (
                simpan.is_disabled() and butir.nth(1).locator('button').is_enabled())
            staf.screenshot(path=str(keluaran / '13b-tersimpan.png'))
            staf.set_viewport_size({'width': LEBAR_PONSEL, 'height': TINGGI})
            kotak.scroll_into_view_if_needed()
            hasil['360 px tanpa gulir samping'] = staf.evaluate(
                'document.documentElement.scrollWidth') <= LEBAR_PONSEL
            staf.screenshot(path=str(keluaran / '13c-ponsel.png'))
            kotak.locator('[data-dokumen-muat] a').click()
            staf.wait_for_load_state('load')
            hasil['muat ulang menampilkan masalah'] = (
                judul_baru in staf.locator('[data-daftar-masalah]').inner_text())
        finally:
            cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = semula
            cfg.save()
            staf.context.unroute('**/ai/masalah-dokumen/')
            staf.context.unroute('**/*')
        hasil['tidak ada host lain'] = not asing
        hasil['server tidak memanggil AI'] = (
            AuditLog.objects.filter(model_name='AI_DEEPSEEK').count() == panggilan_server)
        gagal = [nama for nama, ok in hasil.items() if not ok]
        return not gagal, f'{len(hasil)} periksa, gagal {gagal}, host lain {asing}'

    def b16():
        from reportlab.pdfgen import canvas

        from akreditasi.models import AuditLog
        from akreditasi.system_models import SystemConfig

        def buat_pdf(nama):
            buf = io.BytesIO()
            kanvas = canvas.Canvas(buf)
            for i in range(10):
                kanvas.drawString(20, 800 - 14 * i, 'Kepatuhan kebersihan tangan masih rendah.')
            kanvas.save()
            return {'name': nama, 'mimeType': 'application/pdf', 'buffer': buf.getvalue()}

        def usulan(judul):
            return json.dumps({'success': True, 'terpotong': False, 'error': '', 'usulan': [
                {'judul': judul, 'uraian': '', 'sumber_data': '5'}]})

        def tunggu(pemilih, potongan):
            staf.wait_for_function(
                '([p, t]) => document.querySelector(p).textContent.includes(t)',
                arg=[pemilih, potongan])

        sesi = 'Sesi berakhir. Salin tulisan Anda, masuk lagi, lalu buka ulang halaman ini.'
        usangkan = ("document.querySelectorAll('[name=csrfmiddlewaretoken]')"
                    ".forEach(i => i.value = 'u'.repeat(64))")
        cfg = SystemConfig.get_solo()
        semula = (cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key)
        panggilan_server = AuditLog.objects.filter(model_name='AI_DEEPSEEK').count()
        dialog, terima, jawaban, hasil = [], [], [], {}

        def jawab_dialog(dlg):
            dialog.append(dlg.message)
            dlg.accept() if terima else dlg.dismiss()

        try:
            cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = True, True, 'sk-palsu-uji'
            cfg.save()
            time.sleep(11)
            staf.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
            layar = reverse('akreditasi:proker_program_layar', args=[data['program'].pk])

            # A1: token usang, jawaban custom_csrf_failure dari server sungguhan.
            buka(staf, layar + '?tahap=4')
            staf.evaluate(usangkan)
            kotak = staf.locator('[data-ai][data-bidang="pendahuluan"]')
            with staf.expect_response('**/ai/saran/') as tolak:
                kotak.locator('[data-ai-minta]').click()
            hasil['server menjawab csrf_error'] = (
                tolak.value.status == 403 and tolak.value.json().get('csrf_error') is True)
            tunggu('[data-bidang=pendahuluan] [data-ai-status]', 'Sesi')
            hasil['saran: pesan sesi'] = kotak.locator('[data-ai-status]').inner_text() == sesi

            buka(staf, layar + '?tahap=5')
            kotak = staf.locator('[data-ai-dokumen]')
            berkas = kotak.locator('input[type=file]')
            setuju = kotak.locator('[name="setuju"]')
            tombol = kotak.locator('[data-dokumen-minta]')
            status = kotak.locator('[data-dokumen-status]')
            staf.evaluate(usangkan)
            berkas.set_input_files(buat_pdf('satu.pdf'))
            setuju.check()
            tombol.click()
            tunggu('[data-dokumen-status]', 'Sesi')
            hasil['dokumen: pesan sesi'] = status.inner_text() == sesi

            # A5
            berkas.set_input_files(buat_pdf('dua.pdf'))
            hasil['centang lepas saat berkas diganti'] = not setuju.is_checked()

            # A6
            buka(staf, layar + '?tahap=5')
            staf.on('dialog', jawab_dialog)

            def jawab(route):
                route.fulfill(status=200, content_type='application/json',
                              body=usulan(f'Usulan ke-{len(jawaban) + 1}'))
                jawaban.append(1)

            staf.context.route('**/ai/masalah-dokumen/', jawab)
            berkas.set_input_files(buat_pdf('satu.pdf'))
            setuju.check()
            tombol.click()
            judul = kotak.locator('form[data-dokumen-simpan] [name="judul"]')
            judul.wait_for()
            judul.fill('Suntingan saya')
            tombol.click()
            staf.wait_for_timeout(500)
            hasil['batal: daftar dan suntingan tetap'] = (
                len(dialog) == 1 and len(jawaban) == 1 and judul.input_value() == 'Suntingan saya')
            staf.screenshot(path=str(keluaran / '16a-batal-ganti.png'))
            terima.append(True)
            tombol.click()
            staf.wait_for_function(
                "document.querySelector('form[data-dokumen-simpan] [name=judul]')"
                ".value === 'Usulan ke-2'")
            hasil['setuju: daftar diganti'] = len(dialog) == 2 and judul.count() == 1

            # A1 pada penyimpanan
            staf.evaluate(usangkan)
            simpan = kotak.locator('form[data-dokumen-simpan]')
            simpan.locator('button').click()
            tunggu('[data-simpan-status]', 'Sesi')
            hasil['simpan: pesan sesi'] = simpan.locator('[data-simpan-status]').inner_text() == sesi
            staf.screenshot(path=str(keluaran / '16b-sesi.png'))

            # A7
            buka(staf, layar + '?tahap=5')
            staf.context.unroute('**/ai/masalah-dokumen/')
            cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = semula
            cfg.save()
            time.sleep(11)
            berkas.set_input_files(buat_pdf('tiga.pdf'))
            setuju.check()
            tombol.click()
            tunggu('[data-dokumen-status]', 'diaktifkan')
            hasil['gerbang mati disebut'] = status.inner_text() == 'Bantuan AI belum diaktifkan.'
            staf.screenshot(path=str(keluaran / '16c-gerbang-mati.png'))
        finally:
            cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = semula
            cfg.save()
            staf.context.unroute('**/ai/masalah-dokumen/')
            staf.remove_listener('dialog', jawab_dialog)
        for p in galat_konsol:  # status 403 dan 404 yang disengaja
            p.galat = [g for g in p.galat if '403' not in g and '404' not in g]
        hasil['server tidak memanggil AI'] = (
            AuditLog.objects.filter(model_name='AI_DEEPSEEK').count() == panggilan_server)
        gagal = [nama for nama, ok in hasil.items() if not ok]
        return not gagal, f'{len(hasil)} periksa, gagal {gagal}'

    def b9():
        sisa = [g for p in galat_konsol for g in p.galat]
        return not sisa and not galat_5xx, f'galat konsol {sisa}, 5xx {galat_5xx}'

    for nama, page, fungsi in (
            ('1 formulir publik 360 px', ponsel, b1), ('2 keyboard dan fieldset', ponsel, b2),
            ('3 galat validasi', ponsel, b3), ('4 kirim', ponsel, b4),
            ('11 Kembali lalu kirim isian lain', ponsel, b11), ('5 kelola dan QR', staf, b5),
            ('6 rekap di bawah 5 respons', staf, b6), ('7 petugas', staf, b7),
            ('14 rekap penuh dan daftar respons', staf, b14),
            ('15 validator mengeluarkan respons', None, b15),
            ('8 nonaktifkan tautan', staf, b8),
            ('10 tanpa tombol Saran AI', staf, b10),
            ('12 skrip Saran AI', staf, b12),
            ('13 usulan dari PDF', staf, b13),
            ('16 pesan dan alur usulan', staf, b16),
            ('9 konsol', None, b9)):
        uji(nama, page, fungsi)


if __name__ == '__main__':
    # Hanya proses server: panggilan https keluarnya gagal di proxy yang tidak ada. Chromium
    # tidak boleh mewarisinya, karena di Linux aset CDN ikut gagal dimuat.
    proxy = 'http://127.0.0.1:9'
    sys.exit(d.jalankan('Uji peramban Fase 9: survei kepuasan', isi,
                        env_server={'HTTPS_PROXY': proxy, 'https_proxy': proxy, 'NO_PROXY': ''}))
