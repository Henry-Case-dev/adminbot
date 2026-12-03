# Independent release review — 2.58.305

**Date:** 2026-12-04
**Reviewer:** independent adversarial release gate
**Candidate (product freeze):** `f892c035801f75370f6ce40cc44b4ec5812420e3`
**Release branch tip:** `bb7522a38177c8210b98ae357a9530d80d5aa892` (docs-only assembly commit over the freeze)
**Release worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-305-b0da0cc08c8f-ff23973b`
**Base:** `85e0a1d68141222435e2d6c4ac29ee1496c82ee9` (2.58.304 product freeze; independently APPROVED_FOR_DEPLOY in `plans/reports/release-2.58.304-review.md`, commit `668e97986`; delivered to production per `plans/reports/release-2.58.304-delivery.md`, commit `f67ee2f60`)
**Payload:** approved exec follow-up `500df8ef2fc08435ab2d2fe7b591924f589a8831` (r5 APPROVED, review commit `4fba382bf`)

## Verdict: APPROVED_FOR_DEPLOY

The release is a clean real-merge of the already-approved production-exec follow-up
onto the live 2.58.304 product line, plus the 2.58.305 version bump and docs.
Merge parents, file scope, version propagation, prompt pins, schema identity and
the targeted/simulation/broad test sets reproduce independently. The documented
deploy and rollback sequence is executable and was simulated end-to-end,
including the manifest producer before restart and `--effect rollback`.

One non-blocking pre-existing test flake was reproduced and root-caused (F-1).
It is in the deploy-identity test, **not** in the version contract, and is not
introduced by this release. One docs/ops sequencing note (F-2) should be applied
during delivery: 2.58.304 is confirmed live, so the plan's rollback target is
correct; the plan should state that explicitly and verify `previous_sha`.

No deployment, restart, production mutation or live Telegram send was performed
by this review. Production was only read over HTTP (healthz).

---

## 1. Merge integrity — PASS

* `git rev-list --parents -n 1 5309f6043` = `85e0a1d68` + `500df8ef2` exactly;
  no third parent, no rebase.
* `git diff --stat 85e0a1d68..5309f6043` = **7 files** — exactly the exec
  follow-up: `services/direct_chat_service.py`, `services/managed_directives.py`,
  `services/response_extent.py`, `services/shop_execution.py`,
  `tests/test_prod_exec_followup_2026_12_04.py` (new),
  `tests/test_shop_task_delivery_state.py`,
  `plans/reports/prod-exec-followup-2026-12-04.md` (new).
* `git diff 500df8ef2..5309f6043 -- <the six exec files>` is **empty**: the
  merge took the approved follow-up tree for every payload file; no manual
  conflict resolution altered it. The merge keeps 2.58.304's vote work
  (`services/action_grants.py`, `shop_grants.py`, `shop_vote_lifecycle.py`,
  `shop_votes.py`, vote harness/tests are absent from the merge diff).
* `f892c0358` has exactly one parent (`5309f6043`), tree
  `fb594ae216ef490fbd487c8cc6be98eb59cfc38a` — the product freeze stated by the
  assembly. `bb7522a38` has exactly one parent (`f892c0358`) and changes only
  `plans/reports/release-2.58.305-assembly.md`.
* `git diff --name-status 85e0a1d68..f892c0358` = **12 files**: the 7 exec files
  above + the 5 version-pin files (`config/settings.py`,
  `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`,
  `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`).
  Nothing else: no `web/`, `handlers/`, prompts/registry, `config/test_environment.py`,
  payments/Stars, flags or schema files. No conflict markers.
* The exec branch was based on `b0890864c` (2.58.303), so a fast-forward was
  impossible; the real `--no-ff` merge is the correct form. The vote files that
  differ between `b0890864c` and `500df8ef2` are resolved in favour of the
  2.58.304 tree (the merged tree has no vote-file diff vs `85e0a1d68`).

## 2. Version — PASS (with one non-blocking test flake, F-1)

* `APP_VERSION = "2.58.305"`; exactly **5 files / 9 occurrences**:
  `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1,
  `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3,
  `tools/ui_mod_acl_m4b3_status_e2e.py` 1. `git grep -c "2.58.305"` confirms
  the counts; `git grep "2.58.304"` finds no code/test expectation (only the
  assembly report's historical wording).
* `tests/version_contract.py::assert_version_contract()` passes: runtime
  `APP_VERSION`, the `config/settings.py` declaration, the release meta and the
  `__APP_VERSION__` Mini App marker agree. `tests/test_q07_field_stats.py` —
  **10 passed**. The oracle is independent: a wrong runtime/declared/meta
  version fails it.
* The bump commit `f892c0358` is **9 insertions / 9 deletions** in exactly those
  five files; it changes no other line. No stray historical bump.

### F-1 (non-blocking; pre-existing; test-only) — deploy-identity test flake

**Symptom:** the builder saw the first full-file run of
`tests/test_release_manifest.py` as `19 passed, 1 failed`
(`test_moved_checkout_after_manifest_is_mismatch_with_both_shas`), then `20 passed`
in isolation and on rerun. This is **not** the version contract (which is
`tests/version_contract.py`, above) and **not** a file-ordering artifact.

**Independent reproduction:** full-file runs in the release worktree produced
**2 failures in 11 runs** (`19 passed, 1 failed`); the test passes **3/3** in
isolation. The failure is `record["code"] == "verified_running_checkout"` instead
of the asserted `"mismatch"`.

**Root cause (deterministic probe):** the test creates a post-manifest commit
immediately. Git commit timestamps have **second** granularity, while the
manifest's `deployed_at` has microseconds. When the commit lands in the next
second, `services/deploy_identity._collect_identity` sees
`head_commit_dt > manifest_deployed_at` and the manifest SHA is an ancestor of
the checkout, so it intentionally classifies the checkout as
`manifest_stale` → `verified_running_checkout` (`deployed_sha=None`). When both
land in the same second, it returns the asserted `mismatch`/`sha_conflict`.
Probe with fixed commit dates: `same-second → mismatch`; `+2 s →
verified_running_checkout / manifest_stale / checkout_newer_than_manifest`.
The on-disk test and the two modules (`services/deploy_identity.py`,
`tools/release_manifest.py`) are **byte-identical to `85e0a1d68`**, so the
flake is pre-existing in the approved 2.58.304 (that review's 20/20 was a lucky
run), not a 2.58.305 regression.

**Impact:** an intermittent red in a release-gate suite; it does not affect the
deployed identity path, because the deploy sequence writes the manifest once and
restarts without a post-manifest commit. **Do not** treat `19/20` as a 2.58.305
version failure. Recommended follow-up: force `GIT_COMMITTER_DATE`/`GIT_AUTHOR_DATE`
in the test or assert both valid outcomes (`mismatch` same-second,
`verified_running_checkout` after the second), or add a small tolerance to the
stale check.

## 3. Prompt pins / seals — PASS, no laundering

* `factory_set_fingerprint() == FACTORY_SET_SHA256_12 == e55b2833e4bf`.
* `FACTORY_REVISION_SEALS["shop.task_plan"] == ("shop-task-plan-04", "fdb020f0d8d8")`;
  `FACTORY_REVISION_LABELS["shop.task_plan"] == "shop-task-plan-04"`.
* Actual `sha12(services.shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT) == fdb020f0d8d8`
  — the seal matches the shipped prompt bytes.
* `git diff --name-only 85e0a1d68..f892c0358 -- services/prompt_registry.py
  services/shop_task_plan.py services/prompts` is empty; no `FACTORY_*` change.
  Pins were not recomputed because no prompt bytes changed; they still equal the
  2.58.304 shipped values.

## 4. Schema / DDL — PASS (code-only, v59)

* `services/database.py` blob `afd16c5dbf6e4eee6033b45f0888783196693fe2` is
  byte-identical to `85e0a1d68`.
* `SHOP_CLAIMS_SCHEMA_VERSION = 59`, `DIRECTIVES_SCHEMA_VERSION = 54`,
  `ACTION_GRANTS_SCHEMA_VERSION = 52` — unchanged.
* No added `CREATE TABLE|ALTER TABLE|CREATE INDEX|DROP TABLE|MIGRATION_STEP|
  SCHEMA_VERSION` line anywhere in the `services` diff. The exec follow-up uses
  existing columns and in-memory `DirectiveStepContext.expires_grace_seconds`
  only.
* No migration, no backup/restore requirement; rollback is code-only on v59.

## 5. Tests — PASS (independent runs, project venv)

| Set | Result |
|---|---|
| `tests/test_prod_exec_followup_2026_12_04.py` | **61 passed** |
| `tests/test_vote_simulation_acceptance.py` | **25 passed**, 0 xfail/xpass |
| Targeted vote 6 files (lifecycle, simulation, action grants, handlers, store, effects) | **111 passed** |
| Targeted exec 6 files (managed_directives, schedule_calendar, prod_agentic, shop_task_delivery_state, shop_agentic_execution, new) | **197 passed** |
| Broad `-k "shop or vote or grant or managed_directive or schedule_calendar"` — candidate `f892c0358` | **815 passed, 4 failed**, 24517 deselected |
| Same broad — base `85e0a1d68` (detached temp worktree) | **815 passed, 4 failed**, 24456 deselected |
| `tests/test_q07_field_stats.py` | **10 passed** |
| Prompt audit (`test_evol018_prompt_audit`, `test_p0_prompts_core`, `test_expression_isolation_followup`) + `test_task_plan_prompt_pins_match_registry` | **24 passed + 1 passed** |
| `tests/test_release_manifest.py` | **20 passed** on reruns; flake F-1 above |
| `compileall` on the 10 changed `.py` files; `git diff --check 85e0a1d68..HEAD` | exit 0; exit 0 |

* The four broad failures are the **same four node IDs on candidate and base**:
  `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
  and three `tests/test_shop_union_grants.py` union tests
  (`grant_unavailable`/`enqueued=False` with a fixed `NOW` behind real time).
  No new failure relative to the baseline. The 61-test deselection delta is the
  new exec suite; those 61 are all selected and pass on the candidate.
