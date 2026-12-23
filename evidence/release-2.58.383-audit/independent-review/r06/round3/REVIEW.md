# Independent review — R06 closure round 3 (B3 residual targeted recheck)

## Verdict

**FAIL — engineering release readiness for candidate `feature/audit-r06-closure-2026-12-23` HEAD `998d07ca009dd5973a2570b75ee1f4c172cc4c5a` (code `a492b1720`).**

The round-2 known-family false negatives are fixed broadly and independently verified (Llama/Qwen/QwQ/Amazon Nova and other real families normalize correctly; distinct known pairs are independent; unknown ordinary names/customproxy/unknown fallback stay diagnostic). One concrete B3 residual remains: the provider-prefix check still accepts **any** provider prefix starting with `vertex` (`prefix.startswith("vertex")`), so arbitrary unknown/custom provider prefixes such as `vertexevil/...` and `vertex-malicious/...` are treated as known and can produce `independent=True`.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e`, HEAD `998d07ca009dd5973a2570b75ee1f4c172cc4c5a`, tree `c87ce587f958e69f517303f587b0656de9c0e794`, branch `feature/audit-r06-closure-2026-12-23`, `HEAD == origin/...`, clean;
- code commit `a492b1720`; base production 2.58.381 `ef156bd5c` and prior round commits are ancestors;
- READ-ONLY review; no product edits/deploy/real model/paid calls/secrets. Owner addendum `plans/ADMINBOT-ACTION-ROUTER-ADDENDUM.md` read fully; applied only as general no-fit/universality constraint; no new Action Router/R06 scope opened.

## Remaining blocker

### B3 residual (§7.2 / E3) — unknown provider prefixes beginning with `vertex` bypass unknown-identity safety

Code: `evidence/r06-personality-all-replies/scripts/behavioral_eval.py::_canonical_model_name` (~655–662).

The slash-prefix branch is:
```python
if prefix in _KNOWN_PROVIDER_PREFIXES or prefix.startswith("vertex"):
    raw = (...)
    continue
