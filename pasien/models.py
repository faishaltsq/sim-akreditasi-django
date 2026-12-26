"""
Modul Manajemen Pasien MonsisKami (ARIMA System)
Tahap 1–5: Pendaftaran → Pelayanan → Ranap → Billing → Discharge
"""
import datetime

from django.db import models
from decimal import Decimal, ROUND_HALF_UP
from django.utils import timezone
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ValidationError


# ── 1. Master Pasien ─────────────────────────────────────────────────────────

from .expansion_models import (KomponenRacikan, AlergiPasienTerstruktur, MedicationSafetyReview, PpraReviewRequest, PrescriptionOperation, PharmacyServiceGrant)
from .clinical_thresholds import hipertensi_thresholds


class Pasien(models.Model):
    JENIS_KELAMIN = [('L', 'Laki-laki'), ('P', 'Perempuan')]
    GOLDAR = [('A', 'A'), ('B', 'B'), ('AB', 'AB'), ('O', 'O'), ('-', 'Tidak Diketahui')]
    AGAMA_CHOICES = [
        ('ISLAM', 'Islam'),
        ('KRISTEN', 'Kristen'),
        ('KATOLIK', 'Katolik'),
        ('HINDU', 'Hindu'),
        ('BUDDHA', 'Buddha'),
        ('KONGHUCU', 'Konghucu'),
        ('LAINNYA', 'Lainnya'),
    ]
    STATUS_KAWIN_CHOICES = [
        ('BELUM_MENIKAH', 'Belum Menikah'),
        ('MENIKAH', 'Menikah'),
        ('DUDA_JANDA', 'Duda / Janda'),
    ]
    PENDIDIKAN_CHOICES = [
        ('SD_SMP_SMA', 'SD / SMP / SMA'),
        ('D3_D4', 'D3 / D4'),
        ('S1_S2_S3', 'S1 / S2 / S3'),
        ('LAINNYA', 'Lainnya'),
    ]
    HUBUNGAN_PJ_CHOICES = [
        ('SUAMI_ISTRI', 'Suami / Istri'),
        ('ORANG_TUA', 'Orang Tua'),
        ('ANAK', 'Anak'),
        ('KERABAT_LAIN', 'Kerabat / Lainnya'),
    ]

    no_rm               = models.CharField('No. Rekam Medis', max_length=20, unique=True)
    nik                 = models.CharField('NIK', max_length=16, blank=True)
    nama_lengkap        = models.CharField('Nama Lengkap', max_length=200)
    tempat_lahir        = models.CharField('Tempat Lahir', max_length=100, blank=True)
    tanggal_lahir       = models.DateField('Tanggal Lahir', null=True, blank=True)
    jenis_kelamin       = models.CharField('Jenis Kelamin', max_length=1, choices=JENIS_KELAMIN)
    agama               = models.CharField('Agama', max_length=20, choices=AGAMA_CHOICES, blank=True)
    status_perkawinan   = models.CharField('Status Perkawinan', max_length=20, choices=STATUS_KAWIN_CHOICES, blank=True)
    pendidikan_terakhir = models.CharField('Pendidikan Terakhir', max_length=30, choices=PENDIDIKAN_CHOICES, blank=True)
    pekerjaan           = models.CharField('Pekerjaan', max_length=100, blank=True)
    golongan_darah      = models.CharField('Golongan Darah', max_length=3, choices=GOLDAR, default='-')
    alamat              = models.TextField('Alamat Domisili Lengkap', blank=True)
    rt_rw               = models.CharField('RT / RW', max_length=20, blank=True)
    kelurahan           = models.CharField('Kelurahan / Desa', max_length=100, blank=True)
    kecamatan           = models.CharField('Kecamatan', max_length=100, blank=True)
    kota_kabupaten      = models.CharField('Kota / Kabupaten', max_length=100, blank=True)
    provinsi            = models.CharField('Provinsi', max_length=100, blank=True)
    no_hp               = models.CharField('No. HP / WhatsApp', max_length=30, blank=True)
    email               = models.EmailField('Email', blank=True)
    no_bpjs             = models.CharField('No. BPJS', max_length=30, blank=True)
    # ── Emergency Contact / Penanggung Jawab Pasien ──
    nama_pj             = models.CharField('Nama Penanggung Jawab', max_length=150, blank=True)
    hubungan_pj         = models.CharField('Hubungan dengan Pasien', max_length=50, blank=True)
    no_hp_pj            = models.CharField('No. HP / WA Penanggung Jawab', max_length=30, blank=True)
    alamat_pj           = models.TextField('Alamat Penanggung Jawab', blank=True)

    # ── Dokumen Bukti Identitas (SKP 1 & MRMIK) ──
    foto_ktp            = models.FileField('Foto / Scan KTP', upload_to='pasien/ktp/%Y/%m/', blank=True, null=True)

    alergi_obat         = models.TextField('Alergi Obat', blank=True, help_text='Pisahkan dengan koma')
    alergi_lain         = models.TextField('Alergi Lain', blank=True)
    # ── SatuSehat Kemenkes ──
    satusehat_id        = models.CharField('SatuSehat Patient ID', max_length=64, blank=True, null=True)
    satusehat_sync_at   = models.DateTimeField('Waktu Sync SatuSehat', null=True, blank=True)
    created_at          = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Pasien'
        verbose_name_plural = 'Data Pasien'
        ordering = ['-created_at']

    def __str__(self):
        return f'[{self.no_rm}] {self.nama_lengkap}'

    @property
    def umur(self):
        if not self.tanggal_lahir:
            return 0
        from datetime import date
        today = date.today()
        b = self.tanggal_lahir
        return today.year - b.year - ((today.month, today.day) < (b.month, b.day))

    @property
    def usia(self):
        return self.umur

    @property
    def has_alergi(self):
        return bool(self.alergi_obat or self.alergi_lain)


def generate_no_rm():
    """Generate sequential unique RM number, format: RM-YYYYMM-XXXX"""
    import datetime
    now = datetime.datetime.now()
    prefix = f"RM-{now.strftime('%Y%m')}-"
    last_pasien = Pasien.objects.filter(no_rm__startswith=prefix).order_by('-no_rm').first()
    if last_pasien and len(last_pasien.no_rm) >= len(prefix) + 4:
        try:
            last_seq = int(last_pasien.no_rm[len(prefix):])
            seq = last_seq + 1
        except ValueError:
            seq = Pasien.objects.filter(no_rm__startswith=prefix).count() + 1
    else:
        seq = Pasien.objects.filter(no_rm__startswith=prefix).count() + 1

    no_rm = f"{prefix}{seq:04d}"
    while Pasien.objects.filter(no_rm=no_rm).exists():
        seq += 1
        no_rm = f"{prefix}{seq:04d}"
    return no_rm


def generate_no_kunjungan(jenis='RAJAL'):
    """Generate sequential unique Visit number, format: REG-YYYYMMDD-XXXX or IGD-YYYYMMDD-XXXX"""
    import datetime
    now = datetime.datetime.now()
    date_str = now.strftime('%Y%m%d')
    if jenis == 'IGD':
        prefix = f"IGD-{date_str}-"
    elif jenis == 'RANAP':
        prefix = f"RNP-{date_str}-"
    else:
        prefix = f"REG-{date_str}-"

    last_kunjungan = KunjunganPasien.objects.filter(no_kunjungan__startswith=prefix).order_by('-no_kunjungan').first()
    if last_kunjungan and len(last_kunjungan.no_kunjungan) >= len(prefix) + 4:
        try:
            last_seq = int(last_kunjungan.no_kunjungan[len(prefix):])
            seq = last_seq + 1
        except ValueError:
            seq = KunjunganPasien.objects.filter(no_kunjungan__startswith=prefix).count() + 1
    else:
        seq = KunjunganPasien.objects.filter(no_kunjungan__startswith=prefix).count() + 1

    no_kunj = f"{prefix}{seq:04d}"
    while KunjunganPasien.objects.filter(no_kunjungan=no_kunj).exists():
        seq += 1
        no_kunj = f"{prefix}{seq:04d}"
    return no_kunj


# ── 2. Bed Management ────────────────────────────────────────────────────────

class Ruangan(models.Model):
    KELAS = [('VIP', 'VIP'), ('1', 'Kelas I'), ('2', 'Kelas II'), ('3', 'Kelas III'), ('ICU', 'ICU'), ('IGD', 'IGD'), ('OK', 'Kamar Operasi')]
    JENIS = [('RANAP', 'Rawat Inap'), ('IGD', 'IGD'), ('RAJAL', 'Rawat Jalan'), ('OK', 'Kamar Operasi'), ('ICU', 'ICU')]

    kode    = models.CharField('Kode Ruangan', max_length=20, unique=True)
    nama    = models.CharField('Nama Ruangan', max_length=100)
    kelas   = models.CharField('Kelas', max_length=5, choices=KELAS)
    jenis   = models.CharField('Jenis', max_length=10, choices=JENIS, default='RANAP')
    kapasitas = models.IntegerField('Kapasitas Bed', default=1)
    unit_kerja = models.ForeignKey(
        'akreditasi.UnitKerja',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='ruangan',
        verbose_name='Unit Kerja',
    )

    class Meta:
        verbose_name = 'Ruangan'
        verbose_name_plural = 'Ruangan'
        ordering = ['kelas', 'kode']

    def __str__(self):
        return f'[{self.kode}] {self.nama} ({self.get_kelas_display()})'

    @property
    def label(self):
        """Nama ruangan + kelas, tanpa mengulang kelas yang sudah tertulis di nama."""
        nama = (self.nama or '').strip()
        kelas = self.get_kelas_display()
        if kelas and kelas.lower() not in nama.lower():
            return f'{nama} ({kelas})'
        return nama


class Bed(models.Model):
    STATUS = [
        ('TERSEDIA', 'Tersedia'),
        ('DIBOOKING', 'Dibooking / Dipesan'),
        ('TERISI',   'Terisi'),
        ('STERILISASI', 'Proses Sterilisasi'),
        ('TIDAK_AKTIF', 'Tidak Aktif'),
    ]

    ruangan  = models.ForeignKey(Ruangan, on_delete=models.CASCADE, related_name='beds')
    kode_bed = models.CharField('Kode Bed', max_length=20)
    status   = models.CharField('Status', max_length=15, choices=STATUS, default='TERSEDIA')
    catatan  = models.CharField('Catatan', max_length=200, blank=True)

    class Meta:
        verbose_name = 'Bed'
        verbose_name_plural = 'Bed Management'
        unique_together = [('ruangan', 'kode_bed')]
        ordering = ['ruangan', 'kode_bed']

    def __str__(self):
        return f'{self.ruangan.kode}-{self.kode_bed} [{self.get_status_display()}]'


# ── 3. Kunjungan Pasien ──────────────────────────────────────────────────────

POLIKLINIK_CHOICES = [
    ('POLI_JANTUNG', 'Poli Jantung & Pembuluh Darah'),
    ('POLI_PARU', 'Poli Paru & Respirasi'),
    ('POLI_PENYAKIT_DALAM', 'Poli Penyakit Dalam (Interna)'),
    ('POLI_BEDAH', 'Poli Spesialis Bedah'),
    ('POLI_ANAK', 'Poli Anak (Pediatri)'),
    ('POLI_OBGYN', 'Poli Kebidanan & Kandungan (Obgyn)'),
    ('POLI_MATA', 'Poli Mata'),
    ('POLI_SARAF', 'Poli Saraf (Neurologi)'),
    ('POLI_THT', 'Poli THT-KL'),
    ('POLI_GIGI', 'Poli Gigi & Mulut'),
    ('POLI_ORTHO', 'Poli Orthopedi & Traumatologi'),
    ('POLI_KULIT', 'Poli Kulit & Kelamin'),
    ('POLI_JIWA', 'Poli Jiwa & Psikiatri'),
    ('REHAB_MEDIK', 'Poli Rehabilitasi Medik'),
    ('POLI_ENDOKRIN', 'Poli Endokrin & Metabolik'),
    ('POLI_BSARAF', 'Poli Bedah Saraf'),
    ('POLI_UMUM', 'Poli Umum'),
]

DPJP_CHOICES = [
    ('dr. Faisal, Sp.JP', 'dr. Faisal, Sp.JP · Spesialis Jantung & Pembuluh Darah'),
    ('dr. Bambang, Sp.JP, FIHA', 'dr. Bambang, Sp.JP, FIHA · Spesialis Jantung & Pembuluh Darah'),
    ('dr. Indah, Sp.P', 'dr. Indah, Sp.P · Spesialis Paru & Respirasi'),
    ('dr. Gunawan, Sp.P, FAPSR', 'dr. Gunawan, Sp.P, FAPSR · Spesialis Paru'),
    ('dr. Budi Santoso, Sp.PD', 'dr. Budi Santoso, Sp.PD · Spesialis Penyakit Dalam'),
    ('dr. Siti Rahma, Sp.PD-KGEH', 'dr. Siti Rahma, Sp.PD-KGEH · Spesialis Penyakit Dalam'),
    ('dr. Hendra, Sp.B', 'dr. Hendra, Sp.B · Spesialis Bedah Umum'),
    ('dr. Ahmad, Sp.B, FICS', 'dr. Ahmad, Sp.B, FICS · Spesialis Bedah'),
    ('dr. Nurul, Sp.A', 'dr. Nurul, Sp.A · Spesialis Anak (Pediatri)'),
    ('dr. Maya, Sp.A, M.Biomed', 'dr. Maya, Sp.A, M.Biomed · Spesialis Anak'),
    ('dr. Rina, Sp.OG', 'dr. Rina, Sp.OG · Spesialis Kebidanan & Kandungan'),
    ('dr. Dewi, Sp.OG(K)', 'dr. Dewi, Sp.OG(K) · Spesialis Kebidanan & Kandungan'),
    ('dr. Farida, Sp.M', 'dr. Farida, Sp.M · Spesialis Mata'),
    ('dr. Eko, Sp.S', 'dr. Eko, Sp.S · Spesialis Saraf (Neurologi)'),
    ('dr. Haryanto, Sp.THT-KL', 'dr. Haryanto, Sp.THT-KL · Spesialis THT-KL'),
    ('drg. Amanda, Sp.KG', 'drg. Amanda, Sp.KG · Dokter Gigi Spesialis'),
    ('drg. Rizki', 'drg. Rizki · Dokter Gigi'),
    ('dr. Kevin, Sp.OT', 'dr. Kevin, Sp.OT · Spesialis Orthopedi & Traumatologi'),
    ('dr. Citra, Sp.DV', 'dr. Citra, Sp.DV · Spesialis Kulit & Kelamin'),
    ('dr. Hadi, Sp.KJ', 'dr. Hadi, Sp.KJ · Spesialis Kedokteran Jiwa'),
    ('dr. Lina, Sp.KFR', 'dr. Lina, Sp.KFR · Spesialis Rehabilitasi Medik'),
    ('dr. Jaga IGD', 'dr. Jaga IGD · Dokter Jaga Gawat Darurat'),
    ('dr. Pratama', 'dr. Pratama · Dokter Umum'),
    ('dr. Intan', 'dr. Intan · Dokter Umum'),
]

# Pemetaan DPJP → Poliklinik tujuan (untuk filter dropdown dinamis dasbor pendaftaran).
# Kunci = POLIKLINIK_CHOICES code; nilai = DPJP_CHOICES value.
DPJP_POLI_MAP = {
    'POLI_JANTUNG':        ('dr. Faisal, Sp.JP', 'dr. Bambang, Sp.JP, FIHA'),
    'POLI_PARU':           ('dr. Indah, Sp.P', 'dr. Gunawan, Sp.P, FAPSR'),
    'POLI_PENYAKIT_DALAM': ('dr. Budi Santoso, Sp.PD', 'dr. Siti Rahma, Sp.PD-KGEH'),
    'POLI_BEDAH':          ('dr. Hendra, Sp.B', 'dr. Ahmad, Sp.B, FICS'),
    'POLI_ANAK':           ('dr. Nurul, Sp.A', 'dr. Maya, Sp.A, M.Biomed'),
    'POLI_OBGYN':          ('dr. Rina, Sp.OG', 'dr. Dewi, Sp.OG(K)'),
    'POLI_MATA':           ('dr. Farida, Sp.M',),
    'POLI_SARAF':          ('dr. Eko, Sp.S',),
    'POLI_THT':            ('dr. Haryanto, Sp.THT-KL',),
    'POLI_GIGI':           ('drg. Amanda, Sp.KG', 'drg. Rizki'),
    'POLI_ORTHO':          ('dr. Kevin, Sp.OT',),
    'POLI_KULIT':          ('dr. Citra, Sp.DV',),
    'POLI_JIWA':           ('dr. Hadi, Sp.KJ',),
    'REHAB_MEDIK':         ('dr. Lina, Sp.KFR',),
    'POLI_ENDOKRIN':       ('dr. Siti Rahma, Sp.PD-KGEH',),
    'POLI_BSARAF':         ('dr. Hendra, Sp.B',),
    'POLI_UMUM':           ('dr. Pratama', 'dr. Intan', 'dr. Jaga IGD'),
}


# ── Nilai turunan klinis POLI-JANTUNG (F2, ADR-6) ────────────────────────────
# Fungsi murni: masukan angka, keluaran angka/kategori. Tidak menyentuh ORM,
# sehingga dapat diuji di batas ambang tanpa fixture dan dipakai ulang oleh
# template, layanan langkah, dan indikator mutu.

#: Ambang door-to-ECG (matriks §7). Satu-satunya angka SLA di F2.
DOOR_TO_ECG_TARGET_MINUTES = 10

