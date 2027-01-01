# Pembenaran Poli Bedah Langkah 7 sampai 10 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Langkah 7 sampai 10 Poli Spesialis Bedah berisi menu yang diminta dokumen 2026-12-25, lapisnya benar-benar berbeda, dan hidup untuk akun yang berwenang (termasuk perawat), bukan hanya DPJP.

**Architecture:** Mesin alur poli yang sama (`pasien/poli_workflow_views.py`, `pasien/workflow_schemas.py`, `pasien/services/*`) dipertahankan. Matriks kewenangan menjadi per poli, tampilan mengenal tiga lapis, asuhan PPA pindah dari draf Langkah 9 ke tabel sendiri `AsuhanPpa` yang diisi di Langkah 8, dan panel Langkah 7, 9, 10 ditata ulang memakai layanan yang sudah ada. Poli Jantung dan IGD tidak berubah.

**Tech Stack:** Django 6.1, Python 3.12, PostgreSQL (Supabase, RLS) di produksi, SQLite di tes lokal, JavaScript tanpa kerangka di `static/js/poli-*.js`, Playwright untuk uji peramban di GitHub Actions.

**Spec:** `docs/sumber/2026-12-25-kutipan-pembenaran-bedah-langkah-7-10.md` (dirujuk sebagai K-n). Latar: `docs/analisis/2026-12-19-poli-bedah-v23-nilai-ulang.md`.

## Sebab keluhan (hasil baca kode, dasar plan)

| Keluhan | Sebab |
|---|---|
| Langkah 7: Lapis 1 dan "Lapis 1 + 2" sama saja | Ketujuh isian Langkah 7 berlapis 1; panel order tidak ikut tombol lapis |
| Langkah 7: tidak ada dropdown order | Dropdown kategori hanya dirender untuk dokter (`can_order`); pelapor memakai akun Perawat Poli |
| Langkah 8 "tidak sesuai harapan" | Perawat tidak berwenang mengisi Langkah 8 sama sekali; asuhan keperawatan ada di Langkah 9; hanya dua lapis; petunjuk salah "DPJP Sp.JP"; "Bantuan AI (belum tersedia)" ditanam mati |
| Langkah 9 tidak sesuai urutan | Kategori rencana, CPPT, tindakan, dan panel kanan menumpuk tanpa lapis; tindakan poli hanya muncul bila klasifikasi Bedah Minor; panel kanan membaca isian Jantung |
| Langkah 10 "belum hidup" | `FILL_ROLES[10] = {DPJP}`: seluruh isian terkunci untuk perawat; bed diisi nomor id, isian rujukan selalu tampil |

## Yang sudah ada dan dipakai ulang (jangan dibuat ulang)

Paket order, katalog tiga tingkat, order non-katalog, hasil eksternal, consent penunjang tanpa tanda tangan, nilai rujukan saat kursor (`nilai_rujukan.py`), nilai kritis dan eskalasi, alokasi jasa/alat (`alokasi_tagihan.py`), shadow billing, pintasan ICD-10, master SDKI/SLKI/SIKI/DRP dan pemetaan 3S, alur per klasifikasi (`poli_bedah_alur.py`), e-Resep dan CDSS, form IBS lengkap (puasa, darah, anestesi, consent TTE, site marking, daftar periksa), SKDP dan booking kontrol, CPPT SOAP/ADIME dengan status, batas 24 jam, QR, dan verifikasi DPJP, dikte, stylus, draf lokal, kunci idle, master tindakan poli dengan BMHP dan stok, dokumen Langkah 10, laporan insiden otomatis.

## Global Constraints

- Hanya `RAJAL_BEDAH` yang berubah perilaku. Semua tes `pasien/tests_poli_*.py` (Jantung) dan IGD tetap lulus tanpa diubah.
- Kewenangan ditegakkan di layanan, bukan di template. Tiap jalur tulis baru: login, lingkup unit lewat `get_visit`/`authorize_visit`, peran, status kunjungan, workflow belum FINAL. Penolakan peran = 403.
- Langkah 7 sampai 10 tetap menuntut tepat satu DPJP aktif (ADR 0003 tidak diubah). Finalisasi, tanda tangan medis, dan addendum tetap hanya DPJP.
- AI selalu draf: tidak pernah menyimpan sendiri, hanya kode dari kandidat yang dikirim server, tanpa nama, nomor RM, tanggal lahir, atau teks bebas pasien ke penyedia. Mati bila `ai_poli_aktif()` salah.
- Tidak ada angka klinis, tarif, atau nilai rujukan karangan. Yang belum ditetapkan RS ditulis "belum ditetapkan".
- Tabel baru: migrasi RLS terpisah pola `pasien/migrations/0080_rls_paket_inacbg.py`. Migrasi hanya menambah.
- Bahasa layar Indonesia, tanpa tanda pisah panjang, tanpa kode langkah internal ("S9-L1-09") pada teks baru.
- Target sentuh minimal 48 x 48 px pada kontrol baru; layar 375 px tidak bergulir mendatar; label untuk setiap kontrol.
- Tes lokal hanya dari akar worktree ini, satu kelompok pada satu waktu (memori komputer sempit). Regresi penuh di GitHub Actions.
- Berkas statis: setelah JS/CSS berubah jalankan `collectstatic` seperti commit `dc3174c` pada task penutup saja.
- Repo publik: tidak ada nama pasien, sandi, atau rincian kelemahan keamanan di commit, komentar, dan PR.
- Commit berakhir dengan `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>` atau model pelaksana.

