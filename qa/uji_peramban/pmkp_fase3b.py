"""Uji peramban penutup Fase 3B Program Kerja: pemetaan jenjang, akun uji, layar Penugasan PMKP, kesiapan alur,
dan alur 2027 dari program dibuat sampai "Ditetapkan".

Data awal hanya ``petakan_jenjang_proker`` dan ``siapkan_akun_uji_proker`` (sama dengan rencana produksi) ditambah
satu akun ADMIN_RS uji. Langkah selanjutnya lewat peramban; ORM hanya untuk memeriksa hasil dan mencari id isian.
Sandi acak dari ``sandi_acak()`` hanya hidup di memori dan tidak pernah dicetak.

Butir: s1, p1, p2, p3, k1, k2, e1, e2, e3, v1, v2, j1, j2.

Urutan persetujuan sebenarnya (menurut ``proker_services/alur.py``):
1. uji.pj.bangsal  AJUKAN    RK-UNIT   DRAF -> DIAJUKAN
   (e3: uji.ka.irj mencoba menyetujuinya, 403)
   (uji.ka.irin mencoba AJUKAN PRG-INST lebih dulu: ditolak selagi RK-UNIT belum disetujui)
2. uji.ka.irin     SETUJUI   RK-UNIT   DIAJUKAN -> DISETUJUI
3. uji.ka.irin     AJUKAN    PRG-INST  DRAF -> DIAJUKAN
4. uji.kabid.yanmed TERUSKAN PRG-INST  DIAJUKAN -> DIREVIEW
5. uji.kabid.yanmed AJUKAN   PRG-BID   DRAF -> DIAJUKAN
6. uji.dirut       TETAPKAN  PRG-INST  DIREVIEW -> DITETAPKAN (RK-UNIT ikut DITETAPKAN berantai)
7. uji.dirut       TETAPKAN  PRG-BID   DIAJUKAN -> DITETAPKAN
8. uji.dirut       TETAPKAN  PRG-RS    DRAF -> DITETAPKAN
Urutan eksekusi butir: s1, p1, p2, p3, k1, e1, e3 (di tengah e2), e2, k2, v1, v2, j1, j2.
"""
import io
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji, rapat

TAHUN = 2027
LEBAR_UTAMA = 1366
LEBAR_SEMPIT = 768
TINGGI = 900
ADMIN = 'uji.admin.pmkp3b'
DIRUT, KABID, KAIRIN, KAIRJ, PJ = (
    'uji.dirut', 'uji.kabid.yanmed', 'uji.ka.irin', 'uji.ka.irj', 'uji.pj.bangsal')
UNIT_KOSONG = 'ICU'  # L4 tanpa kepala, di bawah instalasi (INTENSIF) yang juga tanpa kepala
JUDUL_MASALAH = 'Keterlambatan asesmen awal pasien bangsal dewasa (uji 3B)'
NAMA_INDIKATOR = 'Kepatuhan asesmen awal 24 jam (uji 3B)'
# (kunci, akun pembuat, awalan nomor, kode unit, jenis)
PROGRAM = (
    ('rs', DIRUT, 'PRG-RS', 'DIRUT', 'PRG_RS'),
    ('bid', KABID, 'PRG-BID', 'BID-YANMED', 'PRG_BID'),
    ('inst', KAIRIN, 'PRG-INST', 'IRIN', 'PRG_INST'),
    ('rk', PJ, 'RK-UNIT', 'BANGSAL-DEWASA', 'RK_UNIT'),
)


def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command

    from accounts.models import UserProfile

    keluar = io.StringIO()
    call_command('petakan_jenjang_proker', stdout=keluar)
    os.environ['AKUN_UJI_PASSWORD'] = sandi
    try:
        call_command('siapkan_akun_uji_proker', stdout=keluar)
    finally:
        del os.environ['AKUN_UJI_PASSWORD']
    admin = User.objects.create_user(ADMIN, password=sandi)
    UserProfile.objects.update_or_create(
        user=admin, defaults={'role': 'ADMIN_RS', 'full_name': 'Akun Uji Admin RS 3B'})
    return keluar.getvalue()


