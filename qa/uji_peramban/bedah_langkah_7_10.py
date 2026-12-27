"""Uji peramban Poli Bedah: alur inti pembenaran Langkah 7 sampai 10 sampai episode FINAL.

Berjalan di runner GitHub Actions dengan SQLite baru (``uji-peramban.yml``). Semua data dummy dibuat
lewat ORM dan perintah manajemen; sandi acak lewat env lalu di-pop, tidak pernah dicetak.

Perawat dan DPJP menjalani Langkah 7 sampai 10, termasuk satu persetujuan tindakan bertanda tangan di
layar dan satu CPPT yang disimpan sebagai draf, ditandatangani, lalu diverifikasi.

Kelompok butir: l (login), 7 sampai 10 (langkah), u (tata letak dan galat).
"""
import io
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
FORM = '#poli-step-form'
PENANDA = 'RAHASIA-UJI'
NAMA_UTAMA = 'Pasien Uji Tujuh Utama'
RM_UTAMA = 'UJI710-UTAMA'
LAHIR = '1980-02-02'
KATEGORI = ('tindak-lanjut', 'asuhan', 'terapi', 'edukasi', 'kontrol', 'operasi')
LUKA = 'perawatan-luka-sederhana'
INSISI = 'insisi-drainase-abses'
TTV = {'ttv_sistole': 118, 'ttv_diastole': 76, 'ttv_nadi': 82, 'ttv_rr': 19, 'ttv_suhu': 36.7,
       'ttv_spo2': 98}

