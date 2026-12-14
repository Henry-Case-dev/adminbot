# RECOVERY-03 — итоговый отчёт (2026-12-11)

Статус: диагностика и подготовка завершены. Продуктовая очередь **не импортирована**, продукт не менялся, деплой не выполнялся.
Source: owner RECOVERY-03; рабочее состояние — `plans/workflow.db` (33 задачи).

## 1. Вердикт

| Компонент | Вердикт |
|---|---|
| v7.1.3 Guard | **PASS** — `LEAN_MODE=manual`, `continuationEnabled:false`, auto-arm/resume нет |
| Агенты/плагины | **PASS** — 15 агентов (8 проектных), Orchestrator default, 2 плагина загружены |
| SQLite/очередь/сессии | **PASS** — `workflow.db` quick_check ok, 33 задачи; `opencode.db` и checkpoint пережили рестарты |
| Reviewer | **FAIL (material)** — shell/execute/edit запрещены, но `browseruse_*` = Python; `question` реально выполнился |
| Arbiter | **PASS** — `question` и опасные инструменты не экспонированы; triage работает |
| CodeMode-статистика | **PARTIAL/FAIL данных** — `unidentified` честно считается, но `executeCalls=0` при реальных вызовах; RPC отдаёт 0 |
| Context7 | **PASS** — реальные `resolve-library-id`/`query-docs` вернули документацию |
| OpenViking | **PASS (live)** — ключ/MCP/HTTP/embedding/память; unknown-поля, persistence и account-isolation BLOCKED |
| MCP | **Причина найдена, staging готов, не применён** |
| VPS deployed SHA | **PASS** — `c3605f163` / `release/2.58.342-combined`, active, `NRestarts=0`, healthz 200 |
| VPS SSH | **PARTIAL** — root по паролю; постоянный ключ не установлен (root-only); fail2ban cooldown |
| VPS диск | **Диагноз PASS** — 92%, план очистки ~24G не выполнен |
| Native GUI pause | **Механизмы подтверждены, кнопки нет; staging готов** |
| Restic | **Схема PASS; создание/restore BLOCKED/UNVERIFIED** |
| owner_inputs | **Граница установлена; 9 MISSING** |

## 2. v7.1.3: что реально проверено

- `opencode 2.5.0`, `continuation-guard 8.0.0`; `default_agent=Orchestrator`; 8/9 MCP connected (openviking — DNS).
- Guard: env pid 1 `LEAN_DOCKER=1`, `LEAN_MODE=manual`; 12/12 свежих `plugin-loaded` с `continuationEnabled:false`; таймер не создаётся; `armed`/`resume` после 06:25 отсутствуют.
- Очередь: только recovery-задачи, `migration.imported=0`, automation=0; продуктовая очередь не импортирована.
- Изоляция: non-root, Cap=0, NoNewPrivs=1, Seccomp=2, RO-root/etc, нет docker.sock/containerd/хост-дисков.
- Linux: добавились `ffmpeg/ffprobe`, `rsync`, `zip/zstd`; **нет** `restic`, `lsof`; `pytest` только в venv 3.12.

## 3. Дефекты (по значимости)

### CE-01 (high, security) — `/api/config` и `OPENCODE_PASSWORD` обходят read-deny
`/api/config` с basic auth отдаёт провайдерские ключи открыто; `opencode debug config` маскирует `***`. `OPENCODE_PASSWORD` присутствует в env агентских shell, поэтому `opencode.jsonc` читается и через API, и через `cat` (файл `-rw------- node`). Read-deny — декларативный. Корень: сервер и агент работают под одним пользователем, а ключи лежат в agent-readable файле. Нужно вынести секреты в server-only env/credential store (не в env агентских shell) и закрыть `/api/config`.

