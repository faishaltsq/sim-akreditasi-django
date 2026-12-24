"""Teks tetap layar Tahap 1 dan 5: keterangan kelompok data, rubrik USG, dan label isian manual."""

#: Rincian tiap kelompok data, disalin dari berkas kutipan (baris 79-83), bagian setelah titik dua.
KETERANGAN_KELOMPOK = {
    'profil_produktivitas': (
        'kapasitas & utilisasi tempat tidur (TT, BOR, AvLOS, TOI, BTO, volume kunjungan), karakteristik pasien (10 diagnosis terbanyak, tingkat ketergantungan minimal/parsial/total care, pasien risiko tinggi, alur masuk/keluar), serta beban kerja & shift (jumlah pasien per shift pagi/siang/malam, rasio perawat–pasien, jam perawatan langsung/tidak langsung).'),
    'mutu_keselamatan': (
        'indikator mutu (INM, IMP-RS, IMP-Unit), rekap IKP (KPCS, KNC, KTC, KTD, Sentinel), dan kepatuhan standar asuhan (kelengkapan asesmen awal/re-asesmen, kepatuhan CP/SAK/SPO, kelengkapan rekam medis/CPPT).'),
    'sdm': (
        'komposisi & kualifikasi (jumlah staf, jenjang klinis PK I–V, status kepegawaian, rasio kebutuhan vs ketersediaan), kompetensi & pelatihan (BHD, PPI, K3RS, patient safety, keperawatan klinis, hasil kredensial/kewenangan klinis & penilaian kinerja), serta kesejahteraan & iklim kerja (absensi/sakit/cuti, lembur, rotasi/mutasi/turnover, survei budaya keselamatan/kepuasan kerja).'),
    'sarpras_logistik': (
        'kondisi alat medis & keperawatan (jumlah, kelayakan fungsi/kalibrasi, pemeliharaan preventif, kendala kerusakan), logistik & BMHP (BHP/BMHP, APD, linen, pengelolaan obat high-alert & LASA), serta fasilitas & keselamatan lingkungan (ruang rawat/tindakan/isolasi, nurse call, sanitasi, pengelolaan B3, utilitas, dan temuan risiko K3/MFK).'),
    'risiko_umpan_balik': (
        'Risk Register bangsal (risiko klinis, operasional, infeksi, fasilitas, alur kerja beserta skor dampak × probabilitas), indeks kepuasan & rekap keluhan/pengaduan pasien/keluarga, tingkat kegagalan edukasi, serta catatan evaluasi program & RTM sebelumnya.'),
}

#: Rubrik USG (spec P15): (nilai, urgency, seriousness, growth).
RUBRIK_USG = (
    (1, 'Dapat ditunda lebih dari 12 bulan', 'Dampak sangat kecil', 'Tidak berkembang'),
    (2, 'Perlu ditangani dalam 6–12 bulan', 'Kecil, administratif', 'Lambat'),
    (3, 'Dalam 3–6 bulan', 'Sedang, mutu layanan menurun', 'Sedang'),
    (4, 'Dalam 1–3 bulan', 'Besar: potensi cedera, keluhan, atau kerugian', 'Cepat'),
    (5, 'Segera (< 1 bulan)', 'Sangat besar: sentinel, kematian, atau temuan akreditasi', 'Sangat cepat, berulang, dan meluas'),
)

LABEL_MANUAL = {
    'ketergantungan_pasien': 'Tingkat ketergantungan pasien (minimal/parsial/total care)',
    'pasien_per_shift': 'Jumlah pasien per shift (pagi/siang/malam)',
    'rasio_perawat_pasien': 'Rasio perawat-pasien dan jam perawatan langsung/tidak langsung',
    'kondisi_alat': 'Kondisi alat medis dan keperawatan',
    'bmhp_apd_linen': 'Logistik: BMHP, APD, dan linen',
    'fasilitas_mfk': 'Fasilitas dan keselamatan lingkungan (MFK/K3)',
    'budaya_keselamatan': 'Survei budaya keselamatan dan kepuasan kerja',
    'keluhan': 'Keluhan dan pengaduan pasien/keluarga',
    'catatan_rtm_sebelumnya': 'Catatan evaluasi program dan RTM sebelumnya',
    'pasien_risiko_tinggi': 'Pasien risiko tinggi',
    'alur_masuk_keluar': 'Alur masuk dan keluar pasien',
    'kepatuhan_asuhan': 'Kepatuhan asesmen, CP/SAK/SPO, dan kelengkapan CPPT',
    'kompetensi_pelatihan': 'Kompetensi, pelatihan, dan kredensial',
    'absensi_turnover': 'Absensi, lembur, rotasi, dan turnover',
    'obat_high_alert_lasa': 'Pengelolaan obat high-alert dan LASA',
    'indeks_kepuasan': 'Indeks kepuasan pasien/keluarga',
    'kegagalan_edukasi': 'Tingkat kegagalan edukasi',
}
