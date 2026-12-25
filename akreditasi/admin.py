from django.contrib import admin
from django.utils.html import format_html
from .models import (
    Framework, UnitKerja, Category, StandardItem,
    EvidenceReq, QualityRecord, EvidenceFile, AuditLog, RumahSakitProfile,
    TautanRegulasiEksternal,
)
from .pusat_berkas_regulasi import KETERANGAN_BELUM
from .risiko_models import RenstraRoadmap, RenstraFokusItem, IndikatorMutu, InmUnitMapping


@admin.register(Framework)
class FrameworkAdmin(admin.ModelAdmin):
    list_display = ('name', 'cycle_type', 'version')


@admin.register(UnitKerja)
class UnitKerjaAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'pic_name')
    search_fields = ('name', 'code')


class EvidenceReqInline(admin.TabularInline):
    model = EvidenceReq
    extra = 1


class QualityRecordInline(admin.StackedInline):
    model = QualityRecord
    extra = 0


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'framework', 'order', 'percentage')
    list_filter = ('framework',)
    ordering = ('order',)


@admin.register(StandardItem)
class StandardItemAdmin(admin.ModelAdmin):
    list_display = ('code', 'sub_standard', 'category', 'order')
    list_filter = ('category__framework', 'category')
    search_fields = ('code', 'description')
    inlines = [EvidenceReqInline, QualityRecordInline]


@admin.register(EvidenceReq)
class EvidenceReqAdmin(admin.ModelAdmin):
    list_display = ('standard_item', 'category_type', 'title', 'is_mandatory')
    list_filter = ('category_type',)


@admin.register(QualityRecord)
class QualityRecordAdmin(admin.ModelAdmin):
    list_display = ('standard_item', 'unit', 'score', 'budget_status', 'updated_at')
    list_filter = ('score', 'budget_status', 'unit')


@admin.register(EvidenceFile)
class EvidenceFileAdmin(admin.ModelAdmin):
    list_display = ('file_name', 'requirement', 'version', 'status', 'uploaded_at')
    list_filter = ('status',)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'user', 'aksi', 'model_name', 'object_repr')
    list_filter = ('aksi', 'model_name')
    readonly_fields = ('timestamp',)


@admin.register(RumahSakitProfile)
class RumahSakitProfileAdmin(admin.ModelAdmin):
    list_display = ('name', 'kode_rs', 'kota', 'tipe', 'akreditasi_tahun')


# ── Renstra Roadmap Admin ─────────────────────────────────────────────────────

class RenstraFokusItemInline(admin.TabularInline):
    model = RenstraFokusItem
    extra = 1
    fields = ['nomor', 'nama_fokus', 'indikator_mutu', 'kode_ref', 'target_label', 'satuan', 'unit_kerja_label']
    raw_id_fields = ['indikator_mutu']


@admin.register(RenstraRoadmap)
class RenstraRoadmapAdmin(admin.ModelAdmin):
    list_display = ['tahun', 'preview_badge', 'isu_strategis', 'sub_tema', 'total_fokus', 'urutan', 'aktif']
    list_editable = ['urutan', 'aktif']
    list_filter = ['aktif']
    search_fields = ['isu_strategis', 'sub_tema', 'deskripsi']
    inlines = [RenstraFokusItemInline]

    def preview_badge(self, obj):
        return format_html(
            '<span style="background:{}; color:#fff; padding:4px 10px; border-radius:4px; font-weight:600; font-size:12px;">'
            '<i class="bi {}" style="margin-right:4px;"></i>{}</span>',
            obj.warna_hex, obj.ikon, obj.tahun
        )
    preview_badge.short_description = 'Preview Badge'

    def total_fokus(self, obj):
        return obj.fokus_items.count()
    total_fokus.short_description = 'Jml Fokus'


