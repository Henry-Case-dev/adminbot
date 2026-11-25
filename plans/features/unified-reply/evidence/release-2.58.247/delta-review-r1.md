# Delta review r1 — release 2.58.247 (P0 A/B/C)

Независимое delta-ревью перед выкладкой. Reviewer работал только с точным
кандидатом `release/p0-2.58.247`; релизное дерево не изменялось. Пробы и
временные БД — во временном каталоге, после прогона удалены.

- Reviewer session: `ses_ded72d649ffeXEs20Opxb4uBKn`
- Точный кандидат: `f2cb38c8412506261504b4000f7a7a53be143851` (tree `ecea51d7ee698f91e380ea08177e27e2df1243fe`), запушен: `origin/release/p0-2.58.247` = тот же SHA.
- Код-кандидат (до evidence-коммита): `9f5813084d4b7fb0e37a105167672e69144b5e50` (tree `1ffb39e83cc7068884750ec303e06b94163cacfa`).
- База: `78abc866cc11ffba2ffaea2558080149859ce6ad` (2.58.246).
- Сборка: `plans/features/unified-reply/evidence/release-2.58.247/assembly.md` (sha256 `9af2a5c4420a7f7992346631588202111054ccee0d6e8fc86af02c706e5b18a0`).
- Срезы: A `6f8b2dfad` (`3148dbd8…`, APPROVED), B `39ba8bd4a` (`af33081c…`, APPROVED), C `c0dc8349e` (`c7f259b3…`, APPROVED); все три файла ревью сверены по sha256 побайтово.

