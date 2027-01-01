"""Registri skema langkah asesmen per jalur layanan (ADR-1, ADR-9).

Dua bentuk skema hidup di sini dan sengaja berbeda bentuk:

``STEP_SCHEMAS['IGD']``
    Tuple nama field model ``KunjunganPasien``. Bentuk ini yang dipahami
    ``modelform_factory`` dan ``save_step`` jalur IGD. Isinya **identik**
    dengan ``STEPS`` historis; ``pasien.forms_igd_workflow.STEPS`` tetap
    menunjuk objek yang sama sehingga tidak ada satu pun pemanggil lama yang
    berubah perilaku.

``STEP_SCHEMAS['RAJAL_JANTUNG']``
    Spesifikasi deklaratif ``(nama, kind, pilihan/rentang)`` per langkah,
    bukan field model. Nilai langkah rajal disimpan di
    ``IgdAssessmentWorkflow.draft_payload`` (ADR-9) sehingga validasinya
    fungsi murni, bukan ``ModelForm``.

Modul ini tidak boleh mengimpor ``pasien.services.*``: validator mengembalikan
``errors`` dan pemanggil yang melempar ``WorkflowValidation``.
"""
from dataclasses import dataclass, field

# Satu sumber daftar poliklinik: matriks tidak mendaftar ulang poli internal,
# jadi daftar tujuan rujuk diturunkan dari ``POLIKLINIK_CHOICES`` model.
from .models import POLIKLINIK_CHOICES
from . import schemas_bedah as _sb

VITAL_FIELDS = ('ttv_sistole', 'ttv_diastole', 'ttv_nadi', 'ttv_rr', 'ttv_suhu',
                'ttv_spo2', 'ttv_gcs', 'ttv_skala_nyeri', 'gcs_e', 'gcs_v', 'gcs_m')

#: Skema IGD — byte-identik dengan ``STEPS`` sebelum F1.
IGD_STEPS = {
    1: ('Identitas & Penjamin', ('penjamin',)),
    2: ('Triase & Cara Datang', ('triase_skala', 'triase_kategori', 'triage', 'cara_datang',
        'fisik_airway', 'fisik_breathing', 'fisik_circulation', 'fisik_disability', 'fisik_exposure')),
    3: ('Anamnesis & Riwayat', ('anamnesis_rps', 'anamnesis_rpd', 'anamnesis_rpk', 'anamnesis_obat', 'skrining_alergi_status', 'alergi_asesmen')),
    4: ('Tanda-Tanda Vital', VITAL_FIELDS),
    5: ('Biopsikososial, Spiritual & Skrining', ('status_psikososial', 'status_spiritual',
        'status_emosional', 'hambatan_komunikasi', 'kebutuhan_spiritual', 'skrining_gizi_mst',
        'metode_risiko_jatuh', 'skrining_jatuh_skor', 'skrining_jatuh_grade', 'skrining_jatuh_detail', 'hambatan_edukasi', 'skrining_gizi_detail')),
    6: ('Pemeriksaan Fisik Lengkap', ('keadaan_umum', 'kesadaran', 'fisik_head_to_toe', 'secondary_survey_detail', 'fisik_lokalis', 'penanda_anatomi')),
    7: ('Pemeriksaan Penunjang', ()),
    8: ('Penetapan Diagnosis & Rencana', ('diagnosa_masuk', 'diagnosa_keperawatan_sdki',
        'luaran_keperawatan_slki', 'intervensi_keperawatan_siki', 'diagnosis_mode')),
    9: ('Pelaksanaan Asuhan — CPPT & Billing', ()),
    10: ('Evaluasi Akhir IGD', ('disposisi_kondisi_akhir', 'evaluasi_respon_terapi', *VITAL_FIELDS)),
    11: ('Disposisi & Resume Keluar', ('disposisi_tindak_lanjut', 'disposisi_ruang_rawat',
         'disposisi_kontrol_poli', 'disposisi_kontrol_tgl', 'disposisi_rujuk_rs', 'disposisi_rujuk_alasan',
         'sbar_situation', 'sbar_background', 'sbar_assessment', 'sbar_recommendation', 'waktu_kematian', 'penyebab_kematian')),
}

RAJAL_JANTUNG_SCHEMA_KEY = 'RAJAL_JANTUNG_V1'

#: S1-L1-07: penjamin / cara bayar. PERUSAHAAN memakai tarif master RS
#: (non-BPJS), sama seperti UMUM dan ASURANSI.
PENJAMIN_CHOICES = ('UMUM', 'BPJS', 'ASURANSI', 'PERUSAHAAN')
PENJAMIN_LABELS = {
    'UMUM': 'Umum / Tunai',
    'BPJS': 'BPJS Kesehatan / JKN',
    'ASURANSI': 'Asuransi Swasta',
    'PERUSAHAAN': 'Perusahaan / Kerja Sama',
}

#: S1-L1-05: jenis kunjungan v2.2. ``LAMA`` dan ``KONTROL`` adalah kode v1
#: yang masih lolos validasi supaya draf lama tetap bisa dibuka dan disimpan.
JENIS_KUNJUNGAN_KLINIS_CHOICES = ('BARU', 'KONTROL_RUTIN', 'KONSUL_ANTAR_POLI', 'PASCA_RANAP')
JENIS_KUNJUNGAN_KLINIS_LEGACY = ('LAMA', 'KONTROL')
JENIS_KUNJUNGAN_KLINIS_LABELS = {
    'BARU': 'Kunjungan Baru',
    'KONTROL_RUTIN': 'Kontrol Rutin',
    'KONSUL_ANTAR_POLI': 'Konsultasi Antar-Poli',
    'PASCA_RANAP': 'Kunjungan Pasca-Rawat Inap (Kontrol Post-Op/Cath Lab)',
    'LAMA': 'Kunjungan Lama',
    'KONTROL': 'Kontrol',
}

#: v1 ``cara_datang`` digantikan ``mobilitas_datang`` (S2-L1-01); kode lama
#: hanya dirender bila draf sudah memuatnya.
CARA_DATANG_CHOICES = ('SENDIRI', 'AMBULANS', 'RUJUKAN')
CARA_DATANG_LABELS = {
    'SENDIRI': 'Datang Sendiri',
    'AMBULANS': 'Ambulans',
    'RUJUKAN': 'Rujukan',
}

#: S5-L1-01 dan S5-L1-03: kategori menggantikan skor angka sebagai isian utama.
#: S3-L2-06: alergi obat / zat kontras. Memilih salah satu kode alergi
#: mewajibkan nama zat + reaksi; badge merah mengikuti master pasien.
ALERGI_STATUS_CHOICES = ('TIDAK_ADA', 'OBAT', 'KONTRAS', 'MAKANAN_LAIN')
ALERGI_STATUS_LABELS = {
    'TIDAK_ADA': 'Tidak Ada Alergi',
    'OBAT': 'Alergi Obat',
    'KONTRAS': 'Alergi Zat Kontras',
    'MAKANAN_LAIN': 'Alergi Makanan / Lainnya',
}
#: Kode yang menuntut nama zat + reaksi (matriks menulis "bila memilih 'Alergi'").
ALERGI_WAJIB_ZAT = ('OBAT', 'KONTRAS', 'MAKANAN_LAIN')

RISIKO_JATUH_KATEGORI_CHOICES = ('RENDAH', 'SEDANG', 'TINGGI')
RISIKO_JATUH_KATEGORI_LABELS = {
    'RENDAH': 'Tidak Berisiko (Rendah)',
    'SEDANG': 'Risiko Sedang',
    'TINGGI': 'Risiko Tinggi',
}
SKRINING_GIZI_KATEGORI_CHOICES = ('TIDAK_BERISIKO', 'BERISIKO')
SKRINING_GIZI_KATEGORI_LABELS = {
    'TIDAK_BERISIKO': 'Tidak Berisiko Malnutrisi',
    'BERISIKO': 'Berisiko Malnutrisi',
}

#: S6-L1-01: keadaan umum & kesadaran. Pemisah em dash pada matriks diganti
#: titik dua (aturan UI: tanpa em dash).
KEADAAN_UMUM_KARDIO_CHOICES = ('CM_BAIK', 'CM_SAKIT_RINGAN', 'SAKIT_SEDANG', 'SAKIT_BERAT')
KEADAAN_UMUM_KARDIO_LABELS = {
    'CM_BAIK': 'Compos Mentis: Tampak Baik',
    'CM_SAKIT_RINGAN': 'Compos Mentis: Tampak Sakit Ringan',
    'SAKIT_SEDANG': 'Tampak Sakit Sedang',
    'SAKIT_BERAT': 'Tampak Sakit Berat',
}

# ── Langkah 10 (F7): evaluasi akhir, disposisi 4 cabang, mutu unit ───────────
# Matriks S10-L1-02/03/05, S10-L2-01 — opsi dikutip verbatim. Kode pendek
# disimpan di ``draft_payload``; label Indonesia hanya untuk render.

KONDISI_AKHIR_RAJAL_CHOICES = ('STABIL_MEMBAIK', 'TETAP_PEMANTAUAN', 'MEMBURUK_IGD')
KONDISI_AKHIR_RAJAL_LABELS = {
    'STABIL_MEMBAIK': 'Stabil / Membaik',
    'TETAP_PEMANTAUAN': 'Tetap / Perlu Pemantauan Ketat',
    'MEMBURUK_IGD': 'Memburuk / Dirujuk ke IGD',
}

#: Proyeksi kondisi akhir rawat jalan → ``DischargeRecord.KONDISI_PULANG``.
#:
#: Dua kosakata ini berbeda asal: ``DischargeRecord`` memakai daftar lima nilai
#: yang sudah dipakai modul rawat inap, sedangkan matriks S10-L1-02 memakai tiga
#: opsi. Proyeksi ini adalah **keputusan pemetaan**, bukan aturan klinis baru —
#: nilainya tetap utuh di ``draft_payload`` dan di snapshot revisi, sehingga
#: pemetaan dapat diubah tanpa kehilangan data. Lihat AMBIGU-21.
KONDISI_AKHIR_TO_KONDISI_PULANG = {
    'STABIL_MEMBAIK': 'MEMBAIK',
    'TETAP_PEMANTAUAN': 'MEMBAIK',
    'MEMBURUK_IGD': 'RUJUK',
}

RESPONS_TERAPI_CHOICES = ('BAIK', 'CUKUP_BAIK', 'KURANG_OPTIMAL')
RESPONS_TERAPI_LABELS = {
    'BAIK': 'Baik: Keluhan Berkurang & Hemodinamik Stabil',
    'CUKUP_BAIK': 'Cukup Baik: Perlu Evaluasi Lanjutan',
    'KURANG_OPTIMAL': 'Kurang Optimal: Perlu Eskalasi Terapi',
}

#: S10-L1-05. Label "Admisi Rawat Inap" mengikuti AMBIGU-12 (satu label di
#: semua tempat), bukan kata "Rawat Inap" yang berdiri sendiri.
DISPOSISI_RAJAL_CHOICES = (
    'PULANG', 'RAWAT_INAP', 'TINDAKAN_ELEKTIF', 'RUJUK_ANTAR_POLI', 'RUJUK_KELUAR',
)
#: Label mengikuti spesifikasi Langkah 10 (Task 23). Rujuk Antar-Poli tetap
#: ada (keputusan K6) walau tidak disebut pada daftar empat disposisi spesifikasi.
DISPOSISI_RAJAL_LABELS = {
    'PULANG': 'Pulang dengan Jadwal Kontrol',
    'RAWAT_INAP': 'Dirawat Inap (Transfer ke Bangsal / ICCU / HCU)',
    'TINDAKAN_ELEKTIF': 'Dijadwalkan Tindakan Elektif (Cath Lab / TTE / Treadmill)',
    'RUJUK_ANTAR_POLI': 'Rujuk Antar-Poli',
    'RUJUK_KELUAR': 'Dirujuk ke Fasilitas Kesehatan Tingkat Lanjut / RS Jejaring',
}
#: Jenis tindakan elektif; wajib bersama tanggal untuk cabang TINDAKAN_ELEKTIF.
TINDAKAN_ELEKTIF_CHOICES = ('CATH_LAB', 'TTE', 'TREADMILL')
TINDAKAN_ELEKTIF_LABELS = {
    'CATH_LAB': 'Cath Lab',
    'TTE': 'TTE (Ekokardiografi Transtorakal)',
    'TREADMILL': 'Treadmill',
}

#: S10-L2-01. Pemetaan ke ``InsidenKeselamatan.JENIS_CHOICES`` ada di
#: ``pasien/services/igd_finalization.py`` — hanya KNC dan KTD yang punya padanan
#: langsung; "Risiko Kepatuhan" belum punya jenis insiden (AMBIGU-22).
INSIDEN_RAJAL_CHOICES = ('TIDAK_ADA', 'KNC', 'KTD_SENTINEL', 'RISIKO_KEPATUHAN')
INSIDEN_RAJAL_LABELS = {
    'TIDAK_ADA': 'Tidak Ada Insiden / Risiko Terkendali',
    'KNC': 'Kejadian Nyaris Cedera (KNC) Tercatat',
    'KTD_SENTINEL': 'Kejadian Tidak Diharapkan (KTD) / Sentinel',
    'RISIKO_KEPATUHAN': 'Risiko Kepatuhan / Alur Pelayanan Tercatat',
}

