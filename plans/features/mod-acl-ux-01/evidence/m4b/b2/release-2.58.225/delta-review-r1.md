# Delta review — release 2.58.225 (MOD-ACL-UX-01 M4B B2)

- Reviewer: independent delta review, 2026-11-21 (+12:00).
- Candidate: release/mod-acl-m4b2-2.58.225 @ **1b7d43333b5be8fcbceff2fc82ff8436e5947e9d** (pushed to origin).
- Product: **db92c73ce122ee09a461696ba4d0a8c69b07cbb6**; content/bump: **75b92f31d17c11ff111708b19564cb9fef978f8f**; base/rollback: **275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa** / 2.58.224.
- Review artifact of the feature candidate: review-r1.md, sha256 e8b957b8c625ab179cdd356e7fdd6b3911a292e90b2707d13a22508b5f6ca8ff — matches the file at the tip; verdict APPROVED_FOR_RELEASE_PREPARATION.
- Verdict: **APPROVED_FOR_DEPLOY**. Blockers: none.

```json
{
  "review": "MOD-ACL-UX-01 M4B B2 — delta review of release 2.58.225",
  "candidate": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "branch": "release/mod-acl-m4b2-2.58.225",
  "product_sha": "db92c73ce122ee09a461696ba4d0a8c69b07cbb6",
  "content_bump_sha": "75b92f31d17c11ff111708b19564cb9fef978f8f",
  "base_sha": "275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa",
  "version": "2.58.225",
  "schema": 48,
  "ddl": 0,
  "verdict": "APPROVED_FOR_DEPLOY",
  "blockers": [],
  "covered_ids": [
    "MAC-S6-306", "MAC-S6-309", "MAC-S6-331", "MAC-S6-332",
    "MAC-S6-333", "MAC-S6-334", "MAC-S6-335", "MAC-S6-336",
    "MAC-S6-344", "MAC-S6-345 (partial)", "MAC-S6-346 (RFL)",
    "MAC-S6-347", "MAC-S6-FUN-01", "MAC-S6-FUN-02", "MAC-AC-14",
    "MAC-AC-15 (partial)", "MAC-S15-01", "MAC-S15-02", "MAC-S0-11 (rest)"
  ],
  "non_blocking": [
    {"id": "NB-3", "status": "open", "class": "candidate-caused polish", "evidence": "last-call image-only prints the static sentence and imageNote repeats it"},
    {"id": "NB-4", "status": "open", "class": "polish", "evidence": "D3 explain is shown even when intents > 0"},
    {"id": "NB-5", "status": "open", "class": "polish", "evidence": "empty execPreview keeps checkedAt from a failed/absent request"},
    {"id": "NB-6", "status": "open", "class": "edge", "evidence": "correlation with only tool steps yields state=ok and no primary rows"},
    {"id": "BL-1", "status": "open", "class": "pre-existing", "evidence": "_funnels_cached key without chat_id; global-admin only"},
    {"id": "OBS-320-HEALTH-WRAP", "status": "open", "class": "BACKLOG_ONLY", "evidence": "at 320 the added version/checked-at line wraps to 3 lines; no horizontal overflow"},
    {"id": "OBS-EMPTY-TOP-CARD", "status": "open", "class": "BACKLOG_ONLY pre-existing", "evidence": "empty rounded card above the health card at 390/320 exists on 2.58.224 too"}
  ],
  "deploy_conditions": [
    "Deploy the actual checkout 1b7d43333b5be8fcbceff2fc82ff8436e5947e9d (branch tip); the deploy-time manifest must record deployed_sha = 1b7d43333… and version 2.58.225.",
    "After deploy, bind postdeploy evidence and the B2 rows to that deployed SHA; do not claim VERIFIED for live-only rows."
  ],
  "postdeploy_remaining": [
    "health 200, version 2.58.225, deployed SHA == manifest/checkout, schema 48 (no migration), journal identity/errors, settings and chat overrides unchanged, disk audit/cleanup",
    "real PG telemetry: D1 latency_ms/l1_failure_mode/l1_finish_reason on real plan_meta rows (absent -> null/unknown, not 0)",
    "real /api/memory/intel-funnels: domains/same_cohort=false/explain on live data, 0 intents vs N publications",
    "real TMA 1440/390 Browser Use on deployed bytes; observer 6 KPI/no funnel, last call ok/empty/503, scope isolation",
    "MAC-S6-345/MAC-AC-15 remain partial (no full trace page); MAC-S6-346 natural image-only event is RFL, do not fabricate",
    "W10/W15 full tools keep pre-existing non-B2 failures; do not claim a full green"
  ],
  "proof_limitations": [
    "No production deploy/SSH/live TMA in this review; Playwright/Browser Use use a synthetic API stand with candidate bytes.",
    "The full W15 tool did not finish on my stand (hung after 138 screenshots); the committed run1/run2 (73/72, 0 status/observer keywords) and the independent W3/B2 e2e cover the B2 surface. The W15 Python token test fails identically on 275a1b7c (pre-existing).",
    "Browser Use was not re-run on the assembly; r1's Browser Use proof is reused because product bytes are identical, and fresh Playwright screenshots were inspected (observer 1440 byte-identical to the committed evidence).",
    "Real plan_meta/D3 fields were not checked against production PG; that is postdeploy."
  ]
}
```

