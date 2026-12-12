# Kutipan sumber: Modul Lengkap Perencanaan Proker Insiden ARima v5

> Ekstraksi teks dari `Modul_Lengkap_Perencanaan_Proker_Insiden_ARima_RS_Monsiska-v5.docx` (unduhan 2026-12-12) untuk dikutip persis oleh pelaksana plan. Tabel docx menjadi baris `| ... |`. Satu tautan percakapan pribadi dihapus. Otoritas desain tetap `docs/superpowers/specs/2026-12-12-pmkp-program-kerja-unit-design.md`.

| DOKUMEN SPESIFIKASI LENGKAP SISTEM INFORMASI & TATA KELOLA AKREDITASI / MODUL MANAJEMEN PMKP UNIT KERJA BANGSAL RAWAT INAP BERBASIS STANDAR AKREDITASI RS  MONSISKA (ARima) / Arsitektur Master-Detail (Level 1–4), Integrasi Balanced Scorecard (BSC), Rekapitulasi Insiden (IKP & K3), Generator Program Kerja 11 Bab STARKES, Wireframe UI & Skema Database |
| Klasifikasi: RSU Tipe B (Struktur Organisasi Ramping Tanpa Komite)  |  Standar: STARKES Kemenkes RI (Khusus Faskes)  |  Versi: v5.0 Lengkap & Terkoreksi |

