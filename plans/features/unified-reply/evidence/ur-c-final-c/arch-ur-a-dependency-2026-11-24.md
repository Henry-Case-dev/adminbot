# UR-A dependency для релиза UR-C — решение Architect (2026-11-24)

Роль: **Architect** (независимо от PM/Builder/Reviewer). Локальное время 2026-11-24
17:12 +12:00 (2026-11-24 05:12Z). Режим: **read-only** решение по зависимости релиза;
продукт/тесты/карта/граф не изменялись, deploy/SSH/LLM/прод не вызывались. Новых
задач, очередей и гейтов нет. Owner QA не назначается.

Вход: PM binding `f999834b1` (`ur_c_final_c_bind_2026_11_24`), release plan
`7eaa74b9` (`evidence/ur-c-final-c/release-plan-2026-11-24.md`), UR-A binding
`ur_a_f3f4_fix_2026_11_23`, review `79bd2f0ef`, карта 262 = 209 V / 53 P,
UR-C 66/66 V, UR-A 15 V / 6 P. Проверены: `slice-graph.json`, фактические строки
карты, `tools/requirements_gate.py`, код `services/direct_l1.py` и
`tests/test_ur_turn_engine.py` на `a2624fe4f`.

```json
{
  "decision": "arch_ur_a_dependency_2026_11_24",
  "verdict": "ARCHITECT_ADJUSTMENT_REQUIRED",
  "question": "является ли каждая из 6 PENDING-строк UR-A настоящей предпосылкой релиза UR-C",
  "answer": "1 настоящая предпосылка (UR-01.7; закрывается узким row-level verdict), 5 — umbrella/future обязательства UR-D/UR-G, ошибочно владеемые UR-A",
  "release_requires_UR_D_E_G": false,
  "release_requires_UR_D": false,
  "release_requires_UR_G": false,
  "graph_depends_on_changed": false,
  "slice_acceptance_changed": false,
  "row_acceptance_changed": false,
  "rows_waived": 0,
  "rows_removed_from_mandatory": 0,
  "new_gate": false,
  "new_task_or_queue": false,
  "owner_gate": false,
  "mechanism": "row_ownership_correction (map slice field) + one narrow independent row verdict; existing gate/graph unchanged",
  "rehome": {
    "UR-RES-01":      {"from": "UR-A", "to": "UR-G", "class": "epic_end_to_end_acceptance", "status_after": "PENDING"},
    "UR-02.7":        {"from": "UR-A", "to": "UR-D", "class": "l2_contract", "status_after": "PENDING"},
    "UR-30.1":        {"from": "UR-A", "to": "UR-G", "class": "epic_umbrella", "status_after": "PENDING"},
    "UR-PKG-PARALLEL":{"from": "UR-A", "to": "UR-D", "class": "l2_single_copy_and_rollback", "status_after": "PENDING"},
    "UR-INTEG-MERGE": {"from": "UR-A", "to": "UR-G", "class": "process_integration_invariant", "status_after": "PENDING"}
  },
  "verify_now": {
    "UR-01.7": {"owner": "UR-A", "candidate": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2", "role": "Reviewer", "kind": "narrow_row_level_verdict", "product_change": false}
  },
  "counts_after": {
    "total": 262, "VERIFIED": 210, "PENDING": 52,
    "UR-A": {"total": 16, "VERIFIED": 16, "PENDING": 0},
    "UR-D": {"total": 21, "VERIFIED": 18, "PENDING": 3},
    "UR-G": {"total": 50, "VERIFIED": 33, "PENDING": 17}
  },
  "gate_expectation_after_fix": {
    "release_UR_C_dependency_errors": 0,
    "release_UR_C_remaining_errors": 62,
    "release_UR_C_remaining_kind": "UR-C rows without evidence bound to the actual release SHA (release assembly rebind)",
    "deploy_UR_C_dependency_errors": 0
  },
  "release_now": false,
  "release_blocked_by": [
    "UR-01.7 narrow independent row verdict (quick, no product change)",
    "release assembly + candidate-bound rebind of the 66 UR-C rows to the actual release SHA",
    "deploy and postdeploy evidence"
  ]
}
```

## 1. Проверенная фактическая база

