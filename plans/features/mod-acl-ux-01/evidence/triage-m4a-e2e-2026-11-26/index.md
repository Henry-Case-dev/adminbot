# M4A catalog e2e triage on 2.58.250 — regression or stale expectations?

- Date: 2026-11-26 (local), read-only triage; no product/test/tool edits.
- Deployed base: `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba` (2.58.250).
- Tool under test: `tools/ui_mod_acl_m4_catalog_e2e.py` — blob is byte-identical
  in every release checked (`40fe603f0`, `e3467ccb7`, `b01138b55`,
  `af8de2ac6`, `a64ecb89b`; 171 334 B).
- Verdict: **the 4 reported failures are stale tool expectations, not a
  product regression.** They are 2 distinct assertions, each counted twice by
  a tool bookkeeping defect (§7.1). Nothing in UR‑21/UR‑22 (`2.58.249`) caused
  them: both failures already reproduce on `2.58.245`, four releases earlier.

---

## 1. What the two failing checks assert (and where the number comes from)

| Check | Assertion | Provenance of the expected number |
|---|---|---|
| `W2b B2 experience: запросов 3→3 (ожидался 1)` | after opening `#/modules/experience` and clicking the History tab, the fixture counter for `GET /api/memory/lessons` must be exactly `1` before and after the tab click | **hardcoded constant** `e1 == 1 and e2 == 1` (tool line 2470). The counter `B2_GETS["lessons"]` is incremented for every stubbed `/api/memory/lessons` response (line 654) — it aggregates **all consumers** of the endpoint, it is not derived from the catalog or from the API contract |
| `W2b B3 random: рядов чипов 0` | on `#/modules/random/overview` exactly one `[data-workspace-chips]` row and no `[data-overview-chips]` | **hardcoded constant** `chipsRows == 1` (line 2948); `chipsRows` is a live-DOM count `document.querySelectorAll('[data-workspace-chips]').length` (line 2250), i.e. derived from rendered markup, not from `/api/config` |

Both strings appear twice in `failures` because the bucket `hfails` is
already appended by `check()` and is appended again by
`failures.extend(hfails)` (tool lines 511‑515 and 3130) — §7.1.

---

## 2. Bisect (same tool bytes, exact release trees, no product edits)

Each run: detached registered worktree + repo `.venv` python + Playwright,
`MOD_ACL_M4A_SHOTS=<evidence>/shots-*`, full report in `reports/`.

| Version | SHA | failures | `experience_one_fetch` | `random_overview.chipsRows` | other flows |
|---|---|---|---|---|---|
| 2.58.223 | `40fe603f0` | **0** | before=1, after=1 | 1 | green |
| 2.58.228 | `374dc6060` | **2** | before=3, after=3 | 1 | green |
| 2.58.244 | `5621bda8d` | **4** | before=3, after=3 | **0** | green |
| 2.58.245 | `e3467ccb7` | **4** | before=3, after=3 | 0 | green |
| 2.58.248 | `b01138b55` | **4** | before=3, after=3 | 0 | green |
| 2.58.249 | `af8de2ac6` | **4** | before=3, after=3 | 0 | green |
| 2.58.250 | `a64ecb89b` | **4** (two independent runs) | before=3, after=3 | 0 | green |

Transition points (each pinned by the run on that exact release and by the
code change it assembles):

- **2.58.223 → 2.58.228**: lessons count `1 → 3`. Only commit in that range
  touching the endpoint is `29636846e feat(mod-acl): M4B B3 c2 - live
  experience/lessons feed with honest states` (`git log -S"/api/memory/lessons"`
  over `40fe603f0..e3467ccb7` returns exactly that commit).
- **2.58.228/2.58.243 → 2.58.244**: random chips row `1 → 0`. Introduced by
  `1871b40d4 feat(qrng): simplify Randomness main screen (UI-08..10)`
  (commit body: “Removed duplicate workspace header chips for mod_random”).
- Everything unchanged afterwards: 2.58.245 (model swap), 2.58.246–248,
  2.58.249 (UR‑F/UR‑21/UR‑22) and 2.58.250 (backend only) keep the same values.