## Keputusan yang diambil (dilaporkan ke pengguna di akhir)

- P1. Perawat mengisi Langkah 10 (kondisi akhir, respons, TTV, kestabilan, insiden); disposisi dan penutupan tetap DPJP.
- P2. Perawat tidak mengirim order penunjang; ia mengusulkan, DPJP menyetujui satu ketukan lalu order dikirim dan ditagih atas nama DPJP.
- P3. Tombol lapis bersifat kumulatif: "Lapis 1", "Lapis 1 + 2", dan pada Langkah 8 dan 9 "Lapis 1 + 2 + 3".
- P4. Psikolog dan rohaniawan menjadi profesi akun baru; rohaniawan mencatat pendampingan, bukan diagnosis medis.
- P5. Bila klasifikasi bukan Bedah Minor, Lapis 3 Langkah 9 hanya menerima tindakan tidak invasif; pada Operasi Cito panel ditutup dengan arahan IGD/IBS.
- P6. Isi brosur penunjang adalah teks baku per kelompok pemeriksaan yang ditulis tim pengembang; layar menandainya "perlu ditinjau klinisi" sampai disahkan.
- P7. Data asuhan lama pada draf Langkah 9 tetap terbaca; tidak dipindahkan otomatis.

## Review Focus

1. Perawat menyimpan Langkah 10 ketika DPJP sudah mengisi disposisi: isian DPJP tidak boleh hilang atau dianggap diubah perawat. (Task 1)
2. Order usulan disetujui dua kali, atau item sudah nonaktif saat disetujui: tepat satu order, penolakan yang terbaca. (Task 4)
3. Dua PPA menulis asuhan pada saat yang sama: keduanya tersimpan, tidak ada "konflik versi". (Task 6)
4. Katalog lama di produksi (seed baru belum dijalankan): Langkah 7 tetap berfungsi dengan kelompok lama. (Task 3, 4)
5. Kunjungan lama yang sudah FINAL atau yang asuhannya di Langkah 9 dibuka: tampil lengkap dan hanya baca. (Task 7, 9)

---

### Task 1: Matriks kewenangan per poli dan profesi baru

**Files:**
- Modify: `pasien/services/poli_rbac.py`, `pasien/workflow_schemas.py` (Langkah 8 dan 10 Bedah), `pasien/poli_workflow_views.py`, `pasien/services/penunjang_eksternal.py`, `accounts/models.py`, `templates/pasien/_poli_field.html`
- Create: `accounts/migrations/0010_profesi_psikolog_rohaniawan.py`, `pasien/tests_bedah_kewenangan_710.py`
- Modify tests: `pasien/tests_bedah_rbac.py`, `pasien/tests_bedah_step10.py`, `pasien/tests_bedah_step8.py`

**Interfaces — Produces:**
- Konstanta peran `PSIKOLOG = 'PSIKOLOG'`, `ROHANIAWAN = 'ROHANIAWAN'`; `PROFESI_CHOICES` bertambah `('PSIKOLOG', 'Psikolog Klinis')`, `('ROHANIAWAN', 'Rohaniawan')` sebelum `LAINNYA`.
- `fill_roles(step: int, visit=None) -> frozenset`: Bedah memakai `FILL_ROLES_BEDAH`, selain itu `FILL_ROLES`.
- `FILL_ROLES_BEDAH`: sama dengan `FILL_ROLES` kecuali 8 = {PERAWAT, DPJP, FARMASI, GIZI, FISIOTERAPI, PSIKOLOG, ROHANIAWAN}, 9 = `FILL_ROLES[9] | {PSIKOLOG, ROHANIAWAN}`, 10 = {PERAWAT, DPJP}.
- `label_peran(role: str, visit=None) -> str`: DPJP di Bedah = `DPJP Sp.B`.
- `bisa_finalisasi(user, visit, workflow) -> bool`: peran DPJP dan `alasan_hanya_baca(..., 10, ...)` kosong.
- `StepField.roles` Bedah: semua isian medis Langkah 8 selain `input_mode` = `{'DPJP'}`; Langkah 10 `disposisi_bedah`, `disposisi_poli`, `disposisi_alasan`, `disposisi_rs_tujuan`, `disposisi_stabilisasi` = `{'DPJP'}`.
- `_mark_locked` menambah `locked_by` (teks peran); template menampilkan "Diisi oleh DPJP." di bawah kontrol terkunci.

- [ ] **Step 1: Tulis tes gagal** di `tests_bedah_kewenangan_710.py`:
  - `test_perawat_mengisi_langkah_10_tanpa_disposisi`: POST Langkah 10 oleh perawat dengan kondisi akhir, enam TTV, `stabil_disposisi_bedah`, insiden `TIDAK_ADA` = 200 dan tersimpan.
  - `test_perawat_mengirim_disposisi_ditolak_403` dan draf tidak berubah.
  - `test_simpan_perawat_tidak_menghapus_disposisi_dpjp`: DPJP menyimpan disposisi PULANG, perawat menyimpan TTV, `draft_payload['10']['disposisi_bedah'] == 'PULANG'`.
  - `test_perawat_tidak_melihat_dan_tidak_dapat_finalisasi`: halaman Langkah 10 tanpa `data-poli-action="finalize"`; aksi `sign`/`finalize` = 403.
  - `test_petunjuk_menyebut_sp_b`: halaman Langkah 8 Bedah untuk kasir memuat `DPJP Sp.B` dan tidak memuat `Sp.JP`; halaman Jantung tetap `DPJP Sp.JP`.
  - `test_perawat_membuka_langkah_8_tanpa_banner_baca` dan isian medis terkunci dengan teks `Diisi oleh DPJP`.
  - `test_psikolog_dan_rohaniawan_dikenal`: `resolve_role` mengembalikan peran baru; Langkah 8 `fill` boleh di Bedah, 403 di Jantung.
  - `test_matriks_jantung_tidak_berubah`: `fill_roles(n, visit_jantung) == FILL_ROLES[n]` untuk 1..10.
