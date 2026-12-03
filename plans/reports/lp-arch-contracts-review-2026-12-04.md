# Independent review — LP-ARCH contracts (delivery-shape, product-category, shop-reaction)

- **Verdict: NEEDS_FIXES.** The design is directionally right (model owns meaning, code owns execution), but contracts A/B/C/D/E contain concrete correctness and migration defects that would either silently disable multi-message delivery, monetise ordinary reminders against the owner directive, or delete the only guards for real checkout behaviour.
- **Reviewed candidate (design doc):** `plans/reports/lp-arch-contracts-2026-12-04.md` @ `7131d7045`.
- **Code base re-derived:** `f892c0358` (`release-2-58-305`, `2.58.305`). The current checkout HEAD (`7131d7045`) is a docs branch and is **not** a descendant of `f892c0358`; every code claim was re-derived with `git show f892c0358:<path>` / `git grep f892c0358`.
- **Method:** independent trace of the real runtime paths (L1 plan -> direct delivery; `try_natural_purchase`; `ToolRouter.dispatch` -> `authorize_action`/`action_grants`; managed directives; prompt registry), not trust in the doc's line references or in green tests. No product/test edits.

---

## 1. Grounding — APPROVED (with 2 non-blocking notes)

Every claimed seam exists as described:

| Claim | Verified |
| --- | --- |
| `L1Plan`, `normalize_l1_plan`, `_closed`, `_optional_positive_int`, `plan_delivery_is_semantic` | `services/direct_l1.py` 498, 738, 828, 854, 869, 983 |
| `DIRECT_L1_PLANNER_SYSTEM_PROMPT`, active revision SC12 | `services/chat_prompts.py` 1668-1746; schema fields `response_act/delivery_hint/capabilities_needed` present |
| Single production call site of `explicit_separate_messages` | `direct_chat_service.py:8297` only (repo-wide grep; all other refs are tests) |
| `separate` step field in managed directives | `managed_directives.py:969-970`, `:3434`, `_split_separate_messages` `:3030`, cap `MAX_DELIVER_MESSAGES=20`, `proxy.assert_live()` per send `:3444` |
| `ProductKey` / `NATURAL_PRODUCTS` | `shop_catalog.ProductKey` (personality/task/moderation/image_generation subset); `shop_natural_purchase.NATURAL_PRODUCTS` exactly those four |
| Per-call authorization | `ToolRouter.dispatch` -> `action_grants.verify_dispatch` -> `action_runtime.authorize_action` before the handler (`tool_router.py:2354-2388`) |
| `_f6_create_future_intent` -> `mca_intents` | `direct_chat_service.py:21098`; `mca_intents.INTENT_KINDS = {follow_up, answer_extension, topic_interest, open_dispute}` |
| Current reply-to-every-part behaviour | `direct_chat_service.py:11948-11950` passes the same `reply_to` to each recursive send |

**Non-blocking grounding notes (fix the wording, no blocker):**
- The doc lumps `classify_request` with `explicit_form_override`/`build_tool_plan` as "same class of defect". `classify_request` is already structural (word-branching removed, `response_extent.py:343-375`); the lexical items are `explicit_form_override` (`:593`, `_EXPLICIT_SHORT_RE/_EXPLICIT_LONG_RE`) and `build_tool_plan` (`:959`, `_MULTI_READ_RE/_TOOL_HINT_RE`). Keep the deferral, but describe the residual lexical mechanism accurately.
- Exact line references drift (`:689/759`, `:2094-2102`, `:6779/:9255`). The stated anchors are close but not exact; use symbol names in the claimed seam table, not line numbers.

---

## 2. Contract A (delivery shape) — NEEDS_FIXES

`delivery_shape`/`part_interval_ms`/`reply_to_part` is the right structural replacement: negation/contrast handling moves to the model (a negated request becomes `single`), and no phrase logic returns. But the execution contract has real defects.

