"""Tindakan Poliklinik Bedah: master tindakan, BMHP, stok depo, dan pelaksanaan (dokumen v2.3, Langkah 9).

Master tindakan, kode ICD-9-CM acuan, dan komponen BMHP berasal dari tabel dokumen; kode ICD-9-CM
hanya ditautkan bila ada di ``klinis.MasterIcd9``. BMHP memakai ``klinis.ProdukFarmasi`` berjenis
BMHP (master yang sudah ada). Tagihan jasa memakai ``TindakanAsesmen`` dan ``BillingItem`` yang ada.
Tidak ada tarif atau jumlah standar yang dikarang: kolom itu kosong sampai diisi master tarif.
"""
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

PELAKSANA_DPJP = 'DPJP'
PELAKSANA_RESIDEN = 'UMUM_RESIDEN'
PELAKSANA_PERAWAT = 'PERAWAT'
PELAKSANA_CHOICES = [
    (PELAKSANA_DPJP, 'Dokter DPJP'),
    (PELAKSANA_RESIDEN, 'Dokter Umum / Residen (dengan supervisi)'),
    (PELAKSANA_PERAWAT, 'Perawat / Ners'),
]
PERAN_PERAWAT_CHOICES = [
    ('MANDIRI', 'Mandiri sesuai RKK'),
    ('ASISTENSI', 'Asistensi dan mini time-out'),
]
SISI_TINDAKAN_CHOICES = [
    ('KANAN', 'Kanan (Dextra)'), ('KIRI', 'Kiri (Sinistra)'), ('BILATERAL', 'Bilateral'),
    ('MEDIAN', 'Median / Tidak Terkait Sisi'),
]


class TindakanPoliMaster(models.Model):
    """Satu baris tabel Master Tindakan Poliklinik Bedah."""
    kode = models.SlugField('Kode', max_length=60, unique=True)
    nama = models.CharField('Nama tindakan', max_length=200)
    urutan = models.PositiveIntegerField(default=0)
    dokter_boleh = models.BooleanField('Dokter berwenang', default=True)
    perawat_peran = models.CharField('Peran perawat', max_length=10, choices=PERAN_PERAWAT_CHOICES)
    invasif = models.BooleanField('Wajib mini time-out', default=False)
    picu_pa = models.BooleanField('Pemicu kirim jaringan ke PA', default=False)
    tanpa_tindakan = models.BooleanField('Tidak ada tindakan tambahan', default=False)
    aktif = models.BooleanField(default=True)
    sumber = models.CharField(max_length=120, blank=True)
    # Isi penjelasan informed consent; kosong tampil sebagai "belum ditetapkan".
    tujuan = models.TextField('Tujuan tindakan', blank=True, default='')
    risiko = models.TextField(blank=True, default='')
    komplikasi = models.TextField(blank=True, default='')
    alternatif = models.TextField('Alternatif tindakan', blank=True, default='')

    class Meta:
        ordering = ['urutan', 'pk']

    def __str__(self):
        return self.nama

    def pelaksana_boleh(self):
        """Kode pelaksana yang boleh menjadi pelaksana utama tindakan ini."""
        boleh = []
        if self.dokter_boleh:
            boleh += [PELAKSANA_DPJP, PELAKSANA_RESIDEN]
        if self.perawat_peran == 'MANDIRI':
            boleh.append(PELAKSANA_PERAWAT)
        return boleh


class TindakanPoliIcd9(models.Model):
    """Kode ICD-9-CM acuan master tindakan yang ada di master sistem."""
    master = models.ForeignKey(TindakanPoliMaster, on_delete=models.CASCADE, related_name='kode_icd9')
    icd9 = models.ForeignKey('klinis.MasterIcd9', on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['master', 'icd9__kode']
        constraints = [models.UniqueConstraint(fields=['master', 'icd9'], name='unik_tindakan_poli_icd9')]


class TindakanPoliBmhp(models.Model):
    """Komponen BMHP utama sebuah tindakan; ``jumlah_standar`` kosong sampai diatur."""
    master = models.ForeignKey(TindakanPoliMaster, on_delete=models.CASCADE, related_name='komponen_bmhp')
    produk = models.ForeignKey('klinis.ProdukFarmasi', on_delete=models.PROTECT, related_name='+')
    jumlah_standar = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                         validators=[MinValueValidator(0)])

    class Meta:
        ordering = ['master', 'produk__nama']
        constraints = [models.UniqueConstraint(fields=['master', 'produk'], name='unik_tindakan_poli_bmhp')]


