# 2.58.337 live diagnosis — current-state tool never executed

Sanitized, minimal. Canonical test chat `-1005778012842`; messages 1110/1112 only.
No secrets, no private history, no credentials.

## Turn 1110 (asked current votes/obligations)

- L1 decision (production journal):
  `L1_PLAN ... message_id=1110 ... capabilities=current_state | tools=get_current_state | input_chars=11654`
- Tool phase actually executed:
  `direct_turn_context ... message_id=1110 ... tool_rounds=1 tool_degraded=true tool_reason=partial
   tools=[{"tool":"execute_web_search","round":1,"status":"ok","out_chars":6319,...}]`
- Executor:
  `[direct-exec] simple chain done | chat=-1005778012842 | steps=2 | ok=1 | limitations=1 | metered=1`

So L1 selected `current_state`/`get_current_state`, but the deterministic `simple_tools`
derivation had no branch for it: `derive_simple_steps` produced no `get_current_state`
step (only an "unsupported/no derivation" source) and the required web search ran.
The Writer then correctly reported the status tool as unavailable. This is not a
model hallucination: the tool was never dispatched.

## Turn 1112 (asked target mute/ban/remaining)

- Row: `tg_message_id=1112, user_id=9191771888, reply_to_id=NULL`, text about `@LightNight34`.
- Journal: `ingestion_live ... message_id=1112` only; no `[direct] triggered`, no
  `L1_PLAN`, no `DIRECT_TRIGGER`, no bot reply. The message was not an addressed turn
  (no address/reply), so no turn was running or failed. It is not a current-state
  tool timeout.

## Cause / fix boundary

`services/direct_execution.derive_simple_steps` iterates `plan.capabilities_needed`
plus required caps. `current_state` had no derivation branch, unlike every other
executable capability, so the existing read-only tool was dropped by the deterministic
executor. Fix: one branch deriving the existing `get_current_state` tool step
(`scope=all`, plus `user_id` from the L1 plan's semantic `target_user_id`). No new
tool/store/router; no phrase logic.

## Verification

- RED on deployed `d34ffa56`: derivation/dispatch tests fail (no step, tool not called).
- GREEN after: focused `current_state` suite + direct execution/direct chat/tool schema
  sets pass. See commit message for exact counts.
