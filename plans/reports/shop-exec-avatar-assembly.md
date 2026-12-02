# SHOP-EXEC-AVATAR — assembly evidence

Date: 2026-12-04 (UTC+12)
Epic: EPIC-LIVING-PERSONALITY v0.6 §8.2-8.3
Owner inputs applied:
- `plans/current_task.md` §8 (avatar is a separate **global** slot; no collective vote)
- `plans/owner_inputs/2026-12-04-shop-ui-ux-contract.md` §9, §11, §22-§23
- `plans/owner_inputs/2026-12-04-price-semantics-and-e2e.md` §1-§2
- native-panel review note: quote typed-target/MediaRef passthrough gap

Base: `47d399e2257c8e152bd80a901960d116de2223a0` (production 2.58.295)
Branch: `shop-exec-avatar`
Product commit: `ef5f8f812e1ecd4486a3780849bb5205929521da`
Product tree: `505cb33b1352d12a4d95deb566b2ce16df388391`
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\epic-living-personality-87cdd6f210cf-591eaaad`
Worktree state after the product commit: clean. No push, no deploy, no production write.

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

## 2. Contracts applied

### §8.2 purchase path / global scope
- `scope_warning()` is shown in the preview and in the Stars invoice description: the avatar changes in **all chats**, not only the current group.
- The profile API is global by construction; no per-chat avatar is promised.
- Avatar has **no collective vote**. `ProductSpec.AVATAR.requires_vote == False`; the vote belongs to `ProductKey.PERSONALITY_VOTE`. Test `test_avatar_does_not_require_collective_vote` asserts the vote port is not consulted.

### UI/UX §9 — image sources
- sent image: `message.photo` (largest size);
- reply image: `message.reply_to_message.photo`;
- allowed context image: `AvatarSource.from_asset(...)` / shared quote `MediaRef` / `asset_id`;
- generation: intentionally **not advertised** in this slice. §8.2 allows it only as a separately priced working contour; no fake generation is promised.
- No file_id, URL, or message id is requested from the user. Internal `file_id`/`MediaRef` resolution is server-side only.
- The chosen image is sent back as a preview before payment (or a text fallback if Telegram cannot show it).

### UI/UX §11 / §22-§23 — status and language
- User text is Russian; no order id, payload secret, reason code or ACL/slot/quote jargon in the avatar preview/callback.
- Status mapping: «Ожидаю оплату», «Оплачено», «Выполняю», «Выполнено», «Отменено», «Возвращаю звёзды», «Проверяю состояние платежа», «Звёзды возвращены», «Не получилось. Звёзды не списаны».
- Active session: «Действует до … UTC».
- Free wording: «Бесплатно» and «Бесплатный запуск администратора».
- Executor failures have a human notice (`avatar_user_error`) such as «Не удалось изменить аватар: изображение не получено. Звёзды вернутся.»
- Re-opening/re-clicking: `confirm` is idempotent and never sends a second invoice for an already-started order.

### Price semantics §1-§2
- Avatar price **NULL/unset** or explicit **0 Stars** = free: no invoice, no Stars charge, no payment-provider/secret requirement. Existing `authorize_free` + grant + execution still run.
- Avatar price **>0** = normal Stars. Saved non-zero prices are never rewritten.
- Availability is separate from price: a missing avatar price does not make the product unavailable.
- `services/shop_catalog.py` was **not edited**. Only the avatar purchase path creates a local zero-price `ShopCatalog` view when both raw avatar price keys are unset; this is deliberate because `ShopCatalog.effective` applies factory starter tiers (5/15 ★) to a completely unconfigured avatar.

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
      "producer": "…",
      "sha256": "…"
    }
  }
}
```

Accepted fields inside the target:
- `file_id` — Telegram photo/document file id;
- `media_ref` — `services.action_runtime.MediaRef.as_dict()` (also an object with `as_dict()`);
- `asset_id` — an asset in the avatar store or `image_generation` artifact store;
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

Product commit `ef5f8f812` (8 files):

- `services/shop_avatar.py` — durable avatar session/event store, per-order asset identity, Telegram `set_my_profile_photo` adapter, statuses/labels, migration DDL.
- `services/shop_avatar_effect.py` — preview/checkout service, `ProductKey.AVATAR` effect handler, quote-target bridge, expiry/attention sweep, human errors.
- `handlers/shop_avatar.py` — preview photo + inline confirm/cancel callback.
- `handlers/shop.py` — `/shop buy avatar`, `/shop_admin avatar`, `/shop_free avatar` route into the avatar service; photo captions supported.
- `bot.py` — marked `SHOP-AVATAR-SLICE` registration: one `register_effect(ProductKey.AVATAR, ...)`, one store, one lifecycle, router; lifecycle sweep is called by the existing `_shop_worker_loop`; store closed in `_stop_shop_worker`. Avatar wiring failure leaves the rest of the shop usable and avatar `executor_unavailable`.
- `services/database.py` — marked additive migration step v56: `shop_avatar_sessions` + `shop_avatar_events` + indexes. Existing migration steps untouched.
- `tests/test_shop_avatar_effect.py` — 39 tests.
- `tests/test_shop_durable.py` — removed brittle `user_version == 53` pins in three shop tests (now `>= SHOP_SCHEMA_VERSION`/`>= 53`), preserving table/index/data checks. This is required by the additive v56 step and by the owner’s anti-brittle-pin rule.

