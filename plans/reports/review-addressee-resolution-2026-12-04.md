# Review — ADDRESSEE-RESOLUTION-01 (addressee resolution for chat moderation)

- Verdict: **NEEDS_FIXES**
- Candidate: `1a37f1582a5ed256b52f25428c1b1392ee9206c3` (`feat/addressee-resolution-2026-12-04`)
- Base: `f892c0358` (2.58.305)
- Diff: 14 files, +1397/−128 (`services/addressee_resolution.py` new; moderation intent/intake, bot wiring, prompt seal, panel text, tests)
- Review worktree: `.../worktrees/c742e4de9e92c489/ADDRESSEE-RESOLUTION-01-0bfa4f05f714-b392a603` (read-only; probes removed)
- Base reproduction: detached copy of `f892c0358` (removed after use)

## What was verified (independent evidence)

1. **Roster is real data, model returns only a handle.**
   `services/addressee_resolution.build_roster` builds candidates from the replied Telegram message (`ReplyTarget`), `DatabaseService.get_active_participants` (chat-scoped `smart_messages`, same source as Direct), chat aliases (`build_alias_resolver(chat_id)`, global+chat), chat-scoped `get_smart_message_by_tg_id` message links, and live turn users. `ParsedIntent` has no user/message id field; `target_ref` is resolved only through `roster.get(ref)`. `_message_link_candidates` deliberately drops the author id (forward safety) and keeps `message_id` only for delete.
   `bot.py:1455-1459` wires the real `db` and `LiveAliasView aliases` into `ShopModerationIntake` (scope confirmed).

2. **Server verification before any order.** `resolve_target` rejects self/bot and requires a real id; `verify_target` checks chat type, bot rights, target membership (`member`/`restricted+is_member`), creator/administrator protection and (new) `user.is_bot`. `describe` calls it before preview; `confirm` re-runs `validate_frozen_intent` + `verify_target` **before** `_service.start_purchase` (`services/shop_moderation_intake.py:761-784`). Test `test_confirm_revalidates_target_membership` proves no order is created after the target left (asserts `list_by_user == []`), so revalidation really precedes purchase.

3. **Prompt seal.** Runtime at candidate: `seal_integrity() == {}`, `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == "869f70e2396d"`, `sha12(factory text of shop.moderation.intent) == "183dbd4b7540"`. Only `shop.moderation.intent` was altered (functional system prompt: roster refs / explicit target fields); no owner prompt (Personality Core/Expression/…) touched. `tests/test_evol018_prompt_audit.py`, `test_expression_isolation_followup.py`, `test_p0_prompts_core.py` 24 passed; audit pins 370 files / 84 candidates consistent with `docs/prompt-versioning-contract.md`.

4. **Panel wording.** `prompt_view(PanelSession(MODERATION, awaiting_description))` renders the new text (152 chars, HTML-escaped, no layout change; Telegram message body, buttons unchanged). 45 `tests/test_shop_panel.py` tests pass. No Playwright/Browser Use run: no web/Mini-App layout or interaction changed; a focused render check is sufficient here.

5. **Tests actually run.**
   - `tests/test_addressee_resolution.py + test_shop_moderation_intake.py + test_shop_moderation_intent.py + test_shop_panel.py` → 98 passed.
   - Focused shop/moderation set (8 files incl. vote effects/lifecycle/adaptive/dynamic panel) → **174 passed** at candidate; same set without the new files → 153 passed at base.
   - Wider `-k shop`: 666 passed, 4 failed (`test_shop_union_grants.py` ×3, `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`). All 4 reproduce identically at detached base `f892c0358` (`grant_unavailable` env), so pre-existing/unrelated. Note: the stated "two pre-existing failures" was not reproducible as exactly two in any focused set I ran; the only relevant pre-existing failures are these four.

## Blocking findings

### F1. An unknown/invented `target_ref` silently resolves to a different participant (violates "not found asks")
- Expected: if the model returns a non-empty `target_ref` that is neither `reply` nor a roster ref, the server must ask (`target_unresolved`) — same as the covered `"p999"` case.
- Actual: `_explicit_target` only promotes a non-roster ref to a username if it matches `USERNAME_RE` (4–32 alnum/underscore). A short or malformed ref (`"p7"`, `"p99"`, `"zzz"`) falls through to `(None, "")`, and `resolve_target` then silently uses the reply author / previously established target.
  End-to-end probe through the real intake: reply to user 5005, model payload `{"capability":"mute","target_ref":"p7"}`, roster `[reply, p1]` → `STATUS_PREVIEW`, `target_user_id=5005` (no clarification). With `established=5006` and no reply, `"p7"` silently resolves to 5006.
