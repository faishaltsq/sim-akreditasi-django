"""Uji peramban penutup Fase 8 Poli Bedah v2.3 sisa (panel estimasi INA-CBG bayangan di Langkah 10).

Berjalan di runner dengan SQLite. Semua data dummy dibuat lewat ORM; tarif dummy hanya ada di
berkas xlsx buatan skrip ini lalu diimpor lewat ``impor_paket_cbg`` di tengah skrip. Sandi acak dari
``sandi_acak()`` lewat env lalu di-pop, tidak pernah dicetak. Angka harapan dihitung dari data yang
dibuat skrip, tidak ditulis mati.
"""
import io
import os
import re
import sys
import tempfile
import time
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
DOKTER = 'dr. Uji Bedah, Sp.B'
LABEL = 'Estimasi, bukan hasil grouper E-Klaim'
CATATAN_KOSONG = 'Tarif paket belum diimpor'
KALIMAT_TERBATAS = 'Estimasi tarif hanya dapat dilihat DPJP dan petugas kasir/rekam medis.'
KODE_PAKET = 'UJI-CBG-F8'
KODE_PAKET_PEMBANDING = 'UJI-CBG-F8-UMUM'
DESKRIPSI = 'Paket dummy uji Fase 8'


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


def angka(teks):
    """Ambil digit dari sel seperti 'Rp 5000000' (tanpa pemisah ribuan) menjadi int; None bila kosong."""
    digit = re.sub(r'[^0-9]', '', teks or '')
    return int(digit) if digit else None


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
    from klinis.models import MasterIcd9
    from pasien.models import (BillingItem, DiagnosisKunjungan, IgdAssessmentWorkflow, KunjunganPasien,
                               Pasien, PenugasanDpjpEpisode)
    from pasien.services.igd_assessment_workflow import save_step
    from pasien.tindakan_models import TindakanBedahPoli, TindakanPoliMaster

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi

    def unit(kode, nama, parent=None, level=3):
        return UnitKerja.objects.get_or_create(
            code=kode, defaults={'name': nama, 'level': level, 'parent': parent})[0]

    unit_b = unit('POLI-BEDAH', 'Poliklinik Spesialis Bedah')
    unit_j = unit('POLI-JANTUNG', 'Poliklinik Jantung')
    unit('LAB-BDRS', 'Laboratorium')
    unit('RAD', 'Radiologi')
    unit('PATOLOGI-MIKRO', 'Patologi')
    unit('KSM-ANESTESI', 'KSM Anestesi')
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')

    def akun(username, profesi, unit_kerja, role='STAF_NAKES'):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'profesi': profesi, 'unit_kerja': unit_kerja,
                              'full_name': f'Akun Uji {username}'})
        return u

    perawat = akun('uji.perawat.bedah', 'PERAWAT', unit_b)
    kasir = akun('uji.kasir.rm.bedah', 'PEREKAM_MEDIS', unit_b)
    dpjp_j = akun('uji.dpjp.jantung', 'DOKTER_SPESIALIS', unit_j)
    admin = User.objects.create_superuser('uji.super', password=sandi)

    hari = timezone.localdate()
    nomor = [0]

    def kunjungan(no_rm, nama, unit_kerja, poli, dokter, penjamin, dpjp_nama=''):
        nomor[0] += 1
        pasien = Pasien.objects.create(no_rm=no_rm, nama_lengkap=nama, tanggal_lahir='1980-02-02',
                                       jenis_kelamin='L')
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=f'UJI8-{nomor[0]:03d}', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=unit_kerja, poliklinik=poli, penjamin=penjamin,
            dpjp=dpjp_nama)
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dokter, unit=unit_kerja, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timedelta(days=30), is_active=True, source_version='UJI-CI-F8',
            assigned_by=admin)
        return v

    def simpan(v, langkah, payload, user, line=BEDAH):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v).first()
        return save_step(v.pk, user, langkah, payload, wf.version if wf else 0, service_line=line)

    def isi_asesmen(v):
        simpan(v, 2, {'alur_awal_bedah': 'LANJUT_POLI'}, perawat)
        simpan(v, 3, {'anamnesis_rps': 'Nyeri perut kanan bawah.', 'alergi_status_bedah': 'TIDAK_ADA'}, perawat)
        simpan(v, 4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 80, 'ttv_rr': 18,
                      'ttv_suhu': 36.6, 'ttv_spo2': 98}, perawat)
        simpan(v, 5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'}, perawat)
        simpan(v, 6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, perawat)
        simpan(v, 7, {'penunjang_catatan': 'USG abdomen.'}, perawat)
        simpan(v, 8, {'diagnosa_utama': 'Apendisitis uji', 'lateralitas_diagnosis': 'KANAN',
                      'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA',
                      'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                      'indikasi_klasifikasi': 'Indikasi uji.'}, dpjp)

    def bedah(no_rm, nama, penjamin):
        v = kunjungan(no_rm, nama, unit_b, 'POLI_BEDAH', dpjp, penjamin, dpjp_nama=DOKTER)
        isi_asesmen(v)
        return v

    v_bpjs = bedah('UJI8-BPJS', 'Pasien Uji Delapan BPJS', 'BPJS')
    v_umum = bedah('UJI8-UMUM', 'Pasien Uji Delapan Umum', 'UMUM')
    v_jantung = kunjungan('UJI8-JTG', 'Pasien Uji Delapan Jantung', unit_j, 'POLI-JANTUNG', dpjp_j, 'BPJS',
                          dpjp_nama='dr. Jantung Uji, Sp.JP')

    # Diagnosis utama MEDIS aktif dan satu tindakan ber-ICD-9, hanya pada kunjungan BPJS Bedah.
    ICD10, ICD9 = 'K35.8', '47.01'
    DiagnosisKunjungan.objects.create(kunjungan=v_bpjs, kode=ICD10, nama='Apendisitis akut uji', mode='MANUAL',
                                      ranah='MEDIS', is_primary=True, active=True)
    master = TindakanPoliMaster.objects.get_or_create(
        kode='tindakan-uji-f8', defaults={'nama': 'Tindakan uji Fase 8', 'perawat_peran': 'ASISTENSI'})[0]
    icd9 = MasterIcd9.objects.get_or_create(kode=ICD9, defaults={'nama': 'Prosedur dummy uji'})[0]
    TindakanBedahPoli.objects.create(
        kunjungan=v_bpjs, permintaan_id=uuid.uuid4(), master=master, icd9=icd9, pelaksana='DPJP',
        dicatat_oleh=dpjp)

    # Tagihan: dua baris tidak void dan satu void (tidak boleh ikut total).
    baris_tagihan = [('Tindakan uji satu', Decimal('2'), Decimal('750000'), False),
                     ('Jasa uji dua', Decimal('1'), Decimal('400000'), False),
                     ('Item void uji', Decimal('1'), Decimal('999000'), True)]
    for nama, kuantitas, harga, void in baris_tagihan:
        BillingItem.objects.create(kunjungan=v_bpjs, kategori='TINDAKAN', nama_item=nama, kuantitas=kuantitas,
                                   harga_satuan=harga, is_void=void)
    total_rs = sum((k * h for _, k, h, void in baris_tagihan if not void), Decimal('0'))
    return {'sandi': sandi, 'v_bpjs': v_bpjs, 'v_umum': v_umum, 'v_jantung': v_jantung, 'hari': hari,
            'icd10': ICD10, 'icd9': ICD9, 'total_rs': total_rs, 'orm': {'dpjp': dpjp}}


def tulis_xlsx(folder, tarif_paket, tarif_pembanding):
    """Berkas xlsx dummy (lembar Paket dan Aturan, kolom sesuai bantuan perintah impor_paket_cbg)."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = 'Paket'
    ws.append(['kode', 'deskripsi', 'tarif', 'kelas', 'regional', 'versi_tarif', 'berlaku_dari', 'berlaku_sampai'])
    ws.append([KODE_PAKET, DESKRIPSI, str(tarif_paket), '', '', 'UJI-F8', date(2020, 1, 1), None])
    ws.append([KODE_PAKET_PEMBANDING, 'Paket pembanding awalan pendek', str(tarif_pembanding), '', '', 'UJI-F8',
               date(2020, 1, 1), None])
    ws2 = wb.create_sheet('Aturan')
    ws2.append(['icd10_awalan', 'icd9_awalan', 'paket_kode', 'kelas', 'regional', 'versi_tarif', 'prioritas'])
    # Aturan awalan lebih panjang (ICD-10 + ICD-9) harus menang atas aturan K35 saja.
    ws2.append(['K35', '4701', KODE_PAKET, '', '', 'UJI-F8', 10])
    ws2.append(['K35', '', KODE_PAKET_PEMBANDING, '', '', 'UJI-F8', 10])
    path = os.path.join(folder, 'tarif_dummy_f8.xlsx')
    wb.save(path)
    return path


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.core.management import call_command
    from django.urls import reverse

    from pasien.casemix_models import PaketInaCbg
    from pasien.models import BillingItem

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data()
    sandi = data['sandi']
    v_bpjs, v_umum, v_jantung = data['v_bpjs'], data['v_umum'], data['v_jantung']
    total_rs = data['total_rs']
    pengumpul = []
    galat_5xx = []
    halaman = set()
    konteks = {}
    n_login = [0]

    def ctx_baru(peran, lebar=1280):
        ctx = browser.new_context(viewport={'width': lebar, 'height': 900})
        ctx.set_default_timeout(15000)
        page = ctx.new_page()
        pengumpul.append((peran, d.PengumpulGalat(page)))
        page.on('response', lambda r, p=peran: galat_5xx.append(f'[{p}] {r.status} {r.url}')
                if r.status >= 500 else None)
        return ctx, page

    def masuk(peran, username):
        ctx, page = ctx_baru(peran)
        konteks[peran] = (ctx, page)
        # Login dibatasi 8 request per menit per IP (GET+POST = 2): jeda 62 detik setiap tiga login.
        if n_login[0] and n_login[0] % 3 == 0:
            time.sleep(62)
        n_login[0] += 1
        akhir = d.login(page, username, sandi, base)
        if '/accounts/login' in akhir:
            raise RuntimeError(f'login {username} gagal; url akhir {akhir}')

    gagal_login = {}
    for peran, user in (('dpjp', 'uji.dpjp.bedah'), ('perawat', 'uji.perawat.bedah'),
                        ('kasir', 'uji.kasir.rm.bedah'), ('dpjp_j', 'uji.dpjp.jantung')):
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            gagal_login[peran] = f'{type(exc).__name__}: {exc}'
    laporan.butir('Login akun uji (DPJP Bedah, perawat Bedah, petugas RM/kasir, DPJP Jantung)',
                  not gagal_login, 'berhasil: ' + ', '.join(konteks) + (
                      '; gagal: ' + str(gagal_login) if gagal_login else ''))
    if gagal_login:
        return

    def pg(peran):
        return konteks[peran][1]

    def url10(visit):
        return f"{reverse('pasien:poli_workflow', args=[visit.pk])}?step=10"

    def buka(peran, visit):
        """GET Langkah 10; kembalikan (respons, html mentah)."""
        halaman.add(url10(visit))
        page = pg(peran)
        resp = page.goto(base + url10(visit))
        page.wait_for_load_state('networkidle')
        try:
            html = resp.text()
        except Exception:  # noqa: BLE001
            html = page.content()
        return resp, html

    def teks_loc(page, selektor):
        loc = page.locator(selektor)
        return rapat(loc.first.inner_text()) if loc.count() else ''

    def sel_angka(page):
        return {k: teks_loc(page, f'[data-estimasi="{k}"]') for k in ('paket', 'tarif_cbg', 'total_rs', 'selisih')}

    def langkah10(peran, visit):
        """Bukti halaman benar-benar Langkah 10 kunjungan itu: URL akhir memuat step=10 dan pk kunjungan,
        serta penanda [data-poli-step10] (selalu dirender untuk Bedah maupun Jantung)."""
        p = pg(peran)
        url = p.url
        ok = (f'/{visit.pk}/' in url or url.rstrip('/').endswith(f'/{visit.pk}')
              or re.search(rf'(?<!\d){visit.pk}(?!\d)', url) is not None) and 'step=10' in url
        n = p.locator('[data-poli-step10]').count()
        return ok and n == 1, f'url akhir={url}; [data-poli-step10]={n}'

    def bukan_langkah10(peran, visit, nama):
        p = pg(peran)
        d.screenshot(p, keluaran, f'{nama}_bukan_langkah10')
        return False, f'bukan Langkah 10: {langkah10(peran, visit)[1]} [screenshot {nama}_bukan_langkah10.png]'

    def langkah10_info(p):
        return f'url akhir={p.url}; [data-poli-step10]={p.locator("[data-poli-step10]").count()}'

    semua_visit = [v_bpjs, v_umum, v_jantung]

    def hitung_billing():
        return {v.pk: BillingItem.objects.filter(kunjungan=v).count() for v in semua_visit}
    billing_awal = hitung_billing()

    # ============================================================ e1 sebelum impor
    def e1():
        n_paket = PaketInaCbg.objects.count()
        r, html = buka('dpjp', v_bpjs)
        p = pg('dpjp')
        d.screenshot(p, keluaran, 'e1_sebelum_impor')
        n_panel = p.locator('[data-poli-estimasi-cbg]').count()
        label = teks_loc(p, '[data-poli-estimasi-label]')
        catatan = teks_loc(p, '[data-poli-estimasi-catatan]')
        n_tarif = p.locator('[data-estimasi="tarif_cbg"]').count()
        n_tabel = p.locator('[data-poli-estimasi-angka]').count()
        return (n_paket == 0 and r.status == 200 and n_panel == 1 and label == LABEL and CATATAN_KOSONG in catatan
                and n_tarif == 0 and n_tabel == 0 and 'data-estimasi=' not in html,
                f'PaketInaCbg di DB={n_paket}; HTTP {r.status}; panel={n_panel}; label={label!r}; catatan={catatan!r}; '
                f'sel tarif_cbg={n_tarif}; tabel angka={n_tabel}')
    uji('e1 Sebelum impor (tabel paket kosong), DPJP: panel, label, catatan "Tarif paket belum diimpor", tanpa angka CBG',
        pg('dpjp'), e1)

    # ---- impor di tengah skrip, setelah e1
    tarif_paket, tarif_pembanding = Decimal('5000000'), Decimal('3000000')
    keluar_impor = io.StringIO()
    with tempfile.TemporaryDirectory() as folder:
        path = tulis_xlsx(folder, tarif_paket, tarif_pembanding)
        call_command('impor_paket_cbg', path, stdout=keluar_impor)
    laporan.tambah_catatan(f'Impor dummy: {potong(keluar_impor.getvalue(), 400)} '
                           f'(paket di DB sesudah impor={PaketInaCbg.objects.count()})')

    # ============================================================ e2 sesudah impor
    harapan_selisih = tarif_paket - total_rs

    def e2():
        r, html = buka('dpjp', v_bpjs)
        p = pg('dpjp')
        d.screenshot(p, keluaran, 'e2_sesudah_impor')
        label = teks_loc(p, '[data-poli-estimasi-label]')
        c = sel_angka(p)
        n_tabel = p.locator('[data-poli-estimasi-angka]').count()
        harapan_paket = f'{KODE_PAKET} · {DESKRIPSI}'
        ok = (r.status == 200 and label == LABEL and n_tabel == 1 and c['paket'] == harapan_paket
              and angka(c['tarif_cbg']) == int(tarif_paket) and angka(c['total_rs']) == int(total_rs)
              and angka(c['selisih']) == int(harapan_selisih))
        return ok, (f'HTTP {r.status}; label={label!r}; sel={c}; harapan paket={harapan_paket!r}, tarif={int(tarif_paket)}, '
                    f'total RS={int(total_rs)} (2x750000 + 1x400000, item void tidak dihitung), selisih={int(harapan_selisih)}; '
                    f'paket pembanding K35 saja ({KODE_PAKET_PEMBANDING}) tampil={KODE_PAKET_PEMBANDING in html}')
    uji('e2 Sesudah impor dan muat ulang, DPJP: paket, tarif CBG, total RS, selisih sesuai data dummy, label sama',
        pg('dpjp'), e2)

    # ============================================================ e3 perawat
    def e3():
        r, html = buka('perawat', v_bpjs)
        p = pg('perawat')
        d.screenshot(p, keluaran, 'e3_perawat')
        if r.status == 200 and not langkah10('perawat', v_bpjs)[0]:
            return bukan_langkah10('perawat', v_bpjs, 'e3')
        label = teks_loc(p, '[data-poli-estimasi-label]')
        catatan = teks_loc(p, '[data-poli-estimasi-catatan]')
        n_panel = p.locator('[data-poli-estimasi-cbg]').count()
        bocor = [k for k in (KODE_PAKET, DESKRIPSI, str(int(tarif_paket)), str(int(total_rs)), str(int(harapan_selisih)),
                             'data-estimasi=', 'data-poli-estimasi-angka') if k in html]
        return (r.status == 200 and n_panel == 1 and label == LABEL and KALIMAT_TERBATAS in catatan and not bocor,
                f'HTTP {r.status}; panel={n_panel}; label={label!r}; catatan={catatan!r}; '
                f'teks terlarang di HTML mentah={bocor or "tidak ada"}')
    uji('e3 Perawat Bedah: label tampil, tanpa angka tarif/total/selisih dan tanpa kode paket (atribut data-estimasi tidak ada)',
        pg('perawat'), e3)

    # ============================================================ e4 petugas RM/kasir
    def e4():
        r, html = buka('kasir', v_bpjs)
        p = pg('kasir')
        d.screenshot(p, keluaran, 'e4_kasir')
        if r.status != 200:
            return False, (f'TEMUAN PRODUK: akun PEREKAM_MEDIS di unit POLI-BEDAH tidak dapat membuka Langkah 10 '
                           f'(HTTP {r.status}, url akhir {p.url}); {potong(html, 200)!r}. Produk tidak diubah.')
        label = teks_loc(p, '[data-poli-estimasi-label]')
        c = sel_angka(p)
        ok = (label == LABEL and c['paket'] == f'{KODE_PAKET} · {DESKRIPSI}'
              and angka(c['tarif_cbg']) == int(tarif_paket) and angka(c['total_rs']) == int(total_rs)
              and angka(c['selisih']) == int(harapan_selisih) and KALIMAT_TERBATAS not in html)
        return ok, f'HTTP {r.status}; label={label!r}; sel={c}; kalimat terbatas ada={KALIMAT_TERBATAS in html}'
    uji('e4 Petugas rekam medis/kasir: angka estimasi tampil (atau dicatat apa adanya bila Langkah 10 tidak terbuka)',
        pg('kasir'), e4)

    # ============================================================ e5 UMUM, e6 Jantung
    def e5():
        r, html = buka('dpjp', v_umum)
        p = pg('dpjp')
        if r.status == 200 and not langkah10('dpjp', v_umum)[0]:
            return bukan_langkah10('dpjp', v_umum, 'e5')
        d.screenshot(p, keluaran, 'e5_bedah_umum')
        n = p.locator('[data-poli-estimasi-cbg]').count()
        return (r.status == 200 and n == 0 and LABEL not in html and 'data-poli-estimasi' not in html,
                f'HTTP {r.status}; {langkah10_info(p)}; [data-poli-estimasi-cbg]={n}; label di HTML={LABEL in html}')
    uji('e5 Kunjungan Bedah UMUM: panel estimasi tidak ada', pg('dpjp'), e5)

    def e6():
        r, html = buka('dpjp_j', v_jantung)
        p = pg('dpjp_j')
        if r.status == 200 and not langkah10('dpjp_j', v_jantung)[0]:
            return bukan_langkah10('dpjp_j', v_jantung, 'e6')
        d.screenshot(p, keluaran, 'e6_jantung')
        n = p.locator('[data-poli-estimasi-cbg]').count()
        return (r.status == 200 and n == 0 and LABEL not in html and 'data-poli-estimasi' not in html,
                f'HTTP {r.status}; {langkah10_info(p)}; [data-poli-estimasi-cbg]={n}; label di HTML={LABEL in html}')
    uji('e6 Kunjungan Poli Jantung BPJS: panel estimasi tidak ada', pg('dpjp_j'), e6)

    # ============================================================ e8 lebar 375 (sebelum e7 agar GET-nya ikut terhitung)
    def e8():
        p = pg('dpjp')
        p.set_viewport_size({'width': 375, 'height': 800})
        try:
            r, _ = buka('dpjp', v_bpjs)
            n_panel = p.locator('[data-poli-estimasi-cbg]').count()
            ukuran = p.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            lebar_tabel = p.evaluate("""() => { const e = document.querySelector('[data-poli-estimasi-angka]');
                return e ? Math.round(e.getBoundingClientRect().right) : null; }""")
            d.screenshot(p, keluaran, 'e8_375px')
        finally:
            p.set_viewport_size({'width': 1280, 'height': 900})
        return (r.status == 200 and n_panel == 1 and ukuran[0] <= ukuran[1] + 1,
                f'HTTP {r.status}; panel={n_panel}; scrollWidth/clientWidth={ukuran[0]}/{ukuran[1]}; '
                f'tepi kanan tabel angka={lebar_tabel}px')
    uji('e8 Lebar 375 px: tidak ada scroll horizontal pada Langkah 10 dengan panel tampil', pg('dpjp'), e8)

    # ============================================================ e7 BillingItem tidak berubah
    def e7():
        billing_akhir = hitung_billing()
        return (billing_akhir == billing_awal,
                f'BillingItem per kunjungan sebelum={billing_awal}, sesudah semua GET={billing_akhir}; '
                f'total semua={sum(billing_awal.values())} dan {sum(billing_akhir.values())}')
    uji('e7 Jumlah BillingItem semua kunjungan uji tidak berubah setelah semua GET', None, e7)

    # ============================================================ e9 galat JavaScript dan 5xx
    semua = [f'[{peran}] {g}' for peran, kol in pengumpul for g in kol.galat]
    laporan.butir('e9 0 galat JavaScript dan 0 respons 5xx selama skrip', not semua and not galat_5xx,
                  f'galat konsol/pageerror={len(semua)}; respons 5xx={len(galat_5xx)}; halaman: {sorted(halaman)}; '
                  + ('; '.join((semua + galat_5xx)[:10]) or '0 galat'))
    laporan.tambah_catatan(f'Jumlah galat JavaScript: {len(semua)}; respons 5xx: {len(galat_5xx)}')

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban penutup Fase 8 Poli Bedah (panel estimasi INA-CBG)', isi))
