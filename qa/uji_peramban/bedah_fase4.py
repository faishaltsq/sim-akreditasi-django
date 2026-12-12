"""Uji peramban penutup Fase 4 Poli Bedah v2.3 (asuhan terstruktur dan lencana resep).

Berjalan di runner GitHub Actions dengan SQLite baru. Semua data dummy dibuat di sini lewat
ORM dan perintah manajemen; akun memakai sandi acak yang tidak pernah dicetak.
"""
import io
import json
import os
import re
import secrets
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
PES_UJI = ('Risiko malnutrisi uji', 'nyeri pasca operasi uji', 'asupan kurang dari 50 persen uji')


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


class Uji:
    """Pembungkus butir: pengecualian (selector hilang dll.) menjadi baris GAGAL berisi keadaan halaman."""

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


def opsi_datalist(page, nama):
    return page.eval_on_selector_all(
        f'[data-poli-asuhan-saran="{nama}"] option', 'els => els.map(e => [e.value, e.label])')


def tunggu_saran(page, nama):
    page.wait_for_function(
        'n => document.querySelectorAll(\'[data-poli-asuhan-saran="\' + n + \'"] option\').length > 0',
        arg=nama)


def ketik(page, selektor, nilai):
    kotak = page.locator(selektor)
    kotak.click()
    kotak.fill('')
    kotak.press_sequentially(nilai, delay=25)
    return kotak


def simpan_langkah(page):
    page.click('#poli-step-form button[type="submit"]')
    page.wait_for_function(
        "() => { const s = document.querySelector('#poli-step-form [data-poli-status]');"
        " return s && /Tersimpan|ditolak|Gagal|Konflik|:/.test(s.textContent); }")
    return rapat(page.inner_text('#poli-step-form [data-poli-status]'))


def muat_ulang(page):
    page.reload()
    page.wait_for_load_state('networkidle')


