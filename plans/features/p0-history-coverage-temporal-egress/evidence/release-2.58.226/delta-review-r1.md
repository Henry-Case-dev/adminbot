# Release 2.58.226 - независимый delta-review r1 (PRE-DEPLOY)

```json
{
  "verdict": "NEEDS_FIXES",
  "review_id": "REL-2.58.226-R1",
  "reviewed_tip": "e7c9a2e66f3bf98d4f31bc0cbf847e8f65754612",
  "reviewed_base": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "product_candidate": "4bb7e593c5d4b085290ff7f034f0f1b28b0233bb",
  "bump_commit": "bafbd0863d7c8bb157abe3428463eedd9fa0079f",
  "test_delta_commit": "e26ebc16311f83d4df5ec265ce2933ee19e11440",
  "branch": "release/p0-hc-2.58.226",
  "version": "2.58.226",
  "schema": 48,
  "ddl": 0,
  "blocking": ["REL226-F1"],
  "non_blocking": ["REL226-N1", "REL226-N2", "REL226-N3", "REL226-N4"],
  "lineage_ok": true,
  "composition_ok": true,
  "bump_wave_ok": true,
  "tests_match_evidence": true,
  "pre_existing_reproduced": true,
  "manifest_delta_explained": true,
  "acceptance_harness_absence_ok": true,
  "deploy_authorized_by_this_review": false,
  "verified_claim": false,
  "production_access": false
}
```

Дата: 2026-11-21 (+12:00). Роль: независимый Reviewer, delta-review точного релиза.
Продукт, тесты, планы и леджер этим артефактом не менялись; деплой, SSH, прод-БД и LLM не вызывались.

## 1. Что именно проверялось

Кандидат `e7c9a2e66` (`release/p0-hc-2.58.226`, совпадает с `origin`), база/откат `1b7d43333` (2.58.225),
bump `bafbd0863`, docs-tip `e7c9a2e66`, продуктовый кандидат ревью `4bb7e593c`, test-only дельта `e26ebc163`.
Работа велась в worktree `.../release-p0-hc-2-58-226-c7ff08520e12-3b02cfca`; для воспроизведения базы -
в worktree `.../mod-acl-ux-01-m4b2-fb6b9cda16d7-65c53857` (HEAD `1b7d43333`, tracked-дерево чистое).

Контракт/источники: `plans/features/p0-history-coverage-temporal-egress/arch-contract-2026-11-21.md`,
`plan.md`, `requirements-map.json`, вердикты A r3 / B r2 / C1 / C2 и addendum ACCEPT
(`evidence/accept/review-harness-r2.md` на master `ccf41c1ed`).

## 2. Lineage и состав (факты)

| Проверка | Команда | Результат |
|---|---|---|
| База - предок | `git merge-base --is-ancestor 1b7d43333 HEAD` | rc=0 |
| Merge-коммиты | `git rev-list --merges 1b7d43333..HEAD` | 0 коммитов |
| Коммитов от базы | `git rev-list --count 1b7d43333..HEAD` | 23 (22 до content-tip + docs evidence) |
| Прод-файлы | `git diff --name-only 1b7d43333..HEAD -- services config handlers web` | ровно 11 сервисов + `config/settings.py` |
| Запрещённые пути | diff по `migrations`, `chat_prompts.py`, `services/telegram_send.py`, `web` | пусто |
| DDL/флаги | добавленные строки в `services/**` c `CREATE/ALTER/DROP/INDEX` или новыми `flags.*`/env | ни одной |
| Новые модули | `git diff --name-status 1b7d43333..HEAD -- services` | единственный `A` - `services/telegram_markup.py` |
| Продукт после ревью | `git diff --numstat 4bb7e593c..HEAD -- services config handlers web` | только `config/settings.py 1/1` |
| `database.py` | diff | только 3 read-only SELECT-списка (`sent_at, edited_at, reply_to_author_id`), без DDL/ORDER BY |
| Байты контента на деплое | `git diff --name-only bafbd0863..e7c9a2e66 -- services config handlers web tests tools` | пусто (bump-tip только 5 docs-файлов, +730) |

