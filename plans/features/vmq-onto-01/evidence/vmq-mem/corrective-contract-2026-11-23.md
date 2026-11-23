# VMQ-MEM-02/03/04 — corrective contract (2026-11-23)

Роль: **Architect**. Локальное время: 2026-11-23 18:45 +12:00 (06:45Z).
Режим: read-only анализ + docs-only артефакт. Продуктовый код, тесты, DDL,
`plans/progress_scope.json`, `plans/workflow_state.md`, `requirements-map.json`,
`plan.md` и `backlog.md` не изменялись. SSH, deploy, Telegram, LLM и запись в БД
не выполнялись. Это контракт исправления, **не** VERIFIED и не product-code approval.

## 0. Вердикт

`ARCHITECT_ADJUSTMENT_REQUIRED` к corrective mapping `a343efc18`
(`evidence/vmq-mem/binding-root-cause-2026-11-23.md`, RC1–RC7).

- **RC1 валиден** и является первым bounded Builder-инкрементом.
- **RC2+RC3** — второй bounded инкремент (один писатель, один кандидат).
- **RC4–RC7** сохраняют порядок, но требуют сужений: четыре обязательные
  поправки ниже + ограничение short-stem в §5.1. Без них они нарушают
  frozen-инварианты (lineage, provenance, threshold, legacy bridge).

Четыре обязательные поправки:

1. **Lineage.** Master не содержит deployed memory line. `b81ec52aa` (2.58.238)
   не является предком master: `git merge-base --is-ancestor b81ec52aa HEAD`
   даёт exit 1; `services/mca_retrieval_context.py` на master — 792 строки,
   на `b81ec52aa` — 3 521 строка. Любой Builder обязан работать в отдельном
   worktree от `b81ec52aa`, а не на master. Artifact коммитится в master
   только как docs.
2. **C1 (RC5).** Producer-only исправление не меняет уже существующие 598
   `world_knowledge`-строк и не даёт `card years >1`: у них
   `message_timestamp/tg_message_id/source_ids = NULL`, `created_at` — 2026.
   Acceptance «611 → ≥N non-world; card years >1» на текущем архиве
   недостижим без отдельного backfill/read-path решения. RC5 делится на
   RC5a (producer, unit) и RC5b (existing data, отдельное решение).
3. **E1 (RC6).** «Subject-scoped порог» — это ослабление общего порога
   `PERIOD_MIN_SHARED_STEMS=2`, запрещённое контрактом. Пул E и так
   2026-тяжёлый (24/32), порог 1 впустит те же 2026-строки; годовая квота
   запрещена. E1 не входит в RC6 и откладывается до vector/recall-контракта.
4. **RC7.** Legacy lore 5–16 не имеют mapping (`mca_story_legacy_links = 0`)
   и message-refs; «14 lore → ≥N source spans» недостижим без новых данных/DDL.
   RC7 сужается до new-story bridge по существующим
   `mca_story_episode_links` + `mca_episodes.message_keys_json`.

Дополнительно: **active legacy = 12 (ID 5–16)**, а не 14. ID 3 и 4 имеют
`status='rejected'` и `excluded_from_retrieval=1`; ID 4 не является active
2022-историей. Историческая метрика 3/14 сохраняется как измеренная, но
знаменатель 12 active используется для приёмки RC1.

## 1. Входы и frozen-инварианты

| Что | Значение |
|---|---|
| Root cause | `evidence/vmq-mem/root-cause-mem02-03-2026-11-23.md`, sha256 `6ffae4fa…`, commit `0e84f545a` |
| PM binding | `evidence/vmq-mem/binding-root-cause-2026-11-23.md`, commit `a343efc18` |
| Plan | `plan.md` §17, corrective `VMQ-MEM-RC1` (RC1–RC7) |
| Deployed | `b81ec52aa4834896c8e901269e69058612ae81bf`, 2.58.238 |
| Snapshot | `snapshot-2.58.225.db`, sha256 `b907d4c1…`, schema 48, чат `-1002661910336` |
| Режим snapshot | `file:…?mode=ro&immutable=1`, `PRAGMA query_only=ON`; записей нет |

