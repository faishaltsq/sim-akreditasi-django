# Pelengkap Instrumen Audit CP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Menutup tiga celah antara `instrumen audit.docx` (Instrumen 2) dan modul audit CP yang sudah jalan: layar pengaturan target jalur, tampilan cetak lembar terisi, dan formulir kosong yang meniru formulir kertas.

**Architecture:** Tambahan di modul `akreditasi/cp_audit_*` yang sudah ada. Satu fungsi layanan baru (`ringkas_formulir`) menurunkan 6 baris formulir kertas dari jawaban per butir; dua tampilan cetak mandiri (tanpa sidebar, CSS `@page` A4, tombol Cetak memakai dialog cetak peramban, tanpa dependensi baru); satu halaman pengaturan jalur khusus manajer yang menulis `JalurKlinis` dan `AuditLog`.

**Tech Stack:** Django 6.1, Python 3.12, template Django tanpa kerangka tambahan untuk halaman cetak, Bootstrap 5.3.3 untuk halaman pengaturan.

**Spec:** `docs/superpowers/specs/2026-12-04-audit-kepatuhan-clinical-pathway-design.md` (keputusan skor, kategori variansi, aturan LOS dan biaya). Plan induk: `docs/superpowers/plans/2026-12-04-audit-kepatuhan-clinical-pathway.md`.

## Analisis celah (sumber: `instrumen audit.docx` dibaca ulang 2026-12-05)

| Di instrumen | Keadaan | Tindakan |
|---|---|---|
| Header: kode sampel, no. RM, diagnosis, ruang, tanggal masuk dan keluar, total LOS | Ada di lembar layar | Cetak (Task 2) |
| 6 baris komponen dengan kolom Sesuai (1), Tidak (0), Catatan variansi | Ada sebagai 28 butir; tidak ada tampilan 6 baris | `ringkas_formulir` + cetak (Task 2) |
| Formulir diisi di kertas oleh enumerator | Tidak ada formulir kosong | Formulir kosong (Task 2) |
| Target LOS per jalur (komponen 5) | Kolom ada, **tidak ada layar untuk mengisinya** dan model tidak terdaftar di Django admin; audit DM tipe II tidak bisa difinalkan | Pengaturan jalur (Task 1) |
| Tarif acuan (komponen 6) | Diisi per sampel di lembar; nominal tidak boleh dikarang | Tetap per sampel, tidak ada perubahan |
| Isi 124 rekam medis | Pekerjaan pengumpulan data peneliti | Di luar plan |
| Berkas .docx per sampel | Tidak ada pustaka .docx di `requirements`; cetak peramban sudah menghasilkan PDF | Di luar plan, dicatat |

## Global Constraints

- Tanpa dependensi baru; tanpa em dash (U+2014) pada teks antarmuka; semua teks Indonesia.
- Tombol dan target sentuh di halaman biasa minimal 44px (`min-height: 44px`).
- Nilai klinis, target LOS, dan tarif tidak pernah diisi oleh kode atau seed. Layar pengaturan hanya menyimpan apa yang diketik manajer.
- Akses baca halaman cetak sampel sama dengan lembar: `boleh_baca_semua_audit_cp(user)` atau user adalah `auditor` atau `auditor_kedua` sampel itu, selain itu 403. Formulir kosong tidak memuat data pasien: cukup login.
- Aksi tulis pengaturan jalur hanya `_is_manager(user)`; selain itu 403. Semua POST memakai CSRF.
- Halaman cetak tidak memuat nama pasien. Boleh memuat no. RM dan nama DPJP sampel (sama dengan lembar), tidak boleh memuat nama pasien.
- Tabel baru tidak ada; tanpa migrasi.

## Review Focus