### F1 (blocking) — A.3.6 `document` guard would permanently disable multi delivery
- **Expected:** media/document/rich/lore/deep-research ignore `delivery_shape` only when there is a real non-text artifact; a plain Writer answer with `delivery_shape=multi` still splits.
- **Actual:** `direct_chat_service.py:8260` sets `response_document = _rd.document_from_answer(answer)` **unconditionally**, and `:8294` passes `document=response_document`. `services/response_document.document_from_answer` never returns `None` (it always returns a `ResponseDocument`). Adding `and not document` to the guard at `:11943` (as A.3.6 proposes) makes the `separate` branch unreachable for every answer.
- **Impact:** multi-message delivery dies silently; the feature exists only in the prompt.
- **Correction:** define a real predicate (e.g. `delivery_hint == "media"` passed from `response_plan`, plus an actual file/media artifact flag), never key on the always-populated `ResponseDocument`. Add a test: plain `document` + `delivery_shape=multi` -> N sends. Note that `delivery_hint` is not currently passed to `_send_direct_answer`; A.2 must pass it.

### F2 (blocking) — A.4's "byte parity" is wrong for `separate`
- **Expected:** state the user-visible change when L1 is off/failed: an explicit "отправь отдельными сообщениями" request becomes **one** message, because the lexical fallback is removed and `plan_delivery_is_multi(None) == False`.
- **Actual:** A.4 frames the outage path as byte parity. That is true only for reply binding (`:8279-8288`), not for delivery shape. Today `explicit_separate_messages(query)` runs on the raw query independently of L1, so an explicit request still splits during a planner outage.
- **Impact:** a hidden behaviour change; regression analysis will miss it.
- **Correction:** state the change explicitly and add a test (L1 `None`/`source=fallback` + explicit request -> single). This is acceptable fail-closed, but it must be recorded, not called parity.

### F3 (blocking) — `_separate_answer_parts` line-list fallback is not the described primitive
- **Expected:** describe the real executor: blank-line split with cap 20 **and**, if that yields <2 parts, split non-empty lines when `2 <= lines <= 20` (`direct_chat_service.py:2492-2510`). Align the Writer instruction to it.
- **Actual:** A.3.1 describes it only as "пустая строка — граница, cap 20". The line-list fallback means a numbered/bulleted answer sent under `delivery_shape=multi` becomes one message per line, even if the Writer intended one message.
- **Impact:** message flood / UX surprise; Writer contract and executor predicate disagree.
- **Correction:** either restrict multi to blank-line boundaries (and have the Writer guarantee them), or update A.3.1 + the Writer instruction to say "parts = blank-line blocks; a pure line list is also split per line". Cover both with the existing executor test (`test_direct_answer_separates_line_items_when_explicitly_requested`) and a plan-driven e2e.

### F4 (blocking) — `part_interval_ms` 0..5000 is an arbitrary limit / silent clamp of a user bound
- **Expected:** every limit states a real basis, scope and predictable boundary (`AGENTS.md` limits taxonomy). A user-specified interval must not be silently truncated without basis.
- **Actual:** 5 s maximum. "Physical Telegram flood/rate" justifies a *maximum message rate*, not a 5 s *minimum spacing*; there is no such provider rule. A user asking "части с интервалом минута" is silently clamped to 5 s. Up to 20 parts x 5 s = 95 s inside one turn.
- **Impact:** violates the limits rule and can produce a very long turn.
- **Correction:** either drop `part_interval_ms` (not required by the owner directive, and not handled by the lexical detector it replaces) or give the cap a real basis (existing `settings.SUMMARY_CHUNK_DELAY` pacing, or an explicit owner/user bound), state silent-clamp behaviour, and cap total series duration. If kept, A.2 must pass `part_interval_ms`/`reply_to_part` from the caller (it currently only mentions `separate`).

**Approved part of A:** `delivery_shape` default `single`, `reply_to_part="first"` as default matching `send_chunked_reply`, and the fail-closed defaults are sound. The single production call site at `:8297` makes deletion low-risk.

---

## 3. Contract B (product category) — NEEDS_FIXES

`request_kind` + server-only price/authority is the right shape, and the per-call grant property is real for the tools that exist. But the enum does not separate "free task" from "managed service", and parts of the grounding are incorrect.

### F5 (blocking) — ordinary personal reminders are forced into `managed_service` (owner-directive conflict)
- **Expected:** ordinary personal reminders must not be turned into a paid/shop service. If no free reminder mechanism exists, that is a separate product decision, not something the contract may decide.
- **Actual (verified):**
  - No free user reminder exists. `_f6_create_future_intent` only creates `INTENT_KINDS = {follow_up, answer_extension, topic_interest, open_dispute}`; `activation_condition="time_due"` is a re-check window (`not_before = now + INITIATIVE_UNANSWERED_DELAY_SECONDS`), not a guaranteed reminder at 15:00.
  - A delayed/periodic user assignment is the shop `task` product: `shop_catalog.ProductKey.TASK` -> `shop_orders`/`ShopPaymentService` -> managed directive (`shop_task_plan` trigger at/interval/calendar). `detect_purchase`'s prompt already treats "продолжительное, отложенное или периодическое поручение" as `purchase=true`.
  - B.2 explicitly mandates: "просьба о пользовательском таймере/поручении — это `managed_service` ... модель обязана выбрать `managed_service`".
