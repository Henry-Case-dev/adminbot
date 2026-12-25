# Independent verification — fc-trust-01 requirements-map reconciliation (2026-12-25)

Scope: non-authoring verification of candidate `ea5cf1b49a9c3f4128dd8412cb113567efd07ee6`
on `fc-trust-01-reconcile-2.58.390`, base `69676d2b273f499c3a795a53ac79a9998b2e0b68`.
No source/map/evidence/owner files edited; only `checks/` written. No ship/fix verdict.

## 1. Identity / scope — PASS (with minor hygiene note)
- Worktree clean at HEAD `ea5cf1b49`; base `69676d2b2` is ancestor; branch matches.
- Changed files (25) are only under `plans/features/fc-trust-01/` (map, evidence/reconcile-2.58.390) and `plans/owner_inputs/2026-12-25-audit-release-2.58.386-390.md`.
  No product code, prompts, Personality/Style/Expression, config/settings, tariffs, PERMsoc or AGENTS.md.
- `full.diff` in bundle equals `git diff base..HEAD` byte-for-byte; bundle `changed_files/` hashes equal worktree files.
- Owner input sha256 `521a49ad...` matches map reference; `reconciliation.md` sha256 `eed1404b...`.
- `git diff --check`: **fails** only on trailing whitespace/newline markers inside added raw evidence `.txt` logs (fct135, fct222, fct224_groups, fct317_limits_antispam), not in map/JSON or product code. Hygiene discrepancy, not behavioral.

## 2. Map honesty / counts — PASS
Recomputed `disposition=required` counts (items 106 + additional 35 = 141):
- Before: items PENDING 3 / READY_FOR_LIVE 9 / REVIEW 54 / VERIFIED 40; additional PENDING 12 / READY_FOR_LIVE 1 / REVIEW 4 / VERIFIED 18
  => totals PENDING 15, READY_FOR_LIVE 10, REVIEW 58, VERIFIED 58. Matches claim.
- After: items READY_FOR_LIVE 9 / REVIEW 53 / VERIFIED 44; additional PENDING 12 / READY_FOR_LIVE 1 / REVIEW 2 / VERIFIED 20
  => totals PENDING 12, READY_FOR_LIVE 10, REVIEW 55, VERIFIED 64. Matches claim.
- Exactly 9 rows changed status:
  - VERIFIED (+6): FCT-011 items L00033–L00036 **plus** additional `MAN-FCT-11` (FCT-011), and FCT-317 `MAN-FCT-26`.
    Note: task brief said "FCT-011 (4 rows) and FCT-317 (1 row)"; actual is 6 rows (5 FCT-011 rows incl. MAN-FCT-11 + 1 FCT-317), consistent with +6 VERIFIED and reconciliation.md. Review-r2 explicitly lists 5 FCT-011 rows (L00033–36 + MAN-FCT-11) and FCT-317 as APPROVED_FOR_BINDING/VERIFIED.
  - PENDING→REVIEW (+3): FCT-175 `L00243`, FCT-223 `L00282`, FCT-224 `L00283`, each with explicit (a) mandatory local simulation / (b) delivered code in 2.58.390 / (c) optional external observation not performed split.
  - No other promotion. FCT-135 `L00207` and FCT-222 `L00281` stayed REVIEW with current failing probes documented; FCT-176 note explicitly says Telegram observation not performed/optional, status stays READY_FOR_LIVE. No fake PASS.
- Only row fields changed: `status`, `evidence`, `status_note`, `next_execution`; source text/excerpt/acceptance/reason/disposition/live flags unchanged (also for additional_requirements).
- All 23 new evidence entries point to existing files with matching sha256 (verified independently); all `evidence_refs` in new binding match. Historical missing paths unchanged (34 paths/194 links across required rows before and after, per §7; no new missing paths).
- Evidence `candidate_commit` for new entries is product candidate `b5d1dda52...` with observation stating HEAD `69676d2b`; historical entries keep historical candidates (`8daef97c8`, `07eb6302d`). Sensible; reconciliation artifact paths are added in candidate commit `ea5cf1b` (HEAD+1) but product identity is 2.58.390.
- `requirements_gate.py check --stage plan` reports 2 errors, both **pre-existing** (identical on before map): `FCT-211: duplicate req_id with inconsistent owner/acceptance/status` (L00008 REVIEW vs MAN-FCT-06 VERIFIED) and missing `plans/features/fc-trust-01/slice-graph.json`. No new gate error from reconciliation.

