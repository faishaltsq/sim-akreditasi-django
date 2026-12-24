# Lanjutan Modul PMKP Program Kerja v5 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Modul Program Kerja bisa dipakai unit nyata di produksi, lalu tahap yang masih kosong (2, 3, 7, 8, 9, 10) diselesaikan sesuai dokumen v5.

**Architecture:** Plan ini melanjutkan `2026-12-12-pmkp-program-kerja-unit.md` ("plan induk"). Dua fase sisipan, 3B (modul bisa dipakai) dan 3C (kekurangan di layar yang sudah ada), ditulis lengkap di sini. Fase 4-10 tetap memakai task di plan induk, dengan koreksi di bagian "Koreksi Fase 4-10". Bila keduanya berbeda, plan ini yang berlaku.

**Tech Stack:** Django 6.1, PostgreSQL Supabase, Supabase Storage REST, Chart.js dari CDN, reportlab, openpyxl, `python-docx` (Fase 8).

**Spec:** `docs/superpowers/specs/2026-12-12-pmkp-program-kerja-unit-design.md` (P1-P30, R1-R19). Nilai ulang: `docs/analisis/2026-12-24-pmkp-proker-v5-nilai-ulang.md`. Teks sumber: `docs/sumber/2026-12-12-kutipan-proker-v5.md`.

## Keputusan yang diminta dari pengguna

| Kode | Pertanyaan | Bawaan bila plan disetujui |
|---|---|---|
| K1 | Sepuluh poli di bawah poli lain (Jantung, THT, Mata, dan lainnya) menjadi L4 langsung di bawah Instalasi Rawat Jalan? | Ya |
| K2 | Siapa pejabat L1-L3? | Enam akun uji dulu; pejabat asli ditetapkan admin di Control Center |
| K3 | Kepala unit boleh mengunggah SK, panduan, dan SPO dari layar programnya ke Pusat Berkas? | Boleh; dokumen masuk sebagai Draf dan "Perlu dikonfirmasi" |
| K4 | Video bukti diterima? | Ya, MP4 sampai 50 MB; dokumen tetap 25 MB |

## Global Constraints

- Semua Global Constraints plan induk berlaku, kecuali yang diubah di bawah ini.
- Migrasi berikutnya `akreditasi` 0081. Nomor di plan induk usang; pakai nomor bebas berikutnya di master.
- Baris terakhir pesan commit: `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- Setiap fase memakai cabang dan worktree baru dari master. Tes lokal hanya dijalankan dari akar worktree. Dua proses tes tidak dijalankan bersamaan di laptop; regresi penuh berjalan paralel di GitHub Actions.
- Gerbang merge tiap fase: SQLite lulus, daftar ID gagal Postgres tidak bertambah dibanding baseline master, dan uji peramban fase itu lulus.
- Operasi yang menulis ke produksi (3B.5, seed, menyalakan AI) dikabarkan dan disetujui pengguna lebih dulu.
- Satu permintaan ke Vercel maksimal 4,5 MB, begitu juga responsnya. Berkas yang lebih besar tidak boleh lewat server aplikasi.

## Review Focus

1. **[RL-1] Unit berjenjang tanpa pejabat atasan.** Program tetap bisa disusun, dan layar menyebut jabatan mana yang kosong, bukan hanya tombol yang hilang. Pemilik: 3B.2.
2. **[RL-2] Unggah banyak berkas, sebagian gagal.** Berkas yang sah tetap tersimpan, dan yang gagal disebut namanya beserta alasannya. Pemilik: 3C.2.
3. **[RL-3] Tiket unggah dipakai ulang, kedaluwarsa, atau dialihkan ke masalah unit lain.** Ditolak, atau tidak membuat baris ganda. Pemilik: 3C.1.
4. **[RL-4] Kode EP salah ketik atau berasal dari katalog lama.** Formulir menolak dengan menyebut kodenya, dan isian lain tidak hilang. Pemilik: 3C.3.
5. **[RL-5] Lonjakan turun sampai numerator 0.** Tidak ada kasus yang bisa diverifikasi; sistem meminta penjelasan tertulis dan pengesahan, bukan langsung lulus. Pemilik: 4.3.

## Urutan

| Urutan | Isi | Hasil yang terlihat |
|---|---|---|
| Langkah 0 | Tutup Fase 3 | Tahap 6 aktif di produksi |
| Fase 3B | Pemetaan, pejabat, penugasan | Program kerja bisa dibuat dan disetujui sampai Direktur Utama |
| Fase 3C | Enam kekurangan layar | Dokumen, multi-unggah, EP, tabel, grafik TT/BOR |
| Fase 4 | Tahap 2 | Validasi data, berita acara, tenggat RCA |
| Fase 5 | Tahap 7 | BSC, kegiatan, jadwal, RAB, TOR, Gantt |
| Fase 6 | Tahap 8-9 | Pelaksanaan, UANG, lampu, RTL |
| Fase 7 | Tahap 3 dan 10 | Statistik, benchmarking, kinerja |
| Fase 8 | Dokumen | 11 Bab, lembar RK-UNIT, SK/Kamus, paket bukti |
| Fase 9 | Survei dan AI | Survei 16 butir, bantuan AI |
| Fase 10 | Penutup | Sapuan keamanan, siklus tahun berikutnya |

---

# LANGKAH 0 - Tutup Fase 3 (PR #42)

- [ ] **Step 1:** Di `feat/pmkp-fase3`, gabungkan `origin/master`, lalu jalankan `PYTHONUTF8=1 python manage.py makemigrations --check --dry-run`. Harapan: "No changes detected".
- [ ] **Step 2:** Jalankan `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_indikator akreditasi.tests_proker_indikator_model akreditasi.tests_proker_views_indikator akreditasi.tests_proker_seed_indikator akreditasi.tests_proker_menu`. Harapan: OK.
- [ ] **Step 3:** Push, lalu jalankan serentak di GitHub Actions: regresi SQLite, regresi Postgres, dan uji peramban `pmkp_fase3`. Harapan: gerbang merge terpenuhi.
- [ ] **Step 4:** Tandai PR #42 siap, lalu merge. Periksa di produksi: migrasi 0079 dan 0080 tercatat, RLS aktif di tabel baru, `anon` dan `authenticated` tanpa hak (`has_table_privilege`), dan halaman login 200.

---

# FASE 3B - Modul bisa dipakai

Cabang `feat/pmkp-fase3b`. Tanpa migrasi.

### Task 3B.1: Poli di bawah poli mendapat jenjang

**Files:**
- Modify: `akreditasi/proker_services/struktur.py` (`usulan_pemetaan`)
- Test: `akreditasi/tests_proker_struktur.py`

**Interfaces:**
- Produces: konstanta `AWALAN_POLI = 'POLI-'`. Aturan tambahan setelah aturan L4: unit aktif berkode `POLI-*` yang induk organisasinya juga `POLI-*` dan berjenjang 4 mendapat jenjang 4, dengan induk perencanaan sama seperti induk organisasinya. Bila induk itu bertanda manual, dipakai `induk_proker` di database.

- [ ] **Step 1: Tes gagal**

```python
def test_poli_di_bawah_poli_menjadi_l4_instalasi(self):
    # POLI-PD berinduk IRJ; POLI-JANTUNG berinduk POLI-PD
    self._terapkan()
    self.assertEqual(_u('POLI-JANTUNG').jenjang_proker, 4)
    self.assertEqual(_u('POLI-JANTUNG').induk_proker.code, 'IRJ')

