# Bukti verifikasi Modul RME Poli Spesialis Bedah v2.3 dan S13 (A4)

Tanggal: 2026-12-19. Basis: `origin/master` `eee7a46` + perubahan S13 di worktree `.worktrees/bedah-go-live` (branch `docs/poli-bedah-v23-go-live`).
Lingkungan: Windows 11, Python 3.12.10, Django 6.1.1 (`.venv` proyek), basis data uji SQLite kosong, `PYTHONUTF8=1`.

## 1. Sebelum perubahan S13 (master murni)

| Perintah | Hasil |
|---|---|
| `manage.py test <45 modul tests_bedah_* + klinis.tests_poli_bedah_* + tests_tindakan_poli* + tests_ibs_* + tests_seed_indikator_bedah + tests_pusat_berkas*>` | `Ran 1264 tests in 1369.323s` — **OK** |
| `manage.py test pasien.tests_poli_*` (31 modul) | `Ran 639 tests in 564.330s` — **OK** |
| `manage.py makemigrations --check --dry-run` | No changes detected |
| `manage.py check` | System check identified no issues (1 silenced) |

Catatan: traceback `RuntimeError: mati` di log suite berasal dari mock yang sengaja gagal untuk menguji fallback `akreditasi/pusat_berkas.py:374` (`Usulan EP lewat AI gagal; memakai kecocokan kata`); tesnya lulus.

## 2. Perubahan S13 (perawat Poli Bedah mengisi Lapis 1 tanpa DPJP)

Berkas:

- `pasien/services/poli_rbac.py`: `LAPIS1_TANPA_DPJP = {1..6}`, `dpjp_tunggal(visit)`, `boleh_tanpa_dpjp(visit, step, user/role)`, `episode_dpjp` memakai `dpjp_tunggal`, `alasan_hanya_baca` memakai aturan yang sama.
- `pasien/services/igd_assessment_workflow.py`: `_authorize_rajal_visit`, `authorize_visit`, `get_visit` menerima `step`; `save_step` meneruskannya; pengecualian hanya bila `boleh_tanpa_dpjp` benar, dan `dpjp_tunggal` tetap dipanggil sehingga penugasan ambigu ditolak.
- `pasien/tests_bedah_soap_rujukan.py`: 4 tes baru + 3 tes SOAP yang tetap 403.
- `pasien/tests_bedah_step12.py`: `test_dpjp_wajib_sebelum_langkah_klinis` disesuaikan (Lapis 1 boleh, Langkah 7 dan `get_visit(write=True)` tanpa `step` tetap ditolak).
- `docs/adr/0003-poli-bedah-lapis1-tanpa-dpjp.md`.

Aturan yang berlaku setelah perubahan:

- Boleh tanpa DPJP: perawat (`PERAWAT`), kunjungan `RAJAL` unit `POLI-BEDAH`, Langkah 1–6.
- Tetap ditolak tanpa DPJP: Langkah 7–10 semua peran; dokter non-DPJP; farmasi/gizi/fisioterapi/kasir; penugasan ambigu; aksi CPPT profesional (`cppt_create`…); Poli Jantung; IGD.

## 3. Setelah perubahan S13

| Perintah | Hasil |
|---|---|
| `manage.py test pasien.tests_bedah_soap_rujukan pasien.tests_bedah_rbac pasien.tests_poli_no_doctor pasien.tests_poli_pembenaran pasien.tests_poli_dpjp` | `Ran 109 tests in 199.112s` — **OK** |
| `manage.py test pasien.tests_bedah_step12` (setelah penyesuaian tes) | `Ran 20 tests in 27.381s` — **OK** |
| suite Bedah penuh (45 modul `tests_bedah_*` + klinis + tindakan poli + IBS + Pusat Berkas) | `Ran 1267 tests in 1404.118s` — **OK** |
| `manage.py test pasien.tests_poli_*` (regresi Jantung, 31 modul) | `Ran 639 tests in 567.151s` — **OK** |
| `manage.py makemigrations --check --dry-run` | No changes detected |
| `manage.py check` | System check identified no issues (1 silenced) |

