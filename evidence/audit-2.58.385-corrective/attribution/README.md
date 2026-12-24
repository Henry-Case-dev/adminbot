# Audit 2.58.385 P0 — attribution (A1, A2, E1, E3)

**Branch:** `feature/audit-385-p0-attribution`
**Base production:** 2.58.385 `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
**Scope:** unified confirmation of event-author role and topic before plan
save / price offer / activation; thread scope bound through matching and
execution; role-scoped clarification; no example-specific phrase/name matching.

## Inputs and observed failures before fix (base 4ca7ea6f)

Probe roster: full roster `@member_1` = 101, `@member_2` = 102; chat one;
thread 10; photo asset; request
«Бот, на каждое пятое сообщение @member_1 в этой теме отвечай этим фото до
отмены»; trigger `event=message` (source message), `every_n=5`,
`indefinite=true`; step delivers the same asset with
`reply_to={"$ref": "event.message_id"}`. Only the scheduler decision varied.

| Scheduler/model decision | Observed before fix | Observed after fix |
|---|---|---|
| `author_mention="@member_1"` | accepted 101, positive check | accepted 101; `event=message`, `every_n=5`, `indefinite=true`, same media + reply ref preserved |
| only `trigger.user_id=102`, no author (with and without reply source 102) | accepted 102 despite named 101 | clarification `event_author`; options include 101, not 102; no plan/charge |
| author and ID fields omitted | plan accepted with no member restriction | restriction recovered from verified named roster person 101 |
| `author=reply`, source photo/reply from 102 | accepted 102 instead of named 101 | clarification `event_author`; no 102 |
| valid author + `trigger.thread_id=10` | `thread_id` dropped; matching message from thread 77 returned True | `thread_id=10` preserved; matches thread 10, rejects threads 77/None and foreign user 102 |

Additional pre-fix probe findings:
- `_resolve_addressee` scanned the whole request even when the plan named no
  recipient role, so a named event author was also auto-assigned as the
  delivery addressee in some cases (role conflation).
- Panel confirmation reconstructed a cached clarification without its
  `options`, so an event-author question could not show the candidate buttons.
- Author clarification used the common `addressee` parameter and the single
  `task_addressee_user_id` field; choosing a person for one role could populate
  the other role.

## Root cause and general fix

1. **`services/shop_task_plan.py`**
   - Author role is resolved for every event trigger (not only when an
     `author*` key exists), from the user's verbatim request + verified roster
     and explicit role fields. Model-supplied raw ids/refs are never identity
     proof by membership alone.
   - Verified named identities in the request are scanned through the shared
     `addressee_resolution` matcher without matching ordinary words to
     username transliterations/components; explicit `@username` requires exact
     login.
   - Omitted author: a sole named author (not already owned by the recipient
     role) is recovered; a sole identity named only as recipient is not copied
     into the author role; multiple named candidates ask with both options;
     when no concrete identity is named the legitimate whole-chat scope stays.
   - Scheduler `trigger.user_id`, `author=buyer/all/reply`, numeric author and
     `author_mention`/ref are checked against the grounded named author;
     conflict returns a role-scoped clarification instead of silently choosing.
   - `trigger.thread_id` is an explicit formal event field (positive int) in
     the planner schema guidance (per-call `PLAN_SCOPE_GUIDANCE`, registered
     `SHOP_TASK_PLAN_SYSTEM_PROMPT` untouched) and survives `validate_plan`.
   - `_resolve_addressee` never copies the confirmed event author into the
     recipient role; when the model omitted the recipient role but the current
     request names another concrete participant, that role is recovered (or
     clarified when several remain) instead of being silently dropped. Roles
     stay independent.
   - New server-verified `selected_author_user_id` is passed separately from
     `selected_addressee_user_id`; selecting one role never writes the other.
   - Saved role selections are bound to the current request text edition:
     panel edit/content-edit/new-description transitions clear them, and
     `validate_plan` discards a stale selection that contradicts participants
     explicitly named in the current text. Multiple explicitly named author
     candidates require clarification even when the model supplies one of
     them; a named recipient is never grounded as the event author from a
     raw `trigger.user_id`.
2. **`services/managed_directives.py`**
   - `_validate_event_fields` preserves `thread_id` (positive integer) in the
     durable trigger.
   - `event_matches` compares `thread_id` together with user/chat/message, so
     foreign topics never consume `every_n` or schedule execution.
   - Existing ingress (`direct_chat`/`event_ingress`) already carried
     `thread_id`; occurrence content/projection already persisted it; delivery
     already used `_event_thread_id(ctx)`. The missing end-to-end contract was
     trigger validation/matching, now fixed generally.
3. **Clarification seam**
   - `EVENT_AUTHOR_PARAMETER = "event_author"` added to closed clarification
     parameters; panel renders option buttons for it, stores the verified
     choice in separate persisted `task_author_user_id`
     (`services/shop_panel_store.py`), and passes it separately through
     `ShopPaymentService.compile_task_plan` → `TaskPlanRequest` →
     `compile_plan_outcome`.
   - `handlers/shop_panel.py` preserves clarification options when re-asking a
     cached question at confirmation and keeps recipient/author choices
     separate.

## Files changed

- `services/shop_task_plan.py`
- `services/managed_directives.py`
- `services/shop_service.py`
- `services/shop_panel.py`
- `services/shop_panel_store.py`
- `handlers/shop_panel.py`
- `tests/test_audit_385_p0_attribution_2026_12_23.py` (new)
- `evidence/audit-2.58.385-corrective/attribution/README.md` (this file)

No owner prompts/personality/Style/settings/PERMsoc/prices/rights changed; no
deploy/version/production edits.

## Verification (this branch)

```text
/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_audit_385_p0_attribution_2026_12_23.py \
  tests/test_audit_directives_addendum_2026_12_23.py \
  tests/test_shop_universal_media_events_01.py \
  tests/test_shop_prepay_clarify_2026_12_04.py \
  tests/test_shop_web_prepay_clarify_2026_12_04.py \
  tests/test_shop_task_plan_contract_2026_12_12.py \
  tests/test_shop_agentic_execution.py \
  tests/test_shop_private_windows_2026_12_23.py \
  tests/test_shop_panel.py \
  tests/test_shop_media_events_review_fixes.py \
  tests/test_shop_task_root_fix_r6.py \
  tests/test_shop_task_schedule_provenance_r7.py \
  tests/test_shop_task_event_context_01.py \
  tests/test_managed_directives.py \
  tests/test_shop_universal_params_integration_01.py
