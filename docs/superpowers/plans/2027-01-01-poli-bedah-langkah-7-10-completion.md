# Poli Spesialis Bedah Steps 7–10 Completion & Delta Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge the completed Steps 7–10 Poli Spesialis Bedah branch (`origin/feat/bedah-langkah-7-10`, `aa87da8`) into `master`, run production rollout safely, and deliver the remaining unbuilt/partial code items from the 2026-12-25 document that do not depend on missing hospital data or third-party APIs.

**Architecture:** Reuses the existing `RAJAL_BEDAH` workflow engine on `origin/feat/bedah-langkah-7-10` (`pasien/poli_workflow_views.py`, `pasien/schemas_bedah.py`, `pasien/asuhan_models.py`, `pasien/services/*`, `klinis/services/ai_bedah_draf.py`, `templates/pasien/_poli_*`). Zero duplication of the 52 commits already implemented and CI-verified on `aa87da8`. Poli Jantung (`RAJAL_JANTUNG`) and IGD behavior must remain untouched.

**Tech Stack:** Django 6.1, Python 3.12, PostgreSQL (Supabase + RLS), SQLite for local unit tests, vanilla JS (`static/js/poli-*.js`), Playwright (`qa/uji_peramban/bedah_*.py`), GitHub Actions.

**Spec:** `origin/feat/bedah-langkah-7-10:docs/sumber/2026-12-25-kutipan-pembenaran-bedah-langkah-7-10.md` (K-1 through K-321). Prior implementation plan: `origin/feat/bedah-langkah-7-10:docs/superpowers/plans/2026-12-25-poli-bedah-langkah-7-10.md`. Verification evidence: `origin/feat/bedah-langkah-7-10:docs/qa/2026-12-25-poli-bedah-langkah-7-10.md`.

## Source Audit Matrix (`origin/feat/bedah-langkah-7-10` `aa87da8` vs DOCX)

