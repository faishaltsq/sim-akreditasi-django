# Desain: Modul PMKP Perencanaan Program Kerja Unit (Proker v5)

- Tanggal: 2026-12-12
- Sumber: `Modul_Lengkap_Perencanaan_Proker_Insiden_ARima_RS_Monsiska-v5.docx` (v5.0, unduhan 2026-12-12)
- Analisis gap: `docs/analisis/2026-12-12-gap-pmkp-proker-v5.md` (55 butir: 11 sudah, 19 sebagian, 25 belum)
- Status: disusun manajer. Celah dokumen diisi sebagai keputusan P1–P30 (bagian 6). Keputusan bertanda **[konfirmasi]** dipakai sebagai bawaan dan perlu dikonfirmasi pengguna atau tim mutu RS.

## 1. Maksud

Dokumen v5 meminta modul perencanaan mutu berjenjang. Data operasional unit (indikator, insiden IKP dan K3, risiko, kapasitas tempat tidur, survei) diolah melalui 10 tahap menjadi Program Kerja tahunan yang sah, lalu dilaksanakan, dipantau, dan dinilai. Strukturnya:

- RS: PRG-RS
- Bidang: PRG-BID
- Instalasi: PRG-INST
- Unit atau bangsal: RK-UNIT

Hasil akhirnya adalah dokumen Program Kerja 11 Bab STARKES yang siap ditandatangani dan bukti telusur akreditasi (Evidence Vault) yang otomatis tertaut ke EP.

ARima sudah punya potongan pendukung yang dipakai ulang, bukan diganti:
- **Struktur:** `UnitKerja` (pohon induk dan level).
- **Risiko dan pelaksanaan:** `RisikoUnit` (risk register, FMEA, RCA 5-Why/fishbone, PDCA) dan `TindakLanjutRisiko`.
- **Insiden:** `InsidenKeselamatan`.
- **Indikator:** `IndikatorMutu` dan `CatatanIndikator` (capaian bulanan N/D).
- **Strategi:** `RenstraRoadmap` dan profil RS (visi dan misi).
- **Pusat Berkas:** unggah multi-dokumen, nama berkas menjadi nama dokumen, baca nomor dan masa berlaku, tautan ke EP.
- **Infrastruktur:** layanan AI DeepSeek beserta sanitasi data medis, PDF dengan reportlab, dan Excel dengan openpyxl.

## 2. Sasaran

1. Ada entitas **Program Kerja** berjenjang (PRG-RS, PRG-BID, PRG-INST, RK-UNIT) dengan:
   - penomoran otomatis;
   - pewarisan tujuan dan regulasi dari jenjang atas;
   - alur persetujuan struktural L4 → L3 → L2 → L1 tanpa komite.
2. Alur 10 tahap dari dokumen (tabel "Ringkasan Alur", Tahap 1–10) berjalan di satu layar kerja per program. Layar mengikuti wireframe Bab 6:
   - Zona 1: navigasi, cascading dropdown L1–L4, menu akses, dan tahun.
   - Zona 2A: panel kiri 28%.
   - Zona 2B: stepper.
   - Zona 3: bilah aksi.
3. Validasi data PMKP 5, skoring USG, penetapan IMUT dengan profil 20 elemen dan target triwulanan, serta perencanaan BSC 4 perspektif. Kegiatan memuat jadwal 12 bulan, RAB, TOR, dan Gantt.
4. Pelaksanaan dengan bukti UANG yang tertaut ke EP, serta monev dengan lampu lalu lintas 100/85. RCA/RTL wajib bila Merah ≥ 2 bulan berturut-turut, dengan roll-up L4 → L1.
5. Metrik kapasitas TT, BOR, AvLOS, TOI, BTO, dan volume kunjungan per unit dan per bulan, beserta grafiknya. Analisis statistik mencakup run chart, control chart, histogram, dan Pareto, ditambah benchmarking empat metode.
6. Generator dokumen: Program Kerja 11 Bab (PDF dan .docx) untuk L1–L3 serta Lembar RK-UNIT (.docx dan PDF) untuk L4. Ekspor RAB dan Renop disediakan dalam .xlsx.
7. Penilaian kinerja unit dan bidang 1–100 (Tahap 10), serta instrumen survei kepuasan pasien rawat inap (16 butir).
8. Bantuan AI yang dapat disunting di setiap isian naratif, dengan jejak sumber isian (Manual, Master, atau AI). Fitur AI mati bawaan.

## 3. Bukan sasaran

- Merombak pohon `UnitKerja` yang sudah dipakai modul lain. Jenjang perencanaan dibuat sebagai pemetaan tersendiri (P1).
- Mengubah alur persetujuan Laporan Mutu yang ada, yang masih melibatkan "Komite Mutu". Hal ini dicatat sebagai keputusan pengguna (bagian 8).
- Mengubah ambang lampu Pusat Kontrol (`kontrol_data.status_band` 90/70). Modul PMKP memakai ambang dokumen sendiri (P8). Penyeragaman dicatat sebagai keputusan pengguna.
- Integrasi ke sistem keuangan atau billing pasien. RAB hanya diekspor sebagai .xlsx (P20).
- Database benchmarking eksternal. Data pembanding RS setara diisi manual (P17).

## 4. Batasan

- Django 6.1, PostgreSQL Supabase, Vercel tanpa pekerja latar. Semua tenggat, pemicu, dan lampu dihitung saat dibaca. GET tidak boleh membuat baris; pembuatan baris selalu lewat POST.
- Berkas disimpan dengan `upload_to_supabase_storage` dan diperiksa dengan `validate_uploaded_file`/`sanitize_filename`, mengikuti pola Pusat Berkas. Nama berkas menjadi nama dokumen.
- Setiap tabel baru wajib mengikuti pola keamanan yang berlaku di repo, yaitu migrasi RLS seperti tabel lain di aplikasi `akreditasi`. Setiap view memakai `login_required` dan pemeriksaan lingkup unit.
- Dependensi baru: hanya `python-docx`, dipin ke versi stabil terbaru saat eksekusi. Grafik memakai Chart.js yang sudah dipakai di `templates/akreditasi/_dashboard_charts_js.html`.
- Data produksi adalah data dummy (memori proyek). Merge ke master menjalankan migrasi produksi saat cold start, jadi setiap migrasi wajib aman dan bisa dibalik.
- Teks antarmuka memakai Bahasa Indonesia baku (PUEBI) dan istilah STARKES.

## 5. Arsitektur

Modul baru berada di aplikasi `akreditasi`, berkas berawalan `proker_`:

- `proker_models.py`: semua model baru (bagian 5.2).
- `proker_akses.py`: lingkup dan izin (bagian 5.3).
- `proker_services/`:
  - `struktur.py`: pemetaan jenjang dan cascading;
  - `alur.py`: transisi status dan gatekeeping;
  - `prioritas.py`: USG dan risiko;
  - `validasi.py`: PMKP 5;
  - `evaluasi.py`: lampu dan RTL;
  - `kapasitas.py`: TT, BOR, AvLOS, TOI, BTO;
  - `statistik.py`: run chart, control chart, histogram, Pareto;
  - `kinerja.py`: skor Tahap 10;
  - `dokumen.py` dan `render_pdf.py`, `render_docx.py`: generator;
  - `survei.py`;
  - `ai.py`.
- `proker_views.py` dan `proker_urls.py` di bawah prefiks `/proker/`. `akreditasi.urls` dipasang di akar (ruling R1).
- Template di `templates/akreditasi/proker/`.

### 5.1 Perubahan pada model yang ada

| Model | Perubahan |
|---|---|
| `UnitKerja` | `jenjang_proker` (PositiveSmallInteger, null, 1–4), `induk_proker` (FK self, null, `related_name='anak_proker'`), `jenjang_proker_manual` (bool, bawaan False) |
| `IndikatorMutu` | Tambahan 13 elemen profil yang belum ada (P10): `dasar_pemikiran`, `tujuan`, `definisi_operasional`, `kriteria_inklusi`, `kriteria_eksklusi`, `metode_pengumpulan`, `sumber_data`, `instrumen`, `populasi_sampel`, `periode_pengumpulan`, `periode_analisis`, `penyajian_data`, `rujukan_regulasi`. Semua `TextField(blank=True, default='')` |
| `InsidenKeselamatan` | `diketahui_at` (DateTime, null), `dilaporkan_at` (DateTime, bawaan waktu dibuat), `grading` (BIRU/HIJAU/KUNING/MERAH, blank), `grading_oleh`/`grading_at`, `investigasi_selesai_at` (DateTime, null). Label pilihan `KPC` diganti menjadi "KPC: Kondisi Potensial Cedera" (P25) |
| `SystemConfig` | `ai_enable_proker` (bool, bawaan False), masuk daftar `bool_fields` di `accounts/views.py` |

### 5.2 Model baru (`akreditasi/proker_models.py`)

| Model | Inti field | Catatan |
|---|---|---|
| `PenugasanPMKP` | user, unit, `peran` (PJ_PMKP_UNIT, PENGUMPUL_DATA, VALIDATOR_DATA), aktif, mulai, selesai | Unik pada (user, unit, peran). Peran PMKP Bab 1 |
| `ProgramKerja` | `jenis` (PRG_RS, PRG_BID, PRG_INST, RK_UNIT), unit, tahun, `nomor` (unik), `revisi` (int), induk (FK self, null), `status`, isian bab, `sumber_isian` (JSON {field: MANUAL/MASTER/AI}), `mode_anggaran` (RUTIN/USULAN_RAB), `regulasi_acuan` (M2M `EvidenceFile`), dibuat_oleh, waktu | Unik pada (jenis, unit, tahun). Isian bab: `pendahuluan`, `latar_belakang`, `tujuan_umum`, `tujuan_khusus`, `cara_melaksanakan`, `evaluasi_pelaporan`, `pencatatan_pelaporan`, `penutup` |
| `PersetujuanProker` | program, `aksi` (AJUKAN, SETUJUI, KEMBALIKAN, TERUSKAN, TETAPKAN, BUKA_REVISI), oleh, `jenjang_pelaku`, catatan, waktu | Jejak audit; hanya bisa ditambah, tidak diubah |
| `NomorDokumenProker` | jenis, kode_unit, tahun, terakhir | Penghitung dengan `select_for_update` |
| `DataUnitTahunan` | unit, tahun, `otomatis` (JSON), `manual` (JSON berskema), `disegarkan_at` | Tahap 1: 5 kelompok data (P12) |
| `MasalahUnit` | program, judul, uraian, `sumber_data` (pilihan 1–11), data_pendukung, `u`/`s`/`g` (1–5), dampak, probabilitas (1–5), `ep_terkait` (M2M StandardItem), `risiko` (FK RisikoUnit, null), `metode_analisis` (RCA/FMEA/kosong), `sumber_isian` | Skor USG dan risiko dihitung, bukan disimpan |
| `ProgramIndikator` | program, indikator, masalah (null), `status_penetapan` (USULAN, DISETUJUI, DITOLAK), disetujui_oleh/at, catatan | Tahap 6. Hanya yang DISETUJUI muncul di Tahap 7 |
| `TargetIndikator` | indikator, tahun, `triwulan` (0 = tahunan, 1–4), nilai | Unik pada (indikator, tahun, triwulan) |
| `SasaranBSC` | `perspektif` (KEUANGAN, PELANGGAN, PROSES_BISNIS_INTERNAL, PEMBELAJARAN_PERTUMBUHAN), kode, sasaran, kpi, target_teks, ep_teks, aktif | Seed 4 baris dari tabel Bab 4 (P14) |
| `KegiatanProker` | program, urutan, perspektif, sasaran_bsc (null), program_indikator, masalah (null), mitigasi, rincian, `kelompok` (MUTU, IKP, MANAJEMEN_RISIKO, AUDIT_PPK_CP, DIKLAT, LAINNYA), `metode` (RAPAT_KOORDINASI, TELUSUR_LAPANGAN, SENSUS_SIMRS, IHT, LAINNYA), `jadwal_bulan` (JSON daftar 1–12), pj_teks, pj_user (null), `ep_terkait` (M2M), `tanpa_biaya` (bool), `sumber_isian` | Tahap 7 |
| `ItemRAB` | kegiatan, uraian, volume, satuan, harga_satuan, kode_coa (blank) | Total dihitung volume × harga |
| `TorKegiatan` | kegiatan (1-1), latar_belakang, tujuan, sasaran, metode, jadwal_teks, pj, `sumber_isian` | Berkas TOR yang diunggah memakai `BuktiProker` jenis TOR |
| `PelaksanaanKegiatan` | kegiatan, bulan (1–12), `status` (DILAKUKAN, TIDAK_DILAKUKAN), alasan (wajib bila tidak), tanggal, realisasi_biaya (null), catatan, dicatat_oleh, waktu, `terlambat` (dihitung) | Unik pada (kegiatan, bulan). Tahap 8 |
| `BuktiProker` | `jenis` (UNDANGAN, ABSENSI, MATERI, NOTULEN, LAPORAN, TOR, DATA_SUMBER, LAINNYA), nama, path, content_type, ukuran, `ep_terkait` (FK StandardItem, null), FK opsional ke pelaksanaan/rapat/masalah/program/tor/data_unit, diunggah_oleh, waktu | `CheckConstraint`: tepat satu FK pemilik terisi |
| `RapatMonev` | program, `jenis` (BULANAN, RTM_TRIWULAN), tahun, bulan atau triwulan, tanggal, ringkasan, keputusan | Bukti UANG memakai `BuktiProker` |
| `RencanaTindakLanjut` | program, indikator (null), insiden (null), periode (tahun, bulan), capaian, target, `pemicu` (MERAH_2_BULAN, INSIDEN_KUNING_MERAH, MANUAL), `akar_masalah` (JSON 5-Why), rtl_capa, waktu_selesai, pj, `status` (TERBUKA, PROSES, SELESAI), `risiko` (FK RisikoUnit, null) | Tahap 9 |
| `ValidasiDataIndikator` | indikator, tahun, bulan, `pemicu` (BARU, PERUBAHAN_DEFINISI, LONJAKAN, RUTIN), populasi, sampel, sesuai, `status` (TERVALIDASI, PERLU_KOREKSI), validator, pengumpul, catatan, nomor_berita_acara, waktu | Tahap 2 PMKP 5 (P11) |
| `InstrumenSurvei`, `ButirSurvei`, `TautanSurvei`, `ResponSurvei`, `JawabanSurvei` | Lihat P27 | Survei kepuasan |

