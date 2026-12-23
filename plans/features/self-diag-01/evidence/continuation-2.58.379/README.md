# SELF-DIAG-01 — continuation 2.58.379: сверка оставшихся 22 строк

- **Задача:** `self-diag-01` (owner epic SELF-DIAG-01 FINAL v2.0), продолжение после production `2.58.379` + исправление review-блокера `SD1-D6-12`.
- **Ветка / worktree:** `feature/self-diag-01-continuation` в `/scratch/worktrees/b09e23f3a1543f6e/self-diag-01-0ccfa8fbf52b-320654fe`.
- **База / deployed production:** `2.58.379`, evidence HEAD `0c62a5d3b8d39b68768364281715a0a4fcea0f0e`, deployed runtime `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` (tree `2ecc304e557774f167bd4239e65561baab220652`; различия HEAD↔deployed — только evidence-файлы).
- **Кодовые коммиты продолжения (выложены в 2.58.380 @ `ea59aa85e`; независимые review PASS):**
  - `2dd98332b10bef7e50909c2c1ca3b5eab0f164ac` — D4-09/D6-07 bounded commit metadata + stale test doubles (независимо проверен PASS в review);
  - `0799a74e22d88f4ebcb8cc1c3215f5088280a6b7` — D6-12: реальная identity локального log backend отдельно от GitHub code-check state (API + UI + tests).
- **Post-deploy 2.58.380 (2026-12-23T03:13Z):** релиз `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (tree `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`, branch `release/2.58.380-selfdiag`, metadata commit `9e30ab3c1b9b2c57cdd35a96ffc463b3ba1b30d4`) выложен на production 2.58.379 `d6704b5c1`; live read-only `/api/status/self-diagnosis` и live Overview `/web/#/` 1440/390 показывают отдельные `log_backend=systemd_journal/admin_bot.service` и `code_check=github`; `SD1-D6-12` → **VERIFIED**, итог **125 VERIFIED / 11 READY_FOR_LIVE**. Подробности — §5 и `evidence/release-2.58.380-selfdiag/DEPLOY_FINAL.md`.
- **Машиночитаемая сводка:** `checks.json`; свежие скриншоты: `status-1440.png`, `status-390.png` (блок «Самодиагностика» прокручен в видимую область), `access-1440.png`, `access-390.png`.
- **Время production read-only срезов:** 2026-12-23T02:16Z/02:18Z/02:20Z (первичный проход), 2026-12-23T02:42:47Z (повторный read-only probe после review), UI render — локально на ветке. Секреты и приватные тексты чатов не выводились и не сохранялись.

## 1. Что фактически проверено на 2.58.379 / локально

Production-проверки были **только read-only**: GET loopback API (HMAC init-data), SQLite `mode=ro` + `PRAGMA query_only=ON`, PostgreSQL `SELECT`, `journalctl --since`, чтение git/манифеста, systemctl/proc-cgroup. Рестарт, запись настроек, отправка Telegram-сообщений, golden-запись в production и правки production-данных **не выполнялись**. `bot_settings` fingerprint до/после совпал (`589` строк, md5 `a05fc21bb149231a0fcfad0ace67022d`, `max_updated_at 2026-12-22 05:44:26.616291+00:00`).

### 1.1 Identity и состояние production

- `.deploy/release.json`: `deployed_sha=d6704b5c13c7ab857fb5b0df0bedce9c60a68162`, `version=2.58.379`, `deployed_at=2026-12-23T01:55:59.427003Z`, `effect=deploy`, `dirty_tracked=false`.
- Git checkout: HEAD `d6704b5c…`, branch `release/2.58.379-final`, tracked dirty пусто, tree `2ecc304e…`.
- Unit `admin_bot`: active, MainPID `3618808`, `NRestarts=0`; loopback/public `/healthz` — HTTP 200 `{"status":"ok","version":"2.58.379"}`; SQLite `user_version=66`; таблиц 173; среди диагностических таблиц только контрактно-аддитивная `self_diag_samples` (v49).
- Фактическая identity лог-бэкенда **самого работающего бота** (read-only `systemctl show -p Id --value admin_bot` → `admin_bot.service`; `/proc/3618808/cgroup` → `/system.slice/admin_bot.service`): `kind=systemd`, `backend=systemd_journal`, `unit=admin_bot.service`. Вызов `detect_runtime()` внутри SSH-сессии отражает shell-scope (`session-*.scope`) и для identity бота не использовался.

