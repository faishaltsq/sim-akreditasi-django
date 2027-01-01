# PMKP v5 and Poli Spesialis Bedah Roadmap (2027-01-01)

> **For agentic workers:** This roadmap sequences two independent completion plans and reconciles the repository's branch/worktree state before any implementation begins. Do not duplicate task code here; execute the linked component plans individually.

## Purpose & Attachment Hash Reconciliation

Both attachments supplied on 2027-01-01 were hashed and compared against the source extracts already committed in this repository:

| Attachment | Size | SHA-256 Prefix | Repo Extract Compared | Delta |
| --- | ---: | --- | --- | --- |
| `Modul_Lengkap pmkp _Perencanaan_Proker_Insiden_ARima_RS_Monsiska-v5.docx` | 104,654 B | `f3d5cc16f120e6e5` | `origin/master:docs/sumber/2026-12-12-kutipan-proker-v5.md` | **No new text requirements.** Only merged table header cells repeated across columns by `python-docx` extraction differed from the Markdown table formatting. Headers/footers match the v5.0 title. |
| `Lakukan pembenaran di menu polispesialis bedah.docx` | 895,295 B | `fd5266c4b40ef417` | `origin/feat/bedah-langkah-7-10:docs/sumber/2026-12-25-kutipan-pembenaran-bedah-langkah-7-10.md` | **0 missing lines.** Exact match with K-1 through K-321 requirements. |

**Conclusion:** Neither document introduces a new feature specification. Both require **completion/delta execution** (merge, rollout, remaining gaps, and hospital data), **not** greenfield creation.

## Verified Git & Branch State (as of 2027-01-01)

Remote heads verified via read-only `git ls-remote`:

| Ref | Commit | Status vs `origin/master` | Relevance |
| --- | --- | --- | --- |
| `HEAD` (root workspace, `feat/poli-jantung-v22`) | `e19edab` | **497 commits behind** `origin/master` (1 commit behind `origin/feat/poli-jantung-v22` `3a2888b`) | **Stale checkout.** Contains neither PMKP Program Kerja nor Poli Bedah v2.3 code. Do **not** build from root HEAD. |
| `origin/master` | `5df90b8` | Trunk (`Merge PR #63 feat/pmkp-fase10`) | Contains **all** PMKP Fase 0–10 (`akreditasi` migrations `0073`–`0095`) and Poli Bedah v2.3 go-live baseline (`pasien` migrations through `0080`). |
| `origin/feat/bedah-langkah-7-10` | `aa87da8` | **52 commits ahead, 0 behind** `origin/master`; merge-base is `5df90b8`; `git merge-tree --write-tree` exit 0 (`d6dbf76`) | **Ready to merge (clean fast-forward).** Contains the full Steps 7–10 Poli Bedah overhaul (`accounts` `0010`, `pasien` `0081`–`0089`). |
| `origin/feat/bedah-ai-draf`, `origin/feat/bedah-langkah8`, `origin/feat/bedah-resep`, local `feat/bedah-akhir` | various | Ancestors of `origin/feat/bedah-langkah-7-10` | Already folded into `origin/feat/bedah-langkah-7-10`. Archive/delete only after PR merge. |
| `origin/fix/keamanan-audit-master` | `46806a0` | 4 commits ahead of `origin/master`, not in `bedah-7-10` | Separate security PR track (audit item 6 + `tests_bedah_kritis` CI gate). Review independently. |
| `origin/fix/keamanan-audit-item6` | `bd7a894` | 2 commits ahead of `origin/master`, not in `bedah-7-10` | Overlaps with `fix/keamanan-audit-master` on audit item 6 / storage URL fallback. Reconcile before merging either. |
| `origin/fix/penunjang-bedah` | `fca4f9c` | 1 commit ahead of `origin/master`, not in `bedah-7-10` | Ops helper: assign DPJP to active `RAJAL` visits lacking one. Decide separately before running prod ops. |
| `origin/uji/pmkp-fase1` | `9af1795` | 1 commit ahead of `origin/master` | Superseded? `qa/uji_peramban/pmkp_fase1.py` already exists on `origin/master`. Compare diff before deleting. |

