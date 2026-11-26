# SELF-DIAG-01 — пост-деплойная приёмка на выложенном SHA (`SP-DIAG-PD2`), 2026-11-26

Read-only прогон по плану `evidence/next-increment-plan-2026-11-26.md`
(sha256 `49c6b850a4590e94df3515dc1cb7bf6889dad16957361027e4515a14881e214d`).
Ни продуктовых правок, ни записей в БД, ни деплоя, ни рестарта, ни правок карты/очереди.

- **Кандидат (фактически выложен):** `b5bb71c7a6e89bbf13de88b6f013725dcf633563` (2.58.252)
- **Предыдущий:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` (2.58.251)
- **Привязка карты всё ещё:** `d20a7f73…` / 2.58.199 (не менялась)
- **Роль/сессия исполнителя:** DevOps subagent, `ses_de8e0217fffeg6YY4LV1xNEEjO`
- **Время срезов (UTC):** identity/API `2026-11-26T09:30:42Z`, роль-матрица/prompt/секреты `2026-11-26T09:38:42Z`
- **Host-дисциплина:** 6 коротких SSH-сеансов (recon 2 — первый упал на опечатке в `%`-форматировании,
  main, run2, проверка `/var/tmp`, очистка остатка), все под `timeout`, без поллеров; после проверки
  найден и удалён один остаток `/var/tmp/sd2-main.json` → повторная проверка `TMP_CLEAN`;
  свободно 50.1 GB, тяжёлых операций нет.

## 1. Машинный блок вердиктов

```json
{
 "schema": 1,
 "pass": "SP-DIAG-PD2",
 "candidate_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
 "previous_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
 "deployed_version": "2.58.252",
 "captured_utc": "2026-11-26T09:38:42Z",
 "identity": {
  "manifest_equals_head": true,
  "checkout_dirty_tracked": "",
  "healthz_local": "{\"status\":\"ok\",\"version\":\"2.58.252\"}",
  "healthz_public": "{\"status\":\"ok\",\"version\":\"2.58.252\"}",
  "carrier_files_matched": 21,
  "carrier_files_total": 21
 },
 "rows": [
  {
   "id": "SD1-AC-21",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "ast-audit.json: DENIED_ARGUMENT_KEYS = frozenset(21 keys), superset of the required set (missing=[]); AST of services/source_reader.py (sha256 84359cc3659c…), diagnostic_collector, evidence_bundle, runtime_probes, handlers/checkup: 0 forbidden imports, 0 shell/eval/exec calls; grep shell=True 0, sqlite3.connect 0; tests-precise.json: 10 dangerous-argument cases + unknown/mistyped rejected, 16 passed",
   "proof_refs": [
    "ast-audit.json",
    "tests-precise.json"
   ]
  },
  {
   "id": "SD1-GRAL-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "inventory on the deployed tree: exactly 1 DiagnosticCollector (services/diagnostic_collector.py:134), 1 ToolRouter class (services/tool_router.py:2210), collect_for_checkup defined once and called only on that class (tool_router.py:6603, handlers/checkup.py:212), 0 telemetry/time-series tables, 0 intent-phrase dictionaries, shell=True 0, no new agent/orchestrator (only the pre-existing OrchestratorBudget dataclass in services/direct_execution.py:232)",
   "proof_refs": [
    "ast-audit.json"
   ]
  },
  {
   "id": "SD1-GRAL-04",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "/api/config from the live process: flags.checkup_enabled=true, source=global, updated_at 2026-09-10 (the owner's saved decision is not reset); config/settings.py:533 CHECKUP_ENABLED default True; module_registry.py:615 master_param; module state desired=true, effective_runtime=true, emergency_block=false, pending_restart=false; non-admin /api/access/diagnostic_policy -> 403 body and /api/status/self-diagnosis never 500",
   "proof_refs": [
    "api-matrix.json",
    "prompt.json"
   ]
  },
  {
   "id": "SD1-D6-03",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "prompt.json: 4 revisions for prompts.checkup_system_prompt, newest created_at 2026-11-17T10:20:58.239941+00:00, 0 created after the deploy; active rev:5430d85134ed sha256_12=258b12daf94a (4596 chars) equals the effective global value; the owner chat keeps its own saved override (sha12 31d175065461, 12469 chars, source=chat); API factory fac:3140bb364044 equals the locally computed sha256 of checkup_prompts.CHECKUP_SYSTEM_PROMPT; factory_set_fingerprint 10efa51a8dae equals the 2.58.251 deploy evidence; services/checkup_prompts.py blob baf9f0828 is identical at 2.58.251 and 2.58.252",
   "proof_refs": [
    "prompt.json",
    "payload-redacted.json"
   ]
  },
  {
   "id": "SD1-D6-07",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "payload-redacted.json self_diagnosis: runtime (pid 437495, started_at, deployed_sha, identity_source), resources (psutil CPU/RAM/disk/process), jobs (tasks/archive/lock), sources[] (declared/configured), code_check provider=github source_read_enabled=true; commit metadata: deploy_identity.recent_commits(ROOT, limit=2) -> code=ok, basis deployed_sha, 2 commits, 0.006 s, limit=9 clamped to 5. A live checkup invocation was NOT triggered (0 checkup_triggered in the 24h window) — see index §10",
   "proof_refs": [
    "payload-redacted.json"
   ]
  },
  {
   "id": "SD1-D4-09",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "live bounded call deploy_identity.recent_commits(ROOT, limit=2) -> code=ok, commits[] with sha/committed_at/subject/deployed, basis kind=deployed_sha, elapsed 0.006 s; limit=9 returns 5 (clamp); only git log --max-count, no tree/diff fetched",
   "proof_refs": [
    "payload-redacted.json",
    "ast-audit.json"
   ]
  },
  {
   "id": "SD1-EVD-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "one collector: 1 class DiagnosticCollector; collect_for_checkup defined once (diagnostic_collector.py:770) and used by both the tool loop (tool_router.py:6603) and the explicit checkup (handlers/checkup.py:212); handlers/checkup.py passes the ToolRouter's collector via DI (lines 68/105); the 305-test run includes test_uses_shared_collector_and_keeps_report",
   "proof_refs": [
    "ast-audit.json",
    "tests-305.log"
   ]
  },
  {
   "id": "SD1-D7-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "tests-precise.json: test_tool_result_never_leaks_secret, test_every_credential_source_value_is_redacted, test_incomplete_secret_sources_block_raw_tool_result_and_final, test_checkup_report_redacts_secrets — all passed on the deployed bytes; secret-scan.json: authoritative snapshot complete=true, 22 credential values, 0 hits in /api/status/self-diagnosis and /api/access/diagnostic_policy, positive control detected, near-miss not detected, sanitizer pattern control redacts openai_like_key",
   "proof_refs": [
    "tests-precise.json",
    "secret-scan.json"
   ]
  },
  {
   "id": "SD1-D7-04",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "tests-305.log (305 passed on the exact git archive of the deployed SHA); independent review artifacts present (evidence/final/review-final-454727ed.md sha256 03e32129…, review-final-fixes-dae6ffea.md); production checks are this pass",
   "proof_refs": [
    "tests-305.log"
   ]
  },
  {
   "id": "SD1-D7-05",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "deploy-2.58.252.md §8/§11 hygiene (TMP_CLEAN, transient unit collected, 0 stray processes); this pass removed its server temp files in the same SSH command and kept local scratch outside the repo; no agent temp files remain on production",
   "proof_refs": [
    "identity.txt"
   ]
  },
  {
   "id": "SD1-D7-06",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "plans/workflow_state.md carries the owner-facing fields (Task, Last completed, Production 2.58.252, Acceptance done/total, Next unlocks); deploy-2.58.252.md §12 lists what stayed unverified — reference-based, not a retelling",
   "proof_refs": [
    "identity.txt"
   ]
  },
  {
   "id": "SD1-D2-32",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "ui-render.json + access-diag-1440.png/390.png: 9 categories with data class and source («по классу данных»), role toggles (Участник / Админ этого чата / Владелец бота (неявно)), actions Просмотр/Запуск/Правка, hard-rules text for prompts, 48 toggles, 0 console errors; /api/access/diagnostic_policy admin 200 (6124 B with roles, actions, secret_policy, effective_state), moderator 403 «доступ только для global admin»",
   "proof_refs": [
    "ui-render.json",
    "api-matrix.json",
    "access-diag-1440.png",
    "access-diag-390.png"
   ]
  },
  {
   "id": "SD1-AMX-01",
   "verdict": "VERIFIED_CANDIDATE",
   "proof": "the subsection lives in the existing «Доступы» section (web/index.html data-self-diag-access, v-if=isGlobalAdmin) and renders read-only from the existing /api/access/diagnostic_policy*; capabilities come from services/diagnostic_policy.CAPABILITIES (9), role domain from services/access.DIAG_ROLE_DOMAIN; no second ACL surface (matrix built by access.chat_param_matrix / effective_matrix)",
   "proof_refs": [
    "ui-render.json",
    "access-diag-1440.png"
   ]
  },
  {
   "id": "SD1-D6-12",
   "verdict": "NOT_SATISFIED",
   "proof": "all elements except uptime verified: runtime type python, PID 437495, deployed_sha == checkout_sha == b5bb71c7a…, log backend github / source read enabled / repo Henry-Case-dev/adminbot, CPU/RAM/disk/queue, 26 source rows, missing_evidence.count 26, analytics with honest nulls; BUT uptime renders «—» because /api/status/self-diagnosis returns runtime.uptime_seconds=null",
   "missing_precondition": "product defect F-PD2-1b: web/api/routes.py:4617-4620 subtracts datetime from status.started_at, which is an ISO string (services/status_service.py:76/87); TypeError -> uptime_seconds=None. /api/status itself returns uptime 2496.1 s",
   "proof_refs": [
    "payload-redacted.json",
    "status-card-1440.png",
    "status-card-390.png"
   ]
  },
  {
   "id": "SD1-AC-11",
   "verdict": "NOT_SATISFIED",
   "proof": "denial legs verified: no initData -> 401 «missing init data»; bad hash -> 401 «invalid init data»; expired auth_date (2 days) -> 401 «init data expired»; moderator -> 403 «нет права на историю промпта» on /api/prompts/.../versions and /baseline, 403 «нет доступа к речи» on /api/speech/block/…; chat scope hides prompt keys for moderator and member (0 prompt items). BUT in global scope (no X-Chat-Id) /api/config returns the full effective prompt text to role=user and role=moderator: prompts.checkup_system_prompt 4596 chars, sha256_12 258b12daf94a (the active revision hash), 27 prompt items — identical to what the admin gets",
   "missing_precondition": "product defect F-PD2-1a (pre-existing): web/api/routes.py:723-728 masks only spec.secret keys in the global branch and applies access.can_view_param only when chat_id is not None (709-722). The same code exists at ffdc6eadf and d20a7f73, so this is not a 2.58.252 regression, but the row's contract «участник никогда не получает prompt content» is violated live",
   "proof_refs": [
    "api-matrix.json"
   ]
  },
  {
   "id": "SD1-AMX-06",
   "verdict": "UNVERIFIABLE",
   "proof": "render legs verified: role/category toggles, effective roles, allow/deny explain via /api/access/diagnostic_policy/explain (role project_owner, verification verified_owner, reason_code allowed_project_owner, plain-language message), hard rules, inheritance note, 48 toggles, mobile 390 render, 0 console errors",
   "missing_precondition": "«изменения сохраняются и применяются к реальным tool calls» needs a PUT/POST write to production settings and «переживают рестарт» needs a service restart; both are out of scope for a read-only pass. Take on the next scheduled restart plus an authorized save/reload check",
   "proof_refs": [
    "ui-render.json",
    "api-matrix.json",
    "access-diag-1440.png"
   ]
  }
 ],
 "rows_verified_candidate": 13,
 "rows_not_satisfied": 2,
 "rows_unverifiable": 1
}
```

## 2. Identity — три источника совпали, без «почти»

| Источник | Значение |
|---|---|
| `.deploy/release.json` (`deployed_sha`) | `b5bb71c7a6e89bbf13de88b6f013725dcf633563`, version `2.58.252`, previous `ffdc6eadf…`, `dirty_tracked=false`, `deployed_at 2026-11-26T08:56:57.258795Z` |
| git HEAD выложенного checkout | `b5bb71c7a6e89bbf13de88b6f013725dcf633563`, tree `5d6fc9634…`, detached, `git status --porcelain -uno` пусто |
| `/healthz` | loopback `200 {"status":"ok","version":"2.58.252"}`; public HTTPS `200`, тот же body |

Дополнительно: 21 из 21 файлов-носителей на диске прода побайтово равны `git archive b5bb71c7a`
(0 mismatches) — то есть аудитировался именно выложенный код, а не локальная копия.
Сервис: `active/running`, `NRestarts=0`, `ExecMainStatus=0`, MainPID 437495, ровно один процесс `bot.py`.

## 3. Тесты на выложенном билде

| Прогон | Результат |
|---|---|
| 7 SELF-DIAG-файлов (`test_diagnostic_policy`, `test_prompt_readback`, `test_checkup_contract`, `test_self_diag_golden`, `test_webapp_access_matrix_read`, `test_deploy_identity`, `test_checkup_handlers`) на точном `git archive` `b5bb71c7a` | **305 passed, 1 warning** (Starlette/httpx deprecation), 34.97 s |
| Целевые строки: 10 dangerous-argument кейсов + unknown/mistyped + 4 секрет-теста + secret-class | **16 passed, 125 deselected** |

## 4. Матрица API (реальный процесс, loopback, подписанный initData)

| Кейс | HTTP | Тело/причина |
|---|---|---|
| `self-diagnosis` без initData | **401** | `{"detail":"missing init data"}` |
| … битый hash | **401** | `{"detail":"invalid init data"}` |
| … просроченный `auth_date` (2 сут) | **401** | `{"detail":"init data expired"}` |
| … admin, свой чат | **200** | `available=true`, 10 461 B |
| … admin, чужой/несуществующий чат | **200** | `available=true` — для владельца чат-срез не ограничивает public-tech снимок (контракт `implicit_owner`), данных чужого чата в payload нет |
| … moderator | **200** | `available=true` — соответствует матрице: `bot_server_state.view_roles=[user,local_admin]` (PUBLIC_TECH) |
| `/api/access/diagnostic_policy` admin / moderator | **200** / **403** | `{"detail":"доступ только для global admin"}` |
| `/api/prompts/prompts.checkup_system_prompt/versions` admin / moderator | **200** / **403** | `{"detail":"нет права на историю промпта"}` |
| `/api/speech/block/factcheck.base.single` admin / moderator | **200** / **403** | `{"detail":"нет доступа к речи"}` |
| `/api/config` без initData | **401** | `{"detail":"missing init data"}` |

Дискриминирующая сила матрицы проверена self-test’ом самого probe (`probe-selftest.json`):
валидный initData парсится aiogram’ом, подделанный hash отвергается, «просроченный» даёт ровно 2.0 суток,
а assertion идентичности ломается при подмене `deployed_sha`.

## 5. Секрет-скан реального диагностического payload

| Проверка | Результат |
|---|---|
| Авторитетный источник значений | `output_projection.known_secret_values()` **внутри выложенного процесса**: `complete=true`, `missing=[]`, 22 значения (в артефакт не пишутся) |
| `/api/status/self-diagnosis` | **0 вхождений** |
| `/api/access/diagnostic_policy` | **0 вхождений** |
| Позитивный контроль | в копию payload вживлено реальное секретное значение → **найдено** (сканер не слепой) |
| Контроль чувствительности | то же значение с двумя изменёнными хвостовыми символами → **не найдено** (нет ложных срабатываний) |
| Контроль паттерн-сантайзера продукта | синтетический `sk-live-…` → `redacted=1`, `kinds=["openai_like_key"]`, текст изменён |

Вторичный скан по значениям `.env` (55 значений) дал совпадения только по непубличным-но-несекретным
настройкам, которые `/api/config` и так публикует (`POSTGRES_USER`, `POSTGRES_DB`, id чатов, базовые URL).
Креденшел-класс — это авторитетный набор выше: 0 попаданий.

## 6. AST/инвентарь выложенного кода

- `DENIED_ARGUMENT_KEYS` = `frozenset` из 21 ключа (`api_key, chat_id, cmd, command, dsn, env, file, filename, host, path, port, query_sql, root, shell, sql, telegram_id, token, unit, unit_override, url, user_id`);
  обязательный набор покрыт полностью (`missing=[]`), «лишних» нет.
- AST по `services/source_reader.py`, `services/diagnostic_collector.py`, `services/evidence_bundle.py`,
  `services/runtime_probes.py`, `handlers/checkup.py`: **0** запрещённых импортов (`subprocess/pty/shlex`),
  **0** вызовов `os.system/os.popen/eval/exec/subprocess.*`; `shell=True` — 0, `sqlite3.connect` — 0.
  В `source_reader` слово `subprocess` встречается только в комментарии-инварианте.
- Один сборщик, один tool-loop, один роутер; новых таблиц телеметрии, словарей интентов,
  второго оркестратора нет.

## 7. Промпт чекапа

| Показатель | Значение |
|---|---|
| Заводской `CHECKUP_SYSTEM_PROMPT` (выложенный код) | 3 462 символа, sha256 `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052` |
| API-baseline (`fac:`) | `fac:3140bb364044` — совпадает с вычисленным |
| `factory_set_fingerprint` | `10efa51a8dae` — как в deploy-evidence 2.58.251 |
| Ревизий у ключа | 4, новейшая `2026-11-17T10:20:58Z`, **после деплоя — 0** |
| Активная ревизия | `rev:5430d85134ed`, sha12 `258b12daf94a`, 4 596 символов, `origin=manual` |
| Effective global / owner-chat | global = активная ручная ревизия (sha12 `258b12daf94a`); chat = отдельный сохранённый override 12 469 символов (sha12 `31d175065461`) |
| Носители | `services/checkup_prompts.py` blob `baf9f0828` — идентичен 2.58.251; `services/prompt_readback.py` blob `e19ac860` (2 строки M1-C), побайтово совпадает с выложенным |

Честная граница: между 2.58.199 и 2.58.202/203 заводской текст чекапа **менялся осознанно**
(`SMART-CORRECTIVE-01 §8.5`, метка `checkup-p0-24-10 → checkup-p0-24-10-mixed-state`), поэтому
«байт-в-байт против 2.58.199» верно только для `prompt_readback.py` и для самого механизма сохранения,
а не для текста завода. Против 2.58.251 текст и носители не менялись, выкладка ревизию не создала.

## 8. UI-рендер (Playwright/Chromium, 1440×900 и 390×844)

Статика — точный `git archive` `b5bb71c7a` (байты равны проду), API — реальные payload’ы, снятые с прода
(только GET). `ui-render.json`, скриншоты `status-*.png`, `status-card-*.png`, `access-diag-*.png`, `access-page-*.png`.

| Проверка | 1440 | 390 |
|---|---|---|
| console errors / page errors / failed requests | **0 / 0 / 0** | **0 / 0 / 0** |
| `deployed_sha` = `b5bb71c7a…` в DOM | да | да |
| PID 437495, runtime `python`, лог-бэкенд `github`, repo | да | да |
| uptime | **«—»** | **«—»** |
| строк источников | **26** (все `не проверялось · декларация`) | 26 |
| «Непроверенных источников: 26 из 26 · последний успешный анализ: —» | да | да |
| матрица «Самодиагностика»: 9 категорий, роли, 3 действия, 48 переключателей, hard rules, «Наследование», форма «Почему разрешено/отказано» | да | да |
| POST/PUT/сохранения, секретные маркеры (`postgresql://`, `Bearer`, `sk-`, `BEGIN PRIVATE`) | нет / нет | нет / нет |

