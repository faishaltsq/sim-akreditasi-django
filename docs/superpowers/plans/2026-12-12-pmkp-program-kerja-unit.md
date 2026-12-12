# Modul PMKP Perencanaan Program Kerja Unit (Proker v5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Membangun modul Program Kerja berjenjang (PRG-RS, PRG-BID, PRG-INST, RK-UNIT) dengan alur 10 tahap, monev, generator dokumen 11 Bab, survei kepuasan, dan bantuan AI di aplikasi `akreditasi`.

**Architecture:** Berkas berawalan `proker_` di aplikasi `akreditasi`: model di `proker_models.py`, aturan akses di `proker_akses.py`, logika di paket `proker_services/`, tampilan di `proker_views.py` dan `proker_urls.py`, template di `templates/akreditasi/proker/`. Semua tenggat, lampu, dan pemicu dihitung saat dibaca (tanpa pekerja latar); GET tidak pernah membuat baris. Sebelas fase (0-10), tiap fase dapat di-merge sendiri: tes hijau, migrasi dapat dibalik, modul lain tidak rusak.

**Tech Stack:** Django 6.1.2, PostgreSQL (Supabase), reportlab 5.0.1 (PDF), openpyxl 3.1.5 (xlsx), `python-docx` (baru, satu-satunya dependensi baru), Chart.js (CDN, pola `_dashboard_charts_js.html`), `qrcode[pil]` (sudah ada, untuk QR survei).

**Spec:** `docs/superpowers/specs/2026-12-12-pmkp-program-kerja-unit-design.md` (keputusan P1-P30 dan ruling R1-R15 pada bagian 8a mengikat). Analisis gap: `docs/analisis/2026-12-12-gap-pmkp-proker-v5.md`. Teks sumber persis: `docs/sumber/2026-12-12-kutipan-proker-v5.md` (disebut "berkas kutipan"; nomor baris merujuk berkas itu).

## Global Constraints

