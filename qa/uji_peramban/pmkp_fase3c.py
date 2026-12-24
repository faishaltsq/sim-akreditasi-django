"""Uji peramban penutupan Fase 3C Program Kerja: unggah banyak berkas dan ringkasannya, jalur unggah langsung
(tiruan), dokumen unit, regulasi acuan, kode EP, tabel masalah-indikator, Tahap 6, data manual, dasbor kapasitas,
judul dan label layar, serta akses unit lain.

Data awal dibuat lewat ORM dan ``petakan_jenjang_proker``; langkah pengguna lewat peramban dengan peran nyata
(tanpa superuser). Tiket, PUT, dan selesai pada butir 2 ditiru ``page.route``: tidak ada penyimpanan atau layanan
luar yang dihubungi selain CDN yang memang dipakai halaman. Sandi acak hanya hidup di memori.

Butir: s1, 1-11 (urutan brief), f1 (isian belum disimpan), f3 (berkas kecil lewat rute biasa), f8 (Tahap 1 dan
baris dokumen), v (tata letak 1366, 992, 991, 768, 390 px), 12 (galat konsol, 5xx, host luar).
Aksi dijalankan pada 1366 px, kecuali butir 3 dan 7 pada 768 px; butir v memeriksa semua layar di lima lebar.
"""
import datetime as dt
import io
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji, rapat

PREFIKS = 'uji.pmkp3c.'
LEBAR_UTAMA, LEBAR_SEMPIT, LEBAR_PONSEL = 1366, 768, 390
LEBAR_DUA_LAJUR, LEBAR_SATU_LAJUR = 992, 991  # batas Zona 2 dua lajur
BELUM_DISIMPAN = 'Ada isian yang belum disimpan; muat ulang akan membuangnya.'

# Kontrol yang keluar dari kartu atau kolomnya, dan lebar isian berkas serta cari (tabel bergulir dilewati).
JS_TATA_LETAK = '''() => {
    const luar = [], sempit = [];
    const zona = document.querySelector('.pmkp-zona2');
    if (!zona) { return {luar, sempit, rasio: null}; }
    for (const el of zona.querySelectorAll('input:not([type=hidden]), select, textarea, button')) {
        const r = el.getBoundingClientRect();
        if (!r.width || el.closest('.table-responsive')) { continue; }
        const nama = el.tagName + '[' + (el.name || el.textContent.trim()) + ']';
        for (const wadah of [el.closest('.card, .pmkp-panel-warisan'), el.closest('[class*="col-"]')]) {
            if (!wadah) { continue; }
            const w = wadah.getBoundingClientRect();
            if (r.left < w.left - 1 || r.right > w.right + 1) { luar.push(nama); break; }
        }
        if ((el.type === 'file' && r.width < 145) || (el.type === 'search' && r.width < 145)) {
            sempit.push(nama + '=' + Math.round(r.width));
        }
    }
    const a = document.querySelector('[data-zona="2a"]').getBoundingClientRect();
    return {luar, sempit, rasio: a.width / zona.getBoundingClientRect().width};
}'''
TINGGI = 900
PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'
DOCX = b'PK\x03\x04' + b'uji pmkp3c ' * 40
GUDANG = 'https://uji.supabase.co/storage/v1/object/upload/sign/uji/'
TIPE_TIKET = 'application/x-uji-tiket'
HOST_BOLEH = {'127.0.0.1', 'cdn.jsdelivr.net', 'fonts.googleapis.com', 'fonts.gstatic.com'}
RINGKASAN = '[data-ringkasan-unggah]'


def berkas(nama, isi=PDF):
    tipe = 'application/pdf' if nama.endswith('.pdf') else 'application/octet-stream'
    return {'name': nama, 'mimeType': tipe, 'buffer': isi}