def test_ruang_di_bawah_bangsal_tetap_tidak_dipetakan(self):
    hasil = self._terapkan()
    self.assertIn('SUB-BANGSAL', hasil['tidak_dipetakan'])

def test_poli_mengikuti_induk_manual(self):
    # POLI-PD manual: jenjang 4, induk_proker IGD -> POLI-JANTUNG ikut IGD
    self.assertEqual(_u('POLI-JANTUNG').induk_proker.code, 'IGD')
```

  Tambahkan juga `test_poli_nonaktif_tidak_dipetakan`. Bila hierarki tes belum memuat unit di atas, buat dengan `make_unit`.
- [ ] **Step 2:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_struktur -v 2`. Harapan: tes baru gagal, `None != 4`.
- [ ] **Step 3:** Implementasikan aturan. `units` sudah urut `level`, jadi satu lintasan cukup.
- [ ] **Step 4:** Jalankan ulang perintah Step 2. Harapan: OK.
- [ ] **Step 5: Commit** `fix(proker): poli di bawah poli lain mendapat jenjang L4 di instalasinya`.

### Task 3B.2: Kesiapan alur persetujuan di layar Struktur

**Files:**
- Create: `akreditasi/proker_services/kesiapan.py`, `akreditasi/tests_proker_kesiapan.py`
- Modify: `akreditasi/proker_views.py` (`struktur`, `program_layar`), `templates/akreditasi/proker/struktur.html`, `templates/akreditasi/proker/_bilah_aksi.html`

**Interfaces:**
- Produces:
  - `kesiapan_alur() -> list[dict]`, satu baris per unit berjenjang: `{'unit', 'penyusun': list[str], 'penyetuju': list[str], 'penetap': list[str], 'validator': list[str], 'kurang': list[str]}`; `kurang` berisi kode dari `('PENYUSUN', 'PENYETUJU', 'PENETAP', 'VALIDATOR')`.
  - `kekurangan_unit(unit) -> list[str]`, kalimat siap tampil, misalnya `'Belum ada kepala unit aktif di Instalasi Rawat Inap (IRIN) untuk menyetujui.'`.
- Aturan harus sama dengan `proker_akses`: penyusun = `KEPALA_UNIT` unit itu atau `PJ_PMKP_UNIT` aktif (L1 juga `ADMIN_RS`); penyetuju = `KEPALA_UNIT` di `induk_proker` (L1: unit itu sendiri); penetap = `KEPALA_UNIT` di `unit_l1()`; validator = `VALIDATOR_DATA` aktif di unit itu atau atasannya. Akun nonaktif tidak dihitung.

