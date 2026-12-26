from django.urls import path
from . import views
from . import apm_views
from . import mobile_views
from . import igd_workflow_views
from . import poli_workflow_views
from . import poli_verifikasi_views
from . import ibs_views
from . import bedah_dokumen_views
from . import tindakan_bedah_views
from . import professional_views
from . import pharmacy_views
from . import ancillary_views
from . import notifikasi_kritis_views
from . import peringatan_kritis_views
from . import kontrol_views

app_name = 'pasien'

urlpatterns = [
    path('penunjang/', ancillary_views.worklist, name='ancillary_worklist'),
    path('penunjang/<int:pk>/hasil/', ancillary_views.update_result, name='ancillary_result'),
    path('penunjang/<int:pk>/terima/', ancillary_views.receive_order, name='ancillary_receive'),
    path('penunjang/<int:pk>/lampiran/', ancillary_views.upload_lampiran, name='ancillary_attachment'),
    path('kunjungan/<int:pk>/asesmen-igd/katalog-penunjang/', pharmacy_views.ancillary_catalogue, name='igd_penunjang_catalogue'),
    path('kunjungan/<int:pk>/asesmen-igd/katalog-obat/', pharmacy_views.medication_catalogue, name='igd_medication_catalogue'),
    path('farmasi/ppra/<int:pk>/', pharmacy_views.ppra_decision, name='ppra_decision'),
    path('igd/rekam-final/', igd_workflow_views.igd_workflow_records, name='igd_workflow_records'),
    path('kunjungan/<int:pk>/asesmen-igd/', igd_workflow_views.igd_workflow, name='igd_workflow'),
    path('kunjungan/<int:pk>/asesmen-poli/', poli_workflow_views.poli_workflow, name='poli_workflow'),
    path('kunjungan/<int:pk>/asesmen-poli/langkah/<int:step>/draft/', poli_workflow_views.poli_workflow_draft, name='poli_workflow_draft'),
    path('poli/kunci-buka/', poli_workflow_views.poli_kunci_buka, name='poli_kunci_buka'),
    path('kunjungan/<int:pk>/asesmen-poli/aksi/', poli_workflow_views.poli_workflow_action, name='poli_workflow_action'),
    # Task 11: katalog penunjang jantung untuk dropdown Lapis 2.
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/usulan/', poli_workflow_views.poli_usulan_buat, name='poli_usulan_buat'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/usulan/<int:usulan_pk>/', poli_workflow_views.poli_usulan_putus, name='poli_usulan_putus'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/non-katalog/', poli_workflow_views.poli_penunjang_non_katalog, name='poli_penunjang_non_katalog'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/eksternal/', poli_workflow_views.poli_penunjang_eksternal, name='poli_penunjang_eksternal'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/<int:order_pk>/consent/', poli_workflow_views.poli_penunjang_consent, name='poli_penunjang_consent'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/<int:order_pk>/consent/cetak/', poli_workflow_views.poli_consent_penunjang_cetak, name='poli_consent_penunjang_cetak'),
    path('pengesahan/consent-penunjang/<str:token>/', poli_workflow_views.poli_consent_penunjang_verifikasi, name='poli_consent_penunjang_verifikasi'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/<int:order_pk>/batal/', poli_workflow_views.poli_penunjang_batal, name='poli_penunjang_batal'),
    path('kunjungan/<int:pk>/asesmen-poli/katalog-penunjang/', poli_workflow_views.poli_penunjang_katalog, name='poli_penunjang_katalog'),
    path('kunjungan/<int:pk>/asesmen-poli/penunjang/brosur/', poli_workflow_views.poli_brosur_penunjang, name='poli_brosur_penunjang'),
    path('kunjungan/<int:pk>/asesmen-poli/cppt-contoh/pdf/', poli_workflow_views.poli_cppt_contoh_pdf, name='poli_cppt_contoh_pdf'),
    path('pengesahan/cppt/<str:token>/', poli_workflow_views.poli_cppt_pengesahan, name='poli_cppt_pengesahan'),
    path('kunjungan/<int:pk>/asesmen-poli/ai/<str:jenis>/', poli_workflow_views.poli_ai_saran, name='poli_ai_saran'),
    path('kunjungan/<int:pk>/cek-rujukan/', poli_workflow_views.poli_cek_rujukan, name='poli_cek_rujukan'),
    path('kunjungan/<int:pk>/resep/cari/', poli_workflow_views.poli_resep_cari, name='poli_resep_cari'),
    path('kunjungan/<int:pk>/asuhan/master/', poli_workflow_views.poli_asuhan_master, name='poli_asuhan_master'),
    path('kunjungan/<int:pk>/pratinjau-berkas/', poli_workflow_views.poli_pratinjau_berkas, name='poli_pratinjau_berkas'),
    path('kunjungan/<int:pk>/asuhan/usulan/', poli_workflow_views.poli_asuhan_usulan, name='poli_asuhan_usulan'),
    path('kunjungan/<int:pk>/asuhan/simpan/', poli_workflow_views.poli_asuhan_simpan, name='poli_asuhan_simpan'),
    path('kunjungan/<int:pk>/asuhan/hapus/', poli_workflow_views.poli_asuhan_hapus, name='poli_asuhan_hapus'),
    path('kunjungan/<int:pk>/asesmen-poli/edukasi/pdf/', poli_workflow_views.poli_edukasi_pdf, name='poli_edukasi_pdf'),
    path('kunjungan/<int:pk>/asesmen-poli/edukasi/ekspor/', poli_workflow_views.poli_edukasi_ekspor, name='poli_edukasi_ekspor'),
    path('kunjungan/<int:pk>/asesmen-poli/edukasi/cetak/', poli_workflow_views.poli_edukasi_cetak, name='poli_edukasi_cetak'),
    # F6.6/F6.7: tindakan poliklinik ber-tarif dan pembatalan beralasan.
    path('kunjungan/<int:pk>/asesmen-poli/tindakan/', poli_workflow_views.poli_tindakan_tambah, name='poli_tindakan_tambah'),
    path('kunjungan/<int:pk>/asesmen-poli/tindakan/void/', poli_workflow_views.poli_tindakan_void, name='poli_tindakan_void'),
    path('kunjungan/<int:pk>/asesmen-poli/transfer-igd/', poli_workflow_views.poli_transfer_igd, name='poli_transfer_igd'),
    # F6.8: unggahan dokumen pendukung panel kanan (batas sama dengan IGD).
    path('kunjungan/<int:pk>/asesmen-poli/lampiran/', poli_workflow_views.poli_lampiran_upload, name='poli_lampiran_upload'),
    path('kunjungan/<int:pk>/asesmen-poli/lampiran/<int:lampiran_id>/pdf/', poli_workflow_views.poli_lampiran_unduh, name='poli_lampiran_unduh'),
    path('kunjungan/<int:pk>/asesmen-poli/lampiran/ubah/', poli_workflow_views.poli_lampiran_ubah, name='poli_lampiran_ubah'),
    path('kunjungan/<int:pk>/asesmen-poli/lampiran/gabungan/', poli_workflow_views.poli_lampiran_gabungan, name='poli_lampiran_gabungan'),
    path('kunjungan/<int:pk>/asesmen-poli/cppt/isian/', poli_workflow_views.poli_cppt_isian, name='poli_cppt_isian'),
    path('kunjungan/<int:pk>/asesmen-poli/consent/cetak/', poli_workflow_views.poli_consent_cetak, name='poli_consent_cetak'),
    path('kunjungan/<int:pk>/asesmen-poli/consent/simpan/', poli_workflow_views.poli_consent_tindakan_simpan,
         name='poli_consent_tindakan_simpan'),
    path('kunjungan/<int:pk>/ibs/', ibs_views.ibs_simpan, name='ibs_simpan'),
    path('kunjungan/<int:pk>/ibs/batal/', ibs_views.ibs_batal, name='ibs_batal'),
    path('kunjungan/<int:pk>/ibs/site-marking/', ibs_views.ibs_site_marking, name='ibs_site_marking'),
    path('kunjungan/<int:pk>/ibs/daftar-periksa/', ibs_views.ibs_daftar_periksa, name='ibs_daftar_periksa'),
    path('kunjungan/<int:pk>/ibs/surat-pengantar/', ibs_views.ibs_surat_pengantar, name='ibs_surat_pengantar'),
    path('kunjungan/<int:pk>/ibs/asesmen-pra-bedah/', ibs_views.ibs_asesmen_pra_bedah, name='ibs_asesmen_pra_bedah'),
    path('kunjungan/<int:pk>/ibs/asesmen-pra-bedah/tanda-tangan/<str:peran>/', ibs_views.ibs_asesmen_tanda_tangan, name='ibs_asesmen_tanda_tangan'),
    path('kunjungan/<int:pk>/dokumen-bedah/rm-lengkap/pdf/', bedah_dokumen_views.bedah_rm_lengkap_pdf, name='bedah_rm_lengkap_pdf'),
    path('kunjungan/<int:pk>/dokumen-bedah/insiden/pdf/', bedah_dokumen_views.bedah_insiden_pdf, name='bedah_insiden_pdf'),
    path('kunjungan/<int:pk>/dokumen-bedah/<str:kode>/pdf/', bedah_dokumen_views.bedah_dokumen_pdf, name='bedah_dokumen_pdf'),
    path('kunjungan/<int:pk>/ibs/consent/<str:jenis>/', ibs_views.ibs_consent, name='ibs_consent'),
    path('kunjungan/<int:pk>/ibs/consent/<str:jenis>/cetak/', ibs_views.ibs_consent_cetak, name='ibs_consent_cetak'),
    path('ibs/tiket/', ibs_views.ibs_tiket, name='ibs_tiket'),
    path('ibs/daftar/', ibs_views.ibs_daftar, name='ibs_daftar'),
    path('kontrol/pengingat/', kontrol_views.pengingat_kontrol_halaman, name='pengingat_kontrol'),
    path('kontrol/pengingat/kirim/', kontrol_views.pengingat_kontrol_kirim, name='pengingat_kontrol_kirim'),
    path('kunjungan/<int:pk>/tindakan-bedah/', tindakan_bedah_views.tindakan_simpan, name='tindakan_bedah_simpan'),
    path('kunjungan/<int:pk>/tindakan-bedah/<int:tid>/pa/', tindakan_bedah_views.tindakan_pa, name='tindakan_bedah_pa'),
    path('kunjungan/<int:pk>/tindakan-bedah/<int:tid>/batal/', tindakan_bedah_views.tindakan_batal, name='tindakan_bedah_batal'),
    path('kunjungan/<int:pk>/tindakan-bedah/<int:tid>/laporan/pdf/', bedah_dokumen_views.bedah_laporan_tindakan_pdf, name='bedah_laporan_tindakan_pdf'),
    # F7.6: bukti pelaksanaan EP per kunjungan (PDF + halaman cetak).
    path('kunjungan/<int:pk>/asesmen-poli/bukti-ep/pdf/', poli_workflow_views.poli_bukti_ep_pdf, name='poli_bukti_ep_pdf'),
    path('kunjungan/<int:pk>/asesmen-poli/bukti-ep/cetak/', poli_workflow_views.poli_bukti_ep_cetak, name='poli_bukti_ep_cetak'),
    path('kunjungan/<int:pk>/asesmen-igd/langkah/<int:step>/draft/', igd_workflow_views.igd_workflow_draft, name='igd_workflow_draft'),
    path('kunjungan/<int:pk>/asesmen-igd/aksi/', igd_workflow_views.igd_workflow_action, name='igd_workflow_action'),
    path('kunjungan/<int:pk>/asesmen-igd/profesional/katalog/', professional_views.igd_professional_catalogue, name='igd_professional_catalogue'),
    path('kunjungan/<int:pk>/asesmen-igd/profesional/tarif/', professional_views.igd_professional_quote, name='igd_professional_quote'),
    path('kunjungan/<int:pk>/asesmen-igd/profesional/void/', professional_views.igd_professional_void, name='igd_professional_void'),
    path('kunjungan/<int:pk>/asesmen-igd/finalisasi/', igd_workflow_views.igd_workflow_finalize, name='igd_workflow_finalize'),
    path('kunjungan/<int:pk>/asesmen-igd/addendum/', igd_workflow_views.igd_workflow_addendum, name='igd_workflow_addendum'),
    path('kunjungan/<int:pk>/asesmen-igd/saran-ai/', igd_workflow_views.igd_workflow_ai, name='igd_workflow_ai'),
    path('kunjungan/<int:pk>/asesmen-igd/katalog/', igd_workflow_views.igd_workflow_catalogue, name='igd_workflow_catalogue'),
    path('kunjungan/<int:pk>/asesmen-igd/resume/', igd_workflow_views.igd_workflow_resume, name='igd_workflow_resume'),
    path('kunjungan/<int:pk>/asesmen-igd/lampiran/', igd_workflow_views.igd_workflow_upload, name='igd_workflow_upload'),
    path('kunjungan/<int:pk>/asesmen-igd/lampiran/<int:attachment_id>/', igd_workflow_views.igd_workflow_download, name='igd_workflow_download'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('daftar/', views.pasien_daftar, name='pasien_daftar'),
    path('baru/', views.pasien_daftar_baru, name='pasien_baru'),
    path('<int:pk>/', views.pasien_detail, name='pasien_detail'),
    path('kunjungan/', views.kunjungan_daftar, name='kunjungan_daftar'),
    path('kunjungan/baru/', views.kunjungan_baru, name='kunjungan_baru'),
    path('kunjungan/<int:pk>/', views.kunjungan_detail, name='kunjungan_detail'),
    path('kunjungan/<int:pk>/asesmen-awal/', views.kunjungan_asesmen_awal, name='kunjungan_asesmen_awal'),
    path('kunjungan/<int:kunjungan_pk>/cppt/', views.cppt_tambah, name='cppt_tambah'),
    path('kunjungan/<int:kunjungan_pk>/billing/', views.billing_tambah, name='billing_tambah'),
    path('kunjungan/<int:kunjungan_pk>/discharge/', views.discharge_proses, name='discharge_proses'),
    path('kunjungan/<int:kunjungan_pk>/discharge-planning/', views.discharge_planning_set, name='discharge_planning_set'),
    path('kunjungan/<int:kunjungan_pk>/resume-pdf/', views.resume_pdf, name='resume_pdf'),
    path('api/icd10/', views.api_icd10, name='api_icd10'),
    path('api/icd10-master/', views.api_icd10_master, name='api_icd10_master'),
    path('api/sdki/', views.api_sdki, name='api_sdki'),
    path('api/parse-qr/', views.api_parse_qr, name='api_parse_qr'),
    path('kunjungan/<int:kunjungan_pk>/resep/buat/', views.resep_buat, name='resep_buat'),
    path('kunjungan/<int:kunjungan_pk>/satusehat-sync/', views.satusehat_sync_view, name='satusehat_sync'),
    path('bpjs/cek-peserta/', views.bpjs_cek_peserta_view, name='bpjs_cek_peserta'),
    path('kunjungan/<int:kunjungan_pk>/bpjs-sep/', views.bpjs_buat_sep_view, name='bpjs_buat_sep'),
    path('integrasi/status/', views.integrasi_status_view, name='integrasi_status'),
    path('resep/<int:resep_pk>/proses/', views.resep_update_status, name='resep_update_status'),
    path('farmasi/', views.farmasi_antrean, name='farmasi_antrean'),
    path('bed-management/', views.bed_management, name='bed_management'),
    # ── Clinical Workflow Dashboards ──
    path('pendaftaran/', views.pendaftaran_dashboard, name='pendaftaran_dashboard'),
    path('pendaftaran/<int:pk>/route/', views.pendaftaran_route, name='pendaftaran_route'),
    path('pendaftaran/kunjungan/<int:pk>/ttv/', views.pendaftaran_ttv_simpan, name='pendaftaran_ttv_simpan'),
    path('pendaftaran/kunjungan/<int:pk>/antrean/', views.pendaftaran_antrean_status, name='pendaftaran_antrean_status'),
    path('pendaftaran/logbook/simpan/', views.pendaftaran_logbook_simpan, name='pendaftaran_logbook_simpan'),
    path('pendaftaran/jadwal/simpan/', views.pendaftaran_jadwal_simpan, name='pendaftaran_jadwal_simpan'),
    path('igd/', views.igd_dashboard, name='igd_dashboard'),
    path('igd/kunjungan/<int:pk>/ttv/', views.igd_ttv_update, name='igd_ttv_update'),
    path('igd/kunjungan/<int:pk>/edit/', views.igd_kunjungan_edit, name='igd_kunjungan_edit'),
    path('igd/kunjungan/<int:pk>/batal/', views.igd_kunjungan_batal, name='igd_kunjungan_batal'),
    path('igd/kunjungan/<int:pk>/status/', views.igd_status_update, name='igd_status_update'),
    path('rajal/', views.rajal_dashboard, name='rajal_dashboard'),
    path('rajal/verifikasi-cppt/', poli_verifikasi_views.poli_verifikasi_cppt,
         name='poli_verifikasi_cppt'),
    path('rajal/notifikasi-kritis/', notifikasi_kritis_views.notifikasi_kritis,
         name='notifikasi_kritis'),
    path('rajal/notifikasi-kritis/<int:pk>/akui/', notifikasi_kritis_views.akui,
         name='notifikasi_kritis_akui'),
    path('peringatan-kritis/', peringatan_kritis_views.peringatan_kritis,
         name='peringatan_kritis'),
    path('peringatan-kritis/tindak/', peringatan_kritis_views.peringatan_kritis_tindak,
         name='peringatan_kritis_tindak'),
    path('peringatan-kritis/hitung/', peringatan_kritis_views.peringatan_kritis_hitung,
         name='peringatan_kritis_hitung'),
    path('rajal/kunjungan/<int:pk>/antrean/', views.rajal_antrean_status, name='rajal_antrean_status'),
    path('rajal/kunjungan/<int:pk>/dpjp/', views.rajal_dpjp_simpan, name='rajal_dpjp_simpan'),
    path('rajal/kunjungan/<int:pk>/longitudinal/', views.rajal_longitudinal, name='rajal_longitudinal'),
    path('rajal/kunjungan/<int:pk>/soap/', views.rajal_soap_simpan, name='rajal_soap_simpan'),
    path('kunjungan/<int:pk>/disposisi/', views.kunjungan_disposisi, name='kunjungan_disposisi'),
    path('kunjungan/<int:pk>/order-penunjang/', views.order_penunjang_buat, name='order_penunjang_buat'),
    # ── Bed Reservation & Room Booking ──
    path('kunjungan/<int:kunjungan_id>/booking-kamar/', views.booking_kamar_buat, name='booking_kamar_buat'),
    path('booking-kamar/<int:booking_id>/batal/', views.booking_kamar_batal, name='booking_kamar_batal'),
    path('booking-kamar/<int:booking_id>/checkin/', views.booking_kamar_checkin, name='booking_kamar_checkin'),
    path('api/bed-tersedia/', views.api_bed_tersedia, name='api_bed_tersedia'),
    # ── General Consent Rawat Inap ──
    path('kunjungan/<int:kunjungan_id>/general-consent/', views.general_consent_simpan, name='general_consent_simpan'),
    path('kunjungan/<int:pk>/cetak-general-consent/', views.cetak_general_consent, name='cetak_general_consent'),
    # ── Print / Cetak Views ──
    path('api/cari/', views.api_cari_pasien, name='api_cari_pasien'),
    path('api/cek-nik/', views.api_cek_nik, name='api_cek_nik'),
    path('api/ocr-ktp/', views.api_ocr_ktp, name='api_ocr_ktp'),
    path('api/bridging/peserta/', views.api_bridging_peserta, name='api_bridging_peserta'),
    path('kunjungan/<int:pk>/cetak-gelang/', views.cetak_gelang, name='cetak_gelang'),
    path('kunjungan/<int:pk>/cetak-sep/', views.cetak_sep, name='cetak_sep'),
    path('kunjungan/<int:pk>/cetak-spri/', views.cetak_spri, name='cetak_spri'),
    path('kunjungan/<int:pk>/cetak-skdp/', views.cetak_skdp, name='cetak_skdp'),
    path('kunjungan/<int:pk>/cetak-tracer/', views.cetak_tracer, name='cetak_tracer'),
    path('kunjungan/<int:pk>/cetak-formulir-pendaftaran/', views.cetak_formulir_pendaftaran, name='cetak_formulir_pendaftaran'),
    # ── Registration & Admission Utilities ──
    path('fast-track-igd/', views.fast_track_igd, name='fast_track_igd'),
    path('api/cek-bpjs/', views.api_cek_bpjs, name='api_cek_bpjs'),
    path('api/tarif-preview/', views.api_tarif_preview, name='api_tarif_preview'),
    path('api/saran-icd/', views.api_saran_icd, name='api_saran_icd'),
    path('api/3s-cascade/', views.api_3s_cascade, name='api_3s_cascade'),
    path('kunjungan/<int:pk>/batal/', views.kunjungan_batal, name='kunjungan_batal'),
    # ── Laboratorium & LIS ──
    path('laboratorium/', views.laboratorium_dashboard, name='laboratorium_dashboard'),
    path('order-penunjang/<int:pk>/update/', views.order_penunjang_update, name='order_penunjang_update'),
    # ── IGD Clinical Assessment (Revisi 02) ──
    path('kunjungan/<int:pk>/asesmen-awal-igd/', views.igd_asesmen_awal_save, name='igd_asesmen_awal_save'),
    path('kunjungan/<int:pk>/asesmen-copy-prev/', views.igd_asesmen_copy_prev, name='igd_asesmen_copy_prev'),
    path('kunjungan/<int:pk>/cppt-quick/', views.igd_cppt_quick_add, name='igd_cppt_quick_add'),
    path('kunjungan/<int:pk>/eksekusi-tindakan/', views.igd_eksekusi_tindakan, name='igd_eksekusi_tindakan'),
    path('kunjungan/<int:pk>/cetak-resume-igd/', views.cetak_resume_igd, name='cetak_resume_igd'),
    # ── Formulir Asesmen Medis Awal IGD & Permintaan Lab (ARIMA 2026) ──
    path('kunjungan/<int:pk>/asesmen-medis-igd/', views.igd_asesmen_medis_save, name='igd_asesmen_medis_save'),
    path('kunjungan/<int:pk>/order-lab-create/', views.order_lab_create, name='order_lab_create'),
    path('kunjungan/<int:pk>/cetak-asesmen-medis-igd/', views.cetak_asesmen_medis_igd, name='cetak_asesmen_medis_igd'),
    path('kunjungan/<int:pk>/cetak-permintaan-lab/', views.cetak_permintaan_lab, name='cetak_permintaan_lab'),
    path('kunjungan/<int:pk>/cetak-permintaan-lab/<int:order_id>/', views.cetak_permintaan_lab, name='cetak_permintaan_lab_order'),
    # ── Lampiran Asesmen Medis / Dokumen ──
    path('kunjungan/<int:pk>/asesmen/lampiran/upload/', views.asesmen_lampiran_upload, name='asesmen_lampiran_upload'),
    path('kunjungan/<int:pk>/asesmen/lampiran/<int:lampiran_id>/download/', views.asesmen_lampiran_download, name='asesmen_lampiran_download'),
    path('kunjungan/<int:pk>/asesmen/lampiran/<int:lampiran_id>/hapus/', views.asesmen_lampiran_hapus, name='asesmen_lampiran_hapus'),
    # ── Rekapitulasi Asesmen Medis Awal IGD ──
    path('igd/rekap-asesmen/', views.asesmen_rekap, name='asesmen_rekap'),
    path('kunjungan/<int:pk>/asesmen-detail/', views.asesmen_detail, name='asesmen_detail'),
    path('kunjungan/<int:pk>/asesmen-hapus/', views.asesmen_hapus, name='asesmen_hapus'),
    # ── Anjungan Pendaftaran Mandiri (APM) & Antrean Kiosk ──
    path('apm/', apm_views.apm_kiosk_view, name='apm_kiosk'),
    path('apm/api/cari-pasien/', apm_views.apm_api_cari_pasien, name='apm_api_cari_pasien'),
    path('apm/api/jadwal-dokter/', apm_views.apm_api_jadwal_dokter, name='apm_api_jadwal_dokter'),
    path('apm/api/daftar/', apm_views.apm_api_daftar, name='apm_api_daftar'),
    path('apm/api/checkin/', apm_views.apm_api_checkin, name='apm_api_checkin'),
    path('apm/api/igd-fasttrack/', apm_views.apm_api_igd_fasttrack, name='apm_api_igd_fasttrack'),
    path('apm/api/rujukan/validasi/', apm_views.apm_api_rujukan_validasi, name='apm_api_rujukan_validasi'),
    path('apm/api/biometrik/', apm_views.apm_api_biometrik, name='apm_api_biometrik'),
    path('apm/api/sesi/reset/', apm_views.apm_api_sesi_reset, name='apm_api_sesi_reset'),
    path('apm/indikator/', apm_views.apm_indikator_view, name='apm_indikator'),
    path('apm/batal/', apm_views.apm_batal_mandiri, name='apm_batal_mandiri'),
    path('apm/struk/<int:pk>/', apm_views.apm_cetak_struk, name='apm_cetak_struk'),
    # ── Papan Display Antrean TV & Audio TTS ──
    path('antrean/display/', apm_views.antrean_display_board, name='antrean_display_board'),
    path('antrean/display/api/', apm_views.antrean_display_api, name='antrean_display_api'),
    # ── Portal Mobile Tanpa Login (dari rumah) ──
    path('mandiri/', mobile_views.mandiri_beranda, name='mandiri_beranda'),
    path('mandiri/verifikasi/', mobile_views.mandiri_verifikasi, name='mandiri_verifikasi'),
    path('mandiri/jadwal/', mobile_views.mandiri_jadwal, name='mandiri_jadwal'),
    path('mandiri/booking/', mobile_views.mandiri_booking, name='mandiri_booking'),
    path('mandiri/tiket/', mobile_views.mandiri_tiket, name='mandiri_tiket'),
    path('mandiri/qr/', mobile_views.mandiri_qr, name='mandiri_qr'),
]

# Writer lama tidak boleh menimpa episode yang sudah memakai draft berversi.
from .services.igd_assessment_workflow import legacy_workflow_guard

_WORKFLOW_GUARDED_VIEWS = {
    'cetak_resume_igd', 'cetak_asesmen_medis_igd', 'asesmen_detail',
    'kunjungan_disposisi', 'discharge_proses', 'igd_status_update', 'pendaftaran_route',
    'cppt_tambah', 'igd_cppt_quick_add', 'order_penunjang_buat', 'order_lab_create',
    # F6.1 (ADR-3): penulis SOAP rawat jalan ikut dijaga. Sebelumnya view ini
    # tidak ada di daftar sehingga episode POLI-JANTUNG masih dapat menulis
    # CPPT lewat jalur lama.
    'rajal_soap_simpan',
    'kunjungan_asesmen_awal', 'igd_asesmen_awal_save', 'igd_asesmen_medis_save',
    'igd_asesmen_copy_prev', 'asesmen_hapus', 'igd_ttv_update', 'pendaftaran_ttv_simpan',
    'igd_kunjungan_edit', 'igd_kunjungan_batal', 'kunjungan_batal',
    'asesmen_lampiran_hapus', 'asesmen_lampiran_upload', 'igd_eksekusi_tindakan',
}
for _pattern in urlpatterns:
    if _pattern.name in _WORKFLOW_GUARDED_VIEWS:
        _pattern.callback = legacy_workflow_guard(_pattern.callback)
