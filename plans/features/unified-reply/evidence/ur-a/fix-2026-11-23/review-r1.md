# UR-A F3/F4 fix - независимое ревью b9b9317c7 / 1e9168ea8

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-A F3/F4 minimal fix",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "code": "b9b9317c754ad9a90c8585627d99a2461ce14ab9",
  "evidence": "1e9168ea8edfa81d5d8fc03fb9c9bdf4106af738",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "code_tree": "31163373c13e8f8aa5e5c60c75364dcad76bf9fc",
  "scope": {
    "product_files": ["services/direct_l1.py"],
    "tests": ["tests/test_ur_turn_engine.py"],
    "evidence": ["plans/features/unified-reply/evidence/ur-a/fix-2026-11-23/README.md"],
    "other_product_files": 0,
    "chat_prompts_changed": false,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "product_diff": "+116/-2 in two files"
  },
  "f3": {
    "status": "REVIEW",
    "killswitch_preserved": true,
    "default_on": true,
    "env_and_product_flag": true,
    "emergency_only": true,
    "new_gate": false,
    "product_change": false
  },
  "f4": {
    "status": "REVIEW",
    "exact_section": "[ГРАНИЦА ДОВЕРИЯ]",
    "placement": "after current/reply before other blocks",
    "protected_in_cap_context": true,
    "system_prompt_canonical": true,
    "raw_marker_absent_from_system": true,
    "marker_in_user_package": true,
    "turn_request_prompt_fields": false,
    "both_direct_and_initiative": true,
    "no_prompt_weakening": true,
    "no_system_prompt_change": true
  },
  "tests": {
    "turn_engine": "19 passed",
    "combined_ur": "71 passed",
    "new_f3_f4": 4,
    "py_compile": 0,
    "diff_check": 0,
    "affected": "343 passed, 3 failed; the 3 failures reproduce on base e64e837f0",
    "asap_speech_matrix": "9 failed / 16 passed on candidate; identical 9 on base"
  },
  "rows": {"UR-RES-01": "PARTIAL", "UR-01.7": "PARTIAL", "UR-02.7": "PARTIAL"},
  "f3_f4_review": "REVIEW",
  "pm_bind_f3_f4": true,
  "rows_verified": false,
  "nonblocking_findings": [
    {"id": "URA-F4-NB-01", "severity": "Low", "status": "OPEN_NONBLOCKING", "where": "direct_l1.build_l1_context outer except", "expected": "trust line present on exceptional fallback", "actual": "except returns query only; fixed line is inside try and can be absent", "disposition": "defensive follow-up"},
    {"id": "URA-F4-NB-02", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "tight-budget test", "expected": "presence and budget behavior", "actual": "test asserts presence only; protected context can exceed a very tight budget", "disposition": "test/documentation follow-up"},
    {"id": "URA-F3-NB-01", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "F3 test", "expected": "pin resolver semantics", "actual": "pins resolver default/env/product AND; does not drive direct bypass path", "disposition": "acceptance-scope note"}
  ],
  "rfl": [
    "F1 note_delivery/full trace remains UR-D send + UR-G acceptance",
    "F2 _l2_inputs/L2 checks remain UR-D",
    "F5 optional L2 remains UR-D/contract",
    "F4 chat_prompts migration remains PVR/outside UR-A",
    "production trace not captured; effective DIRECT_L1_ENABLED/flags not read",
    "base-identical affected failures; no owner QA; no new gate; no threshold/prompt weakening"
  ],
  "next_action": "PM may bind the F3/F4 fix increment; rows remain PARTIAL and no VERIFIED; F1/F2/F5 transferred."
}
```
## 1. Scope / diff

- Code b9b9317c7 has only `services/direct_l1.py` +20/-2 and `tests/test_ur_turn_engine.py` +98; evidence 1e9168ea8 adds only the README. No `chat_prompts.py`, DDL/ACL/UI/embedding, or other product files. `git diff --check` clean.
- F4 uses the exact fixed line and section; `build_l1_context` appends the section after current/reply before other blocks; `_cap_context` protects it.
- F3 keeps the existing direct-only emergency kill-switch; no product change, no new gate, default/env/product AND semantics tested.

## 2. F4 verification

- System prompt remains the canonical `resolve_prompt(...)`; raw marker is absent from system and present in the user package; exact `[ГРАНИЦА ДОВЕРИЯ]` block present.
- Both direct and initiative tests cover the user package; `TurnRequest` has no prompt/messages fields.
- The tight-budget test proves the line survives `_cap_context` compression. Measured context can exceed a very tight test budget because protected sections are not cut; this is existing protected-section behavior and a test/documentation follow-up, not a release blocker.
- Nonblocking: the outer `build_l1_context` `except` fallback returns the query only; the trust line is inside the try and can be absent on an exceptional path. Normal/tested path is correct.

## 3. F3 verification

- `direct_l1_enabled()` remains env AND product flag; default ON; OFF is emergency-only; kill-switch unchanged; no new gate.
- Test pins the resolver semantics. It does not drive the direct bypass path; that path is existing production code. This is an acceptance-scope note, not a product defect.

## 4. Tests / rows / RFL

- `test_ur_turn_engine.py`: 19 passed; combined UR B/D/E: 71 passed; 4 new F3/F4 tests; py_compile/diff check 0.
- Affected 343 passed/3 failed; the three failures reproduce identically on base `e64e837f0`. `test_asap_speech_i_matrix` 9 failed/16 passed on candidate; same 9 on base. Not caused by F3/F4.
- Rows remain **PARTIAL**; no VERIFIED. F1/F2/F5 remain transferred to UR-D/UR-G/contract. F4 chat_prompts migration remains PVR. No owner QA, no production trace, effective flag not read.