# VMQ-MEM-RC4 (A2+D4) - re-review RC4-R1-01

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC4 (A2+D4) re-review RC4-R1-01",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "385e9b091628f6ce4d770c97de7b37cf2ae814c9",
  "parent": "5015c5555c2732566baff95de9341a0554a31145",
  "base": "3d33b15f912585b75f66f10eed29d6a69f1fc406",
  "candidate_tree": "5fe450d398cd942b97ffbde6b9f226ae58ea4140",
  "base_tree": "5fa2913db466d42f4f01abcc5d03e30085ecbfd4",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "diff_hash_r1": "a3a24e7e1bdf779e5a92bc90e302a0f900683884",
  "blocker_status": {"RC4-R1-01": "CLOSED"},
  "scope": {
    "r1_product_files": ["services/mca_retrieval_context.py"],
    "r1_product_added": 8,
    "r1_test_files": ["tests/test_vmq_mem_rc4_short_stem.py"],
    "r1_test_added": 19,
    "other_product_files": 0,
    "threshold_or_soft_fallback_changed": false,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "map_or_progress_touched": false
  },
  "fix": {
    "where": "period_subject_stems",
    "mechanism": "stopwords are handled by normal stem only before short-normalization; len>=4 normal stem remains; short is content-only",
    "normal_stem_kept": "меня -> меня",
    "one_normalization": true,
    "threshold_2": 2,
    "soft_fallback_condition_changed": false,
    "explicit_year_path_unchanged": true
  },
  "counterexample": {
    "query": "что было для меня?",
    "facts": ["что было для меня и работа", "что было для тебя"],
    "parent_5015c5555": "stems {был, для, мен, что}; accepted [1, 2], strict=2, dropped=0",
    "candidate_385e9b0916": "stems {был, меня}; accepted [1], strict=1, dropped=1; unrelated shared=1",
    "full_path_candidate": "ids 8000..8008 + fact 1; unrelated fact 2 not delivered",
    "red_green": "new test fails on parent at assert 'мен' not in stems; passes on candidate"
  },
  "a2": {
    "shizah_total": {"old": 2, "new": 103},
    "shared_ge_2": {"32": {"old": 1, "new": 4}, "64": {"old": 1, "new": 5}},
    "accepted": {"2024": 1, "2026": 3},
    "e_control": "годы/чата remain normal stems, no год/чат short; как/для/что do not become short stems",
    "status": "PASS"
  },
  "d4": {
    "explicit_candidates": 32,
    "explicit_years": {"2025": 32},
    "has_2024": false,
    "has_2026": false,
    "year_tokens_removed": true,
    "content_tokens_kept": ["известно", "конфликте", "корсара", "олей"],
    "current_state_no_year": "green",
    "s7": "green",
    "status": "PASS_UNCHANGED"
  },
  "tests": {
    "focused_rc4": "6 passed",
    "affected_rc4_slice_d": "47 passed",
    "suite": "699 passed (18 files); 25 leaked aiosqlite connections warning",
    "py_compile": 0,
    "diff_check_r1": 0,
    "diff_check_total": 0,
    "probe": "re-run exact match with committed rc4-snapshot.json",
    "snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "red": "independent parent run failed at assert 'мен' not in stems",
    "green": "candidate 6 passed; counterexample accepted only matching fact"
  },
  "contract_4_5_vs_5_7": {
    "decision": "ACCEPT_4_5_ONE_NORMALIZATION",
    "reason": "5/7 would count normal+short variants of one word twice; 4/5 is the stronger invariant",
    "no_threshold_bypass": true
  },
  "rows": {"VMQ-MEM-02": "REVIEW", "VMQ-MEM-03": "REVIEW", "VMQ-MEM-04": "REVIEW"},
  "rc4_closed": true,
  "rc4_bindable": true,
  "rc4_bound": false,
  "b_closure": false,
  "d_closure": false,
  "whole_vmq_verified": false,
  "nonblocking_findings": [
    {
      "id": "RC4-NB-01",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "rc4_probe.py _dist old baseline",
      "expected": "old baseline uses old fact normalization",
      "actual": "old query stems paired with new fact normalization; old pool64 shared 0:2/1:61 vs independent 0:1/1:62; shared_ge_2 remains 1",
      "disposition": "evidence accuracy backlog; not a release blocker"
    },
    {
      "id": "RC4-NB-02",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "test suite",
      "expected": "no leaked connections",
      "actual": "25 leaked aiosqlite connections warning; 699 passed",
      "disposition": "test hygiene backlog"
    }
  ],
  "rfl": [
    "vector leg unavailable; RC2/RC3 FTS fallback only",
    "L1 memory_scope/response_act and Writer/Telegram not observed",
    "snapshot 2.58.225 < deployed 2.58.238 and 2.58.230 embeddings fix",
    "A2 counts pool-dependent; 4/5 one-normalization accepted, 5/7 not required",
    "D4 fact block has no graph_fact 60823; message anchor is RC2 <Old_Episode>",
    "VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED; RC5/RC6/RC7 separate",
    "production Writer block latency not measured"
  ],
  "next_action": "PM may bind RC4 as increment evidence; VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED, no B/D closure, no whole-VMQ. Reviewer does not edit map."
}
```

## 1. Scope / lineage

- Candidate `385e9b091628f6ce4d770c97de7b37cf2ae814c9` (tree `5fe450d398cd942b97ffbde6b9f226ae58ea4140`), parent `5015c5555c2732566baff95de9341a0554a31145`, base `3d33b15f912585b75f66f10eed29d6a69f1fc406`.
- R1 diff `5015c5555..385e9b0916`: `services/mca_retrieval_context.py` +8, `tests/test_vmq_mem_rc4_short_stem.py` +19, evidence; no other product, no threshold/soft change, no map/progress/workflow.
- Full `candidate.diff` from base: 249 added / 37 removed; independent comparison matches the actual five-file product/test diff. Candidate worktree clean.

## 2. RC4-R1-01 closure

```python
if token in _MESSAGE_WINDOW_STOPWORDS:
    stem = stem_word(token)
    if len(stem) >= 4:
        out.add(stem)
    continue
