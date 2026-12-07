"""Task 1.1: pilihan klinis Poli Bedah dikunci terhadap dokumen v2.3.

Teks butir tidak boleh berubah diam-diam: label dibandingkan huruf demi huruf
dengan daftar di dokumen. Perubahan teks harus lewat perubahan tes ini.
"""
from django.test import SimpleTestCase

from pasien import schemas_bedah as sb
from pasien.workflow_schemas import STEP_LABELS

# (nama field, urutan kode: label) persis seperti butir dokumen v2.3.
HARAPAN = {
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


class PilihanBedahTerkunciTest(SimpleTestCase):
    def test_setiap_pilihan_sama_dengan_dokumen(self):
        for nama, pasangan in HARAPAN.items():
            with self.subTest(nama):
                kode = tuple(k for k, _ in pasangan)
                self.assertEqual(sb.CHOICES[nama], kode)
                self.assertEqual([(k, sb.LABELS[nama][k]) for k in kode], pasangan)

    def test_kunci_unik_dan_label_terisi(self):
        for nama, kode in sb.CHOICES.items():
            with self.subTest(nama):
                self.assertEqual(len(set(kode)), len(kode))
                self.assertTrue(all(sb.LABELS[nama][k].strip() for k in kode))

    def test_label_terdaftar_di_step_labels(self):
        for nama in sb.CHOICES:
            with self.subTest(nama):
                self.assertIs(STEP_LABELS[nama], sb.LABELS[nama])

    def test_layanan_dan_alur_cito(self):
        self.assertEqual(sb.RAJAL_BEDAH_SERVICE_LINE, 'RAJAL_BEDAH')
        self.assertEqual(sb.RUJUK_CITO, 'RUJUK_IGD_CITO')
        self.assertEqual(sb.KODE_ALERGI_WAJIB_ZAT, ('OBAT', 'PLESTER_ANTISEPTIK', 'KONTRAS'))
