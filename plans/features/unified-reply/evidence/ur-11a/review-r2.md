# UR-11a r2 - B1/B2 corrective - независимое ревью (`7b370e7b4`)

- Роль: **Reviewer** (независимо от Builder). Локальное время **2026-11-24 05:58 +12:00**
  (2026-11-23T17:58Z). Режим **read-only review**; единственная запись - этот артефакт в master.
- Код/тесты/карта/`requirements-map.json`/`progress_scope.json`/`workflow_state.md` не менялись.
  Deploy/SSH/LLM/прод не вызывались; временные probe-скрипты, temp SQLite и base-worktree удалены.
- Вход: r1 `plans/features/unified-reply/evidence/ur-11a/review-r1.md` (`56c996b9a`), Architect
  `evidence/ur-c-3/arch-ur-11-2026-11-24.md` (`628800dd0`) §2-§5/§7, Builder
  `evidence/ur-11a/builder-2026-11-24.md` (`7b370e7b4`), candidate
  `WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`.

```json
{
  "review": "UR-11a r2 - canonical tg P0 matcher and sqlite3.Row L1 window normalization",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_base": "0ee0d6b11e2d49ca0ba22ac1a6516293834d2782",
  "reviewed_tip": "7b370e7b411fca18d7045fc2425089ee3b57588d",
  "implementation_candidate": "51ac8dc6b0800a3d802dfdf33cded94a553c710c",
  "post_candidate_commits": [
    "7b370e7b411fca18d7045fc2425089ee3b57588d"
  ],
  "branch": "fix/ur-c-2-context-selection",
  "architect_decision": "628800dd0",
  "review_worktree": "WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737",
  "scope": {
    "diff": "0ee0d6b11..7b370e7b4: 4 files, +192/-35",
    "product_files": [
      "services/direct_l1.py (+52/-20)",
      "services/direct_chat_service.py (+9/-8)"
    ],
    "test_files": [
      "tests/test_ur_11_single_owner.py (+89/-0)"
    ],
    "evidence_files": [
      "plans/features/unified-reply/evidence/ur-11a/builder-2026-11-24.md (+42/-7)"
    ],
    "forbidden_files_changed": 0,
    "direct_execution_llm_client": 0,
    "ddl_db_ui_prompts_flags": 0,
    "progress_scope_or_workflow_state": 0,
    "new_allocator_thresholds_or_prompts": 0,
    "candidate_worktree_clean": true,
    "remote_branch_equals_tip": true,
    "no_force_push": true,
    "no_deploy_ssh_llm_prod": true
  },
  "rows": {
    "UR-11.1": "VERIFIED_RECOMMENDED (B1/B2 closed; real sqlite3.Row direct/initiative tests + independent probes; RFL-01/03 nonblocking; RFL-04 closed).",
    "UR-11.7": "VERIFIED_RECOMMENDED (metadata/legacy proof unchanged by r2; 65 metadata/UI-contract tests green; values/overrides preserved).",
    "UR-11.8": "VERIFIED_RECOMMENDED (allocator policy and Dynamic default unchanged; whole fragments; no LLM judge; RFL-02 nonblocking; RFL-04 closed; new RFL-05 marker note is pre-existing/nonblocking).",
    "UR-11": "PENDING (UR-11b; umbrella not closed here)",
    "UR-11.4": "PENDING (UR-11b)",
    "UR-11.6": "CLOSED in UR-C-3; not reopened"
  },
  "rfl": {
    "UR11-RFL-01": "OPEN_NONBLOCKING (L1 remains a separate window projection; one L1/L2 ContextSelection object is UR-04.3)",
    "UR11-RFL-02": "OPEN_NONBLOCKING (initiative L2 memory/summary/self-output outside the window; not expanded here)",
    "UR11-RFL-03": "OPEN_NONBLOCKING (P0 physically > stage -> full P0 + explicit overflow; no fragmentation)",
    "UR11-RFL-04": "CLOSED (B2: real sqlite3.Row normalized in build/render/select and all live sites; direct/initiative tests + independent probes)",
    "UR11-RFL-05": "OPEN_NONBLOCKING (new): render_window_lines [msg:] markers are DB row ids by design (_validate_plan_target resolves id->tg), but reply-parent/edge lookup keys item_of_row by DB id while reply_to is Telegram id; pre-existing, informational only, now visible because B2 activates the window; separate follow-up",
    "UR11B-RFL-01": "NOT_TRIGGERED (UR-11b not started)"
  },
  "whole_ur_c": false,
  "dispatch_ur_11b": "YES - base 7b370e7b4; one writer; keep the architect stop-condition (UR11B-RFL-01) for final-fit/payload order.",
  "blockers": [],
  "resolved_findings": [
    {
      "finding_id": "UR11A-R1-B1",
      "status": "CLOSED",
      "evidence": "services/direct_l1.py:2419-2431 delegates to services.target_marking.is_target_row (tg_message_id only); test_p0_exclusion_uses_tg_message_id_not_db_pk: id=7/tg=999 not P0 at trigger=7, tg=7 excluded; integration excluded_p0=1 and foreign row retained; independent dict and sqlite3.Row probes reproduce",
      "verified": "no id fallback remains; DB PK collision cannot exclude a row"
    },
    {
      "finding_id": "UR11A-R1-B2",
      "status": "CLOSED",
      "evidence": "normalize_window_rows (dict/Mapping/sqlite3.Row) applied in select_l1_window, build_l1_context, render_window_lines and live sites Direct L1, Initiative plan, Initiative Writer; real sqlite3.Row tests: Direct meta raw=4/selected>=1, Initiative status raw=4/selected>=1; independent temp DatabaseService.get_smart_window probe: window section present, raw=4/selected=4; Writer probe: 8 Row rows in payload; rows unmodified",
      "verified": "raw/selected honest for the real memory row type; RFL-04 closed"
    },
    {
      "finding_id": "UR11A-R1-NB1",
      "status": "CLOSED / SUPERSEDED",
      "evidence": "r1 already converted the initiative window to dict at :18755/:18999 before its dict filter, so the r1 NB1 was not a live failure; r2 replaces both sites with normalize_window_rows (:18763, :19006); independent generate_initiative_reply probe with 8 sqlite3.Row rows showed all 8 rows in the Writer payload",
      "verified": "the shared normalizer covers the initiative Writer; no silent window loss"
    }
  ],
  "findings": [
    {
      "finding_id": "UR11A-R2-NB1",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY (pre-existing; now visible because B2 activates the window)",
      "title": "render_window_lines reply-parent lookup mixes DB-id keys with Telegram reply_to",
      "source": "services/direct_l1.py:3008-3014 (msg_id=row.get('id'); reply_to=row.get('reply_to_id')); item_of_row keyed by row.get('id'); real get_smart_window rows have id=DB PK and tg_message_id=Telegram id",
      "expected": "reply-parent label/edge resolves when the parent row is in the window; id spaces are documented ([msg:] is DB id, reply_to is Telegram id)",
      "actual": "with a real Row whose id != tg, item_of_row is keyed by row.id (DB) but parent_item = item_of_row.get(reply_to) uses the Telegram reply id, so the speech edge can be marked missing; the non-speech line prints (ответ на msg:<TG>) while [msg:] is a DB id. The test helper uses id==tg for reply cases, so it cannot discriminate. [msg:] itself is intentional: _validate_plan_target queries smart_messages WHERE id = plan target and resolves tg_message_id. B2 makes the window non-empty, so the edge marker behavior becomes visible",
      "impact": "only the reply-edge label in the speech/Writer projection can be missing; [msg:] targets are correct DB ids and _validate_plan_target resolves them; no misdelivery demonstrated. Pre-existing, not a r2 blocker",
      "reproduction": "static: render_window_lines item_of_row[row.get(id)] and parent_item = item_of_row.get(row.get(reply_to_id)); smart_messages.id is DB PK, reply_to_id is Telegram id; a parent row id=50/tg=7 is keyed 50 but child reply_to=7 looks up 7 and misses",
      "disposition": "backlog/UR-10.3 or UR-11b follow-up; add a test with id != tg for the reply-edge label; do not change the [msg:] DB-id convention without checking _validate_plan_target; not a UR-11a r2 veto"
    },
    {
      "finding_id": "UR11A-R1-NB2",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY / observability",
      "title": "window_dropped counts compressed rows; window_render_overhead is a residual",
      "source": "services/direct_l1.py (window_dropped=len(provenance.dropped); overhead=budget-fixed-window_budget)",
      "expected": "metrics distinguish compressed rows and actual render overhead",
      "actual": "allocate_selection records reason_code='compressed' in dropped; overhead absorbs net-fit reductions",
      "impact": "observability only; no cut/overflow decision depends on these fields",
      "reproduction": "code inspection; fitted probe fixed=98, window_budget=802, used=577, overhead=0",
      "disposition": "backlog; unchanged from r1"
    },
    {
      "finding_id": "UR11A-R1-NB3",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY (pre-existing)",
      "title": "Live L1 reply block is pre-clipped at L1_CLIP_CHARS_MAX=4096 before build_l1_context",
      "source": "services/direct_chat_service.py:8122-8140 (_l1_reply_block preserve=True); services/direct_l1.py:1706",
      "expected": "P0 reply full or explicit overflow",
      "actual": "replies >4096 chars are silently head+tail clipped by the service before the single-budget path; T1 uses a 3000-char reply; pre-existing",
      "impact": "the 'P0 full' claim holds only up to the fixed block cap; separate UR-11.6 follow-up",
      "reproduction": "static + test T1 uses 3000 chars",
      "disposition": "backlog; unchanged from r1"
    },
    {
      "finding_id": "UR11A-R1-NB4",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY (environment/pre-existing)",
      "title": "test_ur_c_clock::test_generous_budget_keeps_block_intact_same_asof fails in an unchanged module",
      "source": "tests/test_ur_c_clock.py:606; services/direct_execution.build_l2_fallback_adapter (not in r2 diff)",
      "expected": "no [CAPACITY] note under a generous fallback budget",
      "actual": "same assertion failure at HEAD 7b370e7b4 and at base 3a5c6c219 in a temporary sparse worktree; direct_execution/test file unchanged by UR-11a",
      "impact": "not attributable to the candidate; separate fallback/evidence triage",
      "reproduction": "pytest tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof -q -> 1 failed at HEAD and at 3a5c6c219",
      "disposition": "separate triage; not a UR-11a veto"
    }
  ]
}
```