### 1.2 Что нашлось и исправлено (включая review-блокер D6-12)

1. **`SD1-D4-09` / `SD1-D6-07` (код-фикс `2dd98332b`, независимо проверен PASS):** на 2.58.379 `collect_for_checkup()` не передавал `include_commits`, а `_probe_deploy_identity` терял результат `recent_commits`. Исправлено через существующий `deploy.identity` probe: `include_commits=True` только в explicit-чекапе, bounded `recent_commits(limit=5)` с внутренним git timeout, структурированные `commits` + скалярные `commits_attempted/code/count/latest_sha/summary`, редакция subject, честный `not_checked` при отказе/таймауте. Новых агентов/loop/стора/DDL/флагов нет.
2. **`SD1-D6-12` review-блокер (код-фикс `0799a74e2`; выложен в 2.58.380, production proof подтверждён):**
   - **Дефект на production 2.58.379:** `/api/status/self-diagnosis` не содержал поля identity лог-бэкенда (`has_log_backend=false`; ключи: analytics/available/chat_id/code_check/generated_at/integrations/jobs/missing_evidence/resources/runtime/sources/storage_text/window). `web/index.html` печатал `code_check.provider` как `лог-бэкенд: github`, то есть GitHub source-code provider выдавался за log backend. Старый 1440-скриншот не показывал блок.
   - **Исправление в `0799a74e2`:** `CheckupLogsFetcher.backend_identity()` отдаёт структурную безопасную identity реального локального backend (`available`, `kind`, `backend`, `unit`, `source`, `reason_code`, последние `last_state/last_journal_state/used_fallback`; без env-маркеров/путей/секретов). `GET /api/status/self-diagnosis` получил отдельное поле `log_backend` (systemd_journal/container_stream_or_ledger/standalone_stream_or_ledger или честное unavailable/unknown); `code_check` остался отдельным полем GitHub code-check state. UI показывает **раздельно** «Лог-бэкенд: системный журнал systemd (admin_bot.service)» и «Проверка кода: GitHub · чтение кода: включено · repo: …»; при отсутствии/неизвестности — «неизвестно», никогда не GitHub.
   - **Тесты:** `tests/test_checkup_logs_fetcher.py` (structured identity systemd/container/standalone/unavailable, отсутствие marker-утечек, last_state), `tests/test_checkup_contract.py` (API payload: `log_backend` отдельно от `code_check`; unavailable не github; статическая проверка шаблона), новый `tests/js/self_diag_log_backend_test.js` (JS helpers + шаблон, проверка раздельных подписей).
   - **Production-статус:** на срезе 2.58.379 `0799a74e2` не был выложен (payload без `log_backend`, старая подпись); после релиза 2.58.380 @ `ea59aa85e` production read-only GET вернул `log_backend=systemd_journal/admin_bot.service` отдельно от `code_check=github`, live Overview 1440×900 и 390×844 отрисовал оба поля видимо в viewport (`Лог-бэкенд: системный журнал systemd (admin_bot.service)` / `Проверка кода: GitHub · чтение кода: включено · repo: Henry-Case-dev/adminbot`), 0 overflow/page errors, benign только `/favicon.ico` 404, GET-only; `SD1-D6-12` переведён в **VERIFIED** (см. §5 и `checks.json` → `postdeploy_2_58_380`).