- Impact: a hallucinated ref can direct the paid action at the reply author / previously established person instead of asking. Preview text shows the name (mitigation), but the stated contract "not found asks" and "server verifies the model's decision" is broken. Reproduced directly and end-to-end.
- Why tests missed it: `test_model_invented_ref_is_never_accepted` uses `"p999"` (5 chars → parsed as username → unresolved); no case for short/unknown refs, and no case with `established` set.
- Expected fix: any non-empty ref that is not `reply` and not in the roster → `target_unresolved` (do not fall through); keep `reply`/roster behavior. Add tests for `"p7"`/`"zzz"` with and without reply/established. Related same-class issue: a display name placed in `target_username` is dropped by `USERNAME_RE` and then falls back to reply — preserve it as an unresolved target instead of silently ignoring it.

### F2. Cadence above the SQLite INTEGER range breaks execution after payment (regression of the cap removal)
- Expected: removing the arbitrary `<=1000` cap must not make an "absurd" cadence break execution (explicit acceptance item).
- Actual (runtime): `build_intent` and `validate_frozen_intent` accept any positive int — `2**63` and `10**30` return `reason=""` and are frozen. `ShopVoteStore.create_rule` then raises `OverflowError: Python int too large to convert to SQLite INTEGER` for cadence `>= 2**63` (verified against a real `shop_moderation_rules` table; `2**63-1` stores fine). Rule persistence happens in `shop_vote_lifecycle._apply_moderation` **after** payment/vote/grant consumption; the exception is not a `ShopEffectFailed`, so the inline fail/refund path is skipped and the vote stays `EXECUTING` (tick catch → stale/attention recovery) with the purchased action undelivered. A ~4300-digit cadence can also exceed Telegram's message limit in the preview.
- Basis for a bound is real: SQLite signed 64-bit storage (and Telegram message size), not a product preference. Base rejected `cadence > 1000`, so this failure mode is newly introduced.
- Expected fix: reject `cadence > 9_223_372_036_854_775_807` with a stated storage reason (or store cadence as TEXT); keep `0`/negative rejection; add boundary tests at `2**63-1` / `2**63` and a cadence preview-length case.

## Non-blocking observations (park, do not veto)
- A message link identifies a **message**, not a participant: for mute/kick/ban the linked message author is intentionally dropped, so "a participant may be identified by a message link" works only for delete-message; other person targets must use reply/@username. Fail-closed (asks), no wrong target; if the owner reads the source list strictly, extend the link path to a person candidate or document the boundary in the user-facing text.
- `@username` resolution may issue up to the existing participant cap (150) sequential `get_chat_member` calls per describe when the username is not in the roster; FloodWait/errors are swallowed per member and degrade to "ask". Existing 24h/150 participant window is reused (no new limit), but watch latency/rate limits in live use.
- Confirm-time revalidation returns `STATUS_CLARIFICATION` without moving the session out of `PREVIEW`; a repeated Confirm re-runs revalidation (no payment) — acceptable but slightly inconsistent UI state.
- On a later turn, replying to another member while answering the bot's question prefers the reply author over a previously established target (preview shows the name). Acceptable; no protected-effect hole found.
- `delete_message` still requires a message reference (reply or chat-scoped t.me link) — correct, a message id cannot be derived otherwise; revalidation checks bot delete rights but not that the message still exists (pre-existing, refund path on execution failure).
- Paid task `addressed_user_id` remains not membership-verified — separate capability, untouched by this change, no new hole introduced here.

## Verdict
**NEEDS_FIXES** on F1 and F2. Both are small, localized corrections in `services/addressee_resolution.py` / `services/shop_moderation_intent.py` plus tests; the rest of the addressee resolution, confirm-time protection and prompt seal are sound.

---

## r2 verdict — APPROVED_FOR_RELEASE_PREPARATION

- Candidate: `9fa5d1583a396c2f42ff8a2105569c53679f8b99` (`fix(shop): reject invented refs and bound cadence to storage limit`)
- Previous candidate: `1a37f1582`; original base `f892c0358`
- r2 diff: 6 files, +175/−21 (`services/shop_moderation_intent.py`, `services/shop_moderation_intake.py`, 4 test files). No other production file changed; `addressee_resolution.py`, `prompt_registry.py`, `bot.py`, `shop_panel.py` untouched.

### F1 — resolved (independently reproduced)

