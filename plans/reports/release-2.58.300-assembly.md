# Release 2.58.300 — assembly (FROZEN candidate for independent review)

Status: **FROZEN for independent review.** No push, no deploy, no production/SSH,
no real Stars.

- Worktree:
  `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-300-5fe830bf9491-366259e4`
- Branch: `release-2-58-300`
- Base: `4f1917d19ab6642a36e0efd78a183b4a9603ec99` — production 2.58.299,
  tree `167f9b3f008a3ca168de98f4bfdd530b65f7a6a7`, `APP_VERSION = "2.58.299"`,
  schema v59
- Candidate (product): `226be14e1deb41896191ade2f968bec8d8b46a0c`
- Candidate tree: `7f584350ec63c882ff05fc1bcf20dd6e74915e64`
- Evidence commit: the commit that adds this report (docs-only; the product
  tree is byte-identical to `226be14e1`)
- `APP_VERSION = "2.58.300"`; changed file set vs base: **18 product/test/config
  files, +2632 / −53** (19 files including this report; `git diff --shortstat`
  at the branch tip: +2878 / −53).

## 1. Inputs

| Order | Candidate | Commit | Tree | Content |
|---|---|---|---|---|
| 1 | SHOP-DYNAMIC-PANEL-01 r3 (Wave 3) | `a1127264929dc2b75598bc0d439d71b47417abfe` (product `c9c3d4d5`) | product `e8a95731d171a5990e652368f21d213d101df8db` | live `/shop` + `sp:home`, `sp:hist` history, product-card live state, claim release on canonical close, real `shop_replacements`-driven history, refund-label priority |
| 1e | Dynamic-panel independent review r3 | part of `a1127264` | — | `plans/features/shop-dynamic-panel-01/evidence/{implementation,review-r1,review-r2,review-r3}.md`, verdict APPROVED_FOR_RELEASE_PREPARATION |
| 2 | PANEL-FREE-COPY-01 + PANEL-NAME-01 | `c4c64b6db7a367cd5c1f227814c46e496b8a761c` (`shop-panel-live-fixes`) | `c5b2faffc0492f82d318d76c007b5e49926bb951` | free preview copy, character-name shop header |
| 3 | Version bump 2.58.299 → 2.58.300 | this branch | — | 5 files / 9 occurrences, same pattern as `fd0e8465a` |

The panel branch is based on `fd0e8465a` (2.58.299 version-bump commit); the
live-fixes commit is based on `0c71bf46` (2.58.297).

## 2. Merge order and conflicts

| Step | Commit | Description |
|---|---|---|
| 1 | `42d4eb631` | merge SHOP-DYNAMIC-PANEL-01 r3 (`a1127264`) into 2.58.299 |
| 2 | `0228f4c39` | apply `c4c64bdb` behaviours (free copy + character header) on the merged tree |
| 3 | `1667ccd87` | bump `APP_VERSION` and version pins (5 files / 9 occurrences) |
| 4 | `226be14e1` | add the exactly-once claim-release regression test (tests only) |

### Step 1 — dynamic panel: auto-merged, semantically verified

The merge produced **zero textual conflicts**. This is not an accident and not
an unverified auto-merge: the panel branch's base `fd0e8465a` already contains
the full v59 `shop_service_claims`/`shop_replacements` schema and the partial
unique exclusive-holder index, and the only commits between `fd0e8465a` and the
release base are the 2.58.299 BLK-01 test-pin fix and release docs.

Cross-checked by hand against the real v59 store, not by trusting the merge:

| File | What was checked on the merged tree |
|---|---|
| `services/shop_orders.py` | `cancel_active_session` releases claims through the real `SQLiteShopStore.claims_for_order` + `transition_claim(CAS, expected_revision, expected_state='held'/'pending' → 'released')`; the release runs **after** the order CAS commit, so it can never cause or duplicate a refund; the already-stopped branch re-tries the release (heals a partially failed earlier release) and is a no-op once rows are `released`; every failure is logged and falls back to claim-until-expiry |
| `services/shop_claims.py` | only `build_conflict_view`: a `PENDING` protected claim now reports `vote_in_progress`, not `protected_claim`; no DDL/index change (DDL block byte-identical) |
| `services/shop_store.py` | read-only additions `list_by_chat`; existing `claims_for_order` / `transition_claim` / `replacements_for_replaced` reused unchanged |
| `handlers/shop_panel.py` | `_replaced_orders` reads `store.replacements_for_replaced(order_id)` and classifies only the real `shop_replacements` states `swapped`/`applied` as displacement (`restored`/`failed` excluded); passed to `live_state`/`history_entries` so a replaced order is terminal immediately and never becomes «Выполнено» |
| `services/shop_panel.py` | `_completion_status` still checks `status_text` for `REFUND_ATTENTION`/`REFUND_PENDING` before the delivered-effect shortcut (R2-F1 preserved); `REFUNDED` → «Звёзды возвращены»; replaced orders take `REPLACED_STATUS` earlier than every other branch |
| `bot.py`, `services/shop_execution.py`, `services/managed_directives.py` | untouched by this step |

