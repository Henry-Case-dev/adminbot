# UR-C-1 re-review URC-R1-01 - b381a13de / 50981ca88

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-1 selected live L1 window - re-review URC-R1-01",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "code": "b381a13de6bc4af6337c372b2e31948b24ddecd9",
  "evidence": "50981ca88155745abdc1a3d80632ee09b853df4e",
  "base": "33d6b0974b87823721ad7f8419724f4d379032c1",
  "reviewed_prior": "995444671a2514ff10f9d7d7faf2d46981bea0ec",
  "blocker_status": {"URC-R1-01": "CLOSED"},
  "scope": {
    "product_files": ["services/direct_l1.py", "services/direct_chat_service.py"],
    "tests": ["tests/test_ur_context_selection.py"],
    "evidence": ["plans/features/unified-reply/evidence/ur-c/ur-c-1-2026-11-24.md"],
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "product_test_diff": "+323/-29 in three files"
  },
  "fix": {
    "preallocated": true,
    "reply_preclippass": "reply is not pre-clipped; preserve uses physical L1_CLIP_CHARS_MAX=4096",
    "preserve_sections": ["ПОСЛЕДНИЕ СООБЩЕНИЯ"],
    "cap_context_no_rescale_drop": true,
    "line_chars_zero": true,
    "legacy_default_unchanged": true,
    "out_status": ["budget_tokens", "used_tokens", "overflow", "window_preserved"],
    "meta_both_sites": ["l1_context_overflow", "l1_context_used_tokens", "l1_window_preserved"]
  },
  "tight_budget": {
    "red": "995444671: reply clipped 640, trigger/last-messages lost",
    "green": "b381a13de: reply 2000 and trigger 2000 full; [ПОСЛЕДНИЕ СООБЩЕНИЯ] present; used 2558 > budget 1600; overflow true; window_preserved true",
    "direct_and_initiative": true,
    "markers_preserved": true
  },
  "overflow_decision": {
    "decision": "ACCEPT_WITH_EXPLICIT_OVERFLOW",
    "reason": "P0 full and selected window preserved; overflow is explicitly surfaced, not silently cut; no new gate",
    "caveat": "If the real L1 model hard context is below used_tokens, that is a capacity/L1-model contract RFL, not a silent truncation"
  },
  "tests": {
    "context_selection_bot_history": "43 passed",
    "affected_context": "311 passed",
    "ur_b_d_e_asap7": "89 passed",
    "new_ur_c_tests": 5,
    "py_compile": 0,
    "diff_check": 0,
    "red_green": "RED helper/build pre-fix; GREEN tight-budget helper and both live spies pass"
  },
  "rows": {
    "UR-10": "PARTIAL",
    "UR-10.0": "PARTIAL",
    "UR-10.2": "PARTIAL",
    "UR-10.5": "PARTIAL"
  },
  "pm_bind_urc1_increment": true,
  "rows_verified": false,
  "whole_ur_c": false,
  "nonblocking_findings": [
    {"id": "URC-R2-NB-01", "severity": "Low", "status": "OPEN_NONBLOCKING", "where": "_cap_context preserve_sections", "expected": "physical overflow only when P0 itself must exceed", "actual": "used_tokens can exceed budget for the preserved window; explicit overflow is recorded", "disposition": "accepted policy; capacity caveat"},
    {"id": "URC-R2-NB-02", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "P0 matching", "expected": "tg/db id fallback robust for imported history", "actual": "existing tg key with None may miss reply parent; no test", "disposition": "edge follow-up"},
    {"id": "URC-R2-NB-03", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "direct history marker", "expected": "raw>selected cut marker", "actual": "history_partial comes from raw DB history, not raw>selected; counts only meta", "disposition": "observability follow-up"}
  ],
  "rfl": [
    "UR-11/21.02-21.18/09/13 etc. untouched; no whole UR-C",
    "P0 full + selected window preservation accepted with explicit physical overflow; no silent second cut",
    "If real L1 model hard context < used_tokens, capacity contract is RFL",
    "no production trace/deploy/SSH/LLM; no owner QA; no new gate/threshold/prompt weakening"
  ],
  "next_action": "PM may bind the UR-C-1 increment; rows remain PARTIAL, no VERIFIED and no whole UR-C. URC-R1-01 is closed."
}
```
## 1. Fix verification

- `build_l1_context` now accepts `preallocated`/`out_status`; with `preallocated=True` it skips the reply pre-clip and calls `_cap_context(preserve_sections=("ПОСЛЕДНИЕ СООБЩЕНИЯ",))`; `_cap_context` neither rescales nor drops that section.
- `_l1_reply_block(preserve=True)` uses physical `L1_CLIP_CHARS_MAX=4096`, so the 2000-char reply survives; direct/initiative pass selected window, `window_limit=len(selected)`, `line_chars=0`, `preallocated=True`.
- Tight-budget reproduction: selected P0 2000+2000 at budget 1600 now yields both P0 full, `[ПОСЛЕДНИЕ СООБЩЕНИЯ]` present, `used_tokens=2558 > 1600`, `overflow=True`, `window_preserved=True`. Legacy `preallocated=False` still uses old reply clip/window cap.
- `meta["l1_context_overflow"]`, `used_tokens`, `window_preserved` are written on both live call sites. No new gate/threshold/prompt weakening.
- Tests: 43/311/89 passed (5 new UR-C-1); py_compile/diff 0.

## 2. Overflow decision

**Accept the documented physical overflow for 2×2000 @1600.** P0 full plus selected window is preserved and `out_status`/meta explicitly reports overflow; this is not a silent section drop. If the real L1 model hard context is below `used_tokens`, that belongs to a separate capacity/L1-model contract RFL; no new gate is created here. Rows remain PARTIAL; no VERIFIED.

## 3. Rows / RFL

- `UR-10/10.0/10.2/10.5` remain PARTIAL; PM may bind the UR-C-1 increment, not row VERIFIED/whole UR-C.
- UR-11/21.02-21.18/09/13 etc. untouched. UR-C-1 does not close UR-C.
- Nonblocking: imported-history P0 id fallback edge; direct raw>selected history marker not in meta; physical overflow capacity caveat.
- No production trace/deploy/SSH/LLM; no owner QA; no new gate/threshold/prompt weakening.