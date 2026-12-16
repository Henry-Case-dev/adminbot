# LP-COMBINED-354-HOTFIX-INTEGRATION-01 — combined release 2.58.354

Интеграция production-хотфикса durable-исполнения модерации
(`release/2.58.353-p0-moderation-hotfix`, продукт
`3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3`, финальный evidence/REVIEW
ветка-тип `f2d4de00c37601e3b377f6077b4b9ad0e5d034ea`) в combined LP-ветку
`release/2.58.354-lp` от базы
`b298047d296e0b82c4c42266c4f85e1f3895f298` (combined 2.58.353 candidate с
принятыми LP-срезами и self-close/outcome исправлением `2da21ea8e`).
Версия поднята до **2.58.354**; развёрнутая история 2.58.353 hotfix и
2.58.352/2.58.351 сохранена в CHANGELOG и комментарии версии. Production
deploy/restart/writes, `plans/workflow.db` и очередь не изменялись; `AGENTS.md`
в этой задаче не изменялся (канонический Law 14 уже входит в базу).

| | |
|---|---|
| Base branch HEAD | `b298047d296e0b82c4c42266c4f85e1f3895f298` |
| Product candidate (review-fix) | **`fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2`** |
| Integration merge commit | `05ddaf5ea6d2eb276c28f85896b03751762a6e82` |
| Merge parents | `b298047d296e0b82c4c42266c4f85e1f3895f298`, `3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3` |
| Source hotfix branch | `release/2.58.353-p0-moderation-hotfix` |
| Source hotfix product | **`3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3`** |
| Source hotfix branch tip (evidence/REVIEW) | `f2d4de00c37601e3b377f6077b4b9ad0e5d034ea` |
| Release branch | `release/2.58.354-lp` |
| APP_VERSION | **2.58.354** |
| Current production baseline | 2.58.353 — moderation durable hotfix (продукт `3962dfa1b`, ref `61a764dac`) на 2.58.352; 2.58.351 — более ранняя история P0 recovery |
| Schema | global `PRAGMA user_version` **65** (additive `mca_incidents.job_evidence_json`), additive shop schema **56** |
| Prompt identity | `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, `shop-moderation-intent-10`, `shop-moderation-edit-intent-06`; prompt audit **405 / 96 / 94 / 2 / 0** |
| Rollback | откат только кода на текущую production-базу 2.58.353 (продукт `3962dfa1b`, ref `61a764dac`, на 2.58.352) после остановки писателей безопасен по схеме, так как аддитивная v65 игнорируется старым 2.58.353 кодом (он не читает `mca_incidents.job_evidence_json` и additive shop-объекты); БД поверх принятых голосов/заказов не восстанавливать, состояние голосований/модерации без forward-fix не откатывать — использовать forward-fix; 2.58.351 остаётся только более ранней историей |

## Интеграция и разрешение конфликтов

Сохранены обе линии: полный combined LP-релиз (универсальные поручения/
агентность/область/медиа/события/параметры/self-code/residual limits,
shop checkout lifecycle/UX и активные услуги, T01 durable `closes_at`,
prompt library inheritance/checkup и F01 `operation_id`/HTTP 409, P0D
`CHAT_ERROR_PHRASES` + Law 14 + технические фиксы, sound fail-closed vote
reconciliation с durable spool/fsync и update gate, self-close `durable_capture`
и terminal outcome consistency, memory cap OFF при выключенных бюджетах,
backup single-copy/watchdog/vision/dream/model-latency/checkup-tools/sqlite,
схема v65 + shop 56) **и** полный moderation hotfix (универсальное
подтверждение фактического `getChatMember` на общей границе исполнения для
всех ограничений/обратных действий, отсутствующая цель как авторизованное
deferred-обязательство в существующих `action_directives`/`obligation_effects`/
`DirectiveRunner`, join handlers `chat_member`/`chat_join_request`/
`new_chat_members` и роутер раньше presence, missed-join reconciliation,
ограниченные окна длинных finite-сроков/владение renewal/дедупликация
событий/каноническая идентичность обязательства, kick по фактическому
отсутствию, честные сообщения о deferred/unconfirmed, аудируемое
восстановление API/CLI со строго read-only `--dry-run` и сохранением
исходного конечного срока, без production ID в коде).

Двойной перенос self-close/outcome разрешён в пользу уже принятого combined
исправления `2da21ea8e` (hotfix переносил тот же источник): конфликтные
участки `services/shop_vote_lifecycle.py` и vote-хендлеров сохранили
combined `_store_write`/`run_async`, sqlite write gate и self-close/outcome
логику, поверх которых применены уникальные hotfix-изменения модерации.
Новый `_finish_moderation_deferred` переведён на combined `_store_write`,
чтобы запись голосования не блокировала event loop. В store-конструкторах
объединены hotfix `read_only=True` (URI `mode=ro&immutable=1`, `PRAGMA
query_only=ON`, без `ensure_schema`/WAL/сайдкаров) и combined sqlite write
gate/off-loop изменения. Полный список конфликтов и разрешений — `CONFLICTS.md`.

## Версия и документация

- `config/settings.py`: `APP_VERSION` `2.58.353` → **`2.58.354`**, комментарий
  обновлён под combined 2.58.354 + интегрированный moderation hotfix;
  сохранены исторические Prior-записи deployed 2.58.353 hotfix, 2.58.352 и
  2.58.351.
- `CHANGELOG.md`: добавлена запись `2.58.354` (LP-срезы, T01/F01/P0D+Law14,
  vote fail-closed/selfclose, memory cap OFF, moderation hotfix universal
  absent-target/deferred/ban confirmation/restoration/truthful messages,
  схема v65/shop56, factory `1ade908a92cc`, rollback/forward и отложенные
  live); запись `2.58.353` сохранена как deployed moderation hotfix,
  `2.58.352`/`2.58.351` — как история hotfix/P0.
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION 2.58.354`.
- `README.md`: текущая версия в двух местах — `2.58.354` (16.12.2026);
  добавлено описание deferred-модерации отсутствующего участника, сохранено
  combined описание магазина/активных услуг.