def isi(keluaran, laporan, base, browser):
    from django.contrib.auth.models import User
    from django.urls import reverse
    from django.utils import timezone

    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import (
        DataUnitTahunan, MasalahUnit, PenugasanPMKP, PersetujuanProker, ProgramIndikator, ProgramKerja,
    )

    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    ringkasan = siapkan_data(sandi)
    hari_ini = timezone.localdate()

    konteks, pengumpul, galat_5xx, waktu_login, halaman, pesan_alur = {}, [], [], [], set(), []
    terakhir = []  # halaman akun yang terakhir dipakai, untuk bukti butir GAGAL

    def rute(nama, *args):
        return reverse('akreditasi:' + nama, args=args)

    def unit(kode):
        return UnitKerja.objects.get(code=kode)

    def akun(username):
        return User.objects.get(username=username)

    def catat_5xx(peran, resp):
        if resp.status >= 500:
            galat_5xx.append(f'[{peran}] {resp.status} {resp.url}')
        return resp

    def pg(username):
        """Halaman milik akun; login sekali saja lalu dipakai ulang."""
        if username in konteks:
            terakhir[:] = [konteks[username]]
            return konteks[username]
        # Batas login 8 panggilan/60 detik per IP (GET dan POST dihitung): paling banyak 3 login per 62 detik.
        if len(waktu_login) >= 3:
            time.sleep(max(0, 62 - (time.monotonic() - waktu_login[-3])))
        waktu_login.append(time.monotonic())
        ctx = browser.new_context(viewport={'width': LEBAR_UTAMA, 'height': TINGGI})
        ctx.set_default_timeout(15000)
        page = ctx.new_page()
        pengumpul.append((username, d.PengumpulGalat(page)))
        page.on('response', lambda r: catat_5xx(username, r))
        page.on('framenavigated',
                lambda f: halaman.add(f.url.split('?')[0]) if f == page.main_frame else None)
        akhir = d.login(page, username, sandi, base)
        if '/accounts/login' in akhir:
            raise RuntimeError(f'login {username} gagal; url akhir {akhir}')
        konteks[username] = page
        terakhir[:] = [page]
        return page

    def butir(nama, fungsi):
        """Seperti ``Uji``, tetapi buktinya diambil dari halaman yang terakhir dipakai saat butir selesai."""
        def bukti():
            if not terakhir:
                return ''
            berkas = 'gagal_' + nama.split()[0]
            foto(terakhir[0], berkas)
            return f'; {uji.keadaan(terakhir[0])} [screenshot {berkas}.png]'

        def dengan_bukti():
            try:
                ok, obs = fungsi()
            except Exception as exc:  # noqa: BLE001
                baris = str(exc).strip().splitlines()
                return False, f'Pengecualian {type(exc).__name__}: {baris[0] if baris else ""}{bukti()}'
            return ok, obs if ok else obs + bukti()
        uji(nama, None, dengan_bukti)

    def buka(page, url):
        return page.goto(base + url)

    def kirim(page, tombol):
        with page.expect_navigation():
            page.click(tombol)

    def pesan(page):
        return ' / '.join(rapat(t) for t in page.locator('div.alert[role="alert"]').all_inner_texts())

    def minta(username, url, form=None):
        """Permintaan dengan sesi akun tanpa membuka halaman (403 tidak mengotori konsol)."""
        ctx = pg(username).context
        if form is None:
            return catat_5xx(username, ctx.request.get(base + url, max_redirects=0))
        token = next(c['value'] for c in ctx.cookies() if c['name'] == 'csrftoken')
        return catat_5xx(username, ctx.request.post(
            base + url, form=form, max_redirects=0, headers={'X-CSRFToken': token, 'Referer': base + '/'}))

    def buka_dari_menu(page, teks):
        buka(page, rute('proker_program_daftar'))
        page.click('#prokerMenu')
        with page.expect_navigation():
            page.click(f'.proker-menu a.dropdown-item:text-is("{teks}")')

    def foto(page, nama):
        d.screenshot(page, keluaran, nama)

    # ------------------------------------------------------------------ s1
    def s1():
        bangsal = UnitKerja.objects.select_related('induk_proker').get(code='BANGSAL-DEWASA')
        induk = bangsal.induk_proker.code if bangsal.induk_proker else None
        n_akun = User.objects.filter(
            username__in=(DIRUT, KABID, KAIRIN, KAIRJ, PJ, 'uji.validator.pmkp'), is_active=True,
            is_staff=False, is_superuser=False).count()
        tugas = sorted(PenugasanPMKP.objects.filter(aktif=True, user__username__startswith='uji.')
                       .values_list('user__username', 'unit__code', 'peran'))
        harap_tugas = [(PJ, 'BANGSAL-DEWASA', 'PJ_PMKP_UNIT'),
                       ('uji.validator.pmkp', 'BID-YANMED', 'VALIDATOR_DATA')]
        ok = (bangsal.jenjang_proker == 4 and induk == 'IRIN' and n_akun == 6 and tugas == harap_tugas)
        return ok, f'BANGSAL-DEWASA jenjang={bangsal.jenjang_proker} induk={induk}; akun={n_akun}; penugasan={tugas}'
    butir('s1 pemetaan, enam akun, dua penugasan', s1)
    laporan.tambah_catatan('Keluaran perintah data awal: ' + rapat(ringkasan))

    # ------------------------------------------------------------------ p1, p2, p3
    def isi_penugasan(page, username, kode, peran, mulai, selesai=''):
        page.select_option('#id_user', str(akun(username).pk))
        page.select_option('#id_unit', str(unit(kode).pk))
        page.select_option('#id_peran', peran)
        page.fill('#id_mulai', mulai.isoformat())
        page.fill('#id_selesai', selesai.isoformat() if selesai else '')
        kirim(page, 'button:text-is("Simpan penugasan")')

    def baris_penugasan(page, username, kode):
        return page.locator('table tbody tr').filter(has_text=f'({username})').filter(has_text=kode)

    def p1():
        page = pg(ADMIN)
        buka_dari_menu(page, 'Penugasan PMKP')
        sebelum = page.locator('table tbody tr').count()
        isi_penugasan(page, 'uji.validator.pmkp', 'IRJ', 'PENGUMPUL_DATA', hari_ini)
        pesan_simpan = pesan(page)
        baris = baris_penugasan(page, 'uji.validator.pmkp', 'IRJ')
        ada = baris.count() == 1 and 'Aktif' in baris.inner_text()
        foto(page, 'p1_penugasan_ditambah_1366')
        with page.expect_navigation():
            baris.locator('button:text-is("Akhiri")').click()
        pesan_akhir = pesan(page)
        teks = rapat(baris.inner_text()) if baris.count() == 1 else ''
        sesudah = page.locator('table tbody tr').count()
        foto(page, 'p1_penugasan_berakhir_1366')
        db = PenugasanPMKP.objects.get(user=akun('uji.validator.pmkp'), unit=unit('IRJ'), peran='PENGUMPUL_DATA')
        ok = (ada and 'Berakhir' in teks and sesudah == sebelum + 1 and not db.aktif and db.selesai == hari_ini
              and baris.locator('button').count() == 0)
        return ok, (f'menu -> {page.url}; pesan simpan="{pesan_simpan}"; baris aktif={ada}; pesan akhiri='
                    f'"{pesan_akhir}"; baris="{teks}"; jumlah baris {sebelum} -> {sesudah}; db aktif={db.aktif}')
    butir('p1 admin menambah lalu mengakhiri penugasan PENGUMPUL_DATA', p1)

    def p2():
        page = pg(ADMIN)
        buka(page, rute('proker_penugasan'))
        n = PenugasanPMKP.objects.count()
        kemarin = hari_ini - timedelta(days=1)
        isi_penugasan(page, 'uji.validator.pmkp', 'IGD', 'PENGUMPUL_DATA', hari_ini, kemarin)
        galat = page.locator('div.mb-2:has(#id_selesai) .invalid-feedback')
        teks = rapat(galat.inner_text()) if galat.count() == 1 else ''
        nilai = {k: page.input_value(f'#id_{k}') for k in ('user', 'unit', 'peran', 'mulai', 'selesai')}
        harap = {'user': str(akun('uji.validator.pmkp').pk), 'unit': str(unit('IGD').pk),
                 'peran': 'PENGUMPUL_DATA', 'mulai': hari_ini.isoformat(), 'selesai': kemarin.isoformat()}
        foto(page, 'p2_galat_tanggal_1366')
        ok = teks == 'Tanggal selesai sudah lewat. Gunakan tombol Akhiri untuk menutup penugasan.' \
            and nilai == harap and PenugasanPMKP.objects.count() == n
        return ok, f'galat di isian selesai="{teks}"; isian tetap={nilai == harap}; baris db {n} -> ' \
                   f'{PenugasanPMKP.objects.count()}'
    butir('p2 selesai sudah lewat: galat di samping isian, isian lain tetap', p2)

    def p3():
        page = pg(KAIRIN)
        buka(page, rute('proker_program_daftar'))
        page.click('#prokerMenu')
        tautan = page.locator('a:text-is("Penugasan PMKP")').count()
        foto(page, 'p3_menu_kairin_1366')
        status = minta(KAIRIN, rute('proker_penugasan')).status
        return tautan == 0 and status == 403, f'tautan Penugasan PMKP={tautan}; GET /proker/penugasan/ -> {status}'
    butir('p3 uji.ka.irin: tanpa tautan Penugasan PMKP dan 403', p3)

    # ------------------------------------------------------------------ k1
    def k1():
        page = pg(ADMIN)
        buka_dari_menu(page, 'Struktur Perencanaan')

        def baris(kode):
            return page.locator(f'table tbody tr:has(td:first-child code:text-is("{kode}"))')

        def kurang(kode):
            return [e.get_attribute('data-kurang') for e in baris(kode).locator('[data-kurang]').all()]

        ada_bd, ada_kosong = baris('BANGSAL-DEWASA').count(), baris(UNIT_KOSONG).count()
        k_bd, k_kosong = kurang('BANGSAL-DEWASA'), kurang(UNIT_KOSONG)
        foto(page, 'k1_struktur_1366')
        ok = ada_bd == 1 and ada_kosong == 1 and k_bd == [] and {'PENYUSUN', 'PENYETUJU'} <= set(k_kosong)
        return ok, (f'BANGSAL-DEWASA kekurangan={k_bd}: "{rapat(baris("BANGSAL-DEWASA").inner_text())}"; '
                    f'{UNIT_KOSONG} kekurangan={k_kosong}')
    butir('k1 tabel kesiapan: BANGSAL-DEWASA lengkap, unit tanpa kepala bertanda kosong', k1)

    # ------------------------------------------------------------------ e1
    st = {}

    def buat_program(username, kode_unit, jenis, pilih=()):
        """Buat program TAHUN lewat Zona 1; ``pilih`` berisi (jenjang, kode unit) yang dipilih manual."""
        page = pg(username)
        buka(page, rute('proker_program_daftar'))
        for jenjang, kode in pilih:
            pk = unit(kode).pk
            page.wait_for_selector(f'#proker-l{jenjang} option[value="{pk}"]', state='attached')
            page.select_option(f'#proker-l{jenjang}', str(pk))
        terpilih = page.input_value('.pmkp-form-buat input[name="unit"]')
        label = rapat(page.inner_text('.pmkp-jenis-terpilih'))
        tahun_bawaan = page.input_value('#proker-tahun')
        if tahun_bawaan != '':
            raise RuntimeError(f'layar daftar mempunyai tahun bawaan "{tahun_bawaan}", harap kosong')
        page.select_option('#proker-tahun', str(TAHUN))
        kirim(page, 'button:text-is("Buat program kerja")')
        program = ProgramKerja.objects.filter(unit=unit(kode_unit), tahun=TAHUN, jenis=jenis).first()
        obs = (f'unit terisi otomatis sesuai={terpilih == str(unit(kode_unit).pk)}, jenis="{label}", tahun bawaan='
               f'{tahun_bawaan}, pesan="{pesan(page)}"')
        return page, program, obs

    def isi_tahap4(page, program, kunci):
        buka(page, rute('proker_program_layar', program.pk) + '?tahap=4')
        teks = {f: f'Uji 3B {kunci}: {f}' for f in (
            'pendahuluan', 'latar_belakang', 'tujuan_umum', 'tujuan_khusus')}
        for field, nilai in teks.items():
            page.fill(f'#bab-{field}', nilai)
        kirim(page, 'button:text-is("Simpan isian")')
        program.refresh_from_db()
        return all(getattr(program, f) == v for f, v in teks.items()), pesan(page)

    def isi_rk(page, program):
        layar = rute('proker_program_layar', program.pk)
        buka(page, layar + '?tahap=1')
        kirim(page, '[data-tombol-segarkan]')
        p_segar = pesan(page)
        isian_pertama = page.locator('[data-form-manual] textarea >> nth=0')
        kunci = isian_pertama.get_attribute('name')
        isian_pertama.fill('Data manual uji 3B')
        kirim(page, 'button:text-is("Simpan data manual")')
        data = DataUnitTahunan.objects.filter(unit=program.unit, tahun=TAHUN - 1).first()
        tersimpan = bool(data) and data.manual.get(kunci) == 'Data manual uji 3B'
        tampil = page.locator(f'[data-form-manual] textarea[name="{kunci}"]').input_value() == 'Data manual uji 3B'
        foto(page, 'e1_rk_tahap1_1366')

        buka(page, layar + '?tahap=5')
        page.fill('#baru_judul', JUDUL_MASALAH)
        for field, nilai in (('u', '4'), ('s', '4'), ('g', '3'), ('dampak', '3'), ('probabilitas', '3')):
            isian = page.locator(f'#baru_{field}')
            if isian.evaluate('e => e.tagName') == 'SELECT':
                isian.select_option(nilai)
            else:
                isian.fill(nilai)
        kirim(page, 'button:text-is("Tambah masalah")')
        p_masalah = pesan(page)
        masalah = MasalahUnit.objects.filter(program=program, judul=JUDUL_MASALAH).first()
        foto(page, 'e1_rk_tahap5_1366')

        with page.expect_navigation():
            page.click('[data-tombol-buat-indikator]')
        page.fill('#id_nama_indikator', NAMA_INDIKATOR)
        page.select_option('#id_dimensi_mutu', index=1)
        page.fill('#id_numerator', 'Jumlah asesmen awal selesai dalam 24 jam')
        page.fill('#id_denominator', 'Jumlah pasien rawat inap baru')
        page.fill('#id_target_nilai', '100')
        foto(page, 'e1_rk_form_indikator_1366')
        kirim(page, 'button:text-is("Buat dan usulkan")')
        p_indikator = pesan(page)
        usulan = ProgramIndikator.objects.filter(
            program=program, indikator__nama_indikator=NAMA_INDIKATOR).first()
        foto(page, 'e1_rk_tahap6_1366')
        ok = bool(data and data.disegarkan_at and tersimpan and tampil and masalah and usulan)
        return ok, (f'Tahap 1 pesan="{p_segar}", data {TAHUN - 1} disegarkan={bool(data and data.disegarkan_at)}, '
                    f'data manual "{kunci}" tersimpan={tersimpan}, tampil={tampil}; '
                    f'Tahap 5 pesan="{p_masalah}"; Tahap 6 pesan="{p_indikator}", status indikator='
                    f'{usulan.status_penetapan if usulan else None}')

    def e1():
        obs, ok = [], True
        for kunci, username, awalan, kode, jenis in PROGRAM:
            page, program, teks = buat_program(username, kode, jenis)
            if program is None:
                raise RuntimeError(f'{awalan} tidak terbuat: {teks}')
            st[kunci] = program
            ok4, p4 = isi_tahap4(page, program, kunci)
            foto(page, f'e1_{kunci}_tahap4_1366')
            ok = ok and ok4 and program.nomor.startswith(awalan) and program.status == 'DRAF'
            obs.append(f'{program.nomor} oleh {username}: {teks}; Tahap 4 tersimpan={ok4} pesan="{p4}"')
            if kunci == 'rk':
                ok_rk, teks_rk = isi_rk(page, program)
                ok = ok and ok_rk
                obs.append(teks_rk)
        rantai = [ProgramKerja.objects.get(pk=st[k].pk).induk_id for k in ('bid', 'inst', 'rk')]
        ok_rantai = rantai == [st['rs'].pk, st['bid'].pk, st['inst'].pk]
        return ok and ok_rantai, '; '.join(obs) + f'; rantai induk benar={ok_rantai}'
    butir('e1 empat program 2027 dibuat dan diisi lewat peramban', e1)

    # ------------------------------------------------------------------ e2 dan e3
    def status(kunci):
        return ProgramKerja.objects.get(pk=st[kunci].pk).status

    def aksi(username, kunci, kode, tujuan, foto_sebelum=None):
        page = pg(username)
        buka(page, rute('proker_program_layar', st[kunci].pk))
        zona = 'section[data-zona="3"]'
        tombol = [rapat(t) for t in page.locator(f'{zona} button').all_inner_texts()]
        peringatan = [rapat(t) for t in page.locator(f'{zona} .alert').all_inner_texts()]
        if foto_sebelum:
            foto(page, foto_sebelum)
        dialog, harap = [], []
        if kode == 'TETAPKAN':  # penetapan meminta konfirmasi yang menyebut nomor program
            harap = [f'Tetapkan program {st[kunci].nomor}? Setelah ditetapkan, isi program terkunci.']
            page.once('dialog', lambda dg: (dialog.append(dg.message), dg.accept()))
        kirim(page, f'{zona} button[value="{kode}"]')
        if dialog != harap:
            raise RuntimeError(f'konfirmasi {kode} {st[kunci].nomor}: {dialog}, harap {harap}')
        hasil = pesan(page)
        pesan_alur.append(f'{username} {kode} {st[kunci].nomor}: tombol={tombol}; peringatan={peringatan}; '
                          f'pesan="{hasil}"; status={status(kunci)}')
        if status(kunci) != tujuan:
            raise RuntimeError(f'{kode} {st[kunci].nomor} oleh {username}: status {status(kunci)}, '
                               f'harap {tujuan}; pesan="{hasil}"')
        return hasil

    e3_dijalankan = []

    def e3():
        e3_dijalankan.append(True)
        url = rute('proker_program_layar', st['rk'].pk)
        sebelum = (status('rk'), PersetujuanProker.objects.filter(program=st['rk']).count())
        r_get = minta(KAIRJ, url)
        tombol = 'value="SETUJUI"' in r_get.text()
        # Kontrol: token CSRF sah (400 dari validasi isian), sehingga 403 di bawah berasal dari hak akses.
        r_kontrol = minta(KAIRJ, rute('proker_program_buat'), {'unit': '', 'tahun': ''})
        r_post = minta(KAIRJ, rute('proker_program_aksi', st['rk'].pk), {'aksi': 'SETUJUI'})
        sesudah = (status('rk'), PersetujuanProker.objects.filter(program=st['rk']).count())
        ok = (sebelum[0] == 'DIAJUKAN' and not tombol and r_get.status == 403 and r_kontrol.status == 400
              and r_post.status == 403 and sebelum == sesudah)
        return ok, (f'GET layar -> {r_get.status}, tombol SETUJUI={tombol}; kontrol CSRF -> {r_kontrol.status}; '
                    f'POST SETUJUI -> {r_post.status}; status/jejak {sebelum} -> {sesudah}')

    def e2():
        aksi(PJ, 'rk', 'AJUKAN', 'DIAJUKAN', 'e2_pj_sebelum_ajukan_1366')
        butir('e3 uji.ka.irj tidak dapat menyetujui RK-UNIT BANGSAL-DEWASA', e3)
        ditolak = aksi(KAIRIN, 'inst', 'AJUKAN', 'DRAF', 'e2_kairin_inst_sebelum_rk_disetujui_1366')
        penghalang = f'RK-UNIT {st["rk"].nomor} masih berstatus'
        if penghalang not in ditolak:
            raise RuntimeError(f'penolakan PRG-INST tidak menyebut "{penghalang}": "{ditolak}"')
        foto(pg(KAIRIN), 'e2_inst_ditolak_ajukan_1366')
        page = pg(KAIRIN)
        buka(page, rute('proker_program_layar', st['rk'].pk) + '?tahap=6')
        foto(page, 'e2_kairin_rk_tahap6_1366')
        aksi(KAIRIN, 'rk', 'SETUJUI', 'DISETUJUI')
        aksi(KAIRIN, 'inst', 'AJUKAN', 'DIAJUKAN')
        aksi(KABID, 'inst', 'TERUSKAN', 'DIREVIEW', 'e2_kabid_sebelum_teruskan_1366')
        aksi(KABID, 'bid', 'AJUKAN', 'DIAJUKAN')
        aksi(DIRUT, 'inst', 'TETAPKAN', 'DITETAPKAN', 'e2_dirut_sebelum_tetapkan_1366')
        berantai = status('rk')
        aksi(DIRUT, 'bid', 'TETAPKAN', 'DITETAPKAN')
        aksi(DIRUT, 'rs', 'TETAPKAN', 'DITETAPKAN')
        page = pg(DIRUT)
        buka(page, rute('proker_program_daftar') + f'?tahun={TAHUN}')
        foto(page, 'e2_daftar_ditetapkan_1366')
        akhir = {st[k].nomor: status(k) for k, *_ in PROGRAM}
        indikator = list(ProgramIndikator.objects.filter(program=st['rk'])
                         .values_list('status_penetapan', flat=True))
        harap_pelaku = {
            'rk': [('AJUKAN', PJ), ('SETUJUI', KAIRIN), ('TETAPKAN', DIRUT)],
            'inst': [('AJUKAN', KAIRIN), ('TERUSKAN', KABID), ('TETAPKAN', DIRUT)],
            'bid': [('AJUKAN', KABID), ('TETAPKAN', DIRUT)],
            'rs': [('TETAPKAN', DIRUT)],
        }
        pelaku = {k: list(PersetujuanProker.objects.filter(program=st[k]).order_by('pk')
                          .values_list('aksi', 'oleh__username')) for k in harap_pelaku}
        ok = berantai == 'DITETAPKAN' and set(akhir.values()) == {'DITETAPKAN'} and pelaku == harap_pelaku
        return ok, (f'status akhir={akhir}; RK-UNIT sesudah penetapan PRG-INST={berantai}; status indikator '
                    f'RK-UNIT={indikator}; pelaku transisi={pelaku}')
    butir('e2 keempat program sampai Ditetapkan oleh akun berwenang', e2)
    if not e3_dijalankan:
        laporan.butir('e3 uji.ka.irj tidak dapat menyetujui RK-UNIT BANGSAL-DEWASA', False,
                      'tidak dijalankan: e1 atau e2 gagal sebelum RK-UNIT diajukan')
    for baris in pesan_alur:
        laporan.tambah_catatan(baris)

    # ------------------------------------------------------------------ k2
    def k2():
        page = pg(ADMIN)
        buka(page, rute('proker_penugasan'))
        isi_penugasan(page, KABID, UNIT_KOSONG, 'PJ_PMKP_UNIT', hari_ini)
        page, program, teks = buat_program(KABID, UNIT_KOSONG, 'RK_UNIT',
                                           pilih=((3, 'INTENSIF'), (4, UNIT_KOSONG)))
        if program is None:
            raise RuntimeError(f'RK-UNIT {UNIT_KOSONG} tidak terbuat: {teks}')
        bar = [rapat(t) for t in page.locator('section[data-zona="3"] .alert').all_inner_texts()]
        foto(page, 'k2_bilah_aksi_jabatan_kosong_1366')
        atasan = unit('INTENSIF')
        harap = f'Belum ada kepala unit aktif di {atasan.name} (INTENSIF) untuk menyetujui.'
        return harap in bar, f'{program.nomor}; bilah aksi={bar}'
    butir('k2 bilah aksi menyebut jabatan dan unit atasan yang kosong', k2)

    # ------------------------------------------------------------------ v1
    def v1():
        page = pg(ADMIN)
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        obs, ok = [], True
        try:
            for nama, url in (('penugasan', rute('proker_penugasan')), ('struktur', rute('proker_struktur'))):
                buka(page, url)
                lebar = page.evaluate(
                    '() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]')
                tabel = page.eval_on_selector_all(
                    '.modul-pmkp table',
                    '''els => els.map(t => {
                        const w = t.closest('.table-responsive');
                        return w ? [t.scrollWidth, w.clientWidth, getComputedStyle(w).overflowX] : null;
                    })''')
                foto(page, f'v1_{nama}_768')
                ok = ok and lebar[0] <= lebar[1] and bool(tabel) and all(
                    t and (t[0] <= t[1] or t[2] in ('auto', 'scroll')) for t in tabel)
                obs.append(f'{nama}: halaman scrollWidth/clientWidth={lebar}; tabel [lebar, wadah, overflow]={tabel}')
        finally:
            page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('v1 Penugasan dan Struktur pada 768 px tanpa gulir mendatar halaman', v1)

    # ------------------------------------------------------------------ v2
    def v2():
        page = pg(ADMIN)
        warna = {}
        for nama, url in (('/proker/', rute('proker_program_daftar')),
                          ('layar program', rute('proker_program_layar', st['rk'].pk))):
            buka(page, url)
            warna[nama] = page.eval_on_selector_all(
                '.modul-pmkp .pmkp-bar h2', 'els => els.map(e => getComputedStyle(e).color)')
            foto(page, 'v2_' + ('daftar' if nama == '/proker/' else 'layar_program') + '_1366')
        ok = all(w == ['rgb(255, 255, 255)'] for w in warna.values())
        return ok, f'warna judul bilah navy={warna}'
    butir('v2 judul di bilah navy berwarna putih', v2)

    # ------------------------------------------------------------------ j1, j2
    galat = [f'[{peran}] {g}' for peran, p in pengumpul for g in p.galat]
    cakupan = f'{len(konteks)} akun, {len(halaman)} URL halaman'
    laporan.butir('j1 tidak ada galat konsol', not galat and bool(konteks), f'{cakupan}; galat={galat[:10]}')
    laporan.butir('j2 tidak ada respons 5xx', not galat_5xx and bool(konteks), f'{cakupan}; 5xx={galat_5xx[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban Fase 3B Program Kerja', isi))
