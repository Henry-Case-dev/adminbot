# Release 2.58.278 — combined local predeploy evidence

- Status: locally assembled and checked; no push, no tag, no deployment, no SSH/recon, no restart, no production read/write, no live Telegram/provider call.
- Branch: `release/2.58.278`.
- Exact assembly base: `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376` (deployed production 2.58.277), tree `bd733ccb8fe57ebfddb4755e59fc2c365213c6d6`.
- Product candidate (all routing/UI/role work, production merged): `4c0c13a3204b98d7d49a77d94a1dd6f7be359857`, tree `bb8ac63e117290aa838c7e2f013ecc52c1536250`, parent `2f72f41fcbe043c2d35448b06a88864aec986fe9` (merge of production).
- This commit adds only the version bump and this evidence file; the exact final tip/tree is the commit containing this file and is reported by the release-assembly command output.
- Rollback target for a future deployment: `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376` (2.58.277).
- No product code was rewritten at assembly time. The candidate already contained the reviewed deltas and the production merge; `git merge-base --is-ancestor 56fcd0a3 4c0c13a3` = 0.

## Commits since production (base → product candidate)

| # | SHA | Subject |
| - | --- | --- |
| 1 | `0a4a48906` | Implement model routing UX integration |
| 2 | `201e26e03` | fix(model-routing): complete ROUTE-01/02 and rebuild Models page |
| 3 | `50ae1147e` | Merge commit '30ec9a024…' into release/2.58.276 |
| 4 | `bf6bfc461` | chore(model-routing): keep factcheck service on production revision |
| 5 | `809089dce` | fix(model-routing-ui): keep routing diagnostics admin-only |
| 6 | `2fb9a67d9` | fix(model-routing-ui): render the Models page and close the task drawer |
| 7 | `2f72f41fc` | Merge commit '56fcd0a393…' into release/2.58.276 |
| 8 | `4c0c13a32` | feat(model-routing): classify factcheck stages to service/answers roles |
| 9 | this commit | chore(release): bump 2.58.277 → 2.58.278 + predeploy evidence |

## Independent reviews (referenced, not copied)

| Delta | Review commit | Artifact | SHA-256 | Verdict |
| --- | --- | --- | --- | --- |
| MODEL-ROUTING-UX-01 UI delta (candidate `2fb9a67d9`) | `169cb8abcf1c565a343c599d28a126850ad66b46` | `plans/features/model-routing-ux-01/evidence/review-r2/review-ui.md` | `0CDC0F072BF421C9555E0F2A5C5370D3BDA1F45705D4C1C500B330ABA43ED433` | `APPROVED (UI delta)` |
| FCT-221 corrective r2 | `b4d59fc5923a676f3c6029f31d8ba5b88611dd2e` | `plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/review-r2.md` | `35043157CDAA5278EF85E188CC84A7CFA2C996AB86CE5A36B3615DC7821F1462` | `APPROVED_FOR_RELEASE_PREPARATION` |
| Release 2.58.277 combined delta r1 | `c1e4914796d0b25fe1b0430f2d2855289e949c3d` | `plans/reports/release-2.58.277-delta-review-r1.md` | `3782B3C9BFE77F601A3F243A3B8F4AB411E5F6BAE6C0FBD3C42BCE9F761D414D` | `APPROVED_FOR_RELEASE_PREPARATION` |

The three SHA-256 values were recomputed from the exact blobs via `git cat-file blob <review-commit>:<path>`; the review files themselves are not duplicated by this assembly.

## Version identity

