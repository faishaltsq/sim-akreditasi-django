"""Uji peramban penutup Fase 5 Poli Bedah v2.3 (nilai rujukan, non-katalog/eksternal, consent, pratinjau berkas).

Berjalan di runner GitHub Actions dengan SQLite baru. Semua data dummy dibuat di sini lewat
ORM dan perintah manajemen; akun memakai sandi acak yang tidak pernah dicetak.
"""
import io
import json
import os
import re
import sys
import tempfile
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
NAMA_NK_LUAR = 'Histopatologi Luar Uji'
NAMA_NK_DALAM = 'Tes Internal NonKatalog Uji'
JUDUL_SPO = 'SPO Cuci Tangan Bedah Uji'
KALIMAT = 'Prosedur cuci tangan bedah sesuai pedoman. '
RUJUKAN_BELUM = 'Nilai rujukan belum ditetapkan lab'


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


def buat_pdf(teks):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    if teks:
        for i in range(4):
            c.drawString(40, 800 - 20 * i, teks[i * 100:(i + 1) * 100])
    c.showPage()
    c.save()
    return buf.getvalue()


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
def siapkan_data(laporan, keluaran):
    """Uji balik migrasi, lalu data uji dummy. Mengembalikan kamus data."""
    from django.contrib.auth.models import Permission, User
    from django.core.files.base import ContentFile
    from django.core.management import call_command
    from django.utils import timezone

    # 1. Uji balik migrasi
    keluar = io.StringIO()
    try:
        call_command('migrate', 'akreditasi', '0070', '--noinput', stdout=keluar)
        call_command('migrate', 'pasien', '0068', '--noinput', stdout=keluar)
        call_command('migrate', 'klinis', '0013', '--noinput', stdout=keluar)
        mundur = keluar.getvalue()
        call_command('migrate', '--noinput', stdout=keluar)
        penuh = keluar.getvalue()
        baris = [b.strip() for b in penuh.splitlines() if 'Unapplying' in b or 'Applying' in b]
        wajib = ['akreditasi.0071', 'pasien.0069', 'pasien.0070', 'pasien.0071', 'klinis.0014', 'klinis.0015']
        kurang = []
        for nama in wajib:
            if not any(b.startswith('Unapplying ' + nama) for b in baris):
                kurang.append('Unapplying ' + nama)
            if not any(b.startswith('Applying ' + nama) for b in baris):
                kurang.append('Applying ' + nama)
        laporan.butir('Uji balik migrasi (akreditasi 0070, pasien 0068, klinis 0013, lalu migrate)',
                      not kurang,
                      f'Tidak ditemukan: {kurang or "tidak ada"}; baris: ' + ' | '.join(baris))
        del mundur
    except Exception as exc:  # noqa: BLE001
        laporan.butir('Uji balik migrasi (akreditasi 0070, pasien 0068, klinis 0013, lalu migrate)',
                      False, f'{type(exc).__name__}: {exc}')
        call_command('migrate', '--noinput', stdout=io.StringIO())

    from accounts.models import UserProfile
    from akreditasi.models import (Category, EvidenceFile, EvidenceReq, Framework, StandardItem,
                                   UnitKerja)
    from klinis.models import ItemPenunjang, KategoriPenunjang, TarifPenunjang
    from pasien.models import KunjunganPasien, Pasien, PenugasanDpjpEpisode
    from pasien.services.igd_assessment_workflow import save_step

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi

    def unit(kode, nama, parent=None):
        return UnitKerja.objects.get_or_create(
            code=kode, defaults={'name': nama, 'level': 3, 'parent': parent})[0]

    unit_b = unit('POLI-BEDAH', 'Poliklinik Spesialis Bedah')
    unit_j = unit('POLI-JANTUNG', 'Poliklinik Jantung')
    unit_lab = unit('LAB-BDRS', 'Laboratorium')
    unit('RAD', 'Radiologi')
    unit('PATOLOGI-MIKRO', 'Patologi')
    unit('KSM-PD', 'KSM Penyakit Dalam')
    induk_lab = unit('INST-LAB', 'Instalasi Laboratorium')
    sub_lab = unit('HEMA', 'Hematologi', induk_lab)
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')

    def akun(username, profesi, unit_kerja, role='STAF_NAKES', staf=False):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'profesi': profesi, 'unit_kerja': unit_kerja,
                              'full_name': f'Akun Uji {username}'})
        if staf:
            u.is_staff = True
            u.save()
            u.user_permissions.add(*Permission.objects.filter(content_type__model='nilairujukan'))
        return u

    admin = User.objects.create_user('uji.admin.rs', password=sandi)
    UserProfile.objects.update_or_create(user=admin, defaults={'role': 'ADMIN_RS', 'unit_kerja': unit_b})
    perawat = akun('uji.perawat.bedah', 'PERAWAT', unit_b)
    kasir = akun('uji.kasir.bedah', 'PEREKAM_MEDIS', unit_b)
    dpjp_j = akun('uji.dpjp.jantung', 'DOKTER_SPESIALIS', unit_j)
    analis = akun('uji.analis.lab', 'ANALIS_LAB', unit_lab)
    peninjau = akun('uji.peninjau.bedah', 'DOKTER_SPESIALIS', unit_b)
    kepala_lab = akun('uji.kepala.lab', '', sub_lab, role='KEPALA_UNIT', staf=True)
    biasa = akun('uji.staf.biasa', 'PERAWAT', induk_lab, staf=True)
    tamu = User.objects.create_user('uji.tamu.tanpaprofil', password=sandi)

    # Katalog penunjang Bedah (butuh peninjau dan unit tujuan), lalu item dan tarif.
    call_command('seed_poli_bedah_penunjang', reviewer=peninjau.username, verbosity=0)
    call_command('seed_poli_jantung_penunjang', reviewer=peninjau.username, verbosity=0)
    kemarin = timezone.localdate() - timedelta(days=1)
    item_risiko = ItemPenunjang.objects.get(kode='bedah-hbsag')
    ItemPenunjang.objects.filter(pk=item_risiko.pk).update(butuh_consent=True)
    item_risiko.refresh_from_db()
    TarifPenunjang.objects.create(item=item_risiko, penjamin='UMUM', nominal=50000, valid_from=kemarin)

    l1 = KategoriPenunjang.objects.create(kode='uji5-k1', nama='K1', level=1)
    l2 = KategoriPenunjang.objects.create(kode='uji5-k2', nama='K2', level=2, parent=l1)
    l3 = KategoriPenunjang.objects.create(kode='uji5-k3', nama='K3', level=3, parent=l2)
    item_k = ItemPenunjang.objects.create(kode='LAB-KALIUM', nama='Kalium', group=l3, jenis_order='LAB',
                                          source_version='UJI-CI')
    item_na = ItemPenunjang.objects.create(kode='LAB-NATRIUM', nama='Natrium', group=l3, jenis_order='LAB',
                                           source_version='UJI-CI')

    pasien_b = Pasien.objects.create(no_rm='UJI5-BEDAH', nama_lengkap='Pasien Uji Bedah Lima',
                                     tanggal_lahir='1980-02-02', jenis_kelamin='L')
    pasien_j = Pasien.objects.create(no_rm='UJI5-JANTUNG', nama_lengkap='Pasien Uji Jantung Lima',
                                     tanggal_lahir='1970-05-05', jenis_kelamin='L')
    hari = timezone.localdate()

    def kunjungan(pasien, nomor, unit_kerja, poli, dokter):
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=nomor, jenis_kunjungan='RAJAL', tanggal_masuk=timezone.now(),
            unit_kerja=unit_kerja, poliklinik=poli)
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dokter, unit=unit_kerja, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timedelta(days=30), is_active=True,
            source_version='UJI-CI-5', assigned_by=admin)
        return v

    v1 = kunjungan(pasien_b, 'UJI5-BDH-1', unit_b, 'POLI_BEDAH', dpjp)
    vj = kunjungan(pasien_j, 'UJI5-JTG-1', unit_j, 'POLI-JANTUNG', dpjp_j)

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

    # Berkas Pusat Berkas Regulasi & SOP: satu VALID berteks, satu DRAFT pembanding.
    fw = Framework.objects.create(name='UJI CI 5', version='UJI')
    cat = Category.objects.create(framework=fw, code='U5', name='Pokja Uji 5')
    std = StandardItem.objects.create(category=cat, code='UJI.5', sub_standard='UJI.5.1',
                                      sub_title='x', description='y')

    def berkas(judul, nama, status, isi=None, nomor='', sampai=None):
        req = EvidenceReq.objects.create(standard_item=std, category_type='R', title=judul)
        f = EvidenceFile.objects.create(requirement=req, file_name=nama, status=status,
                                        nomor_dokumen=nomor, berlaku_sampai=sampai)
        if isi is not None:
            f.file.save(nama, ContentFile(isi), save=True)
        return f

    f_valid = berkas(JUDUL_SPO, 'spo-cuci-uji.pdf', 'VALID', buat_pdf(KALIMAT * 8),
                     nomor='SPO/UJI/001/2026', sampai=date(2027, 1, 31))
    f_draf = berkas('SPO Draf Uji Tidak Boleh Tampil', 'spo-draf-uji.pdf', 'DRAFT', buat_pdf(KALIMAT * 3),
                    nomor='SPO/UJI/002/2026', sampai=date(2027, 1, 31))

    return {
        'sandi': sandi, 'unit_b': unit_b, 'unit_lab': unit_lab, 'v1': v1, 'vj': vj, 'pasien_j': pasien_j,
        'item_k': item_k, 'item_na': item_na, 'item_risiko': item_risiko,
        'f_valid': f_valid, 'f_draf': f_draf,
        'orm': {'dpjp': dpjp, 'perawat': perawat, 'kasir': kasir, 'dpjp_j': dpjp_j, 'analis': analis,
                'kepala_lab': kepala_lab, 'biasa': biasa, 'tamu': tamu},
    }


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse
    from django.utils import timezone
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan, keluaran)
    sandi = data['sandi']
    v1, vj = data['v1'], data['vj']
    U = data['orm']
    keluaran = Path(keluaran)

    from pasien.models import BillingItem, ConsentPenunjang, IgdAssessmentWorkflow, LampiranAsesmen, OrderPenunjang
    from klinis.models import NilaiRujukan
    from pasien.services.penunjang_results import record_result

    konteks = {}
    pengumpul = []
    halaman_dikunjungi = []

    def konteks_baru(peran, lebar=1366):
        ctx = browser.new_context(viewport={'width': lebar, 'height': 900})
        ctx.set_default_timeout(15000)
        page = ctx.new_page()
        pengumpul.append((peran, d.PengumpulGalat(page)))
        return ctx, page

    def masuk(peran, username):
        ctx, page = konteks_baru(peran)
        akhir = d.login(page, username, sandi, base)
        konteks[peran] = (ctx, page)
        if '/accounts/login' in akhir:
            raise RuntimeError(f'login {peran} gagal; url akhir {akhir}')

    def u_langkah(visit, step):
        return f"{base}{reverse('pasien:poli_workflow', args=[visit.pk])}?step={step}"

    def buka(page, visit, step=7):
        url = u_langkah(visit, step)
        halaman_dikunjungi.append(url.replace(base, ''))
        resp = page.goto(url)
        page.wait_for_load_state('networkidle')
        return resp

    def lapis_dua(page):
        """Formulir hasil eksternal ada di Lapis 2; bawaan perawat di Langkah 7 hanya Lapis 1."""
        page.click('[data-poli-layer-mode="L12"]')
        page.locator('[data-poli-hasil-eksternal]').wait_for(state='visible')

    login = {}
    daftar_login = (('perawat', 'uji.perawat.bedah'), ('dpjp', 'uji.dpjp.bedah'), ('kasir', 'uji.kasir.bedah'),
                    ('dpjp_j', 'uji.dpjp.jantung'), ('analis', 'uji.analis.lab'),
                    ('tamu', 'uji.tamu.tanpaprofil'))
    for i, (peran, user) in enumerate(daftar_login):
        # Login dibatasi 8 request per 60 detik per IP (GET+POST = 2 request): jeda setelah tiga login.
        if i and i % 3 == 0:
            time.sleep(62)
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            login[peran] = f'{type(exc).__name__}: {exc}'
    laporan.butir('Login enam akun uji (perawat, DPJP Bedah, kasir, DPJP Jantung, analis, tamu tanpa profil)',
                  not login, 'berhasil: ' + ', '.join(konteks) + ('; gagal: ' + json.dumps(login) if login else ''))

    def pg(peran):
        return konteks[peran][1] if peran in konteks else None

    def ctx_(peran):
        return konteks[peran][0]

    def csrf(peran):
        for c in ctx_(peran).cookies():
            if c['name'] == 'csrftoken':
                return c['value']
        return ''

    def post_form(peran, url, form):
        return ctx_(peran).request.post(url, form=form, headers={'X-CSRFToken': csrf(peran), 'Referer': base + '/'},
                                        max_redirects=0)

    def tagihan():
        return BillingItem.objects.filter(kunjungan=v1).count()

    # ============================================================ a. impor nilai rujukan
    from openpyxl import Workbook
    folder = tempfile.mkdtemp(prefix='uji5-')
    xlsx = os.path.join(folder, 'rujukan.xlsx')
    wb = Workbook()
    ws = wb.active
    ws.append(['kode_item', 'parameter', 'satuan', 'jk', 'usia_min_hari', 'usia_maks_hari',
               'batas_bawah', 'batas_atas', 'sumber'])
    ws.append(['LAB-KALIUM', 'K', 'mmol/L', 'SEMUA', 0, None, 3.5, 5.0, 'Buku rujukan RS uji'])
    ws.append(['LAB-KALIUM', 'K', 'mmol/L', 'P', 0, 36500, 3.0, 4.5, 'Buku rujukan RS uji'])
    ws.append(['LAB-NATRIUM', 'Na', 'mmol/L', 'SEMUA', 0, None, 135, 145, 'Buku rujukan RS uji'])
    ws.append(['LAB-NATRIUM', 'Na', 'mmol/L', 'L', 0, 36500, 136, 144, 'Buku rujukan RS uji'])
    wb.save(xlsx)

    from django.core.management import call_command

    def impor(*arg):
        out = io.StringIO()
        call_command('impor_nilai_rujukan', xlsx, *arg, stdout=out, stderr=out)
        return rapat(out.getvalue())

    def a1():
        sebelum = NilaiRujukan.objects.count()
        out = impor('--dry-run')
        sesudah = NilaiRujukan.objects.count()
        return (sebelum == 0 and sesudah == 0 and 'DRY-RUN: 4 baris diimpor (belum disahkan), 0 dilewati.' in out,
                f'baris DB sebelum={sebelum}, sesudah dry-run={sesudah}; keluaran: {out}')
    uji('a-1 Impor Excel --dry-run: jumlah baris DB tetap', None, a1)

    def a2():
        out = impor()
        semua = list(NilaiRujukan.objects.order_by('pk'))
        belum = all(r.disahkan_at is None and r.disahkan_oleh_id is None for r in semua)
        return (len(semua) == 4 and belum and '4 baris diimpor (belum disahkan), 0 dilewati.' in out,
                f'baris DB={len(semua)}; semua belum disahkan={belum}; keluaran: {out}')
    uji('a-2 Impor tanpa --dry-run: baris masuk belum disahkan', None, a2)

    def a3():
        out = impor()
        n = NilaiRujukan.objects.count()
        return (n == 4 and 'duplikat' in out and '0 baris diimpor (belum disahkan), 4 dilewati.' in out,
                f'baris DB setelah impor ulang={n}; keluaran: {out}')
    uji('a-3 Impor ulang: tidak ada baris ganda', None, a3)

    rujukan = list(NilaiRujukan.objects.order_by('pk'))
    pk_semua3 = [r.pk for r in rujukan[:3]]
    pk_semua = [r.pk for r in rujukan]
    changelist = base + reverse('admin:klinis_nilairujukan_changelist')

    def admin_masuk(peran, username):
        ctx, page = konteks_baru(peran)
        konteks['admin_' + peran] = (ctx, page)
        halaman_dikunjungi.append(changelist.replace(base, ''))
        page.goto(changelist)
        if page.locator('#id_username').count():
            page.fill('#id_username', username)
            page.fill('#id_password', sandi)
            page.click('input[type="submit"]')
            page.wait_for_load_state('networkidle')
        return page

    def aksi_sahkan(page, pks):
        page.goto(changelist)
        page.wait_for_load_state('networkidle')
        for pk in pks:
            page.check(f'input.action-select[value="{pk}"]')
        page.select_option('select[name="action"]', 'sahkan_terpilih')
        page.click('button[name="index"]')
        page.wait_for_load_state('networkidle')
        pesan = page.locator('ul.messagelist')
        return rapat(pesan.inner_text()) if pesan.count() else ''

    # a-5 dijalankan lebih dulu agar pengesahan tidak membuat pengguna biasa tampak "tidak berbuat apa-apa".
    pg_biasa = None

    def a5():
        nonlocal pg_biasa
        pg_biasa = admin_masuk('biasa', 'uji.staf.biasa')
        pesan = aksi_sahkan(pg_biasa, pk_semua)
        n = NilaiRujukan.objects.filter(disahkan_at__isnull=False).count()
        return (n == 0 and 'Hanya kepala unit laboratorium' in pesan,
                f'url={pg_biasa.url}; pesan admin: {pesan!r}; baris sah setelah aksi pengguna biasa={n}')
    uji('a-5 Aksi "Sahkan terpilih" oleh pengguna biasa (staf admin berizin ubah): tidak berhasil '
        '(dijalankan sebelum a-4)', None, a5)

    # b-pra: hasil direkam saat rujukan belum disahkan.
    item_k = data['item_k']
    order_k = []
    kunci_hasil = ('4.1', '5.8')

    def b_rekam():
        for nilai in kunci_hasil:
            o = OrderPenunjang.objects.create(
                kunjungan=v1, jenis='LAB', nama_pemeriksaan='Kalium', catalogue_item=item_k, status='DIPROSES',
                destination=data['unit_lab'], prioritas='RUTIN', ordered_by=U['dpjp'], dokter_pengirim='dr uji')
            record_result(o.pk, U['analis'], {
                'status': 'SELESAI', 'hasil_pemeriksaan': f'Kalium {nilai}', 'interpretasi': 'Uji',
                'parameter_list': [{'parameter': 'K', 'nilai': nilai, 'satuan': 'mmol/L'}]})
            order_k.append(o.pk)
            time.sleep(0.05)
        o1, o2 = OrderPenunjang.objects.get(pk=order_k[0]), OrderPenunjang.objects.get(pk=order_k[1])
        return o1, o2

    def baca_hasil(page):
        return page.eval_on_selector_all(
            '.pj-hasil li',
            """els => els.map(li => ({
                rujukan: li.getAttribute('data-rujukan'), tren: li.getAttribute('data-tren'),
                bendera: li.getAttribute('data-bendera'), teks: li.innerText.replace(/\\s+/g, ' ').trim(),
                badge: Array.from(li.querySelectorAll('.pj-badge--danger')).map(b => b.textContent.trim()),
                title: (li.querySelector('span[title]') || {getAttribute: () => null}).getAttribute('title')
            }))""")

    p = pg('dpjp')

    def b_pra():
        o1, o2 = b_rekam()
        r = buka(p, v1, 7)
        baris = baca_hasil(p)
        belum = [b for b in baris if b['rujukan'] == RUJUKAN_BELUM]
        badge = sum(len(b['badge']) for b in baris)
        sah = NilaiRujukan.objects.filter(disahkan_at__isnull=False).count()
        return (r.status == 200 and len(baris) == 2 and len(belum) == 2 and badge == 0 and sah == 0
                and all(b['bendera'] == '' for b in baris),
                f'HTTP {r.status}; baris hasil di panel={len(baris)}; teks rujukan "{RUJUKAN_BELUM}"={len(belum)}; '
                f'lencana H/L={badge}; baris rujukan sah di DB={sah}; panel: {[potong(b["teks"], 120) for b in baris]}')
    uji('b-1 Sebelum disahkan: panel Langkah 7 menulis "Nilai rujukan belum ditetapkan lab", tanpa bendera', p, b_pra)

    # a-4: kepala unit lab mengesahkan lewat admin.
    pg_kepala = None

    def a4():
        nonlocal pg_kepala
        pg_kepala = admin_masuk('kepala', 'uji.kepala.lab')
        pesan = aksi_sahkan(pg_kepala, pk_semua3)
        terpilih = list(NilaiRujukan.objects.filter(pk__in=pk_semua3))
        sisa = NilaiRujukan.objects.exclude(pk__in=pk_semua3).filter(disahkan_at__isnull=False).count()
        ok = (all(r.disahkan_at is not None and r.disahkan_oleh_id == U['kepala_lab'].pk for r in terpilih)
              and sisa == 0 and '3 baris rujukan disahkan' in pesan)
        return ok, (f'pesan admin: {pesan!r}; baris sah dengan penandatangan {U["kepala_lab"].username}='
                    f'{sum(1 for r in terpilih if r.disahkan_oleh_id == U["kepala_lab"].pk)}/3; '
                    f'baris yang tidak dipilih tetap belum sah={sisa == 0}')
    uji('a-4 Kepala unit lab: aksi "Sahkan terpilih" di admin; baris sah dan penandatangan terisi', None, a4)

    def b_pasca():
        r = buka(p, v1, 7)
        baris = baca_hasil(p)
        a = next((x for x in baris if re.search(r'K: 4[.,]1', x['teks'])), baris[0])
        b = next((x for x in baris if re.search(r'K: 5[.,]8', x['teks'])), baris[-1])
        panel = p.locator('table.pj-penunjang__table')
        try:
            panel.screenshot(path=str(keluaran / 'b_panel_hasil_bendera.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(p, keluaran, 'b_panel_hasil_bendera')
        ok = (r.status == 200 and len(baris) == 2
              and a['rujukan'] == '3.5 sampai 5.0 mmol/L' and a['bendera'] == '' and not a['badge']
              and b['rujukan'] == '3.5 sampai 5.0 mmol/L' and b['bendera'] == 'H' and b['badge'] == ['H']
              and b['title'] == '3.5 sampai 5.0 mmol/L' and '4.1' in b['tren'] and '5.8' in b['tren']
              and '↑' in b['tren'])
        return ok, (f'HTTP {r.status}; hasil 1 (4,1): data-rujukan={a["rujukan"]!r}, bendera={a["bendera"]!r}, '
                    f'lencana={a["badge"]}, tren={a["tren"]!r}; hasil 2 (5,8): data-rujukan={b["rujukan"]!r}, '
                    f'bendera={b["bendera"]!r}, lencana pj-badge--danger={b["badge"]}, title={b["title"]!r}, '
                    f'tren={b["tren"]!r}')
    uji('b-2 Setelah disahkan: lencana H (pj-badge--danger), tooltip rentang, tren dua hasil', p, b_pasca)

    # ============================================================ c. non-katalog dan eksternal
    def c1():
        n_order, n_tagihan = OrderPenunjang.objects.count(), tagihan()
        buka(p, v1, 7)
        n_form = p.locator('[data-poli-non-katalog]').count()
        for nama, tujuan in ((NAMA_NK_LUAR, 'LAB_LUAR'), (NAMA_NK_DALAM, '')):
            p.fill('#nk-nama', nama)
            p.select_option('#nk-jenis', 'LAB')
            p.select_option('#nk-tujuan', tujuan)
            p.fill('#nk-alasan', 'Pemeriksaan di luar katalog RS (uji).')
            p.click('[data-poli-non-katalog] button[type="submit"]')
            p.wait_for_load_state('networkidle')
            if '/accounts/login' in p.url:
                raise RuntimeError('terlempar ke login')
            buka(p, v1, 7)
        luar = OrderPenunjang.objects.get(nama_pemeriksaan=NAMA_NK_LUAR)
        dalam = OrderPenunjang.objects.get(nama_pemeriksaan=NAMA_NK_DALAM)
        baris = rapat(p.locator('table.pj-penunjang__table tbody tr', has_text=NAMA_NK_LUAR).first.inner_text())
        ok = (n_form == 1 and luar.non_katalog and luar.tujuan_eksternal == 'LAB_LUAR' and luar.billing_item is None
              and dalam.non_katalog and dalam.tujuan_eksternal == '' and dalam.billing_item is None
              and tagihan() == n_tagihan and OrderPenunjang.objects.count() == n_order + 2
              and 'Non-katalog' in baris and 'tidak ditagih' in baris)
        d.screenshot(p, keluaran, 'c_order_non_katalog')
        return ok, (f'formulir non-katalog={n_form}; order baru={OrderPenunjang.objects.count() - n_order}; '
                    f'luar: tujuan={luar.tujuan_eksternal!r}, status={luar.status}, tagihan={luar.billing_item}; '
                    f'internal: tujuan={dalam.tujuan_eksternal!r}; tagihan visit {n_tagihan} -> {tagihan()}; '
                    f'baris panel: {potong(baris, 200)!r}')
    uji('c-1 DPJP: order non-katalog (Lab Luar dan tanpa tujuan) tampil di panel tanpa tagihan', p, c1)

    def c2():
        pa = pg('analis')
        url = base + reverse('pasien:ancillary_worklist') + '?jenis=LAB'
        halaman_dikunjungi.append(url.replace(base, ''))
        r = pa.goto(url)
        pa.wait_for_load_state('networkidle')
        teks = pa.inner_text('body')
        luar, dalam = NAMA_NK_LUAR in teks, NAMA_NK_DALAM in teks
        return (r.status == 200 and not luar and dalam,
                f'HTTP {r.status}; worklist lab memuat order rujuk luar={luar}; memuat order non-katalog tanpa tujuan={dalam}')
    uji('c-2 Worklist lab RS: order rujuk luar tidak muncul, non-katalog tanpa tujuan muncul', pg('analis'), c2)

    pn = pg('perawat')

    def c3():
        luar = OrderPenunjang.objects.get(nama_pemeriksaan=NAMA_NK_LUAR)
        n_order, n_tagihan = OrderPenunjang.objects.count(), tagihan()
        buka(pn, v1, 7)
        n_nk = pn.locator('[data-poli-non-katalog]').count()
        lapis_dua(pn)
        pn.select_option('#he-order', str(luar.pk))
        pn.fill('#he-nama', 'Diabaikan karena order dipilih')
        pn.fill('#he-asal', 'Lab Uji Luar')
        pn.fill('#he-tanggal', '2026-12-10')
        pn.fill('#he-ringkasan', 'Hasil histopatologi dibawa pasien (uji).')
        pn.set_input_files('#he-berkas', files=[{'name': 'hasil-luar.pdf', 'mimeType': 'application/pdf',
                                                 'buffer': buat_pdf('Hasil luar uji')}])
        try:
            pn.locator('[data-poli-hasil-eksternal]').screenshot(path=str(keluaran / 'c_form_hasil_eksternal.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(pn, keluaran, 'c_form_hasil_eksternal')
        pn.click('[data-poli-hasil-eksternal] button[type="submit"]')
        pn.wait_for_load_state('networkidle')
        luar.refresh_from_db()
        n_lampiran = LampiranAsesmen.objects.filter(order=luar).count()
        ok = (luar.status == 'SELESAI' and luar.hasil_eksternal and luar.asal_eksternal == 'Lab Uji Luar'
              and luar.lampiran_eksternal_id is not None and luar.billing_item is None
              and OrderPenunjang.objects.count() == n_order and tagihan() == n_tagihan and n_lampiran == 1
              and luar.nama_pemeriksaan == NAMA_NK_LUAR)
        return ok, (f'perawat melihat formulir non-katalog={n_nk}; order rujukan luar: status={luar.status}, '
                    f'hasil_eksternal={luar.hasil_eksternal}, asal={luar.asal_eksternal!r}, lampiran={n_lampiran}; '
                    f'jumlah order {n_order} -> {OrderPenunjang.objects.count()}; tagihan {n_tagihan} -> {tagihan()}; '
                    f'nama order tetap {luar.nama_pemeriksaan!r}')
    uji('c-3 Perawat: hasil eksternal (PDF) menutup order rujukan luar, tanpa order dan tagihan baru', pn, c3)

    def c4():
        buka(pn, v1, 7)
        n_nk = pn.locator('[data-poli-non-katalog]').count()
        n_order = OrderPenunjang.objects.count()
        url = base + reverse('pasien:poli_penunjang_non_katalog', args=[v1.pk])
        r = post_form('perawat', url, {'nama': 'Dicoba perawat', 'jenis': 'LAB', 'alasan': 'x',
                                       'tujuan_eksternal': 'LAB_LUAR'})
        return (r.status == 403 and n_nk == 0 and OrderPenunjang.objects.count() == n_order,
                f'POST perawat ke poli_penunjang_non_katalog: HTTP {r.status}; formulir non-katalog di halaman perawat={n_nk}; '
                f'order {n_order} -> {OrderPenunjang.objects.count()}')
    uji('c-4 Perawat membuat order non-katalog mendapat 403', pn, c4)

    # ============================================================ c2. non-katalog tanpa tujuan
    NAMA_RAD = 'Rontgen Luar Tanpa Tujuan Uji'

    def c2b():
        n_tagihan = tagihan()
        buka(p, v1, 7)
        p.fill('#nk-nama', NAMA_RAD)
        p.select_option('#nk-jenis', 'RADIOLOGI')
        p.select_option('#nk-tujuan', '')
        p.fill('#nk-alasan', 'Foto dari luar, tidak dirujuk keluar (uji).')
        p.click('[data-poli-non-katalog] button[type="submit"]')
        p.wait_for_load_state('networkidle')
        buka(p, v1, 7)
        rad = OrderPenunjang.objects.get(nama_pemeriksaan=NAMA_RAD)
        n_order = OrderPenunjang.objects.count()
        buka(pn, v1, 7)
        lapis_dua(pn)
        pilihan = pn.eval_on_selector_all('#he-order option', 'os => os.map(o => [o.value, o.textContent.trim()])')
        ada = [t for v, t in pilihan if v == str(rad.pk)]
        pn.select_option('#he-order', str(rad.pk))
        pn.fill('#he-nama', 'Diabaikan karena order dipilih')
        pn.fill('#he-asal', 'Klinik Radiologi Uji')
        pn.fill('#he-tanggal', '2026-12-11')
        pn.fill('#he-ringkasan', 'Foto toraks dibawa pasien (uji).')
        pn.set_input_files('#he-berkas', files=[{'name': 'rontgen-luar.pdf', 'mimeType': 'application/pdf',
                                                 'buffer': buat_pdf('Rontgen luar uji')}])
        pn.click('[data-poli-hasil-eksternal] button[type="submit"]')
        pn.wait_for_load_state('networkidle')
        rad.refresh_from_db()
        ok = (rad.jenis == 'RADIOLOGI' and rad.non_katalog and rad.tujuan_eksternal == '' and bool(ada)
              and 'tanpa tujuan' in ada[0] and rad.status == 'SELESAI' and rad.hasil_eksternal
              and OrderPenunjang.objects.count() == n_order and tagihan() == n_tagihan)
        return ok, (f'order dibuat DPJP: jenis={rad.jenis}, tujuan={rad.tujuan_eksternal!r}; pilihan di formulir hasil eksternal: {ada}; '
                    f'setelah perawat unggah PDF: status={rad.status}, hasil_eksternal={rad.hasil_eksternal}; '
                    f'jumlah order {n_order} -> {OrderPenunjang.objects.count()}; tagihan {n_tagihan} -> {tagihan()}')
    uji('c2 Order non-katalog RADIOLOGI tanpa tujuan: muncul di formulir hasil eksternal; perawat menutupnya (SELESAI, tanpa order/tagihan baru)', pn, c2b)

    # ============================================================ d. consent
    item_risiko = data['item_risiko']
    url_aksi = base + reverse('pasien:poli_workflow_action', args=[v1.pk])
    pd = pg('dpjp')

    def kirim_order_risiko():
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=v1)
        isi_json = {'operation': 'order_batch', 'version': wf.version, 'request_id': str(uuid.uuid4()),
                    'fields': {'items': [{'item_id': item_risiko.pk, 'prioritas': 'RUTIN',
                                          'indication': 'Pra-operasi (uji)', 'preparation': {'specimen': 'darah'}}]}}
        return ctx_('dpjp').request.post(
            url_aksi, data=json.dumps(isi_json),
            headers={'Content-Type': 'application/json', 'X-CSRFToken': csrf('dpjp'), 'Referer': base + '/'})

    def d1():
        n_tagihan = tagihan()
        r = kirim_order_risiko()
        order = OrderPenunjang.objects.filter(catalogue_item=item_risiko).order_by('-pk').first()
        buka(pd, v1, 7)
        baris = rapat(pd.locator('table.pj-penunjang__table tbody tr', has_text=item_risiko.nama).first.inner_text())
        n_form = pd.locator('[data-poli-consent] input[name="pemberi"]').count()
        try:
            pd.locator('table.pj-penunjang__table').screenshot(path=str(keluaran / 'd_menunggu_consent.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(pd, keluaran, 'd_menunggu_consent')
        ok = (r.status == 200 and order is not None and order.status == 'DRAFT' and order.billing_item is None
              and 'Menunggu consent' in baris and tagihan() == n_tagihan and n_form == 1)
        return ok, (f'POST order_batch: HTTP {r.status}; order {item_risiko.kode}: status={getattr(order, "status", None)}, '
                    f'tagihan={getattr(order, "billing_item", None)}; "Menunggu consent" di panel={"Menunggu consent" in baris}; '
                    f'formulir pemberi (DPJP)={n_form}; tagihan visit {n_tagihan} -> {tagihan()}; baris: {potong(baris, 160)!r}')
    uji('d-1 DPJP: order item butuh_consent berstatus DRAFT, "Menunggu consent", tagihan tetap', pd, d1)

    def d2():
        order = OrderPenunjang.objects.filter(catalogue_item=item_risiko).order_by('-pk').first()
        pesan = ''
        try:
            record_result(order.pk, U['analis'], {'status': 'SELESAI', 'hasil_pemeriksaan': 'Negatif',
                                                  'interpretasi': 'Normal'})
        except Exception as exc:  # noqa: BLE001
            pesan = f'{type(exc).__name__}: {exc}'
        order.refresh_from_db()
        return ('Consent penunjang belum dicatat.' in pesan and order.status == 'DRAFT' and order.hasil_pemeriksaan == '',
                f'record_result oleh analis: {pesan!r}; status order tetap {order.status}; hasil kosong={order.hasil_pemeriksaan == ""}')
    uji('d-2 Merekam hasil sebelum consent ditolak', None, d2)

    def d3():
        order = OrderPenunjang.objects.filter(catalogue_item=item_risiko).order_by('-pk').first()
        n_tagihan = tagihan()
        buka(pd, v1, 7)
        pd.fill(f'#cs-pemberi-{order.pk}', 'Budi Santoso Uji')
        pd.fill(f'#cs-hubungan-{order.pk}', 'Suami')
        pd.fill(f'#cs-saksi-{order.pk}', 'Ani Uji')
        pd.check(f'[data-poli-consent][action$="/{order.pk}/consent/"] input[value="setuju"]')
        pd.click(f'[data-poli-consent][action$="/{order.pk}/consent/"] button[type="submit"]')
        pd.wait_for_load_state('networkidle')
        order.refresh_from_db()
        consent = ConsentPenunjang.objects.filter(order=order).first()
        buka(pd, v1, 7)
        masih = pd.locator('table.pj-penunjang__table').inner_text().count('Menunggu consent')
        ok = (order.status == 'DIPROSES' and consent is not None and consent.pemberi == 'Budi Santoso Uji'
              and tagihan() == n_tagihan + 1 and order.billing_item is not None)
        return ok, (f'status order={order.status}; pemberi={getattr(consent, "pemberi", None)!r}; '
                    f'tagihan visit {n_tagihan} -> {tagihan()}; harga satuan={getattr(order.billing_item, "harga_satuan", None)}; '
                    f'"Menunggu consent" tersisa di panel={masih}')
    uji('d-3 DPJP mencatat consent lewat formulir: DIPROSES dan tagihan bertambah tepat satu', pd, d3)

    def d4():
        n_tagihan = tagihan()
        r = kirim_order_risiko()
        order2 = OrderPenunjang.objects.filter(catalogue_item=item_risiko).order_by('-pk').first()
        buka(pn, v1, 7)
        n_form = pn.locator('[data-poli-consent]').count()
        menunggu = 'Menunggu consent' in pn.locator('table.pj-penunjang__table').inner_text()
        url = base + reverse('pasien:poli_penunjang_consent', args=[v1.pk, order2.pk])
        r2 = post_form('perawat', url, {'pemberi': 'Dicoba perawat', 'hubungan': 'x', 'saksi': 'y'})
        order2.refresh_from_db()
        return (r.status == 200 and r2.status == 403 and order2.status == 'DRAFT' and n_form == 0 and menunggu
                and tagihan() == n_tagihan,
                f'order DRAFT kedua: HTTP {r.status}, status={order2.status}; perawat melihat "Menunggu consent"={menunggu} '
                f'tanpa formulir (formulir={n_form}); POST perawat ke poli_penunjang_consent: HTTP {r2.status}; '
                f'status order tetap {order2.status}; tagihan {n_tagihan} -> {tagihan()}')
    uji('d-4 Perawat POST ke endpoint consent mendapat 403', pn, d4)

    # ============================================================ i. batalkan order
    from akreditasi.models import AuditLog
    ALASAN_BATAL = 'Pasien menolak consent pemeriksaan'
    kunci_i = {}

    def jumlah_audit(order):
        return AuditLog.objects.filter(model_name='OrderPenunjang', object_repr=f'Order #{order.pk}').count()

    def i_siapkan():
        r = kirim_order_risiko()
        order3 = OrderPenunjang.objects.filter(catalogue_item=item_risiko).order_by('-pk').first()
        kunci_i['order'] = order3
        return r, order3

    def i2():
        r, order3 = i_siapkan()
        buka(pd, v1, 7)
        form = f'[data-poli-batal][action$="/{order3.pk}/batal/"]'
        n_form = pd.locator(form).count()
        pd.evaluate("sel => document.querySelector(sel + ' input[name=alasan]').removeAttribute('minlength')", form)
        pd.fill(f'#bt-alasan-{order3.pk}', 'batal')
        pd.click(f'{form} button[type="submit"]')
        pd.wait_for_load_state('networkidle')
        teks = rapat(pd.inner_text('body'))
        order3.refresh_from_db()
        ok = (r.status == 200 and order3.status == 'DRAFT' and n_form == 1
              and 'Alasan pembatalan wajib diisi, 8 sampai 500 karakter.' in teks)
        return ok, (f'order DRAFT baru #{order3.pk}: formulir batal={n_form}; alasan "batal" ditolak, status tetap {order3.status}; '
                    f'pesan terlihat={"Alasan pembatalan wajib diisi, 8 sampai 500 karakter." in teks}')
    uji('i-2 Alasan terlalu pendek ("batal") ditolak, pesan terlihat, order tetap DRAFT', pd, i2)

    def i1():
        order3 = kunci_i['order']
        n_tagihan, n_audit = tagihan(), jumlah_audit(order3)
        buka(pd, v1, 7)
        pd.fill(f'#bt-alasan-{order3.pk}', ALASAN_BATAL)
        pd.click(f'[data-poli-batal][action$="/{order3.pk}/batal/"] button[type="submit"]')
        pd.wait_for_load_state('networkidle')
        buka(pd, v1, 7)
        order3.refresh_from_db()
        baris = rapat(pd.locator('table.pj-penunjang__table tbody tr', has=pd.locator(f'#bt-alasan-{order3.pk}')).first.inner_text()) \
            if pd.locator(f'#bt-alasan-{order3.pk}').count() else ''
        semua = rapat(pd.locator('table.pj-penunjang__table').inner_text())
        audit = AuditLog.objects.filter(model_name='OrderPenunjang', object_repr=f'Order #{order3.pk}').order_by('-pk').first()
        d.screenshot(pd, keluaran, 'i_order_dibatalkan')
        ok = (order3.status == 'BATAL' and 'Dibatalkan' in semua and tagihan() == n_tagihan
              and jumlah_audit(order3) == n_audit + 1 and audit is not None and ALASAN_BATAL in audit.detail
              and order3.billing_item is None)
        return ok, (f'status={order3.status}; "Dibatalkan" di panel={"Dibatalkan" in semua}; tagihan visit {n_tagihan} -> {tagihan()}; '
                    f'AuditLog order ini {n_audit} -> {jumlah_audit(order3)}; detail={getattr(audit, "detail", None)!r}')
    uji('i-1 DPJP membatalkan order DRAFT lewat formulir: BATAL "Dibatalkan", tagihan tetap, satu AuditLog baru', pd, i1)

    def i3():
        draft = OrderPenunjang.objects.filter(catalogue_item=item_risiko, status='DRAFT').order_by('-pk').first()
        buka(pn, v1, 7)
        n_form = pn.locator('[data-poli-batal]').count()
        n_audit = jumlah_audit(draft)
        url = base + reverse('pasien:poli_penunjang_batal', args=[v1.pk, draft.pk])
        r = post_form('perawat', url, {'alasan': ALASAN_BATAL})
        draft.refresh_from_db()
        return (n_form == 0 and r.status == 403 and draft.status == 'DRAFT' and jumlah_audit(draft) == n_audit,
                f'perawat: formulir batal di halaman={n_form}; POST ke poli_penunjang_batal order #{draft.pk}: HTTP {r.status}; '
                f'status tetap {draft.status}; AuditLog {n_audit} -> {jumlah_audit(draft)}')
    uji('i-3 Perawat: formulir batal tidak tampil dan POST langsung mendapat 403', pn, i3)

    # ============================================================ k. kesiapan klaim Langkah 10
    def k1():
        r = buka(pd, v1, 10)
        klaim = pd.locator('[data-poli-klaim] li').all_inner_texts()
        klaim = [rapat(x) for x in klaim]
        draft = OrderPenunjang.objects.filter(catalogue_item=item_risiko, status='DRAFT').order_by('-pk').first()
        nama_draft = draft.nama_pemeriksaan
        belum = [x for x in klaim if 'belum ditagih' in x]
        nama_bukan = [NAMA_NK_LUAR, NAMA_NK_DALAM, NAMA_RAD, 'Rontgen']
        salah = [x for x in belum if any(n in x for n in nama_bukan) or nama_draft in x]
        menunggu = [x for x in klaim if 'menunggu consent' in x and nama_draft in x]
        try:
            pd.locator('[data-poli-klaim]').screenshot(path=str(keluaran / 'k_kesiapan_klaim.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(pd, keluaran, 'k_kesiapan_klaim')
        ok = (r.status == 200 and bool(klaim) and not salah and len(menunggu) == 1
              and menunggu[0] == f'Order {nama_draft} menunggu consent.')
        return ok, (f'HTTP {r.status}; daftar kesiapan klaim={klaim}; baris "belum ditagih" untuk order non-katalog/eksternal/DRAFT={salah}; '
                    f'baris "menunggu consent" untuk {nama_draft!r}={menunggu}; baris "belum ditagih" lain={[x for x in belum if x not in salah]}')
    uji('k Langkah 10: kesiapan klaim tanpa "belum ditagih" untuk non-katalog, eksternal, DRAFT; DRAFT tampil "menunggu consent"', pd, k1)

    # ============================================================ e. pratinjau
    def e1():
        buka(pd, v1, 9)
        kotak = pd.locator('[data-poli-pratinjau-q]')
        kotak.click()
        kotak.press_sequentially('cuci', delay=40)
        pd.wait_for_selector('[data-poli-pratinjau-hasil] li.poli-doc--pratinjau')
        kartu = pd.locator('[data-poli-pratinjau-hasil] li.poli-doc--pratinjau')
        n = kartu.count()
        teks = rapat(kartu.first.inner_text())
        try:
            kartu.first.screenshot(path=str(keluaran / 'e_kartu_pratinjau.png'))
        except Exception:  # noqa: BLE001
            d.screenshot(pd, keluaran, 'e_kartu_pratinjau')
        ok = (n == 1 and JUDUL_SPO in teks and 'SPO/UJI/001/2026' in teks and '2027-01-31' in teks
              and 'Prosedur cuci tangan bedah' in teks)
        return ok, f'kartu muncul={n}; teks kartu: {potong(teks, 260)!r}'
    uji('e-1 Langkah 9: ketik di kotak cari, kartu berkas VALID (nama, nomor, masa berlaku, ringkasan)', pd, e1)

    def e2():
        kotak = pd.locator('[data-poli-pratinjau-q]')
        kotak.fill('')
        kotak.press_sequentially('spo', delay=40)
        pd.wait_for_selector('[data-poli-pratinjau-hasil] li.poli-doc--pratinjau')
        pd.wait_for_timeout(800)
        judul = pd.eval_on_selector_all('[data-poli-pratinjau-hasil] li', 'els => els.map(e => e.innerText)')
        gabung = ' '.join(judul)
        kotak.fill('')
        kotak.press_sequentially('draf', delay=40)
        pd.wait_for_timeout(1200)
        kosong = rapat(pd.inner_text('[data-poli-pratinjau-hasil]'))
        return ('Draf' not in gabung and JUDUL_SPO in gabung and 'Tidak ada berkas yang cocok' in kosong,
                f'cari "spo": {len(judul)} kartu, memuat berkas DRAFT={"Draf" in gabung}; cari "draf": {kosong!r}')
    uji('e-2 Berkas non-VALID tidak pernah muncul', pd, e2)

    def e3():
        url = base + reverse('pasien:poli_pratinjau_berkas', args=[v1.pk])
        rk = ctx_('kasir').request.get(url, params={'q': 'cuci'}, max_redirects=0)
        rt = ctx_('tamu').request.get(url, params={'q': 'cuci'}, max_redirects=0)
        try:
            n_kasir = len(rk.json().get('hasil', [])) if rk.status == 200 else None
        except Exception:  # noqa: BLE001
            n_kasir = '?'
        try:
            tamu_json = rt.status == 200 and 'hasil' in rt.json()
        except Exception:  # noqa: BLE001
            tamu_json = False
        ok = rk.status in (200, 403) and rt.status == 403 and not tamu_json
        return ok, (f'kasir (PEREKAM_MEDIS, berprofil, hak lihat Pusat Berkas): HTTP {rk.status}, kartu={n_kasir}; '
                    f'tamu tanpa profil (tanpa hak lihat): HTTP {rt.status}')
    uji('e-3 Hak lihat Pusat Berkas: kasir dicatat apa adanya; pengguna tanpa hak lihat mendapat 403', pg('kasir'), e3)

    # ============================================================ f. Poli Jantung
    def f1():
        pj = pg('dpjp_j')
        OrderPenunjang.objects.create(
            kunjungan=vj, jenis='LAB', nama_pemeriksaan='Kalium', catalogue_item=item_k, status='SELESAI',
            parameter_list=[{'parameter': 'K', 'nilai': '5.8', 'satuan': 'mmol/L'}],
            result_recorded_at=timezone.now())
        hasil = {}
        for step in (7, 9):
            r = buka(pj, vj, step)
            html = pj.content()
            hasil[step] = {'http': r.status, 'prefix_kardio': 'data-poli-prefix="kardio-"' in html,
                           'ada': [k for k in ('data-rujukan', 'data-tren', 'data-bendera', 'data-poli-consent',
                                               'data-poli-non-katalog', 'data-poli-hasil-eksternal',
                                               'data-poli-pratinjau', 'Menunggu consent', 'name="pemberi"')
                                   if k in html]}
        d.screenshot(pj, keluaran, 'f_jantung_langkah9')
        ok = all(v['http'] == 200 and not v['ada'] for v in hasil.values()) and hasil[7]['prefix_kardio']
        return ok, f'Jantung (ada hasil lab berparameter dan rujukan sah): {hasil}'
    uji('f Poli Jantung tidak berubah: tanpa data-rujukan, formulir consent/non-katalog, atau kotak pratinjau',
        pg('dpjp_j'), f1)

    # ============================================================ h. lebar layar
    def h1():
        hasil = {}
        for lebar, tinggi in ((375, 800), (768, 900), (1366, 900)):
            for step in (7, 9):
                pd.set_viewport_size({'width': lebar, 'height': tinggi})
                buka(pd, v1, step)
                if step == 9:
                    kotak = pd.locator('[data-poli-pratinjau-q]')
                    kotak.fill('')
                    kotak.press_sequentially('cuci', delay=20)
                    pd.wait_for_selector('[data-poli-pratinjau-hasil] li.poli-doc--pratinjau')
                ukur = pd.evaluate('() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]')
                lebar_lebih = []
                if ukur[0] > ukur[1]:
                    lebar_lebih = pd.evaluate(
                        """() => { const w = document.documentElement.clientWidth; const out = [];
                        const terpotong = e => { for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) {
                            const o = getComputedStyle(a).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') return true; } return false; };
                        document.querySelectorAll('body *').forEach(e => { const r = e.getBoundingClientRect();
                          if (r.right > w + 1 && out.length < 8 && !terpotong(e)) out.push(e.tagName + '.' + (e.className || '') + ' kanan=' + Math.round(r.right)); });
                        return out; }""")
                hasil[f'{lebar}/langkah{step}'] = {'scrollWidth': ukur[0], 'clientWidth': ukur[1], 'melebihi': lebar_lebih}
                if lebar == 375:
                    d.screenshot(pd, keluaran, f'h_langkah{step}_375')
        pd.set_viewport_size({'width': 1366, 'height': 900})
        ok = all(v['scrollWidth'] <= v['clientWidth'] for v in hasil.values())
        return ok, f'Lebar dokumen (DPJP Bedah): {hasil}'
    uji('h Lebar layar 375/768/1366 Langkah 7 dan 9: scrollWidth <= clientWidth', pd, h1)

    # ============================================================ g. galat JavaScript
    semua = []
    for peran, kol in pengumpul:
        semua += [f'[{peran}] {g}' for g in kol.galat]
    laporan.butir('g Galat JavaScript di semua halaman yang dikunjungi', not semua,
                  f'{len(semua)} galat; halaman: {sorted(set(halaman_dikunjungi))}; '
                  + ('; '.join(semua[:10]) or '0 galat konsol/pageerror'))

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban Fase 5 Poli Bedah', isi))
