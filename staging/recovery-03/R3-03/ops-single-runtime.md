# R3-03 / ops — один рантайм, владеющий MCP location-сервисами

Это **эксплуатационное** требование к staging-исправлению. Конфиг-патч сам по себе не убирает
дубли, если в контейнере работают два независимых OpenCode-сервера: каждый строит свои
location-сервисы (и свои MCP-комплекты) из одной БД.

## Факт

На снимке 2026-12-11 06:40 одновременно:

- `pid 7` — `/usr/local/lib/node_modules/@opencode/cli/bin/opencode.exe serve --hostname 0.0.0.0 --port 4096`
  (entrypoint контейнера, env кеша `/home/node/.cache/uv`, `/home/node/.npm`).
- `pid 757` — `.../opencode.exe serve --service` (managed service, `service.json`,
  env кеша `/scratch/cache/uv`, `/scratch/cache/npm`).

Оба — OpenCode 2.5.0, оба читают `opencode.db` и `/etc/opencode/opencode.jsonc`.
В `/workspace/adminbot` жили **два** комплекта MCP: `pid 7` (частичный: duck/seq/fs/memory/browseruse)
и `pid 757` (полный). `project.time_active` для `/workspace` и `/home/node/.config/opencode`
обновился в 06:25:32 без сессий — startup/активация проекта подняла MCP-комплекты.

## Требование

Location-сервисами (MCP, PTY, workspace) владеет **ровно один** процесс. Второй HTTP-вход,
если он нужен GUI, должен быть **прокси** к этому процессу, а не второй `serve`.

## Вариант A (рекомендуемый)

Оставить managed service (`serve --service`, `pid 757`) единственным рантаймом.

- Убрать из container entrypoint строку `opencode serve --hostname 0.0.0.0 --port 4096`.
- Если GUI/внешний клиент требует фиксированный `:4096`, поставить перед сервисом
  TCP/HTTP-прокси (nginx/socat) на `:4096` → URL из
  `~/.local/state/opencode/service.json` (loopback), без второго OpenCode.
- CLI-сессии продолжают ходить в сервис штатно (`opencode` сам находит `service.json`).

## Вариант B (если нужен именно :4096 как сервер)

Оставить только `serve --hostname 0.0.0.0 --port 4096`, а managed service не запускать:

```bash
opencode service stop          # остановить 757 (после окна/подтверждения)
# CLI направлять на единственный сервер:
#   opencode --server http://127.0.0.1:4096 ...
# или через поддерживаемый env OPENCODE_SERVER (проверить в вашей сборке)
```

Проверить, что CLI не поднимает service автоматически (в `service.json` нет второго pid),
и что `/api/info` отдаёт один и тот же pid.

## Проверка

```bash
# кто реально владеет сервисом
cat ~/.local/state/opencode/service.json   # только version/url/pid, без password
# один ли слушатель и один ли pid
ss -ltnp 2>/dev/null | grep -E ':4096|:49374'
pgrep -af 'opencode(\.exe)? serve'

# дубли location-сервисов: один комплект на каталог, не два
python3 - <<'PY'
import os, collections
def cmd(p):
    try: return open(f'/proc/{p}/cmdline','rb').read().replace(b'\0',b' ').decode()
    except: return ''
def cwd(p):
    try: return os.readlink(f'/proc/{p}/cwd')
    except: return '?'
def ppid(p):
    try: return int(open(f'/proc/{p}/stat').read().split(')')[-1].split()[1])
    except: return None
roots=[p for p in (int(d) for d in os.listdir('/proc') if d.isdigit())
       if cmd(p).startswith(('npm exec','/opt/uv/bin/uv'))]
by=collections.Counter((ppid(p), cwd(p)) for p in roots)
for k,v in by.items():
    if v>6: print('DUP?',k,v)   # 6 серверов на location — норма
print('roots',len(roots),'locations',len({cwd(p) for p in roots}))
PY
```

Ожидание: `DUP?` не печатается; число roots = 6 × число активных location
(при выключенном `playwright`/`browseruse` — меньше).

## Риск/откат

- Вариант A меняет container entrypoint (вне репозитория). Нужен maintenance-рестарт
  контейнера; сессии и БД сохраняются.
- Откат: вернуть entrypoint/прокси в исходное состояние и перезапустить контейнер.
- Не делать это «на горячую» в текущей сессии и не убивать `pid 7`/`pid 757` вручную:
  это чужие серверные процессы. Изменение — только через штатный launch config владельца.
