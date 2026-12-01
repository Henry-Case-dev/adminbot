# Release 2.58.287 — delivery (production, AR-C2 typed plan binding, inert)

Дата: 2026-12-01, окно 06:17–06:27 UTC. Хост `192.255.209.205`, каталог `/var/www/admin_bot`,
unit `admin_bot`, публичный вход `https://admin-bot.duckdns.org`. Роль: DevOps.
Telegram-сообщения не отправлялись, LLM-вызовы не выполнялись; все продуктовые пробы — read-only.

## 1. Идентичность поставленного кандидата

| Поле | Значение |
| --- | --- |
| Candidate (deployed) | `3eb6a86d00307c8480b5414d2be1fff2db2ca1fe` |
| Candidate tree | `0ae036ffe06c934ceefac4e74ab798ea87ca1d03` |
| Base / предшествующий production | `56b82ab2621e2d2e3144e61fecff6569ed0bfb83` (2.58.286, tree `7c64d1391c2b0d1826d8a82477b12e43f2b0f7ea`) |
| Review | `plans/reports/release-2.58.287-delta-review-r1.md`, commit `cfdb24502513d81a0e8caafed3e9150dfef0682a`, SHA-256 `da94de33d33fb93316fb885a272f8a68bce05f997f91d320937c276dcdc8185e` (пересчитан на месте) — **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.287` = `3eb6a86d0…`, push **без** `--force` (новая ветка); `git ls-remote origin` вернул ровно этот SHA |
| Deploy | `git fetch origin refs/heads/release/2.58.287` → `FETCH_HEAD == candidate` → base является ancestor → `git merge --ff-only 3eb6a86d0` → **Fast-forward 56b82ab26..3eb6a86d0** → `systemctl restart admin_bot` (06:22:49Z) |
| Prod после выкладки | `HEAD=3eb6a86d00307c8480b5414d2be1fff2db2ca1fe`, `tree=0ae036ffe06c934ceefac4e74ab798ea87ca1d03`, `git status` — только `?? .cache/` (`python-entrypoints`) |
| Diff base→candidate | **9 путей**, `+817/−21` — совпадает с review (`--numstat` построчно) |
| Патч продукта | `git diff --binary 56b82ab26 3eb6a86d0 -- <3 AR-C2 пути>` = **42 652 B**, SHA-256 **`18a567e39dca1df695a7dbad13d2cd21b873c3784c04183e449584e9e0695113`** (сырые байты через `subprocess`, совпадает с review) |

Guard-пути в diff: `prompts/` **0**, `media/` **0**, `migrations/` **0**, `requirements*`/`pyproject`/lock **0**,
`.env` **0**. `config/settings.py` — ровно 1/1 (литерал версии), прочих правок настроек нет.
`.env` sha256 (16) `a490fc0c814143a7` — без изменений до/после; `.cache/` остаётся единственным
untracked. `git diff --check 56b82ab26 HEAD` — **EXIT 0**.

## 2. Schema / данные

- Миграций нет: `PRAGMA user_version` **51 → 51**, таблиц **134 → 134**.
- `mca_topics` **351 → 351**, `mca_topic_links` **585 → 585** (baseline сохранён).
- `services/database.py` и DDL-файлы в diff отсутствуют; новых копий БД деплой не создавал
  (`deploy_backup` остаётся 2 от 27.11).

## 3. Health, версия, unit, журнал

```
/healthz local   = {"status":"ok","version":"2.58.287"}  code=200   (06:22:53Z)
/healthz public  = {"status":"ok","version":"2.58.287"}  code=200   (06:22:53Z, 06:23:49Z, 06:24:33Z)
/api/health local/public = 200 / 200
unit: active, NRestarts=0, ExecMainStartTimestamp=2026-12-01 06:22:49 UTC
runtime import APP_VERSION = 2.58.287 (venv python; файл и рантайм совпадают)
```

Две публичные пробы с интервалом **100 с** (06:22:53Z → 06:24:33Z) — обе 200/`2.58.287`.
Журнал `journalctl -u admin_bot --since 06:22:49Z`: **215 строк**, `traceback`/**0**, ` ERROR `/ **0**,
` 500 `/ **0**, `ImportError`/**0**, `AttributeError`/**0**, упоминаний `action_runtime`/`tool_loop`/**0**.

База для сравнения (окно 3 ч до деплоя): 12 046 строк, 5 строк `Traceback`, 6 записей `ERROR`
(`services.anticliche_worker`, `pipeline_step`) и 0 × `500` — это **pre-existing** записи, к AR-C2
не относятся и релизу не приписаны.

Стартовый период содержит только инициализацию, config-migrations (no-op), регистрацию
планировщиков и старт polling; новых LLM/сетевых вызовов нет. Строка `[random_source] startup`
присутствует и на предыдущей загрузке (05:32:40Z) — поведение неизменно, модуль релизом не затронут.

## 4. Инертность AR-C2 (read-only пробы на развёрнутом дереве)

Дифференциальная проба: `services/tool_loop.py` базы (`56b82ab26`) загружен отдельным модулем
рядом с развёрнутым, на одном production-shaped плане без `bind`
(`fetch_article` ×2 + `execute_web_search`, все `optional`, `depends_on: []`):

| Проверка | Результат |
| --- | --- |
| Эффективная проекция плана (5 ключей шага) | `5ba4effe76d1d516` на базе и на кандидате → **EFF_EQUAL True** |
| Сырой нормализованный план | различается только добавленным `bind: {}` (`BASE_RAW 5ba4effe…`, `CUR_RAW e9381f7e…`) |
| `bind` во всех шагах пуст | **True**; в базе ключа нет |
| `normalize_tool_plan(None)` / `[]` | равенство с базой — **True** |
| `REASON_CODES` (action_runtime) | множество идентично базе: `cycle, invalid_dependency, missing_output, ref_out_of_scope, type_mismatch` |
| `services.mca_events.REASON_CODES` | **360** (без изменений) |
| `TOOL_CALLING_TOOLS` | **19**, hash `cc70baf5aa80c05f` (порядок канона не менялся) |

Продюсеры/потребители (census по развёрнутому дереву, non-test):

- шаги плана эмитят только `services/response_extent.py` (`build_tool_plan`) и `services/direct_execution.py`,
  и только с `failure_policy: "optional"`; `"bind"` вне `services/tool_loop.py` — **0 вхождений**,
  то есть ни один планировщик не создаёт `bind`/`required`;
- `publish_outputs(` — **нет** non-test вызовов; `resolve_output(` — только `services/tool_loop.py:1643`;
  `take_outputs(` — только `services/tool_loop.py:2310`;
- `tool_plan=None` fast-path не затронут: хунки diff — импорты (`+Mapping`, `+action_runtime`),
  `normalize_tool_plan` + bind-хелперы (1437–1502) и исполнение (2016–2188); ветка `None` вне diff.

Вывод: на текущих продюсерах поведение прода байт-идентично 2.58.286; `required`/`bind`-семантика
недостижима, пока C3/C6 не добавят продюсеров.

## 5. Диск и гигиена production

- `/` 99G: занято **54G (58%)**, свободно **40G** — до и после.
- `manage.py disk audit` (read-only): `total_bytes=19.5 GiB`; `db_backup` count 1 (6.9 GiB —
  дневная `local_database_20261201.db`), `deploy_backup` count 2 (12.7 GiB, `predeploy-258257/258258`),
  пул уже на `keep=2`.
- `manage.py disk cleanup` (dry-run): `candidates=0`; `--apply`: `deleted=0, skipped=0, errors=0`.
- Временные файлы пробы (`/tmp/tl_base.py`, `/tmp/ar_base.py`, `/tmp/arc2_probe.py`, `/tmp/arc2_journal.txt`)
  удалены в той же сессии; `ls /tmp` подтверждает отсутствие остатков. Полных копий БД не создавалось.

## 6. Откат

Изменений схемы, данных, промптов и media нет — откат code-only:

```
cd /var/www/admin_bot
git reset --hard 56b82ab2621e2d2e3144e61fecff6569ed0bfb83   # 2.58.286
systemctl restart admin_bot
```

После отката проверить `/healthz` (`2.58.286`), `systemctl is-active admin_bot`, `PRAGMA user_version`
(остаётся 51), `mca_topics`/`mca_topic_links` (351/585). Бэкап БД для отката не требуется.

## 7. Честные ограничения

- Живой Telegram-сценарий намеренно не запускался: пользовательского пути у AR-C2 нет
  (`bind` не эмитится, `publish_outputs` не вызывается), поэтому внешне видимых изменений нет.
- Полный `pytest tests` на проде не прогонялся; использованы назначенные профили review и
  дифференциальная проба на реальном развёрнутом коде.
- `.deploy/release.json` не переписывался (pre-existing манифест от 2026-11-29); identity доказана
  напрямую: HEAD+tree, runtime `APP_VERSION`, `/healthz` локально и публично, неизменная схема.
- Инертность доказана для текущих продюсеров; `required`-блокировка станет достижимой только
  вместе с продюсерами C3/C6 и подлежит проверке в их релизах.

## 8. Итог

Release **2.58.287** (`3eb6a86d0…`, tree `0ae036ffe…`) развёрнут на production из опубликованного
ref `release/2.58.287` fast-forward'ом; прод работает на этом SHA, `/healthz` = `2.58.287` локально
и публично (пробы с интервалом 100 с), unit active/`NRestarts=0`, схема 51/134 и counts данных
не изменились, поведение обычных планов и `tool_plan=None` байт-идентично базе, `REASON_CODES`
360 / канон 19 без изменений, новых ошибок/500/traceback нет, диск в норме, откат — code-only.