- [ ] **Step 2: Jalankan**, `PYTHONUTF8=1 <venv>/python.exe manage.py test pasien.tests_bedah_kewenangan_710 --noinput`. Harapan: gagal.
- [ ] **Step 3: Implementasi** sesuai Interfaces. `authorize_step(action='fill')` dan `alasan_hanya_baca` memakai `fill_roles(step, visit)`; semua pemakai `FILL_ROLES[...]` langsung diganti kecuali definisinya. Perbarui harapan tes lama yang menyatakan perawat ditolak di Langkah 8 dan 10 Bedah.
- [ ] **Step 4: Jalankan** tes baru, `tests_bedah_rbac`, `tests_bedah_step8`, `tests_bedah_step10`, `tests_poli_rbac*`, `accounts`. Harapan: lulus.
- [ ] **Step 5: Commit** `feat(bedah): matriks kewenangan per poli, perawat hidup di Langkah 8 dan 10`.

### Task 2: Tiga lapis yang benar-benar berbeda

**Files:**
- Modify: `pasien/workflow_schemas.py`, `pasien/poli_workflow_views.py`, `templates/pasien/poli_workflow.html`, `static/js/poli-workflow.js`, `static/css/poli.css`
- Create: `pasien/tests_bedah_lapis.py`

**Interfaces — Produces:**
- `StepField.layer` menerima 3; `_layer_mode(request, role, lapis_maks)` mengembalikan `'L1' | 'L12' | 'L123'`; `?lapis=` menerima `1`, `12`, `123`.
- `lapis_maksimum(poli, step) -> int`: Bedah Langkah 8 dan 9 = 3, lainnya 2. Konteks `layer_modes` mengikuti; bawaan perawat `L1`, DPJP mode tertinggi, PPA lain di Langkah 8 `L12`.
- Setiap bagian layar bertanda `data-poli-layer="2"` atau `"3"` (di dalam atau di luar formulir) disembunyikan bila mode lebih rendah; konteks `fields_l3`, `layer3_filled`.
- Isian Langkah 7 `status_radiologi_bedah`, `interpretasi_radiologi_bedah`, `status_pa_bedah`, `interpretasi_pa_bedah`, `nomor_sediaan_pa`, `lokasi_pengambilan_pa` = lapis 2. Langkah 8 `klasifikasi_urgensi_bedah`, `indikasi_klasifikasi` = lapis 3.

- [ ] **Step 1: Tes gagal:**
  - `test_langkah_7_lapis_1_hanya_catatan` (isian PA/radiologi berada di dalam pembungkus lapis 2 yang `hidden` pada `?lapis=1`, tampil pada `?lapis=12`), dan kalimat "tidak memiliki isian Lapis 2" tidak ada di Langkah 7 sampai 10 Bedah.
  - `test_langkah_8_punya_tiga_mode`, `test_langkah_7_punya_dua_mode`, `test_jantung_tetap_dua_mode`.
  - `test_lapis_tak_dikenal_jatuh_ke_bawaan_peran`, `test_lapis_123_di_langkah_7_dibaca_12`.
  - `test_isian_lapis_3_terisi_tampil_ringkas_di_lapis_1`.
- [ ] **Step 2: Jalankan**, harapan gagal.
- [ ] **Step 3: Implementasi**; `setLayer` membaca nomor lapis dari atribut, tidak menghitung khusus lapis 2; tautan langkah dan URL ikut berubah; ringkasan "sudah terisi" untuk tiap lapis yang dilipat.
- [ ] **Step 4: Jalankan** tes baru, `tests_bedah_step*`, `tests_bedah_urgensi`, `tests_poli_langkah*`. Harapan: lulus.
- [ ] **Step 5: Commit** `feat(bedah): tombol lapis membedakan isi, Langkah 8 dan 9 tiga lapis`.

### Task 3: Katalog penunjang, tarif terurai, brosur

**Files:**
- Modify: `klinis/services/poli_bedah_seed.py`, `klinis/management/commands/seed_poli_bedah_penunjang.py` (hanya bila perlu), `pasien/services/poli_penunjang.py`, `pasien/poli_workflow_views.py` (`poli_penunjang_katalog`)
- Create: `pasien/services/brosur_penunjang.py`, `templates/pasien/cetak_brosur_penunjang.html`, `pasien/tests_bedah_brosur_penunjang.py`
- Modify tests: `klinis/tests_poli_bedah_penunjang*.py`

