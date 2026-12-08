# Release 2.58.332 — LP-VOTING-ENGINE-01 rev68 combined (2026-12-08)

## Identity

- Engine/hotfix input: `46e409337c18c93b414698e3e98aa60f3c64a917`
  (self-close period-counted, identity guard)
- UI input: `7bf2a4bf9e934097e6123313e8aa6ca4a2539594`
  (timers editor, hidden dead vote settings, hidden DELETE)
- Both inputs descend from deployed `62c287db27a079c7e395216ae54d027ecd958022`
  (2.58.331).
- Release branch: `release/2.58.332-selfclose-ui`
- Merge commit: `bb82d480917a39897c531d123c3f1461aec96a24`
  (parents `46e40933` + `7bf2a4bf`, `--no-ff`).
- This assembly bumps the standard version pins to `2.58.332` and adds this
  note; no product behavior beyond the two approved inputs.

## Contracts included

- **Self-close finalization.** At/after the declared deadline a v60 poll is
  finalized from durable period ballots. No native-`total_voter_count` wait and
  no 120 s grace failure. Approve/reject/tie/no-votes use the same deterministic
  decision table; ballots exactly at the deadline count; later answers are
  recorded but excluded (`late_excluded`). A known native total is compared
  with the period-counted set, so a late ballot cannot force
  `incomplete_ballots`.
- **Idempotency / recovery.** Approve executes the effect once and publishes one
  truthful result reply; reject/pending refunds once; restart during
  `finalizing` uses the same durable path without double effect/refund/result.
- **Identity target guard.** The resolved member is authoritative; a resolved
  target replaces a wrong stored username/label. Message-only targets
  (`target_user_id=None`, e.g. `delete_message`) keep the user's label/message
  id. No mass/selected tagging was added.
- **Timer table authority.** New polls take their timer from the per-chat
  `shop.votes.timers` table via `resolve_vote_timer`. Legacy `poll_seconds` is
  documented as fallback only; `session_ttl` is unchanged. No second timer
  source.
- **Admin timers UI.** `/api/shop/admin/vote-timers` read/write/preview,
  inheritance vs chat override, validation, active votes and decision history;
  hidden dead legacy vote settings and hidden DELETE controls. UI evidence is
  retained under `plans/features/voting-timers-admin-ui-01/evidence/`.
- **No-quorum decision.** New votes use fact majority; quorum/threshold/turnout
  are not part of new admin configuration, while frozen legacy votes retain
  their stored conditions.

## Merge resolution

- The merge completed without textual conflicts. The combined
  `web/api/shop.py` keeps both the engine note/self-close contract and the UI
  timers endpoints; `tests/test_shop_web.py`/`test_shop_vote_timers_contract.py`
  exercise both. Routes/manifest, JS and Python suites below confirm the
  combined behavior.

## Seals / audit / schema

- L2 Writer: `l2-writer-service-context-boundary` / `0de153f1c652`
- L1 planner: `l1-planner-self-mention-relation` / `c94bc771c346`
- Moderation intent: `shop-moderation-intent-05` / `1072c7ff323d`
- Moderation edit intent: `shop-moderation-edit-intent-03` / `e052392db016`
- `FACTORY_SET_SHA256_12`: `d4410e69287b` (const == calc)
- `seal_integrity() == {}`
- Prompt audit actual: **390 files / 93 candidates / 91 closed / 2 allowlist /
  0 outside** (UI/engine changes add no audited services/handlers files).
- No new DDL/migration: `PRAGMA user_version` stays 63;
  `tg_chat_membership.generation` remains present.
- Rollback: code-only to `62c287db` after CLEAN STOP/quiesced writers; data and
  generation column preserved.

## Verification

- Python combined affected set (lifecycle/engine/result/pin/timers/periodic/
  contention, intake/identity, handlers/effects/store/adaptive,
  web/timers/param/UI backend, direct, reply, prompt/seal/audit/version):
  **1245 passed, 6 baseline failures**.
- JS: `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`;
  `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`.
- Routes contract: `python -m tests.routes_contract --check` → both
  `routes_contract.json` and `shop_routes_contract.json` OK.

Known baselines proven on `62c287db` (same 6, not caused by this assembly):

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
- 2 × `test_model_routing_registry_coverage` (BOM AST scan)
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
- 2 × `test_direct_l1_l1d_contract` (canon/ladder pin)

Static: `py_compile` changed Python OK; `git diff --check` OK.

## Post-deploy live list (not executed here)

- Poll creation + native pin with notification; one-vote approve; reject; tie
  if possible; no-votes; Writer result reply; refund state; idempotency;
  periodic tick; legacy/frozen completion.
- Reply 889/891/893/894: no-progress fallthrough, valid target edit,
  quote-vs-request, durable snapshot restore.
- Admin timers UI: set a short timer for the test chat from the real editor,
  verify the next moderation poll uses it, restore the previous value; check
  inheritance/chat override, preview, active votes and history in the rendered
  UI.
- Deployed identity/health: exact immutable ref, `/healthz`,
  `APP_VERSION=2.58.332`, `user_version=63`, `generation` present,
  L2 `0de153f1c652` / FACTORY `d4410e69287b` / `seal_integrity()=={}`.

## Honest gaps

- No deploy/SSH/Telegram/Stars; live poll/pin/refund/UI editing is not executed
  here.
- The UI evidence in the approved input is reused; this assembly did not rerun
  Playwright/Browser Use.
- Production-scale load and real Telegram timing remain unproven.
