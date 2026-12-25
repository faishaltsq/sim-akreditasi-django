"""Model Program Kerja Unit (PMKP): penugasan peran per unit."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Now
from django.utils import timezone


class PenugasanPMKP(models.Model):
    PERAN_CHOICES = [
        ('PJ_PMKP_UNIT', 'PJ PMKP Unit'),
        ('PENGUMPUL_DATA', 'Pengumpul Data'),
        ('VALIDATOR_DATA', 'Validator Data'),
    ]

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='penugasan_pmkp', verbose_name='Pengguna',
    )
    unit = models.ForeignKey(
        'akreditasi.UnitKerja', on_delete=models.CASCADE, related_name='penugasan_pmkp',
        verbose_name='Unit Kerja',
    )
    peran = models.CharField('Peran PMKP', max_length=20, choices=PERAN_CHOICES)
    aktif = models.BooleanField('Aktif', default=True)
    mulai = models.DateField('Mulai', default=timezone.localdate)
    selesai = models.DateField('Selesai', null=True, blank=True)

    class Meta:
        verbose_name = 'Penugasan PMKP'
        verbose_name_plural = 'Penugasan PMKP'
        ordering = ['unit__code', 'peran', 'user__username']
        constraints = [
            models.UniqueConstraint(fields=['user', 'unit', 'peran'], name='uniq_penugasan_pmkp'),
        ]

    def __str__(self):
        return f'{self.user.username} - {self.get_peran_display()} - {self.unit.code}'


JENIS_PER_JENJANG = {1: 'PRG_RS', 2: 'PRG_BID', 3: 'PRG_INST', 4: 'RK_UNIT'}


class ProgramKerja(models.Model):
    JENIS_CHOICES = [
        ('PRG_RS', 'Program Kerja Rumah Sakit'),
        ('PRG_BID', 'Program Kerja Bidang'),
        ('PRG_INST', 'Program Kerja Instalasi'),
        ('RK_UNIT', 'Rencana Kerja Unit'),
    ]
    STATUS_CHOICES = [
        ('DRAF', 'Draf'),
        ('DIAJUKAN', 'Diajukan'),
        ('DIREVIEW', 'Direview'),
        ('DISETUJUI', 'Disetujui'),
        ('DITETAPKAN', 'Ditetapkan'),
        ('DIKEMBALIKAN', 'Dikembalikan'),
    ]
    MODE_ANGGARAN_CHOICES = [
        ('RUTIN', 'Rutin'),
        ('USULAN_RAB', 'Usulan RAB'),
    ]

    jenis = models.CharField('Jenis', max_length=10, choices=JENIS_CHOICES)
    unit = models.ForeignKey(
        'akreditasi.UnitKerja', on_delete=models.PROTECT, related_name='program_kerja',
        verbose_name='Unit Kerja',
    )
    tahun = models.IntegerField('Tahun')
    nomor = models.CharField('Nomor Dokumen', max_length=60, unique=True)
    revisi = models.IntegerField('Revisi', default=0)
    induk = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='turunan',
        verbose_name='Program Induk',
    )
    status = models.CharField('Status', max_length=12, choices=STATUS_CHOICES, default='DRAF')

    pendahuluan = models.TextField('Pendahuluan', blank=True)
    latar_belakang = models.TextField('Latar Belakang', blank=True)
    tujuan_umum = models.TextField('Tujuan Umum', blank=True)
    tujuan_khusus = models.TextField('Tujuan Khusus', blank=True)
    cara_melaksanakan = models.TextField('Cara Melaksanakan Kegiatan', blank=True)
    evaluasi_pelaporan = models.TextField('Evaluasi Pelaksanaan Kegiatan', blank=True)
    pencatatan_pelaporan = models.TextField('Pencatatan, Pelaporan, dan Evaluasi', blank=True)
    penutup = models.TextField('Penutup', blank=True)
    sumber_isian = models.JSONField('Sumber Isian', default=dict, blank=True)

    mode_anggaran = models.CharField(
        'Mode Anggaran', max_length=12, choices=MODE_ANGGARAN_CHOICES, default='RUTIN',
    )
    regulasi_acuan = models.ManyToManyField(
        'akreditasi.EvidenceFile', blank=True, related_name='program_kerja_acuan',
        verbose_name='Regulasi Acuan',
    )
    dibuat_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='program_kerja_dibuat',
        verbose_name='Dibuat Oleh',
    )
    # Nama pembuat saat program dibuat, untuk tanda tangan; kosong pada baris lama.
    nama_penyusun = models.CharField(
        'Nama Penyusun', max_length=200, blank=True, default='', db_default='')
    dibuat_at = models.DateTimeField('Dibuat', auto_now_add=True)
    diubah_at = models.DateTimeField('Diubah', auto_now=True)

    class Meta:
        verbose_name = 'Program Kerja'
        verbose_name_plural = 'Program Kerja'
        ordering = ['-tahun', 'jenis', 'unit__code']
        constraints = [
            models.UniqueConstraint(fields=['jenis', 'unit', 'tahun'], name='uniq_program_kerja'),
        ]

    def __str__(self):
        return self.nomor

    @property
    def terkunci(self):
        return self.status == 'DITETAPKAN'


class PersetujuanProker(models.Model):
    """Jejak persetujuan program kerja; hanya tambah, tidak boleh diubah atau dihapus."""

    program = models.ForeignKey(
        ProgramKerja, on_delete=models.CASCADE, related_name='jejak', verbose_name='Program',
    )
    aksi = models.CharField('Aksi', max_length=20)
    oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='persetujuan_proker',
        verbose_name='Oleh',
    )
    jenjang_pelaku = models.PositiveSmallIntegerField('Jenjang Pelaku', null=True, blank=True)
    # Keadaan saat langkah terjadi, agar tanda tangan tidak ikut berubah bersama profil.
    # Kosong pada baris lama (tanpa pengisian mundur).
    nama_pelaku = models.CharField(
        'Nama Pelaku', max_length=200, blank=True, default='', db_default='')
    peran_pelaku = models.CharField(
        'Peran Pelaku', max_length=30, blank=True, default='', db_default='')
    catatan = models.TextField('Catatan', blank=True)
    waktu = models.DateTimeField('Waktu', auto_now_add=True)

    class Meta:
        verbose_name = 'Persetujuan Program Kerja'
        verbose_name_plural = 'Persetujuan Program Kerja'
        ordering = ['waktu', 'pk']

    def __str__(self):
        return f'{self.program_id} - {self.aksi}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Jejak persetujuan tidak dapat diubah.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Jejak persetujuan tidak dapat dihapus.')


class NomorDokumenProker(models.Model):
    """Penghitung nomor dokumen per jenis, kode unit, dan tahun."""

    jenis = models.CharField('Jenis', max_length=10)
    kode_unit = models.CharField('Kode Unit', max_length=50, blank=True)
    tahun = models.IntegerField('Tahun')
    terakhir = models.IntegerField('Nomor Terakhir', default=0)

    class Meta:
        verbose_name = 'Penghitung Nomor Dokumen Proker'
        verbose_name_plural = 'Penghitung Nomor Dokumen Proker'
        constraints = [
            models.UniqueConstraint(
                fields=['jenis', 'kode_unit', 'tahun'], name='uniq_nomor_dokumen_proker'),
        ]

    def __str__(self):
        return f'{self.jenis}-{self.kode_unit}-{self.tahun}: {self.terakhir}'


SUMBER_DATA_CHOICES = [
    ('1', 'Capaian indikator mutu tahun berjalan'),
    ('2', 'Proses operasional/kepatuhan prosedur'),
    ('3', 'Output operasional (kesembuhan, pulang, rujuk, meninggal, HAIs)'),
    ('4', 'Kapasitas & utilisasi TT (TT, BOR, AvLOS, TOI, BTO)'),
    ('5', 'Hasil temuan audit'),
    ('6', 'Kebijakan pimpinan'),
    ('7', 'Isu nasional dan global'),
    ('8', 'Laporan insiden tahunan (IKP: KPCS/KNC/KTC/KTD/Sentinel & K3)'),
    ('9', 'Hasil survei kepuasan pelanggan'),
    ('10', 'Hasil Rapat Tinjauan Manajemen (RTM)'),
    ('11', 'Hasil studi banding'),
]


def _skala_1_5(label):
    return models.PositiveSmallIntegerField(
        label, default=1, validators=[MinValueValidator(1), MaxValueValidator(5)])


class DataUnitTahunan(models.Model):
    """Data tahunan satu unit; ``tahun`` adalah tahun data (bukan tahun program)."""

    unit = models.ForeignKey(
        'akreditasi.UnitKerja', on_delete=models.PROTECT, related_name='data_tahunan',
        verbose_name='Unit Kerja',
    )
    tahun = models.IntegerField('Tahun Data')
    otomatis = models.JSONField('Data Otomatis', default=dict, blank=True)
    manual = models.JSONField('Data Manual', default=dict, blank=True)
    disegarkan_at = models.DateTimeField('Disegarkan', null=True, blank=True)

    class Meta:
        verbose_name = 'Data Unit Tahunan'
        verbose_name_plural = 'Data Unit Tahunan'
        ordering = ['-tahun', 'unit__code']
        constraints = [
            models.UniqueConstraint(fields=['unit', 'tahun'], name='uniq_data_unit_tahunan'),
        ]

    def __str__(self):
        return f'{self.unit_id} - {self.tahun}'


class MasalahUnit(models.Model):
    """Masalah yang diidentifikasi pada Tahap 1; skor USG dan risiko dihitung, tidak disimpan."""

    METODE_CHOICES = [('', '-'), ('RCA', 'RCA'), ('FMEA', 'FMEA')]

    program = models.ForeignKey(
        ProgramKerja, on_delete=models.CASCADE, related_name='masalah', verbose_name='Program',
    )
    judul = models.CharField('Judul Masalah', max_length=250)
    uraian = models.TextField('Uraian', blank=True)
    sumber_data = models.CharField(
        'Sumber Data', max_length=2, choices=SUMBER_DATA_CHOICES, blank=True)
    data_pendukung = models.TextField('Data Pendukung', blank=True)
    u = _skala_1_5('Urgency')
    s = _skala_1_5('Seriousness')
    g = _skala_1_5('Growth')
    dampak = _skala_1_5('Dampak')
    probabilitas = _skala_1_5('Probabilitas')
    ep_terkait = models.ManyToManyField(
        'akreditasi.StandardItem', blank=True, related_name='masalah_unit',
        verbose_name='EP Terkait',
    )
    risiko = models.ForeignKey(
        'akreditasi.RisikoUnit', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='masalah_unit', verbose_name='Risiko',
    )
    metode_analisis = models.CharField(
        'Metode Analisis', max_length=4, choices=METODE_CHOICES, blank=True)
    sumber_isian = models.JSONField('Sumber Isian', default=dict, blank=True)
    dibuat_at = models.DateTimeField('Dibuat', auto_now_add=True)

    class Meta:
        verbose_name = 'Masalah Unit'
        verbose_name_plural = 'Masalah Unit'
        ordering = ['program_id', 'pk']

    def __str__(self):
        return self.judul


def _tepat_satu_terisi(*kolom):
    """Syarat CheckConstraint: tepat satu dari kolom ini yang tidak NULL."""
    syarat = models.Q()
    for terisi in kolom:
        syarat |= models.Q(**{f'{k}__isnull': k != terisi for k in kolom})
    return syarat


class BuktiProker(models.Model):
    JENIS_CHOICES = [
        ('UNDANGAN', 'Undangan'),
        ('ABSENSI', 'Absensi'),
        ('MATERI', 'Materi'),
        ('NOTULEN', 'Notulen'),
        ('LAPORAN', 'Laporan'),
        ('TOR', 'TOR'),
        ('DATA_SUMBER', 'Data Sumber'),
        ('LAINNYA', 'Lainnya'),
    ]

    jenis = models.CharField('Jenis', max_length=12, choices=JENIS_CHOICES)
    nama = models.CharField('Nama', max_length=250)
    path = models.CharField('Path', max_length=500, blank=True)
    file_url = models.TextField('URL Berkas', blank=True)
    content_type = models.CharField('Tipe Konten', max_length=100, blank=True)
    ukuran = models.IntegerField('Ukuran (byte)', default=0)
    sumber_data = models.CharField(
        'Sumber Data', max_length=2, choices=SUMBER_DATA_CHOICES, blank=True)
    ep_terkait = models.ForeignKey(
        'akreditasi.StandardItem', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='bukti_proker', verbose_name='EP Terkait',
    )
    program = models.ForeignKey(
        ProgramKerja, null=True, blank=True, on_delete=models.CASCADE,
        related_name='bukti', verbose_name='Program',
    )
    masalah = models.ForeignKey(
        MasalahUnit, null=True, blank=True, on_delete=models.CASCADE,
        related_name='bukti', verbose_name='Masalah',
    )
    data_unit = models.ForeignKey(
        DataUnitTahunan, null=True, blank=True, on_delete=models.CASCADE,
        related_name='bukti', verbose_name='Data Unit',
    )
    tor = models.ForeignKey(
        'TorKegiatan', null=True, blank=True, on_delete=models.CASCADE,
        related_name='bukti', verbose_name='TOR',
    )
    pelaksanaan = models.ForeignKey(
        'PelaksanaanKegiatan', null=True, blank=True, on_delete=models.CASCADE,
        related_name='bukti', verbose_name='Pelaksanaan',
    )
    rapat = models.ForeignKey(
        'RapatMonev', null=True, blank=True, on_delete=models.CASCADE,
        related_name='bukti', verbose_name='Rapat Monev',
    )
    # Salinan bukti ini pada EP (EvidenceFile), tanpa unggah ulang.
    salinan_ep = models.ForeignKey(
        'akreditasi.EvidenceFile', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sumber_proker', verbose_name='Salinan pada EP',
    )
    diunggah_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='bukti_proker',
        verbose_name='Diunggah Oleh',
    )
    waktu = models.DateTimeField('Waktu', auto_now_add=True)

    class Meta:
        verbose_name = 'Bukti Program Kerja'
        verbose_name_plural = 'Bukti Program Kerja'
        ordering = ['waktu', 'pk']
        constraints = [
            models.CheckConstraint(
                condition=_tepat_satu_terisi(
                    'program', 'masalah', 'data_unit', 'tor', 'pelaksanaan', 'rapat'),
                name='proker_bukti_satu_pemilik',
            ),
        ]

    def __str__(self):
        return self.nama


class TargetIndikator(models.Model):
    """Target bertahap per triwulan (0 = target tahunan) untuk satu indikator."""

    indikator = models.ForeignKey(
        'akreditasi.IndikatorMutu', on_delete=models.CASCADE,
        related_name='target_tahunan', verbose_name='Indikator',
    )
    tahun = models.PositiveSmallIntegerField('Tahun')
    triwulan = models.PositiveSmallIntegerField(
        'Triwulan', default=0, validators=[MaxValueValidator(4)],
        help_text='0 = target tahunan; 1-4 = triwulan.',
    )
    nilai = models.DecimalField('Nilai Target', max_digits=5, decimal_places=2)

    class Meta:
        verbose_name = 'Target Indikator'
        verbose_name_plural = 'Target Indikator'
        ordering = ['indikator_id', 'tahun', 'triwulan']
        constraints = [
            models.UniqueConstraint(
                fields=['indikator', 'tahun', 'triwulan'], name='uniq_target_indikator'),
        ]

    def __str__(self):
        return f'{self.indikator_id} {self.tahun} TW{self.triwulan}: {self.nilai}'


class CapaianTahunanManual(models.Model):
    """Capaian tahunan di luar CatatanIndikator (data sebelum sistem dipakai atau contoh).

    Tidak pernah dibaca lampu lalu lintas, run chart, maupun pemicu validasi;
    baris bulanan CatatanIndikator tetap satu-satunya sumber ketiganya.
    """

    indikator = models.ForeignKey(
        'akreditasi.IndikatorMutu', on_delete=models.CASCADE,
        related_name='capaian_manual', verbose_name='Indikator',
    )
    tahun = models.PositiveSmallIntegerField('Tahun')
    nilai = models.DecimalField('Nilai Capaian', max_digits=6, decimal_places=2)
    sumber = models.CharField('Sumber', max_length=200)
    dicatat_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='capaian_manual_dicatat', verbose_name='Dicatat Oleh',
    )
    dicatat_at = models.DateTimeField('Dicatat', auto_now_add=True)

    class Meta:
        verbose_name = 'Capaian Tahunan Manual'
        verbose_name_plural = 'Capaian Tahunan Manual'
        ordering = ['indikator_id', 'tahun']
        constraints = [
            models.UniqueConstraint(
                fields=['indikator', 'tahun'], name='uniq_capaian_tahunan_manual'),
        ]

    def __str__(self):
        return f'{self.indikator_id} {self.tahun}: {self.nilai}'


class ProgramIndikator(models.Model):
    """Indikator yang diusulkan atau ditetapkan pada satu program kerja."""

    STATUS_CHOICES = [
        ('USULAN', 'Usulan'),
        ('DISETUJUI', 'Disetujui'),
        ('DITOLAK', 'Ditolak'),
    ]

    program = models.ForeignKey(
        ProgramKerja, on_delete=models.CASCADE, related_name='indikator',
        verbose_name='Program',
    )
    indikator = models.ForeignKey(
        'akreditasi.IndikatorMutu', on_delete=models.CASCADE,
        related_name='program_indikator', verbose_name='Indikator',
    )
    masalah = models.ForeignKey(
        'MasalahUnit', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='program_indikator', verbose_name='Masalah',
    )
    status_penetapan = models.CharField(
        'Status Penetapan', max_length=10, choices=STATUS_CHOICES, default='USULAN')
    disetujui_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='program_indikator_disetujui', verbose_name='Disetujui Oleh',
    )
    disetujui_at = models.DateTimeField('Disetujui Pada', null=True, blank=True)
    catatan = models.TextField('Catatan', blank=True)

    class Meta:
        verbose_name = 'Indikator Program'
        verbose_name_plural = 'Indikator Program'
        ordering = ['program_id', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['program', 'indikator'], name='uniq_program_indikator'),
        ]

    def __str__(self):
        return f'{self.program_id} - {self.indikator_id}'


class SasaranBSC(models.Model):
    """Master sasaran Balanced Scorecard; diisi perintah ``seed_proker_master``."""

    # Label disalin dari Bab 4 dokumen sumber v5.
    PERSPEKTIF_CHOICES = [
        ('KEUANGAN', '1. Keuangan (Financial)'),
        ('PELANGGAN', '2. Pelanggan (Customer)'),
        ('PROSES_BISNIS_INTERNAL', '3. Proses Bisnis Internal'),
        ('PEMBELAJARAN_PERTUMBUHAN', '4. Pembelajaran & Pertumbuhan'),
    ]

    perspektif = models.CharField('Perspektif BSC', max_length=24, choices=PERSPEKTIF_CHOICES)
    kode = models.CharField('Kode', max_length=20, unique=True)
    sasaran = models.TextField('Sasaran Strategis')
    kpi = models.TextField('Indikator Kinerja Utama (KPI)', blank=True)
    target_teks = models.TextField('Target', blank=True)
    ep_teks = models.CharField('EP STARKES', max_length=250, blank=True)
    aktif = models.BooleanField('Aktif', default=True)

    class Meta:
        verbose_name = 'Sasaran BSC'
        verbose_name_plural = 'Sasaran BSC'
        ordering = ['pk']

    def __str__(self):
        return f'{self.kode} - {self.sasaran}'


class KegiatanProker(models.Model):
    """Satu baris rencana kegiatan (Tahap 7) pada program kerja."""

    KELOMPOK_CHOICES = [
        ('MUTU', 'Mutu'),
        ('IKP', 'Insiden Keselamatan Pasien'),
        ('MANAJEMEN_RISIKO', 'Manajemen Risiko'),
        ('AUDIT_PPK_CP', 'Audit PPK dan Clinical Pathway'),
        ('DIKLAT', 'Pendidikan dan Pelatihan'),
        ('LAINNYA', 'Lainnya'),
    ]
    METODE_CHOICES = [
        ('RAPAT_KOORDINASI', 'Rapat koordinasi'),
        ('TELUSUR_LAPANGAN', 'Telusur lapangan'),
        ('SENSUS_SIMRS', 'Sensus SIMRS'),
        ('IHT', 'In-house training (IHT)'),
        ('LAINNYA', 'Lainnya'),
    ]

    program = models.ForeignKey(
        ProgramKerja, on_delete=models.CASCADE, related_name='kegiatan', verbose_name='Program',
    )
    urutan = models.PositiveIntegerField('Urutan', default=0)
    # Boleh kosong: usulan kegiatan tidak menentukan perspektif.
    perspektif = models.CharField(
        'Perspektif BSC', max_length=24, choices=SasaranBSC.PERSPEKTIF_CHOICES, blank=True)
    sasaran_bsc = models.ForeignKey(
        SasaranBSC, null=True, blank=True, on_delete=models.SET_NULL, related_name='kegiatan',
        verbose_name='Sasaran BSC',
    )
    program_indikator = models.ForeignKey(
        ProgramIndikator, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='kegiatan', verbose_name='Indikator Program',
    )
    masalah = models.ForeignKey(
        MasalahUnit, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='kegiatan', verbose_name='Masalah',
    )
    mitigasi = models.TextField('Mitigasi', blank=True)
    rincian = models.TextField('Rincian Kegiatan', blank=True)
    kelompok = models.CharField(
        'Kelompok', max_length=20, choices=KELOMPOK_CHOICES, default='LAINNYA')
    metode = models.CharField(
        'Metode', max_length=20, choices=METODE_CHOICES, default='LAINNYA')
    jadwal_bulan = models.JSONField('Jadwal (Bulan)', default=list, blank=True)
    pj_teks = models.CharField('Penanggung Jawab', max_length=200, blank=True)
    pj_user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='kegiatan_proker_pj', verbose_name='Akun Penanggung Jawab',
    )
    ep_terkait = models.ManyToManyField(
        'akreditasi.StandardItem', blank=True, related_name='kegiatan_proker',
        verbose_name='EP Terkait',
    )
    tanpa_biaya = models.BooleanField('Tanpa Biaya', default=False)
    sumber_isian = models.JSONField('Sumber Isian', default=dict, blank=True)

    class Meta:
        verbose_name = 'Kegiatan Program Kerja'
        verbose_name_plural = 'Kegiatan Program Kerja'
        ordering = ['program_id', 'urutan', 'pk']

    def __str__(self):
        return self.rincian[:80] or f'Kegiatan {self.urutan}'

    def clean(self):
        super().clean()
        jadwal = self.jadwal_bulan
        # type() bukan isinstance(): True tidak boleh lolos sebagai bulan 1.
        if (not isinstance(jadwal, list)
                or any(type(b) is not int or not 1 <= b <= 12 for b in jadwal)
                or len(set(jadwal)) != len(jadwal)):
            raise ValidationError(
                {'jadwal_bulan': 'Jadwal hanya boleh berisi bulan 1 sampai 12 tanpa pengulangan.'})
        salah = {}
        for nama, model in (('masalah', MasalahUnit), ('program_indikator', ProgramIndikator)):
            pk = getattr(self, f'{nama}_id')
            if pk and self.program_id and model.objects.filter(pk=pk).exclude(
                    program_id=self.program_id).exists():
                label = self._meta.get_field(nama).verbose_name
                salah[nama] = f'{label} harus milik program kerja yang sama.'
        if self.sasaran_bsc_id:
            perspektif = SasaranBSC.objects.filter(
                pk=self.sasaran_bsc_id).values_list('perspektif', flat=True).first()
            if not self.perspektif:
                self.perspektif = perspektif or ''
            elif perspektif and self.perspektif != perspektif:
                label = dict(SasaranBSC.PERSPEKTIF_CHOICES)[perspektif]
                salah['perspektif'] = f'Perspektif harus mengikuti sasaran BSC terpilih: {label}.'
        if salah:
            raise ValidationError(salah)


class ItemRAB(models.Model):
    """Rincian anggaran satu kegiatan."""

    kegiatan = models.ForeignKey(
        KegiatanProker, on_delete=models.CASCADE, related_name='rab', verbose_name='Kegiatan',
    )
    uraian = models.CharField('Uraian', max_length=250)
    volume = models.DecimalField('Volume', max_digits=10, decimal_places=2)
    satuan = models.CharField('Satuan', max_length=50)
    harga_satuan = models.DecimalField('Harga Satuan', max_digits=14, decimal_places=2)
    kode_coa = models.CharField('Kode COA', max_length=30, blank=True)

    class Meta:
        verbose_name = 'Item RAB'
        verbose_name_plural = 'Item RAB'
        ordering = ['kegiatan_id', 'pk']

    def __str__(self):
        return self.uraian

    def clean(self):
        super().clean()
        salah = {}
        # Nilai yang gagal diurai tetap berupa teks di sini; galatnya sudah dari validasi field.
        if isinstance(self.volume, Decimal) and self.volume < 0:
            salah['volume'] = 'Volume tidak boleh negatif.'
        if isinstance(self.harga_satuan, Decimal) and self.harga_satuan < 0:
            salah['harga_satuan'] = 'Harga satuan tidak boleh negatif.'
        if salah:
            raise ValidationError(salah)

    @property
    def total(self):
        return self.volume * self.harga_satuan


class TorKegiatan(models.Model):
    """Kerangka acuan (TOR) satu kegiatan."""

    kegiatan = models.OneToOneField(
        KegiatanProker, on_delete=models.CASCADE, related_name='tor', verbose_name='Kegiatan',
    )
    latar_belakang = models.TextField('Latar Belakang', blank=True)
    tujuan = models.TextField('Tujuan', blank=True)
    sasaran = models.TextField('Sasaran', blank=True)
    metode = models.TextField('Metode', blank=True)
    jadwal_teks = models.TextField('Jadwal', blank=True)
    pj = models.CharField('Penanggung Jawab', max_length=200, blank=True)
    sumber_isian = models.JSONField('Sumber Isian', default=dict, blank=True)

    class Meta:
        verbose_name = 'TOR Kegiatan'
        verbose_name_plural = 'TOR Kegiatan'

    def __str__(self):
        return f'TOR kegiatan {self.kegiatan_id}'


class ValidasiDataIndikator(models.Model):
    """Riwayat validasi data indikator (PMKP 5); satu periode boleh punya banyak baris."""

    PEMICU_CHOICES = [
        ('BARU', 'Indikator baru'),
        ('PERUBAHAN_DEFINISI', 'Perubahan definisi'),
        ('LONJAKAN', 'Lonjakan capaian'),
        ('RUTIN', 'Rutin'),
    ]
    METODE_CHOICES = [
        ('REABSTRAKSI', 'Reabstraksi'),
        ('AUDIT_SILANG', 'Audit silang'),
        ('VERIFIKASI_KASUS', 'Verifikasi kasus'),
    ]
    STATUS_CHOICES = [
        ('TERVALIDASI', 'Tervalidasi'),
        ('PERLU_KOREKSI', 'Perlu koreksi'),
        ('MENUNGGU_PENGESAHAN', 'Menunggu pengesahan'),
    ]

    indikator = models.ForeignKey(
        'akreditasi.IndikatorMutu', on_delete=models.CASCADE,
        related_name='validasi_data', verbose_name='Indikator',
    )
    tahun = models.PositiveSmallIntegerField('Tahun')
    bulan = models.PositiveSmallIntegerField(
        'Bulan', validators=[MinValueValidator(1), MaxValueValidator(12)])
    pemicu = models.CharField('Pemicu', max_length=20, choices=PEMICU_CHOICES)
    metode = models.CharField('Metode', max_length=20, choices=METODE_CHOICES)
    periode_mulai = models.DateField('Periode Mulai', null=True, blank=True)
    periode_selesai = models.DateField('Periode Selesai', null=True, blank=True)
    # Nilai catatan saat divalidasi; validasi lulus hanya berlaku selama nilainya sama.
    nilai_numerator = models.DecimalField(
        'Nilai Numerator', max_digits=10, decimal_places=2, null=True, blank=True)
    nilai_denominator = models.DecimalField(
        'Nilai Denominator', max_digits=10, decimal_places=2, null=True, blank=True)
    populasi = models.PositiveIntegerField('Populasi')
    sampel = models.PositiveIntegerField('Sampel')
    sesuai = models.PositiveIntegerField('Sesuai')
    penjelasan_kasus = models.JSONField(
        'Penjelasan Kasus', default=list, blank=True,
        help_text='Daftar {kasus, bukti, penyebab, jumlah}.',
    )
    status = models.CharField('Status', max_length=20, choices=STATUS_CHOICES)
    validator = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='validasi_data_dilakukan', verbose_name='Validator',
    )
    pengumpul = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='validasi_data_dikumpulkan', verbose_name='Pengumpul',
    )
    disahkan_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='validasi_data_disahkan', verbose_name='Disahkan Oleh',
    )
    disahkan_at = models.DateTimeField('Disahkan', null=True, blank=True)
    catatan = models.TextField('Catatan', blank=True)
    nomor_berita_acara = models.CharField('Nomor Berita Acara', max_length=60, blank=True)
    seed_acak = models.CharField('Seed Acak', max_length=64, blank=True)
    waktu = models.DateTimeField('Waktu', auto_now_add=True)

    class Meta:
        verbose_name = 'Validasi Data Indikator'
        verbose_name_plural = 'Validasi Data Indikator'
        ordering = ['-waktu', '-pk']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(bulan__gte=1, bulan__lte=12),
                name='proker_validasi_bulan_1_12',
            ),
            models.UniqueConstraint(
                fields=['nomor_berita_acara'],
                condition=~models.Q(nomor_berita_acara=''),
                name='uniq_nomor_berita_acara',
            ),
        ]

    def __str__(self):
        return f'{self.indikator_id} {self.tahun}-{self.bulan:02d} {self.pemicu}'


class PelaksanaanKegiatan(models.Model):
    """Realisasi satu kegiatan pada satu bulan tahun program."""

    STATUS_CHOICES = [
        ('DILAKUKAN', 'Dilakukan'),
        ('TIDAK_DILAKUKAN', 'Tidak Dilakukan'),
    ]

    # PROTECT: kegiatan yang sudah punya realisasi tidak boleh ikut terhapus.
    kegiatan = models.ForeignKey(
        KegiatanProker, on_delete=models.PROTECT, related_name='pelaksanaan',
        verbose_name='Kegiatan',
    )
    bulan = models.PositiveSmallIntegerField(
        'Bulan', validators=[MinValueValidator(1), MaxValueValidator(12)])
    status = models.CharField('Status', max_length=15, choices=STATUS_CHOICES)
    alasan = models.TextField('Alasan', blank=True)
    tanggal = models.DateField('Tanggal Pelaksanaan', null=True, blank=True)
    realisasi_biaya = models.DecimalField(
        'Realisasi Biaya', max_digits=14, decimal_places=2, null=True, blank=True)
    catatan = models.TextField('Catatan', blank=True)
    dicatat_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='pelaksanaan_proker_dicatat', verbose_name='Dicatat Oleh',
    )
    waktu = models.DateTimeField('Waktu Dicatat', auto_now_add=True)

    class Meta:
        verbose_name = 'Pelaksanaan Kegiatan'
        verbose_name_plural = 'Pelaksanaan Kegiatan'
        ordering = ['kegiatan_id', 'bulan']
        constraints = [
            models.UniqueConstraint(
                fields=['kegiatan', 'bulan'], name='uniq_pelaksanaan_per_bulan',
                violation_error_message='Pelaksanaan kegiatan pada bulan ini sudah dicatat.',
            ),
            models.CheckConstraint(
                condition=models.Q(bulan__gte=1, bulan__lte=12),
                name='proker_pelaksanaan_bulan_1_12',
                violation_error_message='Bulan harus 1 sampai 12.',
            ),
        ]

    def __str__(self):
        return f'Kegiatan {self.kegiatan_id} bulan {self.bulan}: {self.status}'

    def clean(self):
        super().clean()
        salah = {}
        if self.status == 'TIDAK_DILAKUKAN' and not (self.alasan or '').strip():
            salah['alasan'] = 'Alasan wajib diisi bila kegiatan tidak dilakukan.'
        # Nilai yang gagal diurai tetap berupa teks di sini; galatnya sudah dari validasi field.
        if isinstance(self.realisasi_biaya, Decimal) and self.realisasi_biaya < 0:
            salah['realisasi_biaya'] = 'Realisasi biaya tidak boleh negatif.'
        if salah:
            raise ValidationError(salah)


class RapatMonev(models.Model):
    """Rapat monitoring dan evaluasi: bulanan unit atau RTM triwulanan."""

    JENIS_CHOICES = [
        ('BULANAN', 'Rapat Bulanan'),
        ('RTM_TRIWULAN', 'RTM Triwulanan'),
    ]

    program = models.ForeignKey(
        ProgramKerja, on_delete=models.CASCADE, related_name='rapat_monev',
        verbose_name='Program',
    )
    jenis = models.CharField('Jenis Rapat', max_length=12, choices=JENIS_CHOICES)
    tahun = models.PositiveSmallIntegerField('Tahun')
    bulan = models.PositiveSmallIntegerField('Bulan', null=True, blank=True)
    triwulan = models.PositiveSmallIntegerField('Triwulan', null=True, blank=True)
    tanggal = models.DateField('Tanggal Rapat')
    ringkasan = models.TextField('Ringkasan', blank=True)
    keputusan = models.TextField('Keputusan', blank=True)

    class Meta:
        verbose_name = 'Rapat Monev'
        verbose_name_plural = 'Rapat Monev'
        ordering = ['program_id', 'tahun', 'jenis', 'bulan', 'triwulan']
        # Dua constraint bersyarat: kolom periode lain NULL, dan NULL dianggap selalu berbeda.
        constraints = [
            models.UniqueConstraint(
                fields=['program', 'tahun', 'bulan'], condition=models.Q(jenis='BULANAN'),
                name='uniq_rapat_bulanan',
                violation_error_message='Rapat bulanan untuk bulan ini sudah dicatat.',
            ),
            models.UniqueConstraint(
                fields=['program', 'tahun', 'triwulan'],
                condition=models.Q(jenis='RTM_TRIWULAN'), name='uniq_rapat_rtm_triwulan',
                violation_error_message='RTM untuk triwulan ini sudah dicatat.',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(jenis='BULANAN', triwulan__isnull=True, bulan__isnull=False,
                             bulan__gte=1, bulan__lte=12)
                    | models.Q(jenis='RTM_TRIWULAN', bulan__isnull=True, triwulan__isnull=False,
                               triwulan__gte=1, triwulan__lte=4)
                ),
                name='proker_rapat_periode',
                violation_error_message='Periode rapat tidak sesuai dengan jenis rapat.',
            ),
        ]

    def __str__(self):
        periode = f'bulan {self.bulan}' if self.jenis == 'BULANAN' else f'TW{self.triwulan}'
        return f'{self.program_id} {self.jenis} {self.tahun} {periode}'

    def clean(self):
        super().clean()
        # Teks kosong lolos validasi field; tanpa ini validasi constraint dan save() gagal.
        for kolom in ('bulan', 'triwulan'):
            if getattr(self, kolom) == '':
                setattr(self, kolom, None)
        aturan = {
            'BULANAN': ('bulan', 12, 'triwulan'),
            'RTM_TRIWULAN': ('triwulan', 4, 'bulan'),
        }.get(self.jenis)
        if aturan is None:
            return
        wajib, batas, kosong = aturan
        salah = {}
        nilai = getattr(self, wajib)
        if nilai is None or (isinstance(nilai, int) and not 1 <= nilai <= batas):
            label = self._meta.get_field(wajib).verbose_name
            salah[wajib] = f'{label} wajib diisi 1 sampai {batas}.'
        if getattr(self, kosong) is not None:
            label = self._meta.get_field(kosong).verbose_name
            salah[kosong] = f'{label} harus dikosongkan untuk {self.get_jenis_display()}.'
        if salah:
            raise ValidationError(salah)


class RencanaTindakLanjut(models.Model):
    """RTL atau CAPA atas capaian merah, insiden, atau temuan yang dicatat manual."""

    PEMICU_CHOICES = [
        ('MERAH_2_BULAN', 'Merah 2 bulan berturut-turut'),
        ('INSIDEN_KUNING_MERAH', 'Insiden grading kuning atau merah'),
        ('MANUAL', 'Manual'),
    ]
    STATUS_CHOICES = [
        ('TERBUKA', 'Terbuka'),
        ('PROSES', 'Proses'),
        ('SELESAI', 'Selesai'),
    ]

    program = models.ForeignKey(
        ProgramKerja, on_delete=models.CASCADE, related_name='rtl', verbose_name='Program',
    )
    # SET_NULL: rencana perbaikan tetap ada walau indikator atau insidennya dihapus.
    indikator = models.ForeignKey(
        'akreditasi.IndikatorMutu', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='rtl_proker', verbose_name='Indikator',
    )
    insiden = models.ForeignKey(
        'akreditasi.InsidenKeselamatan', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='rtl_proker', verbose_name='Insiden',
    )
    tahun = models.PositiveSmallIntegerField('Tahun')
    bulan = models.PositiveSmallIntegerField(
        'Bulan', null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(12)])
    capaian = models.DecimalField(
        'Capaian', max_digits=20, decimal_places=2, null=True, blank=True)
    target = models.DecimalField(
        'Target', max_digits=20, decimal_places=2, null=True, blank=True)
    pemicu = models.CharField('Pemicu', max_length=20, choices=PEMICU_CHOICES)
    akar_masalah = models.JSONField('Akar Masalah (5-Why)', default=list, blank=True)
    rtl_capa = models.TextField('Rencana Tindak Lanjut (CAPA)', blank=True)
    waktu_selesai = models.DateField('Waktu Selesai', null=True, blank=True)
    pj = models.CharField('Penanggung Jawab', max_length=200, blank=True)
    status = models.CharField('Status', max_length=8, choices=STATUS_CHOICES, default='TERBUKA')
    risiko = models.ForeignKey(
        'akreditasi.RisikoUnit', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='rtl_proker', verbose_name='Risiko',
    )

    class Meta:
        verbose_name = 'Rencana Tindak Lanjut'
        verbose_name_plural = 'Rencana Tindak Lanjut'
        ordering = ['program_id', 'tahun', 'bulan', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['program', 'indikator', 'tahun', 'bulan', 'pemicu'],
                condition=models.Q(pemicu='MERAH_2_BULAN', indikator__isnull=False),
                name='uniq_rtl_merah_2_bulan',
                violation_error_message='RTL untuk indikator pada bulan ini sudah ada.',
            ),
            models.UniqueConstraint(
                fields=['program', 'insiden', 'pemicu'],
                condition=models.Q(pemicu='INSIDEN_KUNING_MERAH', insiden__isnull=False),
                name='uniq_rtl_insiden',
                violation_error_message='RTL untuk insiden ini sudah ada.',
            ),
            models.CheckConstraint(
                condition=models.Q(bulan__isnull=True) | models.Q(bulan__gte=1, bulan__lte=12),
                name='proker_rtl_bulan_1_12',
                violation_error_message='Bulan harus 1 sampai 12.',
            ),
            # Bulan NULL akan meloloskan RTL Merah ganda.
            models.CheckConstraint(
                condition=~models.Q(pemicu='MERAH_2_BULAN') | models.Q(bulan__isnull=False),
                name='proker_rtl_merah_berbulan',
                violation_error_message='RTL Merah 2 bulan wajib mencatat bulannya.',
            ),
        ]

    def __str__(self):
        return f'RTL {self.program_id} {self.tahun} {self.pemicu}'

    def clean(self):
        super().clean()
        if self.bulan == '':
            self.bulan = None
        salah = {}
        if self.pemicu == 'MERAH_2_BULAN':
            if self.bulan is None:
                salah['bulan'] = 'Bulan wajib diisi untuk RTL Merah 2 bulan.'
            # Hanya saat dibuat: rujukan yang terhapus kemudian tidak mengunci RTL lama.
            if self._state.adding and not self.indikator_id:
                salah['indikator'] = 'Indikator wajib dipilih untuk RTL Merah 2 bulan.'
        if (self.pemicu == 'INSIDEN_KUNING_MERAH' and self._state.adding
                and not self.insiden_id):
            salah['insiden'] = 'Insiden wajib dipilih untuk RTL insiden.'
        akar = self.akar_masalah
        if not isinstance(akar, list) or any(not isinstance(a, str) for a in akar):
            salah['akar_masalah'] = 'Akar masalah harus berupa daftar kalimat.'
        if salah:
            raise ValidationError(salah)


class BenchmarkIndikator(models.Model):
    """Pembanding satu indikator pada satu tahun (Tahap 3).

    Tanpa FK program: satu baris berlaku untuk semua program yang memakai indikator itu.
    """

    METODE_CHOICES = [
        ('INTERNAL', 'Tren internal'),
        ('RS_SETARA', 'Rumah sakit setara'),
        ('NASIONAL', 'Standar nasional'),
        ('PRAKTIK_TERBAIK', 'Praktik terbaik'),
    ]
    indikator = models.ForeignKey(
        'akreditasi.IndikatorMutu', on_delete=models.CASCADE,
        related_name='benchmark', verbose_name='Indikator',
    )
    tahun = models.PositiveSmallIntegerField('Tahun')
    metode = models.CharField('Metode', max_length=15, choices=METODE_CHOICES)
    nilai = models.DecimalField(
        'Nilai', max_digits=12, decimal_places=2, null=True, blank=True)
    sumber = models.TextField('Sumber', blank=True)
    label_anonim = models.CharField('Label Anonim', max_length=20, blank=True)
    catatan = models.TextField('Catatan', blank=True)
    sumber_isian = models.JSONField('Sumber Isian', default=dict, blank=True)

    class Meta:
        verbose_name = 'Benchmark Indikator'
        verbose_name_plural = 'Benchmark Indikator'
        ordering = ['indikator_id', 'tahun', 'metode', 'label_anonim']
        constraints = [
            models.UniqueConstraint(
                fields=['indikator', 'tahun', 'metode'],
                condition=~models.Q(metode='RS_SETARA'), name='uniq_benchmark_metode',
                violation_error_message='Benchmark metode ini pada tahun itu sudah ada.',
            ),
            models.UniqueConstraint(
                fields=['indikator', 'tahun', 'label_anonim'],
                condition=models.Q(metode='RS_SETARA'), name='uniq_benchmark_rs_setara',
                violation_error_message='Rumah sakit pembanding ini sudah dicatat.',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(metode='RS_SETARA', label_anonim__in=[
                        f'RS Pembanding {huruf}' for huruf in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'])
                    | (~models.Q(metode='RS_SETARA') & models.Q(label_anonim=''))
                ),
                name='proker_benchmark_label_anonim',
                violation_error_message=(
                    'Label pembanding hanya "RS Pembanding A" sampai "RS Pembanding Z", dan '
                    'hanya untuk rumah sakit setara.'),
            ),
        ]

    def __str__(self):
        return f'{self.indikator_id} {self.tahun} {self.metode} {self.label_anonim}'.strip()


# Survei kepuasan pasien/keluarga rawat inap. Responden adalah pasien: yang disimpan hanya
# butir, lima isian identitas di bawah, dua saran, dan (mode petugas) No. RM. Nama tidak ada.
# Label disalin dari berkas kutipan proker v5 baris 382-385: kunci -> (label, jenis isian),
# jenis berupa tuple pilihan, date, atau int.
SKEMA_IDENTITAS = {
    'hubungan': ('Hubungan dengan Pasien', ('Pasien', 'Keluarga')),
    'kelas': ('Kelas Perawatan', ('VIP/I', 'II', 'III')),
    'tanggal_pengisian': ('Tanggal Pengisian', date),
    'lama_dirawat_hari': ('Lama Dirawat', int),
    'pembiayaan': ('Jenis Pembiayaan', ('BPJS', 'Asuransi', 'Umum')),
}
# Batas atas angka agar isian lama dirawat tidak bisa dipakai menitipkan nomor pengenal.
MAKS_LAMA_DIRAWAT_HARI = 999


def bersihkan_identitas(data):
    """Sisakan hanya kunci SKEMA_IDENTITAS bernilai sah; selain itu dibuang.

    Nilai ikut diperiksa agar teks bebas tidak masuk lewat kunci yang sah.
    """
    bersih = {}
    if not isinstance(data, dict):
        return bersih
    for kunci, (_label, jenis) in SKEMA_IDENTITAS.items():
        nilai = data.get(kunci)
        if jenis is date:
            try:
                tanggal = nilai if type(nilai) is date else date.fromisoformat(nilai)
            except (TypeError, ValueError):
                continue
            bersih[kunci] = tanggal.isoformat()
        elif jenis is int:
            if type(nilai) is int and 0 <= nilai <= MAKS_LAMA_DIRAWAT_HARI:
                bersih[kunci] = nilai
        elif nilai in jenis:
            bersih[kunci] = nilai
    return bersih


class InstrumenSurvei(models.Model):
    """Master instrumen survei; diisi perintah ``seed_proker_master``."""

    JENIS_CHOICES = [('RANAP', 'Rawat Inap')]

    kode = models.CharField('Kode', max_length=30, unique=True)
    judul = models.CharField('Judul', max_length=200)
    jenis = models.CharField('Jenis', max_length=10, choices=JENIS_CHOICES)
    aktif = models.BooleanField('Aktif', default=True)

    class Meta:
        verbose_name = 'Instrumen Survei'
        verbose_name_plural = 'Instrumen Survei'
        ordering = ['kode']

    def __str__(self):
        return f'{self.kode} - {self.judul}'


class ButirSurvei(models.Model):
    # Nama variabel disalin dari berkas kutipan baris 394, 398, 402, 406, 410.
    VARIABEL_CHOICES = [
        ('D', 'PELAYANAN DOKTER (DPJP & DOKTER JAGA)'),
        ('P', 'PELAYANAN PERAWAT'),
        ('G', 'PELAYANAN GIZI'),
        ('F', 'FASILITAS RUANG RAWAT INAP'),
        ('T', 'VARIABEL TAMBAHAN (KOORDINASI, KESELAMATAN, ADMINISTRASI & KEPUASAN UMUM)'),
    ]

    instrumen = models.ForeignKey(
        InstrumenSurvei, on_delete=models.CASCADE, related_name='butir',
        verbose_name='Instrumen',
    )
    kode = models.CharField('Kode', max_length=10)
    variabel = models.CharField('Variabel', max_length=1, choices=VARIABEL_CHOICES)
    teks = models.TextField('Butir Pernyataan')
    urutan = models.PositiveSmallIntegerField('Urutan')
    label_skala = models.JSONField('Label Skala', default=list, blank=True)

    class Meta:
        verbose_name = 'Butir Survei'
        verbose_name_plural = 'Butir Survei'
        ordering = ['instrumen_id', 'urutan', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['instrumen', 'kode'], name='uniq_butir_survei_kode'),
        ]

    def __str__(self):
        return f'{self.kode} - {self.teks}'


class TautanSurvei(models.Model):
    """Tautan publik (QR) satu unit; token tidak memuat identitas unit."""

    unit = models.ForeignKey(
        'akreditasi.UnitKerja', on_delete=models.CASCADE, related_name='tautan_survei',
        verbose_name='Unit Kerja',
    )
    instrumen = models.ForeignKey(
        InstrumenSurvei, on_delete=models.PROTECT, related_name='tautan',
        verbose_name='Instrumen',
    )
    token = models.CharField('Token', max_length=64, unique=True)
    aktif = models.BooleanField('Aktif', default=True)
    dibuat_at = models.DateTimeField('Dibuat', auto_now_add=True)
    dibuat_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='tautan_survei_dibuat', verbose_name='Dibuat Oleh',
    )

    class Meta:
        verbose_name = 'Tautan Survei'
        verbose_name_plural = 'Tautan Survei'
        ordering = ['unit_id', '-dibuat_at', '-pk']

    def __str__(self):
        return f'Tautan survei {self.pk}'


class ResponSurvei(models.Model):
    MODE_CHOICES = [
        ('PUBLIK', 'Diisi sendiri'),
        ('PETUGAS', 'Bersama petugas'),
    ]

    unit = models.ForeignKey(
        'akreditasi.UnitKerja', on_delete=models.PROTECT, related_name='respon_survei',
        verbose_name='Unit Kerja',
    )
    instrumen = models.ForeignKey(
        InstrumenSurvei, on_delete=models.PROTECT, related_name='respon',
        verbose_name='Instrumen',
    )
    tautan = models.ForeignKey(
        TautanSurvei, null=True, blank=True, on_delete=models.SET_NULL, related_name='respon',
        verbose_name='Tautan',
    )
    mode = models.CharField('Mode', max_length=7, choices=MODE_CHOICES)
    no_rm = models.CharField('Nomor Rekam Medis (Opsional)', max_length=30, blank=True)
    identitas = models.JSONField('Identitas Responden', default=dict, blank=True)
    # Pertanyaan bagian D, berkas kutipan baris 417 dan 420.
    saran_1 = models.CharField(
        'Hal terbaik yang paling dirasakan selama dirawat di bangsal ini',
        max_length=1000, blank=True)
    saran_2 = models.CharField(
        'Saran atau bagian pelayanan/fasilitas yang perlu segera diperbaiki',
        max_length=1000, blank=True)
    ip_hash = models.CharField('Hash IP', max_length=64, blank=True)
    # Kunci sekali pakai dari formulir: kiriman ganda tidak membuat dua respons.
    kunci_kirim = models.UUIDField(
        'Kunci Kirim', null=True, blank=True, unique=True, editable=False)
    dibuat_at = models.DateTimeField('Dikirim', auto_now_add=True)
    dibuat_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='respon_survei_dibuat', verbose_name='Dicatat Oleh',
    )
    # Menentukan bulan hitungan (rekap, kandidat, capaian); dibuat_at hanya untuk batas kiriman.
    tanggal_periode = models.DateField(
        'Tanggal Periode', default=timezone.localdate, db_default=Now())
    # Respons yang dikeluarkan validator tetap tersimpan tetapi tidak dihitung di mana pun.
    dikeluarkan_at = models.DateTimeField('Dikeluarkan', null=True, blank=True)
    dikeluarkan_oleh = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='respon_survei_dikeluarkan', verbose_name='Dikeluarkan Oleh',
    )
    alasan_keluar = models.CharField(
        'Alasan Dikeluarkan', max_length=200, blank=True, db_default='')

    class Meta:
        verbose_name = 'Respons Survei'
        verbose_name_plural = 'Respons Survei'
        ordering = ['-dibuat_at', '-pk']
        indexes = [
            models.Index(fields=['unit', 'ip_hash', 'dibuat_at'], name='idx_respon_survei_batas'),
            models.Index(fields=['unit', 'tanggal_periode'], name='idx_respon_survei_periode'),
        ]
        constraints = [
            # Isian publik anonim: tanpa No. RM dan tanpa akun pengisi.
            models.CheckConstraint(
                condition=(
                    models.Q(mode='PETUGAS')
                    | models.Q(mode='PUBLIK', no_rm='', dibuat_oleh__isnull=True)
                ),
                name='proker_respon_publik_anonim',
            ),
        ]

    def __str__(self):
        return f'Respons survei {self.pk}'

    def save(self, *args, **kwargs):
        # Satu-satunya tempat penyaringan identitas; bulk_create dan update() melewatinya.
        self.identitas = bersihkan_identitas(self.identitas)
        super().save(*args, **kwargs)


class JawabanSurvei(models.Model):
    respons = models.ForeignKey(
        ResponSurvei, on_delete=models.CASCADE, related_name='jawaban', verbose_name='Respons',
    )
    butir = models.ForeignKey(
        ButirSurvei, on_delete=models.PROTECT, related_name='jawaban', verbose_name='Butir',
    )
    nilai = models.PositiveSmallIntegerField(
        'Nilai', validators=[MinValueValidator(1), MaxValueValidator(5)])

    class Meta:
        verbose_name = 'Jawaban Survei'
        verbose_name_plural = 'Jawaban Survei'
        ordering = ['respons_id', 'butir_id']
        constraints = [
            models.UniqueConstraint(fields=['respons', 'butir'], name='uniq_jawaban_survei'),
            models.CheckConstraint(
                condition=models.Q(nilai__gte=1, nilai__lte=5),
                name='proker_jawaban_nilai_1_5',
            ),
        ]

    def __str__(self):
        return f'{self.respons_id} {self.butir_id}: {self.nilai}'
