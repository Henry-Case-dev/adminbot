# Release 2.58.285 — delivery (production, LP-12-C social control plane)

Дата: 2026-12-01 (UTC, окно 04:5x–05:1x). Хост `192.255.209.205`, каталог `/var/www/admin_bot`,
unit `admin_bot`, публичный вход `https://admin-bot.duckdns.org`. Роль: DevOps.
Telegram-сообщения не отправлялись, LLM-вызовы не выполнялись; живые пробы — только публичные
HTTP-операции `dvach` через штатный bounded-`SafeFetcher` самого приложения.

## 1. Идентичность поставленного кандидата

| Поле | Значение |
| --- | --- |
| Candidate (deployed) | `a4eaebc5e05cc149eec816d405b5efd4d9b661cb` |
| Candidate tree | `b9c1afff384131fe38d42337c68d80b6c51a75a8` |
| Base / предшествующий production | `e556100e09e9f73f97bd3873d0fba4f784bc3a75` (2.58.284, tree `56070ff04c51932a6a9e01dc92ac41fd6b66ef3e`) |
| Review | `plans/reports/release-2.58.285-delta-review-r1.md`, commit `9f51ad26df0742134ca00fab858598f109e782bf`, SHA-256 `a54afe0f77e06c3a7262fa11682c17eb69472c004431a6dd3e6685218698b4aa` (18 815 B) — **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.285` = `a4eaebc5e…` — новая ветка, push **без** `--force`; `git ls-remote origin` вернул ровно этот SHA после push |
| Deploy | `git fetch origin refs/heads/release/2.58.285` → `FETCH_HEAD == candidate` → base является ancestor → `git merge --ff-only a4eaebc5e` → **Fast-forward** → `systemctl restart admin_bot` (04:57:13Z/04:57:14Z) |
| Diff base→candidate | **30 файлов**, `+2685/−17` — совпадает с review (`--shortstat`) |
| Prod после выкладки | `HEAD=a4eaebc5e05cc149eec816d405b5efd4d9b661cb`, `tree=b9c1afff384131fe38d42337c68d80b6c51a75a8`, `git status` — только `?? .cache/` |

Guard-пути в diff: `prompts/` **0**, `media/` **0**, миграции/`migrations/` **0**,
`requirements*`/`pyproject`/lock-файлы **0**. `config/settings.py` — ровно 1 hunk
(`APP_VERSION "2.58.284"` → `"2.58.285"`), прочих правок настроек нет; `plans/progress_scope.json`,
`plans/workflow_state.md`, `AGENTS.md` не тронуты. `.env` sha256 (16) `a490fc0c814143a7` — без изменений
до/после; `.cache/` остаётся единственным untracked (`python-entrypoints`, те же 2 файла).

## 2. Schema / данные

- Миграций нет: `PRAGMA user_version` **51 → 51**, таблиц **134 → 134**, `page_count=1 925 646`.
- `mca_topics` **351 → 351**, `mca_topic_links` **585 → 585** (baseline сохранён).
- `services/database.py` и DDL-файлы в diff отсутствуют.

## 3. Health, версия, unit, журнал

```
/healthz local   = {"status":"ok","version":"2.58.285"}   (×2)
/healthz public  = {"status":"ok","version":"2.58.285"}   (×2)
/api/health local/public = 200 / 200                       (×2)
unit: active, NRestarts=0, ExecMainStartTimestamp=2026-12-01 04:57:14 UTC
runtime import APP_VERSION = 2.58.285 (venv python; файл и рантайм совпадают)
```

Журнал `journalctl -u admin_bot --since 04:57:13Z`: 451 строка, `traceback`/**0**,
`ImportError`/**0**, HTTP **500**/**0**, `[social-control]` предупреждений **0**.
Единственные 2 записи уровня ERROR — `AntiClicheWorker` (Wikipedia `sources_unavailable`/
`fetch_error`) в 05:02; в базовом окне 03:50–04:57 таких же записей ровно **2**, то есть дефект
pre-existing и к LP-12-C не относится. Стартовый период содержит только локальную инициализацию,
регистрацию планировщиков, миграции конфигурации (no-op) и старт polling; вызовов LLM/провайдеров
при старте нет.

## 4. Продуктовые поверхности (локально подписанный admin initData, HMAC `WebAppData`)

Маршруты в `/openapi.json` ровно 4 и с ожидаемыми методами:
`GET /api/search/social`, `POST /api/search/social/probe`, `GET /api/search/social/boards`,
`PUT /api/search/social/dvach/boards`.

| Проверка | Результат |
| --- | --- |
| `GET /api/search/social` без initData | **401** `missing init data` |
| … с non-admin initData (111111111) | **403** `permission denied` |
| … с admin initData | **200**, ключи `ok/effective/master/section/platforms/dvach_boards/outcomes/probe_available/checked_at/chat_id`; `platforms=8`, `outcomes=0`, `dvach_boards={boards:[],count:0,all_boards_allowed:true}` |
| … `?chat_id=5885953495` (свой чат) | **200** `ok=true, master=true, section=true` |
| … `?chat_id=1` (чужой чат) | **403** `permission denied` (канонический ACL, чужой чат аргументом не подставляется) |
| `POST /api/search/social/probe {"platform":"x"}` | **422** `неизвестная площадка для пробы` |
| `POST … {"platform":"dvach"}` | **200** `ok=true, status=ok, latency_ms=1507`; операции `boards:ok, browse:ok, read:ok, search:unsupported, archive:unsupported` — честные статусы, без выдуманных данных |
| повтор пробы сразу же | **429** `повтор пробы чаще 5 секунд` (rate limit работает) |
| проба non-admin | **403** |
| проба с `board=b&thread=abc` | **200**, `latency_ms=1463`, bounded (невалидный thread не превращается в URL) |
| `GET /api/search/social/boards` admin | **200** `ok=true, count=158` (живой каталог) |
| `GET …/boards` без initData / non-admin | **401** / **403** |
| `PUT …/dvach/boards` текущее значение `[]` | **200** `ok=true, rejected=[]` (no-op, конфиг не изменён) |
| `PUT …/dvach/boards ["../../etc","zzz-nonexistent-board"]` | **422** `invalid_boards`, `rejected=[invalid_format, unknown_board]` |
| состояние после невалидного PUT | `before == after` — `{boards:[],count:0,all_boards_allowed:true}`, запись не произведена |
| `PUT …` non-admin | **403** |
| `PUT …` с лишним полем | **422** `extra_forbidden` (Pydantic `extra="forbid"`) |
| эхо секретов | в payload статуса (3 877 B) и пробы нет `API_TOKEN`/`POSTGRES*` — **чисто** |

Сервер отдаёт байт-идентичные кандидату ассеты:

```
/web/app.js       served sha256(16)=d1190866e6c82ac3 == blob HEAD (exact)
/web/index.html   served == blob c подстановкой __APP_VERSION__→2.58.285 (cmp OK, 1 614 724 B)
                  содержит «Социальные источники» — 4 вхождения
