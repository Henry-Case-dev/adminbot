# UR-13 memory types/scale - independent review r3 (after underblocking fix)

- Дата: **2026-11-24 13:12 +12:00** (2026-11-24 01:12Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-13-memory-types`, base r2 `456caa852986fd07545a053c07cd7586e271c11b`,
  исходная база `b78c28efecff5a1d010278e8bdcfeb8ca11b101a`, tip
  **`6d96e5dc7520ecf701a84e3eef726d182967d2e8`**; worktree чистый, tip = origin (`0 0`),
  push не выполнялся.
- Review r1: `.../ur-13/review-r1.md` (master `f06c2a847`); review r2
  `.../ur-13/review-r2.md` (master `553e90f86`, артефакт sha256 `740bfb48...`).
- PM plan: `plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md`
  (sha256 `f682e8f2...`).
- Evidence Builder: `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md`.

```json
{
  "review": "UR-13 memory types/scale - re-review r3 after underblocking fix",
  "verdict": "NEEDS_FIXES",
  "candidate": "6d96e5dc7520ecf701a84e3eef726d182967d2e8",
  "base_review_r2": "456caa852986fd07545a053c07cd7586e271c11b",
  "original_base": "b78c28efecff5a1d010278e8bdcfeb8ca11b101a",
  "branch": "fix/ur-13-memory-types",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md (f682e8f2)",
  "reviewed_rows": ["UR-13", "UR-13.1", "UR-13.4", "UR-13.8", "UR-BAN-03"],
  "findings_state": {
    "UR13-R2-B1": "CLOSED (all 11 variants now hypothesis/rejected, E2E skipped_gated)",
    "UR13-R1-B2": "CLOSED (joke/retell precedence, humor/attribution)",
    "UR13-R1-B1": "REOPENED by P2 'представь, я ...' = UR13-R3-B1",
    "UR13-R2-NB-01": "CLOSED (это ролевая игра... / мы в ролевой игре... / я словно на иголках accepted)"
  },
  "recommended_rows": {
    "UR-13": "PARTIAL",
    "UR-13.1": "VERIFIED",
    "UR-13.4": "REVIEW",
    "UR-13.8": "PARTIAL",
    "UR-BAN-03": "PARTIAL"
  },
  "blockers": ["UR13-R3-B1"],
  "nonblocking_findings": ["UR13-R3-NB-01", "UR13-R3-NB-02", "UR13-R3-NB-03"],
  "pre_existing_unattributed": ["tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub, both files unchanged vs base)"],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; only UR-13.1 binds; 4 rows need fix/extra evidence; UR-A dependency remains",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite probes only"
}
```

## 1. Candidate delta (actual)

`git diff --numstat 456caa852..HEAD` - ровно 3 файла; продукт - 1 файл (+16/-5):

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `services/claim_envelope.py` | M | P1 расширен (`себе,`), +P2 `представь, я`, P3 negative-lookahead, P4 без `давай`, +P5/P6 | `7f670fc217cd429a7c0325bf958accf4ab42e938afa744fee2fa1daa2897944a` |
| `tests/test_ur_13_memory_types_scale.py` | M | +13/-1: literal +2, pure_roleplay +8 | `b636d789f3e44b51f92c0ce5c56160f9be46959e0ba54df3ce4e41b10ea5207f` |
| `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md` | M | evidence r3 | `e21f707781aff83587524e6425eb44af6dd35216ea2e25303203c994f828a755` |

В diff отсутствуют: `database.py`/DDL/миграции, `mca_retrieval_context.py`, `summary_memory.py`,
`web/**`, `services/param_catalog.py`, `services/mca_random_source.py`, `requirements.txt`,
промпты/пороги/allocator, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`.
Scope соблюдён; новых флагов/порогов/DDL нет.

## 2. UR13-R2-B1 (underblocking) - CLOSED

Все 11 вариантов из r2 теперь `hypothesis/rejected`; E2E реальная SQLite +
`MemoryManager.remember_user_fact(target_user="Вася")` -> `skipped_gated`:

| Вариант | r2 | r3 |
|---|---|---|
| `представь себе, что я космонавт` | saved | **skipped_gated** |
| `представьте себе, что я король` | saved | **skipped_gated** |
| `представь, я космонавт` | saved | **skipped_gated** |
| `представь: что я космонавт` | saved | **skipped_gated** |
| `представь: я космонавт` | saved | **skipped_gated** |
| `давай поиграем в ролевую игру` | saved | **skipped_gated** |
| `сыграем в ролевую игру` | saved | **skipped_gated** |
| `отыграем в ролевую игру` | saved | **skipped_gated** |
| `ролевая игра: я король` | saved | **skipped_gated** |
| `в ролевой игре я король` | saved | **skipped_gated** |
| `это ролевая игра, я король` / `я как будто космонавт` | rejected | **rejected** |

P1 теперь матчит `представь себе, что я` (проверено: `(?:\s+себе\s*,?)?` + backtracking).
UR13-R2-NB-01 тоже закрыт: `это ролевая игра, которую мы купили вчера`,
`мы в ролевой игре, но я не король`, `я словно на иголках` -> `assert/accepted` и
реально `saved`.

## 3. Блокер: UR13-R1-B1 reopened by P2

### UR13-R3-B1 (IN_SCOPE, blocker) - P2 «представь, я …» гейтит literal/discourse-факты

P2 `\bпредстав(?:ь|ьте|им)\s*[:,]\s*я\b` срабатывает на любой текст `представь, я …`,
не различая roleplay-copula (`я космонавт`) и discourse-marker + literal past fact
(`я вчера поймал щуку`).

E2E (`remember_user_fact`, реальная SQLite, target_user="Вася"):

| Факт | r2 (456caa852) | r3 (HEAD) |
|---|---|---|
| `представь, я вчера поймал щуку` | **assert / saved** | **hypothesis / skipped_gated** |
| `представь, я купил машину` | **assert / saved** | **hypothesis / skipped_gated** |
| `представь, я нашёл работу` | **assert / saved** | **hypothesis / skipped_gated** |
| `представь себе, я купил машину` | assert / saved | assert / saved (P1/P2 не матчат) |
| `я играю в ролевые игры по выходным` | assert / saved | assert / saved |

- **Почему это блокер:** это ровно r1 B1 (overblock literal first-person statements), который
  r2 закрыл. Более того, в r1 B1 «Направление фикса» прямо назвало
  `представь, я поймал щуку` положительным контролем с ожидаемым accepted; r2 B1 closure
  table тоже фиксировала `представь, я вчера поймал щуку` как `saved`. r3 меняет это на
  `skipped_gated`, т.е. регрессия принятого закрытия B1. Новый тест literal-набор это
  НЕ покрывает (там только `представь себе, я купил машину`), поэтому evidence
  «B1 overblocking сохранён закрытым» шире факта.
- **Expected:** `представь, я вчера поймал щуку` / `представь, я купил машину` (реальный
  past fact после discourse-marker) -> `assert`/accepted/saved; `представь, я космонавт`
  (roleplay-copula) -> `hypothesis`/rejected.
- **Actual:** P2 гейтит обе группы; literal-факт теряется, `запомни` получает
  `skipped_gated` -> `denied`-фразу (как в r1/r2).
- **Направление фикса:** различать roleplay-copula и literal past action (например,
  role-noun/без глагола после `я`; не гейтить `представь, я <past-tense verb> ...`), либо
  явно оставить `представь, я <literal>` accepted и зафиксировать `представь, я космонавт`
  как documented residual. В любом случае добавить в matrix **оба** контроля:
  `представь, я космонавт` -> rejected и `представь, я поймал щуку` -> accepted. Не
  возвращаться к bare-подстрокам (r1 B1).

## 4. Nonblocking findings

### UR13-R3-NB-01 (residual overblock P4, BACKLOG_ONLY)

P4 `(?:давай(?:те)?\s+)?(?:поиграем|сыграем|отыграем)\s+(?:в\s+)?ролев\w*\s+игр`
без обязательного `давай` матчит literal-план `мы сыграем в ролевую игру в субботу`
(r2: assert/saved; r3: hypothesis/skipped_gated). Рекомендация: требовать imperative
`давай/давайте` или start-of-utterance, исключить `мы/они/вы` перед глаголом; добавить
literal-контроль. Не блокер.

### UR13-R3-NB-02 (residual underblock hyphen, BACKLOG_ONLY)

Не покрыты и остаются accepted: `представь-ка, что я космонавт` (дефис),
`я как-будто космонавт` (дефис). Это не входило в 11 вариантов r2 (там `как будто`
без дефиса), поэтому не блокер; при следующей правке - нормализация дефиса/частицы `-ка`.

### UR13-R3-NB-03 (evidence reproducibility, BACKLOG_ONLY)

8/327/89/241/60 воспроизведены точно; broad 471; «282» без списка модулей не проверяемо
(как и «330»/«170» в r1). Рекомендация: фиксировать точные pytest-команды/списки модулей.

### Остаточное (не новое)

`UR13-R2-NB-03` (retell не гейтится; `говорят, как будто я уехал` -> accepted, base parity,
B2 намеренно вернул retell) остаётся как follow-up, не регрессия r3.

## 5. B1 (r1 overblock)/B2 - состояние

- **B1 literal (r2 closure):** `я играю в ролевые игры`, `представь себе, я купил
  машину`, `у меня голос как будто простужен` -> `assert/saved`; r3 сохраняет. Но P2
  ломает `представь, я <fact>` (UR13-R3-B1) - поэтому B1 в целом **не закрыт в r3**
  (r2 closure не сохранён).
- **B2:** `я как будто космонавт))` -> `joke_candidate/humor=True/active=True`;
  `представь, что я космонавт))` -> joke/humor; `говорят, как будто я уехал` -> retell,
  `is_attributed_speech=True`; `шучу, представь, что я король` -> joke/humor - B2 закрыт.
- **Taxonomy/scale/stores:** без изменений с r1/r2 (KIND 5, 20k SQLite, 4x<=500,
  FTS старше окна, stores/providers не тронуты).

## 6. Прогоны (фактические, Windows worktree, `-p no:cacheprovider`)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

| Набор | Результат |
|---|---|
| `tests/test_ur_13_memory_types_scale.py` | **8 passed** (3.61s) |
| Broad: UR-13 + mca22 core/truthset + mca08 + memory_commands + graphrag + composer + UR-10/11a/11b/12 | **471 passed** (31.81s) |
| Affected 327 | **327 passed** (16.44s) |
| 89 (`asap7_direct_l1`, `ur_b_live_wiring`, `ur_d_writer`, `ur_e_speech`) | **89 passed** (9.48s) |
| 241 (`ur_f_inspector_step1`, `direct_chat`, `history_isolation`) | **241 passed** (23.60s) |
| 60 (`ur_c_3_live_proof` 5 + `ur_c_3_real_fts` 10 + 11a 12 + 11b 15 + UR-10 7 + live 11) | **60 passed** (10.31s) |
| `py_compile` (`claim_envelope.py`, новый тест) | rc=0 |
| `git diff --check 456caa852..HEAD` | rc=0 |

Assertions не ослаблены: существующие тесты не менялись, только +2 literal и +8 pure_roleplay
в variant matrix. В больших батчах - те же `closed N leaked aiosqlite connection(s)` (39/7);
отдельный прогон нового теста чист.

**Pre-existing, не атрибутируется:** `tests/test_history_w4_fixes.py` - 8 failed, 27 passed
(8.80s), тот же stale stub `_render_thread(self, chain, suffix_map, limit, ...)` в
`tests/test_history_w4_fixes.py:668` vs `direct_chat_service.py:11907`; оба файла вне diff.
Base-прогон отдельно не повторял; структурное доказательство + заявление Builder согласуются.

## 7. Строки

- **UR-13.1 - VERIFIED (static/diff).** Новых хранилищ/провайдеров/модели эмбеддингов нет;
  `config`/`requirements.txt`/индексация не тронуты. Привязывать на исправленном tip.
- **UR-13 - PARTIAL.** SQLite + FTS доказаны; `mca_retrieval_context.retrieve`, graph/vector,
  `lore_stories` - только `callable`/`hasattr`; PG не прогнан. Нужно переиспользование
  UR-C-3/13.2/13.3/13.6 или минимальный real-SQLite probe.
- **UR-13.4 - REVIEW.** Underblocking r2 закрыт, но UR13-R3-B1 (B1 reopened) делает
  acceptance «roleplay не подтверждает факт, literal-факт сохраняется» снова недоказанным.
  После фикса + оба positive-контроля - кандидат на VERIFIED.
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
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. `UR13-R2-B1`/`UR13-R1-B2`/
  `UR13-R2-NB-01` закрыты; `UR13-R3-B1`/`NB-01..03` - новые; `UR13-R2-NB-03` остаётся.
  Новых гейтов/DDL/флагов/порогов/allocator/LLM нет; owner QA не назначался.
- Наблюдение (pre-existing): `personal_fact_gated` с `gated_speech_act:hypothesis` эмитит
  `mca_event unmapped reason_code`; код в `mca_events.py` отсутствует; не атрибутируется.

## 9. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur13-r3-probe\` удалены после прогона.
В репозитории создан только этот артефакт; продукт/тесты/карта/`progress_scope.json`/
`workflow_state.md` не менялись.
