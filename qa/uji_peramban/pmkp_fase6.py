"""Uji peramban Fase 6 Program Kerja: Tahap 8 (pelaksanaan, UANG, rapat) dan Tahap 9 (lampu, RTL).

Unit, akun, program, indikator, dan kegiatan dibuat sendiri (kode UJI6-), karena database CI juga berisi
data demo. Langkah pengguna lewat peramban sebagai kepala ruang dan kepala instalasi (tanpa superuser).
Sandi acak hanya hidup di memori. Butir: s1, 1 (catat pelaksanaan), 2 (empat bukti UANG, panel kiri
lengkap), 3 (rapat bulanan, isian ditolak bertahan), 4 (lampu pada 1366 dan 768 px), 5 (ajukan ditolak
dengan tautan), 6 (buat dan isi RTL), 7 (ajukan berhasil), 8 (roll-up), 16 (formulir hanya untuk RTL yang
dipilih, angka capaian panjang, insiden tanpa lokasi), 9 (sasaran sentuh), 10 (pembaca), 11 (galat). Bukti pada EP (dijalankan sebelum butir 10): 12 (tercermin ke EP berkebutuhan tunggal), 13 (pilih
kebutuhan bukti), 14 (hapus berkonfirmasi, tanda "sumber dihapus"), 15 (hapus berkas yang tidak dicerminkan). Unggahan lokal tanpa Supabase tersimpan di media/bukti.
"""
import datetime as dt
import io
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji, rapat

PREFIKS = 'uji.pmkp6.'
LEBAR_UTAMA, LEBAR_SEMPIT, TINGGI = 1366, 768, 900
PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'


