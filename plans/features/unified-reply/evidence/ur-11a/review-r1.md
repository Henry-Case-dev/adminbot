# UR-11a - L1 single budget / P0 guard / initiative cap / legacy meta - независимое ревью r1 (`0ee0d6b11`)

- Роль: **Reviewer** (независимо от Builder). Локальное время **2026-11-24 05:32 +12:00**
  (2026-11-23T17:32Z). Режим **read-only review**; единственная запись - этот артефакт в master.
- Код/тесты/карта/`requirements-map.json`/`progress_scope.json`/`workflow_state.md` не менялись.
  Deploy/SSH/LLM/прод не вызывались; временные probe-скрипты и temp SQLite удалены.
- Вход: Architect `plans/features/unified-reply/evidence/ur-c-3/arch-ur-11-2026-11-24.md`
  (`628800dd0`) §2-§5/§7, Builder `evidence/ur-11a/builder-2026-11-24.md` (`0ee0d6b11`),
  candidate worktree
  `WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`.

```json
{
  "review": "UR-11a L1 single budget / P0 guard / initiative line cap / legacy metadata, r1",
  "verdict": "NEEDS_FIXES",
  "reviewed_base": "3a5c6c2191bcbdfd9f066668d85f6af30bbae219",
  "reviewed_tip": "0ee0d6b11e2d49ca0ba22ac1a6516293834d2782",
  "implementation_candidate": "55d58789e17afcaa7b966fd593839fafd4d88101",
  "post_candidate_commits": [
    "0ee0d6b11e2d49ca0ba22ac1a6516293834d2782"
  ],
  "branch": "fix/ur-c-2-context-selection",
  "architect_decision": "628800dd0",
  "review_worktree": "WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737",
  "scope": {
    "diff": "3a5c6c219..0ee0d6b11: 7 files, +891/-79",
    "product_files": [
      "services/direct_l1.py (+231/-35)",
      "services/direct_context_composer.py (+109/-2)",
      "services/direct_chat_service.py (+48/-20)",
      "services/param_catalog.py (+61/-0)"
    ],
    "test_files": [
      "tests/test_ur_11_single_owner.py (new, +240)",
      "tests/test_ur_context_selection.py (+35/-22)"
    ],
    "evidence_files": [
      "plans/features/unified-reply/evidence/ur-11a/builder-2026-11-24.md (new, +167)"
    ],
    "forbidden_files_changed": 0,
    "direct_execution_llm_client": 0,
    "ddl_db_ui_prompts_flags": 0,
    "progress_scope_or_workflow_state": 0,
    "second_allocator": 0,
    "candidate_worktree_clean": true,
    "remote_branch_equals_tip": true,
    "no_force_push": true,
    "no_deploy_ssh_llm_prod": true
  },
  "rows": {
    "UR-11.1": "PARTIAL_RECOMMENDED (blocking UR11A-R1-B1/B2 + shared row-type gap UR11-RFL-04; RFL-01/03 nonblocking). VERIFIED-eligible only after corrective and a real-window-row regression.",
    "UR-11.7": "VERIFIED_ELIGIBLE after candidate approval (metadata/legacy proof is independent of B1/B2; no active L1 legacy cut; values/overrides preserved; 65 metadata/UI-contract tests green).",
    "UR-11.8": "PARTIAL_RECOMMENDED (allocator policy is implemented, but on real sqlite3.Row rows the L1 window is empty; B1 also corrupts P0 exclusion; RFL-02/04).",
    "UR-11": "PENDING (UR-11b; umbrella not closed here)",
    "UR-11.4": "PENDING (UR-11b)",
    "UR-11.6": "CLOSED in UR-C-3 (master map VERIFIED); not reopened by this review"
  },
  "rfl": {
    "UR11-RFL-01": "OPEN_NONBLOCKING (L1 remains a separate window projection; one L1/L2 ContextSelection object is UR-04.3)",
    "UR11-RFL-02": "OPEN_NONBLOCKING (initiative L2 memory/summary/self-output outside the window; not expanded here)",
    "UR11-RFL-03": "OPEN_NONBLOCKING (P0 physically > stage -> full P0 + explicit overflow; no fragmentation; honest failure allowed)",
    "UR11-RFL-04": "OPEN (new): real window rows are sqlite3.Row; dict-only filters drop them in L1 and initiative L2. Fix here or park explicitly with PARTIAL rows; do not claim live window proof.",
    "UR11B-RFL-01": "NOT_TRIGGERED (UR-11b not started)"
  },
  "whole_ur_c": false,
  "dispatch_ur_11b": "NO until UR-11a corrective and re-review; UR-11b reuses services/direct_chat_service.py (same writer/join barrier). After approval: yes.",
  "blockers": ["UR11A-R1-B1", "UR11A-R1-B2"],
  "findings": [
    {
      "finding_id": "UR11A-R1-B1",
      "severity": "blocking",
      "class": "IN_SCOPE",
      "title": "P0 exclusion matcher treats smart_messages.id (DB PK) as a Telegram message id",
      "source": "services/direct_l1.py:2382-2399 (_row_matches_message_id), :2563-2569 (candidate_window); canonical services/target_marking.py:57-67 (is_target_row matches tg_message_id only); services/database.py:8598-8614 (get_smart_window selects id and tg_message_id; id is AUTOINCREMENT PK, insert does not set id)",
      "contract": "Architect §2.2: trigger/reply excluded via existing is_target_row / _replied_message_id",
      "expected": "exclude only rows whose tg_message_id equals trigger or reply_to_message_id; keep all other rows",
      "actual": "also excludes any row whose DB id equals the Telegram trigger/reply id. Probe with dict rows: trigger=7; row A id=7/tg=999 (unrelated), row B id=50/tg=7 (real trigger), row C id=51/tg=51 -> window_rows_excluded_p0=2, selected=1, row A text absent; canonical is_target_row would exclude only row B",
      "impact": "unrelated background/fresh row silently removed from L1; window_rows_excluded_p0 inflated; latent live once real rows are accepted (see B2). This is a regression vs legacy select_l1_window, which used tg_message_id first (row.get('tg_message_id', row.get('id')))",
      "reproduction": "temporary dict-row probe: _row_matches_message_id({'id':7,'tg_message_id':999}, 7) is True; build_l1_context(preallocated=True, trigger=7) drops the UNRELATED-DBID row",
      "disposition": "fix: use is_target_row (tg only) or the project row_get accessor and tg_message_id only; add a test where id != tg_message_id; re-review"
    },
    {
      "finding_id": "UR11A-R1-B2",
      "severity": "blocking",
      "class": "IN_SCOPE (shared cause + candidate diagnostic regression)",
      "title": "Real L1 window rows are sqlite3.Row; build_l1_context drops them, and the new status/meta reports window_rows_raw=0",
      "source": "services/summary_memory.py:3932 (get_window_messages returns db rows unchanged), services/database.py:8598-8614 (aiosqlite.Row), services/direct_l1.py:2499 (raw_window isinstance dict), :2912 render_window_lines isinstance dict, :2673 window_rows_raw=len(candidate_window); services/direct_chat_service.py:9049-9052 and :18913 (meta overwritten from status)",
      "contract": "Architect §2.2: out_status contains window_rows_raw/selected; §2.4 T3/T8 and the live claim that L1 window is selected by allocate_selection",
      "expected": "the actual window rows reach the allocator (or are explicitly declared unsupported); window_rows_raw is the honest raw count; overflow/window status reflects the real package",
      "actual": "temp DatabaseService with the standard schema: get_smart_window returns sqlite3.Row; MemoryManager.get_window_messages passes them through; build_l1_context(window=rows, preallocated=True) returns text without [ПОСЛЕДНИЕ СООБЩЕНИЯ] and status {'window_rows_raw':0,'window_rows_selected':0,'used_tokens':125,'overflow':False}. Base select_l1_window on the same rows returns 0 (pre-existing dict filter). Live meta l1_window_rows_raw is overwritten from this status (previously the caller reported the true raw count, e.g. 4).",
      "impact": "T3/T8 and the live-wiring test only exercise dict fakes; on the real memory data type the L1 window is absent, so UR-11.1/11.8 cannot be verified as a live window-selection behavior. The dict-only filter is pre-existing, but this candidate promotes it into the live path and its new meta hides it",
      "reproduction": "temporary probe: real DatabaseService -> get_smart_window -> 4 sqlite3.Row -> build_l1_context(preallocated=True) -> no window section, raw=0; same with MemoryManager.get_window_messages bound to a fake db",
      "disposition": "simplest in-scope fix: normalize at the two live call sites (window = [dict(r) for r in ...] in _plan_direct_l1 and plan_initiative_decision) and/or accept mapping rows via row_get/_row_value in build_l1_context, render_window_lines and allocate_window_projection._row_id; add a real sqlite3.Row regression. If deliberately parked, keep raw count honest and record UR11-RFL-04 with UR-11.1/11.8 PARTIAL. Do not claim live window proof without the real row type"
    },
    {
      "finding_id": "UR11A-R1-NB1",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY (pre-existing, cross-slice; high priority)",
      "title": "Initiative L2 Writer has the same dict-only row filter",
      "source": "services/direct_chat_service.py:19067-19077 (isinstance(r, dict) for _init_window_rows), :19078+ render_window_lines; services/direct_l1.py:65-71 item_id_of_row uses row.get",
      "expected": "the initiative Writer sees the allocator-selected window rows",
      "actual": "with real sqlite3.Row rows the selection is empty and the Writer window_block is empty; static path, same root cause as B2",
      "impact": "pre-existing UR-10.3 live effectiveness is questionable; not introduced by this candidate. Do not count it as live proof, and re-check the UR-10.3 evidence separately",
      "reproduction": "same temp DatabaseService probe; static filter at :19068/:19076",
      "disposition": "record in backlog/UR-10.3 follow-up; do not block UR-11a beyond B2; fix the shared row boundary once for both sites"
    },
    {
      "finding_id": "UR11A-R1-NB2",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY / observability",
      "title": "window_dropped counts compressed rows; window_render_overhead is a residual, not the rendered overhead",
      "source": "services/direct_l1.py:2674-2677 (window_dropped=len(provenance.dropped)), :2668-2671 (overhead=budget-fixed-window_budget)",
      "expected": "a metric named dropped/overhead distinguishes compressed rows and actual render overhead",
      "actual": "allocate_selection records reason_code='compressed' in dropped; window_render_overhead also absorbs net-fit reductions and is 0 when the window fits under budget even if render tokens were spent",
      "impact": "observability only; no cut/overflow decision depends on these fields",
      "reproduction": "code inspection + fitted probe: fixed=98, window_budget=802, used=577, overhead=0",
      "disposition": "backlog; rename/derive from provenance if a trace needs exact semantics"
    },
    {
      "finding_id": "UR11A-R1-NB3",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY (pre-existing)",
      "title": "Live L1 reply block is pre-clipped at L1_CLIP_CHARS_MAX=4096 before build_l1_context",
      "source": "services/direct_chat_service.py:8122-8140 (_l1_reply_block, preserve=True -> L1_CLIP_CHARS_MAX); services/direct_l1.py:1706 (L1_CLIP_CHARS_MAX=4096)",
      "expected": "P0 reply is full or overflow is explicit",
      "actual": "replies longer than 4096 chars are silently head+tail clipped by the service before the single-budget path; T1 uses a 3000-char reply, so it does not discriminate. Pre-existing (UR-C-1/ER-08), not introduced here",
      "impact": "the 'P0 full' claim holds only up to the fixed block cap; a >4096 reply loses its middle without overflow=True. Single-owner fixed block cap may be deliberate; needs an explicit contract decision",
      "reproduction": "static: _l1_reply_block(preserve=True) uses limit=L1_CLIP_CHARS_MAX; clip_body called",
      "disposition": "backlog/UR-11.6 follow-up; do not treat as part of the UR-11a budget cut"
    },
    {
      "finding_id": "UR11A-R1-NB4",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY (environment/pre-existing)",
      "title": "Broader UR run: test_ur_c_clock::test_generous_budget_keeps_block_intact_same_asof fails in an unchanged module",
      "source": "tests/test_ur_c_clock.py:606; services/direct_execution.py build_l2_fallback_adapter (not in this diff)",
      "expected": "no [CAPACITY] note under a generous fallback budget",
      "actual": "actual content contains '[CAPACITY] Tool evidence показан не полностью...'; test fails alone as well as in the UR batch",
      "impact": "not attributable to the 7-file UR-11a diff (direct_execution/test file unchanged); not in Builder's claimed suite; separate triage needed",
      "reproduction": "pytest tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof -q -> 1 failed",
      "disposition": "separate triage; not a UR-11a veto"
    }
  ]
}
```

