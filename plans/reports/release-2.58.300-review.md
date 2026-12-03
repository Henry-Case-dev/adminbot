# Release 2.58.300 — independent review

Status: **APPROVED_FOR_RELEASE_PREPARATION**. No blocking finding.
Read-only product review; only this evidence file was added. No push, no deploy,
no SSH, no real Stars, no product/test edit.

## 1. Exact candidate (verified in this worktree)

| Item | Value |
|---|---|
| Worktree | `...\c742e4de9e92c489\RELEASE-2-58-300-5fe830bf9491-366259e4` |
| Branch | `release-2-58-300` |
| Tip | `bdba1b0158e29b2e59d054cf726fbf7c2d797b7a` (tree `b293baee`) |
| Product commit | `226be14e1deb41896191ade2f968bec8d8b46a0c` |
| Product tree | `7f584350ec63c882ff05fc1bcf20dd6e74915e64` (matches the stated tree) |
| Base | `4f1917d19ab6642a36e0efd78a183b4a9603ec99`, tree `167f9b3f` |
| Ancestry | base -> product -> tip are all ancestors in that order; tip is not an ancestor of the product commit |
| Delta above product | exactly 1 docs file (`plans/reports/release-2.58.300-assembly.md`, +247) |
| Product delta | 18 files, +2632 / -53 vs base (no deletions) |

Production 2.58.299 is documented as delivered at `4f1917d19` with schema v59
(`plans/reports/release-2.58.299-delivery.md`, commit `8a95291e0`), so the base is
the real deployed tree.

## 2. Merge integrity

### Step 1 — SHOP-DYNAMIC-PANEL-01 r3 (`a1127264`)

Merge `42d4eb631` vs the reviewed panel tip `a11272649` differs only in the two
2.58.299 pin test files (`test_mca10b_..._block_d_round1041`, `test_mca19_block_f`);
all 9 panel product/test files are byte-identical to the reviewed candidate. The
merge did not drop or rewrite the r3 slice. Review r3 verdict in the merged tree
is `APPROVED_FOR_RELEASE_PREPARATION` (refund-label R2-F1, real replacement rows).

### Step 2 — PANEL-FREE-COPY-01 + PANEL-NAME-01 (`c4c64b6db`, 6 conflicted files)

| File | Chosen side | Verified |
|---|---|---|
| `services/shop_orders.py` | 2.58.299 + panel claim release | base part is the strict superset; `c4c` adds nothing that is missing. Candidate = base + `_release_claims_for_order` and the retry-heal branch only (+43/-1) |
| `services/shop_personality_effect.py` | release side | **byte-identical to base** (`git diff --quiet` = 0); keeps overlay clear by `order_id`, `cleared=False` honesty, `session_live` |
| `services/shop_task_effect.py` | release side | **byte-identical to base**; keeps bounded retry + grant revocation |
| `services/shop_panel.py` | release + title/free copy | panel tip + 36/-3: only `_possessive_name`, `shop_title`, `bot_name=` kwarg, free-preview sentence, `__all__` entry. Only removed lines are the hardcoded `Магазин Adminbot` title and the old `Оплата не требуется.` sentence |
| `handlers/shop_panel.py` | release + name | panel tip + 35/-2: only `_character_name()` and `bot_name=` on the two `home_view` calls. Live-state assembly, the stop-session flow and the cancel seam are untouched |
| `tests/test_shop_panel.py` | release + tests | `FakeBot.me()/character_name`, header/grid/output assertions updated to the new design, 3 new tests. No test removed anywhere in the delta |

No duplicate seam: one `_effect_cancel`, one `_handle_stop_active_session`, one
`cancel_active_session` call site in the handler (`handlers/shop_panel.py:1677`),
no duplicate top-level or class definitions in all five touched product files
(AST check). `c4c`'s simpler stop-session implementation was **not** copied in;
it stays superseded by the reviewed 2.58.299 behaviour, as the builder stated.

## 3. Money / claims (real stores)

`cancel_active_session` commits the order CAS (`delivered` + `failure_reason`
only) and only then calls `_release_claims_for_order`, which:
reads `store.claims_for_order(order_id)` (this holder only) and issues
`transition_claim(resource_key, holder_order_id, expected_revision, expected_state
in {held,pending} -> released)`. CAS is exact on resource + holder + revision +
state; anything else is logged and falls back to claim-until-expiry. There is no
payment, refund or financial-state write in the function.

