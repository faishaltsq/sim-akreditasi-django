"""Uji peramban penutup Fase 6 Poli Bedah v2.3 sisa (eskalasi kritis, kunci idle, draf lokal,
tanda tangan kanvas consent, cek rujukan).

Berjalan lokal atau di runner dengan SQLite. Semua data dummy dibuat lewat ORM dan perintah
manajemen; sandi acak dari ``sandi_acak()`` lewat env lalu di-pop, tidak pernah dicetak.
Timer memakai ``page.clock`` (Playwright 1.66), bukan tunggu sungguhan.
"""
import io
import json
import os
import re
import sys
import time
import uuid
from datetime import time as jam_waktu
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
PREFIKS_PNG = 'src="data:image/png;base64,'
NOMOR_SAH = 'ABCD1234EFGH5678IJK'  # 19 alfanumerik
NOMOR_TIDAK_SAH = '../Peserta/1'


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
        self.laporan.butir(nama, ok, obs)
        return ok


# --------------------------------------------------------------------------- data
def siapkan_data():
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from pasien.models import (IgdAssessmentWorkflow, KunjunganPasien, OrderPenunjang, Pasien,
                               PenugasanDpjpEpisode)
    from pasien.services import ibs
    from pasien.services.igd_assessment_workflow import save_step

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi

    def unit(kode, nama, parent=None):
        return UnitKerja.objects.get_or_create(
            code=kode, defaults={'name': nama, 'level': 3, 'parent': parent})[0]

    unit_b = unit('POLI-BEDAH', 'Poliklinik Spesialis Bedah')
    unit_j = unit('POLI-JANTUNG', 'Poliklinik Jantung')
    unit_igd = unit('IGD', 'Instalasi Gawat Darurat')
    unit('LAB-BDRS', 'Laboratorium')
    unit('RAD', 'Radiologi')
    unit('PATOLOGI-MIKRO', 'Patologi')
    induk_lab = unit('INST-LAB', 'Instalasi Laboratorium')
    unit('HEMA', 'Hematologi', induk_lab)
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')

    def akun(username, profesi, unit_kerja, role='STAF_NAKES'):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'profesi': profesi, 'unit_kerja': unit_kerja,
                              'full_name': f'Akun Uji {username}'})
        return u

    admin = akun('uji.admin.rs', '', unit_b, role='SUPER_ADMIN')
    perawat = akun('uji.perawat.bedah', 'PERAWAT', unit_b)
    dokter_igd = akun('uji.dokter.igd', 'DOKTER_UMUM', unit_igd)
    dpjp_j = akun('uji.dpjp.jantung', 'DOKTER_SPESIALIS', unit_j)
    kepala = akun('uji.kepala.bedah', 'DOKTER_SPESIALIS', unit_b, role='KEPALA_UNIT')

    hari = timezone.localdate()

    def kunjungan(no_rm, nama, nomor, unit_kerja, poli, dokter, tipe='PRIMARY'):
        pasien = Pasien.objects.create(no_rm=no_rm, nama_lengkap=nama, tanggal_lahir='1980-02-02',
                                       jenis_kelamin='L')
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=nomor, jenis_kunjungan='RAJAL', tanggal_masuk=timezone.now(),
            unit_kerja=unit_kerja, poliklinik=poli)
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dokter, unit=unit_kerja, assignment_type=tipe, valid_from=hari,
            valid_until=hari + timedelta(days=30), is_active=True, source_version='UJI-CI-F6',
            assigned_by=admin)
        return v

    def simpan(v, langkah, payload, user):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v).first()
        return save_step(v.pk, user, langkah, payload, wf.version if wf else 0, service_line=BEDAH)

    def isi_asesmen(v, sampai):
        simpan(v, 2, {'alur_awal_bedah': 'LANJUT_POLI'}, perawat)
        simpan(v, 3, {'anamnesis_rps': 'Benjolan perut kanan bawah.', 'alergi_status_bedah': 'TIDAK_ADA'}, perawat)
        simpan(v, 4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 80, 'ttv_rr': 18,
                      'ttv_suhu': 36.6, 'ttv_spo2': 98}, perawat)
        simpan(v, 5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'}, perawat)
        simpan(v, 6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, perawat)
        simpan(v, 7, {'penunjang_catatan': 'USG abdomen.'}, perawat)
        if sampai >= 8:
            simpan(v, 8, {'diagnosa_utama': 'Hernia inguinalis', 'lateralitas_diagnosis': 'KANAN',
                          'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA',
                          'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                          'indikasi_klasifikasi': 'Indikasi uji.'}, dpjp)

    # v: eskalasi, kunci idle, draf lokal (Langkah 8 belum diisi). vk: kunjungan Bedah dengan
    # Kepala Unit Bedah sebagai DPJP, untuk menguji polling lencana pada pengguna yang sama.
    v = kunjungan('UJI6B-BEDAH', 'Pasien Uji Enam Bedah', 'UJI6B-BDH-1', unit_b, 'POLI_BEDAH', dpjp)
    isi_asesmen(v, 7)
    vk = kunjungan('UJI6B-KRITIS', 'Pasien Uji Enam Kritis', 'UJI6B-BDH-2', unit_b, 'POLI_BEDAH', kepala)
    isi_asesmen_igd = None  # tidak perlu; halaman Langkah 1 cukup dibaca
    del isi_asesmen_igd
    # vc: consent, cek rujukan, lebar layar (Langkah 8 elektif + jadwal operasi TERJADWAL).
    vc = kunjungan('UJI6B-CONSENT', 'Pasien Uji Enam Consent', 'UJI6B-BDH-3', unit_b, 'POLI_BEDAH', dpjp)
    isi_asesmen(vc, 8)
    jadwal = ibs.buat_jadwal(vc, dpjp, {
        'jenis_ok': 'BERSIH', 'anestesi': 'LOKAL', 'kebutuhan_darah': 'TIDAK_ADA',
        'tindakan_nama': 'Herniorafi uji', 'durasi_menit': 60, 'sisi': 'KANAN',
        'tanggal_operasi': hari + timedelta(days=2), 'jam_mulai': jam_waktu(9, 0)})
    vj = kunjungan('UJI6B-JANTUNG', 'Pasien Uji Enam Jantung', 'UJI6B-JTG-1', unit_j, 'POLI-JANTUNG', dpjp_j)

    sekarang = timezone.now()
    kritis = OrderPenunjang.objects.create(
        kunjungan=v, jenis='LAB', nama_pemeriksaan='Kalium kritis uji A', status='DIPROSES',
        is_critical_value=True, critical_value_catatan='K 7.1', critical_found_at=sekarang - timedelta(minutes=20))
    OrderPenunjang.objects.create(
        kunjungan=v, jenis='LAB', nama_pemeriksaan='Kalium kritis uji B', status='DIPROSES',
        is_critical_value=True, critical_value_catatan='K 7.3', critical_found_at=sekarang - timedelta(minutes=25))
    return {'sandi': sandi, 'v': v, 'vk': vk, 'vc': vc, 'vj': vj, 'jadwal': jadwal, 'kritis': kritis,
            'orm': {'dpjp': dpjp, 'perawat': perawat, 'dokter_igd': dokter_igd, 'kepala': kepala, 'dpjp_j': dpjp_j,
                    'admin': admin}}


# --------------------------------------------------------------------------- skenario
JS_SNAPSHOT = """() => {
  const f = document.getElementById('poli-step-form');
  return Array.from(f.querySelectorAll('[name]')).filter(e => !e.disabled && e.name !== 'csrfmiddlewaretoken'
      && e.type !== 'file').map(e => (e.type === 'checkbox' || e.type === 'radio')
      ? [e.name, e.value, e.checked] : [e.name, e.value]);
}"""

JS_UBAH = """() => {
  const f = document.getElementById('poli-step-form');
  const ket = {radio: 0, ganda: 0, json: 0, cek: 0, lain: 0};
  const pilih = (e, nilai) => { e.value = nilai; e.dispatchEvent(new Event('input', {bubbles: true}));
                                e.dispatchEvent(new Event('change', {bubbles: true})); };
  const grup = {};
  Array.from(f.querySelectorAll('[name]')).forEach(e => {
    if (e.disabled || e.name === 'csrfmiddlewaretoken' || e.type === 'file') return;
    (grup[e.name] = grup[e.name] || []).push(e);
  });
  Object.keys(grup).forEach(n => {
    const els = grup[n];
    if (els[0].type === 'radio') {
      const lain = els.filter(e => !e.checked)[0];
      if (lain) { lain.checked = true; lain.dispatchEvent(new Event('input', {bubbles: true}));
                  lain.dispatchEvent(new Event('change', {bubbles: true})); ket.radio += 1; }
    } else if (els[0].type === 'checkbox') {
      els[0].checked = !els[0].checked; els[0].dispatchEvent(new Event('input', {bubbles: true}));
      els[0].dispatchEvent(new Event('change', {bubbles: true})); ket.cek += 1;
    } else if (els[0].hasAttribute('data-poli-json')) {
      let daftar = [];
      try { daftar = JSON.parse(els[0].value || '[]'); } catch (x) { daftar = []; }
      if (!Array.isArray(daftar)) daftar = [];
      daftar.push({uji: 'JSON-' + Math.random().toString(36).slice(2, 8)});
      pilih(els[0], JSON.stringify(daftar)); ket.json += 1;
    } else if (els.length > 1 && els.every(e => e.type === 'text' || e.tagName === 'TEXTAREA')) {
      els.forEach((e, i) => pilih(e, 'GANDA' + i + '-' + Math.random().toString(36).slice(2, 6))); ket.ganda += 1;
    } else if (els[0].type === 'text' || els[0].tagName === 'TEXTAREA') {
      pilih(els[0], 'TEKS-' + Math.random().toString(36).slice(2, 6)); ket.lain += 1;
    }
  });
  return ket;
}"""


def stub_cdn(route):
    url = route.request.url
    tipe = 'text/css' if url.endswith('.css') else 'application/javascript' if url.endswith('.js') else 'font/woff2'
    route.fulfill(status=200, body='', content_type=tipe)


def isi(keluaran, laporan, base, browser):
    from django.urls import reverse
    from django.utils import timezone

    from akreditasi.system_models import SystemConfig
    from pasien.ibs_models import ConsentOperasi, TandaTanganConsent
    from pasien.models import OrderPenunjang, RujukanBpjs

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data()
    sandi = data['sandi']
    v, vk, vc, vj = data['v'], data['vk'], data['vc'], data['vj']
    U = data['orm']
    pengumpul = []
    halaman = set()
    konteks = {}
    n_login = [0]

    def ctx_baru(peran, lebar=1280):
        ctx = browser.new_context(viewport={'width': lebar, 'height': 900})
        ctx.set_default_timeout(15000)
        # Sandbox lokal tanpa DNS: CDN Bootstrap diganti isi kosong supaya galat jaringan CDN tidak
        # tercatat sebagai galat produk (di CI CDN terjangkau). Skrip Bootstrap tidak ada saat lokal.
        ctx.route(re.compile(r'https://cdn\.jsdelivr\.net/.*'), stub_cdn)
        page = ctx.new_page()
        pengumpul.append((peran, d.PengumpulGalat(page)))
        return ctx, page

    def lacak(page, peran):
        pengumpul.append((peran, d.PengumpulGalat(page)))
        return page

    def masuk_ulang(page, username):
        # Login dibatasi 8 request per menit per IP (GET+POST = 2): jeda 62 detik setiap tiga login.
        if n_login[0] and n_login[0] % 3 == 0:
            time.sleep(62)
        n_login[0] += 1
        akhir = d.login(page, username, sandi, base)
        if '/accounts/login' in akhir:
            raise RuntimeError(f'login {username} gagal; url akhir {akhir}')

    def masuk(peran, username):
        ctx, page = ctx_baru(peran)
        konteks[peran] = (ctx, page)
        masuk_ulang(page, username)

    def u_poli(visit, step, kategori=None):
        url = f"{base}{reverse('pasien:poli_workflow', args=[visit.pk])}?step={step}"
        return f'{url}&kategori={kategori}' if kategori else url

    def buka(page, visit, step, tunggu=True, kategori=None):
        url = u_poli(visit, step, kategori)
        halaman.add(url.replace(base, ''))
        resp = page.goto(url)
        if tunggu:
            page.wait_for_load_state('networkidle')
        return resp

    gagal_login = {}
    for peran, user in (('dpjp', 'uji.dpjp.bedah'), ('perawat', 'uji.perawat.bedah'),
                        ('igd', 'uji.dokter.igd'), ('admin', 'uji.admin.rs'),
                        ('dpjp_j', 'uji.dpjp.jantung'), ('kepala', 'uji.kepala.bedah')):
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            gagal_login[peran] = f'{type(exc).__name__}: {exc}'
    laporan.butir('Login enam akun uji (DPJP Bedah, perawat, dokter IGD, admin, DPJP Jantung, Kepala Unit Bedah)',
                  not gagal_login, 'berhasil: ' + ', '.join(konteks) + (
                      '; gagal: ' + json.dumps(gagal_login) if gagal_login else ''))
    if gagal_login:
        return

    def pg(peran):
        return konteks[peran][1]

    def ctx_(peran):
        return konteks[peran][0]

    def csrf(peran):
        for c in ctx_(peran).cookies():
            if c['name'] == 'csrftoken':
                return c['value']
        return ''

    # ============================================================ e1. lencana eskalasi
    def e1():
        p_igd, p_per = pg('igd'), pg('perawat')
        url_pk = f"{base}{reverse('pasien:peringatan_kritis')}"
        halaman.add(url_pk.replace(base, ''))
        p_igd.goto(url_pk)
        p_igd.wait_for_load_state('networkidle')
        p_igd.wait_for_function(
            "(() => { const e = document.querySelector('[data-peringatan-count]');"
            " return e && parseInt(e.textContent, 10) >= 1; })()", timeout=15000)
        n_igd = int(p_igd.inner_text('[data-peringatan-count]'))
        d.screenshot(p_igd, keluaran, 'e1_lencana_dokter_igd')
        buka(p_per, v, 1)
        p_per.wait_for_timeout(1500)
        n_per = p_per.locator('[data-peringatan-root]').count()
        d.screenshot(p_per, keluaran, 'e1_tanpa_lencana_perawat')
        return n_igd >= 1 and n_per == 0, f'lencana dokter IGD={n_igd}; elemen lencana pada perawat={n_per}'
    uji('e1 Order kritis 20 menit tanpa read-back: lencana topbar dokter IGD berangka >= 1, perawat tanpa elemen',
        pg('igd'), e1)

    # ============================================================ k1. atur kunci idle lewat Admin Control Center
    def k1():
        p = pg('admin')
        halaman.add('/accounts/kontrol/')
        p.goto(f"{base}{reverse('accounts:admin_control_center')}")
        p.wait_for_load_state('networkidle')
        form = p.locator('form:has(input[name="idle_lock_menit"])').first
        kolom = form.locator('input[name="idle_lock_menit"]')
        # Kolom ada di tab "Standar & Ambang Batas". Buka tabnya lewat klik; bila skrip tab
        # tidak tersedia (CDN Bootstrap dikosongkan di sandbox lokal), tampilkan panelnya lewat kelas.
        panel_id = kolom.evaluate("e => (e.closest('.tab-pane')||{}).id || ''")
        tombol = p.locator(f'[data-bs-target="#{panel_id}"], a[href="#{panel_id}"]').first
        if panel_id and tombol.count():
            tombol.click()
        if not kolom.is_visible():
            kolom.evaluate("e => { const t = e.closest('.tab-pane'); document.querySelectorAll('.tab-pane')"
                           ".forEach(x => x.classList.remove('show', 'active')); t.classList.add('show', 'active'); }")
        kolom.fill('1')
        d.screenshot(p, keluaran, 'k1_control_center')
        form.locator('button[type="submit"]').first.click()
        p.wait_for_load_state('networkidle')
        tersimpan = SystemConfig.objects.get(pk=SystemConfig.get_solo().pk).idle_lock_menit
        return tersimpan == 1, f'idle_lock_menit di DB setelah simpan={tersimpan}; url={p.url}'
    uji('k1 Admin Control Center menyetel idle_lock_menit=1 (form update_system_config); nilai tersimpan',
        pg('admin'), k1)

    # ============================================================ k2, k3. overlay, sandi salah/benar
    def halaman_jam(peran, visit, step=1):
        page = lacak(ctx_(peran).new_page(), peran + '-jam')
        page.clock.install()
        buka(page, visit, step)
        return page

    def k2_k3():
        page = halaman_jam('dpjp', v, 1)
        atribut = page.get_attribute('[data-poli-root]', 'data-idle-menit')
        sebelum = page.locator('[data-kunci-lapisan]').is_visible()
        page.clock.fast_forward(65_000)
        page.wait_for_selector('[data-kunci-lapisan]', state='visible', timeout=5000)
        inert = page.evaluate(
            "() => Array.from(document.querySelector('[data-poli-root]').children)"
            ".filter(e => !e.hasAttribute('data-kunci-lapisan')).every(e => e.inert === true)")
        fokus = page.evaluate("() => document.activeElement && document.activeElement.hasAttribute('data-kunci-sandi')")
        d.screenshot(page, keluaran, 'k2_terkunci')
        ok2 = atribut == '1' and not sebelum and inert and fokus
        laporan.butir('k2 RME Bedah: data-idle-menit="1"; setelah fast_forward 65 s overlay tampil, isi inert, fokus di kolom sandi',
                      ok2, f'data-idle-menit={atribut!r}; overlay sebelum={sebelum}; isi inert={inert}; fokus di sandi={fokus}')
        # k3: sandi salah
        page.fill('[data-kunci-sandi]', 'sandi-salah-uji-xyz')
        page.click('[data-kunci-buka]')
        page.wait_for_selector('[data-kunci-galat]:not([hidden])', timeout=5000)
        pesan = rapat(page.inner_text('[data-kunci-galat]'))
        masih = page.locator('[data-kunci-lapisan]').is_visible()
        d.screenshot(page, keluaran, 'k3_sandi_salah')
        page.fill('[data-kunci-sandi]', sandi)
        page.click('[data-kunci-buka]')
        page.wait_for_selector('[data-kunci-lapisan]', state='hidden', timeout=5000)
        inert_sesudah = page.evaluate(
            "() => Array.from(document.querySelector('[data-poli-root]').children).some(e => e.inert === true)")
        d.screenshot(page, keluaran, 'k3_terbuka')
        laporan.butir('k3 Sandi salah: pesan galat dan tetap terkunci; sandi benar: terbuka, isi tidak inert lagi',
                      bool(pesan) and masih and not inert_sesudah,
                      f'pesan galat={pesan!r}; terkunci setelah sandi salah={masih}; inert setelah sandi benar={inert_sesudah}')
        page.close()
    try:
        k2_k3()
    except Exception as exc:  # noqa: BLE001
        laporan.butir('k2/k3 Kunci idle', False, f'Pengecualian {type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ""}')

    # ============================================================ k4. polling lencana tidak mereset timer
    def k4():
        page = halaman_jam('kepala', vk, 1)
        n_kunci = page.locator('[data-kunci-lapisan]').count()
        atribut = page.get_attribute('[data-poli-root]', 'data-idle-menit')
        n_lencana = page.locator('[data-peringatan-root]').count()
        permintaan = []
        page.on('request', lambda r: permintaan.append(r.url) if '/peringatan' in r.url else None)
        page.clock.fast_forward(31_000)  # polling 30 s berjalan, belum 60 s
        page.wait_for_timeout(800)
        n_poll = len([u for u in permintaan if 'hitung' in u])
        terkunci_awal = page.locator('[data-kunci-lapisan]').is_visible()
        page.clock.fast_forward(31_000)  # total 62 s tanpa aktivitas
        page.wait_for_selector('[data-kunci-lapisan]', state='visible', timeout=5000)
        d.screenshot(page, keluaran, 'k4_polling_tetap_terkunci')
        badge = page.inner_text('[data-peringatan-count]') if n_lencana else '(tanpa lencana)'
        page.close()
        ok = n_kunci == 1 and atribut == '1' and n_lencana == 1 and n_poll >= 1 and not terkunci_awal
        return ok, (f'pengguna Kepala Unit Bedah (DPJP kunjungan Bedah kedua) menerima lencana={n_lencana}, angka lencana={badge}; '
                    f'polling hitung setelah 31 s={n_poll}; terkunci pada 31 s={terkunci_awal}; '
                    f'overlay muncul pada 62 s=True')
    uji('k4 Pengguna penerima lencana: polling lencana tidak mereset timer (overlay tetap muncul)', pg('kepala'), k4)

    # ============================================================ k5. Poli Jantung tanpa kunci idle
    def k5():
        p = pg('dpjp_j')
        r = buka(p, vj, 1)
        html = p.content()
        n_atribut = p.locator('[data-idle-menit]').count()
        n_skrip = p.locator('script[src*="poli-kunci"]').count()
        n_lapisan = p.locator('[data-kunci-lapisan]').count()
        d.screenshot(p, keluaran, 'k5_jantung')
        ok = r.status == 200 and n_atribut == 0 and n_skrip == 0 and n_lapisan == 0 and 'poli-kunci' not in html
        return ok, f'HTTP {r.status}; [data-idle-menit]={n_atribut}; skrip poli-kunci={n_skrip}; lapisan kunci={n_lapisan}'
    uji('k5 Poli Jantung (idle_lock_menit=1): tanpa data-idle-menit dan tanpa poli-kunci.js', pg('dpjp_j'), k5)

    # ============================================================ k6. perangkat tidur (F1)
    def k6():
        page = halaman_jam('dpjp', v, 1)
        sebelum = page.locator('[data-kunci-lapisan]').is_visible()
        sekarang = page.evaluate('Date.now()')
        page.clock.set_system_time(sekarang + 120_000)  # Date maju tanpa memicu timer = perangkat tidur
        page.wait_for_timeout(300)
        belum = page.locator('[data-kunci-lapisan]').is_visible()
        page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_timeout(300)
        lewat_visibility = page.locator('[data-kunci-lapisan]').is_visible()
        d.screenshot(page, keluaran, 'k6_bangun_dari_tidur')
        page.close()
        # Tiap sinyal bangun sendiri cukup: pageshow dan focus.
        hasil = {}
        for nama, js in (('focus', "window.dispatchEvent(new Event('focus'))"),
                         ('pageshow', "window.dispatchEvent(new Event('pageshow'))")):
            pg2 = halaman_jam('dpjp', v, 1)
            t0 = pg2.evaluate('Date.now()')
            pg2.clock.set_system_time(t0 + 120_000)
            pg2.evaluate('() => { ' + js + ' }')
            pg2.wait_for_timeout(300)
            hasil[nama] = pg2.locator('[data-kunci-lapisan]').is_visible()
            pg2.close()
        ok = (not sebelum) and lewat_visibility and all(hasil.values())
        return ok, (f'overlay sebelum tidur={sebelum}; setelah Date maju 120 s tanpa sinyal={belum}; '
                    f'setelah visibilitychange={lewat_visibility}; focus={hasil["focus"]}; pageshow={hasil["pageshow"]}')
    uji('k6 Perangkat tidur (Date maju 2 menit tanpa timer berbunyi): visibilitychange/focus/pageshow mengunci seketika',
        pg('dpjp'), k6)

    # Kunci idle dimatikan agar halaman yang dibiarkan menunggu (jeda login, tunggu draf) tidak terkunci.
    cfg = SystemConfig.get_solo()
    cfg.idle_lock_menit = 0
    cfg.save()
    laporan.tambah_catatan('Setelah k5, idle_lock_menit dikembalikan ke 0 lewat ORM supaya butir lain tidak terkunci oleh waktu sungguhan.')

    # ============================================================ e2. panel eskalasi + u2 lebar
    def e2():
        p = pg('igd')
        url = f"{base}{reverse('pasien:peringatan_kritis')}"
        halaman.add(url.replace(base, ''))
        r = p.goto(url)
        p.wait_for_load_state('networkidle')
        teks_awal = p.inner_text('body')
        ada_a = 'Kalium kritis uji A' in teks_awal and 'Kalium kritis uji B' in teks_awal
        lebar = {}
        for w, t in ((375, 800), (768, 900), (1280, 900)):
            p.set_viewport_size({'width': w, 'height': t})
            lebar[w] = p.evaluate("() => ({s: document.documentElement.scrollWidth, c: document.documentElement.clientWidth})")
            d.screenshot(p, keluaran, f'u2_eskalasi_{w}')
        p.set_viewport_size({'width': 1280, 'height': 900})
        laporan.butir('u2a Lebar 375/768/1280: panel eskalasi tidak meluber',
                      all(x['s'] <= x['c'] for x in lebar.values()), f'scrollWidth/clientWidth: {lebar}')
        baris_a = p.locator('tr', has_text='Kalium kritis uji A')
        baris_a.locator('button[type="submit"]').click()
        p.wait_for_load_state('networkidle')
        teks = p.inner_text('body')
        d.screenshot(p, keluaran, 'e2_setelah_tindak_lanjut')
        order = OrderPenunjang.objects.get(pk=data['kritis'].pk)
        pencatat = order.critical_followup_by
        sec_antrean = p.locator('section[aria-labelledby="judulAntrean"]').inner_text()
        sec_riwayat = p.locator('section[aria-labelledby="judulRiwayat"]').inner_text()
        hilang = 'Kalium kritis uji A' not in sec_antrean and 'Kalium kritis uji B' in sec_antrean
        di_riwayat = 'Kalium kritis uji A' in sec_riwayat and 'Akun Uji uji.dokter.igd' in sec_riwayat
        pesan = 'Tindak lanjut nilai kritis dicatat' in teks
        ok = (r.status == 200 and ada_a and hilang and di_riwayat and pesan
              and order.critical_followup_at is not None and pencatat is not None
              and pencatat.username == 'uji.dokter.igd')
        return ok, (f'panel memuat order A dan B={ada_a}; setelah klik: A hilang dari antrean (B tetap)={hilang}; '
                    f'A di riwayat dengan pencatat={di_riwayat}; pesan sukses={pesan}; DB followup_by={getattr(pencatat, "username", None)}, '
                    f'followup_at terisi={order.critical_followup_at is not None}')
    uji('e2 Panel eskalasi memuat order; tombol tindak lanjut mencatat siapa/kapan, order hilang dari antrean',
        pg('igd'), e2)

    # ============================================================ t. TTE kanvas consent (Langkah 9, jadwal TERJADWAL)
    p = pg('dpjp')
    sel_form = 'form[data-poli-ibs-consent="BEDAH"]'
    jadwal = data['jadwal']
    url_ibs_cetak = f"{base}{reverse('pasien:ibs_consent_cetak', args=[vc.pk, 'BEDAH'])}"
    url_poli_cetak = f"{base}{reverse('pasien:poli_consent_cetak', args=[vc.pk])}"

    def gambar(page, nama):
        kanvas = page.locator(f'{sel_form} canvas[data-ttd-consent-kanvas="{nama}"]')
        kanvas.scroll_into_view_if_needed()
        kotak = kanvas.bounding_box()
        page.mouse.move(kotak['x'] + 30, kotak['y'] + 40)
        page.mouse.down()
        page.mouse.move(kotak['x'] + 120, kotak['y'] + 90, steps=6)
        page.mouse.move(kotak['x'] + 200, kotak['y'] + 50, steps=6)
        page.mouse.up()

    def isi_consent(page):
        page.fill(f'{sel_form} input[name="penandatangan_nama"]', 'Budi Uji Pasien')
        page.fill(f'{sel_form} input[name="saksi_nama"]', 'Sari Uji Saksi')
        page.select_option(f'{sel_form} select[name="ttd_penanda"]', 'PASIEN')

    def kirim_consent(page):
        with page.expect_request(lambda r: r.method == 'POST' and f'/consent/BEDAH/' in r.url) as info:
            page.click(f'{sel_form} button[type="submit"]')
        permintaan = info.value
        page.wait_for_load_state('networkidle')
        return permintaan.post_data or ''

    def jumlah_gambar(url):
        r = ctx_('dpjp').request.get(url)
        return r.status, r.text().count(PREFIKS_PNG)

    def t1():
        buka(p, vc, 9, kategori='operasi')
        n_form = p.locator(sel_form).count()
        n_pw = p.locator(f'{sel_form} canvas[data-ttd-consent-kanvas="pasien_wali"]').count()
        n_sk = p.locator(f'{sel_form} canvas[data-ttd-consent-kanvas="saksi"]').count()
        isi_consent(p)
        gambar(p, 'pasien_wali')
        gambar(p, 'saksi')
        d.screenshot(p, keluaran, 't1_kanvas_tergores')
        post = kirim_consent(p)
        consent = ConsentOperasi.objects.filter(jadwal=jadwal, jenis='BEDAH').first()
        penanda = sorted(TandaTanganConsent.objects.filter(consent=consent).values_list('penanda', flat=True)) if consent else []
        d.screenshot(p, keluaran, 't1_setelah_simpan')
        ok = (n_form == 1 and n_pw == 1 and n_sk == 1 and consent is not None and penanda == ['PASIEN', 'SAKSI']
              and 'ttd_pasien_wali=data%3Aimage%2Fpng' in post)
        return ok, (f'form BEDAH={n_form}; kanvas pasien_wali={n_pw}; kanvas saksi={n_sk}; consent tersimpan={consent is not None}; '
                    f'baris TandaTanganConsent={penanda}; post memuat data URL pasien={"ttd_pasien_wali=data%3Aimage%2Fpng" in post}')
    uji('t1 Langkah 9 jadwal TERJADWAL: dua kanvas digores, penanda PASIEN, consent disimpan beserta dua tanda tangan',
        p, t1)

    def t2():
        s1, n_ibs = jumlah_gambar(url_ibs_cetak)
        s2, n_poli = jumlah_gambar(url_poli_cetak)
        p.goto(url_ibs_cetak)
        p.wait_for_load_state('networkidle')
        halaman.add(url_ibs_cetak.replace(base, ''))
        d.screenshot(p, keluaran, 't2_cetak_ibs_bedah')
        return (s1 == 200 and n_ibs == 2 and s2 == 200 and n_poli == 0,
                f'cetak ibs BEDAH: HTTP {s1}, gambar data URL={n_ibs}; cetak poli umum: HTTP {s2}, gambar data URL={n_poli}')
    uji('t2 Cetak ibs BEDAH memuat dua gambar data:image/png; cetak consent poli umum tanpa gambar', p, t2)

    def t3():
        buka(p, vc, 9, kategori='operasi')
        isi_consent(p)
        gambar(p, 'pasien_wali')
        gambar(p, 'saksi')
        p.click(f'{sel_form} [data-ttd-consent-hapus="pasien_wali"]')
        kosong = p.evaluate(
            "(sel) => { const c = document.querySelector(sel + ' canvas[data-ttd-consent-kanvas=\"pasien_wali\"]');"
            " const px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;"
            " for (let i = 3; i < px.length; i += 4) if (px[i] !== 0) return false; return true; }", sel_form)
        post = kirim_consent(p)
        param = dict(item.split('=', 1) for item in post.split('&') if '=' in item)
        kosong_kirim = param.get('ttd_pasien_wali', 'ADA') == ''
        saksi_kirim = param.get('ttd_saksi', '').startswith('data%3Aimage')
        _, n = jumlah_gambar(url_ibs_cetak)
        return (kosong and kosong_kirim and saksi_kirim and n == 1,
                f'kanvas pasien_wali kosong setelah Hapus={kosong}; ttd_pasien_wali terkirim kosong={kosong_kirim}; '
                f'ttd_saksi terkirim berisi={saksi_kirim}; gambar di cetak ibs BEDAH={n}')
    uji('t3 Tombol hapus mengosongkan kanvas pasien_wali; input ttd_pasien_wali kosong saat submit', p, t3)

    def t4():
        buka(p, vc, 9, kategori='operasi')
        isi_consent(p)
        post = kirim_consent(p)
        param = dict(item.split('=', 1) for item in post.split('&') if '=' in item)
        _, n = jumlah_gambar(url_ibs_cetak)
        consent = ConsentOperasi.objects.get(jadwal=jadwal, jenis='BEDAH')
        n_baris = TandaTanganConsent.objects.filter(consent=consent).count()
        return (param.get('ttd_pasien_wali') == '' and param.get('ttd_saksi') == '' and n == 0 and n_baris == 0,
                f'ttd terkirim kosong (pasien={param.get("ttd_pasien_wali") == ""}, saksi={param.get("ttd_saksi") == ""}); '
                f'gambar di cetak={n}; baris TandaTanganConsent={n_baris}')
    uji('t4 Simpan ulang consent tanpa goresan: cetak BEDAH tidak lagi memuat gambar', p, t4)

    # ============================================================ r. cek rujukan
    def snapshot_rujukan():
        v_db = type(vc).objects.get(pk=vc.pk)
        return (v_db.rujukan_id, v_db.no_sep, RujukanBpjs.objects.count())

    def r1():
        buka(p, vc, 9)
        n_panel = p.locator('[data-poli-cek-rujukan]').count()
        p.fill('[data-poli-cek-rujukan-input]', NOMOR_SAH)
        with p.expect_response(lambda r: '/cek-rujukan/' in r.url) as info:
            p.click('[data-poli-cek-rujukan-tombol]')
        status = info.value.status
        p.wait_for_function(
            "(() => { const h = document.querySelector('[data-poli-cek-rujukan-hasil]');"
            " return h && h.textContent.trim() && !h.textContent.includes('Memeriksa'); })()", timeout=10000)
        hasil = rapat(p.inner_text('[data-poli-cek-rujukan-hasil]'))
        peran = p.get_attribute('[data-poli-cek-rujukan-hasil]', 'role')
        d.screenshot(p, keluaran, 'r1_hasil_simulasi')
        # Perawat juga melihat panel.
        pp = pg('perawat')
        buka(pp, vc, 9)
        n_perawat = pp.locator('[data-poli-cek-rujukan]').count()
        ok = (n_panel == 1 and status == 200 and peran == 'status' and 'Simulasi' in hasil and n_perawat == 1)
        return ok, f'panel DPJP={n_panel}; panel perawat={n_perawat}; HTTP {status}; role={peran}; hasil={hasil!r}'
    sebelum = snapshot_rujukan()
    uji('r1 Panel cek rujukan (simulasi lokal): nomor 19 alfanumerik, hasil role=status berisi pesan simulasi, tanpa 500', p, r1)

    def r2():
        buka(p, vc, 9)
        p.fill('[data-poli-cek-rujukan-input]', NOMOR_TIDAK_SAH)
        with p.expect_response(lambda r: '/cek-rujukan/' in r.url) as info:
            p.click('[data-poli-cek-rujukan-tombol]')
        status = info.value.status
        p.wait_for_function(
            "(() => { const h = document.querySelector('[data-poli-cek-rujukan-hasil]');"
            " return h && h.textContent.trim() && !h.textContent.includes('Memeriksa'); })()", timeout=10000)
        hasil = rapat(p.inner_text('[data-poli-cek-rujukan-hasil]'))
        d.screenshot(p, keluaran, 'r2_nomor_tidak_sah')
        return status == 400 and 'Nomor rujukan harus' in hasil, f'HTTP {status}; hasil={hasil!r}'
    uji('r2 Nomor tidak sah ("../Peserta/1"): HTTP 400 dengan pesan ramah di wilayah hasil', p, r2)

    def r3():
        sesudah = snapshot_rujukan()
        r = buka(pg('dpjp_j'), vj, 9)
        n_jantung = pg('dpjp_j').locator('[data-poli-cek-rujukan]').count()
        return (sebelum == sesudah and r.status == 200 and n_jantung == 0,
                f'(rujukan_id, no_sep, jumlah RujukanBpjs) sebelum={sebelum}, sesudah={sesudah}; Jantung HTTP {r.status}, panel={n_jantung}')
    uji('r3 Data kunjungan tidak berubah setelah cek rujukan; panel tidak ada di Poli Jantung', pg('dpjp_j'), r3)

    # ============================================================ u2b. lebar layar Langkah 9 (consent + kanvas)
    def u2b():
        hasil = {}
        for w, t in ((375, 800), (768, 900), (1280, 900)):
            p.set_viewport_size({'width': w, 'height': t})
            for kategori in ('tindak-lanjut', 'asuhan', 'terapi', 'edukasi', 'kontrol', 'operasi'):
                buka(p, vc, 9, kategori=kategori)
                hasil[f'{w} {kategori}'] = p.evaluate("""() => {
              const c = document.documentElement.clientWidth;
              const luber = Array.from(document.querySelectorAll('body *')).map(e => [e, e.getBoundingClientRect()])
                .filter(([e, r]) => r.width > 0 && r.right > c + 0.5 && getComputedStyle(e).position !== 'fixed')
                .slice(0, 6).map(([e, r]) => (e.tagName.toLowerCase() + (e.id ? '#' + e.id : '')
                  + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\\s+/).join('.') : '')
                  + ' kanan=' + Math.round(r.right) + ' lebar=' + Math.round(r.width)));
              return {s: document.documentElement.scrollWidth, c: c, luber: luber};
            }""")
            d.screenshot(p, keluaran, f'u2_langkah9_{w}')
        p.set_viewport_size({'width': 1280, 'height': 900})
        meluber = {k: x for k, x in hasil.items() if x['s'] > x['c']}
        return not meluber, f'diperiksa={list(hasil)}; meluber (scrollWidth, clientWidth, elemen)={meluber}'
    uji('u2b Lebar 375/768/1280: RME Bedah Langkah 9 (consent + kanvas) tidak meluber', p, u2b)

    # ============================================================ d. draf lokal (tambahan)
    def d1():
        hasil = {}
        for step in (1, 2, 3, 4, 5, 6, 7, 8, 9):
            buka(p, v, step)
            p.evaluate("""async () => {
              const db = await new Promise((ok, no) => { const r = indexedDB.open('poli-draf', 1);
                r.onupgradeneeded = () => r.result.createObjectStore('draf');
                r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
              await new Promise((ok, no) => { const tx = db.transaction('draf', 'readwrite');
                tx.objectStore('draf').clear(); tx.oncomplete = ok; tx.onerror = () => no(tx.error); });
              db.close(); }""")
            if not p.locator('#poli-step-form').count() or p.locator('[data-poli-readonly]').count():
                hasil[step] = 'form tidak ditulis (tidak ada atau hanya-baca)'
                continue
            ket = p.evaluate(JS_UBAH)
            if not (ket['radio'] or ket['ganda'] or ket['json'] or ket['cek']):
                hasil[step] = {'dilewati': 'tanpa radio/ganda/json', **ket}
                continue
            sebelum_ = p.evaluate(JS_SNAPSHOT)
            p.wait_for_timeout(2500)  # jeda draf 1 s + PBKDF2
            buka(p, v, step)
            p.wait_for_selector('[data-draf-lokal-tawaran]', timeout=8000)
            p.click('[data-draf-lokal-pulihkan]')
            p.wait_for_timeout(300)
            sesudah_ = p.evaluate(JS_SNAPSHOT)
            sama = sebelum_ == sesudah_
            hasil[step] = {'sama': sama, **ket}
            if not sama:
                selisih = [(a, b) for a, b in zip(sebelum_, sesudah_) if a != b][:4]
                hasil[step]['selisih'] = selisih
                d.screenshot(p, keluaran, f'd1_selisih_langkah{step}')
            else:
                d.screenshot(p, keluaran, f'd1_pulih_langkah{step}')
            p.evaluate("() => 0")
            # bersihkan rekaman supaya tidak menjadi tawaran di langkah lain
        diuji = {s: x for s, x in hasil.items() if isinstance(x, dict) and 'sama' in x}
        cakup = {k: sum(x[k] for x in diuji.values()) for k in ('radio', 'ganda', 'json', 'cek')}
        ok = bool(diuji) and all(x['sama'] for x in diuji.values())
        return ok, f'langkah teruji={sorted(diuji)}; cakupan (jumlah grup/field)={cakup}; rinci={hasil}'
    uji('d1 Pulihkan draf berisi grup radio, field bernama ganda, hidden data-poli-json: nilai kembali persis', p, d1)

    def d3():
        buka(p, v, 3)
        akar = p.evaluate("""() => { const r = document.querySelector('[data-poli-root][data-draf-kunci]');
          return r ? {kunci: r.getAttribute('data-draf-kunci'), cookie: document.cookie} : null; }""")
        n_jantung = (buka(pg('dpjp_j'), vj, 1), pg('dpjp_j').locator('[data-poli-root][data-draf-kunci]').count())[1]
        n_jantung_atribut = pg('dpjp_j').locator('[data-draf-kunci]').count()
        ada = akar is not None
        kuki_bersih = ada and akar['kunci'] not in akar['cookie'] and len(akar['kunci']) >= 20
        return (ada and kuki_bersih and n_jantung == 0 and n_jantung_atribut == 0,
                f'Bedah: akar[data-draf-kunci] ada={ada}, panjang kunci={len(akar["kunci"]) if ada else 0}, kunci di document.cookie={not kuki_bersih}; '
                f'Jantung: akar[data-draf-kunci]={n_jantung}, [data-draf-kunci]={n_jantung_atribut}')
    uji('d3 Akar [data-poli-root][data-draf-kunci] ada di Bedah dan tidak di Jantung; kunci tidak di document.cookie', p, d3)

    def d2():
        kunci = f'kunjungan:{v.pk}:langkah:3'
        hitung = """async (kunci) => { const db = await new Promise((ok, no) => { const r = indexedDB.open('poli-draf', 1);
          r.onupgradeneeded = () => r.result.createObjectStore('draf'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
          const n = await new Promise(ok => { const q = db.transaction('draf').objectStore('draf').count(kunci); q.onsuccess = () => ok(q.result); });
          db.close(); return n; }"""
        buka(p, v, 3)
        marker = 'LAMA' + uuid.uuid4().hex[:8]
        kolom = p.locator('#poli-step-form input[type="text"], #poli-step-form textarea').first
        kolom.fill(marker)
        p.wait_for_timeout(2500)
        n_awal = p.evaluate(hitung, kunci)
        # Logout (POST) lalu login lagi: sesi baru, kunci draf baru.
        r = ctx_('dpjp').request.post(f'{base}/accounts/logout/', headers={'X-CSRFToken': csrf('dpjp'), 'Referer': base + '/'},
                                      max_redirects=0)
        p.goto(f'{base}/accounts/login/')
        masuk_ulang(p, 'uji.dpjp.bedah')
        buka(p, v, 3)
        p.wait_for_timeout(1500)
        n_tawaran = p.locator('[data-draf-lokal-tawaran]').count()
        n_akhir = p.evaluate(hitung, kunci)
        d.screenshot(p, keluaran, 'd2_sesi_baru')
        return (n_awal == 1 and n_tawaran == 0 and n_akhir == 0,
                f'logout HTTP {r.status}; rekaman langkah 3 sebelum logout={n_awal}; tawaran setelah login baru={n_tawaran}; '
                f'rekaman langkah 3 setelah muat halaman={n_akhir}')
    uji('d2 Logout lalu login lagi: rekaman lama dihapus senyap, tanpa tawaran [data-draf-lokal-tawaran]', p, d2)

    # ============================================================ u1. galat JavaScript
    semua = []
    diharapkan = 0
    for peran, kol in pengumpul:
        for g in kol.galat:
            # r2 sengaja memicu HTTP 400; Chromium mencatatnya sebagai console.error sumber daya.
            if 'status of 400 (Bad Request)' in g and 'asesmen-poli' in g:
                diharapkan += 1
                continue
            semua.append(f'[{peran}] {g}')
    laporan.tambah_catatan(f'Console.error HTTP 400 yang diharapkan dari butir r2 (diabaikan): {diharapkan}')
    laporan.butir('u1 Galat konsol/pageerror di semua halaman yang dibuka', not semua,
                  f'{len(semua)} galat; halaman: {sorted(halaman)}; ' + ('; '.join(semua[:10]) or '0 galat'))
    laporan.tambah_catatan(f'Jumlah galat JavaScript: {len(semua)}')

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban penutup Fase 6 Poli Bedah', isi))