class StokDepo(models.Model):
    """Saldo BMHP di depo atau ruang tindakan. Tanpa baris berarti stok belum diatur."""
    unit = models.ForeignKey('akreditasi.UnitKerja', on_delete=models.PROTECT, related_name='+')
    produk = models.ForeignKey('klinis.ProdukFarmasi', on_delete=models.PROTECT, related_name='+')
    jumlah = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['unit', 'produk'], name='unik_stok_depo'),
            models.CheckConstraint(condition=Q(jumlah__gte=0), name='stok_depo_tidak_negatif'),
        ]


class TindakanBedahPoli(models.Model):
    """Satu tindakan poli yang sudah dilaksanakan pada satu kunjungan Bedah."""
    kunjungan = models.ForeignKey('pasien.KunjunganPasien', on_delete=models.PROTECT,
                                  related_name='tindakan_bedah_poli')
    permintaan_id = models.UUIDField('ID permintaan (anti kirim ganda)', unique=True)
    master = models.ForeignKey(TindakanPoliMaster, on_delete=models.PROTECT, related_name='+')
    icd9 = models.ForeignKey('klinis.MasterIcd9', null=True, blank=True, on_delete=models.PROTECT,
                             related_name='+')
    pelaksana = models.CharField(max_length=14, choices=PELAKSANA_CHOICES)
    supervisor_nama = models.CharField(max_length=150, blank=True)
    sisi = models.CharField(max_length=10, choices=SISI_TINDAKAN_CHOICES, blank=True)
    regio = models.CharField('Regio tubuh', max_length=200, blank=True)
    jumlah_lesi = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    catatan = models.TextField(blank=True)
    # Butir intervensi keperawatan (SIKI) dari asuhan perawat Langkah 8 yang dikerjakan lewat tindakan ini.
    asuhan = models.ForeignKey('pasien.AsuhanPpa', null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='+')
    siki_kode = models.CharField(max_length=20, blank=True, default='')
    siki_nama = models.CharField(max_length=255, blank=True, default='')
    invasif = models.BooleanField(default=False)
    timeout_pasien = models.BooleanField(default=False)
    timeout_tindakan = models.BooleanField(default=False)
    timeout_sisi = models.BooleanField(default=False)
    timeout_alat = models.BooleanField(default=False)
    timeout_at = models.DateTimeField(null=True, blank=True)
    informed_consent = models.BooleanField('Informed consent diberikan', default=False)
    informed_consent_at = models.DateTimeField(null=True, blank=True)
    timeout_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name='+')
    tindakan_asesmen = models.OneToOneField('pasien.TindakanAsesmen', null=True, blank=True,
                                            on_delete=models.SET_NULL, related_name='tindakan_bedah')
    pesanan_pa = models.ForeignKey('pasien.OrderPenunjang', null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='+')
    stok_dipotong_at = models.DateTimeField(null=True, blank=True)
    dicatat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                     related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [
            models.CheckConstraint(condition=Q(jumlah_lesi__gte=1), name='tindakan_bedah_lesi_positif'),
            models.CheckConstraint(
                condition=Q(invasif=False) | Q(timeout_pasien=True, timeout_tindakan=True,
                                                timeout_sisi=True, timeout_alat=True,
                                                timeout_at__isnull=False),
                name='tindakan_bedah_invasif_wajib_timeout'),
        ]

    def __str__(self):
        return f'{self.master.nama} ({self.kunjungan.no_kunjungan})'