- [ ] **Step 1: Tes gagal**
  - `test_rantai_lengkap_kurang_kosong`: kepala di DIRUT, BID-YANMED, IRIN, bangsal, dan validator di IRIN -> `kurang == []` untuk bangsal.
  - [RL-1] `test_atasan_kosong_disebut`: tanpa kepala IRIN -> `'PENYETUJU' in kurang`, dan `kekurangan_unit(bangsal)` memuat "IRIN".
  - `test_akun_nonaktif_tidak_dihitung`; `test_penugasan_kedaluwarsa_tidak_dihitung`.
  - `test_sama_dengan_bisa_setujui`: untuk setiap unit dan pengguna fixture, pengguna ada di `penyetuju` jika dan hanya jika `bisa_setujui(user, unit)`.
  - `test_jumlah_kueri_tetap`: jumlah kueri sama untuk 5 dan 50 unit.
  - `test_layar_struktur_menampilkan_kekurangan_hanya_untuk_pengelola`; `test_layar_program_menyebut_jabatan_kosong`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_kesiapan akreditasi.tests_proker_views_struktur -v 2`.
- [ ] **Step 5: Commit** `feat(proker): kesiapan pejabat penyusun, penyetuju, dan validator per unit`.

### Task 3B.3: Layar penugasan PMKP

**Files:**
- Modify: `akreditasi/proker_forms.py`, `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/proker/_menu_topbar.html`
- Create: `templates/akreditasi/proker/penugasan.html`, `akreditasi/tests_proker_penugasan.py`

**Interfaces:**
- Produces: `PenugasanForm` (`user`, `unit`, `peran`, `mulai`, `selesai`); rute `proker_penugasan` (GET `/proker/penugasan/`), `proker_penugasan_simpan` (POST `/proker/penugasan/simpan/`), `proker_penugasan_akhiri` (POST `/proker/penugasan/<int:pid>/akhiri/`).
- Hanya `bisa_kelola_struktur`. Pilihan pengguna hanya akun aktif; pilihan unit hanya yang berjenjang. Setiap perubahan ditulis ke `AuditLog`.

- [ ] **Step 1: Tes gagal**
  - `test_simpan_membuat_penugasan_dan_auditlog`; `test_kepala_unit_403`.
  - `test_selesai_sebelum_mulai_ditolak`.
  - `test_penugasan_lama_diaktifkan_kembali`: pasangan user, unit, dan peran yang sudah berakhir -> tetap satu baris dengan `aktif is True`, tanpa `IntegrityError`.
  - `test_akhiri_tidak_menghapus_baris`: `aktif is False`, `selesai == timezone.localdate()`.
  - `test_get_tidak_membuat_baris`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_penugasan -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layar penugasan PJ, pengumpul, dan validator data`.

### Task 3B.4: Operasi produksi untuk pemetaan dan akun uji

**Files:**
- Modify: `.github/workflows/operasi-produksi.yml`
- Create: `accounts/management/commands/siapkan_akun_uji_proker.py`, `accounts/tests_akun_uji_proker.py`, `akreditasi/tests_proker_workflow.py`

**Interfaces:**
- Produces: opsi `petakan-jenjang-proker-dry-run`, `petakan-jenjang-proker`, `akun-uji-proker`, dan `akun-uji-proker-nonaktif`. Dua opsi pemetaan mengikuti Task 10.2 plan induk apa adanya, termasuk cadangan terenkripsi `dumpdata akreditasi.unitkerja`.
- Perintah `siapkan_akun_uji_proker [--nonaktifkan]` meniru `siapkan_akun_uji_bedah.py`: sandi hanya dari env `AKUN_UJI_PASSWORD`, tidak dicetak, bukan staf atau superuser, aman diulang.

| Akun | Role | Unit | Tugas |
|---|---|---|---|
| `uji.dirut` | KEPALA_UNIT | DIRUT | Menetapkan |
| `uji.kabid.yanmed` | KEPALA_UNIT | BID-YANMED | Meneruskan |
| `uji.ka.irin` | KEPALA_UNIT | IRIN | Menyetujui bangsal |
| `uji.ka.irj` | KEPALA_UNIT | IRJ | Menyetujui poli |
| `uji.pj.bangsal` | STAF_NAKES | BANGSAL-DEWASA | PJ_PMKP_UNIT di BANGSAL-DEWASA |
| `uji.validator.pmkp` | STAF_NAKES | MUTU-PEL | VALIDATOR_DATA di BID-YANMED |