Migration / assembly:
- `_SCHEMA_VERSION_SHOP_AVATAR = 56`, step name `shop_avatar_v56`.
- The release assembler **must renumber this step** to run after the directives candidate v54 and any v55 candidate; the DDL is additive and does not read their tables.
- `SQLiteAvatarStore.ensure_schema()` is a defensive idempotent DDL path (also adds `slot_key` to an older avatar table if present). The canonical path remains the v56 migration.
- Rollback: `DROP TABLE shop_avatar_events; DROP TABLE shop_avatar_sessions; PRAGMA user_version = 55;` old code does not read the tables.

Single-slot enforcement:
- `slot_key='global'` + partial unique index over open states (`previewed`, `checkout`, `authorized`, `applying`, `applied`, `restoring`, `restore_attention`, `restore_conflict`).
- A second preview is rejected with the human text «Сначала завершится текущее изменение аватара.»
- `restore_attention`/`restore_conflict` deliberately keep the slot until reconciled, so a new purchase cannot capture a temporary photo as its baseline.

## 5. Tests and results

Commands from the worktree, Python 3.12, pytest 9.1.1.

Base (`47d399e22`, same 13-file suite, no avatar tests):
- **401 passed, 4 failed**.

Product (`ef5f8f812`, same 13-file suite, no avatar tests):
- **401 passed, 4 failed** — the same four pre-existing base-reds, no new failure:
  - `test_action_grants.py::test_migration_adds_grants_schema_at_next_free_version` (expects latest == 52; base already at 53, now 56)
  - `test_action_runtime_authorization.py::test_module_has_no_shell_sql_http_imports`
  - `test_action_runtime_e2e.py::test_inspector_renders_models_providers_and_placeholder`
  - `test_action_runtime_e2e.py::test_inspector_delivery_only_shows_delivery_row`

Avatar suite (`tests/test_shop_avatar_effect.py`):
- **39 passed**.

Combined avatar + 14 existing shop/action suites:
- **444 passed, 4 failed** — only the same four pre-existing base-reds.

Checks:
- `compileall` changed Python files: exit 0.
- `git diff --check`: clean.
- import/route check: `handlers.shop`, `handlers.shop_avatar`, `services.shop_avatar_effect`, `services.database` import; migration steps include 53 and 56.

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
- second worker tick after delivery: no re-apply;
- expiry restore: baseline restored, source/baseline bytes deleted, audit event;
- external profile change: `restore_conflict`, no overwrite;
- restore failure: `restore_attention`, baseline retained;
- newer active avatar supersedes an older session in the reference store;
- stale preview cleanup;
- status texts, duration/scope labels, Telegram adapter (`set_my_profile_photo`, largest photo, PNG/JPEG);
- shared quote `target.file_id` survives quote → order → executor;
- shared quote `target.media_ref` survives quote → order → executor;
- missing/invalid quote image rejected with human notice, no technical reason code;
- `/shop buy avatar` without image asks for an image instead of creating an order.

## 6. Not live-tested / honest limitations

- No real Telegram `setMyProfilePhoto` / `getUserProfilePhotos` call: executor/profile tests use a fake `AvatarProfilePort`; the adapter is unit-tested with a fake bot. Real profile mutation was not performed (test bot/profile not used).
- No real Stars payment or refund: `successful_payment`, ledger and refund state are simulated with the existing test harness; no real charge.
- No web/Mini App UI check: this slice is the native Telegram command/preview/callback + core executor. The native panel and Mini App remain other lanes.
- The v56 migration was proven on a fresh DB and a simulated v53 copy, not on a production DB copy (production not touched).
- The generic `ShopCatalog.effective`/`start_purchase` path still prices a completely unconfigured avatar with factory starter tiers for other consumers. The avatar service overrides this to free; the shared catalog/panel must use `AvatarPurchaseService` or adopt the same price-unset policy.
- `normalize_target_params` rejects nested `media_ref`; the shared quote passthrough must preserve the typed target for avatar. The executor accepts the four keys documented in §3.

## 7. Cleanup

- Product commit only; evidence is the separate docs commit that adds this file.
- Worktree clean after the product commit; no temporary production artifacts, no DB copies, no secrets in logs/evidence.
- No push, no deploy.