| DOCX Section | Root `feat/poli-jantung-v22` (`e19edab`) | `origin/master` (`5df90b8`) | `origin/feat/bedah-langkah-7-10` (`aa87da8`) | Remaining Delta |
| --- | --- | --- | --- | --- |
| **Step 7 — Lapis 1 vs Lapis 2 separation, lab/rad/PA/pra-anestesi dropdown L1–L3, reference tooltip, billing split, critical alert, external order, brochure, consent** | Missing (`RAJAL_JANTUNG` only; no Lapis 2 fields) | Built v2.3 base, but all 7 fields sat in Lapis 1 and order dropdown was hidden from nurses | **Built & verified** (`_poli_penunjang_bedah*.html`, `usulan_penunjang.py`, `brosur_penunjang.py`, `consent_penunjang.py`, `ttd_consent.py`, migrations `0083`–`0086`) | **Partial:** `K-35` timestamps not printed on medical record PDF. **Data:** `K-9` real ref values, `K-14`–`16`/`K-36`–`38` tariff splits, `K-19` signed brochure text. |
| **Step 8 — Replacement: Manual/Master/AI provenance, DPJP + nurse + gizi + apoteker + fisioterapis + psikolog + rohaniawan, ICD-10 surgical, SDKI/SLKI/SIKI, IDNT (PES), DRP, Urgency classification + triggers** | Missing (`RAJAL_JANTUNG` cardiac choices only) | Partial (nurses blocked at Step 8, nursing care lived in Step 9, AI disabled stub, no psychologist/chaplain professions) | **Built & verified** (`_poli_bedah_langkah8*.html`, `asuhan_models.py`, `asuhan_ppa.py`, `ai_bedah_draf.py`, `accounts/0010`, `pasien/0081`–`0082`) | **Partial:** `K-60` provenance per entity (not per column), `K-84` DRP read-only in pharmacy queue without review-close action, `K-99` no electronic Sisrute/BPJS dispatch, `K-179` speech/OT/anesthetist nurse lack dedicated profession types. |
| **Step 9 Lapis 1 — 6 care plan categories (follow-up, SDKI/IDNT/DRP summary, e-Resep/CDSS, IBS scheduling, KE education + teach-back + PDF, AKP control/e-SKDP)** | Missing (Jantung GDMT/SKDP only) | Built v2.3 without category tabs and mixed layers | **Built & verified** (`_poli_bedah_kategori*.html`, `_poli_ibs.html`, `_poli_bedah_rx_rinci.html`, `forms_ibs.py`, `edukasi_kardio.py`) | **Missing:** `K-131` renal/hepatic dose adjustment rules, `K-136` ICD-9-CM search picker in IBS form, `K-170` APM/Mobile JKN auto-reminder integration. **Partial:** `K-118`/`K-142` no electronic Sisrute/blood-bank dispatch, `K-132` no separate pharmacist prescription-review step, `K-158` education PDF saved as visit attachment (not auto-synced to Pusat Berkas). |
| **Step 9 Lapis 2 — Multi-device CPPT (SOAP/ADIME), stylus ICR, voice dictation, QR/TTE, DPJP 24h verification queue, immutable addendum** | Missing surgical mode | Built v2.3 without nurse/profesi auto-pull separation | **Built & verified** (`_poli_cppt_bedah.html`, `cppt_isian_awal.py`, `antrean_verifikasi_cppt.py`, `poli_verifikasi_views.py`, `poli_cppt_contoh_pdf`) | **Missing:** `K-253` batch CPPT verification, `K-272` AI therapy/interaction/fitness recommendation. **Partial:** `K-255` no realtime push notification for verification queue, `K-260`–`264` single responsive form without separate device modes or medical autocomplete dictionary (dictation/ICR browser-dependent). |
| **Step 9 Lapis 3 — Surgical Poli Tindakan ICD-9-CM, SPK/RKK check, laterality, qty, Mini Time-Out, PA trigger, BMHP stock & real-time billing, contextual right panel (PPK/SOP hover preview, consent TTE, AI brochure, multi-upload + combined PDF)** | Missing surgical catalog/panel | Built v2.3 gated on Bedah Minor classification; right panel read Jantung fields | **Built & verified** (`_poli_tindakan_bedah.html`, `_poli_tagihan_bedah.html`, `_poli_right_panel_bedah.html`, `consent_tindakan.py`, `lampiran_gabungan.py`, `tagihan_rincian.py`, `pasien/0087`–`0089`) | **Missing:** `K-320` send brochure via WhatsApp. **Partial:** `K-50`/`K-205`/`K-289` role-level (not per-person SPK/RKK) check, `K-229`/`K-313`–`315` PPK/SOP summary not parsed into indication/contraindication/steps, `K-321` AI brochure reads age group, site, and diabetes only (other comorbidities unread). **Data:** `K-222`/`K-306` INA-CBG packages, `K-223`/`K-307` tariff splits, `K-230` approved consent texts. |
| **Step 10 — Evaluation, disposition & STARKES quality ("belum hidup")** | Locked to DPJP (`FILL_ROLES[10]={DPJP}`) | Locked to DPJP; raw bed ID input; all referral fields always shown | **Built & verified** (`_poli_bedah_langkah10.html`, `bedah_penutupan.py`, `tests_bedah_langkah10_hidup.py`, Playwright 22/22 pass) | No missing Step 10 core items remain. Only post-merge rollout needed. |

**Prior CI Baseline (from committed report `docs/qa/2026-12-25-poli-bedah-langkah-7-10.md`, 2026-12-27):**
- `pasien`: 3,170 SQLite tests (0 failed on `b06e5ab`), 3,129 PostgreSQL tests (20 failed, all baseline).
- `klinis`: 120 SQLite (0 failed), 96 PostgreSQL (25 failed, all baseline).
- `accounts`: 101 SQLite (0 failed), 101 PostgreSQL (0 failed).
- `sdm`: 877 SQLite (14 baseline), 877 PostgreSQL (34 baseline).
- `akreditasi`: 2,904 SQLite (0 failed).
- Browser tests (`bedah_langkah_7_10` + `bedah_fase4`–`bedah_fase9`): 171 PASS / 0 FAIL on `e09f73f`; `bedah_langkah_7_10` rerun 22 PASS / 0 FAIL on `b06e5ab`.

## Global Constraints

- Only `RAJAL_BEDAH` behavior may change; all `pasien/tests_poli_*.py` (Jantung) and IGD tests must stay green without modification.
- Enforce authorization in services (`get_visit`, `authorize_visit`, `authorize_step`, `poli_rbac`), never only in templates; unauthorized role returns HTTP 403.
- Finalization, medical signature, and addendum remain DPJP-only (`ADR 0003` preserved).
- Do not fabricate clinical numbers, reference ranges, drug interaction rules, tariffs, or INA-CBG rules. Display `"belum ditetapkan"` when hospital master data is absent.
- Every new table requires a separate RLS migration following `pasien/migrations/0080_rls_paket_inacbg.py`. Migrations are additive only.
- Indonesian UI copy without em dashes (`—`), without internal step codes (`S9-L1-09`), minimum 48×48 px touch targets on mobile controls, and zero horizontal scroll at 375 px.
- Run local tests one group at a time from the fresh worktree root; run full SQLite + Postgres + Playwright regression in GitHub Actions.
- Run `python manage.py collectstatic` in its own commit whenever `static/` changes.