3. **Устаревшие test-двойники (не дефект продукта):** исправлены в `2dd98332b` (`test_selfdiag_ac11_config_uptime` `_no_health` kwargs, `test_checkup_contract` `_FakeLLM.generate` kwargs, `test_deploy_identity_d4b` ожидание `provider_unavailable/self_source_unavailable`).
4. **Evidence/status inconsistencies (исторические записи сохранены):**
   - карта в текущем дереве сохраняет историческую привязку 2.58.198; новые production-проверки 2.58.379 добавлены в `continuation_2_58_379` / continuation-evidence записи;
   - **31** путь исторических evidence-артефактов, на которые ссылаются required-строки карты, отсутствует в текущем дереве 2.58.379. Из них **30** совпадают с sha256 карты по точному пути в Git-истории: 28 прежних (включая все 10 review/binding/deploy-артефактов, отмеченных независимым review), а также `plans/features/self-diag-01/plan.md` и `plans/features/self-diag-01/slice-graph.json` в истории `e0ab96f5…`; 31-й (`plans/features/self-diag-01/evidence/d0-discovery.md`, map sha `4f891cd2…`) совпадает по содержимому с `plans/features/self-diag-01/d0-discovery.md` в истории `33812f43…` (30/31 exact-path, 31/31 content-match). Полный перечень и статусы — в `checks.json` → `missing_historical_artifact_paths`; артефакты не подделывались и не копировались;
   - `SD1-GRAL-04` присутствует двумя обязательными source-line (L00100 и L00507) — обе обновлены одинаково;
   - **audit counts (согласовано с checks.json):** на момент повторного read-only probe `/api/access/diagnostic_policy/audit?limit=50` вернул **10** metadata-записей (`checks.json` → `production_read_only.audit.count=10`), а `policy.effective_state.audit_records=9` на момент снимка policy (последовательные read-only GET; счётчик in-memory растёт от решений доступа). Старое расхождение «README 8 vs checks 6» устранено: README/карта больше не заявляют устаревшее число, оба фактических значения указаны раздельно.
5. **Prompt ownership/история:** production `prompts.checkup_system_prompt` factory sha256 `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052` (3462 chars), активная ручная ревизия владельца от 2026-12-15 `rev:449c66de9c69` (sha12 `2194ecf0eb19`, 2728 chars, `effective_origin=global/effective_status=matched`); в истории чата сохранена прежняя ручная версия `rev:d31300ef35a0` (`31d175065461`, 12469 chars, 2026-11-14). Деплой 2026-12-23 не создал ревизию/активацию checkup-промпта: новые PG-записи 01:56:23 относятся только к `shop.moderation.intent` и `shop.task_plan`; максимум `checkup.base.system` — 2026-12-15 17:44:08Z. Addendum изменён ранее owner-поручением 2026-12-15; сам `prompts.checkup_system_prompt` байт-в-байт не тронут.

6. **Legacy-fallback hardening note (nonblocking, docs-only):** в `web/api/routes.py` fallback `_self_diag_log_backend` вызывает `fetcher.describe_source()`, если у переданного объекта нет `backend_identity` или он упал; для синтетического legacy-объекта с marker в `describe_source()` marker мог попасть в поле `source`. Реальный production-путь всегда использует `CheckupLogsFetcher` с `backend_identity()` и внутренней обработкой исключений (review round2 `PASS`); в релизе 2.58.380 продукт-код не менялся, отмечено как отдельное follow-up hardening (убрать marker из fallback `source`), не блокер `SD1-D6-12`.

### 1.3 Прогоны