## 1. Lineage and product equality

- git show -s: tip 1b7d43333 has parent 75b92f31d; 75b92f31d parent bebe11e32; bebe11e32 parent 09ef444d8; 09ef444d8 parent db92c73ce; db92c73ce parent 275a1b7c. Single-parent commits, git rev-list --merges 275a1b7c..1b7d43333 = 0; git rev-list --count = 5; merge-base = 275a1b7c.
- git diff --name-only db92c73ce..1b7d43333 -- web services handlers web/api database.py migrations prompts tools — **empty**. Product bytes equal the approved candidate.
- git diff --name-only 09ef444d8..1b7d43333 -- web services handlers database.py migrations prompts tools — **empty** (0 lines).
- git diff --name-only 75b92f31d..1b7d43333 | grep -v '^plans/' — **empty**: the release-evidence commit is docs-only.
- Product delta base→content (git diff --numstat 275a1b7c..75b92f31d -- web) exactly matches tests-2.58.225.json: analytics.py 39/1, memory_overview.py 38/0, app.js 262/78, index.html 249/107, app.css 32/15. No other backend: git diff --name-only 275a1b7c..1b7d43333 -- services handlers prompts migrations database.py = 0.
- No dirty image churn in the release: git diff --name-only 275a1b7c..1b7d43333 contains no w3-evidence-status/w10-sec PNG; the 12 PNGs in the range are new evidence/m4b/b2/shots/status-b2-*.png. The W3 tool's rewrite of 4 tracked PNGs was done in a throwaway worktree and restored (candidate worktree stayed clean).

## 2. Bump 2.58.224 -> 2.58.225

- 75b92f31d: **30 files, 31 insertions / 31 deletions**; no web/product file.
- Byte-level check (git blobs, 30/30): 29 files differ **only** by 2.58.224 -> 2.58.225 (4 escaped JS pins included); config/settings.py differs only in the version substring and the new changelog entry (APP_VERSION = "2.58.225"; the code part is identical after the version substitution). BOM/CRLF mismatches: **0** — settings.py keeps UTF-8 BOM + 3645 CRLF; the rest keep their original endings.
- git diff --check 75b92f31d^ 75b92f31d rc=0. git diff --check 275a1b7c..1b7d43333 -- web tests tools rc=0. The full-range diff still flags CRLF/trailing whitespace in evidence JSON/docs — exactly NB-1, docs-only.
- node --check web/app.js rc=0.

## 3. Tests on the bumped tip (independent run, candidate worktree)

Environment: Python 3.12.0 (.venv of the project), Node v24.16.0, Playwright 1.62.x.

