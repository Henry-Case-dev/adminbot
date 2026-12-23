# Release 2.58.383 — predeploy confirmation

Reviewed candidate: `671ff615177e306be769f2605868c3a278c56b28` (tree
`8b606373dc285ee79e6c2a29121360522f006ace`; integration branch
`release/2.58.383-audit` kept at this commit; merge `2ef8b3ed7` +
owner `AGENTS.md` `cd32590fc` + canon fix `671ff6151`; production base 2.58.382
product `1602efbe8` / release ref `3e844754`).

Independent reviews copied into `independent-review/`:

- **Integration round 2:** PASS for `671ff6151` / tree `8b606373d`. Tool canon
  blocker fixed: `TOOL_CALLING_TOOLS` has 34 unique entries, first 32 exactly
  prior production order (indices 0..31, shop index 30, browser 31), tail 32/33
  `render_chart`/`linked_chat`; single canonical catalog/handler sync, no
  parallel router/catalog/planner/payment. Reviewer-selected novel combination
  `render_chart` → `linked_chat(transfer_media)` through directional link
  delivered verified bytes; reverse denied. Tool canon 21-file set 854 passed
  / 6 baseline failures (reproduced on base → candidate-induced 0). Updated
  owner `AGENTS.md` matches exact SHA-256 and affected combined/R06 area has no
  example-specific route/branch/hidden prompt; combined 358, R06 614, matrix
  231/231, baseline 7/0, E1–E3, JS/compile passed.
- **Combined audit rounds 1–4:** final PASS round4 for combined candidate
  `3994063089304c4ef3c3d8f107cc984c8ff83e34` (B1/B2/B3 resolved: chat-links
  runtime/API/UI, target/active-history gate, durable ingress recovery;
  universal search→chart→delivery paths; UI PASS).
- **R06 closure rounds 1–4:** final PASS round4 for `e263ebcb0` / code
  `ae192a8ec`; preserved in this release.

Release executor delta checked on `release/2.58.383-final` vs reviewed
`671ff6151`: metadata/docs/version/evidence only — `CHANGELOG.md`, `README.md`,
`config/settings.py` (`APP_VERSION` line only, 2.58.382 → 2.58.383 with prior
history preserved), `plans/docs/param-registry-round1025.meta.md`, five version
fixture literals, and `evidence/release-2.58.383-audit/**`.
**Product runtime is identical to reviewed candidate `671ff6151`.**
Protected boundaries unchanged vs reviewed candidate: `AGENTS.md` exact owner
copy; no owner prompt/personality/Style/settings/PERMsoc changes; technical
shop prompt labels/seals `shop.task_plan`/`shop.moderation.intent` already in
reviewed candidate (`FACTORY_SET_SHA256_12 7a703acc0b6b`, `seal_integrity {}`);
schema constants `66/56/55`; no schema/migration diff vs production base.

Release-candidate checks: combined audit **358 passed** (including rendered
chat-links UI desktop/mobile); R06 focused closure **614 passed**; R06 matrix
**231/231 passed**; baseline **7/7 fixed, 0 candidate failures**; E1–E3 closure
**5 passed**; prompt/directives smoke **61 passed**; tool canon reviewer 21
files **854 passed, 6 pre-existing baseline failures (candidate-induced 0)**;
27 updated tool-canon files **1077 passed, 26 failed** (6-set minus untouched
authorization + 21 unchanged pre-existing failures in extra files; no canon
assertion fails); P0/R04/R05B/shop/selfdiag/VMQ smoke **549 passed, 5 failed**
(all pre-existing: 3 stale selfdiag test doubles, 1 VMQ quota baseline, 1
checkup migration reproduced on production 2.58.382 base); release
version/manifest/param tools **185 passed**; known historical `test_cfg03`
**13 passed, 4 failed**; JS/`node --check`/param registry/compileall/diff OK.

Rollback target: production 2.58.382 product `1602efbe8` / ref `3e844754`;
no schema migration expected (`66/56/55`), code-only rollback after quiesce
needs no DB downgrade/restore; earlier 2.58.381 `f04fb2cd1` / ref `ef156bd5`
present.

External residuals honest: live real Telegram A/B/V/ephemeral/Stars, real
product LLM and live TMA semantic checks not run; R06 72-sample behavioral
remains `blocked_no_product_llm`; VMQ I-02 no-change blocker remains deferred;
known pre-existing failures listed in `README.md`. No real model/paid calls or
Telegram messages were made during preparation.
