# Review — editable pre-confirmation (shop), 2026-12-04

- Candidate: `fb8d7f49da07e17a409431b61170febb308021d4`
- Base: `f892c0358`
- Branch: `feat/shop-editable-preview-2026-12-04`
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-EDITABLE-PREVIEW-2026-12--069ad0ca0d20-1b698624`
- Owner source: directive §6 (editable pre-confirmation; per-field and natural edits; server revalidation/price/conflict; stale-confirmation invalidation; published proposal immutable)
- Verdict: **NEEDS_FIXES**

## 1. Independent result

The sequential path works: a moderation preview is edited in place, the server re-verifies the target, re-prices, re-checks availability, increments the session revision and embeds a material fingerprint in the confirm callback. A fully sequential replay of an old fingerprint is rejected (`preview_changed`); the current fingerprint confirms the shown price/term. The prompt seal and factory-set pin are genuine. Personality prompts were not touched.

The candidate is not acceptable as-is because of three concrete defects:

1. an edit can overwrite a `purchased` (or `cancelled`) session because `_preview`/`_clarify` write `state=preview/collecting` without a compare-and-set; a concurrent edit then allows a **second order and second invoice**, and reopens a published proposal;
2. the prompt-registry snapshot audit fails (`118` blocks vs the `117` pin) and the prompt contract §2/§5 was not updated;
3. for `personality_vote` the preview ignores the term selected on the product card (always the catalog default), the displayed price belongs to that default, and the new editor offers no duration field; with real tiers the product can even become unpurchasable (`Этот срок не входит в доступные тарифы`).

Additionally, the new `preview_changed` recovery path re-renders the stored (old) preview, not a fresh offer; the legacy `/shop buy` preview surface still has no per-field editing and no fingerprint; and no real Telegram rendered check of the new keyboard was performed (the candidate is not deployed; the runner endpoint is stale).

## 2. Evidence actually run

- `python -m pytest tests/test_shop_editable_preview_2026_12_04.py tests/test_shop_moderation_intake.py -q` — 31 passed.
- `python -m pytest tests/test_shop_panel.py -q` — 45 passed.
- `python -m pytest -k shop -q` — **672 passed, 4 failed**: the four pre-existing grant-union failures listed in §4; no changed path there.
- `python -m pytest tests/test_evol018_prompt_audit.py tests/test_p0_prompts_core.py tests/test_expression_isolation_followup.py tests/test_prompt_field_audit.py -q` — 37 passed, **2 failed**:
  - `test_prompt_field_audit.py::test_registry_snapshot_counts_are_stable` — **new**, caused by this branch (`118 != 117`);
  - `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` — pre-existing/unrelated block `direct.base.synthesizer`; the new block is not the uncovered one.
- `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == 66e8c10e8400`; `sha12(_EDIT_SYSTEM_PROMPT) == a6e3755a7738`; `test_evol018` passes. No laundering found.
- `git diff --name-only f892c0358..HEAD` shows no personality/prompt canon files other than the shop/intent blocks; owner personality prompts untouched.
- Concurrency probe (service level, real store/catalog with a gated LLM): preview 50★ → confirm order 1/invoice 1 → in-flight duration edit finishes after purchase and writes `state=preview` while `order_id` remains order 1 → confirm with the new fingerprint creates **order 2/invoice 2**. This is reproduced below in R-SHOP-EDIT-01.
- The submitter's exact `113 targeted` / `72 prompt/agentic` selections were not provided; the affected files above plus the full `-k shop` selection were run. Counts differ slightly; no weakened or deleted assertions were found in the changed tests.
- Live Telegram visual check: `gateway_cli --mode local status` → `network_unavailable` / `endpoint_stale`; port 9222 is up, but the canonical test chat is served by production `master`, not this branch (`git branch -a --contains fb8d7f49d` lists only the feature branch). The candidate's new keyboard cannot be rendered before deployment/test instance. This is a real gap, not a pass.

## 3. Findings

### R-SHOP-EDIT-01 [P0, blocking] Edit/confirm race resurrects a published session and creates a second order

- Where: `services/shop_moderation_intake.py`
  - `_preview` writes `state=SESSION_PREVIEW` via `self._store.update_session(session_id, state=..., preview=...)` **without** `expected_state` or a revision guard (lines 645–652 in this tree);
  - `_clarify` does the same with `state=SESSION_COLLECTING` (lines 473–477);
  - `edit_field` checks the state only at entry (lines 754–771), then awaits the LLM/target/offer;
  - `confirm`'s CAS is only `preview -> purchasing` (lines 1065–1067), so it cannot detect that the preview was replaced after it read the session.
- Reproducer (actual): create a moderation preview with a reply; start `edit_field(field="duration", duration_seconds=7200)` and pause the edit LLM; confirm with the current fingerprint while the edit is in flight (order 1 + invoice 1; state `purchased`); release the edit: it finishes `_finalize_moderation -> _preview` and writes `state=preview` while `order_id` still points at order 1; confirm with the new fingerprint → order 2 + invoice 2. Observed: `orders=2, invoices=2`, session state `preview` with an existing `order_id`. The probe used the real SQLite store/catalog with a gated LLM and no claim port; the state resurrection is independent of the claim port, and a target/duration change to a different resource avoids a same-target claim. Even where a production claim blocks the second charge, the published session is still reopened and the contract is violated.
- Expected: after a purchase (and after a cancel) an in-flight edit/describe must fail with `purchased`/`cancelled`; no preview/collecting write may overwrite a terminal state; no second order/invoice.
- Impact: double order/invoice, and a published proposal can be reopened/edited, directly violating "published proposal cannot be silently changed" and the "never twice" condition. Handler claims (`_sessions.claim_confirm`) only serialize confirm-vs-confirm; the edit path does not take that claim.
- Fix direction: make every `_preview`/`_clarify`/`describe` write a CAS on the expected state (or revision) and reject when the row moved to `purchased`/`purchasing`/`cancelled`/`expired`; re-read the session after each await; or serialize per intake session with a lock. Add a deterministic edit-vs-confirm and edit-vs-cancel test.

### R-SHOP-EDIT-02 [P1, blocking] Prompt audit does not pass: registry snapshot pin and contract §2/§5 are stale

- Where: `tests/test_prompt_field_audit.py::test_registry_snapshot_counts_are_stable` (lines 303–310 in this tree) still pins `len(blocks)==117`, `with_text==116`, seals `116`, labels `107`, code-only `77`; the new block `shop.moderation.edit_intent` makes the actual values `118/117/117/108/78`.
- Actual: `AssertionError: блоков 118: обновите §2 контракта и этот пин` (independent run, not a summary). `docs/prompt-versioning-contract.md` still says `117 блоков, 116 с текстом, 107 меток, 78 code-only` (line 68) and `84 кандидата / 82 закрытых` in §5 (lines 241–254); the new block is `85/83`.
- Expected: the prompt audit test and the contract counters updated in the same commit, as the test/docstring require; `test_evol018` alone is not the whole audit.
- Impact: owner requirement 5 ("the prompt audit passes") is not met; the claimed 72 prompt/agentic set cannot be taken as covering the full prompt audit: this file fails on the candidate. The seal/fingerprint themselves are genuine (§2), so this is a missing audit update, not prompt laundering.
- Note: `test_every_editable_prompt_has_reachable_surface` also fails, but on `direct.base.synthesizer`; that block/test is untouched by the diff and appears to be a pre-existing baseline failure, not a veto for this branch.

### R-SHOP-EDIT-03 [P1, blocking for the stated scope] `personality_vote` term/price is not the selected one and cannot be edited

- Where: `services/shop_moderation_intake.py::_describe_personality` uses `int(spec.default_duration_seconds or 86400)` (line 437) and never receives the term chosen on the product card; `handlers/shop_panel.py::_handle_intake_describe` calls `intake.describe(...)` without the panel `session.duration_seconds` (lines 958–961); `EDIT_FIELDS[ProductKey.PERSONALITY_VOTE]` only contains `proposal` (lines 172–177); `edit_field` rejects any other field for personality (lines 776–780).
- Reproducer A (actual): `shop.products.personality_vote.tiers=[{3600,50},{604800,300}]`; start `sp:start:personality_vote:604800`; describe "Сделай бота пиратом" → preview says `Срок роли: 1 ч (сут.)` and `150 ⭐` (default `86400`) while the selected term was `604800`/`300`; field buttons are `['Подтвердить и оплатить','Изменить предложение','← Назад','Отмена']` — no duration.
- Reproducer B (actual): tiers `[3600, 604800]` (default `86400` absent) → preview `Этот срок не входит в доступные тарифы`; the product cannot be purchased at the selected 7-day tier.
- Expected per owner §6: the preview shows the service/addressee/duration/parameters and the **real** price; a specific field (including the term where the catalog has a term) can be edited; the server re-validates/re-prices. This branch extends the card to `personality_vote` but leaves its term fixed/uneditable.
- Impact: the user's chosen term is silently replaced by the catalog default; the shown price belongs to that default; with tier sets that do not include the default, the product is unpurchasable. This is pre-existing in `_describe_personality`, but it is inside the new feature's claimed product scope and is not covered by the new tests (they use a flat price).
- Fix: pass the selected duration from the panel into `describe`/`_describe_personality`, add the duration field and `edit_field` support for `personality_vote`, or explicitly scope/disable personality term selection and document it. Add tiered personality tests.

### R-SHOP-EDIT-04 [P1, blocking] `preview_changed` recovery shows the stale stored card, not a fresh preview

- Where: `handlers/shop_panel.py::_handle_intake_confirm` (lines 1025–1039) calls `intake.session_view(...)` on `preview_changed` and re-renders `panel.intake_view(session, fresh)`; `services/shop_moderation_intake.py::session_view` (lines 1158–1204) returns `session.preview` unchanged — it does not re-offer/recompute.
- Reproducer (actual, claim port returning a live `EXCLUSIVE`/biddable conflict with the same required price after the preview): `confirm` with the shown fingerprint → `STATUS_UNAVAILABLE reason=preview_changed`; `session_view` returns the **old** preview with the **old** fingerprint and old text; the handler re-renders that same card, so the next confirm loops with the same `preview_changed`. No order/invoice is created (safe), but the user cannot proceed without an edit/restart and the message says "Проверьте обновлённую карточку" while showing the old one.
- Expected: after a live price/conflict change, show a freshly recomputed preview and a new fingerprint, then require a new confirmation (owner: "confirm after a price/conflict change … none may create an order at the old price or twice").
- Fix: add an intake refresh that re-runs `_preview` from the stored typed intent/params (no LLM) and updates the fingerprint/card; use it in the `preview_changed` handler. Add a real live-conflict test (the current `test_conflicting_active_service_invalidates_previous_preview` toggles vote availability, not a claim/conflict).

### R-SHOP-EDIT-05 [P2, scope decision] The legacy `/shop buy` preview bypasses the new contract

- Where: `handlers/shop_votes.py::_send_outcome` / `_preview_keyboard` (lines 81–93, 121–143) still emits `shopmod:ok/no/edit`; `shopmod_callback` calls `intake.confirm(... session_id=target_id)` **without `expected_fingerprint`** (lines 218–225) and `begin_edit` for edit (line 234), i.e. whole-description re-entry, not per-field.
- Impact: if `/shop buy moderation ...` remains a supported purchase entry, the owner's per-field edit and stale-confirmation contract is not satisfied there. The docstring calls it a hidden compatibility path, not the main UX; this needs an explicit decision: route it to the same card/fingerprint or retire it. The new tests cover only the panel path.

### R-SHOP-EDIT-06 [proof gap] No live Telegram rendered check of the new keyboard

- The change adds a new inline layout: confirm row + up to two field rows + back/cancel; plus `intake_fields_view`, `intake_duration_view`, `intake_action_view`. Handler tests assert labels/callback data, but no real Telegram render was observed. `gateway_cli --mode local status` reports `network_unavailable`/`endpoint_stale`; CDP 9222 is up, but the canonical chat's bot is production `master` (this branch is not merged/deployed), so the new card cannot be produced there.
- Static check only: generated callback data is below 64 bytes in the worst realistic case (`sp:ic:<32-hex>:<price>:<12-hex>` ≈ 59), rows have at most 2 buttons, labels are short. That is not a rendered visual check.
- Required before calling the UI verified: deploy to a test instance (or immediately post-release) and exercise the preview, each field button, natural correction, old-card confirm and published-edit refusal through the gateway in «Тестовая», recording raw message ids. Do not claim UI verified from handler tests alone.

### R-SHOP-EDIT-07 [test gap, supports 01/04/03]

- New tests are meaningful and not weakened (the prompt-test edits are pin changes only; no deleted assertions). Missing: edit-vs-confirm and edit-vs-cancel concurrency; a real live claim/conflict change (not just vote availability); tiered `personality_vote` term/price; and the legacy `shopmod:ok` surface. These are the cases where the accepted path currently fails.

## 4. Baseline failures (disclosed, not a veto)

- `-k shop` (actual): `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`; `tests/test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`; `test_union_emergency_stop_blocks_effect_and_refunds`; `test_union_revoked_grant_blocks_effect_and_refunds`. All fail in grant scope (`grant_unavailable`), in code paths not touched by this diff; the submitter reports them reproduced on base. Not counted as this branch's defects.
- `tests/test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` fails on `direct.base.synthesizer`, a block and test untouched by this diff; independent baseline, not the new `shop.moderation.edit_intent` block. The **count** failure in the same file is new and is R-SHOP-EDIT-02.

## 5. Identity and merge order

- This branch resolves the target **only from the replied Telegram message**: `_reply_satisfies`, `_reply_from_intent`, `resolve_target`/`verify_target`, and the `intake_edit_prompt_view` text ("Ответьте на сообщение участника..."). `parse_edit_intent` uses `target_mention` only as a cross-check; it does not resolve names and does not claim to. Correct for this branch.
- Merge implication: the separately approved addressee branch must be merged and this branch's target-edit path adapted to the generalized resolver (`edit_field` target branch, `_reply_satisfies`, `_reply_from_intent`, `verify_target`, and the prompt text). Otherwise the combined result still requires a reply for edited targets and the owner's multi-source requirement is not met even after both merges. The fingerprint already covers `params`; ensure the generalized resolver writes the resolved typed target there so it stays bound to the card.

## 6. What is verified / good

- Sequential per-field paths: target (reply identity + re-verify), duration (server re-price), action (registry id + re-validate); natural corrections go through the same LLM planner, not a phrase list; no new lexical intent mechanism in product code.
- `_finalize_moderation` routes both the initial description and every later edit through `verify_target` and `_offer` (catalog evaluate, pricing revision, live conflict, membership/protection); `_preview` bumps `revision`.
- Confirm fingerprint covers product, typed params, duration, price, pricing revision and live conflict state/holder/bid; sequential old-fingerprint and old-price confirmations are rejected; the pre-existing concurrent-confirm CAS still creates exactly one order for confirm-vs-confirm.
- Published state is refused by `edit_field`/`cancel` in the sequential path; the normal cancel/re-create lifecycle is not modified and no old vote/order reuse was found outside the race.
- Prompt: new `shop.moderation.edit_intent` is registered with `code_source=_EDIT_SYSTEM_PROMPT`; seal `a6e3755a7738` equals `sha12` of the real text; `FACTORY_SET_SHA256_12=66e8c10e8400` equals the recomputed registry print; owner personality prompts untouched.
- Tests: new/extended tests assert the same card id, old fingerprint rejection, price/term changes, target re-verification, published refusal, cancel with no order, and strict callback parsing; the changed prompt tests only update pins.

## 6a. Minor observations (non-blocking)

- `EDIT_FIELDS[ProductKey.MODERATION]` is static: the card offers "Изменить срок" even for `kick` / `delete_message`, where `build_intent` discards the term; choosing a duration is a visible no-op. Filter the field list by the current capability or explain the no-op.
- `_handle_confirm` delegates intake products to `_handle_intake_confirm` without passing `fingerprint`/`price_xtr` (`handlers/shop_panel.py:1357–1360`). New intake cards use `sp:ic` with the fingerprint, so this is not the current exploit path, but the delegation is inconsistent and should pass the values or be removed.
- `_duration_options` performs an extra `_offer` evaluation per tier on every preview render; correct but potentially slow with many tiers; no correctness finding.

## 7. Required before re-review

1. Fix R-SHOP-EDIT-01 with a CAS/lock on every intake session write and add the edit-vs-confirm/edit-vs-cancel tests; prove no second order/invoice and no reopening of a published session.
2. Update `tests/test_prompt_field_audit.py` and `docs/prompt-versioning-contract.md` §2/§5 for 118/117/117/108/78 and 85/83; make the prompt audit pass in the candidate run.
3. Fix R-SHOP-EDIT-03 (pass the selected term into the personality preview, expose/validate the term edit) or explicitly scope the feature to moderation and disable the ignored term selection; add tiered tests.
4. Fix R-SHOP-EDIT-04 (fresh preview on `preview_changed`) and add a real live-conflict test.
5. Decide/align R-SHOP-EDIT-05; then perform R-SHOP-EDIT-06 live rendered check on the deployed/test candidate and record raw evidence.
---

# R2 Review — `9598e5aaafe4e175ac77f7c6b4625589e8626491` (same branch)

- Candidate: `9598e5aaafe4e175ac77f7c6b4625589e8626491`
- Previous reviewed candidate: `fb8d7f49da07e17a409431b61170febb308021d4`
- Base: `f892c0358`
- Verdict: **APPROVED_FOR_RELEASE_PREPARATION** (controlled deployment; see the post-deploy condition in §R2-6)

## R2-1. R-SHOP-EDIT-01 — closed

Independent CAS inspection: `_preview` checks the expected state+revision before pricing and CASes `state=preview` with `revision=expected+1, expected_state, expected_revision`; `_clarify` CASes `collecting` the same way; the unavailable branch clears the preview by CAS. `confirm` captures `session.revision`, re-reads the session after `_offer`, rejects a different revision as `preview_changed`, then CAS-claims `preview -> purchasing` with `expected_state=preview, expected_revision=captured`. `cancel` CASes state+revision.

My R1 reproducer now: preview 50★ → in-flight duration edit paused → confirm creates order 1/invoice 1 (`purchased`); release edit → edit returns `purchased`, session remains `purchased`, **orders=1, invoices=1**. Edit-vs-cancel: cancel wins (`cancelled`); release edit → edit returns `cancelled`, session remains `cancelled`, orders=0, invoices=0. Eight concurrent confirms with the same fingerprint: statuses `purchased + 7×error`, **orders=1, invoices=1**, session `purchased`. No reopening of purchased/cancelled and no second charge in the normal window. The new tests `test_edit_vs_confirm_cas_prevents_second_order` / `test_edit_vs_cancel_cas_keeps_the_draft_cancelled` pass.

## R2-2. R-SHOP-EDIT-02 — closed

Measured: `blocks=118`, `with_text=117`, `seals=117`, `labels=108`, `code_only=78`; the field-audit pin now matches, `docs/prompt-versioning-contract.md` §2 says 118/117/108/78 and §5 says 85/83. `test_evol018` passes with `85 candidates / 83 closed / 2 allowlist / 0 outside`. `FACTORY_SET_SHA256_12=factory_set_fingerprint()=66e8c10e8400`; `FACTORY_REVISION_SEALS['shop.moderation.edit_intent'] = ('shop-moderation-edit-intent-01','a6e3755a7738')`; `sha12(_EDIT_SYSTEM_PROMPT)=a6e3755a7738`. The remaining `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` failure is the pre-existing `direct.base.synthesizer` block, untouched by this diff; not caused by the new block. Prompt suite actual: 38 passed / 1 failed (that baseline).

## R2-3. R-SHOP-EDIT-03 — closed

`_describe_personality` now accepts `duration_seconds`; the panel passes `session.duration_seconds`; `_preview` stores `duration_seconds` in the typed intent; `EDIT_FIELDS[PERSONALITY_VOTE]` includes `duration`; `edit_field` handles the duration field (button or natural text). Independent probe with tiers 1h/50★ and 7d/300★: initial preview `604800/300` (not the old 86400/150); fields `proposal,duration`; edit to 3600 → preview `3600/50`, new fingerprint; stale old fingerprint → `unavailable preview_changed`, orders=0; fresh fingerprint → `purchased`, orders=1, invoices=1, quote `duration=3600, price=50`. New tests pass.

## R2-4. R-SHOP-EDIT-04 — closed

`refresh_preview` re-offers the typed intent through `_finalize_moderation` (or `_describe_personality`) with a state+revision CAS, updates the preview, recalculates the price and fingerprint; the handler's `preview_changed` branch calls it and re-renders the fresh card. The new handler test passes: stale card → alert, confirm data/fingerprint changed, fresh confirm creates exactly one invoice/order. My independent conflict probe (claim view changed, same tier price) also produced a fresh card/fingerprint and rejected the old fingerprint; the fresh confirm in that synthetic probe hit the fake claim port's `ReplaceStale` order-service exception (after creating an order), which is a limitation of the hand-made claim port, not a refresh-path finding — the real claim port is exercised by the existing auction/panel suites. The loop back to the old card is gone. Residual non-blocking: the refresh composition with a live claim is not separately integration-tested (the existing auction/panel suites cover the claim port; the fresh-card handler test covers the refresh; the synthetic probe's `ReplaceStale` is the fake port, not a product path); and a live **price** change still returns `price_changed` (unavailable message) rather than auto-refreshing; no order is created and no old price is charged.

## R2-5. R-SHOP-EDIT-05 — decision

The legacy `/shop buy` `shopmod:ok` now carries the material fingerprint (`_preview_keyboard(..., fingerprint=...)`, `shopmod` callback len 4, `intake.confirm(expected_fingerprint=...)`), so a stale legacy card cannot confirm changed conditions. **Decision: acceptable as a hidden compatibility entry for this release**, as documented by `handlers/shop.py` ("hidden compatible path, not the main UX"). Residual: its edit remains whole-description (`begin_edit`), not the owner §6 per-field card; it must stay unadvertised and is a retirement/alignment backlog item. If the owner treats `/shop buy` as a supported purchase entry, this is not fully aligned and must be fixed/retired; the native panel is the released per-field surface.

## R2-6. R-SHOP-EDIT-06 — decision

The live Telegram rendered check is still not done: the candidate is undeployed, `gateway_cli --mode local status` reports `network_unavailable`/`endpoint_stale`, and the canonical test chat's bot is production `master`, which cannot render this branch's new keyboard. **Decision: this is an acceptable post-deploy obligation for release preparation**, not a pre-release blocker, because the new surface cannot be produced before deployment and the pre-deploy handler tests/static limits are complete. The deployment must be controlled and the live check mandatory immediately after: preview, each field button, natural correction, old-card confirm, published-edit refusal, with raw message ids; rollback ready. The UI is not claimed verified until that evidence exists.

## R2-7. Regression

- `python -m pytest -k shop -q` → **679 passed, 4 failed**; the four are the same pre-existing grant-union failures (`test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`, `test_shop_union_grants::{test_union_real_grants_issue_consume_and_execute,test_union_emergency_stop_blocks_effect_and_refunds,test_union_revoked_grant_blocks_effect_and_refunds}`), untouched by this diff. The slight 679 vs the submitter's 678 is a selection/current-test-count difference; no new failure.
- Prompt files: **38 passed / 1 failed**, the pre-existing `direct.base.synthesizer` surface test; counts/seal/factory fingerprint pass.
- Combined `test_shop_votes_handlers.py` (9) + `test_shop_agentic_execution.py` (30) + `test_p0_prompts_core.py` (9) + `test_prompt_field_audit.py` (15): **62 passed / 1 failed** (the same pre-existing surface test); the exact "agentic/core 83" and "registry 11/1" selections were not provided one-to-one, so those counts were not reproduced literally, but the affected files show no new failures.
- New/edited shop tests: **46 passed** (editable preview, moderation intake, vote handlers). The new tests add race/cancel/refresh/tiered-personality coverage; no assertion was weakened or deleted in the changed tests; the prompt tests only update pins.

## R2 residual non-blocking observations

- `price_changed` (live price, no revision change) still shows the unavailable message instead of a fresh card; safe (no order) but not the `preview_changed` refresh behavior. Follow-up if the owner wants a single fresh-card recovery for both reasons.
- `EDIT_FIELDS[MODERATION]` still offers "Изменить срок" for `kick`/`delete_message` where the term is discarded; visible no-op, no charge.
- Personality duration natural-language failure (`llm_unavailable`/`prompt_empty`) can map the panel stage to `awaiting_edit_action`; the next retry then fails on the wrong field. Transient/UX edge; the button path and the tiered test pass.
- The 120s stale-claim recovery in `confirm` is pre-existing and unchanged; the normal concurrent-confirm test (including 8 fingerprints in the independent probe) creates one order/invoice.

## R2 conclusion

The four R1 blockers are closed with independent reproducers. The only remaining pre-release proof gap is the live Telegram rendered check, which is an explicit post-deploy obligation for a controlled deployment (not a pre-release blocker). With the hidden legacy entry accepted and the non-blocking residuals recorded, the candidate is **APPROVED_FOR_RELEASE_PREPARATION**.