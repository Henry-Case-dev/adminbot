# UR-C-1 selected live L1 window - независимое ревью 995444671 / 5a490ea8a

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-1 selected live L1 window",
  "verdict": "NEEDS_FIXES",
  "code": "995444671a2514ff10f9d7d7faf2d46981bea0ec",
  "evidence": "5a490ea8a8ed4828f8c2ac9ec2b03959c62db51f",
  "base": "33d6b0974b87823721ad7f8419724f4d379032c1",
  "code_parent": "a78f03720071b6ccb2a59a5a7039aac84a54a4cc",
  "scope": {
    "product_files": ["services/direct_l1.py", "services/direct_chat_service.py"],
    "tests": ["tests/test_ur_context_selection.py"],
    "evidence": ["plans/features/unified-reply/evidence/ur-c/first-increment-2026-11-23.md", "plans/features/unified-reply/evidence/ur-c/ur-c-1-2026-11-24.md"],
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "code_diff": "+205/-19 in three files",
    "no_ur_a_b_rewrite": true
  },
  "tests": {
    "context_selection": "41 passed",
    "affected_context": "309 passed",
    "ur_b_d_e_asap7": "89 passed",
    "py_compile": 0,
    "diff_check": 0,
    "test_gap": "build test uses budget_tokens=1_000_000; it does not exercise _cap_context pressure"
  },
  "rows": {
    "UR-10": "PARTIAL",
    "UR-10.0": "PARTIAL",
    "UR-10.2": "PARTIAL",
    "UR-10.5": "PARTIAL"
  },
  "blocker": {
    "id": "URC-R1-01",
    "severity": "High",
    "class": "IN_SCOPE behavior/contract",
    "where": "direct_l1.build_l1_context -> _cap_context",
    "expected": "selected P0 trigger/reply-parent and selected window survive the final L1 package without a second semantic cut; P0 is non-evictable and full",
    "actual": "select_l1_window returns full P0, but build_l1_context under a tight/real budget lets _cap_context drop [ПОСЛЕДНИЕ СООБЩЕНИЯ] and/or clip the reply block; P0 reply-parent is not full",
    "repro": "25 rows; P0 reply/trigger 2000 chars; select_l1_window(budget=1600) returns full P0; build_l1_context(current_question=trigger, reply_block=reply, window=selected, window_limit=len(selected), line_chars=0, budget_tokens=1600) -> no [ПОСЛЕДНИЕ СООБЩЕНИЯ], full trigger true, full reply false",
    "impact": "_cap_context is still an effective second allocator for the selected window; UR-10/10.0/10.2/10.5 cannot be claimed and the P0-full invariant is false at the final payload",
    "fix": "reserve/protect the selected window/P0 budget in build_l1_context or make _cap_context preserve allocator-produced P0/window; add end-to-end tight-budget test, not only helper and 1M test"
  },
  "nonblocking_findings": [
    {
      "id": "URC-R1-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "select_l1_window P0 matching",
      "expected": "trigger/reply parent matched by tg id or db row id",
      "actual": "row.get('tg_message_id', row.get('id')) uses None if tg key exists with None; imported history row could miss P0; no test",
      "disposition": "edge follow-up; no live evidence"
    },
    {
      "id": "URC-R1-03",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "direct history marker",
      "expected": "if allocator drops selected window rows, honest history/cut marker",
      "actual": "direct passes history_partial from raw DB window, not raw>selected; a visible-window cut without older DB rows has no marker; counts are in meta",
      "disposition": "observability follow-up; rows PARTIAL"
    }
  ],
  "rfl": [
    "UR-11/21.02-21.18/09/13 etc. untouched; no whole UR-C",
    "single allocator vs _cap_context is not resolved: current final cap re-cuts selected window",
    "P0 full at select level is not preserved at final package under realistic budget",
    "no production trace, deploy/SSH/LLM; no owner QA; no new gate/threshold/prompt weakening"
  ],
  "pm_bind_urc1": false,
  "next_action": "Builder fixes URC-R1-01: protect/reserve selected P0/window or make _cap_context preserve selected fragments; add a tight-budget end-to-end test. Rows remain PARTIAL; no VERIFIED/binding until re-review."
}
```
## 1. Scope / behavior

- Code scope is the two product files plus test/evidence; no UR-A/B rewrite, no DDL/ACL/UI/embedding. Base `33d6b0974`; code `995444671`; evidence `5a490ea8a`.
- `select_l1_window` uses the existing `direct_context_composer.allocate_budget`; P0 trigger/reply parent is non-evictable and full at selection; P1 fresh tail; P3 background; P0 survives the selector's test.
- `build_l1_context` accepts `window_limit`/`line_chars`; active direct/initiative call sites pass selected window, `window_limit=len(selected)`, `line_chars=0`, and raw/selected counts. Legacy defaults remain `L1_WINDOW_MESSAGES`/`window_line_chars`.
- `render_window_lines` `line_chars=0` skips the 200-char line cap; render markers `[msg:]`/`[user:]`/reply are preserved in tests.

## 2. Test results

- `test_ur_context_selection.py` + bot history: 41 passed.
- affected context suite: 309 passed.
- UR B/D/E/asap7: 89 passed.
- py_compile exit 0; git diff --check exit 0. The three new tests include selector P0, build with selected rows, and both call-site spies.
- Test gap: `test_build_l1_context_uses_selected_rows_without_20x200` uses `budget_tokens=1_000_000`, so `_cap_context` never exercises pressure; it cannot catch the blocker.

## 3. Blocker URC-R1-01

- The selector keeps P0 full; the final package does not. With selected P0 reply/trigger 2000 chars and budget 1600, `build_l1_context(..., line_chars=0)` drops `[ПОСЛЕДНИЕ СООБЩЕНИЯ]` and the reply block is not full. This is a second semantic cut by `_cap_context` over allocator output.
- The existing `test_build...` 1M budget is non-discriminating for this path; the live call-site spy only checks arguments, not final payload. The user-facing contract `UR-10/10.0/10.2/10.5` remains PARTIAL.
- Fix: protect/reserve the selected window/P0 in `build_l1_context` or make `_cap_context` preserve selected fragments; add a tight-budget end-to-end test (long P0 reply/trigger) that asserts the final context contains them. Do not add a second allocator; reuse the same selection result.

## 4. Nonblocking / RFL

- P0 matching uses `tg_message_id` fallback without handling an existing `None`; imported-history edge not tested.
- Direct `history_partial` is based on raw DB history, not raw>selected; a visible-window cut without older DB rows has no marker; counts are only meta.
- UR-11/21/09/13 etc. untouched; no whole UR-C; no production trace/deploy/SSH/LLM; no owner QA, no new gate/threshold/prompt weakening.