#: Ambang IMT Asia-Pasifik (matriks §9b, S4-L2-02).
IMT_UNDERWEIGHT = 18.5
IMT_NORMAL_MAX = 22.9
IMT_OVERWEIGHT_MAX = 24.9
IMT_OBESITAS_I_MAX = 29.9

#: Ambang kategori tekanan darah. Krisis (>=180/120) dan hipotensi (S<90)
#: berangka pada sumber, sehingga tetap literal di sini. Batas normal vs
#: hipertensi derajat 1-2 TIDAK berangka pada sumber (AMBIGU-01) dan karena itu
#: bukan konstanta modul: nilainya dibaca dari konfigurasi lewat
#: ``pasien.clinical_thresholds`` (ADR-14), dengan default operasional 140/90.
KRISIS_SISTOLE = 180
KRISIS_DIASTOLE = 120
HIPOTENSI_SISTOLE = 90

#: Ambang alert TTV yang berangka pada matriks §9a. RR dan suhu sengaja tidak
#: punya ambang: sumber menyatakan "tidak ada ambang alert yang ditetapkan"
#: (S4-L1-04, S4-L1-06), jadi menambahkannya berarti mengarang aturan klinis.
TAKIKARDIA_NADI = 100
BRADIKARDIA_NADI = 50
HIPOKSIA_SPO2 = 92
NYERI_ALERT_NRS = 4


def hitung_map(sistole, diastole):
    """MAP = ``(S + 2D) / 3``; ``None`` bila salah satu tidak diukur."""
    if sistole is None or diastole is None:
        return None
    return round((sistole + 2 * diastole) / 3, 1)


def map_kategori(sistole, diastole):
    """Kategori tekanan darah: ``NORMAL``/``HIPERTENSI``/``KRISIS``/``HIPOTENSI``.

    Batas normal → hipertensi derajat 1–2 dibaca dari
    ``pasien.clinical_thresholds`` (ADR-14, default operasional 140/90); krisis
    dan hipotensi memakai angka yang bersumber dari matriks §9a/§9b.
    """
    if sistole is None or diastole is None:
        return ''
    if sistole >= KRISIS_SISTOLE or diastole >= KRISIS_DIASTOLE:
        return 'KRISIS'
    if sistole < HIPOTENSI_SISTOLE:
        return 'HIPOTENSI'
    ht_sistole, ht_diastole = hipertensi_thresholds()
    if sistole >= ht_sistole or diastole >= ht_diastole:
        return 'HIPERTENSI'
    return 'NORMAL'


def hitung_imt(berat, tinggi):
    """IMT = ``berat / (tinggi_m)^2``, dua desimal; ``None`` bila tidak lengkap.

    ``tinggi`` dalam sentimeter. Nilai nol/negatif dianggap tidak diukur —
    pembagian dengan nol tidak boleh menjadi 500 di layar.
    """
    if berat is None or tinggi is None:
        return None
    try:
        berat = float(berat)
        tinggi_m = float(tinggi) / 100
    except (TypeError, ValueError):
        return None
    if berat <= 0 or tinggi_m <= 0:
        return None
    return round(berat / (tinggi_m ** 2), 2)


def imt_kategori(imt):
    """Kategori IMT Asia-Pasifik (matriks §9b)."""
    if imt is None:
        return ''
    if imt < IMT_UNDERWEIGHT:
        return 'UNDERWEIGHT'
    if imt <= IMT_NORMAL_MAX:
        return 'NORMAL'
    if imt <= IMT_OVERWEIGHT_MAX:
        return 'OVERWEIGHT'
    if imt <= IMT_OBESITAS_I_MAX:
        return 'OBESITAS_I'
    return 'OBESITAS_II'

def indeks_brinkman(batang_per_hari, tahun):
    """Indeks Brinkman = ``batang/hari × lama merokok (tahun)``; angka mentah.

    Matriks (S3-L2-03) hanya menyebut **komponen input** — "estimasi batang/hari
    dan lama merokok untuk kalkulasi Indeks Brinkman" — dan tidak menuliskan
    rumus maupun batas klasifikasinya (AMBIGU-03). Perkalian ini adalah rumus
    yang dipakai rencana F3.2 sebagai kriteria terima (20 batang × 15 tahun →
    300; 5 × 4 → 20), bukan karangan modul ini.

    **Batas ringan/sedang/berat sengaja tidak ada di sini.** AMBIGU-03 belum
    ditutup Komite Medis, jadi fungsi ini mengembalikan angka mentah dan tidak
    pernah mengembalikan kategori. Menambah band di sini berarti mengarang
    klasifikasi klinis.

    ``None`` bila salah satu komponen tidak diisi; nilai negatif atau bukan
    angka juga ``None`` — input rusak tidak boleh menjadi angka bermakna.
    """
    if batang_per_hari is None or tahun is None:
        return None
    try:
        batang = float(batang_per_hari)
        lama = float(tahun)
    except (TypeError, ValueError):
        return None
    if batang < 0 or lama < 0:
        return None
    return round(batang * lama, 2)


def ttv_alerts(*, sistole=None, diastole=None, nadi=None, spo2=None, skala_nyeri=None):
    """Alert TTV dari satu tempat (matriks §9a).

    Mengembalikan daftar ``{'code', 'label', 'nilai'}`` terurut sesuai tabel
    sumber. Hanya ambang yang berangka pada sumber yang diterapkan; RR dan suhu
    tidak masuk karena sumber tidak menetapkan ambangnya (S4-L1-04, S4-L1-06).
    """
    alerts = []
    if nadi is not None and nadi > TAKIKARDIA_NADI:
        alerts.append({'code': 'TAKIKARDIA', 'label': f'Takikardia (nadi {nadi} bpm > {TAKIKARDIA_NADI})', 'nilai': nadi})
    if nadi is not None and nadi < BRADIKARDIA_NADI:
        alerts.append({'code': 'BRADIKARDIA', 'label': f'Bradikardia (nadi {nadi} bpm < {BRADIKARDIA_NADI})', 'nilai': nadi})
    if spo2 is not None and spo2 < HIPOKSIA_SPO2:
        alerts.append({'code': 'HIPOKSIA', 'label': f'Hipoksia (SpO2 {spo2}% < {HIPOKSIA_SPO2}%)', 'nilai': spo2})
    kategori = map_kategori(sistole, diastole)
    if kategori == 'KRISIS':
        alerts.append({'code': 'KRISIS_HIPERTENSI', 'label': f'Krisis hipertensi ({sistole}/{diastole} mmHg)', 'nilai': f'{sistole}/{diastole}'})
    elif kategori == 'HIPOTENSI':
        alerts.append({'code': 'HIPOTENSI', 'label': f'Hipotensi (sistole {sistole} mmHg < {HIPOTENSI_SISTOLE})', 'nilai': sistole})
    if skala_nyeri is not None and skala_nyeri >= NYERI_ALERT_NRS:
        alerts.append({'code': 'NYERI', 'label': f'Nyeri NRS {skala_nyeri} (≥ {NYERI_ALERT_NRS}): asesmen PQRST', 'nilai': skala_nyeri})
    return alerts