### 5.3 Akses (P3–P5)

- **Lingkup baca:** unit profil pengguna beserta semua turunan perencanaannya (lewat `induk_proker`).
  - `ADMIN_RS`, `SUPER_ADMIN`, `ASESOR`, dan pemegang unit L1 membaca semua.
  - `ASESOR` hanya membaca.
- **Menyunting program:** `KEPALA_UNIT` dari unit program, atau pemegang `PenugasanPMKP` PJ_PMKP_UNIT aktif pada unit itu, selama status DRAF atau DIKEMBALIKAN.
- **Mencatat data:** pelaksanaan, capaian, dan bukti boleh dicatat oleh penyunting di atas, ditambah PENGUMPUL_DATA unit.
- **Validasi PMKP 5:** VALIDATOR_DATA unit atau unit leluhurnya. Validator tidak boleh orang yang sama dengan pengumpul pada periode itu.
- **Persetujuan:** `KEPALA_UNIT` yang unit profilnya sama dengan `induk_proker` unit program. Untuk L1, `KEPALA_UNIT` pada unit L1 (Direktur Utama). `SUPER_ADMIN` tidak dapat menyetujui atas nama pejabat.
- **Lintas lingkup:** pengguna di luar lingkup mendapat 403, bukan 404.

## 6. Keputusan pengisi celah dokumen

P1. **Jenjang perencanaan terpisah dari pohon organisasi.** Di produksi, pohon organisasi punya 5 level, dan instalasi bergantung pada "Unsur Pelaksana Teknis", bukan pada bidang. Jenjang L1–L4 dokumen dibentuk lewat `jenjang_proker` dan `induk_proker`. Perintah `petakan_jenjang_proker` (idempoten, `--dry-run`) mengusulkan pemetaan bawaan dan tidak menimpa baris `jenjang_proker_manual=True`.
- **L1:** `DIRUT`.
- **L2:** `BID-YANMED`, `BID-KEP`, `BID-PENJMED`, `BAG-*`, `TU-SEK`, dan `KMKP` (fungsi mutu), semuanya berinduk `DIRUT`.
- **L3:**
  - `IRIN`, `IRJ`, `IGD`, `INTENSIF`, dan `IBS` berinduk `BID-YANMED`.
  - `FARM`, `LAB-BDRS`, `RAD-IMAGING`, `GIZI-DIETETIK`, `REKAM-MEDIS`, dan `HD` berinduk `BID-PENJMED`.
  - `PENDUKUNG-TEKNIS` dan `SUB-IPSRS` berinduk `BAG-FASILITAS`.
  - `SUB-*` berinduk bagian induk organisasinya.
  - `MUTU-PEL`, `KP-RISIKO`, dan `PPI-TIM` berinduk `KMKP`.
- **L4:** unit aktif yang induk organisasinya sudah berjenjang L3, berinduk induk organisasinya. Contohnya `BANGSAL-*` ke `IRIN`, `POLI-*` ke `IRJ`, `ICU`/`HCU`/`ICCU`/`NICU-PICU` ke `INTENSIF`, dan depo ke `FARM`.
- **Sisanya:** tidak dipetakan dan dilaporkan oleh perintah tersebut.
- **Layar "Struktur Perencanaan":** `ADMIN_RS` dan `SUPER_ADMIN` dapat mengubah jenjang dan induk; setiap perubahan menyetel bendera manual.
- **Bidang Pelayanan Medis & Keperawatan:** dokumen menyatukannya menjadi satu, sedangkan produksi memisahkannya menjadi `BID-YANMED` dan `BID-KEP`. Keduanya dipertahankan sebagai L2 terpisah. [konfirmasi]

P2. **Cascading dropdown.** Empat `<select>` berantai (L1 → L2 → L3 → L4) yang diisi dari endpoint JSON `proker/struktur/anak/?induk=<id>&jenjang=<n>`. Bawaannya adalah jalur unit profil pengguna. Tanpa JS, tersedia satu `<select>` berkelompok per jenjang.

P3. **Jenis dokumen per jenjang.**

| Jenjang | Jenis dokumen | Format |
|---|---|---|
| L1 | PRG-RS | 11 Bab |
| L2 | PRG-BID | 11 Bab |
| L3 | PRG-INST | 11 Bab |
| L4 | RK-UNIT | Lembar ringkas dan lampiran matriks |

Satu program per (jenis, unit, tahun).

P4. **Alur status.** Tidak ada langkah komite.
- **RK-UNIT:** DRAF → AJUKAN (DIAJUKAN, ke L3) → SETUJUI (DISETUJUI) atau KEMBALIKAN (DIKEMBALIKAN, catatan wajib ≥ 10 karakter).
- **PRG-INST:** DRAF → AJUKAN (ke L2) → TERUSKAN (DIREVIEW, oleh L2, ke L1) → TETAPKAN (DITETAPKAN, oleh L1). KEMBALIKAN boleh di setiap langkah.
- **PRG-BID:** DRAF → AJUKAN (ke L1) → TETAPKAN.
- **PRG-RS:** DRAF (disusun `ADMIN_RS` sebagai fungsi perencanaan & mutu, atau L1) → TETAPKAN oleh L1.
- **Penetapan berantai:** saat PRG-INST ditetapkan, semua RK-UNIT turunannya yang DISETUJUI ikut menjadi DITETAPKAN.
- **Revisi:** program DITETAPKAN terkunci. BUKA_REVISI hanya oleh L1, dengan alasan wajib. Statusnya kembali ke DRAF, `revisi` bertambah 1, dan nomor mendapat akhiran `/Rev.N`.
- **Jejak:** setiap aksi menulis `PersetujuanProker` dan `AuditLog`.