/static/app.css   served == blob c подстановкой версии (541 307 B, match)
/web/static/app.css raw == blob sha256(16)=22c6bbbad009a43e
```

`services.mca_events.REASON_CODES` (read-only import) — **360**, включая
`board_not_allowed`, `no_native_search`, `no_native_archive`. Новых сетевых вызовов при старте нет;
ответов 500 за окно деплоя нет ни в журнале, ни в проверенных маршрутах.

## 5. Диск и гигиена production

- До/после: `/` 99G, занято **54G (58%)**, свободно **40G**.
- `python manage.py disk audit`: `total_bytes=19.5 GiB`; `db_backup` count 1 (6.9 GiB — дневная копия
  `local_database_20261201.db`), `deploy_backup` count 2 (12.7 GiB, `predeploy-258257/258258`), pool уже
  на `keep=2`.
- `manage.py disk cleanup` (dry-run): `candidates=0`; `--apply`: `deleted=0, skipped=0, errors=0` —
  удалять было нечего, лишних копий не создавалось.
- Временные файлы проб (`/tmp/lp12c_probe.py`, `/tmp/p2.py`, `/tmp/p3.py`, `/tmp/p4.py`,
  `/tmp/idx*`, `/tmp/css_*`) удалены в тех же сессиях; `ls /tmp` подтверждает отсутствие остатков.
  Полных копий БД этим деплоем не создавалось.

## 6. Откат

Изменений схемы, данных, промптов и media нет, поэтому откат — code-only:

```
cd /var/www/admin_bot
git reset --hard e556100e09e9f73f97bd3873d0fba4f784bc3a75   # 2.58.284
systemctl restart admin_bot
```

После отката проверить `/healthz` (ожидается `2.58.284`), `systemctl is-active admin_bot`,
`PRAGMA user_version` (остаётся 51) и `mca_topics/mca_topic_links`. Бэкап БД для отката не требуется:
ни один маршрут этого релиза не пишет схему/данные, единственная возможная запись — список досок
(в этой выкладке не менялся, `[]`).

## 7. Честные ограничения

- `.deploy/release.json` остаётся от 2026-11-29 (`2.58.275`, `deployed_sha=9923cc41…`), в `.env` нет
  `ADMINBOT_DEPLOYED_SHA`; это **pre-existing** состояние (так же закрывались 2.58.276–2.58.284), не
  следствие этой выкладки. Поэтому self-diag identity покажет `local_unverified/mismatch`, а фактическая
  identity доказана напрямую: HEAD+tree, `APP_VERSION`, `/healthz`, байт-идентичные ассеты и
  неизменная схема. Манифест не переписывался задним числом, чтобы не создать ложную цепочку
  `previous_*` и состояния `process_predates_deploy`.
- Чековые значения пробы (`latency_ms`, `ok/status`) зависят от доступности `dvach` в момент вызова;
  проверено «здесь и сейчас», долговременная доступность внешнего источника не гарантируется и не
  является условием этого релиза.
- Визуальная приёмка вкладки «Социальные источники» выполнена Reviewer на кандидате (Playwright +
  Browser Use, evidence в `plans/features/epic-living-personality/evidence/lp-12-c/`); в этой выкладке
  повторно не запускалась, но прод отдаёт байт-идентичные `index.html`/`app.js`/`app.css`.
- Живой Telegram-сценарий не запускался намеренно (задача без Telegram-отправок); RBAC/лимиты
  проверены подписанным initData на реальном процессе.

## 8. Итог

Release **2.58.285** (`a4eaebc5e…`, tree `b9c1afff…`) развёрнут на production из опубликованного
ref `release/2.58.285` fast-forward'ом; прод работает на этом SHA, `/healthz` = `2.58.285` локально и
публично (дважды), unit active/`NRestarts=0`, схема 51/134 и counts данных не изменились, четыре
новых маршрута отвечают по контракту (401/403/200/422/429), проба честная и ограниченная, сохранение
досок валидируется и не портит прежнее значение, ассеты байт-идентичны кандидату, `REASON_CODES=360`,
500/traceback нет. Откат — code-only на `e556100e0`.
