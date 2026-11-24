# UR-12 summary/watermark - independent review r1

- Дата: **2026-11-24 12:28 +12:00** (2026-11-24 00:28Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта не правились).
- Кандидат: branch `fix/ur-c-2-context-selection`, base `1fa1fbc22`,
  tip **`b78c28efecff5a1d010278e8bdcfeb8ca11b101a`**; worktree чистый,
  tip синхронизирован с origin (0/0), push не выполнялся.
- PM plan: `plans/features/unified-reply/evidence/ur-12/next-cluster-2026-11-24.md`
  (`3c44c2f58`); Architect `628800dd0` §5.3.
- Evidence Builder: `plans/features/unified-reply/evidence/ur-12/builder-2026-11-24.md`.

```json
{
  "review": "UR-12 summary/watermark metadata + proof",
  "verdict": "APPROVED",
  "candidate": "b78c28efecff5a1d010278e8bdcfeb8ca11b101a",
  "base": "1fa1fbc228f28db615964a213f0d8b7f271e2c9f",
  "branch": "fix/ur-c-2-context-selection",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-12/next-cluster-2026-11-24.md (3c44c2f58)",
  "reviewed_rows": ["UR-12.1", "UR-12.2", "UR-12.3", "UR-12.5"],
  "recommended_rows": {
    "UR-12.1": "PARTIAL",
    "UR-12.2": "VERIFIED",
    "UR-12.3": "VERIFIED",
    "UR-12.5": "VERIFIED"
  },
  "partial_reasons": {
    "UR-12.1": "Backend metadata/trigger/singleflight verified; literal acceptance CHAT_CONTEXT_FILL_RATIO removed from user setting not met: key hidden=False, per_chat=True, visible/editable; actual hiding owned by UR-21.08/UR-F."
  },
  "blockers": [],
  "blocking_findings": [],
  "nonblocking_findings": ["UR12-R1-NB-01", "UR12-R1-NB-02", "UR12-R1-NB-03"],
  "pre_existing_unattributed": [],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; after binding 3 rows UR-C ~41 V/25 P, UR-12.1 PARTIAL, UR-A dependency remains",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite probe only"
}
```


## 1. Что проверено (actual candidate)

`git diff --name-status 1fa1fbc22..b78c28efe` - ровно 3 файла:

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `services/param_catalog.py` | M | +32/-8, только `_PARAM_SPECS` тексты + `EFFECTIVE_STATUS_META` | `2ff8c94c0395dafefd8b6b4b3d395b79c073855f35cf7555ed8e8c6a1869df9c` |
| `tests/test_ur_12_summary_watermark.py` | A | 367 строк, 8 тестов | `005253425c8d66eecb6aac3ff3d5d6a04b322b36a602e05ba10f6d2f6fc19b96` |
| `plans/features/unified-reply/evidence/ur-12/builder-2026-11-24.md` | A | evidence | `b08875d6abb6da15353cc04e9e19aad347ef993ef91fbb65b8eadec5adcc8d2d` |

`services/summary_memory.py` **не менялся**; `config/settings.py` **не менялся**;
`web/**`, `database.py`/DDL, миграции, промпты, второй allocator,
`mca_random_source.py`, `requirements.txt`, `progress_scope.json`,
`workflow_state.md` в diff отсутствуют. Значения settings не менялись:
100/30/250/0.8 (проверено тестом и чтением `config/settings.py`).

## 2. Metadata honesty (код vs заявленные статусы)

| Ключ | `effective_meta` | Фактический код | Вывод |
|---|---|---|---|
| `limits.chat_context_fill_ratio` | `no_op`, consumer `""` | Нет ни одного runtime-чтения `settings.CHAT_CONTEXT_FILL_RATIO`/`hot.get("limits.chat_context_fill_ratio")`; только объявление в settings, комментарии, тесты и docs | Статус честный |
| `limits.chat_running_summary_tail` | `legacy`, consumer `services.summary_memory (сборка конспекта)` | Читается ровно в `_build_running_summary_impl` (`summary_memory.py:4085`), только для tail-блока prompt; `get_window_messages` использует `limits.summary_max_window_messages`, не tail | Consumer/текст честные; "внутренний fallback" подтверждён |
| `limits.chat_level2_min_raw_count` | `legacy`, consumer `services.summary_memory (legacy-гард)` | `settings.CHAT_LEVEL2_MIN_RAW_COUNT` нигде не читается; активное решение - `level2_advance_decision` (`:738`, live `:4177`); legacy-гард использует `existing["msg_count_highwater"]`, а не значение ключа | Статус/причина верны; строка consumer неточна (NB-02) |
| `limits.chat_global_context_limit` | `active`, consumer `direct_chat_service (первичное чтение Global_Context)` | `direct_chat_service.py:12272-12278`, `:18596-18601`: последние N только в no-summary ветке; с summary tail идёт по watermark; retrieval - отдельный `search_long_term` | Статус/смысл "soft bound" честные |

