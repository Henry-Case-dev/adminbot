# Delta verification round 2 — fc-trust-01 map reconciliation (2026-12-25)

Non-authoring verification of candidate `9b0ffd2ca96d8132aca6c2cbe400dcd02e5497eb`
(prev `ea5cf1b49a9c3f4128dd8412cb113567efd07ee6`, base `69676d2b273f499c3a795a53ac79a9998b2e0b68`).
No source/map/evidence/owner files edited; outputs only under `checks/` and `/tmp/opencode` (cleaned).
No ship/fix verdict.

## 1. Identity / scope — PASS
- Worktree clean at `9b0ffd2ca`; branch `fc-trust-01-reconcile-2.58.390`; both base `69676d2b2` and prev `ea5cf1b49` are ancestors.
- `git diff --name-only ea5cf1b49..HEAD` (17 files): only `plans/features/fc-trust-01/evidence/reconcile-2.58.390/` (probe, new raw, updated raw headings/whitespace, reconciliation.md) and `requirements-map.json`. No product code, prompts, settings, tariffs, PERMsoc; full diff vs base remains only map/evidence/owner-input.
- `git diff --check ea5cf1b49..HEAD` and full `git diff --check 69676d2b2..HEAD`: clean. `git show --check HEAD`: exit 0.
- Bundle consistency: `round2.diff` == `git diff ea5cf1b49..HEAD`; `full.diff` == `git diff base..HEAD`; `changed_files/` hashes == worktree; `requirements-map.after.json` == worktree map.

## 2. Probe truthfulness / meaning — PASS (with one honest scope limit)
- Read `plans/features/fc-trust-01/evidence/reconcile-2.58.390/probes/probe_fct317_max_symbols.py` (261 lines).
- Real product path executed: `FactCheckService.check_claim()` -> semantic scope/evidence assessment/temporal verdict/validator -> `_temporal_verbalize` -> `semantic_verify_writer`. Only external boundaries are controlled: LLM JSON/text responses, search-result string, SafeFetcher text; `resolve_factcheck_limits[_sync]` is stubbed to `_off_limits()` during active runs so retrieval budgets do not gate the probe.
- Hot-cache wiring is real product `hot.set_config_cache(_FakeCache({"limits.factcheck_max_symbols": 555}))` read by `hot.get("limits.factcheck_max_symbols", settings.FACTCHECK_MAX_SYMBOLS)` inside `_temporal_verbalize` (`services/factcheck_service.py:5971`) and substituted via `.replace("{max_symbols}", str(max_symbols))` after `resolve_prompt`; not a fake injected value.
- Independent rerun at `9b0ffd2ca` (`ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python .../probe_fct317_max_symbols.py`): exit 0, 18 `PASS`, 0 `FAIL`, `ALL CHECKS PASSED`. Output body is line-for-line equal to raw `fct317_max_symbols_wiring_2.58.390.txt` after `APP_VERSION=` (raw metadata heading excluded; raw records run checkout HEAD `ea5cf1b49` with product files matching candidate — honest, product bytes unchanged by round2).
- Probe output confirms:
  - active verbalizer prompt contains runtime `{max_symbols}` placeholder;
  - hot cache 555 => Writer system prompt has `ОБЪЕМ: не более 555 символов`, no `{max_symbols}`, no fallback `4000`;
  - no-cache => settings fallback `ОБЪЕМ: не более 4000 символов`, no `{max_symbols}`, no leftover 555;
  - `separation_limits={"base_seconds":120.0,"max_seconds":600.0,"total_queries":64,"search_text_chars":100000,...}` matches planner constants and is independent of max_symbols; cooldown key read independently (`7.0` from hot cache, default otherwise) and not conflated with answer length; search passed legacy arg `max_args=[2500]`, which observation honestly explains (SearchAggregator no longer slices results; answer length governed by Writer prompt).
- Scope limit: probe itself does not exercise end-to-end cooldown enforcement; it checks separation at limits/hot-get level. Existing focused suite covers cooldown/single-flight/antispam (`tests/test_evol_fc_admission.py` cooldown/single-flight tests, `test_factcheck_resources.py` budget tests) and was rerun (see §4).
- `raw/fct317_limits_antispam_2.58.390.txt` still records 2 failures / 119 passed for combined run with `test_hot_config.py`: stale mocks return non-JSON (`'вердикт'`/`'ок'`) to active structured scope before legacy assertions (`SemanticError: model returned non-JSON`); reconciliation and map explicitly say failures are visible and NOT used as proof/pass. Accurate, no fake green.