# --------------------------------------------------------------------------- data
def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.db.models import Count
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import Framework, StandardItem, UnitKerja
    from akreditasi.proker_models import MasalahUnit, PenugasanPMKP, ProgramIndikator, TargetIndikator
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
    from pasien.models import Bed, DischargeRecord, KunjunganPasien, Pasien, Ruangan

    keluar = io.StringIO()
    call_command('petakan_jenjang_proker', stdout=keluar)

    aktif = UnitKerja.objects.filter(is_active=True).select_related('induk_proker')
    irin = aktif.get(code='IRIN')
    anak = list(aktif.filter(jenjang_proker=4, induk_proker=irin).order_by('code'))
    a, b, tugas = anak[0], anak[1], anak[2]
    rumah = aktif.filter(jenjang_proker=4).exclude(induk_proker=irin).exclude(induk_proker=None).order_by(
        'code').first()
    l2 = irin.induk_proker
    l1 = l2.induk_proker

    def akun(nama, role, unit):
        user = User.objects.create_user(PREFIKS + nama, password=sandi)
        UserProfile.objects.update_or_create(
            user=user, defaults={'role': role, 'unit_kerja': unit, 'full_name': f'Akun Uji {nama}'})
        return user

    u = {'l1': akun('l1', 'KEPALA_UNIT', l1), 'l3': akun('l3', 'KEPALA_UNIT', irin),
         'a': akun('a', 'KEPALA_UNIT', a), 'b': akun('b', 'KEPALA_UNIT', b),
         'pj': akun('pj', 'STAF_NAKES', rumah)}
    PenugasanPMKP.objects.create(user=u['pj'], unit=tugas, peran='PJ_PMKP_UNIT')

    tahun = timezone.localdate().year
    prg_rs = buat_program(l1, tahun, u['l1'])
    prg = buat_program(irin, tahun, u['l3'])
    rk_a = buat_program(a, tahun, u['a'])
    rk_tugas = buat_program(tugas, tahun + 1, u['pj'])

    # Katalog EP aktif hasil migrasi; dua kode yang hanya cocok dengan satu elemen.
    ep = list(StandardItem.objects.filter(category__framework=Framework.active())
              .values('code').annotate(n=Count('pk')).filter(n=1).order_by('code')[:2])
    kode_ep = [e['code'] for e in ep]

    # Sebelas masalah RK-UNIT A dengan skor USG berbeda-beda bila mungkin; yang terakhir peringkat ke-11.
    skor = [(5, 5, 5), (5, 5, 4), (5, 4, 4), (4, 4, 4), (4, 4, 3), (4, 3, 3), (3, 3, 3), (3, 3, 2),
            (3, 2, 2), (2, 2, 2), (1, 1, 1)]
    masalah = []
    for i, (nu, ns, ng) in reversed(list(enumerate(skor, 1))):  # dibuat terbalik: urutan bukan urutan simpan
        masalah.append(MasalahUnit.objects.create(
            program=rk_a, judul=f'Masalah uji 3C peringkat {i:02d}', data_pendukung=f'Data pendukung {i:02d}',
            u=nu, s=ns, g=ng))
    masalah.reverse()

    def indikator(kode, jenis, m=None, status='USULAN', target=None, unit=a, program=rk_a):
        ind = IndikatorMutu.objects.create(
            nama_indikator=f'Indikator uji 3C {kode}', kode_indikator=f'UJI3C-{kode}', unit=unit, jenis=jenis,
            dimensi_mutu='AMAN', numerator='Jumlah patuh', denominator='Jumlah pasien', target_nilai=90,
            arah_target='MIN')
        pi = ProgramIndikator.objects.create(
            program=program, indikator=ind, masalah=m, status_penetapan=status)
        if target is not None:
            TargetIndikator.objects.create(indikator=ind, tahun=program.tahun, triwulan=0, nilai=target)
        return pi

    pis = [indikator('A', 'IMU', masalah[0], 'DISETUJUI', target=95),
           indikator('B', 'IMU', masalah[1]),  # tanpa TargetIndikator: target_nilai 90
           indikator('C', 'INM', masalah[2], target=85),
           indikator('D', 'IMRS'),
           indikator('E', 'IMU', masalah[3], 'DITOLAK', target=70)]
    CatatanIndikator.objects.create(
        indikator=pis[0].indikator, bulan=3, tahun=tahun - 1, nilai_numerator=99, nilai_denominator=100)
    indikator('PJ', 'IMU', unit=tugas, program=rk_tugas)

    # Kapasitas: unit A punya empat tempat tidur dan dua pasien pulang; unit B tanpa tempat tidur.
    ruang = Ruangan.objects.create(kode='U3C-A', nama='Ruang uji 3C', kelas='1', jenis='RANAP', unit_kerja=a)
    bed = [Bed.objects.create(ruangan=ruang, kode_bed=f'U{i}') for i in range(4)]
    pasien = Pasien.objects.create(
        no_rm='U3C-001', nik='', nama_lengkap='Pasien Uji Tiga C', tanggal_lahir=dt.date(1980, 1, 1),
        jenis_kelamin='L', alamat='Alamat uji', no_hp='080000000000', no_bpjs='0000000000000')
    hari_ini = timezone.localdate()
    masuk = dt.date(tahun, 1, 1)
    pulang = min(hari_ini, dt.date(tahun, 1, 5))
    for i in range(2):
        waktu_masuk = timezone.make_aware(dt.datetime.combine(masuk, dt.time(0, 0)))
        waktu_pulang = timezone.make_aware(dt.datetime.combine(pulang, dt.time(0, 0)))
        kunjungan = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=f'U3C-KJ-{i}', jenis_kunjungan='RANAP', status='PULANG',
            tanggal_masuk=waktu_masuk, tanggal_keluar=waktu_pulang, bed=bed[i])
        DischargeRecord.objects.create(
            kunjungan=kunjungan, tanggal_discharge=waktu_pulang, kondisi_pulang='SEMBUH', resume_medis='uji')

    return {'ringkasan': keluar.getvalue(), 'tahun': tahun, 'a': a, 'b': b, 'tugas': tugas, 'rumah': rumah,
            'irin': irin, 'l1': l1, 'u': u, 'prg_rs': prg_rs, 'prg': prg, 'rk_a': rk_a, 'rk_tugas': rk_tugas,
            'kode_ep': kode_ep, 'masalah': masalah, 'pis': pis}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.conf import settings
    from django.template.defaultfilters import filesizeformat, floatformat
    from django.urls import reverse
    from django.utils import translation

    from akreditasi.models import EvidenceFile
    from akreditasi.proker_models import (
        BuktiProker, CapaianTahunanManual, DataUnitTahunan, MasalahUnit, PersetujuanProker, ProgramKerja,
    )

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    tahun = data['tahun']
    rk_a, prg = data['rk_a'], data['prg']

    konteks, pengumpul, waktu_login, terakhir = {}, {}, [], []
    galat_5xx, host_luar, judul_layar, layar_diperiksa = [], [], {}, []

    def rute(nama, *args):
        return reverse('akreditasi:' + nama, args=args)

    def layar(program, **params):
        url = rute('proker_program_layar', program.pk)
        return url + ('?' + '&'.join(f'{k}={v}' for k, v in params.items()) if params else '')

    def pantau(peran, page):
        pengumpul.setdefault(peran, []).append(d.PengumpulGalat(page))
        page.on('response', lambda r: galat_5xx.append(f'[{peran}] {r.status} {r.url}')
                if r.status >= 500 else None)
        page.on('request', lambda r: host_luar.append(r.url)
                if urlsplit(r.url).scheme in ('http', 'https')
                and urlsplit(r.url).hostname not in HOST_BOLEH and not r.url.startswith(GUDANG) else None)

    def pg(peran):
        """Halaman milik akun; login sekali saja lalu dipakai ulang."""
        if peran not in konteks:
            # Login dibatasi 8 request per menit per IP (GET+POST): paling banyak 3 login per 62 detik.
            if len(waktu_login) >= 3:
                time.sleep(max(0, 62 - (time.monotonic() - waktu_login[-3])))
            waktu_login.append(time.monotonic())
            ctx = browser.new_context(viewport={'width': LEBAR_UTAMA, 'height': TINGGI})
            ctx.set_default_timeout(15000)
            page = ctx.new_page()
            pantau(peran, page)
            if '/accounts/login' in d.login(page, PREFIKS + peran, sandi, base):
                raise RuntimeError(f'login {peran} gagal; url akhir {page.url}')
            konteks[peran] = page
        terakhir[:] = [konteks[peran]]
        return konteks[peran]

    def buka(page, url):
        resp = page.goto(base + url)
        page.wait_for_load_state('load')
        if url.startswith('/proker/') and resp.status == 200:
            judul_layar[urlsplit(url).path] = (rapat(page.inner_text('h1.page-title')), page.title())
        return resp

    def foto(page, nama):
        d.screenshot(page, keluaran, nama)

    def kirim(page, tombol):
        with page.expect_navigation():
            page.locator(tombol).click()
        page.wait_for_load_state('load')

    def pesan(page):
        return rapat(' '.join(page.locator('main .alert[role="alert"]').all_inner_texts()))

    def ringkasan(page):
        """Teks ringkasan unggah sesudah muat ulang (ditunggu, karena disisipkan oleh skrip)."""
        page.wait_for_function(
            "s => { const e = document.querySelector(s); return e && e.textContent; }", arg=RINGKASAN,
            timeout=5000)
        kotak = page.locator(RINGKASAN)
        if kotak.count() != 1 or kotak.get_attribute('role') != 'status' \
                or 'alert-success' not in kotak.get_attribute('class'):
            raise RuntimeError(f'elemen ringkasan tidak sesuai: {kotak.count()}')
        return rapat(kotak.inner_text())

    def minta(peran, url, form=None):
        """Permintaan dengan sesi akun tanpa membuka halaman (403 tidak mengotori konsol)."""
        ctx = pg(peran).context
        if form is None:
            resp = ctx.request.get(base + url, max_redirects=0)
        else:
            token = next(c['value'] for c in ctx.cookies() if c['name'] == 'csrftoken')
            resp = ctx.request.post(base + url, form=form, max_redirects=0,
                                    headers={'X-CSRFToken': token, 'Referer': base + '/'})
        if resp.status >= 500:
            galat_5xx.append(f'[{peran}] {resp.status} {resp.url}')
        return resp

    def buang_galat(peran, pola, jumlah):
        """Keluarkan galat konsol yang memang disengaja; jumlahnya harus tepat."""
        terbuang = 0
        for kumpulan in pengumpul[peran]:
            sisa = [g for g in kumpulan.galat if pola not in g]
            terbuang += len(kumpulan.galat) - len(sisa)
            kumpulan.galat = sisa
        if terbuang != jumlah:
            raise RuntimeError(f'galat konsol disengaja "{pola}": {terbuang}, harap {jumlah}')

    def butir(nama, fungsi):
        uji(nama, None, fungsi_berbukti(nama, fungsi))

    def fungsi_berbukti(nama, fungsi):
        def jalan():
            try:
                ok, obs = fungsi()
            except Exception as exc:  # noqa: BLE001
                baris = str(exc).strip().splitlines()
                ok, obs = False, f'Pengecualian {type(exc).__name__}: {baris[0] if baris else ""}'
            if not ok and terakhir:
                berkas_foto = 'gagal_' + nama.split()[0]
                foto(terakhir[0], berkas_foto)
                obs += f'; url={terakhir[0].url} [screenshot {berkas_foto}.png]'
            return ok, obs
        return jalan

    def ukuran(byte):
        with translation.override(settings.LANGUAGE_CODE):
            return rapat(filesizeformat(byte))

    def angka(nilai):
        with translation.override(settings.LANGUAGE_CODE):
            return str(floatformat(nilai, '-2'))

    FORM_DATA = 'form[data-form-unggah="data_unit"]'

    def unggah_data(page, daftar):
        page.locator(f'{FORM_DATA} select[name="jenis"]').select_option('LAINNYA')
        page.locator(f'{FORM_DATA} input[type="file"]').set_input_files(daftar)
        page.locator(f'{FORM_DATA} button[type="submit"]').click()

    def status_baris(page):
        return [rapat(t) for t in page.locator(f'{FORM_DATA} [data-status-unggah] li').all_inner_texts()]

    # ------------------------------------------------------------------ s1
    def s1():
        ok = 'Pemetaan diterapkan' in data['ringkasan'] and len(data['kode_ep']) == 2
        return ok, (f'A={data["a"].code}, B={data["b"].code}, unit tugas={data["tugas"].code}, unit profil PJ='
                    f'{data["rumah"].code}; program {prg.nomor}, {rk_a.nomor}, {data["rk_tugas"].nomor}; '
                    f'kode EP={data["kode_ep"]}')
    butir('s1 data awal: jalur unit, program, katalog EP aktif', s1)

    # ------------------------------------------------------------------ 1
    def b1():
        page = pg('a')
        buka(page, layar(rk_a, tahap=1))
        dua = {'uji3c-satu.pdf': PDF, 'uji3c-tiga.docx': DOCX}
        unggah_data(page, [berkas('uji3c-satu.pdf'), berkas('uji3c-dua.exe'), berkas('uji3c-tiga.docx', DOCX)])
        page.wait_for_selector(f'{FORM_DATA} [data-muat-ulang] button')
        status = status_baris(page)
        ok_status = (len(status) == 3 and status[0] == 'uji3c-satu.pdf: Selesai'
                     and status[1].startswith('uji3c-dua.exe: Gagal: Tipe berkas tidak diizinkan.')
                     and status[2] == 'uji3c-tiga.docx: Selesai')
        foto(page, 'b1_satu_ditolak_1366')
        buang_galat('a', 'status of 400', 1)
        with page.expect_navigation():
            page.click(f'{FORM_DATA} [data-muat-ulang] button')
        teks = ringkasan(page)
        di_dekat = page.locator(f'{RINGKASAN} + {FORM_DATA}').count()
        tercantum = [rapat(t) for t in page.locator('[data-tahap-data] [data-daftar-bukti] li').all_inner_texts()]
        ok_daftar = len(tercantum) == 2 and all(
            any(nama in baris and ukuran(len(isi_)) in baris for baris in tercantum) for nama, isi_ in dua.items())
        foto(page, 'b1_ringkasan_1366')
        page.reload()
        page.wait_for_load_state('networkidle')
        sekali = page.locator(RINGKASAN).count()

        # sessionStorage diblokir: unggah dan muat ulang tetap jalan, tanpa ringkasan.
        blokir = page.context.new_page()
        pantau('a', blokir)
        blokir.add_init_script("Object.defineProperty(window, 'sessionStorage',"
                               " {get() { throw new DOMException('diblokir', 'SecurityError'); }});")
        buka(blokir, layar(rk_a, tahap=1))
        with blokir.expect_navigation():
            unggah_data(blokir, [berkas('uji3c-blokir.pdf')])
        blokir.wait_for_load_state('networkidle')
        tanpa_simpan = (blokir.locator(RINGKASAN).count() == 0
                        and blokir.locator('a[data-bukti-unduh]:text-is("uji3c-blokir.pdf")').count() == 1)
        blokir.close()

        # Tanpa JavaScript: pesan Django seperti semula.
        polos = browser.new_context(java_script_enabled=False, storage_state=page.context.storage_state())
        hal = polos.new_page()
        pantau('a', hal)
        hal.goto(base + layar(rk_a, tahap=1))
        hal.locator(f'{FORM_DATA} select[name="jenis"]').select_option('LAINNYA')
        hal.locator(f'{FORM_DATA} input[type="file"]').set_input_files([berkas('uji3c-polos.pdf')])
        with hal.expect_navigation():
            hal.locator(f'{FORM_DATA} button[type="submit"]').click()
        pesan_polos = pesan(hal)
        polos.close()

        ok = (ok_status and teks == '2 berkas berhasil diunggah.' and di_dekat == 1 and ok_daftar and sekali == 0
              and tanpa_simpan and pesan_polos == 'Bukti berhasil diunggah.')
        return ok, (f'status={status}; ringkasan="{teks}" tepat sebelum formulir={di_dekat == 1}; daftar={tercantum}; '
                    f'muat ulang berikutnya ringkasan={sekali}; sessionStorage diblokir tetap jalan={tanpa_simpan}; '
                    f'tanpa JavaScript pesan="{pesan_polos}"')
    butir('1 tiga berkas bukti, satu ditolak dengan alasan, ringkasan sesudah muat ulang', b1)

    # ------------------------------------------------------------------ 2
    def b2():
        page = pg('a')
        urutan, tipe_put, tiket_selesai, gagal = [], [], [], ['uji3c-b.pdf']

        def isian(request, kunci):
            badan = request.post_data_buffer.decode('utf-8', 'replace')
            return badan.split(f'name="{kunci}"\r\n\r\n')[1].split('\r\n')[0]

        def tiket(route):
            nama = isian(route.request, 'nama')
            urutan.append(('tiket', nama))
            route.fulfill(json={'langsung': True, 'tiket': 'T:' + nama, 'url_unggah': GUDANG + nama,
                                'content_type': TIPE_TIKET})

        def put(route):
            nama = route.request.url.rsplit('/', 1)[1]
            if route.request.method == 'PUT':
                urutan.append(('put', nama))
                tipe_put.append(route.request.headers.get('content-type'))
            route.fulfill(status=200, body='', headers={'Access-Control-Allow-Origin': '*'})

        def selesai(route):
            isi_tiket = isian(route.request, 'tiket')
            nama = isi_tiket[2:]
            urutan.append(('selesai', nama))
            tiket_selesai.append(isi_tiket)
            if nama in gagal:
                gagal.remove(nama)
                route.fulfill(status=502, body='<h1>502</h1>', content_type='text/html')
            else:
                route.fulfill(json={'id': 1, 'nama': nama, 'ukuran': 1})

        buka(page, layar(rk_a, tahap=1))
        page.route('**/unggah/tiket/', tiket)
        page.route('**/unggah/selesai/', selesai)
        page.route(GUDANG + '**', put)
        n_5xx = len(galat_5xx)
        try:
            unggah_data(page, [berkas('uji3c-a.pdf'), berkas('uji3c-b.pdf'), berkas('uji3c-c.pdf')])
            page.wait_for_selector(f'{FORM_DATA} [data-muat-ulang] button')
            pertama = list(urutan)
            status = status_baris(page)
            urutan.clear()
            with page.expect_navigation():
                page.click(f'{FORM_DATA} li button:text-is("Coba lagi")')
            teks = ringkasan(page)
        finally:
            page.unroute_all()
        sengaja = galat_5xx[n_5xx:]
        del galat_5xx[n_5xx:]
        buang_galat('a', 'status of 502', 1)
        harap = [(langkah, f'uji3c-{n}.pdf') for n in 'abc' for langkah in ('tiket', 'put', 'selesai')]
        ok = (pertama == harap and tipe_put == [TIPE_TIKET] * 3 and len(sengaja) == 1
              and status[0].endswith('Selesai') and 'Gagal: Server menolak permintaan (kode 502).' in status[1]
              and status[2].endswith('Selesai') and urutan == [('selesai', 'uji3c-b.pdf')]
              and tiket_selesai.count('T:uji3c-b.pdf') == 2 and len(tiket_selesai) == 4
              and teks == '3 berkas berhasil diunggah.')
        return ok, (f'urutan={pertama}; Content-Type PUT={tipe_put}; status={status}; sesudah Coba lagi={urutan}; '
                    f'tiket selesai={tiket_selesai}; ringkasan sesudah muat ulang otomatis="{teks}"')
    butir('2 jalur langsung (tiruan): urutan, Content-Type tiket, satu gagal, Coba lagi hanya selesai', b2)

    # ------------------------------------------------------------------ 3
    dokumen = (('REGULASI', 'regulasi', '000 uji3c SK.pdf', PDF),
               ('PEDOMAN', 'panduan', '000 uji3c Panduan.docx', DOCX),
               ('SOP', 'spo', '000 uji3c SPO.docx', DOCX))
    PANEL = '[data-zona="2a"]'

    def unggah_dokumen(page, kelompok, nama, isi_):
        page.select_option('#unggah-kelompok', kelompok)
        page.set_input_files('#unggah-dokumen', [berkas(nama, isi_)])
        with page.expect_navigation():
            page.click(f'{PANEL} button:text-is("Unggah dokumen")')
        page.wait_for_load_state('load')

    def b3():
        page = pg('a')
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        obs, ok = [], True
        try:
            buka(page, layar(rk_a, tahap=1))
            for kelompok, _, nama, isi_ in dokumen:
                unggah_dokumen(page, kelompok, nama, isi_)
                teks = ringkasan(page)
                ok = ok and teks == '1 berkas berhasil diunggah.'
                obs.append(f'{nama}: "{teks}"')
            foto(page, 'b3_dokumen_diunggah_768')
            for kelompok, saring, nama, isi_ in dokumen:
                buka(page, layar(rk_a, tahap=1, berkas=saring))
                baris = page.locator(f'{PANEL} li').filter(has_text=nama)
                unduh = baris.locator('a:text-is("Unduh")')
                resp = page.context.request.get(base + unduh.get_attribute('href'))
                lihat = baris.locator('a:text-is("Lihat")').count()
                draf = 'Draf' in baris.inner_text()
                f = EvidenceFile.objects.get(file_name=nama)
                sah = (baris.count() == 1 and draf and resp.status == 200 and resp.body() == isi_
                       and 'attachment' in resp.headers.get('content-disposition', '')
                       and lihat == (1 if nama.endswith('.pdf') else 0)
                       and (f.kelompok, f.status, f.status_metadata) == (kelompok, 'DRAFT', 'PERLU_KONFIRMASI'))
                ok = ok and sah
                obs.append(f'filter {saring}: baris={baris.count()}, Draf={draf}, unduh={resp.status}, Lihat={lihat}, '
                           f'db={f.kelompok}/{f.status}/{f.status_metadata}')
        finally:
            page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        # Filter diperiksa di program yang belum mengacu dokumen itu (acuan selalu tampil di semua filter).
        lain = pg('l3')
        for _, saring, nama, _ in dokumen:
            buka(lain, layar(prg, tahap=1, berkas=saring))
            ada = [n for _, _, n, _ in dokumen if lain.locator(f'{PANEL} li').filter(has_text=n).count()]
            ok = ok and ada == [nama]
            obs.append(f'PRG-INST filter {saring}: {ada}')
        return ok, '; '.join(obs)
    butir('3 SK, panduan, SPO diunggah kepala unit: filter, Draf, Unduh, Lihat hanya PDF, DRAFT di db', b3)

    # ------------------------------------------------------------------ 4
    def b4():
        lama = pg('a')
        buka(lama, layar(rk_a, tahap=1))
        baru = lama.context.new_page()
        pantau('a', baru)
        buka(baru, layar(rk_a, tahap=1))
        nama = '000 uji3c SPO baru.docx'
        unggah_dokumen(baru, 'SOP', nama, DOCX)
        baru.close()
        kirim(lama, f'{PANEL} button:text-is("Simpan regulasi")')
        acuan = set(ProgramKerja.objects.get(pk=rk_a.pk).regulasi_acuan.values_list('file_name', flat=True))
        harap = {n for _, _, n, _ in dokumen} | {nama}
        tampil = lama.locator(f'{PANEL} li').filter(has_text=nama).locator('input[name="dokumen"]:checked').count()
        return acuan == harap and tampil == 1 and 'Regulasi acuan berhasil disimpan.' in pesan(lama), (
            f'acuan={sorted(acuan)}; dokumen baru tercentang={tampil}')
    butir('4 Simpan regulasi dari halaman lama tidak melepas dokumen yang lebih baru', b4)

    # ------------------------------------------------------------------ 5
    FORM_MASALAH = 'form[data-form-masalah]'

    def b5():
        kode = data['kode_ep']
        page = pg('l3')
        buka(page, layar(prg, tahap=5))
        page.fill(f'{FORM_MASALAH} [name="judul"]', 'Masalah instalasi uji 3C ber-EP')
        page.fill(f'{FORM_MASALAH} [name="kode_ep"]', ', '.join(kode))
        kirim(page, f'{FORM_MASALAH} button[type="submit"]')
        pesan_ok = pesan(page)

        def ep_panel(hal):
            judul = hal.locator(f'{PANEL} h3:text-is("Elemen penilaian terkait") + ul li a')
            return sorted(rapat(t) for t in judul.all_inner_texts())
        di_prg = ep_panel(page)
        foto(page, 'b5_ep_instalasi_1366')
        hal_a = pg('a')
        buka(hal_a, layar(rk_a, tahap=5))
        di_rk = ep_panel(hal_a)

        salah = 'ZZZ 9 EP z'
        isian = {'judul': 'Masalah dengan kode salah', 'uraian': 'Uraian tetap ada',
                 'data_pendukung': 'Data tetap ada', 'kode_ep': f'{kode[0]}, {salah}'}
        for nama, nilai in isian.items():
            hal_a.fill(f'{FORM_MASALAH} [name="{nama}"]', nilai)
        n = MasalahUnit.objects.count()
        kirim(hal_a, f'{FORM_MASALAH} button[type="submit"]')
        galat = hal_a.locator(f'{FORM_MASALAH} [data-galat="kode_ep"]')
        teks_galat = rapat(galat.inner_text()) if galat.count() == 1 else ''
        di_samping = hal_a.locator(f'{FORM_MASALAH} [name="kode_ep"] ~ [data-galat="kode_ep"]').count()
        tetap = {k: hal_a.input_value(f'{FORM_MASALAH} [name="{k}"]') for k in isian}
        foto(hal_a, 'b5_kode_salah_1366')
        ok = ('Masalah berhasil ditambahkan.' in pesan_ok and di_prg == sorted(kode) and di_rk == sorted(kode)
              and teks_galat == f'Kode EP tidak dikenal: {salah}.' and di_samping == 1 and tetap == isian
              and MasalahUnit.objects.count() == n)
        return ok, (f'panel PRG-INST={di_prg}; panel RK-UNIT={di_rk}; galat="{teks_galat}"; isian tetap='
                    f'{tetap == isian}; jumlah masalah tetap={MasalahUnit.objects.count() == n}')
    butir('5 masalah dengan dua kode EP tampil di panel warisan; kode salah ditolak di samping isian', b5)

    # ------------------------------------------------------------------ 6
    def b6():
        page = pg('a')
        buka(page, layar(rk_a, tahap=5))
        masalah, pis = data['masalah'], data['pis']
        baris = page.eval_on_selector_all(
            '[data-tabel-masalah-indikator] tbody[data-masalah-baris]',
            '''els => els.map(b => [Number(b.dataset.masalahBaris),
                [...b.querySelectorAll('tr:first-child td')].map(td => td.innerText.replace(/\\s+/g, ' ').trim())])''')
        harap = []
        satuan = pis[0].indikator.satuan
        isi_indikator = {
            0: (f'{pis[0].indikator.nama_indikator}', f'95 {satuan}'),
            1: (f'{pis[1].indikator.nama_indikator} Usulan', f'90 {satuan}'),
            2: (f'{pis[2].indikator.nama_indikator} Usulan', f'85 {satuan}'),
        }
        for i, m in enumerate(masalah):
            ind, target = isi_indikator.get(i, ('Belum ada indikator', '-'))
            harap.append([m.pk, [str(i + 1), f'{m.judul} {m.data_pendukung}', ind, target]])

        def ids(selektor, atribut):
            return [int(e.get_attribute(atribut)) for e in page.locator(selektor).all()]
        prioritas = ids('[data-tabel-prioritas] tbody tr', 'data-prioritas')
        register = ids('[data-tabel-risk-register] tbody tr', 'data-risk-row')
        urut = [m.pk for m in masalah]
        foto(page, 'b6_tahap5_tabel_1366')
        ok = baris == harap and prioritas == urut[:10] and register == urut
        return ok, (f'tabel masalah sesuai={baris == harap} (baris pertama={baris[:3]}); prioritas={len(prioritas)} '
                    f'baris sesuai={prioritas == urut[:10]}; risk register={len(register)} sesuai={register == urut}; '
                    f'masalah ke-11 di prioritas={urut[10] in prioritas}')
    butir('6 Tahap 5: tabel masalah, data, indikator, target menurut peringkat; masalah ke-11 hanya di risk register',
          b6)

    # ------------------------------------------------------------------ 7
    def b7():
        page = pg('a')
        page.set_viewport_size({'width': LEBAR_SEMPIT, 'height': TINGGI})
        try:
            buka(page, layar(rk_a, tahap=6))
            pis = data['pis']
            kepala = [rapat(t) for t in page.locator('[data-tabel-indikator] thead th').all_text_contents()]
            nomor = [rapat(t) for t in page.locator('[data-tabel-indikator] tbody tr > td:first-child').all_inner_texts()]
            jenis = [rapat(t) for t in page.locator('[data-tabel-indikator] tbody td[data-jenis]').all_inner_texts()]
            hitungan = rapat(page.inner_text('[data-hitungan-imut]'))
            berdata, kosong = pis[0].indikator, pis[1].indikator
            form_berdata = page.locator(f'form[data-form-capaian="{berdata.pk}"]').count()
            baris = page.locator(f'tr[data-indikator="{pis[1].pk}"]')
            baris.locator('summary:text-is("Isi capaian ' + str(tahun - 1) + '")').click()
            form = page.locator(f'form[data-form-capaian="{kosong.pk}"]')
            form.locator('[name="nilai"]').fill('83.5')
            form.locator('[name="sumber"]').fill('Laporan mutu uji 3C')
            kirim(page, f'form[data-form-capaian="{kosong.pk}"] button[type="submit"]')
            pesan_ok = pesan(page)
            sel = rapat(baris.locator('td[data-capaian="MANUAL"]').inner_text())
            row = CapaianTahunanManual.objects.filter(indikator=kosong, tahun=tahun - 1).first()
            foto(page, 'b7_tahap6_capaian_768')
        finally:
            page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        ok = (kepala[:2] == ['No', 'Jenis'] and nomor == ['1', '2', '3', '4', '5']
              and jenis == ['IMP-Unit', 'IMP-Unit', 'INM', 'IMP-RS', 'IMP-Unit']
              and hitungan == '2 dari 5 indikator mutu unit dipilih' and form_berdata == 0
              and f'Capaian {tahun - 1} berhasil disimpan.' in pesan_ok
              and sel.startswith(f'{angka(83.5)} (manual) Sumber: Laporan mutu uji 3C')
              and row is not None and str(row.nilai) == '83.50' and row.sumber == 'Laporan mutu uji 3C')
        return ok, (f'kepala={kepala}; No={nomor}; Jenis={jenis}; hitungan="{hitungan}"; formulir untuk indikator '
                    f'berdata bulanan={form_berdata}; pesan="{pesan_ok}"; sel="{sel}"')
    butir('7 Tahap 6: kolom No dan Jenis, hitungan n dari 5, capaian manual bersumber, tanpa formulir bila ada data '
          'bulanan', b7)

    # ------------------------------------------------------------------ 8
    def b8():
        lama = pg('a')
        buka(lama, layar(rk_a, tahap=1))
        kelompok = lama.locator('[data-form-manual] [data-kelompok-manual]')
        kunci = [k.get_attribute('data-kelompok-manual') for k in kelompok.all()]
        nama = [k.locator('textarea').first.get_attribute('name') for k in kelompok.all()]
        baru = lama.context.new_page()
        pantau('a', baru)
        buka(baru, layar(rk_a, tahap=1))
        baru.fill(f'#manual-{nama[1]}', 'Disimpan halaman baru')
        kirim(baru, '[data-form-manual] button[type="submit"]')
        baru.close()
        lama.fill(f'#manual-{nama[0]}', 'Disimpan halaman lama')
        kirim(lama, '[data-form-manual] button[type="submit"]')
        manual = DataUnitTahunan.objects.get(unit=data['a'], tahun=tahun - 1).manual
        layar_ = [lama.input_value(f'#manual-{n}') for n in nama[:2]]
        foto(lama, 'b8_data_manual_1366')
        harap = ['Disimpan halaman lama', 'Disimpan halaman baru']
        ok = (kunci == ['profil_produktivitas', 'mutu_keselamatan', 'sdm', 'sarpras_logistik', 'risiko_umpan_balik']
              and [manual.get(n) for n in nama[:2]] == harap and layar_ == harap
              and 'Data manual berhasil disimpan.' in pesan(lama))
        return ok, f'kelompok={kunci}; tersimpan={[manual.get(n) for n in nama[:2]]}; di layar={layar_}'
    butir('8 Tahap 1: lima kelompok data manual; simpan dari halaman lama tidak menimpa isian lain', b8)

    # ------------------------------------------------------------------ 9
    def url_kapasitas(unit):
        return f'{rute("proker_kapasitas")}?unit={unit.pk}&tahun={tahun}'

    METRIK = ('tt', 'bor', 'avlos', 'toi', 'bto', 'volume_kunjungan')

    def tunggu_grafik(page):
        page.wait_for_function(
            '''() => { const c = [...document.querySelectorAll('canvas[data-grafik]')];
                return window.Chart && c.length && c.every(k => !k.parentElement.hidden
                    && window.Chart.getChart(k) && k.getBoundingClientRect().height > 0); }''')

    def blok(page):
        hasil = {}
        for kunci in METRIK:
            bagian = page.locator(f'section.card:has(table[data-tabel="{kunci}"])')
            grafik = bagian.locator('canvas:visible').count()
            catatan = bagian.locator('[data-tanpa-nilai]').count()
            nilai = [rapat(t) for t in bagian.locator('tbody tr td').all_inner_texts()]
            hasil[kunci] = (grafik, catatan, nilai)
        return hasil

    def segarkan(peran, unit):
        page = pg(peran)
        buka(page, url_kapasitas(unit))
        ajakan = page.locator('[data-belum-tersedia]')
        teks = rapat(ajakan.inner_text()) if ajakan.count() == 1 else ''
        foto(page, f'b9_ajakan_{peran}_1366')
        kirim(page, 'main button:text-is("Segarkan data")')
        tunggu_grafik(page)
        return page, teks, pesan(page)

    def b9():
        obs, ok = [], True
        for peran, unit in (('a', data['a']), ('b', data['b'])):
            page, ajakan, pesan_ok = segarkan(peran, unit)
            hasil = blok(page)
            enam = all(g + c == 1 and len(n) == 12 for g, c, n in hasil.values())
            ok = (ok and 'Tekan "Segarkan data"' in ajakan and f'Data tahun {tahun} berhasil disegarkan.' in pesan_ok
                  and enam and page.locator('table[data-tabel]').count() == 6)
            foto(page, f'b9_dasbor_{peran}_1366')
            obs.append(f'{unit.code}: ajakan="{ajakan}"; pesan="{pesan_ok}"; (grafik, catatan) per blok='
                       f'{ {k: v[:2] for k, v in hasil.items()} }')
            ringkas = {rapat(tr.locator('td').nth(0).inner_text()): rapat(tr.locator('td').nth(1).inner_text())
                       for tr in page.locator('[data-tabel-ringkasan] tbody tr').all()}
            if peran == 'a':
                ok = ok and all(v[0] == 1 for v in hasil.values()) and ringkas['Tempat tidur (TT)'] == '4'
            else:
                rasio = ('BOR', 'AvLOS', 'TOI', 'BTO')
                ok = (ok and all(ringkas[m].startswith('Tidak tersedia (Tidak ada tempat tidur aktif)')
                                 for m in rasio)
                      and all(hasil[k][1] == 1 and all(n.startswith(('Tidak tersedia', 'Belum berjalan'))
                                                       for n in hasil[k][2]) for k in METRIK[1:5]))
            obs.append(f'ringkasan={ringkas}')
        page = pg('a')
        buka(page, url_kapasitas(data['a']))
        page.click('#prokerMenu')
        menu = {t: page.locator(f'.proker-menu a.dropdown-item:text-is("{t}")').get_attribute('href')
                for t in ('TT, BOR, AvLOS, TOI, BTO, Kunjungan', 'Capaian Indikator Mutu')}
        ok = ok and list(menu.values()) == [rute('proker_kapasitas'), rute('indikator_dashboard')] \
            and all(minta('a', url).status == 200 for url in menu.values())
        obs.append(f'menu={menu}')
        page.route('https://cdn.jsdelivr.net/npm/chart.js@4**', lambda r: r.abort())
        try:
            buka(page, url_kapasitas(data['a']))
            page.wait_for_load_state('networkidle')
            tanpa = blok(page)
            foto(page, 'b9_tanpa_chartjs_1366')
        finally:
            page.unroute_all()
        buang_galat('a', 'net::ERR_FAILED', 1)
        ok = ok and all(g == 0 and len(n) == 12 and all(x for x in n) for g, _, n in tanpa.values())
        obs.append(f'tanpa Chart.js (grafik, baris tabel)={ {k: (v[0], len(v[2])) for k, v in tanpa.items()} }')
        return ok, '; '.join(obs)
    butir('9 dasbor kapasitas: ajakan, segarkan, enam blok bertabel, Tidak tersedia, menu, tanpa Chart.js', b9)

    # ------------------------------------------------------------------ 10
    def b10():
        rk, tugas = data['rk_tugas'], data['tugas']
        page = pg('pj')
        buka(page, rute('proker_program_daftar'))
        buka(page, layar(rk, tahap=1))
        terpilih = page.input_value('#proker-l4')
        tahun_pilih = page.input_value('#proker-tahun')
        tombol = [rapat(t) for t in page.locator('[data-zona="3"] button').all_inner_texts()]
        foto(page, 'b10_program_pj_1366')
        atasan = pg('l3')
        buka(atasan, layar(rk, tahap=6))
        putus = [rapat(t) for t in atasan.locator('[data-form-putus] button').all_inner_texts()]
        foto(atasan, 'b10_setujui_indikator_1366')

        dirut = pg('l1')
        rs = data['prg_rs']
        buka(dirut, layar(rs))
        dialog = []
        dirut.once('dialog', lambda dg: (dialog.append(dg.message), dg.dismiss()))
        url_awal = dirut.url
        with dirut.expect_event('dialog'):
            dirut.click('[data-zona="3"] button:text-is("Tetapkan program")')
        dirut.wait_for_load_state('networkidle')
        url_sesudah = dirut.url
        status = ProgramKerja.objects.get(pk=rs.pk).status
        jejak = PersetujuanProker.objects.filter(program=rs).count()
        harap_dialog = [f'Tetapkan program {rs.nomor}? Setelah ditetapkan, isi program terkunci.']

        # Layar lain yang belum dibuka, untuk memeriksa judulnya.
        buka(page, rute('proker_indikator_profil', rk.pk, rk.indikator.get().indikator_id))
        buka(dirut, rute('proker_program_daftar'))
        polos = {u: j for u, j in judul_layar.items() if 'Dashboard' in (j[0], j[1].split(' | ')[0])}
        ok = (terpilih == str(tugas.pk) and tahun_pilih == str(tahun + 1) and tombol == ['Ajukan program']
              and putus == ['Setujui indikator', 'Tolak indikator'] and dialog == harap_dialog
              and status == 'DRAF' and jejak == 0 and url_sesudah == url_awal and url_awal.endswith(layar(rs))
              and not polos and len(judul_layar) >= 6)
        return ok, (f'pilihan unit={terpilih} (unit tugas {tugas.pk}), tahun={tahun_pilih}; tombol={tombol}; keputusan='
                    f'{putus}; konfirmasi={dialog}; sesudah batal status={status}, jejak={jejak}; judul='
                    f'{sorted({j[0] for j in judul_layar.values()})}; berjudul Dashboard={polos}')
    butir('10 PJ unit lain: pilihan unit dan tahun program, label aksi, batal Tetapkan, judul halaman', b10)

    # ------------------------------------------------------------------ 11
    def b11():
        tiket = rute('proker_unggah_tiket', rk_a.pk)
        isian = {'pemilik': 'data_unit', 'jenis': 'LAINNYA', 'nama': 'x.pdf', 'ukuran': '10'}
        kontrol = minta('a', tiket, isian)
        status = {'layar program': minta('b', layar(rk_a)).status,
                  'tiket unggah': minta('b', tiket, isian).status,
                  'dasbor unit': minta('b', url_kapasitas(data['a'])).status}
        sendiri = minta('b', url_kapasitas(data['b'])).status
        ok = set(status.values()) == {403} and kontrol.status == 200 and sendiri == 200
        return ok, f'kepala {data["b"].code} -> {status}; kontrol pemilik tiket={kontrol.status}; dasbor sendiri={sendiri}'
    butir('11 kepala unit lain: 403 pada layar program, rute tiket, dan dasbor', b11)

    # ------------------------------------------------------------------ f1
    def unggah_tanpa_muat_ulang(page, form):
        """Kirim formulir unggah dan tunggu tombol muat ulang; navigasi berarti isian terbuang."""
        page.locator(f'{form} button[type="submit"]').click()
        page.wait_for_selector(f'{form} [data-muat-ulang] button', timeout=8000)
        return rapat(page.inner_text(f'{form} [data-muat-ulang]'))

    def f1():
        page = pg('a')
        dialog = []
        catat = lambda dg: (dialog.append(dg.type), dg.accept())  # noqa: E731
        page.on('dialog', catat)
        try:
            buka(page, layar(rk_a, tahap=1))
            isian = page.locator('[data-form-manual] textarea').first
            tersimpan = isian.input_value()
            isian.fill('Ketikan yang belum disimpan')
            page.locator(f'{FORM_DATA} select[name="jenis"]').select_option('LAINNYA')
            page.locator(f'{FORM_DATA} input[type="file"]').set_input_files([berkas('uji3c-f1.pdf')])
            teks = unggah_tanpa_muat_ulang(page, FORM_DATA)
            bertahan = isian.input_value()
            foto(page, 'f1_isian_bertahan_1366')
            with page.expect_navigation():
                page.click(f'{FORM_DATA} [data-muat-ulang] button')
            sesudah = ringkasan(page)
            kembali = page.locator('[data-form-manual] textarea').first.input_value() == tersimpan

            # Pemilih Zona 1 dan isian cari bukan isian: muat ulang tetap otomatis.
            page.fill('#cari-berkas', 'belum dicari')
            page.select_option('#proker-tahun', index=1)
            with page.expect_navigation():
                unggah_data(page, [berkas('uji3c-f1-zona.pdf')])
            otomatis = ringkasan(page)

            # Halaman hasil isian yang ditolak: nilainya sama dengan bawaan, tetap tidak boleh hilang.
            buka(page, layar(rk_a, tahap=5))
            page.fill(f'{FORM_MASALAH} [name="judul"]', 'Masalah ditolak f1')
            page.fill(f'{FORM_MASALAH} [name="kode_ep"]', 'ZZZ 9 EP z')
            kirim(page, f'{FORM_MASALAH} button[type="submit"]')
            form_dokumen = f'{PANEL} form[data-unggah-langsung]'
            page.set_input_files('#unggah-dokumen', [berkas('uji3c-f1-dokumen.pdf')])
            teks_tolak = unggah_tanpa_muat_ulang(page, form_dokumen)
            judul = page.input_value(f'{FORM_MASALAH} [name="judul"]')
        finally:
            page.remove_listener('dialog', catat)
        ok = (teks.startswith(BELUM_DISIMPAN) and bertahan == 'Ketikan yang belum disimpan'
              and sesudah == '1 berkas berhasil diunggah.' and kembali and otomatis == sesudah
              and teks_tolak.startswith(BELUM_DISIMPAN) and judul == 'Masalah ditolak f1' and not dialog)
        return ok, (f'pesan="{teks}"; ketikan="{bertahan}"; sesudah tombol="{sesudah}", isian kembali={kembali}; '
                    f'Zona 1 dan cari tetap otomatis="{otomatis}"; isian ditolak: pesan="{teks_tolak}", '
                    f'judul="{judul}"; dialog={dialog}')
    butir('f1 ketikan yang belum disimpan bertahan sesudah unggah; muat ulang hanya atas tombol', f1)

    # ------------------------------------------------------------------ f3
    def f3():
        page = pg('a')
        buka(page, layar(rk_a, tahap=1))
        minta_ = []
        catat = lambda r: minta_.append((r.method, r.url))  # noqa: E731
        page.on('request', catat)
        try:
            with page.expect_response('**/unggah/tiket/') as tiket, page.expect_navigation():
                unggah_data(page, [berkas('uji3c-f3.pdf')])
            jawab = tiket.value.status
            teks = ringkasan(page)
        finally:
            page.remove_listener('request', catat)
        kirim_ = [urlsplit(u).path for m, u in minta_ if m != 'GET']
        langsung = [u for m, u in minta_ if m == 'PUT' or 'supabase' in u or '/unggah/selesai/' in u]
        ok = (jawab == 200 and not langsung and teks == '1 berkas berhasil diunggah.'
              and kirim_ == [rute('proker_unggah_tiket', rk_a.pk), rute('proker_bukti_unggah', rk_a.pk)])
        return ok, f'kiriman={kirim_}; ke alamat unggah langsung={langsung}; ringkasan="{teks}"'
    butir('f3 PDF kecil tidak membuat permintaan ke alamat unggah langsung', f3)

    # ------------------------------------------------------------------ f8
    PANJANG = 'SK_Direktur_Pemberlakuan_Pedoman_Pelayanan_Instalasi_Rawat_Inap_uji3c_f8_{}.pdf'

    def f8():
        for i, dipakai in enumerate((True, False)):
            f = EvidenceFile.objects.create(
                file_name=PANJANG.format(i), kelompok='SOP', status='DRAFT',
                file_url=f'https://contoh.invalid/{i}')
            if dipakai:
                rk_a.regulasi_acuan.add(f)
        page = pg('a')
        buka(page, layar(rk_a, tahap=1))
        kirim(page, '[data-form-segarkan] button')
        teks = rapat(page.inner_text('[data-tahap-data]'))
        ok = (bool(re.search(r'Periode kapasitas s\.d\. \d\d/\d\d/\d{4};', teks))
              and re.search(r'Risiko menurut tingkat: Sangat tinggi \d+; Tinggi \d+; Sedang \d+; Rendah \d+; '
                            r'Sangat rendah \d+\.', teks) is not None
              and re.search(r'KPC \S+; KNC \S+; KTC \S+; KTD \S+; Sentinel \S+; K3', teks) is not None)
        obs = [f'urutan dan tanggal Tahap 1 sesuai={ok}']
        try:
            for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
                page.set_viewport_size({'width': lebar, 'height': TINGGI})
                buka(page, layar(rk_a, tahap=1, cari='uji3c_f8'))
                for i in range(2):
                    baris = page.locator(f'{PANEL} li').filter(has_text=PANJANG.format(i))
                    c = baris.locator('input[name="dokumen"]').bounding_box()
                    n = baris.locator('label').bounding_box()
                    samping = c['x'] + c['width'] <= n['x'] + 1 and abs(c['y'] - n['y']) < 10
                    ok = ok and samping
                    obs.append(f'@{lebar} dokumen {i}: centang di samping nama={samping}')
                foto(page, f'f8_{lebar}')
        finally:
            page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    butir('f8 Tahap 1: urutan dan label tetap, tanggal dd/mm/yyyy; centang di samping nama dokumen panjang', f8)

    # ------------------------------------------------------------------ v
    def v():
        daftar = (
            ('a', 'daftar', rute('proker_program_daftar')),
            ('a', 'tahap1', layar(rk_a, tahap=1)),
            ('a', 'tahap5', layar(rk_a, tahap=5)),
            ('a', 'tahap6', layar(rk_a, tahap=6)),
            ('a', 'dasbor', url_kapasitas(data['a'])),
            ('b', 'dasbor_tanpa_tt', url_kapasitas(data['b'])),
            ('l3', 'instalasi_tahap5', layar(prg, tahap=5)),
            ('pj', 'program_pj_tahap1', layar(data['rk_tugas'], tahap=1)),
            ('pj', 'program_pj', layar(data['rk_tugas'], tahap=4)),
        )
        obs, ok = [], True
        for peran, nama, url in daftar:
            page = pg(peran)
            for lebar in (LEBAR_UTAMA, LEBAR_DUA_LAJUR, LEBAR_SATU_LAJUR, LEBAR_SEMPIT, LEBAR_PONSEL):
                page.set_viewport_size({'width': lebar, 'height': TINGGI})
                buka(page, url)
                if nama.startswith('dasbor'):
                    tunggu_grafik(page)
                page.wait_for_load_state('networkidle')
                gulir, isi_ = page.evaluate(
                    '() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]')
                foto(page, f'v_{nama}_{lebar}')
                layar_diperiksa.append(nama)
                if gulir > isi_:
                    ok = False
                    obs.append(f'{nama}@{lebar}: scrollWidth={gulir} > {isi_}')
                t = page.evaluate(JS_TATA_LETAK)
                if t['rasio'] is not None:
                    lajur = 0.28 if lebar >= LEBAR_DUA_LAJUR else 1
                    if t['luar'] or t['sempit'] or abs(t['rasio'] - lajur) > 0.02:
                        ok = False
                        obs.append(f'{nama}@{lebar}: di luar kartu={t["luar"]}; terlalu sempit={t["sempit"]}; '
                                   f'lebar 2A/kontainer={t["rasio"]:.3f} (harap {lajur})')
            page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok and len(layar_diperiksa) == 5 * len(daftar), (
            f'{len(layar_diperiksa)} pemeriksaan ({len(daftar)} layar pada 1366, 992, 991, 768, 390); temuan: '
            f'{obs or "tidak ada"}')
    butir('v tanpa geser mendatar; kontrol di dalam kartu; Zona 2 dua lajur 28% mulai 992 px', v)

    # ------------------------------------------------------------------ 12
    galat = [f'[{peran}] {g}' for peran, daftar in pengumpul.items() for p in daftar for g in p.galat]
    laporan.butir('12 tanpa galat konsol tak terduga, tanpa 5xx, tanpa host luar selain CDN',
                  bool(konteks) and not galat and not galat_5xx and not host_luar,
                  f'{len(konteks)} akun; galat={galat[:10]}; 5xx={galat_5xx[:10]}; host luar={host_luar[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban penutupan Fase 3C Program Kerja', isi))