### Step 2 — `c4c64bdb`: 6 textual conflicts, resolved semantically

The commit is based on 2.58.297, so git conflicted in every file it touched.
`c4c64bdb` mixed three things: (a) the stop-active-session feature, (b) the free
preview copy, (c) the character header. 2.58.299 already ships a newer,
reviewed version of (a) (PANEL-ACTIVE-CANCEL-01 r5: directive lookup by
`order_id`, overlay clear honesty, grant-revocation retry, `session_live`,
claim release on close). Resolution:

| Conflicted file | Decision | Why |
|---|---|---|
| `services/shop_orders.py` | take release side (no diff) | 2.58.299's `cancel_active_session` is a strict superset of `c4c64bdb`'s (adds claim release, retry-heal, refund guard); the only conflict was a docstring |
| `services/shop_personality_effect.py` | take release side (no diff) | 2.58.299 `cancel` is stricter (overlay clear by `order_id`, `cleared=False` on failed write, per-order `list_by_order`) and adds `session_live`; `c4c64bdb`'s version would regress those |
| `services/shop_task_effect.py` | take release side (no diff) | 2.58.299 adds bounded retry + grant revocation and honest failure; `c4c64bdb` returns `False` on failure with a single attempt |
| `services/shop_panel.py` | manual merge: release side + `_possessive_name` / `shop_title` / `home_view(bot_name=)` / free-preview copy / `__all__` entry | keeps live-state rendering and `EFFECT_SESSION_PRODUCTS` from the panel slice; adds only the two approved behaviours |
| `handlers/shop_panel.py` | manual merge: release side + `_character_name()` + `bot_name=` on both `home_view` calls | keeps the 2.58.299 stop-session/cancel paths unchanged; no second cancellation path added |
| `tests/test_shop_panel.py` | manual merge: `FakeBot.me()/character_name`, header assertion, 3 new tests | no existing test deleted or weakened |

No file from `c4c64bdb`'s effect/order/cancel work changed a single byte on the
release side — the staged diff for those three files is empty.

## 3. What each included slice guarantees

