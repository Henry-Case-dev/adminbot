# Independent review — R06 audit closure round 2 (B1/B2/B3 targeted recheck)

## Verdict

**FAIL — engineering release readiness for candidate `feature/audit-r06-closure-2026-12-23` HEAD `6ae642e66fc5a88895697abab78e8935f1a51ccc` (code `97a325c63`).**

B1 (explicit source contract) and B2 (dates/times/amounts and status/negation seal) are independently verified fixed. B1/B2 round-1 probes now pass, E1/E2 and all regression claims rechecked. One concrete residual defect remains in B3: the newly introduced known-model catalog has broken real-family patterns, so common recognized models normalize to unknown and known distinct pairs are denied independence.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e`, branch `feature/audit-r06-closure-2026-12-23`, HEAD `6ae642e66fc5a88895697abab78e8935f1a51ccc`, tree `7a59ba12dcb0b080a7bff6fafb7b922765dc5309`, `HEAD == origin/...`, clean;
- code commit `97a325c63`; base production 2.58.381 `ef156bd5c` and previous `eb4a587ef`/`e2442fa9c` are ancestors;
- READ-ONLY review; no product edits/deploy/real model/paid calls/secrets. Owner addendum `plans/ADMINBOT-ACTION-ROUTER-ADDENDUM.md` read fully; applied here only as general no-fit/universality constraint; no new R06/Action Router code scope was opened.

## Remaining blocker

### B3 residual (§7.2 / E3) — known model catalog rejects real recognized families due to normalization/pattern mismatch

Code: `evidence/r06-personality-all-replies/scripts/behavioral_eval.py::_KNOWN_MODEL_PATTERNS`, `_canonical_model_name` (~605–690).

The new catalog is not fitted to the candidate tests' `gpt-4o`/`claude`/`deepseek` strings only; however several patterns are internally inconsistent with the normalizer and reject real public known models:
- `_canonical_model_name` lowercases and replaces `.`/`_` with `-` **before** matching `_KNOWN_MODEL_PATTERNS`; the `amazon\.nova-...` pattern requires a literal dot, so `amazon.nova-pro-v1` / `amazon.nova-lite-v1` can never match and normalize to `""`.
- `llama[a-z0-9][a-z0-9\-]*` requires a letter/digit immediately after `llama`; common `llama-3.1-70b-instruct` / `llama-3.3-70b-versatile` (and even provider-prefixed `meta-llama/llama-3.1-70b-instruct`, with `meta-llama` in the known provider prefix set) normalize to `""`.
- `qwen[a-z0-9]...` and `qwq[a-z0-9]...` likewise reject hyphenated common names `qwen-max`, `qwen-plus`, `qwq-32b` -> `""`.

Independent probe (`catalog_probe.log`, `independent_probe_r2.log` → `e3`):
- `gpt-4o` vs `meta-llama/llama-3.1-70b-instruct` → `independent: false`, reason `unknown_model_identity` (should be verified known distinct pair → `true`);
- `gpt-4o` vs `amazon.nova-pro-v1` → `unknown_model_identity` instead of independent;
- `gpt-4o` vs `qwen-max` → `unknown_model_identity`;
- `meta-llama/llama-3.1-70b-instruct` vs `claude-3-5-sonnet` → `unknown_model_identity`;
- canonical outputs: `meta-llama/llama-3.1-70b-instruct=""`, `llama-3.3-70b-versatile=""`, `qwen-max=""`, `qwq-32b=""`, `amazon.nova-pro-v1=""`; `gpt-4o`, `claude-3-5-sonnet-20241022`, `mistral-large-latest`, `deepseek-chat`, `grok-2-latest` work.

This violates the explicit recheck requirement: "known distinct model pair independent true" and "catalog isn't fitted to test strings/only examples (known families/providers real general list, unknown -> diagnostic)." Unknown arbitrary names correctly stay diagnostic after round1; this is the opposite false-negative class for known families, making real independent judge/model pairs (e.g. Llama/Qwen/Nova) impossible to pass.

Required correction: align catalog normalization/patterns for real known families (apply family matching before dot replacement or support `amazon[-.]nova`; allow hyphenated `llama-*`, `qwen-*`, `qwq-*` forms) and add independent known-family checks beyond the current test examples. Keep unknown/unrecognized names diagnostic.

## Verified fixes and preserved contracts

### B1 (§7.1 explicit source contract) — PASS
Independent probe (`independent_probe_r2.log` → `contract`):
- plain status string: exact original, **0** model calls;
- non-authorial partial prose `ProtectedText("Сервис услуг сейчас недоступен. Лимит 50 мб.", protected=("Лимит 50 мб.",))`: exact original, **0** calls, no status flip;
- non-authorial partial lexical `ProtectedText("Срок 2026-12-23", protected=("2026-12-23",))`: exact, **0** calls;
- non-authorial full `ProtectedText(..., protected=(full,))`: exact, **0** calls;
- `ProtectedText(..., authorial=True)` free phrase and `freeform=True` plain phrase: model called, role/answer delivered (`task_id=summary.l2` forwarded);
- model error returns exact fallback;
- legacy free_tasks plain string / CANCEL_DONE_TEXT, shop cancel plain `/paysupport` / partial ProtectedText: exact, **0** calls;
- all short status handlers checkup/search/web/factcheck handler/orchestrator/voice/video/youtube: exact original, **0** calls (`handlers` section).
Old/mixed tests adapted with explicit `authorial=True`; assertions/fact checks preserved; new B1/B2 regression test included in 614 focused run.

### B2 (§7.1 mixed speech integrity) — PASS
Independent probes (`independent_probe_r2.log` and round-1 `round1_probe_date_rerun.log`):
- dates `2026-12-23`, `23.12.2026`, `23/12/2026`: valid token output renders exact date; all bad outputs (spaced tokens, spaced/reordered dates, changed date `2027-01-01`, token + invented date) fall back to exact original template;
- times `18:30` and date-time `2026-12-23 18:30`: valid rendered exact; changed hour/spaced tokens/invented hour fallback exact;
- grouped sums `1 500`, NBSP `1\u00A0500`, `1 500 000 ₽`: valid rendered exact including separator/NBSP; split tokens/changed comma/changed amount fallback exact;
- Direct degraded clarification: old partial protected negation authorial template is sealed exact with **0** calls, no `размутил` claim; exact full template also exact with **0** calls; partial status/negation prose template sealed exact with **0** calls;
- valid mixed authorial commentary around factual tokens (date, time, NBSP amount, quote, command, URL) is called and preserves every fact;
- round-1 date probe now shows `date_case.exact_fallback=true`, `corrupted_2026_12_23=false`, `two_numbers_case` exact.
All channel status routes remain exact with zero model calls.

### B3 partial / preserved
- `mystery-alpha` vs `mystery-beta` → `independent=false`, `unknown_model_identity`;
- `customproxy/gpt-4o` vs `gpt-4o` → `independent=false`, `unknown_model_identity`;
- unknown fallback `mystery-reserve` → `independent=false`, `unknown_model_identity`;
- same model different client/provider host → matching false; known aliases `openai/gpt-4o` vs dated gpt-4o, `anthropic/claude-3-5-sonnet-20241022` vs `claude-3-5-sonnet-latest`, `google/gemini-1.5-pro-latest` vs `gemini-1.5-pro` → matching false;
- matching known fallback `deepseek-chat` → false; distinct known pair `gpt-4o`+fallback `deepseek-chat` vs `claude-3-5-sonnet` and `mistral-large-latest` vs `command-r-plus` → independent true;
- scoring non-independent remains diagnostic only; pairs/missing/repeats/long-answer tests still pass in focused suite; evaluator independently returns honest `blocked_no_product_llm` (`behavioral_eval_run.log`); no secrets exposed in identity output (provider host + model only).

### Regression / evidence / branch checks
- Focused suite independently run: **614 passed** in 71.96s (`focused_regression.log`).
- New test file included; B1/B2/B3 regression test passes.
- R06 simulator matrix independently re-run: `{"total_ids": 73, "actual_runs": 231, "passed": 231, "failed": 0}` (`matrix_run.log`).
- Baseline compare independently run: `{"baseline_failures_fixed": 7, "candidate_failures": 0}` (`baseline_run.log`).
- E1/E2 independent clean probe re-run (`round1_probe_e1e2_rerun.log`): non-buyer summary short call task `summary.l2` role once/full writer role once; protected status exact 0 short calls; cancel/repeat no role; long Direct verbatim role once; neighbour chat isolation; checkup role once — PASS.
- Behavioral evaluator re-run independently: `blocked_no_product_llm`, no fake PASS.
- No prompt/settings/PERMsoc/UI/JS changes relative base `ef156bd5c` (`changed_files.txt`); `services/prompt_composer.py` is functional code only; owner prompts untouched. Branch clean/pushed; base ancestor; `node --check web/app.js` OK; `py_compile` changed files OK; `git diff --check` clean.
- Evidence files updated in branch; no unrelated new findings. Action Router addendum read fully and applied only as general no-fit/universality constraint; this R06 branch has no Action Router mechanism changes, and the B3 catalog defect is within the explicitly assigned B3 behavior.

## Residual / live notes

- No real product LLM or independent judge model call was executed; real behavioral PASS remains blocked until a configured independent known model pair is available and B3 catalog normalization is fixed.
- Addendum's future combined audit acceptance (universal Action Router, adjacent-chat permissions, composite tasks, pricing by actual actions, new capability across goals) is not part of this R06 targeted recheck and remains for the separate combined review.

## Raw logs

- `independent_probe_r2.log` (+ `independent_probe_r2.py`) — B1/B2/B3 current-head probes.
- `round1_probe_date_rerun.log`, `round1_probe_e1e2_rerun.log` — round-1 own probes rerun on candidate.
- `catalog_probe.log` (+ `catalog_probe.py`) — known-family normalization/independence catalog probe.
- `focused_regression.log`, `matrix_run.log`, `baseline_run.log`, `behavioral_eval_run.log`, `changed_files.txt` — regression/evidence/scope checks.