- [ ] **Step 1: Tes gagal:** `test_enam_akun_dan_dua_penugasan`; `test_jalankan_dua_kali_tidak_ganda`; `test_nonaktifkan_menutup_akun_dan_penugasan`; `test_sandi_tidak_tercetak`; `test_unit_hilang_batal_semua`; `test_opsi_baru_terdaftar`; `test_pemetaan_nyata_didahului_cadangan` (langkah cadangan berada sebelum langkah pemetaan di YAML).
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test accounts.tests_akun_uji_proker akreditasi.tests_proker_workflow -v 2`.
- [ ] **Step 5: Commit** `feat(ops): operasi pemetaan jenjang dan akun uji Program Kerja`.

### Task 3B.5: Hidupkan di produksi

Dijalankan setelah Fase 3B di-merge dan ter-deploy. Setiap langkah tulis menunggu persetujuan pengguna.

- [ ] **Step 1:** Jalankan `petakan-jenjang-proker-dry-run`. Harapan dari simulasi 2026-12-24: L1 1, L2 11, L3 27, L4 56, tidak terpetakan 67. Bila berbeda, jelaskan selisihnya sebelum lanjut.
- [ ] **Step 2:** Tunjukkan daftar kepada pengguna. Setelah disetujui, jalankan `petakan-jenjang-proker`, lalu periksa jumlah per jenjang dengan SELECT.
- [ ] **Step 3:** Setelah disetujui, jalankan `akun-uji-proker`.
- [ ] **Step 4:** Uji ujung ke ujung untuk tahun 2027: buat PRG-RS, PRG-BID Yanmed, PRG-INST IRIN, dan RK-UNIT Bangsal Dewasa. Isi Tahap 1, 4, 5, dan 6, lalu ajukan dan setujui sampai "Ditetapkan". Catat setiap hambatan sebagai perbaikan sebelum Fase 4.

**Penutup Fase 3B:** uji peramban baru `qa/uji_peramban/pmkp_fase3b.py` menjalankan Step 4 di CI dengan data tes, ditambah pemeriksaan layar penugasan; gerbang merge.

---

# FASE 3C - Kekurangan di layar yang sudah ada

Cabang `feat/pmkp-fase3c`. Tanpa migrasi. Bisa berjalan setelah 3B.4 tanpa menunggu 3B.5.

### Task 3C.1: Unggah langsung ke penyimpanan

**Files:**
- Create: `akreditasi/unggah_langsung.py`, `akreditasi/tests_unggah_langsung.py`
- Modify: `akreditasi/proker_services/bukti.py`, `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`

**Interfaces:**
- Produces (`unggah_langsung.py`):
  - `BATAS_DOKUMEN = 25 * 1024 * 1024`, `BATAS_VIDEO = 50 * 1024 * 1024`, `EKSTENSI_VIDEO = ('.mp4',)`, `UMUR_TIKET = 7200`.
  - `BerkasTersimpan` (dataclass): `path, url, nama, ukuran, content_type`.
  - `buat_tiket(user, nama: str, ukuran: int, tujuan: str, folder: str) -> dict`: `{'langsung': True, 'tiket', 'url_unggah'}`, atau `{'langsung': False}` bila Supabase tidak diatur.
  - `selesaikan(tiket: str, user, tujuan: str) -> BerkasTersimpan`; galat `UnggahDitolak(pesan)`.
- Tiket ditandatangani `django.core.signing.TimestampSigner` dan mengikat pengguna, path, nama, ukuran, dan `tujuan` (misalnya `masalah:12`). URL unggah dari `POST /storage/v1/object/upload/sign/{bucket}/{path}`. Penyelesaian membaca ukuran sebenarnya dan 16 byte pertama: `%PDF` untuk PDF, `ftyp` pada byte 4-8 untuk MP4, `PK` untuk docx/xlsx/pptx/zip, dan tanda baku untuk JPG/PNG/WEBP.
- Produces (`bukti.py`): `catat_bukti(tersimpan, jenis, pemilik, user, ep=None, sumber_data='') -> BuktiProker`, dipakai juga oleh `unggah_bukti`. Path yang sudah tercatat mengembalikan baris yang ada.
- Rute JSON: `proker_unggah_tiket` (POST `program/<int:pk>/unggah/tiket/`) dan `proker_unggah_selesai` (POST `program/<int:pk>/unggah/selesai/`). Hak akses sama dengan `bukti_unggah`.

- [ ] **Step 1:** Baca `file_size_limit` dan `allowed_mime_types` bucket produksi dengan SELECT ke `storage.buckets`. Bila batasnya di bawah 50 MB atau MP4 tidak diizinkan, laporkan ke pengguna sebelum mengubah bucket.
- [ ] **Step 2: Tes gagal** (jaringan di-mock)
  - `test_ekstensi_dan_ukuran`: `.exe` ditolak; PDF 26 MB ditolak; MP4 50 MB diterima; MP4 51 MB ditolak.
  - [RL-3] `test_tiket_pengguna_lain_ditolak`, `test_tiket_tujuan_lain_ditolak`, `test_tiket_kedaluwarsa_ditolak`, `test_tiket_dipakai_dua_kali_satu_baris`.
  - `test_ukuran_sebenarnya_berbeda_ditolak`; `test_pdf_palsu_ditolak` (isi `MZ`).
  - `test_tanpa_supabase_langsung_false`; `test_unit_lain_403`.
- [ ] **Step 3-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_unggah_langsung akreditasi.tests_proker_bukti -v 2`.
- [ ] **Step 5: Commit** `feat(berkas): unggah langsung ke penyimpanan dengan tiket bertanda tangan`.

### Task 3C.2: Unggah banyak berkas dan panel dokumen

**Files:**
- Create: `static/js/proker_unggah.js`, `akreditasi/tests_proker_multi_unggah.py`
- Modify: `templates/akreditasi/proker/_unggah_bukti.html`, `_daftar_bukti.html`, `_panel_kiri.html`, `akreditasi/pusat_berkas.py`, `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`

**Interfaces:**
- Consumes: `buat_tiket`, `selesaikan`, `catat_bukti` (3C.1).
- Produces:
  - `pusat_berkas.daftarkan_berkas(tersimpan, kelompok, user, sumber_regulasi='') -> EvidenceFile`, dengan status `DRAFT` dan `PERLU_KONFIRMASI` seperti `unggah_berkas`.
  - Rute `proker_dokumen_unggah` (POST `program/<int:pk>/dokumen/unggah/`, isian `kelompok`, `berkas` ganda). Wajib `bisa_sunting`; dokumen langsung ditambahkan ke `regulasi_acuan` program.
  - `bukti_unggah` membaca `request.FILES.getlist('berkas')`.