Frozen-инварианты:

- **Никаких** новых store/queue/table/DDL/embeddings/квот и изменений L1.
- **Никакого** ослабления порогов: `PERIOD_MIN_SHARED_STEMS=2`,
  `PERIOD_SOFT_FALLBACK_MIN_ROWS=2`, `_RAG_EPISODE_VECTOR_MIN_STEMS=2`,
  relevance-пороги сообщений и фактов остаются прежними.
- **Никакой** годовой квоты/доли старых фактов; год не выбирает строку.
- HC-TIME аддитивные поля (`time_kind/recorded_at/valid_from/valid_to/
  event_start/event_end/discovered_at`) сохраняются без переименования и
  переопределения.
- Один писатель на файл; `mca_retrieval_context.py` — VMQ-MEM,
  `direct_chat_service.py`/`database.py` — VMQ-M2, `mca_episodes.py` — VMQ-M1.
- Только read-only evidence; никакого deploy/SSH/LLM/Telegram; **VERIFIED не
  заявляется**.
- Сохранённые пользовательские настройки и чатовые override не сбрасываются;
  новых флагов нет.

## 2. RC inventory и disposition

| RC | Класс | В RC1? | В RC2+RC3? | Disposition |
|---|---|---|---|---|
| **RC-B1** | B episode selection | **да** | — | RC1: reserve active legacy before cap; scoring не менять |
| RC-B2 | B production path | нет | нет | RC7: new-story bridge по существующим links; legacy 5–16 — RFL-7 |
| RC-B3 | B degraded FTS | нет | нет | RFL-1: vector-нога; не сертифицируется |
| RC-D1 | D producer gap | нет | нет | вне retrieval; цель 60823 доставляется message-anchor через RC2, не fact |
| **RC-D2** | D budget | нет | **да** (RC3) | explicit-year base filter + capacity-based period slots; без year share |
| **RC-D3** | D sampling | нет | **да** (RC2) | narrow content match + rank внутри year-window; без `order="time"` truncation |
| RC-D4 | D FTS noise | нет | нет | RC4: year/preposition tokens вне content-FTS; default `prefix_or` не менять |
| RC-A1 | A1 policy/L1 | нет | нет | RFL-2: L1 `memory_scope` не наблюдался |
| RC-A2 | A1 morphology | нет | нет | RC4: аддитивный 3-символьный stem; threshold 2 не менять |
| RC-C1 | C provenance | нет | нет | RC5a producer; RC5b existing 598 — отдельное решение; C row не закрывается |
| RC-C2 | C metadata | нет | нет | RC6a: card metadata/alias; read-only |
| RC-E1 | E selection | нет | нет | **отклонён** как threshold weakening; defer to vector/recall |
| RC-E2 | E measurement | нет | нет | RC6a: alias-canon проба; без неё 0 links — measurement artifact |

## 3. Первый bounded инкремент: RC1 (B1)

### 3.1. Scope

- **Файл:** `services/mca_episodes.py`, только
  `list_stories_for_retrieval` (на 2.58.238 — строка 1741; legacy-запрос
  1777–1786; sort/cut 1789–1790).
- **Тест:** новый `tests/test_vmq_mem_rc1_episode_facade.py`.
- **Base:** `b81ec52aa` (2.58.238), отдельный worktree; master product-файлы
  не редактировать.
- **Не трогать:** `mca_retrieval_context.py`, `direct_chat_service.py`,
  `database.py`, `summary_memory.py`, `text_morphology.py`, `tests/*` кроме
  нового файла.

### 3.2. Минимальный контракт изменения

До `updated_at`-среза фасад резервирует ёмкость под **active legacy**:

1. Прочитать active legacy (существующий `LORE_STORIES_RETRIEVAL_PREDICATE`
   + `chat_id`) и новые истории (`repo.list_stories`).