- **Impact:** the design cements monetisation of an ordinary reminder, contradicting the directive; "no free reminder" is honest, but resolving it *towards the paid product* is a product decision the owner has reserved.
- **Correction:** remove the mandate. Mark the bare personal-reminder case as an open product decision (blocked on owner), and have `request_kind` fall to `ordinary` with an honest "не могу поставить бесплатное напоминание" reply, or add an explicit free-reminder scope by owner decision. Do not silently reuse the shop `task` product.

### F6 (blocking) — B.4's `AUTH_MODERATION` ToolRouter example is not grounded
- **Expected:** B.4 cites the real per-call gate for the effect it names.
- **Actual:** `capability_registry.CAPABILITY_METADATA` has **no** entry with `auth_class=moderation`; only `deep_diagnostics` (`admin`) and `managed_directive` (`paid_directive`) are grant-relevant. `action_policy.AUTH_MODERATION` exists in the class table, but no capability maps to it. Moderation is executed by `shop_votes.KIND_MODERATION` + `action_grants.KIND_MODERATION` (vote lifecycle), not by a `ToolRouter` tool with `AUTH_MODERATION`.
- **Impact:** the example "забань Z -> AUTH_MODERATION -> REQUIRE_GRANT" describes a path that does not exist. `admin_action` as defined has no executable tool except `managed_directive`.
- **Correction:** cite the actual moderation gate (`shop_votes`/`action_grants.KIND_MODERATION`) and/or add the capability tagging as an explicit change. Define `admin_action` only over capabilities that exist, and say which. The general invariant ("an erroneous `ordinary` label still cannot open a protected effect") remains true via the shop vote/grant path and `managed_directive`; state it against the real mechanism.

### F10 (blocking) — no Direct-only / initiative guard for commerce
- **Expected:** `managed_service` may start only on an addressed Direct turn; an autonomous Initiative must never start checkout.
- **Actual:** Direct uses `_plan_direct_l1` (6692); Initiative uses `plan_initiative_decision` (21896/22010) over the same `L1Plan`. The doc's only guard is `source in ("llm","repair")`, which is also true for an initiative plan.
- **Impact:** if the post-plan branch is wired generically, an initiative could start a paid service.
- **Correction:** state the `request_kind=="managed_service"` branch lives in the Direct delivery path only; add a test that an initiative plan with `request_kind=managed_service` does not create a session/order.

**Approved part of B:** the invariant "model returns no price/amount/currency/order/grant/chat/user id" and "price/duration from `shop_catalog`/`PanelSession`" is correct and already matches `action_policy` (authority derived from `ctx`, not arguments). `deferred_self` -> `mca_intents` is correctly scoped to bot follow-ups.

---

## 4. Contract C (shop reaction prompt) — NEEDS_FIXES (control flow + data-check wording)

The registry/`compose_speech_system` approach and "no price from the model" are sound. Two corrections:

### F11 (blocking) — a handled service request must short-circuit the Writer
- **Expected:** when `request_kind=managed_service` is handled, the turn returns after the offer/preview; the normal Direct Writer must not also answer.
- **Actual:** the current hook returns `True` and `_mark_turn_text_replied` + `return` (`direct_chat_service.py:~5990`). B.5/C describe `execute_service_request(plan, message)` + `shop_service_reaction.compose_offer` but never state the equivalent `handled=True` short-circuit.
- **Impact:** double reply (shop offer + normal answer) or the Writer overwriting the offer.
- **Correction:** specify the short-circuit and a test (managed_service -> exactly one offer/preview, no Writer answer).

### F12 (non-blocking) — "вырезается" individual numbers risks broken speech
- Deterministic numeric validation against trusted `price_label`/`duration_options` is legitimate data validation (not a lexical intent detector). But "число вырезается" can produce ungrammatical text. Prefer: on mismatch, drop the numeric clause / regenerate / render the trusted price string separately. Do not cut individual tokens.