### CE-02 (high, security) — три инцидента раскрытия в контекст модели
- **R3-01-SEC-1:** `cat /etc/opencode/opencode.jsonc` вывел значения ключей в tool output → контекст удалённой модели.
- **R3-04-SEC-1:** три shell-вывода содержали `X-API-Key` OpenViking, `x-api-key` Exa и `OPENCODE_PASSWORD`.
- **R3-07-SEC-1:** тот же `cat /etc/opencode/opencode.jsonc` в третьей сессии — тот же набор ключей и локальный service password.
Затронуты (только имена): apinet, «Deepseek V4.1 Flash», «Deepseek Headroom», context7, exa, openviking, `OPENCODE_PASSWORD`.
Значения не повторялись; exact-match скан evidence/Git чист; в Git/внешнюю публикацию не отправлялись. По §7.1 это внешнее раскрытие (удалённый провайдер) → нужна ротация; автономно выполнить нельзя (нет доступа к кабинетам, ротация сломает харнесс без синхронного обновления конфига).

### CE-03 (material) — Reviewer read-only не enforced
`shell/execute/edit/filesystem_*/subagent` не экспонированы (PASS). Но `browseruse_browser_exec` — произвольный Python в MCP: Reviewer прочитал `/etc/hostname`, создал/прочитал/удалил файл, выполнил `subprocess(['id'])` → `uid=1000(node)` и `sh -c` rc=0. `playwright_browser_run_code_unsafe` **обошёл VM-изоляцию** через `page.constructor.constructor`: получен host `process`, pid, Node v22.24.0, прочитан `/etc/hostname`, записан файл; оба bypass-файла sha256 `7f84c8c9…`. Дополнительно `question` **экспонирован и реально выполнился** (`form/reply` OK); `automation_create`, `workflow_tasks`, `opencode_session_*`, `opencode_worktree_create` присутствуют — мутирующие поверхности. Read-only Reviewer не обеспечен ни на уровне permissions, ни на уровне MCP-песочницы.

### CE-04 (medium) — CodeMode-статистика неполная
2 реальных `execute` → `executeCalls=0`, `unidentifiedToolCalls=2`, `last=null`. `session.tool.called/success` 2.5.0 не содержит имени; имя есть в `session.tool.input.started` (`name:"execute"`), но `nativeDiagnostic` его не читает. GUI честно показывает `н/д`/`≥`, RPC отдаёт ложный 0. Тест зелёный из-за синтетического `toolName`.

### CE-05 (medium) — redaction неполный
`safeText` не скрывает `apiKey`, `apikey <value>`, `ctx7sk-…`, `sk-…`, голые hex, `пароль=…`; canary 4/10. `debug config`, `models`, `auth list`, `stats`, `events.log` ключей не печатают.

### CE-06 (low) — дубли evidence/агентов
R3-01 работал минимум в 3 конкурирующих сессиях; R3-02 — в 2. Отчёты сохранены, но evidence-каталоги смешаны; один `raw/` содержит SSE с ключами.

### CE-07 (процедурный) — дубль очереди
Повторная инициализация создала `REC3-00..09` — точные дубли `R3-00..08`. Заблокированы; `CANCELLED` требует явного решения владельца.

## 4. MCP: причина и исправление (staging)

**Причина:** MCP-стек создаётся на **Location (каталог)**: 6 локальных серверов × N каталогов + Chromium на каждый браузерный Location. В 2.5.0 pool невозможен для legacy (`playwright`, `filesystem`, `memory`, `sequential-thinking`, `duckduckgo` — «legacy never shares»); `browseruse` рекламирует modern `2026-07-28` (legacy handshake на новом соединении проходит, но инструментов не даёт) и stateful; `protocol:auto` запускает probe-sibling с таймаутом 5 с → гонка `-32022`; `exa` pool ignored — legacy, не причина роста. Idle eviction 60 мин не срабатывает при непрерывной параллельной работе (0 eviction); два процесса OpenCode (`:4096`, `--service`) удваивают наборы.

**Факты (live, растут):** 06:33 — 135 процессов / ~3.9 GB PSS; 06:41 — 279 / ~6.5 GB; 06:56 — 305 / ~5.6 GB, 14 каталогов; сейчас — 322 / ~5.9 GB, 15 каталогов. cgroup `memory.current` 13.2–14.3 GB, `peak` **15.26 GB** при лимите хоста 15.6 GB. Один Location без браузера ~340 MB, с двумя браузерами ~750 MB. Рост идёт от новых каталогов, не от вызовов.