Колонки `sent_at/edited_at/reply_to_author_id` существуют в схеме 48 и уже выбирались в базе
(`get_smart_message_by_tg_id`), поэтому расширение SELECT не требует миграции.

## 3. Bump-волна 2.58.225 -> 2.58.226

- `git show --numstat bafbd0863`: 31 файл, 34 вставки / 34 удаления.
- Для всех 30 не-settings файлов blob равен предыдущему после обратной замены
  `2.58.226 -> 2.58.225` (включая escaped JS-форму `2\.58\.226`); несовпадений 0.
- `config/settings.py`: UTF-8 BOM сохранён (`EF BB BF`), версия `2.58.226`, предыдущая запись
  сохранена как `Prior 2.58.225 - ...`; CRLF 3645 из 3646 строк, одна строка (APP_VERSION, 3599)
  завершается одиночным LF - это прямо зафиксировано в `assembly.md` §3, не скрыто. `py_compile` rc=0.
- `tools/ui_mod_acl_m4b2_status_e2e.py` - 3 пина статус-версии; правка обоснована (иначе тул
  проверял бы старую версию), на продуктовый код не влияет.
- `git diff --check 1b7d43333..HEAD -- services config tests tools` rc=0.

## 4. Тесты - независимый прогон на tip (Python 3.12.0, pytest 9.1.1, Node v24.16.0)

| Набор | Фактический результат |
|---|---|
| P0 focused/affected, 7 файлов | **306 passed, 0 failed** (50.03 s) |
| `tests/test_direct_chat.py` | **161 passed, 0 failed** (14.70 s) |
| Pin-guard, 24 Python-файла | **856 passed, 4 failed** (73.33 s); node IDs ровно те же |
| JS-набор, 6 файлов | 6/6 rc=0 (HOTFIX7/8/9/10, MOD-ACL W2b history 397 проверок, ASAP3 Direct context) |
| `--collect-only` P0+direct | **467 collected** (306+161); ни один тест не удалён/не deselect |
| Добавленные skip/xfail в diff тестов | 0; удалённых `def test_` - 0 |
| `py_compile` 11 модулей + settings | rc=0 |
| Temp SQLite smoke (`DatabaseService.initialize`) | user_version 48, `schema_migrations` max/count 48, journal wal |

Воспроизведение "предсуществующих" на базе `1b7d43333` (тот же worktree, те же node ID):

- 4 pin-guard: `test_tool_coordinator_round1026.py` x2 + `test_unified_image_request_round1026.py` x2 - **4 failed** (8.54 s).
- History/related, 17 файлов: **10 failed, 407 passed, 2 errors** (33.97 s); node ID/ERROR-префиксы совпадают
  с `tests-2.58.226.json` (8x `test_history_w4_fixes.py`, `test_history_cli.py::TestCliFts::test_scope_is_required`,
  `test_verbilizer_response_modes_round1023.py::TestTwoCallModes::test_summary_kill_switch_off_prev_narrator`,
  +2 unicode-parametrized fixture errors в `TestDeepResearchPromptConsistency`).
- Direct: 6 node ID из `test_direct_fallback_recompose_asap32.py`/`test_direct_l1_corrective_r1.py` и
  `test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof` - **7 failed** (3.47 s).

Итог: ни один "предсуществующий" провал не выдан за pass; checklist `tests-2.58.226.json` совпадает с фактами.

## 5. Manifest / identity

- `python tools/release_manifest.py --repo-root <tip> --dry-run` сейчас: exit 0, `deployed_sha=e7c9a2e66...`,
  `version=2.58.226`, `release_branch=release/p0-hc-2.58.226`, `dirty_tracked=false`, `previous_sha=null`,
  `previous_version=null`, `.deploy/` не создан, `git status` после запуска чистый.