## 9. Найденные дефекты (продуктовые; чинит Builder + независимый Reviewer, не этот проход)

**F-PD2-1 (блокирует `SD1-AC-11`, pre-existing, не регрессия 2.58.252).**
`GET /api/config` **в глобальном слое** (без `X-Chat-Id`) отдаёт полный текст промптов любой
аутентифицированной роли. Код: `web/api/routes.py:723-728` — в глобальной ветке пропускаются только
`spec.secret`-ключи, а `access.can_view_param(matrix)` применяется лишь в чатовой ветке (709-722).
Факт: `role=user` и `role=moderator` получают `prompts.checkup_system_prompt` 4 596 символов,
sha12 `258b12daf94a` = хеш активной ревизии, и 27 `prompts.*`-ключей — то же, что владелец.
Тот же код в `ffdc6eadf` и `d20a7f73`.
При этом сам UI пишет: «Жёсткие правила: текст промптов доступен только администратору этого чата по
явному запросу; участникам он не выдаётся» — то есть наблюдаемое противоречит заявленному контракту.
Приёмка M1-C этот путь не поймала, потому что probe ходил в `/api/config` **с** `X-Chat-Id`
(чат-слой фильтруется матрицей).

**F-PD2-2 (блокирует uptime в `SD1-D6-12`, регрессия в пределах эпика).**
`/api/status/self-diagnosis` всегда отдаёт `runtime.uptime_seconds=null`, поэтому «Обзор» рисует
`uptime: —`. Код: `web/api/routes.py:4617-4620` вычитает `datetime` из `status.started_at`, а там
ISO-строка (`services/status_service.py:76/87`) → `TypeError` → `None` (в `/api/status` uptime считается
корректно: 2 496.1 s). Прямого теста на это поле нет, поэтому 305 зелёных тестов дефект не ловят.