**Approved part of C:** `declare_prompt(block_id="shop.service_offer", ..., code_source=..., consumers=..., migration="factory", owner_lane="W-SHOP-01", speech=True)` matches the real `declare_prompt` signature (`prompt_registry.py:1238`). `compose_speech_system(..., base_prompt=..., profile=PROFILE_SPEECH_PLAIN, include_speech_base=True)` matches the composer. Degradation to `_render_session_preview` without prose is honest.

---

## 5. Migration order P1..P7 — NEEDS_FIXES

Technically the phases do not break production mid-way (additive fields -> prompt -> executor -> delete lexical). But the plan deletes real behaviour guards and has an internal registry inconsistency.

### F7 (blocking) — P6 overstates "executor doesn't change"; `try_natural_purchase` orchestration must move
- **Actual:** `handlers/shop_panel.py:731 try_natural_purchase` contains more than `detect_purchase`: `_consume_pending_session` (pre-L1), `_natural_product`, `INTAKE_PRODUCTS`, `_resolve_natural_duration`, session creation, `_render_session_preview`/duration choice. `bot.py:799` injects this single hook into DirectChatService. Only `detect_purchase` is a second semantic contour; the orchestration is not.
- **Impact:** removing only `detect_purchase` leaves no post-L1 new-request path and breaks pending-session handling; or duplicates the orchestration.
- **Correction:** specify extracting the orchestration into `execute_service_request` (reuse, no duplication), split the pre-L1 "pending session only" hook from the post-L1 "new request" branch, and update `bot.py`/DI and the direct-hook tests (`test_direct_chat_hook_short_circuits_normal_generation`, `..._falls_through...`).

### F8 (blocking) — deleting `tests/test_shop_natural_purchase.py` removes the only guards for real behaviour
- **Actual:** that file covers order-on-confirm (`test_task_offer_replies_to_source_and_creates_order_on_confirm`), free task (`test_free_task_runs_without_invoice`), admin bypass, image-pack invoice, moderation intake, direct-hook short-circuit/fall-through, and pending session. `test_shop_release_258298.py` only covers draft/duration/expiry and **imports** `RoutedLLM`, `_effects`, `detection_json` from the file the doc deletes.
- **Impact:** real checkout/effect behaviours become unguarded and the import breaks.
- **Correction:** move the shared helpers; rewrite the behavioural tests against the new structural entry point (`execute_service_request` / `delivery_shape` / `request_kind`); do not delete wholesale.

### F9 (blocking) — B.1 references `shop_natural_purchase.NATURAL_PRODUCTS` while P6 deletes the module
- **Actual:** B.1 says `service_id` is a subset of `shop_natural_purchase.NATURAL_PRODUCTS`; the tests section says delete `test_shop_natural_purchase.py` "вместе с модулем". If the module is deleted, the validation source for `service_id` disappears.
- **Correction:** move the natural-product set to `shop_catalog` (as a subset of `ProductKey`) and reference that in B.1, or keep the constant (delete only `detect_purchase`/`parse_detection`/`DetectedPurchase`). Make B.1 and D agree.

### F13 (non-blocking) — `plan_schema` label vs "no plan_version needed"
- `turn_types.plan_schema = "l1_plan_v2"` (`turn_types.py:54`) is asserted in `test_ur_turn_engine`. Clarify whether it versions the plan field set (then bump to v3 and update the test) or only the turn policy (no bump). The doc's "no plan-version bump" is acceptable only for the latter.

### F14 (non-blocking) — P2/P3/P4 in one release with no pre-deletion evidence
- Deleting the lexical safety net relies on the planner reliably emitting `delivery_shape=multi` (and `single` for negated requests). Add a minimal targeted check (representative positive/negated requests, prompt-level or live) recorded as evidence before P4. This is a bounded targeted acceptance step, not an exhaustive eval.

**Approved part of D:** no DB/schema change is in fact needed; `prompt_registry` revision + `prompt_migrations` ladder is the right versioning; keeping `managed_directives` separate-delivery and interval-grant tests, and rewriting the `:476` e2e to `plan.delivery_shape="multi"`, is correct. `test_prod_agentic_delivery_258302.py::_split_separate_messages` and `_separate_answer_parts` executor tests do exist and should stay.

---

