# Независимое ревью — P0-FTS-INDEX-INTEGRITY-01 (Reviewer, 2026-11-28)

## 0. Фактически проверенный объект

| Поле | Значение |
|---|---|
| Ветка | `fix/fts-index-integrity` |
| Финальный tip | **`afaac3e5845c3c6f96c9d7b10a03e0e81da147ee`**, tree `9e2bcc1287fac15286f5bfd06ee3c8f6d42a5754` |
| Код-коммит (финал) | `954a9734e850662824470a422f01c2d5e79513ca`, tree `0051765c…` |
| Предыдущий код-коммит линии | `d48c4f4de` (входит в `954a9734e`; проверялся в первом проходе, выводы перенесены только по неизменённым участкам) |
| База | `1defb4e05` (2.58.259, задеплоен) |
| Диапазон | `1defb4e05..afaac3e58` = 4 коммита, 7 файлов |

Метод: обе стороны выгружены `git archive` в чистые каталоги вне репозитория
(`%TEMP%\opencode\rev-fts\{base,cand,cand2}`), продукт/тесты/ledger не
редактировались; worktree кандидата при финале чист (`git status` пуст).
Интерпретатор: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`
(Python 3.12.0, SQLite 3.42.0 — та же версия, что даёт прод-сообщение
`malformed inverted index`).

Примечание к процессу: во время первого прохода в worktree появились
незакоммиченные правки (`services/database.py` +7, новый тест). Они вошли в
`954a9734e`; все числа ниже получены на **чистых** экспортах коммитов, а не на
рабочем дереве.

## 1. Покрытие требований (карта: 10 required, plan gate PASS)

- `FTSI-01`, `FTSI-02`, `FTSI-04` — прод-факты; их evidence должен дать
  DevOps-этап (BEFORE/AFTER). Кодом подтверждено, что обе наблюдаемые величины
  (`facts/fts_docs/docsize`, `orphan_docsize`) выводятся и различаются.
- `FTSI-03` — external-content FTS5, писатели синхронизируют индекс явно;
  проверено чтением схемы (`services/database.py:2467-2469`) и всех путей записи (§5).
- `FTSI-ACC-01` — детерминированный RED: подтверждён независимо (§2).
- `FTSI-ACC-02` — причина устранена в путях записи, без rebuild в горячем коде:
  подтверждено (§3–§5); `'rebuild'` вызывается только из maintenance-команды.
- `FTSI-ACC-03` — check/repair в существующей обвязке `manage.py memory`,
  без демона/планировщика/подсистемы; идемпотентность подтверждена (§4).
- `FTSI-ACC-04` — путь rebuild проверен на синтетической «прод-форме» (§4, P12);
  фактический прогон на production остаётся DevOps-этапом после ревью.
- `FTSI-ACC-05` — RED/GREEN + негативный контроль (чистая БД) + сравнение
  25 файлов база/кандидат: ни один посторонний тест не сменил статус (§2, §6).
- `FTSI-ACC-06` — DDL нет: `git diff 1defb4e05..afaac3e58` не содержит
  `CREATE/ALTER/DROP TABLE`, `CREATE INDEX`, `PRAGMA user_version`; версия схемы
  не менялась (последняя константа `_SCHEMA_VERSION_SELF_DIAG_SAMPLES = 49`).

## 2. RED / GREEN (мои собственные прогоны)

База `1defb4e05`, тесты кандидата:

```
pytest tests/test_fts_index_integrity_floor.py -q
6 failed, 1 passed
  test_restore_unique_conflict_leaves_no_orphan_docsize -> assert 2 == 1   (docsize 2, facts 1)
  test_restore_text_replacement_drops_old_tokens        -> assert [1] == [] (stale MATCH)
  test_dossier_portrait_insert_is_fts_indexed           -> assert 1 == 0   (facts 1, docsize 0)
  test_clean_database_has_no_fts_discrepancy            -> ImportError (нет inspect_*)
  test_fts_repair_heals_artificial_orphan_and_is_idempotent -> ImportError
  test_cli_fts_check_and_repair                         -> SystemExit:2 invalid choice 'fts-check'
  test_match_after_delete_returns_no_deleted_row        -> PASS (негативный контроль)
