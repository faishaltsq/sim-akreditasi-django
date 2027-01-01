"""Uji peramban penutup Fase 7 Poli Bedah v2.3 sisa (booking kontrol, pengingat H-1, order
pra-kontrol, hambatan KE 2, tiket Sp.An/UTD, daftar IBS).

Berjalan lokal atau di runner dengan SQLite. Semua data dummy dibuat lewat ORM dan perintah
manajemen; sandi acak dari ``sandi_acak()`` lewat env lalu di-pop, tidak pernah dicetak.
Gateway WhatsApp tanpa token berjalan dalam mode simulasi; token sungguhan tidak pernah diisi.
"""
import io
import json
import os
import re
import sys
import time
from datetime import time as jam_waktu
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
DOKTER = 'dr. Uji Bedah, Sp.B'
DOKTER_PENUH = 'dr. Penuh Uji, Sp.B'
LEBAR = (375, 768, 1280)


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


def tgl(tanggal):
    return f'{tanggal:%d/%m/%Y}'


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
    from klinis.models import ItemPenunjang, TarifPenunjang
    from pasien.models import (BookingKontrol, IgdAssessmentWorkflow, JadwalDokterPoli,
                               KunjunganPasien, Pasien, PenugasanDpjpEpisode)
    from pasien.services import ibs
    from pasien.services.igd_assessment_workflow import save_step

    # Gateway WhatsApp harus berada pada mode simulasi: tidak ada token sungguhan di lingkungan.
    for kunci in ('FONNTE_TOKEN', 'WABA_TOKEN', 'WABA_PHONE_ID'):
        os.environ.pop(kunci, None)

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi

    def unit(kode, nama, parent=None, level=3):
        return UnitKerja.objects.get_or_create(
            code=kode, defaults={'name': nama, 'level': level, 'parent': parent})[0]

    unit_b = unit('POLI-BEDAH', 'Poliklinik Spesialis Bedah')
    unit_j = unit('POLI-JANTUNG', 'Poliklinik Jantung')
    unit_lab = unit('LAB-BDRS', 'Laboratorium')
    unit('RAD', 'Radiologi')
    unit('PATOLOGI-MIKRO', 'Patologi')
    unit('KSM-PD', 'KSM Penyakit Dalam')
    unit_ksm = unit('KSM-ANESTESI', 'KSM Anestesi')
    unit_bank = unit('BANK-DARAH-BDRS', 'Bank Darah', unit_lab, level=4)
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
    asesor = akun('uji.asesor.bedah', '', unit_b, role='ASESOR')
    dpjp_j = akun('uji.dpjp.jantung', 'DOKTER_SPESIALIS', unit_j)
    sp_an = akun('uji.sp.anestesi', 'DOKTER_SPESIALIS', unit_ksm)
    utd = akun('uji.petugas.bank.darah', 'PERAWAT', unit_bank)
    analis = akun('uji.analis.lab', 'ANALIS_LAB', unit_lab)
    peninjau = akun('uji.peninjau.bedah', 'DOKTER_SPESIALIS', unit_b)
    admin = User.objects.create_superuser('uji.super', password=sandi)

    call_command('seed_poli_bedah_penunjang', reviewer=peninjau.username, verbosity=0)
    call_command('seed_poli_jantung_penunjang', reviewer=peninjau.username, verbosity=0)
    kemarin = timezone.localdate() - timedelta(days=1)
    for item in ItemPenunjang.objects.filter(kode__startswith='bedah-'):
        TarifPenunjang.objects.create(item=item, penjamin='UMUM', nominal=50000, valid_from=kemarin)

    hari = timezone.localdate()
    nomor = [0]

    def kunjungan(no_rm, nama, unit_kerja, poli, dokter, hp='', dpjp_nama='', **ekstra):
        nomor[0] += 1
        pasien = Pasien.objects.create(no_rm=no_rm, nama_lengkap=nama, tanggal_lahir='1980-02-02',
                                       jenis_kelamin='L', no_hp=hp,
                                       pendidikan_terakhir=ekstra.pop('pendidikan', ''))
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=f'UJI7-{nomor[0]:03d}', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=unit_kerja, poliklinik=poli,
            dpjp=dpjp_nama, **ekstra)
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dokter, unit=unit_kerja, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timedelta(days=30), is_active=True, source_version='UJI-CI-F7',
            assigned_by=admin)
        return v

    def simpan(v, langkah, payload, user, line=BEDAH):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v).first()
        return save_step(v.pk, user, langkah, payload, wf.version if wf else 0, service_line=line)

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

    def bedah(no_rm, nama, hp='', dpjp_nama=DOKTER, sampai=8, **ekstra):
        v = kunjungan(no_rm, nama, unit_b, 'POLI_BEDAH', dpjp, hp=hp, dpjp_nama=dpjp_nama, **ekstra)
        if sampai:
            isi_asesmen(v, sampai)
        return v

    # ---- 7.1 booking kontrol. Jadwal dokter: kuota 3, setiap hari; dokter kedua kuota 1 yang sudah terisi.
    JadwalDokterPoli.objects.create(
        nama_dokter=DOKTER, poliklinik='POLI_BEDAH', hari_praktik='Setiap hari', jam_mulai=jam_waktu(8, 0),
        jam_selesai=jam_waktu(12, 0), kuota_maksimal=3, durasi_per_pasien_menit=15)
    jadwal_penuh = JadwalDokterPoli.objects.create(
        nama_dokter=DOKTER_PENUH, poliklinik='POLI_BEDAH', hari_praktik='Setiap hari',
        jam_mulai=jam_waktu(8, 0), jam_selesai=jam_waktu(12, 0), kuota_maksimal=1,
        durasi_per_pasien_menit=15)
    vk1 = bedah('UJI7-KONTROL-1', 'Pasien Uji Tujuh Kontrol Satu')
    vk2 = bedah('UJI7-KONTROL-2', 'Pasien Uji Tujuh Kontrol Dua', dpjp_nama=DOKTER_PENUH)
    vpenuh = bedah('UJI7-PENUH', 'Pasien Uji Tujuh Pengisi Kuota', dpjp_nama=DOKTER_PENUH, sampai=0)
    BookingKontrol.objects.create(
        kunjungan_asal=vpenuh, pasien=vpenuh.pasien, unit=unit_b, dokter=dpjp, jadwal=jadwal_penuh,
        tanggal=hari + timedelta(days=7), status='BOOKED', dibuat_oleh=admin)
    vj = kunjungan('UJI7-JANTUNG', 'Pasien Uji Tujuh Jantung', unit_j, 'POLI-JANTUNG', dpjp_j,
                   dpjp_nama='dr. Jantung Uji, Sp.JP')

    # ---- 7.2 pengingat H-1: tiga booking aktif (dua bernomor, satu tanpa nomor) + BATAL + TANPA_SLOT + unit lain.
    besok = hari + timedelta(days=1)
    pengingat = {}

    def booking(kunci, nama, hp, status, unit_kerja=unit_b, jam=None):
        v = kunjungan(f'UJI7-PGT-{kunci}', nama, unit_kerja, 'POLI_BEDAH' if unit_kerja == unit_b else 'POLI-JANTUNG',
                      dpjp if unit_kerja == unit_b else dpjp_j, hp=hp,
                      diagnosa_masuk='Diagnosis rahasia uji tujuh')
        pengingat[kunci] = BookingKontrol.objects.create(
            kunjungan_asal=v, pasien=v.pasien, unit=unit_kerja, dokter=dpjp, tanggal=besok,
            jam_estimasi=jam, status=status, dibuat_oleh=admin)
    booking('A', 'Pasien Pengingat Alfa', '081234500001', 'BOOKED', jam=jam_waktu(8, 0))
    booking('B', 'Pasien Pengingat Bravo', '081234500002', 'BOOKED', jam=jam_waktu(8, 15))
    booking('C', 'Pasien Pengingat Charlie', '', 'BOOKED', jam=jam_waktu(8, 30))
    booking('D', 'Pasien Pengingat Delta', '081234500004', 'BATAL')
    booking('E', 'Pasien Pengingat Echo', '081234500005', 'TANPA_SLOT')
    booking('F', 'Pasien Pengingat Foxtrot', '081234500006', 'BOOKED', unit_kerja=unit_j, jam=jam_waktu(9, 0))

    # ---- 7.3 order pra-kontrol
    vo = bedah('UJI7-ORDER', 'Pasien Uji Tujuh Order')
    vo_j = vj

    # ---- 7.4 hambatan KE 2
    vh1 = bedah('UJI7-HAMBATAN-1', 'Pasien Uji Tujuh Hambatan Satu', pendidikan='S1_S2_S3',
                hambatan_komunikasi='Pasien <b>tuli</b> sebagian', hambatan_edukasi='Perlu juru bahasa isyarat')
    vh2 = bedah('UJI7-HAMBATAN-2', 'Pasien Uji Tujuh Hambatan Dua')
    simpan(vh1, 5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO',
                    'bahasa_edukasi': 'DAERAH', 'pendengaran_edukasi': 'TERGANGGU',
                    'penglihatan_edukasi': 'BAIK'}, perawat)

    # ---- 7.5 tiket IBS: tujuh jadwal pada tanggal yang sama, jam berjarak dua jam, ruang berbeda.
    tgl_ibs = hari + timedelta(days=3)
    jadwal = {}
    for i, (kunci, ruang) in enumerate((('J1', 'OK-1'), ('J2', 'OK-2'), ('J3', 'OK-1'), ('J4', 'OK-2'),
                                        ('J5', 'OK-1'), ('J6', 'OK-2'), ('J7', 'OK-1'))):
        v = bedah(f'UJI7-IBS-{kunci}', f'Pasien Tiket {kunci}')
        jadwal[kunci] = ibs.buat_jadwal(v, dpjp, {
            'jenis_ok': 'BERSIH', 'anestesi': 'GA', 'kebutuhan_darah': 'PRC', 'darah_kolf': 2,
            'tindakan_nama': f'Herniorafi tiket {kunci}', 'durasi_menit': 60, 'sisi': 'KANAN',
            'tanggal_operasi': tgl_ibs, 'jam_mulai': jam_waktu(7 + 2 * i, 0), 'ruang_ok': ruang})
    return {'sandi': sandi, 'vk1': vk1, 'vk2': vk2, 'vj': vj, 'vo': vo, 'vo_j': vo_j, 'vh1': vh1, 'vh2': vh2,
            'pengingat': pengingat, 'besok': besok, 'jadwal': jadwal, 'tgl_ibs': tgl_ibs, 'hari': hari,
            'simpan': simpan,
            'orm': {'dpjp': dpjp, 'perawat': perawat, 'asesor': asesor, 'dpjp_j': dpjp_j, 'sp_an': sp_an,
                    'utd': utd, 'analis': analis, 'admin': admin}}