| Проверка | Факт |
|---|---|
| Gate, plan | `stage=plan inventory=206 manual=140 scoped=0 errors=0` (HEAD `cdedfd2eb`) |
| Gate, release UR-C на map-candidate `edd7d4725` | `errors=72` = **66** `no evidence bound to reviewed candidate` + **6** `required dependency UR-A is not evidenced VERIFIED` |
| Шесть dependency-строк | `UR-RES-01`, `UR-01.7`, `UR-02.7`, `UR-30.1`, `UR-PKG-PARALLEL`, `UR-INTEG-MERGE` |
| Граф | `UR-C.depends_on=["UR-A"]`; `UR-G.depends_on=["UR-A","UR-B","UR-C","UR-C-CLOCK","UR-C-SCHED","UR-D","UR-E","UR-F"]`; циклов нет, scoped release гейтом разрешён |
| Строки UR-A | 21 = 15 V / 6 P; все `live_required=false`, `live_when=preprod` |
| Строки UR-C | 66 = 66 V / 0 P; все `live_required=false`, `live_when=preprod` |
| Код UR-01.7 на `a2624fe4f` | `TRUST_BOUNDARY_SECTION`/`TRUST_BOUNDARY_LINE` (`direct_l1.py:2290-2293`), секция добавляется после current/reply (`:2508-2510`), защищена в `_cap_context` (`:2784-2787`), оба call site — `direct_chat_service.py:9096` (direct) и `:19267` (initiative) |
| Тесты UR-01.7 на `a2624fe4f` | `tests/test_ur_turn_engine.py:449-517`: точный system prompt, marker отсутствует в system и присутствует в user, точный `[ГРАНИЦА ДОВЕРИЯ]`, `TurnRequest` без prompt/messages, initiative-ветка, tight-budget; файл теста **байт-идентичен** ревью `b9b9317c7` (`git diff` пуст), 19 passed по `79bd2f0ef` |
| Хэши на `a2624fe4f` | `direct_l1.py` `45a32168…`, `test_ur_turn_engine.py` `594b85ee…` |

## 2. Почему текущая зависимость неверна (не бухгалтерия, а невыполнимый порядок)

1. **`UR-RES-01` требует весь контур до отправки.** Его acceptance — «на фактической
   трассе direct и initiative видны одинаковые этапы L1 -> tools -> evidence -> L2 ->
   проверка -> речь -> отправка». Это буквально acceptance `UR-G` («machine trace L1
   plan -> sources -> tools -> evidence -> L2 completion -> style -> send»). При этом
   `UR-G.depends_on` включает `UR-C`: чтобы закрыть строку, нужен UR-G; чтобы начать
   UR-G, нужен UR-C. Для scoped-релиза UR-C это строковый дедлок, даже при ацикличном
   графе слайсов. `pending_reason` самой строки: «Закрывать вместе с UR-G».
2. **`UR-30.1` — эпический зонтик, физически невыполнимый сейчас.** Acceptance —
   «UR-23..29 внедрены в общий Context Builder и delivery path…». `UR-24/25/26/27/28`
   до сих пор PENDING в `UR-C-CLOCK` (10 P) и `UR-C-SCHED` (1 P), `UR-E` — 9 P.
   Строка не может быть VERIFIED до UR-D/E. Её родные соседи уже в UR-G: `UR-30`
   (`L00393`, UR-G, VERIFIED), `UR-30.2/.3/.4/.5/.6/.7` — все UR-G; `UR-30.1`
   (`M00395`) выпадает из кластера.
3. **`UR-02.7` — вторая половина про L2.** Первая половина (L1 выбирает, но не пишет)
   уже доказана UR-A (`UR-02.2/02.4/02.5` VERIFIED + тесты среза); вторая —
   «для простой реплики или реакции L2 не обязателен» — поведение L2, т.е. UR-D.
4. **`UR-PKG-PARALLEL` — вторая копия L2 и rollback.** `pending_reason` прямо говорит:
   вторая часть относится к UR-D; первая (один L1, интеграция через Reviewer) уже
   выполнена.
5. **`UR-INTEG-MERGE` — процессный инвариант интеграции в новый HEAD.** `pending_reason`
   прямо фиксирует: PENDING до приёмки UR-G. Сам факт проверяется на конкретном
   слиянии, а не «до» релиза.
6. **`UR-01.7` — единственная настоящая предпосылка.** F4 реализован в write scope UR-A
   (`b9b9317c7`), независимо одобрен (`79bd2f0ef`, blocking=[], но
   `rows_verified=false` по построению), код и тесты на `a2624fe4f` не изменились.
   Не хватает только row-level вердикта Reviewer.