## 1. Кандидат и границы

| Пункт | Факт |
|---|---|
| Base | `3a5c6c2191bcbdfd9f066668d85f6af30bbae219` (UR-C-3) |
| Implementation candidate | `55d58789e17afcaa7b966fd593839fafd4d88101` |
| Final HEAD | `0ee0d6b11e2d49ca0ba22ac1a6516293834d2782`; после `55d58789e` только evidence-коммит |
| Diff | 7 файлов, +891/-79; product - 4 файла, tests - 2, evidence - 1 |
| Чистота | worktree clean; `git status -sb` = `## fix/ur-c-2-context-selection...origin/fix/...`; remote = tip |
| Запреты | `direct_execution.py`/`llm_client.py`, DDL/DB, `web/**`, `prompts/**`, флаги, `progress_scope.json`, `workflow_state.md` - 0 изменений |
| Инфраструктура | deploy/SSH/LLM/прод не вызывались; probe-скрипты и temp SQLite удалены |

## 2. Единый бюджет L1 - что подтверждено

Проверено по фактическому коду и независимым probe (dict rows, без БД/сети/LLM):

- `fixed_tokens` считается один раз по `_render_l1_sections(sections + tail_sections)`; `window_budget = max(1, budget - fixed_tokens)`, при `history_partial` - `- note_tokens`; в статусе `fixed_tokens` после добавления note соответствует фактическим fixed-секциям (probe: fixed=98, budget=900, window_budget=802, used=577, overflow=False).
- `_project` вызывает `direct_context_composer.allocate_window_projection`, внутри - `allocate_selection` (политика не менялась); `allocate_budget` на live L1 = 0, `select_l1_window` на live L1 не вызывается (spy в `test_ur_context_selection` и статический grep).
- Trigger/reply исключаются из candidate window, но B1 показывает over-match по DB `id`.
- `_cap_context(guard_only=True)` немедленно возвращает текст; `clip_body` в live preallocated path не вызывается (T1 spy: 0 вызовов; guard-тест: байт-в-байт).
- Физическое переполнение: `fixed_tokens >= budget` -> `window_budget=1`, окно пустое, `overflow=True`, `overflow_sections` содержит `СООБЩЕНИЕ`; P0 остаётся полным в payload (T1 и probe).
- Legacy `preallocated=False` не изменён: дифференциальный probe (base `3a5c6c219` vs candidate, 6 кейсов с current/reply/history_partial/window_limit/profile/hints/capabilities/time/budget) дал **0 diffs** по тексту и статусу.
- Net-fit loop (<=3) - тот же allocator с уменьшенным sub-budget; при невозможности уложиться остаётся `overflow=True`, тихого clip нет. Это не второй allocator, но `window_render_overhead` - остаточная величина (NB2).