```
**Result: 339 passed** (including 10 new P0 tests: two independent
participant/login/thread/media datasets; compiler via `compile_plan_outcome`
with foreign photo/reply; whole-chat preservation and ambiguous roles; role
choice independence; durable SQLite thread scope + cadence; real panel
preview→confirm clarification→button selection→charge path; panel role-button
isolation; SQLite panel store persistence of both role choices).

`compileall` on changed modules/tests and `git diff --check`: OK.

Pre-existing baseline note: `tests/test_shop_task_root_fix_r5.py::test_event_author_is_independent_from_addressee`
already failed on untouched base 4ca7ea6f before this change (roster-less
numeric addressee without typed text returns clarification); not caused by
this work and not altered.

## Why prior acceptance 2.58.383 (round1–4) missed these defects

- `test_audit_directives_addendum_2026_12_23.py::test_task_author_requires_grounded_identity_not_model_ref_order_or_all`
  called `validate_plan` only with explicit `author` values (`p1/p2/all`) and a
  shared ambiguous name; it never tested omitted author/ID, raw
  `trigger.user_id` conflicting with a named person, `author=reply` conflicting
  with a foreign photo/reply author, or `thread_id` preservation/matching.
- `test_indefinite_event_plan_survives_validation_and_persistence` used
  `roster=None`, a direct `user_id`, and a request with no named person, so the
  membership-only acceptance path passed and no role evidence was required.
- `test_planner_event_author_resolves_roster_ref_and_rejects_invented` always
  supplied an explicit `author_mention`, with no thread scope or omitted-role
  case.
- Combined independent review rounds 1–4 focused on chat-links, durable
  ingress, active-obligation/historical unban and universal search→chart
  evidence; no independent probe replayed the compiler→scheduler role matrix or
  thread matching. The release log label “E1–E3 closure = 5 passed” is
  `tests/test_audit_r06_closure_2026_12_23.py` (R06 personality closure), not
  the owner-audit event-role/thread item. No real user entry path through
  `compile_plan_outcome`/panel confirmation with a photo reply source was
  exercised.

## Adjacent paths checked

- **Direct and ingress event payloads** (`handlers/direct_chat.py`,
  `services/event_ingress.py`) already pass `user_id` and `thread_id`; event
  content/projection already persists `thread_id` and executor delivery/tool
  context already uses `_event_thread_id`. Fixing trigger validation/matching
  covers the shared event-directive path for both entry points.
- **Recipient role conflation** (`_resolve_addressee`) was fixed generally:
  the confirmed author is never auto-assigned as recipient, another named
  participant is recovered/clarified when the recipient role is omitted, and
  recipient and author choices remain separately persisted.
- **Panel clarification re-ask** now retains stored options, so role selection
  remains actionable at confirmation.
- **Residual adjacent gap:** legacy/direct `ShopPaymentService._task_target`
  fallback compile and web `_prepare_task_plan` still call
  `compile_task_plan` without a Telegram reply/thread/selected-role context
  (web has no panel buttons). They still pass through the same unified
  `validate_plan`, so they cannot silently accept a conflicting scheduler
  identity; absent context can only ask for clarification rather than guess.
  Not expanded here to keep scope bounded.

## Residual / not claimed

- No real Telegram, Stars, live model, or production deployment was run; the
  panel path uses real handlers/session store/compiler with controlled
  scheduler output and verified roster, and the event path uses real SQLite
  directive storage + `notify_event`. Live product-model behavior remains
  unverified, as in the prior release.


## Independent review corrections (2026-12-24)

Review found four shared-mechanism defects; fixed without adding phrase/name
fitting:

1. **Stale persisted role selection after edit/reopen.** Panel edit,
   content-edit and awaiting-description transitions discard
   `task_author_user_id`/`task_addressee_user_id`; `validate_plan` also
   discards a saved author/addressee choice that contradicts participants
   explicitly named in the current request text (e.g. text edited to
   `@member_2` no longer resolves to old author 101; it recovers 102). The
   previous test that locked the stale override was corrected.
2. **Several named author candidates with one model-supplied author.** Both
   `trigger.user_id` and `author_mention`/numeric/plain author paths now
   require clarification (`event_author` with both options) when multiple
   participants are explicitly named for the author role.
3. **Recipient-as-author leakage.** A raw model `trigger.user_id` equal to the
   named recipient is no longer grounded as event author; it returns
   `event_author` clarification. User clarification-button selection remains
   accepted for the chosen role only.
4. **Omitted recipient silently dropped.** With the author confirmed (or after
   role clarification), another explicitly named participant is recovered as
   recipient; several others produce an `addressee` clarification; a sole
   named author never becomes recipient and broad/group tasks keep no
   recipient restriction.

Focused verification with `/home/node/.venvs/adminbot/bin/python`:

```
pytest -q tests/test_audit_385_p0_attribution_2026_12_23.py \
  tests/test_shop_task_plan_contract_2026_12_12.py \
  tests/test_audit_addressee_unmute_shop_2026_12_23.py \
  tests/test_shop_panel.py
