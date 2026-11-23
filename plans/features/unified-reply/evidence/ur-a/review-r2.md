# UNIFIED-REPLY UR-A residual trace - re-review URA-RV-01

Роль: **Reviewer** (независимо от автора). Дата: 2026-11-23 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UNIFIED-REPLY UR-A residual trace - re-review URA-RV-01",
  "verdict": "APPROVED_FOR_FIX",
  "reviewed_commit": "f42cd3e2027308b8b6344f20872117ee58fc3e8b",
  "parent": "765b6256b9ec360ea1dbe57fcd938e7e0bf85e6c",
  "evidence": "plans/features/unified-reply/evidence/ur-a/residual-trace-2026-11-23.md",
  "runtime_anchor": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "release_worktree": "e64e837f07d6d8d2a81ceb9203192e808e9cd212",
  "review_r1": {
    "commit": "b540b75fc",
    "sha256": "85e904594e0e129bacc34d9a90801b16742dba81fe0dadf5cc8c498669d29c45",
    "blocker": "URA-RV-01"
  },
  "diff": {
    "files": ["plans/features/unified-reply/evidence/ur-a/residual-trace-2026-11-23.md"],
    "product_test_config_diff": 0,
    "diff_check": 0,
    "only_evidence": true
  },
  "classification": {
    "F1": "UR-D send + UR-G acceptance; not UR-A",
    "F2": "UR-D L2/common inputs/checks; not UR-A",
    "F3": "UR-A acceptance/emergency exclusion",
    "F4": "UR-A via build_l1_context; chat_prompts is PVR/outside",
    "F5": "UR-D/contract; not UR-A"
  },
  "ur_a_fix_scope": [
    "F3: explicit acceptance/emergency-exclusion test or note in tests/test_ur_turn_engine.py; kill-switch stays; no product change required",
    "F4: additive trust-boundary line in direct_l1.build_l1_context plus test (system prompt exact, user package contains chat text as data + trust line, TurnRequest has no prompt field)"
  ],
  "transferred": {
    "F1_delivery_event": "UR-D send path",
    "F1_full_trace": "UR-G acceptance test and post-fix preprod trace",
    "F2_l2_inputs": "UR-D; tests/test_ur_d_writer.py or UR-D test",
    "F5_l2_optional": "UR-D/contract; reaction-only meaning or supported simple-reply path",
    "F4_prompt_migration": "PVR only if owner/Architect chooses chat_prompts.py instead of build_l1_context"
  },
  "blocker_status": {
    "URA-RV-01": "RESOLVED"
  },
  "per_row": {
    "UR-RES-01": "PARTIAL",
    "UR-01.7": "PARTIAL",
    "UR-02.7": "PARTIAL"
  },
  "no_new_gate": true,
  "no_threshold_change": true,
  "no_prompt_weakening": true,
  "product_code_changed": false,
  "verified": false,
  "rfl": [
    "production trace not captured; runtime anchor b81ec52aa equals release worktree e64e837f0 code",
    "effective direct_l1 flag not read; factory default ON only",
    "F1/F2/F5 closure remains outside UR-A; post-fix preprod trace is agent-owned",
    "F5 literal meaning of L2 not mandatory is UR-D/contract",
    "F4 chat_prompts.py prompt migration is PVR; build_l1_context is the default UR-A route",
    "no owner QA, no new gate, no threshold change, no prompt weakening"
  ],
  "next_action": "UR-A Builder may implement only F3 + F4; F1/F2/F5 are routed to UR-D/UR-G/contract. Rows remain PARTIAL; no VERIFIED until owned fixes and independent verification."
}
```
## 1. What changed

- Diff 765b6256b..f42cd3e20 contains only the residual-trace evidence file; no services/tests/config/handlers/map/status path. `git diff --check` is clean.
- §5 now explicitly moves F1 to UR-D send + UR-G acceptance, F2 to UR-D L2, F5 to UR-D/contract, and keeps only F3/F4 in UR-A.
- §5.1 lists UR-A minimal fix as F3 acceptance/emergency test/note and F4 additive `build_l1_context` trust line + test.
- §5.2 lists transferred ownership; §6 sets per-row PARTIAL; §7 updates RFL; §8 states the revision is docs-only and no product code changed.
- Review r1 blocker URA-RV-01 is therefore resolved; no F1/F2 work remains in UR-A.

## 2. Classification check

- F1: direct emits turn_trace `note_delivery`; initiative send has no such event; mca_intents manifest is a different trace. UR-D send + UR-G acceptance is correct.
- F2: direct/initiative L2 kwargs and checks differ; UR-D owns L2/common inputs/checks. Not UR-A.
- F3: direct-only `direct_l1_enabled`; contract/acceptance emergency exclusion; no product change or new gate.
- F4: L1 trust boundary absent; `build_l1_context` is in UR-A write scope; `chat_prompts.py` is PVR/prompt migration.
- F5: L1 does not write the answer; L2 optionality remains UR-D/contract. Not UR-A.

## 3. Rows / RFL

- UR-RES-01, UR-01.7, UR-02.7: **PARTIAL**; no VERIFIED. F1/F2/F5 are transferred; only F3/F4 are UR-A.
- RFL: production trace not captured; effective direct_l1 flag not read; post-fix preprod trace agent-owned; F5 literal-vs-reaction-only is UR-D/contract; F4 chat_prompts is PVR. No owner QA, no new gate, no threshold change, no prompt weakening.
- No code/tests were rerun because product/test/config diff is zero; this is a docs-only classification correction.