2. Сначала отобрать active legacy (не больше `limit`), затем заполнить
   оставшуюся ёмкость новыми историями; объединённый набор отсортировать
   по `updated_at DESC` (стабильный tie-break по id) и вернуть `limit`.
3. `limit` остаётся жёстким верхним пределом; `kind/id/topic/story/last_ts/
   updated_at` сохраняются.
4. Фильтры не менять: `excluded_from_retrieval`, `verification='rejected'`,
   redirect-источники, mapped legacy не возвращаются; дублей нет.
5. Scoring `_episode_candidates` (`topic_tokens`, `overlap`) не менять.
6. Facade OFF (`MCA_EPISODES_COMPILER_FACADE_ENABLED=False`) идёт прежним
   `list_lore_stories`-путём; RC1 его не касается.

Если active legacy больше `limit`, резервируются самые новые legacy до
`limit`; новые истории в этом случае не добавляются. Если новых историй нет,
legacy всё равно возвращается (до `limit`).

### 3.3. Приёмка (fixture)

Фикстура: 213 new, 12 active legacy (ID 5–16), 2 rejected (ID 3–4),
`limit=200`; `updated_at` заданы так, чтобы до фикса часть active legacy
вытеснялась (как в snapshot, где dropped = {5,6,7,8}). Точный before-набор
фикстуры фиксируется в тесте; инвариант — **все 12 active legacy после фикса**.

- **Before:** output 200; хотя бы один active legacy отсутствует (snapshot:
  {9,…,16}, dropped {5,6,7,8}).
- **After:** output 200; legacy = {5,…,16}; ID 3–4 отсутствуют; new = 188.
- **Repo-honors-limit вариант:** fake repo возвращает 200 new (а не 213);
  legacy-резерв всё равно даёт {5,…,16}, total 200.
- **Негативы:** mapped legacy (через `mca_story_legacy_links`) не дублируется;
  excluded/rejected legacy не резервируется; redirect-источник не возвращается;
  повторный вызов детерминирован.
- **Существующие тесты:** `test_mca05_episodes_stories_round1027.py`
  (включая `test_legacy_no_auto_glue_unmapped_visible`, facade tests),
  `test_mca07_retrieval_context_round1027.py`, `test_p0_old_lore_quarantine.py`,
  `test_vmq_m1_episode_contract.py` — зелёные.

### 3.4. Приёмка (read-only snapshot, before/after)

Проба вызывает саму `list_stories_for_retrieval(db, -1002661910336, 200)` на
read-only snapshot `b907…` (или на его копии; запись запрещена):

| Метрика | Before (2.58.238) | After (RC1) |
|---|---|---|
| legacy IDs | {9,…,16} | {5,…,16} |
| rejected 3/4 | отсутствуют | отсутствуют |
| total | 200 | 200 |
| active legacy IDs 5–8 (2022/начало 2023) | отсутствуют | присутствуют |

Точный before-расчёт на snapshot: 200 new (из 212 в чате; 213-я история — другой
чат) + 12 active legacy, sort/cut 200 → legacy {9,…,16}, dropped {5,6,7,8}.
Это facade-срез, а не episode-канал: 3/14 в MEM-07 — результат downstream
scoring/top_k `_episode_candidates`, а не доказательство того, что фасад
отдавал только 3 legacy. RC1 чинит пул, не top_k.

Проба пишет только IDs/счётчики/`kind`, без текстов историй. JSON и test log
прикладываются к candidate. Snapshot 2.58.225 старше deployed 2.58.238 —
это RFL-3, не отмена pool-приёмки RC1.

### 3.5. Definition of Done RC1

- Focused test green; existing affected tests green.
- Snapshot before/after probe приложен.
- Независимый Reviewer проверил diff, тесты и negative controls.
- PM привязывает RC1 как инкремент; **VMQ-MEM-02/03/04 остаются REVIEW**,
  VERIFIED не добавляется.
- RC1 не считается закрытием B: production `<Old_Episode>` по-прежнему не
  использует episode-канал до RC7.

## 4. Второй bounded инкремент: RC2+RC3 (D3+D2)