class KunjunganPasien(models.Model):
    JENIS_KUNJUNGAN = [
        ('IGD',   'Gawat Darurat (IGD)'),
        ('RAJAL', 'Rawat Jalan (Poliklinik)'),
        ('RANAP', 'Rawat Inap'),
    ]
    TIPE_PENJAMIN = [
        ('UMUM',    'Umum / Tunai'),
        ('BPJS',    'BPJS Kesehatan'),
        ('ASURANSI','Asuransi Swasta'),
        ('PERUSAHAAN','Perusahaan / Kerja Sama'),
    ]
    STATUS_KUNJUNGAN = [
        ('DAFTAR',    'Terdaftar'),
        ('TRIAGE',    'Triage (IGD)'),
        ('ASESMEN',   'Asesmen PPA'),
        ('PENUNJANG', 'Pemeriksaan Penunjang'),
        ('TINDAKAN',  'Tindakan & Resusitasi'),
        ('DISPOSISI', 'Keputusan Disposisi'),
        ('RANAP',     'Rawat Inap'),
        ('PULANG',    'Pulang'),
        ('RUJUK',     'Dirujuk Keluar'),
        ('MENINGGAL', 'Meninggal'),
        ('BATAL',     'Dibatalkan'),
    ]
    TRIAGE_CHOICES = [
        ('MERAH',  'Merah: Prioritas I (Kritis)'),
        ('KUNING', 'Kuning: Prioritas II (Urgent)'),
        ('HIJAU',  'Hijau: Prioritas III (Non-Urgent)'),
        ('HITAM',  'Hitam: Prioritas IV (Expectant)'),
    ]

    pasien          = models.ForeignKey(Pasien, on_delete=models.CASCADE, related_name='kunjungan')
    no_kunjungan    = models.CharField('No. Kunjungan', max_length=30, unique=True)
    jenis_kunjungan = models.CharField('Jenis Kunjungan', max_length=10, choices=JENIS_KUNJUNGAN)
    tanggal_masuk   = models.DateTimeField('Tanggal Masuk')
    tanggal_keluar  = models.DateTimeField('Tanggal Keluar', null=True, blank=True)
    dpjp            = models.CharField('DPJP', max_length=150, blank=True)
    poliklinik      = models.CharField('Poliklinik / Unit', max_length=100, blank=True)
    unit_kerja = models.ForeignKey(
        'akreditasi.UnitKerja',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='kunjungan_pasien',
        verbose_name='Unit Kerja Pelayanan',
    )
    bed             = models.ForeignKey(Bed, on_delete=models.SET_NULL, null=True, blank=True, related_name='kunjungan')
    penjamin        = models.CharField('Penjamin', max_length=10, choices=TIPE_PENJAMIN, default='UMUM')
    diagnosa_masuk  = models.CharField('Diagnosa Masuk (ICD-10)', max_length=300, blank=True)
    diagnosa_keluar = models.CharField('Diagnosa Keluar (ICD-10)', max_length=300, blank=True)
    triage          = models.CharField('Triage IGD', max_length=10, choices=TRIAGE_CHOICES, blank=True)
    status          = models.CharField('Status Kunjungan', max_length=15, choices=STATUS_KUNJUNGAN, default='DAFTAR')
    catatan_admisi  = models.TextField('Catatan Admisi', blank=True)
    general_consent = models.BooleanField('General Consent Ditandatangani', default=False)
    created_by      = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    # ── Discharge Planning H-1 ──
    discharge_planning_aktif   = models.BooleanField('Discharge Planning Aktif', default=False)
    discharge_planning_catatan = models.TextField('Catatan Discharge Planning', blank=True)
    discharge_planning_tgl     = models.DateField('Target Tanggal Pulang', null=True, blank=True)

    # ── SatuSehat Kemenkes Encounter ──
    satusehat_encounter_id = models.CharField('SatuSehat Encounter ID', max_length=64, blank=True, null=True)
    satusehat_status       = models.CharField('Status Sync SatuSehat', max_length=15,
                                choices=[('NOT_SYNCED','Belum Disinkronkan'),('SYNCED','Tersinkronisasi'),('FAILED','Gagal Sync')],
                                default='NOT_SYNCED')

    # ── Antrean & Status Klinis ──
    FLAG_KHUSUS_CHOICES = [
        ('NORMAL',   'Normal'),
        ('AMBULANS', 'Rujukan Ambulans'),
        ('KRITIS',   'Kondisi Kritis / Resusitasi'),
    ]
    STATUS_ANTREAN_CHOICES = [
        ('MENUNGGU',        'Menunggu'),
        ('DIPANGGIL',       'Dipanggil'),
        ('SEDANG_DILAYANI', 'Sedang Dilayani'),
        ('SELESAI',         'Selesai'),
    ]
    nomor_antrean   = models.CharField('No. Antrean', max_length=25, blank=True)
    flag_khusus     = models.CharField('Flag Kondisi Khusus', max_length=10, choices=FLAG_KHUSUS_CHOICES, default='NORMAL')
    status_antrean  = models.CharField('Status Antrean', max_length=20, choices=STATUS_ANTREAN_CHOICES, default='MENUNGGU')

    # ── APM & Online Booking ──
    kode_booking       = models.CharField('Kode Booking Antrean', max_length=30, blank=True, db_index=True)
    token_batal        = models.CharField('Token Pembatalan APM', max_length=64, blank=True, unique=True, null=True, db_index=True)
    estimasi_pelayanan = models.TimeField('Estimasi Waktu Pelayanan', null=True, blank=True)
    is_apm             = models.BooleanField('Daftar via Mandiri / APM', default=False)
    is_checkin         = models.BooleanField('Sudah Check-In di Kiosk', default=False)
    waktu_checkin      = models.DateTimeField('Waktu Check-In Kiosk', null=True, blank=True)
    is_noshow          = models.BooleanField('Tercatat No-Show', default=False)
    wa_notifikasi_sent = models.BooleanField('Notifikasi WA Terkirim', default=False)

    # ── APM-BPJS Multi-Kanal (PRD APM-BPJS revisi) ──
    SEP_MODE_CHOICES = [
        ('BELUM', 'Belum Diterbitkan'),
        ('LIVE', 'Terbit via VClaim'),
        ('SIMULASI', 'Simulasi (Kredensial Belum Ada)'),
        ('GAGAL', 'Gagal Terbit'),
    ]
    BIOMETRIK_STATUS_CHOICES = [
        ('TIDAK_WAJIB', 'Tidak Wajib Biometrik'),
        ('MENUNGGU', 'Menunggu Verifikasi Biometrik'),
        ('VALID', 'Biometrik Valid'),
        ('GAGAL', 'Biometrik Gagal'),
        ('ESKALASI', 'Eskalasi Helpdesk BPJS'),
    ]

    tanggal_kunjungan     = models.DateField('Tanggal Kunjungan (Booking)', null=True, blank=True, db_index=True)
    rujukan               = models.ForeignKey(
        'RujukanBpjs', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='kunjungan', verbose_name='Rujukan BPJS',
    )
    no_sep                = models.CharField('Nomor SEP', max_length=40, blank=True, db_index=True)
    sep_terbit_pada       = models.DateTimeField('SEP Terbit Pada', null=True, blank=True)
    sep_mode              = models.CharField('Mode Penerbitan SEP', max_length=10, choices=SEP_MODE_CHOICES, default='BELUM')
    no_referensi_antrean  = models.CharField('Kode Booking Antrean BPJS', max_length=40, blank=True)
    estimasi_versi        = models.PositiveSmallIntegerField('Versi Estimasi Waktu', default=0)
    delta_geser_menit     = models.SmallIntegerField('Delta Geser Jadwal (Menit)', default=0)
    biometrik_status      = models.CharField(
        'Status Biometrik', max_length=20, choices=BIOMETRIK_STATUS_CHOICES, default='TIDAK_WAJIB',
    )
    registrasi_mulai_at   = models.DateTimeField('Registrasi Mulai', null=True, blank=True)
    registrasi_selesai_at = models.DateTimeField('Registrasi Selesai', null=True, blank=True)

    # ── Tanda-Tanda Vital (TTV) ──
    ttv_sistole     = models.PositiveSmallIntegerField('Tekanan Darah Sistole (mmHg)', null=True, blank=True)
    ttv_diastole    = models.PositiveSmallIntegerField('Tekanan Darah Diastole (mmHg)', null=True, blank=True)
    ttv_nadi        = models.PositiveSmallIntegerField('Nadi (bpm)', null=True, blank=True)
    ttv_rr          = models.PositiveSmallIntegerField('Laju Napas / RR (x/menit)', null=True, blank=True)
    ttv_suhu        = models.DecimalField('Suhu (°C)', max_digits=4, decimal_places=1, null=True, blank=True)
    ttv_spo2        = models.PositiveSmallIntegerField('SpO2 (%)', null=True, blank=True)
    ttv_gcs         = models.CharField('Glasgow Coma Scale (GCS)', max_length=30, blank=True, help_text='Contoh: E4V5M6 (15) atau Somnolen')
    ttv_skala_nyeri = models.PositiveSmallIntegerField('Skala Nyeri (NRS 0-10)', null=True, blank=True, help_text='0 (Tidak Nyeri) s.d 10 (Sangat Hebat)')
    icd9_tindakan   = models.CharField('Tindakan Medis (ICD-9-CM)', max_length=300, blank=True)

    # ── Red flag kardiologi POLI-JANTUNG (F2.5, ADR-9) ──
    # Dua kolom ini satu-satunya kolom baru untuk jalur rajal jantung, dan
    # keduanya ada karena di-query: banner antrean dirender per baris tanpa
    # join workflow, dan door-to-ECG diagregasi lintas kunjungan. Nilai langkah
    # lain tinggal di ``IgdAssessmentWorkflow.draft_payload``.
    RED_FLAG_CHOICES = [
        ('ANGINA', 'Nyeri Dada Khas Angina (Suspek SKA)'),
        ('SESAK_BERAT', 'Sesak Napas Berat / Orthopnea / Edema Paru'),
        ('SINKOP', 'Sinkop / Presinkop'),
        ('PALPITASI_INSTABIL', 'Palpitasi dengan Hemodinamik Tidak Stabil'),
    ]
    #: Kode red flag yang memulai jam door-to-ECG <= 10 menit (matriks §7).
    RED_FLAG_DOOR_TO_ECG = ('ANGINA', 'SESAK_BERAT')

    red_flag_kardio = models.CharField(
        'Red Flag Kardiovaskular', max_length=40, blank=True, default='',
        choices=[('', 'Tidak Ada Red Flags')] + RED_FLAG_CHOICES,
        help_text='Kode red flag langkah 2; label diambil dari choices.',
    )
    red_flag_at = models.DateTimeField(
        'Waktu Skrining Red Flag', null=True, blank=True, db_index=True,
        help_text='Stempel waktu saat red flag pemicu door-to-ECG dipilih.',
    )

    # ── Asesmen Awal IGD (Revisi 02 & Formulir Standar 3.09) ──
    keadaan_umum        = models.CharField('Keadaan Umum', max_length=30, blank=True, help_text='Baik / Sedang / Lemah / Buruk')
    kesadaran           = models.CharField('Tingkat Kesadaran', max_length=30, blank=True, help_text='Compos Mentis / Apatis / Somnolen / Sopor / Koma')
    nyeri_karakteristik = models.CharField('Karakteristik Nyeri', max_length=50, blank=True, help_text='Tumpul / Tajam/Tusuk / Terbakar / Denyut / Hilang-Timbul')
    fungsional_adl      = models.CharField('Aktivitas Sehari-hari (ADL)', max_length=50, blank=True, help_text='Mandiri / Bantuan Parsial / Ketergantungan Total')
    fisik_head_to_toe   = models.JSONField('Pemeriksaan Fisik Head-To-Toe (Standar 3.09)', default=dict, blank=True)

    anamnesis_rps          = models.TextField('Riwayat Penyakit Sekarang (RPS)', blank=True)
    anamnesis_rpd          = models.TextField('Riwayat Penyakit Dahulu (RPD)', blank=True)
    anamnesis_rpk          = models.TextField('Riwayat Penyakit Keluarga (RPK)', blank=True)
    anamnesis_obat         = models.TextField('Riwayat Pengobatan / Obat Saat Ini', blank=True)
    fisik_airway           = models.TextField('Airway Assessment', blank=True)
    fisik_breathing        = models.TextField('Breathing Assessment', blank=True)
    fisik_circulation      = models.TextField('Circulation Assessment', blank=True)
    fisik_disability       = models.TextField('Disability Assessment (Neuro)', blank=True)
    fisik_exposure         = models.TextField('Exposure / Environmental', blank=True)
    status_psikososial     = models.TextField('Status Psikologis & Sosial-Ekonomi', blank=True)
    status_spiritual       = models.TextField('Status Spiritual & Budaya', blank=True)
    skrining_alergi_status = models.CharField('Hasil Skrining Alergi', max_length=20, blank=True,
        choices=[('BELUM', 'Belum dikaji'), ('TIDAK_DIKETAHUI', 'Tidak diketahui'), ('TIDAK_ADA', 'Tidak ada alergi menurut anamnesis'), ('ADA', 'Ada alergi')])
    alergi_asesmen = models.TextField('Alergi pada Episode Ini', blank=True)
    hambatan_edukasi = models.TextField('Hambatan Edukasi', blank=True)
    skrining_gizi_detail = models.JSONField('Jawaban MST', default=dict, blank=True)
    fisik_lokalis = models.TextField('Status Lokalis', blank=True)
    penanda_anatomi = models.JSONField('Penanda Anatomi', default=list, blank=True)
    evaluasi_respon_terapi = models.TextField('Respons Terapi / Evaluasi Akhir', blank=True)
    diagnosis_mode = models.CharField('Sumber Diagnosis', max_length=8, default='MANUAL', choices=[('MANUAL','Manual'),('MASTER','Master'),('AI','Bantuan AI')])
    diagnosis_provenance = models.JSONField(default=dict, blank=True)
    skrining_jatuh_skor    = models.PositiveSmallIntegerField('Skor Risiko Jatuh', null=True, blank=True)
    skrining_jatuh_grade   = models.CharField('Grade Risiko Jatuh', max_length=20, blank=True, help_text='RENDAH / SEDANG / TINGGI')
    skrining_gizi_mst      = models.PositiveSmallIntegerField('Skor Skrining Gizi (MST)', null=True, blank=True)
    skrining_jatuh_detail  = models.JSONField('Detail Skrining Jatuh (Morse)', default=dict, blank=True)

    # ── Diagnosis Keperawatan 3S (SDKI / SLKI / SIKI) ──
    diagnosa_keperawatan_sdki   = models.TextField('Diagnosis Keperawatan (SDKI)', blank=True, help_text='Contoh: D.0077 - Nyeri Akut')
    luaran_keperawatan_slki     = models.TextField('Luaran Keperawatan (SLKI)', blank=True, help_text='Contoh: L.08066 - Tingkat Nyeri Menurun')
    intervensi_keperawatan_siki = models.TextField('Intervensi Keperawatan (SIKI)', blank=True, help_text='Contoh: I.08238 - Manajemen Nyeri')

    # ── Rujukan & Konsultasi ──
    sisrute_rs_tujuan = models.CharField('RS Tujuan Rujukan (SISRUTE)', max_length=200, blank=True)
    sisrute_alasan    = models.TextField('Alasan Rujukan Eksternal', blank=True)
    konsul_ke_poli    = models.CharField('Konsul ke Poliklinik', max_length=100, blank=True)
    konsul_catatan    = models.TextField('Catatan Konsultasi Internal', blank=True)

    # ── Meninggal Dunia ──
    waktu_kematian    = models.DateTimeField('Waktu Kematian', null=True, blank=True)
    penyebab_kematian = models.TextField('Penyebab Kematian', blank=True)

    # ── Asesmen Medis Awal IGD — Revisi Formulir ARIMA (sesuai dokumen ARIMA 2026) ──

    CARA_DATANG_CHOICES = [
        ('SENDIRI',  'Sendiri / Keluarga'),
        ('RUJUKAN',  'Rujukan (RS / Puskesmas / Klinik)'),
        ('AMBULANS', 'Ambulans'),
        ('POLISI',   'Polisi'),
    ]
    TRIASE_KATEGORI_CHOICES = [
        ('KATEGORI_1', 'Kategori 1'),
        ('KATEGORI_2', 'Kategori 2'),
        ('KATEGORI_3', 'Kategori 3'),
        ('KATEGORI_4', 'Kategori 4'),
        ('KATEGORI_5', 'Kategori 5 — bukan penetapan DOA'),
    ]
    KONDISI_AKHIR_CHOICES = [
        ('MEMBAIK',    'Membaik'),
        ('STABIL',     'Stabil'),
        ('MEMBURUK',   'Memburuk'),
        ('MENINGGAL',  'Meninggal (DOA / Di IGD)'),
    ]
    DISPOSISI_CHOICES = [
        ('RAWAT_INAP', 'Rawat Inap'),
        ('RAWAT_JALAN','Rawat Jalan / Pulang'),
        ('RUJUK',      'Rujuk ke RS Lain'),
        ('PAPS',       'Pulang Atas Permintaan Sendiri (PAPS)'),
        ('KONSUL',     'Konsultasi Poli — Tetap IGD'),
        ('TRANSFER',   'Transfer Layanan ke Poli'),
        ('MENINGGAL',  'Meninggal'),
    ]

    # I. Data Waktu & Response Time
    cara_datang             = models.CharField('Cara Datang', max_length=15, choices=CARA_DATANG_CHOICES, blank=True)
    waktu_asesmen_dokter    = models.CharField('Waktu Asesmen Dokter (WIB)', max_length=10, blank=True)
    waktu_disposisi         = models.CharField('Waktu Keputusan Disposisi (WIB)', max_length=10, blank=True)

    # II. Triase ATS / ESI Level
    triase_skala = models.CharField('Sistem Triase', max_length=10, blank=True,
                                   choices=[('ATS', 'ATS'), ('ESI', 'ESI'), ('WARNA', 'Warna operasional')])
    triase_kategori         = models.CharField('Kategori pada Sistem Triase Terpilih', max_length=15, choices=TRIASE_KATEGORI_CHOICES, blank=True)

    # III. Primary Survey — GCS detail, Tanda Vital Kualifikasi
    gcs_e                   = models.PositiveSmallIntegerField('GCS E (Eyes)', null=True, blank=True)
    gcs_v                   = models.PositiveSmallIntegerField('GCS V (Verbal)', null=True, blank=True)
    gcs_m                   = models.PositiveSmallIntegerField('GCS M (Motor)', null=True, blank=True)
    suhu_lokasi             = models.CharField('Lokasi Pengukuran Suhu', max_length=20, blank=True, help_text='Aksila / Oral / Rectal')
    nadi_kekuatan           = models.CharField('Kekuatan Nadi', max_length=15, blank=True, help_text='Kuat / Lemah')
    nadi_irama              = models.CharField('Irama Nadi', max_length=15, blank=True, help_text='Reguler / Ireguler')
    pernapasan_pola         = models.CharField('Pola Pernapasan', max_length=20, blank=True, help_text='Spontan / Adekuat / Takipnea')
    spo2_alat               = models.CharField('SpO2 via Alat', max_length=30, blank=True, help_text='Udara Bebas / Nasal Kanul / NRM')
    skala_nyeri_sifat       = models.CharField('Sifat Nyeri', max_length=30, blank=True, help_text='Akut / Kronis / Hilang Timbul / Menusuk / Panas')
    metode_risiko_jatuh     = models.CharField('Metode Skrining Risiko Jatuh', max_length=30, blank=True, help_text='Morse Fall Scale / Humpty Dumpty / Get Up and Go')

    # IV. Asesmen Psikososiospiritual
    status_emosional        = models.CharField('Status Emosional', max_length=30, blank=True, help_text='Kooperatif / Cemas / Agresif / Depresi')
    hambatan_komunikasi     = models.CharField('Hambatan Komunikasi', max_length=60, blank=True)
    kebutuhan_spiritual     = models.CharField('Kebutuhan Edukasi / Spiritual', max_length=100, blank=True)

    # V. Anamnesis — RPD Checklist (JSON list: ['HT', 'DM', 'Asma', ...])
    rpd_checklist           = models.JSONField('RPD Checklist (HT, DM, Asma, Jantung, ...)', default=list, blank=True)

    # VI. Secondary Survey — Pemeriksaan Fisik Lengkap (JSON per organ)
    secondary_survey_detail = models.JSONField('Secondary Survey Detail (Mata, THT, Kepala-Leher, Thorax, Abdomen, Ekstremitas)', default=dict, blank=True)

    # VII. Pemeriksaan Penunjang
    penunjang_radiologi_checklist  = models.JSONField('Radiologi Checklist (Thorax, CT, USG, X-Ray ...)', default=list, blank=True)
    penunjang_ekg                  = models.CharField('Hasil EKG', max_length=100, blank=True)
    penunjang_hasil_kritis         = models.TextField('Hasil Kritis Penunjang', blank=True)

    # VIII–IX. Diagnosis & Tatalaksana
    tatalaksana_resusitasi         = models.TextField('Resusitasi / Stabilisasi', blank=True)
    tatalaksana_terapi             = models.TextField('Terapi Farmakologi IGD', blank=True)
    tatalaksana_tindakan_check     = models.JSONField('Tindakan Medis IGD (Checklist)', default=list, blank=True)

    # X. Disposisi & Handover SBAR
    disposisi_kondisi_akhir        = models.CharField('Kondisi Akhir IGD', max_length=15, choices=KONDISI_AKHIR_CHOICES, blank=True)
    disposisi_tindak_lanjut        = models.CharField('Tindak Lanjut Disposisi', max_length=15, choices=DISPOSISI_CHOICES, blank=True)
    disposisi_ruang_rawat          = models.CharField('Ruang Rawat Inap / DPJP', max_length=200, blank=True)
    disposisi_kontrol_poli         = models.CharField('Kontrol Poli (Rawat Jalan)', max_length=100, blank=True)
    disposisi_kontrol_tgl          = models.CharField('Tanggal Kontrol', max_length=20, blank=True)
    disposisi_rujuk_rs             = models.CharField('RS Tujuan Rujukan', max_length=200, blank=True)
    disposisi_rujuk_alasan         = models.TextField('Alasan Rujukan', blank=True)
    sbar_situation                 = models.TextField('SBAR — Situation', blank=True)
    sbar_background                = models.TextField('SBAR — Background', blank=True)
    sbar_assessment                = models.TextField('SBAR — Assessment', blank=True)
    sbar_recommendation            = models.TextField('SBAR — Recommendation', blank=True)
    petugas_handover_perawat       = models.CharField('Nama Perawat Handover', max_length=150, blank=True)
    petugas_handover_jam           = models.CharField('Jam Handover Perawat', max_length=10, blank=True)
    petugas_handover_dokter        = models.CharField('Nama Dokter IGD / DPJP', max_length=150, blank=True)
    petugas_handover_dokter_jam    = models.CharField('Jam TTD Dokter IGD', max_length=10, blank=True)
    asesmen_catatan_waktu          = models.TextField('Catatan / Penyesuaian Waktu Pelayanan', blank=True)

    class Meta:
        verbose_name = 'Kunjungan Pasien'
        verbose_name_plural = 'Kunjungan Pasien'
        ordering = ['-tanggal_masuk']
        constraints = [
            models.UniqueConstraint(
                fields=['no_sep'],
                condition=models.Q(no_sep__gt=''),
                name='uniq_sep_per_visit',
            ),
        ]

    def __str__(self):
        return f'[{self.no_kunjungan}] {self.pasien.nama_lengkap} ({self.get_jenis_kunjungan_display()})'

    @property
    def poliklinik_label(self):
        """Nama poliklinik yang enak dibaca.

        Field ``poliklinik`` sengaja tanpa ``choices`` supaya unit non-poli
        (mis. IGD) tetap bisa disimpan, jadi ``get_poliklinik_display()``
        mengembalikan kode mentah. Properti ini yang dipakai template.
        """
        return dict(POLIKLINIK_CHOICES).get(self.poliklinik, self.poliklinik)

    @property
    def lama_rawat(self):
        """Length of Stay dalam hari."""
        from django.utils import timezone
        end = self.tanggal_keluar or timezone.now()
        delta = end - self.tanggal_masuk
        return max(delta.days, 1)

    @property
    def is_aktif(self):
        return self.status not in ('PULANG', 'RUJUK', 'MENINGGAL')

    @property
    def bed_aktif(self):
        """Bed yang benar-benar ditempati pasien sekarang, atau ``None``.

        Hanya kunjungan rawat inap yang punya lokasi bed: ``bed_id`` saja tidak
        cukup, karena penempatan yang belum selesai (atau data lama) bisa
        meninggalkan bed terpasang pada kunjungan IGD/rajal yang belum — atau
        tidak pernah — diadmisikan. Setiap jalur yang mengadmisikan ke bangsal
        menandai kunjungannya ``RANAP`` (``BookingKamar.checkin``,
        ``admit_to_ranap``), jadi kedua penanda ini adalah invariannya.
        """
        if self.bed_id and (self.jenis_kunjungan == 'RANAP' or self.status == 'RANAP'):
            return self.bed
        return None

    @property
    def is_asesmen_awal_lengkap(self):
        """Compliance check: anamnesis, ABCDE airway / head-to-toe, diagnosis medis, AND diagnosis keperawatan 3S."""
        has_fisik = bool(
            self.fisik_airway.strip()
            or (self.fisik_head_to_toe and isinstance(self.fisik_head_to_toe, dict) and self.fisik_head_to_toe.get('kepala_leher', '').strip())
        )
        return bool(
            self.anamnesis_rps.strip()
            and has_fisik
            and self.diagnosa_masuk.strip()
            and self.diagnosa_keperawatan_sdki.strip()
        )

    @property
    def status_ep_ringkas(self):
        from django.db.models import Q
        from klinis.models import AturanEpAsesmen
        workflow = getattr(self, 'igd_workflow', None)
        line = workflow.service_line if workflow is not None else ''
        rules = set(
            AturanEpAsesmen.objects
            .filter(Q(layanan='') | Q(layanan=line), wajib=True)
            .values_list('sub_standard', flat=True)
        )
        if not rules:
            return '-'
        rows = self.korelasi_ep.select_related('standard_item')
        terpenuhi = {r.standard_item.sub_standard for r in rows if r.status == 'TERPENUHI'}
        if rules <= terpenuhi:
            return 'TERPENUHI'
        return 'SEBAGIAN' if terpenuhi & rules else 'BELUM'

    # ── Nilai turunan kardiologi POLI-JANTUNG (F2, ADR-6) ──
    # Dihitung, tidak disimpan: formula/ambang dapat berubah dan angka historis
    # tetap terbaca dari snapshot revisi final.

    @property
    def map_value(self):
        """Mean arterial pressure ``(S + 2D) / 3``, atau ``None``."""
        return hitung_map(self.ttv_sistole, self.ttv_diastole)

    @property
    def map_kategori(self):
        """Kategori tekanan darah untuk MAP (lihat ``map_kategori``)."""
        return map_kategori(self.ttv_sistole, self.ttv_diastole)

    def ttv_alerts(self):
        """Alert TTV episode ini — pembungkus ``ttv_alerts`` modul."""
        return ttv_alerts(
            sistole=self.ttv_sistole, diastole=self.ttv_diastole,
            nadi=self.ttv_nadi, spo2=self.ttv_spo2, skala_nyeri=self.ttv_skala_nyeri,
        )

    def door_to_ecg_indicator(self):
        """Indikator door-to-ECG <= 10 menit (F2.6, matriks §7)."""
        if self.red_flag_at is None:
            return None
        ekg = self.order_penunjang.filter(jenis='EKG').order_by('created_at', 'pk').first()
        if ekg is None:
            return {
                'red_flag_at': self.red_flag_at, 'ekg_at': None,
                'minutes': None, 'status': 'BELUM',
            }
        minutes = (ekg.created_at - self.red_flag_at).total_seconds() / 60
        return {
            'red_flag_at': self.red_flag_at, 'ekg_at': ekg.created_at,
            'minutes': round(minutes, 1),
            'status': 'PATUH' if minutes <= DOOR_TO_ECG_TARGET_MINUTES else 'TERLAMBAT',
        }

    @property
    def news_score(self):
        return self.hitung_news_score()[0]

    @property
    def news_category(self):
        return self.hitung_news_score()[1]

    def hitung_news_score(self):
        """
        National Early Warning Score (NEWS-2) from 5 TTV parameters.
        Returns: (int score, str category) — ('NORMAL'|'RENDAH'|'SEDANG'|'TINGGI').
        Gracefully handles None/missing values by treating them as 0 score.
        """
        score = 0
        # Respiratory Rate (RR)
        rr = self.ttv_rr
        if rr is not None:
            if rr <= 8 or rr >= 25:
                score += 3
            elif 21 <= rr <= 24:
                score += 2
            elif 9 <= rr <= 11:
                score += 1
        # SpO2 (saturation)
        spo2 = self.ttv_spo2
        if spo2 is not None:
            if spo2 <= 91:
                score += 3
            elif 92 <= spo2 <= 93:
                score += 2
            elif 94 <= spo2 <= 95:
                score += 1
        # Systolic BP
        bp = self.ttv_sistole
        if bp is not None:
            if bp <= 90 or bp >= 220:
                score += 3
            elif 91 <= bp <= 100:
                score += 2
            elif 101 <= bp <= 110:
                score += 1
        # Heart Rate (Pulse)
        hr = self.ttv_nadi
        if hr is not None:
            if hr <= 40 or hr >= 131:
                score += 3
            elif 111 <= hr <= 130:
                score += 2
            elif (41 <= hr <= 50) or (91 <= hr <= 110):
                score += 1
        # Temperature
        temp = self.ttv_suhu
        if temp is not None:
            if temp <= 35.0:
                score += 3
            elif temp >= 39.1:
                score += 2
            elif (35.1 <= temp <= 36.0) or (38.1 <= temp <= 39.0):
                score += 1
        if score == 0:
            category = 'NORMAL'
        elif score <= 4:
            category = 'RENDAH'
        elif score <= 6:
            category = 'SEDANG'
        else:
            category = 'TINGGI'
        return score, category

    def admit_to_ranap(self, bed, dpjp=None, catatan=''):
        """Transfer / admit patient to Inpatient (RANAP) and lock the bed."""
        from django.db import transaction
        with transaction.atomic():
            if bed.status != 'TERSEDIA':
                raise ValueError(f"Bed {bed} sedang berstatus {bed.get_status_display()}, tidak dapat ditempati.")
            self.jenis_kunjungan = 'RANAP'
            self.status = 'RANAP'
            self.bed = bed
            if dpjp:
                self.dpjp = dpjp
            if catatan:
                self.catatan_admisi = f"{self.catatan_admisi}\n[Admisi Ranap] {catatan}".strip()
            self.save()
            bed.status = 'TERISI'
            bed.save()

    def discharge_patient(self, kondisi='MEMBAIK', resume='', user=None, tanggal=None, edukasi='', obat='', kontrol=None):
        """Discharge patient, release bed to sterilisation, and create DischargeRecord."""
        from django.utils import timezone
        from django.db import transaction
        with transaction.atomic():
            tgl = tanggal or timezone.now()
            self.status = 'PULANG'
            self.tanggal_keluar = tgl
            old_bed = self.bed
            self.bed = None
            self.save()
            if old_bed:
                old_bed.status = 'STERILISASI'
                old_bed.save()
            total = sum(b.subtotal for b in self.billing.all())
            DischargeRecord.objects.update_or_create(
                kunjungan=self,
                defaults={
                    'tanggal_discharge': tgl,
                    'kondisi_pulang':    kondisi,
                    'resume_medis':      resume or 'Pelayanan selesai.',
                    'edukasi_pulang':    edukasi,
                    'obat_pulang':       obat,
                    'jadwal_kontrol':    kontrol,
                    'total_tagihan':     total,
                    'status_clearance':  'CLEARANCE',
                    'dibuat_oleh':       user,
                }
            )

    def save(self, *args, **kwargs):
        if not self.tanggal_kunjungan and self.tanggal_masuk:
            masuk = self.tanggal_masuk
            if isinstance(masuk, datetime.datetime):
                self.tanggal_kunjungan = (
                    masuk.date() if timezone.is_naive(masuk) else timezone.localtime(masuk).date()
                )
            elif isinstance(masuk, datetime.date):
                self.tanggal_kunjungan = masuk
            elif isinstance(masuk, str):
                from django.utils.dateparse import parse_date, parse_datetime

                terurai = parse_datetime(masuk) or parse_date(masuk)
                if isinstance(terurai, datetime.datetime):
                    self.tanggal_kunjungan = terurai.date()
                elif isinstance(terurai, datetime.date):
                    self.tanggal_kunjungan = terurai
        if self.jenis_kunjungan == 'IGD':
            self.poliklinik = 'IGD'
            if not self.unit_kerja_id or getattr(self.unit_kerja, 'code', None) != 'IGD':
                from akreditasi.models import UnitKerja
                igd_unit = UnitKerja.objects.filter(code='IGD').first()
                if igd_unit:
                    self.unit_kerja = igd_unit
        elif not self.unit_kerja_id:
            if self.bed and getattr(self.bed, 'ruangan', None) and getattr(self.bed.ruangan, 'unit_kerja', None):
                self.unit_kerja = self.bed.ruangan.unit_kerja
            elif self.jenis_kunjungan == 'RAJAL':
                # Mode RME poli jantung ditentukan dari unit kerja; tanpa stempel
                # ini kunjungan kiosk hanya mendapat aksi antrean lama.
                from akreditasi.layanan_unit import unit_poli_jantung_untuk
                self.unit_kerja = unit_poli_jantung_untuk(self.poliklinik)
            elif self.jenis_kunjungan:
                from akreditasi.models import UnitKerja
                from .unit_scope import DEFAULT_UNIT_BY_JENIS
                code = DEFAULT_UNIT_BY_JENIS.get(self.jenis_kunjungan)
                if code:
                    unit = UnitKerja.objects.filter(code__iexact=code).first()
                    if unit:
                        self.unit_kerja = unit
        super().save(*args, **kwargs)