- Расхождение с `evidence/release-2.58.226/manifest-dry-run.json` (`deployed_sha=bafbd0863`, `previous=1b7d43333/2.58.225`)
  объяснено и не является блокером: (1) evidence снят на bump-коммите, tip - docs-only поверх
  (проверено: продуктовый/тестовый diff пуст); (2) `previous_*` инструмент читает из уже существующего
  `.deploy/release.json`, которого в локальном worktree нет; в проде значение пересчитается на хосте.
- Продуктовое содержимое деплоя тождественно проверенному кандидату: от `4bb7e593c` отличается только bump
  `settings.py`, от `bafbd0863` до tip - только docs. Манифест вручную не редактируется ни на одном шаге.
- Проверена цепочка ревью: blob `ccf41c1ed:.../review-harness-r2.md` = sha256
  `f7aba14d0c8145f18dc2babb06aa540bf455edbd00e2984bc79f5d376e7cc8c9`, 26454 байта - совпадает с evidence.

## 6. Runbook (содержание проверено)

Есть: backup до деплоя (шаг 5), манифест штатным инструментом до restart (шаг 6), `systemctl restart admin_bot`,
HTTP `/healthz` 200, версия/identity, schema 48 / `schema_migrations` max 48 / DDL 0, `NRestarts`, journal без
новых fatal/traceback, сохранность settings/overrides, `disk audit` + `disk cleanup --apply` (keep=2), откат
`reset --hard 1b7d43333` + `release_manifest.py --effect rollback`, запрет VERIFIED из одного runbook.
Ручного редактирования манифеста нет; в §3.1 живые Telegram-проверки ограничены "authorized test chat"
(см. REL226-N3).

## 7. Найденное

### REL226-F1 - BLOCKING, IN_SCOPE (регрессия существующего контракта speech projection)

- Где: `services/tool_router.py:7469-7488` (`_history_lines`, ветка `format_speech_item`).
- Контракт/инвариант: docstring самой `_history_lines` - "id сообщения - меткой прогона", uid - `U`-меткой;
  существующий тест `tests/test_evol_reply_context_consumers.py::TestToolResults::test_recent_history_lines_are_speech`
  + `_assert_no_service_ids` (запрет `tg:\d+` и `uid N` в speech-блоке). B сам формулирует это правило для
  `render_speech_line` и `_context_row_line` ("raw `tg:`/uid не печатаются в speech projection").
- Repro (независимый probe, реальный `ToolRouter`, проекция ON - дефолт):

```
row = {"id":1,"tg_message_id":501,"text":"привет","timestamp":1700000000,
       "author_name":"Вася","user_id":10,"is_forward":0,"forward_source":None,
       "media_type":None,"reply_to_id":500,"reply_to_author_id":9,"edited_at":1700000300}
router._history_lines([row], with_user_id=True, projection=SpeechProjection(run_id="probe"))
```

  Ожидалось: метка/отношение без служебных id. Фактически:
  `[14.11.2023 22:13 UTC | Вася (U1) | M1 | ответ на tg:500 (uid 9) | ред. 14.11.2023 22:18 UTC]: привет`
- База `1b7d43333` на той же строке: `[... | Вася (U1) | M1]: привет` - сегмента нет. То есть регрессию
  вносит именно кандидат (B добавил reply в `_history_lines` без маппинга в speech-ветке).
- Почему тест зелёный: фикстура `_row()` не задаёт `reply_to_id/reply_to_author_id`; латентный пробел покрытия.
- Влияние: страницы `get_recent_history` (count и range) с reply-строками попадают в evidence и Writer-payload
  с сырыми `tg:`/uid при дефолтном speech projection; модель может воспроизвести служебный id в ответе.
  Фактов/безопасности не искажает, но нарушает собственный контракт проекции.
- Минимальный фикс (без расширения scope): в speech-ветке `_history_lines` отдавать reply тем же способом,
  что `_context_row_line`/`render_speech_line` (label/отношение), не передавая raw `tg:`/uid; добавить
  reply-строку под projection в `test_recent_history_lines_are_speech` (или новый P0-тест) с проверкой
  отсутствия service id и наличия ребра. После - delta-ревью только этого места.

### REL226-N1 - nonblocking (payload redundancy)