* Test selection is honest: the sets named in the release checklist were run;
  the baseline comparison used the exact same `-k` expression; no test was
  deleted or xfailed to obtain green.
* The r5 review already proved RED on the base (`b0890864c`: 18 failed / 4
  passed for the new file) and GREEN on the payload; this release review did not
  re-litigate that logic, it re-ran the suite on the merged candidate.

## 6. Deployment / rollback — PASS, with a sequencing/ops condition

**Premise verified:** production `https://admin-bot.duckdns.org/healthz` is
HTTP 200 `{"status":"ok","version":"2.58.304"}`; the delivery report records
2.58.304 live at `85e0a1d68` with `verified_deployed`, `previous_sha=f25732a2f`
(2.58.303). 2.58.305 is therefore a normal next release on the live line, and
the rollback target `85e0a1d68` is the actual previous release.

**Steps are executable in order:** publish `release-2-58-305`; on production
`git fetch origin --prune` → `git checkout -B release/2.58.305 f892c0358` →
`git rev-parse HEAD` = `f892c0358` → `venv/bin/python tools/release_manifest.py`
(deploy, **before** restart) → verify `.deploy/release.json`
(`deployed_sha=f892c0358`, `version=2.58.305`, `effect=deploy`) →
`systemctl restart admin_bot` → post-deploy checks. The branch's docs-only tip
`bb7522a38` is not checked out; the plan explicitly does not use
`git pull --ff-only`.

