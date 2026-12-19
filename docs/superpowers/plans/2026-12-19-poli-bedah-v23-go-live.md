# Poli Spesialis Bedah v2.3: Plan Go-Live dan Penutupan Sisa

> **Untuk pelaksana:** kerjakan berurutan per fase. Fase A sudah dijalankan 2026-12-19 (hasil tercatat); Fase B menunggu jawaban user/klinisi; Fase C dan D hanya atas izin user.

**Goal:** menutup 7 keputusan yang masih memakai nilai bawaan dan menjalankan operasi produksi, sehingga Modul RME Poli Spesialis Bedah v2.3 (sudah lengkap di master `eee7a46`) siap dipakai klinis tanpa nilai rekaan.

**Bukan goal:** menulis ulang modul. Analisis 2026-12-19 menunjukkan seluruh 10 langkah, Lampiran A–G, 9 dokumen aktivitas, Pusat Berkas, indikator unit, dan RBAC sudah ada dan teruji (1.264 tes hijau). Plan ini tidak menambah fitur di luar docx.

**Basis:** `origin/master` `eee7a46`. Working tree utama (`feat/poli-jantung-v22`) 295 commit di belakang master dan tidak memuat kode Bedah; pakai worktree `.worktrees/bedah-go-live` (branch `docs/poli-bedah-v23-go-live`) atau branch baru dari `origin/master`.

**Analisis pendamping:** `docs/analisis/2026-12-19-poli-bedah-v23-nilai-ulang.md`.
**Rujukan keputusan lama:** `docs/superpowers/specs/2026-12-12-poli-bedah-v23-sisa-design.md` bagian 6 dan 6a (ruling S1–S18), `docs/superpowers/plans/2026-12-12-poli-bedah-v23-sisa.md`.

## Global Constraints

- Perilaku Poli Jantung tidak boleh berubah: `pasien.tests_poli_*`, `pasien.tests_tindakan_*`, `klinis.tests_*` tetap hijau tiap commit.
- Tidak mengarang data klinis atau tarif: target indikator, durasi puasa, daftar IDNT/DRP, tarif CBG, nilai rujukan lab, daftar LASA/High Alert hanya berasal dari dokumen RS atau sumber resmi yang bisa dikutip (ruling S5, G6, G12).
- Bahasa Indonesia, tanpa em dash di UI, notasi `≤ ≥ → ± × °C µL`, istilah baku (RME, EP, Informed Consent, Site Marking, Cetak PDF).
- Merge ke `master` menjalankan `migrate` produksi saat cold start. Merge, push, dan seed produksi hanya atas izin user.
- Baris terakhir pesan commit: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; pesan commit berbahasa Indonesia.
- Perintah baku:

```bash
# venv proyek (Python 3.12.10, Django 6.1.1)
../../.venv/Scripts/python.exe manage.py test <label> --noinput -v 1
# regresi per aplikasi, berurutan
PYTHONUTF8=1 ../../.venv/Scripts/python.exe manage.py test pasien --noinput
PYTHONUTF8=1 ../../.venv/Scripts/python.exe manage.py test klinis --noinput
PYTHONUTF8=1 ../../.venv/Scripts/python.exe manage.py test akreditasi --noinput
python manage.py makemigrations --check --dry-run
```

---

## Fase A: Verifikasi (2026-12-19, sudah dijalankan)

- [x] **A1. Suite Bedah penuh di master.** 45 modul `pasien/tests_bedah_*.py` + `klinis/tests_poli_bedah_*.py` + `pasien.tests_tindakan_poli*` + `pasien.tests_ibs_*` + `akreditasi.tests_seed_indikator_bedah` + `akreditasi.tests_pusat_berkas*`: **Ran 1264 tests in 1369.323s, OK** (SQLite uji kosong, Python 3.12.10, Django 6.1.1).
- [x] **A2. Regresi Jantung di master.** 31 modul `pasien/tests_poli_*.py`: **Ran 639 tests in 564.330s, OK**.
- [x] **A3. Kebersihan migrasi.** `makemigrations --check --dry-run` → "No changes detected"; `manage.py check` → "System check identified no issues (1 silenced)". Migrasi Bedah terakhir: pasien `0080_rls_paket_inacbg`, klinis `0011_ep_rule_bedah`.
- [x] **A4. Laporan bukti.** `docs/qa/2026-12-19-poli-bedah-v23-verifikasi.md` (sebelum dan sesudah S13); angka A1 di analisis tidak diubah.

