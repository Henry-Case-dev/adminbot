# Independent review — LP-ARCH A: delivery shape from the validated L1 plan

- Candidate: `a6a14e3f81b756021b85424e0bb060d176b6eb82` (`feat/plan-delivery-shape-2026-12-04`)
- Base: `f892c0358` (`release-2.58.305` lineage)
- Worktree reviewed read-only: `.../WorkspaceData/worktrees/c742e4de9e92c489/plan-delivery-shape-2026-12-04-84ab043698d6-7b56dcc3`
- Owner source: directive §3; approved contract `plans/reports/lp-arch-contracts-2026-12-04.md` (Contract A, r3 APPROVED) and its review `plans/reports/lp-arch-contracts-review-2026-12-04.md` (F1–F4).
- All experiments were run from the worktree with the main-checkout venv; no product/test/shared-plan file was edited. Temporary base copy: `%TEMP%/opencode/lparch-base-f892c0358` (tracked base files only; removed after use).

## VERDICT (r1, a6a14e3f8): NEEDS_FIXES

> **r2 update (a79bf9f25): both blockers are resolved; see the r2 verdict at the end — APPROVED_FOR_RELEASE_PREPARATION.**

Contract A itself is implemented correctly in the product path: the multi/single decision is read only from the validated `L1Plan` (`delivery_shape`, `source in {"llm","repair"}`), the executor never inspects the request text, `ResponseDocument` no longer blocks multi, media/rich/lore/deep-research keep single delivery, and L1 outage/disabled/fallback delivers exactly one message. What blocks approval is integration completeness: the canonical prompt revision was not propagated to a large set of existing canon-pin/rollback/snapshot tests, so the candidate introduces at least 12 new red tests (all green on the base), and the contract's pre-deletion real-L1 emission evidence (P3.5) is absent while the lexical fallback was deleted in the same commit.

## Per-item evidence

### 1. Split only from the validated plan; text never inspected
- `services/direct_chat_service.py:8314` — `_delivery_separate = _l1.plan_delivery_is_multi(l1_plan)`; no `query`/`answer`/regex input.
- `services/direct_l1.py:883-903` — reads only `delivery_shape` and requires `plan_delivery_is_semantic` (`source in {"llm","repair"}`); `None`/`fallback`/junk -> `False`.
- `services/direct_l1.py:1028-1031` — `_closed()` normalises `delivery_shape -> single`, `reply_to_part -> first`; `_closed` lowercases (`"MULTI"` is valid, `"MULTI!"` falls back). Unknown values tested.
- `grep` over the worktree: the only production call of `_send_direct_answer(..., separate=...)` is `direct_chat_service.py:8319`; `separate` is not derived from text anywhere.
- Real-turn test `test_direct_turn_splits_only_when_the_plan_says_multi` proves the same lexically suggestive question ("Дай материал фрагментами…") stays single when the plan says `single`, and splits when the plan says `multi`. `_separate_answer_parts` inspects the **Writer output** only for the deterministic formatting boundary; that is execution, not intent classification.
- Result: PASS for the contract requirement.

### 2. Media predicate is `delivery_hint == "media"` + rich/lore/deep-research; document cannot disable multi
- Call site `direct_chat_service.py:8315-8318`: `_delivery_media = response_plan is not None and response_plan.delivery_hint == "media"`.
- Executor `direct_chat_service.py:11990-11991`: multi is blocked by `rich`, `lore`, `deep_research`, `media`. `document` is not part of the predicate; it is always constructed (`doc = document if document is not None else document_from_answer(answer)`).
- Test `test_plain_response_document_does_not_disable_multi` passes a real `ResponseDocument` and gets 2 sends. Test `test_media_keeps_a_single_delivery` gets 1 send.
- Non-blocking: the call site inlines `response_plan.delivery_hint == "media"` instead of reusing `response_extent.is_media_delivery()` (same predicate); the real-turn wiring of `delivery_hint="media"` is not directly tested, only the executor `media=True` path.
- Result: PASS (r1 / F1 blocker fixed).