## Review Focus

1. **Batch CPPT verification (`K-253`) accidentally verifying stale or wrong-DPJP notes:** Every selected note ID must be locked, re-checked through `verify_cppt(actor, note_id, expected_version, request_id)`, and report per-note success/conflict/failure instead of skipping silently or throwing 500. (Task 2)
2. **IBS ICD-9-CM search (`K-136`) leaking unauthenticated catalog data or letting free-text bypass validation:** Endpoint must require `@login_required` + `@require_patient_module('rajal')` and cap results (max 20); `JadwalOperasiForm` validation remains authoritative on submit. (Task 1)
3. **WhatsApp brochure send (`K-320`) leaking PHI or double-sending:** Never send free-text diagnosis/clinical notes over WA without consent; use `kirim_pesan_wa` with an idempotency key and throttle, and handle `simulated`/`throttled`/`duplicate` modes cleanly in UI. (Task 3)
4. **Medical-record PDF timestamps (`K-35`) breaking existing layout or omitting missing timestamps:** Render `"-"` / `"belum tercatat"` when sample-received or validated timestamp is `None`, never `"None"` or empty crash. (Task 4)
5. **Production deploy running `pasien/0081`–`0089` and `accounts/0010` before `seed-poli-bedah`:** Verify RLS policies and `anon`/`authenticated` denials immediately after deploy, and run `seed-poli-bedah` with a valid `--reviewer` before announcing go-live. (Phase 0)

---

## Phase 0 — Merge & Rollout Completed Branch (`aa87da8`)

### Task 0: Merge `origin/feat/bedah-langkah-7-10` into `master` & Roll Out Seed

**Files:**
- Branch: `origin/feat/bedah-langkah-7-10` (`aa87da8`) → `origin/master` (`5df90b8`)
- Workflow: `.github/workflows/operasi-produksi.yml`
- Migrations applied on cold start: `accounts/migrations/0010_profesi_psikolog_rohaniawan.py`, `pasien/migrations/0081_asuhan_ppa.py` through `pasien/migrations/0089_rls_consent_tindakan_poli.py`

- [ ] **Step 1: Confirm clean merge readiness** (already verified `git merge-tree --write-tree` exit 0, fast-forwardable from `5df90b8`). Obtain user approval to merge PR for `feat/bedah-langkah-7-10` into `master`.
- [ ] **Step 2: Merge PR on GitHub** (wait for deploy cold-start migrations to finish).
- [ ] **Step 3: Dispatch `status-migrasi` in `.github/workflows/operasi-produksi.yml`.**
  Expected: `accounts` `0010` and `pasien` `0081`–`0089` show `[X]`. Verify RLS enabled and `anon`/`authenticated` lack table privileges on new tables (`asuhan_ppa`, `usulan_order_penunjang`, `ttd_consent_penunjang`, `consent_tindakan_poli`).
- [ ] **Step 4: Dispatch `seed-poli-bedah` with valid `--reviewer <username>`** (user approval required).
  Expected: exit 0; new Step 7 catalog items and `butuh_consent` flags populated idempotently.
- [ ] **Step 5: Run manual post-deploy check (`C4` from 2026-12-19 go-live plan):** open `/pasien/rajal/?poli=Poli Bedah`, open an episode at Steps 7, 8, 9, 10 as both Nurse and DPJP; confirm Lapis 1 vs Lapis 1 + 2 differ at Step 7, Step 8 allows nursing care entry, Step 9 shows categories/CPPT/actions/right panel, and Step 10 controls are live.
- [ ] **Step 6: Optionally create psychologist & chaplain test accounts** only if user wants to UAT those two new profession choices in web UI.

---

## Phase 1 — Unbuilt Code Items (Ready After Phase 0 Merge)

Branch each task (or bundle cleanly) from fresh `origin/master` **after** Task 0 completes.

### Task 1: IBS ICD-9-CM Search Picker (`K-136`)