#: Poliklinik tujuan rujuk antar-poli: daftar ``POLIKLINIK_CHOICES`` tanpa
#: POLI_JANTUNG sendiri (rujukan ke unit asal bukan rujukan).
POLI_TUJUAN_CHOICES = tuple(
    code for code, _label in POLIKLINIK_CHOICES if code != 'POLI_JANTUNG'
)
#: Poliklinik tujuan rujuk antar-poli Bedah: tanpa POLI_BEDAH sendiri.
POLI_TUJUAN_BEDAH_CHOICES = tuple(
    code for code, _label in POLIKLINIK_CHOICES if code != 'POLI_BEDAH'
)

# ── Pilihan Lapis 1 langkah 1–6 (matriks S1-L1..S6-L1, verbatim) ─────────────
# Nilai disimpan sebagai kode pendek; label Indonesia ada di ``*_LABELS`` dan
# dirender template. Kode, bukan label, supaya laporan/indikator tidak patah
# saat redaksi label berubah.

ASAL_RUJUKAN_CHOICES = ('FKTP', 'IGD', 'RANAP_ANTAR_POLI', 'RS_LAIN', 'SENDIRI')
ASAL_RUJUKAN_LABELS = {
    'FKTP': 'FKTP / Puskesmas',
    'IGD': 'IGD',
    'RANAP_ANTAR_POLI': 'Rawat Inap / Antar-Poli',
    'RS_LAIN': 'Rujukan RS Lain',
    'SENDIRI': 'Datang Sendiri',
}

STATUS_RUJUKAN_CHOICES = ('AKTIF_TERVERIFIKASI', 'PRB', 'PERLU_VERIFIKASI', 'TIDAK_BERLAKU')
STATUS_RUJUKAN_LABELS = {
    'AKTIF_TERVERIFIKASI': 'Aktif & Terverifikasi',
    'PRB': 'Program Rujuk Balik (PRB)',
    'PERLU_VERIFIKASI': 'Perlu Verifikasi Petugas',
    'TIDAK_BERLAKU': 'Tidak Berlaku (Umum/Tunai)',
}

MOBILITAS_DATANG_CHOICES = ('JALAN', 'KURSI_RODA', 'BRANKAR')
MOBILITAS_DATANG_LABELS = {
    'JALAN': 'Jalan Kaki Mandiri',
    'KURSI_RODA': 'Kursi Roda',
    'BRANKAR': 'Brankar / Dibantu Petugas',
}

#: Red flag kardiovaskular (S2-L1-02). Kode ``ANGINA`` dan ``SESAK_BERAT``
#: memulai jam door-to-ECG <= 10 menit; dua lainnya tidak (matriks §7).
RED_FLAG_CHOICES = ('ANGINA', 'SESAK_BERAT', 'SINKOP', 'PALPITASI_INSTABIL')
RED_FLAG_LABELS = {
    'ANGINA': 'Nyeri Dada Khas Angina (Suspek SKA)',
    'SESAK_BERAT': 'Sesak Napas Berat / Orthopnea / Edema Paru',
    'SINKOP': 'Sinkop / Presinkop',
    'PALPITASI_INSTABIL': 'Palpitasi dengan Hemodinamik Tidak Stabil',
}
#: Red flag yang memicu indikator door-to-ECG (matriks §7).
RED_FLAG_DOOR_TO_ECG = ('ANGINA', 'SESAK_BERAT')

ALUR_AWAL_CHOICES = ('LANJUT_POLI', 'RUJUK_IGD_CITO')
ALUR_AWAL_LABELS = {
    'LANJUT_POLI': 'Lanjut Pemeriksaan Poli Jantung',
    'RUJUK_IGD_CITO': 'Rujuk Segera ke IGD (Cito)',
}

KELUHAN_UTAMA_CHOICES = ('NYERI_DADA', 'SESAK', 'PALPITASI', 'CEPAT_LELAH', 'EDEMA', 'PUSING', 'KONTROL')
KELUHAN_UTAMA_LABELS = {
    'NYERI_DADA': 'Nyeri Dada',
    'SESAK': 'Sesak Napas (Dispnea)',
    'PALPITASI': 'Berdebar-debar (Palpitasi)',
    'CEPAT_LELAH': 'Cepat Lelah / Penurunan Toleransi Aktivitas',
    'EDEMA': 'Bengkak pada Tungkai (Edema)',
    'PUSING': 'Pusing / Hampir Pingsan',
    'KONTROL': 'Kontrol Rutin / Evaluasi Hasil',
}

NYERI_KARAKTERISTIK_CHOICES = ('TIDAK_ADA', 'TERTEKAN', 'TERBAKAR', 'TAJAM', 'TIDAK_NYAMAN')
NYERI_KARAKTERISTIK_LABELS = {
    'TIDAK_ADA': 'Tidak Ada Nyeri Dada',
    'TERTEKAN': 'Terasa Ditekan / Ditindih / Terikat (Tipikal)',
    'TERBAKAR': 'Terasa Terbakar / Panas',
    'TAJAM': 'Nyeri Tajam / Tertusuk',
    'TIDAK_NYAMAN': 'Rasa Tidak Nyaman / Pegal',
}

NYERI_PENJALARAN_CHOICES = ('TIDAK', 'LENGAN_KIRI', 'KEDUA_LENGAN', 'RAHANG_LEHER', 'PUNGGUNG_ULU_HATI')
NYERI_PENJALARAN_LABELS = {
    'TIDAK': 'Tidak Menjalar',
    'LENGAN_KIRI': 'Ke Lengan Kiri',
    'KEDUA_LENGAN': 'Ke Kedua Lengan',
    'RAHANG_LEHER': 'Ke Rahang / Leher',
    'PUNGGUNG_ULU_HATI': 'Ke Punggung / Ulu Hati',
}

IRAMA_NADI_CHOICES = ('REGULER', 'IREGULER', 'SULIT_DINILAI')
IRAMA_NADI_LABELS = {
    'REGULER': 'Teratur (Reguler)',
    'IREGULER': 'Tidak Teratur (Ireguler)',
    'SULIT_DINILAI': 'Sulit Dinilai',
}

STATUS_FUNGSIONAL_CHOICES = ('MANDIRI', 'KETERGANTUNGAN_RINGAN', 'KETERGANTUNGAN_SEDANG_BERAT')
STATUS_FUNGSIONAL_LABELS = {
    'MANDIRI': 'Mandiri',
    'KETERGANTUNGAN_RINGAN': 'Ketergantungan Ringan',
    'KETERGANTUNGAN_SEDANG_BERAT': 'Ketergantungan Sedang/Berat',
}

DUKUNGAN_SOSIAL_CHOICES = ('BAIK', 'TERBATAS', 'TANPA_PENDAMPING')
DUKUNGAN_SOSIAL_LABELS = {
    'BAIK': 'Dukungan Keluarga Baik',
    'TERBATAS': 'Dukungan Terbatas',
    'TANPA_PENDAMPING': 'Tinggal Sendiri / Tanpa Pendamping',
}

IKTUS_KORDIS_CHOICES = ('NORMAL', 'BERGESER', 'TIDAK_TERABA')
IKTUS_KORDIS_LABELS = {
    'NORMAL': 'Iktus Kordis Normal (ICS V LMC Sinistra)',
    'BERGESER': 'Bergeser ke Lateral/Kaudo-Lateral (Kardiomegali)',
    'TIDAK_TERABA': 'Tidak Teraba / Heaving',
}

BUNYI_JANTUNG_CHOICES = ('REGULER_TANPA_TAMBAHAN', 'REGULER_MURMUR', 'REGULER_GALLOP', 'IREGULER')
BUNYI_JANTUNG_LABELS = {
    'REGULER_TANPA_TAMBAHAN': 'BJ I–II Reguler, Murmur (-), Gallop (-)',
    'REGULER_MURMUR': 'BJ I–II Reguler dengan Murmur',
    'REGULER_GALLOP': 'BJ I–II Reguler dengan Gallop (S3/S4)',
    'IREGULER': 'Irama Ireguler',
}

BUNYI_NAPAS_CHOICES = ('VESIKULER', 'RONKI_BASAL', 'RONKI_LUAS', 'WHEEZING')
BUNYI_NAPAS_LABELS = {
    'VESIKULER': 'Vesikuler Normal Kanan/Kiri',
    'RONKI_BASAL': 'Ronki Basah Halus Basal (Rales)',
    'RONKI_LUAS': 'Ronki Basah Luas',
    'WHEEZING': 'Wheezing / Lainnya',
}

# ── Lapis 2 kardiologi langkah 2–6 (F3, matriks S2-L2..S6-L2) ───────────────
# Setiap daftar di bawah adalah salinan opsi matriks apa adanya; urutannya
# dipertahankan supaya layar dan dokumen sumber dapat dibandingkan langsung.

#: S2-L2-01 — Langkah 2 Lapis 2 (matriks menempatkannya di Langkah 2, bukan 3).
ONSET_GEJALA_CHOICES = ('LT_30_MENIT', '30M_6J', '6J_24J', '24J_7H', 'GT_7H_KRONIS')
ONSET_GEJALA_LABELS = {
    'LT_30_MENIT': '< 30 Menit',
    '30M_6J': '30 Menit – 6 Jam',
    '6J_24J': '> 6 – 24 Jam',
    '24J_7H': '> 24 Jam – 7 Hari',
    'GT_7H_KRONIS': '> 7 Hari / Kronis',
}

#: S2-L2-02.
PEMICU_GEJALA_CHOICES = (
    'AKTIVITAS_RINGAN', 'AKTIVITAS_SEDANG_BERAT', 'ISTIRAHAT',
    'STRES_SUHU_DINGIN', 'TIDAK_MENENTU',
)
PEMICU_GEJALA_LABELS = {
    'AKTIVITAS_RINGAN': 'Aktivitas Ringan',
    'AKTIVITAS_SEDANG_BERAT': 'Aktivitas Sedang/Berat',
    'ISTIRAHAT': 'Saat Istirahat',
    'STRES_SUHU_DINGIN': 'Stres Emosional / Suhu Dingin',
    'TIDAK_MENENTU': 'Tidak Menentu',
}

#: S3-L2-01 — multi-select.
RIWAYAT_JANTUNG_CHOICES = (
    'TIDAK_ADA', 'PJK', 'PCI_STENT_CABG', 'GAGAL_JANTUNG',
    'ARITMIA_AF', 'PENYAKIT_KATUP', 'PENYAKIT_BAWAAN',
)
RIWAYAT_JANTUNG_LABELS = {
    'TIDAK_ADA': 'Tidak Ada',
    'PJK': 'Penyakit Jantung Koroner (PJK / CAD)',
    'PCI_STENT_CABG': 'Riwayat PCI / Stent / CABG',
    'GAGAL_JANTUNG': 'Gagal Jantung (HF)',
    'ARITMIA_AF': 'Aritmia / Fibrilasi Atrium (AF)',
    'PENYAKIT_KATUP': 'Penyakit Katup Jantung',
    'PENYAKIT_BAWAAN': 'Penyakit Jantung Bawaan',
}

#: S3-L2-02 — multi-select.
FAKTOR_RISIKO_CHOICES = (
    'HIPERTENSI', 'DIABETES_MELITUS', 'DISLIPIDEMIA',
    'RIWAYAT_KELUARGA_DINI', 'OBESITAS',
)
FAKTOR_RISIKO_LABELS = {
    'HIPERTENSI': 'Hipertensi',
    'DIABETES_MELITUS': 'Diabetes Melitus',
    'DISLIPIDEMIA': 'Dislipidemia',
    'RIWAYAT_KELUARGA_DINI': 'Riwayat Keluarga Penyakit Jantung Dini',
    'OBESITAS': 'Obesitas',
}

#: S3-L2-03.
STATUS_MEROKOK_CHOICES = ('TIDAK_PERNAH', 'MANTAN', 'AKTIF')
STATUS_MEROKOK_LABELS = {
    'TIDAK_PERNAH': 'Tidak Pernah Merokok',
    'MANTAN': 'Mantan Perokok',
    'AKTIF': 'Perokok Aktif',
}

#: S3-L2-04 — "Hamil (Trimester I/II/III)" adalah SATU opsi pada matriks, bukan
#: tiga; trimester tidak dipecah karena sumber tidak memecahnya.
STATUS_KEHAMILAN_CHOICES = ('TIDAK_BERLAKU', 'TIDAK_HAMIL_TIDAK_MENYUSUI', 'HAMIL', 'MENYUSUI')
STATUS_KEHAMILAN_LABELS = {
    'TIDAK_BERLAKU': 'Tidak Berlaku',
    'TIDAK_HAMIL_TIDAK_MENYUSUI': 'Tidak Hamil / Tidak Menyusui',
    'HAMIL': 'Hamil (Trimester I/II/III)',
    'MENYUSUI': 'Menyusui',
}
#: Status yang memicu peringatan kontraindikasi (matriks §9a).
KEHAMILAN_KONTRAINDIKASI = ('HAMIL', 'MENYUSUI')

