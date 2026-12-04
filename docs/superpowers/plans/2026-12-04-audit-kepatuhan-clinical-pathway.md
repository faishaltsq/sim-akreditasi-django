# Audit Kepatuhan Clinical Pathway Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Memindahkan Instrumen 2 (lembar audit kepatuhan Clinical Pathway) ke aplikasi dengan penghitungan sesuai PMK 30/2022 dan Kepdirjen HK.02.02/D/2681/2025, sehingga hasil bulanan mengisi INM-08.

**Architecture:** Modul baru di app `akreditasi` berawalan `cp_audit_*`: model (`cp_audit_models.py`), fungsi skor murni tanpa DB (`cp_audit_scoring.py`), layanan (`cp_audit_services.py`), tampilan dan URL. Data RME dibaca dari app `pasien` hanya untuk mengisi awal header dan menarik sampel. INM-08 diperbarui lewat `CatatanIndikator` yang sudah ada.

**Tech Stack:** Django 6.1, PostgreSQL (SQLite untuk tes), template Django, `django.test.TestCase`.

**Spec:** `docs/superpowers/specs/2026-12-04-audit-kepatuhan-clinical-pathway-design.md` (memuat tabel referensi R1-R17, butir khusus diagnosis, dan target LOS bersumber).

## Global Constraints

- Semua teks UI berbahasa Indonesia, tanpa em dash.
- Angka klinis, target LOS, dan butir khusus diagnosis hanya dari spec bagian 7. Tarif acuan **tidak** diisi seed. Target LOS DM tipe 2 kosong.
- Tabel baru memuat data pasien: wajib dikunci dari PostgREST (RLS) mengikuti `pasien/migrations/0056_rls_alokasi_bukti_edukasi.py`.
- Ekspor dan rekap tidak memuat no. RM, nama, atau DPJP. Hanya `kode_sampel`.
- Akses kelola memakai `akreditasi.indikator_views._is_manager`. Semua view `@login_required`. ASESOR hanya baca.
- Nilai jawaban: `SESUAI`, `TIDAK`, `NA`. Komponen: `K1` sampai `K6`. Kategori variansi: `PASIEN`, `TENAGA`, `SISTEM`, `ADMIN`, `LAIN`.
- Variasi `PASIEN` dan nilai `NA` keluar dari penyebut (PMK 30/2022). Butir `TIDAK` wajib berkategori variansi.
- Eksklusi INM-08: `status_keluar` `APS` dan `MENINGGAL`. `RUJUK` tidak dikeluarkan.
- Tes dijalankan per modul: `PYTHONUTF8=1 PYTHONPATH= "<venv>/Scripts/python.exe" manage.py test <label> --noinput`.
- File di repo tidak memuat path lokal, nama pengguna, atau rahasia.

## Review Focus

Masukan dan kondisi yang tidak disebut spec tetapi paling mungkin merusak hasil. Tiap baris punya tes pada task pemilik.

1. Butir `NA` dan butir `TIDAK` berkategori `PASIEN` tidak masuk penyebut. Kasus yang semua butirnya dikeluarkan menghasilkan persen `None`, bukan 0 dan bukan 100 (Task 1, 5).
2. Tanggal keluar kosong atau lebih awal dari tanggal masuk ditolak saat finalisasi. Masuk dan keluar hari yang sama menghasilkan LOS 1. Masuk 23:00 dan keluar 01:00 hari berikut menghasilkan LOS 1 (Task 1, 5).
3. Bulan tanpa kasus layak: sinkron INM-08 tidak membuat catatan dan tidak membagi nol. Sinkron ulang memperbarui baris yang sama (Task 5).
4. `tarif_acuan` sampel kosong atau 0 atau `target_los_hari` jalur kosong: finalisasi ditolak dengan pesan jelas, bukan `ZeroDivisionError` (Task 1, 5).
5. Ekspor CSV tidak memuat no. RM dan sel berawalan `=`, `+`, `-`, `@` dinetralkan (Task 7).

---

## File Structure

| Berkas | Tanggung jawab |
|---|---|
| `akreditasi/cp_audit_scoring.py` (baru) | Fungsi murni: penghitungan butir, LOS, biaya, ukuran sampel Slovin, kappa. Tanpa DB. |
| `akreditasi/cp_audit_models.py` (baru) | `JalurKlinis`, `SubKriteria`, `AuditKepatuhanCP`, `AuditJawaban`. |
| `akreditasi/models.py` (ubah, blok impor akhir) | Ekspor model baru. |
| `akreditasi/migrations/0064_cp_audit.py`, `0065_rls_cp_audit.py` (baru) | Skema dan penguncian RLS. |
| `akreditasi/management/commands/seed_cp_audit.py`, `_data_cp_audit.py` (baru) | Seed 5 jalur dan sub-kriteria bersumber. |
| `akreditasi/cp_audit_services.py` (baru) | Isi awal dari kunjungan, kerangka dan rancangan sampel, hasil, finalisasi, sinkron INM-08, rekap. |
| `akreditasi/cp_audit_views.py`, `cp_audit_urls.py` (baru) | Tampilan (tanpa berkas form terpisah). |
| `templates/akreditasi/cp_audit_*.html` (baru) | Daftar, form header, lembar, rekap. |
| `akreditasi/urls.py`, `templates/includes/sidebar.html` (ubah) | Rute dan menu. |
| `akreditasi/tests_cp_audit_*.py` (baru) | Tes per task. |

---

### Task 1: Fungsi skor murni

**Files:**
- Create: `akreditasi/cp_audit_scoring.py`
- Test: `akreditasi/tests_cp_audit_scoring.py` (`SimpleTestCase`)

