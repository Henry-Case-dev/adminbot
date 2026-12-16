# P0 incident — corrective permanent ban verification `p0-incident-ban-verify-02`

## Outcome (actual Telegram state)

- **Corrective action applied once:** `2026-12-16T07:03:43.346180Z` (production VPS `192.255.209.205:/var/www/admin_bot`, deployed `2.58.352` commit `a061aacd43d5`, bot `@PERMsoc_bot` id `8802473181`, bot administrator with `can_restrict_members=true`).
- **Target:** chat `-1002661910336` (supergroup), user `479167456`, username `ghostsofm3` (matched case-insensitively, identity only).
- **Pre-ban state at `2026-12-16T07:03:43.071745Z`:** `getChatMember` → `status="member"`, no `until_date`, derived class `ChatMemberMember` — the previous PASS was not in effect.
- **Corrective call:** `POST banChatMember` with `chat_id=-1002661910336`, `user_id=479167456`, `revoke_messages=false`, **`until_date` omitted** (Bot API: omitted/forever semantics). HTTP `200`, `ok=true`, `result=true`. No `unbanChatMember`, no kick, no retry, exactly one corrective ban call.
- **Immediate after-state `2026-12-16T07:03:44.641103Z`:** `status="kicked"`, `until_date=0`, `username="ghostsofm3"`, derived class `ChatMemberBanned`, `permanent_indefinite_banned=true`.
- **Recheck `2026-12-16T07:03:49.920746Z`:** `status="kicked"`, `until_date=0`, `ChatMemberBanned`, permanent indefinite confirmed.
- **Later independent GET checks:** `2026-12-16T07:06:33.085707Z` and `2026-12-16T07:06:52.623629Z` both returned `status="kicked"`, `until_date=0`, `ChatMemberBanned`, `permanent_indefinite_banned=true`. Under the later owner check at `07:06:52Z`, the state was already permanent, so no additional ban call was made (`action.performed=false`).

## Prior PASS status: REVOKED

The prior evidence (`evidence/p0-incident-current-ban-01`) reported a `banChatMember` at `06:40:30Z` and an immediate GET at `06:40:31Z` showing `status="kicked"`, `until_date=0`. That point-in-time response was real, but the PASS claim ("permanent indefinite ban confirmed") is **revoked as a durability/product result**:

- At `06:47:48Z` the target rejoined the chat: production logs `handlers.slava_presence` logged `Slava joined chat -1002661910336` and `(via new_chat_members)`; this handler gates on `SLAVIK_USER_ID` = `479167456` (default in `config/settings.py:225`, also used by `handlers/slavik.py`). The `tg_chat_membership` row for `chat=-1002661910336,user=479167456` was observed with `status="member"`, `source="bot_api_event"`, `updated_at=1797403668` = `2026-12-16T06:47:48Z`, `generation=57`, `is_member=1`.
- At `06:54:45Z` `handlers.slavik` logged `user_id=479167456` in chat `-1002661910336`.
- At `06:57:26Z` and again immediately before the corrective POST (`07:03:43.071745Z`) our GET-only `getChatMember` returned `status="member"` (username `ghostsofm3`), not banned/kicked/left.
- Therefore the target was banned only momentarily (as observed at `06:40:31Z`) or the ban was lifted before `06:47:48Z`; the target was an ordinary member when we re-applied the permanent ban.

## Root-cause sequence and evidence (limited audit per owner stop order)

