"""Uji peramban akhir Poli Bedah v2.3 (Task 9.2): Langkah 1 sampai 10 Bedah dan regresi Poli Jantung.

Berjalan di runner GitHub Actions dengan SQLite baru (``uji-peramban.yml``). Semua data dummy dibuat
lewat ORM dan perintah manajemen; tarif dummy hanya ada di berkas xlsx buatan skrip. Sandi acak dari
``sandi_acak()`` lewat env lalu di-pop, tidak pernah dicetak. Setiap butir dibungkus supaya kegagalan
satu butir tidak menghentikan butir lain; butir yang gagal karena produk dilaporkan GAGAL beserta
bukti, produk tidak diubah.

Kelompok butir: s (seed), l (login), a (alur Bedah Langkah 1-10), i (IndexedDB, Review Focus 3),
j (regresi Jantung), u (umum: galat JavaScript/5xx dan lebar 375 px).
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
from datetime import time as jam_waktu
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

BEDAH = 'RAJAL_BEDAH'
JANTUNG = 'RAJAL_JANTUNG'
DOKTER = 'dr. Uji Bedah, Sp.B'
NAMA_BEDAH = 'Pasien Uji Sembilan Bedah'
NAMA_DRAF = 'Pasien Uji Sembilan Draf'
NAMA_JANTUNG = 'Pasien Uji Sembilan Jantung'
NAMA_JANTUNG_2 = 'Pasien Uji Sembilan Resep'
PES_UJI = ('Risiko malnutrisi uji', 'nyeri pasca operasi uji', 'asupan kurang dari 50 persen uji')
LABEL_ESTIMASI = 'Estimasi, bukan hasil grouper E-Klaim'
RUJUKAN_BELUM = 'Nilai rujukan belum ditetapkan lab'
KODE_PAKET = 'UJI-CBG-F9'
DESKRIPSI_PAKET = 'Paket dummy uji Fase 9'
TARIF_PAKET = Decimal('5000000')

FORM = '#poli-step-form'
#: Langkah 9 Bedah menampilkan satu kategori rencana asuhan; lebar layar diperiksa di semuanya.
KATEGORI = ('tindak-lanjut', 'asuhan', 'terapi', 'edukasi', 'kontrol', 'operasi')

TTV_AKHIR = {'ttv_pulang_sistole': 122, 'ttv_pulang_diastole': 78, 'ttv_pulang_nadi': 76,
             'ttv_pulang_rr': 18, 'ttv_pulang_suhu': 36.5, 'ttv_pulang_spo2': 99}
LANGKAH10_BEDAH = {
    'kondisi_akhir_bedah': 'STABIL_MEMBAIK', 'respons_tindakan_bedah': 'CUKUP_BAIK_DIJADWALKAN',
    'stabil_disposisi_bedah': 'YA', **TTV_AKHIR, 'disposisi_bedah': 'BOOKING_OPERASI',
    'insiden_mutu_bedah': 'KNC', 'insiden_kronologi_bedah': 'Label spesimen tertukar (data uji).',
    'insiden_tindak_lanjut_bedah': 'Label diganti dan petugas diingatkan (data uji).',
}
LANGKAH10_JANTUNG = {
    'kondisi_akhir_rajal': 'STABIL_MEMBAIK', 'respons_terapi': 'BAIK',
    'evaluasi_respon_terapi': 'Nyeri turun, hemodinamik stabil (data uji).',
    'ttv_pulang_sistole': 122, 'ttv_pulang_diastole': 78, 'ttv_pulang_nadi': 84,
    'disposisi': 'PULANG', 'insiden_keselamatan': 'TIDAK_ADA',
}

JS_DUMP_SEMUA = """async () => {
  const teks = (v, dalam) => {
    if (dalam > 8) return '[dalam]';
    if (v instanceof ArrayBuffer) return 'AB:' + Array.from(new Uint8Array(v)).map(c => String.fromCharCode(c)).join('');
    if (ArrayBuffer.isView(v)) return 'TA:' + Array.from(new Uint8Array(v.buffer, v.byteOffset, v.byteLength)).map(c => String.fromCharCode(c)).join('');
    if (Array.isArray(v)) {
      if (v.length && v.every(x => typeof x === 'number' && x >= 0 && x < 256)) return 'ARR:' + v.map(c => String.fromCharCode(c)).join('');
      return v.map(x => teks(x, dalam + 1));
    }
    if (v && typeof v === 'object') { const o = {}; Object.keys(v).forEach(k => { o[k] = teks(v[k], dalam + 1); }); return o; }
    return v;
  };
  const daftar = (indexedDB.databases ? await indexedDB.databases() : []);
  const hasil = {databases: daftar.map(x => [x.name, x.version]), isi: {}};
  for (const info of daftar) {
    const db = await new Promise((ok, no) => { const r = indexedDB.open(info.name); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
    hasil.isi[info.name] = {};
    for (const nama of Array.from(db.objectStoreNames)) {
      hasil.isi[info.name][nama] = await new Promise((ok, no) => {
        const tx = db.transaction(nama, 'readonly'); const st = tx.objectStore(nama);
        const kunci = st.getAllKeys(); const nilai = st.getAll();
        tx.oncomplete = () => ok(kunci.result.map((k, i) => ({key: String(k), nilai: teks(nilai.result[i], 0)})));
        tx.onerror = () => no(tx.error);
      });
    }
    db.close();
  }
  return hasil;
}"""

JS_KUNCI_REK = """async (kunci) => {
  const db = await new Promise((ok, no) => { const r = indexedDB.open('poli-draf', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('draf'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  const n = await new Promise(ok => { const q = db.transaction('draf').objectStore('draf').count(kunci); q.onsuccess = () => ok(q.result); });
  db.close(); return n;
}"""

JS_KOSONGKAN = """async () => {
  const db = await new Promise((ok, no) => { const r = indexedDB.open('poli-draf', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('draf'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  await new Promise((ok, no) => { const tx = db.transaction('draf', 'readwrite');
    tx.objectStore('draf').clear(); tx.oncomplete = ok; tx.onerror = () => no(tx.error); });
  db.close();
}"""


def rapat(isi):
    return re.sub(r'\s+', ' ', isi or '').strip()


def potong(teks, n=300):
    teks = rapat(teks)
    return teks if len(teks) <= n else teks[:n] + '...'


def angka(teks):
    digit = re.sub(r'[^0-9]', '', teks or '')
    return int(digit) if digit else None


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


def tulis_xlsx(folder):
    """Berkas xlsx tarif dummy (lembar Paket dan Aturan) untuk ``impor_paket_cbg``."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = 'Paket'
    ws.append(['kode', 'deskripsi', 'tarif', 'kelas', 'regional', 'versi_tarif', 'berlaku_dari', 'berlaku_sampai'])
    ws.append([KODE_PAKET, DESKRIPSI_PAKET, str(TARIF_PAKET), '', '', 'UJI-F9', date(2020, 1, 1), None])
    ws2 = wb.create_sheet('Aturan')
    ws2.append(['icd10_awalan', 'icd9_awalan', 'paket_kode', 'kelas', 'regional', 'versi_tarif', 'prioritas'])
    ws2.append(['K35', '4701', KODE_PAKET, '', '', 'UJI-F9', 10])
    path = os.path.join(folder, 'tarif_dummy_f9.xlsx')
    wb.save(path)
    return path


# --------------------------------------------------------------------------- data
def siapkan_data(laporan):
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from klinis.models import (ItemPenunjang, KategoriPenunjang, MasterIcd9, NilaiRujukan, Pemetaan3S,
                               SdkiDiagnosis, SikiIntervensi, SlkiLuaran, TarifPenunjang)
    from pasien.models import (BillingItem, DiagnosisKunjungan, IgdAssessmentWorkflow, JadwalDokterPoli,
                               KunjunganPasien, Pasien, PenugasanDpjpEpisode, PharmacyServiceGrant)
    from pasien.services.igd_assessment_workflow import save_step
    from pasien.tindakan_models import TindakanBedahPoli, TindakanPoliMaster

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
    unit('BANK-DARAH-BDRS', 'Bank Darah', unit_lab, level=4)
    induk_lab = unit('INST-LAB', 'Instalasi Laboratorium')
    sub_lab = unit('HEMA', 'Hematologi', induk_lab)
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')

    def akun(username, profesi, unit_kerja, role='STAF_NAKES'):
        u = User.objects.create_user(username, password=sandi)
        UserProfile.objects.update_or_create(
            user=u, defaults={'role': role, 'profesi': profesi, 'unit_kerja': unit_kerja,
                              'full_name': f'Akun Uji {username}'})
        return u

    admin = User.objects.create_superuser('uji.super', password=sandi)
    perawat = akun('uji.perawat.bedah', 'PERAWAT', unit_b)
    gizi = akun('uji.gizi.bedah', 'NUTRISIONIS', unit_b)
    apoteker = akun('uji.apoteker.bedah', 'APOTEKER', unit_b)
    PharmacyServiceGrant.objects.get_or_create(user=apoteker, unit=unit_b)
    sp_an = akun('uji.sp.anestesi', 'DOKTER_SPESIALIS', unit_ksm)
    analis = akun('uji.analis.lab', 'ANALIS_LAB', unit_lab)
    peninjau = akun('uji.peninjau.bedah', 'DOKTER_SPESIALIS', unit_b)
    kepala_lab = akun('uji.kepala.lab', '', sub_lab, role='KEPALA_UNIT')
    dpjp_j = akun('uji.dpjp.jantung', 'DOKTER_SPESIALIS', unit_j)
    perawat_j = akun('uji.perawat.jantung', 'PERAWAT', unit_j)

    # ---- seed lokal (dibungkus: satu seed gagal tidak menghentikan skrip, hasilnya jadi butir s1)
    hasil_seed = []

    def seed(nama, *args, **kw):
        keluar = io.StringIO()
        try:
            call_command(nama, *args, stdout=keluar, stderr=keluar, **kw)
            hasil_seed.append((nama, True, potong(keluar.getvalue(), 120)))
        except Exception as exc:  # noqa: BLE001
            hasil_seed.append((nama, False, f'{type(exc).__name__}: {str(exc)[:160]}'))
    seed('seed_indikator_unit_bedah')
    seed('seed_master_idnt')
    seed('seed_master_drp')
    seed('seed_draf_spo_poli_bedah')
    seed('seed_tautan_regulasi_eksternal', '--tanpa-jaringan')
    seed('seed_katalog_klinis')
    seed('seed_poli_bedah_penunjang', reviewer=peninjau.username, verbosity=0)
    seed('seed_poli_jantung_penunjang', reviewer=peninjau.username, verbosity=0)
    seed('seed_icd9_poli_bedah')
    seed('seed_tindakan_poli_bedah')
    if not Pemetaan3S.objects.exists():
        sd = SdkiDiagnosis.objects.get_or_create(kode='D.0077', defaults={'nama': 'Nyeri Akut'})[0]
        sl = SlkiLuaran.objects.get_or_create(kode='L.08066', defaults={'nama': 'Tingkat Nyeri'})[0]
        si = SikiIntervensi.objects.get_or_create(kode='I.08238', defaults={'nama': 'Manajemen Nyeri'})[0]
        Pemetaan3S.objects.create(sdki=sd, slki=sl, siki=si, prioritas=1)
        laporan.tambah_catatan('Pemetaan3S dibuat manual oleh skrip karena seed_katalog_klinis tidak menghasilkan.')
    pemetaan = Pemetaan3S.objects.select_related('sdki', 'slki', 'siki').order_by('prioritas', 'pk').first()

    # ---- penunjang: consent, nilai rujukan sah
    kemarin = timezone.localdate() - timedelta(days=1)
    item_risiko = ItemPenunjang.objects.filter(kode='bedah-hbsag').first()
    if item_risiko is not None:
        ItemPenunjang.objects.filter(pk=item_risiko.pk).update(butuh_consent=True)
        item_risiko.refresh_from_db()
        for penjamin in ('UMUM', 'BPJS'):
            try:
                TarifPenunjang.objects.create(item=item_risiko, penjamin=penjamin, nominal=50000, valid_from=kemarin)
            except Exception:  # noqa: BLE001
                pass
    k1 = KategoriPenunjang.objects.create(kode='uji9-k1', nama='K1', level=1)
    k2 = KategoriPenunjang.objects.create(kode='uji9-k2', nama='K2', level=2, parent=k1)
    k3 = KategoriPenunjang.objects.create(kode='uji9-k3', nama='K3', level=3, parent=k2)
    item_k = ItemPenunjang.objects.create(kode='LAB-KALIUM', nama='Kalium', group=k3, jenis_order='LAB',
                                          source_version='UJI-CI')
    item_na = ItemPenunjang.objects.create(kode='LAB-NATRIUM', nama='Natrium', group=k3, jenis_order='LAB',
                                           source_version='UJI-CI')
    # Hanya Kalium punya rujukan sah; Natrium sengaja tanpa rujukan (tidak boleh diberi H/L).
    NilaiRujukan.objects.create(item=item_k, parameter='K', satuan='mmol/L', jenis_kelamin='SEMUA',
                                usia_min_hari=0, batas_bawah=Decimal('3.5'), batas_atas=Decimal('5.0'),
                                disahkan_oleh=kepala_lab, disahkan_at=timezone.now(), sumber='Rujukan RS uji')

    hari = timezone.localdate()
    nomor = [0]

    def kunjungan(no_rm, nama, unit_kerja, poli, dokter, penjamin='UMUM', dpjp_nama=''):
        nomor[0] += 1
        pasien = Pasien.objects.create(no_rm=no_rm, nama_lengkap=nama, tanggal_lahir='1980-02-02',
                                       jenis_kelamin='L')
        v = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan=f'UJI9-{nomor[0]:03d}', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=unit_kerja, poliklinik=poli, penjamin=penjamin,
            dpjp=dpjp_nama)
        PenugasanDpjpEpisode.objects.create(
            visit=v, doctor=dokter, unit=unit_kerja, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timedelta(days=30), is_active=True, source_version='UJI-CI-F9',
            assigned_by=admin)
        return v

    def simpan(v, langkah, payload, user, line=BEDAH):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v).first()
        return save_step(v.pk, user, langkah, payload, wf.version if wf else 0, service_line=line)

    def isi_asesmen(v, sampai=8, klasifikasi='OPERASI_ELEKTIF'):
        simpan(v, 2, {'alur_awal_bedah': 'LANJUT_POLI'}, perawat)
        simpan(v, 3, {'anamnesis_rps': 'Nyeri perut kanan bawah (data uji).', 'alergi_status_bedah': 'TIDAK_ADA'}, perawat)
        simpan(v, 4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 80, 'ttv_rr': 18,
                      'ttv_suhu': 36.6, 'ttv_spo2': 98}, perawat)
        simpan(v, 5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'}, perawat)
        simpan(v, 6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, perawat)
        simpan(v, 7, {'penunjang_catatan': 'USG abdomen (data uji).'}, perawat)
        if sampai >= 8:
            langkah8 = {'diagnosa_utama': 'Hernia inguinalis uji', 'lateralitas_diagnosis': 'KANAN',
                        'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA', 'klasifikasi_urgensi_bedah': klasifikasi}
            if klasifikasi in ('OPERASI_ELEKTIF', 'OPERASI_CITO'):
                langkah8['indikasi_klasifikasi'] = 'Indikasi klinis uji.'
            simpan(v, 8, langkah8, dpjp)

    # Jadwal dokter agar booking kontrol Langkah 9 berstatus BOOKED (nama = kolom dpjp kunjungan).
    JadwalDokterPoli.objects.create(
        nama_dokter=DOKTER, poliklinik='POLI_BEDAH', hari_praktik='Setiap hari', jam_mulai=jam_waktu(8, 0),
        jam_selesai=jam_waktu(12, 0), kuota_maksimal=5, durasi_per_pasien_menit=15)

    # vb: kunjungan Bedah BPJS utama (alur Langkah 1-10).
    vb = kunjungan('UJI9-BEDAH', NAMA_BEDAH, unit_b, 'POLI_BEDAH', dpjp, penjamin='BPJS', dpjp_nama=DOKTER)
    isi_asesmen(vb)
    DiagnosisKunjungan.objects.create(kunjungan=vb, kode='K35.8', nama='Apendisitis akut uji', mode='MANUAL',
                                      ranah='MEDIS', is_primary=True, active=True)
    master = TindakanPoliMaster.objects.get_or_create(
        kode='tindakan-uji-f9', defaults={'nama': 'Tindakan uji Fase 9', 'perawat_peran': 'ASISTENSI'})[0]
    icd9 = MasterIcd9.objects.get_or_create(kode='47.01', defaults={'nama': 'Prosedur dummy uji'})[0]
    tindakan = TindakanBedahPoli.objects.create(
        kunjungan=vb, permintaan_id=uuid.uuid4(), master=master, icd9=icd9, pelaksana='DPJP', dicatat_oleh=dpjp)
    for nama, kuantitas, harga in (('Tindakan uji satu', Decimal('2'), Decimal('750000')),
                                   ('Jasa uji dua', Decimal('1'), Decimal('400000'))):
        BillingItem.objects.create(kunjungan=vb, kategori='TINDAKAN', nama_item=nama, kuantitas=kuantitas,
                                   harga_satuan=harga, is_void=False)

    # vd: kunjungan khusus uji draf IndexedDB (Langkah 9 dibiarkan terbuka).
    vd = kunjungan('UJI9-DRAF', NAMA_DRAF, unit_b, 'POLI_BEDAH', dpjp, dpjp_nama=DOKTER)
    isi_asesmen(vd, klasifikasi='KONSERVATIF')

    # Jantung: vj untuk Langkah 1-10 sampai final, vj2 untuk draf resep ber-High Alert.
    vj = kunjungan('UJI9-JTG-1', NAMA_JANTUNG, unit_j, 'POLI-JANTUNG', dpjp_j, dpjp_nama='dr. Jantung Uji, Sp.JP')
    vj2 = kunjungan('UJI9-JTG-2', NAMA_JANTUNG_2, unit_j, 'POLI-JANTUNG', dpjp_j, dpjp_nama='dr. Jantung Uji, Sp.JP')
    from pasien.models import ResepDetail, ResepElektronik
    resep = ResepElektronik.objects.create(no_resep='RX-UJI9-JTG', kunjungan=vj2, dokter_peresep=dpjp_j,
                                           status='DRAFT', jenis_resep='RAWAT_JALAN')
    ResepDetail.objects.create(resep=resep, nama_obat='OBATJANTUNGUJI9', dosis='1', aturan_pakai='3x1',
                               product_snapshot={'flags': ['HIGH_ALERT', 'LASA'], 'unit': 'tablet'})

    return {
        'sandi': sandi, 'unit_b': unit_b, 'unit_lab': unit_lab, 'hari': hari, 'seed': hasil_seed,
        'vb': vb, 'vd': vd, 'vj': vj, 'vj2': vj2, 'tindakan': tindakan, 'pemetaan': pemetaan,
        'item_k': item_k, 'item_na': item_na, 'item_risiko': item_risiko, 'simpan': simpan,
        'orm': {'dpjp': dpjp, 'perawat': perawat, 'gizi': gizi, 'apoteker': apoteker, 'sp_an': sp_an,
                'analis': analis, 'dpjp_j': dpjp_j, 'perawat_j': perawat_j, 'admin': admin},
    }


# --------------------------------------------------------------------------- skenario
def isi(keluaran, laporan, base, browser):
    from django.urls import reverse
    from django.utils import timezone

    keluaran = Path(keluaran)
    uji = Uji(laporan, keluaran)
    data = siapkan_data(laporan)
    sandi = data['sandi']
    U = data['orm']
    simpan = data['simpan']
    vb, vd, vj, vj2 = data['vb'], data['vd'], data['vj'], data['vj2']
    hari = data['hari']
    pem = data['pemetaan']
    tindakan = data['tindakan']

    from klinis.models import MasterDrp
    from pasien.ibs_models import AsesmenPraBedah, JadwalOperasi, KonsulPraAnestesi
    from pasien.models import (BillingItem, BookingKontrol, ConsentPenunjang, DischargeRecord,
                               IgdAssessmentWorkflow, OrderPenunjang)

    pengumpul = []
    galat_5xx = []
    halaman = set()
    konteks = {}
    n_login = [0]
    fase = {'offline': []}  # indeks galat konsol yang muncul saat sengaja offline

    def lacak(peran, page):
        pengumpul.append((peran, d.PengumpulGalat(page)))
        page.on('response', lambda r, p=peran: galat_5xx.append(f'[{p}] {r.status} {r.url}')
                if r.status >= 500 else None)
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
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900})
        ctx.set_default_timeout(15000)
        page = ctx.new_page()
        lacak(peran, page)
        page.on('dialog', lambda dlg: dlg.accept())
        konteks[peran] = (ctx, page)
        masuk_ulang(page, username)

    gagal_login = {}
    for peran, user in (('dpjp', 'uji.dpjp.bedah'), ('perawat', 'uji.perawat.bedah'), ('gizi', 'uji.gizi.bedah'),
                        ('apoteker', 'uji.apoteker.bedah'), ('sp_an', 'uji.sp.anestesi'),
                        ('dpjp_j', 'uji.dpjp.jantung')):
        try:
            masuk(peran, user)
        except Exception as exc:  # noqa: BLE001
            gagal_login[peran] = f'{type(exc).__name__}: {exc}'
    laporan.butir('l1 Login enam akun uji (DPJP Bedah, perawat, gizi, apoteker, Sp.An KSM Anestesi, DPJP Jantung)',
                  not gagal_login, 'berhasil: ' + ', '.join(k for k in konteks if k not in gagal_login)
                  + ('; gagal: ' + json.dumps(gagal_login) if gagal_login else ''))
    ada_seed_gagal = [s for s in data['seed'] if not s[1]]
    laporan.butir('s1 Seed lokal dijalankan (indikator unit Bedah, IDNT, DRP, draf SPO, tautan regulasi, katalog klinis, penunjang)',
                  not [s for s in ada_seed_gagal if s[0] in (
                      'seed_indikator_unit_bedah', 'seed_master_idnt', 'seed_master_drp', 'seed_draf_spo_poli_bedah',
                      'seed_tautan_regulasi_eksternal', 'seed_poli_bedah_penunjang')],
                  '; '.join(f'{n}: {"ok" if ok else "GAGAL"} ({c})' for n, ok, c in data['seed']))

    def pg(peran):
        return konteks[peran][1] if peran in konteks else None

    def ctx_(peran):
        return konteks[peran][0]

    def csrf(peran):
        for c in ctx_(peran).cookies():
            if c['name'] == 'csrftoken':
                return c['value']
        return ''

    def u_poli(visit, step, kategori=None):
        url = f"{reverse('pasien:poli_workflow', args=[visit.pk])}?step={step}"
        return f'{url}&kategori={kategori}' if kategori else url

    def buka(peran, visit, step, tunggu=True, kategori=None):
        url = u_poli(visit, step, kategori)
        halaman.add(url)
        resp = pg(peran).goto(base + url)
        if tunggu:
            pg(peran).wait_for_load_state('networkidle')
        return resp

    def simpan_langkah(page):
        page.click(FORM + ' button[type="submit"]')
        page.wait_for_function(
            "() => { const s = document.querySelector('#poli-step-form [data-poli-status]');"
            " return s && /Tersimpan|ditolak|Gagal|Konflik|:/.test(s.textContent); }")
        return rapat(page.inner_text(FORM + ' [data-poli-status]'))

    def ketik(page, selektor, nilai):
        kotak = page.locator(selektor)
        kotak.click()
        kotak.fill('')
        kotak.press_sequentially(nilai, delay=25)

    def buka_asuhan(peran, profesi):
        """Catatan asuhan diisi di Langkah 8 Lapis 2, pada tab profesinya."""
        r = buka(peran, vb, 8)
        page = pg(peran)
        if not page.locator('[data-l8-lapis="2"]').is_visible():
            page.click('[data-poli-layer-mode="L12"]')
        page.click(f'[data-l8-tab="{profesi}"]')
        return r, page, page.locator(f'[data-l8-form="{profesi}"]')

    def simpan_asuhan(page, form, profesi):
        form.locator('[data-l8-simpan]').click()
        page.wait_for_function(
            """p => { const s = document.querySelector(`[data-l8-form="${p}"] [data-l8-status]`);
                return s && s.textContent.trim() && !s.textContent.includes('Menyimpan'); }""", arg=profesi)
        status = rapat(form.locator('[data-l8-status]').inner_text())
        page.wait_for_load_state('networkidle')
        return status

    def kartu_asuhan(page, profesi):
        """Teks kartu catatan satu profesi seperti terbaca di layar."""
        if not page.locator('[data-l8-lapis="2"]').is_visible():
            page.click('[data-poli-layer-mode="L12"]')
        page.click(f'[data-l8-tab="{profesi}"]')
        return rapat(' '.join(page.locator(f'[data-l8-daftar="{profesi}"] [data-l8-butir]').all_inner_texts()))

    def wf(v):
        return IgdAssessmentWorkflow.objects.get(kunjungan=v)

    def post_json(peran, visit, operasi, fields):
        isi_json = {'operation': operasi, 'version': wf(visit).version, 'request_id': str(uuid.uuid4()),
                    'fields': fields}
        return ctx_(peran).request.post(
            base + reverse('pasien:poli_workflow_action', args=[visit.pk]), data=json.dumps(isi_json),
            headers={'Content-Type': 'application/json', 'X-CSRFToken': csrf(peran), 'Referer': base + '/'})

    def total_rs():
        return sum((b.kuantitas * b.harga_satuan for b in BillingItem.objects.filter(kunjungan=vb, is_void=False)),
                   Decimal('0'))

    pd_ = pg('dpjp')

    # ============================================================ a1 hasil lab dengan rujukan sah
    def a1():
        from pasien.services.penunjang_results import record_result
        nilai_k = ('5.8', '3.0')
        for nilai in nilai_k:
            o = OrderPenunjang.objects.create(
                kunjungan=vb, jenis='LAB', nama_pemeriksaan='Kalium', catalogue_item=data['item_k'],
                status='DIPROSES', destination=data['unit_lab'], prioritas='RUTIN', ordered_by=U['dpjp'],
                dokter_pengirim='dr uji')
            record_result(o.pk, U['analis'], {'status': 'SELESAI', 'hasil_pemeriksaan': f'Kalium {nilai}',
                                              'interpretasi': 'Uji',
                                              'parameter_list': [{'parameter': 'K', 'nilai': nilai, 'satuan': 'mmol/L'}]})
            time.sleep(0.05)
        o = OrderPenunjang.objects.create(
            kunjungan=vb, jenis='LAB', nama_pemeriksaan='Natrium', catalogue_item=data['item_na'],
            status='DIPROSES', destination=data['unit_lab'], prioritas='RUTIN', ordered_by=U['dpjp'],
            dokter_pengirim='dr uji')
        record_result(o.pk, U['analis'], {'status': 'SELESAI', 'hasil_pemeriksaan': 'Natrium 140',
                                          'interpretasi': 'Uji',
                                          'parameter_list': [{'parameter': 'Na', 'nilai': '140', 'satuan': 'mmol/L'}]})
        r = buka('dpjp', vb, 7)
        baris = pd_.eval_on_selector_all(
            '.pj-hasil li',
            """els => els.map(li => ({rujukan: li.getAttribute('data-rujukan'), bendera: li.getAttribute('data-bendera'),
                teks: li.innerText.replace(/\\s+/g, ' ').trim(),
                badge: Array.from(li.querySelectorAll('.pj-badge')).map(b => b.textContent.trim())}))""")
        d.screenshot(pd_, keluaran, 'a1_hasil_lab')
        tinggi = next((b for b in baris if re.search(r'(?<![a-z])k\s*:\s*5[.,]8', b['teks'], re.I)), None)
        rendah = next((b for b in baris if re.search(r'(?<![a-z])k\s*:\s*3[.,]0', b['teks'], re.I)), None)
        natrium = next((b for b in baris if re.search(r'(?<![a-z])na\s*:', b['teks'], re.I)), None)
        ok = (r.status == 200 and tinggi and rendah and natrium
              and tinggi['bendera'] == 'H' and 'H' in tinggi['badge']
              and rendah['bendera'] == 'L' and 'L' in rendah['badge']
              and natrium['bendera'] == '' and natrium['rujukan'] == RUJUKAN_BELUM and not natrium['badge'])
        return ok, (f'HTTP {r.status}; K 5,8={tinggi}; K 3,0={rendah}; Na 140 (tanpa rujukan sah)={natrium}; '
                    f'semua baris: {[(b["teks"], b["rujukan"], b["bendera"], b["badge"]) for b in baris]}')
    uji('a1 Hasil lab Langkah 7: rujukan sah memunculkan H dan L; item tanpa rujukan sah tanpa H/L dan bertulis belum ditetapkan',
        pd_, a1)

    # ============================================================ a2 consent penunjang
    item_risiko = data['item_risiko']

    def a2():
        from pasien.services.penunjang_results import record_result
        if item_risiko is None:
            return False, 'ItemPenunjang bedah-hbsag tidak ada (seed_poli_bedah_penunjang tidak menghasilkan)'
        n_tagihan = BillingItem.objects.filter(kunjungan=vb).count()
        r = post_json('dpjp', vb, 'order_batch', {'items': [{
            'item_id': item_risiko.pk, 'prioritas': 'RUTIN', 'indication': 'Pra-operasi (uji)',
            'preparation': {'specimen': 'darah'}}]})
        order = OrderPenunjang.objects.filter(catalogue_item=item_risiko).order_by('-pk').first()
        awal = (order.status, order.billing_item_id) if order else None
        pesan = ''
        try:
            record_result(order.pk, U['analis'], {'status': 'SELESAI', 'hasil_pemeriksaan': 'Negatif',
                                                  'interpretasi': 'Normal'})
        except Exception as exc:  # noqa: BLE001
            pesan = f'{type(exc).__name__}: {exc}'
        order.refresh_from_db()
        tertahan = order.status == 'DRAFT' and order.hasil_pemeriksaan == '' and 'Consent' in pesan
        buka('dpjp', vb, 7)
        menunggu = 'Menunggu consent' in pd_.locator('table.pj-penunjang__table').inner_text()
        pd_.fill(f'#cs-pemberi-{order.pk}', 'Wali Uji Sembilan')
        pd_.fill(f'#cs-hubungan-{order.pk}', 'Suami')
        pd_.fill(f'#cs-saksi-{order.pk}', 'Saksi Uji')
        pd_.check(f'[data-poli-consent][action$="/{order.pk}/consent/"] input[value="setuju"]')
        pd_.click(f'[data-poli-consent][action$="/{order.pk}/consent/"] button[type="submit"]')
        pd_.wait_for_load_state('networkidle')
        order.refresh_from_db()
        consent = ConsentPenunjang.objects.filter(order=order).first()
        d.screenshot(pd_, keluaran, 'a2_consent')
        ok = (r.status == 200 and awal == ('DRAFT', None) and tertahan and menunggu
              and order.status == 'DIPROSES' and consent is not None
              and BillingItem.objects.filter(kunjungan=vb).count() == n_tagihan + 1)
        return ok, (f'order_batch HTTP {r.status}; awal={awal}; hasil sebelum consent ditolak={tertahan} ({pesan!r}); '
                    f'"Menunggu consent" di panel={menunggu}; sesudah consent: status={order.status}, consent={bool(consent)}, '
                    f'tagihan {n_tagihan} -> {BillingItem.objects.filter(kunjungan=vb).count()}')
    uji('a2 Consent penunjang: order butuh_consent tertahan (DRAFT, hasil ditolak) sampai consent dicatat DPJP', pd_, a2)

    # ============================================================ a3 jadwal operasi dan surat SPO-BED
    def a3():
        r = buka('dpjp', vb, 9, kategori='operasi')
        n_form = pd_.locator('[data-poli-ibs-form]').count()
        jalur = 'formulir Langkah 9'
        if n_form:
            pd_.fill('#ibs-tindakan', 'Herniorafi uji sembilan')
            pd_.select_option('#ibs-sisi', 'KANAN')
            pd_.fill('#ibs-tanggal', (hari + timedelta(days=10)).isoformat())
            pd_.fill('#ibs-jam', '09:00')
            pd_.fill('#ibs-durasi', '60')
            pd_.select_option('#ibs-jenis-ok', 'BERSIH')
            pd_.fill('#ibs-ruang', 'OK-1')
            pd_.select_option('#ibs-anestesi', 'GA')
            pd_.select_option('#ibs-darah', 'TIDAK_ADA')
            pd_.click('[data-poli-ibs-form] button[type="submit"]')
            pd_.wait_for_load_state('networkidle')
        jadwal = JadwalOperasi.objects.filter(kunjungan=vb).exclude(status='BATAL').first()
        if jadwal is None:
            jalur = 'layanan ibs.buat_jadwal (formulir tidak menghasilkan jadwal)'
            from pasien.services import ibs
            ibs.buat_jadwal(vb, U['dpjp'], {
                'jenis_ok': 'BERSIH', 'anestesi': 'GA', 'kebutuhan_darah': 'TIDAK_ADA',
                'tindakan_nama': 'Herniorafi uji sembilan', 'durasi_menit': 60, 'sisi': 'KANAN',
                'tanggal_operasi': hari + timedelta(days=10), 'jam_mulai': jam_waktu(9, 0), 'ruang_ok': 'OK-1'})
            jadwal = JadwalOperasi.objects.filter(kunjungan=vb).exclude(status='BATAL').first()
            n_form = -1
        rs = ctx_('dpjp').request.get(base + reverse('pasien:ibs_surat_pengantar', args=[vb.pk]))
        buka('dpjp', vb, 9, kategori='operasi')
        ringkas = pd_.locator('[data-poli-ibs-ringkas]').count()
        halaman_surat = pg('dpjp').context.new_page()
        lacak('dpjp-surat', halaman_surat)
        halaman_surat.goto(base + reverse('pasien:ibs_surat_pengantar', args=[vb.pk]))
        nomor_html = rapat(halaman_surat.locator('[data-surat-nomor]').first.inner_text()) \
            if halaman_surat.locator('[data-surat-nomor]').count() else ''
        d.screenshot(halaman_surat, keluaran, 'a3_surat_pengantar')
        halaman_surat.close()
        ok = (r.status == 200 and jadwal is not None and jadwal.nomor_surat.startswith('SPO-BED-')
              and rs.status == 200 and nomor_html == jadwal.nomor_surat and ringkas == 1 and n_form != -1)
        return ok, (f'jalur={jalur}; jadwal={getattr(jadwal, "pk", None)} nomor={getattr(jadwal, "nomor_surat", None)!r}; '
                    f'surat pengantar HTTP {rs.status}, [data-surat-nomor]={nomor_html!r}; ringkasan jadwal di Langkah 9={ringkas}')
    uji('a3 Jadwal operasi dari Langkah 9: nomor surat berawalan SPO-BED- tampil di surat pengantar', pd_, a3)

    # ============================================================ a4 asesmen pra-bedah
    def a4():
        buka('dpjp', vb, 9, kategori='operasi')
        sel_form = 'form[data-poli-asesmen-prabedah]'
        pd_.select_option(sel_form + ' [name="kesimpulan"]', 'LAIK')
        pd_.select_option(sel_form + ' [name="asa"]', 'II')
        pd_.fill(sel_form + ' [name="rencana_persiapan"]', 'Puasa sesuai jadwal (data uji).')
        pd_.click(sel_form + ' button[type="submit"]')
        pd_.wait_for_load_state('networkidle')
        jadwal = JadwalOperasi.objects.filter(kunjungan=vb).exclude(status='BATAL').first()
        asesmen = AsesmenPraBedah.objects.filter(jadwal=jadwal).first()
        tersimpan = asesmen is not None and asesmen.kesimpulan == 'LAIK' and asesmen.asa == 'II'
        # Perawat menandatangani sebagai pengkaji, DPJP menandatangani dan mengunci.
        pp = pg('perawat')
        buka('perawat', vb, 9, kategori='operasi')
        n_ttd = pp.locator('form[data-poli-asesmen-ttd="pengkaji"] button').count()
        if n_ttd:
            pp.click('form[data-poli-asesmen-ttd="pengkaji"] button')
            pp.wait_for_load_state('networkidle')
        buka('dpjp', vb, 9, kategori='operasi')
        if pd_.locator('form[data-poli-asesmen-ttd="dpjp"] button').count():
            pd_.click('form[data-poli-asesmen-ttd="dpjp"] button')
            pd_.wait_for_load_state('networkidle')
        asesmen.refresh_from_db() if asesmen else None
        d.screenshot(pd_, keluaran, 'a4_asesmen_pra_bedah')
        terkunci = pd_.locator('[data-poli-asesmen-terkunci]').count()
        ok = (tersimpan and asesmen.pengkaji_id == U['perawat'].pk and asesmen.dpjp_id == U['dpjp'].pk and terkunci == 1)
        return ok, (f'tersimpan (kesimpulan LAIK, ASA II)={tersimpan}; tombol TTD pengkaji di akun perawat={n_ttd}; '
                    f'pengkaji={getattr(asesmen, "pengkaji_id", None)}, dpjp={getattr(asesmen, "dpjp_id", None)}; '
                    f'banner terkunci={terkunci}')
    uji('a4 Asesmen pra-bedah (DOC-BED-01): tersimpan, ditandatangani perawat sebagai pengkaji lalu DPJP (terkunci)', pd_, a4)

    # ============================================================ a5 tiket anestesi
    def a5():
        jadwal = JadwalOperasi.objects.filter(kunjungan=vb).exclude(status='BATAL').first()
        tiket = KonsulPraAnestesi.objects.filter(jadwal=jadwal).first()
        if tiket is None:
            return False, 'tiket KonsulPraAnestesi tidak terbentuk untuk jadwal anestesi GA'
        status_awal = tiket.status
        ps = pg('sp_an')
        halaman.add(reverse('pasien:ibs_tiket'))
        ps.goto(base + reverse('pasien:ibs_tiket'))
        ps.wait_for_load_state('networkidle')
        baris = ps.locator(f'section[data-tiket-jenis="ANESTESI"] tr[data-tiket="{tiket.pk}"]')
        if not baris.count():
            return False, f'baris tiket {tiket.pk} tidak tampil di layar Sp.An; status awal={status_awal}'
        status_tampil = baris.get_attribute('data-tiket-status')
        hasil = {}
        for aksi in ('DIPROSES', 'SELESAI'):
            baris = ps.locator(f'section[data-tiket-jenis="ANESTESI"] tr[data-tiket="{tiket.pk}"]')
            if aksi == 'SELESAI':
                baris.locator('input[name="jawaban"]').fill('Laik anestesi (data uji).')
            baris.locator(f'[data-aksi="{aksi}"]').click()
            ps.wait_for_load_state('networkidle')
            hasil[aksi] = ps.locator(f'section[data-tiket-jenis="ANESTESI"] tr[data-tiket="{tiket.pk}"]').get_attribute('data-tiket-status')
        d.screenshot(ps, keluaran, 'a5_tiket_anestesi')
        tiket.refresh_from_db()
        buka('dpjp', vb, 9, kategori='operasi')
        ringkas = rapat(pd_.locator('[data-poli-ibs-ringkas]').inner_text()) if pd_.locator('[data-poli-ibs-ringkas]').count() else ''
        return (status_awal == 'MENUNGGU' and status_tampil == 'MENUNGGU' and hasil == {'DIPROSES': 'DIPROSES', 'SELESAI': 'SELESAI'}
                and tiket.status == 'SELESAI' and 'konsul pra-anestesi' in ringkas.lower(),
                f'status awal={status_awal}, tampil={status_tampil}; setelah aksi={hasil}; DB={tiket.status}; ringkasan Langkah 9: {potong(ringkas, 200)!r}')
    uji('a5 Tiket anestesi: terbentuk dari jadwal GA (MENUNGGU), diproses lalu diselesaikan akun KSM Anestesi', pg('sp_an'), a5)

    # ============================================================ a6-a8 asuhan terstruktur per peran
    from klinis.models import MasterIdnt

    from pasien.models import AsuhanPpa

    pilihan = {}

    def tersimpan(profesi):
        return AsuhanPpa.objects.filter(kunjungan=vb, profesi=profesi, active=True).first()

    def a6():
        sdki = pem.sdki
        r, pp, form = buka_asuhan('perawat', 'PERAWAT')
        ketik(pp, '[data-l8-form="PERAWAT"] [data-l8-kunci="diagnosis"]', sdki.kode)
        pp.keyboard.press('Tab')
        usul_slki = form.locator('[data-l8-usulan="slki"] [data-l8-pakai]').first
        usul_siki = form.locator('[data-l8-usulan="siki"] [data-l8-pakai]').first
        pilihan['slki'], pilihan['siki'] = (usul_slki.get_attribute('data-l8-pakai'),
                                            usul_siki.get_attribute('data-l8-pakai'))
        usul_slki.click()
        usul_siki.click()
        form.locator('[data-l8-siki-jenis]').first.select_option('OBSERVASI')
        form.locator('[data-l8-kunci="ekspektasi"]').select_option('MENURUN')
        form.locator('[data-l8-kunci="target_waktu"]').fill('1 x 24 jam')
        status = simpan_asuhan(pp, form, 'PERAWAT')
        pp.reload()
        pp.wait_for_load_state('networkidle')
        kartu = kartu_asuhan(pp, 'PERAWAT')
        d.screenshot(pp, keluaran, 'a6_asuhan_perawat')
        kode = (sdki.kode, pilihan['slki'], pilihan['siki'])
        return (r.status == 200 and status.startswith('Catatan tersimpan') and tersimpan('PERAWAT') is not None
                and all(k in kartu for k in kode),
                f'HTTP {r.status}; status={status!r}; SDKI/SLKI/SIKI={kode}; kartu setelah muat ulang: {potong(kartu)!r}')
    uji('a6 Asuhan terstruktur Langkah 8, perawat: SDKI dengan usulan SLKI/SIKI tersimpan', pg('perawat'), a6)

    def a7():
        idnt = MasterIdnt.objects.filter(aktif=True).order_by('kode').first()
        pilihan['idnt'] = idnt.kode
        r, pz, form = buka_asuhan('gizi', 'GIZI')
        ketik(pz, '[data-l8-form="GIZI"] [data-l8-kunci="diagnosis"]', idnt.kode)
        pz.keyboard.press('Tab')
        form.locator('[data-l8-kunci="etiologi"]').fill(PES_UJI[1])
        form.locator('[data-l8-kunci="tanda_gejala"]').fill(PES_UJI[2])
        status = simpan_asuhan(pz, form, 'GIZI')
        pz.reload()
        pz.wait_for_load_state('networkidle')
        kartu = kartu_asuhan(pz, 'GIZI')
        baca = kartu_asuhan(pz, 'PERAWAT')
        harapan = f'{idnt.label} berkaitan dengan {PES_UJI[1]} ditandai dengan {PES_UJI[2]}'
        d.screenshot(pz, keluaran, 'a7_asuhan_gizi')
        return (r.status == 200 and status.startswith('Catatan tersimpan') and idnt.kode in kartu and harapan in kartu
                and pem.sdki.kode in baca and not pz.locator('[data-l8-form="PERAWAT"]').count(),
                f'HTTP {r.status}; status={status!r}; kartu gizi: {potong(kartu)!r}; '
                f'keperawatan baca-saja utuh={pem.sdki.kode in baca}')
    uji('a7 Asuhan terstruktur Langkah 8, ahli gizi: IDNT dan PES satu kalimat tersimpan, isian perawat utuh', pg('gizi'), a7)

    def a8():
        masalah = MasterDrp.objects.filter(jenis='MASALAH').order_by('kode').first()
        penyebab = MasterDrp.objects.filter(jenis='PENYEBAB').order_by('kode').first()
        if masalah is None or penyebab is None:
            return False, 'MasterDrp kosong (seed_master_drp tidak menghasilkan baris MASALAH/PENYEBAB)'
        pilihan['drp'] = (masalah.kode, penyebab.kode)
        r, pa, form = buka_asuhan('apoteker', 'FARMASI')
        for kunci, kode in (('masalah', masalah.kode), ('penyebab', penyebab.kode)):
            ketik(pa, f'[data-l8-form="FARMASI"] [data-l8-kunci="{kunci}"]', kode)
            pa.keyboard.press('Tab')
        form.locator('[data-l8-kunci="rencana"]').fill('Konfirmasi DPJP (data uji).')
        status = simpan_asuhan(pa, form, 'FARMASI')
        pa.reload()
        pa.wait_for_load_state('networkidle')
        kartu = kartu_asuhan(pa, 'FARMASI')
        baris = tersimpan('FARMASI')
        nilai = (baris.isi.get('masalah'), baris.isi.get('penyebab')) if baris else None
        d.screenshot(pa, keluaran, 'a8_asuhan_farmasi')
        return (r.status == 200 and status.startswith('Catatan tersimpan') and nilai == pilihan['drp']
                and masalah.label in kartu and penyebab.label in kartu,
                f'HTTP {r.status}; status={status!r}; DRP tersimpan={nilai} (harapan {pilihan["drp"]}); kartu: {potong(kartu)!r}')
    uji('a8 Asuhan terstruktur Langkah 8, apoteker: DRP masalah dan penyebab tersimpan', pg('apoteker'), a8)

    def a9():
        r = buka('dpjp', vb, 8)
        kartu = {p: kartu_asuhan(pd_, p) for p in ('PERAWAT', 'GIZI', 'FARMASI')}
        drp = pilihan.get('drp') or ('(tidak ada)',) * 2
        ada = {'sdki': pem.sdki.kode in kartu['PERAWAT'], 'idnt': pilihan.get('idnt', '(tidak ada)') in kartu['GIZI'],
               'drp': all(kode in kartu['FARMASI'] for kode in drp)}
        d.screenshot(pd_, keluaran, 'a9_dpjp_tiga_kelompok')
        return (r.status == 200 and all(ada.values()), f'HTTP {r.status}; tiga kelompok terbaca DPJP: {ada}')
    uji('a9 Asuhan terstruktur: DPJP melihat isian ketiga kelompok peran utuh', pd_, a9)

    # ============================================================ a10 booking kontrol
    def a10():
        # Rencana tindak lanjut dan jadwal kontrol disimpan DPJP lewat layanan yang sama dengan formulir.
        payload = {'cppt_ringkas': 'Edukasi pra-operasi (data uji).',
                   'rencana_tindak_lanjut_bedah': 'ELEKTIF_BOOKING_IBS', 'jadwal_kontrol_bedah': 'H7'}
        try:
            simpan(vb, 9, payload, U['dpjp'])
            jalur = 'satu simpanan (rencana + jadwal kontrol)'
        except Exception as exc:  # noqa: BLE001
            jalur = f'gabungan ditolak ({type(exc).__name__}: {str(exc)[:120]}); disimpan terpisah'
            simpan(vb, 9, {'cppt_ringkas': payload['cppt_ringkas'],
                           'rencana_tindak_lanjut_bedah': payload['rencana_tindak_lanjut_bedah']}, U['dpjp'])
            simpan(vb, 9, {'jadwal_kontrol_bedah': 'H7'}, U['dpjp'])
        r = buka('dpjp', vb, 9, kategori='kontrol')
        daftar = list(BookingKontrol.objects.filter(kunjungan_asal=vb).order_by('pk'))
        panel = pd_.locator('[data-booking-kontrol]')
        teks = rapat(panel.first.inner_text()) if panel.count() and panel.first.is_visible() else ''
        d.screenshot(pd_, keluaran, 'a10_booking_kontrol')
        tgl_h7 = hari + timedelta(days=7)
        return (r.status == 200 and len(daftar) == 1 and daftar[0].status == 'BOOKED' and daftar[0].tanggal == tgl_h7
                and tgl(tgl_h7) in teks and 'Dipesan' in teks,
                f'jalur={jalur}; baris={[(b.status, str(b.tanggal)) for b in daftar]}; teks={teks!r}')
    uji('a10 Booking kontrol dari Langkah 9 (H7): BookingKontrol berstatus BOOKED dan tampil di halaman', pd_, a10)

    # ============================================================ a11 estimasi BPJS
    def a11():
        from django.core.management import call_command
        keluar = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            call_command('impor_paket_cbg', tulis_xlsx(folder), stdout=keluar)
        simpan(vb, 10, {k: v for k, v in LANGKAH10_BEDAH.items()}, U['dpjp'])
        r = buka('dpjp', vb, 10)
        d.screenshot(pd_, keluaran, 'a11_estimasi')
        label = rapat(pd_.locator('[data-poli-estimasi-label]').first.inner_text()) if pd_.locator('[data-poli-estimasi-label]').count() else ''
        sel = {k: (rapat(pd_.locator(f'[data-estimasi="{k}"]').first.inner_text()) if pd_.locator(f'[data-estimasi="{k}"]').count() else '')
               for k in ('paket', 'tarif_cbg', 'total_rs', 'selisih')}
        total = total_rs()
        ok = (r.status == 200 and pd_.locator('[data-poli-estimasi-cbg]').count() == 1 and label == LABEL_ESTIMASI
              and sel['paket'] == f'{KODE_PAKET} · {DESKRIPSI_PAKET}' and angka(sel['tarif_cbg']) == int(TARIF_PAKET)
              and angka(sel['total_rs']) == int(total) and angka(sel['selisih']) == int(TARIF_PAKET - total))
        return ok, (f'impor: {potong(keluar.getvalue(), 160)}; HTTP {r.status}; label={label!r}; sel={sel}; '
                    f'total RS dari DB={int(total)}, selisih harapan={int(TARIF_PAKET - total)}')
    uji('a11 Estimasi BPJS Langkah 10 (impor Excel dummy): panel dengan label, paket, tarif, total RS, selisih benar', pd_, a11)

    # ============================================================ u2 lebar 375 px (sebelum final, panel lengkap)
    def u2():
        hasil = {}
        pd_.set_viewport_size({'width': 375, 'height': 800})
        try:
            for step, kategori in (*((9, k) for k in KATEGORI), (10, None)):
                buka('dpjp', vb, step, kategori=kategori)
                nama = f'{step} {kategori}' if kategori else str(step)
                hasil[nama] = pd_.evaluate('() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]')
                d.screenshot(pd_, keluaran, f'u2_375px_langkah{step}')
        finally:
            pd_.set_viewport_size({'width': 1280, 'height': 900})
        return (all(v[0] <= v[1] + 1 for v in hasil.values()),
                f'scrollWidth/clientWidth pada 375 px: {hasil}')
    uji('u2 Lebar 375 px: Langkah 9 dan 10 Bedah tanpa scroll horizontal', pd_, u2)

    # ============================================================ a12 finalisasi Langkah 10
    def a12():
        buka('dpjp', vb, 10)
        tombol = pd_.locator('[data-poli-action="sign"]')
        penanda = tombol.first.get_attribute('data-poli-penanda-asuhan') if tombol.count() else ''
        r1 = post_json('dpjp', vb, 'sign', {'section': 'MEDIS', 'asuhan': penanda})
        t1 = rapat(r1.text())[:300]
        r2 = post_json('dpjp', vb, 'finalize', {'resume': 'Kontrol pasca-operasi (data uji).'})
        t2 = rapat(r2.text())[:300]
        vb.refresh_from_db()
        wf_ = wf(vb)
        rekam = DischargeRecord.objects.filter(kunjungan=vb).first()
        buka('dpjp', vb, 10)
        d.screenshot(pd_, keluaran, 'a12_final')
        return (r1.status == 200 and r2.status == 200 and wf_.status == 'FINAL' and vb.status == 'PULANG' and rekam is not None,
                f'sign HTTP {r1.status} {t1!r}; finalize HTTP {r2.status} {t2!r}; status workflow={wf_.status}; '
                f'status kunjungan={vb.status}; DischargeRecord={bool(rekam)}')
    uji('a12 Finalisasi Langkah 10 (tanda tangan MEDIS lalu finalize, disposisi BOOKING_OPERASI): berhasil', pd_, a12)

    # ============================================================ a13 dokumen Langkah 10
    from io import BytesIO

    from pypdf import PdfReader
    kata_estimasi = ('grouper', 'ina-cbg', 'tarif paket', 'estimasi tarif', 'selisih', str(int(TARIF_PAKET)),
                     f'{int(TARIF_PAKET):,}'.replace(',', '.'))

    def periksa_pdf(nama, url):
        r = ctx_('dpjp').request.get(base + url)
        tipe = r.headers.get('content-type', '')
        body = r.body()
        halaman_pdf, teks = 0, ''
        try:
            pembaca = PdfReader(BytesIO(body))
            halaman_pdf = len(pembaca.pages)
            teks = rapat('\n'.join((h.extract_text() or '') for h in pembaca.pages))
        except Exception as exc:  # noqa: BLE001
            teks = f'(gagal dibaca: {type(exc).__name__})'
        (keluaran / f'{nama}_teks.txt').write_text(teks, encoding='utf-8')
        bocor = [k for k in kata_estimasi if k in teks.lower()]
        return (r.status == 200 and 'application/pdf' in tipe and body[:5] == b'%PDF-' and halaman_pdf >= 1 and not bocor,
                f'HTTP {r.status}; Content-Type={tipe}; ukuran={len(body)} bita; halaman={halaman_pdf}; '
                f'teks estimasi yang ditemukan={bocor or "tidak ada"}; awal teks: {potong(teks, 140)!r}')

    def a13a():
        return periksa_pdf('laporan_tindakan', reverse('pasien:bedah_laporan_tindakan_pdf', args=[vb.pk, tindakan.pk]))
    uji('a13a Dokumen Langkah 10: laporan tindakan HTTP 200, PDF valid, tanpa teks estimasi', pd_, a13a)

    def a13b():
        return periksa_pdf('insiden', reverse('pasien:bedah_insiden_pdf', args=[vb.pk]))
    uji('a13b Dokumen Langkah 10: laporan insiden HTTP 200, PDF valid, tanpa teks estimasi', pd_, a13b)

    def a13c():
        buka('dpjp', vb, 10)
        tautan = pd_.locator('a:has-text("Cetak RM Lengkap")')
        href = tautan.first.get_attribute('href') if tautan.count() else reverse('pasien:bedah_rm_lengkap_pdf', args=[vb.pk])
        ok, obs = periksa_pdf('rm_lengkap', href)
        teks = (keluaran / 'rm_lengkap_teks.txt').read_text(encoding='utf-8')
        asuhan = 'Asuhan Terstruktur' in teks and pem.sdki.kode in teks
        return ok and asuhan, f'tautan di Langkah 10 ada={bool(tautan.count())}; bagian "Asuhan Terstruktur" ada={asuhan}; {obs}'
    uji('a13c Dokumen Langkah 10: RM lengkap HTTP 200, PDF valid, memuat Asuhan Terstruktur, tanpa teks estimasi', pd_, a13c)

    # ============================================================ j regresi Poli Jantung
    from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
    from akreditasi.system_models import SystemConfig
    from pasien.models import CPPT
    pj = pg('dpjp_j')

    def siapkan_jantung():
        payload = {
            1: {'penjamin': 'UMUM', 'jenis_kunjungan_klinis': 'KONTROL'},
            2: {'keluhan_utama': 'Nyeri dada kiri (data uji)', 'cara_datang': 'SENDIRI', 'alur_awal': 'LANJUT_POLI'},
            3: {'anamnesis_rps': 'Nyeri sejak 2 hari (data uji).', 'alergi_status': 'TIDAK_ADA'},
            4: {'ttv_sistole': 130, 'ttv_diastole': 84, 'ttv_nadi': 88, 'ttv_rr': 18, 'ttv_suhu': 36.6, 'ttv_spo2': 98},
            5: {'skrining_gizi_mst': 1, 'skrining_jatuh_skor': 15, 'risiko_jatuh_kategori': 'RENDAH',
                'skrining_gizi_kategori': 'TIDAK_BERISIKO'},
            6: {'keadaan_umum': 'Compos mentis', 'fisik_lokalis': 'Kor S1-S2 normal.', 'keadaan_umum_kardio': 'CM_BAIK',
                'bunyi_jantung': 'REGULER_TANPA_TAMBAHAN', 'bunyi_napas': 'VESIKULER'},
            7: {'penunjang_catatan': 'EKG 12-lead (data uji).'},
            8: {'diagnosa_utama': 'I20.0 Angina tidak stabil'},
            9: {'cppt_ringkas': 'Edukasi diet (data uji).'},
            10: dict(LANGKAH10_JANTUNG),
        }
        for step in range(1, 11):
            simpan(vj, step, payload[step], U['dpjp_j'] if step in (8, 10) else U['perawat_j'], line=JANTUNG)

    def j1():
        siapkan_jantung()
        cfg = SystemConfig.get_solo()
        SystemConfig.objects.filter(pk=cfg.pk).update(idle_lock_menit=1)  # penanda berarti hanya bila kunci idle aktif
        hasil = {}
        for step in range(1, 11):
            r = buka('dpjp_j', vj, step)
            html = pj.content()
            hasil[step] = {
                'http': r.status, 'idle': pj.locator('[data-idle-menit]').count(),
                'skrip_kunci': pj.locator('script[src*="poli-kunci"]').count(), 'lapisan': pj.locator('[data-kunci-lapisan]').count(),
                'kunci_draf': pj.locator('[data-draf-kunci]').count(), 'poli_kunci_html': 'poli-kunci' in html,
            }
        d.screenshot(pj, keluaran, 'j1_jantung_langkah10')
        buka('dpjp_j', vj, 3)
        n_rek = pj.evaluate(JS_KUNCI_REK, f'kunjungan:{vj.pk}:langkah:3')
        bersih = all(h['http'] == 200 and not h['idle'] and not h['skrip_kunci'] and not h['lapisan']
                     and not h['kunci_draf'] and not h['poli_kunci_html'] for h in hasil.values())
        bedah_idle = None
        try:
            buka('dpjp', vd, 3)
            bedah_idle = pd_.locator('[data-idle-menit]').count()
        except Exception:  # noqa: BLE001
            pass
        return bersih and n_rek == 0, (f'idle_lock_menit disetel 1; Langkah 1-10 Jantung: {hasil}; rekaman draf Jantung={n_rek}; '
                                       f'pembanding: [data-idle-menit] di Bedah={bedah_idle}')
    uji('j1 Jantung Langkah 1 sampai 10: tanpa kunci idle (data-idle-menit, poli-kunci, lapisan) dan tanpa kunci draf', pj, j1)

    def j2():
        r = buka('dpjp_j', vj2, 9)
        html = pj.content()
        lencana = pj.locator('.pj-flag, [data-flag]').count()
        baris = pj.locator('[data-poli-rx-row]').count()
        ada_nama = 'OBATJANTUNGUJI9' in html
        n_db = ResepDetailCount()
        d.screenshot(pj, keluaran, 'j2_resep_jantung')
        return (r.status == 200 and lencana == 0 and ada_nama and n_db == 1,
                f'HTTP {r.status}; lencana pj-flag/data-flag={lencana}; baris resep={baris}; nama draf tampil={ada_nama}; '
                f'ResepDetail di DB={n_db}')

    def ResepDetailCount():
        from pasien.models import ResepDetail
        return ResepDetail.objects.filter(resep__kunjungan=vj2).count()
    uji('j2 Jantung: draf resep dengan snapshot High Alert tetap utuh dan tampil, tanpa lencana baru yang merusak', pj, j2)

    def j3():
        if not IndikatorMutu.objects.filter(kode_indikator='IMU-POLJAN-01').exists():
            IndikatorMutu.objects.create(
                kode_indikator='IMU-POLJAN-01', nama_indikator='Waktu tunggu Jantung (uji)', jenis='IMU',
                dimensi_mutu='TEPAT_WAKTU', numerator='n', denominator='d', satuan='%',
                tipe_pengukuran='persen', faktor_pengali=100, target_nilai=Decimal('80.00'))
        mulai = timezone.now() - timedelta(hours=2)
        vj.registrasi_selesai_at = mulai
        vj.save(update_fields=['registrasi_selesai_at'])
        CPPT.objects.create(kunjungan=vj, profesi='DOKTER', nama_ppa='dr. Jantung Uji, Sp.JP',
                            tanggal=mulai + timedelta(minutes=30), subjektif='s', objektif='o', asesmen='a',
                            plan='p', status='SIGNED', created_by=U['dpjp_j'])
        sebelum = CatatanIndikator.objects.filter(indikator__kode_indikator__startswith='IMU-POLJAN-').count()
        r1 = post_json('dpjp_j', vj, 'sign', {'section': 'MEDIS'})
        r2 = post_json('dpjp_j', vj, 'finalize', {'resume': 'Resume (data uji).'})
        vj.refresh_from_db()
        catatan = list(CatatanIndikator.objects.filter(indikator__kode_indikator__startswith='IMU-POLJAN-')
                       .values_list('indikator__kode_indikator', 'nilai_numerator', 'nilai_denominator'))
        status_wf = wf(vj).status
        return (r1.status == 200 and r2.status == 200 and status_wf == 'FINAL' and sebelum == 0 and len(catatan) >= 1,
                f'sign HTTP {r1.status}, finalize HTTP {r2.status} {rapat(r2.text())[:200]!r}; status workflow={status_wf}; '
                f'CatatanIndikator sebelum={sebelum}, sesudah={catatan} (IndikatorMutu IMU-POLJAN-01 dibuat skrip bila belum ada)')
    uji('j3 Jantung final: indikator IMU-POLJAN-* tercatat saat finalisasi (cek ORM)', pj, j3)

    # ============================================================ i IndexedDB (Review Focus 3)
    kunci_rek = f'kunjungan:{vd.pk}:langkah:9'
    status_i = {}

    def kolom_ketik():
        for sel in (FORM + ' textarea[name="cppt_ringkas"]', FORM + ' textarea', FORM + ' input[type="text"]'):
            if pd_.locator(sel).count():
                return sel
        raise RuntimeError('tidak ada kolom teks di Langkah 9 untuk diketik')

    def i1():
        buka('dpjp', vd, 9)
        pd_.evaluate(JS_KOSONGKAN)
        buka('dpjp', vd, 9)
        akar = pd_.evaluate("() => { const r = document.querySelector('[data-poli-root]'); return r ? r.getAttribute('data-draf-kunci') : null; }")
        status_i['kunci_lama'] = akar
        status_i['marker'] = 'RAHASIA9' + uuid.uuid4().hex[:10]
        n_awal = len(pengumpul)
        ctx_('dpjp').set_offline(True)
        try:
            status_offline = pd_.evaluate('() => navigator.onLine')
            pd_.fill(kolom_ketik(), status_i['marker'])
            pd_.wait_for_timeout(3500)
            n_rek = pd_.evaluate(JS_KUNCI_REK, kunci_rek)
        finally:
            ctx_('dpjp').set_offline(False)
        fase['offline'].append((n_awal, len(pengumpul)))
        d.screenshot(pd_, keluaran, 'i1_offline_ketik')
        return (status_offline is False and akar and n_rek == 1,
                f'navigator.onLine saat mengetik={status_offline}; kunci draf sesi ada={bool(akar)}; rekaman draf Langkah 9 kunjungan uji={n_rek}')
    uji('i1 Offline (set_offline) mengetik di Langkah 9: draf tersimpan lokal sebagai satu rekaman', pd_, i1)

    def i2():
        dump = pd_.evaluate(JS_DUMP_SEMUA)
        teks = json.dumps(dump, ensure_ascii=False)
        cari = {'marker': status_i['marker'], 'nama pasien draf': NAMA_DRAF, 'nama pasien utama': NAMA_BEDAH,
                'nama pasien Jantung': NAMA_JANTUNG, 'no RM draf': 'UJI9-DRAF'}
        ditemukan = [k for k, v in cari.items() if v in teks]
        jumlah = {db: {st: len(isi_) for st, isi_ in stores.items()} for db, stores in dump['isi'].items()}
        return ('poli-draf' in [x[0] for x in dump['databases']] and not ditemukan,
                f'indexedDB.databases()={dump["databases"]}; jumlah rekaman per store={jumlah}; teks polos yang ditemukan={ditemukan or "tidak ada"}')
    uji('i2 Dump seluruh indexedDB: marker dan nama pasien tidak ditemukan sebagai teks polos', pd_, i2)

    def i3():
        r = ctx_('dpjp').request.post(base + '/accounts/logout/', headers={'X-CSRFToken': csrf('dpjp'), 'Referer': base + '/'},
                                      max_redirects=0)
        pd_.goto(base + u_poli(vd, 9))
        pd_.wait_for_load_state('networkidle')
        di_login = '/accounts/login' in pd_.url
        n_akar = pd_.locator('[data-poli-root]').count()
        n_tawaran = pd_.locator('[data-draf-lokal-tawaran]').count()
        n_kunci = pd_.locator('[data-draf-kunci]').count()
        d.screenshot(pd_, keluaran, 'i3_setelah_logout')
        return (di_login and n_akar == 0 and n_tawaran == 0 and n_kunci == 0,
                f'logout HTTP {r.status}; muat ulang Langkah 9 diarahkan ke login={di_login} (url {pd_.url}); '
                f'[data-poli-root]={n_akar}, tawaran draf={n_tawaran}, [data-draf-kunci]={n_kunci}')
    uji('i3 Logout lalu muat ulang Langkah 9: diarahkan ke login, draf tidak bisa dibuka tanpa login', pd_, i3)

    def i4():
        masuk_ulang(pd_, 'uji.dpjp.bedah')
        buka('dpjp', vd, 9)
        pd_.wait_for_timeout(1500)
        kunci_baru = pd_.evaluate("() => { const r = document.querySelector('[data-poli-root]'); return r ? r.getAttribute('data-draf-kunci') : null; }")
        n_tawaran = pd_.locator('[data-draf-lokal-tawaran]').count()
        n_rek = pd_.evaluate(JS_KUNCI_REK, kunci_rek)
        d.screenshot(pd_, keluaran, 'i4_sesi_baru')
        return (kunci_baru and kunci_baru != status_i.get('kunci_lama') and n_tawaran == 0 and n_rek == 0,
                f'kunci draf sesi baru berbeda dari sesi lama={bool(kunci_baru) and kunci_baru != status_i.get("kunci_lama")}; '
                f'tawaran pulihkan={n_tawaran}; rekaman lama untuk kunci kunjungan setelah login ulang={n_rek}')
    uji('i4 Login ulang: kunci draf lama tidak berlaku, rekaman lama terhapus senyap dan tidak ditawarkan', pd_, i4)

    # ============================================================ u1 galat JavaScript dan 5xx
    pola_offline = ('ERR_INTERNET_DISCONNECTED', 'Failed to fetch', 'net::ERR_', 'NetworkError', 'Load failed')
    semua, diabaikan = [], 0
    peran_urut = [peran for peran, _ in pengumpul]
    for (peran, kol), n in zip(pengumpul, range(len(pengumpul))):
        for g in kol.galat:
            if peran == 'dpjp' and any(k in g for k in pola_offline):
                diabaikan += 1
                continue
            semua.append(f'[{peran}] {g}')
    laporan.butir('u1 0 galat JavaScript (console.error/pageerror) dan 0 respons 5xx selama skrip', not semua and not galat_5xx,
                  f'galat={len(semua)}; respons 5xx={len(galat_5xx)}; halaman Bedah/Jantung dibuka={len(halaman)}; '
                  + ('; '.join((semua + galat_5xx)[:10]) or '0 galat'))
    laporan.tambah_catatan(f'Galat jaringan yang sengaja dipicu mode offline pada butir i1 (diabaikan): {diabaikan}; '
                           f'halaman: {sorted(halaman)}; peran terlacak: {sorted(set(peran_urut))}')

    for ctx, _ in konteks.values():
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban akhir Fase 9 Poli Bedah v2.3 (Langkah 1-10 dan regresi Jantung)', isi))