### 3. Durable gate re-checked before each further part; reply placement
- `direct_chat_service.py:11995-12019`: before every `index > 0` send, `live_gate(chat_id)` is awaited; `False` and exception both `return first_id` (no remainder, no duplicate, no retry). Part 1 is not gated (the turn was already admitted).
- `_direct_delivery_live_gate` uses the same resolver call as the handler admission gate (`handlers/direct_chat.py:711`): `feature_gates.module_enabled(chat_id, key="flags.direct_chat_botword_enabled", default=...)`; resolver errors -> `False` (fail-closed). Tests `test_durable_gate_stops_the_remaining_parts` and `test_gate_error_is_fail_closed_for_the_rest` pass.
- Reply: `part_reply_to = reply_to if (index == 0 or reply_to_part == "each") else None`; tests cover `first` (only part 1) and `each` (every part). A full-turn `each` test is not present (non-blocking; executor test is direct).
- Non-blocking doc/claim issue **LPARCH-R3**: the docstring says the gate includes "the emergency axis". It does not: `module_enabled(key=...)` calls `chat_params.resolve_param_capability(..., emergency_block=False)`; the emergency axis is only resolved on the `module_id` path. The per-part check equals the admission gate, but the comment overstates it. Also the resolver uses the normal cached chat-params read (TTL 120 s), so a stop written by another process can lag up to ~2 min (same as admission; not a new hole).
- Result: PASS behaviorally; correct the comment (or use `module_id="direct"` if the emergency axis is really intended).

### 4. Fail-closed on L1 unavailable/disabled/invalid/fallback
- `plan_delivery_is_multi(None)`, `source="fallback"` -> `False`; `fallback_plan` sets `source="fallback"` (`direct_l1.py:3593`); disabled L1 leaves `l1_plan=None`.
- Real-turn tests: `test_l1_outage_delivers_exactly_one_message` (planner raises) and `test_l1_disabled_delivers_exactly_one_message` both deliver exactly one message, with an explicitly multi-ish request text. The documented change is stated in the contract A.4, the code docstring and the test docstring.
- Invalid JSON path also funnels to the fallback plan (source `fallback`), which is covered by the unit predicate test.
- Result: PASS. The stated behavior change is honest and tested.

### 5. One split rule in writer instruction and executor
- Writer: `direct_l1.build_l2_plan_block` appends exactly: split by blank line; if the answer is only non-empty list lines, each line becomes a message; `direct_l1.py:3322-3327`.
- Executor: `managed_directives._split_separate_messages` (`re.split(r"\n\s*\n")`, drop empty, cap `MAX_DELIVER_MESSAGES=20`) and `_separate_answer_parts` line-list fallback `2 <= lines <= 20` (`direct_chat_service.py:2492-2511`). Line list is not double-split: blank-line split first; only if it yields <2 does the line fallback run.
- A normal single answer cannot flood: `separate` is false for every non-`multi` plan, so the splitter is never called.
- Result: PASS. The 20 cap is the existing anti-flood bound with a stated purpose; not an invented limit.

### 6. Lexical removal and the residual lexical path
- `grep` over the whole worktree for `explicit_separate_messages`, `_SEPARATE_MESSAGES_RE`, `_term_requests_separate`, `_term_negated*`: no matches anywhere (production or tests). The 209-line lexical block is gone from `response_extent.py`.
- The deleted lexical tests were replaced with plan-shaped tests in `tests/test_plan_delivery_shape_2026_12_04.py` and rewritten OBS-2 tests in `test_prod_exec_followup_2026_12_04.py`; no test was deleted to make a red result green.
- Residual `response_extent.py` lexical paths: `classify_request` (used only when L1 is off, and `ResponsePlan` has no separate/multi field), `explicit_form_override` (extent/form only), `build_tool_plan` (tool plan only). None can set `delivery_shape`, `separate`, or the executor's multi branch; the only producer is `L1Plan.delivery_shape`. So the remaining lexical intent path is not reachable for delivery-shape decisions.
- Deferred `LP-LEX-REMAINDER-01` note: confirmed; the claim must not be read as "the codebase has no lexical form/tool detection".
- Result: PASS for delivery shape.

### 7. Prompt canon: recompute is genuine, writer line matches executor, owner prompts untouched
- `prompt_registry` / `chat_prompts` change is confined to `direct.base.l1_planner`: `PREV_DIRECT_L1_PLANNER_SC12` is the frozen production revision, the active prompt = SC12 + two schema lines + one paragraph. `prompt_migrations` adds `(SC12 -> active)` and the matching rollback step; no owner/personality/Core/L2 canon bytes changed (diff touches only the L1 planner key).
- Independently recomputed in the worktree:
  - `sha12(DIRECT_L1_PLANNER_SYSTEM_PROMPT) = 6e4dab7eb3b5` (matches seal/fixture)
  - `sha12(PREV_DIRECT_L1_PLANNER_SC12) = 8e6536a6226d` (old production bytes)
  - `sha12(PREV_DIRECT_L1_PLANNER_SC0) = 64a80fb8c4ff`
  - `factory_set_fingerprint() = 0c93ad3edc18` (matches `FACTORY_SET_SHA256_12`)
  - `seal_integrity() = {}`; label `l1-planner-delivery-shape`
