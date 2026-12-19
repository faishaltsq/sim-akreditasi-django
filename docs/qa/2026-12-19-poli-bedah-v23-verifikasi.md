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

## 4. Belum dijalankan

- Uji peramban Playwright langkah 1–10 Bedah dan regresi Jantung (Fase D plan).
- Operasi produksi: seed, impor data RS, flag (`POLI_CONSENT_TTD_WAJIB`, `idle_lock_menit`) — Fase C plan, menunggu izin user.
- Enam keputusan lain (B1–B6) masih memakai nilai bawaan.
