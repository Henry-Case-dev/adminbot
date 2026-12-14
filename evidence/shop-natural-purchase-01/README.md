# SHOP-NATURAL-PURCHASE-01 — group checkout continuation fix

Basis: `574df719dcb18626f828e258c708552105e5e026`
(`integration/2.58.349-moderation-fixes`, deployed 2.58.348 + approved
moderation/retention line).
Candidate product commit: `b1fc8d6971a0d41e58214611109a1facfe32abd3`
(branch `fix/shop-group-pending-continuation-2026-12-15`).
No production change, no deploy, no version/manifest bump.

## Confirmed production cause (read-only inspection)

Sanitized facts from production logs/DB for the owner account (numeric user id
redacted) in the production group chat (numeric chat id redacted)
(2026-12-14 20:55–20:58 UTC):

- Draft `c4c121a1` opened at 20:55:43 UTC (`personality`,
  `awaiting_description`, `content_required=true`, `thread_id=None`).
- Plain description message `1282057` (20:55:55 UTC, no reply/mention) reached
  Direct as `trigger_type=pending_input`; L1 produced `action=reply`,
  `response_act=banter`, Writer sent a mocking reply `1282060`; draft stayed
  `awaiting_description`.
- Reply to the bot prompt `1282062` (`reply_to_id=1282055`) arrived with
  Telegram non-forum reply-chain `message_thread_id=1282054`, while the draft
  was in the `None` (non-forum/General) scope. The raw thread id was treated as
  a forum topic, so pre-L1 reply continuation, open-checkout context and
  pending-input scope all rejected the valid draft. It then reached Direct as
  `trigger_type=reply_to_bot` and got another Writer reply (`1282064`).
- Retry plain input `1282070` for draft `dc1cbf18` again reached
  `trigger_type=pending_input` and L1 tease/Writer; new draft also ended with
  `_window_lost=true` and `session_message_id` cleared.

## Fix (root causes, candidate `b1fc8d697`)

1. **Non-forum reply-chain vs forum topic scope** —
   `handlers/shop_panel.py::thread_scope_of` (and `_thread_id_of` alias):
   only a real forum topic (`is_topic_message=True` or `chat.is_forum=True`)
   yields a topic scope; non-forum Telegram `message_thread_id` reply roots are
   `None`. `DirectChatService` uses the same normalized scope for
   `pending_input_context` and `open_checkout_summary`. Forum-topic isolation
   remains exact.
   Also fixed real aiogram `Message.answer` passing duplicate
   `message_thread_id` on forum sources (`_send_message_view`).
2. **Misleading/missing L1 open-checkout data** —
   `handlers/shop_panel.py::open_checkout_summary` /
   `pending_input_context` now expose the canonical product question
   (`PROMPT_UI`, shared `IMAGE_PROMPT_UI`), do not show `Срок: 0 с`, and state
   the active-checkout continuation contract (`managed_service`,
   matching `service_id`, `service_params.relation=continue|edit`, no ordinary
   Writer reply for an answer). Task-specific context stays. Panel drafts are
   summarized even when the optional durable intake is absent.
3. **State-bound L1 relation routing** —
   `services/direct_chat_service.py` extends the existing single L1 plan
   `relation=continue|edit` coercion to every open checkout product (not only
   `task`), preventing an ordinary/deferred plan from starting a second
   category/Writer reply when the model chose continuation.
4. **Exact-once pre-L1 and media/reply ordering** —
   pending-session continuation now runs under the existing per-chat slot
   after the update-identity marker, so a duplicate/racing Telegram delivery of
   a reply/image cannot consume twice or leak to Writer; image continuations
   (avatar) also reach the pending hook without a caption.
5. **Window-lost continuation** —
   covered by regression tests: 2-minute visual window sweep keeps the durable
   draft and a later plain description creates a fresh confirmation card and
   continues to `awaiting_content_confirm`.

Changed files:
`handlers/shop_panel.py`, `services/direct_chat_service.py`,
`services/shop_panel.py`; tests updated for real forum-topic fields;
new `tests/test_shop_natural_personality_group_2026_12_15.py`;
runnable simulator `scripts/run_shop_personality_group_semantic.py`.

## Deterministic regression (RED / GREEN)

Command (Python 3.12 environment required by the repo):

```bash
/scratch/oc-abvenv312/bin/pytest -q tests/test_shop_natural_personality_group_2026_12_15.py
```

- Base `574df719` (same new test file; base run copies it to a temporary
  pytest path because the base tree predates the new test, as shown in the log;
  `evidence/shop-natural-purchase-01/checks/base-red.txt`):
  **7 failed, 7 passed** (14 collected). Failures: canonical L1 context for
  plain group description; reply-to-prompt with non-forum thread root; forum
  topic aiogram send; personality-vote context; task/moderation canonical
  context; avatar photo with reply-chain root (plus the real aiogram
  duplicate-thread error on forum topic).
- Candidate `b1fc8d697` (`evidence/shop-natural-purchase-01/checks/candidate-green.txt`):
  **14 passed**.
- Covers exact production group sequence with real Dispatcher/Update/Message,
  plain description -> same draft -> content confirm «Меняем личность на эту?
  ... Всё верно?» / Да / Отмена, no Writer; reply variant with
  `message_thread_id=root` continuing pre-L1; duplicate exact/concurrent
  delivery processed once; unrelated buyer text answered by Writer and draft
  kept; other participant not captured; forum topic isolation preserved;
  personality_vote, task, moderation, avatar, image_generation; two concurrent
  buyers; visual-window expiry and window-lost continuation. No phrase tables
  or character dictionaries were added.

