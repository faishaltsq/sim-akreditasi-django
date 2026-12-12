# Desain: Sisa Celah Modul RME Poli Spesialis Bedah v2.3

- Tanggal: 2026-12-12
- Sumber: `Modul_RME_Polispesialis_Bedah_ARIMA_v2.3_Final.docx` (unduhan ulang 2026-12-12). Plan awal ada di `docs/superpowers/plans/2026-12-06-poli-bedah-v23.md`, fase 0–8, sudah di master (PR #14, #16).
- Analisis gap: `docs/analisis/2026-12-12-gap-poli-bedah-v23.md`. Dari 61 butir: 37 sudah, 18 sebagian, 6 belum. Tidak ada bagian besar yang baru dibanding plan 2026-12-06.
- Status: disusun manajer. Celah dokumen diisi sebagai keputusan B1–B14. Keputusan bertanda **[konfirmasi]** dipakai sebagai bawaan dan perlu dikonfirmasi pengguna atau klinisi.

## 1. Maksud

Melengkapi modul Bedah yang sudah aktif di produksi (flag `POLI_BEDAH_WORKFLOW_ENABLED=true`, seed penunjang/tindakan/EP/ICD-9 terpasang) sampai seluruh butir dokumen terpenuhi:
- **Bukti mutu:** indikator unit dan dokumen bukti PAB/PMKP.
- **Pra-bedah:** asesmen pra-bedah sesuai formulir DOC-BED-01.
- **Pusat Berkas:** regulasi eksternal/internal dan SPO poli.
- **Asuhan terstruktur:** SDKI-SLKI-SIKI, IDNT, dan DRP.
- **Penunjang:** nilai rujukan, tren, dan order non-katalog.
- **Keselamatan:** eskalasi nilai kritis, kunci idle, dan draf lokal.
- **Alur lanjutan Langkah 9.**
- **Kerangka shadow billing INA-CBGs.**

## 2. Sasaran dan bukan sasaran

**Sasaran:** setiap butir SEBAGIAN atau BELUM di analisis gap berpindah menjadi SUDAH, atau menjadi "kerangka siap data" bila datanya harus berasal dari RS (tarif CBG, nilai rujukan lab).

**Bukan sasaran:**
- Mengarang data klinis atau tarif: nilai rujukan lab, tarif CBG, daftar LASA RS, dan ambang nilai kritis. Keputusan G6/G12 plan lama tetap berlaku.
- Pekerja latar atau push notifikasi perangkat. Vercel tidak menyediakan pekerja latar, sehingga semua tenggat dihitung saat dibaca.
- Grouper INA-CBGs resmi (E-Klaim). Shadow billing hanya estimasi.

## 3. Batasan

Batasan plan 2026-12-06 tetap berlaku:
- registri poli (`poli_for_pk`), skema `StepField`/`StepSpec`;
- pilihan dikunci tes terhadap docx;
- em dash diganti titik dua;
- RBAC per peran (`tests_bedah_rbac.py`);
- RLS untuk tabel baru;
- tes per aplikasi berurutan dengan `PYTHONUTF8=1`.

Perubahan juga tidak boleh merusak Poli Jantung, karena mesin yang dipakai sama.

## 4. Keputusan pengisi celah

B1. **Indikator mutu unit Bedah (Bab V, 8 indikator).**
- **Seed:** perintah idempoten `seed_indikator_unit_bedah` membuat `IndikatorMutu` jenis IMU untuk unit `POLI-BEDAH`, kode `IMU-POLBED-01` sampai `IMU-POLBED-08`.
- **Profil:** definisi operasional dan sumber data diambil persis dari tabel Bab V.
- **Target:** dokumen menulis target dalam kurung siku sebagai rentang. Sebagai bawaan dipakai batas yang paling minimal. [konfirmasi]

| Kode | Indikator | Target | Arah |
|---|---|---|---|
| 01 | Ketepatan jam buka | 80% | MIN |
| 02 | Waktu tunggu rawat jalan (rerata menit) | 60 menit | MAX, `rate_absolut` × 1 |
| 03 | Kepatuhan identifikasi pasien | 100% | MIN |
| 04 | Kepatuhan informed consent tindakan bedah minor | 100% | MIN |
| 05 | Kelengkapan CPPT dan RM | 80% | MIN |
| 06 | Kebersihan tangan dan PPI | 85% | MIN |
| 07 | KTD/infeksi luka pascatindakan minor | 0 | MAX |
| 08 | Kepuasan pasien rawat jalan | 80% | MIN |

- **Diumpan otomatis** lewat cabang Bedah di `_record_unit_indicators` saat finalisasi kunjungan, dihitung per bulan berjalan:
  - **02:** N = Σ menit `registrasi_selesai_at` sampai CPPT pertama SIGNED, D = jumlah kunjungan selesai.
  - **04:** N = `TindakanBedahPoli` invasif yang asesmen tindakannya `informed_consent=True`, D = semua tindakan invasif. Batasan ini dicatat: belum ada stempel waktu consent terpisah, sehingga "sebelum tindakan" belum dapat dibuktikan.
  - **05:** N = CPPT kunjungan selesai yang terverifikasi DPJP ≤ 24 jam, D = semua CPPT kunjungan itu.
- **Diisi manual bulanan** lewat form `CatatanIndikator` yang sudah ada: indikator 01, 03, 06, 07, dan 08.
- Cabang Jantung dan hasil tesnya tidak boleh berubah.

B2. **Asesmen Pra-Bedah terstruktur (DOC-BED-01).**
- **Model:** `AsesmenPraBedah` dengan relasi 1–1 ke `JadwalOperasi`, berisi persis isian formulir bagian B–D:
  - riwayat operasi/anestesi dan komplikasi;
  - komorbid (multi);
  - status puasa: waktu makan padat terakhir, waktu cairan bening terakhir, dan "memenuhi syarat puasa";
  - GCS E/V/M, jalan napas paten, Mallampati I–IV, gigi palsu/perhiasan;
  - bunyi jantung, suara napas, METs (< 4 atau ≥ 4);
  - riwayat perdarahan, Caprini (kategori Rendah/Sedang/Tinggi, tanpa kalkulator skor karena dokumen hanya memberi kategori);
  - nilai lab ringkas (Hb, leukosit, trombosit, GDS, PT/APTT/INR, Ur/Cr, EKG/Ro/USG teks);
  - ASA I–IV (persis dokumen);
  - kesimpulan (Laik, Laik dengan catatan, Tunda);
  - rencana persiapan;
  - tanda tangan perawat pengkaji dan DPJP (user dan waktu).
- **Usulan status puasa:** dihitung otomatis terhadap rencana jadwal, yaitu cairan jernih ≥ 2 jam dan makanan ringan ≥ 6 jam sesuai pedoman puasa praoperasi ASA. Centang akhir tetap manual. [konfirmasi]
- **PDF:** `_asesmen_pra_bedah` membaca model ini. Bila belum ada, PDF memakai data langkah seperti sekarang dan diberi tanda "Asesmen pra-bedah belum diisi".
- **Surat Pengantar Operasi (DOC-BED-02):** isian yang belum ada di `JadwalOperasi` ditambahkan, yaitu nomor surat otomatis `SPO-BED-{TAHUN}-{NNNN}`, kategori Mayor/Sedang/Minor, asisten operator, dan dokter anestesi. Checklist kelengkapan 7 butir dicocokkan dengan `daftar_periksa`; butir yang belum ada ditambahkan.

B3. **Laporan Tindakan Bedah Minor (bukti PAB).**
- **Isi:** PDF per `TindakanBedahPoli` berisi identitas, tindakan dan ICD-9, sisi/regio, jumlah lesi, mini time-out 4 butir beserta waktu dan petugas, pelaksana/supervisor, BMHP terpakai, pesanan PA, dan catatan. Bila datanya tidak ada, isian bertuliskan "Tidak dicatat".
- **Indeks:** didaftarkan di `bedah_dokumen` dan terindeks ke bab PAB.

B4. **Dokumen bukti PMKP/SKP.**
- **PDF Laporan Insiden Unit:** berasal dari `InsidenKeselamatan` milik kunjungan dan terindeks ke PMKP serta SKP.
- **Daftar dokumen terindeks:** e-Consent operasi dan Bukti Edukasi ditambahkan (bab PAB/HPK dan KE).

B5. **Pusat Berkas: regulasi eksternal/internal dan SPO.**
- **Pemisahan regulasi:** field `sumber_regulasi` (EKSTERNAL/INTERNAL) ditambahkan pada berkas kelompok REGULASI. Halaman Pusat Berkas mendapat tab unggah terpisah: Regulasi Eksternal, Regulasi Internal, Pedoman, dan SOP.
- **Tautan regulasi:** model `TautanRegulasiEksternal` (judul, nomor, url, status BERLAKU/DICABUT, pengganti) di-seed sebagai berikut.

| Regulasi | Status | URL |
|---|---|---|
| PP 47/2021 tentang Penyelenggaraan Bidang Perumahsakitan | DICABUT, digantikan PP 28/2024 | https://peraturan.bpk.go.id/Details/161982/pp-no-47-tahun-2021 |
| PP 28/2024 | BERLAKU | https://peraturan.bpk.go.id/Details/294077/pp-no-28-tahun-2024 |
| KMK HK.01.07/MENKES/1128/2022 tentang Standar Akreditasi RS | DICABUT, digantikan KMK HK.01.07/MENKES/1596/2024 | https://keslan.kemkes.go.id/view_unduhan/59/kepmenkes-nomor-1128-tahun-2022 |
| KMK HK.01.07/MENKES/1596/2024 | BERLAKU | Halaman resmi Keslan/JDIH Kemenkes yang terverifikasi saat eksekusi |

  - Dokumen meminta dua regulasi lama. Keduanya tetap ditampilkan sesuai permintaan, tetapi diberi lencana "Dicabut" dan tautan ke penggantinya.
  - Saat eksekusi, setiap URL wajib dibuka dan dicek judulnya. URL yang gagal disimpan kosong dengan keterangan "tautan belum diverifikasi".
- **Draf SPO poli:** perintah `seed_draf_spo_poli_bedah` mengikuti pola `seed_draf_regulasi_bedah`. Isinya draf SPO Alur Pasien, Tindakan Bedah Minor, dan PPI/Logistik/Darurat dari tabel "Kelompok SPO/SOP Utama", dengan teks persis dokumen dan placeholder dipertahankan.
- **Halaman "Kelengkapan Dokumen Unit Poli Bedah":** checklist dari tabel kelengkapan dokumen unit. Statusnya Ada (berkas Pusat Berkas yang ditautkan manual), Draf, atau Belum.
- **Usulan EP:** setelah unggah, sistem mengusulkan EP lewat pencocokan leksikal yang sudah ada di `ep_sync`, ditambah AI `PROMPT_EP_MATCH` bila menyala. Tautan baru dibuat setelah pengguna mengonfirmasi, supaya bukti tidak salah tempat.

B6. **Asuhan terstruktur (Langkah 8–9).**
- **SDKI-SLKI-SIKI:** panel Bedah memakai master yang ada dan `Pemetaan3S`. Diagnosis SDKI yang dipilih memunculkan usulan luaran SLKI dan intervensi SIKI. Data disimpan di payload langkah dan dicetak di CPPT/RM lengkap.
- **IDNT:**
  - Master `MasterIdnt` (kode, domain NI/NC/NB, label) di-seed dengan daftar kurasi sekitar 30 diagnosis gizi umum.
  - Sumber dicatat, dan seed diberi tanda "perlu verifikasi ahli gizi". [konfirmasi]
  - Pernyataan PES disusun dari Problem (IDNT), Etiologi, dan Tanda/Gejala.
- **DRP:**
  - Master `MasterDrp` di-seed dari klasifikasi PCNE V9.1: masalah P1.1–P3.2 dan penyebab C1–C9, dengan sumber dicatat.
  - Seed diberi tanda "perlu verifikasi apoteker". [konfirmasi]
- **Penanda High Alert/LASA:** memakai `ProdukFarmasi.flags` yang sudah ada (HIGH_ALERT, LASA) dan ditampilkan sebagai lencana di e-resep poli. Tidak ada daftar bawaan; daftarnya milik RS.
- **Toolbar Manual/Master/AI:** sudah ada. Yang ditambahkan adalah jejak sumber per isian (`sumber_isian`) di payload.

B7. **Penunjang (Langkah 7).**
- **Nilai rujukan:** master `NilaiRujukan` berisi item, jenis kelamin (L/P/semua), usia minimum dan maksimum, batas bawah dan atas, satuan, teks, sumber, serta disahkan_oleh/at.
  - Tidak ada nilai bawaan; master diisi Kepala Lab lewat admin atau impor CSV.
  - Tooltip pada hasil menampilkan rujukan yang cocok dengan usia dan jenis kelamin pasien, atau "Nilai rujukan belum ditetapkan lab" bila belum ada.
  - Flag H/L hanya muncul bila rujukannya ada.
- **Tren:** 5 hasil terakhir item yang sama untuk pasien yang sama, dengan panah naik atau turun dibanding hasil sebelumnya.
- **Order non-katalog atau rujuk luar:** `OrderPenunjang` dengan `non_katalog=True`, nama pemeriksaan bebas, dan tujuan (Lab Luar, RS Lain). Order ini tidak ditagih.
- **Hasil eksternal:** unggah, teks, tanggal, dan sumber, ditandai "Hasil eksternal" dan tidak ditagih.
- **e-Consent penunjang berisiko:** item katalog dengan `butuh_consent=True` (CT kontras, FNAB, biopsi; flag diatur admin) wajib memiliki persetujuan sebelum order berstatus Diproses.
- **Pratinjau dan brosur:**
  - Hover preview PPK/SOP menampilkan nama, nomor, masa berlaku, dan sekitar 300 karakter pertama berkas Pusat Berkas yang tertaut, tanpa AI.
  - Brosur AI memakai `brosur_ai` yang ada, di balik `ai_enable_poli` (mati bawaan).

B8. **Eskalasi nilai kritis.**
- **Pemicu:** nilai kritis yang belum di-read-back lebih dari 15 menit.
- **Tempat munculnya:** panel "Peringatan Nilai Kritis" bagi Kepala Unit POLI-BEDAH dan dokter jaga, plus lencana jumlah di topbar. Dokter jaga adalah pengguna profesi dokter dengan unit IGD, atau sesuai `PenugasanDpjpEpisode`. Definisi dokter jaga dicatat sebagai [konfirmasi].
- **Aksi "Tindak lanjuti":** menulis siapa dan kapan.
- **Push WhatsApp:** tidak dibuat. Batasan ini dicatat karena tidak ada pekerja latar.

B9. **Ketahanan perangkat.**
- **Kunci otomatis:** layar RME poli terkunci setelah 10 menit tanpa aktivitas; durasinya bisa diatur di `SystemConfig`. Layar kunci meminta kata sandi lewat POST verifikasi tanpa memuat ulang halaman, dan draf tetap utuh.
- **Draf lokal:** perubahan form yang belum tersimpan masuk IndexedDB, dienkripsi AES-GCM dengan kunci acak per sesi. Kunci diberikan server di halaman dan tidak disimpan permanen.
- **Pemulihan dan pembersihan:** draf dihapus saat logout atau setelah tersinkron. Saat koneksi pulih, muncul tawaran untuk memulihkan dan menyimpan.

B10. **Alur lanjutan Langkah 9.**
- **Booking slot kontrol:** dibuat otomatis memakai kapasitas `JadwalDokterPoli`.
- **Pengingat H-1:** berupa halaman daftar pengingat beserta tombol "Kirim pengingat" (kirim massal lewat gateway WhatsApp yang ada, tanpa terjadwal).
- **Penunjang praktik kontrol:** order penunjang dengan tanggal rencana sebelum tanggal kontrol.
- **Hambatan edukasi KE 2:** ditarik otomatis ke form edukasi.
- **Layar penerima tiket:** untuk Konsul Pra-Anestesi (Sp.An) dan Permintaan Darah (UTD), dengan transisi status.
- **Daftar IBS lintas pasien:** per tanggal dan per kamar operasi.

B11. **Shadow billing INA-CBGs.**
- **Data dari RS:**
  - Model `PaketInaCbg` (kode, deskripsi, tarif kelas 1/2/3, regional, berlaku) diimpor dari Excel yang diberikan RS.
  - Model `AturanPemetaanCbg` (ICD-10 primer, ICD-9 utama opsional, kode CBG) dikelola petugas casemix.
- **Panel kunjungan BPJS:** menampilkan estimasi tarif CBG dibanding total `BillingItem` beserta selisihnya, dengan label "Estimasi, bukan hasil grouper E-Klaim".
- **Tanpa data:** tidak ada tarif yang di-seed. Bila belum ada data, panel menampilkan "Tarif paket belum diimpor".

B12. **TTE kanvas consent.** Tanda tangan pasien/wali dan saksi digambar di kanvas Pointer Events (memakai pola `poli-input.js`). Hasilnya disimpan sebagai PNG di penyimpanan privat beserta hash SHA-256 dan dicetak di PDF consent.

B13. **Langkah 1.**
- **SOAP tanpa DPJP:** penyimpanan SOAP diblokir dengan pesan bila episode belum punya `PenugasanDpjpEpisode`. Perawat tetap bisa mengisi Lapis 1 (lihat S13: bertentangan dengan ADR-11 butir 4, menunggu keputusan).
- **Cek rujukan:** tombol "Cek rujukan" memanggil `bpjs_vclaim` yang ada, di balik flag yang sama dengan APM.

B14. **Label.** Dropdown modal "Poli Bedah Umum" diseragamkan menjadi "Poli Spesialis Bedah". Ini minor tertunda dari ledger lama.

## 5. Urutan kerja (fase)

| Fase | Isi | Ukuran |
|---|---|---|
| 1 | Indikator unit Bedah (B1), Laporan Tindakan Bedah Minor (B3), PDF insiden dan dokumen terindeks (B4), label (B14) | Sedang |
| 2 | Asesmen Pra-Bedah dan Surat Pengantar Operasi (B2) | Sedang |
| 3 | Pusat Berkas: regulasi eksternal/internal, tautan, draf SPO, kelengkapan, usulan EP (B5) | Sedang |
| 4 | Asuhan terstruktur: SDKI-SLKI-SIKI, IDNT, DRP, High Alert/LASA, jejak sumber (B6) | Sedang–besar |
| 5 | Penunjang: nilai rujukan, tren, non-katalog/eksternal, consent penunjang, hover preview, brosur (B7) | Sedang |
| 6 | Keselamatan: eskalasi (B8), kunci idle dan draf lokal (B9), TTE kanvas (B12), DPJP dan rujukan (B13) | Sedang–besar |
| 7 | Alur lanjutan Langkah 9 (B10) | Sedang |
| 8 | Kerangka shadow billing (B11) | Sedang |
| 9 | Verifikasi: regresi (pasien, klinis, akreditasi, accounts), uji peramban langkah 1–10 Bedah dan regresi Jantung, ops produksi (migrasi, seed baru) | – |

Fase 1–3 tidak saling bergantung dan bisa jalan paralel di worktree terpisah. Fase 4–8 masing-masing bergantung hanya pada master terbaru.

## 6. Menunggu keputusan pengguna atau klinisi

1. Target indikator Bedah (B1).
2. Durasi puasa praoperasi (B2).
3. Seed IDNT dan DRP (B6).
4. Definisi dokter jaga (B8).
5. Data dari RS: tarif CBG dan aturan pemetaan (B11), nilai rujukan lab (B7), daftar High Alert/LASA formularium (B6).
6. Konfirmasi bahwa menampilkan regulasi yang sudah dicabut dengan lencana "Dicabut" sesuai keinginan (B5).
7. Pengecualian Lapis 1 tanpa DPJP (S13): saat ini semua langkah klinis rawat jalan ditolak sebelum DPJP aktif ditetapkan. Bila perawat perlu mengisi Lapis 1 lebih dulu, aturan ADR-11 perlu diubah khusus Bedah.

## 6a. Ruling manajer atas temuan penulisan plan (2026-12-12)

Teks persis sumber untuk dikutip ada di `docs/sumber/2026-12-12-kutipan-bedah-v23.md`. Isinya meliputi tabel Bab V, DOC-BED-01/02, tabel SPO dan kelengkapan dokumen unit, serta bagian Regulasi.

- **S1. Tugas bersama dengan plan PMKP.**
  - **Pemilik:** field profil `IndikatorMutu` (13 field profil dan `definisi_diubah_at`) hanya dimiliki plan PMKP, sebagai "Task bersama TB-1" yang berdiri sendiri.
  - **Fase 1 Bedah:** tidak boleh menulis migrasi field itu. Bila TB-1 belum ada di master saat Fase 1 dimulai, pelaksana mengerjakan TB-1 persis seperti tertulis di plan PMKP, sebagai commit terpisah dan lebih dulu.
  - **Nomor migrasi:** semua nomor migrasi di kedua plan bersifat sementara. Pelaksana menomori ulang ke nomor bebas berikutnya di master saat eksekusi dan memperbarui `dependencies`.
- **S2. Consent tindakan (B1 indikator 04).**
  - **Field baru:** `TindakanBedahPoli.informed_consent` (bool, bawaan False) dan `informed_consent_at` (DateTime, null).
  - **Validasi:** untuk tindakan invasif, form dan layanan menolak simpan tanpa centang consent.
  - **Tes lama:** tes yang membuat tindakan invasif diperbarui agar mengirim consent.
  - **Batasan:** consent dan tindakan dicatat pada pengiriman yang sama, sehingga urutan waktunya tidak dapat dibuktikan lebih jauh. Batasan ini tercatat di profil indikator.
- **S3. Penyebut indikator 02.** Penyebutnya adalah kunjungan selesai yang waktu tunggunya terukur. Pola ini sama dengan Jantung, yang melewati nilai kosong.
- **S4. Penyimpanan asuhan terstruktur.** SDKI/SLKI/SIKI, IDNT, dan DRP disimpan di payload Langkah 9 dengan `roles` per kelompok: perawat, dietisien, dan apoteker. Langkah 8 tetap hanya untuk DPJP.
- **S5. Seed IDNT dan DRP.**
  - **Sumber:** hanya dari sumber resmi yang dapat dikutip, yaitu Pedoman PAGT Kemenkes/AsDI untuk IDNT dan dokumen PCNE Classification V9.1 untuk DRP. Sumbernya dicatat per baris dengan `perlu_verifikasi=True`.
  - **Bila sumber tidak dapat diakses saat eksekusi:** seed dikosongkan. UI pengisian manual tetap tersedia, dan hal ini dilaporkan.
  - **Larangan:** seed tidak boleh ditulis dari ingatan.
- **S6. Label B14.** Hanya label tampilan yang diubah; nilai opsi tetap.
- **S7. Seed regulasi B5.**
  - **URL KMK 1596/2024:** diterima lewat argumen `--url-kmk-1596`, lalu judul halamannya diverifikasi.
  - **Berkas REGULASI lama:** berkas yang `sumber_regulasi`-nya kosong tampil di tab Regulasi Internal.
- **S8. Penunjang B7.**
  - **`NilaiRujukan.parameter`:** ditambahkan karena satu item bisa memuat banyak parameter.
  - **Gerbang consent penunjang:** order tetap DRAFT, tagihan ditahan, dan `record_result` menolak hasil sampai persetujuan ada.
- **S9. Checklist pra-operasi B2.** Checklist baru boleh menahan finalisasi daftar periksa jadwal aktif, karena data produksi masih dummy. `kategori_operasi` dibuat opsional, dan helper tes `lengkapi` diperbarui.
- **S10. Dokter jaga B8.** Dokter jaga adalah pengguna dengan unit berkode `IGD` atau turunannya, atau pemegang `PenugasanDpjpEpisode` berperan SUBSTITUTE pada episode itu. [konfirmasi]
- **S11. Kunci idle dan draf lokal B9.**
  - **Cakupan:** hanya halaman RME Poli Bedah.
  - **Kunci draf:** per sesi dan terlihat oleh JS halaman, kelas paparannya sama dengan token CSRF.
  - **Batasan:** melindungi draf di peramban setelah logout dan sesi berakhir, bukan dari skrip di halaman yang sama. Batasan ini dicatat.
- **S12. TTE kanvas B12.** Kanvas tanda tangan tersedia tetapi baru wajib bila flag `POLI_CONSENT_TTD_WAJIB` (bawaan False) dinyalakan, supaya alur consent yang ada tidak putus.
- **S13. Langkah 1 B13.**
  - **Blokir SOAP tanpa DPJP:** sudah berlaku di master. `perform_action` dan penyimpanan langkah memanggil `episode_dpjp(visit)` untuk semua jalur rawat jalan (ADR-11 butir 4), jadi task ini menjadi tes pengunci untuk Bedah tanpa perubahan kode. Blokir ini tidak boleh dilonggarkan.
  - **Lapis 1 tanpa DPJP:** kalimat B13 "Perawat tetap bisa mengisi Lapis 1" bertentangan dengan ADR-11 butir 4, yang menolak semua langkah klinis tanpa DPJP aktif (Jantung dan Bedah, dikunci `pasien.tests_poli_no_doctor`). ADR-11 dipertahankan; pengecualian Lapis 1 tidak dikerjakan sampai pengguna memutuskan (bagian 6).
  - **"Cek rujukan":** nomor rujukan diinput manual.
- **S14. Alur lanjutan B10.**
  - **Penarikan hambatan KE 2:** hanya memakai butir yang ada di skema Bedah. Tiga butir yang tidak ada (bahasa, pendengaran, penglihatan) dilaporkan, tidak ditambahkan diam-diam.
  - **Hook SKDP:** menerima parameter `user`.
- **S15. Penerima tiket B10.**
  - **Konsul Pra-Anestesi:** pengguna dengan unit `KSM-ANESTESI`.
  - **Permintaan Darah:** pengguna dengan unit `LAB-BDRS` atau turunannya.
  - **Konfigurasi:** kode diletakkan di konstanta settings `IBS_UNIT_KONSUL_ANESTESI` dan `IBS_UNIT_PERMINTAAN_DARAH`. Kedua kode unit sudah ada di data produksi (`KSM-ANESTESI` per cek 2026-12-08, `LAB-BDRS` per kueri 2026-12-12). [konfirmasi]
- **S16. Dokumen bukti B3/B4.** Penambahan dokumen terindeks wajib diikuti tes dokumen Bedah dan tes f7 Jantung yang dijalankan ulang tanpa perubahan harapan Jantung.
- **S17. Dimensi mutu IMU-POLBED.**

| Kode | Dimensi mutu |
|---|---|
| 01 | TEPAT_WAKTU |
| 02 | TEPAT_WAKTU |
| 03 | AMAN |
| 04 | BERPUSAT_PASIEN |
| 05 | EFEKTIF |
| 06 | AMAN |
| 07 | AMAN |
| 08 | BERPUSAT_PASIEN |

  Seed bersifat idempoten: target dan arah hanya diisi saat indikator dibuat, dan tidak menimpa ubahan pengguna.
- **S18. TTE kanvas untuk pasien/wali dan saksi (B12).** Satu consent menyimpan paling banyak satu tanda tangan PASIEN atau WALI, ditambah satu SAKSI (`ConsentOperasi` sudah punya `saksi_nama`). Bila flag `POLI_CONSENT_TTD_WAJIB` menyala, keduanya wajib.

## 7. Fokus review

1. Cabang Bedah tidak boleh mengubah perilaku Jantung, baik indikator, dokumen, maupun RBAC.
2. Nilai rujukan dan tren tidak boleh menampilkan H/L tanpa rujukan yang disahkan.
3. Kunci idle dan draf lokal: kunci draf hilang saat logout; tidak ada data klinis tersisa tanpa enkripsi di peramban.
4. Shadow billing tidak boleh tampil sebagai tarif resmi.
5. Consent penunjang dan kanvas TTE: tidak bisa dilewati lewat POST langsung.
