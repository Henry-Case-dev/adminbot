# Independent review — fc-trust-01 map reconciliation (2026-12-25)

Task: `fc-trust-01` map reconciliation for production 2.58.390 (owner audit
2026-12-25; no product code change). Candidate: HEAD
`9b0ffd2ca96d8132aca6c2cbe400dcd02e5497eb` = product/tests commit unaffected
(product `bad649365` deployed; reviewed product candidate `b5d1dda52`, version
pin only difference) + map/evidence commits; base `69676d2b`.

Reviewer round 1: NEEDS_FIXES — FCT-317 (`MAN-FCT-26`) VERIFIED lacked
candidate-bound proof that `limits.factcheck_max_symbols` reaches search /
system prompt / answer length (direct tests failed on stale non-JSON mock).

Round 2 correction: deterministic active-path probe
`probes/probe_fct317_max_symbols.py` on real
`FactCheckService.check_claim -> check_claim_envelope -> _temporal_verbalize`
shows hot-cache `555` and settings fallback `4000` reach Writer system prompt
(`ОБЪЕМ: не более … символов`, no `{max_symbols}`), while search-evidence
budgets and cooldown stay separate; independent executor rerun 18 PASS / 0 FAIL
and focused suite 127 passed. `test_hot_config` failures disclosed, not used as
proof. Raw trailing whitespace removed; candidate identity headings aligned;
FCT-224 wording narrowed to observed facts.

Reviewer verdict: **READY_TO_SHIP**, no blocking findings. Required counts
after reconciliation: VERIFIED 64 / REVIEW 55 / READY_FOR_LIVE 10 / PENDING 12
(total 141); before 58/58/10/15. FCT-175/FCT-223/FCT-224/FCT-135/FCT-222 remain
honestly open with explicit split (mandatory local simulation / delivered
2.58.390 code / optional external observation not performed); no live
providers or Telegram claimed; no fake PASS. Pre-existing
`requirements_gate --stage plan` errors (FCT-211 duplicate inconsistency,
missing `slice-graph.json`) not introduced by this reconciliation.
