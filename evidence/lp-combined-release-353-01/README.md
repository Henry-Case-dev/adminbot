# LP-COMBINED-RELEASE-353-01 — combined release 2.58.353

Release-ветка `release/2.58.353-lp` от базы
`905eb294deb0429d3cd2e006e5295bd330484021` (combined 2.58.352 candidate
с T01/P0D/F01/Law14). Поверх базы добавлены cherry-pick продуктовых
исправлений vote-integrity и memory archive cap, версия поднята до
**2.58.353**; история deployed 2.58.351 и срочного hotfix 2.58.352 сохранена
в CHANGELOG. Production deploy/restart/writes, `AGENTS.md` (кроме уже
входящего в базу канонического Law 14) и `plans/workflow.db` не изменялись.

| | |
|---|---|
| Base | `905eb294deb0429d3cd2e006e5295bd330484021` |
| Product candidate | **`7eecf71820609f7858388f5bc44c37f8c6405b0c`** |
| Release branch | `release/2.58.353-lp` |
| APP_VERSION | **2.58.353** |
| Previous deployed | 2.58.351 (2.58.352 — отдельный urgent vote-integrity hotfix) |
| Schema | global `PRAGMA user_version` **65** (additive `mca_incidents.job_evidence_json`), additive shop schema **56** |
| Prompt identity | `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, `shop-moderation-intent-10`, `shop-moderation-edit-intent-06`; audit categories **401→402 files / 96 / 94 / 2 / 0** (новый non-prompt `services/telegram_update_gate.py`) |
| Rollback | code-only на 2.58.351 после остановки писателей безопасен по схеме (старый код не читает nullable `job_evidence_json` и additive shop-объекты); БД поверх принятых голосов/заказов не откатывать, голосования без vote-integrity фикса — forward-fix |

## Cherry-pick и конфликты

Источник: ветка `fix/p0-vote-integrity` (Review READY по полной runtime
ветке, product fix commit `0309a8eb4`). Взяты продуктовые коммиты:

- `83e108c15` — cherry-pick `2057d771e` (prerequisite родитель `0309a8eb4`;
  эквивалент критического hotfix-коммита `86826958a`): сохранение native
  `Poll.options`/`native_total` в closed-снимке и spool, write-ahead spool
  файла+каталог fsync, polling acknowledgement gate
  (`services/telegram_update_gate.py`), durable запись/повтор `poll_answer` и
  `poll`. **Причина включения:** без этого коммита `0309a8eb4` и его тесты
  неполны (нет `native_options`, spool/gate и `record_poll_closed` сигнатуры).
- `e7665a089` — cherry-pick `0309a8eb4`: sound fail-closed adversarial
  reconciliation после любого native/durable расхождения; строгий мажоритет:
  положительный native yes → `VOTE_FAILED incomplete_ballots` без эффекта/бана
  и с refund-attention, native yes=0 → надёжный `VOTE_REJECTED` без выдуманных
  чисел; legacy quorum/threshold mismatch и malformed native данные fail
  closed; точное совпадение — обычный проверенный tally.
- `0dd0a4bc2` — cherry-pick `9553a07ea`: при `flags.budgets_enabled=false`
  снят `memory.experience_archive_per_run_max` и historical semantic history
  cap (дренирование доступных строк), при ON ограничение сохранено.

Evidence-коммиты (`dc787b5eb`, `e19173f01`, `5215b5f3e`) не брались.
Hotfix-код `c943afe93` проверен на точную runtime-эквивалентность:
`services/shop_vote_lifecycle.py`, `services/telegram_update_gate.py` и
`tests/test_p0_vote_integrity_audit_01.py` совпадают с hotfix-версией по
vote-логике; в `shop_vote_lifecycle.py` относительно `c943afe93` только
combined off-loop `_store_write`/`asyncio.to_thread` изменения, в
`handlers/shop_votes.py` и `services/shop_votes.py` сохранены combined
`run_async`, `sqlite_write_gate`, T01 `latest_for_orders` и TTL/UX изменения.

Конфликты cherry-pick:

- `83e108c15` (`2057d771e`): единственный конфликт — `handlers/shop_votes.py`.
  Разрешён объединением combined `run_async` dispatch (vote store off event
  loop) с hotfix `event_update`/`update_gate.confirm` и извлечением
  `native_options` из `Poll.options` с передачей в kwargs
  `record_poll_closed`.
- `services/shop_votes.py` и `services/shop_vote_lifecycle.py` auto-merged;
  проверены/hunk-сверены с `c943afe93`, combined T01/write-gate/off-loop
  изменения сохранены.
- `0dd0a4bc2` (`9553a07ea`): без конфликтов.
- `e7665a089` (`0309a8eb4`): без конфликтов.

## Версия и документация

- `config/settings.py`: `APP_VERSION` `2.58.352` → **`2.58.353`**; комментарий
  обновлён под combined 2.58.353 (универсальные поручения, магазин/T01,
  промпты/F01, P0D/Law14, sound vote reconciliation, memory cap OFF, v65/shop56,
  prompt identity, rollback/forward, отложенные live-проверки); historical
  Prior 2.58.352 hotfix добавлен с корректной fail-closed формулировкой,
  исторический Prior 2.58.351 сохранён с исправлением устаревшей формулировки
  про нейтральный fallback.
- `CHANGELOG.md`: добавлена запись `2.58.353` со всеми перечисленными
  combined-изменениями (universal/agency/scope/media/events/params/self-code/
  residual, shop checkout lifecycle/UX/active services/T01, prompt library
  inheritance/checkup/F01, P0D+Law14, vote integrity, memory cap OFF,
  backup/watchdog/vision/dream/latency/checkup-tools/sqlite, схема v65+shop56,
  factory `1ade908a92cc`, rollback/forward, deferred live); `2.58.352` сохранён
  как исторический hotfix с исправленной fail-closed формулировкой вместо
  устаревшей worst/best; `2.58.351` сохранён как deployed history.
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION 2.58.353`.
- `README.md`: текущая версия в двух местах — `2.58.353` (16.12.2026).
- `docs/prompt-versioning-contract.md` и `tests/test_evol018_prompt_audit.py`:
  пин числа файлов под аудитом `401→402` из-за нового non-prompt
  `services/telegram_update_gate.py`; категории `96/94/2/0` и fingerprint
  `1ade908a92cc` не изменились. Содержательные проверки не ослаблялись.
