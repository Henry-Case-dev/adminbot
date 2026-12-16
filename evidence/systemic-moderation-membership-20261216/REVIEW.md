# Independent final review — P0-MODERATION-DURABLE-ENFORCEMENT-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d81e0d2e7ffelrxmQ4UieWA5am` (2026-12-16).

## Verdict: APPROVED / READY_TO_SHIP for merge (not standalone production deploy)

**Exact product candidate:** `a3f783bec2b82caa349a7efda86272402006ecfd`
**Reviewed evidence HEAD:** `90c0ce5d1458bd2bc2ce0a657e7dcbd5301372a9`
**Branch:** `fix/20261216-systemic-moderation-membership`; base `b7af15f4d`
**Review_ref:** `evidence/systemic-moderation-membership-20261216/REVIEW.md`

## All four blockers resolved

1. Join evidence: `handlers/moderation_join.py:79-91,140-141,176-177`
   awaits `_record_vote_join`; `ShopVoteLifecycle.record_member_join`
   (`6017-6041`) off-loop `store.run_async`/`asyncio.to_thread` with
   `lock_wait_ms=0`/`retry_on_lock=False`/`spool_on_lock=True`; ShopVoteStore
   (`2447-2638,2857-2994,3029-3083`) writes durable `member_join` spool before
   SQLite and replays in `flush_ballot_spool` before tally/finalize. Test
   `tests/test_systemic_moderation_membership_01.py:918-986` holds external
   `BEGIN IMMEDIATE`, asserts handler <1.5s, spool retained then drained,
   returning voter's ballot excluded.
2. Renewal lookups: `_renewal_owns_window`/`_has_active_renewal`
   (`moderation_deferred.py:66-138`) chat `scope_key` + `limit=None`; test
   `:990-1033` inserts 205 older active directives and finds renewal.
3. Transient rights/availability: `TRANSIENT_MODERATION_RETRY_REASONS` and
   `complete_step(retry_at=...)` (`managed_directives.py:291-298,4055-4061,
   4215-4220,6287-6327`) + `verify_target` fences periodic/renewal
   (`5960-5994,6129-6178`) make transient failures skipped/retryable without
   terminal failure; protected/self/own-bot/wrong-chat permanent. Tests in
   `test_moderation_production_fix.py:1337-1429`, systemic `:1037-1090`.
4. Legacy renewal absence: `ensure_guard_for_renewal`
   (`moderation_deferred.py:927-985`) migrates guard preserving original
   `logical_start/logical_end` before `STEP_SKIPPED` completes AT occurrence;
   test `:1093-1141` deletes guard, skips absent renewal, returns target, and
   restores remaining window to `approved_end`.

## Retained / evidence

- Prior systemic 12 fixes present; `services/moderation_restoration.py:682`
  M-01 stale `restored_deferred` result path untouched and compatible with
  combined branch fix.
- Logs match claims: focused 26, focused+hotfix 94, moderation 692, vote 340,
  contracts 146, current_state 33, handlers 9; compile/version contract PASS;
  APP_VERSION 2.58.354, schema 65, shop 56, votes 55; prompts/Law14 unchanged;
  base UI failures identical at b7af15f4d; SHA/identity present; no secrets.
- Production fact 2.58.353 hotfix/restoration/ban persistence and combined
  2.58.354 M-01 fix 39b94cda0 supplied facts, not independently re-executed;
  systemic branch not deployed.
- Merge note: systemic worktree based b7af15f4d still contains inherited
  `_finish_moderation_deferred` direct `_complete_delivery` call at
  `services/shop_vote_lifecycle.py:2819`; preserve combined-branch off-loop fix
  during merge. Base comment `@ghostsofm3` at
  `services/shop_moderation_intake.py:4539` pre-existing, not introduced.

## Russian outcome

Системная ветка принимается как READY_TO_SHIP для последующего merge после
одобрения; все четыре замечания исправлены и подтверждены регрессиями.
Production-деплой системной ветки отдельно не выполнялся и в одобрение не
входит.