# --------------------------------------------------------------------------- data
def siapkan_data(laporan, keluaran):
    """Uji balik migrasi, seed, lalu data uji. Mengembalikan kamus data."""
    from django.core.management import call_command
    from django.utils import timezone
    from django.contrib.auth.models import User
    from klinis.models import MasterDrp, MasterIdnt, Pemetaan3S, SdkiDiagnosis, SikiIntervensi, SlkiLuaran

    # 1. Uji balik migrasi
    keluar = io.StringIO()
    try:
        call_command('migrate', '--noinput', stdout=keluar)
        call_command('migrate', 'klinis', '0011', '--noinput', stdout=keluar)
        mid = keluar.getvalue()
        call_command('migrate', '--noinput', stdout=keluar)
        akhir = io.StringIO()
        call_command('showmigrations', 'klinis', stdout=akhir)
        baris = [b.strip() for b in keluar.getvalue().splitlines() if 'Unapplying' in b or 'Applying' in b]
        status = [b.strip() for b in akhir.getvalue().splitlines()][-4:]
        ok = (any('Unapplying klinis.0012' in b for b in baris)
              and any('Applying klinis.0012' in b for b in baris)
              and all('[X]' in b for b in status))
        laporan.butir('Uji balik migrasi klinis 0011 lalu migrate', ok,
                      'Baris: ' + ' | '.join(baris) + ' || showmigrations: ' + ' | '.join(status))
    except Exception as exc:  # noqa: BLE001
        laporan.butir('Uji balik migrasi klinis 0011 lalu migrate', False, f'{type(exc).__name__}: {exc}')
        call_command('migrate', '--noinput', stdout=io.StringIO())

    # 2. Seed
    try:
        sebelum = MasterDrp.objects.count()
        call_command('seed_master_drp', stdout=io.StringIO())
        satu = MasterDrp.objects.count()
        call_command('seed_master_drp', stdout=io.StringIO())
        dua = MasterDrp.objects.count()
        perlu = MasterDrp.objects.filter(perlu_verifikasi=True).count()
        laporan.butir('Seed DRP dua kali (harapan 56 baris, idempoten)', sebelum == 0 and dua == 56 and satu == dua,
                      f'sebelum={sebelum}; sesudah seed ke-1={satu}; sesudah seed ke-2={dua}; perlu_verifikasi={perlu}')
        idnt0 = MasterIdnt.objects.count()
        call_command('seed_master_idnt', stdout=io.StringIO())
        idnt1 = MasterIdnt.objects.count()
        laporan.butir('Seed IDNT (harapan 0 baris)', idnt1 == 0, f'sebelum={idnt0}; sesudah={idnt1}')
    except Exception as exc:  # noqa: BLE001
        laporan.butir('Seed DRP dan IDNT', False, f'{type(exc).__name__}: {exc}')

    try:
        call_command('seed_katalog_klinis', stdout=io.StringIO())
    except Exception as exc:  # noqa: BLE001
        laporan.tambah_catatan(f'seed_katalog_klinis gagal: {type(exc).__name__}: {exc}; master 3S dibuat manual.')
    if not Pemetaan3S.objects.exists():
        sd = SdkiDiagnosis.objects.get_or_create(kode='D.0077', defaults={'nama': 'Nyeri Akut'})[0]
        sl = SlkiLuaran.objects.get_or_create(kode='L.08066', defaults={'nama': 'Tingkat Nyeri'})[0]
        si = SikiIntervensi.objects.get_or_create(kode='I.08238', defaults={'nama': 'Manajemen Nyeri'})[0]
        Pemetaan3S.objects.create(sdki=sd, slki=sl, siki=si, prioritas=1)
    pemetaan = Pemetaan3S.objects.select_related('sdki', 'slki', 'siki').order_by('prioritas', 'pk').first()
    sdki_tanpa = SdkiDiagnosis.objects.exclude(pk__in=Pemetaan3S.objects.values('sdki_id')).order_by('kode').first()
    if sdki_tanpa is None:
        sdki_tanpa = SdkiDiagnosis.objects.create(kode='D.9100', nama='Diagnosis Uji Tanpa Pemetaan')
    slki_lain = SlkiLuaran.objects.exclude(pk=pemetaan.slki_id).order_by('kode').first() or pemetaan.slki
    siki_lain = SikiIntervensi.objects.exclude(pk=pemetaan.siki_id).order_by('kode').first() or pemetaan.siki
    laporan.tambah_catatan(
        f'Master: SDKI={SdkiDiagnosis.objects.count()}, SLKI={SlkiLuaran.objects.count()}, '
        f'SIKI={SikiIntervensi.objects.count()}, Pemetaan3S={Pemetaan3S.objects.count()}, '
        f'IDNT={MasterIdnt.objects.count()}, DRP={MasterDrp.objects.count()}.')

    # 3. Akun dan kunjungan
    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from pasien.models import KunjunganPasien, Pasien, PenugasanDpjpEpisode, PharmacyServiceGrant
    from pasien.services.igd_assessment_workflow import save_step

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi
    unit_b = UnitKerja.objects.get_or_create(
        code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3})[0]
    unit_j = UnitKerja.objects.get_or_create(
        code='POLI-JANTUNG', defaults={'name': 'Poliklinik Jantung', 'level': 3})[0]
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')

    def akun(username, profesi, unit):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': 'STAF_NAKES', 'profesi': profesi, 'unit_kerja': unit,
                              'full_name': f'Akun Uji {profesi.title()}'})
        return u

    admin = User.objects.create_user('uji.admin.rs', password=sandi)
    UserProfile.objects.update_or_create(user=admin, defaults={'role': 'ADMIN_RS', 'unit_kerja': unit_b})
    perawat = akun('uji.perawat.bedah', 'PERAWAT', unit_b)
    gizi = akun('uji.gizi.bedah', 'NUTRISIONIS', unit_b)
    apoteker = akun('uji.apoteker.bedah', 'APOTEKER', unit_b)
    kasir = akun('uji.kasir.bedah', 'PEREKAM_MEDIS', unit_b)
    dpjp_j = akun('uji.dpjp.jantung', 'DOKTER_SPESIALIS', unit_j)
    PharmacyServiceGrant.objects.get_or_create(user=apoteker, unit=unit_b)

    pasien_b = Pasien.objects.create(no_rm='UJI-CI-BEDAH', nama_lengkap='Pasien Uji Bedah',
                                     tanggal_lahir='1980-02-02', jenis_kelamin='L')
    pasien_j = Pasien.objects.create(no_rm='UJI-CI-JANTUNG', nama_lengkap='Pasien Uji Jantung',
                                     tanggal_lahir='1970-05-05', jenis_kelamin='L')
    hari = timezone.localdate()

    def kunjungan(pasien, nomor, unit, poli, dokter):
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=nomor, jenis_kunjungan='RAJAL', tanggal_masuk=timezone.now(),
            unit_kerja=unit, poliklinik=poli)
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dokter, unit=unit, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timezone.timedelta(days=30), is_active=True,
            source_version='UJI-CI-1', assigned_by=admin)
        return v

    v1 = kunjungan(pasien_b, 'UJI-CI-BDH-1', unit_b, 'POLI_BEDAH', dpjp)
    v2 = kunjungan(pasien_b, 'UJI-CI-BDH-2', unit_b, 'POLI_BEDAH', dpjp)
    vj = kunjungan(pasien_j, 'UJI-CI-JTG-1', unit_j, 'POLI-JANTUNG', dpjp_j)

    from pasien.models import IgdAssessmentWorkflow

    def simpan(langkah, payload, user):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v1).first()
        return save_step(v1.pk, user, langkah, payload, wf.version if wf else 0, service_line=BEDAH)

    simpan(2, {'alur_awal_bedah': 'LANJUT_POLI'}, perawat)
    simpan(3, {'anamnesis_rps': 'Benjolan perut kanan bawah.', 'alergi_status_bedah': 'TIDAK_ADA'}, perawat)
    simpan(4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 80, 'ttv_rr': 18,
               'ttv_suhu': 36.6, 'ttv_spo2': 98}, perawat)
    simpan(5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'}, perawat)
    simpan(6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, perawat)
    simpan(7, {'penunjang_catatan': 'USG abdomen.'}, perawat)
    simpan(8, {'diagnosa_utama': 'Hernia inguinalis', 'lateralitas_diagnosis': 'KANAN',
               'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA', 'klasifikasi_urgensi_bedah': 'KONSERVATIF'}, dpjp)
    simpan(9, {'cppt_ringkas': 'Edukasi luka.', 'rencana_tindak_lanjut_bedah': 'RAJAL_KONTROL_LUKA'}, dpjp)

    # Produk layak dengan flag (pola tests_bedah_resep_cari)
    from decimal import Decimal
    from klinis.models import GenerikObat, KelasTerapiObat, ProdukFarmasi
    kelas = KelasTerapiObat.objects.create(kode='UJI-KELAS', nama='Kelas Uji', kind='OBAT')
    gen = GenerikObat.objects.create(kode='UJI-GEN', nama='Generik Uji', kelas=kelas, bentuk='TABLET',
                                     dispense_unit='tablet', conversion={})

    def produk(kode, nama, flags):
        return ProdukFarmasi.objects.create(
            kode=kode, nama=nama, generik=gen, kind='OBAT', active=True, source_version='UJI-CI',
            reviewed_by=dpjp, price=Decimal('1000'), allowed_routes=['PO'], flags=flags)

    p_ha = produk('UJI-HA', 'Uji Obat Tinggi Risiko', ['HIGH_ALERT'])
    p_lasa = produk('UJI-LASA', 'Uji Obat Serupa', ['LASA'])
    p_biasa = produk('UJI-BIASA', 'Uji Obat Biasa', [])

    # Draf resep Jantung dengan flag di snapshot (lencana baru tidak boleh muncul)
    from pasien.models import ResepDetail, ResepElektronik
    resep = ResepElektronik.objects.create(
        no_resep='RX-UJI-CI-JTG', kunjungan=vj, dokter_peresep=dpjp_j, status='DRAFT',
        jenis_resep='RAWAT_JALAN')
    ResepDetail.objects.create(resep=resep, nama_obat='OBATJANTUNGUJI', dosis='1', aturan_pakai='3x1',
                               product_snapshot={'flags': ['HIGH_ALERT', 'LASA'], 'unit': 'tablet'})

    return {
        'sandi': sandi, 'unit_b': unit_b, 'v1': v1, 'v2': v2, 'vj': vj, 'pemetaan': pemetaan,
        'sdki_tanpa': sdki_tanpa, 'slki_lain': slki_lain, 'siki_lain': siki_lain,
        'akun': {'perawat': perawat.username, 'gizi': gizi.username, 'apoteker': apoteker.username,
                 'kasir': kasir.username, 'dpjp': dpjp.username, 'dpjp_j': dpjp_j.username},
        'produk': {'ha': p_ha, 'lasa': p_lasa, 'biasa': p_biasa},
    }


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan, keluaran)
    sandi = data['sandi']
    v1, v2, vj = data['v1'], data['v2'], data['vj']
    pem = data['pemetaan']

    konteks = {}
    pengumpul = []
    halaman_dikunjungi = []

    def masuk(peran, username):
        ctx = browser.new_context(viewport={'width': 1366, 'height': 900})
        ctx.set_default_timeout(15000)
        page = ctx.new_page()
        pengumpul.append((peran, d.PengumpulGalat(page)))
        akhir = d.login(page, username, sandi, base)
        konteks[peran] = (ctx, page)
        if '/accounts/login' in akhir:
            raise RuntimeError(f'login {peran} gagal; url akhir {akhir}')
        return ctx, page

    def u9(visit, step=9):
        return f"{base}{reverse('pasien:poli_workflow', args=[visit.pk])}?step={step}"

    def buka(page, visit, step=9):
        url = u9(visit, step)
        halaman_dikunjungi.append(url.replace(base, ''))
        resp = page.goto(url)
        page.wait_for_load_state('networkidle')
        return resp

    A = data['akun']
    pesan_login = {}
    for peran, user in (('perawat', A['perawat']), ('gizi', A['gizi']), ('apoteker', A['apoteker']),
                        ('kasir', A['kasir']), ('dpjp', A['dpjp']), ('dpjp_j', A['dpjp_j'])):
        # Login dibatasi 8 request per 60 detik per IP (GET+POST = 2 request): jeda setelah tiga login.
        if len(konteks) + len(pesan_login) == 3:
            time.sleep(62)
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            pesan_login[peran] = f'{type(exc).__name__}: {exc}'
    laporan.butir('Login enam akun uji (perawat, gizi, apoteker, kasir, DPJP Bedah, DPJP Jantung)',
                  not pesan_login, 'berhasil: ' + ', '.join(konteks) + ('; gagal: ' + json.dumps(pesan_login) if pesan_login else ''))

    def pg(peran):
        return konteks[peran][1] if peran in konteks else None

    from klinis.models import MasterDrp

    sdki, slki, siki = pem.sdki, pem.slki, pem.siki
    pilihan = {}

    # ---- a. Perawat
    p = pg('perawat')

    def a1():
        r = buka(p, v1)
        n_panel = p.locator('[data-poli-asuhan]').count()
        grup = p.eval_on_selector_all('[data-poli-asuhan-grup]', 'els => els.map(e => e.getAttribute("data-poli-asuhan-grup"))')
        edit = {g: p.locator(f'[data-poli-asuhan-grup="{g}"] input, [data-poli-asuhan-grup="{g}"] select, '
                             f'[data-poli-asuhan-grup="{g}"] textarea').count() for g in ('keperawatan', 'gizi', 'farmasi')}
        baca = p.locator('[data-poli-asuhan-baca]').count()
        d.screenshot(p, keluaran, 'a_panel_asuhan_perawat')
        try:
            p.locator('[data-poli-asuhan]').screenshot(path=str(Path(keluaran) / 'a_panel_perawat.png'))
        except Exception:  # noqa: BLE001
            pass
        ok = (r.status == 200 and n_panel == 1 and grup == ['keperawatan', 'gizi', 'farmasi']
              and edit['keperawatan'] >= 5 and edit['gizi'] == 0 and edit['farmasi'] == 0 and baca == 2)
        return ok, (f'HTTP {r.status}; panel={n_panel}; kelompok={grup}; kontrol per kelompok={edit}; '
                    f'blok baca-saja={baca}')
    uji('a-1 Perawat: panel tiga kelompok, hanya keperawatan bisa diisi', p, a1)

    def a2():
        ketik(p, '#poli-asuhan-sdki', sdki.kode)
        tunggu_saran(p, 'sdki_kode')
        opsi = opsi_datalist(p, 'sdki_kode')
        ada = any(o[0] == sdki.kode for o in opsi)
        p.keyboard.press('Tab')
        p.wait_for_function("() => document.querySelectorAll('#poli-asuhan-slki option').length > 1")
        slki_opsi = p.eval_on_selector_all('#poli-asuhan-slki option', 'els => els.map(e => e.textContent)')
        siki_opsi = p.eval_on_selector_all('#poli-asuhan-siki option', 'els => els.map(e => e.textContent)')
        p.select_option('#poli-asuhan-slki', index=1)
        p.select_option('#poli-asuhan-siki', index=1)
        pilihan['slki'] = p.input_value('#poli-asuhan-slki')
        pilihan['siki'] = p.input_value('#poli-asuhan-siki')
        sumber = {k: p.input_value(f'[data-poli-asuhan-sumber="{k}"]') for k in ('sdki_kode', 'slki_kode', 'siki_kode')}
        nama = rapat(p.inner_text('[data-poli-asuhan-nama="sdki_kode"]'))
        d.screenshot(p, keluaran, 'a_usulan_slki_siki')
        ok = ada and len(slki_opsi) > 1 and len(siki_opsi) > 1 and set(sumber.values()) == {'MASTER'}
        return ok, (f'Daftar master SDKI saat mengetik {sdki.kode!r}: {len(opsi)} opsi, memuat kode itu={ada} '
                    f'(contoh {opsi[:3]}); usulan SLKI={slki_opsi}; usulan SIKI={siki_opsi}; dipilih '
                    f'SLKI={pilihan["slki"]}, SIKI={pilihan["siki"]}; sumber={sumber}; nama SDKI tampil={nama!r}')
    uji('a-2 Perawat: cari SDKI, usulan SLKI/SIKI muncul, pilih keduanya', p, a2)

    def a3():
        status = simpan_langkah(p)
        muat_ulang(p)
        nilai = {'sdki': p.input_value('#poli-asuhan-sdki'), 'slki': p.input_value('#poli-asuhan-slki'),
                 'siki': p.input_value('#poli-asuhan-siki')}
        nama_sdki = rapat(p.inner_text('[data-poli-asuhan-nama="sdki_kode"]'))
        teks_slki = rapat(p.eval_on_selector('#poli-asuhan-slki', 'e => e.options[e.selectedIndex].textContent'))
        teks_siki = rapat(p.eval_on_selector('#poli-asuhan-siki', 'e => e.options[e.selectedIndex].textContent'))
        sumber = {k: p.input_value(f'[data-poli-asuhan-sumber="{k}"]') for k in ('sdki_kode', 'slki_kode', 'siki_kode')}
        ok = (status.startswith('Tersimpan') and nilai['sdki'] == sdki.kode and nilai['slki'] == pilihan['slki']
              and nilai['siki'] == pilihan['siki'] and sdki.nama in nama_sdki
              and pilihan['slki'] in teks_slki and ' - ' in teks_slki and ' - ' in teks_siki
              and set(sumber.values()) == {'MASTER'})
        return ok, (f'Status simpan: {status!r}; setelah dimuat ulang nilai={nilai}; nama SDKI={nama_sdki!r}; '
                    f'SLKI="{teks_slki}"; SIKI="{teks_siki}"; sumber={sumber}')
    uji('a-3 Perawat: simpan, muat ulang, kode dan nama tersimpan (sumber MASTER)', p, a3)

    # ---- a2. SDKI tanpa pemetaan (kunjungan kedua)
    def a2b():
        sd = data['sdki_tanpa']
        sl = data['slki_lain']
        si = data['siki_lain']
        buka(p, v2)
        ketik(p, '#poli-asuhan-sdki', sd.kode)
        tunggu_saran(p, 'sdki_kode')
        p.keyboard.press('Tab')
        p.wait_for_function(
            "() => (document.querySelector('[data-poli-asuhan-galat=\"keperawatan\"]').textContent || '').length > 0")
        pesan = rapat(p.inner_text('[data-poli-asuhan-galat="keperawatan"]'))
        n_slki = p.locator('#poli-asuhan-slki option').count()
        n_siki = p.locator('#poli-asuhan-siki option').count()
        kotak = {k: p.locator(f'[data-poli-asuhan-cari="{k}"]').count() for k in ('slki_kode', 'siki_kode')}
        tanpa_name = all(p.locator(f'[data-poli-asuhan-cari="{k}"]').get_attribute('name') is None
                         for k in ('slki_kode', 'siki_kode'))
        ketik(p, '[data-poli-asuhan-cari="slki_kode"]', sl.kode)
        tunggu_saran(p, 'slki_kode')
        opsi_slki = opsi_datalist(p, 'slki_kode')
        p.keyboard.press('Tab')
        p.wait_for_function("k => document.querySelector('#poli-asuhan-slki').value === k", arg=sl.kode)
        ketik(p, '[data-poli-asuhan-cari="siki_kode"]', si.kode)
        tunggu_saran(p, 'siki_kode')
        p.keyboard.press('Tab')
        p.wait_for_function("k => document.querySelector('#poli-asuhan-siki').value === k", arg=si.kode)
        sumber_sebelum = {k: p.input_value(f'[data-poli-asuhan-sumber="{k}"]') for k in ('slki_kode', 'siki_kode')}
        d.screenshot(p, keluaran, 'a2_sdki_tanpa_pemetaan')
        status = simpan_langkah(p)
        muat_ulang(p)
        nilai = {'sdki': p.input_value('#poli-asuhan-sdki'), 'slki': p.input_value('#poli-asuhan-slki'),
                 'siki': p.input_value('#poli-asuhan-siki')}
        teks_slki = rapat(p.eval_on_selector('#poli-asuhan-slki', 'e => e.options[e.selectedIndex].textContent'))
        teks_siki = rapat(p.eval_on_selector('#poli-asuhan-siki', 'e => e.options[e.selectedIndex].textContent'))
        sumber = {k: p.input_value(f'[data-poli-asuhan-sumber="{k}"]') for k in ('sdki_kode', 'slki_kode', 'siki_kode')}
        ok = (n_slki == 1 and n_siki == 1 and all(kotak.values()) and tanpa_name
              and sumber_sebelum == {'slki_kode': 'MASTER', 'siki_kode': 'MASTER'}
              and status.startswith('Tersimpan') and nilai == {'sdki': sd.kode, 'slki': sl.kode, 'siki': si.kode}
              and sl.nama in teks_slki and si.nama in teks_siki and sumber['slki_kode'] == 'MASTER'
              and sumber['siki_kode'] == 'MASTER')
        return ok, (f'SDKI tanpa pemetaan {sd.kode}: pesan={pesan!r}; opsi usulan SLKI={n_slki}, SIKI={n_siki} '
                    f'(hanya placeholder); kotak cari ada={kotak}; kotak cari tanpa atribut name={tanpa_name}; '
                    f'master SLKI untuk {sl.kode!r}: {len(opsi_slki)} opsi; sumber sebelum simpan={sumber_sebelum}; '
                    f'status simpan={status!r}; setelah muat ulang nilai={nilai}, SLKI="{teks_slki}", '
                    f'SIKI="{teks_siki}", sumber={sumber}')
    uji('a2 Perawat: SDKI tanpa Pemetaan3S, SLKI/SIKI lewat kotak cari master', p, a2b)

    # ---- b. Ahli gizi
    p = pg('gizi')

    def b1():
        buka(p, v1)
        hint = rapat(p.inner_text('[data-poli-asuhan-master-kosong="idnt"]'))
        ada_input = p.locator('#poli-asuhan-idnt').count() == 1
        ketik(p, '#poli-asuhan-idnt', PES_UJI[0])
        p.fill('#poli-asuhan-etiologi', PES_UJI[1])
        p.fill('#poli-asuhan-tanda', PES_UJI[2])
        p.keyboard.press('Tab')
        pes = rapat(p.inner_text('[data-poli-asuhan-pes]'))
        ekspektasi = f'{PES_UJI[0]} berkaitan dengan {PES_UJI[1]} ditandai dengan {PES_UJI[2]}'
        sumber = p.input_value('[data-poli-asuhan-sumber="idnt_kode"]')
        d.screenshot(p, keluaran, 'b_panel_asuhan_gizi')
        ok = 'Master IDNT belum diisi' in hint and ada_input and pes == ekspektasi
        return ok, f'Petunjuk={hint!r}; isian manual ada={ada_input}; pratinjau PES={pes!r}; sumber isian={sumber!r}'
    uji('b-1 Ahli gizi: "Master IDNT belum diisi", isian manual, pratinjau PES satu kalimat', p, b1)

    def b2():
        status = simpan_langkah(p)
        muat_ulang(p)
        pes = rapat(p.inner_text('[data-poli-asuhan-pes]'))
        nilai = p.input_value('#poli-asuhan-idnt')
        baca = rapat(p.inner_text('[data-poli-asuhan-grup="keperawatan"] [data-poli-asuhan-baca]'))
        n_kontrol = p.locator('[data-poli-asuhan-grup="keperawatan"] input, [data-poli-asuhan-grup="keperawatan"] select').count()
        ekspektasi = f'{PES_UJI[0]} berkaitan dengan {PES_UJI[1]} ditandai dengan {PES_UJI[2]}'
        utuh = (sdki.kode in baca and sdki.nama in baca and pilihan['slki'] in baca and pilihan['siki'] in baca)
        d.screenshot(p, keluaran, 'b_setelah_simpan_gizi')
        ok = status.startswith('Tersimpan') and pes == ekspektasi and nilai == PES_UJI[0] and utuh and n_kontrol == 0
        return ok, (f'Status={status!r}; setelah muat ulang IDNT={nilai!r}; PES={pes!r}; keperawatan baca-saja '
                    f'(kontrol={n_kontrol}): {potong(baca, 350)!r}; isian perawat utuh={utuh}')
    uji('b-2 Ahli gizi: simpan, PES tersimpan, keperawatan utuh dan baca-saja dengan nama', p, b2)

    # ---- c. Apoteker
    p = pg('apoteker')

    def c1():
        buka(p, v1)
        masalah = MasterDrp.objects.filter(jenis='MASALAH').order_by('kode').first()
        penyebab = MasterDrp.objects.filter(jenis='PENYEBAB').order_by('kode').first()
        pilihan['drp_m'], pilihan['drp_p'] = masalah, penyebab
        ketik(p, '#poli-asuhan-drp-masalah', masalah.kode)
        tunggu_saran(p, 'drp_masalah')
        om = opsi_datalist(p, 'drp_masalah')
        p.keyboard.press('Tab')
        p.wait_for_function(
            "() => /perlu verifikasi/.test(document.querySelector('[data-poli-asuhan-nama=\"drp_masalah\"]').textContent)")
        nama_m = rapat(p.inner_text('[data-poli-asuhan-nama="drp_masalah"]'))
        ketik(p, '#poli-asuhan-drp-penyebab', penyebab.kode)
        tunggu_saran(p, 'drp_penyebab')
        op = opsi_datalist(p, 'drp_penyebab')
        p.keyboard.press('Tab')
        p.wait_for_function(
            "() => /perlu verifikasi/.test(document.querySelector('[data-poli-asuhan-nama=\"drp_penyebab\"]').textContent)")
        nama_p = rapat(p.inner_text('[data-poli-asuhan-nama="drp_penyebab"]'))
        penanda = [o for o in om + op if 'perlu verifikasi' in o[1]]
        sumber = {k: p.input_value(f'[data-poli-asuhan-sumber="{k}"]') for k in ('drp_masalah', 'drp_penyebab')}
        d.screenshot(p, keluaran, 'c_panel_asuhan_apoteker')
        ok = bool(om) and bool(op) and len(penanda) >= 1 and 'perlu verifikasi' in nama_m and 'perlu verifikasi' in nama_p
        return ok, (f'Cari masalah {masalah.kode!r}: {len(om)} opsi, contoh {om[:2]}; cari penyebab {penyebab.kode!r}: '
                    f'{len(op)} opsi, contoh {op[:2]}; opsi bertanda perlu verifikasi={len(penanda)}; nama terpilih: '
                    f'{nama_m!r} / {nama_p!r}; sumber={sumber}')
    uji('c-1 Apoteker: cari DRP masalah dan penyebab, penanda "perlu verifikasi"', p, c1)

    def c2():
        status = simpan_langkah(p)
        muat_ulang(p)
        m, pb = pilihan['drp_m'], pilihan['drp_p']
        nilai = (p.input_value('#poli-asuhan-drp-masalah'), p.input_value('#poli-asuhan-drp-penyebab'))
        k_baca = rapat(p.inner_text('[data-poli-asuhan-grup="keperawatan"] [data-poli-asuhan-baca]'))
        g_baca = rapat(p.inner_text('[data-poli-asuhan-grup="gizi"] [data-poli-asuhan-baca]'))
        utuh = sdki.kode in k_baca and pilihan['slki'] in k_baca and PES_UJI[0] in g_baca and PES_UJI[1] in g_baca
        ok = status.startswith('Tersimpan') and nilai == (m.kode, pb.kode) and utuh
        return ok, (f'Status={status!r}; setelah muat ulang DRP={nilai}; keperawatan baca-saja: {potong(k_baca, 200)!r}; '
                    f'gizi baca-saja: {potong(g_baca, 260)!r}; isian lain utuh={utuh}')
    uji('c-2 Apoteker: simpan, muat ulang, keperawatan dan gizi utuh', p, c2)

    # ---- d. Kasir
    p = pg('kasir')
    ctx_k = konteks['kasir'][0] if 'kasir' in konteks else None

    def d1():
        r = buka(p, v1)
        kontrol = p.locator('[data-poli-asuhan] input, [data-poli-asuhan] select, [data-poli-asuhan] textarea').count()
        nama_asuhan = p.locator('[name^="asuhan_"], [name^="sumber_isian"]').count()
        tombol = p.locator('#poli-step-form button[type="submit"]').count()
        d.screenshot(p, keluaran, 'd_langkah9_kasir')
        ok = r.status == 200 and kontrol == 0 and nama_asuhan == 0 and tombol == 0
        return ok, (f'HTTP {r.status}; kontrol isian di panel asuhan={kontrol}; elemen bernama asuhan_*/sumber_isian={nama_asuhan}; '
                    f'tombol simpan langkah={tombol}')
    uji('d-1 Kasir: Langkah 9 hanya baca, tanpa kontrol asuhan', p, d1)

    def d2():
        url_master = f"{base}{reverse('pasien:poli_asuhan_master', args=[v1.pk])}"
        hasil = {}
        for jenis, q in (('drp_masalah', 'P'), ('slki', 'a'), ('siki', 'a'), ('idnt', 'a')):
            r = ctx_k.request.get(url_master, params={'jenis': jenis, 'q': q})
            hasil[jenis] = r.status
        return all(v == 403 for v in hasil.values()), f'Status HTTP langsung ke poli_asuhan_master per jenis: {hasil}'
    uji('d-2 Kasir: poli_asuhan_master (drp_masalah, slki, siki, idnt) menjawab 403', p, d2)

    # ---- e. DPJP
    p = pg('dpjp')

    def e1():
        r = buka(p, v1)
        nama = [p.locator(f'[name="{n}"]').count() for n in (
            'asuhan_keperawatan.sdki_kode', 'asuhan_gizi.idnt_kode', 'asuhan_farmasi.drp_masalah')]
        nilai0 = {'sdki': p.input_value('#poli-asuhan-sdki'), 'idnt': p.input_value('#poli-asuhan-idnt'),
                  'drp': p.input_value('#poli-asuhan-drp-masalah')}
        d.screenshot(p, keluaran, 'e_panel_asuhan_dpjp')
        ok = r.status == 200 and nama == [1, 1, 1]
        return ok, f'HTTP {r.status}; kontrol SDKI/IDNT/DRP masing-masing ada={nama}; nilai awal={nilai0}'
    uji('e-1 DPJP: tiga kelompok bisa diisi', p, e1)

    def e2():
        baru = PES_UJI[1] + ' (diubah DPJP)'
        p.fill('#poli-asuhan-etiologi', baru)
        p.keyboard.press('Tab')
        status = simpan_langkah(p)
        muat_ulang(p)
        et = p.input_value('#poli-asuhan-etiologi')
        sdki_v = p.input_value('#poli-asuhan-sdki')
        slki_v = p.input_value('#poli-asuhan-slki')
        drp = (p.input_value('#poli-asuhan-drp-masalah'), p.input_value('#poli-asuhan-drp-penyebab'))
        idnt = p.input_value('#poli-asuhan-idnt')
        ok = (status.startswith('Tersimpan') and et == baru and sdki_v == sdki.kode and slki_v == pilihan['slki']
              and drp == (pilihan['drp_m'].kode, pilihan['drp_p'].kode) and idnt == PES_UJI[0])
        return ok, (f'Status={status!r}; etiologi setelah muat ulang={et!r}; SDKI={sdki_v}, SLKI={slki_v}; '
                    f'DRP={drp}; IDNT={idnt!r}')
    uji('e-2 DPJP: ubah satu isian gizi, simpan, kelompok lain utuh', p, e2)

    # ---- f. E-resep
    def f1():
        r = buka(p, v1)
        n_cari = p.locator('[data-poli-rx-cari]').count()
        pn = pg('perawat')
        buka(pn, v1)
        n_cari_perawat = pn.locator('[data-poli-rx-cari]').count()
        return n_cari == 1 and n_cari_perawat == 0, (
            f'DPJP: kotak cari={n_cari}; perawat: kotak cari={n_cari_perawat}')
    uji('f-1 E-resep Bedah: kotak cari ada untuk DPJP, tidak untuk perawat', p, f1)

    def f2():
        buka(p, v1)
        ketik(p, '[data-poli-rx-cari]', 'Uji Obat')
        p.wait_for_selector('[data-poli-rx-cari-pilih]')
        p.wait_for_function("() => document.querySelectorAll('[data-poli-rx-cari-pilih]').length >= 3")
        hasil = p.eval_on_selector_all(
            '[data-poli-rx-cari-pilih]',
            "els => els.map(e => [e.querySelector('.poli-rx-cari-nama').textContent,"
            " Array.from(e.querySelectorAll('[data-flag]')).map(b => b.getAttribute('data-flag') + ':' + b.textContent)])")
        peta = {nama: tanda for nama, tanda in hasil}
        ok = (peta.get('Uji Obat Tinggi Risiko') == ['HIGH_ALERT:High Alert']
              and peta.get('Uji Obat Serupa') == ['LASA:LASA'] and peta.get('Uji Obat Biasa') == [])
        try:
            p.locator('[data-poli-rx]').screenshot(path=str(Path(keluaran) / 'f_hasil_cari_lencana.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(p, keluaran, 'f_hasil_cari_lencana')
        return ok, f'Hasil pencarian "Uji Obat" (nama -> lencana): {peta}'
    uji('f-2 Hasil cari produk: lencana High Alert dan LASA, produk biasa tanpa lencana', p, f2)

    def f3():
        ha = p.locator('[data-poli-rx-cari-pilih]', has_text='Tinggi Risiko')
        ha.click()
        n1 = p.locator('[data-poli-rx-row]').count()
        ha.click()
        n2 = p.locator('[data-poli-rx-row]').count()
        status2 = rapat(p.inner_text('[data-poli-rx] [data-poli-status]'))
        p.locator('[data-poli-rx-cari-pilih]', has_text='Serupa').click()
        n3 = p.locator('[data-poli-rx-row]').count()
        ok = n1 == 1 and n2 == 1 and n3 == 2
        return ok, f'Baris setelah klik pertama={n1}; setelah klik produk sama lagi={n2} (status {status2!r}); setelah produk kedua={n3}'
    uji('f-3 Klik hasil menambah satu baris; produk sama tidak ganda', p, f3)

    def f4():
        baris = p.locator('[data-poli-rx-row]')
        for i in range(baris.count()):
            b = baris.nth(i)
            b.locator('[data-poli-rx-dose]').fill('1')
            b.locator('[data-poli-rx-dose-unit]').fill('tablet')
            b.locator('[data-poli-rx-times]').fill('2')
            b.locator('[data-poli-rx-days]').fill('3')
            b.locator('[data-poli-rx-route]').fill('PO')
        depo = p.locator('[data-poli-rx-depo] option').count()
        if depo > 1:
            p.select_option('[data-poli-rx-depo]', index=1)
        p.click('[data-poli-rx-save]')
        p.wait_for_function(
            "() => /tersimpan|ditolak|Belum|Gagal|[Gg]alat|:/.test(document.querySelector('[data-poli-rx] [data-poli-status]').textContent)")
        status = rapat(p.inner_text('[data-poli-rx] [data-poli-status]'))
        muat_ulang(p)
        draf = p.eval_on_selector_all(
            '[data-poli-rx-row]',
            "els => els.map(r => [r.querySelector('[data-poli-rx-name]').firstChild.textContent.trim(),"
            " Array.from(r.querySelectorAll('[data-flag]')).map(b => b.getAttribute('data-flag'))])")
        peta = {nama: tanda for nama, tanda in draf}
        try:
            p.locator('[data-poli-rx]').screenshot(path=str(Path(keluaran) / 'f_draf_lencana.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(p, keluaran, 'f_draf_lencana')
        ok = ('tersimpan' in status and peta.get('Uji Obat Tinggi Risiko') == ['HIGH_ALERT']
              and peta.get('Uji Obat Serupa') == ['LASA'])
        return ok, f'Opsi depo={depo}; status simpan={status!r}; draf setelah muat ulang (nama -> lencana)={peta}'
    uji('f-4 Isi dosis, simpan draf resep; setelah muat ulang item draf berlencana', p, f4)

    def f5():
        url = f"{base}{reverse('pasien:poli_resep_cari', args=[v1.pk])}"
        r = konteks['perawat'][0].request.get(url, params={'q': 'Uji'})
        return r.status == 403, f'Perawat membuka poli_resep_cari langsung: HTTP {r.status}'
    uji('f-5 Perawat: poli_resep_cari menjawab 403', pg('perawat'), f5)

    # ---- g. RM lengkap
    def g1():
        buka(p, v1, 10)
        tautan = p.locator('a:has-text("Cetak RM Lengkap")')
        href = tautan.first.get_attribute('href') if tautan.count() else None
        sumber = 'tautan Langkah 10'
        if not href:
            href = reverse('pasien:bedah_rm_lengkap_pdf', args=[v1.pk])
            sumber = 'URL reverse (tautan Langkah 10 tidak ditemukan)'
        r = konteks['dpjp'][0].request.get(base + href if href.startswith('/') else href)
        tipe = r.headers.get('content-type', '')
        from io import BytesIO
        from pypdf import PdfReader
        isi_pdf = rapat('\n'.join((h.extract_text() or '') for h in PdfReader(BytesIO(r.body())).pages))
        (Path(keluaran) / 'rm_lengkap_teks.txt').write_text(isi_pdf, encoding='utf-8')
        slki_o = __import__('klinis.models', fromlist=['SlkiLuaran']).SlkiLuaran.objects.get(kode=pilihan['slki'])
        siki_o = __import__('klinis.models', fromlist=['SikiIntervensi']).SikiIntervensi.objects.get(kode=pilihan['siki'])
        et = PES_UJI[1] + ' (diubah DPJP)'
        pes = f'{PES_UJI[0]} berkaitan dengan {et} ditandai dengan {PES_UJI[2]}'
        cek = {
            'bagian Asuhan Terstruktur': 'Asuhan Terstruktur' in isi_pdf,
            'SDKI kode+nama': sdki.kode in isi_pdf and sdki.nama in isi_pdf,
            'SLKI kode+nama': slki_o.kode in isi_pdf and slki_o.nama in isi_pdf,
            'SIKI kode+nama': siki_o.kode in isi_pdf and siki_o.nama in isi_pdf,
            'IDNT': PES_UJI[0] in isi_pdf,
            'PES satu kalimat': pes in isi_pdf,
            'DRP masalah kode+nama': pilihan['drp_m'].kode in isi_pdf and pilihan['drp_m'].label in isi_pdf,
            'DRP penyebab kode+nama': pilihan['drp_p'].kode in isi_pdf and pilihan['drp_p'].label in isi_pdf,
        }
        ok = r.status == 200 and 'application/pdf' in tipe and all(cek.values())
        potongan = isi_pdf[isi_pdf.find('Asuhan Terstruktur'):][:420] if 'Asuhan Terstruktur' in isi_pdf else potong(isi_pdf, 200)
        return ok, (f'HTTP {r.status} ({sumber}); Content-Type={tipe}; ukuran={len(r.body())} bita; pemeriksaan teks={cek}; '
                    f'kutipan PDF: {potongan!r}')
    uji('g RM lengkap (PDF): 200 application/pdf, bagian asuhan terstruktur bernama, PES satu kalimat', p, g1)

    # ---- h. Poli Jantung
    pj = pg('dpjp_j')

    def h1():
        r = buka(pj, vj, 9)
        html = pj.content()
        panel = pj.locator('[data-poli-asuhan]').count()
        skrip = 'poli-asuhan.js' in html
        cari = pj.locator('[data-poli-rx-cari]').count()
        lencana = pj.locator('.pj-flag, [data-flag]').count()
        draf = pj.locator('[data-poli-rx-row]').count()
        ada_draf = 'OBATJANTUNGUJI' in html
        buka(pj, vj, 8)
        hint8 = 'Master IDNT belum tersedia' in pj.content()
        d.screenshot(pj, keluaran, 'h_jantung_langkah9')
        ok = (r.status == 200 and panel == 0 and not skrip and cari == 0 and lencana == 0 and ada_draf and hint8)
        return ok, (f'HTTP {r.status}; panel data-poli-asuhan={panel}; poli-asuhan.js dimuat={skrip}; kotak cari={cari}; '
                    f'lencana pj-flag/data-flag={lencana}; baris draf tampil={draf} (nama draf ada={ada_draf}, '
                    f'snapshot flags HIGH_ALERT+LASA); petunjuk gizi lama "Master IDNT belum tersedia" di Langkah 8={hint8}. '
                    f'Catatan: Jantung tidak punya kotak cari produk, jadi lencana hasil pencarian tidak ada untuk diuji.')
    uji('h Poli Jantung: tanpa panel asuhan, petunjuk gizi lama tetap, tanpa lencana pj-flag', pj, h1)

    # ---- j. Lebar layar
    def j1():
        hasil = {}
        for lebar, tinggi in ((375, 800), (768, 900), (1366, 900)):
            p.set_viewport_size({'width': lebar, 'height': tinggi})
            buka(p, v1, 9)
            ukur = p.evaluate('() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]')
            panel = p.evaluate(
                "() => { const e = document.querySelector('[data-poli-asuhan]'); return e ? [e.scrollWidth, e.clientWidth] : null; }")
            hasil[lebar] = {'scrollWidth': ukur[0], 'clientWidth': ukur[1], 'panel(scroll,client)': panel}
            if lebar == 375:
                d.screenshot(p, keluaran, 'j_langkah9_375')
                try:
                    p.locator('[data-poli-asuhan]').screenshot(path=str(Path(keluaran) / 'j_panel_asuhan_375.png'))
                except Exception:  # noqa: BLE001
                    pass
        p.set_viewport_size({'width': 1366, 'height': 900})
        ok = all(v['scrollWidth'] <= v['clientWidth'] for v in hasil.values())
        return ok, f'Langkah 9 Bedah (DPJP): {hasil}'
    uji('j Lebar layar 375/768/1366: scrollWidth <= clientWidth', p, j1)

    # ---- i. Galat JavaScript
    semua = []
    for peran, kol in pengumpul:
        semua += [f'[{peran}] {g}' for g in kol.galat]
    laporan.butir('i Galat JavaScript di semua halaman yang dikunjungi', not semua,
                  f'{len(semua)} galat; halaman: {sorted(set(halaman_dikunjungi))}; ' + ('; '.join(semua[:10]) or '0 galat konsol/pageerror'))

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban Fase 4 Poli Bedah', isi))