**SHOP-DYNAMIC-PANEL-01 r3** — `/shop` and `sp:home` render durable live state
(active / in-process / recent) instead of a static catalog; `sp:hist` is a
paged, public-safe terminal history; product cards show live state and the
server-computed replacement price; a displaced order is history immediately and
never «Выполнено»; refund states keep `status_text` priority; a buyer stop
returns the service to free through the single effect seam and releases the v59
claim exactly once. R1-N2 (a global avatar bought in another chat is absent from
this chat's main list/history) remains honest backlog, not claimed fixed.

**PANEL-FREE-COPY-01** — a free preview (0 / missing price) says «Бесплатно:
звёзды не списываются…» and never «Оплата звёздами Telegram», no «⭐»; the paid
preview keeps «Оплата звёздами Telegram» and the real price.

**PANEL-NAME-01** — the shop header is `🛒 <b>Магазин <имя></b>` from the bot's
own Telegram profile name (`Bot.me().first_name`; safe -ок/-ёк → -ка
possessive, otherwise the honest nominative after a dash); no hardcoded
technical «Adminbot». Missing/unavailable name → neutral «Магазин».

## 4. Version bump 2.58.299 → 2.58.300

Same repository pattern as `fd0e8465a`: **5 files / 9 occurrences**.

| File | Occurrences |
|---|---|
| `config/settings.py` (`APP_VERSION`) | 1 |
| `plans/docs/param-registry-round1025.meta.md` | 1 |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Historical prose mentions of 2.58.299 in reports/evidence and the two registry
pin comments in `test_mca10b*`/`test_mca19*` were left unchanged, as in prior
bumps (they are provenance comments, not version assertions). No test was
weakened or deleted. `tests/version_contract.py` (runtime literal == release
metadata) passes.

## 5. Tests and counts (real runs in the candidate worktree)

| Set | Candidate | Base `4f1917d19` |
|---|---|---|
| `tests/test_shop_dynamic_panel.py` | **14 passed** (13 reviewed + 1 new) | n/a (new file) |
| `tests/test_shop_panel.py` | **45 passed** | 42 passed |
| Full shop set, 27 `tests/test_shop_*.py` | **623 passed, 4 failed** | 606 passed, 4 failed |
| Release pin/registry set, 22 files | **367 passed, 11 failed** | 367 passed, 11 failed |
| Broad set: shop + action_grants, managed_directives, prompt_field_audit, evol018 prompt audit, expression_isolation_followup, p0_prompts_core, direct_chat, direct_chat_handlers | **963 passed, 5 failed** | 946 passed, 5 failed |
| `tests/test_epic33_router_isolation.py` | 4 passed, 2 failed | 4 passed, 2 failed |

Every failure is **base-identical** (same node ID, same suite, same count on a
temporary detached `4f1917d19` worktree, removed after the runs). No test that
passes on base fails on the candidate.

### Complete remaining-failure list and base identity

| # | Node ID | Candidate | Base |
|---|---|---|---|
| 1 | `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants` | FAILED (`grant_unavailable`) | FAILED |
| 2 | `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute` | FAILED | FAILED |
| 3 | `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds` | FAILED | FAILED |
| 4 | `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds` | FAILED | FAILED |
| 5 | `test_mca19_block_f_round1043.py::test_js_mirrors_mod_vision` | FAILED | FAILED |
| 6 | `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` | FAILED | FAILED |
| 7 | `test_ia_inventory_round1025.py::TestIaMapCoverage::test_no_orphan_tabs` | FAILED | FAILED |
| 8 | `test_frontend_tab_mapping.py::TestJsMirror::test_matrix_nav_grouping_markers` | FAILED | FAILED |
| 9 | `test_frontend_tab_mapping.py::TestJsMirror::test_access_windows` | FAILED | FAILED |
| 10 | `test_frontend_tab_mapping.py::TestJsMirror::test_no_old_section_labels_in_web` | FAILED | FAILED |
| 11 | `test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented` | FAILED | FAILED |
| 12 | `test_cfg03_param_audit.py::TestConsumerCoverage::test_dynamic_consumer_paths_intact` | FAILED | FAILED |
| 13 | `test_model_routing_registry_coverage.py::test_every_text_call_site_is_mapped_or_explicitly_transport` | FAILED | FAILED |
| 14 | `test_model_routing_registry_coverage.py::test_call_site_registry_points_at_real_functions_and_task_literals` | FAILED | FAILED |
| 15 | `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` | FAILED | FAILED |
| 16 | `test_epic33_router_isolation.py::TestRouterIsolation::test_factcheck_reply_targets_target_message` | FAILED | FAILED |
| 17 | `test_epic33_router_isolation.py::TestRouterIsolation::test_album_reply_uses_buffered_caption_full_pipeline` | FAILED | FAILED |

## 6. New / proven real-store checks

All on real `SQLiteShopStore` tables (including the v59 claims/replacements
tables), real handlers, real `OrderService`:

- **Replaced order never «Выполнено»** —
  `test_shop_dynamic_panel.py::test_replaced_service_in_history_immediately_and_after_term`
  inserts a real `swapped`/`applied` replacement row and drives ``/shop`` and
  `sp:hist`: «Заменена новой услугой» is present, «Выполнено» is absent,
  including after the old quote term passes. PASS.
- **Refund label on both surfaces** —
  `test_shop_dynamic_panel.py::test_refund_pending_delivered_effect_keeps_refund_label`
  runs a real paid personality purchase through payment/execution/delivery,
  `record_refund_pending` (order stays DELIVERED, `financial_state =
  REFUND_PENDING`), then ``/shop`` recent and `sp:hist`: «Возвращаю звёзды», no
  «Выполнено»; after `mark_refunded`: «Звёзды возвращены», still no «Выполнено».
  PASS.
- **Claim release exactly once** — new
  `test_shop_dynamic_panel.py::test_canonical_close_releases_claim_exactly_once`
  (assembly-owned): one live v59 claim → `cancel_active_session` → state
  `released`, revision `+1`, release reason recorded; a repeat close leaves
  one row, the same revision (no double release), order still `delivered`,
  `refund is None`, no REFUND_* financial state, `live_claims()` empty. PASS.
  **RED/GREEN:** with only `services/shop_orders.py` reverted to base, the same
  test fails with
  `AssertionError: assert <ClaimState.HELD: 'held'> is <ClaimState.RELEASED: 'released'>`;
  restored → passes. The test catches the absence of the release, it is not
  tautological.
- **Free/paid preview + header** —
  `test_shop_panel.py::test_free_personality_preview_has_no_stars_copy`,
  `::test_paid_personality_preview_keeps_stars_copy`,
  `::test_shop_header_uses_character_name_source`,
  `::test_home_panel_output_replaces_legacy_technical_list` — PASS (also
  exercised through the real `/shop` handler, which resolves the name via
  `bot.me()`).

## 7. Static and contract checks

| Check | Result |
|---|---|
| `py -3 -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `py -3 -m tests.routes_contract --check` | `CHECK OK` for `routes_contract.json` and `shop_routes_contract.json`, exit 0 |
| `git diff --check 4f1917d19 HEAD` | exit 0 (no whitespace errors) |
| Duplicate top-level definitions in merged `handlers/shop_panel.py`, `services/shop_panel.py`, `services/shop_orders.py`, `services/shop_claims.py`, `services/shop_store.py` | none |

## 8. Preservation

- **Migrations: zero new.** `services/database.py` is byte-identical to base;
  `_SCHEMA_VERSION_SHOP_PANEL_DRAFTS = 58`,
  `_SCHEMA_VERSION_SHOP_CLAIMS = 59` unchanged; no new `shop_*` DDL.
- **Parameter registry: 703 / 302 unchanged.** `services/param_catalog.py` is
  byte-identical to base; the `Счётчики каталога` line in the meta file is
  unchanged; `test_round1025_f8_registry` passes.
- **Media / prompts / keys untouched.** The 18-file delta contains no
  `media/**`, no prompt content/constant, no `config/api_keys*`; prompt
  file-count and prompt-versioning pins pass.
- `config/settings.py`: exactly one line differs (`APP_VERSION`).
- No test flag, quota, truncation or instruction cap added.

## 9. Deliberately left out

- Fibre beyond `c4c64bdb` on `shop-panel-live-fixes` was **not** taken: the
  later commits (`a03733b51` live-effect stop for zero-duration tasks,
  `b2c7ae93e` stale-EXECUTING fencing, `68e544bf4` worker cancel,
  `e3b53e804` docs) belong to a separate unit that is already superseded by the
  reviewed 2.58.299 PANEL-ACTIVE-CANCEL-01 r5 behaviour. Only the two approved
  behaviours from `c4c64bdb` were applied; its stop-session code was rejected
  as a regression against 2.58.299.
- `c4c64bdb`'s later docs are not part of this release (no
  `plans/features/shop-panel-live-fixes` delta).
- Panel R1-N2 (cross-chat global avatar in this chat's live list) stays backlog.
- Web/Mini App live shop surfaces (owner §22) stay outside this Wave-3 slice.

## 10. Honest limitations

- No live Telegram/Playwright rendering: the panel is a native Telegram
  text/keyboard surface, and deploying is forbidden here. Contracts are
  exercised through the real handler and real stores.
- The header value in production depends on the deployed bot profile name
  (`Bot.me().first_name`); it cannot be observed from this environment without
  SSH/deploy (forbidden). The code path and the neutral fallback are tested; the
  actual profile name is not verified here.
- The 17 failures above are pre-existing base failures, not caused by this
  candidate; they are listed with base-identity proof rather than waived.

## 11. Freeze

Product candidate `226be14e1deb41896191ade2f968bec8d8b46a0c`, tree
`7f584350ec63c882ff05fc1bcf20dd6e74915e64`, branch `release-2-58-300`. The
branch tip is this report's docs-only evidence commit. Frozen for independent
review. No push, no deploy, no SSH, no real Stars.
