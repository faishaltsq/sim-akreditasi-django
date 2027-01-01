"""Pilihan klinis Poli Spesialis Bedah (dokumen v2.3), sumber tunggal.

Daun modul ini tidak mengimpor apa pun dari ``workflow_schemas`` supaya skema
dapat memakainya tanpa impor melingkar. Teks butir dikunci oleh
``tests_bedah_schema``: mengubah satu huruf wajib lewat perubahan tes itu.
"""

RAJAL_BEDAH_SERVICE_LINE = 'RAJAL_BEDAH'
RAJAL_BEDAH_SCHEMA_KEY = 'RAJAL_BEDAH_V1'

#: Keputusan alur awal yang memindahkan kunjungan ke IGD (Langkah 2).
RUJUK_CITO = 'RUJUK_IGD_CITO'

#: Red flag berat yang menyalakan banner merah dan pintasan transfer IGD.
RED_FLAG_BERAT = ('PERITONITIS', 'PERDARAHAN_AKTIF', 'HERNIA_INKARSERATA',
                  'ABSES_SEPSIS', 'ISKEMIA_FRAKTUR_TERBUKA')

#: Zat yang wajib disebut bersama reaksinya bila alergi dipilih.
KODE_ALERGI_WAJIB_ZAT = ('OBAT', 'PLESTER_ANTISEPTIK', 'KONTRAS')

#: Kehamilan yang memicu peringatan pembatasan radiologi dan anestesi/antibiotik.
KEHAMILAN_BATAS_RADIOLOGI = ('HAMIL', 'MENYUSUI')

#: Obat yang diberi penanda khusus pada Langkah 3 (antikoagulan/antiplatelet/steroid).
OBAT_PENGENCER_BERPENANDA = ('ASPIRIN', 'CLOPIDOGREL', 'WARFARIN', 'RIVAROXABAN', 'KORTIKOSTEROID')

#: Status yang mengizinkan interpretasi: hasil harus sudah terbaca.
STATUS_HASIL_TERBACA = 'SELESAI_TERBACA'
STATUS_BELUM_DIORDER = 'BELUM_DIORDER'

#: Skala nyeri NRS yang membuka asesmen PQRST (Langkah 4 Lapis 2).
NRS_BUKA_PQRST = 4