Penyempurnaan menu:
Kepala unit PMKP; Mengkoordinasikan pelaksanaan program PMKP dan keselamatan pasien di unit kerja agar selaras dengan kebijakan dan indikator mutu rumah sakit.
Perapian penempatan catatan UI di Bab 1 (menu tampilan program kerja sesuai hak akses/unit kerja diletakkan pada bilah navigasi kanan atas dan panel filter hak akses/unit).
Pelengkapan Tahap 7 (Analisis Akar Masalah & Rencana Tindak Lanjut) pada Siklus Perencanaan End-to-End di Bab 2 sehingga tabel terisi penuh dan sinkron dengan pemantauan indikator serta rekapitulasi insiden.
Penegasan alur linier berjenjang (Visi -> Misi -> Renstra -> Rencana Operasional / Program Kerja Tahunan) serta contoh pemilihan cascading dropdown Level 1 -> Level 2 -> Level 3 (misalnya IRNA, IRJA, IGD) -> Level 4 di Bab 3.
Penyempurnaan penulisan istilah (seperti 'indikator', 'unggah multi-dokumen', dan rincian pilihan perspektif Balanced Scorecard melalui manual, master sistem, dan bantuan AI yang dapat diedit).
Di side kiri ada regulasi; dropdown; Sk panduan, prosedur (unggah multi dokumen , nama file = nama dokumen, tambahkan tampilan dokumen yang telah diunggah disamping nama dokumen dan dapat didownload pdf
Disetiap pelaksanan kegiatan(ada bukti dokumen pdf dan linkan sesuai dengan EP standar Akreditasi
Di menu kanan atas, tambahkan tampilan dokumen yang telah diunggah dan dapat didownload pdf
Tambah Menu dan visualisasi: TT, BOR, AvLOS, TOI, BTO, volume kunjungan otomatis, Capaian  Indikator mutu
BAB 1. KONSEP ARSITEKTUR & MODEL PERENCANAAN BERJENJANG (MASTER-DETAIL)
Dengan palet antarmuka Biru Navy (#1E3A5F), Putih (#FFFFFF), dan Kuning (#FACC15 / #FEF9C3), Modul Manajemen Peningkatan Mutu Keselamatan Pasien (PMKP) pada sistem ARima (Automatic Risk Management Hospital Information System) menyelaraskan arah strategis Rumah Sakit Monsiska Tipe B mulai dari tingkat Direktorat (Level 1) hingga tingkat Unit Kerja / Bangsal (Level 4) dalam struktur organisasi ramping tanpa organ komite. Pada bilah navigasi kanan atas dan panel filter unit, tersedia menu tampilan program kerja yang menyesuaikan secara otomatis dengan hak akses serta unit kerja pengguna aktif.
1. Penanggung Jawab PMKP Tingkat Unit (Kepala Unit)
Tugas:
Mengkoordinasikan pelaksanaan program PMKP dan keselamatan pasien di unit kerja agar selaras dengan kebijakan dan indikator mutu rumah sakit.
Memastikan pengumpulan data indikator mutu dan pelaporan insiden keselamatan pasien berjalan tertib, tepat waktu, dan sesuai definisi operasional.
Memimpin analisis capaian indikator unit, mengidentifikasi penyebab masalah atau variasi proses, serta menyusun dan mengawal rencana tindak lanjut perbaikan (misalnya melalui siklus PDCA/PDSA).
Memfasilitasi tindak lanjut atas temuan validasi data dan insiden keselamatan pasien di unit, serta mensosialisasikan capaian mutu dan perbaikan kepada seluruh staf unit.
Mengikuti pelatihan PMKP (pengumpulan, analisis, validasi data, dan perbaikan mutu) serta memastikan staf unit mendapatkan pembekalan atau pelatihan yang relevan.
Tanggung Jawab:
Terlaksananya pengukuran, analisis, tindak lanjut perbaikan, dan pelaporan data PMKP di unit sesuai jadwal yang ditetapkan.
Terjaganya budaya mutu, keselamatan pasien, dan kepatuhan standar pelayanan di tingkat unit.
(Catatan: Apabila rumah sakit memiliki keterbatasan tenaga, penanggung jawab PMKP di unit dapat menjalankan fungsi validasi data unit sesuai penetapan direktur.)
2. Staf Pengumpul Data
Tugas:
Melakukan pencatatan dan pengumpulan data indikator mutu unit secara rutin (harian/sensus harian dan rekapitulasi periodik) sesuai kamus atau profil indikator dan formulir yang ditetapkan.
Menjaga kelengkapan, ketepatan, dan keakuratan sumber data (numerator, denominator, dan kriteria inklusi/eksklusi) sejak tahap pencatatan awal.
Mencatat dan meneruskan informasi terkait insiden keselamatan pasien atau deviasi proses di unit sesuai alur pelaporan yang berlaku.
Menyerahkan data hasil rekapitulasi unit tepat waktu kepada penanggung jawab unit dan/atau staf validator data untuk diperiksa dan dianalisis.
Mengikuti pelatihan terkait pengumpulan data indikator mutu dan prinsip dasar perbaikan mutu.
Tanggung Jawab:
Ketepatan waktu, kelengkapan, dan konsistensi data mentah atau rekapitulasi yang dihimpun dari unit pelayanan.
Kerahasiaan serta keamanan data pasien atau unit selama proses pencatatan dan pengiriman data.
3. Staf Validator Data
Tugas:
Melakukan verifikasi dan validasi data indikator mutu secara independen dan berkala sebelum data dianalisis atau dilaporkan lebih lanjut.
Memeriksa kesesuaian data yang dikumpulkan oleh staf pengumpul data dengan sumber primer atau dokumen pendukung serta definisi operasional indikator.
Mengidentifikasi anomali, selisih angka, duplikasi, atau ketidakkonsistenan data, lalu mengonfirmasikannya kepada pengumpul data atau penanggung jawab unit untuk perbaikan atau klarifikasi.
Mendokumentasikan hasil validasi data sebagai bukti objektivitas dan keandalan data mutu.
Mengikuti pelatihan terkait validasi data, analisis data, dan perbaikan mutu.
Tanggung Jawab:
Validitas, keandalan, dan objektivitas data indikator mutu yang digunakan dalam analisis serta pelaporan program PMKP.
Keterlacakan catatan hasil validasi setiap periode pengukuran.
Untuk mencegah duplikasi administrasi dan beban penulisan dokumen tebal yang seragam di setiap unit kecil, sistem ARima menerapkan pola Master-Detail (Inherited Work Program) yang membedakan kedalaman dokumen berdasarkan level hierarki:
| Tingkat Hierarki | Jenis Dokumen & Kode Regulasi | Cakupan & Kedalaman Isian di Sistem ARima |
| Level 1 (Direktorat) & / Level 2 (Bidang / Bagian) PMKP | Program Kerja Induk Rumah sakit & Bidang / (Kode: PRG-RS / PRG-BID) / Format: Dokumen Lengkap 11 Bab / PMKP sebagai kooordinator | Memayungi Visi/Misi, Renstra 5 Tahunan, 4 Perspektif Balanced Scorecard (BSC), KPI Utama RS (INM & IMP-RS), kebijakan/regulasi induk, kepatuhan EP STARKES lintas unit, dan pagu anggaran makro (RKA/RBA). |
| Level 3 / (Instalasi / Sub-Bagian) | Program Kerja Operasional Instalasi / (Kode: PRG-INST) / Format: Dokumen Operasional 11 Bab | Mengkonsolidasikan program kerja lintas bangsal/unit di bawah instalasi/sub-bagian (IRNA, IRJA, IGD, ICU, IBS, Farmasi, Lab/Rad, IPSRS, Perencanaan & Mutu), validasi data mutu (PMKP 5), verifikasi grading insiden, serta audit kepatuhan PPK & Clinical Pathway. |
| Level 4 / (Unit Kerja / Bangsal) | Rencana Kerja Operasional Unit / (Kode: RK-UNIT) / Format: Lembar Kerja Ringkas + Lampiran Matriks Unit | Mewarisi (inherit) tujuan umum & regulasi induk dari Level 1–3 secara otomatis. Unit cukup mengisi data tervalidasi unit, skoring USG masalah unit, penetapan IMUT, matriks kegiatan & jadwal 12 bulan, RTL/CAPA insiden, serta opsi anggaran (Tanpa Biaya Tambahan atau Usulan RAB Unit). |

BAB 2. SIKLUS PERENCANAAN END-TO-END (DATA INSIDEN KE PROGRAM KERJA)
Setiap rencana kerja dan program mutu di ARima dibangun dari data operasional aktual melalui 7 tahapan berurutan yang dilengkapi mekanisme penguncian alur (workflow gatekeeping):
Ringkasan Alur ARima (Tahap 1–8)
| Tahap | Nama Tahapan | Fokus Utama |
| Tahap 1 | Pengumpulan Data & Log Insiden | System menarik otomatis data dari Penghimpunan 5 kelompok data ; 5 Kelompok Data Bangsal Rawat Inap: / Data Profil dan Produktivitas Pelayanan (Input & Output Operasional): kapasitas & utilisasi tempat tidur (TT, BOR, AvLOS, TOI, BTO, volume kunjungan), karakteristik pasien (10 diagnosis terbanyak, tingkat ketergantungan minimal/parsial/total care, pasien risiko tinggi, alur masuk/keluar), serta beban kerja & shift (jumlah pasien per shift pagi/siang/malam, rasio perawat–pasien, jam perawatan langsung/tidak langsung). / Data Mutu Layanan dan Keselamatan Pasien: indikator mutu (INM, IMP-RS, IMP-Unit), rekap IKP (KPCS, KNC, KTC, KTD, Sentinel), dan kepatuhan standar asuhan (kelengkapan asesmen awal/re-asesmen, kepatuhan CP/SAK/SPO, kelengkapan rekam medis/CPPT). / Data Sumber Daya Manusia (SDM) Keperawatan & Penunjang: komposisi & kualifikasi (jumlah staf, jenjang klinis PK I–V, status kepegawaian, rasio kebutuhan vs ketersediaan), kompetensi & pelatihan (BHD, PPI, K3RS, patient safety, keperawatan klinis, hasil kredensial/kewenangan klinis & penilaian kinerja), serta kesejahteraan & iklim kerja (absensi/sakit/cuti, lembur, rotasi/mutasi/turnover, survei budaya keselamatan/kepuasan kerja). / Data Sarana, Prasarana, Logistik, dan Alat Kesehatan: kondisi alat medis & keperawatan (jumlah, kelayakan fungsi/kalibrasi, pemeliharaan preventif, kendala kerusakan), logistik & BMHP (BHP/BMHP, APD, linen, pengelolaan obat high-alert & LASA), serta fasilitas & keselamatan lingkungan (ruang rawat/tindakan/isolasi, nurse call, sanitasi, pengelolaan B3, utilitas, dan temuan risiko K3/MFK). / Data Risiko Unit dan Umpan Balik Pasien/Keluarga: Risk Register bangsal (risiko klinis, operasional, infeksi, fasilitas, alur kerja beserta skor dampak × probabilitas), indeks kepuasan & rekap keluhan/pengaduan pasien/keluarga, tingkat kegagalan edukasi, serta catatan evaluasi program & RTM sebelumnya. /  /  dan  juga melalui penarikan masalah dan data dalam dokumen “upload” (N masalah per dokumen), unggah bukti, tambahkan tampilan dokumen yang telah diunggah dan dapat didownload pdf. Ada menu: tambah data |
| Tahap 2 | Validasi Data & Grading Insiden | Setiap jenis data yang diunggah, terbaca otomatis (N masalah per dokumen); masalah yang munculdapat lebih dari 2, ada validasi dan grading / Re-abstraksi sampel ($\ge 90\%$), penetapan grading risiko, Berita Acara Validasi, & penugasan Investigasi/RCA ($\le 45$ hari), tambahkan tampilan dokumen yang telah diunggah dan dapat didownload pdf |
| Tahap 3 | Agregasi, Analisis Statistik, Benchmarking, & Efisiensi | Setiap jenis data yang diunggah, terbaca otomatis dan ada bantuan AI hidup dapat diedit, Ada Analisis statistik visual (Histogram, Pareto, tren/variasi), metode benchmarking, & analisis efisiensi ( |
| Tahap 4 | Penyusunan Profil Unit, Latar Belakang, & Tujuan Program | Penyusunan Bab Pendahuluan, Bab Latar Belakang, & Tujuan Program diambil dari tahap 1-3 (ditulis manual, bantuan AI hidup, dapat diedit untuk perapihan) |
| Tahap 5 | Prioritas Masalah (USG & Risiko) | Munculkan 10 masalah selanjutnya akan dibuat prioritas,  Setiap jenis data otomatis ada masalah yang selanjutnya dilakukan Gap analysis EP Standar Akreditasi RS, skoring USG (1–5) + matriks risiko (Dampak × Probabilitas), peringkat Level 4 ke Level 1 otomatis, ada visualisasi skoring USG, masalah yang ada (dapat lebih dari 2) dapat otomatis menjadi indicator mutu, tambahkan table indicator mutu; no, masalah dan data, indicator mutu dan target (sesuai prioritas). Ada menu: tambah masalah |
|  | RCA | Lakukan RCA (reaktif) setiap masalah (otomatis) setiap masalah |
|  | FMEA | Lakukan FMEA (proaktif) secara otomatis, SOD, dan RPN |
|  | Risk register | Dalam table sesuai prioritas |
| Tahap 6 | Penetapan Indikator Mutu (IMUT) & 20 Elemen Profil | Otomatis ada Penetapan indicator mutu memilih 5 indikator mutu unit, INM dan IMP RS (+ indicator mutu), buat dengan table; no, Pemilihan jenis indikator (INM, IMP-RS, IMP-Unit), capaian tahun berjalan dan target berikutnya (2026, 2027), Kamus Indikator sesuai indikator (ambil data master dan bantuan AI hidup),  / Penetapan indicator mutu ini ada validasi dari pimpinan atasan langsung (missal Ka Instalasi Rawat Inap), setelah ok, otomatis masuk dalam perencanaan BSC, |
| Tahap 7 | Mitigasi resiko, Perencanaan BSC, Program Kerja, rincian kegiatan & RAB | Perencanaan BSC; Dropdown perspektif (missal; keuangan, pelanggan, core bisnis, pembelajaran dan pertumbuhan) ; selanjutnya Dengan Tabel Perencanaan BSC; no, Indikator mutu otomatis dari tahap 6 (Dropdown), mitigasi dan rincian kegiatan otomatis (setiap indicator mutu dapat N Kegiatan) dan dapat diedit (isian dengan manual, hidupkan bantuan AI ), , jadwal 12 bulan otomatis dan dapat diedit, isi biaya per kegiatan, tambah bantuan AI hidup buat TOR, ada menu Upload dan download TOR kegiatan, dapat diunduh (isian manual dapat diedit, master), PJ, Gantt Chart, & ekspor Renop/RAB, billing keuangan. (link ke EP standar akreditasi) . |
| Tahap 8 | Pelaksanaan, | Buat table Pelaksanaan; no,  pilih rincian kegiatan (dropdown), pilih; dilakukan, tidak dilakukan (tulis alasan),  waktu pelaksanaan bulan (1,2,3-12), unggah bukti setiap kegiatan; ada menu upload dan download UANG dan laporan kegiatan otomatis (link ke EP standar akreditasi) . |
| Tahap  9 | Evaluasi dan Monitoring (Traffic Light & Evidence Vault), & RCA/RTL | Rapat dan Pencatatan bulanan (tgl 1–5), bukti UANG upload multi dokumen, sebelahnya ada bukti upload pdf dapat didownload, traffic light (Hijau/Kuning/Merah), roll-up Level 4–1, & RCA/5-Why + RTL/CAPA / Dengan table: no, hasil capaian indiaktor mutu, standar target, akar masalah, RTL, waktu penyelesaian, PJ, status, |
| Tahap 10 | Penilaian kinerja Unit; bidang manajemen | 1-50, buruk (merah), 51-85 baik (hijau), 86-100  sangat baik(Biru) |

Rincian Alur ARima (Tahap 1–8) Terintegrasi Data Bangsal & 5 Isu Kesiapan Data
Tahap 1: Pengumpulan Data, Integritas Sumber Data, & Log Insiden
Input & Sumber Data:
5 Kelompok Data Bangsal Rawat Inap:
Data Profil dan Produktivitas Pelayanan (Input & Output Operasional): kapasitas & utilisasi tempat tidur (TT, BOR, AvLOS, TOI, BTO, volume kunjungan), karakteristik pasien (10 diagnosis terbanyak, tingkat ketergantungan minimal/parsial/total care, pasien risiko tinggi, alur masuk/keluar), serta beban kerja & shift (jumlah pasien per shift pagi/siang/malam, rasio perawat–pasien, jam perawatan langsung/tidak langsung).
Data Mutu Layanan dan Keselamatan Pasien: indikator mutu (INM, IMP-RS, IMP-Unit), rekap IKP (KPCS, KNC, KTC, KTD, Sentinel), dan kepatuhan standar asuhan (kelengkapan asesmen awal/re-asesmen, kepatuhan CP/SAK/SPO, kelengkapan rekam medis/CPPT).
Data Sumber Daya Manusia (SDM) Keperawatan & Penunjang: komposisi & kualifikasi (jumlah staf, jenjang klinis PK I–V, status kepegawaian, rasio kebutuhan vs ketersediaan), kompetensi & pelatihan (BHD, PPI, K3RS, patient safety, keperawatan klinis, hasil kredensial/kewenangan klinis & penilaian kinerja), serta kesejahteraan & iklim kerja (absensi/sakit/cuti, lembur, rotasi/mutasi/turnover, survei budaya keselamatan/kepuasan kerja).
Data Sarana, Prasarana, Logistik, dan Alat Kesehatan: kondisi alat medis & keperawatan (jumlah, kelayakan fungsi/kalibrasi, pemeliharaan preventif, kendala kerusakan), logistik & BMHP (BHP/BMHP, APD, linen, pengelolaan obat high-alert & LASA), serta fasilitas & keselamatan lingkungan (ruang rawat/tindakan/isolasi, nurse call, sanitasi, pengelolaan B3, utilitas, dan temuan risiko K3/MFK).
Data Risiko Unit dan Umpan Balik Pasien/Keluarga: Risk Register bangsal (risiko klinis, operasional, infeksi, fasilitas, alur kerja beserta skor dampak × probabilitas), indeks kepuasan & rekap keluhan/pengaduan pasien/keluarga, tingkat kegagalan edukasi, serta catatan evaluasi program & RTM sebelumnya.
Kontrol Kualitas & Integritas Data Awal (PMKP & MRMIK):
Kelengkapan pencatatan Numerator dan Denominator sesuai definisi operasional serta kriteria inklusi/eksklusi per unit kerja agar capaian tidak bias.
Integritas & ketepatan waktu sumber data: keakuratan sensus harian, Catatan Perkembangan Pasien Terintegrasi (CPPT), timestamp layanan, dan kepatuhan jadwal pelaporan dari unit ke manajemen.
Pilihan Dropdown Sumber Data (1–11) & Unggah Bukti:
(1) Capaian indikator mutu tahun berjalan, (2) Proses operasional/kepatuhan prosedur, (3) Output operasional (kesembuhan, pulang, rujuk, meninggal, HAIs), (4) Kapasitas & utilisasi TT (TT, BOR, AvLOS, TOI, BTO), (5) Hasil temuan audit, (6) Kebijakan pimpinan, (7) Isu nasional dan global, (8) Laporan insiden tahunan (IKP: KPCS/KNC/KTC/KTD/Sentinel & K3), (9) Hasil survei kepuasan pelanggan, (10) Hasil Rapat Tinjauan Manajemen (RTM), (11) Hasil studi banding.
Unggah multi-dokumen (PDF/video, nama file = nama dokumen) khususnya poin 1–7 (undangan, daftar hadir, dan notulen bukti kegiatan tahun berjalan).
Proses Sistem & Penanggung Jawab Struktural:
Penarikan data otomatis/terintegrasi (poin 1–8), validasi kelengkapan field numerator/denominator dan timestamp, serta unggah dokumen pendukung oleh staf unit/pengumpul data di bawah koordinasi Kepala Bangsal/Kepala Unit dan fungsi mutu.
Output & Tautan EP Standar Akreditasi RS:
Rekapitulasi insiden tahunan, data dasar 5 kelompok data bangsal yang lengkap dan tepat waktu, serta capaian awal indikator (terkait tata kelola mutu, manajemen rekam medis/informasi, indikator mutu, dan pelaporan insiden pada EP Standar Akreditasi RS).
Tahap 2: Validasi Data (Re-abstraksi) & Grading Insiden
Input & Sumber Data:
Data numerator & denominator unit (terutama indikator baru, perubahan metode/sistem pencatatan, atau lonjakan/penurunan capaian ekstrem) serta laporan insiden masuk ($\le 2 \times 24$ jam).
Proses Sistem & Penanggung Jawab Struktural:
Re-abstraksi sampel acak & audit silang antara pengumpul data dan validator dengan ambang batas kesesuaian/akurasi minimal $\ge 90\%$.
Penetapan grading risiko insiden (Biru, Hijau, Kuning, Merah) oleh Kepala Instalasi/Kepala Bangsal bersama penanggung jawab perencanaan & mutu.
Output & Tautan EP Standar Akreditasi RS:
Status "Data Tervalidasi" (mencegah penyusunan program berbasis data keliru/anomali belum terverifikasi), Berita Acara Validasi, serta penugasan Investigasi Sederhana / RCA $\le 45$ hari (terkait validasi data dan analisis insiden pada EP Standar Akreditasi RS).
Tahap 3: Agregasi, Analisis Kesenjangan Indikator, Benchmarking, & Efisiensi
Input & Sumber Data:
Data tervalidasi dari 5 kelompok data bangsal, rekap insiden, data pembanding, dan data biaya/sumber daya.
Proses Sistem & Penanggung Jawab Struktural:
Analisis Kesenjangan Kinerja Indikator Mutu (INM, IMP-RS, & IMP-Unit):
Identifikasi capaian di bawah target, status Kuning/Merah, serta tren memburuk/tidak stabil melalui visualisasi statistik otomatis (Run Chart, Control Chart bulanan, Histogram, dan Diagram Pareto).
Analisis disparitas kinerja antar-unit dan antar-shift (perbandingan capaian antar-ruang rawat/instalasi maupun antar-shift pagi, siang, malam untuk mendeteksi masalah alur kerja atau beban puncak).
Empat Metode Perbandingan (Benchmarking) & Efisiensi (Bantuan AI): perbandingan tren internal RS dari waktu ke waktu, perbandingan dengan RS setara melalui database eksternal secara rahasia, perbandingan dengan standar nasional/akreditasi/regulasi, perbandingan dengan praktik terbaik (best practices) atau pedoman ilmiah, serta analisis efisiensi biaya/sumber daya.
Output & Tautan EP Standar Akreditasi RS:
Grafik run/control chart, Histogram, Pareto, peta disparitas antar-unit/antar-shift, ringkasan benchmarking 4 metode, dan analisis efisiensi sumber daya (terkait analisis data mutu dan evaluasi efisiensi perbaikan pada EP Standar Akreditasi RS).
Tahap 4: Penyusunan Profil Unit, Latar Belakang, & Tujuan Program
Input & Sumber Data:
Hasil rekap kesiapan data pada Tahap 1–3: data kapasitas/utilisasi, SDM, sarpras/logistik, kesenjangan indikator, pola frekuensi insiden (KPCS, KNC, KTC, KTD, Sentinel), temuan akar masalah sistemik (RCA/5-Why pada SPO, kompetensi/orientasi, komunikasi/serah terima, sarpras, atau pencatatan), serta umpan balik pasien dan catatan RTM sebelumnya.
Proses Sistem & Penanggung Jawab Struktural:
Penyusunan Bab Pendahuluan (profil unit kerja: deskripsi unit, beban kerja, rasio perawat–pasien, BOR, AvLOS, TOI, BTO, kondisi SDM, serta kondisi sarana-prasarana dan alkes), Bab Latar Belakang (permasalahan dan kondisi saat ini, kesenjangan capaian indikator mutu manajerial & klinis, disparitas antar-shift, PPI, pola insiden keselamatan pasien & akar masalah sistemiknya, risiko unit, serta suara pasien/RTM), dan Penentuan Tujuan Program (dibuat manual, dengan bantuan AI, dan dapat diedit).
Output & Tautan EP Standar Akreditasi RS:
Draf Bab Pendahuluan, Bab Latar Belakang berbasis akar masalah sistemik, dan Tujuan Program unit/bangsal yang terukur.
Tahap 5: Prioritas Masalah (USG, Risk Register, FMEA, & Gap EP)
Input & Sumber Data:
Gap analysis regulasi/SPO dan implementasi terhadap EP Standar Akreditasi RS, skor & peringkat risiko terkini pada Risk Register dan FMEA (asuhan klinis, PPI, serta MFK: pemeliharaan/kalibrasi alat medis, B3, utilitas), temuan RCA insiden, tren indikator di bawah target, serta audit internal.
Proses Sistem & Penanggung Jawab Struktural:
Perhitungan skor USG otomatis (Urgency, Seriousness, Growth, skala 1–5) yang dipadukan dengan matriks risiko (Dampak × Probabilitas) oleh Kepala Bidang/Bagian dan penanggung jawab perencanaan & mutu.
Output & Tautan EP Standar Akreditasi RS:
Peringkat Masalah Prioritas Unit Level 4 hingga Rumah Sakit Level 1 yang menentukan urutan urgensi program dan target pemenuhan bukti telusur EP (terkait penetapan prioritas perbaikan dan manajemen risiko pada EP Standar Akreditasi RS).
Tahap 6: Penetapan Indikator Mutu (IMUT) & 20 Elemen Profil Indikator
Input & Sumber Data:
Masalah prioritas teratas, kesenjangan indikator pada Tahap 3 & 5, dan daftar indikator standar (INM, IMP-RS, IMP-Unit).
Proses Sistem & Penanggung Jawab Struktural:
Pemilihan jenis indikator (INM, IMP-RS, IMP-Unit) melalui dropdown, penyusunan Kamus Indikator oleh Kepala Instalasi bersama Kepala Bangsal/Unit, dan pembuatan profil indikator (otomatis/bantuan AI dapat diedit) yang memuat 20 elemen baku: (1) Judul Indikator, (2) Dasar pemikiran, (3) Dimensi mutu, (4) Tujuan, (5) Definisi operasional, (6) Jenis indikator, (7) Satuan pengukuran, (8) Numerator (Pembilang), (9) Denominator (Penyebut), (10) Target pencapaian (termasuk target bertahap), (11) Kriteria inklusi dan eksklusi, (12) Formula, (13) Metode pengumpulan data, (14) Sumber data, (15) Instrumen pengambilan data, (16) Populasi/Sampel, (17) Periode pengumpulan data, (18) Periode analisis dan pelaporan data, (19) Penyajian data, dan (20) Penanggung jawab.
Output & Tautan EP Standar Akreditasi RS:
SK & Profil/Kamus Indikator Mutu Unit lengkap dengan target triwulanan yang jelas definisi operasional serta kriteria inklusi/eksklusinya (terkait pemilihan dan profil indikator mutu pada EP Standar Akreditasi RS).
Tahap 7: Perencanaan BSC, Program Kerja, & RAB
Input & Sumber Data:
Tujuan program, prioritas masalah, indikator mutu terpilih, temuan akar masalah sistemik (kebutuhan revisi SPO, pelatihan/orientasi staf, pemenuhan SDM, kalibrasi/perbaikan sarpras & logistik/BMHP), dan estimasi anggaran.
Proses Sistem & Penanggung Jawab Struktural:
Penyusunan dalam tabel: sasaran strategis 4 perspektif BSC (dropdown: Keuangan, Pelanggan, Proses Bisnis Internal, Pembelajaran & Pertumbuhan), indikator mutu/KPI, rincian kegiatan intervensi sistemik, jadwal 12 bulan, rencana biaya (RAB) setiap kegiatan, dan penanggung jawab (manual, master sistem, atau bantuan AI yang dapat diedit).
Gantt Chart otomatis dan ekspor Program Kerja (Level 1–3) atau Rencana Kerja Unit (Level 4).
Output & Tautan EP Standar Akreditasi RS:
Dokumen Program Kerja (Renop) siap tanda tangan Pimpinan/Direktur dan RAB Terverifikasi yang realistis sesuai beban kerja dan kebutuhan sarana unit (terkait perencanaan program dan tata kelola pimpinan pada EP Standar Akreditasi RS).
Tahap 8: Pelaksanaan, Monitoring (Traffic Light & Evidence Vault), & RCA/RTL
Input & Sumber Data:
Matriks program kerja 12 bulan, realisasi bulanan (input/pembaruan tgl 1–5), bukti kegiatan UANG (Undangan, Absensi, Materi, Notulensi), capaian indikator mutu, dan insiden grading Kuning/Merah.
Proses Sistem & Penanggung Jawab Struktural:
Pelaksanaan & Monitoring: Tabel kegiatan (dropdown: dilakukan/tidak dilakukan, bulan 1–12), unggah multi-dokumen bukti kegiatan yang di-link ke EP Standar Akreditasi RS, serta evaluasi otomatis capaian indikator (bulanan, 3 bulanan, 6 bulanan, dan 1 tahun) dengan traffic light: Hijau ($\ge 100\%$), Kuning ($85\text{–}99\%$), dan Merah ($< 85\%$, memicu RCA/5-Why bila $\ge 2$ bulan berturut-turut) serta roll-up Level 4 ke Level 1 (input manual, master sistem, atau bantuan AI yang dapat diedit).
Analisis Akar Masalah & RTL: Untuk indikator berstatus Merah ($\ge 2$ bulan berturut-turut) atau insiden grading Kuning/Merah, disusun tabel hasil evaluasi indikator mutu, analisis akar masalah sistemik (5-Why / RCA pada SPO, kompetensi/orientasi, alur komunikasi/serah terima, sarpras, atau pencatatan), Rencana Tindak Lanjut (RTL / CAPA), dan waktu oleh Kepala Unit/Instalasi dengan verifikasi penanggung jawab perencanaan & mutu serta Kepala Bidang/Bagian (input manual, master sistem, atau bantuan AI yang dapat diedit).
Output & Tautan EP Standar Akreditasi RS:
Paket Bukti Telusur Akreditasi (Evidence Vault), laporan triwulanan, bahan Rapat Tinjauan Manajemen (RTM), dokumen RCA / 5-Why, matriks RTL/CAPA terpantau, dan pembaruan masukan kesiapan data untuk siklus perencanaan periode berikutnya (terkait pemantauan mutu, RTM, pelaporan insiden, dan perbaikan berkelanjutan pada EP Standar Akreditasi RS).
2.1 Enam Sumber Utama Identifikasi Masalah Akreditasi Rumah Sakit
| Sumber Identifikasi Masalah | Bukti / Data Pendukung di Sistem ARima | Output Analisis Masalah |
| 1. Gap Analysis Standar & EP | Matriks kesesuaian regulasi internal (SK, pedoman, SPO) dan implementasi per EP STARKES (mendukung unggah multi-dokumen). | Daftar gap prioritas berdasarkan bobot risiko akreditasi. |
| 2. Laporan Insiden (IKP & K3) | Rekapitulasi insiden tahunan (KPC, KNC, KTC, KTD, Sentinel, K3), hasil investigasi sederhana & RCA (mendukung unggah multi-dokumen). | Akar masalah sistemik, alur kerja, atau kepatuhan staf. |
| 3. Pemantauan Indikator Mutu | Lembar pengumpul data harian, grafik run/control chart INM, IMP-RS, dan IMP-Unit (mendukung unggah multi-dokumen). | Unit atau proses dengan performa di bawah target standar. |
| 4. Audit Internal & Telusur | Berita acara audit internal mutu, hasil tracer rekam medis (CPPT), wawancara, dan telusur MFK (mendukung unggah multi-dokumen). | Temuan ketidaksesuaian (NC) dan observasi perbaikan. |
| 5. Manajemen Risiko Klinis/Non-Klinis | Risk Register unit, skor risiko (Dampak x Probabilitas), dan dokumen proaktif FMEA (mendukung unggah multi-dokumen). | Risiko tinggi/ekstrem yang membutuhkan mitigasi terukur. |
| 6. Umpan Balik & Kinerja Unit | Rekap pengaduan pasien, Indeks Kepuasan Masyarakat (IKM), dan evaluasi Rapat Tinjauan Manajemen (RTM) (mendukung unggah multi-dokumen). | Ketidaksesuaian ekspektasi layanan dengan standar mutu. |

BAB 3. MASTER DATA STRUKTUR UNIT KERJA (LEVEL 1–4) & TATA KELOLA
Pada struktur organisasi Rumah Sakit Monsiska Tipe B, seluruh fungsi kendali mutu, validasi data, manajemen risiko, dan pengesahan program kerja melekat langsung pada pejabat struktural berjenjang dalam alur linier (Visi -> Misi -> Renstra -> Rencana Operasional / Program Kerja Tahunan). Pada antarmuka ARima, pengguna memilih unit secara berjenjang melalui cascading dropdown: pilih Level 1 -> Level 2 -> Level 3 (misalnya melalui dropdown memilih IRNA, IRJA, atau IGD) -> Level 4.
| Level 1 (Direktorat) | Level 2 (Bidang / Bagian) | Level 3 (Instalasi / Sub-Bagian) | Level 4 (Unit Kerja / Bangsal) |
| Direktur Utama | Bidang Pelayanan Medis & Keperawatan | Instalasi Rawat Inap (IRNA) | Bangsal Penyakit Dalam (Melati); Bangsal Bedah (Anggrek); Bangsal Anak & Perinatologi (Mawar); Bangsal Kebidanan & Kandungan (Nifas); Bangsal VIP / Paviliun (Cendana) |
| Direktur Utama | Bidang Pelayanan Medis & Keperawatan | Instalasi Rawat Jalan (IRJA) | Poli Spesialis Penyakit Dalam; Poli Spesialis Bedah & Ortopedi; Poli Anak & Kebidanan; Poli Jantung & Saraf |
| Direktur Utama | Bidang Pelayanan Medis & Keperawatan | Instalasi Gawat Darurat (IGD) | Unit Triase & Resusitasi; Unit Observasi & Tindakan IGD |
| Direktur Utama | Bidang Pelayanan Medis & Keperawatan | Instalasi Rawat Intensif (ICU) | Unit ICU Dewasa; Unit NICU / PICU |
| Direktur Utama | Bidang Pelayanan Medis & Keperawatan | Instalasi Bedah Sentral (IBS) | Unit Kamar Operasi (OK); Unit Ruang Pemulihan (Recovery Room) |
| Direktur Utama | Bidang Penunjang Medis & Non-Medis | Instalasi Farmasi | Depo Farmasi Rawat Inap; Depo Farmasi Rawat Jalan & IGD; Unit Gudang Farmasi & Logistik |
| Direktur Utama | Bidang Penunjang Medis & Non-Medis | Instalasi Laboratorium & Radiologi | Unit Patologi Klinik & Bank Darah; Unit Radiologi Diagnostik |
| Direktur Utama | Bidang Penunjang Medis & Non-Medis | Instalasi Pemeliharaan Sarana (IPSRS) | Unit Kalibrasi & Alat Medis; Unit Utilitas, Listrik & Gedung |
| Direktur Utama | Bagian Umum, Keuangan & Perencanaan | Sub-Bagian Perencanaan & Mutu | Unit Evaluasi Kinerja & Akreditasi; Unit Manajemen Risiko & Keselamatan |
| Direktur Utama | Bagian Umum, Keuangan & Perencanaan | Sub-Bagian Keuangan & Akuntansi | Unit Anggaran (RKA) & Verifikasi; Unit Klaim JKN & Penagihan |
| Direktur Utama | Bagian Umum, Keuangan & Perencanaan | Sub-Bagian SDM & Diklat | Unit Kredensial & Kompetensi Klinis; Unit Pengembangan SDM |

3.1 Matriks Hak Akses & Alur Persetujuan Dokumen (Tanpa Komite)
| Tingkat Unit | Pejabat Struktural Berwenang | Hak Akses Form & Validasi | Alur Persetujuan Dokumen |
| Level 4 / (Unit / Bangsal) | Kepala Bangsal / Kepala Unit & PIC Data Unit | Input sensus harian, Numerator/Denominator, & laporan insiden (<= 2 x 24 jam); isi skoring USG, Risk Register, & Rencana Kerja Unit (RK-UNIT). | Mengajukan draft RK-UNIT ke Kepala Instalasi / Kasubag. |
| Level 3 / (Instalasi / Sub-Bagian) | Kepala Instalasi & Kasubag Perencanaan & Mutu | Validator Data Mutu (PMKP 5, akurasi >= 90%) & Verifikator Grading Insiden; menyusun PRG-INST & mereview RK-UNIT di bawahnya. | Menyetujui RK-UNIT & mengajukan PRG-INST ke Kabid/Kabag. |
| Level 2 / (Bidang / Bagian) | Kepala Bidang Yanmed & Kep; Kabid Penunjang; Kabag Umum, Keuangan & Perencanaan | Konsolidasi KPI BSC, rekapitulasi insiden & risiko lintas instalasi, serta verifikasi kelayakan usulan RAB/RKA. | Melakukan review konsolidasi & meneruskan ke Direktur Utama. |
| Level 1 / (Direktorat) | Direktur Utama RS Monsiska | Akses penuh dasbor agregat Level 1–4, pimpinan Rapat Tinjauan Manajemen (RTM), & otoritas pengesahan final. | Menetapkan & menandatangani dokumen Program Kerja resmi RS. |

BAB 4. MATRIKS BALANCED SCORECARD, PROTOKOL VALIDASI & RUBRIK USG
| Perspektif BSC | Sasaran Strategis | Indikator Kinerja Utama (KPI) RS | Target | EP STARKES |
| 1. Keuangan / (Financial) | Optimalisasi pendapatan layanan & efisiensi biaya operasional | Cost Recovery Rate (CRR); Pertumbuhan pendapatan unit unggulan; Efisiensi realisasi anggaran vs RAB | CRR >= 105%; Tumbuh >= 12%; Realisasi <= 95% | TKRS 3 EP 1–3; / TKRS 4 EP 1–2 |
| 2. Pelanggan / (Customer) | Peningkatan kepuasan, loyalitas, dan aksesibilitas pasien | Indeks Kepuasan Masyarakat (IKM); Waktu tunggu pelayanan rawat jalan; Kepuasan pasien rawat inap | IKM >= 88%; Tunggu <= 30 mnt; Rawat inap >= 90% | TKRS 5 EP 2; / AKP 1 EP 1–3 |
| 3. Proses Bisnis Internal | Keunggulan mutu klinis, keselamatan pasien, & tata kelola fasilitas | Kepatuhan Clinical Pathway; Insiden Keselamatan Pasien (IKP) berat; Kelengkapan CPPT <= 24 jam; Pemeliharaan alat medis | CP >= 90%; IKP berat = 0; CPPT >= 98%; Alat = 100% | PMKP 4, 8; / MRMIK 5; / MFK 4 |
| 4. Pembelajaran & Pertumbuhan | Penguatan kompetensi SDM, retensi staf, & transformasi digital | Staf klinis berkredensial terkini; Turnover rate perawat & dokter; Tingkat adopsi modul digital ARima | Kredensial = 100%; Turnover <= 5%; Adopsi = 100% | KPS 4, 10; / MRMIK 2 EP 1–3 |

4.1 Protokol Validasi Data Mutu (PMKP 5) & Rubrik Skoring USG (Skala 1–5)
| Kriteria Pemicu Validasi (PMKP 5) | Metode Validasi di Sistem ARima | Ambang Batas Kelulusan |
| 1. Indikator mutu baru diterapkan di unit kerja | Penarikan sampel acak otomatis (minimal 10% populasi atau minimal 30 berkas) untuk re-abstraksi ulang oleh Validator. | Tingkat kesesuaian pengumpul data vs validator wajib >= 90%. |
| 2. Perubahan sistem pencatatan atau definisi operasional | Audit silang log transaksi elektronik ARima dengan bukti rekam medis / observasi lapangan selama 1 bulan penuh. | Kesesuaian >= 90%. Jika < 90%, sistem mengunci data untuk koreksi. |
| 3. Lonjakan/penurunan capaian ekstrem (> 15% dari rata-rata 3 bln) | Verifikasi bukti pendukung (timestamp/foto/audit trail) pada setiap kasus Numerator. | 100% kasus anomali terverifikasi penyebabnya sebelum disahkan Kepala Instalasi. |

BAB 5. PEMETAAN DATABASE KE DOKUMEN PROGRAM KERJA 11 BAB STARKES
Sistem ARima menyediakan generator otomatis untuk mengekspor dokumen Program Kerja 11 Bab sesuai panduan tata naskah STARKES (untuk Level 1–3) serta Lembar Rencana Kerja Unit (untuk Level 4):
| Struktur Bab Program Kerja | Tabel & Field Sumber di Database ARima | Mekanisme Otomasi & Aturan Validasi |
| Kop Surat & Identitas Regulasi | master_hospital_profile; doc_registry (doc_number, doc_type_code, unit_id) | Penomoran otomatis sesuai level (PRG-RS / PRG-INST / RK-UNIT) dan tahun anggaran. |
| Bab I. Pendahuluan | strategic_plan (visi, misi, renstra); unit_profile (kapasitas_tt, bor, sdm) | Menarik profil kapasitas unit dan keterkaitan Renstra RS Monsiska secara otomatis. |
| Bab II. Latar Belakang | incident_recap_annual (IKP & K3); quality_indicator_baseline; gap_analysis_ep | Menyisipkan otomatis statistik rekapitulasi insiden tahun lalu (tren bulanan, grading, status RCA) & capaian indikator di bawah target. |
| Bab III. Tujuan Umum & Khusus | bsc_strategic_objectives; quality_indicators (target_value, sla_incident_hours) | Merumuskan tujuan makro (Level 1/2) dan target SMART kuantitatif (lapor <= 2x24 jam, RCA <= 45 hari). |
| Bab IV. Kegiatan Pokok & Rincian | work_program_activities (activity_group, detail_steps, starkes_ep_code) | Mengelompokkan kegiatan pokok (Mutu, IKP, Manajemen Risiko/FMEA, Audit PPK/CP, Diklat) yang tertaut ke EP STARKES. |
| Bab V. Cara Melaksanakan Kegiatan | execution_methods (rapat_koordinasi, telusur_lapangan, sensus_simrs, iht) | Menghasilkan narasi metode eksekusi standar beserta frekuensi pelaksanaannya. |
| Bab VI. Sasaran | work_program_targets (kpi_name, target_metric, evaluation_frequency) | Menyusun tabel matriks kegiatan pokok vs target terukur tahun berjalan. |
| Bab VII. Jadwal Pelaksanaan (12 Bln) | activity_schedule (month_1 .. month_12, pic_structural_role) | Merender tabel Gantt Chart 12 bulan (Januari–Desember) lengkap dengan kolom PJ struktural. |
| Bab VIII. Rencana Anggaran Biaya | budget_items (budget_mode, item_name, volume, unit_cost, total_cost, coa_code) | Mendukung mode 'Tanpa Biaya Tambahan (Rutin)' atau menghitung otomatis rincian RAB unit. |
| Bab IX. Evaluasi & Pelaporan | monitoring_rules (monthly_review_date, quarterly_rtm_schedule) | Menetapkan jadwal evaluasi bulanan (tgl 5) dan triwulanan (RTM) berjenjang ke Direktur Utama. |
| Bab X. Pencatatan & Pelaporan | evidence_vault_templates (sensus_form, ikp_form, rca_form, uang_checklist) | Menghubungkan setiap kegiatan dengan formulir digital ARima dan bukti UANG (Undangan, Absensi, Materi, Notulensi). |
| Bab XI. Penutup & Pengesahan | structural_approvers (drafter_unit, reviewer_inst, reviewer_kabid, direktur_utama) | Menampilkan blok tanda tangan berjenjang tanpa komite hingga penetapan resmi oleh Direktur Utama. |

BAB 6. RANCANGAN WIREFRAME ANTARMUKA (UI) FORM RENCANA KERJA UNIT LEVEL 4
Tata letak layar Form Rencana Kerja Operasional Unit (Level 4) dirancang responsif (desktop & tablet) dengan 3 zona kerja agar Kepala Bangsal/Unit dan PIC Data dapat menyusun rencana operasional secara ringkas tanpa mengulang narasi makro:
| ZONA 1: BILAH NAVIGASI, MENU HAK AKSES (KANAN ATAS) & CASCADING DROPDOWN UNIT (#1E3A5F) / Level 1: [Direktur Utama v] -> Level 2: [Bid. Yanmed & Kep v] -> Level 3: [IRNA v] -> Level 4: [Bangsal Penyakit Dalam (Melati) v]  |  Menu Akses/Unit: [RK-Unit (Level 4) v]  |  Tahun: [2027 v] |
| ZONA 2A: PANEL KIRI (28%) / KEPATUHAN STARKES & INHERIT / • Filter Dokumen: /   [Semua / Regulasi / SPO v] / • Program Induk Diwarisi: /   PRG-RS-2027-01 & PRG-INST-IRNA / • EP STARKES Terkait: /   PP 1 EP 1–2; MRMIK 5 EP 2; /   PMKP 4 EP 2; PMKP 5 EP 2 / • Regulasi & SPO Acuan: /   - SK Asesmen Pasien /   - SPO Asesmen Awal <= 24j / • Checklist Bukti (UANG): /   [x] Undangan  [x] Absensi /   [ ] Materi    [ ] Notulensi | ZONA 2B: AREA FORM UTAMA (72% — Stepper 3 Tab: [1. Data & Insiden] | [2. USG & IMUT] | [3. Kegiatan & RAB]) / [BLOK A — DATA TERVALIDASI & REKAP INSIDEN OTOMATIS] / • Capaian Tervalidasi (PMKP 5): 79,00% (Akurasi sampel acak: 96,67% -> TERVALIDASI) / • Rekap Insiden 2026: 14 kasus (8 KNC, 4 KTC, 2 KPC) | Rata-rata lapor: 18 jam /  / [BLOK B — PRIORITAS MASALAH (USG OTOMATIS) & PENETAPAN IMUT] / • Masalah #1: Keterlambatan asesmen awal keperawatan > 24 jam  |  U:[5] S:[5] G:[4] => Skor USG: 14 (Rank 1) / • Jenis IMUT: [IMP-Unit v]  |  Judul: Kelengkapan asesmen awal keperawatan <= 24 jam / • Target 2027: TW I [88%]  |  TW II [94%]  |  TW III [98%]  |  TW IV [100%] /  / [BLOK C — KEGIATAN UNIT, JADWAL 12 BULAN & OPSI ANGGARAN] / • Rincian Kegiatan: Digitalisasi checklist asesmen bedside ARima & audit harian pergantian shift / • Jadwal 2027: [x]J [x]F [x]M [ ]A [ ]M [ ]J [ ]J [ ]A [ ]S [ ]O [ ]N [ ]D  |  PJ: Kepala Bangsal Melati / • Opsi Anggaran: ( ) Tanpa Biaya Tambahan (Rutin)   (*) Usulan RAB Unit: [2 Tablet + Bracket = Rp 9.000.000] |
| KONTROL VALIDASI (GATEKEEPING): Tombol 'Ajukan' aktif otomatis jika data berstatus TERVALIDASI, skor USG terisi, dan tidak ada indikator Merah 2 bulan berturut-turut tanpa dokumen RCA / 5-Why serta Rencana Tindak Lanjut (Tahap 7). |
| ZONA 3 (BILAH AKSI):   [ Simpan Draft ]    [ Ajukan ke Kepala Instalasi ]    [ Ekspor Lembar RK-UNIT (.docx) ] |

Bab 8 Regulasi dan dokumen rekaman/ bukti kegiatan
DAFTAR DOKUMEN REGULASI, PANDUAN, SPO, DAN REKAMAN BANGSAL RAWAT INAP
(Acuan Telusur Akreditasi Rumah Sakit & Integrasi Siklus ARima)
I. PRINSIP PENGELOLAAN DOKUMEN DI BANGSAL RAWAT INAP
Ketersediaan & Aksesibilitas: Seluruh regulasi, panduan, dan SPO yang relevan wajib tersedia di ruang perawatan (baik cetak terkelola maupun akses digital/SIMRS yang terkendali) dan mudah diakses oleh seluruh staf pada setiap shift.
Pengendalian Dokumen: Dokumen menggunakan versi/edisi yang berlaku, memiliki pengesahan resmi (SK/kebijakan/pimpinan/komite terkait), serta menggantikan dokumen lama yang ditarik/diarsipkan agar tidak terjadi penggunaan aturan usang.
Keterkaitan dengan Siklus ARima (Tahap 1–8):
Regulasi, Panduan, & SPO menjadi acuan standar kepatuhan proses, dasar gap analysis terhadap Elemen Penilaian (EP) standar akreditasi rumah sakit, serta materi pembakuan/revisi saat melakukan perbaikan (RCA / 5-Why / RTL / CAPA).
Rekaman / Bukti Pelaksanaan menjadi sumber data operasional, mutu, insiden, SDM, sarana-prasarana, risiko, dan umpan balik pasien pada Tahap 1–3, bahan analisis masalah pada Tahap 4–6, serta bukti telusur (Evidence Vault) pada Tahap 7–8.
II. DOKUMEN REGULASI (KEBIJAKAN / SK & PROGRAM)
Dokumen regulasi menetapkan kewenangan, struktur, dan arah kebijakan pelayanan di bangsal rawat inap:
SK / Kebijakan Penetapan & Pengorganisasian Bangsal:
SK penetapan ruang/bangsal rawat inap, struktur organisasi unit, dan uraian tugas, wewenang, serta tanggung jawab (Kepala Ruang/Bangsal, Ketua Tim/perawat penanggung jawab asuhan, perawat pelaksana, pekarya/tenaga penunjang, dan koordinator mutu/keselamatan pasien unit).
Kebijakan jam berkunjung, tata tertib ruang rawat, serta pengaturan shift dinas dan pelimpahan tugas/kewenangan.
Kebijakan SDM, Kompetensi, & Kredensial di Unit:
Kebijakan kualifikasi ketenagaan, rincian kewenangan klinis (RKK) / penugasan klinis perawat/bidan sesuai jenjang klinis (PK I–V) dan kompetensi.
Kebijakan orientasi pegawai baru/staf pindahan/mahasiswa praktik serta kewajiban pelatihan dasar/wajib (BHD, PPI, K3RS, patient safety, dan kompetensi klinis sesuai karakteristik bangsal).
Kebijakan Mutu, Keselamatan Pasien, PPI, & MFK:
Kebijakan pelaksanaan program Peningkatan Mutu dan Keselamatan Pasien (PMKP), penetapan indikator mutu unit (IMP-Unit), dan sistem pelaporan insiden keselamatan pasien (KPCS, KNC, KTC, KTD, dan Kejadian Sentinel) serta prinsip just culture.
Kebijakan Pencegahan dan Pengendalian Infeksi (PPI), kewaspadaan standar/berbasis transmisi, serta manajemen fasilitas dan keselamatan (MFK), K3, pengelolaan B3/limbah, dan kesiapsiagaan darurat di ruang perawatan.
Program Kerja Bangsal Rawat Inap:
Program kerja tahunan bangsal rawat inap yang memuat analisis situasi/data dasar, prioritas masalah, sasaran & target indikator, rincian kegiatan, jadwal 12 bulan, penanggung jawab, dan Rencana Anggaran Biaya (RAB).
III. PANDUAN / PEDOMAN PELAYANAN & ASUHAN DI BANGSAL
Panduan/pedoman menguraikan kerangka kerja dan prinsip pelaksanaan layanan serta keselamatan di ruang rawat:
Pedoman / Panduan Pelayanan Rawat Inap & Asuhan Klinis:
Pedoman pengorganisasian dan pedoman pelayanan rawat inap.
Panduan / Standar Asuhan Keperawatan (SAK), Panduan Praktik Klinis (PPK), dan Clinical Pathway (CP) sesuai 10 kasus/diagnosis terbanyak atau kekhususan bangsal (penyakit dalam, bedah, anak, maternitas, isolasi, dll.).
Panduan asesmen dan re-asesmen pasien, manajemen nyeri, pemenuhan kebutuhan nutrisi/cairan, serta pemantauan tanda bahaya/perburukan kondisi pasien.
Panduan Hak Pasien, Komunikasi, & Pemulangan:
Panduan pemenuhan hak pasien dan keluarga (HPK), privasi, kerahasiaan informasi medis, serta persetujuan tindakan (informed consent).
Panduan komunikasi efektif antar-PPA dan antar-shift (SBAR / TBAK / handover), edukasi pasien & keluarga, serta perencanaan pemulangan (discharge planning) dan rujukan.
Panduan Pengelolaan Obat, Mutu, PPI, & MFK:
Panduan pengelolaan obat di ruang rawat, termasuk obat high-alert, elektrolit konsentrat, dan obat look-alike sound-alike (LASA).
Panduan pengukuran, validasi, dan analisis indikator mutu serta pelaporan dan investigasi insiden keselamatan pasien.
Panduan PPI (hand hygiene, APD, isolasi/kohort, pencegahan infeksi terkait pemasangan alat/tindakan), pengelolaan B3 & limbah medis, serta keselamatan/keamanan fasilitas dan tanggap darurat.
IV. STANDAR PROSEDUR OPERASIONAL (SPO) DI BANGSAL RAWAT INAP
SPO memuat langkah-langkah kerja terstandar yang harus dipatuhi pelaksana di lapangan:
A. SPO Alur Pasien & Administrasi Rawat Inap
Penerimaan pasien baru masuk rawat inap (dari IGD, rawat jalan/poli, ruang lain, atau rujukan) dan orientasi lingkungan/aturan bangsal kepada pasien & keluarga.
Pemberian informasi hak dan kewajiban pasien/keluarga serta pendampingan/pelaksanaan persetujuan tindakan (informed consent).
Transfer pasien antar-ruang (termasuk ke ICU/HCU/ruang tindakan), rujukan keluar rumah sakit, dan pemulangan pasien / edukasi pulang.
B. SPO Sasaran Keselamatan Pasien (SKP) & Asuhan Keperawatan
Identifikasi pasien secara tepat (menggunakan minimal dua identitas, tanpa nomor kamar/tempat tidur) sebelum pemberian obat, transfusi darah/produk darah, pengambilan spesimen, tindakan/prosedur, atau penyerahan bayi/pasien.
Pelaksanaan komunikasi efektif (SBAR / TBAK) saat serah terima tugas antar-shift, transfer pasien, dan pelaporan nilai kritis/kondisi darurat kepada DPJP/dokter jaga.
Pengelolaan obat high-alert dan elektrolit konsentrat (pelabelan, penyimpanan terpisah/terkunci, double check sebelum pemberian) serta keamanan pemberian obat/terapi intravena.
Skrining dan pencegahan risiko jatuh pada pasien rawat inap (asesmen awal, re-asesmen, pemasangan penanda/gelang risiko, dan intervensi pencegahan jatuh).
Asesmen awal dan re-asesmen keperawatan, pengkajian dan manajemen nyeri, pemantauan tanda vital & tanda perburukan klinis, serta tindakan keperawatan rutin/khusus sesuai kebutuhan pasien dan Clinical Pathway.
C. SPO PPI, Keselamatan Kerja (K3), B3, & MFK
Kebersihan tangan (hand hygiene 6 langkah sesuai 5 momen), penggunaan dan pelepasan Alat Pelindung Diri (APD), serta penempatan pasien isolasi/kohort.
Bundle pencegahan infeksi (seperti pencegahan ISK terkait kateter urin, ILO terkait luka operasi, atau VAP/IADP bila relevan dengan kasus bangsal).
Pelaporan insiden keselamatan pasien (KPCS, KNC, KTC, KTD, dan Sentinel) serta pelaporan kecelakaan kerja/pajanan infeksius (seperti tertusuk jarum/percikan cairan tubuh).
Pemilahan, penyimpanan sementara, dan penyerahan limbah infeksius/B3 serta benda tajam (safety box), serta prosedur evakuasi/tanggap darurat kebakaran, kegagalan utilitas (listrik/oksigen/air), dan keamanan ruang rawat.
D. SPO Logistik, Alat Kesehatan, & Mutu Unit
Pemeriksaan fungsi harian/berkala alat medis & keperawatan (seperti infusion pump, syringe pump, bedside monitor, oksigen, bed pasien, nurse call) dan pelaporan alat rusak/kebutuhan kalibrasi.
Pengelolaan stok, masa kedaluwarsa, penyimpanan, dan pemakaian BMHP/BHP serta linen di bangsal.
Pengumpulan data, validasi data, pencatatan capaian indikator mutu unit, serta penanganan keluhan/komplain pasien dan keluarga.
V. REKAMAN / BUKTI PELAKSANAAN DAN EVALUASI DI BANGSAL
Rekaman merupakan bukti tertulis/tercatat yang membuktikan bahwa kebijakan, panduan, dan SPO dijalankan serta dipantau secara berkala:
1. Rekaman Asuhan Klinis & Rekam Medis
Asesmen awal keperawatan, re-asesmen, rencana asuhan keperawatan, dan Catatan Perkembangan Pasien Terintegrasi (CPPT).
Catatan pemberian obat/cairan, pemantauan tanda vital & balance cairan, formulir skrining risiko jatuh & nyeri, serta catatan edukasi pasien/keluarga.
Ringkasan pasien pulang (discharge summary) / rencana pemulangan dan formulir informed consent / transfer pasien.
2. Rekaman Mutu, Keselamatan Pasien, & PPI
Lembar/form pengumpulan data numerator & denominator indikator mutu (INM, IMP-RS, IMP-Unit), Berita Acara / lembar validasi data, grafik/rekap capaian bulanan/triwulanan, dan story board / papan informasi mutu di ruang rawat.
Log/formulir laporan insiden keselamatan pasien (KPCS, KNC, KTC, KTD, Sentinel), dokumen investigasi sederhana atau Root Cause Analysis (RCA) / 5-Why, serta matriks Rencana Tindak Lanjut (RTL / CAPA) dan pemantauannya.
Catatan surveilans PPI, log/ceklis kepatuhan hand hygiene & bundle infeksi, serta Risk Register bangsal dan rekap pemantauannya.
3. Rekaman Operasional, SDM, Sarpras, & Umpan Balik
Sensus harian rawat inap serta rekap indikator utilisasi tempat tidur (BOR, AvLOS, TOI, BTO) dan rekap 10 diagnosis/kasus terbanyak serta tingkat ketergantungan pasien.
Jadwal dinas/shift dan rekap beban kerja/rasio tenaga per shift, daftar SDM unit beserta kualifikasi/jenjang klinis/pelatihan/kredensial, serta bukti orientasi staf baru/mahasiswa praktik.
Buku/log inventaris alat kesehatan, ceklis fungsi alat & nurse call, log stok BMHP/obat/linen, serta log pengelolaan B3/limbah dan laporan kerusakan/pemeliharaan fasilitas/MFK.
Undangan, daftar hadir, dan notulen rapat (rapat rutin/serah terima shift, rapat bulanan/triwulanan unit, sosialisasi regulasi/SPO, pembahasan hasil audit/mutu/insiden), rekap survei kepuasan & penanganan keluhan/komplain pasien, serta laporan evaluasi program kerja & RTL.
VI. MATRIKS RINGKAS KETERKAITAN DOKUMEN DENGAN TAHAP ARIMA
| Kelompok Dokumen | Peran Utama di Bangsal | Keterkaitan dengan Tahap Alur ARima |
| Regulasi (SK / Kebijakan / Program) | Menetapkan struktur, kewenangan, arah kebijakan, dan sasaran/RAB program unit | Menjadi acuan pada Tahap 1 (kebijakan pimpinan), Tahap 5 (gap analysis EP), & Tahap 7 (penyusunan Program Kerja/Renop & RAB) |
| Panduan / Pedoman | Memberikan kerangka prinsip asuhan klinis, keselamatan pasien, PPI, MFK, & mutu | Menjadi rujukan standar mutu & praktik terbaik pada Tahap 3 (benchmarking), Tahap 5–6 (gap analysis & profil indikator), & Tahap 8 (pembakuan/revisi perbaikan) |
| SPO (Prosedur Kerja) | Menstandarkan langkah tindakan klinis, alur pasien, keselamatan, & pengelolaan unit | Menjadi dasar pengukuran kepatuhan prosedur (Tahap 1 & 3), analisis akar masalah sistemik (Tahap 4 & 8), & perbaikan proses (Tahap 7–8) |
| Rekaman / Bukti Pelaksanaan | Membuktikan implementasi, capaian kinerja, kejadian/risiko, & tindak lanjut unit | Menjadi sumber data utama (Tahap 1–3), dasar prioritas & indikator (Tahap 4–6), realisasi bulanan (Tahap 8), & bukti telusur Evidence Vault (Tahap 8) |

Master Kamus Indikator
1. Kelengkapan Asesmen Awal Keperawatan <= 24 Jam (IMP-Unit)
Kode / Jenis Indikator: IMP-Unit (Indikator Mutu Prioritas Unit)
Unit / Hierarki Cascading: L1: Direktur Utama -> L2: Bidang Pelayanan Medis & Keperawatan -> L3: Instalasi Rawat Inap (IRNA) -> L4: Bangsal Penyakit Dalam (Melati)
Rujukan Regulasi / Dokumen: STARKES v5.0; Pedoman Pelayanan Rawat Inap & Asuhan Klinis (SAK/PPK/CP) — PND-YAN/004/RS-MNS • PAP 1-2 • SKP 1-6 (asesmen/re-asesmen, nyeri & deteksi perburukan)
Definisi Operasional: Kelengkapan pengisian seluruh item asesmen awal keperawatan pasien rawat inap di Bangsal Penyakit Dalam (Melati) secara akurat dan terdokumentasi dalam rekam medis dalam waktu maksimal 24 jam sejak pasien masuk/diterima di ruang rawat inap.
Tujuan: Menjamin identifikasi masalah keperawatan, risiko jatuh, status nyeri, dan deteksi dini perburukan kondisi pasien sejak awal perawatan.
Numerator (Pembilang): Jumlah pasien rawat inap di Bangsal Penyakit Dalam (Melati) yang asesmen awal keperawatannya terisi lengkap dalam <= 24 jam pada periode pengukuran.
Denominator (Penyebut): Jumlah seluruh pasien rawat inap yang masuk ke Bangsal Penyakit Dalam (Melati) pada periode pengukuran yang sama.
Formula / Rumus Perhitungan: (Jumlah asesmen awal keperawatan lengkap <= 24 jam / Jumlah total pasien masuk rawat inap) x 100%
Standar / Target:
Capalan 2026: 79,00%
Target 2027: 100% (bertahap: TW I 88%, TW II 94%, TW III 98%, TW IV 100%)
Sumber Data: Rekam Medis / Electronic Medical Record (EMR) rawat inap Bangsal Penyakit Dalam (Melati).
Frekuensi Pengumpulan & Pelaporan: Bulanan / Triwulanan (sesuai siklus pelaporan unit & Rencana Kerja Unit / RK-UNIT).
Penanggung Jawab / PIC: Kepala Ruang / Penanggung Jawab Mutu Bangsal Penyakit Dalam (Melati) di bawah koordinasi Bidang Pelayanan Medis & Keperawatan.
2. Kepatuhan Kebersihan Tangan (Hand Hygiene) (INM)
Kode / Jenis Indikator: INM (Indikator Nasional Mutu)
Unit / Hierarki Cascading: L1: Direktur Utama -> L2: Bidang Pelayanan Medis & Keperawatan -> L3: Instalasi Rawat Inap (IRNA) -> L4: Bangsal Penyakit Dalam (Melati)
Rujukan Regulasi / Dokumen: STARKES v5.0; Pedoman Pencegahan dan Pengendalian Infeksi (PPI) & standar nasional kebersihan tangan (5 Moments).
Definisi Operasional: Kepatuhan pemberi pelayanan (PPA / petugas kesehatan) di Bangsal Penyakit Dalam (Melati) dalam melakukan kebersihan tangan menggunakan sabun dan air mengalir atau handrub berbasis alkohol sesuai 5 momen dan 6 langkah kebersihan tangan pada setiap peluang yang terobservasi.
Tujuan: Menurunkan risiko Healthcare-Associated Infections (HAIs) dan penularan mikroorganisme patogen antar pasien maupun petugas.
Numerator (Pembilang): Jumlah tindakan kebersihan tangan yang dilakukan sesuai indikasi/5 momen pada peluang yang terobservasi di Bangsal Penyakit Dalam (Melati).
Denominator (Penyebut): Jumlah seluruh peluang kebersihan tangan yang seharusnya dilakukan oleh petugas terobservasi di Bangsal Penyakit Dalam (Melati).
Formula / Rumus Perhitungan: (Jumlah tindakan kebersihan tangan sesuai peluang / Jumlah total peluang kebersihan tangan terobservasi) x 100%
Standar / Target:
Capalan 2026: 86,50%
Target 2027: 100% (Standar Nasional)
Sumber Data: Formulir / lembar observasi audit kepatuhan kebersihan tangan di Bangsal Penyakit Dalam (Melati).
Frekuensi Pengumpulan & Pelaporan: Bulanan / Triwulanan.
Penanggung Jawab / PIC: IPCN / IPCLN unit & Kepala Ruang Bangsal Penyakit Dalam (Melati).
3. Ketepatan Identifikasi Pasien Sebelum Tindakan / Pemberian Obat (IMP-RS)
Kode / Jenis Indikator: IMP-RS (Indikator Mutu Prioritas Rumah Sakit)
Unit / Hierarki Cascading: L1: Direktur Utama -> L2: Bidang Pelayanan Medis & Keperawatan -> L3: Instalasi Rawat Inap (IRNA) -> L4: Bangsal Penyakit Dalam (Melati)
Rujukan Regulasi / Dokumen: STARKES v5.0; Sasaran Keselamatan Pasien (SKP 1-6) & Pedoman Pelayanan Rawat Inap (PND-YAN/004/RS-MNS).
Definisi Operasional: Kepatuhan petugas klinis di Bangsal Penyakit Dalam (Melati) dalam melakukan verifikasi identitas pasien menggunakan minimal dua identitas yang valid (misalnya nama lengkap dan tanggal lahir atau nomor rekam medis, dicocokkan dengan gelang identitas/rekam medis) secara aktif sebelum melakukan tindakan medis/keperawatan, pemberian obat, pengambilan spesimen, atau prosedur lainnya.
Tujuan: Mencegah terjadinya kesalahan identifikasi pasien yang dapat berakibat fatal pada pemberian terapi, obat, maupun tindakan klinis.
Numerator (Pembilang): Jumlah tindakan/pemberian obat yang terobservasi telah dilakukan identifikasi pasien secara tepat di Bangsal Penyakit Dalam (Melati).
Denominator (Penyebut): Jumlah seluruh tindakan/pemberian obat yang terobservasi di Bangsal Penyakit Dalam (Melati) pada periode pengukuran.
Formula / Rumus Perhitungan: (Jumlah tindakan/pemberian obat dengan identifikasi tepat / Jumlah total tindakan/pemberian obat terobservasi) x 100%
Standar / Target:
Capalan 2026: 93,00%
Target 2027: 100%
Sumber Data: Lembar observasi keselamatan pasien / audit kepatuhan identifikasi di Bangsal Penyakit Dalam (Melati).
Frekuensi Pengumpulan & Pelaporan: Bulanan / Triwulanan.
Penanggung Jawab / PIC: Kepala Ruang / Tim Keselamatan Pasien unit Bangsal Penyakit Dalam (Melati).
4. Kepatuhan Komunikasi Efektif SBAR Antar-Shift (IMP-Unit)
Kode / Jenis Indikator: IMP-Unit (Indikator Mutu Prioritas Unit)
Unit / Hierarki Cascading: L1: Direktur Utama -> L2: Bidang Pelayanan Medis & Keperawatan -> L3: Instalasi Rawat Inap (IRNA) -> L4: Bangsal Penyakit Dalam (Melati)
Rujukan Regulasi / Dokumen: STARKES v5.0; Sasaran Keselamatan Pasien (SKP) & Pedoman Pelayanan Rawat Inap (PND-YAN/004/RS-MNS).
Definisi Operasional: Pelaksanaan serah terima (operan/handover) informasi kondisi klinis pasien antar-shift perawat/tim jaga di Bangsal Penyakit Dalam (Melati) secara terstruktur menggunakan metode SBAR (Situation, Background, Assessment, Recommendation) dan terdokumentasi dengan lengkap.
Tujuan: Menjamin kesinambungan asuhan keperawatan dan keakuratan transfer informasi kritis pasien antar pergantian shift.
Numerator (Pembilang): Jumlah pergantian shift / serah terima pasien di Bangsal Penyakit Dalam (Melati) yang menerapkan komunikasi SBAR lengkap dan terdokumentasi sesuai standar.
Denominator (Penyebut): Jumlah seluruh pergantian shift / serah terima pasien yang diobservasi/diaudit di Bangsal Penyakit Dalam (Melati).
Formula / Rumus Perhitungan: (Jumlah serah terima antar-shift dengan SBAR lengkap / Jumlah total serah terima antar-shift terobservasi) x 100%
Standar / Target:
Capalan 2026: 84,00%
Target 2027: 95%
Sumber Data: Catatan serah terima shift (operan) / rekam medis / lembar observasi SBAR Bangsal Penyakit Dalam (Melati).
Frekuensi Pengumpulan & Pelaporan: Bulanan / Triwulanan.
Penanggung Jawab / PIC: Kepala Ruang & Katim / Perawat Penanggung Jawab Shift Bangsal Penyakit Dalam (Melati).
5. Ketepatan Pelaporan Insiden Keselamatan Pasien (<= 2x24 Jam) (IMP-Unit)
Kode / Jenis Indikator: IMP-Unit (Indikator Mutu Prioritas Unit)
Unit / Hierarki Cascading: L1: Direktur Utama -> L2: Bidang Pelayanan Medis & Keperawatan -> L3: Instalasi Rawat Inap (IRNA) -> L4: Bangsal Penyakit Dalam (Melati)
Rujukan Regulasi / Dokumen: STARKES v5.0; Pedoman Keselamatan Pasien & Manajemen Risiko (struktur ramping tanpa komite sesuai regulasi terbaru).
Definisi Operasional: Ketepatan waktu pelaporan setiap insiden keselamatan pasien (Kejadian Tidak Diharapkan / KTD, Kejadian Nyaris Cedera / KNC, Kejadian Tidak Cedera / KTC, Kondisi Potensial Cedera / KPC) yang terjadi di Bangsal Penyakit Dalam (Melati) kepada unit pengelola mutu/risiko rumah sakit dalam batas waktu maksimal 2 x 24 jam (48 jam) sejak insiden diketahui.
Tujuan: Memastikan percepatan investigasi, analisis akar masalah (RCA/investigasi sederhana), dan tindak lanjut perbaikan sistem agar insiden berulang dapat dicegah.
Numerator (Pembilang): Jumlah insiden keselamatan pasien di Bangsal Penyakit Dalam (Melati) yang dilaporkan tepat waktu dalam <= 2 x 24 jam sejak kejadian diketahui.
Denominator (Penyebut): Jumlah seluruh insiden keselamatan pasien yang terjadi/ditemukan di Bangsal Penyakit Dalam (Melati) pada periode yang sama (jika tidak ada insiden, dicatat sesuai ketentuan pelaporan nihil/0 kejadian).
Formula / Rumus Perhitungan: (Jumlah insiden dilaporkan <= 2x24 jam / Jumlah total insiden keselamatan pasien) x 100%
Standar / Target:
Capalan 2026: 92,86%
Target 2027: 100%
Sumber Data: Formulir / sistem pelaporan Insiden Keselamatan Pasien (IKP) dan logbook insiden Bangsal Penyakit Dalam (Melati).
Frekuensi Pengumpulan & Pelaporan: Setiap kejadian (maksimal <= 2x24 jam) dan direkapitulasi bulanan/triwulanan.
Penanggung Jawab / PIC: Kepala Ruang Bangsal Penyakit Dalam (Melati) berkoordinasi dengan unit pengelola mutu/risiko rumah sakit.
Ringkasan Perbandingan Indikator 1–5 (Bangsal Penyakit Dalam - Melati)
| No | Jenis & Judul Indikator | Capalan 2026 | Target 2027 | Fokus Utama |
| 1 | IMP-Unit: Kelengkapan Asesmen Awal Keperawatan <= 24 Jam | 79,00% | 100% (TW I 88% s.d. TW IV 100%) | Ketepatan & kelengkapan asesmen awal |
| 2 | INM: Kepatuhan Kebersihan Tangan (Hand Hygiene) | 86,50% | 100% (Standar Nasional) | Pencegahan infeksi (PPI / 5 Moments) |
| 3 | IMP-RS: Ketepatan Identifikasi Pasien Sebelum Tindakan / Pemberian Obat | 93,00% | 100% | Keamanan identifikasi (SKP) |
| 4 | IMP-Unit: Kepatuhan Komunikasi Efektif SBAR Antar-Shift | 84,00% | 95% | Keakuratan handover / operan shift |
| 5 | IMP-Unit: Ketepatan Pelaporan Insiden Keselamatan Pasien (<= 2x24 Jam) | 92,86% | 100% | Kecepatan pelaporan & respons insiden |

## Instrument survey pelanggan
INSTRUMEN SURVEI KEPUASAN PASIEN / KELUARGA
Bangsal Perawatan Rawat Inap (Skala Penilaian 1 - 5)
A. Identitas Responden & Kunjungan Rawat Inap
| Nama Pasien / Responden | : ................................................ | Ruang / Bangsal Rawat Inap | : ................................................ |
| Hubungan dengan Pasien | : [  ] Pasien   [  ] Keluarga | Kelas Perawatan | : [  ] VIP/I   [  ] II   [  ] III |
| Tanggal Pengisian | : ....... / ....... / 2026 | Lama Dirawat | : ....... Hari |
| Jenis Pembiayaan | : [  ] BPJS   [  ] Asuransi   [  ] Umum | Nomor Rekam Medis (Opsional) | : ................................................ |

B. Petunjuk Pengisian & Skala Penilaian (1 - 5)
Berilah tanda centang (v) atau silang (x) pada kolom angka 1 sampai 5 yang paling sesuai dengan pengalaman pelayanan yang Anda atau keluarga terima selama dirawat di bangsal rawat inap ini:
| 1 - Sangat Tidak Puas | 2 - Kurang Puas | 3 - Cukup Puas | 4 - Puas | 5 - Sangat Puas |
| Layanan tidak sesuai harapan atau menghambat kenyamanan. | Layanan masih lambat, kurang tepat, atau belum memadai. | Layanan cukup berjalan namun masih perlu peningkatan. | Layanan sesuai harapan, ramah, dan berjalan baik. | Layanan sangat cepat, ramah, empatik, dan melampaui harapan. |

C. Butir Pernyataan Survei Kepuasan
| Kode | Variabel & Butir Pernyataan | 1 | 2 | 3 | 4 | 5 |
| PELAYANAN DOKTER (DPJP & DOKTER JAGA) |
| D1 | Kecepatan Dokter: Dokter melakukan kunjungan (visite) dan merespons keluhan medis secara tepat waktu. | 1 | 2 | 3 | 4 | 5 |
| D2 | Keramahan Dokter: Dokter menyapa dengan sopan, menggunakan bahasa santun, dan bersikap terbuka. | 1 | 2 | 3 | 4 | 5 |
| D3 | Empati Dokter: Dokter mendengarkan keluhan dengan saksama serta menjelaskan kondisi dan terapi dengan jelas. | 1 | 2 | 3 | 4 | 5 |
| PELAYANAN PERAWAT |
| P1 | Kecepatan Perawat: Perawat merespons panggilan (nurse call) dan kebutuhan perawatan dengan cepat dan sigap. | 1 | 2 | 3 | 4 | 5 |
| P2 | Keramahan Perawat: Perawat bersikap ramah, sabar, sopan, dan menjaga privasi saat melakukan tindakan. | 1 | 2 | 3 | 4 | 5 |
| P3 | Empati Perawat: Perawat peka terhadap rasa nyeri/cemas pasien serta mendampingi dengan penuh perhatian. | 1 | 2 | 3 | 4 | 5 |
| PELAYANAN GIZI |
| G1 | Kecepatan Gizi: Makanan/diet disajikan tepat waktu sesuai jadwal makan dan perubahan instruksi diet. | 1 | 2 | 3 | 4 | 5 |
| G2 | Keramahan Gizi: Petugas pengantar makanan/ahli gizi menyapa dengan ramah dan sopan saat berinteraksi. | 1 | 2 | 3 | 4 | 5 |
| G3 | Empati Gizi: Menu/diet memperhatikan kondisi medis, alergi/pantangan, serta selera makan pasien. | 1 | 2 | 3 | 4 | 5 |
| FASILITAS RUANG RAWAT INAP |
| F1 | Kenyamanan Ruang: Suhu/ventilasi, pencahayaan, dan ketenangan ruang rawat mendukung istirahat pasien. | 1 | 2 | 3 | 4 | 5 |
| F2 | Kelengkapan Fasilitas: Tempat tidur, bel panggil, kamar mandi/WC, air bersih, dan tirai tersedia serta berfungsi baik. | 1 | 2 | 3 | 4 | 5 |
| F3 | Kebersihan Ruang: Ruang perawatan, kamar mandi, linen, dan area sekitar bersih, rapi, dan bebas bau. | 1 | 2 | 3 | 4 | 5 |
| VARIABEL TAMBAHAN (KOORDINASI, KESELAMATAN, ADMINISTRASI & KEPUASAN UMUM) |
| T1 | Koordinasi Antar-Profesi: Informasi tindakan, jadwal pemeriksaan, obat, dan rencana pulang selaras dan jelas. | 1 | 2 | 3 | 4 | 5 |
| T2 | Keselamatan Pasien: Petugas menerapkan keselamatan (cek identitas, pengaman tempat tidur, kebersihan tangan). | 1 | 2 | 3 | 4 | 5 |
| T3 | Administrasi & Pembiayaan: Alur administrasi rawat inap, pembiayaan/penjaminan, dan kepulangan jelas serta tertib. | 1 | 2 | 3 | 4 | 5 |
| T4 | Kepuasan Menyeluruh: Secara keseluruhan, saya puas dengan layanan rawat inap ini dan bersedia merekomendasikannya. | 1 | 2 | 3 | 4 | 5 |

D. Saran & Masukan Perbaikan
Hal terbaik yang paling dirasakan selama dirawat di bangsal ini:
__________________________________________________________________________________________
__________________________________________________________________________________________
Saran atau bagian pelayanan/fasilitas yang perlu segera diperbaiki:
__________________________________________________________________________________________
__________________________________________________________________________________________
Terima kasih atas waktu dan masukan Anda demi peningkatan mutu pelayanan rawat inap.