- **Focused pytest** (20 файлов self-diag/checkup/policy/analytics/UI-read/evidence/golden/source-reader): **617 passed, 0 failed** (`checks.json` → `focused_tests`); запуск на `0799a74e2`.
- **JS/UI tests:** `node tests/js/self_diag_log_backend_test.js` → `SELF-DIAG-LOG-BACKEND-UI-OK`; `node tests/js/self_diag_hard_rules_text_test.js` → OK; `node tests/js/app_methods_dup_keys_guard_test.js` → `METHODS-DUP-KEYS-OK blocks=11 keys=2527 duplicate-problems=0 behavioral=ok`; `node --check web/app.js` → OK.
- **Compile / diff:** `python -m compileall -q` по изменённым файлам — OK; `git diff --check` — OK.
- **Golden dry-run:** `python -m scripts.record_self_diag_golden --dry-run` → `cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0 code=0799a74e2… dirty=False`; запись в БД не выполнялась.
- **Production read-only probe (02:42:47Z):** identity/self-diagnosis/config/policy/explain/audit/DB/PG; подтверждено, что deployed 2.58.379 ещё без `log_backend` (это residual D6-12), `pg_unchanged=true`.
- **Rendered UI (кандидатная ветка `0799a74e2`, production read-only payloads + фактическая identity сервиса `admin_bot.service`):** 1440×900 и 390×844; блок «Самодиагностика» прокручен в viewport; `data-self-diagnosis-log-backend` = «Лог-бэкенд: системный журнал systemd (admin_bot.service)», `data-self-diagnosis-code-check` = «Проверка кода: GitHub · чтение кода: включено · repo: Henry-Case-dev/adminbot»; оба поля видимы в viewport (`log_backend_visible_in_viewport=true`, `code_check_visible_in_viewport=true`); overflow 0; page_errors 0; 0 POST/PUT; 0 secret markers. В 1440 осталась одна benign console-запись 404 статического ресурса без failed_requests/posts; целевые блоки отрисованы. Скриншоты — в этом каталоге.
- **AST/архитектурный аудит:** один `DiagnosticCollector`, один `ToolRouter`, один `chat_with_tools` (`services/tool_loop.py`), `collect_for_checkup` определён один раз и вызывается только из `handlers/checkup.py` и `services/tool_router.py`; новых агентов/оркестраторов/tool-loop/телеметрийных сторов нет; `shell=True`/динамического eval/exec/SQL от модели нет; subprocess — только существующие фиксированные argv (`deploy_identity` git, `runtime_probes` systemctl show, `system_logs_fetcher` journalctl с фиксированным argv). `self_diag_samples` — существующая контрактная аддитивная таблица D6-20 (v49).

## 2. Таблица по 22 оставшимся строкам карты (22 item = 21 уникальный req_id + дубль L00507)

В `requirements-map.json`: **125 VERIFIED / 11 READY_FOR_LIVE** из 136 required (после post-deploy production proof 2.58.380 `SD1-D6-12` переведён в VERIFIED; остальные 11 строк — live/conditional residual). Исторические доказательства сохранены.