All other assertions in the tool stay green on 2.58.250 — overview rows/blocks
(random 2 rows/1 block, experience 3 rows/1 block, «уроков: 4 / implemented»),
history rows/keys, filters, deep links, denied/503/empty states, catalog
21 cards/5 groups, 5 viewports.

---

## 3. Attribution

### F1/F2 — `W2b B2 experience: запросов 3→3 (ожидался 1)` → **stale expectation**

Mechanism (verified against the served `app.js` request log,
`req-log-experience-2.58.250.json`): on each entry to `#/modules/experience`
three requests hit the endpoint:

1. `GET /api/memory/lessons?limit=20` (no `x-chat-id`) — M4B B3 feed
   `loadExperienceLessons` (`web/app.js:18018`) fired from the Status-tab enter
   hook (`web/app.js:31203`) before the chat scope resolves;
2. `GET /api/memory/lessons?chat_id=-1001234567890&limit=20` — the same feed
   re-fired after the scope change (`_resetExperienceLessons()` +
   `loadExperienceLessons(false)` at `web/app.js:14440-14445`);
3. `GET /api/memory/lessons?chat_id=-1001234567890` — the **pre-existing**
   Memory/“Опыт и уроки” loader `loadLessons` (`web/app.js:19164`), the single
   request the tool was originally written against.

So the increment is “one new consumer with the already-tolerated cold-start
double fetch” + “one pre-existing consumer”, not a duplicated/looping product
behaviour: no idle growth (`idle` unchanged), no poller, no request after the
tab click. The tool itself already grants the bootstrap allowance to the
sibling check (`W2b B2 factcheck: запросов n→n (bootstrap ≤2)`, lines 2405‑2410,
observed 2 on 2.58.250) but keeps `== 1` for experience. The expectation is
stale since 2.58.228.

### F3/F4 — `W2b B3 random: рядов чипов 0` → **stale expectation (intentional product change)**

`moduleStateChips` (`web/app.js:25823`) now starts with
`if (m && m.id === 'mod_random') return [];` (`web/app.js:25829`, introduced by
`1871b40d4`). The header chips row is removed only for `mod_random`; the
overview content (2 rows/1 block), `moduleEffectiveBadge` and `moduleStateText`
are unchanged.

This is an approved, reviewed and tested decision of QAN‑REC‑UI‑08..10
(2.58.244): review evidence
`plans/features/vmq-onto-01/evidence/qrng-p5-ui/ui08-10-review-r1.md` records
`moduleStateChips` returning `[]` only for `mod_random`; the change ships
`tests/js/qrng_ui08_main_screen_test.js` and `tools/ui_qrng_ux0810_e2e.py`;
release assembly `plans/features/vmq-onto-01/evidence/release-2.58.244/`.
The tool's `chipsRows == 1` for random was never updated.

Note: the source/reserve/setting information is still visible on the Randomness
main screen; only the duplicated module-header chips row is gone. No
user-visible contract regressed.

---

## 4. Catalog truth on the deployed build (UR‑21 / UR‑22 cross-check)

Computed from the `a64ecb89b` tree (`catalog-2.58.250.json`,
`catalog-2.58.248.json`):

- hidden keys in UI categories: **19** on 2.58.250, **17** on 2.58.248;
  the delta is exactly the two UR‑21 keys
  `limits.chat_context_fill_ratio` (`CHAT_CONTEXT_FILL_RATIO`) and
  `limits.chat_current_question_max_chars` (`CHAT_CURRENT_QUESTION_MAX_CHARS`).
- both keys: `hidden=True` → **absent** from `GET /api/config` items
  (`web/api/routes.py` filters `spec.hidden`) and **absent** from
  `GET /api/config/params-meta` (same filter); `effective_meta()` returns
  `status="no_op"`, `readonly=True` (UR‑22 axis).
- chip rows are derived from module state axes (`moduleStateAxes`), not from
  param items, so hiding these two keys cannot change any chips row — matching
  the bisect, which puts both failures before UR‑21.

UR‑22 presentation changes (2.58.249) touch only the settings-panel
applicability (`UI21_ITEM_UI`, `item.eff.readonly`), not `moduleStateChips`;
`web/app.js` is byte-identical between 2.58.249 and 2.58.250
(`c1d1fa6cbe6f5e1e59c09d8886faf8c97c4df871`), which matches the backend-only
2.58.250.