P5. **Prasyarat PRG-INST diajukan.** Semua RK-UNIT turunan pada tahun itu yang sudah ada harus berstatus DISETUJUI. Unit L4 tanpa RK-UNIT tidak menghalangi, tetapi tercantum sebagai peringatan.

P6. **Penomoran.** Format `{PREFIX}-{KODE_UNIT}-{TAHUN}-{NN}`, kecuali PRG-RS yang memakai `PRG-RS-{TAHUN}-{NN}`. Prefix-nya PRG-RS, PRG-BID, PRG-INST, dan RK-UNIT. NN dua digit, mulai 01, dan dihitung per (jenis, unit, tahun). Contoh: `PRG-RS-2027-01` dan `RK-UNIT-BANGSAL-INTERNA-2027-01`, mengikuti contoh wireframe "PRG-RS-2027-01".

P7. **Pewarisan (Inherited Work Program).**
- `ProgramKerja.induk` otomatis diisi dengan program milik `induk_proker` unit pada tahun yang sama, bila ada.
- Panel kiri RK-UNIT menampilkan secara baca-saja:
  - tujuan umum dan regulasi acuan rantai induk (L3 → L2 → L1);
  - EP terkait (gabungan EP kegiatan dan indikator);
  - regulasi/SPO acuan dengan filter Semua/Regulasi/SPO dari Pusat Berkas;
  - ringkasan checklist UANG.
- RK-UNIT cukup mengisi:
  - data tervalidasi;
  - USG;
  - IMUT;
  - kegiatan dan jadwal;
  - RTL/CAPA;
  - opsi anggaran.

P8. **Lampu lalu lintas.** Ambangnya mengikuti dokumen dan dipakai di seluruh modul PMKP.
- **Pencapaian %:** untuk arah MIN, `capaian / target × 100`. Untuk arah MAX: 100 bila capaian ≤ target, selain itu `target / capaian × 100`.
- **Target 0:**
  - Arah MAX dengan capaian 0 bernilai Hijau; capaian lebih dari 0 bernilai Merah.
  - Arah MIN selalu Hijau.
- **Ambang:** Hijau ≥ 100%, Kuning 85–<100%, Merah < 85%.
- **Periode evaluasi:** bulanan, triwulan, semester, dan tahunan. Capaian agregat dihitung dari ΣN/ΣD.
- **Target yang dipakai:**
  - Triwulan memakai target TW.
  - Semester dan tahunan memakai target tahunan.
  - Bulanan memakai target TW bulan itu bila ada.
  - Bila tidak ada, dipakai target tahunan, lalu `IndikatorMutu.target_nilai`.

P9. **Merah 2 bulan berturut-turut.** Dua bulan kalender beruntun berstatus Merah; bulan tanpa data memutus rantai.
- **Saat terdeteksi:** layar monev menampilkan baris "Wajib RTL" dengan tombol POST "Buat RTL". Tombol itu membuat `RencanaTindakLanjut` (pemicu MERAH_2_BULAN) secara idempoten per (program, indikator, bulan kedua).
- **Insiden:** insiden grading KUNING atau MERAH pada unit dan tahun program memicu RTL dengan pemicu INSIDEN_KUNING_MERAH.

P10. **Profil indikator 20 elemen.** Daftar dan urutan mengikuti Tahap 6 dokumen persis.

| No | Elemen | Field |
|---|---|---|
| 1 | Judul | `nama_indikator` |
| 2 | Dasar pemikiran | `dasar_pemikiran` (baru) |
| 3 | Dimensi mutu | `dimensi_mutu` |
| 4 | Tujuan | `tujuan` (baru) |
| 5 | Definisi operasional | `definisi_operasional` (baru) |
| 6 | Jenis indikator | `jenis` |
| 7 | Satuan pengukuran | `satuan` |
| 8 | Numerator | `numerator` |
| 9 | Denominator | `denominator` |
| 10 | Target pencapaian | `target_nilai` + `TargetIndikator` |
| 11 | Kriteria inklusi dan eksklusi | Satu elemen dengan dua field baru: `kriteria_inklusi`, `kriteria_eksklusi` |
| 12 | Formula | `tipe_pengukuran` + `faktor_pengali` (ditampilkan sebagai rumus teks) |
| 13 | Metode pengumpulan data | `metode_pengumpulan` (baru) |
| 14 | Sumber data | `sumber_data` (baru) |
| 15 | Instrumen pengambilan data | `instrumen` (baru) |
| 16 | Populasi/sampel | `populasi_sampel` (baru) |
| 17 | Periode pengumpulan data | `periode_pengumpulan` (baru) |
| 18 | Periode analisis dan pelaporan data | `periode_analisis` (baru) |
| 19 | Penyajian data | `penyajian_data` (baru) |
| 20 | Penanggung jawab | `pj` |

- **Field tambahan:** `rujukan_regulasi` berasal dari format "Master Kamus Indikator" dokumen. Field ini tidak dihitung sebagai salah satu dari 20 elemen.
- **Elemen yang tidak boleh digabung:** numerator dan denominator, serta target dan satuan, tetap terpisah.
- **Kelengkapan profil:** dihitung dari 20 elemen ini. Elemen 11 dianggap terisi bila salah satu dari kedua field-nya terisi.
- **Label jenis:** modul PMKP menampilkan label PMK 30/2022, yaitu INM, IMP-RS, dan IMP-Unit, lewat `jenis_standar`. Kode tersimpan tidak berubah.
- **Target bertahap:** disimpan sebagai `TargetIndikator`.

P11. **Validasi PMKP 5 (Bab 4.1).**
- **Pemicu otomatis:**
  - BARU: catatan pertama indikator berada dalam 3 bulan terakhir.
  - PERUBAHAN_DEFINISI: field definisi, numerator, denominator, atau formula diubah dalam 1 bulan terakhir. Dilacak lewat `AuditLog` atau field baru `definisi_diubah_at`.
  - LONJAKAN: capaian bulan berjalan menyimpang > 15% (relatif) dari rerata 3 bulan sebelumnya.
- **Sampel:** `min(populasi, max(ceil(10% × populasi), 30))`.
- **Hasil:** akurasi = sesuai / sampel × 100. Nilai ≥ 90 menjadi TERVALIDASI; di bawahnya PERLU_KOREKSI.
- **Penguncian:** selama status validasi terakhir suatu periode adalah PERLU_KOREKSI, capaian periode itu ditandai "dikunci untuk koreksi". Capaian tersebut tidak ikut evaluasi lampu dan tidak boleh dipakai mengajukan program sampai ada validasi baru yang TERVALIDASI. Penyuntingan `CatatanIndikator` untuk koreksi tetap diizinkan.
- **Indikator yang diumpan otomatis dari RME:** layanan menyediakan daftar acak kunjungan sumber (seed acak dicatat) untuk dicek validator.
- **Berita Acara Validasi:** berupa PDF bernomor `BAV-{KODE_UNIT}-{TAHUN}-{NNN}`.
- **Status data per indikator:** `status_validasi(indikator, tahun, bulan)` mengembalikan salah satu dari TERVALIDASI, TIDAK_PERLU, BELUM_DIVALIDASI, PERLU_KOREKSI, atau BELUM_ADA_DATA.