| source_id (line) | req_id / slice | результат на 2.58.379 / локально | residual / resume |
|---|---|---|---|
| L00029 (29) | `SD1-GRAL-01` / D7 | **VERIFIED.** Production 2.58.379 @`d6704b5c`; AST/inventory: 1 DiagnosticCollector, 1 ToolRouter, 1 chat_with_tools, 1 `collect_for_checkup`; production table inventory — только `self_diag_samples`; опасных shell/eval/exec/SQL нет. | Нет блокера. |
| L00093 (93) | `SD1-EVD-01` / D3 | **VERIFIED.** Оба входа (`handlers/checkup.py` `_collect_checkup_facts`, `services/tool_router.py::_get_bot_health`) вызывают один `DiagnosticCollector.collect_for_checkup`; тесты shared-collector/checkup-path прошли (617 passed); deployed carrier code совпадает (кроме commit-metadata fix `2dd98332b`, не меняющего seam). | Live Telegram checkup после релиза не запускался (0 `checkup_triggered`/24ч); структурный parity доказан. |
| L00100 (100) | `SD1-GRAL-04` / D7 | **VERIFIED.** Production read-only: `flags.checkup_enabled=true`, `source=global`, `updated_at=2026-09-10T17:17:07Z` (сохранённое значение не сброшено), `effective_runtime=true`, module source global/emergency false/pending_restart false; member diagnostic_policy 403, prompt history 403, prompt value hidden; self-diagnosis member 200 public_tech без секретов; OFF/SHADOW нет. | Нет. |
| L00116 (116) | `SD1-SEM-08` / D3 | **READY_FOR_LIVE (NOT_VERIFIED live semantic).** Код без keyword-роутинга; после 2.58.379 нет живого post-deploy follow-up хода с реальной моделью/контекстом. | Реальный follow-up («а что с голосовыми?»/«посмотри последнюю правку») + direct turn diagnostics на 2.58.379. |
| L00130 (130) | `SD1-D4-09` / D4 | **READY_FOR_LIVE — дефект на 2.58.379, исправлен в `2dd98332b`, выложено в 2.58.380 @`ea59aa85e`.** bounded `recent_commits(limit=5)`, timeout, facts/redaction, честный `not_checked`; тесты fake+real git прошли; deployed file hash совпадает. | Live VPS checkup bundle/identity (explicit checkup не запускался: это Telegram-действие). |
| L00245 (245) | `SD1-D5-05` / D5 | **READY_FOR_LIVE.** Серверная часть (plain text/чанки без LLM-перефразирования, typed auth, ACL/redaction) подтверждена `tests/test_prompt_readback` (в 617 passed) и production ACL (admin history 200, member 403, prompt hidden). Live: 0 событий `prompt_readback_*` в production. | Реальный prompt-readback запрос/выдача/ack в Telegram на 2.58.379. |
| L00282 (282) | `SD1-D7-01` / D7 | **VERIFIED.** Пройдены secret/redaction regression tests (`test_diagnostic_policy.py`, bundle/collector/prompt-readback); production self-diagnosis payload — 0 известных secret values/0 маркеров (`Bearer/sk-/postgresql:///BEGIN/api.telegram.org/bot`); audit/UI — 0 защищённых значений. | Нет. |
| L00335 (335) | `SD1-D6-02` / D6 | **READY_FOR_LIVE (NOT_VERIFIED live Writer).** Backend/промпт-контур и degrade/markers проверены; после 2.58.379 реального ответа Writer нет (0 checkups/24ч; последний 2026-12-15 до релиза). | Живой ответ чекапа с проверкой наблюдения/связи/гипотезы и честности при непрочитанном коде/429/нет прав. |
| L00336 (336) | `SD1-GRAL-06` / D6 | **READY_FOR_LIVE (NOT_VERIFIED live).** Стилевой канон/границы «не выдумывать падение» в коде сохранены; живого ответа «чекап» на 2.58.379 нет. | Живой ответ «чекап» после релиза. |
| L00344 (344) | `SD1-D6-03` / D6 | **VERIFIED.** Production prompt metadata: factory `3140bb364044…` (3462 chars), активная `rev:449c66de9c69` sha12 `2194ecf0eb19` chars 2728 origin manual, `effective_origin=global/status=matched`; история хранит прежнюю owner-ревизию `rev:d31300ef35a0` (`31d175065461`, 12469 chars); деплой не создал checkup-ревизий/активаций (новые PG-записи только `shop.moderation.intent`/`shop.task_plan`), максимум checkup=2026-12-15 < deploy. | Нет; owner сам обновил prompt 2026-12-15, выкладка сохранила. |
| L00345 (345) | `SD1-D6-04` / D6 | **READY_FOR_LIVE (NOT_VERIFIED live tone).** Действующий prompt не смягчён деплоем; addendum лишь делегирует форму/тон системному промпту по owner-поручению 2026-12-15; живых ответов «чекап» после 2.58.379 нет. | Живые ответы на актуальной ревизии/2.58.379. |
| L00351 (351) | `SD1-D6-06` / D6 | **READY_FOR_LIVE.** Handler-тесты (bare/caption, reply, per-chat cooldown, busy, 🗿 при пустом ответе) в 617 passed; bounded commit attempt в `2dd98332b`, выложено в 2.58.380 @`ea59aa85e`. Production: 0 `checkup_triggered`/24ч (последний 2026-12-15). | Живой bare-чекап в личном чате на 2.58.380 (Telegram-действие не выполнялось). |
| L00352 (352) | `SD1-D6-07` / D6 | **READY_FOR_LIVE — частично исправлено в `2dd98332b`, выложено в 2.58.380 @`ea59aa85e`.** Collector читает log/process-memory/disks/jobs/memory-health/providers/incidents/config/identity; commit metadata attempt исправлен и проверен тестами (real git repo: `commits_attempted=True/code=ok/latest_sha`, redaction, честный `not_checked`); deployed file hash совпадает. | Реальный VPS чекап bundle всех источников (explicit checkup не запускался). |
| L00362 (362) | `SD1-D6-12` / D6 | **VERIFIED (post-deploy 2.58.380 @`ea59aa85e`).** Live read-only GET `/api/status/self-diagnosis` HTTP 200 no-store: `log_backend={available:true,kind:systemd,backend:systemd_journal,unit:admin_bot.service,source:"systemd journal (unit=admin_bot.service)"}` отдельно от `code_check={provider:github,repo_origin:Henry-Case-dev/adminbot,source_read_enabled:true}`, `github` в `log_backend` отсутствует; live Overview `/web/#/` 1440×900 и 390×844 показывает оба поля раздельно и видимо в viewport (`Лог-бэкенд: системный журнал systemd (admin_bot.service)` / `Проверка кода: GitHub · чтение кода: включено · repo: Henry-Case-dev/adminbot`), runtime 2.58.380/ea59aa85e, 0 overflow/page errors, benign `/favicon.ico` 404, GET-only. | Нет (proof captured в `evidence/release-2.58.380-selfdiag/DEPLOY_FINAL.md` и `checks.json` → `postdeploy_2_58_380`). |
| L00367 (367) | `SD1-D2-32` / D6 | **VERIFIED.** Production `GET /api/access/diagnostic_policy` admin 200: 9 capability items (PUBLIC_TECH 6, CHAT_SCOPED 2, PROMPT_CONTENT 1), roles 3, actions view/run/edit, `secret_policy` deny/configurable=false, `chat_admin_verification` telegram_get_chat_member/[administrator,creator], `effective_state.secret_class_denied_always=true`; member 403; explain admin `project_owner/verified_owner`, member `unverified`; audit endpoint — **10** metadata-записей на момент probe (только metadata-поля, без prompt body/credential values; `effective_state.audit_records=9` на момент policy-снимка — последовательные read-only GET). Rendered UI 1440/390: 9 карточек, 16 действий, explain участника `Участник / unverified`, аудит-строки, 0 POST/PUT, 0 secret markers. | Нет. |
| L00377 (377) | `SD1-D6-19` / D6 | **READY_FOR_LIVE (partial live).** Production analytics read-only: incidents measured (active 6/in_window 3; qnd.event 5/summary 1; task_supervisor 4/incidents 2), observed_vs_hypothesis measured (runs 5, observed 17/correlated 0/not_checked 1, share 0.9444; hypothesis null no producer), code_checks measured (reads 1/sha_verified 1/wrong_sha 0); `golden_eval` honest `no_golden_run_recorded` в 24ч (старые production прогоны 37/37 false_diagnosis 0); локальный dry-run 37/37 false_diagnosis 0 на `0799a74e2`. | Нужен один штатный `scripts.record_self_diag_golden` на deployed 2.58.379 (пишет одно `mca_events` событие); в read-only проходе production-запись не делалась. |
| L00378 (378) | `SD1-D6-20` / D6 | **VERIFIED.** Production `self_diag_samples`: 285–286 срезов/24ч, 5 процессных сегментов; `db_growth` measured, `queue_growth` measured (current/peak 17/delta 0); sample_versions покрывают 2.58.255+; rendered UI 1440/390 показывает рост/срезы/5 сегментов. | Нет. |
| L00503 (503) | `SD1-D7-03` / D7 | **READY_FOR_LIVE (условный live-триггер не наступил).** На 2.58.379 нет неизвестного внешнего полномочия: journal читается (`rc=0`), source read enabled, config secret status/role-check доступны; API-ключи/пароли не запрашивались. | При реальном неизвестном внешнем полномочии зафиксировать точное действие владельцу и проверить запрет запроса ключей/паролей в групповом чате. |
| L00504 (504) | `SD1-D7-04` / D7 | **READY_FOR_LIVE (независимые review PASS получены; Orchestrator финализирует).** Историческое финальное review Approved есть в Git-истории; продолжение: focused 617 passed, smoke 150, golden 37/37, JS/UI, production read-only, live API/UI proof D6-12; round1 PASS `2dd98332b` + round2 PASS `0799a74e2`/`429e8bdc4` записаны в `evidence/release-2.58.380-selfdiag/independent-review/`; релиз выложен 2.58.380 @`ea59aa85e`. | Orchestrator: финализировать строку с учётом review PASS и live residual строк (Telegram/LLM/golden/checkup). |
| L00505 (505) | `SD1-D7-05` / D7 | **VERIFIED.** Housekeeping: временные SSH/probe/payload-файлы в `/tmp/opencode` удалены после переноса evidence; на production временных файлов не создавалось (python через stdin), исходники/данные/материалы вне OpenCode не удалялись; handoff содержит housekeeping-строку. | Нет. |
| L00506 (506) | `SD1-D7-06` / D7 | **VERIFIED.** Отчёт владельцу человеческим языком (done/total, этап, исполнитель, deployed версия/коммит, реальные замеры, ограничения) — §3 README и итоговый handoff. | Нет. |
| L00507 (507) | `SD1-GRAL-04` / D7 | **VERIFIED.** Второй source-line L00100: default-on `flags.checkup_enabled=true`, сохранённое значение 2026-09-10 не сброшено, missing rights → 403/скрытие, OFF/SHADOW отсутствуют. | Нет. |