**Interfaces — Produces:**
- `katalog()` baru, `SOURCE_VERSION = 'SPEC-2026-12-25-POLI-BEDAH-LANGKAH-7'`, kelompok dan item persis K-10 sampai K-12 (laboratorium) dan K-29 sampai K-32 (radiologi, PA, pra-anestesi). Kode item lama yang maknanya sama dipertahankan. Kelompok Lapis 1: "Hematologi & Hemostasis (Pra-Bedah)", "Kimia Klinik, Ginjal & Elektrolit", "Imunoserologi & Penanda Tumor".
- Item baru: golongan darah ABO/Rhesus, GDP, HbA1c, albumin, Anti-HCV, CA 19-9, CA 125, PSA, barium enema, appendicogram, IVP, USG apendiks, USG soft tissue, USG mammae, USG tiroid, Doppler vaskular, CT-Scan abdomen/kepala/toraks masing-masing tanpa dan dengan kontras, kultur swab luka, konsultasi pra-anestesi, konsultasi penyakit dalam, konsultasi jantung.
- Item `butuh_consent=True`: semua CT kontras, FNAB, histopatologi. Seed tidak pernah mengubah `True` menjadi `False` dan tidak menghapus item; item atau kelompok lama yang tidak dipakai lagi menjadi tidak aktif.
- `estimasi_item(item, penjamin, hari=None) -> dict`: `{'nominal', 'jasa', 'alat', 'pembebanan'}`; `None` untuk yang belum ditetapkan. `pembebanan`: BPJS "Paket klaim INA-CBG, tarif riil dicatat sebagai shadow billing"; lainnya "Tagihan kasir pasien". Endpoint katalog menyertakan `estimasi` per item dan `lapis` (1 untuk cabang laboratorium, 2 lainnya).
- `brosur_penunjang.isi(item, penjamin) -> dict` dengan kunci `definisi, tujuan, manfaat, persiapan, prosedur, risiko, estimasi`; teks per kelompok dengan pengecualian per item (puasa GDP, tahan kencing USG abdomen bawah, kontras, FNAB/biopsi); `brosur_penunjang.TERTINJAU = False`.
- Rute `pasien:poli_brosur_penunjang` = `kunjungan/<pk>/asesmen-poli/penunjang/brosur/?item=<id>&item=<id>` GET, halaman siap cetak, semua peran baca unit itu.

- [ ] **Step 1: Tes gagal:** isi katalog per tabel K (nama kelompok dan item dibandingkan dengan daftar tertulis di tes), consent pada item yang disebut, seed dua kali tanpa perubahan, seed di atas katalog lama tidak menggandakan item dan order lama tetap menunjuk itemnya; estimasi dengan komponen, tanpa komponen, tanpa tarif, BPJS dan UMUM; brosur memuat tujuh bagian, "belum ditetapkan" bila tanpa tarif, tanda perlu ditinjau, dan 404 untuk item di luar awalan `bedah-` atau kunjungan unit lain.
- [ ] **Step 2: Jalankan**, harapan gagal. **Step 3: Implementasi. Step 4: Lulus** (`klinis.tests_poli_bedah_*`, `tests_bedah_penunjang_ui`, `tests_bedah_step7`, tes baru).
- [ ] **Step 5: Commit** `feat(bedah): katalog Langkah 7 sesuai dokumen, estimasi tarif, brosur penunjang`.

### Task 4: Layar Langkah 7 dua lapis, usulan perawat, jejak waktu

**Files:**
- Modify: `templates/pasien/_poli_penunjang.html`, `static/js/poli-penunjang.js`, `static/css/poli.css`, `pasien/models.py`, `pasien/services/poli_penunjang.py`, `pasien/ancillary_views.py`, `templates/pasien/laboratorium_dashboard.html`, `pasien/urls.py`, `pasien/poli_workflow_views.py`
- Create: `pasien/services/usulan_penunjang.py`, `pasien/migrations/0081_usulan_order_penunjang.py`, `0082_rls_usulan_order_penunjang.py`, `pasien/tests_bedah_penunjang_lapis.py`

**Interfaces — Produces:**
- Model `UsulanOrderPenunjang`: `kunjungan`, `item`, `prioritas`, `indikasi` (wajib, maks 4000), `persiapan` JSON, `status` (`MENUNGGU|DISETUJUI|DITOLAK`), `diusulkan_oleh`, `diusulkan_at`, `diputus_oleh`, `diputus_at`, `alasan`, `order` (OneToOne ke `OrderPenunjang`, null).
- `usulkan(visit, actor, items) -> list`, `setujui(usulan_id, visit, actor) -> OrderPenunjang` (memakai `order_batch`, sekali saja dengan `select_for_update`), `tolak(usulan_id, visit, actor, alasan)` (8 sampai 500 karakter).
- `OrderPenunjang.diterima_at`, `diterima_oleh`; `terima_order(order_id, actor)` di layanan, tombol "Terima" pada daftar kerja unit untuk order `DIPROSES`; hanya sekali, tercatat di `AuditLog`.
- Panel: Lapis 1 = judul "Order laboratorium", cabang laboratorium langsung terpilih, dropdown kelompok dan pemeriksaan; Lapis 2 = dropdown kategori radiologi, PA, pra-anestesi; order bebas/eksternal; hasil eksternal; "Nilai kritis dan pelaporan" untuk kunjungan ini (waktu temuan, lapor, read-back, diakui) dengan tautan ke `pasien:peringatan_kritis`; consent.
- Tabel order menampilkan "Order", "Diterima unit", "Hasil tervalidasi" (`created_at`, `diterima_at`, `result_recorded_at`) dan pecahan tarif; keranjang menampilkan jasa, alat dan BHP, pembebanan, serta tombol "Buat & Cetak Brosur Edukasi Penunjang" untuk isi keranjang atau order terpilih.

