# Independent Reviewer — AUDIT-390-DIRECTIVE-TOPIC round 2

**Verdict: APPROVED / READY_TO_SHIP**

- Product/tests candidate: `325ad1d1f0834e1069b1f863e293c82850e29973`
- Reviewed HEAD (product/tests + evidence): `77d5ae28dbe0bb2f286a0310dadb7faaec27e7b8`
- Branch: `audit-390-directive-topic`
- Previous independent review: `NEEDS_FIXES` on `5f64b60f8` (product/tests `fccd3a4e3`): trusted forum topic was lost on the active Action Router tool entry `shop_service_request` (adapter/thread-id path), so `topic_scope=current` lost the topic and an omitted `topic_scope` could expand the directive to the whole chat.
- Snapshot reviewed: `evidence/review-source-inputs-audit390-directive-topic/` (round2.diff, product_test.diff, changed_files, evidence-directive-topic, owner-audit, round1-checks).
- Reviewer session: `ses_d2a556903ffeRQ0Y7nQDs4befN` (read-only independent Reviewer; no product edits).

## Confirmed

- `round2.diff` covers only trusted-topic propagation: `services/tool_router.py`,
  `services/direct_chat_service.py`, `services/universal_capabilities.py`,
  `services/action_continuations.py`, the focused test and evidence. No protected
  prompts/personality/Style/Expression/tariffs/PERMsoc/ACL paths changed.
- `ToolContext` carries normalized `forum_topic_id` (positive int only; raw
  `message_thread_id` remains separate). `DirectChatService` fills it through the
  existing `handlers.shop_panel.thread_scope_of` in the main tool context and image
  pre-gate. `_ToolMessageAdapter` explicitly sets `_shop_source_thread_id` from the
  trusted topic/None for same-chat (and `link_topic_id` for cross-chat).
  `shop_service_request` passes the trusted topic into adapter and
  `action_continuations`; continuations persist/restore `forum_topic_id` (schema/
  migration placeholders verified), and resume does not overwrite it.
- Result: `current` in forum topic 10 gives `session.thread_id=10` and trigger
  `thread_id=10`; omitted topic and ungrounded `other/77` produce topic
  clarification before order/invoice; non-forum reply with raw thread_id=10 is not
  treated as a topic; explicit `chat` is not narrowed; trigger/every_n count only
  events in scope (duplicates/foreign authors/outside topic/restart do not advance).
- Round2 tests exercise the real `ToolRouter.dispatch("shop_service_request")` path
  and real SQLite directive create/notify flow; pre/post evidence reproduces the old
  failure and the fixed behavior. Round1 evidence for unchanged paths remains valid.
- Visual scope `Telegram shop directive topic clarification message`: clarification
  text is unchanged in round2 ("Уточни, к какой теме чата относится поручение: в эту
  тему (№10), во весь чат или в другую тему — напиши её номер." + "Ответь обычным
  сообщением."). Round1 rendered panel card evidence (HTML/buttons/
  awaiting_clarification, zero orders/invoices, no payment) applies; round2 tests
  additionally verify `№10` appears in the Action Router card. Technical enums/IDs
  are not shown; meaning and next step are clear. Live Telegram client rendering is
  not claimed.

## Limitations / nonblocking

- Round2 test runs were provided by Builder/evidence; this read-only Reviewer did
  not independently execute pytest or live Telegram/LLM; verification is based on
  source, diff, tests and saved pre/post artifacts. Production deployment and live
  Telegram verification are separate.
- Clarification card retains existing catalog estimate "Стоимость: 50 ★"
  (prepay-clarify design); no order/invoice/charge is created. Nonblocking semantic
  detail unless owner interprets "до цены" as hiding the estimate itself.
- No new LLM calls, phrase heuristics, artificial limits, prompt/personality/tariff
  changes or weakened tests; Law 01/03/§0 preserved.
