# EPIC-LP-FINAL-RELEASE-01 — independent rendered acceptance plan

This is an execution brief for a non-authoring executor, not an acceptance.
The final candidate must be frozen before running; every screenshot/trace must
bind to that exact commit/tree. Do not use the Builder's stubbed `/api/*`
harness as the only proof.

## Candidate binding

- Run in the final assembly worktree or an exact `git archive` of the frozen
  candidate. Record `git rev-parse HEAD`, tree, `git diff --quiet` against the
  candidate, and the evidence SHA.
- Use isolated temporary SQLite/PG storage and synthetic users/chats; no
  production writes, real Stars, external messages or owner data.
- Start the real web app/router with the real shop services and isolated
  catalog/orders. If the full app cannot start, mount the real shop router and
  services in a minimal FastAPI app; do not replace price/ACL/order logic.

## Rendered web / Mini App (Playwright)

Use a real backend, not API stubs. Capture screenshots, network request/response
bodies, console, page errors and actual order/DB state. At minimum:

1. **Owner free fixed/tiered** — personality, task, avatar, generation:
   exactly one `Бесплатно`, no public price, `Для вас` or `привилегия
   владельца`; action-specific CTA; one price/one note; reload/reopen.
2. **Owner free moderation/personality_vote** — real server preview:
   no `Stars`, `оплата не списывалась`, `возврат Stars`, `Бесплатный запуск`,
   `привилегия владельца`; CTA `Начать голосование`; confirm via real server;
   notice `Голосование начинается.`.
3. **Member paid fixed 25 ★** — public price, CTA `Оплатить 25 ★`, one
   price, invoice path (without real spend), status `Ожидаю оплату`; paid
   failure shows `Stars не списывались.`.
4. **Member generation pack** — real title/description/pack size; CTA
   `Купить N генераций за 100 ★`; no `Получить бесплатно`.
5. **Free intake unavailable before preview** — free/owner sees a neutral
   message, no `Звёзды/звёзд/оплат/счёт/возврат/Платная`; paid keeps no-debit.
6. **Stale fingerprint** — real preview → material change → old confirm;
   no order/invoice before a second click; fresh preview replaces the card;
   free stale no financial text; legacy client no-fingerprint path unchanged.
7. **Free/paid execution and active** — executing `Выполняется`, delivered
   `Выполнено`; Active excludes delivered; counts match; paid not `Оплачено`
   while executing.
8. **Admin checkout** — exactly one `Административный запуск — Stars не
   списываются`, one price, one footer; real order is admin_bypass, no fake
   payment.
9. **Sizes/devices** — desktop 1440/1280, narrow 390/360, mobile
   portrait/landscape, TMA fullscreen/safe-area; long values, empty/error
   states, reload/reopen, back/cancel, horizontal overflow, modal scroll,
   keyboard/focus/contrast.
10. **Admin UI** — catalog/prices/orders/votes/settings: save, reopen, apply,
    inheritance/override distinction, error/conflict, long lists, mobile.

## Telegram simulator / viewer

Run the populated virtual simulator with the real product handlers and real
configured models where the property is semantic. Capture the actual rendered
cards, inline keyboards, callback results and state transitions for:

- owner-free moderation/personality_vote: card, CTA, confirm, vote, effect;
- paid moderation: exact price, confirm, invoice/payment status;
- moderation reject target → term-only continue / stale callback → no order;
- personality/task/avatar free cards and statuses;
- panel `/shop`, catalog, checkout, active/history, cancel/error;
- calendar/agentic/timers/reservation seams;
- media P2/P3 with `photo_video`/spaced joins and a negative unknown filter.

The viewer must show real run data, not a decorative reconstruction. If the
official Telegram client is unavailable (no authenticated test session), record
that as a platform gap; do not substitute a static mock or claim live Telegram.

## Browser Use

Independently open the candidate web app and the virtual viewer with Browser
Use, drive the same representative free/paid/admin flows, and save screenshots
plus the actual interaction result. Browser Use must not reuse the Playwright
executor's browser profile or Builder stubs.

## Evidence

Store under `evidence/epic-lp-final-release/rendered/`:
candidate identity, commands, environment, raw Playwright JSON/traces, network
bodies (redact secrets), console/page errors, screenshots, Browser Use
screenshots, simulator run JSON/transcript, viewer screenshots, actual
order/invoice/DB state, PASS/FAIL per scenario, and honest gaps. The Reviewer
evaluates this evidence read-only; no Builder prose substitutes for it.
