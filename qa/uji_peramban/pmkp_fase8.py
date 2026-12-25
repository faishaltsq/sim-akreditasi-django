"""Uji peramban Fase 8 Program Kerja: unduhan dokumen (PDF, Word, Excel).

Unit, akun, program, dan isinya dibuat sendiri (kode UJI8-), karena database CI juga berisi data
demo. Sandi acak hanya hidup di memori. Butir: 1 (PDF 11 Bab), 2 (Word 11 Bab), 3 (Lembar
RK-UNIT), 4 (RAB, konsolidasi, jadwal), 5 (laporan triwulan), 6 (TOR), 7 (pembaca dan unit lain),
8 (1366 dan 390 px), 9 (galat), 10 (Kamus Indikator), 11 (dokumen wajib bangsal). Berkas hasil
unduhan disimpan di folder keluaran. 12 (paket bukti telusur per EP), 13 (bentrok isian bab).
"""
import datetime
import io
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d
from qa.uji_peramban.pmkp_fase3 import Uji

PREFIKS = 'uji.pmkp8.'
PENUTUP = 'Penutup uji peramban Tahap 7.'
LEBAR_UTAMA, LEBAR_PONSEL, TINGGI = 1366, 390, 900


# --------------------------------------------------------------------------- data
def siapkan_data(sandi):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import (
        EvidenceFile, Framework, StandardItem, TautanKelengkapanUnit, UnitKerja,
    )
    from pasien.models import Bed, Ruangan
    from akreditasi.proker_models import (
        BuktiProker, ItemRAB, KegiatanProker, MasalahUnit, ProgramIndikator,
    )
    from akreditasi.proker_services.program import buat_program
    from akreditasi.risiko_models import IndikatorMutu

    call_command('petakan_jenjang_proker', stdout=io.StringIO())
    induk = UnitKerja.objects.filter(is_active=True, jenjang_proker=2).order_by('code').first()
    cap = f'{int(time.time()) % 100000}'

    def unit(kode, nama, jenjang, atasan):
        return UnitKerja.objects.create(
            code=f'UJI8-{kode}{cap}', name=nama, level=jenjang, jenjang_proker=jenjang,
            induk_proker=atasan)

    irin = unit('I', f'Instalasi Uji Delapan {cap}', 3, induk)
    ruang = unit('R', f'Ruang Uji Delapan {cap}', 4, irin)
    lain = unit('L', f'Instalasi Uji Lain {cap}', 3, induk)

    def akun(nama, role, unit_kerja, nama_lengkap):
        user = User.objects.create_user(f'{PREFIKS}{nama}{cap}', password=sandi)
        UserProfile.objects.update_or_create(
            user=user, defaults={'role': role, 'unit_kerja': unit_kerja,
                                 'full_name': nama_lengkap})
        return user

    u = {'l3': akun('l3', 'KEPALA_UNIT', irin, 'Kepala Instalasi Uji'),
         'l4': akun('l4', 'KEPALA_UNIT', ruang, 'Kepala Ruang Uji'),
         'lain': akun('lain', 'KEPALA_UNIT', lain, 'Kepala Instalasi Lain'),
         'baca': akun('baca', 'STAF', irin, 'Staf Pembaca Uji')}
    tahun = timezone.localdate().year
    prog = buat_program(irin, tahun, u['l3'])
    rk = buat_program(ruang, tahun, u['l4'])
    indikator = IndikatorMutu.objects.create(
        nama_indikator=f'Kepatuhan identifikasi pasien {cap}', kode_indikator=f'UJI8-A{cap}',
        unit=irin, jenis='IMU', dimensi_mutu='AMAN', numerator='Patuh', denominator='Pasien',
        target_nilai=90)
    ProgramIndikator.objects.create(program=prog, indikator=indikator, status_penetapan='DISETUJUI')
    MasalahUnit.objects.create(program=prog, judul='Identifikasi pasien belum konsisten')
    for program in (prog, rk):
        for n, (rincian, jadwal) in enumerate((
                ('Pelatihan identifikasi pasien', [2, 3]),
                ('Supervisi kepatuhan identifikasi di ruang rawat', list(range(1, 13)))), 1):
            keg = KegiatanProker.objects.create(
                program=program, urutan=n, rincian=rincian, jadwal_bulan=jadwal,
                pj_teks='Kepala Ruang')
            ItemRAB.objects.create(
                kegiatan=keg, uraian=f'Konsumsi kegiatan {n}', volume=2, satuan='paket',
                harga_satuan=150000)
    for nama in ('alur pasien', 'identifikasi'):
        EvidenceFile.objects.create(
            file_name=f'SPO {nama} {cap}.pdf', kelompok='SOP', status='DRAFT',
            status_metadata='PERLU_KONFIRMASI', file_url=f'https://berkas.test/spo-{cap}.pdf')
    # Ruang dikenali sebagai rawat inap lewat tempat tidurnya; poli tidak punya.
    ruangan = Ruangan.objects.create(
        kode=f'UJI8R{cap}', nama=f'Ruang Uji {cap}', kelas='1', jenis='RANAP', unit_kerja=ruang)
    Bed.objects.create(ruangan=ruangan, kode_bed='1')
    poli = unit('P', f'Poliklinik Uji Delapan {cap}', 4, irin)
    lama = EvidenceFile.objects.create(
        file_name=f'SK lama {cap}.pdf', kelompok='REGULASI', status='VALID',
        status_metadata='DIKONFIRMASI', file_url=f'https://berkas.test/sk-{cap}.pdf',
        berlaku_sampai=timezone.localdate() - datetime.timedelta(days=30))
    TautanKelengkapanUnit.objects.create(unit_kode=ruang.code, kategori='BGS_REG_SDM', berkas=lama)
    # Paket bukti: masalah ber-EP dengan bukti, kegiatan ber-EP tanpa bukti, dan satu bukti lepas.
    eps = list(StandardItem.objects.filter(category__framework=Framework.active()).order_by(
        'category__code', 'code', 'pk')[:2])
    masalah = MasalahUnit.objects.get(program=prog)
    masalah.ep_terkait.add(eps[0])
    prog.kegiatan.order_by('urutan').first().ep_terkait.add(eps[1])
    for pemilik, nama in (({'masalah': masalah}, f'Notulen identifikasi pasien {cap}.pdf'),
                          ({'program': prog}, f'Undangan rapat mutu dengan nama berkas yang sangat '
                                              f'panjang untuk menguji lebar layar ponsel {cap}.pdf')):
        BuktiProker.objects.create(
            jenis='NOTULEN', nama=nama, file_url=f'https://berkas.test/{cap}.pdf', **pemilik)

    return {'eps': eps, 'poli': poli, 'cap': cap, 'u': u, 'prog': prog, 'rk': rk, 'keg': prog.kegiatan.order_by('urutan').first(),
            'ruang': ruang, 'irin': irin}


