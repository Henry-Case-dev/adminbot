# P0 GOAL / MEDIA (lane C) - independent review r2 (narrow re-review of the factory-pin corrective)

Reviewer session: `ses_deda80c4fffeM2BXLgUVXbwsCs`
Date: 2026-11-25
Scope: delta-only re-review of `542f54820..c0dc8349e` plus independent closure of r1 blocker
`P0GM-R1-F1`. Row-level contract work of r1 (`p0-goal-media-review-r1.md`, sha256
`0e531004b09ef54e8dce0c34272b623a01aac5eb075ba5f53d7c4c8264f6b82f`) is reused: the corrective
contains no product bytes, so r1's row PASS remains valid.

## Verdict (machine block)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "lane": "P0 goal/media (lane C)",
  "branch": "fix/p0-goal-media",
  "candidate": "c0dc8349e3b7c0692cf9c648edd2b2117426b629",
  "previous_tip_r1": "542f548206be4f6d6594083e8564adaadeed9408",
  "base_deployed_2_58_246": "78abc866cc11ffba2ffaea2558080149859ce6ad",
  "delta_commits": 1,
  "delta_files": [
    "tests/test_p0_prompts_core.py",
    "tests/test_expression_isolation_followup.py",
    "services/prompt_migrations.py (comments only)",
    "plans/features/unified-reply/evidence/p0-goal-media-2026-11-25.md"
  ],
  "product_bytes_changed": false,
  "product_change_proof": "token-stream equality of services/prompt_migrations.py at 542f54820 vs c0dc8349e: 4104 tokens, identical (COMMENT/NL stripped)",
  "f1": {
    "id": "P0GM-R1-F1",
    "title": "stale factory-set fingerprint pins",
    "status": "CLOSED",
    "reproducer_confirmed": {"r1_assertions_on_candidate_tree": "2 failed, 11 passed", "base_78abc866c": "13 passed", "tip_c0dc8349e": "13 passed"}
  },
  "fingerprints_recomputed": {
    "method": "independent re-implementation (sha256(payload)[:12], payload = sorted 'block::sha12(text)' joined by newline), not pr.factory_set_fingerprint()",
    "candidate_live": "10efa51a8dae",
    "candidate_constant": "10efa51a8dae",
    "candidate_constant_equals_live": true,
    "base_live": "2cd38b272139",
    "base_constant": "2cd38b272139",
    "blocks": 113,
    "changed_blocks": ["direct.base.l1_planner"],
    "added_blocks": [],
    "removed_blocks": [],
    "l1_planner_sha12_candidate": "ce6931304b24",
    "l1_planner_sha12_base": "619290834387",
    "l1_planner_seal_candidate": ["l1-planner-final-goal", "ce6931304b24"],
    "l1_planner_label_candidate": "l1-planner-final-goal",
    "l1_planner_text_len_candidate": 21605,
    "factory_revision_candidate": "fac:ce6931304b24(l1-planner-final-goal)",
    "seal_integrity_candidate": {},
    "seal_integrity_base": {}
  },
  "tests": {
    "pin_files_candidate": "13 passed",
    "pin_files_base": "13 passed",
    "pin_files_with_r1_assertions_on_candidate_tree": "2 failed, 11 passed",
    "pin_soul_set_13_files": {"base": "5 failed, 236 passed", "candidate": "5 failed, 236 passed", "same_node_ids": true},
    "canon_l1_set_21_files_reviewer_construction": {"base": "6 failed, 400 passed", "candidate": "6 failed, 400 passed", "same_node_ids": true}
  },
  "mutations": [
    {"id": "M1", "change": "both test literals forced back to 2cd38b272139", "killed": true, "result": "2 failed, 11 passed"},
    {"id": "M2", "change": "FACTORY_SET_SHA256_12=deadbeefcafe + literal deadbeefcafe in test_p0_prompts_core.py", "killed": true, "killed_by": "pre-existing guard at tests/test_p0_prompts_core.py:116"},
    {"id": "M3", "change": "FACTORY_SET_SHA256_12=deadbeefcafe + literal deadbeefcafe in test_expression_isolation_followup.py", "killed": true, "killed_by": "pre-existing guard at tests/test_expression_isolation_followup.py:149"}
  ],
  "probes": [
    "git rev-parse 542f54820:plans/.../p0-goal-media-2026-11-25.md == 28ca7bc81baf51dcf965b41f169a47d786ed1ecd; git cat-file -t 28ca7bc8.. == blob; 542f54820 == commit",
    "r1 evidence at 542f54820 does not name the two pin files in its affected suites",
    "origin/fix/p0-goal-media == c0dc8349e",
    "prompt_registry.py already carried constant 10efa51a8dae at 542f54820 (F1 was stale test literals only)"
  ],
  "write_scope_violations": [],
  "rows": {
    "P0I-GOAL-01": "APPROVABLE",
    "P0I-GOAL-02": "APPROVABLE",
    "P0R-MEDIA-01": "APPROVABLE",
    "P0R-MEDIA-02": "APPROVABLE"
  },
  "new_findings": [
    {"id": "P0GM-R2-B1", "severity": "non-blocking", "class": "BACKLOG_ONLY", "summary": "the added constant-vs-live assertions duplicate guards that already exist in the same test functions; evidence wording slightly overstates their novelty"}
  ],
  "release_prep_blockers": [],
  "reviewer_session": "ses_deda80c4fffeM2BXLgUVXbwsCs"
}
```

## 1. Delta scope (what r2 actually examined)

`git diff --name-status 542f54820..c0dc8349e` = 4 paths, one commit (`rev-list --count` = 1),
parent of `c0dc8349e` is exactly `542f548206be...`.

* `tests/test_p0_prompts_core.py` - pin literal `2cd38b272139` -> `10efa51a8dae` + comment + one
  `assert pr.FACTORY_SET_SHA256_12 == pr.factory_set_fingerprint()`.
* `tests/test_expression_isolation_followup.py` - same shape.
* `services/prompt_migrations.py` - comment block only. Proven at token level (COMMENT/NL/ENCODING
  removed, 4104 tokens on both revisions, streams identical), so no code semantics changed; the
  labelled ladder step tuple `(DIRECT_L1_PLANNER_SYSTEM_PROMPT, PREV_DIRECT_L1_PLANNER_EVR6)` is
  unchanged context in the hunk.
* `plans/features/unified-reply/evidence/p0-goal-media-2026-11-25.md` - evidence wording + new
  section 6.

No product module, no canon text, no schema, no runtime path. `py_compile` of the commented module: rc=0.

## 2. F1 closure (independent)

Independent recomputation (my own hash loop over `factory_texts()`, 113 blocks, base and candidate
worktrees, project `.venv`, `PYTHONPATH` pinned to each worktree):

* candidate live fingerprint `10efa51a8dae` == constant `10efa51a8dae`; base `2cd38b272139` == base constant.
* block-level canon map diff base -> candidate: added 0, removed 0, **changed 1**
  (`direct.base.l1_planner` `619290834387` -> `ce6931304b24`), which confirms the evidence's
  "changed = 1, owner texts byte-identical" claim independently of the registry's own reporting.
* `seal_integrity()` returns `{}` on **both** trees.
* l1 seal pair verified against actual canon bytes: `sha12(factory_text("direct.base.l1_planner"))`
  == `ce6931304b24` (21605 chars), label `l1-planner-final-goal` == seal label,
  `factory_revision()` == `fac:ce6931304b24(l1-planner-final-goal)`; base text 19052 chars /
  `619290834387` and contains no `final_goal`.

Reproducer (in the lane worktree, r1 versions of the two test files restored from `542f54820`,
product bytes identical because `prompt_registry.py` is not in the delta, then restored):

* r1 assertions on the candidate tree: **2 failed, 11 passed**, both
  `assert '10efa51a8dae' == '2cd38b272139'` (`test_factory_fingerprint_and_labels_after_p0_changes`,
  `test_fingerprint_constant_matches_recomputed_registry`).
* base `78abc866c`: **13 passed** (before and after the corrective).
* tip `c0dc8349e`: **13 passed**.

So F1 is a genuine candidate regression of r1 and is genuinely closed: the frozen literals now carry
the live value, and the number of tests is unchanged (13 -> 13, nothing removed or skipped).

## 3. Pre-existing failures really are pre-existing (spot-checks)

Same command, same interpreter, `-q -p no:cacheprovider`, one worktree per tree, no caching.

| set | base | candidate |
|---|---|---|
| pin/soul set, the 13 files named in evidence section 6 (fully enumerable) | 5 failed, 236 passed | 5 failed, 236 passed |
| canon/L1 ladder set, 21 files (reviewer construction from the same glob families) | 6 failed, 400 passed | 6 failed, 400 passed |

Failure node IDs are identical, in the same order, on both trees:

`test_asap_fc_voice_l1_decision_profile::test_direct_service_l1_payload_gets_profile_from_turn_frame`,
`test_evol018_prompt_audit::test_grep_audit_counts_are_stable`,
`test_samples_fewshot::test_section2_texts_are_byte_exact`,
`test_samples_fewshot::test_rendered_layer_uses_section2_texts`,
`test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`,
plus in the 21-file canon construction `test_speech_p0_a2_memory::TestSelfEchoNotFactual::test_style_anchors_not_broken`,
`test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`,
`test_asap2_clar_contract::{test_34_factory_and_ladder_and_custom_preserved,test_33_composer_on_off_payload_identical_and_clean,test_24_truncated_window_and_branch_are_honest}`.

No new failure attributable to the candidate, and no failure disappeared, in either set.

## 4. Mutation kills

* **M1** (instructed): both literals forced back to `2cd38b272139` while the canon stays new ->
  **2 failed, 11 passed**. The pin is a live guard, not a copy of a constant.
* **M2**: `FACTORY_SET_SHA256_12 = "deadbeefcafe"` with the core-file literal also set to
  `deadbeefcafe` so the literal assertion passes -> killed at
  `tests/test_p0_prompts_core.py:116` by the **pre-existing** `== pr.factory_set_fingerprint()` guard.
* **M3**: same drift, followup file -> killed at
  `tests/test_expression_isolation_followup.py:149` by the **pre-existing** guard.

All mutations restored with `git checkout HEAD --`; final lane-worktree state
`git status --porcelain` empty, `HEAD == c0dc8349e3b7c0692cf9c648edd2b2117426b629`,
`git diff --stat HEAD` empty, constant back to `10efa51a8dae`.

## 5. Evidence accuracy (r1 N1)

* `28ca7bc81baf51dcf965b41f169a47d786ed1ecd` is `git rev-parse 542f54820:plans/.../p0-goal-media-2026-11-25.md`
  and `git cat-file -t` says **blob**; `542f54820` is a **commit**. The corrected wording (blob, not
  commit, of this file at the r1 candidate) is accurate.
* The new coverage statement is accurate: at `542f54820` the evidence's affected-suite list did not
  name `test_p0_prompts_core.py` or `test_expression_isolation_followup.py`, which is exactly how a
  stale literal survived that run.
* Section 6 numbers that I could reproduce exactly: pin/soul 5/236, pin files 13 passed on both trees,
  the fingerprint proof values, and the "2 failed, 11 passed" pre-fix reproducer. The canon/audit/tool
  set file lists are given only as glob descriptions, so their exact totals (365/693/120) were not
  byte-reproducible by me; I verified the underlying invariant (identical failure node IDs base vs
  candidate) on my own constructions instead. This is a verification limitation, not a contradiction.

## 6. Findings

**P0GM-R2-B1 (non-blocking, BACKLOG_ONLY).** Both corrected test functions already contained a
`FACTORY_SET_SHA256_12 == factory_set_fingerprint()` assertion before this delta
(`tests/test_p0_prompts_core.py:116`, `tests/test_expression_isolation_followup.py:149`), and nothing
between those lines and the new ones mutates the constant. The newly added assertions are therefore
same-function duplicates with no independent discriminating power, and the evidence sentence "a second
assertion ... so constant-vs-bytes drift is caught in the same place" slightly overstates what changed:
drift was already caught there (M2/M3 are killed by those pre-existing lines). Harmless (no weakening,
no false pass), no action required for this lane; if touched later, drop the duplicates or say
"guard already existed".

No IN_SCOPE blocker and no CRITICAL_OUT_OF_SCOPE finding in this delta.

Observation, not a finding: `git diff --check` reports CR-at-EOL on every added test line because those
two files are 100% CRLF on base as well (`78abc866c`: 405/405 lines CRLF). Real trailing spaces or
tabs: 0. So the "diff --check clean" wording in the evidence holds only for the product module.

## 7. Answers

* `P0I-GOAL-01/02` and `P0R-MEDIA-01/02`: **approvable**. Product bytes are unchanged since the r1
  candidate whose row-level contract checks passed; the corrective only re-pins guards and corrects
  evidence.
* Blocking release preparation: **nothing in this delta**. Remaining caveats are the known pre-existing
  failures (identical on base), the assembly-level need to merge the single active canon ladder head if
  a sibling lane also touches the L1 canon, and B1 as backlog.

## 8. Limitations of this review

* No live model output was evaluated (contract-level lane; r1 established behaviour by tests at the
  contract boundary, and this delta touches no behaviour).
* The r1 candidate tree was not checked out as its own worktree; the r1 assertions were reproduced by
  restoring only the two r1 test files (byte-identical product, since `prompt_registry.py` is absent
  from the delta). No new worktree was created.
* Repo state while reviewing: canonical checkout on `master`, unrelated untracked files from other
  lanes left untouched; lane worktree and base worktree both clean at their respective commits, before
  and after.