**Files:**
- Modify: `pasien/urls.py`
- Modify: `pasien/ibs_views.py` (add `api_icd9_master`)
- Modify: `templates/pasien/_poli_ibs.html` (attach `<datalist>` / picker to `#ibs-icd9` and fill `#ibs-tindakan` when chosen)
- Modify: `static/js/poli-bedah.js` (wire debounced fetch)
- Test: `pasien/tests_bedah_ibs_tiket.py`

**Interfaces:**
- Consumes: `klinis.models.MasterIcd9` (`kode`, `nama`, `invasif`, `requires_consent`), existing `api_icd10_master` convention (`pasien/views.py:686`).
- Produces: `GET /pasien/api/icd9-master/?q=<term>` → `200 JSON` `[{"kode": str, "nama": str, "invasif": bool, "requires_consent": bool}]` (max 20 items, empty list if `len(q) < 2`).

- [ ] **Step 1: Write failing tests** in `pasien/tests_bedah_ibs_tiket.py` (add 4 methods):
  - `test_api_icd9_master_requires_login_and_rajal_module` (unauthenticated → 302; non-rajal user → 403)
  - `test_api_icd9_master_filters_kode_and_nama_and_caps_20` (creates 25 `MasterIcd9` rows, asserts max 20 returned, matches both `kode` without dots and `nama` case-insensitively)
  - `test_api_icd9_master_short_query_returns_empty` (`q=a` → `[]`)
  - `test_ibs_template_exposes_icd9_search_url` (renders Step 9 IBS section, checks `data-icd9-url` points to `pasien:api_icd9_master`)
- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_ibs_tiket --noinput`
  Expected: FAIL (`NoReverseMatch` / missing `api_icd9_master`).
- [ ] **Step 3: Implement `api_icd9_master`** in `pasien/ibs_views.py` (add module-level imports `from django.http import Http404, JsonResponse` and `from pasien.decorators import require_patient_module`) and register `path('api/icd9-master/', ibs_views.api_icd9_master, name='api_icd9_master')` in `pasien/urls.py`.

```python
@login_required
@require_patient_module('rajal')
@require_GET
@never_cache
def api_icd9_master(request):
    """Pencarian MasterIcd9 untuk formulir jadwal operasi IBS (maks. 20 hasil)."""
    from django.db.models import Q, Value
    from django.db.models.functions import Replace
    from klinis.models import MasterIcd9

    q = (request.GET.get('q') or '').strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    q_nodot = q.replace('.', '')
    rows = (
        MasterIcd9.objects
        .annotate(kode_polos=Replace('kode', Value('.'), Value('')))
        .filter(Q(kode__icontains=q) | Q(kode_polos__icontains=q_nodot) | Q(nama__icontains=q))
        .order_by('kode')[:20]
    )
    return JsonResponse([
        {'kode': r.kode, 'nama': r.nama, 'invasif': r.invasif,
         'requires_consent': r.requires_consent}
        for r in rows
    ], safe=False)
```
  Wire `data-icd9-url="{% url 'pasien:api_icd9_master' %}"` on `#ibs-icd9` in `templates/pasien/_poli_ibs.html` and add a 250 ms debounced lookup in `static/js/poli-bedah.js` that populates selectable results without blocking manual edits. Verify `node --check static/js/poli-bedah.js`.
- [ ] **Step 4: Run tests to verify pass**
  Run: `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_ibs_tiket --noinput`
  Expected: `0 failed`, exit code 0.
- [ ] **Step 5: Run `collectstatic` (separate commit) and commit**
  `feat(bedah): pencarian kode ICD-9-CM pada formulir jadwal operasi IBS`

---

### Task 2: Batch CPPT Verification (`K-253`)

**Files:**
- Modify: `pasien/services/antrean_verifikasi_cppt.py` (add `verifikasi_banyak`)
- Modify: `pasien/poli_verifikasi_views.py` (add POST `poli_verifikasi_cppt_batch`)
- Modify: `pasien/urls.py`
- Modify: `templates/pasien/poli_verifikasi_cppt.html`
- Test: `pasien/tests_bedah_verifikasi_batch.py` (new)

**Interfaces:**
- Consumes: `antrean_verifikasi_cppt.berlaku_untuk(user)`, `antrean_verifikasi_cppt.catatan_menunggu(user)`, `professional_cppt.verify_cppt(actor, note_id, expected_version, request_id)`.
- Produces:
  - `verifikasi_banyak(actor, items: list[tuple[int, int, str]]) -> dict` returning `{'ok': list[int], 'gagal': list[{'note_id': int, 'error': str}]}`.
  - `POST /pasien/rajal/verifikasi-cppt/batch/` accepting repeated `note` values encoded as `<note_id>:<version>` and per-row CSRF-protected submission with explicit confirmation.