### 4.1. Ownership и files

- **Один писатель.** `services/mca_retrieval_context.py` (аддитивное поле
  `RetrievalRequest`, default сохраняет текущее поведение),
  `services/direct_chat_service.py` (`_build_old_episodes`,
  `_rag_unified_rows`); `services/database.py` — только если существующему
  `search_messages_fts` нужен bounded helper (параметр `order` уже есть).
- **Один retrieval-движок.** Explicit-year message-anchor идёт через тот же
  `retrieve()` с аддитивным request-полем; второй путь/прямой обход
  `retrieve` запрещён. Это важнее сохранения файлового ownership: на время
  RC2 один писатель владеет обоими файлами, другие VMQ-MEM/M2-писатели не
  запускаются.
- PM mapping «RC2 = database+direct_chat_service» недостаточен: поле
  `RetrievalRequest` живёт в `mca_retrieval_context.py`. Это осознанная
  поправка контракта, а не параллельное письмо.

### 4.2. RC2 (D3): explicit-year message rank

- Триггер: `period_intent.is_explicit_year` в `_build_old_episodes`;
  `time_from/time_to` уже заданы; `lexical_time_window=True`.
- Запрещено: `order="time"` + `LIMIT` как единственный sampling для explicit
  year — апрельский 60823 не попадает в top20 (root cause).
- Требуется: узкий content-match (без 4-значного года и годовых слов, без
  предлогов/словаря тем) + relevance-order **внутри** year-window. Если
  `all_terms` слишком строг — bounded OR + rank; если rank-план дорог —
  разбить год на bounded окна (например, кварталы) и смержить по rank,
  честно назвав sampling. Полный проход корпуса без окна запрещён.
- Один bounded поиск; никакого второго retrieval-контура. Год-окно остаётся
  в SQL (`since_ts/until_ts`).
- **Latency:** измерить p95 bounded-вызова; предел — существующий блок-бюджет
  (+400 мс к baseline, как в NEXT-05) или меньше. Если не проходит — сузить
  match/окно, не ослаблять target.
- **Приёмка:** 60823 (2025-04-05, «Ну вот был у меня конфликт с Олей…») в
  top8/top16 по rank внутри 2025; before — отсутствует в top20 `order="time"`.
  Негатив: декабрьские 2025-сообщения не вытесняют 60823; 2024/2026 исключены
  окном; anchor канонический (`tg:`/`msg:`), без выдуманного ref.
- **Тест:** `tests/test_vmq_mem_rc2_message_rank.py`.

### 4.3. RC3 (D2): explicit-year base и slots

- Для explicit-year базовый срез не должен оставаться 2026-доминированным:
  либо передать year-window в базовый retrieval, либо отфильтровать базовые
  строки по целевому году до append. Out-of-year факты в доставленном блоке
  explicit-year вопроса — 0; unknown-year для explicit year не считается
  доказательством года и исключается (или явно помечается причиной).
- Append-бюджет: для explicit year, если base после year-filter тоньше
  `limit`, периодный добор может занять оставшуюся ёмкость до `limit`;
  отбор — существующий `select_period_rows` по evidence-rank. Это
  ресурсный предел, **не** годовая доля/квота. Глобальный
  `_RAG_PERIOD_SLOT_DIV` не менять; ветка explicit-year отдельная.
- Message-кандидаты period-вызова не выбрасывать молча: либо конвертировать
  в anchor существующими `_episode_anchor_of_ref`/`_add_anchor`, либо писать
  счётчик/причину в `period_stats`. Если цель доставлена через
  `<Old_Episode>` (RC2), fact-only `_rag_rows_from_result` допустим, но это
  должно быть видно в stats.
- **Приёмка:** D-блок: 0 фактов вне 2025; target/anchor 60823 присутствует;
  `2025:2 + 2026:10` больше не воспроизводится; current-state контроль
  остаётся свежим (2026, без historical leak); периодая статистика показывает
  capacity, а не year share; threshold/fallback не менялись.
