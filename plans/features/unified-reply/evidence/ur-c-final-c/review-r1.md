# UR-C cluster C - независимое ревью r1 (UR-21.18 / UR-RES-03 / UR-21.11)

- Reviewer: independent subagent, DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash), session `ses_df42b3ef2ffeG0GqfV02jWiyna`.
- Время: 2026-11-24, +12:00.
- Кандидат: branch `fix/ur-c-2-context-selection`, base `61d54788fe546149cf78e96ee79cb8576ddefb97`, functional tip `a2624fe4f0dbd0fed8fafffd77593e7c671037a2`, evidence HEAD `9c6bfd0a40949dd390be38175d341c704521111f`; worktree `...\unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`; HEAD == `origin/fix/ur-c-2-context-selection`; worktree clean.
- Источник: PM cluster C plan `d41bedbd` (`ur-c-final-a/next-cluster-c-2026-11-24.md`), Architect B `710f8e223`, binding `ur_c_final_bind_2026_11_24`, `plans/features/unified-reply/requirements-map.json` rows `UR-21.18`/`UR-RES-03`/`UR-21.11`/`UR-23.6`.
- Режим: read-only; product/tests/plans не правились (кроме этого артефакта). Deploy/SSH/LLM/live/prod не вызывались. DDL нет.

```json
{
  "review": "UR-C cluster C: model-aware direct reserve, read-only repetition diagnostics, legacy reason_code UI",
  "verdict": "APPROVED",
  "verdict_scope": "cluster C product rows only (UR-21.18, UR-RES-03, UR-21.11); not a re-adjudication of UR-23.6, not whole UR-C, not release/deploy",
  "reviewed_base": "61d54788fe546149cf78e96ee79cb8576ddefb97",
  "reviewed_tip_functional": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2",
  "reviewed_evidence_head": "9c6bfd0a40949dd390be38175d341c704521111f",
  "branch": "fix/ur-c-2-context-selection",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "reviewer_session": "ses_df42b3ef2ffeG0GqfV02jWiyna",
  "row_status": {
    "UR-21.18": "VERIFIED_RECOMMENDED (preprod; live_required=false)",
    "UR-RES-03": "VERIFIED_RECOMMENDED (preprod; live_required=false)",
    "UR-21.11": "VERIFIED_RECOMMENDED (preprod; live_required=false)",
    "UR-23.6": "NOT_IN_CANDIDATE; narrow Reviewer r2 ac8ceb703 exists; PM binding action, not re-adjudicated here"
  },
  "blockers": [],
  "nonblocking": ["URC-C-R1-NB-01", "URC-C-R1-NB-02", "URC-C-R1-NB-03"],
  "release_gate": "NOT closed by this review: merge/PM rebind to merged SHA, UR-A dependency resolution, release/deploy and exact deployed SHA remain per plan §7; no deploy claimed."
}
```

## 1. Что фактически проверено