## 3. Map honesty — PASS
- Required counts unchanged from round 1 and recomputed: before PENDING 15 / READY_FOR_LIVE 10 / REVIEW 58 / VERIFIED 58; after PENDING 12 / READY_FOR_LIVE 10 / REVIEW 55 / VERIFIED 64; required rows 141 (items 106 + additional 35).
- Delta map changes: raw artifact hash refreshes on FCT-011 (4+1 rows), FCT-135, FCT-175, FCT-222 (content unchanged; headings/trailing whitespace updated), plus FCT-224 wording narrowed, FCT-317 evidence/note updated, binding_2026_12_25_2_58_390 evidence refs (13, all sha256 match). Status changed only in round 1 (9 rows); round 2 changed no statuses.
- FCT-317 (`MAN-FCT-26`) remains VERIFIED with candidate-bound evidence covering acceptance axes:
  - historical review-r2 APPROVED_FOR_BINDING/VERIFIED (2.58.275);
  - focused suite 127 passed (retrieval/resources/admission/debug_config) covering separate search-evidence budget, cooldown/single-flight/antispam, param registration;
  - new active-path max_symbols wiring probe ALL CHECKS PASSED (hot 555 / fallback 4000 in real Writer system prompt; budgets/cooldown separate).
  - Raw `fct317_max_symbols_wiring_2.58.390.txt` sha `bc5105c8...` and `fct317_clean_2.58.390.txt` sha `7df0495d...` match map; all evidence entries across map with sha256 have 0 mismatches; no new missing paths (35 historical missing paths unchanged).
- FCT-224 wording narrowed honestly: status_note says failing/timeout test files unchanged 389→390, root causes not separately classified, no fake PASS, REVIEW; evidence observation says reason not classified. FCT-175/FCT-223/FCT-135/FCT-222 notes/evidence claims unchanged materially; statuses remain REVIEW honestly (FCT-135/FCT-222 current failures retained; FCT-175/223 no live claim).
- Candidate identity coherent: map top-level `candidate_commit=b5d1dda52`, `deployed_commit=bad649365`, deployed 2.58.390; raw headings add consistent identity note (product/test bytes match except version pin `config/settings.py` + `tests/test_r04_04_qrng_matrix.py`, deployed also carries release evidence/map metadata). Diff `b5d1dda52..bad649365` confirms version/metadata/evidence only.

## 4. Focused suite rerun — PASS
- Fresh run at `9b0ffd2ca` with `ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1 /scratch/r05-venv312/bin/python -m pytest -q -p no:cacheprovider tests/test_fc_trust_retrieval.py tests/test_factcheck_resources.py tests/test_evol_fc_admission.py tests/test_debug_config.py`:
  **127 passed**, exit 0 — matches raw/map. No assertions weakened (delta touches no tests/product code; only evidence/map files changed).

## 5. Remaining risks / honest limits (no verdict)
1. Real live providers/Telegram were not run or evidenced in round 2; map explicitly marks those as not performed/optional. FCT-175/223 remain REVIEW and no live E2E is claimed.
2. Probe raw heading records checkout HEAD `ea5cf1b49` (probe file was added at `9b0ffd2ca`); product/test bytes are unchanged between those commits and independent rerun at `9b0ffd2ca` reproduces identical output body. Documented in map/raw, not hidden.
3. Probe disables real retrieval-budget resolution in the active `check_claim` run (`_off_limits`) and checks budget/cooldown separation through `resolve_factcheck_limits_sync` + `hot.get`; actual cooldown enforcement relies on the 127 suite, not the probe alone.
4. `requirements_gate.py check --stage plan` still has the 2 pre-existing errors noted in round 1 (FCT-211 duplicate inconsistent status; missing `slice-graph.json`); round 2 introduces none.
5. FCT-224 adjacent failures/timeouts remain open (root cause unclassified in this scope; files unchanged 389→390), no green PASS claimed; status REVIEW.
6. `round1-checks/` and older round-1 files remain in bundle alongside new `round2-verification-*`; outputs are separate and no files outside `checks/` were modified.
