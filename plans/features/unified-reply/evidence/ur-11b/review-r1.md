# UR-11b (UR-11.4 + umbrella UR-11) - независимое ревью r1 - 2026-11-24

- Роль: **Reviewer** (read-only по продукту, тестам, картам и `progress_scope.json`).
- Кандидат: `fix/ur-c-2-context-selection`, база **`7b370e7b4`**, HEAD
  **`2ed9f71cec14d14813bedfba8f59515c4a520b87`** (`2ed9f71ce`), дерево чистое,
  ветка синхронизирована с `origin/fix/ur-c-2-context-selection`.
- Контракт: `plans/features/unified-reply/evidence/ur-c-3/arch-ur-11-2026-11-24.md`
  (`628800dd0`) разделы 3.1-3.4, строки `UR-11.4` + umbrella `UR-11`.
- Diff `7b370e7b4..2ed9f71ce`, 7 файлов:
  `services/direct_chat_service.py`, `services/direct_execution.py`,
  `services/llm_client.py`, `tests/test_ur_11_writer_fallback.py`,
  `tests/test_asap8_v6_wc_direct_d04.py`, `tests/test_ur_f_inspector_step1.py`,
  `plans/features/unified-reply/evidence/ur-11b/builder-2026-11-24.md`.
- Продукт/тесты/карты/`progress_scope.json`/`workflow_state.md` не изменялись;
  deploy/SSH/LLM/прод не вызывались.

## Вердикт

**`NEEDS_FIXES`.** Направление верное, `llm_client` и legacy-адаптер исправлены
дискриминирующими тестами, но целевой live-путь UR-11.4 фактически не включён:
на обычном ходе с историей fallback уходит в legacy-репак, а final fit не
выполняется. Вставленные media/voice/dig/ev-note не учитываются точно и при
давлении могут молча теряться. `UR11B-RFL-01` - не nonblocking RFL, а
незакрытый acceptance-разрыв раздела 3.2: требуется возврат к Architect или
переделка anchored fixed-block recompose, а не принятие legacy-пути.

```json
{
  "artifact": "review-r1",
  "feature": "unified-reply",
  "slice": "UR-11b",
  "verdict": "NEEDS_FIXES",
  "reviewed_base": "7b370e7b4",
  "reviewed_tip": "2ed9f71cec14d14813bedfba8f59515c4a520b87",
  "candidate_branch": "fix/ur-c-2-context-selection",
  "candidate_clean": true,
  "rows_recommended": {
    "UR-11.4": "REVIEW_PARTIAL",
    "UR-11": "PARTIAL",
    "UR-11b": "NOT_VERIFIED"
  },
  "blockers": ["UR11B-F1", "UR11B-F2"],
  "nonblocking": ["UR11B-F3", "UR11B-F4", "UR11B-F5"],
  "rfl": {"UR11B-RFL-01": "REJECT_AS_NONBLOCKING_RETURN_TO_ARCHITECT"},
  "ur10_dispatch": "NO",
  "deploy": "NO",
  "human_gate": false
}
```

## Факты (проверено по фактическому коду и прогонам)

### 1. `llm_client` - исправлено и дискриминирует

Обе ветки (`generate` `:2485-2516`, `generate_with_metadata` `:2824-2856`):
исключение адаптера или непригодная форма дают `fallback skipped | capacity_error=1`,
`_fallback_with_retries` не вызывается, пробрасывается исходная primary-ошибка.
Тестами подтверждено: `tests/test_ur_11_writer_fallback.py` - exception и
invalid shape для обоих методов, `fallback_calls == []`; без адаптера legacy-
fallback-попытка сохраняется. Это соответствует разделу 3.1.4 контракта.

### 2. `direct_execution.build_l2_fallback_adapter` - исправлено

Внутренний `except` больше не возвращает `incoming`: `raise` после WARNING
(`:3304-3308`), docstring обновлён. Для успешного репака поведение не менялось,
поэтому legacy-путь остаётся как был. `_recover_l2_overflow` (`:11131-11172`)
ловит это исключение и сохраняет исходную ошибку - маскировки нет.

### 3. Блокер `UR11B-F1`: live fallback recompose / final fit не включаются

`_selection_payload_exact` (`services/direct_chat_service.py:10902-10907`)
сравнивает тексты `user_blocks` с `primary_prepared.blocks`. В
`_compose_user_content` `_materialize` (`:13128-13166`) отдаёт в `user_blocks`
(`texts`, `:13347`) склеенный `<Global_Context>`, а в `prepared.blocks`
(`prepared_pairs`, `:13158`) - отдельные `global_head/global_middle/global_tail`.
Поэтому при любой непустой истории (нормальный ход) списки не равны, даже если
состав тот же. Для инициативы `primary_prepared` вообще не передаётся
(`:19595-19611`), значит `_sel_block_texts == []` и условие тоже ложно.

Следствия в `_l2_write_answer`:

- final fit (`:10917-10963`) не запускается;
- live-ветка `fallback_selection_factory` (`:11035-11042`) не выбирается;
- выбирается `elif fallback_budget_tokens`, то есть legacy
  `build_l2_fallback_adapter` (`:11043-11051`).

