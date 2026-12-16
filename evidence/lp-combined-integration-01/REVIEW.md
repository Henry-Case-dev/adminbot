# Independent review — LP-COMBINED-INTEGRATION-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d83d766b0ffePBZ0KGQ27897Ls` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-lp-combined` at evidence HEAD
> `01ae031c4dd8d97f247ae21e2543497c4e91d71f`.

## Verdict: APPROVED as combined integration review candidate; NOT READY TO SHIP

**Exact candidate:** `239d43f84ac2464989c8c8cda3bcade3f0c764ae`
**Evidence HEAD:** `01ae031c4dd8d97f247ae21e2543497c4e91d71f`
(branch `integration/lp-combined-2026-12-15`)
**Recommended `review_ref`:** `evidence/lp-combined-integration-01/REVIEW.md`
No files modified by Reviewer.

## Verified independently

- **Merge fidelity:** all claimed slices present in tree/evidence
  (universal/self-code/residual, shop checkout UX, prompt library, backup,
  watchdog, vision, dream, latency, checkup, sqlite, deployed P0 release
  2.58.351 and P0AB/C/D/E). No conflict markers/`.orig/.rej`; no tests deleted.
  Inspected shared files `handlers/shop_panel.py`, `services/shop_panel.py`,
  `services/shop_panel_store.py`, `services/chat_prompts.py`,
  `services/shop_store.py`, `services/shop_votes.py`,
  `services/shop_vote_lifecycle.py`, `services/shop_execution.py`,
  `services/llm_client.py`, `services/summary_llm_supervisor.py`,
  `services/mca_experience_jobs.py`, `web/app.js`, `README.md`. Conflict
  resolutions in `CONFLICTS.md` correspond to code: preserved
  `asyncio.to_thread`/`run_async`, P0AB spool/lease/reconciliation, shop UX
  expiry/lease, P0C capability/circuit + latency stats, `transport_stats`
  compatibility.
- **Schema:** `user_version=65` additive nullable
  `mca_incidents.job_evidence_json` guarded by `PRAGMA table_info`, idempotent;
  shop schema stays 56 (`shop_runtime_cursors`, `idx_shop_orders_status_order`).
  `tests/test_lp_combined_integration_01.py` checks v64/shop56 -> v65/shop56
  preserving shop/panel data and rerun no-op;
  `checks/schema-migration-rollback.txt` confirms old 2.58.351 code opens v65
  (does not read column) — code-only rollback schema-safe.
- **Prompts:** `prompt_registry.py` factory `1ade908a92cc`, labels
  `shop-moderation-intent-10`/`edit-intent-06` preserved, `seal_integrity {}`;
  audit pin `401/96/94/2/0` consistent in
  `docs/prompt-versioning-contract.md` and `tests/test_evol018_prompt_audit.py`;
  `checks/prompt-audit.txt` 12 passed. `_AUDIT_TREE_MAX_FILES` 400->512 is a
  test traversal ceiling (test fails at limit), not product limit; artificial
  product limits in affected area removed (`FREE_TASK_GOAL_MAX` no longer cuts
  goal; cycle detection in `direct_execution.py` based on absence of
  progress).
- **Tests/evidence:** `TESTS.md` numbers match logs in `checks/` (P0 new 78;
  P0AB 405; P0/LLM 331+2; P0D 491; P0E 222; vision 269+38skip; combined
  420+38skip; shop broad 2326/0; fixes 129; moderation 580+5; direct/RLR
  1130+15; parity 326+6+1skip; backup 429; watchdog 231+2; dream 349; checkup
  558; universal 239; JS 134/20; node/compileall/import/diff OK). Failures
  match base-identical lists; all 20 JS failures in base list (candidate-only
  0). No secrets in evidence logs (only test placeholder).
- **Gaps honest:** production deploy/restart/writes/real Telegram/Stars/
  providers/live APINet/LLM smoke not run; live P0A vote outcome separate
  follow-up. `plans/workflow.db`/AGENTS unchanged.

## Blocking for release/deploy (not for integration candidate acceptance)

1. **Version collision `2.58.351`.** Candidate has different code/prompt
   identity (`1ade908a92cc` vs deployed P0 `487057e586e7`; schema v65 vs v64)
   while still `APP_VERSION="2.58.351"` (`config/settings.py:3649`,
   `plans/docs/param-registry-round1025.meta.md:3`, `README.md:219,229`,
   combined README). `CHANGELOG.md:5-11` describes deployed P0 release and says
   no global DDL/user_version stays 64 — wrong for combined v65 and omits
   merged changes. Before deployment/release: bump to next version (e.g.
   2.58.352) in settings/meta/README/combined README; add separate CHANGELOG
   entry for combined release (v65, fingerprint `1ade908a92cc`, rollback note)
   preserving 2.58.351 history; recheck version_contract/import smoke. Do not
   reuse 2.58.351 for release/health/identity until then.
2. **Missing combined rendered visual acceptance.** `GAPS.md:12-15` honestly
   notes no new combined browser run; used approved slice evidence + JS/node
   checks. Combined merges shop UI, prompt library UI and system panels and
   auto-merges `web/app.js`/`index.html`/`app.css`. Required as part of
   SHOP-UNIVERSAL-ACCEPT-01/release before deploy: Playwright + independent
   Browser Use by separate authorized non-authoring executor on combined
   candidate for representative shop checkout lifecycle, prompt
   inheritance/version card, status/system UI, save/reopen/reload/errors,
   desktop/mobile/Mini App. Integration task may not have visual_scope, but
   release cannot proceed without this.

## Russian outcome

Merged-кандидат по составу, конфликтам, схеме, промптам и тестовому evidence
можно принять как integration candidate; для production release обязательны
version bump/CHANGELOG-консистентность, combined visual acceptance и
применимая live-приёмка SHOP-UNIVERSAL-ACCEPT-01.
