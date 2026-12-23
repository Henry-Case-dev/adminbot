# Independent review round 4 — SHOP-PRIVATE-WINDOWS-2026-12-23

**Verdict: PASS for the two targeted round-3 blockers (B1 handle/display-name conflict; B3/B11 old-public cleanup with live private delivery).**

- Branch: `feature/shop-private-windows-2026-12-23`
- Candidate / HEAD / upstream: `fa98a45dd86a07bbce0d31e643aa4d51e4a6a998`
- Previous candidate: `79fcd605309d2ea8443dbaa0b3d6343d38451a5b`
- Scope: read-only recheck of round-3 blockers only, plus preservation checks for previously accepted B2/B4/Web/B5–B12 evidence. No product edits, deploy, real Telegram/Stars calls, or secret exposure. Worktree clean; `HEAD == upstream`.
- Live Telegram three-account rendering, real Stars/payments, and offline-client ephemeral disappearance remain external residual gaps, unchanged.

## B1 — explicit typed handle + display-name conflict bypass: PASS

**Code check:** `services/shop_moderation_intent.py:1346-1550` no longer has the round-3 display-name early return. `_apply_typed_handle_constraint` always processes typed `@handles`; it compares them against model `ref`, `username`, `mention`, `target_user_id`, `mention_ids`, named roster candidates, and reason/incidental clauses; conflicts return clarification with `target_candidates=()` and no preview intent. `services/shop_moderation_intake.py` passes the turn's model reason into the L1 resolution path so reason-clause behavior is preserved.

**Own probes:**

- `probe_b1_edge.log`:
  - `Бот, ограничь @ghost_9911 Первого на три дня` + model `target_ref=p1`, `target_mention=Первый` → **clarification** `target_source_unavailable`, no preview intent/target/options, `orders=0`, `invoices=0`, stored `action=mute`, `duration_seconds=259200`.
  - `Бот, ограничь @second_user Первого на три дня` + model `p1/Первый` → **clarification** `target_ambiguous`, no preview intent/target/options, `orders=0`, `invoices=0`, action/duration preserved.
  - `@second_user Второго` + matching model → preview target `9412` only; control `@second_user` model p1/Первый still clarifies; unknown/typo model ref/mention still clarifies without wrong target/order/invoice.
- `probe_b1_extra.log` (new arbitrary unseen names/handles `Люмен/@zyr_404`, `Мирабель/@nova_77`, plus `@zephyr_q8`):
  - unknown handle + grounded display name (`@ghost_9911 Люмен`) → clarification, no preview/order/invoice, action/duration preserved;
  - different valid handle + grounded display name (`@nova_77 Люмен`) → clarification;
  - matching valid handle/owner cases (`@zyr_404 Люмен`, `@nova_77 Мирабель`, model omitted, matching username/mention) → preview only the verified member (`9701`/`9702`), no order/invoice before confirm;
  - conflicts by model `ref`, `mention`, `username`, omitted-model display conflict, and reply/handle conflict all → clarification with action/duration preserved;
  - reason clauses (`@zyr_404 ... за оскорбление @ghost_9911`, `Люмен ... за спам от @nova_77`) resolve the stated target and ignore the incidental reason handle.
- `probe_b1_more.log`: mention-only/username-only conflicts clarify; mention-only/username-only matching cases resolve the typed member; `@second_user Второго` resolves; display+other handle+model username conflict clarifies.
- `probe_b1b2.log`: prior B1/B2 controls remain intact: no unknown/different handle substitution; valid explicit handle resolves only that member; arbitrary unseen handles (`@zephyr_q7`, `@new_handle_88`, `@other_handle`) behave generically (no name hardcodes); partial/unknown/count-mismatch/read-error/absent-sync/None-sync moderation and universal resolution still clarify or return `ambiguous`/`identity_incomplete`; strict `@ghost` never resolves to display-name `Ghost`; task-plan unseen/incomplete cases still preserve options/duration.

## B3/B11 — old public draft/window cleanup with active private delivery: PASS