- [ ] **Step 1: Write failing tests** in `pasien/tests_bedah_verifikasi_batch.py` (add 5 methods, copying fixture setup from `pasien/tests_bedah_lebar_cppt.py` / `pasien/professional_test_support.py`):
  - `test_batch_verifies_multiple_waiting_notes_for_active_dpjp`
  - `test_batch_rejects_non_doctor_with_403`
  - `test_batch_rejects_note_belonging_to_other_dpjp_without_stopping_valid_notes`
  - `test_batch_reports_version_conflict_per_note_without_500`
  - `test_batch_empty_selection_redirects_with_warning_message`
- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_verifikasi_batch --noinput`
  Expected: FAIL (`ImportError` / route missing).
- [ ] **Step 3: Implement `verifikasi_banyak` and view**

```python
# pasien/services/antrean_verifikasi_cppt.py (append)
from uuid import UUID
from django.core.exceptions import PermissionDenied, ValidationError
from .igd_assessment_workflow import WorkflowConflict
from .professional_cppt import verify_cppt


def verifikasi_banyak(actor, items):
    """Verifikasi beberapa CPPT menunggu satu per satu via ``verify_cppt``.

    ``items`` adalah daftar ``(note_id, expected_version, request_id)``.
    Kegagalan satu catatan dicatat tanpa menggagalkan catatan sah lainnya.
    """
    if not berlaku_untuk(actor):
        raise PermissionDenied('Antrean verifikasi CPPT hanya untuk dokter DPJP.')
    allowed_ids = set(catatan_menunggu(actor).values_list('pk', flat=True))
    ok, gagal = [], []
    for note_id, expected_version, request_id in items:
        if note_id not in allowed_ids:
            gagal.append({'note_id': note_id, 'error': 'Catatan tidak berada pada antrean Anda.'})
            continue
        try:
            verify_cppt(actor, note_id, expected_version, UUID(str(request_id)))
            ok.append(note_id)
        except (PermissionDenied, ValidationError, WorkflowConflict, ValueError) as exc:
            gagal.append({'note_id': note_id, 'error': str(exc)})
    return {'ok': ok, 'gagal': gagal}
```
  In `templates/pasien/poli_verifikasi_cppt.html`, add a checkbox per row (`name="note" value="{{ item.note.pk }}:{{ item.note.version }}"`, 48×48 px touch target, accessible label) and submit button `"Verifikasi catatan terpilih"` posting to `pasien:poli_verifikasi_cppt_batch` with `uuid4()` request IDs generated server-side per submitted row (never reusing one key across rows). Keep the individual `"Baca dan verifikasi"` link on every row.
- [ ] **Step 4: Run tests to verify pass**
  Run: `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_verifikasi_batch pasien.tests_bedah_lebar_cppt --noinput`
  Expected: `0 failed`, exit code 0.
- [ ] **Step 5: Commit**
  `feat(bedah): verifikasi CPPT sekaligus dari antrean DPJP`

---

### Task 3: Send Supporting Brochure via WhatsApp (`K-320` / `K-231` / `K-319`)

**Files:**
- Modify: `pasien/poli_workflow_views.py` (add `poli_brosur_kirim_wa`)
- Modify: `pasien/urls.py`
- Modify: `templates/pasien/_poli_right_panel_bedah.html` (add `"Kirim brosur ke WhatsApp"` POST button when patient phone exists)
- Test: `pasien/tests_bedah_brosur_wa.py` (new)

**Interfaces:**
- Consumes: `pasien.services.whatsapp.kirim_pesan_wa(nomor, pesan, jenis_pesan=..., kunjungan=..., idempotency_key=...)`, `get_visit(..., service_line='RAJAL_BEDAH')`, `authorize_step(request.user, visit, 9, 'fill')`, `brosur_penunjang` / `edukasi_kardio`.
- Produces: `POST /pasien/kunjungan/<int:pk>/asesmen-poli/brosur/kirim-wa/` sending a generic non-PHI signed/expiring brochure notice or prepared general care link via WhatsApp (never sending raw diagnosis/clinical free-text in plaintext WA). Returns flash message reflecting `mode` (`fonnte`, `waba`, `simulated`, `throttled`, `duplicate`).

- [ ] **Step 1: Write failing tests** in `pasien/tests_bedah_brosur_wa.py` (add 4 methods, mocking `kirim_pesan_wa`):
  - `test_kirim_wa_requires_fill_permission_on_step9` (VIEWER → 403)
  - `test_kirim_wa_rejects_patient_without_phone_number` (flash error, no provider call)
  - `test_kirim_wa_message_omits_diagnosis_and_uses_idempotency_key` (asserts payload excludes diagnosis text and passes non-empty `idempotency_key`)
  - `test_kirim_wa_reports_simulated_and_throttled_modes_clearly`
- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_brosur_wa --noinput`
  Expected: FAIL (`NoReverseMatch`).