- **Тест:** `tests/test_vmq_mem_rc3_period_slots.py`.

### 4.4. Границы RC2+RC3

Не входят: RC4 (A2/D4), RC5 (C1), RC6 (C2/E1), RC7 (B2), vector-нога,
L1/Writer, DDL, deploy. RC2+RC3 не запускаются одновременно с RC4/RC6
писателем в `mca_retrieval_context.py`; после RC1 и до RC4.

## 5. Последующие инкременты: сужения

### 5.1. RC4 (A2, D4)

- Файлы: `services/text_morphology.py` (аддитивный helper, **не** менять
  глобальный min-stem 4 для существующих вызовов),
  `services/mca_retrieval_context.py` (`_period_fts_keywords`,
  `period_subject_stems`/`period_subject_shared` — одна нормализация для FTS
  и `stems_shared`), `services/summary_memory.py`
  (`build_fts_query` additive mode/caller; default `prefix_or` не менять).
- Разрешён только 3-символьный вариант **content-токена**; запрещены
  варианты для `2025`, `год`, `года`, `году`, `годы`, `годов` и предлогов.
  Словаря тем нет.
- Порог 2 и условие soft fallback (`lexical_strict_passed == 0`) не менять.
- Проба (read-only, pool 32/64): `шизах`-вариант даёт shared≥2 1→5 (32) и
  1→7 (64); в пуле есть 2023–2025. E-контроль `годы` при наивном варианте
  добавляет `год`/`чат`-шум — это запрещено. Приёмка: ≥1 факт 2023/2024
  принят под `historical`; `шизах` 2026 не подменяет старый; E-контроль без
  нового шума; threshold не менялся.
- Тест: `tests/test_vmq_mem_rc4_short_stem.py`.

### 5.2. RC5 (C1) — split

- **RC5a (producer, unit):** найти фактический chat_history-producer,
  который ставит `world_knowledge` персональным subject_ref-фактам;
  исправить `fact_durability_decision`/`_attach_fact_provenance` так, чтобы
  **новые** персональные subject_ref-факты не получали world. Тест unit;
  существующие строки не трогать.
- **RC5b (existing 598):** отдельное решение (read-path «weak/world» метка
  без нарушения A85 или audited backfill с rollback). В RC1–RC7 не входит.
- Evidence: 598 world-фактов о Лехе имеют `subject_ref_id=15612`,
  `target_user=NULL`, `message_timestamp/tg_message_id/source_ids=NULL`,
  `origin=chat_history`, `created_at` 2026; content персональный. В subject
  scope всего 13 non-world строк (12 biographical + 1 opinion), 7 live после
  status/expiry-фильтров (root cause); все live — 2026. Поэтому producer-only
  **не** даёт `card years >1`; C row остаётся REVIEW, card-claim не заявляется.
- Тест RC5a: `tests/test_vmq_mem_rc5_subject_provenance.py`.

### 5.3. RC6 (C2/E2; E1 исключён)

- **RC6a (C2/E2):** `database.get_persona_card` аддитивно возвращает
  `message_timestamp/created_at/source_ref_id` рядом с существующим `fact`
  (форма/порядок списка facts не меняются); links — по
  alias-canon/subject_ref, не по точному display-name. Read-only.
  E2: alias-canon проба для «Леха»/«Диана»; 0 links без неё — measurement
  artifact, не product defect.
- **E1 исключён:** subject-scoped порог = weakening; пул E 24/32 — 2026;
  порог 1 впустит 2026; годовая квота запрещена. E1 defer to vector/recall
  contract; в RC6 не входит.
- Тест: `tests/test_vmq_mem_rc6_persona_card.py`.

### 5.4. RC7 (B2) — narrowed

- New-story bridge по существующим таблицам:
  `mca_story_episode_links` (213 строк) → `mca_episodes.message_keys_json`
  (212 непустых) → `{chat}:tg:{id}`/`{chat}:db:{id}` → message anchors.
  DDL/новых таблиц нет. Если у связанного episode keys пуст — honest
  `no_anchor`, не выдумывать ссылку.