- The writer plan line ("форма доставки: несколько отдельных сообщений - раздели части …") is the same rule the executor implements.
- The updated pin tests are genuine (they assert the recomputed hash and `factory_set_fingerprint`), not laundered. **However**, the canon revision was not propagated to all existing guards — see LPARCH-R1.
- Result: the updated pins are correct; the canon change is not completely integrated.

### 8. Test comparability / sufficiency — FAILED (blocking)
- New file: 22 test cases pass.
- 10-file modified/canon batch: 238 tests, 4 failed; all 4 are base-identical (same failures on the extracted base): `test_asap2_clar_contract::test_33…`, `test_asap2_clar_contract::test_24…`, `test_asap_fc_voice_l1_decision_profile::test_direct_service_l1_payload_gets_profile_from_turn_frame`, `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`. Base was 280 tests because it still contains the 42 removed lexical tests; the counts are otherwise comparable.
- Wider 19-file domain batch: candidate 8 failed + 2 setup errors; base 6 failed + 2 setup errors. The 2 extra candidate-only failures are `test_prompt_migrations.py::TestRound1021Migration::test_rollback_map_points_new_to_prev` and `test_prompt_migrations.py::TestMca23Migration::test_r3b_rollback_chain_restores_258113_bytes`.
- Targeted canon-pin files: candidate 8 failed; base 78 passed (`test_p0_goal_media_2026_11_25.py`, `test_post_asap5_w1_writer_core.py`, `test_post_asap5_w2_tech_reasoning.py`, `test_speech_p0_corrective_l1_route.py`).
- `test_lp12b_social_selection.py`: candidate 2 failed; base 18 passed.
- I did not reproduce the announced "domain sweep 1389 with 9 base-identical failures"; the selected sets above are enough to show the announced count/classification is not comparable. The repo-wide keyword run was not executed (reported to hang on unrelated tests); the domain set I ran is sufficient to expose the stale pins below. The pre-existing/base-identical failures in this area (lore compiler fake-LLM `role`, verbilizer kill-switch, deep-research env-var length, the four 10-file failures) are disclosed, unrelated and non-blocking.
- Result: **FAILED** — 12 candidate-caused failures, all green on base.

### 9. Live E2E decision
- Not required now to approve the code logic: the real Direct service path is exercised with real `_send_direct_answer`, real DB and fake Telegram in the new tests; the send primitive and reply placement are deterministic.
- A focused live check (3-part multi, reply `first`/`each`, and a single-message outage/fallback case) is worthwhile, but it can wait for **release acceptance** because the Telegram transport is unchanged and the branch is not deployed. It must be run in the canonical «Тестовая» chat by the release/DevOps step, not by the owner. If the release process deploys this branch, do it immediately post-deploy as the user-visible smoke.

## Findings

| ID | Severity | Expected | Actual | Impact / action |
|---|---|---|---|---|
| LPARCH-R1 | Blocking | All canon-pin/rollback/snapshot guards updated for the new L1 revision (`6e4dab7eb3b5`), rollback head `ACTIVE -> SC12 -> SC0`, label `l1-planner-delivery-shape`; affected suite green | 12 tests still pin the old state and fail; all green on base | The canon change is not integrated; the red suite misleads future changes and contradicts the announced "3 canon-pin updates / 9 base-identical" claim. Update these tests (or make them derive the active revision where the test is about a historical snapshot): `test_prompt_migrations` (rollback-first-step and `8e6536a6226d` pin), `test_p0_goal_media_2026_11_25` (2), `test_post_asap5_w1_writer_core` (3), `test_post_asap5_w2_tech_reasoning` (2), `test_speech_p0_corrective_l1_route` (1), `test_lp12b_social_selection` (2). |
| LPARCH-R2 | Blocking for release (missing proof) | Contract A P3.5: 6–10 representative requests through the real L1 on the P2 canon, raw `delivery_shape`/`request_kind` evidence; "P2/P3/P4 must not be released without it"; any wrong negative blocks P4 | Candidate removes the lexical fallback (P4) and no P3.5 evidence exists in the branch/plans; no `delivery_shape` evidence artifact | The only producer of multi is now the model; if it under-emits, OBS-2's multi-message feature silently disappears (fail-closed to one message). Produce the bounded real-L1 evidence before release (or keep the lexical path until it is reliable). This is a release gate, not an excuse to re-open the contract. |
| LPARCH-R3 | Non-blocking | Per-part gate docstring accurate | Says "plus the emergency axis"; `module_enabled(key=...)` passes `emergency_block=False` and resolves only the chat/global master; the emergency axis is on the `module_id` path | Fix the comment or use `module_id="direct"`; behavior already equals the admission gate. |
| LPARCH-R4 | Non-blocking | One media predicate | `_delivery_media` duplicates `response_extent.is_media_delivery` inline | Reuse the helper to prevent divergence. |
| LPARCH-R5 | Non-blocking | Multi-part bookkeeping | `remember_bot_reply` stores the full answer with the first message id (existing OBS-2 pattern) | No regression; note for a future multi-part ledger if per-part ids ever matter. |

