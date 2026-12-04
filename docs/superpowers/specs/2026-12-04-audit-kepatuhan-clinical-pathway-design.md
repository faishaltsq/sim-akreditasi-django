# Audit Kepatuhan Clinical Pathway (Instrumen 2): analisis dan rancangan

Tanggal: 2026-12-04 (revisi 2 setelah telaah referensi). Sumber: berkas pengguna `instrumen audit.docx` (Instrumen 2, "Lembar Audit Kepatuhan Clinical Pathway, data objektif rekam medis").
Penelitian: "Optimalisasi Manajemen Risiko Operasional Melalui Implementasi Clinical Pathway Terintegrasi Standar Akreditasi".

Aturan isi: celah diisi **hanya dari referensi yang bisa ditautkan** (bagian 8). Angka yang tidak ditemukan di referensi dibiarkan kosong dan wajib diisi Komite Medik atau Keuangan. Tidak ada angka karangan.

## 1. Isi instrumen sebagaimana adanya

- Telaah rekam medis rawat inap, 5 diagnosis, n = 124: SC non-komplikasi 36, stroke iskemik 26, DBD 23, apendisitis akut 21, DM tipe II 18. Jumlahnya 124 (cocok).
- Header kasus: kode sampel, no. RM, diagnosis, ruang, tanggal masuk dan keluar, total LOS.
- 6 komponen, tiap komponen Sesuai (1) atau Tidak (0), ditambah kolom catatan variansi: (1) asesmen awal dan kriteria masuk, (2) pemeriksaan penunjang, (3) jenis dan dosis obat, (4) asuhan keperawatan dan SKP, (5) LOS, (6) variansi biaya.

## 2. Apa kata referensi resmi

| Sumber | Isi yang dipakai |
|---|---|
| PMK 30/2022, profil INM "Kepatuhan terhadap Alur Klinis" (R1) | Numerator: jumlah **pelayanan oleh PPA** yang sesuai CP. Denominator: jumlah seluruh pelayanan PPA pada CP yang diobservasi. Target **≥ 80%**. Eksklusi: pasien pulang atas permintaan sendiri, pasien meninggal, variasi klinis pasien. Sampel: total bila populasi ≤ 30, rumus Slovin bila > 30. Cara ambil: stratified random sampling per CP. Data bulanan, retrospektif dari rekam medis. |
| Kepdirjen Kesehatan Lanjutan HK.02.02/D/2681/2025 (R2) | Kepatuhan penggunaan CP = pasien memakai CP / total pasien dengan diagnosis itu per bulan, target 100%. Kesesuaian pengisian per pasien = (kotak dicentang + kotak tidak dicentang tetapi dijelaskan di kolom variasi) / seluruh kotak. Rerata < 80% wajib ada perbaikan. Kolom variasi mencatat variasi pelayanan, **bukan** variasi pasien (komplikasi, penyakit penyerta). Evaluasi manfaat berupa tren, paling cepat setelah 3 bulan. Menggantikan HK.02.02/D/9737/2023. |
| Bahan KMS Kemenkes (R3) | Varians dapat negatif (LOS memanjang, biaya naik) atau positif (lebih cepat, lebih hemat). Varians positif perlu dipelajari, bukan dihukum. Sebab varians: pasien, petugas, sistem. |
| Kepmenkes 1128/2022 (R4) | Standar akreditasi RS, dasar SKP pada komponen asuhan. |

## 3. Kondisi aplikasi saat ini

| Hal | Temuan |
|---|---|
| Modul audit CP | Tidak ada. |
| INM-08 | Ada di seed (`seed_indikator_mutu_renstra.py`), hasil bulanan di `CatatanIndikator`. Target seed 80% **sesuai PMK 30/2022**. Dasbor strategis `indikator_views.py:34` menulis "≥ 85%": itu target lokal yang lebih ketat dari standar nasional, bukan standar. |
| Penyebut INM-08 di seed | Per kasus ("jumlah kasus dari 5 diagnosis"), sedangkan PMK 30/2022 menghitung per pelayanan PPA. Rencana ini mengisi INM-08 per butir layanan. |
| Data RME | `KunjunganPasien`, `DiagnosisKunjungan`, `BillingItem`, `DischargeRecord` bisa mengisi header otomatis. |
| `KunjunganPasien.lama_rawat` | Selisih 24 jam dibulatkan ke bawah. Tidak sama dengan LOS hari-kalender. |

## 4. Analisis celah instrumen

Tingkat: **A** menghalangi validitas, **B** melemahkan, **C** perapian.