**Code check:** `handlers/shop_panel.py:414-566` (`close_legacy_public_windows`) no longer skips draft/window entries when `logical_deliveries` exists. `services/shop_panel_store.py:1292-1335,3005-3060` adds `mark_window_revoked` and `mark_lost` support for both `SessionStore` and `SQLitePanelDraftStore`; old tokens get `window_revoked=True` before Telegram cleanup, old cards are retired, and a live private delivery keeps `window_lost=False` on the draft path. `shop_panel_callback` continues to reject `window_revoked` old public callbacks while allowing active private delivery callbacks.

**Own probes:**

- `probe_b3_edge.log` (exact round-3 reproduction): old public draft panel anchor `777` + active private delivery; `store.legacy_public_windows()` lists the draft; `close_legacy_public_windows()` now returns `{'closed': 1, 'skipped': 0}`, deletes message `777`, sets `window_revoked=True`; old `sp:c:...` callback → `orders=0`, `invoices=0`, `stage=preview`, alert `Кнопка устарела`.
- `probe_b3_live.log`:
  - SQLite draft panel anchor, with and without old `session_message_id`: `closed=1`, `skipped=0`, old messages deleted, `window_revoked=True`, `window_lost=False`, old callbacks on both old message ids rejected with zero orders/invoices, and the live private confirm callback still works (`orders=1`, `invoices=1`, `stage=done`).
  - in-memory `SessionStore` same draft/private case: `skipped=0`, old card deleted, old callback rejected, live private confirm works.
  - old public main window + active private main delivery: `closed=1`, `skipped=0`, old main card deleted, old public registry empty, active private delivery remains `active`, live private main callback still opens the product window.
  - old public main window + active private draft delivery: `closed=2`, `skipped=0`, old card deleted, old public confirm rejected (`orders=0`, `invoices=0`), live private draft confirm works (`orders=1`, `invoices=1`, `stage=done`).
- `probe_b3.log`: prior B3 paths remain fixed: main SQLite/in-memory active-delivery expiry and cleanup-stale rejection; legacy `/shop buy moderation` cleanup-stale rejection with live legacy confirm working; old public no-private in-memory/SQLite cleanup; cancelled callback rejection; valid live main confirm creates one order/invoice.
- `probe_b3_more.log`: revoke/replacement old callback rejected, new live replacement callback succeeds.

## README / evidence claims and preservation

- `plans/features/shop-private-windows-2026-12-23/evidence/README.md` was updated for round 4: it no longer claims retention of old public floating tests; it describes the restored adapted stateful tests accurately; B2 absent/partial-sync wording matches observed behavior; B3 wording now scopes to active paths/stores, explicitly covers old public draft/window with live private delivery, and matches the probes above. No overclaim of “all active paths/stores” remains in the B3 heading/description.
- Targeted tests (`pytest_targeted.log`): `tests/test_shop_private_windows_2026_12_23.py` + `tests/test_virtual_semantic_p3_target_fallback.py` → **106 passed, 7 failed**; the 7 failures are the documented historical base failures (unresolved named target; participant question ×3; journey14 intake; invented ref; panel description payload), matching the README. The two B1 changes pass, including the updated P3 conflict expectations (`test_unrelated_username_cannot_override_live_target_ref`, `test_named_target_is_not_replaced_by_username_in_the_message`).
- Preservation (`pytest_preserved_b4_b13.log`): pending-input plain suite excluding the documented historical failure + window float + lifecycle tests → **59 passed**; B4/Dispatcher and B13 adapted stateful tests remain green.
- JS: all 11 `tests/js/shop_*.js` plus `moderation_preview_selector_test.js` pass; `node --check web/app.js` passes; AST parse of the 6 changed Python files passes; `git diff --check 79fcd6053..HEAD` is clean; worktree clean, `HEAD == upstream`.
- Round-4 diff (`79fcd6053..fa98a45d`, 7 files) touches only shop moderation/panel/store/tests/evidence; no PERMsoc, owner prompts/settings, P0, R05B, or R06 files changed. No hardcoded name/handle/example literals found in the changed production code.

## Evidence files

- `probe_b1_edge.log`, `probe_b1_extra.log`, `probe_b1_more.log`, `probe_b1b2.log`
- `probe_b3_edge.log`, `probe_b3_live.log`, `probe_b3.log`, `probe_b3_more.log`
- `pytest_targeted.log`, `pytest_preserved_b4_b13.log`, `diff_check.log`