- Jalur yang punya sampel FINAL: mengubah `target_los_hari` atau `toleransi_biaya_persen` mengubah hasil audit final secara diam-diam. Harus ditolak dengan pesan jelas.
- Target LOS dikosongkan kembali atau diisi 0 atau negatif atau 1000: ditolak atau diterima sesuai aturan (kosong sah, 1 sampai 365).
- Toleransi biaya di luar 0 sampai 100, atau bukan angka: ditolak, jangan 500.
- Sampel tanpa jawaban sama sekali: baris cetak kosong, bukan "Tidak (0)".
- Butir berkategori PASIEN dan butir NA tidak boleh menurunkan nilai baris menjadi Tidak.
- Teks bebas (penjelasan, catatan) yang berisi `<script>` harus ter-escape di halaman cetak.
- Staf tanpa penugasan membuka cetak sampel orang lain: 403 tanpa membocorkan no. RM.

---

### Task 1: Pengaturan jalur klinis

**Files:**
- Modify: `akreditasi/cp_audit_services.py` (tambah di akhir)
- Modify: `akreditasi/cp_audit_views.py`, `akreditasi/cp_audit_urls.py`
- Create: `templates/akreditasi/cp_audit_jalur.html`, `templates/akreditasi/cp_audit_jalur_form.html`
- Modify: `templates/akreditasi/cp_audit_daftar.html` (tautan "Pengaturan jalur", hanya `boleh_kelola`)
- Test: `akreditasi/tests_cp_audit_jalur.py`

**Interfaces:**
- Consumes: `JalurKlinis` (`kode, nama, versi_cp, target_los_hari, kode_tarif_acuan, toleransi_biaya_persen, sumber_acuan, ditinjau_oleh, ditinjau_pada, aktif`), `AuditKepatuhanCP` (`jalur`, `status`), `_is_manager`, `AuditLog` (field `user, action, model_name, object_repr, detail`, lihat `_log` di `akreditasi/indikator_views.py`), helper pabrik `akreditasi/tests_cp_audit_helpers.py` (`buat_user`, `buat_jalur`, `buat_sub_kriteria`, `buat_sampel`).
- Produces:
  - `class JalurTidakValid(ValueError)` dengan atribut `galat: list[str]`.
  - `ubah_jalur(jalur: JalurKlinis, user, data: dict) -> JalurKlinis`. `data` berkunci `versi_cp, target_los_hari, kode_tarif_acuan, toleransi_biaya_persen, sumber_acuan, aktif, ditinjau` (nilai string dari formulir; `aktif` dan `ditinjau` boleh bertipe bool). Aturan: `target_los_hari` kosong sah (jadi `None`), selain itu bilangan bulat 1 sampai 365; `toleransi_biaya_persen` desimal 0 sampai 100, kosong tidak sah; `versi_cp` dan `kode_tarif_acuan` maksimal 50 karakter; bila ada sampel `FINAL` untuk jalur itu dan `target_los_hari` atau `toleransi_biaya_persen` berubah nilainya, raise `JalurTidakValid` berisi pesan yang menyebut jumlah sampel final. `ditinjau` benar: isi `ditinjau_oleh=user`, `ditinjau_pada=hari ini`; salah: keduanya dikosongkan. Selalu tulis satu `AuditLog` berisi nilai lama dan baru. Dibungkus `transaction.atomic`.
  - Rute `cp_audit_jalur` (`audit-cp/jalur/`) dan `cp_audit_jalur_ubah` (`audit-cp/jalur/<int:pk>/`).

- [ ] **Step 1: Tulis tes** di `akreditasi/tests_cp_audit_jalur.py` (kelas `CpAuditJalurTest`, `setUp` membuat `manajer` role `ADMIN_RS`, `staf` role `STAF_NAKES`, `asesor` role `ASESOR`, satu jalur `buat_jalur(kode='CP-ATUR', target_los=None)`):
  - `test_ubah_jalur_menyimpan_nilai_dan_menulis_auditlog`: panggil `ubah_jalur` dengan `target_los_hari='7'`, `toleransi_biaya_persen='10'`; `refresh_from_db` memberi 7 dan `Decimal('10')`; tepat satu `AuditLog` baru yang `detail`-nya memuat `7`.
  - `test_target_kosong_sah_dan_menjadi_none`.
  - `test_target_nol_negatif_atau_di_atas_365_ditolak`: nilai `'0'`, `'-1'`, `'366'`, `'abc'` masing-masing `JalurTidakValid`.
  - `test_toleransi_di_luar_0_sampai_100_atau_kosong_ditolak`: `'-1'`, `'100.01'`, `''`, `'x'`.
  - `test_jalur_dengan_sampel_final_menolak_ubah_target_dan_toleransi`: buat sampel `status='FINAL'`, ubah target jadi nilai lain gagal dan nilai di DB tidak berubah; ubah `versi_cp` saja tetap berhasil.
  - `test_ditinjau_diisi_dan_dikosongkan`.
  - `test_halaman_daftar_jalur_manajer_200_staf_dan_asesor_403`: `cp_audit_jalur` dan `cp_audit_jalur_ubah` GET.
  - `test_post_ubah_oleh_staf_403_dan_nilai_tidak_berubah`.
  - `test_post_tidak_valid_menampilkan_400_dengan_pesan`: POST target `'999'` ke `cp_audit_jalur_ubah` oleh manajer memberi status 400 dan memuat kata `365`.
  - `test_daftar_jalur_menandai_target_kosong`: respons memuat teks `Target LOS belum ditetapkan` untuk jalur tanpa target.