## 6. Disguised lexical mechanisms / arbitrary limits — NEEDS_FIXES

- **No new semantic phrase logic** in A/B/C: `delivery_shape`/`request_kind`/`service_id` are closed enums with deterministic validation; `action_policy` is per-call; no phrase table is proposed. This satisfies "semantics-model / execution-code".
- **F4** is the one arbitrary limit: `part_interval_ms` 0..5000 ms without a real basis, silently clamping a user-specified bound. Fix or drop (see F4). `MAX_DELIVER_MESSAGES=20` is an existing flood bound with a stated purpose; `description <= 4000` is tied to the Telegram message ceiling. Those are acceptable.
- **Residual lexical mechanism (honestly deferred, non-blocking):** `explicit_form_override` (`response_extent.py:593`) and `build_tool_plan` (`:959`) still use word regexes. The doc correctly defers them; it must not claim the codebase is otherwise free of lexical form/tool detection. `classify_request` is already structural.
- **C.3 numeric check** is data validation, not intent detection; allowed, but see F12 for the mutation rule.

---

## Findings summary

| ID | Severity | Item | Expected | Actual | Impact |
| --- | --- | --- | --- | --- | --- |
| F1 | Blocking | A.3.6 | media/document guard only for real artifacts | `document` always set; `not document` disables multi | multi delivery dead |
| F2 | Blocking | A.4 | state outage -> single change | calls it byte parity | hidden behaviour change |
| F3 | Blocking | A.3.1 | describe line-list fallback | doc says blank-line only | message flood / Writer mismatch |
| F4 | Blocking | A.1/A.3 | justified limit, no silent clamp | 5 s cap, no real basis | limits violation / 95 s turn |
| F5 | Blocking | B.2 | reminder not forced to paid service | mandates `managed_service` | contradicts owner directive |
| F6 | Blocking | B.4 | cite real moderation gate | `AUTH_MODERATION` unused by any capability | wrong grounding; `admin_action` empty |
| F7 | Blocking | B.5/P6 | extract/reuse orchestration + rewire | "executor doesn't change" | broken pending-session / no new path |
| F8 | Blocking | D | keep behavioural coverage | delete whole test file | real checkout/effect unguarded; import break |
| F9 | Blocking | B.1/P6 | surviving `service_id` registry | references deleted module | validation source disappears |
| F10 | Blocking | B.5 | Direct-only commerce | source guard admits initiative | autonomous checkout risk |
| F11 | Blocking | C | short-circuit Writer | not stated | double reply |
| F12 | Non-blocking | C.3 | safe numeric handling | cut numbers | broken grammar |
| F13 | Non-blocking | D | clarify `plan_schema` | ambiguous | implementer confusion |
| F14 | Non-blocking | D | pre-deletion check | one-release cutover | silent feature loss |

**Correct position on the reminder question (item 4):** "free reminder does not exist" is **true**; today a bare "напомни в 15:00" is either answered as text (no scheduling) or, if the semantic classifier triggers, offered as the shop `task` product. The doc is honest that no free mechanism exists, but it resolves the gap in the wrong direction by mandating `managed_service`. That turns an ordinary personal reminder into a shop/paid service, which conflicts with the owner directive. It must be left as a genuine product decision (blocked/owner), not encoded in the contract. The removal of lexical delivery-shape detection is **not** the cause of this and should proceed independently.

**Overall: NEEDS_FIXES.** Re-review the exact corrections to F1-F11 (F12-F14 optional but recommended); the rest of the design is sound and can proceed after the above are fixed.
---

# r2 verdict — re-review of a75b8ba38

- **Verdict: NEEDS_FIXES (2 residual blockers).** r2 genuinely fixes F1, F2, F3, F5, F7, F8, F9, F10, F11, F12, F13, F14 and the moderation half of F6. Two items are still *described* rather than *solved*: F4 (the "turn budget" is not a concrete existing variable) and F6's `managed_directive` claim (it is not a model-callable ToolRouter tool). The rest of the contract is sound and the migration order is executable once those two are corrected.
- **Re-verified against:** `f892c0358` (unchanged code base), via `git show f892c0358:<path>` / `git grep`.

## Solved and confirmed (no further action)

