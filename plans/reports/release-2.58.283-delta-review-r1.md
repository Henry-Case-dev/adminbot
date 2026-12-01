# Release 2.58.283 delta review r1 — LP-11-C assembly before deployment

- **Verdict: APPROVED_FOR_RELEASE_PREPARATION.** No blocking defect, regression or missing essential proof attributable to this assembly. Non-blocking observations below (NB-1..NB-5); none is a release blocker.
- **Product candidate:** `307ec25354357c8e000f79caa5f242596db0cf8f` (tree `88e1cb5ccd75ae81fac7e7ada5020ea921f59d65`).
- **Evidence tip:** `52a3ecfca92a7041533848ab5b7b737d4440bc18` (tree `5dd419db254c7c0b8932f0e63da314a87ea32b99`; docs-only `plans/reports/release-2.58.283-assembly.md`, +115).
- **Base:** `1682bcbdc5e5a2cd4ff3fe4d6b90e265ab96274c` (2.58.282 product tip, LP-11-B).
- **Approved artifact:** LP-11-C `3931cccbf71db841f80825b104a51ed13aa92828`; review `plans/reports/lp-11-c-review-r1.md` at canonical `39061829528bc85771e655952e07917e4c999d4c`; verdict reused, not re-litigated.
- **Review mode:** independent read-only; no push/deploy/SSH/product/test edits. Worktree `.../worktrees/c742e4de9e92c489/release-2-58-283-lp11c-e33cb5125c40-1387cb1f`, branch `release/2.58.283`.
- **Worktree hygiene:** `git status --porcelain` empty at review start and end. The legacy live-render test rewrites tracked `plans/features/evol/audit/evidence/*.png|json`; after my run I restored those exact blobs and re-verified a clean tree (same side effect the assembly Builder reported and reverted). No tracked evidence remains altered.

## 1. Composition (verified independently)

`git rev-list --parents -n 1`:

- `68613a3f9a555c1aec61a753bd839c3a72694702` — single parent `1682bcbdc...` (cherry-pick).
- `307ec25354357c8e000f79caa5f242596db0cf8f` — single parent `68613a3f9...` (version-only).
- `52a3ecfca92a7041533848ab5b7b737d4440bc18` — single parent `307ec2535...` (evidence).

LP-11-C identity:

- Raw `git diff 1682bcbdc 68613a3f9` and raw `git diff 3931cccb^ 3931cccb`: both **122,365 bytes**, both SHA-256 `e65de790f33f1ab7acc957e18b90a53f25306b79ca30b5717a895ad3ae676130`, byte-identical (`a == b`).
- All **17** paths of `3931cccb^..3931cccb` have identical blob SHA at `68613a3f9` and `3931cccb` (0 mismatches).
- `git diff --shortstat 1682bcbdc 68613a3f9` = `17 files changed, 2135 insertions(+), 16 deletions(-)` — matches the assembly note.

Full delta:

- `git diff --name-status 1682bcbdc 307ec2535` = exactly **22 paths** = 17 LP-11-C + 5 version; no other file.
- `git diff --name-status 307ec2535 52a3ecfca` = exactly **1 path** (`A plans/reports/release-2.58.283-assembly.md`).
- `git diff --name-status 1682bcbdc 52a3ecfca` = those **23 paths**, all additions/expected surfaces.

## 2. Version bump (verified independently)