- [ ] **Step 2: Jalankan, pastikan gagal** (`manage.py test akreditasi.tests_cp_audit_jalur --noinput`). Harapan: ImportError atau NoReverseMatch.
- [ ] **Step 3: Implementasikan `JalurTidakValid` dan `ubah_jalur`** di `akreditasi/cp_audit_services.py` sesuai blok Interfaces.
- [ ] **Step 4: Implementasikan dua tampilan** di `akreditasi/cp_audit_views.py` (keduanya `@login_required`, manajer-only dengan `PermissionDenied`; POST ubah memanggil `ubah_jalur`, galat tampil dengan status 400 dan isian tetap, sukses `messages.success` lalu redirect ke `cp_audit_jalur`), dua rute, dua templat (`extends "base.html"`, kartu per jalur: nama, target LOS atau "Target LOS belum ditetapkan" dengan catatan "audit jalur ini belum bisa difinalkan", toleransi, status tinjau, jumlah sampel draf dan final; tombol Ubah 44px), dan tautan "Pengaturan jalur" di daftar untuk `boleh_kelola`.
- [ ] **Step 5: Jalankan tes task ini** sampai hijau, lalu `manage.py test akreditasi.tests_cp_audit_views akreditasi.tests_cp_audit_akses --noinput` hijau.
- [ ] **Step 6: Commit** `feat(mutu): layar pengaturan target jalur klinis audit CP`.

---

### Task 2: Tampilan cetak lembar dan formulir kosong

**Files:**
- Modify: `akreditasi/cp_audit_services.py`, `akreditasi/cp_audit_views.py`, `akreditasi/cp_audit_urls.py`
- Create: `templates/akreditasi/cp_audit_cetak.html` (mandiri, tanpa `extends`), `templates/akreditasi/cp_audit_cetak_kosong.html` (mandiri)
- Test: `akreditasi/tests_cp_audit_cetak.py`