| # | Celah | Tingkat | Perbaikan (acuan) |
|---|---|---|---|
| G1 | Item majemuk (item 2 lab + radiologi, item 3 jenis + dosis + formularium, item 4 asuhan + edukasi + tiga SKP). Satu centang tidak menunjukkan bagian yang gagal. | A | Dipecah jadi sub-kriteria bernomor. Penghitungan per butir sesuai unit "pelayanan oleh PPA" (R1). |
| G2 | Tidak ada acuan CP per diagnosis. | A | Master `JalurKlinis` (versi CP, ICD-10, target LOS bersumber). Judul CP berbasis ICD-10 (R2). |
| G3 | Skor 1/0 per komponen tidak sesuai definisi resmi. Regulasi menghitung per butir layanan, bukan semua-atau-tidak per kasus. | A | Dua ukuran: kepatuhan layanan (R1, untuk INM-08) dan kesesuaian pengisian per pasien (R2, target ≥ 80%). |
| G4 | Tidak ada "Tidak Berlaku". | A | Tiga nilai: Sesuai, Tidak, Tidak Berlaku. |
| G5 | Variasi pasien (komplikasi, penyakit penyerta) dicampur dengan variasi pelayanan. Regulasi mengeluarkannya dari penyebut. | A | Kategori variansi **Pasien** dikeluarkan dari penyebut (R1, R2). Kategori lain (tenaga klinis, sistem RS, administratif, lain) tetap dihitung. Setiap butir "Tidak" wajib berkategori. |
| G6 | Item 5 dan 6 berupa angka tetapi dinilai dengan centang. | A | K5 dihitung dari LOS aktual vs target. K6 dari biaya riil vs tarif acuan. Arah varians dicatat (positif atau negatif, R3). |
| G7 | Tarif paket diperlakukan satu angka per diagnosis. Tarif INA-CBG bergantung pada kode CBG, tingkat keparahan, kelas RS, regional, dan kelas rawat (Permenkes 3/2023, R5). | A | Tarif acuan disimpan **per sampel** (`kode_cbg`, `tarif_acuan`). Tidak ada tarif bawaan. |
| G8 | Dasar n = 124, periode, teknik acak tidak ditulis. | A | Aturan PMK 30/2022: populasi ≤ 30 diambil semua, > 30 memakai Slovin, acak berstrata per CP (R1). Galat Slovin tidak disebut di cuplikan lampiran yang terbaca, jadi dibuat parameter (default 5%) dan **perlu dikonfirmasi**. |
| G9 | Kriteria eksklusi tidak ditulis. | A | Pulang atas permintaan sendiri dan meninggal dikeluarkan (R1). Rujuk tidak disebut di referensi, jadi tidak dikeluarkan. |
| G10 | Tidak ada ukuran pemanfaatan CP (apakah formulir CP dipakai). | B | Kolom `cp_digunakan`. Rekap menampilkan persen pemanfaatan, target 100% (R2). |
| G11 | Tidak ada butir khusus diagnosis. | B | Butir bersumber PNPK, ASHP 2013, ADA (bagian 7) dan setiap butir membawa kolom `acuan`. |
| G12 | Variansi hanya teks bebas, tanpa jembatan ke register risiko. | B | Kategori terstruktur (pasien, tenaga, sistem, administratif, lain), rekap Pareto, tautan ke `risiko_input`. |
| G13 | Tidak ada keandalan antar-auditor. | B | Auditor kedua, kappa Cohen, pita interpretasi Landis dan Koch (R6) dengan catatan bahwa pita itu konvensi, bukan batas empiris. |
| G14 | Metadata kurang (auditor, tanggal audit, penjamin, DPJP, status keluar). | B | Kolom `AuditKepatuhanCP`, sebagian diisi otomatis dari RME. |
| G15 | Tidak ada luaran pasien. | C | Di luar lingkup tahap ini. `status_keluar` dicatat. |
| G16 | No. RM di lembar kerja. | C | Ekspor memakai kode sampel. Tabel dikunci dari PostgREST (RLS). |
| G17 | Butir DBD bersumber PNPK **dewasa**. Kasus anak memakai pedoman lain. Populasi sampel DBD (23) belum diketahui usianya. | C | Butir DBD diberi catatan "dewasa". Komite Medik menetapkan butir anak bila ada. |

## 5. Tujuan, bukan-tujuan

Tujuan: auditor mengisi lembar di aplikasi, dua ukuran dihitung otomatis dan seragam, hasil bulanan mengisi INM-08 sesuai PMK 30/2022, variansi terstruktur siap dibawa ke register risiko.

Bukan-tujuan: mengubah RME rawat inap, isi CP lengkap per hari rawat, bantuan AI, luaran jangka panjang, kuesioner Instrumen 1.