- [ ] **Step 3: Implement route, view, and button** with `@login_required`, `@require_POST`, `@never_cache`, reading `visit.pasien.no_hp` (verified on `Pasien` in `origin/feat/bedah-langkah-7-10:pasien/models.py`). Use `idempotency_key=f'brosur-bedah-{visit.pk}-{request.POST.get("request_id", "")}'`.
- [ ] **Step 4: Run tests to verify pass**
  Run: `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_brosur_wa --noinput`
  Expected: `0 failed`, exit code 0.
- [ ] **Step 5: Commit**
  `feat(bedah): kirim pemberitahuan brosur edukasi lewat WhatsApp`

---

### Task 4: Print Unit Timestamps in Medical Record PDF (`K-35`) & Auto-Link Education PDF (`K-158`)

**Files:**
- Modify: `pasien/services/bedah_dokumen.py` and `pasien/pdf_utils.py` (include Order / Sample-Received / Validated timestamps in the supporting-results section of the RM PDF; print `"-"` when null)
- Modify: `pasien/services/edukasi_kardio.py` / `pasien/poli_workflow_views.py` (optional push of saved education PDF metadata into `Pusat Berkas` as draft linked to `KE` EP, reusing `akreditasi/pusat_berkas.py`)
- Test: `pasien/tests_bedah_dokumen.py` (or dedicated test methods matching existing suite)

- [ ] **Step 1: Inspect `bedah_dokumen.py`, `pdf_utils.py`, and `akreditasi/pusat_berkas.py` signatures** before writing edits.
- [ ] **Step 2: Write failing tests** verifying:
  - RM PDF text extraction includes order, received, and validated timestamps when set, and `"-"` when missing (never `"None"`).
  - Saving education PDF creates one idempotent draft entry linked to `KE` without duplicating on repeat export.
- [ ] **Step 3: Implement minimal changes and rerun `pasien.tests_bedah_dokumen*` + `akreditasi.tests_pusat_berkas*`.**
- [ ] **Step 4: Commit** `feat(bedah): cetak jejak waktu penunjang di PDF RM dan arsipkan bukti edukasi KE`.

---

### Task 5: Pharmacist DRP Review Closure (`K-84`) & Prescription Review Step (`K-132`)

**Files:**
- Inspect first: `pasien/pharmacy_views.py`, `templates/pasien/farmasi_antrean.html`, `pasien/asuhan_models.py` (`AsuhanPpa`)
- Design & execute in its own PR because pharmacy queue closure touches `pasien/asuhan_models.py` (new migration + RLS if a new table is introduced for Pharmacist review sign-off).

- [ ] **Step 1: Agree workflow fields with pharmacy** (reviewer identity, timestamp, verdict `SESUAI`/`PERLU_KONFIRMASI_DPJP`, follow-up note, and DPJP acknowledgment).
- [ ] **Step 2: Implement model/migration (+ separate RLS migration), service, view, and pharmacy queue UI** with RBAC tests (only `APOTEKER`/`TTK` per policy; nurses/non-assigned doctors → 403).

---

## Phase 2 — Items Requiring Architectural Spec or External Integration

Do **not** bundle these into Phase 1; each needs a dedicated spec, data source, or external credential:

