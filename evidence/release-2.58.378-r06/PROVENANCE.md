# Release 2.58.378 R06 — provenance and checks

## Identity

- Release branch: `release/2.58.378-r06`
- Release metadata commit (checked locally):
  `8c5356223a5235b8db193ba0aea85105dcbe0f74`
  (tree `117aeb2049d896de3174a333cd6580cd46951566`)
- Release evidence commit: evidence-only child of `8c5356223` (adds this
  predeploy package; product runtime identical). Exact pushed/deployed SHA and
  tree are recorded in `DEPLOY_FINAL.md`.
- Reviewed candidate HEAD: `566b41423ed027fc07d9b4f9f3617045c308d815`
  (tree `085ab859f03178c74af42c9053748d422200bd27`; branch `feature/r06-personality-all-replies`, pushed to
  origin before release)
- Reviewed product code commit:
  `8bd5c8da73d7a66bf1eb27870f9cc730c577e080`
- Production base 2.58.377: `60589314862a6b55cf62f9d89d8f7e37e69168e0`
  (tree `3cda1c6f621a486d214fa2e26b2648ec1e3d3404`); release ref
  `08a7af46d6b45f15c4cd11cda49784a2917b62df` (evidence-only child of product)
- Earlier rollback 2.58.376: `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`
  (release ref `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad`)

## Release delta vs reviewed candidate `566b41423`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only, 2.58.377 -> 2.58.378 prefix; Prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js
M tests/js/admin_ui_r2_full_migration_test.js
M tests/js/r04_04_random_ui_test.js
M tests/js/r05_perf_entry_test.js
M tests/test_r04_04_qrng_matrix.py
A plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md  (byte-identical owner input copy)
A evidence/release-2.58.378-r06/independent-review/**               (key review evidence copies)
```

Release evidence commit adds only `evidence/release-2.58.378-r06/README.md`,
`REVIEW_PREDEPLOY.md`, `PROVENANCE.md`, `checks/**` (and post-deploy
`DEPLOY_FINAL.md` + deploy checks). No runtime/behavior file changed after the
reviewed candidate.

## Product runtime delta vs production 2.58.377

The R06 product delta is exactly the reviewed candidate `566b41423` on top of
`08a7af46d` / production product `605893148`: 30 changed product files
(prompt composer/session, Direct/initiative speech plumbing, nostalgia/lore,
summaries, factcheck/orchestrator/renderer, checkup, search/web/youtube/video/
voice handlers, shop cancel/free tasks/managed directives, Telegram delivery
metadata, tool loop, bot wiring) plus tests and evidence. No additional product
edits in the release commit.

Protected boundaries checked vs production `605893148`:

- PERMsoc plugin files changed: 0
- Owner prompt files changed: 0 (speech/style/genre/factory texts byte-identical)
- Initiative decision/control files changed: 0
- Shop private-window/addressee files changed: 0
- Schema/migration files changed: none
- `AGENTS.md`: only the owner-approved PERMsoc exception block (+2 lines)

## Key file hashes at metadata commit `8c5356223`

```
53dd1de52261378d11657e72e0db86431cdf58eedd6fc0cbdd5906b8a60ec4f8  config/settings.py
5e105c2ff88f8d0a1a555700fa5efb94001f18759aec183d30bfb89fcdbc553f  services/prompt_composer.py
a7962f18810cf7358b19b87e567049e279553baf7524174d9cf95718c4b93a50  services/shop_personality_session.py
fd37a34488fb938644633c30026f252e7f596881569b869883969fe82eb1066d  services/direct_chat_service.py
8c8a25ac3f06d22ad0cf855772d62f19b9f89623d0501c823058bd849cf98cf3  handlers/factcheck.py
2bb5c73663a5d365c2621709fde6a1fce9b0ef0be5958d15c2219ebf87b704e3  services/factcheck_renderer.py
a82526e619341de7e4a026fdf76c77f0a1ea46c39b79dbbbbe42af55c7534cf5  services/checkup_service.py
bbd9f32da12e63b947650b0bed83170e06b010f77206ceb61cfe3147b92647c9  handlers/checkup.py
358fc057103c8156b88557c23a24a8f6e619f7318c9034b4a8824f26c88b4df2  services/summary_l2_writer.py
6cadd1e11dd38d99cbcfe74a6669746ac7a35288149d135f0c8c23b40072a105  services/telegram_send.py
58f11f4022eabd584e73fc91fea6c973ad5c3d479a7cd44582bba12a4af3d619  AGENTS.md
09c0ab4ebc4a8b15befeabec54521098e1f8abb89388b96b3efbcf1b823406f2  README.md
e4b61ebcb546819988f1e83456a43f2cdff6248c4e2cf6e551a242e9ad776ece  CHANGELOG.md
510f171e70a52a15ec8c726578aa8fcc0c8e85d02ed2eac41ad3c6a48171480a  web/index.html
a43085d6ed9e9018eae3d8eaadd6b4a95b8a16dee28701313c415fe6a7fa8a31  web/app.js
0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545  web/static/neural/vendor/canvas-ui.js
```

Web shell/app/vendor hashes are unchanged from reviewed 2.58.377 base (R06
changes no web assets); R06 product changes are server/Python-side.

## Preserved contracts

- Schema: SQLite `user_version 65`, `schema_migrations 54`, tables 170;
  constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`; no
  schema/migration file changes vs production; no DB migration/DDL.
- Prompts: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `factory_set_fingerprint f2fcbcef6056`, `seal_integrity {}`;
  `factcheck.subject` label/seal
  (`factcheck-subject-s13-p0-live-fix`, `ba33debd4c1e`),
  `temporal.analyst` (`temporal-analyst-fct113-192-u1-p0-live-fix3`,
  `46dabfbfaa50`), `temporal.validator`
  (`temporal-validator-fc04-corrective-p0-live-fix3`, `518956ab14f7`).
- No new secrets, dependencies, migrations or prompt/personality/Style/
  Law14/settings edits.
- Owner audit source `plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md`
  is byte-identical to the owner workspace input (only difference in
  `git diff --check` full evidence scan is its own markdown hard-break trailing
  spaces; product/metadata diff check is clean).

## Checks

Raw outputs in `checks/`:

- `release_checks.txt` — version/params/compileall/node/diff/protected/pins.
- `pytest_r06.txt` — 26 passed.
- `sim_check/` — 73 IDs / 231 runs / 231 PASS.
- `behavioral_check/` — `blocked_no_product_llm`, 72 samples, honest no PASS.
- `owner-audit-probe.json` — equal to reviewed committed evidence.
- `invariance_run/` — prompts unchanged, initiative decisions unchanged.
- `baseline_run/` — 7/7 baseline failures fixed, 0 candidate failures.
- `pytest_targeted.txt` — 855 passed, 3 known unrelated pre-existing failures.
- `pytest_p0_r05b.txt` — 337 passed, 2 skipped (non-browser P0/R05B).
- `pytest_r05b_browser_addendum_unavailable.txt` — 7 setup errors due missing
  Playwright chromium 1260 executable in environment; not claimed PASS.
- `pytest_release_tools.txt` — 232 passed, 1 known pre-existing failure.
- `js_contracts.txt` — 18/18 JS contract scripts rc=0.
