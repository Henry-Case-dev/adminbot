# SHOP-UNIVERSAL-ACCEPT-FINAL-353 — финальная независимая проверка combined release candidate 2.58.353

- **Задача:** SHOP-UNIVERSAL-ACCEPT-FINAL-353 (non-author acceptance executor).
- **Точный продуктовый кандидат:** `7eecf71820609f7858388f5bc44c37f8c6405b0c`
  (tree `76e70e9901625b02a0bcf4b5dc9935a7403e8926`), версия **2.58.353**,
  schema global `user_version 65`, shop schema **56**, factory set
  `1ade908a92cc`, `seal_integrity {}`, audit **402/96/94/2/0**.
- **База combined 2.58.352:** `905eb294deb0429d3cd2e006e5295bd330484021`
  (tree `5b58214a23afcc859b9aff5f50c1f8960d8a4674`, содержит T01/F01/P0D/Law14).
- **Worktree / branch:** `SHOP-UNIVERSAL-ACCEPT-FINAL-353` /
  `evidence/shop-universal-accept-final-353`; база evidence
  `4588a4de65f1499cff5cfd12436f64eacac13ae8`. Продуктовый diff vs `7eecf718`
  вне `evidence/` пуст; этот evidence-коммит добавляет только
  `evidence/shop-universal-accept-final-353/**`.
- **Роль:** независимый executor; продуктовый код, тесты, версия, AGENTS,
  workflow и production не изменялись; workflow-задача не отмечалась;
  финального одобрения нет.

## Итоги exact-candidate проверок

| Слой | Результат | Raw |
|---|---|---|
| `run_combined_seams.py` | **93/93 PASS** (5 секций) | `checks/combined-seams.json/.log` |
| `run_deterministic_acceptance.py` | **150/150 PASS** (4 секции) | `checks/deterministic-acceptance.json/.log` |
| Independent F-01 HTTP/api reload-conflict probe | **17/17 PASS** | `checks/f01-http-probe.json/.log` |
| P0 vote integrity (incl production-shape fail-closed no effect/ban, spool/gate) | **24 passed** | `checks/vote-integrity-24.log`, `checks/vote-integrity-tests.txt` |
| T01 active-vote deadline focused | **4 passed** | `checks/t01-focused.log` |
| P0D direct/Law14 focused (`test_p0d_reply_duplication_quality`, `test_direct_chat`, prompts/speech, phrases, RLR) | **316 passed** | `checks/p0d-focused.log` |
| Law14 specific (author pool/identical phrase/error pool/P0D population) | **10 passed** | `checks/law14-focused.log` |
| F01 prompt focused | **4 passed** | `checks/f01-focused-4.log` |
| F01 prompt/conflict/audit/versioning/readback/migrations/truth suite | **190 passed** | `checks/f01-prompt.log` |
| Vote lifecycle/store/handlers/adaptive/effects/pin-gate/delivery/notification/write-contention/timers/policy/availability/composition/periodic/identity/single-rule/P0AB | **304 passed** | `checks/vote-broad.log` |
| Memory archive cap OFF when budgets disabled | **2 passed** | `checks/memory-cap-2.log` |
| Prompt audit/pin | **12 passed**, counts **402/96/94/2/0** | `checks/prompt-audit.log`, `checks/prompt-audit-counts.txt` |
| Combined schema integration (v65/shop56) | **2 passed** | `checks/schema-integration.log` |
| Version/import smoke | **2.58.353 / declared 2.58.353 / migration 65 / shop 56 / factory 1ade908a92cc / seal {} / IMPORT_OK** | `checks/version-import-smoke.txt` |
| JS targeted (`node --check`, prompt reload/version card/UI state, checkout UX/escape/offer) | **все OK** | `checks/js-targeted.log` |
| `compileall` / `git diff --check` | **exit 0 / exit 0** | `checks/compile-node-diff.log` |
| Live Telegram gateway | **UNAVAILABLE_PLATFORM_BLOCKER**: `gateway_cli --mode local status` → exit 5, `network_unavailable`/`runner_unreachable` | `live/telegram-gateway-status.json` |
| Материальные продуктовые дефекты | **не обнаружены** в выполненном объёме | — |

Падений в выполненных exact-candidate срезах **нет** (0 failed). Ошибочный
локальный запуск Law14-среза с неверным node-id класса сохранён как
`checks/law14-focused-attempt1-nodeid-error.log`, затем выполнен корректный
селектор (`10 passed`). Base-identical перепроверка не потребовалась.

## Проверка изменений кандидата относительно базы `905eb294d`

