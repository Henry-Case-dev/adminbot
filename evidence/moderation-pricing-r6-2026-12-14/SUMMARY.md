# MODERATION-PRICING-01 r6 — Builder report

Status: **candidate fixed and tested, not independently approved.** No
deployment, production write, branch change or self-approval.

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
