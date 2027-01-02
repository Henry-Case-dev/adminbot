# Independent Reviewer — MOD-ACL-UX-01 resume milestone (2027-01-02)

**Verdict: APPROVED (current resume candidate / milestone)**

- Candidate HEAD: `c85494c03e9f9c668d080d887150466d32bca51e`
  (branch `mod-acl-ux-01-resume-2026-12-25`; origin matches; tracked clean)
- Product/tests candidate: `85ced0a318d4eeef8d93bab74060903e65863749`
  (merge production 2.58.392 base `2fac582f4` + activity provider `db77f2f50`)
- Producer base: `2fac582f4a396117e5c48cc0f217fe62ec74eadc` (production 2.58.392)
- Independent Reviewer session: `ses_d2a44d621ffeknAgrXJzDOgC1D` (read-only, no product edits)
- Review snapshot: `evidence/review-source-inputs-mod-acl-ux-01-resume-2027-01-02/`

## Confirmed

1. Prior overclaim closed: 24 formerly PENDING→VERIFIED rows returned to
   `REVIEW` (`counts_2027_01_02`: VERIFIED 211→187, REVIEW 36→60); 15 of 16
   `live_required=true` rows reclassified honestly into mandatory
   simulation/rendered evidence + separate optional live (`live_required=false`,
   `live_disposition_2027_01_02`, `optional_live_observation_2027_01_02`);
   no evidence-type substitution to `live`. `MAC-S4-157` remains
   `live_required=true`/`REVIEW` with production-live gap; `MAC-DEF-02` remains
   `REVIEW` (step 4 release byte-identical/rollout not executed); `MAC-S4-RPT-01`
   honest about missing production Embeddings trace.
2. Production `observed` axis source implemented: `services/mca_events.py::capability_last_activity`
   reads durable `mca_events` only for the chat and mapped capability components;
   no source/row/unsupported/`chat_id=None`/`db=None` → `None`; UTC ISO output;
   `services/module_registry.py` activity components/mapping incl. `lore_auto→lore.compile`;
   `bot.py` startup registration is fail-open; `services/chat_params.py` derives
   `observed=True` only from a real `last_activity_at`; production-path test covers
   emitter→flush→SQLite→provider→resolver, cross-chat isolation, no-chat_id,
   unsupported capability, `nostalgia`.
3. Integration with production 2.58.392 is sound; diff vs `2fac582f4` has no
   unauthorized changes (owner prompts/personality/Style/Expression/tariffs/PERMsoc/
   settings/DB/keys untouched, no SQL schema changes); P0 changes preserved;
   prior ACL/UI fixes intact. Checks/evidence include M1 552 passed, M2 122 passed,
   M6/M5/M4 89 passed/5 skipped, Node/JS OK, status UI 93 checks, catalog targets
   pass; baseline failures and 55 old catalog expectations honestly separated.
4. Visual quality confirmed for scope `Web admin status and module catalog UI:
   trace deep-link, revoked/403 view, observed axis, global_admin ACL state` using
   candidate-bound rendered reports/screenshots across viewports.

## Limitations / remaining epic work (not blocking this milestone; epic not DONE)

- `MAC-S4-157` remains `REVIEW` (required production/live proof not executed);
  `MAC-DEF-02` remains `REVIEW` until step 4 release/byte-identical/rollout;
  24 rows from this pass stay `REVIEW` in the map pending independent approval
  binding; other rows remain `READY_FOR_LIVE`/`PENDING`, 5 skipped Playwright
  tests and 55 old catalog baseline failures remain honest.
- Production deployment/live observation not performed; read-only Reviewer did
  not execute shell/browser itself; proof based on code/diff/logs/rendered artifacts.