**Interfaces:**
- Consumes: `butir_per_komponen`, `hasil_audit`, `_jawaban_auditor`, `_sub_kriteria_berlaku`, `efektif`, `Butir`, `KATEGORI_VARIANSI_CHOICES`, `boleh_baca_semua_audit_cp`, `LABEL_KOMPONEN`.
- Produces:
  - Konstanta `KOMPONEN_FORMULIR` (tuple 6 pasangan `(kode, teks)`) di `cp_audit_services.py`, teksnya persis dari instrumen: K1 `Asesmen Awal dan Kriteria Masuk: Kesesuaian penegakan diagnosis utama dan pemenuhan kriteria inklusi pasien masuk ke dalam alur Clinical Pathway.`; K2 `Kelengkapan Pemeriksaan Penunjang: Pelaksanaan pemeriksaan laboratorium dan radiologi/diagnostik sesuai jadwal tahapan hari rawat pada Clinical Pathway.`; K3 `Kepatuhan Jenis dan Dosis Terapi Obat: Kesesuaian pemberian obat-obatan dengan formularium rumah sakit dan protokol terapi pada Clinical Pathway.`; K4 `Integritas Asuhan Keperawatan dan Sasaran Keselamatan Pasien: Dokumentasi intervensi keperawatan, edukasi terintegrasi, dan penerapan SKP (identifikasi, risiko jatuh, double check obat).`; K5 `Kesesuaian Lama Hari Rawat Inap (Length of Stay / LOS): Pasien dipulangkan sesuai target jumlah hari rawat yang ditetapkan pada Clinical Pathway tanpa penundaan non-klinis.`; K6 `Pengendalian Variansi Biaya (Cost Variance): Total biaya riil perawatan sesuai dengan paket/estimasi standar biaya Clinical Pathway tanpa pembengkakan variasi yang tidak terjustifikasi.`
  - `ringkas_formulir(sampel) -> list[dict]`: enam dict urut K1 sampai K6 berkunci `kode, no (1..6), teks, nilai, catatan`. `nilai` salah satu `'SESUAI'`, `'TIDAK'`, `'NA'`, atau `''` (belum ada jawaban atau data). K1 sampai K4: dari `butir_per_komponen`, pakai `efektif` pada tiap `Butir`; ada satu `TIDAK` efektif maka `TIDAK`; kalau tidak ada `TIDAK` tetapi ada `SESUAI` maka `SESUAI`; semua `NA` maka `NA`; tanpa butir maka `''`. K5: satu `Butir` dari `butir_per_komponen(sampel)['K5']` dengan aturan yang sama (kosong bila tidak ada). K6: `hasil_audit(sampel)['k6']` (`None` menjadi `''`). `catatan`: untuk tiap jawaban `TIDAK` pada komponen itu satu segmen `"<kode butir>: <label kategori>"` ditambah `" - <penjelasan>"` bila penjelasan terisi, digabung `"; "`; K5 memakai `kategori_variansi_los` dan `penjelasan_los`, K6 memakai `kategori_variansi_biaya` dan `penjelasan_biaya`, hanya bila nilainya `TIDAK`. Label kategori dari `KATEGORI_VARIANSI_CHOICES`.
  - Rute `cp_audit_cetak` (`audit-cp/<int:pk>/cetak/`) dan `cp_audit_cetak_kosong` (`audit-cp/formulir-kosong/`, parameter opsional `?jalur=<kode>`).

- [ ] **Step 1: Tulis tes** di `akreditasi/tests_cp_audit_cetak.py` (`setUp`: `buat_sub_kriteria()`, jalur `CP-CTK` target LOS 5, manajer, staf, asesor):
  - `test_ringkas_formulir_enam_baris_dan_teks_instrumen`: panjang 6, kode urut K1..K6, `teks` baris 5 memuat `Length of Stay`, baris 6 memuat `Cost Variance`.
  - `test_sampel_tanpa_jawaban_barisnya_kosong`: K1 sampai K4 `nilai == ''`.
  - `test_semua_sesuai_baris_sesuai`: pakai helper `jawab(sampel, user)` (semua `SESUAI`); K1 sampai K4 `'SESUAI'`.
  - `test_satu_tidak_menurunkan_baris_dan_mengisi_catatan`: `jawab_peta` K2.1 `('TIDAK','SISTEM','CT-scan terlambat')` memberi K2 `'TIDAK'` dan catatan memuat `K2.1`, `Sistem atau fasilitas RS`, `CT-scan terlambat`; K1 tetap `'SESUAI'`.
  - `test_tidak_berkategori_pasien_tidak_menurunkan_baris`: K3.1 `('TIDAK','PASIEN')` memberi K3 `'SESUAI'` bila butir K3 lain sesuai atau `'NA'`-semua sesuai aturan, dan tidak `'TIDAK'`.
  - `test_k5_k6_dari_los_dan_biaya`: sampel LOS 3 hari target 5 dan biaya sama tarif memberi K5 `'SESUAI'` dan K6 `'SESUAI'`; biaya 2x tarif tanpa kategori memberi K6 `'TIDAK'`.
  - `test_cetak_manajer_200_memuat_header_dan_enam_baris_dan_tanpa_sidebar`: respons memuat `no_rm` sampel, kata `Kode Sampel Audit`, `Catatan Variansi`, dan tidak memuat `sidebar`.
  - `test_cetak_meng_escape_penjelasan_berisi_script`: penjelasan `<script>alert(1)</script>` pada butir `TIDAK` tidak muncul mentah di respons.
  - `test_cetak_staf_tanpa_penugasan_403_tanpa_no_rm`; `test_cetak_auditor_kedua_staf_200`; `test_cetak_anonim_302`.
  - `test_formulir_kosong_login_saja_memuat_kotak_kosong`: staf 200, memuat `Kode Sampel Audit` dan enam teks komponen, tidak memuat no. RM sampel mana pun; dengan `?jalur=CP-CTK` memuat nama jalur dan uraian butir jalur (butir generik dan khusus jalur saja, tidak butir jalur lain); `?jalur=tidak-ada` memberi 404.
  - `test_formulir_kosong_anonim_302`.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasikan `KOMPONEN_FORMULIR` dan `ringkas_formulir`** sesuai Interfaces.