## 3. Отчёт владельцу (D7-06)

- **Выполнено/всего по карте:** 136 обязательных строк; после post-deploy production proof 2.58.380 **125 VERIFIED**, **11 READY_FOR_LIVE** (`SD1-D6-12` переведён в VERIFIED; было 124/12 до выкладки).
- **Текущий этап:** релиз 2.58.380 выложен в production 2026-12-23T03:13Z; `SD1-D6-12` подтверждён live API/UI; live Telegram/LLM/golden/checkup строки остаются честным residual (Orchestrator ведёт финализацию).
- **Кто делает:** Builder continuation + release executor (ветка `feature/self-diag-01-continuation` @ `429e8bdc4`, release branch `release/2.58.380-selfdiag` @ `ea59aa85e`).
- **Что развёрнуто:** production `2.58.380` @ `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (tree `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`), previous/rollback `2.58.379` @ `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / ref `0c62a5d3b8d39b68768364281715a0a4fcea0f0e`; schema 66 без миграции.
- **Что подтверждено реальными замерами:** identity/healthz/unit/PID/uptime 2.58.380, schema v66, live `self-diagnosis` HTTP 200 `log_backend=systemd_journal` отдельно от `code_check=github`, live Overview 1440/390 с обоими полями, deployed file hashes совпадают с release commit, prompt factory/history/PG/settings unchanged, flags/default/ACL, analytics incidents/observed/code-checks, self_diag_samples, release checks 617 focused / 150 smoke / golden 37/37 / release tools 77 / JS / param-registry 768, secret scan 0.
- **Ограничения/что осталось:** (1) live VPS checkup bundle для `SD1-D4-09`/`SD1-D6-07` и живой bare-чекап `SD1-D6-06` (explicit Telegram-действие не выполнялось); (2) live-only строки: `SD1-SEM-08`, `SD1-D5-05`, `SD1-D6-02`, `SD1-GRAL-06`, `SD1-D6-04`, `SD1-D6-06`, `SD1-D7-03`; (3) `SD1-D6-19` — production golden-запись не сделана (read-only); (4) `SD1-D7-04` — независимые review PASS получены, Orchestrator финализирует; (5) 31 исторический путь отсутствует в текущем дереве: 30/31 совпадают по точному пути в Git-истории, 31/31 — по содержимому (см. `checks.json`).
- **Housekeeping:** см. `SD1-D7-05` выше; временные файлы закрыты, evidence компактно сохранено здесь и в `checks.json`.

