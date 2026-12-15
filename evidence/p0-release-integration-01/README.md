# P0-RELEASE-INTEGRATION-01 — release candidate 2.58.351

Собран в `/scratch/worktrees/b09e23f3a1543f6e/P0-RELEASE-INTEGRATION-01`
на ветке `release/2.58.351-p0` от базы
`4e3eee74f12f699126854d752602b107262f3a1d` (production 2.58.350 + owner
directives). Production deploy/restart, production writes, изменения workflow
DB и AGENTS не выполнялись. Опубликована только ветка.

| | |
|---|---|
| Base | `4e3eee74f12f699126854d752602b107262f3a1d` (tree `a0a26268…`) |
| Product candidate | **`ca37352bbc0eaa524cf2e2b84a08b21f285a47c7`** (tree `997dc3c0…`) |
| Release branch | `release/2.58.351-p0` (после evidence-коммита — HEAD ветки) |
| APP_VERSION | **`2.58.351`** |
| Schema | глобальный `PRAGMA user_version` **64** (без изменений), additive shop schema **56** (`shop_runtime_cursors` + `idx_shop_orders_status_order`) |
| Prompt seals | `FACTORY_SET_SHA256_12 487057e586e7`, `intent-10`, `edit-06`; prompt files не менялись; audit files pin 392→393 для нового `services/provider_routing.py` |
| Rollback | code-only на `960994a0` (2.58.350) после CLEAN STOP; без отката БД поверх голосов (forward-fix) |

Идентичность/refs — `identity.json`; конфликты и объединение P0C+P0E —
`CONFLICTS.md`; состав файлов — `CHANGED-FILES.md`; команды/результаты/логи —
`TESTS.md` + `checks/`; base-identical падения — `BASE-FAILURES.md`;
deployment gate — `deployment-gate.md`; пробелы — `GAPS.md`;
контрольные суммы пакета — `SHA256SUMS`.

## Что входит в 2.58.351

1. **P0AB** (`8f6cbc4b`, product `dc2a248e`): durable-голосование и
   восстановление модерации — lock-safe durable ballot/closed-poll spool и
   replay, атомарные границы срока/дубликатов/финализации, восстановление
   эффекта по фактическому Telegram-состоянию с различением permanent/
   ambiguous/retryable, независимый `poll_cleanup` outbox, честные
   refund/attention и indefinite ban без выдуманного TTL; bounded keyset
   reconciliation магазина вне event loop с durable cursor и без age-cut.
2. **P0C** (`cb0d6f3c`, product `5cba24c7`): capability-aware routing,
   APINet embedding-only отклоняет chat/reserve/status-пробы с нулём HTTP,
   классификация 402/403-quota/429 Retry-After/auth/transient, route circuits
   и контролируемое восстановление, durable semantic retry и контрактный
   бюджет вывода 4608.
3. **P0D** (`db2d2f50`, product `1e22471b`): нейтральный in-character fallback
   при недоступности модели, атомарный claim/дедупликация update и доставки,
   approved visual evidence пакет (source-equivalent SHA256 подтверждены).
4. **P0E** (`f9fec154`, product `de7edbb1`): измеренное разделение fresh/
   history lag, fresh-first обработка, ограниченный durable history-бюджет,
   provider retry recovery, vision 429 как transient cooldown/retry без
   маркировки incapable и без ложного анализа медиа.
5. **P0A** (`d800b063`, evidence only): production preflight/backup/review
   активного голосования.
6. **Версия/документация:** `2.58.351` в `config/settings.py`, meta, README,
   CHANGELOG; prompt-audit file pin 392→393 (кандидаты не изменились).

## Проверки (product candidate `ca37352bb`)

Краткая сводка; точные команды/логи — `TESTS.md` и `checks/`.

- P0AB: targeted **405 passed**; moderation/shop extras **348 passed**;
  F01 schema **2 passed**; B stress benchmark: base tick med 327.5ms/max 355.0ms
  → candidate 3.47ms/max 12.33ms, loop gap 355.5ms→5.97ms, callback 354.1ms→3.18ms,
  все 40 terminal delivered.
- P0C: new **26 passed**; extended **818 passed**; moderation **114 passed**;
  embedding **85 passed, 3 failed** (base-identical).
- P0D: dedicated **4 passed**; scoped **313 passed**; related clean **178 passed**;
  untouched fallback file **5 failed** (base-identical); visual package SHA256 OK,
  product files совпадают с P0D identity.
- P0E: experience **222 passed**; vision **269 passed, 38 skipped**; new **9 passed**.
- Broad: shop+moderation **2585 passed / 6 failed** (same 6 on base);
  direct/RLR **1000 passed / 11 failed** (same 11 on base);
  LLM/status/web **2404 passed / 109 failed** (base 2400/113, candidate-only **0**);
  JS **129 pass / 23 fail** (base 127/25, candidate-only 0); prompt contract
  **129 passed / 2 failed** (same 2 on base).
- compileall exit 0; `node --check web/app.js` OK; import/version/schema/factory
  smoke OK; `git diff --check` OK.

**Кандидат-специфичных падений нет.** Живой production, Telegram/Stars/
APINet и исход активного голосования не проверялись — см. `GAPS.md` и
`deployment-gate.md`.
