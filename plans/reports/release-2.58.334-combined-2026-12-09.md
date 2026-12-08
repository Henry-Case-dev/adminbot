# Release 2.58.334 — combined electorate/cancel + rich notifications (2026-12-09)

## Identity

- Release branch: `release/2.58.334-combined` (worktree assembly)
- Reviewed merge commit: `a4cf9059d6992de8e1a6f1f172f0f08f3974771a`
  (tree `cfd8d81fe6647a03871ed8cfa986b4f546d92cb6`); combined review approved
  all runtime seams but flagged one stale prompt-audit file-count pin.
- Corrective commit (this tip): prompt-audit pin/docs only on top of the merge
  (no behavioral edits).
- Merge parents (real merge commit, no rebase/squash):
  - `f0ce1ca7913aa58c4f9266ac4ff3f9659dd30743` — electorate removal +
    cancel/history/order guards (includes `727ef48c`), independently approved.
  - `aa6b192c0479b9c88b888278c474fc5d81bff4fd` — two-mode rich notifications,
    independently approved.
- Merge base: `345885a7ff491400aed0eac11749fd560ca68f75` (2.58.333, deployed).
- Rollback base: `345885a7` (code-only; data/schema preserved).
- No new DDL. `PRAGMA user_version` stays 63; `tg_chat_membership.generation`
  unchanged. No migrations, settings resets or prompt-byte changes added by this
  assembly.

## Inputs (behavior unchanged)

- **Rich notifications** `aa6b192c` (branch `feat/lp-voting-rich-notify-01`):
  two modes `pin_only` / `pin_and_mentions`; owner-only ACL to change mode;
  notification-plan CAS + freshness; terminal dispatch settle/fence; rich
  mention payload with closed-details mention list; the old notifier is not
  reintroduced. Adds hidden param `shop.votes.notification_mode` (per-chat
  override, inherits global).
- **Cancel/history/order** via `727ef48c` inside `f0ce1ca7`: stable order id,
  quote-material equality, invoice marker, submitting edit refusal, cancel
  history preservation, window/claim guards.
- **Electorate** `f0ce1ca7`: new votes without profile/electorate/adaptive
  class; deterministic plan/tally (server majority); quorum-0 copy; microgroup
  scoped policy; unavailable-scope fail-closed; legacy frozen rows preserved.

## Conflict resolution (both behaviors preserved)

### `bot.py`

Two change regions touched the `ShopVoteLifecycle(...)` construction. Resolved
to keep **both** the electorate policy resolver and the rich notifier:

```python
_shop_vote_lifecycle = _ShopVoteLifecycle(
    store=_shop_vote_store, orders=_shop_orders, bot=bot,
    grants=_ShopVoteGrants(db), db=db,
    policy_resolver=_shop_resolver, notifier=_shop_vote_notifier)
```

`_shop_resolver` is defined earlier in the same `on_startup()` scope
(`_shop_resolver = _ShopConfigResolver()` at line ~1237), so
`_vote_policy_for_chat()` receives the production scoped resolver used by
intake/pricing.

### `services/shop_vote_lifecycle.py`

Three regions:

1. **`__init__` signature** — kept `policy_resolver` (electorate) **and**
   `notification_mode_resolver` (rich), plus both instance attributes.
2. **`_publish` (legacy/fixation branch)** — kept the electorate
   `deterministic_contract` / scoped `microgroup_enabled` resolution, the
   `chat_facts_unavailable` fail-closed guard and the "no quorum fields for
   deterministic rows" gating. Dropped the base-era orphan
   `notification_policy = dict(...)` line: the rich branch removed the whole
   embedded `notification_policy` mechanism (row `notification` now carries
   `{"mode", "mode_source", "frozen_at"}`), and that orphan referenced an
   undefined variable after the auto-merge. Rich's `notify_mode` / rich-plan
   path is intact, and electorate's fail-closed block is intact.
3. **Post-`_publish` methods** — kept **both** insertions: the electorate
   `_vote_policy_for_chat()` scoped-policy resolver **and** rich's
   `_plan_rich_notification()` / `_settle_notification_dispatch()` /
   `_record_poll_ledger()`.

Verified behavior after finalize:
- `_finalize()` transitions `OPEN → FINALIZING`, then
  `_settle_notification_dispatch(reason="vote_finalizing")` + notifier
  `cancel`, before `_finish_finalizing()` — terminal settle runs after
  finalizing and before completion.