**Interfaces:**
- Produces:
  - Konstanta `SESUAI='SESUAI'`, `TIDAK='TIDAK'`, `NA='NA'`, `KATEGORI_VARIANSI=('PASIEN','TENAGA','SISTEM','ADMIN','LAIN')`.
  - `@dataclass(frozen=True) Butir`: `nilai: str`, `kategori: str = ''`, `dijelaskan: bool = False`. Nilai selain tiga konstanta memunculkan `ValueError` saat dibuat. `nilai == 'TIDAK'` dengan `kategori` kosong memunculkan `ValueError('Butir Tidak wajib berkategori variansi.')`. Kategori di luar daftar memunculkan `ValueError`.
  - `efektif(b: Butir) -> str`: `'NA'` bila `b.nilai == 'NA'` atau (`b.nilai == 'TIDAK'` dan `b.kategori == 'PASIEN'`); selain itu `b.nilai`.
  - `hitung_kepatuhan(butir: list[Butir]) -> tuple[int, int]`: `(jumlah_sesuai, jumlah_berlaku)` atas nilai efektif. Berlaku = efektif `SESUAI` atau `TIDAK`.
  - `hitung_pengisian(butir: list[Butir]) -> tuple[int, int]`: `(sesuai + tidak yang dijelaskan dan bukan PASIEN, jumlah_berlaku)`.
  - `persen(pembilang: int, penyebut: int) -> Decimal | None`: `None` bila penyebut 0, dibulatkan 2 desimal.
  - `ringkas_kasus(butir) -> dict`: `sesuai`, `berlaku`, `persen_kepatuhan`, `sesuai_pengisian`, `persen_pengisian`, `penuh` (True bila `berlaku > 0` dan `sesuai == berlaku`).
  - `hitung_los(masuk: date, keluar: date) -> int`: selisih tanggal kalender, minimal 1, `keluar < masuk` memunculkan `ValueError`.
  - `nilai_los(los: int, target: int) -> str`: `SESUAI` bila `los <= target`, selain itu `TIDAK`. `arah_variansi(nilai: Decimal | int, acuan: Decimal | int) -> str`: `POSITIF` bila lebih rendah, `NEGATIF` bila lebih tinggi, `NETRAL` bila sama (LOS dan biaya, R3).
  - `variansi_biaya_persen(biaya: Decimal, tarif: Decimal) -> Decimal`: `(biaya - tarif) / tarif * 100`, 2 desimal. `tarif` kosong atau `<= 0` memunculkan `ValueError('Tarif acuan belum diisi.')`.
  - `nilai_biaya(biaya: Decimal, tarif: Decimal, toleransi: Decimal = Decimal('0')) -> str`: `SESUAI` bila variansi persen `<= toleransi`.
  - `besar_sampel(populasi: int, galat: Decimal = Decimal('0.05')) -> int`: `0` bila populasi `<= 0`; populasi bila `<= 30`; selain itu `ceil(N / (1 + N * galat**2))` (PMK 30/2022, R1).
  - `kappa_cohen(a: list[str], b: list[str]) -> Decimal | None` dan `interpretasi_kappa(k: Decimal | None) -> str` dengan pita Landis dan Koch: `<0` "Sangat rendah" (juga untuk 0,00-0,20), 0,21-0,40 "Cukup", 0,41-0,60 "Sedang", 0,61-0,80 "Kuat", 0,81-1,00 "Hampir sempurna", `None` "Belum dapat dihitung".

- [ ] **Step 1: Tulis tes yang gagal.** Nama dan asersi:
  - `test_butir_tidak_tanpa_kategori_ditolak`, `test_butir_nilai_asing_ditolak`.
  - `test_efektif_pasien_dikeluarkan`: `Butir('TIDAK','PASIEN')` efektif `NA`; `Butir('TIDAK','SISTEM')` efektif `TIDAK`.
  - `test_kepatuhan_mengabaikan_na_dan_variasi_pasien`: 3 `SESUAI`, 1 `TIDAK/TENAGA`, 1 `NA`, 1 `TIDAK/PASIEN` memberi `(3, 4)`.
  - `test_pengisian_menghitung_tidak_yang_dijelaskan`: sama seperti di atas dengan butir `TIDAK/TENAGA` `dijelaskan=True` memberi `(4, 4)`; tanpa penjelasan `(3, 4)`.
  - `test_persen_penyebut_nol_none`.
  - `test_ringkas_kasus_semua_dikeluarkan`: semua `NA` memberi `persen_kepatuhan is None` dan `penuh is False`.
  - `test_ringkas_kasus_penuh`.
  - `test_los_hari_sama_adalah_satu`, `test_los_lewat_tengah_malam_adalah_satu` (2026-12-01 ke 2026-12-02), `test_los_lima_hari`, `test_los_keluar_sebelum_masuk_ditolak`.
  - `test_nilai_los_batas`: 5 vs target 5 `SESUAI`, 6 vs 5 `TIDAK`.
  - `test_arah_variansi_positif_negatif_netral`.
  - `test_variansi_biaya_persen`: `Decimal('1100000'), Decimal('1000000') -> Decimal('10.00')`.
  - `test_nilai_biaya_toleransi_nol_default`: biaya sama dengan tarif `SESUAI`, lebih 1 rupiah `TIDAK`; dengan toleransi 10: 10% tepat `SESUAI`, 10,01% `TIDAK`.
  - `test_tarif_nol_atau_none_ditolak`.
  - `test_besar_sampel_batas_30`: 0 -> 0, 18 -> 18, 30 -> 30, 31 -> 29 (hitung: 31 / (1 + 31 × 0,0025) = 28,77 dibulatkan naik 29), 124 -> 95, 296 -> 171.
  - `test_kappa_sama_persis_satu`, `test_kappa_kebetulan_nol`, `test_kappa_panjang_beda_none`.
  - `test_interpretasi_kappa_pita`: 0.0 "Sangat rendah", 0.30 "Cukup", 0.50 "Sedang", 0.70 "Kuat", 0.90 "Hampir sempurna", None "Belum dapat dihitung".

