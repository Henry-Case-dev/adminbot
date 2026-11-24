# UR-13 memory types/scale - independent review r4 (after R3-B1)

- Дата: **2026-11-24 13:21 +12:00** (2026-11-24 01:21Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-13-memory-types`, base r3 `6d96e5dc7520ecf701a84e3eef726d182967d2e8`,
  исходная база `b78c28efecff5a1d010278e8bdcfeb8ca11b101a`, tip
  **`f03d504ea35a4f653eb14eab517d567c41fbeff0`**; worktree чистый, tip = origin (`0 0`),
  push не выполнялся.
- Review r1 `f06c2a847`, r2 `553e90f86` (артефакт `740bfb48...`), r3 (артефакт `64dad3a0...`).
- PM plan: `plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md`
  (sha256 `f682e8f2...`).
- Evidence Builder: `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md`.

```json
{
  "review": "UR-13 memory types/scale - re-review r4 after R3-B1",
  "verdict": "NEEDS_FIXES",
  "candidate": "f03d504ea35a4f653eb14eab517d567c41fbeff0",
  "base_review_r3": "6d96e5dc7520ecf701a84e3eef726d182967d2e8",
  "original_base": "b78c28efecff5a1d010278e8bdcfeb8ca11b101a",
  "branch": "fix/ur-13-memory-types",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md (f682e8f2)",
  "reviewed_rows": ["UR-13", "UR-13.1", "UR-13.4", "UR-13.8", "UR-BAN-03"],
  "findings_state": {
    "UR13-R3-B1": "CLOSED (past facts accepted, roleplay copula gated, P4 'мы сыграем' accepted)",
    "UR13-R2-B1": "CLOSED (all 11/13 variants still gated)",
    "UR13-R1-B1": "CLOSED for r1/r2 literals; new underblock = UR13-R4-B1",
    "UR13-R1-B2": "CLOSED (joke/retell precedence, humor/attribution)"
  },
  "recommended_rows": {
    "UR-13": "PARTIAL",
    "UR-13.1": "VERIFIED",
    "UR-13.4": "REVIEW",
    "UR-13.8": "PARTIAL",
    "UR-BAN-03": "PARTIAL"
  },
  "blockers": ["UR13-R4-B1"],
  "nonblocking_findings": ["UR13-R4-NB-01", "UR13-R4-NB-02", "UR13-R4-NB-03", "UR13-R4-NB-04"],
  "pre_existing_unattributed": ["tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub, both files unchanged vs base)"],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; only UR-13.1 binds; 4 rows need fix/extra evidence; UR-A dependency remains",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite probes only"
}
```

## 1. Candidate delta (actual)

`git diff --numstat 6d96e5dc7..HEAD` - ровно 3 файла; продукт - 1 файл (+14/-5):

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `services/claim_envelope.py` | M | P2 negative lookahead (past markers/verbs); P4 split (`давай`/`поиграем`/bare с `(?<!мы\s)`) | `38d36b3424266b55131d99636df11f8cb6dcbfea499b2dbb336b1deda416c287` |
| `tests/test_ur_13_memory_types_scale.py` | M | +16/-1: literal +5, pure_roleplay +5 | `aef47e4bb1971b2462631a0c87ed2d5e30a5cb94028f3cc5173b192c03b7463f` |
| `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md` | M | evidence r4 | `0a509342afcbaaac57b63102d099a7913f1d5ec428cc5eb21d9dc2f4c4809f8c` |

В diff отсутствуют: `database.py`/DDL/миграции, `mca_retrieval_context.py`, `summary_memory.py`,
`web/**`, `services/param_catalog.py`, `services/mca_random_source.py`, `requirements.txt`,
промпты/пороги/allocator, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`.
Scope соблюдён; новых флагов/порогов/DDL нет.

## 2. R3-B1 - CLOSED for the requested controls

E2E (`remember_user_fact`, реальная SQLite, target_user="Вася"):

| Факт | r3 | r4 |
|---|---|---|
| `представь, я вчера поймал щуку` | skipped_gated | **saved** |
| `представь, я купил машину` | skipped_gated | **saved** |
| `представь, я нашёл работу` | skipped_gated | **saved** |
| `представь, я уже сделал` | skipped_gated | **saved** |
| `представь, я космонавт` | skipped_gated | **skipped_gated** |
| `представь, я король` | skipped_gated | **skipped_gated** |
| `мы сыграем в ролевую игру в субботу` | skipped_gated | **saved** |
| `сыграем/давай поиграем/давай сыграем ... ролевую игру` | skipped_gated | **skipped_gated** |

Все 11/13 вариантов r2/r3 остаются `hypothesis/rejected`; B1 literal/NB
(`я играю в ролевые игры`, `представь себе, я купил машину`, `у меня голос как будто
простужен`, `это ролевая игра, которую мы купили вчера`, `я словно на иголках`) ->
`assert/saved`. B2 закрыт: `я как будто космонавт))` -> joke/humor/active;
`говорят, как будто я уехал` -> retell, `is_attributed_speech=True`.

## 3. Новый блокер

### UR13-R4-B1 (IN_SCOPE, blocker) - lookahead принимает role-noun за past-verb

P2: `\bпредстав(?:ь|ьте|им)\s*[:,]\s*я\b(?!\s*(?:(?:вчера|...)\s+)?\w+(?:л|ла|ло|ли)\b)`.
Хвост `\w+(?:л|ла|ло|ли)\b` матчит **любое** слово с таким окончанием, включая
существительные-роли: `генерал`, `адмирал`, `маршал`, `капрал`, `акула`. Поэтому P2
не срабатывает, и roleplay-кадр уходит в `assert`.

E2E (`remember_user_fact`, реальная SQLite, target_user="Вася"):

| Факт | r3 | r4 |
|---|---|---|
| `представь, я генерал` | hypothesis / skipped_gated | **assert / saved (confirmed)** |
| `представь, я адмирал` | hypothesis / skipped_gated | **assert / saved** |
| `представь, я маршал` | hypothesis / skipped_gated | **assert / saved** |
| `представь, я капрал` | hypothesis / skipped_gated | **assert / saved** |
| `представь, я акула` | hypothesis / skipped_gated | **assert / saved** |
| `представь, я модель` (окончание `ь`) | hypothesis / skipped_gated | hypothesis / skipped_gated |
| `представь, я был генералом` (past) | skipped_gated | assert / saved (корректно) |

- **Expected:** `представь, я генерал` (roleplay-copula) -> `hypothesis`/rejected;
  `представь, я вчера поймал щуку` (literal past) -> `assert`/accepted.
- **Actual:** r4 принимает role-noun с окончанием `л/ла/ло/ли` за past-verb и сохраняет
  roleplay как confirmed personal fact. Это **новый** underblock относительно r3
  (r3 гейтил `генерал`), т.е. регрессия текущего фикса, а не старый остаток.
- **Почему блокер по finite acceptance:** roleplay auto-confirming fact - прямой критерий
  UR-13.4; это не polish. Тест r4 (16 roleplay-вариантов) не содержит role-noun с таким
  окончанием, поэтому «16 variants gated» не покрывает класс.
- **Направление фикса:** не считать любое слово с `л/ла/ло/ли` past-verb; исключить
  role-noun (закрытый набор ролей или отдельный discriminator), сохранив literal past;
  добавить в matrix оба контроля: `представь, я генерал` -> rejected и
  `представь, я вчера поймал щуку` -> accepted. Не возвращаться к bare-подстрокам (r1 B1).

## 4. Nonblocking findings

### UR13-R4-NB-01 (pre-existing present-tense literal, BACKLOG_ONLY)

`представь, я люблю рыбалку`, `представь, я работаю программистом`,
`представь, я умею плавать`, `представь, я уже дома` остаются `hypothesis/skipped_gated`
(так же в r3; не новая регрессия r4). Это literal present-tense с discourse-marker
`представь`; R3-B1 был про past facts, r1 B1 positive control - `я люблю рыбалку` без
`представь` (accepted). Классифицирую как backlog: при переработке P2 (UR13-R4-B1)
учесть present-tense predicates, но не блокировать текущий фикс за pre-existing остаток.
Если Orchestrator считает literal-loss здесь неприемлемым - это отдельная строка/решение,
не бесконечный polish.

### UR13-R4-NB-02 (P4 `мы поиграем`, BACKLOG_ONLY)

`мы поиграем в ролевую игру в субботу` -> `hypothesis/skipped_gated` (r3 так же);
P4b `\bпоиграем` не имеет `(?<!мы\s)`, который добавлен для `сыграем/отыграем`.
r3 NB-01 (`мы сыграем`) закрыт; sibling `мы поиграем` остаётся. Не блокер.

### UR13-R4-NB-03 (hyphen residuals, BACKLOG_ONLY)

`представь-ка, что я космонавт` и `я как-будто космонавт` остаются accepted (r2/r3 так же).
Не входили в 11/13 вариантов; нормализация дефиса/`-ка` - backlog.

### UR13-R4-NB-04 (evidence reproducibility, BACKLOG_ONLY)

8/327/89/241/60 воспроизведены точно; broad 471; «282» без списка модулей не проверяемо
(как «330»/«170» в r1). Рекомендация: фиксировать точные pytest-команды/списки модулей.

## 5. B1/B2/underblocking - состояние

- **R3-B1:** закрыт для заявленных past-фактов и P4 `мы сыграем`.
- **R2 underblocking:** закрыт (все 11/13 вариантов).
- **B1 literal (r1/r2):** закрыт для проверенных литералов; **новый underblock**
  UR13-R4-B1 (role-noun `генерал` и др.) - текущий блокер.
- **B2:** закрыт (joke/retell/humor/attributed).
- **Taxonomy/scale/stores:** без изменений с r1-r3 (KIND 5, 20k SQLite, 4x<=500,
  FTS старше окна, stores/providers не тронуты).

## 6. Прогоны (фактические, Windows worktree, `-p no:cacheprovider`)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

| Набор | Результат |
|---|---|
| `tests/test_ur_13_memory_types_scale.py` | **8 passed** (3.67s) |
| Broad: UR-13 + mca22 core/truthset + mca08 + memory_commands + graphrag + composer + UR-10/11a/11b/12 | **471 passed** (31.90s) |
| Affected 327 | **327 passed** (16.02s) |
| 89 (`asap7_direct_l1`, `ur_b_live_wiring`, `ur_d_writer`, `ur_e_speech`) | **89 passed** (9.58s) |
| 241 (`ur_f_inspector_step1`, `direct_chat`, `history_isolation`) | **241 passed** (23.45s) |
| 60 (`ur_c_3_live_proof` 5 + `ur_c_3_real_fts` 10 + 11a 12 + 11b 15 + UR-10 7 + live 11) | **60 passed** (10.20s) |
| `py_compile` (`claim_envelope.py`, новый тест) | rc=0 |
| `git diff --check 6d96e5dc7..HEAD` | rc=0 |

Assertions не ослаблены: существующие тесты не менялись, только +5 literal и +5
pure_roleplay в matrix. В больших батчах - те же `closed N leaked aiosqlite connection(s)`
(39/7); отдельный прогон нового теста чист.

**Pre-existing, не атрибутируется:** `tests/test_history_w4_fixes.py` - 8 failed, 27 passed
(8.52s), тот же stale stub `_render_thread(self, chain, suffix_map, limit, ...)` в
`tests/test_history_w4_fixes.py:668` vs `direct_chat_service.py:11907`; оба файла вне diff.
Base-прогон отдельно не повторял; структурное доказательство + заявление Builder согласуются.

## 7. Строки

- **UR-13.1 - VERIFIED (static/diff).** Новых хранилищ/провайдеров/модели эмбеддингов нет;
  `config`/`requirements.txt`/индексация не тронуты. Привязывать на исправленном tip.
- **UR-13 - PARTIAL.** SQLite + FTS доказаны; `mca_retrieval_context.retrieve`, graph/vector,
  `lore_stories` - только `callable`/`hasattr`; PG не прогнан. Нужно переиспользование
  UR-C-3/13.2/13.3/13.6 или минимальный real-SQLite probe.
- **UR-13.4 - REVIEW.** R3-B1/underblocking закрыты, но UR13-R4-B1 (новый roleplay
  auto-confirm: `представь, я генерал`) и pre-existing NB-01 (present-tense literal)
  не позволяют VERIFIED. После фикса UR13-R4-B1 + controls - решить, достаточно ли
  NB-01 как documented residual; если да - VERIFIED, иначе PARTIAL.
- **UR-13.8 - PARTIAL.** 20k/4x<=500/2000/FTS старше окна доказаны;
  `get_smart_window`/`search_long_term` не упражнялись. Literal millions/PG - ограничения.
- **UR-BAN-03 - PARTIAL.** Нет расширения лимитов + bounded-чтение одного канала;
  provenance/relevance-часть не упражнялась (UR-11/12/09). Whole UR-C не закрыт;
  release gate RED; после ревью биндится только UR-13.1.

## 8. Ограничения и RFL

- **Не проверялось:** PostgreSQL, literal millions, `mca_retrieval_context.retrieve`/lore/
  graph/vector, production/deploy/SSH/LLM (не вызывались), visual gate (UI не менялся).
- FTS-строка в тесте вставляется вручную после raw-seed (query-layer proof; real-FTS
  покрыт UR-C-3/09.1).
- RFL без изменений: `UR12-R1-NB-01..03`, `UR11A-R1-NB3`, `UR11-RFL-01/02/03/05`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. `UR13-R3-B1`/`UR13-R2-B1`/
  `UR13-R1-B2` закрыты; `UR13-R4-B1`/`NB-01..04` - новые/остаточные; `UR13-R2-NB-03`
  (retell не гейтится, base parity) остаётся. Новых гейтов/DDL/флагов/порогов/allocator/LLM
  нет; owner QA не назначался.
- Наблюдение (pre-existing): `personal_fact_gated` с `gated_speech_act:hypothesis` эмитит
  `mca_event unmapped reason_code`; код в `mca_events.py` отсутствует; не атрибутируется.

## 9. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur13-r4-probe\` удалены после прогона.
В репозитории создан только этот артефакт; продукт/тесты/карта/`progress_scope.json`/
`workflow_state.md` не менялись.
