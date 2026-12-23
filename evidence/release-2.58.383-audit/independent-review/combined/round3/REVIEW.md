# Combined audit round 3 — B2 targeted recheck

## Verdict

**FAIL — engineering release readiness for candidate `feature/audit-shop-addressee-unmute-2026-12-23` HEAD `14809fa67665a7f7843c8d552beffc8c7db2e143` (code `14809fa67`).**

The round-2 complete-roster historical bypass is fixed for left/banned/absent candidates, but a new/existing bypass remains for **current-member candidates on an incomplete roster when any active obligation exists**: `_materialize_target` resolves them via the active-obligation path instead of returning the required confirmation. This violates the explicit recheck rule "current member complete roster -> resolved, incomplete -> confirm".

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c`, branch `feature/audit-shop-addressee-unmute-2026-12-23`, HEAD `14809fa67665a7f7843c8d552beffc8c7db2e143`, tree `e7c7c6fbf1d4797da41bf74f0e4df2fdcb3bbbf1`, `HEAD == origin/...`, clean;
- base production 2.58.381 `ef156bd5c` and previous `ec98b0a1c` are ancestors;
- READ-ONLY; no product edits/deploy/paid/secrets.

## Remaining blocker

### B2 residual — current member on incomplete roster resolves when an active obligation exists

Source: TZ2 §3.2 (incomplete roster must ask/confirm; active-obligation exception is for absent/left/historical targets after exit) and the explicit round-3 requirement "current member complete roster -> resolved, incomplete -> confirm".
Location: `services/shop_moderation_intent.py::_materialize_target` (~2265–2288):
```python
current_member = candidate_status in (
    "member", "administrator", "creator", "restricted")
roster_complete = bool(getattr(roster, "identity_complete", False))
historical_active = False
if exact and bool(allow_absent or allow_banned) and (
        not current_member or not roster_complete):
    historical_active = await _historical_active_obligation(int(match.user_id))
if exact and ((current_member and roster_complete) or historical_active):
    return replace(... target_resolution="resolved")
```
For a current member on an incomplete roster, `not roster_complete` is true, so `historical_active` is queried; if a real active obligation for the same ID/chat/capability exists (e.g. active ban + unban, or active mute + unmute), `historical_active=True` bypasses the `current_member and roster_complete` requirement and returns `resolved` instead of confirmation.

Independent probe (`independent_probe_r3.log` / `independent_probe_r3.py`):
- `membership_status='member'`, `identity_complete=False`, no obligation → `ambiguous` (correct);
- same incomplete member roster, after inserting active `ban` directive for user 5005 → `unban` resolve returns `target_user_id=5005, resolution="resolved"` (should be `ambiguous`/confirm);
- same incomplete member roster, active `mute` directive → `unmute` resolve returns `resolved` (should be confirm);
- complete current member roster (`identity_complete=True`) → `resolved` (correct);
- historical left/banned complete or incomplete without obligation → `ambiguous`; with exact active obligation → `resolved`; wrong capability/chat/expired/stopped/paused/completed/wrong-ID → `ambiguous` (round-2 residual fixed and verified);
- conflicting historical IDs → `ambiguous`.
Candidate's new parametrized test covers present current member **without** obligation only; it does not cover present/incomplete + active obligation, so it misses this path.

Required property: for `current_member` candidates resolution must require `roster_complete` and must not use `historical_active` to bypass incomplete-roster confirmation; active obligation exception should apply only to non-current/absent/left/banned candidates. Incomplete current-member cases must return `ambiguous`/confirm regardless of obligation state.

## Verified fixes / preserved scope

- **Round-2 historical B2 fix:** complete and incomplete rosters behave identically for left/banned/absent candidates—no obligation/DB absent explains ambiguous; wrong capability/chat/action/expired/inactive/wrong user/stopped/paused/completed are ambiguous; exact active obligation resolves.
- **Old red test** `test_systemic_moderation_membership_01::test_natural_unban_preview_for_absent_target_with_active_obligation` passes; active obligation positive/negative new tests pass.
- **B1/B3/universal/UI preservation:** `test_audit_combined_round1_fixes_2026_12_23.py`, `test_chat_links_ui_e2e.py` and old unban test: **20 passed** (`new_and_ui_tests.log`); synchronized old addressee/moderation/shop suites: **260 passed** (`old_suites.log`). Code diff since `ec98b0a1c` touches only `shop_moderation_intent.py`, its regression test and evidence README; B1/B3/universal implementation unchanged.
- Branch clean/pushed; base ancestor; `node --check web/app.js` OK; `py_compile` changed files OK; `git diff --check` clean; no new prompt/settings/PERMsoc changes in this fix; TZ1/TZ2/addendum preserved.

## Residual / live notes

- Live Telegram/Stars/paid generation/real product LLM and live TMA client remain unexecuted; this targeted recheck does not reopen them.
- Fix current-member/incomplete-roster active-obligation gate before release acceptance.

## Raw logs

- `independent_probe_r3.log` (+ `independent_probe_r3.py`) — B2 matrix including current-member/incomplete active-obligation bypass.
- `new_and_ui_tests.log`, `old_suites.log` — preserved regression/UI/old-test runs.
