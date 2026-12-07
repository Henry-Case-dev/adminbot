# Release 2.58.328 — moderation interaction core rev191 live corrective

Compact assembly evidence. Continues `release-2.58.327-moderation-live-2026-12-08.md`
(preserved) and the rev191 live/review notes; does not rewrite approved history.

## Identity / ancestry

- **Deployed base:** `2.58.327` / `ad50acb92397f5019079537dff17164def6061f7`,
  tree `9105652987fdb7ebe1ebae001458af90f9cac69d`.
- **Approved tip (exact input):** `a651fbc16a8d543261dc211d8547912fd55dee63`,
  tree `f51af24b055271f8f2e87db3e979e14cf61088c3`, branch
  `fix/moderation-interaction-core-01-live-191`.
- **Linear chain (no merge needed):** `ad50acb9` → `89ddb475e` (A1/A2/B live
  corrective) → `e088b405a` (pending router delivery / SkipHandler) →
  `a651fbc16` (test-only TASK clarification oracle). `git merge-base
  --is-ancestor ad50acb9 a651fbc` is true and `git log ad50acb9..a651fbc` is
  exactly these three commits.
- **Version-pin commit:** `5fe67692f325c29088ecdcfdc6a53bf7696e0bb1`,
  tree `5bcd22bf83f7bff77b4354ecb9bafdaeeef62315` (parent `a651fbc16`) — only
  5 standard pin files / 9 pin lines.
- **Final tip:** this evidence commit (exact post-evidence SHA is recorded by the
  Orchestrator; no self-hash written here).
- **Branch / worktree:** `release/2.58.328-moderation-live` in
  `…/worktrees/c742e4de9e92c489/MODERATION-INTERACTION-CORE-01-6a3bfb8f6298-a6d1c158`.
- **Version:** `2.58.328` (5 standard pin files / 9 pin lines).
- **Diff from `ad50acb9`:** only the 15 files of the three approved commits, the
  5 version-pin files and this report. Every other blob is byte-identical to
  `ad50acb9` (the tree diff names only those files).

## Feature contracts assembled

- **A1 — reply to a durable own bot output is explicit reply intent.**
  `handlers/direct_chat.py` resolves `known_bot_reply` from the existing
  `mca_bot_outputs` ledger when the update carries no usable bot author (or a
  foreign bot author); it is passed to `DirectChatService.handle/_handle_turn`
  as a trace flag (never written onto the frozen aiogram `Message`). A reply to
  an old/panel bot message therefore becomes `TRIGGER_REPLY_TO_BOT` and reaches
  the existing honest Direct answer path instead of failing with no trigger
  (live `msg866`). A normal human reply still skips the ledger read; ledger
  failure fails open to the old classifier.
- **A2 — service/panel messages are not ordinary conversation.**
  `services/chat_prompts.py` appends a semantic service/panel context boundary
  after the preserved 2.58.327 L2 Writer bytes: an open checkout/panel is a
  service interface, not the current topic, so an unrelated ordinary turn must
  not continue or mention its action/target/term/price/status. The rule is
  semantic (no phrase list / intent table); the Writer remains the only source
  of final text (live `msg875`).
- **B — the pending router must not swallow an undelivered panel.**
  `handlers/shop_panel.py` `_handle_intake_edit_text` / `_apply_intake_edit` /
  `_discard_session_window` / `_handle_intake_describe` now return the real
  delivery result; `_shop_panel_pending_input` returns `handled`, and the real
  router handler raises `SkipHandler` when no visible panel update was
  delivered, so later handlers / Direct can answer. A successful edit or
  clarification still returns normally (no duplicate delivery). Stale saves and
  failed edits no longer leave the turn silent (live `msg863`).
- **Preserved untouched:** D1/D2/D3, the bot-mention guard, server-priced day
  duration UI and the vote-store WAL read path. SC16/17/18/19 bytes, commerce
  owner-free/fixed/inherit and identity generation CAS are unchanged.

## Seals / audit / version (measured on the final tree)

- L2 `direct.base.l2_writer` = `l2-writer-service-context-boundary`, sha12
  `0de153f1c652`; previous (deployed 2.58.327) bytes `998c53543505` preserved as
  `PREV_DIRECT_VERBALIZER_REV191`.
- L1 `direct.base.l1_planner` = `l1-planner-self-mention-relation`, sha12
  `c94bc771c346`.
- `shop.moderation.intent` = `shop-moderation-intent-05` / `1072c7ff323d`;
  `shop.moderation.edit_intent` = `shop-moderation-edit-intent-03` /
  `e052392db016`.