## 3. Главный блокер: реальные строки окна - `sqlite3.Row`

Факт, воспроизведённый независимо (temp `DatabaseService`, стандартная схема, 4 `smart_messages`):

```text
get_smart_window -> type Row, is_dict False
MemoryManager.get_window_messages -> Row (pass-through)
build_l1_context(preallocated=True, window=rows)
  -> [ПОСЛЕДНИЕ СООБЩЕНИЯ] отсутствует
  -> status {'window_rows_raw': 0, 'window_rows_selected': 0, 'used_tokens': 125, 'overflow': False}
base(3a5c6c219) select_l1_window -> 0  (pre-existing dict filter)
```

Причина - `isinstance(r, dict)` в `build_l1_context` (`:2499`) и `render_window_lines` (`:2912`); `allocate_window_projection._row_id` также использует `row.get`. `get_smart_window` (`database.py:8598`) отдаёт `aiosqlite.Row` (`row_factory = aiosqlite.Row`), а `MemoryManager.get_window_messages` (`summary_memory.py:3932`) не конвертирует. В старом коде это уже было (base `select_l1_window` тоже 0), но:

- кандидат **заявляет** live L1 window через allocator и добавляет live-тесты, которые используют dict-фейки (`tests/test_ur_turn_engine`), поэтому T3/T8 не доказывают реальный integration path;
- новое `meta["l1_window_rows_raw"]` (`direct_chat_service.py:9049-9052`, initiative `:18913`) перезаписывает прежний честный счётчик (`len(window)`, например 4) на 0 - диагностика начинает скрывать отсутствие окна.

