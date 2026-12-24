"""Uji peramban penutupan Fase 2 PMKP (Program Kerja Unit): Tahap 1 (data unit tahunan, data manual, bukti
data) dan Tahap 5 (masalah, kandidat, USG, prioritas, RCA/FMEA, bukti masalah), akses RF-1, dan responsif.

Berjalan di runner GitHub Actions dengan basis data baru (``uji-peramban.yml``). Semua data dummy dibuat
lewat ORM dan perintah manajemen. Sandi acak dari ``sandi_acak()`` hanya hidup di memori proses, tidak
pernah dicetak atau ditulis ke laporan. Setiap butir dibungkus supaya kegagalan satu butir tidak
menghentikan butir lain; butir yang gagal karena produk dilaporkan GAGAL beserta bukti, produk tidak diubah.

Butir: s1 (pemetaan dan data), d1-d4 (Tahap 1), m1-m8 (Tahap 5), r1-r3 (akses), v1 (responsif), j1/j2 (galat).
Urutan eksekusi mengikuti ketergantungan data, bukan nomor butir (lihat ``isi``): r1, r2, dan v1 dijalankan
sebelum m7 karena AJUKAN mengunci program (rute tulis menjadi 403 sebelum pemeriksaan lain).
"""
import io
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

PREFIKS = 'uji.pmkp2.'
URL_DAFTAR = '/proker/'
LEBAR_UTAMA = 1366
TINGGI = 900
PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'
JUDUL_RISIKO = 'Pasien jatuh uji pmkp2'
JUDUL_MASALAH_B = 'Masalah unit B uji pmkp2'
JUDUL_M14 = 'Masalah uji pmkp2 skor empat belas'
JUDUL_M9 = 'Masalah uji pmkp2 skor sembilan'
TEKS_MANUAL = 'Isian manual uji pmkp2: sebagian besar pasien parsial care.'
TEKS_MANUAL_LAGI = 'Isian manual uji pmkp2 setelah diajukan.'
KANDIDAT_JENIS = ('INDIKATOR_MERAH_KUNING', 'RISIKO_TINGGI', 'EP_SKOR_0')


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