## 1. Кандидат и границы

| Пункт | Факт |
|---|---|
| Base | `0ee0d6b11e2d49ca0ba22ac1a6516293834d2782` (r1 candidate, review `56c996b9a`) |
| Implementation candidate | `51ac8dc6b0800a3d802dfdf33cded94a553c710c` |
| Final HEAD | `7b370e7b411fca18d7045fc2425089ee3b57588d`; после `51ac8dc6b` только evidence-коммит |
| Diff | 4 файла, +192/-35; product - 2, test - 1, evidence - 1 |
| Чистота | worktree clean; `git status -sb` = `## fix/ur-c-2-context-selection...origin/fix/...`; remote = tip |
| Запреты | `direct_execution.py`/`llm_client.py`, DDL/DB, `web/**`, `prompts/**`, флаги, `progress_scope.json`, `workflow_state.md` - 0 изменений |
| Инфраструктура | deploy/SSH/LLM/прод не вызывались; probe/temp SQLite/base-worktree удалены |

## 2. B1 - закрыт

- `_row_matches_message_id` (`services/direct_l1.py:2419-2431`) больше не содержит поиска по `tg_message_id`/`id`; он делегирует каноническому `services.target_marking.is_target_row`, который сравнивает только `tg_message_id` (через `database.row_get`, работает и для dict, и для `sqlite3.Row`).
- `test_p0_exclusion_uses_tg_message_id_not_db_pk`: `id=7/tg=999` при trigger=7 -> `False`; `tg=7` -> `True`; в собранном payload `window_rows_excluded_p0=1`, чужая строка остаётся.
- Независимые probe: dict и реальный `sqlite3.Row` с коллизией DB PK (`id=7/tg=999`) и trigger=7; чужая строка остаётся, исключается ровно trigger; никакого `id`-fallback в коде нет.
- Falsification: на r1 matcher возвращал `True` для `id=7/tg=999` и build исключал чужую строку; текущий тест обязателен падал бы на r1.