## 4. Что изменено в этом продолжении

- `2dd98332b`: `services/runtime_probes.py`, `services/diagnostic_collector.py` — D4-09/D6-07 bounded commit metadata; тесты `test_diagnostic_probes.py`, `test_deploy_identity_d4c.py`, stale doubles.
- `0799a74e2`: `services/system_logs_fetcher.py` (`backend_identity`), `web/api/routes.py` (`log_backend` в `/api/status/self-diagnosis`, отдельно от `code_check`), `web/index.html` (раздельные подписи «Лог-бэкенд» и «Проверка кода»), `web/app.js` (`selfDiagLogBackendLabel`/`selfDiagCodeCheckLabel`), тесты `tests/test_checkup_logs_fetcher.py`, `tests/test_checkup_contract.py`, `tests/js/self_diag_log_backend_test.js`.
- Карта: `plans/features/self-diag-01/requirements-map.json` — 125 VERIFIED / 11 READY_FOR_LIVE; `SD1-D6-12` переведён в VERIFIED после post-deploy production API+UI proof 2.58.380; D2-32 audit count синхронизирован с `checks.json` (10 / effective_state 9); обновлены artifact/checks sha256; исторические записи сохранены; добавлен `postdeploy_2_58_380` в `checks.json`.
- Никаких изменений owner prompts/personality/Style/settings/PERMsoc, никакого deploy/version bump, никаких Telegram-сообщений/секретов/приватных данных в evidence.