## Verdict (machine block)

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "release": "2.58.247",
  "deployed_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
  "code_candidate_sha": "9f5813084d4b7fb0e37a105167672e69144b5e50",
  "base": "78abc866cc11ffba2ffaea2558080149859ce6ad",
  "base_version": "2.58.246",
  "commits_above_base": 14,
  "code_commits_above_base": 13,
  "merges": 0,
  "files": 80,
  "insertions": 4401,
  "deletions": 759,
  "lane_files": 48,
  "lane_files_byte_identical": 43,
  "lane_files_version_only": 1,
  "shared_file_three_way_merges": 2,
  "assembler_corrective_test_only_files": 2,
  "shared_file_merge_proof": {
    "services/direct_chat_service.py": {
      "lanes": "A+B",
      "base": "e3467ccb7",
      "merge_rc": 0,
      "blob": "81943b9bcbd290a2785bedc5802e1cd560cdf819",
      "sha256": "752f9d575d9985144f978efaa966d210cc3f8bf807bacdc33f4a992b70062108",
      "assembled_equals_merge": true,
      "base_line_overlap": false
    },
    "services/direct_l1.py": {
      "lanes": "C+A",
      "base": "e3467ccb7",
      "merge_rc": 0,
      "blob": "b3cd02cc5eeb477569dcbca9670584fdb37ee8b9",
      "sha256": "cdcd6c8579f13bf842df2c558a3dc8687a768513390b02c053408d461f6a8ed7",
      "assembled_equals_merge": true,
      "base_line_overlap": false
    }
  },
  "canon": {
    "app_version": "2.58.247",
    "l1_canon_sha12": "ce6931304b24",
    "l1_canon_len": 21605,
    "prev_evr6_sha12": "619290834387",
    "factory_live": "10efa51a8dae",
    "factory_constant": "10efa51a8dae",
    "factory_equal": true,
    "seal_integrity": {},
    "ladder_steps_for_l1": 21,
    "steps_pointing_at_live_canon": 21,
    "evr6_steps": 1,
    "factory_blocks": 113,
    "blocks_changed": 1,
    "blocks_added": 0,
    "blocks_removed": 0,
    "final_goal_present": true,
    "rule7_present": true,
    "media_paragraphs_present": true,
    "owner_texts_byte_identical": true
  },
  "bump": {
    "commit": "27491b1e3",
    "files": 32,
    "insertions": 35,
    "deletions": 35,
    "non_version_lines": 0,
    "app_version_line": true,
    "pins_recomputed_against_actual_bytes": true
  },
  "manifest": {
    "tool": "tools/release_manifest.py --dry-run",
    "deployed_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "version": "2.58.247",
    "effect": "deploy",
    "dirty_tracked": false,
    "release_branch": "release/p0-2.58.247",
    "previous_sha_in_worktree": null,
    "previous_sha_expected_on_prod": "78abc866cc11ffba2ffaea2558080149859ce6ad"
  },
  "tests": {
    "candidate_files": 96,
    "candidate_passed": 2826,
    "candidate_failed": 17,
    "base_files_same_suites_minus_new_lane_files": 91,
    "base_passed": 2773,
    "base_failed": 17,
    "same_failure_node_ids": true,
    "new_failures": 0,
    "lane_own_suites": "55 passed / 0 failed",
    "assembler_four_tests_on_candidate": "4 passed",
    "assembler_old_expectations_against_candidate": "4 failed / 76 passed",
    "py_compile": "69/69 ok",
    "node_check": "4/4 rc 0",
    "git_diff_check": "2 findings with core.whitespace=cr-at-eol (both in lane B markdown)"
  },
  "pre_existing": {
    "count": 17,
    "reproduced_on_base": "17 unchanged node ids; 3 of them re-run individually on base and candidate with identical failure",
    "spot_checks": [
      "test_asap_fc_voice_l1_decision_profile.py::test_direct_service_l1_payload_gets_profile_from_turn_frame",
      "test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools",
      "test_webapp_f9_round1025.py::TestInvariants::test_secrets_count_28"
    ]
  },
  "probes": [
    {"id": "A-empty-artifact", "result": "PASS on candidate; on base the turn sends a second deterministic text (probe fails)", "detail": "delivered download_media artifact + empty Writer: 1 dispatch, no F6 follow-up, no second text, no reaction"},
    {"id": "B-zero-facts-author-period", "result": "PASS on candidate; base has no author_uid seam (TypeError)", "detail": "temp SQLite; author's originals reach the rebuilt payload under <RAG_Memory>, foreign lexical line removed, retrieve got author axis + period_fill"},
    {"id": "C-media-reply-vs-file", "result": "PASS on candidate and on base (no-regression check)", "detail": "conversational reply to video derives 0 steps; explicit file request still derives download_media"},
    {"id": "D-final-goal", "result": "PASS on candidate; on base the goal line is absent (probe fails)", "detail": "goal present -> 'цель хода: ...' in L2 plan block; goal absent -> block byte-identical to base (sha256 c3ca3cb8…, 594 chars)"}
  ],
  "blocking": [],
  "nonblocking": ["R247-DR1-N1", "R247-DR1-N2", "R247-DR1-N3", "R247-DR1-N4"],
  "reviewer_session": "ses_ded72d649ffeXEs20Opxb4uBKn"
}
```

## 1. Линия, состав и отсутствие посторонних файлов

`rev-list --count 78abc866c..f2cb38c84` = **14**; код-кандидат `9f5813084`
содержит **13** коммитов, финальный `f2cb38c84` добавляет только
`assembly.md` (diff `9f5813084..f2cb38c84` = 1 файл, 344 строки, `plans/`).
Merge-коммитов **0**; каждый коммит имеет ровно одного родителя (линейная
цепочка). Все три срезовых tip'а не являются предками релиза — это ожидаемо
для linear cherry-pick; состав подтверждён сравнением blob'ов, а не ancestry.

Diff базы и кандидата: **80 файлов, +4401/−759** (`9f5813084`: 79 файлов,
+4057/−759). Распределение: 12 `services/`, 1 `config/settings.py`, 56
`tests/`, 2 `tools/`, 9 `plans/`. Все 12 продуктовых файлов принадлежат
ровно линиям A/B/C; никакого нового runtime-модуля, эндпоинта, миграции,
store, флага или секрета нет. Двоичных файлов в diff нет; `.env`/ключей/
сертификатов нет. Добавленные строки проверены на `sk-…`, `ghp_…`, `AKIA…`,
`BEGIN … PRIVATE KEY`, `Bearer …` — совпадений нет (числовые chat/user id в
evidence — не секреты).

## 2. Побайтовая идентичность и композиция общих файлов

Все 48 файлов, затронутых линиями, сверены по blob'ам против tip'ов:

| класс | файлов | результат |
|---|---|---|
| байт-в-байт равны tip'у своей линии | 43 | `git rev-parse <tip>:<path>` == `<head>:<path>` |
| отличается только строкой версии | 1 (`tests/test_tool_coordinator_round1026.py`) | diff = ровно `2.58.245` → `2.58.247`; продуктовые правки A целы |
| общие файлы (3-way merge) | 2 | см. ниже |
| исправлены ассемблером (только ожидаемые строки тестов) | 2 | `test_p0_delta_routing.py`, `test_tool_loop.py`; продукт не тронут |

Три-сторонняя проверка выполнена мной через `git merge-file -p` с базой
`e3467ccb7` (в интервале `e3467ccb7..78abc866c` эти два файла не менялись,
поэтому база корректна):

| файл | стороны | rc | blob | sha256 | assembled == merge |
|---|---|---|---|---|---|
| `services/direct_chat_service.py` | A ours / B theirs | 0 | `81943b9bcbd2` | `752f9d575d99…` | true |
| `services/direct_l1.py` | C ours / A theirs | 0 | `b3cd02cc5eeb` | `cdcd6c8579f1…` | true |

Швы не пересекаются в координатах базы: `direct_chat_service.py` — A
`249, 2018–2022, 2058–2060, 7859–7887`, B `13140…20416`;
`direct_l1.py` — C `99, 567, 925, 3191`, A `623–673`. Пересечений нет.
`structured_partial_from_result` в `services/` отсутствует (grep находит
только assert в тесте A); линия B его не вернула. Ключевые якоря линий
присутствуют: A — `media_delivered`, `_mark_turn_text_replied`,
`delivered_artifact`/`no_generative_path`, закрытый lore-гейт; B —
`author_entity_ids`, `_rag_originals`, `author_window`,
`<поиск_служебное>`, `<RAG_Memory>`-обёртка, `_memory_step_years`; C —
`FINAL_GOAL_MAX`, `L1Plan.final_goal`, нормализация, строка цели в
L2-блоке, `_DIRECT_L1_RULE7_PRODUCT_P0GM`, `_DIRECT_L1_MEDIA_ACTIONS_P0GM`,
описание `download_media`. Потерянных или переписанных вручную хунков нет.

## 3. Ассемблерная коррreктива A247-ASM-F1

Коммит `9f5813084` меняет только два тестовых файла (+22/−6), продуктовые
байты не тронуты. Я самостоятельно воспроизвёл причину:

- старые версии этих двух файлов (tip A) против составленного продукта:
  **4 failed, 76 passed** — ровно
  `test_shown_vs_total_reported`, `test_indirect_memory_block_labeled`,
  `test_rag_fallback_labeled_when_still_empty`,
  `test_query_chat_memory_count_reaches_model`;
- исправленные версии на кандидате: **4 passed**;
- старые ожидания (`Показано 1 из 312 сообщений`, `Контекст из памяти …`,
  `Широкий поиск …`) в продукте отсутствуют, новые строки
  (`<поиск_служебное>`, `совпадений=312`, `показано=1`,
  `выдача неполная`, `Отдельные сведения из памяти …`) — реальные строки
  `services/tool_router.py`.

Оценка: новые ожидания **обоснованы одобренным контрактом линии B**
(метаданные вынесены в служебный блок, метка производного слоя уточнена) и
**не ослабляют дискриминацию**. В `test_shown_vs_total_reported` одна
подстрока заменена четырьмя независимыми проверками (блок + общее число +
показанный объём + маркер неполноты). В `test_tool_loop` сохранена цель
теста — счётчик доезжает до модели (`совпадений=7`), добавлена проверка
блока; метод/запрос в этом тесте больше не называются, но их покрывает
собственный тест линии B `test_tool_router.py::test_header_with_count_and_period`
(`широкий префиксный поиск`, `совпадений=5`, `период=за неделю`, порядок
«материал → блок»). Ослабления контракта нет.

## 4. Канон L1: одна голова

Пересчитано на исполнении в дереве кандидата (`.venv`, Python 3.12.0):

- `APP_VERSION = 2.58.247`;
- активный канон `DIRECT_L1_PLANNER_SYSTEM_PROMPT`: sha12 `ce6931304b24`,
  21605 символов; прежний слепок EVR6 — `619290834387`;
- `factory_set_fingerprint()` = `10efa51a8dae` = `FACTORY_SET_SHA256_12`;
- `seal_integrity()` = `{}`; seal L1 = `("l1-planner-final-goal", "ce6931304b24")`;
- лестница `prompts.direct_l1_planner_system_prompt`: **21** ступень, **21/21**
  указывают на те же живые байты; ступень от EVR6 ровно **одна**;
- `final_goal`, правило 7 и абзацы медиа присутствуют;
- блочная карта `factory_texts()`: 113 блоков, base→candidate
  **changed=1** (`direct.base.l1_planner`), **added=0**, **removed=0** —
  остальные тексты, включая владельческие, байт-в-байт.

Канон трогает только линия C: в diff'ах A и B нет `chat_prompts.py`,
`prompt_migrations.py`, `prompt_registry.py`, `tool_schemas.py`. Второй
головы/конкурирующей цели нет.

## 5. Version wave и manifest

`27491b1e3`: **32 файла, +35/−35**, каждая изменённая строка — только токен
версии (`APP_VERSION`, 4 экранированных JS-пина, 24 py-файла, 2 tools,
F8-meta). Неверсионных строк нет; `config/settings.py` diff — одна строка
`APP_VERSION` (+ release-note в той же строке). Пины пересчитаны против
фактических байтов: тесты версии/канона/фабрики зелёные (кроме 3 известных
pre-existing).

Manifest dry-run на финальном tip'е (`tools/release_manifest.py --dry-run`,
чистое дерево): `deployed_sha=f2cb38c84`, `version=2.58.247`,
`effect=deploy`, `dirty_tracked=false`, `release_branch=release/p0-2.58.247`.
`previous_sha` в worktree `null` (нет `.deploy/release.json`); на production
инструмент читает фактический манифест 2.58.246 → ожидаемо
`78abc866c / 2.58.246`. SHA-манифеста и HEAD совпадают.

## 6. Тесты и доказательство pre-existing

Точный кандидат, тот же интерпретатор (pytest 9.1.1), `-p no:cacheprovider`:

| набор | файлов | passed | failed |
|---|---|---|---|
| 5 собственных suite линий | 5 | 55 | 0 |
| полный набор §7 assembly | 96 | **2826** | **17** |
| тот же набор на базе `78abc866c` (без 5 новых файлов линий) | 91 | **2773** | **17** |

Идентификаторы всех 17 падений на базе и на кандидате **совпадают**
(0 новых падений). Дополнительно три падения перезапущены точечно на обеих
ветках с одинаковым результатом:

1. `test_asap_fc_voice_l1_decision_profile.py::test_direct_service_l1_payload_gets_profile_from_turn_frame`
2. `test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools`
3. `test_webapp_f9_round1025.py::TestInvariants::test_secrets_count_28`

Static: `py_compile` 69/69; `node --check` 4/4 rc 0; `git diff --check` с
`core.whitespace=cr-at-eol` — ровно 2 замечания, оба в markdown-evidence
линии B.

## 7. Независимые контрпримеры (свои данные, временные БД)

1. **Пустой генеративный путь + доставленный артефакт.** Свой сценарий
   («скинь ролик с моржем файлом», payload `download_media` success, пустой
   Writer): ровно один dispatch, F6-follow-up не создан, второго текста нет,
   реакции нет. На базе проба падает: создаётся второй детерминированный
   текст.
2. **Ноль фактов, автор+период.** Своя temp-SQLite (другой чат/автор/тексты,
   декабрь 2025): pre-plan блок содержит чужие слова; после
   `_apply_plan_memory_scope` в payload остаются только originals автора,
   блок начинается с `<RAG_Memory>`, чужой материал удалён, `retrieve`
   получает author-axis и `period_fill`. На базе шва `author_uid` ещё нет.
3. **Разговорная реплика на видео / явный файл.** Реплика «смотри, как кот
   танцует» при reply-to-video → 0 шагов и 0 dispatch; явная просьба
   «пришли этот ролик файлом» → шаг `download_media`. Проба проходит и на
   базе: это no-regression проверка; C-фикс медиа — канон/описание и
   capability-gating, а не смена этого dispatch-пути (см. ограничения).
4. **final_goal.** При наличии цели L2-блок содержит
   `цель хода: новое поздравление для брата`; при отсутствии цели блок
   **побайтово равен базе**: sha256 `c3ca3cb816e41996a37a2f735f2071181adb58974d82fa8a25d2829a42ef1e4e`,
   594 символа на обеих ветках.

## 8. Безопасность, данные, конфигурация

- DDL/миграции: 0. В `services/database.py` только аддитивный `years=` и
  `ORDER BY timestamp DESC` в read-only чтении; `CREATE/ALTER/DROP/INDEX`
  отсутствуют; схема остаётся **v48** (`_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE = 48`).
- Новые флаги/поля конфигурации: 0; `config/settings.py` изменён только
  версией.
- Embedding/model: ни один файл embedding/control-plane/model-swap не
  затронут; смена модели/переиндексация не запускается.
- Секреты/бинарники: не добавлены.
- Совместимость старых потребителей `finalize_mode`: старые значения
  `structured_partial`/`fallback_phrase` в `services/` больше не
  встречаются; новый потребитель `checkup_service` обновлён; висячих
  ссылок нет.

## 9. Выкладываемость и обязательные postdeploy-проверки

Кандидат `f2cb38c84` **выкладываем** после фиксации этого APPROVED-вердикта.
Ветка запушена, дерево чистое, manifest identity совпадает, DDL/миграций
нет, откат — код-only на `78abc866c`.

Обязательные проверки после выкладки (DevOps, до закрытия релиза):

1. **Identity/health**: `/healthz` 200 и версия `2.58.247`; `.deploy/release.json`
   `deployed_sha=f2cb38c84…`, `version=2.58.247`, `effect=deploy`,
   `previous_sha=78abc866c…`; `systemctl is-active admin_bot`; `NRestarts=0`
   после штатного рестарта; статус процесса старше manifest `deployed_at`.
2. **Schema/DDL**: `PRAGMA user_version` = 48; миграций не применено; логи без
   DDL-ошибок; короткий read/write smoke БД.
3. **Prompt effective-state**: активная L1-ревизия — P0GM
   (`ce6931304b24`/`l1-planner-final-goal`) либо явный кастом владельца;
   `factory_set_fingerprint()` = `10efa51a8dae`; `seal_integrity()` пуст; нет
   `integrity_reject`; ровно одна голова лестницы.
4. **Embedding/model**: сохранённые модель/провайдер/размерность эмбеддингов
   не изменились; смена модели/теневая пересборка не стартовали.
5. **Bounded live check** (1–2 сообщения в рабочем чате): ход с tool-evidence
   и пустым Writer не публикует программный partial/заглушку; доставленный
   артефакт не даёт второго текста/follow-up; `query_chat_memory` отдаёт
   материал первым, служебный блок — в конце; запрос «автор + год» даёт
   originals автора в `<RAG_Memory>`; реплика на видео не вызывает
   `download_media`, явная просьба о файле — вызывает.
6. **Experience tick / summary**: плановый experience-tick срабатывает
   (лог/планировщик без новых исключений); поведение summary в ЛС и группе
   не изменилось (smoke публикации/доставки).
7. **Disk/hygiene**: `python manage.py disk audit` и
   `python manage.py disk cleanup --apply` (deploy-пул keep=2); свободное
   место в норме; временные артефакты деплоя удалены.
8. **Logs/secrets**: в изменённых контурах (direct, tool_router, memory
   retrieval, prompt policy) нет новых traceback; в логах/манифесте нет
   секретов.
9. **Rollback**: код-only `78abc866c` (2.58.246), без восстановления БД;
   после отката отдельно проверить effective prompt (см. N3): persisted
   P0GM-ревизия может остаться, `ROLLBACK_MIGRATIONS` — декларативная карта,
   не автоматическое применение.

## 10. Findings

**Blocking: нет.** Проверены и не подтверждены все блокирующие классы:
потерянный/изменённый хунк линии, ослабленный дискриминатор, вторая голова
канона, устаревший пин, посторонний продуктовый код, секреты, несовпадение
manifest/SHA.

Non-blocking (стабильные ID, не блокируют выкладку):

- **R247-DR1-N1 (accuracy).** В `assembly.md` `commits_above_base=13` и
  `files=79` относятся к код-кандидату `9f5813084`; финальный tip
  `f2cb38c84` содержит 14 коммитов/80 файлов (добавлен только
  `assembly.md`). Код не меняется; manifest на финальном tip'е уже
  `f2cb38c84`.
- **R247-DR1-N2 (hygiene/config).** При дефолтном `core.whitespace`
  `git diff --check` показывает CR-at-EOL на добавленных строках
  CRLF-файлов (`prompt_registry.py`, часть тестов, `settings.py`); это
  свойство репозитория/конфигурации, а не дефект кандидата. С
  `-c core.whitespace=cr-at-eol` остаются ровно 2 документированных
  markdown-замечания линии B.
- **R247-DR1-N3 (rollback caveat).** Code-only откат возвращает код
  2.58.246, но не обязан возвращать persisted prompt: `ROLLBACK_MIGRATIONS`
  — карта слепков, не автоприменение. Для полного отката канона нужен
  штатный prompt-release rollback; в runbook postdeploy проверить
  effective-state после отката.
- **R247-DR1-N4 (proof limitation).** Медиа-проба (c) проходит и на базе:
  C-фикс в этом пути — канон/описание и capability-gating (выбор модели),
  а не изменение `derive_simple_steps`. Runtime-диспетчеризация здесь не
  регрессировала, но и не является новым дискриминатором; контракт C
  подтверждён статически (канон, описание, capability-тесты).

## 11. Что осталось непроверенным (честно)

- Реальное качество формулировок/«человечность» на живых чатах — не
  инженерный критерий по `BOUNDED ACCEPTANCE`; проверяется эксплуатацией.
- Effective-state production (health/version/schema/prompt/identity/disk) —
  только после выкладки; здесь production не затрагивался.
- `previous_*` манифеста в worktree отсутствуют (нет `.deploy/release.json`);
  на production они читаются штатным инструментом.
- Полный `pytest` по всему репозиторию не является практикой проекта;
  наборы выбраны по затронутым контурам, остаточные падения сведены к 17
  доказанным pre-existing.