Note: Root workspace also holds untracked scratch files (`cp_*.png`, `scratchpad_v22*.txt`). Leave them untouched during planning.

## Sequencing & Shared Operational Boundaries

Execute in this order so migrations, `operasi-produksi.yml`, and `origin/master` stay strictly serialized:

1. **Gate 0 — Workspace base:** Create fresh worktrees from `origin/master` (never from root `feat/poli-jantung-v22`) for any new feature/completion branch. Do not run two local Django test suites concurrently on this machine; run full regression in GitHub Actions.
2. **Workstream A (Immediate Merge & Rollout) — Poli Bedah Steps 7–10:**
   See [2027-01-01-poli-bedah-langkah-7-10-completion.md](./2027-01-01-poli-bedah-langkah-7-10-completion.md).
   - Merge `origin/feat/bedah-langkah-7-10` (`aa87da8`) into `master` first (clean fast-forward from `5df90b8`).
   - Cold-start deploy applies `accounts/0010` and `pasien/0081`–`0089` (including RLS migrations `0082`, `0084`, `0086`, `0089`).
   - With user approval, run `seed-poli-bedah` via `.github/workflows/operasi-produksi.yml` so new Step 7 catalog items and consent flags populate production.
3. **Workstream B (Operational Rollout & Remaining Decisions) — PMKP Program Kerja v5:**
   See [2027-01-01-pmkp-proker-v5-completion.md](./2027-01-01-pmkp-proker-v5-completion.md).
   - Code for Fase 0–10 is already on `origin/master` (`5df90b8`).
   - Verify production migration state (`status-migrasi`), execute approved `operasi-produksi.yml` actions (`petakan-jenjang-proker-dry-run` → `petakan-jenjang-proker`, `seed-proker-master`, optional `ai_enable_proker` + smoke test, and `akun-uji-proker-nonaktif` after UAT).
   - Resolve stakeholder decisions (structural governance wording replacing `"Komite Mutu"` in legacy `LaporanMutu`, `[konfirmasi]` defaults, and real hospital room-to-unit mapping for BOR/AvLOS/TOI/BTO).
4. **Workstream C (Follow-on Code Enhancements on Poli Bedah, post-merge):**
   - Implement the genuinely unbuilt code items tracked in [2027-01-01-poli-bedah-langkah-7-10-completion.md](./2027-01-01-poli-bedah-langkah-7-10-completion.md) Phases 1–2 (`K-136`, `K-253`, `K-320`, `K-35`, `K-158`, `K-84`) only on fresh worktrees branched after `aa87da8` merges to `master`.
5. **External / Hospital-Data Track (Non-code blocker):**
   - Supply real hospital reference ranges, INA-CBG packages & mapping rules, tariff splits (Jasa Pelaksana / Sarana / BMHP), LASA/High-Alert flags, drug interaction rules, signed PPK/SOP/consent texts, outpatient satisfaction survey instrument, and external API credentials (Sisrute/BPJS/Mobile JKN).

## Component Plans

- **PMKP v5:** `docs/superpowers/plans/2027-01-01-pmkp-proker-v5-completion.md`
- **Poli Spesialis Bedah Steps 7–10:** `docs/superpowers/plans/2027-01-01-poli-bedah-langkah-7-10-completion.md`

## Superseded Prior Plans (Reference Only)

- `origin/master:docs/superpowers/plans/2026-12-12-pmkp-program-kerja-unit.md` — Fase 0–10 implementation completed on `origin/master` (`5df90b8`).
- `origin/master:docs/superpowers/plans/2026-12-24-pmkp-proker-v5-lanjutan.md` — Fase 3B, 3C, and 4–10 merged through PR #63 (`5df90b8`).
- `origin/master:docs/superpowers/plans/2026-12-19-poli-bedah-v23-go-live.md` — Fase A, B1–B4, B6–B7, C1, C3, D completed; only B5/C2 (real hospital data) and C4 (post-deploy manual check) remain open.
- `origin/feat/bedah-langkah-7-10:docs/superpowers/plans/2026-12-25-poli-bedah-langkah-7-10.md` — Tasks 1–12 implemented on `aa87da8`; awaits PR merge, `seed-poli-bedah`, and the Phase 1–2 delta items documented in the new Bedah completion plan.