## Bottom line

The model-owned decision and the executor are sound and correctly fail closed; F1–F4 are genuinely addressed. The candidate is not approvable yet because the new canon revision breaks 12 existing guards (all green on base) and the approved contract's pre-deletion real-L1 evidence is missing. Fix the pins and attach P3.5 evidence, then re-review the exact correction and the affected test set; no product re-design is required.



## r2 independent re-review — `a79bf9f258cf8ac4a4ae7b77f8a5e77cc5337837`

- Candidate: `a79bf9f258cf8ac4a4ae7b77f8a5e77cc5337837` (child of `a6a14e3f8`), branch `feat/plan-delivery-shape-2026-12-04`, worktree `.../plan-delivery-shape-2026-12-04-84ab043698d6-7b56dcc3`.
- Scope: exact correction of LPARCH-R1 and LPARCH-R2 plus the three non-blocking notes; product behaviour is unchanged from `a6a14e3f8` except the docstring and reuse of the media helper.

### r2 verdict: APPROVED_FOR_RELEASE_PREPARATION

No residual blocker. The exact candidate may proceed to release preparation; deployment still requires the ordinary release acceptance (including the focused live Telegram smoke described in item 9 of r1).

### LPARCH-R1 — resolved

The six guard files now assert the recomputed canon/labels and the real ladder:

- Active canon: `6e4dab7eb3b5`; previous production bytes: `PREV_DIRECT_L1_PLANNER_SC12 = 8e6536a6226d`; `PREV_DIRECT_L1_PLANNER_SC0 = 64a80fb8c4ff`.
- Rollback head: `(ACTIVE, SC12)`, then `(SC12, SC0)`, then the old `SC0 -> P0GM -> ...` chain; forward first step `(SC12, ACTIVE)`.
- Updated files: `tests/test_p0_goal_media_2026_11_25.py` (hash + ladder/rollback indices), `tests/test_post_asap5_w1_writer_core.py` (exact-byte reconstruction, active hash, rollback indices, label), `tests/test_post_asap5_w2_tech_reasoning.py` (reconstruction, hashes, rollback list, label), `tests/test_prompt_migrations.py` (`_ROLLBACK_TARGET_BY_KEY` -> SC12, active hash), `tests/test_speech_p0_corrective_l1_route.py` (hash + all rollback indices), `tests/test_lp12b_social_selection.py` (reconstruction, forward/rollback first step).
- No assertion was weakened or deleted: the diff replaces stale pins with the correct exact-value assertions and adds the missing `SC12 -> SC0` step; assertion counts are unchanged (indices are shifted, not dropped). I inspected the full diff `a6a14e3f8..a79bf9f25`.
- Independent run: the six guard files are **123 passed** on the candidate and **123 passed** on the extracted base `f892c0358`.
- Additional affected sets: the common 10-file canon/direct batch is **235 passed, 3 failed** on the candidate vs **277 passed, 3 failed** on base — the same 3 base-identical failures (`test_asap2_clar_contract::test_24...`, `test_asap_fc_voice_l1_decision_profile::test_direct_service_l1_payload_gets_profile_from_turn_frame`, `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`); the 19-file direct/prompt domain batch is **704 passed, 6 failed, 2 setup errors** on both candidate and base, with the same IDs. No candidate-caused failure remains in the reviewed area.

### LPARCH-R2 — resolved (evidence read and judged)

Evidence: `plans/features/epic-living-personality/evidence/delivery-shape-p35-2026-12-04.md` and `.json` (committed in `a79bf9f25`).