```

- Short stem is content-only; service tokens no longer become `мен/что/для`.
- Normal len>=4 stem remains for subject distinction (`меня` stays `меня`); one-normalization, threshold 2 and soft-fallback condition unchanged.
- Explicit-year path unchanged because its earlier filter already skips year/stopword tokens.
- Counterexample: query `что было для меня?`; facts `что было для меня и работа` / `что было для тебя`.
  - Parent `5015c5555`: stems `{был, для, мен, что}`; accepted `[1, 2]`, strict=2, dropped=0.
  - Candidate `385e9b0916`: stems `{был, меня}`; accepted `[1]`, strict=1, dropped=1; unrelated shared=1; full `_rag_unified_rows` delivered only fact 1.
  - New test fails on parent at `assert "мен" not in stems` and passes on candidate; independently reproduced in a disposable parent worktree; `red.txt` matches.
## 3. A2 / D4 preserved

- `шизах`: 2 -> 103; shared>=2 pool32 1->4, pool64 1->5; historical 2024:1 + 2026:3; E-control `годы/чата` keeps normal stems, no `год/чат`; `шизах` still yields `шиз`.
- D4: `2025`/`году` removed from explicit content-FTS; explicit retrieve 32 candidates, all 2025, no 2024/2026; content tokens kept; current-state/no-year and S7 green.
- Snapshot probe re-run after fix matches committed `rc4-snapshot.json` exactly for `a2_short_stem`, `a2_accept`, `d4_year_tokens`, `explicit_year_no_leak`, `pass`; snapshot sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7`.
- `test_vmq_mem_slice_d` prior A1P update remains justified: strict `на шизах и конф` gives 2024:1, auto stays 2026:10; no threshold weakening.
## 4. Tests / checks

- Focused RC4: **6 passed** (`tests/test_vmq_mem_rc4_short_stem.py`).
- RC4+slice_d: **47 passed**.
- Full suite: **699 passed** in 59.82 s; `WARNING: closed 25 leaked aiosqlite connection(s)` is test hygiene, not a failure. PowerShell surfaced stderr as a non-zero shell exit; pytest result is 699 passed.
- `py_compile` exit 0; `git diff --check` exit 0 for `5015c5555..385e9b0916` and `3d33b15f9..385e9b0916`.
- Parent RED independently reproduced: the new test failed on `5015c5555` with `assert 'мен' not in stems`; candidate GREEN.
- No new product files, no DDL/ACL/UI/embedding, no map/progress edits.
## 5. Evidence hashes

| File | Size | sha256 |
|---|---:|---|
| `services/mca_retrieval_context.py` | 226067 | `a7dd886481e259abd86a704f8940bd7027b614609037bd8a724888ecb6630bc7` |
| `tests/test_vmq_mem_rc4_short_stem.py` | 6104 | `43281beed28a5bb2490233e8d9c7c3fe7cee141cee72771a9ae758758c23a0ce` |
| `evidence/.../implementation.md` | 7019 | `a6bb07e57ff82dfa7a094240f578e66c91fe41af3d25663857d39fc27864d072` |
| `evidence/.../red.txt` | 1926 | `fac3b754ed5d52a282d0e60876b3e4a7114c8ce888a652c925073e21c4583b31` |
| `evidence/.../tests.txt` | 1201 | `32b231ba9196abea0337c5a2775141e0a1f9e318acad7912084debfb6d6d215b` |
| `evidence/.../candidate.diff` | 18333 | `83f1e4384138d16b5ea29483c369548955716050b8d286ea2a6dc8a65a7f1867` |
| `evidence/.../rc4-snapshot.json` | 3313 | `09a1bd045073fb4b33f003560cd33aec1aa452d8635f47cf0c277223314f9918` |

- R1 diff hash `a3a24e7e1bdf779e5a92bc90e302a0f900683884`; candidate tree `5fe450d398cd942b97ffbde6b9f226ae58ea4140`; base tree `5fa2913db466d42f4f01abcc5d03e30085ecbfd4`.
- `candidate.diff` added/deleted line multisets match actual product/test diff (249/37).
## 6. Verdict / bind / RFL

- **Verdict: `APPROVED_FOR_RELEASE_PREPARATION`.** RC4-R1-01 is closed; the stopword short-stem bypass is fixed and covered by a discriminating test.
- **RC4 bindable as increment evidence** (`rc4_closed=true`, `rc4_bindable=true`, `rc4_bound=false`). PM may bind; `VMQ-MEM-02/03/04` remain **REVIEW**; no VERIFIED, no B closure, no D closure, no whole-VMQ.
- **4/5 one-normalization accepted**; 5/7 is not required because it would double-count normal+short variants of the same word. The fix does not change A2 counts or threshold/soft-fallback.
- **RFL:** vector leg unavailable; L1/Writer/Telegram not observed; snapshot 2.58.225 < deployed 2.58.238; A2 counts pool-dependent; D4 fact block still has no graph_fact 60823 (RC2 message anchor); production latency not measured; `rc4_probe.py` old baseline uses new fact normalization for old query stems (nonblocking evidence caveat); 25 leaked aiosqlite connections warning.