- JS mengunggah berkas satu per satu dan menampilkan status per nama. Tanpa JS, formulir biasa tetap berfungsi.
- Panel kiri: pilihan "Semua", "Regulasi (SK)", "Panduan", "SPO"; tiap dokumen punya "Lihat" (`pusat_berkas_unduh?inline=1`, hanya PDF) dan "Unduh". Nama berkas menjadi nama dokumen.

- [ ] **Step 1: Tes gagal**
  - `test_tiga_berkas_tiga_bukti`; [RL-2] `test_satu_gagal_dua_tersimpan_dan_nama_gagal_disebut`.
  - `test_filter_panduan_hanya_pedoman`; `test_panel_memuat_tautan_lihat_dan_unduh`; `test_docx_tanpa_tombol_lihat`.
  - `test_kepala_unit_unggah_dokumen_masuk_draf_dan_acuan`; `test_kepala_unit_tetap_tidak_bisa_kelola_pusat_berkas`; `test_unggah_dokumen_unit_lain_403`; `test_status_diajukan_403`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_multi_unggah akreditasi.tests_proker_views_program akreditasi.tests_pusat_berkas -v 2`.
- [ ] **Step 5: Commit** kode, lalu `collectstatic` sebagai commit terpisah: `feat(proker): unggah multi-dokumen dan panel dokumen unit`.

### Task 3C.3: EP terkait pada masalah

**Files:**
- Modify: `akreditasi/proker_forms.py` (`MasalahForm`), `akreditasi/proker_services/kandidat.py`, `akreditasi/proker_services/program.py` (`warisan`), `templates/akreditasi/proker/tahap_masalah.html`, `_panel_kiri.html`
- Create: `akreditasi/tests_proker_ep.py`

**Interfaces:**
- Produces:
  - `MasalahForm.kode_ep`: teks, kode dipisah koma, dicocokkan ke `StandardItem` pada `Framework.active()` tanpa membedakan huruf besar; disertai `datalist`.
  - Kandidat `EP_SKOR_0` membawa `ep_id`; `jadikan_masalah` mengisi `ep_terkait` dari situ.
  - `warisan(program)['ep_terkait'] -> list[StandardItem]`: gabungan EP masalah program ini dan rantai induknya, tanpa ganda, urut kode.

- [ ] **Step 1: Tes gagal:** `test_dua_kode_tersimpan`; [RL-4] `test_kode_tidak_dikenal_disebut_dan_isian_lain_tetap`; [RL-4] `test_kode_katalog_lama_ditolak`; `test_kandidat_ep_langsung_tertaut`; `test_ubah_masalah_mengosongkan_ep`; `test_warisan_menggabung_ep_induk_tanpa_ganda`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_ep akreditasi.tests_proker_kandidat -v 2`.
- [ ] **Step 5: Commit** `feat(proker): EP terkait pada masalah dan panel warisan`.

### Task 3C.4: Tabel Tahap 5 dan 6 sesuai dokumen

**Files:**
- Modify: `akreditasi/proker_services/prioritas.py`, `akreditasi/proker_services/indikator.py`, `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/proker/tahap_prioritas.html`, `tahap_indikator.html`
- Create: `akreditasi/tests_proker_tabel.py`

**Interfaces:**
- Produces:
  - `prioritas.tabel_masalah_indikator(program) -> list[dict]` `{'no', 'masalah', 'data', 'indikator': list[IndikatorMutu], 'target': list}` menurut peringkat; indikator `DITOLAK` tidak ikut. Kolom layar: No, Masalah dan data, Indikator mutu, Target.
  - `indikator.simpan_capaian_manual(indikator, tahun, nilai, sumber, user) -> CapaianTahunanManual`. `ValidationError` bila tahun itu sudah punya `CatatanIndikator`.
  - Rute `proker_indikator_capaian` (POST `program/<int:pk>/indikator/<int:iid>/capaian/`).
- Tabel Tahap 6 mendapat kolom "No" dan "Jenis" (INM, IMP-RS, IMP-Unit). Di atasnya tampil "n dari 5 indikator mutu unit dipilih" (`JUMLAH_IMUT_UNIT = 5`), sebagai informasi, bukan pengunci.
- Risk register menampilkan semua masalah; batas 10 hanya untuk tabel prioritas.