## 3. Raw evidence and independent reruns — PASS (no fabrication found)
Environment: `/scratch/r05-venv312/bin/python -m pytest -q -p no:cacheprovider`, `ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1`, worktree HEAD.
- `tests/test_fc_trust_*.py`: **330 passed, 7 skipped**, exit 0 — matches raw.
- FCT-011 probe `TestFCT011ControlBase`: **3 passed**, exit 0 — matches; probe verifies non-empty product scan, absence of control markers, semantic retrieval, off-topic negative control.
- FCT-317 focused suite (`test_fc_trust_retrieval`, `test_factcheck_resources`, `test_evol_fc_admission`, `test_debug_config`): **127 passed**, exit 0 — matches. Combined run with `test_hot_config.py` recorded 2 failures/119 passed honestly; failures are stale non-JSON mocks in unchanged `tests/test_hot_config.py`, not hidden.
- FCT-175 (`tests/test_search_aggregator.py`, `tests/test_search_source_dates.py`): **54 passed**, exit 0 — matches; raw log records `TAVILY_API_KEY=False`, `EXA_API_KEY=False`, no live keys/provider claimed; historical 2.58.275 live record presented only as historical.
- FCT-223 available-model simulation: reran `run_factcheck_available_model.py` independently into `/tmp/opencode/fc_verify` for R1–R4 and replays A1/A14/A2/H1. All **8/8 completed, errors=[]**, same delivered lengths/evidence/runs/leaks/stages; normalized diff vs committed results shows only nondeterministic run/correlation IDs, timestamps, durations/timeout_budget. Committed raw `summary.json` consistent (all statuses completed, errors [], factcheck_runs=1, evidence 1–2, claim_trace=true, ledger row=1, SendMessage id 1001); result sha256 values match. R3 public delivered text contains no `USD/RUB` (present only in evidence/trace as documented). This is local simulation/replay with real product handlers/orchestrator/service/planner/renderer/delivery and simulated/replayed external search/fetch/Vision/LLM; live providers/Telegram NOT claimed.
- FCT-224 adjacent regression: raw group counts match map/doc exactly (direct 273/2 failed; search 73; vision 25/38 skipped; reply_media 151/5 failed; commands_admin 106; style_qrng 152/3 failed; selfdiag 142; memory_history 96/1 skipped; pg 47; summary_memory teardown timeout exit 1; standalone rerun individual test passed, full file timed out again). Raw combined-run timeout preserved honestly; no green PASS claimed. All listed failing/timed-out test and source files have empty `git diff ab2b5934..bad649365` (unchanged 2.58.389→2.58.390). Note: classification of some adjacent failures (e.g. media/reply behavior) as "stale tests" is plausibly pre-existing external-subsystem debt rather than proven test staleness; they are outside FC-TRUST changed files and row remains REVIEW without VERIFIED claim.
- FCT-135 focused suite: **176 passed, 1 failed**, exit 1 — matches raw. Actual failure reproduced: `test_evol_reply_context_consumers.py::TestDirectWindowSpeech::test_global_context_carries_relations_without_service_ids`; stale MagicMock without `first_name`/`last_name` yields `<MagicMock name='mock.from_user.first_name' ...>` in `UserResolutionMap`, so regex `Вася — 10` fails. Row stays REVIEW honestly.
- FCT-222 probe `TestFCT222FiveDistinctions`: **2 failed**, exit 1 — matches raw; fails on structured basis (`evidence` vs expected `logical`) and R05 renderer headline `Разбор.` vs expected `Недостаточно данных для проверки`. Row stays REVIEW honestly.
- Product/deployed identity checked: `bad649365` tree `5ddafa39...`, ancestor of HEAD; `b5d1dda52` ancestor of `bad649365`; diff `b5d1dda52 vs bad649365` is version pins/metadata/evidence only (no service/handler/web product logic); diff `ab2b5934..bad649365` source changes limited to FC-TRUST files + settings/version + web FC-TRUST UI + tests/evidence. No live provider/Telegram/E2E claimed as performed in new notes/evidence.

## 4. Discrepancies / risks (not ship/fix verdict)
1. `git diff --check` fails on trailing whitespace inside raw pytest logs (4 added `.txt` files). Cosmetic/hygiene.
2. Brief's "FCT-011 (4 rows) + FCT-317 (1 row)" undercounts actual promotions: 6 rows total (FCT-011 has 5 rows incl. additional `MAN-FCT-11`, plus `MAN-FCT-26`); map/doc counts are internally consistent.
3. `requirements_gate.py check --stage plan` fails with 2 pre-existing errors (FCT-211 duplicate inconsistent status; missing `slice-graph.json`); unchanged by this candidate.
4. New evidence entries use `candidate_commit=b5d1dda52` (product candidate) while artifact files were added at HEAD `ea5cf1b`; observation text states HEAD `69676d2b` and product candidate, so identity is documented, but strict candidate-path provenance may need reviewer attention if gate enforces candidate-bound paths at review stage.
5. FCT-224 adjacent failure classification as "stale expectations" is not independently proven for every adjacent failure; regardless, files unchanged 389→390 and row stays REVIEW with no fake PASS.
6. Real live providers/Telegram were not run/verified here; all such claims are explicitly marked not performed/optional in the map.
