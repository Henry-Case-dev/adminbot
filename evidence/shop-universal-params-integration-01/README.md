# SHOP-UNIVERSAL-PARAMS-INTEGRATION-01

Integration of the approved universal PARAMS slice onto the universal base 2
assembly (agency + 2.58.350 + task scope + media/events).

- Base: `c55c98c1ca641069728c4493bda25caa94de27a6` (`integration/universal-base-2-2026-12-15`)
- Merged slice: `f1e0786009f696b762131eae393329d16ffc7642` (`evidence/shop-universal-params-visual-final2`; product `6a361b5a7af315ca217dd63d2ce9698789f29a47`)
- Product candidate merge commit: `0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f`
  - parents: `c55c98c1c` + `f1e078600`
  - product tree: `e397e44fbb4dfedfba3a146754eb227a0a7c9261`
- Branch: `integration/universal-assembly-2026-12-15`
- Version `2.58.350`, schema `user_version=64`, shop schema `55`,
  `FACTORY_SET_SHA256_12=487057e586e7` unchanged; no version bump, deploy,
  master push, workflow or `AGENTS.md` edits.

## Resolved conflicts and behavior preservation

See `CONFLICTS.md`. Four files conflicted:
`README.md`, `docs/prompt-versioning-contract.md`,
`services/managed_directives.py`, `tests/test_evol018_prompt_audit.py`.
Resolutions preserve all approved base behavior (2.58.350/349 fixes, agency,
scope authorization, media/events durable refs/triggers/cancel/deferred media
delivery scope recheck) and all approved PARAMS behavior (natural-language
temporary parameter/module changes, condition completion, truthful overlap
confirmations, price/owner-free truthfulness, prompt seals). Combined prompt
audit pin: **398 files / 95 candidates / 93 closed code_source / 2 allowlist /
0 outside** (docs + test updated consistently; 12 prompt-audit tests pass).
Added cross-slice seam test `tests/test_shop_universal_params_integration_01.py`
(2 passed): condition-bound temporary parameter + media-event trigger coexist,
and condition media fields validate in the combined trigger validator.

## Checks (tracked in `checks/`)

- PARAMS new: **46 passed** (`params-new-46.txt`)
- Scope new: **16 passed** (`scope-new-16.txt`)
- Media review-fix: **25 passed** (`media-review-fix-25.txt`)
- Media original: **23 passed** (`media-original-23.txt`)
- Agency new/followup: **75 passed** (`agency-new-followup-75.txt`)
- Integration-02 combined: **6 passed** (`integration-02-6.txt`)
- Params integration seam: **2 passed** (`params-integration-seam-2.txt`)
- Directive full sequence: **18 passed** (`directive-full-sequence-18.txt`)
- 2.58.350 new+seals combo: **36 passed, 1 base-identical failed**
  (`350-new-and-seals.txt`; failure `test_visual_window_expiry_keeps_draft_and_plain_answer_continues`
  is wall-clock time-of-day dependent and fails identically on base; see
  `checks/base-identical-proof.txt`)
- 350 related + prompt safety (9 files): **207 passed, 1 base-identical failed**
  (`350-related-prompt-safety.txt`; soul1 pointer failure identical on base)
- Targeted 32-file suite: **762 passed, 5 base-identical failed**
  (`targeted-32-files.txt`); base common files: **716 passed, 5 failed**
  (`base-targeted-common.txt`), difference = 46 new PARAMS tests.
- Media/events broad related: **1086 passed** (`media-events-broad-1086.txt`)
- Agency broad related: **1086 passed** (`agency-broad-1086.txt`)
- Direct/mod/policy/web broad (53 files): **1445 passed, 7 base-identical failed**
  (`direct-mod-policy-web.txt`); base same **1445 passed, 7 failed**
  (`base-direct-mod-policy-web.txt`).
- JS all shop tests + duplicate guard: all OK (`js-tests.txt`);
  `node --check web/app.js` OK (`js-syntax.txt`).
- Compileall exit 0 (`compileall.txt`), import smoke 17 modules OK
  (`import-smoke.txt`), prompt audit 398/95/93/2/0 (`prompt-audit.txt`).
- Base-identical proof summary with all 14 failed node IDs:
  `checks/base-identical-proof.txt`.

## Base-identical failure summary

No candidate-only failures. Every failing test in compared suites fails
identically on base `c55c98c1c`: 5 in targeted (stale mod_acl/webapp_f7),
7 in direct/mod/policy/web (direct_l1 schema, stale moderation interaction),
1 soul1 registry pointer, and 1 wall-clock-dependent
`test_shop_natural_personality_group_2026_12_15.py` visual-window expiry test.
See `checks/base-identical-proof.txt`.

## Gaps (honest)

- No live Telegram/Stars/official client or real-model semantic rerun was
  performed in this integration task; approved slice-level real-model and
  rendered visual evidence remains bound to its own product commits
  (`6a361b5a7` PARAMS and approved base/scope/media slice evidence). Final
  universal live/visual acceptance remains with `SHOP-UNIVERSAL-ACCEPT-01`.
- No production deployment, version bump, schema migration or workflow edit
  was performed; integration review/acceptance is a separate step.
- `test_shop_natural_personality_group_2026_12_15.py::test_visual_window_expiry_keeps_draft_and_plain_answer_continues`
  is a pre-existing time-of-day-sensitive test (fixed NOW=09:00 UTC); it fails
  identically on base at 14:1x UTC and is not a merge regression.
- Disposable base archive and working scratch under `/tmp/opencode/...` are
  cleaned before handoff; only tracked evidence is retained here.
