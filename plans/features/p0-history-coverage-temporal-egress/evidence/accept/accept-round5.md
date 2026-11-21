# HC-ACCEPT accept round5 — paired baseline/candidate after F1/F2/F5/F6

```json
{
  "schema": "p0-hc-accept-round5/1",
  "task": "p0-history-coverage-temporal-egress-01",
  "slice": "HC-ACCEPT",
  "verdict": "PARTIAL (0 fail; HIST-INGESTION-GAP honest partial)",
  "harness_branch": "p0/hc-accept",
  "harness_commit": "f0406347a9f8d387c4250a31d943f6d6a261b67d",
  "baseline": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "candidate": "4bb7e593c5d4b085290ff7f034f0f1b28b0233bb",
  "candidate_parent": "9b68c01e2c9d4db68861e9ecb4d64f2bdd2f5e08",
  "product_delta_vs_parent": ["services/direct_chat_service.py", "services/tool_router.py"],
  "product_delta_count": 2,
  "paired_status": "partial",
  "paired_summary": {"scenarios": 45, "pass": 40, "partial": 1, "fail": 0, "not_executed": 1, "not_applicable": 3},
  "snapshot_sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
  "snapshot_bytes": 4721844224,
  "snapshot_schema": 48,
  "config_sha256": "150627befe24299e005fe2b53fc194ff6c54f7f67f9c57f543e1e0e9151b9f95",
  "as_of": 1795187666,
  "chat_id": -1002661910336,
  "timezone": "Asia/Yekaterinburg",
  "artifact_dir": "C:/Users/main/.config/opencode/WorkspaceData/accept/p0-hc/harness-round5",
  "paired_json_sha256": "dc6bf8c87e5f2a701af5dbd64ad41f0a262e7fb96ad1ea8bbb363f3940c220cb",
  "candidate_json_sha256": "537d42b0b4716eca0dde423b4b6f6bafa37ba83684fb4991d44c8c90f06e3f10",
  "baseline_json_sha256": "aa399aa3c5c503fa88c0e1a494f49fdcd2e314d1d9d754a3e13491bdba3775a4",
  "product_worktree_after_run": "4bb7e593c clean (no commit)",
  "deploy_or_production_write": false
}
```

## 1. Harness changes in `f0406347a`

- `CANDIDATE_SHA` re-pinned to `4bb7e593c`; the tool docstring names
  A+B+C1+C2+F1/F2. `detect_variant` still accepts an exact SHA or a
  descendant with zero product diff.
- F5: `HIST-PARTIAL` uses a read-only truncating-page proxy: first page real,
  later pages empty. It asserts `incomplete=1` plus a named reason
  (`anchor_missing`), `has_next=0`, no claim of completeness, the preserved
  time-range contract, only real in-window source ids, and a resume probe that
  re-reads the same range without truncation and must keep every delivered row
  and cover every expected row.
- F5 gap honesty: `HIST-INGESTION-GAP` is `partial`, never `pass`; it records
  that the read-only snapshot cannot expose an unknown ingestion gap, and
  checks the product Writer/L1 coverage guard
  (`direct_chat_service._history_range_note` says not to assert coverage
  before the tool result). Requirement aggregation treats
  `partial`/`not_executed`/`not_applicable` with at least one pass as
  `partial`, not `pass`.
- F6: added `TIME-TODAY` (local midnight to `as_of`, clamped, yesterday ends
  before today) and `TIME-FORWARD-OLD-QUOTE` (old quote timestamp preserved,
  fresh message keeps current time, not backdated, forward marker and reply
  identity). The forwarded-old-quote case is a deterministic fixture and
  states that in the row (`fixture=true`).
- N3: the fixture smoke still asserts that `TIME-HOUR-AGO` and `TG-LITERAL`
  fail on a code root without F1/F2; a new unit test asserts that such fail
  rows keep their requirement and the run failed, and that flipping them to
  pass flips the requirement/overall status (discriminating both ways).
  Fixture-only unpinned code roots are classified by product diff and remain
  `acceptance_eligible=false`; production-copy runs remain fail-closed.