return ""
```
`_KNOWN_PROVIDER_PREFIXES` now explicitly contains `vertex`, `vertex-ai`, `vertex_ai`; the extra `prefix.startswith("vertex")` admits arbitrary unrecognized prefixes such as `vertexevil`, `vertex-malicious`, `vertex_proxy` and strips them as if they were known providers.

Independent probe (`independent_probe_r3.log` → `unknown`, `independence_matrix`):
- `vertexevil/llama-3.1-70b-instruct` → canonical `"llama-3-1-70b-instruct"` (should be `""`/unknown);
- `vertexevil/gpt-4o` → canonical `"gpt-4o"` (should be unknown);
- `vertex-malicious/claude-3-5-sonnet` → canonical `"claude-3-5-sonnet"` (should be unknown);
- `vertexevil/llama-3.1-70b-instruct` vs `gpt-4o` → `independent: true`, reason `distinct_known_models` (false positive from an unknown/custom provider prefix);
- control `customproxy/gpt-4o` → `""` / `unknown_model_identity` (correct); `vertexevil/gpt-4o` vs `gpt-4o` happens to return matching false only because the unknown prefix was stripped to the same model, masking the unknown-prefix bug.

This violates the explicit recheck requirement: "unknown names/customproxy/future/unknown fallback -> unknown_model_identity diagnostic only; no false positives for arbitrary unknown tokens; catalog general/non-exhaustive but unknown safe." Using `startswith("vertex")` instead of exact known provider aliases is a loose/fitted shortcut; it must be removed or restricted to exact recognized Vertex aliases.

Required correction: accept only exact recognized provider/org prefixes from the catalog (including exact Vertex aliases if needed); arbitrary prefixes beginning with `vertex` must return unknown identity → diagnostic only.

## Verified fixes and preserved contracts

### known-family normalization & independence — PASS except above prefix edge
Independent probe (`independent_probe_r3.log`):
- All broad known-family samples normalized to expected canonical values (`known failures: {}`), including:
  `meta-llama/llama-3.1-70b-instruct`, `llama-3.3-70b-versatile`, `Meta-Llama/Llama_3.1_70B_Instruct`, `qwen-max`, `qwen-plus`, `Qwen/Qwen2.5-72B-Instruct`, `qwq-32b`, `amazon.nova-pro-v1`, `amazon.nova-lite-v1`, `amazon/nova-pro`, `aws/nova-pro-v1`, GPT/ChatGPT/o1/o3, Claude/Gemini/DeepSeek/Mistral/Mixtral/Codestral/Command/Grok/Sonar/Phi/Yi/GLM/Kimi/Moonshot/MiniMax/Aya/Ernie/Hunyuan/Granite/Jamba/Mercury;
- ordinary unknown names (`mystery-alpha`, `some-future-model-9`, `gptx-4o`, `llamax`, `novax`, `o2-mini`, `totallynew-1`, `unknown/unknown`), unknown slash prefixes (`customproxy/gpt-4o`, `myorg/llama-3.1`, `models/customproxy/gpt-4o`, `openrouter/customproxy/gpt-4o`), unknown colon prefix `custom:gpt-4o` → `""`;
- same provider/org alias pairs (`meta-llama/llama-3.1-70b-instruct` vs `llama-3.1-70b-instruct`, `amazon.nova-pro-v1` vs `amazon/nova-pro-v1`, `qwen-max` vs `qwen/qwen-max`, `anthropic/claude-3-5-sonnet-20241022` vs `claude-3-5-sonnet-latest`) → `matching_model_identity`, independent false;
- same model different provider hosts → matching false; matching known fallback → matching false; matching/unknown fallback → unknown false; distinct known pairs (gpt-4o vs Llama/Nova/Qwen; Llama vs Claude/QwQ; Mistral vs Command) → independent true;
- unknown fallback `mystery-reserve` → `unknown_model_identity` false; no secrets/URLs in identity result (`no_secret_identity: true`).
- Catalog is family-based and general, not limited to test-example strings; the remaining failure is the overly broad `vertex*` prefix shortcut.

### B1/B2/E1/E2 preservation
- `services/prompt_composer.py`, `services/direct_chat_service.py`, handlers and B1/B2 tests are unchanged since round-2 verified PASS (`git diff 97a325c63..HEAD` touches only `behavioral_eval.py`, `tests/test_audit_r06_closure_2026_12_23.py` and evidence/README).
- Round-2 B1/B2 PASS remains valid; focused suite including B1/B2/E1/E2 tests independently re-run: **614 passed** in 70.30s (`focused_regression.log`).
- R06 simulator matrix independently re-run: `{"total_ids": 73, "actual_runs": 231, "passed": 231, "failed": 0}` (`matrix_run.log`).
- Baseline compare independently re-run: `{"baseline_failures_fixed": 7, "candidate_failures": 0}` (`baseline_run.log`).
- Behavioral evaluator re-run honestly returns `blocked_no_product_llm`, no fake PASS (`behavioral_eval_run.log`).
- No prompt/settings/PERMsoc/UI/JS changes relative production base `ef156bd5c`; `changed_files.txt` recorded; branch clean/pushed; base ancestor; `node --check web/app.js` OK; `py_compile` changed files OK; `git diff --check` clean.

## Residual / live notes

- No real product LLM/independent judge model was called; real behavioural PASS remains blocked until a configured independent known model pair is available and the `vertex*` unknown-prefix blocker is fixed.
- Owner Action Router addendum remains for the separate combined audit review; this targeted R06 recheck did not open new Action Router scope.

## Raw logs

- `independent_probe_r3.log` (+ `independent_probe_r3.py`) — broad known-family, unknown-token/prefix, independence matrix and secret-free probe.
- `focused_regression.log`, `matrix_run.log`, `baseline_run.log`, `behavioral_eval_run.log`, `changed_files.txt` — regression/evidence/scope checks.
