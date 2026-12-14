# R3-03 — MCP/Chromium multiplication: root cause + staging patch

Status: **PASS (staging)**. Причина установлена, патч подготовлен, **не применён**.
Ни `/etc/opencode`, ни продукт, ни запущенные серверы/процессы не менялись; MCP не отключался,
сервер не рестартовался, чужие процессы не убивались, периодические рестарты не вводились.

Дата снимка: 2026-12-11 ~06:40 UTC. OpenCode **2.5.0** (`/usr/local/lib/node_modules/@opencode/cli`).

---

## 1. Что размножается (факты)

На момент снимка в одном контейнере:

- **63** корневых MCP-процесса (`npm exec ...` / `uvx ...`) в **11** каталогах (location).
- **24** `playwright-mcp`, **23** `browser-use --cli-mcp`, по **37–40** процессов
  duckduckgo / sequential-thinking / filesystem / memory (включая npm/npx-обёртки).
- Один location = 6 MCP-серверов ≈ **17 OS-процессов** (npm+sh+node ×5, uv+python ×1);
  браузеры добавляются лениво и живут, пока жив MCP-процесс.
- Суммарно по деревьям MCP: **PSS ≈ 4.9 GB**, RSS ≈ 10.9 GB;
  `memory.current` cgroup ≈ **13.7 GB**, `pids.current` ≈ 2492 (нагрузка параллельных агентов).
- Реальных Chromium в этот момент **0**: браузеры запускаются лениво, но **не закрываются**,
  пока живёт MCP-инстанс location. Пик «27 playwright-mcp / 85 chromium» = 27 location,
  в каждом использованном playwright-mcp жил свой Chromium (~3 процесса на браузер).
- Сирот MCP с `ppid=1` нет; probe-процессы завершаются. Это **не** утечка zombie/unreaped,
  а количество одновременных location + время их жизни.

Ключевое доказательство «на location, не на сессию»: в `/workspace/adminbot` было
**26 активных сессий** (R3-03…R3-06 и др.), но **один** комплект MCP; в
`/scratch/temp/recovery-lab/REC-02` — **35** сессий и тоже один комплект.

Дублирование рантаймов: в `/workspace/adminbot` одновременно жили **два** полных комплекта —
под `pid 7` (`opencode serve --hostname 0.0.0.0 --port 4096`) и под `pid 757`
(`opencode.exe serve --service`). У `pid 7` другой env кеша (`/home/node/.cache/uv`),
у `pid 757` — `/scratch/cache/uv`. Оба грузят location-сервисы из одной БД.
В `project` записи `/workspace` и `/home/node/.config/opencode` имели `time_active` = 06:25:32
(без сессий в этих каталогах) — старт/активация проекта сама подняла полные комплекты MCP.

---

## 2. Механизм (по коду 2.5.0)

1. **Один MCP-комплект на location/каталог.** В `McpPool` при старте локального сервера:
   `mcp pool ignored: local server has no fixed cwd, so each directory runs its own`.
   Схема `Mcp.LocalConfig.pool`: «Share one connection … across every directory that configures
   it identically … Only connections that negotiate the 2026-07-28 revision are shared;
   an unset protocol becomes auto, and legacy never shares. Defaults to false».
   У всех серверов в текущем конфиге **нет** `cwd`, `pool`, `protocol` → private-инстанс
   на каждый каталог, в котором OpenCode поднимает location.

2. **Pool не может схлопнуть текущие локальные серверы.** Даже с `pool: true` соединение
   шарится только при negotiated **2026-07-28**. playwright / duckduckgo / sequential-thinking /
   filesystem / memory отвечают на `server/discover` ошибкой `-32601` (в логе:
   `unknown message ID: server-discover-probe-1`) → legacy → private. `exa` (remote) отвечает
   `2025-11-25` → `mcp pool ignored: server speaks an older protocol` (лог 06:27:15,
   directory=/workspace/adminbot). `openviking` отбивается на probe
   `Header 'X-API-Key' has invalid value` → pool refused.