- [ ] **Step 1: Tes gagal:** perawat melihat dropdown Lapis 1 dan tombol "Usulkan ke DPJP", tidak ada "Kirim order"; dokter melihat "Kirim order"; radiologi hanya di pembungkus lapis 2; usulan disetujui membuat satu order atas nama DPJP dan satu tagihan; persetujuan kedua ditolak; item nonaktif ditolak dengan pesan; perawat menyetujui = 403; item `butuh_consent` tetap `DRAFT` sampai consent; unit lain 403/404; terima order hanya oleh unit tujuan dan hanya sekali; Jantung tidak menampilkan usulan; katalog lama tanpa kelompok baru tetap terender.
- [ ] **Step 2 sampai 4** seperti pola di atas (tes baru, `tests_bedah_penunjang_ui`, `tests_bedah_step7`, `tests_bedah_consent_penunjang`, `tests_poli_penunjang*`, tes daftar kerja penunjang).
- [ ] **Step 5: Commit** `feat(bedah): Langkah 7 dua lapis, usulan order perawat, jejak waktu unit`.

### Task 5: Informed consent penunjang dengan tanda tangan

**Files:**
- Modify: `pasien/models.py`, `pasien/services/consent_penunjang.py`, `templates/pasien/_poli_penunjang.html`, `static/js/poli-ttd-consent.js`, `pasien/urls.py`, `pasien/poli_workflow_views.py`
- Create: `pasien/migrations/0083_ttd_consent_penunjang.py`, `0084_rls_ttd_consent_penunjang.py`, `templates/pasien/cetak_consent_penunjang.html`, `pasien/tests_bedah_ttd_consent_penunjang.py`

**Interfaces — Produces:**
- `ConsentPenunjang.pemberi_info` (nama dokter, terisi dari akun DPJP), `penolakan` (bool).
- `TandaTanganConsentPenunjang`: bentuk sama dengan `TandaTanganConsent` tetapi penanda `PASIEN|WALI|SAKSI|DOKTER`, memakai pemeriksaan PNG yang sama (pindahkan ke fungsi bersama, jangan disalin).
- `catat_consent(order, actor, pemberi, hubungan='', saksi='', ttd=None, penolakan=False)`: penolakan membatalkan order `DRAFT` dengan alasan "Pasien menolak pemeriksaan" dan tidak menagih.
- Rute `pasien:poli_consent_penunjang_cetak` untuk formulir kosong terisi identitas (sebelum tanda tangan) dan versi bertanda tangan dengan QR verifikasi memakai pola `cppt_pengesahan`.

- [ ] **Step 1: Tes gagal:** cetak terisi nama pasien, pemeriksaan, dokter; tanda tangan tersimpan dan tampil di cetakan; PNG rusak atau lebih dari batas ditolak; penolakan membatalkan tanpa tagihan; `POLI_CONSENT_TTD_WAJIB=True` mewajibkan pasien/wali dan saksi; peran lain 403.
- [ ] **Step 2 sampai 4** seperti pola. **Step 5: Commit** `feat(bedah): consent penunjang bertanda tangan dan siap cetak`.

### Task 6: Asuhan PPA terstruktur (data dan layanan)

**Files:**
- Create: `pasien/asuhan_models.py`, `pasien/services/asuhan_ppa.py`, `pasien/migrations/0085_asuhan_ppa.py`, `0086_rls_asuhan_ppa.py`, `pasien/tests_bedah_asuhan_ppa.py`
- Modify: `pasien/models.py` (impor model, `DiagnosisKunjungan.ranah` + `FISIOTERAPI`, `PSIKOLOGI`, `ROHANI`), `pasien/services/poli_rbac.py` (`RANAH_DIAGNOSIS_*`), `pasien/services/igd_finalization.py` (salinan ke `IgdAssessmentRevision.snapshot`)

**Interfaces — Produces:**
- `AsuhanPpa`: `kunjungan`, `profesi` (`PERAWAT|GIZI|FARMASI|FISIOTERAPI|PSIKOLOGI|ROHANI`), `kode`, `nama`, `status` (`AKTIF|BARU|TERATASI|BERISIKO`), `isi` JSON, `sumber` (`MANUAL|MASTER|AI`), `disetujui_oleh` (terisi bila sumber AI), `dicatat_oleh`, `dicatat_at`, `diubah_oleh`, `diubah_at`, `active`.
- Bentuk `isi`:
  - PERAWAT: `data_mayor`, `data_minor`, `slki_kode`, `slki_nama`, `ekspektasi` (`MENINGKAT|MENURUN|MEMBAIK`), `kriteria`, `target_waktu` (teks, mis. "24 jam"), `siki`: daftar `{kode, nama, jenis}` dengan `jenis` `OBSERVASI|TERAPEUTIK|EDUKASI|KOLABORASI`, `fokus`.
  - GIZI: `etiologi`, `tanda_gejala`, `pes` (dihitung server), `preskripsi`, `monitoring`.
  - FARMASI: `masalah`, `penyebab`, `rencana`, `catatan`.
  - FISIOTERAPI, PSIKOLOGI, ROHANI: `temuan`, `tujuan`, `intervensi`, `evaluasi`.
