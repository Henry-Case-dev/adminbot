# UNIFIED-REPLY UR-A residual trace - независимое ревью c711cbebe

Роль: **Reviewer** (независимо от автора trace). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UNIFIED-REPLY UR-A residual trace (UR-RES-01, UR-01.7, UR-02.7)",
  "verdict": "NEEDS_FIXES",
  "reviewed_commit": "c711cbebeadb7668319d26f949d873bd4c521f93",
  "evidence": "plans/features/unified-reply/evidence/ur-a/residual-trace-2026-11-23.md",
  "runtime_anchor": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "release_worktree": "e64e837f07d6d8d2a81ceb9203192e808e9cd212",
  "fidelity": {
    "runtime_diff_services_tests_empty": true,
    "turn_request_data_only": true,
    "l1_plan_no_answer": true,
    "l1_system_says_no_answer": true,
    "l1_trust_boundary_absent": true,
    "l2_inputs_differ": true,
    "initiative_turn_trace_delivery_gap": true,
    "direct_l1_killswitch_direct_only": true,
    "tests": "15 passed (UR turn engine); 67 passed (turn engine + B/D/E)",
    "product_code_changed": false
  },
  "findings": [
    {
      "id": "F1",
      "valid": true,
      "classification": "UR-D send + UR-G trace acceptance; not UR-A",
      "fact": "direct emits _ttrace.note_delivery at 10841/10882/10913 and _send_traced:2409; initiative send_text at 19052/19084 has no turn_trace.note_delivery; mca_intents manifest is a different trace",
      "evidence_scope_claim": "Minimal fix (UR-A), test in tests/test_ur_turn_engine.py",
      "correction": "fix in UR-D send/trace, full trace acceptance in UR-G tests/test_ur_acceptance_trace.py; do not put this in UR-A"
    },
    {
      "id": "F2",
      "valid": true,
      "classification": "UR-D L2; not UR-A",
      "fact": "direct L2 call :7244 receives lessons_block/fallback_budget_tokens/numeric_contract/form_contract/style_directives/speech_block/history_assembly_block and consumes response_mode; initiative :17988 does not; checks differ",
      "evidence_scope_claim": "Minimal fix (UR-A), optional _l2_inputs",
      "correction": "one _l2_inputs/common kwargs in UR-D; tests/test_ur_d_writer.py or UR-D test; keep trigger-specific fields explicit"
    },
    {
      "id": "F3",
      "valid": true,
      "classification": "UR-A acceptance/emergency exclusion; contract note/test",
      "fact": "direct checks direct_l1_enabled at :5678; initiative does not; factory default ON; effective production flag not read",
      "evidence_scope_claim": "either acceptance note/test or make initiative respect switch",
      "correction": "document OFF as emergency-only exclusion and test it; do not remove kill-switch; no new gate"
    },
    {
      "id": "F4",
      "valid": true,
      "classification": "UR-01.7 UR-A via build_l1_context, or PVR prompt migration if chat_prompts",
      "fact": "L1 prompt has no untrusted-data rule; tool :362 and Writer :558 have it; TurnRequest docstring is not a model constraint",
      "evidence_scope_claim": "build_l1_context or prompt migration",
      "correction": "prefer additive trust line in direct_l1.build_l1_context (UR-A write scope); chat_prompts change is PVR/outside UR-A"
    },
    {
      "id": "F5",
      "valid": true,
      "classification": "UR-D/contract, not UR-A",
      "fact": "L1Plan has no answer field and system says L1 does not write; reaction/silent skip L2, simple text always calls L2; no extent skip",
      "evidence_scope_claim": "UR-D/contract",
      "correction": "explicit contract decision: reaction-only meaning or supported simple-reply path; no L1 authoring"
    }
  ],
  "per_row": {
    "UR-RES-01": "PARTIAL",
    "UR-01.7": "PARTIAL",
    "UR-02.7": "PARTIAL"
  },
  "blockers": [
    {
      "id": "URA-RV-01",
      "type": "classification/scope correction",
      "severity": "High",
      "expected": "F1/F2 go to UR-D/UR-G; UR-A fix remains F3/F4 only",
      "actual": "evidence assigns F1/F2 minimal fixes to UR-A and tests/test_ur_turn_engine.py",
      "impact": "cross-slice ownership/duplicate work; UR-A would absorb delivery/L2 residual already owned by UR-D/UR-G",
      "fix": "correct the fix-scope section before implementation; no new gate"
    }
  ],
  "fix_scope": {
    "ur_a": [
      "F3 acceptance/emergency-exclusion test in tests/test_ur_turn_engine.py",
      "F4 additive trust line in direct_l1.build_l1_context + test"
    ],
    "ur_d": [
      "F1 initiative delivery event in the UR-D send path",
      "F2 shared _l2_inputs/common kwargs and L2 checks",
      "F5 contract semantics for optional L2"
    ],
    "ur_g": [
      "F1 full L1->tools->evidence->L2->check->speech->send trace acceptance and post-fix preprod trace"
    ],
    "pvr": [
      "F4 only if the owner/Architect requires chat_prompts.py prompt migration; otherwise build_l1_context keeps UR-A scope"
    ],
    "no_new_gate": true,
    "no_threshold_change": true,
    "no_prompt_weakening": true,
    "product_code_now": false
  },
  "rfl": [
    "production trace not captured; release worktree e64e837f0 code equals deployed 2.58.238 b81ec52aa, but no live turn trace",
    "effective direct_l1 flag not read; factory default ON only",
    "F5 literal meaning of L2 not mandatory remains a contract/UR-D decision",
    "F4 prompt-migration vs build_l1_context is an Architect/PM decision; default recommendation keeps UR-A scope",
    "post-fix preprod trace is agent-owned; no owner QA and no mandatory production observation",
    "no new gate, no threshold change, no prompt weakening"
  ],
  "next_action": "Correct F1/F2 ownership to UR-D/UR-G and keep UR-A fix to F3/F4 (plus F5 left to UR-D/contract); then implement minimal fix and independently re-review. Rows remain PARTIAL; no VERIFIED."
}
```
## 1. Evidence fidelity

- Runtime anchor b81ec52aa is 2.58.238; release worktree e64e837f0 has empty `git diff --stat b81ec52aa e64e837f0 -- services tests`; tests ran on the deployed code. The evidence commit c711cbebe touches only this evidence file.
- TurnRequest has no messages/prompt/system_prompt/context_text fields; _build_turn_request passes data; _execute_turn receives l1_messages separately.
- L1Plan has no answer/text/reply/final field; L1 prompt says L1 does not write the answer; L2 is the writer.
- The L1 prompt has no explicit untrusted-content rule; tool phase and Writer do. The TurnRequest docstring is not a model instruction.
- F1-F5 code observations reproduce: direct vs initiative delivery trace, L2 inputs/checks, direct-only L1 flag, trust boundary, L2 mandatory. 15/67 tests pass.

## 2. Classification correction

- F1: valid observability gap, but delivery belongs to UR-D and the actual full-trace acceptance to UR-G; UR-A tests/test_ur_turn_engine.py is not the right home. The evidence's "Minimal fix (UR-A)" is wrong.
- F2: valid L2 divergence, but L2 is UR-D; `_l2_inputs` and L2 checks belong there, with tests/test_ur_d_writer.py or a UR-D test. "Optional UR-A" is wrong.
- F3: UR-A acceptance/emergency-exclusion issue; add explicit test/note, do not remove the kill-switch, no new gate.
- F4: UR-01.7; build_l1_context is the minimal UR-A route; chat_prompts.py prompt migration is PVR/outside UR-A and needs an explicit decision.
- F5: L2 optionality is UR-D/contract; not a UR-A product fix; L1 must remain non-authoring.
## 3. Per-row and fix scope

- UR-RES-01: **PARTIAL**. Same L1/tools/L2 code and 15/67 seams pass, but actual comparable trace (F1) and L2 inputs/check (F2) are not delivered; no VERIFIED. F1/F2 to UR-D/UR-G.
- UR-01.7: **PARTIAL**. TurnRequest data-only proven; untrusted-content rule absent (F4). UR-A fix via build_l1_context; prompt migration is PVR decision.
- UR-02.7: **PARTIAL**. L1 does not write the answer; L2 optionality is not implemented and belongs to UR-D/contract (F5); no VERIFIED.
- Minimal UR-A fix: F3 acceptance/emergency test and F4 build_l1_context trust line + test. No note_delivery/_l2_inputs/send changes in UR-A.
- UR-D: F1 delivery event, F2 _l2_inputs/check, F5 contract semantics. UR-G: full trace acceptance/post-fix preprod trace. PVR: only if F4 prompt migration is chosen. No new gate; no threshold change; no prompt weakening.
- No product code was changed by the evidence; this review proposes no code edit.

## 4. RFL / blockers

- **Blocker URA-RV-01 (evidence/scope):** F1/F2 are classified as UR-A minimal fixes, contradicting the map/UR-A/UR-D/UR-G ownership; correct before implementation. This is a `NEEDS_FIXES` for the evidence, not a product-code defect.
- Production trace not captured; effective direct_l1 flag not read; post-fix preprod trace agent-owned; F5 literal vs reaction-only is UR-D/contract; F4 build_l1_context vs chat_prompts/PVR is an Architect/PM decision. No owner QA, no new gate, no deploy/SSH/LLM.