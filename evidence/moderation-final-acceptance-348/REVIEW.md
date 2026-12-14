# Independent review — final moderation full path and paid P3 media_allow

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89d37183ffe1XjNuGCDtCiyWn` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected the read-only
> worktree at evidence HEAD `9dfd2ac1514c437be6f12733898e4057e4ecbc22`.

## Verdict

- **Candidate:** `1fa059a40d4d141e78821edc6cba1ba034c58bac`
  (product `0e2edcdda0adadb97ca119e54da4aecea3046df9`, tree
  `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77`, version `2.58.348`, shop
  schema `55`).
- **Evidence HEAD:** `9dfd2ac1514c437be6f12733898e4057e4ecbc22`;
  `SHA256SUMS` present with 108 entries; listed files and package structure
  present (hashes not recomputed in reviewer session).
- **MODERATION-FINAL-ACCEPT-01 (`moderation_full_path`): APPROVED /
  READY_TO_SHIP — DONE on deployed `1fa059a40`.**
- **MODERATION-MEDIA-RELEASE-01 (`moderation_media_release`): APPROVED /
  READY_TO_SHIP — DONE on deployed `1fa059a40`.**
- **Blocking findings:** none.

## Independently verified base

- **A — `moderation_full_path`: 122/122 PASS.** Raw report, runlog and
  timeline show ordinary non-owner buyer `7001`, natural input
  «Бот, замуть Диего на час» without reply/@mention, real L1/Writer, preview
  `mute`/`6003`/3600/75 XTR with current `sp:ic`, foreign button →
  `Это оформление другого участника.`, virtual `PreCheckoutQuery` +
  `successful_payment` 75 XTR, vote 3/0, actual restriction `restricted`
  until `+3600` with all 10 send rights `false`, exactly one
  `RestrictChatMember`, order `delivered/stars_paid`, ledger `1×75
  payment_credit`, refunds `[]`, one result notification, truthful state
  replies, restart without duplicates/new effects/charges, stale fingerprint
  alert `Условия предложения изменились... звёзды не списаны.`,
  foreign/cancel/no-target/ambiguous/left negatives with no orders/invoices.
- **B — paid P3 `media_allow`: 119/119 PASS.** P2 `media_restrict` and P3
  `media_allow` by ordinary non-owner buyer via real Dispatcher/L1/Writer/
  intake/panel/payment/vote/effect/ledger; P3 preview 75 XTR, vote 3/0,
  target `member`, all 10 send/media rights `true`, order
  `delivered/stars_paid`, ledger `1×75`, P2 order/ledger untouched, refunds
  `[]`, restart without duplicates, truthful reply after restart, repeat P3
  rejected with durable text `Участник сейчас не ограничен; снимать нечего.`
  without order/invoice.
- **LLM:** real product model `nano-gpt.com /
  deepseek/deepseek-v4.1-flash-1017-uncensored`, 17 calls in A and 10 in B,
  0 errors; raw calls and model identity saved.
- **Supplements:** contract filter probe `31/31`; paid frozen-marker run
  `38/38` (explicitly not claimed as semantic PASS);
  `pytest tests/test_moderation_media_allow_filter_01.py` — `33 passed`;
  three focused files — `83 passed`; adjacent suite — `140 passed, 3 failed`,
  same three node ids fail on base `aa245e0ca` (base-identical, not 1fa
  regression); local Playwright render 7 cards × 360/1024 — `35/35`, no
  overflow/internal tokens, explicit disclaimer «не официальный клиент
  Telegram».
- **Simulation/isolation:** real product modules and existing virtual populated
  Telegram stand verified; external boundary (Telegram/Stars/poll/rights)
  independent, successful operations change its state, checks read actual
  target/rights/ledger/refund state. Production read-only: HEAD `1fa059a40`,
  tree `d2c0688f`, 5 pre-existing untracked lines; no production writes or
  restarts.

## Honest gaps (non-blocking)

1. In live P3 the L1 model returned `match_media=""` (whole-media default)
   rather than `"media"`; empty filter and whole-media marker lead to the same
   whole-media effect, and the `match_media="media"` branch is separately
   covered by contract `build_intent` probe `31/31`, handler/regression tests
   and paid frozen-transport run `38/38` through real Dispatcher/panel/intake/
   payment/vote/effect/ledger. Only a stochastic live emission of the
   non-empty marker is absent; deterministic proof is appropriate for the
   formal protocol marker (Laws 06/12), hence non-blocking.
2. Real Telegram client, real Stars and official rendering were not checked;
   proven simulation-first. Official client/Stars is a platform gap requiring
   no repeated simulation. Admin web UI/Mini App not part of this
   Telegram-only path and unaffected.
3. Saved exploratory attempts attempt1/2/3 A and attempt1/2 B with real FAILs
   preserved, not hidden (runner errors after panel-session cleanup,
   truthfulness heuristic, total balance comparison; plus model-dependent
   observation on declined display name `Дмитрия`/`Сергея` →
   `target_ambiguous`/invented ref). Final scenario A passed with independent
   natural input «Бот, замуть Диего на час»; declined-name observation is a
   non-blocking existing risk/observation, not 1fa regression.
4. Three adjacent pytest failures in
   `test_virtual_semantic_p3_target_fallback.py` are base-identical on 2.58.347
   `aa245e0ca`; outside the two mandatory scenarios, not a candidate
   regression.
5. Minor runner docstring inaccuracy: `run_media_p3.py` mentions a phrase
   without «все»; actual `P3_PHRASE` and reports are correct («…присылать все
   медиа»); no effect on evidence.

## UI/copy (read-only assessment)

Moderation preview/result cards in Russian with clear target, duration, price
75 XTR, refund condition and buttons `Оплатить 75 ⭐` / `Изменить` / `Отмена`;
no internal tokens, no wrapping issues at 360/1024. Writer free speech in the
result notification is not a deterministic UI label and does not substitute
actual statuses/price. No material visual defects.

## Russian outcome

На точном развёрнутом продукте `1fa059a40` (2.58.348) оба обязательных
сценария приняты: полный платный путь модерации и платный P3 `media_allow`
после P2 `media_restrict` подтверждены реальной моделью, реальным продуктовым
кодом и независимым состоянием стенда; generic-маркер дополнительно доказан
детерминированно и оплаченным frozen-marker прогоном. Оба задания можно
закрывать как **DONE** на `1fa059a40`; блокирующих замечаний нет.