- `simpan(visit, actor, profesi, data, pk=None) -> AsuhanPpa`, `hapus(visit, actor, pk, alasan)` (nonaktif, bukan dihapus), `daftar(visit) -> dict[profesi, list]`, `untuk_layar(visit, workflow) -> dict` (menggabungkan `ringkasan` lama Langkah 9 bila `AsuhanPpa` kosong, ditandai `warisan=True`), `profesi_boleh(user, visit, workflow) -> list`.
- Validasi: kode SDKI/SLKI/SIKI harus ada di master bila master berisi; IDNT/DRP mengikuti aturan `asuhan_bedah.validasi`; isian inti kosong ditolak per isian; paling banyak 10 asuhan aktif per profesi; DPJP boleh menulis semua profesi kecuali ROHANI; PPA lain hanya profesinya. Sumber AI hanya bila tiket AI sah (Task 8) dan AI aktif.

- [ ] **Step 1: Tes gagal** untuk tiap aturan di atas, ditambah: dua PPA menyimpan bergantian tanpa konflik versi workflow; workflow FINAL menolak; revisi final memuat asuhan; asuhan lama Langkah 9 terbaca sebagai warisan; kunjungan unit lain ditolak.
- [ ] **Step 2 sampai 4** seperti pola. **Step 5: Commit** `feat(bedah): asuhan multiprofesi terstruktur per profesi`.

### Task 7: Layar Langkah 8 baru

**Files:**
- Create: `templates/pasien/_poli_bedah_langkah8.html`, `static/js/poli-bedah-langkah8.js`, `pasien/tests_bedah_langkah8_ui.py`
- Modify: `templates/pasien/poli_workflow.html`, `pasien/poli_workflow_views.py`, `pasien/urls.py`, `pasien/workflow_schemas.py` (judul), `static/css/poli.css`, `templates/pasien/_poli_input_toolbar.html`

**Interfaces — Consumes:** Task 1, 2, 6. **Produces:**
- Judul `Penetapan Diagnosis Medis, Asuhan Keperawatan & Multiprofesi`.
- Dropdown "Diagnosis menurut profesi" (`Dokter, Perawat, Gizi, Apoteker, Fisioterapis, Psikologi, Rohaniawan`): bawaan sesuai login; profesi lain boleh dibuka tetapi hanya baca dengan nama PPA yang berwenang.
- Lapis 1: diagnosis kerja utama (daftar K-64 sampai K-71 menyaring pencarian ICD-10), sisi, kepastian, daftar sekunder/komorbid dengan tambah dan hapus. Lapis 2: tab Keperawatan (SDKI, SLKI, SIKI), Gizi (PES), DRP, dan tab profesi pendamping. Lapis 3: klasifikasi, dasar klasifikasi, fokus asuhan, alur lanjutan dengan tautan ke bagian Langkah 9 yang dibuka.
- Pada mode Master, SDKI mengusulkan SLKI/SIKI dari `usulan_3s`; pada mode Manual isian bebas diterima sesuai aturan Task 6. Setiap baris menampilkan sumber, pencatat, waktu.
- Rute: `pasien:poli_asuhan_simpan` (POST JSON), `pasien:poli_asuhan_hapus` (POST), memakai `_json` galat per isian seperti `poli_workflow_draft`.
- Daftar "Diagnosis utama" bebas (`diagnosa_utama`) dan `diagnosis_utama_bedah` tetap tersimpan untuk pembaca lama.

- [ ] **Step 1: Tes gagal:** perawat melihat formulir SDKI aktif, isian medis baca saja; menyimpan dua diagnosis keperawatan lewat rute; gizi, apoteker, fisioterapis, psikolog, rohaniawan masing-masing hanya formulirnya; DPJP melihat semuanya; galat per isian terbaca; nilai pengguna selalu di-escape; kunjungan FINAL tanpa formulir; Langkah 8 Jantung identik dengan sebelumnya.
- [ ] **Step 2 sampai 4** seperti pola. **Step 5: Commit** `feat(bedah): Langkah 8 tiga lapis dengan pilihan profesi`.

### Task 8: Bantuan AI Langkah 8

**Files:**
- Modify: `klinis/services/ai_poli.py`, `pasien/poli_workflow_views.py`, `pasien/services/igd_assessment_workflow.py` (penolakan `input_mode='AI'` hanya bila AI mati), `templates/pasien/_poli_input_toolbar.html`, `static/js/poli-ai.js`, `static/js/poli-bedah-langkah8.js`
- Create: `pasien/tests_bedah_ai_langkah8.py`

**Interfaces — Produces:**
- `konteks_bedah(visit, workflow) -> dict`: umur, jenis kelamin, istilah dari kode pilihan Langkah 2 sampai 7 Bedah, TTV, tanpa teks bebas.
- `sumber_data(visit, workflow) -> {'dipakai': [{'langkah', 'butir'}], 'kurang': [{'langkah', 'butir'}]}` untuk ditampilkan bersama saran.
- `saran_diagnosis` memakai `konteks_bedah` pada kunjungan Bedah; kandidat mengutamakan awalan pintasan.
- `saran_keperawatan(visit, workflow, user)`: kandidat dari `Pemetaan3S`; hasil hanya kode kandidat; mengembalikan `ticket` bertanda tangan yang diperiksa `asuhan_ppa.simpan` saat `sumber='AI'`.
- Tombol mode "Bantuan AI" aktif bila `ai_poli_aktif()`, selain itu tertulis "Bantuan AI (belum diaktifkan administrator)".