_DAFTAR = {
    'jenis_kunjungan_klinis_bedah': [
        ('BARU', 'Kunjungan Baru'), ('KONTROL_RUTIN', 'Kontrol Rutin'),
        ('KONTROL_PASCA_OPERASI', 'Kontrol Pasca-Operasi (Post-Op / Rawat Luka)'),
        ('KONSUL_PRA_OPERASI', 'Konsultasi Pra-Operasi'),
        ('KONSUL_ANTAR_POLI', 'Konsultasi Antar-Poli'),
    ],
    'penjamin_bedah': [
        ('BPJS', 'BPJS Kesehatan / JKN'), ('ASURANSI', 'Asuransi Swasta'),
        ('UMUM', 'Umum / Tunai'), ('PERUSAHAAN', 'Perusahaan / Kerja Sama'),
        ('JASA_RAHARJA', 'Jasa Raharja / Kecelakaan Kerja (BPJS TK)'),
    ],
    'asal_rujukan_bedah': [
        ('FKTP', 'FKTP / Puskesmas'), ('IGD', 'IGD'),
        ('RANAP_PASCA_OPERASI', 'Rawat Inap / Pasca-Operasi'),
        ('ANTAR_POLI', 'Antar-Poli'), ('RS_LAIN', 'Rujukan RS Lain'),
        ('SENDIRI', 'Datang Sendiri'),
    ],
    'status_rujukan_bedah': [
        ('AKTIF_TERVERIFIKASI', 'Aktif & Terverifikasi (terhubung VClaim BPJS)'),
        ('SURAT_KONTROL_PASCA_RANAP', 'Surat Kontrol Pasca-Rawat Inap'),
        ('PERLU_VERIFIKASI', 'Perlu Verifikasi Petugas'),
        ('TIDAK_BERLAKU', 'Tidak Berlaku (Umum/Tunai)'),
    ],
    'red_flag_bedah': [
        ('PERITONITIS', 'Nyeri Abdomen Akut / Tanda Peritonitis (Defans Muskular)'),
        ('PERDARAHAN_AKTIF', 'Perdarahan Aktif / Luka Terbuka Luas'),
        ('HERNIA_INKARSERATA', 'Hernia Inkarserata / Strangulata'),
        ('ABSES_SEPSIS', 'Abses Luas / Selulitis dengan Tanda Sepsis'),
        ('ISKEMIA_FRAKTUR_TERBUKA', 'Iskemia Tungkai Akut (6P) / Fraktur Terbuka'),
    ],
    'alur_awal_bedah': [
        ('LANJUT_POLI', 'Lanjut Pemeriksaan Poli Bedah'),
        ('RUJUK_IGD_CITO', 'Rujuk Segera ke IGD (Cito)'),
    ],
    'onset_gejala_bedah': [
        ('LT_6J', '< 6 Jam (Akut)'), ('6J_24J', '6 – 24 Jam'),
        ('24J_7H', '> 24 Jam – 7 Hari'), ('7H_1B', '> 7 Hari – 1 Bulan'),
        ('GT_1B_KRONIS', '> 1 Bulan / Kronis'),
    ],
    'mekanisme_keluhan': [
        ('SPONTAN', 'Spontan / Tanpa Trauma'), ('TRAUMA_TUMPUL', 'Trauma Tumpul / Jatuh'),
        ('TRAUMA_TAJAM', 'Trauma Tajam / Luka Sayat'), ('LUKA_BAKAR', 'Luka Bakar'),
        ('KOMPLIKASI_PASCA_TINDAKAN', 'Komplikasi Pasca-Tindakan Sebelumnya'),
    ],
    'keluhan_utama_bedah': [
        ('BENJOLAN_MASSA', 'Benjolan / Massa (Tumor)'), ('NYERI_PERUT', 'Nyeri Perut (Abdomen)'),
        ('KONTROL_LUKA', 'Kontrol Luka Pasca-Operasi / Angkat Jahitan'),
        ('LUKA_ULKUS', 'Luka Akut / Luka Kronis / Ulkus'),
        ('ANOREKTAL', 'Keluhan Anorektal (Hemoroid / Fistula / Fisura)'),
        ('SALURAN_KEMIH_PROSTAT', 'Gangguan Saluran Kemih / Prostat'),
        ('EVALUASI_PENUNJANG', 'Evaluasi Hasil Penunjang / Rencana Operasi'),
    ],
    'karakteristik_lesi': [
        ('TIDAK_ADA', 'Tidak Ada Benjolan/Luka'),
        ('REPONIBEL', 'Benjolan Dapat Keluar-Masuk (Reponibel)'),
        ('MENETAP_NYERI', 'Benjolan Menetap & Nyeri'),
        ('MEMBESAR_CEPAT', 'Benjolan Membesar Cepat'),
        ('LUKA_BERSIH_KERING', 'Luka Bersih / Kering'),
        ('LUKA_PUS_NEKROTIK', 'Luka Bernanah (Pus) / Nekrotik'),
    ],
    'gejala_penyerta_bedah': [
        ('TIDAK_ADA', 'Tidak Ada'), ('MUAL_MUNTAH', 'Mual / Muntah'),
        ('OBSTIPASI', 'Tidak Bisa BAB / Flatus (Obstipasi)'),
        ('BAB_BERDARAH', 'BAB Berdarah (Hematochezia / Melena)'),
        ('DEMAM', 'Demam / Menggigil'),
        ('BB_TURUN', 'Penurunan Berat Badan Signifikan'),
    ],
    'riwayat_operasi': [
        ('TIDAK_PERNAH', 'Tidak Pernah Operasi'),
        ('OPERASI_ABDOMEN', 'Riwayat Operasi Abdomen / Laparotomi / Laparoskopi'),
        ('HERNIORAFI', 'Riwayat Herniorafi'),
        ('EKSISI_BIOPSI', 'Riwayat Eksisi Tumor / Biopsi'),
        ('DM', 'Diabetes Melitus'), ('HIPERTENSI', 'Hipertensi'),
        ('JANTUNG_PARU', 'Penyakit Jantung / Paru'),
        ('GANGGUAN_PEMBEKUAN', 'Gangguan Pembekuan Darah'),
    ],
    'status_merokok_bedah': [
        ('TIDAK_PERNAH', 'Tidak Pernah Merokok'), ('MANTAN', 'Mantan Perokok'),
        ('AKTIF', 'Perokok Aktif'),
    ],
    'kehamilan_bedah': [
        ('TIDAK_BERLAKU', 'Tidak Berlaku'),
        ('TIDAK_HAMIL_TIDAK_MENYUSUI', 'Tidak Hamil / Tidak Menyusui'),
        ('HAMIL', 'Hamil (Trimester I/II/III)'), ('MENYUSUI', 'Menyusui'),
    ],
    'antikoagulan_status': [
        ('ADA_PATUH', 'Ada & Patuh'), ('ADA_TIDAK_PATUH', 'Ada & Tidak Patuh'),
        ('TIDAK_ADA', 'Tidak Ada'), ('TIDAK_TAHU', 'Tidak Tahu'),
    ],
    'obat_pengencer': [
        ('ASPIRIN', 'Aspirin'), ('CLOPIDOGREL', 'Clopidogrel'), ('WARFARIN', 'Warfarin'),
        ('RIVAROXABAN', 'Rivaroxaban'), ('KORTIKOSTEROID', 'Kortikosteroid'),
    ],
    'alergi_status_bedah': [
        ('TIDAK_ADA', 'Tidak Ada Alergi'),
        ('OBAT', 'Alergi Obat (Antibiotik / Analgetik / Anestesi Lokal)'),
        ('PLESTER_ANTISEPTIK', 'Alergi Plester / Antiseptik (Povidone-Iodine)'),
        ('KONTRAS', 'Alergi Zat Kontras'),
    ],
    'kategori_imt': [
        ('UNDERWEIGHT', 'Underweight (< 18,5)'), ('NORMAL', 'Normal (18,5 – 22,9)'),
        ('OVERWEIGHT', 'Overweight / Berisiko (23,0 – 24,9)'),
        ('OBESITAS_I', 'Obesitas I (25,0 – 29,9)'), ('OBESITAS_II', 'Obesitas II (≥ 30,0)'),
    ],
    'skala_nyeri_kategori': [
        ('TIDAK_NYERI', '0 (Tidak Nyeri)'), ('RINGAN', '1–3 (Nyeri Ringan)'),
        ('SEDANG', '4–6 (Nyeri Sedang)'), ('BERAT', '7–10 (Nyeri Berat)'),
    ],
    'risiko_jatuh_bedah': [
        ('RENDAH', 'Tidak Berisiko (Rendah)'), ('SEDANG', 'Risiko Sedang'),
        ('TINGGI', 'Risiko Tinggi'),
    ],
    'status_fungsional_bedah': [
        ('MANDIRI', 'Mandiri'), ('KETERGANTUNGAN_RINGAN', 'Ketergantungan Ringan'),
        ('KETERGANTUNGAN_SEDANG_BERAT', 'Ketergantungan Sedang/Berat'),
    ],
    'skrining_gizi_bedah': [
        ('TIDAK_BERISIKO', 'Tidak Berisiko Malnutrisi'),
        ('BERISIKO', 'Berisiko Malnutrisi'),
    ],
    'kondisi_psikologis_bedah': [
        ('TENANG', 'Tenang / Kooperatif'),
        ('CEMAS_RINGAN_SEDANG', 'Cemas Ringan–Sedang (Terkait Rencana Operasi/Tindakan)'),
        ('CEMAS_BERAT_MENOLAK', 'Cemas Berat / Menolak Tindakan'),
        ('DEPRESI', 'Depresi / Menarik Diri'),
    ],
    'dukungan_sosial_bedah': [
        ('BAIK', 'Dukungan Keluarga Baik (Ada Penanggung Jawab Tindakan)'),
        ('TERBATAS', 'Dukungan Terbatas'),
        ('TANPA_PENDAMPING', 'Tinggal Sendiri / Tanpa Pendamping'),
    ],
    'kebutuhan_spiritual_bedah': [
        ('TIDAK_ADA', 'Tidak Ada Kebutuhan Khusus'), ('ADA', 'Ada Kebutuhan Khusus'),
    ],
    # Hambatan edukasi dari pengkajian awal (Langkah 5), diringkas di Langkah 9.
    'bahasa_edukasi': [
        ('INDONESIA', 'Bahasa Indonesia'), ('DAERAH', 'Bahasa daerah'),
        ('ISYARAT', 'Bahasa isyarat'), ('ASING', 'Bahasa asing'),
    ],
    'pendengaran_edukasi': [
        ('BAIK', 'Baik'), ('TERGANGGU_ALAT_BANTU', 'Terganggu, memakai alat bantu'),
        ('TERGANGGU', 'Terganggu'),
    ],
    'penglihatan_edukasi': [
        ('BAIK', 'Baik'), ('TERGANGGU_ALAT_BANTU', 'Terganggu, memakai alat bantu'),
        ('TERGANGGU', 'Terganggu'),
    ],
    'keadaan_umum_bedah': [
        ('CM_BAIK', 'Compos Mentis: Tampak Baik'),
        ('CM_SAKIT_RINGAN', 'Compos Mentis: Tampak Sakit Ringan'),
        ('SAKIT_SEDANG', 'Tampak Sakit Sedang'), ('SAKIT_BERAT', 'Tampak Sakit Berat'),
    ],
    'generalis_bedah': [
        ('NORMAL', 'Dalam Batas Normal'), ('ANEMIS_IKTERIK', 'Anemis / Ikterik'),
        ('DISTENSI_BU', 'Distensi Abdomen / Bising Usus Meningkat/Menurun'),
        ('NYERI_TEKAN_DEFANS', 'Nyeri Tekan / Defans Muskular'),
    ],
    'lokalis_look': [
        ('TIDAK_ADA', 'Tidak Ada Kelainan Lokalis'), ('MASSA', 'Tampak Massa / Benjolan'),
        ('LUKA_TERBUKA_ULKUS', 'Tampak Luka Terbuka / Ulkus'),
        ('LUKA_POST_OP_BAIK', 'Luka Pasca-Operasi Baik (Kering, Tepi Rapat)'),
        ('RADANG_AKUT', 'Tanda Radang Akut (Hiperemis, Edema, Pus)'),
    ],
    'lokalis_feel_move': [
        ('TIDAK_NYERI_TEKAN', 'Tidak Ada Nyeri Tekan'), ('NYERI_TEKAN_LOKAL', 'Nyeri Tekan Lokal'),
        ('MASSA_LUNAK_KISTIK', 'Massa Konsistensi Lunak / Kistik'),
        ('MASSA_PADAT_TERFIKSIR', 'Massa Konsistensi Padat / Keras, Terfiksir'),
        ('FLUKTUASI', 'Fluktuasi (+) (Abses)'), ('KREPITASI_NYERI_GERAK', 'Krepitasi / Nyeri Gerak'),
    ],
    'klasifikasi_luka': [
        ('TIDAK_ADA', 'Tidak Ada Luka'), ('BERSIH', 'Luka Bersih (Clean)'),
        ('BERSIH_TERKONTAMINASI', 'Luka Bersih Terkontaminasi'),
        ('KOTOR_INFEKSI', 'Luka Terkontaminasi / Kotor (Infeksi)'),
        ('LUKA_BAKAR', 'Luka Bakar (Derajat I / II / III, input % TBSA)'),
    ],
    'pemeriksaan_khusus': [
        ('TIDAK_DILAKUKAN', 'Tidak Dilakukan'),
        ('NORMAL', 'Normal (Sfingter Kuat, Ampula Kolaps/Normal, Darah (-))'),
        ('MASSA_ANOREKTAL', 'Massa Anorektal / Hemoroid Interna-Eksterna'),
        ('KGB_REGIONAL', 'Pembesaran Kelenjar Getah Bening (KGB) Regional'),
    ],
    'perfusi_bedah': [
        ('BAIK', 'Akral Hangat, CRT < 2 detik, Pulsasi Arteri Teraba Kuat'),
        ('BURUK', 'Akral Dingin / CRT ≥ 3 detik / Pulsasi Melemah'),
    ],
    'status_radiologi_bedah': [
        ('BELUM_DIORDER', 'Belum Diorder'), ('DIORDER_MENUNGGU', 'Diorder / Menunggu'),
        ('SEDANG_DIPERIKSA', 'Sedang Diperiksa'), ('SELESAI_TERBACA', 'Selesai Terbaca'),
        ('DIBATALKAN', 'Dibatalkan'),
    ],
    'interpretasi_radiologi_bedah': [
        ('NORMAL', 'Normal / Tidak Ada Kelainan Bedah'),
        ('MASSA', 'Massa / Tumor Padat atau Kistik'),
        ('INFLAMASI_AKUT', 'Inflamasi Akut (Apendisitis / Kolesistitis / Abses)'),
        ('ILEUS_PNEUMOPERITONEUM', 'Ileus Obstruktif / Pneumoperitoneum'),
        ('FRAKTUR_MUSKULOSKELETAL', 'Fraktur / Kelainan Muskuloskeletal'),
        ('LAINNYA', 'Kelainan Lainnya'),
    ],
    'status_pa_bedah': [
        ('BELUM_DIORDER', 'Belum Diorder'), ('SAMPEL_DIKIRIM', 'Sampel Dikirim / Diproses'),
        ('SELESAI_TERBACA', 'Selesai Terbaca'), ('SAMPEL_TIDAK_LAYAK', 'Sampel Tidak Layak / Ulang'),
    ],
    'interpretasi_pa_bedah': [
        ('JINAK', 'Jinak (Benign)'), ('ATIPIK', 'Atipik / Mencurigakan (Suspicious)'),
        ('GANAS', 'Ganas (Malignant)'), ('INFLAMASI', 'Inflamasi Spesifik / Non-Spesifik'),
    ],
    'diagnosis_utama_bedah': [
        ('HERNIA', 'Hernia Inguinalis / Femoralis / Umbilikalis (K40–K42)'),
        ('APENDISITIS', 'Apendisitis Akut / Kronis (K35–K37)'),
        ('KOLELITIASIS', 'Kolelitiasis / Kolesistitis (K80–K81)'),
        ('ANOREKTAL', 'Hemoroid / Fistula Ani / Abses Perianal (K64 / K60 / K61)'),
        ('TUMOR_JINAK_KULIT', 'Tumor Jinak Kulit / Lipoma / Ateroma / Kista (D17 / L72)'),
        ('NEOPLASMA_MAMMAE', 'Tumor / Neoplasma Mammae (D24 / C50)'),
        ('ULKUS_DIABETIKUM', 'Ulkus Diabetikum / Infeksi Jaringan Lunak / Selulitis (E11.6 / L03)'),
        ('LAINNYA', 'Diagnosis Lainnya (Pencarian Kode & Deskripsi ICD-10)'),
    ],
    'lateralitas_diagnosis': [
        ('KANAN', 'Kanan (Dextra)'), ('KIRI', 'Kiri (Sinistra)'), ('BILATERAL', 'Bilateral'),
        ('TIDAK_BERLAKU', 'Tidak Berlaku'),
    ],
    'status_kepastian_diagnosis': [
        ('DIAGNOSIS_KERJA', 'Diagnosis Kerja'), ('DIAGNOSIS_BANDING', 'Diagnosis Banding'),
    ],
    'klasifikasi_urgensi_bedah': [
        ('KONSERVATIF', 'Konservatif / Non-Operatif'),
        ('BEDAH_MINOR', 'Tindakan Bedah Minor di Poliklinik'),
        ('OPERASI_ELEKTIF', 'Rencana Operasi Elektif (IBS)'),
        ('OPERASI_CITO', 'Operasi Urgensi / Cito (Rawat Inap Segera)'),
    ],
    'rencana_tindak_lanjut_bedah': [
        ('RAJAL_KONTROL_LUKA', 'Rawat Jalan / Kontrol Rawat Luka'),
        ('ELEKTIF_BOOKING_IBS', 'Penjadwalan Operasi Elektif (Booking IBS)'),
        ('OPERASI_CITO', 'Tindakan Operasi Cito / Segera (Transfer IGD / IBS)'),
        ('RAWAT_INAP_PREOP', 'Rawat Inap / Persiapan Pre-Op di Ruangan '
                             '(memicu otomatis Surat Perintah Rawat Inap / SPRI)'),
        ('KONSUL_INTERNAL', 'Konsul / Rujuk Internal (Antar-Poli / Spesialis Lain)'),
        ('RUJUK_EKSTERNAL', 'Rujuk Eksternal (RS Jejaring / Faskes Lebih Tinggi) '
                            '(memicu form Resume Rujukan & integrasi Sisrute/BPJS)'),
        ('SELESAI_SEMBUH', 'Selesai Perawatan / Sembuh (Tidak Perlu Kontrol)'),
    ],
    'terapi_status_bedah': [
        ('RESEP_RAJAL', 'Diberikan Resep Rawat Jalan'),
        ('TINDAKAN_POLI', 'Tindakan / Injeksi / Obat Habis Pakai di Poli'),
        ('PENGHENTIAN_OBAT_PRAOP', 'Instruksi Penghentian / Penyesuaian Obat Pra-Operasi '
                                   '(Misal: Stop Antikoagulan/Antiplatelet, Tunda OAD)'),
        ('TIDAK_ADA_TERAPI', 'Tidak Diberikan Terapi Farmakologis'),
    ],
    'edukasi_topik_bedah': [
        ('PERAWATAN_LUKA', 'Perawatan Luka di Rumah & Pencegahan Infeksi'),
        ('INFO_PROSEDUR', 'Informasi Prosedur Operasi, Risiko, Komplikasi & Alternatif Tindakan (PAB)'),
        ('PERSIAPAN_PRAOP', 'Persiapan Pra-Operasi (Puasa, Mandi Antiseptik / Chlorhexidine, '
                            'Penghentian Obat)'),
        ('OBAT_AMAN', 'Penggunaan Obat yang Aman & Efek Samping (PKPO)'),
        ('DIET_PEMULIHAN', 'Diet / Nutrisi Pemulihan Pasca-Tindakan'),
        ('TANDA_BAHAYA', 'Tanda Bahaya (Red Flags) Kapan Harus Segera ke IGD'),
    ],
    'edukasi_metode_bedah': [
        ('LISAN', 'Penjelasan Lisan'), ('DEMONSTRASI', 'Demonstrasi / Simulasi'),
        ('LEAFLET', 'Leaflet / Brosur'), ('VIDEO', 'Video Edukasi'),
    ],
    'edukasi_teachback_bedah': [
        ('MENJELASKAN_ULANG', 'Pasien/Keluarga Mampu Menjelaskan Ulang'),
        ('MENDEMONSTRASIKAN', 'Mampu Mendemonstrasikan'),
        ('PERLU_RE_EDUKASI', 'Perlu Re-Edukasi'),
    ],
    'jadwal_kontrol_bedah': [
        ('H3', '3 Hari (Evaluasi Luka / Kondisi Klinis)'),
        ('H7', '7 Hari (Angkat Jahitan / Evaluasi Terapi / Baca Hasil PA)'),
        ('H14', '14 Hari'),
        ('H30', '30 Hari (Kontrol Rutin / Penyakit Kronis)'),
        ('SESUAI_JADWAL_OPERASI', 'Sesuai Jadwal Operasi'),
        ('TANGGAL_MANUAL', 'Pilih Tanggal Manual (Calendar Picker)'),
    ],
    'kondisi_akhir_bedah': [
        ('STABIL_MEMBAIK', 'Stabil / Membaik'),
        ('TETAP_PEMANTAUAN', 'Tetap / Perlu Observasi Lanjutan'),
        ('MEMBURUK_IGD', 'Memburuk / Dirujuk ke IGD'),
    ],
    'respons_tindakan_bedah': [
        ('BAIK_SELESAI', 'Baik: Asuhan / Tindakan Poli Selesai Tanpa Komplikasi'),
        ('CUKUP_BAIK_DIJADWALKAN', 'Cukup Baik: Dijadwalkan Tindakan / Operasi / Penunjang'),
        ('PERLU_INTERVENSI', 'Perlu Intervensi Segera'),
    ],
    'stabil_disposisi_bedah': [
        ('YA', 'Ya: keluhan akut teratasi / pasien stabil untuk disposisi yang dipilih'),
        ('BELUM', 'Belum: keluhan akut belum teratasi / pasien belum stabil'),
    ],
    'disposisi_bedah': [
        ('PULANG', 'Pulang (Selesai)'),
        ('RAWAT_INAP', 'Rawat Inap / Admisi & Persiapan Operasi'),
        ('BOOKING_OPERASI', 'Booking Jadwal Operasi Elektif (Pulang Sementara)'),
        ('RUJUK_ANTAR_POLI', 'Rujuk Antar-Poli'),
        ('RUJUK_KELUAR', 'Rujuk Keluar RS'),
    ],
    'insiden_mutu_bedah': [
        ('TIDAK_ADA', 'Tidak Ada Insiden / Risiko Terkendali'),
        ('KNC', 'Kejadian Nyaris Cedera (KNC) Tercatat'),
        ('KTD_SENTINEL', 'Kejadian Tidak Diharapkan (KTD) / Sentinel'),
        ('PENUNDAAN_OPERASI', 'Penundaan Operasi / Tindakan Elektif Tercatat'),
    ],
}

