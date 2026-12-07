# Release 2.58.329 — LP-VOTING-ENGINE-01 voting assembly (2026-12-08)

## Identity

- Input candidate: `04540ea0aff64151f0ec893d2c36b2ff867bf57d`
  (tree `4178edeee1634e10c65100de655598ce532d8a8c`)
- Deployed base: `b665aea574778205a9d6d8bddc0ad3edcb8be4d0` (2.58.328)
- Release branch: `release/2.58.329-voting`, single parent `04540ea0`
- This commit changes only the 9 standard version-pin lines and this note;
  no product code, prompt text, schema or settings are changed.

## Engine contract included

- Quorum-free majority: `yes > no` approves, `yes < no` rejects, tie/no-votes
  are distinct terminals; no early close.
- Server timers: effect-range → poll timer, one-off/reverse timers, scoped
  global/chat inherit-override with the same `resolve_vote_timer` used by
  checkout.
- One loud pin per poll and a pre-effect pin gate: no paid effect before the
  pin is confirmed; same-poll recovery, otherwise cancel with reason/refund.
- Writer result reply: server fact package, existing Direct L2 Writer,
  reply to the poll, never pinned, one-shot durable claim + bot-output ledger
  dedup, truthful factual fallback.
- Refund states confirmed/pending/failed/not_paid; reject/tie/no-votes refund
  through the existing ledger; free/owner never get a fake charge/refund.
- Periodic/accumulation: one vote authorizes all occurrences; directive and
  timer use the full/accumulated final term; media filter and long auto-delete
  keep the total term; new indefinite stays indefinite.
- Inactive vote-policy planner prompt/block/registry entry removed; only the
  deterministic validator remains.
- SQLite write contention: autocommit + explicit short `BEGIN IMMEDIATE`,
  bounded 3-attempt retry after busy timeout, off-loop bounded expiry/purge,
  D3 WAL read connection preserved.
- Reply rootcause `c810c83f`: no-progress fingerprint → Direct fallback;
  only the actual bot username is a prefix; pending handler returns real
  SendOutcome/SkipHandler.

## Seals / audit / schema

- L2 Writer: `l2-writer-service-context-boundary` / `0de153f1c652`
- L1 planner: `l1-planner-self-mention-relation` / `c94bc771c346`
- Moderation intent: `shop-moderation-intent-05` / `1072c7ff323d`
- Moderation edit intent: `shop-moderation-edit-intent-03` / `e052392db016`
- `FACTORY_SET_SHA256_12`: `d4410e69287b` (const == calc)
- `seal_integrity() == {}`
- Prompt audit: `389 files / 93 candidates / 91 closed / 2 allowlist / 0 outside`
- `shop.vote_policy` block absent; no active quorum/threshold planner prompt
- No new DDL, no migration: `PRAGMA user_version` stays 63;
  existing `tg_chat_membership.generation` remains present
- Rollback: code-only to `b665aea5` with CLEAN STOP/quiesced writers; data and
  the deployed generation column are preserved.

## Verification

Combined affected regression on the final tree:

- reply live220 / rev191 / live01: **34 passed**
- engine + moderation/panel/intake/votes/store/lifecycle/adaptive/window:
  **492 passed**
- direct + ASAP7: **504 passed, 2 baseline failures**
- prompt/seal/audit/migrations/version: **330 passed, 4 baseline failures**
- static `py_compile` of touched Python: OK; `git diff --check`: OK

Known baselines (same on `b665aea5`, not caused by this assembly):

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
  (`direct.base.synthesizer` has no catalog surface);
- 2 × `test_direct_l1_l1d_contract` (canon/ladder pin);
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
  (`lore_worker.py` pointer drift);
- 2 × `test_model_routing_registry_coverage` (BOM in `image_credits.py` AST scan).

## Post-deploy live list (not executed here)

- reply 878/881: clarification no-progress → Direct; `@target` new text not
  treated as a bot prefix;
- plain answer no panel bleed / Writer service-context boundary;
- successful edit/clarification keeps the draft/token;
- voting: pin before effect, timer preview == real poll, result reply and
  ledger dedup on restart, refund states, retry idempotency;
- periodic/accumulation: one vote authorizes all occurrences; directive/timer
  use the full/accumulated final term; media filter and long auto-delete keep
  the total term; a new indefinite action stays indefinite; fragmentation must
  not bypass the timer;
- deployed identity/health: exact ref `5e64d233…`, `/healthz`,
  `APP_VERSION=2.58.329`, `user_version=63`, `generation` present, seals L2
  `0de153f1c652` / FACTORY `d4410e69287b` / `seal_integrity()=={}`;
- legacy quorum-bounded poll completes under the new lifecycle.

## Honest gaps

- Provider 180 s HTTP / 360 s primary-attempt limits remain unchanged.
- Issue 858 is not claimed fixed by this assembly.
- Effect scale/quality at production volume is not proven by unit/combined
  suites; observe after deploy.
