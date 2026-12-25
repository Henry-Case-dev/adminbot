# Release 2.58.391 — P0-2 stable admin boot

**Branch:** `release/2.58.391-admin-boot`
**Task:** `P0-ADMIN-BOOT-2026-12-25` (P0, owner input §12/§14 scenario 10).
**Approved candidate:** `c77da96fcb1504278c37b0b88e5086b40494bd10` (branch `p0-admin-boot-2026-12-25`,
pushed to `origin`).
**Candidate base:** `69676d2b273f499c3a795a53ac79a9998b2e0b68` (2.58.390 release evidence).
**Production base / rollback target:** production 2.58.390 product
`bad649365e67471ae4e5c03080ac1e919cf7257b`,
branch `release/2.58.390-final`, verified by host HEAD/health/`.deploy/release.json`
before deploy.
**Independent review:** READY_TO_SHIP, `evidence/review-source-inputs-p0-admin-boot-2026-12-25/REVIEW_VERDICT.md`
(copied here as `REVIEW_VERDICT.md`); visual_review passed for scope `admin-ui`.
**Date:** 25.12.2026

## Outcome

P0-2 delivers the approved stable admin boot fix on top of production 2.58.390:

- Boot preflight (`/api/me`, `/api/access/me`, `/api/access/chats`) is bounded
  (7 s `AbortController`) and reports a concrete stage-specific error with an
  in-place retry (`retryInitData`/`window.__adminbotBootRetry`); the shell is
  not marked ready before `/api/me` + `/api/access/*` checks.
- `/api/access/chats` is cache-only by default and never waits on Telegram;
  extended titles/photos load separately via `display=1` with bounded,
  concurrent Bot API enrichment (4 s timeout, semaphore 5).
- `class=chat_display_info` is bounded with `asyncio.wait_for` (3 s) and does
  not cache transient errors/timeouts; chat links load on the access tab;
  Telegram admin probes are bounded (4 s), concurrent and fail-closed; global
  admin skips the probe.
- `boot-watchdog.js` reports the concrete boot stage and uses the mounted
  retry hook instead of unconditional reload.
- Auth/RBAC/ACL are not weakened; no schema/DDL changes, no owner
  prompts/personality/Style/Expression/settings/tariffs/PERMsoc changes.

## Product diff vs candidate

The approved candidate `c77da96fc` is included unchanged. Its diff vs base
`69676d2b2` touches only:

- `services/chat_links.py`
- `web/api/access.py`
- `web/api/avatars.py`
- `web/api/chat_links.py`
- `web/app.js`
- `web/static/boot-watchdog.js`
- `tests/js/evol_glass_seam_test.js`
- `tests/js/p0_admin_boot_resilience_test.js`
- `tests/test_asap7_chat_lifecycle.py`
- `tests/test_p0_admin_boot_resilience.py`
- `tests/test_p0_admin_boot_ui.py`

Release metadata/evidence commit additionally updates `config/settings.py`
(APP_VERSION only), `CHANGELOG.md`, `README.md`,
`plans/docs/param-registry-round1025.meta.md`,
`tests/test_r04_04_qrng_matrix.py` (version fixture only), and adds this
evidence directory.

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| `tests.version_contract.assert_version_contract()` | `VERSION_CONTRACT_OK` |
| `pytest -q tests/test_release_manifest.py tests/test_r04_04_qrng_matrix.py` | **49 passed** (32.03 s) |
| `pytest -q tests/test_p0_admin_boot_resilience.py tests/test_p0_admin_boot_ui.py` | **12 passed** (54.41 s) |
| `node tests/js/p0_admin_boot_resilience_test.js` | `P0-ADMIN-BOOT-RESILIENCE-OK` |
| `node tests/js/evol_glass_seam_test.js` | `EVOL-GLASS-SEAM-OK` |
| `node --check web/app.js`, `web/static/boot-watchdog.js` | OK |
| Independent reviewer suite (`checks/REVIEW_CHECKS.md`) | 12 passed P0 tests; 22 asap7; 4 chat links UI; 11/11 UI checks; visual desktop/mobile reviewed |

## Boundaries and honest limitations

- Independent review and rendered-UI checks were performed on local candidate
  files with Playwright route-stubs/simulation; real Android Telegram Mini App,
  live network and production reverse proxy were **not** verified. Production
  deployment verification covers identity, service health, version/config
  sanity, schema and disk hygiene; it does not claim full live product
  acceptance on Android.
- No new DDL/migration; rollback is code-only to production 2.58.390
  `bad649365e` (schema v68, data preserved).
- No live Telegram/provider/Stars checks were part of this fix.