#: Langkah 10: insiden selain ``TIDAK_ADA`` menuntut kronologi dan tindak lanjut awal.
INSIDEN_TIDAK_ADA = 'TIDAK_ADA'

#: Disposisi yang konsisten dengan rencana tindak lanjut Langkah 9 (bila rencana terisi).
DISPOSISI_PER_RENCANA = {
    'RAJAL_KONTROL_LUKA': frozenset({'PULANG'}),
    'SELESAI_SEMBUH': frozenset({'PULANG'}),
    'ELEKTIF_BOOKING_IBS': frozenset({'BOOKING_OPERASI'}),
    'OPERASI_CITO': frozenset({'RAWAT_INAP'}),
    'RAWAT_INAP_PREOP': frozenset({'RAWAT_INAP'}),
    'KONSUL_INTERNAL': frozenset({'RUJUK_ANTAR_POLI'}),
    'RUJUK_EKSTERNAL': frozenset({'RUJUK_KELUAR'}),
}
#: Disposisi yang sah menurut klasifikasi Langkah 8 bila rencana belum terisi.
_DISPOSISI_NON_OPERATIF = frozenset({'PULANG', 'RUJUK_ANTAR_POLI', 'RUJUK_KELUAR'})
DISPOSISI_PER_KLASIFIKASI = {
    None: _DISPOSISI_NON_OPERATIF,
    'KONSERVATIF': _DISPOSISI_NON_OPERATIF,
    'BEDAH_MINOR': _DISPOSISI_NON_OPERATIF,
    'OPERASI_ELEKTIF': frozenset({'BOOKING_OPERASI', 'RAWAT_INAP', 'RUJUK_ANTAR_POLI',
                                  'RUJUK_KELUAR'}),
    'OPERASI_CITO': frozenset({'RAWAT_INAP', 'RUJUK_KELUAR'}),
}
#: Kondisi memburuk membuka jalur eskalasi di luar rencana semula.
KONDISI_MEMBURUK = 'MEMBURUK_IGD'
DISPOSISI_ESKALASI = frozenset({'RAWAT_INAP', 'RUJUK_KELUAR'})