## Broad existing suites

- `test_shop*.py` + `test_moderation*.py`:
  `evidence/shop-natural-purchase-01/checks/shop-moderation-broad.txt` —
  **2578 passed, 5 failed**. All 5 failures reproduce identically on base
  (`evidence/shop-natural-purchase-01/checks/base-identical-failures.txt`):
  `test_executor_never_sends_a_telegram_term_above_the_window`,
  `test_bot_mention_with_reply_target_uses_named_participant`,
  `test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`,
  `test_param_drift_with_same_panel_falls_to_direct`,
  `test_no_progress_restores_durable_params_for_next_preview`.
- `test_direct_chat*.py` + prompt/fingerprint suites + `test_shop_release_258298.py`:
  `.../checks/direct-prompts-broad.txt` — **446 passed, 2 failed**; both prompt
  factory-pin mismatches are base-identical
  (`.../checks/base-identical-failures.txt`).

No tests were weakened or removed.

## Real-model populated-group simulator

Exact candidate archive `b1fc8d697` run on the production host with its
effective product model configuration loaded read-only inside the process
(no production runtime/DB writes; isolated temp SQLite; Telegram/Stars
boundary simulated):

```bash
ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
PYTHONPATH=/tmp/shop-personality-candidate-b1fc8d697-full \
/var/www/admin_bot/venv/bin/python scripts/run_shop_personality_group_semantic.py \
  --evidence-dir /tmp/shop-personality-candidate-b1fc8d697-full/evidence \
  --commit b1fc8d6971a0d41e58214611109a1facfe32abd3 --duration 3600
```

Result: **PASS, 27/27 checks**
(`evidence/shop-natural-purchase-01/real-model/real-model-personality-group.json`).
Model identity recorded: host `nano-gpt.com`, model
`deepseek/deepseek-v4.1-flash-1017-uncensored`. Candidate metadata in the JSON
is bound to product commit `b1fc8d6971a0d41e58214611109a1facfe32abd3`
(tree `4f2353529b257e11aa623c5713ce1f27cdbcbed1`); synthetic simulator event `user_id` for the owner
participant is redacted to `owner-redacted` in the evidence JSON (no check
results changed).

Actual path exercised: real Dispatcher/handlers -> `/shop@adminbot` -> personality
-> real L1 (real configured model) semantic continuation of plain description
-> content confirmation `Да` -> real tariff choice -> preview -> confirm
(owner-free simulated access boundary, no real Stars) -> real durable
grant/directive runtime + `PersonalityEffect` worker -> delivered order ->
overlay effective in `resolve_core_ref` -> real Writer turn with purchased
text in system payload exactly once and delivered reply -> controlled-clock
expiry + maintenance + base-core restore -> second natural purchase -> cancel
-> base-core restore. Outbid/supersede is covered by the deterministic
`tests/test_shop_auction.py` in the broad suite.

Honest failed attempts before the final pass: env-only profile gave stale
model auth 401; loading the effective product config read-only exposed that
the first context wording was still insufficient for the real L1 (it chose
`request_kind=ordinary` + Writer banter). The open-checkout guidance was
strengthened to state the active question/continuation contract; the exact
candidate commit then passed.

## Rendered local UI evidence (non-official)

`evidence/shop-natural-purchase-01/render_telegram_cards.py` captured actual
candidate-rendered texts/keyboard labels and rendered a local Telegram-style
transcript (explicitly marked «не официальный клиент Telegram,
детерминированная фикстура») at **360×1024** and **1024×768**:
`prompt-waiting`, `content-confirm`, `unrelated-reply`.
`rendered-checks.json`: **all checks true** at both widths — no horizontal
overflow, bubbles/buttons within viewport, exact button labels, readable font,
no internal `sp:`/token text, exact captured messages. No app.js/build copies
are stored; only small self-contained HTML/screenshots and captured JSON.
Visual scope is product-rendered Telegram copy/keyboards; no user-facing copy
was changed except adding the shared `IMAGE_PROMPT_UI` constant used by the
existing image prompt.

## Gaps / next steps

- Live Telegram account/group check in «Тестовая» is **not performed by this
  Builder context**; no authorized Telegram Web profile/browser is available
  here. It remains required after simulator for an authorized executor using
  the existing `adminbot-telegram-e2e` test account/group, including natural
  plain description + reply variant and content confirmation in the real group.
- Independent review/acceptance and delivery are not self-approved; no deploy
  or version bump was performed.
- Real-model scenario did not exercise a real Stars payment or the outbid
  auction flow end-to-end (owner-free path exercised; Stars boundary simulated;
  outbid covered deterministically).

## Retained evidence paths

- `README.md` (this record), `SHA256SUMS`
- Owner directive:
  `plans/owner_inputs/2026-12-15-personality-group-checkout-conflict.md`
- `checks/base-red.txt`, `checks/candidate-green.txt`
- `checks/shop-moderation-broad.txt`, `checks/direct-prompts-broad.txt`,
  `checks/base-identical-failures.txt`
- `real-model/real-model-personality-group.json`
- `render_telegram_cards.py`, `captured-states.json`, `rendered-checks.json`,
  `prompt-waiting.html`, `content-confirm.html`, `unrelated-reply.html`,
  `*-360.png`, `*-1024.png`

Temporary work directories on the simulator host and local scratch copies were
created only for the run and removed after copying compact reports.
