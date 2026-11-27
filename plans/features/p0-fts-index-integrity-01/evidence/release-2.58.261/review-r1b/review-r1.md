# Дельта-ревью 2.58.261 перед деплоем — r1 (rev-261c)

**Вердикт: APPROVED_FOR_DEPLOY** по продуктовому SHA `534c3c5c53c183ebbd43894aaf5fdf489f300cd7` (2.58.261).

Кандидат проверен в worktree `fts-index-integrity-2-58-261-3cf2781692f1-8cbf41de` (branch `release/2.58.261`).
База деплоя: `7b68bd25d6f35df23695090c9a049c1173210987` (2.58.260).

## 0. Смещение кандидата во время ревью (важно для деплоя)
- Заявленный tip `f7261e43f9` **сдвинулся** во время ревью на `f0dc7d87841` (`docs(fts): record independent delta review verdict…`, +15 строк только `assembly.md`).
- `git diff --stat 534c3c5c5..HEAD -- services/ tests/ manage.py config/ web/` = **пусто** → продуктовое дерево идентично `534c3c5c5` и на `f7261e43f`, и на `f0dc7d878`.
- Заявленный в брифинге sha `assembly.md` `64fe5d80…` устарел: сейчас `d877926fbe5c…` (дописан §11 «Independent delta review»). Продуктовый SHA не затронут.
- `git status --porcelain` в release-worktree на обоих tip — 0 строк (чисто). `migrations/`, `services/pg_db.py`, `web/api/routes.py` — 0 изменений от базы.

## 1. Состав дельты `7b68bd25..HEAD` (83 файла)
Продуктовое/тестовое 35 файлов (`product-delta.txt` подтверждён независимо):
- код: `config/settings.py` (только строка `APP_VERSION`, diffstat 1+/1-), `manage.py` (+82: `memory fts-check` read-only / `fts-repair`), `services/database.py` (+7), `services/dossier_rebuild_jobs.py` (+91/-…), `services/memory_rebuild.py` (+125), `services/direct_chat_service.py` (14±);
- тесты: новый `tests/test_fts_index_integrity_floor.py` (293 стр.), `tests/test_vmq_mem_slice_d.py` (+67);
- 27 остальных test/tool-файлов: проверено фильтром `git diff -U0 … tests/ tools/ | grep '^[+-][^+-]' | grep -v 2.58.26[01]` → вне нового файла **нет ни одной изменённой строки, кроме версионных строк**. Ослабления ассертов нет.
- Остальное — `plans/**` (evidence/assembly). Посторонних продуктовых файлов нет; `APP_VERSION = "2.58.261"` (пины проходят).

## 2. Дискриминационность тестов (прочитаны построчно)
`tests/test_fts_index_integrity_floor.py` — 7 тестов, реальная SQLite-FTS, без моков целевого поведения:
- UNIQUE-конфликт при `restore_user_snapshot`: `facts==docsize`, `orphan==0`, MATCH находит только новый id (RED на базе: 2≠1);
- замена текста по PK: старые токены исчезают из MATCH, новые находятся; после `delete_graph_fact` — 0/0;
- негативный контроль чистой БД: `inspect_graph_facts_fts.ok is True`, docsize==fts_docs==facts;
- портрет досье через прямой INSERT: `facts==docsize==1` + MATCH (RED: docsize 0);
- `repair_graph_facts_fts`: искусственный orphan → `ok=False`, rebuild → heal, повторный запуск `rebuilt=False` (идемпотентность);
- CLI `memory fts-check` (rc=1 при расхождении, read-only) / `fts-repair` (rc=0, no-op повтор).
`tests/test_vmq_mem_slice_d.py` (D1): `test_bot_origin_profile_keeps_accepted_old_period_row` — профиль из `bot_direct_reply` не должен уничтожать уже принятую `period_fill`-строку, база не замещается; **дифференциальный контроль** `test_admissible_profile_replaces_period_row_but_not_base` — тот же профиль с `chat_history` обязан вытеснить только period-строку. Пара тестов различает «фильтровать» и «фильтровать И потерять», т.е. не тавтологична.