## 3. B2 - закрыт

- `normalize_window_rows` (`services/direct_l1.py:2382-2417`) принимает dict, Mapping-like с `keys()` и `sqlite3.Row` (через `keys()` + `row[key]`), а также последний `.get`-compat с известными L1-полями. Возвращает **новый** список dict; ошибка одной строки не роняет пакет.
- Применён в `select_l1_window` (`:2317`, fail-open `:2364`), `build_l1_context` (`:2531`), `render_window_lines` (`:2944`) и на трёх live-сайтах: Direct L1 (`direct_chat_service.py:8888`), Initiative plan (`:18763`), Initiative Writer (`:19006`).
- Реальные `sqlite3.Row`:
  - temp `DatabaseService` (штатная схема) -> `get_smart_window` -> Reserve Row -> `build_l1_context(preallocated=True)` -> `[ПОСЛЕДНИЕ СООБЩЕНИЯ]` присутствует, `window_rows_raw=4`, `window_rows_selected=4`, `used<=budget`;
  - Direct live harness: `l1_window_rows_raw=4`, `l1_window_rows_selected=4`, `overflow=False`;
  - Initiative L1: status `raw=4`, `selected>=1` (тест и независимый прогон);
  - Initiative Writer: independent `generate_initiative_reply` probe с 8 Row-строками -> Writer payload содержит все 8 (`реплика номер 1..8`). r1 NB1 фактически был superseded: r1 уже конвертировал окно в dict на `:18755/:18999`; r2 заменил оба сайта общим `normalize_window_rows`.
  - `render_window_lines(rows, 4)` -> 4 строки; `select_l1_window` на Row -> непустой; исходные Row не мутированы.