# --------------------------------------------------------------------------- skenario
def stub_cdn(route):
    url = route.request.url
    tipe = 'text/css' if url.endswith('.css') else 'application/javascript' if url.endswith('.js') else 'font/woff2'
    route.fulfill(status=200, body='', content_type=tipe)


def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    from pasien.ibs_models import JadwalOperasi, KonsulPraAnestesi, PermintaanDarah
    from pasien.models import BillingItem, BookingKontrol, IgdAssessmentWorkflow, OrderPenunjang, WhatsAppLog
    from pasien.services import ibs, ibs_tiket
    from pasien.services.ibs import butir_daftar_periksa

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data()
    sandi = data['sandi']
    U = data['orm']
    hari, besok, tgl_ibs = data['hari'], data['besok'], data['tgl_ibs']
    simpan = data['simpan']
    pengumpul = []
    halaman = set()
    konteks = {}
    n_login = [0]

    def ctx_baru(peran, lebar=1280):
        ctx = browser.new_context(viewport={'width': lebar, 'height': 900})
        ctx.set_default_timeout(15000)
        # Sandbox lokal tanpa DNS: CDN Bootstrap diganti isi kosong supaya galat jaringan CDN tidak
        # tercatat sebagai galat produk (di CI CDN terjangkau).
        ctx.route(re.compile(r'https://cdn\.jsdelivr\.net/.*'), stub_cdn)
        page = ctx.new_page()
        pengumpul.append((peran, d.PengumpulGalat(page)))
        return ctx, page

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

    gagal_login = {}
    for peran, user in (('dpjp', 'uji.dpjp.bedah'), ('perawat', 'uji.perawat.bedah'),
                        ('asesor', 'uji.asesor.bedah'), ('dpjp_j', 'uji.dpjp.jantung'),
                        ('sp_an', 'uji.sp.anestesi'), ('utd', 'uji.petugas.bank.darah'),
                        ('analis', 'uji.analis.lab'), ('super', 'uji.super')):
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            gagal_login[peran] = f'{type(exc).__name__}: {exc}'
    laporan.butir('Login delapan akun uji (DPJP Bedah, perawat, asesor, DPJP Jantung, Sp.An, UTD, analis lab, superuser)',
                  not gagal_login, 'berhasil: ' + ', '.join(konteks) + (
                      '; gagal: ' + json.dumps(gagal_login) if gagal_login else ''))
    if gagal_login:
        return

    def pg(peran):
        return konteks[peran][1]

    def csrf(peran):
        for c in konteks[peran][0].cookies():
            if c['name'] == 'csrftoken':
                return c['value']
        return ''

    def status_get(peran, url):
        return konteks[peran][0].request.get(base + url, max_redirects=0).status

    def post(peran, url, form):
        return konteks[peran][0].request.post(
            base + url, form=form, max_redirects=0,
            headers={'X-CSRFToken': csrf(peran), 'Referer': base + '/'})

    def buka(page, url, tunggu=True):
        halaman.add(url)
        resp = page.goto(base + url)
        if tunggu:
            page.wait_for_load_state('networkidle')
        return resp

    def u_poli(visit, step, kategori=None):
        url = f"{reverse('pasien:poli_workflow', args=[visit.pk])}?step={step}"
        return f'{url}&kategori={kategori}' if kategori else url

    def simpan9(v, payload, user=None):
        return simpan(v, 9, payload, user or U['dpjp'])

    def payload9(v):
        return dict(IgdAssessmentWorkflow.objects.get(kunjungan=v).draft_payload.get('9') or {})

    def booking_kontrol(v):
        return list(BookingKontrol.objects.filter(kunjungan_asal=v).order_by('pk'))

    def teks_booking(page):
        loc = page.locator('[data-booking-kontrol]')
        return rapat(loc.first.inner_text()) if loc.count() and loc.first.is_visible() else ''

    p = pg('dpjp')
    vk1, vk2, vj = data['vk1'], data['vk2'], data['vj']

    # ============================================================ 7.1 booking kontrol
    def b1():
        simpan9(vk1, {'jadwal_kontrol_bedah': 'H7'})
        daftar = booking_kontrol(vk1)
        r = buka(p, u_poli(vk1, 9, 'kontrol'))
        teks = teks_booking(p)
        d.screenshot(p, keluaran, 'b1_booked')
        tgl_h7 = hari + timedelta(days=7)
        ok_booked = (len(daftar) == 1 and daftar[0].status == 'BOOKED' and tgl(tgl_h7) in teks
                     and 'Dipesan' in teks and 'estimasi 08:15' not in teks and 'estimasi 08:00' in teks)
        # Kuota penuh: dokter kedua berkuota 1 yang sudah terisi pada tanggal H7.
        simpan9(vk2, {'jadwal_kontrol_bedah': 'H7'})
        daftar2 = booking_kontrol(vk2)
        buka(p, u_poli(vk2, 9, 'kontrol'))
        teks2 = teks_booking(p)
        d.screenshot(p, keluaran, 'b1_tanpa_slot')
        ok_penuh = (len(daftar2) == 1 and daftar2[0].status == 'TANPA_SLOT' and 'Tanpa slot' in teks2
                    and 'Kuota penuh atau dokter tidak praktik' in teks2)
        return (r.status == 200 and ok_booked and ok_penuh,
                f'BOOKED: HTTP {r.status}, baris={[(b.status, str(b.tanggal), b.jam_estimasi) for b in daftar]}, teks={teks!r}; '
                f'TANPA_SLOT: baris={[(b.status, str(b.tanggal)) for b in daftar2]}, teks={teks2!r}')
    uji('b1 Simpan Langkah 9 dengan rencana kontrol H7: booking BOOKED (tanggal, jam estimasi) tampil baca-saja; '
        'kuota penuh menampilkan TANPA_SLOT beserta catatan', p, b1)

    def b2():
        sebelum = BookingKontrol.objects.filter(kunjungan_asal=vk1).count()
        simpan9(vk1, {'jadwal_kontrol_bedah': 'H7'})
        sesudah = booking_kontrol(vk1)
        return (len(sesudah) == sebelum == 1 and sesudah[0].status == 'BOOKED',
                f'baris booking sebelum={sebelum}, sesudah simpan ulang={[(b.status, str(b.tanggal)) for b in sesudah]}')
    uji('b2 Simpan ulang dengan tanggal sama: tidak ada baris booking baru', p, b2)

    def b3():
        simpan9(vk1, {'jadwal_kontrol_bedah': 'H14'})
        daftar = booking_kontrol(vk1)
        buka(p, u_poli(vk1, 9, 'kontrol'))
        teks = teks_booking(p)
        d.screenshot(p, keluaran, 'b3_ganti_tanggal')
        tgl_h14 = hari + timedelta(days=14)
        return ([b.status for b in daftar] == ['BATAL', 'BOOKED'] and daftar[0].tanggal == hari + timedelta(days=7)
                and daftar[1].tanggal == tgl_h14 and tgl(tgl_h14) in teks and 'Dipesan' in teks,
                f'baris={[(b.status, str(b.tanggal), b.catatan) for b in daftar]}; teks={teks!r}')
    uji('b3 Ganti tanggal (H7 ke H14): booking lama BATAL dan booking baru tampil', p, b3)

    def b4():
        pj = pg('dpjp_j')
        simpan(vj, 9, {'jadwal_kontrol': 'H7'}, U['dpjp_j'], line='RAJAL_JANTUNG')
        r = buka(pj, u_poli(vj, 9))
        d.screenshot(pj, keluaran, 'b4_jantung_langkah9')
        n_elemen = pj.locator('[data-booking-kontrol]').count()
        n_db = BookingKontrol.objects.filter(kunjungan_asal=vj).count()
        return (r.status == 200 and n_elemen == 0 and n_db == 0 and 'Booking kontrol' not in pj.inner_text('body'),
                f'HTTP {r.status}; [data-booking-kontrol] di halaman Jantung={n_elemen}; baris booking di DB={n_db}')
    uji('b4 Poli Jantung tidak menampilkan dan tidak membuat booking', pg('dpjp_j'), b4)

    def b5():
        simpan9(vk1, {'jadwal_kontrol_bedah': ''})
        daftar = booking_kontrol(vk1)
        aktif = [b for b in daftar if b.status in ('BOOKED', 'TANPA_SLOT', 'HADIR')]
        buka(p, u_poli(vk1, 9, 'kontrol'))
        teks = teks_booking(p)
        d.screenshot(p, keluaran, 'b5_dikosongkan')
        return (not aktif and [b.status for b in daftar][-1] == 'BATAL',
                f'status baris={[b.status for b in daftar]}; booking aktif={len(aktif)}; teks booking di halaman={teks!r}')
    uji('b5 Kosongkan rencana kontrol lalu simpan: booking saat ini BATAL, tidak ada booking aktif', p, b5)

    def b6():
        d1, d2 = hari + timedelta(days=20), hari + timedelta(days=22)
        simpan9(vk1, {'jadwal_kontrol_bedah': 'TANGGAL_MANUAL', 'tanggal_kontrol_manual': d1.isoformat()})
        awal = [b for b in booking_kontrol(vk1) if b.status == 'BOOKED']
        simpan9(vk1, {'jadwal_kontrol_bedah': 'TANGGAL_MANUAL', 'tanggal_kontrol_manual': d2.isoformat()})
        daftar = booking_kontrol(vk1)
        aktif = [b for b in daftar if b.status == 'BOOKED']
        buka(p, u_poli(vk1, 9, 'kontrol'))
        teks = teks_booking(p)
        return (len(awal) == 1 and awal[0].tanggal == d1 and len(aktif) == 1 and aktif[0].tanggal == d2
                and tgl(d2) in teks,
                f'sesudah manual {d1}: aktif={[str(b.tanggal) for b in awal]}; sesudah ubah ke {d2}: '
                f'status={[(b.status, str(b.tanggal)) for b in daftar]}; teks={teks!r}')
    uji('b6 Ubah hanya tanggal manual (TANGGAL_MANUAL): booking pindah ke tanggal baru', p, b6)

    # ============================================================ 7.2 pengingat H-1
    pa = data['pengingat']
    url_pengingat = reverse('pasien:pengingat_kontrol')
    url_kirim = reverse('pasien:pengingat_kontrol_kirim')
    pp = pg('perawat')

    def p1():
        r = buka(pp, url_pengingat)
        d.screenshot(pp, keluaran, 'p1_pengingat')
        baris = pp.evaluate("""() => Array.from(document.querySelectorAll('[data-pengingat-daftar] tr[data-booking]'))
            .map(r => [r.getAttribute('data-booking'), r.getAttribute('data-tanpa-telepon')])""")
        ada = {int(b): t for b, t in baris}
        sah = {pa['A'].pk, pa['B'].pk, pa['C'].pk}
        n_filter = pp.locator('[data-pengingat-filter] #tanggalKontrol').count()
        nilai_tgl = pp.input_value('#tanggalKontrol')
        return (r.status == 200 and set(ada) == sah and n_filter == 1 and nilai_tgl == besok.isoformat()
                and not ({pa['D'].pk, pa['E'].pk, pa['F'].pk} & set(ada)),
                f'HTTP {r.status}; baris={ada}; tanggal bawaan={nilai_tgl} (besok={besok}); '
                f'BATAL/TANPA_SLOT/unit Jantung tampil={sorted({pa["D"].pk, pa["E"].pk, pa["F"].pk} & set(ada))}')
    uji('p1 Halaman pengingat memuat hanya booking BOOKED besok unit Bedah (BATAL, TANPA_SLOT, unit lain tidak)', pp, p1)

    def p2():
        buka(pp, url_pengingat)
        nilai = {int(pk): pp.locator(f'tr[data-booking="{pk}"]').get_attribute('data-tanpa-telepon')
                 for pk in (pa['A'].pk, pa['B'].pk, pa['C'].pk)}
        lencana = rapat(pp.locator(f'tr[data-booking="{pa["C"].pk}"]').inner_text())
        return (nilai == {pa['A'].pk: '0', pa['B'].pk: '0', pa['C'].pk: '1'} and 'Tanpa nomor' in lencana,
                f'data-tanpa-telepon={nilai}; baris tanpa nomor: {lencana!r}')
    uji('p2 Pasien tanpa nomor HP ditandai (data-tanpa-telepon="1")', pp, p2)

    def p3():
        buka(pp, url_pengingat)
        pp.click('form[data-pengingat-kirim] button[type="submit"]')
        pp.wait_for_load_state('networkidle')
        teks = rapat(pp.inner_text('body'))
        d.screenshot(pp, keluaran, 'p3_kirim_simulasi')
        log = WhatsAppLog.objects.filter(jenis_pesan='REMINDER_H1')
        return ('2 terkirim' in teks and '1 dilewati' in teks and '0 gagal' in teks and 'disimulasikan' in teks
                and log.count() == 2 and set(log.values_list('status', flat=True)) == {'SIMULASI'},
                f'ringkasan di halaman: {potong(teks[teks.find("Pengingat kontrol"):], 260)!r}; '
                f'log={[(l.status, l.idempotency_key) for l in log]}')
    uji('p3 Kirim pengingat (gateway tanpa token): ringkasan terkirim/dilewati/gagal dan pemberitahuan simulasi', pp, p3)

    def p4():
        # Booking B diberi log SENT: kirim kedua melewatinya; booking A hanya bersimulasi, jadi dikirim ulang (:u2).
        WhatsAppLog.objects.create(
            nomor_tujuan='6281234500002', jenis_pesan='REMINDER_H1', pesan='uji', status='SENT', provider='fonnte',
            idempotency_key=f'REMINDER_H1:{pa["B"].pk}:{besok}:u9')
        time.sleep(6)  # jendela throttle gateway per nomor 5 detik
        buka(pp, url_pengingat)
        pp.click('form[data-pengingat-kirim] button[type="submit"]')
        pp.wait_for_load_state('networkidle')
        teks = rapat(pp.inner_text('body'))
        kunci_a = list(WhatsAppLog.objects.filter(idempotency_key__startswith=f'REMINDER_H1:{pa["A"].pk}:')
                       .order_by('pk').values_list('idempotency_key', 'status'))
        n_b = WhatsAppLog.objects.filter(idempotency_key__startswith=f'REMINDER_H1:{pa["B"].pk}:').count()
        return (kunci_a == [(f'REMINDER_H1:{pa["A"].pk}:{besok}', 'SIMULASI'),
                            (f'REMINDER_H1:{pa["A"].pk}:{besok}:u2', 'SIMULASI')]
                and n_b == 2 and '1 terkirim' in teks and '2 dilewati' in teks,
                f'log A={kunci_a}; log B={n_b} (SIMULASI awal + SENT tidak bertambah); '
                f'ringkasan: {potong(teks[teks.find("Pengingat kontrol"):], 200)!r}')
    uji('p4 Kirim kedua: booking tersimulasi dikirim ulang dengan kunci :u2, booking berlog SENT dilewati', pp, p4)

    def p5():
        hasil = {nama: status_get(peran, url_pengingat) for nama, peran in (
            ('perawat', 'perawat'), ('dpjp', 'dpjp'), ('asesor', 'asesor'), ('dpjp_jantung', 'dpjp_j'))}
        kirim_asesor = post('asesor', url_kirim, {'tanggal': besok.isoformat()}).status
        kirim_jantung = post('dpjp_j', url_kirim, {'tanggal': besok.isoformat()}).status
        return (hasil['perawat'] == 200 and hasil['dpjp'] == 200 and hasil['asesor'] == 403
                and hasil['dpjp_jantung'] == 403 and kirim_asesor == 403 and kirim_jantung == 403,
                f'GET: {hasil}; POST kirim asesor={kirim_asesor}, DPJP Jantung={kirim_jantung}')
    uji('p5 Akses pengingat: perawat dan DPJP Bedah 200; asesor dan pengguna unit lain 403 (GET dan POST)', pp, p5)

    def p6():
        daftar = list(WhatsAppLog.objects.filter(jenis_pesan='REMINDER_H1', status='SIMULASI'))
        dilarang = ['Diagnosis rahasia uji tujuh', 'Hernia', 'UJI7-PGT', 'diagnosis', 'RM']
        ada = sorted({k for l in daftar for k in dilarang if k.lower() in l.pesan.lower()})
        contoh = daftar[0].pesan if daftar else ''
        return (len(daftar) == 3 and not ada and 'Pasien Pengingat' in contoh,
                f'pesan diperiksa={len(daftar)}; kata terlarang yang ditemukan={ada}; contoh pesan: {contoh!r}')
    uji('p6 Isi pesan WhatsApp (WhatsAppLog.pesan) tanpa diagnosis dan tanpa nomor RM', None, p6)

    # ============================================================ 7.3 order pra-kontrol
    vo, vo_j = data['vo'], data['vo_j']
    from klinis.models import ItemPenunjang
    item_a = ItemPenunjang.objects.get(kode='bedah-darah-lengkap')
    item_b = ItemPenunjang.objects.get(kode='bedah-gds')
    item_c = ItemPenunjang.objects.get(kode='bedah-ureum')
    tanggal_rencana = hari + timedelta(days=7)

    def isi_keranjang(page, item, tanggal=None, indikasi='Pra-kontrol (uji)'):
        """Klik paket, sisakan hanya ``item`` di keranjang, isi indikasi/spesimen/tanggal; tidak mengirim."""
        page.click('[data-poli-bundle]:has-text("Paket Pra-Operasi Mayor")')
        page.wait_for_selector('.pj-cart__row')
        for _ in range(30):
            baris = page.locator('.pj-cart__row')
            salah = [i for i in range(baris.count())
                     if rapat(baris.nth(i).locator('.pj-cart__nama').inner_text()) != item.nama]
            if not salah:
                break
            baris.nth(salah[-1]).locator('button:has-text("Hapus")').click()
        baris = page.locator('.pj-cart__row')
        if baris.count() != 1:
            raise RuntimeError(f'keranjang berisi {baris.count()} baris, bukan 1 ({item.nama})')
        baris.first.locator('textarea').fill(indikasi)
        spesimen = baris.first.locator('input[type="text"]')
        if spesimen.count():
            spesimen.first.fill('darah')
        if tanggal:
            baris.first.locator('input[data-poli-tanggal-rencana]').fill(tanggal)

    def kirim_keranjang(page):
        page.click('[data-poli-order-submit]')
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(500)

    def o1():
        r = buka(p, u_poli(vo, 7))
        aktif = p.locator('section[data-poli-layer-penunjang][data-poli-tanggal-rencana-aktif="1"]').count()
        isi_keranjang(p, item_a, tanggal_rencana.isoformat())
        n_input = p.locator('input[data-poli-tanggal-rencana]').count()
        atr = p.locator('input[data-poli-tanggal-rencana]').first.evaluate(
            "e => [e.type, e.name, e.min, e.max]")
        d.screenshot(p, keluaran, 'o1_keranjang_tanggal')
        kirim_keranjang(p)
        # Poli Jantung: tanpa atribut aktif dan tanpa input tanggal, termasuk setelah item masuk keranjang.
        pj = pg('dpjp_j')
        buka(pj, u_poli(vo_j, 7))
        aktif_j = pj.locator('[data-poli-tanggal-rencana-aktif]').count()
        kartu = pj.locator('[data-poli-kartu-pilih]')
        if kartu.count():
            kartu.first.click()
        input_j = pj.locator('input[data-poli-tanggal-rencana]').count()
        d.screenshot(pj, keluaran, 'o1_jantung_panel')
        return (r.status == 200 and aktif == 1 and n_input == 1 and atr[0] == 'date' and atr[1] == 'tanggal_rencana'
                and atr[2] == hari.isoformat() and atr[3] == (hari + timedelta(days=90)).isoformat()
                and aktif_j == 0 and input_j == 0,
                f'Bedah: panel aktif={aktif}, input tanggal di keranjang={n_input}, [type,name,min,max]={atr}; '
                f'Jantung: atribut aktif={aktif_j}, input tanggal={input_j} (kartu terpilih={kartu.count()})')
    uji('o1 Panel penunjang Bedah punya atribut tanggal rencana aktif dan input date (min hari ini, maks +90); '
        'Poli Jantung tidak', p, o1)

    def o2():
        order = OrderPenunjang.objects.get(kunjungan=vo, nama_pemeriksaan=item_a.nama)
        buka(p, u_poli(vo, 7))
        span = p.locator(f'span[data-poli-terjadwal="{tanggal_rencana.isoformat()}"]')
        teks_span = rapat(span.first.inner_text()) if span.count() else ''
        # Order lain hari ini sebagai pembanding: harus ditagih dan tampil di daftar kerja.
        isi_keranjang(p, item_b)
        kirim_keranjang(p)
        order_b = OrderPenunjang.objects.get(kunjungan=vo, nama_pemeriksaan=item_b.nama)
        pa_ = pg('analis')
        buka(pa_, reverse('pasien:ancillary_worklist') + '?jenis=LAB')
        teks_lab = pa_.inner_text('body')
        d.screenshot(pa_, keluaran, 'o2_daftar_kerja_lab_hari_ini')
        n_tagihan = BillingItem.objects.filter(kunjungan=vo).count()
        return (order.tanggal_rencana == tanggal_rencana and order.billing_item_id is None
                and teks_span == f'terjadwal {tgl(tanggal_rencana)}' and order_b.billing_item_id is not None
                and n_tagihan == 1 and item_a.nama not in teks_lab and item_b.nama in teks_lab,
                f'order {item_a.nama}: tanggal_rencana={order.tanggal_rencana}, status={order.status}, tagihan={order.billing_item_id}; '
                f'label panel={teks_span!r}; order pembanding {item_b.nama}: tagihan={order_b.billing_item_id}; '
                f'tagihan kunjungan={n_tagihan}; daftar kerja lab hari ini memuat {item_a.nama}={item_a.nama in teks_lab}, '
                f'{item_b.nama}={item_b.nama in teks_lab}')
    uji('o2 Order tanggal rencana masa depan: label "terjadwal dd/mm/YYYY", tanpa tagihan, belum di daftar kerja lab hari ini', p, o2)

    def o3():
        r = buka(p, u_poli(vo, 10))
        klaim = rapat(p.locator('[data-poli-klaim]').inner_text()) if p.locator('[data-poli-klaim]').count() else ''
        d.screenshot(p, keluaran, 'o3_langkah10_klaim')
        harapan = f'Order {item_a.nama} terjadwal {tgl(tanggal_rencana)}.'
        return (r.status == 200 and harapan in klaim and f'Order {item_a.nama} belum ditagih' not in klaim,
                f'HTTP {r.status}; dicari {harapan!r}; blok klaim: {potong(klaim, 360)!r}')
    uji('o3 Langkah 10 kesiapan klaim memuat "Order <nama> terjadwal dd/mm/YYYY." (bukan "belum ditagih")', p, o3)

    def o4():
        buka(p, u_poli(vo, 7))
        n_awal = OrderPenunjang.objects.filter(kunjungan=vo).count()
        hasil, server = {}, {}
        for nama, nilai in (('lampau', (hari - timedelta(days=1)).isoformat()),
                            ('91_hari', (hari + timedelta(days=91)).isoformat())):
            if not p.locator('.pj-cart__row').count():
                isi_keranjang(p, item_c)
            baris = p.locator('.pj-cart__row').first
            baris.locator('textarea').fill('Uji tanggal tidak sah')
            spesimen = baris.locator('input[type="text"]')
            if spesimen.count():
                spesimen.first.fill('darah')
            # Isian type=date menolak nilai di luar min/max pada UI; setel lewat DOM untuk menguji server.
            baris.locator('input[data-poli-tanggal-rencana]').evaluate(
                "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); }", nilai)
            with p.expect_response(lambda r: 'asesmen-poli' in r.url and r.request.method == 'POST') as info:
                p.click('[data-poli-order-submit]')
            try:
                server[nama] = rapat(info.value.text())[:300]
            except Exception:  # noqa: BLE001
                server[nama] = '?'
            p.wait_for_function(
                "() => { const s = document.querySelector('[data-poli-order-status]');"
                " return s && s.textContent.trim().length > 0 && !/Mengirim/.test(s.textContent); }")
            hasil[nama] = rapat(p.inner_text('[data-poli-order-status]'))
        d.screenshot(p, keluaran, 'o4_galat_tanggal')
        n_akhir = OrderPenunjang.objects.filter(kunjungan=vo).count()
        halaman_ok = 'Server Error' not in p.inner_text('body') and 'Internal Server Error' not in p.inner_text('body')
        ok_server = all('Tanggal rencana harus' in t and '90 hari' in t for t in server.values())
        return (all(hasil.values()) and ok_server and n_awal == n_akhir and halaman_ok,
                f'pesan di UI={hasil} (catatan: UI hanya menampilkan pesan umum); isi respons server={server}; order sebelum={n_awal}, sesudah={n_akhir}; halaman tetap termuat tanpa 500={halaman_ok}')
    uji('o4 Tanggal lampau dan lebih dari 90 hari: pesan galat ramah, tanpa 500, tidak ada order baru', p, o4)

    def o5():
        order = OrderPenunjang.objects.get(kunjungan=vo, nama_pemeriksaan=item_a.nama)
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=hari)
        pa_ = pg('analis')
        buka(pa_, reverse('pasien:ancillary_worklist') + '?jenis=LAB')
        teks_lab = pa_.inner_text('body')
        d.screenshot(pa_, keluaran, 'o5_daftar_kerja_hari_h')
        OrderPenunjang.objects.filter(pk=order.pk).update(tanggal_rencana=tanggal_rencana)
        return (item_a.nama in teks_lab,
                f'setelah tanggal rencana order {item_a.nama} diubah ke hari ini lewat ORM, daftar kerja lab memuatnya={item_a.nama in teks_lab}')
    uji('o5 Pada hari rencana (tanggal diubah lewat ORM), order tampil di daftar kerja unit penunjang', pg('analis'), o5)

    # ============================================================ 7.4 hambatan KE 2
    vh1, vh2 = data['vh1'], data['vh2']

    def baca_hambatan(page):
        loc = page.locator('[data-hambatan-ke2]')
        if not loc.count():
            return None
        return loc.first.evaluate("""e => ({
            butir: Array.from(e.querySelectorAll('div')).map(x => [x.querySelector('dt').textContent.trim(),
                                                                  x.querySelector('dd').textContent.trim()]),
            n_b: e.querySelectorAll('b').length, html_dd: Array.from(e.querySelectorAll('dd')).map(x => x.innerHTML)})""")

    def h1():
        r = buka(p, u_poli(vh1, 9, 'edukasi'))
        p.locator('[data-hambatan-ke2]').wait_for(state='visible')
        a = baca_hambatan(p)
        d.screenshot(p, keluaran, 'h1_hambatan_terisi')
        buka(p, u_poli(vh2, 9, 'edukasi'))
        b = baca_hambatan(p)
        d.screenshot(p, keluaran, 'h1_hambatan_kosong')
        if a is None or b is None:
            return False, f'[data-hambatan-ke2] tidak ada: terisi={a}, kosong={b}'
        label = ['Bahasa', 'Pendengaran', 'Penglihatan', 'Tingkat pendidikan', 'Hambatan komunikasi dan edukasi']
        isi_a = ['Bahasa daerah', 'Terganggu', 'Baik', 'S1 / S2 / S3',
                 'Pasien <b>tuli</b> sebagian; Perlu juru bahasa isyarat']
        ok_a = (a['butir'] == [list(x) for x in zip(label, isi_a)] and a['n_b'] == 0
                and '&lt;b&gt;' in a['html_dd'][4])
        ok_b = b['butir'] == [[x, 'Tidak dicatat'] for x in label]
        return (r.status == 200 and ok_a and ok_b,
                f'terisi: butir={a["butir"]}, elemen <b> baru={a["n_b"]}, innerHTML hambatan={a["html_dd"][-1]!r}; '
                f'kosong: butir={b["butir"]}')
    uji('h1 Langkah 9 Bedah: [data-hambatan-ke2] memuat bahasa, pendengaran, penglihatan, pendidikan, dan catatan '
        'hambatan (kosong "Tidak dicatat"); teks ber-<b> tampil literal tanpa elemen <b>', p, h1)

    def h2():
        buka(p, u_poli(vh1, 9, 'edukasi'))
        teks = rapat(p.locator('[data-hambatan-ke2]').inner_text())
        kurang = [k for k in ('Bahasa daerah', 'Pendengaran', 'Penglihatan', 'Terganggu', 'Baik') if k not in teks]
        return not kurang, f'teks ringkasan: {teks!r}; butir Langkah 5 yang tidak tampil={kurang}'
    uji('h2 Butir bahasa, pendengaran, dan penglihatan dari Langkah 5 tampil di ringkasan', p, h2)

    def h3():
        pj = pg('dpjp_j')
        buka(pj, u_poli(vj, 9))
        n_j = pj.locator('[data-hambatan-ke2]').count()
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=vh1)
        versi, payload_awal = wf.version, json.dumps(wf.draft_payload, sort_keys=True)
        buka(p, u_poli(vh1, 9))
        wf.refresh_from_db()
        sama_sesudah_buka = wf.version == versi and json.dumps(wf.draft_payload, sort_keys=True) == payload_awal
        simpan9(vh1, {'rencana_terapi': 'Terapi uji tujuh'})
        wf.refresh_from_db()
        kunci_hambatan = [k for k in (wf.draft_payload.get('9') or {}) if 'hambatan' in k]
        return (n_j == 0 and sama_sesudah_buka and not kunci_hambatan,
                f'Jantung [data-hambatan-ke2]={n_j}; buka Langkah 9 tidak mengubah versi/payload={sama_sesudah_buka}; '
                f'kunci "hambatan" di payload Langkah 9 setelah simpan={kunci_hambatan}')
    uji('h3 Poli Jantung tanpa ringkasan; membuka dan menyimpan Langkah 9 tidak memasukkan hambatan ke payload', pg('dpjp_j'), h3)

    # ============================================================ 7.5 tiket IBS
    J = data['jadwal']
    url_tiket = reverse('pasien:ibs_tiket')
    url_daftar = reverse('pasien:ibs_daftar')
    ps, pu = pg('sp_an'), pg('utd')

    def sel(jenis, pk):
        return f'section[data-tiket-jenis="{jenis}"] tr[data-tiket="{pk}"]'

    def tiket(kunci, jenis):
        jd = JadwalOperasi.objects.get(pk=J[kunci].pk)
        return jd.konsul_anestesi if jenis == 'ANESTESI' else jd.permintaan_darah

    def aksi(page, jenis, pk, nama_aksi, jawaban=None):
        baris = page.locator(sel(jenis, pk))
        if jawaban is not None:
            baris.locator('input[name="jawaban"]').fill(jawaban)
        baris.locator(f'[data-aksi="{nama_aksi}"]').click()
        page.wait_for_load_state('networkidle')
        return rapat(page.inner_text('body'))

    def t1():
        # Tiket sudah ada (jadwal dibuat saat penyiapan); struktur halaman diperiksa dahulu.
        r = buka(ps, url_tiket)
        rs = buka(pu, url_tiket)
        d.screenshot(ps, keluaran, 't1_tiket_sp_an')
        d.screenshot(pu, keluaran, 't1_tiket_utd')
        jenis_s = ps.evaluate("() => Array.from(document.querySelectorAll('section[data-tiket-jenis]')).map(s => s.dataset.tiketJenis)")
        jenis_u = pu.evaluate("() => Array.from(document.querySelectorAll('section[data-tiket-jenis]')).map(s => s.dataset.tiketJenis)")
        baris = ps.evaluate("""() => Array.from(document.querySelectorAll('section[data-tiket-jenis="ANESTESI"] tr[data-tiket]'))
            .map(r => [r.dataset.tiket, r.dataset.tiketStatus])""")
        # Keadaan kosong: batalkan sementara semua tiket darah ditolak? Cukup periksa pada petugas yang tidak berhak lihat isi
        # lewat filter status akhir: setelah semua tiket diproses pada butir berikut, [data-tiket-kosong] dicek di t5.
        return (r.status == 200 and rs.status == 200 and jenis_s == ['ANESTESI'] and jenis_u == ['DARAH']
                and len(baris) == 7 and all(s == 'MENUNGGU' for _, s in baris),
                f'Sp.An: HTTP {r.status}, section={jenis_s}, baris anestesi (pk,status)={baris}; UTD: HTTP {rs.status}, section={jenis_u}')
    uji('t1 Halaman ibs_tiket: section per jenis sesuai unit penerima, baris tr[data-tiket][data-tiket-status]', ps, t1)

    def t2():
        k = tiket('J1', 'ANESTESI')
        buka(ps, url_tiket)
        aksi(ps, 'ANESTESI', k.pk, 'DIPROSES')
        st1 = ps.locator(sel('ANESTESI', k.pk)).get_attribute('data-tiket-status')
        aksi(ps, 'ANESTESI', k.pk, 'SELESAI')
        st2 = ps.locator(sel('ANESTESI', k.pk)).get_attribute('data-tiket-status')
        d.screenshot(ps, keluaran, 't2_anestesi_selesai')
        jd = JadwalOperasi.objects.get(pk=J['J1'].pk)
        terpenuhi = next(b for b in butir_daftar_periksa(jd) if b['kode'] == 'KONSUL_ANESTESI')['terpenuhi']
        return (st1 == 'DIPROSES' and st2 == 'SELESAI' and terpenuhi,
                f'status setelah Proses={st1}, setelah Selesai={st2}; butir KONSUL_ANESTESI terpenuhi={terpenuhi}')
    uji('t2 Petugas Sp.An: MENUNGGU, Proses, Selesai; butir KONSUL_ANESTESI pada jadwal terpenuhi', ps, t2)

    def t3():
        k = tiket('J2', 'DARAH')
        buka(pu, url_tiket)
        teks = aksi(pu, 'DARAH', k.pk, 'DITOLAK', jawaban='')
        st_kosong = PermintaanDarah.objects.get(pk=k.pk).status
        d.screenshot(pu, keluaran, 't3_tolak_tanpa_jawaban')
        pesan_ramah = 'Server Error' not in teks and '500' not in teks[:200]
        aksi(pu, 'DARAH', k.pk, 'DITOLAK', jawaban='Stok darah kosong')
        k.refresh_from_db()
        jd = JadwalOperasi.objects.get(pk=J['J2'].pk)
        terpenuhi = next(b for b in butir_daftar_periksa(jd) if b['kode'] == 'DARAH_SIAP')['terpenuhi']
        n_form = pu.locator(f'{sel("DARAH", k.pk)} form[data-tiket-aksi]').count()
        d.screenshot(pu, keluaran, 't3_ditolak')
        return (st_kosong == 'MENUNGGU' and pesan_ramah and k.status == 'DITOLAK' and k.jawaban == 'Stok darah kosong'
                and not terpenuhi and n_form == 0,
                f'status setelah Tolak tanpa jawaban={st_kosong} (pesan di halaman: {potong(teks, 160)!r}); '
                f'dengan jawaban: status={k.status}, jawaban={k.jawaban!r}, DARAH_SIAP terpenuhi={terpenuhi}, form aksi untuk tiket final={n_form}')
    uji('t3 Petugas UTD: Tolak tanpa jawaban ditolak ramah; dengan jawaban DITOLAK, DARAH_SIAP tidak terpenuhi, form hilang', pu, t3)

    def t4():
        k_an, k_dr = tiket('J3', 'ANESTESI'), tiket('J3', 'DARAH')
        a = post('sp_an', url_tiket, {'jenis': 'DARAH', 'tiket': k_dr.pk, 'status': 'DIPROSES'}).status
        b = post('utd', url_tiket, {'jenis': 'ANESTESI', 'tiket': k_an.pk, 'status': 'DIPROSES'}).status
        c = post('asesor', url_tiket, {'jenis': 'ANESTESI', 'tiket': k_an.pk, 'status': 'DIPROSES'}).status
        su = pg('super')
        r = buka(su, url_tiket)
        n_form = su.locator('form[data-tiket-aksi]').count()
        n_sec = su.locator('section[data-tiket-jenis]').count()
        d.screenshot(su, keluaran, 't4_superuser_baca_saja')
        akses = {nama: status_get(peran, url_tiket) for nama, peran in
                 (('asesor', 'asesor'), ('perawat_bedah', 'perawat'), ('dpjp_jantung', 'dpjp_j'))}
        sama = (KonsulPraAnestesi.objects.get(pk=k_an.pk).status, PermintaanDarah.objects.get(pk=k_dr.pk).status)
        return (a == 403 and b == 403 and c == 403 and r.status == 200 and n_sec == 2 and n_form == 0
                and all(v == 403 for v in akses.values()) and sama == ('MENUNGGU', 'MENUNGGU'),
                f'POST silang: Sp.An->darah={a}, UTD->anestesi={b}, asesor={c}; superuser: HTTP {r.status}, section={n_sec}, '
                f'form[data-tiket-aksi]={n_form}; GET ditolak: {akses}; status tiket J3 tidak berubah={sama}')
    uji('t4 Hak ubah: petugas satu jenis tidak bisa mengubah jenis lain; superuser baca saja; asesor/unit lain 403', pg('super'), t4)

    def t5():
        # J5 terbuka (MENUNGGU); J2 DITOLAK baru (final); J1 SELESAI baru; J4 final lama (8 hari); J6 dibatalkan.
        from django.utils import timezone
        k4 = tiket('J4', 'ANESTESI')
        k4 = ibs_tiket.ubah_status(k4, U['sp_an'], 'DIPROSES')
        ibs_tiket.ubah_status(k4, U['sp_an'], 'SELESAI')
        KonsulPraAnestesi.objects.filter(pk=k4.pk).update(diproses_at=timezone.now() - timedelta(days=8))
        ibs.batalkan_jadwal(JadwalOperasi.objects.get(pk=J['J6'].pk), U['dpjp'], 'Tunda uji')
        # Tiket konsul J2 dan J6: J6 BATAL; sebelum dibatalkan masih MENUNGGU.
        buka(ps, url_tiket)
        urut = ps.evaluate("""() => Array.from(document.querySelectorAll('section[data-tiket-jenis="ANESTESI"] tr[data-tiket]'))
            .map(r => [Number(r.dataset.tiket), r.dataset.tiketStatus])""")
        d.screenshot(ps, keluaran, 't5_daftar_terbatas')
        pk = {kunci: tiket(kunci, 'ANESTESI').pk for kunci in J}
        ada = {kunci for kunci, n in pk.items() if n in [u[0] for u in urut]}
        status = {kunci: dict(urut).get(n) for kunci, n in pk.items()}
        idx_terbuka = [i for i, (_, s) in enumerate(urut) if s in ('MENUNGGU', 'DIPROSES')]
        idx_final = [i for i, (_, s) in enumerate(urut) if s in ('SELESAI', 'DITOLAK')]
        terbuka_dulu = (not idx_terbuka or not idx_final) or max(idx_terbuka) < min(idx_final)
        # Kosong: petugas Sp.An setelah semua terbuka diproses tidak dites; keadaan kosong dicek pada petugas darah di akhir.
        return ('J4' not in ada and 'J6' not in ada and 'J1' in ada and 'J5' in ada and terbuka_dulu
                and status['J1'] == 'SELESAI',
                f'baris tampil (pk,status)={urut}; J1(SELESAI baru) tampil={"J1" in ada}; J4 (final 8 hari lalu) tampil={"J4" in ada}; '
                f'J6 (jadwal BATAL) tampil={"J6" in ada}; J5 terbuka tampil={"J5" in ada}; terbuka dulu baru final={terbuka_dulu}')
    uji('t5 Daftar tiket terbatas: terbuka (jadwal TERJADWAL) lebih dulu lalu final 7 hari; final lama dan BATAL tidak tampil', ps, t5)

    def t6():
        from django.utils import timezone
        # a) daftar periksa sudah final: SELESAI pada tiket tidak mengubah daftar.
        JadwalOperasi.objects.filter(pk=J['J5'].pk).update(
            daftar_periksa={'PUASA_DIPENUHI': True}, daftar_periksa_final_at=timezone.now())
        k5 = tiket('J5', 'ANESTESI')
        buka(ps, url_tiket)
        aksi(ps, 'ANESTESI', k5.pk, 'DIPROSES')
        aksi(ps, 'ANESTESI', k5.pk, 'SELESAI')
        jd5 = JadwalOperasi.objects.get(pk=J['J5'].pk)
        final_ok = (KonsulPraAnestesi.objects.get(pk=k5.pk).status == 'SELESAI'
                    and jd5.daftar_periksa == {'PUASA_DIPENUHI': True})
        # b) jadwal SELESAI: halaman dimuat saat jadwal masih TERJADWAL, lalu jadwal diubah di belakang layar.
        k7 = tiket('J7', 'ANESTESI')
        buka(ps, url_tiket)
        aksi(ps, 'ANESTESI', k7.pk, 'DIPROSES')
        JadwalOperasi.objects.filter(pk=J['J7'].pk).update(status='SELESAI')
        teks = aksi(ps, 'ANESTESI', k7.pk, 'SELESAI') if ps.locator(sel('ANESTESI', k7.pk)).count() else ''
        status7 = KonsulPraAnestesi.objects.get(pk=k7.pk).status
        d.screenshot(ps, keluaran, 't6_jadwal_selesai')
        JadwalOperasi.objects.filter(pk=J['J7'].pk).update(status='TERJADWAL')
        return (final_ok and status7 == 'DIPROSES' and 'Jadwal operasi sudah' in teks,
                f'daftar periksa final: tiket SELESAI dan daftar tetap={jd5.daftar_periksa} ({final_ok}); '
                f'jadwal SELESAI: status tiket={status7}, pesan ramah "Jadwal operasi sudah"={"Jadwal operasi sudah" in teks}')
    uji('t6 Daftar periksa final tidak berubah saat SELESAI; tiket pada jadwal SELESAI ditolak dengan pesan ramah', ps, t6)

    def t7():
        # J2 punya tiket darah DITOLAK dan tiket konsul MENUNGGU; batalkan jadwalnya.
        jd = JadwalOperasi.objects.get(pk=J['J2'].pk)
        ibs.batalkan_jadwal(jd, U['dpjp'], 'Pasien menolak uji')
        darah = PermintaanDarah.objects.get(pk=J['J2'].permintaan_darah.pk)
        konsul = KonsulPraAnestesi.objects.get(pk=J['J2'].konsul_anestesi.pk)
        return (darah.status == 'DITOLAK' and darah.jawaban == 'Stok darah kosong' and konsul.status == 'BATAL'
                and JadwalOperasi.objects.get(pk=jd.pk).status == 'BATAL',
                f'setelah batalkan jadwal: tiket darah={darah.status}/{darah.jawaban!r}; tiket konsul={konsul.status}; jadwal={JadwalOperasi.objects.get(pk=jd.pk).status}')
    uji('t7 Batalkan jadwal yang punya tiket DITOLAK: tiket tetap DITOLAK beserta jawabannya', None, t7)

    def t8():
        pd = pg('perawat')
        r = buka(pd, f'{url_daftar}?tanggal={tgl_ibs.isoformat()}')
        baris = pd.evaluate("() => Array.from(document.querySelectorAll('[data-ibs-daftar] tr[data-jadwal]')).map(r => Number(r.dataset.jadwal))")
        d.screenshot(pd, keluaran, 't8_daftar_ibs')
        n_form = pd.locator('form[data-ibs-filter]').count()
        harapan = sorted(J[k].pk for k in ('J1', 'J3', 'J4', 'J5', 'J7'))  # J2 dan J6 dibatalkan
        buka(pd, f'{url_daftar}?tanggal={tgl_ibs.isoformat()}&ruang=OK-2')
        baris_ok2 = pd.evaluate("() => Array.from(document.querySelectorAll('[data-ibs-daftar] tr[data-jadwal]')).map(r => Number(r.dataset.jadwal))")
        buka(pd, f'{url_daftar}?tanggal={(tgl_ibs + timedelta(days=30)).isoformat()}')
        n_kosong = pd.locator('[data-ibs-kosong]').count()
        # Tiket kosong pada petugas darah setelah semua tiket darah final atau batal tidak berlaku; cukup layar daftar.
        return (r.status == 200 and sorted(baris) == harapan and n_form == 1 and baris_ok2 == [J['J4'].pk]
                and n_kosong == 1,
                f'tanggal {tgl_ibs}: jadwal tampil={sorted(baris)} (harapan TERJADWAL saja={harapan}); filter ruang OK-2={baris_ok2} '
                f'(harapan [{J["J4"].pk}]); tanggal tanpa jadwal: [data-ibs-kosong]={n_kosong}')
    uji('t8 Halaman ibs_daftar: hanya jadwal TERJADWAL pada tanggal itu, filter ruang, keadaan kosong', pg('perawat'), t8)

    def t9():
        # Keadaan kosong tiket: petugas UTD setelah semua tiket darah menjadi final/batal atau tidak terbuka/tidak final 7 hari.
        for kunci in J:
            dr = tiket(kunci, 'DARAH')
            if dr.status in ('MENUNGGU', 'DIPROSES'):
                PermintaanDarah.objects.filter(pk=dr.pk).update(status='BATAL')
            elif dr.status in ('SELESAI', 'DITOLAK'):
                from django.utils import timezone
                PermintaanDarah.objects.filter(pk=dr.pk).update(diproses_at=timezone.now() - timedelta(days=8))
        buka(pu, url_tiket)
        n_kosong = pu.locator('section[data-tiket-jenis="DARAH"] [data-tiket-kosong]').count()
        n_baris = pu.locator('section[data-tiket-jenis="DARAH"] tr[data-tiket]').count()
        d.screenshot(pu, keluaran, 't9_tiket_kosong')
        return (n_kosong == 1 and n_baris == 0,
                f'tiket darah terbuka dibatalkan dan yang final diundur 8 hari lewat ORM; [data-tiket-kosong]={n_kosong}; baris tiket={n_baris}')
    uji('t9 Keadaan kosong ibs_tiket menampilkan [data-tiket-kosong]', pu, t9)

    # ============================================================ u2. geser horizontal
    def u2():
        su = pg('super')
        daftar = (('pengingat H-1', 'super', f'{url_pengingat}?tanggal={besok.isoformat()}'),
                  ('tiket IBS', 'super', url_tiket),
                  ('daftar IBS', 'super', f'{url_daftar}?tanggal={tgl_ibs.isoformat()}'),
                  *((f'Langkah {kategori}', 'dpjp', u_poli(vk1, 9, kategori))
                    for kategori in ('tindak-lanjut', 'asuhan', 'terapi', 'edukasi', 'kontrol', 'operasi')))
        hasil, geser = [], []
        for nama, peran, url in daftar:
            page = pg(peran)
            for lebar in LEBAR:
                page.set_viewport_size({'width': lebar, 'height': 900})
                buka(page, url)
                ukuran = page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                if lebar == 375:
                    d.screenshot(page, keluaran, f'u2_{nama.split()[0].lower()}_{nama.split()[1].lower().strip("()")}_375')
                hasil.append(f'{nama}@{lebar}={ukuran[0]}/{ukuran[1]}')
                if ukuran[0] > ukuran[1] + 1:
                    geser.append(f'{nama}@{lebar}')
            page.set_viewport_size({'width': 1280, 'height': 900})
        del su
        return not geser, f'geser horizontal pada: {geser or "tidak ada"}; scrollWidth/clientWidth: ' + '; '.join(hasil)
    uji('u2 Tanpa geser horizontal di 375, 768, 1280 px: pengingat H-1, tiket IBS, daftar IBS, Langkah 9', pg('super'), u2)

    # ============================================================ u1. galat JavaScript
    semua = []
    diharapkan = 0
    for peran, kol in pengumpul:
        for g in kol.galat:
            # o4 sengaja memicu HTTP 400 dari server; Chromium mencatatnya sebagai console.error sumber daya.
            if 'status of 400 (Bad Request)' in g and 'asesmen-poli' in g:
                diharapkan += 1
                continue
            semua.append(f'[{peran}] {g}')
    laporan.tambah_catatan(f'Console.error HTTP 400 yang diharapkan dari butir o4 (diabaikan): {diharapkan}')
    laporan.butir('u1 Galat konsol/pageerror di semua halaman yang dibuka', not semua,
                  f'{len(semua)} galat; halaman: {sorted(halaman)}; ' + ('; '.join(semua[:10]) or '0 galat'))
    laporan.tambah_catatan(f'Jumlah galat JavaScript: {len(semua)}')

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban penutup Fase 7 Poli Bedah', isi))
