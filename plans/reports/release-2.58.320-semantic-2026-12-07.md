# Release 2.58.320 — DIRECT-CHAT-SEMANTIC-P0-01 assembly

## Assembly

- **Base (production):** `4be842f29ac744b32ca1d46238209120c533fccf` (2.58.319)
- **Candidate (approved):** `4818740d575969dc9285c62b0902fd0e62d1be8f`
  (parent is exactly the production base)
- **Branch:** `release/2.58.320-semantic`
- **Method:** fast-forward of the approved candidate onto `4be842f2`, then
  this release evidence commit.
- **Candidate/code tree:** `0c1d41ae31f156c9ee8089cfb62070b982691445`
- **Version:** `2.58.320`
- The final branch tip is the evidence commit on top of the candidate; its
  exact SHA/tree are reported with the release result.

## Diff scope (vs `4be842f2`)

27 approved files = 4 service files (`direct_chat_service`, `tool_router`,
`chat_prompts`, `prompt_registry`), 5 version-pin files, 17 test files and the
candidate evidence. This release adds one release-evidence file. No shop, web,
moderation, cleanup or delivery file is added or changed; production 2.58.319
files remain byte-identical. No schema, DDL, migration, flag, endpoint or new
mechanism.

## Version pins

`2.58.319` → `2.58.320` in exactly 5 files / 9 occurrences (already present in
the approved candidate):

- `config/settings.py` (1)
- `plans/docs/param-registry-round1025.meta.md` (1)
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Only version strings changed.

## Versioned prompt changes

- `direct.base.l1_planner` — label `l1-planner-history-span-counts`, seal
  `eb9f2d17468f`.
- `direct.base.l2_writer` — label `l2-writer-history-counts-subject`, seal
  `654b264e5a3f`.
- `FACTORY_SET_SHA256_12 = 8cb8c225ad38`.
- `tests/test_evol018_prompt_audit.py` passes.

## Tests (assembled tree)

- **Wide set (23 files): 804 passed, 1 failed.** The only failure is
  `test_decision_making_round1026.py::TestBounds::test_counts_sanctioned`
  (param-registry count 768 vs 703); it fails identically on `4be842f2`.
- **Core/stand set (semantic P0, stand, rc, p0t, concurrency, E1, C2, asap7):
  245 passed.**
- **Prompt set (16 files): 363 passed, 1 failed.** The failure is
  `test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`,
  which fails identically on `4be842f2` (environment/apparatus).
- **Direct/egress/shop: 293 passed.**
- **Shop quick: 23 passed.**
- `py_compile` on changed Python: OK. `git diff --check`: clean.

## Not executed

- Live/model stand on production env + temporary DB: not executed in this
  assembly environment (no configured provider). Reviewer runs it after
  deploy.
- No deploy, SSH, Gateway, live Telegram/Mini App, Stars or production DB
  action.

## Rollback

Code-only rollback to `4be842f29ac744b32ca1d46238209120c533fccf` (2.58.319).
No data or schema change to revert.
