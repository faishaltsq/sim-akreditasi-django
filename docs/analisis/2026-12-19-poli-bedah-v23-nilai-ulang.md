# Nilai ulang Modul RME Poli Spesialis Bedah ARIMA v2.3 terhadap master

Tanggal: 2026-12-19. Mode: baca kode + jalankan tes. Basis: `origin/master` `eee7a46` (Merge PR #41 `feat/pmkp-fase2`) di worktree `.worktrees/bedah-go-live`, branch `docs/poli-bedah-v23-go-live`.

Sumber yang dinilai: `C:\Users\cubeb\Downloads\Modul_RME_Polispesialis_Bedah_ARIMA_v2.3_Final.docx` (137.654 byte, sha256 `6b2f826150a6b8afb54f529f4817184bc161d142ef6ef45467853596f70b82c2`), 1.644 baris paragraf/tabel.

## 1. Ringkasan

1. **Docx ini dokumen yang sama dengan yang sudah dipakai membangun modul.** Seluruh paragrafnya (1.313 paragraf bernon-teks) ada di `docs/sumber/2026-12-12-kutipan-bedah-v23.md`; selisihnya hanya pemecahan baris tabel, penggabungan bullet, dan dua nama dokter contoh yang di-anonymize di kutipan. Tidak ada bagian, langkah, dropdown, atau lampiran baru.
2. **Modul v2.3 sudah terpasang di master**, bukan sekadar rencana: inti 10 langkah masuk lewat PR #16 (`feat/poli-bedah-fase2`), lalu 24 butir sisa ditutup lewat PR #26 sampai #38 (`feat/bedah-sisa-fase1` … `fase9`). Registri multi-poli (`pasien/poli_registry.py`) membuat Jantung dan Bedah berbagi satu mesin alur.
3. **Verifikasi nyata hari ini: 1.264 tes lulus** pada 45 modul tes Bedah + tindakan poli + IBS + Pusat Berkas (`Ran 1264 tests in 1369.323s — OK`), Python 3.12.10 / Django 6.1.1, basis data uji kosong SQLite.
4. **Yang tersisa bukan kode baru, melainkan 6 keputusan (default sudah terkunci di kode) dan 1 blok operasi produksi** (seed, impor data milik RS, flag). Butir ke-7 (S13, perawat mengisi Lapis 1 tanpa DPJP) dijawab user 2026-12-19 dan sudah dikerjakan; rinciannya di bagian 4 dan 5.
5. **Catatan checkout**: working tree utama ada di `feat/poli-jantung-v22`, 295 commit di belakang `origin/master` dan 0 di depan. Tidak ada satu pun berkas Bedah di sana (`pasien/poli_registry.py` tidak ada). Semua pekerjaan Bedah harus dari master.

## 2. Bukti kode per bagian docx

| Bagian docx | Status | Bukti di master |
|---|---|---|
| A. Standardisasi notasi & istilah | Sudah | `pasien/schemas_bedah.py` (TBSA, cm), label tanpa em dash (commit `e743ddd`) |
| B. Pola Lapis 1 / Lapis 1 + 2 | Sudah | `pasien/poli_workflow_views.py`, `static/js/poli-workflow.js`, tab mode tampilan |
| C1. Langkah 1 identitas, penjamin, rujukan, DPJP | Sudah | `pasien/schemas_bedah.py`, `tests_bedah_step12.py`, `services/poli_dpjp.py` (penugasan DPJP wajib sebelum SOAP) |
| C2. Langkah 2 red flags, timestamp, banner, transfer IGD | Sudah | `schemas_bedah.py:15` (`RED_FLAG_BERAT`), `models.py` `red_flag_at`, `services/poli_transfer.py`, `tests_bedah_step12.py` |
| C3. Langkah 3 anamnesis, riwayat operasi, Brinkman, kehamilan, antikoagulan, alergi | Sudah | `models.py` (`indeks_brinkman`, badge alergi), `services/poli_allergy.py`, `pregnancy_safety.py`, `tests_bedah_step36.py` |
| C4. Langkah 4 TTV, MAP, alert, IMT Asia-Pasifik, NRS + PQRST | Sudah | `models.py` (`map_kategori`, `ttv_alerts`), `services/poli_weight.py`, `tests_bedah_step36.py` |
| C5. Langkah 5 risiko jatuh, fungsional, MST, spiritual | Sudah | `schemas_bedah.py`, `tests_bedah_step36.py` |
| C6. Langkah 6 fisik, status lokalis Look-Feel-Move, diagram tubuh + site marking, klasifikasi luka, perfusi | Sudah | `tests_bedah_anatomi.py`, `templates/pasien/_poli_anatomy.html` |
| C7. Langkah 7 penunjang 3 level, 4 bundel, status vs interpretasi, nilai kritis, read-back | Sudah | `klinis/services/poli_bedah_seed.py`, `pasien/services/penunjang_orders.py`, `penunjang_results.py`, `nilai_kritis.py`, `tests_bedah_step7.py`, `tests_bedah_kritis.py` |
| C7b. Nilai rujukan/tren, order non-katalog, hasil eksternal, consent penunjang | Sudah (data RS kosong) | `services/nilai_rujukan.py:82` (`RUJUKAN_BELUM_ADA`), `penunjang_eksternal.py`, `consent_penunjang.py`, `tests_bedah_nilai_rujukan.py`, `tests_bedah_penunjang_eksternal.py`, `tests_bedah_consent_penunjang.py` |
| C8. Langkah 8 diagnosis ICD-10, urgensi 4 kelas, SDKI-SLKI-SIKI, IDNT, DRP | Sudah (IDNT kosong) | `services/poli_bedah_diagnosis.py`, `poli_bedah_alur.py`, `asuhan_bedah.py`, `klinis/management/commands/seed_master_drp.py` (fixture 56 butir), `seed_master_idnt.py` (fixture **0 butir**) |
| C9. Langkah 9 tindak lanjut, e-Resep + CDSS, IBS, edukasi, kontrol, CPPT, tindakan poli, BMHP, billing | Sudah | `services/ibs.py`, `tindakan_poli.py`, `professional_cppt.py`, `kontrol_slot.py`, `pengingat_kontrol.py`, `ibs_tiket.py`, `tests_bedah_step9.py`, `tests_tindakan_poli_*.py` |
| C9b. TTE kanvas consent, kunci idle, draf lokal terenkripsi | Sudah | `static/js/poli-ttd-consent.js`, `poli-kunci.js`, `poli-draf-lokal.js`, `akreditasi/system_models.py:82` (`idle_lock_menit`), `tests_bedah_ttd_consent.py`, `tests_bedah_kunci_idle.py`, `tests_bedah_draf_lokal.py` |
| C9c. Booking slot kontrol + pengingat | Sudah | `services/kontrol_slot.py`, `pengingat_kontrol.py`, `tests_bedah_booking_kontrol.py`, `tests_bedah_pengingat_kontrol.py`, `tests_bedah_order_prakontrol.py` |
| C10. Langkah 10 kondisi akhir, TTV pulang, disposisi, manajemen bed, insiden, finalisasi, addendum | Sudah | `services/igd_finalization.py`, `poli_completeness.py`, `tests_bedah_step10.py` |
| D. Lampiran contoh CPPT apendektomi | Data contoh | dipakai sebagai data uji format SOAP |
| E. Wireframe + cetak RM lengkap (+SOAP) | Sudah | `pasien/bedah_dokumen_views.py`, `services/bedah_dokumen.py`, `tests_bedah_dokumen.py` |
| F. Antrean (sticky, ikon alergi/antikoagulan/Cito, DPJP, deep-link) + RBAC per peran | Sudah | `tests_bedah_antrean.py`, `tests_bedah_dasbor.py`, `tests_bedah_rbac.py`, `services/navigasi_bedah.py` |
| G. Matriks EP 8 bab + bukti PDF + indikator PDCA unit | Sudah | `klinis/management/commands/seed_poli_bedah_ep.py`, `services/indikator_bedah.py`, `akreditasi/management/commands/seed_indikator_unit_bedah.py`, `tests_bedah_indikator.py`, `tests_bedah_dokumen_bukti.py`, `tests_bedah_laporan_tindakan.py` |
| G2. Pusat Berkas: regulasi eksternal/internal/SOP, unggah banyak, baca nomor + masa berlaku, lencana Dicabut, usulan EP | Sudah | `akreditasi/pusat_berkas*.py`, `akreditasi/pusat_berkas_regulasi.py` (`status='DICABUT'`, pengganti), `akreditasi/dokumen_parser.py`, `tests_pusat_berkas*.py` |
| Dokumen Aktivitas 9 berkas (7 per kunjungan + Triase + SOP Cito sebagai acuan) | Sudah | `services/bedah_dokumen.py`, `tests_bedah_dokumen.py` |

## 3. Verifikasi yang dijalankan hari ini

```bash
# worktree .worktrees/bedah-go-live (origin/master eee7a46)
PYTHONUTF8=1 ../../.venv/Scripts/python.exe manage.py test \
  pasien.tests_bedah_* pasien.tests_tindakan_poli* pasien.tests_ibs_* \
  klinis.tests_poli_bedah_* akreditasi.tests_seed_indikator_bedah akreditasi.tests_pusat_berkas* \
  --noinput -v 1
# Ran 1264 tests in 1369.323s — OK  (45 modul tes Bedah + 3 modul pendukung)
```

Cakupan angka: 45 modul `pasien/tests_bedah_*.py` + `klinis/tests_poli_bedah_*.py`, ditambah `tests_tindakan_poli*`, `tests_ibs_*`, `tests_seed_indikator_bedah`, `tests_pusat_berkas*`.

Regresi Jantung di commit yang sama: 31 modul `pasien/tests_poli_*.py` → **Ran 639 tests in 564.330s — OK**. `makemigrations --check --dry-run` → "No changes detected"; `manage.py check` → "System check identified no issues (1 silenced)".

## 4. Keputusan yang menunggu user/klinisi (kode sudah jadi, nilainya bawaan)

| # | Keputusan | Nilai bawaan sekarang | Letak | Dampak bila diubah |
|---|---|---|---|---|
| 1 | Target 8 indikator unit Bedah | batas minimal rentang docx: 80/60/100/100/80/85/0/80 | `akreditasi/management/commands/seed_indikator_unit_bedah.py:41` dst | ubah angka di seed lalu `seed_indikator_unit_bedah`; target manual yang sudah diubah pengguna tidak ditimpa |
| 2 | Durasi puasa pra-operasi | cairan jernih ≥ 2 jam, makanan padat ≥ 6 jam (ASA) | `pasien/services/asesmen_pra_bedah.py:18-19` | ubah dua konstanta + tes `tests_bedah_prabedah_service.py` |
| 3 | Isi master IDNT | fixture `fixtures/master_idnt.json` berisi **0 butir**; DRP 56 butir | `klinis/management/commands/seed_master_idnt.py` | perlu sumber resmi PERSAGI/RS; tanpa itu panel IDNT tetap kosong |
| 4 | Definisi "dokter jaga" untuk eskalasi nilai kritis | dokter di rantai unit `IGD` atau `SUBSTITUTE` aktif pada episode | `pasien/services/eskalasi_kritis.py:21,44` | ubah `UNIT_DOKTER_JAGA` atau fungsi `dokter_jaga` + tes `tests_bedah_eskalasi_kritis.py` |
| 5 | Data milik RS | kosong: tarif CBG, nilai rujukan lab, daftar LASA/High Alert | `services/nilai_rujukan.py:82`, `services/shadow_billing.py:42-43`, `management/commands/impor_paket_cbg.py` | impor Excel lewat perintah yang sudah ada; tanpa itu tampil "belum ditetapkan" |
| 6 | Regulasi dicabut tetap ditampilkan dengan lencana "Dicabut" + pengganti | sudah begitu (`PP 47/2021` → `PP 28/2024`, `KMK 1128/2022` → `KMK 1596/2024`) | `akreditasi/pusat_berkas_regulasi.py:22-38` | konfirmasi saja; bila tidak mau, sembunyikan baris `DICABUT` |
| 7 | Perawat mengisi Lapis 1 sebelum DPJP ditetapkan (S13) | **Selesai 2026-12-19**: diperbolehkan hanya `RAJAL_BEDAH`, peran `PERAWAT`, Langkah 1–6 | `pasien/services/poli_rbac.py` (`LAPIS1_TANPA_DPJP`, `boleh_tanpa_dpjp`, `dpjp_tunggal`), `services/igd_assessment_workflow.py` (`step` diteruskan ke `authorize_visit`), `docs/adr/0003-poli-bedah-lapis1-tanpa-dpjp.md` | Langkah 7–10, dokter non-DPJP, peran lain, penugasan ambigu, CPPT profesional, Jantung, dan IGD tetap ditolak tanpa DPJP |

## 5. Operasi produksi yang belum dijalankan (bukan celah kode)

Flag di `config/settings.py`: `POLI_BEDAH_WORKFLOW_ENABLED` bawaan `true` (`:53`), `POLI_CONSENT_TTD_WAJIB` bawaan `false` (`:55`), `POLI_DIKTE_ENABLED` `false` (`:58`), `IBS_UNIT_KONSUL_ANESTESI='KSM-ANESTESI'` (`:363`), `IBS_UNIT_PERMINTAAN_DARAH='LAB-BDRS'` (`:364`).

Perintah seed yang perlu jalan di produksi (semua idempoten): `seed_poli_bedah_penunjang`, `seed_tindakan_poli_bedah`, `seed_icd9_poli_bedah`, `seed_poli_bedah_ep`, `seed_indikator_unit_bedah`, `seed_master_idnt`, `seed_master_drp`, `seed_draf_regulasi_bedah`, `seed_draf_spo_poli_bedah`, `seed_tautan_regulasi_eksternal`.

Data yang hanya boleh diisi pihak RS: tarif paket CBG + aturan pemetaan (impor Excel `impor_paket_cbg`), nilai rujukan lab per usia/jenis kelamin (`impor_nilai_rujukan`), daftar High Alert/LASA formularium (flag `ProdukFarmasi.flags`), kuota `JadwalDokterPoli`, penandaan `ItemPenunjang.butuh_consent`. Konfigurasi lain: `SystemConfig.idle_lock_menit` (bawaan 10), `POLI_CONSENT_TTD_WAJIB` diaktifkan setelah pelatihan petugas.

## 6. Keterbatasan penilaian ini

- Tidak membuka basis data produksi; status seed produksi diambil dari catatan plan 2026-12-12 dan perlu dikonfirmasi ulang.
- Uji peramban Playwright langkah 1–10 Bedah + regresi Jantung tidak dijalankan pada sesi ini (dijadwalkan di plan, Fase D).
- Kesamaan docx dengan kutipan 2026-12-12 diperiksa lewat pencocokan paragraf (42 paragraf >70 karakter tidak cocok persis; semuanya akibat pemecahan tabel, bullet gabungan, dan anonymisasi nama).