Воспроизведение (read-only probe на существующих тестовых двойниках, без БД/сети):

```text
window = 4 строки; _build_user_content(...):
  user_blocks=5  prepared_blocks=5  exact=False
  user[1]     = "<Global_Context>..."       (склейка)
  prepared[1] = "[01.01.1970 00:01 UTC ..." (head)
  fallback selection_recompose=True, adapter_factory=callable
_l2_write_answer(primary_prepared=out["primary"], user_blocks=texts,
                 fallback_selection_factory=recording_factory,
                 fallback_budget_tokens=6000, ...):
  factory_calls=0
  legacy_built=True   (перехвачен build_l2_fallback_adapter)
  adapter passed to llm is not None
```

Тот же факт виден в существующем сквозном тесте
`tests/test_ur_f_inspector_step1.py::test_l2_fallback_full_turn_describes_adapted_body`:
в логе `direct: L2 fallback repack | budget=300 ...`, а не
`direct: selection fallback recompose`.

Для инициативы отдельный probe: `primary_prepared=None`, `factory_calls=0`,
`legacy_built=True`; вся новая `_init_fb_factory` (`:19253-19375`) - мёртвый
код на текущем wiring.

Ожидаемо по разделам 3.1.1-3.1.3: владелец fallback-рекомпоза -
`_l2_write_answer`, один `allocate_selection` на той же `full_selection`,
final fit при фактическом превышении. Фактически на обычном ходе это не так.

### 4. Блокер `UR11B-F2`: media/voice/dig/ev-note не учитываются и теряются

`_extra_texts` (`:10908-10912`) включает только `time_line`, `plan_block`,
speech/lessons (при composer OFF), `_evidence_block`, `_closing`. Не включает
вставленные media/voice/dig/evidence-note блоки (`_insert_media_evidence`,
`_insert_voice_evidence`, `_insert_dig_result`, `_ev_note` `:7621`) и
`history_assembly_block` (system). При наличии любого такого блока
`_selection_payload_exact` уже ложен, final fit не запускается вовсе - точный
учёт для них отсутствует.

Более того, legacy-репак не сохраняет блоки: `build_l2_fallback_adapter`
(`:3210-3230`) при нехватке вставляет один частичный plain-блок и делает
`break`; остальные plain-блоки (в том числе media/voice/dig/ev-note) выпадают,
а `[CAPACITY]` ставится только для `fallback_window_exceeded`/evidence/clock,
не для этого drop. Воспроизведение на фактической функции:

```text
parts = [clock, plan, current, Voice_Evidence, Media_Evidence, Evidence_Note]
budget=800  -> voice=True  media=True  ev_note=False capacity=False
budget=400  -> voice=True  media=False ev_note=False capacity=False
```

То есть `ev_note`/`media` теряются без явной capacity-помики; утверждение
Builder "контент/порядок не теряется" неверно при давлении. Это нарушает
раздел 3.2 (все не-selection части учитываются; при невозможности сохранить
порядок - stop и возврат к Architect, RFL `UR11B-RFL-01`, не подмена primary
as-is). `UR11B-RFL-01` не принимается как nonblocking: это acceptance-разрыв
`UR-11.4`/`UR-11`, а не косметический backlog.

### 5. Nonblocking `UR11B-F3`: final-fit prepared искажает бюджет

`_prepared(... fallback=True)` (`:13270-13309`) кладёт в `budget` значение
`fb_budget` (selection sub-budget), удаляет `payload_tokens/window/...`.
Final fit (`:10942-10947`) меняет только `policy_mode/final_fit`; в
`out_prepared["primary"]` `budget` остаётся selection-бюджетом, а не
эффективным input-бюджетом модели. Если final fit когда-либо сработает,
инспектор не сможет проверить "total <= budget" по prepared. Не блокирует
текущий кандидат только потому, что final fit на обычном ходе недостижим
(см. F1); исправлять вместе с F1.

### 6. Nonblocking `UR11B-F4`: остаточный primary-as-is вне L2-writer

`services/direct_chat_service.py:13920-13935` (`_fallback_adapter_factory`
legacy/tool-пути) по-прежнему логирует `SENT AS-IS` и возвращает `incoming`.
Это не path финального L2 Writer (UR-11.4), а tool/single-адаптер; в write
scope раздела 3.3 не входил. Фиксирую как backlog/наблюдение, не как блокер
этого среза.

### 7. Nonblocking `UR11B-F5`: тестовая дискриминация неполная

- T1/T5 проверяют фабрику напрямую, а не через `_l2_write_answer`
  (`tests/test_ur_11_writer_fallback.py:118-144`, `:233-298`); поэтому они не
  поймали бы F1.
- T2 (allocation/materialize throws -> `fallback_capacity`) и T7
  (`allocate_budget=0`, счётчики allocator, legacy не на active path) в файле
  отсутствуют.
