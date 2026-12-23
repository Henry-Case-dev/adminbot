# Combined audit round 2 targeted recheck — round-1 blockers + universal evidence

## Verdict

**FAIL — engineering release readiness for candidate `feature/audit-shop-addressee-unmute-2026-12-23` HEAD `ec98b0a1c61b05734188bc01997a296443a570d4`.**

Round-1 B1 (chat links runtime/UI), B3 (durable membership ingress recovery), the old red unban test, and the real user-path search→fetch→chart→delivery evidence are independently verified fixed. One concrete B2 residual remains: a left/historical target in a roster marked `identity_complete=True` resolves for unban **without any active obligation**, bypassing the required active-obligation exception gate. Existing negative tests only use `identity_complete=False`.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c`, branch `feature/audit-shop-addressee-unmute-2026-12-23`, HEAD `ec98b0a1c61b05734188bc01997a296443a570d4`, tree `456a3cb8adfe23fe284f2c6fe4a756981128abf2`, `HEAD == origin/...`, clean;
- base production 2.58.381 `ef156bd5c` and previous `656812075` are ancestors;
- READ-ONLY; no product edits/deploy/real Telegram/Stars/paid/secrets.

## Remaining blocker

### B2 residual — complete-roster left/historical target bypasses active-obligation requirement

Source: TZ2 §3.2 ("historical names… do not confirm today's name/login/membership; active-obligation/after-exit unban exception"), TZ2 §7; candidate `services/shop_moderation_intent.py::_materialize_target` condition around lines 2260–2290:
```python
historical_active = False
if exact and bool(allow_absent or allow_banned):
    historical_active = await _historical_active_obligation(int(match.user_id))
if exact and (bool(getattr(roster, "identity_complete", False))
              or historical_active):
    return replace(..., target_user_id=..., target_resolution="resolved")
