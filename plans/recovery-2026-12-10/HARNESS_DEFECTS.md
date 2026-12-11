# Дефекты харнеса и готовые исправления (2026-12-10)

Все патчи — предложения; `/etc/opencode` и продуктовый код не изменялись. Секреты не приводятся.

## P0 — удержание продуктовой очереди

**D-GUARD: `LEAN_MODE=active` перекрывает `continuation-guard/config.json`.**
Файл: `enabled:false, dryRun:true, autoCleanupEnabled:false`. Фактически при `LEAN_DOCKER=1` и `LEAN_MODE=active` runtime ставит `enabled=true, dryRun=false`; в events.log есть `armed-by-model-execution`. Это не даёт автоматически запускать продукт только потому, что продуктовая очередь не импортирована и focus=REC-00. Риск: после импорта/снятия focus guard сможет продолжить продуктовые задачи.
Варианты (владелец):
- оставить `LEAN_MODE=active` для контроля восстановления, но **не импортировать** продуктовую очередь и удерживать focus до разрешения;
- либо перейти на `LEAN_MODE=manual`/`dryRun=true` (изменение env контейнера + рестарт) и вернуть active после разрешения.
Не менять конфиг вслепую: фактический источник — env.

## P1 — блокеры/безопасность

**D-OV: OpenViking MCP.**
`mcp.servers.openviking.headers["X-API-Key"]` = кириллический placeholder → header invalid; MCP fail. Сервер health/ready OK, API требует ключ.
Патч:
```diff
 "openviking": {
   "type": "remote",
   "url": "http://openviking:1933/mcp",
+  "protocol": "legacy",
-  "headers": { "X-API-Key": "ВСТАВЬ_ПОЛУЧЕННЫЙ_КЛЮЧ" }
+  "headers": { "Authorization": "Bearer ${env:OPENVIKING_API_KEY}" }
 }
```
Нужен **пользовательский** ключ `<b64acct>.<b64user>.<b64secret>`, не root (у root пустой default target scope). После — `opencode mcp list`.
Два unknown-поля `ov.conf` не определяются из сервиса: upstream логирует только count. Владельцу: `python scripts/ov_conf_unknown_fields.py ~/.openviking/ov.conf` (скрипт в `/scratch/temp/recovery-evidence/REC-07/files/` / `REC-07/scripts/`).

**D-CTX7: context7 invalid key.**
Все tool-call падают `Invalid API key`; без заголовка анонимный режим работает. Патч: удалить `headers.CONTEXT7_API_KEY` (анонимно, с лимитами) или заменить на валидный ключ.

**D-SECRET: секреты и обход read-deny.**
В `opencode.jsonc` открыто лежат ключи apinet/DeepSeek/context7/exa; `read`/`edit` deny для `.env*`/конфига обходится `shell`. Один рабочий MCP-ключ (Exa) и `OPENCODE_PASSWORD` попали в вывод инструментов и, следовательно, в контекст удалённой модели — это внешнее раскрытие по §7.1. Значения не повторяются. Действия: ротировать затронутые ключи (Exa, Context7, apinet/DeepSeek, OPENCODE_PASSWORD), перевести конфиг на `{env:...}`/`{file:...}`, не давать shell-ролям доступ к секретам.
`OPENCODE_PASSWORD` читается из `/proc/1/environ` любым uid 1000; API `0.0.0.0:4096` опубликован на host-прокси (API 401, UI без авторизации). Рекомендация: bind 127.0.0.1, per-session token, secret file.

**D-NEST: `subagent_depth=1`.**
Из субагента нельзя спавнить ребёнка (`Subagent depth limit reached (1)`). Верхнеуровневое делегирование работает. Если нужен цикл Orchestrator→Builder→помощники: `experimental.subagent_depth >= 2` (или документировать один уровень).

**D-PY: Python 3.11 несовместим с requirements.**
Системный 3.11.2: `import aiogram` → `TypeError: unhashable type: 'FailFast'` (aiogram 3.34 + pydantic 2.14). На 3.12.16 всё импортируется; venv 3.12 + `uv pip install -r requirements.txt` — 15 с / ~599 МБ (уже создан `/scratch/temp/recovery-evidence/venv-adminbot`; pytest 10 passed на одном файле). Зафиксировать Python ≥3.12.

## P2 — функциональные/ролевые

**D-REV: Reviewer read-only не обеспечен.**
Reviewer не имеет `edit`/`write`/`filesystem_*`, но имеет `shell`; в живом тесте `touch PROOF_SHELL.txt` сработал. Роль «read-only Reviewer» нарушается. Варианты: запретить `shell` для Reviewer и дать безопасный executor, либо явно принять риск. Аналогично `explore` имеет shell.

**D-ARB: Arbiter `question` висит.**
Arbiter (без shell/execute/edit) корректно триажит, но `question` висел 75.7 с и затем продолжил без ответа. Нужен таймаут/типизированное «нет ответа»/не блокировать headless-прогон.

**D-EMPTY: пустой prompt subagent принимается.**
`prompt:" "` доходит как preamble + пробел; ребёнок сжигает прогон. Валидировать непустой prompt.

**D-GUI: счетчики CodeMode в GUI нулевые.**
Payload 2.5.0 `session.tool.*` не содержит имени инструмента; диагностика ищет `toolName` → `tool:null`, `executeCalls=0` при реальных вызовах. Брать имя из message parts или отдавать `diagnostics:null` («не наблюдались»), не ложный 0.