---

## 5. Does any VERIFIED row get contradicted?

No VERIFIED **acceptance text** is violated; two VERIFIED **evidence
sentences** are superseded by later approved changes:

| Row | Status | What is now stale | Assessment |
|---|---|---|---|
| `MAC-AC-07` | VERIFIED (M4A) | evidence of 2.58.214: “«Обзор» Summary/Random … и ровно одним рядом чипов” | acceptance is “Обзор наполнен реальной информацией … нет дублей”; the removed chips row was the duplicate, so the acceptance still holds. Only the evidence wording is outdated for Random. Recommend an evidence annotation, not a downgrade. |
| `MAC-S5-TAB-06` | VERIFIED (M4A) | evidence of 2.58.213: “Experience History … один fetch (before=1/after=1)” | acceptance is about dated events, source, filter, details and `run_id` trace — all still green. The single-fetch invariant was an implementation/tool detail that no longer describes a screen with two consumers. Recommend re-scoping the invariant per source. |

No row requires “exactly one chip row on Randomness” or “exactly one lessons
request” in its acceptance text.

---

## 6. Recommended next action (not implemented here)

1. Tool: make the random chips assertion module-aware — `chipsRows == 0` for
   `mod_random` with a reference to QAN‑REC‑UI‑08..10, `== 1` for the other
   modules; keep `dupChips == 0`.
2. Tool: split the lessons counter per consumer (feed `?limit=20` vs legacy
   loader) or assert “no growth after the tab click / no idle request” with the
   documented bootstrap allowance instead of a global `== 1`.
3. Tool: fix the double accounting (`failures.extend(hfails)` on top of
   `check(..., hfails)`) so a real failure is reported once.
4. Product (BACKLOG only, non-blocking): the feed issues one `?limit=20`
   request before the chat scope resolves and discards it; guarding the load on
   a resolved scope removes one wasted request per entry.
5. Product (BACKLOG only): `web/app.js:25878` — the `mod_random` chips `push`
   block after the early `return []` at 25829 is unreachable dead code.

---

## 7. Non-blocking observations

7.1. Tool bookkeeping: `check()` appends to `failures` and to `hfails`
(tool 511‑515); `main()` finishes with `failures.extend(hfails)` (tool 3130).
Every W2b failure is therefore reported twice — “failures=4” is 2 distinct
assertions. Earlier green runs are unaffected (`failures` was empty).

7.2. The failures are deterministic and unrelated to the two UR‑21 keys: they
reproduce on 2.58.245 (before UR‑21) and on every later release.

---

## 8. Commands and artifacts

```
# per release, in a registered detached worktree of that SHA
<repo>/.venv/Scripts/python.exe tools/ui_mod_acl_m4_catalog_e2e.py
  (MOD_ACL_M4A_SHOTS=<evidence>/shots-<ver>, MOD_ACL_M4A_PORT=8811..8814)

# request attribution: _make_probe.py builds an instrumented copy of the same
# tool (REPO from PROBE_REPO, logs every routed request, writes PROBE_LOG);
# the built copy is disposable, the produced log is retained below
python <evidence>/_make_probe.py <triaged-tree> <evidence>/_probe_requests.py

# catalog truth
PROBE_REPO=<worktree> python <evidence>/_catalog_probe.py <out.json>
```

Artifacts in this directory:

- `reports/m4a-e2e-2.58.223-40fe603f0.json` … `…-2.58.250-a64ecb89b-run2.json`
  — full tool reports (failure lists, flows, per-viewport data) for the bisect.
- `req-log-experience-2.58.250.json` — request excerpt around every
  `#/modules/experience` lessons request on 2.58.250 (time, URL, `x-chat-id`,
  page hash).
- `catalog-2.58.248.json`, `catalog-2.58.250.json` — hidden-key inventory and
  the two UR‑21 keys (`hidden`, absent from items/meta, `effective_meta`).
- `_parse_runs.py`, `_make_probe.py`, `_catalog_probe.py` — reproducible
  read-only helpers (no product code).