Ни один из дефектов не является следствием выкладки 2.58.252: F-PD2-1 существовал и раньше, F-PD2-2 —
внутри эпика и наблюдался впервые на живом payload.

## 10. Что остаётся `READY_FOR_LIVE` и точная причина

| Строка | Что именно мешает закрыть |
|---|---|
| `SD1-AC-11` | исправить F-PD2-1 (глобальный `/api/config` должен подчиняться матрице/`prompt_text`), затем повторить роль-матрицу; заодно остаются непроверяемыми legs «через tool result/cache/metadata/prompt injection» без LLM-вызова |
| `SD1-D6-12` | исправить F-PD2-2 (тип `started_at`), затем повторный рендер: uptime должен быть числом |
| `SD1-AMX-06` (часть) | запись настроек (PUT/POST) и «переживание рестарта» — нужен штатный рестарт и авторизованное сохранение; в read-only проходе недостижимо |
| `SD1-D6-19`, `SD1-D6-20` | по-прежнему `available=false` в коде (`golden_set_d7`, `no_time_series_store`) — нужен продуктовый срез, не evidence |
| Живые Telegram-строки (`AC-01/02/03/09/10/12/13/14/17/24`, `D6-02/04/06`, `D7-02/03`, `D5-05`, `AMX-08`, `COR-LIVE-TELEGRAM`, `SEM-08`) | нет пользовательской Telegram-сессии у агентов (бот не может писать боту); техническая недоступность |
| `SD1-AMX-06` restart leg + `D6-07` live-checkup | `D6-07` закрыт по критерию плана (payload + bounded commit metadata), но реальный чекап в окне 24 ч не запускался (`checkup_triggered=0`): живой прогон чекапа писал бы `mca_events`, что вне read-only прохода |

