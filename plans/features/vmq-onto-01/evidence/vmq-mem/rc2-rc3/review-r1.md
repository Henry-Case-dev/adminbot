# VMQ-MEM-RC2+RC3 (D3+D2) - независимое ревью кандидата 3d33b15f9

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC2+RC3 (D3+D2)",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "3d33b15f912585b75f66f10eed29d6a69f1fc406",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "candidate_tree": "5fa2913db466d42f4f01abcc5d03e30085ecbfd4",
  "base_tree": "caf6ae38641a82d289424b40cdc4dc539225b71c",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "diff_hash": "3030400e68415b2e94276e7db39992005acb5a2c",
  "scope": {
    "product_files": [
      "services/mca_retrieval_context.py",
      "services/direct_chat_service.py",
      "services/database.py"
    ],
    "tests": [
      "tests/test_vmq_mem_rc2_message_rank.py",
      "tests/test_vmq_mem_rc3_period_slots.py"
    ],
    "rc1_or_mca_episodes_changed": false,
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "map_or_progress_touched": false
  },
  "rc2": {
    "old_time_order": "60823 absent in top8; 2556.5 ms independent run (committed 2502.3 ms); December 2025 messages selected",
    "new_rank_window": "60823 position 2; top8/top16 true; years 2025 only; 101.9/105.5/102.6 ms independent runs (committed 99.7/99.8/101.7 ms)",
    "december_not_displace": true,
    "years_2024_2026_excluded": true,
    "narrow_content_match": true,
    "build_old_episodes_rank": true,
    "broad_order_time": false,
    "bounded_sampling": "4 time chunks x candidate_cap=max(64, fetch_k*8), 128 in observed top_k=16 path; final order rank; full-year rank scan not performed; honest sampling documented"
  },
  "rc3": {
    "explicit_2025": "12 rows; years 2025:12; base_out_of_year_dropped 10; base_out_of_year_candidates 10; breadth_cap 10; period_message_candidates 12; fact_only_consumer",
    "current_state": "12 rows; years 2026:12; breadth_cap 2; period_message_candidates 16; no period fill",
    "capacity_not_year_quota": true,
    "message_candidates_accounted": true,
    "honest_fallback_preserved": true,
    "threshold_weakened": false,
    "target_60823": "delivered as message-anchor via RC2 <Old_Episode>; not a graph_fact in RC3 fact block (RC-D1)"
  },
  "tests": {
    "focused": "4 passed (2 RC2 + 2 RC3)",
    "suite": "408 passed (11 files); 7 leaked aiosqlite connections warning; pytest result 408 passed",
    "py_compile": 0,
    "diff_check": 0,
    "snapshot": "read-only snapshot-2.58.225.db sha256 b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "red_green": "new tests are additive; targeted mutation RED below; GREEN on candidate 4/4 and 408/408"
  },
  "mutations": {
    "method": "disposable detached worktree at 3d33b15f9; candidate worktree untouched; worktree removed after checks",
    "M1": "disable lexical_window_rank branch -> 2 RC2 tests failed (old December block, target absent)",
    "M2": "disable RC3 base year filter -> explicit test failed (base target rows 1001/1002 missing; out-of-year base not filtered)",
    "M3": "disable explicit capacity branch -> explicit test failed (4 rows instead of 10; 2 period rows from old limit//5 slot)",
    "M4": "zero period_message_candidates -> explicit test failed (0 vs 2)",
    "M5": "disable _build_old_episodes rank flag -> RC2 block test failed (December block, target absent)"
  },
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc2_rc3_bindable": true,
  "rc2_rc3_bound": false,
  "b_closure": false,
  "d_closure": false,
  "whole_vmq_verified": false,
  "nonblocking_findings": [
    {
      "id": "RC23-NB-01",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_chat_service.py: base_year_fallback",
      "expected": "base_year_fallback=0 when period target rows replace an empty base",
      "actual": "Case B: base 10x2026, period 10x2025, explicit 2025, auto -> delivered rows 10x2025 (correct), but base_year_fallback=1 remains",
      "impact": "telemetry only; delivered rows and capacity are correct",
      "disposition": "backlog/follow-up; not a release blocker"
    },
    {
      "id": "RC23-NB-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "services/direct_chat_service.py: _build_old_episodes history_sample override",
      "expected": "sample edges replace the year window; rank flag and year_window_order should be cleared or explicitly documented",
      "actual": "lexical_window_rank=True and year_window_order='rank' remain after year_window is popped; rank/narrow match applies within sample edges",
      "impact": "potential telemetry/semantic inconsistency for P0-HA sample + explicit year; no second search",
      "disposition": "follow-up/backlog; not a release blocker"
    },
    {
      "id": "RC23-NB-03",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "evidence/vmq-mem/rc2-rc3/implementation.md",
      "expected": "latency consistent with rc3-snapshot.json",
      "actual": "implementation.md says 1434 ms; rc3-snapshot.json says 1543.6 ms",
      "impact": "documentation only",
      "disposition": "backlog"
    }
  ],
  "rfl": [
    "vector leg unavailable (compat_not_proven); RC2 uses message FTS/rank, RC3 uses existing FTS fallback; full KNN path not certified",
    "L1 memory_scope/response_act and Writer/Telegram not observed",
    "snapshot 2.58.225 < deployed 2.58.238 and 2.58.230 embeddings fix; final fresh snapshot needed",
    "RC2 candidate_cap=128 per quarter is bounded sampling; older content matches in a dense quarter may be sampled out; full-year rank not performed (contract permits honest sampling)",
    "operative early return bypasses the explicit-year base filter; policy semantics not exercised",
    "search_messages_fts_ranked_window returns [] on exception; message channel degrades to empty, no time-order fallback",
    "B/D rows remain REVIEW; RC1/B2/RC7/legacy bridge separate; no B/D closure and no whole-VMQ",
    "production Writer block latency not measured; RC2 local p50 ~100 ms",
    "7 leaked aiosqlite connections warning in suite; test hygiene, not a test failure"
  ],
  "next_action": "PM may bind RC2+RC3 as increment evidence; VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED, no B/D closure, no whole-VMQ. Reviewer does not edit map."
}
```

## 1. Scope / lineage

- Candidate `3d33b15f912585b75f66f10eed29d6a69f1fc406` (tree `5fa2913db466d42f4f01abcc5d03e30085ecbfd4`), base `b81ec52aa4834896c8e901269e69058612ae81bf` (2.58.238, tree `caf6ae38641a82d289424b40cdc4dc539225b71c`), branch `fix/vmq-mem-rc2-rc3`.
- Diff `b81ec52aa..3d33b15f9`: `services/mca_retrieval_context.py` +168/-8, `services/direct_chat_service.py` +106/-7, `services/database.py` +47; tests `+109` and `+129`; evidence. No `services/mca_episodes.py`, no RC1 changes, no DDL/ACL/UI/embedding, no map/progress/workflow edits.
- `candidate.diff` added/deleted line multisets exactly match the actual five-file diff (559 added / 15 removed); file is a compact-context rendering, not stale.
- Candidate worktree clean; no code/test edits by Reviewer.

## 2. RC2 (D3) - explicit-year message rank

- `RetrievalRequest.lexical_window_rank: bool = False` is additive; default keeps the old `order="time"` path byte-identical for other callers.
- `_build_old_episodes` sets `lexical_time_window=True, lexical_window_rank=True` only when `period_intent.is_explicit_year` and `year_time_bounds` exists; `stats["year_window_order"]="rank"`.
- `retrieve` uses `_explicit_year_message_match`: year tokens, year words and stopwords are removed; content stems require at least two co-occurring stems (OR of AND pairs). No topic dictionary.
- `_ranked_message_rows` splits the year into 4 bounded chunks, calls `DatabaseService.search_messages_fts_ranked_window` with `candidate_cap=max(64, fetch_k*8)` per chunk (128 in the observed top_k=16 path), dedupes and sorts by FTS `rank` (ascending; FTS5 rank is negative/better first), then returns top `fetch_k*2`.
- `database.search_messages_fts_ranked_window`: bounded time-index candidate cap inside the year window, then FTS `rank` only for candidate rowids; no full rank scan. Errors return `[]` with a warning.
- Independent snapshot run: old `order="time"` 2556.5 ms, 60823 absent, December 2025 messages selected; new rank 101.9/105.5/102.6 ms, 60823 position 2, top8/top16 true, years 2025 only. Committed JSON values 2502.3 ms / 99.7/99.8/101.7 ms differ only by normal latency variance; IDs/positions match.
- Unit tests: old path target absent and December selected; new path target top8, 2024/2026 absent, December absent; `_build_old_episodes` block contains the target and reports `year_window_order="rank"`.
- Mutation M1 (disable rank branch) and M5 (disable caller flag) both fail the RC2 tests as expected; mutation evidence is in a disposable worktree, candidate untouched.

## 3. RC3 (D2) - explicit-year base and capacity

- `period_intent` is computed once in `_rag_unified_rows` with the effective `memory_scope` and `plan_act`; the base filter and period fill use the same object.
- For explicit year, base rows are filtered by `_rag_row_year(row)` before append; if target rows exist, out-of-year and unknown-year rows are dropped. If no target exists in base or period, the existing honest missing-information fallback returns the prior base and marks `base_year_fallback=1`.
- Explicit-year capacity: `period_slots = limit - len(base_target_rows)` (or `limit` for fallback check), not `limit//_RAG_PERIOD_SLOT_DIV` and not a year quota. The global `_RAG_PERIOD_SLOT_DIV` is unchanged for other paths. If base target rows already fill the limit, the code returns without a period call.
- Message candidates from the period call are counted in `period_message_candidates` with `fact_only_consumer` reason and `_used=0`; they are not silently discarded. Explicit-year profile append is disabled; current-state leg is not started for explicit year.
- Independent snapshot: explicit 2025 -> 12 rows, 2025:12, base_out_of_year_dropped 10/10, breadth_cap 10, period_message_candidates 12, fact_only_consumer; current-state -> 12 rows, 2026:12, breadth_cap 2, period_message_candidates 16, no period fill. Committed JSON values match; the explicit JSON latency is 1543.6 ms (implementation.md's 1434 ms is the NB-03 documentation mismatch).
- Unit tests: explicit test -> 10 rows, 2 base + 8 period, all 2025, breadth_cap 8, base_out_of_year_dropped 2, message candidates 2, explicit intent passed to period; current-state test -> 10 rows 2026, breadth_allowed 0, no period fill.
- Mutations M2 (disable base filter), M3 (disable explicit capacity), M4 (zero message counter) all fail the RC3 tests as expected.
- Synthetic edge checks: base 10x2025 -> 10 target rows, no period call; base 10x2026 + period 10x2025 -> 10 target rows, 0 out-of-year; no target anywhere -> 10x2026 fallback with `base_year_fallback=1` (documented S7 fallback). The no-target fallback is the only path that delivers out-of-year rows; the contract's 0-out-of-year acceptance is met when target material exists, and the fallback is explicitly marked.

## 4. Tests / checks / evidence

```powershell
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-mem-rc2-rc3-934db33e18ae-9054ee41
python -m pytest tests/test_vmq_mem_rc2_message_rank.py tests/test_vmq_mem_rc3_period_slots.py -q
python -m pytest tests/test_vmq_mem_rc2_message_rank.py tests/test_vmq_mem_rc3_period_slots.py tests/test_mca07_retrieval_context_round1027.py tests/test_mca05_episodes_stories_round1027.py tests/test_mem_time_natural_scenarios.py tests/test_mem_time_policy.py tests/test_memory_unified_retrieval.py tests/test_vmq_m1_episode_contract.py tests/test_p0_old_lore_quarantine.py tests/test_direct_chat.py tests/test_history_isolation.py -q
python -m py_compile services/mca_retrieval_context.py services/direct_chat_service.py services/database.py tests/test_vmq_mem_rc2_message_rank.py tests/test_vmq_mem_rc3_period_slots.py
git diff --check b81ec52aa..3d33b15f9
```

- Focused: 4 passed. Affected/suite: 408 passed in 40.38 s; pytest also emitted `WARNING: closed 7 leaked aiosqlite connection(s)`. PowerShell surfaced the stderr warning as a non-zero shell exit, but pytest's result is 408 passed; no test failure.
- `py_compile` exit 0; `git diff --check` exit 0.
- Snapshot probes were reproduced read-only; `snapshot-2.58.225.db` sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7`. Probe outputs: RC2 old target absent / new position 2; RC3 explicit 12x2025, current 12x2026; counters match committed JSON. Latency values vary by run.
- Mutation checks used a disposable detached worktree at the candidate; all five mutations produced the expected failures; the worktree was removed and `unit-close` reported `cleanup_complete=true`. The candidate worktree remained clean.

## 5. Evidence hashes

| File | Size | sha256 |
|---|---:|---|
| `services/mca_retrieval_context.py` | 223526 | `2856155699dd5e74ef0f3573abadfb07326cc350b17f2bd0ba8bdc5c8c9e2015` |
| `services/direct_chat_service.py` | 1189705 | `8e2ce3e9630e97b2694c48c838233c0c62f293c3b45edbde78a1509acf700df3` |
| `services/database.py` | 786429 | `be325edec40c8404cec4d0c904da52e2216f74093db8247e1cf207d79b6dcc57` |
| `tests/test_vmq_mem_rc2_message_rank.py` | 4068 | `1b15a1ee1296015b2eaeff80d1cbda53f284710527e497193724fed096a87923` |
| `tests/test_vmq_mem_rc3_period_slots.py` | 4915 | `aa984b0999a52c833e2b875aaa4083624c131e5cffb1fed9e7eee89df2b64115` |
| `evidence/.../implementation.md` | 7263 | `467c10dd5c2d6fed3076a9476dd5d126e1d292777ba6512b27d419829dabf80b` |
| `evidence/.../rc2-snapshot.json` | 1965 | `7d577f8ef31e283ddefc71ebe73461fcde1e37c24d6dd2d5f49c12f3732a973a` |
| `evidence/.../rc3-snapshot.json` | 1999 | `ed569d8ff232df26021e718f497f9ef1639b02b5da518032b1afb88ebd7e187b` |
| `evidence/.../rc2_probe.py` | 3876 | `6a403f7de6c03dc81536f0b6031e84d5c508de10a0b561e090172bc3113fd4b1` |
| `evidence/.../rc3_probe.py` | 4668 | `f87fbfaf8909dbbef691372f0830815859193ddcdb7d2c175bb601e46b64c2f6` |
| `evidence/.../tests.txt` | 876 | `99b0cb1b9b2073ed4ca49927c10f3013d716156e4bcb8031f96100f8d7feaae9` |
| `evidence/.../candidate.diff` | 29925 | `83ff3116785f665317e0667be36c6bcc561aa36086676465fef44fe982e9c00b` |

## 6. Verdict / bind / RFL

- **Verdict: `APPROVED_FOR_RELEASE_PREPARATION`.** No IN_SCOPE or CRITICAL blocker found. RC2 and RC3 acceptance facts are met on the candidate and snapshot; the nonblocking findings above do not change delivered rows or capacity.
- **RC2/RC3 are bindable as increment evidence.** `rc2_rc3_bound=false` is a PM action; Reviewer does not edit the map. `VMQ-MEM-02/03/04` remain **REVIEW**; no VERIFIED, no B closure, no D closure, no whole-VMQ.
- **RFL:** vector leg unavailable; L1/Writer/Telegram not observed; snapshot 2.58.225 vs deployed 2.58.238; production latency not measured; candidate-cap sampling can omit older content matches in a dense quarter; operative early return bypasses the explicit-year filter; ranked helper returns empty on error; B/D rows remain REVIEW; 7 leaked aiosqlite connections warning.
- The no-target S7 fallback is the documented exception to 0-out-of-year: it returns the prior base and marks `base_year_fallback=1`; the contract's D-block acceptance (target exists) is met. This is not a hidden 2026-dominated delivery.