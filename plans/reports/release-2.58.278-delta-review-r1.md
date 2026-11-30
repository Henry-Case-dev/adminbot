# Release 2.58.278 - bounded final delta review r1

Status: **APPROVED_FOR_RELEASE_PREPARATION**

Candidate: `e07b5955a53e957f15b3f924be0fdca303a14f29` (tree `b9999e3f6fdd12522da9e629525d2dea728a2fa6`)
Parent / product candidate: `4c0c13a3204b98d7d49a77d94a1dd6f7be359857` (tree `bb8ac63e117290aa838c7e2f013ecc52c1536250`, parent `2f72f41fcbe043c2d35448b06a88864aec986fe9`)
Base / deployed production / rollback: `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376` (2.58.277, tree `bd733ccb8fe57ebfddb4755e59fc2c365213c6d6`)
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-275-assembly-4059a07ade6d-53c55fb9`

Ancestry: `merge-base --is-ancestor 56fcd0a3 e07b5955a` = 0; candidate parent and 2fb ancestry also = 0.
No push, tag, deploy, SSH, restart, production read/write or live provider call was performed.

## Delta since approved UI candidate 2fb9a67d

`git diff --name-status 2fb9a67d e07b5955a` = **24 files, 1884 insertions / 86 deletions**.

- No change to previously reviewed routing/UI files: `web/`, `services/model_slots.py`, `services/llm_client.py`, `services/direct_chat_service.py`, `services/direct_l1.py`, `services/tool_loop.py`, `services/summary_llm_supervisor.py`, `services/param_catalog.py`, `services/direct_execution.py` are unchanged since `2fb9a67d`.
- The FC/production-merge content in the delta (`services/source_reader.py`, `services/factcheck_planner.py`, FC/self-diag tests and evidence, `plans/reports/release-2.58.277...`) is byte-identical to production `56fcd0a3`; the two tools status E2E files differ from production only by the 2.58.277 -> 2.58.278 version pins, and the only product difference from production in that set is `services/factcheck_service.py`.
- `services/factcheck_service.py` vs production `56fcd0a3`: **5 insertions / 4 deletions** (exactly four role kwargs; see below).
- `services/factcheck_planner.py` and all `tests/test_fc_trust_*.py` are identical to production (`git diff` empty).
- `tests/test_factcheck_*.py` vs production: only the new `tests/test_factcheck_role_routing.py` (213 insertions).
- `services/source_reader.py` and the FC tests are identical to production; their presence in the 2fb delta is the expected production 2.58.277 merge content, not a new routing/UI change.
- Version bump (5 convention files / 9 replacements) and release evidence are the only assembly-time additions.

## Version identity

- `config/settings.py`: `APP_VERSION` changed **2.58.277 -> 2.58.278**; line length is unchanged and a byte comparison confirms only that literal differs (`old.replace('2.58.277','2.58.278') == new`). No other settings line/value changed (`git diff --numstat 4c0c13a3 e07b5955a -- config/settings.py` = `1 1`).
- Convention files and occurrence counts: `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1), plus `config/settings.py` (1) = **5 files / 9 occurrences**.
- Runtime probe: `config.settings.APP_VERSION` = `2.58.278`; `services.deploy_identity._runtime_app_version()` = `2.58.278`.
- No historical `2.58.277` remains in product code; only the prior release reports contain it.

## Factcheck role classification (R2-FC-01)

The previously deferred R2-FC-01 is now implemented by this candidate; it was not part of the UI delta and is closed here, not left open.

Exact sites in `services/factcheck_service.py` (current line numbers):

- `:3913` stage2 `self.llm.generate(... role="service")`
- `:3990` tool loop `chat_with_tools(... role="service")`
- `:4007` plain analysis `self.llm.generate(... role="service")`
- `:4987` temporal verbalizer `self.llm.generate(... role="answers")`