- SC19 `6b081e4303a2`; SC18 `2b0537682e71`; SC17 `cf262e9d6386`;
  SC16 `9805eca91e32`.
- `FACTORY_SET_SHA256_12` = `36ca79830a3f` (calc == const);
  `seal_integrity() == {}`.
- Prompt audit: **389 files / 94 candidates / 92 code_source / 2 allowlist /
  0 outside** (`test_evol018_prompt_audit`).
- Ladder: forward `2.58.327 L2 bytes → service-context boundary`; rollback
  `current → PREV_DIRECT_VERBALIZER_REV191 → SC17 → EVR1 → EVR0 → PA5W2 → …`.

## Schema / migration truth

`2.58.328` adds **no new schema/DDL**: the additive
`tg_chat_membership.generation INTEGER NOT NULL DEFAULT 0` is already deployed
from 2.58.325; `PRAGMA user_version` stays **63**.

## Rollback

Roll back to exact `ad50acb9` **code-only**, only after **CLEAN STOP / quiesce of
all writers**; mixed old/new generation writers remain unsafe. No data or
schema change is rolled back; the `generation` column and data are preserved.

## Tests on the final tree

- rev191 focused `tests/test_moderation_interaction_rev191.py`: **7 passed**
  (A1 durable own-output trigger, A2 boundary text, B undelivered edit /
  description / clarification → SkipHandler, successful edit stays handled).
- live `tests/test_moderation_interaction_live_01.py`: **23 passed**.
- changed affected oracle/ladder tests (clar contract, speech canon, w1
  semantics, prompt audit, expression isolation, p0 prompts, post-asap5 w2,
  prompt migrations): **139 passed, 1 failed** (known baseline below).
- broader moderation/panel/intake/votes/store/owner-free/duration/window
  selection: **735 passed**.
- direct + asap7 selection: **479 passed**.
- prompt/seal/audit/version selection (prompt audit, migrations, p0 prompts,
  q07 version pin, prompt history integrity, direct prompt reads): **111
  passed, 2 failed** (known baseline below), 1 skipped.
- Static: `py_compile` OK for all changed Python modules; `git diff --check`
  clean; no conflict markers. JS untouched (no JS check needed).

### Known baseline (pre-existing, reproduced on `ad50acb9`)

Run on a detached `ad50acb9` worktree, the exact same nodes fail:
`test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`,
`test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`,
`test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
→ **3 failed**. Not introduced by this release.

### Additional pre-existing drift observed (not part of this change)

The catalog-registry sweep `tests/test_round1025_f8_registry.py` reports the same
**8 failed / 21 passed** on the final tree and on `ad50acb9` (registry size 768
vs the frozen 703 baseline, unrelated shop keys). It is pre-existing catalog
debt, not a moderation/rev191 regression.

## Remaining live gaps (honest)

- `msg858` (`@NoSuchUser_zzz`): the journal proves **no `DIRECT_TRIGGER`**;
  addressing/trigger cause is not reproduced or changed. The handler now answers
  an unknown username honestly **when routed**; a live re-check needs the
  deployed candidate and explicit Telegram acceptance.
- A1/A2 model compliance on new phrasings (real L1 mention/ordinary and real L2
  service-context avoidance) is a live property; the server guard and prompt
  boundary are deterministic, but no live L1/L2 was run (no deploy/restart
  authorised).
- The ~3m18s L1 latency is the owner-configured **180 s provider deadline + one
  retry** (`nano-gpt.com`, `z-ai/glm-5.3-flash-uncensored`); not changed.
- Effects/Stars are quota-limited and not exercised live; no Playwright /
  independent Browser Use proof (no UI change). No production deploy/restart.

## Post-deploy live list

1. Reply to an old/panel bot message whose update lacks a usable bot author →
   honest Direct answer (A1), no silence.
2. Ordinary (non-reply, new) message while a checkout draft is open → not
   consumed by the pending hook; normal L1 turn answers; draft remains.
3. Ordinary answer while an open checkout/panel is visible in history → does not
   continue or mention its action/target/term/price/status (A2).
4. Stale/failed panel edit, description or clarification delivery → later
   handler/Direct answers; draft/session/token preserved; no duplicate delivery.
5. Duration buttons still render real server-priced day labels; vote-store reads
   stay responsive under contention (no D1/D2/D3 regression).
6. `/healthz` and `APP_VERSION` report `2.58.328` on the deployed ref.

Assembly is not delivery authorization; no DONE/approval claim.
