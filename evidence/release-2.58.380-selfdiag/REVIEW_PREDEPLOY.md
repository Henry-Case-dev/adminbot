# Release 2.58.380 self-diag — predeploy confirmation

Reviewed code candidate: `429e8bdc47a270e83d37600522cf3e8c806b9ce` (tree
`febd836f93f40575bc0523552f8223878ba5fb78`; branch
`feature/self-diag-01-continuation`; parent chain to production base
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e` / product
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162`).

Independent review evidence copied into
`independent-review/round1/REVIEW.md` and
`independent-review/round2/REVIEW.md`:

- **Round 1:** PASS for code fix `2dd98332b10bef7e50909c2c1ca3b5eab0f164ac`
  (D4-09/D6-07 bounded checkup commit metadata, redaction, honest
  `not_checked`, unchanged ordinary `deploy.identity`); one D6-12 blocker
  identified in the then-current UI/map binding.
- **Round 2:** PASS for candidate `429e8bdc4` / D6-12 fix
  `0799a74e22d88f4ebcb8cc1c3215f5088280a6b7`: real local log-backend identity
  separately from GitHub code-check in API and UI, truthful labels, fresh
  1440/390 rendered evidence, 617 focused tests, 37/37 golden dry-run, JS
  checks; no product/acceptance blocker. A nonblocking legacy-fallback
  hardening observation (synthetic `describe_source()` marker path) was
  documented without product code change.

Release executor delta checked on the release branch: metadata/docs/version/
evidence only — `CHANGELOG.md`, `README.md`, `config/settings.py`
(`APP_VERSION` line only, 2.58.379 → 2.58.380 prefix with prior history
preserved), `plans/docs/param-registry-round1025.meta.md`, five version
fixture literals, continuation evidence/map docs-only sync, and
`evidence/release-2.58.380-selfdiag/**`. **Product runtime is identical to
reviewed candidate `429e8bdc4`.** Protected boundaries unchanged: `AGENTS.md`
0 diff vs candidate/production base, owner prompt files 0, initiative decision
files 0, PERMsoc 0, prompt registry/shop panel 0, schema constants
`66/56/55`, factory `0926fa66c65f`, `seal_integrity {}`.

Release-candidate checks: focused 20-file pytest **617 passed**; P0/R05/R06/
shop smoke **150 passed**; golden dry-run **37/37, false_diagnosis=0**;
release version/prompt/manifest/registry tests **77 passed**; JS tests and
`node --check web/app.js` OK; param registry **CHECK OK (768)**; compileall
and diff check OK.

Rollback base: production 2.58.379 product
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / release ref
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e`; no schema migration, so code-only
rollback after quiesce needs no DB downgrade/restore. Earlier rollback 2.58.378
`a793ed63f68785b340c278657f6b29dae2489d4b`.

External residuals unchanged and honest: live Telegram/LLM semantic rows
(`SD1-SEM-08`, `SD1-D5-05`, `SD1-D6-02`, `SD1-GRAL-06`, `SD1-D6-04`,
`SD1-D6-06`, `SD1-D7-03`), production golden event row (`SD1-D6-19`), live
VPS checkup bundle (`SD1-D4-09`/`SD1-D6-07`), and `SD1-D6-12` until
post-deploy production `log_backend` API/UI proof is captured remain
NOT_VERIFIED / READY_FOR_LIVE.