- Dict behavior не изменён: differential probe r1 (`0ee0d6b11`) vs r2 (`7b370e7b4`):
  - legacy `preallocated=False`: 6/6 кейсов байт-в-байт (current/reply/history_partial/window_limit/profile/hints/capabilities/time/budget);
  - preallocated dict: 3/3 кейса байт-в-байт и статус идентичен;
  - `render_window_lines`/`select_l1_window` на dict: идентичный вывод.

## 4. Регрессии / единый бюджет / metadata

- Единый бюджет не изменён r2: `fixed_tokens` считается один раз, `window_budget=max(1,budget-fixed)`; `_cap_context(guard_only=True)` не режет; trigger/reply исключаются; P0 полный или `overflow=True`; T1/T2/guard остаются зелёными.
- `allocate_budget`/`select_l1_window` на live L1 не вызываются; `select_l1_window` остаётся legacy/fail-open (теперь принимает Row, но это не live allocator).
- Initiative `render_window_lines(..., line_chars=0)` сохранён; metadata (`EFFECTIVE_STATUS_META`) r2 не менялась - 65 `test_ur_ui_effective_config`/`test_param_catalog` зелёные; значения/override не тронуты.
- Новых флагов/порогов/промптов/allocator'ов нет; `normalize_window_rows` - только подготовка строк.

## 5. Тесты, выполненные Reviewer (HEAD `7b370e7b4`)