# ── 4. Asesmen Risiko Klinis ─────────────────────────────────────────────────

class AsesmenRisikoKlinis(models.Model):
    JENIS_ASESMEN = [
        ('JATUH_MORSE',    'Risiko Jatuh — Morse Fall Scale (Dewasa)'),
        ('JATUH_HUMPTY',   'Risiko Jatuh — Humpty Dumpty (Anak)'),
        ('NYERI',          'Asesmen Nyeri (NRS/VAS)'),
        ('NUTRISI',        'Asesmen Nutrisi (MNA/NRS-2002)'),
        ('PPI',            'Pencegahan Infeksi (PPI Bundle)'),
        ('ALERGI',         'Asesmen Alergi'),
    ]
    GRADE = [
        ('RENDAH',   'Rendah'),
        ('SEDANG',   'Sedang'),
        ('TINGGI',   'Tinggi'),
        ('SANGAT_TINGGI', 'Sangat Tinggi'),
    ]

    kunjungan    = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='asesmen_risiko')
    jenis        = models.CharField('Jenis Asesmen', max_length=20, choices=JENIS_ASESMEN)
    skor         = models.IntegerField('Skor', default=0)
    grade        = models.CharField('Grade Risiko', max_length=15, choices=GRADE, blank=True)
    temuan       = models.TextField('Temuan / Detail Asesmen', blank=True)
    intervensi   = models.TextField('Intervensi yang Dilakukan', blank=True)
    dinilai_oleh = models.CharField('Dinilai Oleh', max_length=150, blank=True)
    tanggal      = models.DateTimeField('Tanggal Asesmen', auto_now_add=True)

    class Meta:
        verbose_name = 'Asesmen Risiko Klinis'
        verbose_name_plural = 'Asesmen Risiko Klinis'
        ordering = ['-tanggal']

    def __str__(self):
        return f'{self.get_jenis_display()} — {self.kunjungan.pasien.nama_lengkap} ({self.grade})'


# ── 5. CPPT (Catatan Perkembangan Pasien Terintegrasi) ───────────────────────