- [ ] **Step 1: Tes gagal:** `test_tabel_urut_prioritas_dengan_indikator_dan_target`; `test_masalah_tanpa_indikator_tetap_tampil`; `test_kolom_no_dan_jenis_tahap_6`; `test_hitungan_lima_hanya_imp_unit`; `test_capaian_manual_tersimpan`; `test_capaian_manual_ditolak_bila_ada_data_bulanan`; `test_capaian_unit_lain_403`; `test_risk_register_memuat_masalah_ke_11`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_tabel akreditasi.tests_proker_views_indikator akreditasi.tests_proker_views_data -v 2`.
- [ ] **Step 5: Commit** `feat(proker): tabel masalah-indikator-target dan capaian tahunan manual`.

### Task 3C.5: Lima kelompok data manual lengkap

**Files:**
- Modify: `akreditasi/proker_services/data_unit.py`, `akreditasi/proker_teks.py`, `akreditasi/proker_views.py`, `templates/akreditasi/proker/tahap_data.html`
- Test: `akreditasi/tests_proker_data_unit.py`, `akreditasi/tests_proker_views_data.py`

**Interfaces:**
- Produces: `MANUAL_PER_KELOMPOK: dict[str, tuple[str, ...]]` dengan kunci dari `KELOMPOK_DATA`; `SKEMA_MANUAL` menjadi gabungannya. Sembilan kunci lama tidak berubah nama. `simpan_manual` hanya menimpa kunci yang dikirim.

| Kelompok | Kunci baru | Label |
|---|---|---|
| `profil_produktivitas` | `pasien_risiko_tinggi` | Pasien risiko tinggi |
| | `alur_masuk_keluar` | Alur masuk dan keluar pasien |
| `mutu_keselamatan` | `kepatuhan_asuhan` | Kepatuhan asesmen, CP/SAK/SPO, dan kelengkapan CPPT |
| `sdm` | `kompetensi_pelatihan` | Kompetensi, pelatihan, dan kredensial |
| | `absensi_turnover` | Absensi, lembur, rotasi, dan turnover |
| `sarpras_logistik` | `obat_high_alert_lasa` | Pengelolaan obat high-alert dan LASA |
| `risiko_umpan_balik` | `indeks_kepuasan` | Indeks kepuasan pasien/keluarga |
| | `kegagalan_edukasi` | Tingkat kegagalan edukasi |

- [ ] **Step 1: Tes gagal:** `test_setiap_kunci_punya_label_dan_kelompok`; `test_kunci_lama_dipertahankan`; `test_simpan_sebagian_tidak_menghapus_isian_lain`; `test_layar_mengelompokkan_isian`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_data_unit akreditasi.tests_proker_views_data -v 2`.
- [ ] **Step 5: Commit** `feat(proker): isian manual mencakup lima kelompok data`.

### Task 3C.6: Dasbor kapasitas dan butir menunya

Memindahkan bagian kapasitas dari Task 7.4 plan induk.

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/proker/_menu_topbar.html`
- Create: `templates/akreditasi/proker/kapasitas_dasbor.html`, `static/js/proker_grafik.js`, `akreditasi/tests_proker_kapasitas_dasbor.py`

**Interfaces:**
- Consumes: `DataUnitTahunan.otomatis['kapasitas']` (`tahunan`, `bulanan` 12 baris), `segarkan_data_unit`.
- Produces: `proker_kapasitas` (GET `/proker/kapasitas/?unit=&tahun=`; bawaan unit pengguna dan tahun berjalan) dan `proker_kapasitas_segarkan` (POST `/proker/unit/<int:uid>/kapasitas/segarkan/`, wajib `bisa_catat`).
- GET membaca data tersimpan dan tidak menghitung ulang; waktu penyegaran ditampilkan. Enam grafik bulanan (TT, BOR, AvLOS, TOI, BTO, volume kunjungan), masing-masing dengan tabel. Pita Depkes hanya untuk BOR, AvLOS, dan TOI; BTO bulanan tanpa pita (P13).
- Menu Program Kerja mendapat "TT, BOR, AvLOS, TOI, BTO, Kunjungan" dan "Capaian Indikator Mutu" (`indikator_dashboard`).

- [ ] **Step 1: Tes gagal:** `test_unit_lain_403`; `test_get_tidak_membuat_baris`; `test_belum_disegarkan_menampilkan_ajakan`; `test_nilai_none_tampil_tidak_tersedia_bukan_0`; `test_segarkan_butuh_hak_catat`; `test_menu_memuat_dua_tautan`; `test_pengguna_tanpa_unit_tidak_500`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_kapasitas_dasbor akreditasi.tests_proker_menu -v 2`.
- [ ] **Step 5: Commit** kode, lalu `collectstatic` terpisah: `feat(proker): dasbor kapasitas TT BOR AvLOS TOI BTO dan menunya`.

### Task 3C.7: Perapihan layar program (temuan uji peramban Fase 3B)

**Files:**
- Modify: `akreditasi/proker_views.py` (`konteks_cascading`, `_konteks_zona1`, `program_layar`), `akreditasi/proker_services/alur.py` (peringatan), `akreditasi/proker_forms.py`, `templates/akreditasi/proker/{_zona1,_cascading,_bilah_aksi,tahap_indikator}.html`, `static/js/proker_stepper.js` bila perlu
- Create: `akreditasi/tests_proker_perapihan.py`