All four use the already reviewed `llm_client` `role` transport (`generate` / `chat_with_tools`); no second resolver or transport was added. Diff versus production is exactly **5 insertions / 4 deletions**.

`tests/test_factcheck_role_routing.py`: **5 passed**. It contains AST assertions that directly require the four `role=` kwargs and functional fakes that record the kwargs; removing a `role` keyword leaves the AST assertion with `None` and the functional assertion without the role, so the test fails. I verified the current AST roles and an in-memory removal of the four keywords (all four role values disappear). The test is a real behavioral/AST oracle, not a source-presence-only check.

## Preservation

- No `prompts/`, `media/`, `services/factcheck_prompts.py` or `services/summary_prompts.py` change in the release delta.
- No embedding identity/vector-storage file change; `gemini-embedding-001`/3072 and stored vectors are untouched.
- No new limits, budgets, quotas or context cuts; the role delta is only the four kwargs and the routing/UI files are unchanged since the approved `2fb9a67d`.
- No `.cache` path, migration, DDL, SQL or schema file appears in `git diff --name-only 56fcd0a3 e07b5955a`.
- No unrelated product route/file change: the 2fb delta contains only FC production-merge content, the four role kwargs, the role test, the convention version pins and evidence.

## Release evidence accuracy

`plans/reports/release-2.58.278-combined-predeploy-evidence.md` was checked against the actual tree:

- Base/candidate/tree/parent identities match exactly (verified above).
- Changed-file table: **56 files** for base -> product candidate, matching `git diff --name-only 56fcd0a3 4c0c13a3` (56); `git diff --shortstat` = 56 files, 4912 insertions, 296 deletions.
- `factcheck_service` 5/4, planner and FC tests empty, `test_factcheck_*` only the new role test, prompts/media empty, version numstat 1/1: all match.
- Referenced review artifacts are not copied by the assembly. Their exact blobs were verified:
  - `169cb8ab...:plans/features/model-routing-ux-01/evidence/review-r2/review-ui.md` -> `0CDC0F072BF421C9555E0F2A5C5370D3BDA1F45705D4C1C500B330ABA43ED433`
  - `b4d59fc5...:plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/review-r2.md` -> `35043157CDAA5278EF85E188CC84A7CFA2C996AB86CE5A36B3615DC7821F1462`
  - `c1e49147...:plans/reports/release-2.58.277-delta-review-r1.md` -> `3782B3C9BFE77F601A3F243A3B8F4AB411E5F6BAE6C0FBD3C42BCE9F761D414D`
- Non-claims are accurate: no combined review, push/tag/deploy, production identity/live behavior or post-deploy check is claimed.

## Verification run on the committed tree

```
13-file routing+FC batch
→ 418 passed, 3 warnings in 74.98s  (exit 0)

tests/test_factcheck_*.py (28 files)
→ 626 passed, 2 warnings in 31.85s  (exit 0)

tests/test_factcheck_role_routing.py
→ 5 passed in 4.27s  (exit 0)

python -m compileall -q services web web/api config handlers tools
→ exit 0

node --check web/app.js
→ exit 0

git diff --check
→ exit 0

git merge-base --is-ancestor 56fcd0a3 e07b5955a
→ exit 0
```

The 418 and 626 counts match the assembly evidence; the time differences are run-to-run noise.

## Deployment safety

- No migration, DDL, schema or SQL change in the release delta.
- Rollback target `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376` exists, has `APP_VERSION = "2.58.277"`, and is an ancestor of the candidate.
- The candidate tree is the exact assembled `e07b5955a` with the version bump and evidence only on top of product candidate `4c0c13a32`.
- This review does not verify production identity/effective state or deployment; those remain post-deploy checks.

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION** for `e07b5955a53e957f15b3f924be0fdca303a14f29`.

The previously deferred R2-FC-01 is implemented at the four factcheck sites and covered by a real AST/functional test; it is not a remaining gap in this release. The UI delta stays as approved. No blocking delta, preservation, version, test or deployment-safety finding was found.