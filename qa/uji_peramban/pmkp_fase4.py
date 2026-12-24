"""Uji peramban Fase 4 Program Kerja: Tahap 2 (validasi data PMKP 5, berita acara PDF, grading insiden).

Data awal dibuat lewat ORM dan ``petakan_jenjang_proker``; langkah pengguna lewat peramban dengan peran nyata
(tanpa superuser): validator di instalasi, kepala unit, dan kepala instalasi (pengesah). Sandi acak hanya
hidup di memori. Butir: s1, 1 (matriks 1366 dan 768 px), 2 (rutin), 3 (ditolak, isian bertahan),
4 (lonjakan kasus berkelompok lalu disahkan), 5 (unduh BAV), 6 (grading dan "Buka laporan"), 7 (sampel acak),
8 (klik ganda), 9 (batas 100 baris kasus), 10 (pindah tahun data dan grading insiden tahun program), 12 (galat).
"""
import datetime as dt
import io
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji, rapat

PREFIKS = 'uji.pmkp4.'
LEBAR_UTAMA, LEBAR_SEMPIT, TINGGI = 1366, 768, 900
FORM = 'form[data-form-validasi]'


# --------------------------------------------------------------------------- data
def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import BuktiProker, DataUnitTahunan, PenugasanPMKP
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    aktif = UnitKerja.objects.filter(is_active=True).select_related('induk_proker')
    irin = aktif.get(code='IRIN')
    unit = aktif.filter(jenjang_proker=4, induk_proker=irin).order_by('code').first()

    def akun(nama, role, unit_kerja, nama_lengkap):
        user = User.objects.create_user(PREFIKS + nama, password=sandi)
        UserProfile.objects.update_or_create(
            user=user, defaults={'role': role, 'unit_kerja': unit_kerja, 'full_name': nama_lengkap})
        return user

    u = {'l3': akun('l3', 'KEPALA_UNIT', irin, 'Kepala Instalasi Uji'),
         'a': akun('a', 'KEPALA_UNIT', unit, 'Kepala Ruang Uji'),
         'v': akun('v', 'STAF_NAKES', irin, 'Validator Uji'),
         'p': akun('p', 'STAF_NAKES', unit, 'Pengumpul Uji')}
    PenugasanPMKP.objects.create(user=u['v'], unit=irin, peran='VALIDATOR_DATA')
    PenugasanPMKP.objects.create(user=u['p'], unit=unit, peran='PENGUMPUL_DATA')

    tahun = timezone.localdate().year
    program = buat_program(unit, tahun, u['a'])

    def indikator(kode, nama, nilai):
        ind = IndikatorMutu.objects.create(
            nama_indikator=nama, kode_indikator=kode, unit=unit, jenis='IMU', dimensi_mutu='KESELAMATAN',
            numerator='Jumlah patuh', denominator='Jumlah pasien', target_nilai=90, arah_target='MIN')
        for bulan, n in enumerate(nilai, 1):
            CatatanIndikator.objects.create(
                indikator=ind, bulan=bulan, tahun=tahun - 1, nilai_numerator=n, nilai_denominator=100)
        return ind

    lonjakan = indikator('UJI4-1', 'Kepatuhan identifikasi pasien', [50, 50, 50, 80, 62, 63])
    rutin = indikator('UJI4-2', 'Kepatuhan cuci tangan sebelum tindakan', [70, 71, 72, 72, 73, 74, 73, 72])

    kini = timezone.now()
    for jenis, jam in (('KTD', 72), ('KNC', 5)):
        InsidenKeselamatan.objects.create(
            unit=unit, tanggal_kejadian=dt.date(tahun - 1, 3, 3), jenis_insiden=jenis,
            tingkat_keparahan='MINOR', lokasi_kejadian='Lokasi rahasia uji', deskripsi_kejadian='Isi rahasia uji',
            diketahui_at=kini - dt.timedelta(hours=jam), dilaporkan_at=kini)
    # Insiden tahun program: hanya tampil setelah tahun data dipindah (butir 10).
    InsidenKeselamatan.objects.create(
        unit=unit, tanggal_kejadian=dt.date(tahun, 1, 5), jenis_insiden='KPC', tingkat_keparahan='MINOR',
        lokasi_kejadian='Lokasi rahasia uji', deskripsi_kejadian='Isi rahasia uji',
        diketahui_at=kini - dt.timedelta(hours=1), dilaporkan_at=kini)
    data_unit = DataUnitTahunan.objects.create(unit=unit, tahun=tahun - 1)
    BuktiProker.objects.create(
        jenis='LAINNYA', nama='register-mutu.pdf', file_url='https://uji.supabase.co/x.pdf', data_unit=data_unit)
    return {'tahun': tahun, 'unit': unit, 'irin': irin, 'program': program, 'u': u,
            'lonjakan': lonjakan, 'rutin': rutin}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.proker_models import ValidasiDataIndikator
    from akreditasi.risiko_models import InsidenKeselamatan

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    program, lonjakan, rutin = data['program'], data['lonjakan'], data['rutin']
    layar = reverse('akreditasi:proker_program_layar', args=[program.pk]) + '?tahap=2'

    konteks, pengumpul, waktu_login, galat_5xx = {}, [], [], []

    def pg(peran):
        if peran not in konteks:
            # Login dibatasi 8 request per menit per IP: paling banyak 3 login per 62 detik.
            if len(waktu_login) >= 3:
                time.sleep(max(0, 62 - (time.monotonic() - waktu_login[-3])))
            waktu_login.append(time.monotonic())
            ctx = browser.new_context(viewport={'width': LEBAR_UTAMA, 'height': TINGGI}, accept_downloads=True)
            ctx.set_default_timeout(15000)
            page = ctx.new_page()
            pengumpul.append(d.PengumpulGalat(page))
            page.on('response', lambda r: galat_5xx.append(f'{r.status} {r.url}') if r.status >= 500 else None)
            if '/accounts/login' in d.login(page, PREFIKS + peran, sandi, base):
                raise RuntimeError(f'login {peran} gagal; url akhir {page.url}')
            konteks[peran] = page
        return konteks[peran]

    def buka(page, url=layar):
        page.goto(base + url)
        page.wait_for_load_state('load')

    def kirim(page, lokator):
        with page.expect_navigation():
            lokator.click()
        page.wait_for_load_state('load')

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def sel(page, ind, bulan):
        return page.locator(
            f'tr[data-indikator="{ind.kode_indikator}"] td[data-bulan="{bulan}"]')

    def pilih_pengumpul(page):
        page.select_option(f'{FORM} [name="pengumpul"]', str(data['u']['p'].pk))

    def butir(nama, fungsi):
        uji(nama, None, fungsi)

    def s1():
        return True, f'unit {data["unit"].code}, program {program.nomor}, data tahun {data["tahun"] - 1}'
    butir('s1 data awal', s1)

    def b1():
        page = pg('v')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_SEMPIT):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page)
            geser = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
            tabel = page.locator('[data-matriks-validasi]')
            kartu = page.locator('.pmkp-isi-tahap').bounding_box()
            wadah = page.locator('[data-matriks-validasi]').locator('xpath=..').bounding_box()
            teks = [rapat(sel(page, lonjakan, b).inner_text()) for b in (1, 4, 5, 12)]
            ok = (ok and geser <= 0 and tabel.is_visible() and teks == ['Belum', 'Belum', 'Tak wajib', 'Kosong']
                  and wadah['x'] + wadah['width'] <= kartu['x'] + kartu['width'] + 1)
            obs.append(f'{lebar}px: geser halaman={geser}, lebar wadah matriks={round(wadah["width"])}, sel={teks}')
            d.screenshot(page, keluaran, f'b1_tahap2_{lebar}')
            d.screenshot(page, keluaran, f'b1_layar_{lebar}', full_page=False)
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('1 matriks tampil pada 1366 dan 768 px tanpa geser halaman, status berupa teks', b1)

    def b7():
        page = pg('v')
        buka(page)
        page.select_option('#pilih-indikator', str(rutin.pk))
        page.select_option('#pilih-bulan', '5')
        kirim(page, page.locator('button[name="acak"]'))
        teks = rapat(page.locator('[data-sampel-acak]').inner_text())
        seed = page.input_value(f'{FORM} [name="seed_acak"]')
        return bool(seed) and seed in teks, f'"{teks}"'
    butir('7 sampel acak RME menampilkan seed dan mengisi isian seed', b7)

    def b2():
        page = pg('v')
        buka(page)
        with page.expect_navigation():
            sel(page, rutin, 6).locator('a').click()
        page.wait_for_load_state('load')
        terpilih = (page.input_value(f'{FORM} [name="indikator"]'), page.input_value(f'{FORM} [name="bulan"]'),
                    page.input_value(f'{FORM} [name="pemicu"]'))
        pilih_pengumpul(page)
        page.fill(f'{FORM} [name="populasi"]', '100')
        page.fill(f'{FORM} [name="sesuai"]', '29')
        kirim(page, page.locator(f'{FORM} button[type="submit"]'))
        teks = pesan(page)
        status = rapat(sel(page, rutin, 6).inner_text())
        d.screenshot(page, keluaran, 'b2_rutin_tercatat')
        ok = (terpilih == (str(rutin.pk), '6', 'RUTIN') and 'Tervalidasi' in teks and status == 'Valid')
        return ok, f'terisi dari sel={terpilih}; pesan="{teks}"; sel={status}'
    butir('2 validasi rutin dicatat dari sel matriks', b2)

    def b3():
        page = pg('v')
        buka(page)
        page.select_option(f'{FORM} [name="indikator"]', str(rutin.pk))
        page.select_option(f'{FORM} [name="bulan"]', '7')
        page.select_option(f'{FORM} [name="pemicu"]', 'RUTIN')
        pilih_pengumpul(page)
        page.fill(f'{FORM} [name="populasi"]', '100')
        page.fill(f'{FORM} [name="sesuai"]', '31')
        page.fill(f'{FORM} [name="catatan"]', 'Catatan yang harus bertahan')
        sebelum = ValidasiDataIndikator.objects.count()
        kirim(page, page.locator(f'{FORM} button[type="submit"]'))
        teks = pesan(page)
        sisa = [page.input_value(f'{FORM} [name="{n}"]') for n in (
            'indikator', 'bulan', 'pengumpul', 'populasi', 'sesuai', 'catatan')]
        harap = [str(rutin.pk), '7', str(data['u']['p'].pk), '100', '31', 'Catatan yang harus bertahan']
        d.screenshot(page, keluaran, 'b3_ditolak')
        ok = ('melebihi jumlah sampel (30)' in teks and sisa == harap and page.url.endswith('?tahap=2')
              and ValidasiDataIndikator.objects.count() == sebelum)
        return ok, f'pesan="{teks}"; isian={sisa}; url={page.url}'
    butir('3 penolakan menampilkan pesan dan isian bertahan', b3)

    def b8():
        page = pg('v')
        buka(page)
        page.select_option(f'{FORM} [name="indikator"]', str(rutin.pk))
        page.select_option(f'{FORM} [name="bulan"]', '8')
        page.select_option(f'{FORM} [name="pemicu"]', 'RUTIN')
        pilih_pengumpul(page)
        page.fill(f'{FORM} [name="populasi"]', '100')
        page.fill(f'{FORM} [name="sesuai"]', '30')
        sebelum = ValidasiDataIndikator.objects.count()
        kiriman = []
        catat = lambda r: kiriman.append(r.url) if r.method == 'POST' else None
        page.on('request', catat)
        with page.expect_navigation():
            page.locator(f'{FORM} button[type="submit"]').dblclick()
        page.wait_for_load_state('load')
        page.remove_listener('request', catat)
        tambah = ValidasiDataIndikator.objects.count() - sebelum
        teks = pesan(page)
        return tambah == 1 and len(kiriman) == 1 and 'Tervalidasi' in teks, (
            f'kiriman POST={len(kiriman)}; validasi baru={tambah}; "{teks}"')
    butir('8 klik ganda pada Simpan validasi mengirim sekali', b8)

    def b9():
        page = pg('v')
        buka(page)
        page.select_option(f'{FORM} [name="pemicu"]', 'LONJAKAN')
        tombol = page.locator(f'{FORM} [data-tambah-baris]')
        for _ in range(95):
            tombol.click()
        jumlah = page.locator(f'{FORM} [data-baris-kasus]').count()
        mati = tombol.is_disabled()
        page.locator(f'{FORM} [data-hapus-baris]').click()
        hidup = tombol.is_enabled()
        return jumlah == 100 and mati and hidup, f'baris={jumlah}; tambah nonaktif={mati}; aktif lagi={hidup}'
    butir('9 baris kasus berhenti di 100', b9)

    def b4():
        page = pg('v')
        buka(page)
        page.select_option(f'{FORM} [name="indikator"]', str(lonjakan.pk))
        page.select_option(f'{FORM} [name="bulan"]', '4')
        page.select_option(f'{FORM} [name="pemicu"]', 'LONJAKAN')
        tersembunyi = not page.locator(f'{FORM} [name="populasi"]').is_visible()
        pilih_pengumpul(page)
        page.locator(f'{FORM} [data-tambah-baris]').click()
        jumlah_baris = page.locator(f'{FORM} [data-baris-kasus]').count()
        page.locator(f'{FORM} [data-hapus-baris]').click()
        sesudah_hapus = page.locator(f'{FORM} [data-baris-kasus]').count()
        for n, (kasus, jumlah, bukti, penyebab) in enumerate((
                ('Pasien rawat ulang musim hujan', '50', 'Register ruangan', 'Lonjakan kasus musiman'),
                ('Rujukan dari puskesmas', '30', 'Surat rujukan dan register', 'Pembukaan jalur rujukan baru'))):
            for nama, nilai in (('kasus', kasus), ('jumlah', jumlah), ('bukti', bukti), ('penyebab', penyebab)):
                page.locator(f'{FORM} [name="{nama}"]').nth(n).fill(nilai)
        d.screenshot(page, keluaran, 'b4_formulir_lonjakan')
        kirim(page, page.locator(f'{FORM} button[type="submit"]'))
        teks = pesan(page)
        menunggu = rapat(sel(page, lonjakan, 4).inner_text())
        tanpa_sahkan = page.locator('[data-form-sahkan]').count() == 0

        kepala = pg('l3')
        buka(kepala)
        d.screenshot(kepala, keluaran, 'b4_sebelum_sahkan')
        kirim(kepala, kepala.locator('[data-form-sahkan] button'))
        sah = pesan(kepala)
        akhir = rapat(sel(kepala, lonjakan, 4).inner_text())
        d.screenshot(kepala, keluaran, 'b4_disahkan')
        d.screenshot(kepala, keluaran, 'b4_disahkan_layar', full_page=False)
        v = ValidasiDataIndikator.objects.get(indikator=lonjakan)
        ok = (tersembunyi and jumlah_baris == 6 and sesudah_hapus == 5 and 'Menunggu pengesahan' in teks
              and menunggu == 'Menunggu' and tanpa_sahkan and 'disahkan' in sah and akhir == 'Valid'
              and v.status == 'TERVALIDASI' and v.sesuai == 80)
        return ok, (f'populasi tersembunyi={tersembunyi}; baris={jumlah_baris}->{sesudah_hapus}; "{teks}"; '
                    f'sel={menunggu}; validator tanpa tombol={tanpa_sahkan}; "{sah}"; sel={akhir}')
    butir('4 lonjakan dengan kasus berkelompok lalu disahkan kepala instalasi', b4)

    def b5():
        page = pg('l3')
        buka(page)
        v = ValidasiDataIndikator.objects.get(indikator=lonjakan)
        with page.expect_download() as info:
            page.locator(f'tr[data-validasi="{v.nomor_berita_acara}"] a:text-is("Unduh BAV")').click()
        unduhan = info.value
        tujuan = keluaran / unduhan.suggested_filename
        unduhan.save_as(tujuan)
        isi_ = tujuan.read_bytes()
        ok = isi_.startswith(b'%PDF') and unduhan.suggested_filename == f'{v.nomor_berita_acara}.pdf'
        return ok, f'{unduhan.suggested_filename}, {len(isi_)} byte, awal={isi_[:8]!r}'
    butir('5 unduh berita acara validasi (PDF)', b5)

    def b6():
        validator = pg('v')
        buka(validator)
        tanpa = validator.locator('[data-form-grading]').count()
        page = pg('a')
        buka(page)
        identitas = 'rahasia' in page.content().lower()
        insiden = InsidenKeselamatan.objects.get(jenis_insiden='KTD', deskripsi_kejadian__startswith='Isi rahasia uji')
        with page.expect_navigation():
            page.locator(f'[data-buka-laporan="{insiden.pk}"]').click()
        page.wait_for_load_state('load')
        laporan_terbuka = page.url.endswith(f'/insiden/{insiden.pk}/') and 'Isi rahasia uji' in page.content()
        d.screenshot(page, keluaran, 'b6_laporan_insiden', full_page=False)
        buka(page)
        form = page.locator(f'tr[data-insiden="{insiden.pk}"] [data-form-grading]')
        form.locator('select').select_option('KUNING')
        kirim(page, form.locator('button'))
        teks = pesan(page)
        baris = rapat(page.locator(f'tr[data-insiden="{insiden.pk}"]').inner_text())
        insiden.refresh_from_db()
        d.screenshot(page, keluaran, 'b6_grading')
        page.locator('[data-tabel-insiden]').screenshot(path=str(keluaran / 'b6_tabel_insiden.png'))
        unduh = page.locator('[data-tahap-validasi] [data-bukti-unduh]').count()
        ok = (tanpa == 0 and insiden.grading == 'KUNING' and 'disimpan' in teks and 'Terlambat lapor' in baris
              and 'RCA' in baris and 'Dalam tenggat' in baris and not identitas and unduh == 1 and laporan_terbuka)
        return ok, (f'tombol grading untuk validator={tanpa}; "{teks}"; baris="{baris}"; '
                    f'identitas tampil={identitas}; dokumen={unduh}; Buka laporan={laporan_terbuka}')
    butir('6 grading oleh kepala unit; validator tidak melihat tombol grading', b6)

    def b10():
        page = pg('a')
        buka(page)
        tahun = data['tahun']
        insiden = InsidenKeselamatan.objects.get(jenis_insiden='KPC', deskripsi_kejadian__startswith='Isi rahasia uji')
        baris_insiden = f'tr[data-insiden="{insiden.pk}"]'
        tersembunyi = page.locator(baris_insiden).count() == 0
        label = page.locator('[data-label-tahun-data]')
        with page.expect_navigation():
            label.locator(f'a:text-is("{tahun}")').click()
        page.wait_for_load_state('load')
        form = page.locator(f'{baris_insiden} [data-form-grading]')
        form.locator('select').select_option('BIRU')
        kirim(page, form.locator('button'))
        teks = pesan(page)
        terpilih = rapat(label.locator('[aria-current]').inner_text())
        insiden.refresh_from_db()
        d.screenshot(page, keluaran, 'b10_tahun_program')
        ok = (tersembunyi and insiden.grading == 'BIRU' and 'disimpan' in teks and terpilih == str(tahun)
              and page.url.endswith(f'?tahap=2&tahun={tahun}'))
        return ok, (f'tersembunyi di tahun {tahun - 1}={tersembunyi}; "{teks}"; tahun terpilih={terpilih}; '
                    f'url={page.url}')
    butir('10 pindah ke tahun program, grading insiden, kembali ke tahun yang sama', b10)

    for peran, page in konteks.items():
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        buka(page)
        d.screenshot(page, keluaran, f'akhir_{peran}_768')

    galat = [g for k in pengumpul for g in k.galat]
    laporan.butir('12 tanpa galat konsol dan tanpa 5xx', bool(konteks) and not galat and not galat_5xx,
                  f'{len(konteks)} akun; galat={galat[:10]}; 5xx={galat_5xx[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban PMKP Fase 4: Tahap 2 validasi dan grading', isi))
