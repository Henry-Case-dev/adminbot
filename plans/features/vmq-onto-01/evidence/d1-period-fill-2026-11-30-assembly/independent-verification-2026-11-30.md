# D1 independent verification (2026-11-30)

## Identity

- Checkout: `fix/vmq-period-fill-loss`, clean at inspection.
- Evidence HEAD: `b34cd21d184f28a0442eee21904eb9f8d4f69c11`.
- Product candidate: `c92307c2e308ed610cbc2ccdc985a175d44e619c`; ancestor of HEAD.
- Base: `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` (2.58.259 assembly tip).
- Candidate delta from base: `services/direct_chat_service.py` and
  `tests/test_vmq_mem_slice_d.py`; retrieval selector/reservation implementation
  in `services/mca_retrieval_context.py` is unchanged.

## Verification

Using the repository interpreter `C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

- `pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q`:
  **3 passed**. The new bot-origin-only case retains the accepted 2025
  `period_fill` row and all base rows; the admissible-profile differential
  case still replaces the period row without changing the base slice.
- `pytest tests/test_vmq_mem07_oldrow_reservation.py tests/test_vmq_oldrow_person_delivery.py -q`:
  **30 passed**.
- Adjacent VMQ retrieval set (`slice_b`, `slice_c`, retrieval fixes, period
  intent, recent window, TIME-09 coverage): **131 passed, 1 failed**. The sole
  failure is `TestHistoricalMeaningSelection.test_quota_is_bounded_by_slots_and_never_adds_current_year`
  (`select_period_rows` returns four rows for `slots=2`); it is outside the D1
  diff and is recorded as pre-existing in the D1 builder evidence and the
  2.58.259 impacted-set output.
- Adjacent memory-plan/unified set (`test_mem_time_l1_scope.py`, unified
  retrieval, MCA-07): **80 passed, 3 failed**. The same three plan-rescope tests
  fail because test `fake_build` helpers reject the existing `author_uid`
  keyword. The 2.58.259 impacted-set output records these failures before D1;
  D1 changes neither that caller nor those tests.
- `git diff --check 1defb4e05..HEAD` reports trailing whitespace only in
  captured raw pytest output files (`mutation-*.txt`, `run-*.txt`), not product
  or test source.

The base RED is preserved in `red-base-1defb4e05.txt` and
`probe-base-1defb4e05.txt`; the candidate GREEN is independently reproduced
above and is also preserved in `green-fix-c92307c2e.txt` and
`probe-fix-c92307c2e.txt`. The saved base test demonstrates loss of row 5567
under bot-only profile results; the candidate test demonstrates its retention.

## Deployment boundary

The latest available deployment record is
`plans/features/fc-trust-01/evidence/release-2.58.259/raw/manifest-deploy.json`:
version `2.58.259`, deployed SHA
`bca5563be764dd3999b0cced9011e1e945bd9c0f`, timestamp
`2026-11-27T12:52:04.899529Z`. The deployed SHA is an ancestor of the D1 base;
it does not contain candidate `c92307c2e`. No later production identity or
postdeploy evidence was found in the available feature/release artifacts.
Therefore D1 production behavior is **not verified**. No live production,
chat, provider, or API operation was performed.

## Limits

Base RED is supported by the existing base-bound execution and probe artifacts;
this pass did not construct another checkout to rerun base tests. The wider
adjacent sets retain the pre-existing failures listed above. This is scoped D1
verification only, not VMQ epic closure or release approval.
