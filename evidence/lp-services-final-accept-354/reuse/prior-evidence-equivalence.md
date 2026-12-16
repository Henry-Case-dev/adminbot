# Reuse / equivalence — prior LP services evidence → deployed 2.58.354

## Lineage / product delta

- Prior exact LP services package:
  `/workspace/adminbot/.evidence-lp-services-final-accept-353/evidence/lp-services-final-accept-353`
  (branch `evidence/lp-services-final-accept-353`, product
  `7eecf71820609f7858388f5bc44c37f8c6405b0c`, tree
  `76e70e9901625b02a0bcf4b5dc9935a7403e8926`, 2.58.353; 14/14 PASS/REUSE,
  probes 26/26 image + 10/10 vote persona).
- Exact 2.58.354 product candidate:
  `c14067c2da9160f0bd863d94dc60af9224dfd406`, tree
  `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`; deployed evidence ref
  `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`, tree
  `46f795381cd55fcb8a96eb4158342357d1053845`. `7eecf718` is an ancestor of
  `c14067c2d`; `git diff c14067c2d..eb41c177e -- . ':!evidence'` is empty
  (only `evidence/lp-combined-354-systemic-merge-01/**` added).
- Delta `7eecf718..c14067c2d` product files: `bot.py`, `config/settings.py`,
  `handlers/moderation_join.py` (new), `scripts/restore_moderation_order.py`
  (new), `services/{addressee_resolution,current_state,database,managed_directives,moderation_deferred,moderation_interaction,moderation_restoration,obligations_admin,participant_directory,shop_moderation_intake,shop_moderation_intent,shop_orders,shop_store,shop_vote_effects,shop_vote_lifecycle,shop_votes}.py`
  plus README/CHANGELOG/docs/prompt-audit pin `402→405`, tests and prior
  evidence. No changes to `services/shop_personality_effect.py`,
  `shop_personality_session.py`, `shop_avatar*.py`, `shop_auction.py`,
  `shop_image_effect.py`, `image_credits.py`, `shop_panel.py`,
  `handlers/shop_panel.py`, `shop_catalog.py`, `shop_commercial_display.py`,
  `direct_chat_service.py`, `prompt_composer.py`, `smartmodule_phrases.py`,
  `web/` visual files.

## Exact-2.58.354 fresh checks (not mere reuse)

- `scripts/run_image_delivery_probe.py` adapted candidate/tree/probe labels to
  c140/ef4c and run: **26/26 PASS** (invoice 20★, virtual payment, pack lot 3,
  provider_sim once, TEST/SIMULATED artifact bytes, one photo with same bytes,
  credit 3→2 after delivery, replay no duplicate).
- `scripts/run_vote_persona_probe.py` adapted and run: **10/10 PASS** (native
  poll → executed → `BotPersonaPort` override in `bot_persona` → Writer
  `<Persona>Характер` → expiry restores baseline; re-tests changed
  `shop_vote_lifecycle.py`/`shop_votes.py`).
- Combined deterministic harnesses copied/adapted and run on exact c140:
  **93/93** and **150/150 PASS**.
- pytest focused rerun on exact c140: personality lifecycle **176**, votes
  services **221**, auction/refund/financial **121**, avatar/web **153**,
  image/commercial clean **220**, tasks durable **248**, price owner-free
  **116**, tariff inheritance/commercial **90**, panel natural **274**,
  systemic/hotfix/vote **95**, key named **35**, prompt audit+schema **14**;
  honest stale law13 3 failed + owner-free stale 1 failed preserved with
  comparison (`laws`: old 7eecf718 d/k passed, new systemic/hotfix tests
  passed). Thus changed vote/moderation paths were exercised on c140 rather
  than blindly reused.

## Reused real-model evidence

- `shop-exec-personality-final-60235` — 84/84 live + 11/11 restart
  (Writer/purchase/cancel/expiry/replacement; ancestor, core personality/
  prompt composer/Writer impl unchanged; `prompt_composer.py`,
  `shop_personality_effect.py`, `shop_personality_session.py` unchanged).
- `shop-natural-purchase-01` — 27/27 natural group personality checkout
  (ancestor; L1/Writer/prompt files unchanged; no semantic prompt changes).
- `shop-universal-accept-combined` — 8/8 cases 71/71 checks bound to
  `ddf0d602`; `shop-universal-accept-f01-recheck` — 2/2 10/10 bound to
  `d04d56a4` (F-01 6/6 + checkup 4/4); exact c140 deterministic/probes and
  unchanged F-01/prompt code provide equivalence.
- New paid LLM calls this task: **0**. No provider secrets used/printed.

## Reused visual evidence

- `lp-combined-visual-accept-01` (ddf0d602): Web/MiniApp combined 1385/1387
  (2 fail = F-01), Browser Use 208/208; `lp-combined-f01-visual-recheck-01`
  (d04d56a4): Playwright 921/922 (single O-01 LOW), Browser Use 241/241,
  HTTP 270/270, F-01 server probe 6/6.
- `lp-combined-t01-visual-recheck-01` (38c24c2a): Telegram populated
  simulator/viewer **1974/1974**, 125 PNG.
- `lp-combined-p0d-law14-visual-recheck-01` (905eb294d): **241/241**,
  12 PNG.
- `shop-checkout-ux-lifecycle-visual-f1`: Web/MiniApp+Telegram **2092/2092**,
  86 PNG (prior candidate, web assets unchanged in c140).
- No exact-c140 re-render (GAP); visual files/web/personality unchanged;
  changed systemic moderation/vote paths do not alter shop UI copy/markup
  and are covered by functional tests/probes. Official Telegram client /
  real provider / live Stars remain platform gaps.

## Production deployment evidence

`/workspace/adminbot/.evidence-lp-combined-354-deploy/evidence/lp-combined-354-deploy-01/DEPLOY.md`
records controlled deploy 2.58.354 @ `eb41c177e`, schema 65/56, backup
single-copy/disk 45%, 0 errors in post-recovery startup window. Our read-only
production recheck at 13:38-13:42Z confirms deployed identity/state preserved
but finds a **critical event-loop deadlock/health failure** starting 13:00:36Z;
therefore deploy evidence is not sufficient for acceptance and final closure
is blocked. See `production/readonly-check.json` /
`production/event-loop-deadlock.txt`.