| ID | r2 claim | Independent check at f892c0358 |
| --- | --- | --- |
| F1 | media predicate = `delivery_hint=="media"` + `rich/lore/deep_research`; `document` explicitly excluded | `response_document.document_from_answer` always returns an object; `response_plan.delivery_hint` is already read at `direct_chat_service.py:8261-8263`, so passing it is feasible. A.3.6 is correct. |
| F2 | outage = one message, stated as a change, required test | Correct and now honest. The lexical detector did run independently of L1 at `:8297`. |
| F3 | part = blank-line block (`re.split(r"\n\s*\n")`, cap 20), else non-empty line list | `managed_directives._split_separate_messages` matches exactly (`re.split(r"\n\s*\n")`, drop empty, cap `MAX_DELIVER_MESSAGES`). `_separate_answer_parts` adds the line-list fallback `2..20`. A.3.1 now matches the executor. |
| F5 | reminder -> `ordinary` + honest refusal; no `managed_service`; no new enum member | Correct direction; `FUTURE_INTENT_KINDS = ("follow_up","open_dispute")` and `mca_intents.INTENT_KINDS` confirm `deferred_self` is bot follow-up only. Enum unchanged (5 values). |
| F6 (moderation half) | moderation via `shop_votes.KIND_MODERATION` + `action_grants.KIND_MODERATION` (SENSITIVE_SCOPE_KINDS); no capability with `auth_class="moderation"` | Confirmed: `CAPABILITY_METADATA` has no moderation entry; `action_grants.SENSITIVE_SCOPE_KINDS` includes `KIND_MODERATION`. Correct. |
| F7 | P6a extract `try_pending_session` + `execute_service_request`, no behaviour change; DI split | Correct: `try_natural_purchase` (`handlers/shop_panel.py:731`) contains `_consume_pending_session`, `_natural_product`, `INTAKE_PRODUCTS`, `_resolve_natural_duration`, session/preview. `bot.py:799` injects the single hook. |
| F8 | do not delete `test_shop_natural_purchase.py`; move helpers; rewrite behavioural tests | Correct: that file covers order-on-confirm, free task, admin bypass, image-pack, moderation intake, short-circuit; `test_shop_release_258298.py` imports `RoutedLLM/_effects/detection_json`. |
| F9 | `NATURAL_PRODUCTS` -> `shop_catalog` in P1, alias during transition | Feasible: `shop_catalog.ProductKey` already has the four keys; no `NATURAL_PRODUCTS` there yet. |
| F10 | `managed_service` Direct-only; initiative ignores it | Correct: Direct `_plan_direct_l1` (6692) and Initiative `plan_initiative_decision` (21896/22010) are separate entry points; a Direct-only branch with a test is executable. |
| F11 | `handled=True` -> `_mark_turn_text_replied` + return | Matches the existing hook return at `direct_chat_service.py:~5990`. |
| F12 | mismatch -> server preview, no token cutting | Correct resolution; `_render_session_preview` exists (`handlers/shop_panel.py:656/695/...`). |
| F13 | `plan_schema="l1_plan_v2"` is turn-policy, no bump | Correct: `turn_types.TurnPolicy.plan_schema` has no field-set semantics; additive optional fields do not change it. |
| F14 | P3.5 bounded 6-10 real-L1 requests before P4 | Bounded, categories not phrases, P4 blocked on evidence. Acceptable smoke check (see note N3). |

## Residual blockers

### R-F4 (blocking) — the "turn budget" boundary is still not a concrete existing variable
- **Expected:** the replacement for the 5 s clamp must be a named, real, single quantity with defined semantics, so the implementer does not invent a new arbitrary limit.
- **Actual:** r2 says "остаток бюджета текущего хода (конкретная переменная — существующий per-turn deadline/permit lifetime; новая константа не вводится)". At `f892c0358`:
  - the per-chat `permit` (`ChatConcurrencyPool.try_acquire`, `smartmodule_concurrency.py:136`) is a semaphore **slot with no TTL**; `timeout=` is the *wait* time to acquire, not a hold budget; `permit.release()` is manual (`direct_chat_service.py:6059/8449`). "permit lifetime" is not a time value.
  - `route.deadline_seconds` (`direct_chat_service.py:5050/8781/9166`, `turn_types.TurnPolicy`) is the **L1/model transport leg deadline**, not a total turn budget, and can be `None`.
  There is no total turn-deadline variable to compare `(parts-1)*interval` against.