- Legacy 5–16: `mca_story_legacy_links = 0`, message-refs отсутствуют;
  bridge невозможен без нового mapping. «14 lore / 12 active → ≥N spans»
  сужается до «new stories bridged; legacy reachable in episode pool, но без
  anchors». B row остаётся REVIEW.
- Если владелец требует legacy anchors — отдельное data-решение (mapping),
  не скрытый DDL в corrective.
- Тест: `tests/test_vmq_mem_rc7_episode_bridge.py`.

## 6. Sequencing и сериализация

| Инкремент | RC | Files | Owner | Предусловие |
|---|---|---|---|---|
| **RC1** | B1 | `services/mca_episodes.py` | VMQ-M1 | нет (старт) |
| **RC2+RC3** | D3+D2 | `services/mca_retrieval_context.py`, `services/direct_chat_service.py`, `services/database.py` (по необходимости) | один corrective writer (VMQ-M2/MEM) | RC1 review; no other VMQ-MEM/M2 writer |
| RC4 | A2+D4 | `text_morphology.py`, `mca_retrieval_context.py`, `summary_memory.py` | VMQ-MEM + bounded | RC2+RC3 review |
| RC5a | C1 | `summary_memory.py` | bounded | RC4 review (тот же файл) |
| RC6a | C2+E2 | `database.py`, `mca_retrieval_context.py` | VMQ-M2/MEM | RC5a review |
| RC7 | B2 | `direct_chat_service.py`, `mca_episodes.py` | VMQ-M2/M1 | RC6a review + bridge decision |

- **RC1:** не пересекается с M5C (`services/mca_experience_jobs.py`,
  `experience_diagnostics.py`) и M6 (закрыт); ACL/C3-файлы не трогать.
  M5C write-тест остаётся заблокирован (нет тестового чата с OFF).
- **RC2+RC3:** один писатель; не запускать одновременно с RC4/RC6 в
  `mca_retrieval_context.py`; не запускать VMQ-M2 и VMQ-MEM писателей
  параллельно.
- **RC4/RC5:** оба в `summary_memory.py` — только последовательно.
- **VMQ-M2 dependency:** `VMQ-MEM depends_on VMQ-M2`; O-04 не VERIFIED.
  RC2+RC3 создаёт новый candidate в VMQ-M2-файлах → нужен новый
  candidate-bound review/rebind VMQ-M2; release/deploy VMQ-MEM запрещён до
  закрытия зависимости. RC1 сам VMQ-M2-файлы не трогает, но slice-release
  наследует зависимость.
- **Worktree:** новый выделенный worktree от `b81ec52aa`
  (`workflow_housekeeping.py worktree-path` + `git worktree add` +
  `register-worktree`); не использовать master и не писать в чужой
  release-worktree.

## 7. Effective activation / config

- **RC1:** `MCA_EPISODES_COMPILER_FACADE_ENABLED` — заводское ON; ON-путь
  исправляется, OFF-путь (`list_lore_stories`) байт-совместим. Тест обеих
  веток. Нового флага нет.
- **RC2/RC3:** не флаговые; активируются структурным explicit-year +
  `historical`/`auto` входом. Реальный L1 не наблюдается (RFL-2); `auto` —
  управляемый вход, не сертификация L1.
- **RC5a:** существующий `MCA_FACT_ATTRIBUTION_ENABLED`; factory/stored
  настройки не менять.
- **RC6a:** новых настроек нет.
- Сохранённые пользовательские значения/override не сбрасываются; никаких
  «теневых» режимов и ожидания отдельного разрешения на готовую функцию.

## 8. Rollback и данные

- Изменения read-path; rollback = revert RC-коммита/возврат на 2.58.238.
- Нет DDL, миграций, mass UPDATE, удаления данных, WAL-манипуляций.
- RC5b (если когда-либо) требует отдельного rollback-плана; в этом контракте
  его нет.
- Deploy/rollback production — отдельный DevOps-шаг, не часть RC1/RC2+RC3.