- [ ] **Step 2: Jalankan tes, pastikan gagal.**
  Run: `manage.py test akreditasi.tests_cp_audit_scoring --noinput`
  Expected: ERROR `ModuleNotFoundError` untuk `cp_audit_scoring`.

- [ ] **Step 3: Implementasikan semua fungsi** di `cp_audit_scoring.py`. Semua nilai uang dan persen memakai `Decimal`. Kappa: `(po - pe) / (1 - pe)` atas kategori yang muncul pada kedua daftar.

- [ ] **Step 4: Jalankan tes, pastikan lulus.**

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/cp_audit_scoring.py akreditasi/tests_cp_audit_scoring.py
  git commit -m "feat(mutu): fungsi skor audit kepatuhan clinical pathway"
  ```

---

### Task 2: Model, migrasi, dan penguncian RLS

**Files:**
- Create: `akreditasi/cp_audit_models.py`, `akreditasi/migrations/0064_cp_audit.py` (hasil `makemigrations`), `akreditasi/migrations/0065_rls_cp_audit.py`
- Modify: `akreditasi/models.py` (tambah impor pada blok impor akhir, baris 553-575)
- Test: `akreditasi/tests_cp_audit_models.py`

**Interfaces:**
- Consumes: konstanta Task 1.
- Produces model (`app_label='akreditasi'`):
  - `JalurKlinis`: `kode` (unik), `nama`, `icd10_prefix` (JSON list str), `versi_cp` (char, blank), `target_los_hari` (PositiveSmallInt, null), `kode_tarif_acuan` (char, blank), `toleransi_biaya_persen` (Decimal 5,2, default 0), `target_sampel` (PositiveSmallInt, default 0), `sumber_acuan` (text, blank), `ditinjau_oleh` (FK user, null), `ditinjau_pada` (date, null), `aktif`.
  - `SubKriteria`: `komponen` (choices `K1` sampai `K4`), `jalur` (FK null = generik), `kode` (unik), `uraian`, `acuan` (char 300, blank), `urutan`, `aktif`.
  - `AuditKepatuhanCP`: `kode_sampel` (unik), `kunjungan` (FK `pasien.KunjunganPasien`, `SET_NULL`, null), `no_rm` (char, blank), `jalur` (FK `PROTECT`), `ruang`, `penjamin`, `dpjp`, `tanggal_masuk`, `tanggal_keluar` (Date, null), `status_keluar` (`PULANG`, `APS`, `RUJUK`, `MENINGGAL`), `cp_digunakan` (bool, default True), `biaya_riil` (Decimal 14,2, null), `kode_cbg` (char, blank), `tarif_acuan` (Decimal 14,2, null), `kategori_variansi_los` (choices, blank), `penjelasan_los` (text, blank), `kategori_variansi_biaya` (choices, blank), `penjelasan_biaya` (text, blank), `catatan`, `auditor` (FK user `PROTECT`), `auditor_kedua` (FK user, null), `tanggal_audit` (date), `status` (`DRAFT`, `FINAL`), `finalisasi_pada` (datetime, null), `benih_sampel` (int, null).
  - `AuditJawaban`: `sampel` (FK, `related_name='jawaban'`), `sub_kriteria` (FK `PROTECT`), `penilai` (FK user), `nilai` (choices), `kategori_variansi` (choices, blank), `penjelasan` (text, blank). Unik `(sampel, sub_kriteria, penilai)`.
  - Konstanta `KATEGORI_VARIANSI_CHOICES = [('PASIEN','Kondisi atau komorbid pasien'),('TENAGA','Tenaga klinis'),('SISTEM','Sistem atau fasilitas RS'),('ADMIN','Administratif atau penjamin'),('LAIN','Lain-lain')]`.
  - Properti `AuditKepatuhanCP.los_hari` (`hitung_los`, `None` bila tanggal keluar kosong). Kendala unik parsial: satu `kunjungan` hanya satu kali diaudit (`condition=Q(kunjungan__isnull=False)`).

- [ ] **Step 1: Tulis tes yang gagal.**
  - `test_kunjungan_tidak_bisa_diaudit_dua_kali` (`IntegrityError`).
  - `test_jawaban_unik_per_penilai`.
  - `test_los_hari_none_bila_belum_keluar`.
  - `test_jalur_toleransi_biaya_default_nol_dan_belum_ditinjau`.
  - `test_rls_dilewati_di_sqlite`: `protect_tables` dengan koneksi SQLite tidak melempar galat.

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: ERROR impor model.

- [ ] **Step 3: Implementasikan model**, tambah impor di `akreditasi/models.py`, jalankan `makemigrations akreditasi -n cp_audit`. Tulis `0065_rls_cp_audit.py` meniru `pasien/migrations/0056_rls_alokasi_bukti_edukasi.py` untuk keempat tabel. Catatan: migrasi SQLite dari nol pernah gagal di `akreditasi.0041` (diketahui, bukan bagian pekerjaan ini).

- [ ] **Step 4: Jalankan tes, pastikan lulus**, lalu `manage.py makemigrations --check --dry-run` bersih.

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/cp_audit_models.py akreditasi/models.py akreditasi/migrations/0064_cp_audit.py akreditasi/migrations/0065_rls_cp_audit.py akreditasi/tests_cp_audit_models.py
  git commit -m "feat(mutu): model audit kepatuhan clinical pathway dan penguncian RLS"
  ```

