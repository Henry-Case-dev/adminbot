# Release 2.58.382 R06 audit closure — predeploy confirmation

Reviewed code candidate: `e263ebcb0f4a343be58e4ab4bcd786e28b4326f0` (tree
`e5dab958d3b905901f9ee2648e7ee36ed1a5f9b7`; branch
`feature/audit-r06-closure-2026-12-23`; code commit `ae192a8eca`; parent
chain to production base 2.58.381 ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`).

Independent review evidence copied into
`independent-review/round1..round4/REVIEW.md`:

- **Round 1:** FAIL for then-candidate `e2442fa9c` / code `eb4a587ef`:
  B1 non-authorial `ProtectedText` partial spans still called the model and
  could flip a status; B2 dates/separators/status-negation seal incomplete;
  B3 judge independence did not verify actual model identities.
- **Round 2:** FAIL for `6ae642e66` / `97a325c63`: B1/B2 PASS; B3 known model
  family catalog had false negatives for common real public families/providers.
- **Round 3:** FAIL for `998d07ca0` / `a492b1720`: broad family normalization
  PASS; B3 residual accepted any provider prefix starting with `vertex`.
- **Round 4:** **PASS** for `e263ebcb0` / `ae192a8ec`: only exact recognized
  provider/org aliases are stripped; arbitrary `vertex*`/custom prefixes and
  ordinary unknown models normalize empty/diagnostic only, never independent;
  exact Vertex aliases match same model as non-independent; broad known-family
  normalization preserved; distinct known families independent. B1/B2/E1/E2/E3
  and all regression/invariance claims preserved.

Owner documents copied to `owner-inputs/`:
`2026-12-23-addressee-unmute-shop-r06-full.md` (§7, E1–E3, §9) and
`ADMINBOT-ACTION-ROUTER-ADDENDUM.md` (general universality/no-fit constraint;
no new R06/Action Router scope opened).

Release executor delta checked on the release branch: metadata/docs/version/
evidence only — `CHANGELOG.md`, `README.md`, `config/settings.py`
(`APP_VERSION` line only, 2.58.381 → 2.58.382 prefix with prior history
preserved), `plans/docs/param-registry-round1025.meta.md`, five version
fixture literals, and `evidence/release-2.58.382-r06-audit/**`.
**Product runtime is identical to reviewed candidate `e263ebcb0`.**
Protected boundaries unchanged: `AGENTS.md` 0 diff vs candidate/production
base, owner prompt/personality/Style/settings runtime files 0, PERMsoc 0,
prompt registry/shop panel 0, initiative decision files 0, schema constants
`66/56/55`, factory `0926fa66c65f`, `seal_integrity {}`.

Release-candidate checks: focused R06 closure suite **614 passed**; R06
simulator matrix **231/231 passed**; baseline **7/7 fixed, 0 candidate
failures**; prompt/initiative invariance prompt constant diff `{}`, owner
prompt edits 0, known pre-existing old-08a file-hash/style-plumbing difference
only; E1–E3/probes PASS on release candidate; P0/R04/R05B/R06/shop/selfdiag/
VMQ smoke **258 passed, 3 known pre-existing stale selfdiag test-double
failures**; release/manifest/param/version suite **187 passed** (2 untouched
historical files: 5 pre-existing stale failures documented); JS tests +
`node --check web/app.js` OK; param registry **CHECK OK (768)**; compileall
and diff check OK. Behavioral evaluator honestly **blocked_no_product_llm**
(72 samples, no real product/judge model configured).

Rollback base: production 2.58.381 product
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` / release ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`; no schema migration (`66/56/55`),
so code-only rollback after quiesce needs no DB downgrade/restore. Earlier
rollback 2.58.380 present
(`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`, release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`).

External residuals unchanged and honest: live product/judge model behavioral
evaluation (72 samples) remains `blocked_no_product_llm`; real
Telegram/browser semantic acceptance was not run; combined audit 23.12
branch (address/unmute/private/directives/moderation/action-router) remains
an active separate branch. No real model/paid calls or Telegram messages were
made during preparation or deployment.