В `_context_row_line` speech-ветке reply попадает дважды: заголовок `| ответ на M1]` и отношение
`↳ Reply M1` (probe: `... | M2 | ответ на M1]: дочернее ↳ Reply M1`). Противоречия нет, id не утекают;
избыточность в промпте. Решение - за PM/Builder, не блокер.

### REL226-N2 - nonblocking (форматирование settings.py)

Одна строка `APP_VERSION` завершена LF вместо CRLF (3645/3646 CRLF). BOM сохранён, `py_compile`/тесты
зелёные; отклонение честно записано в `assembly.md` §3. Косметика, не блокер.

### REL226-N3 - nonblocking (полнота runbook), требует явного решения DevOps

Runbook не называет код identity `verified_deployed` (только "deployed_sha matches manifest/checkout"),
не содержит отдельной строки "health local" и отдельных строк "профили/промпты pre==post" (settings/overrides
есть). Это повторяет формат runbook 2.58.225, но для этого релиза полезно добавить. Отдельно: §3.1 разрешает
живые Telegram-проверки в "authorized test chat" - при отсутствии отдельного тестового чата это может означать
реальные сообщения в рабочем чате владельца; текст сообщений копировать запрещено. Блокером не считаю
(операционное уточнение, не дефект продукта), но перед деплоем стоит явно запретить отправку в рабочий чат
и/или ограничиться следующим естественным ответом.

### REL226-N4 - nonblocking (граница доказательства manifest)

`previous_sha/previous_version` в evidence не проверяемы локально: они читаются из production
`.deploy/release.json`; без прод-доступа (запрещён в этой задаче) значение остаётся декларацией.
На хосте шаг 6 пересчитает его из фактического манифеста.

## 8. Границы и ограничения

- Acceptance-harness (`tools/p0_hc_acceptance.py`, `tests/test_p0_hc_acceptance.py`) в ветке отсутствует
  намеренно: ссылок/импортов в ветке нет (`grep` пуст), P0+direct collect = 467 без ошибок. Парные
  acceptance-прогоны на задеплоенном SHA не повторялись; перенос результатов обоснован тождеством контента
  (продукт от проверенного кандидата отличается только bump). `HC-ACC-FREE-SPEECH`/`HC-ACC-NO-OBJECTIVITY`
  остаются `not_executed` (402) и не promoted; VERIFIED не заявляется.
- Telegram-egress - пользовательски видимое изменение представления, но не web-UI: Playwright/Browser Use
  неприменимы без реальной отправки в чат; проверка выполнена на уровне Bot API payload (включая независимый
  probe: 15 чанков <=499 UTF-16, теги сбалансированы и переоткрываются, видимый текст точен, при отказе одного
  HTML-чанка plain-fallback только для него, повторной отправки/дублей нет).
- Независимые counterexample-пробы (сверх тестов): (a) диапазон с дублями timestamp и точными границами -
  `available=3`, страница отдаёт ровно `b,c0,c1`, пустой разрыв -> `range_status=empty`; (b) "с 25.12 по 05.01"
  -> 2025-12-25 00:00 .. 2026-01-05 23:59:59 в Asia/Yekaterinburg; (c) DST: "вчера" на переходных днях
  NY/Berlin = 23 ч/25 ч, "сегодня в 12:00" = 11 ч/13 ч от локальной полуночи; (d) gate: "как дела сегодня?" -
  не период, "что было сегодня?"/"за 3 дня"/"5 минут назад" - период, "10 часов"/"через час" - нет.
- Прод-доступ, SSH, БД и LLM не использовались; живой Writer текст не проверялся (внешний 402).
- Предсуществующие падения перечислены в §4 и воспроизведены на базе; они не считаются pass.

## 9. Вердикт

`NEEDS_FIXES`. Композиция, bump, тесты, манифест и runbook в остальном соответствуют evidence; единственный
блокер - REL226-F1 (сырые `tg:`/uid в speech-проекции страниц истории). После узкого фикса и delta-ревью
только затронутого места релиз можно готовить к деплою; этот артефакт деплой не авторизует и VERIFIED не
объявляет.



