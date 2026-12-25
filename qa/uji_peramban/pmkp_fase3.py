"""Uji peramban penutupan Fase 3 PMKP (Program Kerja Unit): Tahap 6 (penetapan indikator mutu, profil 20
elemen, target bertahap, keputusan atasan), kamus indikator contoh, akses RF-1, dan responsif.

Berjalan di runner GitHub Actions dengan basis data baru (``uji-peramban.yml``). Semua data dummy dibuat
lewat ORM dan perintah manajemen. Sandi acak dari ``sandi_acak()`` hanya hidup di memori proses, tidak
pernah dicetak atau ditulis ke laporan. Setiap butir dibungkus supaya kegagalan satu butir tidak
menghentikan butir lain; butir yang gagal karena produk dilaporkan GAGAL beserta bukti, produk tidak diubah.

Butir: s1 (pemetaan dan data), i1-i7 (Tahap 6), k1 (kamus contoh), r1-r2 (akses), v1 (responsif),
j1/j2 (galat).
Urutan eksekusi mengikuti ketergantungan data dan status, bukan nomor butir (lihat ``isi``):
s1, i1, i2, i3, i4, i5, r1, r2, i6, i7, k1, v1, j1, j2. r1 dan r2 (403/405/404) dan i5 dijalankan selagi
usulan masih USULAN dan sebelum i6 mengubah statusnya (DITOLAK, USULAN, DISETUJUI), supaya kebocoran akses
tampak sebagai perubahan data dan bukan tertutup oleh status. i7 (perubahan setelah disetujui) sengaja
dijalankan sesudah r1, r2, dan i6: ia butuh status DISETUJUI dan mengembalikannya ke USULAN, sehingga bila
ia berjalan lebih dulu, butir akses akan melihat status yang sudah bergeser.
"""
import io
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

PREFIKS = 'uji.pmkp3.'
URL_DAFTAR = '/proker/'
LEBAR_UTAMA = 1366
TINGGI = 900
JUDUL_MASALAH_A = 'Masalah unit A uji pmkp3 keterlambatan asesmen'
NAMA_IND_B = 'Indikator unit B uji pmkp3'
KODE_IND_B = 'UJI3-IND-B1'
CATATAN_SINGKAT = 'singkat'
CATATAN_TOLAK = 'Belum sesuai dengan masalah unit uji pmkp3'
TARGET_TW = {1: 88, 2: 94, 3: 98, 4: 100}
TARGET_TAHUNAN = 100
# 13 field ProfilIndikatorForm; dua kelompok untuk menguji kenaikan kelengkapan bertahap.
PROFIL_TAHAP_1 = {
    'dasar_pemikiran': 'Dasar pemikiran uji pmkp3', 'tujuan': 'Tujuan uji pmkp3',
    'definisi_operasional': 'Definisi operasional uji pmkp3', 'metode_pengumpulan': 'Metode uji pmkp3',
}
PROFIL_TAHAP_2 = {
    'kriteria_inklusi': 'Inklusi uji pmkp3', 'kriteria_eksklusi': 'Eksklusi uji pmkp3',
    'sumber_data': 'Sumber uji pmkp3', 'instrumen': 'Instrumen uji pmkp3',
    'populasi_sampel': 'Populasi uji pmkp3', 'periode_pengumpulan': 'Bulanan uji pmkp3',
    'periode_analisis': 'Triwulanan uji pmkp3', 'penyajian_data': 'Grafik uji pmkp3',
    'rujukan_regulasi': 'Rujukan uji pmkp3',
}
# Elemen profil (dari 20) yang terisi oleh tiap kelompok: kriteria inklusi dan eksklusi menjadi satu elemen,
# rujukan_regulasi bukan bagian dari 20 elemen.
ELEMEN_TAHAP_1 = 4
ELEMEN_TAHAP_2 = 7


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
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja

    sandi = d.sandi_acak()
    tahun = timezone.localdate().year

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

    kode = lambda u: u.code if u else None  # noqa: E731
    jalur_teks = (f'L1={kode(l1)}, L2={kode(l2)}, L3={kode(l3)}, L4-A={kode(l4a)}, L4-B={kode(l4b)} '
                  f'(satu L3 dengan A: {bool(l4b and l3 and l4b.induk_proker_id == l3.pk)})')
    galat = [n for n, u in (('L1', l1), ('L2', l2), ('L3', l3), ('L4-A', l4a), ('L4-B', l4b)) if u is None]
    galat_jalur = f'jalur tidak lengkap (kosong: {", ".join(galat)}); {jalur_teks}' if galat else ''
    laporan.tambah_catatan(f'Jalur uji terpilih: {jalur_teks}')

    data = {
        'sandi': sandi, 'tahun': tahun, 'ringkasan': ringkasan, 'galat_jalur': galat_jalur, 'galat_data': '',
        'jalur': jalur_teks, 'l1': l1, 'l2': l2, 'l3': l3, 'a': l4a, 'b': l4b,
        'seed': {'status': 'belum', 'alasan': '', 'galat': ''},
    }
    if galat_jalur:
        return data

    def akun(username, role, unit_kerja):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'unit_kerja': unit_kerja, 'full_name': f'Akun Uji {username}'})
        return u

    try:
        data['u_l3'] = akun(PREFIKS + 'l3', 'KEPALA_UNIT', l3)
        data['u_a'] = akun(PREFIKS + 'a', 'KEPALA_UNIT', l4a)
        data['u_b'] = akun(PREFIKS + 'b', 'KEPALA_UNIT', l4b)
        buat_fixture(data)
    except Exception as exc:  # noqa: BLE001
        baris = str(exc).strip().splitlines()
        data['galat_data'] = f'{type(exc).__name__}: {baris[0] if baris else ""}'
        return data

    try:
        keluar_seed = io.StringIO()
        buat_seed(data, akun, call_command, keluar_seed)
        data['seed']['keluaran'] = rapat(keluar_seed.getvalue())
    except Exception as exc:  # noqa: BLE001
        baris = str(exc).strip().splitlines()
        data['seed']['galat'] = f'{type(exc).__name__}: {baris[0] if baris else ""}'
    return data


