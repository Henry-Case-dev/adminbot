# Дельта-ревью 2.58.261 перед деплоем — r1

**Вердикт: APPROVED_FOR_DEPLOY** (по продуктовому SHA `534c3c5c5`; см. F-261-DR1 про evidence-пакет).

## Кандидат и база
- База (deployed): `7b68bd25d6f35df23695090c9a049c1173210987` = 2.58.260.
- Продуктовый коммит: `534c3c5c53c183ebbd43894aaf5fdf489f300cd7` (bump + продукт).
- Заявленный tip: `47194090e` (assembly evidence). **Во время ревью ветка дописывалась**: `47194090e` -> `4094eaa17` -> `9f883c467` -> `f7261e43f` (final observed). Все дельты после `47194090e` — только `plans/**` (assembly.md, raw/*); `git diff --name-only 534c3c5c5..f7261e43f -- . ':(exclude)plans'` пуст.
- Срезы: FTS `afaac3e58` (не предок HEAD — перенесён байтово), VMQ D1 `b34cd21d1` (не предок HEAD — перенесён байтово).

## Покрытие проверок
1. **Tip/дерево**: HEAD на момент фиксации `f7261e43f`, `git status --porcelain` пуст. На `47194090e` в worktree были untracked probe-хвосты (`base-reds-4/5.*`, `registry-check.txt`, `tests-pins.txt`, `tests-round106.txt`); они закрыты коммитами `4094eaa17`/`9f883c467`, на итоговом tip дерево чистое.
2. **Delta**: `git diff 7b68bd25..534c3c5c5 --stat` = 77 файлов: 35 продуктовых/тестовых + 42 evidence/docs. Продуктовый состав совпадает с заявленным (`manage.py`, `services/database.py`, `services/dossier_rebuild_jobs.py`, `services/memory_rebuild.py`, `services/direct_chat_service.py`, `tests/test_fts_index_integrity_floor.py` (A, 293 стр.), `tests/test_vmq_mem_slice_d.py` (+67), `config/settings.py` + version-pin тесты/инструменты).
3. **Байтовая идентичность** (git blob): 5 FTS-файлов == `afaac3e58` (manage.py, services/database.py, services/dossier_rebuild_jobs.py, services/memory_rebuild.py, tests/test_fts_index_integrity_floor.py) — equal=True; `services/direct_chat_service.py` + `tests/test_vmq_mem_slice_d.py` == `b34cd21d1` — equal=True; `web/api/routes.py` == base (blob equal; фактический sha256 `6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30` = pin ROUTES_SHA256_F11).
4. **Bump**: `APP_VERSION = "2.58.261"`; коммит `534c3c5c5` — 29 файлов, 34/34 пар строк отличаются только `2.58.260`->`2.58.261`, `non_version_pairs=0` (проверено собственным скриптом по diff parent..bump).
5. **DDL**: `git diff --stat 7b68bd25..HEAD -- migrations/ pg_db.py` пусто; в `services/database.py` +7 строк — только `INSERT INTO graph_facts_fts(rowid, fact)` (FTSI-ACC-01), без CREATE/ALTER/DROP/TRIGGER; `_SCHEMA_VERSION_SELF_DIAG_SAMPLES = 49` уже на базе, `user_version` не менялся.
6. **Manifest dry-run**: `manifest-deploy.json` — previous `7b68bd25…`, previous_version 2.58.260, deployed_sha `534c3c5c5…`, `dirty_tracked=false`; `manifest-rollback.json` — `effect=rollback`, те же previous/* — **rollback code-only** (DDL=0).
7. **SHA256SUMS**: на `9f883c467`/`f7261e43f` — 28 записей, 28/28 совпали, пустых файлов 0; все 28 tracked-файлов raw/ покрыты (SHA256SUMS сам себя не хеширует — норма). Заявленные «22 записи» устарели: пакет дополнен stage-2 прогонами.
8. **Прогоны (мои, независимые)**: `pytest tests/test_fts_index_integrity_floor.py tests/test_vmq_mem_slice_d.py tests/test_vmq_oldrow_person_delivery.py -q` -> **69 passed** (сбор: 7 + 43 + 19). Заявленные в задании «43» и «19» подтверждены collect-only; «72» в старом `raw/tests-vmq-slice-d.txt` — устаревший артефакт до финального прогона, `raw/tests-final-261.txt` уже фиксирует 69.
9. **RED-половина FTS (моя)**: на checkout базы `7b68bd25` файл теста отсутствует; скопировал его как `tests/__probe_fts_floor.py`, прогнал — **6 failed, 1 passed**, затем probe удалил (verified). Т.е. фикс действительно меняет поведение, а не тавтологичен.
10. **Смысл кода/тестов (выборочно)**: `restore_user_snapshot` синхронизирует FTS по diff `{id: fact}` до/после REPLACE в одной транзакции (delete старым текстом + insert); `inspect/repair_graph_facts_fts` — read-only сверка + идемпотентный `'rebuild'`, вызываются только из CLI `memory fts-check/fts-repair` (авто-кронов нет); D1: `admissible = [row for row in profile_rows if not is_self_referential_origin(...)]` и замена `period_fill` только при непустом admissible; тест D1 содержит дифференциальный контроль (нейтральный origin обязан вытеснить period-строку, bot-origin — нет).

## Findings
### F-261-DR1 — IN_SCOPE (evidence packaging, НЕ блокирует деплой)
Заявленные пути ревью (`plans/features/p0-fts-index-integrity-01/evidence/2026-11-28/review/review-r1.md`, `plans/features/vmq-onto-01/evidence/vmq-mem/d1-period-fill-2026-11-28/review/review-r1.md`) **отсутствуют на release-ветке**. Документы существуют в коммитах `8f6ab3749` (FTS) и `30189d858` (VMQ D1), их sha256 в точности равны заявленным: `a9f57fa6b1e4d39cbd9d7cf4ad89c0f258dfc0eabcea9ae805e01f29e96959d5` и `fd36cf158b6c1d53fd15418b8560a89b6c74545923274ce5214148b9bb302f7e`. Продуктовые срезы `afaac3e58`/`b34cd21d1` также не предки HEAD (байтовый перенос, идентичность подтверждена). Требование: в `assembly.md` сослаться на коммиты/SHA ревью (docs-коммит), чтобы путь резолвился. Деплой не блокируется: код байтово равен проверенным срезам, доказательство проверяемо по хешу.
### F-261-DR2 — BACKLOG_ONLY (pre-existing)
`raw/tests-pins.txt`: 6 failed / 864 passed на tip; `raw/base-reds-4.txt`: тот же набор 6 failed на базе `7b68bd25` (21.84 s). Статически на базе подтверждено: schema-константа 49 уже есть, `TOOL_CALLING_TOOLS` = 18, `web/`-allowlist и `secrets=34` не связаны с дельтой. Кандидат эти падения не вызывает; это устаревшие пины/allowlist — отдельная test-lifecycle задача, не блокер. Аналогично `round106` 3 failed на базе и на tip (идентичный вывод).
### F-261-DR3 — INFO (закрыто в ходе ревью)
Грязное дерево на `47194090e` (7 untracked probe-файлов, включая 0-байтные `.err/.pid`) закрыто на `9f883c467`: артефакты либо удалены, либо вошли в evidence и SHA256SUMS; итоговое дерево чистое.

## Ограничения доказательств
- Полный suite и UI-стенды не запускались (узкое дельта-ревью, UI/`web/` в дельте нет; routes.py byte-identical).
- 6 pin-падений на базе я подтвердил базовым evidence + статическим состоянием базы, но не перезапускал их на базе (ограничение окружения/времени).
- Ревью-документы проверены по хешу и покрытию, но не пере-ревьюились содержательно (одобрения срезов уже существуют).
- Ветка активно дописывалась во время ревью; продуктовое дерево неизменно с `534c3c5c5`. Деплой пинить на `534c3c5c5` (или tip, у которого продуктовое дерево идентично), а не на произвольный следующий docs-коммит.

## Воспроизводимость
```
git rev-parse HEAD
git diff --stat 7b68bd25..534c3c5c5
git rev-parse HEAD:<file> afaac3e58:<file>        # побайтовая идентичность
python -m pytest tests/test_fts_index_integrity_floor.py tests/test_vmq_mem_slice_d.py tests/test_vmq_oldrow_person_delivery.py -q
# RED на базе: copy test_fts_index_integrity_floor.py в base checkout -> 6 failed, 1 passed -> удалить
```