Пять строк уже помечены самой картой/графом как «вне среза по смыслу»: `UR-A.status_note`
перечисляет `UR-RES-01`, `UR-02.7`, `UR-30.1`, `UR-PKG-PARALLEL`, `UR-INTEG-MERGE` как
эпический/процессный объём вне UR-A, а `pending_reason` каждой строки называет UR-D/UR-G.
Решение **фиксирует уже записанное владение**, а не изобретает новое.

## 3. Решение по строкам

| Строка | Сейчас | Решение | Истинный владелец | Действие |
|---|---|---|---|---|
| `UR-01.7` | UR-A, PARTIAL | **настоящая предпосылка UR-C** | UR-A | узкий row-level verdict Reviewer → VERIFIED; продукт не меняется |
| `UR-RES-01` | UR-A, PARTIAL | **future/umbrella UR-G**, не предпосылка UR-C | UR-G | rehome; остаётся PENDING и гейтит UR-G |
| `UR-02.7` | UR-A, PARTIAL | **future UR-D/contract** | UR-D | rehome; остаётся PENDING и гейтит UR-D |
| `UR-30.1` | UR-A, PENDING | **epic umbrella UR-G** | UR-G | rehome; остаётся PENDING и гейтит UR-G |
| `UR-PKG-PARALLEL` | UR-A, PENDING | **future UR-D** | UR-D | rehome; остаётся PENDING и гейтит UR-D |
| `UR-INTEG-MERGE` | UR-A, PENDING | **process invariant UR-G** | UR-G | rehome; остаётся PENDING; merge-proof обязателен на сборке UR-C как release-check (не row-acceptance UR-A) |

Правила rehome, обязательные для PM/Orchestrator:

- меняется **только** поле `slice` (+ трассировка `rehomed_from:"UR-A"`,
  `rehome_reason`, `rehome_authority:"arch_ur_a_dependency_2026_11_24"` и при
  необходимости текст `pending_reason` с именем нового слайса);
- **не меняются**: `disposition:"required"`, `acceptance`, `live_required`,
  `live_when`, `verification_tier`, `status` (остаётся PENDING), `source_line`,
  `source_text_sha256`;
- **запрещено**: `verification_tier:"owner_optional"`, `postrelease_wait`,
  `READY_FOR_LIVE`, удаление строки, `depends_on`-правка графа, новый гейт;
- счётчики после решения: **262 = 210 V / 52 P**; UR-A **16/16**, UR-D **21 = 18 V/3 P**,
  UR-G **50 = 33 V/17 P** (сумма не меняется).

## 4. Что это делает с гейтом (точная арифметика)

- Граф **не меняется**: `UR-C.depends_on=["UR-A"]` остаётся верным, потому что UR-C
  действительно потребляет `_execute_turn`/`TurnRequest`/capabilities UR-A. Менять
  `depends_on` на `[]` — запрещённый обход, а не решение.
- Gate считает зависимость на уровне слайса; per-row dependency-механизма нет, и
  добавлять его — новый гейт (запрещено). Единственный корректный рычаг — правдивое
  владение строк.
- Контрольный прогон на **временной копии карты** (не коммитилась, не evidence):
  после rehome 5 строк + `UR-01.7` VERIFIED, при `--candidate a2624fe4f`,
  `--deployed-commit a2624fe4f`, `--graph …/slice-graph.json`, `--repo <candidate worktree>`
  → `errors=62`, **0 dependency-ошибок**, все 62 — `no evidence bound to reviewed
  candidate` для строк UR-C. Это подтверждает: UR-A/D/E/G больше не блокируют
  dependency-check; остаётся штатная привязка UR-C к фактическому SHA.
- На фактическом release SHA (после bump) ожидается та же картина: 0 dependency,
  но 66 UR-C строк потребуют candidate-bound evidence, потому что bump меняет
  продуктовые файлы и `reuse_on_metadata` (только evidence-пути) к нему неприменим.
  Это работа release assembly, а не UR-A.

## 5. Узкое закрытие `UR-01.7` (быстрый путь)

**Кто:** независимый Reviewer (не Builder F3/F4; новая сессия или существующая
независимая Reviewer-сессия). **Где:** candidate worktree
`unified-reply-ur-c-2-context-…c196e737` (содержит `a2624fe4f`).

**Что проверить (факты уже подтверждены Architect, Reviewer обязан перепроверить):**

1. `services/direct_l1.py`: `TRUST_BOUNDARY_SECTION`/`TRUST_BOUNDARY_LINE`; вставка
   после current/reply до остальных секций; `TRUST_BOUNDARY_SECTION` в `protected`
   `_cap_context`; оба call site (`direct_chat_service.py:9096`, `:19267`).