Diff `61d54788f..9c6bfd0a4`: 18 файлов, только `config/settings.py`, `services/auto_budget.py`, `services/model_capacity.py`, `services/direct_chat_service.py`, `services/agentic_events.py`, `services/param_catalog.py`, `services/turn_trace.py`, `services/direct_context_composer.py`, `web/app.js`, `web/index.html`, `tests/test_ur_21_18_reserve.py` (new), три существующих теста, `tests/js/unified_ui21_test.js`, generated `plans/docs/param-registry-round1025.tsv|.meta.md`, builder evidence. Нет DDL/миграций, `requirements.txt`, QRNG/IBM, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`; `services/style_policy.py` не менялся (UR-23.6 не тронута).

### UR-21.18 - model-aware reserve

- Формула в `services/auto_budget.py:183-233` ровно контрактная: `reserve = max(1024, min(model_max, target+256))`, `target = reserve_target_tokens>0 ? reserve_target_tokens : model_max`; margin = `capacity.RESERVE_SAFETY_MARGIN_FLOOR` (256). Приоритет: caller `max_output_tokens` -> stage env (Summary) -> model metadata при switch ON -> `capacity.output_reserve_tokens(window)` (ratio) -> floor. Активны только `direct.primary`/`direct.fallback` (`DIRECT_MODEL_AWARE_SLOTS`); `direct.l1`, `intel.*`, `initiative.*`, Summary не попадают.
- `services/model_capacity.py:2106-2132`: `resolve_stage_limits` - тот же резолв, что `resolve_stage_window`, без второго сетевого вызова; при resolver OFF честно возвращает `max_output=None` (ratio). `resolve_stage_window` делегирует, поведение сохранено.
- `services/direct_chat_service.py:12962-13005`: `_compose_user_content` передаёт `reserve_target_tokens=_extent.longform_max_output_tokens()` в оба stage-вызова; source/model_max/target складываются в DTO live-пути, legacy final-fit DTO и оба `record_diagnostics`; fallback-prepared DTO намеренно не выдаёт primary-capacity (поля удалены).
- `BudgetResult`/`AUTO_CONTEXT_BUDGET`/`CONTEXT_CAPACITY` несут `output_reserve_source`, `model_max_output_tokens`, `reserve_target_tokens`; `turn_trace` пропускает их в code/int whitelist. `param_catalog` помечает `limits.chat_budget_reserve_ratio` как `legacy`, consumer `services.auto_budget (fallback)`, UI Advanced/read-only, title "Fallback-доля резерва вывода (только чтение)".
- Rollback: `config/settings.py:723-724` env-only `ClassVar`, default ON. Фактически проверено: default `True`, `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0` -> `False`; при OFF резерв = `capacity.output_reserve_tokens(131072)` = 13107, source `ratio_fallback` (byte-parity прежней формулы), значение/override ratio не сбрасываются.
- Falsification (independent probe, не тест кандидата): ratio 0.02/0.5/0.9 при max=8192/target=4096 -> **4352** во всех случаях; window 4096 и 131072 при том же max -> **4352** (резерв не зависит от окна); target отсутствует -> **8192**; max=2048/target=4096 -> **2048**; OFF -> **13107** == `output_reserve_tokens(131072)`; `direct.l1`/`intel.background`/`initiative.l2` -> 13107 `ratio_fallback`; `summary.l1/l2` -> 4000/6000 `stage_env`. Инвариант потолка (window {16384,131072,1048576} x ceiling {4096,16384}) покрыт тестами и проходит.

### UR-RES-03 - read-only anti-cycle diagnostics

- `direct_context_composer.repetition_diagnostics(chat_id)` читает существующий `style_policy.repetition_view` и отдаёт только `{window, cap, ttl_seconds, ngram_n, source:"style_policy.repeat_window"}`; `repetition_view` сам по себе read-only (фильтрует fresh по TTL, не мутирует окно). Текст/хеши не выходят.
- Поле `repetition` добавлено в оба существующих `record_diagnostics` (live-selection и legacy), а также в `CONTEXT_CAPACITY` через явный mapping пяти ключей (`repetition_window/cap/ttl_seconds/ngram_n/source`); whitelist `services/agentic_events.py` расширен, `_NUM_FIELDS` - числа. Нового endpoint нет: существующий `GET /api/direct/context-diagnostics` (`web/api/routes.py:1499-1520`) отдаёт `get_diagnostics` целиком, RBAC не изменён.
- Лимиты/значения `style_policy` не менялись (файл вне diff). `burst_limit/cooldown_seconds/source` throttle-контракт не тронут.
- Probe: два последовательных вызова дают идентичные числа и ровно 5 ключей; текста/`hashes` нет; `emit_context_capacity` с дополнительными `hashes`/`text` в dict **не** протаскивает их в лог (mapping whitelist), `repetition_source=style_policy.repeat_window` виден. Секретов/текста в событии нет.

### UR-21.11 - legacy UI card

- `web/app.js::directDiagnosticsReasonLine` читает `directDiagnostics.reason_code`; известный код -> подпись из существующего `TURN_CODE_DICTS.drop_reason` + `(код)`; неизвестный -> `код: <value>`; пустой -> "причина не зафиксирована"; нет поля/`available:false` -> пусто/скрыто. `ur21ReductionLine` не менялся.
- `web/index.html:7293`: строка `data-direct-reason` добавлена в существующую diagnostics-grid; порядок/структура не менялись.
- Node-тест (`tests/js/unified_ui21_test.js`) проверяет known/unknown/empty, отсутствие `default`, readonly reserve-доли и `data-direct-reason`; фактический рендер - см. §3.

### UR-23.6

Кандидат не меняет `style_policy`/n-граммы/семантический постпроцессор. Узкий Reviewer r2 `ac8ceb703` (master) уже дал решение; PM binding - отдельное действие, здесь не переоценивается. Никакого Builder-патча по 23.6 нет.

## 2. Тесты и команды (worktree кандидата, глобальный `py -3`)

| Команда | Результат |
|---|---|
| `pytest tests/test_ur_21_18_reserve.py -q` | **18 passed** |
| `pytest tests/test_ur_11_single_owner.py tests/test_ur_f_inspector_step1.py tests/test_ur_f_inspector_step2.py tests/test_ur_12_summary_watermark.py tests/test_ur_23_self_repeat.py -q` | **107 passed** |
| `pytest tests/test_ur_10_no_pre_truncation.py tests/test_ur_11_writer_fallback.py tests/test_ur_c_2_live_wiring.py tests/test_capacity_resolver_asap31.py tests/test_capacity_nanogpt_asap32.py tests/test_ur_c_final_a.py -q` | **74 passed** |
| `pytest tests/test_ur_c_3_real_fts.py tests/test_ur_c_3_live_proof.py tests/test_direct_chat.py -q` | **176 passed** |
| `pytest tests/test_ur_turn_engine.py tests/test_er08_limits_context.py tests/test_p0b_current_question_priority.py tests/test_asap2_boundary_marker.py tests/test_direct_l1_l1d_contract.py tests/test_evol_evidence_window.py tests/test_ur_context_selection.py tests/test_ur_bot_output_history.py tests/test_asap7_direct_l1.py tests/test_ur_b_live_wiring.py tests/test_ur_d_writer.py tests/test_ur_e_speech.py tests/test_history_isolation.py tests/test_ur_13_memory_types_scale.py tests/test_p0_l1_model_switch.py tests/test_asap42_step2c_image_capacity.py -q` | **525 passed** |
| `pytest tests/test_round1025_f8_registry.py tests/test_cfg03_param_audit.py tests/test_webapp_js_unit.py tests/test_ur_11_writer_fallback.py -q` | **108 passed, 1 failed** (pre-existing cfg03) |
| `pytest tests/test_auto_budget_asap31.py tests/test_capacity_stage_d_smart.py tests/test_bgs05_budgets.py -q` | **68 passed, 1 failed** (pre-existing `test_no_fallback_model_no_adapter`) |
| `pytest tests/test_direct_context_composer_asap3.py -q` | **37 passed** |
| `node tests/js/unified_ui21_test.js` | `UNIFIED-UI21-OK` |
| `git diff --check 61d54788f..9c6bfd0a4` / `py_compile` 8 изменённых Python-файлов | rc=0 / rc=0 |
| pin `PARAM_CATALOG_SHA256_FOLLOWUP` vs `sha256(services/param_catalog.py)` | `6cd4d48b...` совпадает |

Pre-existing failures (не атрибутируются кандидату):

- `tests/test_auto_budget_asap31.py::TestFallbackRecompose::test_no_fallback_model_no_adapter` - на base-блобе `services/direct_chat_service.py` уже есть безусловная регистрация `out_fallback["adapter_factory"] = _fallback_factory` (git show base), а тест ожидает её отсутствие; кандидат добавляет только reserve-поля и их pop, не меняя ветку. Builder зафиксировал падение на базе; независимо проверил идентичность base-кода в падающем пути.
- `tests/test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented` - four unrelated knobs (`flags.dig_pre_gate_enabled`, `limits.graph_hist_*`); candidate diff не содержит их и не меняет `DEAD_KNOBS`; base-код этих записей идентичен.

Assertions не ослаблены: изменённые тесты либо фиксируют намеренно новый контракт (fallback-доля/legacy-статус/readonly, источник резерва), либо добавляют stub `resolve_stage_limits` с честным `max_output=None`; старые сильные проверки сохранены (`test_auto_budget_asap31:59` 13107 зелёный).

## 3. Visual gate (Playwright + Browser Use, реальные `web/index.html` + `web/app.js`)

Стенд: локальный static-сервер реального репозитория + честные API-стабы; состояние подавалось через официальный `window.__adminbotVm` (test-seam `web/app.js:14565`). Production/Telegram/LLM не вызывались.

- **Playwright (1440x900, 1280x800, 390x844, 320x700)**: inspector-строка "Резерв вывода: фактически 4 352 токенов · предел вывода модели (8 192) · доступно контексту 110 000" и legacy-строка "Причина сокращения: не поместилось в окно модели (budget_exceeded)" отрисованы на всех четырёх viewport; `document.scrollWidth-clientWidth=0`, overflow inspector/card/grid = 0. На 390/320 текст переносится, не клипается.
- **Honest states (render)**: unknown -> "код: mystery_reason" (без `default`); empty -> "причина не зафиксирована"; `available:false` -> строка отсутствует; `ratio_fallback` с value 0.1 -> "fallback-доля 0.1"; отсутствие source -> "источник не зафиксирован (трасса старше версии)".
- **Settings card (Playwright, реальный `_normalizeConfigItems` + grouping)**: title "Fallback-доля резерва вывода (только чтение)", `progressive_level=advanced`, `canEditConfig=false`, input `disabled=true`; 1280/390/320 - документ без горизонтального overflow (subpixel группы +1/+2 px, внутри карточки; не от новой строки).
- **Browser Use** (dedicated headless Chrome, temp profile, CDP 9222; не профиль владельца): реальный клик по `<summary>` "Диагностика последнего прогона" -> reason-строка отрисована; на 1440 и 390 карточка читаема, `docOver=0`; inspector-состояние - та же reserve-строка, `docOver=0`, `inspOver=0`.
- Ограничение: полный production `/api/config` и полный набор групп не воспроизводились; settings-card проверен на синтетическом, но реально нормализованном item. В стенде stub `/api/status` дал console error `uptime_seconds` - артефакт пустого стаба вне изменённых поверхностей (не candidate). Builder-визуал не переиспользовался как доказательство: мои проверки независимы.

## 4. Findings (stable IDs)

- `URC-C-R1-NB-01` (**P3, BACKLOG_ONLY; UR-21.18, contract edge**): при окне меньше `target+256` формула даёт reserve > window. Probe: catalog `context_length=4096`, `max_output_tokens=8192`, target 4096 -> reserve **4352**, `auto_input_budget=effective_input_budget=1`. Формула - ровно замороженный контракт Architect; в матрице ceiling/window (16384+) сценарий не возникает. Expected: перед реальным использованием <4352-оконного провайдера добавить window-guard (`min(..., window - floor)` или отказ от model-aware при window < reserve+floor). Actual: conformant formula, но крайний случай обнуляет вход. Disposition: backlog/Architect note, не блокер этого кандидата.
- `URC-C-R1-NB-02` (**P3, BACKLOG_ONLY; maintainability**): две формулы capability-reserve - существующая `model_capacity.capability_aware_output_reserve` (margin `max(256, 2% window)`, kill-switch `capability_reserve_enabled`) и новая `auto_budget._stage_output_reserve` (fixed 256, `DIRECT_RESERVE_MODEL_AWARE_ENABLED`). Сейчас Direct использует только новую, Summary - старую; runtime-расхождения Direct нет, но формулы могут разойтись при следующем изменении. Disposition: backlog; не блокер.
- `URC-C-R1-NB-03` (**RFL; providers without max-output metadata**): OpenRouter/прямой DeepSeek без max-output остаются на `ratio_fallback` 13107; это честная деградация по контракту, не дефект. Postdeploy-наблюдение (`output_reserve_source="model_capability"` на реальном Direct-ходе) остаётся future-only, row `live_required=false`; production-пруф не заявляется. Disposition: RFL/postdeploy observation, не row-acceptance.
- Visual-наблюдение (не finding): subpixel +1/+2 px `scrollWidth` у card/group при `docOver=0`; новая строка находится в grid с overflow 0; не атрибутируется кандидату.

Блокеров продукта нет: изменения аддитивны/read-only (кроме намеренной замены reserve-формулы Direct, замороженной контрактом), существующие значения/лимиты/пороги/промпты не ослаблены, DDL/сброса настроек/per-chat настроек нет, `UR-23.6` не тронута.

## 5. Rows / whole UR-C / release

- **Bind (PM)**: `UR-21.18`, `UR-RES-03`, `UR-21.11` -> VERIFIED с `verified_scope=preprod`, `live_required=false`, ссылкой на этот review и evidence `9c6bfd0a4`/functional `a2624fe4f`.
- **UR-23.6**: отдельный bind по уже существующему narrow approval `ac8ceb703`; этот review её не переоценивает и не блокирует.
- **Whole UR-C**: после PM binding этих трёх + 23.6 ожидается 66/66 V (по текущей карте 62 V/4 P), но это не заявляется до фактического binding/скана.
- **Release gate**: не закрыт этим review. По plan §7 нужны merge в UR-линию, пере-привязка к merged SHA, закрытие/пере-привязка `UR-A` dependency, release/deploy и фактический deployed SHA; deploy/SSH не выполнялись, production-пруф отсутствует. `gates_waived=0`.

## 6. Proof limitations

- Нет deploy/live/preprod/Telegram/реального LLM; HTTP-вызов `/api/direct/context-diagnostics` не выполнялся (endpoint-обёртка проверена статически, функция/событие - реальными тестами); production-значения резерва не наблюдались.
- Visual - локальный harness с API-стабами (реальные HTML/JS/нормализатор), не production-конфиг; settings-card - синтетический item.
- Pre-existing падения проверены по идентичности base-блобов падающего пути; повторный прогон на base не делался (Builder base-run зафиксирован).
- `URC-C-R1-NB-01` - единственный выявленный поведенческий край; он следует из замороженной формулы, а не из отклонения Builder.