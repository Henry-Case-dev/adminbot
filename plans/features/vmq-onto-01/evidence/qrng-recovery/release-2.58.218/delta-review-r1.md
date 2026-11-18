# 2.58.218 - независимое дельта-ревью (деплой-гейт), R1

Кандидат: release/qrng-f01-2.58.218, tip e6239230656dd807ba1ba63a9913a86c09ccefef (evidence),
content tip 50b1dd6b32160d1ffbe393ebfa1701987fdde7b6 (6f2b7da62 product + 50b1dd6b3 bump).
База / deployed: f68e7631dede326995b985bf8c3849d62def1bcb (2.58.217, content b6c9bb0b, schema 48, DDL 0).
Ревьюер: независимый, собственный чистый worktree review-qrng-f01-258218-delta-r-9414af08e90a-4aad8665
(detached от точного tip, git status --porcelain пуст до и после).
Python 3.12.0 (venv проекта), pytest 9.1.1, node v24.16.0, Windows. Только temp SQLite и инжектированный HTTP:
сеть, прод и деплой не затрагивались.

ВЕРДИКТ: APPROVED FOR DEPLOY - блокеров нет; 6 неблокирующих замечаний в backlog (раздел 8).

Покрытые ID: QRNG-RECOVERY-01 / F-01 (activation self-check batch scope), релизные гейты lineage,
schema/DDL, version pins, manifest/rollback/runbook, evidence accuracy.

---

## 1. Линейка и скрытые изменения

| Проверка | Команда | Результат |
|---|---|---|
| Ровно 3 коммита над базой | git rev-list --count f68e7631d..e62392306 | 3 |
| Продукт - чистый cherry-pick | git log -1 --format=%B 6f2b7da62 | трейлер "(cherry picked from commit 00d9ce3f84b4b83126d3f5544268c627e82df13c)" |
| Состав продукт-коммита | git show --stat 6f2b7da62 | 2 файла: services/mca_random_source.py 36+/5-, tests/test_qrng_f01_activation_batch_scope.py 234+/0- |
| Bump | git show --stat 50b1dd6b3 | 30 файлов, 32+/32- (только пины версии) |
| Evidence | git diff --name-status 50b1dd6b3 e62392306 | 6 файлов, все под plans/features/.../release-2.58.218/ |
| Весь поезд | git diff --shortstat f68e7631d 50b1dd6b3 | 32 files changed, +302/-37 (совпадает с assembly.md) |

Точное равенство одобренному продукту (git rev-parse <ref>:<path>):

| Файл | tip blob | blob в 00d9ce3f8 | sha256 |
|---|---|---|---|
| services/mca_random_source.py | 4192f0338fa4c6766dc721c68c4989ab73538589 | тот же | 0827075acf8f63004d16f31b8fa33e08c2c353f23d7717b141c2bf98f8d58111 |
| tests/test_qrng_f01_activation_batch_scope.py | 17d754ab6a23f879c09a1696867e3f2fc977ba3a | тот же | fb7f6951d33934d71b754b545175293e6d2a50760cc1a983e73400123bacc09a |

sha256 снят с сырых байтов blob (git cat-file blob + hashlib) и совпал с tests.json F-01 и assembly.md (раздел 2).
Cherry-pick прошёл без конфликтного разрешения: содержимое равно исходнику побайтово.

Защищённые пути байт-идентичны базе: services/database.py (c1c9650e), services/pg_db.py (00c64133),
deploy_v2.9.2.py (7dd5e02b), bot.py (5ddbe4c4); git diff --stat f68e7631d e62392306 -- web handlers migrations
пуст. Новых файлов, кроме одного теста и evidence, нет.

Волна пинов полная: состав bump-коммита совпадает с bump-коммитом предыдущего поезда (dc3d666b8, 2.58.217) -
Compare-Object дал пустую дельту, то есть ни один пин не пропущен и лишних нет. deploy_v2.9.2.py не содержит
пинов версии (0 совпадений 2.58. / APP_VERSION), поэтому его неизменность корректна. Единственное оставшееся
упоминание 2.58.217 в продукте - строка changelog APP_VERSION и исторический комментарий web/app.js:830,
оба не являются пинами.

## 2. Контракт F-01 на точном дереве