Ключи каталога разрешаются в правильные pg-id: проверено
`catalog.get(...).pg_key` для всех четырёх - `limits.chat_context_fill_ratio`,
`limits.chat_running_summary_tail`, `limits.chat_level2_min_raw_count`,
`limits.chat_global_context_limit`; `effective_meta(pg_key)` возвращает
заявленные статусы. Это важно: тест не проверял бы связку при опечатке в pg-id.


## 3. Falsifiability: новые тесты и независимая проверка

Новый файл - 8 тестов; все проходят. Что реально доказывают:

- `running_summary_decision`: `watermark_current` / `fits_working_window` /
  `displaced_by_new_messages`; live `get_window_messages` при watermark=30
  не вызывает планировщик, при watermark=0 - вызывает; fill ratio 0.01/0.99
  не меняет результат.
- singleflight: `_schedule_running_summary` передаёт
  `coalesce_key="running_summary:<chat>"`, второй вызов коалесцируется
  (fake supervisor; проверка wiring, не реального TaskSupervisor).
- tail 1 -> 4 меняет только tail-блок prompt сборки; `get_window_messages`
  возвращает то же окно.
- level2: тот же `window_end_ts` -> `range_already_covered`, без LLM/upsert;
  старый покрытый диапазон -> `uncovered_range_advanced`, upsert новой версии.
- Global_Context: 150 строк -> tail ровно 100 (ts 51..150), лимит != 1000;
  отдельный `search_long_term` вызывается.
- `effective_meta`: no_op/legacy/active + причины; значения settings
  100/30/250/0.8 сохранены.

**Независимый runtime-probe (вне repo-тестов, temp-файл, удалён):**

1. Все четыре env-ключа -> правильные `pg_key` и статусы.
2. **Реальный SQLite FTS**: 150 сообщений в temp `DatabaseService`; маркер
   на `timestamp=1001`, soft-bound граница `1051` (`150-100+1`).
   `search_long_term(chat, ["OLD_MARKER_UR12"], 5)` вернул маркер
   (`oldest ts=1001 < 1051`) - retrieval действительно достаёт историю
   старше soft bound, не только fake-заглушкой.
3. Live `get_window_messages` при `hot`/settings fill ratio 0.0/0.01/0.99/1.0
   и tail 0/30: результат окна неизменен, триггер только по watermark.
4. `level2_advance_decision` для устаревшего меньшего диапазона
   (`prev_end=100`, `covered_end=120`) -> `build=False`,
   `range_already_covered` (дополнительно к тесту, который проверяет
   равный и новый диапазон).
5. `inspect.getsource(search_long_term)` не содержит
   `CHAT_GLOBAL_CONTEXT_LIMIT`/`chat_global_context_limit`.

## 4. Регрессии (фактические прогоны)

Окружение: Windows, worktree, `C:\Code\Python\adminbot\.venv\Scripts\python.exe`,
`-p no:cacheprovider`.

| Набор | Результат |
|---|---|
| `tests/test_ur_12_summary_watermark.py` | **8 passed** (3.51s) |
| `test_param_catalog` + `test_ur_ui_effective_config` + `test_settings_helpers` + `test_summary_param_catalog_annotation_asap41` | **119 passed** (8.62s) |
| Affected 327: `test_ur_turn_engine`, `test_er08_limits_context`, `test_p0b_current_question_priority`, `test_asap2_boundary_marker`, `test_direct_l1_l1d_contract`, `test_evol_evidence_window`, `test_ur_context_selection`, `test_ur_bot_output_history` | **327 passed** (16.03s) |
| 89: `test_asap7_direct_l1`, `test_ur_b_live_wiring`, `test_ur_d_writer`, `test_ur_e_speech` | **89 passed** (9.38s) |
| Inspector: `test_ur_f_inspector_step1.py` | **59 passed** (8.50s) |
| `test_direct_chat.py` | **161 passed** (16.99s) |
| `test_history_isolation.py` | **21 passed** (4.62s) |
| UR-C-3 15 + UR-11a 12 + UR-11b 15 | **42 passed** (9.35s) |
| UR-10 7 + live wiring 11 | **18 passed** (6.81s) |
| `py_compile` (`param_catalog.py`, новый тест) | rc=0 |
| `git diff --check 1fa1fbc22..b78c28efe` | rc=0 |

Существующие тесты не менялись; ослабления assertions в diff нет.


## 5. Строки

