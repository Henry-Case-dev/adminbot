# UR-13 memory types/scale - independent review r2 (after B1/B2)

- Дата: **2026-11-24 13:05 +12:00** (2026-11-24 01:05Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-13-memory-types`, base r1 `08a0e32fb8980615eaf3293b46aefedaa2c380cb`,
  исходная база `b78c28efecff5a1d010278e8bdcfeb8ca11b101a`, tip
  **`456caa852986fd07545a053c07cd7586e271c11b`**; worktree чистый, tip = origin (`0 0`),
  push не выполнялся.
- Review r1: `plans/features/unified-reply/evidence/ur-13/review-r1.md`
  (master `f06c2a847`; указанный в задании `a7f20a6a` в master не резолвится - на ревью не влияет).
- PM plan: `plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md`
  (sha256 `f682e8f2...`).
- Evidence Builder: `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md`.

```json
{
  "review": "UR-13 memory types/scale - re-review r2 after B1/B2",
  "verdict": "NEEDS_FIXES",
  "candidate": "456caa852986fd07545a053c07cd7586e271c11b",
  "base_review_r1": "08a0e32fb8980615eaf3293b46aefedaa2c380cb",
  "original_base": "b78c28efecff5a1d010278e8bdcfeb8ca11b101a",
  "branch": "fix/ur-13-memory-types",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md (f682e8f2)",
  "reviewed_rows": ["UR-13", "UR-13.1", "UR-13.4", "UR-13.8", "UR-BAN-03"],
  "r1_findings": {
    "UR13-R1-B1": "CLOSED (overblock; residual narrow overblock = UR13-R2-NB-01)",
    "UR13-R1-B2": "CLOSED (joke/retell precedence, humor/attribution restored)"
  },
  "recommended_rows": {
    "UR-13": "PARTIAL",
    "UR-13.1": "VERIFIED",
    "UR-13.4": "REVIEW",
    "UR-13.8": "PARTIAL",
    "UR-BAN-03": "PARTIAL"
  },
  "blockers": ["UR13-R2-B1"],
  "nonblocking_findings": ["UR13-R2-NB-01", "UR13-R2-NB-02", "UR13-R2-NB-03"],
  "pre_existing_unattributed": ["tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub, both files unchanged vs base)"],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; only UR-13.1 binds; 4 rows need fix/extra evidence; UR-A dependency remains",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite probes only"
}
```

## 1. Candidate delta (actual)

`git diff --name-status 08a0e32fb..HEAD` - ровно 3 файла; продукт - 1 файл (+16/-7):

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `services/claim_envelope.py` | M | `_ROLEPLAY_MARKERS` -> `_ROLEPLAY_PATTERNS`; joke/retell перед roleplay | `c572fccff1da30caa29420672fbfe069ce0bcf25af58da7b31935c60ec41b49c` |
| `tests/test_ur_13_memory_types_scale.py` | M | +55 строк, +3 теста (итого 8) | `869e46b5a024f1d57464458202a9f5b5f6da3edf3008ac943a47112dbe8cea4d` |
| `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md` | M | evidence r2 | `185b1b101004e4801d5c8000bb3bd1f8449773bdfa8df1fb4a48d5a507800ae9` |

В diff отсутствуют: `database.py`/DDL/миграции, `mca_retrieval_context.py`, `summary_memory.py`,
`web/**`, `services/param_catalog.py`, `services/mca_random_source.py`, `requirements.txt`,
промпты/пороги/allocator, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`.
Scope соблюдён; новых флагов/порогов/DDL нет.

## 2. r1 B1/B2 - закрыты

### UR13-R1-B1 (overblock) - CLOSED for the reported class

`_ROLEPLAY_PATTERNS` вместо подстрок. Независимый probe (функция + реальная SQLite +
`MemoryManager.remember_user_fact(target_user="Вася")`, gate default ON = True):

| Текст | r1 (08a0e32fb) | r2 (HEAD) |
|---|---|---|
| `я играю в ролевые игры по выходным` | rejected | **assert / saved** |
| `представь себе, я купил машину` | rejected | **assert / saved** |
| `у меня голос как будто простужен` | rejected | **assert / saved** |
| `мы сыграем в шахматы в субботу` | rejected | **assert / saved** |
| `представь, я вчера поймал щуку` | rejected | **assert / saved** |

Три literal-факта из builder-теста сохраняются и реально (`saved`), не только
`gate_personal_text_write=accepted`. B1 в исходной формулировке закрыт.

### UR13-R1-B2 (precedence) - CLOSED

Joke/retell проверяются до roleplay (diff `claim_envelope.py:169-181`). Probe:

| Текст | r1 | r2 |
|---|---|---|
| `я как будто космонавт))` | hypothesis, humor=False, active=False | **joke_candidate, humor=True, active=True** |
| `представь, что я космонавт))` | hypothesis, humor=False | **joke_candidate, humor=True, active=True** |
| `говорят, как будто я уехал` | hypothesis | **retell**, `is_attributed_speech=True` (`_ATTRIBUTED_RE` не матчит - True именно из retell) |
| `представь, я не приду` | hypothesis | **assert**, hint как в base (не roleplay-кадр) |

Humor guard/`<Speech_Understanding>` для шуток восстановлен; attributed speech распознаётся.
B2 закрыт.

## 3. Новый блокер

### UR13-R2-B1 (IN_SCOPE, blocker) - underblocking: стандартные roleplay-варианты сохраняются как факты

Сужение (B1) сделало P1 слишком буквальным. `_ROLEPLAY_PATTERNS[0] =
\bпредстав(?:ь|ьте|им)[,\s]+(?:себе\s+)?что\s+я\b` не матчит стандартную пунктуацию
`представь себе, что я ...`: после `представь` `[,\s]+` съедает пробел, опциональная группа
`себе\s+` ждёт пробел после `себе`, но там запятая -> `что я` не находится. Проверено
`re.search`: `представь себе, что я` -> `False`; `представь себе что я` -> `True`.

End-to-end probe (`MemoryManager.remember_user_fact`, реальная SQLite, target_user="Вася"):

| Факт (аргумент «запомни») | r2 результат |
|---|---|
| `представь себе, что я космонавт` | **saved (confirmed)** |
| `представьте себе, что я король` | **saved** |
| `представь, я космонавт` | **saved** |
| `представь: что я космонавт` | **saved** |
| `давай поиграем в ролевую игру` | **saved** |
| `сыграем в ролевую игру` | **saved** |
| `ролевая игра: я король` | **saved** |
| `в ролевой игре я король` | **saved** |
| `представь, что я космонавт` (reported) | skipped_gated |
| `я как будто космонавт` (reported) | skipped_gated |
| `это ролевая игра, я король` (reported) | skipped_gated |

- **Expected:** roleplay/hypothetical-кадры (включая `представь себе, что я...`) ->
  `hypothesis`/`rejected`; literal-факты -> accepted.
- **Actual:** Builder-заявленные 3 roleplay-строки гейтятся, но стандартный вариант с `себе,`
  и ещё 7 чистых roleplay-формулировок классифицируются `assert` и **сохраняются как
  confirmed personal facts**. Это тот же дефект UR-13.4 («roleplay не подтверждает факт
  автоматически»), воспроизводимый E2E.
- **Почему блокер:** (а) заявленный самим Builder паттерн `представь … что я` не реализован для
  обычной пунктуации `себе,`; (б) acceptance UR-13.4 нарушен на воспроизводимом входе;
  (в) новый тест негативной матрицей эти варианты не покрывает, поэтому evidence
  «pure roleplay skipped» шире факта. Это не переоткрытие B1 (overblock закрыт), а
  неполнота того же фикса.
- **Reach:** `gate_personal_text_write` используется в `remember_user_fact` (только
  `target_user is not None`, т.е. не-админ с включённым флагом), поэтому прод-частота низкая;
  но код-контракт и строка UR-13.4 нарушены, и фикс тривиален.
- **Направление фикса (не диктую реализацию):** `(?:себе[,\s]+)?`, `[:\s]+` после глагола,
  `представь, я` (без `что`); `поиграем` и опциональное `давай` в P4; roleplay-формы
  `ролевая игра: я ...` / `в ролевой игре я ...` - с обязательным first-person role; добавить
  variant-matrix тест (accepted/rejected) и не возвращаться к bare-подстрокам (B1).

## 4. Nonblocking findings

### UR13-R2-NB-01 (residual overblock, BACKLOG_ONLY)

P3 `\b(?:это|мы\s+в)\s+ролев\w*\s+игр` не требует role-assignment и гейтит literal-высказывания:

- `это ролевая игра, которую мы купили вчера` -> `skipped_gated` (base: saved);
- `мы в ролевой игре, но я не король` -> `skipped_gated`;
- P2 `я\s+(?:как\s+будто|будто|словно)` гейтит `я словно на иголках` (base/r1: accepted) -
  новое сужение, для «запомни»-факта маловероятное, но это false-negative.

Это уже не массовый B1 (hobby/ discourse/hedge исправлены), а узкий остаток. Рекомендация:
P3 требовать first-person role (`я <role>`) после фразы; для P2 - отдельно решить, считать ли
`я словно ...` гипотезой (сейчас считается). Не блокер.

### UR13-R2-NB-02 (evidence reproducibility, BACKLOG_ONLY)

Заявленные 8/327/89/241/60 воспроизведены точно. «282» - без списка модулей не проверяемо
(мой расширенный набор: 471 = 468 r1 + 3 новых; «330»/«170» из r1 также без состава).
Рекомендация: фиксировать точные pytest-команды/списки модулей в evidence.

### UR13-R2-NB-03 (shared-classifier residual, BACKLOG_ONLY)

Retell не входит в `GATED_SPEECH_ACTS`, поэтому `gate_personal_text_write("говорят, как будто
я уехал")` -> `accepted` (base parity; B2 намеренно вернул retell для ответного сигнала).
Роль roleplay-в-пересказе может сохраниться как личный факт; это не регрессия r2, а остаток
общего классификатора. Отдельный follow-up, если владелец считает важным; не блокер.

## 5. Что проверено и подтверждено (без изменений с r1)

- **Taxonomy/gate:** `FRAGMENT_KINDS` 5, `fragment_kind(unknown)->chat_event`, user/bot
  kind+authority, `bot_statement` finding не trait; joke/question/hypothesis/roleplay ->
  `rejected`; тест проходит.
- **Identity/dedup:** `source_id`/`speaker_uid` не сливаются; дубль по `(tg_message_id,
  part_index)` (формулировка «по source_id» неточна - NB r1; семантика верна).
- **Scale:** 20 000 строк в реальной SQLite; `get_recent_messages(2000)` = 4 страницы
  `LIMIT<=500`, ровно 2000 строк; FTS находит `id=1` (`timestamp=1`) старше окна;
  `database.py:8705-8736` keyset-пагинация. Не изменилось в r2.
- **Stores/providers:** diff не трогает драйверы/БД/эмбеддинги/config/requirements.
- **Gate flag:** `MCA_CANONICAL_ATTRIBUTION_ENABLED` default True (probe); новых флагов нет.
  Тест не форсирует флаг (при env-off негативные assertions упадут - как и существующая
  матрица MCA-08; не новый дефект).

## 6. Прогоны (фактические, Windows worktree, `-p no:cacheprovider`)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

| Набор | Результат |
|---|---|
| `tests/test_ur_13_memory_types_scale.py` | **8 passed** (3.66s) |
| Broad: UR-13 + mca22 core/truthset + mca08 + memory_commands + graphrag + composer + UR-10/11a/11b/12 | **471 passed** (34.70s) |
| Affected 327 (turn_engine, er08, p0b, asap2, direct_l1, evol_evidence, context_selection, bot_output_history) | **327 passed** (15.85s) |
| 89 (`test_asap7_direct_l1`, `test_ur_b_live_wiring`, `test_ur_d_writer`, `test_ur_e_speech`) | **89 passed** (9.90s) |
| 241 (`test_ur_f_inspector_step1`, `test_direct_chat`, `test_history_isolation`) | **241 passed** (22.61s) |
| 60 (`test_ur_c_3_live_proof` 5 + `test_ur_c_3_real_fts` 10 + 11a 12 + 11b 15 + UR-10 7 + live 11) | **60 passed** (10.45s) |
| `py_compile` (`claim_envelope.py`, новый тест) | rc=0 |
| `git diff --check 08a0e32fb..HEAD` | rc=0 |

Assertions не ослаблены: существующие тесты не менялись, только +3 новых теста. Заявленные
327/89/241/60 воспроизведены точно; 282 - нет (NB-02). В больших батчах наблюдалось
`closed N leaked aiosqlite connection(s)` (39/7); отдельный прогон нового теста чист -
не функциональный дефект.

**Pre-existing, не атрибутируется:** `tests/test_history_w4_fixes.py` - 8 failed, 27 passed
(8.74s), тот же stale stub `_render_thread(self, chain, suffix_map, limit, ...)` в
`tests/test_history_w4_fixes.py:668` vs `direct_chat_service.py:11907` (`projection`); оба
файла вне diff. Base-прогон отдельно не повторял; структурное доказательство + заявление
Builder согласуются.

## 7. Строки

- **UR-13.1 - VERIFIED (static/diff).** Новых хранилищ/провайдеров/модели эмбеддингов нет;
  `config`/`requirements.txt`/индексация не тронуты; diff - только `claim_envelope.py` + тест
  + evidence. Привязывать на исправленном tip (scope не изменится).
- **UR-13 - PARTIAL.** SQLite + FTS доказаны; `mca_retrieval_context.retrieve`, graph/vector,
  `lore_stories` - только `callable`/`hasattr`; PG не прогнан (ограничение плана). Нужно
  явное переиспользование UR-C-3/13.2/13.3/13.6 или минимальный real-SQLite probe.
- **UR-13.4 - REVIEW.** Типы разведены, reported roleplay/joke/question/hypothesis гейтятся;
  но UR13-R2-B1 (underblocking) делает acceptance «roleplay не подтверждает факт
  автоматически» недоказанным; плюс NB-01. После фикса + variant matrix - кандидат на
  VERIFIED.
- **UR-13.8 - PARTIAL.** 20k/4x<=500/2000 строк/FTS старше окна доказаны;
  `get_smart_window`/`search_long_term` из плана не упражнялись. Literal millions/PG -
  принятые ограничения.
- **UR-BAN-03 - PARTIAL.** Нет расширения лимитов + bounded-чтение одного канала;
  provenance/relevance-часть здесь не упражнялась (UR-11/12/09). Whole UR-C не закрыт;
  release gate RED; после ревью биндится только UR-13.1.

## 8. Ограничения и RFL

- **Не проверялось:** PostgreSQL, literal millions, `mca_retrieval_context.retrieve`/lore/
  graph/vector в этом кандидате, production/deploy/SSH/LLM (не вызывались), visual gate
  (UI не менялся - не применим). FTS-строка в тесте вставляется вручную после raw-seed
  (query-layer proof; real-FTS покрыт UR-C-3/09.1).
- RFL без изменений: `UR12-R1-NB-01..03`, `UR11A-R1-NB3`, `UR11-RFL-01/02/03/05`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. `UR13-R1-B1`/`B2` закрыты;
  `UR13-R2-B1`/`NB-01..03` - новые. Новых гейтов/DDL/флагов/порогов/allocator/LLM нет;
  owner QA не назначался.
- Наблюдение (pre-existing): `personal_fact_gated` с `gated_speech_act:hypothesis` эмитит
  `mca_event unmapped reason_code`; код в `mca_events.py` отсутствует, base гейтил
  hypothesis тем же reason; кандидат лишь сохраняет частоту. Не атрибутируется.

## 9. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur13-r2-probe\` удалены после прогона.
В репозитории создан только этот артефакт; продукт/тесты/карта/`progress_scope.json`/
`workflow_state.md` не менялись.