Putaran antara: suite Bedah pertama setelah perubahan memberi `1267 tests, failures=1` pada `pasien.tests_bedah_step12.BedahRedFlagTest.test_dpjp_wajib_sebelum_langkah_klinis` (masih mengharapkan aturan lama: perawat ditolak di Langkah 2 tanpa DPJP). Tes itu disesuaikan ke aturan S13, lalu suite penuh dijalankan ulang dan hijau (`1267 OK`).

## 4. Fase C: uji lokal perintah seed (SQLite baru, worktree)

Yang berhasil dan terbukti idempoten di putaran ulang:

| Perintah | Putaran 1 | Putaran 2 |
|---|---|---|
| `seed_indikator_unit_bedah` | 8 indikator siap | 8 indikator siap |
| `seed_master_drp` | 56 baris diproses | 56 baris diproses |
| `seed_master_idnt` | 0 baris (fixture kosong, B3 belum diisi) | 0 baris |
| `seed_draf_regulasi_bedah` | 6 dibuat | 0 dibuat, 6 dilewati |
| `seed_draf_spo_poli_bedah` | 3 dibuat | 0 dibuat, 3 dilewati |
| `seed_tautan_regulasi_eksternal` | 4 tautan (KMK 1596/2024 tanpa URL) | 4 tautan |
| `seed_icd9_poli_bedah` | 21 kode dibuat | 21 sudah ada, tidak diubah |
| `seed_tindakan_poli_bedah` | 9 tindakan, 30 komponen BMHP, semua kode ICD-9 cocok | sama |
| `seed_poli_bedah_penunjang --reviewer peninjau_klinis_uji` | 20 kategori, 30 item | 0 baru, 20 diperbarui, 30 item diperbarui |

Prasyarat yang ditemukan (bukan bug, tapi wajib masuk runbook produksi):

- `seed_poli_bedah_penunjang` berhenti `CommandError: --reviewer wajib diisi` tanpa `--reviewer <username>`; tanpa itu item tidak punya peninjau klinis. Unit tujuan default `LAB-BDRS`, `RAD`, `PATOLOGI-MIKRO`, `POLI-JANTUNG` harus ada (bisa `--map KEY=KODE`). Di DB baru lokal, unit `RAD` harus dibuat dulu, di produksi sudah ada.
- `seed_poli_bedah_ep` berhenti `Katalog aktif versi 2022, bukan 2024` lalu `Katalog aktif memuat 110 EP, bukan 800` bila katalog STARKES 2024 belum aktif lengkap. Di lokal, `starkes_2024_cutover --apply --skip-backup-check --reset-scores --fixture fixtures/standar_akreditasi_2024.json` menghasilkan dua katalog aktif (`id=1`, `id=2`) sehingga `lengkapi_katalog_2024` menolak; jalur cutover produksi harus lewat alur aktivasi katalog yang sah, bukan ditambal dari lokal.
- Urutan penting: `seed_icd9_poli_bedah` lebih dulu, `seed_tindakan_poli_bedah` menautkan kode ke master tindakan.

## 5. Fase D: uji peramban Playwright (GitHub Actions)

- Workflow: `uji-peramban.yml`, run **50453376736** (2026-12-19, `success`), ref `docs/poli-bedah-v23-go-live`, skrip `qa/uji_peramban/bedah_fase9.py`.
- Laporan artefak `uji-peramban`: semua butir **LULUS**, 0 galat JavaScript, 0 respons 5xx, 17 halaman dibuka. Rincian butir: lihat `docs/superpowers/plans/2026-12-19-poli-bedah-v23-go-live.md` Fase D.
- Tangkapan layar ada di artefak run tersebut (a1–a12, i1–i4, j1–j2).
- Catatan cakupan: skrip ini tidak menguji skenario S13 (perawat Lapis 1 tanpa DPJP) di peramban; skenario itu dikunci di tes HTTP `pasien/tests_bedah_soap_rujukan.py`.

