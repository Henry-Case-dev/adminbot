# Release 2.58.385 — VMQ release predeploy confirmation

Reviewed integration candidate: `262da40c2ae547c0aaee7becae3e50cd27db7ee8`
(tree `5d76db74ce6095eb0e4625845dfb588a14bf86a3`; merge
`d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0`, tree
`13cb7f7d4ff098e11f3feb8fc58744bb5645a371`; integration branch
`release/2.58.385-vmq` kept at this commit; production base 2.58.384 ref
`02f97bee4434edf73187a90f573c927cec162b73`, deployed product
`38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`).
Reviewed VMQ product candidate: `704e394164fc824799d48f92dd6f2f5db5cee46c`
(VMQ branch HEAD `61376bbcc482e274ecf86bbd5037af282d45440b`).

Independent reviews copied into `independent-review/`:

- **Integration (`integration-review2/REVIEW.md`):** PASS for
  `262da40c2ae547c0aaee7becae3e50cd27db7ee8` (merge `d7dc027f5`): merge tree
  equals reviewed candidate tree; product delta limited to
  `services/mca_random_source.py`, `services/database.py`,
  `services/status_service.py`, `tests/test_vmq_q05_q06_ibm_pool.py`,
  `tests/test_lp_combined_integration_01.py` + VMQ evidence/map; no
  prompt/personality/Style/settings/PERMsoc/web/UI/JS changes; combined audit
  358, R06 focused 614, matrix 231/231, baseline 7/0, new 8, focused 482/7
  baseline (candidate-induced 0), smoke 292/3 pre-existing selfdiag fixture;
  independent integrated probe reproduced all 8 Q-05/Q-06 scenarios with
  `external_hardware_live=false`, `network_used=false`,
  `qpu_jobs_submitted=false`, `real_credentials_used=false`.
- **VMQ Q-05/Q-06 round 6 (`round6-q05-q06/REVIEW.md`):** PASS for product
  `704e394164fc824799d48f92dd6f2f5db5cee46c` / HEAD
  `61376bbcc482e274ecf86bbd5037af282d45440b`: real client deposit/pool
  provenance, simulator/quasi rejection, 20-way concurrent claims, restart
  no-reissue, transaction rollback, idempotent deposit, late/cancelled
  recovery, dream chunk, additive v67 migration, PRNG purity/replay/source_kind,
  status safety; no blocker. Q-05/Q-06 stay REVIEW because live/preprod/QPU
  evidence is external and unclaimed.

Release executor delta checked on `release/2.58.385-final` vs reviewed
`262da40c2`: metadata/docs/version/evidence only — `CHANGELOG.md`, `README.md`,
`config/settings.py` (`APP_VERSION` line only, 2.58.384 → 2.58.385 with prior
history preserved), `plans/docs/param-registry-round1025.meta.md`, five
version fixture literals, and `evidence/release-2.58.385-vmq/**`.
**Product runtime is identical to reviewed candidate `262da40c2`.**
Protected boundaries unchanged vs reviewed candidate: `AGENTS.md` exact owner
copy SHA-256 `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`;
no owner prompt/personality/Style/settings/PERMsoc changes; factory
`7a703acc0b6b`, `seal_integrity {}`; schema constants `67/56/55` (additive
v67 only; migration v66→v67 expected on deploy, old data preserved).

Release-candidate checks (raw logs in `checks/`): new Q-05/Q-06 **8 passed**;
focused affected **482 passed, 7 known pre-existing baseline failures**
(candidate-induced 0); `test_lp_combined_integration_01` +
`test_ur_c_sched` **17 passed**; combined audit **358 passed** (including
rendered chat-links UI desktop/mobile); R06 focused **614 passed**; R06 matrix
**231/231 passed, 0 failed**; R06 baseline **7/7 fixed, 0 candidate failures**;
20-file smoke **338 passed, 0 failed**; tool canon 21-file **854 passed, 6
pre-existing baseline failures (candidate-induced 0)**; release tools selection
**180 passed**; version contract **25 passed**; known historical `test_cfg03`
**13 passed, 4 failed**; migration v66→v67 probe **ok=true** (additive tables,
single migration row retained, legacy rows preserved, old readers ok,
idempotent); JS/`node --check` (10 suites)/param registry (768)/compileall/diff
OK; release identity verified.

Rollback target: production 2.58.384 product `38c4ecb0b` / ref `02f97bee4`.
Additive v67 tables are compatible with old 2.58.384 code (old code does not
read them); code-only rollback after quiesce needs no DB downgrade/restore and
preserves data. Earlier 2.58.383 ref `49bd97fce` / product `34cbf1fe1` remains
present.

External residuals honest: Q-05/Q-06 remain `REVIEW` pending live/preprod
evidence; Q-02/Q-03 remain `PENDING`; real IBM/QPU `Q-04/QM-08` remain
blocked external; live real Telegram/Stars/real LLM/TMA semantic checks not
run; R06 72-sample behavioral remains `blocked_no_product_llm`; legacy pre-v67
IBM rows nonblocking compatibility residual; known pre-existing failures listed
in `README.md`. No real IBM/QPU/paid calls, Telegram messages or Stars were
made during preparation.