| Item | Requirement | Blocker / Next Action |
| --- | --- | --- |
| `K-131` | Renal/hepatic dose adjustment CDSS & drug-drug interaction rules | Hospital formulary + licensed clinical interaction/dosing dataset (do not invent clinical thresholds). |
| `K-272` | AI recommendations for therapy adjustment, drug interactions, surgical fitness | Requires `K-131` rule source + clinical safety sign-off + `ai_enable_poli` approval. |
| `K-170` | APM / Mobile JKN auto-slot booking & automated patient reminders | Requires BPJS Antrean / Mobile JKN production credentials and cron scheduling. |
| `K-99`, `K-118`, `K-142` | Electronic Sisrute / BPJS referral & Blood Bank API dispatch | Requires external API specs & credentials (manual tickets + printouts already work). |
| `K-50`, `K-205`, `K-289` | Per-person SPK/RKK action authorization (beyond role-level) | Depends on complete individual RKK records in `sdm.PrivilegeSnapshot` / `PenugasanKlinis`. |
| `K-179` | Dedicated profession types: Speech Therapist, Occupational Therapist, Anesthetist Nurse | Needs `accounts` migration + `sdm` profession taxonomy alignment + RBAC matrix update. |
| `K-60` | Per-column input provenance (currently per diagnosis/note/draft/step) | Schema design decision: JSON map vs audit log granularity vs performance cost. |
| `K-229`, `K-313`–`315` | Structured PPK/SOP hover summary (indication, contraindication, key steps) | Requires hospital PPK/SOP metadata curation or structured document fields. |
| `K-255` | Realtime push notifications for DPJP verification queue | Decide transport (polling badge vs SSE/WebSocket vs WA alert). |
| `K-260`–`264` | Dedicated Desktop/Tablet/Phone UI modes & surgical autocomplete dictionary | Curate hospital-approved surgical smart-phrases; verify ICR/dictation on real target tablets/stylus. |
| `K-321` | Expand AI wound brochure beyond age group, site, and diabetes | Add structured comorbidity mapping after clinical sign-off. |

## Phase 3 — Real Hospital Data (`B5` / `C2` Open Gate)

Currently demo/dummy rows are noted in `docs/superpowers/plans/2026-12-19-poli-bedah-v23-go-live.md` (`C2`) and must **never** be used for real claims/billing:

- [ ] Replace dummy `klinis_nilairujukan` (17 rows) via `python manage.py impor_nilai_rujukan <xlsx>` and have Lab Head sign off (`K-9`).
- [ ] Replace dummy `pasien_paketinacbg` (8 rows) & `pasien_aturanpemetaancbg` (11 rows) via `python manage.py impor_paket_cbg <xlsx>` (`K-222`, `K-306`).
- [ ] Populate tariff splits (Jasa Pelaksana/Expertise, Sewa Alat/BHP/Reagen) (`K-14`–`16`, `K-36`–`38`, `K-223`, `K-307`).
- [ ] Flag `LASA` / `High Alert` on real `ProdukFarmasi` catalog rows.
- [ ] Upload and sign real PPK/SOP PDFs, informed consent texts (`K-230`), and brochure texts (`K-19`).

## Explicitly NOT in This Plan

- Do **not** rewrite Steps 7–10 from scratch — they already exist and pass CI on `origin/feat/bedah-langkah-7-10` (`aa87da8`).
- Do **not** modify `RAJAL_JANTUNG` (Poli Jantung) or IGD workflows while executing Tasks 0–5.
- Do **not** merge `fix/keamanan-audit-master`, `fix/keamanan-audit-item6`, or `fix/penunjang-bedah` inside this plan; review them in their own PRs.
- Do **not** fix the pre-existing PostgreSQL baseline test failures (`pasien` 20, `klinis` 25, `sdm` 34) inside feature tasks.

---

## Execution Status (2027-01-01)

