from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

#: Lima kelompok obat kontraindikasi kehamilan dari matriks §9a (ADR-15).
#: Ini satu-satunya daftar kanonik: ``pasien.services.pregnancy_safety``
#: mengimpornya, jadi tidak ada salinan kedua yang dapat menyimpang.
PREGNANCY_CLASS_CODES = ('ACEI', 'ARB', 'ARNI', 'STATIN', 'WARFARIN')
PREGNANCY_CLASS_CHOICES = [
    ('ACEI', 'ACE Inhibitor'),
    ('ARB', 'Angiotensin Receptor Blocker'),
    ('ARNI', 'Angiotensin Receptor-Neprilysin Inhibitor'),
    ('STATIN', 'Statin'),
    ('WARFARIN', 'Warfarin'),
]


class KategoriPenunjang(models.Model):
    kode = models.CharField(max_length=80, unique=True)
    nama = models.CharField(max_length=200)
    level = models.PositiveSmallIntegerField(choices=[(1,'Kategori'),(2,'Instalasi'),(3,'Kelompok')])
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='children')
    active = models.BooleanField(default=True)
    urutan = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['urutan','kode']

    def __str__(self):
        return self.nama

    def clean(self):
        super().clean()
        if self.level not in (1,2,3) or (self.level == 1 and self.parent_id) or (self.level > 1 and not self.parent_id):
            raise ValidationError('Hierarki penunjang tidak valid.')
        if self.parent_id and (self.parent_id == self.pk or self.parent.level != self.level - 1):
            raise ValidationError('Tingkat induk penunjang tidak sesuai.')


class ItemPenunjang(models.Model):
    kode = models.CharField(max_length=100, unique=True)
    nama = models.CharField(max_length=255)
    group = models.ForeignKey(KategoriPenunjang, on_delete=models.PROTECT, related_name='items')
    jenis_order = models.CharField(max_length=15, choices=[('LAB','Lab'),('RADIOLOGI','Imaging'),('EKG','EKG'),('LAINNYA','Lainnya')])
    destination = models.ForeignKey('akreditasi.UnitKerja', null=True, blank=True, on_delete=models.PROTECT)
    active = models.BooleanField(default=False)
    source_version = models.CharField(max_length=200)
    source_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    preparation_schema = models.JSONField(default=dict, blank=True)
    variants = models.JSONField(default=dict, blank=True)
    is_panel = models.BooleanField(default=False)
    butuh_consent = models.BooleanField(default=False)

    class Meta:
        ordering = ['kode']

    def __str__(self):
        return self.nama

    def clean(self):
        super().clean()
        if self.group.level != 3:
            raise ValidationError('Item harus berada dalam kelompok tingkat 3.')
        if self.active and not (self.source_version and self.reviewed_by_id and self.destination_id):
            raise ValidationError('Aktivasi memerlukan sumber, reviewer dan unit tujuan.')