#: Status terapi yang menuntut instruksi tertulis (mis. stop antikoagulan sebelum operasi).
PENGHENTIAN_OBAT = 'PENGHENTIAN_OBAT_PRAOP'
#: Obat pengencer darah yang perlu instruksi pra-operasi (kortikosteroid bukan antikoagulan).
ANTIKOAGULAN_ANTIPLATELET = ('ASPIRIN', 'CLOPIDOGREL', 'WARFARIN', 'RIVAROXABAN')
#: Jarak hari per kode kontrol; opsi lain tidak memberi jarak (tanggal manual diisi dokter).
JADWAL_KONTROL_HARI = {'H3': 3, 'H7': 7, 'H14': 14, 'H30': 30}
KONTROL_TANGGAL_MANUAL = 'TANGGAL_MANUAL'
RENCANA_RAWAT_INAP = 'RAWAT_INAP_PREOP'
RENCANA_RUJUK_EKSTERNAL = 'RUJUK_EKSTERNAL'

#: Klasifikasi yang wajib punya catatan indikasi (keputusan operasi harus beralasan).
URGENSI_WAJIB_INDIKASI = ('OPERASI_ELEKTIF', 'OPERASI_CITO')

#: Satu baris per klasifikasi Langkah 8 (dokumen: fokus asuhan dan "Trigger Alur Lanjutan").
#: ``aktif`` menamai alur yang dibuka; Fase 4 dan 5 menyambungkan form IBS dan alur tindakan.
URGENSI_ALUR = {
    'KONSERVATIF': {
        'fokus': 'Pemantauan nyeri, infeksi, dan kepatuhan terapi.',
        'pemicu': ('Rencana terapi medikamentosa atau perawatan konservatif',
                   'Intervensi keperawatan (SIKI)', 'Edukasi', 'Jadwal kontrol'),
        'aktif': ('terapi_kontrol',),
        'rencana_default': 'RAJAL_KONTROL_LUKA',
    },
    'BEDAH_MINOR': {
        'fokus': 'Mini time-out, perawatan luka, dan edukasi rumah.',
        'pemicu': ('Alur tindakan poli', 'Penandaan lokasi bila perlu',
                   'Informed consent tindakan minor', 'Asuhan keperawatan peri-prosedural',
                   'Pemakaian BMHP dan tarif poli'),
        'aktif': ('alur_tindakan_poli',),
        'rencana_default': 'RAJAL_KONTROL_LUKA',
    },
    'OPERASI_ELEKTIF': {
        'fokus': 'Kesiapan puasa, edukasi pra-bedah, dan manajemen ansietas.',
        'pemicu': ('Modul penjadwalan operasi elektif', 'Persiapan pra-bedah dan anestesi',
                   'Rencana asuhan keperawatan pra-operasi',
                   'Rencana rawat atau masuk sesuai jadwal'),
        'aktif': ('form_ibs',),
        'rencana_default': 'ELEKTIF_BOOKING_IBS',
    },
    'OPERASI_CITO': {
        'fokus': 'Stabilisasi kondisi, serah terima cepat, dan persiapan darurat.',
        'pemicu': ('Penanda Prioritas Tinggi / Cito', 'Alur transfer atau rawat inap segera',
                   'Koordinasi IBS dan anestesi darurat',
                   'Serah terima asuhan keperawatan darurat',
                   'Pencatatan persetujuan tindakan sesuai kondisi urgensi'),
        'aktif': ('prioritas_cito', 'form_ibs'),
        'rencana_default': 'OPERASI_CITO',
    },
}

