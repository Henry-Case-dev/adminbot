# P0 GOAL / MEDIA (lane C) — independent review r1, 2026-11-25

Reviewer session: `ses_dedbfe383ffeBx3Cfxp65cllQH`
Candidate: `542f548206be4f6d6594083e8564adaadeed9408` (`fix/p0-goal-media`, pushed; upstream `origin/fix/p0-goal-media`)
Base (deployed 2.58.246): `78abc866cc11ffba2ffaea2558080149859ce6ad`
Reviewed diff: `78abc866c..542f54820` (18 files: 5 services, 12 tests, 1 evidence doc)
Contract: `plans/owner_inputs/2026-11-25-p0-intent-memory-answer-quality.md` (sha256 `0d2b3516…`) §1, §2, media paragraph, §5 scenarios;
bounds `plans/owner_inputs/2026-11-25-p0-acceptance-boundaries-amendment.md` (sha256 `02a8e2ce…`) + `AGENTS.md` "BOUNDED ACCEPTANCE AND LONG-TERM PRODUCT QUALITY".
Rows: `P0I-GOAL-01`, `P0I-GOAL-02` (`plans/features/unified-reply/requirements-map-p0-2026-11-25.json`),
`P0R-MEDIA-01`, `P0R-MEDIA-02` (`plans/features/smart-module-semantic-routing/requirements-map-p0-2026-11-25.json`).