Это shared cause: L1 и initiative Writer (`direct_chat_service.py:19068/19076`) получают пустое окно. Для UR-11a достаточно L1-части (B2), initiative - отдельный follow-up (NB1). Простейший fix в write scope - нормализовать строки в двух live-сайтах (`window = [dict(r) for r in ...]`): тогда build/render/helper получают dict, а F1 становится активным и обязан быть исправлен тем же кандидатом.

## 4. Initiatives

- `generate_initiative_reply` реально передаёт `line_chars=0` в `render_window_lines` (`:19087`); `L1_WINDOW_LINE_CHARS=200` повторно не применяется. Тест T4 проверяет полную строку 400 символов и call-site; функция содержит только этот `line_chars=0` - assertion специфичен.
- `plan_initiative_decision` больше не вызывает `select_l1_window`; raw window уходит в `build_l1_context(preallocated=True)`. `history_partial` вычисляется builder'ом по фактическому drop'у (прежняя семантика - raw > selected).
- `build_context_selection`/`_init_window_rows` в L2 не являются новым cut owner в этом срезе, но имеют тот же dict-only фильтр (NB1) и полный stage budget (RFL-02, UR-11b).

## 5. Legacy metadata / effective config

- Изменён только `param_catalog.EFFECTIVE_STATUS_META` (`+61`): `chat_current_question_max_chars` -> `no_op`, `chat_budget_{map,global,thread,rag,target,branch}_ratio` + `chat_global_context_max_{tokens,chars}` + `chat_thread_max_{tokens,chars}` + `graph_rag_context_max_chars` + `chat_level2_max_chars` -> `legacy`; `chat_context_budget_tokens`/`chat_budget_reserve_ratio` остаются `active`.
- `param_catalog` spec/UI-текст/значения/override не менялись; дублей ключей нет (29 literal keys = 29 runtime keys); `effective_meta` возвращает `reason_inactive` для legacy/no_op; UI renderer `web/app.js:20056-20060` уже рисует `legacy`/`no_op` бейджи. `test_ur_ui_effective_config.py` + `test_param_catalog.py` - 65 passed.
- `CHAT_CURRENT_QUESTION_MAX_CHARS` в runtime не читается (только settings/spec/docstring) - `no_op` честен. `_apply_context_budget` вызывается только в legacy/fail-open путях (`:11830`, `:13593`), не на live L1; `select_l1_window` legacy.
- Effective-config matrix (factory defaults + per-chat cap + env kill-switch) - release-gate задача; в этом ревью runtime-среда не поднималась.