## Fase B: Tujuh keputusan (tiap butir punya default terkunci; ubah hanya bila user/klinisi menjawab)

Format tiap task: **Pertanyaan** → **Default sekarang** → **Aksi bila disetujui** → **Tes yang harus ikut berubah**.

- [x] **B1. Target 8 indikator mutu unit Bedah.**
  - Diputuskan user 2026-12-19: pakai batas minimal rentang docx (80/60/100/100/80/85/0/80).
  - Verifikasi produksi 2026-12-19: kedelapan nilai di `akreditasi_indikatormutu` sudah sama persis (01 80 MIN TEPAT_WAKTU, 02 60 MAX TEPAT_WAKTU `rate_absolut`, 03 100 MIN AMAN, 04 100 MIN BERPUSAT_PASIEN, 05 80 MIN EFEKTIF, 06 85 MIN AMAN, 07 0 MAX AMAN, 08 80 MIN BERPUSAT_PASIEN; semua `aktif=true`). Tidak ada perubahan kode.

- [x] **B2. Durasi puasa pra-operasi.**
  - Diputuskan user 2026-12-19: tetap pedoman ASA — cairan jernih ≥ 2 jam, makanan padat ≥ 6 jam.
  - Kode saat ini: `pasien/services/asesmen_pra_bedah.py:18-19` (`PUASA_CAIR_MIN_JAM = 2`, `PUASA_PADAT_MIN_JAM = 6`); `usulan_puasa` hanya menyarankan, `puasa_memenuhi` tetap diisi manual dan tidak pernah diturunkan dari usulan. Tidak ada perubahan kode.

- [x] **B3. Isi master IDNT.**
  - Diputuskan user 2026-12-19: pakai sumber resmi yang dapat dikutip — SATUSEHAT Platform Kemenkes, Lampiran Terminologi Gizi (tabel `Condition.code.coding` Masalah Gizi), `satusehat.kemkes.go.id/platform/docs/id/terminology/lampiran-terminologi/gizi`, diakses 2026-12-19.
  - Fixture `fixtures/master_idnt.json` kini 36 baris (NI 14, NC 16, NB 6); setiap baris mencantumkan `sumber` lengkap, seed menandai `perlu_verifikasi=True` (S5). `seed_master_drp` tetap 56 baris PCNE.
  - Tes: `klinis.tests_master_asuhan`, `pasien.tests_bedah_asuhan`, `pasien.tests_bedah_asuhan_ui` → 69 tes OK.

- [x] **B4. Definisi "dokter jaga" untuk eskalasi nilai kritis.**
  - Diputuskan user 2026-12-19: pakai definisi sekarang — dokter (profesi dokter) pada rantai unit `IGD`, atau pengganti aktif (`SUBSTITUTE`) pada episode itu; ditambah Kepala Unit `POLI-BEDAH` (`kepala_unit_bedah`).
  - Kode saat ini: `pasien/services/eskalasi_kritis.py:21` (`UNIT_DOKTER_JAGA='IGD'`), `:44` (`dokter_jaga(user, visit=None)`), `:56` (`kepala_unit_bedah`), `:63` (`boleh_eskalasi = dokter_jaga or kepala_unit_bedah`). Tidak ada perubahan kode.

- [ ] **B5. Data milik RS (tarif CBG, nilai rujukan lab, daftar LASA/High Alert).**
  - Pertanyaan: minta berkas Excel/PDF resmi dari RS (tarif paket CBG + aturan pemetaan, nilai rujukan per usia/jenis kelamin, daftar LASA/High Alert formularium).
  - Default: kosong; tampil "belum ditetapkan" (`pasien/services/nilai_rujukan.py:82`, `pasien/services/shadow_billing.py:42-43`).
  - Aksi: `python manage.py impor_nilai_rujukan <xlsx>` (lalu disahkan kepala lab), `python manage.py impor_paket_cbg <xlsx>`, tandai `ProdukFarmasi.flags` LASA/High Alert lewat admin. Shadow billing tetap tidak tampil sebagai tarif resmi.
  - Tes: `pasien.tests_bedah_nilai_rujukan`, `pasien.tests_bedah_shadow_billing`.