---

### Task 3: Seed jalur klinis dan sub-kriteria bersumber

**Files:**
- Create: `akreditasi/management/commands/seed_cp_audit.py`, `akreditasi/management/commands/_data_cp_audit.py`
- Test: `akreditasi/tests_cp_audit_seed.py`

**Interfaces:**
- Consumes: model Task 2.
- Produces: perintah `seed_cp_audit`, idempoten dengan `get_or_create` pada `kode` (tidak menimpa isian manusia).
  - Jalur (nilai dari spec bagian 7): `CP-SC` (`["O82"]`, sampel 36, LOS 3, `kode_tarif_acuan` `O-6-10`), `CP-STROKE` (`["I63"]`, 26, LOS 8, `G-4-13/G-4-14/G-4-15`), `CP-DBD` (`["A91"]`, 23, LOS 5, kosong), `CP-APPENDISITIS` (`["K35"]`, 21, LOS 3, kosong), `CP-DM2` (`["E11"]`, 18, **LOS None**, `E-4-10`). `sumber_acuan` memuat sumber LOS dan kalimat "Acuan literatur, bukan CP rumah sakit; ditetapkan Komite Medik." `ditinjau_oleh` kosong.
  - Sub-kriteria generik (`jalur=None`), tiap butir `acuan` = "PMK 30/2022" atau "Kepmenkes 1128/2022 (SKP)": K1.1 diagnosis utama sesuai ICD-10 jalur, K1.2 kriteria inklusi terdokumentasi, K1.3 asesmen awal medis lengkap; K2.1 laboratorium sesuai jadwal CP, K2.2 radiologi atau diagnostik sesuai jadwal CP, K2.3 hasil kritis dilaporkan dan terdokumentasi; K3.1 obat sesuai formularium (Fornas atau RS), K3.2 jenis obat sesuai protokol CP, K3.3 dosis, frekuensi, dan rute sesuai; K4.1 intervensi keperawatan terdokumentasi, K4.2 edukasi terintegrasi terdokumentasi, K4.3 identifikasi pasien, K4.4 skrining risiko jatuh, K4.5 double check obat high alert.
  - Butir khusus (acuan wajib terisi, teks dari spec bagian 7): `SC-1` dan `APP-1` (komponen K3, antibiotik profilaksis ≤ 60 menit sebelum insisi, ASHP/IDSA/SIS/SHEA 2013); `STR-1` sampai `STR-5` (K2 untuk CT-scan kepala tanpa kontras, EKG 12 lead, gula darah sewaktu di IGD, labs rawat inap lipid/GDP/GD2PP; K4 untuk skrining disfagia sebelum makan, minum, atau obat oral; KMK HK.01.07/MENKES/304/2026); `DBD-1` sampai `DBD-3` (K2 pemantauan Hb/Ht/trombosit tiap 24 jam, K2 tiap 12 jam bila Ht naik 5-10% dan trombosit < 100.000, K3 volume rumatan 1500 + 20 × (BB − 20) ml/24 jam; KMK HK.01.07/MENKES/9845/2020, diberi tanda "dewasa"); `DM-1` sampai `DM-4` (K2 HbA1c bila belum diperiksa 3 bulan terakhir, K2 pemantauan glukosa terencana, K3 tidak memakai insulin sliding scale tunggal, K3 glukosa < 70 mg/dL ditangani; PNPK DM tipe 2 dan ADA).

- [ ] **Step 1: Tulis tes yang gagal.**
  - `test_seed_lima_jalur_sampel_124`: `sum(target_sampel) == 124`.
  - `test_seed_idempoten_dan_tidak_menimpa`: ubah `target_los_hari` salah satu jalur, seed ulang, nilai ubahan bertahan, jumlah baris tetap.
  - `test_target_los_sesuai_spec`: SC 3, STROKE 8, DBD 5, APPENDISITIS 3, DM2 `None`.
  - `test_tarif_tidak_diisi_dan_belum_ditinjau`: tidak ada field tarif nominal di `JalurKlinis`; `ditinjau_oleh is None` untuk semua.
  - `test_sub_kriteria_k1_sampai_k4_saja`.
  - `test_butir_khusus_semua_punya_acuan`: setiap butir dengan `jalur` terisi memiliki `acuan` tidak kosong.
  - `test_butir_dbd_ditandai_dewasa`.

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: `CommandError`.

- [ ] **Step 3: Implementasikan perintah dan data.**