#: S3-L2-05 — kepatuhan obat rutin.
KEPATUHAN_OBAT_CHOICES = ('ADA_PATUH', 'ADA_TIDAK_PATUH', 'TIDAK_ADA', 'TIDAK_TAHU')
KEPATUHAN_OBAT_LABELS = {
    'ADA_PATUH': 'Ada & Patuh',
    'ADA_TIDAK_PATUH': 'Ada & Tidak Patuh',
    'TIDAK_ADA': 'Tidak Ada',
    'TIDAK_TAHU': 'Tidak Tahu',
}
#: S3-L2-05 — kelompok obat rutin yang disebut matriks apa adanya.
OBAT_RUTIN_CHOICES = (
    'ANTIPLATELET', 'ANTIKOAGULAN', 'NITRAT', 'ANTIHIPERTENSI',
    'OBAT_GAGAL_JANTUNG', 'STATIN',
)
OBAT_RUTIN_LABELS = {
    'ANTIPLATELET': 'Antiplatelet',
    'ANTIKOAGULAN': 'Antikoagulan',
    'NITRAT': 'Nitrat',
    'ANTIHIPERTENSI': 'Antihipertensi',
    'OBAT_GAGAL_JANTUNG': 'Obat Gagal Jantung',
    'STATIN': 'Statin',
}

#: S5-L2-01.
KONDISI_PSIKOLOGIS_CHOICES = (
    'TENANG_KOOPERATIF', 'CEMAS_RINGAN_SEDANG', 'CEMAS_BERAT_PANIK', 'DEPRESI_MENARIK_DIRI',
)
KONDISI_PSIKOLOGIS_LABELS = {
    'TENANG_KOOPERATIF': 'Tenang / Kooperatif',
    'CEMAS_RINGAN_SEDANG': 'Cemas Ringan–Sedang',
    'CEMAS_BERAT_PANIK': 'Cemas Berat / Panik',
    'DEPRESI_MENARIK_DIRI': 'Depresi / Menarik Diri',
}

#: S5-L2-03 — dropdown + kolom keterangan.
KEBUTUHAN_SPIRITUAL_CHOICES = ('TIDAK_ADA', 'ADA')
KEBUTUHAN_SPIRITUAL_LABELS = {
    'TIDAK_ADA': 'Tidak Ada Kebutuhan Khusus',
    'ADA': 'Ada Kebutuhan Khusus',
}

#: S6-L1-03 — derajat murmur 1/6–6/6, satu-satunya bagian yang matriks enumerasi.
MURMUR_DERAJAT_CHOICES = ('1/6', '2/6', '3/6', '4/6', '5/6', '6/6')
MURMUR_DERAJAT_LABELS = {code: code for code in MURMUR_DERAJAT_CHOICES}

#: AMBIGU-17(b) — keputusan produk: lokasi murmur memakai daftar tertutup lima
#: nilai supaya dapat diagregasi sebagai indikator mutu. Kasus non-standar tidak
#: hilang: kode ``LAINNYA`` mewajibkan keterangan bebas di
#: ``murmur_lokasi_lainnya``. Kode, bukan label, yang disimpan.
MURMUR_LOKASI_CHOICES = ('AORTA', 'PULMONAL', 'TRIKUSPID', 'MITRAL', 'LAINNYA')
MURMUR_LOKASI_LABELS = {
    'AORTA': 'Fokus Aorta (ICS II Kanan)',
    'PULMONAL': 'Fokus Pulmonal (ICS II Kiri)',
    'TRIKUSPID': 'Fokus Trikuspid (ICS IV Kiri Parasternal)',
    'MITRAL': 'Fokus Mitral (Apeks, ICS V LMC Sinistra)',
    'LAINNYA': 'Lokasi Lain (tuliskan)',
}
#: Nilai yang membuka field teks bebas di samping daftar tertutup.
MURMUR_LOKASI_LAINNYA = 'LAINNYA'

#: S6-L2-01 — JVP, nilai baku v2.1.
JVP_CHOICES = ('TIDAK_MENINGKAT', 'MENINGKAT')
JVP_LABELS = {
    'TIDAK_MENINGKAT': 'Tidak Meningkat (5 + 0 s.d. 2 cmH2O)',
    'MENINGKAT': 'Meningkat (5 + ≥ 3 cmH2O)',
}

#: S6-L2-02 — edema ekstremitas bawah / sakral.
EDEMA_CHOICES = ('TIDAK_ADA', 'PRETIBIAL_RINGAN', 'TUNGKAI_JELAS_ANASARKA')
EDEMA_LABELS = {
    'TIDAK_ADA': 'Tidak Ada Edema',
    'PRETIBIAL_RINGAN': 'Edema Pretibial Ringan (+1/+2)',
    'TUNGKAI_JELAS_ANASARKA': 'Edema Tungkai Jelas (+3/+4) / Anasarka',
}

#: S6-L2-03 — hepatomegali (pembesaran hati), ditambahkan pada Task 15.
HEPATOMEGALI_CHOICES = ('TIDAK_TERABA', 'TERABA')
HEPATOMEGALI_LABELS = {
    'TIDAK_TERABA': 'Tidak Teraba Membesar',
    'TERABA': 'Teraba Membesar',
}

#: S6-L2-04 — perfusi & pulsasi perifer (CRT ikut di dalam opsinya).
PERFUSI_PERIFER_CHOICES = ('AKRAL_HANGAT_CRT_NORMAL', 'AKRAL_DINGIN_CRT_MEMANJANG')
PERFUSI_PERIFER_LABELS = {
    'AKRAL_HANGAT_CRT_NORMAL': 'Akral Hangat, CRT < 2 detik, Pulsasi Kuat',
    'AKRAL_DINGIN_CRT_MEMANJANG': 'Akral Dingin / CRT ≥ 3 detik / Pulsasi Melemah',
}

# ── Langkah 8 & 9 (F5, matriks S8-L1-01..05, S8-L2-01..03, S9-L1-19) ────────
# Setiap daftar di bawah adalah salinan opsi matriks apa adanya. Tidak ada
# ambang, interval, atau kelas obat yang dikarang di sini: yang tidak tertulis
# di matriks tidak ada di daftar.

#: S8-L1-01 — toolbar metode input yang dipakai bersama Langkah 8 dan 9.
#: ``AI`` ada di daftar matriks, tetapi penyedianya baru F9; karena itu nilai
#: ``AI`` ditolak saat simpan (lihat ``INPUT_MODE_UNAVAILABLE``), bukan
#: diterima lalu diabaikan.
INPUT_MODE_CHOICES = ('MANUAL', 'MASTER', 'AI')
INPUT_MODE_LABELS = {
    'MANUAL': 'Manual: pengisian langsung DPJP/PPA',
    'MASTER': 'Master: katalog ICD-10 / formularium / paket edukasi',
    'AI': 'Bantuan AI (Clinical Decision Support)',
}
#: Mode yang belum punya penyedia pada rilis ini (F9).
INPUT_MODE_UNAVAILABLE = ('AI',)

#: F6.3 — matriks S9-L1-09 (quick-chips keluhan) dan S9-L1-10 (kepatuhan
#: terapi), verbatim. Kode pendek disimpan; label dirender template.
KELUHAN_CPPT_CHOICES = (
    'SESAK_NAPAS', 'NYERI_DADA', 'ORTOPNEA', 'PND', 'BERDEBAR',
    'EDEMA_TUNGKAI', 'PUSING_PRESINKOP',
)
KELUHAN_CPPT_LABELS = {
    'SESAK_NAPAS': 'Sesak napas',
    'NYERI_DADA': 'Nyeri dada',
    'ORTOPNEA': 'Ortopnea',
    'PND': 'PND (paroxysmal nocturnal dyspnea)',
    'BERDEBAR': 'Berdebar',
    'EDEMA_TUNGKAI': 'Edema tungkai',
    'PUSING_PRESINKOP': 'Pusing / presinkop',
}

KEPATUHAN_TERAPI_CHOICES = (
    'PATUH_PENUH', 'SEBAGIAN_TERLEWAT', 'MENGHENTIKAN_SENDIRI', 'BELUM_MEMULAI',
)
KEPATUHAN_TERAPI_LABELS = {
    'PATUH_PENUH': 'Patuh penuh',
    'SEBAGIAN_TERLEWAT': 'Sebagian terlewat',
    'MENGHENTIKAN_SENDIRI': 'Menghentikan sendiri',
    'BELUM_MEMULAI': 'Belum memulai',
}

#: S8-L1-02 — diagnosis kerja utama. Matriks menulis kode ICD-10 di dalam
#: labelnya (``I10``, ``I20/I25``, …); kode pendek di sini mempertahankan
#: pengelompokan itu tanpa memecah satu opsi menjadi beberapa.
DIAGNOSIS_UTAMA_KATEGORI_CHOICES = (
    'I10', 'I20_I25', 'I50', 'I48_I49', 'I34_I38', 'LAINNYA',
)
DIAGNOSIS_UTAMA_KATEGORI_LABELS = {
    'I10': 'Hipertensi Esensial (I10)',
    'I20_I25': 'Penyakit Jantung Koroner / Angina Pektoris (I20/I25)',
    'I50': 'Gagal Jantung / CHF (I50)',
    'I48_I49': 'Aritmia Jantung / Atrial Fibrilasi (I48/I49)',
    'I34_I38': 'Penyakit Katup Jantung (I34–I38)',
    'LAINNYA': 'Diagnosis Lainnya',
}

#: S8-L1-04 — klasifikasi fungsional / stratifikasi risiko. Matriks
#: menempatkan NYHA, CCS, dan risiko rendah–sedang/tinggi pada **satu**
#: dropdown, jadi tidak dipecah menjadi tiga field.
KLASIFIKASI_FUNGSIONAL_CHOICES = (
    'NYHA_I', 'NYHA_II', 'NYHA_III', 'NYHA_IV',
    'CCS_I', 'CCS_II', 'CCS_III', 'CCS_IV',
    'RISIKO_RENDAH_SEDANG', 'RISIKO_TINGGI',
)
KLASIFIKASI_FUNGSIONAL_LABELS = {
    'NYHA_I': 'NYHA Kelas I',
    'NYHA_II': 'NYHA Kelas II',
    'NYHA_III': 'NYHA Kelas III',
    'NYHA_IV': 'NYHA Kelas IV',
    'CCS_I': 'CCS Kelas I',
    'CCS_II': 'CCS Kelas II',
    'CCS_III': 'CCS Kelas III',
    'CCS_IV': 'CCS Kelas IV',
    'RISIKO_RENDAH_SEDANG': 'Risiko Rendah–Sedang',
    'RISIKO_TINGGI': 'Risiko Tinggi',
}

#: S8-L1-05 — rencana tindak lanjut utama.
RENCANA_TINDAK_LANJUT_CHOICES = (
    'RAJAL_KONTROL_POLI', 'RAWAT_INAP_ICCU_HCU', 'RUJUK_RS_JEJARING', 'MENUNGGU_PENUNJANG',
)
RENCANA_TINDAK_LANJUT_LABELS = {
    'RAJAL_KONTROL_POLI': 'Rawat Jalan / Kontrol Poli Jantung',
    'RAWAT_INAP_ICCU_HCU': 'Rawat Inap / ICCU / HCU',
    'RUJUK_RS_JEJARING': 'Rujuk ke RS Jejaring / Intervensi Lanjut',
    'MENUNGGU_PENUNJANG': 'Menunggu Hasil Penunjang Lanjutan',
}

#: S8-L2-01 — status terapi farmakologis / e-resep.
TERAPI_STATUS_CHOICES = (
    'RESEP_RAJAL', 'PENYESUAIAN_DOSIS', 'TINDAKAN_POLI', 'BELUM_DIBERIKAN',
)
TERAPI_STATUS_LABELS = {
    'RESEP_RAJAL': 'Diberikan Resep Rawat Jalan',
    'PENYESUAIAN_DOSIS': 'Penyesuaian Dosis Obat Rutin',
    'TINDAKAN_POLI': 'Tindakan / Injeksi di Poli',
    'BELUM_DIBERIKAN': 'Belum Diberikan',
}

#: S8-L2-02 — edukasi pasien & keluarga (Standar KE STARKES). Multi-select.
EDUKASI_KARDIO_CHOICES = (
    'POLA_HIDUP_MEROKOK',
    'DIET_RENDAH_GARAM_LEMAK_CAIRAN',
    'KEPATUHAN_GDMT_EFEK_SAMPING',
    'TANDA_BAHAYA_IGD',
)
EDUKASI_KARDIO_LABELS = {
    'POLA_HIDUP_MEROKOK': 'Pola Hidup Sehat & Berhenti Merokok',
    'DIET_RENDAH_GARAM_LEMAK_CAIRAN': 'Diet Rendah Garam/Lemak & Pembatasan Cairan',
    'KEPATUHAN_GDMT_EFEK_SAMPING': 'Kepatuhan Minum Obat GDMT & Pemantauan Efek Samping',
    'TANDA_BAHAYA_IGD': 'Tanda Bahaya (Red Flags) Kapan Harus ke IGD',
}