- N4/N6/N7 preserved: provider error body redaction + `NO-TEXT` scan,
  `product_base_sha`/`product_diff_paths`, and process-owned `META-*` rows
  relabelled `not_applicable`.

## 2. Pinned inputs

| Input | Value |
|---|---|
| snapshot | `WorkspaceData/accept/p0-hc/snapshot-2.58.225.db` — 4 721 844 224 B, schema 48, `quick_check=ok`, sha256 `b907d4c1…e06e7`, hash unchanged before/after |
| effective config | `WorkspaceData/accept/p0-hc/effective-config.json` — sha256 `150627be…1b9f95`, production 2.58.225 / `1b7d43333` |
| as_of / chat / tz | `1795187666` / `-1002661910336` / `Asia/Yekaterinburg` |
| scenario set | `all`; text battery `--llm` default `stub` (no real Writer call) |

## 3. Commands

```powershell
# harness suite at f0406347a
py -m pytest tests/test_p0_hc_acceptance.py -q

# paired round5 (run from the harness worktree)
py tools/p0_hc_acceptance.py `
  --code-root <baseline-worktree-1b7d43333> `
  --code-root <candidate-worktree-4bb7e593c> `
  --snapshot WorkspaceData/accept/p0-hc/snapshot-2.58.225.db `
  --effective-config WorkspaceData/accept/p0-hc/effective-config.json `
  --as-of 1795187666 --chat-id -1002661910336 `
  --tz Asia/Yekaterinburg --scenario-set all `
  --out WorkspaceData/accept/p0-hc/harness-round5

# product focused/affected set (candidate worktree)
py -m pytest tests/test_p0_hc_coverage.py tests/test_p0_hc_temporal.py `
  tests/test_p0_hc_telegram_egress.py tests/test_p0_hc_egress_c2.py `
  tests/test_history_pages.py tests/test_history_segments.py `
  tests/test_history_isolation.py -q

# F1/F2 product delta
git -C <candidate> diff --name-only 9b68c01e2 4bb7e593c -- services config handlers web
```

## 4. Paired round5 result

Artifact: `WorkspaceData/accept/p0-hc/harness-round5/`
(`p0-hc-acceptance-paired.json`, sha256 `dc6bf8c8…20cb`; baseline/candidate
subfolders keep their own JSON/sha256).

- baseline `1b7d43333`, candidate `4bb7e593c`, both `product_diff_clean=true`,
  `acceptance_eligible=true`, 0 blockers; `PAIR-SAME-INPUTS`,
  `PAIR-SAME-SNAPSHOT`, `PAIR-SAME-CONFIG`, `CONFIG-PROVENANCE`, `NO-TEXT` all
  pass.
- status: **partial** — 40 pass / 1 partial / 0 fail / 1 not_executed /
  3 not_applicable.

Contract rows:

| Scenario | baseline | candidate | paired |
|---|---|---|---|
| TIME-HOUR-AGO | fail | **pass** | pass |
| TIME-MINUTE-AGO | fail | **pass** | pass |
| TIME-TODAY | fail | **pass** | pass |
| TIME-FORWARD-OLD-QUOTE | fail | **pass** | pass |
| TG-LITERAL | fail | **pass** | pass |
| HIST-PARTIAL | fail | **pass** | pass |
| HIST-INGESTION-GAP | partial | partial | partial (named reason) |

`HIST-PARTIAL` candidate checks: `honest_incomplete=true`,
`incomplete_reason=anchor_missing`, `no_silent_completion=true`,
`not_claimed_complete=true`, `range_contract=true`, `source_proof=true`,
`ids_within_window=true`, `resume_executed=true`,
`resume_keeps_delivered=true`, `resume_covers_range=true` (first truncated
page delivered 40 real source ids of 90 expected; the full resume read 3
pages and covered the range). `TIME-HOUR-AGO`/`TIME-MINUTE-AGO` checks:
`phrase_resolved`, `ends_at_as_of`, `exact_interval` all true (amount=1,
`to=1795187666`, 3600/60 s). `TIME-TODAY` checks all four boundary assertions
true. `TIME-FORWARD-OLD-QUOTE` checks all six timestamp/forward assertions
true. `TG-LITERAL` checks all nine assertions true (no raw `\*`, no content
loss, no markup).