#: Rencana tindak lanjut yang membutuhkan klasifikasi operatif (Elektif atau Cito).
RENCANA_OPERATIF = ('ELEKTIF_BOOKING_IBS', 'OPERASI_CITO', 'RAWAT_INAP_PREOP')

_RENCANA_NON_OPERATIF = frozenset({'RAJAL_KONTROL_LUKA', 'KONSUL_INTERNAL', 'RUJUK_EKSTERNAL',
                                   'SELESAI_SEMBUH'})
#: Rencana yang boleh dipilih per klasifikasi ("dropdown tersinkronisasi dengan klasifikasi").
#: Tanpa klasifikasi hanya rencana non-operatif yang sah.
RENCANA_DIIZINKAN = {
    None: _RENCANA_NON_OPERATIF,
    'KONSERVATIF': _RENCANA_NON_OPERATIF,
    'BEDAH_MINOR': _RENCANA_NON_OPERATIF,
    'OPERASI_ELEKTIF': frozenset({'ELEKTIF_BOOKING_IBS', 'RAWAT_INAP_PREOP', 'RAJAL_KONTROL_LUKA',
                                  'KONSUL_INTERNAL', 'RUJUK_EKSTERNAL'}),
    'OPERASI_CITO': frozenset({'OPERASI_CITO', 'RAWAT_INAP_PREOP', 'RUJUK_EKSTERNAL'}),
}