- `tests/test_shop_dynamic_panel.py::test_canonical_close_releases_claim_exactly_once`
  (14th test, assembly-owned): one live row -> `released`, revision +1, reason
  recorded; repeat close leaves one row and the same revision; order stays
  `delivered`, `refund is None`, no REFUND_* state, `live_claims()` empty. PASS.
- Handler-level `::test_buyer_stop_releases_claim_and_card_returns_to_free` drives
  the real `sp:oc:` callback: claim released, card returns to free. PASS.
- **RED/GREEN** (temporary detached probe worktree, removed): reverting only
  `services/shop_orders.py` to base gives 2 failed / 12 passed with
  `AssertionError: assert <ClaimState.HELD: 'held'> is <ClaimState.RELEASED: 'released'>`;
  restoring gives 14 passed. The test is not tautological.

Independent probes on the candidate (temporary scripts in the temp dir, removed):

| Probe | Result |
|---|---|
| close held claim | `held r1` -> `released r2`, reason `buyer_cancelled_active_session` |
| repeat close | revision stays 2; order `delivered`, `refund None`, `financial zero_price` |
| new holder on same resource | separate order's claim `held r1` before/after the repeated close — untouched; `live_claims` returns only the new holder |
| refund pending | close refused with `RefundRequiredError`; claim stays `held r1`; refund object intact, `financial refund_pending` |

Replaced history reads real rows: the test inserts real `shop_replacements`
(`insert_replacement`, `applied`) plus real claim rows; `swapped`/`applied` are
classified as displacement, `restored`/`failed` are not, and the old order stays
`Заменена новой услугой` (never `Выполнено`) on `/shop` and `sp:hist`, including
after the quote term. Refund labels keep priority on both surfaces: DELIVERED +
`REFUND_PENDING` -> `Возвращаю звёзды`, then `mark_refunded` -> `Звёзды возвращены`,
`Выполнено` absent in both. `_completion_status` checks refund state before the
delivered-effect shortcut, and the single `status_text` implementation is reused.

Auction/conflict invariants: `services/shop_claims.py` changes only the
`protected_reason` of a protected `PENDING` claim (`vote_in_progress` instead of
`protected_claim`); state stays `BLOCKED`, `biddable=False`, ranking unchanged.
`shop_auction`/`shop_claims_conflict` tests pass; the 4 remaining shop failures are
base-identical (grant union tests, `grant_unavailable`).

## 4. Copy and header

`preview_view` (independent render check):

| Case | Copy | Verdict |
|---|---|---|
| free task | `Стоимость: Бесплатно` + task explanation | no `Оплата звёздами`, no `⭐` |
| free personality | `Бесплатно: звёзды не списываются…` | no `Оплата звёздами`, no `⭐` |
| paid task / personality | `Стоимость: 10 ⭐` + `Оплата звёздами Telegram…` | paid keeps Stars |

Header, through the real `/shop` handler with a test bot:

| Bot profile | Rendered first line |
|---|---|
| `first_name = Базовичок` | `🛒 <b>Магазин Базовичка</b>` |
| empty name | `🛒 <b>Магазин</b>` |
| `getMe` raises | `🛒 <b>Магазин</b>`, panel still renders |
| cached user with empty names | `🛒 <b>Магазин</b>` |

`Adminbot` never appears, the name is HTML-escaped, and `Bot.me()` is a real
async aiogram 3.29.1 method that the code awaits correctly; a missing/failed name
is caught and degrades to the neutral title.

**Unverified (honest gap):** the live Telegram rendering and the current production
`first_name` were not observed from this environment (no SSH/deploy allowed).
Corroborating only: an archived production log shows aiogram logging
`Run polling for bot @PERMsoc_bot id=8802473181 - 'Базовичок'` (`user.full_name`),
i.e. the profile name was the character on 2026-10-06. DevOps must confirm the
effective header after deploy; if the profile name changed, the header degrades to
`Магазин — <name>`, which is a content issue, not a crash.

## 5. Version, registry, migrations, preserved assets

- Version bump is exactly 5 files / 9 occurrences (`config/settings.py`,
  `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py` x3,
  `tools/ui_mod_acl_m4b2_status_e2e.py` x3, `tools/ui_mod_acl_m4b3_status_e2e.py`),
  the same pattern as the 2.58.299 bump. 34 residual `2.58.299` strings are prose;
  none is in an assertion or equality check. `tests/version_contract.py` passes.