- Canonical single source: `config/settings.py` → `APP_VERSION = "2.58.278"`.
- The APP_VERSION comment/history line is unchanged; only the literal differs (0 other settings lines changed, 0 settings values changed).
- Version-only change set follows the established convention (2.58.276 → 2.58.277 used the same 5 files / 9 replacements): `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).
- Runtime probe: `APP_VERSION= 2.58.278`.
- Historical `2.58.277` strings remain only in `plans/reports/release-2.58.277-combined-predeploy-evidence.md` (previous release record).

## Exact-delta identity proofs (base → product candidate)

| Proof | Result |
| --- | --- |
| `git diff 56fcd0a3 4c0c13a3 -- services/factcheck_planner.py tests/test_fc_trust_*.py` | empty |
| `git diff 56fcd0a3 4c0c13a3 -- tests/test_factcheck_*.py` | only new `tests/test_factcheck_role_routing.py` (213 add / 0 del) |
| `git diff --numstat 56fcd0a3 4c0c13a3 -- services/factcheck_service.py` | `5 4` — exactly the four intentional role kwargs (stage2/plain/tool → `service`, temporal_verbalize → `answers`); no other factcheck change |
| `git diff 56fcd0a3 4c0c13a3 -- prompts media services/factcheck_prompts.py services/summary_prompts.py` | empty (no prompt/media change) |
| `git merge-base --is-ancestor 56fcd0a3 4c0c13a3` | exit 0 (production 2.58.277 is contained) |
| `git diff --numstat -- config/settings.py` (version commit) | `1 1` — only the APP_VERSION literal |

## Changed files (base → product candidate, `git diff --numstat`)

```
-	-	plans/features/model-routing-ux-01/evidence/fix-r2/models_desktop_editor.png
-	-	plans/features/model-routing-ux-01/evidence/fix-r2/models_desktop_initial.png
-	-	plans/features/model-routing-ux-01/evidence/fix-r2/models_mobile_390x844.png
10	0	plans/features/model-routing-ux-01/evidence/fix-r2/red_proof_809089dce.json
46	0	plans/features/model-routing-ux-01/evidence/fix-r2/render_check.json
54	0	plans/features/model-routing-ux-01/evidence/review-r1/verdict.md
-	-	plans/features/model-routing-ux-01/evidence/review-r2/browseruse_blank_models_page.png
-	-	plans/features/model-routing-ux-01/evidence/review-r2/playwright_blank_models_page.png
106	0	plans/features/model-routing-ux-01/evidence/review-r2/verdict.md
2	2	services/checkup_service.py
83	14	services/direct_chat_service.py
25	1	services/direct_execution.py
50	64	services/direct_l1.py
2	1	services/dream_worker.py
3	2	services/factcheck_orchestrator.py
5	4	services/factcheck_service.py
6	7	services/initiative_observer.py
377	70	services/llm_client.py
2	1	services/lore_compiler_service.py
2	1	services/lore_worker.py
10	10	services/mca_episodes.py
1	1	services/mca_experience_jobs.py
1	1	services/mca_exploration.py
2	1	services/mca_humor_craft.py
2	1	services/mca_humor_feedback.py
2	1	services/memory_maintenance.py
612	3	services/model_slots.py
2	1	services/nostalgia_worker.py
36	5	services/param_catalog.py
3	1	services/search_service.py
1	1	services/self_reflection.py
1	1	services/summary_generator.py
2	1	services/summary_l1_clusterizer.py
2	1	services/summary_l2_writer.py
51	25	services/summary_llm_supervisor.py
10	9	services/summary_memory.py
52	8	services/tool_loop.py
1	1	services/web_summarizer_service.py
2	2	services/youtube_summarizer_service.py
58	0	tests/test_deep_sleep.py
213	0	tests/test_factcheck_role_routing.py
375	0	tests/test_model_role_routing.py
162	0	tests/test_model_routing_call_sites.py
74	0	tests/test_model_routing_render.py
137	0	tests/test_model_routing_ui.py
342	0	tests/test_model_task_routing.py
3	3	tests/test_param_catalog.py
73	0	tests/test_summary_supervisor_asap41.py
174	2	tests/test_webapp_api.py
7	3	tests/test_webapp_f9_round1025.py
13	4	tests/test_webapp_round109_ui.py
526	0	tools/ui_model_center_matrix.py
105	0	web/api/routes.py
549	17	web/app.js
345	26	web/index.html
190	0	web/static/app.css
```

The version bump and this evidence file are the only additional changes in the release-assembly commit.

## Verification (real counts)

Runner: `uv run --offline pytest -q`, from this worktree, on the assembled tree (product candidate + version bump).

| Run | Result |
| --- | --- |
| Routing/UI/param/summary + factcheck role + FC batch (13 files: model_role, model_task, model_routing_call_sites, model_routing_ui, model_routing_render, factcheck_role_routing, webapp_api, param_catalog, deep_sleep, summary_supervisor_asap41, fc_trust_relation_binding, fc_trust_fct221_corrective, fc_backend_corrective) | **418 passed**, exit 0 (75.7 s) |
| `tests/test_factcheck_*.py` (28 files, incl. role routing) | **626 passed**, exit 0 (26.2 s) |
| `python -m compileall -q services web web/api config handlers tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `git diff --check` | exit 0 |
| `git merge-base --is-ancestor 56fcd0a3 4c0c13a3` | exit 0 |
| Runtime version probe | `APP_VERSION= 2.58.278` |

No test failures; no pre-existing-failure classification was needed.

## Scope and non-claims

- No DDL/schema/migration, flag default, settings value, prompt, media asset, provider, quota, fallback, credential or unrelated route changed by this assembly; embedding identity (`gemini-embedding-001`, 3072) and stored vectors untouched.
- The routing delta keeps every reviewed behavior: role-based chains, individual task registry/editor, rebuilt Models & Connections page (real render test) and factcheck role classification; no new limits or context cuts.
- Not claimed: combined 2.58.278 delta review, push/tag/deploy, production identity/effective-state, live behavior, or any post-deploy check. The assembly stops for the bounded final review before delivery.