class CPPT(models.Model):
    format_code = models.CharField(max_length=9, choices=[('SOAP','SOAP'),('ADIME','ADIME'),('SPIRITUAL','Spiritual')], default='SOAP')
    structured_content = models.JSONField(default=dict, blank=True)
    professional_snapshot = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    status = models.CharField(max_length=6, choices=[('LEGACY','Historis'),('DRAFT','Draft'),('SIGNED','Ditandatangani')], default='LEGACY')
    version = models.PositiveIntegerField(default=1)
    recorded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    source_action = models.OneToOneField('pasien.TindakanAsesmen', null=True, blank=True, on_delete=models.PROTECT, related_name='professional_note')
    PROFESI = [
        ('DOKTER',   'Dokter / DPJP'),
        ('PERAWAT',  'Perawat'),
        ('FARMASI',  'Farmasi / Apoteker'),
        ('GIZI',     'Gizi / Dietisien'),
        ('REHAB',    'Rehabilitasi Medik'),
        ('BIDAN',    'Bidan'),
        ('LAINNYA',  'PPA Lainnya'),
    ]

    kunjungan      = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='cppt')
    profesi        = models.CharField('Profesi PPA', max_length=10, choices=PROFESI)
    nama_ppa       = models.CharField('Nama PPA', max_length=200)
    tanggal        = models.DateTimeField('Tanggal & Jam')
    subjektif      = models.TextField('S — Subjektif (Keluhan)')
    objektif       = models.TextField('O — Objektif (Pemeriksaan)')
    asesmen        = models.TextField('A — Asesmen (Diagnosa)')
    plan           = models.TextField('P — Plan (Rencana)')
    verifikasi_dpjp = models.BooleanField('Terverifikasi DPJP', default=False)
    #: F6.4 (S9-L1-05/S9-L1-08): goresan tanda tangan pada kanvas TTE, disimpan
    #: sebagai data URL PNG/JPEG. Bukan PIN dan bukan biometrik — kanvas +
    #: konfirmasi kredensial penanda tangan. ``ttd_hash`` adalah SHA-256 atas
    #: byte gambar sehingga isi tanda tangan dapat dibuktikan tidak berubah.
    ttd_image = models.TextField('Gambar TTE', blank=True, default='')
    ttd_hash = models.CharField('SHA-256 gambar TTE', max_length=64, blank=True, default='')
    #: F6.5: batas verifikasi DPJP (waktu tanda tangan + 24 jam). Status
    #: TERLAMBAT **tidak** disimpan — ia dihitung dari kolom ini dibanding
    #: ``VerifikasiCppt.performed_at`` (lihat ``professional_cppt.verification_state``).
    verifikasi_due_at = models.DateTimeField('Batas verifikasi DPJP', null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='cppt_authored')
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'CPPT'
        verbose_name_plural = 'CPPT (Catatan Perkembangan Pasien)'
        ordering = ['-tanggal']

    def __str__(self):
        return f'CPPT [{self.get_profesi_display()}] — {self.kunjungan.pasien.nama_lengkap} {self.tanggal.strftime("%d/%m/%Y %H:%M")}'

    def save(self,*args,**kwargs):
        controlled=kwargs.pop('professional_update',False)
        if self.pk and not controlled and type(self).objects.filter(pk=self.pk,status='SIGNED').exists():
            raise ValidationError('CPPT bertanda tangan hanya dapat dikoreksi melalui revisi.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        if self.status!='LEGACY':
            raise ValidationError('CPPT profesional dipertahankan sebagai riwayat.')
        return super().delete(*args,**kwargs)


# ── 6. Billing ───────────────────────────────────────────────────────────────

class BillingItem(models.Model):
    is_void = models.BooleanField(default=False)
    professional_price_snapshot = models.JSONField(default=dict,blank=True,encoder=DjangoJSONEncoder)
    KATEGORI = [
        ('JASA_MEDIS',  'Jasa Medis / Tindakan'),
        ('OBAT',        'Obat & BMHP'),
        ('LAB',         'Laboratorium'),
        ('RADIOLOGI',   'Radiologi / Imaging'),
        ('KAMAR',       'Biaya Kamar / Akomodasi'),
        ('ADMIN',       'Administrasi'),
        ('LAINNYA',     'Lainnya'),
    ]

    SUMBER = [('MANUAL', 'Input Manual'), ('ASESMEN', 'Otomatis dari Asesmen'), ('FARMASI','Farmasi'), ('PROFESI','Pelaksanaan profesional'),
              # F4.0: satu sumber per asal penulisan otomatis. Sebelum ini kedua
              # penulis memakai 'ASESMEN' dan saling menyapu baris satu sama lain.
              ('TINDAKAN', 'Turunan Baris Tindakan'), ('PENUNJANG', 'Turunan Order Penunjang')]

    kunjungan  = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='billing')
    kategori   = models.CharField('Kategori', max_length=15, choices=KATEGORI)
    nama_item  = models.CharField('Nama Item', max_length=200)
    kuantitas  = models.DecimalField('Kuantitas', max_digits=8, decimal_places=2, default=1)
    harga_satuan = models.DecimalField('Harga Satuan (Rp)', max_digits=12, decimal_places=2, default=0)
    kode_icd   = models.CharField('Kode ICD-10/9-CM', max_length=20, blank=True)
    sumber     = models.CharField('Sumber', max_length=10, choices=SUMBER, default='MANUAL')
    tanggal    = models.DateTimeField('Tanggal', auto_now_add=True)
    dicatat_oleh = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'Billing Item'
        verbose_name_plural = 'Billing Pasien'
        ordering = ['-tanggal']

    def __str__(self):
        return f'{self.nama_item} — {self.kunjungan.pasien.nama_lengkap}'

    @property
    def subtotal(self):
        return Decimal('0') if self.is_void else (self.kuantitas * self.harga_satuan).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)

    def save(self,*args,**kwargs):
        controlled=kwargs.pop('professional_update',False)
        if self.pk:
            original=type(self).objects.get(pk=self.pk)
            if original.professional_price_snapshot and not controlled:
                raise ValidationError('Tagihan profesional hanya dapat dikoreksi melalui void beralasan.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        if self.professional_price_snapshot:
            raise ValidationError('Tagihan profesional dipertahankan sebagai riwayat.')
        # F6.7: baris yang ditulis kode (tindakan/penunjang/pelaksanaan
        # profesional) adalah bukti penagihan. Koreksi hanya lewat
        # ``PembatalanTagihan``; penghapusan langsung ditolak. Penulis yang
        # memiliki barisnya (rekonsiliasi ``sync_billing_tindakan``,
        # ``penunjang_billing.release_order``) memakai queryset delete yang
        # tidak melewati metode ini.
        if self.sumber in ('TINDAKAN','PENUNJANG','PROFESI') and not kwargs.pop('reconcile',False):
            raise ValidationError('Tagihan otomatis tidak boleh dihapus; gunakan pembatalan beralasan.')
        return super().delete(*args,**kwargs)


# ── 7. Discharge / Pulang ────────────────────────────────────────────────────

class DischargeRecord(models.Model):
    KONDISI_PULANG = [
        ('MEMBAIK',    'Kondisi Membaik'),
        ('SEMBUH',     'Sembuh'),
        ('APS',        'Atas Permintaan Sendiri (APS)'),
        ('RUJUK',      'Dirujuk ke RS Lain'),
        ('MENINGGAL',  'Meninggal'),
    ]
    STATUS_CLEARANCE = [
        ('PROSES',    'Proses Verifikasi'),
        ('CLEARANCE', 'Clearance / Bebas Administrasi'),
    ]

    kunjungan         = models.OneToOneField(KunjunganPasien, on_delete=models.CASCADE, related_name='discharge')
    tanggal_discharge = models.DateTimeField('Tanggal Discharge')
    kondisi_pulang    = models.CharField('Kondisi Saat Pulang', max_length=15, choices=KONDISI_PULANG)
    resume_medis      = models.TextField('Resume Medis (Discharge Summary)')
    edukasi_pulang    = models.TextField('Edukasi & Instruksi Pulang', blank=True)
    obat_pulang       = models.TextField('Obat Pulang', blank=True)
    jadwal_kontrol    = models.DateField('Jadwal Kontrol Ulang', null=True, blank=True)
    total_tagihan     = models.DecimalField('Total Tagihan (Rp)', max_digits=14, decimal_places=2, default=0)
    status_clearance  = models.CharField('Status Clearance', max_length=15, choices=STATUS_CLEARANCE, default='PROSES')
    dibuat_oleh       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at        = models.DateTimeField(auto_now_add=True)

    # ── PAPS (Pulang Atas Permintaan Sendiri) ──
    paps_alasan       = models.TextField('Alasan PAPS', blank=True)
    paps_nama_penolak = models.CharField('Nama Pasien / Keluarga Penolak', max_length=150, blank=True)

    # ── SKDP (Surat Keterangan Dalam Perawatan) ──
    skdp_nomor        = models.CharField('Nomor SKDP', max_length=50, blank=True)
    skdp_diagnosa     = models.CharField('Diagnosa SKDP', max_length=250, blank=True)
    skdp_terapi       = models.TextField('Rencana Terapi Lanjutan', blank=True)

    class Meta:
        verbose_name = 'Discharge Record'
        verbose_name_plural = 'Discharge Records'

    def __str__(self):
        return f'Discharge [{self.kunjungan.pasien.nama_lengkap}] {self.tanggal_discharge.strftime("%d/%m/%Y")}'


# ── 7b. Order Penunjang (Laboratorium & Radiologi) ───────────────────────────

class OrderPenunjang(models.Model):
    catalogue_item = models.ForeignKey('klinis.ItemPenunjang', null=True, blank=True, on_delete=models.PROTECT)
    catalogue_snapshot = models.JSONField(default=dict, blank=True)
    batch_id = models.UUIDField(null=True, blank=True)
    preparation = models.JSONField(default=dict, blank=True)
    diagnosis = models.ForeignKey('DiagnosisKunjungan', null=True, blank=True, on_delete=models.PROTECT)
    ordered_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    destination = models.ForeignKey('akreditasi.UnitKerja', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    JENIS_CHOICES = [
        ('LAB',       'Laboratorium'),
        ('RADIOLOGI', 'Radiologi / Imaging'),
        ('EKG',       'Elektrokardiografi'),
        ('LAINNYA',   'Penunjang Lainnya'),
    ]
    PRIORITAS_CHOICES = [
        ('CITO',  'CITO / Segera'),
        ('RUTIN', 'Rutin'),
    ]
    STATUS_CHOICES = [
        ('DRAFT',    'Draft — belum dikirim'),
        ('DIPROSES', 'Diproses / Dalam Pemeriksaan'),
        ('SELESAI',  'Selesai / Hasil Tersedia'),
        ('BATAL',    'Dibatalkan'),
    ]
    #: Transisi status yang sah (ADR-5). Status yang sama selalu sah — koreksi
    #: hasil tidak berpindah status. Mundur dari SELESAI ditolak; koreksi hasil
    #: selesai hanya lewat alasan koreksi, bukan transisi status.
    STATUS_TRANSITIONS = {
        'DRAFT':    ('DIPROSES', 'BATAL'),
        'DIPROSES': ('SELESAI', 'BATAL'),
        'SELESAI':  (),
        'BATAL':    (),
    }

    kunjungan         = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='order_penunjang')
    jenis             = models.CharField('Jenis Penunjang', max_length=15, choices=JENIS_CHOICES)
    nama_pemeriksaan  = models.CharField('Nama Pemeriksaan / Tindakan', max_length=255)
    catatan_klinis    = models.TextField('Catatan Klinis / Indikasi', blank=True)
    prioritas         = models.CharField('Prioritas', max_length=10, choices=PRIORITAS_CHOICES, default='RUTIN')
    status            = models.CharField('Status Order', max_length=15, choices=STATUS_CHOICES, default='DIPROSES')
    dokter_pengirim        = models.CharField('Dokter Pengirim', max_length=150, blank=True)
    hasil_pemeriksaan      = models.TextField('Hasil Pemeriksaan', blank=True)
    #: F4.3 (S7-L1-02/S7-L1-04): interpretasi klinis dan LVEF disimpan terpisah
    #: dari status. Status menjawab "sudah selesai atau belum"; kolom ini
    #: menjawab "apa maknanya". Menggabungkan keduanya membuat hasil yang sudah
    #: terbaca tidak dapat dibedakan dari order yang belum dikerjakan.
    interpretasi           = models.TextField('Interpretasi Klinis', blank=True)
    lvef                   = models.PositiveSmallIntegerField(
        'LVEF (%)', null=True, blank=True,
        help_text='Fraksi ejeksi ventrikel kiri, persen (0–100).')
    result_recorded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    result_recorded_at = models.DateTimeField(null=True, blank=True)
    is_critical_value      = models.BooleanField('Critical Value Alert', default=False)
    critical_value_catatan = models.CharField('Catatan Nilai Kritis', max_length=200, blank=True)
    #: F4.4 (S7-L1-05, SKP 2/PP): jejak pelaporan nilai kritis. Jam temuan dan
    #: jam lapor dipisah karena SLA diukur di antara keduanya; penerima dan
    #: read-back membuktikan laporan benar-benar diterima dan dipahami.
    critical_found_at      = models.DateTimeField('Jam Temuan Nilai Kritis', null=True, blank=True)
    critical_reported_at   = models.DateTimeField('Jam Lapor ke DPJP', null=True, blank=True)
    critical_reported_to   = models.CharField('Penerima Laporan', max_length=150, blank=True)
    #: Log SKP 2 Poli Bedah (dokumen v2.3 Langkah 7): nama pelapor dan instruksi DPJP.
    critical_reporter      = models.CharField('Nama Pelapor (Unit)', max_length=150, blank=True)
    critical_instruction   = models.TextField('Instruksi Tindak Lanjut DPJP', blank=True)
    critical_readback_at   = models.DateTimeField('Jam Read-back', null=True, blank=True)
    critical_readback_by   = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name='+',
        verbose_name='Verifikator Read-back')
    critical_ack_at        = models.DateTimeField('Jam Diakui DPJP', null=True, blank=True)
    critical_ack_by        = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name='+',
        verbose_name='DPJP Pengakui')
    #: Task 6.1: tindak lanjut eskalasi nilai kritis (dokter jaga atau Kepala Unit
    #: Bedah). Hanya mencatat siapa dan kapan; bukan instruksi klinis.
    critical_followup_at   = models.DateTimeField('Jam Tindak Lanjut Eskalasi', null=True, blank=True)
    critical_followup_by   = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name='+',
        verbose_name='Pencatat Tindak Lanjut Eskalasi')
    parameter_list         = models.JSONField('Daftar Parameter Pemeriksaan', default=list, blank=True)
    kondisi_sampel         = models.CharField('Kondisi Sampel', max_length=30, blank=True, help_text='Puasa / Tidak Puasa / Hamil')
    #: F4.6: tautan tagihan order. Satu order paling banyak satu baris; PROTECT
    #: menahan penghapusan baris tagihan yang sudah menjadi bukti penagihan.
    billing_item           = models.OneToOneField(
        'BillingItem', null=True, blank=True, on_delete=models.PROTECT, related_name='order_penunjang')
    #: Task 5.4 (Poli Bedah): order di luar katalog atau hasil luar yang dibawa
    #: pasien. Keduanya tidak pernah ditagih; hasil luar bukan hasil lab RS.
    TUJUAN_EKSTERNAL_CHOICES = [('LAB_LUAR', 'Lab Luar'), ('RS_LAIN', 'RS Lain')]
    non_katalog            = models.BooleanField('Order Non-Katalog', default=False)
    hasil_eksternal        = models.BooleanField('Hasil Eksternal', default=False)
    tujuan_eksternal       = models.CharField('Tujuan Eksternal', max_length=10, blank=True,
                                              choices=TUJUAN_EKSTERNAL_CHOICES)
    asal_eksternal         = models.CharField('Asal Hasil Eksternal', max_length=200, blank=True)
    tanggal_hasil_luar     = models.DateField('Tanggal Hasil Luar', null=True, blank=True)
    ringkasan_hasil_luar   = models.TextField('Ringkasan Hasil Luar', blank=True)
    lampiran_eksternal     = models.ForeignKey(
        'LampiranAsesmen', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    #: Task 7.3 (Poli Bedah): order pra-kontrol. Sebelum tanggal ini order tidak tampil
    #: di daftar kerja unit penunjang dan tidak ditagih; ditagih saat hasil dicatat.
    tanggal_rencana        = models.DateField('Tanggal Rencana Pemeriksaan', null=True, blank=True)
    #: Langkah 7 Poli Bedah: kapan unit pelaksana menerima sampel atau pasien.
    diterima_at            = models.DateTimeField('Diterima Unit', null=True, blank=True)
    diterima_oleh          = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    created_at             = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Order Penunjang'
        verbose_name_plural = 'Order Penunjang (Lab / Radiologi)'
        ordering = ['-created_at']

    def __str__(self):
        return f'[{self.get_jenis_display()}] {self.nama_pemeriksaan} — {self.kunjungan.pasien.nama_lengkap}'

    def can_transition_to(self, new_status):
        """True bila status boleh berpindah ke ``new_status`` (ADR-5).

        Status yang sama selalu sah. Selain itu hanya transisi pada
        ``STATUS_TRANSITIONS`` — jadi ``SELESAI → DIPROSES`` ditolak.
        """
        if new_status == self.status:
            return True
        return new_status in self.STATUS_TRANSITIONS.get(self.status, ())

    #: Batas waktu pelaporan nilai kritis ke DPJP (S7-L1-05, menit).
    CRITICAL_REPORT_SLA_MINUTES = 30

    @property
    def critical_sla_menit(self):
        """Selisih jam temuan → jam lapor dalam menit, atau ``None``.

        ``None`` berarti SLA belum dapat dinilai: bukan nilai kritis, atau
        salah satu jam belum dicatat. Tidak pernah mengembalikan 0 sebagai
        pengganti "belum ada".
        """
        if not self.is_critical_value:
            return None
        if self.critical_found_at is None or self.critical_reported_at is None:
            return None
        return int((self.critical_reported_at - self.critical_found_at).total_seconds() // 60)

    @property
    def critical_sla_status(self):
        """``PATUH`` / ``TERLAMBAT`` / ``None`` untuk laporan nilai kritis."""
        menit = self.critical_sla_menit
        if menit is None:
            return None
        return 'PATUH' if menit <= self.CRITICAL_REPORT_SLA_MINUTES else 'TERLAMBAT'

    @property
    def critical_reporting_missing(self):
        """Nama kolom pelaporan kritis yang masih kosong (F4.4)."""
        required = {
            'critical_found_at': self.critical_found_at,
            'critical_reported_at': self.critical_reported_at,
            'critical_reported_to': (self.critical_reported_to or '').strip(),
            'critical_readback_at': self.critical_readback_at,
            'critical_readback_by': self.critical_readback_by_id,
        }
        return [name for name, value in required.items() if not value]

class UsulanOrderPenunjang(models.Model):
    """Usulan order penunjang dari perawat Poli Bedah yang menunggu keputusan DPJP."""
    STATUS_CHOICES = [('MENUNGGU', 'Menunggu DPJP'), ('DISETUJUI', 'Disetujui'), ('DITOLAK', 'Ditolak')]

    kunjungan = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='usulan_penunjang')
    item = models.ForeignKey('klinis.ItemPenunjang', on_delete=models.PROTECT, related_name='+')
    prioritas = models.CharField(max_length=10, choices=OrderPenunjang.PRIORITAS_CHOICES, default='RUTIN')
    indikasi = models.TextField(max_length=4000)
    persiapan = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='MENUNGGU')
    diusulkan_oleh = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    diusulkan_at = models.DateTimeField(auto_now_add=True)
    diputus_oleh = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    diputus_at = models.DateTimeField(null=True, blank=True)
    alasan = models.CharField(max_length=500, blank=True)
    order = models.OneToOneField(OrderPenunjang, null=True, blank=True, on_delete=models.RESTRICT,
                                 related_name='usulan')

    class Meta:
        verbose_name = 'Usulan Order Penunjang'
        verbose_name_plural = 'Usulan Order Penunjang'
        ordering = ['pk']

    def __str__(self):
        return f'Usulan #{self.pk} ({self.get_status_display()})'


# ── 8. E-Prescribing & Farmasi ────────────────────────────────────────────────

class ResepElektronik(models.Model):
    version = models.PositiveIntegerField(default=0)
    serving_unit = models.ForeignKey('akreditasi.UnitKerja', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    submitted_snapshot = models.JSONField(default=dict, blank=True)
    policy_version = models.CharField(max_length=100, blank=True)
    financial_pending = models.BooleanField(default=False)
    STATUS_RESEP = [
        ('DRAFT',       'Draft Dokter'),
        ('DIKIRIM',     'Terkirim ke Farmasi'),
        ('DISPENSING',  'Sedang Diracik / Dispensing'),
        ('SELESAI',     'Selesai & Diserahkan'),
        ('BATAL',       'Dibatalkan'),
    ]
    JENIS_RESEP = [
        ('RAWAT_INAP',  'Rawat Inap (Depo Ranap)'),
        ('RAWAT_JALAN', 'Rawat Jalan (Depo Rajal)'),
        ('IGD',         'IGD Cito'),
        ('PULANG',      'Obat Pulang / Discharge'),
    ]

    no_resep         = models.CharField('No. Resep', max_length=30, unique=True)
    kunjungan        = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='resep_list')
    dokter_peresep   = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='resep_dibuat')
    tanggal_resep    = models.DateTimeField('Waktu Dibuat', auto_now_add=True)
    jenis_resep      = models.CharField('Jenis Resep', max_length=15, choices=JENIS_RESEP, default='RAWAT_INAP')
    status           = models.CharField('Status Farmasi', max_length=15, choices=STATUS_RESEP, default='DIKIRIM')
    catatan_dokter   = models.CharField('Catatan Dokter / Iter', max_length=250, blank=True)
    catatan_apoteker = models.CharField('Catatan / Telaah Apoteker', max_length=250, blank=True)
    apoteker         = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='resep_diproses')
    waktu_selesai    = models.DateTimeField('Waktu Selesai Penyerahan', null=True, blank=True)

    class Meta:
        verbose_name = 'Resep Elektronik'
        verbose_name_plural = 'Resep Elektronik (Farmasi)'
        ordering = ['-tanggal_resep']

    def __str__(self):
        return f'{self.no_resep} — {self.kunjungan.pasien.nama_lengkap} ({self.get_status_display()})'

    @property
    def total_biaya(self):
        return sum((item.subtotal for item in self.items.all() if item.subtotal is not None), 0)


class ResepDetail(models.Model):
    product = models.ForeignKey('klinis.ProdukFarmasi', null=True, blank=True, on_delete=models.PROTECT)
    product_snapshot = models.JSONField(default=dict, blank=True)
    regimen = models.JSONField(default=dict, blank=True)
    quantity_decimal = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    reference_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quantity_reason = models.TextField(blank=True)
    kind = models.CharField(max_length=8, blank=True)
    billing_item = models.OneToOneField('BillingItem', null=True, blank=True, on_delete=models.PROTECT, related_name='prescription_detail')
    BENTUK_SEDIAAN = [
        ('TABLET',  'Tablet / Kaplet'),
        ('KAPSUL',  'Kapsul'),
        ('SIRUP',   'Sirup / Suspensi'),
        ('INJEKSI', 'Injeksi / Ampul / Vial'),
        ('INFUS',   'Cairan Infus'),
        ('SALEP',   'Salep / Krim / Tetes'),
        ('PUYER',   'Puyer / Racikan'),
    ]

    resep          = models.ForeignKey(ResepElektronik, on_delete=models.CASCADE, related_name='items')
    nama_obat      = models.CharField('Nama Obat / Alkes', max_length=150)
    bentuk_sediaan = models.CharField('Bentuk', max_length=10, choices=BENTUK_SEDIAAN, default='TABLET')
    dosis          = models.CharField('Dosis', max_length=50, help_text='Contoh: 500 mg, 1 gr, 100 ml')
    aturan_pakai   = models.CharField('Signa / Aturan Pakai', max_length=100, help_text='Contoh: 3x1 tablet sesudah makan')
    jumlah         = models.PositiveIntegerField('Jumlah', default=1)
    harga_satuan   = models.DecimalField('Harga Satuan (Rp)', max_digits=12, decimal_places=2, default=0)
    catatan_khusus = models.CharField('Catatan Khusus (Sebelum/Sesudah Makan, dll)', max_length=150, blank=True)

    class Meta:
        verbose_name = 'Detail Obat Resep'
        verbose_name_plural = 'Detail Obat Resep'

    def __str__(self):
        return f'{self.nama_obat} ({self.aturan_pakai}) x {self.jumlah}'

    @property
    def subtotal(self):
        if self.product_id:
            return self.quantity_decimal * self.reference_price if self.quantity_decimal is not None and self.reference_price is not None else None
        return self.jumlah * self.harga_satuan


# ── 10. Pemesanan Kamar (Bed Booking) ────────────────────────────────────────

class BookingKamar(models.Model):
    STATUS_BOOKING = [
        ('BOOKED',  'Dipesan (Menunggu Check-in)'),
        ('CHECKIN', 'Sudah Masuk Kamar'),
        ('BATAL',   'Dibatalkan'),
        ('EXPIRED', 'Kedaluwarsa'),
    ]

    nomor_booking = models.CharField('Nomor Booking', max_length=30, unique=True)
    pasien        = models.ForeignKey(Pasien, on_delete=models.CASCADE, related_name='room_bookings')
    kunjungan     = models.ForeignKey('KunjunganPasien', on_delete=models.SET_NULL, null=True, blank=True, related_name='room_bookings')
    bed           = models.ForeignKey(Bed, on_delete=models.CASCADE, related_name='bookings')
    waktu_booking = models.DateTimeField('Waktu Pesan', auto_now_add=True)
    batas_waktu   = models.DateTimeField('Batas Waktu Tunggu')
    status        = models.CharField('Status Booking', max_length=15, choices=STATUS_BOOKING, default='BOOKED')
    catatan       = models.TextField('Catatan / Indikasi', blank=True)
    alasan_batal  = models.TextField('Alasan Pembatalan', blank=True)
    petugas       = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'Pemesanan Kamar (Booking Bed)'
        verbose_name_plural = 'Pemesanan Kamar (Booking Bed)'
        ordering = ['-waktu_booking']

    def __str__(self):
        return f'{self.nomor_booking} - {self.pasien.nama_lengkap} -> {self.bed}'

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new and self.status == 'BOOKED':
            self.bed.status = 'DIBOOKING'
            self.bed.save(update_fields=['status'])

    def batalkan(self, alasan=''):
        self.status = 'BATAL'
        self.alasan_batal = alasan
        self.save(update_fields=['status', 'alasan_batal'])
        if self.bed.status == 'DIBOOKING':
            self.bed.status = 'TERSEDIA'
            self.bed.save(update_fields=['status'])

    def checkin(self):
        self.status = 'CHECKIN'
        self.save(update_fields=['status'])
        self.bed.status = 'TERISI'
        self.bed.save(update_fields=['status'])
        if self.kunjungan:
            self.kunjungan.bed = self.bed
            self.kunjungan.jenis_kunjungan = 'RANAP'
            self.kunjungan.status = 'RANAP'
            self.kunjungan.save(update_fields=['bed', 'jenis_kunjungan', 'status'])


