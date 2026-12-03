# Release 2.58.299 - independent re-review (r2, BLK-01 corrective)

Status: **APPROVED_FOR_RELEASE_PREPARATION**.
Read-only product review; no product/test edits, no push, no deploy, no SSH,
no real Stars. Only this evidence file was written.

## 1. Candidate identity (verified directly)

| Item | Value |
|---|---|
| Review worktree | `...\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-299-82337f3481eb-cf911718` |
| Branch | `release-2-58-299` |
| Product candidate (reviewed) | `edf1f2336c74e3eb24ae2d283af8c9953e50df8e` |
| Candidate tree | `5f486df8dfe9cc48a33487168412328e67897402` |
| Previously reviewed product candidate | `fd0e8465a9ef738fee97a909a9187e3b9797e593`, tree `62210e374f82ccde57dd205192678e2047cff017` |
| Base (production 2.58.298) | `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9`, tree `22b72a574722b18e9601bd8f7193307ccd04e651` |
| Pre-fix review HEAD (RED target) | `e9f5f12b849f0a7d6d9edef3bc3931c165451ec8` |
| Evidence HEAD | `985fa1aa156f4f2291dadee9023a9831b7f52c2a`, tree `0e9f44915fad441c18356c106d63f057b031dc24` |
| HEAD delta vs candidate | docs-only: `plans/reports/release-2.58.299-assembly.md` (1 file) |

Product delta `fd0e8465a..edf1f2336` (name-status):

```
M tests/test_mca10b_random_applications_block_d_round1041.py
M tests/test_mca19_block_f_round1043.py
A plans/reports/release-2.58.299-review.md
A plans/reports/release-2.58.299-assembly.md
```

That is **exactly the two test files** for product/test code; the other two
entries are the earlier review/assembly reports added before the freeze.
`config/settings.py` is not in the delta; `APP_VERSION` stays `2.58.299`
(same value as `fd0e8465a`). No product, no version, no fixture change.

## 2. BLK-01 corrective: RED -> GREEN

Command (identical on both trees, same interpreter):

```
python -m pytest -q tests/test_mca19_block_f_round1043.py::test_screen_map_and_registry_artifacts_regenerated \
  tests/test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines
```

| Tree | Result |
|---|---|
| `e9f5f12b` (pre-fix HEAD, detached temporary worktree) | **2 failed**: `assert 302 == 299` (mca10b delta assertion, pre-fix line 337); mca19 meta assertion fails on the old `700`/`299` pins |
| `edf1f2336` (corrected candidate) | **2 passed** (4.5 s) |
| `33c3bff53` (base) | **2 passed** (they were unchanged and green on base) |

So the correction converts the two candidate-only REDs to GREEN without
weakening anything that passed on production base.

## 3. Same-class stale-pin sweep (independent)

`grep` of the whole `tests/` tree for `700`/`299` assertions:

- No remaining registry-size / delta assertion with the old values.
- The only registry-related `700/299` left is a **historical comment** at
  `tests/test_round1025_f8_registry.py:346` (no `assert`), which the assembly
  report discloses.
- All other `700`/`299` hits are unrelated domains (Telegram message ids,
  `max_tokens` caps, 700-character budgets, embedding ceilings).

Independent derivation from the candidate tree (not from the test constants):

```
registry=703  inventory=411  delta=302  categorized=676 (expected 676)
auction keys in delta: shop.auction.enabled, shop.auction.factor_millis,
                       shop.auction.products
TSV rows (excl. header)=703, includes the 3 auction keys
meta: REGISTRY 703 / inventory 411 / delta 302
screen-map: REGISTRY 703
f8_baseline.json: REGISTRY 703, delta 302
catalog_baseline.json: 703 keys
```

The corrected numbers are the real regenerated artifacts (+3 declared auction
keys, `EXPECTED_REGISTRY_SIZE 700 -> 703`, `EXPECTED_CATEGORIZED_PARAMS 673 -> 676`),
not a test bent to a wrong product.

## 4. Full pin/registry set, base-identity proof

22-file release pin/registry set (the assembly list: mca19 block F, mca19
rework, mca10b, round1025 f8 registry, q07, aliases 1022/1024, deploy identity,
prompt versioning, soul1 core version, prompt field audit, evol018 audit, ia
inventory, frontend tab mapping, cfg03 audit, model-routing coverage, soul1
registry completeness/capability/core API, asap7 module registry, command
registry, test-environment registry).