- [ ] **Step 4: Jalankan tes, pastikan lulus.**

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/management/commands/seed_cp_audit.py akreditasi/management/commands/_data_cp_audit.py akreditasi/tests_cp_audit_seed.py
  git commit -m "feat(mutu): seed jalur klinis dan sub-kriteria bersumber untuk audit CP"
  ```

---

### Task 4: Kerangka, rancangan, dan tarikan sampel; isi awal dari RME

**Files:**
- Create: `akreditasi/cp_audit_services.py`
- Test: `akreditasi/tests_cp_audit_sampel.py`

**Interfaces:**
- Consumes: Task 1, 2; `pasien.models.KunjunganPasien`, `DiagnosisKunjungan`, `BillingItem`, `DischargeRecord`.
- Produces:
  - `kerangka_sampel(jalur: JalurKlinis, dari: date, sampai: date) -> QuerySet[KunjunganPasien]`: `jenis_kunjungan='RANAP'`, `tanggal_keluar` dalam rentang (tanggal), diagnosis utama berawalan salah satu `icd10_prefix` (`DiagnosisKunjungan` primer aktif, atau `diagnosa_keluar` bila tidak ada), **bukan** `status='MENINGGAL'`, **bukan** `discharge__kondisi_pulang='APS'`, belum punya `AuditKepatuhanCP`, tanpa duplikat.
  - `rancang_sampel(dari: date, sampai: date, galat: Decimal = Decimal('0.05')) -> list[dict]`: satu dict per jalur aktif: `{'jalur': JalurKlinis, 'populasi': int, 'n': int}` dengan `n = besar_sampel(populasi, galat)`.
  - `tarik_acak(kerangka, n: int, benih: int) -> list[int]`: PK terpilih urut naik, `random.Random(benih).sample` atas PK terurut. `n` melebihi populasi mengembalikan semua PK.
  - `isi_awal(kunjungan: KunjunganPasien) -> dict`: `no_rm`, `ruang`, `penjamin`, `dpjp`, `tanggal_masuk` (date), `tanggal_keluar` (date atau None), `status_keluar`, `biaya_riil` (Decimal, jumlah `subtotal` item tidak void). Hanya mengembalikan dict.

- [ ] **Step 1: Tulis tes yang gagal** (pabrik data kecil di tes):
  - `test_kerangka_hanya_ranap_dalam_rentang_dan_diagnosis_cocok`.
  - `test_kerangka_mengecualikan_meninggal_dan_aps`.
  - `test_kerangka_mengecualikan_yang_sudah_diaudit`.
  - `test_kerangka_tanpa_duplikat`.
  - `test_rancang_sampel_populasi_kecil_diambil_semua_dan_besar_pakai_slovin` (populasi 18 -> 18, populasi 124 -> 95).
  - `test_tarik_acak_deterministik_dengan_benih_sama`, `test_tarik_acak_beda_benih_beda_hasil`, `test_tarik_acak_n_lebih_besar_dari_populasi`.
  - `test_isi_awal_biaya_mengabaikan_item_void`.
  - `test_isi_awal_tanggal_keluar_kosong_bila_masih_dirawat`.

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: ERROR impor `cp_audit_services`.

- [ ] **Step 3: Implementasikan fungsi.** Pencocokan diagnosis: `Q` gabungan atas `diagnoses__is_primary/active/kode__startswith` dan `diagnosa_keluar__istartswith`, lalu `.distinct()`.

- [ ] **Step 4: Jalankan tes, pastikan lulus.**

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/cp_audit_services.py akreditasi/tests_cp_audit_sampel.py
  git commit -m "feat(mutu): kerangka, rancangan, dan tarikan sampel audit CP"
  ```

---

### Task 5: Hasil, finalisasi, buka kembali, sinkron INM-08, rekap

**Files:**
- Modify: `akreditasi/cp_audit_services.py`
- Test: `akreditasi/tests_cp_audit_final.py` (hasil, finalisasi, jawaban, buka kembali) dan `akreditasi/tests_cp_audit_inm08.py` (sinkron INM-08 dan rekap); pabrik bersama di `akreditasi/tests_cp_audit_helpers.py`

**Interfaces:**
- Consumes: Task 1, 2, 4.
- Produces (di `cp_audit_services.py`):
  - `class AuditTidakLengkap(ValueError)` dengan `masalah: list[str]`.
  - `butir_sampel(sampel) -> list[Butir]`: dari jawaban `penilai=sampel.auditor` atas sub-kriteria K1-K4 aktif yang berlaku (generik atau jalur sampel), ditambah satu butir K5 (LOS): `NA` bila `kategori_variansi_los=='PASIEN'` dan LOS > target; selain itu `nilai_los`; bila `TIDAK`, `kategori=kategori_variansi_los`, `dijelaskan=bool(penjelasan_los.strip())`.
  - `hasil_audit(sampel) -> dict`: `ringkas_kasus(butir_sampel(sampel))` ditambah `los`, `arah_los`, `biaya_persen`, `arah_biaya`, `k6` (`nilai_biaya` dengan toleransi jalur; `NA` bila `kategori_variansi_biaya=='PASIEN'` dan biaya melebihi). K6 tidak masuk butir INM-08.
  - `finalkan(sampel, user) -> AuditKepatuhanCP`: memeriksa semua sub-kriteria yang berlaku terjawab, setiap `TIDAK` berkategori, LOS yang melebihi target dan biaya yang melebihi tarif (dengan toleransi) berkategori variansi, tanggal masuk dan keluar valid, `jalur.target_los_hari` terisi, `tarif_acuan` dan `biaya_riil` terisi dan tarif > 0, `auditor` ada. Gagal memunculkan `AuditTidakLengkap`. Sukses: `status='FINAL'`, `finalisasi_pada`, `AuditLog`.
  - `buka_kembali(sampel, user, alasan: str)`: hanya `_is_manager(user)` (selain itu `PermissionDenied`), alasan minimal 5 karakter, status `DRAFT`, `AuditLog`.
  - `simpan_jawaban(sampel, penilai, data: list[dict])`: `data` berisi `sub_kriteria_id`, `nilai`, `kategori_variansi`, `penjelasan`. Ditolak `ValidationError` bila `sampel.status == 'FINAL'`.
  - `STATUS_DIKECUALIKAN = ('APS','MENINGGAL')`.
  - `sinkron_inm08(bulan: int, tahun: int, user) -> CatatanIndikator | None`: indikator `kode_indikator='INM-08'`, `inm_induk__isnull=True`. Kasus layak = `FINAL`, `status_keluar` tidak di `STATUS_DIKECUALIKAN`, `tanggal_keluar` pada bulan dan tahun itu. Pembilang = Σ `sesuai`, penyebut = Σ `berlaku`. Penyebut 0 mengembalikan `None` tanpa membuat baris. Selain itu `update_or_create` pada `(indikator, bulan, tahun)`; catatan berisi cacah kasus per jalur.
  - `rekap(tahun: int, bulan: int | None = None) -> dict`: per jalur dan total: `kasus`, `persen_kepatuhan` (Σsesuai/Σberlaku), `rerata_pengisian` (rerata `persen_pengisian` per kasus, kasus `None` diabaikan), `pemanfaatan_cp` (kasus `cp_digunakan` / seluruh kasus FINAL, persen), persen per komponen (K1-K5), K6 `sesuai/berlaku`, variansi tidak `PASIEN` per `(komponen, kategori)` urut turun, `kappa` dan `interpretasi_kappa` dari sampel yang punya jawaban `auditor_kedua`.