# ── 11. General Consent Rawat Inap (STARKES HPK) ───────────────────────────

class GeneralConsentRawatInap(models.Model):
    HUBUNGAN_CHOICES = [
        ('DIRI_SENDIRI', 'Diri Sendiri (Pasien)'),
        ('SUAMI_ISTRI',  'Suami / Istri'),
        ('ORANG_TUA',    'Orang Tua / Ayah / Ibu'),
        ('ANAK',         'Anak Kandung'),
        ('SAUDARA',      'Saudara Kandung'),
        ('WALI',         'Wali / Penanggung Jawab Lainnya'),
    ]

    JAMINAN_CHOICES = [
        ('BPJS',     'BPJS Kesehatan / KIS'),
        ('UMUM',     'Biaya Pribadi (Umum / Tunai)'),
        ('ASURANSI', 'Asuransi Swasta / Perusahaan'),
    ]

    kunjungan                  = models.OneToOneField('KunjunganPasien', on_delete=models.CASCADE, related_name='general_consent_doc')
    nama_pj                    = models.CharField('Nama Penanggung Jawab / Wali', max_length=150)
    nik_pj                     = models.CharField('NIK Penanggung Jawab', max_length=20)
    hubungan                   = models.CharField('Hubungan dengan Pasien', max_length=20, choices=HUBUNGAN_CHOICES)
    telepon_pj                 = models.CharField('Nomor Telepon / WhatsApp', max_length=25)
    alamat_pj                  = models.TextField('Alamat Lengkap')

    # STARKES HPK Consent Checkboxes
    setuju_perawatan_umum      = models.BooleanField('Persetujuan Tindakan & Perawatan Medis Umum', default=True)
    setuju_pelepasan_informasi = models.BooleanField('Persetujuan Pelepasan Informasi Medis & Privasi', default=True)
    setuju_tata_tertib         = models.BooleanField('Persetujuan Tata Tertib Rawat Inap & Jam Besuk', default=True)
    nama_anggota_akses_info    = models.TextField('Nama Anggota Keluarga yang Diberi Akses Informasi', blank=True, help_text='Daftar nama keluarga yang diperbolehkan menerima informasi perkembangan medis pasien.')

    # Billing & Financial Responsibility
    jaminan_biaya              = models.CharField('Penjamin / Penanggung Biaya', max_length=15, choices=JAMINAN_CHOICES, default='BPJS')
    pernyataan_selisih_biaya   = models.BooleanField('Setuju Ketentuan Selisih Biaya (Bila Naik Kelas)', default=True)

    waktu_persetujuan          = models.DateTimeField('Waktu Persetujuan', auto_now_add=True)
    petugas_saksi              = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'General Consent Rawat Inap'
        verbose_name_plural = 'General Consent Rawat Inap'

    def __str__(self):
        return f'General Consent Ranap - {self.kunjungan.pasien.nama_lengkap} (Wali: {self.nama_pj})'

    @property
    def is_lengkap(self):
        return bool(self.nama_pj and self.nik_pj and self.setuju_perawatan_umum and self.setuju_pelepasan_informasi)


# ── 10. Jadwal Dinus & Logbook Staf Pendaftaran/Admisi ───────────────────────

class JadwalDinusAdmission(models.Model):
    """Pencatatan shift dinas petugas loket pendaftaran & admisi."""
    SHIFT_CHOICES = [
        ('PAGI', 'Pagi (07:00 - 14:00)'),
        ('SIANG', 'Siang (14:00 - 21:00)'),
        ('MALAM', 'Malam (21:00 - 07:00)'),
    ]
    STATUS_KEHADIRAN_CHOICES = [
        ('HADIR', 'Hadir'),
        ('IZIN', 'Izin'),
        ('SAKIT', 'Sakit'),
        ('ALPHA', 'Alpha'),
    ]
    petugas = models.ForeignKey(User, on_delete=models.CASCADE, related_name='jadwal_admission')
    tanggal = models.DateField('Tanggal Dinus')
    shift = models.CharField('Shift Kerja', max_length=10, choices=SHIFT_CHOICES)
    status_kehadiran = models.CharField('Status Kehadiran', max_length=12, choices=STATUS_KEHADIRAN_CHOICES, default='HADIR')
    catatan = models.CharField('Catatan', max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Jadwal Dinus Pendaftaran'
        verbose_name_plural = 'Jadwal Dinus Pendaftaran'
        ordering = ['-tanggal', 'shift']

    def __str__(self):
        return f'{self.petugas.username} — {self.tanggal:%Y-%m-%d} {self.get_shift_display()}'


class LogbookHarianAdmission(models.Model):
    """Logbook akuntabilitas kinerja harian dan kendala staf loket pendaftaran."""
    petugas = models.ForeignKey(User, on_delete=models.CASCADE, related_name='logbook_admission')
    tanggal = models.DateField('Tanggal Catatan', default=timezone.localdate)
    jam_aktivitas = models.TimeField('Jam Aktivitas', auto_now_add=True)
    kegiatan = models.TextField('Uraian Kegiatan Pelayanan')
    kendala = models.TextField('Kendala Operasional', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Logbook Harian Pendaftaran'
        verbose_name_plural = 'Logbook Harian Pendaftaran'
        ordering = ['-tanggal', '-jam_aktivitas']

    def __str__(self):
        return f'{self.petugas.username} {self.tanggal:%Y-%m-%d}: {self.kegiatan[:60]}'


# ── 12. Korelasi EP Akreditasi & Lampiran Asesmen ──────────────────────────────

class KorelasiEpAsesmen(models.Model):
    STATUS = [
        ('TERPENUHI', 'Terpenuhi'),
        ('BELUM',     'Belum Terpenuhi'),
        ('NA',        'Tidak Berlaku'),
    ]
    kunjungan     = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='korelasi_ep')
    standard_item = models.ForeignKey('akreditasi.StandardItem', on_delete=models.CASCADE, related_name='korelasi_asesmen')
    status        = models.CharField('Status Pemenuhan', max_length=12, choices=STATUS, default='BELUM')
    catatan       = models.TextField('Catatan Verifikasi / Bukti', blank=True)
    diverifikasi_oleh = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='verifikasi_ep_asesmen')
    diverifikasi_pada = models.DateTimeField('Waktu Verifikasi', null=True, blank=True)

    class Meta:
        verbose_name = 'Korelasi EP Asesmen'
        verbose_name_plural = 'Korelasi EP Asesmen'
        unique_together = [('kunjungan', 'standard_item')]

    def __str__(self):
        return f'{self.kunjungan.no_kunjungan} — {self.standard_item.sub_standard} ({self.get_status_display()})'


class LampiranAsesmen(models.Model):
    JENIS = [
        ('ASESMEN',   'Dokumen Asesmen'),
        ('PENUNJANG', 'Hasil Penunjang'),
        ('RUJUKAN',   'Surat Rujukan'),
        ('LAINNYA',   'Lainnya'),
    ]
    FASE = [
        ('PRA_TINDAKAN',   'Foto Pra-Tindakan'),
        ('PASCA_TINDAKAN', 'Foto Pasca-Tindakan'),
        ('PENUNJANG_LUAR', 'Hasil Penunjang Luar'),
        ('LAINNYA',        'Lainnya'),
    ]
    kunjungan     = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='lampiran_asesmen')
    order         = models.ForeignKey('OrderPenunjang', null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name='lampiran', verbose_name='Order Penunjang')
    jenis         = models.CharField('Jenis Lampiran', max_length=12, choices=JENIS, default='ASESMEN')
    file          = models.FileField('File Dokumen', upload_to='asesmen/%Y/%m/')
    nama_asli     = models.CharField('Nama Asli File', max_length=255)
    ukuran        = models.PositiveIntegerField('Ukuran File (bytes)', default=0)
    diunggah_oleh = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='unggah_lampiran_asesmen')
    diunggah_pada = models.DateTimeField('Waktu Unggah', auto_now_add=True)
    fase          = models.CharField('Fase klinis', max_length=16, choices=FASE, blank=True, default='')
    judul         = models.CharField('Judul dokumen', max_length=255, blank=True, default='')

    class Meta:
        verbose_name = 'Lampiran Asesmen'
        verbose_name_plural = 'Lampiran Asesmen'
        ordering = ['-diunggah_pada']

    def __str__(self):
        return f'{self.nama_asli} ({self.kunjungan.no_kunjungan})'


# ── 13. Baris Tindakan Asesmen (tarif editable + EP per item) ─────────────────

class TindakanAsesmen(models.Model):
    professional_service = models.ForeignKey('klinis.LayananProfesional',null=True,blank=True,on_delete=models.PROTECT)
    professional_snapshot = models.JSONField(default=dict,blank=True,encoder=DjangoJSONEncoder)
    price_snapshot = models.JSONField(default=dict,blank=True,encoder=DjangoJSONEncoder)
    financial_status = models.CharField(max_length=7,blank=True,choices=[('POSTED','Ditagihkan'),('FREE','Gratis disetujui'),('PENDING','Tarif belum ditetapkan'),('VOID','Tagihan dibatalkan')])
    lokasi_anatomis = models.CharField(max_length=200, blank=True)
    catatan_klinis = models.TextField(blank=True)
    recorded_at = models.DateTimeField(null=True, blank=True)
    assistance_provenance = models.JSONField(default=dict, blank=True)
    JENIS = [
        ('ICD9', 'ICD-9-CM'),
        ('SIKI', 'SIKI'),
        ('BEBAS', 'Manual / Bebas'),
    ]
    SUMBER = [
        ('MASTER', 'Master'),
        ('SARAN', 'Saran Sistem'),
        ('MANUAL', 'Input Manual'),
        ('AI', 'Bantuan AI yang Diterima'),
    ]
    EP_STATUS = [
        ('TERPENUHI', 'Terpenuhi'),
        ('BELUM', 'Belum Lengkap'),
        ('NA', 'Tidak Berlaku'),
    ]

    kunjungan   = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='tindakan_asesmen')
    urutan      = models.PositiveIntegerField('Urutan', default=1)
    jenis       = models.CharField('Jenis Tindakan', max_length=6, choices=JENIS, default='ICD9')
    icd9        = models.ForeignKey('klinis.MasterIcd9', null=True, blank=True,
                                    on_delete=models.PROTECT, related_name='tindakan_asesmen')
    siki        = models.ForeignKey('klinis.SikiIntervensi', null=True, blank=True,
                                    on_delete=models.PROTECT, related_name='tindakan_asesmen')
    kode        = models.CharField('Kode Tindakan', max_length=20, blank=True)
    nama        = models.CharField('Nama Tindakan (dapat diedit)', max_length=200)
    sumber_data = models.CharField('Sumber Data', max_length=8, choices=SUMBER, default='MANUAL')
    tarif_acuan = models.DecimalField('Tarif Acuan Master (Rp)', max_digits=12, decimal_places=2,
                                      null=True, blank=True)
    tarif       = models.DecimalField('Tarif Final / Override (Rp)', max_digits=12, decimal_places=2,
                                      null=True, blank=True)
    catatan_tarif = models.TextField('Catatan Perubahan Tarif', blank=True)
    standard_item = models.ForeignKey('akreditasi.StandardItem', null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name='tindakan_asesmen')
    ep_status     = models.CharField('Status EP', max_length=12, choices=EP_STATUS, default='BELUM')
    ep_catatan    = models.TextField('Catatan Bukti EP', blank=True)
    billing_item  = models.OneToOneField(BillingItem, null=True, blank=True,
                                         on_delete=models.SET_NULL, related_name='tindakan_asesmen')
    execution_status = models.CharField(max_length=10, default='LEGACY', choices=[('LEGACY','Historis'),('PLANNED','Direncanakan'),('PERFORMED','Dilaksanakan'),('CANCELLED','Dibatalkan')])
    execution_team = models.CharField(max_length=12, blank=True, choices=[('MEDIS','Medis'),('KEPERAWATAN','Keperawatan'),('LAIN','Nakes Lain')])
    tarif_penjamin = models.CharField(max_length=10, blank=True)
    quantity = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    performed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    performed_at = models.DateTimeField(null=True, blank=True)
    execution_cppt = models.ForeignKey(CPPT, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    diubah_oleh   = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name='tindakan_asesmen_diubah')
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Tindakan Asesmen'
        verbose_name_plural = 'Tindakan Asesmen'
        unique_together = [('kunjungan', 'urutan')]
        ordering = ['urutan']

    def __str__(self):
        return f'{self.kode} {self.nama} ({self.kunjungan.no_kunjungan})'

    @property
    def tarif_efektif(self):
        """Override bila diisi, jika tidak tarif acuan master. None = belum ditetapkan."""
        return self.tarif if self.tarif is not None else self.tarif_acuan

    @property
    def ep_lengkap(self):
        return self.standard_item_id is None or self.ep_status in ('TERPENUHI', 'NA')

    def save(self,*args,**kwargs):
        controlled=kwargs.pop('professional_update',False)
        if self.pk and not controlled and type(self).objects.filter(pk=self.pk,execution_status='PERFORMED',professional_service__isnull=False).exists():
            raise ValidationError('Pelaksanaan profesional tidak dapat ditimpa melalui writer umum.')
        return super().save(*args,**kwargs)


# ── 12. Anjungan Pendaftaran Mandiri (APM) & Antrean Online ──────────────────

class DiagnosisKunjungan(models.Model):
    kunjungan = models.ForeignKey(KunjunganPasien, on_delete=models.PROTECT, related_name='diagnoses')
    icd10 = models.ForeignKey('klinis.MasterIcd10', null=True, blank=True, on_delete=models.PROTECT)
    kode = models.CharField(max_length=10, blank=True)
    nama = models.CharField(max_length=2000)
    mode = models.CharField(max_length=6, choices=[('MANUAL', 'Manual'), ('MASTER', 'Master'), ('AI', 'AI')])
    ranah = models.CharField(
        max_length=12,
        choices=[('MEDIS', 'Medis'), ('KEPERAWATAN', 'Keperawatan'), ('GIZI', 'Gizi'), ('FARMASI', 'Farmasi'),
                 ('FISIOTERAPI', 'Fisioterapi'), ('PSIKOLOGI', 'Psikologi'), ('ROHANI', 'Rohaniawan')],
        default='MEDIS',
    )
    is_primary = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    provenance = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['pk']
        constraints = [models.UniqueConstraint(fields=['kunjungan'], condition=models.Q(active=True, is_primary=True), name='unique_active_primary_diagnosis')]


from .professional_care_models import CpptRevision, PenugasanDpjpEpisode, VerifikasiCppt, PembatalanTagihan


class IgdAssessmentWorkflow(models.Model):
    """Mesin asesmen berversi untuk satu episode.

    Nama model tetap ``Igd*`` karena warisan historis (ADR-1): sejak F1 model ini
    melayani dua jalur layanan yang dibedakan oleh ``service_line`` —
    ``IGD`` (perilaku lama, byte-identik) dan ``RAJAL_JANTUNG`` (rawat jalan
    kardiologi, nilai langkah disimpan di ``draft_payload`` sesuai ADR-9).
    """
    SERVICE_LINES = [('IGD', 'Gawat Darurat'), ('RAJAL_JANTUNG', 'Rawat Jalan Jantung')]
    signatures = models.JSONField(default=dict, blank=True)
    exemptions = models.JSONField(default=dict, blank=True)
    kunjungan = models.OneToOneField(KunjunganPasien, on_delete=models.PROTECT, related_name='igd_workflow')
    origin_unit = models.ForeignKey('akreditasi.UnitKerja', null=True, on_delete=models.PROTECT)
    service_line = models.CharField(max_length=20, choices=SERVICE_LINES, default='IGD')
    schema_key = models.CharField(max_length=40, blank=True, default='')
    draft_payload = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    status = models.CharField(max_length=5, choices=[('DRAFT', 'Draft'), ('FINAL', 'Final')], default='DRAFT')
    version = models.PositiveIntegerField(default=0)
    last_step = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(11)])
    schema_version = models.PositiveSmallIntegerField(default=1)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)
    finalized_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    finalized_at = models.DateTimeField(null=True, blank=True)


class IgdVitalObservation(models.Model):
    workflow = models.ForeignKey(IgdAssessmentWorkflow, on_delete=models.PROTECT, related_name='observations')
    phase = models.CharField(max_length=10, choices=[('INITIAL', 'Awal'), ('EVALUATION', 'Evaluasi')])
    observed_at = models.DateTimeField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    data = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    corrects = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ['observed_at', 'pk']

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('Observasi tidak dapat ditimpa; catat pengukuran/koreksi baru.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Riwayat observasi tidak dapat dihapus.')


