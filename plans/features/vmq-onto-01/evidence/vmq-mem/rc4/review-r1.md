# VMQ-MEM-RC4 (A2+D4) - независимое ревью кандидата 5015c5555

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC4 (A2+D4)",
  "verdict": "NEEDS_FIXES",
  "candidate": "5015c5555c2732566baff95de9341a0554a31145",
  "base": "3d33b15f912585b75f66f10eed29d6a69f1fc406",
  "candidate_tree": "c47aed16c899c983741226ceab1638aeab5a682c",
  "base_tree": "5fa2913db466d42f4f01abcc5d03e30085ecbfd4",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "diff_hash": "52a695e351f87adbd4a13b9b2568c9a00f98f730",
  "scope": {
    "product_files": [
      "services/text_morphology.py",
      "services/mca_retrieval_context.py",
      "services/summary_memory.py"
    ],
    "tests": [
      "tests/test_vmq_mem_rc4_short_stem.py",
      "tests/test_vmq_mem_slice_d.py"
    ],
    "evidence": "evidence/vmq-mem/rc4/*",
    "rc1_rc2_rc3_product_rewrite": false,
    "mca_episodes_changed": false,
    "database_or_direct_chat_changed": false,
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "map_or_progress_touched": false
  },
  "a2": {
    "short_stem_additive": true,
    "global_stem_word_or_min4_changed": false,
    "one_normalization": true,
    "period_min_shared_stems": 2,
    "soft_fallback_condition_code_changed": false,
    "shizah_total": {"old": 2, "new": 103},
    "shared_ge_2": {"32": {"old": 1, "new": 4}, "64": {"old": 1, "new": 5}},
    "accepted": {"2024": 1, "2026": 3},
    "e_control_year_chat": "empty (no год/чат short stem)",
    "e_control_common_stopwords": "FAIL: как/для/что/мен are included by non-explicit period_subject_stems",
    "effective_threshold": "2 numeric, but common stopword stems can supply the second shared stem"
  },
  "d4": {
    "removed_from_explicit_content_fts": ["2025", "году", "year words", "service prepositions"],
    "content_tokens_kept": ["известно", "конфликте", "корсара", "олей"],
    "explicit_candidates": 32,
    "explicit_years": {"2025": 32},
    "has_2024": false,
    "has_2026": false,
    "current_state_no_year": "green in 698 suite; S7 green",
    "status": "PASS_AS_TESTED"
  },
  "contract_4_5_vs_5_7": {
    "decision": "ACCEPT_4_5_ONE_NORMALIZATION",
    "reason": "5/7 would count normal and short variants of the same word twice and make one word pass threshold 2; 4/5 is the stronger invariant",
    "candidate_note": "4/5 is the right direction for the A1 probe, but the current implementation also adds common 3-char stopwords, creating a different threshold bypass; fix required, then re-measure 4/5"
  },
  "tests": {
    "focused_rc4": "5 passed",
    "affected_rc4_slice_d": "46 passed",
    "suite": "698 passed (18 files); 25 leaked aiosqlite connections warning; pytest result 698 passed",
    "py_compile": 0,
    "diff_check": 0,
    "probe": "re-run exact match with committed rc4-snapshot.json",
    "snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "mutations": {
      "M1_disable_short_stem": "1 rc4 test failed as expected",
      "M2_disable_explicit_year_filter": "1 rc4 test failed as expected"
    }
  },
  "blocking_findings": [
    {
      "id": "RC4-R1-01",
      "severity": "High",
      "scope": "IN_SCOPE",
      "status": "OPEN",
      "where": [
        "services/mca_retrieval_context.py:713-751 period_subject_stems/period_subject_shared",
        "services/mca_retrieval_context.py:818-945 select_period_rows",
        "services/text_morphology.py:64-88 short_stem_word",
        "services/mca_retrieval_context.py:3398+ _MESSAGE_WINDOW_STOPWORDS"
      ],
      "expected": "The 3-char short variant is used only for content tokens; prepositions/pronouns/stopwords keep the old normalization or are excluded; threshold 2 and soft fallback are not bypassed; E-control has no new common-word noise.",
      "actual": "Non-explicit period_subject_stems applies short_stem_word to every token. short_stem_word('как'/'для'/'что'/'меня') returns 'как'/'для'/'что'/'мен', and _MESSAGE_WINDOW_STOPWORDS is applied only when explicit_year=True. A different-subject fact can therefore share two or three common stems and pass strict subject selection.",
      "reproduction": "Historical query 'что было для меня?' with fact 1 'что было для меня и работа' and fact 2 'что было для тебя'. Base 3d33b15f9 old stems {было, меня}; select_period_rows accepted [1], strict=1, soft=0, dropped=1 (fact 2 rejected). Candidate new stems {был, для, мен, что}; accepted [1, 2], strict=2, soft=0, dropped=0 (fact 2 newly accepted as strict). The full _rag_unified_rows path also delivered the unrelated fact when it was the only period candidate.",
      "impact": "Unrelated historical facts about another subject can be delivered as strict matches; threshold 2 is effectively bypassed; affects select_period_rows, period ranking and episode vector-leg subject checks through the shared function.",
      "contract_ref": "contract 08851280e section 5.1: only 3-char content-token; year words and prepositions forbidden; threshold 2/soft fallback unchanged; E-control without new noise",
      "test_gap": "The E-control test checks only год/чат, not как/для/что/меня; no different-subject rejection test.",
      "fix_required": "Do not apply short_stem_word to _MESSAGE_WINDOW_STOPWORDS (or otherwise enforce content-token eligibility before short normalization, preserving old >=4 behavior where appropriate); add regression tests for common stopwords and a different-subject fact; re-run the A2 snapshot and whole suite."
    }
  ],
  "nonblocking_findings": [
    {
      "id": "RC4-NB-01",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "evidence/vmq-mem/rc4/rc4_probe.py _dist old baseline",
      "expected": "Old baseline uses old fact normalization for old query stems",
      "actual": "Old query stems are paired with new fact normalization; old pool64 shared distribution is 0:2/1:61 vs independent old 0:1/1:62; shared_ge_2 remains 1 in both, so 4/5 conclusion is unaffected",
      "disposition": "re-measure after fix; evidence accuracy, not a release blocker"
    },
    {
      "id": "RC4-NB-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "test suite",
      "expected": "no leaked connections",
      "actual": "WARNING: closed 25 leaked aiosqlite connection(s); pytest still 698 passed",
      "disposition": "test hygiene backlog"
    }
  ],
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc4_closed": false,
  "rc4_bindable": false,
  "rc4_bound": false,
  "b_closure": false,
  "d_closure": false,
  "whole_vmq_verified": false,
  "rfl": [
    "vector leg unavailable; probes/RC2/RC3 FTS fallback only",
    "L1 memory_scope/response_act and Writer/Telegram not observed",
    "snapshot 2.58.225 < deployed 2.58.238 and 2.58.230 embeddings fix",
    "A2 shared counts are pool-dependent; 4/5 one-normalization is accepted, 5/7 naive double-count is not",
    "common 3-char stopword contamination is the RC4-R1-01 blocker, not a 4/5-vs-5/7 acceptance argument",
    "D4 explicit fact block still has no graph_fact 60823; message anchor is RC2 <Old_Episode>",
    "VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED; RC5/RC6/RC7 separate"
  ],
  "next_action": "Builder fixes RC4-R1-01 in period_subject_stems (content-token gate; no short variants for stopwords/prepositions) and adds tests; Reviewer re-reviews the exact correction. PM does not bind RC4 until then. Rows remain REVIEW; no VERIFIED, no B/D closure, no whole-VMQ."
}
```

## 1. Scope / lineage

- Candidate `5015c5555c2732566baff95de9341a0554a31145` (tree `c47aed16c899c983741226ceab1638aeab5a682c`), base `3d33b15f912585b75f66f10eed29d6a69f1fc406` (RC2+RC3 approved, tree `5fa2913db466d42f4f01abcc5d03e30085ecbfd4`), branch `fix/vmq-mem-rc4`.
- Product diff: `services/text_morphology.py` +27; `services/mca_retrieval_context.py` +64/-27; `services/summary_memory.py` +9/-2; tests +112 and +10/-8; evidence. No `mca_episodes.py`, `database.py`, `direct_chat_service.py`, DDL/ACL/UI/embedding, new store, map/progress edits.
- `candidate.diff` added/deleted line multisets exactly match the actual five-file product/test diff (222 added / 37 removed); compact-context rendering, not stale.
- Candidate worktree clean; Reviewer did not edit candidate product/tests.

## 2. A2 short stem - facts and blocker

- `short_stem_word` is additive; global `stem_word`/min-stem 4 unchanged. `шизах`/`шизы` -> `шиз`; `год`/`чат` short stems blocked; `2025`/`годы`/`году`/`чата` do not produce `год`/`чат`.
- `period_subject_stems` uses one alternative normalization (`short or stem_word`), so one word cannot count as two stems. `PERIOD_MIN_SHARED_STEMS=2` and the `lexical_strict_passed == 0` soft-fallback condition are unchanged in code.
- Snapshot: `шизах` matching facts 2 -> 103; shared>=2 pool32 1 -> 4, pool64 1 -> 5; accepted under historical 2024:1 + 2026:3; 2024 remains, 2026 does not replace it. Independent re-run matched the committed `rc4-snapshot.json` exactly.
- **Blocker RC4-R1-01:** non-explicit `period_subject_stems` applies short stems to common 3-char stopwords/prepositions. `_MESSAGE_WINDOW_STOPWORDS` is applied only when `explicit_year=True`. The helper returns `как`, `для`, `что`, `мен`; different-subject facts can share them. Reproduction on the same code: query `что было для меня?`, fact 1 `что было для меня и работа`, fact 2 `что было для тебя`. Base `3d33b15f9` old stems `{было, меня}`: accepted `[1]`, strict 1, soft 0, dropped 1. Candidate new stems `{был, для, мен, что}`: accepted `[1, 2]`, strict 2, soft 0, dropped 0. The unrelated fact 2 becomes a strict match; the full `_rag_unified_rows` path also delivered it when it was the only period candidate.
- This is not a double-stem issue: one word still yields one stem. It is a different threshold bypass by adding non-content short stems, contrary to contract section 5.1 ("only 3-char content-token; prepositions forbidden; E-control without new noise; threshold 2 unchanged"). The E-control test checks only `годы`/`чата`, not `как`/`для`/`что`/`меня`.

## 3. D4 explicit-year content filter

- `_period_fts_keywords(..., explicit_year=True)` removes `2025`, `году`, year words and service prepositions; content tokens `известно/конфликте/корсара/олей` remain. Non-explicit path keeps old keywords.
- Explicit `retrieve` on the snapshot returned 32 candidates, all 2025; `has_2024=false`, `has_2026=false`. Current-state/no-year tests remain green; S7 fallback green in the 698 suite.
- D4 is not the blocker: the tested explicit path does not lose content tokens and does not leak 2024/2026. The RC2 message anchor remains `<Old_Episode>`, not an RC3 graph_fact.

## 4. 4/5 vs 5/7

- **Accept 4/5 as the stronger invariant; do not require 5/7.** The contract's 5/7 figure came from a naive variant that adds normal and short variants of the same word as two shared stems; one word could then pass threshold 2 alone. The candidate's one-normalization is the right design, and the A1 snapshot's 4/5 is pool-dependent and honest.
- The 4/5 argument is **not** a defense for RC4-R1-01: the current 4/5 direction is correct, but common stopwords add a separate second/third shared stem. Fix the content-token gate, keep the one-normalization, then re-measure; do not chase 5/7 by double-counting.

## 5. Tests / checks / evidence

```powershell
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-mem-rc4-9657159b76a7-6b8f85b6
python -m pytest tests/test_vmq_mem_rc4_short_stem.py -q
python -m pytest tests/test_vmq_mem_rc4_short_stem.py tests/test_vmq_mem_slice_d.py -q
python -m pytest tests/test_vmq_mem_rc4_short_stem.py tests/test_vmq_mem_rc2_message_rank.py tests/test_vmq_mem_rc3_period_slots.py tests/test_mca07_retrieval_context_round1027.py tests/test_mca05_episodes_stories_round1027.py tests/test_mem_time_natural_scenarios.py tests/test_mem_time_policy.py tests/test_memory_unified_retrieval.py tests/test_vmq_m1_episode_contract.py tests/test_p0_old_lore_quarantine.py tests/test_mca15_chat_statistics_round1028.py tests/test_vmq_mem_slice_d.py tests/test_memory_period_vector_leg.py tests/test_summary_memory.py tests/test_belief_decay.py tests/test_mca22_truthset_round1027.py tests/test_direct_chat.py tests/test_history_isolation.py -q
python -m py_compile services/text_morphology.py services/mca_retrieval_context.py services/summary_memory.py tests/test_vmq_mem_rc4_short_stem.py tests/test_vmq_mem_slice_d.py
git diff --check 3d33b15f9..5015c5555
```

- Focused RC4: 5 passed. RC4+slice_d: 46 passed. Full suite: 698 passed in 61.91 s; pytest emitted `WARNING: closed 25 leaked aiosqlite connection(s)`; PowerShell surfaced stderr as a non-zero shell exit, but pytest result is 698 passed.
- `py_compile` exit 0; `git diff --check` exit 0.
- Snapshot probe independently re-run read-only: exact match for `a2_short_stem`, `a2_accept`, `d4_year_tokens`, `explicit_year_no_leak`, `pass`; snapshot sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7`.
- Mutations in a disposable worktree: M1 disable short stem -> 1 rc4 test failed; M2 disable explicit-year keyword filter -> 1 rc4 test failed. Tests discriminate the intended A2/D4 features, but do not catch RC4-R1-01 (common stopwords); the independent counterexample does.
- Slice_d update: `test_a1p_historical_vs_auto` changed `{2023:1, 2024:1, 2026:8}`/soft_fallback 2 to `{2024:1, 2026:9}`/soft_fallback 0. This is justified by the strict 2024 `на шизах и конф` match and removal of the unrelated 2023 soft-fallback fact; auto remains 2026:10. It is not a threshold weakening, but it does not cover common-stopword contamination.

