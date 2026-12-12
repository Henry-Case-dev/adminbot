# Reviewer R2 — presentation fixes

Reviewer verdict: **NeedsFixes** on candidate `14d94e1a` / product `1e6eb1a7`.
This note maps the confirmed presentation findings to the follow-up candidate.
It is Builder evidence, not a self-approval.

## Confirmed findings fixed

1. **Owner-free double price.** The owner personality card showed both
   `• 1 час — Бесплатно` and `Цена: Бесплатно`. The aggregate line was removed;
   each tariff line now carries the one actual free price. The image-pack case
   keeps one explicit `Цена` line because its tariff list is omitted.
2. **Active/history headings vs working buttons.** The surfaces used
   `Активные действия` / `История` while the navigation says
   `Мои активные услуги` / `История услуг`. The headings and empty states now
   use the same nouns as the buttons.
3. **Personality card heading vs navigation.** The alternate product card used
   the catalog action title `Переписать личность`; navigation says `Личность`.
   The card heading now uses the entity name `Личность`; the catalog action
   title remains available to outcome facts.

## Explicitly not touched

Reviewer R2 also reported viewer/model defects: lost reply/deleted marks,
cross-chat message id handling, and replay footer overlay. Those files are
handed to the sole viewer owner:

- `tools/virtual_sim_viewer/model.py`
- `tools/virtual_sim_viewer/render.py`
- `tests/support/virtual_telegram_sim.py`

The frozen `1e6eb1a` keyboard extension remains as-is. This lane did not edit
those files.

## Test expectations corrected

Old assertions encoded the wrong panel copy (`Переписать личность`,
`Активные действия`, `История`, `Цена: Бесплатно`). They were updated to the
canonical entity names and the single honest price. No price, ACL, condition,
warning, callback-data or effect assertion was weakened; the owner-free test
now additionally proves that every tariff line is free and the public amount
never leaks.

## Author scenarios

The probe now covers cancel through the real Dispatcher after the preview:
terminal text, no invoice, no order. Expiry/refund/execution/concurrent
journeys remain with the independent non-author executor after integration;
this probe does not invent successful effects or LLM output.
