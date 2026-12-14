"""Uji peramban penutupan Fase 0 PMKP (Program Kerja Unit): struktur perencanaan L1-L4.

Berjalan di runner GitHub Actions dengan basis data baru (``uji-peramban.yml``). Semua data dummy dibuat
lewat ORM dan perintah manajemen. Sandi acak dari ``sandi_acak()`` hanya hidup di memori proses (tidak ada
perintah manajemen yang memerlukannya), tidak pernah dicetak atau ditulis ke laporan. Setiap butir
dibungkus supaya kegagalan satu butir tidak menghentikan butir lain; butir yang gagal karena produk
dilaporkan GAGAL beserta bukti, produk tidak diubah.

Kelompok butir: s (pemetaan jenjang), l (login), p (fungsi halaman), v (visual responsif), j (galat JS/5xx).
"""
import io
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

PREFIKS = 'UJI-PMKP-'
KODE_NONAKTIF = 'UJI-PMKP-NONAKTIF'
KODE_UBAH = 'UJI-PMKP-UBAH'
NAMA_UBAH = 'Unit Uji PMKP Ubah'
NAMA_JENJANG = {1: 'RS', 2: 'Bidang', 3: 'Instalasi', 4: 'Unit/Bangsal'}
PESAN_SIKLUS_J1 = 'Jenjang 1 (RS) tidak boleh memiliki induk.'
URL_STRUKTUR = '/proker/struktur/'
URL_UBAH = '/proker/struktur/ubah/'
URL_ANAK = '/proker/struktur/anak/'
URL_KONTROL = '/accounts/kontrol/'
VAR_PALET = '--pmkp-navy'
TEKS_PROKER_KOSONG = 'Program Kerja (belum ada)'


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


class Uji:
    """Pembungkus butir: pengecualian menjadi baris GAGAL berisi keadaan halaman."""

    def __init__(self, laporan, keluaran):
        self.laporan = laporan
        self.keluaran = Path(keluaran)
        self.n_gagal = 0

    def keadaan(self, page):
        if page is None:
            return ''
        try:
            judul = page.title()
        except Exception:  # noqa: BLE001
            judul = '?'
        try:
            isi = potong(page.inner_text('body'), 400)
        except Exception:  # noqa: BLE001
            isi = '?'
        return f'url={page.url}; judul={judul!r}; teks halaman: {isi}'

    def __call__(self, nama, page, fungsi):
        try:
            ok, obs = fungsi()
        except Exception as exc:  # noqa: BLE001
            self.n_gagal += 1
            ok = False
            baris = str(exc).strip().splitlines()
            obs = f'Pengecualian {type(exc).__name__}: {baris[0] if baris else ""}; {self.keadaan(page)}'
            if page is not None:
                try:
                    d.screenshot(page, self.keluaran, f'gagal_{self.n_gagal:02d}')
                    obs += f' [screenshot gagal_{self.n_gagal:02d}.png]'
                except Exception:  # noqa: BLE001
                    pass
        else:
            if not ok and page is not None:
                self.n_gagal += 1
                obs += f'; {self.keadaan(page)}'
                try:
                    d.screenshot(page, self.keluaran, f'gagal_{self.n_gagal:02d}')
                    obs += f' [screenshot gagal_{self.n_gagal:02d}.png]'
                except Exception:  # noqa: BLE001
                    pass
        self.laporan.butir(nama, ok, obs)
        return ok