- [ ] **Step 1: Tes gagal** (penyedia ditiru): konteks tidak memuat nama, nomor RM, atau teks anamnesis; kode di luar kandidat menggagalkan seluruh jawaban; tiket pengguna atau kunjungan lain ditolak; simpan dari AI mencatat `disetujui_oleh`; AI mati = tombol nonaktif, tidak ada panggilan keluar, simpan `sumber='AI'` ditolak; data kurang disebut.
- [ ] **Step 2 sampai 4** seperti pola. **Step 5: Commit** `feat(bedah): saran AI Langkah 8 dari data Langkah 1 sampai 7`.

### Task 9: Langkah 9 Lapis 1 (kategori rencana) dan hambatan edukasi

**Files:**
- Modify: `pasien/schemas_bedah.py`, `pasien/workflow_schemas.py` (Langkah 5: `bahasa_edukasi`, `pendengaran_edukasi`, `penglihatan_edukasi`), `pasien/services/asuhan_bedah.py` (`hambatan_pasien(visit, workflow)`), `templates/pasien/poli_workflow.html`, `templates/pasien/_poli_bedah_asuhan.html`, `static/js/poli-bedah.js`, `pasien/poli_workflow_views.py`
- Create: `templates/pasien/_poli_bedah_kategori.html`, `pasien/tests_bedah_langkah9_lapis1.py`

**Interfaces — Produces:**
- Dropdown "Kategori rencana asuhan" dengan enam pilihan K-104 sampai K-109; hanya bagian terpilih yang tampil, isian lain tetap ikut tersimpan; pilihan bertahan di URL (`&kategori=`). Penjadwalan Operasi hanya aktif untuk Elektif/Cito dan menyebut sebabnya bila tertutup.
- Isian Langkah 5 baru, lapis 1, tidak wajib: bahasa (`INDONESIA|DAERAH|ISYARAT|ASING`), pendengaran dan penglihatan (`BAIK|TERGANGGU_ALAT_BANTU|TERGANGGU`). `hambatan_pasien` menampilkan lima butir.
- Rencana Asuhan Keperawatan & PPA: ringkasan `asuhan_ppa.untuk_layar` hanya baca dengan tautan ubah ke Langkah 8; panel isian lama Langkah 9 tidak lagi menerima isian baru, data lama tetap tampil.
- Rencana tindak lanjut bawaan terpilih dari klasifikasi bila belum diisi (hanya usulan di layar, tersimpan saat disimpan).

- [ ] **Step 1: Tes gagal** untuk tiap butir, termasuk: draf Langkah 9 lama dengan `asuhan_keperawatan` tidak hilang setelah DPJP menyimpan Langkah 9; perawat tidak dapat mengubah isian DPJP; Langkah 5 lama tanpa isian baru tetap lengkap.
- [ ] **Step 2 sampai 4** seperti pola. **Step 5: Commit** `feat(bedah): Langkah 9 Lapis 1 per kategori rencana`.

### Task 10: Langkah 9 Lapis 2 dan 3 (CPPT, tindakan, panel kanan)

**Files:**
- Modify: `pasien/services/cppt_isian_awal.py`, `pasien/services/professional_presentation.py`, `pasien/services/tindakan_poli.py`, `templates/pasien/_poli_right_panel.html`, `templates/pasien/_poli_tindakan_bedah.html`, `templates/pasien/poli_workflow.html`, `pasien/models.py` (`LampiranAsesmen.fase`, `judul`), `static/js/poli-cppt.js`, `static/js/poli-bedah.js`, `pasien/urls.py`, `pasien/poli_workflow_views.py`
- Create: `pasien/migrations/0087_lampiran_fase_judul.py`, `pasien/services/lampiran_gabungan.py`, `pasien/tests_bedah_langkah9_lapis23.py`

**Interfaces — Produces:**
- `isian_awal(visit, workflow, profesi=None)`: perawat mendapat A = SDKI aktif, status, SLKI dan P = SIKI per jenis; gizi mendapat ADIME dari `AsuhanPpa`; apoteker mendapat DRP; dokter seperti sekarang ditambah tindakan poli hari ini. Tombol "Tarik data terbaru" mengisi ulang hanya setelah konfirmasi bila isian sudah diubah.
- Koreksi CPPT bertanda tangan: tombol "Tambah addendum" memakai jalur koreksi `CpptRevision` yang ada, alasan wajib, catatan asal tetap tampil utuh. Bila jalur itu belum punya rute, tambahkan `pasien:poli_cppt_addendum`.
- `boleh_tindakan(klasifikasi, master) -> (bool, alasan)`: Bedah Minor semua; Konservatif dan Elektif hanya `invasif=False`; Cito tidak ada; belum diklasifikasikan tidak ada. Ditegakkan di `catat_tindakan`, panel selalu tampil dengan sebabnya.
- Tindakan perawat dapat ditautkan ke satu butir SIKI (`TindakanBedahPoli.asuhan`, FK null) dan masuk isian awal CPPT.
- Panel kanan Bedah membaca tindakan tercatat, tindakan yang sedang dibuka, klasifikasi, dan `edukasi_topik_bedah`; regulasi yang judulnya cocok dengan tindakan naik ke atas; consent menyebut risiko, komplikasi, alternatif dari master (kosong ditulis "belum ditetapkan") dan opsi penolakan.
- Unggah: seret-lepas, `fase` (`PRA_TINDAKAN|PASCA_TINDAKAN|PENUNJANG_LUAR|LAINNYA`), judul bawaan nama berkas dan dapat disunting; `lampiran_gabungan.pdf(visit, ids)` menggabungkan PDF dan gambar terpilih, maksimum 4 MB keluaran, lewat itu ditolak dengan pesan.
- Urutan layar: Lapis 2 = CPPT, Lapis 3 = tindakan, tagihan berjalan (status Draft/Berjalan dan Siap Bayar/Final), panel kanan.