**Interfaces:**
- `konteks_cascading(user, unit=None)`: bila `unit` diisi, jalur L1-L4 terpilih berasal dari `jalur_unit(unit)`, bukan dari unit profil pengguna.
- `_konteks_zona1(user, program=None)`: pada layar program, unit dan tahun terpilih milik program itu; tahun program selalu ada di pilihan walaupun bukan tahun berjalan atau berikutnya.
- Leluhur (`induk_proker`) dari unit penugasan aktif pengguna ikut tampil di pilihan berantai sebagai jalur, tanpa menambah hak baca (`unit_lingkup_baca` tidak berubah).
- Di layar daftar, tahun tidak punya bawaan: pilihan pertama `Pilih tahun` dan wajib diisi.
- Tombol keputusan indikator di Tahap 6 berlabel `Setujui indikator` dan `Tolak indikator`; tombol bilah aksi berlabel `Setujui program`, `Ajukan program`, `Teruskan program`, `Tetapkan program`, `Kembalikan program` (kode aksi POST tidak berubah).
- Peringatan baru pada RK-UNIT dan PRG-INST (tidak menghalangi, tampil bagi penyetuju dan pengaju): `'{n} indikator masih berstatus Usulan; indikator yang belum disetujui tidak masuk ke perencanaan Tahap 7.'`
- Aksi `TETAPKAN` meminta konfirmasi di peramban yang menyebut nomor program; tanpa JavaScript tetap berfungsi.
- Pilihan kosong berbahasa Indonesia: `Pilih pengguna`, `Pilih unit`, `Pilih sumber data` (sumber "- Select an option -" dicari dulu; bila berasal dari skrip global, perbaiki hanya untuk modul ini).

- [ ] **Step 1: Tes gagal:** `test_zona1_memakai_unit_dan_tahun_program`; `test_tahun_program_lama_tetap_tersedia`; `test_pj_lintas_unit_dapat_memilih_unit_tugas`; `test_leluhur_unit_tugas_tidak_menambah_hak_baca` (GET program leluhur tetap 403); `test_daftar_mewajibkan_tahun`; `test_label_tombol_membedakan_indikator_dan_program`; `test_peringatan_indikator_usulan`; `test_pilihan_kosong_berbahasa_indonesia`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau, ditambah `tests_proker_views_program tests_proker_views_indikator tests_proker_views_struktur tests_proker_menu`.
- [ ] **Step 5:** Sesuaikan `qa/uji_peramban/pmkp_fase1.py` sampai `pmkp_fase3b.py` bila bergantung pada label atau tahun bawaan lama, lalu jalankan semuanya di CI.
- [ ] **Step 6: Commit** `fix(proker): layar program memakai unit dan tahun program serta label aksi yang jelas`.

**Penutup Fase 3C:** uji peramban `qa/uji_peramban/pmkp_fase3c.py` (multi-unggah, panel dokumen, EP, tabel, enam grafik; 1366 dan 768 px); gerbang merge. Setelah deploy, unggah PDF 6 MB dan MP4 20 MB di produksi, pastikan bisa dibuka, lalu hapus kedua berkas uji itu.

---

# KOREKSI FASE 4-10

Kerjakan task di plan induk dengan perubahan berikut. Task yang tidak disebut tidak berubah.

### Fase 4 (Tahap 2)

- **4.1:** `ValidasiDataIndikator` ditambah `metode` (`REABSTRAKSI`, `AUDIT_SILANG`, `VERIFIKASI_KASUS`), `periode_mulai`, `periode_selesai`, `penjelasan_kasus` (JSON: daftar `{kasus, bukti, penyebab}`), `disahkan_oleh`, dan `disahkan_at`. Status ditambah `MENUNGGU_PENGESAHAN`.
- **4.2:** ubah `insiden.py` yang sudah ada. `rekap_insiden` dan pemakaian `cakupan_ids` tidak diganti.
- **4.3:** `catat_validasi` memilih cara menurut pemicu:

  | Pemicu | Metode | Sampel | Status |
  |---|---|---|---|
  | `BARU`, `RUTIN` | `REABSTRAKSI` | `ukuran_sampel(populasi)` | >= 90% `TERVALIDASI` |
  | `PERUBAHAN_DEFINISI` | `AUDIT_SILANG` | seluruh populasi satu bulan kalender penuh setelah perubahan | >= 90% `TERVALIDASI` |
  | `LONJAKAN` | `VERIFIKASI_KASUS` | setiap kasus numerator | semua terjelaskan -> `MENUNGGU_PENGESAHAN` -> disahkan -> `TERVALIDASI` |

  - Fungsi baru `sahkan_validasi(validasi, user) -> None`: hanya `kepala_di(user, unit.induk_proker)`, bukan orang yang sama dengan validator.
  - Bila satu periode punya beberapa pemicu, `status_validasi` baru `TERVALIDASI` setelah semuanya lulus.
  - Tes tambahan: `test_audit_silang_menolak_periode_kurang_dari_sebulan`; `test_lonjakan_29_dari_30_kasus_tetap_perlu_koreksi`; `test_lonjakan_lengkap_menunggu_pengesahan_lalu_tervalidasi`; `test_pengesah_bukan_kepala_instalasi_ditolak`; `test_dua_pemicu_harus_lulus_keduanya`; [RL-5] `test_lonjakan_numerator_0_wajib_penjelasan` (catatan kurang dari 10 karakter ditolak; tetap `MENUNGGU_PENGESAHAN`).
- **4.4:** tambah rute `proker_validasi_sahkan` (POST) dan daftar dokumen yang sudah diunggah dengan tombol unduh.

### Fase 5 (Tahap 7)

- **5.2:** tambah `rancang_kegiatan(program) -> list[dict]`, usulan tanpa AI untuk tiap indikator disetujui: `mitigasi` dari `RisikoUnit.rencana_aksi_list` masalah terkait (kosong bila belum ada), `kelompok`, `metode`, dan `jadwal_bulan` dari `JADWAL_BAWAAN = {'RAPAT_KOORDINASI': 1-12, 'SENSUS_SIMRS': 1-12, 'TELUSUR_LAPANGAN': [3, 6, 9, 12], 'IHT': [3, 9], 'LAINNYA': []}` [konfirmasi]. Tidak menulis database.
  - Tes: `test_usulan_per_indikator_disetujui`; `test_usulan_tidak_menulis`; `test_jadwal_bawaan_per_metode`; `test_masalah_tanpa_risiko_mitigasi_kosong`.
