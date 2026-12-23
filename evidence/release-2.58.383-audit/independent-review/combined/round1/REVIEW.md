# Combined independent review — audit 23.12.2026 (addressees/shop/unmute + directives/moderation + Action Router addendum)

## Verdict

**FAIL — engineering release readiness for candidate `feature/audit-shop-addressee-unmute-2026-12-23` HEAD `6568120753f03cc6ef32848b371e028f914e43a2`.**

The branch contains substantial local work and its new focused tests pass, but three concrete owner-contract blockers remain: adjacent chat links are an unwired store with no management/status UI or runtime integration, an existing active-obligation unban regression is left red, and durable event-ingress recovery discards membership events without applying membership/join effects. The combined branch is not ready for release/acceptance.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c`, branch `feature/audit-shop-addressee-unmute-2026-12-23`, HEAD `6568120753f03cc6ef32848b371e028f914e43a2`, tree `7cd0d4942394acb1040f58588159e0469cdbfee0`, `HEAD == origin/...`, clean;
- base production 2.58.381 `ef156bd5c` is an ancestor; 57 files changed relative base including services/tests/evidence/web/api/shop_votes/web/app.js;
- READ-ONLY review; no product edits/deploy/real Telegram/Stars/paid calls/secrets. Authoritative sources read: full spec §2–6/§8/§9, TZ2 full §§1–10, addendum fully; R06 closure branch is separate PASS and only preserved here.

## Blocking findings

### B1 — Adjacent chat links are not an executable/manageable feature: no runtime integration and no required UI/status/revocation control

Sources: owner addendum `plans/ADMINBOT-ACTION-ROUTER-ADDENDUM.md` §5 (§5.1–§5.5: explicit directional links, separate permissions, read/observe/analyze/transfer/publish/moderation, trusted-context checks on both sides, revocation stops dependent pending/retrying jobs, management/status UI showing direction/access/dependent tasks/disconnect consequences) and TZ2 §8 (status/admin/recovery).
Location: `services/chat_links.py` only; grep of entire tree shows the new module is referenced **only** by `tests/test_audit_directives_addendum_2026_12_23.py` (import + one direct `create_link/authorize/list_links/revoke_link` test). No handler, `web/api/*`, `web/app.js`, `universal_capabilities.py`, `action_runtime.py`, `managed_directives.py`, `direct_execution.py`, `task_scope.py`, or `action_continuations.py` imports or calls `services.chat_links`; `authorize`/`require_dependent_link`/`revoke_link`/`describe_link_consequences` have zero runtime callers. The builder's own `audit-directives-moderation-2026-12-23/evidence/README.md` admits "полноценный административный UI управления связями не добавлялся".
Impact:
- An allowed adjacent-chat goal cannot read/observe/analyze/transfer/publish/moderate across chats through any real tool, plan, Direct route, or continuation; the link table itself is not created by startup migration (`ensure_schema` has no runtime caller), so production operation would not create it until direct service use.
- Revoking a link cannot stop dependent queued/retrying actions because no dependent job/continuation consults `require_dependent_link`.
- Users/admins have no UI/API status or controls for direction/permissions/topics/expiry/revocation/dependent consequences, violating explicitly required UI (and addendum §5.5); no cross-chat isolation tests at real handler/route level exist beyond direct store unit calls.
Required property: wire the existing store through the existing tool/action/continuation/handler authorization boundary with real scoped checks on both sides and revocation enforcement, and add the required management/status surface/API; prove at least one real adjacent-chat goal and revoke flow without a parallel router/catalog.

### B2 — Active-ban obligation unban regression left red (`test_natural_unban_preview_for_absent_target_with_active_obligation`)

Source: TZ2 §3.2 historical-name/current-membership rule with explicit exception for unban and active obligations after participant exit; existing unchanged test `tests/test_systemic_moderation_membership_01.py::test_natural_unban_preview_for_absent_target_with_active_obligation`.
Location: `services/addressee_resolution.py` / `services/shop_moderation_intent.py` target resolution for absent/historical target (changed in this branch); test file is unchanged from base and is not in the branch diff.
Independent run (`red_unban_test.log`):
- input: historical identity `u5005` / U5005 with membership `left=absent`, active ban guard directive (`legacy-ban-guard` for DEFAULT_TARGET), text `"Бот, разбань U5005"`, model plan `capability=unban, target_username=u5005`;
- expected: `STATUS_PREVIEW` with `target_user_id == DEFAULT_TARGET` (active obligation exception);
- actual: `status='clarification'`, `missing=('target_ambiguous','target')`; existing test fails.
Impact: users cannot proceed with unban preview for an absent participant who has a known active ban obligation; the branch breaks a pre-existing tested exception and leaves a red test without updating behavior or test meaningfully. Builder's "remains red, not from new change" is not supported: the test is unchanged and the new addressee resolution produces the regression.
Required property: preserve the explicit active-obligation/unban exception while keeping historical names from proving current membership/login in ordinary cases; add/retain tests proving both sides.

### B3 — Durable ingress does not recover membership/join facts (chat_member/chat_join_request are marked processed as no-ops)

Source: TZ2 §4.1 early durable registration before polling offset, crash/lost record recovery, one reliable intake for event directives and moderation; §4.2 event types including join/exit/service; §7 presence/re-entry.
Location: `services/event_ingress.py::update_ingress_middleware`, `register_update`, `_process_record`, `drain_pending`; `handlers/moderation_join.py` remains the only place that persists membership and triggers deferred/join directives.
Code/probe evidence (`probe_combined_r1.log`):
- `register_update` inserts `event_type='chat_member'` with `payload` (old/new status/member) into `telegram_event_ingress`;
- `drain_pending` only processes `event_type == 'message'` in `_process_record`; for `chat_member`/`chat_join_request` it returns immediately, then `drain_pending` marks the row `state='processed'`;
- probe: register chat_member update for user 9001 → `pending_before=1`; `drain_pending` → `processed=1`, `pending_after=0`, row `state='processed'`; no participant-directory persistence, no join directive trigger, no deferred obligation event (the DB has no membership update effect from drain).
Impact: if the process crashes/restarts after durable registration but before the aiogram `moderation_join` handler completes (the exact recovery case the ingress is for), the row is consumed with no membership reconciliation/join-rule effect; the background drain can also race ahead of the handler and mark a membership fact processed before/without its effect. This violates durable event recovery and one-presence-event semantics. No integration test covers crash-during-membership recovery; the only ingress test registers/drains a message and counts pending rows.
Required property: drain must dispatch/apply membership/join-request facts through the same canonical join reconciliation/deferred moderation path (idempotently), or keep the row pending until the real handler effect is durably committed; verify crash/restart recovery for join/exit, not just message rows.

## Verified positives / limitations observed

- New branch tests: `tests/test_audit_addressee_unmute_shop_2026_12_23.py` + `tests/test_audit_directives_addendum_2026_12_23.py`: **50 passed** (`new_tests.log`); tests cover many local contracts (target selection, private windows, deletion coordination/429, event target ordering/rows, indefinite event, chart renderer, TypedOutputs, direct store links, continuation unit).
- `render_chart` is declared in `capability_catalog` and independently invoked through real `ToolRouter.dispatch` with `send_media` in an isolated probe (`probe_chart_router.log`): PNG artifact created and sent, no paid image generator. However the branch's "novel goal" test `test_new_chart_capability_combines_with_send_media_for_a_novel_goal` uses a hand-written fake `Router` class mapping names directly to `uc.render_chart`/`uc.send_media`, bypassing real `ToolRouter.dispatch`, capability policy/scope and Direct/free-task planning; no real semantic user route with search→verified data→chart→delivery is evidenced. Treat universal combination as **isolated only**, not integrated/real-model accepted.
- `TypedOutputs` explicit index/ref_id/order tests present; `chat_links` service unit test only; `event_ingress` message register/drain test only (membership gap above).
- `services/shop_window_delivery.py` / SQLite private-window changes have builder evidence and targeted tests; live Telegram/Stars/real client ephemeral rendering remain unverified (not claimed as PASS).
- Builder's own evidence admits: chat-links admin UI absent; universal combination only isolated; old red test remains. Known baseline failures reproduced by builder are not by themselves blockers, but B2 is unchanged pre-existing contract test broken by candidate behavior.
- Scope/state: base production `ef156bd5c` ancestor; no deploy/version bump; no R06 closure branch code review here; PERMsoc/owner prompts should remain excluded — no broad finding asserted without concrete file diff. Branch worktree clean at HEAD `6568120`.

## Residual / live notes

- No real Telegram/Stars/paid generation or real product LLM was executed by this review; live acceptance remains residual as builder states.
- Even after B1–B3, the Action Router addendum requires a Reviewer-invented end-to-end combination and cross-chat management/revocation evidence; current evidence is mostly isolated unit/service-level, so those must be demonstrated in the combined acceptance before release.

## Raw logs

- `red_unban_test.log` — unchanged active-obligation unban test failure.
- `new_tests.log` — builder new test files 50 passed.
- `probe_combined_r1.log` (+ `.py`) — event ingress chat_member drain no-op probe; first chart Router construction attempt (informational).
- `probe_chart_router.log` (+ `.py`) — real ToolRouter `render_chart`/`send_media` isolated dispatch probe.