| Batch | Result |
|---|---|
| Mandatory 24-file pytest (exact list from tests-2.58.225.json) | **386 passed, 0 failed** |
| D1/D3 + regression (5 files) | **94 passed, 0 failed** (NB-1 counter confirmed) |
| Targeted node 6 files | **6/6 rc=0** with all six ...-OK markers |
| Broad JS tests/js/*_test.js | **127 files, 124 passed, 3 failed** — evol_cog_scene, round1025_ia_routing, ur_ui_settings |
| Version pins 24 Python | **856 passed / 4 failed** — the exact 4 node IDs recorded in the evidence |
| Version pins 4 JS | **4/4 rc=0** |
| B1 Playwright e2e | **138 checks, 0 failures** |
| B2 Playwright e2e | **92 checks, 0 failures**; 1920/1440/1280/768/390/320; console empty; report all-true |
| W3 status e2e | **W3-STATUS-E2E-OK**; observer_kpis/no-funnel/observed 420/domains/entities true, console_errors [] |
| W10 sections e2e | **3 failures** — modules catalog 1280/390 and scoped toggle |
| W15 composition e2e | independent run did not complete (hung at close after 138 screenshots); committed output inspected: run1 73 / run2 72 failures, **0 lines with status/observer/funnel/KPI/dossier/exec** |
| W15 Python token test | 14 passed / 1 failed (test_role_classes_have_no_literal_geometry) — **same failure on 275a1b7c** |
| Schema smoke | independent temp SQLite DatabaseService.initialize(): **user_version 48, schema_migrations 48/48**, 284 schema objects |

Baseline reproduction on 275a1b7c (B1 worktree): the same **4 pin failures**, the same **3 broad-JS files**, the same **3 W10 checks**, and the same W15 Python test failure. Schema dump of base and candidate is byte-identical (sqlite_master hash 22796080d60f129d…, 284 objects, same table set) → DDL delta 0.

## 4. Manifest / rollback / runbook

- Independent tools/release_manifest.py --dry-run at 75b92f31d with a documented prior 275a1b7c/2.58.224: deployed_sha=75b92f31d…, version=2.58.225, previous_sha=275a1b7c…, previous_version=2.58.224, dirty_tracked=false, schema 1. Matches manifest-dry-run.json.
- Independent dry-run at the actual tip 1b7d43333: deployed_sha=1b7d43333…, version 2.58.225, dirty false, previous 275a1b7c/2.58.224 — so the deploy-time manifest will bind the actual checkout.
- rollback.json: rollback/base 275a1b7c / 2.58.224, content tip 57e123db7, schema 48, DDL 0, no data/settings action, rollback command + manifest/restart checks — consistent.
- postdeploy-runbook-2.58.225.md: health/version/identity, schema, manifest/journal, settings, disk audit/cleanup, B2 live matrix, B2/B1/W3 tools, Browser Use desktop/390, rollback. Covers the required checks.

## 5. Own counterexamples (temp detached worktree at 1b7d43333, restored after each)

1. D1 _opt_float: None -> 0.0 for missing plan_meta.latency_ms — test_d1_latest_is_nullable_for_rows_without_plan_meta **fails** (0.0 is None); restored.
2. D1 malformed value: except -> 0.0 — test_d1_latest_malformed_latency_is_null_not_zero **fails**; restored.
3. Reintroduce .funnel-grid into web/static/app.css — m4b_observer_test.js **fails** (CSS псевдо-воронки удалён), asap8_v63_w3_status_logs_test.js **fails**; restored.
4. Add a 7th KPI to the observer array — both observer tests **fail** (KPI не больше шести / не больше 6 KPI); restored.

All mutations produced expected red; restore returned dirty=0. This confirms the tests discriminate the contract rather than pass tautologically.

## 6. UI/visual review

- Playwright fresh run: 6 viewports, 6 KPI, 0 funnel, 2 entities, top reasons/decisions counts, D3 explain, no horizontal overflow, health version/checked-at, last-call ok/empty/503/image-only, chat-scope switch; console/network clean. Screenshots inspected: 1440 observer full page, 390/320 health, 503 and image-only last call.
- Previous Browser Use proof from review-r1.md is reused because the product bytes are identical; no separate Browser Use artifact exists for B2. This is recorded as a proof limitation.
- Observed and classified:
  - **NB-3 reproduced**: image-only line repeats "Это вызов изображения, а не текстовый LLM-вызов" (static + imageNote). Non-blocking per the task; B3 follow-up.
  - **OBS-320-HEALTH-WRAP (BACKLOG_ONLY)**: at 320 the new Версия/проверено line wraps to 3 lines; no clipping/overflow, values readable. Polish, not a contract breach.
  - **OBS-EMPTY-TOP-CARD (BACKLOG_ONLY, pre-existing)**: an empty rounded card above the health card at 390/320 exists identically on 2.58.224 (status-five-ribbons-mobile_390.png); unrelated to B2.
- No color-only state: warn cells keep text/hint; reason details are text; last-call unknown states are text.

## 7. Findings

### Blockers
None. No B2 contract breach, no candidate regression, no security/data/concurrency defect. Auth on /analytics/usage/latest remains requires_global_admin; /memory/intel-funnels keeps its global-admin check; D1 fields come from the R17-sanitized plan_meta whitelist (latency_ms numeric, l1_failure_mode/l1_finish_reason enum ≤64); D3 domains adds only counters plus a fixed explanation; UI renders all values via Vue text interpolation (no v-html).

### Non-blocking / backlog
- NB-3, NB-4, NB-5, NB-6, BL-1 — as recorded in review-r1; not fixed.
- OBS-320-HEALTH-WRAP, OBS-EMPTY-TOP-CARD — backlog only.

### Incidentals
- The full W15 tool hung in my environment; not reproducible as a product defect. The committed output has no status/observer/funnel/KPI lines, and the W15 Python token test fails identically on base.

## 8. Postdeploy boundary

This is APPROVED_FOR_DEPLOY for the assembly, not VERIFIED. Live-only rows (real PG telemetry, real D3 data, real TMA/Browser Use, natural image-only) remain postdeploy; MAC-S6-345/MAC-AC-15 stay partial (no full trace page), MAC-S6-346 stays RFL. Deploy the exact tip 1b7d43333 and record its SHA in the manifest.
