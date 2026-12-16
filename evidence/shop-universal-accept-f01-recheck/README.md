# SHOP-UNIVERSAL-ACCEPT-F01-RECHECK — независимая перепроверка F-01 на исправленном кандидате

- **Задача:** SHOP-UNIVERSAL-ACCEPT-F01-RECHECK (non-author acceptance executor).
- **Точный исправленный продуктовый кандидат:**
  `d04d56a435767df12dfc498ef97bf93f7f748251`
  (tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`), версия **2.58.352**,
  schema user_version **65**, shop schema **56**, factory set
  `1ade908a92cc`. Отличие от прежнего combined candidate `ddf0d602` по
  продукту — только `web/api/routes.py` и `web/app.js` (+ тесты F-01);
  версия/схема/промпты/AGENTS/workflow не менялись.
- **Worktree/branch:** `SHOP-UNIVERSAL-ACCEPT-F01-RECHECK` /
  `evidence/shop-universal-accept-f01-recheck`; база evidence
  `831a098c507d46acdee2a2367a01e97c7d89fdea`, данный evidence-коммит —
  HEAD ветки (SHA/remote — в handoff). `git diff d04d56a4..HEAD --
  . ':!evidence'` пуст.
- **Роль:** независимый executor; продуктовый код, тесты, версия, AGENTS,
  workflow и production не изменялись; workflow-задача не отмечалась.

| Слой | Результат |
|---|---|
| Combined deterministic harness `run_combined_seams.py` | **93/93 PASS** (5 секций) |
| Reused deterministic harness `run_deterministic_acceptance.py` | **150/150 PASS** (4 секции) |
| Independent F-01 HTTP/API probe (`run_f01_http_probe.py`) | **17/17 PASS** |
| Pytest prompt/API suite (9 файлов) | **359 passed, 1 failed** (base-identical `test_prompt_field_audit`) |
| Pytest checkup suite (6 файлов) | **163 passed, 4 failed** (base-identical) |
| Pytest shop/moderation unaffected (5 файлов) | **280 passed, 0 failed** |
| Pytest итог релевантного объёма | **802 passed, 5 failed**; все 5 воспроизведены на базе `ddf0d602` |
| JS targeted (`prompt_operation_id_reload_test`, PVR/save UI, `node --check`) | **все OK** |
| JS full (`tests/js/*.js`) | candidate **135 passed / 20 failed**; base **132 passed / 22 failed**; candidate-only failures **0** |
| Real-model on VPS isolated exact-candidate copy | **2/2 принятых кейса PASS, 10/10 checks**; 2 LLM-call events в принятой композиции, 3 по всем попыткам; 2 failed-attempt run сохранены |
| Live Telegram | **UNAVAILABLE_PLATFORM_BLOCKER**: `gateway_cli --mode local status` → exit 5, `network_unavailable`/`runner_unreachable` |
| Материальные дефекты | **не обнаружены**; F-01 fix подтверждён независимо |

## Точное доказательство F-01

Корень дефекта: до фикса клиент после reload снова начинал `_opSeq=0` и
отправлял `op-1`, а серверный кеш `_PROMPT_OP_RESULTS` отдавал прежний
успешный HTTP 200 без сверки payload — V2 молча не сохранялся. Исправление:
клиентский per-page nonce в `makeOperationId(prefix, seq)` + серверный
fingerprint/`operation_id_conflict` 409 и in-flight reservation.

Независимый HTTP/API probe (реальный FastAPI app/routes/ConfigCache/
ChatParams/prompt registry/journal; внешняя PostgreSQL-граница и Telegram
initData симулированы) — **17/17 PASS** (`checks/f01-http-probe.json`):

1. chat prompt `prompts.checkup_system_prompt` V1 с `operation_id="op-1"` →
   200, применён, 1 ревизия/событие, hash совпадает.
2. Точный повтор того же payload/op id → 200, **тот же ответ**, тот же
   optimistic-токен, без новой ревизии/события (idempotent retry).
3. Симуляция reload: тот же `op-1` с V2 и свежим токеном → **409
   `operation_id_conflict`**, `applied=[]`; значение осталось V1, ревизия
   та же, токен не изменился, новых ревизий/событий нет — **никакого
   молчаливого успеха/записи**.
4. Новый page operation id → 200, применён V2, создана новая ревизия rev2,
   hash V2 совпал; история сохраняет rev1 и rev2; global слой не изменён;
   другой чат изолирован.
5. Повторное открытие/рестарт поверх тех же хранилищ сохраняет V2 и обе
   ревизии; восстановление исторической V1 через `/api/prompts/{key}/activate`
   применяет локальную V1 и сохраняет в истории обе ревизии.
6. Для global слоя тот же op с другим payload также даёт 409
   `operation_id_conflict`; значение остаётся V2, chat override V1 не
   перезаписан глобальным изменением.

Дополнительно на exact candidate прошли новые/focused pytest тесты
`tests/test_pvr_backend_state.py`, `tests/test_prompt_library_inheritance_01.py`
(включая `test_save_after_reload_conflict_same_op_and_applies_with_new_op`,
`test_api_config_reused_operation_id_with_changed_payload_conflicts`,
`test_prompt_operation_cache_reservation_is_payload_bound`,
`test_api_config_save_is_idempotent_by_operation_id`) и
`tests/js/prompt_operation_id_reload_test.js`.

## Real-model на VPS

Выполнено на VPS `192.255.209.205` в изолированной git-archive копии exact
candidate `/tmp/sua-f01-recheck-20261216/cand` с production venv python;
production worktree/service/DB не менялись, credentials модели читались
read-only внутри процесса из `/var/www/admin_bot/.env` (не печатались); все
временные файлы VPS/контейнера удалены после переноса результатов. Модель:
`nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored` (в логах
прогона настроенные primary/reserve legs отвечали auth-ошибкой и происходил
fallback на этот настроенный nano-gpt маршрут).

- **`f01_prompt_reload_checkup_real` — PASS 6/6** (attempt3, 1 LLM call):
  реальный HTTP V1 save → retry idempotent → reused op+V2 → 409
  `operation_id_conflict` без записи → новый op применяет V2; затем реальный
  `CheckupService` получает system, начинающийся с сохранённого V2
  (`prompt_source=chat`, `prompt_layer=chat`, hash совпал, `withheld=false`),
  и реальная модель отвечает с требуемым маркером
  `F01_REAL_RELOAD_V2_OK` (362 символа). Это доказывает, что сохранённый после
  reload промпт реально управляет system/model ответом, а конфликт не
  выдаётся за сохранение.
- **`checkup_saved_prompt_real` — PASS 4/4** (attempt1, 1 LLM call): эффективная
  сохранённая глобальная редакция checkup (2728 символов ≠ factory 3462)
  разрешена как `global`, реальный system начинается с неё дословно,
  telemetry/hash совпали, ответ содержательный.
- Сохранённые failed attempts:
  - attempt1: F-01-кейс ERROR до LLM-вызова (`Directory 'web' does not exist`
    — harness вызвал `create_app` не из корня продукта); checkup case PASS 4/4
    в том же запуске; harness cwd исправлен.
  - attempt2: F-01-кейс FAIL 4/6 — harness сохранил prompt под ключом
    `prompts.summary_narrator_system_prompt`, тогда как `CheckupService`
    читает `prompts.checkup_system_prompt`; все 4 HTTP F-01 проверки прошли;
    ключ harness исправлен, attempt3 PASS.
- Сводка/идентичность: `real-model/acceptance-summary.json`,
  `real-model/identity.json`, raw outputs — `real-model/attempts/`.

## Regression scope и честные base-identical падения

- Combined deterministic harnesses (93 + 150) подтверждают неизменность
  universal tasks/media/params/scope/prompt/checkup/checkout/shop/P0/self-code/
  residual/backup путей на exact new candidate.
- Pytest prompt/API + checkup + shop/moderation: **802 passed, 5 failed**; все
  5 падений (`test_prompt_field_audit` 1, `TestB1PromptTelemetry` 3,
  `test_p0_checkup_core_contract` migration 1) воспроизведены идентично на
  base `ddf0d602` (`checks/base-identical-failures.log`), не связаны с F-01.
- JS targeted: `node --check web/app.js`, новый
  `tests/js/prompt_operation_id_reload_test.js` и затронутые save/PVR UI тесты
  — все OK. Full JS: candidate 135/20, base 132/22 (на base отсутствует новый
  тест; все 20 candidate-падений входят в base-список; 2 дополнительных
  base-падения `evol032_health_glass_test.js`, `evol_glass_seam_test.js` на
  candidate проходят) — candidate-only падений 0.
- Visual/live: combined rendered visual и официальный Telegram client не
  проверялись этим функциональным executor; live gateway недоступен.

## Доказательства

- `checks/`: combined/deterministic JSON+logs, `f01-http-probe.json/.log`,
  pytest logs, base-identical log, JS targeted/full JSON, version smoke.
- `real-model/`: identity, acceptance-summary, attempts (3 runs).
- `reuse/prior-evidence-equivalence.md`: границы переиспользования прежнего
  combined evidence.
- `live/telegram-gateway-status.json`: статус и чек-лист live.
- `GAPS.md`: остаточные пробелы; `commands.txt`: команды; `SHA256SUMS`:
  контрольные суммы пакета.