- `test_final_fit_recomposes_once...` использует синтетический
  `SimpleNamespace` с `payload_tokens=95`/`budget=100`; бюджетная проверка
  тавтологична (подготовленный объект сам возвращает 90), "total <= budget" и
  целостность P0 не проверяются.
- `test_final_fit_skips_inserted_user_blocks_without_loss` не создаёт
  давления, поэтому не доказывает "без потери" (см. F2).
- В `tests/test_ur_f_inspector_step1.py:2650` assertion ослаблен до
  `policy_mode in ("fallback_recompose", "fallback_capacity")`; для этого
  теста это допустимо семантически (capacity честен), но вместе с F1
  маскирует, что live-путь ушёл в legacy.
- `tests/test_ur_c_2_live_wiring.py` из раздела 3.3 не обновлялся.

### 8. Pre-existing (не атрибутируется кандидату)

На HEAD и на базе `7b370e7b4` (отдельный временный worktree, detached) одинаково
падают:
- `tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof`
  (`[CAPACITY]` в теле при "щедром" бюджете);
- 4 теста `tests/test_initiative_speech_layers_chat_overrides.py`
  (`_StubService` без `_writer_evidence_capacity`).
Итог на базе: `5 failed`; на HEAD: те же `5 failed`. Это не регрессия UR-11b.

## Команды и результаты (фактические)

Окружение: Windows; worktree
`...\unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`;
`C:\Code\Python\adminbot\.venv\Scripts\python.exe`; `-p no:cacheprovider`.

| Команда | Результат |
|---|---|
| `pytest tests/test_ur_11_writer_fallback.py -q` | **10 passed** |
| `pytest tests/test_ur_f_inspector_step1.py tests/test_asap8_v6_wc_direct_d04.py tests/test_ur_11_writer_fallback.py -q` | **104 passed** |
| `pytest tests/test_ur_c_2_live_wiring.py tests/test_ur_c_3_live_proof.py tests/test_ur_c_3_real_fts.py tests/test_ur_11_single_owner.py tests/test_ur_context_selection.py -q` | **86 passed** |
| `pytest tests/test_direct_chat.py tests/test_ur_turn_engine.py -q` | **180 passed** |
| `pytest tests/test_caps_context.py tests/test_ur_c_clock.py -q` | **1 failed, 43 passed** (pre-existing clock) |
| `pytest tests/test_ur_c_clock.py::... tests/test_initiative_speech_layers_chat_overrides.py -q` на HEAD | **5 failed** |
| то же на detached-базе `7b370e7b4` | **5 failed** (те же) |
| `py_compile` 6 изменённых `.py` | rc=0 |
| `git diff --check 7b370e7b4..2ed9f71ce` | rc=0 |

Точные группы "327/169/243" Builder не раскрыл по именам файлов; вместо них
независимо прогнаны перечисленные наборы (104 + 86 + 180), покрывающие
изменённые файлы и соседние области. Это ограничение evidence, не заявка на
полный ре-ран всех трёх групп.

## Scope / безопасность

- Diff содержит только 6 продуктовых/тестовых файлов + evidence; нет DDL/БД/
  миграций/UI/`web/**`/промптов/новых классов/событий/второго allocator.
- `progress_scope.json`, `workflow_state.md`, карты не менялись.
- Deploy/SSH/LLM/прод не вызывались.
- Секретов/приватных данных в артефакте нет.

## Рекомендованные статусы строк

| Строка | Рекомендация | Причина |
|---|---|---|
| `UR-11.4` | **REVIEW / PARTIAL**, не VERIFIED | F1: live-путь уходит в legacy; F2: media/voice не учитываются/теряются |
| `UR-11` (umbrella) | **PARTIAL**, не VERIFIED | 11.4 не принят; 11.1/11.7/11.8 из UR-11a здесь не пересматривались |
| `UR-11b` | **NOT VERIFIED** | NEEDS_FIXES |
| `UR-10` | **НЕ dispatch** | proof должен идти с corrected HEAD; текущий кандидат не принят |
| `UR11B-RFL-01` | **REJECT as nonblocking -> return to Architect** | раздел 3.2: anchored fixed-block recompose для media/voice обязателен; legacy drop недопустим |

## Итог для Orchestrator

Кандидат **не принят**. Нужен исправленный кандидат (или решение Architect по
anchored recompose) с:
1) реальным выбором live factory для L2 на обычном ходе (исправить сравнение
   `user_blocks` с prepared или передавать точный список/идентификаторы);
2) `primary_prepared`/selection для инициативы либо явное исключение её из
   целевого пути без мёртвой фабрики;
3) учётом media/voice/dig/ev-note/history-assembly и сохранением этих блоков
   (anchored fixed-block recompose) - F2/`UR11B-RFL-01`;
4) интеграционными тестами T1/T2/T5/T7 через `_l2_write_answer`, а не только
   фабрику.

После исправления - re-review фактического diff и повторный прогон изменённых
наборов; только затем `UR-10` proof с corrected HEAD.
Эпик UR-C не закрывается: UR-11b/UR-11.4 не приняты; UR-10 не dispatch до corrected HEAD.