2. `tests/test_ur_turn_engine.py:449-517`: system prompt **точно** равен
   `resolve_prompt("prompts.direct_l1_planner_system_prompt", …)`; marker из чата
   отсутствует в system и присутствует в user; точный `[ГРАНИЦА ДОВЕРИЯ]`; `TurnRequest`
   не имеет `prompt/messages/system_prompt/context_text/l1_messages`; initiative-ветка;
   tight-budget сохраняет строку.
3. `git diff b9b9317c7 a2624fe4f -- tests/test_ur_turn_engine.py` = пусто; изменения
   `direct_l1.py` — это UR-C-контекст, trust-секция и защита на месте.
4. `pytest tests/test_ur_turn_engine.py -q` на `a2624fe4f` — ожидается 19 passed.
5. **Обязательное суждение по `URA-F4-NB-01`:** внешний `except` в `build_l1_context`
   возвращает только `query`, trust-строка на исключительном fallback может
   отсутствовать. Вердикт VERIFIED допустим, только если Reviewer явно запишет:
   fallback отдаёт **user-package** с каноническим system prompt, текст чата не
   становится инструкцией, поэтому acceptance «данные, не инструкция» не нарушен.
   Если Reviewer считает иначе — нужен минимальный тест на fallback (без изменения
   продукта), и это единственная узкая доработка, задерживающая UR-C.

**Форма evidence для PM (exact, чтобы гейт не покраснел):**

```json
[
  {
    "candidate_commit": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2",
    "type": "review",
    "reviewer_role": "Reviewer",
    "verdict": "Approved",
    "verdict_source": "<фактический заголовок вердикта>",
    "ref": "UR-01.7 narrow row verdict: L1 trust boundary on a2624fe4f",
    "observation": "… acceptance UR-01.7 покрыт: TurnRequest data-only, system prompt canonical, chat/site text only in user package; fallback adjudicated …",
    "artifact_path": "plans/features/unified-reply/evidence/ur-a/fix-2026-11-23/row-verdict-ur-01-7-2026-11-24.md",
    "artifact_sha256": "<sha256 файла>",
    "covers_row_acceptance": true,
    "partial": false,
    "row_scope": ["UR-01.7"],
    "not_covering": ["UR-RES-01", "UR-02.7", "UR-30.1", "UR-PKG-PARALLEL", "UR-INTEG-MERGE"]
  },
  {
    "candidate_commit": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2",
    "type": "test",
    "ref": "tests/test_ur_turn_engine.py: F3/F4 tests (system canonical, raw marker, exact trust block, both triggers, tight budget)",
    "observation": "19 passed on a2624fe4f; F3/F4 test file byte-identical to reviewed b9b9317c7",
    "artifact_path": "tests/test_ur_turn_engine.py",
    "artifact_sha256": "594b85ee269575dc8326b7bece60f549fd196dae66e606c747bd51fd007a56be"
  }
]
```

`status:"VERIFIED"`, `partial` снять/`false`, `ur_a_fix_scope` удалить,
`transferred_findings` оставить только `F4 chat_prompts.py migration → PVR`.
`verdict` в evidence-entry обязан быть `"Approved"` (значение из `APPROVALS` гейта);
фактический заголовок вердикта — в `verdict_source`.

## 6. Влияние на релиз UR-C

- **UR-C не должен ждать UR-D/E/G.** После rehome + вердикта dependency-closure
  `UR-C → UR-A` состоит только из 16 настоящих UR-A-строк.
- **Релиз не может выкатиться «прямо сейчас»** по другой причине: нужна сборка
  release-ветки от `b81ec52aa`, merge `a2624fe4f`, bump 2.58.239, delta review на
  фактическом SHA, candidate-bound привязка 66 строк UR-C, deploy и postdeploy
  evidence. Это уже запланировано в `7eaa74b9`, не является работой UR-A.
- **Обязательный release-check, который нельзя потерять:** merge-proof для
  «интеграция в более новый HEAD» — ancestry `b81ec52aa → RC`, diff-scope только
  UR+QRNG UI, отсутствие откатов чужих изменений, byte-identity owner-файлов
  (`plans/current_task.md`, owner input snapshots). Артефакт обязателен на сборке;
  Reviewer подтверждает его в delta review; PM может привязать `UR-INTEG-MERGE`
  (UR-G) VERIFIED этим артефактом досрочно — это разрешено и не блокирует UR-C.
