# Release 2.58.220 - independent delta review r1

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, +12:00 (UTC+12). Режим: read-only; единственный записанный артефакт - этот файл.
Без SSH, production, деплоя, коммита, release. VERIFIED не присваивался.

```json
{
  "review": "2.58.220 TIME-03 release delta",
  "verdict": "APPROVED_FOR_DEPLOY",
  "release": "2.58.220",
  "candidate": "d03027b1bc3811a0614c5a2e38342eb9e77c4ea5",
  "content_tip": "8e05e9a4d7ae7dafba6ab4efca405149264d5ba5",
  "merge": "44bb28539d751d0a2e2942782c94c472670720bc",
  "base_rollback": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "base_content": "f80cba08ff6c444395753e77885ea2e37e2f308f",
  "product_files": [
    "services/database.py",
    "services/direct_chat_service.py",
    "services/mca_retrieval_context.py",
    "services/summary_memory.py",
    "services/turn_trace.py"
  ],
  "product_delta": "+781/-255",
  "app_version": "2.58.220",
  "schema": 48,
  "ddl": 0,
  "probe": "1acc82270",
  "harness": "0eb027f65846386412f292e9eba922da80ce0f09",
  "product_identity": "git diff da7908982..8e05e9a4 -- services handlers web = empty; config/settings.py only APP_VERSION",
  "tests": {
    "targeted_25": "25 passed",
    "affected_366": "366 passed",
    "mandatory_386": "386 passed",
    "broad_1141": "1141 passed, 6 deselected",
    "six_pre_existing": "same 6 fail on candidate and 0fce97a14",
    "version_pin_extra": "24 files: 4 pre-existing failures, same on 0fce97a14",
    "js": "candidate 119/4, base 0fce97a14 119/4, same four files"
  },
  "mutations": {
    "R4_F0_forced_open": "killed: assert 13 == 3",
    "S4_gate_closed": "killed: required 15172/18330/20419 missing"
  },
  "assembly": {
    "manifest_dry_run": "2.58.220, previous 0fce97a14/2.58.219, dirty_tracked=false",
    "manifest_sha": "8e05e9a4 content tip; deploy-time must record actual checkout d03027b1 or actual",
    "rollback": "0fce97a14, schema 48, DDL 0, no migration/data action",
    "status": "REVIEW, verified=false, deployed=false",
    "decision_sha": "981bfa38f9e684cedb654ec8f808e1b334dd5085390f4575133b00515f122a0a"
  },
  "blocking": [],
  "residual": [
    "S2/S3 not_executed/reference_unreachable; not pass/0; RELEASE_WITH_BACKLOG",
    "S1/S4/S5/S6/vector residuals in backlog; S4 current safe, S5 2024 and S6 2022 episodes",
    "4 additional pre-existing version-pin failures, baseline-identical",
    "6 broad pre-existing failures and 4 JS pre-existing failures, baseline-identical",
    "broad 40-file sample, not full 21k",
    "no production/live/VERIFIED"
  ],
  "next_action": "DevOps deploy d03027b1 (or actual checkout) using the runbook; PM binds after deploy; no VERIFIED in this review."
}
```

## 1. Exact tree and static checks

| Проверка | Результат |
|---|---|
| `git diff --name-status 0fce97a14..d03027b1 -- services handlers web config` | ровно 6 файлов: `config/settings.py` и 5 TIME-03 product files |
| Product numstat | `+781/-255`: database +72/-8, direct_chat_service +643/-131, mca_retrieval_context +47/-71, summary_memory +16/-43, turn_trace +3/-2 |
| `git diff da7908982..8e05e9a4 -- services handlers web` | empty |
| `git diff 8e05e9a4..d03027b1 -- services handlers web config` | empty (evidence-only tip) |
| `git diff da7908982..8e05e9a4 -- config/settings.py` | 1 insertion/1 deletion; only `APP_VERSION = "2.58.220"` |
| Product blob hashes at d030 | match assembly: database `dc736070...`, direct `b6e3d9db...`, mca `3ddfe1fb...`, summary `03722fbd...`, turn_trace `72733671...` |
| DDL/schema grep | no `CREATE/ALTER/DROP` product matches; schema 48, DDL 0 |
| Flags/store/embedding/LLM/apinet | no new product path; only existing retrieval; no apinet change |
| `git diff --check` | clean |
| Secrets scan of release evidence/decision | no token/key/DSN/password match |

