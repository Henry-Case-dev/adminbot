# Release 2.58.384 — VMQ release predeploy confirmation

Reviewed candidate: `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54` (tree
`f49d7611bf05a9a8825e834f3a03029dae69983b`; merge
`37b9e0035536aebc9eb18775ace5abe8ccb16421`, tree
`892cd2358c03e93334a51db038cb3c6033a9c920`; integration branch
`release/2.58.384-vmq` kept at this commit; production base 2.58.383 ref
`49bd97fcea332f11948b9af910ba0f5195e8f4e4`, deployed product
`34cbf1fe1bc70ac72273575ff71310b621d6b49e`).

Independent reviews copied into `independent-review/`:

- **Integration:** PASS for `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54`
  (merge `37b9e0035`): combined audit 358, R06 614, R06 matrix 231/231,
  baseline 7/0, VMQ consumer 14, VMQ targeted 131 (integration run), tool
  canon 21-file 854/6 baseline (candidate-induced 0), JS/compile OK; merge
  preserves both combined-audit and VMQ seams in `direct_chat_service.py`,
  no duplicate runtime/planner/catalog/payment/provider/event mechanism;
  updated owner `AGENTS.md` exact; no prompt/personality/Settings/PERMsoc
  changes; schema `66/56/55`; map Q-02/Q-03 PENDING and I rows REVIEW.
- **VMQ consumer influence round5:** PASS for code `deb5874d3` / HEAD
  `797786ef8`: I-01..I-06/Q-09 fixed including truthful no-change nostalgia
  draw (`selection_changed=false`, no decision/published event) and changed
  draw real output; prior PASS areas preserved.
- **Q-02/Q-03 round2:** PASS for candidate `cd4116b38` / code `1b4f1590d`
  after round1 FAIL; preserved in this release.
- **Consumer rounds 3/4:** FAIL findings fixed and independently reproduced as
  fixed in round5 PASS.

Release executor delta checked on `release/2.58.384-final` vs reviewed
`0d4dddf6`: metadata/docs/version/evidence only — `CHANGELOG.md`, `README.md`,
`config/settings.py` (`APP_VERSION` line only, 2.58.383 → 2.58.384 with prior
history preserved), `plans/docs/param-registry-round1025.meta.md`, five
version fixture literals, and `evidence/release-2.58.384-vmq/**`.
**Product runtime is identical to reviewed candidate `0d4dddf6`.**
Protected boundaries unchanged vs reviewed candidate: `AGENTS.md` exact owner
copy SHA-256 `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`;
no owner prompt/personality/Style/settings/PERMsoc changes; factory
`7a703acc0b6b`, `seal_integrity {}`; schema constants `66/56/55`; no
schema/migration diff vs production base.

Release-candidate checks (raw logs in `checks/`): VMQ consumer **14 passed**;
VMQ targeted 9-file set **140 passed** (current tree); combined audit **358
passed** (including rendered chat-links UI desktop/mobile); R06 focused **614
passed**; R06 matrix **231/231 passed, 0 failed**; R06 baseline **7/7 fixed, 0
candidate failures**; tool canon reviewer 21-file **854 passed, 6 pre-existing
baseline failures (candidate-induced 0)**; P0/R04/R05B/shop/selfdiag/prompt
smoke **338 passed, 0 failed**; release tools selection **180 passed**;
version contract **25 passed**; known historical `test_cfg03` **13 passed, 4
failed**; JS/`node --check`/param registry (768)/compileall/diff OK; release
identity verified.

Rollback target: production 2.58.383 product `34cbf1fe1` / ref `49bd97f`;
no schema migration expected (`66/56/55`), code-only rollback after quiesce
needs no DB downgrade/restore; earlier 2.58.382 `1602efbe8` / ref `3e844754`
present.

External residuals honest: Q-02/Q-03 remain `PENDING` pending live/preprod
provider evidence; I-01..I-06/Q-09 remain `REVIEW`; real IBM/QPU
`Q-04/QM-08` and provider matrix remain blocked external/pending; live real
Telegram/Stars/real LLM/TMA semantic checks not run; R06 72-sample behavioral
remains `blocked_no_product_llm`; known pre-existing failures listed in
`README.md`. No real IBM/QPU/paid calls, Telegram messages or Stars were made
during preparation.