- [ ] **Step 1: Tes gagal** untuk tiap butir, termasuk: perawat mencatat perawatan luka pada kasus konservatif, insisi pada kasus konservatif ditolak, addendum tidak mengubah catatan asal, lampiran kunjungan lain tidak ikut gabungan, berkas rusak menghasilkan pesan bukan galat 500.
- [ ] **Step 2 sampai 4** seperti pola. **Step 5: Commit** `feat(bedah): Langkah 9 CPPT per profesi, tindakan, dan panel pendukung kontekstual`.

### Task 11: Langkah 10 hidup

**Files:**
- Modify: `templates/pasien/poli_workflow.html`, `pasien/poli_workflow_views.py`, `static/js/poli-bedah.js`, `static/js/poli-workflow.js`, `pasien/workflow_schemas.py` (judul)
- Create: `templates/pasien/_poli_bedah_langkah10.html`, `pasien/tests_bedah_langkah10_hidup.py`

**Interfaces — Produces:**
- Judul `Evaluasi Akhir Kunjungan, Disposisi & Mutu STARKES`.
- Tombol "Ambil TTV terakhir" mengisi TTV akhir dari Langkah 4 (ditandai belum disimpan).
- Isian rujukan hanya tampil untuk cabangnya; pilihan disposisi yang tidak sesuai Langkah 8/9 ditandai beserta alasan sebelum disimpan (sumber: `disposisi_diizinkan`).
- Bed tujuan = dropdown bed `TERSEDIA` dengan nama ruangan dan kelas, hanya pada cabang Rawat Inap; nilai tetap `bed_id`.
- Daftar "Yang masih kurang untuk menutup kunjungan" dengan tautan ke langkahnya (dari `galat_final`, `missing_rajal_sections`, `data_wajib_kurang`), tampil juga untuk perawat.
- Kronologi dan tindak lanjut insiden hanya tampil bila insiden selain "Tidak ada".
- Panel dokumen, estimasi, mutu, klaim, addendum yang ada tetap; perawat melihat panel tanpa tombol penutupan dan kalimat "Penutupan dilakukan DPJP".

- [ ] **Step 1: Tes gagal** untuk tiap butir, ditambah alur penuh DPJP untuk kelima cabang disposisi sampai FINAL dan laporan insiden terbentuk.
- [ ] **Step 2 sampai 4** seperti pola (`tests_bedah_step10`, `tests_bedah_dokumen*`, tes finalisasi Jantung). **Step 5: Commit** `feat(bedah): Langkah 10 hidup untuk perawat dan DPJP`.

### Task 12: Uji peramban, dokumen, penutup

**Files:**
- Create: `qa/uji_peramban/bedah_langkah_7_10.py`, `docs/analisis/2026-12-25-poli-bedah-langkah-7-10.md` (K-n ke bukti kode), `docs/qa/2026-12-25-poli-bedah-langkah-7-10.md`
- Modify: skrip `qa/uji_peramban/bedah_fase4..9.py` yang memakai letak lama, `.github/workflows/uji-peramban.yml` bila daftar skrip tertulis, `staticfiles` lewat `collectstatic`

- [ ] **Step 1:** Skrip peramban: perawat membuka Langkah 7 (lapis berbeda, usulan order), Langkah 8 (dua diagnosis keperawatan), Langkah 9 (perawatan luka, CPPT), Langkah 10 (TTV akhir); DPJP menyetujui order, menyimpan diagnosis dan klasifikasi, mengisi disposisi, menutup; gizi, apoteker, fisioterapis, psikolog, rohaniawan masing-masing satu asuhan; lebar 375 px tanpa gulir mendatar; tanpa galat JavaScript atau 5xx.
- [ ] **Step 2:** Jalankan semua skrip `bedah_*.py` di GitHub Actions; perbaiki letak yang berubah.
- [ ] **Step 3:** Tulis dokumen analisis: setiap K-n bertanda sudah, sudah dengan catatan, atau menunggu data RS; tidak ada yang dilewati diam-diam.
- [ ] **Step 4:** Regresi penuh `pasien klinis accounts akreditasi sdm` SQLite dan `pasien klinis` PostgreSQL pada commit akhir, dibandingkan dengan `master`.
- [ ] **Step 5: Commit** `docs(bedah): bukti pembenaran Langkah 7 sampai 10`.

## Setelah kode selesai (menunggu izin pengguna)

1. Merge PR ke `master` (langsung terpasang dan menjalankan migrasi).
2. `seed-poli-bedah` di produksi supaya katalog Langkah 7 yang baru dan tanda consent masuk.
3. Akun uji psikolog dan rohaniawan bila ingin dicoba di web.