P12. **Lima kelompok data unit (Tahap 1).** `DataUnitTahunan.otomatis` disegarkan lewat POST dan berisi:
- TT, BOR, AvLOS, TOI, BTO, volume kunjungan (P13);
- 10 diagnosis terbanyak (dari `DiagnosisKunjungan` unit);
- jumlah SDM per profesi dan jenjang (dari modul SDM bila tersedia);
- rekap insiden IKP dan K3;
- baseline capaian indikator;
- jumlah risiko per level;
- ringkasan survei.

`manual` (form berskema tetap) memuat data yang tidak tersedia di sistem: tingkat ketergantungan pasien, pasien per shift dan rasio perawat–pasien, kondisi alat/kalibrasi, BMHP/APD/linen, fasilitas dan temuan MFK, budaya keselamatan, keluhan, dan catatan RTM sebelumnya.

Dropdown "Sumber Data 1–11" ada di `MasalahUnit.sumber_data` dan `BuktiProker` jenis DATA_SUMBER, dengan isi persis daftar dokumen (1) sampai (11).

P13. **Rumus kapasitas** mengikuti rumus baku Depkes/Barber-Johnson, per unit dan per periode.
- **Ruangan dan TT:**
  - Ruangan unit adalah `pasien.Ruangan` dengan `unit_kerja` sama dengan unit atau turunannya.
  - TT adalah jumlah `Bed` aktif (bukan TIDAK_AKTIF).
- **Hari perawatan (HP)** dihitung dengan sensus tengah malam. Satu pasien dihitung per malam berada di bed; masuk dan keluar pada hari yang sama dihitung 1.
- **Pasien keluar (D)** mencakup pulang hidup dan meninggal (`DischargeRecord`).
- **Lama dirawat (LD)** = tanggal keluar − tanggal masuk; masuk dan keluar pada hari yang sama dihitung 1.

| Metrik | Rumus |
|---|---|
| BOR | HP / (TT × hari periode) × 100 |
| AvLOS | ΣLD / D |
| TOI | (TT × hari periode − HP) / D |
| BTO | D / TT |

- **Pembagi nol:** bila D = 0 atau TT = 0, nilainya "Tidak tersedia" disertai alasannya. Nilai 0 tidak boleh ditampilkan.
- **Pita ideal Depkes:** ditampilkan sebagai acuan, yaitu BOR 60–85%, AvLOS 6–9 hari, TOI 1–3 hari, dan BTO 40–50 kali per tahun. BTO bulanan tidak diberi pita. [konfirmasi]
- **Volume kunjungan:** jumlah `KunjunganPasien` per unit per bulan.
- **Ruangan RANAP belum dipetakan:** ruangan yang `unit_kerja`-nya kosong dilaporkan sebagai "Ruangan belum dipetakan".

P14. **BSC.**
- **Pilihan perspektif:** tetap empat, sesuai Bab 4: Keuangan, Pelanggan, Proses Bisnis Internal, serta Pembelajaran & Pertumbuhan.
- **SasaranBSC:** di-seed dari tabel Bab 4, termasuk KPI, target teks, dan EP teks. Bisa diubah `ADMIN_RS`.
- **Isian kegiatan:** pilihan perspektif dapat diisi manual, dipilih dari master SasaranBSC, atau dari saran AI yang bisa disunting.
- **IMUT:** indikator yang DISETUJUI di Tahap 6 otomatis muncul sebagai pilihan indikator di tabel BSC.

P15. **USG.** U, S, dan G masing-masing 1–5; skor USG adalah jumlahnya (3–15), mengikuti contoh dokumen 5+5+4 = 14.
- **Peringkat:** skor USG turun, lalu skor risiko (dampak × probabilitas, memakai fungsi tingkat risiko yang dipakai `RisikoUnit`) turun, lalu waktu dibuat naik.
- **Tampilan:** 10 teratas sebagai "Masalah Prioritas".
- **Roll-up:** program L3, L2, dan L1 menampilkan peringkat gabungan masalah dari program turunan.
- **Rubrik:** dokumen menjanjikan rubrik tetapi tidak memuatnya, jadi diisi sebagai berikut. [konfirmasi]

| Nilai | Urgency | Seriousness | Growth |
|---|---|---|---|
| 1 | Dapat ditunda lebih dari 12 bulan | Dampak sangat kecil | Tidak berkembang |
| 2 | Perlu ditangani dalam 6–12 bulan | Kecil, administratif | Lambat |
| 3 | Dalam 3–6 bulan | Sedang, mutu layanan menurun | Sedang |
| 4 | Dalam 1–3 bulan | Besar: potensi cedera, keluhan, atau kerugian | Cepat |
| 5 | Segera (< 1 bulan) | Sangat besar: sentinel, kematian, atau temuan akreditasi | Sangat cepat, berulang, dan meluas |

P16. **Masalah dari data.** Layanan `kandidat_masalah(program)` menghasilkan usulan deterministik:
- indikator Merah atau Kuning;
- jenis insiden terbanyak;
- risiko tingkat tinggi atau ekstrem;
- EP dengan skor self-assessment 0;
- butir survei dengan rerata < 3,5;
- BOR di luar pita ideal.

Tombol POST "Jadikan masalah" membuat `MasalahUnit` dengan sumber data yang sudah terisi.
- **Dari dokumen unggahan:** "N masalah per dokumen" diekstrak AI (P23), hasilnya berupa usulan yang bisa disunting dan tidak tersimpan otomatis.
- **Analisis lanjut:** "RCA otomatis per masalah" dan "FMEA otomatis" diwujudkan sebagai tombol POST yang membuat atau menautkan `RisikoUnit` dengan `metode_evaluasi` RCA atau FMEA terisi. Analisisnya memakai layar RCA/FMEA yang sudah ada.
- **Masalah menjadi indikator:** tombol "Buat indikator" membuka form `IndikatorMutu` yang sudah terisi (jenis IMU, unit, nama dari masalah). Setelah disimpan, indikator tertaut sebagai `ProgramIndikator` berstatus USULAN.

P17. **Benchmarking empat metode.**
1. **Tren internal (otomatis):** rerata tahun berjalan dibandingkan tahun lalu.
2. **RS setara:** nilai dan sumber diisi manual, ditampilkan anonim "RS Pembanding A/B".
3. **Standar nasional/regulasi:** otomatis dari target INM bila jenisnya INM, selain itu manual.
4. **Praktik terbaik:** teks manual atau saran AI.

