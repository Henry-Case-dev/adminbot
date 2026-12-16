# FIXES — изменённые контракты и файлы

- `services/moderation_interaction.py`: media_allow/kick отсутствующей цели c `allow_absent`; kick не становится deferred ban.
- `services/shop_moderation_intent.py`: `ABSENCE_TOLERANT_CAPABILITIES` для tolerate/reverse/kick; `with_durable_term` больше не отменяет обязательство при членственном отсутствии, сворачивает directives и applied journal; reverse origin учитывает deferred directives; max owner sequence; reverse absent confirmation; schedule renewal active check; natural resolver allow_absent.
- `services/moderation_deferred.py`: единый guard flow, legacy conversion, absent reverse obligation helper, membership evidence gating, `_note_membership_present`, transient fence preservation, expanded cancellation, cleanup duplicatов.
- `services/shop_vote_lifecycle.py`: guard для всех deferrable применённых ограничений, supersede старых deferred, long-finite/periodic support, join event exclusion в `_tally`, stop standing rule включает renewal, reconcile без искусственного limit.
- `services/shop_votes.py`: durable `record_member_join` через существующие `shop_vote_events` (без новой схемы).
- `services/managed_directives.py`: periodic occurrence authority window, skipped-правило для отсутствия цели и renewal, поддержка `step_state=skipped` в paid branch, периодический occurrence guard.
- `services/shop_vote_effects.py`: публикация не отменяется уходом цели; tom `media_allow` reverse.
- `services/participant_directory.py`, `services/addressee_resolution.py`, `services/shop_moderation_intake.py`: opt-in разрешение отсутствующей left-цели только при активном shop-обязательстве; прежние отказы без обязательства сохранены.
- `services/current_state.py`, `services/obligations_admin.py`: канонические факты deferred-обязательства и target_user_id.
- `handlers/moderation_join.py`: сохранение членства на chat_member/new_chat_members/left_chat_member, передача app clock в trigger, запись join evidence.
- `tests/support/vote_simulation.py`: методы membership lifecycle (`exit_chat`, `join_chat`, `chat_member_event`, `membership_transition`), ChatPermissions в GetChat для media_restrict.
- `tests/test_systemic_moderation_membership_01.py`: 22 focused acceptance tests; обновлены две существующие проверки под новый guard-контракт (внутренние assertions, не ослабление продуктовых критериев).

Схема/версия/промпты/Law14 не менялись. M-01 public-result edit path не менялся (parallel combined branch).


## Reviewer round 2 fixes

- `handlers/moderation_join.py`: async `_record_vote_join`, awaits off-loop lifecycle write.
- `services/shop_vote_lifecycle.py`: async `record_member_join` via `store.run_async`/`to_thread`, non-blocking lock probe + spool.
- `services/shop_votes.py`: `_record_member_join_tx`, durable `member_join` spool/replay in `flush_ballot_spool`, dedicated metrics.
- `services/moderation_deferred.py`: scoped/limitless renewal lookups; `ensure_guard_for_renewal`; legacy guard idempotency key.
- `services/managed_directives.py`: transient retry classification/`retry_at` for periodic/renewal, `complete_step(retry_at=...)`, verify_target fencing before periodic/renewal native call, permanent protected/self/bot/chat-not-group reasons; legacy renewal absence guard migration.
- `tests/test_systemic_moderation_membership_01.py`, `tests/test_moderation_production_fix.py`: DB-lock join evidence, >200 renewal lookup, periodic/renewal rights-loss recovery, permanent protected failure, legacy renewal absence guard.