class IgdAssessmentRevision(models.Model):
    workflow = models.ForeignKey(IgdAssessmentWorkflow, on_delete=models.PROTECT, related_name='revisions')
    revision = models.PositiveIntegerField()
    snapshot = models.JSONField(encoder=DjangoJSONEncoder)
    reason = models.TextField(blank=True)
    signed_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    signed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['workflow', 'revision'], name='unique_igd_signed_revision')]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('Revisi bertanda tangan tidak dapat ditimpa.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Revisi bertanda tangan tidak dapat dihapus.')


class IgdWorkflowAction(models.Model):
    workflow = models.ForeignKey(IgdAssessmentWorkflow, on_delete=models.PROTECT, related_name='actions')
    request_id = models.UUIDField()
    operation = models.CharField(max_length=30)
    digest = models.CharField(max_length=64)
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    result = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['workflow', 'request_id'], name='unique_igd_action_request')]


class AntreanHarianCounter(models.Model):
    tanggal = models.DateField()
    prefix = models.CharField(max_length=8)
    nomor_terakhir = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['tanggal', 'prefix'], name='unique_antrean_harian_prefix'),
        ]


HARI_INDONESIA = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']

_ALIAS_HARI = {
    'senin': 0, 'sen': 0,
    'selasa': 1, 'sel': 1,
    'rabu': 2, 'rab': 2,
    'kamis': 3, 'kam': 3,
    'jumat': 4, 'jumaat': 4, "jum'at": 4, 'jum': 4,
    'sabtu': 5, 'sab': 5,
    'minggu': 6, 'min': 6, 'ahad': 6,
}


def parse_hari_praktik(teks):
    """Ubah teks hari praktik menjadi himpunan indeks hari (0=Senin .. 6=Minggu).

    Mendukung rentang ("Senin - Jumat", "Senin s/d Kamis"), daftar
    ("Senin, Rabu, Jumat"), dan penanda "Setiap hari". Teks kosong atau tidak
    dikenali dianggap praktik setiap hari supaya data lama tidak memblokir
    pendaftaran pasien.
    """
    semua = set(range(7))
    if not teks or not str(teks).strip():
        return semua
    teks = str(teks).lower().replace('s/d', '-').replace('s.d.', '-')
    teks = teks.replace('–', '-').replace('—', '-')
    if 'setiap hari' in teks or 'hari kerja' in teks or 'senin-minggu' in teks.replace(' ', ''):
        return semua
    hasil = set()
    for potongan in teks.replace(' dan ', ',').split(','):
        potongan = potongan.strip()
        if not potongan:
            continue
        if '-' in potongan:
            awal, _, akhir = potongan.partition('-')
            mulai = _ALIAS_HARI.get(awal.strip())
            selesai = _ALIAS_HARI.get(akhir.strip())
            if mulai is None or selesai is None:
                continue
            posisi = mulai
            for _ in range(7):
                hasil.add(posisi)
                if posisi == selesai:
                    break
                posisi = (posisi + 1) % 7
        else:
            hari = _ALIAS_HARI.get(potongan)
            if hari is not None:
                hasil.add(hari)
    return hasil or semua


class JadwalDokterPoli(models.Model):
    STATUS_CHOICES = [
        ('BUKA', 'Buka / Kuota Tersedia'),
        ('PENUH', 'Kuota Penuh'),
        ('LIBUR', 'Libur / Tutup'),
    ]

    nama_dokter             = models.CharField('Nama Lengkap Dokter', max_length=150)
    gelar                   = models.CharField('Gelar / Spesialisasi', max_length=150, blank=True)
    poliklinik              = models.CharField('Poliklinik Tujuan', max_length=100, choices=POLIKLINIK_CHOICES)
    hari_praktik            = models.CharField('Hari Praktik', max_length=100, default='Senin - Jumat')
    jam_mulai               = models.TimeField('Jam Mulai Praktik')
    jam_selesai             = models.TimeField('Jam Selesai Praktik')
    kuota_maksimal          = models.PositiveIntegerField('Kuota Maksimal Harian', default=20)
    durasi_per_pasien_menit = models.PositiveIntegerField('Durasi per Pasien (Menit)', default=15)
    status_ketersediaan     = models.CharField('Status Ketersediaan', max_length=20, choices=STATUS_CHOICES, default='BUKA')
    foto_dokter             = models.FileField('Foto Dokter', upload_to='dokter/foto/%Y/', blank=True, null=True)
    foto_url                = models.URLField('URL Foto Avatar Dokter', blank=True)
    keterangan              = models.TextField('Keterangan / Pengumuman', blank=True)
    kode_poli_bpjs          = models.CharField('Kode Poli BPJS', max_length=10, blank=True,
                                               help_text='Kode poli VClaim/Antrean Online, mis. JTG, INT, MTA')
    kode_dokter_bpjs        = models.PositiveBigIntegerField('Kode Dokter BPJS', null=True, blank=True,
                                                             help_text='Kode dokter numerik pada Antrean Online BPJS')
    pegawai                 = models.ForeignKey(
        'sdm.Pegawai', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='jadwal_apm', verbose_name='Pegawai HC',
        help_text='Tautan ke master pegawai Human Capital; kosong untuk jadwal lama.',
    )
    created_at              = models.DateTimeField(auto_now_add=True)
    updated_at              = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Jadwal Dokter Poli (APM)'
        verbose_name_plural = 'Jadwal Dokter Poli (APM)'
        ordering = ['poliklinik', 'nama_dokter']

    def __str__(self):
        return f"{self.nama_dokter} — {self.get_poliklinik_display()} ({self.jam_mulai.strftime('%H:%M')} - {self.jam_selesai.strftime('%H:%M')})"

    def get_terdaftar_hari_ini(self, tanggal=None):
        from django.utils import timezone
        tgl = tanggal or timezone.localdate()
        return KunjunganPasien.objects.filter(
            tanggal_masuk__date=tgl,
            jenis_kunjungan='RAJAL',
            dpjp=self.nama_dokter,
            poliklinik=self.poliklinik
        ).exclude(status='BATAL').count()

    def get_sisa_kuota(self, tanggal=None):
        terdaftar = self.get_terdaftar_hari_ini(tanggal)
        return max(0, self.kuota_maksimal - terdaftar)

    def praktik_pada(self, tanggal=None):
        """True bila dokter memang punya jadwal praktik pada tanggal tersebut."""
        from django.utils import timezone
        tanggal = tanggal or timezone.localdate()
        return tanggal.weekday() in parse_hari_praktik(self.hari_praktik)

    def alasan_tidak_tersedia(self, tanggal=None):
        """Alasan singkat (huruf kecil) kenapa dokter tidak bisa didaftari hari itu."""
        if self.status_ketersediaan == 'LIBUR':
            return 'sedang libur / tutup.'
        if self.status_ketersediaan == 'PENUH':
            return 'kuota dokter sudah penuh.'
        if self.status_ketersediaan != 'BUKA':
            return 'jadwal dokter belum dibuka untuk pendaftaran.'
        if not self.praktik_pada(tanggal):
            return f'tidak praktik hari ini (jadwal praktik: {self.hari_praktik}).'
        if self.get_sisa_kuota(tanggal) <= 0:
            return 'kuota dokter untuk hari ini sudah penuh.'
        return ''

    def is_tersedia(self, tanggal=None):
        return not self.alasan_tidak_tersedia(tanggal)

    def get_next_estimasi_jam(self, tanggal=None):
        from django.utils import timezone
        appointments = list(KunjunganPasien.objects.filter(
            tanggal_masuk__date=tanggal or timezone.localdate(),
            jenis_kunjungan='RAJAL', dpjp=self.nama_dokter, poliklinik=self.poliklinik,
        ).exclude(status='BATAL').values_list('estimasi_pelayanan', flat=True))
        occupied = {value for value in appointments if value is not None}
        unknown = appointments.count(None)
        for position in range(1, self.kuota_maksimal + 1):
            candidate = self.hitung_estimasi_jam(position)
            if candidate in occupied:
                continue
            if unknown:
                unknown -= 1
                occupied.add(candidate)
                continue
            return candidate
        return None

    def hitung_estimasi_jam(self, urutan=None, delta_geser_menit=0):
        from pasien.services.estimasi import hitung_estimasi
        if urutan is None:
            urutan = self.get_terdaftar_hari_ini() + 1
        return hitung_estimasi(
            t_mulai=self.jam_mulai,
            n=max(1, urutan),
            d_rata=self.durasi_per_pasien_menit,
            delta_geser=delta_geser_menit,
        ).t_periksa

    @property
    def jam_praktek_bpjs(self):
        """Format jampraktek Antrean Online BPJS: 'HH:MM-HH:MM'."""
        return f"{self.jam_mulai.strftime('%H:%M')}-{self.jam_selesai.strftime('%H:%M')}"

    @property
    def siap_bridging_bpjs(self):
        """Jadwal hanya boleh dipakai kanal BPJS bila kode poli & dokter BPJS terisi."""
        return bool(self.kode_poli_bpjs and self.kode_dokter_bpjs)


class BookingKontrol(models.Model):
    """Booking kunjungan kontrol hasil rencana Langkah 9 Poli Bedah.

    Kapasitas dihitung dari ``JadwalDokterPoli`` (lihat ``services/kontrol_slot``);
    ``TANPA_SLOT`` berarti kuota penuh atau dokter tidak praktik pada tanggal itu.
    """
    STATUS_CHOICES = [
        ('BOOKED', 'Dipesan'),
        ('TANPA_SLOT', 'Tanpa slot'),
        ('BATAL', 'Batal'),
        ('HADIR', 'Hadir'),
    ]
    AKTIF = ('BOOKED', 'HADIR')

    kunjungan_asal = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE,
                                       related_name='booking_kontrol')
    pasien = models.ForeignKey(Pasien, on_delete=models.CASCADE, related_name='booking_kontrol')
    unit = models.ForeignKey('akreditasi.UnitKerja', on_delete=models.PROTECT, related_name='+')
    dokter = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+')
    jadwal = models.ForeignKey(JadwalDokterPoli, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='booking_kontrol')
    tanggal = models.DateField()
    jam_estimasi = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='BOOKED')
    dibuat_oleh = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    dibuat_at = models.DateTimeField(auto_now_add=True)
    catatan = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['tanggal', 'jam_estimasi', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['pasien', 'unit', 'tanggal'], name='uniq_booking_kontrol_aktif',
                condition=models.Q(status__in=['BOOKED', 'HADIR']),
            ),
        ]

    def __str__(self):
        return f'Kontrol {self.pasien_id} {self.tanggal} ({self.status})'


class WhatsAppLog(models.Model):
    JENIS_PILIHAN = [
        ('TIKET_APM', 'Tiket Pendaftaran APM'),
        ('KONFIRMASI_BOOKING', 'Konfirmasi Booking Mobile (Pra Check-In)'),
        ('CHECKIN_SEP', 'Konfirmasi Check-In & Penerbitan SEP'),
        ('PERGESERAN_JADWAL', 'Pemberitahuan Pergeseran Estimasi Waktu'),
        ('ESKALASI_BIOMETRIK', 'Eskalasi Biometrik ke Helpdesk BPJS'),
        ('REMINDER_H1', 'Pengingat H-1 Antrean'),
        ('BATAL_APM', 'Konfirmasi Pembatalan APM'),
        ('NOTIFIKASI_IGD', 'Alert Fast-Track IGD'),
        ('LAINNYA', 'Lainnya'),
    ]
    STATUS_PILIHAN = [
        ('SENT', 'Terkirim'),
        ('FAILED', 'Gagal'),
        ('THROTTLED', 'Ditahan Rate Limit'),
        ('SIMULASI', 'Simulasi / Dummy'),
    ]

    nomor_tujuan = models.CharField('Nomor WhatsApp Tujuan', max_length=30)
    jenis_pesan  = models.CharField('Jenis Notifikasi', max_length=30, choices=JENIS_PILIHAN, default='TIKET_APM')
    pesan        = models.TextField('Isi Pesan WhatsApp')
    status       = models.CharField('Status Pengiriman', max_length=20, choices=STATUS_PILIHAN, default='SIMULASI')
    kunjungan    = models.ForeignKey(KunjunganPasien, on_delete=models.SET_NULL, null=True, blank=True, related_name='wa_logs')
    response_api = models.JSONField('Response Gateway API', default=dict, blank=True)
    provider     = models.CharField('Provider Gateway', max_length=20, blank=True)
    percobaan    = models.PositiveSmallIntegerField('Percobaan Ke-', default=1)
    idempotency_key = models.CharField(
        'Kunci Idempotensi', max_length=120, null=True, blank=True, unique=True,
        help_text='Cegah pesan ganda untuk kunjungan/jenis/versi estimasi yang sama',
    )
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Log Notifikasi WhatsApp'
        verbose_name_plural = 'Log Notifikasi WhatsApp'
        ordering = ['-created_at']

    def __str__(self):
        return f"WA to {self.nomor_tujuan} [{self.jenis_pesan}] - {self.status}"