| Место | Проверено | Итог |
|---|---|---|
| services/mca_random_source.py:1247-1260 | _batch_clause: None -> пустая строка; пустая/пробельная строка -> " AND 0"; иначе " AND batch_id = ?" (параметризовано) | как заявлено |
| :1347-1350 | reserve_chunk(..., *, config_fingerprint, provider_ids, batch_id=None) - аддитивный, keyword-only | ок |
| :1363-1375 | порядок params = fingerprint + provider + batch совпадает с конкатенацией SQL | ок |
| :1369-1403 | один write_transaction, CAS WHERE batch_id = ? AND reserved_upto = ?, watermark-контракт не изменён | ок |
| :2761-2803 | _confirm_activation: резерв строго batch_id=str(batch_id); guard item.batch_id != batch_id; адаптер строится из израсходованного item (values=[item.value], batch_id=item.batch_id); write_state(activation_batch_id=str(batch_id)) только после непустого pick | ок |
| :2831-2897 | activate(): ветка отказа validation_failed / deposited=false (:2885-2892) не изменена | ок |
| :3236 | второй прод-вызов _do_refill -> _confirm_activation(batch_id) | без изменений |
| :3589-3591 | легаси dream chunk: reserve_chunk(chunk_size, config_fingerprint, provider_ids) без batch_id | поведение сохранено |
| :3000 | ручная проверка ключа -> activate() -> deposited проброшен в результат | ок |

git grep -c "class RandomStore" = 1, git grep "def reserve_chunk" = 1. Вхождений _confirm_activation
в services/ 3 до и 3 после (def + 2 вызова) - новых точек входа нет.

Прочитанные утверждения теста tests/test_qrng_f01_activation_batch_scope.py (не тавтологичны):
- test_activation_selfcheck_consumes_only_new_anu_batch:133-141 - anu (1,1), lfdr (0,0), activation_batch_id == anu_id, ровно одна запись журнала с purpose=activation_selfcheck, batch_id=anu_id, provider=anu, source=quantum, HTTP 1 вызов;
- test_activation_no_value_in_target_batch_is_honest_failure:166-173 - False, get_state() is None, чужая партия (0,0), consumed_upto=0, recent_draws()==[], HTTP 0;
- test_single_batch_activation_journal_and_state_agree:190-200 - регрессия одиночной партии;
- test_reserve_chunk_batch_scope_exact_and_empty_safe:219-232 - точный batch_id, пустой/missing -> [], легаси-вызов по-прежнему отдаёт самую старую партию.

## 3. Собственные прогоны (свой worktree, точный tip)

| Набор | Команда | Результат |
|---|---|---|
| F-01 focused | pytest tests/test_qrng_f01_activation_batch_scope.py -q | 4 passed (9.04 s) |
| random/P1/P2/P3/blocks A-E/QND/JS, 16 файлов | как batch focused-random-expanded в tests-2.58.218.json | 314 passed (46.42 s) |
| mandatory 24 файла | как batch mandatory-386 в tests-2.58.218.json | 386 passed (39.46 s) |
| schema/apps 8 файлов | как batch schema-apps-197 в tests-2.58.218.json | 197 passed (41.09 s) |
| JS: 4 заявленных падения | node tests/js/<file> | все 4 exit 1, как в evidence |
| JS: перепинованные | hotfix7, hotfix10 | HOTFIX7-SHELL-GLASS-HEARTBEAT-OK, HOTFIX10-GLASS-GEOMETRY-BG-OK, exit 0 |

Цифры evidence (4/0, 314/0, 386/0, 197/0, 118/4) воспроизводятся точно.

Про 4 падающих JS-файла (пре-существование доказано без отдельного прогона базы): все четыре
(asap6_wave2_ux_tabs, evol_cog_scene, round1025_ia_routing, ur_ui_settings) не входят в diff
f68e7631d..e62392306 (проверено поимённо), а web/ байт-идентичен базе; при идентичных входах и идентичном
harness причина падения не может происходить из дельты. Отдельный прогон на базе не дублировал.

## 4. Независимый counterexample (свои мутации, не переиспользованные)

Каждая мутация - правка в моём worktree, прогон focused-набора, затем git checkout -- <file>;
восстановление подтверждено равенством blob и sha256 0827075a...d58111, git status пуст.