- **Production process/code:** systemd `admin_bot` active with a single process (`pid 426810`, started `04:29:30Z`, `NRestarts=0`) at deployed commit `a061aacd43d5` (`2.58.352`). No restart during the incident. In deployed source, `unban_chat_member` call sites exist only in `services/shop_moderation_intent.py`: `CAP_KICK` = `ban_chat_member` + `unban_chat_member` (lines 5855–5866) and `CAP_UNBAN` = `unban_chat_member(only_if_banned=True)` (lines 5875–5883); `CAP_BAN` = `ban_chat_member` without `until_date` (lines 5765–5772) or with finite `until_date` (lines 5867–5874). No automatic join/participant-sync/cleanup unban path was found in the deployed source, and `handlers/slava_presence.py` only logs, calls `set_presence`, sends messages and signals the scheduler.
- **Production logs (`log-excerpt.txt`, 06:35–07:05):** no `shop-moderation` ban/unban execution logs in the interval; only the `06:47:48Z` join logs, an LLM background request at `06:49:12Z` (`step=shop_moderation_intent`, no Telegram effect logged), `06:54:45Z` slavik activity for `user_id=479167456`, and at `07:03:43Z` `handlers.slava_presence` logged `Slava left chat -1002661910336` after our corrective ban.
- **Read-only DB (`decision-verification.json`, `db-window-check.json`):** vote events end at `06:07:24Z`; order cancelled at `06:07:21.480151Z` (`moderation_target_unavailable`, `financial_state=admin_bypass`, `payment_json=null`, `payment_charge_id=null`, `refund_json=null`); service claim released at `06:07:21Z`; the single obligation effect `moderation-claim:e8ae5b2667ea4908a6ca421519225aef` is `state="superseded"` with `updated_at=1797401244` (`06:07:24Z`) and `applied_at=null`. No vote/order/claim/effect rows changed in `06:35–07:05Z`. The bot process did automatically record the new `chat_member` update after our corrective ban (`tg_chat_membership`: `status="kicked"`, `is_member=0`, `updated_at=1797404623` = `07:03:43Z`, `generation=58`, `source="bot_api_event"`); our evidence script did not write DB/order/vote/messages. (The production bot updates its own membership projection from Telegram events.)
- **Cause conclusion:** The `06:40:30Z` POST and `06:40:31Z` GET show the ban existed at that instant (`ChatMemberBanned`, `until_date=0`), but by `06:47:48Z` the user was able to join and was later observed as `member`. The production bot process did not issue an unban/kick in that interval (no call-site execution logs, no order/vote/effect/claim changes, no restart, no automatic unban path). The available Bot API evidence therefore rules out a bot-code self-unban; the ban was lifted/voided by something outside the running bot between `06:40:31Z` and `06:47:48Z` (for example a chat administrator manual unban or another external actor using administrator/bot access). Telegram Bot API does not expose the chat administrator audit log to bots, so the exact external actor cannot be proven from bot evidence alone. The immediate-after GET in the prior evidence was insufficient because it did not verify durability before declaring PASS.
- **No DB/order/vote/message mutation by this corrective step:** only Telegram GET/ban calls; no new vote/order/charge/fake votes; no hardcoded target in product code/prompts. Production test/working chat untouched apart from the authorized target ban in `-1002661910336`.

## Original decision validity (read-only DB snapshot)

- Vote `235506abaff844579b648dc51417decb` / order `ad403a76eb6b7b47a2e2425df4504098`: frozen policy schema `60`, `policy_hash=sha256:053079b2f1148fd9eab2e4286f0a3e6602b568ebec606815b4ea9bce563209e8`, `quorum=0`, `required_quorum=0`, approval `1/2 strictly_greater`, `decision_mode=poll`, `single_rule=true` in frozen intent, `effect.capability="ban"`, `completion_condition="permanent"`, `indefinite=true`, target `479167456`/`ghostsofm3`. Result `approved=true`, `yes=11`, `no=10`, `eligible=21`, `valid=21`, `recorded=22` (`11 > 10`), `closed_source=self_closed`, `tally_source=durable_period_ballots`. Vote row state `failed` with `failure_reason="target:target_not_member"` from the earlier `06:07:21Z` execution attempt; no payment/charge/refund (`admin_bypass`), order `cancelled`. Owner explicitly authorized corrective permanent ban for this already-approved decision; no new vote/order/charge/ballots.

## Files

- `README.md` — this report.
- `pre-state.json` — identity/authority checks and exact pre-corrective GET (`ChatMemberMember`/`member`, captured `2026-12-16T07:03:43.071745Z`).
- `post-state.json` — immediate/recheck/final post-ban GETs (`ChatMemberBanned`/`kicked`/`until_date=0`, permanent true).
- `ban-reapply-result.json` — authoritative full sanitized run record (calls, pre, action, post, timestamps).
- `call-sequence.json` — call timeline and prior-incident/current-state references.
- `current-state-check.json` — latest owner-order GET check (`2026-12-16T07:06:52.623629Z`) and bot admin rights; no action needed because already permanently banned.
- `post-state-final.json` — independent GET at `2026-12-16T07:06:33.085707Z`.
- `decision-verification.json` — read-only DB snapshot of vote/order/claim/effects/identity/membership.
- `db-window-check.json` — read-only absence of shop vote/order/effect/claim changes in `06:35–07:05Z`.
- `log-excerpt.txt` — sanitized production journal excerpt for the incident window.
- `code-callsites.txt`, `deployed-metadata.txt` — deployed ref call sites and service metadata.
- `reapply_ban.py`, `get_post_state.py` — sanitized scripts (read `.env` token internally; no secrets are printed or stored).
- `SHA256SUMS` — checksums.