- [x] **B6. Regulasi dicabut dengan lencana "Dicabut".**
  - Diputuskan user 2026-12-19: tampilan sekarang dipertahankan (PP 47/2021 → PP 28/2024, KMK 1128/2022 → KMK 1596/2024, baris `DICABUT` tetap tampil dengan tautan pengganti; `akreditasi/pusat_berkas_regulasi.py:22-38`). Tidak ada perubahan kode.

- [x] **B7. Pengecualian Lapis 1 diisi perawat sebelum DPJP ditetapkan (S13).**
  - Pertanyaan dijawab user 2026-12-19: boleh.
  - Aksi yang dikerjakan: `poli_rbac.LAPIS1_TANPA_DPJP = {1..6}` + `boleh_tanpa_dpjp(visit, step, user/role)` + `dpjp_tunggal(visit)`; `alasan_hanya_baca` memakai aturan yang sama; `_authorize_rajal_visit`/`authorize_visit`/`get_visit` menerima `step` yang diteruskan `save_step`. Berlaku hanya untuk `RAJAL_BEDAH`, hanya `PERAWAT`, hanya Langkah 1–6. Langkah 7–10, dokter non-DPJP, peran lain, penugasan ambigu, CPPT profesional (`cppt_create`…), Jantung, dan IGD tetap ditolak.
  - ADR: `docs/adr/0003-poli-bedah-lapis1-tanpa-dpjp.md`.
  - Tes: `pasien/tests_bedah_soap_rujukan.py` (4 tes baru + 3 tes SOAP yang tetap 403); `pasien.tests_bedah_soap_rujukan pasien.tests_bedah_rbac pasien.tests_poli_no_doctor pasien.tests_poli_pembenaran pasien.tests_poli_dpjp` → 109 tes OK.

## Fase C: Operasi produksi (hanya atas izin user; satu kali, idempoten)

Prasyarat yang terbukti saat uji lokal 2026-12-19 (rincian `docs/qa/2026-12-19-poli-bedah-v23-verifikasi.md` bagian 5):

- `seed_poli_bedah_penunjang` **wajib `--reviewer <username>`** akun aktif (katalog mencatat peninjau klinis per item) dan unit tujuan default `LAB-BDRS`, `RAD`, `PATOLOGI-MIKRO`, `POLI-JANTUNG` harus ada; bisa diganti lewat `--map KEY=KODE`.
- `seed_poli_bedah_ep` menuntut katalog STARKES 2024 aktif berisi tepat 800 EP; bila masih 2022 perintah berhenti dengan pesan `Jalankan cutover STARKES 2024 lebih dulu (ADR-7)`.
- Urutan `seed_icd9_poli_bedah` lalu `seed_tindakan_poli_bedah` (yang pertama hanya membuat kode, yang kedua menautkan ke master tindakan: 9 tindakan, 30 komponen BMHP).
- `seed_master_idnt` memuat 0 baris selama B3 belum diisi; `seed_master_drp` 56 baris.