**D-BU: browseruse protocol mismatch — клиентская гонка.**
Сервер принимает 2024-11-05…2026-07-28; OpenCode теряет `server-discover-probe-1` и откатывается. Фактически 12 ok / 3 fail, reconnect. Опционально `"protocol":"2026-07-28"`; сообщение об ошибке вводит в заблуждение. BrowserUse читает `file:///etc/hostname` — слабее Playwright; не давать недоверенные URL.

**D-MCP-RES: ресурсы.**
27 playwright-mcp / 85 chromium, ~7.5 ГБ RSS, свободно 127 МБ в пике; инстанс на каждый каталог сессии. Рассмотреть pool/лимит сессий, периодический рестарт; не убивать чужие процессы вручную.

**D-MCP-LIST: `opencode mcp list` иногда «No MCP servers configured».**
Гонка инициализации; повторный прогон даёт 9. Для диагностики всегда повторять/смотреть лог.

**D-WATCH: watcher RO.**
31× `watcher backend not supported` для `/etc/opencode`, `~/.config/opencode`, `skills`; новые файлы не подхватываются без `opencode reload`. Штатно добавить reload в процедуру.

## P3 — гигиена

- 61 `*:Zone.Identifier` в `/etc/opencode` — удалить при синхронизации харнеса (владелец; каталог RO для агента).
- `.playwright-mcp/` (32+ файла) пишется в `/workspace/adminbot`; добавить в `.gitignore` или `--output-dir=/scratch/...`.
- `tools/telegram_e2e/`, runbook, skill отсутствуют в HEAD; есть на `origin/e2e-vote-poll-selector-01`. Для live E2E — восстановить/слить отдельной продуктовой задачей.
- `plans/owner_live_checks.md` противоречит AGENTS §2/§6 (owner QA); `owner_questions` OQ-16 OPEN; `project.md` старый VPS; `ARCHITECTURE.md` v2.57.0; `workflow_state` 2.58.162; `runtime_task` 2.58.130.
- 22/44 статусов HEAD↔архив; 57 задач только в архиве; 39 maps missing (33 восстановлены); 8 owner_inputs lost.

## RECOVERY-03 (2026-12-11) — что подтверждено/изменилось

- **D-REV (v7.1.3)**: `shell`/`execute`/`edit`/`filesystem_*`/`subagent` у Reviewer теперь **запрещены** — старая запись устарела. Остаётся обход: `browseruse_browser_exec` = произвольный Python в MCP (чтение `/etc/hostname`, запись/удаление файла, `subprocess`), а `playwright_browser_run_code_unsafe` обходит VM через `page.constructor.constructor` до host `process` (pid, Node v22.24.0, чтение `/etc/hostname`, запись файла). Для строгого read-only запретить оба браузера Reviewer'у или вынести в отдельный контур. Дополнительно: `question` **экспонирован и реально выполнился** (`form/reply`), а `automation_create`, `workflow_tasks`, `opencode_session_*`, `opencode_worktree_create` дают мутирующие поверхности.
- **D-ARB (v7.1.3)**: `question`, shell/execute/edit/subagent/browseruse/playwright/openviking/memory **не экспонированы**; triage PASS. Старая запись про зависание `question` не воспроизводится.
- **D-GUI (не исправлено полностью)**: 2 реальных `execute` → `executeCalls=0`, `unidentifiedToolCalls=2`, `last=null`. `session.tool.called/success` 2.5.0 не содержит `name`; имя есть в `session.tool.input.started` (`name:"execute"`), но `nativeDiagnostic` его не читает. GUI честно показывает `н/д`/`≥`, RPC отдаёт ложный 0. Тест зелёный из-за синтетического `toolName`.
- **D-BU**: `browseruse` говорит `2026-07-28` и отвергает legacy initialize (`-32022`) из-за гонки auto-probe 5 с; лечится явным `protocol` pin (staging). `exa` pool ignored — legacy, не причина роста.
- **D-MCP-RES**: первопричина — MCP-стек на **Location (каталог)**: 6 серверов × N каталогов + Chromium на каждый браузерный Location; legacy-серверы не пулятся (`legacy never shares`), browseruse stateful; idle eviction 60 мин не срабатывает при параллельной работе; два процесса OpenCode (`:4096`, `--service`) удваивают набор. Staging: modern stateless pool, protocol pin, предустановка пакетов, lifecycle wrapper, verify/runbook.
- **D-SECRET (high)**: `/api/config` (basic auth) отдаёт провайдерские ключи открыто, `opencode debug config` — `***`; `OPENCODE_PASSWORD` есть в env агентских shell, поэтому read-deny на `opencode.jsonc` обходится через API и `cat`. `safeText` не скрывает `apiKey`, `apikey <value>`, `ctx7sk-…`, `пароль=…`, голые hex/sk-. Два инцидента: R3-01 (`cat opencode.jsonc`), R3-04 (`X-API-Key`/`x-api-key`/`OPENCODE_PASSWORD` в трёх shell-выводах) и R3-07 (повторный `cat opencode.jsonc` в третьей сессии) — значения попали в tool output и контекст удалённой модели. Значения не повторялись; evidence/Git проверены. Нужны ротация затронутых ключей, исправление redaction и закрытие `/api/config`.
- **D-DUP**: повторная инициализация создала второй набор `REC3-00..09` — точные дубли `R3-00..08`. Заблокированы; `CANCELLED` требует явного решения владельца.
- **D-PAUSE**: готовой паузы workflow нет; реальны `session.interrupt`, `experimental.job.cancel`, `shell.remove`, `rpc.call`. Staging `pause-core` (durable pause record, reconcile, stop plan, resume gate) — 10/10 unit; GUI-кнопка требует plugin RPC + host/Desktop интеграцию. `docker/ownerctl.py` в контейнере отсутствует.