- **UR-12.1 - PARTIAL.** Backend-часть подтверждена: `no_op`, живой trigger
  по watermark/вытеснению, singleflight-ключ. Но acceptance
  `requirements-map.json` (строка UR-12.1, `M-00192`) прямо требует
  "CHAT_CONTEXT_FILL_RATIO удалён из пользовательской настройки". Факт:
  `catalog.get("CHAT_CONTEXT_FILL_RATIO").hidden == False`,
  `per_chat == True`, `progressive_level` -> advanced, группа `limits_chat`;
  UI (`web/app.js:30801-30813`) не фильтрует no_op/legacy из
  basic/advanced, поэтому поле остаётся видимым и редактируемым; в
  `_UR_F_WITHOUT_RUNTIME_READER` (`param_catalog.py:4339-4356`) ключа нет.
  Это не дефект кода кандидата: удаление поля по плану владеет
  **UR-21.08/UR-F**, и `web/**` в этом срезе запрещён. Строку нельзя
  честно пометить VERIFIED до UR-21.08 (или отдельного owner-решения,
  меняющего acceptance).
- **UR-12.2 - VERIFIED.** `CHAT_RUNNING_SUMMARY_TAIL` читается только в
  сборке конспекта (`:4085`), tail-блок prompt; `get_window_messages`
  использует `SUMMARY_MAX_WINDOW_MESSAGES`, не tail. Тест 1 -> 4 и
  независимый probe с tail 0/30 не меняют окно; барьером L1/L2 не является.
- **UR-12.3 - VERIFIED.** `level2_advance_decision` - live (`:4177`);
  равный/устаревший диапазон не пересобирает, новый watermark - обновляет;
  существующий текст не перезаписывается на том же диапазоне; DDL/миграций
  нет, значение settings 250 сохранено.
- **UR-12.5 - VERIFIED.** Soft bound 100 (ts 51..150) и отдельный retrieval
  старше границы (`ts=1001 < 1051`) доказаны на реальном SQLite FTS;
  значение не 1000; `search_long_term` не связан с лимитом. Пагинация
  отдельно не менялась; grep по `CHAT_GLOBAL_CONTEXT_LIMIT` показывает
  только `direct_chat_service`, history-пагинация от него не зависит.
- **UR-12.4** - не входит: UI-часть (охват/новизна) остаётся UR-21.12/UR-F,
  PENDING. Whole UR-C не закрыт; release gate остаётся.

## 6. Nonblocking findings

- **UR12-R1-NB-01 (BACKLOG_ONLY).** Вне diff остались устаревшие описания
  триггера: `config/settings.py:2896-2897` ("триггер при
  CHAT_CONTEXT_FILL_RATIO x ...") и `.env.example:505-507`
  ("Бегущий конспект при CHAT_CONTEXT_FILL_RATIO x окна"); `README.md:956`
  всё ещё называет `CHAT_LEVEL2_MIN_RAW_COUNT` порогом. Это docs/comment,
  не runtime; `config/settings.py` в плане явно не трогается. Рекомендация:
  отдельная docs-правка (UR-21/UR-F), не блокер.
- **UR12-R1-NB-02 (follow-up metadata accuracy).**
  `effective_meta("limits.chat_level2_min_raw_count").active_consumer` =
  `services.summary_memory (legacy-гард)`, хотя сам ключ нигде не читается;
  legacy-гард использует `msg_count_highwater` из БД. Поле
  `active_consumer` отдаётся API, но в UI не рендерится
  (`web/app.js` использует только `reason_inactive`/units). Рекомендация:
  в следующей правке заменить consumer на `""` или "значение не читается";
  на текущий bind/поведение не влияет.
- **UR12-R1-NB-03 (test strength).** Половина
  `test_global_context_limit_is_soft_read_bound` про retrieval использует
  fake DB и не проверяет возраст строки; это wiring-proof, не age-proof.
  Независимый real-FTS probe в этом ревью закрывает возраст; будущий proof
  лучше делать на реальном `DatabaseService`/FTS.


## 7. Ограничения и RFL

- Визуальный gate (Playwright/Browser Use) в этом срезе не применялся по
  плану PM §4: `web/**`/DOM/CSS не менялись, меняются только каталоговые
  строки, отображаемые существующим рендером; фактическое скрытие поля -
  UR-21.08/UR-21.12. Это ограничение, не VERIFIED UI.
- `UR-12.4` (TTL как не "забывание", UI охвата/новизны) не проверялась и
  остаётся PENDING/UR-21.12.
- Pre-existing failures в выполненных наборах не встречены. Известные по
  UR-10 review (`test_initiative_speech_layers_chat_overrides.py`,
  `test_ur_c_clock.py`) не относятся к diff и не перепрогонялись.
- Существующие RFL (`UR11A-R1-NB3`, `UR11-RFL-01/02/03/05`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`) не меняются.
- Новых флагов/порогов/DDL/allocator/LLM/промптов нет; deploy/SSH/прод не
  затрагивались.

## 8. Очистка

Временный probe `C:\Users\main\AppData\Local\Temp\opencode\ur12_review_probe.py`
и temp SQLite удалены после прогона; repo-файлы, кроме этого артефакта, не
создавались/не менялись.