- `evidence/lp-combined-integration-01/{README,identity.json,SHA256SUMS}` и
  `evidence/lp-combined-release-01/{README,identity.json,TESTS.md,SHA256SUMS}`:
  ссылки обновлены на `release/2.58.353-lp` и `evidence/lp-combined-release-353-01/`;
  исторический пакет 2.58.352 помечен superseded с сохранением исходных проверок.
- `tests/test_p0_vote_integrity_audit_01.py`: обновлён docstring под sound
  fail-closed контракт (assertions не менялись в этом коммите, пришли из
  cherry-pick).

## Проверки

Кратко; подробные логи — `TESTS.md` и `checks/`.

- version contract / import smoke: **APP_VERSION 2.58.353, declared 2.58.353, migration_max 65, shop_schema 56, factory_set 1ade908a92cc, seal_integrity {}, OK**.
- prompt audit/pin: **12 passed**; фактические цифры `402 files / 96 candidates / 94 closed / 2 allowlist / 0 outside` (prompt set unchanged, +1 non-prompt module).
- vote P0 integrity tests: **24 passed**; memory cap: **2 passed**; vote broad: **257 passed**.
- T01 active deadline: **4 passed focused**, **611 passed broad**.
- P0D focused: **417 passed**.
- F01 prompt: **190 passed**; JS reload/version card/shop lifecycle markers OK; `node --check` OK.
- combined slices (LP combined/residual/checkup tools/dream/vision/watchdog/latency/backup/sqlite/stress): **129 passed**.
- F8 registry: **20 passed, 9 failed** — все 9 base-identical на базе `905eb294d` (`checks/f8-base-identical.txt`), meta-provenance test проходит.
- `compileall` и `git diff --check`: exit 0.

## Пробелы и отложенные пункты

См. `GAPS.md`. Production deploy/restart/writes и реальные Telegram/Stars/
провайдеры не выполнялись; combined rendered visual acceptance остаётся
обязательным до production deploy; фактический исход активного production
P0-голосования — отдельный follow-up; production backup adopt/cleanup —
отдельный штатный шаг; `plans/workflow.db` не изменялся.