| # | Мутация | Место | Результат | Кем убита |
|---|---|---|---|---|
| MUT-1 | пустой batch_id деградирует до "любой партии": " AND 0" -> " AND 1" | :1258-1259 | 1 failed / 3 passed | test_reserve_chunk_batch_scope_exact_and_empty_safe:223 (assert [ReservedChunkValue(provider='lfdr')] == []) |
| MUT-2 | "полезный" fallback: при пустом scoped-резерве добирать без scope | :2774-2775 | 1 failed / 3 passed | test_activation_no_value_in_target_batch_is_honest_failure:170 (assert (1, 0) == (0, 0)) - ловит именно расход чужой партии на пути отказа |
| MUT-3 (зонд честности B1) | удалён только contract guard, scope сохранён | :2777-2780 | 4 passed | не ловится - подтверждает заявленный backlog B1 |

MUT-2 содержательно важен: даже при сохранённом guard попытка "добрать" чужое значение фиксируется тестом
на уровне строк БД, то есть тест защищает не только атрибуцию, но и сам расход.

Публичная ветка отказа (B2) - моя отдельная runtime-проверка: временный пробник (вне репозитория, удалён
после прогона) с ANU-партией, искусственно исчерпанной сразу после зачисления, и живой LfDR-партией:
activate() вернул state=unverified, activated=False, deposited=False, blocker=validation_failed;
get_state() -> None, recent_draws() -> [], LfDR-партия осталась (0,0), событие random_activation
failed / validation_failed / stage=activate. Ложной активации и чужого расхода нет.

## 5. Схема, DDL, версия, манифест, откат, runbook

- services/database.py байт-идентичен базе; _SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE = 48 (:1876), шаг
  random_batch_provenance_v48 (:1865), PRAGMA user_version = 48 (:3798); каталога migrations/ в дельте нет.
  PostgreSQL: pg_db.py идентичен -> DDL 0.
- Мой runtime-smoke на temp SQLite: user_version 48, обе колонки (config_fingerprint, external_ref)
  присутствуют, повторный initialize() -> 48 (no-op), temp-каталог удалён.
- APP_VERSION = "2.58.218" (config/settings.py:3599); changelog содержит F-01 и "Prior 2.58.217";
  BOM EF BB BF сохранён, 3645 CRLF / 3646 LF до и после (один одиночный LF - пре-существующий, база та же).
- plans/docs/param-registry-round1025.meta.md: APP_VERSION 2.58.218, HEAD 6f2b7da62, счётчики 648/121/119/23.
- manifest-dry-run.json: version=2.58.218, previous_sha=f68e7631d, previous_version=2.58.217,
  dirty_tracked=false, .deploy создан для реконструкции и удалён; честно указано, что production-файл не
  читался (реконструкция документированного состояния). Поле "schema": 1 - версия формата манифеста, не схема
  БД (в rollback.json схема указана как 48).
- rollback.json: цель f68e7631d, schema 48, ddl 0, data_changes 0, отказ от DROP COLUMN/user_version=47;
  файл читается как корректный UTF-8 (проверено json.load).
- postdeploy-runbook-2.58.218.md: health/версия/identity (HEAD == release.json.deployed_sha)/schema 48 и обе
  колонки/disk audit и disk cleanup --apply (keep=2)/журнал без новых failed-активаций; раздел 2 - read-only
  SQL и pytest-проверка без расхода квоты; раздел 3 - live_activation: not_checked и прямой запрет
  искусственной активации; раздел 4 - откат без миграций.
- Секретов в evidence нет (скан по api_key/password/PRIVATE KEY/anu-key - 0 совпадений).

## 6. Может ли релиз ухудшить живое поведение 2.58.217

Диффу продукта - ровно 3 хунка в одном файле: новый _batch_clause, сигнатура/SQL reserve_chunk,
_confirm_activation. Селектор провайдера, реестр провайдеров, status_snapshot, anu_state, LfDR-refill,
sync_batch_provenance, prune и IBM-путь не менялись, поэтому реестр/селектор/статус/LfDR/"IBM 0 jobs" не
затрагиваются. Новых сетевых вызовов нет: self-check по-прежнему берёт значение из локальной партии
(адаптер с готовыми values), платные задания не появляются.

