# Release 2.58.380 — self-diag continuation (checkup commit metadata + real log-backend identity)

**Branch:** `release/2.58.380-selfdiag`
**Release metadata/docs/version/evidence commit:** `9e30ab3c1b9b2c57cdd35a96ffc463b3ba1b30d4`
(tree `91fa41d9eb713e72793d0b1a98b4d99205664ea0`)
**Release evidence (predeploy) commit / deployed:** evidence-only child of
`9e30ab3c1` adding this predeploy package; exact SHA/tree recorded in
`DEPLOY_FINAL.md` after deployment.
**Reviewed candidate:** `429e8bdc47a270e83d37600522cf3e8c806b9ce` (tree
`febd836f93f40575bc0523552f8223878ba5fb78`; branch
`feature/self-diag-01-continuation` kept at this commit)
**Code commits (review PASS):**
`2dd98332b10bef7e50909c2c1ca3b5eab0f164ac` — D4-09/D6-07 bounded checkup
commit metadata; `0799a74e22d88f4ebcb8cc1c3215f5088280a6b7` — D6-12 real local
log-backend identity separate from GitHub code-check.
**Independent reviews:**
`independent-review/round1/REVIEW.md` (PASS for `2dd98332b`; D6-12 blocker),
`independent-review/round2/REVIEW.md` (PASS for `0799a74e2` / candidate
`429e8bdc4`; D6-12 blocker resolved).
**Owner inputs:**
`owner-inputs/2026-11-09-self-diag-01.md` (sha256
`ba12833aebc259039c7c198f596346880639618d9eafdb2e76d8ede17d0eb400`),
`owner-inputs/2026-11-09-self-diag-access-matrix.md` (sha256
`9e5ab002527c59798a145178f58e0362e24c202921ea23227edc52f29038bb40`).
**Base / production 2.58.379:** product
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` (tree
`2ecc304e557774f167bd4239e65561baab220652`); release ref
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e`.
**Rollback target:** production 2.58.379
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / release ref
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e`; earlier rollback 2.58.378
`a793ed63f68785b340c278657f6b29dae2489d4b` / release ref
`607474712601bcf9208727fae4e7fcc2077e234b`.
**Date:** 23.12.2026

## Outcome

Continuation of SELF-DIAG-01 on top of production 2.58.379:

- **Checkup commit metadata (`SD1-D4-09` / `SD1-D6-07`, code `2dd98332b`):**
  explicit checkup passes `include_commits=True` through the existing
  `deploy.identity` probe; `_probe_deploy_identity` performs one bounded
  `recent_commits(limit=5)` attempt with the existing fixed git argv/timeout,
  retains sanitized structured `commits` and scalar
  `commits_attempted/code/reason/count/latest_sha/summary`, applies the
  existing redactor to subjects, and reports honest `not_checked` on
  refusal/timeout/invalid result. Ordinary `deploy.identity` without
  `include_commits` is unchanged. No new agent/loop/store/DDL/flag.
- **Log-backend identity separately from GitHub code-check (`SD1-D6-12`,
  code `0799a74e2`):** `CheckupLogsFetcher.backend_identity()` returns safe
  structured identity (`available`, `kind`, `backend`, `unit`, `source`,
  `reason_code`, `last_state`, `last_journal_state`, `used_fallback`; no env
  markers/paths/secrets). `GET /api/status/self-diagnosis` adds a separate
  `log_backend` field (`systemd_journal` / container-stream-or-ledger /
  standalone-stream-or-ledger or honest unavailable/unknown); `code_check`
  remains the separate GitHub code-check state. Overview renders «Лог-бэкенд»
  and «Проверка кода: GitHub» separately and never shows GitHub as the log
  backend.
- **Preserved baseline:** 2.58.379 shop audit (personal windows/private
  delivery, truthful copy, §2.4 addressee, §2.5 duration, additive v66
  schema), R06 2.58.378 unified temporary personality, P0 factcheck 2.58.376,
  R04/R05/R05B. No owner prompt/personality/Style/settings/purchase/
  initiative/PERMsoc changes; schema constants `66/56/55` unchanged; no
  migration expected; prompt factory `0926fa66c65f`, `seal_integrity {}`.
- **Docs-only continuation sync:** fixed evidence note to 30/31 exact-path and
  31/31 content-match in Git history, corrected 612→617 focused count in map
  observations, and documented the nonblocking legacy-fallback hardening note
  (no product-code change). Historical verdicts/evidence preserved;
  `SD1-D6-12` remains `READY_FOR_LIVE` until post-deploy production proof.
- **Nonblocking review follow-up:** fallback in `web/api/routes.py` can echo
  `describe_source()` text for a synthetic legacy fetcher; production
  `CheckupLogsFetcher` path is safe (round2 PASS). Recorded for follow-up
  hardening only; no product code changed in this release.

## Release delta and preserved state

Diff vs reviewed candidate `429e8bdc4` is metadata/docs/version/evidence only:
`CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` 2.58.379 →
2.58.380 prefix + prior history preserved),
`plans/docs/param-registry-round1025.meta.md`, five version fixture files,
continuation evidence/map docs-only sync, and `evidence/release-2.58.380-selfdiag/**`.
**Product runtime files changed vs reviewed candidate: 0.**
`0c62a5d3b`, `2dd98332b`, `0799a74e2`, `429e8bdc4` are ancestors of the
release commit; feature branch `feature/self-diag-01-continuation` remains at
`429e8bdc4`.

Protected boundaries vs reviewed candidate and production 2.58.379:
`AGENTS.md` 0 changes; owner prompt files 0; PERMsoc plugin files 0; shop
panel/prompt registry files 0; initiative decision/control files 0; schema
constants `66/56/55`; no new secrets/dependencies.

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| Focused self-diag/checkup/policy/analytics/UI-read/evidence/golden/source-reader 20-file pytest | **617 passed, 0 failed** (`pytest_focused_20.log`) |
| P0/R05/R06/shop targeted smoke (`lp_combined`, `p0_prompts_core`, `p0_fc_release_contract`, `r05_fc_factcheck`, `r06_personality_all_replies`, `shop_private_windows`) | **150 passed, 0 failed** (`pytest_p0_r05_r06_shop_smoke.log`) |
| Golden dry-run | **cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0 code=9e30ab3c1 dirty=False**, no DB write (`golden_dry_run.log`) |
| JS tests (`self_diag_log_backend`, hard rules, duplicate keys, `node --check web/app.js`) | **all OK** (`js_tests.log`) |
| Release version/prompt/manifest/registry tests | **77 passed, 0 failed** (`pytest_release_tools.log`) |
| `python tools/gen_param_registry_round1025.py --check` | **CHECK OK: 768 == REGISTRY** (`param_registry.txt`) |
| `compileall` changed Python files; `git diff --check` | OK (`compileall.txt`, `diff_check.txt`) |
| Rendered candidate UI 1440/390 proof (same product code as round2) | independent round2 probe **18/18 PASS**; screenshots in continuation evidence with matching SHA256 (`status-1440.png` `8db51bae…`, `status-390.png` `99d42652…`, `access-1440.png` `3b7b7d3c…`, `access-390.png` `fa922612…`) |

## Known/pre-existing failures and residuals

- No failing checks in this release run. Historical failures documented in
  earlier project evidence remain documented; none were waived.
- **Post-deploy update:** production 2.58.380 API and live Overview 1440/390
  proof captured (`deploy_selfdiag_api.json`, `deploy_ui_render.json`);
  `SD1-D6-12` moved to `VERIFIED` in continuation evidence/map (125 VERIFIED /
  11 READY_FOR_LIVE). See `DEPLOY_FINAL.md`.
- **Live-only residuals remain NOT_VERIFIED:** `SD1-SEM-08`, `SD1-D5-05`,
  `SD1-D6-02`, `SD1-GRAL-06`, `SD1-D6-04`, `SD1-D6-06`, `SD1-D7-03`
  (real Telegram/LLM/follow-up/prompt-readback/unknown-external-credential
  behavior); `SD1-D6-19` production golden event row not written read-only;
  `SD1-D4-09`/`SD1-D6-07` need live VPS checkup bundle after deploy;
  `SD1-D7-04` independent reviews PASS captured, Orchestrator finalizes. No
  real Telegram messages, Stars, or secrets were used; deployment read-only
  verification made no production data/API writes.
- Production deployment verification is recorded in `DEPLOY_FINAL.md` after
  delivery.