```

Кандидат `afaac3e58`:

```
pytest tests/test_fts_index_integrity_floor.py -q
7 passed
```

Заявленные Builder'ом числа совпадают с моими наблюдениями (6 failed/1 passed;
7 passed). Тест не тавтологичен: он падает на старом коде и проверяет два разных
класса расхождения (счётчики/orphan и токены/MATCH).

## 3. Второй путь утечки — `activate_dossier_generation` (portrait)

Фикс `954a9734e`: после `INSERT INTO graph_facts` портрет пишется в
`graph_facts_fts` **в той же** `write_transaction(_body, op_name=
"dossier_generation_activate")` (`services/database.py:6443`).

Независимая проверка (мой probe, не тест Builder'а):
- P10: portrait → `facts=1, docsize=1, orphan=0, missing=0`, MATCH находит
  (`match_morning=[1]`), `inspect.ok=True`; **на `d48c4f4de` тот же probe давал
  `facts=1, docsize=0, missing=1`, MATCH пуст, `inspect.ok=False`**;
- P13: повторная активация → `applied=0`, счётчики не меняются (дублей FTS нет);
- P14: замена текста портрета → `coffee=[]`, `evening=[1]`, docsize остаётся 1;
- P15: `delete_generated_facts` удаляет портрет → `(0,0,0,0)`, MATCH пуст.

Совместимость с dossier-потоками: `test_dossier_rebuild_round1022` +
`test_mca04b_dossier_rebuild_round1027` + `test_memory_dossiers_cleanup_round1022`
+ `test_memory_rebuild_round1021` + `test_memory_commands` — **210 passed** на
финале (и 210 на базе).

## 4. Риск-контрпримеры и свойства (независимые probes, финал `afaac3e58`)

| # | Проверка | Результат |
|---|---|---|
| P1 | тройной `restore_user_snapshot` с тем же снимком | PASS: `returned=2,2,2`, счётчики `(2,2,0,0)` неизменны, `match_beta=[800001]` стабильно |
| P2 | удаление факта после `fts-repair` | PASS: `rebuilt=True`, `match_gamma=[]`, `(0,0,0,0)` |
| P3 | `fts-repair` на здоровой БД | PASS: `rebuilt=no`, `before==after`, **sha256 файла БД до/после совпадает** |
| P4 | конфликт по UNIQUE с чужим id | PASS: старый id удалён, `orphan=0`, `match_zeta=[700007]`, чужой факт `match_eta=[2]` цел |
| P5 | атомарность: NOT NULL в середине снимка | PASS: `IntegrityError`, откат целиком — `(1,1,0,0)`, ни новых строк, ни FTS-мусора |
| P6 | атомарность: исключение в FTS-фазе (инъекция) | PASS: `RuntimeError`, **откатились и content, и FTS** (`text` вернулся, `match_iota=[1]`, `match_kappa=[]`) |
| P11 | токеновое расхождение при совпадающих счётчиках | НЕ обнаруживается (`inspect_ok=True`, `pragma='ok'`, `rebuilt=False`) — заявленное ограничение (§7) |
| P12 | «прод-форма»: 500 фактов + 20 orphan docsize + stale-токен | BEFORE `ok=False, facts=500, docsize=520, orphan=20, missing=0`; AFTER `ok=True, 500/500/0/0, db_integrity=ok`; ghost/predecessor исчезли; `COUNT/MAX(id)/SUM(LENGTH(fact))` до/после совпадают; повторный repair `rebuilt=no` |
| P7b | `fts-check` на `mode=ro` (rollback-journal БД) | PASS: `fts_integrity=skipped_readonly`, `orphan=1`, **хеши всех файлов БД до/после идентичны**, sidecar-файлы не появились |
| P8 | `fts-check` ro на здоровой БД | PASS: `ok=True`, `skipped_readonly` |
| P9 | `fts-check` при отсутствующем файле | PASS: `rc=1`, файл не создан |
| P16b | `purge_expired_graph_facts` | PASS: `purged=1`, `(1,1,0,0)`, `match_sigma=[]`, `match_tau=[2]` |
| P18 | `clear_direct_dialogue` | PASS: `cleared=1`, `(0,0,0,0)` |
| P19 | `forget_direct_facts` | PASS: `forgotten=1`, `(0,0,0,0)` |
| P20 | `forget_memory_facts` | PASS: `forgotten=1`, `(0,0,0,0)` |
| P21 | `purge_unconfirmed_graph_facts` | PASS: `purged=1`, `(0,0,0,0)` |
| P22 | цепочка «REPLACE удалил id 1 → снимок заново создал id 1 с новым текстом» | PASS: `(2,2,0,0)`, `match_unique=[2]`, `match_fresh=[1]` — diff-логика корректна |
| P23 | дубли id внутри снимка (last wins) | PASS: `facts=1, docsize=1`, `match_first=[]`, `match_second=[5]` |
| P24 | второй text-UPDATE: `upsert_generated_dossier` | PASS: тот же id, `(1,1)` → `(1,1)`, `match_radios=[]`, `match_gramophones=[1]` |
| P17 | `inspect` на БД без таблиц FTS | FAIL (robustness): `OperationalError: no such table: graph_facts_fts` — см. B-1 |

Итого: 22 из 23 содержательных контрпримеров PASS; единственный FAIL — P17
(недостижимо в проде, BACKLOG_ONLY), P11 — документированное ограничение.

## 5. Аудит всех путей мутации `graph_facts`

Поиск по `services/ handlers/ tools/ web/` (`INSERT`, `INSERT OR IGNORE`,
`INSERT OR REPLACE`, `DELETE FROM graph_facts`, `UPDATE graph_facts SET`,
динамические `DELETE FROM {table}`): записей `graph_facts` вне
`services/database.py`, `services/dossier_rebuild_jobs.py`,
`services/memory_rebuild.py` нет (в `handlers/`, `web/`, `tools/` — только
SELECT/отчёты и `graph_facts_vec`).

Подтверждено чтением и исполнением:

| Путь | Порядок | Проверено |
|---|---|---|
| `insert_graph_fact` | INSERT + FTS в одной транзакции | все тесты |
| `activate_dossier_generation` portrait (new) | INSERT + FTS в одной транзакции | P10/P13 |
| `activate_dossier_generation` portrait (replace) | FTS delete → UPDATE → INSERT | P14 |
| `activate_dossier_generation` person_fact / meme | INSERT + FTS | код |
| `upsert_generated_dossier` | FTS delete → UPDATE → INSERT | P24 |
| `delete_graph_fact` | FTS delete до content | P2 |
| `purge_expired_graph_facts` | FTS delete `IN (...)` до content | P16b |
| `clear_direct_dialogue` / `forget_direct_facts` / `forget_memory_facts` | FTS delete до content | P18/P19/P20 |
| `purge_unconfirmed_graph_facts` | FTS delete до content | P21 |
| `memory_rebuild.delete_generated_facts` | `_guarded_delete` FTS до content | P15 |
| `restore_user_snapshot` | diff `{id: fact}` до/после REPLACE, одна транзакция | P1/P4/P22/P23 |
| метаданные (`status/weight/expires_at/supersedes/valid_*/target_user/belief_meta/provenance`) | текст `fact` не меняется → FTS не нужен | grep: ровно 2 `UPDATE ... SET fact` (6479, 13489) |
| миграции v4…v12 (rebuild `graph_facts`) | id/текст 1:1, FTS не пересоздаётся | код, DDL в диффе нет |

Заявленная выборка «7 путей удаления + 2 text-UPDATE» **подтверждена**, лишнего
не найдено.

## 6. Регрессия (сравнение база vs финал, одинаковые 25 файлов)

| Набор | База `1defb4e05` | Финал `afaac3e58` |
|---|---|---|
| 25 профильных файлов (database, graphrag_*, dossier*, memory_*, history_*, origin_v9, ur_c_3_real_fts, provenance, direct_chat, tool_router, summary_memory, новый FTS-файл) | **6 failed, 1169 passed** | **1175 passed** |
| Профиль Builder'а (6 файлов, `test_database` и др.) | — | **301 passed** (совпало с заявленным) |
| dossier/cleanup/rebuild/commands (5 файлов) | 210 passed | 210 passed |
| 4 файла вместе (graphrag_database + origin_v9 + history_graph_worker + graphrag_memory) | — | **306 passed** (pytest-timeout из отчёта Builder'а у меня **не воспроизвёлся**) |
| Два предсуществующих red | 2 failed (`assert 2 == 1`, coalesced-логи) | те же 2 failed, те же assert |

Разница база→финал = ровно 6 новых поведенческих проверок; ни один посторонний
тест не сменил статус → регрессий не обнаружено. Два red-а достоверно
предсуществующие (идентичны на базе; касаются coalescing логов
embedding-поколений, не FTS фактов).

Изоляция: изменены только `manage.py`, `services/database.py`,
`services/dossier_rebuild_jobs.py`, `services/memory_rebuild.py`,
`tests/test_fts_index_integrity_floor.py`, 2 evidence-файла. `web/**`,
`services/factcheck_planner.py`, `search_aggregator.py`,
`mca_retrieval_context.py`, `direct_chat_service.py`, `bot.py`,
`services/loop_lag_watchdog.py`, version-пины — не тронуты.
Evidence-хеши совпали: `audit-followup.md` = `BCF933D1…A63A`,
`builder-2026-11-28.md` = `23295288…DA35`.

## 7. Findings

IN_SCOPE: нет.
CRITICAL_OUT_OF_SCOPE: нет.

**B-1 (BACKLOG_ONLY, robustness).** `inspect_graph_facts_fts` падает
`OperationalError: no such table: graph_facts_fts`, если FTS-таблиц нет, хотя
рядом счётчик `_docsize` обёрнут `try/except` с комментарием «честный ноль».
Repro: создать БД, `DROP TABLE graph_facts_fts`, вызвать `inspect`.
Expected: честный отчёт (`fts_integrity=unavailable`) или понятная ошибка.
Actual: необработанный `OperationalError`. Не блокирует: схема всегда создаёт
FTS5 (`CREATE VIRTUAL TABLE IF NOT EXISTS`), в проде состояние недостижимо.

**B-2 (BACKLOG_ONLY, документированное ограничение).** Токеновое расхождение
при совпадающих счётчиках (`docsize == facts`, без orphan/missing) не
обнаруживается: `fts_integrity=ok`, `PRAGMA integrity_check='ok'`,
`fts-repair` → `rebuilt=no`, stale-токены остаются (`match_omega=[]` при живом
тексте, `match_tampered=[1]`). Repro: P11. Заявлено в evidence; после фикса
ни один писатель такое состояние не создаёт, а прод-БД чинится по счётчикам
(orphan=20 → rebuild). Возможное улучшение: `fts-repair --force` /
безусловный `'rebuild'` — отдельным решением, не в этом слайсе.

Наблюдения (не findings): `restore_user_snapshot` читает всю таблицу дважды
внутри single-writer транзакции (44k строк — десятки мс, путь редкий,
admin-rollback); `fts-check` не проверяет `PRAGMA query_only` заранее, а
пытается выполнить FTS-команду и распознаёт readonly-ошибку (на файл ничего не
пишется — P7b); синтетическая «20 orphan» НЕ воспроизводит прод-текст
`malformed inverted index` (SQLite 3.42 у меня даёт `ok`), т.е. прод-БД может
иметь дополнительную структурную порчу — DevOps должен подтвердить исчезновение
сообщения после rebuild.

## 8. Ограничения доказательств

- Production не трогался: все проверки — на временных БД. `FTSI-01/02/04` и
  `FTSI-ACC-04` закрываются только фактическим BEFORE/REPAIR/AFTER на проде
  (DevOps, после APPROVED).
- Прогоны на выгрузках `git archive` без `media/`, `docs/` (влияет только на
  не связанные prompt-golden, которые проходят при наличии `plans/`).
- Внешние LLM/embedding-сервисы в probes не вызывались.

## 9. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.** Кандидат `afaac3e58` устраняет оба
найденных пути рассинхронизации FTS, добавляет идемпотентную проверку/починку в
существующей обвязке, не содержит DDL и регрессий, атомарен и идемпотентен по
независимым контрпримерам. Финальный `VERIFIED` не может быть выставлен до
production-этапа DevOps (`fts-check` → `fts-repair` → `fts-check`, счётчики
до/после, `PRAGMA integrity_check`).