**Independent simulation of the sequence** (temp git repo, real
`tools/release_manifest.py` CLI and `services/deploy_identity.py`):
2.58.305 deploy writes `deployed_sha=2.58.305`, `previous_sha=85e0a1d68`,
`previous_version=2.58.304`; identity is `verified_deployed` when the running
process is the 2.58.305 tree and started after the manifest. Rollback checkout
to `85e0a1d68` + `--effect rollback` writes `deployed_sha=85e0a1d68`,
`version=2.58.304`, `effect=rollback`, `previous_sha=<2.58.305>`; the identity
is again consistent after the 2.58.304 process restarts. The CLI supports
`--effect rollback` and writes the manifest atomically.

**Conditions / notes (non-blocking):**
1. Deploy only after 2.58.304 is live (now true); if 2.58.304 were not live,
   `previous_sha` would be 2.58.303 and the documented rollback to `85e0a1d68`
   would be a forward deploy, not a rollback. F-2: add this sentence and verify
   `previous_sha == 85e0a1d68` in the pre-restart manifest check (the 2.58.304
   delivery did check it).
2. Do **not** advance the production checkout past `f892c0358` before/after the
   restart. A commit after the manifest (e.g. the docs-only `bb7522a38`) is
   intentionally classified `verified_running_checkout`/`manifest_stale` with
   `deployed_sha=None`, so the post-deploy identity check would not show the
   frozen SHA. The plan pins `f892c0358`, which avoids this.
3. The assembly's “2.58.304 currently under independent review” dependency note
   is stale: 2.58.304 is reviewed and delivered. No rebase is needed.