#: S8-L2-03 — jadwal kontrol berikutnya. Interval hari hanya untuk tiga opsi
#: pertama; opsi terakhir tidak memberi jarak, jadi tidak ada tanggal yang
#: dihitung untuknya (AMBIGU-19).
JADWAL_KONTROL_CHOICES = ('H7', 'H14', 'H30', 'SESUAI_JADWAL_TINDAKAN')
JADWAL_KONTROL_LABELS = {
    'H7': '7 Hari',
    'H14': '14 Hari',
    'H30': '30 Hari',
    'SESUAI_JADWAL_TINDAKAN': 'Sesuai Jadwal Tindakan / Hasil Lab',
}
#: Jarak hari per kode jadwal; opsi tanpa jarak tidak ada di sini.
JADWAL_KONTROL_HARI = {'H7': 7, 'H14': 14, 'H30': 30}

#: S9-L1-19 — pintasan regimen GDMT & penyesuaian dosis. Matriks memberi empat
#: pilihan; tidak ada dosis angka di sini karena matriks tidak menyebutnya.
GDMT_PENYESUAIAN_CHOICES = (
    'MULAI_DOSIS_RENDAH', 'TITRASI_NAIK', 'TAHAN_TURUNKAN_DOSIS', 'LANJUTKAN_DOSIS',
)
GDMT_PENYESUAIAN_LABELS = {
    'MULAI_DOSIS_RENDAH': 'Mulai Dosis Rendah',
    'TITRASI_NAIK': 'Titrasi Naik',
    'TAHAN_TURUNKAN_DOSIS': 'Tahan / Turunkan Dosis',
    'LANJUTKAN_DOSIS': 'Lanjutkan Dosis Saat Ini',
}

#: Pemetaan kode → label untuk seluruh langkah; dipakai template dan API draft
#: supaya nilai mentah tidak pernah tampil sebagai kode di layar.
STEP_LABELS = {
    'penjamin': PENJAMIN_LABELS,
    'jenis_kunjungan_klinis': JENIS_KUNJUNGAN_KLINIS_LABELS,
    'cara_datang': CARA_DATANG_LABELS,
    'hepatomegali': HEPATOMEGALI_LABELS,
    'alergi_status': ALERGI_STATUS_LABELS,
    'risiko_jatuh_kategori': RISIKO_JATUH_KATEGORI_LABELS,
    'skrining_gizi_kategori': SKRINING_GIZI_KATEGORI_LABELS,
    'keadaan_umum_kardio': KEADAAN_UMUM_KARDIO_LABELS,
    'asal_rujukan': ASAL_RUJUKAN_LABELS,
    'status_rujukan': STATUS_RUJUKAN_LABELS,
    'mobilitas_datang': MOBILITAS_DATANG_LABELS,
    'red_flag_kardio': RED_FLAG_LABELS,
    'alur_awal': ALUR_AWAL_LABELS,
    'keluhan_utama_kardio': KELUHAN_UTAMA_LABELS,
    'nyeri_karakteristik_kardio': NYERI_KARAKTERISTIK_LABELS,
    'nyeri_penjalaran': NYERI_PENJALARAN_LABELS,
    'irama_nadi': IRAMA_NADI_LABELS,
    'status_fungsional': STATUS_FUNGSIONAL_LABELS,
    'dukungan_sosial': DUKUNGAN_SOSIAL_LABELS,
    'iktus_kordis': IKTUS_KORDIS_LABELS,
    'bunyi_jantung': BUNYI_JANTUNG_LABELS,
    'bunyi_napas': BUNYI_NAPAS_LABELS,
    'onset_gejala': ONSET_GEJALA_LABELS,
    'pemicu_gejala': PEMICU_GEJALA_LABELS,
    'riwayat_jantung': RIWAYAT_JANTUNG_LABELS,
    'faktor_risiko_kardio': FAKTOR_RISIKO_LABELS,
    'status_merokok': STATUS_MEROKOK_LABELS,
    'status_kehamilan_menyusui': STATUS_KEHAMILAN_LABELS,
    'kepatuhan_obat': KEPATUHAN_OBAT_LABELS,
    'obat_rutin': OBAT_RUTIN_LABELS,
    'kondisi_psikologis': KONDISI_PSIKOLOGIS_LABELS,
    'kebutuhan_spiritual': KEBUTUHAN_SPIRITUAL_LABELS,
    'murmur_derajat': MURMUR_DERAJAT_LABELS,
    'murmur_lokasi': MURMUR_LOKASI_LABELS,
    'jvp': JVP_LABELS,
    'edema_ekstremitas': EDEMA_LABELS,
    'perfusi_perifer': PERFUSI_PERIFER_LABELS,
    'input_mode': INPUT_MODE_LABELS,
    'diagnosis_utama_kategori': DIAGNOSIS_UTAMA_KATEGORI_LABELS,
    'klasifikasi_fungsional': KLASIFIKASI_FUNGSIONAL_LABELS,
    'rencana_tindak_lanjut': RENCANA_TINDAK_LANJUT_LABELS,
    'terapi_status': TERAPI_STATUS_LABELS,
    'edukasi': EDUKASI_KARDIO_LABELS,
    'jadwal_kontrol': JADWAL_KONTROL_LABELS,
    'gdmt_penyesuaian': GDMT_PENYESUAIAN_LABELS,
    'kondisi_akhir_rajal': KONDISI_AKHIR_RAJAL_LABELS,
    'respons_terapi': RESPONS_TERAPI_LABELS,
    'disposisi': DISPOSISI_RAJAL_LABELS,
    'disposisi_tindakan': TINDAKAN_ELEKTIF_LABELS,
    'disposisi_poli': dict(POLIKLINIK_CHOICES),
    'insiden_keselamatan': INSIDEN_RAJAL_LABELS,
}
# Pilihan Poli Spesialis Bedah (dokumen v2.3): objek label yang sama dipakai
# bersama, jadi tidak ada salinan yang bisa menyimpang.
STEP_LABELS.update(_sb.LABELS)


@dataclass(frozen=True)
class ConditionalField:
    """Sub-field teks yang hanya sah untuk satu nilai pemicu (AMBIGU-17(b)).

    ``name`` wajib terisi bila ``trigger`` bernilai ``trigger_value``, dan wajib
    kosong untuk nilai lain. Aturan dua arah ini yang membuat daftar tertutup
    tetap dapat diagregasi: kode ``LAINNYA`` tidak pernah tersimpan tanpa
    keterangan, dan empat kode baku tidak pernah membawa teks liar.
    """

    name: str
    trigger: str
    trigger_value: str
    label: str = ''
    max_length: int = 200

def _ringkas_galat_rencana(galat):
    """Satu kalimat galat dari hasil ``validasi_rencana_tindakan``."""
    potongan = []
    for kunci, isi in galat.items():
        if kunci == '__all__':
            potongan.extend(isi)
        elif isinstance(isi, dict):
            potongan.extend(f'Baris {kunci + 1}, {nama}: {pesan}' for nama, pesan in isi.items())
        else:
            potongan.append(str(isi))
    return ' '.join(potongan)


@dataclass(frozen=True)
class StepField:
    """Satu input langkah rajal: nama, bentuk, dan batas nilai."""

    name: str
    kind: str  # 'text' | 'select' | 'number' | 'boolean'
    label: str = ''
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None
    max_length: int = 4000
    #: Hanya untuk ``kind='group'``: sub-field yang membentuk satu dict.
    children: tuple = ()
    #: Hanya untuk ``kind='group'``: field kondisional antar sub-field.
    conditional: tuple = ()
    #: Lapis matriks v2.2: 1 = isian cepat, 2 = asesmen mendalam, 3 = lapis lanjutan
    #: (Poli Bedah).
    layer: int = 1
    #: Field warisan: diterima ``clean`` dan tidak pernah ditawarkan kosong;
    #: hanya dirender bila draf sudah memuat nilainya.
    legacy: bool = False
    #: Kode yang lolos ``clean`` tetapi tidak muncul sebagai ``<option>`` baru.
    #: Nilai tersimpan dirender sebagai "<label> (kode lama)".
    legacy_choices: tuple = ()
    #: Ambang pembuka: field hanya tampil bila nilai ``show_source`` >= angka ini
    #: (S4-L2-03: PQRST terbuka pada NRS >= 4). ``None`` = selalu tampil.
    show_min: int | None = None
    show_source: str = ''
    #: Hanya untuk ``kind='number'``: input menerima pecahan (``step="any"``).
    #: Tanpa itu peramban menolak 36,6 atau 60,5 sebelum formulir terkirim.
    decimal: bool = False
    #: Field hanya baca turunan data pendaftaran: tidak pernah dirender dan
    #: tidak masuk ringkasan Lapis 2, tetapi tetap diterima ``clean`` supaya
    #: draf lama tidak rusak. Langkah yang seluruh field-nya tersembunyi
    #: dihitung terpenuhi (lihat ``StepSpec.hidden_only``).
    tersembunyi: bool = False
    #: Hanya untuk ``kind='markers'``: ``'BEDAH'`` memakai diagram tubuh utuh;
    #: kosong memakai diagram kardio (perilaku Jantung).
    anatomy_profile: str = ''
    #: Peran yang boleh mengubah field ini. Kosong berarti mengikuti matriks
    #: langkah (``fill_roles``); diisi hanya bila isian pindah langkah tanpa
    #: memindahkan kewenangan menulisnya.
    roles: frozenset = frozenset()

    @property
    def accepted_choices(self):
        return tuple(self.choices) + tuple(self.legacy_choices)

    def clean(self, value):
        """Return ``(cleaned, error)``; ``error`` is a message or ``None``."""
        if value is None or value == '':
            return None, None
        if self.kind == 'text':
            if not isinstance(value, str):
                return None, 'Nilai harus berupa teks.'
            if len(value) > self.max_length:
                return None, f'Maksimal {self.max_length} karakter.'
            return value.strip(), None
        if self.kind == 'select':
            if value not in self.accepted_choices:
                return None, f'Pilihan harus salah satu dari: {", ".join(self.choices)}.'
            return value, None
        if self.kind == 'multiselect':
            if not isinstance(value, list):
                return None, 'Nilai harus berupa daftar pilihan.'
            if len(set(value)) != len(value):
                return None, 'Pilihan tidak boleh berulang.'
            unknown = [code for code in value if code not in self.choices]
            if unknown:
                return None, f'Pilihan harus salah satu dari: {", ".join(self.choices)}.'
            return value, None
        if self.kind == 'date':
            from datetime import date
            if not isinstance(value, str):
                return None, 'Tanggal harus berupa teks tahun-bulan-tanggal.'
            teks = value.strip()
            if not teks:
                return '', None
            try:
                date.fromisoformat(teks)
            except ValueError:
                return None, 'Tanggal harus berformat tahun-bulan-tanggal.'
            return teks, None
        if self.kind == 'tindakan_plan':
            from klinis.models import MasterIcd9
            from .poli_tindakan_schema import validasi_rencana_tindakan
            rows, galat = validasi_rencana_tindakan(
                value, icd9_ada=lambda kode: MasterIcd9.objects.filter(kode=kode).exists())
            if galat:
                return None, _ringkas_galat_rencana(galat)
            return rows, None
        if self.kind == 'markers':
            from .anatomy_markers import (
                BEDAH_KINDS, BEDAH_SIDES, POLI_KINDS, POLI_SIDES, validate_markers,
            )
            # Jalur rajal jantung: diagram kardio + penanda lama FRONT/BACK tetap
            # diterima. IGD tetap memakai default validate_markers (tidak berubah).
            if self.anatomy_profile == 'BEDAH':
                markers, error = validate_markers(value, sides=BEDAH_SIDES, kinds=BEDAH_KINDS)
            else:
                markers, error = validate_markers(value, sides=POLI_SIDES, kinds=POLI_KINDS)
            return (None, error) if error else (markers, None)
        if self.kind == 'group':
            if not isinstance(value, dict):
                return None, 'Nilai harus berupa objek.'
            unknown = sorted(set(value) - {child.name for child in self.children})
            if unknown:
                return None, f'Bagian tidak dikenal: {", ".join(unknown)}.'
            cleaned, problems = {}, []
            for child in self.children:
                if child.name not in value:
                    continue
                child_value, error = child.clean(value[child.name])
                if error:
                    problems.append(f'{child.name}: {error}')
                elif child_value is not None:
                    cleaned[child.name] = child_value
            if problems:
                return None, ' '.join(problems)
            for rule in self.conditional:
                text = cleaned.get(rule.name)
                if cleaned.get(rule.trigger) == rule.trigger_value:
                    if not text:
                        problems.append(
                            f'{rule.name}: wajib diisi bila {rule.trigger} = {rule.trigger_value}.')
                elif text:
                    problems.append(
                        f'{rule.name}: hanya boleh diisi bila {rule.trigger} = {rule.trigger_value}.')
            if problems:
                return None, ' '.join(problems)
            return cleaned, None
        if self.kind == 'number':
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None, 'Nilai harus berupa angka.'
            if self.minimum is not None and value < self.minimum:
                return None, f'Nilai minimal {self.minimum:g}.'
            if self.maximum is not None and value > self.maximum:
                return None, f'Nilai maksimal {self.maximum:g}.'
            return value, None
        if self.kind == 'boolean':
            if not isinstance(value, bool):
                return None, 'Nilai harus boolean.'
            return value, None
        return None, 'Bentuk field tidak dikenal.'