- **5.3:** tombol "Pakai usulan" (POST) membuat kegiatan yang tetap bisa diedit. TOR dan bukti memakai jalur unggah 3C.1.
- `warisan()['ep_terkait']` (3C.3) diperluas dengan EP kegiatan.

### Fase 6 (Tahap 8-9)

- **6.2:** pakai `persen_pencapaian` dan `lampu` dari `lampu.py`; jangan membuat `pencapaian_persen` baru.
- **6.3:** `warisan()['ringkasan_uang']` diisi dari `ringkasan_uang(program)`, sehingga panel kiri menampilkan Undangan, Absensi, Materi, dan Notulensi.
- **6.4:** unggah UANG memakai 3C.1 dan 3C.2, dengan daftar bukti dan tombol unduh di sebelahnya.

### Fase 7 (Tahap 3 dan 10)

- **7.4:** tanpa dasbor kapasitas (sudah di 3C.6); `static/js/proker_grafik.js` diperluas, bukan dibuat.

### Fase 8 (dokumen)

- **8.1:** Bab I mengambil visi dan misi dari `RumahSakitProfile` serta isu strategis dan fokus dari `RenstraRoadmap` tahun program. Bab II memuat masalah yang bertaut EP. Tahun tanpa Renstra menulis "Belum diisi".
- **8.6 (baru): SK dan Kamus Indikator.** `susun_kamus_indikator(program) -> Dokumen` (20 elemen, target tahunan dan TW, hanya indikator `DISETUJUI`); rute `proker_unduh_kamus` (PDF dan docx). Tes: `test_dua_puluh_elemen_berurutan`; `test_hanya_indikator_disetujui`; `test_unit_lain_403`.
- **8.7 (baru): Dokumen wajib bangsal (Bab 8).** Empat belas kategori: 4 regulasi, 3 panduan, 4 SPO, 3 rekaman, judul disalin dari berkas kutipan. Memakai `TautanKelengkapanUnit` dengan kode kategori baru (perlu satu migrasi pilihan kategori, jadi Fase 8 tidak lagi tanpa migrasi). `status_kelengkapan(unit_kode, daftar)` menerima daftar kategori, dan layar Poli Bedah tidak berubah. Rute `proker_dokumen_wajib` (GET, POST taut/lepas, wajib `bisa_catat`). Tes: `test_empat_belas_kategori`; `test_kelengkapan_poli_bedah_tidak_berubah`; `test_status_ada_draf_belum`; `test_unit_lain_403`.
- **8.8 (baru): Paket bukti telusur.** `susun_paket_bukti(program) -> Dokumen`: indeks per EP berisi nama bukti, jenis, tanggal, dan tautan unduh. Berupa halaman dan PDF, bukan ZIP, karena respons dibatasi 4,5 MB. Tes: `test_bukti_dikelompokkan_per_ep`; `test_ep_tanpa_bukti_ditandai`; `test_unit_lain_403`.

### Fase 9 (survei dan AI)

- **9.2:** `kandidat._survei` dihubungkan ke `rekap_survei`: butir dengan rerata di bawah 3,5 menjadi kandidat bersumber data 9.
- Setelah merge, `ai_enable_proker` di produksi dinyalakan hanya atas persetujuan pengguna, lalu dicoba dengan satu isian.

### Fase 10 (penutup)

- **10.2:** tinggal opsi `seed-proker-master`; opsi pemetaan sudah dikerjakan di 3B.4.
- **10.4 (baru): Siklus tahun berikutnya.** `siapkan_tahun_berikut(program, user) -> ProgramKerja` untuk program `DITETAPKAN` atau `DISETUJUI`: draf tahun N+1 membawa tujuan, indikator disetujui (sebagai `USULAN`), dan masalah yang RTL-nya belum selesai. Kegiatan, bukti, dan target tidak dibawa. Tes: `test_draf_tahun_berikut`; `test_program_tahun_berikut_sudah_ada_ditolak`; `test_kegiatan_dan_bukti_tidak_terbawa`; `test_unit_lain_403`.
- Setelah selesai, jalankan `akun-uji-proker-nonaktif`.

---

# Self-Review

- **Cakupan:** dua belas koreksi di nilai ulang masing-masing punya task: 1 -> 3B; 2 -> 3C.2; 3 -> 3C.1; 4 -> 4.3; 5 -> 3C.3; 6 -> 8.7; 7 -> 8.6, 8.8, 10.4; 8 -> 5.2; 9 -> 3C.4; 10 -> 3C.5; 11 -> 3C.6; 12 -> 3C.4.
- **Di luar cakupan:** integrasi ke sistem billing. Spec bagian 8 menafsirkannya sebagai ekspor xlsx.
- **Bergantung pada data:** BOR dan turunannya hanya muncul untuk unit yang ruangannya sudah dihubungkan. Menghubungkan ruangan bangsal lain adalah pekerjaan admin, bukan bagian plan ini.