Anti-tujuan: angka klinis atau tarif yang tampak resmi padahal karangan.

## 6. Pendekatan dan keputusan rancangan

Pendekatan: modul baru di app `akreditasi` berawalan `cp_audit_*`, mengikuti pola `risiko_*` dan `logbook_*`. Alternatif (app Django terpisah, atau hanya cetak docx) ditolak karena menambah konfigurasi tanpa manfaat, atau tidak menyelesaikan G3 sampai G7.

Keputusan (semua bersumber referensi kecuali ditandai):
- **Kepatuhan layanan** (INM-08) = jumlah butir Sesuai / jumlah butir berlaku, butir bervariasi Pasien dan Tidak Berlaku keluar dari penyebut. Dihitung dari K1-K5 (K5 = LOS sebagai satu butir; komponen LOS, obat, penunjang disebut definisi KARS lama, R7).
- **Kesesuaian pengisian per pasien** = (Sesuai + Tidak yang dijelaskan) / butir berlaku (R2). Rekap menampilkan rerata dan garis 80%.
- **K6 (biaya)** dilaporkan terpisah sebagai kendali biaya, tidak masuk numerator INM-08, karena definisi INM tidak memuat biaya. Toleransi biaya default **0%** karena tidak ada acuan nasional. Ambang lokal ditetapkan Keuangan.
- **LOS** = selisih tanggal kalender, minimal 1 hari. LOS lebih pendek dari target = varians positif, tetap Sesuai.
- **Eksklusi INM-08**: status keluar APS dan MENINGGAL (R1). Penyebut dan sampel mengikuti.
- **Periode** INM-08 = bulan `tanggal_keluar`.
- **Akses (keputusan saya)**: kelola oleh `_is_manager`. ASESOR hanya baca. Auditor kedua menjawab lewat formulir yang sama.
- **Kasus FINAL terkunci.** Buka kembali hanya manajer dengan alasan, tercatat di `AuditLog`.

## 7. Butir khusus diagnosis (isi gap G11) dan target LOS

Semua butir dengan kolom `acuan` terisi. Isi di bawah adalah ringkasan; teks lengkap ada di data seed.

| Jalur | Butir (acuan) |
|---|---|
| SC dan apendisitis | Antibiotik profilaksis diberikan dalam 60 menit sebelum insisi (ASHP/IDSA/SIS/SHEA 2013, R8). |
| Stroke iskemik | CT-scan kepala tanpa kontras pada dugaan stroke akut, dalam 20 menit pertama untuk kandidat reperfusi. Skrining disfagia sebelum makan, minum, atau obat oral. EKG 12 lead. Gula darah sewaktu di IGD. Rutin rawat inap: profil lipid, GDP, GD2PP (KMK HK.01.07/MENKES/304/2026, R9). |
| DBD (dewasa) | Hb, Ht, trombosit tiap 24 jam. Tiap 12 jam bila Ht naik 5-10% dan trombosit < 100.000. Volume rumatan 1500 + 20 × (BB − 20) ml/24 jam (KMK HK.01.07/MENKES/9845/2020, R10). |
| DM tipe 2 | HbA1c bila belum diperiksa dalam 3 bulan terakhir. Pemantauan glukosa terencana. Tidak memakai insulin sliding scale tunggal. Glukosa < 70 mg/dL ditangani (PNPK DM tipe 2 dan ADA Standards of Care, R11). |

Target LOS (acuan literatur, **bukan** CP rumah sakit, dan perlu ditetapkan Komite Medik):

| Jalur | LOS | Sumber |
|---|---|---|
| SC | 3 hari | Studi CP SC RS Nirmala Suri (LOS ≤ 3 hari). Pembanding: CP RSI NU Demak menetapkan 4 hari (R12). |
| Stroke iskemik | 8 hari | Titik potong ROC tiga RS Indonesia (rentang median 6-9 hari). Ini titik potong penelitian, bukan target CP (R13). |
| DBD | 5 hari | CP DBD RSI NU Demak 2025, RSUP Fatmawati (≤ 5 hari). Pembanding: CP RSUD Koja 6 hari (R14). |
| Apendisitis | 3 hari | Studi CP apendisitis RS Aulia Pekanbaru (≤ 3 hari) (R15). |
| DM tipe 2 | kosong | Tidak ditemukan acuan. Wajib diisi sebelum audit DM bisa difinalkan. |

Tarif acuan tidak diisi. Kode CBG yang muncul di literatur dicatat sebagai petunjuk saja: SC `O-6-10`, DM `E-4-10`, stroke `G-4-13/14/15` (R16, R17). Nominal diambil dari Lampiran Permenkes 3/2023 sesuai kelas RS dan regional pada waktu audit.

