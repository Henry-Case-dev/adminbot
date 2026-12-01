# Release 2.58.286 — delivery (production, AR-C1 typed action contract, behavior-neutral)

Дата: 2026-12-01 (UTC, окно 05:29–05:41). Хост `192.255.209.205`, каталог `/var/www/admin_bot`,
unit `admin_bot`, публичный вход `https://admin-bot.duckdns.org`. Роль: DevOps.
Telegram-сообщений не отправлялось, LLM/провайдерских вызовов не выполнялось, БД только read-only
(`?mode=ro`), полных копий БД этой выкладкой не создавалось.

## 1. Идентичность поставленного кандидата

| Поле | Значение |
| --- | --- |
| Candidate (deployed) | `56b82ab2621e2d2e3144e61fecff6569ed0bfb83` |
| Candidate tree | `7c64d1391c2b0d1826d8a82477b12e43f2b0f7ea` |
| Base / предшествующий production | `a4eaebc5e05cc149eec816d405b5efd4d9b661cb` (2.58.285, tree `b9c1afff384131fe38d42337c68d80b6c51a75a8`) |
| Review | `plans/reports/release-2.58.286-delta-review-r1.md`, commit `038c0d3107cb3720333bd4c792a4d2a5e7533421`, SHA-256 `bf8d315df6892249caa59dbe70c1ed8ccf09de89417a49a8093ca34bd02adbee` — **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.286` = `56b82ab26…`; ветки до push не было (`ls-remote` пусто), push **без** `--force`, после push `ls-remote` вернул ровно этот SHA |
| Deploy | `git fetch origin refs/heads/release/2.58.286` → `FETCH_HEAD == candidate` → base — ancestor (`merge-base --is-ancestor` exit 0) → `git merge --ff-only 56b82ab26` (**Fast-forward**, merge-коммита нет) → `systemctl restart admin_bot` (05:32:40Z) |
| Diff base→candidate | **12 файлов**, `+1436/−13` (`git diff --shortstat`), совпадает с review/assembly |
| Prod после выкладки | `HEAD=56b82ab2621e2d2e3144e61fecff6569ed0bfb83`, `tree=7c64d1391c2b0d1826d8a82477b12e43f2b0f7ea`, `git status` — только `?? .cache/` (`python-entrypoints`) |

Состав (`--name-status`): `A services/action_runtime.py`, `A tests/test_action_runtime_contract.py`,
`A plans/reports/release-2.58.286-assembly.md`, `M` — `services/capability_registry.py`,
`services/tool_result.py`, `services/tool_router.py`, `tests/test_tool_schemas.py`,
`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`,
`tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`.

Blob-идентичность AR-C1 на проде (совпадает с review и assembly, 6 путей):

```
f67fd76f320a2d4f55ab9c1a5fbbd278e27af256  services/action_runtime.py
ea8862ac19d963852ffa147761323a7a3d453ca9  services/capability_registry.py
4911b123005731b58392cbe1ad19bcb381cde3e9  services/tool_result.py
06272c27c76972fd1330df574503a93bb50ee2b4  services/tool_router.py
15c1c717a582edadedf805bc432b7fb8c6392387  tests/test_action_runtime_contract.py
8b2298572bba11c341edef60a39e55209ce06b9f  tests/test_tool_schemas.py
```

Guard-пути в diff: `prompts/` **0**, `media/` **0**, `migrations/`/`alembic/` **0**,
`requirements*`/`pyproject`/lock-файлы **0**. Версия менялась литерально: для всех 5 файлов обратная
замена `2.58.286 → 2.58.285` на уровне байтов даёт blob, побайтово равный base
(`config/settings.py` 1 вхождение, BOM `EF BB BF` сохранён; `.meta.md` 1; `test_q07_field_stats.py` 3;
`ui_mod_acl_m4b2` 3; `ui_mod_acl_m4b3` 1 → 9 вхождений, commit `c262ca60c` «5 files / 9 occurrences»).
`.env` sha256(16) `a490fc0c814143a7` — без изменений до/после. `git diff --check base..HEAD` — **EXIT 0**.
`plans/progress_scope.json`, `plans/workflow_state.md`, `AGENTS.md` не тронуты.

## 2. Schema / данные — миграций нет

- `PRAGMA user_version` **51 → 51**, таблиц **134 → 134**, `page_count` 1 925 774.
- `mca_topics` **351 → 351**, `mca_topic_links` **585 → 585** (baseline сохранён).
- `services/database.py`, DDL и migration-файлы в diff отсутствуют; новых зависимостей нет.

## 3. Health, версия, unit, журнал

```
/healthz local   = {"status":"ok","version":"2.58.286"}  (×2, интервал 11–13 с)
/healthz public  = {"status":"ok","version":"2.58.286"}  (×2, интервал 12 с; https://admin-bot.duckdns.org)
/api/health local = 200
APP_VERSION: файл = 2.58.286, runtime import (venv/bin/python) = 2.58.286
unit: active/enabled, NRestarts=0, MainPID=2466159, ExecMainStartTimestamp=2026-12-01 05:32:40 UTC
```

Журнал `journalctl -u admin_bot --since "05:32:40Z"` (проверено дважды, в 05:36 и 05:38): `Traceback|
ImportError` **0**, HTTP `500` **0**. Записей уровня ` ERROR ` две — обе в 05:37:43 от
`services.anticliche_worker` (`step=fetch status=error reason=sources_unavailable`,
`step=refresh status=fetch_error reason=wikipedia`): тот же pre-existing дефект wikipedia-фетча, что
наблюдался **до** выкладки в 05:02:17 (PID 2454728, идентичные reason-коды). Поверхностей AR-C1 он
не касается. Стартовое окно содержит только локальную инициализацию,
регистрацию планировщиков (uptime heartbeat, VisionMediaWorker), webapp lifespan и старт polling —
исходящих LLM/провайдерских вызовов нет. Единственные «похожие» записи pre-existing и не относятся к
релизу: `services.summary_memory` WARNING (embedding `status=superseded`, FTS-only) и
`mca_events mca07_retrieval outcome=skipped reason_code=embedding_generation_changed model=gemini-embedding-001`
— это метаданные пропуска, запроса не было.

Не приписано релизу (baseline до рестарта, снят заранее): `Traceback` 04:55:44 (PID 2435308, до
перезапуска) и 2 × `anticliche_worker ERROR` 05:02:17 (PID 2454728, previous instance,
`sources_unavailable`/`fetch_error` wikipedia) — те же pre-existing записи, что в окне 2.58.285.

## 4. Доказательство behavior-neutral (read-only import, прод)

| Проверка | Результат |
| --- | --- |
| Канон инструментов (`TOOL_CALLING_TOOLS`) | **19**, имена идентичны base-списку поштучно |
| Dispatch-реестр (`ToolRouter.dispatch`, AST) | **19** имён, `dispatch_missing=[]`, `dispatch_extra=[]`, множество совпадает с каноном |
| Хук авторизации | ровно **1** вызов `authorize_action` в `dispatch`, строка **до** вызова handler'а (`authorize_before_handler=True`) |
| `authorize_action` для всех 19 инструментов | `allowed=True`, `policy="default_allow"`, `reason_code=""` для каждого (пример `generate_image` → `[True,"default_allow",""]`) |
| `action_runtime.REASON_CODES` | 5 (закрытый набор слайса) |
| `make_envelope` | исходный текст функции **побайтово идентичен** base (sha256(16) `55ad16282950162a`) |
| `LEGACY_ENVELOPE_KEYS` | **12** ключей, множество идентично base |
| `CANONICAL_ENVELOPE_KEYS` | добавлены ровно `typed_outputs/artifact_refs/delivery_refs/provenance`, удалено **0** (только объявление, эмиссия не менялась) |
| `CAPABILITY_METADATA` | **19** capability-id, лишних ключей 0, все `effect ∈ EFFECTS`, все `auth_class ∈ AUTH_CLASSES` |
| Влияние метаданных на статус | `_with_metadata` сохраняет `status`/`reason_code`/`detail` (`ready`/`probe_code` не изменены), повторное применение идемпотентно |
| `mca_events.REASON_CODES` | **360** (как в base) |
| LLM/сеть при старте | нет запросов (см. §3) |
| Новые 500 | нет (§3) |

## 5. Диск и гигиена production

- `/` 99G, занято **54G (58%)**, свободно **40G**; `/var/www/admin_bot` 37G.
- `python manage.py disk audit`: `db_backup` count **1** (6.9 GiB, `local_database_20261201.db`),
  `deploy_backup` count **2** (12.7 GiB, `predeploy-258257/258258`), `facts_export` 1 (9.0 MiB),
  `jsonl_retention` 5 (31.8 KiB), `other` 7 (201.1 KiB), `immutable_bytes=0`.
- `manage.py disk cleanup` (dry-run): `candidates=0`; `--apply`: `deleted=0, skipped=0, errors=0` —
  пул уже на `keep=2`, лишних копий не создавалось.
- Временные файлы проверок (`/tmp/arc1_probe.py`, `/tmp/arc1_probe2.py`, `/tmp/arc1_p3.py`,
  `/tmp/arc1_p4.py`, `/tmp/arc1_ver.py`, `/tmp/arc1_j*.txt`) удалены в тех же сессиях; остатков нет.
  Чужие/старые файлы в `/tmp` не затрагивались.

## 6. Откат (code-only, не исполнялся — релиз здоров)

```
cd /var/www/admin_bot
git reset --hard a4eaebc5e05cc149eec816d405b5efd4d9b661cb   # 2.58.285
systemctl restart admin_bot
```

Готовность проверена: base-объект присутствует (`git cat-file -t` = commit), base — ancestor
текущего HEAD, рабочее дерево чистое (только `?? .cache/`). Схема/данные/промпты/media не менялись,
поэтому откат не требует ни миграции назад, ни восстановления БД; после отката ожидается
`/healthz` = `2.58.285`, `user_version` 51, `mca_topics/links` 351/585.

## 7. Erratum к assembly-отчёту (D-1 review, кандидат не менялся)

`plans/reports/release-2.58.286-assembly.md` цитирует размеры/SHA патчей неточно (указаны
`b1391679:`/89 640 B и `4bb94d0c:`/437 197 B). Фактические значения: продуктовый патч AR-C1 —
**68 186 B**, SHA-256 `4a12a2a0b023dbc71c9f6d71e6267329deea62c1161b39f9d680f4470420ec18`; полный
`a4eaebc5e..56b82ab26` — **242 124 B**, SHA-256 `a2687bfd:`. По review (D-1) это неточность
evidence-текста, а не идентичности: поставка доказана 6 blob-SHA (§1), совпадающими с review и
источником `728bba786`. Кандидат ради этого не пересобирался; отчёт assembly не переписывался.

## 8. Честные ограничения

- AR-C1 — только объявленный контракт: `authorize_action` никем, кроме нового default-allow хука, не
  исполняется; новых пользовательских поверхностей нет. Проверка — структурная + runtime-вызовы
  контракта, а не сценарий использования (его пока не существует по замыслу слайса).
- Полный `pytest tests` в рамках выкладки не прогонялся (тесты — зона assembly/review; AR-C1: 89 passed,
  затронутые профили 341/177/158 passed). Визуальная приёмка не применима: `web/**` и media не менялись.
- Живой Telegram-сценарий намеренно не запускался (задача без отправок); поведение бота не менялось.
- На хосте checked-out ветка остаётся `release/2.58.275`, указывая на новый SHA (сложившаяся практика
  предыдущих выкладок); identity определяется HEAD/tree/версией, а не именем ветки.
- `.deploy/release.json` не проверялся и не переписывался этой выкладкой; identity доказана напрямую
  (HEAD+tree, `APP_VERSION`, `/healthz`, blob-SHA, неизменная схема).

## 9. Итог

Release **2.58.286** (`56b82ab26…`, tree `7c64d139…`) развёрнут на production из опубликованного ref
`release/2.58.286` fast-forward'ом; прод работает на этом SHA, `/healthz` = `2.58.286` локально и
публично (дважды), unit active/enabled `NRestarts=0`, миграций нет (51/134), counts данных не
изменились, журнал без traceback/ERROR/500, поведение нейтрально: канон 19, dispatch 19, конверт и
`make_envelope` побайтово прежние, новые ключи только объявлены, метаданные capability не меняют
статусы, `REASON_CODES=360`. Откат — code-only на `a4eaebc5e`.