# --------------------------------------------------------------------------- pembuka berkas
def buka_pdf(path):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return [h.extract_text() or '' for h in pdf.pages]


def gambar_halaman(path, penanda, tujuan):
    """Simpan PNG halaman pertama yang memuat ``penanda``."""
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        for halaman in pdf.pages:
            if penanda in (halaman.extract_text() or ''):
                halaman.to_image(resolution=80).save(str(tujuan))
                return True
    return False


def tanda_jadwal_pdf(path):
    """Jumlah sel 'X' pada tabel jadwal (berkepala Jan sampai Des)."""
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return sum(
            sel == 'X' for h in pdf.pages for t in h.extract_tables()
            if 'Jan' in t[0] and 'Des' in t[0] for baris in t[1:] for sel in baris)


def buka_docx(path):
    """(paragraf, tabel[baris[sel]]) dari berkas Word."""
    from docx import Document
    doc = Document(str(path))
    return ([p.text for p in doc.paragraphs],
            [[[c.text for c in r.cells] for r in t.rows] for t in doc.tables])


def buka_xlsx(path):
    from openpyxl import load_workbook
    buku = load_workbook(path)
    return {ws.title: [[c for c in r] for r in ws.iter_rows(values_only=True)] for ws in buku}


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.conf import settings
    from django.test import Client
    from django.urls import reverse

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    sandi = d.sandi_acak()
    data = siapkan_data(sandi)
    prog, rk, keg = data['prog'], data['rk'], data['keg']

    def layar(program, tahap):
        return reverse('akreditasi:proker_program_layar', args=[program.pk]) + f'?tahap={tahap}'

    url_tor = reverse('akreditasi:proker_tor', args=[prog.pk, keg.pk])
    konteks, pengumpul, galat_5xx = {}, {}, []

    def pg(peran):
        if peran not in konteks:
            ctx = browser.new_context(
                viewport={'width': LEBAR_UTAMA, 'height': TINGGI}, accept_downloads=True)
            ctx.set_default_timeout(30000)
            page = ctx.new_page()
            pengumpul[peran] = d.PengumpulGalat(page)
            page.on('response', lambda r: galat_5xx.append(f'{r.status} {r.url}')
                    if r.status >= 500 else None)
            if '/accounts/login' in d.login(page, data['u'][peran].username, sandi, base):
                raise RuntimeError(f'login {peran} gagal; url akhir {page.url}')
            konteks[peran] = page
        return konteks[peran]

    def buka(page, url):
        page.goto(base + url)
        page.wait_for_load_state('load')

    def unduh(page, nama_tombol):
        """Klik tautan unduh; kembalikan (path tersimpan, nama berkas dari server)."""
        with page.expect_download() as info:
            page.get_by_role('link', name=nama_tombol, exact=True).click()
        nama = info.value.suggested_filename
        path = keluaran / nama
        info.value.save_as(str(path))
        return path, nama

    def b1():
        page = pg('l3')
        buka(page, layar(prog, 7))
        page.fill('#bab-penutup', PENUTUP)
        with page.expect_navigation():
            page.locator('[data-teks-dokumen] button[type="submit"]').click()
        kembali = 'tahap=7' in page.url
        for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            buka(page, layar(prog, 7))
            geser = page.evaluate(
                'document.documentElement.scrollWidth - document.documentElement.clientWidth')
            kembali = kembali and geser <= 0
            page.locator('[data-teks-dokumen]').screenshot(
                path=str(keluaran / f'b1_teks_dokumen_{lebar}.png'))
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        buka(page, layar(prog, 1))
        path, nama = unduh(page, 'Dokumen program (PDF)')
        teks = '\n'.join(buka_pdf(path))
        gantt = gambar_halaman(path, 'Bab VII.', keluaran / 'b1_pdf_gantt.png')
        bulan = all(b in teks for b in ('Jan', 'Feb', 'Mei', 'Agu', 'Des'))
        tanda = tanda_jadwal_pdf(path)
        ok = (nama.endswith('.pdf') and '/' not in nama and 'Bab XI.' in teks
              and 'Belum diisi' in teks and bulan and gantt and tanda == 14 and 'DRAF' in teks
              and kembali and PENUTUP in ' '.join(teks.split()))
        return ok, (f'isian Tahap 7={kembali and PENUTUP in " ".join(teks.split())}; '
                    f'{nama}; {path.stat().st_size} byte; bulan={bulan}; halaman jadwal={gantt}; '
                    f'tanda jadwal={tanda}')
    uji('1 PDF 11 Bab terunduh dan terbaca', None, b1)

    def b2():
        page = pg('l3')
        buka(page, layar(prog, 1))
        path, nama = unduh(page, 'Dokumen program (Word)')
        paragraf, tabel = buka_docx(path)
        gantt = [t for t in tabel if 'Jan' in t[0] and 'Des' in t[0]]
        arsir = gantt and sum(sel == 'X' for baris in gantt[0][1:] for sel in baris)
        teks = '\n'.join(paragraf)
        ok = (nama.endswith('.docx') and 'Bab XI. Penutup & Pengesahan' in paragraf
              and 'Belum diisi' in teks and arsir == 14)
        return ok, f'{nama}; {path.stat().st_size} byte; sel jadwal={arsir}'
    uji('2 Word 11 Bab terunduh dan terbaca', None, b2)

    def b3():
        page = pg('l4')
        buka(page, layar(rk, 1))
        pdf, nama_pdf = unduh(page, 'Lembar rencana kerja (PDF)')
        teks = '\n'.join(buka_pdf(pdf))
        gambar_halaman(pdf, 'BLOK C', keluaran / 'b3_lembar_blok_c.png')
        docx, nama_docx = unduh(page, 'Lembar rencana kerja (Word)')
        paragraf, _ = buka_docx(docx)
        blok = [p[:6] for p in paragraf if p.startswith('BLOK')]
        ok = ('BLOK A' in teks and 'BLOK C' in teks and 'Bab XI.' not in teks
              and blok == ['BLOK A', 'BLOK B', 'BLOK C'])
        return ok, f'{nama_pdf}; {nama_docx}; blok Word={blok}'
    uji('3 Lembar RK-UNIT PDF dan Word', None, b3)

    def b4():
        page = pg('l3')
        buka(page, layar(prog, 7))
        rab, nama_rab = unduh(page, 'RAB program ini (Excel)')
        renop, nama_renop = unduh(page, 'Jadwal kegiatan 12 bulan (Excel)')
        kons, nama_kons = unduh(page, 'RAB beserta unit di bawah (Excel)')
        sheet_rab, sheet_renop, sheet_kons = buka_xlsx(rab), buka_xlsx(renop), buka_xlsx(kons)
        total = sheet_rab['RAB'][-1]
        tanda = sum(sel == 'X' for baris in sheet_renop['Renop'] for sel in baris)
        ok = (600000 in total and tanda == 14 and list(sheet_kons)[0] == 'Ringkasan'
              and data['ruang'].name[:31] in sheet_kons)
        buka(pg('l4'), layar(rk, 7))
        # Tautan RAB ada membuktikan Tahap 7 ruang benar-benar termuat.
        ada_rab = pg('l4').get_by_role('link', name='RAB program ini (Excel)', exact=True).count()
        tanpa = ada_rab == 1 and pg('l4').locator('[data-unduh-konsolidasi]').count() == 0
        return ok and tanpa, (f'{nama_rab}; {nama_renop}; {nama_kons}; total={total}; '
                              f'sheet={list(sheet_kons)}; ruang tanpa konsolidasi={tanpa}')
    uji('4 RAB, konsolidasi, dan jadwal Excel', None, b4)

    def b5():
        page = pg('l3')
        buka(page, layar(prog, 9))
        path, nama = unduh(page, 'Triwulan I')
        teks = '\n'.join(buka_pdf(path))
        gambar_halaman(path, 'Triwulan I', keluaran / 'b5_triwulan.png')
        ok = 'Laporan Triwulan I' in teks and 'Capaian Indikator Mutu' in teks
        return ok, f'{nama}; {path.stat().st_size} byte'
    uji('5 laporan triwulan PDF', None, b5)

    def b6():
        page = pg('l3')
        buka(page, url_tor)
        path, nama = unduh(page, 'TOR (Word)')
        paragraf, _ = buka_docx(path)
        teks = '\n'.join(paragraf)
        ok = nama.endswith('-keg1.docx') and 'Kerangka Acuan' in teks and 'Latar' in teks
        return ok, f'{nama}; {path.stat().st_size} byte'
    uji('6 TOR Word', None, b6)

    def b7():
        page = pg('baca')
        buka(page, layar(prog, 1))
        path, nama = unduh(page, 'Dokumen program (PDF)')
        # Sesi dibuat langsung: login dibatasi 3 kali per menit, sudah terpakai tiga akun lain.
        klien = Client()
        klien.force_login(data['u']['lain'])
        ctx = browser.new_context()
        ctx.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'url': base,
                          'value': klien.cookies[settings.SESSION_COOKIE_NAME].value}])
        rute = [('proker_unduh_pdf', [prog.pk]), ('proker_unduh_docx', [prog.pk]),
                ('proker_unduh_rab', [prog.pk]), ('proker_unduh_renop', [prog.pk]),
                ('proker_unduh_triwulan', [prog.pk, 1]), ('proker_unduh_tor', [keg.pk])]
        status = [ctx.request.get(base + reverse(f'akreditasi:{n}', args=a)).status
                  for n, a in rute]
        ctx.close()
        return path.stat().st_size > 0 and status == [403] * 6, f'pembaca={nama}; unit lain={status}'
    uji('7 pembaca boleh mengunduh, unit lain 403', None, b7)

    def b8():
        page = pg('l3')
        obs, ok = [], True
        for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            for kunci, url, blok in (
                    ('bilah', layar(prog, 1), '[data-zona="3"]'),
                    ('tahap6', layar(prog, 6), '[data-tahap-indikator] [data-unduhan]'),
                    ('tahap7', layar(prog, 7), '[data-tahap-kegiatan] [data-unduhan]'),
                    ('konsolidasi', layar(prog, 7), '[data-konsolidasi]'),
                    ('tahap9', layar(prog, 9), '[data-tahap-monev] [data-unduhan]'),
                    ('tor', url_tor, '[data-tor] [data-unduhan]')):
                buka(page, url)
                geser = page.evaluate(
                    'document.documentElement.scrollWidth - document.documentElement.clientWidth')
                tombol = page.locator(f'{blok} a.btn')
                tinggi = [round(t.bounding_box()['height']) for t in tombol.all()]
                pas = bool(tinggi) and geser <= 0 and (lebar > 991 or min(tinggi) >= 44)
                ok = ok and pas
                obs.append(f'{kunci} {lebar}px: geser={geser}, tinggi={tinggi}')
                page.locator(blok).screenshot(path=str(keluaran / f'b8_{kunci}_{lebar}.png'))
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        return ok, '; '.join(obs)
    uji('8 tombol unduh di 1366 dan 390 px (44 px, tanpa geser)', None, b8)

    def b10():
        page = pg('l3')
        buka(page, layar(prog, 6))
        pdf, nama_pdf = unduh(page, 'Kamus Indikator (PDF)')
        teks = '\n'.join(buka_pdf(pdf))
        gambar_halaman(pdf, 'Daftar Indikator', keluaran / 'b10_kamus.png')
        docx, nama_docx = unduh(page, 'Kamus Indikator (Word)')
        _, tabel = buka_docx(docx)
        elemen = [t for t in tabel if t[0] == ['No', 'Elemen', 'Isi']]
        ok = (nama_pdf.startswith('Kamus-') and nama_docx.endswith('.docx')
              and 'Kepatuhan identifikasi pasien' in teks and 'Penanggung jawab' in teks
              and [len(t) for t in elemen] == [21])
        return ok, f'{nama_pdf}; {nama_docx}; tabel elemen={len(elemen)}'
    uji('10 Kamus Indikator PDF dan Word', None, b10)

    def b11():
        page = pg('l4')
        ruang, cap = data['ruang'], data['cap']
        url = reverse('akreditasi:proker_dokumen_wajib', args=[ruang.pk])
        kartu = '[data-kategori="BGS_SPO_ALUR"]'
        status = lambda p: p.locator(f'{kartu} [data-status]').inner_text()

        def tautkan(p):
            p.locator(kartu).get_by_role('link', name='Tautkan berkas ke').click()
            p.fill('#cari-berkas', f'SPO alur pasien {cap}')
            p.get_by_role('button', name='Cari', exact=True).click()
            p.get_by_role('radio').check()
            p.get_by_role('button', name='Tautkan berkas terpilih').click()
            p.wait_for_load_state('load')

        def ukur(nama):
            baik, obs = True, []
            for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
                page.set_viewport_size({'width': lebar, 'height': TINGGI})
                page.reload()
                geser = page.evaluate(
                    'document.documentElement.scrollWidth - document.documentElement.clientWidth')
                sasaran = page.locator(
                    '[data-dokumen-wajib] :is(.btn, .form-control, .pmkp-tautan-sentuh, summary, '
                    '.pmkp-aksi-berkas a, .pmkp-pilihan-berkas):visible')
                tinggi = [round(t.bounding_box()['height']) for t in sasaran.all()]
                pas = geser <= 0 and bool(tinggi) and (lebar > 991 or min(tinggi) >= 44)
                baik = baik and pas
                obs.append(f'{nama} {lebar}px: geser={geser}, tinggi min={min(tinggi, default=0)}')
                page.screenshot(path=str(keluaran / f'b11_{nama}_{lebar}.png'), full_page=True)
            page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
            return baik, obs

        buka(page, layar(rk, 1))
        page.get_by_role('link', name='Dokumen wajib bangsal (14 kategori)').first.click()
        page.wait_for_load_state('load')
        awal = (page.locator('[data-kategori]').count(), status(page))
        page.locator(kartu).get_by_role('link', name='Tautkan berkas ke').click()
        ok_pilih, obs_pilih = ukur('pilih')
        buka(page, url)
        tautkan(page)
        tertaut = status(page)
        page.locator(kartu).get_by_role('link', name='Lepas tautan').click()
        ok_lepas, obs_lepas = ukur('konfirmasi')
        page.get_by_role('button', name='Ya, lepas tautan').click()
        page.wait_for_load_state('load')
        dilepas = status(page)
        # Tanpa JavaScript, memakai sesi yang sama.
        tanpa_js = browser.new_context(java_script_enabled=False)
        tanpa_js.add_cookies(page.context.cookies())
        polos = tanpa_js.new_page()
        polos.goto(base + url)
        tautkan(polos)
        tertaut_tanpa_js = status(polos)
        tanpa_js.close()
        buka(page, url)
        page.locator(f'{kartu} summary').click()
        ok_daftar, obs_daftar = ukur('daftar')
        atas = pg('l3')
        buka(atas, reverse('akreditasi:proker_dokumen_wajib', args=[data['irin'].pk]))
        baris = atas.locator('[data-dokumen-wajib] tbody tr').filter(has_text=ruang.name)
        ringkas = baris.locator('td').all_inner_texts()
        for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
            atas.set_viewport_size({'width': lebar, 'height': TINGGI})
            atas.screenshot(path=str(keluaran / f'b11_ringkasan_{lebar}.png'), full_page=True)
        atas.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        kedaluwarsa = page.locator('[data-kategori="BGS_REG_SDM"]').inner_text()
        ok_lama = ('Draf' in kedaluwarsa and 'Berkas tertaut sudah kedaluwarsa.' in kedaluwarsa
                   and f'SK lama {cap}.pdf' in kedaluwarsa and 'Kedaluwarsa ' in kedaluwarsa)
        buka(atas, reverse('akreditasi:proker_dokumen_wajib', args=[data['poli'].pk]))
        teks_poli = atas.locator('[data-dokumen-wajib]').inner_text()
        ok_poli = ('Daftar ini berlaku untuk unit rawat inap.' in teks_poli
                   and atas.locator('[data-dokumen-wajib] form').count() == 0)
        for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
            atas.set_viewport_size({'width': lebar, 'height': TINGGI})
            atas.screenshot(path=str(keluaran / f'b11_bukan_rawat_inap_{lebar}.png'))
        atas.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        ok = (ok_lama and ok_poli and awal == (14, 'Belum') and tertaut == 'Draf' and dilepas == 'Belum'
              and tertaut_tanpa_js == 'Draf' and ringkas == ['0', '2', '12']
              and ok_pilih and ok_lepas and ok_daftar)
        return ok, (f'awal={awal}; tertaut={tertaut}; dilepas={dilepas}; '
                    f'tanpa JS={tertaut_tanpa_js}; ringkasan={ringkas}; kedaluwarsa={ok_lama}; '
                    f'poli={ok_poli}; '
                    + '; '.join(obs_pilih + obs_lepas + obs_daftar))
    uji('11 dokumen wajib bangsal: taut, lepas, ringkasan, 1366 dan 390 px', None, b11)

    def b12():
        page = pg('l3')
        kosong, terisi = data['eps'][1], data['eps'][0]
        buka(page, layar(prog, 1))
        page.get_by_role('link', name='Paket bukti telusur per EP', exact=True).click()
        page.wait_for_load_state('load')
        url = page.url
        judul = page.locator('[data-paket-bukti] h3').all_inner_texts()
        tanda = page.locator(f'[data-ep="ep-{kosong.pk}"] [data-ep-kosong]').count()
        lepas = page.locator('[data-ep="ep-tanpa"] [data-butir]').count()
        tautan = page.locator(f'[data-ep="ep-{terisi.pk}"] [data-butir] a')
        # Tujuan unduh diperiksa tanpa mengikuti pengalihan ke penyimpanan.
        unduh_bukti = page.context.request.get(
            base + tautan.get_attribute('href'), max_redirects=0).status
        ok, obs = True, []
        for lebar in (LEBAR_UTAMA, LEBAR_PONSEL):
            page.set_viewport_size({'width': lebar, 'height': TINGGI})
            page.reload()
            geser = page.evaluate(
                'document.documentElement.scrollWidth - document.documentElement.clientWidth')
            tinggi = [round(t.bounding_box()['height'])
                      for t in page.locator('[data-paket-bukti] a:visible').all()]
            ok = ok and geser <= 0 and bool(tinggi) and (lebar > 991 or min(tinggi) >= 44)
            obs.append(f'{lebar}px: geser={geser}, tinggi min={min(tinggi, default=0)}')
            page.screenshot(path=str(keluaran / f'b12_paket_{lebar}.png'), full_page=True)
        page.set_viewport_size({'width': LEBAR_UTAMA, 'height': TINGGI})
        path, nama = unduh(page, 'Indeks bukti (PDF)')
        teks = ' '.join('\n'.join(buka_pdf(path)).split())
        gambar_halaman(path, 'Paket Bukti Telusur', keluaran / 'b12_paket_pdf.png')
        ok_pdf = (nama.startswith('Paket-bukti-') and terisi.code in teks and kosong.code in teks
                  and 'Belum ada bukti' in teks and 'Belum tertaut EP' in teks
                  and 'berkas.test' not in teks)
        tanpa_js = browser.new_context(java_script_enabled=False)
        tanpa_js.add_cookies(page.context.cookies())
        polos = tanpa_js.new_page()
        polos.goto(url)
        butir_tanpa_js = polos.locator('[data-butir]').count()
        tanpa_js.close()
        klien = Client()
        klien.force_login(data['u']['lain'])
        ctx = browser.new_context()
        ctx.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'url': base,
                          'value': klien.cookies[settings.SESSION_COOKIE_NAME].value}])
        lain = [ctx.request.get(base + reverse(f'akreditasi:{n}', args=[prog.pk])).status
                for n in ('proker_paket_bukti', 'proker_unduh_paket_bukti')]
        ctx.close()
        ok = (ok and ok_pdf and len(judul) == 2 and tanda == 1 and lepas == 1
              and unduh_bukti == 302 and butir_tanpa_js == 2 and lain == [403, 403])
        return ok, (f'EP={len(judul)}; tanda kosong={tanda}; belum tertaut={lepas}; '
                    f'unduh bukti={unduh_bukti}; PDF={nama} ({ok_pdf}); tanpa JS={butir_tanpa_js}; '
                    f'unit lain={lain}; ' + '; '.join(obs))
    uji('12 paket bukti telusur per EP: halaman, PDF, 1366 dan 390 px', None, b12)

    def b13():
        page = pg('l3')
        # Orang kedua memakai sesi langsung: login dibatasi 3 kali per menit.
        from django.contrib.auth.models import User
        from accounts.models import UserProfile
        kedua = User.objects.create_user(f'{PREFIKS}kedua{data["cap"]}', password=sandi)
        UserProfile.objects.update_or_create(
            user=kedua, defaults={'role': 'KEPALA_UNIT', 'unit_kerja': data['irin'],
                                  'full_name': 'Orang Pertama Uji'})
        klien = Client()
        klien.force_login(kedua)
        ctx = browser.new_context()
        ctx.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'url': base,
                          'value': klien.cookies[settings.SESSION_COOKIE_NAME].value}])
        satu = ctx.new_page()
        obs, ok = [], True
        for tahap, bab in ((4, 'pendahuluan'), (7, 'evaluasi_pelaporan')):
            isian, pertama = f'#bab-{bab}', f'Teks orang pertama tahap {tahap}'
            ketikan = f'Ketikan saya tahap {tahap}'
            buka(page, layar(prog, tahap))
            buka(satu, layar(prog, tahap))
            satu.fill(isian, pertama)
            with satu.expect_navigation():
                satu.locator(f'form:has({isian}) button[type="submit"]').click()
            page.fill(isian, ketikan)
            with page.expect_navigation():
                page.locator(f'form:has({isian}) button[type="submit"]').click()
            pesan = 'Tidak ada bab yang disimpan. Salin isian Anda di bawah' in (
                page.locator('body').inner_text())
            terlihat = page.input_value(isian) == ketikan
            alamat = page.url.endswith(layar(prog, tahap))
            page.locator(f'form:has({isian})').screenshot(
                path=str(keluaran / f'b13_bentrok_tahap{tahap}.png'))
            metode = []

            def catat(r):
                if r.is_navigation_request():
                    metode.append(r.method)
            page.on('request', catat)
            page.reload()
            page.wait_for_load_state('load')
            page.remove_listener('request', catat)
            muat = page.input_value(isian) == pertama and metode == ['GET']
            ok = ok and pesan and terlihat and alamat and muat
            obs.append(f'tahap {tahap}: pesan={pesan}; ketikan terlihat={terlihat}; '
                       f'alamat layar={alamat}; muat ulang={metode}, teks pertama={muat}')
        ctx.close()
        return ok, '; '.join(obs)
    uji('13 bentrok isian bab Tahap 4 dan 7: ketikan tetap, muat ulang menampilkan teks pertama',
        None, b13)

    galat = [g for k in pengumpul.values() for g in k.galat]
    laporan.butir('9 tanpa galat konsol dan tanpa 5xx', bool(konteks) and not galat and not galat_5xx,
                  f'{len(konteks)} akun; galat={galat[:10]}; 5xx={galat_5xx[:10]}')


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban PMKP Fase 8: unduhan dokumen', isi))