@dataclass(frozen=True)
class StepSpec:
    """Satu langkah rajal: judul + daftar field yang boleh ditulis."""

    number: int
    title: str
    fields: tuple = field(default_factory=tuple)

    @property
    def field_names(self):
        return tuple(item.name for item in self.fields)

    @property
    def hidden_only(self):
        """True bila tidak ada field yang benar-benar diisi pengguna.

        Langkah seperti ini (kini Langkah 1) hanya membaca data pendaftaran,
        jadi dihitung terpenuhi pada kelengkapan dan finalisasi.
        """
        return bool(self.fields) and all(item.tersembunyi for item in self.fields)

    def merge(self, stored, payload, cleaned):
        """Isi langkah sesudah disimpan: gabungan draft lama dan isian baru.

        Kunci yang dikirim kosong dihapus, karena pengguna mengosongkannya.
        Kecuali select yang menyimpan kode yang tidak dikenalnya: formulir tidak
        dapat menampilkannya, jadi kosong dari sana bukan perintah menghapus.
        """
        by_name = {item.name: item for item in self.fields}
        merged = {**stored, **cleaned}
        for name, value in payload.items():
            if value is not None and value != '':
                continue
            spec = by_name.get(name)
            if (spec is not None and spec.kind == 'select'
                    and stored.get(name) not in spec.accepted_choices):
                continue
            merged.pop(name, None)
        return merged

    def validate(self, payload):
        """Return ``(cleaned, errors)``; ``errors`` is ``{field: [message]}``."""
        errors = {}
        cleaned = {}
        by_name = {item.name: item for item in self.fields}
        for name, value in payload.items():
            spec = by_name.get(name)
            if spec is None:
                errors['__all__'] = ['Field tidak dimiliki langkah ini.']
                continue
            value, error = spec.clean(value)
            if error:
                errors.setdefault(name, []).append(error)
            elif value is not None:
                cleaned[name] = value
        return cleaned, errors


def _vital(name, minimum, maximum, label, layer=1, decimal=False):
    return StepField(name, 'number', label=label, minimum=minimum, maximum=maximum, layer=layer,
                     decimal=decimal)

def _tanggal_elektif(nilai):
    """``(date, None)`` bila sah, selain itu ``(None, pesan)``; tidak boleh lampau."""
    from datetime import date

    from django.utils import timezone

    if not isinstance(nilai, str) or not nilai.strip():
        return None, 'Tanggal tindakan elektif wajib diisi.'
    try:
        tanggal = date.fromisoformat(nilai.strip())
    except ValueError:
        return None, 'Tanggal tindakan elektif harus berformat tahun-bulan-tanggal.'
    if tanggal < timezone.localdate():
        return None, 'Tanggal tindakan elektif tidak boleh sebelum hari ini.'
    return tanggal, None


def _tanggal_kontrol(nilai):
    """``(date, None)`` bila sah, selain itu ``(None, pesan)``; tidak boleh lampau."""
    from datetime import date

    from django.utils import timezone

    if not isinstance(nilai, str) or not nilai.strip():
        return None, 'Tanggal kontrol wajib diisi.'
    try:
        tanggal = date.fromisoformat(nilai.strip())
    except ValueError:
        return None, 'Tanggal kontrol harus berformat tahun-bulan-tanggal.'
    if tanggal < timezone.localdate():
        return None, 'Tanggal kontrol tidak boleh sebelum hari ini.'
    return tanggal, None


def validate_disposisi_rajal(values):
    """Aturan percabangan S10-L1-05; fungsi murni tanpa akses basis data.

    Kembalian berbentuk ``{field: [pesan]}`` seperti ``StepSpec.validate``.
    Syarat per cabang dikutip dari matriks: rujuk antar-poli menuntut
    poliklinik tujuan + alasan konsultasi; rujuk keluar menuntut RS tujuan,
    alasan rujukan, dan kondisi stabilisasi.
    """
    errors = {}
    disposition = values.get('disposisi')
    if disposition not in DISPOSISI_RAJAL_CHOICES:
        return {'disposisi': ['Pilih disposisi pasien.']}
    if disposition == 'RUJUK_ANTAR_POLI':
        if values.get('disposisi_poli') not in POLI_TUJUAN_CHOICES:
            errors['disposisi_poli'] = ['Pilih poliklinik tujuan internal.']
        if not (values.get('disposisi_alasan') or '').strip():
            errors['disposisi_alasan'] = ['Alasan konsultasi wajib diisi.']
    elif disposition == 'TINDAKAN_ELEKTIF':
        if values.get('disposisi_tindakan') not in TINDAKAN_ELEKTIF_CHOICES:
            errors['disposisi_tindakan'] = ['Pilih jenis tindakan elektif.']
        tanggal, galat = _tanggal_elektif(values.get('disposisi_tanggal'))
        if galat:
            errors['disposisi_tanggal'] = [galat]
    elif disposition == 'RUJUK_KELUAR':
        if not (values.get('disposisi_rs_tujuan') or '').strip():
            errors['disposisi_rs_tujuan'] = ['RS tujuan rujukan wajib diisi.']
        if not (values.get('disposisi_alasan') or '').strip():
            errors['disposisi_alasan'] = ['Alasan rujukan wajib diisi.']
        if not (values.get('disposisi_stabilisasi') or '').strip():
            errors['disposisi_stabilisasi'] = ['Kondisi stabilisasi wajib diisi.']
    return errors


def validate_alergi_rajal(values):
    """Aturan wajib bersyarat S3-L2-06; fungsi murni tanpa akses basis data.

    Memilih salah satu kode alergi menuntut nama zat **dan** jenis reaksi.
    Kembalian berbentuk ``{field: [pesan]}`` seperti ``StepSpec.validate``.
    """
    errors = {}
    status = values.get('alergi_status')
    if status not in ALERGI_WAJIB_ZAT:
        return errors
    for name, label in (('alergi_zat', 'Nama zat'), ('alergi_reaksi', 'Jenis reaksi')):
        if not (values.get(name) or '').strip():
            errors[name] = [f'{label} wajib diisi bila memilih alergi.']
    return errors


def validate_jantung_rules(step, values, draft=None):
    """Aturan lintas-field Poli Jantung (alergi Langkah 3, disposisi Langkah 10)."""
    if step == 3:
        return validate_alergi_rajal(values)
    if step == 10:
        return validate_disposisi_rajal(values)
    return {}