class NilaiRujukan(models.Model):
    """Nilai rujukan laboratorium per item/parameter, menurut jenis kelamin dan rentang usia (hari).

    Baris berstatus resmi hanya bila ``disahkan_at`` dan ``disahkan_oleh`` terisi.
    ``parameter`` kosong berarti item tunggal. ``usia_maks_hari`` kosong berarti tanpa batas atas.
    """
    JK_CHOICES = [('SEMUA', 'Semua'), ('L', 'Laki-laki'), ('P', 'Perempuan')]

    item = models.ForeignKey(ItemPenunjang, on_delete=models.CASCADE, related_name='nilai_rujukan')
    parameter = models.CharField(max_length=100, blank=True)
    satuan = models.CharField(max_length=30, blank=True)
    jenis_kelamin = models.CharField(max_length=7, choices=JK_CHOICES, default='SEMUA')
    usia_min_hari = models.PositiveIntegerField(default=0)
    usia_maks_hari = models.PositiveIntegerField(null=True, blank=True)
    batas_bawah = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    batas_atas = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    disahkan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    disahkan_at = models.DateTimeField(null=True, blank=True)
    sumber = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['item_id', 'parameter', 'jenis_kelamin', 'usia_min_hari']

    def __str__(self):
        return f'{self.item_id} {self.parameter} {self.jenis_kelamin} {self.usia_min_hari}-{self.usia_maks_hari}'

    @property
    def resmi(self):
        return bool(self.disahkan_at and self.disahkan_oleh_id)

    # Kolom yang membentuk nilai rujukan; terkunci setelah baris disahkan.
    KOLOM_TERKUNCI = ('item_id', 'parameter', 'satuan', 'jenis_kelamin', 'usia_min_hari',
                      'usia_maks_hari', 'batas_bawah', 'batas_atas')

    def clean(self):
        super().clean()
        for nama in ('batas_bawah', 'batas_atas'):
            nilai = getattr(self, nama)
            if nilai is not None and not Decimal(nilai).is_finite():
                raise ValidationError(f'{nama} harus berupa angka berhingga.')
        if self.batas_bawah is None and self.batas_atas is None:
            raise ValidationError('Baris rujukan memerlukan sedikitnya satu batas.')
        if self.batas_bawah is not None and self.batas_atas is not None and self.batas_bawah > self.batas_atas:
            raise ValidationError('Batas bawah tidak boleh melebihi batas atas.')
        if self.usia_maks_hari is not None and self.usia_maks_hari < self.usia_min_hari:
            raise ValidationError('Usia maksimum tidak boleh kurang dari usia minimum.')

    def save(self, *args, **kwargs):
        self.clean()
        if self.pk:
            lama = NilaiRujukan.objects.filter(pk=self.pk).first()
            if lama is not None and lama.resmi and any(
                    getattr(lama, k) != getattr(self, k) for k in self.KOLOM_TERKUNCI):
                raise ValidationError('Baris rujukan yang sudah disahkan tidak dapat diubah; buat baris baru.')
        super().save(*args, **kwargs)


