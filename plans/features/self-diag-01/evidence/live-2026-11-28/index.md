# SELF-DIAG-01 — read-only live-проверка оставшихся строк (2.58.274), 2026-11-28

- **Хост:** `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`
- **Задеплоено:** `731a7e51cdb747fb3c0507ec80b885e4217766b0`, ветка `release/2.58.274`, tree `16d79f70…`, версия **2.58.274**
- **Снимок:** `raw/live-probe.json` (captured 2026-11-28T11:07:51Z), `raw/turn-probe-summary.json` (11:09:40Z), `raw/postcheck.json` (после прогонов)
- **Скрипты:** `raw/_live_probe.py`, `raw/_turn_probe.py`, `raw/_postcheck.py`
- **Режим:** только GET (HMAC init-data, admin) и чтение БД: PostgreSQL `SELECT`, SQLite `mode=ro` + `PRAGMA query_only=ON`, `journalctl`; никаких записей, сообщений в чаты, изменений настроек и запусков диагностических прогонов.
- **Строк в работе:** 8 со статусом `READY_FOR_LIVE` (`SD1-SEM-08`, `SD1-D5-05`, `SD1-D6-02`, `SD1-GRAL-06`, `SD1-D6-04`, `SD1-D6-06`, `SD1-D6-19`, `SD1-D7-03`).

## Таблица: строка → проверка → факт → вердикт

| req_id | что проверялось (read-only) | фактический результат на 2.58.274 | verdict |
|---|---|---|---|
| `SD1-SEM-08` (D3) | `GET /api/direct/turn-diagnostics?include_text=1` по чатам владельца и группы; поиск post-deploy хода с контекстом | owner-чат: `available=true`, но оба хода (`ts` 1795681941 / 1794975356 = 26.11 / 18.11) **до релиза** и без проекции `context`/`selection`/текста; группа: `available=false, reason=no_turn_traces`. Живого post-deploy хода с follow-up нет | **остаётся READY_FOR_LIVE** — нет реального post-deploy хода, по которому можно судить следование контексту |
| `SD1-D5-05` (D5) | `mca_events`: `prompt_readback_requested` / `allowed` / `denied` за всё время и за 24 ч; `event_counts` в `/api/status/self-diagnosis` | `0` событий за всё время (и `0` в 24 ч). Реальный запрос промпта через бот ни разу не происходил | **остаётся READY_FOR_LIVE** — live-триггер («первый реальный запрос промпта») не наступил |
| `SD1-D6-02` (D6) | `checkup_triggered` за 24 ч + последние записи; наличие сохранённого текста отчёта | `0` за 24 ч; последний `checkup_triggered` — id 388251, `ts` 1794914635 (≈17.11), `status=report_sent`; по контракту `mca_events` текст промпта/отчёта **не пишется** | **остаётся READY_FOR_LIVE** — живого ответа Writer после релиза нет, текст не хранится |
| `SD1-GRAL-06` (D6) | то же | то же | **остаётся READY_FOR_LIVE** — нет живого ответа «чекап» после релиза |
| `SD1-D6-04` (D6) | то же | то же | **остаётся READY_FOR_LIVE** — стиль на живых ответах не наблюдался |
| `SD1-D6-06` (D6) | `checkup_triggered` 24 ч; `throttle_state` scope=`checkup`; журнал после рестарта | `0` чекапов за 24 ч; cooldown-строки `throttle_state` есть, но `last_ts` 1794914514 / 1794815905 / 1792776123 (17.11 и раньше) — механизм персистентный и живой, но на 2.58.274 не исполнялся; в журнале только инициализация чекапа (2 строки), 0 cooldown/реакций | **остаётся READY_FOR_LIVE** — нет реального bare-чекапа после релиза (reply/cooldown/busy/время ответа) |
| `SD1-D6-19` (D6) | `analytics` в `/api/status/self-diagnosis` + прямые SELECT по источникам | **инциденты по подсистемам: live, measured=true** — active 3, in_window 6, подсистемы `qnd.event` (1/20 повторов), `summary` (1/3), `vision.media` (1/12), `errors_by_component` `incidents` 4 / `summary` 1. **observed_vs_hypothesis:** `available=true, measured=false, runs=0, reason=no_diagnostic_runs_in_window`, значения `null` (hypothesis честно `available=false, note=no_hypothesis_producer` — вне объёма по контракту). **golden_eval:** `available=false, reason=no_golden_run_recorded` (в 24-ч окне прогона нет; в БД 2 прогона: `37/37, false_diagnosis=0`, `code_sha` `9516c9125…`/`aa4e9098a…` — старше окна и не текущий SHA). **code_checks:** `measured=false, reason=no_reads_in_window` (0 чтений в 24 ч; последние `read_source_verified` — 25.11 и 18.11, `inspect_runtime_called` — 1 раз за 7 дней вне окна). **event_counts:** все 0 | **остаётся READY_FOR_LIVE (частично подтверждена live на 2.58.274)** — 1 из 4 подметрик (инциденты по подсистемам) теперь доказана на задеплоенном SHA; observed-доля, golden-false-diagnosis и wrong-SHA требуют реального диагностического прогона/чтения кода, что read-only проходом недостижимо |
| `SD1-D7-03` (D7) | внешние полномочия в снимке: `code_check` (`source_read_enabled=true`, provider `github`, repo `Henry-Case-dev/adminbot`), журнальный источник чекапа (`systemd … unit=admin_bot.service`), отсутствие отказов прав | неизвестных внешних полномочий не возникло: чтение кода и журнала доступно, запросов «дайте доступ/права» не требовалось; API-ключи/пароли нигде не запрашивались | **остаётся READY_FOR_LIVE** — live-триггер (реальное внешнее полномочие) не наступал |