**Analisis efisiensi:** per kegiatan dibandingkan Σ realisasi biaya dengan RAB (rasio realisasi), lalu perubahan capaian indikator tertaut sebelum dan sesudah kegiatan.

P18. **Statistik.**
- **Run chart:** capaian bulanan dengan garis median. Aturan IHI: shift ≥ 6 titik beruntun di satu sisi median (titik pada median tidak dihitung), trend ≥ 5 titik naik atau turun beruntun.
- **Control chart:** p-chart untuk indikator tipe persen yang punya N/D. Garis tengahnya p̄ = ΣN/ΣD, batasnya p̄ ± 3√(p̄(1−p̄)/Dᵢ), dipotong ke rentang [0, 1]. Titik di luar batas ditandai.
- **Histogram:** distribusi capaian bulanan semua unit untuk satu indikator, 10 kelas.
- **Pareto:** insiden per jenis atau lokasi, dan masalah per sumber data, berupa batang turun dengan garis kumulatif %.
- **Disparitas antar-unit:** memakai `api_indikator_komparasi_unit` yang ada.
- **Disparitas antar-shift:** hanya dari data yang memang ber-shift (logbook IGD dan isian manual `DataUnitTahunan`). Tanpa data, ditampilkan "data shift tidak tersedia".

P19. **TOR dan Gantt.**
- **TOR:** per kegiatan dengan tujuh isian (latar belakang, tujuan, sasaran, metode, jadwal, biaya dari RAB, PJ). TOR bisa diunggah dan diunduh, serta diekspor ke .docx.
- **Gantt:** tabel 12 kolom (Januari–Desember) dengan sel terarsir pada bulan terjadwal, tanpa pustaka JS, beserta kolom PJ. Bentuk yang sama dipakai di PDF dan .docx.

P20. **RAB dan ekspor.**
- **Mode anggaran program:** RUTIN ("Tanpa Biaya Tambahan") atau USULAN_RAB.
- **Mode USULAN_RAB:** setiap kegiatan wajib memiliki ≥ 1 `ItemRAB` atau ditandai `tanpa_biaya`. Ini peringatan, bukan penghalang pengajuan.
- **Ekspor .xlsx:** RAB per program dan konsolidasi per L3, L2, dan L1, ditambah matriks Renop.
- **"Billing keuangan":** ditafsirkan sebagai berkas ekspor untuk bagian keuangan, bukan integrasi sistem.

P21. **Pelaksanaan dan UANG.**
- **Pencatatan:** per kegiatan per bulan terjadwal, statusnya DILAKUKAN atau TIDAK_DILAKUKAN; alasan wajib bila tidak dilakukan.
- **Bukti:** multi-unggah per jenis UANG (Undangan, Absensi, Materi, Notulensi), plus Laporan dan Lainnya, dan tiap bukti bisa ditautkan ke EP.
- **Laporan kegiatan:** PDF dibuat otomatis per pelaksanaan.
- **Tenggat:** realisasi bulan M tepat waktu bila dicatat sampai tanggal 5 bulan M+1. Lewat dari itu tetap diterima, tetapi `terlambat=True`.
- **Rapat monev bulanan:** tanggal ideal 1–5; setelah tanggal 5 muncul pengingat "Rapat bulanan belum dicatat".
- **RTM:** per triwulan.

P22. **Penilaian kinerja (Tahap 10).** Skor 0–100 per unit per tahun. Dokumen hanya memberi kategori, jadi bobotnya diisi sebagai berikut. [konfirmasi]

| Bobot | Komponen | Cara hitung |
|---|---|---|
| 40% | Capaian indikator | Rerata pencapaian % IMUT program, dibatasi 100 |
| 30% | Realisasi kegiatan | Bulan DILAKUKAN dibagi bulan terjadwal yang sudah lewat |
| 15% | Insiden | Rerata ketepatan lapor ≤ 48 jam dan ketepatan investigasi sesuai tenggat grading |
| 15% | Kelengkapan bukti UANG | Pelaksanaan DILAKUKAN dengan 4 jenis UANG lengkap |

- **Komponen tanpa data:** dikeluarkan, lalu bobot sisanya dinormalkan.
- **Kategori dokumen:** 0–50 Buruk (merah), 51–85 Baik (hijau), 86–100 Sangat Baik (biru).
- **L3, L2, L1:** rerata skor unit turunan.

P23. **AI.** Tombol "Saran AI" ada di semua isian naratif:
- bab Pendahuluan, Latar Belakang, dan Tujuan;
- masalah dari dokumen;
- profil indikator 20 elemen;
- mitigasi dan rincian kegiatan;
- TOR;
- praktik terbaik;
- narasi benchmarking.

Aturan bersama:
- **Pemanggilan:** lewat `ai_service`, dengan sanitasi data medis dan `AuditLog`.
- **Hasil:** hanya mengisi textarea dan tidak pernah tersimpan tanpa klik Simpan.
- **Jejak sumber:** `sumber_isian[field]` diisi AI; bila pengguna menyunting setelahnya, nilainya berubah menjadi MANUAL.
- **Gerbang:** aktif hanya bila `ai_enabled` dan `ai_enable_proker` menyala dan kunci DeepSeek tersedia. Bila tidak, tombol disembunyikan.
- **Ekstraksi masalah dari dokumen:** hanya untuk PDF berteks, memakai pembaca teks yang ada di `dokumen_parser`.

P24. **Generator dokumen.**
- **Struktur:** layanan `susun_dokumen(program)` menghasilkan struktur netral (judul, bab, paragraf, tabel), lalu dirender ke PDF (reportlab) dan .docx (python-docx).
- **11 Bab (L1–L3):** mengikuti tabel pemetaan Bab 5 dokumen, mulai dari Kop dan identitas regulasi, Bab I sampai Bab XI. Bab XI memuat blok tanda tangan drafter, reviewer L3, reviewer L2, dan Direktur Utama, tanpa komite.
- **Lembar RK-UNIT (L4):** mengikuti tiga blok wireframe: (A) data tervalidasi dan rekap insiden, (B) prioritas USG dan IMUT dengan target TW, (C) kegiatan, jadwal 12 bulan, dan opsi anggaran. Lampiran matriksnya memuat kegiatan, RAB, Gantt, dan EP.
- **Bab kosong:** ditulis "Belum diisi", tidak dikarang.
- **Laporan triwulan program:** PDF berisi lampu indikator per TW, realisasi kegiatan, status RTL, dan rekap insiden, dipakai sebagai bahan RTM.