# --------------------------------------------------------------------------- data
def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import Category, EvidenceReq, Framework, StandardItem, UnitKerja
    from akreditasi.proker_models import (
        KegiatanProker, MasalahUnit, ProgramIndikator, ProgramKerja, ValidasiDataIndikator,
    )
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    induk = UnitKerja.objects.filter(is_active=True, jenjang_proker=2).order_by('code').first()
    cap = f'{int(time.time()) % 100000}'

    def unit(kode, nama, jenjang, atasan):
        return UnitKerja.objects.create(
            code=f'UJI6-{kode}{cap}', name=nama, level=jenjang, jenjang_proker=jenjang,
            induk_proker=atasan)

    irin = unit('I', f'Instalasi Uji Enam {cap}', 3, induk)
    ruang_a = unit('A', f'Ruang Uji Enam A {cap}', 4, irin)
    ruang_b = unit('B', f'Ruang Uji Enam B {cap}', 4, irin)

    # EP milik uji ini sendiri pada katalog yang berlaku: satu dan dua kebutuhan bukti.
    kerangka = Framework.active() or Framework.objects.create(name=f'Uji Enam {cap}', version=cap)
    pokja = Category.objects.create(framework=kerangka, code=f'U6{cap}', name='Uji Enam')
    ep = {}
    for kunci, judul in (('satu', ['SPO identifikasi']), ('dua', ['SPO pelaporan', 'Notulen rapat'])):
        ep[kunci] = StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='Uji', code=f'U6{cap} EP {len(judul)}',
            description=f'Elemen uji dengan {len(judul)} kebutuhan bukti')
        for teks in judul:
            EvidenceReq.objects.create(standard_item=ep[kunci], category_type='D', title=teks)
    ruang_a.standar_terkait = {pokja.code: []}
    ruang_a.save(update_fields=['standar_terkait'])

    def akun(nama, role, unit_kerja, nama_lengkap):
        user = User.objects.create_user(f'{PREFIKS}{nama}{cap}', password=sandi)
        UserProfile.objects.update_or_create(
            user=user, defaults={'role': role, 'unit_kerja': unit_kerja,
                                 'full_name': nama_lengkap})
        return user

    u = {'a': akun('a', 'KEPALA_UNIT', ruang_a, 'Kepala Ruang Uji A'),
         'b': akun('b', 'KEPALA_UNIT', ruang_b, 'Kepala Ruang Uji B'),
         'l3': akun('l3', 'KEPALA_UNIT', irin, 'Kepala Instalasi Uji'),
         'baca': akun('baca', 'STAF', ruang_a, 'Staf Pembaca Uji')}
    tahun = timezone.localdate().year
    prog_a = buat_program(ruang_a, tahun, u['a'])
    prog_b = buat_program(ruang_b, tahun, u['b'])
    prog_irin = buat_program(irin, tahun, u['l3'])
    ProgramKerja.objects.filter(pk=prog_a.pk).update(status='DISETUJUI')

    def indikator(kode, nama, program, unit_kerja):
        ind = IndikatorMutu.objects.create(
            nama_indikator=nama, kode_indikator=f'UJI6-{kode}{cap}', unit=unit_kerja, jenis='IMU',
            dimensi_mutu='KESELAMATAN', numerator='Patuh', denominator='Pasien', target_nilai=100)
        ProgramIndikator.objects.create(program=program, indikator=ind, status_penetapan='DISETUJUI')
        return ind

    def catat(ind, th, bulan, n):
        CatatanIndikator.objects.create(
            indikator=ind, tahun=th, bulan=bulan, nilai_numerator=n, nilai_denominator=100)

    ind_a = indikator('A', 'Kepatuhan identifikasi pasien', prog_a, ruang_a)
    for bulan, n in ((1, 100), (2, 90), (3, 70), (4, 95)):
        catat(ind_a, tahun, bulan, n)
    ValidasiDataIndikator.objects.create(
        indikator=ind_a, tahun=tahun, bulan=4, pemicu='RUTIN', metode='REABSTRAKSI',
        populasi=100, sampel=30, sesuai=10, status='PERLU_KOREKSI')
    # Program B: dua bulan merah pada tahun data, sehingga pengajuan terhalang (F6-R2).
    ind_b = indikator('B', 'Kepatuhan kebersihan tangan', prog_b, ruang_b)
    for bulan in (1, 2):
        catat(ind_b, tahun - 1, bulan, 50)
    MasalahUnit.objects.create(program=prog_b, judul='Kebersihan tangan belum patuh')
    kegiatan = KegiatanProker.objects.create(
        program=prog_a, rincian='Rapat koordinasi mutu', jadwal_bulan=[1, 12], urutan=1)
    for n, rincian in enumerate((
            'Pelatihan identifikasi pasien bagi seluruh perawat dan bidan ruangan',
            'Supervisi kepatuhan kebersihan tangan', 'Audit kelengkapan rekam medis',
            'Sosialisasi alur pelaporan insiden keselamatan pasien'), start=2):
        KegiatanProker.objects.create(
            program=prog_a, rincian=rincian, jadwal_bulan=[n, n + 3, n + 6], urutan=n)
    return {'u': u, 'prog_a': prog_a, 'prog_b': prog_b, 'prog_irin': prog_irin, 'ind_a': ind_a,
            'ind_b': ind_b, 'kegiatan': kegiatan, 'tahun': tahun, 'ep': ep, 'hari_ini': timezone.localdate()}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.core.files.storage import default_storage
    from django.urls import reverse

    from akreditasi.models import EvidenceFile
    from akreditasi.proker_models import (
        BuktiProker, PelaksanaanKegiatan, RapatMonev, RencanaTindakLanjut,
    )

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    prog_a, prog_b, keg, tahun = data['prog_a'], data['prog_b'], data['kegiatan'], data['tahun']

    def layar(prog, tahap):
        return reverse('akreditasi:proker_program_layar', args=[prog.pk]) + f'?tahap={tahap}'

    konteks, pengumpul, galat_5xx, waktu_login = {}, {}, [], []

    def pg(peran):
        if peran not in konteks:
            ctx = browser.new_context(viewport={'width': LEBAR_UTAMA, 'height': TINGGI})
            ctx.set_default_timeout(15000)
            page = ctx.new_page()
            pengumpul[peran] = d.PengumpulGalat(page)
            page.on('response', lambda r: galat_5xx.append(f'{r.status} {r.url}') if r.status >= 500 else None)
            # Batas login 8 panggilan per 60 detik per IP: paling banyak 3 login per 62 detik.
            if len(waktu_login) >= 3:
                time.sleep(max(0, 62 - (time.monotonic() - waktu_login[-3])))
            waktu_login.append(time.monotonic())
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

    def buka_rincian(lokator):
        if lokator.get_attribute('open') is None:
            lokator.locator('summary').click()

    sel_1 = layar(prog_a, 8) + f'&kegiatan={keg.pk}&bulan=1#catat'
    rincian_1 = f'[data-catat="{keg.pk}-1"]'

    def butir(nama, fungsi):
        uji(nama, None, fungsi)

    butir('s1 data awal', lambda: (True, f'program {prog_a.nomor} dan {prog_b.nomor}, tahun {tahun}'))

    def b1():
        page = pg('a')
        buka(page, layar(prog_a, 8))
        kirim(page, page.locator(f'[data-sel="{keg.pk}-1"] a'))
        rincian = page.locator(rincian_1)
        rincian.locator('[name="tanggal"]').fill(f'{tahun}-01-01')
        rincian.locator('[name="realisasi_biaya"]').fill('1.500.000')
        rincian.locator('[name="catatan"]').fill('Dihadiri seluruh penanggung jawab')
        kiriman = []
        catat = lambda r: kiriman.append(r.url) if r.method == 'POST' else None
        page.on('request', catat)
        kirim(page, rincian.locator('button[type="submit"]'), ganda=True)
        page.remove_listener('request', catat)
        jumlah = PelaksanaanKegiatan.objects.filter(kegiatan=keg).count()
        blok = rapat(page.locator(rincian_1).inner_text())
        belum = page.locator(f'[data-sel="{keg.pk}-12"] a').count()
        formulir = page.locator('[data-form-pelaksanaan]').count()
        ok = (jumlah == 1 and len(kiriman) == 1 and 'Dilakukan' in blok and 'Rp 1.500.000' in blok
              and 'Undangan: Belum' in blok and (data['hari_ini'].month == 12 or belum == 0)
              and formulir == 1 and f'bulan=1' in page.url)
        return ok, f'baris={jumlah}; POST={len(kiriman)}; "{blok[:220]}"; "{pesan(page)}"'
    butir('1 pelaksanaan tercatat sekali walau tombol diklik ganda', b1)

    def b2():
        page = pg('a')
        buka(page, sel_1)
        form = f'{rincian_1} form[data-form-unggah="pelaksanaan"]'
        jenis_bawaan = []
        for nama in ('undangan', 'absensi', 'materi', 'notulensi'):
            jenis_bawaan.append(page.input_value(f'{form} [name="jenis"]'))
            page.set_input_files(f'{form} input[type="file"]', files=[
                {'name': f'{nama}.pdf', 'mimeType': 'application/pdf', 'buffer': PDF}])
            with page.expect_navigation():
                page.locator(f'{form} button[type="submit"]').click()
            page.wait_for_load_state('load')
        blok = rapat(page.locator(rincian_1).inner_text())
        sel = rapat(page.locator(f'[data-sel="{keg.pk}-1"]').inner_text())
        panel = rapat(page.locator('[data-zona="2a"]').inner_text())
        unduh = page.locator(f'{rincian_1} a[aria-label^="Unduh"]').count()
        jumlah = BuktiProker.objects.filter(pelaksanaan__kegiatan=keg).count()
        d.screenshot(page, keluaran, 'b2_tahap8_1366')
        ok = (jumlah == 4 and unduh == 4 and 'UANG lengkap: 1 dari 1' in panel
              and 'UANG lengkap' in sel and f'bulan=1' in page.url
              and all(f'{s}: Ada' in blok for s in ('Undangan', 'Absensi', 'Materi', 'Notulensi')))
        return ok, f'bukti={jumlah}; jenis bawaan={jenis_bawaan}; tombol unduh={unduh}; panel lengkap={"UANG lengkap: 1 dari 1" in panel}'
    butir('2 empat bukti UANG terunggah dan panel kiri menyebut lengkap', b2)

    def b3():
        page = pg('a')
        buka(page, layar(prog_a, 8))
        baru = page.locator('[data-rapat-baru="BULANAN"]')
        buka_rincian(baru)
        besok = data['hari_ini'] + dt.timedelta(days=1)
        baru.locator('[name="periode"]').select_option('1')
        baru.locator('[name="tanggal"]').fill(besok.isoformat())
        baru.locator('[name="ringkasan"]').fill('Capaian Januari dibahas')
        kirim(page, baru.locator('button[type="submit"]'))
        ditolak = pesan(page)
        bertahan = baru.locator('[name="ringkasan"]').input_value()
        baru.locator('[name="tanggal"]').fill(data['hari_ini'].isoformat())
        baru.locator('[name="keputusan"]').fill('Pelatihan diulang')
        kirim(page, baru.locator('button[type="submit"]'))
        jumlah = RapatMonev.objects.filter(program=prog_a).count()
        daftar = rapat(page.locator('[data-rapat="BULANAN"]').inner_text())
        d.screenshot(page, keluaran, 'b3_rapat')
        ok = ('masa depan' in ditolak and bertahan == 'Capaian Januari dibahas' and jumlah == 1
              and 'Pelatihan diulang' in daftar)
        return ok, f'pesan="{ditolak}"; bertahan="{bertahan}"; rapat={jumlah}'
    butir('3 rapat bulanan tercatat; isian yang ditolak bertahan', b3)

    def b4():
        page = pg('a')
        obs, ok = [], True
        ind = data['ind_a']
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(prog_a, 9))
            g = geser(page)
            wadah = page.locator('[data-wadah-lampu]').evaluate('e => [e.clientWidth, e.scrollWidth]')
            sel = {k: rapat(page.locator(f'[data-sel="{ind.pk}-{k}"]').inner_text())
                   for k in ('B1', 'B2', 'B3', 'B4', 'TW2')}
            ok = (ok and g <= 0 and wadah[1] > wadah[0] and 'Hijau 100%' in sel['B1']
                  and 'Kuning 90%' in sel['B2'] and 'Merah 70%' in sel['B3'])
            if data['hari_ini'].month > 4:
                ok = ok and 'Dikunci untuk koreksi' in sel['B4']
            obs.append(f'{lebar}px: geser={g}, wadah={wadah}, sel={sel}')
            d.screenshot(page, keluaran, f'b4_monev_{lebar}')
            page.locator('[data-wadah-lampu]').screenshot(path=str(keluaran / f'b4_lampu_{lebar}.png'))
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('4 lampu berteks; tabel menggulir di wadahnya pada 1366 dan 768 px', b4)

    def ajukan(page):
        buka(page, layar(prog_b, 1))
        kirim(page, page.locator('[data-zona="3"] button[value="AJUKAN"]'))

    def b5():
        page = pg('b')
        ajukan(page)
        teks = pesan(page)
        tautan = page.locator('main .alert[role="alert"] a')
        ada = tautan.count()
        d.screenshot(page, keluaran, 'b5_ajukan_ditolak')
        prog_b.refresh_from_db()
        ok = 'RTL belum dibuat' in teks and ada == 1 and prog_b.status == 'DRAF'
        return ok, f'"{teks}"; tautan={ada}; status={prog_b.status}'
    butir('5 pasangan merah menghalangi pengajuan dan pesannya bertautan', b5)

    def b6():
        page = pg('b')
        ajukan(page)
        kirim(page, page.locator('main .alert[role="alert"] a'))
        di_tahap_9 = 'tahap=9' in page.url and page.url.endswith('#wajib-rtl')
        awal = rapat(page.locator('[data-wajib-rtl]').inner_text())
        kirim(page, page.locator('[data-form-buat-rtl] button'))
        rtl = RencanaTindakLanjut.objects.get(program=prog_b)
        kartu = page.locator(f'[data-isi-rtl="{rtl.pk}"]')
        terbuka = kartu.get_attribute('open') is not None
        kartu.locator('[name="akar1"]').fill('Cairan antiseptik sering habis')
        kartu.locator('[name="akar2"]').fill('Permintaan ulang tidak terjadwal')
        kartu.locator('[name="rtl_capa"]').fill('Jadwalkan permintaan mingguan')
        kartu.locator('[name="pj"]').fill('Ns. Uji Enam')
        kartu.locator('[name="waktu_selesai"]').fill(f'{tahun}-12-31')
        kirim(page, kartu.locator('button[type="submit"]'))
        rtl.refresh_from_db()
        akhir = rapat(page.locator('[data-wajib-rtl]').inner_text())
        d.screenshot(page, keluaran, 'b6_rtl_lengkap')
        ok = (di_tahap_9 and 'Belum dibuat' in awal and terbuka and len(rtl.akar_masalah) == 2
              and 'Keadaan RTL: Lengkap' in akhir)
        return ok, f'url tahap 9={di_tahap_9}; awal="{awal[:120]}"; terbuka={terbuka}; akar={rtl.akar_masalah}'
    butir('6 dari tautan penolakan, RTL dibuat dan diisi di layar yang sama', b6)

    def b7():
        page = pg('b')
        ajukan(page)
        prog_b.refresh_from_db()
        d.screenshot(page, keluaran, 'b7_diajukan')
        return prog_b.status == 'DIAJUKAN', f'status={prog_b.status}; "{pesan(page)}"'
    butir('7 pengajuan berhasil setelah RTL lengkap', b7)

    def b8():
        page = pg('l3')
        buka(page, layar(data['prog_irin'], 9))
        blok = rapat(page.locator('[data-rollup]').inner_text())
        page.locator('[data-rollup]').screenshot(path=str(keluaran / 'b8_rollup.png'))
        buka(pg('a'), layar(prog_a, 9))
        tanpa = pg('a').locator('[data-rollup]').count() == 0
        # inner_text mengikuti huruf kapital CSS pada kepala tabel.
        ok = 'hijau' in blok.lower() and 'program tanpa data' in blok.lower() and tanpa
        return ok, f'"{blok}"; ruang tanpa roll-up={tanpa}'
    butir('8 roll-up tampil di instalasi dan tidak di ruang', b8)

    def b16():
        from akreditasi.risiko_models import InsidenKeselamatan

        InsidenKeselamatan.objects.create(
            unit=prog_b.unit, tanggal_kejadian=data['hari_ini'], jenis_insiden='KTD',
            tingkat_keparahan='MINOR', lokasi_kejadian='Kamar Tn. Rahasia',
            deskripsi_kejadian='Uji', grading='MERAH')
        besar = RencanaTindakLanjut.objects.create(
            program=prog_b, pemicu='MANUAL', tahun=tahun, capaian=100_000_000, target=100,
            rtl_capa='Perbaiki pencatatan numerator dan denominator indikator. ' * 20)
        page = pg('b')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(prog_b, 9))
            tanpa = page.locator('[data-form-rtl]').count()
            tahap = rapat(page.locator('[data-tahap-monev]').inner_text())
            g = geser(page)
            d.screenshot(page, keluaran, f'b16_ringkasan_{lebar}')
            kirim(page, page.locator(f'[data-rtl="{besar.pk}"]').get_by_role(
                'link', name='Isi atau ubah RTL'))
            satu = page.locator('[data-form-rtl]').count()
            kartu = page.locator(f'[data-rtl="{besar.pk}"]')
            teks = rapat(kartu.inner_text())
            g2 = geser(page)
            kecil = page.evaluate("""() => Array.from(document.querySelectorAll(
                '[data-tahap-monev] .btn, [data-tahap-monev] summary, [data-tahap-monev] .form-control, [data-tahap-monev] .form-select'))
                .filter(e => e.offsetParent !== null)
                .map(e => Math.round(e.getBoundingClientRect().height)).filter(h => h < 44)""")
            kartu.screenshot(path=str(keluaran / f'b16_rtl_terbuka_{lebar}.png'))
            ok = (ok and tanpa == 0 and satu == 1 and g <= 0 and g2 <= 0
                  and f'rtl={besar.pk}' in page.url and '100000000 dari target 100' in teks
                  and 'Rahasia' not in tahap and 'Insiden KTD #' in tahap
                  and (lebar == LEBAR_UTAMA or not kecil))
            obs.append(f'{lebar}px: form tanpa pilihan={tanpa}, dipilih={satu}, geser={g}/{g2}, '
                       f'di bawah 44px={kecil[:5]}')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('16 formulir hanya untuk RTL terpilih; angka panjang utuh; insiden tanpa lokasi', b16)

    def b9():
        page = pg('a')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, sel_1.split('#')[0])  # dari atas, agar tangkapan penuh tidak tertimpa kepala
            g = geser(page)
            ok = ok and g <= 0
            obs.append(f'matriks {lebar}px: geser={g}')
            d.screenshot(page, keluaran, f'b9_tahap8_{lebar}')
        for tahap, akar in ((8, '[data-tahap-pelaksanaan]'), (9, '[data-tahap-monev]')):
            buka(page, sel_1 if tahap == 8 else layar(prog_a, tahap))
            for el in page.locator(f'{akar} details > summary').all():
                el.click()
            kecil = page.evaluate('''(akar) => Array.from(document.querySelectorAll(
                ['.pmkp-matriks-pelaksanaan a', '.btn', 'summary', '.form-select', '.form-control', '[data-daftar-bukti] a', '.alert a']
                .map(s => akar + ' ' + s).join(',')))
                .filter(e => e.offsetParent !== null)
                .map(e => [e.tagName, (e.textContent || e.name || '').trim().slice(0, 30),
                           Math.round(e.getBoundingClientRect().height)])
                .filter(x => x[2] < 44)''', akar)
            g = geser(page)
            ok = ok and not kecil and g <= 0
            obs.append(f'tahap {tahap}: di bawah 44px={kecil[:8]}, geser={g}')
            d.screenshot(page, keluaran, f'b9_tahap{tahap}_768_terbuka')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('9 sasaran sentuh minimal 44 px dan tanpa geser halaman (768 px)', b9)

    def url_ep(ep):
        return reverse('akreditasi:ep_detail', args=[ep.pk])

    def baris_bukti(page, bukti):
        return page.locator(f'{rincian_1} li', has=page.locator(f'[data-bukti-unduh="{bukti.pk}"]')).first

    def bukti_bernama(nama):
        return BuktiProker.objects.get(pelaksanaan__kegiatan=keg, nama=nama)

    def c1():
        page, ep = pg('a'), data['ep']['satu']
        buka(page, sel_1)
        form = f'{rincian_1} form[data-form-unggah="pelaksanaan"]'
        page.fill(f'{form} [name="ep"]', ep.code)
        page.set_input_files(f'{form} input[type="file"]', files=[
            {'name': 'bukti-ep.pdf', 'mimeType': 'application/pdf', 'buffer': PDF}])
        kirim(page, page.locator(f'{form} button[type="submit"]'))
        bukti = bukti_bernama('bukti-ep.pdf')
        baris = rapat(baris_bukti(page, bukti).inner_text())
        d.screenshot(page, keluaran, 'c1_tercermin_tahap8')
        buka(page, url_ep(ep))
        isi_ep = rapat(page.locator('main').inner_text())
        d.screenshot(page, keluaran, 'c1_halaman_ep')
        jumlah = EvidenceFile.objects.filter(requirement__standard_item=ep).count()
        ok = (jumlah == 1 and f'Tampil di halaman EP {ep.code}' in baris
              and 'bukti-ep.pdf' in isi_ep and 'sumber dihapus' not in isi_ep)
        return ok, f'salinan={jumlah}; baris="{baris}"'
    butir('12 bukti yang diunggah dengan kode EP tampil di halaman EP', c1)

    def c2():
        page, ep = pg('a'), data['ep']['dua']
        bukti = bukti_bernama('undangan.pdf')
        buka(page, sel_1)
        cermin = page.locator(f'[data-bukti-cermin="{bukti.pk}"]')
        buka_rincian(cermin)
        cermin.locator('[name="ep"]').fill(ep.code)
        kirim(page, cermin.locator('button[type="submit"]'))
        pilihan = page.locator('[data-pilih-requirement] [name="requirement"]').count()
        belum = EvidenceFile.objects.filter(requirement__standard_item=ep).count()
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        kecil = page.evaluate("""() => Array.from(document.querySelectorAll(
            '[data-pilih-requirement] .btn, [data-pilih-requirement] label'))
            .map(e => Math.round(e.getBoundingClientRect().height)).filter(h => h < 44)""")
        g = geser(page)
        d.screenshot(page, keluaran, 'c2_pilih_kebutuhan_768')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        kedua = ep.evidence_reqs.order_by('pk')[1]
        page.check(f'[name="requirement"][value="{kedua.pk}"]')
        kirim(page, page.locator('[data-pilih-requirement] button[type="submit"]'))
        salinan = list(EvidenceFile.objects.filter(requirement__standard_item=ep))
        baris = rapat(baris_bukti(page, bukti).inner_text())
        ok = (pilihan == 2 and belum == 0 and not kecil and g <= 0 and len(salinan) == 1
              and salinan[0].requirement_id == kedua.pk and f'halaman EP {ep.code}' in baris
              and 'bulan=1' in page.url)
        return ok, f'pilihan={pilihan}; di bawah 44px={kecil}; salinan={len(salinan)}; baris="{baris}"'
    butir('13 EP dengan dua kebutuhan bukti meminta pilihan lalu menaruhnya di sana', c2)

    def c3():
        page, ep = pg('a'), data['ep']['satu']
        bukti = bukti_bernama('bukti-ep.pdf')
        path = bukti.path
        buka(page, sel_1)
        tombol = baris_bukti(page, bukti).get_by_role('button', name='Hapus bukti-ep.pdf')
        tanya = []
        page.once('dialog', lambda dlg: (tanya.append(dlg.message), dlg.dismiss()))
        tombol.click()
        page.wait_for_timeout(500)
        batal = BuktiProker.objects.filter(pk=bukti.pk).exists()
        page.once('dialog', lambda dlg: (tanya.append(dlg.message), dlg.accept()))
        kirim(page, tombol)
        hilang = not BuktiProker.objects.filter(pk=bukti.pk).exists()
        teks = pesan(page) or rapat(' '.join(page.locator('main .alert').all_inner_texts()))
        d.screenshot(page, keluaran, 'c3_terhapus')
        buka(page, url_ep(ep))
        isi_ep = rapat(page.locator('main').inner_text())
        d.screenshot(page, keluaran, 'c3_sumber_dihapus')
        ok = (batal and hilang and len(tanya) == 2 and 'bukti-ep.pdf' in tanya[0]
              and 'bukti-ep.pdf' in isi_ep and 'sumber dihapus' in isi_ep.lower()
              and default_storage.exists(path))
        return ok, f'batal={batal}; hilang={hilang}; konfirmasi={tanya[:1]}; "{teks}"'
    butir('14 hapus meminta konfirmasi; salinan EP tetap dan bertanda sumber dihapus', c3)

    def c4():
        page = pg('a')
        bukti = bukti_bernama('materi.pdf')
        ada = default_storage.exists(bukti.path)
        buka(page, sel_1)
        page.once('dialog', lambda dlg: dlg.accept())
        kirim(page, baris_bukti(page, bukti).get_by_role('button', name='Hapus materi.pdf'))
        blok = rapat(page.locator(rincian_1).inner_text())
        ok = (ada and not default_storage.exists(bukti.path) and 'Materi: Belum' in blok
              and not BuktiProker.objects.filter(pk=bukti.pk).exists())
        d.screenshot(page, keluaran, 'c4_hapus_berkas')
        return ok, f'berkas semula ada={ada}; "{blok[:200]}"'
    butir('15 bukti tanpa salinan terhapus beserta berkasnya', c4)

    def b10():
        page = pg('baca')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            for tahap, akar, teks_wajib in ((8, '[data-tahap-pelaksanaan]', 'undangan.pdf'),
                                            (9, '[data-tahap-monev]', 'Hijau 100%')):
                buka(page, sel_1 if tahap == 8 else layar(prog_a, tahap))
                blok = page.locator(akar)
                kendali = blok.locator('form, button, input, select, textarea').count()
                g = geser(page)
                ada = teks_wajib in blok.inner_text()
                ok = ok and kendali == 0 and g <= 0 and ada
                obs.append(f'{lebar}px tahap {tahap}: kendali={kendali}, geser={g}, isi={ada}')
                d.screenshot(page, keluaran, f'b10_baca_{tahap}_{lebar}')
        return ok, '; '.join(obs)
    butir('10 pembaca melihat semuanya tanpa formulir', b10)

    galat = [g for k in pengumpul.values() for g in k.galat]
    laporan.butir('11 tanpa galat konsol dan tanpa 5xx', bool(konteks) and not galat and not galat_5xx,
                  f'{len(konteks)} akun; galat={galat[:10]}; 5xx={galat_5xx[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban PMKP Fase 6: Tahap 8 pelaksanaan dan Tahap 9 monev', isi))