class AntreanBpjsTaskLog(models.Model):
    TASK_CHOICES = [
        (1, 'Mulai waktu tunggu admisi'),
        (2, 'Akhir waktu tunggu admisi / mulai pelayanan admisi'),
        (3, 'Akhir pelayanan admisi / check-in APM / mulai waktu tunggu poli'),
        (4, 'Mulai pemeriksaan dokter'),
        (5, 'Selesai pemeriksaan dokter / mulai waktu tunggu farmasi'),
        (6, 'Mulai pelayanan farmasi'),
        (7, 'Selesai pelayanan farmasi / serah terima obat'),
    ]
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('SENT', 'Terkirim ke BPJS'),
        ('FAILED', 'Gagal Kirim'),
        ('SIMULATED', 'Simulasi BPJS'),
    ]

    kunjungan     = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='bpjs_task_logs')
    task_id       = models.PositiveSmallIntegerField('Task ID (1-7)', choices=TASK_CHOICES)
    nama_task     = models.CharField('Nama Task ID', max_length=150, blank=True)
    waktu         = models.DateTimeField('Waktu Kejadian (WIB)', default=timezone.now)
    status_kirim  = models.CharField('Status Bridging BPJS', max_length=20, choices=STATUS_CHOICES, default='SIMULATED')
    response_bpjs = models.JSONField('Response BPJS API', default=dict, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Log Antrean BPJS 7 Task ID'
        verbose_name_plural = 'Log Antrean BPJS 7 Task ID'
        ordering = ['kunjungan', 'task_id']

    def __str__(self):
        return f"[{self.kunjungan.no_kunjungan}] Task {self.task_id}: {self.nama_task} ({self.status_kirim})"


# ── APM-BPJS Multi-Kanal: Rujukan, Konfigurasi Dinamis, Log Risiko & Biometrik ──


class RujukanBpjs(models.Model):
    """Hasil validasi rujukan BPJS (VClaim Rujukan/Peserta) untuk seorang pasien."""

    BATAS_HARI = 90

    JENIS_CHOICES = [
        ('FKTP', 'Rujukan FKTP'),
        ('ANTAR_FKRTL', 'Rujukan Antar FKRTL'),
        ('KONTROL', 'Surat Kontrol / Rujukan Lanjutan'),
        ('RS', 'Rujukan Internal RS'),
    ]
    STATUS_CHOICES = [
        ('BELUM_DIVALIDASI', 'Belum Divalidasi'),
        ('VALID', 'Valid'),
        ('KEDALUWARSA', 'Kedaluwarsa (> 90 Hari)'),
        ('BEDA_PPK', 'Beda Kode PPK Tujuan'),
        ('TIDAK_DITEMUKAN', 'Tidak Ditemukan di VClaim'),
        ('TIDAK_AKTIF', 'Peserta Tidak Aktif'),
    ]
    KANAL_CHOICES = [
        ('MOBILE', 'Mobile (dari rumah)'),
        ('KIOSK', 'Kiosk APM'),
        ('LOKET', 'Loket Admisi'),
        ('SISTEM', 'Sistem / Bridging'),
    ]

    pasien                  = models.ForeignKey(Pasien, on_delete=models.CASCADE, related_name='rujukan_bpjs')
    no_rujukan              = models.CharField('Nomor Rujukan (19 digit)', max_length=32, unique=True)
    jenis_rujukan           = models.CharField('Jenis Rujukan', max_length=15, choices=JENIS_CHOICES, default='FKTP')
    tgl_rujukan             = models.DateField('Tanggal Terbit Rujukan', null=True, blank=True)
    tgl_kunjungan_rencana   = models.DateField('Tanggal Kunjungan Rencana', null=True, blank=True)
    ppk_rujukan             = models.CharField('Kode PPK Perujuk', max_length=20, blank=True)
    nama_ppk_rujukan        = models.CharField('Nama PPK Perujuk', max_length=150, blank=True)
    ppk_tujuan              = models.CharField('Kode PPK Tujuan (di VClaim)', max_length=20, blank=True)
    poli_tujuan_bpjs        = models.CharField('Kode Poli Tujuan BPJS', max_length=10, blank=True)
    diagnosa_awal           = models.CharField('Diagnosa Awal (ICD-10)', max_length=10, blank=True)
    nama_diagnosa_awal      = models.CharField('Nama Diagnosa Awal', max_length=200, blank=True)
    ditemukan_di_vclaim     = models.BooleanField('Ditemukan di VClaim', default=True)
    status_validasi         = models.CharField(
        'Status Validasi', max_length=20, choices=STATUS_CHOICES, default='BELUM_DIVALIDASI', db_index=True,
    )
    alasan_tolak            = models.TextField('Alasan Penolakan', blank=True)
    raw_response            = models.JSONField('Response VClaim', default=dict, blank=True)
    divalidasi_pada         = models.DateTimeField('Divalidasi Pada', null=True, blank=True)
    divalidasi_oleh_kanal   = models.CharField('Kanal Validasi', max_length=10, choices=KANAL_CHOICES, default='SISTEM')
    created_at              = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Rujukan BPJS'
        verbose_name_plural = 'Rujukan BPJS'
        ordering = ['-tgl_rujukan', '-pk']
        indexes = [models.Index(fields=['pasien', 'status_validasi'], name='rujukan_pasien_status_idx')]

    def __str__(self):
        return f'Rujukan {self.no_rujukan} — {self.pasien.nama_lengkap} ({self.get_status_validasi_display()})'

    def masa_berlaku_hari(self, tanggal_acuan=None):
        """Selisih hari antara tanggal acuan dan tanggal terbit rujukan (None bila data kurang)."""
        acuan = tanggal_acuan or self.tgl_kunjungan_rencana or timezone.localdate()
        if not self.tgl_rujukan or not acuan:
            return None
        return (acuan - self.tgl_rujukan).days

    def status_dari_aturan(self, *, ppk_rs='', peserta_aktif=True, tanggal_acuan=None):
        """Urutan presedensi baku: TIDAK_DITEMUKAN → TIDAK_AKTIF → BEDA_PPK → KEDALUWARSA → VALID.

        Urutan ini diuji oleh ``test_beda_ppk_menang_atas_kedaluwarsa`` dan
        ``test_peserta_tidak_aktif_menang_atas_beda_ppk``; jangan diubah tanpa memperbarui tes.
        """
        if not self.ditemukan_di_vclaim:
            return 'TIDAK_DITEMUKAN'
        if not peserta_aktif:
            return 'TIDAK_AKTIF'
        ppk_tujuan = (self.ppk_tujuan or '').strip().casefold()
        ppk_target = str(ppk_rs or '').strip().casefold()
        if ppk_tujuan and ppk_target and ppk_tujuan != ppk_target:
            return 'BEDA_PPK'
        masa = self.masa_berlaku_hari(tanggal_acuan)
        if masa is None or masa > self.BATAS_HARI:
            return 'KEDALUWARSA'
        return 'VALID'


class KonfigurasiApm(models.Model):
    """Konfigurasi operasional APM (satu baris per deployment RS), bukan hardcode."""

    WA_PROVIDER_CHOICES = [
        ('FONNTE', 'Fonnte'),
        ('WABA', 'WhatsApp Business Cloud API'),
        ('SIMULASI', 'Simulasi (Log Saja)'),
    ]

    t_buka_rs                = models.TimeField('Jam Buka Pendaftaran RS', default=datetime.time(7, 0))
    buffer_tiba_menit        = models.PositiveSmallIntegerField(
        'Buffer Anjuran Tiba (Menit)', default=30,
        validators=[MinValueValidator(0), MaxValueValidator(120)],
    )
    ambang_geser_notif_menit = models.PositiveSmallIntegerField(
        'Ambang Pergeseran untuk Notifikasi (Menit)', default=15,
        validators=[MinValueValidator(1), MaxValueValidator(240)],
    )
    idle_timeout_detik       = models.PositiveSmallIntegerField(
        'Idle Timeout Kiosk (Detik)', default=90,
        validators=[MinValueValidator(60), MaxValueValidator(90)],
    )
    biometrik_maks_percobaan = models.PositiveSmallIntegerField(
        'Maksimal Percobaan Biometrik', default=3,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
    )
    booking_hari_ke_depan    = models.PositiveSmallIntegerField(
        'Batas Booking ke Depan (Hari)', default=0,
        validators=[MinValueValidator(0), MaxValueValidator(30)],
    )
    wa_provider              = models.CharField('Provider WhatsApp', max_length=10, choices=WA_PROVIDER_CHOICES, default='FONNTE')
    wa_retry_maks            = models.PositiveSmallIntegerField(
        'Retry Maksimal WhatsApp', default=3,
        validators=[MinValueValidator(0), MaxValueValidator(5)],
    )
    updated_at               = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Konfigurasi APM'
        verbose_name_plural = 'Konfigurasi APM'

    def __str__(self):
        return f'Konfigurasi APM (buka {self.t_buka_rs.strftime("%H:%M")}, idle {self.idle_timeout_detik}s)'

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by('pk').first()
        return obj or cls.objects.create()


class KonfigurasiBiometrikPoli(models.Model):
    """Aturan wajib biometrik per poliklinik beserta pengecualian usia/status peserta."""

    poliklinik                 = models.CharField(
        'Poliklinik', max_length=100, choices=POLIKLINIK_CHOICES, unique=True,
    )
    wajib_biometrik            = models.BooleanField('Wajib Biometrik', default=True)
    usia_min_pengecualian      = models.PositiveSmallIntegerField(
        'Usia < (tahun) Dikecualikan', null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(150)],
    )
    usia_max_pengecualian      = models.PositiveSmallIntegerField(
        'Usia > (tahun) Dikecualikan', null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(150)],
    )
    pengecualian_status_peserta = models.JSONField('Status Peserta Dikecualikan', default=list, blank=True)
    aktif                      = models.BooleanField('Aturan Aktif', default=True)
    updated_at                 = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Konfigurasi Biometrik Poli'
        verbose_name_plural = 'Konfigurasi Biometrik Poli'
        ordering = ['poliklinik']

    def __str__(self):
        return f'{self.get_poliklinik_display()} — {"wajib" if self.wajib_biometrik else "tidak wajib"}'

    def is_exempt(self, *, usia=None, status_peserta=''):
        if usia is not None:
            if self.usia_min_pengecualian is not None and usia < self.usia_min_pengecualian:
                return True
            if self.usia_max_pengecualian is not None and usia > self.usia_max_pengecualian:
                return True
        status = str(status_peserta or '').strip().casefold()
        if status:
            daftar = [str(item).strip().casefold() for item in (self.pengecualian_status_peserta or [])]
            if status in daftar:
                return True
        return False

    def mewajibkan(self, *, usia=None, status_peserta=''):
        return bool(self.aktif and self.wajib_biometrik and not self.is_exempt(usia=usia, status_peserta=status_peserta))


class AppendOnlyModel(models.Model):
    """Baris bukti/audit: sekali tersimpan tidak boleh diubah (append-only)."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError(
                f'{self.__class__.__name__} bersifat append-only: baris yang sudah tercatat tidak boleh diubah.'
            )
        return super().save(*args, **kwargs)


class LogBiometrik(AppendOnlyModel):
    """Jejak setiap percobaan verifikasi biometrik di kiosk (LOG_BIOMETRIK)."""

    METODE_CHOICES = [('FINGERPRINT', 'Sidik Jari'), ('FACE', 'Face Recognition')]
    HASIL_CHOICES = [
        ('VALID', 'Valid'),
        ('GAGAL', 'Gagal'),
        ('ESKALASI', 'Eskalasi Helpdesk'),
        ('ERROR', 'Error Perangkat'),
    ]
    MODE_CHOICES = [('SIMULASI', 'Simulasi'), ('DEVICE', 'Perangkat Fisik')]

    kunjungan    = models.ForeignKey(
        KunjunganPasien, on_delete=models.SET_NULL, null=True, blank=True, related_name='log_biometrik',
    )
    percobaan_ke = models.PositiveSmallIntegerField('Percobaan Ke-')
    metode       = models.CharField('Metode', max_length=15, choices=METODE_CHOICES, default='FINGERPRINT')
    hasil        = models.CharField('Hasil', max_length=10, choices=HASIL_CHOICES, default='GAGAL')
    skor         = models.DecimalField('Skor Kecocokan', max_digits=5, decimal_places=2, null=True, blank=True)
    perangkat_id = models.CharField('ID Perangkat', max_length=60, blank=True)
    mode         = models.CharField('Mode Verifikasi', max_length=10, choices=MODE_CHOICES, default='SIMULASI')
    detail       = models.JSONField('Detail', default=dict, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Log Biometrik APM'
        verbose_name_plural = 'Log Biometrik APM'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'Biometrik #{self.percobaan_ke} — {self.hasil} ({self.mode})'


class LogRisikoApm(AppendOnlyModel):
    """Pencatatan risiko otomatis kanal APM ke risk register ARima (RSK-APM-01..04)."""

    KODE_CHOICES = [
        ('RSK-APM-01', 'RSK-APM-01 — Penundaan Penanganan Gawat Darurat (Klinis & Keselamatan)'),
        ('RSK-APM-02', 'RSK-APM-02 — Ketidaklayakan Rujukan & Pending Klaim (Finansial & Kepatuhan)'),
        ('RSK-APM-03', 'RSK-APM-03 — Kegagalan Validasi Biometrik & Hambatan Antrean (Operasional)'),
        ('RSK-APM-04', 'RSK-APM-04 — Gangguan Bridging & Kebocoran Data Publik (Sistem & Privasi)'),
    ]
    KANAL_CHOICES = [
        ('MOBILE', 'Mobile (dari rumah)'),
        ('KIOSK', 'Kiosk APM'),
        ('LOKET', 'Loket Admisi'),
        ('SISTEM', 'Sistem / Terjadwal'),
    ]
    SEVERITY_CHOICES = [
        ('RENDAH', 'Rendah'),
        ('SEDANG', 'Sedang'),
        ('TINGGI', 'Tinggi'),
        ('KRITIS', 'Kritis'),
    ]

    kode_risiko = models.CharField('Kode Risiko', max_length=20, choices=KODE_CHOICES, db_index=True)
    kanal       = models.CharField('Kanal', max_length=10, choices=KANAL_CHOICES, default='SISTEM')
    pemicu      = models.CharField('Pemicu', max_length=40)
    severity    = models.CharField('Severity', max_length=10, choices=SEVERITY_CHOICES, default='SEDANG')
    kunjungan   = models.ForeignKey(
        KunjunganPasien, on_delete=models.SET_NULL, null=True, blank=True, related_name='log_risiko_apm',
    )
    detail      = models.JSONField('Detail Kejadian', default=dict, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Log Risiko APM'
        verbose_name_plural = 'Log Risiko APM'
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['kode_risiko', 'created_at'], name='log_risiko_kode_waktu_idx')]

    def __str__(self):
        return f'{self.kode_risiko} [{self.kanal}] {self.pemicu}'


class ApmAksesStruk(models.Model):
    """Jejak audit pembukaan struk APM (BL-10: akuntabilitas akses data pasien)."""

    HASIL_CHOICES = [
        ('OK', 'Berhasil'),
        ('DITOLAK', 'Token tidak valid / kedaluwarsa'),
    ]

    kunjungan = models.ForeignKey(
        'KunjunganPasien', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='akses_struk', verbose_name='Kunjungan',
    )
    diminta_pk = models.IntegerField('PK yang diminta', null=True, blank=True)
    hasil = models.CharField('Hasil', max_length=12, choices=HASIL_CHOICES, default='OK')
    ip = models.CharField('IP', max_length=120, blank=True)
    user_agent = models.CharField('User-Agent', max_length=255, blank=True)
    dibuat = models.DateTimeField('Dibuat', auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Akses Struk APM'
        verbose_name_plural = 'Akses Struk APM'
        ordering = ['-dibuat']

    def __str__(self):
        return f'{self.get_hasil_display()} · kunjungan={self.kunjungan_id or "-"} · {self.ip or "-"}'


class ThrottleCounter(models.Model):
    """Penghitung rate limit kanal publik (portabel SQLite & PostgreSQL)."""

    scope = models.CharField('Cakupan', max_length=40)
    key = models.CharField('Kunci', max_length=120)
    window_start = models.DateTimeField('Awal Jendela')
    count = models.PositiveIntegerField('Jumlah', default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Penghitung Rate Limit'
        verbose_name_plural = 'Penghitung Rate Limit'
        constraints = [
            models.UniqueConstraint(fields=['scope', 'key'], name='uniq_throttle_scope_key'),
        ]

    def __str__(self):
        return f'{self.scope}:{self.key} = {self.count}'




class AlokasiTagihan(models.Model):
    """Pembagian satu baris tagihan penunjang ke pelaksana dan sewa alat."""

    JENIS_CHOICES = [
        ('INSENTIF_PELAKSANA', 'Insentif pelaksana'),
        ('SEWA_ALAT', 'Sewa alat'),
    ]
    STATUS_CHOICES = [
        ('AKTIF', 'Aktif'),
        ('BATAL', 'Dibatalkan'),
    ]

    order = models.ForeignKey('OrderPenunjang', on_delete=models.CASCADE, related_name='alokasi')
    billing_item = models.ForeignKey(
        'BillingItem', null=True, blank=True, on_delete=models.SET_NULL, related_name='alokasi')
    jenis = models.CharField('Jenis', max_length=20, choices=JENIS_CHOICES)
    nominal = models.DecimalField('Nominal (Rp)', max_digits=12, decimal_places=2)
    penerima = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    status = models.CharField('Status', max_length=6, choices=STATUS_CHOICES, default='AKTIF')
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    dibatalkan_pada = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Alokasi Tagihan'
        ordering = ['pk']

    def __str__(self):
        return f'{self.order_id} / {self.get_jenis_display()}: {self.nominal}'


class BuktiEdukasi(models.Model):
    """Bukti edukasi bertanda tangan (Task 22).

    Gambar tanda tangan tidak disimpan di sini: hanya hash SHA-256 keduanya.
    Gambar ikut tertanam di PDF yang disimpan sebagai ``LampiranAsesmen``
    (akses dibatasi pada hak baca episode karena memuat data pasien).
    """
    kunjungan = models.ForeignKey(KunjunganPasien, on_delete=models.CASCADE, related_name='bukti_edukasi')
    lampiran = models.ForeignKey('LampiranAsesmen', null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name='bukti_edukasi')
    penerima_nama = models.CharField('Nama Penerima Edukasi', max_length=150)
    edukator = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    ttd_penerima_hash = models.CharField(max_length=64)
    ttd_edukator_hash = models.CharField(max_length=64)
    cap_waktu = models.DateTimeField('Cap Waktu Pencatatan')
    dibuat_pada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Bukti Edukasi Bertanda Tangan'
        verbose_name_plural = 'Bukti Edukasi Bertanda Tangan'
        ordering = ['-dibuat_pada']

    def __str__(self):
        return f'Bukti edukasi {self.kunjungan.no_kunjungan} ({self.cap_waktu:%d/%m/%Y %H:%M})'

class ConsentPenunjang(models.Model):
    """Consent pemeriksaan penunjang berisiko (Task 5.5); satu per order, dicatat DPJP."""
    order = models.OneToOneField(OrderPenunjang, on_delete=models.CASCADE, related_name='consent')
    pemberi = models.CharField('Pemberi Persetujuan', max_length=150)
    hubungan = models.CharField('Hubungan dengan Pasien', max_length=50, blank=True)
    saksi = models.CharField('Saksi', max_length=150, blank=True)
    diberikan_at = models.DateTimeField('Waktu Persetujuan', default=timezone.now)
    dicatat_oleh = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    pemberi_info = models.CharField('Dokter Pemberi Informasi', max_length=150, blank=True)
    penolakan = models.BooleanField('Penolakan', default=False)
    # Teks yang berlaku saat dicatat; kosong pada consent dari tindakan poli dan catatan lama.
    pernyataan = models.TextField('Pernyataan yang Disetujui', blank=True, editable=False)
    # Dibekukan saat ditandatangani di layar; kosong bila tanpa tanda tangan (tanpa QR).
    sidik = models.CharField('Sidik Isi Bertanda Tangan', max_length=64, blank=True, editable=False)

    class Meta:
        verbose_name = 'Consent Penunjang'
        verbose_name_plural = 'Consent Penunjang'

    def __str__(self):
        return f'Consent order #{self.order_id} oleh {self.pemberi}'


class TandaTanganConsentPenunjang(models.Model):
    """Tanda tangan kanvas pada consent penunjang; byte PNG disimpan di baris (tabel ber-RLS).

    Bentuknya sama dengan ``TandaTanganConsent`` (consent operasi), ditambah penanda dokter.
    """
    PENANDA_CHOICES = [('PASIEN', 'Pasien'), ('WALI', 'Wali'), ('SAKSI', 'Saksi'), ('DOKTER', 'Dokter')]

    consent = models.ForeignKey(ConsentPenunjang, on_delete=models.CASCADE, related_name='ttd')
    penanda = models.CharField(max_length=10, choices=PENANDA_CHOICES)
    gambar = models.BinaryField(editable=False)
    sha256 = models.CharField(max_length=64)
    ukuran = models.PositiveIntegerField()
    dicatat_oleh = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    dicatat_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['consent', 'penanda'], name='unik_ttd_penunjang_per_penanda'),
            models.UniqueConstraint(fields=['consent'], condition=models.Q(penanda__in=['PASIEN', 'WALI']),
                                    name='unik_ttd_penunjang_pasien_atau_wali'),
        ]


from .ibs_models import AsesmenPraBedah, ConsentOperasi, JadwalOperasi, KonsulPraAnestesi, PermintaanDarah, TandaTanganConsent  # noqa: E402,F401
from .tindakan_models import (  # noqa: E402,F401
    ConsentTindakanPoli, MutasiStok, PemakaianBmhp, StokDepo, TandaTanganConsentTindakan,
    TindakanBedahPoli, TindakanPoliBmhp, TindakanPoliIcd9, TindakanPoliMaster,
)
from .casemix_models import AturanPemetaanCbg, PaketInaCbg  # noqa: E402,F401
from .asuhan_models import AsuhanPpa  # noqa: E402,F401