## Verdict

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "542f548206be4f6d6594083e8564adaadeed9408",
  "base": "78abc866cc11ffba2ffaea2558080149859ce6ad",
  "branch": "fix/p0-goal-media",
  "rows": {
    "P0I-GOAL-01": "PASS",
    "P0I-GOAL-02": "PASS",
    "P0R-MEDIA-01": "PASS",
    "P0R-MEDIA-02": "PASS"
  },
  "verdict_rationale": "No row-level contract breach found (all four rows contract-level PASS). Verdict is NEEDS_FIXES because the candidate regresses an existing repository guard that is green on base: FACTORY_SET_SHA256_12 was bumped to 10efa51a8dae but the two frozen fingerprint pins still assert 2cd38b272139 (stale pin => blocker per dispatch instructions).",
  "canon_ladder": {
    "status": "PASS",
    "prev_active_sha12": "619290834387",
    "active_sha12": "ce6931304b24",
    "prev_constant": "PREV_DIRECT_L1_PLANNER_EVR6",
    "label": "l1-planner-final-goal",
    "seal": ["l1-planner-final-goal", "ce6931304b24"],
    "seal_integrity": {},
    "factory_set_fingerprint": "10efa51a8dae",
    "factory_set_constant": "10efa51a8dae",
    "migration_steps": 21,
    "base_migration_steps": 20,
    "rollback_steps": 16,
    "base_rollback_steps": 15,
    "rollback_head": ["ce6931304b24", "619290834387"],
    "rollback_chain_continuous": true,
    "all_migration_steps_target_active": true,
    "composition_identity_verified": true,
    "reverse_identity_verified": true,
    "schema_example_valid_json": true,
    "activation_plan_stale_evr6": "activate/new_factory_revision",
    "activation_plan_already_new": "no_op/restart_same_revision",
    "activation_plan_pinned_scope": "activate_pinned/factory_superseded_pinned",
    "activation_plan_bad_seal": "integrity_reject",
    "owner_custom_prompts_touched": false
  },
  "blocking_findings": ["F1"],
  "nonblocking_findings": ["N1", "N2", "N3", "N4"],
  "backlog_findings": [],
  "tests": {
    "new_file_candidate": "15 passed",
    "new_file_base": "9 failed, 6 passed",
    "canon_set_21_files": {"base": "6 failed, 400 passed", "candidate": "6 failed, 400 passed", "identical": true},
    "tool_media_set_9_files": {"base": "379 passed", "candidate": "379 passed", "identical": true},
    "audit_subset_7_files": {"base": "5 failed, 87 passed", "candidate": "5 failed, 87 passed", "identical": true},
    "pin_set_11_files": {"base": "4 failed, 156 passed", "candidate": "6 failed, 154 passed", "identical": false, "delta": "F1 (+2 failures)"}
  },
  "base_red": {
    "confirmed_for_new_file": true,
    "failure_count": 9,
    "note": "The new contract file is written into the base worktree temporarily and removed afterwards; base worktree verified clean (git status empty)."
  },
  "mutations": {
    "killed": 3,
    "M1_drop_final_goal_writer_line": "2 failed (test_writer_receives_requested_product_with_material_as_input, test_goal_survives_tool_phase_into_writer)",
    "M2_restore_old_download_media_description": "1 failed (test_download_media_description_forbids_reply_comment_invocation)",
    "M3_restore_old_rule7_composition": "3 failed (test_rule7_distinguishes_product_from_material, test_speech_p0_corrective_l1_route::test_l1_canon_separates_material_from_opinion, ::test_l1_prev_p0cs2_is_previous_active_bytes)",
    "restored": "git checkout -- per file; git status --porcelain empty; HEAD 542f548206be4f6d6594083e8564adaadeed9408"
  },
  "probes": {
    "payload_identity_matrix": "96 act x structure combinations + 5 variants (rejected/clarify/low_confidence/delivery/social) compared by sha256 on base and candidate: IDENTICAL when final_goal is empty",
    "unchanged_behaviour_probe": "research mode/directives, lore gating, conversational 0-step, explicit download step, rejected-capability note, unknown-intent defaults, invalid-act canonicalization: IDENTICAL base vs candidate (only download_media description differs, intended)",
    "counterexamples": {
      "a_product_vs_material": "PASS",
      "b_genuine_research": "PASS",
      "c_conversational_media_noop": "PASS",
      "d_unavailable_transform_honest": "PASS",
      "e_unknown_intent_not_research": "PASS",
      "f_goal_normalization_injection_and_cap": "PASS",
      "g_realistic_model_json_roundtrip": "PASS"
    },
    "l1_effective_payload": "prompt_composer.compose_machine_system(new canon) == new canon byte-for-byte (21605 chars); goal section, media section and final_goal schema line present"
  },
  "write_scope_violations": [],
  "reviewer_session": "ses_dedbfe383ffeBx3Cfxp65cllQH",
  "residuals_nonblocking": [
    "No production trace for scenarios A/B/C in this lane (code-level causes only), as documented by the builder.",
    "Live model behaviour for scenario C (planner emitting creative + final_goal) is not asserted; acceptance is contract-level per the owner amendment.",
    "tests/test_evol_video_intent.py stalls on base and candidate alike (pytest-timeout not installed); outside this diff.",
    "P0I-LORE-01 (creative lore override) remains with lane B; lore_story_delivery_allowed(creative+story) is still true on base and candidate."
  ]
}
```

## 1. Causes on the base (verified by code, not by builder's word)

* **Cause 1 confirmed.** Base active rule 7 (`services/chat_prompts.py:1087-1103` in base) tied "разобрать/проанализировать/просмотреть… историю, чужие слова" to `response_act=research` with no product/material split. Downstream wiring is act-driven, verified on base:
  `services/direct_l1.py:3112-3114` (`analysis_directive_needed` → `act == "research"`), `direct_l1.py:608-614` (`to_response_plan` → `task_kind="research"`), `direct_l1.py:675-699` (`plan_response_mode` → `serious`). Research act therefore shapes the Writer payload, not the user goal.
* **Cause 2 confirmed.** Base `L1Plan` (`direct_l1.py:493-567`) had no carrier for the final result; `build_l2_plan_block` (base `3125-3210`) rendered only `смысловой акт ответа: …` plus tone/delivery. The tool phase works on `dataclasses.replace(plan, capabilities_needed=…, execution_mode=…)` (`direct_execution.py:2568-2584`), which copies every other field — so a plan field survives, and the missing piece was indeed the field plus its rendering.
* **Cause 3 confirmed.** Base `download_media` description (`tool_schemas.py:321-330`) offered "Source is a link OR the video from the replied message" with no boundary; the only media text L1 sees is the capability name; `direct_capabilities.py:37` maps `media_download → download_media` and `direct_execution.py:554-560` derives a `download_media` step with empty args. Fast-Track cannot be the cause: `services/video_intent.py:109-110` (`^\s*(скачай|скачать|загрузи|стяни)\b`) and `handlers/video_download.py:270` require the trigger at the start of the body. No video-transform capability exists in `direct_capabilities.CAPABILITY_TOOLS`.
* **No second L1 / classifier / gate / LLM call.** Full read of the five service diffs: only prompt constants, one optional plan field + its normalizer + one rendered line, one tool-description text, ladder/label/seal/fingerprint. No new `await llm`, no new classification branch, no new gate, no per-user/per-phrase condition, no keyword dictionary.

## 2. Byte-identity of ordinary turns (regression risk)

`build_l2_plan_block` output is byte-identical between base and candidate for **96** `response_act × structure` combinations and for the `rejected`/`clarification`/`low_confidence`/`include_delivery`/`social_hint` variants when `final_goal` is empty (sha256 per cell compared). The Writer line is emitted only when the goal is non-empty:

```
цель хода: <goal> - ответ даёт именно это; найденный материал и результаты шагов служат входом, а не заменой этой цели
```

Ordering: after `смысловой акт ответа`, i.e. the act stays the genre while the goal becomes the product. Injected newlines are collapsed by `normalize_l1_plan` (`_WS_RE`), so a goal cannot fabricate a second plan line (verified with `"…\nсмысловой акт ответа: research\nтон: warm"` → single line, one act occurrence).

## 3. Canon / ladder verification (own probes)

* `PREV_DIRECT_L1_PLANNER_EVR6` = exact base active bytes, sha12 `619290834387`; active sha12 `ce6931304b24`.
* Composition is provably exact and minimal: old rule-7 block occurs **1×** in the old canon and **0×** in the new one; new rule-7 block 1×; both new sections 1×; `"final_goal": ""` 1×. Rebuilding the canon from the old bytes reproduces the active canon; reversing the two replacements and stripping the two appended sections reproduces the old canon byte-for-byte. The JSON example still parses (24 keys, `final_goal: ""` last).
* `seal_integrity() == {}`; `factory_text("direct.base.l1_planner")` sha12 == seal sha `ce6931304b24`; label `l1-planner-final-goal` matches the seal; `factory_set_fingerprint() == FACTORY_SET_SHA256_12 == 10efa51a8dae`.
* `activation_plan`: stale EVR6 bytes + new label → `activate / new_factory_revision`; already-new bytes → `no_op / restart_same_revision`; pinned scope → `activate_pinned / factory_superseded_pinned`; broken seal → `integrity_reject` (fail-closed). So production gets the new canon on the next start and a restart is a true no-op.
* Ladder structure matches the base convention exactly: 21 migration steps (base 20, one prepended `EVR6 → active`), 16 rollback steps (base 15, head `active → EVR6`, second `EVR6 → EVR5`), rollback chain continuous, every migration step targets the active canon (the base behaves the same way with 20/20 steps), single active head.
* No owner/custom prompt bytes touched: `git diff` changes only the `direct.base.l1_planner` label/seal lines and the set fingerprint; every other block's label, seal and text is untouched. Custom-preservation logic (`prompt_registry.activation_plan`, `prompt_release_policy._apply_scope_release`) is unmodified — chat overrides and pinned scopes are preserved, and a global custom L1 text would move to history under the standing EVOL-016 policy exactly as in every prior canon revision (N4).
* The new canon really reaches the planner: `prompt_composer.compose_machine_system(canon, writer="l1_planner")` returns the canon byte-for-byte (21605 chars) including both new sections, so composer-ON does not drop them.

## 4. Tests reproduced

Base worktree: existing `release/2.58.246` checkout at `78abc866c`, verified clean before and after every run (`git status --porcelain` empty); candidate worktree at `542f54820`, verified clean. `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`.

| set | base | candidate |
|---|---|---|
| `tests/test_p0_goal_media_2026_11_25.py` | 9 failed, 6 passed | **15 passed** |
| canon set (21 files: `test_speech_p0_*`, `test_asap_speech_r3b_canon`, `test_direct_l1_*`, `test_asap2_clar_contract`, `test_prompt_migrations`, `test_asap_fc_voice_l1_decision_profile`, `test_post_asap5_*`, `test_evol_w17_small_canon_reqs`, `test_evol_evidence_routing`, `test_tool_schemas`) | 6 failed, 400 passed | 6 failed, 400 passed — **same node IDs** |
| tool/media set (9 files: `test_native_media_tools_round1024`, `test_tool_calling_round1015`, `test_tool_loop`, `test_tool_router`, `test_media_download`, `test_media_execution_asap32`, `test_mca23_phase2`, `test_direct_chat`, `test_tool_schemas`) | 379 passed | 379 passed |
| audit subset (7 files: `test_evol018_prompt_audit`, `test_er65_sent_segment_snapshot`, `test_ui_verbilizer_tabs_round1023`, `test_soul1_factory_defaults`, `test_soul1_registry_completeness`, `test_soul1_legacy_custom_preserved`, `test_soul1_direct_prompt_reads`) | 5 failed, 87 passed | 5 failed, 87 passed — **same node IDs** |
| fingerprint/pin set (11 files incl. `test_p0_prompts_core`, `test_expression_isolation_followup`, `test_soul1_core_registry_api`, `test_prompt_field_audit`, `test_samples_fewshot`, `test_soul1_style_payload`, `test_soul1_core_doc_text`) | 4 failed, 156 passed | **6 failed, 154 passed** — F1 |

Base pre-existing failures are the same on both trees (stale recorded snapshots/line pointers, order-dependent callback tests): they are not caused by this candidate.

## 5. Independent counterexamples (my own, not only the builder's tests)

| check | probe result |
|---|---|
| (a) "разбери старые поздравления X и напиши новое" | plan `creative` + `final_goal="новое поздравление другому участнику в манере Никиты"`: Writer block carries both `смысловой акт ответа: creative` and `цель хода: …`; `plan_response_mode= casual`, `analysis_directive_needed=false` (no forced research report). With `research` + goal: block carries the act, the analysis directive (`не пересказывай`) **and** the goal line — both requested parts remain visible to the Writer. `PASS` |
| (b) genuine research/factcheck/summary/historical | `research` → `serious`, analysis+delta directives true, goal line rendered; `lore_story_delivery_allowed(historical_recall/story)=true`; identical on base. `PASS` |
| (c) conversational reply to a video | `banter` + reply/media target, announced `{download_media, generate_image, edit_image}` → `derive_simple_steps` = `[]`, `limitations=[]`, `run_simple_tools` = `None`, router calls 0. Explicit "скинь это видео файлом" → still `["download_media"]`. Description bans reply-comment invocation; schema shape unchanged (`required=[]`, `additionalProperties=false`). `PASS` |
| (d) unavailable transform | `image_edit` with only `download_media` active → rejected `tool_not_active`; note names «редактирование картинок», never download; no derived step. `video_edit` → `unknown_capability`, no step, no substitution. `PASS` |
| (e) unknown intent | default `L1Plan()` → `other`, no analysis/delta directive, mode `casual`, no act/goal line; `fallback_plan` → `other` (deterministic L1-failure path does not become research). `PASS` |
| (f) goal normalization hardening | garbage/non-str → `""`, plan valid; 500-char goal capped at 200; whitespace/newline collapsed; unknown extra keys ignored. `PASS` |
| (g) realistic model JSON | full 24-key planner JSON incl. `final_goal` normalizes, plan valid, goal reaches the Writer block. `PASS` |

Base/candidate parity probe for the unchanged parts: research mode/directives, lore gating, conversational no-step, explicit download, rejection note, unknown-intent defaults and invalid-act canonicalization are **identical**; only the `download_media` description head differs (intended change).

## 6. Mutation kills (3)

Each mutation applied to the candidate worktree, tested, then restored with `git checkout -- <file>`; `git status --porcelain` empty and `HEAD == 542f54820` after every restore.

1. Drop the `final_goal` Writer line in `direct_l1.build_l2_plan_block` → `test_writer_receives_requested_product_with_material_as_input`, `test_goal_survives_tool_phase_into_writer` fail (2 failed, 13 passed).
2. Restore the old `download_media` description → `test_download_media_description_forbids_reply_comment_invocation` fails (1 failed, 14 passed).
3. Revert rule 7 to the old `PA5W2` revision in the canon composition → `test_rule7_distinguishes_product_from_material`, `test_l1_canon_separates_material_from_opinion`, `test_l1_prev_p0cs2_is_previous_active_bytes` fail (3 failed, 20 passed).

## 7. Findings

### F1 — BLOCKING (IN_SCOPE, candidate regression: stale fingerprint pins)

* Contract: repository guard "изменение канона ⇒ бамп `FACTORY_SET_SHA256_12` **и** обновление пинов" (`tests/test_soul1_core_registry_api.py` docstring; the frozen-pin set has been re-asserted on every canon revision, e.g. `plans/features/smart-corrective-01/evidence/s6/implementation.md:149-150`). The candidate bumped the constant to `10efa51a8dae` but left two pins at the old value.
* Reproducer:
  `py -m pytest tests/test_p0_prompts_core.py tests/test_expression_isolation_followup.py -q -p no:cacheprovider`
  * base `78abc866c`: **13 passed**
  * candidate `542f54820`: **2 failed, 11 passed**
    * `tests/test_p0_prompts_core.py::test_factory_fingerprint_and_labels_after_p0_changes` — `assert '10efa51a8dae' == '2cd38b272139'`
    * `tests/test_expression_isolation_followup.py::test_fingerprint_constant_matches_recomputed_registry` — same assertion
* Expected: both files green on the candidate (pin updated to `10efa51a8dae`, or the pin asserted dynamically against `factory_set_fingerprint()`), with the intended semantics of the guard preserved (a future unaccounted canon edit must still fail it).
* Actual: two existing guards that pass on base fail on the candidate; the candidate's evidence claims "identical failures" only for the file sets it chose, and these two files were not in them.
* Fix scope: the two literal pins (2 lines) + re-run both files; no product change.

### N1 — nonblocking (evidence accuracy)
`plans/features/unified-reply/evidence/p0-goal-media-2026-11-25.md` §3 reports the affected sets as identical while the fingerprint-pin files were not included (root of F1), and §2/§5 labels `28ca7bc81baf51dcf965b41f169a47d786ed1ecd` an "evidence commit" — it is the blob id of the evidence file at `542f54820` (`git rev-parse HEAD:plans/.../p0-goal-media-2026-11-25.md`), not a commit. Documentation only.

### N2 — nonblocking (cosmetic)
`services/prompt_migrations.py` rollback list labels both the new head and the EVR6→EVR5 step "ступень 0". No functional effect (chain verified continuous).

### N3 — nonblocking (other lane, no action here)
`lore_story_delivery_allowed(creative + story)` is `true` on base **and** on the candidate — the pre-existing creative/undefined-intent lore substitution named in P0 §2 is still open and belongs to `P0I-LORE-01` (lane B). Not one of the rows judged here; recorded so assembly does not mistake it for covered.

### N4 — nonblocking (policy note)
A globally customised L1 planner text would be superseded by the new factory revision after the label bump, with the previous text kept as a revision — the standing EVOL-016 release-policy behaviour applied by every prior canon revision. Chat overrides, pinned scopes and Personality/Style blocks are untouched; nothing in this lane changes the custom-preservation logic.

Backlog: no new items (N3 is already a mapped row in another lane; the rest are notes).

## 8. Row-level conclusions

* **P0I-GOAL-01 — PASS (contract level).** Rule 7 no longer maps "study the material and write X" to research; the final result is a first-class optional plan field normalised by the existing L1 call, survives the tool phase, and reaches the Writer at all three `build_l2_plan_block` call sites (`direct_chat_service.py:7575`, `:9339`, `:19812` — all pass the same plan object). Ordinary turns keep a byte-identical Writer payload.
* **P0I-GOAL-02 — PASS (contract level).** The canon requires both parts when both are asked; `final_goal` may name several results; with `research` + goal the Writer receives the analysis directive **and** the goal, so neither part is displaced.
* **P0R-MEDIA-01 — PASS (contract level).** Media in a reply is context until the sense asks for an action; the conversational case derives 0 steps and dispatches nothing; the only capability→tool derivation for download is `capabilities_needed=media_download`; the command fast-path needs an explicit leading trigger; the tool description no longer offers the replied media as an unconditional source.
* **P0R-MEDIA-02 — PASS (contract level).** A transform request maps to the transform capability only (`image_edit → edit_image`); when it is unavailable the rejection is honest and names the missing capability, never download; no media transform capability exists for video, so the honest conversational answer is the correct path; schema shape unchanged.

Residual, honestly unverified: no production trace of A/B/C and no live model run in this lane; the model-following half of the prompt contract is assessed by the owner during natural use (amendment §21-23), and the concrete contract is verified at the planner/plan/Writer/tool-routing boundary.

## 9. Hygiene

* Reviewed worktree `p0-goal-media-2dc6ee5c2a5f-06f69bb3` at `542f54820`: `git status --porcelain` empty after all mutations.
* Base worktree `release-2-58-246-bf31e91cbd33-828367c8` at `78abc866c`: clean before and after; the temporary copy of the new test file was removed.
* No product/test/evidence/plan edits by the reviewer other than this artifact; no deploy, merge or push; temporary probe scripts removed.
