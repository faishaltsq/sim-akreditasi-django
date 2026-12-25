"""Uji peramban penutupan Fase 1 PMKP (Program Kerja Unit): pembuatan program, layar tiga zona, stepper,
isian bab, dan alur persetujuan penuh.

Berjalan di runner GitHub Actions dengan basis data baru (``uji-peramban.yml``). Semua data dummy dibuat
lewat ORM dan perintah manajemen. Sandi acak dari ``sandi_acak()`` hanya hidup di memori proses, tidak
pernah dicetak atau ditulis ke laporan. Setiap butir dibungkus supaya kegagalan satu butir tidak
menghentikan butir lain; butir yang gagal karena produk dilaporkan GAGAL beserta bukti, produk tidak diubah.

Butir: s1 (pemetaan), b1-b12 (fungsi), p1 (respons usang select berantai), v1 (responsif), j1/j2 (galat).
Urutan eksekusi mengikuti ketergantungan data, bukan nomor butir (lihat ``isi``).
"""
import io
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

PREFIKS = 'uji.pmkp1.'
URL_DAFTAR = '/proker/'
URL_ANAK = '/proker/struktur/anak/'
JENIS_NAMA = {'PRG_INST': 'Program Kerja Instalasi', 'RK_UNIT': 'Rencana Kerja Unit'}
TUJUAN = 'Tujuan uji PMKP: menurunkan angka insiden unit sepuluh persen.'
PENDAHULUAN = 'Pendahuluan uji PMKP: unit menyusun rencana kerja tahunan.'
JUDUL_MASALAH = 'Masalah uji PMKP keterlambatan asesmen'
CATATAN_PENDEK = 'pendek'
CATATAN_SAH = 'Mohon perbaiki tujuan dan pendahuluan unit.'
ZONA = ('1', '2a', '2b', '3')
LEBAR_UTAMA = 1366
TINGGI = 900


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