Code: `_materialize_target` no longer promotes `target_ref` to a username; `_explicit_target` accepts only `reply`, a real roster handle, or an empty ref. Any other non-empty ref returns `target_unresolved` immediately (plus a defensive final check) — no fallback to reply or `established`. `parse_llm_intent` now preserves a non-username `target_username` instead of dropping it.

Independent probes at `9fa5d1583`:
- reply to 5005 + model `target_ref="p7"` through the real intake → `STATUS_CLARIFICATION` ("Не нашёл такого участника…"), target `None`, `orders=[]`, `invoices=0` (was PREVIEW target 5005 at `1a37f1582`).
- established preview (5005) then `target_ref="p7"`, no reply → `STATUS_CLARIFICATION`, target `None`, `orders=[]`, `invoices=0` (was silent 5005).
- `target_username="Лёха"` (display name) → `STATUS_CLARIFICATION`, target `None`, no order (stays unresolved, not promoted).
- `target_ref="reply"` with no reply: with `established` → uses `established` (5006, unchanged); without → `target_required` (unchanged). Empty ref → reply fallback (unchanged).
- Valid handles still work: `p1` → 5006, `reply` → 5005, `m321` → message 321; `p2`/`p7`/`p99`/`zzz`/`@u5005`/`m999` → `target_unresolved`.

New tests: 5+5 parametrized short-ref cases (reply and established), misplaced-display-name case, intake end-to-end no-fallback. All pass and would fail a fallback implementation.

### F2 — resolved (independently reproduced)

Code: `MAX_CADENCE = (1 << 63) - 1` with the stated basis = SQLite signed 64-bit storage of `shop_moderation_rules.cadence` (not product policy; 1..limit accepted). Enforced in `build_intent` (`cadence_too_large`), `validate_frozen_intent` (`IntentError("cadence_too_large")`) and therefore in confirm-time revalidation before `start_purchase`; the execution path (`_intent_for_order`) also validates frozen params and turns overflow into `ShopEffectFailed`, not `OverflowError`.

Independent probes at `9fa5d1583`:
- `1` and `9223372036854775807` accepted by `build_intent` and `validate_frozen_intent`; `2**63`, `10**30`, `MAX+1` → `cadence_too_large` in both; `0`/`-1` → `cadence_invalid` (distinct codes).
- Real store: cadence `9223372036854775807` persists and reads back exactly; `2**63` still raises `OverflowError` only when inserted directly (outside the now-guarded app path).
- Confirm with an r1-style oversized but *consistent* session (top-level and `params` cadence `2**63`) → `STATUS_ERROR` ("Предложение повреждено"), `orders=[]`, `invoices=0` — rejected before order/payment.
- Intake describe with model cadence `2**63` → `STATUS_CLARIFICATION` with the "шаг" text, no order/invoice.

New tests: storage-limit accept/reject matrix, `build_question` length at max, real-store roundtrip at `2**63-1`, intake pre-payment rejection.

### Nothing else regressed

- Roster-only identity, exact-key matching, membership/rights verification, bot protection, confirm-time `verify_target`, delete-message message requirement: unchanged code paths; covered by the 238-test run.
- Prompt seal unchanged at the new HEAD: `seal_integrity() == {}`, `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == 869f70e2396d`, `shop.moderation.intent` seal `('shop-moderation-intent-02','183dbd4b7540')`.
- Parked non-blocking observations (message-link-as-person, @username lookup fan-out, clarify/UI state, reply-vs-established precedence, delete-message reference, paid-task `addressed_user_id`) remain unchanged, none addressed or worsened.
- New parked note: confirm validates the frozen top-level intent while `start_purchase` uses `params`; both are always written from the same `IntentDraft` (`as_intent()` builds on `as_params()`), so no application path can desync them. A direct DB edit of only `params` could still create an order, but that is outside the write path; not a blocker, parked as defense-in-depth.

### Test evidence (r2)

- Affected set = 14 files (addressee, moderation intent/intake, panel, panel lifecycle, vote effects, vote lifecycle, adaptive, dynamic panel, vote store, votes handlers, prompt audit, expression isolation, p0 prompts) → **238 passed**.
- Previously reproduced pre-existing failures unchanged: the 4 `shop_union_grants`/`shop_durable` `grant_unavailable` tests fail identically at candidate `9fa5d1583` and at detached base `f892c0358` (re-ran in the existing base worktree); unrelated environment issue.

### Residual blockers

None. F1 and F2 are closed with independent runtime evidence; no new material risk found in the r2 diff.