- [ ] **Step 1: Tulis tes yang gagal:**
  - `test_final_menolak_sub_kriteria_belum_terjawab` (pesan menyebut kode).
  - `test_final_menolak_tidak_tanpa_kategori`.
  - `test_final_menolak_tanggal_keluar_sebelum_masuk` dan `..._tanpa_tanggal_keluar`.
  - `test_final_menolak_tarif_acuan_kosong_atau_nol_tanpa_zerodivision`.
  - `test_final_menolak_target_los_jalur_kosong`.
  - `test_final_sukses_mengunci_dan_menulis_auditlog`.
  - `test_hasil_audit_na_dan_variasi_pasien_keluar_dari_penyebut`.
  - `test_hasil_audit_los_melebihi_target_menjadi_butir_tidak_dan_pasien_menjadi_na`.
  - `test_hasil_audit_biaya_terpisah_dari_inm`: K6 `TIDAK` tidak mengubah `sesuai` dan `berlaku`.
  - `test_jawaban_auditor_kedua_tidak_mengubah_skor`.
  - `test_simpan_jawaban_ditolak_setelah_final`.
  - `test_buka_kembali_hanya_manajer_dan_wajib_alasan`.
  - `test_sinkron_inm08_menghitung_butir_bukan_kasus` (dua kasus: 4 dari 5 dan 2 dari 4 memberi pembilang 6, penyebut 9).
  - `test_sinkron_inm08_mengecualikan_aps_meninggal_draft_dan_bulan_lain`.
  - `test_sinkron_inm08_bulan_kosong_tidak_membuat_baris`.
  - `test_sinkron_inm08_idempoten_memperbarui_baris_sama`.
  - `test_rekap_pemanfaatan_cp_dan_rerata_pengisian`.
  - `test_rekap_pareto_variansi_urut_turun_tanpa_pasien`.
  - `test_rekap_kappa_dua_penilai_identik_satu`.

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: `ImportError` pada fungsi baru.

- [ ] **Step 3: Implementasikan fungsi** dengan tanda tangan di atas, memakai `cp_audit_scoring`. Penulisan di dalam `transaction.atomic`; finalisasi memakai `select_for_update`.

- [ ] **Step 4: Jalankan tes, pastikan lulus.**

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/cp_audit_services.py akreditasi/tests_cp_audit_final.py
  git commit -m "feat(mutu): hasil, finalisasi, sinkron INM-08, dan rekap audit CP"
  ```

---

### Task 6: Tampilan kelola (daftar, header, lembar, finalisasi)

**Files:**
- Create: `akreditasi/cp_audit_views.py`, `akreditasi/cp_audit_urls.py`, `templates/akreditasi/cp_audit_daftar.html`, `cp_audit_form.html`, `cp_audit_tarik.html`, `cp_audit_lembar.html` (tanpa `cp_audit_forms.py`: view membaca `request.POST` langsung)
- Modify: `akreditasi/urls.py`
- Test: `akreditasi/tests_cp_audit_views.py`

**Interfaces:**
- Consumes: Task 2, 4, 5. `_is_manager` dari `akreditasi.indikator_views`.
- Produces rute (app `akreditasi`, awalan `audit-cp/`):
  - `cp_audit_daftar` GET `audit-cp/` (filter `jalur`, `status`, `tahun`, `bulan` via `input_parsing`, paginasi).
  - `cp_audit_baru` GET/POST `audit-cp/baru/` (opsional `?kunjungan=<id>` memakai `isi_awal`; `kode_sampel` otomatis `CPA-<tahun>-<urut 4 digit>`; `tarif_acuan` boleh diisi manual, nominal tidak diisi otomatis).
  - `cp_audit_lembar` GET/POST `audit-cp/<int:pk>/` (radio Sesuai, Tidak, Tidak Berlaku per butir; kolom kategori variansi dan penjelasan tampil bila Tidak; K5 dan K6 menampilkan hasil hitung otomatis, LOS, target, biaya, tarif acuan, persen variansi, arah variansi, serta dua angka: kepatuhan layanan dan kesesuaian pengisian).
  - `cp_audit_final` POST `audit-cp/<int:pk>/final/`, `cp_audit_buka` POST `audit-cp/<int:pk>/buka/` (field `alasan`).
  - `cp_audit_tarik` POST `audit-cp/tarik/` (field `jalur`, `dari`, `sampai`, `n`, `benih`): membuat sampel `DRAFT`, menyimpan `benih_sampel`. GET `audit-cp/tarik/` menampilkan `rancang_sampel` per jalur (populasi dan n yang disarankan).
- Akses: `_is_manager` boleh membuat, mengisi, finalkan, buka kembali, tarik sampel. ASESOR dan peran lain hanya GET daftar dan lembar; POST 403. Auditor kedua boleh POST jawaban pada lembarnya, tersimpan atas namanya, tidak boleh finalkan.
- Lembar FINAL terkunci (input disabled, tanpa tombol simpan).

- [ ] **Step 1: Tulis tes yang gagal:**
  - `test_anonim_dialihkan_ke_login` untuk semua rute.
  - `test_asesor_bisa_lihat_tapi_post_ditolak_403`.
  - `test_manajer_membuat_sampel_dari_kunjungan_dengan_isi_awal`.
  - `test_kode_sampel_berurutan_dan_unik`.
  - `test_lembar_menampilkan_generik_dan_khusus_jalur_saja`.
  - `test_post_jawaban_tersimpan_dan_dua_angka_ditampilkan`.
  - `test_post_tidak_tanpa_kategori_ditolak_400`.
  - `test_auditor_kedua_non_manajer_menjawab_tapi_tidak_bisa_final`.
  - `test_lembar_final_terkunci_dan_post_ditolak`.
  - `test_final_gagal_menampilkan_daftar_masalah`.
  - `test_tarik_sampel_membuat_draft_dengan_benih_dan_get_menampilkan_rancangan`.
  - `test_nilai_tidak_valid_ditolak_400`.

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: 404.

- [ ] **Step 3: Implementasikan form, view, URL, template.** Radio dengan `label` terhubung, target sentuh minimal 44px, mengikuti gaya `templates/akreditasi/logbook_form.html`. Seluruh teks Indonesia.

- [ ] **Step 4: Jalankan tes, pastikan lulus.**

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/cp_audit_views.py akreditasi/cp_audit_urls.py akreditasi/urls.py templates/akreditasi/cp_audit_daftar.html templates/akreditasi/cp_audit_form.html templates/akreditasi/cp_audit_tarik.html templates/akreditasi/cp_audit_lembar.html akreditasi/tests_cp_audit_views.py
  git commit -m "feat(mutu): tampilan kelola audit kepatuhan clinical pathway"
  ```