**Staging (не применено):** два согласованных комплекта.
- `plans/recovery-2026-12-10/recovery-03/` — нативный путь: `filesystem 2.4.2` / `memory 2.2.3` / `sequential-thinking 2.2.1` modern + `pool:true`/`cwd`, protocol pin, preinstall вместо `npx`, `verify_mcp.py`, runbook.
- `plans/recovery-2026-12-10/recovery-03/flash-1017/` — `mcp_modern_facade.py` (modern↔legacy для stateless), `mcp_lifecycle_wrapper.py` (stateful: kill process group при EOF, без idle-таймера), `apply_config.py` (`--check/--apply`, backup, redaction).
В lab modern `tools/call` работает; wrapper с реальным `@playwright/mcp` убивает всю цепочку после close; ожидаемо −3.5–3.8 GB PSS на 27 Location. Фасад — новый компонент, cancellation id remapping не реализован; applier теряет JSONC-комментарии (backup есть). Браузеры остаются per-Location и решаются одним browser-Location, не pooling.

## 5. OpenViking / Context7

**Context7 — PASS.** Реальные `resolve-library-id` (5 библиотек) и `query-docs` (FastAPI lifespan) вернули документацию. Неверный ключ → `Invalid API key`; анонимного fallback при неверном ключе нет; ключ `ctx7sk` валиден.

**OpenViking — PASS (live-окно 06:57–07:05, v0.5.8).** Сервис поднялся; ключ валиден (`GET /api/v1/system/status` 200, user `harness`). MCP подключился: 28 tools, протокол согласован `2025-11-25`; `protocol:"legacy"` и Bearer не нужны. `/health` 200, `/ready` 200 (agfs/vectordb/api_key_manager/embedding ok), `/openapi.json` 166 путей. Без ключа `/api/v1/*` и `/mcp` → 401, user-ключ → 200, admin → 403 root. Реальная запись/индексация: длина вектора **768**; VLM сгенерировал abstract. Память: write→read; переформулированный поиск **88%**; `remember` → extraction event-memory, поиск **90%**; чужой namespace → `PERMISSION_DENIED`; delete → `NOT_FOUND`.

Не подтверждены: два unknown-поля `ov.conf` (admin `source=file` → 403 root, файла нет), account-level изоляция (нет второго ключа), persistence после рестарта сервиса. Остаточный `EAI_AGAIN` в `/workspace/adminbot` — закэшированный DNS-фейл харнесса; в свежем каталоге тот же сервер `connected`, для сброса нужен рестарт OpenCode (не OpenViking). `dimension:768` даёт effective 768; `dimensions` — warning и effective **3072**, риск mismatch.

## 6. Pause/Resume Native GUI

Реально существуют: `session.interrupt` (`POST /api/session/:id/interrupt`, query `resume`), `session.active`, `experimental.job.list/cancel`, `shell.create/remove`, `rpc.call`. **Нет** `session.abort` и встроенной паузы workflow.

Доказано на синтетике: running turn → `{"interrupted":true}`, сессия уходит из active; idle → `false`; `shell.remove` убивает pid; `rpc.call` вызвал `workflow.continuation-guard.dashboard` через `/api/rpc`.

Staging: durable pause record + reconcile (status/assignment/checkpoint/focus/add-remove) + stop plan (dedupe, реальные job kinds) + resume gate + `pause-core.mjs` + `rpc-control.js` + index/runtime/gui patch; unit 10/10 pass. GUI-кнопка требует plugin RPC (`ctx.client.rpc(Control).pause`) и host/Desktop-обвязку; `docker/ownerctl.py` в контейнере отсутствует. Имитация паузы статусами задач запрещена.

## 7. VPS

