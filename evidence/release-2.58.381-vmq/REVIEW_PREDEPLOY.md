# Release 2.58.381 VMQ Q-02/Q-03 — predeploy confirmation

Reviewed code candidate: `cd4116b3801921c663e0541dadd54dcff3c58463` (tree
`40150444c89938e1cdb8db2503f0365e2a2cc933`; branch
`feature/vmq-onto-01-continuation`; parent chain to production base 2.58.380
ref `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`).

Independent review evidence copied into
`independent-review/round1/REVIEW.md` and
`independent-review/round2/REVIEW.md`:

- **Round 1:** FAIL for then-candidate `7a3b8ed88` with three reproduced
  blockers: B1 concurrent reserve exhaustion stale selection/false effective
  fields/missing provider transition in Q-02 events; B2 silent Q-03 decision
  skip when `auto_refill=False` (production ExperienceReviewRunner archive
  path); B3 missing dream provider-failover transition. Main-path Q-03
  mechanics, non-concurrent Q-02 paths, map/evidence honesty PASS.
- **Round 2:** PASS for code fix `1b4f1590d` and candidate `cd4116b38`: all
  B1–B3 fixed in the owning mechanism and independently reproduced with own
  probes/variants (race rounds/threads, stale-config race, all three draw
  ops + production archive direction with `auto_refill_disabled` and zero
  tasks, dream provider/PRNG/defer/concurrent chunk failover). Focused
  14-file suite 263 passed/1 known pre-existing failure; status/UI
  regression 71/0; JS all OK; map/evidence hashes consistent; Q-02/Q-03
  remain honestly `PENDING`; no protected/prompt/PERMsoc/settings changes.

Release executor delta checked on the release branch: metadata/docs/version/
evidence only — `CHANGELOG.md`, `README.md`, `config/settings.py`
(`APP_VERSION` line only, 2.58.380 → 2.58.381 prefix with prior history
preserved), `plans/docs/param-registry-round1025.meta.md`, five version
fixture literals, and `evidence/release-2.58.381-vmq/**`. **Product runtime
is identical to reviewed candidate `cd4116b38`.** Protected boundaries
unchanged: `AGENTS.md` 0 diff vs candidate/production base, owner prompt
files 0, initiative decision files 0, PERMsoc 0, prompt registry/shop panel
0, schema constants `66/56/55`, factory `0926fa66c65f`, `seal_integrity {}`.

Release-candidate checks: focused VMQ/QRNG 14-file pytest **263 passed,
1 known pre-existing failure**; R04/R05B/R06/shop/selfdiag targeted smoke
**284 passed, 3 pre-existing stale test-double failures**; release
version/prompt/manifest/param pytest **180 passed**; JS tests + `node --check
web/app.js` OK; param registry **CHECK OK (768)**; compileall and diff check
OK. Known historical cfg03/test_evol stale failures are recorded honestly in
`checks/` and `independent-review/round2/`.

Rollback base: production 2.58.380 product
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` / release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`; no schema migration
(`66/56/55`), so code-only rollback after quiesce needs no DB
downgrade/restore. Earlier rollback 2.58.379
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162`.

External residuals unchanged and honest: Q-02/Q-03 remain `PENDING` pending
independent live/provider evidence; real IBM QPU credentials/job
(`Q-04`/`QM-08`) remains `blocked_external`; real external provider matrix,
bounded adaptive wait and `fresh_used`/`inflight_shared_used`/`pooled_used`
accounting remain pending/live backlog. No real IBM/QPU/external paid calls
or Telegram messages were made during preparation or deployment.
