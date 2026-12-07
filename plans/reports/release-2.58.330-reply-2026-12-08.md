# Release 2.58.330 — MODERATION-INTERACTION-CORE-01 rev240 (2026-12-08)

## Identity

- Input candidate: `c06a30cb74f1819e57828c7944d6e918e24b216e`
  (tree `e20ec3d45de3540788c79df89beb3ca89a9c893b`)
- Parent release: `ec2dcffdeae06fab8c015a013b3a6d99c05b88c1` (2.58.329)
- Candidate chain: `ec2dcffd` → `9ad963f9` (rendered-view no-progress +
  Writer boundary) → `c06a30cb` (durable snapshot restore)
- Release branch: `release/2.58.330-reply`, single parent `c06a30cb`
- This commit changes only the 9 standard version-pin lines and this note;
  no product code, prompt bytes, schema or settings are changed.

## Contracts included

- **Rendered-card no-progress**: the clarification guard compares the actual
  rendered card (status/question/normalized missing/preview/text), not raw
  params. A byte-identical card falls through to Direct; a changed card or a
  preview still renders and keeps the draft.
- **Durable snapshot/restore CAS**: `IntakeOutcome.written_revision` identifies
  the exact row revision the parse wrote. On no-progress the handler restores
  the pre-turn durable snapshot (params/question/missing/preview/proposal/
  state/expires_at) with a CAS on that revision; a concurrent writer is never
  clobbered. In-memory panel `reply_target`/`description` are restored too.
- **Writer boundary on resolved/final system**: `ensure_service_context_boundary`
  appends the functional service/panel rule when a persisted older canon or
  legacy-mode base lacks it. It is applied to the resolved Writer base before
  composition and re-checked on the final composed system for both mode paths;
  existing bytes are preserved.
- **Earlier pending outcomes**: the pending handler keeps the real delivery
  outcome and returns `SendOutcome(False, "no_progress")` for an unchanged
  clarification, so the turn falls through to Direct instead of being swallowed.
- No phrase list, message-id hardcode or prompt byte change.

## Seals / audit / schema

- L2 Writer: `l2-writer-service-context-boundary` / `0de153f1c652`
- L1 planner: `l1-planner-self-mention-relation` / `c94bc771c346`
- Moderation intent: `shop-moderation-intent-05` / `1072c7ff323d`
- Moderation edit intent: `shop-moderation-edit-intent-03` / `e052392db016`
- `FACTORY_SET_SHA256_12`: `d4410e69287b` (const == calc)
- `seal_integrity() == {}`
- Prompt audit: `389 files / 93 candidates / 91 closed / 2 allowlist / 0 outside`
- No new DDL/migration: `PRAGMA user_version` stays 63;
  `tg_chat_membership.generation` remains present
- Rollback: code-only to `ec2dcffd` after CLEAN STOP/quiesced writers; data and
  generation column preserved.

## Verification

Combined affected regression on the final tree:

- reply live230/220/01/rev191: **42 passed**
- moderation/panel/intake/votes/store (+ engine/window): **492 passed**
- direct + ASAP7: **504 passed, 2 baseline failures**
- prompt/seal/audit/migrations/version: **340 passed, 4 baseline failures**
- combined: **1378 passed, 6 baseline failures**
- static `py_compile` and `git diff --check`: OK

Known baselines (same on `ec2dcffd`, not caused by this assembly):

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
  (`direct.base.synthesizer` has no catalog surface);
- 2 × `test_direct_l1_l1d_contract` (canon/ladder pin);
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
  (`lore_worker.py` pointer drift);
- 2 × `test_model_routing_registry_coverage` (BOM in `image_credits.py` AST scan).

## Post-deploy live list (not executed here)

- reply 889/891/893/894: rendered-card no-progress does not swallow the turn;
  target edit still renders; quote-vs-request keeps the new text as
  `<Current_Question>`; durable snapshot restores the original term on
  no-progress;
- plain answer no panel bleed / Writer service/panel boundary present even
  over a persisted older base or legacy mode;
- valid target edit persists and shows the corrected card;
- deployed identity/health: exact immutable `release/2.58.330-reply` ref
  reported in the handoff (parent `c06a30cb`), `/healthz`,
  `APP_VERSION=2.58.330`, `user_version=63`, `generation` present, seals L2
  `0de153f1c652` / FACTORY `d4410e69287b` / `seal_integrity()=={}`.

## Honest gaps

- Provider 180 s HTTP / 360 s primary-attempt limits remain unchanged.
- Effect scale/quality at production volume is not proven by unit/combined
  suites; observe after deploy.
- Version 2.58.330 is assembled only; deploy/SSH/Telegram/Stars were not run.