#: Kerangka 10 langkah POLI-JANTUNG (F1.3). Kedalaman klinis kardiologi
#: ditambahkan F2/F3/F5/F6/F7 pada langkah yang sama — F1 hanya menetapkan
#: bentuk, nama, dan batas nilai supaya mesin dapat diuji ujung ke ujung.
RAJAL_JANTUNG_STEPS = {
    1: StepSpec(1, 'Registrasi & Penjamin', (
        StepField('penjamin', 'select', label='Penjamin', choices=PENJAMIN_CHOICES, tersembunyi=True),
        StepField('jenis_kunjungan_klinis', 'select', label='Jenis kunjungan klinis',
                  choices=JENIS_KUNJUNGAN_KLINIS_CHOICES, legacy_choices=JENIS_KUNJUNGAN_KLINIS_LEGACY,
                  tersembunyi=True),
        StepField('asal_rujukan', 'select', label='Asal rujukan', choices=ASAL_RUJUKAN_CHOICES, layer=2, tersembunyi=True),
        StepField('status_rujukan', 'select', label='Status rujukan / SEP', choices=STATUS_RUJUKAN_CHOICES, layer=2, tersembunyi=True),
    )),
    2: StepSpec(2, 'Triase & Cara Datang', (
        StepField('keluhan_utama', 'text', label='Keluhan utama'),
        StepField('cara_datang', 'select', label='Cara datang (kode lama)', choices=(), legacy=True,
                  legacy_choices=CARA_DATANG_CHOICES),
        StepField('mobilitas_datang', 'select', label='Cara datang', choices=MOBILITAS_DATANG_CHOICES),
        StepField('red_flag_kardio', 'select', label='Red flag kardiovaskular', choices=RED_FLAG_CHOICES),
        StepField('alur_awal', 'select', label='Keputusan alur awal', choices=ALUR_AWAL_CHOICES),
        # S2-L2-01/S2-L2-02 — matriks menempatkan keduanya di Langkah 2 Lapis 2.
        StepField('onset_gejala', 'select', label='Waktu onset gejala utama', choices=ONSET_GEJALA_CHOICES, layer=2),
        StepField('pemicu_gejala', 'select', label='Pemicu gejala', choices=PEMICU_GEJALA_CHOICES, layer=2),
    )),
    3: StepSpec(3, 'Anamnesis & Riwayat', (
        StepField('anamnesis_rps', 'text', label='Riwayat penyakit sekarang'),
        StepField('keluhan_utama_kardio', 'select', label='Keluhan utama kardiovaskular', choices=KELUHAN_UTAMA_CHOICES),
        StepField('nyeri_karakteristik_kardio', 'select', label='Karakteristik nyeri dada', choices=NYERI_KARAKTERISTIK_CHOICES),
        StepField('nyeri_penjalaran', 'select', label='Penjalaran nyeri', choices=NYERI_PENJALARAN_CHOICES),
        StepField('riwayat_jantung', 'multiselect', label='Riwayat penyakit jantung sebelumnya', choices=RIWAYAT_JANTUNG_CHOICES, layer=2),
        StepField('faktor_risiko_kardio', 'multiselect', label='Faktor risiko kardiovaskular', choices=FAKTOR_RISIKO_CHOICES, layer=2),
        StepField('status_merokok', 'select', label='Status merokok', choices=STATUS_MEROKOK_CHOICES, layer=2),
        # Batas angka tidak ada pada matriks (S3-L2-03 hanya menyebut "estimasi
        # batang/hari dan lama merokok"), jadi tidak ada minimum/maksimum yang
        # dikarang di sini.
        StepField('batang_per_hari', 'number', label='Estimasi batang/hari', layer=2, decimal=True),
        StepField('tahun_merokok', 'number', label='Lama merokok (tahun)', layer=2, decimal=True),
        StepField('status_kehamilan_menyusui', 'select', label='Status kehamilan & menyusui', choices=STATUS_KEHAMILAN_CHOICES, layer=2),
        StepField('kepatuhan_obat', 'select', label='Riwayat obat rutin kardiovaskular (kepatuhan)', choices=KEPATUHAN_OBAT_CHOICES, layer=2),
        StepField('obat_rutin', 'multiselect', label='Kelompok obat rutin', choices=OBAT_RUTIN_CHOICES, layer=2),
        StepField('obat_rutin_terakhir', 'text', label='Waktu konsumsi dosis terakhir', max_length=200, layer=2),
        # S3-L2-06: alergi wajib menyebut zat + reaksi; badge merah di header
        # dan baris antrean mengikuti master pasien (lihat poli_allergy).
        StepField('alergi_status', 'select', label='Riwayat alergi obat / zat kontras',
                  choices=ALERGI_STATUS_CHOICES, layer=2),
        StepField('alergi_zat', 'text', label='Nama zat penyebab alergi', max_length=200, layer=2),
        StepField('alergi_reaksi', 'text', label='Jenis reaksi alergi', max_length=200, layer=2),
    )),
    4: StepSpec(4, 'Tanda-Tanda Vital', (
        _vital('ttv_sistole', 0, 350, 'Sistole'),
        _vital('ttv_diastole', 0, 250, 'Diastole'),
        _vital('ttv_nadi', 0, 350, 'Nadi'),
        _vital('ttv_rr', 0, 150, 'Laju napas'),
        _vital('ttv_suhu', 20, 45, 'Suhu', decimal=True),
        _vital('ttv_spo2', 0, 100, 'SpO2'),
        _vital('ttv_skala_nyeri', 0, 10, 'Skala nyeri', layer=2),
        # S4-L2-03: NRS >= 4 membuka asesmen nyeri komprehensif PQRST.
        StepField('nyeri_p', 'text', label='P: pencetus / pereda nyeri', max_length=500, layer=2,
                  show_min=4, show_source='ttv_skala_nyeri'),
        StepField('nyeri_q', 'text', label='Q: kualitas nyeri', max_length=500, layer=2,
                  show_min=4, show_source='ttv_skala_nyeri'),
        StepField('nyeri_r', 'text', label='R: lokasi & penjalaran nyeri', max_length=500, layer=2,
                  show_min=4, show_source='ttv_skala_nyeri'),
        StepField('nyeri_s', 'text', label='S: skala & durasi nyeri', max_length=500, layer=2,
                  show_min=4, show_source='ttv_skala_nyeri'),
        StepField('nyeri_t', 'text', label='T: waktu timbul nyeri', max_length=500, layer=2,
                  show_min=4, show_source='ttv_skala_nyeri'),
        StepField('nyeri_evaluasi_ulang', 'text', label='Rencana evaluasi ulang nyeri',
                  max_length=500, layer=2, show_min=4, show_source='ttv_skala_nyeri'),
        StepField('irama_nadi', 'select', label='Irama nadi', choices=IRAMA_NADI_CHOICES),
        _vital('berat_badan', 1, 400, 'Berat badan (kg)', layer=2, decimal=True),
        _vital('tinggi_badan', 30, 250, 'Tinggi badan (cm)', layer=2, decimal=True),
    )),
    5: StepSpec(5, 'Skrining Gizi & Jatuh', (
        StepField('risiko_jatuh_kategori', 'select', label='Skrining risiko jatuh',
                  choices=RISIKO_JATUH_KATEGORI_CHOICES),
        StepField('skrining_gizi_kategori', 'select', label='Skrining gizi awal (MST)',
                  choices=SKRINING_GIZI_KATEGORI_CHOICES),
        # Skor angka v1 tetap opsional; matriks tidak menetapkan skornya (AMBIGU-08).
        _vital('skrining_gizi_mst', 0, 5, 'Skor MST (opsional)'),
        _vital('skrining_jatuh_skor', 0, 125, 'Skor Morse (opsional)'),
        StepField('status_fungsional', 'select', label='Status fungsional', choices=STATUS_FUNGSIONAL_CHOICES),
        StepField('dukungan_sosial', 'select', label='Dukungan sosial & keluarga', choices=DUKUNGAN_SOSIAL_CHOICES, layer=2),
        # S5-L2-01, S5-L2-03 — aspek psikologis & spiritual (F3.7).
        StepField('kondisi_psikologis', 'select', label='Kondisi psikologis / kecemasan', choices=KONDISI_PSIKOLOGIS_CHOICES, layer=2),
        StepField('kebutuhan_spiritual', 'select', label='Kebutuhan spiritual / nilai budaya khusus', choices=KEBUTUHAN_SPIRITUAL_CHOICES, layer=2),
        StepField('keterangan_spiritual', 'text', label='Keterangan pendampingan rohani/budaya', max_length=500, layer=2),
    )),
    6: StepSpec(6, 'Pemeriksaan Fisik', (
        StepField('keadaan_umum_kardio', 'select', label='Keadaan umum & kesadaran',
                  choices=KEADAAN_UMUM_KARDIO_CHOICES),
        # S6-L1-01: skor GCS "bila diperlukan"; batas 3-15 adalah skala GCS baku.
        StepField('gcs_total', 'number', label='Skor GCS', minimum=3, maximum=15),
        StepField('keadaan_umum', 'text', label='Keadaan umum (teks v1)', legacy=True),
        StepField('fisik_lokalis', 'text', label='Pemeriksaan fisik lokalis'),
        StepField('iktus_kordis', 'select', label='Iktus kordis', choices=IKTUS_KORDIS_CHOICES),
        StepField('bunyi_jantung', 'select', label='Bunyi jantung & bunyi tambahan', choices=BUNYI_JANTUNG_CHOICES),
        StepField('bunyi_napas', 'select', label='Bunyi napas paru', choices=BUNYI_NAPAS_CHOICES),
        # F3.5: satu dict ``fisik_kardio`` berisi sub-pemeriksaan kardio
        # terstruktur. Derajat murmur dan lokasi katup keduanya dienumerasi.
        # AMBIGU-17(b) ditutup oleh keputusan produk: lima lokasi tertutup plus
        # teks bebas yang hanya sah untuk ``LAINNYA``.
        StepField('fisik_kardio', 'group', label='Pemeriksaan fisik kardiovaskular', children=(
            StepField('murmur_derajat', 'select', label='Derajat murmur', choices=MURMUR_DERAJAT_CHOICES),
            StepField('murmur_lokasi', 'select', label='Lokasi murmur / katup', choices=MURMUR_LOKASI_CHOICES),
            StepField('murmur_lokasi_lainnya', 'text', label='Keterangan lokasi lain', max_length=200),
            StepField('jvp', 'select', label='Tekanan vena jugularis (JVP)', choices=JVP_CHOICES),
            StepField('edema_ekstremitas', 'select', label='Edema ekstremitas bawah / sakral', choices=EDEMA_CHOICES),
            StepField('hepatomegali', 'select', label='Hepatomegali', choices=HEPATOMEGALI_CHOICES),
            StepField('perfusi_perifer', 'select', label='Perfusi & pulsasi perifer', choices=PERFUSI_PERIFER_CHOICES),
        ), conditional=(
            ConditionalField('murmur_lokasi_lainnya', 'murmur_lokasi', MURMUR_LOKASI_LAINNYA,
                             label='Keterangan lokasi lain'),
        ), layer=2),
        # F3.6: penanda anatomi memakai validasi yang sama dengan jalur IGD
        # (maks 100, koordinat 0–1), disimpan di payload — bukan kolom baru.
        StepField('penanda_anatomi', 'markers', label='Penanda anatomi'),
    )),
    7: StepSpec(7, 'Pemeriksaan Penunjang', (
        StepField('penunjang_catatan', 'text', label='Catatan penunjang'),
    )),
    8: StepSpec(8, 'Penetapan Diagnosis', (
        # S8-L1-01: toolbar Manual/Master/AI direkam sebagai nilai langkah,
        # sehingga provenance tiap isian dapat dibedakan tanpa kolom baru.
        StepField('input_mode', 'select', label='Metode input', choices=INPUT_MODE_CHOICES),
        StepField('diagnosis_utama_kategori', 'select', label='Diagnosis kerja utama',
                  choices=DIAGNOSIS_UTAMA_KATEGORI_CHOICES),
        StepField('diagnosa_utama', 'text', label='Diagnosis utama'),
        # S8-L1-04: satu dropdown memuat NYHA, CCS, dan stratifikasi risiko.
        StepField('klasifikasi_fungsional', 'select', label='Klasifikasi fungsional / stratifikasi risiko',
                  choices=KLASIFIKASI_FUNGSIONAL_CHOICES),
    )),
    9: StepSpec(9, 'Rencana dan Pelaksanaan (CPPT)', (
        StepField('input_mode', 'select', label='Metode input', choices=INPUT_MODE_CHOICES),
        StepField('cppt_ringkas', 'text', label='Ringkasan asuhan'),
        # K1: rencana pindah dari Langkah 8; yang boleh mengubahnya tetap DPJP.
        StepField('rencana_tindak_lanjut', 'select', label='Rencana tindak lanjut utama',
                  choices=RENCANA_TINDAK_LANJUT_CHOICES, roles=frozenset({'DPJP'})),
        StepField('rencana_terapi', 'text', label='Rencana terapi', roles=frozenset({'DPJP'})),
        StepField('terapi_status', 'select', label='Status terapi farmakologis / e-resep',
                  choices=TERAPI_STATUS_CHOICES, layer=2, roles=frozenset({'DPJP'})),
        StepField('edukasi', 'multiselect', label='Edukasi pasien & keluarga',
                  choices=EDUKASI_KARDIO_CHOICES, layer=2, roles=frozenset({'DPJP'})),
        # S8-L2-02 menuntut bukti bertanda tangan pasien/keluarga; nama
        # penerima edukasi karena itu ikut tercatat, bukan dikarang dari data
        # pasien saat PDF dibuat.
        StepField('edukasi_penerima', 'text', label='Nama pasien/keluarga penerima edukasi',
                  max_length=150, layer=2, roles=frozenset({'DPJP'})),
        StepField('jadwal_kontrol', 'select', label='Jadwal kontrol berikutnya',
                  choices=JADWAL_KONTROL_CHOICES, layer=2, roles=frozenset({'DPJP'})),
        # Task 17: rencana tindakan Lapis 2 (kategori, sub-jenis, kolom dinamis).
        StepField('rencana_tindakan', 'tindakan_plan', label='Rencana tindakan poliklinik',
                  layer=2, roles=frozenset({'DPJP'})),
    )),
    10: StepSpec(10, 'Evaluasi Akhir, Disposisi & Mutu', (
        # S10-L1-02/03 — kondisi akhir dan respons terapi, keduanya dropdown.
        StepField('kondisi_akhir_rajal', 'select', label='Kondisi akhir',
                  choices=KONDISI_AKHIR_RAJAL_CHOICES),
        StepField('respons_terapi', 'select', label='Respons terapi',
                  choices=RESPONS_TERAPI_CHOICES),
        # Catatan bebas pendamping dropdown; sudah ada sejak F1 dan tetap
        # dipakai sebagai keterangan, bukan pengganti pilihan matriks.
        StepField('evaluasi_respon_terapi', 'text', label='Catatan respons terapi'),
        # S10-L1-04 — tiga parameter TTV pulang, batas angka sama dengan
        # langkah 4 (tidak ada batas baru yang dikarang).
        _vital('ttv_pulang_sistole', 0, 350, 'Tekanan darah sistolik pulang (mmHg)'),
        _vital('ttv_pulang_diastole', 0, 250, 'Tekanan darah diastolik pulang (mmHg)'),
        _vital('ttv_pulang_nadi', 0, 350, 'Nadi pulang (bpm)'),
        # S10-L1-05 — percabangan disposisi beserta isian per cabang.
        StepField('disposisi', 'select', label='Disposisi pasien',
                  choices=DISPOSISI_RAJAL_CHOICES),
        StepField('disposisi_tindakan', 'select', label='Jenis tindakan elektif',
                  choices=TINDAKAN_ELEKTIF_CHOICES),
        StepField('disposisi_tanggal', 'date', label='Tanggal tindakan elektif'),
        StepField('disposisi_poli', 'select', label='Poliklinik tujuan (rujuk antar-poli)',
                  choices=POLI_TUJUAN_CHOICES),
        StepField('disposisi_alasan', 'text', label='Alasan konsultasi / rujukan',
                  max_length=2000),
        StepField('disposisi_rs_tujuan', 'text', label='RS tujuan (rujuk keluar)',
                  max_length=200),
        StepField('disposisi_stabilisasi', 'text',
                  label='Kondisi stabilisasi sebelum rujuk', max_length=2000),
        # S10-L2-01 — catatan insiden/risiko mutu unit.
        StepField('insiden_keselamatan', 'select',
                  label='Catatan insiden keselamatan / risiko mutu unit',
                  choices=INSIDEN_RAJAL_CHOICES, layer=2),
    )),
}


def _cm(name, label, layer=1):
    """Dimensi lesi dalam cm: pecahan boleh, nol dan negatif ditolak server."""
    return StepField(name, 'number', label=label, minimum=0, maximum=500, layer=layer, decimal=True)


def _catatan(name='catatan_tambahan', label='Catatan tambahan (bebas)'):
    """G1: kolom "Tambah Menu mengisi bebas" yang kosong di dokumen v2.3."""
    return StepField(name, 'text', label=label, max_length=2000, layer=2)