P25. **Istilah insiden.** Sesuai PMK 11/2017, KPC adalah Kondisi Potensial Cedera.
- **Label:** pilihan `KPC` di `InsidenKeselamatan` diganti; kodenya tetap, jadi tidak perlu migrasi data.
- **Rekap insiden:** memakai urutan KPC (KPCS), KNC, KTC, KTD, Sentinel, dan K3. K3 diambil dari `sdm.InsidenK3Pegawai` secara baca-saja.

P26. **Tenggat insiden.**
- **Ketepatan lapor:** `dilaporkan_at − diketahui_at ≤ 48 jam`. Bila `diketahui_at` kosong, statusnya "tidak dapat dinilai".
- **Tenggat investigasi** dihitung dari `grading_at`, mengikuti Pedoman Pelaporan IKP (KKP-RS). [konfirmasi]

| Grading | Tenggat | Jenis investigasi |
|---|---|---|
| BIRU | 7 hari | Investigasi sederhana |
| HIJAU | 14 hari | Investigasi sederhana |
| KUNING | 45 hari | RCA |
| MERAH | 45 hari | RCA |

- **Pelacakan:** status terlambat dihitung saat dibaca dan tampil di rekap. `grading` diisi Kepala Instalasi atau Kepala Bangsal sesuai Tahap 2.

P27. **Survei kepuasan.**
- **Instrumen:** "Survei Kepuasan Pasien/Keluarga Rawat Inap" di-seed dari dokumen. Isinya 16 butir (D1–D3, P1–P3, G1–G3, F1–F3, T1–T4) dalam 5 variabel, skala 1–5 dengan label persis dokumen, plus isian identitas kunjungan dan dua saran terbuka.
- **Mode publik:**
  - diakses lewat `TautanSurvei` (token acak per unit) dan kode QR;
  - tidak memakai login;
  - tidak meminta nama atau No. RM (minimisasi data);
  - dibatasi 5 kiriman per IP-hash per unit per jam, memakai field honeypot, dan tetap memakai CSRF.
- **Mode petugas:** login, dan No. RM opsional.
- **Rekap:**
  - Indeks kepuasan per butir, per variabel, dan total = rerata / 5 × 100.
  - % puas = proporsi jawaban ≥ 4.
- **Pengumpanan indikator:** indeks total dapat diumpankan ke indikator kepuasan unit lewat tombol POST "Catat ke indikator" per bulan.
- **Rawat jalan:** instrumen rawat jalan tidak di-seed karena tidak ada di dokumen.

P28. **Palet modul.** Halaman PMKP memakai palet dokumen yang dibatasi lingkupnya lewat kelas `.modul-pmkp` dan variabel CSS lokal. Tema global (DESIGN.md) tidak berubah.
- **Navy `#1E3A5F`:** bilah Zona 1 dan tombol primer modul. Teks putih di atas navy memiliki kontras 11,5:1.
- **Kuning `#FACC15`:** penanda langkah aktif dan lencana. Teks navy di atasnya memiliki kontras 7,5:1.
- **Kuning muda `#FEF9C3`:** panel warisan.
- **Larangan:** teks kuning di atas putih tidak boleh dipakai.

P29. **Menu kanan atas.**
- **Topbar:** mendapat dropdown "Program Kerja" berisi program dalam lingkup pengguna untuk tahun berjalan dan tahun depan, dikelompokkan per jenis.
- **Dokumen terunggah:** dropdown "Dokumen" yang menampilkan dokumen terunggah dan tautan unduhnya memakai Pusat Berkas yang sudah ada.
- **Zona 1 layar program:** "Menu Akses/Unit" menampilkan jenis dokumen sesuai jenjang unit terpilih, beserta pilih "Tahun".

P30. **Indikator contoh dan seed.**
- **Perintah `seed_proker_master`:** idempoten, berisi `SasaranBSC` (4 baris) dan instrumen survei.
- **Perintah `seed_kamus_indikator_contoh`:** idempoten dan opsional. Isinya 5 indikator contoh Bangsal Penyakit Dalam (Melati) dari "Master Kamus Indikator", lengkap dengan profil, capaian 2026, dan target TW 2027.
  - Indikator ditempelkan ke unit `BANGSAL-INTERNA` bila ada.
  - Bila sudah ada indikator dengan nama sama di unit itu, indikator tidak digandakan; hanya profil kosongnya yang dilengkapi.
  - Angka capaian 2026 diperlakukan sebagai data contoh.

## 7. Urutan kerja (fase)

| Fase | Isi | Bergantung pada |
|---|---|---|
| 0 | Fondasi: field jenjang/induk dan perintah pemetaan (P1), layar Struktur Perencanaan, cascading (P2), `PenugasanPMKP` dan `proker_akses`, menu topbar (P29), palet (P28), label KPC (P25), flag AI | – |
| 1 | Inti Program Kerja: `ProgramKerja`, penomoran, pewarisan, alur status, gatekeeping (P3–P7), layar 3 zona dengan stepper, isian bab | 0 |
| 2 | Data dan masalah: `DataUnitTahunan` (P12), kapasitas (P13), `MasalahUnit`, USG dan prioritas (P15), kandidat masalah, tautan RCA/FMEA (P16) | 1 |
| 3 | Indikator: profil 20 elemen (P10), `TargetIndikator`, `ProgramIndikator` dan persetujuan atasan, seed contoh (P30) | 1 |
| 4 | Validasi PMKP 5 (P11) dan tenggat insiden, grading, rekap IKP dan K3 (P25, P26) | 3 |
| 5 | Perencanaan: BSC (P14), kegiatan, jadwal, RAB, TOR, Gantt (P19, P20) | 3 |
| 6 | Pelaksanaan dan monev: pelaksanaan dan UANG (P21), rapat dan RTM, lampu (P8), RTL Merah 2 bulan (P9), roll-up | 5 |
| 7 | Analisis: statistik (P18), benchmarking dan efisiensi (P17), dasbor kapasitas, kinerja unit (P22) | 6 |
| 8 | Keluaran: generator 11 Bab dan Lembar RK-UNIT (PDF dan .docx), laporan triwulan, ekspor .xlsx (P24) | 6 |
| 9 | Survei kepuasan (P27) dan bantuan AI (P23) | 2, 3, 5 |
| 10 | Verifikasi menyeluruh: regresi per aplikasi, uji peramban tiga zona (desktop dan tablet), ops produksi (migrasi, seed, `petakan_jenjang_proker --dry-run`) | semua |

Gerbang gatekeeping AJUKAN untuk RK-UNIT ditulis pada Fase 1 sebagai fungsi yang menerima pemeriksa. Pemeriksa tervalidasi (Fase 4), USG (Fase 2), dan Merah tanpa RTL (Fase 6) didaftarkan saat fasenya selesai, sehingga setiap fase tetap bisa dirilis.

## 8. Hal yang menunggu keputusan pengguna

