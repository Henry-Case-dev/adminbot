# Independent review — LP-COMBINED-T01-FIX-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d831ee85cffe130WSsiAB8oBHj` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-t01-fix` at evidence HEAD
> `d773e5872103d26ea50a8e57653237a86ee66b8b`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact fixed product candidate:** `38c24c2a34261a70b55ff36ecbf2cd6e594fa805`
(tree `86e4b843c1049aea39a68f60932c246d73b6ad32`, branch
`release/2.58.352-lp`, parent product `d04d56a4`)
**Reviewed evidence HEAD:** `d773e5872103d26ea50a8e57653237a86ee66b8b`
**Recommended `review_ref`:** `evidence/lp-combined-t01-fix-01/REVIEW.md`
Read-only review; no files modified. Not a deployment or full rendered-visual
acceptance claim.

## Scope verified

- `services/shop_panel.py`: canonical `vote_status_text` / `vote_deadline` /
  `_votes_by_order`; `active_view(votes=...)` resolves voting orders from latest
  durable `shop_votes` row (`closes_at`, state, chat timezone) instead of quote
  TTL; missing/unknown/zero-deadline/terminal rows suppress quote TTL and false
  countdown/done; delivered rows and stop/cancel controls
  (`sp:oc:<order_id>`, chat scope, ownership) preserved.
- `services/shop_votes.py`: batched `latest_for_orders` ordered by
  order/revision returning latest row per order; no ownership bypass (caller
  supplies buyer-owned order IDs).
- `handlers/shop_panel.py`: `_votes_for_orders(active)` loads by user's own
  orders across chats; both `sp:active` and in-place refresh pass votes;
  unreadable store degrades honestly.
- `web/api/shop.py`: `_vote_closes_at` delegates to canonical `vote_deadline`,
  retaining `list_for_order` fallback for existing fakes.
- No special-case phrases, new product limits, or unrelated product changes in
  inspected files; version 2.58.352, schema 65/56, factory identity unchanged
  per evidence and settings source.

## Evidence assessed

- New focused tests `tests/test_shop_vote_active_deadline_t01_fix_01.py` exercise
  real handlers, `active_view`, payment/order service and SQLite vote store with
  controlled clock/transport/timezone: exact `15.12 15:00` / `1 ч` on `/shop` and
  `sp:active`, absence of `22.12 14:00` / `7 дн`, refresh after stop, mixed
  delivered directive + vote rows, owner-confirmation, missing/zero/unknown/
  rejected/cancelled cases. Meaningful display-contract oracles; no weakening/
  deletion of existing tests seen.
- Recorded checks: focused 4 passed; media/handoff + focused 60 passed; broad
  affected suite 610 passed; targeted batch 303 passed + 4 failed
  (`test_voting_engine_electorate_removal.py` ProtectedClaim), base-identical
  on clean base archive `07235661b`; baseline failures distinct from fix.
- Evidence files contain no secrets; `SHA256SUMS` present; checks/commands
  reproducible; worktree HEAD matches evidence.
- Original T-01 evidence key `captured_views['telegram-vote-active']` confirms
  defect (`22.12 14:00 / 7 дн` active vs `15.12 15:00 / 1 ч` home); fix targets
  exact inconsistency.

## Blocking findings

None.

## Nonblocking observations

- `vote_status_text(VOTE_EXPIRED)` renders «срок роли истёк», lifecycle uses
  «срок действия истёк»; both honest, optional copy harmonization only.
- `vote_deadline` treats `approved`/`executing` as live phases; if `closes_at`
  past, `active_view` may show past «до …» date without countdown. No false
  countdown or quote TTL; pre-existing behavior class and untested edge.
- `_vote_closes_at` if real `latest_for_orders` raises returns `None` rather
  than falling back to `list_for_order`; honest and safe, minor asymmetry.

## Gaps / required next stage

- Fresh independent Playwright + Browser Use Telegram-viewer recheck of
  `sp:active` and refresh states by separate non-author executor pending.
  Changed copy same/shorter width and preserves button labels/markup; no
  material visual defect evidenced, but this review does not claim fresh
  rendered visual acceptance.
- No deployment/production verification.

## Russian outcome

Исправление T-01 подтверждено по коду и доказательствам: «Мои активные услуги»
и обновление поверхности показывают фактический `closes_at` голосования в
часовом поясе чата, а не срок роли; закрытые/неизвестные/отсутствующие
голосования не выдают ложный срок или завершение. Кандидат `38c24c2a…` готов к
передаче на независимую визуальную перепроверку Telegram-вьюера; деплой и
production не выполнялись.
