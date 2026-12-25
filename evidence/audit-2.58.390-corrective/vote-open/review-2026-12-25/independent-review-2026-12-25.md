# Independent review — AUDIT-390-VOTE-OPEN (2026-12-25)

Task: `AUDIT-390-VOTE-OPEN` (P0, owner audit 2026-12-25 §2 public vote opening;
owner amendment 2026-12-24). Reviewed candidate (frozen):
`35369f11c8bad09a80118b03c1b72f1d970a6538` (product/tests
`5c5ef1a2ea735964ffa4274313dd9a561b1122bd` + evidence; base `1ceaeb57a`,
production 2.58.390 release evidence `69676d2b`, product bad649365).

Reviewer verdict: **READY_TO_SHIP**, no blocking findings. Independent
non-authoring executor checks retained under `checks/` (focused 359 passed,
simulator 42 passed, new 6 passed; baseline failures reproduced on base;
independent new scenario topic 42 / initiator 555 / target 202 / permanent mute
with approve/reject/failure/lost-reply; scope, code, observer, payment and
threshold checks).

Confirmed: initiator from trusted intent/order identity in the existing public
terms block (no duplicate notification); source `message_thread_id` propagates
through intake/order/intent/poll/terms/owner-confirmation/result including
lost-reply fallback in the same topic; natural participant message without
`/shop` or reply works; observer without personal window sees initiator, goal
and action via poll question, votes and honest actual outcome (executed /
rejected / failed; including refusal and execution failure); personal buttons
and payment stay with initiator (invoice in initiator DM), DM retained as
technical reserve; optional model remark disabled (`outcome_notifier=None`);
personality vote and owner-confirmation preserved (initiator added to same
block only when present). Protected prompts/Personality/Style/Expression/
config/tariffs/PERMsoc/AGENTS.md untouched. Test/simulator changes only add
topic/reply capture and new E2E scenarios; no weakened assertions.

Visual review passed for scope «Telegram group public vote opening, terms, and
result messages»: rendered public terms contain initiator, poll question shows
goal/action, results are honest, personal controls/payment not leaked;
`Инициатор`/`Покупатель` duplication and `Имя (#id)` format are pre-existing
formatter elements; public cancel button is ACL-restricted. Live Telegram
client rendering and real Stars were not checked; owner-mode formatter/call-
site path covered, finite timed-mute shorter than poll/remaining grant fails
honestly outside changed paths (nonblocking).