```
When `roster.identity_complete` is `True`, any exact left/absent/historical candidate is resolved even when `historical_active` is false (no active ban/mute obligation; wrong capability; wrong chat; expired/inactive). This is reachable in real runtime because `build_roster(... full_identity=True)` reads all canonical `list_tg_identity_chat_rows` including former/left rows and can set `identity_complete=True` from a completed sync state.

Independent probe (`probe_combined_r2.log` / `probe_combined_r2.py`):
- roster with candidate `user_id=5005, name="U5005", username="u5005", membership_status="left"`, `identity_complete=True`, parsed `capability=unban`, input `"Бот, разбань U5005"`, no active directive/obligation:
  - result `target_user_id=5005`, `target_resolution="resolved"` (no preview/confirmation, no active obligation);
- same roster with `identity_complete=False`:
  - result `target_user_id=None`, `target_resolution="ambiguous"`, candidates `((5005,'U5005','u5005'),)`.
The candidate's new negative tests (`test_historical_inactive_unban_requires_active_obligation` and `test_historical_unban_active_obligation_controls_negative_cases`) only construct `identity_complete=False`; they do not cover this bypass. A left candidate from a complete directory must still require the exact canonical active obligation (and reject inactive/expired/wrong-chat/wrong-capability/conflicting identities) regardless of `identity_complete`.

Required property: historical/absent candidates must not auto-resolve from `identity_complete` alone; only current members (or verified direct bindings) bypass historical confirmation, and unban/unmute/media-allow absent records require the exact active obligation check.

## Verified round-1 fixes and evidence (PASS)

### B1 chat_links end-to-end — PASS in independent probes + tests
- Runtime wiring: `services/chat_links.py` now has `TOOL_LINK_ACTIONS`, `LINKED_CHAT_OPERATIONS`, `authorize_tool_call`, `list_all_links`, `list_link_dependents`, `bot_is_member`, revocation cancels dependent `action_goal_continuations`; `ToolRouter.dispatch` enforces link boundary for foreign `target_chat_id`; `linked_chat` capability/handler and foreign-target handling in `send_message`/`send_media`/`shop_service_request` are registered via `capability_catalog`; `action_continuations.resume_for_target` rechecks links after restart.
- Independent probe (`probe_combined_r2.log`): created directional link `-1001→-1002` with topic 5, initiator 7, text/metadata, read/transfer/observe; real `ToolRouter.dispatch` allowed read and `send_message` only to target `-1002`; reverse direction, wrong initiator, wrong topic and unlinked `-1003` all rejected; revoke stopped the next call (`no_link`) with only prior send counted.
- `tests/test_audit_combined_round1_fixes_2026_12_23.py` (13 tests) passed: ToolRouter direction/scope/revocation, real Direct linked read/transfer/revoke, restart continuation cancellation, observe metadata no participant/text leak, management API both-admin/no leak, historical unban positive/negative, ingress chat_member/service/join/duplicate/failure recovery.
- API/UI: `web/api/chat_links.py` added under `/api/access` with TMA auth, both-chat admin checks, hidden inaccessible links, dependent tasks/consequences payload; `web/app.py` mounts router; `web/index.html`/`web/app.js` render access-hub panel with create/revoke/empty/status/overflow checks. `tests/test_chat_links_ui_e2e.py` 4 passed (Playwright local Chromium, route-stubbed API) including 1280/390/320, create/revoke, empty/error, no JS errors/overflow. Live real Telegram/TMA client remains residual.
- No auto-link; schema ensured at bot startup; no second router/catalog.

### B3 durable ingress membership — PASS
- `services/event_ingress.py` now handles service new/left members, `chat_member` and `chat_join_request`, persists canonical identity/membership, triggers same `moderation_deferred` join path with same timestamp keys, preserves retry state on storage/executor failures (`attempts`/`last_error`, row pending), and duplicate presence facts dedup.
- Independent probe (`probe_combined_r2.log`): register `chat_member` update 8111 (`left→member`, user 9001) → `pending_before=1`, `drain_pending` → `processed=1`, `pending_after=0`, row state `processed`, attempts 0, and `get_tg_membership(CHAT,9001)` = `status=member, is_member=1`.
- New failure/restart tests passed; existing M1 two obligations one presence count remained 2, duplicate replay leaves count 2.

### B2 old red test — PASS for base case
- `tests/test_systemic_moderation_membership_01.py::test_natural_unban_preview_for_absent_target_with_active_obligation` independently passed (included in 18-test run); unchanged red test restored for incomplete roster + active obligation. Remaining complete-roster bypass is B2 residual above.

### Universal real user-path evidence — PASS inspected + executed
- `test_real_user_path_search_fetch_chart_delivery_provenance` no longer uses a fake Router: real Dispatcher/DirectChatService → controlled L1/orchestrator responses → real `ToolRouter.dispatch` for `execute_web_search` → `fetch_article` → `render_chart` → `send_media` → simulated Telegram sender; it asserts source URL/value from fetched document, chart series point, artifact SHA/disk bytes, delivered message id/hash, and that changing fetched source value changes artifact/delivered bytes. Second goal reuses same `render_chart` for bar chart without new route/handler; no `generate_image`.
- Independent real ToolRouter probe (`probe_chart_router.log`) also confirmed generic catalog dispatch `render_chart`→`send_media` works; builder test asserts acceptance chain. Controlled model/search/fetch boundaries are appropriate isolated external boundaries; live model/Telegram remains residual.

### Tests / synchronization / scope
- `tests/test_audit_combined_round1_fixes_2026_12_23.py` + `tests/test_chat_links_ui_e2e.py` + old red test: **18 passed** (`new_fixes_and_ui_tests.log`).
- Synchronized old suites `test_systemic_moderation_membership_01` target + `test_addressee_resolution.py`, `test_moderation_natural_target_resolution.py`, `test_shop_moderation_intent.py`, `test_shop_moderation_intake.py`, `test_shop_private_windows_2026_12_23.py`: **261 passed** (`synchronized_old_suites.log`). Diff inspection: updates align intentionally changed contracts (conflicting reply/name asks; explicit `@username` authoritative over ignored unseen model mention; incomplete/stale roster clarification; typed handle; web expected_revision/question; stale observer text); tests retain no-order/no-charge/no-bypass assertions; no weakening found for changed contracts.
- Reported baseline failures verified as unrelated/pre-existing: `test_vmq_m1_episode_contract` / `test_vmq_mem_slice_b` fail in untouched modules (fake LLM TypeError/quota); `test_shop_universal_agency_01` fixture excludes `last_sync_at` and base `ef156bd5c::_sync_state_proves_complete` already required it; JS/R04 failures are pre-existing UI/browser environment assertions unrelated to chat-links additions (`baseline_checks.log`, `js_r04_checks.log`). Not claimed fixed.
- Branch clean/pushed; base ancestor; `node --check web/app.js` OK; `py_compile` changed modules OK; `git diff --check` clean. No owner prompts/settings/PERMsoc/UI regressions beyond intended chat_links UI; R06 closure separate PASS preserved; delivered P0/R04/R05B/R06/shop/selfdiag/VMQ unchanged by this branch except intended P0 audit changes already under review.

## Residual / live notes

- Live real Telegram/Stars/paid generation/real production LLM and real TMA client rendering were not executed; UI verified via local Chromium with route-stubbed API, and universal flow via real product graph with controlled model/search/fetch/Telegram boundaries.
- No deploy/version bump performed by reviewer or candidate. Fix B2 complete-roster/historical gate before release acceptance.

## Raw logs

- `probe_combined_r2.log` (+ `.py`) — independent B2 bypass, chat-link ToolRouter enforcement/revoke, ingress membership persistence probe.
- `new_fixes_and_ui_tests.log` — 18 new/UI/old-red tests.
- `synchronized_old_suites.log` — 261 synchronized old tests.
- `baseline_checks.log`, `js_r04_checks.log` — baseline failure checks.