- Registry stays 703 / 123 / 121 / 23 (703-411=302); `services/param_catalog.py` is
  byte-identical to base and `test_round1025_f8_registry` passes.
- No new migration: `services/database.py` is byte-identical, `_SCHEMA_VERSION_SHOP_CLAIMS
  = 59` unchanged; no new DDL in the delta.
- No `media/**`, prompt content, key file or API change in the 18-file delta; no
  new flag, quota, truncation or instruction cap.
- Static: `compileall` exit 0, `node --check web/app.js` exit 0, `tests.routes_contract
  --check` CHECK OK for both route fixtures, `git diff --check` exit 0.

## 6. Tests and base identity

| Set | Candidate | Base `4f1917d19` |
|---|---|---|
| `tests/test_shop_dynamic_panel.py` | **14 passed** | n/a (new file) |
| `tests/test_shop_panel.py` | **45 passed** | 42 passed |
| Shop set, 26 `tests/test_shop_*.py` | **623 passed, 4 failed** | 606 passed, 4 failed |
| Broad 44-file superset (shop + action_grants, managed_directives, prompt_field_audit, evol018, expression_isolation, p0_prompts_core, direct_chat, direct_chat_handlers, epic33, registry/pin files) | **1095 passed, 17 failed** | 1078 passed, 17 failed |
| `tests/test_epic33_router_isolation.py` | 4 passed, 2 failed | 4 passed, 2 failed |

Failure **set is byte-for-byte identical** on base and candidate (17 node IDs,
compared programmatically): 4 grant-union shop tests, `prompt_field_audit`,
2 epic33, `ia_inventory`, 2 model-routing registry, soul1 registry, 2 cfg03,
3 frontend tab mapping, mca19 block F. No base-passing test fails on the candidate.
The +17 passes are exactly the 14 new dynamic-panel tests and the 3 new panel tests.

The builder's exact groupings `367 passed / 11 failed` and `963 / 5` were not
reconstructed as stated (their file lists are not specified); a registry/pin probe
(18 files) gives 352/11 with the same 11 node IDs, and the 44-file superset above
is broader and base-verified. This does not weaken the conclusion.

## 7. Production readiness

Schema v59 is already live and there is no new migration, so the deploy is
code-only (`git pull --ff-only` / checkout the approved ref + one `systemctl
restart admin_bot`). DevOps must prove: deployed commit/tree identity equals the
approved candidate, `APP_VERSION = 2.58.300`, `/healthz` 200, `user_version` stays
59 with no migration run, the `shop_service_claims`/`shop_replacements` tables and
existing rows are intact, `/shop` opens with the character header in a real chat,
`sp:hist` renders, no new ERROR/traceback in the journal, and the standard disk
audit/cleanup.

What requires rollback: `/shop` raising or becoming unusable after restart, the
running version not matching 2.58.300, any unexpected/failed schema migration,
evidence of a claim being released for another holder or released twice, or any
health/disk regression. Rollback target `4f1917d19` is safe because the schema is
unchanged in both directions.

## 8. Findings

**Blocking: none.**

Non-blocking, recorded once:
1. The free **task** preview copy has no automated test (only free/paid personality
   and the paid task are tested); the rendered text was verified manually above and
   is correct.
2. The `getMe`-failure/empty-profile handler fallback is not covered by an automated
   test; verified manually above (panel renders `Магазин`, no crash).
3. Pre-existing (2.58.299 code, not this delta): a stop tap while
   `REFUND_PENDING` cancels the live effect and then reports «заказ не удалось
   обновить, /paysupport» through the generic exception branch. Labels stay honest.
4. R1-N2 (global avatar bought in another chat absent from this chat's list/history)
   remains the previously recorded backlog and is not claimed fixed.
5. The builder's `367/11` and `963/5` grouping counts are not independently
   reproducible as written; the underlying failure set is verified base-identical.

## 9. Verdict

**APPROVED_FOR_RELEASE_PREPARATION** — the reviewed panel r3 and the two approved
live-fix behaviours are present with the same semantics, no code was lost or
duplicated, the canonical close releases the v59 claim exactly once with no refund
side effect and cannot touch a new holder, refund/replaced labels are correct on
both surfaces, free/paid copy and the character header are correct with a safe
fallback, the version bump is exactly 5 files / 9 occurrences with no weakened
test, registry 703/302 and the v59 schema are untouched, and every remaining test
failure is base-identical. Remaining gap: live Telegram rendering and the current
production profile name, to be confirmed by DevOps after the code-only deploy.