## 5. Post-deploy production verification 2.58.380 (2026-12-23T03:13Z)

- **Release identity:** branch `release/2.58.380-selfdiag`, deployed HEAD
  `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (tree
  `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`), metadata commit
  `9e30ab3c1b9b2c57cdd35a96ffc463b3ba1b30d4`; reviewed candidate
  `429e8bdc47a270e83d37600522cf3e8c806b9ce`; feature branch stays at
  `429e8bdc4`. One controlled restart 03:13:13–03:13:24 UTC; unit active
  PID `3645783`, NRestarts=0; local/public `/healthz` HTTP 200 no-store
  version `2.58.380`; manifest `deployed_at=2026-12-23T03:13:07.066825Z`.
- **Live API proof (`evidence/release-2.58.380-selfdiag/checks/deploy_selfdiag_api.json`):**
  read-only authenticated loopback `GET /api/status/self-diagnosis` → HTTP 200
  `Cache-Control: no-store`, keys include `log_backend` (separate from
  `code_check`). `log_backend`: `available=true`, `kind=systemd`,
  `backend=systemd_journal`, `unit=admin_bot.service`,
  `source="systemd journal (unit=admin_bot.service)"`; no `github` in
  `log_backend`. `code_check`: `provider=github`,
  `repo_origin=Henry-Case-dev/adminbot`, `source_read_enabled=true`.
  `runtime`: `app_version=2.58.380`, `pid=3645783`, `deployed_sha` and
  `checkout_sha` = `ea59aa85e…`. Secret-marker scan `[]`.
- **Live rendered UI proof (`deploy_ui_render.json`, `deploy_ui_selfdiag_1440.png`,
  `deploy_ui_selfdiag_390.png`):** authenticated read-only Chromium render of
  production `/web/#/` (real assets/API, GET-only) at 1440×900 and 390×844;
  clicked real refresh button; both fields visible in viewport:
  `Лог-бэкенд: системный журнал systemd (admin_bot.service)` and
  `Проверка кода: GitHub · чтение кода: включено · repo: Henry-Case-dev/adminbot`;
  no false `лог-бэкенд: github`, overflow 0, page_errors 0, only benign
  `/favicon.ico` 404 console; screenshots clipped to self-diagnosis block
  visible region (no account/personal data). Screenshot sha256:
  1440 `44b8535f50137b758babff73543ea3cfecd31f240a1e394eb71912bce90afd75`,
  390 `6d751f695c1a94e9366d6c3869c227a86b1992bb90e577aa1b86f60d7550b508`.
- **Preservation/verification:** deployed product file sha256 matches release
  commit; schema stays `66/56/55` (no migration, startup `pending=[]`);
  SQLite stable table hashes unchanged (only `self_diag_samples` +2 normal
  telemetry; `tg_chat_membership` count 90 with startup metadata sync);
  PostgreSQL counts+hashes identical pre==post including `prompt_revisions=251`,
  `prompt_activations=253`, `bot_settings=589`; checkup prompt rows/timestamps
  unchanged; web shell/assets/CSP/version 2.58.380 local==public, unauth APIs
  401 no-store; logs have 0 new-path errors and 0 ERROR/WARNING/Traceback since
  03:17 UTC after transient unrelated startup items; disk cleanup no-op,
  backup verified retained (existing schema-65 snapshot; daily fresh snapshot
  attempt timed out and was cleaned, no leftover process/temp files).
- **Outcome:** `SD1-D6-12` = **VERIFIED** with live production proof;
  continuation map counts **125 VERIFIED / 11 READY_FOR_LIVE**; all live
  Telegram/LLM/golden/checkup rows remain honest residual. Full deployment
  facts, rollback and backup notes: `evidence/release-2.58.380-selfdiag/DEPLOY_FINAL.md`.
