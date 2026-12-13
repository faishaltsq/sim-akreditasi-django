from django.contrib import admin
from . import expansion_admin
from . import professional_admin
from . import apm_admin
from .models import (
    Pasien, Ruangan, Bed, KunjunganPasien, AsesmenRisikoKlinis,
    CPPT, BillingItem, DischargeRecord, ResepElektronik, ResepDetail,
    KorelasiEpAsesmen, LampiranAsesmen, TindakanAsesmen, ApmAksesStruk
)

class KorelasiEpAsesmenInline(admin.TabularInline):
    model = KorelasiEpAsesmen
    extra = 0
    fields = ['standard_item', 'status', 'catatan', 'diverifikasi_oleh', 'diverifikasi_pada']

class TindakanAsesmenInline(admin.TabularInline):
    model = TindakanAsesmen
    def _protected(self,obj):
        from django.conf import settings
        return obj and (obj.tindakan_asesmen.filter(professional_service__isnull=False).exists() or obj.jenis_kunjungan=='IGD' and getattr(settings,'IGD_PROFESSIONAL_CARE_ENABLED',False))
    def has_change_permission(self,request,obj=None):return not self._protected(obj) and super().has_change_permission(request,obj)
    def has_add_permission(self,request,obj=None):return not self._protected(obj) and super().has_add_permission(request,obj)
    def has_delete_permission(self,request,obj=None):return not self._protected(obj) and super().has_delete_permission(request,obj)
    extra = 0
    fields = ['urutan', 'jenis', 'kode', 'nama', 'sumber_data', 'tarif_acuan', 'tarif',
              'catatan_tarif', 'standard_item', 'ep_status']
    raw_id_fields = ['icd9', 'siki', 'standard_item', 'billing_item']

@admin.register(Pasien)
class PasienAdmin(admin.ModelAdmin):
    list_display = ['no_rm', 'nama_lengkap', 'jenis_kelamin', 'tanggal_lahir', 'no_bpjs', 'created_at']
    search_fields = ['no_rm', 'nama_lengkap', 'nik', 'no_bpjs']

@admin.register(Ruangan)
class RuanganAdmin(admin.ModelAdmin):
    list_display = ['kode', 'nama', 'kelas', 'jenis', 'kapasitas']
    list_filter = ['kelas', 'jenis']

@admin.register(Bed)
class BedAdmin(admin.ModelAdmin):
    list_display = ['kode_bed', 'ruangan', 'status']
    list_filter = ['status', 'ruangan__kelas']

@admin.register(KunjunganPasien)
class KunjunganPasienAdmin(admin.ModelAdmin):
    list_display = ['no_kunjungan', 'pasien', 'jenis_kunjungan', 'tanggal_masuk', 'status', 'dpjp']
    list_filter = ['jenis_kunjungan', 'status', 'penjamin']
    search_fields = ['no_kunjungan', 'pasien__nama_lengkap', 'pasien__no_rm']
    inlines = [KorelasiEpAsesmenInline, TindakanAsesmenInline]

admin.site.register(AsesmenRisikoKlinis)
admin.site.register(CPPT)
admin.site.register(BillingItem)
admin.site.register(DischargeRecord)

@admin.register(LampiranAsesmen)
class LampiranAsesmenAdmin(admin.ModelAdmin):
    list_display = ['nama_asli', 'kunjungan', 'jenis', 'ukuran', 'diunggah_oleh', 'diunggah_pada']
    list_filter = ['jenis']
    search_fields = ['nama_asli', 'kunjungan__no_kunjungan']
    readonly_fields = ['kunjungan', 'jenis', 'file', 'nama_asli', 'ukuran', 'diunggah_oleh', 'diunggah_pada']

    def has_add_permission(self, request):
        return False



class ResepDetailInline(admin.TabularInline):
    model = ResepDetail
    extra = 1
    fields = ['nama_obat', 'bentuk_sediaan', 'dosis', 'aturan_pakai', 'jumlah', 'harga_satuan', 'catatan_khusus']


@admin.register(ResepElektronik)
class ResepElektronikAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    list_display = ['no_resep', 'kunjungan', 'jenis_resep', 'status', 'tanggal_resep', 'dokter_peresep']
    list_filter = ['status', 'jenis_resep']
    search_fields = ['no_resep', 'kunjungan__pasien__nama_lengkap']
    inlines = [ResepDetailInline]


@admin.register(ApmAksesStruk)
class ApmAksesStrukAdmin(admin.ModelAdmin):
    """Jejak audit pembukaan struk APM — hanya baca."""

    list_display = ['dibuat', 'hasil', 'kunjungan', 'diminta_pk', 'ip']
    list_filter = ['hasil', 'dibuat']
    search_fields = ['ip', 'kunjungan__nomor_antrean', 'kunjungan__pasien__nama_lengkap']
    date_hierarchy = 'dibuat'
    ordering = ['-dibuat']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ── Tindakan Poliklinik Bedah: master, BMHP, dan stok depo ───────────────────
from .tindakan_models import StokDepo, TindakanPoliBmhp, TindakanPoliIcd9, TindakanPoliMaster  # noqa: E402


class TindakanPoliIcd9Inline(admin.TabularInline):
    model = TindakanPoliIcd9
    extra = 0


class TindakanPoliBmhpInline(admin.TabularInline):
    model = TindakanPoliBmhp
    extra = 0


@admin.register(TindakanPoliMaster)
class TindakanPoliMasterAdmin(admin.ModelAdmin):
    list_display = ('nama', 'perawat_peran', 'invasif', 'picu_pa', 'aktif')
    inlines = [TindakanPoliIcd9Inline, TindakanPoliBmhpInline]


@admin.register(StokDepo)
class StokDepoAdmin(admin.ModelAdmin):
    list_display = ('unit', 'produk', 'jumlah')
    list_filter = ('unit',)


# ── Kerangka tarif INA-CBG (estimasi bayangan) ───────────────────────────────
from .casemix_models import AturanPemetaanCbg, PaketInaCbg  # noqa: E402


@admin.register(PaketInaCbg)
class PaketInaCbgAdmin(admin.ModelAdmin):
    list_display = ('kode', 'deskripsi', 'tarif', 'kelas', 'regional', 'versi_tarif', 'berlaku_dari', 'berlaku_sampai')
    search_fields = ('kode', 'deskripsi')
    list_filter = ('versi_tarif', 'kelas', 'regional')


@admin.register(AturanPemetaanCbg)
class AturanPemetaanCbgAdmin(admin.ModelAdmin):
    list_display = ('icd10_awalan', 'icd9_awalan', 'paket', 'prioritas')
    search_fields = ('icd10_awalan', 'icd9_awalan')
    autocomplete_fields = ('paket',)