def validate_bedah_rules(step, values, draft=None):
    """Aturan lintas-field Poli Bedah; fungsi murni, ``{field: [pesan]}``.

    ``draft`` adalah draf seluruh langkah yang tersimpan (kunci ``'8'``, ``'9'``), untuk aturan
    yang melintasi langkah seperti sinkron klasifikasi dengan rencana tindak lanjut.
    """
    errors = {}

    def kosong(nama):
        return values.get(nama) in (None, '', [], {})

    if step == 3:
        if values.get('alergi_status_bedah') in _sb.KODE_ALERGI_WAJIB_ZAT:
            for nama, label in (('alergi_zat', 'Nama zat'), ('alergi_reaksi', 'Jenis reaksi')):
                if kosong(nama):
                    errors[nama] = [f'{label} wajib diisi bila memilih alergi.']
        if values.get('antikoagulan_status') in ('ADA_PATUH', 'ADA_TIDAK_PATUH'):
            if kosong('obat_pengencer'):
                errors['obat_pengencer'] = ['Pilih nama obat bila pasien memakai obat pengencer darah.']
            if kosong('obat_pengencer_terakhir'):
                errors['obat_pengencer_terakhir'] = ['Waktu dosis terakhir wajib diisi.']
        if values.get('status_merokok_bedah') == 'AKTIF':
            for nama, label in (('batang_per_hari', 'Estimasi batang per hari'),
                                ('tahun_merokok', 'Lama merokok (tahun)')):
                if kosong(nama):
                    errors[nama] = [f'{label} wajib diisi untuk perokok aktif.']
    if step == 6:
        for nama in ('lesi_panjang_cm', 'lesi_lebar_cm', 'lesi_kedalaman_cm'):
            nilai = values.get(nama)
            if nilai is not None and nilai <= 0:
                errors[nama] = ['Ukuran lesi harus lebih besar dari nol.']
        if values.get('klasifikasi_luka') == 'LUKA_BAKAR' and kosong('luka_bakar_tbsa'):
            errors['luka_bakar_tbsa'] = ['Persen TBSA wajib diisi untuk luka bakar.']
        if values.get('klasifikasi_luka') != 'LUKA_BAKAR' and not kosong('luka_bakar_tbsa'):
            errors['luka_bakar_tbsa'] = ['Persen TBSA hanya untuk luka bakar.']
        if values.get('pemeriksaan_khusus') == 'KGB_REGIONAL' and kosong('pemeriksaan_khusus_detail'):
            errors['pemeriksaan_khusus_detail'] = ['Detail KGB regional wajib diisi.']
    if step == 7:
        for status, interpretasi, label in (
                ('status_radiologi_bedah', 'interpretasi_radiologi_bedah', 'radiologi'),
                ('status_pa_bedah', 'interpretasi_pa_bedah', 'patologi anatomi')):
            if not kosong(interpretasi) and values.get(status) != _sb.STATUS_HASIL_TERBACA:
                errors[interpretasi] = [
                    f'Interpretasi {label} hanya dapat diisi setelah status {label} Selesai Terbaca.']
        pa_aktif = values.get('status_pa_bedah') not in (None, '', _sb.STATUS_BELUM_DIORDER)
        if pa_aktif:
            for nama, label in (('nomor_sediaan_pa', 'Nomor sediaan PA'),
                                ('lokasi_pengambilan_pa', 'Lokasi pengambilan jaringan')):
                if kosong(nama):
                    errors[nama] = [f'{label} wajib diisi bila pemeriksaan PA sudah diorder.']
    if step == 10:
        from pasien.services.poli_bedah_alur import galat_langkah10
        errors.update(galat_langkah10(values, draft))
    if step == 8:
        ada_diagnosis = not (kosong('diagnosis_utama_bedah') and kosong('diagnosa_utama'))
        if ada_diagnosis:
            for nama, label in (('lateralitas_diagnosis', 'Sisi anatomi'),
                                ('status_kepastian_diagnosis', 'Status kepastian')):
                if kosong(nama):
                    errors[nama] = [f'{label} wajib diisi untuk diagnosis kerja.']
        if values.get('diagnosis_utama_bedah') == _sb.DIAGNOSIS_LAINNYA and kosong('diagnosa_utama'):
            errors['diagnosa_utama'] = ['Tulis diagnosis atau kode ICD-10 bila memilih Diagnosis Lainnya.']
        klasifikasi = values.get('klasifikasi_urgensi_bedah') or None
        if klasifikasi in _sb.URGENSI_WAJIB_INDIKASI and kosong('indikasi_klasifikasi'):
            errors['indikasi_klasifikasi'] = ['Catatan indikasi wajib untuk rencana operasi elektif atau cito.']
        rencana = ((draft or {}).get('9') or {}).get('rencana_tindak_lanjut_bedah')
        if rencana and rencana not in _sb.rencana_diizinkan(klasifikasi):
            errors['klasifikasi_urgensi_bedah'] = [
                'Rencana tindak lanjut di Langkah 9 tidak sesuai dengan klasifikasi ini; '
                'ubah rencana di Langkah 9 terlebih dahulu.']
    if step == 9:
        rencana = values.get('rencana_tindak_lanjut_bedah')
        klasifikasi = (((draft or {}).get('8') or {}).get('klasifikasi_urgensi_bedah')) or None
        if rencana and rencana not in _sb.rencana_diizinkan(klasifikasi):
            if klasifikasi is None:
                errors['rencana_tindak_lanjut_bedah'] = [
                    'Tetapkan klasifikasi kasus dan urgensi di Langkah 8 sebelum memilih rencana operasi.']
            else:
                label = _sb.LABELS['klasifikasi_urgensi_bedah'][klasifikasi]
                errors['rencana_tindak_lanjut_bedah'] = [
                    f'Rencana ini tidak sesuai dengan klasifikasi {label}.']
        terapi = values.get('terapi_status_bedah')
        if terapi == _sb.PENGHENTIAN_OBAT and kosong('instruksi_penghentian_obat'):
            errors['instruksi_penghentian_obat'] = [
                'Tulis obat yang dihentikan atau disesuaikan beserta waktunya.']
        if terapi != _sb.PENGHENTIAN_OBAT and not kosong('instruksi_penghentian_obat'):
            errors['instruksi_penghentian_obat'] = [
                'Instruksi hanya untuk status terapi penghentian/penyesuaian obat pra-operasi.']
        if any(not kosong(n) for n in ('edukasi_topik_bedah', 'edukasi_metode_bedah',
                                       'edukasi_teachback_bedah')):
            for nama, label in (('edukasi_topik_bedah', 'Topik edukasi'),
                                ('edukasi_metode_bedah', 'Metode edukasi'),
                                ('edukasi_teachback_bedah', 'Evaluasi teach-back')):
                if kosong(nama):
                    errors[nama] = [f'{label} wajib diisi bila edukasi diberikan.']
        kontrol, manual = values.get('jadwal_kontrol_bedah'), values.get('tanggal_kontrol_manual')
        if kontrol == _sb.KONTROL_TANGGAL_MANUAL:
            _, galat = _tanggal_kontrol(manual)
            if galat:
                errors['tanggal_kontrol_manual'] = [galat]
        elif not kosong('tanggal_kontrol_manual'):
            errors['tanggal_kontrol_manual'] = ['Tanggal manual hanya untuk pilihan Pilih Tanggal Manual.']
    return errors