- **SSH:** один успешный read-only вход `root` (uid=0); host key RSA `SHA256:KMOAKfeddYbWXoqx7W4mVgu+DaU2Qg+V0wF5CRmHYAg` совпал с эталоном, pinned, `StrictHostKeyChecking=yes`. Наш egress `195.181.173.207` забанен/отфильтрован на :22; разрешённый автоповтор в 06:57 снова timeout, при этом :22 open с трёх внешних узлов. Снятие: `fail2ban-client set sshd unbanip 195.181.173.207` (root) либо ожидание bantime. Больше попыток не было.
- **Постоянный доступ:** non-root deploy-аккаунта нет (только `root`; `adminbot` — сервисная учётка). Локальный Ed25519 `/home/node/.ssh/adminbot_recovery` создан (0600, fp `SHA256:RR5s39mQ…`), на VPS **не установлен**; неограниченный root-ключ не создавался. Подготовлен owner-only `owner_deploy_user.sh` (deploy + `restrict,pty` ключ + узкий sudoers): `/scratch/temp/recovery3-evidence/R3-05/owner_deploy_user.sh`. `deploy-credentials.txt` — 600, не tracked, в `.git/info/exclude`; в Git не попадал.
- **Deployed:** `c3605f163fa539f068f5149eb53e9f7bebea8457`, `release/2.58.342-combined`; systemd active/enabled, `NRestarts=0`; `/healthz` 200 `2.58.342` локально и внешне. Production = HEAD.
- **Диск:** `/dev/vda1` 99G, 86G used / 7.7G free (92%), inodes 4%. `backups/` 46G (снимки 9.3–10.4G), live DB 11.16G, stray `pre_migration_20261207_002511.db` 9.16G, `pre_2.58.323` 9.3G, `/tmp/vmq236` 4.9G, `/var/log` 1.3G, `/root/.cache` 0.68G.
- **План очистки (не выполнен):** удалить stray pre_migration 9.16G + `pre_2.58.323` 9.3G + `/tmp/vmq236` 4.9G + `/root/.cache` 0.68G ≈ 24G → ~62G used / ~31G free. Сохранить live DB, 1–2 свежие копии, rollback, Docker volumes, PostgreSQL. Не prune/rm -rf. Отдельно: live DB выросла 1.55G → 11.16G (×7) — retention сам по себе диск не удержит.

## 8. owner_inputs

**Последний сохранённый оригинал:** `plans/owner_inputs/2026-12-09-direct-chat-judgment-no-repetition.md`
- commit `566bf776cd6ddffaa80c692029a3d65f5444295e`, 2026-12-09 20:39:41 +1200; blob `9d79f30c221591db2e4f18f544c9a872b6185fb7`, sha256 `7d5dbe25…`, 14 007 B / 60 строк.
- В нативном HEAD, байт-в-байт. Явного маркера «дословно»/хэша исходного сообщения нет.
- **Последний явно дословный:** `2026-12-05-shop-window-lifecycle.md` (`2fa2c9a98`, 09:55).

**9 MISSING:** 12-06 ×3 (`direct-chat-corrective`, `per-chat-commercial-isolation`, `semantic-speech-memory-p0`), 12-07 `moderation-complete`, 12-08 ×2 (`voting-rich-notifications`, `voting-simplification-ux-law`), 12-09 `shop-reaction-dedupe`, 12-10 ×2 (`commercial-path-integrity-law13`, `moderation-pricing-architecture`). **Позже границы достоверно:** shop-reaction (код с 20:50), оба 12-10. Остальные 6 — раньше.

2.58.339 (`623df7990`, 18:37) — до границы; после 20:39 — 2.58.340 (`144ab555a`), 2.58.341 (`4ba8ad3fc`), 2.58.342 (`adf80ff44`, tip `c3605f163`); 46 коммитов после `566bf776c` (commercial path, moderation pricing, admin-rights, free-task, state-answer, outcome-dedupe, F1/D2). «Разработка Adminbot 17» в доступных источниках не найдена; повторно старые ТЗ не запрашиваются.

## 9. Restic

Discovery/design PASS: `restic`, `docker`, `pg_dump`, `rclone` в контейнере отсутствуют; Docker socket нет. Host-пути: `/workspace`→`/home/main/workspace`, `/home/node`→`/data/docker/volumes/opencode-lean_home/_data`, `/scratch`→`/data/docker/volumes/opencode-lean_scratch/_data`, `opencode.jsonc`→`/home/main/private-config/opencode.jsonc`.

