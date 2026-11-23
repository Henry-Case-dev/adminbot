# UR-11b r2 (UR-11.4 + umbrella UR-11) - независимое ревью r2 - 2026-11-24

- Роль: **Reviewer** (read-only по продукту, тестам, картам и `progress_scope.json`).
- Кандидат: `fix/ur-c-2-context-selection`, база r1 **`2ed9f71ce`**, HEAD
  **`5261f3db5b8684ac4a8ce1d7a04a6ed1dcca9b77`**, дерево чистое, ветка
  синхронизирована с origin.
- Контракт: Architect r2 `plans/features/unified-reply/evidence/ur-11b/arch-r2-2026-11-24.md`
  (`f726cf89f`), а также исходный `arch-ur-11-2026-11-24.md` (`628800dd0`) разделы 3.1-3.4.
- Diff `2ed9f71ce..5261f3db5`, 6 файлов: `services/direct_chat_service.py`,
  `services/direct_execution.py`, `tests/test_ur_11_writer_fallback.py`,
  `tests/test_ur_c_2_live_wiring.py`, `tests/test_ur_f_inspector_step1.py`,
  `plans/features/unified-reply/evidence/ur-11b/builder-2026-11-24.md`.
- Продукт/тесты/карты/`progress_scope.json`/`workflow_state.md` не изменялись;
  deploy/SSH/LLM/прод не вызывались.

## Вердикт