Cleanup: the triage worktree was removed with `git worktree remove` (clean,
detached), the housekeeping unit `mod-acl-ux-01/triage-m4a-e2e` is closed and
`unit-check` reports `cleanup_complete: true, unaccounted_count: 0`; all
screenshot PNGs (≈22 MB) were deleted after the report JSONs were extracted.
Temp copies under `%TEMP%` were removed. No other worktree, product file or
other agent's artifact was touched.

## 9. Machine-readable block

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/triage-m4a-e2e-2026-11-26/index.md",
  "kind": "read_only_triage",
  "session": "ses_deaeb9d3effeSdEtFZALREzVkx",
  "tool": {
    "path": "tools/ui_mod_acl_m4_catalog_e2e.py",
    "blob_identical_across": ["40fe603f0", "e3467ccb7", "b01138b55", "af8de2ac6", "a64ecb89b"],
    "expectation_provenance": {
      "experience_one_fetch": "hardcoded constant 1; counter aggregates every /api/memory/lessons request",
      "random_chips_rows": "hardcoded constant 1; live-DOM querySelectorAll count"
    }
  },
  "verdict": "stale_tool_expectations",
  "product_regression": false,
  "failures_distinct": 2,
  "failures_reported": 4,
  "failure_double_count_reason": "check() appends to failures and to hfails; main() does failures.extend(hfails)",
  "attribution": [
    {
      "id": "F1/F2",
      "message": "W2b B2 experience: запросов 3→3 (ожидался 1)",
      "classification": "stale_expectation",
      "introduced_by": {"sha": "374dc6060", "version": "2.58.228", "commit": "29636846e"},
      "mechanism": "M4B B3 feed loadExperienceLessons adds 2 requests (pre-scope ?limit=20 + chat-scoped) beside the pre-existing loadLessons request",
      "user_visible": false,
      "verified_row_acceptance_violated": false,
      "verified_evidence_outdated": ["MAC-S5-TAB-06"]
    },
    {
      "id": "F3/F4",
      "message": "W2b B3 random: рядов чипов 0",
      "classification": "stale_expectation",
      "introduced_by": {"sha": "5621bda8d", "version": "2.58.244", "commit": "1871b40d4"},
      "mechanism": "moduleStateChips early-returns [] for mod_random; duplicate header chips deliberately removed under QAN-REC-UI-08..10",
      "user_visible": false,
      "verified_row_acceptance_violated": false,
      "verified_evidence_outdated": ["MAC-AC-07"]
    }
  ],
  "bisect": [
    {"version": "2.58.223", "sha": "40fe603f0", "failures": 0, "lessons": 1, "random_chips": 1},
    {"version": "2.58.228", "sha": "374dc6060", "failures": 2, "lessons": 3, "random_chips": 1},
    {"version": "2.58.244", "sha": "5621bda8d", "failures": 4, "lessons": 3, "random_chips": 0},
    {"version": "2.58.245", "sha": "e3467ccb7", "failures": 4, "lessons": 3, "random_chips": 0},
    {"version": "2.58.248", "sha": "b01138b55", "failures": 4, "lessons": 3, "random_chips": 0},
    {"version": "2.58.249", "sha": "af8de2ac6", "failures": 4, "lessons": 3, "random_chips": 0},
    {"version": "2.58.250", "sha": "a64ecb89b", "failures": 4, "lessons": 3, "random_chips": 0, "runs": 2}
  ],
  "catalog_2_58_250": {
    "hidden_keys": 19,
    "hidden_keys_2_58_248": 17,
    "ur21_delta": ["limits.chat_context_fill_ratio", "limits.chat_current_question_max_chars"],
    "ur21_keys_in_api_config": false,
    "ur21_keys_in_params_meta": false,
    "ur21_effective_meta": "status=no_op, readonly=true"
  },
  "backlog": [
    "feed issues a pre-scope ?limit=20 lessons request that is discarded after scope resolution",
    "web/app.js:25878 mod_random chips push block is unreachable after the early return at 25829",
    "tool double-counts failures via failures.extend(hfails)"
  ],
  "cleanup": {"worktree_removed": true, "unit_closed": true, "unit_check_clean": true, "screenshots_deleted": true}
}
```