- **Impact:** the implementer must either invent a limit (reintroducing the arbitrary-limit defect) or leave the boundary undefined. "Long intervals go durable" does not resolve the in-turn multi case.
- **Correction (pick one):**
  1. **Drop `part_interval_ms`** — it is not required by the owner directive and was not handled by the lexical detector it replaces. Multi = sequential sends; any interval/periodic request is a `request_kind` scheduling concern, not a delivery-shape field. This is the cleanest.
  2. If kept, name the exact existing variable and semantics. The only real operational bound is `limits.chat_lock_wait_seconds` (other messages of the chat wait up to that for the slot); state that the series must not hold the permit longer than that, with the exact comparison and a test. Do not call it "permit lifetime".

### R-F6 (blocking) — `managed_directive` is not a model-callable ToolRouter capability; B.4/B.2 still present it as one
- **Expected:** `admin_action`/grant paths described only over effects that can actually be dispatched.
- **Actual:** B.4 point 1 says "grant-классы есть только у `managed_directive` (`auth_class="paid_directive"` → `REQUIRE_GRANT`) ... Композитный план, включающий платную директиву, без grant-записи отклоняется на этом вызове [authorize_action]". B.2 `admin_action` lists `managed_directive (capability paid_directive)` as an executable effect. At `f892c0358`:
  - `CAPABILITY_TOOLS` (`direct_capabilities.py`) has **no** `managed_directive` tool;
  - `managed_directives.MANAGED_DIRECTIVE_CAPABILITY = "managed_directive"` is explicitly documented as **"not a model-callable tool; it is the server-side authority for this runtime"** (`managed_directives.py:219-221`);
  - `capability_of("managed_directive") == ""` → `auth_class=default` → `REQUIRE_NONE`, i.e. a hypothetical tool with that name would be **default-allow**, not grant-gated;
  - the real grant is checked inside the directive runtime (`_grant_problem`, `managed_action_gate`, `check_generation`), not in `authorize_action`.
  `deep_diagnostics` (`admin` → `REQUIRE_EXISTING_GATE`) is correctly stated.
- **Impact:** a composite "ordinary" plan cannot include a paid directive as a tool call, so B.4's example is not a real path; an implementer could add a `managed_directive` tool expecting `REQUIRE_GRANT` and get default allow. `admin_action` is effectively only the moderation-via-vote path today.
- **Correction:** state plainly that **no model-callable ToolRouter tool requires a grant today**; `managed_directive` is server-side authority checked by the directive executor; moderation is `shop_votes`/`action_grants.KIND_MODERATION`. Define `admin_action` as "moderation via vote/grant (and future tools explicitly tagged `moderation`/`paid_directive`)" — do not list `managed_directive` as an executable tool. If a `managed_directive` tool is intended later, add it to `CAPABILITY_TOOLS` with `managed_directive` and tag the capability, and say so as a change.

## Non-blocking notes

- **N1 (F5 honest refusal not grounded).** B.2 says a personal reminder gets an "honest answer that free reminders do not exist", but no signal tells the Writer that. `direct_capabilities.CAPABILITY_LABELS` has no reminder entry and there is no reminder capability. Without a canonical rule or a limitation signal the model may still promise "напомню". Add a one-line rule in the Direct canon (or a `CAPABILITY_LABELS`/`capabilities_needed` honest-limitation entry) and a targeted check. Does not reopen F5's core (no monetisation).
- **N2 (P3/P3.5 ordering).** The behaviour switch happens at P3 (`plan_delivery_shape` replaces the lexical call), while P3.5 evidence is described "before P4". Since P2/P3/P4 are one release, make explicit that P3.5 runs against the **P2 canon in a pre-release harness**, before the P2/P3/P4 release is cut. Otherwise the safety net is already gone at P3 before the evidence exists.
- **N3 (P3.5 scope).** 6-10 requests is a smoke check, not proof of model reliability; state that it records raw `delivery_shape`/`request_kind` outputs (not just pass/fail), that a single wrong negated case blocks P4, and that "outage" is a forced-failure case (it cannot be exercised "through real L1" by definition).
- **N4 (interval -> durable is another monetisation decision).** A1/A.2 route "long interval" to durable directives, which is the shop `task` product. If a delivery-shape/interval request is turned into a paid `task`, that is a product decision analogous to reminders and should be stated, not implied. Prefer dropping `part_interval_ms` (R-F4 option 1), which removes this ambiguity.

## Additional checks requested

