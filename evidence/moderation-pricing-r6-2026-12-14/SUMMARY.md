# MODERATION-PRICING-01 r6 — Builder report

Status: **r6 follow-up fixed and tested, not independently approved.** No
deployment, production write, branch change or self-approval.

## Follow-up to Reviewer NEEDS_FIXES

Reviewer found that typed target clarifications (`target_unresolved`,
`target_unresolved_reply`, `target_source_unavailable`, any `target*`) reached
through `_handle_intake_describe` / `_describe_moderation` did not clear or
ignore stale `PanelSession.reply_target`; the durable checks tested only exact
`"target"`, allowing a later no-reply `relation=continue` turn to substitute
the stale panel human and revive the old rejected target.

Fixed in follow-up commit `532b4c25dff70ef8341cfb5c0468508a0ea704fc`
(tree `26bae8dcbf1014c8cb28322d7f013dceee7899b2`): one shared
`is_target_scoped_missing` predicate for handler durable/describe checks and
intake grounding; describe path clears/ignores the stale panel pointer like
the edit path; `_clarify` drops the old confirmed addressee/user id for all
target-scoped codes while preserving only an honest typed
`target_resolution == "source_unavailable"` pending identity.  Details and
tests are in `REVIEW-ISSUES-ADDRESSED.md`, `TEST-REPORT.md` and the new
RED/GREEN logs.

## Defect class and port on the deployed line

The r5 contract is: only a reply to the exact live interactive card means "the
question is being answered"; a reply to any other message is an explicit source
for this turn, and a rejected/unresolved target is never revived through the
panel pointer, durable intent or handler fallback.

Ported onto deployed `aa245e0ca` (2.58.347) with later-line adaptations:

- `handlers/shop_panel.py::_handle_intake_describe`
  - computes `reply_is_current_card` from `_is_reply_to_session` instead of
    treating every bot reply as the question card;
  - keeps the stored established human only for an exact current-card reply or
    no fresh reply; an ordinary non-card bot reply is passed through unchanged
    to the intake;
  - passes `reply_is_current_card` to `intake.describe`;
  - preserves the later-line `durable_target_absent` cleanup.
- `services/shop_moderation_intake.py`
  - `describe`/`_describe_moderation` accept `reply_is_current_card`; a
    non-card bot reply clears `established`, `stored_addressee` and carried
    target identity via `_without_target_identity` (single
    `_TARGET_IDENTITY_PARAM_KEYS` list);
  - `_clarify` drops discarded target identity from flat intent, nested
    `params` and `addressee` for every target-scoped clarification while
    preserving a typed `target_resolution == "source_unavailable"` pending
    answer; `clear_preview` covers typed target codes;
  - `edit_field` no longer passes the old stored addressee as `established`
    for a target edit;
  - `continue_reply` marks its stored-prompt reply as
    `reply_is_current_card=True`.
- `handlers/shop_panel.py::_apply_intake_edit`
  - clears `PanelSession.reply_target` for every target-scoped clarification
    (generic and typed), not only the exact `"target"` token; the durable
    pending source-unavailable candidate remains in the intent for retry.

## Residual counterexample closed

On base, after a typed target clarification (`target_unresolved`):

- `PanelSession.reply_target` stayed 5005 and durable intent kept
  `target_user_id=5005` with `missing=('target_unresolved',)`;
- a later plain `relation=continue` turn (no reply) substituted 5005 from the
  panel pointer and produced a preview for `@u5005`.

Also on base, a `relation=continue` turn replying to an ordinary own-bot message
while an established human 5005 was stored was replaced by the stored human and
previewed `@u5005`.

On candidate both end without previewing 5005; the target question is asked and
no order/invoice/vote/grant/queue effect is created. See `REPRODUCTION.md`,
`probe_ownbot_continue-*.log`, `probe_typed_revival-*.log` and the RED/GREEN
tests.

## Preserved contracts

Existing UI copy/callback data/auth/consent/duration/fingerprint/CAS/named-human
precedence/current-card "ask, don't cancel"/foreign-bot/own-bot refusal copy are
unchanged (see `visual-scope.md`). Explicit human name still wins over an
ordinary bot reply; explicit own-bot username and reply to own-bot are refused;
current-card reply keeps the established target for non-target fields and
clarifies target edit; source-unavailable pending identity survives; old
retained confirm after clarification/refusal creates no order; parallel buyer
stays isolated.

## Evidence

- Identity/binding: `IDENTITY.md`
- Tests: `TEST-REPORT.md`, `RED-base-r6-tests.log`,
  `GREEN-candidate-r6-tests.log`, `GREEN-targeted-suites.log`,
  `GREEN-extended-suites.log`, `GREEN-broad-run.log`,
  `BASELINE-preexisting-failures.log`, `BASELINE-broad-run-summary.txt`
- Semantic status: `SEMANTIC.md` (UNVERIFIED — no local product LLM config;
  one VPS SSH auth attempt failed with `Permission denied`, not retried)
- Diff: `candidate.diff`
- Visual scope: `visual-scope.md`