## 6. Тесты, выполненные Reviewer (HEAD `0ee0d6b11`)

| Проверка | Команда/объём | Результат |
|---|---|---|
| Новый UR-11a | `tests/test_ur_11_single_owner.py` | **9 passed** |
| L1 selection | `tests/test_ur_context_selection.py` | **49 passed** |
| 89-линия + context + history | `test_asap7_direct_l1`, `test_ur_b_live_wiring`, `test_ur_d_writer`, `test_ur_e_speech`, `test_ur_bot_output_history`, `test_ur_context_selection`, `test_ur_11_single_owner` | **157 passed** |
| Direct + live + inspector | `test_direct_chat`, `test_history_isolation`, `test_ur_c_2_live_wiring`, `test_ur_c_3_real_fts`, `test_ur_c_3_live_proof`, `test_ur_f_inspector_step1` | **266 passed** (warning: 7 leaked aiosqlite; PowerShell exit 1 из-за stderr) |
| Metadata/UI contract | `test_ur_ui_effective_config`, `test_param_catalog` | **65 passed** |
| Legacy composer/initiative | `test_asap8_v6_wc_direct_d04`, `test_asap8_f6_initiative`, `test_caps_context`, `test_direct_context_composer_asap3` | **111 passed** |
| py_compile / diff | 4 product + 2 test файла; `git diff --check 3a5c6c219..0ee0d6b11` | exit 0 / exit 0 |
| Broader UR batch | `test_ur_*` (13 файлов, кроме UI step3) | **291 passed, 1 failed**: `test_ur_c_clock::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof`; модуль/тест не менялись, не attributable (NB4) |