#: Kontrol yang terlihat di bawah 48 x 48 px atau tanpa label.
JS_KONTROL = """() => {
  const akar = document.querySelector('[data-poli-root]') || document.querySelector('[data-cppt-antrean]')?.closest('.container-fluid')
    || document.querySelector('#ct-ttd') || document.body;
  const tampak = el => el.getClientRects().length && !el.closest('[hidden]') && getComputedStyle(el).visibility !== 'hidden';
  const sebut = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.name ? '[' + el.name + ']' : '')
    + ' "' + (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 40) + '"';
  const kecil = [], tanpaLabel = [];
  akar.querySelectorAll('button, select, textarea, input:not([type=hidden]):not([type=file]), a.btn, summary').forEach(el => {
    if (!tampak(el)) return;
    const centang = el.type === 'checkbox' || el.type === 'radio';
    const sasaran = centang ? (el.closest('label') || el) : el;
    const r = sasaran.getBoundingClientRect();
    if (r.height < 47.5 || r.width < 47.5) kecil.push(sebut(el) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
    const berlabel = el.tagName === 'BUTTON' || el.tagName === 'SUMMARY' || el.tagName === 'A'
      ? (el.textContent || el.getAttribute('aria-label') || '').trim()
      : (el.labels && el.labels.length) || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.title;
    if (!berlabel) tanpaLabel.push(sebut(el));
  });
  return {kecil, tanpaLabel};
}"""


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

    def __call__(self, nama, page, fungsi):
        try:
            ok, obs = fungsi()
        except Exception as exc:  # noqa: BLE001
            baris = str(exc).strip().splitlines()
            ok, obs = False, f'Pengecualian {type(exc).__name__}: {" / ".join(baris[:4])}'
        if not ok and page is not None:
            self.n_gagal += 1
            try:
                d.screenshot(page, self.keluaran, f'gagal_{self.n_gagal:02d}')
                obs += f' [url={page.url}; gagal_{self.n_gagal:02d}.png]'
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
    from klinis.models import MasterIcd10, Pemetaan3S, SdkiDiagnosis, SikiIntervensi, SlkiLuaran
    from pasien.models import IgdAssessmentWorkflow, KunjunganPasien, Pasien, PenugasanDpjpEpisode
    from pasien.services.igd_assessment_workflow import save_step
    from pasien.tests_bedah_langkah9_lapis23 import beri_kewenangan

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi

    def unit(kode, nama, parent=None, level=3):
        return UnitKerja.objects.get_or_create(
            code=kode, defaults={'name': nama, 'level': level, 'parent': parent})[0]

    unit_b = unit('POLI-BEDAH', 'Poliklinik Spesialis Bedah')
    unit_lab = unit('LAB-BDRS', 'Laboratorium')
    unit('RAD', 'Radiologi')
    unit('PATOLOGI-MIKRO', 'Patologi')
    unit('KSM-PD', 'KSM Penyakit Dalam')
    unit('KSM-ANESTESI', 'KSM Anestesi')
    unit('BANK-DARAH-BDRS', 'Bank Darah', unit_lab, level=4)
    unit('HEMA', 'Hematologi', unit('INST-LAB', 'Instalasi Laboratorium'))
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')

    def akun(username, profesi):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': 'STAF_NAKES', 'profesi': profesi, 'unit_kerja': unit_b,
                              'full_name': f'Akun Uji {username}'})
        return u

    admin = User.objects.create_superuser('uji.super', password=sandi)
    perawat = akun('uji.ners.bedah', 'PERAWAT')
    peninjau = akun('uji.peninjau.bedah', 'DOKTER_SPESIALIS')

    for nama, args, opsi in (
            ('seed_master_idnt', (), {}), ('seed_master_drp', (), {}), ('seed_katalog_klinis', (), {}),
            ('seed_poli_bedah_penunjang', (), {'reviewer': peninjau.username, 'verbosity': 0}),
            ('seed_icd9_poli_bedah', (), {}), ('seed_tindakan_poli_bedah', (), {})):
        call_command(nama, *args, stdout=io.StringIO(), stderr=io.StringIO(), **opsi)
    for kode, nama in (('K40.9', 'Hernia inguinalis unilateral tanpa obstruksi'),
                       ('K40.3', 'Hernia inguinalis unilateral dengan obstruksi')):
        MasterIcd10.objects.get_or_create(kode=kode, defaults={'nama': nama})
    for sdki, slki, siki in (
            (('D.0077', 'Nyeri Akut'), ('L.08066', 'Tingkat Nyeri'), ('I.08238', 'Manajemen Nyeri')),
            (('D.0142', 'Risiko Infeksi'), ('L.14137', 'Tingkat Infeksi'), ('I.14539', 'Pencegahan Infeksi'))):
        Pemetaan3S.objects.get_or_create(
            sdki=SdkiDiagnosis.objects.get_or_create(kode=sdki[0], defaults={'nama': sdki[1]})[0],
            slki=SlkiLuaran.objects.get_or_create(kode=slki[0], defaults={'nama': slki[1]})[0],
            siki=SikiIntervensi.objects.get_or_create(kode=siki[0], defaults={'nama': siki[1]})[0],
            defaults={'prioritas': 1})
    # Nurse dan DPJP punya kewenangan CPPT; DPJP juga boleh memverifikasi.
    beri_kewenangan(perawat, admin, keluarga='KEPERAWATAN_KEBIDANAN', kode_profesi='PRW-UJI')
    beri_kewenangan(dpjp, admin, keluarga='MEDIS', kode_profesi='DOK-UJI', verifikasi=True)

    hari = timezone.localdate()

    def kunjungan(no_rm, nama, nomor):
        pasien = Pasien.objects.create(no_rm=no_rm, nama_lengkap=nama, tanggal_lahir=LAHIR, jenis_kelamin='L')
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=nomor, jenis_kunjungan='RAJAL', tanggal_masuk=timezone.now(),
            unit_kerja=unit_b, poliklinik='POLI_BEDAH', penjamin='UMUM', dpjp='dr. Uji DPJP Bedah, Sp.B')
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dpjp, unit=unit_b, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timedelta(days=30), is_active=True, source_version='UJI-CI-710',
            assigned_by=admin)
        return v

    def simpan(v, langkah, payload, user):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v).first()
        return save_step(v.pk, user, langkah, payload, wf.version if wf else 0, service_line=BEDAH)

    def pengkajian(v):
        simpan(v, 2, {'alur_awal_bedah': 'LANJUT_POLI'}, perawat)
        simpan(v, 3, {'anamnesis_rps': f'Benjolan lipat paha {PENANDA}.', 'alergi_status_bedah': 'TIDAK_ADA'},
               perawat)
        simpan(v, 4, dict(TTV), perawat)
        simpan(v, 5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'}, perawat)
        simpan(v, 6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, perawat)

    utama = kunjungan(RM_UTAMA, NAMA_UTAMA, 'UJI710-001')
    pengkajian(utama)
    return {'sandi': sandi, 'utama': utama}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from pasien.models import (CPPT, AsuhanPpa, DiagnosisKunjungan, IgdAssessmentWorkflow, OrderPenunjang,
                               UsulanOrderPenunjang)
    from pasien.tindakan_models import ConsentTindakanPoli, TindakanBedahPoli

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data()
    sandi, v = data['sandi'], data['utama']

    galat, galat_5xx, halaman = {}, [], {}
    n_login = [0]

    def lacak(peran, page):
        galat.setdefault(peran, []).append(d.PengumpulGalat(page))
        page.on('response', lambda r: galat_5xx.append(f'[{peran}] {r.status} {r.url}') if r.status >= 500 else None)
        page.on('dialog', lambda dlg: dlg.accept())
        return page

    def masuk(peran, username):
        ctx = browser.new_context(viewport={'width': 1366, 'height': 900})
        ctx.set_default_timeout(15000)
        page = lacak(peran, ctx.new_page())
        # Login dibatasi 8 request per menit per IP (GET+POST = 2): jeda 62 detik setiap tiga login.
        if n_login[0] and n_login[0] % 3 == 0:
            time.sleep(62)
        n_login[0] += 1
        if '/accounts/login' in d.login(page, username, sandi, base):
            raise RuntimeError(f'login {username} gagal')
        halaman[peran] = page

    @contextmanager
    def tolakan(peran):
        """Penolakan yang disengaja memunculkan galat konsol 4xx; hanya itu yang diabaikan."""
        awal = [len(k.galat) for k in galat[peran]]
        yield
        halaman[peran].wait_for_timeout(300)
        for kumpul, n in zip(galat[peran], awal):
            kumpul.galat[n:] = [g for g in kumpul.galat[n:] if not re.search(r'status of 4\d\d', g)]

    def alamat(visit, step, lapis=None, kategori=None):
        url = f"{base}{reverse('pasien:poli_workflow', args=[visit.pk])}?step={step}"
        url += f'&lapis={lapis}' if lapis else ''
        return url + (f'&kategori={kategori}' if kategori else '')

    def buka(peran, visit, step, lapis=None, kategori=None):
        page = halaman[peran]
        page.goto(alamat(visit, step, lapis, kategori))
        page.wait_for_load_state('networkidle')
        return page

    def simpan_langkah(page):
        page.click(f'{FORM} button[type="submit"]')
        page.wait_for_function("""() => { const n = document.querySelector('#poli-step-form [data-poli-status]');
            return n && n.textContent.trim() && !n.textContent.includes('Menyimpan'); }""")
        return rapat(page.locator(f'{FORM} [data-poli-status]').inner_text())

    def tunggu_teks(page, pemilih, pola):
        page.wait_for_function(
            '([s, p]) => { const n = document.querySelector(s); return !!n && new RegExp(p).test(n.textContent); }',
            arg=[pemilih, pola])
        return rapat(page.locator(pemilih).first.inner_text())

    def gores(page, pemilih):
        kanvas = page.locator(pemilih)
        kanvas.scroll_into_view_if_needed()
        k = kanvas.bounding_box()
        page.mouse.move(k['x'] + k['width'] * 0.15, k['y'] + k['height'] * 0.6)
        page.mouse.down()
        page.mouse.move(k['x'] + k['width'] * 0.45, k['y'] + k['height'] * 0.3, steps=6)
        page.mouse.move(k['x'] + k['width'] * 0.8, k['y'] + k['height'] * 0.7, steps=6)
        page.mouse.up()

    def draf(visit):
        return IgdAssessmentWorkflow.objects.get(kunjungan=visit).draft_payload

    gagal = []
    for peran, username in (('perawat', 'uji.ners.bedah'), ('dpjp', 'uji.dpjp.bedah')):
        try:
            masuk(peran, username)
        except Exception as exc:  # noqa: BLE001
            gagal.append(f'{peran}: {type(exc).__name__}: {exc}')
    laporan.butir('l1 Login perawat dan DPJP',
                  not gagal, '; '.join(gagal) or 'semua berhasil')
    pr, dr = halaman['perawat'], halaman['dpjp']

    # ================================================================ Langkah 7
    def usulkan(urutan):
        """Perawat memilih pemeriksaan laboratorium ke-``urutan`` dari katalog lalu mengusulkannya."""
        page = buka('perawat', v, 7, '1')
        kotak = '[data-poli-katalog][data-poli-katalog-kategori="LABORATORIUM"]'

        def pilih(bagian, ke=1):
            s = f'{kotak} {bagian}'
            page.wait_for_function('(s) => { const n = document.querySelector(s); return n && !n.disabled && n.options.length > 1; }',
                                   arg=s)
            jumlah = page.locator(f'{s} option').count()
            page.select_option(s, page.locator(f'{s} option').nth(min(ke, jumlah - 1)).get_attribute('value'))

        page.wait_for_function('(s) => { const n = document.querySelector(s); return n && Array.from(n.querySelectorAll("select")).some(x => !x.disabled); }',
                               arg=kotak)
        if page.locator(f'{kotak} [data-poli-tingkat]').is_visible():
            pilih('[data-poli-katalog-kelompok]')
        pilih('[data-poli-katalog-sub]')
        pilih('[data-poli-katalog-item]', urutan)
        nama = rapat(page.locator('[data-poli-cart-list] .pj-cart__nama').inner_text())
        page.fill('[data-poli-cart-list] textarea', f'Persiapan tindakan {PENANDA}')
        spesimen = page.locator('[data-poli-cart-list] input[type="text"]')
        if spesimen.count():
            spesimen.fill('Darah')
        with page.expect_navigation():
            page.click('[data-poli-order-submit]')
        page.wait_for_load_state('networkidle')
        return page, nama

    def l7a():
        page = buka('perawat', v, 7, '1')
        lab = '[data-poli-katalog][data-poli-katalog-kategori="LABORATORIUM"]'
        lapis1 = page.locator(lab).is_visible() and not page.locator('[data-poli-bundle]').first.is_visible() \
            and not page.locator('#poli-penunjang-kategori').is_visible()
        page.click('[data-poli-layer-mode="L12"]')
        lapis12 = page.locator('[data-poli-bundle]').first.is_visible() \
            and page.locator('#poli-penunjang-kategori').is_visible() and page.locator(lab).is_visible()
        return lapis1 and lapis12, f'Lapis 1 hanya laboratorium={lapis1}; Lapis 1+2 menambah paket dan kategori lain={lapis12}'
    uji('7a Perawat Langkah 7: Lapis 1 hanya order laboratorium, Lapis 1 + 2 membuka paket dan kategori lain', pr, l7a)

    def l7b():
        page, nama = usulkan(1)
        daftar = rapat(page.locator('[data-poli-usulan]').inner_text())
        n_order = OrderPenunjang.objects.filter(kunjungan=v).count()
        return ('Menunggu' in daftar and nama in daftar and n_order == 0,
                f'usulan "{nama}" tampil menunggu={"Menunggu" in daftar}; order di basis data={n_order}')
    uji('7b Perawat mengusulkan order: tampil menunggu DPJP, belum ada order atau tagihan', pr, l7b)

    def l7c():
        page = buka('dpjp', v, 7, '12')
        with page.expect_navigation():
            page.click('[data-poli-usulan] button:has-text("Setujui dan kirim order")')
        page.wait_for_load_state('networkidle')
        n_order = OrderPenunjang.objects.filter(kunjungan=v).exclude(status='BATAL').count()
        status = list(UsulanOrderPenunjang.objects.filter(kunjungan=v).values_list('status', flat=True))
        tabel = rapat(page.locator('.pj-penunjang__table').first.inner_text())
        return (n_order == 1 and 'DISETUJUI' in status and 'Order:' in tabel,
                f'order aktif={n_order}; status usulan={status}; tabel order memuat baris={"Order:" in tabel}')
    uji('7c DPJP menyetujui usulan: order terkirim dan tampil pada tabel', dr, l7c)

    def l7d():
        page = buka('dpjp', v, 7, '12')
        page.select_option(f'{FORM} [name="status_radiologi_bedah"]', 'BELUM_DIORDER')
        status = simpan_langkah(page)
        nilai = (draf(v).get('7') or {}).get('status_radiologi_bedah')
        return nilai == 'BELUM_DIORDER', f'{status}; tersimpan={nilai}'
    uji('7d DPJP mencatat status penunjang dan menyimpan Langkah 7', dr, l7d)

    # ================================================================ Langkah 8
    def l8a():
        page = buka('dpjp', v, 8, '123')
        catatan = '[data-l8-form="PERAWAT"] [data-l8-kunci="data_mayor"]'
        page.click('[data-l8-tab="PERAWAT"]')
        page.fill(catatan, 'Isian yang belum disimpan')
        page.select_option(f'{FORM} [name="diagnosis_utama_bedah"]', 'HERNIA')
        page.select_option(f'{FORM} [name="lateralitas_diagnosis"]', 'KANAN')
        page.select_option(f'{FORM} [name="status_kepastian_diagnosis"]', 'DIAGNOSIS_KERJA')
        page.select_option(f'{FORM} [name="klasifikasi_urgensi_bedah"]', 'BEDAH_MINOR')
        sebelum = page.locator('[data-poli-urgensi-kosong]').count()
        page.evaluate('window.__tanpaMuatUlang = 1')
        status = simpan_langkah(page)
        page.wait_for_selector('[data-poli-urgensi-label]')
        label = rapat(page.locator('[data-poli-urgensi-label]').inner_text())
        utuh = page.evaluate('window.__tanpaMuatUlang === 1')
        tetap = page.input_value(catatan)
        page.fill(catatan, '')
        return ('Tersimpan' in status and sebelum == 1 and 'Bedah Minor' in label and utuh
                and tetap == 'Isian yang belum disimpan',
                f'{status}; klasifikasi pada panel="{label}"; tanpa muat ulang={utuh}; isian asuhan tetap="{tetap}"')
    uji('8a DPJP menyimpan diagnosis dan klasifikasi: panel alur ikut tanpa muat ulang, isian lain tetap', dr, l8a)

    def l8b():
        page = buka('dpjp', v, 8, '123')
        page.fill('#l8-dx-utama-kode', 'K40.9')
        page.click('[data-l8-dx-tambah="utama"] [data-l8-dx-tombol]')
        page.wait_for_function('() => (document.querySelector("[data-l8-dx-utama]") || {}).textContent?.includes("K40.9")')
        dx = DiagnosisKunjungan.objects.filter(kunjungan=v, active=True, is_primary=True).first()
        tampil = rapat(page.locator('[data-l8-dx-utama]').inner_text())
        return bool(dx) and dx.kode == 'K40.9', f'tercatat="{tampil}"'
    uji('8b DPJP menetapkan diagnosis utama ICD-10', dr, l8b)

    def asuhan(peran, profesi):
        page = buka(peran, v, 8, '12')
        page.click(f'[data-l8-tab="{profesi}"]')
        return page, f'[data-l8-form="{profesi}"]'

    def simpan_asuhan(page, form):
        page.click(f'{form} [data-l8-simpan]')
        page.wait_for_function('(s) => { const n = document.querySelector(s); return n && n.textContent.trim() && !n.textContent.includes("Menyimpan"); }',
                               arg=f'{form} [data-l8-status]')
        return rapat(page.locator(f'{form} [data-l8-status]').inner_text())

    def kartu(profesi):
        return AsuhanPpa.objects.filter(kunjungan=v, profesi=profesi, active=True)

    def l8c():
        page, form = asuhan('perawat', 'PERAWAT')
        page.fill(f'{form} [data-l8-kunci="diagnosis"]', 'D.0077')
        page.press(f'{form} [data-l8-kunci="diagnosis"]', 'Tab')
        page.click(f'{form} [data-l8-usulan="slki"] [data-l8-pakai] >> nth=0')
        page.click(f'{form} [data-l8-usulan="siki"] [data-l8-pakai] >> nth=0')
        page.select_option(f'{form} [data-l8-kunci="ekspektasi"]', 'MENURUN')
        page.fill(f'{form} [data-l8-kunci="target_waktu"]', '2 x 24 jam')
        for jenis in page.locator(f'{form} [data-l8-siki-jenis]').all():
            jenis.select_option('OBSERVASI')
        status = simpan_asuhan(page, form)
        page.wait_for_selector('[data-l8-daftar="PERAWAT"] [data-l8-butir]')
        kode = list(kartu('PERAWAT').values_list('kode', flat=True))
        return kode == ['D.0077'] and 'tersimpan' in status, f'{status}; diagnosis keperawatan={kode}'
    uji('8c Perawat menyimpan diagnosis keperawatan dengan usulan luaran dan intervensi 3S', pr, l8c)

    # ================================================================ Langkah 9, perawat
    def l9a():
        page = buka('perawat', v, 9, '123')
        blok = f'details[data-poli-tindakan-master="{LUKA}"]'
        page.click(f'{blok} summary')
        page.select_option(f'{blok} [name="pelaksana"]', 'PERAWAT')
        if page.locator(f'{blok} [name="sisi"]').count():
            page.select_option(f'{blok} [name="sisi"]', index=1)
            page.fill(f'{blok} [name="regio"]', 'Lipat paha')
        icd9 = page.locator(f'{blok} select[name="kode_icd9"]')
        if icd9.count() and not icd9.input_value():
            icd9.select_option(index=1)
        with page.expect_navigation():
            page.click(f'{blok} button[type="submit"]')
        page.wait_for_load_state('networkidle')
        n = TindakanBedahPoli.objects.filter(kunjungan=v, master__kode=LUKA).count()
        baris = page.locator('[data-poli-tindakan-baris]').count()
        pesan = ' | '.join(rapat(a) for a in page.locator('.alert').all_inner_texts())
        return (n == 1 and baris == 1,
                f'tindakan tercatat={n}; baris pada tabel={baris}; pesan="{potong(pesan, 160)}"')
    uji('9a Perawat mencatat perawatan luka (tindakan tidak invasif)', pr, l9a)

    cppt = '[data-poli-cppt-form]'
    penanda_s = f'Keluhan nyeri luka {PENANDA}'

    def l9b():
        page = buka('perawat', v, 9, '12')
        if not page.input_value('#poli-cppt-service'):
            page.select_option('#poli-cppt-service', index=1)
        page.fill('#poli-cppt-subjektif', penanda_s)
        page.fill('#poli-cppt-objektif', 'Balutan bersih.')
        page.fill('#poli-cppt-asesmen', 'Nyeri akut terkendali.')
        page.fill('#poli-cppt-plan', 'Rawat luka dan edukasi.')
        page.click(f'{cppt} [data-cppt-save]')
        simpan = tunggu_teks(page, f'{cppt} [data-poli-status]', 'tersimpan|gagal|ditolak')
        page.reload()
        page.wait_for_load_state('networkidle')
        page.fill('#poli-cppt-subjektif', '')
        page.click('[data-cppt-lanjut]')
        lanjut = page.input_value('#poli-cppt-subjektif') == penanda_s \
            and page.input_value('#poli-cppt-plan') == 'Rawat luka dan edukasi.'
        page.click(f'{cppt} [data-cppt-type-signature]')
        page.check(f'{cppt} [data-cppt-credential]')
        page.click(f'{cppt} [data-cppt-sign]')
        page.wait_for_selector('[data-cppt-status="MENUNGGU"]')
        page.wait_for_load_state('networkidle')
        mundur = rapat(page.locator('[data-cppt-countdown]').first.inner_text())
        n = CPPT.objects.filter(kunjungan=v).count()
        return (lanjut and 'sisa 23 jam' in mundur and n == 1,
                f'{simpan} | Lanjutkan draf mengisi kembali={lanjut}; hitung mundur="{mundur}"; jumlah catatan={n}')
    uji('9b CPPT perawat: simpan draf, lanjutkan draf, tanda tangan, hitung mundur 24 jam tampil', pr, l9b)

    # ================================================================ Langkah 9, DPJP
    def edukasi(page):
        page.locator(f'{FORM} input[name="edukasi_topik_bedah"]').first.check()
        page.locator(f'{FORM} input[name="edukasi_metode_bedah"]').first.check()
        page.select_option(f'{FORM} [name="edukasi_teachback_bedah"]', index=1)
        page.fill(f'{FORM} [name="edukasi_penerima"]', 'Keluarga Uji')
        page.fill(f'{FORM} [name="edukasi_hubungan"]', 'Anak')
        gores(page, '[data-ttd-kanvas="penerima"]')
        gores(page, '[data-ttd-kanvas="edukator"]')

    def l9c():
        page = buka('dpjp', v, 9, '12', 'edukasi')
        edukasi(page)
        jawaban = []
        page.on('response', lambda r: jawaban.append((r.url, r.status))
                if r.request.method == 'POST' and ('/draft/' in r.url or '/edukasi/ekspor/' in r.url) else None)
        page.click(f'{FORM} button[type="submit"]')
        page.click('[data-ttd-ekspor]')
        page.wait_for_selector('[data-ttd-status] a')
        draf_status = [s for u, s in jawaban if '/draft/' in u]
        ekspor = [s for u, s in jawaban if '/edukasi/ekspor/' in u]
        return (bool(draf_status) and set(draf_status) == {200} and ekspor == [200],
                f'jawaban simpan={draf_status}; jawaban ekspor={ekspor}')
    uji('9c Simpan Langkah 9 lalu Ekspor ditekan berurutan: tidak ada konflik versi, PDF edukasi dibuat', dr, l9c)

    def l9d():
        page = buka('dpjp', v, 9, '12', 'tindak-lanjut')
        page.select_option(f'{FORM} [name="rencana_tindak_lanjut_bedah"]', 'RAJAL_KONTROL_LUKA')
        status = simpan_langkah(page)
        nilai = (draf(v).get('9') or {}).get('rencana_tindak_lanjut_bedah')
        return nilai == 'RAJAL_KONTROL_LUKA', f'{status}; tersimpan={nilai}'
    uji('9d DPJP menyimpan rencana tindak lanjut', dr, l9d)

    def l9e():
        page = buka('dpjp', v, 9, '123')
        page.click(f'details[data-poli-tindakan-master="{INSISI}"] summary')
        blok = page.locator(f'[data-poli-consent-master="{INSISI}"]')
        blok.wait_for()
        href = blok.locator('a', has_text='Cetak persetujuan').get_attribute('href')
        kertas = lacak('dpjp', dr.context.new_page())
        try:
            kertas.goto(base + href)
            kertas.fill('#ct-tujuan', 'Mengeluarkan nanah (uji).')
            kertas.fill('#ct-risiko', 'Perdarahan dan nyeri (uji).')
            kertas.fill('#ct-pemberi', 'Wali Uji')
            kertas.select_option('#ct-penanda', 'WALI')
            kertas.fill('#ct-hubungan', 'Anak')
            kertas.fill('#ct-saksi', 'Saksi Uji')
            for nama in ('pasien_wali', 'saksi', 'dokter'):
                gores(kertas, f'[data-ttd-consent-kanvas="{nama}"]')
            with kertas.expect_navigation():
                kertas.click('#ct-ttd button[type="submit"]')
            isi_halaman = rapat(kertas.inner_text('body'))
            gambar = kertas.locator('.ttd img').count()
        finally:
            kertas.close()
        n = ConsentTindakanPoli.objects.filter(kunjungan=v).count()
        return (n == 1 and gambar == 3 and 'Ditandatangani di layar' in isi_halaman,
                f'persetujuan tersimpan={n}; gambar tanda tangan={gambar}')
    uji('9e DPJP: persetujuan tindakan ditandatangani di layar (wali, saksi, dokter)', dr, l9e)

    # ================================================================ Langkah 10
    def l10a():
        page = buka('perawat', v, 10, '1')
        page.click('[data-l10-ambil-ttv]')
        pesan = rapat(page.locator('[data-l10-ttv-status]').inner_text())
        terisi = {k: page.input_value(f'{FORM} [name="ttv_pulang_{k[4:]}"]') for k in TTV}
        sama = all(float(terisi[k]) == float(TTV[k]) for k in TTV)
        dx = page.locator(f'{FORM} [name="disposisi_bedah"]')
        terkunci = dx.count() == 0 or dx.is_disabled()
        status = simpan_langkah(page)
        akhir = tunggu_teks(page, '[data-l10-ttv-status]', 'tersimpan')
        nilai = (draf(v).get('10') or {})
        return (sama and terkunci and 'belum disimpan' in pesan and nilai.get('ttv_pulang_rr') == TTV['ttv_rr'],
                f'{pesan} | {status} | {akhir}; TTV sama dengan Langkah 4={sama}; disposisi terkunci bagi perawat={terkunci}')
    uji('10a Perawat mengambil TTV terakhir sebagai TTV akhir; disposisi tidak dapat diubah perawat', pr, l10a)

    def l10b():
        page = buka('dpjp', v, 10, '12')
        for nama, nilai in (('kondisi_akhir_bedah', 'STABIL_MEMBAIK'), ('respons_tindakan_bedah', 'BAIK_SELESAI'),
                            ('stabil_disposisi_bedah', 'YA'), ('disposisi_bedah', 'PULANG'),
                            ('insiden_mutu_bedah', 'TIDAK_ADA')):
            page.select_option(f'{FORM} [name="{nama}"]', nilai)
        status = simpan_langkah(page)
        tersimpan = (draf(v).get('10') or {}).get('disposisi_bedah')
        return tersimpan == 'PULANG', f'{status}; disposisi tersimpan={tersimpan}'
    uji('10b DPJP mengisi kondisi akhir dan disposisi lalu menyimpan Langkah 10', dr, l10b)

    # ================================================================ u tata letak (sebelum finalisasi)
    def daftar_layar():
        yield 'perawat', alamat(v, 7, '12')
        yield 'perawat', alamat(v, 8, '12')
        yield 'perawat', alamat(v, 9, '123')
        yield 'perawat', alamat(v, 10, '12')
        yield 'dpjp', alamat(v, 7, '12')
        yield 'dpjp', alamat(v, 8, '123')
        for kategori in KATEGORI:
            yield 'dpjp', alamat(v, 9, '123', kategori)
        yield 'dpjp', alamat(v, 10, '12')
        yield 'dpjp', base + reverse('pasien:poli_verifikasi_cppt')
        yield 'dpjp', base + reverse('pasien:poli_consent_cetak', args=[v.pk]) + f'?tindakan={INSISI}&jenis=penolakan'

    geser, kecil, tanpa_label, n_layar = [], {}, set(), [0]

    def periksa_layar():
        for peran, url in daftar_layar():
            page = halaman[peran]
            for lebar in (375, 1366):
                page.set_viewport_size({'width': lebar, 'height': 900})
                page.goto(url)
                page.wait_for_load_state('networkidle')
                n_layar[0] += 1
                lebih = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                nama = url.replace(base, '')
                if lebih > 0:
                    geser.append(f'{peran} {lebar}px {nama}: {lebih}px')
                if lebar == 375:
                    hasil = page.evaluate(JS_KONTROL)
                    for teks in hasil['kecil']:
                        kecil.setdefault(teks, f'{peran} {nama}')
                    tanpa_label.update(hasil['tanpaLabel'])
        return not geser, f'layar diperiksa={n_layar[0]}; bergulir mendatar={geser[:6] or "tidak ada"}'
    uji('u1 Lebar 375 px dan 1366 px tanpa gulir mendatar pada Langkah 7 sampai 10, antrean, dan persetujuan',
        None, periksa_layar)
    laporan.butir('u2 Kontrol pada layar 375 px berukuran minimal 48 x 48 px dan berlabel',
                  n_layar[0] > 0 and not kecil and not tanpa_label,
                  f'di bawah 48 px={len(kecil)}: {"; ".join(f"{k} ({w})" for k, w in list(kecil.items())[:30])}; '
                  f'tanpa label={sorted(tanpa_label)[:8] or "tidak ada"}')

    # ================================================================ penutupan episode
    def l10c():
        page = buka('dpjp', v, 10, '12')
        with tolakan('dpjp'):
            page.click('[data-poli-action="finalize"]')
            page.wait_for_selector('[data-poli-galat-penutupan]:not([hidden]) li')
        daftar = rapat(page.locator('[data-poli-galat-penutupan]').inner_text())
        page.click('[data-poli-galat-penutupan] a:has-text("menunggu verifikasi DPJP")')
        page.wait_for_load_state('networkidle')
        tombol = page.locator('[data-poli-verify]').is_visible()
        return ('menunggu verifikasi DPJP' in daftar and tombol,
                f'daftar penolakan="{potong(daftar, 250)}"; tautan membuka catatan dengan tombol verifikasi={tombol}')
    uji('10c Finalisasi ditolak selagi CPPT menunggu verifikasi; daftarnya bertautan ke catatan', dr, l10c)

    def l10d():
        page = buka('dpjp', v, 9, '12')
        tautan = page.locator('[data-poli-cppt] a', has_text='Antrean CPPT menunggu verifikasi')
        kotak = tautan.bounding_box()
        tautan.click()
        page.wait_for_load_state('networkidle')
        antre = page.locator('[data-cppt-antrean] li.card').count()
        mundur = rapat(page.locator('[data-cppt-countdown]').first.inner_text())
        page.click('[data-cppt-antrean] a:has-text("Baca dan verifikasi")')
        page.wait_for_load_state('networkidle')
        page.click('[data-poli-verify]')
        page.wait_for_selector('[data-cppt-status="FINAL"]')
        n = CPPT.objects.filter(kunjungan=v, verifikasi_dpjp=True).count()
        return (kotak['height'] >= 47.5 and antre == 1 and 'sisa' in mundur.lower() and n == 1,
                f'tinggi tautan antrean={kotak["height"]:.0f}px; antrean={antre}; hitung mundur="{mundur}"; '
                f'catatan terverifikasi={n}')
    uji('10d DPJP memverifikasi CPPT dari antrean (tautan di panel CPPT, hitung mundur, verifikasi)', dr, l10d)

    def l10e():
        page = buka('dpjp', v, 10, '12')
        page.click('[data-poli-action="sign"]')
        tanda = tunggu_teks(page, '[data-poli-action="sign"] ~ [data-poli-status]', r'Selesai|\.$')
        page.click('[data-poli-action="finalize"]')
        page.wait_for_function('() => document.querySelector(".pj-banner--final") || '
                               'document.querySelector("[data-poli-galat-penutupan]:not([hidden]) li")')
        page.wait_for_load_state('networkidle')
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=v)
        banner = page.locator('.pj-banner--final').count()
        sisa = '' if banner else potong(page.locator('[data-poli-galat-penutupan]').inner_text(), 250)
        return (wf.status == 'FINAL' and banner > 0,
                f'tanda tangan: {tanda}; status={wf.status}; penanda final tampil={banner} {sisa}')
    uji('10e DPJP menandatangani lalu memfinalisasi: episode terkunci', dr, l10e)

    def l10f():
        hasil, sisa = [], []
        for step, pemilih in ((7, '[data-poli-order-submit]'), (8, '[data-l8-simpan]'),
                              (9, '[data-cppt-sign], details[data-poli-tindakan-master], [data-poli-rx-save], '
                                  '[data-poli-rx-submit], [data-poli-ibs-form] button, [data-ttd-ekspor], '
                                  '[data-draf-minta], [data-poli-tindakan-kirim-pa]'),
                              (10, f'{FORM} button[type="submit"]')):
            page = buka('perawat', v, step, '123' if step in (8, 9) else '12')
            tombol = page.locator(pemilih)
            aktif = [rapat(tombol.nth(i).inner_text())[:40] for i in range(tombol.count())
                     if tombol.nth(i).is_visible() and tombol.nth(i).is_enabled()]
            hasil.append((step, len(aktif)))
            sisa += aktif
        return not sisa, f'tombol tulis yang masih aktif per langkah={hasil}{"; " + str(sisa[:6]) if sisa else ""}'
    uji('10f Sesudah final, perawat tidak lagi mendapat tombol tulis pada Langkah 7 sampai 10', pr, l10f)

    semua = [f'[{peran}] {g}' for peran, kumpulan in galat.items() for k in kumpulan for g in k.galat]
    laporan.butir('u3 Tanpa galat JavaScript dan tanpa respons 5xx', not semua and not galat_5xx,
                  '; '.join((semua + galat_5xx)[:8]) or 'galat=0; respons 5xx=0')
    for page in halaman.values():
        page.context.close()


def utama():
    return d.jalankan('Uji peramban Poli Bedah: pembenaran Langkah 7 sampai 10', isi)


if __name__ == '__main__':
    sys.exit(utama())