---

### Task 7: Rekap, ekspor CSV, sinkron INM-08, tautan ke register risiko

**Files:**
- Modify: `akreditasi/cp_audit_views.py`, `akreditasi/cp_audit_urls.py`
- Create: `templates/akreditasi/cp_audit_rekap.html`
- Test: `akreditasi/tests_cp_audit_rekap.py`

**Interfaces:**
- Consumes: `rekap`, `sinkron_inm08` (Task 5).
- Produces rute:
  - `cp_audit_rekap` GET `audit-cp/rekap/?tahun=&bulan=`: tabel per jalur (kasus, kepatuhan layanan, rerata kesesuaian pengisian, pemanfaatan CP), persen per komponen, K6 terpisah, Pareto variansi, kappa dengan interpretasi. Garis acuan: INM-08 `target_nilai` dibaca dari basis data (bukan angka tetap), kesesuaian pengisian 80% (Kepdirjen 2025), pemanfaatan 100%. Persen dengan penyebut 0 tampil "belum ada data". Tiap baris Pareto punya tautan "Usulkan risiko operasional" ke `risiko_input`.
  - `cp_audit_sinkron` POST `audit-cp/rekap/sinkron/` (`tahun`, `bulan`), hanya manajer, memanggil `sinkron_inm08`, menampilkan pesan (termasuk "tidak ada kasus layak" bila `None`).
  - `cp_audit_csv` GET `audit-cp/rekap/csv/?tahun=&bulan=`: satu baris per sampel FINAL: `kode_sampel`, jalur, tanggal masuk dan keluar, LOS, sesuai, berlaku, persen kepatuhan, persen pengisian, K6, kategori variansi. **Tanpa** no. RM, nama, DPJP. Sel teks berawalan `=`, `+`, `-`, `@` diberi awalan `'`.

- [ ] **Step 1: Tulis tes yang gagal:**
  - `test_rekap_menampilkan_target_inm08_dari_database` (ubah ke 85, halaman menampilkan 85).
  - `test_rekap_kosong_tidak_error`.
  - `test_rekap_menampilkan_garis_80_dan_100_persen`.
  - `test_sinkron_hanya_manajer`: ASESOR 403, manajer membuat `CatatanIndikator`.
  - `test_sinkron_bulan_kosong_menampilkan_pesan_tanpa_baris`.
  - `test_csv_tanpa_no_rm_nama_dpjp`.
  - `test_csv_menetralkan_sel_berawalan_rumus` (`=HYPERLINK("x")` keluar `'=HYPERLINK("x")`).
  - `test_csv_hanya_sampel_final`.
  - `test_tautan_risiko_mengarah_ke_risiko_input`.

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: 404.

- [ ] **Step 3: Implementasikan tampilan, rute, template.**

- [ ] **Step 4: Jalankan tes, pastikan lulus.**

- [ ] **Step 5: Commit.**
  ```bash
  git add akreditasi/cp_audit_views.py akreditasi/cp_audit_urls.py templates/akreditasi/cp_audit_rekap.html akreditasi/tests_cp_audit_rekap.py
  git commit -m "feat(mutu): rekap, ekspor, dan sinkron INM-08 audit CP"
  ```

---

### Task 8: Menu, uji render, regresi

**Files:**
- Modify: `templates/includes/sidebar.html` (tautan "Audit Clinical Pathway" setelah Indikator Mutu, baris 156)
- Test: `akreditasi/tests_cp_audit_smoke.py`

**Interfaces:**
- Consumes: rute Task 6-7.