- [ ] **Step 4: Implementasikan dua tampilan, dua rute, dua templat.** Cetak sampel: `@login_required`, gerbang akses sama dengan `cp_audit_lembar`, konteks `sampel`, `baris=ringkas_formulir(sampel)`, `hasil`, daftar butir per komponen dari `butir_per_komponen`-setara untuk lampiran (kode butir, uraian, nilai, kategori, penjelasan; ambil dari `_sub_kriteria_berlaku` dan `_jawaban_auditor`). Templat mandiri: `<!doctype html>`, `<meta charset>`, viewport, CSS inline dengan `@page { size: A4; margin: 15mm }`, tabel bergaris dengan kolom No, Komponen Audit, Sesuai (1), Tidak (0), Catatan Variansi (centang `&#10003;` pada kolom terpilih, `NA` ditulis `Tidak berlaku` pada kolom catatan), blok header berisi kode sampel, no. RM, diagnosis (nama jalur), ruang, tanggal masuk, tanggal keluar, total LOS dalam hari, lalu skor kepatuhan layanan dan kesesuaian pengisian dari `hasil`, baris tanda tangan auditor dan tanggal audit, lampiran per butir di halaman berikutnya (`page-break-before`), dan tombol "Cetak" (`window.print()`, 44px, kelas `no-print` disembunyikan saat cetak). Formulir kosong: header dengan titik-titik isian, enam baris komponen dengan kotak kosong `&#9744;`, lampiran daftar butir (generik + jalur terpilih bila ada) dengan kotak Sesuai, Tidak, Tidak berlaku, dan legenda kategori variansi. Bila `?jalur=` kosong, lampiran hanya butir generik dan baris teks "Pilih jalur untuk memuat butir khusus".
- [ ] **Step 5: Jalankan tes task ini** hijau, lalu `tests_cp_audit_views`, `tests_cp_audit_akses`, `tests_cp_audit_smoke`.
- [ ] **Step 6: Commit** `feat(mutu): cetak lembar audit CP dan formulir kosong sesuai instrumen`.

---

### Task 3: Tautan antarmuka, verifikasi, dan catatan

**Files:**
- Modify: `templates/akreditasi/cp_audit_lembar.html` (tombol "Cetak formulir" ke `cp_audit_cetak`, `target="_blank"`, `rel="noopener"`, 44px)
- Modify: `templates/akreditasi/cp_audit_daftar.html` (tombol "Formulir kosong" ke `cp_audit_cetak_kosong`, tampil untuk semua yang melihat daftar)
- Modify: `akreditasi/tests_cp_audit_smoke.py` (render dua halaman baru ikut diuji)
- Modify: file plan ini (bagian "Catatan eksekusi")

