# MCP hybrid apply — WSL runbook (owner)

Цель: убрать размножение MCP/Chromium, сохранив MCP, CodeMode, Playwright и Browser Use.
Изменения уже подготовлены в контейнере: pinned-пакеты установлены, lifecycle wrapper
скопирован в persistent home. Осталось применить конфиг на хосте и один раз перезапустить
OpenCode Lean.

## Что будет применено

- **native modern pool**: `filesystem 2.4.2`, `memory 2.2.3`,
  `sequential-thinking 2.2.1` — `protocol: "2026-07-28"`, `pool: true`,
  фиксированный `cwd: /workspace`, один backend на runtime вместо одного на Location.
- **lifecycle wrapper**: `playwright` и `browseruse` — `pool: false`,
  изоляция per-Location, wrapper завершает всю process group (npm/sh/node/chromium,
  uv/python/chromium) при закрытии соединения. Playwright запускается из
  preinstalled-бинаря, не из `npx`.
- **duckduckgo**: legacy, `pool: false` (modern-релиза нет), preinstalled-бинарь —
  без гонок `npx`/`ENOTEMPTY`. Остаётся per-Location; facade не используется.
- **remote**: `context7 pool: true`; `exa`/`openviking` — `legacy`, `pool: false`.
- `experimental.location_idle_timeout: "20 minutes"` — штатная выгрузка **idle**
  Location; активные сессии и background jobs Location не отпускают. Это не лимит
  агентов/задач/Locations.
- Никаких периодических рестартов, лимитов числа агентов/Locations/инструментов,
  Docker socket и новых daemon-прослоек.

Файлы:
- `plans/recovery-2026-12-10/recovery-03/apply-mcp-hybrid/apply_mcp_hybrid_wsl.py` — host-side patcher (backup + atomic write).
- `plans/recovery-2026-12-10/recovery-03/apply-mcp-hybrid/verify_mcp_hybrid.py` — read-only проверка.
- wrapper: `/home/node/.local/share/opencode/mcp/bin/mcp_lifecycle_wrapper.py` (в контейнере).
- пакеты: `/home/node/.local/share/opencode/mcp/node_modules/.bin/` (в контейнере).

## Команды в WSL

```bash
cd /home/main/workspace/adminbot

# 1. Dry-run: только печать эффективных полей, без записи
python3 plans/recovery-2026-12-10/recovery-03/apply-mcp-hybrid/apply_mcp_hybrid_wsl.py \
  --config /home/main/private-config/opencode.jsonc --check

# 2. Применить (создаст backup рядом с файлом)
python3 plans/recovery-2026-12-10/recovery-03/apply-mcp-hybrid/apply_mcp_hybrid_wsl.py \
  --config /home/main/private-config/opencode.jsonc --apply

# 3. Проверить, что JSON валиден
python3 -c "import json; json.load(open('/home/main/private-config/opencode.jsonc')); print('json-ok')"

# 4. Перезапустить OpenCode Lean штатным способом WSL.
#    Пример для Docker Desktop/WSL (подставь фактическое имя контейнера):
docker ps --format '{{.Names}}' | grep -i opencode
docker restart opencode-lean

# 5. После рестарта — read-only проверка из контейнера
docker exec opencode-lean python3 \
  /workspace/adminbot/plans/recovery-2026-12-10/recovery-03/apply-mcp-hybrid/verify_mcp_hybrid.py
docker exec opencode-lean opencode mcp list

# 6. Функциональная проверка (в обычной сессии OpenCode):
#    - read/grep/glob;
#    - CodeMode execute;
#    - Playwright: открыть страницу/сделать скриншот;
#    - Browser Use: browser_exec;
#    - два Location/субагента: проверить, что filesystem/memory/seq не размножаются,
#      а браузеры изолированы.
```

Если контейнер запускается не через `docker restart`, используйте обычный launcher WSL;
главное — один перезапуск процесса OpenCode после записи конфига.

## Критерии PASS после рестарта

- `verify_mcp_hybrid.py`: `facade=0`, `npx_playwright=0`, `filesystem/memory/seq <= 2`
  (по числу runtime), `wrapper >= 1` при активном браузерном Location,
  `orphan_mcp_ppid1=0` после idle-выгрузки.
- `cgroup memory.current` заметно ниже прежних 13–15 GiB при том же числе Location;
  рост числа Location больше не даёт полный комплект на каждый каталог.
- `opencode mcp list`: все 9 серверов connected (openviking — по доступности).
- Playwright/Browser Use/CodeMode работают; инструменты не потеряны.
- После закрытия браузерной сессии не остаётся Chromium от её process group.

## Rollback

```bash
# backup создан рядом с файлом, имя печатает --apply
cp /home/main/private-config/opencode.jsonc.bak.mcp-hybrid.<timestamp> \
   /home/main/private-config/opencode.jsonc
docker restart opencode-lean
```

Rollback не требует удаления пакетов: старый конфиг снова использует `npx`/прежние команды.
SQLite, очередь, назначения и продукт не затрагиваются.

## Примечания

- `/etc/opencode/opencode.jsonc` внутри контейнера — read-only bind-mount;
  поэтому патчится host-файл `/home/main/private-config/opencode.jsonc`, а не контейнер.
- JSONC-комментарии при применении теряются (semantics сохраняются); backup обязателен.
- Два runtime (`:4096` и `--service`) по-прежнему дают до двух pooled-наборов;
  это не новый слой. Если хотите один runtime — используйте существующий
  `plans/recovery-2026-12-10/recovery-03/R3-03/ops-single-runtime.md`, но это отдельное решение.
- OpenViking не входит в это изменение; его оставшиеся пункты проверяются после
  перезапуска OpenCode (кэшированный `EAI_AGAIN`):
  ```bash
  docker exec opencode-lean bash -lc 'getent hosts openviking; timeout 10 curl -fsS http://openviking:1933/health || true'
  ```
  В сессии `/workspace/adminbot` проверить `openviking_health`/MCP-подключение;
  повторять уже пройденные auth/embedding/память-проверки не нужно.