def buat_fixture(data):
    """Tiga program, satu masalah di program A, satu indikator unit B yang diusulkan pada program B."""
    from akreditasi.proker_models import MasalahUnit, ProgramIndikator
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import IndikatorMutu

    tahun = data['tahun']
    data['prg'] = buat_program(data['l3'], tahun, data['u_l3'])
    data['rk_a'] = buat_program(data['a'], tahun, data['u_a'])
    data['rk_b'] = buat_program(data['b'], tahun, data['u_b'])

    data['masalah_a'] = MasalahUnit.objects.create(program=data['rk_a'], judul=JUDUL_MASALAH_A)
    data['ind_b'] = IndikatorMutu.objects.create(
        nama_indikator=NAMA_IND_B, kode_indikator=KODE_IND_B, unit=data['b'], jenis='IMU',
        dimensi_mutu='AMAN', numerator='Jumlah patuh', denominator='Jumlah pasien', target_nilai=100,
        satuan='%', arah_target='MIN')
    data['pi_b'] = ProgramIndikator.objects.create(program=data['rk_b'], indikator=data['ind_b'])
    # Indikator INM dan IMRS unit A tanpa baris usulan: ditawarkan di formulir Usulkan, dan 404 bila profil atau
    # targetnya dibuka tanpa baris usulan di program ini.
    data['ind_a_inm'] = IndikatorMutu.objects.create(
        nama_indikator='Indikator INM unit A uji pmkp3', kode_indikator='UJI3-INM-A1', unit=data['a'], jenis='INM',
        dimensi_mutu='AMAN', numerator='Jumlah patuh', denominator='Jumlah pasien', target_nilai=100,
        satuan='%', arah_target='MIN')
    data['ind_a_imrs'] = IndikatorMutu.objects.create(
        nama_indikator='Indikator IMRS unit A uji pmkp3', kode_indikator='UJI3-IMRS-A1', unit=data['a'],
        jenis='IMRS', dimensi_mutu='AMAN', numerator='Jumlah patuh', denominator='Jumlah pasien',
        target_nilai=100, satuan='%', arah_target='MIN')