The release content tip product is byte-identical to candidate `da7908982` outside the expected `APP_VERSION` line. No unrelated product files.

## 2. Tests and mutations (independent)

| Batch | Command/result |
|---|---|
| targeted 25 | r5 `-k` selection: **25 passed, 45 deselected** |
| affected 366 | 15 files: **366 passed** |
| mandatory 386 | 24 module/ACL/JS-unit files: **386 passed** |
| broad 1141 | 40-file r5 set, six pre-existing nodeids deselected: **1141 passed** |
| six pre-existing | candidate **6 failed**, base `0fce97a14` **6 failed**, same nodeids/causes (`LLMError primary down/down`, `TypeError ... 'sent'`, `assert False`) |
| JS | candidate **123 files: 119 pass / 4 fail**; base `0fce97a14` **119/4**, same four files; regressions 0 |
| version-pin sweep | 24 release-touched Python tests: candidate **856 passed / 4 failed**; base `0fce97a14` **856/4**, same four |
| R4-F0 mutation | gate forced open -> `assert 13 == 3` (killed) |
| S4 mutation | current gate closed -> required `15172/18330/20419` missing (killed) |

The four extra version-pin failures are:
`tests/test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff`,
`...::test_canon_twelve_tools`,
`tests/test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged`,
`...::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`.
They fail identically on base `0fce97a14`; they are **pre-existing**, not a 2.58.220 regression. The assembly did not include these 24 files in the mandatory/broad batches; they are recorded here as a proof limitation/backlog, not a deploy blocker.

## 3. Assembly/evidence checks

- `release-2.58.220/assembly.md`: status REVIEW, verified false, deployed false; candidate/merge/content/base correct.
- `manifest-dry-run.json`: version **2.58.220**, previous **0fce97a14/2.58.219**, `dirty_tracked=false`, branch `release/time03-natural-2.58.220`, exit 0.
  - Dry-run `deployed_sha=8e05e9a4` (content tip), not the evidence-only tip `d03027b1`. Deploy-time manifest must record the actual checkout `d03027b1` (or actual), not copy the content SHA blindly. Product bytes are identical.
- `rollback.json`: target `0fce97a14`, version 2.58.219, schema 48, DDL 0, migrations none, data action none.
- `postdeploy-runbook-2.58.220.md`: health/version/schema/identity/journal/settings/chat-scope/disk and rollback; S2/S3 real probe **not required** by `RELEASE_WITH_BACKLOG`; residuals recorded.
- Decision `time03-final-release-decision.md` sha256 **981bfa38...** matches; `RELEASE_WITH_BACKLOG`, release_blocker false, verified false.
- `tests-2.58.220.json`: status REVIEW, verified false, deployed false; S2/S3 `not_executed/reference_unreachable`; S4 critical current/stale sub-checks pass; residuals explicit. No fake green gate.

## 4. Deploy admission

**APPROVED_FOR_DEPLOY.**

No blocking product defect in the delta: product is byte-identical to reviewed candidate `da7908982` outside `APP_VERSION`; targeted, affected, mandatory and broad batches pass; both mandatory mutations are killed; JS and pre-existing failures are baseline-identical. Assembly/rollback/runbook are present and honest; the decision is accurately represented as `RELEASE_WITH_BACKLOG`, with S2/S3 not pass/0 and S1/S4/S5/S6/vector residuals in backlog.

Exact deploy/rollback:
- deploy `d03027b1` or the actual authorized checkout on `release/time03-natural-2.58.220`; product bytes are the same as content tip `8e05e9a4`;
- rollback `0fce97a14`; schema 48, DDL 0; no migration/data action;
- PM binds after deploy; **no VERIFIED claim** in this review.

## 5. Residual limits

- S2/S3 real probe remains `not_executed/reference_unreachable`; it is not a product pass and not a silent 0.
- S1/S4/S5/S6/vector residuals remain backlog; S4 current-state stale safety passed, S5 2024 and S6 2022 episodes passed; S4 2026 episode remains backlog.
- 4 version-pin pre-existing failures and the 6 broad/4 JS pre-existing failures are baseline-identical, not delta regressions.
- Broad is the 40-file sample, not full 21k.
- No production, SSH, live turn or deploy was performed in this review.