## 6. Produksi (2026-12-19 setelah PR #43 merge)

- PR #43 merged ke `master` sebagai `3121199` (2026-12-19 06:49 UTC).
- Deployment Vercel Production `8683011434` untuk `3121199`: status **success**; `https://sim-akreditasi-django.vercel.app/accounts/login/` → HTTP 200 (4,2 dtk). Tidak ada migrasi baru di PR ini.
- Cek read-only Supabase produksi (`gwaeuzbbdawbekrmrvfd`):

| Data | Jumlah di produksi |
|---|---|
| `akreditasi_indikatormutu` `IMU-POLBED-*` | 8 |
| `klinis_itempenunjang` `bedah-*` | 30 |
| `klinis_aturanepasesmen` `RAJAL_BEDAH` | 16 |
| `klinis_aturaneptindakan` `RAJAL_BEDAH` | 2 |
| `pasien_tindakanpolimaster` / `pasien_tindakanpoliicd9` | 9 / 21 |
| `klinis_masterdrp` / `klinis_masteridnt` | 56 / 0 (B3 belum diisi) |
| `akreditasi_tautanregulasieksternal` | 4 |
| `akreditasi_evidencefile` | 9 (6 draf regulasi + 3 SPO) |
| `pasien_paketinacbg` / `pasien_aturanpemetaancbg` / `klinis_nilairujukan` | 0 / 0 / 0 (data RS, B5) |

- Unit kerja produksi: `POLI-BEDAH`, `POLI-JANTUNG`, `LAB-BDRS`, `PATOLOGI-MIKRO` ada; **tidak ada `RAD`** — unit radiologi produksi berkode `RAD-IMAGING`. Perbaikan: `klinis/management/commands/seed_poli_jantung_penunjang.py` kini punya `UNIT_ALIASES = {'RAD': ('RAD-IMAGING',)}` untuk pemetaan bawaan (dipakai juga oleh `seed_poli_bedah_penunjang`), jadi seed penunjang ulang tidak butuh `--map`; `--map` eksplisit ke kode yang tidak ada tetap ditolak. Tes: `klinis/tests_poli_bedah_penunjang.py` (`test_radiologi_memakai_alias_rad_imaging_bila_rad_tidak_ada`, `test_map_eksplisit_ke_unit_tidak_ada_tidak_memakai_alias`).
- `SystemConfig`: `idle_lock_menit = 10`, `ai_enable_poli = false`. `POLI_CONSENT_TTD_WAJIB` tetap bawaan `false`.

## 7. Belum dijalankan

- C2 (data RS): impor tarif CBG, nilai rujukan lab, daftar LASA/High Alert, kuota `JadwalDokterPoli`, `butuh_consent` item — menunggu berkas RS. Template kosong siap: `docs/templates/c2/template_nilai_rujukan.xlsx`, `docs/templates/c2/template_paket_cbg.xlsx`, `docs/templates/c2/README.md`. **Dummy demo** (2026-12-19): `docs/templates/c2/dummy/` + produksi terisi 8 paket `UJI-CBG-BDH-*`, 11 aturan, 17 nilai rujukan berlabel DUMMY (nilai rujukan disahkan akun superuser id 1 agar H/L tampil; bukan data resmi).
- C4: cek UI pasca-deploy dengan akun ber-login (tidak dilakukan; butuh kredensial — vault peramban tidak menyimpan akun ARIMA).
- B3 selesai 2026-12-19: `fixtures/master_idnt.json` 36 baris dari SATUSEHAT Platform Kemenkes (Lampiran Terminologi Gizi); tes `klinis.tests_master_asuhan`, `pasien.tests_bedah_asuhan`, `pasien.tests_bedah_asuhan_ui` 69 OK.