- `docs/prompt-versioning-contract.md` и `tests/test_evol018_prompt_audit.py`:
  пин аудита `402→405` из-за трёх новых non-prompt модулей hotfix
  (`handlers/moderation_join.py`, `services/moderation_deferred.py`,
  `services/moderation_restoration.py`); категории `96/94/2/0` и fingerprint
  `1ade908a92cc` не изменились.
- Финальные evidence/REVIEW и логи hotfix-ветки приведены к tip
  `f2d4de00c` (`evidence/p0-moderation-durable-hotfix-01/REVIEW.md` и др.);
  продуктовая часть соответствует `3962dfa1b`.

## Исправления по ревью NEEDS_FIXES

- `services/shop_vote_lifecycle.py`: `_finish_moderation_deferred` переведён на
  `await asyncio.to_thread(self._complete_delivery, vote, f"deferred:{directive_id}")`,
  как applied/personality/recovery пути. Sync запись заказа/ledger через
  write gate больше не блокирует event loop в deferred/join/recovery.
  Добавлен регрессионный тест
  `test_deferred_completion_offloads_blocking_write_off_event_loop`
  (проверяет worker-thread и тики event loop во время блокирующей записи;
  до исправления падает).
- Rollback/forward-заметки в `CHANGELOG.md`, `config/settings.py`, этом
  README и `identity.json` исправлены на фактическую production-базу
  **2.58.353 moderation durable hotfix (продукт `3962dfa1b`, ref `61a764dac`,
  на 2.58.352)**; 2.58.351 оставлен только более ранней историей. Схема v65
  аддитивна и игнорируется старым 2.58.353 кодом; БД поверх принятых
  голосов/заказов не восстанавливать, состояние голосований/модерации без
  forward-fix не откатывать.

## Проверки

Кратко; команды/результаты/логи — `TESTS.md` и `checks/`.

- version contract / import / schema / factory smoke (review-fix): **2.58.354,
  migration_max 65, incident_job_evidence 65, shop schema 56, factory
  1ade908a92cc, seal_integrity {}, IMPORT_OK**; CLI `--help` exit 0;
  `node --check web/app.js` OK; `git diff --check` exit 0.
- prompt audit/pin (review-fix): **12 passed**; **405/96/94/2/0**.
- hotfix focused (review-fix): **32 passed** (включая новый regression test off-loop deferred delivery); affected vote/lifecycle suite: **160 passed**; hotfix targeted (17 файлов): **497 passed** на integration candidate `05ddaf5ea` (незатронутые review-fix пути; сохранённый лог).
- vote integrity/selfclose/T01: **35 passed**; vote broad: **290 passed**;
  memory/LP integration/residual: **23 passed**.
- P0D focused clean: **645 passed**; F01 prompt/checkup clean: **328 passed**;
  combined LP slices: **295 passed**.
- F8 registry: **20 passed, 9 failed** — те же pre-existing/base-identical
  расхождения 2.58.353; meta-provenance проходит; merge не менял артефакты
  каталога.
- raw combined P0D/F01 логи с известными base-identical падениями сохранены
  отдельно (`*-with-base-known.txt`); новых кандидат-специфичных падений нет.
- `compileall` exit 0.

## Пробелы и отложенные пункты

См. `GAPS.md`. Production deploy/restart/writes и реальные Telegram/Stars/
провайдеры не выполнялись; combined rendered visual acceptance остаётся
обязательным отдельным гейтом до production deploy; живое состояние бана/
guard/восстановления после production-действий и фактический исход активного
production P0-голосования — отдельные follow-up; production backup adopt/
cleanup — отдельный штатный шаг; `plans/workflow.db` не изменялся;
независимое ревью и deploy остаются отдельными шагами.