def buat_seed(data, akun, call_command, keluar):
    """Jalankan seed kamus; unit sasarannya dibuat bila belum ada (basis data CI baru), lalu bila berjenjang,
    buat RK-UNIT tahun target dan usulkan kelima indikator seed. Dilewati hanya bila unit yang sudah ada belum
    berjenjang. Status ditulis ke ``data['seed']``."""
    from akreditasi.management.commands import seed_kamus_indikator_contoh as cmd
    from akreditasi.models import UnitKerja
    from akreditasi.proker_models import ProgramKerja
    from akreditasi.proker_services.indikator import usulkan_indikator
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import IndikatorMutu

    seed = data['seed']
    seed['tahun_capaian'] = cmd.TAHUN_CAPAIAN
    seed['tahun_target'] = cmd.TAHUN_TARGET
    seed['unit_kode'] = cmd.UNIT_CODE
    unit = UnitKerja.objects.filter(code=cmd.UNIT_CODE).first()
    seed['unit_dibuat'] = False
    if unit is None:
        # Basis data CI baru tidak memuat BANGSAL-INTERNA: buat sebagai L4 di bawah L3 uji, sama seperti unit
        # A dan B, supaya jenjang_proker, induk_proker, dan RK-UNIT-nya ada.
        a = data['a']
        unit = UnitKerja.objects.create(
            code=cmd.UNIT_CODE, name='Bangsal Penyakit Dalam (uji pmkp3)', level=a.level, parent=a.parent,
            jenjang_proker=4, induk_proker=data['l3'], jenjang_proker_manual=True, is_active=True)
        seed['unit_dibuat'] = True
    call_command('seed_kamus_indikator_contoh', stdout=keluar)
    if unit.jenjang_proker is None:
        seed['status'] = 'dilewati'
        seed['alasan'] = (f'unit {cmd.UNIT_CODE} ada tetapi belum berjenjang perencanaan setelah '
                          'petakan_jenjang_proker, sehingga RK-UNIT tidak dapat dibuat')
        return
    user = akun(PREFIKS + 'seed', 'KEPALA_UNIT', unit)
    try:
        program = buat_program(unit, cmd.TAHUN_TARGET, user)
    except Exception:  # noqa: BLE001
        program = ProgramKerja.objects.filter(unit=unit, tahun=cmd.TAHUN_TARGET).first()
        if program is None:
            raise
    indikator = []
    for item in cmd.KAMUS_CONTOH:
        ind = IndikatorMutu.objects.filter(unit=unit, nama_indikator=item['nama_indikator']).first()
        if ind is None:
            raise RuntimeError(f'indikator seed nomor {item["nomor"]} tidak ditemukan setelah seed')
        usulkan_indikator(program, ind, user=user)
        indikator.append(ind)
    seed.update(status='siap', unit=unit, program=program, user=user, indikator=indikator)


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.models import AuditLog
    from akreditasi.proker_models import ProgramIndikator, ProgramKerja, TargetIndikator
    from akreditasi.proker_services.alur import CATATAN_MINIMAL
    from akreditasi.risiko_models import IndikatorMutu

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan)
    sandi = data['sandi']
    tahun = data['tahun']
    seed = data['seed']
    st = {}

    pengumpul = []
    galat_5xx = []
    halaman = set()
    konteks = {}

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

    waktu_login = []

    def masuk(peran, username):
        # Batas login 8 panggilan/60 detik per IP (GET + POST dihitung): tahan
        # diri maksimal 3 percobaan per 62 detik agar 429 tidak pernah terjadi.
        while True:
            sekarang = time.monotonic()
            terakhir = [t for t in waktu_login if sekarang - t < 62]
            if len(terakhir) < 3:
                break
            time.sleep(max(0.5, 62 - (sekarang - terakhir[0]) + 0.5))
        waktu_login.append(time.monotonic())
        ctx, page = buat(peran)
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

    def catat_5xx(peran, resp):
        if resp.status >= 500:
            galat_5xx.append(f'[{peran}/request] {resp.status} {resp.url}')
        return resp

    def buka(peran, url):
        page = pg(peran)
        resp = page.goto(base + url)
        page.wait_for_load_state('networkidle')
        return resp

    def kirim(peran, url, form):
        """POST lewat request konteks (bukan fetch halaman) supaya 403/404/405 tidak menjadi galat konsol."""
        return catat_5xx(peran, ctx_(peran).request.post(
            base + url, headers={'X-CSRFToken': csrf(peran), 'Referer': base + '/'},
            form={k: str(v) for k, v in form.items()}, max_redirects=0))

    def ambil(peran, url):
        return catat_5xx(peran, ctx_(peran).request.get(base + url, max_redirects=0))

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def rute(nama, *args):
        return reverse(f'akreditasi:{nama}', args=list(args))

    def url_layar(pk, **params):
        url = rute('proker_program_layar', pk)
        if params:
            url += '?' + '&'.join(f'{k}={v}' for k, v in params.items())
        return url

    def perlu_data():
        if data['galat_jalur']:
            raise RuntimeError(data['galat_jalur'])
        if data['galat_data']:
            raise RuntimeError('data uji gagal dibuat: ' + data['galat_data'])

    def prog(kunci):
        return ProgramKerja.objects.get(pk=data[kunci].pk)

    def isi_form(form, nilai):
        for nama, v in nilai.items():
            el = form.locator(f'[name="{nama}"]')
            if el.evaluate('e => e.tagName') == 'SELECT':
                el.select_option(value=str(v))
            else:
                el.fill(str(v))

    def klik_dan_tunggu(page, selektor):
        with page.expect_navigation():
            page.click(selektor)
        page.wait_for_load_state('networkidle')

    def buka_target(page, pi_pk):
        # Baris memiliki lebih dari satu rincian: buka yang memuat formulir target.
        page.evaluate("pk => { document.querySelector('tr[data-indikator=\"' + pk + '\"] form[data-form-target]')"
                      ".closest('details').open = true; }", str(pi_pk))

    def tahap6_a():
        return url_layar(data['rk_a'].pk, tahap=6)

    def hitung():
        return (IndikatorMutu.objects.count(), ProgramIndikator.objects.count(), TargetIndikator.objects.count())

    def nilai_target(ind):
        return {t.triwulan: float(t.nilai) for t in TargetIndikator.objects.filter(indikator=ind, tahun=tahun)}

    def pecah_kelengkapan(teks):
        cocok = re.fullmatch(r'(\d+)/(\d+)', rapat(teks))
        return (int(cocok.group(1)), int(cocok.group(2))) if cocok else None

    def baca_kelengkapan(page, pi_pk):
        return pecah_kelengkapan(page.inner_text(f'tr[data-indikator="{pi_pk}"] [data-kelengkapan]'))

    def status_di_layar(page, pi_pk):
        loc = page.locator(f'tr[data-indikator="{pi_pk}"] td[data-status]')
        return loc.first.get_attribute('data-status') if loc.count() == 1 else None

    def isi_putus(page, pi_pk, tombol, catatan):
        form = page.locator(f'form[data-form-putus="{pi_pk}"]')
        form.locator('input[name="catatan"]').fill(catatan)
        with page.expect_navigation():
            form.locator(f'button[name="keputusan"][value="{tombol}"]').click()
        page.wait_for_load_state('networkidle')

    # ---- s1
    def s1():
        perlu_data()
        n_prog = ProgramKerja.objects.filter(
            pk__in=[data['prg'].pk, data['rk_a'].pk, data['rk_b'].pk]).count()
        ok = ('Pemetaan diterapkan' in data['ringkasan'] and n_prog == 3
              and data['rk_a'].induk_id == data['prg'].pk and not seed['galat'])
        if seed['status'] == 'siap':
            teks_seed = (f'seed siap: unit {seed["unit_kode"]}, RK-UNIT {seed["program"].nomor} tahun '
                         f'{seed["program"].tahun}, {len(seed["indikator"])} indikator diusulkan')
        elif seed['status'] == 'dilewati':
            teks_seed = f'seed dilewati: {seed["alasan"]}'
        else:
            teks_seed = f'seed gagal: {seed["galat"]}'
        return ok, (f'jalur: {data["jalur"]}; program dibuat={n_prog}/3 (PRG-INST {data["prg"].nomor}, RK-UNIT A '
                    f'{data["rk_a"].nomor}, RK-UNIT B {data["rk_b"].nomor}); induk A = PRG-INST: '
                    f'{data["rk_a"].induk_id == data["prg"].pk}; tahun program={tahun}; masalah A id='
                    f'{data["masalah_a"].pk}; indikator unit B={data["ind_b"].kode_indikator} dengan '
                    f'ProgramIndikator di program B; {teks_seed}; ringkasan perintah: {potong(data["ringkasan"], 160)}')
    uji('s1 Pemetaan berjalan; jalur unit A, B, L3 ditemukan; program, masalah A, indikator B, dan seed kamus terbuat',
        None, s1)

    # ---- login
    gagal_login = {}
    if not data['galat_jalur'] and not data['galat_data']:
        daftar_login = [('l3', 'l3'), ('l4a', 'a'), ('l4b', 'b')]
        if seed['status'] == 'siap':
            daftar_login.append(('seed', 'seed'))
        for peran, user in daftar_login:
            try:
                masuk(peran, PREFIKS + user)
            except Exception as exc:  # noqa: BLE001
                gagal_login[peran] = f'{type(exc).__name__}: {str(exc)[:160]}'
    laporan.tambah_catatan('Login berhasil: ' + ', '.join(k for k in konteks if k not in gagal_login)
                           + ('; gagal: ' + '; '.join(f'{k}={v}' for k, v in gagal_login.items()) if gagal_login else ''))

    # ---- i1
    def i1():
        perlu_data()
        page = pg('l4a')
        sebelum = hitung()
        resp = buka('l4a', tahap6_a())
        sesudah = hitung()
        penanda = page.locator('[data-tahap-indikator]').count()
        segera = page.locator('[data-tahap-segera]').count()
        judul = rapat(page.locator('[data-tahap-indikator] h2').first.inner_text()) if penanda else ''
        aktif = page.locator('a[data-langkah="6"][aria-current="step"]').count()
        kosong = page.locator('[data-indikator-kosong]').count()
        d.screenshot(page, keluaran, 'i1_tahap6_kosong')
        ok = (resp.status == 200 and penanda == 1 and segera == 0 and f'tahun {tahun}' in judul
              and aktif == 1 and kosong == 1 and sebelum == sesudah)
        return ok, (f'GET ?tahap=6 status={resp.status}; penanda Tahap 6 (data-tahap-indikator)={penanda}; kartu '
                    f'"Segera tersedia"={segera}; judul="{judul}"; langkah 6 aktif di stepper={aktif}; pesan '
                    f'belum ada indikator={kosong}; (IndikatorMutu, ProgramIndikator, TargetIndikator) sebelum='
                    f'{sebelum}, sesudah GET={sesudah}')
    uji('i1 Kepala A membuka ?tahap=6 RK-UNIT A: 200, penanda Tahap 6 tanpa kartu Segera tersedia, GET tanpa efek (RF-5)',
        pg('l4a'), i1)

    # ---- i2
    def i2():
        perlu_data()
        page = pg('l4a')
        mid = data['masalah_a'].pk
        pka = data['rk_a'].pk
        url_form = rute('proker_indikator_dari_masalah', pka, mid)
        buka('l4a', url_layar(pka, tahap=5))
        tombol = page.locator(f'[data-masalah="{mid}"] a[data-tombol-buat-indikator]')
        href = tombol.first.get_attribute('href') if tombol.count() else None
        teks_tombol = rapat(tombol.first.inner_text()) if tombol.count() else ''
        sebelum = hitung()
        with page.expect_navigation() as nav:
            tombol.first.click()
        page.wait_for_load_state('networkidle')
        status_form = nav.value.status
        sesudah_get = hitung()
        penanda = page.locator('[data-form-indikator="baru"]').count()
        judul_h1 = rapat(page.locator('[data-form-indikator] h2').first.inner_text())
        nama_awal = page.input_value('form[data-form-isian] [name="nama_indikator"]')
        arah_awal = page.input_value('form[data-form-isian] [name="arah_target"]')
        masalah_tampil = rapat(page.locator('[data-form-indikator] strong').first.inner_text())
        d.screenshot(page, keluaran, 'i2_form_dari_masalah')
        form = page.locator('form[data-form-isian]')
        isi_form(form, {'dimensi_mutu': 'AMAN', 'numerator': 'Jumlah asesmen lengkap uji pmkp3',
                        'denominator': 'Jumlah pasien masuk uji pmkp3', 'target_nilai': '100', 'satuan': '%',
                        'tipe_pengukuran': 'persen', 'faktor_pengali': '100', 'pj': 'Penanggung jawab uji pmkp3'})
        with page.expect_navigation():
            form.locator('button[type="submit"]').click()
        page.wait_for_load_state('networkidle')
        pesan_ok = pesan(page)
        baru = list(IndikatorMutu.objects.filter(unit=data['a'], nama_indikator=JUDUL_MASALAH_A))
        sesudah_post = hitung()
        if len(baru) != 1:
            return False, (f'indikator baru tidak terbentuk tepat satu (jumlah={len(baru)}); pesan="{pesan_ok}"; '
                           f'status form={status_form}; url sekarang={page.url}')
        ind = baru[0]
        pis = list(ProgramIndikator.objects.filter(program=data['rk_a'], indikator=ind))
        st['ind_a'], st['pi_a'] = ind.pk, (pis[0].pk if pis else None)
        pola = re.fullmatch(rf'IMU-{re.escape(data["a"].code)}-\d{{3}}', ind.kode_indikator) is not None
        status_baris = status_di_layar(page, st['pi_a']) if pis else None
        d.screenshot(page, keluaran, 'i2_tahap6_usulan')
        ok = (href == url_form and teks_tombol == 'Buat indikator' and status_form == 200 and penanda == 1
              and judul_h1 == 'Buat indikator dari masalah' and nama_awal == JUDUL_MASALAH_A
              and arah_awal == 'MIN' and masalah_tampil == JUDUL_MASALAH_A and sebelum == sesudah_get
              and ind.jenis == 'IMU' and pola and ind.unit_id == data['a'].pk
              and len(pis) == 1 and pis[0].status_penetapan == 'USULAN' and pis[0].masalah_id == mid
              and sesudah_post[0] == sebelum[0] + 1 and sesudah_post[1] == sebelum[1] + 1
              and sesudah_post[2] == sebelum[2]
              and f'Indikator {ind.kode_indikator} dibuat dan diusulkan.' in pesan_ok
              and urlsplit_path(page.url) == rute('proker_program_layar', pka) and status_baris == 'USULAN')
        return ok, (f'tombol "{teks_tombol}" href sesuai={href == url_form}; GET form status={status_form}, form '
                    f'mode baru={penanda}, judul="{judul_h1}", nama awal sesuai masalah={nama_awal == JUDUL_MASALAH_A}, '
                    f'arah awal={arah_awal}; hitungan sebelum={sebelum}, sesudah GET={sesudah_get}, sesudah simpan='
                    f'{sesudah_post}; kode={ind.kode_indikator} (pola IMU-{{KODE_UNIT}}-{{NNN}}={pola}), jenis={ind.jenis}, '
                    f'unit sesuai={ind.unit_id == data["a"].pk}; ProgramIndikator={len(pis)} status='
                    f'{pis[0].status_penetapan if pis else None}; pesan="{pesan_ok}"; status di Tahap 6={status_baris}')
    uji('i2 Kepala A menekan Buat indikator pada masalah Tahap 5: form terisi dari masalah, GET tanpa efek, simpan '
        'membuat IMU berkode IMU-{KODE_UNIT}-{NNN} dan satu usulan', pg('l4a'), i2)

    # ---- i3
    def i3():
        perlu_data()
        page = pg('l4a')
        if 'ind_a' not in st or st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        pka, iid, piid = data['rk_a'].pk, st['ind_a'], st['pi_a']
        url_profil = rute('proker_indikator_profil', pka, iid)
        buka('l4a', tahap6_a())
        awal_layar = baca_kelengkapan(page, piid)
        awal_db = IndikatorMutu.objects.get(pk=iid).kelengkapan_profil()
        tautan = page.locator(f'tr[data-indikator="{piid}"] a[href="{url_profil}"]')
        teks_tautan = rapat(tautan.first.inner_text()) if tautan.count() else ''
        with page.expect_navigation() as nav:
            tautan.first.click()
        page.wait_for_load_state('networkidle')
        status_get = nav.value.status
        n_textarea = page.locator('form[data-form-isian] textarea').count()
        penanda = page.locator('[data-form-indikator="profil"]').count()
        d.screenshot(page, keluaran, 'i3_form_profil')

        def simpan(nilai):
            form = page.locator('form[data-form-isian]')
            isi_form(form, nilai)
            with page.expect_navigation():
                form.locator('button[type="submit"]').click()
            page.wait_for_load_state('networkidle')
            return pesan(page)

        pesan_1 = simpan(PROFIL_TAHAP_1)
        tengah_layar = baca_kelengkapan(page, piid)
        tengah_db = IndikatorMutu.objects.get(pk=iid).kelengkapan_profil()
        buka('l4a', url_profil)
        pesan_2 = simpan(PROFIL_TAHAP_2)
        akhir_layar = baca_kelengkapan(page, piid)
        akhir_db = IndikatorMutu.objects.get(pk=iid).kelengkapan_profil()
        d.screenshot(page, keluaran, 'i3_tahap6_profil_terisi')
        ind = IndikatorMutu.objects.get(pk=iid)
        tersimpan = all(getattr(ind, k) == v for k, v in {**PROFIL_TAHAP_1, **PROFIL_TAHAP_2}.items())

        # Label jenis dibaca di tampilan baca-saja (Kepala L3 bukan penyunting program A).
        buka_l3 = buka('l3', url_profil)
        pg_l3 = pg('l3')
        tabel = pg_l3.locator('[data-tabel-profil]').count()
        form_l3 = pg_l3.locator('form[data-form-isian]').count()
        baris = [(rapat(tr.locator('th').inner_text()), rapat(tr.locator('td').inner_text()))
                 for tr in pg_l3.locator('[data-tabel-profil] tbody tr').all()]
        jenis = [v for k, v in baris if 'jenis indikator' in k.casefold()]
        kosong = [k for k, v in baris if v == '-']
        d.screenshot(pg_l3, keluaran, 'i3_profil_baca_saja_l3')
        ok = (teks_tautan == 'Profil' and status_get == 200 and penanda == 1 and n_textarea == 13
              and awal_layar == awal_db and awal_layar[1] == 20
              and 'Profil indikator berhasil disimpan.' in pesan_1
              and tengah_layar == tengah_db and tengah_layar[0] == awal_layar[0] + ELEMEN_TAHAP_1
              and 'Profil indikator berhasil disimpan.' in pesan_2
              and akhir_layar == akhir_db and akhir_layar[0] == tengah_layar[0] + ELEMEN_TAHAP_2 and tersimpan
              and buka_l3.status == 200 and tabel == 1 and form_l3 == 0 and len(baris) == 20 and jenis == ['IMP-Unit'])
        return ok, (f'tautan "{teks_tautan}"; form profil status={status_get}, textarea={n_textarea} (harap 13); '
                    f'kelengkapan layar awal={awal_layar} (DB {awal_db}), setelah 4 isian={tengah_layar} (DB '
                    f'{tengah_db}; harap +{ELEMEN_TAHAP_1}), setelah 9 isian lagi={akhir_layar} (DB {akhir_db}; harap '
                    f'+{ELEMEN_TAHAP_2}); 13 field tersimpan={tersimpan}; pesan="{pesan_1}" / "{pesan_2}"; tampilan '
                    f'baca-saja Kepala L3: status={buka_l3.status}, tabel profil={tabel}, form isian={form_l3}, baris='
                    f'{len(baris)}, label jenis={jenis}, elemen kosong={kosong}')
    uji('i3 Kepala A mengisi profil indikator: kelengkapan n/20 naik sesuai isian, 13 field tersimpan, label jenis '
        'IMP-Unit tampil', pg('l4a'), i3)

    # ---- i4
    def i4():
        perlu_data()
        page = pg('l4a')
        if 'ind_a' not in st or st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        pka, iid, piid = data['rk_a'].pk, st['ind_a'], st['pi_a']
        ind = IndikatorMutu.objects.get(pk=iid)
        url_target = rute('proker_indikator_target', pka, iid)
        buka('l4a', tahap6_a())
        buka_target(page, piid)
        form = page.locator(f'form[data-form-target="{iid}"]')
        aksi = form.get_attribute('action')
        teks_tombol = rapat(form.locator('button[type="submit"]').inner_text())
        isi_form(form, {'tahunan': TARGET_TAHUNAN, **{f'tw{n}': v for n, v in TARGET_TW.items()}})
        with page.expect_navigation():
            form.locator('button[type="submit"]').click()
        page.wait_for_load_state('networkidle')
        pesan_ok = pesan(page)
        tersimpan = nilai_target(ind)
        harap = {0: float(TARGET_TAHUNAN), **{n: float(v) for n, v in TARGET_TW.items()}}
        teks_target = rapat(page.inner_text(f'tr[data-indikator="{piid}"] [data-target]'))
        harap_teks = ['Tahunan: 100'] + [f'TW{n}: {v}' for n, v in TARGET_TW.items()]
        tampil = all(t in teks_target for t in harap_teks)
        d.screenshot(page, keluaran, 'i4_target_tersimpan')
        # POST target tahunan bukan angka: tidak 5xx, tidak mengubah baris.
        sebelum = hitung()
        sebelum_nilai = nilai_target(ind)
        r_abc = kirim('l4a', url_target, {'tahunan': 'abc', 'tw1': 'x'})
        sesudah = hitung()
        sesudah_nilai = nilai_target(ind)
        buka('l4a', tahap6_a())
        pesan_abc = pesan(page)
        ok = (aksi == url_target and teks_tombol == 'Simpan target' and 'Target indikator berhasil disimpan.' in pesan_ok
              and tersimpan == harap and tampil and r_abc.status < 500 and sebelum == sesudah
              and sebelum_nilai == sesudah_nilai and 'Target tahunan' in pesan_abc)
        return ok, (f'form target action sesuai={aksi == url_target}, tombol "{teks_tombol}"; pesan="{pesan_ok}"; baris '
                    f'TargetIndikator tahun {tahun}={tersimpan} (harap {harap}); tampil di Tahap 6="{teks_target}" '
                    f'(sesuai={tampil}); POST tahunan=abc -> {r_abc.status}, hitungan {sebelum} -> {sesudah}, nilai '
                    f'tidak berubah={sebelum_nilai == sesudah_nilai}; pesan sesudahnya="{pesan_abc}"')
    uji('i4 Kepala A mengisi target tahunan 100 dan TW 88/94/98/100: lima baris tersimpan dan tampil; tahunan bukan '
        'angka tanpa 5xx dan tanpa baris baru', pg('l4a'), i4)

    # ---- i5 (selagi USULAN: 403 berasal dari akses, bukan dari status)
    def i5():
        perlu_data()
        page = pg('l4a')
        if st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        pka, piid = data['rk_a'].pk, st['pi_a']
        url_putus = rute('proker_indikator_putus', pka, piid)
        buka('l4a', tahap6_a())
        form_putus = page.locator('form[data-form-putus]').count()
        r_setuju = kirim('l4a', url_putus, {'keputusan': 'SETUJUI'})
        r_tolak = kirim('l4a', url_putus, {'keputusan': 'TOLAK', 'catatan': CATATAN_TOLAK})
        pi = ProgramIndikator.objects.get(pk=piid)
        ok = (r_setuju.status == 403 and r_tolak.status == 403 and pi.status_penetapan == 'USULAN'
              and pi.disetujui_oleh_id is None and form_putus == 0)
        return ok, (f'formulir keputusan tampil untuk Kepala A={form_putus}; POST SETUJUI -> {r_setuju.status}; POST '
                    f'TOLAK dengan catatan sah -> {r_tolak.status}; status_penetapan={pi.status_penetapan}, '
                    f'disetujui_oleh kosong={pi.disetujui_oleh_id is None}')
    uji('i5 Kepala A memutuskan usulan unitnya sendiri: 403, status tetap USULAN, formulir keputusan tidak tampil',
        pg('l4a'), i5)

    # ---- r1 (RF-1; sebelum i6 supaya kebocoran tampak sebagai perubahan status)
    def r1():
        perlu_data()
        if 'ind_a' not in st or st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        pka, pkb = data['rk_a'].pk, data['rk_b'].pk
        iid, piid = st['ind_a'], st['pi_a']
        ind_b, pi_b = data['ind_b'], data['pi_b']
        buka('l4b', URL_DAFTAR)  # memastikan cookie CSRF milik kepala B

        def potret():
            ind = IndikatorMutu.objects.get(pk=iid)
            return (hitung(), list(ProgramIndikator.objects.order_by('pk').values_list(
                'pk', 'status_penetapan', 'catatan')), nilai_target(ind), nilai_target(ind_b),
                ind.dasar_pemikiran, ind.numerator)

        sebelum = potret()
        b_ke_a = {
            'GET profil': ambil('l4b', rute('proker_indikator_profil', pka, iid)),
            'POST profil': kirim('l4b', rute('proker_indikator_profil', pka, iid), {'dasar_pemikiran': 'dibajak'}),
            'POST target': kirim('l4b', rute('proker_indikator_target', pka, iid), {'tahunan': '50'}),
            'POST putus': kirim('l4b', rute('proker_indikator_putus', pka, piid), {'keputusan': 'SETUJUI'}),
            'POST usul': kirim('l4b', rute('proker_indikator_usul', pka), {'indikator': iid}),
            'GET dari-masalah': ambil('l4b', rute('proker_indikator_dari_masalah', pka, data['masalah_a'].pk)),
        }
        a_ke_b = {
            'GET profil ind B di URL A': ambil('l4a', rute('proker_indikator_profil', pka, ind_b.pk)),
            'POST profil ind B di URL A': kirim('l4a', rute('proker_indikator_profil', pka, ind_b.pk),
                                                {'dasar_pemikiran': 'dibajak'}),
            'POST target ind B di URL A': kirim('l4a', rute('proker_indikator_target', pka, ind_b.pk),
                                                {'tahunan': '50'}),
            'POST usul ind B di URL A': kirim('l4a', rute('proker_indikator_usul', pka),
                                              {'indikator': ind_b.pk}),
            'POST putus PI B di URL A': kirim('l4a', rute('proker_indikator_putus', pka, pi_b.pk),
                                              {'keputusan': 'SETUJUI'}),
        }
        sesudah = potret()
        tidak_ada = {
            'GET profil id tidak ada': ambil('l4a', rute('proker_indikator_profil', pka, 99999999)).status,
            'POST putus id tidak ada': kirim('l4a', rute('proker_indikator_putus', pka, 99999999),
                                             {'keputusan': 'SETUJUI'}).status,
            'GET profil dalam lingkup tanpa baris usulan': ambil(
                'l4a', rute('proker_indikator_profil', pka, data['ind_a_inm'].pk)).status,
            'POST profil dalam lingkup tanpa baris usulan': kirim(
                'l4a', rute('proker_indikator_profil', pka, data['ind_a_inm'].pk),
                {'dasar_pemikiran': 'dibajak'}).status,
            'POST target dalam lingkup tanpa baris usulan': kirim(
                'l4a', rute('proker_indikator_target', pka, data['ind_a_inm'].pk), {'tahunan': '50'}).status,
        }
        status = {k: v.status for k, v in {**b_ke_a, **a_ke_b}.items()}
        # Keputusan atas baris usulan milik program lain dijawab 404; selebihnya 403.
        harapan = {k: 404 if k == 'POST putus PI B di URL A' else 403 for k in status}
        ok = (status == harapan and sebelum == sesudah
              and all(s == 404 for s in tidak_ada.values())
              and not TargetIndikator.objects.filter(indikator=data['ind_a_inm']).exists())
        return ok, (f'status Kepala B ke program A dan Kepala A dengan id unit B={status}; id tidak ada={tidak_ada}; '
                    f'data tidak berubah (hitungan, status usulan, target, profil)={sebelum == sesudah}')
    uji('r1 RF-1 Kepala B terhadap indikator program A: profil GET/POST, target, putus, usul, dari-masalah semuanya 403; '
        'Kepala A dengan id indikator unit B pada URL program A 403 (F16), baris usulan unit B pada URL itu 404, id tidak ada dan indikator dalam lingkup tanpa baris usulan 404; data tetap',
        pg('l4b'), r1)

    # ---- r2
    def r2():
        perlu_data()
        if 'ind_a' not in st or st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        pka = data['rk_a'].pk
        get_ke_post = {
            'usul': rute('proker_indikator_usul', pka),
            'target': rute('proker_indikator_target', pka, st['ind_a']),
            'putus': rute('proker_indikator_putus', pka, st['pi_a']),
        }
        sebelum = hitung()
        status = {k: ambil('l4a', u).status for k, u in get_ke_post.items()}
        sesudah = hitung()
        ok = all(s == 405 for s in status.values()) and sebelum == sesudah
        return ok, f'GET pada rute khusus-POST (usul, target, putus)={status}; data tidak berubah={sebelum == sesudah}'
    uji('r2 GET pada rute khusus-POST (usul, target, putus) menghasilkan 405', pg('l4a'), r2)

    # ---- i6
    def i6():
        perlu_data()
        page = pg('l3')
        if st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        piid, iid, pka = st['pi_a'], st['ind_a'], data['rk_a'].pk
        sub = []

        def status():
            return ProgramIndikator.objects.get(pk=piid).status_penetapan

        buka('l3', tahap6_a())
        tombol = {rapat(t) for t in page.locator(f'form[data-form-putus="{piid}"] button').all_inner_texts()}
        d.screenshot(page, keluaran, 'i6_putus_l3')
        # a) TOLAK dengan catatan pendek ditolak dengan pesan, status tetap
        isi_putus(page, piid, 'TOLAK', CATATAN_SINGKAT)
        pesan_pendek = pesan(page)
        ok_a = (f'Catatan penolakan wajib diisi, minimal {CATATAN_MINIMAL} karakter.' in pesan_pendek
                and status() == 'USULAN')
        sub.append(f'a) catatan {len(CATATAN_SINGKAT)} karakter: pesan="{pesan_pendek}", status={status()} ok={ok_a}')
        # b) TOLAK sah
        isi_putus(page, piid, 'TOLAK', CATATAN_TOLAK)
        pesan_tolak = pesan(page)
        pi = ProgramIndikator.objects.get(pk=piid)
        ok_b = ('Keputusan indikator berhasil disimpan.' in pesan_tolak and pi.status_penetapan == 'DITOLAK'
                and pi.catatan == CATATAN_TOLAK and status_di_layar(page, piid) == 'DITOLAK'
                and page.locator(f'form[data-form-putus="{piid}"]').count() == 0)
        sub.append(f'b) TOLAK sah: pesan="{pesan_tolak}", status={pi.status_penetapan}, tampil={status_di_layar(page, piid)} '
                   f'ok={ok_b}')
        # c) Kepala A mengusulkan ulang lewat formulir Usulkan
        pa = pg('l4a')
        buka('l4a', tahap6_a())
        form_usul = pa.locator('form[data-form-usul]')
        opsi = {o.get_attribute('value'): rapat(o.inner_text())
                for o in form_usul.locator('select[name="indikator"] option').all()}
        kode_ulang = IndikatorMutu.objects.get(pk=iid).kode_indikator
        harap_opsi = {
            str(iid): f'{kode_ulang} - {JUDUL_MASALAH_A} (IMP-Unit)',
            str(data['ind_a_inm'].pk): 'UJI3-INM-A1 - Indikator INM unit A uji pmkp3 (INM)',
            str(data['ind_a_imrs'].pk): 'UJI3-IMRS-A1 - Indikator IMRS unit A uji pmkp3 (IMP-RS)',
        }
        ok_opsi = all(opsi.get(k) == v for k, v in harap_opsi.items())
        form_usul.locator('select[name="indikator"]').select_option(value=str(iid))
        form_usul.locator('select[name="masalah"]').select_option(value=str(data['masalah_a'].pk))
        teks_usul = rapat(form_usul.locator('button[type="submit"]').inner_text())
        with pa.expect_navigation():
            form_usul.locator('button[type="submit"]').click()
        pa.wait_for_load_state('networkidle')
        pesan_usul = pesan(pa)
        pi = ProgramIndikator.objects.get(pk=piid)
        kode = IndikatorMutu.objects.get(pk=iid).kode_indikator
        n_pi = ProgramIndikator.objects.filter(program=data['rk_a'], indikator_id=iid).count()
        ok_c = (ok_opsi and teks_usul == 'Usulkan' and f'Indikator {kode} diusulkan.' in pesan_usul
                and pi.status_penetapan == 'USULAN' and pi.catatan == '' and pi.disetujui_oleh_id is None
                and n_pi == 1 and status_di_layar(pa, piid) == 'USULAN')
        sub.append(f'c) opsi dropdown (INM, IMP-RS, IMP-Unit berlabel) sesuai={ok_opsi} (opsi: {opsi}); usul ulang '
                   f'oleh Kepala A: pesan="{pesan_usul}", status={pi.status_penetapan}, baris usulan='
                   f'{n_pi}, catatan dibersihkan={pi.catatan == ""} ok={ok_c}')
        # d) Kepala L3 SETUJUI
        buka('l3', tahap6_a())
        isi_putus(page, piid, 'SETUJUI', '')
        pesan_setuju = pesan(page)
        pi = ProgramIndikator.objects.get(pk=piid)
        baris_l3 = rapat(page.inner_text(f'tr[data-indikator="{piid}"] td[data-status]'))
        buka('l4a', tahap6_a())
        status_a = status_di_layar(pa, piid)
        d.screenshot(page, keluaran, 'i6_disetujui')
        ok_d = ('Keputusan indikator berhasil disimpan.' in pesan_setuju and pi.status_penetapan == 'DISETUJUI'
                and pi.disetujui_oleh_id == data['u_l3'].pk and baris_l3.startswith('Disetujui')
                and status_a == 'DISETUJUI' and page.locator(f'form[data-form-putus="{piid}"]').count() == 0)
        sub.append(f'd) SETUJUI: pesan="{pesan_setuju}", status={pi.status_penetapan}, teks Tahap 6 L3="{baris_l3}", '
                   f'terlihat Kepala A={status_a}, disetujui oleh L3={pi.disetujui_oleh_id == data["u_l3"].pk} ok={ok_d}')
        ok = ok_a and ok_b and ok_c and ok_d and tombol == {'Setujui indikator', 'Tolak indikator'}
        return ok, f'tombol keputusan={sorted(tombol)}; ' + ' | '.join(sub)
    uji('i6 Kepala L3 memutuskan: TOLAK catatan pendek ditolak, TOLAK sah DITOLAK, Kepala A usul ulang USULAN, '
        'SETUJUI DISETUJUI dan tampil di Tahap 6', pg('l3'), i6)

    # ---- i7 (I2: perubahan setelah disetujui; sesudah r1, r2, i6 supaya status DISETUJUI ada dan 403/404 sudah teruji)
    def i7():
        perlu_data()
        page = pg('l4a')
        if st.get('pi_a') is None or 'ind_a' not in st:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        piid, iid = st['pi_a'], st['ind_a']
        if ProgramIndikator.objects.get(pk=piid).status_penetapan != 'DISETUJUI':
            raise RuntimeError('prasyarat i6 belum ada: indikator belum DISETUJUI')
        ind = IndikatorMutu.objects.get(pk=iid)

        def kirim_target(tahunan, tw1):
            buka('l4a', tahap6_a())
            buka_target(page, piid)
            form = page.locator(f'form[data-form-target="{iid}"]')
            isi_form(form, {'tahunan': tahunan, 'tw1': tw1})
            with page.expect_navigation():
                form.locator('button[type="submit"]').click()
            page.wait_for_load_state('networkidle')
            return pesan(page)

        # a) kirim ulang nilai yang sama pada indikator DISETUJUI: tidak ada perubahan
        n_log = AuditLog.objects.count()
        pesan_sama = kirim_target(TARGET_TAHUNAN, TARGET_TW[1])
        pi = ProgramIndikator.objects.get(pk=piid)
        ok_a = ('Tidak ada perubahan yang disimpan.' in pesan_sama and pi.status_penetapan == 'DISETUJUI'
                and AuditLog.objects.count() == n_log and status_di_layar(page, piid) == 'DISETUJUI')
        # b) ubah target: kembali ke usulan
        pesan_ubah = kirim_target(TARGET_TAHUNAN, 70)
        pi = ProgramIndikator.objects.get(pk=piid)
        tersimpan = nilai_target(ind)
        d.screenshot(page, keluaran, 'i7_kembali_usulan')
        ok_b = ('Perubahan disimpan. Indikator kembali menjadi usulan dan perlu disetujui ulang oleh atasan.'
                in pesan_ubah and pi.status_penetapan == 'USULAN' and pi.disetujui_oleh_id is None
                and pi.disetujui_at is None and status_di_layar(page, piid) == 'USULAN'
                and tersimpan.get(1) == 70.0 and tersimpan.get(0) == float(TARGET_TAHUNAN)
                and AuditLog.objects.filter(model_name='ProgramIndikator', detail__contains='USULAN').exists())
        # c) kirim ulang nilai yang sama pada USULAN: tetap tidak ada perubahan
        pesan_ulang = kirim_target(TARGET_TAHUNAN, 70)
        ok_c = ('Tidak ada perubahan yang disimpan.' in pesan_ulang
                and ProgramIndikator.objects.get(pk=piid).status_penetapan == 'USULAN')
        return ok_a and ok_b and ok_c, (
            f'a) kirim ulang sama pada DISETUJUI: pesan="{pesan_sama}", status tetap DISETUJUI ok={ok_a}; '
            f'b) ubah TW1 ke 70: pesan="{pesan_ubah}", status={pi.status_penetapan}, disetujui_oleh kosong='
            f'{pi.disetujui_oleh_id is None}, target={tersimpan} ok={ok_b}; c) kirim ulang 70: pesan="{pesan_ulang}" '
            f'ok={ok_c}')
    uji('i7 Kepala A mengubah target indikator yang sudah disetujui: status kembali USULAN dengan pesan info; kirim '
        'ulang nilai sama menampilkan Tidak ada perubahan yang disimpan', pg('l4a'), i7)

    # ---- k1
    def k1():
        if seed['galat']:
            raise RuntimeError('seed kamus gagal dipasang: ' + seed['galat'])
        if seed['status'] == 'dilewati':
            return True, 'DILEWATI: ' + seed['alasan']
        if seed['status'] != 'siap' or 'seed' not in konteks:
            raise RuntimeError('seed belum siap atau login akun seed gagal')
        page = pg('seed')
        prog_seed = seed['program']
        sebelum = hitung()
        resp = buka('seed', url_layar(prog_seed.pk, tahap=6))
        sesudah = hitung()
        kepala = [rapat(t).casefold() for t in page.locator('[data-tabel-indikator] thead th').all_inner_texts()]
        harap_kepala = f'capaian {seed["tahun_capaian"]}'
        judul = [rapat(page.locator(f'tr[data-indikator="{pi.pk}"] td').nth(2).inner_text())
                 for pi in ProgramIndikator.objects.filter(program=prog_seed).order_by('pk')]
        judul_seed = [i.nama_indikator for i in seed['indikator']]
        muncul = [any(j.startswith(nama) for j in judul) for nama in judul_seed]
        pi1 = ProgramIndikator.objects.get(program=prog_seed, indikator=seed['indikator'][0])
        capaian1 = rapat(page.inner_text(f'tr[data-indikator="{pi1.pk}"] [data-capaian]'))
        sumber1 = page.get_attribute(f'tr[data-indikator="{pi1.pk}"] [data-capaian]', 'data-capaian')
        target1 = rapat(page.inner_text(f'tr[data-indikator="{pi1.pk}"] [data-target]'))
        n_manual = page.locator('[data-tabel-indikator] td[data-capaian="MANUAL"]').count()
        # Semua indikator seed (termasuk INM dan IMRS) sudah diusulkan, jadi tidak boleh ditawarkan lagi; bila
        # tidak ada calon lain, teks kosong yang baru tampil.
        kode_seed = {i.kode_indikator for i in seed['indikator']}
        opsi_seed = [rapat(o) for o in page.locator('form[data-form-usul] select[name="indikator"] option')
                     .all_inner_texts() if rapat(o).split(' - ')[0] in kode_seed]
        ada_form_usul = page.locator('form[data-form-usul]').count()
        teks_kosong = 'Tidak ada indikator aktif unit ini atau subunitnya yang dapat diusulkan.'
        ok_usul = not opsi_seed and (ada_form_usul == 1 or teks_kosong in rapat(page.inner_text('main')))
        d.screenshot(page, keluaran, 'k1_tahap6_seed')
        harap_target = ['Tahunan: 100', 'TW1: 88', 'TW2: 94', 'TW3: 98', 'TW4: 100']
        ok = (resp.status == 200 and sebelum == sesudah and harap_kepala in kepala and all(muncul)
              and len(judul_seed) == 5 and capaian1.startswith('79') and '(manual)' in capaian1 and sumber1 == 'MANUAL'
              and n_manual >= 5 and all(t in target1 for t in harap_target) and ok_usul)
        return ok, (f'unit seed {seed["unit_kode"]}, RK-UNIT {prog_seed.nomor} tahun {prog_seed.tahun}; status='
                    f'{resp.status}; kepala tabel memuat "{harap_kepala}"={harap_kepala in kepala} (kepala: {kepala}); '
                    f'5 judul seed tampil={muncul}; indikator 1 capaian="{capaian1}" (data-capaian={sumber1}), target='
                    f'"{target1}"; sel capaian manual={n_manual} (harap >= 5); opsi seed yang masih ditawarkan={opsi_seed}, formulir usul='
                    f'{ada_form_usul}, teks kosong baru tampil atau ada calon lain={ok_usul}; unit dibuat oleh skrip='
                    f'{seed.get("unit_dibuat")}; GET tanpa efek={sebelum == sesudah}')
    if seed['status'] == 'dilewati':
        laporan.butir('k1 Program unit seed membuka ?tahap=6: lima judul seed, kolom Capaian 2026, indikator 1 bernilai 79 (manual)',
                      True, 'DILEWATI: ' + seed['alasan'])
    else:
        uji('k1 Program unit seed membuka ?tahap=6: lima judul seed, kolom Capaian 2026, indikator 1 bernilai 79 (manual)',
            pg('seed'), k1)

    # ---- v1
    def v1():
        perlu_data()
        page = pg('l4a')
        if st.get('pi_a') is None:
            raise RuntimeError('prasyarat i2 belum ada (butir sebelumnya gagal)')
        hasil, semua_ok = [], True
        for lebar in (1366, 768):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka('l4a', tahap6_a())
            for keadaan in ('tertutup', 'target terbuka'):
                if keadaan == 'target terbuka':
                    buka_target(page, st['pi_a'])
                sw, iw = page.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
                ok = sw <= iw
                d.screenshot(page, keluaran, f'v1_tahap6_{lebar}_{keadaan.split()[0]}')
                semua_ok &= ok
                hasil.append(f'tahap6@{lebar} {keadaan}: {"ok" if ok else "GAGAL"} (scrollWidth={sw} innerWidth={iw})')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return semua_ok, ' | '.join(hasil)
    uji('v1 Lebar 1366 dan 768 px untuk ?tahap=6 RK-UNIT A: tanpa geser horizontal', pg('l4a'), v1)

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


def urlsplit_path(url):
    from urllib.parse import urlsplit
    return urlsplit(url).path


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban penutupan Fase 3 PMKP (Tahap 6 indikator mutu)', isi))
