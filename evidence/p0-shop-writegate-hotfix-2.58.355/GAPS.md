# GAPS — honest limits

- The production incident and stack were supplied by the owner. No production
  access, deployment, restart, live Telegram/Stars test, or production state
  change was performed from this evidence-only task. The hotfix is committed
  and locally verified; it must be deployed by the authorized release process
  before production recovery is complete.
- Local reproduction uses the real `SQLitePanelDraftStore`, real `WriteGate`,
  real `handlers.shop_panel.sweep_shop_windows`, and async gate owner in a
  worker/event-loop simulation; it does not reproduce the live production
  process's exact other in-flight tasks or host timing.
- The known F8 `test_round1025_f8_registry.py` failures (9 failures / 20 passed)
  and `gen_param_registry_round1025.py --check` catalog/screen-map drift are
  pre-existing base-level artifact drift (unchanged catalog/map/route files);
  not introduced or weakened by this hotfix. Version-contract test passes.
- `tests/test_shop_writegate_offload_2_58_355.py` and the gate fail-fast test
  cover the required contended cases; a broad full-repository pytest run was
  not attempted because this is an urgent targeted hotfix and the owner asked
  for focused/affected checks. No production DB migration/DDL was added.
- Unrelated pre-existing test debt outside the write-gate/shop paths was not
  audited or modified.