# --------------------------------------------------------------------------- data
def siapkan_data(laporan):
    from django.contrib.auth.models import User
    from django.core.management import call_command

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja

    sandi = d.sandi_acak()

    keluar = io.StringIO()
    call_command('petakan_jenjang_proker', stdout=keluar)
    ringkasan = keluar.getvalue()

    def unit(kode):
        return UnitKerja.objects.filter(code=kode).first()

    # Pilih jalur L1-L4 secara dinamis dari hasil pemetaan (bukan kode tetap).
    aktif = UnitKerja.objects.filter(is_active=True).select_related('induk_proker')
    irin = unit('IRIN')
    l4 = None
    if irin is not None and irin.jenjang_proker == 3:
        l4 = aktif.filter(jenjang_proker=4, induk_proker=irin).order_by('code').first()
    if l4 is None:
        l4 = aktif.filter(jenjang_proker=4, induk_proker__jenjang_proker=3).order_by('code').first()
    l3 = l4.induk_proker if l4 else None
    l2 = l3.induk_proker if l3 else None
    l1 = l2.induk_proker if l2 else None
    luar = None
    if l3 is not None:
        luar = unit('IRJ') if (unit('IRJ') and unit('IRJ').jenjang_proker == 3 and unit('IRJ').pk != l3.pk) else None
        if luar is None:
            luar = aktif.filter(jenjang_proker=3).exclude(pk=l3.pk).order_by('code').first()
    dirut = unit('DIRUT')
    galat = []
    for nama, u in (('L1', l1), ('L2', l2), ('L3', l3), ('L4', l4), ('L3 luar jalur', luar)):
        if u is None:
            galat.append(nama)
    kode = lambda u: u.code if u else None  # noqa: E731
    jalur_teks = (f'L1={kode(l1)}, L2={kode(l2)}, L3={kode(l3)}, L4={kode(l4)}, L3 luar={kode(luar)}; '
                  f'DIRUT jenjang={dirut.jenjang_proker if dirut else None}')
    galat_jalur = (f'jalur tidak lengkap (kosong: {", ".join(galat)}); {jalur_teks}' if galat else '')
    laporan.tambah_catatan(f'Jalur uji terpilih: {jalur_teks}')

    UnitKerja.objects.create(
        code=KODE_NONAKTIF, name='Unit Uji PMKP Nonaktif', level=4, parent=l3, is_active=False,
        jenjang_proker=4 if l3 else None, induk_proker=l3)
    UnitKerja.objects.create(code=KODE_UBAH, name=NAMA_UBAH, level=4, is_active=True)

    def akun(username, role, unit_kerja=None, superuser=False):
        if superuser:
            u = User.objects.create_superuser(username, password=sandi)
        else:
            u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'unit_kerja': unit_kerja, 'full_name': f'Akun Uji {username}'})
        return u

    super_ = akun('uji.pmkp.super', 'SUPER_ADMIN', superuser=True)
    admin = akun('uji.pmkp.admin', 'ADMIN_RS')
    kepala = akun('uji.pmkp.kepala', 'KEPALA_UNIT', l4)

    return {
        'sandi': sandi, 'ringkasan': ringkasan,
        'super': super_, 'admin': admin, 'kepala': kepala,
        'dirut': l1, 'bid_yanmed': l2, 'irin': l3, 'irj': luar, 'bangsal': l4, 'dirut_kode': dirut,
        'galat_jalur': galat_jalur, 'jalur': jalur_teks, 'nonaktif': unit(KODE_NONAKTIF), 'ubah': unit(KODE_UBAH),
    }


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from akreditasi.models import AuditLog, UnitKerja
    from akreditasi.system_models import SystemConfig

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan)
    sandi = data['sandi']

    pengumpul = []
    galat_5xx = []
    halaman = set()
    konteks = {}
    n_login = [0]

    def lacak(peran, page):
        pengumpul.append((peran, d.PengumpulGalat(page)))
        page.on('response', lambda r, p=peran: galat_5xx.append(f'[{p}] {r.status} {r.url}')
                if r.status >= 500 else None)
        page.on('framenavigated', lambda f: halaman.add(f.url.split('?')[0]) if f == page.main_frame else None)
        return page

    def buat(peran, **opsi):
        opsi.setdefault('viewport', {'width': 1280, 'height': 900})
        ctx = browser.new_context(**opsi)
        ctx.set_default_timeout(15000)
        page = ctx.new_page()
        lacak(peran, page)
        konteks[peran] = (ctx, page)
        return ctx, page

    def masuk(peran, username):
        ctx, page = buat(peran)
        # Login dibatasi 8 request per menit per IP (GET+POST = 2): jeda 62 detik setiap tiga login.
        if n_login[0] and n_login[0] % 3 == 0:
            time.sleep(62)
        n_login[0] += 1
        akhir = d.login(page, username, sandi, base)
        if '/accounts/login' in akhir:
            raise RuntimeError(f'login {username} gagal; url akhir {akhir}')

    # ---- s1
    def s1():
        j = {n: UnitKerja.objects.filter(jenjang_proker=n, is_active=True).count() for n in (1, 2, 3, 4)}
        dirut = data['dirut_kode']
        if dirut is not None:
            dirut.refresh_from_db()
        ok = ('Pemetaan diterapkan' in data['ringkasan'] and dirut is not None and dirut.jenjang_proker == 1
              and all(v >= 1 for v in j.values()))
        return ok, (f'DIRUT jenjang={dirut.jenjang_proker if dirut else None}; unit aktif per jenjang={j}; '
                    f'jalur: {data["jalur"]}; ringkasan perintah: {potong(data["ringkasan"], 400)}')
    uji('s1 Pemetaan jenjang berjalan; DIRUT jenjang 1; tiap jenjang 1-4 punya >= 1 unit', None, s1)

    # ---- l1
    gagal_login = {}
    for peran, user in (('admin', 'uji.pmkp.admin'), ('kepala', 'uji.pmkp.kepala'), ('super', 'uji.pmkp.super')):
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            gagal_login[peran] = f'{type(exc).__name__}: {str(exc)[:160]}'
    laporan.butir('l1 Login ADMIN_RS berhasil (juga KEPALA_UNIT dan SUPER_ADMIN)',
                  'admin' not in gagal_login,
                  'berhasil: ' + ', '.join(k for k in konteks if k not in gagal_login)
                  + ('; gagal: ' + '; '.join(f'{k}={v}' for k, v in gagal_login.items()) if gagal_login else ''))

    def pg(peran):
        return konteks[peran][1] if peran in konteks else None

    def ctx_(peran):
        return konteks[peran][0]

    def csrf(peran):
        for c in ctx_(peran).cookies():
            if c['name'] == 'csrftoken':
                return c['value']
        return ''

    def buka(peran, url):
        page = pg(peran)
        resp = page.goto(base + url)
        page.wait_for_load_state('networkidle')
        return resp

    pa = pg('admin')

    def perlu_jalur():
        if data['galat_jalur']:
            raise RuntimeError(data['galat_jalur'])

    # ---- p1
    def p1():
        resp = buka('admin', URL_STRUKTUR)
        teks = pa.locator('.modul-pmkp').inner_text()
        kode = pa.locator('.modul-pmkp code').all_inner_texts()
        lencana = pa.locator('.modul-pmkp .badge').all_inner_texts()
        punya = {n: f'L{n}' in lencana for n in (1, 2, 3, 4)}
        ada_dirut = 'DIRUT' in kode
        form = pa.locator('form[action="' + URL_UBAH + '"]')
        ada_form = form.count() == 1 and pa.locator('#ubah-unit').count() == 1
        d.screenshot(pa, keluaran, 'p1_struktur_admin')
        return (resp.status == 200 and ada_dirut and all(punya.values()) and ada_form,
                f'status={resp.status}; DIRUT di pohon={ada_dirut}; lencana jenjang={punya}; '
                f'baris pohon={len(kode)}; formulir ubah={ada_form}; teks: {potong(teks, 120)}')
    uji('p1 /proker/struktur/ (ADMIN_RS): 200, pohon memuat DIRUT dan L2-L4, formulir ubah tampil', pa, p1)

    # ---- p2
    def periksa_menu(page, label):
        page.click('#prokerMenu')
        menu_p = page.locator('#prokerMenu + .dropdown-menu')
        menu_p.wait_for(state='visible')
        teks_p = rapat(menu_p.inner_text())
        link = page.locator('#prokerMenu + .dropdown-menu a.dropdown-item', has_text='Struktur Perencanaan')
        ok_p = link.count() == 1 and TEKS_PROKER_KOSONG in teks_p
        href = link.first.get_attribute('href') if link.count() else None
        page.click('#dokumenMenu')
        menu_d = page.locator('#dokumenMenu + .dropdown-menu')
        menu_d.wait_for(state='visible')
        teks_d = rapat(menu_d.inner_text())
        n_dok = page.locator('#dokumenMenu + .dropdown-menu a.dropdown-item.text-truncate').count()
        ok_d = ('Belum ada dokumen' in teks_d or n_dok > 0) and 'Buka Pusat Berkas' in teks_d
        prokermenu_tertutup = not menu_p.is_visible()
        return ok_p and ok_d, (f'{label}: menu Program Kerja ok={ok_p} (tautan Struktur Perencanaan -> {href}; teks: '
                               f'{potong(teks_p, 90)}); menu Dokumen ok={ok_d} (dokumen={n_dok}; teks: {potong(teks_d, 90)}); '
                               f'menu Program Kerja menutup saat Dokumen dibuka={prokermenu_tertutup}')

    def p2():
        hasil = []
        buka('admin', '/')
        ok1, o1 = periksa_menu(pa, 'dashboard')
        d.screenshot(pa, keluaran, 'p2_dashboard_menu')
        hasil.append((ok1, o1))
        buka('admin', URL_STRUKTUR)
        ok2, o2 = periksa_menu(pa, 'struktur')
        d.screenshot(pa, keluaran, 'p2_struktur_menu')
        hasil.append((ok2, o2))
        return ok1 and ok2, ' | '.join(h[1] for h in hasil)
    uji('p2 Dropdown topbar Program Kerja (Struktur Perencanaan, keadaan kosong) dan Dokumen terbuka di dashboard dan struktur',
        pa, p2)

    # ---- p3
    def ids_opsi(page, n):
        return page.eval_on_selector_all(f'#proker-l{n} option', 'els => els.map(e => e.value)')

    def pilih(page, n, nilai):
        """Pilih nilai di select L{n}; tunggu respons endpoint anak (bila nilai tidak kosong)."""
        sel = f'#proker-l{n}'
        if nilai:
            with page.expect_response(lambda r: URL_ANAK in r.url, timeout=15000) as info:
                page.select_option(sel, value=str(nilai))
            resp = info.value
            return resp
        page.select_option(sel, value='')
        return None

    def tunggu_opsi(page, n, minimal):
        page.wait_for_function(
            f"() => document.querySelectorAll('#proker-l{n} option').length >= {minimal}", timeout=10000)

    def p3():
        perlu_jalur()
        buka('admin', URL_STRUKTUR)
        for n in (1, 2, 3, 4):
            page_vis = pa.locator(f'#proker-l{n}').is_visible()
            if not page_vis:
                raise RuntimeError(f'select #proker-l{n} tidak tampil (JS belum menampilkan blok berantai)')
        dirut, yan, irin, bang = (str(data[k].pk) for k in ('dirut', 'bid_yanmed', 'irin', 'bangsal'))
        non = str(data['nonaktif'].pk)
        ada_dirut = dirut in ids_opsi(pa, 1)
        pilih(pa, 1, dirut)
        tunggu_opsi(pa, 2, 2)
        l2 = yan in ids_opsi(pa, 2)
        pilih(pa, 2, yan)
        tunggu_opsi(pa, 3, 2)
        l3 = irin in ids_opsi(pa, 3)
        pilih(pa, 3, irin)
        tunggu_opsi(pa, 4, 2)
        opsi4 = ids_opsi(pa, 4)
        l4 = bang in opsi4
        l4_tanpa_nonaktif = non not in opsi4
        d.screenshot(pa, keluaran, 'p3_cascading_terisi')
        # ganti L2 -> L3 dan L4 dikosongkan; ganti L1 -> L2..L4 dikosongkan
        pa.select_option('#proker-l2', value='')
        pa.wait_for_function("() => document.querySelectorAll('#proker-l3 option').length === 1")
        kosong_setelah_l2 = (len(ids_opsi(pa, 3)), len(ids_opsi(pa, 4)))
        pilih(pa, 2, yan)
        tunggu_opsi(pa, 3, 2)
        pilih(pa, 3, irin)
        tunggu_opsi(pa, 4, 2)
        pa.select_option('#proker-l1', value='')
        pa.wait_for_function("() => document.querySelectorAll('#proker-l2 option').length === 1")
        kosong_setelah_l1 = tuple(len(ids_opsi(pa, n)) for n in (2, 3, 4))
        d.screenshot(pa, keluaran, 'p3_cascading_dikosongkan')
        ok = (ada_dirut and l2 and l3 and l4 and l4_tanpa_nonaktif
              and kosong_setelah_l2 == (1, 1) and kosong_setelah_l1 == (1, 1, 1))
        return ok, (f'L1 memuat {data["dirut"].code}={ada_dirut}; L2 memuat {data["bid_yanmed"].code}={l2}; L3 memuat {data["irin"].code}={l3}; '
                    f'L4 memuat {data["bangsal"].code}={l4}; L4 tanpa {KODE_NONAKTIF}={l4_tanpa_nonaktif}; '
                    f'jumlah opsi (L3,L4) setelah L2 dikosongkan={kosong_setelah_l2}; '
                    f'(L2,L3,L4) setelah L1 dikosongkan={kosong_setelah_l1}')
    uji('p3 Empat select berantai #proker-l1..#proker-l4 mengisi dan mengosongkan jenjang di bawahnya', pa, p3)

    # ---- p4
    def p4():
        keadaan = ctx_('admin').storage_state()
        ctx, page = buat('nojs', java_script_enabled=False, storage_state=keadaan)
        ctx.set_default_timeout(15000)
        resp = page.goto(base + URL_STRUKTUR)
        page.wait_for_load_state('load')
        sel = page.locator('#proker-unit-semua')
        n_sel = page.locator('select#proker-unit-semua').count()
        tampil = sel.is_visible()
        label = page.eval_on_selector_all('#proker-unit-semua optgroup', 'els => els.map(e => e.label)')
        opt_per_grup = page.eval_on_selector_all('#proker-unit-semua optgroup', 'els => els.map(e => e.querySelectorAll("option").length)')
        blok_js = page.locator('#proker-l1').is_visible()
        d.screenshot(page, keluaran, 'p4_tanpa_js')
        ok = (resp.status == 200 and n_sel == 1 and tampil and label == list(NAMA_JENJANG.values())
              and all(n >= 1 for n in opt_per_grup) and not blok_js)
        return ok, (f'status={resp.status}; select gabungan tampil={tampil}; optgroup={label}; opsi per grup={opt_per_grup}; '
                    f'select berantai tampil={blok_js}'), page
    p4_page = [None]

    def p4_bungkus():
        ok, obs, page = p4()
        p4_page[0] = page
        return ok, obs
    uji('p4 Tanpa JavaScript: satu <select> ber-<optgroup> per jenjang tampil', pg('nojs') or pa, p4_bungkus)

    # ---- p5
    def kirim_ubah(unit_pk, jenjang, induk_pk):
        buka('admin', URL_STRUKTUR)
        pa.select_option('#ubah-unit', value=str(unit_pk))
        pa.select_option('#ubah-jenjang', value=str(jenjang))
        pa.select_option('#ubah-induk', value=str(induk_pk) if induk_pk else '')
        with pa.expect_navigation():
            pa.click('form[action="' + URL_UBAH + '"] button[type="submit"]')
        pa.wait_for_load_state('networkidle')
        return rapat(' '.join(pa.locator('.alert').all_inner_texts()))

    def p5():
        perlu_jalur()
        unit = data['ubah']
        def n_audit():
            return AuditLog.objects.filter(model_name='UnitKerja', aksi='UPDATE', object_repr__startswith=KODE_UBAH,
                                           detail__contains='Struktur perencanaan').count()
        n_log0 = n_audit()
        pesan_ok = kirim_ubah(unit.pk, 4, data['irin'].pk)
        d.screenshot(pa, keluaran, 'p5_ubah_sukses')
        unit.refresh_from_db()
        log = n_audit() - n_log0
        sah = (unit.jenjang_proker == 4 and unit.induk_proker_id == data['irin'].pk
               and unit.jenjang_proker_manual is True and log == 1 and 'berhasil diubah' in pesan_ok)
        pesan_tolak = kirim_ubah(unit.pk, 1, data['irin'].pk)
        d.screenshot(pa, keluaran, 'p5_ubah_ditolak')
        unit.refresh_from_db()
        log2 = n_audit() - n_log0
        tolak = (PESAN_SIKLUS_J1 in pesan_tolak and unit.jenjang_proker == 4 and log2 == 1
                 and '/proker/struktur' in pa.url)
        return sah and tolak, (f'pesan sukses="{potong(pesan_ok, 100)}"; DB jenjang={unit.jenjang_proker}, '
                               f'induk_id={unit.induk_proker_id} ({data["irin"].code}={data["irin"].pk}), manual={unit.jenjang_proker_manual}; '
                               f'AuditLog baru={log}; perubahan tidak sah: pesan="{potong(pesan_tolak, 100)}", '
                               f'jenjang tetap={unit.jenjang_proker}, AuditLog total baru={log2}')
    uji('p5 ADMIN_RS mengubah jenjang/induk unit lewat formulir (AuditLog); perubahan tidak sah ditolak tanpa 500', pa, p5)

    # ---- p6 dan p7
    pk_ = pg('kepala')

    def p6():
        perlu_jalur()
        resp = buka('kepala', URL_STRUKTUR)
        form_ubah = pk_.locator('form[action="' + URL_UBAH + '"]').count()
        unit_ubah = pk_.locator('#ubah-unit').count()
        d.screenshot(pk_, keluaran, 'p6_struktur_kepala')
        r = ctx_('kepala').request.post(
            base + URL_UBAH, headers={'X-CSRFToken': csrf('kepala'), 'Referer': base + '/'},
            form={'unit': str(data['ubah'].pk), 'jenjang': '2', 'induk': str(data['dirut'].pk)}, max_redirects=0)
        data['ubah'].refresh_from_db()
        utuh = data['ubah'].jenjang_proker == 4
        return (resp.status == 200 and form_ubah == 0 and unit_ubah == 0 and r.status == 403 and utuh,
                f'GET status={resp.status}; formulir ubah={form_ubah}; POST ubah sebagai KEPALA_UNIT status={r.status} '
                f'(lewat request konteks dengan token CSRF cookie); data tidak berubah={utuh}')
    uji('p6 KEPALA_UNIT pada unit L4 terpilih: halaman 200 tanpa formulir ubah; POST ubah ditolak 403', pk_, p6)

    def p7():
        perlu_jalur()
        c = ctx_('kepala')
        luar = c.request.get(f'{base}{URL_ANAK}?jenjang=4&induk={data["irj"].pk}', max_redirects=0)
        daftar = luar.json().get('unit') if luar.status == 200 else None
        jenjang_x = c.request.get(f'{base}{URL_ANAK}?jenjang=x', max_redirects=0)
        anon_ctx = browser.new_context()
        try:
            anon = anon_ctx.request.get(f'{base}{URL_ANAK}?jenjang=2&induk=1', max_redirects=0)
            lokasi = anon.headers.get('location', '')
            status_anon = anon.status
        finally:
            anon_ctx.close()
        ok = (luar.status == 200 and daftar == [] and jenjang_x.status == 400
              and status_anon == 302 and '/accounts/login' in lokasi)
        return ok, (f'induk {data["irj"].code} (L3 di luar lingkup) -> status {luar.status}, unit={daftar}; jenjang=x -> {jenjang_x.status}; '
                    f'anonim -> {status_anon} Location={lokasi}')
    uji('p7 Endpoint JSON anak: di luar lingkup kosong, jenjang=x 400, anonim 302 ke login', pk_, p7)

    # ---- p8
    def p8():
        buka('admin', URL_STRUKTUR)
        n_modul = pa.locator('.modul-pmkp').count()
        nilai = pa.evaluate("(v) => { const e = document.querySelector('.modul-pmkp');"
                            " return e ? getComputedStyle(e).getPropertyValue(v).trim() : null; }", VAR_PALET)
        buka('admin', '/')
        n_dash = pa.locator('.modul-pmkp').count()
        nilai_dash = pa.evaluate("(v) => getComputedStyle(document.body).getPropertyValue(v).trim()", VAR_PALET)
        return (n_modul == 1 and bool(nilai) and n_dash == 0 and nilai_dash == '',
                f'struktur: .modul-pmkp={n_modul}, {VAR_PALET}="{nilai}"; dashboard: .modul-pmkp={n_dash}, '
                f'{VAR_PALET} pada body="{nilai_dash}"')
    uji('p8 Palet modul hanya berlaku di dalam .modul-pmkp (struktur) dan tidak bocor ke dashboard', pa, p8)

    # ---- p9
    def p9():
        ps = pg('super')
        awal = SystemConfig.objects.get(id=1).ai_enable_proker
        hasil = {}

        def simpan(nilai):
            ps.goto(base + URL_KONTROL)
            ps.wait_for_load_state('networkidle')
            ps.click('#tab-thresholds-btn')
            kotak = ps.locator('input[name="ai_enable_proker"]')
            kotak.wait_for(state='visible')
            ada = kotak.count() == 1
            kotak.set_checked(nilai)
            with ps.expect_navigation():
                ps.click('form:has(input[name="ai_enable_proker"]) button[type="submit"]')
            ps.wait_for_load_state('networkidle')
            return ada

        try:
            hasil['ada'] = simpan(not awal)
            tersimpan = SystemConfig.objects.get(id=1).ai_enable_proker
            d.screenshot(ps, keluaran, 'p9_control_center')
        finally:
            simpan(awal)
        pulih = SystemConfig.objects.get(id=1).ai_enable_proker
        return (hasil.get('ada') and tersimpan == (not awal) and pulih == awal,
                f'kotak ai_enable_proker ada={hasil.get("ada")}; nilai awal={awal}; setelah simpan={tersimpan}; '
                f'setelah dipulihkan={pulih}')
    uji('p9 Control Center (SUPER_ADMIN): kotak ai_enable_proker ada, tersimpan, lalu dipulihkan', pg('super'), p9)

    # ---- v1
    def kotak(page, sel):
        return page.eval_on_selector(
            sel, 'e => { const r = e.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom}; }')

    def tumpang(a, b):
        w = min(a['r'], b['r']) - max(a['l'], b['l'])
        h = min(a['b'], b['b']) - max(a['t'], b['t'])
        return w > 1 and h > 1

    def v1():
        hasil, semua_ok = [], True
        for lebar in (1280, 768):
            pa.set_viewport_size({'width': lebar, 'height': 900})
            for nama, url in (('struktur', URL_STRUKTUR), ('dashboard', '/')):
                buka('admin', url)
                catatan = []
                ok = True
                toggle = pa.locator('#prokerMenu')
                if not toggle.is_visible():
                    ok = False
                    catatan.append('tombol Program Kerja tidak tampil')
                else:
                    toggle.click()
                    menu = pa.locator('#prokerMenu + .dropdown-menu')
                    menu.wait_for(state='visible')
                    pa.wait_for_timeout(250)
                    b = kotak(pa, '#prokerMenu + .dropdown-menu')
                    lebar_vp = pa.evaluate('() => window.innerWidth')
                    di_dalam = b['l'] >= -1 and b['r'] <= lebar_vp + 1
                    ok &= di_dalam
                    catatan.append(f'menu x={b["l"]:.0f}-{b["r"]:.0f} dari {lebar_vp} dalam viewport={di_dalam}')
                sw, iw = pa.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
                tanpa_geser = sw <= iw
                ok &= tanpa_geser
                catatan.append(f'scrollWidth={sw} innerWidth={iw}')
                if nama == 'struktur':
                    kb = [kotak(pa, f'#proker-l{n}') for n in (1, 2, 3, 4)]
                    bentrok = [(i + 1, j + 1) for i in range(4) for j in range(i + 1, 4) if tumpang(kb[i], kb[j])]
                    ok &= not bentrok
                    catatan.append(f'select saling menimpa={bentrok or "tidak"}')
                d.screenshot(pa, keluaran, f'v1_{nama}_{lebar}')
                semua_ok &= ok
                hasil.append(f'{nama}@{lebar}: {"ok" if ok else "GAGAL"} ({"; ".join(catatan)})')
        pa.set_viewport_size({'width': 1280, 'height': 900})
        return semua_ok, ' | '.join(hasil)
    uji('v1 Lebar 1280 dan 768 px: tanpa geser horizontal, menu dalam viewport, empat select tidak menimpa', pa, v1)

    # ---- j1 dan j2
    semua = []
    for peran, kol in pengumpul:
        for g in kol.galat:
            semua.append(f'[{peran}] {g}')
    laporan.butir('j1 0 galat konsol JavaScript (console.error dan pageerror) di semua halaman', not semua,
                  f'galat={len(semua)}; halaman dibuka={len(halaman)}; ' + ('; '.join(semua[:10]) or '0 galat'))
    laporan.butir('j2 0 respons >= 500 selama skrip', not galat_5xx,
                  f'respons 5xx={len(galat_5xx)}; ' + ('; '.join(galat_5xx[:10]) or '0'))
    laporan.tambah_catatan(f'Halaman yang dibuka: {sorted(halaman)}; peran terlacak: {sorted({p for p, _ in pengumpul})}')

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban penutupan Fase 0 PMKP (struktur perencanaan L1-L4)', isi))