3. **`protocol: auto` (default) делает лишний probe-процесс и имеет жёсткий лимит 5 с.**
   Для stdio клиент поднимает **одноразового sibling** (`new transport.constructor(...)`) —
   то есть на каждый локальный сервер на каждый location стартует **второй** полный процесс
   (npm+npx+node / uv+python), шлёт `server/discover` с id `server-discover-probe-1`
   и убивает его. Таймаут probe: `@opencode/McpClient/ProbeTimeout` default **5000 ms**
   (`min(5000, startup)` для `auto`). Если браузерный/питоновский сервер стартует дольше 5 с
   (нагрузка, холодный uvx/import), клиент считает legacy и шлёт `initialize` **в то же
   соединение**, которое сервер уже залочил в modern → `-32022`,
   `mcp reconnect failed … connection is serving the 2026-07-28 protocol; the initialize
   handshake is not accepted … Set "protocol" for this server … or to "legacy"` (лог 06:25:42,
   browseruse, 4 location). Это и есть «клиент теряет server-discover-probe-1».
   Прямая проверка в lab: browseruse 1.0.12 (mcp SDK 2.3.0) принимает **и** modern
   `server/discover` (`supportedVersions: ["2026-07-28"]`), **и** legacy `initialize`
   (`2025-11-25`), тёплый старт ~1 с.

4. **Stateful-серверы.** `playwright` держит браузер/контексты/вкладки, `browseruse` —
   свой browser daemon и вкладки. Pool без изоляции контекстов смешал бы сессии, поэтому их
   пулить нельзя. Каждый location = свой браузер; браузер живёт, пока жив MCP-процесс.
   `--isolated` у playwright даёт отдельный профиль, но не закрывает браузер после простоя.

5. **Lifecycle.** Native механизм — `experimental.location_idle_timeout`
   (default `"60 minutes"`, `false` = never). «Running sessions and background jobs keep a
   location loaded»; по истечении idle location-сервисы выгружаются (вместе с MCP и браузерами).
   Периодические рестарты не нужны и не должны вводиться. Пока TTL 60 мин, пик = число разных
   каталогов, активных за час; субагенты в новых scratch-каталогах множат пик.

---

## 3. Политика (единый патч)

| server | type | state | `protocol` | `pool` | `cwd` | причина |
|---|---|---|---|---|---|---|
| playwright | local | **stateful** | `legacy` | `false` | — | браузер/вкладки на location; pool запрещён; legacy убирает 5s-probe и sibling-процесс |
| browseruse | local | **stateful** | `legacy` | `false` | — | browser daemon/вкладки; pool запрещён; сервер dual-era, legacy проверен; убирает гонку `-32022` |
| duckduckgo | local | stateless | `legacy` | `true` | `/workspace` | pool-политика на будущее; сейчас legacy ⇒ pool не активен |
| sequential-thinking | local | stateless | `legacy` | `true` | `/workspace` | то же |
| filesystem | local | stateless (fixed root) | `legacy` | `true` | `/workspace` | фиксированный root уже в аргументе; pool на будущее |
| memory | local | shared file | `legacy` | `true` | `/workspace` | один общий `MEMORY_FILE_PATH`; один writer лучше N |
| context7 | remote | stateless | `auto` (default) | `true` | — | remote pool по умолчанию; modern-capable — шарится |
| exa | remote | stateless | `legacy` | `false` | — | сервер отдаёт только `2025-11-25`; pool невозможен, убираем WARN |
| openviking | remote | — | `legacy` | `false` | — | сейчас невалидный `X-API-Key`; pool не пытаемся; ключ чинить отдельно |

Важно: `pool: true` у локальных legacy-серверов — **политика, а не немедленный эффект**.
Встроенный pool шарит только modern (2026-07-28); эти серверы его не предлагают. Патч
фиксирует правильную политику и автоматически включит шаринг, если сервер обновится до modern
(тогда достаточно поднять `protocol` до `auto`/`2026-07-28`). Реальный выигрыш сегодня:
убрать probe-sibling и 5s-гонки, не пулить stateful, ограничить жизнь location, не держать
второй рантайм.

Файлы:

- `mcp-policy.patch.json` — RFC 7386 merge patch только для не-секретных полей
  (`protocol`, `pool`, `cwd`, `experimental.location_idle_timeout`). Секреты/headers не входят.
- `apply_mcp_policy.py` — dry-run по умолчанию, redacted-diff, policy-валидация, backup при
  `--apply`. Не запускает сервис и не трогает процессы.
- `ops-single-runtime.md` — обязательное условие: один рантайм, владеющий location-сервисами.

### Применение (после разрешения владельца)

