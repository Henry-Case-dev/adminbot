# VMQ-MEM-RC5a (producer-only C1) - независимое ревью кандидата 4828f30a9

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC5a (producer-only C1)",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "4828f30a9b1dfb98771f0e8de20c07ae5f2ded95",
  "base": "385e9b091628f6ce4d770c97de7b37cf2ae814c9",
  "candidate_tree": "53b9286a620db4fada5c6c2942606a78327a7cd9",
  "base_tree": "5fe450d398cd942b97ffbde6b9f226ae58ea4140",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "diff_hash": "3e6e07ff241826604644258a29d396dd5b32085e",
  "scope": {
    "product_files": ["services/summary_memory.py"],
    "tests": ["tests/test_vmq_mem_rc5a_fact_durability.py"],
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "update_or_backfill_existing_rows": false,
    "map_or_progress_touched": false
  },
  "producer": {
    "explicit_nonpersonal_kind": ["world_news", "quote"],
    "personal_world_override": "world_knowledge + resolved subject_ref + empty nonpersonal_kind -> third_party/self_report + biographical",
    "normal_stem": "resolved subject_ref is required; unresolved stays world",
    "world_news_quote_preserved": true,
    "bot_origin_unchanged": true,
    "provenance_off_unchanged": true,
    "existing_rows_rewritten": false
  },
  "existing_rows": {
    "confirmed": 32133,
    "subject_ref_confirmed": 6909,
    "subject_ref_world_knowledge": 6810,
    "leha_ref_confirmed": 611,
    "leha_ref_world_knowledge": 598,
    "subject_ref_world_unchanged": true,
    "leha_world_unchanged": true,
    "no_rewrite_path": true
  },
  "tests": {
    "focused": "3 passed",
    "affected": "635 passed",
    "py_compile": 0,
    "diff_check": 0,
    "probe": "re-run exact match with committed rc5a-snapshot.json",
    "snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "red": "base 385e9b0916: personal test leaves attribution world_knowledge; full new test file also sees missing nonpersonal_kind API (expected for additive test)",
    "green": "candidate: 3 focused passed; personal fact non-world + biographical; explicit world_news stays world; legacy row unchanged",
    "warnings": "635 suite: 25 leaked aiosqlite connections and one start_resume_ticker RuntimeWarning; not test failures"
  },
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc5a_closed": true,
  "rc5a_bindable": true,
  "rc5a_bound": false,
  "c_row_review": true,
  "rc5b_separate": true,
  "b_closure": false,
  "d_closure": false,
  "whole_vmq_verified": false,
  "nonblocking_findings": [
    {
      "id": "RC5a-NB-01",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "contract test path",
      "expected": "tests/test_vmq_mem_rc5_subject_provenance.py",
      "actual": "tests/test_vmq_mem_rc5a_fact_durability.py; equivalent coverage, different filename",
      "disposition": "PM mapping/naming follow-up; not a product blocker"
    },
    {
      "id": "RC5a-NB-02",
      "severity": "Info",
      "status": "OPEN_NONBLOCKING",
      "where": "evidence/vmq-mem/rc5a/rc5a_probe.py",
      "expected": "no_rewrite_path is demonstrated",
      "actual": "probe hardcodes no_rewrite_path=true; code inspection confirms no UPDATE/backfill path, probe itself only counts rows",
      "disposition": "evidence accuracy follow-up; not a product blocker"
    },
    {
      "id": "RC5a-NB-03",
      "severity": "Low",
      "status": "OPEN_NONBLOCKING",
      "where": "test suite",
      "expected": "clean test process",
      "actual": "25 leaked aiosqlite connections warning and start_resume_ticker RuntimeWarning; 635 passed",
      "disposition": "test hygiene backlog"
    }
  ],
  "rfl": [
    "RC5b existing 598/6810 read-path remains separate; no backfill/rewrite in RC5a",
    "card years/links RC6a; C row remains REVIEW; no card claim",
    "vector/L1/Writer/Telegram and live production not observed",
    "snapshot 2.58.225 < deployed 2.58.238",
    "producer override uses resolved subject_ref; unresolved subject stays world (honest unknown)",
    "override is gated on initial method world_knowledge; a hypothetical method already third_party/self_report with assertion_kind world (non-default attribution ON + subject outside display canons) is not reclassified and was not exercised",
    "nonpersonal_kind is explicit world_news/quote only; no topic dictionary or new classifier",
    "new writes only; dedup NOOP existing rows are not rewritten"
  ],
  "next_action": "PM may bind RC5a as increment evidence; VMQ-MEM-02/03/04 remain REVIEW; RC5b separate; no VERIFIED, no C card/links, no B/D closure, no whole-VMQ. Reviewer does not edit map."
}
```
## 1. Scope / lineage

- Candidate `4828f30a9b1dfb98771f0e8de20c07ae5f2ded95` (tree `53b9286a620db4fada5c6c2942606a78327a7cd9`), base `385e9b091628f6ce4d770c97de7b37cf2ae814c9` (RC4 approved, tree `5fe450d398cd942b97ffbde6b9f226ae58ea4140`), branch `fix/vmq-mem-rc5a`.
- Product diff: `services/summary_memory.py` +31/-4; test +111; evidence. No other product files, no DDL/ACL/UI/embedding, no UPDATE/backfill/migration, no map/progress/workflow.
- `candidate.diff` added/deleted line multisets match actual product/test diff (142/4); candidate worktree clean.

## 2. Producer behavior

- `fact_durability_decision` additively returns `nonpersonal_kind` for explicit `world_news`/`quote`; durable facts without the marker keep no `nonpersonal_kind`.
- `_attach_fact_provenance` resolves `subject_ref_id`; when initial method is `world_knowledge`, subject_ref is resolved, and `nonpersonal_kind` is empty:
  - method -> `self_report` if the source speaker matches the subject ref, otherwise `third_party`;
  - assertion_kind -> `biographical`.
- Explicit `world_news` preserves `world_knowledge/world_knowledge`; explicit quote preserves its existing third_party/opinion path. Unresolved subject stays world; bot origin remains `bot_self_reply`; provenance OFF returns before the hook. All verified by inspection and edge probe.
- Existing rows are not touched: no UPDATE/backfill; only the new fact's columns are updated via existing `record_fact_provenance`/`update_fact_provenance_columns`.
- New personal integration fact: before fix world/world; after fix third_party/self_report + biographical, subject_ref resolved. Explicit world_news stays world; legacy row remains world.
## 3. Existing rows / no rewrite

- Read-only `snapshot-2.58.225.db` sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7`, `mode=ro&immutable=1`, `PRAGMA query_only=ON`.
- Counts: confirmed 32 133; subject_ref confirmed 6 909; subject_ref world 6 810; Леха ref 611; Леха world **598**. Probe re-run matches committed `rc5a-snapshot.json` exactly.
- Code inspection: no `UPDATE`/backfill of existing rows; `_attach_fact_provenance` only writes the new fact; dedup NOOP existing rows stay untouched. The probe's `no_rewrite_path` flag is static (RC5a-NB-02), not a substitute for this inspection.