## 8. Referensi

- R1 PMK 30/2022 tentang Indikator Nasional Mutu: https://jdih.kemkes.go.id/storage/documents/pdfs/2022permenkes030.pdf
- R2 Kepdirjen Kesehatan Lanjutan HK.02.02/D/2681/2025, Pedoman Alur Klinis di RS: https://keslan.kemkes.go.id/unduhan/fileunduhan1792055492_314960.pdf
- R3 Bahan KMS Kemenkes tentang varians CP: https://kms.kemkes.go.id/contents/1779245812443-3fc205577daf1a4b1a9ed3a764ed9773.pdf
- R4 Kepmenkes HK.01.07/MENKES/1128/2022 (standar akreditasi RS), dirujuk dalam R2.
- R5 Permenkes 3/2023, standar tarif JKN: https://jdih.kemkes.go.id/storage/documents/pdfs/2023permenkes0003.pdf
- R6 Landis dan Koch 1977, Biometrics 33:159-174 (pita 0,00-0,20 sangat rendah, 0,21-0,40 cukup, 0,41-0,60 sedang, 0,61-0,80 kuat, 0,81-1,00 hampir sempurna), dibahas bersama keterbatasannya dalam Sim dan Wright 2005: https://pubmed.ncbi.nlm.nih.gov/15733050/
- R7 Profil KTCP KARS (komponen LOS, obat, penunjang): https://idoc.tips/download/9-ktcp-kepatuhan-terhadap-clinical-pathway-pdf-free.html
- R8 ASHP/IDSA/SIS/SHEA 2013 (Bratzler dkk.), ringkasan: https://deepblue.lib.umich.edu/bitstream/handle/2027.42/140217/sur.2013.9999.pdf
- R9 KMK HK.01.07/MENKES/304/2026, PNPK Stroke: https://jdih.kemkes.go.id/storage/documents/pdfs/KMK%20No.%20HK.01.07-MENKES-304-2026%20ttg%20Pedoman%20Nasional%20Pelayanan%20Klinis%20Tata%20Laksana%20Stroke-signed.pdf
- R10 KMK HK.01.07/MENKES/9845/2020, PNPK Infeksi Dengue Dewasa: https://www.kemkes.go.id/app_asset/file_content_download/17001183546555bf5250af30.46055725.pdf
- R11 PNPK DM tipe 2 (HK.01.07/MENKES/302/2026): http://www.kemkes.go.id/id/pnpk-tatalaksana-diabetes-melitus-tipe-2-dewasa. Kutipan HbA1c 3 bulan dan sliding scale: https://kemkes.go.id/app_asset/file_content_download/17871341206a8580a81dae67.12881423.pdf. ADA: https://pubmed.ncbi.nlm.nih.gov/29222385/
- R12 https://etd.repository.ugm.ac.id/penelitian/detail/277668 dan https://scholarhub.ui.ac.id/cgi/viewcontent.cgi?article=1023&context=arsi
- R13 https://www.atlantis-press.com/article/125984802.pdf
- R14 https://doi.org/10.7454/eki.v11i1.1181, https://lib.ui.ac.id/detail?id=20421677&lokasi=lokal, https://lib.fkm.ui.ac.id/detail?id=132638&lokasi=lokal
- R15 https://journal.universitaspahlawan.ac.id/index.php/jkt/article/view/47177
- R16 https://ijhim.stikesmhk.ac.id/index.php/ojsdata/article/download/103/66/617
- R17 https://journals2.ums.ac.id/index.php/pharmacon/article/download/8551/3833

Keterbatasan: yang terbaca hanya cuplikan beberapa dokumen. Angka 20 menit CT-scan, ambang trombosit, dan rumus cairan diambil dari cuplikan itu dan harus dicocokkan dengan teks lengkap saat Komite Medik menetapkan CP. Rumus Slovin memakai galat 5% sebagai asumsi.

## 9. Keputusan yang hanya bisa dijawab pengguna

1. Galat Slovin: 5% (default), atau nilai yang ditetapkan tim peneliti?
2. Rujuk keluar tidak dikeluarkan dari penyebut (mengikuti PMK 30/2022 apa adanya). Setuju?
3. Siapa yang menetapkan target LOS final (terutama DM tipe 2), tarif acuan, dan butir DBD anak: Komite Medik dan Keuangan?
4. Apakah INM-08 lokal tetap 80% (standar nasional) atau 85% (dasbor strategis)? Rencana ini membaca target dari basis data dan tidak mengubahnya.
