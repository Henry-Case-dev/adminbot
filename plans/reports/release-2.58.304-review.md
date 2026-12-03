# Independent release review — 2.58.304

**Date:** 2026-12-04
**Reviewer:** independent adversarial release gate
**Candidate (product freeze):** `85e0a1d68141222435e2d6c4ac29ee1496c82ee9`
**Release branch:** `release-2-58-304` (tip at review start `023a3ed75`, docs-only assembly commit on top of the freeze)
**Base production:** 2.58.303, delivery tip `b0890864c` (product freeze `f25732a2f`)
**Underlying fixes:** `fix/vote-rec-01-2026-12-04` / `5fe13292e` (already independently approved in `plans/reports/review-vote-fixes-2026-12-04.md`)
**Worktree reviewed:** `...\RELEASE-2-58-304-009e2267c2da-69dabbdd`

## Verdict: APPROVED_FOR_DEPLOY

The candidate is a clean merge of the three approved vote fixes onto the production 2.58.303 line, with only the version bump and documentation on top. Merge parents, file scope, shared-test-file provenance, version propagation, prompt pins, schema identity and the targeted/simulation/broad test sets all reproduce independently. The documented deploy and rollback steps are executable and were verified end-to-end against a real git checkout, including `verified_deployed` identity for both directions. No blocking defect was found.

No deployment, restart, production mutation or live Telegram send was performed by this review.

---

## 1. Merge integrity — PASS

* `247dc049a` parents are exactly `b0890864c` (2.58.303 delivery tip) and `5fe13292e` (approved vote fixes). Tree `9198f81013ce…`.
* `85e0a1d68` has exactly one parent, `247dc049a`; tree `4100833b5fde…`.
* `git diff --shortstat b0890864c 85e0a1d68` = **14 files, 2097 insertions, 42 deletions**:
  * product: `services/action_grants.py`, `services/shop_grants.py`, `services/shop_vote_lifecycle.py`, `services/shop_votes.py`;
  * harness/tests: `tests/support/vote_simulation.py` (new), `tests/test_vote_simulation_acceptance.py` (new), `tests/test_action_grants.py`, `tests/test_shop_vote_lifecycle.py`;
  * version bump: `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`;
  * docs: `plans/reports/vote-rec-fix-2026-12-04.md` (new).
* Nothing outside that set. No `web/`, handlers, flags, prompts, payments/Stars, or schema files.
* The exec-followup tip `a08100cbf` is **not** an ancestor of the candidate. The simulation test-only branch tip `1d4099a34` is **not** an ancestor either; its versions of the four shared test files differ materially (e.g. 570 vs 916 lines in the acceptance suite), so the release carries the fix-branch edition, not the test-only branch.
* Branch tip `023a3ed75` is one docs-only commit over the freeze; `git diff --name-only 85e0a1d68 023a3ed75` is exactly `plans/reports/release-2.58.304-assembly.md`. Deployment is explicitly pinned to `85e0a1d68`, so the assembly report cannot affect the deployed product.

## 2. Shared test files / simulation harness — PASS

* `git diff --quiet 5fe13292e 85e0a1d68 -- tests/test_vote_simulation_acceptance.py tests/support/vote_simulation.py tests/test_action_grants.py tests/test_shop_vote_lifecycle.py` → exit 0 (byte-identical).
* No `xfail` in those four files (`git grep xfail` → no matches), so VOTE-REC-01 / GRANT-WINDOW-01 / VOTE-SELFCLOSE-01 are genuinely green, not skipped.
* `_install_grant_clock` is present at `tests/support/vote_simulation.py:451` (definition) and `:502` (install).
* `pytest tests/test_vote_simulation_acceptance.py` → **25 passed**, 0 xfailed/xpassed (13.34 s, project venv).
* No test files were deleted. The one renamed lifecycle test (`test_poll_unavailable_is_honest_rejection` → `test_poll_unavailable_before_self_close_is_honest_rejection`) keeps the pre-close `poll_unavailable` case and its assertions; the new self-close cases were added separately, so coverage increased rather than being replaced.

## 3. Version contract — PASS