def url_layar(pk, **params):
    url = f'/proker/program/{pk}/'
    if params:
        url += '?' + '&'.join(f'{k}={v}' for k, v in params.items())
    return url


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
    from akreditasi.models import EvidenceFile, UnitKerja

    sandi = d.sandi_acak()

    keluar = io.StringIO()
    call_command('petakan_jenjang_proker', stdout=keluar)
    ringkasan = keluar.getvalue()

    def unit(kode):
        return UnitKerja.objects.filter(code=kode).first()

    aktif = UnitKerja.objects.filter(is_active=True).select_related('induk_proker')
    irin = unit('IRIN')
    l4a = None
    if irin is not None and irin.jenjang_proker == 3:
        l4a = aktif.filter(jenjang_proker=4, induk_proker=irin).order_by('code').first()
    if l4a is None:
        l4a = aktif.filter(jenjang_proker=4, induk_proker__jenjang_proker=3).order_by('code').first()
    l3 = l4a.induk_proker if l4a else None
    l2 = l3.induk_proker if l3 else None
    l1 = l2.induk_proker if l2 else None

    saudara = []
    l4b = None
    if l4a is not None:
        saudara = list(aktif.filter(jenjang_proker=4, induk_proker=l3).exclude(pk=l4a.pk).order_by('code'))
        l4b = saudara[0] if saudara else aktif.filter(jenjang_proker=4).exclude(pk=l4a.pk).order_by('code').first()

    # L2 lain di bawah L1 yang sama dan punya anak L3, untuk uji respons usang (p1).
    l2_lain = None
    if l1 is not None and l2 is not None:
        for kandidat in aktif.filter(jenjang_proker=2, induk_proker=l1).exclude(pk=l2.pk).order_by('code'):
            if aktif.filter(jenjang_proker=3, induk_proker=kandidat).exists():
                l2_lain = kandidat
                break

    kode = lambda u: u.code if u else None  # noqa: E731
    jalur_teks = (f'L1={kode(l1)}, L2={kode(l2)}, L3={kode(l3)}, L4-A={kode(l4a)}, L4-B={kode(l4b)} '
                  f'(satu L3 dengan A: {bool(l4b and l3 and l4b.induk_proker_id == l3.pk)}), L2 lain={kode(l2_lain)}')
    galat = [n for n, u in (('L1', l1), ('L2', l2), ('L3', l3), ('L4-A', l4a), ('L4-B', l4b)) if u is None]
    galat_jalur = f'jalur tidak lengkap (kosong: {", ".join(galat)}); {jalur_teks}' if galat else ''
    laporan.tambah_catatan(f'Jalur uji terpilih: {jalur_teks}')

    def akun(username, role, unit_kerja=None):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'unit_kerja': unit_kerja, 'full_name': f'Akun Uji {username}'})
        return u

    akun(PREFIKS + 'admin', 'ADMIN_RS')
    akun(PREFIKS + 'l1', 'KEPALA_UNIT', l1)
    akun(PREFIKS + 'l2', 'KEPALA_UNIT', l2)
    akun(PREFIKS + 'l3', 'KEPALA_UNIT', l3)
    akun(PREFIKS + 'l4a', 'KEPALA_UNIT', l4a)
    akun(PREFIKS + 'l4b', 'KEPALA_UNIT', l4b)

    # Dokumen: tampil di Pusat Berkas = kelompok terisi dan requirement kosong (pusat_berkas.dokumen_tampil()).
    # Dokumen tidak tampil = kelompok kosong (bukti EP biasa).
    tampil = EvidenceFile.objects.create(file_name='AAA uji pmkp1 regulasi.pdf', kelompok='REGULASI')
    tersembunyi = EvidenceFile.objects.create(file_name='AAA uji pmkp1 bukti ep.pdf', kelompok='')

    return {
        'sandi': sandi, 'ringkasan': ringkasan, 'galat_jalur': galat_jalur, 'jalur': jalur_teks,
        'l1': l1, 'l2': l2, 'l3': l3, 'a': l4a, 'b': l4b, 'saudara': saudara, 'l2_lain': l2_lain,
        'dok_tampil': tampil, 'dok_tersembunyi': tersembunyi,
    }


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.utils import timezone

    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import MasalahUnit, PersetujuanProker, ProgramKerja
    from akreditasi.proker_services.program import TAHAP_STEPPER

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan)
    sandi = data['sandi']
    tahun = timezone.localdate().year
    st = {}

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
        opsi.setdefault('viewport', {'width': LEBAR_UTAMA, 'height': TINGGI})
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

    def kirim(peran, url, form):
        """POST lewat request konteks (bukan fetch halaman) supaya 403/400 tidak menjadi galat konsol."""
        return ctx_(peran).request.post(
            base + url, headers={'X-CSRFToken': csrf(peran), 'Referer': base + '/'}, form=form, max_redirects=0)

    def ambil(peran, url):
        return ctx_(peran).request.get(base + url, max_redirects=0)

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def perlu_jalur():
        if data['galat_jalur']:
            raise RuntimeError(data['galat_jalur'])

    def perlu(kunci):
        if kunci not in st:
            raise RuntimeError(f'prasyarat {kunci} belum ada (butir sebelumnya gagal)')
        return st[kunci]

    def prog(kunci):
        return ProgramKerja.objects.get(pk=perlu(kunci))

    def jejak(program):
        return PersetujuanProker.objects.filter(program_id=program.pk).count()

    def snap(pk):
        p = ProgramKerja.objects.get(pk=pk)
        return (p.status, p.pendahuluan, p.latar_belakang, p.tujuan_umum, p.tujuan_khusus,
                p.jejak.count(), p.regulasi_acuan.count())

    def kotak(page, sel):
        return page.eval_on_selector(
            sel, 'e => { const r = e.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom,'
                 ' w: r.width, h: r.height}; }')

    def tumpang(a, b):
        w = min(a['r'], b['r']) - max(a['l'], b['l'])
        h = min(a['b'], b['b']) - max(a['t'], b['t'])
        return w > 1 and h > 1

    def aksi_ui(peran, pk, kode_aksi, catatan=None):
        """Buka layar program, isi catatan (bila ada), tekan tombol aksi Zona 3; kembalikan pesan di layar."""
        page = pg(peran)
        buka(peran, url_layar(pk))
        if catatan is not None:
            page.fill('#aksi-catatan', catatan)
        dialog, harap = [], []
        if kode_aksi == 'TETAPKAN':  # penetapan meminta konfirmasi yang menyebut nomor program
            harap = [f'Tetapkan program {ProgramKerja.objects.get(pk=pk).nomor}? '
                     'Setelah ditetapkan, isi program terkunci.']
            page.once('dialog', lambda dg: (dialog.append(dg.message), dg.accept()))
        with page.expect_navigation():
            page.click(f'[data-zona="3"] button[name="aksi"][value="{kode_aksi}"]')
        page.wait_for_load_state('networkidle')
        if dialog != harap:
            raise RuntimeError(f'konfirmasi {kode_aksi}: {dialog}, harap {harap}')
        return pesan(page)

    # ---- s1
    def s1():
        from akreditasi.proker_akses import unit_l1
        dirut = UnitKerja.objects.filter(code='DIRUT').first()
        l1_akses = unit_l1()
        ok = ('Pemetaan diterapkan' in data['ringkasan'] and not data['galat_jalur']
              and l1_akses is not None and l1_akses.pk == data['l1'].pk)
        return ok, (f'jalur: {data["jalur"]}; galat jalur="{data["galat_jalur"]}"; DIRUT jenjang='
                    f'{dirut.jenjang_proker if dirut else None}; unit_l1() = {l1_akses.code if l1_akses else None}; '
                    f'ringkasan perintah: {potong(data["ringkasan"], 300)}')
    uji('s1 Pemetaan berjalan; jalur L1..L4 dan unit B ditemukan', None, s1)

    # ---- login
    gagal_login = {}
    for peran, user in (('l3', 'l3'), ('l4a', 'l4a'), ('l4b', 'l4b'), ('l2', 'l2'), ('l1', 'l1'), ('admin', 'admin')):
        try:
            masuk(peran, PREFIKS + user)
        except Exception as exc:  # noqa: BLE001
            gagal_login[peran] = f'{type(exc).__name__}: {str(exc)[:160]}'
    laporan.tambah_catatan('Login berhasil: ' + ', '.join(k for k in konteks if k not in gagal_login)
                           + ('; gagal: ' + '; '.join(f'{k}={v}' for k, v in gagal_login.items()) if gagal_login else ''))

    # ---- b1
    def b1():
        perlu_jalur()
        l3, page = data['l3'], pg('l3')
        sebelum = ProgramKerja.objects.count()
        resp = buka('l3', URL_DAFTAR)
        sesudah_get = ProgramKerja.objects.count()
        terlihat = page.locator('#proker-cascading-js').is_visible()
        terpilih = [page.eval_on_selector(f'#proker-l{n}', 'e => e.value') for n in (1, 2, 3)]
        harap = [str(data['l1'].pk), str(data['l2'].pk), str(l3.pk)]
        label = rapat(page.inner_text('.pmkp-form-buat .pmkp-jenis-terpilih'))
        unit_tersembunyi = page.eval_on_selector('.pmkp-form-buat input[name="unit"]', 'e => e.value')
        page.select_option('#proker-tahun', value=str(tahun))
        d.screenshot(page, keluaran, 'b1_daftar_l3')
        with page.expect_navigation():
            page.click('.pmkp-form-buat button[type="submit"]')
        page.wait_for_load_state('networkidle')
        program = ProgramKerja.objects.filter(jenis='PRG_INST', unit=l3, tahun=tahun).first()
        if program is not None:
            st['prg'] = program.pk
        nomor_harap = f'PRG-INST-{l3.code.upper()}-{tahun}-01'
        redirect_ok = program is not None and f'/proker/program/{program.pk}/' in page.url
        d.screenshot(page, keluaran, 'b1_layar_prg_inst')
        ok = (resp.status == 200 and sesudah_get == sebelum and terlihat and terpilih == harap
              and label == JENIS_NAMA['PRG_INST'] and unit_tersembunyi == str(l3.pk)
              and redirect_ok and program.nomor == nomor_harap and program.status == 'DRAF')
        return ok, (f'GET daftar status={resp.status}; jumlah ProgramKerja sebelum={sebelum}, sesudah GET={sesudah_get}; '
                    f'select berantai tampil={terlihat}; L1-L3 terpilih={terpilih} (harap {harap}); '
                    f'jenis ditawarkan="{label}"; unit tersembunyi={unit_tersembunyi}; url akhir={page.url}; '
                    f'nomor={program.nomor if program else None} (harap {nomor_harap}); '
                    f'jenis={program.jenis if program else None}; status={program.status if program else None}')
    uji('b1 Kepala L3: daftar tidak membuat program; membuat PRG-INST lewat Zona 1 bernomor format P6', pg('l3'), b1)

    # ---- b2
    def b2():
        pk = perlu('prg')
        page = pg('l3')
        buka('l3', url_layar(pk, tahap=4))
        page.fill('#bab-tujuan_umum', TUJUAN)
        with page.expect_navigation():
            page.click('form[action$="/isian/"] button[type="submit"]')
        page.wait_for_load_state('networkidle')
        pesan_ok = pesan(page)
        di_db = prog('prg').tujuan_umum
        page.reload()
        page.wait_for_load_state('networkidle')
        di_layar = page.input_value('#bab-tujuan_umum')
        d.screenshot(page, keluaran, 'b2_isian_tersimpan')
        ok = 'Isian berhasil disimpan.' in pesan_ok and di_db == TUJUAN and di_layar == TUJUAN
        return ok, f'pesan="{pesan_ok}"; nilai di DB sesuai={di_db == TUJUAN}; setelah muat ulang sesuai={di_layar == TUJUAN}'
    uji('b2 Kepala L3 mengisi Tujuan di Tahap 4: pesan sukses, tersimpan, tampil setelah muat ulang', pg('l3'), b2)

    # ---- b3
    def b3():
        perlu_jalur()
        perlu('prg')
        a, page = data['a'], pg('l4a')
        buka('l4a', URL_DAFTAR)
        label = rapat(page.inner_text('.pmkp-form-buat .pmkp-jenis-terpilih'))
        unit_tersembunyi = page.eval_on_selector('.pmkp-form-buat input[name="unit"]', 'e => e.value')
        page.select_option('#proker-tahun', value=str(tahun))
        with page.expect_navigation():
            page.click('.pmkp-form-buat button[type="submit"]')
        page.wait_for_load_state('networkidle')
        rk = ProgramKerja.objects.filter(jenis='RK_UNIT', unit=a, tahun=tahun).first()
        if rk is not None:
            st['rk'] = rk.pk
        nomor_harap = f'RK-UNIT-{a.code.upper()}-{tahun}-01'
        panel = rapat(page.inner_text('[data-zona="2a"]'))
        d.screenshot(page, keluaran, 'b3_layar_rk_unit')
        ok = (label == JENIS_NAMA['RK_UNIT'] and unit_tersembunyi == str(a.pk) and rk is not None
              and rk.nomor == nomor_harap and rk.induk_id == st['prg'] and TUJUAN in panel)
        return ok, (f'jenis ditawarkan="{label}"; unit tersembunyi={unit_tersembunyi}; nomor={rk.nomor if rk else None} '
                    f'(harap {nomor_harap}); induk_id={rk.induk_id if rk else None} (PRG-INST {st["prg"]}); '
                    f'Zona 2A memuat Tujuan b2={TUJUAN in panel}; panel: {potong(panel, 200)}')
    uji('b3 Kepala L4-A membuat RK-UNIT: nomor benar, induk otomatis PRG-INST, Zona 2A memuat Tujuan warisan', pg('l4a'), b3)

    # ---- b4
    def b4():
        pk = perlu('rk')
        page = pg('l4a')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        buka('l4a', url_layar(pk, tahap=4))
        kotak_zona = {z: kotak(page, f'[data-zona="{z}"]') for z in ZONA}
        tampak = {z: (b['w'] > 0 and b['h'] > 0) for z, b in kotak_zona.items()}
        lebar_kontainer = kotak(page, '.pmkp-zona2')['w']
        rasio = kotak_zona['2a']['w'] / lebar_kontainer
        nomor = page.eval_on_selector_all('.pmkp-stepper .pmkp-langkah-nomor', 'els => els.map(e => e.textContent)')
        nama = page.eval_on_selector_all('.pmkp-stepper .pmkp-langkah-nama', 'els => els.map(e => e.textContent)')
        harap = [(str(n), t) for n, t in TAHAP_STEPPER]
        aktual = [(rapat(a), rapat(b)) for a, b in zip(nomor, nama)]
        stepper_ok = len(nomor) == 10 and len(nama) == 10 and aktual == harap
        warna = page.evaluate("""() => {
            const modul = document.querySelector('.modul-pmkp');
            const rgb = (v) => { const e = document.createElement('span'); e.style.color = 'var(' + v + ')';
                modul.appendChild(e); const c = getComputedStyle(e).color; e.remove(); return c; };
            const aktif = document.querySelectorAll('.pmkp-langkah-aktif');
            const cs = getComputedStyle(aktif[0]);
            return {n: aktif.length, nomor: aktif[0].getAttribute('data-langkah'), bg: cs.backgroundColor,
                    fg: cs.color, kuning: rgb('--pmkp-kuning'), navy: rgb('--pmkp-navy')};
        }""")
        warna_ok = (warna['n'] == 1 and warna['nomor'] == '4' and warna['bg'] == warna['kuning']
                    and warna['fg'] == warna['navy'])
        d.screenshot(page, keluaran, 'b4_layar_1366')
        ok = all(tampak.values()) and abs(rasio - 0.28) <= 0.02 and stepper_ok and warna_ok
        return ok, (f'zona tampak={tampak}; lebar 2A/kontainer={rasio:.3f} (harap 0,28 +- 0,02); stepper 10 langkah '
                    f'sesuai TAHAP_STEPPER={stepper_ok} (jumlah={len(nomor)}); langkah aktif={warna}')
    uji('b4 Layar RK-UNIT 1366 px: empat zona, Zona 2A 28%, stepper 10 langkah, langkah aktif kuning/navy', pg('l4a'), b4)

    # ---- b5
    def b5():
        pk = perlu('rk')
        page = pg('l4a')
        buka('l4a', url_layar(pk, tahap=5))
        n5 = page.locator('[data-tahap-segera]').count()
        isi5 = page.locator('[data-tahap-masalah]').count()
        d.screenshot(page, keluaran, 'b5_tahap5')
        buka('l4a', url_layar(pk, tahap=4))
        n4 = page.locator('[data-tahap-segera]').count()
        isi4 = page.locator('[data-tahap-masalah]').count()
        return (n5, isi5, n4, isi4) == (0, 1, 0, 0), (
            f'tahap=5: kartu segera={n5}, isi Tahap 5={isi5}; tahap=4: kartu segera={n4}, isi Tahap 5={isi4}')
    uji('b5 ?tahap=5 menampilkan isi Tahap 5 tanpa kartu segera; ?tahap=4 tidak menampilkan keduanya', pg('l4a'), b5)

    # ---- v1
    def v1():
        pk = perlu('rk')
        page = pg('l4a')
        hasil, semua_ok = [], True
        for lebar in (1366, 768):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            for nama, url in (('daftar', URL_DAFTAR), ('layar', url_layar(pk, tahap=4))):
                buka('l4a', url)
                sw, iw = page.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
                ok = sw <= iw
                catatan = [f'scrollWidth={sw} innerWidth={iw}']
                if nama == 'layar':
                    kb = {z: kotak(page, f'[data-zona="{z}"]') for z in ZONA}
                    bentrok = [(a, b) for i, a in enumerate(ZONA) for b in ZONA[i + 1:] if tumpang(kb[a], kb[b])]
                    if lebar == 768:
                        ok = ok and not bentrok
                    catatan.append(f'zona saling menimpa={bentrok or "tidak"}')
                d.screenshot(page, keluaran, f'v1_{nama}_{lebar}')
                semua_ok &= ok
                hasil.append(f'{nama}@{lebar}: {"ok" if ok else "GAGAL"} ({"; ".join(catatan)})')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return semua_ok, ' | '.join(hasil)
    uji('v1 Lebar 1366 dan 768 px: tanpa geser horizontal; pada 768 keempat zona tidak saling menimpa',
        pg('l4a'), v1)

    #: Penolakan isian pada program yang tidak lagi dapat diubah: layar 200, tidak ada yang disimpan.
    PESAN_TERKUNCI = 'Program ini tidak lagi dapat Anda ubah'

    # ---- b6
    def b6():
        pk = perlu('rk')
        page = pg('l4a')
        isian_url = f'/proker/program/{pk}/isian/'
        buka('l4a', url_layar(pk, tahap=4))
        setujui_draf = page.locator('button[name="aksi"][value="SETUJUI"]').count()
        page.fill('#bab-pendahuluan', PENDAHULUAN)
        with page.expect_navigation():
            page.click('form[action$="/isian/"] button[type="submit"]')
        page.wait_for_load_state('networkidle')
        pesan_simpan = pesan(page)
        pendahuluan_db = prog('rk').pendahuluan
        # Sejak Fase 2 RK-UNIT perlu minimal satu masalah di Tahap 5 sebelum diajukan.
        buka('l4a', url_layar(pk, tahap=5))
        page.fill('form[data-form-masalah] [name="judul"]', JUDUL_MASALAH)
        with page.expect_navigation():
            page.click('form[data-form-masalah] button[type="submit"]')
        page.wait_for_load_state('networkidle')
        pesan_masalah = pesan(page)
        n_masalah = MasalahUnit.objects.filter(program_id=pk, judul=JUDUL_MASALAH).count()
        buka('l4a', url_layar(pk, tahap=4))
        with page.expect_navigation():
            page.click('[data-zona="3"] button[name="aksi"][value="AJUKAN"]')
        page.wait_for_load_state('networkidle')
        pesan_ajukan = pesan(page)
        program = prog('rk')
        n_jejak = jejak(program)
        setujui_ajukan = page.locator('button[name="aksi"][value="SETUJUI"]').count()
        zona3 = rapat(page.inner_text('[data-zona="3"]'))
        d.screenshot(page, keluaran, 'b6_rk_diajukan')
        sebelum = snap(pk)
        r_isian = kirim('l4a', isian_url, {'tujuan_umum': 'diubah setelah diajukan', 'tahap': '4'})
        sesudah_isian = snap(pk)
        r_aksi = kirim('l4a', f'/proker/program/{pk}/aksi/', {'aksi': 'AJUKAN', 'catatan': ''})
        sesudah_aksi = snap(pk)
        ok = ('Isian berhasil disimpan.' in pesan_simpan and pendahuluan_db == PENDAHULUAN
              and 'Masalah berhasil ditambahkan.' in pesan_masalah and n_masalah == 1
              and program.status == 'DIAJUKAN' and n_jejak == 1 and setujui_draf == 0 and setujui_ajukan == 0
              and r_isian.status == 200 and PESAN_TERKUNCI in r_isian.text() and sebelum == sesudah_isian
              and r_aksi.status != 500 and sebelum == sesudah_aksi)
        return ok, (f'pesan simpan="{pesan_simpan}"; masalah Tahap 5={n_masalah} ("{pesan_masalah}"); '
                    f'pesan ajukan="{pesan_ajukan}"; status={program.status}; '
                    f'jejak={n_jejak}; tombol Setujui saat Draf={setujui_draf}, saat Diajukan={setujui_ajukan}; '
                    f'Zona 3: {potong(zona3, 120)}; POST isian setelah diajukan -> {r_isian.status} (DB tetap='
                    f'{sebelum == sesudah_isian}); POST AJUKAN kedua -> {r_aksi.status} (status dan jejak tetap='
                    f'{sebelum == sesudah_aksi})')
    uji('b6 Kepala L4-A: isi Pendahuluan, Ajukan (jejak 1, tanpa Setujui); POST isian ditolak dengan pesan tanpa menyimpan; AJUKAN ganda bukan 500',
        pg('l4a'), b6)

    # ---- b7
    def b7():
        pk = perlu('prg')
        rk = prog('rk')
        page = pg('l3')
        buka('l3', url_layar(pk))
        peringatan_sebelum = rapat(' '.join(page.locator('[data-zona="3"] .alert-warning').all_inner_texts()))
        with page.expect_navigation():
            page.click('[data-zona="3"] button[name="aksi"][value="AJUKAN"]')
        page.wait_for_load_state('networkidle')
        teks = pesan(page)
        program = prog('prg')
        d.screenshot(page, keluaran, 'b7_p5_diblokir')
        ok = (rk.nomor in teks and 'masih berstatus Diajukan' in teks and program.status == 'DRAF'
              and jejak(program) == 0)
        return ok, (f'pesan="{teks}"; status PRG-INST={program.status}; jejak={jejak(program)}; '
                    f'peringatan sebelum klik: {potong(peringatan_sebelum, 160)}')
    uji('b7 Kepala L3 mengajukan PRG-INST saat RK-UNIT A DIAJUKAN: penghalang P5 tampil, status tetap DRAF',
        pg('l3'), b7)

    # ---- b10
    def b10():
        perlu_jalur()
        pk = perlu('rk')
        page = pg('l4b')
        sebelum = snap(pk)
        r_get = ambil('l4b', url_layar(pk))
        r_isian = kirim('l4b', f'/proker/program/{pk}/isian/', {'tujuan_umum': 'dibajak', 'tahap': '4'})
        r_aksi = kirim('l4b', f'/proker/program/{pk}/aksi/', {'aksi': 'KEMBALIKAN', 'catatan': 'dibajak tanpa hak akses'})
        r_reg = kirim('l4b', f'/proker/program/{pk}/regulasi/', {'dokumen': str(data['dok_tampil'].pk)})
        sesudah = snap(pk)
        resp_daftar = buka('l4b', URL_DAFTAR)
        nomor_a = prog('rk').nomor
        html = page.content()
        d.screenshot(page, keluaran, 'b10_daftar_l4b')
        ok = (r_get.status == 403 and r_isian.status == 403 and r_aksi.status == 403 and r_reg.status == 403
              and sebelum == sesudah and resp_daftar.status == 200 and nomor_a not in html)
        return ok, (f'GET layar A -> {r_get.status}; POST isian -> {r_isian.status}; POST aksi -> {r_aksi.status}; '
                    f'POST regulasi -> {r_reg.status}; data A tidak berubah={sebelum == sesudah}; '
                    f'/proker/ L4-B status={resp_daftar.status}, memuat nomor A={nomor_a in html}')
    uji('b10 RF-1 Kepala L4-B terhadap program A: GET/POST isian/aksi 403, data tetap, daftar tidak memuat A',
        pg('l4b'), b10)

    # ---- b11 (sebelum b9: sesudah ditetapkan program terkunci)
    def b11():
        pk = perlu('prg')
        tampil, sembunyi = data['dok_tampil'], data['dok_tersembunyi']
        page = pg('l3')
        buka('l3', url_layar(pk, tahap=1))
        ada_kotak = page.locator(f'#dok-{tampil.pk}').count()
        ada_kotak_sembunyi = page.locator(f'#dok-{sembunyi.pk}').count()
        page.check(f'#dok-{tampil.pk}')
        with page.expect_navigation():
            page.click('form[action$="/regulasi/"] button[type="submit"]')
        page.wait_for_load_state('networkidle')
        pesan_ok = pesan(page)
        tersimpan = set(prog('prg').regulasi_acuan.values_list('pk', flat=True))
        page.reload()
        page.wait_for_load_state('networkidle')
        panel = rapat(page.inner_text('[data-zona="2a"]'))
        tercentang = page.is_checked(f'#dok-{tampil.pk}') if page.locator(f'#dok-{tampil.pk}').count() else False
        d.screenshot(page, keluaran, 'b11_regulasi')
        r400 = kirim('l3', f'/proker/program/{pk}/regulasi/', {'dokumen': str(sembunyi.pk)})
        setelah_400 = set(prog('prg').regulasi_acuan.values_list('pk', flat=True))
        ok = (ada_kotak == 1 and ada_kotak_sembunyi == 0 and 'Regulasi acuan berhasil disimpan.' in pesan_ok
              and tersimpan == {tampil.pk} and tampil.file_name in panel and tercentang
              and r400.status == 400 and setelah_400 == {tampil.pk})
        return ok, (f'kotak dokumen tampil={ada_kotak}, dokumen tidak tampil={ada_kotak_sembunyi}; pesan="{pesan_ok}"; '
                    f'tersimpan={tersimpan == {tampil.pk}}; nama di panel kiri={tampil.file_name in panel}; '
                    f'tercentang setelah muat ulang={tercentang}; POST id dokumen tidak tampil -> {r400.status}; '
                    f'regulasi tetap={setelah_400 == {tampil.pk}}')
    uji('b11 Rute regulasi (L3 pada PRG-INST): dokumen tampil tercantum di panel kiri; id tidak tampil -> 400',
        pg('l3'), b11)

    # ---- b12
    def b12():
        prg, rk = prog('prg'), prog('rk')
        page = pg('l3')
        buka('l3', URL_DAFTAR)
        page.click('#prokerMenu')
        menu = page.locator('#prokerMenu + .dropdown-menu')
        menu.wait_for(state='visible')
        teks = rapat(menu.inner_text())
        d.screenshot(page, keluaran, 'b12_menu_topbar')
        header = page.eval_on_selector_all('#prokerMenu + .dropdown-menu .dropdown-header', 'els => els.map(e => e.textContent)')
        header = [rapat(h) for h in header]
        link_prg = page.locator(f'#prokerMenu + .dropdown-menu a.dropdown-item[href="/proker/program/{prg.pk}/"]')
        link_rk = page.locator(f'#prokerMenu + .dropdown-menu a.dropdown-item[href="/proker/program/{rk.pk}/"]')
        urut = (teks.find(JENIS_NAMA['PRG_INST']) != -1 and teks.find(JENIS_NAMA['PRG_INST']) < teks.find(prg.nomor)
                < teks.find(JENIS_NAMA['RK_UNIT']) < teks.find(rk.nomor))
        ok = (link_prg.count() == 1 and link_rk.count() == 1 and prg.nomor in teks and rk.nomor in teks
              and JENIS_NAMA['PRG_INST'] in header and JENIS_NAMA['RK_UNIT'] in header and urut)
        return ok, (f'tajuk kelompok={header}; tautan PRG-INST={link_prg.count()}, RK-UNIT={link_rk.count()}; '
                    f'urutan kelompok benar={urut}; teks menu: {potong(teks, 250)}')
    uji('b12 Dropdown topbar Program Kerja (L3) memuat PRG-INST dan RK-UNIT, dikelompokkan per jenis', pg('l3'), b12)

    # ---- p1
    def p1():
        perlu_jalur()
        a_l2, b_l2 = data['l2'], data['l2_lain']
        if b_l2 is None:
            raise RuntimeError('tidak ada L2 kedua di bawah L1 yang sama dengan anak L3; ' + data['jalur'])
        page = pg('admin')
        buka('admin', URL_DAFTAR)
        if not page.locator('#proker-l1').is_visible():
            raise RuntimeError('select #proker-l1 tidak tampil')
        harap_a = {str(u.pk) for u in UnitKerja.objects.filter(is_active=True, jenjang_proker=3, induk_proker=a_l2)}
        harap_b = {str(u.pk) for u in UnitKerja.objects.filter(is_active=True, jenjang_proker=3, induk_proker=b_l2)}
        with page.expect_response(lambda r: URL_ANAK in r.url and 'jenjang=2' in r.url):
            page.select_option('#proker-l1', value=str(data['l1'].pk))
        page.wait_for_function(
            f"() => document.querySelector('#proker-l2 option[value=\"{a_l2.pk}\"]') !== null"
            f" && document.querySelector('#proker-l2 option[value=\"{b_l2.pk}\"]') !== null")

        tahan = []

        def penangan(route):
            url = route.request.url
            if 'jenjang=3' in url and not tahan:
                tahan.append((route, route.fetch(), time.time()))  # respons asli diambil, tetapi belum diteruskan
            else:
                route.continue_()
        page.route(re.compile(r'/proker/struktur/anak/'), penangan)
        try:
            page.select_option('#proker-l2', value=str(a_l2.pk))
            batas = time.time() + 10
            while not tahan and time.time() < batas:
                page.wait_for_timeout(50)
            if not tahan:
                raise RuntimeError('permintaan pertama ke endpoint anak tidak tertahan')
            with page.expect_response(lambda r: URL_ANAK in r.url and f'induk={b_l2.pk}&' in r.url):
                page.select_option('#proker-l2', value=str(b_l2.pk))
            page.wait_for_function(
                f"() => document.querySelectorAll('#proker-l3 option').length === {len(harap_b) + 1}")
            opsi_setelah_kedua = set(page.eval_on_selector_all('#proker-l3 option', 'els => els.map(e => e.value)')) - {''}
            sisa = 1.5 - (time.time() - tahan[0][2])
            if sisa > 0:
                page.wait_for_timeout(int(sisa * 1000))  # genapkan tahanan respons pertama sekitar 1,5 detik
            route, resp, _ = tahan[0]
            with page.expect_response(lambda r: URL_ANAK in r.url and f'induk={a_l2.pk}&' in r.url):
                route.fulfill(response=resp)
            page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))')
        finally:
            page.unroute(re.compile(r'/proker/struktur/anak/'), penangan)
        akhir = set(page.eval_on_selector_all('#proker-l3 option', 'els => els.map(e => e.value)')) - {''}
        d.screenshot(page, keluaran, 'p1_respons_usang')
        ok = (opsi_setelah_kedua == harap_b and akhir == harap_b and akhir.isdisjoint(harap_a - harap_b)
              and harap_a != harap_b)
        return ok, (f'L2 pertama={a_l2.code} (L3 harap {len(harap_a)}), L2 kedua={b_l2.code} (L3 harap {len(harap_b)}); '
                    f'opsi L3 setelah respons kedua milik L2 kedua={opsi_setelah_kedua == harap_b}; '
                    f'opsi L3 setelah respons pertama (usang) tiba={akhir == harap_b} ({len(akhir)} opsi)')
    uji('p1 Pengaman respons usang select berantai: respons L2 lama yang terlambat tidak menimpa opsi L3',
        pg('admin'), p1)

    # ---- b8
    def b8():
        pk = perlu('rk')
        pesan_pendek = aksi_ui('l3', pk, 'KEMBALIKAN', CATATAN_PENDEK)
        s_pendek = prog('rk').status
        j_pendek = jejak(prog('rk'))
        pesan_kembali = aksi_ui('l3', pk, 'KEMBALIKAN', CATATAN_SAH)
        s_kembali = prog('rk').status
        pesan_ajukan = aksi_ui('l4a', pk, 'AJUKAN')
        s_ajukan = prog('rk').status
        pesan_setuju = aksi_ui('l3', pk, 'SETUJUI')
        s_setuju = prog('rk').status
        d.screenshot(pg('l3'), keluaran, 'b8_rk_disetujui')
        ok = ('minimal 10 karakter' in pesan_pendek and s_pendek == 'DIAJUKAN' and j_pendek == 1
              and s_kembali == 'DIKEMBALIKAN' and s_ajukan == 'DIAJUKAN' and s_setuju == 'DISETUJUI')
        return ok, (f'KEMBALIKAN catatan pendek: pesan="{pesan_pendek}", status={s_pendek}, jejak={j_pendek}; '
                    f'KEMBALIKAN sah: status={s_kembali} ("{pesan_kembali}"); L4-A ajukan lagi: status={s_ajukan} '
                    f'("{pesan_ajukan}"); L3 Setujui: status={s_setuju} ("{pesan_setuju}")')
    uji('b8 Kepala L3 Kembalikan RK-UNIT A (catatan pendek ditolak, sah -> DIKEMBALIKAN); A ajukan lagi; L3 Setujui',
        pg('l3'), b8)

    # ---- b9
    def b9():
        pk_prg, pk_rk = perlu('prg'), perlu('rk')
        tahun_prg = prog('prg').tahun
        page = pg('l3')
        buka('l3', url_layar(pk_prg))
        punya_rk = ProgramKerja.objects.filter(jenis='RK_UNIT', tahun=tahun_prg).values('unit_id')
        tanpa_rk = list(UnitKerja.objects.filter(induk_proker=data['l3'], jenjang_proker=4, is_active=True)
                        .exclude(pk__in=punya_rk).order_by('name'))
        peringatan = rapat(' '.join(page.locator('[data-zona="3"] .alert-warning').all_inner_texts()))
        peringatan_ok = bool(tanpa_rk) and all(
            f'Unit {u.name} belum memiliki RK-UNIT tahun {tahun_prg}.' in peringatan for u in tanpa_rk)
        d.screenshot(page, keluaran, 'b9_peringatan_unit_tanpa_rk')
        aksi_ui('l3', pk_prg, 'AJUKAN')
        s_ajukan = prog('prg').status
        aksi_ui('l2', pk_prg, 'TERUSKAN')
        s_teruskan = prog('prg').status
        aksi_ui('l1', pk_prg, 'TETAPKAN')
        s_tetapkan = prog('prg').status
        s_rk = prog('rk').status
        tetap_rk = PersetujuanProker.objects.filter(program_id=pk_rk, aksi='TETAPKAN').count()
        # Terkunci: tombol ubah isian hilang dan POST isian ditolak.
        pa = pg('l4a')
        buka('l4a', url_layar(pk_rk, tahap=4))
        tombol = pa.locator('form[action$="/isian/"] button[type="submit"]').count()
        kolom = pa.locator('#bab-pendahuluan').count()
        teks_kunci = 'Isian hanya dapat diubah' in rapat(pa.inner_text('[data-zona="2b"]'))
        d.screenshot(pa, keluaran, 'b9_rk_ditetapkan')
        sebelum = snap(pk_rk)
        r_isian = kirim('l4a', f'/proker/program/{pk_rk}/isian/', {'tujuan_umum': 'diubah setelah ditetapkan', 'tahap': '4'})
        sesudah = snap(pk_rk)
        buka('l3', url_layar(pk_prg, tahap=4))
        tombol_prg = page.locator('form[action$="/isian/"] button[type="submit"]').count()
        r_isian_prg = kirim('l3', f'/proker/program/{pk_prg}/isian/', {'tujuan_umum': 'diubah setelah ditetapkan', 'tahap': '4'})
        ok = (peringatan_ok and s_ajukan == 'DIAJUKAN' and s_teruskan == 'DIREVIEW' and s_tetapkan == 'DITETAPKAN'
              and s_rk == 'DITETAPKAN' and tetap_rk == 1 and tombol == 0 and kolom == 0 and teks_kunci
              and r_isian.status == 200 and PESAN_TERKUNCI in r_isian.text() and sebelum == sesudah
              and tombol_prg == 0 and r_isian_prg.status == 200 and PESAN_TERKUNCI in r_isian_prg.text()
              and prog('prg').tujuan_umum == TUJUAN)
        return ok, (f'peringatan unit tanpa RK-UNIT ({[u.code for u in tanpa_rk]}) tampil di Zona 3={peringatan_ok} '
                    f'(teks: {potong(peringatan, 160)}); PRG-INST: ajukan={s_ajukan}, teruskan={s_teruskan}, '
                    f'tetapkan={s_tetapkan}; RK-UNIT A ikut={s_rk} (jejak TETAPKAN={tetap_rk}); RK terkunci: tombol simpan='
                    f'{tombol}, textarea={kolom}, keterangan terkunci={teks_kunci}, POST isian -> {r_isian.status} '
                    f'(DB tetap={sebelum == sesudah}); PRG-INST terkunci: tombol simpan={tombol_prg}, POST isian -> '
                    f'{r_isian_prg.status}')
    uji('b9 Alur PRG-INST: Ajukan (peringatan unit tanpa RK-UNIT), L2 Teruskan, L1 Tetapkan; RK ikut; terkunci',
        pg('l3'), b9)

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
    sys.exit(d.jalankan('Uji peramban penutupan Fase 1 PMKP (program kerja unit)', isi))