- **New lexical heuristic?** No. `delivery_shape`/`request_kind`/`service_id` are closed enums with deterministic validation; no phrase table is added. `explicit_form_override`/`build_tool_plan` remain honestly deferred and labelled as residual lexical mechanisms; `classify_request` is correctly no longer called a defect. Good.
- **Arbitrary limit?** Only `part_interval_ms` (R-F4). `MAX_DELIVER_MESSAGES=20` is an existing anti-flood bound; `description <= 4000` is tied to the Telegram ceiling. P3.5's 6-10 is an evidence sample, not a product limit.
- **Migration executable mid-sequence?** Yes in principle: P1 is additive + alias; P2/P3/P4 are one release with the P3.5 pre-release gate (fix N2); P6a is behaviour-preserving, P6b/P6c/P6d each green; no DB schema change. With R-F4/R-F6 corrected, the order is executable.

**r2 conclusion:** F1, F2, F3, F5, F7, F8, F9, F10, F11, F12, F13, F14 and the moderation half of F6 are genuinely solved. R-F4 and R-F6 remain blockers (small, localized corrections). After those two edits, the contract can be APPROVED.
---

# Final verdict — r3 (e6b88e282): APPROVED

Narrow confirmation against `f892c0358`:

- **R-F4 — fixed.** `part_interval_ms` is absent from the schema (A.1 now only `delivery_shape` + `reply_to_part`), from the accessor (`plan_delivery_shape` returns `("single"|"multi", "first"|"each")`), from the call sites (`_send_direct_answer` kwargs are `delivery_hint` + `reply_to_part` only) and from the test list (D now says "части без паузы"); `delivery_shape_unfit` is gone. A.1/A.3.2 correctly state parts are sent back-to-back with pacing left to `send_chunked_reply`/`SUMMARY_CHUNK_DELAY`/`TelegramRetryAfter`. The residual mentions of `part_interval_ms` are only the r2 changelog and the explicit removal rationale.
- **R-F6 — fixed.** B.4 now states no model-callable tool requires a grant; `memory_read`/`external_read` -> `REQUIRE_NONE`, `paid_media` -> `REQUIRE_USER_TURN`, `deep_diagnostics` (`admin`) -> `REQUIRE_EXISTING_GATE`. It explicitly says `managed_directive` is not model-callable, is absent from `CAPABILITY_TOOLS`, `capability_of` returns `""` (default-allow, not a hole), and the real grant is checked in the directive runtime (`_grant_problem`/`managed_action_gate`). The quoted `capability_registry` text ("No canonical tool maps to it; ToolRouter never receives it from model arguments") exists at `capability_registry.py:1068`. Moderation is `shop_votes.KIND_MODERATION` + `action_grants.KIND_MODERATION`; `admin_action` is limited to that plus future explicitly tagged tools.
- **No regression.** Verified unchanged and correct: media predicate `delivery_hint=="media"` + `rich/lore/deep_research` with `document` excluded (A.3.6); outage -> single with the required test (A.4); part contract = blank-line block / line list, cap 20 (A.3.1, matches `_split_separate_messages`); reminders -> `ordinary`, no `managed_service`, no new enum member (B.2); P6a-d split with extract/no-behaviour-change and tests preserved (D); Direct-only `managed_service` with initiative test (B.5.4); `handled` -> `return` writer short-circuit (B.5.3, C.6); P3.5 bounded smoke (D). The changed anchor `_execute_loop` is real (`managed_directives.py:3340`, separate delivery at `:3434-3445`), so the r2->r3 edit did not regress the seam table.
- **N1/N2/N3 — accurate, no invented mechanism.** N1 grounds the reminder refusal in the factual absence of a reminder capability (same class as `REASON_NO_TOOL`; no phrase list). N2 places P3.5 on the P2 canon before the P2/P3/P4 release. N3 records raw `delivery_shape`/`request_kind` and blocks P4 on a wrong negated case. One non-blocking wording note: "outage" cannot be exercised "through real L1"; P3.5 should run it as a forced planner failure within the same evidence set. This is a test-execution detail, not a contract defect.

**Final: APPROVED.** The two residual blockers are correctly resolved and nothing else regressed. No lexical heuristic or arbitrary limit is introduced; the migration order (P1 -> P3 -> P3.5 pre-release smoke -> P4 -> P5 -> P6a-d -> P7) is executable without a broken intermediate production state.