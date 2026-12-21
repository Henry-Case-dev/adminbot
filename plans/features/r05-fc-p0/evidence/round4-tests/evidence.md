# P0-R05-FC B5 residual factcheck test migration (round4-tests)

- Branch: `feature/p0-fc-round4-tests`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-ROUND4-TESTS-4a3011552a4d-c1e06b39`
- Base: `9c7d61e8efcdbcd7c4b6ca1ef230a8baf8aaec08` (`fix(factcheck): resolve B5 product defects and restore active tool capability`)
- Scope: tests + evidence only; product services/prompts/settings/personality untouched; no deploy/finish.

## Results (exact commands)

Target files (per-file in `per_file_results.txt`):
- `tests/test_evol_fc_evidence_style.py` — **24 passed, 1 xfailed** (24 old tests migrated + 1 strict-xfail product defect regression).
- `tests/test_evol_fc_admission.py` — **22 passed**.
- `tests/test_ur26_init_fc_payloads.py` — **10 passed**.
- `tests/test_evol_factcheck_critical.py` — **10 passed, 1 xfailed** (all 10 former skipped style-layer tests migrated; no per-test skip remains).
- `tests/test_rlr_factcheck_numeric_stage.py` — **9 passed, 2 xfailed** (all 6 former skipped legacy numeric tests migrated; 2 strict-xfail B1 regressions).
- `tests/test_r05_fc_factcheck.py` — **39 passed** (36 restored + 1 new active signature test + explicit 81-property map in `r05_fc_mapping.md`).
- Combined 6 target files: **114 passed, 4 xfailed**.

Related residual factcheck suite (P0 semantics, media, fc_trust, acceptance, targets):
`pytest_related_residual.txt` → **585 passed, 7 skipped, 4 xfailed** (65.98s).
Baseline debt (pre-existing at base, outside candidate/suite; owner Core/Expression marker absent in fixtures):
`pytest_voice01_baseline.txt` → `tests/test_asap_fc_voice01_verbalizer.py`: **6 failed, 34 passed** (same 6 as base comparison in round3).

Hygiene:
- `git diff --check` → exit 0 (`diff_check.txt`).
- `py_compile` all 6 changed test modules → exit 0 (`py_compile.txt`).
- No module-level skips; no `P0-OBSOLETE-LEGACY-TESTS`; no `pytest.skip` in assigned files; only 4 strict xfails with concrete product-bug reasons/repro.

## Migration summary

- **test_evol_fc_evidence_style.py**: replaced lexical fixtures (`_plan` without scope, `claim_relevance`, regex foreign_terms/timeframe/metrics, automatic stale/off-topic drop) with structured semantic scope/re-assessment/service pipeline. `StyleLLM` controls only external model/retrieval/network/Telegram boundaries; planner/retrieval/semantics/numeric integrity/merge/verifier/renderer remain real. SC1–SC12 and F1–F5 now assert active invariants (per-claim search attempts, model-planned refinement, numeric integrity gaps, no_relation/context not published, model foreign_terms/English query, model period/event_at + stale provenance, conflicting/partial explanations, provider/timeout technical classification, real-run links, partial style structure, style isolation/fallback, delivery split/no stale links, text-free telemetry, units/scale/currency numeric contract). 1 new strict xfail for provider status masking bug.
- **test_evol_fc_admission.py**: `_verdict_service` exposes controlled async `analyze_factcheck_scope`/`assess_factcheck_evidence` boundary; `_fake_envelope` returns real `TemporalClaimEnvelope`; retrieval fake accepts active kwargs; scenario 7 insufficiency assertion uses active renderer text (generic headline removed by R05-FC) while checking no no_claim/no technical stamp; cooldown fixture isolates persistent tracker.
- **test_ur26_init_fc_payloads.py**: payload-event tests drive the retained two-call Stage-1/Stage-2 emitter via `_check_claim_pipeline` (public `check_claim` is structured semantic and covered by `test_factcheck_two_call_round1022.py`); `_TempLLM` handles semantic scope/assessment/verify; temporal verdict separation test keeps unbacked_positive path and runs a structured open-evidence call for validator event. Isolates leaked `settings` instance flag.
- **test_evol_factcheck_critical.py**: removed all 9 skip decorators (10 tests incl. parametrized); `StepLLM` handles semantic scope/assess/verdict/validator/verbalizer/verify; `_scope_and_outcome` builds server-ID scope/coverage from model verdict; style-layer cases assert directive/Core/Expression isolation on actual writer prompts; case7 supplies active `verified_blocks` and fallback verdict without blocks; case8 tests active structured route plus retained two-call/single routes; case6 strict-xfailed due critique-OFF verified_blocks bug.
- **test_rlr_factcheck_numeric_stage.py**: all 6 legacy pipeline skips migrated to active envelope contract (SemanticScope + structured retrieval/assessment + validator/Writer verification); invented numbers rejected via numeric contract/repair/reject, validated numbers/unsupported/refuted behavior asserted, no post-L2 rewrite tested against real source. B1-dependent 2 tests strict-xfailed with exact repro.
- **test_r05_fc_factcheck.py**: explicit mapping of all 81 base properties in `r05_fc_mapping.md`; retained P0 counterexamples/media/OCR/provenance/Interfax/chunking/merge-by-ID; added model-owned signature inclusion/exclusion-with-basis test. Obsolete lexical/heuristic contracts marked; residual media/album/forward-date properties mapped to already-active files without weak duplication.

## Product defects reported (not fixed here)
See `product_defects.md` + `repro_product_defects.py` / `repro_product_defects.txt`:
1. B1 active Writer numeric contract rejects valid Writer text (`1200 сообщений` year bug, `мм`→`м` unit parse, literal object/metric stem gating, measurement unit ignored).
2. Critique-section OFF strips only `verdict_text`, not `uncertainty['verified_blocks']` used by active renderer.
3. Provider/timeout `status_detail` masked to `no_relevant_sources` by `no_relation` assessments of other claims' docs; gap note/search_status still technical.

## Commands

```bash
/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_evol_fc_evidence_style.py tests/test_evol_fc_admission.py \
  tests/test_ur26_init_fc_payloads.py tests/test_evol_factcheck_critical.py \
  tests/test_rlr_factcheck_numeric_stage.py tests/test_r05_fc_factcheck.py
# 114 passed, 4 xfailed

/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_p0_r05_fc_semantics.py tests/test_factcheck_media_2026_10_25.py \
  tests/test_fc_trust_*.py tests/factcheck_acceptance/test_*.py \
  tests/test_evol_fc_evidence_style.py tests/test_evol_fc_admission.py \
  tests/test_ur26_init_fc_payloads.py tests/test_evol_factcheck_critical.py \
  tests/test_rlr_factcheck_numeric_stage.py tests/test_r05_fc_factcheck.py
# 585 passed, 7 skipped, 4 xfailed

PYTHONPATH=. /scratch/r05-venv312/bin/python \
  plans/features/r05-fc-p0/evidence/round4-tests/repro_product_defects.py
```
