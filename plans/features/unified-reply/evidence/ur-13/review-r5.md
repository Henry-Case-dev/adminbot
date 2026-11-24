# UR-13 memory types/scale - independent review r5 (after role-noun fix)

- Дата: **2026-11-24 13:30 +12:00** (2026-11-24 01:30Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-13-memory-types`, base r4 `f03d504ea35a4f653eb14eab517d567c41fbeff0`,
  исходная база `b78c28efecff5a1d010278e8bdcfeb8ca11b101a`, tip
  **`1851389d565f024df5d37f4422722e46804b7854`**; worktree чистый, tip = origin (`0 0`),
  push не выполнялся.
- Review r1 `f06c2a847`, r2 `553e90f86` (`740bfb48...`), r3 (`64dad3a0...`),
  r4 (`653f780e...`).
- PM plan: `plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md`
  (sha256 `f682e8f2...`).
- Evidence Builder: `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md`.

```json
{
  "review": "UR-13 memory types/scale - re-review r5 after role-noun fix",
  "verdict": "APPROVED",
  "candidate": "1851389d565f024df5d37f4422722e46804b7854",
  "base_review_r4": "f03d504ea35a4f653eb14eab517d567c41fbeff0",
  "original_base": "b78c28efecff5a1d010278e8bdcfeb8ca11b101a",
  "branch": "fix/ur-13-memory-types",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md (f682e8f2)",
  "reviewed_rows": ["UR-13", "UR-13.1", "UR-13.4", "UR-13.8", "UR-BAN-03"],
  "findings_state": {
    "UR13-R4-B1": "CLOSED (5 role nouns gated; literal past accepted; E2E)",
    "UR13-R3-B1": "CLOSED (past facts accepted; roleplay copula gated; P4 'мы сыграем' accepted)",
    "UR13-R2-B1": "CLOSED (all 24 roleplay variants gated)",
    "UR13-R1-B1": "CLOSED for r1/r2 literals",
    "UR13-R1-B2": "CLOSED (joke/retell precedence, humor/attribution)",
    "UR13-R3-NB-02/NB-03": "CLOSED (-ка, hyphen 'как-будто', 'мы поиграем')"
  },
  "recommended_rows": {
    "UR-13": "PARTIAL",
    "UR-13.1": "VERIFIED",
    "UR-13.4": "VERIFIED",
    "UR-13.8": "PARTIAL",
    "UR-BAN-03": "PARTIAL"
  },
  "documented_residuals": [
    "UR13-R5-NB-01 present-tense hypothetical 'представь, я люблю рыбалку' remains gated (documented; backlog)",
    "UR13-R5-NB-02 role nouns outside the closed list (фельдмаршал/феодал/кардинал/горилла) remain accepted (deterministic closed-list limit; backlog)"
  ],
  "blockers": [],
  "nonblocking_findings": ["UR13-R5-NB-01", "UR13-R5-NB-02", "UR13-R5-NB-03", "UR13-R5-NB-04"],
  "pre_existing_unattributed": ["tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub, both files unchanged vs base)"],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; UR-13.1/13.4 bind; UR-13/13.8/BAN-03 PARTIAL; UR-A dependency remains",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite probes only"
}
```

## 1. Candidate delta (actual)

`git diff --numstat f03d504ea..HEAD` - ровно 3 файла; продукт - 1 файл (+10/-7):

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `services/claim_envelope.py` | M | role-noun exception в P2; `-ка`; hyphen `как-будто`; `(?<!мы\s)` для `поиграем` | `509462fe413a689084b9f25556cf883953995758cf1b43a71774cc89e9e7e6ad` |
| `tests/test_ur_13_memory_types_scale.py` | M | +19/-4: role-noun 5, `-ка` 2, hyphen 1, `мы поиграем` literal | `ce97ab469070102395bf4dcea75d2d635d688869c8d3b072423ad33ed4b47692` |
| `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md` | M | evidence r5 | `939f347b6f901d04dd724bdd2e1c177872c6afb8904ca7cf81d8ebb779426091` |

В diff отсутствуют: `database.py`/DDL/миграции, `mca_retrieval_context.py`, `summary_memory.py`,
`web/**`, `services/param_catalog.py`, `services/mca_random_source.py`, `requirements.txt`,
промпты/пороги/allocator, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`.
Scope соблюдён; новых флагов/порогов/DDL нет.

## 2. UR13-R4-B1 - CLOSED

P2 exception `(?!(?:генерал|адмирал|маршал|капрал|акула)\b)` перед past-verb lookahead.
E2E (`remember_user_fact`, реальная SQLite, target_user="Вася"):

| Факт | r4 | r5 |
|---|---|---|
| `представь, я генерал` | assert / saved | **hypothesis / skipped_gated** |
| `представь, я адмирал` | assert / saved | **hypothesis / skipped_gated** |
| `представь, я маршал` | assert / saved | **hypothesis / skipped_gated** |
| `представь, я капрал` | assert / saved | **hypothesis / skipped_gated** |
| `представь, я акула` | assert / saved | **hypothesis / skipped_gated** |
| `представь, я вчера поймал щуку` | saved | **saved** |
| `представь, я купил машину` | saved | **saved** |
| `представь, я нашёл работу` | saved | **saved** |
| `представь, я уже сделал` | saved | **saved** |
| `представь, я был генералом` | saved | **saved** |

Role-noun controls gated; literal past accepted (включая past с role-noun `был генералом`).
`представь-ка, что я космонавт` -> rejected; `я как-будто космонавт` -> rejected;
`мы сыграем`/`мы отыграем`/`мы поиграем в ролевую игру` -> accepted;
`поиграем/давай поиграем/давай сыграем` -> rejected. R4-B1 закрыт.

## 3. Prior findings - closed

- **R3-B1:** past-факты accepted; roleplay copula gated; P4 literal plan accepted.
- **R2 underblocking:** все 24 roleplay-варианта (включая `себе,`, `представь: я`,
  `поиграем`, `ролевая игра: я`, `в ролевой игре я`) -> `hypothesis/rejected`.
- **B1 literal (r1/r2):** `я играю в ролевые игры`, `представь себе, я купил машину`,
  `у меня голос как будто простужен`, `это ролевая игра, которую мы купили вчера`,
  `я словно на иголках` -> `assert/saved`.
- **B2:** `я как будто космонавт))` -> joke/humor/active;
  `говорят, как будто я уехал` -> retell, `is_attributed_speech=True`;
  `шучу, представь, что я король` -> joke/humor. B2 закрыт.
- **R3 NB-02/NB-03:** `-ка` и hyphen `как-будто` покрыты; `мы поиграем` больше не гейтится.

## 4. Documented residuals (backlog, not blockers)

### UR13-R5-NB-01 - present-tense hypothetical (`представь, я люблю рыбалку`)

`представь, я люблю рыбалку`, `представь, я работаю программистом`,
`представь, я умею плавать`, `представь, я уже дома` остаются `hypothesis/skipped_gated`
(так же в r3/r4). Это hypothetical-кадр с `представь`, а не plain literal: plain
`я люблю рыбалку` accepted. По finite acceptance - documented residual/backlog;
при переработке P2 (если будет) учесть present-tense predicates, но не блокировать.

### UR13-R5-NB-02 - role-noun closed list incomplete

P2 exception содержит ровно 5 ролей; role-noun с окончанием `л/ла/ло/ли` вне списка
остаются accepted: `представь, я фельдмаршал`, `феодал`, `кардинал`, `горилла`, `вассал`
(E2E `remember_user_fact` -> `saved`). Это **pre-existing** ограничение closed-list
эвристики (r4 также принимал их; r5 закрыл именованный класс из r4), не новый underblock
r5. По finite acceptance - backlog: полный список ролей детерминированно не закрывается,
бесконечно переоткрывать варианты не нужно. Если Orchestrator считает `фельдмаршал`
неприемлемым - отдельная строка/решение, не блокер текущего кандидата.

### UR13-R5-NB-03 - evidence reproducibility

8/327/89/241/60 воспроизведены точно; broad 471; «282» без списка модулей не проверяемо
(как «330»/«170» в r1). Рекомендация: фиксировать точные pytest-команды/списки модулей.

### UR13-R5-NB-04 - retell residual (pre-existing)

`говорят, как будто я уехал` -> retell (B2 намеренно), `gate_personal_text_write` ->
accepted (retell не в `GATED_SPEECH_ACTS`, base parity). Follow-up, не регрессия r5.

## 5. B1/B2/R3-B1/underblocking - state

- R4-B1: CLOSED.
- R3-B1: CLOSED.
- R2 underblocking: CLOSED.
- B1 literal: CLOSED для r1/r2 литералов; residual NB-01/NB-02 - backlog.
- B2: CLOSED.
- Taxonomy/scale/stores: без изменений с r1-r4 (KIND 5, 20k SQLite, 4x<=500,
  FTS старше окна, stores/providers не тронуты).

## 6. Прогоны (фактические, Windows worktree, `-p no:cacheprovider`)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

| Набор | Результат |
|---|---|
| `tests/test_ur_13_memory_types_scale.py` | **8 passed** (3.61s) |
| Broad: UR-13 + mca22 core/truthset + mca08 + memory_commands + graphrag + composer + UR-10/11a/11b/12 | **471 passed** (35.35s) |
| Affected 327 | **327 passed** (16.14s) |
| 89 (`asap7_direct_l1`, `ur_b_live_wiring`, `ur_d_writer`, `ur_e_speech`) | **89 passed** (9.83s) |
| 241 (`ur_f_inspector_step1`, `direct_chat`, `history_isolation`) | **241 passed** (24.49s) |
| 60 (`ur_c_3_live_proof` 5 + `ur_c_3_real_fts` 10 + 11a 12 + 11b 15 + UR-10 7 + live 11) | **60 passed** (10.17s) |
| `py_compile` (`claim_envelope.py`, новый тест) | rc=0 |
| `git diff --check f03d504ea..HEAD` | rc=0 |

Assertions не ослаблены: существующие тесты не менялись, только +5 role-noun/+2 `-ка`/
+1 hyphen/+1 literal. В больших батчах - те же `closed N leaked aiosqlite connection(s)`
(39/7); отдельный прогон нового теста чист.

**Pre-existing, не атрибутируется:** `tests/test_history_w4_fixes.py` - 8 failed, 27 passed
(7.88s), тот же stale stub `_render_thread(self, chain, suffix_map, limit, ...)` в
`tests/test_history_w4_fixes.py:668` vs `direct_chat_service.py:11907`; оба файла вне diff.
Base-прогон отдельно не повторял; структурное доказательство + заявление Builder согласуются.

## 7. Строки

- **UR-13.1 - VERIFIED (static/diff).** Новых хранилищ/провайдеров/модели эмбеддингов нет;
  `config`/`requirements.txt`/индексация не тронуты.
- **UR-13 - PARTIAL.** SQLite + FTS доказаны; `mca_retrieval_context.retrieve`, graph/vector,
  `lore_stories` - только `callable`/`hasattr`; PG не прогнан. Нужно переиспользование
  UR-C-3/13.2/13.3/13.6 или минимальный real-SQLite probe.
- **UR-13.4 - VERIFIED (representative acceptance).** Типы разведены; 24 roleplay-варианта
  gated; literal/B1 accepted; R4-B1 закрыт. Documented residuals NB-01 (present-tense
  hypothetical) и NB-02 (role-noun closed list) остаются backlog, не блокерами; если
  Orchestrator требует универсального roleplay-detection - это PARTIAL, но это
  infinite-polish и не соответствует finite acceptance.
- **UR-13.8 - PARTIAL.** 20k/4x<=500/2000/FTS старше окна доказаны;
  `get_smart_window`/`search_long_term` не упражнялись. Literal millions/PG - ограничения.
- **UR-BAN-03 - PARTIAL.** Нет расширения лимитов + bounded-чтение одного канала;
  provenance/relevance-часть не упражнялась (UR-11/12/09). Whole UR-C не закрыт;
  release gate RED; после ревью биндятся UR-13.1 и UR-13.4, остальные PARTIAL.

## 8. Ограничения и RFL

- **Не проверялось:** PostgreSQL, literal millions, `mca_retrieval_context.retrieve`/lore/
  graph/vector, production/deploy/SSH/LLM (не вызывались), visual gate (UI не менялся).
- FTS-строка в тесте вставляется вручную после raw-seed (query-layer proof; real-FTS
  покрыт UR-C-3/09.1).
- RFL без изменений: `UR12-R1-NB-01..03`, `UR11A-R1-NB3`, `UR11-RFL-01/02/03/05`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. `UR13-R4-B1`/`R3-B1`/`R2-B1`/
  `R1-B1`/`R1-B2`/`R3-NB-02/03` закрыты; `UR13-R5-NB-01..04` - documented residual/backlog.
  Новых гейтов/DDL/флагов/порогов/allocator/LLM нет; owner QA не назначался.
- Наблюдение (pre-existing): `personal_fact_gated` с `gated_speech_act:hypothesis` эмитит
  `mca_event unmapped reason_code`; код в `mca_events.py` отсутствует; не атрибутируется.

## 9. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur13-r5-probe\` удалены после прогона.
В репозитории создан только этот артефакт; продукт/тесты/карта/`progress_scope.json`/
`workflow_state.md` не менялись.