## 11. Артефакты (sha256)

| Файл | Байт | sha256 |
|---|---|---|
| `access-diag-1440.png` | 442375 | `82e68e1948f92ba8be107926aaf4b8e8272e6929382f62ce41c791911444bf41` |
| `access-diag-390.png` | 153679 | `594e4ef7550bdd6ef9c896a9070785ba234df0ec2ab3a505f54b4b49c60744e7` |
| `access-page-1440.png` | 396103 | `f643665c4fa8f03b5a8c88f2f61f6359f4dda827545dae8c51f56b6c694ff692` |
| `access-page-390.png` | 177535 | `53bb28cd2973430b2dc6ff331e7570effda46837e6bf92c06bcbc205c0ff82fc` |
| `api-matrix.json` | 15433 | `9323f03e6078a33efcf0bed865778a7fc7f4cf408bf758ee1de8b6ac517f6d47` |
| `ast-audit.json` | 6290 | `fd9267ac5b3f0df0535616a2387f74f9cfea939a6c516eae3b91ca28213a3a59` |
| `identity-compare.json` | 7501 | `16eb0417b26f41d2aa1340a840360d6c7ec4b1a80a41dd2d65c0ae9db7125615` |
| `identity.txt` | 4247 | `ce9af0e85b732d441f39704904556338be1ddf00e2d167931ae29e60103f0588` |
| `payload-redacted.json` | 23389 | `40dfdd4df0eea66054076c016403991fb333fd9537c984e1bdb297f100100d31` |
| `probe-selftest.json` | 457 | `5d12a4c2c66d2e3db653a7bb691f4b0ef5e1f40c016c62a59bf28b1adc4863ad` |
| `prompt.json` | 1916 | `ff0bbe1e2527ff3b13f433cb4ae1dc4282eebd7ec57ae5c9fdae48528b7fc7fd` |
| `secret-scan.json` | 1280 | `06e24a2c3c01148b6d645fc1810a5e6f3de34d01bd478d1bb773d398bb486040` |
| `status-1440.png` | 423071 | `f9405655a323d8b6566809728920679189a2653f675d3e7343e2db0bac73bf5c` |
| `status-390.png` | 191435 | `a34ced65b4e10af60519654ec19a594feda8a0345d2cd9a3abe1778ffb49f945` |
| `status-card-1440.png` | 191285 | `753569b47acd147d74c7ce093269a1265669351f2de84f91dc7e05ede7127f9a` |
| `status-card-390.png` | 161991 | `47fb472580ae614fc6a0c885d4563df8c24dd2a59028f62e495150a881d2d100` |
| `tests-305.log` | 1896 | `06edf464b0afc9efd14d96ca3db3a1166f116df35298ab0c91663821e34c8def` |
| `tests-precise.json` | 943 | `ef2027fb41068fef6d930d5ea3e06f7692a34d6e81c80189080d9584bc9254c2` |
| `ui-render.json` | 11784 | `c00d5a278539ec02245eed152ab3fa43b2156be62e9ec5b6e0f9f645d3724287` |