Только из бэкапа восстановимы: 5 recovery-документов, live DB, сессии, секреты, runtime media, PG. Схема: два repo (`main`, `secrets`), SQLite `.backup` (VACUUM INTO падает на generated columns `workflow.db`), `pg_dump -Fc`, systemd timer, `keep-last 2` + rollback/monthly, offsite, restore-тест. Создание repo/первого бэкапа BLOCKED (нет repo/пароля/target); **подтверждённых бэкапов нет**, restore UNVERIFIED.

## 10. Что нужно от владельца

1. **Секреты (срочно):** ротировать apinet/DeepSeek, Context7, Exa, OpenViking и `OPENCODE_PASSWORD`; вынести ключи из agent-readable `opencode.jsonc` в server-only env/credential store; закрыть `/api/config` и расширить `safeText`; убрать `OPENCODE_PASSWORD` из env агентских shell. Значения не передавать в чат.
2. **MCP (срочно):** применить staging — cgroup peak 15.26 GB при лимите 15.6 GB, следующий Location может дать OOM. Нативный путь предпочтителен; `flash-1017` — если апгрейд пакетов/Node неприемлем. Окно: установка пакетов + один рестарт, без периодических рестартов.
3. **OpenViking:** сервис поднят и live PASS; нужен рестарт OpenCode, чтобы сбросить закэшированный DNS-фейл в `/workspace/adminbot`. Для двух unknown-полей — root-ключ `server.root_api_key` или доступ к `ov.conf`; опционально второй ключ для account-изоляции; persistence — после штатного рестарта сервиса.
4. **SSH:** разбанить egress `195.181.173.207` (`fail2ban-client set sshd unbanip …`) либо дождаться bantime; выбрать deploy-пользователя + Ed25519 + минимальный sudo (готов `owner_deploy_user.sh`) или restricted root-ключ.
5. **Диск:** разрешить очистку по плану §7 (≈24G) и отдельный анализ роста live DB.
6. **Pause:** решить, нужна ли GUI-кнопка; если да — host/Desktop интеграция plugin RPC; staging `pause-core` готов, live E2E после патча.
7. **Restic:** создать repo/пароль/target вне агента, выполнить первый backup и restore-тест.
8. **Reviewer policy:** запретить `browseruse_*`, `playwright_*`, `question`, `automation_create`, `workflow_tasks`, `opencode_session_*` Reviewer'у либо вынести браузер в отдельный контур.
9. **Дубли REC3-*:** подтвердить `CANCELLED` (иначе остаются BLOCKED-архивом).
10. **Продуктовая очередь:** не запускать до отдельного разрешения; 12-10 originals утрачены — при необходимости восстановить из внешнего источника владельца.

## 11. Evidence

- `/scratch/temp/recovery3-evidence/R3-01/REPORT.md` (+`raw/`)
- `/scratch/temp/recovery3-evidence/R3-02/REPORT.md` (§7 — независимый прогон)
- `/scratch/temp/recovery3-evidence/R3-03/REPORT.md`
- `/scratch/temp/recovery3-evidence/R3-04/REPORT.md` (+ probe)
- `/scratch/temp/recovery3-evidence/R3-05/REPORT.md` (+ `raw_diag_session1.txt`, `keyscan.txt`)
- `/scratch/temp/recovery3-evidence/R3-06/REPORT.md` (+ `finding.json`, `last10.csv`, `missing.tsv`)
- `/scratch/temp/recovery3-evidence/R3-07/API-EVIDENCE.md`, `unit-tests.log`
- `/scratch/temp/recovery3-evidence/R3-08/REPORT.md`, `inventory.json`
- Staging: `/workspace/adminbot/plans/recovery-2026-12-10/recovery-03/` (MCP, pause, runbook; не применено)
- Дефекты: `plans/recovery-2026-12-10/HARNESS_DEFECTS.md` (раздел RECOVERY-03)