```

Result: **111 passed**. New/updated tests cover stale selection invalidation,
natural panel preview→clarification→button→edit→new description→confirm,
multiple named author candidates, recipient/author role conflict, omitted
recipient recovery/clarification, and sole-author broad scope preservation.
Environment note: `pymorphy3`/`cyrtranslit` were installed into the project
venv from project requirements to run the morphology-dependent tests.


## Second review correction (2026-12-24)

The recipient→author leak also occurred through the recommended
`trigger.author_mention` field when the recipient was the only named identity:
`named_author_ids` became empty after excluding `target_id`, so a grounded
`@recipient` mention (and consistent `author_ref`, numeric/plain author
variants) was accepted as the event author.

Fixed centrally in `_resolve_trigger_author` with one role guard applied to
mention, numeric, ref-only and plain paths: a model-supplied author id equal
to `target_id` or outside the confirmed named-author set (when the current
request names participants) returns an author clarification/conflict; the
legitimate broad scope and explicit user button selection
(`selected_author_user_id`) are preserved. Added a regression matrix on the
independent pair `@lin_qa`=501 / `@max_ops`=777 covering `author_mention`
with/without `@`, `author_ref`, numeric, plain and raw `user_id`, plus valid
split-role and explicit-button controls. Focused command above now reports
**111 passed**; `py_compile` and `git diff --check` remain clean.


## Third review correction (2026-12-24)

The previous guard over-rejected an existing contract: a direct current
`@username` author named in the request must stay authoritative when the
model's recipient declaration conflicts with the resolved request target
(e.g. `targets.addressed_ref` points at a different participant), or when the
recipient was explicitly chosen by the user (`selected_addressee_user_id`)
and the same sole participant is directly `@named` in the request.

`_resolve_trigger_author` now distinguishes a *declared* recipient identity
from the text-resolved target via `_declared_task_target_ids`. Recipient
ownership applies only when the model-declared target agrees with the
resolved target; a swapped/conflicting ref or id leaves the recipient role
unconfirmed, so direct `@username` author evidence is accepted. Model-only
recipient inference still rejects the recipient as event author across
`author_mention` (with/without `@`), `author_ref`, numeric, plain and raw
`user_id` paths, including `addressed_ref` pointing at the same recipient;
the explicit author button selection (`selected_author_user_id`) is
preserved. Added regression coverage on `@lin_qa`=501 / `@max_ops`=777 for
same-recipient ref refusal, swapped-ref direct-author acceptance and thread
scope; existing addendum and universal media-event tests cover the restored
contract.

Expanded focused verification with `/home/node/.venvs/adminbot/bin/python`:

```
pytest -q tests/test_audit_directives_addendum_2026_12_23.py \
  tests/test_audit_385_p0_attribution_2026_12_23.py \
  tests/test_shop_task_plan_contract_2026_12_12.py \
  tests/test_shop_panel.py \
  tests/test_shop_prepay_clarify_2026_12_04.py \
  tests/test_shop_universal_media_events_01.py \
  tests/test_audit_addressee_unmute_shop_2026_12_23.py \
  tests/test_shop_web_prepay_clarify_2026_12_04.py
```

Result: **185 passed**; `py_compile` and `git diff --check` clean.