1. Semua butir bertanda [konfirmasi]:
   - BID-YANMED dan BID-KEP sebagai dua L2 (P1);
   - pita Depkes (P13);
   - rubrik USG (P15);
   - bobot kinerja (P22);
   - tenggat investigasi per grading (P26).
2. Laporan Mutu masih memakai persetujuan "Komite Mutu", sedangkan dokumen mengasumsikan tanpa komite. Pilihannya: dibiarkan, atau langkahnya diganti menjadi fungsi mutu struktural.
3. Ambang lampu Pusat Kontrol 90/70 berbeda dengan ambang PMKP 100/85: diseragamkan atau dibiarkan.
4. Instrumen survei rawat jalan belum ada di dokumen. Survei ini juga dibutuhkan modul Bedah (indikator kepuasan rawat jalan).

## 8a. Ruling manajer atas temuan penulisan plan (2026-12-12)

Teks persis dokumen sumber yang wajib dikutip ada di `docs/sumber/2026-12-12-kutipan-proker-v5.md`:
- Sumber Data 1–11 dan 5 kelompok data;
- tabel Tahap 1–10 (urutan stepper);
- struktur dan hak akses Bab 3;
- BSC dan PMKP 5 Bab 4;
- pemetaan 11 Bab (Bab 5);
- wireframe Bab 6;
- Master Kamus 5 indikator;
- instrumen survei.

Daftar ruling:

- **R1.** Prefiks URL modul adalah `/proker/`.
- **R2.** Lingkup memakai fungsi baru `struktur.turunan_ids(unit)` yang mengikuti `induk_proker` sampai kedalaman berapa pun. `unit_scope_ids` lama tidak diubah.
- **R3.** Rumus kapasitas berada di `proker_services/kapasitas.py` dengan sensus tengah malam per unit. `sdm.compute_bor` tidak diubah.
- **R4.** Logika tingkat risiko diangkat menjadi fungsi bebas `tingkat_risiko(skor)` di `risiko_models.py`.
  - `RisikoUnit.risk_level` memanggil fungsi itu.
  - Tes risiko yang ada wajib tetap hijau tanpa perubahan harapan.
- **R5.** Profil 20 elemen mengikuti tabel P10.
- **R6.** Kutipan persis diambil dari berkas `docs/sumber` di atas.
- **R7.** `BuktiProker` dibuat di Fase 2. FK pemilik ditambah bertahap di Fase 5 dan 6, dan `CheckConstraint` "tepat satu pemilik" diganti di migrasi fase itu.
- **R8.** "Otomatis tertaut ke EP":
  - **Pencerminan bukti:** saat `BuktiProker` diberi EP, sistem membuat salinan `EvidenceFile` yang menunjuk path penyimpanan yang sama (tanpa unggah ulang), mengikuti pola `link_existing_doc`/Pusat Berkas.
  - **Pemilihan `EvidenceReq`:**
    - Bila EP hanya punya satu `EvidenceReq`, sistem memilihnya otomatis.
    - Bila lebih dari satu, pengguna wajib memilih.
  - **Hasil:** bukti tampil di halaman EP.
  - **Penghapusan:** menghapus `BuktiProker` tidak menghapus salinan `EvidenceFile` yang sudah dipakai penilaian; salinannya hanya diberi tanda "sumber dihapus".
- **R9.** Model `BenchmarkIndikator` ditambahkan: indikator, tahun, metode (INTERNAL/RS_SETARA/NASIONAL/PRAKTIK_TERBAIK), nilai (null), sumber, label_anonim, catatan, `sumber_isian`.
- **R10.** Field `IndikatorMutu.definisi_diubah_at` dipakai untuk pemicu PERUBAHAN_DEFINISI dan diisi di `save()` bila field definisi berubah.
- **R11.** `dilaporkan_at` baris lama diisi dari `created_at` lewat `RunPython` yang dapat dibalik.
- **R12.** `teks_pdf(berkas, maks_halaman=20)` ditambahkan di `dokumen_parser` untuk ekstraksi masalah. Fungsi lama tidak berubah.
- **R13.** Batas survei publik dihitung dari tabel `ResponSurvei` (IP di-hash dengan salt `SECRET_KEY`), bukan cache. IP diambil lewat `extract_client_ip` yang sudah ada.
- **R14.** Fase 10 wajib menjalankan `petakan_jenjang_proker --dry-run` di produksi lewat workflow ops dan melampirkan hasilnya ke laporan sebelum pemetaan nyata dijalankan.
- **R15.** Urutan stepper mengikuti tabel "Ringkasan Alur" (Tahap 1–10) di berkas kutipan.

Ruling tambahan dari tinjauan plan hasil revisi:

- **R16.** `definisi_diubah_at` (TB-1) juga terisi saat `save(update_fields=...)` memuat field definisi. Caranya: `definisi_diubah_at` ditambahkan ke `update_fields`. Bila tidak ada field definisi yang ikut, query pembanding dilewati.
- **R17.** Capaian tahunan yang tidak berasal dari data bulanan (data sebelum sistem dipakai, atau data contoh) disimpan di model `CapaianTahunanManual`, bukan sebagai `CatatanIndikator` palsu. Baris bulanan dibaca lampu (P8/P9), run chart (P18), dan pemicu validasi BARU (P11).
  - Layanan `capaian_tahun` mendahulukan data bulanan bila ada.
  - Teks rumus Master Kamus tidak disalin ke field lain. Elemen 12 diturunkan dari `tipe_pengukuran` dan `faktor_pengali`.
- **R18.** Survei tidak menyimpan nama responden pada mode apa pun (P27). Mode petugas hanya menyimpan No. RM opsional.
- **R19.** Dimensi mutu 5 indikator contoh [konfirmasi]:

| No | Indikator | Dimensi |
|---|---|---|
| 1 | Asesmen awal ≤ 24 jam | `TEPAT_WAKTU` |
| 2 | Kebersihan tangan | `AMAN` |
| 3 | Identifikasi pasien | `AMAN` |
| 4 | Komunikasi SBAR | `AMAN` |
| 5 | Pelaporan insiden ≤ 2x24 jam | `TEPAT_WAKTU` |

## 9. Fokus review

1. Lingkup dan IDOR: pengguna unit A tidak boleh membaca atau mengubah program, bukti, atau survei unit B lewat id di URL atau POST.
2. Pembagi nol dan data kosong pada BOR/AvLOS/TOI/BTO, p-chart dengan D = 0, dan lampu dengan target 0.
3. Persetujuan oleh orang yang salah jenjang, pengajuan ganda yang bersamaan, dan penomoran bersamaan.
4. Formulir survei publik: spam, token tidak aktif, dan unggahan atau isian yang memuat skrip.
5. GET yang menimbulkan efek samping (pembuatan RTL atau masalah otomatis) dilarang.