@admin.register(RenstraFokusItem)
class RenstraFokusItemAdmin(admin.ModelAdmin):
    list_display = ['roadmap', 'nomor', 'nama_fokus', 'indikator_mutu', 'target_label', 'unit_kerja_label']
    list_filter = ['roadmap__tahun']
    search_fields = ['nama_fokus', 'kode_ref', 'unit_kerja_label']
    raw_id_fields = ['indikator_mutu']


class InmUnitMappingInline(admin.TabularInline):
    model = InmUnitMapping
    fk_name = 'indikator'
    extra = 1
    autocomplete_fields = ['unit']
    fields = ['unit', 'role_scope', 'is_pj', 'boleh_input', 'berlaku_mulai']


@admin.register(IndikatorMutu)
class IndikatorMutuAdmin(admin.ModelAdmin):
    list_display = ['kode_indikator', 'nama_indikator', 'jenis', 'unit', 'inm_induk',
                    'target_nilai', 'satuan', 'arah_target', 'aktif']
    list_filter = ['jenis', 'aktif', 'arah_target', 'unit']
    search_fields = ['kode_indikator', 'nama_indikator']
    raw_id_fields = ['unit', 'ep_terkait', 'sasaran_strategis', 'inm_induk']
    inlines = [InmUnitMappingInline]


@admin.register(InmUnitMapping)
class InmUnitMappingAdmin(admin.ModelAdmin):
    list_display = ['indikator', 'unit', 'role_scope', 'is_pj', 'boleh_input', 'berlaku_mulai']
    list_filter = ['is_pj', 'boleh_input', 'role_scope', 'unit']
    search_fields = ['indikator__kode_indikator', 'indikator__nama_indikator', 'unit__code', 'unit__name']
    autocomplete_fields = ['indikator', 'unit']
    list_select_related = ['indikator', 'unit']

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('indikator', 'unit')


@admin.register(TautanRegulasiEksternal)
class TautanRegulasiEksternalAdmin(admin.ModelAdmin):
    list_display = ['urutan', 'nomor', 'judul', 'status', 'url', 'keterangan']
    ordering = ['urutan']
    search_fields = ['nomor', 'judul']

    def save_model(self, request, obj, form, change):
        # URL isian admin dianggap diverifikasi manusia; kosong berarti belum diverifikasi.
        if obj.url and obj.keterangan == KETERANGAN_BELUM:
            obj.keterangan = ''
        elif not obj.url:
            obj.keterangan = KETERANGAN_BELUM
        super().save_model(request, obj, form, change)


from .proker_models import (  # noqa: E402
    ButirSurvei, InstrumenSurvei, PenugasanPMKP, SasaranBSC,
)


@admin.register(PenugasanPMKP)
class PenugasanPMKPAdmin(admin.ModelAdmin):
    list_display = ['user', 'unit', 'peran', 'aktif', 'mulai', 'selesai']
    list_filter = ['peran', 'aktif']
    search_fields = ['user__username', 'unit__code']
    raw_id_fields = ['user', 'unit']
    list_select_related = ['user', 'unit']


@admin.register(SasaranBSC)
class SasaranBSCAdmin(admin.ModelAdmin):
    list_display = ['kode', 'perspektif', 'sasaran', 'aktif']
    list_filter = ['aktif', 'perspektif']
    search_fields = ['kode', 'sasaran']


class ButirSurveiInline(admin.TabularInline):
    model = ButirSurvei
    fields = ['urutan', 'kode', 'variabel', 'teks']
    readonly_fields = fields
    can_delete = False
    max_num = 0


# Hanya untuk menyalakan atau mematikan instrumen; teksnya milik seed_proker_master.
# Respons, jawaban, dan tautan sengaja tidak didaftarkan (data pasien dan token publik).
@admin.register(InstrumenSurvei)
class InstrumenSurveiAdmin(admin.ModelAdmin):
    list_display = ['kode', 'judul', 'jenis', 'aktif']
    list_filter = ['aktif']
    readonly_fields = ['kode', 'judul', 'jenis']
    inlines = [ButirSurveiInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