## 4. Tests / RED-GREEN

- Focused: **3 passed** (`tests/test_vmq_mem_rc5a_fact_durability.py`).
- Affected suite: **635 passed** in 74.82 s; one `start_resume_ticker` RuntimeWarning and 25 leaked aiosqlite connections (hygiene, not failures).
- `py_compile` exit 0; `git diff --check` exit 0.
- Base `385e9b0916` RED independently reproduced: personal fact remains `world_knowledge` (and the full new test file also hits the expected missing `nonpersonal_kind` API, since the test is additive).
- Candidate GREEN: personal fact non-world + biographical, explicit world_news stays world, legacy row unchanged. `red.txt` matches the behavioral RED.
- Edge checks: unresolved subject stays world; bot origin stays bot; provenance OFF leaves initial columns; explicit world_news stays world. No regression observed.
## 5. Evidence hashes

| File | Size | sha256 |
|---|---:|---|
| `services/summary_memory.py` | 469858 | `d365715a35364a250fc5d4038d71aa8b58d44fdf8d4320440fce066bcfae910c` |
| `tests/test_vmq_mem_rc5a_fact_durability.py` | 4411 | `e096f6949d0cfac562400535b73632201e4a054631762a8ef4842dcaaa92dda7` |
| `evidence/.../implementation.md` | 5171 | `84cd6f602985769b943e1f8166de49f158fc184a2e41a5834c2d24bcfd464cc8` |
| `evidence/.../rc5a_probe.py` | 3007 | `00056f6aa8eb1b520e386b324566ab74c9971e4f6c31d5d721c6f7fb05c964db` |
| `evidence/.../rc5a-snapshot.json` | 649 | `c1ca83b9fa98d241dd193491e94cca7a908cdab316aac020739757dea5335d15` |
| `evidence/.../red.txt` | 1742 | `0dbf2a542639ebf83a9b6d4ea0792b5ba1efce4abecefcb7f1a3ccedf0a4d30c` |
| `evidence/.../tests.txt` | 1651 | `36e3d8ca0854be05226b5c5eb862c4be92b0263b5fb2072cf43900d38ecc4ab3` |
| `evidence/.../candidate.diff` | 7549 | `21880864496324f81b28a64b013011044c17234f296dd60445b522c9b61eb526` |

- Diff hash `3e6e07ff241826604644258a29d396dd5b32085e`; candidate tree `53b9286a620db4fada5c6c2942606a78327a7cd9`; base tree `5fe450d398cd942b97ffbde6b9f226ae58ea4140`.

## 6. Verdict / bind / RFL

- **Verdict: `APPROVED_FOR_RELEASE_PREPARATION`.** RC5a producer fix is correct for the targeted new personal subject_ref facts; no blocker found.
- **RC5a bindable as increment evidence** (`rc5a_closed=true`, `rc5a_bindable=true`, `rc5a_bound=false`). PM may bind; `VMQ-MEM-02/03/04` remain **REVIEW**; RC5b separate; C card/links/years RC6a; no VERIFIED, no B/D closure, no whole-VMQ.
- **RFL:** RC5b existing 598/6810 read-path is separate and not rewritten; card/links/years remain RC6a; vector/L1/Writer/Telegram and live production not observed; snapshot 2.58.225 < deployed 2.58.238; override requires resolved subject_ref, so unresolved stays world; the override is gated on initial method `world_knowledge` (a non-default attribution-on edge with method already third_party/self_report and assertion_kind world was not exercised); `nonpersonal_kind` is explicit world_news/quote only; new writes only, dedup NOOP existing rows untouched.