## 9. RFL (обязательные ограничения доказательства)

- **RFL-1 (vector):** `compat_not_proven`, `vector_rows=0`, `knn_ms=None`;
  base-2026, B-literal, A1/E base — degraded. Не сертифицируются.
- **RFL-2 (L1/Writer):** `memory_scope`/`response_act`, Writer payload и
  Telegram-ход не наблюдались; `auto`/`historical` — управляемый вход.
- **RFL-3 (snapshot):** 2.58.225 старше deployed 2.58.238 и 2.58.230
  embeddings fix; финальный before/after — на свежем 2.58.236+ snapshot.
  RC1 pool-приёмка на текущем snapshot допустима с этой пометкой.
- **RFL-4 (service trace):** полный `_build_old_episodes`/`<Old_Episode>` не
  исполнялся; D3 подтверждён SQL-пробой message-FTS. RC2 обязан дать
  service-level пробу.
- **RFL-5 (relations):** `mca_associations=0`, `mca_entity_canonical=0`;
  C links 0 — exact-name probe; без alias-canon это не product defect.
- **RFL-6 (facade):** cap 200 измерен статически; RC1 обязан исполнить
  facade на fixture и snapshot, а не только SQL-симуляцию.
- **RFL-7 (legacy bridge):** `mca_story_legacy_links=0`; active legacy 5–16
  не имеют message-refs; RC7 legacy-anchors невозможны без нового mapping.
- **RFL-8 (rank latency):** широкий rank-план на 4.7 ГБ snapshot не
  завершился в диагностическом бюджете; RC2 обязан измерить узкий план и
  уложиться в latency cap, иначе candidate не принимается.
- **RFL-9 (memory provider):** OpenViking lookup недоступен (provider
  location error); решение основано на repo evidence, не на historical
  memory. Это не блокер.

## 10. Точная следующая задача Builder

```
Task:        VMQ-MEM-RC1 (B1)
Base:        b81ec52aa4834896c8e901269e69058612ae81bf (2.58.238)
Worktree:    новый выделенный worktree от base; HEAD проверить; clean
File:        services/mca_episodes.py :: list_stories_for_retrieval
Test:        tests/test_vmq_mem_rc1_episode_facade.py
Probe:       read-only snapshot b907…; list_stories_for_retrieval(db, -1002661910336, 200)
             before/after: legacy IDs, rejected 3/4 absent, total, active legacy 5–8
Do not:      другие product-файлы, DDL, deploy, SSH/LLM, map/status edits
Deliver:     candidate SHA + branch + test log + probe JSON + diff summary
Handoff:     независимый Reviewer; PM binds RC1; VERIFIED не заявлять
```

RC1 не начинает RC2+RC3 до собственного review. RC2+RC3 не начинает RC4.
Никакого параллельного письма в `mca_retrieval_context.py` и
`direct_chat_service.py` разными писателями.

## 11. Воспроизведение и гигиена evidence

```powershell
# focused tests (release worktree, base b81ec52aa)
& C:\Code\Python\adminbot\.venv\Scripts\python.exe -m pytest -q `
  tests/test_vmq_mem_rc1_episode_facade.py `
  tests/test_mca05_episodes_stories_round1027.py
```

Snapshot-проба открывает БД только `mode=ro&immutable=1` +
`PRAGMA query_only=ON`; пишет IDs/счётчики, не текст. Temp-скрипты удаляются
после прогона; в репозиторий попадает только этот artifact (и, отдельно,
candidate evidence Builder'а). Секретов в evidence нет.

## 12. Что этот контракт не делает

- Не меняет `requirements-map.json`, `plan.md`, `backlog.md`,
  `slice-graph.json`, `progress_scope.json`, `workflow_state.md`.
- Не добавляет VERIFIED и не закрывает VMQ-MEM-02/03/04.
- Не запускает product-code, deploy, SSH, Telegram, LLM и не пишет в БД.
- Не заменяет независимый Reviewer и PM-binding; это Architect-контракт для
  следующего Builder-инкремента.