Независимые probe (временные, удалены): dict-row single-budget; `fixed_tokens`/`window_budget`/`used`; trigger/reply exclusion; base-vs-candidate legacy parity; real `sqlite3.Row` from temp `DatabaseService`; `MemoryManager.get_window_messages` pass-through. Legacy parity: 6/6 identical; P0 tight: full + `overflow=True`; fitted: `used<=budget`, `overflow=False`.

## 7. Строки и RFL

- **UR-11.1 - PARTIAL.** Механика единого бюджета/guard/allocator реализована и подтверждена на dict rows, но B1 (неверный P0-матчер) и B2 (реальные строки окна - `sqlite3.Row`, status raw=0) не позволяют честно назвать live window selection. После исправления B1/B2 и real-row regression - VERIFIED-eligible; RFL-01 (отдельная проекция) и RFL-03 (honest overflow) nonblocking.
- **UR-11.7 - VERIFIED-eligible после approval кандидата.** Метаданные соответствуют §1.5; `CHAT_CURRENT_QUESTION_MAX_CHARS` - no_op; legacy caps не читаются live L1; значения/override не удалены; UI-contract тесты зелёные. B1/B2 не затрагивают это доказательство.
- **UR-11.8 - PARTIAL.** Политика allocator'а (P3 drop first, compression with ref, whole P1 drop; без LLM-судьи; Dynamic default) реализована на dict rows и подтверждена T2/T2b, но на реальных строках L1-окно пустое (B2), а B1 может снять неверную строку; после исправления - VERIFIED-eligible с RFL-02/04.
- **UR-11 / UR-11.4 - PENDING** (UR-11b). **UR-11.6** закрыт в UR-C-3; не переоткрывается.
- **UR-11b dispatch:** пока **нельзя** - нужен corrective UR-11a и re-review; UR-11b использует те же `direct_chat_service.py`/`direct_context_composer.py` (один writer, join barrier). После approval - да, base = corrected HEAD. `UR11B-RFL-01` не сработал (UR-11b не начат).
- Весь UR-C не закрыт; `UR-10.*` и `UR-11`/`UR-11.4` остаются PENDING по карте.

## 8. Ограничения доказательства

- Нет production DB/SSH/LLM; temp SQLite только для проверки типа строк и статуса; production effective-config (флаги composer/capacity/auto-budget и per-chat overrides) не проверялся - release gate.
- Dict-row тесты (как и все существующие L1-тесты) не представляют реальный `sqlite3.Row`; B2 - именно этот blind spot, а не только missing assertion.
- P0 reply >4096 символов pre-clipped в сервисе (NB3) - pre-existing; T1 использует 3000 и не различает этот случай.
- `test_ur_c_clock` failure (NB4) - в неизменённом модуле; not attributable, отдельный triage.