- `cancel()` transitions to `CANCELLED`, then settles dispatch and cancels the
  rich plan before grant revoke / cleanup / refund.
- `_tally()` keeps the electorate no-recount path for deterministic (`quorum<=0`)
  rows, legacy/adaptive live electorate read preserved; `_send_control()` keeps
  the quorum-free "строгое большинство" copy.

### `tests/support/vote_simulation.py`

Kept both fakes/helpers: the electorate `policy_resolver` parameter (threaded
into `ShopVoteLifecycle` and `ShopPaymentService.resolver`) and rich's
`ShopVoteNotificationCoordinator` (`notifier`, `notification_mode_resolver`,
`notification_mode` param, `notify_mode` state, SendRichMessage/pin/poll request
capture). Both suites run against the single simulation stack.

### Auto-merged overlapping files (reviewed, both regions retained)

- `services/shop_moderation_intent.py` — rich `build_question`/owner text +
  electorate `build_terms_text` quorum-free copy both present.
- `tests/test_shop_vote_lifecycle_adaptive.py` — electorate frozen-document
  assertions + rich `vote.notification["mode"]=="pin_only"` and notification
  tick assertions both present.

## Reviewer corrective — prompt-audit file-count pin (no behavior change)

- `tests/test_evol018_prompt_audit.py` expected `files == 390`, actual `391`.
  Cause: base tree 389 + electorate/cancel branch adds
  `services/shop_checkout_claim.py` + rich branch adds
  `services/shop_vote_notification.py` = 391 (both declare no prompt
  constants, so candidates/closed/allowlist stay 93/91/2/0). The electorate
  branch alone also missed this pin (it kept 390 vs its own 389).
- Fixed the pin to `391` and updated the comment to name
  `services/shop_checkout_claim.py`.
- `docs/prompt-versioning-contract.md` §5 updated: the LP-VOTING-NOTIFY-01
  step stays historical at 390, and a new combined 2.58.334 step records
  391 files, naming both added modules.
- No other `tests/`/`docs/` live pin carried a stale `389/390` file count
  (remaining `389/390` hits are historical progression text or unrelated
  parameter/pixel counts).

## Version pins (2.58.334)

- `config/settings.py` — `APP_VERSION = "2.58.334"` (+ changelog comment).
- `tests/test_moderation_interaction_live_220.py` — live rev header.
- `tests/test_q07_field_stats.py` — docstring prod base + 2 `config_version`
  fixtures.
- `tools/ui_mod_acl_m4b2_status_e2e.py` — 3 version fields.
- `tools/ui_mod_acl_m4b3_status_e2e.py` — `PROD_VERSION`.

Historical `2.58.333` mentions (release-2.58.333 report, cancel live-finding
docstrings) intentionally left unchanged.

## Verification

- `pytest -q tests/test_evol018_prompt_audit.py`: **12 passed** (pin fixed to 391).
- Reviewer broad affected set (75 files: all `test_shop_*`, `test_moderation_*`,
  `test_vot*`, `test_routes_*`, `test_soul1_flags_composition`,
  `test_webapp_evol_w15_composition`, `test_param_catalog`,
  `test_evol018_prompt_audit`, `test_q07_field_stats`):
  **1818 passed, 1 failed** — the only failure is
  `test_webapp_evol_w15_composition::test_role_classes_have_no_literal_geometry`,
  a pre-existing CSS literal-geometry baseline **identical at base `345885a7`**
  (unrelated `.module-card`/`.workspace-head` rules, untouched by this
  release), not caused by this assembly.
- Earlier focused core (rich + electorate + cancel race/history): **95 passed**.
- Earlier combined affected (69 files): **1675 passed**, 0 failed; voting engine
  contract + electorate: **64 passed**.
- `python -m tests.routes_contract --check`: both `routes_contract.json` and
  `shop_routes_contract.json` intact.
- `py_compile` on changed Python files: OK.
- `node --check web/app.js`: OK.
- `git diff --check`: OK.

## Excluded

- `shop202ddd16` is **not** included; it belongs to a later release.

## Honest gaps / next stage

- No production/SSH/Telegram/Stars/deploy/push performed here.
- Next stage: independent combined review, then quiesced deployment and live
  acceptance on the deployed immutable ref.
- Production-scale load and real Telegram pin/mention timing remain unproven at
  this assembly.