## 3. Независимо выполненные проверки (мои прогоны, не пересказ)
- `pytest tests/test_fts_index_integrity_floor.py -q` на tip → **7 passed** (6.04 s).
- `pytest tests/test_vmq_mem_slice_d.py -q` на tip → **43 passed** (7.08 s); целевые D1-два → 2 passed.
- **RED на базе** `7b68bd25` (release-2.58-260 worktree, файл теста скопирован, прогон, файл удалён, worktree вернулся к исходному состоянию) → **6 failed, 1 passed**; единственный проходящий — `test_match_after_delete_returns_no_deleted_row` (регресс-страж существующего синхронизированного delete, а не новый RED). Причина падений: `invalid choice: 'fts-check'`, docsize/orphan-ассерты.
- `SHA256SUMS`: пересчитаны **все 28** хешей → 0 mismatch, 0 missing.
- `identity.txt` воспроизведён: 7 файлов байт-идентичны кандидатам `afaac3e58` (FTS) и `b34cd21d1` (VMQ D1).

## 4. Manifest / откат / схема
- `manifest-deploy.json`: previous `7b68bd25…`, previous_version 2.58.260, version 2.58.261, `dirty_tracked=false`, release_branch `release/2.58.261`.
- `manifest-rollback.json`: `effect=rollback` на тот же previous; **code-only**, т.к. DDL 0.
- `ddl-check.txt`: `ddl_delta=0`, `changed_migrations_or_pg_db=[]`, `user_version_target=49` не менялся, в добавленных строках `database.py` нет DDL-ключевых слов (только `INSERT INTO graph_facts_fts`). Реальная DDL-дельта независимо: `git diff --name-only … -- migrations/ services/pg_db.py` = 0 файлов.

## 5. Риски, рассмотренные отдельно (не блокирующие)
- `_fts_delete_tokens`/`_fts_insert_tokens` — best-effort (ошибка → debug-лог), поэтому при частичном сбое расхождение может остаться, но `inspect` его не увидит (считает только docsize). Митигация существует: `fts-repair` (rebuild) чинит stale-токены; функция новая и ручная, не в hot-path. → BACKLOG_ONLY, не блокер.
- `restore_user_snapshot` теперь дважды читает `{id: fact}` из `graph_facts` в одной транзакции — это фоновая пересборка досье, объём ограничен профилем чата; при 44k строк это две полные выборки id+текст, приемлемо для штатной операции восстановления.
- Семантика D1 подтверждена: `_rag_append_period_rows` и раньше отбрасывал self-referential origin (строка 18120), поэтому новый `admissible`-фильтр не создаёт двойной фильтрации, а только запрещает удаление `period_fill` при пустом допустимом профиле.

## 6. Замечания
- **F-261C-01 (BACKLOG_ONLY, evidence-hygiene)**: `raw/SHA256SUMS` покрывает 28 файлов `raw/`, но не сам `assembly.md`; после дописывания §11 его sha изменился (`64fe5d80…` → `d877926f…`). Проверяемость self-hash из манифеста отсутствует (то же отмечено в rev-261 r1).
- **F-261C-02 (BACKLOG_ONLY)**: release-ветка продолжает получать docs-коммиты после ревью (f7261e43f → f0dc7d878). Деплой обязан фиксировать SHA; при `git pull --ff-only` приедет `f0dc7d878`, что безопасно (дерево продукта = `534c3c5c5`), но указание «tip = f7261e43f» в брифинге уже неверно.
- **F-261C-03 (BACKLOG_ONLY, чужое/предсуществующее)**: в `release-2-58-260` worktree 3 untracked evidence-файла (llm-vision-scheduler-p0, не мои); в `C:\Code\Python\adminbot` (master, не участвует в релизе) грязное дерево: изменённые `plans/**/requirements-map.json` и untracked `tmp_*.py`, `tmp_rows.txt`, media-файлы. К кандидату отношения не имеют, но master-чек дirty.
- `rev-261b/` (Temp) содержит рабочие файлы предыдущего раунда — не мусор репозитория, но при желании закрыть housekeeping-ом.

## 7. Что не проверялось
- Реальный прогон на production и postdeploy-поведение (вне задачи этого ревью).
- Полный оффлайн-прогон всего набора (не требуется: предсуществующие red-ы воспроизведены на базе в `raw/base-reds-*`, фокусный 69 passed подтверждён составом 7+43+19).
- UI-слой не затронут (изменены только backend/services/CLI + тесты), Playwright/Browser Use не применимы.

## Итог
Продуктовый кандидат `534c3c5c5` = проверенный набор; блокирующих дефектов нет, RED→GREEN воспроизведён независимо, DDL 0 и code-only откат подтверждены, манифесты и хеши сходятся. **APPROVED_FOR_DEPLOY.**