* `APP_VERSION = "2.58.304"` in `config/settings.py`; exactly **5 files / 9 occurrences**, matching the 2.58.303 template:
  `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1.
* `git diff --numstat 5fe13292e 85e0a1d68` = 9 insertions / 9 deletions in exactly those five files (`config/settings.py` 1/1 etc.); the bump commit changes no other line.
* No `2.58.303` remains in those five files. Historical `2.58.303` strings in reports and the simulation docstring were intentionally not bumped.
* Oracle is independent and meaningful: `tests/version_contract.py` compares runtime `APP_VERSION`, the source declaration, the release meta and the `__APP_VERSION__` marker; `tests/test_release_manifest.py` → **20 passed**; `tests/test_q07_field_stats.py` → **10 passed**.

## 4. Prompt pins / seals — PASS, no laundering

* `factory_set_fingerprint() == FACTORY_SET_SHA256_12 == e55b2833e4bf`.
* `FACTORY_REVISION_SEALS["shop.task_plan"] == ("shop-task-plan-04", "fdb020f0d8d8")`; label matches.
* `git diff --name-only b0890864c 85e0a1d68` contains **no** prompt/registry files (`services/prompt_registry.py`, prompt assets, factory sets untouched). The only "registry" name in the diff is the version meta document.
* Prompt audit tests: `test_evol018_prompt_audit.py` + `test_p0_prompts_core.py` + `test_expression_isolation_followup.py` → **24 passed**; `test_task_plan_prompt_pins_match_registry` → **1 passed**.
* Because the pins are unchanged *and* the diff contains no prompt bytes, a recomputed pin cannot be hiding a prompt change.

## 5. Schema — PASS (code-only, v59)

* `services/database.py` blob is byte-identical to the base on both refs: `afd16c5dbf6e4eee6033b45f0888783196693fe2`.
* `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52`, `SHOP_CLAIMS_SCHEMA_VERSION = 59` — unchanged.
* Zero added `CREATE TABLE|ALTER TABLE|CREATE INDEX|DROP TABLE|MIGRATION_STEP|SCHEMA_VERSION` lines in the `services` diff.
* The vote fixes reuse existing columns (`action_managed_actions`, `action_grants.expires_at`) and runtime transitions. No migration, no backup/restore requirement.

## 6. Tests — PASS, identical pre-existing failures

Independent runs in the freeze worktree with the project venv:

| Set | Result |
|---|---|
| Targeted 6 files (vote lifecycle, simulation, action grants, handlers, store, effects) | **111 passed** |
| `tests/test_vote_simulation_acceptance.py` | **25 passed**, no xfail |
| Broad `-k "shop or vote or grant or managed_directive or schedule_calendar"` on candidate | **815 passed, 4 failed**, 24456 deselected (144 s) |
| Same four failing nodes on base `b0890864c` (temp detached worktree) | **4 failed, identical reason** (full-base 786/4 is the assembly count, not re-run in full here) |
| `tests/test_release_manifest.py` | **20 passed** |
| Prompt audit (3 files) + task-plan pin test | **24 passed** + **1 passed** |
| `tests/test_q07_field_stats.py` | **10 passed** |
| `compileall` on every changed `.py` | exit 0 |

The four broad failures are exactly the same node IDs on base and candidate:

1. `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
2. `tests/test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
3. `tests/test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
4. `tests/test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`

All four fail with `grant_unavailable` / `enqueued=False` because their fixed `NOW` (2026-12-02) is behind the real clock. I re-ran exactly these four node IDs on a clean detached `b0890864c` worktree: **4 failed in 9.82 s**, same reason. They are pre-existing time-bomb tests, not regressions from this candidate. The full-base broad count (786/4) comes from the assembly and was not repeated in full here.

## 7. Deployment / rollback — PASS (steps executable; proven on a real checkout)

Verified with a real `git clone --shared` checkout, not just `--dry-run`:

* At exact `85e0a1d68`: `tools/release_manifest.py` writes `.deploy/release.json` with `deployed_sha=85e0a1d68…`, `version=2.58.304`, `effect=deploy`; `collect_identity(..., process_started_at=<after manifest>)` returns **`verified_deployed`**, `version_provenance.consistent=true`.
* At rollback target `f25732a2f`: `tools/release_manifest.py --effect rollback` writes `deployed_sha=f25732a2f…`, `version=2.58.303`, `effect=rollback`, `previous_sha=85e0a1d68…`, `previous_version=2.58.304`; identity returns **`verified_deployed`**.
* `f25732a2f` is an ancestor of `b0890864c`, has `APP_VERSION=2.58.303`, and its `services`/`config` are identical to the 2.58.303 product freeze `67b9c92a4`; the documented code-only rollback is real.
* Ordering is correct and necessary: the manifest must be produced **before** `systemctl restart admin_bot`; `deploy_identity` rejects a process that started before the manifest (`process_predates_deploy`). The assembly documents exactly this order, and also requires rewriting the manifest with `--effect rollback` before the rollback restart.
* Fetch/publish prerequisite: the production checkout must fetch the published branch and check out `85e0a1d68`; the branch tip is docs-only above that commit, so the exact product freeze is reachable.

Behavioural risks beyond the three fixed defects are bounded:

* **Forward deploy, in-flight grants:** grants issued under 2.58.303 keep their old duration-only expiry; the fix is not retroactive. A vote already in flight at deploy can still expire/refund exactly as it would have on 2.58.303. Not a regression.
* **Rollback, extended grants:** vote grants extended by 2.58.304 remain in the DB; the old code accepts them until expiry (no data loss). Pre-registered/pre-consumed votes or a self-closed poll that the new code would resume/tally will fail closed under the old code with refund, as documented.
* **Self-close with unknown native total:** when `stopPoll` fails after `closes_at` and no closed snapshot exists, durable ballots are authoritative and the native-total mismatch guard is skipped (there is no way to obtain the aggregate). A crash that lost `poll_answer` updates could therefore tally fewer ballots than the native poll had. This is the deliberate trade-off of the approved fix; the alternative was the original wrong refund. Membership is still verified and a known native total still enforces the strict mismatch check.
* **Grant/poll policy hot-raise edge:** the grant lifetime is computed from the then-current `poll_seconds` at grant issue; a policy raise or publication delay beyond `duration + margin` can still expire the grant. Result is the existing fail-closed `grant:grant_expired` + one refund, already covered by the genuine-outage simulation. Prior review documented this.
* **Self-close timing margin:** `closes_at` is derived from row-creation time while Telegram `open_period` starts at `send_poll`, so a transient `stopPoll` failure in the sub-second gap could take the self-close branch slightly before Telegram's own close. Window is small, pre-existing in the close scheduling, and the old behaviour was a refund in every such case.

## 8. Scope — PASS

* No product change beyond the four approved services files; no Stars/payment changes, no new flags, no schema/DDL, no UI/route change, no prompt/registry change, no background job/scheduler change.
* Version bump and two documents are the only additions on top of the approved fixes.
* Merge is a true `--no-ff` boundary preserving both parents; no unrelated commits from `fix/prod-exec-followup-2-58-303` or `test/vote-simulation-acceptance-2026-12-04`.

## Findings

### R304-01 (non-blocking, evidence accuracy): assembly `git diff --check` claim not reproducible

* **Expected (assembly §5/§11):** `git diff --check b0890864c HEAD` → exit 0.
* **Actual:** `git diff --check b0890864c 85e0a1d68` exits 2. The two new harness files are stored with CRLF and `tests/support/vote_simulation.py` line 1 also carries a UTF-8 BOM:
  * `tests/test_vote_simulation_acceptance.py`: 916 CRLF lines in the blob (all added lines flagged);
  * `tests/support/vote_simulation.py`: 639 CRLF lines + BOM (`+"""Isolated…`).
* **Impact:** test-only, byte-identical to the already-approved fix branch; Python/pytest accept both CRLF and BOM, `compileall` exit 0 and the 25-test simulation suite passes. No runtime/product effect and no deploy-pipeline gate uses `diff --check`. This is an inaccurate evidence statement plus a line-ending hygiene issue, not a release blocker. It should not be laundered as "diff-check clean" in the delivery record.

## Residual / post-deploy obligations

* No deployment was done here. After deploy, the documented identity/version/schema/journal/disk/smoke checks remain the DevOps obligation; `verified_deployed` can only be asserted from the deployed host.
* Live functional acceptance of self-close and paid-vote recovery (if performed) belongs to the canonical test chat only, as a separate post-deploy step, not the deploy gate.
* The four broad failures remain a pre-existing test-maintenance debt (fixed `NOW`); they are not caused by this release and should not be counted against it.