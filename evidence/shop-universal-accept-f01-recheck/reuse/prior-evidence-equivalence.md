# Reuse / equivalence — prior combined evidence → F-01 recheck

- Prior independent combined acceptance:
  `/scratch/worktrees/b09e23f3a1543f6e/SHOP-UNIVERSAL-ACCEPT-COMBINED/evidence/shop-universal-accept-combined`
  (branch `evidence/shop-universal-accept-combined` @ `b98775c502a6a098979f0d07920c4a73d7d7c56a`), bound to
  product candidate `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab` / tree
  `9d50edf66abdd96ae37e10f91f348de6c2400a32`.
- Fixed candidate `d04d56a435767df12dfc498ef97bf93f7f748251` / tree
  `b199fae45ac18f1dfc5a1cadf2341784647e5932` differs in product paths only:
  `web/api/routes.py`, `web/app.js` (plus tests
  `tests/js/prompt_operation_id_reload_test.js`,
  `tests/test_prompt_library_inheritance_01.py`,
  `tests/test_pvr_backend_state.py`). Config/services/handlers/tools/filters/
  SmartModule/scripts/version/schema/prompts unchanged.
- Reused scripts from prior evidence (`run_combined_seams.py`,
  `run_deterministic_acceptance.py`) were copied into this evidence directory,
  task label rebound, and **rerun on exact new candidate**: 93/93 and 150/150.
- Prior real-model evidence for unchanged semantic paths is context only here;
  focused real-model cases relevant to F-01/checkup were freshly run on exact
  new candidate in isolated VPS `/tmp` copy (`real-model/`). No prior
  real-model output is silently presented as new-candidate proof.
- Builder F-01 evidence `evidence/lp-combined-f01-fix-01` was used as finding/
  fix context; the HTTP probe, pytest/JS runs, real-model run and base
  reproduction in this package are independent.
