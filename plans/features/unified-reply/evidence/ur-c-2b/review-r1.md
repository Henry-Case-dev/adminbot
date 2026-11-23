# UR-C-2b live ContextSelection switch - независимое ревью f4482d881

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта/status не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "UR-C-2b live direct L2 ContextSelection switch",
  "verdict": "NEEDS_FIXES",
  "reviewed_tip": "f4482d881cfea14623345dce7010089e318d841f",
  "reviewed_base": "22f69901671f83b3d7e754e57290c26344b1d6bb",
  "branch": "fix/ur-c-2-context-selection",
  "arch_decision": "20e55aa098e46c7296ff5ae25f8b87314bb450c5",
  "prior_ur_c_2a_review": "plans/features/unified-reply/evidence/ur-c-2a/review-r2.md",
  "scope": {
    "diff_from_base": "6 files +1400/-71",
    "product_test_files": ["services/direct_chat_service.py", "services/direct_context_composer.py", "tests/test_ur_c_2_live_wiring.py", "tests/test_ur_context_selection.py", "tests/test_ur_f_inspector_step1.py"],
    "product_test_diff": "+1267/-71",
    "evidence": ["plans/features/unified-reply/evidence/ur-c-2b/ur-c-2b-2026-11-24.md"],
    "forbidden_files_changed": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "param_catalog": 0,
    "live_switch": "ON for composer_mode direct L2 (_build_user_content -> _compose_user_content live_selection=True); old block allocator remains only fail-open"
  },
  "live_contract_verified": {
    "one_build_one_allocate": "PASS: test_live_one_build_one_allocate_and_zero_block_allocator sees build_context_selection=1, allocate_selection=1, allocate_budget=0 on live success.",
    "fixed_p0_once": "PASS: live test checks selection_budget == budget - fixed_p0_tokens and fixed_p0_tokens > 0; fixed_blocks appended separately to payload.",
    "memory_leg_one_call": "PARTIAL: test_memory_leg_uses_addressee_and_reply_parent_once sees one build_memory_request and one collect_memory_fragments call with addressee_uid=10, reply_parent_uid=77, reply_parent_text containing the topic, trigger_ref=4242. It uses a FakeDB without search_messages_fts/search_graph_facts_fts, so actual retrieval/address content is not proven.",
    "fail_open_only_exception": "PASS for the direct selection path: test_selection_exception_falls_open_to_block_allocator sees allocate_budget reached only after allocate_selection raises, with degraded=True and policy_mode=legacy_fail_open.",
    "memory_tiers_and_source": "Implemented: fact tuples tier 3, episode rows tier 4, supplement tier 4, self-output P2 supporting; 2a unit tests pass. No candidate-bound live tier-order test.",
    "cap_removal": "PASS: selection_mode=True skips graph_rag_context_max_chars; live test shows selected RAG longer than legacy 80-char cap; thread truncate=False; safety caps remain.",
    "canonical_order": "PASS: materializer/payload test sees branch, episode, history_supplement, rag, global head/middle/tail, thread, fixed blocks, current, sandwich; event kinds include global_tail/current.",
    "p0_overflow": "PASS for current/reply-parent parts: test_materializer_keeps_current_and_reply_parent_overflow_parts keeps both parts; provenance overflow remains explicit.",
    "fallback_reuse": "PASS for the normal adapter path: test_fallback_recompose_reuses_full_selection sees build=1, select=1 before adapter, select=2 after adapter, memory=1, allocate_budget=0, and fallback selection_budget < primary.",
    "fallback_failure": "FAIL: _fallback_factory returns incoming/primary when fallback allocate/materialize raises; code logs 'primary payload SENT AS-IS'. A2 requires honest overflow/capacity, not the primary payload on the smaller fallback model."
  },
  "inspector_failures": [
    {
      "test": "test_thread_compressed_by_allocator_counts_only_rows_in_request",
      "classification": "OLD_BLOCK_ERA_EXPECTATION",
      "result": "FAIL: rows_in_request=43, expected <40; new selection keeps the full thread because 16384 budget fits it and the old CHAT_THREAD_MAX_TOKENS cap is no longer owner.",
      "required_action": "Rewrite the scenario to force allocate_selection pressure with a lower model budget/window and assert surviving rows/dropped; do not park as RFL."
    },
    {
      "test": "test_evicted_quoted_thread_line_reports_no_delivery",
      "classification": "OLD_BLOCK_ERA_EXPECTATION",
      "result": "FAIL precondition: QUOTED_DROP_SENTINEL is present because the old thread cap no longer evicts tg:740.",
      "required_action": "Use a new-selection pressure that actually drops the whole quoted fragment, then assert zero delivery events; do not update by weakening the sentinel assertion."
    },
    {
      "test": "test_identical_quotes_credit_only_the_surviving_item",
      "classification": "OLD_BLOCK_ERA_EXPECTATION",
      "result": "FAIL: payload has 2 quote annotations because neither duplicated quoted thread line is evicted by the old cap.",
      "required_action": "Force a real whole-fragment eviction under allocate_selection and assert one surviving attribution; do not RFL."
    },
    {
      "test": "test_quote_on_cut_header_line_still_reports_delivery",
      "classification": "OLD_BLOCK_ERA_EXPECTATION",
      "result": "FAIL precondition: header of tg:720 is not cut because old thread truncation is gone.",
      "required_action": "Replace the obsolete header-cut scenario with the new whole-fragment drop/survival semantic, or prove a real cut path still exists; do not delete the assertion."
    },
    {
      "test": "test_raw_view_keeps_identity_attribution",
      "classification": "OLD_BLOCK_ERA_EXPECTATION",
      "result": "FAIL: 2 annotations in raw view, same root cause as identical quotes; old cap no longer evicts.",
      "required_action": "Force new-selection eviction and preserve raw tg: identity assertion; no RFL."
    },
    {
      "test": "test_multi_round_tools_fallback_last_describes_adapted_body",
      "classification": "OLD_FLOOR_EXPECTATION",
      "result": "FAIL: final_rows=[]; fallback selection budget=1 (7000 fallback - 91 fixed_p0 - 6908 tool schema tokens); old allocate_budget floors kept 20 rows, new allocate_selection keeps only current.",
      "required_action": "Correctly update the test: use a fallback budget that leaves room for at least one context row and prove the adapted body, or assert explicit overflow/current-only and counts; if the product should retain context, fix the fallback budget. Do not call this RFL."
    }
  ],
  "blockers": [
    {
      "id": "URC2B-R1-01",
      "severity": "High",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "mandatory inspector suite is red; 6 failures are candidate-caused and not corrected",
      "where": "tests/test_ur_f_inspector_step1.py (contract TEST-LIFECYCLE owner=UR-F)",
      "expected": "candidate keeps the mandatory inspector contract green or updates its scenarios to the new single-allocator semantics with discriminating assertions",
      "actual": "base 22f699016: 59 passed; candidate f4482d881: 53 passed / 6 failed. Five failures are old thread-cap/header-cut/quote expectations; one is the old fallback floor (final_rows=[] vs old 20). No test scenario was updated for the new selection; only _degrade_allocator was patched.",
      "impact": "mandatory inspector/telemetry gate is not green; quote/count/fallback evidence is stale and cannot support row binding or release",
      "repro": "python -m pytest tests/test_ur_f_inspector_step1.py -q -p no:cacheprovider -> 6 failed, 53 passed; base worktree at 22f699016 -> 59 passed",
      "fix": "Update the five old scenarios to force real allocate_selection pressure (lower budget/window or longer data) and assert whole-fragment drop/counters/quote attribution; update the fallback-tools scenario with a budget that leaves context or with explicit overflow/current-only proof. If the fallback product behavior is wrong, fix it. Do not leave these as URC2B-RFL-01/RFL handwave.",
      "disposition": "block release/row binding"
    },
    {
      "id": "URC2B-R1-02",
      "severity": "High",
      "class": "IN_SCOPE",
      "status": "OPEN",
      "title": "fallback recompose failure sends the primary payload as-is",
      "where": "services/direct_chat_service.py:13185-13195 _fallback_factory except branch; evidence ur-c-2b-2026-11-24.md section 3",
      "expected": "fallback model with smaller window gets an honest selection/overflow/capacity result; A2 section 3.6 explicitly forbids sending the primary payload as-is",
      "actual": "on any exception in the fallback allocate/materialize path, _adapt logs 'primary payload SENT AS-IS' and returns incoming plus the primary prepared payload; independent probe: adapted messages == incoming primary body, prepared is primary, policy_mode=dynamic.",
      "impact": "fallback may receive an oversized primary payload and the trace claims primary, not fallback; the A2 fail-open/capacity contract is violated",
      "repro": "build live primary+fallback, get out_fallback.adapter_factory, patch _composer.allocate_selection to raise, call factory(None)(incoming) -> adapted_messages == incoming, prepared is primary, log primary SENT AS-IS",
      "fix": "On fallback failure return an honest degraded/capacity prepared result (fallback=True, degraded=True, explicit overflow) or a bounded safe payload, not incoming primary; add a test for the failure path; do not use old ASAP-3.1 primary-as-is behavior.",
      "disposition": "block release"
    }
  ],
  "nonblocking_findings": [
    {
      "id": "URC2B-NB-01",
      "severity": "Medium",
      "status": "OPEN_NONBLOCKING",
      "where": "tests/test_ur_c_2_live_wiring.py::test_memory_leg_uses_addressee_and_reply_parent_once",
      "expected": "actual memory leg retrieves an old addressed branch and places its content in the selection/payload",
      "actual": "the test uses FakeDB without search_messages_fts/search_graph_facts_fts and asserts only request fields and one call; no old branch content/address is proven",
      "disposition": "UR-09.1 remains PARTIAL/URC2-RFL-01; 2b must add a real retrieval-result test or keep the RFL"
    },
    {
      "id": "URC2B-NB-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "plans/features/unified-reply/requirements-map.json",
      "expected": "rows reflect REVIEW/VERIFIED and candidate evidence",
      "actual": "rows remain PENDING; no map edit was made by the candidate",
      "disposition": "PM owns the map/status update"
    },
    {
      "id": "URC2B-NB-03",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_chat_service.py:4861 _build_l2_selection_candidates",
      "expected": "live source order and projection dedup are explicit",
      "actual": "producer expects real current->root chain and materializer expects chronological root=0 chain_order; both are documented and tested, but 2b callers must preserve them",
      "disposition": "keep as 2b integration invariant"
    },
    {
      "id": "URC2B-NB-04",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_context_composer.py:2010 fragment_from_fact_row",
      "expected": "RAG user facts primary and inference/graph background",
      "actual": "producer defaults every fact to AUTHORITY_BACKGROUND; authority parameter exists, but live source classification is not tested",
      "disposition": "2b must classify by origin or keep background as a documented limitation"
    }
  ],
  "tests": {
    "live_wiring": "7 passed: python -m pytest tests/test_ur_c_2_live_wiring.py -q -p no:cacheprovider",
    "affected_context": "327 passed: six affected context files + test_ur_context_selection + test_ur_bot_output_history",
    "ur_b_d_e_asap7": "89 passed",
    "direct_chat": "161 passed",
    "history_isolation": "21 passed",
    "inspector": "53 passed / 6 failed: python -m pytest tests/test_ur_f_inspector_step1.py -q -p no:cacheprovider",
    "inspector_base": "59 passed at 22f699016 in a clean detached worktree",
    "py_compile": "exit 0",
    "diff_check": "git diff --check 22f699016..f4482d881 exit 0"
  },
  "rows": {
    "UR-09.1": "PARTIAL (URC2-RFL-01)",
    "UR-09.2": "REVIEW",
    "UR-09.6": "PARTIAL",
    "UR-09.7": "REVIEW",
    "UR-11.6": "PARTIAL",
    "UR-BAN-04": "PARTIAL"
  },
  "rows_verified": false,
  "whole_ur_c": false,
  "pm_bind": false,
  "ready_for_release": false,
  "rfl": [
    "URC2-RFL-01 remains for UR-09.1: the live memory leg request/call is wired, but an actual old addressed branch was not proven; FakeDB cannot exercise retrieval.",
    "URC2-RFL-02 is not opened by the one-allocator success path: live spy shows build=1/allocate=1/allocate_budget=0; the 6 inspector failures and fallback failure must be fixed before any release claim.",
    "URC2B-R1-01/02 must be fixed; the five old inspector scenarios must receive correct new-selection tests, not RFL; the fallback-tools budget/floor scenario must be updated or the product fixed.",
    "No whole UR-C; rows remain REVIEW/PARTIAL and no VERIFIED/binding.",
    "No deploy/SSH/LLM/live production trace; no owner QA is requested or assigned."
  ],
  "next_action": "Fix URC2B-R1-02 (no primary-as-is fallback failure), then update/repair all six inspector scenarios under the single-allocator contract with discriminating assertions; re-run 7/327/89/161/21 and the full inspector suite. Keep rows REVIEW/PARTIAL; no VERIFIED, no PM binding, no release/deploy until re-review.",
  "proof_limitations": [
    "Read-only review in the candidate worktree; no deploy/SSH/LLM/live production trace.",
    "Runtime proof is local pytest and local probes; the inspector failures are real test outcomes, not inferred.",
    "No owner QA is requested or assigned."
  ]
}
```
## 1. Кандидат и scope

- Проверен tip **`f4482d881`**, база **`22f699016`** (2a approved), ветка `fix/ur-c-2-context-selection`; worktree чистый.
- Diff 6 файлов: evidence, `direct_chat_service.py`, `direct_context_composer.py`, три test-файла. Нет `direct_l1.py`, `mca_retrieval_context.py`, `bot_output_ledger.py`, `database.py`, DDL/ACL/UI/embedding/param_catalog.
- Live switch включён в composer-ветке `_build_user_content` -> `_compose_user_content(live_selection=True)`; старый блочный allocation остаётся fail-open.

## 2. Live-контракт: что подтверждено

- Один `build_context_selection` + один `allocate_selection` на live success; `allocate_budget=0`; spy-тест 7 passed.
- fixed P0 вычитается один раз: `selection_budget == budget - fixed_p0_tokens`; fixed blocks добавляются в payload отдельно.
- memory leg: один `build_memory_request` + один `collect_memory_fragments`; передаются addressee_uid, reply_parent_uid/text, trigger_ref. Но FakeDB без retrieval-каналов: фактическая старая ветка/адресный результат не доказаны.
- fail-open только на исключении: `test_selection_exception...` видит allocate_budget только после падения allocate_selection, `degraded=True`, `policy_mode=legacy_fail_open`.
- `graph_rag_context_max_chars` снят с live-selection (`selection_mode=True`); thread `truncate=False`; safety caps не тронуты.
- `CANONICAL_ORDER` и materializer: branch/episode/supplement/rag/global/thread/fixed/current; part-aware current/reply-parent overflow; history_supplement.
- Fallback normal path: full selection reused; build=1, select=2, memory=1, allocate_budget=0.

## 3. Шесть inspector-падений: классификация

`tests/test_ur_f_inspector_step1.py`: **53 passed / 6 failed**; на базе `22f699016` в отдельном worktree - **59 passed**. Падения вызваны новым live-путём, но не все являются продуктовыми регрессиями:

| Тест | Класс | Факт |
|---|---|---|
| `test_thread_compressed_by_allocator_counts_only_rows_in_request` | старая блочная экспектация | `rows_in_request=43`, ветка не сжалась: старый `CHAT_THREAD_MAX_TOKENS` больше не владелец, бюджет 16384 вмещает всё. |
| `test_evicted_quoted_thread_line_reports_no_delivery` | старая блочная экспектация | предусловие: `tg:740` остался, потому что старого сжатия нет. |
| `test_identical_quotes_credit_only_the_surviving_item` | старая блочная экспектация | 2 аннотации, потому что обе цитирующие строки остались. |
| `test_quote_on_cut_header_line_still_reports_delivery` | старая блочная экспектация | header не срезан: old thread truncation исчезла. |
| `test_raw_view_keeps_identity_attribution` | старая блочная экспектация | те же 2 аннотации в raw view. |
| `test_multi_round_tools_fallback_last_describes_adapted_body` | старая floor-экспектация | `final_rows=[]`: fallback selection budget=1 (7000 - 91 fixed - 6908 tools); старый `allocate_budget` держал 20 строк полом, новый `allocate_selection` оставляет current. |

**Вывод:** пять падений - не доказательство продуктовой регрессии, но это обязательные сценарии инспектора; их нельзя парковать как RFL. Их нужно переписать под single-allocator: снизить бюджет/окно или удлинить данные, чтобы реально вызвать `allocate_selection` pressure, и проверить whole-fragment drop/счётчики/цитаты. Шестое падение - старая floor-экспектация; корректный тест должен либо дать fallback-бюджет с местом для контекста и проверить adapted body, либо явно проверять overflow/current-only; если продукт должен сохранять контекст, исправляется бюджетирование, а не тест.

## 4. Блокеры

### URC2B-R1-01 - обязательный inspector suite красный

Base 59 passed, candidate 53/6. Шесть сценариев не обновлены; изменён только `_degrade_allocator` (добавлен monkeypatch `allocate_selection`). Это не «старый baseline», а mandatory TEST-LIFECYCLE owner=UR-F. Оставлять 6 failed как URC2B-RFL-01 нельзя; нужны корректные тесты/фиксы и зелёный suite.

### URC2B-R1-02 - fallback failure отправляет primary payload as-is

`_fallback_factory` except-branch (`direct_chat_service.py:13185-13195`) логирует `primary payload SENT AS-IS` и возвращает `incoming` + primary prepared. Независимый probe: adapted messages совпадают с incoming primary body, prepared is primary, `policy_mode=dynamic`. A2 section 3.6 требует честный overflow/capacity, не отправку primary на меньшую fallback-модель. Это реальный контрактный дефект; нужен degraded/capacity prepared или bounded safe payload + тест failure path.

Дополнительно: зелёный `test_fallback_end_to_end_describes_adapted_body` (входит в 53 passed) всё ещё кодирует старое «adapter failure -> primary body». Это не доказательство нового контракта; тест должен быть обновлён вместе с URC2B-R1-02 и не может оставаться зелёным как подтверждение A2.

## 5. Rows / PM bind

- `UR-09.1` - **PARTIAL + URC2-RFL-01**: request/one-call wired, но реальная старая ветка/адрес не доказаны (FakeDB без search). VERIFIED невозможен.
- `UR-09.2` - **REVIEW**: one build/one allocate/allocate_budget=0 live proof; не VERIFIED, пока inspector/fallback блокеры открыты.
- `UR-09.7` - **REVIEW**: summary live test в 53 passed; row-level proof есть, binding не выполнять до фиксов.
- `UR-09.6` - **PARTIAL**: tier metadata/2a unit есть, live tier-order acceptance нет.
- `UR-11.6` - **PARTIAL**: part-aware current/reply overflow есть; live correction/tight-budget acceptance нет.
- `UR-BAN-04` - **PARTIAL**: fact background/tier test есть; полная live authority matrix (bot supporting/summary/graph/user primary) не доказана.
- VERIFIED нет; whole UR-C нет; **PM bind не выполнять** (`pm_bind=false`) до закрытия R1-01/R1-02; `URC2-RFL-01` остаётся для 09.1, `URC2-RFL-02` не открыт live success path (spy), но release не готов.

## 6. RFL / ограничения

- `URC2-RFL-01`: memory leg с адресом/reply-parent wired, но реальный retrieval-content не доказан.
- `URC2-RFL-02`: один allocator на live success подтверждён; второй владелец не появился; это не отменяет inspector/fallback фиксы.
- 2b integration invariants: producer принимает real current->root chain; materializer - chronological root=0 chain_order; source_index для ChainItem/row/fact tuple/ledger; fixed P0/blocks.
- Нет deploy/SSH/LLM/прод; owner QA не требуется и не назначался; новых gate/порогов/промпт-ослаблений нет.