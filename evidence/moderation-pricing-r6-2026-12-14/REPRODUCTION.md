# Deterministic reproduction — rejected/old human revival

Base line: `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` (2.58.347).
Candidate: branch `fix/moderation-pricing-r6-2026-12-14` (see IDENTITY.md).

## Scenario A — ordinary own-bot reply in describe/continue path with saved human

1. Open a moderation preview replying to human `5005` (`@u5005`, «Лёха»), so
   `PanelSession.reply_target` stores 5005.
2. Choose «Изменить» -> «Цель» (stage `awaiting_edit_target`).
3. Send a natural `relation=continue` turn replying to an **ordinary own-bot
   message** (message id different from the live question card), text «на час».
4. L1 routes `continue`; the handler fallback calls `_handle_intake_describe`.

Observed on base (`probe_ownbot_continue.py`,
`probe_ownbot_continue-BASE.log`, `RED-base-r6-tests.log`):
- handler replaced the fresh bot reply with `PanelSession.reply_target` (5005);
- durable session became `preview` with `target_user_id=5005`;
- rendered card: `Замутить @u5005 на 1 час?`.

Observed on candidate (`probe_ownbot_continue-CANDIDATE.log`):
- the ordinary non-card bot reply is passed through unchanged and the intake
  clears established/carried identity for a non-card bot reply;
- no preview of 5005; the card asks for the participant; no order/invoice/vote/
  grant/queue effect.

## Scenario B — rejected target remains in panel pointer/durable intent after typed clarification

1. Same saved human 5005 and target editor.
2. Reply to the live card with «нет, Несуществующий» (typed `relation=edit`).
3. The canonical resolver returns typed `target_unresolved`.

Observed on base (`probe_typed_revival-BASE.log`):
- panel `reply_target` stayed 5005;
- durable intent stayed `target_user_id=5005` (flat and params) with
  `missing=('target_unresolved',)`;
- a later plain `relation=continue` «на час» (no reply) revived the old human:
  `state=preview`, `preview_tid=5005`, card `Замутить @u5005 на 1 час?`.

Observed on candidate (`probe_typed_revival-CANDIDATE.log`):
- panel `reply_target=None`, durable target fields gone,
  `missing=('target_unresolved',)` preserved;
- later plain `relation=continue` asks for the participant
  (`state=collecting`, `preview_tid=None`); no financial effect.

## Scenario C — typed clarification via describe path (Reviewer r6 follow-up)

1. Same saved human 5005 and target editor (`awaiting_edit_target`).
2. Send a `relation=continue` turn (no reply) naming a typed-unresolved target.
3. First the describe path clarifies with `target_unresolved` /
   `target_source_unavailable`; then send a plain no-reply `relation=continue`
   «на час».

Observed on prior candidate `15073890` (`probe_describe_unresolved_revival-OLD-CANDIDATE.log`):
- `PanelSession.reply_target` stayed 5005 after the typed clarification;
- the later no-reply continuation became `state=preview`,
  `preview_tid=5005`, card `Замутить @u5005 на 1 час?`.

Observed on candidate `532b4c25` (`probe_describe_unresolved_revival-CANDIDATE.log`):
- panel pointer is cleared, durable old target is gone, the later continuation
  asks for the participant (`state=collecting`, `preview_tid=None`).

For a new typed `target_source_unavailable` target
(`probe_describe_typed_revival-*.log`): prior candidate kept old 5005 in panel
and durable params alongside the new pending username; candidate drops old
5005 and keeps only the honest pending `@net_takogo` source-unavailable wait,
which still asks «не удалось проверить» on the next term-only turn.

The source-unavailable pending identity is not dropped: `_clarify` keeps only
a typed `target_resolution == "source_unavailable"` candidate (username /
mention / label / status), and the direct intake regression
`test_source_unavailable_survives_reply_to_bot_question` passes with the honest
`reply_is_current_card=True` transport fact.

## Regression tests (fail on base/prior candidate, pass on candidate)

Run on pristine base extraction and on candidate:

- `test_describe_continuation_ordinary_bot_with_saved_human_not_restored`
- `test_relation_continue_ordinary_bot_does_not_revive_saved_human`
- `test_typed_target_clarification_clears_panel_pointer_and_does_not_revive`

Controls that pass on both base and candidate:

- `test_describe_continuation_current_card_keeps_actual_established_target`
- `test_duration_edit_on_current_card_keeps_actual_established_target`
- `test_current_card_target_edit_with_saved_human_clarifies`
- `test_new_request_ordinary_bot_without_human_clarifies_not_refuses`
- `test_old_confirm_after_own_bot_refusal_is_stale_and_other_buyer_isolated`