| Проверка | Команда/объём | Результат |
|---|---|---|
| Новый UR-11a | `tests/test_ur_11_single_owner.py` | **12 passed** |
| L1 selection | `tests/test_ur_context_selection.py` | **49 passed** |
| Affected context | `test_ur_turn_engine`, `test_er08_limits_context`, `test_p0b_current_question_priority`, `test_asap2_boundary_marker`, `test_direct_l1_l1d_contract`, `test_evol_evidence_window`, `test_ur_context_selection`, `test_ur_bot_output_history` | **327 passed** |
| 89-линия | `test_asap7_direct_l1`, `test_ur_b_live_wiring`, `test_ur_d_writer`, `test_ur_e_speech` | **89 passed** |
| Inspector | `test_ur_f_inspector_step1.py` | **59 passed** |
| Direct chat | `test_direct_chat.py` | **161 passed** |
| History | `test_history_isolation.py` | **21 passed** |
| Live 2b | `test_ur_c_2_live_wiring.py` | **10 passed** |
| UR-C-3 proof | `test_ur_c_3_real_fts.py`, `test_ur_c_3_live_proof.py` | **15 passed** |
| Metadata/UI | `test_ur_ui_effective_config`, `test_param_catalog` | **65 passed** |
| Legacy composer/initiative | `test_asap8_v6_wc_direct_d04`, `test_asap8_f6_initiative`, `test_caps_context`, `test_direct_context_composer_asap3` | **111 passed** |
| py_compile / diff | `direct_l1.py`, `direct_chat_service.py`, `test_ur_11_single_owner.py`; `git diff --check 0ee0d6b11..7b370e7b4` | exit 0 / exit 0 |
| Pre-existing clock | same test at HEAD and at base `3a5c6c219` (temp sparse worktree) | **1 failed** both; `direct_execution`/test unchanged; not attributable |

`test_ur_c_clock` failure: `[CAPACITY] Tool evidence показан не полностью...` on a generous budget; reproduced at base `3a5c6c219` and at HEAD. Base worktree removed, no force; `.pytest_cache` cleaned.

## 6. Строки и RFL

- **UR-11.1 - VERIFIED_RECOMMENDED.** B1/B2 закрыты; single-budget/guard/allocator подтверждены; real-Row direct/initiative работают; `allocate_budget`/`select_l1_window` не live. RFL-01 (отдельная L1/L2 проекция, UR-04.3) и RFL-03 (honest physical overflow) остаются nonblocking; RFL-04 закрыт.
- **UR-11.7 - VERIFIED_RECOMMENDED.** Metadata r2 не менялась; r1-доказательство действительно, 65 metadata/UI-contract тестов зелёные; legacy caps не читаются live L1; значения/override сохранены.
- **UR-11.8 - VERIFIED_RECOMMENDED.** P3 drop first, compression with ref, whole P1 drop; Dynamic default; без LLM-судьи; реальное окно теперь доходит до allocator'а. RFL-02 (initiative memory/summary вне окна) nonblocking; RFL-05 (reply-edge marker lookup by DB id vs Telegram reply_to; `[msg:]` itself is a DB id by design) pre-existing/nonblocking.
- **UR-11 / UR-11.4 - PENDING** (UR-11b). **UR-11.6** закрыт в UR-C-3; не переоткрывается.
- **UR-11b:** r2 APPROVED; dispatch можно, base = `7b370e7b4`, один writer; architect stop-condition `UR11B-RFL-01` (final fit/порядок writer-extras) сохраняется. `UR11B-RFL-01` пока NOT_TRIGGERED.
- Весь UR-C не закрыт; `UR-10.*` и `UR-11`/`UR-11.4` остаются PENDING по карте.

## 7. Ограничения доказательства

- Нет production DB/SSH/LLM; temp SQLite проверяет тип строк и статус; production effective-config (composer/capacity/auto-budget, per-chat overrides) - release gate.
- Dict-row тесты не представляли реальный `sqlite3.Row`; теперь B2 закрыт реальными Row-тестами и независимыми probe. `[msg:]` - DB row id по контракту `_validate_plan_target`; отдельный pre-existing NB (RFL-05) касается только reply-edge label в speech-проекции при id != tg, не входит в acceptance UR-11a.
- P0 reply >4096 символов pre-clipped в сервисе (R1-NB3) - pre-existing; T1 использует 3000.
- `test_ur_c_clock` failure (R1-NB4) - неизменённый модуль; not attributable, отдельный triage.