## Итог

- **Подтверждено фактически (live, 2.58.274):** ветка «реальные инциденты по подсистемам» строки `SD1-D6-19` — аналитика показывает живые инциденты durable-очереди с разбивкой по подсистемам и отдельной осью ошибок (`raw/live-probe.json` → `http.self_diagnosis.analytics.incidents`).
- **Новых VERIFIED нет:** остальные 7 строк и 3 из 4 подметрик `SD1-D6-19` требуют реального трафика/живого ответа модели/диагностического прогона, которого после релиза 2.58.274 не было (чекапов — 0 за 24 ч, запросов промпта — 0 за всё время, direct-ходов с трассой — 0, чтений кода — 0 за 24 ч). Синтетический трафик в реальные чаты не создавался.
- **Причина не «нет инструментов»**, а отсутствие реального события в окне: все механизмы на месте и честно отдают `null` + `reason` вместо нулей.

## Побочные изменения

Нет. До/после прогонов (см. `raw/live-probe.json` → `settings_before`/`settings_after`, `raw/postcheck.json`):

| проверка | значение |
|---|---|
| `bot_settings` | 558 строк, md5 `6f6d6624f5f676a1f26dc4be75128aed`, `max(updated_at)` `2026-11-27 21:48:55.892740+00:00` — идентичны до и после |
| prompts | 29 ключей, 0 пустых |
| SQLite `user_version` | 50 (без изменений) |
| git на проде | `HEAD=731a7e51c…`, `release/2.58.274`, `dirty_tracked` пусто |
| unit | `active`, `NRestarts=0` |
| journal с 11:00 | 0 traceback, 0 CRITICAL |
| временные файлы | 0 |

## Health / версия (после проверок)

```
healthz local : {"status":"ok","version":"2.58.274"}
healthz public: {"status":"ok","version":"2.58.274"}
unit active, NRestarts=0, disk 44G free (54%)
```

## Ограничения прохода

- Читались только последние 24 ч аналитики и последние записи `mca_events`; исторические прогоны golden (2 шт.) не перезапускались — это была бы запись.
- Тексты сообщений не выгружались: `include_text=1` анализировался в процессе, в evidence попали только длины/дайджесты/булевы (`raw/turn-probe-summary.json`).
- fail2ban: 5 SSH-сессий, каждая с интервалом ≥70 с (2 первых — отладка самого скрипта до чтения данных:
  `APP_VERSION` не в объекте Settings, настройки лежат в PostgreSQL, а не в SQLite; после каждой правки пауза ≥80 с),
  без перебора логинов и без ретраев после отказа auth.