| Tree | Result |
|---|---|
| `33c3bff53` (base) | **367 passed, 11 failed** (378 tests) |
| `edf1f2336` (candidate) | **367 passed, 11 failed** (378 tests) |

Machine comparison of the two JUnit files:

```
same node set: True (378)
status diffs: 0
base PASS -> candidate FAIL: []
base FAIL -> candidate PASS: []
```

The 11 failures are the same nodes on both trees:
`test_mca19::test_js_mirrors_mod_vision`,
`test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`,
`test_ia_inventory_round1025::test_no_orphan_tabs`,
`test_frontend_tab_mapping` (3 mirror tests), `test_cfg03_param_audit`
(2 consumer-coverage tests), `test_model_routing_registry_coverage` (2),
`test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`.

## 5. Broad set and targeted release matrix

| Set | Candidate | Base `33c3bff53` |
|---|---|---|
| Broad set (all `tests/test_shop_*.py` + `test_action_grants`, `test_managed_directives`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_direct_chat`, `test_direct_chat_handlers`) | **946 passed, 5 failed** (96.5 s) | the 5 failing node IDs re-run: **5 failed**, same IDs |
| Targeted release matrix (A+B+panel/effects+managed_directives+panel lifecycle+adaptive votes+natural purchase+task delivery+release_258298+version pins+the two corrected files; 353 tests) | **352 passed, 1 failed** (`test_mca19_block_f_round1043::test_js_mirrors_mod_vision`) | same node FAILED (in pin-set proof) |

The broad 5 are exactly: `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`,
`test_shop_union_grants` (3 node IDs), `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`.

Union of every failure produced by the three selections = **15 distinct node
IDs**, identical to the assembly report §6 table; every one reproduces on
`33c3bff53`.

## 6. Static / contract checks (candidate tree)

| Check | Result |
|---|---|
| `python -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` for `routes_contract.json` and `shop_routes_contract.json`, exit 0 |
| `git diff --check 33c3bff53..HEAD -- . ':!plans/**'` | exit 0 |
| `git diff --check 33c3bff53..HEAD` | one inherited nit only: `plans/features/shop-auction-01/evidence/review-r1.md:204 new blank line at EOF` |

Worktrees used for RED/base runs were removed (`git worktree remove`, no
`--force`); both trees are clean (`git status --porcelain` empty) and the
temporary directories no longer exist.

## 7. Evidence honesty

- Assembly §5 now explicitly scopes the first freeze's "no new failure" claim:
  it held only for the broad selection, which did not include these pin files,
  and it names the two stale pins.
- Assembly §6 lists the complete 15-failure set with `33c3bff53` confirmation;
  §9.1 refers to that list. The freeze (§10) points at `edf1f2336`.
- My real runs reproduce 946/5 (broad), 352/1 (targeted) and 367/11 (pin set)
  on the exact candidate, matching the report's numbers.

## 8. Non-blocking observations (no veto)

1. **NB-01 (doc nit).** Assembly §5's file/line table cites `:146` and `:337`;
   after the edit the assertions sit at `:148` and `:338`. Content and values
   are correct; only the line references are stale.
2. **NB-02 (precision).** "No test that passes on base fails on the candidate"
   is proven here for the tested selections (pin/registry 378, broad 951,
   targeted 353 nodes) plus a static sweep for the only class the registry pin
   change can touch; the complete multi-thousand-test suite was not re-run on
   both trees. The product code is unchanged from the already-reviewed
   `fd0e8465a`, so residual risk is confined to registry-consuming tests, all
   of which were exercised.
3. `tests/test_round1025_f8_registry.py:346` keeps a historical `700/299`
   comment; disclosed in the assembly, no assertion.

## 9. Verdict

**APPROVED_FOR_RELEASE_PREPARATION** for product candidate
`edf1f2336c74e3eb24ae2d283af8c9953e50df8e` (tree
`5f486df8dfe9cc48a33487168412328e67897402`), product code identical to the
reviewed `fd0e8465a`, tests-only delta.

No blocking findings. `REL-299-BLK-01` is resolved; no new candidate-only
failure; every remaining failure is base-identical on `33c3bff53`.

No push, no deploy, no SSH, no real Stars.