- [ ] **Step 1: Tulis tes** di `akreditasi/tests_cp_audit_smoke.py`: `test_lembar_memuat_tautan_cetak` (respons lembar memuat URL `cp_audit_cetak` sampel) dan `test_daftar_memuat_tautan_formulir_kosong`.
- [ ] **Step 2: Jalankan, pastikan gagal; tambahkan kedua tautan; jalankan sampai hijau.**
- [ ] **Step 3: Regresi** modul audit CP, sidebar, risiko RBAC, keamanan: `manage.py test akreditasi.tests_cp_audit_akses akreditasi.tests_cp_audit_jalur akreditasi.tests_cp_audit_cetak akreditasi.tests_cp_audit_views akreditasi.tests_cp_audit_rekap akreditasi.tests_cp_audit_smoke akreditasi.tests_cp_audit_final akreditasi.tests_cp_audit_inm08 akreditasi.tests_cp_audit_models akreditasi.tests_cp_audit_sampel akreditasi.tests_cp_audit_seed akreditasi.tests_cp_audit_scoring akreditasi.tests_risiko_rbac akreditasi.tests_security akreditasi.tests_security_owasp --noinput` semua hijau.
- [ ] **Step 4: Verifikasi peramban lokal** (basis data lokal dicadangkan dulu dan dikembalikan): pengaturan jalur menyimpan target DM tipe II lalu audit DM bisa difinalkan; cetak lembar terisi dan formulir kosong tampil rapi pada pratinjau cetak A4 dan pada lebar 390px tanpa guliran horizontal.
- [ ] **Step 5: Isi "Catatan eksekusi"**, commit `docs(mutu): catatan eksekusi pelengkap instrumen audit CP`.

## Self-review

- **Cakupan:** setiap baris "Tindakan" pada tabel analisis punya task; dua baris "Di luar plan" disebut sebagai batas.
- **Konsistensi nama:** `ubah_jalur`, `JalurTidakValid`, `ringkas_formulir`, `KOMPONEN_FORMULIR`, rute `cp_audit_jalur`, `cp_audit_jalur_ubah`, `cp_audit_cetak`, `cp_audit_cetak_kosong` dipakai sama di semua task.
- **Review Focus:** tujuh baris, masing-masing punya tes (final+ubah, batas target, batas toleransi, sampel kosong, PASIEN dan NA, escape script, 403 staf).

## Catatan eksekusi (2026-12-05)

- Dikerjakan lewat Hermes (deepseek `mv/deepseek-v4-1-flash-1017`, tanpa alat, satu berkas per permintaan); jawaban diterapkan dan diuji oleh Claude. Tidak ada jawaban yang menggantung kali ini; tiga prompt paralel berjalan baik.
- TDD: tiap kelompok tes ditulis lebih dulu dan terbukti gagal (ImportError atau NoReverseMatch) sebelum kodenya diterapkan. Uji mutasi: mematikan penjaga sampel final membuat tes `test_jalur_dengan_sampel_final_menolak_ubah_target_dan_toleransi` gagal.
- Teks enam komponen `KOMPONEN_FORMULIR` dicocokkan otomatis dengan `instrumen audit.docx` (cocok persis semuanya).
- Penyimpangan kecil dari plan: tes `test_tidak_berkategori_pasien_tidak_menurunkan_baris` dipertegas menjadi `NA` (hanya satu butir K3 di fixture, dan butir PASIEN keluar dari penyebut); tes formulir kosong dipecah menjadi tiga tes terpisah (jalur, jalur tidak ada, tanpa jalur).
- Hasil uji: 6 tes layanan jalur, 4 tes tampilan jalur, 6 tes `ringkas_formulir`, 11 tes tampilan cetak, 2 tes smoke baru. Regresi dalam tiga kelompok: audit CP 127 tes OK, RBAC risiko dan keamanan 36 tes OK, sidebar 30 tes OK. Regresi gabungan sekali jalan pernah dihentikan sistem karena memori kritis, lalu diulang per kelompok.
- Verifikasi peramban lokal: cetak A4 (mode cetak 794 px) sesuai formulir kertas, teks berisi HTML ter-escape, tanpa guliran horizontal pada 390 px, kontrol minimal 44 px, pengaturan jalur menyimpan target dan penanda Komite Medik. Basis data lokal dicadangkan dan dipulihkan; akun uji dihapus.
- Keterbatasan yang diketahui: pada lebar ponsel kotak isian header formulir kosong menyempit (halaman ini dimaksudkan untuk dicetak di kertas A4). Berkas .docx per sampel tidak dibuat; cetak peramban menghasilkan PDF.
- Cabang ini bertumpuk di atas PR #10 (pembatasan akses baca); merge #10 lebih dulu.