Requirements: `HC-ACC-TIME=pass`, `HC-ACC-TELEGRAM=pass`,
`HC-ACC-CHANNELS=pass`, `HC-ACC-HISTORY=partial`, `HC-ACC-PAIRED=partial`,
`HC-SCOPE-BOUNDS=pass`, `HC-COMPAT-REUSE=not_applicable`,
`HC-SEQ-ADMISSION=not_applicable`, `HC-PROC-SCOPED=not_applicable`,
`HC-ACC-FREE-SPEECH=not_executed`, `HC-ACC-NO-OBJECTIVITY=not_executed`.
`HIST-INGESTION-GAP` is exactly the reason HISTORY/PAIRED stay partial:
the read-only snapshot cannot prove an unknown ingestion gap; no pass is
invented.

## 5. Test results (actual)

| Command | Result |
|---|---|
| `tests/test_p0_hc_acceptance.py -q` at `f0406347a` | **20 passed** in 50.26 s |
| product focused/affected 7 files | **306 passed** in 50.56 s |
| `tests/test_direct_chat_handlers.py` | **72 passed** |
| `tests/test_direct_chat_prompts.py` | **40 passed** |
| `tests/test_direct_chat.py` | **156 passed, 5 failed** |
| same 5 tests at parent `9b68c01e2` (temporary detached run, restored) | **5 failed** in 4.51 s |
| same 5 tests at baseline `1b7d43333` | **5 passed** in 4.23 s |

The five failures are pre-existing at the approved C2 base, not caused by
F1/F2: `git diff --name-only 9b68c01e2 4bb7e593c -- services` returns exactly
`services/direct_chat_service.py` and `services/tool_router.py`; the failing
assertions are about the canonical reply-edge line format
(`| ответ на tg:…`), and `services/canonical_context.py` is byte-identical at
`9b68c01e2` and `4bb7e593c` (blob `7f21e2c9…`), while differing from baseline
(`8c027691…`). The F2 hunk is only the plain-delivery branch; F1 only adds a
bare-ago regex. Fixing or rewriting those tests is outside this F1/F2 lane and
would change the approved base; recorded honestly, not hidden.

Direct in-process probe of the candidate confirmed the contract rows:
`TIME-HOUR-AGO`, `TIME-MINUTE-AGO`, `TIME-TODAY`,
`TIME-FORWARD-OLD-QUOTE`, `TG-LITERAL` all `pass`.

## 6. F1/F2 delta

`git -C <candidate> diff --name-only 9b68c01e2 4bb7e593c -- services config handlers web`:

```text
services/direct_chat_service.py
services/tool_router.py
```

count = **2**. Candidate worktree stayed clean at `4bb7e593c`; no product
commit was added in this round.

## 7. Limitations

- Real Writer text was not run: provider balance is HTTP 402 (external),
  therefore `HC-ACC-FREE-SPEECH` / `HC-ACC-NO-OBJECTIVITY` stay
  `not_executed`. Static proof is `pass` (2 451 added lines scanned, 0 banned
  hits) and is a meta scan, not proof of preserved prose in live answers.
- History/channels run on the read-only production copy with real product
  code; no live bot process and no generated Writer prose.
- Telegram is proven by fake Bot API payloads (no live chat), as allowed.
- `HIST-INGESTION-GAP` cannot be proven from the snapshot and stays `partial`,
  which keeps `HC-ACC-HISTORY` and `HC-ACC-PAIRED` partial.
- META process rows are Reviewer/Orchestrator-owned and reported
  `not_applicable`; the harness does not grade process evidence.
- Round1–4 artifacts were not modified. No production/SSH/DB write, no DDL,
  no flag change, no deploy.
