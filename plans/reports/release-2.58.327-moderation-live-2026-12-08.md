# Release 2.58.327 — final assembly: rev168 moderation live corrective

Compact assembly evidence. Continues `release-2.58.326-moderation-live-2026-12-08.md`
(preserved) and the R2/R3 notes; does not rewrite approved history.

## Identity / ancestry

- **Deployed base:** `2.58.326` / `aa566cb5356aa919584c37cee94569be8ae23718`,
  tree `0939fb7b4d4f504badcc5e0554f4d4c612169008`.
- **Approved inputs (both ancestors of the final tip):**
  - D1/D2 `93ecaa14604ffa277eac6ed485830fd5405f0e72`, tree `b8eeb6c5…`
  - D3 `7c44491e4212a62350536fd54e04f8d3af95509f`, tree
    `04975f9173b8e446e5ae6f82f947d02321e284ca` (parent `93ecaa14`, whose
    parent is `aa566cb5`).
- **Assembly merge:** `8f899e3e34c7819fbab838a4f6df541743897c1d`,
  tree `04975f9173b8e446e5ae6f82f947d02321e284ca` (parents `aa566cb5`,
  `7c44491e`). Candidate is a linear descendant of the base, so the merge is
  content-identical; `git diff --quiet HEAD 7c44491e` on the merge == 0.
- **Version-pin commit:** `c62898b0c2cb08c134b184cac64662cd2abbcde9`,
  tree `e16a846108fbd81e13a9ef16bf344173488fca9e` (parent `8f899e3e`).
- **Final tip:** this evidence commit (exact post-evidence SHA recorded by the
  Orchestrator; no self-hash here).
- **Branch / worktree:** `release/2.58.327-moderation-live` in
  `…/worktrees/c742e4de9e92c489/MODERATION-INTERACTION-CORE-01-8338b4e2b09c-f17df346`.
- **Version:** `2.58.327` (5 standard pin files / 9 pin lines).
- **Conflicts:** none.

## Feature contracts assembled

- **D1 — bot mention is the addressee, not the target:** `_context_block` names
  the real bot identity (from the bot object, never hardcoded) in parse and edit;
  `is_bot_target()` plus per-field stripping in `_materialize_target`,
  `_describe_moderation` and edit `target_mention` drop only true bot fields and
  keep a human/roster target; with only the bot named, the bot asks whom instead
  of inventing a target.
- **D2 — ordinary turn is `new`:** the L1 addendum (after SC19 bytes) and the
  moderation intent prompt state that an ordinary remark/new topic that neither
  answers nor edits the open checkout is `relation="new"`; a `new` plan never
  resumes the unrelated open draft.
- **D3 — non-blocking vote store:** `ShopVoteStore` opens a dedicated WAL read
  connection (`_read_conn` + `_read_lock`, `busy_timeout=5000`,
  `check_same_thread=False`); reads never take the write `RLock`; writes run in
  `asyncio.to_thread` via `run_async`; `set_prompt_message` is awaited; `close()`
  closes both connections. `:memory:` keeps the single-connection path.
- **Preserved:** SC16 moderation, SC17 counters, SC18/SC19 bytes; commerce
  owner-free/fixed/inherit; identity generation CAS; approved vote composition.

## Seals / audit / version (measured)

- L1 `direct.base.l1_planner` = `l1-planner-self-mention-relation`, sha12
  `c94bc771c346`.
- SC19 = `6b081e4303a2` (deployed 2.58.326 bytes); SC18 = `2b0537682e71`;
  SC17 = `cf262e9d6386`; SC16 = `9805eca91e32`.
- `shop.moderation.intent` = `shop-moderation-intent-05` / `1072c7ff323d`;
  `shop.moderation.edit_intent` = `shop-moderation-edit-intent-03` / `e052392db016`.
- L2 = `998c53543505`; `FACTORY_SET_SHA256_12` = `23c491b0d881`
  (calc == const); `seal_integrity() == {}`.
- Prompt audit: **389 files / 93 candidates / 91 code_source / 2 allowlist /
  0 outside**. Ladder: forward `SC19 → current`; rollback
  `current → SC19 → SC18 → SC17 → …`.

## Schema / migration truth

`2.58.327` adds **no new schema/DDL**: the additive
`tg_chat_membership.generation INTEGER NOT NULL DEFAULT 0` is already deployed
from 2.58.325; `PRAGMA user_version` stays **63**. Verified: fresh DB
`user_version 63`, `generation` present.

## Rollback

Roll back to exact `aa566cb5` only after **CLEAN STOP / quiesce of all
writers**; mixed old/new generation writers are unsafe (old writer does not
increment `generation`). `generation` column and data are preserved.

## Tests on the final tree

- New live file `tests/test_moderation_interaction_live_01.py`: **23 passed**
  (D1/D2 22 + D3 contention test).
- Batch A (live + intake/intent/panel/duration/votes-handlers/vote-store):
  **209 passed**.
- Batch B (owner-free, identity CAS, vote availability/composition/policy/
  lifecycle/adaptive/notify/effects, participation, identity→vote seam,
  direct semantic p0/stand, ledger corrective): **462 passed**.
- Batch C (prompt/seal/audit/version + changed speech tests, ladder,
  `test_q07`): **333 passed**.
- Static: `py_compile` OK; node `SHOP-CHAT-CONFIG-WEB-OK`; `git diff --check`
  clean; no conflict markers.
- **Known baseline (3 failed / 48 passed; pre-existing):**
  `test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`,
  `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`,
  `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`.
  No other failures in the selected affected suites.

## Remaining live gaps (honest)

- `msg858` (`@NoSuchUser_zzz`): the journal proves **no `DIRECT_TRIGGER`**;
  addressing/trigger cause is not reproduced or changed. The handler now answers
  an unknown username honestly **when routed**; a live re-check needs a deployed
  candidate and explicit Telegram acceptance.
- D1/D2 model compliance on new phrasings (real L1 mention/ordinary) is a live
  property; the prompt rule and server guard are deterministic, but no live L1
  was run (no deploy/restart authorised).
- The ~3m18s L1 latency is the owner-configured **180 s provider deadline + one
  retry** (`nano-gpt.com`, `z-ai/glm-5.3-flash-uncensored`); not changed. The
  competing production SQLite writer's identity/lifetime is still not
  established.
- Effects/Stars are quota-limited and not exercised live; no Playwright /
  independent Browser Use UI proof (no new UI). No production deploy/restart.

Assembly is not delivery authorization; no DONE/approval claim.
