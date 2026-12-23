# Independent review — R06 closure round 4 (B3 exact provider prefix targeted recheck)

## Verdict

**PASS — engineering release readiness for candidate `feature/audit-r06-closure-2026-12-23` HEAD `e263ebcb0f4a343be58e4ab4bcd786e28b4326f0` (code `ae192a8ec`).**

The round-3 residual B3 defect is fixed: the provider-prefix branch now matches only exact recognized provider/org aliases in `_KNOWN_PROVIDER_PREFIXES`; `prefix.startswith("vertex")` is removed. Independent probes confirm exact Vertex aliases (`vertex/`, `vertex-ai/`, `vertex_ai/`) normalize correctly and match the same model as non-independent, all arbitrary `vertex*`/custom prefixes return `""` / `unknown_model_identity` (diagnostic only, never independent), broad known-family normalization is retained, and distinct known families are independent. Prior B1/B2/E1/E2/E3 fixes and all regression/invariance claims remain preserved.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e`, HEAD `e263ebcb0f4a343be58e4ab4bcd786e28b4326f0`, tree `e5dab958d3b905901f9ee2648e7ee36ed1a5f9b7`, branch `feature/audit-r06-closure-2026-12-23`, `HEAD == origin/...`, clean;
- code commit `ae192a8ec`; base production 2.58.381 `ef156bd5c` and prior rounds are ancestors;
- READ-ONLY review; no product edits/deploy/real model/paid calls/secrets.

## Independent verification

### 1. Exact provider prefix / no broad startswith (B3) — PASS
Code: `evidence/r06-personality-all-replies/scripts/behavioral_eval.py::_canonical_model_name`: only `if prefix in _KNOWN_PROVIDER_PREFIXES` remains; no `startswith`/substring match for `vertex`. Probe (`independent_probe_r4.log`, `independent_probe_r4.py`):
- exact recognized aliases all canonicalize to expected:
  `vertex/gpt-4o`, `vertex-ai/gpt-4o`, `vertex_ai/llama-3.1-70b-instruct`, `Vertex-AI/Claude-3-5-Sonnet-20241022` (case/date alias), `vertex-ai/openai/gpt-4o`, `openai/gpt-4o`, `meta-llama/llama-3.1-70b-instruct`, `google/gemini-1.5-pro-latest`, `anthropic/claude-3-5-sonnet-20241022`, `amazon/nova-pro`, `aws/nova-pro-v1`, `qwen/qwen-max`, `openrouter/anthropic/claude-3-5-sonnet`;
  exact failures: `{}`; broad known-family failures: `{}`;
- arbitrary unknown/custom prefixes all return `""`: `vertexevil/llama-3.1-70b-instruct`, `vertexevil/gpt-4o`, `vertex-malicious/claude-3-5-sonnet`, `vertex_proxy/gpt-4o`, `vertex2/gpt-4o`, `myvertex/gpt-4o`, `vertex-ai-custom/gpt-4o`, `customproxy/gpt-4o`, `vertexai/gpt-4o`, `vertexevil:gpt-4o`, `vertex-ai-evil/gpt-4o`, `vErTeXeViL/gpt-4o`, `vertex_evil/gpt-4o`, `proxy-vertex/gpt-4o`, `openrouter/customproxy/gpt-4o`, `models/customproxy/gpt-4o` (bad_prefix nonempty `{}`);
- ordinary unknown names (`mystery-alpha`, `mystery-beta`, `some-future-model-9`, `totallynew-1`, `gptx-4o`, `llamax`, `o2-mini`) all return `""`;
- independence matrix:
  - exact Vertex/Vertex-AI/Vertex_AI alias of same model vs canonical model → `independent=false`, `matching_model_identity`;
  - `vertexevil/llama-3.1-70b-instruct` vs `gpt-4o`, `vertexevil/gpt-4o` vs `gpt-4o`, `vertex-malicious/claude-3-5-sonnet`, `vertex_proxy/gpt-4o`, `vertex2/gpt-4o`, `myvertex/gpt-4o`, `vertex-ai-custom/gpt-4o`, `customproxy/gpt-4o` → all `independent=false`, `unknown_model_identity`;
  - distinct known families gpt-4o vs Llama/Nova/Qwen, Llama vs Claude → `independent=true`, `distinct_known_models`;
  - matching known fallback `deepseek-chat` → matching false; unknown fallback `mystery-reserve` / unknown names → unknown false;
- no secrets/URLs in identity output (`no_secret_identity: true`).

### 2. Prior fixes / regressions / scope — PASS
- B1/B2 code (`services/prompt_composer.py`, `services/direct_chat_service.py`, handlers) and E1/E2 tests are unchanged since round-2 verified PASS; `git diff 97a325c63..HEAD` touches only `behavioral_eval.py`, `tests/test_audit_r06_closure_2026_12_23.py` and evidence/README.
- Focused suite independently re-run: **614 passed** in 71.76s (`focused_regression.log`); includes B1/B2/E1/E2/E3 tests and new exact-prefix assertions.
- R06 simulator matrix independently re-run: `{"total_ids": 73, "actual_runs": 231, "passed": 231, "failed": 0}` (`matrix_run.log`).
- Baseline compare independently re-run: `{"baseline_failures_fixed": 7, "candidate_failures": 0}` (`baseline_run.log`).
- Behavioral evaluator independently re-run: honest `blocked_no_product_llm`, no fake PASS (`behavioral_eval_run.log`).
- No prompt/settings/PERMsoc/UI/JS changes relative production base `ef156bd5c` (`changed_files.txt`); prompt/initiative invariance evidence unchanged; branch clean/pushed; base ancestor; `node --check web/app.js` OK; `py_compile` changed files OK; `git diff --check` clean.
- Owner addendum `plans/ADMINBOT-ACTION-ROUTER-ADDENDUM.md` remains respected as general no-fit/universality constraint; no new R06/Action Router scope opened; catalog is general known-family/provider set with unknown safe (no example-only fitting).

## Residual / live notes

- No real product LLM or independent judge model was called; real behavioural PASS remains blocked until a configured independent known model pair is available. Engineering release readiness for this branch at `ae192a8ec` is PASS locally; production deploy was not performed.
- Action Router addendum acceptance (universal combinations, adjacent chats, composite tasks, pricing by actual actions, new capabilities across goals) belongs to the separate combined audit review.

## Raw logs

- `independent_probe_r4.log` (+ `independent_probe_r4.py`) — exact/bad provider prefixes, broad known families, independence matrix, secret-free identity.
- `focused_regression.log`, `matrix_run.log`, `baseline_run.log`, `behavioral_eval_run.log`, `changed_files.txt` — regression/evidence/scope checks.