## 6. Evidence hashes

| File | Size | sha256 |
|---|---:|---|
| `services/text_morphology.py` | 5120 | `aaa7bc6b6b486b158ad9176d22b92b415d99ed21fb7d5ffc7819b2bd87e31fc7` |
| `services/mca_retrieval_context.py` | 225574 | `5dc08e5579093bb1b1152cca857a6d09d2c6ff183519e16b7fd45851333af05f` |
| `services/summary_memory.py` | 468153 | `eafcd695f0b0008820a714c46049e367a0a154b3ab5f5c991cad8518d6a65bd9` |
| `tests/test_vmq_mem_rc4_short_stem.py` | 5038 | `4be7b923dfc5c5032cc4a9b87788131906fd349c64af967a092698d1c31238eb` |
| `tests/test_vmq_mem_slice_d.py` | 64675 | `c20cd4576f8e18bcec8a096a05ba3407d41a65dc689147c20c105332ba34a0c2` |
| `evidence/.../implementation.md` | 6009 | `556353b6aff2f214cd69d9f4833d9457a079837eae7feadbe45d23505f313162` |
| `evidence/.../rc4-snapshot.json` | 3313 | `09a1bd045073fb4b33f003560cd33aec1aa452d8635f47cf0c277223314f9918` |
| `evidence/.../rc4_probe.py` | 8407 | `96ef95fda4dcff385f091ef152f548ec91c839172b70beb03c287b9b73e266e4` |
| `evidence/.../tests.txt` | 1201 | `27e03c4bc50b22ba360e2f2dc4bfc0248577088f28595ad15c489da2e0f471f7` |
| `evidence/.../candidate.diff` | 16747 | `9bc7d53bc4b45ce2f8c66e0fc7e8bb6802572eed9cc95f5fb41d1235c4417509` |

## 7. Verdict / bind / RFL

- **Verdict: `NEEDS_FIXES`.** RC4 is not closed. The A2 short-stem path accepts different-subject historical facts through common 3-char stopwords, violating the content-token/preposition and threshold invariants. D4 passes as tested; the 4/5 one-normalization is accepted in principle, not 5/7.
- **PM cannot bind RC4 yet.** After the fix and re-review, PM may bind the exact corrected increment; `VMQ-MEM-02/03/04` remain **REVIEW**; no VERIFIED, no B/D closure, no whole-VMQ.
- **RFL:** vector leg unavailable; L1/Writer/Telegram not observed; snapshot 2.58.225 vs deployed 2.58.238; A2 counts pool-dependent; common-stopword contamination is RC4-R1-01; D4 explicit fact block has no graph_fact 60823 (RC2 message anchor); B/D rows remain REVIEW.
- Evidence caveat: `rc4_probe.py` old baseline pairs old query stems with new fact normalization; old pool64 distribution differs by one from a true old baseline, while `shared_ge_2` remains 1. Re-measure after the fix.