# LEXR-1 — explicit-form canon decision (04.12.2026)

- Scope: LP-ARCH A.5 removal of `explicit_form_override` / `build_tool_plan`.
- Blocking item: LEXR-1 — the deleted form detector was the only guarantee for an
  explicit one-word/short request; the canon named the detailed/full-report form
  but not the compact/one-word form.
- Chosen option: **bounded canon sentence**, not a new lexical detector. The
  real-L1 P3.5 path was re-attempted for this branch and is unavailable in this
  environment: the primary provider returns transport `ReadError`; the fallback
  returns `401`. No mock was substituted for a live value.
- Change: one semantic sentence inside L1 rule 8, no phrase list and no new
  field:
  `normal; явная просьба короткого ответа - compact или micro, ровно одного
  слова - one_word; явная просьба подробного разбора - detailed; полного
  отчёта - detailed или longform со structure=report.`
- Ladder (ADR-1013-3):
  - previous active bytes `PREV_DIRECT_L1_PLANNER_SC13`, sha12 `6e4dab7eb3b5`;
  - new active canon sha12 `1d3fac099fb2`;
  - forward: `SC13 -> active`; rollback: `active -> SC13 -> SC12 -> SC0`.
- Registry: label `l1-planner-delivery-shape` -> `l1-planner-explicit-form`;
  seal `1d3fac099fb2`; factory-set fingerprint `0c93ad3edc18` -> `26f77cf6ce3e`.
- Verification: prompt/canon suite 365 passed, 1 inherited failure
  (`test_asap2_clar_contract::test_24_truncated_window_and_branch_are_honest`,
  identical on base `a79bf9f25`); direct/reply set 447 passed, 1 inherited failure
  (`test_build_l1_context_bot_replies_caps_and_limit`, identical on base).
- LEXR-2: legacy `chat_with_tools` call again passes explicit `tool_plan=None`;
  `test_action_runtime_plan::test_direct_chat_plain_turn_passes_tool_plan_none`
  is green.
- LEXR-3: branch rebased onto corrected base `a79bf9f25`.
