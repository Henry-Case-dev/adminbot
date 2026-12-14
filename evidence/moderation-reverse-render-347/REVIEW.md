# Independent review — MODERATION-REVERSE-RENDER-EXEC-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8ab366d0ffe24ZpWQv0rQ4xCX` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-reverse-render` at evidence HEAD
> `e5477911089e4530383069091fb606c6a0427b36`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate to record:** `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`
(tree `3c1c32238f2a9aa9236cb82422c66f37996cbc26`, `APP_VERSION=2.58.347`,
`SHOP_SCHEMA_VERSION=55`). Do not bind approval to evidence-only HEAD
`e5477911089e4530383069091fb606c6a0427b36`; product files unchanged vs
`aa245e0ca`.

**Evidence:** `evidence/moderation-reverse-render-347/` — 10 scenarios,
198/198 checks PASS, raw reports/runlogs, 46 real model calls, 16 PNGs
(`overflow_x=false`), internal hashes consistent across `identity.json`,
`checks.json`, `screenshots/index.json`, `SHA256SUMS`; secret scan PASS,
synthetic participants only; no product/queue/deploy changes evidenced.

## Verified independently

- **Former F1 defect closed at authoritative boundary:**
  `services/shop_moderation_intake.py:3966-3978` refuses
  `is_reverse_action(current_cap, new_cap)` before any write, returning
  `reason="reverse_action"`; `handlers/shop_panel.py:3991-3998` answers
  pre-L1 reply with exact text and does not call `_apply_intake_edit`;
  callback path `handlers/shop_panel.py:3900-3906,3917-3922` gives same exact
  alert. Regression tests
  `test_reply_to_live_card_in_action_editor_cannot_flip_the_order` and sibling
  edit test exist at candidate
  (`tests/test_moderation_reverse_independent_01.py:619-704`).
- Raw `action_editor_reply_refusal` (45/45): genuinely restricted target via
  real order/vote/effect; exact refusal; durable row byte-equal
  (capability/fingerprint/revision/updated_at/intent/pending/preview);
  `sql_trace_count=0`, write/checkout SQL `[]`; card/panel unchanged; orders
  1→1, 0 invoice/precheckout; callback same alert/no change; sibling `mute`
  edit stays same session, revision increases, fingerprint changes, card
  updates.
- `dispatcher_reply_to_card_safe` (12/12): full virtual Dispatcher path
  yields separate `media_allow` session, old durable row unchanged, old window
  deleted, no extra order/invoice/precheckout.
- Action editor excludes `unmute`/`media_allow`/`media_unrestrict`, preserves
  sibling values/keys (`render_action_editor`); stale callbacks exact alert/no
  mutation (`stale_callback`); alias `media_unrestrict` canonicalization/
  reverse facts verified in source `services/shop_moderation_intent.py:410-463`
  and checks; natural reverse from open editor creates independent
  `media_allow`/`unmute` order, retires old window, executes 3/0 applied
  effect (`natural_target_editor`, `natural_action_editor`);
  target/duration/sibling/wrong-target/foreign/stale-after-new/restart controls
  substantiated by raw reports and timelines.

## Blocking findings

None.

## Non-blocking findings / honest gaps

- **Evidence-renderer presentation (not product UI):** `render_evidence.py`
  renders reconstructed control prose and a synthetic "итог исполнения"
  order-summary bubble styled as chat messages, with technical IDs/callback
  data in evidence chrome (screenshots 02/05/06). Clearly marked as local
  reconstruction, not official Telegram; product cards/buttons/alert
  themselves contain no internal IDs/tokens. Recommend event/annotation rows
  instead of bot/user bubbles in future evidence pass.
- **Disclosed gaps confirmed:** `show_alert` flag not captured by simulator,
  but source `_answer(..., alert=True)` at
  `handlers/shop_panel.py:3905,3920,6867` sets it; `awaiting_edit_action` and
  duration-edit stages explicitly prepared after rendering real editors, and
  pre-L1 handler invoked directly with real Telegram-shaped reply (separate
  full Dispatcher scenario safe); official client not rendered.
- **State nuance:** clicking action editor leaves panel stage
  `intake_fields`; `awaiting_edit_action` is produced by
  `_apply_intake_edit` clarification. This explains explicit stage preparation
  and does not bypass fixed intake boundary.
- Identity/production read-only status are executor-recorded (clean
  clone/hash evidence), not independently recomputed in read-only lane.
- Pre-existing cosmetic copy notes (`Удалить одно сообщение` / `Удалять новые
  сообщения`; saved-notice em dash) unchanged, non-blocking.

## Visual review record

- **candidate:** `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`
- **verdict:** `passed`
- **review_ref:** `evidence/moderation-reverse-render-347/REVIEW.md`
- **scopes:** `["Telegram-модерация: клавиатура и alert выбора действия при обратном действии"]`

## Russian outcome

На точном продукте `aa245e0ca` (2.58.347) бывший дефект
`awaiting_edit_action` reply закрыт на авторитетной границе intake: обратная
просьба отклоняется до записи точным текстом, durable-строка и карточка не
меняются, SQL-записей нет; callback согласован, соседнее forward-редактирование
работает. Все 10 сценариев и 198 проверок подтверждены сырыми отчётами и
таймлайнами, включая 46 реальных вызовов модели и виртуальные
Telegram/Stars. Визуально карточки, клавиатуры и alert читаемы на 360×800 и
1024×900 без горизонтального переполнения; product UI чист. Блокирующих
дефектов или обязательных пробелов доказательства не осталось;
перечисленные ограничения честно раскрыты и не блокируют контролируемую
доставку.
