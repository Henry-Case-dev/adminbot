# Independent final review — P0-MODERATION-DURABLE-HOTFIX-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d81e0d2e7ffelrxmQ4UieWA5am` (2026-12-16). Read-only review; no Reviewer edits.

## Verdict: APPROVED / READY_TO_SHIP

Only for emergency controlled production deployment and restoration of the
current authorized order; not a substitute for live acceptance.

**Exact candidate:** `3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3`
**Reviewed evidence HEAD:** `2b9a2ccc370a65a20b191231d84d48dd1dabdebf`
**Branch:** `release/2.58.353-p0-moderation-hotfix`; base production `a061aacd4`
**Review_ref:** `evidence/p0-moderation-durable-hotfix-01/REVIEW.md`

## Blocker resolved

- `services/managed_directives.py:5000-5012`: before building renewal
  AuthorityContext `order_version` is read from the current `shop_orders` row,
  same as `moderation_deferred.py:483-504`; post-delivery version bump no
  longer yields `effect_authority_order_mismatch`.
- Canonical identity preserved: `vote:<vote_id>` fallback in
  `_moderation_authority`/`_vote_authority`; guard/effect/renewal share one
  obligation.
- Regression actually executes restored renewal:
  `tests/test_p0_moderation_durable_hotfix_01.py:1335-1408` runs the resulting
  `moderation_renewal` directive through `DirectiveRunner` (`:1394-1402`),
  checks exactly one native call, `until_date == approved_end` without
  extension, and one second-window event (`event count == 2`). Without fix it
  would fail on version mismatch.

## Other verified

- Guard boundary: active renewal owns window (`moderation_deferred.py:471-478`),
  repeated guard confirm preserves chain (`_has_active_renewal`, `settle=False`),
  boundary `first_end+epsilon` and one call per window covered (`:1118-1228`).
- Restoration renewal failure returns `renewal_chain_failed`;
  `_finish_moderation` creates no second shifted chain.
- `deferred_applied` dedupe per vote/action/detail
  `window:<sub_index>:<until>`; join router precedes presence returns
  `UNHANDLED`; read-only CLI dry-run, `getChatMember` confirmation, kick absence,
  consumed rejection, ContextVar, existing runner/journal, cancel/unban/expiry/
  restoration audit/self-close preserved.
- Evidence: focused 31 passed, targeted 458 passed, compileall/CLI/version
  contract PASS, F8 9 failures base-identical, schema64/shop56, seals/factory
  unchanged, no secrets.
- Non-blocking residual: duplicate failure tests and debug print remain; duplicate
  `import contextvars`/`mark_window_applied` cleanup remains; no product impact.

## Production

Supplied facts (`target 479167456`, raw kicked `until_date=0` at09:00:12Z,
hotfix not deployed, restoration pending, next recheck10:00Z) were not
independently verified in this read-only review. After deployment/restoration,
actual live state and guard/protection must be verified.

## Russian outcome

Можно передавать в экстренный контролируемый deploy и выполнение
восстановления; после деплоя/восстановления требуется подтверждение
фактического live-состояния и guard/защиты.