```bash
# 1) dry-run на копии конфига
cp /etc/opencode/opencode.jsonc /tmp/opencode.jsonc.r3-03
python3 plans/recovery-2026-12-10/recovery-03/R3-03/apply_mcp_policy.py \
  --config /tmp/opencode.jsonc.r3-03 --out /tmp/opencode.jsonc.r3-03.merged

# 2) проверка diff (redacted), затем authorized apply
python3 plans/recovery-2026-12-10/recovery-03/R3-03/apply_mcp_policy.py --apply
# backup: /etc/opencode/opencode.jsonc.bak.<timestamp>

# 3) перечитать конфиг без «периодического рестарта»:
opencode reload        # штатный reload; либо рестарт сервиса в окно maintenance
```

Rollback: вернуть `opencode.jsonc.bak.<timestamp>` на место и `opencode reload`.
Откат не требует удаления данных, БД, MCP или профилей.

---

## 4. Lifecycle / cleanup (без периодических рестартов)

- `experimental.location_idle_timeout`: staging-значение **`"20 minutes"`** (default 60).
  Это единственный нужный «cleanup»: idle location выгружается, MCP-процессы и браузеры
  умирают вместе с ним. Активные сессии и background jobs location не отпускают.
  `false` (never) не ставить — иначе накопление гарантировано.
- Pool сам считает holders: при `holders.size === 0` соединение останавливается
  (ref-counted, без таймеров и рестартов). Stateful-серверы private by design.
- Startup-активация проектов (`project.time_active`) поднимает комплекты даже без сессий.
  Это ещё одна причина не держать второй рантайм и не открывать «диагностические» каталоги.
- `opencode mcp list`/status-запросы поднимают серверы для текущего каталога. Для диагностики
  использовать уже загруженный каталог (например, `/workspace/adminbot`), а не новый scratch —
  иначе диагностика сама добавляет комплект.

---

## 5. Проверка после применения (canary, без product-изменений)

1. `opencode debug config` (или `/api/config`) — у 9 серверов видны `protocol/pool/cwd`;
   `experimental.location_idle_timeout = "20 minutes"`.
2. В логе после нового location **нет**:
   - `mcp transport error … unknown message ID: server-discover-probe-1`;
   - `mcp reconnect failed … initialize handshake is not accepted` (browseruse);
   - `mcp pool ignored: server speaks an older protocol` (exa) — при `protocol: legacy` pool
     не пытается.
3. Для одного нового каталога: ровно 6 persistent MCP-процессов (playwright, browseruse,
   duckduckgo, sequential-thinking, filesystem, memory) и **нет** временного sibling-probe.
4. `pgrep -fc playwright-mcp` растёт на 1 на новый stateful location, не на сессию;
   после `location_idle_timeout` (20 мин простоя) — падает.
5. `pgrep -af '/usr/bin/chromium'` → 0 после выгрузки location; PSS/cgroup возвращаются.
6. Один рантайм: `ss -ltnp`/`service.json` — только один владелец location-сервисов
   (см. `ops-single-runtime.md`); дублей `/workspace/adminbot` нет.

---

## 6. Риски и ограничения

- `protocol: legacy` для browseruse отключает modern events/skills/apps. Browser Use их не
  использует; при необходимости modern — альтернатива `protocol: "2026-07-28"` (pin): probe
  идёт без 5s-лимита (default/startup timeout), но остаётся sibling-процесс и жёсткий fail,
  если сервер перестанет предлагать эту ревизию.
- `pool: true` для legacy-серверов инертен; не ожидать немедленного падения числа процессов
  от одного этого поля.
- `location_idle_timeout: 20 minutes` выгружает простые idle location; первый запрос после
  простоя заплатит cold start MCP. Активные сессии/джобы не затрагиваются.
- Смена launch-схемы (один рантайм) — эксплуатационное изменение; требует окна/рестарта,
  поэтому вынесена в отдельный ops-документ, а не в конфиг-патч.
- `openviking` не чинится протоколом: нужен валидный `X-API-Key` (отдельная задача).
- Патч не подтверждён live: это staging. Продуктовая приёмка — после авторизованного
  применения и canary-проверок по §5.

---

## 7. Что не делали

- Не меняли `/etc/opencode`, продукт, очередь, БД, профили, конфиги владельца.
- Не отключали MCP, не рестартовали сервер, не убивали процессы (включая свои lab-процессы —
  они завершались штатно по `timeout`/`SIGTERM` внутри скриптов).
- Не вводили периодические рестарты, искусственные лимиты, новые реестры/гейты.
- Не выводили секреты: значения `headers/environment` в отчётах и diff маскируются.