def rencana_diizinkan(klasifikasi):
    """Himpunan kode rencana tindak lanjut yang sah untuk satu klasifikasi (``None`` = belum ada)."""
    return RENCANA_DIIZINKAN.get(klasifikasi or None, _RENCANA_NON_OPERATIF)

#: Pintasan diagnosis kerja Langkah 8: kunci pilihan -> awalan kode ICD-10 yang dicari di
#: master ICD-10 sistem. Kode tidak ditanam; awalan yang tidak ada di master dilewati dan
#: dilaporkan (G5). Pilihan LAINNYA tidak punya awalan: dicari bebas di master.
PINTASAN_DIAGNOSIS = {
    'HERNIA': ('K40', 'K41', 'K42'),
    'APENDISITIS': ('K35', 'K36', 'K37'),
    'KOLELITIASIS': ('K80', 'K81'),
    'ANOREKTAL': ('K64', 'K60', 'K61'),
    'TUMOR_JINAK_KULIT': ('D17', 'L72'),
    'NEOPLASMA_MAMMAE': ('D24', 'C50'),
    'ULKUS_DIABETIKUM': ('E11.6', 'L03'),
}

#: Diagnosis utama dengan pilihan ini wajib disertai uraian/kode pada ``diagnosa_utama``.
DIAGNOSIS_LAINNYA = 'LAINNYA'

CHOICES = {nama: tuple(kode for kode, _ in pasangan) for nama, pasangan in _DAFTAR.items()}
LABELS = {nama: dict(pasangan) for nama, pasangan in _DAFTAR.items()}
