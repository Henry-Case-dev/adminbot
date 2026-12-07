# Release 2.58.325 — final combined moderation/semantic integration

Compact delivery evidence for the combined approved inputs. This note is the
combined-release context; the earlier `release-2.58.324-semantic-*.md` is the
**speech-only** slice and its "DDL 0 / schema unchanged / identity bytes as
2.58.323" statement describes that historical slice only, **not** this combined
release. Old owner requirements and old evidence are not rewritten.

## Identity / ancestry

- **Production base:** `2.58.323` / `028af9666dd39e02171b0b129ac7e8330eaca2e9`,
  tree `eb2b813b…`.
- **Approved inputs (all ancestors of the final tip):**
  - speech `9a86ada7979d249fb4c85d52393489686ef851f6`, tree `2f98f3bd…`
  - commerce `590a4caa4e869ecfe76af2f8754856920dee8670`, tree `72530e80…`
  - identity `4dc562c392c60f3511d9da43a22f68e3201fcbc5`, tree `61b1c88f…`
  - vote `33a1880e517bad566d38ee46503b6e6a3ac32ba9`, tree `323156c0…`
- **Intermediate integration:** `deaab8056629bade7cbf675d0c4af83131e5fdad`,
  tree `fb35dad3487e73e07f5d8456030878f3c2234968`
  (parents `a998d95` speech+commerce, `4dc562c3` identity).
- **Final merge:** `5d9e721692df9324749ddb752a0eb3e6dabd97ee`,
  tree `c2f1af59c67bdc31908b0b173c8b7b1dac95a729`
  (parents `deaab805`, `33a1880e`).
- **Version-pin / candidate commit:** `7be5851108df7d2cc6a0772a32efac6c1d7b800e`,
  tree `372bd460d594254c8431ac9272edfb5ccc6d22ac` (parent `5d9e721`).
- **Final tip:** this evidence commit (the exact post-evidence SHA is recorded
  by the Orchestrator in `workflow_tasks.finish`; no self-hash is written here).
- **Branch / worktree:** `release/2.58.325-moderation-semantic` in
  `…/worktrees/c742e4de9e92c489/MODERATION-INTERACTION-CORE-01-8338b4e2b09c-cf277641`.
- **Version:** `2.58.325`. The merge of all four inputs was clean (no textual
  conflicts; disjoint file sets), so every approved input's bytes are preserved
  in the combined tree.

## Feature contracts combined

- **Speech:** SC16 moderation `service_params` + SC17 references / `topic_ranking`
  / exact per-day counts / bounded coverage; raw-ledger pagination with
  revision-boundary / status / old-anchor / typed-partial honesty.
- **Commerce:** owner-free bypass applies to **price only** (not vote/executor/
  target guards); fixed/free/inherit pricing; chat-global action inherits the
  global price with explicit local override; ordinary invalid public price still
  fails closed.
- **Identity:** additive `tg_chat_membership.generation`; atomic generation CAS
  for every writer; typed CAS-loss vs `MembershipPersistenceError`; rollback of
  its own failed transaction; partial/auth/retry/formal-left/rights; verified
  live fact `persisted=False` on a write failure (never a fabricated `left`).
- **Vote:** one fresh-identity rule for every verified current human; full
  composition / own-bot accounting / no history confirmation; quorum floor 5 and
  share scaling without a cap; owner initiator still gets a poll (no vote
  bypass); target/action/term synchronised; transient retry and restart safe.

## Schema / migration truth (correction)

This combined release contains an **additive DDL** — it is **not** DDL 0:

- `tg_chat_membership.generation INTEGER NOT NULL DEFAULT 0`.
- Idempotent self-guard `_ensure_tg_membership_generation()` runs on **both**
  `initialize()` and `initialize_existing()` (presence check, then `ALTER TABLE`
  only if absent).
- `PRAGMA user_version` **stays 63** (not bumped).
- Old rows read `generation = 0` and become a valid CAS baseline; the first CAS
  write moves `0 → 1` **without a data reset**.

## Proof (final combined candidate)

- New combined seam (`tests/test_shop_vote_identity_integration.py`): identity
  writers (`observe_chat_member` / `persist_membership` / addressed
  `_membership_for`) → canonical rows → `ParticipationProfileService` → real
  `ShopModerationIntake` plan; includes join/left/rejoin/demotion/rights/bots/
  own-bot/other-chat, history exclusion, owner-no-bypass, quorum floor, typed
  CAS storage error + recovery + CAS loss. **42 passed** together with the
  approved vote suites (availability + composition).
- Shop/owner/vote-facing: **391 passed**.
- Identity + directory + moderation production: **148 passed**.
- Direct/ledger/prompt-migrations: **174 passed**.
- Prompt seals/audit/version: **203 passed**; measured `L1 = 2b0537682e71`,
  `L2 = 998c53543505`, `FACTORY = 725aa2d7517d`, `seal_integrity() = {}`,
  prompt audit `389 / 91 / 89 / 2 / 0`.
- Node gate: `SHOP-CHAT-CONFIG-WEB-OK`.
- **Known baseline (pre-existing, not integration regressions):**
  `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
  (stale `lore_worker.py:709` pointer), and
  `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
  (`direct.base.synthesizer` catalog surface); both reproduce on base
  `028af966`. Unrelated debt (speech-matrix, VMQ, FakeDB, pointer/synthesizer)
  is not fixed here.

## Rollback / deploy condition

Deploy and rollback only after **CLEAN STOP / quiesce of all writers**. Mixed
old+new writers are **unsafe**: the old writer does not increment `generation`,
so it would bypass the CAS and could lose a newer membership fact.

## Pending (not claimed here)

No production / SSH / deploy / Telegram / Stars / LLM-spend / main-chat actions
were performed. Final real VPS P05–P15 plus UI (Playwright + independent Browser
Use) and Telegram acceptance remain for the independent exact-candidate review
and release. This note is not an approval and does not declare production-ready.
