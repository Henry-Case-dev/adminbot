# SHOP-EXEC-AVATAR вЂ” assembly evidence

Date: 2026-12-04 (UTC+12)
Epic: EPIC-LIVING-PERSONALITY v0.6 В§8.2-8.3
Owner inputs applied:
- `plans/current_task.md` В§8 (avatar is a separate **global** slot; no collective vote)
- `plans/owner_inputs/2026-12-04-shop-ui-ux-contract.md` В§9, В§11, В§22-В§23
- `plans/owner_inputs/2026-12-04-price-semantics-and-e2e.md` В§1-В§2
- native-panel review note: quote typed-target/MediaRef passthrough gap

Base: `47d399e2257c8e152bd80a901960d116de2223a0` (production 2.58.295)
Branch: `shop-exec-avatar`
Original product commit: `ef5f8f812e1ecd4486a3780849bb5205929521da` (tree `505cb33b1352d12a4d95deb566b2ce16df388391`)
Review-fix product commit: `4f692b10b20092ada94fb141baf70536336f2724` (tree `b41fb34556201c19545b56ce19cb71423d1e108d`)
Candidate under review: `4f692b10b` / tree `b41fb345`.
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\epic-living-personality-87cdd6f210cf-591eaaad`
Worktree state after commits: clean. No push, no deploy, no production write.

## 1. Delivered scope

The avatar product now has a real user path instead of a registered-but-unexecutable product:

- preview: source image (sent / reply / allowed context), duration, price, global-scope warning, confirm/cancel buttons;
- checkout: the existing `ShopPaymentService` Stars invoice, 0 Stars, or verified admin free run; existing Action Grants + managed action queue; no second payment/grant path;
- execution: one handler registered through `services.shop_execution.register_effect` for `ProductKey.AVATAR`, consumed by the existing `ShopOrderExecuteWorker`;
- Telegram: the handler uses `Bot.set_my_profile_photo` (`InputProfilePhotoStatic`), never group chat photo and never a userbot;
- durable idempotency: `effect_produced:<asset>` checkpoint, actual-profile reconciliation after an uncertain API result, replay never applies twice;
- rollback: confirmed failed apply deletes source/baseline and lets the worker fail/refund or cancel free orders; unknown outcome becomes `refund_attention` + `restore_attention` and is retried by the existing maintenance cycle;
- expiry restore: the existing shop maintenance loop (same `_shop_worker_loop`, 300 s) restores the captured baseline; no second scheduler;
- one global slot: partial unique index prevents a second open avatar session; stale previews/checkouts release the slot and delete bytes;
- cancel: buyer can cancel before payment; paid/executing orders go to `/paysupport` (voluntary-cancel policy).

## 2. Review-fix additions (r1 NEEDS_FIXES)

### F1 вЂ” restart recovery for `applying` / `restoring`
`AvatarLifecycle.sweep()` now also selects durable sessions in `applying` and
`restoring` (new `AvatarStore.list_in_progress()`), because the worker
checkpoint is already started/done in those states and no executor handler
will be called again.

- `applying` + profile still baseline (or no photo): mark `cancelled`, delete
  source/baseline bytes, release the global slot; the worker/sweep fails or
  refunds the order. No second apply.
- `applying` + known applied `file_unique_id` matches the current profile:
  mark `applied` with `applied_at`/`expires_at`; expiry restore proceeds.
- `applying` + profile changed but target id unknown: never apply or restore
  blindly; record `restore_attention` (slot released) for the admin lane.
- `applying` + known target id not visible: `restoring` в†’ `restored` or
  `restore_conflict` via `_restore`, without a second apply.
- `restoring`: retry the baseline restore idempotently; if the profile is
  already baseline в†’ `restored`; external change в†’ `restore_conflict`;
  failure в†’ `restore_attention`. Assets are deleted on success.
- `restore_attention` and `restore_conflict` no longer occupy the single-slot
  partial unique index; the slot is released. F4 (admin resolution of those
  states) is recorded as an admin-lane follow-up, not fixed here.
- New tests:
  - `test_restart_after_applying_without_profile_change_releases_slot`;
  - `test_restart_inside_restore_completes_baseline_restoration`;
  - `test_restart_after_unknown_apply_does_not_double_apply`.

### F3 вЂ” no generic avatar payment without image/baseline
`ShopPaymentService` now has an optional `checkout_preflight` hook and an
avatar payload guard:

- `start_purchase`, `create_invoice`, `authorize_free`, `start_free_user` and
  `admin_execute` run the hook before checkout/payment.
- For `ProductKey.AVATAR`, when no hook is installed, a target/quote must
  contain `file_id`/`media_ref`/`asset_id`; otherwise checkout is refused
  with `TARGET_UNAVAILABLE` **before** an invoice or grant.
- Bot wiring installs `AvatarPurchaseService.preflight_order`, which resolves
  the image, validates it, captures the baseline and binds the durable
  session before Stars/free authorization. A missing/invalid image or
  baseline aborts before payment.
- Tests:
  - `test_generic_avatar_without_image_is_refused_before_payment`;
  - `test_generic_avatar_invalid_image_is_refused_before_payment`;
  - existing `test_quote_target_file_id_survives_to_executor` and
    `test_quote_target_media_ref_survives_to_executor` now also prove the
    session/baseline exists before the invoice.
- `test_shop_web.py::test_attention_status_is_explicit` was moved to a
  non-avatar product because avatar checkout without an image is now
  correctly refused.

### F5 вЂ” `price_label(None)` now shows В«Р‘РµСЃРїР»Р°С‚РЅРѕВ» (not В«Р¦РµРЅР° РЅРµ Р·Р°РґР°РЅР°В»).

### F2 вЂ” rollback note corrected
- Standalone v56 rollback: `DROP` the two avatar tables + `PRAGMA user_version = 53`.
- Assembled v57 rollback: `DROP` the two avatar tables + `PRAGMA user_version = 56`.
- Assembly order remains v54 в†’ v55 в†’ v56 в†’ v57; the block stays marked for
  assembler renumbering.

### F6 вЂ” evidence correction
The only reproducible base-red in this environment is
`test_action_grants.py::test_migration_adds_grants_schema_at_next_free_version`
(base latest 53 vs expected 52; product latest 56). The three
action-runtime tests failed only when pytest was launched from the main-repo
cwd, so they read the wrong `web/app.js`; launched from each worktree cwd they
pass on both base and product. The corrected matrix is below.



### В§8.2 purchase path / global scope
- `scope_warning()` is shown in the preview and in the Stars invoice description: the avatar changes in **all chats**, not only the current group.
- The profile API is global by construction; no per-chat avatar is promised.
- Avatar has **no collective vote**. `ProductSpec.AVATAR.requires_vote == False`; the vote belongs to `ProductKey.PERSONALITY_VOTE`. Test `test_avatar_does_not_require_collective_vote` asserts the vote port is not consulted.

### UI/UX В§9 вЂ” image sources
- sent image: `message.photo` (largest size);
- reply image: `message.reply_to_message.photo`;
- allowed context image: `AvatarSource.from_asset(...)` / shared quote `MediaRef` / `asset_id`;
- generation: intentionally **not advertised** in this slice. В§8.2 allows it only as a separately priced working contour; no fake generation is promised.
- No file_id, URL, or message id is requested from the user. Internal `file_id`/`MediaRef` resolution is server-side only.
- The chosen image is sent back as a preview before payment (or a text fallback if Telegram cannot show it).

### UI/UX В§11 / В§22-В§23 вЂ” status and language
- User text is Russian; no order id, payload secret, reason code or ACL/slot/quote jargon in the avatar preview/callback.
- Status mapping: В«РћР¶РёРґР°СЋ РѕРїР»Р°С‚СѓВ», В«РћРїР»Р°С‡РµРЅРѕВ», В«Р’С‹РїРѕР»РЅСЏСЋВ», В«Р’С‹РїРѕР»РЅРµРЅРѕВ», В«РћС‚РјРµРЅРµРЅРѕВ», В«Р’РѕР·РІСЂР°С‰Р°СЋ Р·РІС‘Р·РґС‹В», В«РџСЂРѕРІРµСЂСЏСЋ СЃРѕСЃС‚РѕСЏРЅРёРµ РїР»Р°С‚РµР¶Р°В», В«Р—РІС‘Р·РґС‹ РІРѕР·РІСЂР°С‰РµРЅС‹В», В«РќРµ РїРѕР»СѓС‡РёР»РѕСЃСЊ. Р—РІС‘Р·РґС‹ РЅРµ СЃРїРёСЃР°РЅС‹В».
- Active session: В«Р”РµР№СЃС‚РІСѓРµС‚ РґРѕ вЂ¦ UTCВ».
- Free wording: В«Р‘РµСЃРїР»Р°С‚РЅРѕВ» and В«Р‘РµСЃРїР»Р°С‚РЅС‹Р№ Р·Р°РїСѓСЃРє Р°РґРјРёРЅРёСЃС‚СЂР°С‚РѕСЂР°В».
- Executor failures have a human notice (`avatar_user_error`) such as В«РќРµ СѓРґР°Р»РѕСЃСЊ РёР·РјРµРЅРёС‚СЊ Р°РІР°С‚Р°СЂ: РёР·РѕР±СЂР°Р¶РµРЅРёРµ РЅРµ РїРѕР»СѓС‡РµРЅРѕ. Р—РІС‘Р·РґС‹ РІРµСЂРЅСѓС‚СЃСЏ.В»
- Re-opening/re-clicking: `confirm` is idempotent and never sends a second invoice for an already-started order.

### Price semantics В§1-В§2
- Avatar price **NULL/unset** or explicit **0 Stars** = free: no invoice, no Stars charge, no payment-provider/secret requirement. Existing `authorize_free` + grant + execution still run.
- Avatar price **>0** = normal Stars. Saved non-zero prices are never rewritten.
- Availability is separate from price: a missing avatar price does not make the product unavailable.
- `services/shop_catalog.py` was **not edited**. Only the avatar purchase path creates a local zero-price `ShopCatalog` view when both raw avatar price keys are unset; this is deliberate because `ShopCatalog.effective` applies factory starter tiers (5/15 в…) to a completely unconfigured avatar.

## 3. Shared quote typed-target / MediaRef contract

The native panel/reply path may create the order through the generic shop checkout. The avatar executor therefore accepts the image from the frozen quote when no avatar session row exists.

Expected/preferred payload key:

```json
{
  "target": {
    "file_id": "<Telegram photo file_id>"
  }
}
```

or

```json
{
  "target": {
    "media_ref": {
      "kind": "media",
      "ref_id": "<asset_id>",
      "chat_scope": -1005778012842,
      "origin": "context",
      "revision": 1,
      "producer": "вЂ¦",
      "sha256": "вЂ¦"
    }
  }
}
```

Accepted fields inside the target:
- `file_id` вЂ” Telegram photo/document file id;
- `media_ref` вЂ” `services.action_runtime.MediaRef.as_dict()` (also an object with `as_dict()`);
- `asset_id` вЂ” an asset in the avatar store or `image_generation` artifact store;
- optional `origin` (`sent` | `reply` | `context` | `generated`) and `message_id` (integer, internal only).

Accepted quote locations, in priority order:
1. `quote.terms["target"]` (preferred);
2. `quote.terms["avatar"]`;
3. `quote.terms["payload"]`;
4. `quote.terms["params"]` (and `params["target"]` if wrapped).

Integration note for the commercial-path Builder:
- `normalize_target_params()` currently accepts only JSON primitives, so a nested `media_ref` dict is rejected before `build_quote`; the shared passthrough must preserve the typed target (including nested `media_ref`) for `ProductKey.AVATAR` rather than only primitive `params`.
- If the shared builder chooses a different key, keep the item under one of the four locations above; the executor resolves it without a user-pasted id.
- If the shared builder standardises the key, this executor can be narrowed to that single key later.

## 4. Architecture / files changed

Product commits:
- `ef5f8f812` (initial product, 8 files);
- `4f692b10b` (r1 fixes: 7 files, including `services/shop_service.py` and `tests/test_shop_web.py`).

Files:
- `services/shop_avatar.py` вЂ” durable avatar session/event store, per-order asset identity, Telegram `set_my_profile_photo` adapter, statuses/labels, migration DDL.
- `services/shop_avatar_effect.py` вЂ” preview/checkout service, `ProductKey.AVATAR` effect handler, quote-target bridge, restart recovery, expiry/attention sweep, human errors.
- `services/shop_service.py` вЂ” optional `checkout_preflight` hook + avatar payload guard before invoice/free authorization.
- `handlers/shop_avatar.py` вЂ” preview photo + inline confirm/cancel callback.
- `handlers/shop.py` вЂ” `/shop buy avatar`, `/shop_admin avatar`, `/shop_free avatar` route into the avatar service; photo captions supported.
- `bot.py` вЂ” marked `SHOP-AVATAR-SLICE` registration: one `register_effect(ProductKey.AVATAR, ...)`, one store, one lifecycle, router; lifecycle sweep is called by the existing `_shop_worker_loop`; checkout preflight installed on the shop service; store closed in `_stop_shop_worker`. Avatar wiring failure leaves the rest of the shop usable and avatar `executor_unavailable`.
- `services/database.py` вЂ” marked additive migration step v56: `shop_avatar_sessions` + `shop_avatar_events` + indexes. Existing migration steps untouched.
- `tests/test_shop_avatar_effect.py` вЂ” 42 tests.
- `tests/test_shop_durable.py` вЂ” removed brittle `user_version == 53` pins in three shop tests (now `>= SHOP_SCHEMA_VERSION`/`>= 53`), preserving table/index/data checks.
- `tests/test_shop_web.py` вЂ” attention-status test uses a non-avatar product because avatar checkout now correctly refuses payment without an image.

Migration / assembly:
- `_SCHEMA_VERSION_SHOP_AVATAR = 56`, step name `shop_avatar_v56`.
- Assembly order: v54 в†’ v55 в†’ v56 в†’ v57. The release assembler **must renumber this step**; the DDL is additive and does not read their tables.
- `SQLiteAvatarStore.ensure_schema()` is a defensive idempotent DDL path (also adds `slot_key` to an older avatar table and replaces the pre-fix slot index if present). The canonical path remains the v56 migration.
- Standalone v56 rollback: `DROP TABLE shop_avatar_events; DROP TABLE shop_avatar_sessions; PRAGMA user_version = 53;`
- Assembled v57 rollback: same DROP + `PRAGMA user_version = 56;`
- Old code does not read the tables.

Single-slot enforcement:
- `slot_key='global'` + partial unique index over open states (`previewed`, `checkout`, `authorized`, `applying`, `applied`, `restoring`).
- A second preview is rejected with the human text В«РЎРЅР°С‡Р°Р»Р° Р·Р°РІРµСЂС€РёС‚СЃСЏ С‚РµРєСѓС‰РµРµ РёР·РјРµРЅРµРЅРёРµ Р°РІР°С‚Р°СЂР°.В»
- `restore_attention`/`restore_conflict` release the slot; F4 (admin resolution) is recorded as follow-up, not blocking.
- `applying`/`restoring` are recovered by the maintenance cycle; the slot cannot stay held forever.

## 5. Tests and results

Commands launched from each worktree cwd, Python 3.12, pytest 9.1.1.

Base (`47d399e22`, 13-file shop/action suite, no avatar tests):
- **404 passed, 1 failed** вЂ” only `test_action_grants.py::test_migration_adds_grants_schema_at_next_free_version` (base latest 53 vs expected 52).

Product (`4f692b10b`, same 13-file suite, no avatar/union):
- **404 passed, 1 failed** вЂ” the same single grants-version pin; no new failure.

Avatar suite (`tests/test_shop_avatar_effect.py`):
- **42 passed**.

Combined avatar + 14 existing shop/action suites (including union):
- **450 passed, 1 failed** вЂ” only the same grants-version pin.

Correction (F6): the three action-runtime tests previously listed as base-reds
are not reproducible when pytest is launched from the worktree cwd; they read
`web/app.js` relative to cwd. They pass on both base and product from the
correct directory. The earlier four-failure matrix was an artifact of launching
from the main-repo cwd.

Checks:
- `compileall` changed Python files: exit 0.
- `git diff --check`: clean.
- import/route check: `handlers.shop`, `handlers.shop_avatar`, `services.shop_avatar_effect`, `services.shop_service`, `services.database` import; migration steps include 53 and 56.

Avatar tests cover:
- migration creates avatar tables, is idempotent, and is additive on a simulated v53 DB copy with an existing shop row;
- image validation, per-order asset isolation, sent/reply source extraction;
- preview caption: global scope warning, duration, price, no order id/payload wording;
- context image represented as a `MediaRef`;
- paid Stars: invoice amount from quote, execution applies globally, order delivered, session applied, audit events, ledger credit;
- admin free run: no invoice, `ADMIN_BYPASS`, no payment, no revenue ledger credit;
- explicit 0 Stars: no invoice, `ZERO_PRICE`;
- missing price: free, no invoice, execution applies, expiry restores;
- free avatar with no payload secret (`secret=b""`): still authorizes/executes;
- avatar does not require a collective vote;
- double confirm: one invoice only;
- one global slot: second preview rejected and its draft cancelled;
- unauthorized user, missing membership, unavailable executor, admin required, paid product in free mode;
- failed profile update: order failed/refund pending, profile unchanged, session failed, assets deleted;
- unknown profile outcome: `refund_attention` + session `restore_attention`, no auto-refund, then sweep restores baseline;
- restart reconciliation: applies once, no second `set_my_profile_photo`;
- crash-after-`applying` with no profile change: slot released, assets deleted, no apply;
- crash-inside-`restoring`: baseline restored idempotently, slot released;
- crash after an unconfirmed apply: restores baseline without a second apply;
- second worker tick after delivery: no re-apply;
- expiry restore: baseline restored, source/baseline bytes deleted, audit event;
- external profile change: `restore_conflict`, no overwrite;
- restore failure: `restore_attention`, baseline retained;
- newer active avatar supersedes an older session in the reference store;
- stale preview cleanup;
- status texts, duration/scope labels, Telegram adapter (`set_my_profile_photo`, largest photo, PNG/JPEG);
- shared quote `target.file_id` survives quote в†’ order в†’ executor (and session/baseline exists before invoice);
- shared quote `target.media_ref` survives quote в†’ order в†’ executor;
- generic avatar checkout without image/invalid image is refused before invoice/payment;
- missing/invalid quote image rejected with a human message, no technical reason code;
- `/shop buy avatar` without image asks for an image instead of creating an order;
- `price_label(None)` returns В«Р‘РµСЃРїР»Р°С‚РЅРѕВ».

## 6. Not live-tested / honest limitations

- No real Telegram `setMyProfilePhoto` / `getUserProfilePhotos` call: executor/profile tests use a fake `AvatarProfilePort`; the adapter is unit-tested with a fake bot. Real profile mutation was not performed (test bot/profile not used).
- No real Stars payment or refund: `successful_payment`, ledger and refund state are simulated with the existing test harness; no real charge.
- No web/Mini App UI check: this slice is the native Telegram command/preview/callback + core executor. The native panel and Mini App remain other lanes.
- The v56 migration was proven on a fresh DB and a simulated v53 copy, not on a production DB copy (production not touched).
- The generic `ShopCatalog.effective`/`start_purchase` path still prices a completely unconfigured avatar with factory starter tiers for other consumers. The avatar service overrides this to free; the shared catalog/panel must use `AvatarPurchaseService` or adopt the same price-unset policy.
- `normalize_target_params` rejects nested `media_ref`; the shared quote passthrough must preserve the typed target for avatar. The executor accepts the four keys documented in В§3.
- F4 (admin resolution UI/API for `restore_conflict`/`restore_attention`) is deliberately not fixed here; these states release the slot and are recorded for the admin lane.
- Restart recovery for `applying`/`restoring` was tested with fakes and real SQLite stores, not by killing a live production process.

## 7. Cleanup

- Product commits: `ef5f8f812` (initial) + `4f692b10b` (r1 fixes); evidence in the separate docs commit.
- Reviewer `NEEDS_FIXES` file `plans/reports/shop-exec-avatar-review-r1.md` is preserved in the docs commit.
- Worktree clean after commits; no temporary production artifacts, no DB copies, no secrets in logs/evidence.
- No push, no deploy.