- `config/settings.py:3618`: `APP_VERSION = "2.58.283"`; runtime `from config.settings import APP_VERSION` → `2.58.283`.
- Version commit changes exactly **5 files / 9 occurrences** of the literal `2.58.282` -> `2.58.283`, no other content:
  `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1).
- Same 5-file surface as the 2.58.282 bump (`git show --stat 1682bcbdc`), `git diff --shortstat 68613a3f9 307ec2535` = `5 files changed, 9 insertions(+), 9 deletions(-)`.
- No stale `2.58.282` literals remain in `tests|tools|web|config|services`.
## 3. Tests and static checks (reproduced)

venv `C:\Code\Python\adminbot\.venv` (Python 3.12):

| Command | Result |
|---|---|
| `pytest tests/test_lp11c_topic_consumers.py -q` | **13 passed** |
| `pytest tests/test_lp11b_memory_topic_consolidation.py -q` | **23 passed** |
| `pytest tests/test_lp11a_memory_topics.py -q` | **9 passed** |
| `pytest tests/test_p0_scheduler_loop.py -q` | **12 passed** |
| `pytest tests/test_qnd_schedule.py -q` | **12 passed** |
| `pytest tests/test_tool_schemas.py tests/test_tool_router.py tests/test_mca15_chat_statistics_round1028.py tests/test_webapp_api.py -q` | **321 passed** |
| `python -m compileall -q` (changed py) | **rc 0** |
| `node --check web/app.js` | **rc 0** |
| `git diff --check 1682bcbdc HEAD` | **rc 0** |
| `python -m tests.routes_contract --check` | **CHECK OK** |
| `python tools/ui_lp11c_topics_e2e.py` (deterministic Playwright) | **LP11C-TOPICS-E2E-OK (probes=10, screenshots=6), failures=[], console_errors=[]** |

The assembly's reported Playwright live-render timeout was **not** reproduced: the LP-11-C harness completed. It rewrote only `tools/_ui_lp11c_topics_e2e.json` (absolute worktree paths / timing), not the PNGs; I restored the exact committed JSON and verified a clean tree. The committed PNGs are byte-identical after the rerun.

Pre-existing UI failures:

- Candidate `tests/test_webapp_evol_w10_sections.py tests/test_webapp_hubs_matrix_ui.py` = **8 failed / 59 passed**, exactly the inherited set (KPI rows, removed `var MODULES`, role-matrix methods, and `test_live_render_sections_e2e` failing inside a subprocess timeout). Neither file references `topics`, `memoryTopics`, `data-memory-topics` or `Темы и память`; LP-11-C r1 reproduced the same 8/59 on base `b08b84d96`. Unrelated to this delta.

## 4. Integration risk on production 2.58.282

- **Tool canon unchanged:** runtime `len(TOOL_CALLING_TOOLS) == 18`; the change is an additive `topics` object on the existing `query_chat_memory` (`services/tool_schemas.py:211`), `required=["query"]` and `additionalProperties=false` unchanged. No second tool.
- **One measurement path:** topics mode calls exactly `memory_topics.list_topics` / `aggregate_topic(include_links=True)` (`services/tool_router.py:3235`); the HTTP API calls the same functions (`web/api/memory_topics.py:78/102`) and both serialize with `memory_topics.jsonable` (`services/memory_topics.py:1330`). `test_catalog_payload_equals_read_api`, `test_topic_card_payload_equals_read_api_with_backlinks` and `test_http_api_payload_equals_tool_payload` assert equality on the same fixture (only `generated_at` normalized).
- **Numeric guard:** `ctx.metric_results.extend(flatten_metric_results(payload))` (`services/tool_router.py:3288`) feeds the existing `DirectChatService._numeric_contract_from_ctx`; measured numbers pass, invented `12 сообщений` is rejected (`test_metric_results_feed_existing_numeric_guard`). Unknown period yields `value=null`, `status=unsupported`, no claims.
- **Chat scope/RBAC:** tool path uses `ctx.chat_id`; foreign chat/numeric topic id from another chat -> `topic_not_found` (`test_honest_unsupported_paths`). HTTP API enforces global admin (`web/api/memory_topics.py:72/96`) + existing `roles.access_for`/`can_access_chat`; foreign topic id -> 404.
- **Backward compatibility:** the topics branch is entered only when the `topics` key is present (`services/tool_router.py:2782`); stats/search branches are byte-unchanged and `test_stats_mode_still_wins_without_topics` passes.
- **No prompts/media/model-routing/settings changes:** 22-path diff contains none; `config/settings.py` changes only the `APP_VERSION` literal. No dependency change (`requirements.txt` untouched). No DB migration: `services/database.py` untouched, schema constants top out at `_SCHEMA_VERSION_MEMORY_TOPICS = 51`; no new tables/columns in the diff.
- **N-2 ordering:** independently reproduced with 3 job-style topics (`upsert_topic` + `link_episode`, no `reaggregate_topic`): returned order `[z_old, a_new, m_mid]` (creation order) while computed windows are 2024-01-05 / 2025-12-20 / 2025-06-10; after `reaggregate_topic` order becomes `[a_new, m_mid, z_old]`. Source of the tie is `ORDER BY COALESCE(last_ts, 0) DESC, topic_id ASC` (`services/memory_topics.py:1233`) with `last_ts` never refreshed by the LP-11-B producer. This is pre-existing base behavior, not introduced or worsened by the assembly; displayed per-topic counts/dates are correct. Prior LP-11-C r1 classified it non-blocking; that classification stands (see NB-1).
## 5. UI verification

- The 6 committed PNGs were produced by the deterministic harness against the real `web/index.html|app.js|app.css`; after the rerun the PNGs are byte-identical. I inspected desktop (1280) and mobile (390) renders directly: header `Темы и память`, `в каталоге: 4`, `покрытие: полное`, period filter, totals `тем 4 · эпизодов 5 · сообщений 9`, 4 rows with counts/badges/CSS bars/`всплеск`/`пауза`/`возврат`, in-place detail with counts and `эпизод e-1/e-2`/`история st-1` links, technical block. Empty and unknown-period states show honest wording (`в каталоге: 0`, `покрытие: неизвестно`, `За период ... нет ... состояние неизвестно, это не «ноль тем»`), no fabricated totals.
- Mobile layout wraps without horizontal overflow; touch targets are existing classes; labels/badges hierarchy preserved. No console errors in the harness.
- Prior LP-11-C r1's independent Browser Use inspection applies unchanged: the three UI blobs are byte-identical to the approved artifact (`web/app.js` `074089c579bd86bf3982a7c9a5b3d3bd10b98619`, `web/index.html` `8e824cab7834f9854d1d7d373d91f59f81c35790`, `web/static/app.css` `4a98fb78e42998f821588801403912917c7fe4a2`). This delta did not repeat a Browser Use session (no UI byte changed).

## 6. Findings (all non-blocking)

- **NB-1 (N-2, known).** Job-created topic catalogue order is creation order until LP-11-B refreshes spans (`services/memory_topics.py:1233`; producer `services/memory_topic_jobs.py` does not call `reaggregate_topic`). Expected: recency order; actual: tie at `last_ts=0`, `topic_id ASC`. Impact: ordering only, per-topic numbers/dates correct; pre-existing in 2.58.282, not worsened by this assembly. Owner: LP-11-B follow-up (producer refresh before/with pagination). Not a 2.58.283 blocker.
- **NB-2 (UI-1).** LP-11-C removes `isGlobalAdmin` from the existing `Опыт и уроки` card condition (`web/index.html:7226`; candidate block at `:7227`). Expected: admin-only card stays hidden for non-global users; actual: a non-global user who can view `Память` (e.g. DM config-tab scope or a chat local admin with memory section) sees the card shell and `Данные недоступны.` (`web/index.html:7270`) because `GET /api/memory/lessons` still enforces global admin (`web/api/memory_agi.py:1831`). No data disclosure (server RBAC holds); cosmetic UI regression, likely unintended. Recommend restoring the guard in a follow-up. Not a blocker.
- **NB-3 (C-1, carried).** Unknown-period text renders `За период «за 2019-01» ...` (double `за`): `memoryTopicsPeriodLabel()` returns `за 2019-01` and the template prepends `За период`. Cosmetic; visible in `_ui_lp11c_unknown_period_desktop.png`.
- **NB-4 (H-1, carried).** 6 PNG + 1 JSON committed under `tools/`; matches existing precedent in the repo; acceptable, evidence-only would be marginally cleaner.
- **NB-5 (E-1).** Running the inherited `tests/test_webapp_evol_w10_sections.py::test_live_render_sections_e2e` rewrites tracked `plans/features/evol/audit/evidence/*` files (subprocess harness side effect). I restored them; DevOps/QA must not commit such churn. Pre-existing, unrelated to LP-11-C.
## 7. Deployment preconditions and exact postdeploy checks (for DevOps)

Preconditions:

- Coordinate with the concurrent 2.58.282 deployment: 2.58.283 contains 2.58.282. Deploy 2.58.283 **after** 2.58.282 (or instead of it); never deploy 2.58.282/older after 2.58.283.
- No DB migration (`user_version` stays 51), no dependency change; code-only rollback is valid.
- Deploy exact product tip `307ec25354357c8e000f79caa5f242596db0cf8f` (tree `88e1cb5...`), evidence commit `52a3ecf...` optional as docs.

Postdeploy:

1. Identity/version: deployed git SHA = `307ec2535...`; runtime `APP_VERSION == "2.58.283"`; `systemctl status admin_bot` active; startup log has no traceback.
2. Health: `GET https://<host>/healthz` = 200.
3. Topics API: `GET /api/memory/topics?chat_id=<owner chat>` without TMA init-data -> **401**; with admin init-data -> **200** and envelope `topics/totals/coverage/metrics`; `GET /api/memory/topics/1?chat_id=<foreign>` -> **404** (no existence disclosure).
4. Tool presence without invoking an LLM: import `services.tool_schemas.TOOL_CALLING_TOOLS` (count 18) and assert `query_chat_memory.function.parameters.properties.topics` exists; or use the existing `prompt_readback`/schema readback.
5. UI assets: `GET /web/index.html` and `/web/app.js` 200; page opens `Память` -> `Темы и память` card; empty/unknown states render honest text; no console errors; mobile 390 no horizontal overflow (reuse LP-11-C evidence if no new session).
6. Journal: `journalctl -u admin_bot -p err --since '<deploy>'` — no new errors; no topics read failures (`[tools] topics read failed` absent).
7. Disk/schema: `python manage.py disk audit`; `python manage.py disk cleanup --apply` (deploy pool keep=2); free space normal; `PRAGMA user_version` = 51.
8. Rollback: code-only to `1682bcbdc...` (2.58.282) or `b08b84d96...` (2.58.281); no DB/schema rollback needed.

## 8. Honest gaps

- No production deploy/SSH: identity, health, effective config and live UI are **not** verified in production by this review.
- Browser Use rendered inspection was performed on the identical UI blobs in LP-11-C r1, not repeated here; Playwright deterministic behavior/layout was re-run and passed.
- Base-side 8/59 reproduction is reused from LP-11-C r1; this delta reproduced 8/59 on the candidate and confirmed the failing tests do not touch topics UI/API.
- The N-2 producer fix is not part of this assembly (LP-11-B follow-up).