- Nine rows: eight real L1 completions plus the outage/fallback row.
- Provider/model recorded: `nano-gpt` / `deepseek/deepseek-v4.1-flash`; temperature 0.2, max_tokens 800.
- Canon recorded as `6e4dab7eb3b5`; I independently recomputed the active prompt hash as `6e4dab7eb3b5` and `seal_integrity() == {}`.
- Production parser path stated (`parse_l1_plan`/`normalize_l1_plan`); each row carries the raw `delivery_shape`/`reply_to_part`/`delivery_hint` values and a raw response head.
- No secrets: grep for `sk-`, `api_key`, `token`, `secret`, `bearer`, `authorization`, `password` found only the harmless `max_tokens`/«No secret» wording.
- Outage row: `parsed=false`, all plan fields null, `code_result.plan_delivery_is_multi(None)=false`, note «no model call; exactly one message by fail-closed default».
- First-pass honesty: the md note states two pronoun-only («это») requests were correctly clarified and re-run with self-contained wording; they are not counted as model successes. The re-run rows are `novel_multi` and `paced_multi`.
- Counts: **3/3 multi-intent -> `multi`** (`separate_request`, `novel_multi`, `paced_multi`); **5/5 single-intent -> `single`** (`negation`, `list`, `media`, `explicit_single`, `ordinary`), with the media row also returning `delivery_hint="media"`.
- Scope note: `paced_multi` is honoured as `multi` only. The approved contract F4 deliberately has no interval field, so the parts go back-to-back; the word «с паузой» is not a timing feature in this release (not a defect of this change).
- Non-blocking auditability note: the stored `raw_head` is truncated before `final_goal`/`delivery_shape`, so the two new fields are not visible in the stored raw snippet; the evidence relies on the recorded parsed values (plus realistic raw heads). It is sufficient for the contract's bounded P3.5 gate, but future evidence should store the full completion or at least the tail containing the new fields.

Conclusion: the evidence is genuine, bounded and consistent with the contract; it is **sufficient to release the lexical delivery-shape removal**. The remaining uncertainty is ordinary model non-determinism, covered by the fail-closed default and post-deploy observation, not by an unresolved blocker.

### Non-blocking notes from r1 — resolved

- `_direct_delivery_live_gate` docstring now correctly describes the admission gate and states that the emergency axis is not claimed (it is `module_id`-only) and that the cached read has the same TTL as admission.
- `_delivery_media` now reuses `response_extent.is_media_delivery(response_plan)`; no inline duplicate predicate.
- `part_interval_ms` and the deleted lexical symbols (`explicit_separate_messages`, `_SEPARATE_MESSAGES_RE`, `_term_requests_separate`, `_term_negated*`, `_final_one_message_request`, `_IMPERATIVE_SEND_RE`, `_NEGATED_PREDICATE_RE`) have zero references outside `tests/`/`plans/` (and zero Python references at all).

### Sweeps — sufficient

I did not reproduce the exact 164/443/1392 counts, but I independently re-ran every affected set: six guard files 123/123 on both candidate and base; the common 10-file batch matches base exactly with 3 base-identical failures; the 19-file direct/prompt domain matches base exactly at 704 passed, 6 failed, 2 setup errors. The reported «3 base-identical» and «9 base-identical» classifications are consistent with what I observed in the affected area. The repo-wide keyword run is still reported to hang on unrelated pre-existing tests; it is correctly excluded and is not needed for this change. The sweeps are sufficient for release preparation.

### Rebase instruction — lex-remainder branch

- Worktree: `.../WorkspaceData/worktrees/c742e4de9e92c489/LEXICAL-INTENT-REMOVAL-01-13f36faeeea3-e8fd21b6`, branch `feat/lexical-intent-removal-2026-12-04`, HEAD `2cd00396a`.
- Current `git merge-base HEAD a79bf9f25` is already `a79bf9f25`: the branch is already based on this commit; **no rebase is required now**.
- If it is continued from another checkout that still sits on `a6a14e3f8`, run:
  `git -C <lex-worktree> rebase --onto a79bf9f258cf8ac4a4ae7b77f8a5e77cc5337837 a6a14e3f8 feat/lexical-intent-removal-2026-12-04`
- After the rebase, re-run at minimum: `tests/test_lexical_intent_removal_2026_12_04.py`, `tests/test_asap7_direct_l1.py`, `tests/test_mca23_response_plan.py`, `tests/test_mca23_phase2.py`, `tests/test_soul1_extent_one_word.py`, `tests/test_smart_exec_evidence.py`, `tests/test_asap2_telemetry_clar.py`, `tests/test_plan_delivery_shape_2026_12_04.py`, plus the six guard files above. The branch must not reintroduce any lexical delivery-shape decision; `delivery_shape` stays sourced from the validated `L1Plan`.

### Final r2 state

- LPARCH-R1: resolved.
- LPARCH-R2: resolved.
- Residual blockers: none.
- Verdict: **APPROVED_FOR_RELEASE_PREPARATION** for exact candidate `a79bf9f258cf8ac4a4ae7b77f8a5e77cc5337837`.