### Done & Merged / Rolled Out
- **Task 0 (PR #64 merge & production seed):**
  - PR #64 (`feat/bedah-langkah-7-10`, `aa87da8`) merged to `master` as `ec9aafd4d6a876084f4bd27f3629a5f1020ffcba`. `master` CI passed (`53128214203` Security Tests, `53128214192` Clinical Regression Gate).
  - `status-migrasi` (`53128256492` & `53131975817`, success): `pasien` migrations `0050`–`0089` (including `0089_rls_consent_tindakan_poli`) all `[X]`.
  - `seed-poli-bedah` with clinical reviewer `monsiskami` (`53132251942`, success): `Katalog Poli Spesialis Bedah` 0 new / 15 updated categories, **25 new / 25 updated items**; `seed_tindakan_poli_bedah` 9 actions / 30 BMHP components (all ICD-9-CM matched); `seed_draf_regulasi_bedah` 0 created / 6 skipped; `seed_poli_bedah_ep` 16 assessment rules / 2 procedure rules (`Bab tanpa sumber: tidak ada`).
- **Tasks 1–4 (`K-136`, `K-253`, `K-320`, `K-35` — PR #65):**
  - Branch `feat/bedah-langkah-7-10-delta` (`04cb3f131da09dd97815ad00b7eea95dfcbe4323`) merged to `master` as `9f0ba956df37d025abe4ce8d37647e28c0311036`.
  - PR #65 CI and `master` push CI passed: `Security Tests` (`53131927228`, success), `Clinical Regression Gate` (`53131927216`, success).
- **Task 5 (`K-84` only — Pharmacist DRP review closure, branch `feat/bedah-drp-telaah`):**
  - Implemented zero-migration closure via `asuhan_ppa.tutup_telaah_drp` (metadata stored in `AsuhanPpa.isi['telaah_farmasi']`, preserved across subsequent Step 8 edits, audited via `AuditLog` with `aksi_farmasi='TELAAH_DRP'`, displayed in `rincian()`), `POST /pasien/farmasi/drp/<pk>/telaah/` (`pharmacy_views.drp_telaah`, enforcing `@require_patient_module('farmasi')` + `PharmacyServiceGrant` before object lookup), and inline form in `templates/pasien/farmasi_antrean.html`.
  - Updated `DrpDiAntreanFarmasiTest.test_catatan_aktif_tampil_lengkap` (previously asserted read-only absence of form/button/input) to assert the `drp_telaah` form contract.
  - Local checks: `makemigrations --check --dry-run` ("No changes detected"), `manage.py check` ("System check identified no issues (1 silenced)"), combined run `124/125` (single error in new test fixture `'MENUNGGU'` status fixed to `status_awal`), rerun `pasien.tests_bedah_drp_telaah` `5/5 OK`.

- **Task 5 (`K-132` — pharmacist prescription review step, branch `feat/bedah-resep-telaah`):**
  - Implemented zero-migration pharmacist prescription review (`PKPO 5 & 6`): `telaah_resep` / `authorize_apoteker_telaah` in `pasien/services/prescriptions.py` (Apoteker-only + `PharmacyServiceGrant` for `serving_unit_id`, validates `SESUAI`/`PERLU_KONFIRMASI_DPJP`, does not bump `ResepElektronik.version` or `status`, stores `AuditLog` `action='telaah_resep'` and updates `catatan_apoteker` when provided), `POST /pasien/farmasi/resep/<resep_pk>/telaah/` (`pharmacy_views.resep_telaah`, 403 before lookup for non-pharmacists / TTK / no-grant users), `riwayat_farmasi` in `pasien/services/resep_tagihan.py`, expandable `Obat` button on all statuses plus `Jejak Waktu Resep (PKPO 5 & 6)` strip and Apoteker-only review form in `templates/pasien/farmasi_antrean.html`, dynamic caption in `templates/pasien/poli_workflow.html`, and `resep_jejak_waktu_baris` in `pasien/services/bedah_dokumen.py` (RM PDF).
  - Local checks: `manage.py check` ("System check identified no issues (1 silenced)"), `makemigrations --check --dry-run` ("No changes detected"), combined regression run (`106/106` existing tests passed; `2` fixture errors in new `tests_bedah_resep_telaah.py` fixed), rerun `pasien.tests_bedah_resep_telaah` `5/5 OK`.

### Not Done, Needs Live Manual Check / Design / Hospital Data
- **Task 0 Step 5 (`C4` manual UI check):** Verify `/pasien/rajal/?poli=Poli Bedah` Steps 7–10 manually in production as Nurse and DPJP.
- **Phase 2 (`K-131`, `K-272`, `K-170`, `K-99/118/142`, `K-50/205/289`, `K-179`, `K-60`, `K-229/313-315`, `K-255`, `K-260-264`, `K-321`) & Phase 3 (`B5`/`C2` real hospital data):** Blocked on hospital datasets, clinical sign-off, or external API credentials.

### Skipped on Purpose
- **Task 4 (`K-158` — copying signed education PDF to Pusat Berkas):** Deliberately **not** implemented as public `Pusat Berkas` storage. Signed patient education PDFs contain PHI (patient name, No. RM, signature images), while `akreditasi/pusat_berkas.py` uses a public Supabase bucket readable by all profiled staff/superusers. `pasien/services/edukasi_kardio.py` already keeps the PDF private in `LampiranAsesmen` and appends a reference note to `KE` `KorelasiEpAsesmen` rows. A de-identified or private-access vault design is needed if stakeholders still want automated Pusat Berkas indexing.