Единственное наблюдаемое изменение поведения - какую партию расходует self-check: теперь строго зачисленную
ANU-партию, а не самую старую (ранее могла уйти LfDR/NULL-партия). Это и есть предмет фикса; при одиночной
партии поведение идентично (тест 3). Старые данные не переписываются, миграция не нужна.

Живая активация до деплоя не требуется. Фикс применяется к следующей реальной активации; текущие
mca_random_state / журнал / резерв остаются как есть. Честная оговорка (B4): SQL-инвариант runbook, раздел 2,
может не выполняться для активаций, сделанных под 2.58.217 и ранее (остаточный след прежнего дефекта) - это
не признак регрессии 2.58.218.

UI/UX-гейт: не применим - визуального контракта кандидат не меняет (web/, handlers/, строки UI
байт-идентичны базе; единственная правка конфигурации - APP_VERSION и changelog), поэтому Playwright и
Browser Use для этого слайса не требуются.

## 7. Найденные дефекты

Блокирующих дефектов кандидата не найдено. Ни одно из замечаний ниже не нарушает замороженный контракт F-01
и не требует правки до деплоя.

## 8. Backlog (не блокирует деплой)

| ID | Sev | Замечание | Воспроизведение | Ожидание / факт | Disposition |
|---|---|---|---|---|---|
| B1 | low (test-debt) | Contract guard (:2777-2780) не покрыт тестом | MUT-3: удалить guard, scope оставить -> pytest tests/test_qrng_f01_activation_batch_scope.py = 4 passed | ожидается падение; фактически набор не различает наличие guard | BACKLOG_ONLY (заявлено в limitations.md; scope защищает расход, guard - вторая линия) |
| B2 | low (test-debt) | Публичная ветка activate() при _confirm_activation=False не покрыта тестом репозитория | focused-набор не проверяет ветку activate(); я проверил её отдельным пробником (раздел 4) | поведение корректно, но в CI не зафиксировано | BACKLOG_ONLY (поведение доказано вручную; тест - долг) |
| B3 | nit | Асимметрия нормализации: _batch_clause делает strip(), guard сравнивает без strip() | batch_id с пробелами: SELECT по stripped, guard отвергнет | fail-safe (расход без активации), с реальными id недостижимо | BACKLOG_ONLY |
| B4 | low (doc) | Runbook, раздел 2, ожидает state.activation_batch_id == draws.batch_id без оговорки о дате активации | активация под 2.58.217 и ранее с более старой LfDR-партией даёт законное расхождение | стоит ограничить ожидание активациями после 2.58.218 | BACKLOG_ONLY (документальная правка, деплой не блокирует) |
| B5 | low | _do_refill игнорирует результат _confirm_activation и возвращает ok=True (:3236) | pre-existing, кандидатом не изменено | честно указано в limitations.md, раздел 4 | BACKLOG_ONLY (вне скоупа F-01) |
| B6 | low | 4 JS-теста падают на базе (идентичные файлы и зависимости) | node tests/js/{asap6_wave2_ux_tabs,evol_cog_scene,round1025_ia_routing,ur_ui_settings}_test.js -> exit 1 | долг тестового окружения, не связан с поездом | BACKLOG_ONLY |

## 9. Ограничения доказательств

- Прод не затрагивался: ни деплоя, ни SSH, ни запуска сервиса; live_activation остаётся not_checked.
- Реальные ANU/LfDR-запросы не выполнялись: провайдерский HTTP инжектирован; это scope-fix, не изменение
  качества случайности. IBM paid jobs = 0.
- manifest-dry-run.json - реконструкция (production .deploy/release.json не читался); реальный манифест обязан
  быть построен на фактическом production-checkout после git pull - это шаг деплоя, не гейта.
- Полный JS-набор (122 файла) не перепрогонял: прогнаны 4 заявленных падения и 2 перепинованных файла;
  пре-существование остальных падений доказано идентичностью файлов и web/ базе, а не новым прогоном.
- Runtime-проверка публичной ветки отказа сделана временным пробником вне репозитория (удалён); это не новый
  harness и не замена тесту (см. B2).
- plans/workflow_state.md внутри релизной ветки устарел (2.58.162) - планирование живёт в каноническом
  checkout (master); для продуктовой дельты значения не имеет и находкой не является.