def buat_fixture(data):
    """Tiga program, data kandidat unit A (tahun data N), serta masalah dan bukti unit B."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from akreditasi.models import Category, Framework, QualityRecord, StandardItem
    from akreditasi.proker_models import MasalahUnit
    from akreditasi.proker_services.bukti import unggah_bukti
    from akreditasi.proker_services.kandidat import kandidat_masalah
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, RisikoUnit

    tahun, n_data = data['tahun'], data['tahun'] - 1
    a = data['a']
    data['prg'] = buat_program(data['l3'], tahun, data['u_l3'])
    data['rk_a'] = buat_program(a, tahun, data['u_a'])
    data['rk_b'] = buat_program(data['b'], tahun, data['u_b'])

    # Kandidat INDIKATOR_MERAH_KUNING: capaian 50% dari target 100 (MERAH). CatatanIndikator.save() dapat
    # membuat RisikoUnit draf otomatis; jumlah baris tidak diasumsikan, dipotret sesudah fixture.
    ind = IndikatorMutu.objects.create(
        nama_indikator='Indikator uji pmkp2 kepatuhan', kode_indikator='UJI2-IND-1', unit=a, jenis='IMU',
        dimensi_mutu='AMAN', numerator='Jumlah patuh', denominator='Jumlah pasien', target_nilai=100,
        arah_target='MIN')
    CatatanIndikator.objects.create(
        indikator=ind, bulan=3, tahun=n_data, nilai_numerator=50, nilai_denominator=100)

    # Kandidat RISIKO_TINGGI: dampak 5 x probabilitas 4.
    RisikoUnit.objects.create(
        unit=a, tahun=n_data, periode='TAHUNAN', kategori_risiko='KLINIS', jenis_risiko=JUDUL_RISIKO,
        deskripsi_risiko='Deskripsi risiko uji pmkp2', dampak=5, probabilitas=4, strategi_mitigasi='KURANGI',
        rencana_aksi='Rencana uji', pj_mitigasi='Penanggung jawab uji')

    # Kandidat EP_SKOR_0: QualityRecord unit A, skor 0, sudah dinilai, pada EP katalog aktif. Kerangka
    # sendiri hanya dibuat bila belum ada yang aktif (kerangka bersaing kalah dari katalog hasil migrasi).
    kerangka = Framework.active()
    if kerangka is None:
        kerangka = Framework.objects.create(
            name='Kerangka uji pmkp2', version='1', edition='1', lifecycle='ACTIVE', is_active=True,
            source_hash='p2' * 32)
        kategori = Category.objects.create(framework=kerangka, code='UJI2', name='Pokja uji pmkp2', order=1)
        StandardItem.objects.create(
            category=kategori, sub_standard='UJI2 1', sub_title='Sub standar uji pmkp2', code='UJI2 1 EP a',
            description='Deskripsi EP uji pmkp2', order=1)
    butir_ep = StandardItem.objects.filter(category__framework=kerangka).order_by('code', 'pk').first()
    QualityRecord.objects.update_or_create(
        standard_item=butir_ep, defaults={'unit': a, 'score': 0, 'assessment_state': 'ASSESSED'})

    # Unit B: satu masalah dan satu bukti milik program B (untuk uji 403/404).
    data['masalah_b'] = MasalahUnit.objects.create(program=data['rk_b'], judul=JUDUL_MASALAH_B)
    data['bukti_b'] = unggah_bukti(
        SimpleUploadedFile('uji-pmkp2-bukti-b.pdf', PDF, content_type='application/pdf'),
        'LAINNYA', data['rk_b'], data['u_b'])

    data['kandidat_awal'] = [f"{k['jenis']}|{k['judul']}" for k in kandidat_masalah(data['rk_a'])]
    data['jenis_kandidat_awal'] = [k['jenis'] for k in kandidat_masalah(data['rk_a'])]
    data['n_risiko_awal'] = RisikoUnit.objects.count()


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from akreditasi.proker_models import BuktiProker, DataUnitTahunan, MasalahUnit, ProgramKerja
    from akreditasi.proker_services import data_unit as layanan_data
    from akreditasi.proker_services import kandidat as layanan_kandidat
    from akreditasi.proker_services import prioritas
    from akreditasi.proker_services.kapasitas import kapasitas_unit
    from akreditasi.risiko_models import RisikoUnit

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan)
    sandi = data['sandi']
    tahun = data['tahun']
    n_data = tahun - 1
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

    def masuk(peran, username):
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

    def kirim_berkas(peran, url, form):
        isi_form_ = {k: str(v) for k, v in form.items()}
        isi_form_['berkas'] = {'name': 'uji-pmkp2-penyusup.pdf', 'mimeType': 'application/pdf', 'buffer': PDF}
        return catat_5xx(peran, ctx_(peran).request.post(
            base + url, headers={'X-CSRFToken': csrf(peran), 'Referer': base + '/'},
            multipart=isi_form_, max_redirects=0))

    def ambil(peran, url):
        return catat_5xx(peran, ctx_(peran).request.get(base + url, max_redirects=0))

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def ringkasan_unggah(page):
        """Ringkasan sesudah muat ulang otomatis; teksnya disisipkan skrip, jadi ditunggu."""
        page.wait_for_function(
            "() => { const e = document.querySelector('[data-ringkasan-unggah]'); return e && e.textContent; }")
        return rapat(' | '.join(page.locator('[data-ringkasan-unggah][role="status"]').all_inner_texts()))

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

    def buka_detail(page, pk):
        page.evaluate("pk => { document.querySelector('[data-masalah=\"' + pk + '\"] details').open = true; }",
                      str(pk))

    def klik_dan_tunggu(page, selektor):
        with page.expect_navigation():
            page.click(selektor)
        page.wait_for_load_state('networkidle')

    def kotak(page, sel):
        return page.eval_on_selector(
            sel, 'e => { const r = e.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom,'
                 ' w: r.width, h: r.height}; }')

    def kunci_kandidat_di_layar(page):
        return page.eval_on_selector_all('[data-kandidat]', 'els => els.map(e => e.getAttribute("data-kandidat"))')

    def klik_jadikan(page, kunci):
        for el in page.query_selector_all('[data-kandidat]'):
            if el.get_attribute('data-kandidat') == kunci:
                with page.expect_navigation():
                    el.query_selector('[data-tombol-jadikan]').click()
                page.wait_for_load_state('networkidle')
                return True
        return False

    def tahap1_a():
        return url_layar(data['rk_a'].pk, tahap=1)

    def tahap5_a():
        return url_layar(data['rk_a'].pk, tahap=5)

    def isian_masalah(**kw):
        isian = {'judul': 'Masalah penyusup', 'uraian': '', 'sumber_data': '', 'data_pendukung': '',
                 'u': 5, 's': 5, 'g': 4, 'dampak': 3, 'probabilitas': 4}
        isian.update(kw)
        return isian

    def snap_masalah(program):
        return list(MasalahUnit.objects.filter(program=program).order_by('pk').values_list(
            'pk', 'judul', 'u', 's', 'g', 'dampak', 'probabilitas', 'risiko_id', 'metode_analisis'))

    def snap_a():
        manual = (DataUnitTahunan.objects.filter(unit=data['a'], tahun=n_data).values_list('manual', flat=True)
                  .first())
        return (MasalahUnit.objects.count(), BuktiProker.objects.count(), RisikoUnit.objects.count(),
                snap_masalah(data['rk_a']), manual)

    # ---- s1
    def s1():
        perlu_data()
        n_prog = ProgramKerja.objects.filter(
            pk__in=[data['prg'].pk, data['rk_a'].pk, data['rk_b'].pk]).count()
        jenis = data['jenis_kandidat_awal']
        ok = ('Pemetaan diterapkan' in data['ringkasan'] and n_prog == 3
              and all(j in jenis for j in KANDIDAT_JENIS) and data['rk_a'].induk_id == data['prg'].pk)
        return ok, (f'jalur: {data["jalur"]}; program dibuat={n_prog}/3 (PRG-INST {data["prg"].nomor}, RK-UNIT A '
                    f'{data["rk_a"].nomor}, RK-UNIT B {data["rk_b"].nomor}); induk A = PRG-INST: '
                    f'{data["rk_a"].induk_id == data["prg"].pk}; tahun program={tahun}, tahun data={n_data}; '
                    f'jenis kandidat awal unit A={jenis}; RisikoUnit total sesudah fixture={data["n_risiko_awal"]}; '
                    f'ringkasan perintah: {potong(data["ringkasan"], 200)}')
    uji('s1 Pemetaan berjalan; jalur unit A, B, L3 ditemukan; tiga program dan data kandidat terbuat', None, s1)

    # ---- login
    gagal_login = {}
    if not data['galat_jalur'] and not data['galat_data']:
        for peran, user in (('l3', 'l3'), ('l4a', 'a'), ('l4b', 'b')):
            try:
                masuk(peran, PREFIKS + user)
            except Exception as exc:  # noqa: BLE001
                gagal_login[peran] = f'{type(exc).__name__}: {str(exc)[:160]}'
    laporan.tambah_catatan('Login berhasil: ' + ', '.join(k for k in konteks if k not in gagal_login)
                           + ('; gagal: ' + '; '.join(f'{k}={v}' for k, v in gagal_login.items()) if gagal_login else ''))

    # ---- d1
    def d1():
        perlu_data()
        page = pg('l4a')
        sebelum = DataUnitTahunan.objects.count()
        resp = buka('l4a', tahap1_a())
        sesudah = DataUnitTahunan.objects.count()
        label = rapat(page.inner_text('[data-label-tahun-data]'))
        kosong = rapat(page.inner_text('[data-data-kosong]')) if page.locator('[data-data-kosong]').count() else ''
        d.screenshot(page, keluaran, 'd1_tahap1_belum_disegarkan')
        ok = (resp.status == 200 and label == f'Data tahun {n_data}'
              and 'Data belum pernah disegarkan.' in kosong and sebelum == sesudah)
        return ok, (f'GET ?tahap=1 status={resp.status}; label="{label}" (harap "Data tahun {n_data}"); '
                    f'pesan kosong="{kosong}"; DataUnitTahunan sebelum={sebelum}, sesudah GET={sesudah}')
    uji('d1 Kepala A membuka ?tahap=1: 200, label Data tahun N, "belum pernah disegarkan", GET tidak membuat data',
        pg('l4a'), d1)

    # ---- d2
    def d2():
        perlu_data()
        page = pg('l4a')
        buka('l4a', tahap1_a())
        klik_dan_tunggu(page, '[data-form-segarkan] [data-tombol-segarkan]')
        pesan_ok = pesan(page)
        baris = DataUnitTahunan.objects.filter(unit=data['a'], tahun=n_data).first()
        judul_tampil = {}
        for kunci, judul in layanan_data.KELOMPOK_DATA:
            loc = page.locator(f'section[data-kelompok="{kunci}"] h3')
            judul_tampil[kunci] = (loc.count() == 1 and rapat(loc.first.inner_text()) == judul)
        kap = kapasitas_unit(data['a'], n_data)
        none_metrik = [k for k in ('bor', 'avlos', 'toi', 'bto') if kap[k]['nilai'] is None]
        berisi_metrik = [k for k in ('bor', 'avlos', 'toi', 'bto') if kap[k]['nilai'] is not None]
        sub, sub_ok = [], True
        for k in none_metrik:
            sel = f'tr[data-metrik="{k}"]'
            sel_none = sel + ' [data-tidak-tersedia]'
            sel_nilai = rapat(page.locator(sel + ' td').nth(1).inner_text())
            alasan = kap[k]['alasan']
            ok_k = (page.locator(sel_none).count() == 1 and sel_nilai.startswith('Tidak tersedia')
                    and (not alasan or alasan in sel_nilai) and not re.match(r'^0(\.0+)?\b', sel_nilai))
            sub.append(f'{k}: "{potong(sel_nilai, 80)}" ok={ok_k}')
            sub_ok &= ok_k
        for k in berisi_metrik:
            if page.locator(f'tr[data-metrik="{k}"] [data-tidak-tersedia]').count():
                sub_ok = False
                sub.append(f'{k}: bernilai tetapi tampil Tidak tersedia')
        if not none_metrik:
            sub.append('sub-periksa "Tidak tersedia" DILEWATI: tidak ada metrik bernilai None untuk unit A '
                       f'(TT={kap["tt"]}, data kapasitas lengkap)')
        d.screenshot(page, keluaran, 'd2_tahap1_disegarkan')
        ok = (f'Data tahun {n_data} berhasil disegarkan.' in pesan_ok and baris is not None
              and baris.disegarkan_at is not None and all(judul_tampil.values()) and sub_ok)
        return ok, (f'pesan="{pesan_ok}"; DataUnitTahunan(A,{n_data}) ada={baris is not None}, disegarkan_at terisi='
                    f'{bool(baris and baris.disegarkan_at)}; judul 5 kelompok tampil={judul_tampil}; '
                    f'metrik None (in-process)={none_metrik}; {"; ".join(sub)}')
    uji('d2 Kepala A menekan Segarkan: data tersimpan, 5 kelompok tampil, metrik None tampil "Tidak tersedia"',
        pg('l4a'), d2)

    # ---- d3
    def d3():
        perlu_data()
        page = pg('l4a')
        kunci = layanan_data.SKEMA_MANUAL[0]
        buka('l4a', tahap1_a())
        page.fill(f'#manual-{kunci}', TEKS_MANUAL)
        klik_dan_tunggu(page, '[data-form-manual] button[type="submit"]')
        pesan_ok = pesan(page)
        baris = DataUnitTahunan.objects.filter(unit=data['a'], tahun=n_data).first()
        di_db = (baris.manual or {}).get(kunci) if baris else None
        page.reload()
        page.wait_for_load_state('networkidle')
        di_layar = page.input_value(f'#manual-{kunci}')
        d.screenshot(page, keluaran, 'd3_data_manual')
        ok = 'Data manual berhasil disimpan.' in pesan_ok and di_db == TEKS_MANUAL and di_layar == TEKS_MANUAL
        return ok, (f'kunci={kunci}; pesan="{pesan_ok}"; nilai di DB sesuai={di_db == TEKS_MANUAL}; '
                    f'tampil setelah muat ulang={di_layar == TEKS_MANUAL}')
    uji('d3 Kepala A mengisi satu field data manual: pesan sukses, tersimpan di manual, tampil setelah muat ulang',
        pg('l4a'), d3)

    # ---- d4
    def d4():
        perlu_data()
        page = pg('l4a')
        buka('l4a', tahap1_a())
        form = page.locator('form[data-form-unggah="data_unit"]')
        jenis_awal = form.locator('select[name="jenis"]').input_value()
        opsi = form.locator('select[name="sumber_data"] option').evaluate_all('els => els.map(e => e.value)')
        harap_opsi = [''] + [str(i) for i in range(1, 12)]
        tampil = form.locator('select[name="sumber_data"]').is_visible()
        form.locator('select[name="jenis"]').select_option(value='DATA_SUMBER')
        form.locator('select[name="sumber_data"]').select_option(value='1')
        form.locator('input[name="berkas"]').set_input_files(
            {'name': 'uji-pmkp2-data-sumber.pdf', 'mimeType': 'application/pdf', 'buffer': PDF})
        with page.expect_navigation():
            form.locator('button[type="submit"]').click()
        page.wait_for_load_state('networkidle')
        pesan_ok = ringkasan_unggah(page)
        bukti = BuktiProker.objects.filter(data_unit__unit=data['a'], data_unit__tahun=n_data).first()
        if bukti is None:
            return False, f'bukti tidak terbuat; pesan="{pesan_ok}"'
        st['bukti_a'] = bukti.pk
        url_unduh = rute('proker_bukti_unduh', bukti.pk)
        tautan = page.locator(f'[data-tahap-data] [data-daftar-bukti] a[data-bukti-unduh="{bukti.pk}"]')
        href = tautan.first.get_attribute('href') if tautan.count() else None
        html = page.content()
        d.screenshot(page, keluaran, 'd4_bukti_data_unit')
        r_unduh = ambil('l4a', url_unduh)
        lokasi = r_unduh.headers.get('location')
        r_hilang = ambil('l4a', rute('proker_bukti_unduh', 99999999))
        ok = (jenis_awal == 'DATA_SUMBER' and tampil and opsi == harap_opsi and pesan_ok == '1 berkas berhasil diunggah.'
              and bukti.jenis == 'DATA_SUMBER' and bukti.sumber_data == '1' and tautan.count() == 1
              and href == url_unduh and bool(bukti.file_url) and bukti.file_url not in html
              and 300 <= r_unduh.status < 400 and lokasi == bukti.file_url and r_hilang.status == 404)
        return ok, (f'jenis bawaan={jenis_awal}; dropdown Sumber Data tampil={tampil}, opsi={opsi}; pesan="{pesan_ok}"; '
                    f'bukti jenis={bukti.jenis}, sumber_data={bukti.sumber_data}; tautan tercantum={tautan.count()}, '
                    f'href={href} (harap {url_unduh}); html memuat file_url={bukti.file_url in html}; GET unduh '
                    f'status={r_unduh.status}, Location sama dengan file_url={lokasi == bukti.file_url}; '
                    f'id tidak ada -> {r_hilang.status}')
    uji('d4 Kepala A mengunggah bukti data unit (DATA_SUMBER + Sumber Data): tercantum, tautan lewat rute unduh, '
        'file_url tidak dirender, unduh 3xx, id tidak ada 404', pg('l4a'), d4)

    # ---- m1
    def m1():
        perlu_data()
        page = pg('l4a')
        sebelum = MasalahUnit.objects.count()
        resp = buka('l4a', tahap5_a())
        sesudah = MasalahUnit.objects.count()
        segera = page.locator('[data-tahap-segera="5"]').count()
        di_layar = kunci_kandidat_di_layar(page)
        harap = [f"{k['jenis']}|{k['judul']}" for k in layanan_kandidat.kandidat_masalah(data['rk_a'])]
        jenis_layar = [k.split('|', 1)[0] for k in di_layar]
        page.evaluate("() => { document.querySelector('[data-rubrik-usg]').open = true; }")
        judul_kolom = [rapat(t) for t in page.locator('[data-rubrik-usg] thead th').all_inner_texts()]
        tabel_tampil = page.locator('[data-rubrik-usg] table').is_visible()
        d.screenshot(page, keluaran, 'm1_tahap5_kandidat')
        ok = (resp.status == 200 and segera == 0 and di_layar == harap and all(j in jenis_layar for j in KANDIDAT_JENIS)
              and tabel_tampil and [t.casefold() for t in judul_kolom] == ['nilai', 'urgency', 'seriousness', 'growth']
              and sebelum == sesudah)
        return ok, (f'status={resp.status}; kartu segera tahap 5={segera}; kandidat di layar={len(di_layar)} sama dengan '
                    f'kandidat_masalah in-process={di_layar == harap}; urutan jenis di layar={jenis_layar}; rubrik tampil='
                    f'{tabel_tampil}, kolom={judul_kolom}; MasalahUnit sebelum={sebelum}, sesudah GET={sesudah}')
    uji('m1 Kepala A membuka ?tahap=5: tanpa kartu segera, kandidat data berurutan, rubrik USG tampil, GET tanpa efek',
        pg('l4a'), m1)

    # ---- m2
    def m2():
        perlu_data()
        page = pg('l4a')
        n_awal = MasalahUnit.objects.filter(program=data['rk_a']).count()
        buka('l4a', tahap5_a())
        klik_dan_tunggu(page, '[data-zona="3"] button[name="aksi"][value="AJUKAN"]')
        teks = pesan(page)
        status = prog('rk_a').status
        d.screenshot(page, keluaran, 'm2_ajukan_tanpa_masalah')
        ok = n_awal == 0 and prioritas.PESAN_TANPA_MASALAH in teks and status == 'DRAF'
        return ok, f'masalah A sebelum={n_awal}; pesan="{teks}"; status={status}'
    uji('m2 Kepala A menekan Ajukan tanpa masalah: pesan penghalang tampil, status tetap DRAF', pg('l4a'), m2)

    # ---- m3
    def m3():
        perlu_data()
        page = pg('l4a')
        buka('l4a', tahap5_a())
        calon = [k for k in layanan_kandidat.kandidat_masalah(data['rk_a'])
                 if k['jenis'] == 'RISIKO_TINGGI' and JUDUL_RISIKO in k['judul']]
        if len(calon) != 1:
            raise RuntimeError(f'kandidat RISIKO_TINGGI uji tidak ditemukan in-process (jumlah {len(calon)})')
        kunci = f"{calon[0]['jenis']}|{calon[0]['judul']}"
        ditemukan = klik_jadikan(page, kunci)
        pesan_ok = pesan(page)
        baris = list(MasalahUnit.objects.filter(program=data['rk_a']))
        url = rute('proker_masalah_jadikan', data['rk_a'].pk)
        r_ulang = kirim('l4a', url, {'kunci': kunci})
        sesudah_ulang = MasalahUnit.objects.filter(program=data['rk_a']).count()
        r_palsu = kirim('l4a', url, {'kunci': 'X|tidak ada'})
        sesudah_palsu = MasalahUnit.objects.filter(program=data['rk_a']).count()
        buka('l4a', tahap5_a())
        pesan_palsu = pesan(page)
        d.screenshot(page, keluaran, 'm3_jadikan_masalah')
        if baris:
            st['m3'] = baris[0].pk
        ok = (ditemukan and 'Kandidat dijadikan masalah.' in pesan_ok and len(baris) == 1
              and baris[0].sumber_data == '2' and baris[0].judul == calon[0]['judul']
              and r_ulang.status < 400 and sesudah_ulang == 1
              and r_palsu.status < 400 and sesudah_palsu == 1 and 'Kandidat sudah tidak berlaku.' in pesan_palsu)
        return ok, (f'kandidat ditemukan di layar={ditemukan}; pesan="{pesan_ok}"; masalah terbuat={len(baris)}, '
                    f'sumber_data={baris[0].sumber_data if baris else None}; POST kunci sama -> {r_ulang.status}, jumlah='
                    f'{sesudah_ulang}; POST kunci palsu -> {r_palsu.status}, jumlah={sesudah_palsu}; pesan sesudahnya='
                    f'"{pesan_palsu}"')
    uji('m3 Kepala A menekan Jadikan masalah pada kandidat RISIKO_TINGGI: satu masalah (sumber 2), idempoten, '
        'kunci palsu ditolak dengan pesan', pg('l4a'), m3)

    # ---- m4
    def m4():
        perlu_data()
        page = pg('l4a')
        m3_pk = st.get('m3')
        if m3_pk is None:
            raise RuntimeError('prasyarat m3 belum ada (butir sebelumnya gagal)')
        pesan_tambah = []
        for judul, u, s, g, dampak, prob in ((JUDUL_M14, 5, 5, 4, 4, 3), (JUDUL_M9, 3, 3, 3, 2, 2)):
            buka('l4a', tahap5_a())
            form = page.locator('form[data-form-masalah]')
            isi_form(form, {'judul': judul, 'uraian': 'Uraian uji pmkp2', 'u': u, 's': s, 'g': g,
                            'dampak': dampak, 'probabilitas': prob})
            with page.expect_navigation():
                form.locator('button[type="submit"]').click()
            page.wait_for_load_state('networkidle')
            pesan_tambah.append(pesan(page))
        m14 = MasalahUnit.objects.filter(program=data['rk_a'], judul=JUDUL_M14).first()
        m9 = MasalahUnit.objects.filter(program=data['rk_a'], judul=JUDUL_M9).first()
        if m14 is None or m9 is None:
            return False, f'masalah tidak terbuat; pesan={pesan_tambah}'
        st['m14'], st['m9'] = m14.pk, m9.pk
        baris = page.locator('[data-tabel-prioritas] tbody tr')
        urut_usg = [int(x) for x in baris.evaluate_all('els => els.map(e => e.getAttribute("data-usg"))')]
        urut_pk = [int(x) for x in baris.evaluate_all('els => els.map(e => e.getAttribute("data-prioritas"))')]
        angka = [rapat(t) for t in page.locator('[data-tabel-prioritas] [data-angka-usg]').all_inner_texts()]
        judul_tabel = rapat(page.locator('[data-tahap-prioritas] h3').first.inner_text())
        rasio, di_samping = {}, True
        for pk, usg in ((m14.pk, 14), (m9.pk, 9), (m3_pk, 3)):
            batang = kotak(page, f'[data-prioritas="{pk}"] [data-bar-usg]')
            isi_ = kotak(page, f'[data-prioritas="{pk}"] [data-bar-usg] .progress-bar')
            nilai = kotak(page, f'[data-prioritas="{pk}"] [data-angka-usg]')
            rasio[usg] = round(isi_['w'] / batang['w'], 3) if batang['w'] else None
            di_samping &= nilai['l'] >= batang['r'] - 1 and nilai['t'] < batang['b'] and nilai['b'] > batang['t']
        rasio_ok = all(v is not None and abs(v - u / 15) <= 0.03 for u, v in rasio.items())
        d.screenshot(page, keluaran, 'm4_prioritas')
        sebelum = snap_masalah(data['rk_a'])
        r_enam = kirim('l4a', rute('proker_masalah_tambah', data['rk_a'].pk), isian_masalah(u=6))
        r_ubah_enam = kirim('l4a', rute('proker_masalah_ubah', data['rk_a'].pk, m14.pk),
                            isian_masalah(judul=JUDUL_M14, u=6))
        sesudah = snap_masalah(data['rk_a'])
        ok = (all('Masalah berhasil ditambahkan.' in p for p in pesan_tambah) and judul_tabel == 'Masalah Prioritas'
              and urut_usg == [14, 9, 3] and urut_pk == [m14.pk, m9.pk, m3_pk] and angka == ['14', '9', '3']
              and rasio_ok and di_samping and r_enam.status < 500 and r_ubah_enam.status < 500 and sebelum == sesudah)
        return ok, (f'pesan tambah={pesan_tambah}; judul tabel="{judul_tabel}"; urutan USG={urut_usg} (harap [14, 9, 3]); '
                    f'urutan pk sesuai={urut_pk == [m14.pk, m9.pk, m3_pk]}; angka di samping batang={angka}, posisi '
                    f'di samping={di_samping}; lebar batang/wadah={rasio} (harap skor/15 +- 0,03); POST U=6 tambah -> '
                    f'{r_enam.status}, ubah -> {r_ubah_enam.status}; baris masalah tidak berubah={sebelum == sesudah}')
    uji('m4 Kepala A menambah dua masalah (14 dan 9): tabel Masalah Prioritas terurut, angka dan lebar batang sesuai, '
        'U=6 ditolak tanpa 500', pg('l4a'), m4)

    # ---- m5
    def m5():
        perlu_data()
        page = pg('l4a')
        pk = st.get('m14')
        if pk is None:
            raise RuntimeError('prasyarat m4 belum ada (butir sebelumnya gagal)')
        n_risiko = RisikoUnit.objects.count()
        buka('l4a', tahap5_a())
        buka_detail(page, pk)
        with page.expect_navigation() as nav:
            page.click(f'[data-masalah="{pk}"] [data-tombol-analisis="RCA"]')
        page.wait_for_load_state('networkidle')
        status_tujuan = nav.value.status
        url_tujuan = page.url
        pesan_rca = pesan(page)
        d.screenshot(page, keluaran, 'm5_tujuan_rca')
        masalah = MasalahUnit.objects.get(pk=pk)
        risiko_id, metode_rca = masalah.risiko_id, masalah.metode_analisis
        n_setelah_rca = RisikoUnit.objects.count()
        harap_jalur = rute('risiko_detail', risiko_id) if risiko_id else None
        tujuan_ok = (harap_jalur is not None and urlsplit(url_tujuan).path == harap_jalur
                     and status_tujuan == 200)
        buka('l4a', tahap5_a())
        buka_detail(page, pk)
        klik_dan_tunggu(page, f'[data-masalah="{pk}"] [data-tombol-analisis="FMEA"]')
        masalah.refresh_from_db()
        n_setelah_fmea = RisikoUnit.objects.count()
        buka('l4a', tahap5_a())
        tautan = page.locator(f'[data-risk-row="{pk}"] [data-tautan-risiko]')
        href = tautan.first.get_attribute('href') if tautan.count() else None
        ok = (risiko_id is not None and metode_rca == 'RCA'
              and masalah.risiko_id == risiko_id and n_setelah_rca == n_risiko + 1 and n_setelah_fmea == n_setelah_rca
              and tujuan_ok and href == rute('risiko_detail', risiko_id))
        return ok, (f'risiko terisi={risiko_id is not None}; metode_analisis setelah RCA='
                    f'{metode_rca}, setelah FMEA={masalah.metode_analisis}; RisikoUnit sebelum='
                    f'{n_risiko}, setelah RCA={n_setelah_rca}, setelah FMEA={n_setelah_fmea}; halaman tujuan RCA: '
                    f'url={url_tujuan} status={status_tujuan} (harap {harap_jalur}); tautan '
                    f'risiko di risk register={href}; pesan di tujuan="{potong(pesan_rca, 100)}"')
    uji('m5 Kepala A menekan RCA pada masalah skor 14: risiko tertaut, metode RCA, tujuan layar detail risiko; FMEA tidak '
        'membuat RisikoUnit kedua', pg('l4a'), m5)

    # ---- m6
    def m6():
        perlu_data()
        page = pg('l4a')
        pk = st.get('m14')
        if pk is None:
            raise RuntimeError('prasyarat m4 belum ada (butir sebelumnya gagal)')
        buka('l4a', tahap5_a())
        buka_detail(page, pk)
        form = page.locator(f'[data-masalah="{pk}"] form[data-form-unggah="masalah"]')
        form.locator('select[name="jenis"]').select_option(value='LAINNYA')
        form.locator('input[name="berkas"]').set_input_files(
            {'name': 'uji-pmkp2-bukti-masalah.pdf', 'mimeType': 'application/pdf', 'buffer': PDF})
        with page.expect_navigation():
            form.locator('button[type="submit"]').click()
        page.wait_for_load_state('networkidle')
        pesan_ok = ringkasan_unggah(page)
        bukti = BuktiProker.objects.filter(masalah_id=pk).first()
        tautan = page.locator(f'[data-masalah="{pk}"] a[data-bukti-unduh]')
        href = tautan.first.get_attribute('href') if tautan.count() else None
        d.screenshot(page, keluaran, 'm6_bukti_masalah')
        ok = (pesan_ok == '1 berkas berhasil diunggah.' and bukti is not None and tautan.count() == 1
              and href == rute('proker_bukti_unduh', bukti.pk))
        return ok, (f'pesan="{pesan_ok}"; bukti milik masalah terbuat={bukti is not None}; tercantum di Tahap 5='
                    f'{tautan.count()}; href={href}')
    uji('m6 Kepala A mengunggah bukti milik masalah skor 14: tercantum di Tahap 5', pg('l4a'), m6)

    # ---- v1 (sebelum m7: formulir masih tampil pada layar DRAF)
    def v1():
        perlu_data()
        page = pg('l4a')
        hasil, semua_ok = [], True
        for lebar in (1366, 768):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            for tahap in (1, 5):
                buka('l4a', url_layar(data['rk_a'].pk, tahap=tahap))
                sw, iw = page.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
                ok = sw <= iw
                d.screenshot(page, keluaran, f'v1_tahap{tahap}_{lebar}')
                semua_ok &= ok
                hasil.append(f'tahap{tahap}@{lebar}: {"ok" if ok else "GAGAL"} (scrollWidth={sw} innerWidth={iw})')
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return semua_ok, ' | '.join(hasil)
    uji('v1 Lebar 1366 dan 768 px untuk ?tahap=1 dan ?tahap=5 RK-UNIT A: tanpa geser horizontal', pg('l4a'), v1)

    # ---- r1 (RF-1; sebelum m7 agar 403 berasal dari akses, bukan dari kunci status)
    def r1():
        perlu_data()
        if 'm14' not in st or 'bukti_a' not in st:
            raise RuntimeError('prasyarat m4/d4 belum ada (butir sebelumnya gagal)')
        pka = data['rk_a'].pk
        buka('l4b', URL_DAFTAR)  # memastikan cookie CSRF milik kepala B
        sebelum = snap_a()
        hasil = {
            'GET tahap=1': ambil('l4b', url_layar(pka, tahap=1)),
            'GET tahap=5': ambil('l4b', url_layar(pka, tahap=5)),
            'POST segarkan': kirim('l4b', rute('proker_data_segarkan', pka), {}),
            'POST manual': kirim('l4b', rute('proker_data_manual', pka),
                                 {layanan_data.SKEMA_MANUAL[0]: 'dibajak'}),
            'POST tambah': kirim('l4b', rute('proker_masalah_tambah', pka), isian_masalah()),
            'POST ubah': kirim('l4b', rute('proker_masalah_ubah', pka, st['m14']), isian_masalah(judul='dibajak')),
            'POST jadikan': kirim('l4b', rute('proker_masalah_jadikan', pka), {'kunci': data['kandidat_awal'][0]}),
            'POST analisis': kirim('l4b', rute('proker_masalah_analisis', pka, st['m14']), {'metode': 'FMEA'}),
            'POST unggah': kirim_berkas('l4b', rute('proker_bukti_unggah', pka),
                                        {'pemilik': 'data_unit', 'jenis': 'LAINNYA'}),
            'GET unduh': ambil('l4b', rute('proker_bukti_unduh', st['bukti_a'])),
        }
        sesudah = snap_a()
        status = {k: v.status for k, v in hasil.items()}
        ok = all(s == 403 for s in status.values()) and sebelum == sesudah
        return ok, f'status={status}; data A tidak berubah (MasalahUnit, BuktiProker, RisikoUnit, manual)={sebelum == sesudah}'
    uji('r1 RF-1 Kepala B terhadap program A: GET tahap 1/5, semua POST Fase 2, dan unduh bukti A semuanya 403; data tetap',
        pg('l4b'), r1)

    # ---- r2 (sebelum m7: program A masih DRAF, sehingga 404 dicapai setelah pemeriksaan akses)
    def r2():
        perlu_data()
        pka, mid_b = data['rk_a'].pk, data['masalah_b'].pk
        sebelum = snap_a()
        r_ubah = kirim('l4a', rute('proker_masalah_ubah', pka, mid_b), isian_masalah(judul='dibajak'))
        r_analisis = kirim('l4a', rute('proker_masalah_analisis', pka, mid_b), {'metode': 'RCA'})
        sesudah = snap_a()
        b_utuh = MasalahUnit.objects.get(pk=mid_b)
        ok = (r_ubah.status == 404 and r_analisis.status == 404 and sebelum == sesudah
              and b_utuh.judul == JUDUL_MASALAH_B and b_utuh.risiko_id is None)
        return ok, (f'ubah masalah B pada URL program A -> {r_ubah.status}; analisis -> {r_analisis.status}; '
                    f'data A dan masalah B tidak berubah={sebelum == sesudah and b_utuh.judul == JUDUL_MASALAH_B}')
    uji('r2 Kepala A memanggil ubah masalah dengan id milik program B pada URL program A: 404', pg('l4a'), r2)

    # ---- r3
    def r3():
        perlu_data()
        pka = data['rk_a'].pk
        mid = st.get('m14') or data['masalah_b'].pk
        bukti = st.get('bukti_a') or data['bukti_b'].pk
        get_ke_post = {
            'segarkan': rute('proker_data_segarkan', pka), 'manual': rute('proker_data_manual', pka),
            'tambah': rute('proker_masalah_tambah', pka), 'jadikan': rute('proker_masalah_jadikan', pka),
            'ubah': rute('proker_masalah_ubah', pka, mid), 'analisis': rute('proker_masalah_analisis', pka, mid),
            'unggah': rute('proker_bukti_unggah', pka),
        }
        status = {k: ambil('l4a', u).status for k, u in get_ke_post.items()}
        post_ke_get = kirim('l4a', rute('proker_bukti_unduh', bukti), {}).status
        ok = all(s == 405 for s in status.values()) and post_ke_get == 405
        return ok, f'GET pada rute khusus-POST={status}; POST pada rute unduh (khusus-GET)={post_ke_get}'
    uji('r3 GET pada rute khusus-POST menghasilkan 405 (dan POST pada rute unduh juga 405)', pg('l4a'), r3)

    # ---- m7
    def m7():
        perlu_data()
        page = pg('l4a')
        pka = data['rk_a'].pk
        buka('l4a', tahap5_a())
        klik_dan_tunggu(page, '[data-zona="3"] button[name="aksi"][value="AJUKAN"]')
        pesan_ok = pesan(page)
        status = prog('rk_a').status
        n_masalah = MasalahUnit.objects.filter(program=data['rk_a']).count()
        buka('l4a', tahap5_a())
        form_tambah = page.locator('form[data-form-masalah]').count()
        d.screenshot(page, keluaran, 'm7_diajukan')
        r_tambah = kirim('l4a', rute('proker_masalah_tambah', pka), isian_masalah(judul='Setelah diajukan'))
        n_setelah = MasalahUnit.objects.filter(program=data['rk_a']).count()
        kunci = layanan_data.SKEMA_MANUAL[0]
        r_manual = kirim('l4a', rute('proker_data_manual', pka), {kunci: TEKS_MANUAL_LAGI})
        manual = (DataUnitTahunan.objects.get(unit=data['a'], tahun=n_data).manual or {}).get(kunci)
        ok = ('Aksi Ajukan program berhasil dijalankan.' in pesan_ok and status == 'DIAJUKAN' and form_tambah == 0
              and r_tambah.status == 403 and n_setelah == n_masalah
              and r_manual.status < 400 and manual == TEKS_MANUAL_LAGI)
        return ok, (f'pesan="{pesan_ok}"; status={status}; formulir tambah masalah tampil={form_tambah}; POST tambah '
                    f'masalah sesudah diajukan -> {r_tambah.status} (jumlah {n_masalah} -> {n_setelah}); POST data '
                    f'manual -> {r_manual.status}, tersimpan={manual == TEKS_MANUAL_LAGI}')
    uji('m7 Kepala A menekan Ajukan: DIAJUKAN; POST tambah masalah 403; POST data manual tetap diterima',
        pg('l4a'), m7)

    # ---- m8
    def m8():
        perlu_data()
        page = pg('l3')
        resp = buka('l3', url_layar(data['prg'].pk, tahap=5))
        judul_tabel = rapat(page.locator('[data-tahap-prioritas] h3').first.inner_text())
        kepala = [rapat(t) for t in page.locator('[data-tabel-prioritas] thead th').all_inner_texts()]
        kepala_cf = [t.casefold() for t in kepala]  # CSS mengubah huruf kepala tabel menjadi kapital
        kolom_asal = kepala_cf.index('program asal') if 'program asal' in kepala_cf else -1
        nomor_a = data['rk_a'].nomor
        pk_a = set(MasalahUnit.objects.filter(program=data['rk_a']).values_list('pk', flat=True))
        ditemukan = []
        for tr in page.locator('[data-tabel-prioritas] tbody tr').all():
            pk = int(tr.get_attribute('data-prioritas'))
            if pk in pk_a and kolom_asal >= 0:
                ditemukan.append(nomor_a in rapat(tr.locator('td').nth(kolom_asal).inner_text()))
        d.screenshot(page, keluaran, 'm8_rollup_l3')
        ok = (resp.status == 200 and judul_tabel == 'Masalah Prioritas' and kolom_asal >= 0
              and len(ditemukan) == len(pk_a) and all(ditemukan))
        return ok, (f'status={resp.status}; judul="{judul_tabel}"; kolom tabel={kepala}; masalah A di rollup='
                    f'{len(ditemukan)}/{len(pk_a)}, kolom Program asal memuat {nomor_a}={all(ditemukan) if ditemukan else False}')
    uji('m8 Kepala L3 membuka ?tahap=5 PRG-INST: Masalah Prioritas memuat masalah A dengan Program asal = nomor RK-UNIT A',
        pg('l3'), m8)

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
    sys.exit(d.jalankan('Uji peramban penutupan Fase 2 PMKP (data unit, masalah, prioritas)', isi))