**`NEEDS_FIXES`.** F2 и F5 закрыты; F1 Direct закрыт, Initiative с fallback-моделью; F3 не
закрыт для final-fit capacity (F9), и **в конфигурации по умолчанию Initiative L2 остаётся без
live factory/final fit**: `_init_fb_factory` создаётся только при наличии
`_init_fb_budget`, а тот - только при `LLM_FALLBACK_MODEL` (default `""`).
`selection_texts`/primary budgets передаются, но `_l2_write_answer` получает
`fallback_selection_factory=None`, `_live_ok=False`, и final fit не
выполняется. Это нарушает §2.3/§3.3 Architect r2 ("final fit primary обязан
работать без fallback-модели") и делает `_init_fb_factory` снова мёртвой в
заводской конфигурации.

```json
{
  "artifact": "review-r2",
  "feature": "unified-reply",
  "slice": "UR-11b",
  "verdict": "NEEDS_FIXES",
  "reviewed_base": "2ed9f71ce",
  "reviewed_tip": "5261f3db5b8684ac4a8ce1d7a04a6ed1dcca9b77",
  "candidate_branch": "fix/ur-c-2-context-selection",
  "candidate_clean": true,
  "blockers": ["UR11B-F6", "UR11B-F9"],
  "nonblocking": ["UR11B-F7", "UR11B-F8", "UR11B-F4"],
  "rows_recommended": {
    "UR-11.4": "REVIEW_PARTIAL",
    "UR-11": "PARTIAL",
    "UR-11b": "NOT_ACCEPTED",
    "UR-C": "NOT_CLOSED"
  },
  "rfl": {
    "UR11B-RFL-01": "CLOSED_BY_ANCHORED_RECOMPOSE",
    "UR11B-RFL-02": "BACKLOG",
    "UR11B-RFL-03": "BACKLOG"
  },
  "ur10_dispatch": "NO",
  "deploy": "NO",
  "human_gate": false
}
```

## Факты (проверено по коду и прогонам)

### 1. F1 Direct - закрыт

- `_selection_payload_exact`/`_sel_block_texts` удалены; grep по
  `services/direct_chat_service.py` находит только комментарий.
- `_compose_user_content` live-success публикует
  `out_fallback["selection_texts"] = tuple(texts)` и
  `selection_payload_tokens` (`:13493-13501`); legacy/fail-open этого не делает.
- `_l2_write_answer` строит `_anchored_extras` через
  `_split_writer_extras` по provenance (`:10972-10982`), `_live_ok` требует
  `selection_texts`, exact split и factory (`:10998-11000`), legacy adapter -
  только `elif fallback_budget_tokens` (`:11161`).
- Probe на реальном `_build_user_content` с 4-строчным окном:
  `split_exact=True`, `extras` = dig перед `<Target_User>`, media/voice перед
  `<Current_Question>`, `[EVIDENCE]` в tail; `_l2_write_answer` вызвал factory
  1 раз, `build_l2_fallback_adapter` не строился (T1/T7).
- Direct без fallback-модели: `_fallback_factory` создаётся независимо;
  probe дал `fallback_budget=None`, factory callable, final_fit с primary
  `budget=1200`, `payload_tokens=283`, extras на месте. T6/T7.

### 2. F2 - закрыт

- `_writer_extras_tokens` (`:10986-10997`) включает time, plan,
  speech/lessons (composer OFF), все anchored extras, evidence, closing и
  `history_assembly_block`; один проход `count_tokens`.
- `_insert_writer_extras` вставляет extras по anchor, при отсутствии anchor -
  в конец + WARNING + `degraded`, никогда не отбрасывает (`:3311-3344`).
- `_fallback_factory` recompose/capacity строит body через
  `_insert_writer_extras` (`:13601-13608`, `:13452-13455` initiative);
  capacity при `base - extra_reserve < 1` и при исключении allocation
  (`:13700-13714`); prepared получает `payload_tokens` фактического user-тела.
- `build_l2_fallback_adapter` при любом неполном plain-вхождении ставит
  `plain_clipped` и `fallback_window_exceeded` + `[CAPACITY]`/callback
  (`services/direct_execution.py:3210-3258`), не `fallback_repacked`.
- Тесты T2 (allocation down, все extras), T8 (давление primary 1200/fallback
  400, порядок dig < target, media < voice < current, note после current),
  T10 (legacy plain clip -> `[CAPACITY]`) проходят.

### 3. Блокер `UR11B-F6`: Initiative final fit отсутствует в default config

Код:
- `config/settings.py:485`: `LLM_FALLBACK_MODEL: str = _env_str("LLM_FALLBACK_MODEL", "")` -
  заводское значение пустое.
- `generate_initiative_reply`: `_init_fb_budget = None`; значение ставится
  только внутри `if _init_fb_model:` (`:19344-19357`); `_init_fb_factory`
  создаётся только `if _init_fb_budget:` (`:19401-19402`).
- При пустом fallback `_init_fb_factory=None`, `fallback_budget_tokens=None`;
  `_l2_write_answer` получает `selection_texts` и `primary_budget_tokens`, но
  `_live_ok=False`; final fit не запускается, `build_l2_fallback_adapter` не
  строится (нет fallback budget), primary payload уходит без recompose.
- Это не покрыто T5: тест принудительно ставит `svc.llm._fallback_model="fb"`
  (`tests/test_ur_11_writer_fallback.py:292-295`) и поэтому видит factory.
  T6 проверяет no-fallback только Direct с fake factory.

Воспроизведение (read-only probe, реальный `generate_initiative_reply` с
`_svc(_ur_plan())`, `_AdapterLLM`, `_fallback_model=""`):

```text
factory= None
fallback_budget= None
selection_texts= tuple
primary_budget= 4000
selection_budget= 3923
```

Ожидаемо по §2.3/§3.3: factory/final fit primary не зависят от
`fallback_budget_tokens`/`primary_prepared`; при
`primary_payload + extras > primary_budget` должен быть один
`allocate_selection` с primary budget и prepared `final_fit`, иначе явный
capacity. Фактически на заводской конфигурации Initiative этого нет.

### 4. F3 - Direct закрыт, Initiative ограничен F6

- `_prepared(... fallback=True)` больше не удаляет `payload_tokens`, ставит
  `budget` модели, получающей тело (`:13389-13430`); `_body_and_prepared`
  пересчитывает `payload_tokens` по фактическому `blocks_fb` (`:13644-13656`).
- Final fit Direct: `_l2_write_answer` ставит primary `budget`, фактический
  `payload_tokens`, `selection_budget`, `policy_mode=final_fit`, не
  переименовывает capacity (`:11036-11060`). Probe:
  `budget=1200`, `payload_tokens=283`, `final_fit=True`, `payload == sent`.
- T6 проверяет primary budget/payload/final_fit; T5 - capacity Initiative с
  fallback-моделью. Но F6 оставляет Initiative без final fit в default.

### 4b. Блокер `UR11B-F9`: final-fit capacity prepared budget = fallback, не primary

- `_fallback_factory._model_budget()` (`:13522-13528`) возвращает
  `fallback_recompose_budget`, если fallback-модель есть, независимо от того,
  что final fit отправляет тело **primary**-модели.
- `_l2_write_answer` при `_fit_capacity=True` (`:11039-11042`) не переопределяет
  prepared budget, чтобы не переименовывать capacity; итог: `out_prepared["primary"]`
  имеет `policy_mode=fallback_capacity`, но `budget` = окно fallback-модели, а
  не primary.
- Probe Direct (primary 1200/fallback 400, final fit primary_budget=100,
  selection_budget=1): `mode=fallback_capacity`, `budget=400`, `payload=142`,
  `physical_overflow=True`. Probe Initiative (primary 100/fallback 2000):
  `budget=2000`, `payload=121`.
- По §3.3/§4.1 Architect r2 prepared final fit обязан иметь primary
  `effective_input_budget` (100), фактический `payload_tokens` и явный
  capacity; иначе инспектор считает 142/100 влезающими в 400/2000. T5 capacity
  этот budget не проверяет; T6 проверяет только non-capacity final fit.

### 5. F5 - тестовая дискриминация в основном закрыта

- T1/T2/T5/T6/T7/T8/T9 вызывают реальный `_l2_write_answer`; T1/T5 падают на
  r1 из-за отсутствия новых kwargs/инертной factory; T2/T6/T7 добавлены;
  ложный "no loss" тест заменён T2/T8.
- T1 проверяет factory 1x и legacy 0x; T7 - `allocate_budget=0`, factory не
  вызвана, legacy не построен; T8 - реальное давление; T9 - ambiguous split;
  T10 - legacy capacity.
- Остаток: T5 покрывает только fallback-модель, default нет (`UR11B-F8`);
  T6 использует fake factory, не реальную Direct factory (но direct
  no-fallback реально проверен probe).

### 6. Nonblocking `UR11B-F7`: inspector model_window 11000->11400

Проверено отдельным plugin-probe: при `model_window=11000` три thread/quote
теста падают, в частности `thread_block["source_ids"]` = 2 вместо 8. Это
следствие нового final fit: prepared описывает фактически отправленное тело
(2 выживших звена), а старая константа 8 относилась к primary allocation.
`11400` сохраняет исходный сценарий "allocator сжал ветку до 8", assertions
не ослаблены; final fit покрыт T6/T8. Считаю fixture headroom допустимым
test-scope решением, не маскировкой; отдельный тест на interaction
final fit + inspector можно добавить в backlog.

### 7. Nonblocking `UR11B-F8`: T5 не покрывает default no-fallback Initiative

T5 ставит `_fallback_model="fb"`; заводская конфигурация пустая. Это связано
с F6; после исправления нужен тест `UR11B-T5b`: Initiative без fallback-модели
через `_l2_write_answer`, factory/ final fit 1x, primary budget, extras.
T6 fake factory Direct не заменяет этот сценарий.

### 8. `UR11B-F4` / RFL-02, RFL-03 - nonblocking

`_fallback_adapter_factory` (`direct_chat_service.py:13920-13935`) в
legacy/tool пути по-прежнему возвращает `incoming` при исключении. Это не
writer-путь UR-11.4 (active L2 идёт через `_live_ok`/factory), Architect r2
явно оставил nonblocking (`UR11B-RFL-02`). `UR11B-RFL-03` (tool/single
использует Writer selection factory) pre-existing, не дефект UR-11b.

### 9. Pre-existing

На HEAD `5261f3db5` и на detached-базе `2ed9f71ce` одинаково падают 5:
- `tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof`;
- 4 теста `tests/test_initiative_speech_layers_chat_overrides.py`
  (`_StubService` без `_writer_evidence_capacity`).
Не атрибутируется кандидату.

## Команды и результаты

Окружение: Windows; worktree `...\unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`;
`C:\Code\Python\adminbot\.venv\Scripts\python.exe`; `-p no:cacheprovider`.

| Команда | Результат |
|---|---|
| `pytest tests/test_ur_11_writer_fallback.py tests/test_ur_c_2_live_wiring.py tests/test_ur_f_inspector_step1.py tests/test_asap8_v6_wc_direct_d04.py -q` | **119 passed** |
| `pytest tests/test_direct_chat.py tests/test_ur_turn_engine.py tests/test_ur_c_3_live_proof.py tests/test_ur_c_3_real_fts.py tests/test_ur_11_single_owner.py tests/test_ur_context_selection.py -q` | **256 passed** |
| pre-existing 5 на HEAD | **5 failed** |
| те же 5 на detached `2ed9f71ce` | **5 failed** |
| `py_compile` 5 изменённых `.py` | rc=0 |
| `git diff --check 2ed9f71ce..5261f3db5` | rc=0 |

`tests/test_ur_11_writer_fallback.py` содержит 14 собранных тестов (10
функций + 4 параметризации), включая T1/T2/T3/T4/T5/T6/T7/T8/T9/T10.

## Scope / безопасность

- Diff содержит только 5 продуктовых/тестовых файлов + evidence; нет
  DDL/БД/миграций/UI/`web/**`/промптов/`param_catalog`/`model_capacity`/
  `auto_budget`/composer policy/новых классов/событий/второго allocator.
- `progress_scope.json`, `workflow_state.md`, карты не менялись.
- Deploy/SSH/LLM/прод не вызывались; секретов/приватных данных нет.

## Рекомендованные статусы строк

| Строка | Рекомендация | Причина |
|---|---|---|
| `UR-11.4` | **REVIEW / PARTIAL**, не VERIFIED | F6: Initiative default no-fallback без final fit/factory; F9: final-fit capacity budget не primary |
| `UR-11` (umbrella) | **PARTIAL**, не VERIFIED | 11.4 не принят; 11.1/11.7/11.8 из UR-11a не пересматривались |
| `UR-11b` | **NOT ACCEPTED** | NEEDS_FIXES |
| `UR-10` | **НЕ dispatch** | proof только с corrected/accepted HEAD |
| `UR11B-RFL-01` | **CLOSED** | anchored fixed-block recompose реализован и проверен |
| `UR11B-RFL-02` | **BACKLOG** | legacy/tool `_fallback_adapter_factory` primary as-is |
| `UR11B-RFL-03` | **BACKLOG** | tool/single использует Writer selection factory, pre-existing |

## Итог для Orchestrator

Кандидат не принят. Нужен один bounded fix:
1) определять `_init_fb_factory` независимо от `_init_fb_budget`; при
   отсутствии fallback-модели base = primary selection budget, final fit
   primary работает; `fallback_budget_tokens` остаётся только для fallback;
2) в final-fit capacity ставить prepared `budget` = primary
   `effective_input_budget` (не fallback), сохраняя `policy_mode=fallback_capacity`
   и фактический `payload_tokens`; F9;
3) добавить T5b: Initiative без fallback-модели через реальный
   `_l2_write_answer` - factory/final fit 1x, primary budget, extras, и
   capacity при нехватке; плюс assert budget в capacity;
4) перепроверить F1/F3/F5 на этом default-сценарии; F2/F5 текущие тесты
   сохранить.

После исправления - re-review фактического diff и повторный прогон 119/256
наборов + probe default Initiative; только затем bind `UR-11.4`/`UR-11` и
dispatch `UR-10` с corrected HEAD. `UR-C` не закрывается.