`git diff --name-status 905eb..7eecf` (`checks/product-diff-vs-base-905eb.txt`):
- поведенческие продуктовые файлы: `bot.py` (durable update dispatcher),
  `handlers/shop_votes.py` (ack gate/native options), `services/shop_votes.py`,
  `services/shop_vote_lifecycle.py` (fail-closed reconciliation),
  `services/telegram_update_gate.py` (new), `services/mca_experience_jobs.py`
  (memory archive cap OFF when budgets disabled);
- `config/settings.py` (APP_VERSION 2.58.353), README/CHANGELOG,
  `docs/prompt-versioning-contract.md`, meta registry, tests, evidence updates;
- **нет изменений** в `web/` (HTML/CSS/JS), `handlers/shop_panel.py`,
  `services/direct_chat_service.py`, `handlers/direct_chat.py`,
  `services/prompt_registry.py`, `web/api/routes.py`, `web/app.js`;
- промпты не менялись (factory set `1ade908a92cc`, seal `{}`), audit
  `402/96/94/2/0`; +1 non-prompt файл `services/telegram_update_gate.py`.

## F-01 независимое подтверждение на exact candidate

HTTP/API probe (`checks/f01-http-probe.json`, **17/17 PASS**) на реальном
FastAPI app/routes/ConfigCache/ChatParams/prompt registry/journal (внешние
границы PostgreSQL/Telegram initData симулированы):
- V1 save op `op-1` → 200, применён, новая ревизия/событие, hash совпал;
- точный повтор → 200, тот же ответ, без новой ревизии/события;
- reload reuse `op-1` + V2 → **409 `operation_id_conflict`**, `applied=[]`,
  значение/ревизия/токен не изменились, новых записей нет;
- новый page op → 200, V2 применён, новая ревизия rev2, история хранит
  rev1+rev2, global не изменён, другой чат изолирован;
- reopen/restart сохраняет V2+историю; restore V1 сохраняет обе ревизии;
- global reused op с другим payload → 409 без записи.

## Переиспользование real-model и visual evidence

Подробно — `reuse/prior-evidence-equivalence.md`; **новых платных
LLM-вызовов в этой задаче 0**.

- Combined real-model **8/8 кейсов, 71/71 checks** связан с `ddf0d602`
  (`/workspace/adminbot/.evidence-accept-combined/evidence/shop-universal-accept-combined`,
  ветка `evidence/shop-universal-accept-combined@b98775c5`).
- F-01 real-model recheck **2/2 кейса, 10/10 checks** (`f01_prompt_reload_checkup_real`
  **6/6**, `checkup_saved_prompt_real` **4/4**) связан с `d04d56a4`
  (`/workspace/adminbot/.evidence-accept-f01-recheck/evidence/shop-universal-accept-f01-recheck`,
  ветка `evidence/shop-universal-accept-f01-recheck@b2f6c314`).
- Оба кандидата — предки `7eecf718`; с учётом изменений только vote
  integrity / memory cap OFF / T01 display-only / P0D deterministic authorial
  error phrases / version-docs и отсутствия изменений L1/Writer/prompt
  semantic путей, семантика переносится по эквивалентности; F-01 code
  (`web/app.js`, `web/api/routes.py`) и prompt registry не менялись после
  `d04d56a4` (и промпты — после `ddf0d602`), что дополнительно проверено на
  exact `7eecf718` deterministic/pytest/HTTP probe.
- Visual reuse: `lp-combined-visual-accept-01` (Web/MiniApp combined,
  `ddf0d602`), `lp-combined-f01-visual-recheck-01` (F-01, `d04d56a4`,
  Playwright 921/922 + O-01 pre-existing LOW, Browser Use 241/241),
  `lp-combined-t01-visual-recheck-01` (T01 fixed, `38c24c2a`,
  1974/1974), `lp-combined-p0d-law14-visual-recheck-01` (P0D+Law14 on
  `905eb294d`, 241/241). Web assets не менялись `d04d56a4 → 7eecf718`;
  `direct_chat_service.py`/Telegram surfaces не менялись `905eb294d →
  7eecf718`; vote changes не меняют Telegram copy/keyboards; версия
  обновлена только в docs/settings. Точная визуальная перерисовка на
  `7eecf718` в этом быстром functional-проходе не выполнялась (см. `GAPS.md`).

## Live и границы

Live Telegram недоступен (`network_unavailable`/`runner_unreachable`, exit 5);
live-действия не выполнялись, Stars не тратились, production не изменялся.
Детали и чек-лист — `live/telegram-gateway-status.json`. Остаточные пробелы —
`GAPS.md`; команды — `commands.txt`; состав и суммы — `SHA256SUMS`.