- [ ] **Step 1: Tulis tes yang gagal:**
  - `test_semua_rute_audit_cp_render_200_untuk_manajer` (daftar, baru, tarik, lembar, rekap).
  - `test_sidebar_menampilkan_menu_untuk_manajer_dan_asesor`.
  - `test_teks_ui_tanpa_em_dash` (U+2014 tidak ada pada daftar, lembar, rekap).

- [ ] **Step 2: Jalankan tes, pastikan gagal.** Expected: FAIL pada sidebar.

- [ ] **Step 3: Tambah menu di sidebar**, penanda `active` bila URL memuat `audit-cp`.

- [ ] **Step 4: Regresi per modul**, hasil dibaca dari log: semua `akreditasi.tests_cp_audit_*`, ditambah `akreditasi.tests_indikator_form akreditasi.tests_evaluasi_indikator akreditasi.tests_smoke_render akreditasi.tests_security akreditasi.tests_sidebar_brand`. Expected: lulus. Kegagalan bawaan lingkungan dilaporkan apa adanya.

- [ ] **Step 5: Verifikasi di peramban lokal** (data contoh): jalankan seed, isi satu lembar sampai final, buka rekap, jalankan sinkron, cek `CatatanIndikator` INM-08. Laporkan hasil apa adanya.

- [ ] **Step 6: Commit.**
  ```bash
  git add templates/includes/sidebar.html akreditasi/tests_cp_audit_smoke.py
  git commit -m "feat(mutu): menu dan uji render audit CP"
  ```

---

## Self-review

- **Cakupan spec:** G1 (Task 2-3), G2 (Task 2-3), G3 (Task 1, 5), G4 (Task 1), G5 (Task 1, 5, 6), G6 (Task 1, 5), G7 (tarif per sampel, Task 2, 5), G8 (`besar_sampel`, Task 1, 4), G9 (Task 4, 5), G10 (`cp_digunakan`, Task 2, 5, 7), G11 (Task 3), G12 (Task 7), G13 (Task 1, 5, 7), G14 (Task 2, 4), G15 (`status_keluar` saja), G16 (Task 2, 7), G17 (Task 3, butir DBD ditandai dewasa).
- **Konsistensi nama:** `Butir`, `efektif`, `hitung_kepatuhan`, `hitung_pengisian`, `ringkas_kasus`, `nilai_los`, `nilai_biaya`, `besar_sampel`, `kappa_cohen`, `interpretasi_kappa` (Task 1) dipakai sama di Task 5. `butir_sampel`, `hasil_audit`, `finalkan`, `buka_kembali`, `simpan_jawaban`, `sinkron_inm08`, `rekap`, `STATUS_DIKECUALIKAN` (Task 5) dipakai sama di Task 6-7. `kerangka_sampel`, `rancang_sampel`, `tarik_acak`, `isi_awal` (Task 4) dipakai sama di Task 6. Field `tarif_acuan`, `kode_cbg`, `cp_digunakan`, `kategori_variansi*`, `penjelasan*` (Task 2) dipakai sama di Task 5-7.
- **Proporsi:** tiap task memuat tanda tangan, nama tes, dan nilai spec. Tubuh fungsi sengaja tidak ditulis.
- **Dibiarkan terbuka (spec bagian 9):** galat Slovin 5% sebagai asumsi, perlakuan rujuk, penetapan target LOS final (terutama DM tipe 2), tarif acuan, butir DBD anak, dan apakah INM-08 lokal 80% atau 85%.

## Catatan eksekusi (2026-12-04)

Semua task selesai di branch `feat/audit-cp-instrumen`. Kode ditulis Hermes (`mv/deepseek-v4-1-flash-1017`, model tanpa alat, blok SEARCH/REPLACE), lalu diterapkan, diperiksa, dan diuji di sesi ini. Hasil akhir: 269 tes hijau (suite audit CP 97 tes ditambah sidebar, indikator, keamanan, RBAC risiko), `manage.py check` dan `makemigrations --check` bersih.

Penyimpangan dari plan:
- Task 2: `los_hari` pada model mengembalikan `None` untuk tanggal keluar lebih awal dari tanggal masuk, supaya tampilan tidak crash. Penolakan tetap terjadi saat finalisasi.
- Task 5: finalisasi juga menolak LOS dan biaya yang melebihi acuan tanpa kategori variansi. Berkas tes dipecah dua (`tests_cp_audit_final.py`, `tests_cp_audit_inm08.py`) dengan pabrik bersama di `tests_cp_audit_helpers.py`.
- Task 6: tanpa `cp_audit_forms.py` (view membaca `request.POST`), dengan tambahan `cp_audit_tarik.html`. Lembar draf menyembunyikan angka kepatuhan sampai semua butir dijawab. Judul kolom rekap diringkas K1 sampai K6 dengan legenda.
- Semua tombol memakai tinggi minimum 44px.

Cacat dari keluaran Hermes yang ditemukan lewat review dan diperbaiki sebelum commit: perhitungan LOS `+1` (Task 2), pembulatan biaya yang menelan selisih Rp1 (Task 1), `persen_pengisian` dan `butir.kategori_variansi` yang tidak ada (Task 5), nama model, field `AuditLog`, signature `query_int`, dan format data `simpan_jawaban` (Task 6), `kode=` pada `IndikatorMutu`, nama model sampel, iterasi kunci dict, dan `?tahun=` tidak valid (Task 7).

Verifikasi peramban lokal (data uji, basis data lokal dikembalikan ke semula): sampel stroke LOS 9 hari, satu butir Tidak, satu N/A, biaya +20%; kepatuhan layanan 17 dari 19 (89,47%), kesesuaian pengisian 100%, sinkron menulis INM-08 3/2026 17 dari 19. Enam halaman diperiksa di lebar 390px tanpa guliran horizontal.