**Behaviour risk of the exec follow-up for live users** (all code-only, no
migration; the r5 matrix is unchanged):

* **Interval schedules mid-flight:** an existing interval directive gets the
  bounded term grace (`min(period, 300) s`). Its last slot at/after
  `expires_at` can now run; a genuinely missed slot (the following grid slot
  has arrived) still expires, so no late/out-of-order run. An unbounded
  `max_runs` directive can get one extra occurrence within the grace bound;
  weekday intervals can stay `active`/order `EXECUTING` until the next weekday
  slot. This is the intended DEF-1 fix; on rollback the old last-slot loss
  returns. No data loss.
* **Live directives in `EXECUTING`:** a multi-run paid task now stays the
  honest `EXECUTING` until the directive is terminal instead of being marked
  `DELIVERED` after run 1. A paid task that delivers 1 of N and then
  expires/fails settles `DELIVERED` with no partial refund/attention — a
  pre-existing product residual, not a regression. On rollback the old early
  `DELIVERED` returns; order rows are readable by both codes.
* **Multi-message direct replies:** only an explicit separate-message request
  triggers splitting; negatives/ambiguous wording fail closed to one message.
  The same `_send_direct_answer` primitive is called per part (no second send
  path); `rich`/`lore`/`deep_research` stay single; a failed or cancelled part
  stops the batch. Residuals (accepted in r5 and documented): the line-list
  fallback can over-split a multi-line artifact, parts pass
  `style_outcome=None`, and the ledger/`remember_bot_reply` store the full
  answer under the first id. The remaining detector misses are safe singles
  (double negation, English adversative, quote-awareness, and a nearby
  “не надо одним/объединять/склеивать” over-suppression).

## 7. Scope — PASS

Only the 12 files listed in §1 differ from the live 2.58.304. No Stars/payment
path, flags, schema, prompts, handlers or web UI changed. No hidden endpoint,
no live send, no production mutation.

## 8. Findings

| ID | Severity | Finding | Status |
|---|---|---|---|
| F-1 | non-blocking (pre-existing, test-only) | `test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas` is a real second-granularity timing flake (2/11 full-file runs, 19/1); same-second passes, +1 s returns `verified_running_checkout`. Test/modules byte-identical to 2.58.304; not the version contract, not an ordering artifact. | Disclosed; fix in a follow-up, not a 2.58.305 blocker. |
| F-2 | non-blocking (docs/ops) | Assembly says 2.58.304 is “under review” (it is delivered); pre-restart manifest check omits `previous_sha == 85e0a1d68` and the explicit “deploy only after 2.58.304 live” line. | Apply wording/check during delivery; rollback target is correct because 2.58.304 is live. |
| F-3 | non-blocking (cosmetic) | `tests/test_q07_field_stats.py` docstring says “Прод-база: `aa4e9098a` (2.58.305)”; `aa4e9098a` is the 2.58.255 release commit, not the 2.58.305 freeze. The hash was already stale in 2.58.304; the version label is the only bumped part. | Not a contract oracle; clean up when convenient. |
| R-1 | residual (r5, accepted) | DEF-1 grace can run a post-term slot within `min(period,300) s`; unbounded `max_runs` can get one extra occurrence; weekday intervals can stay `EXECUTING` longer. | Intended bound; documented. |
| R-2 | residual (r5, accepted) | Paid 1-of-N multi-run expires as `DELIVERED` without partial refund/attention. | Product decision, pre-existing. |
| R-3 | residual (r5, accepted) | Direct split: line-list over-split of artifacts, `style_outcome=None` on parts, ledger under first id; fail-closed single for double negation/English adversative/quotes/nearby “не надо одним”. | Safe direction; live Telegram E2E remains a post-deploy acceptance step, not a deploy gate. |

## 9. Bottom line

The candidate is the approved exec follow-up on the live 2.58.304 line with the
2.58.305 version bump and docs; merge, scope, pins, schema and tests are sound,
and no new failures exist vs the base. **APPROVED_FOR_DEPLOY**, subject to the
ordinary delivery sequence: confirm 2.58.304 live (already confirmed), write the
manifest before the restart, verify identity/version/schema/pins, and use
`--effect rollback` if rollback is needed. F-1/F-2/F-3 and R-1..R-3 are
non-blocking and honestly disclosed; do not read the `19/20` deploy-identity run
as a 2.58.305 version failure.