Сам `index.md` — контейнер отчёта, поэтому его собственный хеш в таблицу не входит (он меняется при правках текста); хеши остальных артефактов сверены с файлами на диске.

Команды срезов (повторяемые, read-only):
`python venv/bin/python /var/tmp/sd2-recon.py`, `/var/tmp/sd2-main.py`, `/var/tmp/sd2-run2.py` на
`/var/www/admin_bot` (все под `timeout`, `PYTHONDONTWRITEBYTECODE=1`), плюс локально
`pytest` на `git archive b5bb71c7a`, `ui_render.py` (Playwright), `selftest_probe.py`.

## 12. Ограничения прохода

1. Живой чекап не запускался: он пишет `mca_events`, а проход read-only. В окне 24 ч `checkup_triggered=0`,
   поэтому живого bundle чекапа в этом срезе нет.
2. Рестарт не выполнялся (правило задания) — `SD1-AMX-06` restart leg остаётся.
3. Роль `role=user` проверена реальным участником из `.env` (id не печатается) в read-only режиме;
   запись прав и «применение к реальным tool calls» не проверялись.
4. Публичное `https://…/healthz` снято с рабочей машины; SSH-сеансов было три (recon/main/run2), все
   короткие, без параллельных коннектов.
5. Скриншоты — локальный рендер выложенных байтов с реальными payload’ами, не живой Telegram WebView;
   живой WebView остаётся за владельцем в естественной эксплуатации (не гейт).
6. Гигиена: на сервере после проверки остатков найден `/var/tmp/sd2-main.json` (2.85 MB, рабочий снапшот
   скрипта) — удалён, повторная проверка `TMP_CLEAN`; локальный scratch (1.66 GB: `git archive`, промежуточные
   JSON) удалён после сборки артефактов. `bot_settings`, `prompts`, `mca_events` и прочие данные не менялись.