- Django 6.1, PostgreSQL Supabase, Vercel tanpa pekerja latar: semua tenggat, pemicu, dan lampu dihitung saat dibaca; GET tidak boleh membuat baris, pembuatan baris selalu lewat POST.
- Berkas disimpan dengan `upload_to_supabase_storage`, diperiksa dengan `validate_uploaded_file` dan `sanitize_filename`; nama berkas menjadi nama dokumen (pola `akreditasi/pusat_berkas.py`).
- Setiap tabel baru wajib migrasi RLS (pola `0065_rls_cp_audit.py`); setiap view memakai `login_required` dan pemeriksaan lingkup unit; di luar lingkup = 403, bukan 404.
- Dependensi baru hanya `python-docx`, dipin ke versi stabil terbaru saat eksekusi (cek `pip index versions python-docx`).
- Data produksi adalah data dummy; merge menjalankan migrasi produksi saat cold start, jadi setiap migrasi wajib aman dan bisa dibalik (`migrate akreditasi <nomor_sebelumnya>` harus lulus).
- Teks antarmuka Bahasa Indonesia baku (PUEBI), istilah STARKES. Tanpa emoji.
- Palet modul hanya dalam `.modul-pmkp`: navy `#1E3A5F` (teks putih 11,5:1), kuning `#FACC15` (teks navy 7,5:1), kuning muda `#FEF9C3` (panel warisan); teks kuning di atas putih dilarang. Tema global (DESIGN.md) tidak berubah.
- Lampu (P8): Hijau >= 100%, Kuning 85 sampai < 100%, Merah < 85%. Ambang Pusat Kontrol 90/70 tidak disentuh.
- Skor USG = U+S+G, masing-masing 1-5 (3-15). Sampel validasi `min(populasi, max(ceil(10% x populasi), 30))`, lulus bila akurasi >= 90. Tenggat realisasi: tanggal 5 bulan M+1. Lapor insiden <= 48 jam. Investigasi: BIRU 7 hari, HIJAU 14, KUNING 45, MERAH 45.
- Kategori kinerja: 0-50 Buruk, 51-85 Baik, 86-100 Sangat Baik. Bobot kinerja 40/30/15/15.
- Fitur AI mati bawaan; aktif hanya bila `ai_enabled` dan `ai_enable_proker` menyala dan kunci DeepSeek tersedia.
- Penomoran: `{PREFIX}-{KODE_UNIT}-{TAHUN}-{NN}`, PRG-RS memakai `PRG-RS-{TAHUN}-{NN}`; revisi menambah akhiran `/Rev.N`. Berita acara validasi `BAV-{KODE_UNIT}-{TAHUN}-{NNN}`.
- Perintah tes (Windows, dari akar worktree): `PYTHONUTF8=1 python manage.py test akreditasi.<modul> -v 2`. Regresi akhir tiap fase, berurutan: `akreditasi`, `accounts`, `pasien`, `klinis`, `sdm`. Aplikasi `sdm` memiliki 14 kegagalan bawaan lingkungan (lihat memori "Regresi di worktree"); jumlahnya tidak boleh bertambah.
- Semua nomor migrasi dalam plan ini (`0068` untuk TB-1, `0069`-`0086` untuk fase 0-9) bersifat sementara. Saat eksekusi pelaksana menomori ulang ke nomor bebas berikutnya di master, memperbarui `dependencies` tiap migrasi, dan menyesuaikan nomor pada perintah uji balik `migrate akreditasi <nomor>`. Plan Bedah juga menambah migrasi `akreditasi`; siapa pun yang merge lebih dahulu menentukan nomor.
- Field profil `IndikatorMutu` (13 field dan `definisi_diubah_at`) dimiliki Task bersama TB-1 di bawah. Plan Bedah Fase 1 juga mengonsumsi TB-1 dan tidak boleh menulis migrasi field itu (spec Bedah bagian 6a S1); bila TB-1 belum ada di master saat Fase 1 Bedah dimulai, pelaksana mengerjakan TB-1 persis seperti tertulis di sini, sebagai commit terpisah dan lebih dulu.
- Teks sumber dokumen v5 (Sumber Data 1-11, BSC, 11 Bab, kamus indikator, butir survei, urutan tahap) tidak boleh dikarang: salin persis dari berkas kutipan pada nomor baris yang disebut tiap task.
- Setiap commit berpesan Bahasa Indonesia dan diakhiri `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Jangan push, jangan sentuh `.env` atau database nyata.

## Review Focus

Lima kelas masukan dari bagian 9 spec. Tiap butir ditempel sebagai tes pada task pemiliknya (tanda "[RF-n]" di bawah).

1. **[RF-1] Lingkup dan IDOR.** Pengguna unit A mengganti id di URL atau POST untuk membaca atau mengubah program, bukti, masalah, RTL, atau survei unit B: harus 403 dan tidak ada perubahan data. Pemilik: T0.3 (fungsi akses), T1.4 (program), T2.1 (bukti), T6.4 (pelaksanaan dan RTL), T6.6 (bukti ke EP), T9.3 (survei).
2. **[RF-2] Pembagi nol dan data kosong.** BOR/AvLOS/TOI/BTO dengan D = 0 atau TT = 0 tampil "Tidak tersedia" (bukan 0); p-chart dengan D = 0 tidak menimbulkan error; lampu dengan target 0 mengikuti P8. Pemilik: T2.2, T6.2, T7.1, T7.3.
3. **[RF-3] Persetujuan salah jenjang, pengajuan ganda, penomoran bersamaan.** Kepala L3 tidak dapat menetapkan PRG-INST; dua POST AJUKAN berurutan menghasilkan satu transisi dan satu `PersetujuanProker`; dua pembuatan program serentak tidak menghasilkan nomor kembar. Pemilik: T1.2, T1.3.
4. **[RF-4] Formulir survei publik.** Spam (batas 5 kiriman per IP-hash per unit per jam), token tidak aktif atau salah (404 tanpa membocorkan unit), honeypot terisi, isian berisi `<script>` tersimpan sebagai teks dan ditampilkan ter-escape. Pemilik: T9.3.
5. **[RF-5] GET dengan efek samping.** Membuka layar monev, kandidat masalah, data unit, atau dasbor tidak boleh membuat RTL, masalah, atau baris data otomatis. Pemilik: T2.3, T2.5, T6.4; sapuan semua URL GET modul di T10.1.

---

## Hasil pembacaan kode (dasar penamaan)

- Migrasi terakhir `akreditasi` di master: `0067_hapus_cp_audit`. Migrasi TB-1 memakai `0068`, migrasi fase 0 dan seterusnya mulai dari `0069` (semua nomor sementara, lihat Global Constraints). Pola RLS: `0065_rls_cp_audit.py` (`RunPython` yang menjalankan `ENABLE ROW LEVEL SECURITY` dan `REVOKE` hanya bila `vendor == 'postgresql'`, `noop` sebagai balikan). Tiap migrasi RLS proker meniru pola itu dengan daftar nama model sendiri.
- `UnitKerja` (`akreditasi/models.py:141`): `parent`, `level` (otomatis), `code` unik, `is_active`. `EvidenceFile` (`models.py:417`) berkas Pusat Berkas punya `requirement=None` dan `kelompok` terisi. `AuditLog` (`models.py:563`): `user`, `aksi` (mis. `CREATE`, `UPLOAD`), `model_name`, `object_repr`, `detail`.
- `RisikoUnit` memiliki properti `skor_inherent = dampak * probabilitas` dan `risk_level` (`risiko_models.py:445`) memakai `SystemConfig.risk_threshold_*` (20/15/10/5); tidak ada fungsi bebas, jadi T2.4 mengangkat logikanya menjadi fungsi bebas `tingkat_risiko(skor)` di `risiko_models.py` (R4).
- `IndikatorMutu` (`risiko_models.py:592`): field yang sudah ada: `nama_indikator, kode_indikator, unit, jenis, dimensi_mutu, numerator, denominator, target_nilai, satuan, tipe_pengukuran, faktor_pengali, pj, rencana_aksi`; `arah_target` MIN = capaian harus >= target, MAX = capaian <= target (sejalan dengan rumus P8); `jenis_standar` memetakan INM/IMRS/IMU; `agregat_capaian(tahun)` mengembalikan dict `num, den, bulan_terisi, capaian`. `CatatanIndikator` unik `(indikator, bulan, tahun)`.
- `SystemConfig` (`system_models.py`): `ai_enable_poli` adalah pola flag opt-in; daftar `bool_fields` di `accounts/views.py:654`; kotak centang di `templates/accounts/admin_control_center.html` (~baris 536).
- `ai_service.py`: `sanitize_hospital_prompt`, `_call_deepseek(prompt, system_prompt, ...)` (mengembalikan `{'success','data','error'}`), `_log_ai_call(user, modul, ringkasan, sukses)`; gerbang per modul dibaca dari `SystemConfig`.
- `akses_indikator.unit_scope_ids` berisi turunan 2 level dan leluhur 2 level: tidak cocok untuk lingkup proker (turunan penuh, tanpa leluhur), jadi T0.2 menambah `turunan_ids`.
- `akreditasi/urls.py`: `app_name='akreditasi'`, di-include di akar (`config/urls.py`), jadi URL modul adalah `/proker/...` (bukan `/akreditasi/proker/`). Pola sub-include: `path('control/igd/', include('akreditasi.igd_control_urls'))`.
- Topbar desktop dan menu Pusat Berkas ada di `templates/base.html` (blok `<header class="top-bar">`, dropdown `pusat-berkas-menu`); sidebar di `templates/includes/sidebar.html` (grup "Mutu dan kinerja").
- Pencerminan bukti ke EP (R8): `akreditasi/views.py:1024` `link_existing_doc` (menyalin `EvidenceFile` dengan `file`/`file_url` yang sama), `akreditasi/pusat_berkas.py:154` `tautkan_ke_requirement(induk, requirement, user)`, guard `views._can_modify_ep(user, standard_item)`; `EvidenceReq(standard_item FK related_name='evidence_reqs', category_type, title, is_mandatory)`; `EvidenceFile.requirement`, `.file`, `.file_url`, `.file_name`, `.file_size` (teks), `.status`, `.get_download_url`. Daftar bukti EP dirender di `templates/akreditasi/ep_detail.html`.
- Urutan stepper (R15) mengikuti tabel "Ringkasan Alur" berkas kutipan baris 60-73. Pemetaan tahap ke task: Tahap 1 Pengumpulan Data (T2.3, T2.6); Tahap 2 Validasi Data dan Grading Insiden (T4.2-T4.4); Tahap 3 Agregasi, Analisis Statistik, Benchmarking, Efisiensi (T7.1, T7.2, T7.4); Tahap 4 Profil Unit, Latar Belakang, Tujuan (isian bab T1.4, bantuan AI T9.4); Tahap 5 Prioritas Masalah USG dan Risiko, RCA, FMEA, Risk Register (T2.4-T2.6); Tahap 6 Penetapan IMUT dan 20 Elemen Profil (T3.1-T3.3); Tahap 7 Mitigasi Risiko, BSC, Program Kerja, Kegiatan, RAB (T5.1-T5.3); Tahap 8 Pelaksanaan (T6.3, T6.4); Tahap 9 Evaluasi dan Monitoring (T6.2, T6.4); Tahap 10 Penilaian Kinerja (T7.3, T7.4).
- Pola tes: berkas datar `akreditasi/tests_*.py`; helper `akreditasi/tests_utils.py` (`make_user(username, role, unit=None)`, `make_unit(code, name, level=, parent=)`, `login(client, user)`, `make_pasien`, `make_kunjungan`, `reset_rate_limit`).
- Pasien: `Ruangan.unit_kerja` (related_name `ruangan`), `Bed.status` (`TIDAK_AKTIF` dikecualikan), `KunjunganPasien.unit_kerja` (related_name `kunjungan_pasien`, `tanggal_masuk`, `tanggal_keluar`), `DischargeRecord.kunjungan` (OneToOne, `tanggal_discharge`), `DiagnosisKunjungan(kunjungan, kode, nama, active)`. `sdm.models.k3.InsidenK3Pegawai(unit_kerja, kategori, tanggal)`.
- `static/css` dan `static/js` sudah ada; PDF reportlab platypus sebagai pola di `mutu_laporan._laporan_pdf`.

## Peta berkas

| Berkas | Tanggung jawab |
|---|---|
| `akreditasi/proker_models.py` | semua model baru; diimpor dari `models.py` bagian bawah agar migrasi terdeteksi (pola `risiko_models`) |
| `akreditasi/proker_akses.py` | lingkup baca, izin sunting, catat, validasi, setujui |
| `akreditasi/proker_services/*.py` | `struktur, alur, penomoran, prioritas, validasi, insiden, evaluasi, kapasitas, statistik, kinerja, kegiatan, bukti, dokumen, render_pdf, render_docx, ekspor_xlsx, survei, ai` |
| `akreditasi/proker_views.py`, `proker_urls.py` | tampilan dan rute, prefiks `/proker/` |
| `akreditasi/templatetags/proker_tags.py` | menu topbar program, lencana lampu |
| `templates/akreditasi/proker/` | semua template modul |
| `static/css/proker.css`, `static/js/proker_*.js` | palet `.modul-pmkp`, cascading, stepper, grafik |
| `akreditasi/tests_proker_*.py` | tes per modul |
| `akreditasi/management/commands/petakan_jenjang_proker.py`, `seed_proker_master.py`, `seed_kamus_indikator_contoh.py` | perintah operasional |
| `.github/workflows/operasi-produksi.yml` | opsi baru: `seed-proker-master`, `petakan-jenjang-proker-dry-run`, `petakan-jenjang-proker` (T10.2) |
| `akreditasi/risiko_models.py` | TB-1 (13 field profil, `definisi_diubah_at`), `tingkat_risiko` (R4), `profil_20_elemen` |

---

# FASE 0 - Fondasi

Migrasi: `0068_tb1_profil_indikator` (TB-1), `0069_proker_fondasi`, `0070_rls_proker_fondasi`.

### Task bersama TB-1: Field profil IndikatorMutu

Task mandiri, tanpa ketergantungan pada model proker mana pun. Dikerjakan paling awal; T3.1 dan T4.1 hanya mengonsumsinya. Plan Bedah Fase 1 juga mengonsumsi TB-1 dan tidak menulis migrasi field ini (spec Bedah 6a S1). Bila TB-1 sudah ada di master, lewati task ini.

**Files:**
- Modify: `akreditasi/risiko_models.py` (kelas `IndikatorMutu`: 14 field dan `save()`)
- Create: `akreditasi/migrations/0068_tb1_profil_indikator.py`, `akreditasi/tests_indikator_profil_tb1.py`

**Interfaces:**
- Produces (pada `IndikatorMutu`):
  - 13 `TextField(blank=True, default='')` dengan nama persis: `dasar_pemikiran, tujuan, definisi_operasional, kriteria_inklusi, kriteria_eksklusi, metode_pengumpulan, sumber_data, instrumen, populasi_sampel, periode_pengumpulan, periode_analisis, penyajian_data, rujukan_regulasi`.
  - `definisi_diubah_at = DateTimeField(null=True, blank=True)`.
  - `IndikatorMutu.save()` mengisi `definisi_diubah_at = timezone.now()` hanya bila baris sudah ada (`pk` terisi) dan salah satu dari `nama_indikator, definisi_operasional, numerator, denominator, tipe_pengukuran, faktor_pengali` berbeda dari nilai di DB (satu query `values(...)` per `save()`). Tidak diisi saat insert dan tidak diisi saat hanya `target_nilai` (atau field lain di luar enam itu) berubah. Bila `save(update_fields=...)` dipakai (mis. `sync_ep_indikator` memanggil `save(update_fields=['ep_terkait', 'ep_sumber', 'ep_skor'])`): hanya field definisi yang ada di `update_fields` yang dibandingkan; tanpa irisan, query dilewati; bila ada yang berubah, `'definisi_diubah_at'` ditambahkan ke `update_fields` agar ikut tersimpan.
- Konsumen: T3.1 (`profil_20_elemen`), T4.3 (`pemicu_validasi` memakai `definisi_diubah_at`), plan Bedah Fase 1.

- [ ] **Step 1: Tulis tes gagal** di `tests_indikator_profil_tb1.py`
  - `test_field_profil_ada_dan_bawaan_kosong`: indikator baru memiliki 13 atribut di atas bernilai `''` dan `definisi_diubah_at is None`.
  - `test_insert_tidak_mengisi_definisi_diubah_at`.
  - `test_definisi_diubah_at_terisi_saat_numerator_berubah`: ubah `numerator` lalu `save()` -> `definisi_diubah_at` terisi; ulangi untuk `nama_indikator`, `definisi_operasional`, `denominator`, `tipe_pengukuran`, `faktor_pengali` (subTest per field).
  - `test_target_berubah_tidak_mengisi_definisi_diubah_at`: ubah `target_nilai` saja -> tetap `None`; `save()` tanpa perubahan juga tetap `None`.
  - `test_update_fields_definisi_ikut_menyimpan_definisi_diubah_at`: ubah `numerator`, `save(update_fields=['numerator'])`, `refresh_from_db()` -> `definisi_diubah_at` terisi di DB.
  - `test_update_fields_tanpa_field_definisi_tidak_query_dan_tidak_mengisi`: `save(update_fields=['ep_skor'])` -> `assertNumQueries(1)` (hanya UPDATE) dan `definisi_diubah_at` tetap `None`.
  - `test_migrasi_dapat_dibalik`: `call_command('migrate', 'akreditasi', '0067')` lalu `call_command('migrate', 'akreditasi')` tanpa galat (`TransactionTestCase`; dilewati bila backend uji tidak mendukung).
- [ ] **Step 2: Jalankan, pastikan gagal:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_indikator_profil_tb1 -v 2` -> FAIL (atribut tidak ada).
- [ ] **Step 3: Implementasi** field dan `save()`; `python manage.py makemigrations akreditasi -n tb1_profil_indikator` (harus berisi tepat 14 `AddField` pada `indikatormutu`; tanpa operasi lain; tidak perlu migrasi RLS karena tabel sudah ada).
- [ ] **Step 4: Tes hijau** plus regresi cepat `akreditasi.tests_indikator_form akreditasi.tests_evaluasi_indikator akreditasi.tests_indikator_sifat`.
- [ ] **Step 5: Commit** `feat(indikator): 13 field profil dan definisi_diubah_at (TB-1)` + footer. Commit terpisah dari task lain.

### Task 0.1: Field jenjang, PenugasanPMKP, flag AI, label KPC

**Files:**
- Create: `akreditasi/proker_models.py`, `akreditasi/migrations/0069_proker_fondasi.py`, `akreditasi/migrations/0070_rls_proker_fondasi.py`, `akreditasi/tests_proker_fondasi.py`
- Modify: `akreditasi/models.py` (field `UnitKerja` + impor `proker_models` di baris paling bawah), `akreditasi/system_models.py` (`ai_enable_proker`), `akreditasi/risiko_models.py:535` dan `akreditasi/mutu_laporan.py:945` (label KPC)

**Interfaces:**
- Produces: `UnitKerja.jenjang_proker` (PositiveSmallIntegerField null/blank, validator 1-4), `UnitKerja.induk_proker` (FK self, null, SET_NULL, `related_name='anak_proker'`), `UnitKerja.jenjang_proker_manual` (bool False); `SystemConfig.ai_enable_proker` (bool False); `PenugasanPMKP(user FK User, unit FK UnitKerja, peran, aktif=True, mulai=Date default hari ini, selesai=Date null)` dengan `PERAN_CHOICES = PJ_PMKP_UNIT, PENGUMPUL_DATA, VALIDATOR_DATA`, `UniqueConstraint(user, unit, peran)`.

- [ ] **Step 1: Tulis tes gagal** di `tests_proker_fondasi.py`
  - `test_field_jenjang_default_kosong`: unit baru punya `jenjang_proker is None`, `induk_proker is None`, `jenjang_proker_manual is False`.
  - `test_penugasan_unik`: dua `PenugasanPMKP(user, unit, 'PJ_PMKP_UNIT')` sama -> `IntegrityError`; peran berbeda boleh.
  - `test_label_kpc`: `dict(InsidenKeselamatan.JENIS_CHOICES)['KPC'] == 'KPC: Kondisi Potensial Cedera'`; kode `'KPC'` tetap valid.
  - `test_ai_enable_proker_bawaan_mati`: `SystemConfig.get_solo().ai_enable_proker is False`.
- [ ] **Step 2: Jalankan, pastikan gagal:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_fondasi -v 2` -> FAIL (atribut tidak ada).
- [ ] **Step 3: Implementasi.** Tambah field dan model; ganti label KPC di dua tempat (hanya label, kode tidak berubah); `python manage.py makemigrations akreditasi -n proker_fondasi` (harus berisi tepat: 3 AddField UnitKerja, 1 AddField SystemConfig, AlterField jenis_insiden, CreateModel PenugasanPMKP; tidak ada operasi lain). Tulis `0070_rls_proker_fondasi.py` meniru `0065` dengan `TABEL_TERLINDUNGI = ('PenugasanPMKP',)`.
- [ ] **Step 4: Tes hijau + migrasi dapat dibalik:** jalankan tes di atas; lalu `python manage.py migrate akreditasi 0068` dan `python manage.py migrate akreditasi` pada DB uji (SQLite/Postgres lokal) tanpa galat.
- [ ] **Step 5: Commit**
```bash
git add akreditasi/proker_models.py akreditasi/models.py akreditasi/system_models.py akreditasi/risiko_models.py akreditasi/mutu_laporan.py akreditasi/migrations/0069_proker_fondasi.py akreditasi/migrations/0070_rls_proker_fondasi.py akreditasi/tests_proker_fondasi.py
git commit -m "feat(proker): field jenjang perencanaan, PenugasanPMKP, flag AI, label KPC" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 0.2: Layanan struktur dan perintah `petakan_jenjang_proker`

**Files:**
- Create: `akreditasi/proker_services/__init__.py`, `akreditasi/proker_services/struktur.py`, `akreditasi/management/commands/petakan_jenjang_proker.py`, `akreditasi/tests_proker_struktur.py`

**Interfaces:**
- Consumes: field T0.1.
- Produces (di `struktur.py`):
  - `JENJANG_NAMA = {1: 'RS', 2: 'Bidang', 3: 'Instalasi', 4: 'Unit/Bangsal'}`
  - `usulan_pemetaan() -> list[dict]` item `{'unit': UnitKerja, 'jenjang': int, 'induk': UnitKerja|None, 'alasan': str}`; tidak menulis ke DB.
  - `terapkan_pemetaan(usulan, *, dry_run=False) -> dict` kunci `diubah, dilewati_manual, tidak_dipetakan` (daftar kode); melewati unit dengan `jenjang_proker_manual=True`; idempoten.
  - `turunan_ids(unit) -> set[int]` semua turunan lewat `induk_proker` (tanpa batas kedalaman, termasuk `unit.pk`).
  - `jalur_unit(unit) -> list[UnitKerja]` urut L1..unit lewat `induk_proker`.
  - `ubah_struktur(unit, jenjang, induk) -> None` menyetel `jenjang_proker_manual=True`; `ValidationError` bila induk berjenjang >= jenjang unit, bila induk adalah turunan unit (siklus), atau bila jenjang di luar 1-4.

- [ ] **Step 1: Tes gagal** (`tests_proker_struktur.py`; fixture unit memakai kode produksi `DIRUT`, `KMKP`, `BID-YANMED`, `BID-KEP`, `IRIN`, `BANGSAL-INTERNA`, `BAG-FASILITAS`, `SUB-IPSRS`, `FARM`, satu unit `ORPHAN-X` dengan induk organisasi tanpa jenjang)
  - `test_aturan_p1`: setelah `terapkan_pemetaan(usulan_pemetaan())`: DIRUT jenjang 1; `KMKP`, `BID-YANMED`, `BID-KEP`, `BAG-FASILITAS` jenjang 2 berinduk DIRUT; `IRIN` jenjang 3 berinduk `BID-YANMED`; `SUB-IPSRS` jenjang 3 berinduk `BAG-FASILITAS`; `BANGSAL-INTERNA` jenjang 4 berinduk `IRIN`; `FARM` jenjang 3 berinduk `BID-PENJMED` (dibuat pada fixture).
  - `test_idempoten`: pemanggilan kedua mengembalikan `diubah == 0`.
  - `test_manual_tidak_ditimpa`: unit `jenjang_proker_manual=True` dengan jenjang 4 tetap, masuk `dilewati_manual`.
  - `test_dry_run_tidak_menulis`: `dry_run=True` -> seluruh `jenjang_proker` tetap `None`.
  - `test_tidak_dipetakan_dilaporkan`: `ORPHAN-X` ada di `tidak_dipetakan`.
  - `test_turunan_ids_penuh` (IRIN -> BANGSAL-INTERNA dan sub-turunannya) dan `test_ubah_struktur_tolak_siklus`.
  - `test_perintah_dry_run`: `call_command('petakan_jenjang_proker', '--dry-run')` mencetak ringkasan dan tidak menulis.
- [ ] **Step 2: Jalankan, pastikan gagal** (`ModuleNotFoundError`).
- [ ] **Step 3: Implementasi.** Aturan berurutan dan stabil: (a) L1 = kode `DIRUT`; (b) L2 = kode `BID-YANMED, BID-KEP, BID-PENJMED, TU-SEK, KMKP` atau awalan `BAG-`, induk DIRUT; (c) L3 = tabel eksplisit kode -> kode induk: `IRIN, IRJ, IGD, INTENSIF, IBS` -> `BID-YANMED`; `FARM, LAB-BDRS, RAD-IMAGING, GIZI-DIETETIK, REKAM-MEDIS, HD` -> `BID-PENJMED`; `PENDUKUNG-TEKNIS, SUB-IPSRS` -> `BAG-FASILITAS`; `MUTU-PEL, KP-RISIKO, PPI-TIM` -> `KMKP`; plus awalan `SUB-` berinduk `parent` organisasi bila `parent` sudah L2; (d) L4 = unit `is_active` yang `parent`-nya sudah L3, induk = `parent`; (e) sisanya `tidak_dipetakan`. Tabel eksplisit hanya memetakan bila kode induk ada di DB; bila tidak, unit itu masuk `tidak_dipetakan`. Perintah menerima `--dry-run` dan mencetak jumlah per jenjang serta daftar tidak terpetakan.
- [ ] **Step 4: Tes hijau:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_struktur -v 2` -> PASS.
- [ ] **Step 5: Commit** `feat(proker): layanan struktur dan perintah petakan_jenjang_proker` + footer.

### Task 0.3: Aturan akses `proker_akses`

**Files:**
- Create: `akreditasi/proker_akses.py`, `akreditasi/tests_proker_akses.py`

**Interfaces:**
- Consumes: `struktur.turunan_ids`, `PenugasanPMKP`.
- Produces:
  - `unit_lingkup_baca(user) -> set[int] | None` (`None` = semua unit). Semua: superuser, `SUPER_ADMIN`, `ADMIN_RS`, `ASESOR`, dan pengguna yang unit profilnya berjenjang 1. Lainnya: unit profil + `turunan_ids`; tanpa profil atau tanpa unit: `set()`.
  - `bisa_baca(user, unit) -> bool`
  - `bisa_sunting(user, unit, status) -> bool`: benar hanya bila `status in ('DRAF','DIKEMBALIKAN')` dan pengguna `KEPALA_UNIT` dengan `unit_kerja_id == unit.pk` atau pemegang `PenugasanPMKP` aktif `PJ_PMKP_UNIT` pada unit itu; untuk unit berjenjang 1 `ADMIN_RS` juga boleh (penyusun PRG-RS). `SUPER_ADMIN` dan `ASESOR` tidak.
  - `bisa_catat(user, unit) -> bool`: penyunting (tanpa syarat status) atau `PENGUMPUL_DATA` aktif pada unit.
  - `bisa_validasi(user, unit) -> bool`: `VALIDATOR_DATA` aktif pada unit atau leluhur `induk_proker`.
  - `kepala_di(user, unit) -> bool`: `KEPALA_UNIT` dengan `unit_kerja_id == unit.pk`.
  - `bisa_setujui(user, unit) -> bool`: `kepala_di(user, unit.induk_proker)`; untuk unit berjenjang 1, `kepala_di(user, unit)`. `SUPER_ADMIN` selalu `False`.
  - `wajib(kondisi: bool)` memunculkan `PermissionDenied` bila salah.
  - Penugasan dianggap aktif bila `aktif=True` dan `selesai` kosong atau >= hari ini.

- [ ] **Step 1: Tes gagal** (`tests_proker_akses.py`, pohon DIRUT > BID-YANMED > IRIN > BANGSAL-A dan BANGSAL-B, plus IRJ lain)
  - `test_lingkup_kepala_bangsal_hanya_unit_sendiri_dan_turunan`; `test_lingkup_l1_dan_admin_semua` (`None`); `test_asesor_baca_semua_tapi_tidak_sunting`.
  - `test_sunting_hanya_status_draf_atau_dikembalikan` (status `DIAJUKAN` -> False) dan `test_pj_pmkp_aktif_boleh_sunting_selesai_tidak`.
  - `test_super_admin_tidak_bisa_setujui` dan `test_kepala_l3_bukan_penyetuju_prg_inst_nya_sendiri` (penyetuju unit IRIN = kepala BID-YANMED, bukan kepala IRIN) [RF-3].
  - `test_validator_bukan_pengumpul_scope_leluhur`: validator yang ditugaskan di BID-YANMED lolos untuk BANGSAL-A.
  - [RF-1] `test_pengguna_bangsal_a_tidak_baca_bangsal_b`: `bisa_baca(user_a, bangsal_b) is False`; `wajib(False)` -> `PermissionDenied`.
- [ ] **Step 2: Jalankan, pastikan gagal** (modul tidak ada).
- [ ] **Step 3: Implementasi** fungsi di atas; satu query ke profil per panggilan (`select_related('unit_kerja')`).
- [ ] **Step 4: Tes hijau:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_akses -v 2`.
- [ ] **Step 5: Commit** `feat(proker): aturan akses lingkup dan peran` + footer.

### Task 0.4: Layar Struktur Perencanaan dan endpoint cascading

**Files:**
- Create: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/proker/struktur.html`, `templates/akreditasi/proker/_cascading.html`, `static/js/proker_cascading.js`, `akreditasi/tests_proker_views_struktur.py`
- Modify: `akreditasi/urls.py` (tambah `path('proker/', include('akreditasi.proker_urls'))`)

**Interfaces:**
- Produces URL name (namespace `akreditasi`): `proker_struktur` (GET, `/proker/struktur/`), `proker_struktur_ubah` (POST, `/proker/struktur/ubah/`, field `unit`, `jenjang`, `induk`), `proker_struktur_anak` (GET JSON, `/proker/struktur/anak/?induk=<id>&jenjang=<n>`).
- Produces JSON: `{"unit": [{"id": int, "kode": str, "nama": str}]}` hanya untuk unit dalam lingkup baca pengguna; parameter tidak valid -> 400 `{"error": ...}`.
- Produces template partial `_cascading.html` (parameter konteks `jalur_awal` = daftar unit L1..L4 bawaan dari unit profil): empat `<select id="proker-l1..l4">`, `data-url` ke endpoint; tanpa JS tampil satu `<select>` ber-`<optgroup>` per jenjang (elemen `<noscript>`).

- [ ] **Step 1: Tes gagal** (`tests_proker_views_struktur.py`)
  - `test_struktur_hanya_admin_ubah`: `ADMIN_RS` POST ubah -> 302 dan `jenjang_proker_manual` True; `KEPALA_UNIT` POST -> 403.
  - `test_ubah_siklus_ditolak`: pesan galat dan tidak ada perubahan.
  - `test_anak_json_mengikuti_lingkup`: kepala `BANGSAL-A` meminta `?induk=<IRIN>&jenjang=4` -> hanya `BANGSAL-A` (tidak `BANGSAL-B`) [RF-1]; `?jenjang=abc` -> 400.
  - `test_anak_json_butuh_login` (302 ke login) dan `test_struktur_get_tidak_menulis` [RF-5].
  - `test_cascading_partial_bawaan_jalur_pengguna`: respons memuat 4 `<select` dan opsi terpilih sama dengan jalur unit profil.
- [ ] **Step 2: Jalankan, pastikan gagal** (rute tidak ada).
- [ ] **Step 3: Implementasi.** Views dengan `@login_required`; ubah memakai `@require_POST` dan `proker_akses` (peran `ADMIN_RS`/`SUPER_ADMIN`); `ubah_struktur` + `AuditLog(aksi='UPDATE', model_name='UnitKerja', ...)`. JS `proker_cascading.js`: pada `change` select Ln, `fetch` endpoint untuk jenjang n+1, kosongkan Ln+2..L4; tanpa pustaka.
- [ ] **Step 4: Tes hijau:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_struktur -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layar Struktur Perencanaan dan cascading dropdown` + footer.

### Task 0.5: Palet modul, menu topbar, flag AI di Control Center

**Files:**
- Create: `static/css/proker.css`, `akreditasi/templatetags/proker_tags.py`, `templates/akreditasi/proker/_menu_topbar.html`, `templates/akreditasi/proker/base_proker.html`, `akreditasi/tests_proker_menu.py`
- Modify: `templates/base.html` (dropdown "Program Kerja" dan "Dokumen" setelah blok `pusat-berkas-menu`, dengan syarat sama `request.user.is_superuser or request.user.profile`), `accounts/views.py:654` (tambah `'ai_enable_proker'` ke `bool_fields`), `templates/accounts/admin_control_center.html` (kotak centang `ai_enable_proker`, meniru `mPoli`)

**Interfaces:**
- Produces: tag inklusi `{% proker_menu_topbar request %}` -> konteks `{'kelompok': [{'jenis': str, 'program': list}], 'tahun_ini': int, 'tahun_depan': int}`; pada Fase 0 `kelompok` kosong dan menu hanya berisi tautan "Struktur Perencanaan" (untuk peran admin) dan "Program Kerja (belum ada)"; diisi program di T1.4. `base_proker.html` memperluas `base.html` dan membungkus konten dalam `<div class="modul-pmkp">`.
- Produces CSS: `.modul-pmkp { --pmkp-navy:#1E3A5F; --pmkp-kuning:#FACC15; --pmkp-kuning-muda:#FEF9C3; }`, kelas `.pmkp-bar`, `.pmkp-btn-primer`, `.pmkp-langkah-aktif`, `.pmkp-panel-warisan`, `.pmkp-lampu-{hijau,kuning,merah}`.

- [ ] **Step 1: Tes gagal** (`tests_proker_menu.py`)
  - `test_menu_topbar_muncul_untuk_staf_berprofil` (halaman `akreditasi:dashboard` memuat "Program Kerja"); `test_menu_tidak_muncul_tanpa_profil`.
  - `test_flag_ai_proker_tersimpan`: `ADMIN`/`SUPER_ADMIN` POST ke `update_system_config` dengan `ai_enable_proker=true` -> `SystemConfig.get_solo().ai_enable_proker is True`; tanpa kunci -> False.
  - `test_css_tidak_memuat_teks_kuning_di_putih`: baca `static/css/proker.css`; setiap aturan yang memuat `color: var(--pmkp-kuning)` juga memuat `background` navy (cek via regex sederhana pada blok aturan).
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi** sesuai Interfaces. Kontras: teks putih di navy dan teks navy di kuning saja.
- [ ] **Step 4: Tes hijau:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_menu -v 2`.
- [ ] **Step 5: Verifikasi peramban** (Playwright, `python manage.py runserver` dengan data demo): masuk sebagai admin, buka `/proker/struktur/` dan dashboard; pastikan dropdown topbar terbuka, tiga select cascading berantai terisi tanpa galat konsol, tampilan 1280 px dan 768 px tanpa tumpang tindih.
- [ ] **Step 6: Commit** `feat(proker): palet modul, menu topbar, dan flag AI proker` + footer.

**Penutup Fase 0:** jalankan `PYTHONUTF8=1 python manage.py test akreditasi.tests_indikator_profil_tb1 akreditasi.tests_proker_fondasi akreditasi.tests_proker_struktur akreditasi.tests_proker_akses akreditasi.tests_proker_views_struktur akreditasi.tests_proker_menu`, lalu regresi penuh berurutan: `akreditasi`, `accounts`, `pasien`, `klinis`, `sdm`. Verifikasi `python manage.py makemigrations --check --dry-run` bersih.

---

# FASE 1 - Inti Program Kerja

Migrasi: `0071_proker_program`, `0072_rls_proker_program`.

### Task 1.1: Model ProgramKerja, PersetujuanProker, NomorDokumenProker

**Files:**
- Modify: `akreditasi/proker_models.py`
- Create: `akreditasi/migrations/0071_proker_program.py`, `0072_rls_proker_program.py`, `akreditasi/tests_proker_program_models.py`

**Interfaces:**
- Produces:
  - `ProgramKerja`: `jenis` (`PRG_RS, PRG_BID, PRG_INST, RK_UNIT`), `unit` FK UnitKerja (PROTECT), `tahun` Int, `nomor` CharField unik, `revisi` Int 0, `induk` FK self null (SET_NULL, `related_name='turunan'`), `status` (`DRAF, DIAJUKAN, DIREVIEW, DISETUJUI, DITETAPKAN, DIKEMBALIKAN`, bawaan DRAF), isian bab TextField blank: `pendahuluan, latar_belakang, tujuan_umum, tujuan_khusus, cara_melaksanakan, evaluasi_pelaporan, pencatatan_pelaporan, penutup`; `sumber_isian` JSONField default dict; `mode_anggaran` (`RUTIN`, `USULAN_RAB`, bawaan RUTIN); `regulasi_acuan` M2M `EvidenceFile` blank; `dibuat_oleh` FK User null; `dibuat_at`, `diubah_at`. `UniqueConstraint(jenis, unit, tahun)`. Properti `terkunci` (`status == 'DITETAPKAN'`).
  - `PersetujuanProker(program FK CASCADE related_name='jejak', aksi, oleh FK User null, jenjang_pelaku PositiveSmallInt null, catatan Text blank, waktu auto_now_add)`; `save()` pada baris yang sudah ada dan `delete()` memunculkan `ValidationError` (hanya tambah).
  - `NomorDokumenProker(jenis, kode_unit, tahun, terakhir Int 0)` unik `(jenis, kode_unit, tahun)`.
  - `JENIS_PER_JENJANG = {1:'PRG_RS', 2:'PRG_BID', 3:'PRG_INST', 4:'RK_UNIT'}` (konstanta modul).

- [ ] **Step 1: Tes gagal**
  - `test_unik_jenis_unit_tahun` (IntegrityError ganda), `test_persetujuan_tidak_bisa_diubah_atau_dihapus` (save kedua dan delete -> ValidationError), `test_status_bawaan_draf_mode_rutin`, `test_jenis_per_jenjang_sesuai_p3`.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi** + `makemigrations -n proker_program` + migrasi RLS (`ProgramKerja, PersetujuanProker, NomorDokumenProker`).
- [ ] **Step 4: Tes hijau** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_program_models -v 2`; uji balik `migrate akreditasi 0070` lalu maju lagi.
- [ ] **Step 5: Commit** `feat(proker): model ProgramKerja, PersetujuanProker, NomorDokumenProker` + footer.

### Task 1.2: Penomoran, pembuatan program, pewarisan

**Files:**
- Create: `akreditasi/proker_services/penomoran.py`, `akreditasi/proker_services/program.py`, `akreditasi/tests_proker_penomoran.py`

**Interfaces:**
- Consumes: T1.1, `struktur.jalur_unit`.
- Produces:
  - `penomoran.nomor_berikut(jenis: str, unit: UnitKerja, tahun: int) -> str`: di dalam `transaction.atomic()` memakai `select_for_update().get_or_create` pada `NomorDokumenProker`, menaikkan `terakhir`. Format P6; `kode_unit` = `unit.code` (huruf besar).
  - `penomoran.nomor_revisi(program) -> str` mengembalikan `"{nomor_dasar}/Rev.{revisi}"` tanpa menggandakan akhiran.
  - `program.buat_program(unit, tahun, user) -> ProgramKerja`: jenis dari `unit.jenjang_proker` lewat `JENIS_PER_JENJANG`; `ValueError('Unit belum berjenjang perencanaan')` bila `jenjang_proker is None`; menolak ganda (jenis, unit, tahun) dengan `ProgramKerja` yang ada dikembalikan lewat `ValidationError`; mengisi `induk` otomatis dengan program milik `unit.induk_proker` pada tahun sama bila ada; menulis `AuditLog`.
  - `program.warisan(program) -> dict` kunci `tujuan_umum` (list `{unit, teks}` rantai L3->L2->L1), `regulasi` (list `EvidenceFile`), `ep_terkait` (set `StandardItem`, kosong sampai T3/T5), `ringkasan_uang` (dict, kosong sampai T6). Read-only.

- [ ] **Step 1: Tes gagal**
  - `test_format_nomor`: RK-UNIT BANGSAL-INTERNA 2027 -> `RK-UNIT-BANGSAL-INTERNA-2027-01`; PRG-RS -> `PRG-RS-2027-01`; PRG-INST IRIN -> `PRG-INST-IRIN-2027-01`; revisi 2 -> `.../Rev.2`.
  - `test_nn_berlanjut_per_jenis_unit_tahun`: dua kali `nomor_berikut` -> `-01`, `-02`; tahun lain mulai `-01` lagi.
  - [RF-3] `test_penomoran_bersamaan_tidak_kembar`: `TransactionTestCase` dengan dua thread (`threading`, koneksi masing-masing ditutup) memanggil `nomor_berikut`; hasil dua nomor berbeda. Bila backend uji SQLite (tanpa `select_for_update`), tes dilewati dengan `skipUnless(connection.features.has_select_for_update)` dan tes tambahan `test_nomor_berikut_memakai_select_for_update` memeriksa lewat `CaptureQueriesContext` bahwa kueri memuat `FOR UPDATE` pada Postgres.
  - `test_buat_program_menolak_unit_tanpa_jenjang`, `test_buat_program_ganda_ditolak`, `test_induk_otomatis_dari_induk_proker_tahun_sama` (tahun berbeda -> `induk is None`).
  - `test_warisan_rantai_tujuan_l3_l2_l1`.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi** sesuai Interfaces.
- [ ] **Step 4: Tes hijau** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_penomoran -v 2`.
- [ ] **Step 5: Commit** `feat(proker): penomoran otomatis, pembuatan program, pewarisan` + footer.

### Task 1.3: Alur status dan gatekeeping

**Files:**
- Create: `akreditasi/proker_services/alur.py`, `akreditasi/tests_proker_alur.py`

**Interfaces:**
- Consumes: `proker_akses`, T1.1, T1.2.
- Produces (di `alur.py`):
  - `PEMERIKSA_AJUKAN: list[Callable[[ProgramKerja], list[str]]]` registri gatekeeping; tiap pemeriksa mengembalikan daftar pesan penghalang. `daftarkan_pemeriksa(fn)` menambah (idempoten menurut `fn.__name__`).
  - `peringatan_ajukan(program) -> list[str]` (tidak menghalangi).
  - `jalankan_aksi(program, aksi: str, user, catatan: str = '') -> ProgramKerja`; `aksi in {AJUKAN, SETUJUI, KEMBALIKAN, TERUSKAN, TETAPKAN, BUKA_REVISI}`; `AlurDitolak(Exception)` dengan pesan siap tampil.
  - `aksi_tersedia(program, user) -> list[str]` untuk tombol.
  - Transisi (P4): RK_UNIT: DRAF/DIKEMBALIKAN -AJUKAN-> DIAJUKAN -SETUJUI-> DISETUJUI; PRG_INST: AJUKAN -> DIAJUKAN, TERUSKAN (oleh penyetuju L2) -> DIREVIEW, TETAPKAN (oleh L1) -> DITETAPKAN; PRG_BID: AJUKAN -> DIAJUKAN, TETAPKAN (L1) -> DITETAPKAN; PRG_RS: DRAF -TETAPKAN (L1)-> DITETAPKAN; KEMBALIKAN dari DIAJUKAN/DIREVIEW -> DIKEMBALIKAN dengan `len(catatan.strip()) >= 10`; BUKA_REVISI hanya L1 dari DITETAPKAN, alasan wajib (>= 10), status DRAF, `revisi += 1`, nomor `nomor_revisi`.
  - Pelaku per aksi: AJUKAN = `bisa_sunting`; SETUJUI/TERUSKAN/TETAPKAN = `bisa_setujui` untuk jenjang terkait (TETAPKAN: kepala unit L1; TERUSKAN dan SETUJUI: kepala induk program); KEMBALIKAN = penyetuju pada langkah itu.
  - Penetapan berantai: saat PRG_INST menjadi DITETAPKAN, semua RK_UNIT turunan (`induk=program`) berstatus DISETUJUI ikut DITETAPKAN (satu `PersetujuanProker` per program ikut).
  - P5: pemeriksa bawaan `semua_rk_unit_disetujui` untuk PRG_INST (RK-UNIT turunan tahun itu berstatus selain DISETUJUI -> penghalang); `peringatan_ajukan` mendaftar unit L4 tanpa RK-UNIT.
  - Penguncian: `terkunci` membuat semua `bisa_sunting` False (lewat status) dan transisi selain BUKA_REVISI ditolak.
  - Setiap aksi menulis `PersetujuanProker` dan `AuditLog` dalam satu `transaction.atomic()` dengan `select_for_update` pada baris program (penanganan ganda).

- [ ] **Step 1: Tes gagal** (nilai spec)
  - `test_rk_unit_alur_normal`: DRAF -> AJUKAN (kepala L4) -> DIAJUKAN -> SETUJUI (kepala L3) -> DISETUJUI; dua baris `PersetujuanProker` dan dua `AuditLog`.
  - `test_kembalikan_catatan_minimal_10_karakter` ("kurang" -> `AlurDitolak`; 10 karakter -> DIKEMBALIKAN); setelah dikembalikan unit dapat AJUKAN lagi.
  - [RF-3] `test_kepala_l3_tidak_bisa_tetapkan_prg_inst`: kepala IRIN `TETAPKAN` -> `AlurDitolak`; `test_super_admin_tidak_bisa_setujui`; `test_pelaku_salah_jenjang_tidak_menulis_jejak`.
  - [RF-3] `test_ajukan_ganda_satu_transisi`: panggilan AJUKAN kedua pada program DIAJUKAN -> `AlurDitolak`, `jejak.count() == 1`.
  - `test_prg_inst_alur_penuh`: AJUKAN (kepala IRIN) -> TERUSKAN (kepala BID-YANMED) -> TETAPKAN (kepala DIRUT); `test_prg_rs_admin_menyusun_l1_menetapkan`.
  - `test_p5_prg_inst_diblokir_bila_rk_unit_belum_disetujui` dan `test_p5_unit_l4_tanpa_rk_unit_jadi_peringatan`.
  - `test_penetapan_berantai_rk_unit_ikut_ditetapkan` (RK-UNIT DISETUJUI -> DITETAPKAN; RK-UNIT DRAF tetap DRAF).
  - `test_revisi`: BUKA_REVISI tanpa alasan ditolak; sukses -> DRAF, `revisi == 1`, nomor berakhiran `/Rev.1`; hanya kepala L1.
  - `test_pemeriksa_terdaftar_menghalangi`: `daftarkan_pemeriksa` memberi pesan -> AJUKAN ditolak dengan pesan itu.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi.** Tabel transisi sebagai dict `{(jenis, status_asal, aksi): status_tujuan}`; pelaku dihitung di satu fungsi `_pelaku_sah`.
- [ ] **Step 4: Tes hijau** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_alur -v 2`.
- [ ] **Step 5: Commit** `feat(proker): alur status, gatekeeping, dan penetapan berantai` + footer.

### Task 1.4: Layar program 3 zona dengan stepper dan isian bab

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `akreditasi/templatetags/proker_tags.py` (isi menu program)
- Create: `templates/akreditasi/proker/program_daftar.html`, `program_layar.html`, `_zona1.html`, `_panel_kiri.html`, `_stepper.html`, `_bilah_aksi.html`, `static/js/proker_stepper.js`, `akreditasi/tests_proker_views_program.py`

**Interfaces:**
- Consumes: `buat_program`, `jalankan_aksi`, `aksi_tersedia`, `warisan`, `proker_akses`.
- Produces URL: `proker_program_daftar` (`/proker/`, GET; filter `tahun`), `proker_program_buat` (POST `/proker/buat/`, `unit`, `tahun`), `proker_program_layar` (`/proker/program/<int:pk>/`, GET; query `tahap=1..10`), `proker_program_isian` (POST `/proker/program/<pk>/isian/`, satu atau banyak field bab), `proker_program_aksi` (POST `/proker/program/<pk>/aksi/`, `aksi`, `catatan`).
- Layar: Zona 1 (navy: `_cascading.html`, pilih jenis dokumen sesuai jenjang unit terpilih, pilih tahun), Zona 2A panel kiri 28% (`.pmkp-panel-warisan` kuning muda: tujuan induk, regulasi, EP, filter regulasi/SPO Semua/Regulasi/SPO dari Pusat Berkas, ringkasan UANG), Zona 2B stepper 10 tahap (langkah aktif memakai kuning + teks navy), Zona 3 bilah aksi. Tahap yang belum dibangun menampilkan kartu "Segera tersedia" (diganti oleh fase berikutnya).
- Stepper memakai konstanta `TAHAP_STEPPER` di `akreditasi/proker_services/program.py`, 10 pasangan `(nomor, nama)` yang disalin persis dari kolom "Nama Tahapan" berkas kutipan baris 61-73 (satu-satunya perubahan ejaan: "resiko" menjadi "risiko"): 1 Pengumpulan Data & Log Insiden; 2 Validasi Data & Grading Insiden; 3 Agregasi, Analisis Statistik, Benchmarking, & Efisiensi; 4 Penyusunan Profil Unit, Latar Belakang, & Tujuan Program; 5 Prioritas Masalah (USG & Risiko); 6 Penetapan Indikator Mutu (IMUT) & 20 Elemen Profil; 7 Mitigasi Risiko, Perencanaan BSC, Program Kerja, Rincian Kegiatan & RAB; 8 Pelaksanaan; 9 Evaluasi dan Monitoring (Traffic Light & Evidence Vault), & RCA/RTL; 10 Penilaian Kinerja Unit; Bidang Manajemen. Tahap 4 (isian bab Pendahuluan, Latar Belakang, Tujuan) dikerjakan di T1.4 sendiri; tahap lain menampilkan kartu "Segera tersedia" sampai task pemiliknya selesai (lihat pemetaan di Hasil pembacaan kode).
- Pada isian: bila field `sumber_isian[field]` bernilai `AI` dan nilai diubah, sumber menjadi `MANUAL` (helper `perbarui_sumber(program, field, nilai_baru)` di `program.py`); field di luar daftar bab ditolak.

- [ ] **Step 1: Tes gagal**
  - [RF-1] `test_program_unit_b_403`: kepala bangsal A GET `/proker/program/<pk_B>/` -> 403; POST isian dan aksi ke program B -> 403 dan data tidak berubah.
  - `test_buat_program_via_post_dan_get_tidak_membuat` [RF-5]: GET daftar tidak membuat `ProgramKerja`; POST membuat dengan nomor sesuai P6.
  - `test_isian_hanya_saat_draf_atau_dikembalikan`: program DIAJUKAN -> POST isian 403; DITETAPKAN -> 403.
  - `test_isian_menolak_field_tak_dikenal` (field `status` diabaikan/ditolak 400).
  - `test_sumber_isian_ai_berubah_manual_saat_diedit`.
  - `test_stepper_urutan_dan_nama_10_tahap_sesuai_dokumen` [R15]: `TAHAP_STEPPER` berisi 10 nama di atas persis dan berurutan; layar merender 10 langkah dengan nama itu.
  - `test_layar_memuat_tiga_zona`: respons memuat penanda `data-zona="1"`, `"2a"`, `"2b"`, `"3"` dan 10 langkah stepper; panel kiri memuat tujuan induk bila `induk` ada.
  - `test_tombol_aksi_hanya_yang_diizinkan`: kepala L4 melihat "Ajukan" tetapi tidak "Setujui".
  - `test_menu_topbar_mengelompokkan_program_per_jenis_tahun_ini_dan_depan`.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi.** Query daftar dibatasi `unit_lingkup_baca`; semua view `login_required`; setiap tulis memakai `bisa_sunting`/`jalankan_aksi` dan menangkap `AlurDitolak` menjadi pesan `messages.error`. Panel kiri 28% lewat CSS grid `28% 1fr`; stepper tanpa pustaka JS (anchor ke `?tahap=n`).
- [ ] **Step 4: Tes hijau** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_program -v 2`.
- [ ] **Step 5: Verifikasi peramban** (desktop 1366 px dan tablet 768 px): buat RK-UNIT, isi Pendahuluan, simpan, ajukan; pastikan 4 zona terlihat, panel kiri 28%, langkah aktif kuning berteks navy, tidak ada galat konsol.
- [ ] **Step 6: Commit** `feat(proker): layar program tiga zona, stepper, dan isian bab` + footer.

**Penutup Fase 1:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_program_models akreditasi.tests_proker_penomoran akreditasi.tests_proker_alur akreditasi.tests_proker_views_program` lalu regresi penuh berurutan (`akreditasi`, `accounts`, `pasien`, `klinis`, `sdm`) dan `makemigrations --check`.

---

# FASE 2 - Data dan masalah (Tahap 1 dan Tahap 5)

Migrasi: `0073_proker_data_masalah`, `0074_rls_proker_data_masalah`.

### Task 2.1: Model DataUnitTahunan, MasalahUnit, BuktiProker dan unggah bukti

**Files:**
- Modify: `akreditasi/proker_models.py`
- Create: `akreditasi/proker_services/bukti.py`, `akreditasi/migrations/0073_proker_data_masalah.py`, `0074_rls_proker_data_masalah.py`, `akreditasi/tests_proker_bukti.py`

**Interfaces:**
- Produces:
  - `DataUnitTahunan(unit FK, tahun, otomatis JSON {}, manual JSON {}, disegarkan_at null)`, unik `(unit, tahun)`.
  - `MasalahUnit(program FK related_name='masalah', judul, uraian, sumber_data CharField '1'..'11' dengan `choices=SUMBER_DATA_CHOICES` (konstanta di `proker_models.py`, teks di bawah), data_pendukung Text, u/s/g PositiveSmallInt (validator 1-5), dampak, probabilitas (1-5), ep_terkait M2M StandardItem blank, risiko FK RisikoUnit null SET_NULL, metode_analisis ('', 'RCA', 'FMEA'), sumber_isian JSON {}, dibuat_at)`. Skor USG dan risiko tidak disimpan.
  - `BuktiProker(jenis in UNDANGAN, ABSENSI, MATERI, NOTULEN, LAPORAN, TOR, DATA_SUMBER, LAINNYA; nama; path; file_url; content_type; ukuran Int; ep_terkait FK StandardItem null (hanya disimpan; pencerminan ke `EvidenceFile` di T6.6); FK opsional pemilik: program, masalah, data_unit; diunggah_oleh FK User null; waktu)` dengan `CheckConstraint` `proker_bukti_satu_pemilik` (tepat satu FK pemilik terisi). Fase 5 dan 6 menambah FK `tor`, `pelaksanaan`, `rapat` dan mengganti constraint (hapus lalu tambah) di migrasi masing-masing.
  - `SUMBER_DATA_CHOICES` (salin persis dari berkas kutipan baris 88, "Pilihan Dropdown Sumber Data (1-11)"):
    1. Capaian indikator mutu tahun berjalan
    2. Proses operasional/kepatuhan prosedur
    3. Output operasional (kesembuhan, pulang, rujuk, meninggal, HAIs)
    4. Kapasitas & utilisasi TT (TT, BOR, AvLOS, TOI, BTO)
    5. Hasil temuan audit
    6. Kebijakan pimpinan
    7. Isu nasional dan global
    8. Laporan insiden tahunan (IKP: KPCS/KNC/KTC/KTD/Sentinel & K3)
    9. Hasil survei kepuasan pelanggan
    10. Hasil Rapat Tinjauan Manajemen (RTM)
    11. Hasil studi banding
  - `bukti.unggah_bukti(file_obj, jenis, pemilik: Model, user, ep=None) -> BuktiProker`: `validate_uploaded_file`; nama = `nama_dari_berkas` (`pusat_berkas`); simpan lewat `upload_to_supabase_storage(file_obj, nama_aman, folder='proker-bukti')`; `AuditLog(aksi='UPLOAD')`; galat -> `BuktiDitolak(Exception)`.
  - `bukti.unit_pemilik(bukti) -> UnitKerja` dan `bukti.bisa_akses_bukti(user, bukti) -> bool` (memakai `proker_akses.bisa_baca`).

- [ ] **Step 1: Tes gagal**
  - `test_check_constraint_satu_pemilik` (dua FK terisi atau nol -> `IntegrityError`); `test_usg_di_luar_1_5_ditolak` (`full_clean`); `test_sumber_data_memiliki_11_pilihan_teks_persis` (11 pasangan kode '1'..'11' dengan teks di atas).
  - `test_unggah_menolak_ekstensi_berbahaya` (`.exe`); `test_nama_berkas_jadi_nama_bukti` (patch `upload_to_supabase_storage` -> `{'success': True, 'path': 'x', 'url': 'u', 'is_cloud': True}`).
  - [RF-1] `test_bisa_akses_bukti_unit_lain_false`.
- [ ] **Step 2: Jalankan, pastikan gagal:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_bukti -v 2` -> FAIL.
- [ ] **Step 3: Implementasi** model, migrasi, `bukti.py` (view unduh ada di T2.6).
- [ ] **Step 4: Tes hijau**; uji balik `migrate akreditasi 0072` lalu maju.
- [ ] **Step 5: Commit** `feat(proker): model data unit, masalah, bukti, dan unggah bukti` + footer.

### Task 2.2: Metrik kapasitas (TT, BOR, AvLOS, TOI, BTO, volume)

**Files:**
- Create: `akreditasi/proker_services/kapasitas.py`, `akreditasi/tests_proker_kapasitas.py`

**Interfaces:**
- Produces:
  - `kapasitas_unit(unit, tahun, bulan=None) -> dict` kunci `tt, hari, hp, d, ld` (int), `bor, avlos, toi, bto` masing-masing `{'nilai': float|None, 'alasan': str}`, `volume_kunjungan: int`, `ruangan_belum_dipetakan: list[str]`.
  - `kapasitas_bulanan(unit, tahun) -> list[dict]` (12 elemen).
  - `PITA_DEPKES = {'bor': (60, 85), 'avlos': (6, 9), 'toi': (1, 3), 'bto': (40, 50)}`; `di_luar_pita(metrik, nilai, bulanan=False) -> bool|None` (BTO bulanan atau nilai `None` -> `None`).
- Algoritma (tidak ditentukan tes): ruangan unit = `Ruangan` dengan `unit_kerja_id` di `{unit.pk}` + turunan organisasi (`UnitKerja.parent`) + turunan `induk_proker`. TT = jumlah `Bed` ruangan itu dengan `status != 'TIDAK_AKTIF'` (snapshot saat ini). HP sensus tengah malam: tiap `KunjunganPasien` RANAP dengan `bed.ruangan` di set menyumbang jumlah tengah malam dari `tanggal_masuk.date()` sampai `tanggal_keluar.date() - 1 hari` (atau akhir periode bila belum keluar) yang jatuh di periode; bila masuk dan keluar pada tanggal yang sama, sumbangan 1. D = `DischargeRecord` dengan `tanggal_discharge` di periode pada set ruangan. LD tiap D = `max(1, (tgl_keluar - tgl_masuk).days)`. BOR = HP/(TT x hari) x 100; AvLOS = ΣLD/D; TOI = (TT x hari - HP)/D; BTO = D/TT. Pembagi nol -> `nilai=None` dengan `alasan` ("Tidak ada pasien keluar pada periode ini" atau "Tidak ada tempat tidur aktif"). `Ruangan` RANAP tanpa `unit_kerja` dilaporkan di `ruangan_belum_dipetakan` ("Ruangan belum dipetakan: <kode>").
- Catatan: `sdm.services.analitik.compute_bor` seluruh RS dan menghitung hari inklusif; tidak dipakai (R3).

- [ ] **Step 1: Tes gagal** (fixture: `BANGSAL-A`, satu ruangan 10 bed aktif + 2 `TIDAK_AKTIF`, Januari 2027 = 31 hari)
  - `test_tt_tidak_menghitung_bed_tidak_aktif` (TT == 10).
  - `test_bor`: 3 pasien masing-masing 10 malam (HP 30) -> BOR 30/(10 x 31) x 100 = 9.68 (toleransi 0.01).
  - `test_masuk_keluar_hari_sama_dihitung_1`.
  - `test_avlos_toi_bto`: D 3, ΣLD 30 -> AvLOS 10.0; TOI (310 - 30)/3 = 93.33; BTO 0.3.
  - [RF-2] `test_d_nol_tidak_tersedia`: tanpa discharge -> `avlos/toi/bto['nilai'] is None`, `alasan` terisi, BOR tetap berhitung; `test_tt_nol_tidak_tersedia` (semua None, tanpa `ZeroDivisionError`).
  - `test_ruangan_tanpa_unit_dilaporkan`; `test_di_luar_pita` (BOR 50 -> True, 70 -> False, BTO bulanan -> None); `test_volume_kunjungan_per_bulan`.
- [ ] **Step 2: Jalankan, pastikan gagal.** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_kapasitas -v 2`
- [ ] **Step 3: Implementasi** sesuai Interfaces dan algoritma.
- [ ] **Step 4: Tes hijau.**
- [ ] **Step 5: Commit** `feat(proker): metrik kapasitas BOR, AvLOS, TOI, BTO per unit` + footer.

### Task 2.3: Penyegaran DataUnitTahunan (Tahap 1)

**Files:**
- Create: `akreditasi/proker_services/data_unit.py`, `akreditasi/tests_proker_data_unit.py`

**Interfaces:**
- Consumes: `kapasitas_bulanan`, `RisikoUnit`, `InsidenKeselamatan`, `IndikatorMutu.agregat_capaian`, `pasien.DiagnosisKunjungan`, `sdm` (bila model karyawan tidak tersedia -> `{'tersedia': False}`).
- Produces:
  - `KELOMPOK_DATA` (5 pasangan `(kunci, judul)` di `data_unit.py`; judul disalin persis dari berkas kutipan baris 79-83, bagian sebelum tanda titik dua; rincian isi tiap kelompok dari baris yang sama ditampilkan di layar sebagai keterangan): `profil_produktivitas` = "Data Profil dan Produktivitas Pelayanan (Input & Output Operasional)"; `mutu_keselamatan` = "Data Mutu Layanan dan Keselamatan Pasien"; `sdm` = "Data Sumber Daya Manusia (SDM) Keperawatan & Penunjang"; `sarpras_logistik` = "Data Sarana, Prasarana, Logistik, dan Alat Kesehatan"; `risiko_umpan_balik` = "Data Risiko Unit dan Umpan Balik Pasien/Keluarga". Kunci `otomatis` di bawah dan skema `manual` dikelompokkan ke lima kunci ini pada tampilan.
  - `segarkan_data_unit(unit, tahun) -> DataUnitTahunan` (get_or_create; isi `otomatis`, `disegarkan_at`). Kunci `otomatis`: `kapasitas`, `diagnosis_top10` (`{kode, nama, jumlah}`), `sdm`, `insiden` (jumlah per jenis dan K3), `baseline_indikator` (`{kode, capaian}`), `risiko_per_level`, `survei` (kosong sampai Fase 9).
  - `SKEMA_MANUAL`: kunci tetap `ketergantungan_pasien, pasien_per_shift, rasio_perawat_pasien, kondisi_alat, bmhp_apd_linen, fasilitas_mfk, budaya_keselamatan, keluhan, catatan_rtm_sebelumnya`; `simpan_manual(data_unit, isian: dict) -> None` membuang kunci di luar skema.
  - `ambil_data_unit(unit, tahun) -> DataUnitTahunan | None` (tidak membuat baris).

- [ ] **Step 1: Tes gagal**
  - `test_kelompok_data_lima_judul_persis` (judul sama persis dengan baris 79-83 berkas kutipan).
  - `test_segarkan_mengisi_kelompok_data` (kunci `kapasitas, diagnosis_top10, sdm, insiden, baseline_indikator, risiko_per_level`).
  - `test_diagnosis_top10_urut_dan_batas_10` (12 diagnosis -> 10, urut turun).
  - `test_simpan_manual_membuang_kunci_asing`.
  - [RF-5] `test_ambil_tidak_membuat_baris` (`None` dan `DataUnitTahunan.objects.count() == 0`).
- [ ] **Step 2-4:** gagal -> implementasi (agregat saja, tanpa nama pasien) -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_data_unit -v 2`.
- [ ] **Step 5: Commit** `feat(proker): penyegaran data unit tahunan dan skema isian manual` + footer.

### Task 2.4: Prioritas USG dan risiko

**Files:**
- Create: `akreditasi/proker_services/prioritas.py`, `akreditasi/tests_proker_prioritas.py`
- Modify: `akreditasi/risiko_models.py` (fungsi bebas `tingkat_risiko(skor)` didefinisikan di sini, R4; `RisikoUnit.risk_level` memanggilnya)

**Interfaces:**
- Produces:
  - `skor_usg(m) -> int`; `skor_risiko(m) -> int` (dampak x probabilitas).
  - `risiko_models.tingkat_risiko(skor: int) -> str` (`SANGAT_TINGGI/TINGGI/SEDANG/RENDAH/SANGAT_RENDAH`, ambang `SystemConfig.risk_threshold_*`; fungsi bebas tingkat modul, satu sumber dengan `RisikoUnit.risk_level`; `prioritas.py` mengimpornya, tidak menduplikasi). Tes risiko yang ada tetap hijau tanpa perubahan harapan.
  - `peringkat(masalah) -> list[MasalahUnit]`: USG turun, skor risiko turun, `dibuat_at` naik.
  - `prioritas_teratas(program, n=10) -> list[dict]` `{masalah, usg, risiko, tingkat}`.
  - `rollup_masalah(program) -> list[dict]` peringkat gabungan semua program turunan rekursif; tiap baris memuat `program_asal`.
  - `pemeriksa_usg(program) -> list[str]` didaftarkan lewat `alur.daftarkan_pemeriksa` untuk `RK_UNIT`: pesan penghalang bila program tidak memiliki satu pun `MasalahUnit`.

- [ ] **Step 1: Tes gagal**
  - `test_pemeriksa_usg_menghalangi_ajukan_tanpa_masalah` (dengan satu masalah -> lolos).
  - `test_usg_contoh_dokumen`: U5 S5 G4 -> 14.
  - `test_peringkat_tiebreak`: USG sama 14, risiko 20 dahulu dari 12; risiko sama -> yang dibuat lebih awal dahulu.
  - `test_tingkat_risiko_mengikuti_system_config`: 20 SANGAT_TINGGI, 15 TINGGI, 10 SEDANG, 5 RENDAH, 4 SANGAT_RENDAH; hasil sama dengan `RisikoUnit.risk_level` untuk skor yang sama.
  - `test_prioritas_teratas_batas_10`; `test_rollup_l3_menggabungkan_rk_unit_turunan`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau; tambah regresi cepat `akreditasi.tests_fmea_rca akreditasi.tests_perencanaan_risiko akreditasi.tests_risiko_rbac`.
- [ ] **Step 5: Commit** `feat(proker): skor USG, tingkat risiko, dan peringkat prioritas` + footer.

### Task 2.5: Kandidat masalah, tautan RCA/FMEA, rancangan indikator

**Files:**
- Create: `akreditasi/proker_services/kandidat.py`, `akreditasi/tests_proker_kandidat.py`

**Interfaces:**
- Consumes: `prioritas`, `kapasitas`, `IndikatorMutu.agregat_capaian`, `RisikoUnit`, skor self-assessment EP (implementer mencari model penilaian EP di `akreditasi/models.py`; bila tidak ada untuk unit itu jenis ini dilewati), `ResponSurvei` (Fase 9; dilewati bila belum ada).
- Produces:
  - `kandidat_masalah(program) -> list[dict]` `{jenis, judul, uraian, sumber_data, data_pendukung}`; jenis `INDIKATOR_MERAH_KUNING, INSIDEN_TERBANYAK, RISIKO_TINGGI, EP_SKOR_0, SURVEI_RENDAH (rerata < 3.5), BOR_DI_LUAR_PITA`; deterministik; tanpa menulis DB.
  - `jadikan_masalah(program, kandidat: dict, user) -> MasalahUnit` (idempoten menurut `(program, judul, sumber_data)`).
  - `tautkan_analisis(masalah, metode, user) -> RisikoUnit` (`metode in {'RCA','FMEA'}`; membuat `RisikoUnit` bila `masalah.risiko` kosong dengan `metode_evaluasi=metode`, field wajib lain mengikuti pola `tests_fmea_rca.py`; idempoten).
  - `rancang_indikator(masalah) -> dict` nilai awal form (`jenis='IMU'`, `unit`, `nama_indikator`, `arah_target='MIN'`).

- [ ] **Step 1: Tes gagal**
  - `test_kandidat_indikator_merah_kuning` (capaian 80% terhadap target 100 -> kandidat; 100% -> bukan).
  - `test_kandidat_risiko_tinggi_dan_bor_di_luar_pita` (BOR 50 -> `BOR_DI_LUAR_PITA`).
  - [RF-5] `test_kandidat_tidak_menulis_db`.
  - `test_jadikan_masalah_idempoten`; `test_tautkan_analisis_satu_risiko_rca` (`metode_evaluasi == 'RCA'`, panggilan kedua tidak menggandakan); `test_rancang_indikator_nilai_awal`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_kandidat -v 2`.
- [ ] **Step 5: Commit** `feat(proker): kandidat masalah dan tautan RCA/FMEA` + footer.

### Task 2.6: Layar Tahap 1 dan Tahap 5 (data, masalah, prioritas) dan unduh bukti

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/proker/program_layar.html`
- Create: `templates/akreditasi/proker/tahap_data.html`, `tahap_masalah.html`, `tahap_prioritas.html`, `akreditasi/tests_proker_views_data.py`

**Interfaces:**
- Produces URL (dasar `/proker/program/<int:pk>/`): `proker_data_segarkan` (POST `data/segarkan/`), `proker_data_manual` (POST `data/manual/`), `proker_masalah_tambah` (POST `masalah/`), `proker_masalah_ubah` (POST `masalah/<int:mid>/`), `proker_masalah_jadikan` (POST `masalah/kandidat/`), `proker_masalah_analisis` (POST `masalah/<int:mid>/analisis/`, `metode`), `proker_bukti_unggah` (POST `bukti/unggah/`, pemilik program/masalah/data_unit), dan `proker_bukti_unduh` (GET `/proker/bukti/<int:bid>/unduh/`).
- Tahap 1 menampilkan `otomatis` dan form `manual` (GET tidak membuat baris). Tahap 5 menampilkan daftar masalah dan kandidat (hanya tampil), peringkat 10 teratas, tombol RCA dan FMEA, dan tabel risk register menurut prioritas. Template `tahap_masalah.html` dan `tahap_prioritas.html` keduanya dirender pada `?tahap=5`.

- [ ] **Step 1: Tes gagal**
  - [RF-1] `test_masalah_dan_bukti_unit_lain_403`: POST ubah masalah, unggah, dan unduh bukti program unit B oleh pengguna unit A -> 403 dan data tidak berubah; `mid` milik program lain pada URL program sendiri -> 404.
  - [RF-5] `test_get_tahap_1_dan_5_tidak_membuat_baris`.
  - `test_segarkan_hanya_post_dan_hanya_pencatat` (staf tanpa penugasan -> 403); `test_form_masalah_menolak_usg_6`; `test_tahap_5_menampilkan_urutan_dan_skor_14`.
- [ ] **Step 2-4:** gagal -> implementasi (form Django; unduh seperti `pusat_berkas_unduh`) -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_data -v 2`.
- [ ] **Step 5: Verifikasi peramban** (1366 px dan 768 px): segarkan Tahap 1 dan isi manual, jadikan masalah dari kandidat, unggah bukti, urutan USG di Tahap 5.
- [ ] **Step 6: Commit** `feat(proker): layar tahap 1 dan 5 data, masalah, dan prioritas` + footer.

**Penutup Fase 2:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_bukti akreditasi.tests_proker_kapasitas akreditasi.tests_proker_data_unit akreditasi.tests_proker_prioritas akreditasi.tests_proker_kandidat akreditasi.tests_proker_views_data`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 3 - Indikator (Tahap 6)

Migrasi: `0075_proker_indikator`, `0076_rls_proker_indikator`.

### Task 3.1: Profil 20 elemen, TargetIndikator, ProgramIndikator

**Files:**
- Modify: `akreditasi/risiko_models.py` (hanya metode baca di `IndikatorMutu`; tanpa field baru), `akreditasi/proker_models.py`
- Create: `akreditasi/migrations/0075_proker_indikator.py`, `0076_rls_proker_indikator.py`, `akreditasi/tests_proker_indikator_model.py`

**Interfaces:**
- Consumes: TB-1 (13 field profil dan `definisi_diubah_at` sudah ada di `IndikatorMutu`; task ini tidak membuat atau memigrasi field itu).
- Produces:
  - `ELEMEN_PROFIL: list[str]` (di `risiko_models.py`) tepat 20 label, urutan dan teks persis berkas kutipan baris 130 serta tabel P10 spec: 1 Judul Indikator; 2 Dasar pemikiran; 3 Dimensi mutu; 4 Tujuan; 5 Definisi operasional; 6 Jenis indikator; 7 Satuan pengukuran; 8 Numerator (Pembilang); 9 Denominator (Penyebut); 10 Target pencapaian (termasuk target bertahap); 11 Kriteria inklusi dan eksklusi; 12 Formula; 13 Metode pengumpulan data; 14 Sumber data; 15 Instrumen pengambilan data; 16 Populasi/Sampel; 17 Periode pengumpulan data; 18 Periode analisis dan pelaporan data; 19 Penyajian data; 20 Penanggung jawab.
  - `IndikatorMutu.profil_20_elemen(tahun: int | None = None) -> list[tuple[str, str]]` tepat 20 pasangan `(label, nilai)` mengikuti `ELEMEN_PROFIL`; nilai kosong dikembalikan `''`. Pemetaan field (P10): 1 `nama_indikator`; 2 `dasar_pemikiran`; 3 `get_dimensi_mutu_display()`; 4 `tujuan`; 5 `definisi_operasional`; 6 label jenis dari `jenis_standar` (`INM` -> "INM", `IMRS` -> "IMP-RS", `IMU` -> "IMP-Unit"); 7 `satuan`; 8 `numerator`; 9 `denominator`; 10 `target_nilai` ditambah target bertahap `TargetIndikator` tahun `tahun` bila diberikan; 11 teks gabungan "Inklusi: ...; Eksklusi: ..." dari `kriteria_inklusi` dan `kriteria_eksklusi`; 12 rumus teks dari `tipe_pengukuran` dan `faktor_pengali`; 13 `metode_pengumpulan`; 14 `sumber_data`; 15 `instrumen`; 16 `populasi_sampel`; 17 `periode_pengumpulan`; 18 `periode_analisis`; 19 `penyajian_data`; 20 `pj`. Numerator dan denominator serta satuan dan target tetap elemen terpisah (tidak digabung).
  - `IndikatorMutu.kelengkapan_profil() -> tuple[int, int]` `(terisi, 20)`: elemen terisi bila nilainya tidak kosong setelah `strip()`; elemen 11 terisi bila `kriteria_inklusi` atau `kriteria_eksklusi` terisi.
  - `IndikatorMutu.rujukan_regulasi_teks() -> str`: `rujukan_regulasi` ditampilkan sebagai field tambahan (dari format Master Kamus Indikator), tidak dihitung dalam 20 elemen maupun `kelengkapan_profil`.
  - `TargetIndikator(indikator FK related_name='target_tahunan', tahun, triwulan 0-4, nilai Decimal(5,2))` unik `(indikator, tahun, triwulan)`.
  - `CapaianTahunanManual(indikator FK related_name='capaian_manual', tahun PositiveSmallInteger, nilai Decimal(6,2), sumber CharField(200), dicatat_oleh FK User null, dicatat_at auto_now_add)` unik `(indikator, tahun)`: capaian tahunan yang tidak berasal dari `CatatanIndikator` (data sebelum sistem dipakai, atau data contoh). Ruling manajer: capaian tahunan tidak boleh disamarkan sebagai `CatatanIndikator` bulanan, karena baris bulanan dibaca lampu lalu lintas (P8/P9), run chart (P18), dan pemicu validasi BARU (P11). Model ini tidak pernah dibaca oleh ketiganya.
  - `ProgramIndikator(program FK related_name='indikator', indikator FK, masalah FK null, status_penetapan USULAN/DISETUJUI/DITOLAK, disetujui_oleh FK User null, disetujui_at null, catatan)`, unik `(program, indikator)`.

- [ ] **Step 1: Tes gagal** (`tests_proker_indikator_model.py`)
  - `test_profil_tepat_20_elemen_urutan_label_p10`: `len(profil_20_elemen()) == 20` dan label ke-1..20 sama dengan `ELEMEN_PROFIL`.
  - `test_numerator_denominator_dan_satuan_target_terpisah`: label ke-8 "Numerator (Pembilang)" bernilai `numerator`, ke-9 "Denominator (Penyebut)" bernilai `denominator`, ke-7 `satuan`, ke-10 memuat target; keempatnya elemen berbeda.
  - `test_elemen_11_terisi_bila_salah_satu_terisi`: hanya `kriteria_inklusi` -> terisi; hanya `kriteria_eksklusi` -> terisi; keduanya kosong -> tidak terisi; selalu satu elemen (tidak dihitung dua kali).
  - `test_kelengkapan_profil_dari_20_elemen`: indikator minimal (hanya field wajib model) -> `(8, 20)` (elemen 1, 3, 6, 7, 8, 9, 10, 12 terisi); setelah elemen 2, 4, 5, 11, 13-19 dan `pj` diisi -> `(20, 20)`.
  - `test_rujukan_regulasi_tidak_dihitung`: mengisi `rujukan_regulasi` tidak mengubah `kelengkapan_profil()` dan tidak menambah elemen (`len == 20`); `rujukan_regulasi_teks()` mengembalikan isinya.
  - `test_label_jenis_imp`: `IMU` -> "IMP-Unit"; `IMP_RS` (legacy) -> "IMP-RS"; `NASIONAL` -> "INM"; kode `jenis` tersimpan tidak berubah.
  - `test_target_bertahap_tampil_pada_elemen_10` (tahun diberikan dan ada `TargetIndikator`).
  - `test_target_unik_per_triwulan`; `test_program_indikator_unik`; `test_capaian_manual_unik_per_tahun`.
- [ ] **Step 2-4:** gagal -> implementasi (metode baca, `ELEMEN_PROFIL`, model baru) + migrasi `makemigrations -n proker_indikator` (hanya `CreateModel TargetIndikator`, `ProgramIndikator`, dan `CapaianTahunanManual`) + RLS (`TargetIndikator`, `ProgramIndikator`, `CapaianTahunanManual`) -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_indikator_model -v 2`; regresi cepat `akreditasi.tests_indikator_form akreditasi.tests_evaluasi_indikator akreditasi.tests_indikator_sifat`; uji balik ke `0074`.
- [ ] **Step 5: Commit** `feat(proker): profil indikator 20 elemen, target triwulan, ProgramIndikator` + footer.

### Task 3.2: Layanan penetapan IMUT dan target bertahap

**Files:**
- Create: `akreditasi/proker_services/indikator.py`, `akreditasi/tests_proker_indikator.py`

**Interfaces:**
- Produces:
  - `usulkan_indikator(program, indikator, masalah=None) -> ProgramIndikator` (USULAN; idempoten).
  - `putuskan_indikator(pi, keputusan: str, user, catatan='') -> ProgramIndikator` (`SETUJUI`/`TOLAK`): hanya `bisa_setujui(user, program.unit)`; menulis `AuditLog`; TOLAK butuh catatan >= 10 karakter.
  - `indikator_disetujui(program) -> QuerySet[ProgramIndikator]`.
  - `atur_target(indikator, tahun, tahunan: Decimal, tw: dict[int, Decimal]) -> None`.
  - `capaian_tahun(indikator, tahun) -> tuple[Decimal | None, str | None]`: `(nilai, 'DATA')` bila `indikator.agregat_capaian(tahun)` memberi capaian (ada bulan ber-denominator > 0); selain itu `(nilai, 'MANUAL')` dari `CapaianTahunanManual` tahun itu; selain itu `(None, None)`. Dipakai layar Tahap 6 untuk kolom "Capaian {tahun berjalan}"; label "manual" tampil bila sumbernya `MANUAL`.
  - `target_efektif(indikator, tahun, periode: str, nomor: int|None = None) -> Decimal` urutan P8: `'triwulan'` -> target TW `nomor`; `'semester'` dan `'tahunan'` -> target tahunan; `'bulanan'` -> target TW dari bulan itu bila ada, lalu tahunan, lalu `indikator.target_nilai` (bulan di `nomor`).

- [ ] **Step 1: Tes gagal**
  - `test_hanya_disetujui_muncul_di_tahap_7`; `test_tolak_butuh_catatan_10_karakter`.
  - `test_target_efektif_p8`: tanpa target -> `target_nilai`; tahunan 90 -> 90 untuk semester dan tahunan; TW2 95 -> Mei 95; Juli (TW3 tanpa target) -> 90.
  - `test_capaian_tahun_data_mengalahkan_manual`; `test_capaian_tahun_manual_bila_tanpa_data` (`(Decimal('79.00'), 'MANUAL')`); `test_capaian_tahun_kosong` (`(None, None)`).
  - [RF-3] `test_kepala_unit_sendiri_tidak_bisa_menyetujui_usulan_unitnya`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_indikator -v 2`.
- [ ] **Step 5: Commit** `feat(proker): penetapan IMUT dan target bertahap` + footer.

### Task 3.3: Layar Tahap 6 (profil, target, persetujuan atasan)

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`
- Create: `templates/akreditasi/proker/tahap_indikator.html`, `akreditasi/tests_proker_views_indikator.py`

**Interfaces:**
- Produces URL (dasar `/proker/program/<int:pk>/`): `proker_indikator_usul` (POST `indikator/usul/`), `proker_indikator_profil` (GET/POST `indikator/<int:iid>/profil/`), `proker_indikator_target` (POST `indikator/<int:iid>/target/`, `tahunan`, `tw1..tw4`), `proker_indikator_putus` (POST `indikator/<int:piid>/putus/`, `keputusan`, `catatan`), `proker_indikator_dari_masalah` (GET form terisi dari `rancang_indikator`; POST menyimpan `IndikatorMutu` lalu `usulkan_indikator`). Tombol "Buat indikator" di Tahap 5 per masalah.

- [ ] **Step 1: Tes gagal**
  - [RF-1] `test_indikator_dan_putusan_unit_lain_403`; `test_putus_hanya_atasan`.
  - `test_profil_menyimpan_13_elemen_dan_label_imp_unit`; `test_target_tersimpan_5_baris`.
  - `test_dari_masalah_membuat_imu_dan_usulan` (POST -> `jenis == 'IMU'`, `status_penetapan == 'USULAN'`); [RF-5] GET form tidak membuat baris.
- [ ] **Step 2-4:** gagal -> implementasi (`kode_indikator` dibangkitkan `IMU-{KODE_UNIT}-{NNN}` dengan pemeriksaan keunikan) -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_indikator -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layar tahap 6 indikator dan persetujuan atasan` + footer.

### Task 3.4: Perintah `seed_kamus_indikator_contoh`

**Files:**
- Create: `akreditasi/management/commands/seed_kamus_indikator_contoh.py`, `akreditasi/tests_proker_seed_indikator.py`

**Interfaces:**
- Consumes: TB-1 (field profil), `TargetIndikator` dan `CapaianTahunanManual` (T3.1), `capaian_tahun` (T3.2).
- Produces: perintah idempoten dan opsional; konstanta `KAMUS_CONTOH` (5 dict) di modul perintah. Sumber teks: bagian "Master Kamus Indikator" berkas kutipan baris 294-376; pelaksana menyalin persis per indikator dari baris yang tertera (jangan merangkum atau menulis ulang). Pemetaan ke field:
  - Rujukan Regulasi / Dokumen -> `rujukan_regulasi`; Definisi Operasional -> `definisi_operasional`; Tujuan -> `tujuan`; Numerator (Pembilang) -> `numerator` (field `CharField(300)`; teks sumber lebih pendek dari 300 karakter); Denominator (Penyebut) -> `denominator`; Formula / Rumus Perhitungan -> tidak disalin ke field teks; elemen 12 (Formula) diturunkan dari `tipe_pengukuran='persen'` dan `faktor_pengali=100` sesuai P10, dan tes memastikan teks rumus sumber memang berbentuk "(Numerator / Denominator) x 100%" (bila tidak, pelaksana berhenti dan melapor); Sumber Data -> `sumber_data`; Frekuensi Pengumpulan & Pelaporan -> `periode_pengumpulan`; Penanggung Jawab / PIC -> `pj`; unit = `BANGSAL-INTERNA` (hierarki cascading pada sumber diabaikan, sudah dimiliki struktur unit).
  - Lima indikator (judul persis, jenis, capaian 2026, target 2027), semua diambil dari tabel ringkasan baris 371-376 dan rincian di bawahnya:

| No | Judul (baris sumber) | Jenis sumber -> `jenis` | Capaian 2026 | Target 2027 |
|---|---|---|---|---|
| 1 | Kelengkapan Asesmen Awal Keperawatan <= 24 Jam (295-309) | IMP-Unit -> `IMU` | 79,00% | 100%; TW I 88%, TW II 94%, TW III 98%, TW IV 100% |
| 2 | Kepatuhan Kebersihan Tangan (Hand Hygiene) (310-324) | INM -> `INM` | 86,50% | 100% (Standar Nasional) |
| 3 | Ketepatan Identifikasi Pasien Sebelum Tindakan / Pemberian Obat (325-339) | IMP-RS -> `IMRS` | 93,00% | 100% |
| 4 | Kepatuhan Komunikasi Efektif SBAR Antar-Shift (340-354) | IMP-Unit -> `IMU` | 84,00% | 95% |
| 5 | Ketepatan Pelaporan Insiden Keselamatan Pasien (<= 2x24 Jam) (355-369) | IMP-Unit -> `IMU` | 92,86% | 100% |

  - Catatan sumber: kata "Capalan 2026" pada sumber adalah salah ketik; label tampilan "Capaian 2026". `kode_indikator` = `KAMUS-{KODE_UNIT}-{NN}` (NN 01-05). `dimensi_mutu` wajib pada model tetapi tidak ada di sumber; ruling manajer [konfirmasi]: 1 `TEPAT_WAKTU` (batas ≤ 24 jam), 2 `AMAN`, 3 `AMAN`, 4 `AMAN` (komunikasi efektif, sasaran keselamatan pasien), 5 `TEPAT_WAKTU` (batas ≤ 2x24 jam); semua nilai ada di `IndikatorMutu.DIMENSI_CHOICES`.
  - Capaian 2026 disimpan sebagai `CapaianTahunanManual(tahun=2026, nilai=capaian, sumber='Data contoh Master Kamus Indikator')`, bukan `CatatanIndikator`, agar tidak terbaca sebagai data bulanan oleh lampu, run chart, atau pemicu validasi. Target 2027: `TargetIndikator(tahun=2027, triwulan=0)` = target tahunan; indikator 1 juga `triwulan=1..4` = 88, 94, 98, 100.

- [ ] **Step 1: Tes gagal:** `test_seed_membuat_5_indikator_judul_dan_jenis_persis` (judul dan `jenis` sesuai tabel di atas); `test_seed_capaian_dan_target` (indikator 1: `capaian_tahun(ind, 2026) == (Decimal('79.00'), 'MANUAL')`, target TW 88/94/98/100 dan tahunan 100; indikator 2: `(Decimal('86.50'), 'MANUAL')` dan target tahunan 100); `test_seed_tidak_membuat_catatan_bulanan` (`CatatanIndikator` kelima indikator berjumlah 0); `test_rumus_sumber_berbentuk_persen` (teks Formula tiap indikator di berkas kutipan memuat "x 100%"); `test_numerator_denominator_persis_dari_kutipan` (numerator dan denominator indikator 1 sama dengan teks pada baris 301 dan 302 berkas kutipan setelah label "Numerator (Pembilang): " dan "Denominator (Penyebut): "); `test_seed_idempoten` (dua kali -> tetap 5, capaian manual dan target tidak ganda); `test_tidak_menimpa_profil_terisi`; `test_unit_tidak_ada_tidak_galat`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_seed_indikator -v 2`.
- [ ] **Step 5: Commit** `feat(proker): seed kamus indikator contoh Bangsal Penyakit Dalam` + footer.

**Penutup Fase 3:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_indikator_model akreditasi.tests_proker_indikator akreditasi.tests_proker_views_indikator akreditasi.tests_proker_seed_indikator`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 4 - Validasi PMKP 5 dan tenggat insiden (Tahap 2)

Migrasi: `0077_proker_validasi_insiden`, `0078_rls_proker_validasi`.

### Task 4.1: Model ValidasiDataIndikator dan field insiden

**Files:**
- Modify: `akreditasi/proker_models.py`, `akreditasi/risiko_models.py`
- Create: `akreditasi/migrations/0077_proker_validasi_insiden.py`, `0078_rls_proker_validasi.py`, `akreditasi/tests_proker_validasi_model.py`

**Interfaces:**
- Consumes: TB-1 (`IndikatorMutu.definisi_diubah_at`).
- Produces:
  - `InsidenKeselamatan`: `diketahui_at` DateTime null, `dilaporkan_at` DateTime (`default=timezone.now`), `grading` (`BIRU, HIJAU, KUNING, MERAH`; blank), `grading_oleh` FK User null, `grading_at` null, `investigasi_selesai_at` null. Migrasi memuat `RunPython` mengisi `dilaporkan_at = created_at` pada baris lama (balikan `noop`).
  - `IndikatorMutu.definisi_diubah_at` dan logika `save()`-nya dimiliki TB-1 (R10); task ini hanya mengonsumsinya (dipakai `pemicu_validasi` di T4.3) dan tidak menambah field atau migrasi untuknya.
  - `ValidasiDataIndikator(indikator, tahun, bulan, pemicu BARU/PERUBAHAN_DEFINISI/LONJAKAN/RUTIN, populasi, sampel, sesuai, status TERVALIDASI/PERLU_KOREKSI, validator FK User, pengumpul FK User null, catatan, nomor_berita_acara, seed_acak CharField blank, waktu)`; riwayat boleh banyak per periode, `ordering = ['-waktu']`.

- [ ] **Step 1: Tes gagal:** `test_isi_dilaporkan_at_dari_created_at` (panggil fungsi `isi_dilaporkan_at(apps, schema_editor)` migrasi pada baris lama); `test_riwayat_validasi_terbaru_dahulu`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_validasi_model -v 2`; regresi cepat `akreditasi.tests_insiden akreditasi.tests_mutu_laporan`; uji balik `migrate akreditasi 0076`.
- [ ] **Step 5: Commit** `feat(proker): model validasi data indikator dan field tenggat insiden` + footer.

### Task 4.2: Tenggat insiden, grading, rekap IKP dan K3

**Files:**
- Create: `akreditasi/proker_services/insiden.py`, `akreditasi/tests_proker_insiden.py`

**Interfaces:**
- Produces:
  - `TENGGAT_INVESTIGASI = {'BIRU': (7, 'Investigasi sederhana'), 'HIJAU': (14, 'Investigasi sederhana'), 'KUNING': (45, 'RCA'), 'MERAH': (45, 'RCA')}`.
  - `ketepatan_lapor(insiden) -> str`: `'TEPAT'` bila `dilaporkan_at - diketahui_at <= 48 jam`, `'TERLAMBAT'`, atau `'TIDAK_DAPAT_DINILAI'` bila `diketahui_at` kosong.
  - `status_investigasi_tenggat(insiden, sekarang=None) -> dict` `{'batas', 'terlambat', 'jenis'}`; batas = `grading_at` + n hari; terlambat bila belum selesai dan `sekarang > batas`, atau selesai setelah batas; tanpa grading `batas=None`.
  - `beri_grading(insiden, grading, user) -> None`: hanya `KEPALA_UNIT` unit insiden atau unit induknya; menyetel `grading_oleh/at`; `AuditLog`.
  - `rekap_insiden(unit, tahun) -> dict` berurutan `KPC, KNC, KTC, KTD, SENTINEL, K3` (K3 baca-saja dari `sdm.InsidenK3Pegawai`, `unit_kerja` dalam `turunan_ids`).
  - `insiden_pemicu_rtl(unit, tahun) -> QuerySet` grading KUNING atau MERAH.

- [ ] **Step 1: Tes gagal**
  - `test_lapor_48_jam`: 48 jam -> `TEPAT`; 48 jam 1 menit -> `TERLAMBAT`; `diketahui_at=None` -> `TIDAK_DAPAT_DINILAI`.
  - `test_tenggat_per_grading` (7, 14, 45, 45 hari; KUNING dan MERAH jenis "RCA").
  - `test_terlambat_dihitung_saat_dibaca` (batas + 1 detik -> terlambat; selesai sebelum batas -> tidak).
  - `test_rekap_urutan_baku_dan_k3_baca_saja`; `test_grading_hanya_kepala_unit_terkait`; `test_label_kpc_di_rekap`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_insiden -v 2`.
- [ ] **Step 5: Commit** `feat(proker): tenggat insiden, grading, dan rekap IKP dan K3` + footer.

### Task 4.3: Layanan validasi data PMKP 5

**Files:**
- Create: `akreditasi/proker_services/validasi.py`, `akreditasi/tests_proker_validasi.py`

**Interfaces:**
- Produces:
  - `pemicu_validasi(indikator, tahun, bulan, hari_ini=None) -> list[str]` (memakai `IndikatorMutu.definisi_diubah_at` dari TB-1): `BARU` (catatan pertama indikator dalam 3 bulan terakhir), `PERUBAHAN_DEFINISI` (`definisi_diubah_at` dalam 1 bulan terakhir), `LONJAKAN` (capaian bulan itu menyimpang > 15% relatif dari rerata 3 bulan sebelumnya; kurang dari 3 bulan sebelumnya -> tidak dinilai; rerata 0 -> lonjakan hanya bila capaian > 0).
  - `ukuran_sampel(populasi: int) -> int` = `min(populasi, max(ceil(0.10 x populasi), 30))`.
  - `akurasi(sesuai, sampel) -> float|None`; `status_dari_akurasi(a) -> str` (>= 90 `TERVALIDASI`, selain itu `PERLU_KOREKSI`).
  - `catat_validasi(indikator, tahun, bulan, *, pemicu, populasi, sesuai, validator, pengumpul, catatan='') -> ValidasiDataIndikator`: `ValidasiDitolak` bila `validator == pengumpul`, validator bukan `bisa_validasi`, atau `sesuai > sampel`; nomor `BAV-{KODE_UNIT}-{TAHUN}-{NNN}` lewat `NomorDokumenProker(jenis='BAV')` dengan `select_for_update`.
  - `status_validasi(indikator, tahun, bulan) -> str` salah satu `TERVALIDASI, TIDAK_PERLU, BELUM_DIVALIDASI, PERLU_KOREKSI, BELUM_ADA_DATA`.
  - `periode_dikunci(indikator, tahun, bulan) -> bool`.
  - `sampel_acak_rme(indikator, tahun, bulan, seed=None) -> dict` `{'seed', 'kunjungan_ids'}` (`random.Random(seed)`; seed baru dibangkitkan bila tidak diberikan).
  - `pemeriksa_data_tervalidasi(program) -> list[str]` didaftarkan via `alur.daftarkan_pemeriksa` untuk `RK_UNIT` (pesan penghalang bila ada capaian dikunci).

- [ ] **Step 1: Tes gagal** (nilai spec)
  - `test_ukuran_sampel`: populasi 100 -> 30; 1000 -> 100; 20 -> 20; 0 -> 0.
  - `test_akurasi_dan_ambang_90`: sesuai 27 dari 30 -> 90.0 `TERVALIDASI`; 26 dari 30 -> 86.67 `PERLU_KOREKSI`.
  - `test_pemicu_lonjakan_15_persen` (16% ya, 14% tidak; data < 3 bulan tidak), `test_pemicu_baru_dan_perubahan_definisi`.
  - `test_validator_tidak_boleh_pengumpul`; `test_validator_wajib_penugasan`.
  - `test_nomor_bav_berurutan` (`BAV-BANGSAL-INTERNA-2027-001`, `-002`).
  - `test_status_validasi_lima_nilai`; `test_periode_dikunci_lalu_dibuka_validasi_baru`.
  - `test_sampel_acak_seed_dicatat_dan_dapat_diulang`; `test_pemeriksa_menghalangi_ajukan_bila_ada_koreksi`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_validasi -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layanan validasi data PMKP 5` + footer.

### Task 4.4: Layar validasi, BAV PDF, grading di layar

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`
- Create: `akreditasi/proker_services/bav_pdf.py`, `templates/akreditasi/proker/tahap_validasi.html`, `akreditasi/tests_proker_views_validasi.py`

**Interfaces:**
- Produces URL: `proker_validasi_daftar` (GET `/proker/program/<pk>/validasi/`, matriks indikator x bulan), `proker_validasi_catat` (POST `.../validasi/catat/`), `proker_validasi_bav` (GET `/proker/validasi/<int:vid>/bav.pdf`), `proker_insiden_grading` (POST `/proker/insiden/<int:iid>/grading/`). `bav_pdf(validasi) -> bytes` (reportlab platypus A4).

- [ ] **Step 1: Tes gagal**
  - [RF-1] `test_validasi_dan_bav_unit_lain_403`.
  - `test_pengumpul_sama_ditolak_dengan_pesan`; `test_bav_pdf_header_dan_nomor` (`content.startswith(b'%PDF')`); [RF-5] `test_get_validasi_tidak_membuat_baris`; `test_grading_hanya_kepala`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_validasi -v 2`.
- [ ] **Step 5: Verifikasi peramban:** matriks validasi, catat validasi, unduh BAV.
- [ ] **Step 6: Commit** `feat(proker): layar validasi PMKP 5 dan berita acara validasi` + footer.

**Penutup Fase 4:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_validasi_model akreditasi.tests_proker_insiden akreditasi.tests_proker_validasi akreditasi.tests_proker_views_validasi`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 5 - Perencanaan (BSC, kegiatan, jadwal, RAB, TOR, Gantt)

Migrasi: `0079_proker_perencanaan`, `0080_rls_proker_perencanaan`.

### Task 5.1: Model SasaranBSC, KegiatanProker, ItemRAB, TorKegiatan, seed master

**Files:**
- Modify: `akreditasi/proker_models.py` (juga `BuktiProker.tor` + constraint baru)
- Create: `akreditasi/migrations/0079_proker_perencanaan.py`, `0080_rls_proker_perencanaan.py`, `akreditasi/management/commands/seed_proker_master.py`, `akreditasi/tests_proker_perencanaan_model.py`

**Interfaces:**
- Produces:
  - `SasaranBSC(perspektif KEUANGAN/PELANGGAN/PROSES_BISNIS_INTERNAL/PEMBELAJARAN_PERTUMBUHAN, kode unik, sasaran, kpi, target_teks, ep_teks, aktif)`.
  - `KegiatanProker(program FK related_name='kegiatan', urutan, perspektif, sasaran_bsc FK null, program_indikator FK null, masalah FK null, mitigasi, rincian, kelompok MUTU/IKP/MANAJEMEN_RISIKO/AUDIT_PPK_CP/DIKLAT/LAINNYA, metode RAPAT_KOORDINASI/TELUSUR_LAPANGAN/SENSUS_SIMRS/IHT/LAINNYA, jadwal_bulan JSON list 1-12, pj_teks, pj_user FK null, ep_terkait M2M StandardItem, tanpa_biaya bool False, sumber_isian JSON)`; `clean()` menolak `jadwal_bulan` berisi nilai di luar 1-12 atau duplikat.
  - `ItemRAB(kegiatan FK related_name='rab', uraian, volume Decimal, satuan, harga_satuan Decimal, kode_coa blank)` dengan properti `total = volume * harga_satuan`.
  - `TorKegiatan(kegiatan OneToOne, latar_belakang, tujuan, sasaran, metode, jadwal_teks, pj, sumber_isian)`.
  - `BuktiProker.tor` FK null; constraint `proker_bukti_satu_pemilik` diganti (RemoveConstraint lalu AddConstraint) agar mencakup `tor`.
  - Perintah `seed_proker_master` idempoten: 4 baris `SasaranBSC` dengan kode `BSC-KEU`, `BSC-PEL`, `BSC-PBI`, `BSC-PP`, teks disalin persis dari tabel Bab 4 berkas kutipan baris 181-185 (kolom `perspektif` memakai kunci enum, nama perspektif sumber ditampilkan sebagai label):

| Kode | Perspektif BSC (sumber) | `sasaran` | `kpi` | `target_teks` | `ep_teks` |
|---|---|---|---|---|---|
| BSC-KEU | 1. Keuangan / (Financial) | Optimalisasi pendapatan layanan & efisiensi biaya operasional | Cost Recovery Rate (CRR); Pertumbuhan pendapatan unit unggulan; Efisiensi realisasi anggaran vs RAB | CRR >= 105%; Tumbuh >= 12%; Realisasi <= 95% | TKRS 3 EP 1-3; TKRS 4 EP 1-2 |
| BSC-PEL | 2. Pelanggan / (Customer) | Peningkatan kepuasan, loyalitas, dan aksesibilitas pasien | Indeks Kepuasan Masyarakat (IKM); Waktu tunggu pelayanan rawat jalan; Kepuasan pasien rawat inap | IKM >= 88%; Tunggu <= 30 mnt; Rawat inap >= 90% | TKRS 5 EP 2; AKP 1 EP 1-3 |
| BSC-PBI | 3. Proses Bisnis Internal | Keunggulan mutu klinis, keselamatan pasien, & tata kelola fasilitas | Kepatuhan Clinical Pathway; Insiden Keselamatan Pasien (IKP) berat; Kelengkapan CPPT <= 24 jam; Pemeliharaan alat medis | CP >= 90%; IKP berat = 0; CPPT >= 98%; Alat = 100% | PMKP 4, 8; MRMIK 5; MFK 4 |
| BSC-PP | 4. Pembelajaran & Pertumbuhan | Penguatan kompetensi SDM, retensi staf, & transformasi digital | Staf klinis berkredensial terkini; Turnover rate perawat & dokter; Tingkat adopsi modul digital ARima | Kredensial = 100%; Turnover <= 5%; Adopsi = 100% | KPS 4, 10; MRMIK 2 EP 1-3 |

    Penyalinan memakai berkas kutipan sebagai sumber otoritatif bila ada selisih ejaan dengan tabel di atas (tanda " / " dalam sel sumber adalah pemisah baris sel, diganti "; " pada `ep_teks` dan dihapus pada nama perspektif). Perintah ini diperluas di T9.1 (instrumen survei).

- [ ] **Step 1: Tes gagal:** `test_jadwal_bulan_di_luar_1_12_ditolak`; `test_total_item_rab` (volume 3 x harga 150000 = 450000); `test_tor_satu_per_kegiatan` (ganda -> IntegrityError); `test_seed_master_idempoten_4_sasaran_teks_persis` (kode, `sasaran`, `kpi`, `target_teks`, `ep_teks` keempat baris sama dengan tabel di atas); `test_bukti_satu_pemilik_mencakup_tor`.
- [ ] **Step 2-4:** gagal -> implementasi + migrasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_perencanaan_model -v 2`; uji balik ke `0078`.
- [ ] **Step 5: Commit** `feat(proker): model BSC, kegiatan, RAB, TOR dan seed master` + footer.

### Task 5.2: Layanan kegiatan, RAB, Gantt

**Files:**
- Create: `akreditasi/proker_services/kegiatan.py`, `akreditasi/tests_proker_kegiatan.py`

**Interfaces:**
- Produces:
  - `total_rab_kegiatan(kegiatan) -> Decimal`; `total_rab_program(program) -> Decimal`; `rab_konsolidasi(program) -> list[dict]` per unit turunan (rekursif L3, L2, L1) `{unit, program, total}`.
  - `peringatan_rab(program) -> list[str]`: hanya bila `mode_anggaran == 'USULAN_RAB'`, kegiatan tanpa `ItemRAB` dan tidak `tanpa_biaya` -> peringatan (bukan penghalang). Mode `RUTIN` -> daftar kosong.
  - `matriks_gantt(program) -> list[dict]` `{kegiatan, bulan: list[bool] (12), pj}` (dipakai tabel HTML, PDF, dan docx).
  - `saran_perspektif(kegiatan) -> str|None` (hanya saran: perspektif dari `sasaran_bsc`), `imut_untuk_bsc(program)` -> `indikator_disetujui(program)`.
  - `buat_kegiatan(program, data: dict, user) -> KegiatanProker` (urutan otomatis `max+1`; hanya penyunting).
  - Pemeriksa gatekeeping `pemeriksa_rab(program) -> list[str]` TIDAK dipakai sebagai penghalang (peringatan; didaftarkan di `peringatan_ajukan`).

- [ ] **Step 1: Tes gagal:** `test_peringatan_rab_hanya_mode_usulan` (RUTIN -> `[]`; USULAN_RAB dengan kegiatan tanpa item dan `tanpa_biaya=False` -> 1 peringatan; `tanpa_biaya=True` -> 0); `test_peringatan_tidak_menghalangi_ajukan`; `test_gantt_12_kolom` (jadwal [1, 6] -> `bulan[0]` dan `bulan[5]` True, lainnya False); `test_rab_konsolidasi_l3_menjumlah_rk_unit`; `test_urutan_kegiatan_berlanjut`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_kegiatan -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layanan kegiatan, RAB, dan matriks Gantt` + footer.

### Task 5.3: Layar Tahap 7 (BSC, kegiatan, jadwal, RAB, Gantt) dan TOR

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `akreditasi/proker_services/bukti.py` (pemilik `tor`)
- Create: `templates/akreditasi/proker/tahap_kegiatan.html`, `_gantt.html`, `tor_form.html`, `akreditasi/tests_proker_views_kegiatan.py`

**Interfaces:**
- Produces URL (dasar `/proker/program/<int:pk>/`): `proker_kegiatan_tambah` (POST `kegiatan/`), `proker_kegiatan_ubah` (POST `kegiatan/<int:kid>/`), `proker_kegiatan_hapus` (POST `kegiatan/<int:kid>/hapus/`, hanya bila belum ada `PelaksanaanKegiatan`), `proker_rab_item` (POST `kegiatan/<int:kid>/rab/`), `proker_rab_hapus` (POST `rab/<int:rid>/hapus/`), `proker_mode_anggaran` (POST `anggaran/`), `proker_tor` (GET/POST `kegiatan/<int:kid>/tor/`), `proker_tor_unggah` (POST `kegiatan/<int:kid>/tor/unggah/`), `proker_tor_unduh` (GET `/proker/bukti/<int:bid>/unduh/` yang sama dengan T2.6).
- Gantt: `<table>` 12 kolom Januari-Desember dengan `<td class="pmkp-gantt-on">` terarsir pada bulan terjadwal, tanpa JS, kolom PJ; kegiatan dipilih dari master `SasaranBSC` atau diisi manual; daftar IMUT hanya yang DISETUJUI.

- [ ] **Step 1: Tes gagal:** [RF-1] `test_kegiatan_rab_tor_unit_lain_403` (termasuk `kid` dari program lain -> 404); `test_gantt_sel_terarsir_sesuai_jadwal`; `test_hanya_imut_disetujui_di_pilihan`; `test_tor_unggah_memakai_validasi_berkas` (`.exe` ditolak); `test_hapus_kegiatan_bersama_pelaksanaan_ditolak`; `test_get_tidak_membuat_baris` [RF-5].
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_kegiatan -v 2`.
- [ ] **Step 5: Verifikasi peramban:** tambah kegiatan dengan jadwal 3 bulan, tambah dua item RAB, lihat Gantt dan total RAB, buka formulir TOR (1366 px dan 768 px).
- [ ] **Step 6: Commit** `feat(proker): layar tahap 7 kegiatan, RAB, Gantt, dan TOR` + footer.

**Penutup Fase 5:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_perencanaan_model akreditasi.tests_proker_kegiatan akreditasi.tests_proker_views_kegiatan`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 6 - Pelaksanaan dan monev (Tahap 8-9)

Migrasi: `0081_proker_pelaksanaan`, `0082_rls_proker_pelaksanaan`.

### Task 6.1: Model PelaksanaanKegiatan, RapatMonev, RencanaTindakLanjut

**Files:**
- Modify: `akreditasi/proker_models.py` (juga `BuktiProker.pelaksanaan`, `BuktiProker.rapat`, `BuktiProker.salinan_ep` + constraint baru), `akreditasi/models.py` (`EvidenceFile.sumber_dihapus`, untuk T6.6)
- Create: `akreditasi/migrations/0081_proker_pelaksanaan.py`, `0082_rls_proker_pelaksanaan.py`, `akreditasi/tests_proker_pelaksanaan_model.py`

**Interfaces:**
- Produces:
  - `PelaksanaanKegiatan(kegiatan FK related_name='pelaksanaan', bulan 1-12, status DILAKUKAN/TIDAK_DILAKUKAN, alasan, tanggal Date, realisasi_biaya Decimal null, catatan, dicatat_oleh FK User, waktu)` unik `(kegiatan, bulan)`; `clean()` mewajibkan `alasan` bila TIDAK_DILAKUKAN. Properti `terlambat` dihitung (T6.3).
  - `RapatMonev(program FK, jenis BULANAN/RTM_TRIWULAN, tahun, bulan null, triwulan null, tanggal, ringkasan, keputusan)` unik `(program, jenis, tahun, bulan, triwulan)`.
  - `RencanaTindakLanjut(program FK, indikator FK null, insiden FK null, tahun, bulan, capaian Decimal null, target Decimal null, pemicu MERAH_2_BULAN/INSIDEN_KUNING_MERAH/MANUAL, akar_masalah JSON (5-Why list), rtl_capa Text, waktu_selesai Date null, pj, status TERBUKA/PROSES/SELESAI, risiko FK RisikoUnit null)`; `UniqueConstraint(program, indikator, tahun, bulan, pemicu)` dengan `condition=Q(pemicu='MERAH_2_BULAN')` (idempotensi) dan `UniqueConstraint(program, insiden, pemicu)` dengan `condition=Q(pemicu='INSIDEN_KUNING_MERAH')`.
  - `BuktiProker`: FK `pelaksanaan` dan `rapat`, constraint satu-pemilik mencakup keduanya; `salinan_ep = FK(EvidenceFile, null=True, blank=True, on_delete=SET_NULL, related_name='sumber_proker')` (salinan cerminan bukti pada EP, dipakai T6.6).
  - `EvidenceFile.sumber_dihapus = BooleanField(default=False)` (tanda "sumber dihapus" bila `BuktiProker` asalnya dihapus; migrasi `akreditasi` yang sama dengan migrasi fase ini).

- [ ] **Step 1: Tes gagal:** `test_alasan_wajib_bila_tidak_dilakukan`; `test_pelaksanaan_unik_per_bulan`; `test_rtl_merah_2_bulan_unik_per_indikator_bulan_kedua`; `test_rtl_manual_boleh_ganda`; `test_bukti_pemilik_pelaksanaan_dan_rapat`; `test_evidencefile_sumber_dihapus_bawaan_false_dan_salinan_ep_null`.
- [ ] **Step 2-4:** gagal -> implementasi + migrasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_pelaksanaan_model -v 2`; uji balik ke `0080`.
- [ ] **Step 5: Commit** `feat(proker): model pelaksanaan, rapat monev, dan RTL` + footer.

### Task 6.2: Evaluasi lampu, Merah 2 bulan berturut-turut, RTL, roll-up

**Files:**
- Create: `akreditasi/proker_services/evaluasi.py`, `akreditasi/tests_proker_evaluasi.py`

**Interfaces:**
- Consumes: `target_efektif`, `periode_dikunci`, `ProgramIndikator`, `insiden_pemicu_rtl`.
- Produces:
  - `pencapaian_persen(capaian: float, target: float, arah: str) -> float|None` rumus P8: arah `MIN`: `capaian/target x 100`; arah `MAX`: 100 bila `capaian <= target`, selain itu `target/capaian x 100`; target 0: arah `MAX` -> 100.0 bila capaian == 0 dan 0.0 bila capaian > 0; arah `MIN` -> 100.0.
  - `lampu(persen: float|None) -> str|None`: >= 100 `HIJAU`, >= 85 `KUNING`, selain itu `MERAH`; `None` -> `None`.
  - `evaluasi_periode(indikator, tahun, periode: str, nomor: int|None=None) -> dict` `{capaian, target, persen, lampu, dikunci}` (agregat ΣN/ΣD, periode `bulanan/triwulan/semester/tahunan`; periode `dikunci` tidak dievaluasi: `lampu=None`, `dikunci=True`).
  - `merah_dua_bulan(indikator, tahun) -> list[int]` bulan kedua dari tiap pasangan bulan kalender beruntun berlampu MERAH; bulan tanpa data memutus rantai.
  - `daftar_wajib_rtl(program) -> list[dict]` `{indikator, tahun, bulan, sudah_ada: bool}` (hanya membaca) termasuk insiden pemicu.
  - `buat_rtl(program, pemicu, *, indikator=None, insiden=None, bulan=None, user) -> tuple[RencanaTindakLanjut, bool]` idempoten (`get_or_create`), `AuditLog`.
  - `pemeriksa_merah_tanpa_rtl(program) -> list[str]` didaftarkan ke `alur.daftarkan_pemeriksa` untuk `RK_UNIT` (menghalangi AJUKAN hanya bila bulan Merah beruntun belum punya RTL).
  - `rollup_lampu(program) -> dict` `{HIJAU: n, KUNING: n, MERAH: n, TANPA_DATA: n}` gabungan semua program turunan (L4 -> L3 -> L2 -> L1).

- [ ] **Step 1: Tes gagal** (nilai spec P8/P9)
  - `test_ambang_lampu`: 100 -> HIJAU; 99.99 -> KUNING; 85 -> KUNING; 84.99 -> MERAH.
  - `test_pencapaian_arah_min_dan_max`: MIN capaian 90 target 100 -> 90.0; MAX capaian 3 target 4 -> 100.0; MAX capaian 5 target 4 -> 80.0.
  - [RF-2] `test_target_nol`: MAX capaian 0 -> HIJAU; MAX capaian 2 -> MERAH; MIN target 0 -> HIJAU; tanpa `ZeroDivisionError`; capaian MAX 0 dengan target > 0 -> 100.0.
  - `test_agregat_n_per_d_bukan_rerata_persen` (periode triwulan = ΣN/ΣD).
  - `test_merah_2_bulan_berturut_dan_bulan_kosong_memutus`: Mar-Apr merah -> `[4]`; Mar merah, Apr kosong, Mei merah -> `[]`.
  - `test_periode_dikunci_tidak_ikut_lampu`.
  - `test_buat_rtl_idempoten_per_indikator_bulan_kedua`; `test_insiden_kuning_merah_memicu_rtl_biru_tidak`.
  - `test_pemeriksa_merah_tanpa_rtl_menghalangi_ajukan_sampai_rtl_dibuat`; `test_rollup_lampu_l3`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_evaluasi -v 2`.
- [ ] **Step 5: Commit** `feat(proker): evaluasi lampu, RTL Merah 2 bulan, dan roll-up` + footer.

### Task 6.3: Pelaksanaan, tenggat realisasi, UANG, pengingat rapat

**Files:**
- Create: `akreditasi/proker_services/pelaksanaan.py`, `akreditasi/tests_proker_pelaksanaan.py`

**Interfaces:**
- Produces:
  - `terlambat(tahun: int, bulan: int, dicatat_pada: date) -> bool`: tepat waktu bila `dicatat_pada <= tanggal 5 bulan M+1` (Desember -> 5 Januari tahun berikut).
  - `catat_pelaksanaan(kegiatan, bulan, status, user, *, alasan='', tanggal=None, realisasi_biaya=None, catatan='') -> PelaksanaanKegiatan`: hanya bulan ada di `jadwal_bulan`; `bisa_catat`; `ValidationError` bila TIDAK_DILAKUKAN tanpa alasan; bulan di luar jadwal ditolak.
  - `status_uang(pelaksanaan) -> dict` `{'UNDANGAN': bool, 'ABSENSI': bool, 'MATERI': bool, 'NOTULEN': bool, 'lengkap': bool}` dari `BuktiProker` pemilik.
  - `ringkasan_uang(program) -> dict` jumlah DILAKUKAN dengan UANG lengkap vs total DILAKUKAN.
  - `perlu_rapat_bulanan(program, hari_ini) -> bool`: True bila `hari_ini.day > 5` dan belum ada `RapatMonev` BULANAN untuk bulan M-1 (pengingat "Rapat bulanan belum dicatat").
  - `catat_rapat(program, jenis, tahun, periode, tanggal, ringkasan, keputusan, user) -> RapatMonev`.

- [ ] **Step 1: Tes gagal**
  - `test_tenggat_tanggal_5`: realisasi Januari dicatat 5 Februari -> `terlambat False`; 6 Februari -> `True`; Desember dicatat 5 Januari tahun berikut -> `False`.
  - `test_tidak_dilakukan_wajib_alasan`; `test_bulan_di_luar_jadwal_ditolak`.
  - `test_uang_lengkap_butuh_4_jenis` (3 jenis -> `lengkap False`; Laporan/Lainnya tidak dihitung).
  - `test_pengingat_rapat_setelah_tanggal_5`: tanggal 5 -> False; tanggal 6 tanpa rapat -> True; dengan rapat -> False.
  - `test_rtm_per_triwulan_unik`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_pelaksanaan -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layanan pelaksanaan, UANG, dan rapat monev` + footer.

### Task 6.4: Layar Tahap 8-9 (pelaksanaan, monev, RTL)

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`
- Create: `templates/akreditasi/proker/tahap_pelaksanaan.html`, `tahap_monev.html`, `_lampu.html`, `akreditasi/tests_proker_views_monev.py`

**Interfaces:**
- Produces URL (dasar `/proker/program/<int:pk>/`): `proker_pelaksanaan_catat` (POST `pelaksanaan/`), `proker_pelaksanaan_bukti` (POST `pelaksanaan/<int:plid>/bukti/`), `proker_rapat_catat` (POST `rapat/`), `proker_monev` (GET `monev/`, lampu per periode dan baris "Wajib RTL"), `proker_rtl_buat` (POST `monev/rtl/`, tombol "Buat RTL"), `proker_rtl_ubah` (POST `rtl/<int:rid>/`), rapat RTM (bagian `proker_rapat_catat` dengan `jenis=RTM_TRIWULAN`).
- Lencana lampu memakai teks ("Hijau 105%") dan kelas `.pmkp-lampu-*`, tidak hanya warna.

- [ ] **Step 1: Tes gagal**
  - [RF-5] `test_get_monev_tidak_membuat_rtl`: indikator Merah 2 bulan; GET `proker_monev` berkali-kali -> `RencanaTindakLanjut.count() == 0` dan halaman memuat "Wajib RTL"; POST `proker_rtl_buat` dua kali -> tetap 1 baris.
  - [RF-1] `test_pelaksanaan_rtl_bukti_unit_lain_403` (termasuk `plid` dan `rid` program lain).
  - `test_pencatat_tanpa_hak_403`; `test_lampu_dengan_teks_persen`; `test_roll_up_tampil_di_program_l3`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_monev -v 2`.
- [ ] **Step 5: Verifikasi peramban:** catat pelaksanaan lalu unggah 4 bukti UANG, buka layar monev, klik "Buat RTL", cek tidak ada galat konsol.
- [ ] **Step 6: Commit** `feat(proker): layar tahap 8-9 pelaksanaan, monev, dan RTL` + footer.

### Task 6.5: Laporan kegiatan PDF per pelaksanaan

**Files:**
- Create: `akreditasi/proker_services/laporan_kegiatan_pdf.py`, `akreditasi/tests_proker_laporan_kegiatan.py`
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`

**Interfaces:**
- Produces: `laporan_kegiatan_pdf(pelaksanaan) -> bytes` (A4 portrait, reportlab platypus: judul kegiatan, program dan nomor, bulan, status, alasan atau realisasi biaya, daftar bukti UANG dengan nama berkas); URL `proker_pelaksanaan_pdf` (GET `/proker/pelaksanaan/<int:plid>/laporan.pdf`, `Content-Disposition: inline`).

- [ ] **Step 1: Tes gagal:** `test_pdf_header_dan_isi` (`startswith(b'%PDF')`); [RF-1] `test_pdf_unit_lain_403`; `test_pdf_tidak_dilakukan_memuat_alasan` (teks diekstrak dari konten PDF yang di-decode atau melalui fungsi pembangun daftar baris yang dites langsung).
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_laporan_kegiatan -v 2`.
- [ ] **Step 5: Commit** `feat(proker): laporan kegiatan PDF per pelaksanaan` + footer.

### Task 6.6: Pencerminan BuktiProker ke EvidenceFile (bukti tampil di halaman EP)

**Files:**
- Modify: `akreditasi/proker_services/bukti.py`, `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/ep_detail.html` (lencana "sumber dihapus" pada daftar `req.files`, baris ~163-168)
- Create: `templates/akreditasi/proker/bukti_pilih_requirement.html`, `akreditasi/tests_proker_bukti_ep.py`

**Interfaces:**
- Consumes: `BuktiProker.ep_terkait`, `BuktiProker.salinan_ep`, `EvidenceFile.sumber_dihapus` (T6.1), `bukti.bisa_akses_bukti` (T2.1), `akreditasi.views._can_modify_ep(user, standard_item)`, pola `views.link_existing_doc` dan `pusat_berkas.tautkan_ke_requirement` (R8).
- Produces (di `bukti.py`):
  - `PilihRequirement(Exception)` dengan atribut `pilihan: list[EvidenceReq]` (EP punya lebih dari satu `EvidenceReq` dan pengguna belum memilih).
  - `cerminkan_bukti(bukti, ep: StandardItem, user, requirement: EvidenceReq | None = None) -> EvidenceFile`: wajib lolos `bisa_akses_bukti` dan `_can_modify_ep` (selain itu `PermissionDenied`). `EvidenceReq` dari `ep.evidence_reqs`: tepat satu -> dipilih otomatis; lebih dari satu dan `requirement is None` -> `PilihRequirement`; `requirement` yang bukan milik `ep` -> `BuktiDitolak`; nol -> `BuktiDitolak('EP belum memiliki kebutuhan bukti')`. Salinan dibuat tanpa unggah ulang: `EvidenceFile(requirement=..., file_url=bukti.file_url, file_name=bukti.nama, file_size=<ukuran terformat teks seperti upload_bukti_ajax>, status='VALID')`; bila bukti bersifat lokal (tanpa `file_url`) `file.name = bukti.path` (path penyimpanan yang sama). Menyetel `bukti.ep_terkait = ep` dan `bukti.salinan_ep = salinan`, `AuditLog(aksi='UPLOAD', model_name='EvidenceFile')`. Idempoten: pemanggilan ulang dengan EP dan requirement yang sama mengembalikan salinan yang ada tanpa baris baru; EP berbeda dari yang sudah dicerminkan -> `BuktiDitolak` (lepas tautan lebih dulu lewat halaman EP).
  - `hapus_bukti(bukti, user) -> None`: hanya yang berhak mencatat pada pemilik bukti; bila `bukti.salinan_ep` ada, salinan itu TIDAK dihapus dan diberi `sumber_dihapus=True`; berkas di penyimpanan tidak dihapus selama ada salinan; `AuditLog(aksi='DELETE')`.
- Formulir unggah bukti (`proker_bukti_unggah` T2.6 dan `proker_pelaksanaan_bukti` T6.4) memiliki isian EP opsional; bila terisi, view memanggil `cerminkan_bukti` setelah `unggah_bukti` (sebelum T6.6 EP hanya disimpan sebagai `BuktiProker.ep_terkait`, tanpa salinan).
- URL (namespace `akreditasi`): `proker_bukti_ep` (POST `/proker/bukti/<int:bid>/ep/`, field `ep`, `requirement` opsional; bila `PilihRequirement`, merender `bukti_pilih_requirement.html` dengan status 200 berisi pilihan `EvidenceReq` dan formulir POST ulang), `proker_bukti_hapus` (POST `/proker/bukti/<int:bid>/hapus/`).

- [ ] **Step 1: Tes gagal** (`tests_proker_bukti_ep.py`; patch `upload_to_supabase_storage` agar terdeteksi bila terpanggil)
  - `test_cermin_satu_requirement_dipilih_otomatis`: EP dengan satu `EvidenceReq` -> `EvidenceFile.requirement` terisi otomatis, `file_url` dan `file_name` sama dengan bukti, `upload_to_supabase_storage` tidak terpanggil, salinan tampil di `ep.evidence_reqs.first().files`.
  - `test_cermin_banyak_requirement_wajib_pilih`: EP dengan dua `EvidenceReq`, tanpa `requirement` -> `PilihRequirement` dan tidak ada `EvidenceFile` baru; POST view tanpa `requirement` -> 200 dengan dua pilihan; dengan `requirement` valid -> salinan dibuat pada requirement itu; requirement milik EP lain -> `BuktiDitolak`.
  - `test_cermin_idempoten_dan_ganti_ep_ditolak`.
  - `test_hapus_bukti_salinan_tetap_dan_ditandai`: `hapus_bukti` -> `BuktiProker` hilang, `EvidenceFile` salinan masih ada dengan `sumber_dihapus is True` dan `requirement` tetap, penyimpanan tidak dihapus.
  - `test_ep_tanpa_requirement_ditolak`; `test_unggah_dengan_ep_langsung_tercermin` (POST `proker_pelaksanaan_bukti` dengan `ep` terisi -> satu `BuktiProker` dan satu `EvidenceFile`).
  - [RF-1] `test_cermin_dan_hapus_bukti_unit_lain_403` (pengguna unit A pada bukti program unit B -> 403, tidak ada salinan; EP di luar cakupan `_can_modify_ep` -> 403).
  - [RF-5] `test_get_tidak_membuat_salinan` (GET ke dua rute -> 405 dan tidak ada baris baru).
  - `test_halaman_ep_menampilkan_lencana_sumber_dihapus` (render `ep_detail` memuat "sumber dihapus").
- [ ] **Step 2-4:** gagal -> implementasi (satu `transaction.atomic()` untuk salinan, `ep_terkait`, dan `salinan_ep`) -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_bukti_ep -v 2`; regresi cepat modul EP yang ada (`akreditasi.tests_pusat_berkas` dan tes `link_existing_doc`).
- [ ] **Step 5: Commit** `feat(proker): cerminkan bukti proker ke EvidenceFile pada EP` + footer.

**Penutup Fase 6:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_pelaksanaan_model akreditasi.tests_proker_evaluasi akreditasi.tests_proker_pelaksanaan akreditasi.tests_proker_views_monev akreditasi.tests_proker_laporan_kegiatan akreditasi.tests_proker_bukti_ep`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 7 - Analisis (statistik, benchmarking, kinerja, dasbor kapasitas)

Migrasi: `0083_proker_benchmark`, `0084_rls_proker_benchmark`.

### Task 7.1: Statistik (run chart, p-chart, histogram, Pareto)

**Files:**
- Create: `akreditasi/proker_services/statistik.py`, `akreditasi/tests_proker_statistik.py`

**Interfaces:**
- Produces:
  - `run_chart(nilai: list[float|None]) -> dict` `{'median': float|None, 'shift': list[int], 'trend': list[int]}` (indeks bulan). Algoritma IHI: median dari nilai tidak-None; titik tepat pada median diabaikan untuk shift; shift = >= 6 titik berurutan (setelah membuang titik pada median) di satu sisi median; trend = >= 5 titik berurutan naik atau turun (nilai sama memutus); `None` memutus rantai. Mengembalikan indeks semua titik yang termasuk deretan.
  - `p_chart(n: list[float|None], d: list[float|None]) -> dict` `{'pbar', 'p': list, 'ucl': list, 'lcl': list, 'di_luar': list[int]}`: `pbar = ΣN/ΣD`; `p_i = N_i/D_i`; batas `pbar ± 3*sqrt(pbar*(1-pbar)/D_i)` dipotong ke [0, 1]; titik dengan `D_i` kosong atau 0 -> `p`, `ucl`, `lcl` bernilai `None` dan tidak dihitung "di luar"; bila ΣD = 0 -> `pbar=None` dan semua `None`.
  - `histogram(nilai: list[float], kelas=10) -> dict` `{'batas': list, 'jumlah': list}` (rentang min-max dibagi sama lebar; semua nilai sama -> satu kelas berisi semuanya, tanpa pembagian nol).
  - `pareto(pasangan: list[tuple[str, int]]) -> list[dict]` `{label, jumlah, kumulatif_persen}` urut turun, kumulatif akhir 100.0; total 0 -> `[]`.
  - `data_indikator_komparasi_histogram(indikator_nama, tahun)` memakai capaian bulanan semua unit (query langsung `CatatanIndikator`); disparitas antar-unit memakai view `api_indikator_komparasi_unit` yang ada (tidak diduplikasi); `disparitas_shift(unit, tahun)` mengembalikan data dari `DataUnitTahunan.manual['pasien_per_shift']` atau `{'tersedia': False, 'pesan': 'data shift tidak tersedia'}`.

- [ ] **Step 1: Tes gagal**
  - `test_run_chart_shift_6_titik`: median 5; deret 6,7,8,9,10,11 (6 titik di atas) -> shift berisi 6 indeks; 5 titik -> kosong; titik tepat 5 diabaikan (tidak memutus dan tidak dihitung).
  - `test_run_chart_trend_5_titik`: 1,2,3,4,5 -> trend 5 indeks; 1,2,3,4,4 -> kosong.
  - `test_p_chart_rumus`: N=[8,9,10], D=[10,10,10] -> pbar 0.9; UCL titik 1 = min(1, 0.9 + 3*sqrt(0.9*0.1/10)) = 1.0; LCL = 0.9 - 0.2846 = 0.6154 (toleransi 0.001).
  - [RF-2] `test_p_chart_d_nol`: D=[10,0,10] -> titik kedua `None` tanpa galat; semua D nol -> `pbar is None`; `test_p_chart_pbar_0_dan_1` (batas = 0 lebar, tanpa galat).
  - `test_titik_di_luar_batas_ditandai`.
  - `test_histogram_10_kelas_dan_nilai_sama`; `test_pareto_kumulatif_100`; `test_pareto_kosong`.
  - `test_disparitas_shift_tidak_tersedia`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_statistik -v 2`.
- [ ] **Step 5: Commit** `feat(proker): statistik run chart, p-chart, histogram, dan Pareto` + footer.

### Task 7.2: Benchmarking empat metode dan analisis efisiensi

**Files:**
- Modify: `akreditasi/proker_models.py` (model `BenchmarkIndikator`)
- Create: `akreditasi/proker_services/benchmark.py`, `akreditasi/migrations/0083_proker_benchmark.py`, `0084_rls_proker_benchmark.py`, `akreditasi/tests_proker_benchmark.py`

**Interfaces:**
- Produces:
  - `BenchmarkIndikator(indikator FK, tahun, metode INTERNAL/RS_SETARA/NASIONAL/PRAKTIK_TERBAIK, nilai Decimal null, sumber Text blank, label_anonim CharField blank ("RS Pembanding A"/"B"), catatan Text blank, sumber_isian JSON {})` (R9; tanpa FK program, sehingga satu baris berlaku untuk semua program yang memakai indikator itu pada tahun itu).
  - `benchmark_indikator(indikator, tahun) -> dict` empat kunci: `tren_internal` (`{rerata_ini, rerata_lalu, selisih}` dari `agregat_capaian`, dihitung bukan disimpan; tahun lalu tanpa data -> `None`; baris `metode=INTERNAL` bila ada hanya menambah catatan), `rs_setara` (daftar `BenchmarkIndikator` `metode=RS_SETARA` tahun itu, ditampilkan dengan `label_anonim`), `standar` (baris `metode=NASIONAL` bila ada; bila tidak ada dan `jenis_standar == 'INM'` otomatis `target_nilai`, selain itu `None`), `praktik_terbaik` (baris `metode=PRAKTIK_TERBAIK`: `catatan` dan `sumber`).
  - `efisiensi_kegiatan(kegiatan) -> dict` `{'rab': Decimal, 'realisasi': Decimal, 'rasio': float|None, 'capaian_sebelum': float|None, 'capaian_sesudah': float|None}`; `rasio = realisasi/rab` (RAB 0 -> `None`); capaian sebelum dan sesudah = agregat indikator tertaut sebelum bulan terjadwal pertama dan sesudah bulan terjadwal terakhir (tanpa data -> `None`).

- [ ] **Step 1: Tes gagal:** `test_tren_internal_tahun_lalu_kosong_none`; `test_standar_otomatis_hanya_inm`; [RF-2] `test_rasio_rab_nol_none`; `test_efisiensi_rasio` (realisasi 450000 dari RAB 500000 -> 0.9); `test_label_anonim_tidak_memuat_nama_rs`; `test_benchmark_per_indikator_tahun_tanpa_program` (dua program yang memakai indikator sama melihat baris yang sama); `test_empat_metode_tersedia` (INTERNAL, RS_SETARA, NASIONAL, PRAKTIK_TERBAIK).
- [ ] **Step 2-4:** gagal -> implementasi + migrasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_benchmark -v 2`; uji balik ke `0082`.
- [ ] **Step 5: Commit** `feat(proker): benchmarking empat metode dan analisis efisiensi` + footer.

### Task 7.3: Kinerja unit dan bidang (Tahap 10)

**Files:**
- Create: `akreditasi/proker_services/kinerja.py`, `akreditasi/tests_proker_kinerja.py`

**Interfaces:**
- Produces:
  - `BOBOT = {'indikator': 40, 'kegiatan': 30, 'insiden': 15, 'uang': 15}`; `kategori(skor: float) -> str`: 0-50 `BURUK` (merah), 51-85 `BAIK` (hijau), 86-100 `SANGAT_BAIK` (biru); nilai pecahan di antara 50 dan 51 digolongkan `BURUK` bila `<= 50`, `BAIK` bila `> 50` dan `<= 85`, `SANGAT_BAIK` bila `> 85`.
  - Komponen (masing-masing 0-100 atau `None` bila tanpa data): `komp_indikator(program)` rerata `min(100, pencapaian%)` IMUT DISETUJUI; `komp_kegiatan(program, hari_ini)` bulan DILAKUKAN / bulan terjadwal yang sudah lewat; `komp_insiden(unit, tahun)` rerata (ketepatan lapor <= 48 jam dan ketepatan investigasi; yang tidak dapat dinilai dikeluarkan); `komp_uang(program)` DILAKUKAN dengan UANG lengkap / total DILAKUKAN.
  - `skor_kinerja(program, hari_ini=None) -> dict` `{'skor': float|None, 'kategori', 'komponen': {...}, 'bobot_terpakai': {...}}`: komponen `None` dikeluarkan dan bobot sisa dinormalkan ke 100; semua `None` -> `skor None` dan kategori `None`.
  - `skor_rollup(program) -> dict` rerata skor unit turunan (L3, L2, L1), turunan tanpa skor diabaikan.

- [ ] **Step 1: Tes gagal** (nilai spec)
  - `test_bobot_40_30_15_15_jumlah_100`.
  - `test_skor_semua_komponen`: indikator 80, kegiatan 100, insiden 100, uang 50 -> 0.4x80 + 0.3x100 + 0.15x100 + 0.15x50 = 84.5 -> `BAIK`.
  - [RF-2] `test_komponen_tanpa_data_dikeluarkan_dan_dinormalkan`: indikator `None`, kegiatan 100, insiden 100, uang 100 -> 100.0 (bobot 60 dinormalkan); semua `None` -> `skor None` tanpa pembagian nol.
  - `test_batas_kategori`: 50 -> BURUK, 51 -> BAIK, 85 -> BAIK, 86 -> SANGAT_BAIK.
  - `test_indikator_dibatasi_100` (pencapaian 120 dihitung 100); `test_rollup_rerata_turunan`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_kinerja -v 2`.
- [ ] **Step 5: Commit** `feat(proker): penilaian kinerja unit dan bidang` + footer.

### Task 7.4: Layar analisis (Tahap 3), kinerja (Tahap 10), dan dasbor kapasitas

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`
- Create: `templates/akreditasi/proker/tahap_analisis.html`, `tahap_kinerja.html`, `kapasitas_dasbor.html`, `static/js/proker_grafik.js`, `akreditasi/tests_proker_views_analisis.py`

**Interfaces:**
- Produces URL: `proker_analisis` (GET `/proker/program/<pk>/analisis/`, Tahap 3, `indikator` query: run chart, p-chart, histogram, Pareto insiden/masalah, benchmarking, efisiensi), `proker_benchmark_simpan` (POST `.../analisis/benchmark/`, isian `indikator`, `tahun`, `metode`, `nilai`, `sumber`, `label_anonim`, `catatan`), `proker_kinerja` (GET `.../kinerja/`, Tahap 10), `proker_kapasitas` (GET `/proker/unit/<int:uid>/kapasitas/?tahun=`), `proker_api_grafik` (GET JSON `/proker/program/<pk>/api/grafik/?indikator=<id>&jenis=run|p|hist|pareto`).
- Grafik Chart.js dari CDN (`chart.js@4`, meniru `_dashboard_charts_js.html`); data lewat JSON; setiap grafik memiliki tabel alternatif di bawahnya (aksesibilitas). Nilai `None` diberi label "Tidak tersedia", bukan 0. Pita ideal Depkes tampil sebagai acuan (BOR 60-85, AvLOS 6-9, TOI 1-3, BTO 40-50 per tahun).

- [ ] **Step 1: Tes gagal:** [RF-1] `test_analisis_kinerja_kapasitas_unit_lain_403` (termasuk `uid` unit B); `test_api_grafik_p_chart_d_nol_tidak_500` [RF-2]; `test_kapasitas_tt_nol_menampilkan_tidak_tersedia_bukan_0`; [RF-5] `test_get_analisis_tidak_menulis`; `test_kinerja_menampilkan_kategori_dan_bobot_terpakai`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_analisis -v 2`.
- [ ] **Step 5: Verifikasi peramban:** grafik run chart, p-chart, Pareto tampil tanpa galat konsol; dasbor kapasitas pada unit tanpa bed menampilkan "Tidak tersedia"; 1366 px dan 768 px.
- [ ] **Step 6: Commit** `feat(proker): layar analisis, kinerja, dan dasbor kapasitas` + footer.

**Penutup Fase 7:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_statistik akreditasi.tests_proker_benchmark akreditasi.tests_proker_kinerja akreditasi.tests_proker_views_analisis`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 8 - Keluaran (dokumen, laporan triwulan, ekspor)

Tanpa migrasi. Dependensi baru: `python-docx` (dipin di `requirements.txt`).

### Task 8.1: Struktur dokumen netral `susun_dokumen` (11 Bab)

**Files:**
- Create: `akreditasi/proker_services/dokumen.py`, `akreditasi/tests_proker_dokumen.py`

**Interfaces:**
- Produces (dataclass di `dokumen.py`): `Paragraf(teks: str)`, `Tabel(kepala: list[str], baris: list[list[str]], lebar: list[float]|None=None)`, `TandaTangan(peran: str, nama: str)`, `Bagian(judul: str, blok: list)`, `Dokumen(judul: str, nomor: str, kop: dict, bagian: list[Bagian])`.
  - `susun_dokumen(program) -> Dokumen`: untuk `PRG_RS/PRG_BID/PRG_INST` menghasilkan Kop dan identitas regulasi, lalu Bab I-XI mengikuti tabel pemetaan Bab 5 berkas kutipan baris 195-207; judul bab disimpan sebagai konstanta `BAB_11` (12 entri di bawah, disalin persis) dan kolom "Mekanisme Otomasi" sumber menjadi aturan isi tiap bab. Isi bab diambil dari isian program (`pendahuluan`, `latar_belakang`, `tujuan_umum`, `tujuan_khusus`, `cara_melaksanakan`, `evaluasi_pelaporan`, `pencatatan_pelaporan`, `penutup`), tabel kegiatan, Gantt (`matriks_gantt`), RAB, IMUT beserta target TW, dan rekap insiden. Bab tanpa isi ditulis `Paragraf('Belum diisi')`, tidak dikarang. Bab XI memuat `TandaTangan` drafter, reviewer L3, reviewer L2, dan Direktur Utama (tanpa komite).
  - `BAB_11` (konstanta di `dokumen.py`, urutan dan judul persis berkas kutipan baris 196-207; kolom 2 sumber berisi nama tabel rancangan dan digantikan oleh sumber plan pada kolom kanan; kolom 3 disalin persis sebagai aturan otomasi):

| Judul bagian (`BAB_11`) | Sumber isi di plan | Mekanisme otomasi (baris sumber) |
|---|---|---|
| Kop Surat & Identitas Regulasi | profil RS (`RumahSakitProfile`), `program.nomor` | Penomoran otomatis sesuai level (PRG-RS / PRG-INST / RK-UNIT) dan tahun anggaran. |
| Bab I. Pendahuluan | `pendahuluan`, profil kapasitas (`kapasitas_unit`), tujuan induk | Menarik profil kapasitas unit dan keterkaitan Renstra RS Monsiska secara otomatis. |
| Bab II. Latar Belakang | `latar_belakang`, `rekap_insiden`, indikator di bawah target | Menyisipkan otomatis statistik rekapitulasi insiden tahun lalu (tren bulanan, grading, status RCA) & capaian indikator di bawah target. |
| Bab III. Tujuan Umum & Khusus | `tujuan_umum`, `tujuan_khusus`, target IMUT | Merumuskan tujuan makro (Level 1/2) dan target SMART kuantitatif (lapor <= 2x24 jam, RCA <= 45 hari). |
| Bab IV. Kegiatan Pokok & Rincian | `KegiatanProker` per `kelompok`, `ep_terkait` | Mengelompokkan kegiatan pokok (Mutu, IKP, Manajemen Risiko/FMEA, Audit PPK/CP, Diklat) yang tertaut ke EP STARKES. |
| Bab V. Cara Melaksanakan Kegiatan | `cara_melaksanakan`, `KegiatanProker.metode` | Menghasilkan narasi metode eksekusi standar beserta frekuensi pelaksanaannya. |
| Bab VI. Sasaran | IMUT disetujui dengan `TargetIndikator` | Menyusun tabel matriks kegiatan pokok vs target terukur tahun berjalan. |
| Bab VII. Jadwal Pelaksanaan (12 Bln) | `matriks_gantt` | Merender tabel Gantt Chart 12 bulan (Januari-Desember) lengkap dengan kolom PJ struktural. |
| Bab VIII. Rencana Anggaran Biaya | `mode_anggaran`, `ItemRAB` | Mendukung mode 'Tanpa Biaya Tambahan (Rutin)' atau menghitung otomatis rincian RAB unit. |
| Bab IX. Evaluasi & Pelaporan | `evaluasi_pelaporan` | Menetapkan jadwal evaluasi bulanan (tgl 5) dan triwulanan (RTM) berjenjang ke Direktur Utama. |
| Bab X. Pencatatan & Pelaporan | `pencatatan_pelaporan`, formulir UANG | Menghubungkan setiap kegiatan dengan formulir digital ARima dan bukti UANG (Undangan, Absensi, Materi, Notulensi). |
| Bab XI. Penutup & Pengesahan | `penutup`, empat `TandaTangan` | Menampilkan blok tanda tangan berjenjang tanpa komite hingga penetapan resmi oleh Direktur Utama. |

  - `susun_lembar_rk_unit(program) -> Dokumen`: tiga blok (A data tervalidasi dan rekap insiden, B prioritas USG dan IMUT dengan target TW, C kegiatan, jadwal 12 bulan, dan opsi anggaran) plus lampiran matriks (kegiatan, RAB, Gantt, EP). Dipasang di T8.4.

- [ ] **Step 1: Tes gagal:** `test_prg_inst_memuat_11_bab_berurutan` (judul bagian sama persis dengan `BAB_11`: kop lalu "Bab I. Pendahuluan" sampai "Bab XI. Penutup & Pengesahan"); `test_bab_kosong_belum_diisi` (isian kosong -> persis "Belum diisi"); `test_bab_xi_empat_tanda_tangan_tanpa_komite` (peran: drafter, reviewer L3, reviewer L2, Direktur Utama; tidak ada kata "Komite"); `test_tabel_gantt_12_kolom_bulan`; `test_nomor_dokumen_di_kop`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_dokumen -v 2`.
- [ ] **Step 5: Commit** `feat(proker): struktur dokumen netral Program Kerja 11 Bab` + footer.

### Task 8.2: Render PDF (reportlab)

**Files:**
- Create: `akreditasi/proker_services/render_pdf.py`, `akreditasi/tests_proker_render_pdf.py`

**Interfaces:**
- Produces: `render_pdf(dok: Dokumen, orientasi: str = 'portrait') -> bytes` (A4; platypus `SimpleDocTemplate`, `Paragraph`, `Table` dengan `repeatRows=1`, nomor halaman di kaki; mengikuti pola `mutu_laporan._laporan_pdf`; seluruh teks di-escape sebelum masuk `Paragraph` agar markup `<` tidak merusak PDF; Gantt terarsir navy `#1E3A5F`).

- [ ] **Step 1: Tes gagal:** `test_pdf_header_dan_non_kosong` (`startswith(b'%PDF')`, `len > 2000`); `test_teks_berisi_kurung_sudut_tidak_error` (isian `<b>x</b> & <script>`); `test_dokumen_tanpa_bab_terisi_tetap_render`; `test_tabel_panjang_banyak_halaman` (200 baris -> render tanpa galat).
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_render_pdf -v 2`.
- [ ] **Step 5: Commit** `feat(proker): render PDF dokumen Program Kerja` + footer.

### Task 8.3: Render .docx (python-docx)

**Files:**
- Modify: `requirements.txt` (tambah `python-docx==<versi stabil terbaru saat eksekusi>` dengan komentar singkat)
- Create: `akreditasi/proker_services/render_docx.py`, `akreditasi/tests_proker_render_docx.py`

**Interfaces:**
- Produces: `render_docx(dok: Dokumen) -> bytes` (judul, heading per bagian, tabel bergaris, Gantt dengan sel diarsir lewat properti `shd`, blok tanda tangan sebagai tabel 4 kolom); `render_tor_docx(kegiatan) -> bytes` (tujuh isian TOR P19).

- [ ] **Step 1: Tes gagal:** `test_docx_dapat_dibuka_ulang` (`docx.Document(io.BytesIO(bytes))`; jumlah heading level 1 sama dengan jumlah bagian); `test_tabel_gantt_12_kolom_plus_kolom_pj`; `test_teks_script_tersimpan_sebagai_teks` (paragraf berisi `<script>`); `test_render_tor_docx_memuat_7_isian`.
- [ ] **Step 2-4:** instal `pip install python-docx` lokal, gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_render_docx -v 2`; pastikan `build.sh` memasang dari `requirements.txt` (tanpa perubahan lain).
- [ ] **Step 5: Commit** `feat(proker): render docx dokumen Program Kerja dan TOR` + footer.

### Task 8.4: Lembar RK-UNIT, laporan triwulan, ekspor .xlsx

**Files:**
- Modify: `akreditasi/proker_services/dokumen.py` (isi `susun_lembar_rk_unit`, tambah `susun_laporan_triwulan`)
- Create: `akreditasi/proker_services/ekspor_xlsx.py`, `akreditasi/tests_proker_keluaran.py`

**Interfaces:**
- Produces:
  - `susun_laporan_triwulan(program, triwulan: int) -> Dokumen`: lampu indikator per TW (`evaluasi_periode`), realisasi kegiatan, status RTL, rekap insiden (bahan RTM).
  - `ekspor_xlsx.rab_xlsx(program, konsolidasi: bool = False) -> bytes` (openpyxl; kolom: kegiatan, uraian, volume, satuan, harga satuan, total, kode COA; baris total; konsolidasi per L3/L2/L1 dengan sheet ringkasan) dan `renop_xlsx(program) -> bytes` (matriks kegiatan x 12 bulan, penanda "X" pada bulan terjadwal). Sel yang awalnya berawalan `=`, `+`, `-`, `@` diberi awalan `'` (cegah formula injection).

- [ ] **Step 1: Tes gagal:** `test_lembar_rk_unit_tiga_blok_dan_lampiran` (judul "A", "B", "C" dan bagian "Lampiran"); `test_laporan_triwulan_lampu_dan_rtl`; `test_rab_xlsx_total` (3 x 150000 = 450000 pada sel total; buka dengan `openpyxl.load_workbook`); `test_xlsx_formula_injection_dinetralkan` (uraian `=HYPERLINK(...)` tersimpan sebagai teks); `test_renop_xlsx_penanda_bulan`; `test_rab_konsolidasi_sheet_per_unit`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_keluaran -v 2`.
- [ ] **Step 5: Commit** `feat(proker): lembar RK-UNIT, laporan triwulan, dan ekspor xlsx` + footer.

### Task 8.5: Rute unduh dokumen

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `templates/akreditasi/proker/_bilah_aksi.html`
- Create: `akreditasi/tests_proker_views_unduh.py`

**Interfaces:**
- Produces URL (dasar `/proker/program/<int:pk>/`): `proker_unduh_pdf` (GET `dokumen.pdf`), `proker_unduh_docx` (GET `dokumen.docx`), `proker_unduh_rab` (GET `rab.xlsx`, `?konsolidasi=1`), `proker_unduh_renop` (GET `renop.xlsx`), `proker_unduh_triwulan` (GET `triwulan/<int:tw>.pdf`), dan `proker_unduh_tor` (GET `/proker/kegiatan/<int:kid>/tor.docx`). RK_UNIT memakai `susun_lembar_rk_unit`, jenis lain `susun_dokumen`. Semua `never_cache`, `Content-Disposition: attachment` dengan nama berkas dari `nomor` yang sudah `sanitize_filename`.

- [ ] **Step 1: Tes gagal:** [RF-1] `test_unduh_unit_lain_403` (semua enam rute, termasuk TOR kegiatan program unit B); `test_content_type_dan_nama_berkas_aman` (nomor berisi `/Rev.1` -> nama berkas tanpa `/`); `test_tw_di_luar_1_4_404`; `test_unduh_tidak_mengubah_data` [RF-5]; `test_asesor_boleh_unduh`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_unduh -v 2`.
- [ ] **Step 5: Verifikasi peramban:** unduh PDF dan docx 11 Bab serta Lembar RK-UNIT; buka dokumen, pastikan "Belum diisi" pada bab kosong dan Gantt terbaca.
- [ ] **Step 6: Commit** `feat(proker): rute unduh dokumen PDF, docx, dan xlsx` + footer.

**Penutup Fase 8:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_dokumen akreditasi.tests_proker_render_pdf akreditasi.tests_proker_render_docx akreditasi.tests_proker_keluaran akreditasi.tests_proker_views_unduh`; regresi penuh berurutan.

---

# FASE 9 - Survei kepuasan dan bantuan AI

Migrasi: `0085_proker_survei`, `0086_rls_proker_survei`.

### Task 9.1: Model survei dan seed instrumen

**Files:**
- Modify: `akreditasi/proker_models.py`, `akreditasi/management/commands/seed_proker_master.py`
- Create: `akreditasi/migrations/0085_proker_survei.py`, `0086_rls_proker_survei.py`, `akreditasi/tests_proker_survei_model.py`

**Interfaces:**
- Produces:
  - `InstrumenSurvei(kode unik, judul, jenis ('RANAP'), aktif)`; `ButirSurvei(instrumen FK related_name='butir', kode ('D1'..'T4'), variabel ('D','P','G','F','T'), teks, urutan, label_skala JSON list 5 label)`.
  - `TautanSurvei(unit FK, instrumen FK, token CharField(64) unik, aktif bool True, dibuat_at, dibuat_oleh)`; `ResponSurvei(unit FK, instrumen FK, tautan FK null, mode PUBLIK/PETUGAS, no_rm blank (hanya mode PETUGAS), identitas JSON, saran_1 (max 1000), saran_2 (max 1000), ip_hash CharField(64) blank, dibuat_at, dibuat_oleh null)` dengan index `(unit, ip_hash, dibuat_at)`; `JawabanSurvei(respons FK, butir FK, nilai SmallInt 1-5)` unik `(respons, butir)`.
  - `seed_proker_master` diperluas: instrumen `SURVEI-RANAP-1` (judul "Instrumen Survei Kepuasan Pasien / Keluarga Bangsal Perawatan Rawat Inap (Skala Penilaian 1 - 5)", berkas kutipan baris 379-380) dengan 16 butir, 5 variabel, label skala, dan isian identitas di bawah; idempoten. Seluruh teks disalin persis dari berkas kutipan baris 381-423.
  - `label_skala` (baris 389-390; sama untuk semua butir): 1 "Sangat Tidak Puas" (layanan tidak sesuai harapan atau menghambat kenyamanan); 2 "Kurang Puas" (layanan masih lambat, kurang tepat, atau belum memadai); 3 "Cukup Puas" (layanan cukup berjalan namun masih perlu peningkatan); 4 "Puas" (layanan sesuai harapan, ramah, dan berjalan baik); 5 "Sangat Puas" (layanan sangat cepat, ramah, empatik, dan melampaui harapan). `label_skala` JSON berisi 5 string "1 - Sangat Tidak Puas", "2 - Kurang Puas", "3 - Cukup Puas", "4 - Puas", "5 - Sangat Puas"; keterangan tiap label adalah konstanta `KETERANGAN_SKALA` di modul seed dan ditampilkan pada formulir.
  - Variabel dan butir (baris 394-414; `teks` = seluruh kalimat setelah kode, termasuk judul butir sebelum titik dua):
    - Variabel D "PELAYANAN DOKTER (DPJP & DOKTER JAGA)": D1 "Kecepatan Dokter: Dokter melakukan kunjungan (visite) dan merespons keluhan medis secara tepat waktu."; D2 "Keramahan Dokter: Dokter menyapa dengan sopan, menggunakan bahasa santun, dan bersikap terbuka."; D3 "Empati Dokter: Dokter mendengarkan keluhan dengan saksama serta menjelaskan kondisi dan terapi dengan jelas."
    - Variabel P "PELAYANAN PERAWAT": P1 "Kecepatan Perawat: Perawat merespons panggilan (nurse call) dan kebutuhan perawatan dengan cepat dan sigap."; P2 "Keramahan Perawat: Perawat bersikap ramah, sabar, sopan, dan menjaga privasi saat melakukan tindakan."; P3 "Empati Perawat: Perawat peka terhadap rasa nyeri/cemas pasien serta mendampingi dengan penuh perhatian."
    - Variabel G "PELAYANAN GIZI": G1 "Kecepatan Gizi: Makanan/diet disajikan tepat waktu sesuai jadwal makan dan perubahan instruksi diet."; G2 "Keramahan Gizi: Petugas pengantar makanan/ahli gizi menyapa dengan ramah dan sopan saat berinteraksi."; G3 "Empati Gizi: Menu/diet memperhatikan kondisi medis, alergi/pantangan, serta selera makan pasien."
    - Variabel F "FASILITAS RUANG RAWAT INAP": F1 "Kenyamanan Ruang: Suhu/ventilasi, pencahayaan, dan ketenangan ruang rawat mendukung istirahat pasien."; F2 "Kelengkapan Fasilitas: Tempat tidur, bel panggil, kamar mandi/WC, air bersih, dan tirai tersedia serta berfungsi baik."; F3 "Kebersihan Ruang: Ruang perawatan, kamar mandi, linen, dan area sekitar bersih, rapi, dan bebas bau."
    - Variabel T "VARIABEL TAMBAHAN (KOORDINASI, KESELAMATAN, ADMINISTRASI & KEPUASAN UMUM)": T1 "Koordinasi Antar-Profesi: Informasi tindakan, jadwal pemeriksaan, obat, dan rencana pulang selaras dan jelas."; T2 "Keselamatan Pasien: Petugas menerapkan keselamatan (cek identitas, pengaman tempat tidur, kebersihan tangan)."; T3 "Administrasi & Pembiayaan: Alur administrasi rawat inap, pembiayaan/penjaminan, dan kepulangan jelas serta tertib."; T4 "Kepuasan Menyeluruh: Secara keseluruhan, saya puas dengan layanan rawat inap ini dan bersedia merekomendasikannya."
  - Isian identitas (bagian A, baris 381-385) disimpan di `ResponSurvei.identitas` JSON dengan kunci tetap `SKEMA_IDENTITAS`: `hubungan` (pilihan "Pasien" / "Keluarga"), `kelas` ("VIP/I" / "II" / "III"), `tanggal_pengisian` (tanggal), `lama_dirawat_hari` (angka), `pembiayaan` ("BPJS" / "Asuransi" / "Umum"); "Ruang / Bangsal Rawat Inap" diisi otomatis dari unit tautan; "Nomor Rekam Medis (Opsional)" = `ResponSurvei.no_rm` (hanya mode PETUGAS); "Nama Pasien / Responden" tidak ditampilkan dan tidak disimpan pada mode apa pun (ruling manajer mengikuti P27: mode publik tanpa nama dan No. RM; mode petugas hanya No. RM opsional, yang sudah cukup untuk tindak lanjut keluhan). `SKEMA_IDENTITAS` tidak memiliki kunci `nama`, dan tes memastikan kunci di luar skema dibuang.
  - Bagian D "Saran & Masukan Perbaikan" (baris 416-423) -> `saran_1` "Hal terbaik yang paling dirasakan selama dirawat di bangsal ini" dan `saran_2` "Saran atau bagian pelayanan/fasilitas yang perlu segera diperbaiki"; kalimat penutup "Terima kasih atas waktu dan masukan Anda demi peningkatan mutu pelayanan rawat inap." ditampilkan di halaman terima kasih.

- [ ] **Step 1: Tes gagal:** `test_seed_16_butir_5_variabel` (hitungan per variabel 3,3,3,3,4); `test_butir_teks_persis` (16 `teks` dan kode sama dengan berkas kutipan baris 395-414, dibaca dari berkas saat tes dijalankan); `test_label_skala_lima_label_persis` (baris 389); `test_skema_identitas_lima_kunci`; `test_seed_idempoten`; `test_nilai_di_luar_1_5_ditolak`; `test_token_unik`; `test_jawaban_unik_per_butir`.
- [ ] **Step 2-4:** gagal -> implementasi + migrasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_survei_model -v 2`; uji balik ke `0084`.
- [ ] **Step 5: Commit** `feat(proker): model survei kepuasan dan seed instrumen rawat inap` + footer.

### Task 9.2: Layanan survei (simpan, batas, rekap, umpan indikator)

**Files:**
- Create: `akreditasi/proker_services/survei.py`, `akreditasi/tests_proker_survei.py`

**Interfaces:**
- Consumes: `akreditasi.security_utils.extract_client_ip(request)` (untuk IP), `CatatanIndikator`.
- Produces:
  - `buat_tautan(unit, instrumen, user) -> TautanSurvei` (`secrets.token_urlsafe(24)`).
  - `hash_ip(ip: str, unit_id: int) -> str` = SHA-256 hex dari `SECRET_KEY + ip + unit_id` (IP mentah tidak disimpan).
  - `batas_terlampaui(unit, ip_hash, sekarang=None) -> bool`: >= 5 `ResponSurvei` dengan `ip_hash` dan unit yang sama dalam 1 jam terakhir.
  - `simpan_respons(tautan_atau_unit, jawaban: dict[str,int], *, mode, ip_hash='', identitas=None, saran_1='', saran_2='', no_rm='', user=None) -> ResponSurvei`: validasi semua 16 butir terjawab 1-5 (`SurveiTidakValid`), `saran` dipotong 1000 karakter, mode PUBLIK mengosongkan `no_rm` dan `user` (minimisasi).
  - `rekap_survei(unit, tahun, bulan=None) -> dict` `{'per_butir': {kode: {'rerata', 'puas_persen'}}, 'per_variabel': {...}, 'total': {'indeks', 'puas_persen'}, 'jumlah_respons': int}`: indeks = rerata/5 x 100; puas = proporsi jawaban >= 4; tanpa respons -> `indeks None` (bukan 0).
  - `catat_ke_indikator(unit, tahun, bulan, indikator, user) -> CatatanIndikator`: `nilai_numerator = Σ nilai`, `nilai_denominator = 5 x jumlah jawaban` (hasil persen = indeks); `update_or_create` dan `AuditLog`; tanpa respons -> `SurveiTidakValid`.

- [ ] **Step 1: Tes gagal** (nilai spec)
  - [RF-4] `test_batas_5_per_ip_hash_per_unit_per_jam`: 5 respons -> `batas_terlampaui` True; respons ke-5 berumur 61 menit tidak dihitung; IP lain atau unit lain tidak terhitung.
  - `test_hash_ip_tidak_memuat_ip_dan_berbeda_per_unit`.
  - `test_simpan_publik_mengosongkan_no_rm_dan_user`; `test_semua_butir_wajib` (15 butir -> `SurveiTidakValid`); `test_nilai_6_ditolak`; `test_saran_dipotong_1000`.
  - `test_indeks_dan_puas`: semua jawaban 4 -> indeks 80.0, puas 100.0; jawaban 5 dan 3 bergantian -> puas 50.0, indeks 80.0; [RF-2] `test_rekap_tanpa_respons_indeks_none`.
  - `test_catat_ke_indikator_numerator_denominator`: 2 respons x 16 butir, semua 4 -> N 128, D 160, capaian 80.0; panggilan kedua memperbarui, tidak menggandakan.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_survei -v 2`.
- [ ] **Step 5: Commit** `feat(proker): layanan survei, batas kiriman, rekap, dan umpan indikator` + footer.

### Task 9.3: Tampilan survei publik, petugas, QR

**Files:**
- Modify: `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`
- Create: `templates/akreditasi/proker/survei_publik.html`, `survei_terima_kasih.html`, `survei_kelola.html`, `survei_rekap.html`, `akreditasi/tests_proker_views_survei.py`

**Interfaces:**
- Produces URL: `proker_survei_publik` (GET/POST `/proker/survei/<str:token>/`, tanpa login, tanpa tautan navigasi aplikasi, CSRF aktif), `proker_survei_petugas` (GET/POST `/proker/survei/petugas/<int:uid>/`, login + `bisa_catat`, No. RM opsional), `proker_survei_kelola` (GET `/proker/survei/kelola/<int:uid>/` daftar tautan), `proker_survei_tautan_buat` (POST), `proker_survei_tautan_toggle` (POST `.../<int:tid>/aktif/`), `proker_survei_qr` (GET `/proker/survei/qr/<int:tid>.png`, login, lingkup unit; memakai `qrcode`), `proker_survei_rekap` (GET `/proker/survei/rekap/<int:uid>/?tahun=&bulan=`), `proker_survei_catat_indikator` (POST).
- Tautan publik: token salah atau `aktif=False` -> 404 dengan halaman generik yang tidak menyebut unit. Honeypot: field `website` tersembunyi (CSS), bila terisi -> respons "terima kasih" palsu tanpa menyimpan. Batas terlampaui -> 429 dengan pesan Bahasa Indonesia. Template tanpa `|safe`; tanpa skrip inline.

- [ ] **Step 1: Tes gagal** (nilai spec)
  - [RF-4] `test_token_salah_dan_nonaktif_404_tanpa_nama_unit`; `test_honeypot_terisi_tidak_menyimpan`; `test_batas_ke_6_dalam_satu_jam_429`; `test_post_tanpa_csrf_403` (`Client(enforce_csrf_checks=True)`); `test_saran_berisi_script_tersimpan_teks_dan_tampil_terescape` (rekap menampilkan `&lt;script&gt;` dan tidak memuat `<script>alert` mentah); `test_publik_tidak_menyimpan_no_rm_walau_dikirim`; `test_publik_tanpa_login_200`.
  - [RF-1] `test_kelola_rekap_qr_catat_indikator_unit_lain_403`; `test_petugas_butuh_login`.
  - `test_qr_png_header` (`startswith(b'\x89PNG')`); `test_get_publik_tidak_membuat_respons` [RF-5].
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_views_survei -v 2`.
- [ ] **Step 5: Verifikasi peramban:** buka tautan publik pada jendela tanpa sesi (ponsel 375 px dan desktop), isi 16 butir, kirim, lihat rekap; pastikan tidak ada sidebar, tidak ada galat CSP di konsol.
- [ ] **Step 6: Commit** `feat(proker): survei kepuasan publik dan petugas dengan QR` + footer.

### Task 9.4: Bantuan AI pada isian naratif

**Files:**
- Create: `akreditasi/proker_services/ai.py`, `templates/akreditasi/proker/_tombol_ai.html`, `static/js/proker_ai.js`, `akreditasi/tests_proker_ai.py`
- Modify: `akreditasi/proker_services/program.py` (`perbarui_sumber(program, field, nilai, hash_ai=None)`), `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`, `akreditasi/templatetags/proker_tags.py` (`proker_ai_aktif`)

**Interfaces:**
- Consumes: `ai_service._call_deepseek`, `sanitize_hospital_prompt`, `_log_ai_call`.
- Produces:
  - `ai_proker_aktif() -> bool`: `ai_enabled and ai_enable_proker and bool(get_deepseek_api_key())`.
  - `JENIS_SARAN = ('pendahuluan', 'latar_belakang', 'tujuan', 'masalah_dokumen', 'profil_indikator', 'mitigasi', 'rincian_kegiatan', 'tor', 'praktik_terbaik', 'narasi_benchmark', 'perspektif_bsc')`.
  - `saran_ai(user, jenis: str, konteks: dict) -> dict` `{'success': bool, 'teks': str, 'hash': str, 'error': str}`: jenis di luar `JENIS_SARAN` -> galat; gerbang tidak aktif -> `success False` tanpa memanggil API; seluruh nilai `konteks` lewat `sanitize_hospital_prompt`; selalu `_log_ai_call(user, 'PROKER', ...)`; `hash` = SHA-256 teks saran.
  - URL `proker_ai_saran` (POST `/proker/program/<pk>/ai/saran/`, `jenis`, konteks dari isian program; `bisa_sunting` wajib; mengembalikan JSON; TIDAK menyimpan apa pun).
  - Tombol "Saran AI" (`_tombol_ai.html`) tersembunyi (tidak dirender) bila `proker_ai_aktif` False. Formulir isian mengirim `ai_hash_<field>`; `perbarui_sumber` menyetel `sumber_isian[field] = 'AI'` hanya bila SHA-256 nilai terkirim == hash itu, selain itu `'MANUAL'`.

- [ ] **Step 1: Tes gagal**
  - `test_gerbang_mati_bawaan`: `ai_proker_aktif()` False; saat `ai_enabled=True` tetapi `ai_enable_proker=False` -> False; tanpa kunci -> False; ketiganya -> True.
  - `test_saran_tidak_memanggil_api_bila_gerbang_mati` (patch `_call_deepseek` tidak terpanggil).
  - `test_konteks_disanitasi`: konteks berisi No. RM atau "Tn. Budi Santoso" -> prompt yang dikirim (tangkap argumen patch) tidak memuatnya.
  - `test_audit_log_ai_tercatat`; `test_saran_tidak_menyimpan_isian` (nilai field program tetap).
  - `test_sumber_isian_ai_lalu_manual`: kirim nilai = teks saran + hash cocok -> `AI`; ubah satu karakter -> `MANUAL`.
  - `test_tombol_ai_tidak_dirender_bila_mati` (layar program tanpa "Saran AI"); [RF-1] `test_saran_ai_unit_lain_403`; `test_jenis_tak_dikenal_400`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_ai -v 2`.
- [ ] **Step 5: Commit** `feat(proker): bantuan AI isian naratif dengan jejak sumber` + footer.

### Task 9.5: Ekstraksi masalah dari dokumen unggahan

**Files:**
- Modify: `akreditasi/dokumen_parser.py` (fungsi baru `teks_pdf(berkas, maks_halaman=20) -> str`, pola `teks_halaman_pertama_pdf`), `akreditasi/proker_services/ai.py`, `akreditasi/proker_views.py`, `akreditasi/proker_urls.py`
- Create: `akreditasi/tests_proker_ai_dokumen.py`

**Interfaces:**
- Produces: `ekstrak_masalah_dokumen(user, program, berkas) -> list[dict]` `{judul, uraian, sumber_data}`: hanya PDF berteks (teks < 200 karakter -> `AIGagal('PDF tidak berteks')`; bukan PDF -> `AIGagal`); teks dipotong 12000 karakter dan disanitasi; hasil hanya usulan (tidak menyimpan); URL `proker_ai_masalah_dokumen` (POST `/proker/program/<pk>/ai/masalah-dokumen/`, berkas diperiksa `validate_uploaded_file`, tidak disimpan). Pengguna menyimpan lewat "Jadikan masalah" yang ada.

- [ ] **Step 1: Tes gagal:** `test_pdf_berteks_menghasilkan_usulan_tanpa_menulis_db` (patch `_call_deepseek` mengembalikan JSON dua masalah; `MasalahUnit.count()` tetap 0); `test_pdf_tanpa_teks_ditolak_jelas`; `test_bukan_pdf_ditolak`; `test_teks_dipotong_dan_disanitasi`; `test_gerbang_mati_403_atau_404_tanpa_panggilan_api`; [RF-1] `test_unit_lain_403`; `test_teks_pdf_batas_halaman`.
- [ ] **Step 2-4:** gagal -> implementasi -> hijau: `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_ai_dokumen akreditasi.tests_dokumen_parser -v 2`.
- [ ] **Step 5: Commit** `feat(proker): ekstraksi usulan masalah dari dokumen PDF` + footer.

**Penutup Fase 9:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_survei_model akreditasi.tests_proker_survei akreditasi.tests_proker_views_survei akreditasi.tests_proker_ai akreditasi.tests_proker_ai_dokumen`; regresi penuh berurutan; `makemigrations --check`.

---

# FASE 10 - Verifikasi menyeluruh

Tanpa migrasi baru dan tanpa perubahan fitur.

### Task 10.1: Sapuan keamanan lintas modul

**Files:**
- Create: `akreditasi/tests_proker_sapuan.py`

**Interfaces:**
- Consumes: semua URL name `akreditasi:proker_*`. Fixture satu hierarki lengkap (program, masalah, indikator, kegiatan, pelaksanaan, bukti, RTL, tautan survei) untuk unit A dan unit B.

- [ ] **Step 1: Tulis tes** (langsung hijau bila fase sebelumnya benar; bila merah, perbaiki di modul pemilik)
  - [RF-1] `test_semua_rute_berparameter_403_untuk_pengguna_unit_lain`: iterasi seluruh pola di `proker_urls.urlpatterns` yang memuat kwargs `pk/mid/kid/...`; pengguna unit A pada objek unit B -> 403 (atau 404 untuk id yang tidak cocok program), tidak pernah 200 atau 500; rute survei publik dikecualikan.
  - `test_semua_rute_butuh_login`: tanpa sesi -> 302 ke login (kecuali `proker_survei_publik`).
  - [RF-5] `test_semua_get_tidak_mengubah_jumlah_baris`: hitung baris setiap model di `proker_models` sebelum dan sesudah GET ke semua rute GET; harus sama.
  - `test_semua_post_butuh_csrf` (klien `enforce_csrf_checks=True`, kecuali tidak berlaku) dan `test_metode_salah_405` (POST ke rute GET-only).
  - `test_makemigrations_check_bersih` (`call_command('makemigrations', check=True, dry_run=True)`).
- [ ] **Step 2: Jalankan:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_sapuan -v 2` -> PASS.
- [ ] **Step 3: Commit** `test(proker): sapuan keamanan lintas rute modul Program Kerja` + footer.

### Task 10.2: Opsi workflow operasi produksi untuk pemetaan jenjang dan seed master

**Files:**
- Modify: `.github/workflows/operasi-produksi.yml`
- Create: `akreditasi/tests_proker_workflow.py`

**Interfaces:**
- Consumes: perintah `petakan_jenjang_proker` (T0.2, opsi `--dry-run`) dan `seed_proker_master` (T5.1, diperluas T9.1).
- Produces: tiga nilai baru pada `inputs.operasi.options`: `seed-proker-master`, `petakan-jenjang-proker-dry-run`, `petakan-jenjang-proker`. Mengikuti pola opsi yang sudah ada (`lengkapi-katalog-2024-dry-run` dan `lengkapi-katalog-2024`, `seed-icd9-poli-bedah`): kredensial database hanya dari `DATABASE_URL: ${{ secrets.HC_REMINDERS_DATABASE_URL }}` pada `env` job (environment `production`), tanpa input kata sandi atau rahasia, dan setiap langkah dibatasi `if: inputs.operasi == '...'`.
  - Langkah `Seed master Program Kerja` (`seed-proker-master`): `python manage.py seed_proker_master` dengan `set -euo pipefail`.
  - Langkah `Petakan jenjang perencanaan (dry-run)` (`petakan-jenjang-proker-dry-run`): `python manage.py petakan_jenjang_proker --dry-run | tee -a "$GITHUB_STEP_SUMMARY"` (hanya membaca; ringkasan per jenjang dan daftar "tidak dipetakan" tampil di ringkasan job untuk dilampirkan ke laporan, R14).
  - Untuk `petakan-jenjang-proker`: meniru pola `lengkapi-katalog-2024`: langkah `Cadangkan UnitKerja (terenkripsi)` (`dumpdata akreditasi.unitkerja`, `gpg --symmetric --cipher-algo AES256` dengan secret `CADANGAN_PASSPHRASE`, `shred -u` berkas polos, gagal bila secret kosong), langkah unggah artefak terenkripsi (retensi 90 hari), lalu langkah `Petakan jenjang perencanaan` yang menjalankan `--dry-run` dahulu kemudian tanpa `--dry-run`, keduanya `| tee -a "$GITHUB_STEP_SUMMARY"`.
  - Komentar kepala berkas diperbarui dengan tiga opsi baru. Workflow tidak menjalankan `migrate`: kolom jenjang sudah ada di produksi hanya setelah merge dan cold start Vercel menerapkan migrasi `0069`; opsi ini baru dapat dijalankan sesudah itu.

- [ ] **Step 1: Tes gagal** (`tests_proker_workflow.py`, membaca berkas YAML sebagai teks lewat `settings.BASE_DIR`; tanpa dependensi PyYAML)
  - `test_opsi_baru_terdaftar`: ketiga nilai ada pada daftar `options`.
  - `test_langkah_dibatasi_if_operasi`: tiap langkah baru memuat `if: inputs.operasi == '<nilai>'` yang sesuai.
  - `test_tanpa_input_rahasia`: blok `inputs:` hanya berisi `operasi` dan `reviewer` (tidak ada input bernama password, sandi, token, secret); `DATABASE_URL` tetap `secrets.HC_REMINDERS_DATABASE_URL`.
  - `test_dry_run_memanggil_flag_dry_run`: langkah dry-run memuat `petakan_jenjang_proker --dry-run` dan tidak memuat pemanggilan tanpa flag; langkah nyata memuat `--dry-run` sebelum pemanggilan tanpa flag.
  - `test_pemetaan_nyata_ada_cadangan_terenkripsi`: langkah cadangan memuat `CADANGAN_PASSPHRASE` dan `shred -u`.
- [ ] **Step 2: Jalankan, pastikan gagal:** `PYTHONUTF8=1 python manage.py test akreditasi.tests_proker_workflow -v 2`.
- [ ] **Step 3: Implementasi** perubahan workflow sesuai Interfaces; jangan mengubah langkah operasi lain.
- [ ] **Step 4: Tes hijau.** Validasi sintaks YAML dengan `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/operasi-produksi.yml'))"` bila PyYAML tersedia lokal (hanya pemeriksaan manual, bukan dependensi).
- [ ] **Step 5: Commit** `ci(proker): opsi operasi-produksi untuk pemetaan jenjang dan seed master` + footer. Tidak menjalankan workflow pada langkah ini; dispatch dilakukan di T10.3 setelah merge yang disetujui pengguna.

### Task 10.3: Regresi penuh, uji peramban tiga zona, ops produksi

**Files:**
- Tidak ada berkas kode baru; hasil dilaporkan ke manajer.

- [ ] **Step 1: Regresi penuh berurutan** (catat jumlah tes dan kegagalan tiap aplikasi):
```bash
PYTHONUTF8=1 python manage.py test akreditasi
PYTHONUTF8=1 python manage.py test accounts
PYTHONUTF8=1 python manage.py test pasien
PYTHONUTF8=1 python manage.py test klinis
PYTHONUTF8=1 python manage.py test sdm
```
  Hasil yang diharapkan: tiga pertama hijau; `klinis` hijau; `sdm` tepat 14 kegagalan bawaan lingkungan (tidak bertambah). Periksa log, bukan hanya status keluar (memori "Regresi di worktree").
- [ ] **Step 2: Uji migrasi** pada DB lokal: `python manage.py migrate akreditasi 0067` lalu `python manage.py migrate` (maju-mundur-maju) tanpa galat; `python manage.py makemigrations --check --dry-run` bersih.
- [ ] **Step 3: Uji peramban tiga zona** (Playwright; `django-layout-verification` bila perlu): desktop 1366 px dan tablet 768 px; alur penuh RK-UNIT: pilih unit lewat cascading, buat program, isi Pendahuluan, masalah dan USG, usul dan setujui IMUT, kegiatan dengan jadwal dan RAB, catat pelaksanaan dengan bukti UANG, layar monev dan RTL, unduh PDF dan docx. Periksa: panel kiri 28%, langkah aktif kuning berteks navy, tidak ada teks kuning di atas putih, tidak ada tumpang tindih di 768 px, konsol tanpa galat, sasaran sentuh >= 44 px pada tablet. Ambil tangkapan layar ke direktori sementara (bukan repo).
- [ ] **Step 4: Lembar ops produksi** (R14; merge, deploy, dan operasi yang menulis data produksi hanya atas konfirmasi pengguna):
  1. Merge menjalankan migrasi `0068`-`0086` saat cold start Vercel (nomor sementara, ikuti nomor akhir saat eksekusi).
  2. Setelah deploy berhasil, jalankan workflow `Operasi Produksi` dengan `operasi = petakan-jenjang-proker-dry-run` (`gh workflow run operasi-produksi.yml -f operasi=petakan-jenjang-proker-dry-run`). Operasi ini hanya membaca. Lampirkan ringkasan job (jumlah per jenjang dan daftar "tidak dipetakan") ke laporan akhir untuk ditinjau pengguna. Pemetaan nyata (`petakan-jenjang-proker`) tidak dijalankan sebelum pengguna meninjau hasil itu dan mengonfirmasi.
  3. `operasi = seed-proker-master` (4 sasaran BSC dan instrumen survei; idempoten).
  4. Opsional, di luar workflow karena data contoh: `seed_kamus_indikator_contoh` hanya bila pengguna meminta.
  5. Menyalakan `ai_enable_proker` di Control Center hanya bila diinginkan.
  Tidak ada commit pada langkah ini.

---

# Self-Review

**1. Cakupan spec.**

| Spec | Task |
|---|---|
| P1, P2 | 0.1, 0.2, 0.4 |
| P3-P7 | 1.1-1.4 |
| P8, P9 | 3.2 (target), 6.2, 6.4 |
| P10 (20 elemen) | TB-1 (field), 3.1 (`profil_20_elemen`, kelengkapan), 3.3 |
| P11 | TB-1 (`definisi_diubah_at`), 4.1, 4.3, 4.4 |
| P12, P13 | 2.1-2.3, 7.4 (dasbor) |
| P14, P19, P20 | 5.1-5.3, 8.4 |
| P15, P16 | 2.4, 2.5, 2.6 |
| P17, P18 | 7.1, 7.2, 7.4 |
| P21 | 6.3, 6.4, 6.5 |
| P22 | 7.3, 7.4 |
| P23 | 9.4, 9.5 |
| P24 | 8.1-8.5 |
| P25, P26 | 0.1 (label), 4.1, 4.2 |
| P27 | 9.1-9.3 |
| P28, P29 | 0.5, 1.4 |
| P30 | 3.4, 5.1, 9.1 |
| Bagian 5.1, 5.2, 5.3 | 0.1, 1.1, 2.1, 3.1, 4.1, 5.1, 6.1, 7.2, 9.1; akses di 0.3 |
| Bagian 7 (fase 0-10) | seluruh plan; urutan ketergantungan sesuai tabel |
| R1-R4, R7, R9-R13 | R1: T0.4; R2: T0.2, T0.3; R3: T2.2; R4: T2.4; R7: T2.1, T5.1, T6.1; R9: T7.2; R10: TB-1; R11: T4.1; R12: T9.5; R13: T9.2 |
| R5, R6, R15 | R5: T3.1; R6: kutipan di T2.1, T2.3, T3.4, T5.1, T8.1, T9.1; R15: T1.4 |
| R8 | T6.1 (field), T6.6 (pencerminan, hapus, tanda "sumber dihapus") |
| R14 | T10.2 (opsi workflow), T10.3 (lembar ops) |
| Spec Bedah 6a S1 (TB-1) | TB-1 |

Gatekeeping AJUKAN: dasar di 1.3; pemeriksa tervalidasi di 4.3, USG di 2.4 (`pemeriksa_usg`), Merah tanpa RTL di 6.2.

**2. Pindai langkah.** Setiap langkah memuat nama tes atau tanda tangan fungsi; badan fungsi hanya untuk algoritma yang tidak ditentukan tes (sensus kapasitas, run chart, p-chart, penomoran). Teks sumber yang wajib persis dimuat langsung (Sumber Data 1-11, BSC, BAB_11, butir survei, nama tahap) atau dirujuk lewat nomor baris berkas kutipan; tes membandingkan dengan berkas itu.

**3. Konsistensi tipe.** `turunan_ids`, `bisa_baca/sunting/catat/validasi/setujui`, `jalankan_aksi`, `daftarkan_pemeriksa`, `target_efektif`, `evaluasi_periode`, `matriks_gantt`, `perbarui_sumber` (T1.4 tiga parameter, diperluas T9.4 dengan `hash_ai=None` opsional), `tingkat_risiko` (didefinisikan di `risiko_models`, diimpor `prioritas`), `benchmark_indikator(indikator, tahun)` (tanpa program, mengikuti R9), `cerminkan_bukti` dan `hapus_bukti` dipakai dengan nama sama di semua task. Nama yang bergantung pada kode lama sudah dicek ada: `link_existing_doc` (`views.py:1024`), `tautkan_ke_requirement` (`pusat_berkas.py:154`), `_can_modify_ep` (`views.py:130`), `EvidenceReq.evidence_reqs`, `EvidenceFile.file_url`, `RumahSakitProfile`, `IndikatorMutu.jenis_standar`, `CatatanIndikator.nilai_capaian`.

**4. Review Focus.** Lima butir masing-masing punya tes di task pemilik dan disapu di 10.1; T6.6 menambah tes IDOR dan GET-tanpa-efek untuk pencerminan bukti.

**5. Proporsi.** Plan berisi keputusan: tanda tangan, nilai spec pada tes, algoritma, dan teks sumber yang harus persis. Tidak ada badan fungsi lengkap kecuali yang dinyatakan.

---

# Diputuskan oleh manajer (spec 8a)

Temuan penulisan plan yang sudah dijawab; plan di atas sudah mengikuti ruling. Spec tidak diubah oleh plan.

- **Diputuskan: R1 (URL prefix).** Prefiks modul `/proker/` karena `akreditasi.urls` dipasang di akar; plan memakai `/proker/` (T0.4 dan seterusnya).
- **Diputuskan: R2 (lingkup).** `struktur.turunan_ids(unit)` mengikuti `induk_proker` sampai kedalaman berapa pun; `akses_indikator.unit_scope_ids` tidak diubah (T0.2, T0.3).
- **Diputuskan: R3 (compute_bor).** Rumus kapasitas di `proker_services/kapasitas.py` dengan sensus tengah malam per unit; `sdm.services.analitik.compute_bor` tidak diubah (T2.2).
- **Diputuskan: R4 (tingkat risiko).** Fungsi bebas `tingkat_risiko(skor)` didefinisikan di `risiko_models.py`; `RisikoUnit.risk_level` memanggilnya; tes risiko yang ada tetap hijau (T2.4).
- **Diputuskan: R5 (profil 20 elemen).** Mengikuti tabel P10: numerator dan denominator serta satuan dan target terpisah; elemen 11 dua field; `rujukan_regulasi` tambahan yang tidak dihitung (TB-1 untuk field, T3.1 untuk `profil_20_elemen` dan kelengkapan).
- **Diputuskan: R6 (berkas sumber).** Teks persis dari `docs/sumber/2026-12-12-kutipan-proker-v5.md`; plan memuat atau merujuk nomor baris di T2.1, T2.3, T3.4, T5.1, T8.1, T9.1, T1.4.
- **Diputuskan: R7 (BuktiProker).** Model dibuat di Fase 2; FK pemilik ditambah bertahap di Fase 5 dan 6 dan `CheckConstraint` "tepat satu pemilik" diganti di migrasi fase itu (T2.1, T5.1, T6.1).
- **Diputuskan: R8 (bukti ke EP).** Pencerminan `BuktiProker` ke `EvidenceFile` tanpa unggah ulang; `EvidenceReq` otomatis bila satu dan wajib dipilih bila lebih; menghapus bukti tidak menghapus salinan yang diberi tanda "sumber dihapus" (T6.1 field, T6.6 layanan dan tes).
- **Diputuskan: R9 (benchmark).** `BenchmarkIndikator(indikator, tahun, metode INTERNAL/RS_SETARA/NASIONAL/PRAKTIK_TERBAIK, nilai, sumber, label_anonim, catatan, sumber_isian)` (T7.2).
- **Diputuskan: R10 (`definisi_diubah_at`).** Field dan logika `save()` dimiliki TB-1; dikonsumsi T4.3.
- **Diputuskan: R11 (`dilaporkan_at`).** Baris lama diisi dari `created_at` lewat `RunPython` yang dapat dibalik (T4.1).
- **Diputuskan: R12 (`teks_pdf`).** `teks_pdf(berkas, maks_halaman=20)` ditambahkan di `dokumen_parser`; fungsi lama tidak berubah (T9.5).
- **Diputuskan: R13 (batas survei).** Batas 5 kiriman per IP-hash per unit per jam dihitung dari tabel `ResponSurvei` dengan `extract_client_ip` yang ada (T9.2, T9.3).
- **Diputuskan: R14 (dry-run produksi).** Fase 10 menjalankan `petakan_jenjang_proker --dry-run` di produksi lewat workflow `operasi-produksi.yml` dan melampirkan hasilnya sebelum pemetaan nyata (T10.2 opsi workflow, T10.3 langkah 4).
- **Diputuskan: R15 (stepper).** Urutan stepper Tahap 1-10 mengikuti tabel "Ringkasan Alur" berkas kutipan (T1.4 `TAHAP_STEPPER`; pemetaan tahap ke task di "Hasil pembacaan kode").

- **Diputuskan: R16 (`update_fields`).** TB-1 menambahkan `definisi_diubah_at` ke `update_fields` bila field definisi ikut disimpan; tanpa irisan, query pembanding dilewati (TB-1).
- **Diputuskan: R17 (capaian tahunan manual).** Capaian 2026 contoh disimpan di `CapaianTahunanManual`, bukan `CatatanIndikator` Desember palsu; `capaian_tahun` mendahulukan data bulanan; teks rumus Master Kamus tidak disalin ke `metode_pengumpulan` (T3.1, T3.2, T3.4).
- **Diputuskan: R18 (nama responden).** Tidak disimpan pada mode apa pun; mode petugas hanya No. RM opsional (T9.1).
- **Diputuskan: R19 (dimensi mutu contoh).** 1 `TEPAT_WAKTU`, 2 `AMAN`, 3 `AMAN`, 4 `AMAN`, 5 `TEPAT_WAKTU` [konfirmasi] (T3.4).
- **Dicek manajer:** status salinan bukti `VALID` sama dengan unggahan biasa di `upload_bukti_ajax` (`akreditasi/views.py`), jadi konsisten (T6.6).

**Butir yang masih perlu perhatian pengguna** (bukan ruling spec): (a) hierarki produksi `BID-YANMED` dan `BID-KEP` berinduk `DIR-MED`, ditinjau lewat dry-run R14; (b) Laporan Mutu lama memakai persetujuan "Komite Mutu" dan ambang Pusat Kontrol 90/70 tidak disentuh (spec bagian 8); (c) butir [konfirmasi] spec bagian 8 dan R19.
