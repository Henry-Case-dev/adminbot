# Independent final review — P0-MODERATION-DURABLE-HOTFIX-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d81e0d2e7ffelrxmQ4UieWA5am` (2026-12-16).

## Verdict: APPROVED / READY_TO_SHIP (urgent controlled deploy + restoration)

**Exact product candidate:** `3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3`
**Reviewed evidence HEAD:** `2b9a2ccc370a65a20b191231d84d48dd1dabdebf`
**Branch:** `release/2.58.353-p0-moderation-hotfix`; base production
`a061aacd43d5726a987227deaac1dbf884663ced` (2.58.352)
**Recommended `review_ref`:** `evidence/p0-moderation-durable-hotfix-01/REVIEW.md`
Approval is for emergency controlled deployment/restoration; it does not
replace post-deploy live acceptance.

## Blocker resolved

- `services/managed_directives.py:5000-5012`: before building renewal
  `AuthorityContext`, refreshes `order_version` from authoritative current
  `shop_orders` row (same as deferred guard); after delivery/executing version
  bump no longer yields `effect_authority_order_mismatch`.
- Canonical obligation identity preserved: `vote:<vote_id>` fallback in
  `_moderation_authority`/`_vote_authority`; guard/effect/renewal share one
  obligation.
- Regression actually executes restored renewal:
  `tests/test_p0_moderation_durable_hotfix_01.py:1335-1408` runs scheduled
  `moderation_renewal` directive via `DirectiveRunner` asserting exactly one
  native call, `until_date == approved_end` no extension, one second-window
  event (`event count == 2`).

## Also verified

- Guard boundary: active renewal owns window; repeated guard confirmation
  preserves chain (`_has_active_renewal`, `settle=False`); boundary
  `first_end+epsilon` and one call per window covered (`1118-1228`).
- Restoration renewal failure returns `renewal_chain_failed`; `_finish_moderation`
  doesn't create second shifted chain.
- `deferred_applied` dedupe per vote/action/detail
  `window:<sub_index>:<until>`; join router before presence returns `UNHANDLED`;
  read-only CLI dry-run (no DDL/WAL/seed/commit/messages), `getChatMember`
  confirmation all restriction paths, kick absence, consumed rejection before
  mutation, ContextVar isolation, existing runner/journal, cancel/unban/expiry,
  restoration audit/no new order-vote-charge-ballots/one clarification, and
  self-close/outcome port retained.
- Evidence: focused `31 passed`, targeted `458 passed`, compileall/CLI/version
  contract PASS; F8 9 base-identical failures; schema 64/shop 56; seals
  `intent-10/edit-06` and factory `487057e586e7` unchanged; no secrets.
- Nonblocking leftovers: duplicate failure tests/debug print, duplicate
  `import contextvars`/`mark_window_applied`; product unaffected.

## Production / deployment conditions

- Production facts supplied (`target 479167456 @ghostsofm3`, raw `getChatMember`
  `kicked until_date=0` at `09:00:12Z`, hotfix not deployed, restoration
  pending, next recheck `10:00Z`) were not independently executable in the
  read-only review.
- After deploy/restoration, live state/guard protection must be independently
  verified. Exact deploy ref + run read-only dry-run and audited restoration
  for the existing failed/cancelled order; preserve audit/no new order/vote/
  charge/ballots; reconcile already applied ban without re-ban; one truthful
  clarification.

## Russian outcome

Блокер устранён; hotfix `3962dfa1b` можно передавать в экстренный
контролируемый deploy и выполнение восстановления текущего заказа. После
деплоя требуется подтверждение фактического live-состояния бана/guard/заказа и
публичного уточнения.