class TarifPenunjang(models.Model):
    """Harga satuan satu item penunjang per penjamin, berlaku per periode.

    Baris hanya dibuat bila nominalnya punya sumber otoritatif (ADR-4/ADR-10).
    Item tanpa baris berarti tarif belum ditetapkan — bukan Rp 0 — dan pemanggil
    wajib menunda tagihan, bukan mengarang nominal.
    """
    PENJAMIN_CHOICES = [
        ('UMUM', 'Umum'),
        ('BPJS', 'BPJS'),
        ('ASURANSI', 'Asuransi'),
    ]

    item = models.ForeignKey(ItemPenunjang, on_delete=models.PROTECT, related_name='tarif_penunjang')
    penjamin = models.CharField('Penjamin', max_length=12, choices=PENJAMIN_CHOICES)
    nominal = models.DecimalField('Nominal (Rp)', max_digits=12, decimal_places=2)
    valid_from = models.DateField('Berlaku Sejak')
    valid_to = models.DateField('Berlaku Sampai', null=True, blank=True)
    jasa_tindakan = models.DecimalField('Jasa Tindakan (Rp)', max_digits=12, decimal_places=2, null=True, blank=True)
    biaya_alat = models.DecimalField('Biaya Alat (Rp)', max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        verbose_name = 'Tarif Penunjang'
        verbose_name_plural = 'Tarif Penunjang'
        ordering = ['item', 'penjamin', '-valid_from']
        constraints = [
            models.UniqueConstraint(
                fields=['item', 'penjamin', 'valid_from'],
                name='unique_tarif_penunjang_periode',
            ),
            models.CheckConstraint(
                condition=Q(jasa_tindakan__isnull=True, biaya_alat__isnull=True) | Q(
                    jasa_tindakan__isnull=False,
                    biaya_alat__isnull=False,
                    nominal=F('jasa_tindakan') + F('biaya_alat'),
                ),
                name='tarif_penunjang_komponen_sama_nominal',
            ),
        ]

    def __str__(self):
        return f'{self.item.kode} / {self.penjamin}: {self.nominal}'

    def clean(self):
        super().clean()
        if self.nominal is None or self.nominal <= 0:
            raise ValidationError('Nominal tarif penunjang harus lebih besar dari 0.')
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError('valid_to tidak boleh sebelum valid_from.')
        if (self.jasa_tindakan is None) != (self.biaya_alat is None):
            raise ValidationError('Jasa tindakan dan biaya alat diisi bersamaan.')
        if self.jasa_tindakan is not None:
            if self.jasa_tindakan < 0 or self.biaya_alat < 0:
                raise ValidationError('Komponen tarif tidak boleh bernilai negatif.')
            if self.nominal is not None and self.jasa_tindakan + self.biaya_alat != self.nominal:
                raise ValidationError('Jumlah komponen harus sama dengan nominal tarif.')

class KelasTerapiObat(models.Model):
    kode = models.CharField(max_length=80, unique=True)
    nama = models.CharField(max_length=200)
    kind = models.CharField(max_length=8, default='OBAT', choices=[('OBAT','Obat'),('BMHP','BMHP')])
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.nama


class GenerikObat(models.Model):
    kode = models.CharField(max_length=100, unique=True)
    nama = models.CharField(max_length=200)
    kelas = models.ForeignKey(KelasTerapiObat, on_delete=models.PROTECT, related_name='generics')
    bentuk = models.CharField(max_length=30)
    dispense_unit = models.CharField(max_length=30)
    strength = models.CharField(max_length=100, blank=True)
    conversion = models.JSONField(default=dict, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.nama


class ProdukFarmasi(models.Model):
    kode = models.CharField(max_length=100, unique=True)
    nama = models.CharField(max_length=200)
    generik = models.ForeignKey(GenerikObat, on_delete=models.PROTECT, related_name='products')
    kind = models.CharField(max_length=8, default='OBAT', choices=[('OBAT','Obat'),('BMHP','BMHP')])
    kfa_code = models.CharField(max_length=50, blank=True)
    pack = models.CharField(max_length=100, blank=True)
    flags = models.JSONField(default=list, blank=True)
    #: AMBIGU-17(a): kelompok kontraindikasi kehamilan per produk, diisi dari
    #: master — bukan daftar molekul di kode. ``pregnancy_class`` menyimpan
    #: kodenya (ACEI/ARB/ARNI/STATIN/WARFARIN); ``pregnancy_contra`` adalah
    #: kolom boolean yang dapat difilter ORM untuk laporan tanpa membandingkan
    #: string. Keduanya selalu konsisten: ``clean()`` menolak satu tanpa yang lain.
    pregnancy_contra = models.BooleanField(default=False)
    pregnancy_class = models.CharField(max_length=12, blank=True, choices=PREGNANCY_CLASS_CHOICES)
    pregnancy_class_source = models.CharField(max_length=200, blank=True)
    tall_man_label = models.CharField(max_length=200, blank=True)
    allowed_routes = models.JSONField(default=list, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    active = models.BooleanField(default=False)
    source_version = models.CharField(max_length=200)
    source_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)

    def __str__(self):
        return self.nama

    def clean(self):
        super().clean()
        allowed = {'LASA','HIGH_ALERT','OOT','NARKOTIKA','PSIKOTROPIKA','PPRA'}
        if not isinstance(self.flags,list) or any(flag not in allowed for flag in self.flags):
            raise ValidationError('Flag risiko obat tidak dikenal.')
        if self.active and not (self.reviewed_by_id and self.source_version):
            raise ValidationError('Aktivasi produk memerlukan sumber dan reviewer.')
        if self.price is not None and self.price < 0:
            raise ValidationError('Harga tidak boleh negatif.')
        if self.pregnancy_class and self.pregnancy_class not in PREGNANCY_CLASS_CODES:
            raise ValidationError('Kelompok kontraindikasi kehamilan tidak dikenal.')
        if bool(self.pregnancy_class) != self.pregnancy_contra:
            raise ValidationError(
                'pregnancy_contra dan pregnancy_class harus diisi bersama.')


class KomposisiProdukFarmasi(models.Model):
    produk = models.ForeignKey(ProdukFarmasi, on_delete=models.PROTECT, related_name='ingredients')
    ingredient_code = models.CharField(max_length=100)
    nama = models.CharField(max_length=200)
    strength = models.DecimalField(max_digits=12, decimal_places=4)
    unit = models.CharField(max_length=30)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['produk','ingredient_code'],name='unique_product_ingredient')]


class KeanggotaanFormularium(models.Model):
    produk = models.ForeignKey(ProdukFarmasi, on_delete=models.PROTECT, related_name='formularies')
    jenis = models.CharField(max_length=8, choices=[('FORNAS','Fornas'),('RS','Formularium RS')])
    source_version = models.CharField(max_length=200)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    restrictions = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class MedicationPolicy(models.Model):
    version = models.CharField(max_length=100, unique=True)
    source = models.CharField(max_length=200)
    rules = models.JSONField(default=dict)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