class PemakaianBmhp(models.Model):
    """BMHP yang dipakai pada satu tindakan, dengan tagihannya bila harga ada di master."""
    tindakan = models.ForeignKey(TindakanBedahPoli, on_delete=models.CASCADE, related_name='pemakaian')
    produk = models.ForeignKey('klinis.ProdukFarmasi', on_delete=models.PROTECT, related_name='+')
    jumlah = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    stok_tercatat = models.BooleanField('Stok depo dikurangi', default=False)
    billing_item = models.ForeignKey('pasien.BillingItem', null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['pk']
        constraints = [
            models.UniqueConstraint(fields=['tindakan', 'produk'], name='unik_pemakaian_bmhp'),
            models.CheckConstraint(condition=Q(jumlah__gt=0), name='pemakaian_bmhp_positif'),
        ]


class MutasiStok(models.Model):
    """Jejak pengurangan stok; satu baris per tindakan dan stok, sehingga tidak dapat ganda."""
    stok = models.ForeignKey(StokDepo, on_delete=models.PROTECT, related_name='mutasi')
    tindakan = models.ForeignKey(TindakanBedahPoli, on_delete=models.PROTECT, related_name='mutasi_stok')
    jumlah = models.DecimalField('Perubahan (negatif = keluar)', max_digits=12, decimal_places=2)
    saldo_setelah = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['stok', 'tindakan'], name='unik_mutasi_stok_tindakan')]


class ConsentTindakanPoli(models.Model):
    """Persetujuan atau penolakan tindakan poli yang ditandatangani di layar.

    Hanya menambah: keputusan baru menjadi baris baru dan baris lama tetap tersimpan. ``isi``
    membekukan penjelasan dan pernyataan yang dibaca saat ditandatangani.
    """
    kunjungan = models.ForeignKey('pasien.KunjunganPasien', on_delete=models.PROTECT,
                                  related_name='consent_tindakan')
    master = models.ForeignKey(TindakanPoliMaster, on_delete=models.PROTECT, related_name='+')
    penolakan = models.BooleanField('Penolakan', default=False)
    pemberi = models.CharField('Pemberi persetujuan', max_length=150)
    hubungan = models.CharField('Hubungan dengan pasien', max_length=50, blank=True)
    saksi = models.CharField(max_length=150, blank=True)
    alasan_penolakan = models.CharField('Alasan penolakan', max_length=500, blank=True)
    pemberi_info = models.CharField('Dokter pemberi informasi', max_length=150)
    isi = models.JSONField(default=dict, editable=False)
    diberikan_at = models.DateTimeField(auto_now_add=True)
    dicatat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                     related_name='+')

    class Meta:
        ordering = ['pk']
        verbose_name = 'Consent Tindakan Poli'
        verbose_name_plural = 'Consent Tindakan Poli'


class TandaTanganConsentTindakan(models.Model):
    """Tanda tangan kanvas consent tindakan poli; byte PNG disimpan di baris (tabel ber-RLS).

    Bentuknya sama dengan tanda tangan consent penunjang, jadi ``ttd_consent`` dapat dipakai.
    """
    PENANDA_CHOICES = [('PASIEN', 'Pasien'), ('WALI', 'Wali'), ('SAKSI', 'Saksi'), ('DOKTER', 'Dokter')]

    consent = models.ForeignKey(ConsentTindakanPoli, on_delete=models.CASCADE, related_name='ttd')
    penanda = models.CharField(max_length=10, choices=PENANDA_CHOICES)
    gambar = models.BinaryField(editable=False)
    sha256 = models.CharField(max_length=64)
    ukuran = models.PositiveIntegerField()
    dicatat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                     related_name='+')
    dicatat_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['consent', 'penanda'],
                                    name='unik_ttd_tindakan_per_penanda'),
            models.UniqueConstraint(fields=['consent'], condition=Q(penanda__in=['PASIEN', 'WALI']),
                                    name='unik_ttd_tindakan_pasien_atau_wali'),
        ]
