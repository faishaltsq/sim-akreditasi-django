# PMKP Program Kerja v5 Completion & Operational Rollout Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement any code tasks after human approval. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Verify production readiness and close the remaining operational, governance, and legacy-wording gaps for the PMKP Program Kerja v5 module already merged on `origin/master` (`5df90b8`).

**Architecture:** Reuses the complete `akreditasi/proker_*` subsystem already on `origin/master` (PR #42, #55–#63). No new models or creation of Fase 0–10 views/services are planned; work is restricted to verifying live production state, running idempotent `.github/workflows/operasi-produksi.yml` operations with user approval, cleaning up the superseded branch check, and aligning legacy `LaporanMutu` `"Komite Mutu"` governance wording only if confirmed by the hospital.

**Tech Stack:** Django 6.1, Python 3.12, PostgreSQL (Supabase + RLS), Supabase Storage REST, Chart.js, reportlab, openpyxl, `python-docx`, Playwright (`qa/uji_peramban/pmkp_fase*.py`), GitHub Actions (`operasi-produksi.yml`).

**Spec:** `origin/master:docs/superpowers/specs/2026-12-12-pmkp-program-kerja-unit-design.md` (P1–P30, R1–R19), `origin/master:docs/sumber/2026-12-12-kutipan-proker-v5.md`, `origin/master:docs/analisis/2026-12-24-pmkp-proker-v5-nilai-ulang.md`.

## Source Audit Matrix (`origin/master` `5df90b8` vs DOCX v5)

| DOCX v5 Requirement | Status in `origin/master` (`5df90b8`) | Verified Evidence | Remaining Gap / Note |
| --- | --- | --- | --- |
| Top-right menu: Program Kerja scoped by access/unit | **Built** | `templates/akreditasi/proker/_menu_topbar.html` (`proker_program_daftar`, `proker_kapasitas`, `indikator_dashboard`, grouped programs, `proker_struktur`, `proker_penugasan`) | Verify in production after unit mapping (`petakan-jenjang-proker`). |
| Top-right menu: uploaded documents list & PDF download | **Built** | `templates/akreditasi/proker/_menu_dokumen.html` (`pusat_berkas_unduh`, `pusat_berkas`) | Verify real documents exist in production Pusat Berkas. |
| Left panel: Regulasi dropdown (SK, Panduan, SPO), multi-upload (`filename = doc name`), view/download PDF next to name | **Built** | `templates/akreditasi/proker/_panel_kiri.html` (`data-unggah-langsung`, `kelompok_unggah`, `_tautan_dokumen.html`) | Note: this lives inside the **Program Kerja** screen left panel (Zone 2A), not the global `templates/includes/sidebar.html`. Confirm placement meets user expectation. |
| Menu & charts: TT, BOR, AvLOS, TOI, BTO, auto visit volume, IMUT achievement | **Built** | `proker_urls.py` (`proker_kapasitas`, `proker_kapasitas_segarkan`), `akreditasi/proker_services/kapasitas.py`, `templates/akreditasi/proker/kapasitas_dasbor.html`, `static/js/proker_grafik.js` | **Data dependency:** BOR/AvLOS/TOI/BTO only populate for inpatient rooms whose `Ruangan.unit_kerja` FK is mapped by admin. |
| Ch. 1: PMKP unit roles (PJ/Ka. Unit, Pengumpul Data, Validator Data) | **Built** | `PenugasanPMKP` in `akreditasi/proker_models.py`, routes `proker_penugasan*` | **Ops dependency:** Real L1–L3 structural officials must be assigned by admin in Control Center; test accounts should be deactivated via `akun-uji-proker-nonaktif` after UAT. |
| Ch. 2 Stage 1: 5 ward data groups + multi-doc upload (PDF/video) | **Built** | `akreditasi/proker_services/data_unit.py` (`KELOMPOK_DATA` 5 groups, `MANUAL_PER_KELOMPOK` 17 fields), `tahap_data.html`, direct upload tickets | Live Supabase direct-upload limit (> 4.5 MB bypassing Vercel limit) should be smoke-tested in production. |
| Ch. 2 Stage 2: Validation (PMKP 5 >= 90%), grading, Berita Acara, RCA <= 45d | **Built** | `TAHAP_TEMPLATE[2] = 'akreditasi/proker/tahap_validasi.html'`, `ValidasiDataIndikator`, `bav_pdf.py`, `validasi_sahkan`, `insiden_grading` | Confirm 3 validation methods and 7/14/45/45-day SLA defaults with mutu team (`[konfirmasi]`). |
| Ch. 2 Stage 3: Histogram, Pareto, Run/Control chart, 4-method benchmarking, efficiency | **Built** | `TAHAP_TEMPLATE[3] = 'akreditasi/proker/tahap_analisis.html'`, `statistik.py` (`run_chart`, `p_chart`, `histogram`, `pareto`, `disparitas_shift`), `BenchmarkIndikator`, `proker_views_analisis.py` | Confirm whether external hospital peer benchmark datasets will be supplied. |
| Ch. 2 Stage 4: Profile, Background, Purpose (manual + editable AI) | **Built** | `TAHAP_TEMPLATE[4] = 'akreditasi/proker/_isian_bab.html'`, `proker_views_ai.py`, `ai.py` | Production AI is gated by `SystemConfig.ai_enabled`, `ai_enable_proker`, and DeepSeek API key. |
| Ch. 2 Stage 5: Top 10 problems, USG (1–5), Gap EP, RCA, FMEA, Risk Register | **Built** | `TAHAP_TEMPLATE[5] = 'akreditasi/proker/tahap_masalah.html'`, `MasalahUnit`, `kandidat.py`, `prioritas.py` | Confirm USG rubric defaults with mutu team (`[konfirmasi]`). |
| Ch. 2 Stage 6: 5 IMUT selection, 20-element Kamus, targets 2026/2027, supervisor approval | **Built** | `TAHAP_TEMPLATE[6] = 'akreditasi/proker/tahap_indikator.html'`, `ProgramIndikator`, `TargetIndikator`, `CapaianTahunanManual`, `dokumen_kamus.py` (`proker_unduh_kamus`) | Confirm dimensions of the 5 sample indicators (`R19`). |
| Ch. 2 Stage 7: BSC 4 perspectives, activities, 12-month Gantt, RAB, TOR upload/download + AI, xlsx export | **Built** | `TAHAP_TEMPLATE[7] = 'akreditasi/proker/tahap_kegiatan.html'`, `SasaranBSC`, `KegiatanProker`, `ItemRAB`, `TorKegiatan`, `ekspor_xlsx.py` (`rab_xlsx`, `renop_xlsx`) | **Scope note:** `"billing keuangan"` in DOCX is intentionally implemented as `rab.xlsx` / `renop.xlsx` export, **not** live integration to a hospital billing/finance system. |
| Ch. 2 Stage 8: Pelaksanaan table (month 1–12, done/not done + reason), UANG multi-doc, EP link, report PDF | **Built** | `TAHAP_TEMPLATE[8] = 'akreditasi/proker/tahap_pelaksanaan.html'`, `PelaksanaanKegiatan`, `laporan_kegiatan_pdf.py`, `bukti_ep` | Verify real EP links use active STARKES 2024 catalogue. |
| Ch. 2 Stage 9: Monthly Monev (tgl 1–5), UANG PDF, traffic light, L4→L1 roll-up, RCA/5-Why + RTL/CAPA | **Built** | `TAHAP_TEMPLATE[9] = 'akreditasi/proker/tahap_monev.html'`, `RapatMonev`, `RencanaTindakLanjut`, `lampu.py`, `rtl.py`, `evaluasi.py` | Confirm traffic light alignment: PMKP uses 100/85 while Integrated Control uses 90/70 (`status_band`). |
| Ch. 2 Stage 10: Unit performance score (1–50 red, 51–85 green, 86–100 blue) | **Built** | `TAHAP_TEMPLATE[10] = 'akreditasi/proker/tahap_kinerja.html'`, `kinerja.py` (`BOBOT = 40/30/15/15`, `kategori`) | Confirm `BOBOT` 40/30/15/15 (`[konfirmasi]`). |
| Ch. 3: L1–L4 hierarchy & lean approval without committee | **Built** | `ProgramKerja`, `PersetujuanProker`, `struktur.py`, `alur.py`, `petakan_jenjang_proker` | Legacy `LaporanMutu` (`akreditasi/risiko_models.py:1174`, `akreditasi/mutu_laporan.py:821,890`) still says `"Komite Mutu"` (see Task 3). |
| Ch. 5: 11-chapter Program Kerja generator + L4 RK-UNIT sheet + Evidence Vault | **Built** | `dokumen.py` (`BAB_11`), `dokumen_unit.py`, `render_docx.py`, `render_pdf.py`, `paket_bukti.py` | Verify output visually in production with real mapped units. |
| Ch. 8: Ward mandatory documents (Regulasi/Panduan/SPO/Rekaman) | **Built** | `dokumen_wajib.py` (14 categories: 4 Regulasi, 3 Panduan, 4 SPO, 3 Rekaman), `0091_kategori_dokumen_wajib_bangsal.py` | Admin/unit uploads real PDFs into Pusat Berkas and links them. |
| Satisfaction survey instrument (16 items D1–D3, P1–P3, G1–G3, F1–F3, T1–T4 + suggestions) | **Built** | `seed_proker_master.py` (`SURVEI-RANAP-1`, 16 items), `proker_views_survei.py`, `survei.py`, migrations `0092`–`0095` | **Gap:** Only inpatient (`SURVEI-RANAP-1`) exists. Outpatient (`RAJAL`) survey instrument is not in the DOCX and does not exist yet. |
| Next-year cycle rollover (`N -> N+1`) | **Built** | `program.py` (`STATUS_BISA_DILANJUTKAN`), `proker_program_tahun_berikut`, `siklus_konfirmasi.html` (PR #63) | Already merged in `5df90b8`. |

## Global Constraints

- Base any code branch on `origin/master` (`5df90b8` or newer after Poli Bedah merge), never on root `feat/poli-jantung-v22`.
- All production operations in `.github/workflows/operasi-produksi.yml` require explicit user approval before dispatch.
- Do not modify `LaporanMutu` status codes (`DISETUJUI`) in a breaking way; label changes require reviewing tests referencing `"Komite Mutu"`.
- Vercel request/response ceiling is 4.5 MB; keep direct-to-Supabase upload flow for large PDFs and videos.
- Do not enable `ai_enable_proker` in production without user approval and a verified DeepSeek API key.
- Local tests run one group at a time; full regression runs on GitHub Actions.

## Review Focus

1. **Unverified live production state:** All checks in this plan inspected git trees only, not the live Supabase database. Task 1 must run read-only `status-migrasi` and `petakan-jenjang-proker-dry-run` before claiming any table or unit mapping is applied in production.
2. **Legacy `LaporanMutu` committee wording vs new Program Kerja lean flow:** Changing labels in `akreditasi/risiko_models.py` and `akreditasi/mutu_laporan.py` touches migrations and existing tests; do not change without stakeholder decision (Task 3).
3. **Inpatient room mapping gaps:** `BOR/AvLOS/TOI/BTO` silently display `"tidak tersedia"` for rooms with `Ruangan.unit_kerja=None`. Admin must map real rooms before claiming full automation.
4. **Test accounts left active in production:** Verify `akun-uji-proker-nonaktif` is run once UAT finishes so dummy approvers cannot sign real hospital work programs.
5. **Global sidebar vs module left-panel placement:** The DOCX mentions `"Di side kiri ada regulasi..."`. It exists in `_panel_kiri.html` inside `/proker/program/<id>/`, not in `templates/includes/sidebar.html`. Confirm this placement satisfies stakeholders before altering global navigation.

---

### Task 1: Verify Live Production Migrations, Unit Mapping, and Master Seed

**Files:**
- Inspect (no edits): `.github/workflows/operasi-produksi.yml`
- Reference: `akreditasi/management/commands/petakan_jenjang_proker.py`, `akreditasi/management/commands/seed_proker_master.py`

**Interfaces:**
- Consumes: GitHub Actions manual dispatch workflow `operasi-produksi.yml` (`environment: production`).
- Produces: Recorded verification report of live migrations (`0073`–`0095`), `UnitKerja` L1–L4 mapping counts, and `seed_proker_master` counts (`SasaranBSC` = 4, `InstrumenSurvei` = `SURVEI-RANAP-1`, `ButirSurvei` = 16).

- [ ] **Step 1: Obtain user approval** to dispatch read-only and idempotent ops workflows in production.
- [ ] **Step 2: Dispatch `status-migrasi` and `petakan-jenjang-proker-dry-run`** in `.github/workflows/operasi-produksi.yml`.
  Expected: `akreditasi` migrations through `0095_survei_koreksi` show `[X]`; dry-run prints L1–L4 mapping counts without writing.
- [ ] **Step 3: If unmapped units exist and user approves, dispatch `petakan-jenjang-proker`** (creates encrypted `UnitKerja` backup artifact first).
  Expected: exit 0, summary shows mapped L1–L4 counts and preserves `jenjang_proker_manual=True` rows.
- [ ] **Step 4: Dispatch `seed-proker-master`** (idempotent; does not reactivate disabled rows).
  Expected: exit 0; 4 BSC objectives and `SURVEI-RANAP-1` with 16 items confirmed.
- [ ] **Step 5: Run `akun-uji-proker-nonaktif`** if test accounts from UAT are still active and user confirms UAT is closed.
  Expected: exit 0; all 6 test accounts deactivated and assignments ended.

---

### Task 2: Reconcile Superseded Remote Branch `origin/uji/pmkp-fase1`

**Files:**
- Inspect: `origin/uji/pmkp-fase1` (`9af1795`) vs `origin/master:qa/uji_peramban/pmkp_fase1.py`

**Interfaces:**
- Consumes: git history of `origin/uji/pmkp-fase1`.
- Produces: Decision to close/delete `uji/pmkp-fase1` (no merge) if superseded by `origin/master`.

- [ ] **Step 1: Inspect the single commit diff**

```bash
git show --stat origin/uji/pmkp-fase1
git diff origin/master..origin/uji/pmkp-fase1 -- qa/uji_peramban/pmkp_fase1.py
```
Expected: confirm whether `pmkp_fase1.py` on `origin/master` already covers everything in `9af1795` (PR #63 updated `pmkp_fase1.py`).

- [ ] **Step 2: Ask user before deleting remote branch**; do not merge stale test code into `master`.

---

### Task 3: Stakeholder Confirmation Gate (Decisions Before Any Code Change)

Do **not** write code for these items until the hospital/user decides:

| ID | Decision Needed | Current Behaviour in `origin/master` | Files Touched Only If Changed |
| --- | --- | --- | --- |
| G1 | Replace `"Komite Mutu"` label in legacy `LaporanMutu` with structural mutu role? | `LaporanMutu` status `DISETUJUI` still displays `"Disetujui Komite Mutu"` | `akreditasi/risiko_models.py:1174`, `akreditasi/mutu_laporan.py:821,890`, related tests + migration |
| G2 | Keep two L2 divisions (`BID-YANMED`, `BID-KEP`) or merge into one as in DOCX Ch. 3? | Separate L2 divisions | `akreditasi/proker_services/struktur.py` + `petakan_jenjang_proker` + admin review |
| G3 | Confirm `[konfirmasi]` defaults: Depkes bands (BOR 60–85%, AvLOS 6–9d, TOI 1–3d, BTO 40–50/yr), USG rubric, Stage 10 weights (40/30/15/15), incident SLA (7/14/45/45d), 5 sample indicator dimensions (`R19`), traffic-light gap (PMKP 100/85 vs Integrated Control 90/70) | Active as defaults | `akreditasi/proker_services/{kapasitas,prioritas,kinerja,insiden,lampu}.py`, `akreditasi/kontrol_data.py` |
| G4 | Turn on `SystemConfig.ai_enable_proker` in production? | Off unless explicitly toggled by admin (`ai_proker_aktif()` checks `ai_enabled`, `ai_enable_proker`, and API key) | Admin DB config + 1 supervised smoke test (no code edit needed) |
| G5 | Real `"billing keuangan"` integration or keep `rab.xlsx`/`renop.xlsx` export? | `ekspor_xlsx.py` exports xlsx only | New separate integration spec if external finance API is specified |
| G6 | Add left-sidebar global shortcut to Regulasi/SK/Panduan/SPO? | Located in `_panel_kiri.html` inside `/proker/program/<id>/` (not global sidebar) | `templates/includes/sidebar.html` (if requested) |
| G7 | Outpatient (`RAJAL`) satisfaction survey instrument? | Only inpatient `SURVEI-RANAP-1` exists (DOCX has inpatient only) | New spec required with verified outpatient items |
| G8 | Map real inpatient `Ruangan.unit_kerja` FKs and assign real L1–L3 officials | Dependent on hospital HR/ward master data | Django Admin / Control Center (data entry) |

---

### Task 4: Optional Production Smoke Check (After Task 1)

**Files:**
- Reference: `qa/uji_peramban/pmkp_fase10.py`, `templates/akreditasi/proker/_menu_topbar.html`, `templates/akreditasi/proker/_menu_dokumen.html`

- [ ] **Step 1: Verify live UI routes as authorized user** (read-only smoke):
  - Top-right `Program Kerja` dropdown loads `/proker/`, `/proker/kapasitas/`, and `/indikator-mutu/`.
  - Top-right `Dokumen` dropdown lists uploaded documents and downloads PDF (`pusat_berkas_unduh`).
  - `/proker/program/<id>/` left panel lists SK/Panduan/SPO, shows view/download links next to filenames, and allows multi-upload (test one file > 4.5 MB only in staging/approved test unit, then clean up via `hapus-berkas-uji-proker`).
  - `/proker/survei/kelola/<uid>/` displays `SURVEI-RANAP-1` with 16 items and QR print page.
  - Export endpoints respond `200`: `dokumen.pdf`, `dokumen.docx`, `kamus.pdf`, `rab.xlsx`, `renop.xlsx`, `paket-bukti.pdf`.
- [ ] **Step 2: Record results** in `docs/qa/` with date and commit hash, noting any unmapped rooms or missing real officials.

## Explicitly NOT in This Plan

- Do **not** recreate Fase 0–10 tables, views, templates, or services — they already exist on `origin/master` (`5df90b8`).
- Do **not** fix the 85 pre-existing PostgreSQL baseline test failures referenced in `2026-12-24-pmkp-proker-v5-nilai-ulang.md` inside this rollout plan (track separately).
- Do **not** touch Poli Spesialis Bedah or Poli Jantung code in this plan.

---

## Execution Status (2027-01-01)

### Done (Verified Live & Git)
- **Task 1 (read-only & idempotent ops via `.github/workflows/operasi-produksi.yml`):**
  - `status-migrasi` (`53128256492`, success): `pasien` migrations through `0089_rls_consent_tindakan_poli` show `[X]`. (Workflow prints `tail -40`, so earlier `akreditasi`/`klinis` lines scrolled above stdout.)
  - `petakan-jenjang-proker-dry-run` (`53128259507`, success): mapping already applied in production (earlier run `51546995111` on 2026-12-24 with encrypted backup) — Jenjang 1: `1`, Jenjang 2: `11`, Jenjang 3: `27`, Jenjang 4: `56`, `Diubah: 0`, `Dilewati (manual): 0`, `Tidak terpetakan: 67` (non-proker sub-areas/beds/organs).
  - `seed-proker-master` (`53131975817`, success): `Sasaran BSC: 4 dibuat, 0 diperbarui, 0 tetap`; `Instrumen survei: 1 dibuat, 0 diperbarui, 0 tetap`; `Butir survei: 16 dibuat, 0 diperbarui, 0 tetap`.
  - `akun-uji-proker-nonaktif` (`53176924698`, success): all 6 UAT accounts (`uji.dirut`, `uji.ka.irin`, `uji.ka.irj`, `uji.kabid.yanmed`, `uji.pj.bangsal`, `uji.validator.pmkp`) deactivated (`6 akun uji ditutup.`).
- **Task 2 (`origin/uji/pmkp-fase1`):** Verified strictly older than `origin/master:qa/uji_peramban/pmkp_fase1.py` and deleted remotely (`9af179514a8d5687d6745df4d5093c124ec4ac16`), confirmed absent via `git ls-remote origin`.

### Not Done, Needs User Confirmation / Governance / Hospital Data
- **Task 3 (`G1`–`G8` decisions):** Awaiting hospital/stakeholder confirmation (`Komite Mutu` legacy label in `LaporanMutu`, L2 division split, `[konfirmasi]` defaults, `ai_enable_proker`, billing xlsx vs API, global sidebar link, outpatient survey instrument, real `Ruangan.unit_kerja` + L1–L3 official mapping).
- **Task 4 (Production smoke check):** Unauthenticated HTTP check verified (`/accounts/login/` → `200`, `/proker/` → `302`, `/proker/kapasitas/` → `302`, `/pasien/rajal/?poli=Poli+Bedah` → `302`, `/pasien/farmasi/` → `302`); authenticated UI smoke check of topbar menus, upload/download, survey QR, and exports remains open.
