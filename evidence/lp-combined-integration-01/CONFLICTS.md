# CONFLICTS — разрешение конфликтов интеграции

## 1. Незавершённый merge shop checkout UX (`f4614588`, commit `9a59c513f`)

Сохранены staged evidence-файлы (`evidence/shop-checkout-ux-lifecycle-01/`,
`...-visual-f1/`) и все изменения работы предыдущего executor. Разрешены:

- `handlers/shop_panel.py`: оставлен canonical shop UX путь
  `_save_pending_transition` + `_reset_clarify_guard` и
  `panel.buyer_cancel_or_stop`; сохранены sqlite-изменения `asyncio.to_thread`
  (`_forget_main_window`, `_sessions_call`, sweep, `_handle_close`);
  удалён дублирующий helper `_save_session_with_same_draft_retry`, чья
  same-draft retry логика уже входит в `_save_pending_transition`.
- `services/shop_panel.py`: синхронные store-вызовы внутри общего
  `buyer_cancel_or_stop` обёрнуты в `asyncio.to_thread` (единый канонический
  путь Telegram/Web, совместимый с single-writer gate).
- `services/chat_prompts.py`: сохранены approved residual-limits блок и
  shop UX `service_action="unusable"` addendum.
- `services/shop_panel_store.py`: авто-слияние sqlite write gate/atomic/save с
  shop UX expiry/lease/session lifecycle; рабочие изменения сохранены.

## 2. Merge `release/2.58.351-p0` (`7a24af11b`, commit `91ff3e32b`)

- `README.md`: объединены universal-возможности и P0 provider/moderation
  уточнения; дубликаты строк не оставлены.
- `docs/prompt-versioning-contract.md`, `tests/test_evol018_prompt_audit.py`:
  фактический combined audit пересчитан: **401 файл / 96 кандидатов / 94
  закрыто / 2 allowlist / 0 вне реестра** (новые `backup_storage.py`,
  `sqlite_write_gate.py`, `provider_routing.py`; prompt-library меняет
  существующие редакции без новой константы). Технический предел обхода
  `_AUDIT_TREE_MAX_FILES` поднят 400→512, чтобы не срезать 401-файловое дерево
  (тест по-прежнему падает при достижении потолка).
- `handlers/shop_votes.py`: объединены `lifecycle.run_async` seam (sqlite) и
  monotonic `time.time_ns()` update_order / обработка lock spool (P0AB).
- `services/shop_votes.py`: единый `atomic` = общий `_write_gate` + P0AB
  параметры `lock_attempts`/`lock_wait_ms`, busy_timeout restore, счётчики
  конкуренции/spool; init = trace-callback/counters P0AB + gate
  `ensure_schema`; сохранены session lifecycle/expiry shop UX.
- `services/shop_vote_lifecycle.py`: сохранены P0AB durable reconciliation,
  retry/attention markers, cleanup outbox, bounded keyset pages и
  `flush_pending_ballots`; HEAD `_store_write`/`asyncio.to_thread` применены и
  к новым P0AB store-записям; cleanup перенесён в approved точку.
- `services/shop_store.py`: сохранены P0AB `_MeasuredLock`, schema 56,
  runtime cursor, keyset queries, batched hydration, optimized
  events/idempotency insert, `resolve_refund_attention` и HEAD write gate,
  `run_async`, offloaded reconciler; batched hydration сведена к одному
  каноническому helper (`_orders_from_rows_locked`).
- `services/shop_execution.py`: P0AB targeted
  `orders_by_statuses(hydrate_meta=False)` + HEAD `asyncio.to_thread`.
- `services/llm_client.py`: `_post` содержит P0C capability validation/route
  circuit wrapper и вызывает `_post_transport` с полной latency
  instrumentation (attempt/retry/queue/fallback). `stream_chat_completion`
  объединяет P0C capability/circuit/typed status errors и latency
  network/ttfa/generation метрики. `_post_fallback`/`_fallback_with_retries`
  объединяют P0C circuit lease/typed taxonomy и latency leg stats; добавлен
  `transport_stats`; последующий `d0f11523` передаёт его только если
  callable принимает kwarg (совместимость тест-двойников).
- `services/summary_llm_supervisor.py`: P0C capability/circuit/typed status
  errors + HEAD latency leg stats/fallback metrics, `_breakdown_counts`,
  фактическая provider/model атрибуция; fallback lease освобождается в finally.
- `services/mca_experience_jobs.py`: comment-only конфликт, сохранён
  approved смысл (timeout/retry принадлежат LLMClient; локальный 90с cap снят).
- `services/prompt_registry.py`: combined factory seam остаётся
  `FACTORY_SET_SHA256_12 1ade908a92cc` (approved residual prompt revisions
  из universal base), `seal_integrity {}`; P0 release значения
  `487057e586e7` относились к линии без residual. `shop-moderation-intent-10`
  и `edit-06` сохранены; approved prompt content не удалён.

## 3. Prompt library merge (`89b5aebf`, commit `bda670539`)

Автослияние без конфликтов: `services/checkup_prompts.py` (approved
addendum alignment), `services/prompt_release_policy.py`, `web/app.js`,
`web/index.html`, `web/api/routes.py`, `web/static/app.css`, тесты и evidence
сохранены. Дополнительно согласованы старые пины:

- `tests/test_sys_checkup_tools_continuation_01.py`: hash скрытого
  `CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM` обновлён на approved
  `0b8944a8…`; байты `CHECKUP_SYSTEM_PROMPT` не изменились.
- `tests/test_moderation_cancel_history_01.py`: idle preview теперь проверяет
  approved terminal-expiry контракт shop UX (карточка становится
  non-interactive expired и отвязывается; user history не удаляется).
- `config/settings.py`: note о combined v65/shop56 и фактическом factory
  fingerprint `1ade908a92cc`.

## 4. Schema и rollback

- Global migration v65 additive (`mca_incidents.job_evidence_json`, nullable,
  default NULL), idempotent; shop schema остаётся 56. `DatabaseService` и
  `SQLiteShopStore` данные shop/панели сохраняются; старый код 2.58.351
  открывает v65+shop56 БД и читает shop-записи (лог
  `checks/schema-migration-rollback.txt`).