- `UR-C` строки остаются 66/66 VERIFIED; ни одна не переоткрывается.
- `UR-A` как отдельный scoped-release остаётся красным на 15 исторических
  привязках; это **не** заявляется зелёным и не является целью. Dependency-check
  использует статус+proof, а не candidate-binding, поэтому 15 проверенных строк
  остаются валидной зависимостью. Для честности на release SHA прогоняется
  `tests/test_ur_turn_engine.py` (регрессия UR-A), а не только UR-C-тесты.

## 7. Наблюдения (не блокируют UR-C, не новые задачи)

1. **`UR-30` VERIFIED vs `UR-30.1` PENDING.** `UR-30` привязан к `7edcb2b4` с
   утверждением «UR-23..29 сидят в общем Context Builder/delivery», хотя
   `UR-24/25/26/27/28` ещё PENDING. Это возможное завышение статуса в UR-G-линии;
   проверить при закрытии UR-G/UR-C-CLOCK. UR-C не переоткрывать.
2. **`UR-02.7` literal reading.** «L2 не обязателен для простой реплики» требует
   contract-решения UR-D (reaction-only или поддержанный simple-reply путь). Это
   решение UR-D, не owner-вопрос на этом этапе; тихого понижения требования нет.
3. **`URA-F4-NB-01`** — см. §5.5: суждение Reviewer обязательно и должно быть
   записано в вердикте, иначе VERIFIED будет необоснован.
4. **`UR-A` scoped release** останется красным на исторических привязках; не
   выдавать его за зелёный и не делать rebind 15 строк ради этого.

## 8. Точные следующие действия (по порядку)

1. **Reviewer (independent, read-only + запись вердикта):** узкий row-level verdict
   `UR-01.7` на `a2624fe4f` по §5; артефакт
   `plans/features/unified-reply/evidence/ur-a/fix-2026-11-23/row-verdict-ur-01-7-2026-11-24.md`;
   verdict `Approved` + явное суждение по fallback; без продукта/тестов.
2. **PM:** binding `UR-01.7` VERIFIED (evidence по §5), rehome 5 строк по §3,
   amendment `ur_a_dependency_scope_2026_11_24` с причиной/авторитетом/до-после
   счётчиками; обновить `UR-A.status_note` в `slice-graph.json` (5 строк переехали,
   `UR-01.7` закрыт); acceptance/disposition/live/tier не трогать.
3. **Orchestrator:** атомарно применить карту/граф/checkpoint; прогнать
   `check --stage plan` (ожидается 0) и dependency-probe
   `check --stage deploy --slice UR-C --candidate a2624fe4f --repo <candidate root>`
   (ожидается 0 dependency; останутся 62 candidate-bound — это нормально);
   `Next execution: runnable` для release assembly, не `none`.
4. **Builder/DevOps + Reviewer (release assembly):** ветка от `b81ec52aa`, merge
   `a2624fe4f`, bump 2.58.239; delta review **на фактическом release SHA**; merge-proof
   артефакт; candidate-bound привязка 66 строк UR-C (один delta-review артефакт может
   покрывать строки таблицей, но у каждой строки должен быть entry с release SHA);
   затем review/deploy/release gates, deploy exact SHA, postdeploy evidence.
5. **UR-D/UR-G (позже, отдельные релизы):** `UR-02.7`/`UR-PKG-PARALLEL` — в UR-D;
   `UR-RES-01`/`UR-30.1`/`UR-INTEG-MERGE` — в UR-G. Они остаются обязательными и
   гейтят только свои слайсы; UR-C их не ждёт.

## 9. Откат решения

Решение docs-only: откат — revert этого артефакта и map-amendment. Тогда 5 строк
возвращаются в UR-A, dependency-гейт UR-C снова красный, и релиз UR-C обязан ждать
UR-D (2 строки) и UR-G (3 строки, включая `UR-30.1`, который требует UR-D/E) —
фактически весь эпик. Продуктового отката нет: ни один файл продукта/тестов не
менялся.

## 10. Границы честности

- Архитектор не повышал статусы, не писал вердиктов Reviewer и не менял карту.
- Контрольный прогон гейта — на временной копии карты; он не является evidence и
  не коммитился.
- Продукт/тесты/конфиг/DDL/промпты/флаги не менялись; deploy/SSH/LLM/прод не
  вызывались; owner QA нет; нового гейта/задачи/очереди нет.