- [x] **C1. Seed produksi berurutan**: dicek read-only di Supabase produksi (`gwaeuzbbdawbekrmrvfd`) pada 2026-12-19 — indikator `IMU-POLBED-*` 8, item penunjang `bedah-*` 30, aturan EP asesmen `RAJAL_BEDAH` 16, aturan EP tindakan 2, master tindakan 9, ICD-9 21, DRP 56, IDNT 0 (B3), tautan regulasi eksternal 4, evidence 9 (6 draf regulasi + 3 SPO). Unit radiologi produksi berkode `RAD-IMAGING`, bukan `RAD`; sejak fallback alias (`UNIT_ALIASES` di `klinis/management/commands/seed_poli_jantung_penunjang.py`) pemetaan bawaan `RAD` otomatis memakai `RAD-IMAGING` bila `RAD` tidak ada, jadi `--map` tidak wajib. `--map RAD=<kode>` eksplisit yang tidak ada tetap ditolak.
- [ ] **C2. Data RS (B5)**: impor Excel nilai rujukan dan tarif CBG; tandai `ItemPenunjang.butuh_consent` untuk CT kontras/FNAB/biopsi; isi kuota `JadwalDokterPoli`; daftar LASA/High Alert. Template kosong siap diisi RS: `docs/templates/c2/template_nilai_rujukan.xlsx`, `docs/templates/c2/template_paket_cbg.xlsx` (keduanya lolos importer `--dry-run` dengan 0 baris), panduan di `docs/templates/c2/README.md`. **Data DUMMY untuk demo** ada di `docs/templates/c2/dummy/` (17 nilai rujukan, 8 paket `UJI-CBG-BDH-01..08`, 11 aturan; semua berlabel DUMMY) dan sudah dimasukkan ke produksi 2026-12-19: `pasien_paketinacbg` 8, `pasien_aturanpemetaancbg` 11, `klinis_nilairujukan` 17 (disahkan oleh akun superuser id 1 agar bendera H/L tampil; cabut dengan `disahkan_at=null, disahkan_oleh_id=null`). Data RS yang sah tetap belum ada — dummy tidak boleh dipakai untuk klaim/tagihan.
- [x] **C3. Konfigurasi**: produksi 2026-12-19 — `SystemConfig.idle_lock_menit = 10`, `ai_enable_poli = false` (bawaan; AI poli belum diaktifkan). `POLI_BEDAH_WORKFLOW_ENABLED` bawaan kode `true`; `POLI_CONSENT_TTD_WAJIB` tetap `false` sampai pelatihan petugas; `IBS_UNIT_KONSUL_ANESTESI='KSM-ANESTESI'`, `IBS_UNIT_PERMINTAAN_DARAH='LAB-BDRS'` (keduanya unit ada di produksi).
- [ ] **C4. Cek pasca-deploy**: buka `/pasien/rajal/?poli=Poli Bedah`, pastikan menu Poli Spesialis Bedah muncul, antrean memuat kolom DPJP, dan Pusat Berkas menampilkan regulasi hasil seed.

## Fase D: Uji peramban Playwright dan regresi Jantung (dijalankan di GitHub Actions)

Skrip: `qa/uji_peramban/bedah_fase9.py` lewat workflow `uji-peramban.yml`, ref `docs/poli-bedah-v23-go-live`, run `50453376736` (2026-12-19, **success**). Laporan artefak: semua butir **LULUS** (l1, s1, a1–a13c, j1–j3, i1–i4, u1–u2), 0 galat JavaScript, 0 respons 5xx, 17 halaman dibuka.

- [x] **D1. Langkah 1–10 Bedah sebagai DPJP, perawat, gizi, farmasi**: a1 nilai rujukan + H/L, a2 consent penunjang, a3 surat operasi `SPO-BED-2026-0001`, a4 asesmen pra-bedah DOC-BED-01, a5 tiket anestesi, a6–a9 asuhan terstruktur SDKI/IDNT/DRP, a10 booking kontrol, a11 estimasi BPJS, a12 finalisasi, a13a–c PDF laporan tindakan, insiden, RM lengkap.
- [x] **D2. Ketahanan perangkat**: i1 offline mengetik, i2 dump IndexedDB tanpa nama pasien sebagai teks polos, i3 logout + muat ulang ditolak, i4 kunci draf baru menggantikan yang lama.
- [x] **D3. Regresi Jantung**: j1 Langkah 1–10 tanpa kunci idle/draf (pembanding Bedah punya `[data-idle-menit]`), j2 draf resep High Alert utuh, j3 `IMU-POLJAN-01` tercatat saat finalisasi.
- [x] **D4. Konsol peramban bebas galat JS**: u1 galat=0, 5xx=0; tangkapan layar ada di artefak `uji-peramban` run 50453376736.

## Risiko dan rollback

| Risiko | Mitigasi |
|---|---|
| Seed menimpa target/definisi indikator yang sudah diubah pengguna | seed idempoten: hanya mengisi yang kosong (`get_or_create`, target/arah hanya saat dibuat) |
| B7 (Lapis 1 tanpa DPJP) melemahkan kontrol verifikasi | hanya langkah 1–6, hanya `RAJAL_BEDAH`, SOAP tetap butuh DPJP; tes RBAC baru wajib hijau |
| Data RS kosong membuat angka terlihat seperti nol | UI menampilkan "belum ditetapkan" (`nilai_rujukan.py:82`, `shadow_billing.py:42-43`) |
| Deploy memicu migrasi produksi | migrasi Bedah sudah di master sejak PR #26–#38 dan bisa dibalik; tidak ada migrasi baru di plan ini |
| Modul bermasalah di produksi | matikan lewat `POLI_BEDAH_WORKFLOW_ENABLED=false` (tanpa perlu ubah kode) |