#: Kerangka 10 langkah POLI-BEDAH. Langkah 1-6 mengikuti dokumen v2.3; langkah
#: 7-10 sementara memakai bentuk umum dan diganti Fase 2-6.
RAJAL_BEDAH_STEPS = {
    1: StepSpec(1, 'Identitas & Penjamin', (
        StepField('penjamin_bedah', 'select', label='Penjamin', choices=_sb.CHOICES['penjamin_bedah'], tersembunyi=True),
        StepField('jenis_kunjungan_klinis_bedah', 'select', label='Jenis kunjungan',
                  choices=_sb.CHOICES['jenis_kunjungan_klinis_bedah'], tersembunyi=True),
        StepField('asal_rujukan_bedah', 'select', label='Asal rujukan',
                  choices=_sb.CHOICES['asal_rujukan_bedah'], layer=2, tersembunyi=True),
        StepField('status_rujukan_bedah', 'select', label='Status rujukan / SEP / surat kontrol',
                  choices=_sb.CHOICES['status_rujukan_bedah'], layer=2, tersembunyi=True),
    )),
    2: StepSpec(2, 'Skrining Awal & Red Flags', (
        StepField('mobilitas_datang', 'select', label='Cara datang', choices=MOBILITAS_DATANG_CHOICES),
        StepField('red_flag_bedah', 'select', label='Skrining red flags bedah',
                  choices=_sb.CHOICES['red_flag_bedah']),
        StepField('alur_awal_bedah', 'select', label='Keputusan alur awal',
                  choices=_sb.CHOICES['alur_awal_bedah']),
        StepField('onset_gejala_bedah', 'select', label='Waktu onset gejala / trauma',
                  choices=_sb.CHOICES['onset_gejala_bedah'], layer=2),
        StepField('mekanisme_keluhan', 'select', label='Mekanisme / pemicu keluhan',
                  choices=_sb.CHOICES['mekanisme_keluhan'], layer=2),
        _catatan(),
    )),
    3: StepSpec(3, 'Anamnesis & Riwayat Bedah', (
        StepField('keluhan_utama_bedah', 'select', label='Keluhan utama',
                  choices=_sb.CHOICES['keluhan_utama_bedah']),
        StepField('keluhan_utama', 'text', label='Keluhan utama (isian manual)', max_length=500),
        StepField('anamnesis_rps', 'text', label='Riwayat penyakit sekarang'),
        StepField('karakteristik_lesi', 'select', label='Karakteristik benjolan / luka',
                  choices=_sb.CHOICES['karakteristik_lesi']),
        StepField('gejala_penyerta_bedah', 'multiselect', label='Gejala penyerta saluran cerna / sistemik',
                  choices=_sb.CHOICES['gejala_penyerta_bedah']),
        StepField('riwayat_operasi', 'multiselect', label='Riwayat operasi & penyakit dahulu',
                  choices=_sb.CHOICES['riwayat_operasi'], layer=2),
        StepField('riwayat_penyakit_manual', 'text', label='Riwayat operasi & penyakit dahulu (isian manual)',
                  max_length=1000, layer=2),
        StepField('status_merokok_bedah', 'select', label='Kebiasaan merokok',
                  choices=_sb.CHOICES['status_merokok_bedah'], layer=2),
        StepField('batang_per_hari', 'number', label='Estimasi batang/hari', minimum=0, maximum=200,
                  layer=2, decimal=True),
        StepField('tahun_merokok', 'number', label='Lama merokok (tahun)', minimum=0, maximum=100,
                  layer=2, decimal=True),
        StepField('kehamilan_bedah', 'select', label='Status kehamilan & menyusui',
                  choices=_sb.CHOICES['kehamilan_bedah'], layer=2),
        StepField('antikoagulan_status', 'select', label='Riwayat obat rutin & antikoagulan/antiplatelet',
                  choices=_sb.CHOICES['antikoagulan_status'], layer=2),
        StepField('obat_pengencer', 'multiselect', label='Obat pengencer darah / kortikosteroid',
                  choices=_sb.CHOICES['obat_pengencer'], layer=2),
        StepField('obat_pengencer_terakhir', 'text', label='Waktu konsumsi dosis terakhir',
                  max_length=200, layer=2),
        StepField('alergi_status_bedah', 'select', label='Riwayat alergi obat / plester / lateks / zat kontras',
                  choices=_sb.CHOICES['alergi_status_bedah'], layer=2),
        StepField('alergi_zat', 'text', label='Nama zat penyebab alergi', max_length=200, layer=2),
        StepField('alergi_reaksi', 'text', label='Jenis reaksi alergi', max_length=200, layer=2),
        _catatan(),
    )),
    4: StepSpec(4, 'Tanda-Tanda Vital & Antropometri', (
        _vital('ttv_sistole', 0, 350, 'Sistole'),
        _vital('ttv_diastole', 0, 250, 'Diastole'),
        _vital('ttv_nadi', 0, 350, 'Nadi'),
        StepField('irama_nadi', 'select', label='Irama nadi', choices=IRAMA_NADI_CHOICES),
        _vital('ttv_rr', 0, 150, 'Laju napas'),
        _vital('ttv_spo2', 0, 100, 'SpO2'),
        _vital('ttv_suhu', 20, 45, 'Suhu', decimal=True),
        _vital('berat_badan', 1, 400, 'Berat badan (kg)', layer=2, decimal=True),
        _vital('tinggi_badan', 30, 250, 'Tinggi badan (cm)', layer=2, decimal=True),
        _vital('ttv_skala_nyeri', 0, 10, 'Skala nyeri (NRS 0-10)', layer=2),
        *(StepField(nama, 'text', label=label, max_length=500, layer=2,
                    show_min=_sb.NRS_BUKA_PQRST, show_source='ttv_skala_nyeri')
          for nama, label in (
              ('nyeri_p', 'P: pencetus / pereda nyeri'), ('nyeri_q', 'Q: kualitas nyeri'),
              ('nyeri_r', 'R: lokasi & penjalaran nyeri'), ('nyeri_s', 'S: skala & durasi nyeri'),
              ('nyeri_t', 'T: waktu timbul nyeri'),
              ('nyeri_evaluasi_ulang', 'Rencana evaluasi ulang nyeri'))),
        _catatan(),
    )),
    5: StepSpec(5, 'Asesmen Biopsikososial & Skrining', (
        StepField('risiko_jatuh_bedah', 'select', label='Skrining risiko jatuh',
                  choices=_sb.CHOICES['risiko_jatuh_bedah']),
        StepField('status_fungsional_bedah', 'select', label='Status fungsional / kemandirian',
                  choices=_sb.CHOICES['status_fungsional_bedah']),
        StepField('skrining_gizi_bedah', 'select', label='Skrining gizi awal (MST)',
                  choices=_sb.CHOICES['skrining_gizi_bedah']),
        # Tidak wajib; diringkas di Langkah 9 sebagai hambatan edukasi (KE 2).
        StepField('bahasa_edukasi', 'select', label='Bahasa sehari-hari pasien',
                  choices=_sb.CHOICES['bahasa_edukasi']),
        StepField('pendengaran_edukasi', 'select', label='Pendengaran',
                  choices=_sb.CHOICES['pendengaran_edukasi']),
        StepField('penglihatan_edukasi', 'select', label='Penglihatan',
                  choices=_sb.CHOICES['penglihatan_edukasi']),
        StepField('kondisi_psikologis_bedah', 'select', label='Kondisi psikologis / kecemasan pra-tindakan',
                  choices=_sb.CHOICES['kondisi_psikologis_bedah'], layer=2),
        StepField('dukungan_sosial_bedah', 'select', label='Dukungan sosial & keluarga',
                  choices=_sb.CHOICES['dukungan_sosial_bedah'], layer=2),
        StepField('kebutuhan_spiritual_bedah', 'select', label='Kebutuhan spiritual / nilai budaya khusus',
                  choices=_sb.CHOICES['kebutuhan_spiritual_bedah'], layer=2),
        StepField('keterangan_spiritual', 'text', label='Keterangan pendampingan rohani / budaya',
                  max_length=500, layer=2),
        _catatan(),
    )),
    6: StepSpec(6, 'Pemeriksaan Fisik Bedah & Status Lokalis', (
        StepField('keadaan_umum_bedah', 'select', label='Keadaan umum & kesadaran',
                  choices=_sb.CHOICES['keadaan_umum_bedah']),
        StepField('gcs_total', 'number', label='Skor GCS', minimum=3, maximum=15),
        StepField('generalis_bedah', 'select', label='Pemeriksaan generalis ringkas',
                  choices=_sb.CHOICES['generalis_bedah']),
        StepField('generalis_catatan', 'text', label='Catatan temuan klinis generalis', max_length=1000),
        StepField('lokalis_look', 'select', label='Status lokalis: inspeksi (Look)',
                  choices=_sb.CHOICES['lokalis_look']),
        _cm('lesi_panjang_cm', 'Panjang lesi (cm)'),
        _cm('lesi_lebar_cm', 'Lebar lesi (cm)'),
        _cm('lesi_kedalaman_cm', 'Kedalaman lesi (cm)'),
        StepField('lokalis_feel_move', 'select', label='Status lokalis: palpasi (Feel) & gerak (Move)',
                  choices=_sb.CHOICES['lokalis_feel_move']),
        StepField('penanda_anatomi', 'markers', label='Diagram anatomi & site marking awal',
                  anatomy_profile='BEDAH'),
        StepField('klasifikasi_luka', 'select', label='Klasifikasi luka / penyembuhan pasca-operasi',
                  choices=_sb.CHOICES['klasifikasi_luka'], layer=2),
        StepField('luka_bakar_tbsa', 'number', label='Luka bakar: % TBSA', minimum=0, maximum=100,
                  layer=2, decimal=True),
        StepField('pemeriksaan_khusus', 'select', label='Pemeriksaan khusus (rectal touche / hernia / KGB)',
                  choices=_sb.CHOICES['pemeriksaan_khusus'], layer=2),
        StepField('pemeriksaan_khusus_detail', 'text', label='Detail pemeriksaan khusus',
                  max_length=1000, layer=2),
        StepField('perfusi_bedah', 'select', label='Perfusi & pulsasi perifer',
                  choices=_sb.CHOICES['perfusi_bedah'], layer=2),
        _catatan(),
    )),
    7: StepSpec(7, 'Pemeriksaan Penunjang', (
        StepField('status_radiologi_bedah', 'select', label='Status pemeriksaan radiologi',
                  choices=_sb.CHOICES['status_radiologi_bedah'], layer=2),
        StepField('interpretasi_radiologi_bedah', 'select', label='Interpretasi klinis radiologi',
                  choices=_sb.CHOICES['interpretasi_radiologi_bedah'], layer=2),
        StepField('status_pa_bedah', 'select', label='Status pemeriksaan patologi anatomi',
                  choices=_sb.CHOICES['status_pa_bedah'], layer=2),
        StepField('interpretasi_pa_bedah', 'select', label='Interpretasi klinis patologi anatomi',
                  choices=_sb.CHOICES['interpretasi_pa_bedah'], layer=2),
        StepField('nomor_sediaan_pa', 'text', label='Nomor sediaan PA', max_length=60, layer=2),
        StepField('lokasi_pengambilan_pa', 'text', label='Lokasi pengambilan jaringan',
                  max_length=200, layer=2),
        StepField('penunjang_catatan', 'text', label='Catatan penunjang'),
    )),
    8: StepSpec(8, 'Penetapan Diagnosis Medis, Asuhan Keperawatan & Multiprofesi', (
        StepField('input_mode', 'select', label='Metode input', choices=INPUT_MODE_CHOICES),
        StepField('diagnosis_utama_bedah', 'select', label='Diagnosis kerja utama',
                  choices=_sb.CHOICES['diagnosis_utama_bedah'], roles=frozenset({'DPJP'})),
        StepField('diagnosa_utama', 'text', label='Diagnosis utama', roles=frozenset({'DPJP'})),
        StepField('lateralitas_diagnosis', 'select', label='Sisi anatomi (laterality)',
                  choices=_sb.CHOICES['lateralitas_diagnosis'], roles=frozenset({'DPJP'})),
        StepField('status_kepastian_diagnosis', 'select', label='Status kepastian',
                  choices=_sb.CHOICES['status_kepastian_diagnosis'], roles=frozenset({'DPJP'})),
        StepField('klasifikasi_urgensi_bedah', 'select', label='Klasifikasi kasus dan urgensi bedah',
                  choices=_sb.CHOICES['klasifikasi_urgensi_bedah'], layer=3,
                  roles=frozenset({'DPJP'})),
        StepField('indikasi_klasifikasi', 'text', label='Catatan indikasi / dasar klasifikasi',
                  max_length=2000, layer=3, roles=frozenset({'DPJP'})),
    )),
    9: StepSpec(9, 'Rencana dan Pelaksanaan Asuhan: CPPT Multiprofesi, Tindakan Poli & Billing', (
        StepField('input_mode', 'select', label='Metode input', choices=INPUT_MODE_CHOICES),
        StepField('cppt_ringkas', 'text', label='Ringkasan asuhan'),
        StepField('rencana_tindak_lanjut_bedah', 'select', label='Rencana tindak lanjut utama',
                  choices=_sb.CHOICES['rencana_tindak_lanjut_bedah'], roles=frozenset({'DPJP'})),
        StepField('rencana_terapi', 'text', label='Rencana terapi', roles=frozenset({'DPJP'})),
        StepField('terapi_status_bedah', 'select', label='Status terapi farmakologis / e-resep',
                  choices=_sb.CHOICES['terapi_status_bedah'], roles=frozenset({'DPJP'})),
        StepField('instruksi_penghentian_obat', 'text',
                  label='Instruksi penghentian / penyesuaian obat pra-operasi',
                  max_length=1000, roles=frozenset({'DPJP'})),
        StepField('edukasi_topik_bedah', 'multiselect', label='Topik edukasi pasien & keluarga',
                  choices=_sb.CHOICES['edukasi_topik_bedah'], roles=frozenset({'DPJP'})),
        StepField('edukasi_metode_bedah', 'multiselect', label='Metode & media edukasi',
                  choices=_sb.CHOICES['edukasi_metode_bedah'], roles=frozenset({'DPJP'})),
        StepField('edukasi_teachback_bedah', 'select', label='Evaluasi pemahaman (teach-back)',
                  choices=_sb.CHOICES['edukasi_teachback_bedah'], roles=frozenset({'DPJP'})),
        StepField('edukasi_penerima', 'text', label='Nama pasien/keluarga penerima edukasi',
                  max_length=150, roles=frozenset({'DPJP'})),
        StepField('edukasi_hubungan', 'text', label='Hubungan dengan pasien',
                  max_length=100, roles=frozenset({'DPJP'})),
        StepField('jadwal_kontrol_bedah', 'select', label='Jadwal kontrol berikutnya',
                  choices=_sb.CHOICES['jadwal_kontrol_bedah'], roles=frozenset({'DPJP'})),
        StepField('tanggal_kontrol_manual', 'date', label='Tanggal kontrol (manual)',
                  roles=frozenset({'DPJP'})),
        # Empat isian di bawah hanya data lama: jalur simpan tidak menerima nilai baru
        # (``asuhan_bedah.ISIAN_ASUHAN_LAMA``). Tetap dideklarasikan supaya kiriman dari
        # halaman yang belum dimuat ulang diabaikan, bukan ditolak.
        StepField('asuhan_keperawatan', 'group', label='Asuhan keperawatan (SDKI-SLKI-SIKI)',
                  roles=frozenset({'PERAWAT', 'DPJP'}), layer=2, children=(
                      StepField('sdki_kode', 'text', label='Diagnosis keperawatan (SDKI)',
                                max_length=20),
                      StepField('slki_kode', 'text', label='Luaran (SLKI)', max_length=20),
                      StepField('siki_kode', 'text', label='Intervensi (SIKI)', max_length=20),
                  )),
        StepField('asuhan_gizi', 'group', label='Asuhan gizi (IDNT)',
                  roles=frozenset({'GIZI', 'DPJP'}), layer=2, children=(
                      StepField('idnt_kode', 'text', label='Diagnosis gizi (IDNT)', max_length=300),
                      StepField('idnt_etiologi', 'text', label='Etiologi (E)', max_length=500),
                      StepField('idnt_tanda_gejala', 'text', label='Tanda dan gejala (S)',
                                max_length=500),
                      StepField('idnt_pes', 'text', label='Pernyataan PES (dihitung sistem)',
                                max_length=1500),
                  )),
        StepField('asuhan_farmasi', 'group', label='Asuhan farmasi (DRP PCNE)',
                  roles=frozenset({'FARMASI', 'DPJP'}), layer=2, children=(
                      StepField('drp_masalah', 'text', label='Masalah DRP', max_length=300),
                      StepField('drp_penyebab', 'text', label='Penyebab DRP', max_length=300),
                      StepField('drp_catatan', 'text', label='Catatan farmasi', max_length=1000),
                  )),
        StepField('sumber_isian', 'group', label='Sumber isian asuhan',
                  roles=frozenset({'PERAWAT', 'GIZI', 'FARMASI', 'DPJP'}), layer=2, children=tuple(
                      StepField(nama, 'select', label=f'Sumber {nama}',
                                choices=('MANUAL', 'MASTER', 'AI'))
                      for nama in ('sdki_kode', 'slki_kode', 'siki_kode', 'idnt_kode',
                                   'drp_masalah', 'drp_penyebab'))),
    )),
    10: StepSpec(10, 'Evaluasi Akhir Kunjungan, Disposisi & Mutu STARKES', (
        StepField('kondisi_akhir_bedah', 'select', label='Kondisi akhir kunjungan',
                  choices=_sb.CHOICES['kondisi_akhir_bedah']),
        StepField('respons_tindakan_bedah', 'select', label='Respons tindakan / evaluasi akhir',
                  choices=_sb.CHOICES['respons_tindakan_bedah']),
        StepField('evaluasi_respon_terapi', 'text', label='Catatan respons terapi'),
        # TTV akhir: ketiga parameter tambahan (RR, suhu, SpO2) wajib untuk Bedah saat final;
        # nilai di luar ambang hanya menghasilkan peringatan, tidak memblokir penyimpanan.
        _vital('ttv_pulang_sistole', 0, 350, 'Tekanan darah sistolik akhir (mmHg)'),
        _vital('ttv_pulang_diastole', 0, 250, 'Tekanan darah diastolik akhir (mmHg)'),
        _vital('ttv_pulang_nadi', 0, 350, 'Nadi akhir (bpm)'),
        _vital('ttv_pulang_rr', 0, 150, 'Laju napas / RR akhir (x/menit)'),
        _vital('ttv_pulang_suhu', 20, 45, 'Suhu akhir (°C)', decimal=True),
        _vital('ttv_pulang_spo2', 0, 100, 'Saturasi oksigen / SpO2 akhir (%)'),
        StepField('stabil_disposisi_bedah', 'select',
                  label='Keluhan akut teratasi / pasien stabil untuk disposisi yang dipilih',
                  choices=_sb.CHOICES['stabil_disposisi_bedah']),
        StepField('disposisi_bedah', 'select', label='Disposisi pasien',
                  choices=_sb.CHOICES['disposisi_bedah'], roles=frozenset({'DPJP'})),
        StepField('disposisi_poli', 'select', label='Poliklinik tujuan (rujuk antar-poli)',
                  choices=POLI_TUJUAN_BEDAH_CHOICES, roles=frozenset({'DPJP'})),
        StepField('disposisi_alasan', 'text', label='Alasan konsultasi / rujukan', max_length=2000,
                  roles=frozenset({'DPJP'})),
        StepField('disposisi_rs_tujuan', 'text', label='RS tujuan (rujuk keluar)', max_length=200,
                  roles=frozenset({'DPJP'})),
        StepField('disposisi_stabilisasi', 'text', label='Kondisi stabilisasi sebelum rujuk',
                  max_length=2000, roles=frozenset({'DPJP'})),
        StepField('insiden_mutu_bedah', 'select',
                  label='Catatan insiden keselamatan / risiko mutu unit',
                  choices=_sb.CHOICES['insiden_mutu_bedah'], layer=2),
        StepField('insiden_kronologi_bedah', 'text', label='Kronologi insiden', max_length=2000,
                  layer=2),
        StepField('insiden_tindak_lanjut_bedah', 'text', label='Tindak lanjut awal',
                  max_length=2000, layer=2),
    )),
}

STEP_SCHEMAS = {
    'IGD': IGD_STEPS,
    'RAJAL_JANTUNG': RAJAL_JANTUNG_STEPS,
    _sb.RAJAL_BEDAH_SERVICE_LINE: RAJAL_BEDAH_STEPS,
}

RAJAL_JANTUNG_STEP_NUMBERS = tuple(sorted(RAJAL_JANTUNG_STEPS))
